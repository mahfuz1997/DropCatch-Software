"""Filters you save, such as ".com, two words, under 12 letters, 80 or more": they run over every list at once, and tell
you when a new name fits.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time

from . import known
from .avoid import Avoid
from .clock import utcnow
from .db import DB, now_iso, parse_dt

log = logging.getLogger("dropcatch.finder")

# setting -> (label, the parts inside it that hold rows; None: the setting itself)
LISTS = {"droplists_state": ("Daily drops", None), "closeouts_state": ("Expired closeouts", ("godaddy", "dynadot")),
         "feed_godaddy_state": ("GoDaddy auctions", None), "words_state": ("Dictionary words", ("find",)), "short_state": ("Short names", ("find",)),
         "brands_state": ("Brand names", ("find",)), "geo_state": ("City + service", ("find",))}
SHOPS = {"godaddy": "GoDaddy closeouts", "dynadot": "Dynadot closeouts"}  # which of the two a name is sold at
KINDS = {"expiring": "Dropping soon", "dropped": "Free now", "closeout": "Closeouts", "auction": "Auctions"}
DEFAULTS = {"tlds": [], "words": [], "min_len": None, "max_len": None, "min_score": 80, "max_price": None, "kinds": [], "contains": [],
            "starts": "", "ends": "", "min_tlds": None, "hyphens": False, "digits": False, "avoid": True, "strength": 0}
SHOW = 2000
KEEP_POOL = 300  # seconds the merged list stays in memory after the last use
MOST = 50


def clean_rules(v: dict) -> dict:
    out = dict(DEFAULTS)
    v = v if isinstance(v, dict) else {}
    listed = lambda x: [t for t in (x if isinstance(x, list) else str(x or "").replace(",", " ").split())]  # noqa: E731
    text = lambda x: "".join(c for c in str(x or "").lower() if c.isalnum() or c == "-")[:40]  # noqa: E731
    out["tlds"] = list(dict.fromkeys(t for x in listed(v.get("tlds")) if (t := str(x).lower().strip(" .")) and t.replace(".", "").replace("-", "").isalnum()))[:60]
    out["words"] = sorted({int(x) for x in listed(v.get("words")) if str(x) in ("0", "1", "2", "3")})
    out["kinds"] = [k for k in KINDS if k in listed(v.get("kinds"))]
    out["contains"] = list(dict.fromkeys(t for x in listed(v.get("contains")) if (t := text(x))))[:100]
    out["starts"], out["ends"] = text(v.get("starts")), text(v.get("ends"))
    for k, lo, hi in (("min_len", 1, 63), ("max_len", 1, 63), ("min_score", 0, 100), ("max_price", 0, 1e7), ("min_tlds", 0, 50)):
        x = v.get(k, DEFAULTS[k])
        if x in (None, ""):
            out[k] = None
            continue
        try:
            out[k] = float(x) if k == "max_price" else int(float(x))
        except (TypeError, ValueError, OverflowError) as e:
            raise ValueError(f"{k.replace('_', ' ')} is not a number") from e
        if not lo <= out[k] <= hi:
            raise ValueError(f"{k.replace('_', ' ')} must be {lo:g} to {hi:g}")
    if out["min_len"] and out["max_len"] and out["min_len"] > out["max_len"]:
        raise ValueError("the shortest length is longer than the longest")
    for k in ("hyphens", "digits", "avoid"):
        out[k] = bool(v.get(k, DEFAULTS[k]))
    out["strength"] = {"2": 2, "3": 3}.get(str(v.get("strength")), 0)  # of the estimated price: 2 fair or strong, 3 strong only
    return out


def _price(v) -> float | None:
    try:
        return float(str(v).replace("$", "").replace(",", "")) if v not in (None, "") else None
    except ValueError:
        return None


def fits(rules: dict, r: dict) -> bool:
    """r: a row of the merged list (Finder.pool)."""
    if (r["score"] or 0) < (rules["min_score"] or 0) or (rules["tlds"] and r["tld"] not in rules["tlds"]) or (rules["kinds"] and r["kind"] not in rules["kinds"]):
        return False
    s = r["sld"]
    n = len(s.replace("-", ""))
    if (rules["min_len"] and n < rules["min_len"]) or (rules["max_len"] and n > rules["max_len"]):
        return False
    if (not rules["hyphens"] and "-" in s) or (not rules["digits"] and any(c.isdigit() for c in s)):
        return False
    if rules["words"] and min(r["parts"], 3) not in rules["words"]:
        return False
    if (rules["starts"] and not s.startswith(rules["starts"])) or (rules["ends"] and not s.endswith(rules["ends"])):
        return False
    if rules["contains"] and not any(w in s for w in rules["contains"]):
        return False
    if rules["max_price"] is not None and (p := _price(r["price"])) is not None and p > rules["max_price"]:
        return False
    return not rules["min_tlds"] or (r["tlds"] or 0) >= rules["min_tlds"]


class Finder:
    def __init__(self, db: DB, notifier, rejected=None, busy=lambda: False, strengths=lambda domains: {}):
        self.db, self.notifier, self.rejected, self.busy, self.strengths = db, notifier, rejected, busy, strengths
        self._pool: tuple[tuple, list[dict], dict[str, dict]] | None = None
        self._used = 0.0
        self._seen: tuple | None = None

    # ---------------------------------------------------------------- every list, merged
    def version(self) -> tuple:
        return tuple(self.db.stamps.get(k, 0) for k in LISTS)

    def pool(self) -> list[dict]:
        """Each name once, with what the first list that has it says."""
        return self._read()[1]

    def names(self) -> dict[str, dict]:
        """Every name on the lists with its row, also the ones the registry called taken."""
        return self._read()[2]

    def _read(self) -> tuple:
        v, self._used = self.version(), time.monotonic()
        if (had := self._pool) and had[0] == v:
            return had
        out: dict[str, dict] = {}
        taken: dict[str, dict] = {}
        for key, (label, parts) in LISTS.items():
            st = self.db.setting(key) or {}
            for part in parts or ("",):
                x = (st.get(part) or {}) if part else st
                when = known.asked(x.get("finished"))
                for r in x.get("rows") or []:
                    d = r.get("domain")
                    if not d or d in out:
                        continue
                    sld, _, tld = d.partition(".")
                    words = r.get("words") or []
                    kind = r.get("kind") if r.get("kind") in KINDS else "closeout" if key == "closeouts_state" else "auction" if key == "feed_godaddy_state" else "expiring"
                    row = {"domain": d, "sld": sld, "tld": tld, "score": r.get("score"), "grade": r.get("grade"), "type": r.get("type"), "words": words,
                           "parts": len(words) if isinstance(words, list) else len(str(words).split()), "kind": kind, "list": SHOPS.get(part, label), "status": r.get("status"),
                           "price": r.get("price"), "ends": r.get("ends"), "drops": r.get("drop_at") or r.get("drop_day") or r.get("drop"), "link": r.get("link"),
                           "shop": ("dynadot" if "dynadot" in (part, r.get("source")) else "godaddy") if kind == "closeout" else None, "currency": r.get("currency"),
                           "tlds": r.get("tlds"), "age": r.get("age"), "tld_list": r.get("tld_list"), "all_list": r.get("all_list"), "checked": when(r)}
                    if r.get("status") == "taken":
                        taken.setdefault(d, row)
                    else:
                        out[d] = row
        rows = sorted(out.values(), key=lambda r: -(r["score"] or 0))
        self._pool = (v, rows, {**taken, **out})
        return self._pool

    def current(self, rows: list[dict], fit=lambda r: True) -> list[dict]:
        """The rows as they stand now, without those that can't be had any more: taken, yours, hidden or no longer for sale."""
        now, gone, seen = utcnow(), self.rejected.names() if self.rejected else set(), known.news(self.db)
        out = []
        for r in rows:
            if (x := seen.get(r["domain"])) and (state := known.now(r["status"], r["checked"], x)) != r["status"]:
                if state in ("taken", "secured"):
                    continue
                r = {**r, "status": state, "kind": "dropped" if state == "available" else "expiring" if r["kind"] == "dropped" else r["kind"]}
            elif r["status"] == "secured":
                continue
            if not fit(r) or r["domain"] in gone:
                continue
            end = r["ends"]
            try:
                if end and (at := parse_dt(str(end).replace("Z", "+00:00"))) and at < now:
                    continue
            except ValueError:
                pass
            out.append(r)
        return out

    def matches(self, rules: dict) -> list[dict]:
        out = self.current(self.pool(), lambda r: fits(rules, r))
        if rules["strength"] and out:
            strong = self.strengths([r["domain"] for r in out])
            out = [r for r in out if strong.get(r["domain"], 0) >= rules["strength"]]
        if rules["avoid"] and out:
            held = Avoid(self.db).flags([r["domain"] for r in out[:SHOW * 2]])
            out = [r for r in out if r["domain"] not in held]
        return out

    # ---------------------------------------------------------------- your filters
    def filters(self) -> list[dict]:
        rows = self.db.q("SELECT f.*, (SELECT COUNT(*) FROM filter_hits h WHERE h.filter_id=f.id) seen FROM saved_filters f ORDER BY f.id")
        return [{**r, "rules": {**DEFAULTS, **json.loads(r["rules"])}, "notify": bool(r["notify"])} for r in rows]

    def save(self, body: dict, fid: int | None = None) -> int:
        name = str(body.get("name") or "").strip()[:80]
        if not name:
            raise ValueError("give the filter a name")
        rules, tell = clean_rules(body.get("rules") or {}), int(bool(body.get("notify", True)))
        if fid is None:
            if self.db.one("SELECT COUNT(*) n FROM saved_filters")["n"] >= MOST:
                raise ValueError(f"at most {MOST} filters")
            fid = self.db.x("INSERT INTO saved_filters(name, rules, notify, created_at) VALUES (?,?,?,?)", (name, json.dumps(rules), tell, now_iso()))
        else:
            if not self.db.one("SELECT 1 FROM saved_filters WHERE id=?", (fid,)):
                raise KeyError(fid)
            self.db.x("UPDATE saved_filters SET name=?, rules=?, notify=? WHERE id=?", (name, json.dumps(rules), tell, fid))
        self._remember(fid, [r["domain"] for r in self.matches(rules)])  # you see these now: only later ones are news
        return fid

    def delete(self, fid: int) -> None:
        self.db.x("DELETE FROM saved_filters WHERE id=?", (fid,))
        self.db.x("DELETE FROM filter_hits WHERE filter_id=?", (fid,))

    def _remember(self, fid: int, names: list[str]) -> list[str]:
        """Returns the ones that are new."""
        old = {r["domain"] for r in self.db.q("SELECT domain FROM filter_hits WHERE filter_id=?", (fid,))}
        new, at = [d for d in names if d not in old], now_iso()
        self.db.many("INSERT OR IGNORE INTO filter_hits(filter_id, domain, at) VALUES (?,?,?)", [(fid, d, at) for d in new])
        return new

    def new_names(self) -> dict[int, list[dict]]:
        out = {}
        for f in self.filters():
            got = {r["domain"]: r for r in self.matches(f["rules"])}
            new = self._remember(f["id"], list(got))
            if new and f["notify"]:
                out[f["id"]] = [got[d] for d in new]
        return out

    async def check(self) -> int:
        """After a list changed: one message for each filter that has new names."""
        got = await asyncio.to_thread(self.new_names)
        names = {f["id"]: f["name"] for f in self.filters()}
        for fid, rows in got.items():
            n = len(rows)
            lines = [f"{r['score']} {r['domain']}, {KINDS[r['kind']].lower()}" + (f", {r['price']}" if r["price"] else "") + (f", ends {str(r['ends'])[:16].replace('T', ' ')} UTC" if r["ends"] else "")
                     + (f", drops {str(r['drops'])[:10]}" if r["drops"] and not r["ends"] else "") for r in rows[:20]]
            if n > 20:
                lines.append(f"and {n - 20} more under My filters.")
            await self.notifier.send("filter", f"{n} new {'name' if n == 1 else 'names'} for {names.get(fid, 'your filter')}", "\n".join(lines))
        return sum(map(len, got.values()))

    async def loop(self) -> None:
        await asyncio.sleep(120)
        while True:
            try:
                v = self.version()
                if v != self._seen and not self.busy() and self.db.one("SELECT 1 FROM saved_filters LIMIT 1"):
                    await self.check()
                    self._seen = v
                if self._pool and time.monotonic() - self._used > KEEP_POOL:
                    self._pool = None
            except Exception:  # noqa: BLE001
                log.exception("saved filters failed")
            await asyncio.sleep(60)
