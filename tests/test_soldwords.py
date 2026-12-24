"""Words that keep selling: the counts that are shipped, those of your own reports on top of them, and the bonus they give.

Every sale in here is made up."""
import gzip
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pytest

from dropcatch import salesreport
from dropcatch.advice import Advisor
from dropcatch.learning import Learning
from dropcatch.salesreport import SalesReports, own_words
from dropcatch.scoring import bulk, score_domain
from dropcatch.scoring import soldwords as W
from dropcatch.scoring.sales import SalesStats
from dropcatch.scoring.service import ScoreService

ID = "sem_proven_root"
NAMES = ["zebralamp.com", "zebrakite.com", "zebraspoon.com", "zebracarpet.com"]


def bonus(domain, sales=None):
    return next(((f["points"], f["note"]) for f in score_domain(domain, sales=sales).factors if f["id"] == ID), (0, ""))


def test_the_table_holds_counts_of_words_and_nothing_else():
    with gzip.open(W.TABLE, "rt", encoding="utf-8") as f:
        head, *rows = f.read().splitlines()
    assert len(head.split("\t")) == 2 and len(rows) > 5000
    for row in rows:
        place, word, sold, free = row.split("\t")
        assert place in W.PLACES and word.isalpha() and int(sold) != 1 and (not free or int(free) >= W.FEW), row  # no single sale, no name


def test_a_word_that_sells_more_often_than_it_expires_gets_a_bonus():
    points, note = bonus("smartlamp.com")
    assert 0 < points <= W.EACH * W.MOST and "'smart' in front" in note and "times as often" in note
    assert bonus("lamppay.com")[0] > 0 and "'pay' at the end" in bonus("lamppay.com")[1]
    assert bonus("smartpay.com")[0] == W.EACH * W.MOST  # both, and no more than that
    assert bonus("energy.com")[0] > 0 and "in front" not in bonus("energy.com")[1]
    assert bonus("lamplawyers.com")[0] > 0 and bonus("lawyers.com") == bonus("lawyer.com") == (0, "")  # alone, a plural is worth no more than its singular
    for d in ("theowl.com", "zebralamp.com", "zorvex.com", "8848.com", "xqzt.com"):  # sells no oftener than it expires, or is no such word
        assert bonus(d) == (0, "")


def test_it_never_takes_points_away():
    usual = W.usual()
    assert all(g > 0 and n >= W.LEAST and times > 1 for p in W.PLACES for g, n, times in usual.gain[p].values())
    assert len(usual.gain["first"]) > 200 and len(usual.gain["last"]) > 200
    assert usual.find(["smart"])[0][1] == "any" and [x[1] for x in usual.find(["smart", "blue", "pay"])] == ["first", "last"]


def test_counting():
    c = W.count([["solar", "home"], ["solar"], ["my", "solar", "home"], []])
    assert c["names"] == 4 and c["first"] == Counter(solar=1, my=1) and c["last"] == Counter(home=2) and c["any"] == Counter(solar=3, home=2, my=1)


def test_new_sales_add_up_and_one_can_be_left_out():
    more = W.SoldWords(W.count([["zebra", x] for x in ("lamp", "kite", "spoon", "carpet")]))
    gain, sales, times = more.gain["first"]["zebra"]
    assert "zebra" not in W.usual().gain["first"] and sales >= 4 and gain > .5 and times > 5 and more.sales == W.usual().sales + 4
    was, now = W.usual().gain["first"]["smart"], W.SoldWords({"names": -1, "first": {"smart": -1}}).gain["first"]["smart"]
    assert now[1] == was[1] - 1 and now[0] < was[0]


def test_a_word_only_your_reports_bring_in_must_stand_out_from_chance(tmp_path, monkeypatch):
    with gzip.open(tmp_path / "t.tsv.gz", "wt", encoding="utf-8") as f:
        f.write("1000\t1000\nfirst\tlamp\t13\t10\nfirst\tkite\t5\t10\n")
    monkeypatch.setattr(W, "TABLE", tmp_path / "t.tsv.gz")
    W.shipped.cache_clear(), W.usual.cache_clear()
    try:
        more = lambda n: set(W.SoldWords({"names": n, "first": Counter(kite=n)}).gain["first"])  # noqa: E731
        assert set(W.usual().gain["first"]) == {"lamp"} == more(8)  # 13 sales, where 11 are usual, may be chance
        assert more(14) == {"lamp", "kite"}
    finally:
        W.shipped.cache_clear(), W.usual.cache_clear()


# ---------------------------------------------------------------- your own reports
@pytest.fixture
def svc(db, monkeypatch):
    monkeypatch.setenv("DROPCATCH_WORKERS", "1")
    monkeypatch.setattr(salesreport, "utcnow", lambda: datetime(2027, 1, 10, 12, tzinfo=timezone.utc))
    s = ScoreService(db)
    s.sales()
    return SalesReports(db, s, Advisor(db, s))


def text(names):
    return "\n".join(f"{n} ${3000 + 10 * k:,}" for k, n in enumerate(names))


def test_your_reports_add_to_the_words(svc):
    score = lambda d="zebrapillow.com": svc.scores.score(d, save=False).score  # noqa: E731
    before = score()
    assert own_words(svc.db) is None and svc.scores.sales().sold is None
    svc.add(text(NAMES[:2]), "2027-01-04", "My list")
    assert bonus("zebrapillow.com", svc.scores.sales())[0] == 0 and svc.state()["words"] == []  # two are too few
    svc.add(text(NAMES[1:]), "2027-01-05", "My list")  # one of them is in both reports
    assert own_words(svc.db)["names"] == 4 and own_words(svc.db)["first"]["zebra"] == 4
    assert bonus("zebrapillow.com", svc.scores.sales())[0] > 1 and score() > before
    assert [(w["word"], w["place"], w["sales"] >= 4) for w in svc.state()["words"]] == [("zebra", "first", True)]  # shown on the page
    assert score("greenkite.com") == ScoreService(svc.db).score("greenkite.com", save=False).score  # every part of the app sees the same
    svc.db._sales_stats = None  # as after a restart
    assert score() > before
    for r in svc.state()["reports"]:
        svc.remove(r["id"])
    assert score() == before and svc.scores.sales().sold is None and svc.state()["words"] == []


def test_only_what_it_may_learn_from_counts(svc):
    svc.add(text(NAMES), "2027-01-04", "NameBio")
    assert own_words(svc.db) is None and svc.state()["words"] == []  # its terms ask for permission first: off until you switch it on
    svc.allow("NameBio", True)
    assert own_words(svc.db)["names"] == 4 and bonus("zebrapillow.com", svc.scores.sales())[0] > 0
    svc.allow("NameBio", False)
    assert own_words(svc.db) is None and bonus("zebrapillow.com", svc.scores.sales())[0] == 0


def test_only_the_newest_sales_count(svc, monkeypatch):
    """Daily reports are mostly auctions between investors: years of them must not push out what companies buy."""
    monkeypatch.setattr(salesreport, "NEWEST", 5)
    svc.add(text(NAMES), "2027-01-04", "My list")
    assert own_words(svc.db)["first"]["zebra"] == 4
    svc.add(text([f"lamp{w}.com" for w in ("kite", "spoon", "carpet")]), "2027-01-06", "My list")
    assert own_words(svc.db)["names"] == 5 and own_words(svc.db)["first"] == Counter(lamp=3, zebra=2)
    assert [w["word"] for w in svc.state()["words"]] == ["lamp"]
    svc.add(text(["owlkite.com", "owlspoon.com"]), "2027-01-07", "NameBio")  # may not be learned from: takes no place either
    assert own_words(svc.db)["first"] == Counter(lamp=3, zebra=2)
    svc.add(text(["zebralamp.com"]), "2027-01-08", "My list")  # sold again: it counts by its last day, once
    assert own_words(svc.db)["names"] == 5 and own_words(svc.db)["first"] == Counter(lamp=3, zebra=2)


def test_other_extensions_and_auctions_are_left_out(svc):
    svc.add(text(n.replace(".com", ".io") for n in NAMES), "2027-01-04", "My list")
    svc.add("\n".join(f"{n}\t$3,000\tGoDaddy" for n in NAMES), "2027-01-05", "My list")
    assert own_words(svc.db) is None


def test_the_worker_processes_count_them_too(svc, monkeypatch):
    svc.add(text(NAMES), "2027-01-04", "My list")
    monkeypatch.setattr(bulk, "PARALLEL_FROM", 10)
    monkeypatch.setattr(bulk, "BATCH", 40)
    monkeypatch.setenv("DROPCATCH_WORKERS", "2")
    lst = ["zebrapillow.com", *(f"zebra{w}.com" for w in ("bread", "chair", "table", "river")), *(f"lamp{i}road.com" for i in range(100))]
    rows = {r["domain"]: r["score"] for r in svc.scores.score_bulk(lst, save=False, keep=None)["rows"]}
    assert len(rows) == len(lst) and rows == {d: svc.scores.score(d, save=False).score for d in lst}
    assert rows["zebrapillow.com"] > score_domain("zebrapillow.com").score


async def test_a_name_does_not_vouch_for_itself_in_the_lessons(svc, monkeypatch):
    """The weights are learned from the names in your reports: with their own words counted, the parameter would look better than it is."""
    svc.add(text(NAMES), "2027-01-04", "My list")
    st = svc.scores.sales()
    assert st.sold is not None and st.plain().sold is None and st.plain().keywords == st.keywords
    lr, seen = Learning(svc.db, svc.scores, None, None), []
    monkeypatch.setattr(lr, "ready", lambda: True)
    monkeypatch.setattr(lr, "days", lambda source: ["2027-01-04"])
    monkeypatch.setattr(lr, "_rows", lambda: ([], []))
    monkeypatch.setattr("dropcatch.learning.in_worker", lambda work, *args: seen.append(args) or {"weights": {}, "kept": False})
    await lr.study()
    assert [x for x in seen[0] if isinstance(x, SalesStats)][0].sold is None


def test_the_tool_makes_the_same_kind_of_table(tmp_path, monkeypatch):
    (tmp_path / "sales.csv").write_text("".join(f"{n},{3000 + k},2026-01-0{k + 1}\n" for k, n in enumerate([*NAMES, "zebra.io"])), encoding="utf-8")
    (tmp_path / "expiring.txt").write_text("\n".join(f"lamp{w}.com" for w in "kite owl river stone bread chair table spoon pillow road".split()) + "\n", encoding="utf-8")
    out, tool = tmp_path / "t.tsv.gz", Path(__file__).resolve().parent.parent / "tools" / "fit_sold_words.py"
    subprocess.run([sys.executable, str(tool), "--sales", str(tmp_path / "sales.csv"), "--expiring", str(tmp_path / "expiring.txt"), "--out", str(out)], check=True)
    monkeypatch.setattr(W, "TABLE", out)
    W.shipped.cache_clear()
    try:
        t = W.shipped()
        assert (t["sales"], t["expiring"]) == (4, 10)
        assert t["first"] == {"zebra": (4, None), "lamp": (0, 10)} and t["last"] == {} and t["any"] == {"zebra": (4, None), "lamp": (0, 10)}
    finally:
        W.shipped.cache_clear()
