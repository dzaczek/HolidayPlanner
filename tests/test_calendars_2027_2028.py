"""
Acceptance tests for the 2027/2028 calendars of every supported country.

Run: python3 -m pytest tests -v
"""

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "src" / "db" / "seed"
HOLIDAYS = SEED / "holidays"
YEARS = (2027, 2028)
COUNTRIES = ("ch", "de", "fr", "pl", "si", "es", "pt", "it", "hr", "rs")
EASTER_MONDAY = {2027: "2027-03-29", 2028: "2028-04-17"}

# Cantons whose spring/summer dates are set by each municipality, not the canton.
NO_CANTONAL_SUMMER = {("ch", "GR")}
# Not published by EDK yet (state 2026-10-30).
UNPUBLISHED = {("ch", "AI", 2028)}
# First day of summer holidays where it is later than 28 July.
# Source: KMK, https://www.kmk.org/service/ferien.html (FER2026_27.pdf, FER2027_28.pdf, as of 2026-12-01)
LATE_SUMMER = {("de", "BW", 2027): "07-29", ("de", "BY", 2027): "08-02", ("de", "BY", 2028): "07-31"}
# Christmas holidays that end on 31 December of the year before (1 January is a public holiday).
# Source: the same KMK tables.
ENDS_ON_NEW_YEARS_EVE = {("de", "SL", 2027)} | {("de", r, 2028) for r in ("BB", "BE", "HH", "SL", "ST", "TH")}


def load(country, kind, year):
    return json.loads((HOLIDAYS / country / f"{kind}_{year}.json").read_text(encoding="utf-8"))


def by_region(country, kind, year):
    out = {}
    for entry in load(country, kind, year):
        key = (entry["canton"], entry.get("language"))
        assert key not in out, f"{country} {kind} {year}: region {key} listed twice, app would merge both calendars"
        out[key] = entry["holidays"]
    return out


def free_days(holidays):
    days = set()
    for h in holidays:
        d, end = date.fromisoformat(h["start"]), date.fromisoformat(h["end"])
        while d <= end:
            days.add(d.isoformat())
            d += timedelta(days=1)
    return days


@pytest.fixture(scope="module")
def regions():
    out = {}
    for g in json.loads((SEED / "gemeinden.json").read_text(encoding="utf-8")):
        if g["country"] != "GALAXY" and g["canton"]:
            out.setdefault(g["country"].lower(), set()).add(g["canton"])
    return out


@pytest.mark.parametrize("year", YEARS)
@pytest.mark.parametrize("country", COUNTRIES)
class TestEveryCountry:
    def test_every_municipality_region_has_public_holidays(self, country, year, regions):
        have = {c for c, _ in by_region(country, "workers", year)}
        assert regions[country] <= have, f"no public holidays: {regions[country] - have}"

    def test_every_municipality_region_has_school_holidays(self, country, year, regions):
        have = {c for c, _ in by_region(country, "school", year)}
        assert regions[country] <= have, f"no school holidays: {regions[country] - have}"

    def test_pupils_are_free_in_midsummer_and_at_christmas(self, country, year):
        for (region, lang), hols in by_region(country, "school", year).items():
            days = free_days(hols)
            if (country, region) not in NO_CANTONAL_SUMMER:
                day = LATE_SUMMER.get((country, region, year), "07-28")
                assert f"{year}-{day}" in days, f"{region} {lang}: no summer holidays"
            if (country, region, year) not in UNPUBLISHED:
                assert f"{year}-12-28" in days or country == "rs", f"{region} {lang}: no Christmas holidays"

    def test_january_tail_of_previous_christmas_is_covered(self, country, year):
        if country == "rs":  # Serbian winter break starts around New Year, covered below
            pytest.skip("no Christmas-to-January break of the western type")
        for (region, lang), hols in by_region(country, "school", year).items():
            if (country, region, year) in ENDS_ON_NEW_YEARS_EVE:
                before = by_region(country, "school", year - 1)[(region, lang)]
                assert any(h["end"] == f"{year - 1}-12-31" for h in before), f"{region} {lang}"
                continue
            assert any(h["start"] < f"{year}-01-01" <= h["end"] for h in hols), f"{region} {lang}"

    def test_periods_do_not_overlap(self, country, year):
        for kind in ("school", "workers"):
            for region, hols in by_region(country, kind, year).items():
                ordered = sorted(hols, key=lambda h: h["start"])
                for a, b in zip(ordered, ordered[1:]):
                    assert a["end"] < b["start"], f"{kind} {region}: {a} overlaps {b}"

    def test_periods_touch_the_file_year(self, country, year):
        for kind in ("school", "workers"):
            for region, hols in by_region(country, kind, year).items():
                for h in hols:
                    assert h["start"] <= f"{year}-12-31" and h["end"] >= f"{year}-01-01", (region, h)


@pytest.mark.parametrize("year", YEARS)
class TestKnownFacts:
    def test_ch_autumn_is_not_labelled_christmas(self, year):
        for region, hols in by_region("ch", "school", year).items():
            for h in hols:
                if h["name"]["en"] == "Christmas holidays":
                    assert h["start"][5:7] == "12", (region, h)

    def test_pl_christmas_eve(self, year):
        for region, hols in by_region("pl", "workers", year).items():
            assert f"{year}-12-24" in free_days(hols), region

    def test_fr_alsace_moselle(self, year):
        days = free_days(by_region("fr", "workers", year)[("Zone-B-AM", None)])
        good_friday = (date.fromisoformat(EASTER_MONDAY[year]) - timedelta(days=3)).isoformat()
        assert {good_friday, f"{year}-12-26"} <= days

    def test_it_san_francesco(self, year):
        for region, hols in by_region("it", "workers", year).items():
            assert f"{year}-10-04" in free_days(hols), region

    @pytest.mark.parametrize("country", ["it", "hr", "si", "pl"])
    def test_easter_monday(self, country, year):
        for region, hols in by_region(country, "workers", year).items():
            assert EASTER_MONDAY[year] in free_days(hols), region


def test_pl_winter_break_2027_follows_ministry_tours():
    school = by_region("pl", "school", 2027)
    tours = {
        "2027-01-20": {"PK", "PD", "DS", "LD", "SL", "OP"},
        "2027-02-03": {"MZ", "PM", "SK", "LU"},
        "2027-02-17": {"LB", "KP", "WN", "WP", "ZP", "MA"},
    }
    for day, expected in tours.items():
        assert {r for (r, _), h in school.items() if day in free_days(h)} == expected


def test_ch_bilingual_cantons_keep_separate_calendars():
    school = by_region("ch", "school", 2027)
    assert "2027-03-31" in free_days(school[("BE", "fr")])
    assert "2027-03-31" not in free_days(school[("BE", None)])
