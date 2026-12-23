"""Extension counts for every drop day, catching dropping names by itself, what became of the rest, closeout price alerts."""
from datetime import datetime, timedelta, timezone

import pytest
from test_droplists import service

from dropcatch.clock import utcnow
from dropcatch.dnscount import QUICK_TLDS, quick_rows
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.pricedrops import CloseoutAlerts, timetable
from dropcatch.results import Results
from dropcatch.tldcount import carry, spread

T0 = datetime(2026, 12, 23, 17, 35, tzinfo=timezone.utc)


# ------------------------------------------------------------------ counting other extensions
def test_every_drop_day_gets_its_turn():
    rows = [{"domain": f"{d}{i}.com", "drop_day": d, "score": 90 - i} for d in "ab" for i in range(3)] + [{"domain": "x.com", "score": 99, "drop_day": "a", "tlds": 2}]
    assert [r["domain"] for r in spread(rows)][:4] == ["a0.com", "b0.com", "a1.com", "b1.com"]
    assert "x.com" not in [r["domain"] for r in spread(rows)]
    rows[-1]["quick"] = True  # a quick count can still become an exact one
    assert spread(rows)[0]["domain"] == "x.com"


def test_yesterdays_counts_are_kept():
    rows = [{"domain": "a.com"}, {"domain": "b.com"}, {"domain": "c.com", "tlds": 7}]
    carry([{"domain": "a.com", "tlds": 0, "tld_list": []}, {"domain": "b.com"}, {"domain": "c.com", "tlds": 1}], rows)
    assert rows == [{"domain": "a.com", "tlds": 0, "tld_list": []}, {"domain": "b.com"}, {"domain": "c.com", "tlds": 7}]


async def test_quick_count_without_enough_answers_is_no_count(monkeypatch):
    from dropcatch import dnscount

    async def ask(client, name):
        if name.startswith("zq") or name.startswith("free"):
            return False
        return None if name.startswith("mute") else name.endswith((".net", ".io"))
    monkeypatch.setattr(dnscount, "_ask", ask)
    rows = [{"domain": "used.com"}, {"domain": "mute.com"}, {"domain": "free.com"}, {"domain": "has.com", "tlds": 4}]
    assert await quick_rows(object(), rows) == 3
    assert rows[0]["tlds"] == 2 and rows[0]["all_list"] == ["net", "io"] and rows[0]["quick"] and rows[0]["all_of"] == len(QUICK_TLDS)
    assert "tlds" not in rows[1] and rows[2]["tlds"] == 0 and rows[3] == {"domain": "has.com", "tlds": 4}


# ------------------------------------------------------------------ catching dropping names
def drops(db, **cfg):
    svc, _, reg = service(db, {})
    svc.scores.save_settings(min_score=80)
    svc.save_config({"buy_dropping": True, "registrar": "a", **cfg})
    day = (utcnow() + timedelta(days=1)).date().isoformat()
    later = (utcnow() + timedelta(days=2)).date().isoformat()

    def row(d, score=90, tlds=1, **k):
        return {"domain": d, "score": score, "tlds": tlds, "kind": "expiring", "drop_day": day, "status": "pending_delete", **k}
    return svc, row, later


async def test_only_the_best_wanted_names_of_the_next_drop(db):
    svc, row, later = drops(db)
    svc.watcher.add(["mine.com"], 5, "a", mode="notify")
    rows = [row("goodname.com"), row("unused.com", tlds=0), row("uncounted.com", tlds=None), row("low.com", 79), row("mine.com"),
            row("later.com", drop_day=later), row("renewed.com", status="taken"), row("pornserver.com")]
    assert (await svc._act(rows, svc.config()))[1] == 1
    w = {x["domain"]: x for x in db.q("SELECT * FROM watches")}
    assert set(w) == {"mine.com", "goodname.com"} and w["mine.com"]["mode"] == "notify"
    assert w["goodname.com"]["mode"] == "auto" and w["goodname.com"]["auto_window"] and w["goodname.com"]["min_score"] == 80
    note = {r["domain"]: r.get("note") for r in rows}
    assert "other extensions" in note["unused.com"] and "no count" in note["uncounted.com"] and "never-buy" in note["pornserver.com"]


async def test_the_daily_number_holds_over_several_runs(db):
    svc, row, _ = drops(db, buy_a_day=2, buy_tlds=0)
    assert (await svc._act([row(f"name{c}.com", 90 + i, 0) for i, c in enumerate("abc")], svc.config()))[1] == 2
    assert {x["domain"] for x in db.q("SELECT domain FROM watches")} == {"nameb.com", "namec.com"}  # the two best
    assert (await svc._act([row("another.com", 99)], svc.config()))[1] == 0  # Run now again on the same day


async def test_off_by_default_and_switching_off_stops_the_buying(db):
    svc, row, _ = drops(db)
    await svc._act([row("goodname.com")], svc.config())
    svc.watcher.add(["byhand.com"], 5, "a", mode="auto")
    for d in ("goodname.com", "byhand.com"):
        svc.watcher.scheduler.add(d, utcnow(), utcnow() + timedelta(hours=1), 500, "a", source="watch")
    svc.save_config({"buy_dropping": False})
    assert {x["domain"]: x["mode"] for x in db.q("SELECT * FROM watches")} == {"goodname.com": "notify", "byhand.com": "auto"}
    assert [x["domain"] for x in db.q("SELECT domain FROM schedules")] == ["byhand.com"]
    svc2, _, _ = service(db, {})
    db.set_setting("droplists", {})
    assert svc2.config()["buy_dropping"] is False


# ------------------------------------------------------------------ what became of the others
class Rdap:
    state = None

    async def lookup_any(self, d):
        return self.state


class Scores:
    def settings(self):
        return {"min_score": 85}


class Times:
    def moment(self, day, place):
        return datetime.fromisoformat(day).replace(hour=12, tzinfo=timezone.utc) + timedelta(seconds=place)


async def test_looked_up_the_day_after_and_again_in_three_weeks(db):
    res = Results(db, Rdap(), Scores())
    res.times = Times()
    day = (utcnow() - timedelta(days=2)).date().isoformat()
    assert res.note_skipped([{"domain": "goodname.com", "score": 86, "status": "pending_delete", "drop_day": day, "drop_order": 90, "tlds": 1}]) == 1
    row = db.one("SELECT * FROM outcomes")
    assert row["check_at"] < row["final_at"] and row["tlds"] == 1
    db.x("UPDATE outcomes SET check_at=?", ((utcnow() - timedelta(minutes=1)).isoformat(),))
    drop = Times().moment(day, 90)
    res.rdap.state = DomainState("goodname.com", Stage.ACTIVE, registered=drop + timedelta(seconds=2), registrar="DropCatch.com", nameservers=["ns1.afternic.com"])
    await res.run()
    assert db.one("SELECT * FROM outcomes")["check_at"] == row["final_at"]  # still to come: is it for sale by then?
    rep = res.report()
    band = next(b for b in rep["bands"] if b["from"] == 85)
    assert (band["checked"], band["taken"], band["at_drop"], band["timed"]) == (1, 1, 1, 1)
    assert rep["followed"][0]["after"] == 2 and rep["use"][1]["taken"] == 1
    assert rep["accuracy"]["names"] == 0  # only names you raced for measure the expected times
    db.x("UPDATE outcomes SET final_at=?, check_at=?", ((utcnow() - timedelta(minutes=1)).isoformat(),) * 2)
    await res.run()
    assert db.one("SELECT * FROM outcomes")["check_at"] is None


# ------------------------------------------------------------------ closeout price alerts
def test_price_steps():
    gd = timetable("godaddy", "$30", "2026-12-23T17:35:00Z")
    assert [(p, a.day, b.day) for p, a, b in gd] == [(30, 22, 23), (11, 23, 24), (5, 24, 25)]
    assert [(p, a.day, b.day) for p, a, b in timetable("dynadot", 30.0, "2026-12-23T17:35:00Z")] == [(30, 20, 21), (15, 21, 22), (5, 22, 23)]
    assert timetable("godaddy", "$25", "2026-12-23T17:35:00Z") == [] and timetable("dynadot", 5, None) == []


class Mail:
    def __init__(self):
        self.sent = []

    async def send(self, event, subject, body, **k):
        self.sent.append((event, subject, body))


async def test_alert_comes_just_before_the_price(db, monkeypatch):
    from dropcatch import pricedrops
    now = [T0 - timedelta(hours=5)]
    monkeypatch.setattr(pricedrops, "utcnow", lambda: now[0])
    a = CloseoutAlerts(db, Mail())
    row = {"domain": "homemary.com", "price": "$30", "ends": "2026-12-23T17:35:00Z", "link": "https://x", "score": 93}
    for bad in (30, 50, 4):
        with pytest.raises(ValueError):
            a.add("godaddy", row, bad)
    assert a.add("godaddy", row, 11)["due_at"].startswith("2026-12-23T17:35")
    assert await a.tick() == 0
    now[0] = T0 - timedelta(minutes=9)
    assert await a.tick() == 1 and await a.tick() == 0
    assert a.notifier.sent[0][1] == "homemary.com drops to $11 at 17:35 UTC" and a.list()[0]["status"] == "sent"
    a.add("godaddy", row, 5)
    now[0] = T0 + timedelta(days=9)  # the app was closed for a week
    assert await a.tick() == 0 and a.list()[0]["status"] == "ended"


async def test_a_new_list_corrects_or_closes_alerts(db, monkeypatch):
    from dropcatch import pricedrops
    monkeypatch.setattr(pricedrops, "utcnow", lambda: T0 - timedelta(hours=5))
    a = CloseoutAlerts(db, Mail())
    for d in ("kept.com", "sold.com"):
        a.add("godaddy", {"domain": d, "price": "$30", "ends": "2026-12-23T17:35:00Z"}, 5)
    a.add("dynadot", {"domain": "other.com", "price": 30.0, "ends": "2026-12-25T17:35:00Z"}, 5)
    assert a.refresh("godaddy", {"kept.com": {"price": "$11", "ends": "2026-12-24T18:00:00Z"}}) == 1
    got = {r["domain"]: r for r in a.list()}
    assert got["sold.com"]["status"] == "gone" and got["kept.com"]["due_at"].startswith("2026-12-24T18:00") and got["other.com"]["status"] == "waiting"
