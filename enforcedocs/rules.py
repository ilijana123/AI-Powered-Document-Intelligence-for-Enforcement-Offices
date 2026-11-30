"""Deterministic cross-document inconsistency rules.

Input: the extracted JSON of one case bundle (plus optional per-field OCR confidence). No model decides
anything here; the rules only flag items for human verification.

Design points
  * Severity: "blocking" (a value cannot be right / the case cannot proceed on it), "warning" (needs a look),
    "info" (context for the reviewer; never counted as a false positive when scoring).
  * Unverifiable is not inconsistent: a field whose OCR confidence is below config.OCR_MIN_CONFIDENCE is
    reported once as UNREADABLE_FIELD and left out of every comparison.
  * When only two documents disagree, a validity check (format / date) attributes the error to the
    document that fails it; otherwise both are flagged with attribution "undetermined".
  * Missing values never trigger other rules; they raise MISSING_FIELD only (totals are checked only when
    every part is present).
"""
from __future__ import annotations

import difflib
import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Callable, Optional

from pydantic import ValidationError

from . import calendar_mk, config, embg as embg_mod, identifiers as ids
from .names import normalize
from .numwords import parse_words
from .schemas import DOC_MODELS, DocBase, Money, get_path, is_blank, person_path

BLOCKING, WARNING, INFO = "blocking", "warning", "info"

RULES = {
    "EMBG_INVALID": "EMBG has a bad format, an impossible/future birth date, or an implausible age",
    "EMBG_REGION": "EMBG region code is outside the accepted range",
    "EMBG_UNDERAGE": "Person is younger than the minimum debtor age",
    "EMBG_GENDER_MISMATCH": "Stated gender disagrees with the EMBG sequence digits",
    "EMBG_MISMATCH": "The same person carries different EMBGs across documents",
    "DEBTOR_NAME_MISMATCH": "The same person is named differently across documents",
    "IBAN_INVALID": "IBAN fails the mod-97 check or has the wrong length",
    "IBAN_BANK_MISMATCH": "Bank code inside the IBAN does not belong to the bank named in the response",
    "ENTITY_ID_FORMAT": "Tax number is not in the expected format",
    "CASE_NUMBER_FORMAT": "Case number does not match the expected pattern",
    "CASE_NUMBER_MISMATCH": "Case number differs from the other documents",
    "AMOUNT_MISMATCH": "An amount differs from the amount in the enforcement order",
    "AMOUNT_ARITHMETIC": "An itemised amount does not add up (order totals, cost lines, bank-order parts)",
    "AMOUNT_WORDS_MISMATCH": "Amount in words differs from the amount in digits",
    "AMOUNT_NEGATIVE": "An amount is negative",
    "AMOUNT_FORMAT": "An amount has more than two decimal places",
    "CURRENCY_MISMATCH": "Currency differs between documents",
    "PAYMENT_OVERRUN": "Amounts collected across accounts exceed the order total",
    "BLOCK_EXCEEDS_LIMIT": "Blocked amount exceeds the balance or the requested amount",
    "DEDUCTION_LIMIT": "Salary deduction exceeds the allowed fraction of the salary",
    "OWNERSHIP_SHARE_INVALID": "Ownership share is not a fraction between 0 and 1",
    "ENCUMBRANCE_PRESENT": "The property already carries encumbrances (context for the reviewer)",
    "MISSING_FIELD": "A mandatory field for this document type is empty",
    "MISSING_DOCUMENT": "A document the conclusion's measure calls for has not arrived by its deadline",
    "DUPLICATE_DOCUMENT": "Document duplicates another document in the bundle",
    "POSSIBLE_SUPERSESSION": "Near-identical document with different values: possibly a corrected version",
    "DEADLINE_VIOLATION": "A date breaks the required order or deadline",
    "UNREADABLE_FIELD": "Field could not be read reliably; it was excluded from the checks",
}


@dataclass
class ParsedDoc:
    doc_id: str
    doc_type: str
    data: dict
    file_hash: Optional[str] = None
    confidence: dict[str, float] = field(default_factory=dict)  # per field path, 0..1, from OCR/extraction
    model: Optional[DocBase] = field(default=None, repr=False)

    def __post_init__(self):
        model_cls = DOC_MODELS.get(self.doc_type)
        if model_cls is not None:
            try:
                self.model = model_cls.model_validate(self.data)
            except ValidationError:
                self.model = None  # unparsable values (e.g. OCR garbage) are handled upstream


@dataclass
class Finding:
    rule_id: str
    doc_ids: list[str]
    field: Optional[str]
    message: str
    values: dict = field(default_factory=dict)
    severity: str = WARNING

    def to_dict(self) -> dict:
        return {"rule_id": self.rule_id, "severity": self.severity, "doc_ids": self.doc_ids, "field": self.field,
                "message": self.message, "values": self.values}


# ------------------------------------------------------------------ helpers
def name_key(s: Optional[str]) -> str:
    """Script-, diacritics- and order-insensitive key; hyphenated surnames split into their parts."""
    return " ".join(sorted(t for t in re.split(r"[\s\-]+", normalize(s)) if t))


def _names_related(a: str, b: str) -> bool:
    """One name contains all tokens of the other (maiden name, extra given name, second surname)."""
    ta, tb = set(a.split()), set(b.split())
    return len(ta & tb) >= 2 and (ta <= tb or tb <= ta)


def _amount_equal(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) < config.AMOUNT_TOLERANCE


def _majority(values: dict[str, str], prefer: Optional[str], valid: Optional[Callable[[str], bool]] = None
              ) -> tuple[Optional[str], list[str], str]:
    """(reference, doc_ids that disagree, attribution). attribution is 'majority', 'validity' or 'undetermined'."""
    if len(set(values.values())) <= 1:
        return None, [], ""
    counts = Counter(values.values()).most_common()
    leaders = [v for v, c in counts if c == counts[0][1]]
    if len(leaders) == 1:
        return leaders[0], [d for d, v in values.items() if v != leaders[0]], "majority"
    if valid:  # tie: let a validity check say which side is wrong
        good = {v for v in set(values.values()) if valid(v)}
        if len(good) == 1:
            ref = next(iter(good))
            return ref, [d for d, v in values.items() if v != ref], "validity"
    return prefer, list(values), "undetermined"


def _flatten(d, prefix="") -> dict:
    if isinstance(d, dict):
        return {k: v for key, val in d.items() for k, v in _flatten(val, f"{prefix}{key}.").items()}
    return {prefix[:-1]: d}


def _field_similarity(a: dict, b: dict) -> float:
    """Share of fields (union of both documents) that hold the same value. Field-level, so it is not fooled by
    difflib's junk heuristics on long strings, and the differences are directly reportable."""
    fa, fb = _flatten(a), _flatten(b)
    keys = set(fa) | set(fb)
    return sum(fa.get(k) == fb.get(k) for k in keys) / len(keys) if keys else 1.0


def _money_fields(model: DocBase) -> list[tuple[str, Money]]:
    return [(n, getattr(model, n)) for n in type(model).model_fields if isinstance(getattr(model, n), Money)]


def _parse_share(s: Optional[str]) -> Optional[tuple[int, int]]:
    m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", s or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


# ------------------------------------------------------------------ the rules
def check_bundle(docs: list[ParsedDoc], as_of: Optional[date] = None,
                 holidays: frozenset[date] = frozenset()) -> list[Finding]:
    """Run every rule over one case bundle. `as_of` is 'today' for the completeness/deadline rules."""
    as_of = as_of or date.today()
    out: list[Finding] = []
    parsed = [d for d in docs if d.model is not None]
    unreadable_seen: set[tuple[str, str]] = set()

    def val(d: ParsedDoc, path: str):
        """Field value, or None when missing or unreadable (unreadable is reported once, never compared)."""
        conf = d.confidence.get(path)
        if conf is not None and conf < config.OCR_MIN_CONFIDENCE:
            if (d.doc_id, path) not in unreadable_seen:
                unreadable_seen.add((d.doc_id, path))
                out.append(Finding("UNREADABLE_FIELD", [d.doc_id], path,
                                   f"'{path}' read with confidence {conf:.2f}; verify manually", {"confidence": conf}))
            return None
        v = get_path(d.model, path)
        return None if is_blank(v) else v

    def first(doc_type: str) -> Optional[ParsedDoc]:
        return next((d for d in parsed if d.doc_type == doc_type), None)

    order, concl = first("enforcement_order"), first("conclusion")

    # --- MISSING_FIELD (operates on raw data so it works even when the model failed to parse)
    for d in docs:
        cls = DOC_MODELS.get(d.doc_type)
        for path in (cls.MANDATORY if cls else ()):
            if is_blank(get_path(d.data, path)):
                critical = path.endswith("embg") or path.endswith("total.value") or path == "case_number"
                out.append(Finding("MISSING_FIELD", [d.doc_id], path, f"{d.doc_type}: mandatory field '{path}' is empty",
                                   severity=BLOCKING if critical else WARNING))

    # --- identity: EMBG, name
    embgs, names, ref_date = {}, {}, (order and val(order, "issue_date")) or as_of
    for d in parsed:
        pp = person_path(d.doc_type)
        e, nm = val(d, f"{pp}.embg"), val(d, f"{pp}.name")
        if e:
            embgs[d.doc_id] = e
            probs = embg_mod.problems(e, ref_date)
            hard = [p for p in probs if p in embg_mod.HARD_PROBLEMS]
            if hard:
                out.append(Finding("EMBG_INVALID", [d.doc_id], f"{pp}.embg", f"EMBG {e} is not valid ({', '.join(hard)})",
                                   {"embg": e, "problems": hard}, BLOCKING))
            else:
                if "region" in probs:
                    out.append(Finding("EMBG_REGION", [d.doc_id], f"{pp}.embg", f"Region code {e[7:9]} outside the accepted range",
                                       {"embg": e}))
                dob = embg_mod.birth_date(e)
                if dob and embg_mod.years_between(dob, ref_date) < config.MIN_DEBTOR_AGE:
                    out.append(Finding("EMBG_UNDERAGE", [d.doc_id], f"{pp}.embg", "Person is under the minimum age on the order date",
                                       {"birth_date": str(dob)}))
                stated = val(d, f"{pp}.gender")
                if stated and stated != embg_mod.gender(e):
                    out.append(Finding("EMBG_GENDER_MISMATCH", [d.doc_id], f"{pp}.gender",
                                       "Stated gender disagrees with the EMBG", {"stated": stated, "embg_says": embg_mod.gender(e)}))
        if nm:
            names[d.doc_id] = name_key(nm)

    ref, bad, how = _majority(embgs, embgs.get(order.doc_id) if order else None, lambda v: embg_mod.is_valid(v, ref_date))
    for doc_id in bad:
        out.append(Finding("EMBG_MISMATCH", [doc_id], "embg", "EMBG differs from other documents",
                           {"embg": embgs[doc_id], "reference": ref, "attribution": how}, BLOCKING))
    ref, bad, how = _majority(names, names.get(order.doc_id) if order else None)
    for doc_id in bad:
        sim = difflib.SequenceMatcher(None, names[doc_id], ref or "").ratio() if ref else 0.0
        related = bool(ref) and _names_related(names[doc_id], ref)
        out.append(Finding("DEBTOR_NAME_MISMATCH", [doc_id], "name",
                           "Name has extra/missing parts (maiden or second name?)" if related else "Person name differs from other documents",
                           {"name": names[doc_id], "reference": ref, "similarity": round(sim, 3), "attribution": how},
                           INFO if related else WARNING))

    # --- identifiers: tax numbers, IBAN, case numbers
    for d in parsed:
        for path in ("creditor.tax_id", "employer_tax_id"):
            v = val(d, path) if d.doc_type in ("enforcement_order", "employer_response") else None
            if v and not ids.tax_id_ok(v):
                out.append(Finding("ENTITY_ID_FORMAT", [d.doc_id], path, f"Tax number '{v}' is not in the expected format", {"value": v}))
        if d.doc_type == "bank_response":
            iban, bank = val(d, "account_number"), val(d, "bank_name")
            if iban and not ids.iban_valid(iban):
                out.append(Finding("IBAN_INVALID", [d.doc_id], "account_number", f"IBAN {iban} fails validation", {"iban": iban}, BLOCKING))
            code, want = ids.bank_code_of(iban), ids.expected_bank_code(bank)
            if iban and code and want and code != want:
                out.append(Finding("IBAN_BANK_MISMATCH", [d.doc_id], "account_number",
                                   f"IBAN bank code {code} does not match '{bank}' ({want})", {"iban_code": code, "expected": want}))
    cases = {}
    for d in parsed:
        c = val(d, "case_number")
        if c:
            cases[d.doc_id] = "".join(normalize(c).split())
            if not ids.case_number_ok(c):
                out.append(Finding("CASE_NUMBER_FORMAT", [d.doc_id], "case_number", f"Case number '{c}' does not match the pattern", {"value": c}))
    ref, bad, how = _majority(cases, cases.get(order.doc_id) if order else None, lambda v: ids.case_number_ok(v))
    for doc_id in bad:
        out.append(Finding("CASE_NUMBER_MISMATCH", [doc_id], "case_number", "Case number differs from other documents",
                           {"case_number": cases[doc_id], "reference": ref, "attribution": how}, BLOCKING))

    # --- amounts
    for d in parsed:
        for fname, m in _money_fields(d.model):
            v = val(d, f"{fname}.value")
            if v is None:
                continue
            if v < 0:
                out.append(Finding("AMOUNT_NEGATIVE", [d.doc_id], f"{fname}.value", "Amount is negative", {"value": str(v)}, BLOCKING))
            if v != v.quantize(Decimal("0.01")):
                out.append(Finding("AMOUNT_FORMAT", [d.doc_id], f"{fname}.value", "More than two decimal places", {"value": str(v)}))
    currencies = {}
    for d in parsed:
        for fname, m in _money_fields(d.model):
            if m.currency and m.value is not None:
                currencies[(d.doc_id, fname)] = normalize(m.currency)
    if len(set(currencies.values())) > 1:
        top = Counter(currencies.values()).most_common(1)[0][0]
        for (doc_id, fname), cur in currencies.items():
            if cur != top:
                out.append(Finding("CURRENCY_MISMATCH", [doc_id], f"{fname}.currency", f"Currency '{cur}' differs from '{top}'",
                                   {"currency": cur, "majority": top}, BLOCKING))

    total = None
    if order:
        total = val(order, "total.value")
        principal = val(order, "principal.value")
        items = [val(order, f"{k}.value") for k in ("costs_processing", "costs_actions", "costs_reward", "costs_expenses")]
        costs = val(order, "costs.value")
        if costs is not None and all(x is not None for x in items) and not _amount_equal(sum(items, Decimal(0)), costs):
            out.append(Finding("AMOUNT_ARITHMETIC", [order.doc_id], "costs.value", "Execution costs are not the sum of the four cost lines",
                               {"costs": str(costs), "sum_of_lines": str(sum(items, Decimal(0)))}, BLOCKING))
        parts = [val(order, f"{k}.value") for k in ("interest", "costs_basis", "costs")]
        if total is not None and principal is not None and all(x is not None for x in parts):  # a missing part is MISSING_FIELD only
            expected = principal + sum(parts, Decimal(0)) + (val(order, "attorney_costs.value") or Decimal(0))
            if not _amount_equal(expected, total):
                out.append(Finding("AMOUNT_ARITHMETIC", [order.doc_id], "total.value",
                                   "Total is not principal + interest + costs (+ attorney costs)",
                                   {"total": str(total), "sum_of_parts": str(expected)}, BLOCKING))
        words = val(order, "total_in_words")
        if words and total is not None:
            parsed_words = parse_words(words)
            if parsed_words is None:
                out.append(Finding("UNREADABLE_FIELD", [order.doc_id], "total_in_words", "Amount in words could not be parsed", {"text": words}, INFO))
            elif not _amount_equal(parsed_words, total):
                out.append(Finding("AMOUNT_WORDS_MISMATCH", [order.doc_id], "total_in_words", "Amount in words differs from the digits",
                                   {"words_value": str(parsed_words), "digits_value": str(total)}, BLOCKING))
    if total is not None:
        for d in parsed:
            claim = {"conclusion": "amount_to_collect", "bank_order": "amount", "bank_response": "requested_amount",
                     "employer_request": "total", "employer_response": "requested_amount"}.get(d.doc_type)
            v = val(d, f"{claim}.value") if claim else None
            if v is not None and not _amount_equal(v, total):
                out.append(Finding("AMOUNT_MISMATCH", [d.doc_id, order.doc_id], f"{claim}.value", f"{claim} differs from the order total",
                                   {"value": str(v), "order_total": str(total)}, BLOCKING))
        # collected never exceeds the order total: latest response per account, so copies and corrected versions count once
        latest: dict[str, tuple[date, Decimal, str]] = {}
        for d in parsed:
            if d.doc_type == "bank_response":
                acct, blocked, when = val(d, "account_number"), val(d, "blocked_amount.value"), val(d, "issue_date") or date.min
                if acct and blocked is not None and (acct not in latest or when >= latest[acct][0]):
                    latest[acct] = (when, blocked, d.doc_id)
        if latest and sum(b for _, b, _ in latest.values()) > total + config.AMOUNT_TOLERANCE:
            out.append(Finding("PAYMENT_OVERRUN", [i for _, _, i in latest.values()] + [order.doc_id], "blocked_amount.value",
                               "Collected across accounts exceeds the order total",
                               {"collected": str(sum(b for _, b, _ in latest.values())), "order_total": str(total)}, BLOCKING))

    for d in parsed:
        if d.doc_type == "bank_order":
            amount = val(d, "amount.value")
            parts = [val(d, f"{k}.value") for k in ("amount_costs", "amount_basis_costs", "amount_interest")]
            if amount is not None and sum((x for x in parts if x is not None), Decimal(0)) > amount + config.AMOUNT_TOLERANCE:
                out.append(Finding("AMOUNT_ARITHMETIC", [d.doc_id], "amount.value", "Itemised amounts (costs, interest) exceed the order amount",
                                   {"amount": str(amount)}, BLOCKING))
        if d.doc_type == "employer_response":
            sal, ded = val(d, "monthly_salary.value"), val(d, "monthly_deduction.value")
            if sal and ded is not None and ded > sal * config.MAX_DEDUCTION_FRACTION + config.AMOUNT_TOLERANCE:
                out.append(Finding("DEDUCTION_LIMIT", [d.doc_id], "monthly_deduction.value", "Deduction exceeds the allowed share of the salary",
                                   {"salary": str(sal), "deduction": str(ded)}))
        if d.doc_type == "bank_response":
            blocked = val(d, "blocked_amount.value")
            limits = [x for x in (val(d, "balance.value"), val(d, "requested_amount.value")) if x is not None]
            if blocked is not None and limits and blocked > min(limits) + config.AMOUNT_TOLERANCE:
                out.append(Finding("BLOCK_EXCEEDS_LIMIT", [d.doc_id], "blocked_amount.value", "Blocked amount exceeds balance or requested amount"))
        if d.doc_type == "cadastre_extract":
            share = val(d, "ownership_share")
            frac = _parse_share(share) if share else None
            if share and (frac is None or frac[1] == 0 or not 0 < frac[0] <= frac[1]):
                out.append(Finding("OWNERSHIP_SHARE_INVALID", [d.doc_id], "ownership_share", f"Ownership share '{share}' is not a fraction in (0, 1]",
                                   {"value": share}, BLOCKING))
            if d.model.encumbrances:
                out.append(Finding("ENCUMBRANCE_PRESENT", [d.doc_id], "encumbrances", f"{len(d.model.encumbrances)} existing encumbrance(s)",
                                   {"cases": [e.case_number for e in d.model.encumbrances]}, INFO))

    # --- duplicates and supersession (the later document is flagged)
    seen_hash: dict[str, str] = {}
    seen: list[ParsedDoc] = []
    for d in docs:
        if d.file_hash and d.file_hash in seen_hash:
            out.append(Finding("DUPLICATE_DOCUMENT", [d.doc_id, seen_hash[d.file_hash]], None, "Identical file", {"duplicate_of": seen_hash[d.file_hash]}))
            continue
        if d.file_hash:
            seen_hash[d.file_hash] = d.doc_id
        hit = None
        for o_doc in seen:
            if o_doc.doc_type != d.doc_type:
                continue
            if o_doc.data == d.data:
                out.append(Finding("DUPLICATE_DOCUMENT", [d.doc_id, o_doc.doc_id], None, "Identical content", {"duplicate_of": o_doc.doc_id}))
                hit = o_doc
                break
            if _field_similarity(o_doc.data, d.data) >= 0.8:
                a, b = _flatten(o_doc.data), _flatten(d.data)
                diff = {k: [a.get(k), b.get(k)] for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)}
                out.append(Finding("POSSIBLE_SUPERSESSION", [d.doc_id, o_doc.doc_id], None,
                                   "Near-identical document with different values: possibly a corrected version",
                                   {"supersedes": o_doc.doc_id, "differences": diff}))
                hit = o_doc
                break
        if not hit:
            seen.append(d)

    # --- deadlines
    if order and concl:
        o_date, c_date = val(order, "issue_date"), val(concl, "issue_date")
        if o_date and c_date and c_date < o_date:
            out.append(Finding("DEADLINE_VIOLATION", [concl.doc_id, order.doc_id], "issue_date", "Conclusion is dated before the order",
                               {"conclusion": str(c_date), "order": str(o_date)}, BLOCKING))
    c_date = val(concl, "issue_date") if concl else None
    for d in parsed:
        if d.doc_type in ("bank_response", "employer_response"):
            req, resp = val(d, "request_date"), val(d, "issue_date")
            if req and resp:
                set_by = first("employer_request") if d.doc_type == "employer_response" else None
                days_allowed = val(set_by, "response_deadline_days") if set_by else config.RESPONSE_DEADLINE_DAYS
                if days_allowed is None:   # the request exists but states no deadline: unverifiable, not a violation
                    continue
                limit = calendar_mk.deadline_after(req, days_allowed, holidays)
                if resp < req or resp > limit:
                    out.append(Finding("DEADLINE_VIOLATION", [d.doc_id], "issue_date",
                                       f"Response dated {resp}; request {req}, last allowed day {limit} (weekends/holidays roll forward)",
                                       {"request": str(req), "response": str(resp), "last_allowed": str(limit)}))
        if d.doc_type == "record" and c_date:
            act = val(d, "action_date")
            if act and act < c_date:
                out.append(Finding("DEADLINE_VIOLATION", [d.doc_id, concl.doc_id], "action_date", "Enforcement action took place before the conclusion",
                                   {}, BLOCKING))
        if d.doc_type == "cadastre_extract" and c_date:
            ext = val(d, "issue_date")
            if ext and ext < c_date - timedelta(days=config.CADASTRE_MAX_AGE_DAYS):
                out.append(Finding("DEADLINE_VIOLATION", [d.doc_id, concl.doc_id], "issue_date",
                                   f"Cadastre extract older than {config.CADASTRE_MAX_AGE_DAYS} days at the conclusion", {}))

    # --- completeness: the conclusion's measure defines which document should exist by now
    if concl and c_date:
        want = config.EXPECTED_BY_MEASURE.get(val(concl, "measure"))
        if want and not any(d.doc_type == want for d in docs):
            lag_due = calendar_mk.deadline_after(c_date + timedelta(days=config.REQUEST_LAG_DAYS), config.RESPONSE_DEADLINE_DAYS, holidays)
            due = {"bank_response": lag_due, "employer_response": lag_due,
                   "record": c_date + timedelta(days=config.RECORD_DEADLINE_DAYS), "cadastre_extract": c_date}[want]
            if as_of > due:
                out.append(Finding("MISSING_DOCUMENT", [concl.doc_id], want, f"Measure '{val(concl, 'measure')}' calls for a {want}; none by {due}",
                                   {"expected": want, "due": str(due)}))
    return out


def file_sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()
