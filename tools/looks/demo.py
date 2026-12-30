"""The app filled with made-up names, for tools/looks/check.mjs. Nothing leaves this computer and nothing is bought.

    python tools/looks/demo.py PORT [SECONDS]

Every page has something to show, in every state it knows. A new page needs a line or two in `fill`: the check names the
pages that stay empty. What a press of a button changes goes to a second copy, so every look is shown the same names.
With the header "x-demo: fresh" you get the app as it is on its first day, with "x-demo: out" its sign-in page.
SECONDS moves the app's clock: the check always starts it on the same Wednesday in September, so every run looks the same.
"""
import datetime as calendar
import sys
import time

AHEAD, clock = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0, time.time


class Moved(calendar.datetime):
    @classmethod
    def now(cls, tz=None):
        return cls.fromtimestamp(time.time(), tz)


time.time = lambda: clock() + AHEAD  # both before the app is imported, as it takes these names from here
calendar.datetime = Moved

import asyncio  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import random  # noqa: E402
import shutil  # noqa: E402
import socket  # noqa: E402
import tempfile  # noqa: E402
import zipfile  # noqa: E402
from datetime import timedelta  # noqa: E402
from pathlib import Path  # noqa: E402

sys.path.insert(0, str(Path(__file__).parents[2]))
from dropcatch import auth  # noqa: E402
from dropcatch import known  # noqa: E402
from dropcatch.clock import utcnow  # noqa: E402
from dropcatch.lanes import Lane  # noqa: E402
from dropcatch.lifecycle import DomainState, Stage  # noqa: E402
from dropcatch.link import server_state  # noqa: E402
from dropcatch.money import Spending  # noqa: E402
from dropcatch.registrars import REGISTRARS  # noqa: E402
from dropcatch.rdap import RdapClient  # noqa: E402
from dropcatch.registrars.base import CAUGHT, ERROR, TAKEN, CheckResult, RegisterResult  # noqa: E402
from dropcatch.scoring import FACTORS  # noqa: E402
from dropcatch.web.app import COOKIE, create_app  # noqa: E402

FIRST = ("amber azure blue bold bright calm cedar clear clever coastal copper coral crystal daily eager early ember fair fresh golden grand green happy harbor "
         "hazel honest indigo ivory jolly keen kind lake lemon little lively lucky lunar maple meadow merry mint modern noble north ocean olive open orange "
         "pearl pine polar prime pure quick quiet rapid river royal sandy silver simple smart snowy solar steady stone summer sunny swift tidy true urban "
         "velvet vivid warm wild willow winter").split()
SECOND = ("acre anchor bakery barn bay beacon bird boat bridge cabin camp candle canvas care castle clinic cloud coffee craft creek deck dental dock farm "
          "field forge frame garden gate grove guide hall hill home house insurance island kettle kitchen lab lamp lane leaf lending light loan loft market "
          "mill motor nest paper park path pilot plant point pond porch press realty road roofing school shelf shop shore smile song station studio table tea "
          "tent tile tower toy trail travel valley view village vine wagon wave wheel window wood yard").split()
CITIES = "austin boston chicago dallas denver houston leeds madison memphis miami omaha oslo perth portland reno seattle tampa tucson".split()
SERVICES = "bakery cleaning dentist flooring landscaping lawyers locksmith movers painting plumbing roofing towing".split()
WORDS = "anchor blanket candle harvest kettle lantern meadow orchard pebble saddle thimble umbrella velvet window cuisine jardin maison garten strand playa fiesta libro".split()
BRANDS = "bravino calvera domira evoria fenola gavaro lumira melvano nivoro orvana pelvia ravino solvira tavoro velmora zanoria zoravi".split()
LONG = ["veterinaryemergencyhospital.com", "commercialrealestatelending.com", "northcarolinapersonalinjury.com", "internationalbusinessinsurance.com"]


said: dict[str, str] = {}  # where the names on the lists stand


def free(domain: str) -> bool:
    """Whether a name that has dropped is still free."""
    return domain[0] < "s"


def stay_here():
    """Whatever button is pressed: no request reaches an outside address, not through a proxy either."""
    for k in [k for k in os.environ if k.lower().endswith("_proxy")]:
        del os.environ[k]
    here = lambda host: str(host) in ("127.0.0.1", "localhost", "::1", "", "None")  # noqa: E731

    def only(how, host):
        def call(*a, **k):
            if not here(host(a)):
                raise OSError("the theme check stays on this computer")
            return how(*a, **k)
        return call
    for f in ("connect", "connect_ex"):
        setattr(socket.socket, f, only(getattr(socket.socket, f), lambda a: a[1][0] if isinstance(a[1], tuple) else ""))
    socket.getaddrinfo = only(socket.getaddrinfo, lambda a: a[0])

    # What the registry and the registrars would answer. It fits what the lists say, so looking changes nothing there.
    async def lookup(self, domain):
        s = said.get(domain) or ("available" if free(domain) else "taken")
        if s == "not checked":
            raise OSError("the registry did not answer")
        return DomainState(domain, {"available": Stage.AVAILABLE, "taken": Stage.ACTIVE, "pending_delete": Stage.PENDING_DELETE}.get(s, Stage.GRACE), confidence="high", source="rdap.example",
                           estimated_drop=utcnow() + timedelta(days=2) if s == "pending_delete" else None)

    async def check(self, domain):
        own = "" if domain.endswith((".com", ".net")) else domain[0]  # in these two every name costs the same
        return CheckResult(free(domain), 480.0 if own == "c" else 10.99, renewal=38.95 if own == "b" else 13.95, premium=own == "c")

    async def order(self, domain, years, coupon=""):  # some are caught, some are not
        n = len(domain) % 4
        return RegisterResult(TAKEN, "domain is not available") if n == 1 else RegisterResult(ERROR, "the registry is busy with maintenance") if n == 2 else RegisterResult(CAUGHT, price=10.99)

    async def at_once(self, *a, **k):  # there is nobody to spare
        return True
    RdapClient.lookup_any, Lane.turn = lookup, at_once
    for r in REGISTRARS.values():
        r.check, r._register = check, order


def fill(svc, folder: Path) -> None:
    db, r, now = svc.db, random.Random(7), utcnow()
    at = lambda **k: (now + timedelta(**k)).isoformat(timespec="milliseconds")  # noqa: E731
    day = lambda n: (now + timedelta(days=n)).date().isoformat()  # noqa: E731
    put = lambda table, **v: db.x(f"INSERT OR REPLACE INTO {table}({','.join(v)}) VALUES ({','.join('?' * len(v))})", tuple(v.values()))  # noqa: E731
    done = {"ok": True, "started": at(minutes=-9), "finished": at(minutes=-4), "ran_on": day(0), "message": ""}
    pairs = [a + b for a in FIRST for b in SECOND]
    r.shuffle(pairs)
    pairs = [n + r.choice((".com",) * 6 + (".net", ".org", ".io", ".co", ".ai")) for n in pairs[:900]]
    towns = [c + s + ".com" for c in CITIES for s in SERVICES]
    r.shuffle(towns)
    short = ["".join(r.choice(k) for k in kind) + t for kind, t in zip(
        (("bcdfgklmnpst", "aeiou", "bdgklmnrt"), ("bcdfgklmnpst", "aeiou", "bdgklmnrt", "aeio"), ("0123456789",) * 4, ("bcdfghjklm", "23456789", "npqrstvw")) * 12, (".com", ".net", ".io", ".co", ".com") * 10)]
    finds = towns[:90] + [w + t for w in WORDS for t in (".com", ".net")] + short + [b + t for b in BRANDS for t in (".com", ".ai")]

    # what names sold for: made-up numbers in NameBio's format, so that prices can be worked out
    svc.scores.import_sales("keyword," + ",".join(f"{w}_{k}" for w in ("exact", "start", "end") for k in ("sale_count", "price_avg", "price_max", "price_stddev")) + "\n" + "".join(
        f"{w},{r.randint(4, 60)},{r.randint(3000, 14000)},30000,8000,{r.randint(300, 900)},{r.randint(2000, 9000)},90000,4000,400,{r.randint(2000, 9000)},60000,3000\n"
        for w in dict.fromkeys(FIRST + SECOND + CITIES + SERVICES + WORDS)))

    # ---- the daily lists, read from files as GoDaddy writes them
    def listed(name, names, sold):
        rows = [{"domainName": n.upper(), "auctionType": "BuyNow" if sold(i) else "Bid", "auctionEndTime": (now + timedelta(hours=r.uniform(.4, 190))).strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "price": f"${r.choice((5, 11, 30, 50) if sold(i) else (10, 12, 65, 210, 1275))}", "numberOfBids": 0 if sold(i) else r.choice((0, 1, 4, 17, 63)), "domainAge": r.randint(1, 27),
                 "valuation": f"${r.randint(90, 18400):,}", "exactMatchTlds": r.randint(1, 34), "majesticReferringDomains": r.choice((0, 3, 240)), "keywordRegistrations": r.randint(1, 900),
                 "link": f"https://www.godaddy.com/domain-auctions/{n.replace('.', '-')}-{700000000 + i}?isc=json_expiring"} for i, n in enumerate(names)]
        with zipfile.ZipFile(folder / name, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("a.json", json.dumps({"meta": {}, "data": rows}))
        return str(folder / name)
    auctions, closeouts = listed("auctions.zip", LONG[:2] + pairs[:420] + finds[::2], lambda i: i % 7 == 6), listed("closeouts.zip", LONG[2:] + pairs[420:600] + finds[1::2], lambda i: True)
    feed = svc.feed._score(auctions, svc.feed.config())
    db.set_setting("feed_godaddy_state", {**feed, "kept": len(feed["rows"]), **done})
    gd = svc.closeouts._score_godaddy(closeouts, svc.closeouts.config())
    dyn = [{**x, "price": r.choice((9.99, 25, 48.5)), "value": r.randint(80, 5200), "renewal": 10.99, "age": r.randint(1, 19), "links": r.randint(0, 900), "visitors": r.randint(0, 340), "currency": "USD",
            "ends": at(hours=r.uniform(1, 90)), "link": f"https://www.dynadot.com/market/user-listings/{x['domain']}", "tlds": r.randint(0, 9)} for x in svc.scores.score_bulk(pairs[600:700], keep=100)["rows"]]
    db.set_setting("closeouts_state", {"godaddy": {**gd, "kept": len(gd["rows"]), "min_score": 50, **done}, "dynadot": {"total": len(dyn), "kept": len(dyn), "min_score": 50, "rows": dyn, **done}})
    drops = LONG + pairs[500:] + towns[60:150] + finds[60:120]
    order = {d: (day(1 + i % 3), r.randint(900, 118000) if d.endswith((".com", ".net")) else None, None) for i, d in enumerate(drops) if i % 4}
    dr = svc.drops._score({d: ("expiring" if d in order else "dropped", "Made-up list") for d in drops}, {**svc.drops.config(), "min_score": 30}, order)
    more = ["net", "org", "io", "co", "ai", "app", "dev", "shop"]
    for x in dr["rows"]:
        x.update(tlds=(n := r.randint(0, 8)), all_list=more[:n], tld_list=more[:n], all_checked=12, all_of=12, **({"status": "not checked" if len(x["domain"]) % 5 == 4 else "available" if free(x["domain"]) else "taken"} if x["kind"] == "dropped" else {}))
        said[x["domain"]] = x["status"]
        if x["kind"] == "expiring":
            put("drop_places", domain=x["domain"], day=x["drop_day"], place=x["drop_order"] or 50000)
    db.set_setting("droplists_state", {**{k: dr[k] for k in ("total", "grades", "days", "rows")}, "kept": len(dr["rows"]), "free": 41, "sources": [{"name": "Made-up list", "ok": True, "names": len(drops), "kind": "expiring"},
                                       {"name": "NameBio drop order", "ok": False, "message": "HTTPStatusError: Client error '429 Too Many Requests'", "bring": True}], **done})
    for n in range(6):
        svc.minimum.record(day(-n), dr["rows"], 30, dr["scores"])
    for f in (svc.geo, svc.words, svc.short, svc.brands):
        found = f._scan_file(auctions, "godaddy_auctions", "auction")[1] | f._scan_file(closeouts, "godaddy_closeouts", "closeout")[1]
        rows = f._score(found, 5000)
        for i, x in enumerate(rows):
            s = said.get(x["domain"]) or (None, None, "available" if free(x["domain"]) else "taken", "pending_delete")[i % 4]
            if s:
                said[x["domain"]] = s
                x.update(source="drops", ends=None, price=None, status=s, **({"kind": "expiring", "drop": day(1 + i % 3)} if s == "pending_delete" else {"kind": "dropped"}))
        db.set_setting(f.STATE_KEY, {"find": {"rows": rows, "total": 1_184_250, "found": len(rows), "sources": [], **done}})
        if f in (svc.geo, svc.words):
            asyncio.run(f.run_paste("\n".join(towns[90:130] + pairs[:40] + [w + ".org" for w in WORDS]), check=False))
    for key in list(svc.whole.files):
        svc.whole.price_all(key, svc.advisor.for_all())
    best = [x["domain"] for x in dr["rows"] if x["kind"] == "expiring"]
    dropped = [x["domain"] for x in dr["rows"] if x["status"] == "available"]

    # ---- accounts, and what they answered
    for key, cfg, on in (("dryrun", {}, True), ("namesilo", {"api_key": "made-up"}, True), ("dynadot", {"api_key": "made-up", "api_secret": "made-up"}, True), ("porkbun", {"api_key": "made-up", "secret_key": "made-up"}, False)):
        db.save_account(key, cfg, on)
    for i in range(2):
        put("races", id=i + 1, domains=json.dumps(dropped[i * 3:i * 3 + 3]), registrars=json.dumps(["namesilo", "dynadot"]), interval_ms=250, max_seconds=60, status="done", started_at=at(hours=-30 - i), ended_at=at(hours=-29.9 - i))
    for i in range(260):
        s = r.choices(("taken", "error", "rate_limited", "timeout", "caught"), (80, 4, 9, 4, 2))[0]
        db.log_attempt("race" if i % 3 else "schedule", 1 + i % 2, (dropped + best)[i % 9], ("namesilo", "dynadot", "porkbun")[i % 3], s, "", 200, {"taken": "domain is not available", "rate_limited": "too many requests, slow down"}.get(s, s), r.randint(90, 900))
    db.set_setting("speed_state", {"at": at(hours=-3), "rows": {"namesilo": {"ms": 184.2, "error": ""}, "dynadot": {"ms": 96.4, "error": ""}}})
    db.set_setting("buyers", {"auto": False})  # the panel stands still as it was filled: nothing is looked up when a name is opened

    # ---- catching
    states = ("queued", "taken", "expired", "redemption", "pending_delete", "available", "registering", "secured", "lost", "needs_attention", "error", "practiced")
    for i, s in enumerate(states + ("pending_delete",) * 5):
        put("watches", domain=(best if s == "pending_delete" else pairs[700:])[i], every_min=15, registrar=("namesilo", "auto", "dynadot")[i % 3], mode="auto" if i % 4 else "notify", status=s, checks=i * 31, last_checked=at(minutes=-i), next_check=at(minutes=9),
            source=("drops", "manual")[i % 2], rejections=i % 3, estimated_drop=at(hours=20 + i * 7), confidence=("high", "medium", "low")[i % 3], note="insufficient funds in the account" if s == "needs_attention" else None, max_price=(None, 12.5)[i % 2], score=98 - i * 2)
    for i, s in enumerate(("queued", "armed", "running", "caught", "missed", "paused", "practiced", "queued", "queued")):
        start = {"running": -.2, "caught": -26, "missed": -50, "practiced": -30}.get(s, 14 + i * 6)
        put("schedules", domain=(best[8:] if i % 2 else dropped)[i], start_at=at(hours=start), end_at=at(hours=start + 1), interval_ms=500, registrar=("auto", "namesilo", "dynadot")[i % 3], status=s, caught_by="namesilo" if s == "caught" else None,
            last_response="domain is not available" if s in ("running", "missed") else None, created_at=at(days=-2), source=("watch", "manual")[i % 2], expected_at=at(hours=start + .1))
    for i, (s, service) in enumerate(zip(("placed", "caught", "won", "lost", "free", "cancelled", "placed"), ("dropcatch", "snapnames", "namejet", "dynadot") * 2)):
        put("backorders", domain=best[20 + i], service=service, status=s, via=("you", "api")[i % 2], score=96 - i, price=(None, 59.0)[i % 2], placed_at=at(days=-i), drop_at=at(hours=20 + i * 9), check_at=at(days=3), registrar="Example Registrar 14, LLC" if s in ("caught", "lost") else None)
    for i, (d, why) in enumerate((("chosen", "Number 1 of the 5 a day you allow"), ("planned", "Drops around 28 Dec 19:12 UTC, and passes your minimum and your rules"), ("bought", "Caught in its drop window"), ("missed", "The window ended after 4,120 requests without it. Last answer: domain is not available"),
                                  ("lost", "Someone else registered it"), ("skipped", "It is on your never-buy list: gambling"), ("held", "It may be a trademark: 3 marks with the same word"), ("failed", "NameSilo refused it 5 times in a row: insufficient funds"), ("practice", "Would have raced for it through NameSilo, at about $10.99"),
                                  ("waiting", "5 better names that day. It takes the place of the first one that falls out"), ("switched", "Dynadot refused 4 times in a row (too many requests)"), ("replaced", "It takes the place of a name that was renewed"), ("resumed", "DropCatch had stopped in the middle of this window, and went on with it")) * 2):
        put("decisions", at=at(hours=-i * 5), domain=(best + dropped)[i], do=d, why=why, score=99 - i, registrar=("", "namesilo")[i % 2], n=1 + i % 4)
    for i in range(6):
        svc.practice.note(db, (dropped + best)[i], ("race", "free")[i % 2], "namesilo", 10.99, 97 - i)
    db.x("UPDATE practice SET outcome='taken', by_whom='Example Registrar 14, LLC' WHERE domain=?", (dropped[0],))
    for i in range(5):
        put("run_checks", day=day(-i - 1), names=40 - i, inside=37 - i, median=2.1 + i, width=38, off=json.dumps([0.5, -3.2, 12.4]), at=at(days=-i))
        put("drop_pace", day=day(-i), pace=0.0236 + i / 5000, names=57 - i, at=at(days=-i))
    db.set_setting("precheck_state", {"at": at(hours=-1), "level": "warn", "names": best[:3], "rows": [{"key": "namesilo", "title": "NameSilo", "kind": "account", "level": "ok", "text": "Keys, contact and balance are fine", "notes": []}, {"key": "limits", "title": "Today's name limit is nearly used up", "kind": "app", "level": "warn", "text": "You allow 10 names a day"}]})

    # ---- choosing
    for n in (best + dropped + pairs)[:48]:
        svc.scores.score(n)
    starred = best[:9] + best[20:21] + dropped[:4] + [d for d, s in said.items() if s == "taken"][:1] + pairs[1:3]
    said["goldencraftlane.com"] = "not checked"  # and nobody has looked at this one yet
    svc.shortlist.add([*starred, "goldencraftlane.com"], None)
    known.remember(db, *((d, said.get(d, "taken"), at(days=2)) for d in starred))
    for n in best[:4]:
        svc.shortlist.note(n, "A clinic in town uses the .net. Ask them first.")
    for i, n in enumerate((best + dropped)[:14]):
        put("lookups", domain=n, at=at(minutes=-i * 7), stage=("available", "pending_delete", "registered", "redemption", "grace")[i % 5], expires=at(days=40 * i - 60), estimated_drop=at(days=i), confidence=("high", "medium", "low")[i % 3], source="rdap.example")
        put("trademarks", domain=n, checked_at=at(hours=-2), level=("ok", "look", "bad")[i % 3], marks=json.dumps([{"name": n.split(".")[0], "office": "EUIPO", "status": "Registered", "owner": "Example Ltd", "classes": [35, 42]}] if i % 3 else []))
    svc.finder.save({"name": "Two-word .com names for shops and clinics", "rules": {"tlds": ["com"], "words": [2], "max_len": 14, "min_score": 60}})
    svc.finder.save({"name": "Short AI names", "notify": False, "rules": {"tlds": ["ai", "io"], "max_len": 9}})
    for i, n in enumerate(best[:30]):
        put("filter_hits", filter_id=1 + i % 2, domain=n, at=at(hours=-i))
    used = {"own": ["com"], "live": ["org", "net", "io", "ai", "app"], "every": False, "min_score": 50, "most": 0, "sources": [], "min_len": None, "max_len": None, "max_price": None, "hyphens": True, "digits": True, "trust": True}
    db.set_setting("livetwins_state", {"used": used, "done": 2481300, "total": 2481300, "silent": 12, "passed": 1204000, "ok": True, "message": "", "finished": at(minutes=-9), "stopped": False, "full": False, "rows": [
        {**x, "live": [{"tld": t, "title": f"{x['sld'].title()}, a made-up company", "to": "example.com" if k == 1 else None} for k, t in enumerate(("org", "net", "io", "ai", "app", "co")[:1 + i % 6])]}
        for i, x in enumerate(svc.finder.pool()[:60])]})
    svc.rejected.add(["goldencasino.com", "luckypoker.net", "wildbet.org"])

    # ---- sales
    for n in range(4):
        svc.reports.add("\n".join(f"{x} ${r.randint(700, 48000):,}" for x in r.sample(pairs[700:], 24)), day(-1 - n), "Made-up report")
    svc.reports.add("\n".join(f"{x} ${r.randint(300, 9000):,}" for x in pairs[860:870]), day(-3), own=True)
    kinds = (("Sedo", "reported", "@made_up_seller"), ("Example Auction", "seen", ""), ("Afternic", "reported", "NameBio"), ("", "reported", ""), ("Example Market", "confirmed", "example.com"))
    twice = db.q("SELECT s.domain, s.price, r.day FROM report_sales s JOIN reports r ON r.id=s.report ORDER BY s.domain LIMIT 12")  # NameHot has these too
    svc.reports.take([{**x, "venue": "Sedo", "level": "reported", "reporter": "@made_up_seller", "sure": True} for x in twice]
                     + [{"domain": x, "price": float(r.randint(200, 52000)), "day": day(-(i % 9)), "sure": True, **dict(zip(("venue", "level", "reporter"), kinds[i % 5]))} for i, x in enumerate(pairs[540:700])])
    svc.reports.settle()
    db.set_setting("namehot_state", {"ok": True, "message": "", "updated": at(hours=-2), "new": 37})
    svc.comps.add(("domain,price,date,venue\n" + "".join(f"{x},{r.randint(900, 26000)},2026-0{1 + i % 9}-14,Example Market\n" for i, x in enumerate(pairs[700:760]))).encode())
    ids = [f.id for f in FACTORS[:60]]
    for n in range(4):
        svc.learning._note("changed" if n % 2 else "same", {ids[n]: 1.0}, {ids[n]: 1.08, ids[n + 9]: .94} if n % 2 else {ids[n]: 1.0}, {"names": 1200, "before": .701, "after": .709})
        for i, x in enumerate(pairs[n * 60:n * 60 + 60]):
            put("learn_names", domain=x, day=day(-2 - n), source=("drops", "bids")[i % 2], score=55 + i % 45, state=("waiting", "caught", "free", "kept")[i % 4])

    # ---- your names, and the people who want them
    buy = Spending.of(db)
    for i in range(16):
        buy.record((dropped[4:] + pairs[770:])[i], ("namesilo", "dynadot", "porkbun", "godaddy")[i % 4], (None, 10.44, 38.0)[i % 3], ("watch", "race")[i % 2], at(days=-i * 23 - 1))
    own = [x["domain"] for x in db.q("SELECT domain FROM portfolio ORDER BY id")]
    for i, n in enumerate(own):
        db.x("UPDATE portfolio SET asking=?, floor=?, score=?, expires=?, notes=?, listed=? WHERE domain=?", ((None, 2400, 18900)[i % 3], (None, 1500)[i % 2], 98 - i * 3, at(days=(-2, 6, 25, 140, 300)[i % 5]), "Bought for the clinic idea" if i % 4 == 0 else None, None, n))
    db.x("UPDATE portfolio SET status='sold', sold_price=4850, sold_at=? WHERE domain=?", (at(days=-3), own[2]))
    db.x("UPDATE portfolio SET status='gone' WHERE domain=?", (own[3],))
    db.x("UPDATE portfolio SET registry='expired: renew it now' WHERE domain=?", (own[5],))
    for i, s in enumerate(("open", "answered", "accepted", "paid", "transferred", "declined", "gone", "open")):
        o = svc.offers.add({"domain": own[6 + i], "who": ("Example Buyer", "A dental clinic", "Example Holdings International")[i % 3], "contact": "buyer@example.com", "amount": (400, 1500, 12500)[i % 3]})
        for step in {"paid": ("accepted", "paid"), "transferred": ("accepted", "paid", "transferred"), "open": ()}.get(s, (s,)):
            svc.offers.edit(o, {"status": step, **({"reply": 2900} if step == "answered" else {}), **({"remind_at": day(4)} if i == 1 else {})})
    for i, s in enumerate(("queued", "alert", "rising", "falling", "stable", "unlisted", "error")):
        put("price_watches", id=i + 1, domain=pairs[800 + i], source=("sedo", "afternic", "dan", "godaddy")[i % 4], every_min=60, threshold_pct=10, direction="both", status=s, price=1200 + i * 450, prev_price=1000 + i * 480, currency="USD", last_checked=at(minutes=-8), next_check=at(minutes=50),
            error="The page did not answer" if s == "error" else None)
        for n in range(40):
            put("price_history", watch_id=i + 1, at=at(days=n - 40), price=1000 + i * 400 + r.randint(-90, 90) + n * 6)
        if i in (1, 2, 3):
            put("alerts", watch_id=i + 1, at=at(hours=-i * 3), domain=pairs[800 + i], source="sedo", price=1200 + i * 450, prev_price=1000 + i * 480, change_pct=(20, 13.2, -4.8)[i - 1])
    svc.closeouts.alerts.add("godaddy", {**gd["rows"][0], "ends": at(days=3)}, 5)

    # ---- what became of the names you did not get
    for i, (why, gap) in enumerate((("late", -4.2), ("refused", 1.4), ("slow", 2.8), ("beaten", 0.3), ("beaten", 0.1), (None, None))):
        put("outcomes", domain=pairs[840 + i], added_at=at(days=-i - 1), score=97 - i * 3, reason="lost", tries=40 + i * 190, checked_at=at(days=-i), checks=1, result="taken" if why else "free", registrar="DropCatch.com 1042 LLC" if i % 2 else "Example Registrar 14, LLC", registered_at=at(days=-i - 1),
            for_sale=i % 2, gap=gap, expected_at=at(days=-i - 1, seconds=-1), why=why)
    for i in range(240):
        put("outcomes", domain=f"skipped{i}.com", added_at=at(days=-25), score=99 - i % 34, reason="skipped", result=("taken", "free", "taken", "kept")[i % 4] if i % 9 else None, registrar="Example Registrar 14, LLC", for_sale=i % 3 == 0, checks=1, checked_at=at(days=-1), registered_at=at(days=-24), expected_at=at(days=-24, seconds=i % 40), tlds=i % 9)
    db.set_setting("server", {"url": "https://drop.example.com", "link_key": "made-up"})
    db.set_setting("backup_state", {"ok": True, "at": at(hours=-5), "last_ok": at(hours=-5), "message": ""})
    db.set_setting("report_reminder", {"on": True, "time": "00:00"})


def serve(port: int) -> None:
    stay_here()
    import uvicorn
    folder = Path(tempfile.mkdtemp(prefix="dropcatch-looks-"))
    try:
        cookies = {}

        def app(name, copy=None):
            home = folder / name
            home.mkdir()
            if copy:
                shutil.copytree(copy, home, dirs_exist_ok=True)
            made = create_app(str(home / "demo.db"), start_services=False)
            db = made.state.svc.db
            if not auth.has_admin(db):
                auth.set_admin(db, "admin", "made-up password")
            cookies[name] = auth.login(db, "admin", "made-up password")
            return made
        shown = app("shown")
        fill(shown.state.svc, folder)
        svc = shown.state.svc
        svc.server.last, svc.server.at = server_state(svc, "0.0.0"), utcnow().isoformat()  # My server shows a copy of this one
        svc.db.checkpoint()
        keep = known.remember  # what a look finds out is shown on every list from then on. Here each opening has to be like the last one
        known.remember = lambda db, *said: None if db is svc.db else keep(db, *said)
        apps = {"shown": shown, "pressed": app("pressed", folder / "shown"), "fresh": app("fresh")}

        # sent as a change, but they only answer a question
        asks = {f"/api/{x}" for x in ("estimates", "names/find", "reports/read", "compare", "filters/try", "portfolio/prices/preview", "shortlist/check")}

        async def pick(scope, receive, send):
            if scope["type"] == "http":
                asked = dict(scope["headers"])
                name = "fresh" if asked.get(b"x-demo") == b"fresh" else "shown" if scope["method"] in ("GET", "HEAD") or scope["path"] in asks else "pressed"
                if asked.get(b"x-demo") != b"out" and scope["path"] != "/api/auth/logout":  # signed in without the login page, and "Log out" ends no session
                    scope = {**scope, "headers": [h for h in scope["headers"] if h[0] != b"cookie"] + [(b"cookie", f"{COOKIE}={cookies[name]}".encode())]}

                async def reply(m):
                    await send({**m, "headers": [*m["headers"], (b"x-demo", name.encode())]} if m["type"] == "http.response.start" else m)
                return await apps[name](scope, receive, reply)
            return await shown(scope, receive, send)
        uvicorn.run(pick, port=port, log_level="warning")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    serve(int(sys.argv[1]))
