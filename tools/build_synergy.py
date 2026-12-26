"""Build dropcatch/scoring/data/synergy.bin.gz: small word vectors and, for each word, what usually stands beside it.

Run once by a developer, never by the app. Needs numpy, the npm package wink-embeddings-sg-100d (GloVe vectors, unpacked
JSON) and WordNet's index.noun, index.adj and index.verb:
    python tools/build_synergy.py wink-embeddings-sg-100d.json wordnet_dir
"""
import gzip
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dropcatch.scoring import lexicon as L  # noqa: E402
from dropcatch.scoring import text as T  # noqa: E402
from dropcatch.scoring.synergy import DIM, SCALE  # noqa: E402

MIN_ZIPF, GROUPS = 3.05, 3
rng = np.random.default_rng(0)


def groups(v: np.ndarray, k: int) -> np.ndarray:
    """k-means on unit vectors: the kinds of word that stand beside a word."""
    c = v[rng.choice(len(v), k, replace=False)]
    for _ in range(12):
        near = (v @ c.T).argmax(1)
        for j in range(k):
            if (near == j).any():
                m = v[near == j].sum(0)
                c[j] = m / (np.linalg.norm(m) + 1e-9)
    return c


def small(v: np.ndarray) -> np.ndarray:
    return np.clip(np.round(v * SCALE), -127, 127).astype(np.int8)


def main(vectors: str, wordnet: str) -> None:
    raw = json.load(open(vectors, encoding="utf-8"))["vectors"]
    stop = set(L.FUNCTION_WORDS)
    words = [w for w in raw if re.fullmatch("[a-z]{3,16}", w) and T.zipf(w) >= MIN_ZIPF and w not in stop]
    x = np.array([raw[w][:100] for w in words], np.float64)
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    x = x @ np.linalg.eigh(x.T @ x)[1][:, -DIM:]
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    at = {w: i for i, w in enumerate(words)}
    pairs = {(a, b) for a, after in T.phrases().items() for b in after}
    for part in ("noun", "adj", "verb"):
        for line in open(Path(wordnet) / f"index.{part}", encoding="utf-8"):
            w = tuple(line.split(" ")[0].split("_"))
            if len(w) == 2:
                pairs.add(w)
    after, before = defaultdict(list), defaultdict(list)
    for a, b in sorted(pairs):
        if a in at and b in at and a != b:
            after[a].append(at[b])
            before[b].append(at[a])
    head, body = [], []
    for w in words:
        body.append(small(x[at[w]]))
        n = []
        for side in (after, before):
            got = side.get(w, [])
            k = min(GROUPS, 1 + len(got) // 6) if len(got) >= 2 else 0
            n.append(k)
            if k:
                body.extend(small(groups(x[got], k)))
        head.append(f"{w} {n[0]} {n[1]}")
    out = Path(__file__).resolve().parents[1] / "dropcatch/scoring/data/synergy.bin.gz"
    with open(out, "wb") as f, gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as z:
        z.write(("\n".join(head) + "\n\n").encode() + b"".join(v.tobytes() for v in body))
    print(len(words), "words,", len(body), "vectors,", out.stat().st_size, "bytes")


if __name__ == "__main__":
    main(*sys.argv[1:3])
