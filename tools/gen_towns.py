"""Build dropcatch/scoring/data/towns.tsv.gz: the places the scoring recognises in front of a service, beyond the cities
of 100,000 people in cities.tsv. From the City + service tab's own list (GeoNames, CC BY 4.0), without everyday words and
without villages and short town names that are mostly pieces of other words.

    python tools/gen_towns.py
"""
import gzip
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dropcatch import geo  # noqa: E402
from dropcatch.scoring import lexicon as L  # noqa: E402
from dropcatch.scoring import text as T  # noqa: E402

OUT = ROOT / "dropcatch" / "scoring" / "data" / "towns.tsv.gz"


def main() -> None:
    rows = sorted((name, pop) for name, kind, cc, pop, region, common in geo.builtin_places()
                  if not common and not geo.doubtful(name, kind, pop) and name not in T.cities() and name not in L.NOT_A_CITY)
    with open(OUT, "wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as f:  # same bytes every time
        f.write("".join(f"{n}\t{p}\n" for n, p in rows).encode())
    print(len(rows), "places ->", OUT)


if __name__ == "__main__":
    main()
