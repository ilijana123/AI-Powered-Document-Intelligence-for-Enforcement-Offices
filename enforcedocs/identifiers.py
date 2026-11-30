"""IBAN, tax-number and case-number checks."""
from __future__ import annotations

import random
import re
from typing import Optional

from . import config
from .names import normalize

IBAN_LENGTH = {"MK": 19}


def _mod97(iban: str) -> int:
    s = iban[4:] + iban[:4]
    return int("".join(str(int(c, 36)) for c in s)) % 97


def iban_clean(s: Optional[str]) -> str:
    return re.sub(r"\s+", "", s or "").upper()


def iban_valid(s: Optional[str]) -> bool:
    i = iban_clean(s)
    return bool(re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]+", i)) and len(i) == IBAN_LENGTH.get(i[:2], len(i)) and _mod97(i) == 1


def make_iban(rng: random.Random, bank_code: str) -> str:
    bban = bank_code + "".join(str(rng.randint(0, 9)) for _ in range(12))  # 3 bank + 10 account + 2 national digits
    check = 98 - _mod97("MK00" + bban)
    return f"MK{check:02d}{bban}"


def bank_code_of(iban: Optional[str]) -> Optional[str]:
    i = iban_clean(iban)
    return i[4:7] if len(i) == 19 else None


def expected_bank_code(bank_name: Optional[str]) -> Optional[str]:
    table = {normalize(k): v for k, v in config.BANK_CODES.items()}
    return table.get(normalize(bank_name))


def tax_id_ok(s: Optional[str]) -> bool:
    return bool(re.fullmatch(config.TAX_ID_PATTERN, s or ""))


def case_number_ok(s: Optional[str]) -> bool:
    return bool(re.fullmatch(config.CASE_NUMBER_PATTERN, "".join(normalize(s).split())))
