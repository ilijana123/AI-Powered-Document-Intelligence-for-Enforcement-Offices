"""OCR every page of a PDF with Tesseract (Macedonian), in parallel; writes one .txt per page.
Usage: python tools/ocr_pdf.py <pdf> <out_dir> [--dpi 200] [--lang mkd] [--jobs 8]
Output stays local (data/ is git-ignored); never send real documents to an external OCR service."""
import argparse, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pymupdf

ap = argparse.ArgumentParser()
ap.add_argument("pdf"); ap.add_argument("out")
ap.add_argument("--dpi", type=int, default=200); ap.add_argument("--lang", default="mkd"); ap.add_argument("--jobs", type=int, default=8)
a = ap.parse_args()
out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
n = len(pymupdf.open(a.pdf))

def work(i: int) -> int:
    dest = out / f"p{i + 1:04d}.txt"
    if dest.exists():
        return i
    with tempfile.TemporaryDirectory() as t:
        png = Path(t) / "p.png"
        pymupdf.open(a.pdf)[i].get_pixmap(dpi=a.dpi).save(png)
        r = subprocess.run(["tesseract", str(png), "stdout", "-l", a.lang, "--psm", "4"], capture_output=True, text=True)
        dest.write_text(r.stdout, encoding="utf-8")
    return i

with ThreadPoolExecutor(a.jobs) as ex:
    for k, _ in enumerate(ex.map(work, range(n)), 1):
        if k % 25 == 0 or k == n:
            print(f"{k}/{n}", flush=True)
