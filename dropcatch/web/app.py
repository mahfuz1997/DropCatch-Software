"""The DropCatch console: a FastAPI app serving a JSON API and a single-page UI."""

from __future__ import annotations

import asyncio
import base64
import csv
import hashlib
import io
import json
import logging
import re
import sys
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .. import __version__, auth, backup, known, link, proxy, punctual, selling
from ..aside import Answering, Raw, Unchanged, politely, to_json
from ..backorders import SERVICES as BACKORDER_SERVICES, Backorders
from ..db import DB, mask, now_iso, unmask
from ..engine import RegistrarPool, utcnow
from ..jobs import RaceService, Scheduler, Watcher, cut_off, keep, recover_names
from ..notify import Notifier
from ..prices import PriceService
from ..rdap import RdapClient
from ..registrars import REGISTRARS
from ..registrars.base import Note
from ..choice import pick
from ..claude import FILE as CLAUDE_FILE, Claude
from ..closeouts import SOURCES as CLOSEOUT_SOURCES, CloseoutService
from ..droplists import DropListService, unzipped
from ..namebio import NameBioService
from ..advice import Advisor
from ..avoid import TOPICS, clean_settings as avoid_ok
from ..calm import NEAR, Calm, Hold
from ..clock import Clock
from ..droptimes import DropTimes, is_order
from ..follow import Follower
from ..learning import Learning
from ..livetwins import EXTS, LiveTwins, TICKS
from ..telegram_bot import TelegramBot
from ..lanes import Lane
from ..money import Portfolio, Spending
from ..minimum import Minimum
from ..offers import Offers
from ..plan import Planner
from ..results import Results
from ..speed import Speed
from ..trademark import Trademarks
from ..updates import Updater
from ..feeds import FeedService
from .. import geo as GEO
from ..geo import GeoService
from .. import words as WORDS
from ..findnames import find_names
from ..names import clean, normalize
from .. import tldcount
from .. import report
from ..blocklist import Blocklist
from ..buyers import Buyers
from ..catchers import Catchers
from ..comps import Comps
from ..salesreport import SalesReports
from ..namehot import NameHotService
from ..pace import Pace
from ..pastuse import PastUse
from ..precheck import PreCheck
from ..shortlist import Rejected, Shortlist, Taste
from ..tidy import Tidy
from .. import books, calendar as CAL, importer, quotes, vault
from ..confirm import Confirm
from ..finder import KINDS as FILTER_KINDS, SHOW as FILTER_SHOW, Finder, clean_rules
from ..namekinds import BrandService, ShortService
from ..practice import Practice
from ..twins import Twins
from ..weekly import Weekly
from ..whole import WholeLists
from ..rehearsal import Rehearsal
from ..rivals import Rivals, Use
from ..scoring.bulk import get_ready
from ..scoring.service import ScoreService, extract_domains
from ..scoring import ready as word_tables, valid

log = logging.getLogger("dropcatch.web")
STATIC = Path(__file__).parent / "static"
HASHED = re.compile(r"-[\w-]{8}\.(?:js|css|woff2)$")
COOKIE = "dc_session"
MAX_SCORE_LIST = 2_000_000
OVER = 200  # finished windows on the Schedule page until you ask for the older ones
PRIVATE = ("precheck_state", "pace_state", "catchers_state", "weekly_state", "guide_state", "practice", "short_state", "brands_state", "livetwins_state", "words_state", "geo_state", "blocklist_state", "backup_state", "plan_state", "speed_state", "server", "link_key", "claude_key", "learn", "report_", "price_lessons", "namehot")  # settings with their own routes


class Services:
    def __init__(self, db: DB):
        self.db = db
        self.notifier = Notifier(db)
        self.pool = RegistrarPool(db)
        self.rdap = RdapClient()
        self.races = RaceService(db, self.pool, self.notifier)
        self.scheduler = Scheduler(db, self.pool, self.notifier)
        self.watcher = Watcher(db, self.pool, self.notifier, self.rdap, self.scheduler)
        self.prices = PriceService(db, self.pool, self.notifier)
        self.scores = ScoreService(db, self.rdap)
        self.feed = FeedService(db, self.scores, self.watcher, self.notifier)
        self.drops = DropListService(db, self.scores, self.watcher, self.notifier, self.rdap)
        self.closeouts = CloseoutService(db, self.scores, self.pool, self.notifier, self.rdap)
        self.geo = GeoService(db, self.scores, self.rdap, self.drops, self.closeouts, self.feed)
        self.words = WORDS.WordService(db, self.scores, self.rdap, self.drops, self.closeouts, self.feed)
        self.short, self.brands = (k(db, self.scores, self.rdap, self.drops, self.closeouts, self.feed) for k in (ShortService, BrandService))
        self.namebio = NameBioService(db, self.scores)
        self.clock = Clock()
        self.spending = Spending.of(db)
        self.portfolio = Portfolio(db, self.rdap, self.notifier)
        self.results = self.drops.results = Results(db, self.rdap, self.scores)
        self.updates = Updater(db, self.notifier)
        self.backups = backup.Backups(db, busy=lambda: bool(self.races.racers or self.scheduler.racers))
        self.backorders = Backorders(db, self.pool, self.rdap, self.notifier)
        self.trademarks = self.watcher.trademarks = Trademarks(db, self.scores)
        self.server = link.Server(db, self.scheduler, self.scores)
        self.times = self.scheduler.times = self.drops.times = self.results.times = DropTimes(db, self.rdap)
        self.times.live = self.scheduler.live = Follower(db, self.times, self.rdap)
        self.times.busy = lambda: self.drops.running or self.drops.due()
        self.advisor = self.portfolio.advisor = Advisor(db, self.scores)
        WholeLists.of(db).how = self.advisor.for_all
        self.offers = self.advisor.offers = Offers(db)
        racing = lambda: bool(self.races.racers or self.scheduler.racers)  # noqa: E731
        self.speed = Speed(db, busy=racing)
        self.calm = Calm(db, racing)
        self.learning = Learning(db, self.scores, self.rdap, self.times, busy=Hold(self.calm))
        self.plan = Planner(db, self.scores, self.notifier, self.advisor, self.times, self.trademarks,
                            busy=lambda: self.drops.running or self.drops.due())
        self.bot = TelegramBot(db, self.watcher, self.notifier, self.stop_buying)
        self.minimum = Minimum(db)
        self.buyers = Buyers(db, self.extensions, listed=lambda: self.drops.state().get("rows") or [], busy=lambda: self.calm.busy(NEAR))
        self.rehearsal = Rehearsal(db, self.plan, self.times, self.speed, self.clock, self.rdap, self.notifier)
        self.pace = Pace(db, self.pool, busy=racing)
        self.tidy = Tidy(db, self.calm, self.backups)
        self.precheck = PreCheck(db, self.pool, self.notifier, self.clock)
        self.catchers = Catchers(db, busy=racing)
        self.blocklist = db._blocklist = Blocklist(db)  # Avoid reads it too
        self.pastuse, self.comps = PastUse(db), Comps(db)
        self.reports = SalesReports(db, self.scores, self.advisor, busy=Hold(self.calm), notifier=self.notifier)
        self.learning.sold = self.reports.sold
        self.namehot = NameHotService(db, self.reports)
        self.shortlist, self.taste = Shortlist(db, self.scores, lambda: self.finder.names()), Taste(db)
        self.weekly = Weekly(db, self.notifier, self.results, busy=racing)
        self.watcher.on_out = self.drops.fell_out
        self.practice, self.confirm = Practice(db, self.rdap), Confirm(db, self.pool, self.rdap, self.notifier)
        self.rejected = Rejected(db)
        self.finder = Finder(db, self.notifier, self.rejected, racing, self.advisor.strengths)
        self.livetwins = LiveTwins(db, self.finder, self.rdap, self.calm.busy)
        for s in (self.drops, self.closeouts, self.feed, self.geo, self.words, self.short, self.brands, self.namebio, self.blocklist, self.namehot):
            s.hold = Hold(self.calm)
        self.whole = WholeLists.of(db)
        self.claude = Claude(self)
        self._own_warm = False
        self._marks_of, self._marks = None, {}  # mark(): worked out once for each name
        self._making_rows, self._rows = threading.Lock(), {}  # rows_of()
        self.tasks: list[asyncio.Task] = []

    async def extensions(self, domain: str) -> list[str]:
        """The other extensions a name is taken in, counted now."""
        row = {"domain": domain}
        await tldcount.count_rows(self.rdap, [row], 1)
        return row.get("all_list") or row.get("tld_list") or []

    def mark(self, rows: list[dict] | None) -> list[dict]:
        """What the app knows about list rows beyond their score: on a blocklist, like the names you star. Names you hid are left out."""
        now = (self.blocklist.version(), self.taste.version())
        if now != self._marks_of:
            self._marks_of, self._marks = now, {}
        marks, rows, gone = self._marks, rows or [], self.rejected.names()
        if gone:
            rows = [r for r in rows if r["domain"] not in gone]
        new = [{k: r.get(k) for k in ("domain", "type", "words")} for r in rows if r["domain"] not in marks]
        for r in self.taste.mark(self.blocklist.mark(new)):
            marks[r["domain"]] = {k: r[k] for k in ("listed", "taste") if k in r}
        return [{**r, **m} if (m := marks.get(r["domain"])) else r for r in rows]

    def with_rivals(self, rows: list[dict]) -> list[dict]:
        """Names of Daily drops for the screens: with the marks, and how likely someone else wants each one."""
        rivals = Rivals.of(self.db)
        return [{**r, "rivals": rivals.chance(r["domain"], r["score"], r.get("tlds"))} if r.get("status") == "pending_delete" else r
                for r in self.mark(rows)]

    def seen(self, key: str) -> known.News:
        """What is known about names since a list was made. The closeouts are for sale, whatever the registry says."""
        return {} if key == "closeouts_state" else known.news(self.db)

    def states(self, names: list[str]) -> dict[str, str | None]:
        """Where these names stand now, as far as anything here knows."""
        listed, seen = self.finder.names(), known.news(self.db)
        return {d: known.state(d, listed.get(d) or {}, seen) for d in names}

    def rows_of(self, key: str, saved=None) -> dict[str, Raw]:
        """The names of a saved list as the pages show them, ready to be sent: part of the list ("" for a list without parts)
        -> its names. The pages ask again every minute, and a megabyte of text takes a while to make. So that is done once
        for each change: another list, star, hidden name or blocklist, a name on it that was bought, taken or came free
        meanwhile, and for Daily drops a result of a name that dropped."""
        drops, seen = key == "droplists_state", self.seen(key)
        with self._making_rows:  # whoever asks while it is made gets the same one
            now = (self.db.stamps.get(key), drops and self.db.stamps.get("outcomes"), self.blocklist.version(), self.taste.version(), self.rejected.names())
            had, news = self._rows.get(key), lambda on: {d: x[0] for d, x in seen.items() if d in on}
            if not had or had[0] != now or had[2] != news(had[1]):
                st = (saved() if saved else self.db.setting(key)) or {}
                parts = {k: x for k, x in ({"": st} if drops else st).items() if isinstance(x, dict) and isinstance(x.get("rows"), list)}
                on = {r["domain"] for x in parts.values() for r in x["rows"]}
                show = self.with_rivals if drops else self.mark
                had = self._rows[key] = (now, on, news(on), {k: Raw(show(known.onto(x["rows"], seen, x.get("finished")))) for k, x in parts.items()})
            return had[3]

    def with_rows(self, st: dict, making: dict, key: str, saved=None) -> dict:
        """The state of a list in parts, with the names in each. The order matters: once `st` says that a run is over, that
        run's names are saved. While it is going on they are in `making`, and leave it only after they were saved."""
        now = {k: x["rows"] for k, x in list(making.items()) if "rows" in x}
        kept, out, seen = self.rows_of(key, saved), {}, self.seen(key) if now else {}
        for k, x in st.items():
            rows = self.mark(known.onto(now[k], seen, now_iso())) if k in now else kept.get(k)
            out[k] = {**{f: v for f, v in x.items() if f != "rows"}, **({"rows": rows} if rows is not None else {})}
        return out

    async def warm(self) -> None:
        """What someone will ask for soon. First the longest answer of the first screen, while the window still opens. Then the
        sales figures, before anyone asks for a price: it takes seconds. Again after each new set."""
        if not self.races.racers and not self.scheduler.racers:
            try:
                await asyncio.to_thread(self.rows_of, "droplists_state")
            except Exception:  # noqa: BLE001 - it is made when it is asked for
                log.exception("could not get the first screen ready")
            await asyncio.sleep(2)
        while True:
            try:
                if not self.scores.warm():
                    await asyncio.to_thread(self.scores.get_warm)  # also during a race: a name may turn up free any moment
                    self._own_warm = False
                if not self._own_warm and not self.races.racers and not self.scheduler.racers:
                    self._own_warm = True
                    await asyncio.to_thread(self._warm_names)
                    await asyncio.to_thread(self.geo.lists_summary)
                    await asyncio.to_thread(self.taste.version)
                    await asyncio.to_thread(self.finder.names)  # the Shortlist looks its names up in them
            except Exception:  # noqa: BLE001 - the first price is then as slow as it was
                log.exception("could not read the sales figures ahead of time")
            await asyncio.sleep(30)

    def _warm_names(self) -> None:
        """Your own names, so that the Portfolio opens at once."""
        for d in politely(["example.com"] + [r["domain"] for r in self.db.q("SELECT domain FROM portfolio WHERE status='owned' ORDER BY id DESC LIMIT 2000")], 4):
            self.advisor.price(d)

    async def price_lists(self) -> None:
        """Work out what every name of a whole list would sell for, one list after the other, while no race is near."""
        while True:
            await asyncio.sleep(15)
            for key in list(self.whole.files):
                try:
                    about = await asyncio.to_thread(self.whole.about, key)
                    if about and not about["priced"] and not self.calm.busy():
                        await asyncio.to_thread(lambda: self.whole.price_all(key, self.advisor.for_all(), self.calm.busy))
                except Exception:  # noqa: BLE001 - tried again with the next list
                    log.exception("the prices of a whole list couldn't be worked out")
                    await asyncio.sleep(600)

    # ---------------------------------------------------------------- every daily list at once
    def daily(self) -> dict:
        """The lists that can refresh by themselves, and whether they do."""
        lists = [("drops", "Daily drops", self.drops), ("closeouts", "Expired closeouts", self.closeouts), ("feed", "GoDaddy auctions", self.feed),
                 ("geo", "City + service", self.geo), ("words", "Dictionary words", self.words),
                 ("short", "Short names", self.short), ("brands", "Brand names", self.brands)]
        rows = [{"key": k, "label": n, "on": bool(s.config()["enabled"]), "hour": s.config()["hour_utc"]} for k, n, s in lists]
        return {"lists": rows, "all": all(r["on"] for r in rows)}

    def set_daily(self, on: bool) -> dict:
        for s in (self.drops, self.closeouts, self.feed, self.geo, self.words, self.short, self.brands):
            if bool(s.config()["enabled"]) != on:
                s.save_config({"enabled": on})
        return self.daily()

    def start(self):
        # Scoring runs in threads. With Python's usual 5 ms turns, a request or a race waits that long for each of its
        # many small database reads; shorter turns cut the longest waits to a fifth and cost the scoring nothing.
        sys.setswitchinterval(0.0005)
        punctual.start()
        if self.db.path != ":memory:":
            word_tables.use(Path(self.db.path).resolve().parent)
        if cut := cut_off(self.db):  # before anything marks those runs as over
            keep(recover_names(self.db, self.pool, self.notifier, cut))
        self.races.recover()
        self.spending.backfill()
        self.db.x("DELETE FROM decisions WHERE at < ?", ((utcnow() - timedelta(days=180)).isoformat(),))
        warm = asyncio.create_task(self.warm())
        self.tasks = [asyncio.create_task(t.loop()) for t in (self.scheduler, self.watcher, self.prices, self.feed,
                                                         self.drops, self.closeouts, self.closeouts.alerts, self.geo, self.words, self.short, self.brands,
                                                         self.practice, self.confirm, self.finder,
                                                         self.namebio, self.clock, self.portfolio, self.results,
                                                         self.updates, self.backups, self.backorders,
                                                         self.trademarks, self.server, self.times, self.times.live, self.bot, self.speed, self.plan, self.learning, self.rehearsal,
                                                         self.pace, self.precheck, self.catchers, self.blocklist, self.weekly, self.notifier, self.calm, self.tidy,
                                                         self.reports, self.namehot, self.buyers)] + [
            warm, asyncio.create_task(self.offers.loop(self.notifier)), asyncio.create_task(self.reports.reminders()), asyncio.create_task(self.price_lists())]

    async def stop_buying(self, stopped: bool = True) -> str | None:
        """The big switch, here and on a linked server. Returns what the server said if it didn't work."""
        self.db.set_setting("spending", {**self.db.setting("spending"), "stopped": stopped})
        self.spending.fresh()
        return await self.server.stop_buying(stopped)

    async def stop(self):
        for t in self.tasks:
            t.cancel()
        self.races.close()
        for r in self.scheduler.racers.values():
            r.stop()
        await self.livetwins.aclose()
        await self.trademarks.aclose()
        await self.bot.aclose()
        await self.server.aclose()
        await self.prices.aclose()
        await self.rdap.aclose()
        await self.pool.aclose()


def lines(text: str | list) -> list[str]:
    """The names in a request: a list as sent, or the names found in pasted text, whatever surrounds them."""
    if isinstance(text, list):
        return [str(t).strip() for t in text if str(t).strip()]
    return find_names(str(text))


def parse_window(date: str, start: str, end: str) -> tuple[datetime, datetime]:
    try:
        day = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        def at(t):
            parts = [int(x) for x in t.split(":")]
            return day.replace(hour=parts[0], minute=parts[1], second=parts[2] if len(parts) > 2 else 0)
        s, e = at(start), at(end)
    except (ValueError, IndexError) as ex:
        raise HTTPException(400, f"bad date/time: {ex}") from ex
    if e <= s:
        e += timedelta(days=1)  # window crosses midnight UTC
    return s, e



def _fast_json(payload) -> Response:
    """Big row lists (tens of thousands of fields) skip FastAPI's per-field encoder:
    the data is already plain JSON from the database, and this is ~10x quicker."""
    body = to_json(payload).encode()
    # the mark: aside.Unchanged answers in one word when the window has the same already. The browser needn't keep a copy of its own
    return Response(body, media_type="application/json", headers={"ETag": f'"{hashlib.blake2b(body, digest_size=12).hexdigest()}"', "Cache-Control": "no-store"})


def create_app(db_path: str = "dropcatch.db", start_services: bool = True) -> FastAPI:
    backup.apply_pending(db_path)
    db = DB(db_path)
    if db_path != ":memory:":
        from ..scoring.sales import auto_import, sales_dirs
        auto_import(db, sales_dirs(db_path))
    svc = Services(db)

    @asynccontextmanager
    async def lifespan(app):
        if start_services:
            svc.start()
        yield
        await svc.stop()

    app = FastAPI(title="DropCatch", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.svc = svc

    @app.middleware("http")
    async def require_login(request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/link/"):  # another DropCatch with this one's link key; never the browser's login
            if not link.key_ok(db, request.headers.get("authorization")):
                return JSONResponse({"detail": "wrong link key"}, status_code=401)
            return await call_next(request)
        if path == "/api/claude/ask":  # the Claude app, with the key from its file; never the browser's login
            if not svc.claude.key_ok(request.headers.get("authorization")):
                return JSONResponse({"detail": "wrong key"}, status_code=401)
            return await call_next(request)
        if path.startswith("/api/") and not path.startswith("/api/auth/"):
            if not auth.session_user(db, request.cookies.get(COOKIE)):
                return JSONResponse({"detail": "login required"}, status_code=401)
            if request.method not in ("GET", "HEAD") and request.headers.get("x-requested-with") != "dropcatch":
                return JSONResponse({"detail": "missing CSRF header"}, status_code=403)
        return await call_next(request)

    app.add_middleware(Unchanged)
    app.add_middleware(Answering)  # around the login check too

    # ------------------------------------------------------------------ auth
    @app.get("/api/auth/state")
    def auth_state(request: Request):
        user = auth.session_user(db, request.cookies.get(COOKIE))
        return {"setup_needed": not auth.has_admin(db), "user": user, "version": __version__}

    @app.post("/api/auth/setup")
    def auth_setup(response: Response, body: dict = Body(...)):
        if auth.has_admin(db):
            raise HTTPException(403, "admin already exists; reset it with `dropcatch reset-admin`")
        try:
            auth.set_admin(db, body.get("username", "admin"), body.get("password", ""))
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return auth_login(response, body)

    @app.post("/api/auth/login")
    def auth_login(response: Response, body: dict = Body(...)):
        token = auth.login(db, body.get("username", ""), body.get("password", ""))
        if not token:
            raise HTTPException(401, "wrong username or password")
        response.set_cookie(COOKIE, token, httponly=True, samesite="strict", max_age=auth.SESSION_DAYS * 86400)
        return {"ok": True}

    @app.post("/api/auth/logout")
    def auth_logout(request: Request, response: Response):
        auth.logout(db, request.cookies.get(COOKIE))
        response.delete_cookie(COOKIE)
        return {"ok": True}

    # ------------------------------------------------------------------ summary
    @app.get("/api/summary")
    def summary():
        c = lambda sql, a=(): db.one(sql, a)["n"]  # noqa: E731
        by = lambda table, *all_: {**dict.fromkeys(all_, 0), **{r["status"]: r["n"] for r in  # noqa: E731
                                                                db.q(f"SELECT status, COUNT(*) n FROM {table} GROUP BY status") if r["status"] in all_}}
        return {
            "utc": utcnow().isoformat(),
            "active_runs": len(svc.races.racers) + len(svc.scheduler.racers),
            "races_running": len(svc.races.racers),
            "schedules": by("schedules", "queued", "armed", "running", "caught", "missed", "paused", "practiced"),
            "watches": by("watches", "queued", "taken", "expired", "redemption", "pending_delete", "available",
                          "registering", "secured", "lost", "needs_attention", "error", "practiced"),
            "practice": bool(db.setting("practice")["on"]),
            "prices": by("price_watches", "queued", "alert", "rising", "falling", "stable", "unlisted", "error"),
            "alerts_24h": c("SELECT COUNT(*) n FROM alerts WHERE at >= ?",
                            ((utcnow() - timedelta(days=1)).isoformat(),)),
            "accounts": len(db.accounts(enabled_only=True)),
            "clock": svc.clock.status(), "keys_encrypted": vault.available(),
            "telegram": svc.bot.state(),
            "spending": {**svc.spending.config(), **{k: v for k, v in svc.spending.totals().items() if k != "orders"}},
            "offers": c("SELECT COUNT(*) n FROM offers WHERE status IN ('open', 'accepted', 'paid')"),
            "renewals": c("SELECT COUNT(*) n FROM portfolio WHERE status='owned' AND expires <= ?",
                          ((utcnow() + timedelta(days=30)).isoformat(),)),
            "backorders": c("SELECT COUNT(*) n FROM backorders WHERE status='caught'"),
            "reports": svc.reports.wanted(),
            "backup": {k: v for k, v in db.setting("backup_state").items() if k in ("ok", "at", "last_ok", "message")},
            "server": {"linked": svc.server.linked(), "error": svc.server.error},
            "update": {k: v for k, v in svc.updates.state().items() if k not in ("notes", "asset")},
            "switches": {k: db.setting(k) for k in ("schedule_enabled", "watch_enabled", "price_enabled")},
        }

    # ------------------------------------------------------------------ registrars & accounts
    @app.get("/api/registrars")
    def registrars():
        return [cls.describe() for cls in REGISTRARS.values()]

    @app.get("/api/accounts")
    def accounts():
        out, lost = [], db.lost_keys()
        real = {r["registrar"]: r for r in db.q("SELECT registrar, domain, MAX(at) at FROM purchases GROUP BY registrar")}
        for a in db.accounts():
            cls = REGISTRARS.get(a["registrar"])
            out.append({"registrar": a["registrar"], "label": cls.label if cls else a["registrar"],
                        "protocol": cls.protocol if cls else "", "rate_note": cls.rate_note if cls else "",
                        "enabled": bool(a["enabled"]), "position": a["position"], "config": mask(a["config"]),
                        "proven": real.get(a["registrar"]), "lost": a["registrar"] in lost,
                        "lists_names": bool(cls and cls.describe()["lists_names"])})
        return out

    @app.put("/api/accounts/{key}")
    async def save_account(key: str, body: dict = Body(...)):
        cls = REGISTRARS.get(key)
        if not cls:
            raise HTTPException(404, "unknown registrar")
        old = (db.account(key) or {}).get("config", {})
        cfg = unmask(body.get("config", {}), old)
        for f in cls.all_fields():
            if f.kind == "bool":
                # Accounts saved before an option existed get its default, not "off".
                cfg[f.name] = bool(cfg[f.name]) if f.name in cfg else bool(f.default)
            elif f.kind == "number" and cfg.get(f.name) not in (None, ""):
                cfg[f.name] = float(cfg[f.name])
        try:
            cls(contact=db.setting("contact"), **dict(cfg))  # validates required fields
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        db.save_account(key, cfg, body.get("enabled", True))
        if body.get("enabled", True):
            svc.pool.refresh(key)
        else:
            svc.pool.invalidate(key)  # switched off: a race must not go on buying there
        return {"ok": True}

    @app.delete("/api/accounts/{key}")
    async def delete_account(key: str):
        db.x("DELETE FROM accounts WHERE registrar=?", (key,))
        svc.pool.invalidate(key)
        return {"ok": True}

    @app.post("/api/accounts/order")
    def order_accounts(body: dict = Body(...)):
        db.reorder_accounts(body.get("keys", []))
        return {"ok": True}

    @app.post("/api/accounts/{key}/test")
    async def test_account(key: str, body: dict = Body(...)):
        try:
            reg = svc.pool.get(key)
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e)) from e
        chk = await reg.check((body.get("domain") or "example.com").strip().lower())
        return {"available": chk.available, "price": chk.price, "currency": chk.currency,
                "premium": chk.premium, "message": chk.message}

    @app.post("/api/accounts/{key}/ready")
    async def account_ready(key: str):
        """The go-live check: credentials, contact, balance and permissions. Read-only, never buys."""
        try:
            notes = await svc.pool.get(key).ready()
        except (KeyError, ValueError) as e:
            notes = [Note("fail", str(e.args[0] if e.args else e))]
        level = next((x for x in ("fail", "warn") if any(n.level == x for n in notes)), "ok")
        silent = [n for n in notes if n.level == "fail"]
        return {"level": level, "unsure": bool(silent) and all(n.unsure for n in silent),
                "notes": [{"level": n.level, "text": n.text, "link": n.link} for n in notes]}

    @app.get("/api/proxy")
    def proxy_get():
        p = db.setting("proxy") or {}
        return {"place": proxy.place(p.get("proxy_url")), "ip": p.get("ip") or "", "login": "@" in (p.get("proxy_url") or ""),
                "used_by": [a["registrar"] for a in db.accounts() if a["config"].get(proxy.FLAG)]}

    def _proxy_url(body: dict) -> str:
        try:
            return proxy.clean(body.get("url")) or proxy.saved(db)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/proxy/test")
    async def proxy_test(body: dict = Body(...)):
        if not (url := _proxy_url(body)):
            raise HTTPException(400, "enter the proxy first")
        return await proxy.test(db, url)

    @app.put("/api/proxy")
    async def proxy_put(body: dict = Body(...)):
        if not (url := _proxy_url(body)):
            raise HTTPException(400, "enter the proxy first")
        ip = str(body.get("ip") or "")[:45]
        db.set_setting("proxy", {"proxy_url": url, "ip": ip})
        return proxy_get()

    @app.delete("/api/proxy")
    async def proxy_delete():
        """Accounts that used it go back to the normal connection."""
        for a in db.accounts():
            if a["config"].get(proxy.FLAG):
                db.save_account(a["registrar"], {**a["config"], proxy.FLAG: False}, bool(a["enabled"]))
                svc.pool.refresh(a["registrar"])
        db.set_setting("proxy", {})
        return proxy_get()

    @app.post("/api/accounts/{key}/trial")
    async def account_trial(key: str, body: dict = Body(...)):
        """One real purchase through one account, at a price you have just seen: the only full proof that it works."""
        domain, price = normalize(str(body.get("domain") or "")), body.get("price")
        if not domain:
            raise HTTPException(400, "not a domain name")
        try:
            reg = svc.pool.get(key)
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e)) from e
        if key == "dryrun":
            raise HTTPException(400, "the simulator can't prove anything")
        chk = await reg.check(domain)
        if not chk.available:
            raise HTTPException(400, f"{domain} isn't available at {reg.label}{f': {chk.message}' if chk.message else ''}")
        if chk.premium:
            raise HTTPException(400, f"{domain} is a premium name. Pick an ordinary one")
        if chk.price is not None and (price is None or chk.price > float(price) + 0.005):
            raise HTTPException(409, f"the price is {chk.price:g} {chk.currency}. Check the name again")
        return {**await svc.drops.register(domain, key, price=chk.price, free=True), "domain": domain}

    # ------------------------------------------------------------------ manual race
    @app.post("/api/races")
    async def start_race(body: dict = Body(...)):
        try:
            rid = svc.races.start(lines(body.get("domains", "")), body.get("registrars", []),
                                  int(body.get("interval_ms", 500)), int(body.get("max_seconds", 600)),
                                  coupon=body.get("coupon"))
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e)) from e
        return {"id": rid}

    @app.get("/api/races")
    def list_races():
        rows = db.q("SELECT * FROM races ORDER BY id DESC LIMIT 25")
        stats = db.runs_stats("race", [r["id"] for r in rows])
        for r in rows:
            r["domains"], r["registrars"] = json.loads(r["domains"]), json.loads(r["registrars"])
            r["stats"] = stats[r["id"]]
        return _fast_json(rows)

    @app.get("/api/races/{rid}")
    def get_race(rid: int, status: str | None = None, limit: int = 300, order: str = "newest"):
        r = db.one("SELECT * FROM races WHERE id=?", (rid,))
        if not r:
            raise HTTPException(404)
        r["domains"], r["registrars"] = json.loads(r["domains"]), json.loads(r["registrars"])
        r["stats"] = db.attempt_stats("race", rid)
        r["results"] = db.attempts("race", rid, limit, status, oldest_first=order == "oldest")
        return _fast_json(r)

    @app.post("/api/races/{rid}/stop")
    async def stop_race(rid: int):
        return {"stopped": svc.races.stop(rid)}

    @app.get("/api/attempts/{kind}/{ref_id}.csv")
    def attempts_csv(kind: str, ref_id: int):
        rows = db.attempts(kind, ref_id, 1_000_000, oldest_first=True)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["#", "time_utc", "domain", "registrar", "status", "error_code", "response", "message"])
        for r in rows:
            w.writerow([r["n"], r["at"], r["domain"], r["registrar"], r["status"], r["error_code"],
                        r["http_status"], r["message"]])
        return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                                 headers={"Content-Disposition": f'attachment; filename="{kind}-{ref_id}.csv"'})

    @app.get("/api/attempts/{kind}/{ref_id}")
    def attempts_json(kind: str, ref_id: int, limit: int = 200, status: str | None = None, order: str = "newest"):
        return _fast_json({"stats": db.attempt_stats(kind, ref_id),
                           "results": db.attempts(kind, ref_id, limit, status, oldest_first=order == "oldest")})

    # ------------------------------------------------------------------ scheduled windows
    @app.get("/api/schedules")
    def list_schedules(older: bool = False):
        """The windows still to come, then the last ones that are over. older=true: the ones before those."""
        over = "status IN ('caught', 'missed', 'practiced')"
        rows = [] if older else db.q(f"SELECT * FROM schedules WHERE NOT {over} ORDER BY start_at, id")
        rows += db.q(f"SELECT * FROM schedules WHERE {over} ORDER BY start_at DESC, id DESC LIMIT ? OFFSET ?", (-1, OVER) if older else (OVER, 0))
        stats = db.runs_stats("schedule", [r["id"] for r in rows])
        for r in rows:
            r["attempts"] = stats[r["id"]]["sent"]
            racer = svc.scheduler.racers.get(r["id"])
            r["live"] = bool(racer)
            r["expect"] = {k: v.isoformat() if isinstance(v, datetime) else v for k, v in x.items()} \
                if r["status"] not in ("caught", "missed", "practiced") and (x := svc.scheduler.expect(r)) else None
            r["accounts"] = [g.key for g in racer.registrars] if racer else []
            r["sharing"] = max((Lane.of(g).names() for g in racer.registrars if Lane.limited(g)), default=0) if racer else 0
        return _fast_json(rows)

    @app.post("/api/schedules")
    def add_schedule(body: dict = Body(...)):
        s, e = parse_window(body.get("date", ""), body.get("start", ""), body.get("end", ""))
        try:
            sid = svc.scheduler.add(body["domain"], s, e, int(body.get("interval_ms", 500)), body["registrar"],
                                    coupon=body.get("coupon"))
        except (KeyError, ValueError) as ex:
            raise HTTPException(400, str(ex)) from ex
        return {"id": sid}

    @app.delete("/api/schedules/{sid}")
    async def del_schedule(sid: int):
        svc.scheduler.delete(sid)
        return {"ok": True}

    @app.post("/api/schedules/{sid}/pause")
    async def pause_schedule(sid: int, body: dict = Body(...)):
        svc.scheduler.pause(sid, bool(body.get("paused", True)))
        return {"ok": True}

    # ------------------------------------------------------------------ registry watches
    @app.get("/api/watches")
    def list_watches():
        rows = db.q("SELECT * FROM watches ORDER BY CASE status WHEN 'available' THEN 0 WHEN 'registering' THEN 1 "
                    "WHEN 'pending_delete' THEN 2 ELSE 3 END, estimated_drop IS NULL, estimated_drop, domain")
        if got := [r for r in rows if r["status"] == "secured"]:  # where it is now: "Best for the name" doesn't say
            by = dict(db.q("SELECT domain, registrar FROM purchases ORDER BY id", plain=True))
            for r in got:
                r["caught_by"] = by.get(r["domain"], "dryrun")
        return rows

    @app.post("/api/watches")
    def add_watches(body: dict = Body(...)):
        mp = body.get("max_price")
        names, bad = clean(lines(body.get("domains", "")))
        if not names:
            raise HTTPException(400, f"not a domain name: {', '.join(bad[:5])}" if bad else "no domain names found in the text")
        try:
            n = svc.watcher.add(names, int(body.get("every_min", 15)), body["registrar"],
                                body.get("mode", "auto"), bool(body.get("auto_window", True)),
                                float(mp) if mp not in (None, "") else None, coupon=body.get("coupon"),
                                min_score=float(ms) if (ms := body.get("min_score")) not in (None, "") else None, keep=body.get("keep") is True)
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e)) from e
        return {"added": n, "skipped": bad}

    # ------------------------------------------------------------------ domain scoring
    def _domains_from(body: dict) -> list[str]:
        if body.get("b64"):
            try:
                raw = base64.b64decode(body["b64"])
            except ValueError as e:
                raise HTTPException(400, "file could not be read") from e
            try:
                return extract_domains(raw, body.get("filename", ""))
            except Exception as e:  # noqa: BLE001 - a bad zip
                raise HTTPException(400, f"file could not be read: {e}") from e
        return extract_domains(body.get("text") or "\n".join(lines(body.get("domains", ""))))

    @app.post("/api/names/find")
    def names_find(body: dict = Body(...)):
        """What a paste box shows while you type: the names in the text. kind=list reads it as the City + service and
        Dictionary tabs do."""
        text = str(body.get("text") or "")
        names = GEO.parse_pasted(text) if body.get("kind") == "list" else find_names(text)
        return {"total": len(names), "names": names[:2000]}

    @app.post("/api/score")
    def score_list(body: dict = Body(...)):
        get_ready(len(body.get("b64") or body.get("text") or body.get("domains") or ""))
        doms = _domains_from(body)
        if len(doms) > MAX_SCORE_LIST:
            raise HTTPException(400, f"{len(doms):,} names is too many at once; split the list (max {MAX_SCORE_LIST:,})")
        keep = max(1, min(int(body.get("limit", 2000)), 20_000))
        whole = svc.whole.making("scored") if len(doms) > keep else None  # the others can be looked at too
        res = svc.scores.score_bulk(doms, keep=keep, whole=whole)
        return {**res, "whole": "scored" if whole else None, "version": svc.whole.version("scored"), "settings": svc.scores.settings()}

    @app.post("/api/score/deep")
    async def score_deep(body: dict = Body(...)):
        doms = lines(body.get("domains", ""))[:50]
        out = []
        for d in doms:
            out.append((await svc.scores.deep(d, bool(body.get("cross_tlds", True)))).as_dict())
        states = svc.states([r["domain"] for r in out])
        return [{**r, "state": states[r["domain"]]} for r in out]

    @app.get("/api/score/history")
    def score_history(min_score: int = 0, q: str = "", limit: int = 1000):
        return svc.scores.history(min(limit, 5000), min_score, q)

    @app.delete("/api/score/history")
    def score_clear():
        svc.scores.clear()
        return {"ok": True}

    @app.get("/api/score/domain/{domain}")
    def score_detail(domain: str):
        r = svc.scores.detail(domain) or (svc.scores.score(domain) and svc.scores.detail(domain))
        if not r:
            raise HTTPException(404, "not scored")
        return {**r, "state": svc.states([r["domain"]])[r["domain"]]}

    @app.post("/api/estimates")
    def estimates(body: dict = Body(...)):
        """What names with these words sold for, for the lists: no lookups, only the sales figures in the database."""
        names = [d.strip().lower() for d in body.get("domains") or [] if isinstance(d, str) and valid(d)][:1000]
        return svc.advisor.short(names)

    @app.get("/api/estimates/{domain}")
    def estimate(domain: str):
        d = domain.strip().lower()
        if not valid(d):
            raise HTTPException(400, "not a domain name")
        offer = (svc.advisor.offers.by_name().get(d) or {}).get("offer") if svc.advisor.offers else None
        own = db.one("SELECT id, asking FROM portfolio WHERE domain=? AND status='owned'", (d,))
        return {"domain": d, "suggest": svc.advisor.with_offer(svc.advisor.price(d), offer), "sales": bool(svc.scores.sales()),
                "own": own and dict(own), "worth": svc.advisor.worths([d]).get(d), "buyers": svc.buyers.known(d), "buyers_auto": svc.buyers.on(),
                "past": svc.pastuse.known(d), "blocklist": svc.blocklist.known(d), "sales_near": svc.comps.near(d), "comps": svc.comps.totals(),
                "taste": svc.taste.of(d)}

    @app.post("/api/estimates/{domain}/buyers")
    async def buyers_look(domain: str):
        """Opens the websites on the same name in other extensions: when you open a name nobody looked up yet, or press the button."""
        d = domain.strip().lower()
        if not valid(d):
            raise HTTPException(400, "not a domain name")
        return await svc.buyers.look(d)

    @app.post("/api/estimates/{domain}/past")
    async def past_look(domain: str):
        """Asks the Wayback Machine what the name was used for. Only when you press the button."""
        try:
            return await svc.pastuse.look(good(domain))
        except ValueError as e:
            raise HTTPException(502, str(e)) from e

    @app.post("/api/estimates/{domain}/blocklist")
    async def blocklist_look(domain: str):
        return await svc.blocklist.look(good(domain))

    @app.post("/api/comps")
    async def comps_add(body: dict = Body(...)):
        try:
            added = await asyncio.to_thread(svc.comps.add, base64.b64decode(body["b64"]))
            await asyncio.to_thread(svc.reports.pair)
            return {"added": added, "total": svc.comps.total()}
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e)) from e

    @app.delete("/api/comps")
    def comps_clear():
        svc.comps.clear()
        svc.reports.pair()
        return {"ok": True}

    # ------------------------------------------------------------------ sales reports
    def all_reports() -> dict:
        return {**svc.reports.state(), "namehot": svc.namehot.state()}

    @app.get("/api/reports")
    def reports_state():
        return all_reports()

    @app.post("/api/reports/read")
    def reports_read(body: dict = Body(...)):
        """What would be kept of a pasted report. Saves nothing."""
        return svc.reports.preview(str(body.get("text") or ""), bool(body.get("own")))

    @app.post("/api/reports")
    def reports_add(body: dict = Body(...)):
        try:
            return svc.reports.add(str(body.get("text") or ""), body.get("day") or None, str(body.get("source") or ""), bool(body.get("own")))
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.put("/api/reports/source")
    async def reports_source(body: dict = Body(...)):
        svc.reports.allow(str(body.get("source") or ""), bool(body.get("learns")))
        return all_reports()

    @app.put("/api/reports/reminder")
    def reports_reminder(body: dict = Body(...)):
        try:
            svc.reports.remind_at(bool(body.get("on")), str(body.get("time") or ""))
        except ValueError as e:
            raise HTTPException(400, "the time must look like 19:00") from e
        return all_reports()

    @app.post("/api/reports/skip")
    def reports_skip(body: dict = Body(...)):
        """A day without a report. {"day", "skip": false to ask for it again}"""
        try:
            svc.reports.skip(str(body.get("day") or ""), body.get("skip", True) is not False)
        except ValueError as e:
            raise HTTPException(400, "which day?") from e
        return all_reports()

    @app.post("/api/reports/forget")
    def reports_forget():
        svc.reports.forget()
        return all_reports()

    @app.post("/api/reports/namehot")
    async def namehot_now():
        """Read NameHot's new sales now. The page asks again until it is done."""
        svc.namehot.now()
        return all_reports()

    @app.put("/api/reports/namehot")
    async def namehot_switch(body: dict = Body(...)):
        """{"on"}: read NameHot's sales every day, or no longer. What is here stays."""
        svc.namehot.enable(bool(body.get("on")))
        return all_reports()

    @app.delete("/api/reports/namehot")
    def namehot_clear():
        """Remove every sale read at NameHot, and read no more."""
        svc.namehot.clear()
        return all_reports()

    @app.get("/api/reports/{rid}")
    def report_sales(rid: int):
        if not (r := svc.reports.sales(rid)):
            raise HTTPException(404, "no such report")
        return r

    @app.delete("/api/reports/{rid}")
    async def report_remove(rid: int):
        try:
            if not svc.reports.remove(rid):
                raise HTTPException(404, "no such report")
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"ok": True}

    # ------------------------------------------------------------------ shortlist, compare, search
    def good(domain: str) -> str:
        if not (d := normalize(domain)):
            raise HTTPException(400, "not a domain name")
        return d

    @app.get("/api/shortlist")
    def shortlist_get():
        return _fast_json({"rows": svc.mark(svc.shortlist.rows()), "taste": svc.taste.report()})

    @app.get("/api/shortlist/names")
    def shortlist_names():
        return svc.shortlist.names()

    @app.post("/api/shortlist")
    def shortlist_add(body: dict = Body(...)):
        names, _ = clean(lines(body.get("domains", "")))
        if not names:
            raise HTTPException(400, "no domain names found in the text")
        return {"added": svc.shortlist.add(names, body.get("note"))}

    @app.patch("/api/shortlist/{domain}")
    def shortlist_note(domain: str, body: dict = Body(...)):
        svc.shortlist.note(good(domain), body.get("note"))
        return {"ok": True}

    @app.post("/api/shortlist/check")
    async def shortlist_check(body: dict = Body(default={})):
        """Ask the registry about these names, or about all whose state may have changed since they were last asked about."""
        states = await svc.shortlist.look(svc.rdap, [n for d in body.get("domains") or [] if (n := normalize(str(d)))] or None)
        return {"answered": len(states), "states": states}

    @app.post("/api/shortlist/remove")
    def shortlist_remove(body: dict = Body(...)):
        svc.shortlist.remove(body.get("domains") or [])
        return {"ok": True}

    @app.post("/api/compare")
    def compare(body: dict = Body(...)):
        names, _ = clean(lines(body.get("domains", "")))
        if not 2 <= len(names) <= 5:
            raise HTTPException(400, "choose 2 to 5 names to compare")
        use, rivals, offers, worth, states, out = Use(db), Rivals.of(db), svc.offers.by_name(), svc.advisor.worths(names), svc.states(names), []
        for d in names:
            s = svc.scores.score(d, save=False)
            t = use.taken(d)
            past, tm = svc.pastuse.known(d), svc.trademarks.known(d)
            near = svc.comps.near(d, 1)
            out.append({"domain": d, "state": states[d], "score": s.score, "grade": s.grade, "type": s.type, "words": s.words, "verdict": s.verdict,
                        "pillars": s.pillars, "letters": len(d.partition(".")[0]), "suggest": svc.advisor.with_offer(svc.advisor.price(d), (offers.get(d) or {}).get("offer")),
                        "worth": worth.get(d), "tlds": t, "bonus": use.bonus(d), "rivals": rivals.chance(d, s.score, len(t) if t is not None else None),
                        "taste": svc.taste.bonus(d, s.type, s.words), "listed": svc.blocklist.listed(d), "past": past and {k: past[k] for k in ("labels", "first", "last", "years")},
                        "trademark": tm and tm["level"], "avoid": svc.watcher.avoid.why_not(d), "near": near[0] if near else None})
        return out

    @app.get("/api/search")
    def search(q: str = ""):
        """Names for the search box: what you own, watch, starred or scored, best match first."""
        text = "".join(ch for ch in q.strip().lower() if ch.isalnum() or ch in ".-")[:80]
        if len(text) < 2:
            return []
        got: dict[str, dict] = {}

        def add(rows: list[dict], where: str) -> None:
            for r in rows:
                x = got.setdefault(r["domain"], {"domain": r["domain"], "score": r["score"], "in": []})
                x["score"] = x["score"] if x["score"] is not None else r["score"]
                if where not in x["in"]:
                    x["in"].append(where)
        for sql, where in (("SELECT domain, score FROM portfolio", "Portfolio"), ("SELECT domain, score FROM watches", "Auto-register"),
                           ("SELECT domain, NULL score FROM shortlist", "Shortlist"), ("SELECT domain, NULL score FROM offers", "Offers"),
                           ("SELECT domain, NULL score FROM schedules", "Scheduled windows"), ("SELECT domain, score FROM backorders", "Backorders")):
            for op in (f"{text}%", f"%{text}%"):
                add(db.q(f"{sql} WHERE domain LIKE ? LIMIT 12", (op,)), where)
        add(svc.scores.best("domain, score", text, 12, start=True), "Scored")
        if len(got) < 12:
            add(svc.scores.best("domain, score", text, 12), "Scored")
        return sorted(got.values(), key=lambda x: (not x["domain"].startswith(text), x["in"] == ["Scored"], len(x["domain"])))[:12]

    @app.get("/api/weekly")
    def weekly_get():
        rep = svc.weekly.report()
        subject, text = svc.weekly.text(rep)
        return {**rep, "subject": subject, "text": text}

    @app.post("/api/weekly/send")
    async def weekly_send():
        subject, text = svc.weekly.text(svc.weekly.report())
        return {"error": await svc.notifier.send("weekly", subject, text, force=True)}

    @app.get("/api/precheck")
    def precheck_get():
        return svc.precheck.state()

    @app.post("/api/precheck")
    async def precheck_run():
        return await svc.precheck.run()

    @app.get("/api/pace")
    def pace_get():
        return svc.pace.report()

    @app.post("/api/pace/reset")
    def pace_reset():
        svc.pace.reset()
        return svc.pace.report()

    @app.get("/api/rehearsal")
    def rehearsal_get():
        return svc.rehearsal.state()

    @app.post("/api/rehearsal")
    async def rehearsal_start():
        try:
            return svc.rehearsal.plan()
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.delete("/api/rehearsal")
    async def rehearsal_stop():
        return svc.rehearsal.cancel()

    @app.post("/api/score/metrics")
    def score_metrics(body: dict = Body(...)):
        text = body.get("text", "")
        if body.get("b64"):
            text = base64.b64decode(body["b64"]).decode("utf-8", "replace")
        n = svc.scores.import_metrics(text)
        return {"imported": n}

    @app.post("/api/score/sales")
    def score_sales(body: dict = Body(...)):
        try:
            text = base64.b64decode(body["b64"]).decode("utf-8", "replace") if body.get("b64") else body.get("text", "")
            return {**svc.scores.import_sales(text), **svc.scores.sales_summary()}
        except (ValueError, KeyError) as e:
            raise HTTPException(400, str(e)) from e

    @app.delete("/api/score/sales")
    def score_sales_clear():
        svc.scores.clear_sales()
        svc.namebio.enable(False)  # or tomorrow's download would bring them back
        return svc.scores.sales_summary()

    @app.post("/api/score/sales/namebio")
    async def score_sales_namebio():
        svc.namebio.enable(True)
        res = await svc.namebio.update()
        if not res["ok"]:
            raise HTTPException(502, res["message"])
        return svc.scores.sales_summary()

    @app.get("/api/score/factors")
    def score_factors():
        return svc.scores.catalog()

    @app.put("/api/score/factors/{fid}")
    def score_factor(fid: str, body: dict = Body(...)):
        try:
            svc.scores.set_factor(fid, body.get("weight"), body.get("enabled"))
        except KeyError as e:
            raise HTTPException(404, "unknown parameter") from e
        return {"ok": True}

    @app.post("/api/score/factors/reset")
    def score_reset():
        svc.scores.reset()
        return {"ok": True}

    @app.get("/api/learning")
    def learning_state():
        return svc.learning.state()

    @app.put("/api/learning")
    def learning_switch(body: dict = Body(...)):
        svc.learning.enable(bool(body.get("enabled")))
        return {"ok": True}

    @app.post("/api/learning/undo")
    def learning_undo():
        if not svc.learning.undo():
            raise HTTPException(409, "there is no change to undo")
        return {"ok": True}

    @app.post("/api/learning/reset")
    def learning_reset():
        svc.learning.forget()
        return {"ok": True}

    @app.get("/api/score/settings")
    def score_settings_get():
        from ..scoring import FACTORS
        return {**svc.scores.settings(), "factors": len(FACTORS), "sales": svc.scores.sales_summary(),
                "namebio": svc.namebio.state()}

    @app.get("/api/score/minimum")
    def score_minimum():
        """How many names reached each score lately: what an auto-buy minimum would have let through."""
        return _fast_json({**svc.minimum.report(), "minimum": svc.scores.settings()["min_score"]})

    @app.get("/api/avoid")
    def avoid_topics():
        return {**db.setting("avoid"), "all": [{"key": k, "label": t[0], "covers": t[1]} for k, t in TOPICS.items()]}

    @app.get("/api/daily")
    def daily_get():
        return svc.daily()

    @app.put("/api/daily")
    def daily_put(body: dict = Body(...)):
        return svc.set_daily(bool(body.get("on")))

    @app.put("/api/score/settings")
    def score_settings(body: dict = Body(...)):
        return svc.scores.save_settings(body.get("gate"), body.get("min_score"), body.get("count_bonus"))

    @app.delete("/api/watches/{wid}")
    def del_watch(wid: int):
        db.x("DELETE FROM watches WHERE id=?", (wid,))
        return {"ok": True}

    @app.post("/api/watches/{wid}/check")
    async def check_watch(wid: int):
        await svc.watcher.check(wid)
        return db.one("SELECT * FROM watches WHERE id=?", (wid,))

    @app.post("/api/watches/{wid}/register")
    async def register_watch(wid: int):
        try:
            return await svc.watcher.press(wid)
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e)) from e

    # ------------------------------------------------------------------ prices
    @app.get("/api/price-sources")
    def price_sources():
        return svc.prices.sources()

    @app.get("/api/prices")
    def list_prices():
        rows = db.q("SELECT * FROM price_watches ORDER BY CASE status WHEN 'alert' THEN 0 ELSE 1 END, domain")
        for r in rows:
            r["trend"] = [h["price"] for h in reversed(db.q(
                "SELECT price FROM price_history WHERE watch_id=? ORDER BY id DESC LIMIT 30", (r["id"],)))]
        return rows

    @app.post("/api/prices")
    def add_prices(body: dict = Body(...)):
        n = svc.prices.add(lines(body.get("domains", "")), body.get("source", "sedo"),
                           int(body.get("every_min", 60)), float(body.get("threshold_pct", 10)),
                           body.get("direction", "both"))
        return {"added": n}

    @app.delete("/api/prices/{pid}")
    def del_price(pid: int):
        db.x("DELETE FROM price_watches WHERE id=?", (pid,))
        db.x("DELETE FROM price_history WHERE watch_id=?", (pid,))
        return {"ok": True}

    @app.post("/api/prices/{pid}/check")
    async def check_price(pid: int):
        await svc.prices.check(pid)
        return db.one("SELECT * FROM price_watches WHERE id=?", (pid,))

    @app.get("/api/prices/{pid}/history")
    def price_history(pid: int):
        return db.q("SELECT at, price FROM price_history WHERE watch_id=? ORDER BY id", (pid,))

    @app.get("/api/alerts")
    def alerts():
        return db.q("SELECT * FROM alerts ORDER BY id DESC LIMIT 50")

    # ------------------------------------------------------------------ availability checker
    @app.get("/api/check")
    async def check(domain: str):
        domain = domain.strip().lower().rstrip(".")
        if "." not in domain:
            raise HTTPException(400, "enter a full domain name, e.g. example.com")
        checked_at = utcnow().isoformat()
        try:
            st = await svc.rdap.lookup_any(domain)
        except Exception as e:  # noqa: BLE001
            db.x("INSERT INTO lookups(domain, at, stage, source) VALUES (?,?,?,?)", (domain, checked_at, "error", ""))
            return {"domain": domain, "stage": "error", "note": str(e), "checked_at": checked_at}
        iso = lambda d: d.isoformat() if d else None  # noqa: E731
        db.x("INSERT INTO lookups(domain, at, stage, expires, estimated_drop, confidence, source) VALUES (?,?,?,?,?,?,?)",
             (domain, checked_at, st.stage.value, iso(st.expires), iso(st.estimated_drop), st.confidence, st.source))
        known.heard(db, st)
        return {
            "domain": domain, "stage": st.stage.value, "statuses": st.statuses, "note": st.note,
            "confidence": st.confidence, "source": st.source, "server": st.server, "checked_at": checked_at,
            "registered": iso(st.registered), "expires": iso(st.expires), "last_changed": iso(st.last_changed),
            "estimated_drop": iso(st.estimated_drop), "registrar": st.registrar,
            "registrar_iana_id": st.registrar_iana_id, "nameservers": st.nameservers, "dnssec": st.dnssec,
            "timeline": st.timeline(), "raw": st.raw,
        }

    @app.get("/api/lookups")
    def lookups(limit: int = 1000, stage: str = ""):
        """stage: only the names that were found at it, each once."""
        rows = db.q("SELECT * FROM lookups WHERE id IN (SELECT MAX(id) FROM lookups WHERE stage=? GROUP BY domain) ORDER BY id DESC LIMIT ?", (stage, limit)) if stage \
            else db.q("SELECT * FROM lookups ORDER BY id DESC LIMIT ?", (limit,))
        c, seen = lambda sql: db.one(sql)["n"], known.news(db)  # noqa: E731
        for r in rows:  # the answer of then, and where the name stands now
            r["state"] = known.state(r["domain"], {"status": known.STAGE_STATUS.get(r["stage"]), "checked": r["at"]}, seen)
        return {"rows": rows, "stats": {
            "lookups": c("SELECT COUNT(*) n FROM lookups"),
            "available": c("SELECT COUNT(DISTINCT domain) n FROM lookups WHERE stage='available'"),
            "dropping": c("SELECT COUNT(DISTINCT domain) n FROM lookups WHERE stage='pending_delete'")}}

    @app.delete("/api/lookups")
    async def clear_lookups():
        db.x("DELETE FROM lookups")
        return {"ok": True}

    # ------------------------------------------------------------------ money, portfolio, results, clock, updates
    def spending_ok(v: dict) -> dict:
        try:
            nums = {k: max(0.0, float(v[k] or 0)) for k in ("names_day", "max_day", "max_month", "usual_price", "backorder_price", "max_renewal")}
            if not all(n < 1e9 for n in nums.values()):
                raise ValueError
        except (KeyError, TypeError, ValueError) as e:
            raise HTTPException(400, "limits must be numbers") from e
        return {"stopped": bool(v.get("stopped")), "limits": bool(v.get("limits")),
                "backorders": bool(v.get("backorders")), "need_price": bool(v.get("need_price")), **nums}

    @app.post("/api/spending/stop")
    async def spending_stop(body: dict = Body(...)):
        return {"ok": True, "server": await svc.stop_buying(bool(body.get("stopped", True)))}

    @app.get("/api/portfolio")
    def portfolio_get():
        rows = svc.advisor.add(svc.portfolio.rows())
        seen = {r["domain"]: r for r in db.q("SELECT domain, confirmed, confirmed_at FROM purchases WHERE confirmed IS NOT NULL ORDER BY id")}
        for r in rows:
            if r["status"] == "owned" and (p := seen.get(r["domain"])):
                r["confirmed"], r["confirmed_at"] = p["confirmed"], p["confirmed_at"]
        return _fast_json({"rows": rows, "summary": svc.portfolio.summary(rows), "learned": svc.advisor.learned()})

    @app.post("/api/portfolio")
    def portfolio_add(body: dict = Body(...)):
        names, bad = clean(lines(body.get("domains", "")))
        if not names:
            raise HTTPException(400, "no domain names found in the text")
        cost = body.get("cost")
        try:
            cost = float(cost) if cost not in (None, "") else None
        except (TypeError, ValueError) as e:
            raise HTTPException(400, "the price must be a number") from e
        return {"added": svc.portfolio.add(names, str(body.get("registrar") or ""), cost), "skipped": bad}

    # ---- prices for many names at once, and names read from your accounts
    @app.post("/api/portfolio/prices/preview")
    def prices_preview(body: dict = Body(...)):
        num = lambda k, d: d if body.get(k) in (None, "") else float(body[k])  # noqa: E731
        try:
            return _fast_json(selling.price_plan(svc.advisor.add(svc.portfolio.rows()), str(body.get("rule") or "suggested"), num("factor", 1.0),
                                                 num("floor_pct", 60.0), bool(body.get("only_empty", True))))
        except (TypeError, ValueError) as e:
            raise bad(e) from e

    @app.post("/api/portfolio/prices")
    def prices_apply(body: dict = Body(...)):
        try:
            rows = [(int(r["id"]), round(float(r["asking"]), 2), round(float(r["floor"]), 2) if r.get("floor") not in (None, "") else None)
                    for r in body.get("rows") or []]
        except (KeyError, TypeError, ValueError) as e:
            raise HTTPException(400, "prices must be numbers") from e
        if not rows or any(not 0 < a < 1e9 or (f is not None and not 0 <= f <= a) for _, a, f in rows):
            raise HTTPException(400, "each name needs a price, and a lowest price that isn't above it" if rows else "choose at least one name")
        have = {r["id"] for r in db.q("SELECT id FROM portfolio")}  # one of them may have been removed since the list was made
        rows = [r for r in rows if r[0] in have]
        for pid, ask, floor in rows:
            svc.portfolio.edit(pid, {"asking": ask, "floor": floor})
        return {"saved": len(rows)}

    @app.get("/api/portfolio/import/{key}")
    async def import_look(key: str):
        try:
            return _fast_json(await importer.look(db, svc.pool, key))
        except KeyError as e:
            raise HTTPException(404, "add this registrar's account first") from e
        except ValueError as e:
            raise bad(e) from e

    @app.post("/api/portfolio/import/{key}")
    def import_take(key: str, body: dict = Body(...)):
        rows = [{"domain": d, "expires": r.get("expires"), "registered": r.get("registered")} for r in body.get("rows") or []
                if isinstance(r, dict) and (d := normalize(str(r.get("domain") or "")))]
        if key not in REGISTRARS or not rows:
            raise HTTPException(400, "choose at least one name")
        return importer.take(db, key, rows)

    @app.post("/api/portfolio/atom")
    def atom_file(body: dict = Body(...)):
        """Atom's portfolio file. Without `domains` it only says what the file holds; with them, those names are taken in."""
        text, names = str(body.get("text") or ""), body.get("domains")
        try:
            if names is None:
                return _fast_json(books.look(db, text))
            if not isinstance(names, list) or not names:
                raise ValueError("choose at least one name")
            return books.take(db, svc.scores, text, [str(d) for d in names])
        except ValueError as e:
            raise bad(e) from e

    @app.patch("/api/portfolio/{pid}")
    def portfolio_edit(pid: int, body: dict = Body(...)):
        try:
            svc.portfolio.edit(pid, body)
        except KeyError as e:
            raise HTTPException(404, "no such name") from e
        except (TypeError, ValueError) as e:
            raise HTTPException(400, str(e)) from e
        return {"ok": True}

    @app.post("/api/portfolio/{pid}/check")
    async def portfolio_check(pid: int):
        try:
            return await svc.portfolio.refresh(pid)
        except KeyError as e:
            raise HTTPException(404, "no such name") from e

    @app.delete("/api/portfolio/{pid}")
    def portfolio_del(pid: int):
        db.x("DELETE FROM portfolio WHERE id=?", (pid,))
        return {"ok": True}

    @app.get("/api/portfolio/report")
    def portfolio_report(year: int | None = None):
        return report.build(db, year)

    @app.get("/api/portfolio/report.csv")
    def portfolio_report_csv(what: str = "months", year: int | None = None):
        name = f"dropcatch-{'sales' if what == 'sales' else 'months'}{f'-{year}' if year else ''}.csv"
        return Response(report.to_csv(report.build(db, year), what), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}"'})

    def _owned_account(pid: int):
        row = db.one("SELECT * FROM portfolio WHERE id=? AND status='owned'", (pid,))
        if not row:
            raise HTTPException(404, "no such name")
        try:
            return row, svc.pool.get(row["registrar"] or "")
        except (KeyError, ValueError) as e:
            raise HTTPException(400, "choose the registrar this name is at first (Edit), and add its account") from e

    @app.post("/api/portfolio/{pid}/nameservers")
    async def portfolio_ns(pid: int, body: dict = Body(...)):
        """Points a name at its sale page. Only on your click: visitors and email for the name go there from then on."""
        row, reg = _owned_account(pid)
        to = str(body.get("to") or "")
        hosts = selling.NAMESERVERS.get(to, {}).get("hosts") or [h.strip().lower().rstrip(".") for h in body.get("hosts") or [] if h.strip()]
        if not 2 <= len(hosts) <= 12 or not all(normalize(h) for h in hosts):
            raise HTTPException(400, "enter at least two name servers, such as ns1.example.com")
        if not reg.sets_ns:
            raise HTTPException(400, f"{reg.label} can't be told through its API here: change the name servers on its website")
        ok, why = await reg.set_nameservers(row["domain"], hosts)
        if not ok:
            raise HTTPException(502, f"{reg.label}: {why}")
        db.update("portfolio", pid, sale_page=to if to in selling.NAMESERVERS else ", ".join(hosts))
        return {"ok": True, "hosts": hosts}

    @app.post("/api/portfolio/{pid}/list")
    async def portfolio_list(pid: int):
        """Lists a name on its registrar's own marketplace at your asking price. Only on your click: anyone can buy it then."""
        row, reg = _owned_account(pid)
        if not reg.lists_sale:
            raise HTTPException(400, f"{reg.label} has no marketplace DropCatch can list on")
        if not row["asking"]:
            raise HTTPException(400, "give the name an asking price first")
        ok, why = await reg.list_for_sale(row["domain"], row["asking"], row["floor"])
        if not ok:
            raise HTTPException(502, f"{reg.label}: {why}")
        db.update("portfolio", pid, listed=f"{reg.lists_sale}, ${row['asking']:,.0f}")
        return {"ok": True}

    @app.get("/api/results")
    def results_get(days: int = 90):
        return {**svc.results.report(max(1, min(days, 3650))), "drop_times": {**svc.times.state(), **svc.times.live.state()}, "catchers": svc.catchers.state()}

    @app.get("/api/results/{domain}")
    def results_one(domain: str):
        if not (got := svc.results.explain(domain.lower())):
            raise HTTPException(404, "not a name you lost")
        return got

    # ------------------------------------------------------------------ day plan, offers, speed
    @app.get("/api/plan")
    def plan_get():
        return _fast_json(svc.plan.report())

    @app.put("/api/plan/{domain}")
    async def plan_set(domain: str, body: dict = Body(...)):
        """first: this name goes before others that drop with it. registrar: the account that races for it."""
        try:
            svc.scheduler.arrange(domain.lower(), body.get("first"), body.get("registrar"))
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e.args[0])) from e
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        return {"ok": True}

    @app.get("/api/offers")
    def offers_get():
        return {"rows": svc.offers.rows(), "summary": svc.offers.summary()}

    @app.post("/api/offers")
    def offers_add(body: dict = Body(...)):
        try:
            return {"id": svc.offers.add(body)}
        except (TypeError, ValueError) as e:
            raise bad(e) from e

    @app.patch("/api/offers/{oid}")
    def offers_edit(oid: int, body: dict = Body(...)):
        try:
            svc.offers.edit(oid, body)
        except KeyError as e:
            raise HTTPException(404, "no such offer") from e
        except (TypeError, ValueError) as e:
            raise bad(e) from e
        return {"ok": True}

    @app.get("/api/offers/{oid}/drafts")
    def offers_drafts(oid: int):
        row = db.one("SELECT domain FROM offers WHERE id=?", (oid,))
        if not row:
            raise HTTPException(404, "no such offer")
        return svc.offers.drafts(oid, svc.advisor.price(row["domain"]))

    @app.get("/api/offers/{oid}/counter")
    def offers_counter(oid: int):
        row = next((r for r in svc.offers.rows() if r["id"] == oid), None)
        if not row:
            raise HTTPException(404, "no such offer")
        return {"counter": svc.offers.counters(row, svc.advisor.price(row["domain"])) if row["status"] in ("open", "answered") else None}

    @app.get("/api/offers/{oid}/events")
    def offers_events(oid: int):
        try:
            return svc.offers.events(oid)
        except KeyError as e:
            raise HTTPException(404, "no such offer") from e

    @app.post("/api/offers/{oid}/events")
    def offers_note(oid: int, body: dict = Body(...)):
        try:
            svc.offers.note(oid, body.get("text"))
        except KeyError as e:
            raise HTTPException(404, "no such offer") from e
        except ValueError as e:
            raise bad(e) from e
        return {"ok": True}

    @app.delete("/api/offers/{oid}")
    def offers_del(oid: int):
        db.x("DELETE FROM offers WHERE id=?", (oid,))
        db.x("DELETE FROM offer_events WHERE offer_id=?", (oid,))
        return {"ok": True}

    @app.get("/api/speed")
    def speed_get():
        return {**svc.speed.compare((svc.server.last or {}).get("speed") if svc.server.linked() else None),
                "linked": svc.server.linked()}

    @app.post("/api/speed")
    async def speed_run():
        async def there():
            if svc.server.linked():
                try:
                    await svc.server.call("POST", "speed")
                    await svc.server.refresh()
                except (ConnectionError, PermissionError, ValueError) as e:
                    return str(e)
            return ""
        _, problem = await asyncio.gather(svc.speed.run(), there())
        return {**speed_get(), "problem": problem}

    @app.post("/api/link/speed")
    async def link_speed():
        return await svc.speed.run()

    @app.post("/api/clock")
    async def clock_check():
        await svc.clock.measure()
        return svc.clock.status()

    @app.get("/api/updates")
    def updates_get():
        return svc.updates.state()

    @app.post("/api/updates/check")
    async def updates_check():
        return await svc.updates.check()

    @app.post("/api/updates/install")
    async def updates_install():
        try:
            svc.updates.start()
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        return svc.updates.state()

    @app.post("/api/updates/seen")
    async def updates_seen():
        svc.updates.seen()
        return {"ok": True}

    # ------------------------------------------------------------------ backups
    def bad(e: Exception) -> HTTPException:
        return HTTPException(400, str(e.args[0] if e.args else e))

    @app.get("/api/backup")
    def backup_get():
        return {**svc.backups.state(), "tidied": db.setting("tidy_state") or {}}

    @app.post("/api/backup")
    async def backup_now():
        try:
            st = await svc.backups.make()
        except ValueError as e:
            raise bad(e) from e
        if not st["ok"]:
            raise HTTPException(500, st["message"])
        return st

    @app.post("/api/backup/restore")
    async def backup_restore(body: dict = Body(...)):
        try:
            await asyncio.to_thread(svc.backups.restore, str(body.get("name") or ""))
        except ValueError as e:
            raise bad(e) from e
        return {"ok": True}

    @app.delete("/api/backup/restore")
    def backup_cancel():
        svc.backups.cancel()
        return {"ok": True}

    # ------------------------------------------------------------------ backorders
    @app.get("/api/backorders")
    def backorders_get(min_score: float = 75):
        return _fast_json({"rows": svc.backorders.rows(), "candidates": svc.backorders.candidates(min_score),
                           "api": svc.backorders.api_ready(),
                           "services": [{"key": k, "label": s["label"], "link": s["link"]} for k, s in BACKORDER_SERVICES.items()]})

    @app.post("/api/backorders")
    async def backorders_add(body: dict = Body(...)):
        names, skipped = clean(lines(body.get("domains", "")))
        if not names:
            raise HTTPException(400, "no domain names found in the text")
        try:
            if body.get("place"):
                return {"placed": await svc.backorders.place(names)}
            return {"added": await asyncio.to_thread(svc.backorders.add, names, str(body.get("service") or "")), "skipped": skipped}
        except (KeyError, ValueError) as e:
            raise bad(e) from e

    @app.post("/api/backorders/sync")
    async def backorders_sync():
        try:
            return await svc.backorders.sync()
        except (KeyError, ValueError, OSError) as e:
            raise bad(e) from e

    @app.patch("/api/backorders/{bid}")
    def backorders_edit(bid: int, body: dict = Body(...)):
        try:
            svc.backorders.edit(bid, body.get("status"), body.get("price"), body.get("note"))
        except KeyError as e:
            raise HTTPException(404, "no such backorder") from e
        except (TypeError, ValueError) as e:
            raise bad(e) from e
        return {"ok": True}

    @app.post("/api/backorders/{bid}/check")
    async def backorders_check(bid: int):
        r = db.one("SELECT domain FROM backorders WHERE id=?", (bid,))
        return {"status": await svc.backorders.look(r["domain"]) if r else None}

    @app.post("/api/backorders/{bid}/cancel")
    async def backorders_cancel(bid: int):
        try:
            return await svc.backorders.cancel(bid)
        except KeyError as e:
            raise HTTPException(404, "no such backorder") from e

    @app.delete("/api/backorders/{bid}")
    def backorders_del(bid: int):
        db.x("DELETE FROM backorders WHERE id=?", (bid,))
        return {"ok": True}

    # ------------------------------------------------------------------ selling
    @app.get("/api/selling/places")
    def selling_places():
        return selling.NAMESERVERS

    @app.post("/api/selling/site")
    def selling_site(body: dict = Body(...)):
        try:
            title, about, priced = str(body.get("title") or "")[:120], str(body.get("about") or "")[:400], bool(body.get("priced"))
            data, n = selling.site(db, body.get("email"), title, about, priced)
        except ValueError as e:
            raise bad(e) from e
        db.set_setting("selling", {"email": str(body["email"]).strip(), "title": title, "about": about, "priced": priced})
        return {"b64": base64.b64encode(data).decode(), "names": n}

    @app.post("/api/selling/template")
    def selling_template(body: dict = Body(...)):
        try:
            return selling.fill(db, base64.b64decode(body["b64"]))
        except KeyError as e:
            raise HTTPException(400, "choose the marketplace's template file") from e
        except ValueError as e:
            raise bad(e) from e

    # ------------------------------------------------------------------ trademarks
    @app.get("/api/trademarks/{domain}")
    def trademark_get(domain: str):
        return {"ready": svc.trademarks.ready(), "error": svc.trademarks.error, "result": svc.trademarks.known(domain.lower())}

    @app.post("/api/trademarks/{domain}")
    async def trademark_look(domain: str):
        names, _ = clean([domain])
        if not names or not svc.trademarks.ready():
            raise HTTPException(400, "add your EUIPO client ID and secret under Settings first" if names else "not a domain name")
        try:
            return {"ready": True, "error": "", "result": await svc.trademarks.look(names[0])}
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, svc.trademarks.error or str(e)) from e

    # ------------------------------------------------------------------ this copy running the one on your server
    def server_error(e: Exception) -> HTTPException:
        return HTTPException(502 if isinstance(e, ConnectionError) else 400, str(e))

    @app.get("/api/server")
    def server_get():
        k = db.setting("link_key")
        return {**svc.server.state(), "key_made": k.get("at")}

    @app.put("/api/server")
    async def server_put(body: dict = Body(...)):
        try:
            await svc.server.save(body.get("url"), body.get("link_key"))
        except (OSError, ValueError) as e:
            raise server_error(e) from e
        return svc.server.state()

    @app.delete("/api/server")
    async def server_unlink():
        svc.server.unlink()
        return {"ok": True}

    @app.post("/api/server/watches")
    async def server_send(body: dict = Body(...)):
        names, _ = clean(lines(body.get("domains", "")))
        if not names:
            raise HTTPException(400, "no domain names found in the text")
        try:
            return await svc.server.send(names, {k: body[k] for k in ("mode", "max_price", "min_score", "auto_window")
                                                 if k in body})
        except (OSError, ValueError) as e:
            raise server_error(e) from e

    @app.delete("/api/server/watches/{domain}")
    async def server_drop(domain: str):
        try:
            await svc.server.drop(domain)
        except (OSError, ValueError) as e:
            raise server_error(e) from e
        return {"ok": True}

    @app.post("/api/link-key")
    def link_key_make():
        return {"key": link.new_key(db)}

    @app.delete("/api/link-key")
    def link_key_drop():
        db.set_setting("link_key", {})
        return {"ok": True}

    # ------------------------------------------------------------------ the Claude app on this PC
    @app.get("/api/claude")
    def claude_get():
        return svc.claude.state()

    @app.post("/api/claude/file")
    def claude_file(request: Request):
        """The file that connects the Claude app, with a new key."""
        if request.url.hostname not in ("127.0.0.1", "localhost", "::1"):
            raise HTTPException(400, "do this in the DropCatch on the PC where you use the Claude app: the connection stays on that PC")
        port = request.url.port or 80
        return {"file": CLAUDE_FILE, "b64": base64.b64encode(svc.claude.bundle(port)).decode()}

    @app.delete("/api/claude")
    def claude_off():
        svc.claude.disconnect()
        return {"ok": True}

    @app.post("/api/claude/ask")
    async def claude_ask(request: Request):
        try:
            msg = json.loads(await request.body())
        except ValueError as e:
            raise HTTPException(400, "not JSON") from e
        got = await svc.claude.answer(msg)
        return Response(status_code=202) if got is None else _fast_json(got)

    # what a linked copy may do here
    @app.get("/api/link/state")
    def link_state():
        return _fast_json(link.server_state(svc, __version__))

    @app.post("/api/link/watches")
    def link_watch(body: dict = Body(...)):
        names, _ = clean([str(d) for d in body.get("domains") or []][:5000])
        if body.get("mode") != "notify" and not db.accounts(enabled_only=True):
            raise HTTPException(400, "no registrar account is switched on here, so nothing would be bought")
        Use(db).save([{"domain": d, "all_list": [str(t) for t in v]} for d, v in (body.get("taken") or {}).items()
                      if d in names and isinstance(v, list)])  # so the bonus counts here too
        num = lambda k: float(body[k]) if body.get(k) not in (None, "") else None  # noqa: E731
        try:
            n = svc.watcher.add(names, 15, "auto", "notify" if body.get("mode") == "notify" else "auto",
                                bool(body.get("auto_window", True)), num("max_price"), min_score=num("min_score"))
        except (KeyError, TypeError, ValueError) as e:
            raise bad(e) from e
        return {"added": n, "names": names}

    @app.delete("/api/link/watches/{domain}")
    def link_unwatch(domain: str):
        for r in db.q("SELECT id FROM schedules WHERE domain=? AND status IN ('queued','armed','running','paused')", (domain,)):
            svc.scheduler.delete(r["id"])
        db.x("DELETE FROM watches WHERE domain=?", (domain,))
        return {"ok": True}

    @app.post("/api/link/stop")
    async def link_stop(body: dict = Body(...)):
        db.set_setting("spending", {**db.setting("spending"), "stopped": bool(body.get("stopped", True))})
        svc.spending.fresh()
        return {"ok": True}

    # ------------------------------------------------------------------ settings
    @app.get("/api/settings")
    def get_settings():
        s = {k: v for k, v in db.all_settings().items() if not k.startswith(("feed_", "droplists", "closeouts", "update_", "portfolio_", *PRIVATE))}
        for k in ("smtp", "sedo", "godaddy_auctions", "telegram", "trademarks"):
            s[k] = mask(s[k])
        return s

    @app.put("/api/settings")
    async def put_settings(body: dict = Body(...)):
        for k, v in body.items():
            if k not in db.all_settings() or k.startswith(("feed_", "droplists", "closeouts", "update_", "portfolio_", *PRIVATE)):
                continue
            old = db.setting(k)
            if isinstance(v, dict) and isinstance(old, dict):
                v = unmask(v, old)
            if k == "spending":
                v = spending_ok({**old, **v})
            if k in ("droptimes", "boost", "window"):
                try:
                    v = {"droptimes": lambda: {"focus": bool(v["focus"]), "live": bool(v.get("live", True)), "fast_ms": min(5000, max(20, int(v["fast_ms"])))},
                         "boost": lambda: {"enabled": bool(v["enabled"]), "min_score": min(100.0, max(0.0, float(v["min_score"]))),
                                           "accounts": min(10, max(2, int(v["accounts"]))), "spread": bool(v.get("spread", True)), "switch": bool(v.get("switch", True))},
                         "window": lambda: {n: max(0, int(v[n])) for n in ("lead_minutes", "after_minutes", "interval_ms")}}[k]()
                except (KeyError, TypeError, ValueError) as e:
                    raise HTTPException(400, "the drop window settings must be numbers") from e
            if k == "backup":
                try:
                    v = {"enabled": bool(v.get("enabled")), "keep": min(365, max(1, int(v.get("keep") or 14))),
                         "folder": svc.backups.check_folder(v.get("folder")) if v.get("folder") != old["folder"]
                         else old["folder"]}
                except (TypeError, ValueError) as e:
                    raise HTTPException(400, str(e)) from e
            if k == "quiet":
                try:
                    v = {"enabled": bool(v["enabled"]), "from": int(v["from"]) % 24, "to": int(v["to"]) % 24}
                except (KeyError, TypeError, ValueError) as e:
                    raise HTTPException(400, "quiet hours are full hours from 0 to 23") from e
            if k == "avoid":
                try:
                    v = avoid_ok(v)
                except (AttributeError, TypeError, ValueError) as e:
                    raise HTTPException(400, str(e)) from e
            if k == "trademarks" and v != old:
                svc.trademarks.reset()
            db.set_setting(k, v)
            svc.spending.fresh()
            if k == "pace":
                svc.pace.refresh()
            if k == "contact":
                svc.pool.refresh()
        return {"ok": True}

    # ------------------------------------------------------------------ daily list (GoDaddy expired auctions)
    @app.get("/api/feed")
    def feed_get(rows: bool = False):
        st = svc.feed.state(rows=rows)
        if not rows:
            st.pop("rows", None)
        elif st.get("rows"):
            st = {**st, "rows": svc.mark(st["rows"])}
        return _fast_json({"config": svc.feed.config(), "state": {**st, "version": svc.whole.version("godaddy_auctions")}})

    @app.put("/api/feed")
    def feed_put(body: dict = Body(...)):
        try:
            return svc.feed.save_config(body)
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e).strip("'")) from e

    @app.post("/api/feed/run")
    async def feed_run():
        if svc.feed.running:
            raise HTTPException(409, "already running")
        asyncio.create_task(svc.feed.run())
        await asyncio.sleep(0)
        return {"ok": True}

    # ------------------------------------------------------------------ every name of a long list
    def _filter(f: str, kind: type):
        try:
            got = json.loads(f or ("[]" if kind is list else "{}"))
        except ValueError as e:
            raise HTTPException(400, "the filter can't be read") from e
        if not isinstance(got, kind) or (kind is list and not all(isinstance(x, dict) for x in got)):
            raise HTTPException(400, "the filter can't be read")
        return got

    def _looked_up(key: str) -> dict[str, dict]:
        """What was looked up about the best names of a list: it belongs to them in the whole list too."""
        if key == "drops":
            st = svc.drops.state()
            return {r["domain"]: r for r in known.onto(st.get("rows") or [], known.news(db), st.get("finished"))}
        if key == "dynadot_closeouts":
            return {r["domain"]: r for r in svc.closeouts.state("dynadot").get("rows") or []}
        return {}

    def _tlds(looked: dict[str, dict]) -> dict[str, int]:
        return {d: r["tlds"] for d, r in looked.items() if r.get("tlds") is not None}

    @app.get("/api/whole/{key}/counts")
    def whole_counts(key: str, f: str = ""):
        """How many names each filter shows, and what there is to filter by. {"here": false} until the list has run once."""
        filters, hidden = _filter(f, list)[:20], svc.rejected.names()
        about, counts = svc.whole.about(key), svc.whole.counts(key, filters, hidden)
        if not about or counts is None:
            return {"here": False}
        return _fast_json({"here": True, "key": key, "counts": counts, "total": about["total"], "made": about["made"], "priced": about["priced"],
                           "tlds": [t for t, _ in about["tlds"]], "types": about["types"], "days": svc.whole.days(key)})

    @app.get("/api/whole/{key}/names.csv")
    def whole_csv(key: str, f: str = "", sort: str = "", down: bool = True):
        what, hidden = _filter(f, dict), svc.rejected.names()
        if not svc.whole.about(key):
            raise HTTPException(404, "that list isn't here")
        cols = ("domain", "score", "grade", "type", "words", "price", "auction", "bids", "value", "tlds", "age", "kind", "drop_day", "ends", "link", "verdict")

        tlds = _tlds(_looked_up(key))

        def lines_():
            yield ",".join(cols) + "\r\n"
            start, size = 0, 20_000
            while got := svc.whole.find(key, what, sort, down, start, size, hidden, tlds):
                buf = io.StringIO()
                csv.writer(buf).writerows([" ".join(r["words"]) if c == "words" else r.get(c, "") for c in cols] for r in got["rows"])
                yield buf.getvalue()
                if not got["more"]:
                    return
                start += size
        return StreamingResponse(lines_(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{key}.csv"'})

    @app.get("/api/whole/{key}")
    def whole_names(key: str, f: str = "", sort: str = "", down: bool = True, start: int = 0):
        what, more = _filter(f, dict), _looked_up(key)
        got = svc.whole.find(key, what, sort, down, max(0, start), hidden=svc.rejected.names(), tlds=_tlds(more))
        if got is None:
            raise HTTPException(404, "that list isn't here")
        return _fast_json({**got, "rows": svc.mark([{**r, **more.get(r["domain"], {})} for r in got["rows"]])})

    # ------------------------------------------------------------------ expired closeouts (GoDaddy, Dynadot)
    @app.get("/api/closeouts")
    def closeouts_get(rows: bool = False):
        st = svc.closeouts.state(rows=False)
        if rows:
            st = svc.with_rows(st, svc.closeouts.making, "closeouts_state", svc.closeouts.saved)
        else:
            st = {k: {f: v for f, v in x.items() if f != "rows"} for k, x in st.items()}
        st = {k: {**x, "version": svc.whole.version(f"{k}_closeouts")} for k, x in st.items()}
        return _fast_json({"config": svc.closeouts.config(), "state": st, "sources": CLOSEOUT_SOURCES,
                           "dynadot_account": bool(db.account("dynadot"))})

    @app.put("/api/closeouts")
    def closeouts_put(body: dict = Body(...)):
        try:
            return svc.closeouts.save_config(body)
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e).strip("'")) from e

    @app.post("/api/closeouts/run")
    async def closeouts_run(body: dict = Body(...)):
        source = str(body.get("source", ""))
        if source not in CLOSEOUT_SOURCES:
            raise HTTPException(400, "source must be godaddy or dynadot")
        if source in svc.closeouts.running:
            raise HTTPException(409, "already running")
        if source == "dynadot":
            try:
                svc.closeouts.dynadot_key()
            except ValueError as e:
                raise HTTPException(400, str(e)) from e
        asyncio.create_task(svc.closeouts.run(source))
        await asyncio.sleep(0)
        return {"ok": True}

    @app.get("/api/closeouts/alerts")
    def closeout_alerts():
        return svc.closeouts.alerts.list()

    @app.post("/api/closeouts/alerts")
    def closeout_alert_add(body: dict = Body(...)):
        source, domain = str(body.get("source", "")), str(body.get("domain", "")).lower()
        row = next((r for r in svc.closeouts.state().get(source, {}).get("rows") or [] if r["domain"] == domain), None)
        if not row:
            raise HTTPException(404, "that name isn't in the list any more")
        try:
            return svc.closeouts.alerts.add(source, row, float(body.get("target")))
        except (TypeError, ValueError) as e:
            raise HTTPException(400, str(e)) from e

    @app.delete("/api/closeouts/alerts/{source}/{domain}")
    def closeout_alert_del(source: str, domain: str):
        svc.closeouts.alerts.remove(domain, source)
        return {"ok": True}

    # ------------------------------------------------------------------ city + service names
    def _geo_err(e):
        return HTTPException(404 if isinstance(e, KeyError) else 400, str(e).strip("'"))

    def found(s, rows: bool) -> dict:
        st = s.state(rows=False)
        return svc.with_rows(st, s.making, s.STATE_KEY) if rows else st

    @app.get("/api/geo")
    def geo_get(rows: bool = False):
        about = {"config": svc.geo.config(), "state": found(svc.geo, rows), "sources": GEO.FIND_SOURCES}
        if rows:  # its own page. Today only wants to know how the search went
            from ..geo_lists import SERVICES
            about |= {"dynadot_account": bool(db.account("dynadot")), "lists": svc.geo.lists_summary(), "categories": list(SERVICES), "kinds": list(GEO.KINDS)}
        return _fast_json(about)

    @app.put("/api/geo")
    def geo_put(body: dict = Body(...)):
        try:
            return svc.geo.save_config(body)
        except (KeyError, ValueError, TypeError) as e:
            raise _geo_err(e) from e

    @app.post("/api/geo/find")
    async def geo_find():
        if "find" in svc.geo.running:
            raise HTTPException(409, "already running")
        asyncio.create_task(svc.geo.run_find())
        await asyncio.sleep(0)
        return {"ok": True}

    @app.post("/api/geo/paste")
    async def geo_paste(body: dict = Body(...)):
        if "paste" in svc.geo.running:
            raise HTTPException(409, "already running")
        text = str(body.get("text") or "")
        names = GEO.parse_pasted(text)
        if not names:
            raise HTTPException(400, "no domain names found in the text")
        asyncio.create_task(svc.geo.run_paste(text, bool(body.get("check", True))))
        await asyncio.sleep(0)
        return {"ok": True, "names": len(names)}

    # ------------------------------------------------------------------ dictionary-word names
    @app.get("/api/words")
    def words_get(rows: bool = False):
        return _fast_json({"config": svc.words.config(), "state": found(svc.words, rows),
                           "sources": GEO.FIND_SOURCES, "dynadot_account": bool(db.account("dynadot")),
                           "lists": svc.words.lists_summary(), "langs": WORDS.LANGS})

    @app.put("/api/words")
    def words_put(body: dict = Body(...)):
        try:
            return svc.words.save_config(body)
        except (KeyError, ValueError, TypeError) as e:
            raise _geo_err(e) from e

    @app.post("/api/words/find")
    async def words_find():
        if "find" in svc.words.running:
            raise HTTPException(409, "already running")
        asyncio.create_task(svc.words.run_find())
        await asyncio.sleep(0)
        return {"ok": True}

    @app.post("/api/words/paste")
    async def words_paste(body: dict = Body(...)):
        if "paste" in svc.words.running:
            raise HTTPException(409, "already running")
        text = str(body.get("text") or "")
        names = GEO.parse_pasted(text)
        if not names:
            raise HTTPException(400, "no domain names found in the text")
        asyncio.create_task(svc.words.run_paste(text, bool(body.get("check", True))))
        await asyncio.sleep(0)
        return {"ok": True, "names": len(names)}

    # ------------------------------------------------------------------ short names, brand names
    def kind_routes(path: str, s):
        @app.get(f"/api/{path}")
        def kind_get(rows: bool = False):
            return _fast_json({"config": s.config(), "state": found(s, rows), "sources": GEO.FIND_SOURCES,
                               "dynadot_account": bool(db.account("dynadot")), "lists": s.lists_summary()})

        @app.put(f"/api/{path}")
        def kind_put(body: dict = Body(...)):
            try:
                return s.save_config(body)
            except (KeyError, ValueError, TypeError) as e:
                raise _geo_err(e) from e

        @app.post(f"/api/{path}/find")
        async def kind_find():
            if "find" in s.running:
                raise HTTPException(409, "already running")
            asyncio.create_task(s.run_find())
            await asyncio.sleep(0)
            return {"ok": True}

    kind_routes("short", svc.short)
    kind_routes("brands", svc.brands)

    # ------------------------------------------------------------------ your filters, hidden names
    def filters_of(f: dict) -> dict:
        return {**f, "count": len(svc.finder.matches(f["rules"]))}

    @app.get("/api/filters")
    def filters_get():
        return {"rows": [filters_of(f) for f in svc.finder.filters()], "kinds": FILTER_KINDS, "names": len(svc.finder.pool())}

    @app.post("/api/filters/try")
    def filters_try(body: dict = Body(...)):
        """The names that fit, for a filter that may not be saved yet."""
        try:
            rows = svc.finder.matches(clean_rules(body.get("rules") or {}))
        except (TypeError, ValueError) as e:
            raise bad(e) from e
        return _fast_json({"total": len(rows), "rows": svc.mark(rows[:FILTER_SHOW])})

    @app.post("/api/filters")
    def filters_add(body: dict = Body(...)):
        try:
            return {"id": svc.finder.save(body)}
        except (TypeError, ValueError) as e:
            raise bad(e) from e

    @app.put("/api/filters/{fid}")
    def filters_put(fid: int, body: dict = Body(...)):
        try:
            return {"id": svc.finder.save(body, fid)}
        except KeyError as e:
            raise HTTPException(404, "no such filter") from e
        except (TypeError, ValueError) as e:
            raise bad(e) from e

    @app.delete("/api/filters/{fid}")
    def filters_del(fid: int):
        svc.finder.delete(fid)
        return {"ok": True}

    # ------------------------------------------------------------------ Live Twins
    @app.get("/api/livetwins")
    def livetwins_get():
        return _fast_json({"state": svc.livetwins.state(), "exts": EXTS, "ticks": TICKS, "sources": svc.livetwins.sources()})

    @app.get("/api/livetwins/rows")
    def livetwins_rows():
        return _fast_json({"rows": svc.mark(svc.livetwins.rows())})

    @app.post("/api/livetwins/run")
    async def livetwins_run(body: dict = Body(...)):
        try:
            svc.livetwins.start(body)
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from e
        except (TypeError, ValueError) as e:
            raise bad(e) from e
        return {"ok": True}

    @app.post("/api/livetwins/stop")
    async def livetwins_stop():
        svc.livetwins.stop()
        return {"ok": True}

    @app.get("/api/rejected")
    def rejected_get():
        return _fast_json({"rows": svc.rejected.rows()})

    @app.post("/api/rejected")
    def rejected_add(body: dict = Body(...)):
        names, _ = clean(lines(body.get("domains", "")))
        if not names:
            raise HTTPException(400, "no domain names found in the text")
        return {"added": svc.rejected.add(names)}

    @app.post("/api/rejected/remove")
    def rejected_remove(body: dict = Body(...)):
        svc.rejected.remove(body.get("domains") or [])
        return {"ok": True}

    # ------------------------------------------------------------------ what the app decided, practice, before buying
    @app.get("/api/decisions")
    def decisions_get(q: str = "", do: str = "", days: int = 0, limit: int = 5000, csv_file: bool = False):
        where, args = ["1"], []
        if text := "".join(ch for ch in q.strip().lower() if ch.isalnum() or ch in ".-"):
            where.append("instr(domain, ?) > 0")
            args.append(text)
        if do:
            some = do.split(",")
            where.append(f"do IN ({','.join('?' * len(some))})")
            args += some
        if days > 0:
            where.append("at >= ?")
            args.append((utcnow() - timedelta(days=min(days, 3650))).isoformat())
        rows = db.q(f"SELECT * FROM decisions WHERE {' AND '.join(where)} ORDER BY at DESC, id DESC LIMIT ?",
                    (*args, 100_000 if csv_file else max(1, min(limit, 5000))))
        if csv_file:
            safe = lambda v: f"'{v}" if str(v or "")[:1] in ("=", "+", "-", "@") else v  # noqa: E731 - not a spreadsheet formula
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["time_utc", "domain", "decision", "reason", "score", "registrar", "times"])
            w.writerows([r["at"], r["domain"], r["do"], safe(r["why"]), r["score"], r["registrar"], r["n"]] for r in rows)
            return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="dropcatch-decisions.csv"'})
        since = (utcnow() - timedelta(days=30)).isoformat()
        return _fast_json({"rows": rows, "counts": {r["do"]: r["n"] for r in db.q("SELECT do, COUNT(*) n FROM decisions WHERE at >= ? GROUP BY do", (since,))}})

    @app.get("/api/practice")
    def practice_get():
        return svc.practice.report()

    @app.put("/api/practice")
    async def practice_put(body: dict = Body(...)):
        db.set_setting("practice", {"on": bool(body.get("on"))})
        svc.spending.fresh()
        if body.get("on"):
            for racer in svc.scheduler.racers.values():  # a window already open would really buy
                racer.stop()
        return svc.practice.report()

    @app.delete("/api/practice")
    def practice_clear():
        svc.practice.clear()
        return {"ok": True}

    @app.get("/api/quote/{domain}")
    async def quote_get(domain: str, registrar: str = "", many: bool = False):
        """What it costs now and every year after, whether you have nearly the same name, and whether it is a trademark.
        Reads only. many: one of several names, whose questions wait for each other."""
        d = good(domain)
        out = {"domain": d, "twins": Twins(db).of(d), "renewal": quotes.usual_renewal(d), "renewal_usual": True, "price": None, "warning": None, "coupon": "",
               "practice": bool(db.setting("practice")["on"]), "owned": svc.watcher.owned(d)}

        async def price() -> dict:
            try:
                reg = pick(db, svc.pool, registrar, d)
            except (KeyError, ValueError) as e:
                raise HTTPException(400, str(e).strip("'\"")) from e
            out["coupon"] = reg.coupon_for(svc.watcher.own_coupon(d, registrar))  # goes with the order; the price is without it
            try:
                return await asyncio.wait_for(quotes.one_of_many(db, reg, d, svc.rdap, svc.scheduler.quote) if many else quotes.quote(db, reg, d, svc.rdap), 75 if many else 25)
            except Exception as e:  # noqa: BLE001 - the price is good to know, not needed
                return {"registrar": reg.key, "label": reg.label, "message": f"The price could not be read: {e or type(e).__name__}"}

        if registrar:
            got, mark = await asyncio.gather(price(), svc.trademarks.why_not(d))
            out |= {**got, "trademark": mark and mark.removesuffix(": not auto-registered")}
        return out

    # ------------------------------------------------------------------ calendar
    @app.get("/api/calendar")
    def calendar_get():
        return {"rows": CAL.events(db), "kinds": CAL.KINDS}

    @app.get("/api/calendar.ics")
    def calendar_file(kinds: str = ""):
        rows = CAL.events(db, [k for k in kinds.split(",") if k in CAL.KINDS] or None)
        return Response(CAL.ics(rows), media_type="text/calendar", headers={"Content-Disposition": 'attachment; filename="dropcatch.ics"'})

    @app.get("/api/geo/places")
    def geo_places(q: str = "", kind: str = "", cc: str = "", min_pop: int = 0, common: str = "", enabled: str = "",
                   custom: bool = False, limit: int = 200, offset: int = 0, order: str = "pop"):
        return svc.geo.places(q, kind, cc, min_pop, common, enabled, custom, limit, offset, order)

    @app.post("/api/geo/places")
    def geo_places_add(body: dict = Body(...)):
        return svc.geo.add_places(str(body.get("text") or ""), str(body.get("kind") or "destination"),
                                  str(body.get("cc") or ""))

    @app.patch("/api/geo/places/{name}")
    def geo_place_set(name: str, body: dict = Body(...)):
        try:
            svc.geo.set_place(name, body.get("enabled"), body.get("common"))
        except KeyError as e:
            raise _geo_err(e) from e
        return {"ok": True}

    @app.delete("/api/geo/places/{name}")
    def geo_place_del(name: str):
        try:
            return {"ok": True, "result": svc.geo.delete_place(name)}
        except KeyError as e:
            raise _geo_err(e) from e

    @app.get("/api/geo/services")
    def geo_services(q: str = "", category: str = ""):
        return {"rows": svc.geo.services(q, category)}

    @app.post("/api/geo/services")
    def geo_services_add(body: dict = Body(...)):
        return svc.geo.add_services(str(body.get("text") or ""), str(body.get("category") or "Business & local"))

    @app.patch("/api/geo/services/{word}")
    def geo_service_set(word: str, body: dict = Body(...)):
        try:
            svc.geo.set_service(word, bool(body.get("enabled")))
        except KeyError as e:
            raise _geo_err(e) from e
        return {"ok": True}

    @app.delete("/api/geo/services/{word}")
    def geo_service_del(word: str):
        try:
            return {"ok": True, "result": svc.geo.delete_service(word)}
        except KeyError as e:
            raise _geo_err(e) from e

    @app.post("/api/geo/restore")
    def geo_restore():
        return svc.geo.restore()

    # ------------------------------------------------------------------ daily drops (hand-register lists)
    @app.get("/api/drops")
    def drops_get(rows: bool = False):
        st = svc.drops.state(rows=False)  # before the names: once it says that a run is over, that run's list is saved
        now = st.pop("rows", None)  # those of a run that is going on
        if rows:
            st["rows"] = svc.with_rivals(known.onto(now, known.news(db), now_iso())) if now is not None else svc.rows_of("droplists_state").get("", [])
        return _fast_json({"config": svc.drops.config(), "state": {**st, "version": svc.whole.version("drops")}, "auto_min": svc.drops.auto_min()})

    @app.put("/api/drops")
    def drops_put(body: dict = Body(...)):
        try:
            return svc.drops.save_config(body)
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e).strip("'")) from e

    @app.post("/api/drops/run")
    async def drops_run():
        if svc.drops.running:
            raise HTTPException(409, "already running")
        asyncio.create_task(svc.drops.run())
        await asyncio.sleep(0)
        return {"ok": True}

    @app.post("/api/drops/import")
    async def drops_import(body: dict = Body(...)):
        """A list from a file. NameBio's drop order stands in for its download of the day; order: it must be that file."""
        kind = body.get("kind") if body.get("kind") in ("dropped", "expiring") else "dropped"
        try:
            raw = base64.b64decode(body["b64"])
        except (KeyError, ValueError) as e:
            raise HTTPException(400, "file could not be read") from e
        try:
            if body.get("order") or raw[:2] == b"PK":
                raw = await asyncio.to_thread(unzipped, raw)
            if body.get("order") or is_order(raw):
                if got := await svc.drops.bring(raw):
                    waits = svc.drops.running or svc.drops.sweeping
                    asyncio.create_task(svc.drops.reread())
                    await asyncio.sleep(0)
                    return {"ok": True, **got, "waits": waits}
                kind = "expiring"
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        if svc.drops.running:
            raise HTTPException(409, "already running")
        asyncio.create_task(svc.drops.run((raw, kind, str(body.get("filename") or "imported list")[:80])))
        await asyncio.sleep(0)
        return {"ok": True}

    @app.post("/api/drops/recheck")
    async def drops_recheck(body: dict = Body(...)):
        return await svc.drops.recheck([str(d).lower() for d in body.get("domains", [])][:500])

    @app.post("/api/drops/register")
    async def drops_register(body: dict = Body(...)):
        """Register one name you see on a list. price, free, sure and account: what the window said before you pressed Register."""
        price = body.get("price")
        try:
            return await svc.drops.register(str(body["domain"]), body.get("registrar") or "dryrun", price=float(price) if price is not None else None,
                                            free=body.get("free") is True, sure=body.get("sure") is True, account=str(body.get("account") or ""))
        except (KeyError, ValueError, TypeError) as e:
            raise HTTPException(400, str(e).strip("'\"")) from e

    @app.post("/api/settings/test-email")
    async def test_email():
        err = await svc.notifier.send("test", "Test email", "Your DropCatch email settings work.", force=True,
                                      channels=("email",))
        if err:
            raise HTTPException(400, err.removeprefix("email: "))
        return {"ok": True}

    @app.post("/api/settings/test-telegram")
    async def test_telegram():
        err = await svc.notifier.send("test", "Test message", "Your DropCatch Telegram alerts work.", force=True,
                                      channels=("telegram",))
        if err:
            raise HTTPException(400, err.removeprefix("telegram: "))
        return {"ok": True}

    @app.post("/api/settings/telegram-chat")
    async def telegram_chat():
        """Fill in the chat ID from the last message sent to the bot."""
        from ..notify import _hide, telegram_find_chat, token_problem
        cfg = db.setting("telegram")
        problem = token_problem(cfg.get("bot_token", ""))
        if problem:
            raise HTTPException(400, problem)
        try:
            # while the buttons are on, the app itself has read the messages to the bot
            seen = svc.bot.last_chat if svc.bot.on() else None
            found = seen[1] if seen and seen[0] == cfg["bot_token"] else await telegram_find_chat(cfg["bot_token"])
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, _hide(str(e), cfg["bot_token"])) from e
        db.set_setting("telegram", {**cfg, "chat_id": found["chat_id"]})
        return {"ok": True, **found}

    # ------------------------------------------------------------------ UI
    class Files(StaticFiles):
        def file_response(self, full_path, stat_result, scope, *args, **kw):
            answer = super().file_response(full_path, stat_result, scope, *args, **kw)
            # Such a file never changes, a new version has a new name or address: never ask again. Any other is asked for each time:
            # without a rule the window guesses, and goes on showing the old one for hours after an update
            same = HASHED.search(str(full_path)) or scope["query_string"].startswith(b"v=")
            answer.headers["Cache-Control"] = "public, max-age=31536000, immutable" if same else "no-cache"
            return answer

    app.mount("/static", Files(directory=STATIC), name="static")

    @app.get("/")
    @app.get("/{page}")
    def index(page: str = ""):
        # always ask again: the page names the hashed scripts of the installed version
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    return app
