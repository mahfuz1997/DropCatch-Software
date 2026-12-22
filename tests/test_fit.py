"""The company, brand and buyer-demand parameters (fourth catalogue)."""
import subprocess
import sys

from dropcatch.scoring import fit
from dropcatch.scoring.engine import score_domain
from dropcatch.scoring.factors import FACTORS


def hits(domain, **kw):
    s = score_domain(domain, **kw)
    return s, {r["id"]: r for r in s.factors}


def test_every_catalogue_entry_has_a_rule_and_runs_without_errors():
    assert len(fit.CATALOGUE) == 333
    names = ["harborcapital.com", "lantern.com", "zentora.com", "dentalroofing.com", "kivo.com", "smartai.ai", "art.fun",
             "health.org", "blue-river.net", "24hourgym.com", "b2bsales.io", "wxyz.com", "thebestshoes.xyz", "x-zorbo.com",
             "88.com", "medicareplans.com", "peptidelab.com", "xn--mnchen-3ya.com", "a.com", "0-0.com"]
    for d in names:
        broken = [(r["id"], r["note"]) for r in score_domain(d).factors if str(r["note"]).startswith("error")]
        assert not broken, (d, broken)
    for rid in fit.CATALOGUE:
        assert rid in fit._family(rid.split("_")[0])[0], rid


def test_looking_rules_up_by_word_misses_nothing():
    from dropcatch.scoring.engine import context
    rows = [(i, f, 1.0) for i, f in enumerate(FACTORS) if f.id in fit.CATALOGUE]
    fast, slow = fit.plan(rows), []
    for name, always, by_word in fast:
        slow.append((name, always + list({e[0]: e for es in by_word.values() for e in es}.values()), {}))
    for d in ("harborcapital.com", "rootcanaldentist.com", "bluewolfcoffee.com", "smart-pet-store.com", "goldpay.com",
              "bakerydaily.org", "24hourplumber.com", "medicarehelpers.com", "lanternfoundation.org", "peptideshop.com"):
        c = context(d)
        assert fit.run(c, fast) == fit.run(c, slow), d


def test_meaning_company_and_invented_names_are_recognised():
    s, h = hits("harborcapital.com")
    assert h["mean_image_business_head"]["points"] > 0 and s.pillars["fit"]["points"] > 0
    assert hits("lantern.com")[1]["corp_uncommon_real_word"]["points"] > 0
    assert hits("dentalroofing.com")[0].pillars["demand"]["points"] > 0
    off = {i: False for i in fit.CATALOGUE}
    for d in ("harborcapital.com", "lantern.com", "truevault.com"):
        assert score_domain(d).score > score_domain(d, enabled=off).score, d
    assert "fit" not in score_domain("88.com").pillars  # number names are valued on their pattern alone


def test_the_same_idea_counts_once():
    s, h = hits("lantern.com")
    twins = {f.id: f.twin for f in FACTORS if f.twin}
    for group in set(twins.values()) - {"sector"}:
        gains = [r for i, r in h.items() if twins.get(i) == group and r["points"] > 0]
        assert len(gains) <= 1, (group, [r["id"] for r in gains])
    assert any("already counted" in r["note"] for r in h.values())


def test_weak_extensions_and_grim_words_get_less():
    off = {i: False for i in fit.CATALOGUE}
    gain = lambda d: score_domain(d).score - score_domain(d, enabled=off).score  # noqa: E731
    assert gain("truevault.com") > gain("truevault.xyz")
    assert gain("fuckdog.com") <= 0
    assert score_domain("bestrealtors.com").pillars["risk"]["points"] < 0  # Realtor is a trademark


def test_starting_the_app_does_not_load_the_rule_tables():
    code = "import sys, dropcatch.scoring; print([m for m in sys.modules if m.startswith('dropcatch.scoring.fit.')])"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip() == "[]"
