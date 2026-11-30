"""Pydantic schemas (Phase 0): one per document type, sharing a common core.

Every field is optional so that a document with a missing field can still be parsed;
completeness is enforced by the explicit MANDATORY lists, which feed the MISSING_FIELD rule.
Paths in MANDATORY use dots ("debtor.embg").
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, ClassVar, Literal, Optional

from pydantic import BaseModel, ConfigDict


class Money(BaseModel):
    value: Optional[Decimal] = None
    currency: Optional[str] = None


class Person(BaseModel):
    name: Optional[str] = None
    embg: Optional[str] = None
    address: Optional[str] = None
    gender: Optional[Literal["M", "F"]] = None  # only where a document states it; checked against the EMBG


class Creditor(BaseModel):
    name: Optional[str] = None
    tax_id: Optional[str] = None
    address: Optional[str] = None


class ExecutorAccount(BaseModel):
    """Executor's transaction account the debtor pays into (Образец 20, 49)."""
    account_number: Optional[str] = None
    bank_name: Optional[str] = None
    tax_id: Optional[str] = None


class Encumbrance(BaseModel):
    case_number: Optional[str] = None
    kind: Optional[str] = None


class DocBase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    DOC_TYPE: ClassVar[str]
    MANDATORY: ClassVar[tuple[str, ...]] = ()
    SOURCE_FORM: ClassVar[Optional[int]] = None   # official form (Образец бр.) the template reproduces; None = illustrative
    case_number: Optional[str] = None
    issue_date: Optional[date] = None
    issuing_office: Optional[str] = None   # free-text header used by the illustrative (non-official) templates
    enforcement_agent: Optional[str] = None
    court_area: Optional[str] = None       # "именуван за подрачјето на Основниот суд ..." (official form header)
    executor_city: Optional[str] = None    # "Извршителот ... од <city>"


class EnforcementOrder(DocBase):
    """Образец бр.20, НАЛОГ ЗА ИЗВРШУВАЊЕ (чл. 96 ЗИ). Fixed text, not fields: payment within three days, objection within
    three days (чл. 86)."""
    DOC_TYPE = "enforcement_order"
    SOURCE_FORM: ClassVar[Optional[int]] = 20
    MANDATORY = ("case_number", "issue_date", "enforcement_agent", "court_area", "executor_city", "creditor.name",
                 "debtor.name", "debtor.embg", "enforcement_basis_ref", "principal.value", "interest.value",
                 "costs_basis.value", "costs.value", "total.value", "executor_account.account_number")
    doc_type: Literal["enforcement_order"] = "enforcement_order"
    creditor: Creditor = Creditor()
    debtor: Person = Person()
    enforcement_basis_ref: Optional[str] = None
    executor_account: ExecutorAccount = ExecutorAccount()
    principal: Money = Money()                # главен долг
    interest: Money = Money()                 # споредни побарувања (камата)
    costs_basis: Money = Money()              # трошоци на постапката според извршната исправа
    costs_processing: Money = Money()         # 1. надоместок за обработка на предметот (со ДДВ)
    costs_actions: Money = Money()            # 2. надоместок за спроведени извршни дејствија (со ДДВ)
    costs_reward: Money = Money()             # 3. награда (со ДДВ)
    costs_expenses: Money = Money()           # 4. надоместок за трошоци
    costs: Money = Money()                    # ВКУПНО ТРОШОЦИ НА ИЗВРШУВАЊЕ = 1+2+3+4
    attorney_costs: Money = Money()           # трошоци за застапување од адвокат по АТ
    total: Money = Money()                    # вкупно за плаќање по сите основи
    total_in_words: Optional[str] = None      # NOT on the official form; kept for documents that state amounts in words


class Conclusion(DocBase):
    DOC_TYPE = "conclusion"
    MANDATORY = ("case_number", "issue_date", "enforcement_agent", "debtor.name", "debtor.embg", "measure",
                 "amount_to_collect.value")
    doc_type: Literal["conclusion"] = "conclusion"
    debtor: Person = Person()
    measure: Optional[Literal["account_garnishment", "salary_garnishment", "property_seizure",
                              "real_estate_annotation"]] = None
    amount_to_collect: Money = Money()


class Record(DocBase):
    DOC_TYPE = "record"
    MANDATORY = ("case_number", "action_date", "enforcement_agent", "debtor.name", "debtor.embg", "location")
    doc_type: Literal["record"] = "record"
    action_date: Optional[date] = None
    location: Optional[str] = None
    debtor: Person = Person()
    seized_items: list[str] = []
    estimated_value: Money = Money()
    witnesses: list[str] = []


class BankResponse(DocBase):
    DOC_TYPE = "bank_response"
    MANDATORY = ("case_number", "issue_date", "request_date", "bank_name", "account_number", "debtor.name",
                 "debtor.embg", "requested_amount.value", "balance.value", "blocked_amount.value")
    doc_type: Literal["bank_response"] = "bank_response"
    request_date: Optional[date] = None   # issue_date is the date of the response
    bank_name: Optional[str] = None
    account_number: Optional[str] = None
    debtor: Person = Person()
    requested_amount: Money = Money()
    balance: Money = Money()
    blocked_amount: Money = Money()


class EmployerResponse(DocBase):
    DOC_TYPE = "employer_response"
    MANDATORY = ("case_number", "issue_date", "request_date", "employer_name", "debtor.name", "debtor.embg",
                 "requested_amount.value", "monthly_salary.value", "monthly_deduction.value")
    doc_type: Literal["employer_response"] = "employer_response"
    request_date: Optional[date] = None
    employer_name: Optional[str] = None
    employer_tax_id: Optional[str] = None
    debtor: Person = Person()
    requested_amount: Money = Money()
    monthly_salary: Money = Money()
    monthly_deduction: Money = Money()


class CadastreExtract(DocBase):
    DOC_TYPE = "cadastre_extract"
    MANDATORY = ("case_number", "issue_date", "property_id", "cadastral_municipality", "owner.name", "owner.embg")
    doc_type: Literal["cadastre_extract"] = "cadastre_extract"
    property_id: Optional[str] = None
    cadastral_municipality: Optional[str] = None
    owner: Person = Person()
    ownership_share: Optional[str] = None
    encumbrances: list[Encumbrance] = []


class BankOrder(DocBase):
    """Образец бр.49, НАЛОГ за извршување врз побарување по сметка кај банка на физичко лице (чл. 149 ст. 1 ЗИ)."""
    DOC_TYPE = "bank_order"
    SOURCE_FORM: ClassVar[Optional[int]] = 49
    MANDATORY = ("case_number", "issue_date", "enforcement_agent", "court_area", "executor_city", "debtor.name",
                 "debtor.embg", "bank_name", "account_number", "amount.value", "executor_account.account_number")
    doc_type: Literal["bank_order"] = "bank_order"
    creditor: Creditor = Creditor()
    debtor: Person = Person()
    enforcement_basis_ref: Optional[str] = None
    bank_name: Optional[str] = None
    account_number: Optional[str] = None      # the debtor's account at the bank
    amount: Money = Money()                   # паричниот износ што се исплаќа
    amount_costs: Money = Money()             # од кој: трошоци за извршувањето
    amount_basis_costs: Money = Money()       # од кој: трошоци определени во извршната исправа
    amount_interest: Money = Money()          # од кој: камата до денот на изготвување на налогот
    executor_account: ExecutorAccount = ExecutorAccount()


class EmployerRequest(DocBase):
    """Образец бр.45, БАРАЊЕ за информација од работодавач (чл. 143 ст. 1 ЗИ)."""
    DOC_TYPE = "employer_request"
    SOURCE_FORM: ClassVar[Optional[int]] = 45
    MANDATORY = ("case_number", "issue_date", "enforcement_agent", "court_area", "executor_city", "debtor.name",
                 "debtor.embg", "employer_name", "response_deadline_days")
    doc_type: Literal["employer_request"] = "employer_request"
    creditor: Creditor = Creditor()
    debtor: Person = Person()
    enforcement_basis_ref: Optional[str] = None
    total: Money = Money()
    employer_name: Optional[str] = None
    employer_address: Optional[str] = None
    response_deadline_days: Optional[int] = None   # "во рок од __ дена": set by the executor on each request


DOC_MODELS: dict[str, type[DocBase]] = {m.DOC_TYPE: m for m in
                                        (EnforcementOrder, Conclusion, Record, BankOrder, BankResponse, EmployerRequest,
                                         EmployerResponse, CadastreExtract)}

# Which field holds the "person under enforcement" in each type.
PERSON_FIELD = {"cadastre_extract": "owner"}


def person_path(doc_type: str) -> str:
    return PERSON_FIELD.get(doc_type, "debtor")


def person_of(doc: DocBase) -> Person:
    return getattr(doc, PERSON_FIELD.get(doc.DOC_TYPE, "debtor"))


def get_path(data: Any, path: str) -> Any:
    for part in path.split("."):
        if data is None:
            return None
        data = data.get(part) if isinstance(data, dict) else getattr(data, part, None)
    return data


def set_path(data: dict, path: str, value: Any) -> None:
    *head, last = path.split(".")
    for part in head:
        data = data[part]
    data[last] = value


def is_blank(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, tuple)) and not v)
