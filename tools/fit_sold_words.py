"""Count the words of names that sold and of names that expire: dropcatch/scoring/data/sold_words.tsv.gz (dropcatch/scoring/soldwords.py).

    python tools/fit_sold_words.py --sales sales.csv --expiring expiring.txt [--until 2025-01-01] [--out FILE]

sales.csv: domain,price,date of sales to end users. expiring.txt: names from daily lists of expiring names, one a line. Only
.com names are counted. Neither file is part of DropCatch: only the counts are, of words with two or more sales in a place.
"""
import argparse
import csv
import gzip
import sys
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dropcatch.scoring import soldwords as W  # noqa: E402
from dropcatch.scoring.engine import context  # noqa: E402


def words(domain: str) -> list[str]:
    return context(domain).words


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in ("sales", "expiring"):
        ap.add_argument(f"--{k}", required=True)
    ap.add_argument("--until", default="9999", help="only sales before this day")
    ap.add_argument("--out", default=str(W.TABLE))
    o = ap.parse_args()
    sold = {r[0].lower() for r in csv.reader(open(o.sales, encoding="utf-8")) if len(r) >= 3 and r[2] < o.until and r[0].lower().endswith(".com")}
    free = {d.strip().lower() for d in open(o.expiring, encoding="utf-8") if d.strip().lower().endswith(".com")} - sold
    with Pool(4) as pool:
        a, b = (W.count(pool.map(words, sorted(names), chunksize=500)) for names in (sold, free))
    rows = []
    for p in W.PLACES:
        for w in sorted(a[p].keys() | b[p].keys()):
            n, m = a[p][w] if a[p][w] > 1 else 0, b[p][w]
            if n or m >= W.FEW:
                rows.append(f"{p}\t{w}\t{n}\t{m if m >= W.FEW else ''}\n")
    head = f"{a['names']}\t{b['names']}\n"
    with open(o.out, "wb") as f, gzip.GzipFile("", "wb", 9, f, 0) as z:  # no name and no date in the file: the same input gives the same bytes
        z.write((head + "".join(rows)).encode())
    print(f"{a['names']:,} sales, {b['names']:,} expiring names, {len(rows):,} words and places, {Path(o.out).stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
