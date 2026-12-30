"""Score very large lists (a day's drops: up to a million names) in batches, on every CPU core.

One worker process per CPU thread. Each loads the word tables once (about two seconds), scores batches of names and
sends back only the short result (domain, score, grade, type, words, verdict). The full breakdown is not kept for bulk
lists: the app recomputes it in a millisecond when you open a name.

The workers stay ready for a while after a list, so the next one starts at once, and lists scored at the same time
share them. They run below normal priority: a drop race, the watchers and the window always come first.
"""
from __future__ import annotations

import gc
import hashlib
import heapq
import logging
import multiprocessing as mp
import os
import pickle
import tempfile
import threading
import time
from array import array
from collections import Counter, deque
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor, wait
from typing import Callable

from .. import whole as W
from ..aside import politely
from .engine import Settings, score_both, score_domain

log = logging.getLogger("dropcatch.scoring")
BATCH = 2_000           # at most; shorter lists use smaller batches, so every worker gets a share
PARALLEL_FROM = 6_000   # below this, starting worker processes costs more than it saves...
WARM_FROM = 1_000       # ...unless they are already running
LONG = 60_000           # bytes of a list, packed or not, that will be worth it
IDLE_MINUTES = 10       # then the workers close and give their memory back (about 260 MB each)

_W: dict = {}


class _Last(str):
    """Orders names in reverse, so the heap's weakest entry among equal scores is the alphabetically last one:
    the kept rows then match a full sort by (score desc, name asc)."""
    def __lt__(self, other):
        return str.__gt__(self, other)

    def __gt__(self, other):
        return str.__lt__(self, other)


def _use(weights: dict, enabled: dict, sales, how: dict | None = None) -> None:
    _W.update(weights=Settings(weights), enabled=Settings(enabled), sales=sales, how=how)


def _start_worker() -> None:
    """Runs once in each new worker process."""
    gc.disable()  # until the word tables are loaded: it would walk them again and again, a fifth of that time
    try:
        if os.name == "nt":
            import ctypes
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.GetCurrentProcess.restype = ctypes.c_void_p
            k.SetPriorityClass.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
            k.SetPriorityClass(k.GetCurrentProcess(), 0x4000)  # BELOW_NORMAL_PRIORITY_CLASS
        else:
            os.nice(5)
    except Exception:  # noqa: BLE001 - only a courtesy to the rest of the app
        pass
    parent = mp.parent_process()
    if parent is not None:  # never outlive the app, even if it was killed
        def leave():
            parent.join()
            os._exit(0)
        threading.Thread(target=leave, daemon=True).start()


def _score_names(names: list[str], looks: dict, mets: dict, piece: tuple[str, dict] | None = None) -> list[tuple]:
    w, en, sales = _W["weights"], _W["enabled"], _W["sales"]
    out = []
    if piece and (how := _W.get("how")):  # its price in the same go: afterwards it takes as long as the score again
        from . import price as P
        model, prices = P.model(), []
        for d in politely(names, 4):
            s, plain, com, c = score_both(d, w, looks.get(d), mets.get(d), en, sales)
            prices.append(_worth(s.score, how, lambda: model.estimate(d, sales, how["usual"], how.get("lessons"), plain, com, c), c))
            out.append((s.domain, s.score, s.grade, s.type, " ".join(s.words), s.verdict))
        W.put(*piece, out, prices)
        return out
    for d in politely(names, 4):
        s = score_domain(d, weights=w, enabled=en, lookup=looks.get(d), metrics=mets.get(d), sales=sales, lean=True)
        out.append((s.domain, s.score, s.grade, s.type, " ".join(s.words), s.verdict))
    if piece:
        W.put(*piece, out)
    return out


def _worker_batch(settings: tuple[str, str], names: list[str], looks: dict, mets: dict, piece: tuple[str, dict] | None = None) -> list[tuple]:
    """settings: (fingerprint, file) of the weights, switches and sales history this list is scored with. The file is
    read only when they differ from the last batch's."""
    key, path = settings
    if _W.get("key") != key:
        with open(path, "rb") as f:  # written by score_many for its own workers, in a file only this user can read
            _use(*pickle.load(f))
        _W["key"] = key
    out = _score_names(names, looks, mets, piece)
    if not _W.get("settled"):  # the word tables are loaded now: the garbage collector needn't walk them again
        _W["settled"] = True
        gc.enable()
        gc.collect()
        gc.freeze()
    return out


class _Pool:
    """The worker processes, shared by every list and closed after IDLE_MINUTES without one."""

    def __init__(self):
        self.lock = threading.Lock()
        self.pool = None
        self.size = self.users = 0
        self.timer: threading.Timer | None = None

    def open(self, n: int):
        with self.lock:
            if self.timer:
                self.timer.cancel()
                self.timer = None
            if self.pool is not None and self.size != n and not self.users:
                self._shut()
            if self.pool is None:
                ctx = mp.get_context("spawn")  # same behaviour on Windows, macOS and Linux
                self.pool, self.size = ProcessPoolExecutor(n, mp_context=ctx, initializer=_start_worker), n
            self.users += 1
            return self.pool

    def done(self, pool, broken: bool = False) -> None:
        with self.lock:
            self.users -= 1
            if broken and self.pool is pool:
                self._shut()
            if not self.users and self.pool is not None:
                self.timer = threading.Timer(IDLE_MINUTES * 60, self.close)
                self.timer.daemon = True
                self.timer.start()

    def ready(self) -> bool:
        return self.pool is not None

    def close(self) -> None:
        """Close the workers, unless a list is using them."""
        with self.lock:
            if not self.users:
                self._shut()

    def _shut(self) -> None:
        pool, self.pool = self.pool, None
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)


POOL = _Pool()


def _load() -> None:
    """In a worker process: all that every list needs."""
    from . import price, ready
    price.model()
    ready.load()


def get_ready(size: int) -> None:
    """A list of so many bytes is about to be read and then scored. The worker processes start meanwhile, which takes them
    a second."""
    if size < LONG or (n := workers()) == 1:
        return

    def start() -> None:
        pool, broken = None, False
        try:
            pool = POOL.open(n)
            for f in [pool.submit(_load) for _ in range(n)]:
                f.result()
        except Exception as e:  # noqa: BLE001 - only a head start: score_many starts them itself, or manages without
            log.debug("the worker processes didn't start ahead of the list: %s", e)
            broken = isinstance(e, BrokenExecutor)
        finally:
            if pool is not None:
                POOL.done(pool, broken)
    threading.Thread(target=start, name="workers", daemon=True).start()


class _Out:
    """A file, and the checksum of what was written to it. Pickling the sales figures in one go would hold up a race
    for 0.1 s; written away bit by bit, others get their turn in between."""

    def __init__(self, f):
        self.f, self.sum = f, hashlib.sha256()

    def write(self, b) -> int:
        self.sum.update(b)
        return self.f.write(b)


def _pack(what) -> tuple[str, str]:
    """(file, checksum) of something for the worker processes, in a file only this user can read."""
    fd, path = tempfile.mkstemp(prefix="dropcatch-", suffix=".settings")
    with os.fdopen(fd, "wb") as f:
        data = _Out(f)
        pickle.dump(what, data, pickle.HIGHEST_PROTOCOL)
    return path, data.sum.hexdigest()


def _unpack_and_run(path: str):
    with open(path, "rb") as f:
        work, args = pickle.load(f)
    return work(*args)


def in_worker(work: Callable, *args):
    """work(*args) in a worker process of low priority: the window and the races don't feel it."""
    if workers() == 1:
        return work(*args)
    (path, _), pool, broken = _pack((work, args)), POOL.open(workers()), True
    try:
        out = pool.submit(_unpack_and_run, path).result()
        broken = False
        return out
    finally:
        POOL.done(pool, broken)
        os.unlink(path)


def spread(work: Callable, shared, parts: list) -> list:
    """[work(shared, part) for part in parts], each in a worker process. What all of them need travels once, in a file."""
    (path, _), pool, broken, todo = _pack(shared), POOL.open(workers()), False, []
    try:
        todo = [pool.submit(_with_shared, work, path, part) for part in parts]
        return [f.result() for f in todo]
    except BrokenExecutor:
        broken = True
        raise
    finally:
        for f in todo:
            f.cancel()
        POOL.done(pool, broken)
        wait(todo, timeout=30)  # no worker may still need the file
        try:
            os.unlink(path)
        except OSError:
            pass


def _with_shared(work: Callable, path: str, part):
    with open(path, "rb") as f:  # written by spread, in a file only this user can read
        shared = pickle.load(f)
    return work(shared, part)


def workers() -> int:
    n = os.cpu_count() or 1
    env = os.environ.get("DROPCATCH_WORKERS", "")
    return max(1, int(env)) if env.isdigit() else max(1, min(n, 16))


def score_many(names: list[str], weights: dict, enabled: dict, sales,
               extra: Callable[[list[str]], tuple[dict, dict]],
               on_batch: Callable[[list[tuple]], None], keep: int | None, min_score: float, whole: "W.Making | None" = None) -> dict:
    """Score `names`; call on_batch(rows) for each finished batch (to save them). whole: every name is written down there too.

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

    n, how = workers(), whole.how(sales) if whole else None
    size = max(1, min(BATCH, max(250, len(names) // (n * 8))))

    def batches():
        for i in range(0, len(names), size):
            part = names[i:i + size]
            yield part, *extra(part), whole and whole.piece(part)

    def serial() -> None:
        _use(weights, enabled, sales, how)
        for b in batches():
            take(_score_names(*b))

    enough = min(PARALLEL_FROM, WARM_FROM) if POOL.ready() else PARALLEL_FROM
    if n == 1 or len(names) < enough:
        serial()
    else:
        pool, broken, pending, path = None, False, deque(), ""
        try:
            path, key = _pack((weights, enabled, sales, how))
            settings = key, path
            pool = POOL.open(n)
            for b in batches():
                pending.append(pool.submit(_worker_batch, settings, *b))
                if len(pending) >= n * 3:  # keep memory flat: never queue the whole list
                    take(pending.popleft().result())
            while pending:
                take(pending.popleft().result())
        except (BrokenExecutor, OSError) as e:
            log.warning("worker processes failed (%s); scoring on one core instead", e)
            broken = True
            grades.clear(), best.clear(), every.clear()
            if whole:
                whole.again(pending)
            serial()
        finally:
            for f in pending:  # only after an error: the rest of this list isn't wanted
                f.cancel()
            if pool is not None:
                POOL.done(pool, broken)
            if path:
                wait(pending, timeout=30)  # no worker may still need the file
                try:
                    os.unlink(path)
                except OSError:
                    pass

    rows = every if keep is None else [r for _, _, r in best]
    rows.sort(key=lambda r: (-r[1], r[0]))
    cols = ("domain", "score", "grade", "type", "words", "verdict")
    out = []
    for r in rows:
        d = dict(zip(cols, r))
        d["words"] = d["words"].split() if d["words"] else []
        out.append(d)
    return {"total": sum(grades.values()), "grades": dict(grades), "rows": out}


def _worth(score: int, how: dict, estimate: Callable, c) -> tuple[int, int, int]:
    """(price, how sure, likely profit before the price of the offer), as Advisor.short says it. 0: nobody can say."""
    from . import investor as I
    from . import price as P
    try:
        e = estimate()
        if not e:
            return 0, 0, W.NONE
        v = P.nice(e.price)
        if v and how.get("factor"):
            v = P.nice(v * how["factor"])
        gain = round(P.income(e.chance, v, how["wanted"][score], I._renewal(c))[0] - how["cost"]) if e.chance else W.NONE
        return v, P.strength(c)[0], gain
    except Exception:  # noqa: BLE001 - one odd name must not cost the others their price
        return 0, 0, W.NONE


def _price_names(settings: tuple[str, str], path: str, first: int, last: int) -> tuple[array, bytes, array]:
    """What the names in these places of a whole list would sell for (0: nobody can say), how sure that is, and the likely
    profit before the price of the offer. As Advisor.short says it."""
    from .engine import context
    from . import price as P
    key, file = settings
    if _W.get("prices") != key:
        with open(file, "rb") as f:  # written by price_many for its own workers
            how = pickle.load(f)
        _W.update(prices=key, price=(how, P.usual_of(how["sales"])))
    how, usual = _W["price"]
    sales, model = how["sales"], P.model()
    est, sure, worth = array("q"), bytearray(), array("q")
    for d, score in politely(W.names_of(path, first, last), 4):
        c = context(d, sales=sales)
        price, how_sure, gain = _worth(score, how, lambda: model.estimate(d, sales, usual, how.get("lessons"), c=c), c)
        est.append(price)
        sure.append(how_sure)
        worth.append(gain)
    return est, bytes(sure), worth


def price_many(path: str, total: int, how: dict, wait: Callable[[], bool]) -> list[tuple[array, bytes, array]]:
    """_price_names for the whole list, on every core. wait() is asked now and then: a race goes first."""
    file, key = _pack(how)
    n, broken, pool, out = workers(), True, None, []
    size = max(1, min(BATCH, max(250, total // (n * 8))))
    parts = [(i, min(total, i + size - 1)) for i in range(1, total + 1, size)]
    try:
        if n > 1 and total >= WARM_FROM:
            pool = POOL.open(n)
        pending: deque = deque()
        for a, b in parts:
            while wait():
                time.sleep(5)
            if pool is None:
                out.append(_price_names((key, file), path, a, b))
                continue
            pending.append(pool.submit(_price_names, (key, file), path, a, b))
            if len(pending) >= n * 2:
                out.append(pending.popleft().result())
        out += [p.result() for p in pending]
        broken = False
        return out
    finally:
        if pool is not None:
            POOL.done(pool, broken)
        else:
            _W.pop("prices", None), _W.pop("price", None)
        try:
            os.unlink(file)
        except OSError:
            pass
