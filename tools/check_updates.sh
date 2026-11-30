#!/bin/sh
# Manual dependency check: outdated Python packages plus the system tools that pip cannot see.
set -e
cd "$(dirname "$0")/.."
echo "== Python packages (outdated)"; .venv/bin/pip list --outdated
echo; echo "== Locked (requirements.txt) vs installed"
.venv/bin/python - <<'PY'
import re, subprocess
norm = lambda l: re.sub(r"[-_.]+", "-", l.split("#")[0].strip().lower())
locked = {norm(l) for l in open("requirements.txt") if "==" in l}
installed = {norm(l) for l in subprocess.check_output([".venv/bin/pip", "freeze"], text=True).splitlines() if "==" in l}
diff = sorted(locked ^ installed)
print("in sync" if not diff else "differences (lock vs venv): " + ", ".join(diff))
PY
echo; echo "== Holidays for next year"; PYTHONPATH=. .venv/bin/python tools/holiday_report.py || true
echo; echo "== Tesseract"; tesseract --version | head -1; brew outdated tesseract tesseract-lang 2>/dev/null || true
