#!/usr/bin/env python3
"""
Build workers_YYYY.json and school_YYYY.json from the sourced calendars in tools/calendars/.

Every period in tools/calendars/<country>.json carries its source URL and a status:
"official" (published, or fixed by law) or "estimated" (derived from the usual pattern).
Estimated periods get "provisional": true in the seed data and are marked in the app.

When a ministry publishes a new calendar: edit the JSON (dates, status, source), then run
    python3 tools/build_calendars.py            # all countries
    python3 tools/build_calendars.py pl si      # some of them
and bump SEED_VERSION in src/db/store.js.

tools/calendars/students.json holds the lecture-free periods of the Swiss and German
universities for 2027 and 2028 ("students" on the command line); 2026 stays as it is.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CALENDARS = ROOT / "tools" / "calendars"
OUT = ROOT / "src" / "db" / "seed" / "holidays"
YEARS = (2026, 2027, 2028)


def to_holidays(periods, holiday_type):
    """Validate one region's or university's periods and convert them to the seed format."""
    periods = sorted(periods, key=lambda h: h["start"])
    for a, b in zip(periods, periods[1:]):
        if a["end"] >= b["start"]:
            raise ValueError(f"{a} overlaps {b}")
    holidays = []
    for p in periods:
        if p["end"] < p["start"] or p["status"] not in ("official", "estimated") or not p["source"]:
            raise ValueError(f"invalid period {p}")
        holiday = {"name": p["name"], "start": p["start"], "end": p["end"], "type": holiday_type}
        if p["status"] == "estimated":
            holiday["provisional"] = True
        holidays.append(holiday)
    return holidays


def touches(period, year):
    return period["start"] <= f"{year}-12-31" and period["end"] >= f"{year}-01-01"


def build_students():
    data = json.loads((CALENDARS / "students.json").read_text(encoding="utf-8"))["entries"]
    for country in ("ch", "de"):
        path = OUT / country / "students.json"
        entries = [e for e in json.loads(path.read_text(encoding="utf-8")) if e["year"] not in (2027, 2028)]
        for year in (2027, 2028):
            for uni in dict.fromkeys(e["gemeinde_id"] for e in entries if e["year"] == 2026):
                periods = [h for h in data if h["gemeinde_id"] == uni and touches(h, year)]
                if not periods:
                    raise ValueError(f"{uni} {year}: no data")
                entries.append({"gemeinde_id": uni, "year": year, "category": "student",
                                "holidays": to_holidays(periods, "vacation")})
        path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"  {path.relative_to(ROOT)}: {len(entries)} entries")


def build(country):
    data = json.loads((CALENDARS / f"{country}.json").read_text(encoding="utf-8"))
    regions = sorted({h["region"] for h in data["workers"]})

    for kind, filename, category, holiday_type in (
        ("workers", "workers", "worker", "public_holiday"),
        ("school", "school", "school", "vacation"),
    ):
        for year in YEARS:
            entries = []
            for region in regions:
                periods = [h for h in data[kind] if h["region"] == region and touches(h, year)]
                if not periods:
                    raise ValueError(f"{country} {region} {year}: no {kind} data")
                holidays = to_holidays(periods, holiday_type)
                entries.append({"canton": region, "year": year, "category": category, "holidays": holidays})

            path = OUT / country / f"{filename}_{year}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"  {path.relative_to(ROOT)}: {len(entries)} regions, {sum(len(e['holidays']) for e in entries)} periods")


if __name__ == "__main__":
    for code in sys.argv[1:] or sorted(p.stem for p in CALENDARS.glob("*.json")):
        build_students() if code == "students" else build(code)
