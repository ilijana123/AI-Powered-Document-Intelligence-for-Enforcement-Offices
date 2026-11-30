import random

import pymupdf
import pytest

from enforcedocs import embg
from enforcedocs.degrade import degrade_pdf
from enforcedocs.evaluate import score_bundle
from enforcedocs.generator import INJECTORS, SCORING_AS_OF, generate_bundle, inject_errors, make_clean_bundle
from enforcedocs.names import normalize, to_latin
from enforcedocs.render import render_pdf
from enforcedocs.rules import ParsedDoc, check_bundle
from enforcedocs.schemas import DOC_MODELS


def findings(b):
    return check_bundle([ParsedDoc(d.doc_id, d.doc_type, d.data) for d in b.docs], as_of=SCORING_AS_OF)


def test_embg_generated_valid_and_structure_checked():
    rng = random.Random(0)
    for _ in range(500):
        e = embg.generate(rng, embg.random_dob(rng), rng.random() < 0.5)
        assert embg.is_valid(e)
        assert not embg.is_valid(e[:-1])                      # 12 digits
        assert not embg.is_valid(e[:-1] + "x")                # non-digit
        # the Law defines no check-digit formula, so a changed last digit is NOT detectable on its own
        assert embg.is_valid(e[:-1] + str((int(e[-1]) + 1) % 10))
    assert not embg.is_valid(None) and not embg.is_valid("123")


def test_name_normalization_is_script_insensitive():
    assert normalize("Љупчо Ѓорѓиевски") == normalize(to_latin("Љупчо Ѓорѓиевски"))


def test_bundles_reproducible():
    assert generate_bundle(5, 3).to_dict() == generate_bundle(5, 3).to_dict()
    assert generate_bundle(5, 3).to_dict() != generate_bundle(6, 3).to_dict()


def test_clean_bundles_raise_no_findings_and_satisfy_schemas():
    for i in range(200):
        b = make_clean_bundle(random.Random(i), i)
        assert [f for f in findings(b) if f.severity != "info"] == []
        for d in b.docs:
            assert DOC_MODELS[d.doc_type].model_validate(d.data)


@pytest.mark.parametrize("error_type", sorted(INJECTORS))
def test_each_injected_error_is_detected_without_false_positives(error_type):
    applied = 0
    for i in range(150):
        rng = random.Random(f"t{error_type}{i}")
        b = inject_errors(rng, make_clean_bundle(rng, i), [error_type], {1: 1.0})
        if not b.labels:
            continue
        applied += 1
        r = score_bundle(findings(b), b.labels)
        assert all(x["detected"] for x in r["labels"]), (error_type, b.labels)
        assert r["false_positives"] == []
    assert applied > 100


def test_injection_does_not_mutate_clean_snapshot():
    b = generate_bundle(1, 2, count_weights={2: 1.0})
    assert b.labels and [d.data for d in b.clean_docs] != [d.data for d in b.docs]


def test_clean_pdf_has_text_layer_and_scans_do_not():
    b = make_clean_bundle(random.Random(1), 1)
    d = b.docs[0]
    pdf = render_pdf(d.doc_type, d.data)
    text = pymupdf.open(stream=pdf, filetype="pdf")[0].get_text()
    assert d.data["case_number"] in text and d.data["debtor"]["embg"] in text
    assert render_pdf(d.doc_type, d.data) == pdf  # deterministic
    for tier in ("light", "heavy"):
        scan = degrade_pdf(pdf, tier, 1)
        assert pymupdf.open(stream=scan, filetype="pdf")[0].get_text().strip() == ""
        assert scan != degrade_pdf(pdf, tier, 2)


def test_missing_field_renders_blank():
    b = make_clean_bundle(random.Random(1), 1)
    d = b.docs[0]
    d.data["debtor"]["embg"] = None
    text = pymupdf.open(stream=render_pdf(d.doc_type, d.data), filetype="pdf")[0].get_text()
    assert "________" in text


def test_official_form_templates_print_their_form_number_and_fixed_text():
    from enforcedocs.schemas import DOC_MODELS
    b = None
    for i in range(50):
        b = make_clean_bundle(random.Random(i), i)
        if {"bank_order", "employer_request"} <= {d.doc_type for d in b.docs}:
            break
    official = {t: m.SOURCE_FORM for t, m in DOC_MODELS.items() if m.SOURCE_FORM}
    assert official == {"enforcement_order": 20, "bank_order": 49, "employer_request": 45}
    for d in b.docs:
        if d.doc_type in official:
            text = pymupdf.open(stream=render_pdf(d.doc_type, d.data), filetype="pdf")[0].get_text()
            assert f"Образец бр.{official[d.doc_type]}" in text
            assert d.data["case_number"] in text and d.data["debtor"]["name"] in text
    order = next(d for d in b.docs if d.doc_type == "enforcement_order")
    text = "".join(p.get_text() for p in pymupdf.open(stream=render_pdf("enforcement_order", order.data), filetype="pdf"))
    assert "во рок од три дена" in text and "член 86" in text   # fixed text of the form, not a field
