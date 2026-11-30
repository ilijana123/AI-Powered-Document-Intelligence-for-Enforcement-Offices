"""Parametrized Jinja2 templates, one per document type.

Templates for the types whose schema has SOURCE_FORM set (Образец бр.20, 49, 45) reproduce the official form of that number:
wording taken from the Ministry bylaws (read by OCR, checked against the page image). The other templates are illustrative
until their forms/sheets are modelled; replace a body with the real form (same context variables) and everything downstream
keeps working.

Mini markup (parsed by render.py):
  '# text'        centered title          '## text'   section heading
  '* text'        bold line               '^ text'    right-aligned line
  '@ label | val' key/value table row      '!sign x'   signature line
  '---'           vertical space           otherwise   paragraph
Empty values render as a blank line (________), so a missing field is visibly missing in the PDF.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import jinja2

BLANK = "________"
MEASURES = {
    "account_garnishment": "Запрека на средства на трансакциска сметка",
    "salary_garnishment": "Запрека на плата",
    "property_seizure": "Попис и запленување на подвижни предмети",
    "real_estate_annotation": "Заложно право / белешка на недвижност",
}


def _b(v):
    return BLANK if v is None or v == "" else str(v)


def _date(v):
    if not v:
        return BLANK
    d = v if isinstance(v, date) else date.fromisoformat(v)
    return d.strftime("%d.%m.%Y")


def _money(m):
    if not m or m.get("value") in (None, ""):
        return BLANK
    v = Decimal(m["value"]).quantize(Decimal("0.01"))
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{s} {m.get('currency') or ''}".strip()


ENV = jinja2.Environment(autoescape=False, undefined=jinja2.ChainableUndefined, trim_blocks=True, lstrip_blocks=True)
ENV.filters.update(b=_b, date=_date, money=_money, measure=lambda v: MEASURES.get(v, BLANK))

TEMPLATES = {
    # ------------------------------------------------------------------ official forms
    "enforcement_order": """
* ИЗВРШИТЕЛ
именуван за подрачјето
на {{ court_area|b }}
^ Образец бр.20
^ И.бр. {{ case_number|b }}
{{ preamble(enforcement_agent, executor_city, creditor, enforcement_basis_ref, debtor, total, issue_date) }}
# НАЛОГ ЗА ИЗВРШУВАЊЕ
(врз основа на член 96 од Законот за извршување)
СЕ НАЛОЖУВА на должникот {{ debtor.name|b }}, во рок од три дена по приемот на овој налог да му исплати на извршителот {{ enforcement_agent|b }}, во име и за сметка на доверителот, врз основа на извршна исправа {{ enforcement_basis_ref|b }}, и тоа:
- износ од {{ principal|money }} на име главен долг;
- износ од {{ interest|money }} на име споредни побарувања, како камата пресметана до денот на наплатата и др.;
- износ од {{ costs_basis|money }} на име трошоци на постапката според извршната исправа и
- трошоците на извршувањето, кои ќе бидат определени по спроведување на извршувањето со посебен заклучок, а кои до издавањето на овој налог изнесуваат {{ costs|money }}.
Исплатата да се изврши на трансакциска сметка на извршителот {{ enforcement_agent|b }} со бр. {{ executor_account.account_number|b }} што се води кај {{ executor_account.bank_name|b }}, даночен број {{ executor_account.tax_id|b }}.
Доколку должникот не го плати долгуваниот износ во предвидениот рок, ќе се пристапи кон попис, процена и пленидба на предметите во присуство на овластен проценител.
Му се забранува на должникот да ги отуѓува и/или оптоварува односно прикрива неговите ствари. Постапувањето спротивно на оваа забрана ќе резултира со кривично правни последици.
Му се укажува на должникот дека е должен да го извести извршителот доколку го намирил долгот кон доверителот согласно извршната исправа.
## I. ТРОШОЦИ НА ИЗВРШУВАЊЕ, кои до изготвувањето на овој налог изнесуваат:
@ 1. Надоместок за обработка на предметот со вклучен ДДВ 18% | {{ costs_processing|money }}
@ 2. Надоместок за спроведени извршни дејствија со вклучен ДДВ 18% | {{ costs_actions|money }}
@ 3. Награда со вклучен ДДВ 18% | {{ costs_reward|money }}
@ 4. Надоместок за трошоци | {{ costs_expenses|money }}
@ ВКУПНО ТРОШОЦИ НА ИЗВРШУВАЊЕ | {{ costs|money }}
## II. Трошоци за застапување на доверител од адвокат по АТ
@ Трошоци за застапување | {{ attorney_costs|money }}
@ ВКУПНО ИЗВРШНИ ТРОШОЦИ | {{ costs_total_exec|money }}
## III. Побарувања според извршна исправа
@ Главен долг | {{ principal|money }}
@ Камата на главен долг | {{ interest|money }}
@ Трошоци според извршна исправа | {{ costs_basis|money }}
@ ВКУПНО ПОБАРУВАЊА СПОРЕД ИЗВРШНА ИСПРАВА | {{ claims_total|money }}
@ Вкупно за плаќање по сите основи | {{ total|money }}
НАПОМЕНА: Пресметаната камата на побарувањата е извршена: за главниот долг/главните долгови со почетна дата утврдена во извршната исправа. Каматата е пресметана до денот на изготвувањето на овој налог и тоа: за периодот до 01.02.2010 година согласно ЗВСЗК (Закон за висина на стапката на затезната камата), после 01.02.2010 година е пресметана казнена камата по референтна стапка на Народна банка на Република Северна Македонија зголемена за 8 (осум) процентни поени за физичко лице или 10 (десет) процентни поени за правно лице.
---
!sign {{ enforcement_agent|b }}
Правна поука: Против овој налог може да се поднесе приговор до {{ court_area|b }} во рок од три дена од денот на приемот на налогот, согласно одредбите од член 86 од Законот за извршување.
""",
    "bank_order": """
* ИЗВРШИТЕЛ
именуван за подрачјето
на {{ court_area|b }}
^ Образец бр.49
^ И.бр. {{ case_number|b }}
{{ preamble(enforcement_agent, executor_city, creditor, enforcement_basis_ref, debtor, amount, issue_date) }}
# НАЛОГ
за извршување врз побарување по сметка кај банка на физичко лице
(врз основа на член 149 став (1) од Законот за извршување)
СЕ НАЛОЖУВА на банката {{ bank_name|b }} кај која должникот {{ debtor.name|b }} има парично побарување по сметката бр. {{ account_number|b }} паричниот износ од {{ amount|money }}, од кој износ {{ amount_costs|money }} се на име трошоци за извршувањето; {{ amount_basis_costs|money }} се на име трошоци определени во извршната исправа; {{ amount_interest|money }} се на име камата до денот на изготвување на налогот, а која продолжува да тече до денот на наплатата, за кој е издаден овој налог за извршување, да го исплати на сметката на извршителот {{ enforcement_agent|b }}, даночен број {{ executor_account.tax_id|b }}, што се води кај {{ executor_account.bank_name|b }}, уплатна сметка {{ executor_account.account_number|b }}.
На должникот му се забранува да врши наплата на ова побарување или со него да располага.
Овој налог има дејство на забрана како и дејство на пренос заради наплата.
При спроведувањето на извршувањето извршителот е должен да внимава на ограничувањето на извршувањето од член 117 од Законот за извршување.
НАПОМЕНА: Пресметаната камата на побарувањата е извршена: за главниот долг/главните долгови со почетна дата утврдена во извршната исправа, до денот на изготвувањето на овој налог, а после 01.02.2010 година е пресметана казнена камата по референтна стапка на Народна банка на Република Северна Македонија зголемена за 8 (осум) процентни поени за физички лица или 10 (десет) процентни поени за правни лица.
---
!sign {{ enforcement_agent|b }}
Правна поука: Против овој налог може да се поднесе приговор до {{ court_area|b }} во рок од три дена од денот на приемот на налогот, согласно одредбите од член 86 од Законот за извршување.
""",
    "employer_request": """
* ИЗВРШИТЕЛ
именуван за подрачјето
на {{ court_area|b }}
^ Образец бр.45
^ И.бр. {{ case_number|b }}
{{ preamble(enforcement_agent, executor_city, creditor, enforcement_basis_ref, debtor, total, issue_date, "поднесува:") }}
# БАРАЊЕ
за информација од работодавач
(врз основа на член 143 став (1) од Законот за извршување)
Врз основа на член 143 став (1) од Законот за извршување, поднесувам барање до работодавач {{ employer_name|b }} со адреса {{ employer_address|b }}, со кое барам да ми доставите информација за висината на платата на должникот {{ debtor.name|b }} во рок од {{ response_deadline_days|b }} дена.
Се предупредува работодавецот дека доколку во посочениот рок не постапи по барањето на извршителот или достави неточна информација извршителот до судот ќе достави барање да Ви изрече парична казна во висина од 20.000,00 до 80.000,00 денари за одговорното лице во правното лице и од 100.000,00 до 30.000.000,00 денари за правното лице согласно член 230 од Законот за извршување.
---
!sign {{ enforcement_agent|b }}
""",
    # ------------------------------------------------------------------ illustrative (no official form / not yet modelled)
    "conclusion": """
# ЗАКЛУЧОК ЗА СПРОВЕДУВАЊЕ НА ИЗВРШУВАЊЕТО
{{ issuing_office|b }}
@ Број на предмет | {{ case_number|b }}
@ Датум | {{ issue_date|date }}
## Должник
@ Име и презиме | {{ debtor.name|b }}
@ ЕМБГ | {{ debtor.embg|b }}
## Одлука
Се определува спроведување на извршувањето со следната мерка: {{ measure|measure }}.
@ Износ за наплата | {{ amount_to_collect|money }}
Против овој заклучок може да се поднесе приговор во рок од три дена од денот на приемот на заклучокот.
---
!sign {{ enforcement_agent|b }}
""",
    "record": """
# ЗАПИСНИК ЗА СПРОВЕДЕНО ИЗВРШУВАЊЕ
{{ issuing_office|b }}
@ Број на предмет | {{ case_number|b }}
@ Датум на дејствието | {{ action_date|date }}
@ Место | {{ location|b }}
## Должник
@ Име и презиме | {{ debtor.name|b }}
@ ЕМБГ | {{ debtor.embg|b }}
## Попишани предмети
{% for item in seized_items %}
- {{ item }}
{% endfor %}
@ Проценета вредност | {{ estimated_value|money }}
## Присутни сведоци
{% for w in witnesses %}
- {{ w }}
{% endfor %}
---
!sign {{ enforcement_agent|b }}
""",
    "bank_response": """
# ОДГОВОР НА БАНКА НА БАРАЊЕ ЗА БЛОКАДА
{{ bank_name|b }}
@ Број на предмет | {{ case_number|b }}
@ Датум на барањето | {{ request_date|date }}
@ Датум на одговорот | {{ issue_date|date }}
@ Извршител | {{ enforcement_agent|b }}
## Клиент
@ Име и презиме | {{ debtor.name|b }}
@ ЕМБГ | {{ debtor.embg|b }}
@ Сметка | {{ account_number|b }}
## Состојба
@ Побаран износ | {{ requested_amount|money }}
@ Расположливо салдо | {{ balance|money }}
@ Блокиран износ | {{ blocked_amount|money }}
""",
    "employer_response": """
# ОДГОВОР НА РАБОТОДАВАЧ
{{ employer_name|b }}
@ ЕДБ на работодавачот | {{ employer_tax_id|b }}
@ Број на предмет | {{ case_number|b }}
@ Датум на барањето | {{ request_date|date }}
@ Датум на одговорот | {{ issue_date|date }}
## Вработен
@ Име и презиме | {{ debtor.name|b }}
@ ЕМБГ | {{ debtor.embg|b }}
@ Месечна плата | {{ monthly_salary|money }}
## Запрека
@ Побаран износ | {{ requested_amount|money }}
@ Месечно задржување | {{ monthly_deduction|money }}
""",
    "cadastre_extract": """
# ИМОТЕН ЛИСТ - ИЗВОД
Агенција за катастар на недвижности
@ Број на барање | {{ case_number|b }}
@ Датум на издавање | {{ issue_date|date }}
@ Број на имот | {{ property_id|b }}
@ Катастарска општина | {{ cadastral_municipality|b }}
## Сопственик
@ Име и презиме | {{ owner.name|b }}
@ ЕМБГ | {{ owner.embg|b }}
@ Удел | {{ ownership_share|b }}
## Товари и ограничувања
{% for e in encumbrances %}
- {{ e.kind|b }} (предмет {{ e.case_number|b }})
{% else %}
Нема запишани товари.
{% endfor %}
""",
}

PREAMBLE = """{% macro preamble(agent, city, creditor, basis, debtor, amount, date_, tail="го издава следниот:") -%}
Извршителот {{ agent|b }} од {{ city|b }} врз основа на барањето за спроведување на извршување од доверителот {{ creditor.name|b }} со ЕМБС/ЕДБ {{ creditor.tax_id|b }} и седиште на {{ creditor.address|b }}, засновано на извршната исправа {{ basis|b }}, против должникот {{ debtor.name|b }} со ЕМБГ {{ debtor.embg|b }} и живеалиште/престојувалиште на {{ debtor.address|b }}, за спроведување на извршување во вредност на {{ amount|money }}, на ден {{ date_|date }} година {{ tail }}
{%- endmacro %}
"""


def _derived(data: dict) -> dict:
    """Sums the form prints in its own lines (computed from the stored parts, never stored twice)."""
    def v(path):
        m = data.get(path) or {}
        return Decimal(m["value"]) if m.get("value") not in (None, "") else None

    def total(*paths):
        vals = [v(p) for p in paths]
        return None if all(x is None for x in vals) else sum((x for x in vals if x is not None), Decimal(0))

    def m(x):
        return {"value": None if x is None else str(x), "currency": "МКД"}
    return {"costs_total_exec": m(total("costs", "attorney_costs")),
            "claims_total": m(total("principal", "interest", "costs_basis"))}


def render_text(doc_type: str, data: dict) -> str:
    ctx = {**data, **_derived(data)} if doc_type == "enforcement_order" else data
    return ENV.from_string(PREAMBLE + TEMPLATES[doc_type]).render(**ctx).strip() + "\n"
