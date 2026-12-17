"""Score very large lists (a day's drops: up to a million names) in batches, on every CPU core.

Each worker process loads the word tables once, scores batches of names and sends back only the
short result (domain, score, grade, type, words, verdict). The full 120-factor breakdown is not
kept for bulk lists: the app recomputes it in a millisecond when you open a name.
"""
from __future__ import annotations

import heapq
import logging
import multiprocessing as mp
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from typing import Callable

from .engine import score_domain

log = logging.getLogger("dropcatch.scoring")
BATCH = 5_000
PARALLEL_FROM = 20_000  # below this, starting worker processes costs more than it saves

_W: dict = {}


class _Last(str):
    """Orders names in reverse, so the heap's weakest entry among equal scores is the alphabetically last one:
    the kept rows then match a full sort by (score desc, name asc)."""
    def __lt__(self, other):
        return str.__gt__(self, other)

    def __gt__(self, other):
        return str.__lt__(self, other)


def _init(weights: dict, enabled: dict, sales) -> None:
    _W.update(weights=weights, enabled=enabled, sales=sales)


def _score_batch(items: list[tuple[str, dict, dict]]) -> list[tuple]:
    w, en, sales = _W["weights"], _W["enabled"], _W["sales"]
    out = []
    for d, look, met in items:
        s = score_domain(d, weights=w, enabled=en, lookup=look, metrics=met, sales=sales, lean=True)
        out.append((s.domain, s.score, s.grade, s.type, " ".join(s.words), s.verdict))
    return out


def workers() -> int:
    n = os.cpu_count() or 1
    env = os.environ.get("DROPCATCH_WORKERS", "")
    return max(1, int(env)) if env.isdigit() else max(1, min(n, 16))


def score_many(names: list[str], weights: dict, enabled: dict, sales,
               extra: Callable[[list[str]], tuple[dict, dict]],
               on_batch: Callable[[list[tuple]], None], keep: int | None, min_score: float) -> dict:
    """Score `names`; call on_batch(rows) for each finished batch (to save them).

    Returns {"total", "grades", "rows"}: rows are the best `keep` (or all, when keep is None) at or
    above min_score, best first, as dicts."""
    grades: Counter = Counter()
    best: list[tuple] = []  # min-heap of (score, domain, row) when keep is set
    every: list[tuple] = []

    def take(rows: list[tuple]) -> None:
        on_batch(rows)
        for r in rows:
            grades[r[2]] += 1
            if r[1] < min_score:
                continue
            if keep is None:
                every.append(r)
            elif len(best) < keep:
                heapq.heappush(best, (r[1], _Last(r[0]), r))
            elif best[0][:2] < (r[1], _Last(r[0])):
                heapq.heapreplace(best, (r[1], _Last(r[0]), r))

    def batches():
        for i in range(0, len(names), BATCH):
            part = names[i:i + BATCH]
            looks, mets = extra(part)
            yield [(d, looks.get(d, {}), mets.get(d, {})) for d in part]

    def serial() -> None:
        _init(weights, enabled, sales)
        for b in batches():
            take(_score_batch(b))

    n = workers()
    if n == 1 or len(names) < PARALLEL_FROM:
        serial()
    else:
        try:
            ctx = mp.get_context("spawn")  # same behaviour on Windows, macOS and Linux
            with ProcessPoolExecutor(n, mp_context=ctx, initializer=_init,
                                     initargs=(weights, enabled, sales)) as pool:
                pending = []
                for b in batches():
                    pending.append(pool.submit(_score_batch, b))
                    if len(pending) >= n * 2:  # keep memory flat: never queue the whole list
                        take(pending.pop(0).result())
                for f in pending:
                    take(f.result())
        except (BrokenProcessPool, OSError) as e:
            log.warning("worker processes failed (%s); scoring on one core instead", e)
            grades.clear(), best.clear(), every.clear()
            serial()

    rows = every if keep is None else [r for _, _, r in best]
    rows.sort(key=lambda r: (-r[1], r[0]))
    cols = ("domain", "score", "grade", "type", "words", "verdict")
    out = []
    for r in rows:
        d = dict(zip(cols, r))
        d["words"] = d["words"].split() if d["words"] else []
        out.append(d)
    return {"total": sum(grades.values()), "grades": dict(grades), "rows": out}
