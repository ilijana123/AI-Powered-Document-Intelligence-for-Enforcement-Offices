"""Synthetic case-bundle generator with controlled error injection (Phase 1).

A bundle is one enforcement case: order + conclusion + (record, bank response, employer response,
Cadastre extract). Clean bundles are internally consistent, so every finding the rules raise on a
clean bundle is a false positive. Injected errors are logged as labels (the ground truth).
"""
from __future__ import annotations

import copy
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Callable, Optional

from . import config, embg as embg_mod, identifiers
from .names import (BANKS, CITIES, COMPANY_KINDS, COMPANY_STEMS, COURTS, FEMALE, MALE, MUNICIPALITIES, STREETS,
                    SURNAMES, female_surname, to_latin)
from .schemas import DOC_MODELS, get_path, set_path

CENT = Decimal("0.01")
SCORING_AS_OF = date(2027, 1, 1)  # fixed "today" for scoring generated bundles (all generated deadlines are long past)
CURRENCY = "МКД"


def money(v: Decimal) -> dict:
    return {"value": str(v.quantize(CENT, ROUND_HALF_UP)), "currency": CURRENCY}


def d2s(d: date) -> str:
    return d.isoformat()


@dataclass
class DocEntry:
    doc_id: str
    doc_type: str
    filename: str
    data: dict
    duplicate_of: Optional[str] = None


@dataclass
class Bundle:
    bundle_id: str
    docs: list[DocEntry]
    labels: list[dict] = field(default_factory=list)
    clean_docs: list[DocEntry] = field(default_factory=list)  # snapshot before injection

    def to_dict(self) -> dict:
        return {"bundle_id": self.bundle_id,
                "documents": [{"doc_id": d.doc_id, "doc_type": d.doc_type, "filename": d.filename,
                               "duplicate_of": d.duplicate_of, "data": d.data} for d in self.docs],
                "labels": self.labels}


# ---------------------------------------------------------------- building blocks
def _person(rng: random.Random) -> dict:
    female = rng.random() < 0.5
    first = rng.choice(FEMALE if female else MALE)
    last = rng.choice(SURNAMES)
    if female:
        last = female_surname(last)
    city = rng.choice(CITIES)
    return {"name": f"{first} {last}",
            "embg": embg_mod.generate(rng, embg_mod.random_dob(rng), female),
            "address": f"{rng.choice(STREETS)} бр. {rng.randint(1, 120)}, {city}"}


def _company(rng: random.Random) -> dict:
    return {"name": f"{rng.choice(COMPANY_STEMS)} {rng.choice(COMPANY_KINDS)} {rng.choice(CITIES)}",
            "tax_id": "40" + "".join(str(rng.randint(0, 9)) for _ in range(11)),
            "address": f"{rng.choice(STREETS)} бр. {rng.randint(1, 120)}, {rng.choice(CITIES)}"}


def _amount(rng: random.Random, lo: int, hi: int) -> Decimal:
    return Decimal(rng.randint(lo * 100, hi * 100)) / 100


def _iban(rng: random.Random, bank: str) -> str:
    return identifiers.make_iban(rng, config.BANK_CODES[bank])


def make_clean_bundle(rng: random.Random, idx: int, year_range=(2025, 2026)) -> Bundle:
    bundle_id = f"case_{idx:04d}"
    year = rng.randint(*year_range)
    case_number = f"{rng.randint(1, 9999)}/{year}"
    agent_p = _person(rng)
    agent = agent_p["name"]
    city = rng.choice(CITIES)
    office = f"Извршител {agent}, {city}"
    debtor, creditor = _person(rng), _company(rng)

    order_date = date(year, 1, 1) + timedelta(days=rng.randint(0, 260))
    concl_date = order_date + timedelta(days=rng.randint(1, 10))
    principal = _amount(rng, 5_000, 900_000)
    interest = principal * Decimal(rng.randint(5, 150)) / 1000
    parts = {"principal": principal, "interest": interest, "costs_basis": _amount(rng, 0, 8_000),
             "costs_processing": _amount(rng, 300, 3_000), "costs_actions": _amount(rng, 300, 4_000),
             "costs_reward": _amount(rng, 500, 12_000), "costs_expenses": _amount(rng, 0, 2_000),
             "attorney_costs": _amount(rng, 0, 15_000)}
    parts = {k: v.quantize(CENT, ROUND_HALF_UP) for k, v in parts.items()}
    exec_costs = sum(parts[k] for k in ("costs_processing", "costs_actions", "costs_reward", "costs_expenses"))
    total = parts["principal"] + parts["interest"] + parts["costs_basis"] + exec_costs + parts["attorney_costs"]
    # (all totals are built from the rounded parts, so a clean bundle is exactly consistent)

    executor = {"tax_id": "40" + "".join(str(rng.randint(0, 9)) for _ in range(11)),
                "bank_name": rng.choice(BANKS)}
    executor["account_number"] = _iban(rng, executor["bank_name"])
    court_area = rng.choice(COURTS)
    common = {"case_number": case_number, "issuing_office": office, "enforcement_agent": agent,
              "court_area": court_area, "executor_city": city}
    docs: list[DocEntry] = []

    def add(doc_type: str, data: dict) -> None:
        n = len(docs) + 1
        data = copy.deepcopy({"doc_type": doc_type, **common, **data})  # no dict shared between documents
        DOC_MODELS[doc_type].model_validate(data)  # generator output must always satisfy its schema
        docs.append(DocEntry(f"{bundle_id}_d{n}", doc_type, f"{n:02d}_{doc_type}.pdf", data))

    basis = (f"{rng.choice(['Пресуда', 'Платен налог', 'Нотарски акт'])} "
             f"{rng.choice(['П', 'ПЛ', 'НО'])}-{rng.randint(1, 4000)}/{year - 1} од {rng.choice(COURTS)}")
    add("enforcement_order", {
        "issue_date": d2s(order_date), "creditor": creditor, "debtor": debtor, "enforcement_basis_ref": basis,
        "executor_account": executor,
        **{k: money(v) for k, v in parts.items()}, "costs": money(exec_costs), "total": money(total)})

    measure = rng.choice(list(config.EXPECTED_BY_MEASURE))
    # Each optional document is present with p=0.85, but the one the measure calls for is always present, and every
    # bundle has at least 3 documents so a single wrong value can be outvoted.
    present = {n: rng.random() < 0.85 for n in ("record", "bank_response", "employer_response", "cadastre_extract")}
    present[config.EXPECTED_BY_MEASURE[measure]] = True
    if not any(present.values()):
        present[rng.choice(list(present))] = True

    add("conclusion", {"issue_date": d2s(concl_date), "debtor": debtor, "measure": measure,
                       "amount_to_collect": money(total)})

    if present["record"]:
        action = d2s(concl_date + timedelta(days=rng.randint(5, 30)))
        add("record", {"issue_date": action, "action_date": action,
                       "location": debtor["address"], "debtor": debtor,
                       "seized_items": rng.sample(["Телевизор", "Лаптоп", "Фрижидер", "Мотор за возило", "Машина за перење",
                                                   "Мебел за дневна соба"], k=rng.randint(1, 3)),
                       "estimated_value": money(_amount(rng, 3_000, 150_000)),
                       "witnesses": [_person(rng)["name"] for _ in range(2)]})

    if present["bank_response"]:
        req = concl_date + timedelta(days=rng.randint(1, 3))
        balance = total * Decimal(rng.randint(30, 300)) / 100
        bank = rng.choice(BANKS)
        account = _iban(rng, bank)
        add("bank_order", {"issue_date": d2s(req), "creditor": creditor, "debtor": debtor, "enforcement_basis_ref": basis,
                           "bank_name": bank, "account_number": account, "amount": money(total),
                           "amount_costs": money(exec_costs + parts["attorney_costs"]),
                           "amount_basis_costs": money(parts["costs_basis"]), "amount_interest": money(parts["interest"]),
                           "executor_account": executor})
        add("bank_response", {"request_date": d2s(req),
                              "issue_date": d2s(req + timedelta(days=rng.randint(1, config.RESPONSE_DEADLINE_DAYS - 2))),
                              "bank_name": bank, "account_number": account, "debtor": debtor,
                              "requested_amount": money(total), "balance": money(balance),
                              "blocked_amount": money(min(balance, total))})

    if present["employer_response"]:
        req = concl_date + timedelta(days=rng.randint(1, 3))
        salary = _amount(rng, 25_000, 120_000)
        emp = _company(rng)
        deadline = rng.choice([5, 8, 10, 15])
        add("employer_request", {"issue_date": d2s(req), "creditor": creditor, "debtor": debtor,
                                 "enforcement_basis_ref": basis, "total": money(total), "employer_name": emp["name"],
                                 "employer_address": emp["address"], "response_deadline_days": deadline})
        add("employer_response", {"request_date": d2s(req),
                                  "issue_date": d2s(req + timedelta(days=rng.randint(1, deadline - 2))),
                                  "employer_name": emp["name"], "employer_tax_id": emp["tax_id"], "debtor": debtor,
                                  "requested_amount": money(total), "monthly_salary": money(salary),
                                  "monthly_deduction": money(min(total, salary * Decimal(rng.randint(15, 33)) / 100))})

    if present["cadastre_extract"]:
        add("cadastre_extract", {"issue_date": d2s(concl_date - timedelta(days=rng.randint(0, config.CADASTRE_MAX_AGE_DAYS - 5))),
                                 "property_id": f"{rng.randint(1000, 9999)}/{rng.randint(1, 999)}",
                                 "cadastral_municipality": rng.choice(MUNICIPALITIES),
                                 "owner": {k: debtor[k] for k in ("name", "embg", "address")},
                                 "ownership_share": rng.choice(["1/1", "1/2", "1/4"]),
                                 "encumbrances": [{"case_number": f"{rng.randint(1, 9999)}/{year - 1}", "kind": "хипотека"}]
                                 if rng.random() < 0.3 else []})
    # Name variants that are NOT errors: Latin script (20%) and surname-first order (10%). The rules must not flag them.
    for d in docs:
        if d.doc_type == "enforcement_order":
            continue
        key = "owner" if d.doc_type == "cadastre_extract" else "debtor"
        name = d.data[key]["name"]
        if rng.random() < 0.1:
            first, last = name.split(" ", 1)
            name = f"{last} {first}"
        if rng.random() < 0.2:
            name = to_latin(name)
        d.data[key] = {**d.data[key], "name": name}
    return Bundle(bundle_id, docs, [], copy.deepcopy(docs))


# ---------------------------------------------------------------- error injection
def _digit_error(rng: random.Random, s: str) -> str:
    chars = list(s)
    for _ in range(20):
        i = rng.randrange(len(chars) - 1)
        if chars[i] != chars[i + 1]:
            chars[i], chars[i + 1] = chars[i + 1], chars[i]
            return "".join(chars)
    i = rng.randrange(len(chars))
    chars[i] = str((int(chars[i]) + rng.randint(1, 9)) % 10)
    return "".join(chars)


def _label(bundle: Bundle, error_type: str, doc: DocEntry, fld: Optional[str], original, injected,
           expected: list[str], desc: str) -> None:
    bundle.labels.append({"label_id": f"{bundle.bundle_id}_e{len(bundle.labels) + 1}", "error_type": error_type,
                          "doc_id": doc.doc_id, "field": fld, "original": original, "injected": injected,
                          "expected_rules": expected, "description": desc})


def _pick(rng: random.Random, bundle: Bundle, touched: set, types: tuple[str, ...]) -> Optional[DocEntry]:
    pool = [d for d in bundle.docs if d.doc_type in types and d.doc_id not in touched]
    return rng.choice(pool) if pool else None


def inj_embg(rng, b, touched):
    d = _pick(rng, b, touched, tuple(DOC_MODELS))
    if not d:
        return False
    key = "owner" if d.doc_type == "cadastre_extract" else "debtor"
    old = d.data[key]["embg"]
    new = _digit_error(rng, old)
    d.data[key]["embg"] = new
    touched.add(d.doc_id)
    _label(b, "embg_digit_swap", d, f"{key}.embg", old, new, ["EMBG_INVALID", "EMBG_MISMATCH", "EMBG_REGION", "EMBG_UNDERAGE"],
           "Two digits of the EMBG swapped (or one digit changed)")
    return True


def inj_amount(rng, b, touched):
    d = _pick(rng, b, touched, ("conclusion", "bank_order", "bank_response", "employer_response"))
    if not d:
        return False
    fld = {"conclusion": "amount_to_collect", "bank_order": "amount"}.get(d.doc_type, "requested_amount")
    old = Decimal(d.data[fld]["value"])
    # bank: only increase, so the blocked amount stays within the requested amount (no side-effect findings)
    factors = ["1.1", "1.5", "2"] if d.doc_type in ("bank_order", "bank_response") else ["0.9", "1.1", "1.5", "0.5"]
    factor = Decimal(rng.choice(factors))
    new = (old * factor).quantize(CENT, ROUND_HALF_UP)
    d.data[fld]["value"] = str(new)
    touched.add(d.doc_id)
    _label(b, "amount_changed", d, f"{fld}.value", str(old), str(new), ["AMOUNT_MISMATCH"],
           f"Amount differs from the order total by factor {factor}")
    return True


def inj_arithmetic(rng, b, touched):
    d = _pick(rng, b, touched, ("enforcement_order",))
    if not d:
        return False
    old = Decimal(d.data["principal"]["value"])
    new = old + Decimal(rng.choice([100, 250, 1000, 5000]))
    d.data["principal"]["value"] = str(new)
    touched.add(d.doc_id)
    _label(b, "arithmetic_error", d, "principal.value", str(old), str(new), ["AMOUNT_ARITHMETIC"],
           "Principal altered so that principal + interest + costs no longer equals the total")
    return True


def inj_missing(rng, b, touched):
    d = _pick(rng, b, touched, tuple(DOC_MODELS))
    if not d:
        return False
    path = rng.choice(DOC_MODELS[d.doc_type].MANDATORY)
    old = get_path(d.data, path)
    set_path(d.data, path, None)
    touched.add(d.doc_id)
    _label(b, "missing_field", d, path, old, None, ["MISSING_FIELD"], "Mandatory field removed")
    return True


def inj_case_number(rng, b, touched):
    d = _pick(rng, b, touched, tuple(t for t in DOC_MODELS if t != "enforcement_order"))
    if not d:
        return False
    old = d.data["case_number"]
    num, yr = old.split("/")
    new = f"{int(num) + rng.randint(1, 9)}/{yr}"
    d.data["case_number"] = new
    touched.add(d.doc_id)
    _label(b, "case_number_mismatch", d, "case_number", old, new, ["CASE_NUMBER_MISMATCH"],
           "Case number differs from the order")
    return True


def inj_name(rng, b, touched):
    d = _pick(rng, b, touched, tuple(t for t in DOC_MODELS if t != "enforcement_order"))
    if not d:
        return False
    key = "owner" if d.doc_type == "cadastre_extract" else "debtor"
    old = d.data[key]["name"]
    i = rng.randrange(1, len(old) - 1)
    while old[i] == " ":
        i = rng.randrange(1, len(old) - 1)
    new = old[:i] + old[i + 1:]  # drop one letter
    d.data[key]["name"] = new
    touched.add(d.doc_id)
    _label(b, "name_typo", d, f"{key}.name", old, new, ["DEBTOR_NAME_MISMATCH"], "Typo in the person's name")
    return True


def inj_deadline(rng, b, touched):
    variants = []
    for d in b.docs:
        if d.doc_id in touched:
            continue
        if d.doc_type in ("bank_response", "employer_response"):
            variants.append((d, "late_response"))
        elif d.doc_type == "conclusion":
            variants.append((d, "conclusion_before_order"))
        elif d.doc_type == "record":
            variants.append((d, "record_before_conclusion"))
        elif d.doc_type == "cadastre_extract":
            variants.append((d, "stale_extract"))
    if not variants:
        return False
    d, kind = rng.choice(variants)
    order = next(x for x in b.docs if x.doc_type == "enforcement_order")
    conclusion = next((x for x in b.docs if x.doc_type == "conclusion"), None)
    old = d.data["issue_date"]
    if kind == "late_response":
        request = next((x for x in b.docs if x.doc_type == "employer_request"), None)
        limit = request.data["response_deadline_days"] if d.doc_type == "employer_response" and request else config.RESPONSE_DEADLINE_DAYS
        new = date.fromisoformat(d.data["request_date"]) + timedelta(days=limit + rng.randint(7, 25))  # beyond any weekend/holiday roll
        d.data["issue_date"] = d2s(new)
    elif kind == "conclusion_before_order":
        new = date.fromisoformat(order.data["issue_date"]) - timedelta(days=rng.randint(1, 20))
        d.data["issue_date"] = d2s(new)
    elif kind == "record_before_conclusion":
        new = date.fromisoformat(conclusion.data["issue_date"]) - timedelta(days=rng.randint(1, 20))
        d.data["issue_date"] = d.data["action_date"] = d2s(new)
    else:
        new = date.fromisoformat(conclusion.data["issue_date"]) - timedelta(days=config.CADASTRE_MAX_AGE_DAYS + rng.randint(5, 60))
        d.data["issue_date"] = d2s(new)
    touched.add(d.doc_id)
    _label(b, "deadline_violation", d, "issue_date", old, d.data["issue_date"], ["DEADLINE_VIOLATION"], kind)
    return True


def inj_duplicate(rng, b, touched):
    d = _pick(rng, b, touched, tuple(DOC_MODELS))
    if not d:
        return False
    n = len(b.docs) + 1
    dup = DocEntry(f"{b.bundle_id}_d{n}", d.doc_type, f"{n:02d}_{d.doc_type}_copy.pdf", copy.deepcopy(d.data),
                   duplicate_of=d.doc_id)
    b.docs.append(dup)
    touched.update({d.doc_id, dup.doc_id})
    _label(b, "duplicate_document", dup, None, None, d.doc_id, ["DUPLICATE_DOCUMENT"],
           f"Same document submitted twice ({d.doc_id})")
    return True


def inj_iban(rng, b, touched):
    d = _pick(rng, b, touched, ("bank_response",))
    if not d:
        return False
    old = d.data["account_number"]
    i = rng.randrange(2, len(old))
    new = old[:i] + str((int(old[i]) + rng.randint(1, 9)) % 10) + old[i + 1:]
    d.data["account_number"] = new
    touched.add(d.doc_id)
    _label(b, "iban_digit_error", d, "account_number", old, new, ["IBAN_INVALID", "IBAN_BANK_MISMATCH"], "One IBAN digit changed (OCR-like)")
    return True


def inj_tax_id(rng, b, touched):
    d = _pick(rng, b, touched, ("enforcement_order", "employer_response"))
    if not d:
        return False
    path = "creditor.tax_id" if d.doc_type == "enforcement_order" else "employer_tax_id"
    old = get_path(d.data, path)
    set_path(d.data, path, old[:-1])
    touched.add(d.doc_id)
    _label(b, "tax_id_error", d, path, old, old[:-1], ["ENTITY_ID_FORMAT"], "Last digit of the tax number dropped")
    return True


def inj_missing_document(rng, b, touched):
    conclusion = _pick(rng, b, touched, ("conclusion",))
    if not conclusion or len(b.docs) <= 3:
        return False
    want = config.EXPECTED_BY_MEASURE[conclusion.data["measure"]]
    target = _pick(rng, b, touched, (want,))
    if not target:
        return False
    b.docs.remove(target)
    touched.update({conclusion.doc_id, target.doc_id})
    _label(b, "missing_document", conclusion, want, target.doc_id, None, ["MISSING_DOCUMENT"],
           f"The expected {want} never arrived ({target.doc_id} removed)")
    return True


def inj_supersession(rng, b, touched):
    d = _pick(rng, b, touched, ("bank_response", "employer_response"))
    if not d:
        return False
    n = len(b.docs) + 1
    v2 = DocEntry(f"{b.bundle_id}_d{n}", d.doc_type, f"{n:02d}_{d.doc_type}_v2.pdf", copy.deepcopy(d.data))
    fld = "balance" if d.doc_type == "bank_response" else "monthly_salary"  # raising these cannot trip another rule
    old = Decimal(v2.data[fld]["value"])
    v2.data[fld]["value"] = str((old * Decimal("1.2")).quantize(CENT, ROUND_HALF_UP))
    b.docs.append(v2)
    touched.update({d.doc_id, v2.doc_id})
    _label(b, "superseded_version", v2, f"{fld}.value", str(old), v2.data[fld]["value"], ["POSSIBLE_SUPERSESSION"],
           f"Corrected version of {d.doc_id} with a different {fld}")
    return True


INJECTORS: dict[str, Callable] = {
    "embg_digit_swap": inj_embg, "amount_changed": inj_amount, "arithmetic_error": inj_arithmetic,
    "missing_field": inj_missing, "case_number_mismatch": inj_case_number, "name_typo": inj_name,
    "deadline_violation": inj_deadline, "duplicate_document": inj_duplicate,
    "iban_digit_error": inj_iban, "tax_id_error": inj_tax_id,
    "missing_document": inj_missing_document, "superseded_version": inj_supersession,
}
ERROR_COUNT_WEIGHTS = {0: 0.4, 1: 0.4, 2: 0.2}  # bundles with 0 errors are the false-positive controls


def inject_errors(rng: random.Random, bundle: Bundle, error_types: Optional[list[str]] = None,
                  count_weights: dict[int, float] = ERROR_COUNT_WEIGHTS) -> Bundle:
    n = rng.choices(list(count_weights), weights=list(count_weights.values()))[0]
    pool = list(error_types or INJECTORS)
    rng.shuffle(pool)
    types = pool[:n] + pool[n:]  # first n are the intended errors; the rest are fallbacks if one cannot apply
    touched: set[str] = set()
    chosen = types[:n]
    # copies go last: they must copy an untouched, clean document; removal goes first so nothing copies a removed one
    chosen.sort(key=lambda t: (t in ("duplicate_document", "superseded_version"), t != "missing_document"))
    done = sum(INJECTORS[t](rng, bundle, touched) for t in chosen)
    for t in types[n:]:
        if done >= n:
            break
        if t not in ("duplicate_document", "superseded_version"):
            done += INJECTORS[t](rng, bundle, touched)
    return bundle


def generate_bundle(seed: int, idx: int, **kw) -> Bundle:
    rng = random.Random(f"{seed}:{idx}")  # per-bundle stream: bundle i is reproducible on its own
    return inject_errors(rng, make_clean_bundle(rng, idx), **kw)
