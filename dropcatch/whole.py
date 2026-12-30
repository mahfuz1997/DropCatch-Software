"""Every name of a long list, so that each number in the app can show its names.

A daily list is scored completely, hundreds of thousands of names, and the best few hundred stay in the database with all
that is looked up about them. The whole list is here: one small database file for each list, in the folder "names" beside
the main one. The worker processes that score the names also write them down, so neither the window nor a race notices, and
the next run of the list puts a new file in place of the old one.

The names lie in the file best first. So the first page of any filter is there at once, and to count a million names takes a
fraction of a second. What each name would sell for is worked out along with its score, or afterwards in the background
when the sales figures weren't there yet.
"""
from __future__ import annotations

import itertools
import json
import logging
import marshal
import os
import shutil
import sqlite3
import tempfile
import threading
import time
from array import array
from collections import Counter
from concurrent.futures import wait
from contextlib import contextmanager
from datetime import date, datetime, timezone
from operator import itemgetter
from pathlib import Path
from typing import Callable, Iterable

log = logging.getLogger("dropcatch.whole")
LISTS = ("godaddy_auctions", "godaddy_closeouts", "dynadot_closeouts", "drops", "scored")
# what a list says about a name. Not every list says everything
FACTS = ("price", "sale", "bids", "value", "ends", "tlds", "age", "item", "kind")
SALE = {1: "Bid", 2: "BuyNow", 3: "Closeout", 4: "Offer"}
KINDS = ("dropped", "expiring")
DAY = 86400
PAGE = 500          # names in one answer
NONE = -10 ** 9     # no profit can be told
SAY = 60            # seconds a count stays good: offers end all the time
_SCHEMA = """CREATE TABLE names(id INTEGER PRIMARY KEY, domain TEXT, score INTEGER, type INTEGER, words TEXT, verdict INTEGER, price REAL,
  sale INTEGER, bids INTEGER, value INTEGER, ends INTEGER, step INTEGER, tlds INTEGER, age INTEGER, item, kind INTEGER, est INTEGER, sure INTEGER, worth INTEGER);
CREATE TABLE texts(id INTEGER PRIMARY KEY, t TEXT);
CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT)"""
_OWN = "domain, score, type, words, verdict, price, sale, bids, value, ends, step, tlds, age, item, kind"


# ---------------------------------------------------------------- in the worker processes
_piece = itertools.count()


def put(folder: str, facts: dict[str, list], rows: list[tuple], prices: list[tuple] | None = None) -> None:
    """A piece of the list: names just scored (domain, score, grade, type, words, verdict) and what the list says about them.
    prices: (price, how sure, likely profit) of each, when they were worked out in the same go."""
    none = [None] * len(rows)
    path = os.path.join(folder, f"{os.getpid()}-{next(_piece)}")
    with open(path + ".new", "wb") as f:
        marshal.dump([(d, s, t, w, v, *x, *p) for (d, s, _, t, w, v), p, *x in zip(rows, prices or [(0, 0, NONE)] * len(rows), *(facts.get(k) or none for k in FACTS))], f)
    os.replace(path + ".new", path + ".piece")


def _file(path: str) -> sqlite3.Connection:
    c = sqlite3.connect(path, isolation_level=None)
    c.executescript("PRAGMA page_size=8192; PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA cache_size=-65536;")
    c.executescript(_SCHEMA)
    return c


def _steps(shop: str | None) -> tuple:
    """The prices a closeout goes through in this shop."""
    from .pricedrops import STEPS  # here: that module brings in the network, which the processes that score names do without
    return STEPS.get(shop or "", ())


class _Ids(dict):
    """text -> its number, from 1 on"""

    def __missing__(self, t: str) -> int:
        n = self[t] = len(self) + 1
        return n


def build(folder: str, path: str, about: dict) -> int:
    """All pieces become one file, best names first. Returns how many names it holds."""
    steps = _steps(about.get("shop")) if about.get("currency") in (None, "USD") else ()
    step, last, late = {p: i for i, p in enumerate(steps)}, len(steps) - 1, about.get("shop") == "godaddy"
    ids = _Ids()
    priced = bool(about.get("priced"))
    tlds: Counter = Counter()
    types: set[str] = set()
    days: Counter = Counter()  # day a name ends or drops -> how many: the date filter asks for it on every page
    scored: dict[int, list[tuple]] = {}  # score -> its names

    for f in sorted(Path(folder).glob("*.piece")):
        with open(f, "rb") as raw:
            piece = marshal.loads(raw.read())  # written by this app's own workers, in a folder of its own
        tlds.update([r[0].partition(".")[2] for r in piece])
        types.update({r[2] for r in piece})
        for d, s, t, w, v, price, sale, bids, value, ends, others, age, item, kind, est, sure, worth in piece:
            i = None
            if ends and price is not None and sale in (2, 3) and (i := step.get(price)) is not None and late:
                ends += (last - i) * DAY  # GoDaddy's time is when the price drops next; after the last step the offer ends
            if not priced:
                est = sure = worth = None
            elif worth == NONE:
                worth = None
            days[None if ends is None else ends // DAY] += 1
            row = (d, s, ids[t], w, ids[v], price, sale, bids, value, ends, i, others, age, item, kind, est or None, sure, worth)
            if s in scored:
                scored[s].append(row)
            else:
                scored[s] = [row]

    def rows() -> Iterable[tuple]:
        for s in sorted(scored, reverse=True):
            names = scored.pop(s)
            names.sort(key=itemgetter(0))  # quick: a list is scored in the order of the alphabet, so they nearly are
            yield from names

    c = _file(path)
    try:
        c.execute("BEGIN")
        n = c.executemany(f"INSERT INTO names({_OWN}, est, sure, worth) VALUES ({','.join('?' * 18)})", rows()).rowcount
        c.executemany("INSERT INTO texts VALUES (?,?)", ((i, t) for t, i in ids.items()))
        about = {**about, "total": n, "tlds": tlds.most_common(), "types": sorted(types), "priced": priced, "days": sorted(days.items(), key=lambda x: (x[0] is not None, x[0]))}
        c.executemany("INSERT INTO meta VALUES (?,?)", [(k, json.dumps(v)) for k, v in about.items()])
        c.execute("COMMIT")
    finally:
        c.close()
    return n


def names_of(path: str, first: int, last: int) -> list[tuple[str, int]]:
    c = sqlite3.connect(path)
    try:
        return c.execute("SELECT domain, score FROM names WHERE id BETWEEN ? AND ? ORDER BY id", (first, last)).fetchall()
    finally:
        c.close()


def with_prices(old: str, path: str, prices: list[tuple[array, bytes, array]]) -> None:
    """The same list once more, with what bulk.price_many found."""
    c = _file(path)
    try:
        c.execute("ATTACH ? AS old", (old,))
        c.execute("BEGIN")
        c.execute("CREATE TEMP TABLE p(id INTEGER PRIMARY KEY, est INTEGER, sure INTEGER, worth INTEGER)")
        ids = itertools.count(1)
        c.executemany("INSERT INTO p VALUES (?,?,?,?)", ((next(ids), e or None, s, None if w == NONE else w) for part in prices for e, s, w in zip(*part)))
        c.execute(f"INSERT INTO names(id, {_OWN}, est, sure, worth) SELECT n.id, {_OWN}, p.est, p.sure, p.worth FROM old.names n LEFT JOIN p ON p.id = n.id ORDER BY n.id")
        c.execute("INSERT INTO texts SELECT * FROM old.texts")
        c.execute("INSERT INTO meta SELECT k, CASE k WHEN 'priced' THEN 'true' ELSE v END FROM old.meta")
        c.execute("COMMIT")
    finally:
        c.close()


# ---------------------------------------------------------------- one filter, as SQL
def _day(v: str) -> int | None:
    try:
        return int(datetime.combine(date.fromisoformat(v), datetime.min.time(), timezone.utc).timestamp())
    except ValueError:
        return None


def _number(v, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


class Filter:
    """What to show of a list. The same words as the filters in the window, so a number there and its names never differ."""

    def __init__(self, about: dict, now: int):
        self.about, self.now = about, now
        steps = _steps(about.get("shop"))
        last = len(steps) - 1
        # a closeout gets cheaper every day, whatever the list said when it was read
        at = f"max(step, min({last}, {last} - (ends - {now} - 1) / {DAY}))"
        self.price = f"CASE WHEN step IS NULL THEN price ELSE CASE {at} {' '.join(f'WHEN {i} THEN {p}' for i, p in enumerate(steps))} END END" if steps else "price"
        self.live = f"(ends IS NULL OR ends > {now})" if about.get("shop") else "1"
        self.sorts = {"score": "id", "domain": "domain", "suggest": "est", "worth": f"worth - coalesce({self.price}, 0)", "price": f"({self.price})", "bids": "bids", "value": "value",
                      "ends": "ends", "drop": "ends", "tlds": "tlds", "age": "age", "type": "type", "kind": "kind", "sale": "sale"}

    def where(self, f: dict) -> tuple[str, list]:
        sql, args = [], []

        def add(cond: str, *a) -> None:
            sql.append(cond)
            args.extend(a)
        if not f.get("ended"):
            add(self.live)
        if q := str(f.get("q") or "").strip().lower():
            add("instr(domain, ?) > 0", q)
        if (v := _number(f.get("min"))) > 0:
            add("score >= ?", v)
        if (v := _number(f.get("max"))) > 0:
            add("score <= ?", v)
        if t := str(f.get("tld") or "").strip().lower():
            add(f"substr(domain, {-len(t) - 1}) = ?", "." + t)
        if some := f.get("exts"):  # any of these extensions
            add(f"substr(domain, instr(domain, '.') + 1) IN ({','.join('?' * len(some))})", *some)  # .uk is not .co.uk
        if (v := _number(f.get("minlen"))) > 0:  # without the extension
            add("instr(domain, '.') > ?", v)
        if (v := _number(f.get("maxlen"))) > 0:
            add("instr(domain, '.') <= ?", v + 1)
        if f.get("hyphens") is False:
            add("instr(domain, '-') = 0")
        if f.get("digits") is False:
            add("domain NOT GLOB '*[0-9]*'")
        if t := str(f.get("type") or ""):
            add("type = (SELECT id FROM texts WHERE t = ?)", t)
        if (v := _number(f.get("mintld"))) > 0:
            add("tlds >= ?", v)
        if (v := _number(f.get("minage"))) > 0:  # years. A name without an age fits neither
            add("age >= ?", v)
        if (v := _number(f.get("maxage"))) > 0:
            add("age <= ?", v)
        if (v := _number(f.get("maxp"))) > 0:
            add(f"({self.price}) <= ?", v)
        if (v := _number(f.get("minest"))) > 0:
            add("est >= ?", v)
        if (v := _number(f.get("sure"))) > 0:
            add("sure >= ?", v)
        if (s := f.get("sale")) in ("auction", "closeout", "offer"):
            add({"auction": "sale = 1", "closeout": "sale IN (2, 3)", "offer": "sale = 4"}[s])
        if (k := f.get("kind")) in KINDS:
            add("kind = ?", KINDS.index(k))
        if f.get("from") == "none":
            add("ends IS NULL")
        else:
            if (v := _day(str(f.get("from") or ""))) is not None:
                add("ends >= ?", v)
            if (v := _day(str(f.get("to") or ""))) is not None:
                add("ends < ?", v + DAY)
        return " AND ".join(sql) or "1", args

    def order(self, sort: str, down: bool) -> str:
        by = self.sorts.get(sort, "id")
        if by == "id":  # the file is in order of score, best first
            return "id" if down or sort != "score" else "id DESC"
        return f"{by} IS NULL, {by} {'DESC' if down else 'ASC'}, id"


# ---------------------------------------------------------------- the lists
class Making:
    """A list while it is being scored: each worker process puts its pieces into this folder."""

    def __init__(self, lists: "WholeLists", key: str, about: dict, facts: Callable[[list[str]], dict[str, list]] | None):
        self.lists, self.key, self.about, self.facts = lists, key, about, facts
        self.folder = tempfile.mkdtemp(prefix="making-", dir=lists.folder)

    def piece(self, names: list[str]) -> tuple[str, dict]:
        return self.folder, self.facts(names) if self.facts else {}

    def how(self, sales) -> dict | None:
        """What the prices are worked out with (Advisor.for_all), when they can come in the same go as the scores."""
        got = self.lists.how() if self.lists.how and sales and sales.keywords else None
        if got:
            from .scoring.price import usual_of
            got = {k: v for k, v in got.items() if k != "sales"} | {"usual": usual_of(sales)}
        self.about["priced"] = bool(got)
        return got

    def again(self, still: Iterable = ()) -> None:
        """The worker processes failed: the list is scored from the start."""
        wait([f for f in still if not f.cancel()], timeout=30)  # none may add a piece any more
        for f in Path(self.folder).iterdir():
            f.unlink()

    def done(self) -> None:
        from .scoring.bulk import in_worker
        new = self.lists.new(self.key)
        try:
            in_worker(build, self.folder, str(new), {**self.about, "made": time.time()})
            self.lists.use(self.key, new)
        except Exception:  # noqa: BLE001 - a full disk, say. The best names are there all the same
            log.exception("the whole list couldn't be kept")
            self.lists.forget(self.key)
            new.unlink(missing_ok=True)
        finally:
            self.drop()

    def drop(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)


class WholeLists:
    """One for each database: WholeLists.of(db)."""

    @classmethod
    def of(cls, db) -> "WholeLists":
        if getattr(db, "_whole", None) is None:
            db._whole = cls(None if db.path == ":memory:" else Path(db.path).resolve().parent / "names")
        return db._whole

    def __init__(self, folder: Path | None):
        self._own = tempfile.TemporaryDirectory(prefix="dropcatch-names-") if folder is None else None
        self.folder = folder or Path(self._own.name)
        self.lock = threading.Lock()
        self.files: dict[str, Path] = {}
        self._said: dict[tuple, tuple[float, object]] = {}  # (file, question) -> (when, answer)
        self._pricing: set[str] = set()
        self.how: Callable[[], dict] | None = None  # set by the app: Advisor.for_all
        self._old: list[Path] = []
        if self.folder.is_dir():
            for f in sorted(self.folder.glob("*.names")):  # the names end in the time they were made
                key = f.name.rpartition("-")[0]
                if key in self.files or key not in LISTS:
                    self._old.append(self.files.pop(key, f))
                if key in LISTS:
                    self.files[key] = f
            self._old += [f for f in self.folder.glob("*.making") if time.time() - f.stat().st_mtime > DAY]
            for d in self.folder.glob("making-*"):  # the app was closed in the middle of a list
                if time.time() - d.stat().st_mtime > DAY:
                    shutil.rmtree(d, ignore_errors=True)
            self._tidy()

    # ---- writing
    def making(self, key: str, facts: Callable[[list[str]], dict[str, list]] | None = None, **about) -> Making:
        """about: "shop" (whose price steps the closeouts follow), "currency", "link" ({name} and {item} are filled in)."""
        self.folder.mkdir(parents=True, exist_ok=True)
        return Making(self, key, {**about, "list": key}, facts)

    def new(self, key: str) -> Path:
        return self.folder / f"{key}-{time.time_ns():020d}.making"

    def use(self, key: str, path: Path) -> None:
        """A finished file takes the place of the last one."""
        ready = path.with_suffix(".names")
        os.replace(path, ready)
        with self.lock:
            if key in self.files:
                self._old.append(self.files[key])
            self.files[key] = ready
            self._said.clear()
            self._tidy()

    def version(self, key: str) -> str:
        """Another one with every new list, and once its prices are known. A page asks again when it changes."""
        with self.lock:
            f = self.files.get(key)
        return f.stem.rpartition("-")[2].lstrip("0") if f else ""

    def forget(self, key: str) -> None:
        with self.lock:
            if key in self.files:
                self._old.append(self.files.pop(key))
            self._tidy()

    def _tidy(self) -> None:
        left = []
        for f in self._old:
            try:
                f.unlink(missing_ok=True)
            except OSError:  # Windows, while a page is being read from it: next time
                left.append(f)
        self._old = left

    # ---- what each name would sell for
    def price_all(self, key: str, how: dict, wait: Callable[[], bool] = lambda: False) -> bool:
        """Work out the prices of a whole list, in worker processes of low priority. how: Advisor.for_all(). wait: a race is on, so not now."""
        from .scoring import bulk
        with self.lock:
            path = self.files.get(key)
            if path is None or key in self._pricing:
                return False
            self._pricing.add(key)
        new = None
        try:
            about = self.about(key)
            if not about or about["priced"]:
                return False
            sales = how["sales"]
            prices = bulk.price_many(str(path), about["total"], how, wait) if sales and sales.keywords else []
            new = self.new(key)
            bulk.in_worker(with_prices, str(path), str(new), prices)
            with self.lock:
                if self.files.get(key) != path:  # a newer list has come meanwhile
                    return False
            self.use(key, new)
            return True
        finally:
            with self.lock:
                self._pricing.discard(key)
            if new:
                new.unlink(missing_ok=True)

    # ---- reading
    @contextmanager
    def _open(self, key: str):
        with self.lock:
            path = self.files.get(key)
        if path is None:
            yield None, None
            return
        try:
            c = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, isolation_level=None)
        except sqlite3.OperationalError:  # deleted by hand
            yield None, None
            return
        try:
            c.execute("PRAGMA mmap_size=268435456")
            yield c, path
        finally:
            c.close()

    def _ask(self, key: str, what: str, answer: Callable, seconds: float = SAY):
        """What was worked out a moment ago is good enough for the next one who asks."""
        with self._open(key) as (c, path):
            if c is None:
                return None
            at = (path.name, what)
            hit = self._said.get(at)
            if hit and time.monotonic() - hit[0] < seconds:
                return hit[1]
            got = answer(c)
            self._said[at] = (time.monotonic(), got)
            return got

    def about(self, key: str) -> dict | None:
        """{"total", "made", "priced", "types", "tlds" ([extension, names]), "shop", ...} of a list, or None when it isn't here."""
        return self._ask(key, "about", lambda c: {k: json.loads(v) for k, v in c.execute("SELECT k, v FROM meta")}, 1e9)

    @staticmethod
    def _hide(c: sqlite3.Connection, hidden: Iterable[str]) -> str:
        """The names you hid are left out everywhere."""
        if not hidden:
            return ""
        c.execute("CREATE TEMP TABLE IF NOT EXISTS hidden(domain TEXT PRIMARY KEY) WITHOUT ROWID")
        c.executemany("INSERT OR IGNORE INTO hidden VALUES (?)", ((d,) for d in hidden))
        return " AND domain NOT IN (SELECT domain FROM hidden)"

    def counts(self, key: str, filters: list[dict], hidden: Iterable[str] = ()) -> list[int] | None:
        """How many names each filter shows, all in one look at the list."""
        about = self.about(key)
        if about is None:
            return None

        def count(c):
            w, args, sums = Filter(about, int(time.time())), [], []
            for f in filters:
                sql, a = w.where(f)
                sums.append(f"coalesce(sum({sql}), 0)")
                args += a
            return list(c.execute(f"SELECT {', '.join(sums)} FROM names WHERE 1{self._hide(c, hidden)}", args).fetchone())
        return self._ask(key, f"counts {len(hidden)} {json.dumps(filters, sort_keys=True)}", count) if filters else []

    def days(self, key: str, hidden: Iterable[str] = ()) -> list[list]:
        """[[day, names]] for the date filter: the day an offer ends or a name drops, "" for those without one."""
        about = self.about(key) or {}

        def count(c):
            now = int(time.time())
            if "days" not in about:  # a list from before version 0.27
                return c.execute(f"SELECT ends / {DAY}, count(*) FROM names WHERE {Filter(about, now).live} GROUP BY 1 ORDER BY 1").fetchall()
            if not about.get("shop"):
                return about["days"]
            today = now // DAY  # only today's offers have to be counted: some of them have ended
            left = c.execute("SELECT count(*) FROM names WHERE ends > ? AND ends < ?", (now, (today + 1) * DAY)).fetchone()[0]
            return [x for x in ([d, left if d == today else n] for d, n in about["days"] if d is None or d >= today) if x[1]]
        return self._ask(key, "days", lambda c: [["" if d is None else date.fromordinal(719163 + d).isoformat(), n] for d, n in count(c)]) or []

    def find(self, key: str, f: dict, sort: str = "", down: bool = True, start: int = 0, limit: int = PAGE, hidden: Iterable[str] = (),
             tlds: dict[str, int] | None = None) -> dict | None:
        """{"rows": a page of the names the filter shows, "more"} in the shape the lists have everywhere.
        tlds: the extensions counted since for some names, where the list itself doesn't say."""
        about = self.about(key)
        if about is None:
            return None
        with self._open(key) as (c, _):
            if c is None:
                return None
            w = Filter(about, int(time.time()))
            sql, args = w.where(f)
            sql += self._hide(c, hidden)
            c.row_factory = sqlite3.Row
            order = w.order(sort, down)
            if tlds and sort == "tlds":  # the counted ones by their count, all others after them
                c.execute("CREATE TEMP TABLE counted(domain TEXT PRIMARY KEY, n INTEGER) WITHOUT ROWID")
                c.executemany("INSERT INTO counted VALUES (?,?)", tlds.items())
                by = "coalesce((SELECT n FROM counted WHERE counted.domain = names.domain), tlds)"
                order = f"{by} IS NULL, {by} {'DESC' if down else 'ASC'}, id"
            got = c.execute(f"SELECT * FROM names WHERE {sql} ORDER BY {order} LIMIT ? OFFSET ?", (*args, limit + 1, start)).fetchall()
            texts = {}
            ids = list({r[k] for r in got for k in ("type", "verdict")})
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                texts.update(map(tuple, c.execute(f"SELECT id, t FROM texts WHERE id IN ({','.join('?' * len(part))})", part)))
        rows = [_shown(r, about, texts) for r in got[:limit]]
        for r in rows if tlds else ():
            if r["domain"] in tlds:
                r["tlds"] = tlds[r["domain"]]
        return {"rows": rows, "more": len(got) > limit}


class Walk:
    """All names of a list that a filter shows, best first, read a piece at a time: a million of them never lie in memory at
    once. The list stays the one it was, also when a new one comes meanwhile."""

    def __init__(self, lists: WholeLists, key: str, f: dict, without: Iterable[str] = (), hidden: Iterable[str] = ()):
        """Left out here: the names of the lists `without`, and the names in `hidden`."""
        self.key, self.about, self.lock = key, lists.about(key), threading.Lock()
        with lists.lock:
            path, others = lists.files.get(key), [p for k in without if k != key and (p := lists.files.get(k))]
        self.c, self.total = None, 0
        if self.about is None or path is None:
            return
        self.c = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, isolation_level=None, check_same_thread=False)
        try:
            self.c.execute("PRAGMA mmap_size=268435456")
            self.sql, self.args = Filter(self.about, int(time.time())).where(f)
            for i, p in enumerate(others):
                self.c.execute(f"ATTACH ? AS o{i}", (f"{p.as_uri()}?mode=ro",))
                self.sql += f" AND domain NOT IN (SELECT domain FROM o{i}.names)"
            self.sql += lists._hide(self.c, hidden)
            self.total = self.c.execute(f"SELECT count(*) FROM main.names WHERE {self.sql}", self.args).fetchone()[0]
            self.rows = self.c.execute(f"SELECT id, domain, score, tlds FROM main.names WHERE {self.sql} ORDER BY id", self.args)
        except Exception:
            self.close()
            raise

    def __iter__(self) -> Iterable[tuple]:
        """(id, name, score, extensions it is taken in besides its own, if the list says so)"""
        while self.c is not None:
            with self.lock:
                got = self.rows.fetchmany(2000) if self.c is not None else []
            if not got:
                return
            yield from got

    def shown(self, ids: list[int]) -> list[dict]:
        """These names with everything the list says about them."""
        out = []
        with self.lock:
            for i in range(0, len(ids) if self.c is not None else 0, 500):
                part = ids[i:i + 500]
                c = self.c.cursor()
                c.row_factory = sqlite3.Row
                got = c.execute(f"SELECT * FROM main.names WHERE id IN ({','.join('?' * len(part))}) ORDER BY id", part).fetchall()
                texts = dict(self.c.execute(f"SELECT id, t FROM main.texts WHERE id IN ({','.join('?' * 2 * len(got))})", [r[k] for r in got for k in ("type", "verdict")]).fetchall())
                out += [_shown(r, self.about, texts) for r in got]
        return out

    def close(self) -> None:
        with self.lock:
            if self.c is not None:
                self.c.close()
                self.c = None


def _iso(t: int) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _shown(r: sqlite3.Row, about: dict, texts: dict[int, str]) -> dict:
    """One name as the lists show it: the same fields the best names have."""
    from .scoring.engine import grade_for
    shop, d = about.get("shop"), r["domain"]
    out = {"domain": d, "score": r["score"], "grade": grade_for(r["score"]), "type": texts[r["type"]], "words": r["words"].split() if r["words"] else [],
           "verdict": texts[r["verdict"]]}
    if r["kind"] is not None:
        out["kind"] = KINDS[r["kind"]]
        if r["ends"]:
            out["drop_day"] = _iso(r["ends"])[:10]
            if r["ends"] % DAY:
                out["drop_at"] = _iso(r["ends"])
        out["status"] = "pending_delete" if out["kind"] == "expiring" and r["ends"] else "not checked"
    if not shop:
        return out
    ends = r["ends"]
    if ends and r["step"] is not None and shop == "godaddy":  # as in GoDaddy's own list: when the price drops next
        ends -= (len(_steps(shop)) - 1 - r["step"]) * DAY
    money = (lambda v: None if v is None else f"${v:,.0f}") if shop == "godaddy" else (lambda v: v)
    out.update(price=money(r["price"]), value=money(r["value"]) if r["value"] else None, age=r["age"], ends=_iso(ends) if ends else None)
    if r["sale"] and "{item}" in about.get("link", ""):
        out["auction"] = SALE[r["sale"]]
        out["bids"] = r["bids"]
    if about.get("currency"):
        out["currency"] = about["currency"]
    if r["tlds"] is not None:
        out.update(tlds=r["tlds"], tlds_all=r["tlds"] + 1, tld_source="estibot")
    if about.get("link") and (r["item"] or "{item}" not in about["link"]):
        out["link"] = about["link"].format(name=d.replace(".", "-") if "{item}" in about["link"] else d, item=r["item"])
    return out
