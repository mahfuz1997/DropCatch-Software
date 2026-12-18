"""What the app saw of each name on earlier days, so the market's verdict is not forgotten.

The daily lists (GoDaddy's expiring auctions, both closeout lists and Daily drops) record the names they keep: the
price, bids, linking sites and keyword registrations seen that day, and for drops what the registry said. Scoring
then reads it back as numbers such as how many closeout price steps a name has fallen through unsold, or how many
days a dropped name has lain free. Only kept names are recorded, so the table stays small (a few thousand rows a day).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS name_history(
    domain TEXT NOT NULL, day TEXT NOT NULL, source TEXT NOT NULL,
    price REAL, bids REAL, refs REAL, kwregs REAL, status TEXT,
    PRIMARY KEY(domain, day, source));
CREATE INDEX IF NOT EXISTS name_history_day ON name_history(day);
"""
CLOSEOUT_SOURCES = ("godaddy_closeout", "dynadot")
FLOOR_PRICE = 5.0
KEEP_DAYS = 800  # long enough to see a name come back a year later


def _num(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace("$", "").replace(",", ""))
    except ValueError:
        return None


def ensure(db) -> None:
    with db.lock:
        db.conn.executescript(SCHEMA)


def today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def record(db, source: str, rows: list[dict], day: str | None = None) -> int:
    """rows: {"domain", and any of "price", "bids", "refs", "kwregs", "status"}."""
    ensure(db)
    day = day or today()
    data = [(r["domain"], day, source, _num(r.get("price")), _num(r.get("bids")), _num(r.get("refs")),
             _num(r.get("kwregs")), r.get("status")) for r in rows if r.get("domain")]
    if not data:
        return 0
    with db.lock:
        db.conn.executemany(
            "INSERT INTO name_history(domain, day, source, price, bids, refs, kwregs, status) VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT(domain, day, source) DO UPDATE SET price=COALESCE(excluded.price, price), "
            "bids=COALESCE(excluded.bids, bids), refs=COALESCE(excluded.refs, refs), "
            "kwregs=COALESCE(excluded.kwregs, kwregs), status=COALESCE(excluded.status, status)", data)
        cut = (date.fromisoformat(day) - timedelta(days=KEEP_DAYS)).isoformat()
        db.conn.execute("DELETE FROM name_history WHERE day < ?", (cut,))
        db.conn.commit()
    return len(data)


def segment(domain: str) -> str:
    """The pattern class a catch rate is pooled over: LLLL, NNN, CVCV, or the length band of a word name."""
    sld, _, tld = domain.partition(".")
    if sld.isdigit():
        return f"N{len(sld)}.{tld}"
    if sld.isalpha() and len(sld) <= 4:
        return f"L{len(sld)}.{tld}"
    if "-" in sld or any(ch.isdigit() for ch in sld):
        return f"mixed.{tld}"
    return f"len{min(len(sld) // 4 * 4, 16)}.{tld}"


def _cycles(days: list[str]) -> list[list[str]]:
    """Group the days a name was seen into separate expiry cycles (a gap of 60+ days starts a new one)."""
    out: list[list[str]] = []
    for d in sorted(set(days)):
        if out and (date.fromisoformat(d) - date.fromisoformat(out[-1][-1])).days < 60:
            out[-1].append(d)
        else:
            out.append([d])
    return out


def catch_rates(db) -> dict[str, tuple[int, int]]:
    """segment -> (dropped names later seen taken, dropped names followed up) from Daily drops' rechecks."""
    ensure(db)
    seen: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for r in db.q("SELECT domain, day, status FROM name_history WHERE source='drops' ORDER BY day"):
        seen[r["domain"]].append((r["day"], r["status"] or ""))
    out: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for d, obs in seen.items():
        first = next((i for i, (_, s) in enumerate(obs) if s == "available"), None)
        if first is None or first == len(obs) - 1:
            continue  # never seen free, or not followed up yet
        seg = out[segment(d)]
        seg[1] += 1
        seg[0] += any(s == "taken" for _, s in obs[first + 1:])
    return {k: (v[0], v[1]) for k, v in out.items()}


def enrich(db, names: list[str], now: str | None = None, rates: dict | None = None) -> dict[str, dict]:
    """Numbers for scoring from what was seen on earlier days (only names with history get any)."""
    ensure(db)
    now = now or today()
    t = date.fromisoformat(now)
    rows: dict[str, list[dict]] = defaultdict(list)
    for i in range(0, len(names), 500):
        part = names[i:i + 500]
        for r in db.q(f"SELECT * FROM name_history WHERE domain IN ({','.join('?' * len(part))}) ORDER BY day",
                      part):
            rows[r["domain"]].append(r)
    rates = catch_rates(db) if rates is None and rows else (rates or {})
    out: dict[str, dict] = {}
    for d in names:
        h = rows.get(d)
        m: dict = {}
        seg = rates.get(segment(d))
        if seg and seg[1] >= 30:
            m["seg_caught"], m["seg_followed"] = seg
        if not h:
            if m:
                out[d] = m
            continue
        earlier = [r for r in h if r["day"] < now]
        # closeouts: how many price steps it has fallen through unsold, and whether the floor already failed
        co = [r for r in h if r["source"] in CLOSEOUT_SOURCES and r["price"] is not None]
        if co:
            m["hist_closeout_steps"] = max(0, len({r["price"] for r in co}) - 1)
            if any(r["price"] <= FLOOR_PRICE and r["day"] < now for r in co):
                m["hist_floor_unsold"] = 1
        # earlier expiry cycles (a name back in the lists 6-18 months later failed to sell or renew)
        cyc = _cycles([r["day"] for r in h if r["source"] != "drops"])
        if len(cyc) > 1:
            m["hist_cycles"] = len(cyc) - 1
            m["hist_prev_bids"] = max((r["bids"] or 0) for r in h if r["day"] <= cyc[-2][-1])
        # auction bids: flat across consecutive daily files
        au = [r for r in h if r["source"] == "godaddy_auction" and r["bids"] is not None]
        if len(au) >= 2:
            flat = 0
            for a, b in zip(reversed(au[:-1]), reversed(au[1:])):
                if a["bids"] == b["bids"] and a["price"] == b["price"]:
                    flat += 1
                else:
                    break
            m["hist_flat_days"] = flat
            m["hist_bids_rose"] = int(any(b["bids"] > a["bids"] for a, b in zip(au, au[1:])))
        # linking sites and keyword registrations a while ago, for decay and growth
        old_refs = [r["refs"] for r in earlier if r["refs"] is not None
                    and (t - date.fromisoformat(r["day"])).days >= 7]
        if old_refs:
            m["hist_refs_old"] = old_refs[0]
        old_kw = [r["kwregs"] for r in earlier if r["kwregs"] is not None
                  and (t - date.fromisoformat(r["day"])).days >= 30]
        if old_kw:
            m["hist_kwregs_old"] = old_kw[0]
        # drops: days a dropped name has lain free
        dr = [r for r in h if r["source"] == "drops"]
        if dr and (dr[-1]["status"] or "") == "available":
            first = next((r["day"] for r in dr if r["status"] == "available"), None)
            if first and (t - date.fromisoformat(first)).days >= 1:  # the drop day itself is not a refusal yet
                m["drop_days"] = (t - date.fromisoformat(first)).days
        if m:
            out[d] = m
    return out


def siblings(names: list[str]) -> dict[str, int]:
    """How many other extensions of each name are on the same list (lapsing in the same window)."""
    by: dict[str, int] = defaultdict(int)
    for d in names:
        by[d.split(".", 1)[0]] += 1
    return {d: by[d.split(".", 1)[0]] - 1 for d in names if by[d.split(".", 1)[0]] > 1}

