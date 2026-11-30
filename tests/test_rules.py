"""Hand-built cases for rules the generator does not exercise, so a passing selfcheck is not the only evidence."""
import copy
import random
from datetime import date
from decimal import Decimal

from enforcedocs import calendar_mk, embg, identifiers
from enforcedocs.generator import SCORING_AS_OF, make_clean_bundle
from enforcedocs.numwords import parse_words, to_words
from enforcedocs.rules import ParsedDoc, check_bundle


def bundle(seed=1, measure=None):
    for i in range(1000):
        b = make_clean_bundle(random.Random(f"{seed}{i}"), i)
        types = {d.doc_type for d in b.docs}
        if {"bank_response", "employer_response", "cadastre_extract"} <= types:
            return b
    raise AssertionError


def run(b, confidence=None, **kw):
    docs = [ParsedDoc(d.doc_id, d.doc_type, d.data, confidence=(confidence or {}).get(d.doc_id, {})) for d in b.docs]
    return check_bundle(docs, as_of=kw.pop("as_of", SCORING_AS_OF), **kw)


def doc(b, t):
    return next(d for d in b.docs if d.doc_type == t)


def rules_of(fs, severity=None):
    return {f.rule_id for f in fs if severity is None or f.severity == severity}


def test_embg_structure():
    ref = date(2026, 1, 1)
    e = embg.generate(random.Random(1), date(1980, 5, 17), False)
    assert embg.problems(e, ref) == []
    assert "future" in embg.problems(embg.generate(random.Random(1), date(2030, 5, 17), False), ref)
    assert "date" in embg.problems("3102980450000", ref)
    assert "region" in embg.problems(embg.generate(random.Random(1), date(1980, 5, 17), False)[:7] + "99" + e[9:], ref)
    assert embg.gender(embg.generate(random.Random(2), date(1980, 5, 17), True)) == "F"


def test_underage_and_region_and_gender():
    b = bundle()
    young = embg.generate(random.Random(3), date(2015, 3, 3), False)
    for x in b.docs:
        key = "owner" if x.doc_type == "cadastre_extract" else "debtor"
        x.data[key]["embg"] = young
    assert "EMBG_UNDERAGE" in rules_of(run(b))
    b = bundle()
    male = doc(b, "conclusion").data["debtor"]["embg"]
    for x in b.docs:
        key = "owner" if x.doc_type == "cadastre_extract" else "debtor"
        x.data[key]["gender"] = "F" if embg.gender(male) == "M" else "M"
    assert "EMBG_GENDER_MISMATCH" in rules_of(run(b))


def test_two_documents_format_check_attributes_the_wrong_one():
    b = bundle()
    keep = [doc(b, "enforcement_order"), doc(b, "conclusion")]
    bad = keep[1].data["debtor"]["embg"]
    keep[1].data["debtor"]["embg"] = bad[:-1]            # OCR dropped a digit: fails the format check
    b.docs = keep
    mism = [f for f in run(b) if f.rule_id == "EMBG_MISMATCH"]
    assert [f.doc_ids for f in mism] == [[keep[1].doc_id]] and mism[0].values["attribution"] == "validity"


def test_two_documents_both_valid_flags_both_as_undetermined():
    b = bundle()
    keep = [doc(b, "enforcement_order"), doc(b, "conclusion")]
    keep[1].data["debtor"]["embg"] = embg.generate(random.Random(9), date(1970, 1, 1), False)
    b.docs = keep
    mism = [f for f in run(b) if f.rule_id == "EMBG_MISMATCH"]
    assert len(mism) == 2 and all(f.values["attribution"] == "undetermined" for f in mism)


def test_unreadable_is_not_inconsistent():
    b = bundle()
    d = doc(b, "bank_response")
    d.data["debtor"]["embg"] = "0000000000000"  # garbage the OCR was unsure about
    d.data["requested_amount"]["value"] = "1.00"
    fs = run(b, {d.doc_id: {"debtor.embg": 0.3, "requested_amount.value": 0.4}})
    assert not rules_of(fs) & {"EMBG_MISMATCH", "EMBG_INVALID", "AMOUNT_MISMATCH"}
    assert sum(f.rule_id == "UNREADABLE_FIELD" for f in fs) == 2
    # the same values at high confidence are real findings
    assert {"EMBG_INVALID", "AMOUNT_MISMATCH"} <= rules_of(run(b))


def test_iban():
    rng = random.Random(1)
    i = identifiers.make_iban(rng, "710")
    assert identifiers.iban_valid(i) and identifiers.iban_valid(i[:4] + " " + i[4:])
    assert not identifiers.iban_valid(i[:-1] + str((int(i[-1]) + 1) % 10))
    assert not identifiers.iban_valid("MK07 710")
    b = bundle()
    d = doc(b, "bank_response")
    d.data["bank_name"] = "Вардар Банка АД Скопје" if d.data["bank_name"] != "Вардар Банка АД Скопје" else "Скопска Штедна Банка АД Скопје"
    assert "IBAN_BANK_MISMATCH" in rules_of(run(b)) and "IBAN_INVALID" not in rules_of(run(b))


def test_amount_words():
    for v in ("0.00", "1.00", "21.50", "1000.00", "1001.01", "2021.00", "999999.99", "1234567.89"):
        assert parse_words(to_words(Decimal(v))) == Decimal(v)
    assert parse_words("нешто непознато") is None
    b = bundle()
    doc(b, "enforcement_order").data["total_in_words"] = to_words(Decimal("10.00"))
    assert "AMOUNT_WORDS_MISMATCH" in rules_of(run(b))
    doc(b, "enforcement_order").data["total_in_words"] = "нечитливо"
    fs = run(b)
    assert "AMOUNT_WORDS_MISMATCH" not in rules_of(fs) and "UNREADABLE_FIELD" in rules_of(fs)


def test_currency_negative_decimals():
    b = bundle()
    doc(b, "bank_response").data["balance"]["currency"] = "EUR"
    assert "CURRENCY_MISMATCH" in rules_of(run(b))
    b = bundle()
    doc(b, "bank_response").data["balance"]["value"] = "-5.00"
    assert "AMOUNT_NEGATIVE" in rules_of(run(b), "blocking")
    b = bundle()
    doc(b, "bank_response").data["balance"]["value"] = str(Decimal(doc(b, "bank_response").data["balance"]["value"]) + Decimal("0.001"))
    assert "AMOUNT_FORMAT" in rules_of(run(b))


def test_payment_overrun_counts_latest_response_per_account_once():
    b = bundle()
    bank = doc(b, "bank_response")
    total = Decimal(doc(b, "enforcement_order").data["total"]["value"])
    bank.data["balance"]["value"] = bank.data["blocked_amount"]["value"] = str(total)
    assert "PAYMENT_OVERRUN" not in rules_of(run(b))
    from enforcedocs.generator import DocEntry
    other = copy.deepcopy(bank.data)
    other["account_number"] = identifiers.make_iban(random.Random(5), identifiers.expected_bank_code(other["bank_name"]))
    b.docs.append(DocEntry("x_d99", "bank_response", "99.pdf", other))
    assert "PAYMENT_OVERRUN" in rules_of(run(b), "blocking") 


def test_cadastre_share_and_encumbrance():
    b = bundle()
    c = doc(b, "cadastre_extract")
    c.data["ownership_share"] = "3/2"
    assert "OWNERSHIP_SHARE_INVALID" in rules_of(run(b))
    c.data["ownership_share"] = "1/2"
    c.data["encumbrances"] = [{"case_number": "ИЗ-1/2024", "kind": "хипотека"}]
    fs = run(b)
    assert [f.severity for f in fs if f.rule_id == "ENCUMBRANCE_PRESENT"] == ["info"]


def test_names_variants_are_not_errors_but_typos_and_extras_are():
    b = bundle()
    c = doc(b, "conclusion")
    first, last = doc(b, "enforcement_order").data["debtor"]["name"].split(" ", 1)
    c.data["debtor"]["name"] = f"{last.upper()} {first}"      
    assert "DEBTOR_NAME_MISMATCH" not in rules_of(run(b))
    c.data["debtor"]["name"] = f"{first} {last}-Тодорова"     
    f = [f for f in run(b) if f.rule_id == "DEBTOR_NAME_MISMATCH"]
    assert f and f[0].severity == "info"
    c.data["debtor"]["name"] = f"{first} {last[:-1]}"         
    f = [f for f in run(b) if f.rule_id == "DEBTOR_NAME_MISMATCH"]
    assert f and f[0].severity == "warning"


def test_case_number_format_and_entity_ids():
    b = bundle()
    doc(b, "conclusion").data["case_number"] = "ABC 12"
    assert {"CASE_NUMBER_FORMAT", "CASE_NUMBER_MISMATCH"} <= rules_of(run(b))
    b = bundle()
    doc(b, "enforcement_order").data["creditor"]["tax_id"] = "12345"
    assert "ENTITY_ID_FORMAT" in rules_of(run(b))


def test_expected_document_completeness_respects_as_of():
    b = bundle()
    concl = doc(b, "conclusion")
    from enforcedocs import config
    want = config.EXPECTED_BY_MEASURE[concl.data["measure"]]
    b.docs = [d for d in b.docs if d.doc_type != want]
    assert "MISSING_DOCUMENT" in rules_of(run(b))
    assert "MISSING_DOCUMENT" not in rules_of(run(b, as_of=date.fromisoformat(concl.data["issue_date"])))  # not yet due


def test_supersession_vs_duplicate():
    from enforcedocs.generator import DocEntry
    b = bundle()
    bank = doc(b, "bank_response")
    b.docs.append(DocEntry("x_d98", "bank_response", "98.pdf", copy.deepcopy(bank.data)))
    assert "DUPLICATE_DOCUMENT" in rules_of(run(b)) and "POSSIBLE_SUPERSESSION" not in rules_of(run(b))
    b.docs[-1].data["balance"]["value"] = str(Decimal(bank.data["balance"]["value"]) + 1000)
    fs = run(b)
    sup = [f for f in fs if f.rule_id == "POSSIBLE_SUPERSESSION"]
    assert sup and "balance.value" in sup[0].values["differences"] and "DUPLICATE_DOCUMENT" not in rules_of(fs)


def test_business_day_deadlines():
    assert not calendar_mk.is_business_day(date(2025, 4, 21))             # Orthodox Easter Monday
    assert not calendar_mk.is_business_day(date(2025, 3, 31))             # Ramazan Bajram fell on Sunday 30.3 -> Monday off
    assert not calendar_mk.is_business_day(date(2026, 8, 3))              # Republic Day, Sunday 2.8.2026 -> Monday off
    assert calendar_mk.is_business_day(date(2026, 8, 4))
    assert calendar_mk.deadline_after(date(2026, 7, 26), 8) == date(2026, 8, 4)  # lands on Mon 3.8 (holiday) -> Tue
    assert calendar_mk.deadline_after(date(2025, 4, 13), 8) == date(2025, 4, 22)  # lands on Sun 21... Easter Mon -> Tue
    assert calendar_mk.deadline_after(date(2025, 3, 3), 8) == date(2025, 3, 11)   # plain Tuesday
    b = bundle()
    r = doc(b, "bank_response")
    r.data["request_date"], r.data["issue_date"] = "2025-04-13", "2025-04-22"
    fs = [f for f in run(b) if f.rule_id == "DEADLINE_VIOLATION" and f.doc_ids == [r.doc_id]]
    assert fs == []                                                        # 9 days, but the 8th day was a holiday weekend
    r.data["issue_date"] = "2025-04-23"
    assert [f for f in run(b) if f.rule_id == "DEADLINE_VIOLATION" and f.doc_ids == [r.doc_id]]


def test_holiday_overrides_apply_and_next_year_has_data(tmp_path, monkeypatch):
    import json, warnings
    from enforcedocs import calendar_mk
    # package data exists for the coming year, otherwise deadlines silently ignore holidays
    nxt = date.today().year + 1
    assert len(calendar_mk.package_holidays(nxt)) >= 8, f"holidays package has no data for {nxt}: update it"
    est = [n for n in calendar_mk.package_holidays(nxt).values() if "проценето" in n.lower()]
    if est:
        warnings.warn(f"{len(est)} estimated holiday(s) for {nxt}: run tools/holiday_report.py and verify", stacklevel=1)
    # overrides: 'add' makes a weekday non-working, 'remove' reinstates a package holiday
    f = tmp_path / "o.json"
    f.write_text(json.dumps({"add": ["2025-06-10"], "remove": ["2025-04-21"]}))
    monkeypatch.setattr(calendar_mk, "OVERRIDES_FILE", f)
    calendar_mk.holidays.cache_clear()
    try:
        assert not calendar_mk.is_business_day(date(2025, 6, 10))
        assert calendar_mk.is_business_day(date(2025, 4, 21))
    finally:
        monkeypatch.undo()
        calendar_mk.holidays.cache_clear()
    assert not calendar_mk.is_business_day(date(2025, 4, 21))
