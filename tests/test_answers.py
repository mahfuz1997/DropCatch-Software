"""What the pages get: the same text as before, made in pieces, and only as much as they show."""
from __future__ import annotations

import json
import random
from datetime import timedelta
from decimal import Decimal

from test_web import client, login  # noqa: F401 - client is a fixture

from dropcatch import aside
from dropcatch.clock import utcnow


def plain(x) -> str:
    return json.dumps(x, separators=(",", ":"), default=str)


def test_text_made_in_pieces_is_the_same_text():
    rnd = random.Random(7)

    def thing(deep=0):
        kind = rnd.randint(0, 9 if deep < 4 else 5)
        if kind == 6:
            return [thing(deep + 1) for _ in range(rnd.choice((0, 1, 3, 50, 51, 120) if deep < 2 else (0, 2)))]
        if kind >= 7:
            return {rnd.choice(("a", "é", 'q"', "rows", "\n", "")) + str(i): thing(deep + 1) for i in range(rnd.randint(0, 6))}
        return rnd.choice((None, True, False, 1, -2.5, 1e20, "x", "é\u2028\\\"", "", utcnow(), Decimal("1.5"), (1, "a"), {1: "one"}, float("inf")))
    for _ in range(300):
        x = {"rows": thing(), "more": thing()}
        assert aside.to_json(x) == plain(x)
    long = [{"n": i, "in": [i] * 3} for i in range(1001)]
    for x in (long, {"rows": long, "n": 1}, [], {}, "x", None, {"a": {"b": {"rows": long}}}, {1: long}, [long, long]):
        assert aside.to_json(x) == plain(x)


def window(db, name, start, status, n=0):
    now = utcnow()
    sid = db.x("INSERT INTO schedules(domain, start_at, end_at, interval_ms, registrar, status) VALUES (?,?,?,500,'dryrun',?)",
               (name, (now + timedelta(hours=start)).isoformat(), (now + timedelta(hours=start + 1)).isoformat(), status))
    for _ in range(n):
        db.log_attempt("schedule", sid, name, "dryrun", "taken")


def test_windows_to_come_first_then_the_last_ones_that_are_over(client):  # noqa: F811
    login(client)
    db = client.app.state.svc.db
    for i in range(205):
        window(db, f"old{i}.com", -1000 + i, ("missed", "caught", "practiced")[i % 3], n=i % 2)
    window(db, "later.com", 30, "queued")
    window(db, "soon.com", 3, "queued", n=2)
    window(db, "held.com", 9, "paused")
    rows = client.get("/api/schedules").json()
    assert [r["domain"] for r in rows[:4]] == ["soon.com", "held.com", "later.com", "old204.com"]
    assert len(rows) == 203 and rows[-1]["domain"] == "old5.com" and rows[0]["attempts"] == 2
    assert [r["domain"] for r in client.get("/api/schedules?older=true").json()] == [f"old{i}.com" for i in (4, 3, 2, 1, 0)]
    db.fold()
    assert client.get("/api/schedules").json() == rows  # added up or not
    s = client.get("/api/summary").json()["schedules"]
    assert (s["queued"], s["paused"], s["missed"], s["caught"], s["practiced"]) == (2, 1, 69, 68, 68)


def test_search_finds_the_best_scored_names_first(client):  # noqa: F811
    login(client)
    db = client.app.state.svc.db
    db.many("INSERT INTO domain_scores(domain, score, grade, scored_at) VALUES (?,?,'B','')", [(f"solar{i:03d}.com", i % 90) for i in range(300)])
    db.x("INSERT INTO domain_scores(domain, score, grade, scored_at) VALUES ('mysolar.com', 99, 'A', '')")
    db.x("INSERT INTO watches(domain, registrar) VALUES ('solarwatch.net', 'dryrun')")
    got = client.get("/api/search?q=solar").json()
    assert got[0]["domain"] == "solarwatch.net"  # yours come first
    assert len(got) == 12 and {g["score"] for g in got[1:]} <= {89, 88, 87, 86}
    assert [g["domain"] for g in client.get("/api/search?q=ysol").json()] == ["mysolar.com"]
    assert client.get("/api/search?q=solar123.com").json()[0]["domain"] == "solar123.com"


def test_settings_say_what_was_tidied(client):  # noqa: F811
    login(client)
    svc = client.app.state.svc
    assert client.get("/api/backup").json()["tidied"] == {}
    svc.db.x("INSERT INTO domain_scores(domain, score, grade, scored_at) VALUES ('old.com', 70, 'B', '2020-01-01T00:00:00+00:00')")
    svc.tidy.tidy()
    said = client.get("/api/backup").json()["tidied"]
    assert said["day"] == utcnow().date().isoformat() and (said["packed"], said["forgotten"]) == (0, 1)
