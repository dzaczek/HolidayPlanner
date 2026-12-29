#!/usr/bin/env python3
"""
Parser for Swiss Schulferien PDFs (EDK/CDIP format).
Extracts school holiday data per canton and outputs JSON
compatible with the HCP app's holidayTemplates format.

Usage:
    python3 tools/parse_schulferien.py Schulferien_2026.pdf Schulferien_2027.pdf
    python3 tools/parse_schulferien.py Schulferien_2026.pdf --output src/db/seed/holidays/ch/school.json
"""

import sys
import json
import re
from datetime import datetime
from pathlib import Path

import pdfplumber

# Holiday period names in 4 languages
PERIOD_NAMES = {
    "sport": {
        "de": "Sportferien",
        "fr": "Vacances de sport",
        "it": "Vacanze sportive",
        "en": "Sport holidays",
    },
    "spring": {
        "de": "Frühlingsferien",
        "fr": "Vacances de printemps",
        "it": "Vacanze di primavera",
        "en": "Spring holidays",
    },
    "summer": {
        "de": "Sommerferien",
        "fr": "Vacances d'été",
        "it": "Vacanze estive",
        "en": "Summer holidays",
    },
    "autumn": {
        "de": "Herbstferien",
        "fr": "Vacances d'automne",
        "it": "Vacanze autunnali",
        "en": "Autumn holidays",
    },
    "christmas": {
        "de": "Weihnachtsferien",
        "fr": "Vacances de Noël",
        "it": "Vacanze di Natale",
        "en": "Christmas holidays",
    },
    "whitsun": {
        "de": "Pfingstferien",
        "fr": "Vacances de Pentecôte",
        "it": "Vacanze di Pentecoste",
        "en": "Whitsun holidays",
    },
}

# Column header (first word) -> period. The PDFs may contain extra empty columns,
# so columns are located by header text, never by position.
PERIOD_HEADERS = {
    "Sport": "sport",
    "Frühling": "spring",
    "Sommer": "summer",
    "Herbst": "autumn",
    "Weihnachten": "christmas",
}

# AG: the EDK table only lists the weeks common to all municipalities. Sport and summer
# holidays come from the cantonal Ferienplan (BKS, see docs/data-sources.md), where the
# municipalities choose part of the weeks: the usual dates, marked provisional.
AG_FERIENPLAN = {
    2026: {"sport": ("2026-01-24", "2026-02-08"), "summer": ("2026-07-04", "2026-08-09")},
    2027: {"sport": ("2027-01-30", "2027-02-14"), "summer": ("2027-07-03", "2027-08-08")},
    2028: {"sport": ("2028-01-29", "2028-02-13"), "summer": ("2028-07-08", "2028-08-13")},
}

# Canton code normalization (strip footnote numbers, handle sub-cantons)
CANTON_MAP = {
    "AG": "AG", "AI": "AI", "AR": "AR",
    "BE_d": "BE", "BE_f": "BE",
    "BL": "BL", "BS": "BS",
    "FL": "FL", "FR": "FR",
    "GE": "GE", "GL": "GL", "GR": "GR",
    "JU": "JU", "LU": "LU",
    "NE": "NE", "NW": "NW", "OW": "OW",
    "SG": "SG", "SH": "SH", "SO": "SO", "SZ": "SZ",
    "TG": "TG", "TI": "TI",
    "UR": "UR",
    "VD": "VD", "VS_d": "VS", "VS_f": "VS",
    "ZG": "ZG", "ZH": "ZH",
}


def clean_canton_code(raw: str) -> list[str]:
    """Extract canton code(s) from a cell that may contain footnote numbers or newlines."""
    raw = raw.strip()
    parts = re.split(r"\n", raw)
    codes = []
    for part in parts:
        # Strip footnote superscript digits at the end
        code = re.sub(r"\d+$", "", part.strip())
        code = re.sub(r"\s+", "", code)
        if code:
            codes.append(code)
    return codes


def parse_date(date_str: str) -> str | None:
    """Parse DD.MM.YYYY to YYYY-MM-DD."""
    date_str = date_str.strip()
    if not date_str:
        return None
    try:
        dt = datetime.strptime(date_str, "%d.%m.%Y")
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return None


def parse_date_range(cell: str) -> list[tuple[str | None, str | None]]:
    """
    Parse a cell that may contain one or more date ranges.
    Handles: "14.02.2026 01.03.2026", multi-line, and special texts like "Sportwoche variiert".
    Returns list of (start, end) tuples.
    """
    if not cell:
        return [(None, None)]

    lines = cell.strip().split("\n")
    results = []

    for line in lines:
        line = line.strip()

        # Skip special texts
        if not line or "variiert" in line.lower() or "festgelegt" in line.lower() or "angaben" in line.lower() or "disponible" in line.lower():
            results.append((None, None))
            continue

        # Extract all dates from the line
        dates = re.findall(r"\d{2}\.\d{2}\.\d{4}", line)
        if len(dates) >= 2:
            start = parse_date(dates[0])
            end = parse_date(dates[1])
            results.append((start, end))
        else:
            # A single date is a note (e.g. GR: start of the school year), not a period
            results.append((None, None))

    return results


def extract_year_from_pdf(pdf_path: str) -> int | None:
    """Try to extract year from filename or first page."""
    match = re.search(r"(\d{4})", Path(pdf_path).stem)
    if match:
        return int(match.group(1))
    return None


def parse_pdf(pdf_path: str) -> list[dict]:
    """Parse a Schulferien PDF and return list of holiday entries."""
    year = extract_year_from_pdf(pdf_path)
    if not year:
        print(f"  Warning: Could not determine year from {pdf_path}", file=sys.stderr)
        return []

    print(f"  Parsing {pdf_path} (year={year})...")

    entries = []

    with pdfplumber.open(pdf_path) as pdf:
        page = pdf.pages[0]
        tables = page.extract_tables()

        if not tables:
            print(f"  Error: No tables found in {pdf_path}", file=sys.stderr)
            return []

        table = tables[0]
        provisional = "provisor" in (table[0][0] or "")

        header_idx = next(i for i, row in enumerate(table) if any((c or "").startswith("Weihnachten") for c in row))
        columns = {}
        for col, cell in enumerate(table[header_idx]):
            for header, period in PERIOD_HEADERS.items():
                if (cell or "").startswith(header):
                    columns[period] = col
        if len(columns) != len(PERIOD_HEADERS):
            raise ValueError(f"{pdf_path}: found only the columns {sorted(columns)}")

        whitsun = {}
        for canton, start, end in re.findall(
            r"([A-Z]{2}): Pfingstferien (\d{2}\.\d{2}\.\d{4}) - (\d{2}\.\d{2}\.\d{4})", page.extract_text()
        ):
            whitsun[canton] = (parse_date(start), parse_date(end))

        for row in table[header_idx + 1:]:
            canton_raw = (row[0] or "").strip()
            if not canton_raw or canton_raw == "Kanton" or len(canton_raw) > 10:
                continue  # sub-row, second header row or footnotes

            canton_codes = clean_canton_code(canton_raw)
            school_types = (row[1] or "").strip().split("\n")

            # One calendar per canton code: the first school type (primary school). A cell can
            # list more school types than codes; the last code (BE_f, VS_f) is the last line.
            for sub_idx, raw_code in enumerate(canton_codes):
                canton = CANTON_MAP[raw_code]
                line = len(school_types) - 1 if sub_idx and sub_idx == len(canton_codes) - 1 else sub_idx

                periods = {}
                for period, col in columns.items():
                    ranges = parse_date_range(row[col] or "")
                    start, end = ranges[min(line, len(ranges) - 1)]
                    if start and end:
                        periods[period] = (start, end)
                if canton in whitsun:
                    periods["whitsun"] = whitsun[canton]
                if canton == "AG":
                    periods.update(AG_FERIENPLAN.get(year, {}))

                holidays = []
                for period, (start, end) in sorted(periods.items(), key=lambda p: p[1]):
                    holiday = {"name": PERIOD_NAMES[period], "start": start, "end": end, "type": "vacation"}
                    if provisional or period in AG_FERIENPLAN.get(year, {}) and canton == "AG":
                        holiday["provisional"] = True
                    holidays.append(holiday)

                if holidays:
                    entry = {"canton": canton, "school_type": school_types[line].strip(), "year": year,
                             "category": "school", "holidays": holidays}
                    if raw_code.endswith("_f"):
                        entry["language"] = "fr"
                    entries.append(entry)

    print(f"  Extracted {len(entries)} canton/school-type entries with holidays")
    return entries


def entries_to_seed_format(all_entries: list[dict], gemeinden: list[dict]) -> list[dict]:
    """
    Convert parsed entries to the app's seed format.
    Maps cantons to all Gemeinden in that canton.
    """
    # Build canton -> gemeinde_ids map
    canton_gemeinden = {}
    for g in gemeinden:
        c = g.get("canton", "")
        if c not in canton_gemeinden:
            canton_gemeinden[c] = []
        canton_gemeinden[c].append(g["id"])

    seed = []
    for entry in all_entries:
        canton = entry["canton"]
        gem_ids = canton_gemeinden.get(canton, [])

        if not gem_ids:
            # No gemeinden for this canton, use canton as ID
            gem_ids = [canton.lower()]

        for gem_id in gem_ids:
            seed.append({
                "gemeinde_id": gem_id,
                "year": entry["year"],
                "category": "school",
                "holidays": entry["holidays"],
            })

    return seed


def entries_to_flat_templates(all_entries: list[dict], gemeinden: list[dict]) -> list[dict]:
    """
    Convert to flat template format ready for IndexedDB import.
    This is the format used by addTemplatesBatch().
    """
    canton_gemeinden = {}
    for g in gemeinden:
        c = g.get("canton", "")
        if c not in canton_gemeinden:
            canton_gemeinden[c] = []
        canton_gemeinden[c].append(g["id"])

    templates = []
    for entry in all_entries:
        canton = entry["canton"]
        gem_ids = canton_gemeinden.get(canton, [])

        if not gem_ids:
            gem_ids = [canton.lower()]

        for gem_id in gem_ids:
            for holiday in entry["holidays"]:
                templates.append({
                    "category": "school",
                    "gemeinde": gem_id,
                    "name": holiday["name"],
                    "startDate": holiday["start"],
                    "endDate": holiday["end"],
                    "type": holiday["type"],
                    "year": entry["year"],
                    "color": "#4CAF50",
                })

    return templates


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Parse Swiss Schulferien PDFs")
    parser.add_argument("pdfs", nargs="+", help="PDF file(s) to parse")
    parser.add_argument(
        "--output-dir", "-o",
        default="src/db/seed/holidays/ch",
        help="Output directory. Files are written as school_YYYY.json per year.",
    )
    parser.add_argument(
        "--gemeinden",
        default="src/db/seed/gemeinden.json",
        help="Path to gemeinden.json for canton->gemeinde mapping",
    )

    args = parser.parse_args()

    # Load gemeinden for mapping
    gemeinden = []
    gemeinden_path = Path(args.gemeinden)
    if gemeinden_path.exists():
        with open(gemeinden_path) as f:
            gemeinden = json.load(f)
        print(f"Loaded {len(gemeinden)} Gemeinden from {gemeinden_path}")
    else:
        print(f"Warning: {gemeinden_path} not found, using canton codes as IDs", file=sys.stderr)

    # Parse all PDFs
    all_entries = []
    for pdf_path in args.pdfs:
        entries = parse_pdf(pdf_path)
        all_entries.extend(entries)

    print(f"\nTotal: {len(all_entries)} entries from {len(args.pdfs)} PDF(s)")

    # Group by year
    by_year = {}
    for entry in all_entries:
        y = entry["year"]
        if y not in by_year:
            by_year[y] = []
        by_year[y].append(entry)

    # Write one file per year
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    for year, entries in sorted(by_year.items()):
        # The Christmas break that started last December also covers the first days of this year
        previous = by_year.get(year - 1)
        if previous is None and (out_dir / f"school_{year - 1}.json").exists():
            previous = json.loads((out_dir / f"school_{year - 1}.json").read_text(encoding="utf-8"))
        for entry in entries:
            for prev in previous or []:
                if (prev["canton"], prev.get("language")) == (entry["canton"], entry.get("language")):
                    tail = [h for h in prev["holidays"] if h["end"] >= f"{year}-01-01"]
                    entry["holidays"] = tail + entry["holidays"]
        out_path = out_dir / f"school_{year}.json"
        with open(out_path, "w") as f:
            json.dump(entries, f, ensure_ascii=False, indent=2)
        print(f"  {out_path}: {len(entries)} entries")

    print(f"\nDone. Files: {', '.join(f'school_{y}.json' for y in sorted(by_year))}")


if __name__ == "__main__":
    main()
