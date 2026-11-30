# AI-Powered Document Intelligence for Enforcement Offices

Phase 0 (scope, schemas, rules) and Phase 1 (synthetic data) of the plan.

## Setup
```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q
```
Needs a Cyrillic-capable TTF (Arial/DejaVu/Liberation are auto-detected; or set `ENFORCEDOCS_FONT`, `ENFORCEDOCS_FONT_BOLD`).

## Use
```
python -m enforcedocs.cli generate --n 100 --seed 1 --out data/synthetic   # PDFs + ground truth
python -m enforcedocs.cli selfcheck --n 1000                               # rules vs injected labels
python -m enforcedocs.cli check data/synthetic/case_0001/bundle.json       # findings for one bundle
```
Output per bundle: `bundle.json` (extraction ground truth + injected-error labels) and `clean/`, `light/`, `heavy/` PDFs.
A bundle is reproducible from `(seed, index)` alone.

## Real documents (kept local)
`documents/` and `data/` are git-ignored. `tools/ocr_pdf.py` OCRs a PDF with local Tesseract (Macedonian);
`tools/build_catalogue.py` turns the bylaws OCR into `forms/catalogue.{json,md}`: all 99 forms (pages, title, roles).
Setup: `brew install tesseract tesseract-lang`. Facts taken from the form text are recorded in `config.py` (3-day payment and
objection deadlines, interest convention, employer fines); the interest rate history is not encoded.

## Layout
| File | Purpose |
|---|---|
| `schemas.py` | pydantic model per document type (6 types), shared core, `MANDATORY` fields |
| `rules.py` | 28 deterministic rules (`RULES`), severities, unreadable-field handling, likely-wrong-document attribution |
| `identifiers.py`, `numwords.py`, `calendar_mk.py` | IBAN / tax-id / case-number checks; Macedonian amount in words; business days (via the `holidays` package) |
| `embg.py`, `names.py` | structurally valid EMBGs (no check digit: the Law defines none); Cyrillic/Latin names and script-insensitive comparison |
| `generator.py` | case bundles + 13 injectable error types, each logged as a label |
| `templates.py`, `render.py` | Jinja2 templates -> PDF with a text layer |
| `degrade.py` | tiers: clean / light scan / heavy scan (skew, blur, noise, stamp, pen marks, JPEG) |
| `evaluate.py` | score findings against labels (recall by error type, false positives) |

Document types (8). Three reproduce **official forms** from the Ministry bylaws (`SOURCE_FORM` in `schemas.py`):
Образец 20 (enforcement order), Образец 49 (order against a bank account), Образец 45 (information request to an employer).
The other five (conclusion, record, bank response, employer response, Cadastre extract) are still illustrative; bank and
employer *responses* and Cadastre extracts are third-party documents with no official form.
Error types: `embg_digit_swap`, `amount_changed`, `arithmetic_error`, `missing_field`, `case_number_mismatch`, `name_typo`,
`deadline_violation`, `duplicate_document`, `iban_digit_error`, `tax_id_error`, `missing_document`,
`superseded_version`. (`words_mismatch` was dropped: the official order carries no amount in words; the rule and parser remain
for documents that do.) ~40% of bundles carry no error (false-positive controls). Clean bundles also contain non-errors the
rules must ignore: Latin-script names, surname-first order, existing Cadastre encumbrances.

## Rule behaviour
- **Severity:** `blocking` / `warning` / `info`. `info` findings are context and are not counted as false positives.
- **Unverifiable is not inconsistent:** pass per-field OCR confidence in `ParsedDoc.confidence`; fields below
  `config.OCR_MIN_CONFIDENCE` produce one `UNREADABLE_FIELD` and are excluded from every comparison.
- **Two documents disagree:** a format/date check attributes the error to the failing document
  (`attribution: "validity"`); otherwise both are flagged (`"undetermined"`).
- **Names:** compared script-, diacritics- and order-insensitively; extra parts (maiden/second surname) are `info`.
- **Deadlines:** last day rolls forward over weekends and holidays. `as_of` controls the completeness/deadline rules.
- **Corrected versions:** near-identical documents with different values raise `POSSIBLE_SUPERSESSION`, not a duplicate.

## Not implemented (needs verified legal input)
- Interest and cost recomputation (`config.INTEREST_POLICY` hook) and property-value proportionality
  (`config.PROPERTY_PROPORTIONALITY`): tariffs and interest rules must come from the Law on Enforcement / agent tariff.
- Holidays come from the `holidays` package (Easter, Ramazan Bajram, Sunday->Monday). Islamic dates for future years are
  estimated and Kurban Bajram is not included: verify yearly, correct via `config.EXTRA_HOLIDAYS`.
- Company registration number (no field in the schemas yet) and a stored per-agent case-number pattern.
- A running "remaining debt" ledger across responses (only the cap `PAYMENT_OVERRUN` exists; needs a field stating the remainder).

## Keeping dependencies current
- `requirements.in` = direct dependencies (loose); `requirements.txt` = pinned lock compiled from it
  (`pip-compile --strip-extras requirements.in -o requirements.txt`). Install from the lock for reproducible results.
- **Dependabot** (`.github/dependabot.yml`) opens one weekly pull request for Python packages and a monthly one for GitHub Actions.
- **CI** (`.github/workflows/tests.yml`) runs the tests and a 500-bundle `selfcheck` on every pull request, on push to `main`,
  and every Monday, so a bad update cannot merge unnoticed.
- **Holidays:** the `holidays` package only *estimates* lunar dates. `tools/holiday_report.py [year]` lists them; a yearly workflow
  (1 December, `.github/workflows/holiday-review.yml`) opens an issue when next year has unverified dates. Record corrections in
  `enforcedocs/holiday_overrides.json` (`add` / `remove`); they apply immediately. A test fails if the package has no data for next year.
- **Manual:** `sh tools/check_updates.sh` shows outdated packages, lock-vs-venv drift, next year's holidays and Tesseract updates
  (Tesseract comes from Homebrew, which Dependabot cannot see: `brew upgrade tesseract tesseract-lang`).

## Caveats (read before relying on results)
- **3 of 99 forms are reproduced** (20, 49, 45); the rest of the catalogue (`forms/catalogue.md`) is not yet modelled.
- **Everything marked UNVERIFIED in `config.py` / `calendar_mk.py` is a placeholder** (deadlines, deduction share, EMBG region range, tax-id format). The IBAN bank codes and bank names are fictional. Macedonian number words were written without native review.
- Synthetic data from one template per type overestimates accuracy; report real-document results separately.
- Rules assume at least three documents per bundle; with two, a mismatch flags both documents (no way to tell which is wrong).
- `selfcheck` scores the rules on ground-truth JSON, so it validates rules + generator, not OCR/extraction (Phase 3).
