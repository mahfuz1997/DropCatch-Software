"""Build dropcatch/scoring/data/word_meaning.tsv.gz: python tools/build_word_meaning.py WORDNET_DIR LEXIS_CSV

WORDNET_DIR: the WordNet 3.0 database folder (data.*, index.sense).
LEXIS_CSV: columns word, glasgow_*, lancaster_*, humor (the Glasgow Norms, Lancaster Sensorimotor Norms and
Engelthaler & Hills humor norms; sources and licences in dropcatch/scoring/data/NOTICE.md).
Only what the `mean_` parameters read is kept: classes, yes/no flags and four Glasgow ratings per word."""
from __future__ import annotations

import collections
import csv
import gzip
import sys
from pathlib import Path

from dropcatch.scoring import text as T

LEXNAMES = """adj.all adj.pert adv.all noun.Tops noun.act noun.animal noun.artifact noun.attribute noun.body
noun.cognition noun.communication noun.event noun.feeling noun.food noun.group noun.location noun.motive noun.object
noun.person noun.phenomenon noun.plant noun.possession noun.process noun.quantity noun.relation noun.shape noun.state
noun.substance noun.time""".split()
RATINGS = ("arousal", "valence", "aoa", "familiarity")


def load_wordnet(folder: Path):
    """lemma -> [(part of speech, sense number, tagged uses, synset)], most used first; noun synset -> class."""
    classes = {}
    for line in open(folder / "data.noun", encoding="utf-8"):
        if line[0] != " ":
            offset, lex = line.split(" ", 2)[:2]
            classes["n" + offset] = LEXNAMES[int(lex)][5:]
    senses = collections.defaultdict(list)
    for line in open(folder / "index.sense", encoding="utf-8"):
        key, offset, number, uses = line.split()
        lemma, rest = key.split("%")
        pos = " nvara"[int(rest[0])]
        senses[lemma].append((pos, int(number), int(uses), pos + offset))
    for v in senses.values():
        v.sort(key=lambda e: (-e[2], "nvar".index(e[0]), e[1]))
    return senses, classes


def main(wordnet: str, lexis: str) -> None:
    senses, classes = load_wordnet(Path(wordnet))
    norms = {r["word"]: r for r in csv.DictReader(open(lexis, encoding="utf-8"))}

    def base(w):
        if w in senses:
            return w
        for a, b in (("ies", "y"), ("es", ""), ("s", "")):
            if w.endswith(a) and w[:-len(a)] + b in senses:
                return w[:-len(a)] + b
        return w

    def of(w):
        return senses.get(base(w), [])

    def has(w, pos):
        return any(e[0] == pos for e in of(w))

    def rating(w, column):
        row = norms.get(w) or norms.get(base(w))
        try:
            v = float(row[column]) if row and row[column] else 0.0
        except ValueError:
            v = 0.0
        return v if v == v else 0.0

    rows = []
    for w in sorted({w for w, z in T.english().items() if w.isalpha() and w.isascii() and (z >= 2.4 or w in norms)}):
        found, uses = of(w), collections.Counter()
        for pos, _, n, _ in found:
            uses[pos] += n
        total = sum(uses.values())
        main_pos = "" if not found else uses.most_common(1)[0][0] if total else found[0][0]
        nouns = [e for e in found if e[0] == "n"]
        cls = classes[min(nouns, key=lambda e: e[1])[3]] if nouns else ""
        stems = (w[:-3], w[:-3] + "e", w[:-4] if len(w) > 6 and w[-4] == w[-5] else "") if w.endswith("ing") else ()
        picture, gender = rating(w, "glasgow_imageability"), rating(w, "glasgow_gender")
        flags = "".join(k for k, on in (
            ("n", nouns), ("v", has(w, "v")), ("b", total >= 5 and found[0][2] / total < 0.4),
            ("g", len(w) > 5 and any(has(s, "v") for s in stems if s)), ("a", 0 < picture <= 4), ("p", picture >= 5.5),
            ("V", rating(w, "lancaster_visual") >= 4.2), ("F", rating(w, "lancaster_foot_leg") >= 2.5),
            ("H", rating(w, "lancaster_hand_arm") >= 3), ("T", rating(w, "lancaster_head") >= 3.5),
            ("h", rating(w, "humor") >= 2.9), ("x", 0 < gender <= 2.6 or gender >= 5.6)) if on)
        nums = [rating(w, "glasgow_" + r) for r in RATINGS]
        if main_pos or flags or any(nums):
            rows.append("\t".join((w, main_pos, cls, flags, " ".join(f"{x:.2f}" for x in nums) if all(nums) else "")))
    with open(T.DATA / "word_meaning.tsv.gz", "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0, filename="") as g:
        g.write(("\n".join(rows) + "\n").encode())
    print(len(rows), "words")


if __name__ == "__main__":
    main(*sys.argv[1:3])
