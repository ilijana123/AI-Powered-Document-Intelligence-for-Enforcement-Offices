"""Tunable rule parameters.

PLACEHOLDERS: these numbers drive the deterministic checks and the generator. They are
NOT verified against the Law on Enforcement, the agent tariff or official registers; have a
legal reviewer confirm every item marked UNVERIFIED before the rules touch real documents.
"""
from datetime import date
from decimal import Decimal

# --- stated in the official forms (Образец 20, 49 and the conclusions; legal basis in brackets) - read from the form text
ORDER_PAYMENT_DAYS = 3              # Образец 20: debtor pays "во рок од три дена по приемот" (чл. 96 ЗИ)
OBJECTION_DAYS = 3                  # Образец 20/49 and conclusions: objection "во рок од три дена" to the Основен суд (чл. 86 ЗИ)
INTEREST_CONVENTION = ("до 01.02.2010 - ЗВСЗК; после - казнена камата по референтна стапка на НБРСМ + 8 п.п. (физичко лице) "
                       "или + 10 п.п. (правно лице)")   # printed in the НАПОМЕНА of Образец 20/49; rate history NOT encoded
EMPLOYER_FINE_MKD = ((20_000, 80_000), (100_000, 30_000_000))  # Образец 45: responsible person / legal entity (чл. 230 ЗИ)
VAT_RATE = Decimal("0.18")          # "со вклучен ДДВ 18%" on the cost lines

# --- deadlines (UNVERIFIED)
RESPONSE_DEADLINE_DAYS = 8          # bank answer deadline (no form states it). Employers: the request (Образец 45) sets it per case.
                                    # If the last day is a weekend/holiday it rolls forward (confirm counting convention)
REQUEST_LAG_DAYS = 3                # generator + completeness: requests go out up to N days after the conclusion
RECORD_DEADLINE_DAYS = 30           # a record is expected within N days of the conclusion
CADASTRE_MAX_AGE_DAYS = 30          # Cadastre extract must be no older than N days at the conclusion date
EXTRA_HOLIDAYS: frozenset[date] = frozenset()   # movable holidays (e.g. Islamic) per year; see calendar_mk.py

# --- amounts
MAX_DEDUCTION_FRACTION = Decimal(1) / Decimal(3)  # UNVERIFIED: max share of monthly salary that may be withheld
AMOUNT_TOLERANCE = Decimal("0.01")
INTEREST_POLICY = None  # hook: callable(order) -> Decimal. Not encoded: needs verified tariff / interest rules.
PROPERTY_PROPORTIONALITY = None  # hook: needs a property value field and a verified proportionality rule.

# --- identifiers
REGION_RANGE = (41, 49)             # UNVERIFIED: EMBG region codes accepted for North Macedonia
MIN_DEBTOR_AGE = 18
MAX_PLAUSIBLE_AGE = 120
CASE_NUMBER_PATTERN = r"\d{1,5}/\d{4}"   # the number printed after "И.бр." on the forms; per-agent patterns can be added
TAX_ID_PATTERN = r"\d{13}"          # UNVERIFIED format of the tax number (EDB)
# Bank code (IBAN positions 5-7) by bank name. FICTIONAL values matching the fictional bank names the generator uses;
# replace with the real register.
BANK_CODES = {"Вардар Банка АД Скопје": "710", "Скопска Штедна Банка АД Скопје": "720",
              "Охридска Трговска Банка АД Охрид": "730", "Пелагониска Банка АД Битола": "740"}

# --- scenarios: which supporting document a conclusion's measure should produce
EXPECTED_BY_MEASURE = {"account_garnishment": "bank_response", "salary_garnishment": "employer_response",
                       "property_seizure": "record", "real_estate_annotation": "cadastre_extract"}

# --- extraction quality
OCR_MIN_CONFIDENCE = 0.80           # below this, a field is "unreadable", not "inconsistent"
