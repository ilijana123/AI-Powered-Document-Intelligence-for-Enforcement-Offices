"""List the public holidays the `holidays` package gives for a year and flag the ones it only ESTIMATES (lunar dates).
Usage: python tools/holiday_report.py [year]      (default: next calendar year)
Exit code 1 when estimated dates exist that holiday_overrides.json does not yet confirm: used by the yearly CI reminder.
After checking an estimated date against the official list: if it is right, add it to "confirmed" below by recording it in
holiday_overrides.json under "add" (harmless duplicate); if it is wrong, put the wrong date in "remove" and the right one in "add"."""
import sys
from datetime import date

from enforcedocs import calendar_mk

year = int(sys.argv[1]) if len(sys.argv) > 1 else date.today().year + 1
add, remove = calendar_mk._overrides()
raw = calendar_mk.package_holidays(year)
unconfirmed = []
print(f"Package holidays for {year} ({len(raw)}):")
for d, name in sorted(raw.items()):
    estimated = "проценето" in name.lower()
    status = ""
    if estimated:
        status = "CONFIRMED in overrides" if d in add else "REMOVED by override" if d in remove else "ESTIMATED - verify"
        if status == "ESTIMATED - verify":
            unconfirmed.append(d)
    print(f"  {d} {d.strftime('%a')}  {name}  {status}")
if len(raw) < 8:
    print(f"WARNING: only {len(raw)} holidays: the package may have no data for {year}")
    sys.exit(2)
if unconfirmed:
    print(f"\n{len(unconfirmed)} estimated date(s) need checking against the official list: {', '.join(map(str, unconfirmed))}")
    sys.exit(1)
