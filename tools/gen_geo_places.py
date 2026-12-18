"""Build dropcatch/scoring/data/geo_places.tsv.gz from the geonamescache package (GeoNames data, CC BY 4.0).

    pip download geonamescache==3.0.2 --no-deps -d /tmp/g && python -m zipfile -e /tmp/g/*.whl /tmp/g/x
    python tools/gen_geo_places.py /tmp/g/x/geonamescache/data

Rows: name (lower case, letters only), kind (city / county / country / state), country code, population, region.
Every place GeoNames lists with 500+ people (the largest wins a shared name), every US county ("orangecounty"),
all countries and US states.
"""
import gzip
import json
import re
import sys
import unicodedata
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "dropcatch" / "scoring" / "data" / "geo_places.tsv.gz"


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"^(saint|st\.?|ste\.?)\s+", "st ", s)
    return re.sub(r"[^a-z]", "", s)


def main(data: str) -> None:
    d = Path(data)
    best: dict[str, tuple] = {}

    def add(name, kind, cc, pop, region=""):
        n = norm(name)
        if len(n) < 3:
            return
        variants = {n}
        low = name.lower()
        if low.startswith(("saint ", "st. ", "st ")):
            rest = n[2:]
            variants |= {"saint" + rest, "st" + rest}
        for v in variants:
            if v not in best or pop > best[v][2]:
                best[v] = (kind, cc, pop, region)

    for c in json.loads((d / "cities500.json").read_text()).values():
        add(c["name"], "city", c["countrycode"], int(c["population"] or 0), c.get("admin1code") or "")
    for c in json.loads((d / "us_counties.json").read_text()):
        add(c["name"], "county", "US", 0, c["state"])
    for c in json.loads((d / "countries.json").read_text()).values():  # countries beat towns of the same name
        n = norm(c["name"])
        best[n] = ("country", c["iso"], int(c["population"] or 0), "")
        if n.startswith("st") and c["name"].lower().startswith("saint"):
            best["saint" + n[2:]] = best[n]
        if n.endswith("islands") and len(n) > 10:  # "caymanislands" is also "cayman"
            best.setdefault(n[:-7], ("country", c["iso"], int(c["population"] or 0), ""))
    for c in json.loads((d / "us_states.json").read_text()).values():
        best[norm(c["name"])] = ("state", "US", 0, c["code"])
    rows = sorted(best.items(), key=lambda x: (-x[1][2], x[0]))
    with gzip.open(OUT, "wt", encoding="utf-8") as f:
        for n, (kind, cc, pop, region) in rows:
            f.write(f"{n}\t{kind}\t{cc}\t{pop}\t{region}\n")
    print(len(rows), "places ->", OUT)


if __name__ == "__main__":
    main(sys.argv[1])
