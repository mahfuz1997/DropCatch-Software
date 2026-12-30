"""City + service domains: a place (city, county, country, state, island, region) followed by a local or travel
service, such as KuwaitDiving.com, CaymanCarRental.com, MallorcaPrivateChef.com or AustinPlumber.com. Local
businesses, lead-generation sites and tour operators buy them.

Both word lists live in the database, so you can add, switch off and import your own:

* geo_places: about 200,000 built-in places (GeoNames via geonamescache, CC BY 4.0: every place of 500+ people,
  every US county, all countries and US states) plus about 400 islands, regions and resort towns
  (geo_lists.DESTINATIONS).
* geo_services: the last word of a service phrase ("diving", "rental", "chef", "plumber"; "pestcontrol"), by
  category. The words before it can be any real words: "scuba diving", "luxury villa", "private guide".

A name matches when it is a place followed by a service phrase: city first, then the service (KuwaitDiving, not
DivingKuwait). Places that are also everyday words (Nice, Mobile, Reading, small
towns called Hope or Liberty) are marked "common word", and matches on villages or short town names that are mostly
word fragments are marked "doubtful"; both are hidden by default and you can show them, or change a place's mark.

On the City + service page the app scans the expired-domain lists it already reads (the daily drop lists, GoDaddy
closeouts, Dynadot closeouts and GoDaddy's 1.1M expired auctions) for such names, ranks them by geo value and asks the
registry about the dropped and expiring ones.
"""
from __future__ import annotations

import asyncio
import gzip
import logging
import os
import pickle
import re
import threading
import time
from concurrent.futures import BrokenExecutor
from datetime import datetime, timezone
from operator import itemgetter
from typing import Callable

from . import geo_lists as G
from .aside import in_order, politely
from .db import DB, now_iso
from .findnames import find_names, tlds
from .known import STAGE_STATUS
from .lifecycle import TLD_POLICIES
from .scoring import lexicon as L
from .scoring import text as T
from .shelf import Shelf

log = logging.getLogger("dropcatch.geo")

KEEP_WORDS = 600  # seconds the word tables stay in memory after a scan
PROCESSES = 6     # at most so many worker processes look through one list; each needs the word tables for it
SHARE = 6 * 3600  # seconds a downloaded list serves the finders when its server can't say whether there is a newer one

SEED_VERSION = 2  # bump when the built-in lists change: missing entries are added, your edits are kept
KINDS = ("city", "county", "state", "country", "destination")
SHORT_MIN_POP = 100_000  # a town of 3-5 letters smaller than this is mostly a word fragment ("mut", "ales")
SMALL_TOWN = 5_000       # villages: the name is real but few businesses there buy a domain


def doubtful(name: str, kind: str, pop: int) -> bool:
    """A match on this place is probably not about the place: a tiny village, or a short town name that is mostly
    a fragment of other words. Shown, but marked, so you can hide them."""
    if kind in ("country", "state", "destination", "county"):
        return False
    return pop < SMALL_TOWN or (len(name) < 6 and pop < SHORT_MIN_POP)
FIND_SOURCES = {"drops": "Daily drop lists", "godaddy_closeouts": "GoDaddy closeouts",
                "dynadot": "Dynadot closeouts", "godaddy_auctions": "GoDaddy expired auctions (1.1M names)"}
DEFAULTS = {"sources": {"drops": True, "godaddy_closeouts": True, "dynadot": True, "godaddy_auctions": True},
            "check_top": 300, "keep": 5000, "enabled": False, "hour_utc": 16}
_NOT_MODIFIER = L.FUNCTION_WORDS - {"and"}
# Words that follow a possessive place: "atlantas top latin dj" is Atlanta's top Latin DJ, not "stop latin dj".
_AFTER_POSSESSIVE = {"top", "best", "finest", "premier", "leading", "favorite", "favourite", "own",
                     "first", "number", "original", "local", "trusted", "elite", "luxury", "budget"}

# Place names that are first of all everyday words or first names: a hit is usually not about the place.
COMMON = {
    "man", "nice", "san", "sale", "male", "surprise", "van", "mobile", "split", "sector", "orange", "independence",
    "universal", "bush", "enterprise", "bath", "warren", "oral", "commonwealth", "springs", "paradise", "metro",
    "marathon", "tours", "norman", "nancy", "hub", "derby", "delta", "buffalo", "logan", "hail", "chad", "reading",
    "mary", "george", "elizabeth", "kennedy", "ann", "tyler",
    "kent", "brandon", "richardson", "leon",
    "vladimir", "batman", "toyota", "guinea", "turkey", "jordan", "reunion", "jersey",
    "lagos", "zion", "carmel", "coach", "best", "mission", "union", "liberty", "hope", "opportunity", "eureka",
    "harmony", "concord", "temple", "normal", "plain", "plains", "college", "university", "center", "centre",
    "park", "garden", "gardens", "angeles", "chester",
    "dover", "jasper", "eagle", "pleasant", "fairfield", "franklin", "clinton",
    "marion", "milton", "auburn", "ashland", "dayton", "troy", "sparta", "jupiter", "venus", "mars",
    "lafayette", "beaumont", "pierre", "laurel", "manor", }


def norm(s: str) -> str:
    return "".join(ch for ch in str(s).lower() if "a" <= ch <= "z")


def _common(name: str, kind: str, pop: int) -> bool:
    if name in COMMON:
        return True
    if kind in ("country", "state"):
        return False
    z = T.zipf(name)
    return ((z >= 3.0 and pop < 100_000) or (z >= 3.9 and pop < 500_000)) and _everyday(name)


def _everyday(name: str) -> bool:
    """An everyday word, not only a name: WordNet has it as an adjective, verb or adverb, or as a common noun. Its
    proper nouns (Miami, Tampa, Orlando: a place, person or group with few senses) are not everyday words."""
    from .scoring.lexdata import wn
    w = wn(name) or (wn(name[:-1]) if name.endswith("s") else None)
    if not w:
        return False
    pos, senses, lex, _ = w
    return any(c in pos for c in "avr") or not (lex in ("location", "person", "group") and senses <= 4)


def builtin_places() -> list[tuple]:
    """(name, kind, cc, pop, region, common) for every built-in place."""
    from .scoring.text import DATA
    rows: dict[str, tuple] = {}
    with gzip.open(DATA / "geo_places.tsv.gz", "rt", encoding="utf-8") as f:
        for line in f:
            name, kind, cc, pop, region = line.rstrip("\n").split("\t")
            rows[name] = (name, kind, cc, int(pop), region)
    for name, cc in G.DESTINATIONS.items():
        old = rows.get(name)  # a curated destination beats a small town, or a town of the same name elsewhere (Bali, IN)
        if old is None or old[1] in ("city", "county") and (old[3] < 100_000 or old[2] != cc):
            rows[name] = (name, "destination", cc, rows.get(name, (0, 0, 0, 0))[3], "")
    return [(*r, int(name in COMMON or _common(name, r[1], r[3]) if r[1] != "destination" else name in COMMON))
            for name, r in rows.items()]


def builtin_services() -> list[tuple]:
    return sorted(G.SERVICE_CATEGORY.items())


def seed(db: DB, force: bool = False) -> dict:
    """Add the built-in places and services that are missing (all of them on first run). Your own entries and your
    changes to built-in ones (switched off, common-word mark) are kept. When the built-in lists change, built-in
    service words take their new category, retired ones go, and built-in places no longer counted as everyday words
    (Miami, Tampa) lose that mark."""
    if not force and (db.setting("geo_seed") or 0) >= SEED_VERSION:
        return {"places": 0, "services": 0}
    places, services = builtin_places(), builtin_services()
    known, words = {r["name"] for r in db.q("SELECT name FROM geo_places")}, {r["word"]: r for r in db.q("SELECT word, category, custom FROM geo_services")}
    new, more = in_order((r for r in places if r[0] not in known), itemgetter(0)), [r for r in services if r[0] not in words]  # see DB.many
    db.many("INSERT OR IGNORE INTO geo_places(name, kind, cc, pop, region, common) VALUES (?, ?, ?, ?, ?, ?)", new)
    db.many("INSERT OR IGNORE INTO geo_services(word, category) VALUES (?, ?)", more)
    if not force and (db.setting("geo_seed") or 0) > 0:  # an upgrade of older built-in lists
        db.many("UPDATE geo_services SET category=? WHERE word=? AND custom=0",
                [(cat, w) for w, cat in services if w in words and words[w]["category"] != cat])
        now = {w for w, _ in services}
        db.many("DELETE FROM geo_services WHERE custom=0 AND word=?", [(w,) for w, r in words.items() if not r["custom"] and w not in now])
        db.many("UPDATE geo_places SET common=0 WHERE name=? AND custom=0 AND common=1", [(r[0],) for r in places if not r[5] and r[0] in known])
    db.set_setting("geo_seed", SEED_VERSION)
    return {"places": len(new), "services": len(more)}


CATEGORY_VALUE = {"Legal": 25, "Health & medical": 22, "Travel & tours": 22, "Water & outdoor": 22,
                  "Lodging & stays": 22, "Real estate & property": 20, "Home services": 20,
                  "Hospitality staff & events": 18, "Finance & business services": 16, "Beauty & fitness": 16,
                  "Auto & transport": 14, "Food & drink": 14, "Pets & animals": 14, "Education & childcare": 14,
                  "Shopping & retail": 10, "Community & local info": 8}


def geo_value(m: dict, domain: str) -> int:
    """0-100: how good a city + service name is as a local / travel lead-generation name, apart from the general
    score (these names often score low there, being long and specific). Bigger places, high-value services
    (legal, travel, health, home services), .com or the place's own country extension, one-word services, no
    hyphen and a short label rank first. Everyday-word places and doubtful matches rank last."""
    kind, pop = m.get("place_kind"), m.get("pop") or 0
    place = {"country": 30, "destination": 26, "state": 24, "county": 18}.get(kind)
    if place is None:
        place = 30 if pop >= 1_000_000 else 26 if pop >= 300_000 else 22 if pop >= 100_000 else \
            16 if pop >= 30_000 else 10 if pop >= 5_000 else 4
    label, _, tld = domain.partition(".")
    ext = 20 if tld == "com" else 12 if tld == (m.get("cc") or "").lower() or tld == "co.uk" and m.get("cc") == "GB" \
        else 10 if tld in ("net", "org", "co") else 4
    words = len(str(m.get("service", "")).split())
    clean = (0 if "-" in label else 10) + {1: 15, 2: 10}.get(words, 5) + (5 if len(label) <= 15 else 0)
    v = place + CATEGORY_VALUE.get(m.get("category", ""), 12) + ext + clean
    v -= 20 if m.get("common") else 0
    v -= 25 if m.get("doubtful") else 0
    return max(0, min(100, v))


MAX_PASTE = 200_000
_BARE = re.compile(r"[a-z0-9][a-z0-9-]*[a-z0-9]", re.I)
_SPACED = re.compile(r"[a-z]+(?: [a-z-]+){1,3}\.([a-z]{2,24})", re.I)
_TALK = frozenset("a an and at best bid buy by check checked domain domains dropped dropping expired expiring for free from get "
                  "have here i in is it like listing look name names new now of on only or price register registered sale "
                  "see sell sold taken the this to top try via visit want was we with you your available auction".split())


def parse_pasted(text: str) -> list[str]:
    """Domain names from pasted text, however noisy. On top of find_names, this tab reads two things a list of city or
    word names often holds: a space inside the name ("Mallorca photographer.com"), and a name without its extension,
    which gets .com. In a noisy text a bare word only counts when it reads as several words run together."""
    tidy = not find_names(text or "")
    out = []
    for line in (text or "").splitlines():
        first = re.split(r"[,;\t|]", line)[0].strip().strip('"\'')
        words = first.lower().rsplit(".", 1)[0].split()
        if (m := _SPACED.fullmatch(first)) and m.group(1).lower() in tlds() and not _TALK.intersection(words):
            line = first.replace(" ", "")
        elif _BARE.fullmatch(first) and re.search("[a-z]", first, re.I) and first.lower() not in (
                "domain", "domains", "domainname", "name", "names"):
            plain = first.replace("-", "")
            if tidy or (first == first.lower() and len(plain) >= 8 and T.zipf(plain) == 0 and len(T.segment(plain) or ()) > 1):
                line = first + ".com"
        out.append(line)
    return find_names("\n".join(out))[:MAX_PASTE]


def _ENGLISH() -> dict:
    return T.english()


class Index:
    """The enabled places and services, in memory for fast matching."""

    def __init__(self, places: dict[str, tuple], services: dict[str, str]):
        self.places, self.services = places, services
        self.max_service = max((len(w) for w in services), default=0)

    @classmethod
    def load(cls, db: DB) -> "Index":
        places = {r["name"]: (r["kind"], r["cc"] or "", r["pop"] or 0, r["region"] or "", bool(r["common"]))
                  for r in db.q("SELECT name, kind, cc, pop, region, common FROM geo_places WHERE enabled=1")}
        services = {r["word"]: r["category"] for r in db.q("SELECT word, category FROM geo_services WHERE enabled=1")}
        return cls(places, services)

    def phrase(self, s: str) -> tuple[str, ...] | None:
        """s as a service phrase (its last word or words a service), or None."""
        if s in self.services:
            return (s,)
        seg = T.segment(s)
        if not seg:
            return None
        ws = list(seg)
        for k in (3, 2, 1):  # the longest ending that is a service: "pest control" before "control"
            if len(ws) >= k and "".join(ws[-k:]) in self.services:
                head, mods = "".join(ws[-k:]), ws[:-k]
                # "and" right after the place joins it to a name ("sydney and donal wedding"), not a service
                if len(mods) <= 2 and not any(w in _NOT_MODIFIER for w in mods) and mods[:1] != ["and"]:
                    return (*mods, head)
                return None
        return None

    def match(self, sld: str) -> dict | None:
        """The place and the service in a name's label ("caymancarrental"), or None."""
        s = sld.lower().replace("-", "")
        if not s.isalpha() or len(s) < 6:
            return None
        best = None
        for i in range(3, len(s) - 1):
            place, rest = s[:i], s[i:]
            p, owner = self.places.get(place), place
            if p is None and place.endswith("s") and not place.endswith("ss") and place[:-1] in self.places:
                q = self.places[place[:-1]]  # possessive: "atlantas" = atlanta's, for well-known places only
                if q[2] >= 50000 and not q[4] and not doubtful(place[:-1], q[0], q[2]):
                    p, owner = q, place[:-1]
            if p is None:
                continue
            ph = self.phrase(rest)
            if not ph or (owner != place and (len(ph) < 2 or ph[0] not in _AFTER_POSSESSIVE)):
                continue
            if len(ph) > 1 and len(place + ph[0]) > len(place) + 1 and place + ph[0] in _ENGLISH():
                continue  # the place is the start of a longer word: "mito" + "sis" is mitosis
            weak = doubtful(owner, p[0], p[2])
            # a sure place beats a doubtful one, then the longer ("caymanislands" over "cayman"), then the bigger
            key = (not weak, not p[4], len(place), p[2])
            if best is None or key > best[0]:
                best = (key, owner, p, ph, weak)
        if best is None:
            return None
        _, place, (kind, cc, pop, region, common), ph, weak = best
        return {"place": place, "place_kind": kind, "cc": cc, "pop": pop, "region": region, "common": common,
                "doubtful": weak, "service": " ".join(ph),
                "category": G.PHRASE_CATEGORY.get("".join(ph[-2:])) or self.services.get(ph[-1], "")}


def _told(hits, source: str, kind: str) -> dict[str, dict]:
    """What a list says about each name found in it, and what the finder said."""
    from .feeds import other_tlds
    out = {}
    for r, m in hits:
        sold = r.get("auctionType") == "BuyNow"  # the auctions' file holds the closeouts too
        out[r["domainName"]] = {"source": "godaddy_closeouts" if sold else source, "kind": "closeout" if sold else kind, "price": r.get("price"), "value": r.get("valuation"),
                                "ends": r.get("auctionEndTime"), "link": r.get("link"), "bids": r.get("numberOfBids"),
                                "age": r.get("domainAge"), **other_tlds(r.get("exactMatchTlds")), **m}
    return out


# In a worker process. The finds come back in packets, so that the app can unpack them bit by bit and a race gets its turn in between.
def _look_in_file(shared: tuple, turn: tuple[int, int]) -> tuple[int, list[tuple[int, bytes]]]:
    from .feeds import share_of_hits
    cls, what, path, source, kind = shared
    finder, seen, out = cls.stand_in(what), 0, []
    try:
        for i, n, hits in share_of_hits(path, finder.hit, *turn):
            seen += n
            if hits:
                out.append((i, pickle.dumps(_told(hits, source, kind), pickle.HIGHEST_PROTOCOL)))
    finally:
        finder._forget()  # up to 120 MB in each process
    return seen, out


def _look_at_names(shared: tuple, names: list[str]) -> list[bytes]:
    cls, what = shared
    finder = cls.stand_in(what)
    try:
        said = {d: m for d in names if (m := finder.hit(d))}
    finally:
        finder._forget()
    found = list(said.items())
    return [pickle.dumps(dict(found[i:i + 1000]), pickle.HIGHEST_PROTOCOL) for i in range(0, len(found), 1000)]


class GeoService:
    # Another finder (words.WordService) reuses the whole scan by changing these and hit().
    CONFIG_KEY, STATE_KEY = "geo", "geo_state"
    VALUE, HIT = "geo", "place"  # the ranking field, and the field every match has
    LABEL = "city + service"

    def __init__(self, db: DB, scores, rdap, drops, closeouts, feed):
        self.db, self.scores, self.rdap = db, scores, rdap
        self.drops, self.closeouts, self.feed = drops, closeouts, feed
        self.running: set[str] = set()
        self.progress: dict[str, str] = {}
        self.making: dict[str, dict] = {}  # a scan whose names are scored already, but not all looked up yet
        self.hold = lambda: False  # set by the app: a race is on or near, so the daily scan waits a little
        self._saving = threading.Lock()
        self._index: Index | None = None
        self._used: float | None = None  # when a scan last needed the word tables

    # ---------------------------------------------------------------- settings and state
    def config(self) -> dict:
        cfg = {**DEFAULTS, **(self.db.setting(self.CONFIG_KEY) or {})}
        cfg["sources"] = {**DEFAULTS["sources"], **(cfg.get("sources") or {})}
        return cfg

    def save_config(self, body: dict) -> dict:
        cfg = self.config()
        for k, v in body.items():
            if k == "sources" and isinstance(v, dict):
                cfg["sources"].update({s: bool(x) for s, x in v.items() if s in FIND_SOURCES})
            elif k in ("check_top", "keep", "hour_utc"):
                n = int(v)
                lo, hi = {"check_top": (0, 2000), "keep": (100, 20000), "hour_utc": (0, 23)}[k]
                if not lo <= n <= hi:
                    raise ValueError(f"{k} must be {lo}-{hi}")
                cfg[k] = n
            elif k == "enabled":
                cfg[k] = bool(v)
        self.db.set_setting(self.CONFIG_KEY, cfg)
        return cfg

    def state(self, rows: bool = True) -> dict:
        st = self.db.setting(self.STATE_KEY, rows=rows) or {}
        out = {}
        for part in ("find", "paste"):
            x = {**(st.get(part) or {}), **self.making.get(part, {})}
            if not rows:
                x.pop("rows", None)
            out[part] = {**x, "running": part in self.running, "progress": self.progress.get(part, "")}
        return out

    def _save(self, part: str, value: dict) -> None:
        with self._saving:
            st = self.db.setting(self.STATE_KEY) or {}
            st[part] = value
            self.db.set_setting(self.STATE_KEY, st)

    def index(self) -> Index:
        now = self._index
        if now is None:
            seed(self.db)
            now = self._index = Index.load(self.db)
        return now

    def changed(self) -> None:
        self._index = None

    def rest(self) -> bool:
        """The word tables take up to 120 MB and are made again in a second or two, so they go some time after a scan."""
        if self.running or self._used is None or time.monotonic() - self._used < KEEP_WORDS:
            return False
        self._used = None
        self.changed()
        self._forget()
        return True

    def _forget(self) -> None:
        """Another finder lets go of its own tables here."""

    # ---------------------------------------------------------------- the word lists
    def lists_summary(self) -> dict:
        """How many there are of each kind. Counting them takes 0.15 s, so it is done again only after a change."""
        return self.db.kept("geo lists", self.db.stamps.get("geo lists", 0), self._summary)

    def edited(self) -> None:
        self.db.saved("geo lists")
        self.changed()

    def _summary(self) -> dict:
        seed(self.db)
        kinds = {r["kind"]: r["n"] for r in self.db.q(
            "SELECT kind, COUNT(*) n FROM geo_places WHERE enabled=1 GROUP BY kind")}
        cats = {r["category"]: r["n"] for r in self.db.q(
            "SELECT category, COUNT(*) n FROM geo_services WHERE enabled=1 GROUP BY category")}
        one = lambda sql: self.db.one(sql)["n"]  # noqa: E731
        return {"places": one("SELECT COUNT(*) n FROM geo_places WHERE enabled=1"), "kinds": kinds,
                "places_off": one("SELECT COUNT(*) n FROM geo_places WHERE enabled=0"),
                "places_custom": one("SELECT COUNT(*) n FROM geo_places WHERE custom=1"),
                "places_common": one("SELECT COUNT(*) n FROM geo_places WHERE enabled=1 AND common=1"),
                "services": one("SELECT COUNT(*) n FROM geo_services WHERE enabled=1"), "categories": cats,
                "services_off": one("SELECT COUNT(*) n FROM geo_services WHERE enabled=0"),
                "services_custom": one("SELECT COUNT(*) n FROM geo_services WHERE custom=1"),
                "countries": [r["cc"] for r in self.db.q(
                    "SELECT cc, SUM(pop) p FROM geo_places WHERE cc != '' GROUP BY cc ORDER BY p DESC")]}

    def places(self, q: str = "", kind: str = "", cc: str = "", min_pop: int = 0, common: str = "",
               enabled: str = "", custom: bool = False, limit: int = 200, offset: int = 0,
               order: str = "pop") -> dict:
        seed(self.db)
        where, args = [], []
        if q:
            where.append("name LIKE ?"); args.append(f"%{norm(q)}%")
        if kind:
            where.append("kind=?"); args.append(kind)
        if cc:
            where.append("cc=?"); args.append(cc.upper())
        if min_pop:
            where.append("pop>=?"); args.append(int(min_pop))
        if common in ("0", "1"):
            where.append("common=?"); args.append(int(common))
        if enabled in ("0", "1"):
            where.append("enabled=?"); args.append(int(enabled))
        if custom:
            where.append("custom=1")
        w = (" WHERE " + " AND ".join(where)) if where else ""
        total = self.db.one(f"SELECT COUNT(*) n FROM geo_places{w}", args)["n"]
        sort = "name" if order == "name" else "pop DESC, name"
        rows = self.db.q(f"SELECT * FROM geo_places{w} ORDER BY {sort} LIMIT ? OFFSET ?",
                         [*args, max(1, min(int(limit), 5000)), max(0, int(offset))])
        return {"total": total, "rows": rows}

    def add_places(self, text: str, kind: str = "destination", cc: str = "") -> dict:
        """One place a line: "name", or "name, kind, country code, population"."""
        rows, bad = {}, []
        for line in str(text).splitlines():
            parts = [p.strip() for p in line.replace("\t", ",").split(",")]
            if not parts or not parts[0]:
                continue
            name = norm(parts[0])
            k = (parts[1].lower() if len(parts) > 1 and parts[1] else kind) or "destination"
            c = (parts[2].upper() if len(parts) > 2 and parts[2] else cc.upper())[:3]
            try:
                pop = int(float(parts[3])) if len(parts) > 3 and parts[3] else 0
            except ValueError:
                pop = 0
            if len(name) < 3 or k not in KINDS:
                bad.append(line.strip()[:60]); continue
            rows.setdefault(name, []).append((name, k, c, pop))
        had = self.db.among("SELECT name FROM geo_places WHERE name IN", rows)
        self.db.many("INSERT INTO geo_places(name, kind, cc, pop, region, common, enabled, custom) "
                     "VALUES (?, ?, ?, ?, '', 0, 1, 1) ON CONFLICT(name) DO UPDATE SET kind=excluded.kind, "
                     "cc=CASE WHEN excluded.cc != '' THEN excluded.cc ELSE cc END, "
                     "pop=MAX(pop, excluded.pop), enabled=1", [r for same in rows.values() for r in same], safe=True)
        self.edited()
        return {"added": len(rows) - len(had), "updated": len(had), "bad": bad}

    def set_place(self, name: str, enabled: bool | None = None, common: bool | None = None) -> None:
        if not self.db.one("SELECT name FROM geo_places WHERE name=?", (name,)):
            raise KeyError(name)
        if enabled is not None:
            self.db.x("UPDATE geo_places SET enabled=? WHERE name=?", (int(enabled), name))
        if common is not None:
            self.db.x("UPDATE geo_places SET common=? WHERE name=?", (int(common), name))
        self.edited()

    def delete_place(self, name: str) -> str:
        """Your own entries are deleted; built-in ones are switched off (an update would bring them back)."""
        row = self.db.one("SELECT custom FROM geo_places WHERE name=?", (name,))
        if not row:
            raise KeyError(name)
        if row["custom"]:
            self.db.x("DELETE FROM geo_places WHERE name=?", (name,))
        else:
            self.db.x("UPDATE geo_places SET enabled=0 WHERE name=?", (name,))
        self.edited()
        return "deleted" if row["custom"] else "switched off"

    def services(self, q: str = "", category: str = "") -> list[dict]:
        seed(self.db)
        where, args = [], []
        if q:
            where.append("word LIKE ?"); args.append(f"%{norm(q)}%")
        if category:
            where.append("category=?"); args.append(category)
        w = (" WHERE " + " AND ".join(where)) if where else ""
        return self.db.q(f"SELECT * FROM geo_services{w} ORDER BY category, word", args)

    def add_services(self, text: str, category: str = "Business & local") -> dict:
        """One service a line: "word or phrase" or "phrase, category". Phrases are stored without spaces."""
        rows, bad = [], []
        cats = set(G.SERVICES) | {r["category"] for r in self.db.q("SELECT DISTINCT category FROM geo_services")}
        for line in str(text).replace(";", "\n").splitlines():
            parts = [p.strip() for p in line.split(",")]
            word = norm(parts[0]) if parts else ""
            cat = parts[1] if len(parts) > 1 and parts[1] else category
            if len(word) < 2:
                if line.strip():
                    bad.append(line.strip()[:60])
                continue
            cat = next((c for c in cats if c.lower() == cat.lower()), cat.strip()[:40] or "Business & local")
            rows.append((word, cat))
        self.db.many("INSERT INTO geo_services(word, category, enabled, custom) VALUES (?, ?, 1, 1) "
                     "ON CONFLICT(word) DO UPDATE SET category=excluded.category, enabled=1", rows, safe=True)
        self.edited()
        return {"added": len(rows), "bad": bad}

    def set_service(self, word: str, enabled: bool) -> None:
        if not self.db.one("SELECT word FROM geo_services WHERE word=?", (word,)):
            raise KeyError(word)
        self.db.x("UPDATE geo_services SET enabled=? WHERE word=?", (int(enabled), word))
        self.edited()

    def delete_service(self, word: str) -> str:
        row = self.db.one("SELECT custom FROM geo_services WHERE word=?", (word,))
        if not row:
            raise KeyError(word)
        if row["custom"]:
            self.db.x("DELETE FROM geo_services WHERE word=?", (word,))
        else:
            self.db.x("UPDATE geo_services SET enabled=0 WHERE word=?", (word,))
        self.edited()
        return "deleted" if row["custom"] else "switched off"

    def restore(self) -> dict:
        """Add back built-in entries you deleted and switch every built-in entry on again; your own stay."""
        got = seed(self.db, force=True)
        self.db.x("UPDATE geo_places SET enabled=1 WHERE custom=0")
        self.db.x("UPDATE geo_services SET enabled=1 WHERE custom=0")
        self.edited()
        return got

    # ---------------------------------------------------------------- find: scan today's lists
    def hit(self, domain: str) -> dict | None:
        """What this finder sees in a name (place and service, with its geo value), or None."""
        m = self.index().match(domain.partition(".")[0])
        return {**m, "geo": geo_value(m, domain)} if m else None

    def carried(self):
        """What a worker process needs to do what hit() does."""
        return self.index()

    @classmethod
    def stand_in(cls, what) -> "GeoService":
        """In a worker process: a finder that can do nothing but hit()."""
        finder = cls.__new__(cls)
        finder._index = what
        return finder

    def _shared(self, work: Callable, size: float, shared: tuple, parts: Callable[[int], list]) -> list | None:
        """The work done by several worker processes at once. size: how many of them it is worth. None: do it here."""
        from .scoring import bulk
        n = int(min(size, bulk.workers(), PROCESSES))
        if n < 2:
            return None
        try:
            return bulk.spread(work, (type(self), self.carried(), *shared), parts(n))
        except (BrokenExecutor, OSError) as e:
            log.warning("worker processes failed (%s); looking through the list in one instead", e)
            return None

    def _match_all(self, items: dict[str, dict]) -> dict[str, dict]:
        names = list(items)
        if (got := self._shared(_look_at_names, len(names) / 15_000, (), lambda n: [names[i::n] for i in range(n)])) is not None:
            said = {}
            for b in politely((b for part in got for b in part), 1):
                said.update(pickle.loads(b))  # written by this app's own workers
            return {d: {**items[d], **said[d]} for d in names if d in said}
        out = {}
        for d, info in politely(items.items()):
            m = self.hit(d)
            if m:
                out[d] = {**info, **m}
        return out

    def _scan_file(self, path: str, source: str, kind: str) -> tuple[int, dict[str, dict]]:
        from .feeds import read_hits
        got = self._shared(_look_in_file, os.path.getsize(path) / 1_000_000, (path, source, kind), lambda n: [(i, n) for i in range(n)])
        if got is not None:
            out = {}
            for _, b in politely(sorted(x for _, pieces in got for x in pieces), 1):  # in the order of the file
                out.update(pickle.loads(b))  # written by this app's own workers
            return sum(n for n, _ in got), out
        seen = [0]
        out = _told(read_hits(path, self.hit, seen), source, kind)
        return seen[0], out

    async def run_find(self) -> dict:
        if "find" in self.running:
            return {"ok": False, "message": "already running"}
        self.running.add("find")
        self.progress["find"] = "Waiting for another scan to finish…"
        try:
            async with self.closeouts.queue():  # the finders read the same lists: one after the other
                return await self._find()
        finally:
            self._used = time.monotonic()
            self.running.discard("find")
            self.making.pop("find", None)
            self.progress.pop("find", None)

    async def _find(self) -> dict:
        cfg = self.config()
        state = {"started": now_iso()}
        try:
            found: dict[str, dict] = {}
            report = []
            src = cfg["sources"]

            async def step(key, coro):
                self.progress["find"] = f"Reading {FIND_SOURCES[key]}…"
                try:
                    total, got = await coro
                    for d, info in got.items():
                        found.setdefault(d, info)
                    report.append({"source": key, "name": FIND_SOURCES[key], "ok": True, "names": total,
                                   "found": len(got)})
                except Exception as e:  # noqa: BLE001 - one broken source must not stop the others
                    log.warning("geo find: %s failed: %s", key, e)
                    report.append({"source": key, "name": FIND_SOURCES[key], "ok": False,
                                   "message": f"{e}"[:200] or type(e).__name__})

            if src.get("drops"):
                await step("drops", self._from_drops())
            if src.get("godaddy_closeouts"):
                await step("godaddy_closeouts", self._from_godaddy(self.closeouts.godaddy_url, "godaddy_closeouts",
                                                                   "closeout"))
            if src.get("dynadot") and self.db.account("dynadot"):
                await step("dynadot", self._from_dynadot())
            if src.get("godaddy_auctions"):
                await step("godaddy_auctions", self._from_godaddy(self.feed.url, "godaddy_auctions", "auction"))
            if not report:
                raise ValueError("no list is switched on")
            self.progress["find"] = f"Scoring {len(found):,} names…"
            rows = await asyncio.to_thread(self._score, found, cfg["keep"])
            free_like = [r for r in rows if r["kind"] in ("dropped", "expiring")]
            res = {"total": sum(r.get("names", 0) for r in report), "found": len(found), "rows": rows, "sources": report, "message": ""}
            self.making["find"] = res  # scored, so you can look at them while the registry is asked
            await self.check(free_like, cfg["check_top"], "find")
            state.update(ok=True, finished=now_iso(), **res)
        except Exception as e:  # noqa: BLE001 - shown in the UI; the old list stays
            log.exception("%s scan failed", self.LABEL)
            old = (await asyncio.to_thread(self.db.setting, self.STATE_KEY) or {}).get("find") or {}
            state.update(ok=False, finished=now_iso(), message=f"{e}"[:300] or type(e).__name__,
                         rows=old.get("rows", []), sources=old.get("sources", []))
        await asyncio.to_thread(self._save, "find", state)
        return {"ok": state["ok"], "message": state.get("message", "")}

    async def _from_drops(self) -> tuple[int, dict]:
        from .droplists import parse_drop_order, parse_list

        def read(raw: bytes) -> tuple[list[str], dict[str, str]]:
            order = parse_drop_order(raw, datetime.now(timezone.utc))
            if order is None:
                return parse_list(raw), {}
            return list(order), {d: x[0] for d, x in order.items()}

        lists = [(s, await self.drops.read(s["url"], read, SHARE)) for s in self.drops.config()["sources"] if s.get("enabled", True)]

        def merge() -> tuple[int, dict]:
            items: dict[str, dict] = {}
            for s, (got, day) in lists:
                for d in politely(got, 2000):
                    if d not in items or s["kind"] == "dropped":
                        items[d] = {"source": "drops", "kind": s["kind"], "list": s["name"]}
                    if day and items[d]["kind"] == "expiring":  # deletions start at the registry's drop hour
                        items[d]["drop"] = f"{day[d]}T{TLD_POLICIES['com'].drop_hour_utc:02d}:00:00Z"
            return sum(len(got) for _, (got, _) in lists), self._match_all(items)
        return await asyncio.to_thread(merge)

    async def _from_godaddy(self, url: str, source: str, kind: str) -> tuple[int, dict]:
        async with Shelf.of(self.db).file(url, keep=SHARE) as path:
            return await asyncio.to_thread(self._scan_file, str(path), source, kind)

    async def _from_dynadot(self) -> tuple[int, dict]:
        recs, cur = await self.closeouts.dynadot_list(keep=SHARE)
        items = {r["domain"]: {"source": "dynadot", "kind": "closeout", "price": r.get("price"),
                               "value": r.get("value"), "ends": r.get("ends"), "age": r.get("age"), "link": r["link"],
                               "currency": cur} for r in recs}
        return len(recs), await asyncio.to_thread(self._match_all, items)

    def _score(self, found: dict[str, dict], keep: int) -> list[dict]:
        if not found:
            return []
        res = self.scores.score_bulk(list(found), save=False, keep=None)
        rows = []
        for r in res["rows"]:
            info = found.get(r["domain"], {})
            rows.append({**r, **info, "status": info.get("status") or (
                "for sale" if info.get("kind") == "closeout" else "auction" if info.get("kind") == "auction"
                else "not checked")})
        rows.sort(key=lambda r: (-r.get(self.VALUE, 0), -r["score"]))
        return rows[:keep]

    async def check(self, rows: list[dict], limit: int, part: str = "") -> None:
        sem = asyncio.Semaphore(6)
        rows, done = rows[:max(0, limit)], 0

        async def one(r):
            nonlocal done
            async with sem:
                if part:
                    self.progress[part] = f"Asking the registry about the best {len(rows):,} names: {done:,} done…"
                try:
                    st = await self.rdap.lookup_any(r["domain"])
                    r["status"] = STAGE_STATUS.get(st.stage.value, "unknown")
                    dropping = st.stage.value in ("grace", "redemption", "pending_delete")
                    # the day in the registry's own deletion list beats an estimate from the dates
                    r["drop"] = (r.get("drop") or (st.estimated_drop and st.estimated_drop.isoformat())
                                 if dropping else None)
                except Exception as e:  # noqa: BLE001 - never call a name free when the lookup failed
                    r["status"] = "unknown"
                    r["note"] = f"lookup failed: {e}"[:120]
                r["checked"] = now_iso()
                done += 1

        await asyncio.gather(*(one(r) for r in rows))

    # ---------------------------------------------------------------- paste: evaluate your own list
    async def run_paste(self, text: str, check: bool = True) -> dict:
        """Evaluate a list you paste (any expired or expiring list): city + service matches with their geo value
        and score, the rest with their score only. The best matches are checked at the registry."""
        if "paste" in self.running:
            return {"ok": False, "message": "already running"}
        names = parse_pasted(text)
        if not names:
            raise ValueError("no domain names found in the text")
        self.running.add("paste")
        cfg = self.config()
        state = {"started": now_iso(), "pasted": len(names)}
        try:
            self.progress["paste"] = f"Matching {len(names):,} names…"
            items = {d: {"source": "pasted", "kind": "pasted"} for d in names}
            found = await asyncio.to_thread(self._match_all, items)
            self.progress["paste"] = f"Scoring {len(names):,} names…"
            rows = await asyncio.to_thread(self._score_paste, names, found)
            top = [r for r in rows if r.get(self.HIT)] if check else []
            res = {"total": len(names), "found": len(found), "rows": rows, "message": ""}
            self.making["paste"] = {**state, **res}
            await self.check(top, cfg["check_top"], "paste")
            state.update(ok=True, finished=now_iso(), **res)
        except Exception as e:  # noqa: BLE001 - shown in the UI
            log.exception("%s paste failed", self.LABEL)
            state.update(ok=False, finished=now_iso(), message=f"{e}"[:300] or type(e).__name__, rows=[])
        finally:
            if state.get("finished"):  # not when the app is closing
                await asyncio.to_thread(self._save, "paste", state)
            self._used = time.monotonic()
            self.running.discard("paste")
            self.making.pop("paste", None)
            self.progress.pop("paste", None)
        return {"ok": state["ok"], "message": state.get("message", "")}

    def _score_paste(self, names: list[str], found: dict[str, dict]) -> list[dict]:
        res = self.scores.score_bulk(names, save=False, keep=None)
        rows = []
        for r in res["rows"]:
            info = found.get(r["domain"]) or {"source": "pasted", "kind": "pasted"}
            rows.append({**r, **info, "status": "not checked"})
        rows.sort(key=lambda r: (r.get(self.HIT) is None, -r.get(self.VALUE, 0), -r["score"]))
        return rows[:MAX_PASTE]

    # ---------------------------------------------------------------- daily scan
    def due(self, now: datetime | None = None) -> bool:
        cfg = self.config()
        if not cfg["enabled"]:
            return False
        now = now or datetime.now(timezone.utc)
        last = ((self.db.setting(self.STATE_KEY, rows=False) or {}).get("find") or {}).get("started", "")
        return now.hour >= cfg["hour_utc"] and not last.startswith(now.date().isoformat())

    async def loop(self) -> None:
        while True:
            try:
                if self.due() and not self.hold():
                    await self.run_find()
                self.rest()
            except Exception:  # noqa: BLE001
                log.exception("%s loop failed", self.LABEL)
            await asyncio.sleep(60)
