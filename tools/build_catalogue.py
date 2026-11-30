"""Build forms/catalogue.json + forms/catalogue.md from the OCR text of the Ministry bylaws (forms 1-99).
Run after: python tools/ocr_pdf.py <bylaws.pdf> data/ocr/bylaws
Titles are heuristic (OCR), so the catalogue is a working index, not an authoritative list."""
import glob, json, re
from pathlib import Path

OCR = Path("data/ocr/bylaws")
OVERRIDES = {13: 11, 133: 84}        
ROLES = {"debtor": "должник", "creditor": "доверител", "bank": "банка", "employer": "работодавач", "court": "суд",
         "cadastre": "катастар", "witness": "сведок", "buyer": "купувач", "bidder": "понудувач", "heir": "наследник"}

pages = {int(p[-8:-4]): Path(p).read_text(encoding="utf-8") for p in sorted(glob.glob(str(OCR / "p*.txt")))}
starts: dict[int, int] = {}
for n, t in pages.items():
    if n > 155:
        break
    m = re.search(r"Образец\s*(?:бр\.?)?\s*([\dВ]{1,3})", t[:700])
    if m:
        num = OVERRIDES.get(n) or int(m.group(1))
        starts.setdefault(num, n)
assert sorted(starts) == list(range(1, 100)), [i for i in range(1, 100) if i not in starts]

def spaced(s: str) -> str: 
    return re.sub(r"(?<=\w) (?=\w( |$))", "", s) if re.fullmatch(r"(?:\S ){3,}\S", s.strip()) else s

def is_caps(line: str) -> bool:
    letters = [c for c in line if c.isalpha()]
    return len(letters) >= 4 and sum(c.isupper() for c in letters) / len(letters) > 0.85

order = sorted(starts, key=starts.get)
cat = []
for i, num in enumerate(order):
    a, b = starts[num], (starts[order[i + 1]] - 1 if i + 1 < len(order) else 155)
    text = "\n".join(pages[p] for p in range(a, b + 1))
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    norm = [spaced(l) for l in lines[:45]]
    k = next((j for j, l in enumerate(norm) if is_caps(l) and "ИЗВРШИТЕЛ" not in l and "ОСНОВНИОТ" not in l.upper()), None)
    parts = []
    if k is not None:
        parts = [norm[k]]
        for l in norm[k + 1:k + 4]:  
            if l.startswith("(") or not (l.upper().startswith("ЗА ") or is_caps(l)):
                break
            parts.append(l)
    title = " ".join(parts)
    basis = next((l for l in lines[:50] if l.startswith(("(врз основа", "(согласно", "(врз осн"))), "")
    cat.append({"form": num, "pages": [a, b], "title": title, "legal_basis_hint": basis,
                "roles": [k for k, w in ROLES.items() if w in text.lower()],
                "has_table": bool(re.search(r"Р\.?\s?бр|Ред\.?\s?бр", text)),
                "ocr_chars": len(text)})
cat.sort(key=lambda x: x["form"])
Path("forms").mkdir(exist_ok=True)
Path("forms/catalogue.json").write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")
md = ["# Catalogue of the 99 enforcement forms (OCR-derived; titles are heuristic)\n", "| № | Pages | Title | Roles | Table |", "|---|---|---|---|---|"]
for c in cat:
    md.append(f"| {c['form']} | {c['pages'][0]}-{c['pages'][1]} | {c['title'] or '?'} | {', '.join(c['roles'])} | {'yes' if c['has_table'] else ''} |")
Path("forms/catalogue.md").write_text("\n".join(md) + "\n", encoding="utf-8")
print(len(cat), "forms;", sum(not c["title"] for c in cat), "without a title")
