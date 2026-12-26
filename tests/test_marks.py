"""A list of names is scored fast because most rules aren't asked at all: their marks say when they have nothing to say.
So the marks must be right, and every short cut must find what the long way finds."""
import itertools
import random

import pytest

from dropcatch.scoring import engine, fit, investor, proper
from dropcatch.scoring import text as T
from dropcatch.scoring.engine import FACTORS, Settings, context, score_both, score_domain
from dropcatch.scoring.sales import SalesStats

PLAIN = """carinsurance dallasroofing kuvora 4821 88 xqzvkw goo mortgagerates googlepay solar bestbuycars blue-river 24hourgym b2bsales wxyz
kivo smartai thebestshoes x-zorbo medicareplans peptidelab a 0-0 lantern harborcapital sexshop fuckdog thecoffeecompany mydentistnow
getfit insurace gooogle carinsuranceonline newyorkplumber haus autohaus casa zentora lumivex brightly shopify2 crypto777 jinfu haoren
paypal-login abcdefghijk mmmm noon level racecar runnersclub kidsbooks greenenergyfund tokyo ilovepizza startupvisa plumbing drinkwine
xn--mnchen-3ya expertsexchange speedofart tiktokshop robloxhub bankofdallas goldring trafficlawyer""".split()
WORDS = {w: {"start": [50, 3000], "end": [50, 3000], "exact": [5, 9000]} for w in ("car", "insurance", "dallas", "solar", "coffee", "gold", "bank")}
SALES = SalesStats(WORDS, {})
ENDINGS = ("com", "net", "org", "ai", "io", "co", "xyz", "shop", "tv", "app", "de", "co.uk")
MARKED = [f for f in FACTORS if f.on is not None or f.inside is not None]


def words_of(f) -> list[str]:
    got = f.on if f.on is not None else f.inside
    return sorted(got() if callable(got) else got)


@pytest.fixture(scope="module")
def names() -> list:
    """Names of every kind, and for each rule some with its own words: alone, among others, in the plural and misspelt."""
    pick, out = random.Random(7), [f"{s}.{t}" for s, t in zip(PLAIN, itertools.cycle(ENDINGS))] + [f"{s}.com" for s in PLAIN]
    for f in MARKED:
        for w in pick.sample(got := words_of(f), min(3, len(got))):
            out += [f"{x}.com" for x in (w, f"the{w}", f"{w}shop", f"{w}s", f"q{w}zu", w[:-1], f"{w[:1]}{w}", f"best-{w}") if proper(f"{x}.com")]
    return [context(d, sales=SALES) for d in dict.fromkeys(out)]


def test_a_rule_that_is_not_asked_has_nothing_to_say(names):
    asked = {f.id: 0 for f in MARKED}
    everything = engine.Rules([(at, f) for at, f in enumerate(FACTORS) if f.fn])
    for c in names:
        run = {row[1].id for row in everything.of(engine._clues(c))}
        for f in FACTORS:
            if f.fn and (f.kinds is not None and c.kind not in f.kinds or f.id in asked and f.id not in run):
                assert f.fn(c) is None, f"{f.id} {c.domain}"
            elif f.id in asked:
                asked[f.id] += f.fn(c) is not None
    assert sum(n > 0 for n in asked.values()) > len(asked) * 0.7  # or the names above would prove little


def test_rules_about_the_extension_say_the_same_of_every_name():
    same = [f for f in FACTORS if f.same]
    assert len(same) > 10
    for t in ENDINGS:
        first = context(f"lantern.{t}", sales=SALES)
        for s in ("carinsurance", "xqzvkw", "4821", "blue-river", "b2bsales"):
            c = context(f"{s}.{t}", sales=SALES)
            assert [f.fn(c) for f in same] == [f.fn(first) for f in same], c.domain


def test_the_quick_answer_is_right(names):
    quick = [f for f in FACTORS if f.quick]
    assert quick
    for c, f in itertools.product(names, quick):
        assert bool(f.quick(c)) == (f.fn(c) is not None), f"{f.id} {c.domain}"


def test_lists_show_what_the_page_of_a_name_shows(names):
    w, en = Settings(), Settings()
    for c in names[::3]:
        full, plain = score_domain(c.domain, sales=SALES), score_domain(c.domain)
        short, own, com, _ = score_both(c.domain, w, None, None, en, SALES)
        assert (short.score, short.grade, short.type, short.words, short.verdict) == (full.score, full.grade, full.type, full.words, full.verdict), c.domain
        assert (own, com) == (plain.score, score_domain(f"{proper(c.domain).rsplit(f'.{c.tld}', 1)[0]}.com").score), c.domain


def test_brand_rules_left_out_for_a_kind_of_name_say_nothing(names):
    rows = [(at, f, 1.0) for at, f in enumerate(FACTORS) if f.id in fit.CATALOGUE]
    plans: dict = {}
    for c in names:
        key = c.kind, len(c.words)
        if key not in plans:
            fitting = [r for r in rows if c.kind in r[1].kinds]
            plans[key] = fit.plan(fitting), fit.plan(fitting, *key)
        every, few = plans[key]
        assert fit.run(c, few) == fit.run(c, every), c.domain
    assert sum(len(x[1]) for x in plans["mixed", 1][1]) < sum(len(x[1]) for x in plans["mixed", 1][0]) / 2


def test_brand_rules_that_look_at_the_extension_are_known(names):
    rows = [(at, f, 1.0) for at, f in enumerate(FACTORS) if f.id in fit.CATALOGUE]
    plan, seen = fit.plan(rows), set()
    for c in names[::2]:
        said = {}
        for t in ("com", "net", "org", "ai", "xyz", "tv", "app", "shop"):
            for r in fit.run(context(f"{c.sld}.{t}"), plan):
                said.setdefault(r[1].id, []).append(r[2])
        seen |= {i for i, got in said.items() if len(got) != 8 or len(set(got)) > 1}
    assert len(seen) > 8 and seen <= fit.BY_EXTENSION


def test_one_slip_away():
    pick, words = random.Random(3), [w for w, z in T.english().items() if z >= 4.6 and 4 <= len(w) <= 9]
    slips = T.Slips(T.Slips.tables(words))
    names = [x for w in pick.sample(words, 150) for i in (pick.randrange(1, len(w)),)
             for x in (w, w[:i] + w[i + 1:], w[:i] + "q" + w[i:], w[:i] + "x" + w[i + 1:], w[:i - 1] + w[i] + w[i - 1] + w[i + 1:], w[::-1])]
    found = 0
    for s in names:
        want = {w for w in words if w != s and T.edit_distance_le1(s, w)}
        assert set(slips.of(s)) == want, s
        found += bool(want)
    assert found > 300


def test_pinyin_is_not_ruled_out_by_mistake():
    from dropcatch.scoring import investor_lists as I
    for a, b in itertools.product(I.PINYIN, repeat=2):
        assert not investor._NEVER_PINYIN.search(a + b), a + b
    assert investor._pinyin_parse("jinfu") == ["jin", "fu"] and investor._pinyin_parse("lantern") is None


def test_sounds_that_stand_alone():
    from dropcatch.scoring.fit import sound
    known = [t for k, w in sound.sound_index().items() if 4 <= len(t := k.split()) <= 8 and T.zipf(w) >= 3]
    by_len: dict = {}
    for t in known:
        by_len.setdefault(len(t), []).append(t)
    said = set()
    for w in ("kuvora", "lantern", "zentora", "banter", "lumivex", "castel", "morgage", "bracket", "vintro", "salary", "plinder"):
        t = [sound.BASE[p] for p in sound.phones(w)]
        if 4 <= len(t) <= 8:
            want = not any(sum(a != b for a, b in zip(t, k)) == 1 for k in by_len[len(t)])
            assert sound.alone(t) == want, t
            said.add(want)
    assert said == {True, False}


def test_invented_names_are_taken_apart_the_same_way():
    """The long way, for each search in coined.py that stops early."""
    from dropcatch.scoring.fit import coined as K
    for starts, cut in ((K.PRE, lambda w: w[:-1]), (K.SUF, lambda w: w[1:])):
        assert all(cut(w) in starts for w in starts if len(w) > 3)

    def root(s):
        for n in range(len(s) - 1, 3, -1):
            hits = [(s[i:i + n], i) for i in range(len(s) - n + 1) if s[i:i + n] in K.COM]
            if hits:
                return max(hits, key=lambda h: (T.zipf(h[0]), -h[1]))

    def blend(s):
        got = [(K.PRE[s[:a]], K.SUF[s[a:]], a) for a in range(3, len(s) - 2) if s[:a] in K.PRE and s[a:] in K.SUF and s[a:] not in K.GRAM]
        got = [(one[0], two[0], a, min(one[1], two[1])) for one, two, a in got if one[0] != two[0]]
        return max(got, key=lambda g: (g[3], -g[2])) if got else None
    pick = random.Random(5)
    words = [w for w, z in T.english().items() if z >= 4 and 4 <= len(w) <= 7]
    names = {w[:pick.randint(3, len(w))] + v[-pick.randint(3, len(v)):] for w, v in zip(pick.sample(words, 400), pick.sample(words, 400))} | {"kuvora", "lumivex", "zentora"}
    for s in sorted(names):
        assert K.root(s) == root(s), s
        got = K.blend(s)
        assert (got and (got[0], got[1], got[3], got[5])) == blend(s), s
    vowel = lambda s, i: s[i] in "aeiou" or s[i] == "y" and i > 0 and s[i - 1] not in "aeiou" and s[i + 1:i + 2] not in tuple("aeiou")  # noqa: E731
    for s in (*names, "yoyo", "rhythm", "kyrie", "syzygy", "by", "y", "ayy", "x-y7a"):
        assert K.cv(s) == "".join("V" if vowel(s, i) else "C" for i in range(len(s))), s
    near = {x for v in K.IDX.values() for x in v}
    for s in ("kuvora", "zentor", "lantor", "xqvora", "wuqiby", "mazda", "ivorya", "bluzet"):
        assert K.lonely(s) == (not any(K.letters_apart(s, w) <= 2 for w in near)), s


def test_the_plain_form_of_a_name():
    for d, want in {"Name.com": "name.com", " www.name.com ": "name.com", "https://name.co.uk/page?x=1": "name.co.uk", "name.com.": "name.com",
                    "www.com": "www.com", "xn--mnchen-3ya.de": "xn--mnchen-3ya.de", "a-b.xn--p1ai": "a-b.xn--p1ai", "-name.com": "", "name-.com": "",
                    "na me.com": "", "a.b.com": "", "name": "", ".com": "", "": "", "na_me.com": "", "name.c0m": "", "x" * 64 + ".com": ""}.items():
        assert proper(d) == want, d


def test_what_is_said_never_depends_on_chance():
    """Python orders a set differently at every start: a note that names one of several words must always name the same one."""
    said = {f["id"]: f["note"] for d in ("aquaticolympicswalt.xyz", "bankverifylogin.com", "universitycollege.com") for f in score_domain(d).factors}
    assert said["leg_charity_emblem"] == "'olympics' is a protected name"  # not 'olympic' now and then
    assert said["leg_generic_phish_finance"] == "'bank' + 'verify': looks like phishing"
    assert said["leg_credential_claim"] == "'university' needs approval to use in a name"
