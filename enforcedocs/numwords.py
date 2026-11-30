"""Macedonian amount in words <-> number (0 .. 999,999,999 denars + cents as NN/100).

Written from general knowledge of Macedonian numerals; have a native speaker confirm the wording
(gender agreement, 'и' placement) against the forms. The parser ignores 'и' and word order within a
group, so it tolerates the variations.
"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Optional

from .names import normalize

_U = ["", "еден", "два", "три", "четири", "пет", "шест", "седум", "осум", "девет", "десет", "единаесет", "дванаесет",
      "тринаесет", "четиринаесет", "петнаесет", "шеснаесет", "седумнаесет", "осумнаесет", "деветнаесет"]
_UF = list(_U)
_UF[1], _UF[2] = "една", "две"
_T = {2: "дваесет", 3: "триесет", 4: "четириесет", 5: "педесет", 6: "шеесет", 7: "седумдесет", 8: "осумдесет", 9: "деведесет"}
_H = {1: "сто", 2: "двесте", 3: "триста", 4: "четиристотини", 5: "петстотини", 6: "шестотини", 7: "седумстотини",
      8: "осумстотини", 9: "деветстотини"}

_VALUES: dict[str, int] = {}
for _i, _w in enumerate(_U):
    if _w:
        _VALUES[normalize(_w)] = _i
_VALUES[normalize("една")] = 1
_VALUES[normalize("едно")] = 1
_VALUES[normalize("две")] = 2
_VALUES.update({normalize(w): t * 10 for t, w in _T.items()})
_VALUES.update({normalize(w): h * 100 for h, w in _H.items()})
_SCALES = {normalize("илјада"): 1000, normalize("илјади"): 1000, normalize("милион"): 10**6, normalize("милиони"): 10**6}
_IGNORE = {normalize(w) for w in ("и", "денар", "денари", "МКД", "ден")}


def _below_1000(n: int, fem: bool) -> list[str]:
    units, out = (_UF if fem else _U), []
    h, r = divmod(n, 100)
    if h:
        out.append(_H[h])
    if 0 < r < 20:
        out.append(units[r])
    elif r:
        out.append(_T[r // 10])
        if r % 10:
            out.append(units[r % 10])
    return out


def _and(parts: list[str]) -> list[str]:
    return parts[:-1] + ["и", parts[-1]] if len(parts) > 1 else parts


def to_words(value: Decimal) -> str:
    value = value.quantize(Decimal("0.01"))
    whole, cents = int(value), int((value - int(value)) * 100)
    assert 0 <= whole < 10**9
    m, k, rest = whole // 10**6, (whole // 1000) % 1000, whole % 1000
    out: list[str] = []
    if m:
        out += ["еден", "милион"] if m == 1 else _and(_below_1000(m, False)) + ["милиони"]
    if k:
        out += ["илјада"] if k == 1 else _and(_below_1000(k, True)) + ["илјади"]
    if rest:
        part = _below_1000(rest, False)
        out += (["и"] + part) if out and len(part) == 1 else _and(part)
    if not out:
        out = ["нула"]
    return f"{' '.join(out)} денари и {cents:02d}/100"


def parse_words(text: Optional[str]) -> Optional[Decimal]:
    """Value of an amount in words, or None when it cannot be parsed (treat as unverifiable, not as a mismatch)."""
    if not text:
        return None
    cents = Decimal(0)
    m = re.search(r"(\d{1,2})\s*/\s*100", text)
    if m:
        cents, text = Decimal(int(m.group(1))) / 100, text[:m.start()] + text[m.end():]
    tokens = [t for t in (normalize(t) for t in re.findall(r"[^\W\d_]+", text)) if t not in _IGNORE]
    if not tokens:
        return None
    if tokens == [normalize("нула")]:
        return cents
    total, current = 0, 0
    for t in tokens:
        if t in _SCALES:
            total += (current or 1) * _SCALES[t]
            current = 0
        elif t in _VALUES:
            current += _VALUES[t]
        else:
            return None
    return Decimal(total + current) + cents
