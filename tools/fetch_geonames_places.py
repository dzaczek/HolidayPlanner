#!/usr/bin/env python3
"""
Add municipalities of ES, PT, IT, HR and RS to gemeinden.json, from GeoNames (CC BY 4.0).

Only larger places are included (the file is downloaded by every visitor): all Portuguese
concelhos, places over 10 000 inhabitants plus provincial capitals in ES and IT, and places
over 5 000 inhabitants in HR and RS. Smaller towns share the calendar of their region.

Usage: python3 tools/fetch_geonames_places.py
"""

import io
import json
import re
import unicodedata
import zipfile
from collections import defaultdict
from pathlib import Path
from urllib.request import urlopen

GEMEINDEN = Path(__file__).resolve().parent.parent / "src" / "db" / "seed" / "gemeinden.json"
BASE = "https://download.geonames.org/export"
LANGUAGE = {"ES": "es", "PT": "pt", "IT": "it", "HR": "hr", "RS": "sr"}
MIN_POPULATION = {"ES": 10000, "IT": 10000, "HR": 5000, "RS": 5000}
NOT_A_TOWN = {"PPLX", "PPLQ", "PPLH", "PPLL", "PPLCH"}  # districts, abandoned and historical places

# GeoNames admin1 code -> region code used in the holiday files
ES_REGION = {
    "51": "AN", "52": "AR", "34": "AS", "53": "CN", "39": "CB", "55": "CL", "54": "CM", "56": "CT", "57": "EX",
    "58": "GA", "07": "IB", "27": "RI", "29": "MD", "31": "MC", "32": "NC", "59": "PV", "60": "VC", "CE": "CE", "ML": "ML",
}
IT_REGION = {
    "01": "ABR", "02": "BAS", "03": "CAL", "04": "CAM", "05": "EMR", "06": "FVG", "07": "LAZ", "08": "LIG", "09": "LOM",
    "10": "MAR", "11": "MOL", "12": "PMN", "13": "PUG", "14": "SAR", "15": "SIC", "16": "TOS", "18": "UMB", "19": "VDA",
    "20": "VEN",
}
PT_REGION = {"10": "MA", "23": "AC"}
RS_REGION = {"VO": "VO", "SE": "CS"}
# GeoNames uses the English name for these
LOCAL_NAME = {
    "Rome": "Roma", "Milan": "Milano", "Naples": "Napoli", "Turin": "Torino", "Genoa": "Genova", "Florence": "Firenze",
    "Venice": "Venezia", "Padua": "Padova", "Mantua": "Mantova", "Syracuse": "Siracusa", "Belgrade": "Beograd",
    "Seville": "Sevilla",
}


def fold(s):
    s = unicodedata.normalize("NFD", s.replace("đ", "d").replace("Đ", "D"))
    return re.sub(r"[^a-z]", "", "".join(c for c in s if not unicodedata.combining(c)).lower())


def rows(path, member):
    with urlopen(f"{BASE}/{path}", timeout=120) as resp:
        archive = zipfile.ZipFile(io.BytesIO(resp.read()))
    return [line.split("\t") for line in archive.read(member).decode("utf-8").splitlines()]


def region_of(country, admin1, admin2):
    if country == "ES":
        return ES_REGION[admin1]
    if country == "IT":
        return {"BZ": "BZ", "TN": "TN"}[admin2] if admin1 == "17" else IT_REGION[admin1]
    if country == "RS":
        return RS_REGION.get(admin1)
    return "HR"


def portugal():
    concelhos = defaultdict(lambda: ["", "", set()])
    for r in rows("zip/PT.zip", "PT.txt"):
        entry = concelhos[r[6]]
        entry[0], entry[1] = r[5], PT_REGION.get(r[4], "PT")
        entry[2].add(r[1][:4])
    return [{"id": f"pt-{code}", "name": name, "canton": region, "country": "PT", "language": "pt", "plz": sorted(plz)}
            for code, (name, region, plz) in sorted(concelhos.items())]


def places(country, cities):
    by_municipality, by_name, by_first_part = defaultdict(set), defaultdict(set), defaultdict(set)
    municipality_name = {}
    for r in rows(f"zip/{country}.zip", f"{country}.txt"):
        province = r[6] if country == "IT" else ""
        by_name[(fold(r[2]), province)].add(r[1])
        # "Pula-Pola", "Zagreb (Centar)", and Sardinian towns filed under a former province
        by_first_part[fold(re.split(r"\s*[-(/]", r[2])[0])].add(r[1])
        if country == "ES":
            by_municipality[r[8]].add(r[1])
            municipality_name[r[8]] = r[7]

    out = {}
    for c in sorted(cities, key=lambda c: -int(c[14])):
        gid, name, feature, admin1, admin2, admin3, population = c[0], c[1], c[7], c[10], c[11], c[12], int(c[14])
        if c[8] != country or feature in NOT_A_TOWN:
            continue
        if population < MIN_POPULATION[country] and feature not in ("PPLA", "PPLA2", "PPLC"):
            continue
        region = region_of(country, admin1, admin2)
        if not region:
            continue
        name = LOCAL_NAME.get(name, name)
        key = gid
        if country == "ES":  # one entry per municipality, under its official name
            # A few municipalities have no code in the postal file: keep the name from cities5000
            key = admin3 or gid
            name = municipality_name.get(admin3, name)
            name = LOCAL_NAME.get(name, name)
            name = re.sub(r"^(.+), (El|La|Los|Las|Els|Les|O|A|Os|As|la|el)$", r"\2 \1", name)  # "Algaba, La"
            name = re.sub(r"^(.+), (l')$", r"\2\1", name)
            plz = by_municipality.get(admin3) or by_name.get((fold(name), ""), set())
        else:
            plz = by_name.get((fold(name), admin2 if country == "IT" else "")) or by_first_part.get(fold(name), set())
        out.setdefault(key, {"id": f"{country.lower()}-{key}", "name": name, "canton": region, "country": country,
                             "language": LANGUAGE[country], "plz": sorted(plz)[:40]})
    return sorted(out.values(), key=lambda g: g["name"])


def main():
    cities = rows("dump/cities5000.zip", "cities5000.txt")
    new = portugal()
    for country in ("ES", "IT", "HR", "RS"):
        new += places(country, cities)

    keep = [g for g in json.loads(GEMEINDEN.read_text(encoding="utf-8")) if g["country"] not in LANGUAGE]
    GEMEINDEN.write_text(json.dumps(keep + new, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for country in LANGUAGE:
        mine = [g for g in new if g["country"] == country]
        print(f"  {country}: {len(mine)} places, {len({g['canton'] for g in mine})} regions, "
              f"{sum(not g['plz'] for g in mine)} without postal code")


if __name__ == "__main__":
    main()
