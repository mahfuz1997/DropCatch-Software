"""Daily sales reports you paste in: the sales are picked out of the text and put to use.

1. The sales of each day are kept, the highest 100 at most, and show up beside names like them as real sales (comps.py).
2. Each one is an exam: what did the price estimate say before it knew the price?
3. From sources you allow it, the estimates (scoring/lessons.py) and the score (learning.py) learn a little from them, and
   the words of the newest ones count among the words that keep selling (scoring/soldwords.py).

Once a day, at the time the reports come out, it reminds you of the one that is still missing.

Sales you found yourself go in the same way, under a source of their own (OWN). One that is in a daily report too is kept
once, in the report.

A name and a price are all a report needs. DropCatch opens no sales site by itself: they ask programs to stay away unless
their owner has agreed in writing, and some, NameBio among them, ask the same before anything learns from their sales.
"""
from __future__ import annotations

import asyncio
import csv
import html
import logging
import math
import re
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

from .advice import nice
from .clock import utcnow
from .comps import _DOMAIN, _PRICE, _money
from .db import DB, now_iso
from .findnames import _ENDLESS, _RUN, _SITES, _TAG, _name
from .names import normalize
from .scoring import lessons, soldwords
from .scoring import price as P
from .scoring.bulk import in_worker
from .scoring.engine import context
from .scoring.sales import Less

log = logging.getLogger("dropcatch.salesreport")

MOST = 100                 # sales kept of one day
NEWEST = 3000              # .com sales whose words count in the score: most are auctions, and a year of them would hide what companies buy
EARLY = timedelta(hours=6)  # how long before its time a report may come out
LONGEST = 3_000_000        # characters of one paste
USUAL_SOURCE = "NameBio"
OWN = "Your own finds"     # sales you came across yourself: any day, any number
OWN_MOST = 5000            # of them kept for one day
SAME_PRICE, SAME_DAYS = 0.05, 366  # two notes of one sale: about the same price, and days that are not further apart
PAGES = {"namebio": "https://namebio.com/blog/category/daily-market-report/"}  # for you to open; DropCatch never does
ASK_FIRST = {"namebio": "NameBio's terms ask for its written permission before anything learns from its sales.",
             "domain name wire": "Domain Name Wire's terms ask for written permission before a program uses its site."}

# ---------------------------------------------------------------- reading a report
_NUM = r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d\d?)?|\d+(?:[.,]\d\d?)?"
_MONEY = re.compile(rf"(US\$|\bUSD|\bEUR|\bGBP|[$€£])\s?({_NUM})(?:\s?(k|thousand|mm?|million)\b)?"
                    rf"|(?<![\w.,])({_NUM})\s?(k|thousand|mm?|million)?\s?(USD|EUR|GBP|dollars?|euros?|pounds?|[$€£])(?!\w)", re.I)
_PLAIN = re.compile(r"(?<![\w.,/-])(\d{1,3}(?:,\d{3})+|\d{2,9})(?:\.\d\d)?(k)?(?![\w/-]|[.,]\d)", re.I)  # a price without its sign
_TIMES = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "million": 1e6}
_IN_USD = {"€": 1.16, "eur": 1.16, "£": 1.33, "gbp": 1.33, "pou": 1.33}  # about; nearly all reports are in dollars
_MONTHS = ("jan(?:uary)?", "feb(?:ruary)?", "mar(?:ch)?", "apr(?:il)?", "may", "june?", "july?", "aug(?:ust)?", "sept?(?:ember)?",
           "oct(?:ober)?", "nov(?:ember)?", "dec(?:ember)?")
_MONTH = "|".join(_MONTHS)
_DATE = re.compile(rf"\b(20\d\d)-(\d\d)-(\d\d)\b|\b(\d\d?)/(\d\d?)/(20\d\d)\b"
                   rf"|\b({_MONTH})\b\.?[\s-]+(\d\d?)(?:st|nd|rd|th)?\b(?:,?[\s-]+(20\d\d)\b)?"
                   rf"|\b(\d\d?)(?:st|nd|rd|th)?\.?[\s-]+(?:of\s)?({_MONTH})\b\.?,?(?:[\s-]+(20\d\d)\b)?", re.I)
_TITLE = re.compile(r"\b(?:sales|sold|report)\b[^\n]{0,40}?\b(?:on|for|of|from)[\s-]+", re.I)
_HEADLINE = re.compile(r"\breport\b|^\W*[\d.,]+\s?[km]?\b.{0,12}\bsales on\b", re.I)  # "$582k in Sales on November 11th - ...": a new day begins
_BESIDE = re.compile(r"\b(?:(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?|sales?|sold|domains?|names?|daily|market|report|top|total"
                     r"|day|date|price|venue|on|of|for|from|the|in|and|usd|million)\b|[\d\W_]+(?:[km]\b)?", re.I)  # what else a line with a day may say
_AUCTION = re.compile(r"godaddy|dropcatch|name\s?jet|snap\s?names|dynadot|namecheap|name\s?silo|gname|catched|park\.io|\bpool\b|\bsav\b"
                      r"|porkbun|nameliquidate|name\s?bright|expired|auction", re.I)  # where investors buy from each other
_SOURCES = (("namebio", "NameBio"), ("daily market report", "NameBio"), ("domainnamewire", "Domain Name Wire"), ("domain name wire", "Domain Name Wire"),
            ("dnjournal", "DN Journal"), ("dn journal", "DN Journal"))


def _dates(text: str, today: date) -> list[date]:
    """The days named in a text, none of them ahead or older than three years. Without a year: the last such day."""
    out = []
    for m in _DATE.finditer(text):
        y, mo, d, us_m, us_d, us_y, mon, md, my, dd, mon2, dy = m.groups()
        try:
            if y:
                day = date(int(y), int(mo), int(d))
            elif us_y:
                day = date(int(us_y), int(us_m), int(us_d))
            else:
                name, n, year = (mon, md, my) if mon else (mon2, dd, dy)
                month = next(i for i, p in enumerate(_MONTHS, 1) if re.fullmatch(p, name, re.I))
                day = date(int(year) if year else today.year, month, int(n))
                if not year and day > today:
                    day = date(today.year - 1, month, int(n))
        except ValueError:
            continue
        if today - timedelta(days=1100) <= day <= today + timedelta(days=1):
            out.append(day)
    return out


def _day_lines(rows: list[str], today: date) -> dict[int, date]:
    """The lines that hold a day and nothing else of interest ("22 December 2026", "Tue 22 Dec, 20 sales"): line number -> day."""
    out = {}
    for n, line in enumerate(rows):
        if not 4 < len(line) <= 60:
            continue
        line = re.sub(r"(?<=[a-z])(?=20\d\d\b)", " ", line)  # "22 December2026"
        m = _DATE.search(line)
        if not m or re.search(r"\w", _BESIDE.sub(" ", line[:m.start()] + " " + line[m.end():])):
            continue
        year = next((x for x in rows[n + 1:n + 3] if x), "")  # maybe on a line of its own
        if d := _dates(m.group() + (f" {year}" if re.fullmatch(r"20\d\d", year) else ""), today):
            out[n] = d[0]
    return out


def _amount(m: re.Match) -> float | None:
    a, b, c, d, e, f = m.groups()
    sign, num, unit = (a, b, c) if b else (f, d, e)
    try:
        v = float(num.replace(",", ".")) * _TIMES[unit.lower()] if unit else _money(num)
    except ValueError:
        return None
    return round(v * _IN_USD.get(sign.lower()[:3], 1.0), 2) if v else None


def _names(line: str) -> list[tuple[int, int, str]]:
    """(start, end, name) of every domain name in a line."""
    out, cells = [], "\t" in line
    for m in _RUN.finditer(line):
        before, after = line[:m.start()].strip(" \t#.|*>-–•") if m.start() < 12 else "-", line[m.end():m.end() + 3].strip()
        alone = not before or before.isdigit() or not after or cells  # a cell of its own, not a word in a sentence
        got = _name(m.group().strip("-"), alone, False)
        if got:
            out.append((m.start(), m.end(), got[0]))
    return out


def _tidy(text: str) -> list[str]:
    """The lines of a report, whether it was copied from a page or is the page itself."""
    if "<" in text and re.search(r"</t[dr]>|<br|</p>|</li>|</div>", text, re.I):
        text = re.sub(r"\s*\n\s*", " ", text)
        text = re.sub(r"(?i)</t[dh]>", "\t", re.sub(r"(?i)</tr>|<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", text))
        text = _TAG.sub("", text)
    if "&" in text:
        text = html.unescape(text)
    text = _ENDLESS.sub(" ", text)
    text = re.sub(r"(?<=\d)[\u00a0\u202f\u2009'](?=\d{3}(?!\d))", ",", text).replace("\u00a0", " ")
    return [x.strip(" \r") for x in re.split(r"[\n\u2028]", re.sub(r"[\u200b-\u200f\u2060\ufeff\u00ad]", "", text))]


def _cells(line: str, cut: str) -> list[str]:
    if cut == ",":
        return next(csv.reader([line]), [])
    return [c.strip().strip('"') for c in (re.split(r"\s{2,}", line) if cut == "  " else line.split(cut))]


def _by_heading(rows: list[str]) -> list[tuple[str, float, str, bool, int]]:
    """A table with a heading line that names a domain and a price column: (name, price, its row, True, line number)."""
    for n, line in enumerate(rows):
        if len(line) > 1000 or not re.search(r"domain|name", line, re.I):
            continue
        for cut in ("\t", ";", "|", ",", "  "):
            head = [h.strip().lower() for h in _cells(line, cut)]
            d, p = (next((head.index(k) for k in keys if k in head), None) for keys in (_DOMAIN, _PRICE))
            if d is None or p is None:
                continue
            out = []
            for at, row in enumerate(rows[n + 1:], n + 1):
                cells = _cells(row, cut) if len(row) <= 5000 else []
                if len(cells) > max(d, p) and (name := normalize(cells[d])) and re.search(r"\d", cells[p]):
                    m = _MONEY.search(cells[p])
                    if price := _amount(m) if m else _money(cells[p]):
                        out.append((name, price, row, True, at))
            if out:
                return out
    return []


def _by_line(rows: list[str], typed: bool = False) -> list[tuple[str, float, str, bool, int]]:
    """Names with the price beside or below them: (name, price, the words around it, whether it is a table row and not a
    sentence, line number). typed: by hand, so a price may lack its sign where the next one has it."""
    out, waiting = [], None
    signs = not typed and any(_MONEY.search(x) for x in rows)
    for n, line in enumerate(rows):
        if not line:
            continue
        names = _names(line)
        prices = [(m.start(), v) for m in _MONEY.finditer(line) if (v := _amount(m))]
        if names and not prices and not signs:
            prices = [(m.start(), v * (1000 if m.group(2) else 1)) for m in _PLAIN.finditer(line)
                      if m.start() >= names[0][1] and (v := _money(m.group(1)))]
            if len(prices) > 1:  # "solar.com 2026 9500"
                prices = [p for p in prices if not (1990 <= p[1] <= 2035)] or prices
        if not names:
            if prices and waiting and n - waiting[1] <= 6:
                below = rows[n + 1] if n + 1 < len(rows) and not _names(rows[n + 1]) else ""  # where it was sold, if that is there
                out.append((waiting[0], prices[0][1], f"{line} {below}", True, n))
            if prices:
                waiting = None
            continue
        table = "\t" in line or names[0][0] <= 8 and len(line) <= 90
        found = False
        for k, (a, b, name) in enumerate(names):
            end = names[k + 1][0] if k + 1 < len(names) else len(line) + 1
            price = next((v for at, v in prices if b <= at < end), None)
            if price is None and len(names) == 1 and prices:
                price = prices[-1][1]  # the price stands first
            if price is None or name in _SITES and not (table and k == 0):
                continue
            out.append((name, price, line if len(names) == 1 or table else line[a:end], table, n))
            found = True
        name, whole = names[0][2], len(line.strip(" \t#.*•")) - (names[0][1] - names[0][0]) <= 4
        waiting = (name, n) if not found and not prices and whole and name not in _SITES else None if found else waiting
    return out


def read(text: str, today: date | None = None, typed: bool = False) -> dict:
    """What a pasted report holds: {"day" or None, "source", "sales": [{"domain", "price", "day" or None, "auction"}]}, each name once.

    A sale has a day of its own when its row, the headline or the line with a day above it, or the one below it names one."""
    today = today or utcnow().date()
    text = text[:LONGEST]
    rows = _tidy(text)
    got = _by_heading(rows) or _by_line(rows, typed)
    if sum(x[3] for x in got) >= 5:
        got = [x for x in got if x[3]]  # with a table there, a name in a sentence is a comparison, or in the table too
    heads = [(n, d[0]) for n, line in enumerate(rows) if len(line) < 250 and _HEADLINE.search(line) and (d := _dates(line, today))]
    prices = defaultdict(set)
    for name, price, *_ in got:
        prices[name].add(price)
    best: dict[str, tuple] = {}
    for x in got:
        name, price, table = x[0], x[1], x[3]
        if 10 <= price < 1e9 and len(prices[name]) < 3 and (name not in best or (table, price) > (best[name][3], best[name][1])):
            best[name] = x  # a name with three prices is where names were sold
    lines, places = _day_lines(rows, today), sorted(x[4] for x in best.values())
    starts = [*lines, len(rows)]
    under = [bisect_left(places, b) - bisect_left(places, a) for a, b in zip(starts, starts[1:])]  # sales from one such line to the next
    # each sale followed by its day? (a day above them all may be the page's own)
    after = bool(under) and not under[-1] and all(n == 1 for n in under[:-1]) and (places[:1] < starts[:1] or len(under) > 2)

    def above(heads: list[tuple[int, date]], n: int) -> date | None:
        return next((d for at, d in reversed(heads) if at <= n), None)

    def count(heads: list[tuple[int, date]]) -> int:
        return len({above(heads, n) for n in places} - {None})
    # under a headline a line with a day says when it was published, unless there is one headline over many days
    plain = bool(lines) and not after and (not heads or count(heads) < 2 <= count(list(lines.items())))
    if plain:
        heads = list(lines.items())
    days: dict[str, date] = {}
    for name, (_, _, around, _, n) in best.items():
        own = _dates(rows[n] if plain and n + 1 in lines else around, today)  # the line below begins the next day
        below = next((lines[k] for k in range(n + 1, n + 4) if k in lines), None) if after else None
        if d := own[0] if own else below or above(heads, n):
            days[name] = d
    usual = Counter(days.values()).most_common(1)
    title = next((d for m in _TITLE.finditer(text[:20_000]) if (d := _dates(text[m.end():m.end() + 24], today))), None)
    day = usual[0][0] if usual and len(days) > len(best) / 2 else title[0] if title else next(iter(_dates(text[:20_000], today)), None)
    low = text.lower()
    return {"day": day.isoformat() if day else None, "source": next((v for k, v in _SOURCES if k in low), ""),
            "sales": [{"domain": n, "price": x[1], "day": days[n].isoformat() if n in days else None,
                       "auction": bool(_AUCTION.search(re.sub(re.escape(n), "", x[2], flags=re.I)))} for n, x in best.items()]}


# ---------------------------------------------------------------- keeping and using them
def _number(day: str) -> int:
    return date.fromisoformat(day).toordinal()


def here() -> datetime:
    """Now, on this PC's own clock."""
    return utcnow().astimezone()


def _said(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.day} {d:%B}"


def may_learn(db: DB, source: str) -> bool:
    """May the app learn from this source? Those that want to be asked first are off until you switch them on."""
    return bool(db.setting("report_sources").get(source.lower(), source.lower() not in ASK_FIRST))


def own_words(db: DB) -> dict | None:
    """The words of the newest .com names in the reports the app may learn from, for scoring/soldwords.py."""
    sources = [r["source"] for r in db.q("SELECT DISTINCT source FROM reports") if may_learn(db, r["source"])]
    rows = db.q("SELECT s.words, MAX(r.day) day FROM report_sales s JOIN reports r ON r.id=s.report WHERE s.auction=0 AND s.domain LIKE '%.com' "
                f"AND r.source IN ({','.join('?' * len(sources))}) GROUP BY s.domain ORDER BY day DESC, s.domain LIMIT ?", (*sources, NEWEST))
    return soldwords.count(r["words"].split() for r in rows) if rows else None


class SalesReports:
    def __init__(self, db: DB, scores, advisor, busy=lambda: False, notifier=None):
        self.db, self.scores, self.advisor, self.busy, self.notifier = db, scores, advisor, busy, notifier
        self.doing = False
        self._summed: tuple | None = None
        self._turn = 0  # goes up when something that was learned from is taken away
        self._new, self._loop = asyncio.Event(), None
        advisor.learn(db.setting("price_lessons")["weights"])

    def _wake(self) -> None:
        """Time for a lesson. The page's requests come from other threads than the one that waits for this."""
        if self._loop:
            self._loop.call_soon_threadsafe(self._new.set)
        else:
            self._new.set()

    # ---------------------------------------------------------------- sources
    @staticmethod
    def source(name: str) -> str:
        name = " ".join((name or "").split())[:40]
        return next((v for k, v in _SOURCES if k == name.lower()), name)

    def learns(self, source: str) -> bool:
        return may_learn(self.db, source)

    def allow(self, source: str, on: bool) -> None:
        source = self.source(source)
        if on != self.learns(source):
            self.db.set_setting("report_sources", {**self.db.setting("report_sources"), source.lower(): bool(on)})
            if self.db.one("SELECT 1 FROM reports WHERE LOWER(source)=?", (source.lower(),)):
                if not on:
                    self._start_over("a source was switched off")
                self.scores.recount()
                self._wake()

    # ---------------------------------------------------------------- adding and removing
    def add(self, text: str, day: str | None = None, source: str = "", own: bool = False) -> dict:
        """Keep the sales in this text. day: for the rows without one of their own. own: you found them yourself.
        Returns {"days", "added", "found", "double": sales that were kept twice until now}."""
        got, today = read(text, typed=own), utcnow().date()
        try:
            day = date.fromisoformat(day or not own and got["day"] or "").isoformat()
        except ValueError:
            day = here().date().isoformat() if own else self._likely_day()
        if day > (today + timedelta(days=1)).isoformat():
            raise ValueError("this day is still to come")
        if not got["sales"]:
            raise ValueError("no names with a price were found in this text")
        one = not own and len({s["day"] for s in got["sales"] if s["day"]}) <= 1  # one day: the one you chose counts for all
        by: dict[str, dict] = defaultdict(dict)
        for s in got["sales"]:
            by[day if one or not s["day"] else s["day"]][s["domain"]] = s
        source, added, most = OWN if own else self.source(source) or got["source"] or "", 0, OWN_MOST if own else MOST
        for d, sales in sorted(by.items()):
            r = self.db.one("SELECT id FROM reports WHERE day=? AND source=? COLLATE NOCASE", (d, source))
            rid = r["id"] if r else self.db.x("INSERT INTO reports(day, source, at) VALUES (?,?,?)", (d, source, now_iso()))
            old = {x["domain"]: x["price"] for x in self.db.q("SELECT domain, price FROM report_sales WHERE report=?", (rid,))}
            best = sorted({**old, **{n: max(s["price"], old.get(n, 0)) for n, s in sales.items()}}.items(), key=lambda x: (-x[1], x[0]))
            for name, _ in best[most:]:
                self.db.x("DELETE FROM report_sales WHERE report=? AND domain=?", (rid, name))
            new = [(rid, n, p, int(sales[n]["auction"]), " ".join(["", *context(n).words, ""])) for n, p in best[:most] if n in sales and p != old.get(n)]
            self.db.many("INSERT OR REPLACE INTO report_sales(report, domain, price, auction, words) VALUES (?,?,?,?,?)", new, safe=True)
            added += len(new)
        gone = self._once()
        if self.learns(source) or gone and self.learns(OWN):
            self.scores.recount()
            self._wake()
        self.check()
        return {"days": sorted(by), "added": added - gone if own else added, "found": len(got["sales"]), "double": gone}

    def _own(self) -> list[dict]:
        return self.db.q("SELECT s.report, s.domain, s.price, r.day FROM report_sales s JOIN reports r ON r.id=s.report WHERE r.source=? ORDER BY r.at, r.id", (OWN,))

    def _here(self, names: list[str], own: bool = False) -> dict[str, list[dict]]:
        """The sales of these names in your daily reports, and among your own finds if asked for."""
        out, reports = defaultdict(list), {r["id"]: r for r in self.db.q("SELECT id, day, source FROM reports")}
        for x in self.db.among("SELECT report, domain, price FROM report_sales WHERE domain IN", sorted(set(names))):
            if (r := reports.get(x["report"])) and (own or r["source"] != OWN):
                out[x["domain"]].append({**x, "day": r["day"], "source": r["source"]})
        return out

    @staticmethod
    def _same(a: dict, b: dict) -> bool:
        """Is this one sale, noted twice? The price may be rounded, and you may have found it days after it happened."""
        return abs(a["price"] - b["price"]) <= SAME_PRICE * max(a["price"], b["price"]) and abs(_number(a["day"]) - _number(b["day"])) <= SAME_DAYS

    def _once(self) -> int:
        """Keep each sale once: one of your own finds goes when a daily report has it, or when you had added it before."""
        rows = self._own()
        if not rows:
            return 0
        have, gone = self._here([r["domain"] for r in rows]), []
        for r in rows:
            if any(self._same(r, x) for x in have[r["domain"]]):
                gone.append((r["report"], r["domain"]))
            else:
                have[r["domain"]].append(r)
        with self.db.together():
            self.db.many("DELETE FROM report_sales WHERE report=? AND domain=?", gone)
            self.db.x("DELETE FROM reports WHERE source=? AND id NOT IN (SELECT report FROM report_sales)", (OWN,))
        return len(gone)

    def remove(self, rid: int) -> bool:
        r = self.db.one("SELECT source FROM reports WHERE id=?", (rid,))
        if not r:
            return False
        with self.db.together():
            self.db.x("DELETE FROM report_sales WHERE report=?", (rid,))
            self.db.x("DELETE FROM reports WHERE id=?", (rid,))
        if self.learns(r["source"]):
            self._start_over("a report was removed")
            self.scores.recount()
            self._wake()
        return True

    # ---------------------------------------------------------------- the exam
    def check(self) -> int:
        """What would the estimate have been, had this sale not been in the statistics? For the sales that have no answer yet."""
        stats = self.scores.sales()
        rows = self.db.q("SELECT report, domain, price FROM report_sales WHERE est IS NULL") if stats and stats.keywords else []
        if not rows:
            return 0
        usual, out = self.advisor.usual(), []
        for r in rows:
            e = P.model().estimate(r["domain"], Less(stats, context(r["domain"]).words, r["price"]), usual, self.advisor.lessons)
            out.append((e.price if e else 0, e.low if e else 0, e.high if e else 0, r["report"], r["domain"]))
        return self.db.many("UPDATE report_sales SET est=?, low=?, high=? WHERE report=? AND domain=?", out)

    @staticmethod
    def marks(rows: list[dict]) -> dict:
        """How close the estimates were: on sales to someone who wants to use the name, from the price on that estimates are made for."""
        miss = sorted(abs(math.log(r["price"] / r["est"])) for r in rows if (r["est"] or 0) > 0 and not r["auction"] and r["price"] >= P.FLOOR)
        inside = sum(r["low"] <= r["price"] <= r["high"] for r in rows if (r["est"] or 0) > 0 and not r["auction"] and r["price"] >= P.FLOOR)
        n = len(miss)
        if not n:
            return {"checked": 0}
        return {"checked": n, "miss": round(math.exp((miss[(n - 1) // 2] + miss[n // 2]) / 2), 2), "inside": round(inside / n, 3),
                "close": round(sum(x <= math.log(3) for x in miss) / n, 3)}

    # ---------------------------------------------------------------- the lessons
    def _allowed(self) -> list[dict]:
        return [r for r in self.db.q("SELECT id, day, source FROM reports ORDER BY day") if self.learns(r["source"])]

    def sold(self, since: str) -> list[tuple[str, str]]:
        """(name, day) of the sales the score may learn from too (learning.py)."""
        ids = {r["id"]: r["day"] for r in self._allowed() if r["day"] >= since}
        return [(r["domain"], ids[r["report"]]) for r in self.db.q("SELECT report, domain FROM report_sales WHERE auction=0 ORDER BY report, domain")
                if r["report"] in ids]

    def _rows(self) -> list[tuple]:
        days, by = {r["id"]: r["day"] for r in self._allowed()}, defaultdict(list)
        for r in self.db.q("SELECT report, domain, price, auction FROM report_sales WHERE price>=?", (P.FLOOR,)):
            if r["report"] in days:
                by[r["report"]].append(r)
        out, seen = [], set()
        own = {r["id"] for r in self.db.q("SELECT id FROM reports WHERE source=?", (OWN,))}
        least = min((r["price"] for rid in own for r in by.get(rid, ())), default=0)  # one day's find says nothing about what you leave out
        for rid, rows in sorted(by.items(), key=lambda x: days[x[0]]):
            lowest = least if rid in own else min(r["price"] for r in rows)  # what sold for less isn't in this report
            for r in rows:
                if not r["auction"] and (r["domain"], r["price"]) not in seen:  # the same sale may be in two reports
                    seen.add((r["domain"], r["price"]))
                    out.append((r["domain"], r["price"], _number(days[rid]), lowest))
        return out

    def _words(self) -> list[dict]:
        """The words that get a bonus in the score only since these reports, those with the most sales first."""
        own, before = self.scores.sales().sold, soldwords.usual()
        new = [(-n, -g, w, p) for p in ("first", "last") for w, (g, n, _) in own.gain[p].items() if w not in before.gain[p]] if own else []
        return [{"word": w, "place": p, "sales": -n} for n, _, w, p in sorted(new)]

    def _start_over(self, why: str) -> None:
        self._turn += 1
        if self.db.setting("price_lessons")["weights"]:
            self._note({"what": "reset", "why": why}, {})

    def _note(self, entry: dict, weights: dict) -> None:
        now = self.db.setting("price_lessons")
        self.db.set_setting("price_lessons", {"weights": weights, "log": [{"at": now_iso(), **entry}, *now["log"]][:60]})
        self.advisor.learn(weights)

    def forget(self) -> None:
        """Back to the estimates the app came with. It learns again with the next report you add."""
        self._start_over("you started over")

    async def learn(self) -> dict | None:
        """One lesson, from all the reports it may learn from."""
        stats = await asyncio.to_thread(self.scores.sales)
        if not stats or not stats.keywords:
            return None
        self.doing = True
        try:
            before, turn = self.db.setting("price_lessons")["weights"], self._turn
            res = await asyncio.to_thread(lambda: in_worker(lessons.study, self._rows(), self.scores.sales(), self.advisor.usual(), before))
            if self._turn != turn:  # you took something away meanwhile: the next turn learns without it
                return None
            new = res.pop("lessons")
            if res["what"] != "wait" or before:
                self._note(res, new)
            return res
        finally:
            self.doing = False

    async def loop(self) -> None:
        self._loop = asyncio.get_running_loop()
        await asyncio.sleep(60)  # let the app start first
        while True:
            try:
                await asyncio.to_thread(self.check)  # reports added before there were sales figures
            except Exception as e:  # noqa: BLE001 - tried again with the next report
                log.warning("sales reports, check: %s: %s", type(e).__name__, e)
            await self._new.wait()
            await asyncio.sleep(2)  # several reports in a row are one lesson
            while self.busy():
                await asyncio.sleep(10)
            self._new.clear()
            try:
                await self.learn()
            except Exception as e:  # noqa: BLE001 - tried again with the next report
                log.warning("sales reports, lesson: %s: %s", type(e).__name__, e)

    # ---------------------------------------------------------------- the daily reminder
    def newest(self, ahead: timedelta = timedelta(0)) -> date:
        """The day the latest report is about. It comes out at the time you set and covers the day before."""
        now = here() + ahead
        return now.date() - timedelta(days=1 if now.time() >= time.fromisoformat(self.db.setting("report_reminder")["time"]) else 2)

    def missing(self) -> list[str]:
        """The days of the last week whose sales are still to be pasted, the oldest first. Before your first report only the latest one."""
        last = [(self.newest() - timedelta(days=n)).isoformat() for n in range(7)]
        first = self.db.one("SELECT MIN(day) d FROM reports WHERE source != ?", (OWN,))["d"] or last[0]
        have = {r["day"] for r in self.db.q("SELECT DISTINCT day FROM reports WHERE day>=? AND source != ?", (last[-1], OWN))}
        return sorted({d for d in last if d >= first} - have - set(self.db.setting("report_reminder_state")["skipped"]))

    def _likely_day(self) -> str:
        """The day of a report that doesn't say it: the latest one you still have to paste. With all of them here it is the next one,
        come out early, if that is due within hours, and else more of the last one."""
        return (self.missing() or [self.newest(EARLY).isoformat()])[-1]

    def _known(self, sales: list[dict]) -> dict | None:
        """The day that holds most of these sales already: {"day", "sales"}. The same list is easily pasted twice."""
        top = {s["domain"]: s["price"] for s in sorted(sales, key=lambda s: -s["price"])[:MOST]}
        same = Counter(r["day"] for r in self.db.q("SELECT r.day, s.domain, s.price FROM report_sales s JOIN reports r ON r.id=s.report "
                                                   f"WHERE r.source != ? AND s.domain IN ({','.join('?' * len(top))})", (OWN, *top)) if r["price"] == top[r["domain"]])
        day, n = max(same.items(), key=lambda x: (x[1], x[0]), default=("", 0))
        return {"day": day, "sales": n} if n * 2 >= max(2, len(top)) else None

    def usual(self) -> str:
        """Where your reports come from: the source of the last one you added."""
        return (self.db.one("SELECT source FROM reports WHERE source NOT IN ('', ?) ORDER BY at DESC, id DESC LIMIT 1", (OWN,)) or {}).get("source") or USUAL_SOURCE

    def wanted(self) -> dict:
        """What the menu and the start page remind you of. latest: the newest report, when it is one of them."""
        days, newest = self.missing() if self.db.setting("report_reminder")["on"] else [], self.newest().isoformat()
        return {"days": days, "latest": newest if newest in days else "", "source": self.usual()}

    def remind_at(self, on: bool, at: str) -> None:
        self.db.set_setting("report_reminder", {"on": on, "time": f"{time.fromisoformat(at):%H:%M}"})

    def skip(self, day: str, on: bool = True) -> None:
        """There is no report for this day, or you don't want it: it is not asked for any more."""
        state, day = self.db.setting("report_reminder_state"), date.fromisoformat(day).isoformat()
        self.db.set_setting("report_reminder_state", {**state, "skipped": sorted({*state["skipped"], day} if on else {*state["skipped"]} - {day})[-30:]})

    def _can_send(self) -> bool:
        return bool(self.notifier and self.notifier.configured())

    def message(self) -> tuple[str, str]:
        *older, day = self.missing()
        source = self.usual()
        page = PAGES.get(source.lower())
        lines = [f"The report should be out now: {page}" if page else "The report should be out now.",
                 "Copy its table and paste it in DropCatch under Research, Sales reports."]
        if older:
            lines += ["", f"Also still to paste: {', '.join(map(_said, older))}."]
        return f"Paste {source}'s sales for {_said(day)}", "\n".join([*lines, "", "The time and the switch for this reminder are on that page."])

    async def remind(self) -> bool:
        """One message for each report, once it should be out, unless its sales are here already."""
        state, day = self.db.setting("report_reminder_state"), self.wanted()["latest"] if self._can_send() else ""
        if day <= state["sent"]:
            return False
        self.db.set_setting("report_reminder_state", {**state, "sent": day})
        await self.notifier.send("report", *self.message())
        return True

    async def reminders(self) -> None:
        await asyncio.sleep(75)
        while True:
            try:
                await self.remind()
            except Exception:  # noqa: BLE001 - the menu and the start page show it too
                log.exception("the reminder of a sales report failed")
            await asyncio.sleep(20)

    # ---------------------------------------------------------------- for the page
    def preview(self, text: str, own: bool = False) -> dict:
        """What would be kept of a text; nothing is saved."""
        got, most, double = read(text, typed=own), OWN_MOST if own else MOST, []
        if own:
            day, got["day"] = here().date().isoformat(), None  # what one sale's date is says nothing about the others
            have = self._here([s["domain"] for s in got["sales"]], True)
            for s in got["sales"]:
                if x := next((x for x in have[s["domain"]] if self._same({**s, "day": s["day"] or day}, x)), None):
                    double.append({k: x[k] for k in ("domain", "price", "day", "source")})
        by: dict[str, list] = defaultdict(list)
        for s in got["sales"]:
            by[s["day"] or got["day"] or ""].append(s)
        days = [{"day": d or None, "sales": len(v), "kept": min(most, len(v)), "low": min(s["price"] for s in v), "high": max(s["price"] for s in v)}
                for d, v in sorted(by.items())]
        source, known = OWN if own else got["source"] or self.usual(), None if own else self._known(got["sales"])
        return {"day": got["day"] or (known["day"] if known else day if own else self._likely_day()), "dated": all(s["day"] for s in got["sales"]) if own else bool(got["day"]), "known": known, "source": source, "days": days,
                "found": len(got["sales"]), "auctions": sum(s["auction"] for s in got["sales"]), "most": most, "double": double,
                "first": sorted(({k: s[k] for k in ("domain", "price")} for s in got["sales"]), key=lambda s: -s["price"])[:12],
                "learns": self.learns(source), "note": ASK_FIRST.get(source.lower())}

    def _sums(self) -> tuple[list[dict], dict]:
        """Every report with its marks, and all of them together. Worked out again only when a sale came, went or got its estimate."""
        now = tuple(self.db.one("SELECT COUNT(*) n, TOTAL(price) p, TOTAL(est) e, TOTAL(auction) a, TOTAL(report) r FROM report_sales").values()) \
            + tuple(self.db.one("SELECT COUNT(*) n, MAX(id) m, MAX(at) a FROM reports").values())
        if self._summed and self._summed[0] == now:
            return self._summed[1]
        rows: dict[int, list] = defaultdict(list)
        for r in self.db.q("SELECT report, domain, price, auction, est, low, high FROM report_sales"):
            rows[r["report"]].append(r)
        out, once = [], {}
        for r in self.db.q("SELECT id, day, source, at FROM reports ORDER BY day DESC, source"):
            v = rows.get(r["id"], [])
            once.update(((x["domain"], x["price"]), x) for x in v)
            out.append({**r, "sales": len(v), "high": max((x["price"] for x in v), default=None), "low": min((x["price"] for x in v), default=None),
                        "top": max(v, key=lambda x: x["price"])["domain"] if v else None, **self.marks(v)})
        self._summed = now, (out, self.marks(list(once.values())) | {"sales": len(once), "days": len({r["day"] for r in out})})
        return self._summed[1]

    def state(self) -> dict:
        each, total = self._sums()
        learns = {s: self.learns(s) for s in {r["source"] for r in each}}
        out = [{**r, "learns": learns[r["source"]]} for r in each]
        names = {r["source"].lower(): r["source"] for r in out}
        taught = self.db.setting("price_lessons")
        days = {r["day"] for r in out if r["learns"]}
        return {"reports": out, "total": total,
                "missing": self.missing(), "reminder": {**self.db.setting("report_reminder"), "sends": self._can_send()}, "doing": self.doing,
                "ask": ASK_FIRST, "own": OWN, "allowed": self.db.setting("report_sources"), "usual": self.usual(),
                "sources": [{"name": n, "learns": self.learns(n), "note": ASK_FIRST.get(k)} for k, n in sorted(names.items())],
                "words": self._words(), "stats": bool(self.scores.sales().keywords), "need": {"days": lessons.DAYS, "sales": lessons.SALES}, "learn_days": len(days),
                "lessons": [{"text": lessons.words(k), "share": round(math.exp(v) - 1, 3)} for k, v in
                            sorted(taught["weights"].items(), key=lambda x: -abs(x[1]))], "log": taught["log"][:20]}

    def sales(self, rid: int) -> dict | None:
        r = self.db.one("SELECT id, day, source, at FROM reports WHERE id=?", (rid,))
        if not r:
            return None
        rows = self.db.q("SELECT domain, price, auction, est, low, high FROM report_sales WHERE report=? ORDER BY price DESC, domain", (rid,))
        shown = [{**x, **{k: nice(x[k]) if x[k] else x[k] for k in ("est", "low", "high")}} for x in rows]
        return {**r, "sales": shown, **self.marks(rows), "learns": self.learns(r["source"])}
