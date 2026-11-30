"""EMBG (Macedonian unique master citizen number) generation and validation.

Source: Law on the Personal Identification Number of Citizens (Sl. vesnik 36/92), art. 2 (structure)
and art. 4 (registration areas). No rules from the former Yugoslav JMBG standard are used.

Layout: DDMMYYY RR BBB K  (13 digits)
  DDMM    day and month of birth
  YYY     last three digits of the birth year (>= 800 read as 1800s-1900s, else 2000s;
          the Law gives only "3 digits", the century is resolved by this convention)
  RR      register number of the registration area, config.REGION_RANGE (41-49, art. 4)
  BBB     sex and serial number: 000-499 male / 500-999 female (art. 2)
  K       control digit, any digit 0-9. The Law (art. 3(2)) says it is "determined by an electronic
          computer" and gives no formula, so it is not verified; the format check guarantees 0-9.
          The generator writes a random digit.
"""
from __future__ import annotations

import random
import re
from datetime import date
from typing import Optional

from . import config

HARD_PROBLEMS = ("format", "date", "future", "age")  # any of these makes the number invalid

_EMBG_RE = re.compile(r"[0-9]{13}")  # ASCII digits only (\d also matches Unicode digits)


def normalize(embg: Optional[str]) -> Optional[str]:
    """Strip whitespace and hyphens that OCR/typing add; other characters are kept."""
    if embg is None:
        return None
    return re.sub(r"[\s\-]", "", embg)


def birth_date(embg: str) -> Optional[date]:
    dd, mm, yyy = int(embg[0:2]), int(embg[2:4]), int(embg[4:7])
    try:
        return date(1000 + yyy if yyy >= 800 else 2000 + yyy, mm, dd)
    except ValueError:
        return None


def years_between(start: date, end: date) -> int:
    return end.year - start.year - ((end.month, end.day) < (start.month, start.day))


def problems(embg: Optional[str], ref: Optional[date] = None) -> list[str]:
    """All problems found. Hard ones (HARD_PROBLEMS) invalidate; 'region' is reported separately."""
    ref = ref or date.today()
    embg = normalize(embg)
    if not embg or not _EMBG_RE.fullmatch(embg):  # also guarantees K is a digit 0-9
        return ["format"]
    out = []
    dob = birth_date(embg)
    if dob is None:
        out.append("date")
    elif dob > ref:
        out.append("future")
    elif years_between(dob, ref) > config.MAX_PLAUSIBLE_AGE:
        out.append("age")
    if not config.REGION_RANGE[0] <= int(embg[7:9]) <= config.REGION_RANGE[1]:
        out.append("region")
    return out


def is_valid(embg: Optional[str], ref: Optional[date] = None) -> bool:
    return not any(p in HARD_PROBLEMS for p in problems(embg, ref))


def gender(embg: str) -> str:
    return "M" if int(embg[9:12]) < 500 else "F"


def generate(rng: random.Random, dob: date, female: bool) -> str:
    region = rng.randint(*config.REGION_RANGE)
    seq = rng.randint(500, 999) if female else rng.randint(0, 499)
    return f"{dob.day:02d}{dob.month:02d}{dob.year % 1000:03d}{region:02d}{seq:03d}{rng.randint(0, 9)}"


def random_dob(rng: random.Random, y0: int = 1950, y1: int = 2001) -> date:
    start, end = date(y0, 1, 1).toordinal(), date(y1, 12, 31).toordinal()
    return date.fromordinal(rng.randint(start, end))