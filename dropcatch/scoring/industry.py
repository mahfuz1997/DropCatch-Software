"""Domain-industry parameters (59, from the December 2026 research round: docs/domain-scoring.md, sources S36-S41).

They read what the engine already has: the name string and its words, the word lists, the auction and closeout
numbers that come with a list, registry facts, imported NameBio statistics, and what the app saw on earlier days
(dropcatch/history.py). Most are small corrections; only legal vetoes are large. Any that has no data gives nothing.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from itertools import repeat

from . import industry_lists as N
from . import investor_lists as I
from . import lexdata as X
from . import lexicon as L
from . import text as T
from .factors import _TRADES, _city, _find_brand, _metric, _synergy, factor, profane
from .investor import _NEVER_PINYIN, _price
from .ready import table


def _m(c, key: str) -> float | None:
    return _metric(c, key)


def _refs(c) -> float | None:
    v = _m(c, "ref_domains")
    return v if v is not None else _m(c, "backlinks")


def _tainted(c) -> bool:
    """A profane, adult or grim word in the name: no bonus from the name-quality parameters below."""
    return bool(c.words) and (bool(profane(c)) or not L.GRIM.isdisjoint(c.words))


def _traffic(c) -> float | None:
    return _m(c, "pageviews")


# ============================================================================ drop cycle and market rejection
@factor("auc_closeout_depth", "Drop & market history", "market", "Closeout steps fallen through",
        "How many closeout price steps the name has dropped through unsold in the lists this app read (GoDaddy steps "
        "down from $50 to $5, Dynadot from $30 to $5): each step is one more price the whole market declined.",
        "0 to -4", "S36 S38", kind="import")
def _(c):
    n = _m(c, "hist_closeout_steps")
    if not n:
        return None
    return -min(4.0, n), f"fell through {int(n)} closeout price step(s) unsold"


@factor("hist_market_rejection", "Drop & market history", "market", "Already refused by the market",
        "The name was offered before and nobody took it: seen unsold at the $5 floor, or back in the expiring lists "
        "6-18 months after an earlier cycle. A name that drew bids last time keeps a small plus.",
        "-4 to +1", "S36 S38", kind="import")
def _(c):
    if _m(c, "hist_floor_unsold"):
        return -4, "already seen unsold at the $5 closeout floor"
    cyc = _m(c, "hist_cycles")
    if cyc:
        if (_m(c, "hist_prev_bids") or 0) >= 2:
            return 1, "back again, but it drew bids last time"
        return (-4 if cyc >= 2 else -2), f"back in the expiring lists for the {int(cyc) + 1}th time"
    return None


@factor("drop_unclaimed_days", "Drop & market history", "market", "Days free after the drop",
        "Days since the name dropped with nobody registering it. Drop-catchers decide within the first hour: about "
        "10% of deleted .com names are caught on the day, so each free day after that is a no from the market.",
        "-1 to -5", "S36", kind="import")
def _(c):
    d = _m(c, "drop_days")
    if not d:
        return None
    p = -1 if d <= 1 else -2 if d <= 7 else -3 if d <= 29 else -5
    return p, f"free for {int(d)} day(s) since it dropped"


@factor("seg_catch_rate", "Drop & market history", "market", "Catch rate of names like it",
        "How often dropped names of the same kind (pattern and length) were registered by someone within two weeks, "
        "from Daily drops' own follow-up checks, against the rate for all names followed up. Needs 30 follow-ups of "
        "that kind and 100 in all; the kind's rate is pulled towards the overall rate until it has many.",
        "-2 to +4", "S36", kind="import")
def _(c):
    n, k, base = _m(c, "seg_followed"), _m(c, "seg_caught"), _m(c, "seg_base")
    if not n or n < 30 or not base:
        return None
    rate = (k + 30 * base) / (n + 30)
    ratio = rate / base
    p = 4 if ratio >= 3 else 2 if ratio >= 1.6 else -2 if ratio < 0.4 else 0
    return (p, f"{int(k)} of {int(n)} similar drops were caught ({ratio:.1f}x the usual rate)") if p else None


@factor("drop_sibling_tlds", "Drop & market history", "market", "Other extensions lapsing too",
        "The same name in other extensions is on the same list: one owner letting a whole set go. The taken-extension "
        "count then overstates demand. A .com with traffic whose siblings lapse was a real project.",
        "-3 to +1", "S36 S38", kind="import")
def _(c):
    s = _m(c, "siblings")
    if not s:
        return None
    if c.tld == "com" and ((_traffic(c) or 0) > 0 or (_refs(c) or 0) > 0):
        return 1, f"{int(s)} sibling extension(s) lapsing: a real project was abandoned"
    taken = _m(c, "tld_count")
    if taken is not None and taken > 0 and s / taken < 0.5:
        return None
    return -min(3.0, s), f"{int(s)} other extension(s) of it are lapsing at the same time"


@factor("auc_bid_stall", "Drop & market history", "market", "Bidding stalled",
        "Bids and price unchanged across two or more daily files with under 48 hours left: the interest has run out.",
        "0 to -3", "S36", kind="import")
def _(c):
    flat, left = _m(c, "hist_flat_days"), _m(c, "hours_left")
    if not flat or flat < 1 or left is None or left > 48 or not _m(c, "bids"):
        return None
    return (-3 if _m(c, "hist_bids_rose") else -1), f"no new bids for {int(flat) + 1} daily files"


@factor("auc_bid_without_metrics", "Drop & market history", "market", "Bids on the name alone",
        "Two or more bids on a name with no traffic, links or authority: bidders want the name itself.",
        "0 or +2", "S36", kind="import")
def _(c):
    b = _m(c, "bids")
    if not b or b < 2:
        return None
    if (_traffic(c) or 0) > 0 or (_refs(c) or 0) > 0 or (_m(c, "authority_score") or 0) > 0:
        return None
    return 2, f"{int(b)} bids with no traffic or links behind them"


_PARKING = tuple(I.EXPIRY_PARKING_NS) + tuple(L.PARKING_NS)


def _ns_class(c) -> str:
    ns = " ".join(c.lookup.get("nameservers") or []).lower()
    if not ns:
        return ""
    if any(p in ns for p in _PARKING):
        return "parking"
    if any(h in ns for h in I.HOSTING_NS):
        return "hosting"
    return "other"


@factor("reg_redeem_risk", "Drop & market history", "market", "Owner may still renew",
        "In grace or redemption a real business can still rescue its name. Signs of one (an organisation as "
        "registrant, a corporate registrar, live hosting, DNSSEC, a recent change) make the drop less likely.",
        "0 to -3", "S38", kind="lookup")
def _(c):
    st = c.lookup.get("stage")
    if st not in ("grace", "redemption"):
        return None
    signs = []
    if c.lookup.get("registrant_org"):
        signs.append("organisation as registrant")
    if any(r in (c.lookup.get("registrar") or "").lower() for r in I.CORPORATE_REGISTRARS):
        signs.append("corporate registrar")
    if _ns_class(c) == "hosting":
        signs.append("live hosting")
    if c.lookup.get("dnssec"):
        signs.append("DNSSEC on")
    if c.lookup.get("mx"):
        signs.append("mail set up")
    p = -min(3, int(len(signs) * 0.5 + 0.5)) if signs else 0
    return (p, "may be renewed: " + ", ".join(signs)) if p else None


def _norm_org(s: str) -> str:
    s = re.sub(r"\b(inc|llc|ltd|limited|gmbh|corp|corporation|co|company|plc|sa|bv|ag|pty)\b\.?", "", s.lower())
    return re.sub(r"[^a-z0-9]", "", s)


@factor("reg_brand_match", "Drop & market history", "market", "A company's own name lapsed",
        "The registrant organisation is the name itself: a company let its own brand go. Real once; but if the mark "
        "is live, expect a redemption or a dispute.",
        "+1 or -2", "S38", kind="lookup")
def _(c):
    org = c.lookup.get("registrant_org")
    if not org or _norm_org(org) != c.sld.replace("-", ""):
        return None
    if (_m(c, "tm_count") or 0) > 0 or _m(c, "trademark"):
        return -2, f"'{org}' let its own trademarked name lapse: it may come back for it"
    return 1, f"'{org}' let its own name lapse"


@factor("dem_investor_abandoned", "Drop & market history", "market", "Investor gave up on it",
        "Parked or listed for sale for five years or more, then left to drop: a sale test it failed. Planning "
        "sell-through is 1-2% a year, so pruning such names is what investors do.",
        "-3 or -1", "S40", kind="lookup")
def _(c):
    age = c.lookup.get("age_years")
    if _ns_class(c) != "parking" or not age or age < 5:
        return None
    if (_traffic(c) or 0) >= 100 or (_refs(c) or 0) >= 20:
        return -1, f"parked {age:.0f} years and dropped, though it still has traffic or links"
    return -3, f"parked or for sale {age:.0f} years and never sold"


@factor("reg_one_year_drop", "Drop & market history", "market", "Hand registration giving up",
        "Registered less than two years before it expired, with no site and no mail: a speculative registration "
        "dropping at its first renewal.",
        "0 or -2", "S40", kind="lookup")
def _(c):
    age = c.lookup.get("age_years")
    if age is None or age > 2.2 or c.lookup.get("mx") or c.lookup.get("a_record"):
        return None
    return -2, f"registered {age:.1f} years ago and never used"


@factor("clo_premium_unjustified", "Drop & market history", "market", "Paying extra for nothing",
        "A closeout or auction price above 1.5x the renewal for a name with no age, links or traffic: an expired "
        "name with none of an expired name's benefits.",
        "0 or -2", "S40", kind="import")
def _(c):
    price = _m(c, "closeout_price") or _m(c, "auction_price")
    renew = _m(c, "closeout_renewal") or c.tld_info.get("renew") or 11
    age = _m(c, "listed_age")
    if not price or price <= 1.5 * renew or (age or 0) >= 2 or (_refs(c) or 0) > 0 or (_traffic(c) or 0) > 0:
        return None
    return -2, f"${price:,.0f} for a {age or 0:.0f}-year-old name with no links or traffic"


# ============================================================================ closeout money and link quality
@factor("dyn_revenue_yield", "Closeout money", "market", "Parking revenue against cost",
        "Dynadot's expired-name revenue for a year against the price plus renewal: a closeout that pays for itself.",
        "0 to +5", "S38", kind="import")
def _(c):
    rev, price = _m(c, "revenue"), _m(c, "closeout_price")
    if not rev or price is None:
        return None
    cost = price + (_m(c, "closeout_renewal") or c.tld_info.get("renew") or 11)
    y = rev * 12 / max(cost, 1)
    p = 5 if y >= 1 else 3 if y >= 0.5 else 1 if y >= 0.2 else 0
    return (p, f"earns about ${rev * 12:,.0f} a year against ${cost:,.0f}") if p else None


@factor("dyn_revenue_per_visitor", "Closeout money", "market", "Revenue per visitor",
        "Revenue per monthly visitor separates commercial type-in traffic from bots: 2 cents or more is real; a "
        "thousand visitors earning nothing are not.",
        "-3 to +2", "S38", kind="import")
def _(c):
    rev, vis = _m(c, "revenue"), _traffic(c)
    if rev is None or not vis:
        return None
    if rev / vis >= 0.02:
        return 2, f"${rev / vis:.2f} per visitor"
    if vis >= 1000 and rev <= 0:
        return -3, f"{vis:,.0f} visitors a month earning nothing: likely bots"
    return None


@factor("appraisal_model_gap", "Closeout money", "market", "Appraisal against our estimate",
        "The list's appraisal (GoDaddy's or EstiBot's) against this engine's own sales-based price: agreement backs "
        "both; an appraisal over 5x ours is the usual automated over-estimate.",
        "-2 to +1", "S38", kind="import", kinds="numeric short word words mixed idn")
def _(c):
    a, p = _m(c, "appraisal"), _price(c)
    if not a or not p:
        return None
    if a >= 1000 and p >= 1000 and 0.5 <= a / p <= 2:
        return 1, f"appraisal ${a:,.0f} agrees with our ${p:,.0f}"
    if a > 5 * p:
        return -2, f"appraisal ${a:,.0f} is over 5x our ${p:,.0f}"
    return None


@factor("seo_traffic_per_link", "Closeout money", "market", "Traffic without links",
        "Visitors per linking site: 50+ visitors a month with almost no links is type-in demand for the name itself; "
        "hundreds of links and no traffic is a dead shell.",
        "-2 to +3", "S38", kind="import")
def _(c):
    t, r = _traffic(c), _refs(c)
    if t is None and r is None:
        return None
    t, r = t or 0, r or 0
    if t >= 50 and (r <= 2 or t / max(r, 1) >= 50) and (_m(c, "search_volume") or 0) < 1000:
        return 3, f"{t:,.0f} visitors with {r:,.0f} linking sites: type-in traffic"
    if r >= 100 and t == 0:
        return -2, f"{r:,.0f} linking sites and no traffic"
    return None


@factor("seo_trust_mismatch", "Closeout money", "market", "Links without trust",
        "Authority and Majestic Trust Flow that agree back each other (the Trust/Citation Flow check SEO buyers make "
        "first). Low Trust Flow behind big numbers still drew bids in GoDaddy's file, so it is not marked down.",
        "0 or +1", "S38", kind="import")
def _(c):
    tf, as_ = _m(c, "trust_flow"), _m(c, "authority_score")
    if tf is None:
        return None
    if as_ is not None and 10 <= as_ <= 40 and 10 <= tf <= 40 and max(as_, tf) / min(as_, tf) <= 2:
        return 1, f"authority {as_:.0f} and Trust Flow {tf:.0f} agree"
    return None


@factor("seo_link_age_balance", "Closeout money", "market", "Links for its age",
        "Linking sites per year of age: a young name with hundreds was link-blasted; a steady few a year is a real "
        "site. (Old names with no links still drew bids in GoDaddy's file: age sells on its own.)",
        "-2 to +2", "S38", kind="import")
def _(c):
    r, age = _refs(c), _m(c, "listed_age") or c.lookup.get("age_years")
    if r is None or not age:
        return None
    if age < 3 and r > 150:
        return -2, f"{r:,.0f} linking sites in under 3 years"
    per = r / age
    if 2 <= per <= 20:
        return (2 if per >= 5 else 1), f"{per:.0f} linking sites a year"
    return None


@factor("seo_link_decay", "Closeout money", "market", "Links falling away",
        "Linking sites fell between two of this app's snapshots a week or more apart: the profile is rotting.",
        "0 to -3", "S38", kind="import")
def _(c):
    old, now = _m(c, "hist_refs_old"), _refs(c)
    if not old or now is None or old < 5:
        return None
    fall = 1 - now / old
    return (-3 if fall > 0.6 else -2, f"linking sites fell {fall:.0%}") if fall > 0.3 else None


@factor("imp_ad_value", "Closeout money", "market", "Advertiser money on the keyword",
        "Search volume times cost per click: what advertisers spend on the term each month. A high CPC with no "
        "searches behind it is noise.",
        "-2 to +3", "S37", kind="import")
def _(c):
    v, cpc = _m(c, "search_volume"), _m(c, "cpc")
    if v is None or cpc is None:
        return None
    spend = v * cpc
    if cpc >= 5 and v < 30:
        return -2, f"${cpc:.2f} CPC on {v:.0f} searches"
    p = 3 if spend >= 10_000 else 2 if spend >= 1000 else 1 if spend >= 100 else 0
    return (p, f"about ${spend:,.0f} a month of ad spend") if p else None


# ============================================================================ demand ratios from the auction file
@factor("dem_developed_share", "End-user demand", "market", "Taken extensions in real use",
        "Of the extensions taken with this name, the share running real sites: working businesses are buyers.",
        "0 to +2", "S37 S40", kind="import")
def _(c):
    t, d = _m(c, "tld_count"), _m(c, "developed_tlds")
    if t is None or d is None or t < 3:
        return None
    share = d / t
    if share >= 0.5:
        return 2, f"{d:.0f} of {t:.0f} taken extensions run sites"
    if share >= 0.25:
        return 1, f"{d:.0f} of {t:.0f} taken extensions run sites"
    return None


@factor("dem_zero_echo", "End-user demand", "market", "Nobody else wanted it",
        "No other extension taken, no other registration containing it, nothing built on it: the clearest sign of "
        "no end-user demand. Short patterns and single dictionary words are exempt.",
        "0 or -3", "S40", kind="import")
def _(c):
    if c.tld != "com" or c.kind in ("numeric", "short", "word"):
        return None
    t, k, d = _m(c, "tld_count"), _m(c, "keyword_regs"), _m(c, "developed_tlds")
    if t is None or k is None:
        return None
    if t <= 1 and k <= 1 and not d:  # GoDaddy counts the name itself
        return -3, "no other extension, registration or site uses this name"
    return None


@factor("dem_brand_vs_generic", "End-user demand", "market", "One brand or many users",
        "Ten or more registrations containing the term for each extension taken: a generic term with many users. "
        "(The opposite, one owner holding many extensions, still drew bids in GoDaddy's file, so it is not marked down.)",
        "0 or +1", "S40", kind="import")
def _(c):
    t, k = _m(c, "tld_count"), _m(c, "keyword_regs")
    if t is None or k is None:
        return None
    if t >= 2 and k >= 10 * t:
        return 1, f"{k:,.0f} registrations contain it: many users"
    return None


@factor("eco_seasonal_keyword", "End-user demand", "signals", "Seasonal word",
        "Christmas, Halloween, ski, pool, tax, wedding: demand comes once a year and buyers know it. In GoDaddy's file "
        "such names drew about 30% fewer bids than names scored like them.",
        "0 or -1", "S37", kind="auto", on=N.SEASONAL)
def _(c):
    hit = next((w for w in c.words if w in N.SEASONAL), None)
    return (-1, f"'{hit}' sells one season a year") if hit else None


@factor("dem_keyword_regs_growth", "End-user demand", "market", "Registrations rising",
        "Registrations containing the term now against a month or more ago, from this app's daily files: a "
        "leading sign of rising demand.",
        "-1 to +2", "S37", kind="import")
def _(c):
    old, now = _m(c, "hist_kwregs_old"), _m(c, "keyword_regs")
    if not old or now is None or old < 10:
        return None
    g = now / old - 1
    p = 2 if g > 0.10 else 1 if g > 0.05 else -1 if g < -0.10 else 0
    return (p, f"registrations containing it {g:+.0%} in a month") if p else None


# median and spread of log(1 + keywordRegistrations) by length, letters-only .com in GoDaddy's 17 Dec 2026 file
_KW_BASE = {5: (1.79, 1.88), 6: (0.69, 1.58), 7: (0.69, 1.16), 8: (0.69, 0.93), 9: (0.69, 0.75), 10: (0.69, 0.65),
            11: (0.69, 0.57), 12: (0.69, 0.51), 13: (0.69, 0.47), 14: (0.69, 0.44), 15: (0.69, 0.41)}


@factor("dem_keyword_regs_density", "End-user demand", "market", "Registrations for its length",
        "Registrations containing the name against names of the same length: short strings collect chance hits, so "
        "a raw count misleads. Far below its length's norm, almost nobody bids (0.15x in GoDaddy's 1.1M-name file).",
        "0 or -2", "S37", kind="import")
def _(c):
    k = _m(c, "keyword_regs")
    n = len(c.sld)
    if k is None or n not in _KW_BASE or not c.sld.isalpha():
        return None
    med, sd = _KW_BASE[n]
    z = (math.log1p(k) - med) / sd
    if z < -1:
        return -2, f"{k:,.0f} registrations: far below names of {n} letters"
    return None


# ============================================================================ imported NameBio statistics
def _category(c) -> str | None:
    """The industry of the first word that belongs to one."""
    return next((_TRADES[w][0][0] for w in c.words if w in _TRADES), None)


def _category_stats(c, name: str) -> tuple[float, float, float, float]:
    """(1-year sales, 5-year sales, count, count-weighted average price) pooled over the category's keywords."""
    cache = c.sales.__dict__.setdefault("_cat_cache", {})
    hit = cache.get(name)
    if hit is None:
        y1 = y5 = n = tot = 0.0
        for w in L.INDUSTRIES[name][1]:
            tr = c.sales.trend(w)
            if tr:
                y1 += tr[0]
                y5 += tr[1]
            for cnt, avg, *_ in c.sales.all_positions(w).values():
                n += cnt
                tot += cnt * avg
        hit = cache[name] = (y1, y5, n, tot / n if n else 0.0)
    return hit


def _overall_avg(c) -> float:
    cache = c.sales.__dict__.setdefault("_cat_cache", {})
    if "overall" not in cache:
        n = tot = 0.0
        for w, pos in c.sales.keywords.items():
            for p, v in pos.items():
                if p in ("start", "end", "middle", "exact"):
                    n += v[0]
                    tot += v[0] * v[1]
        cache["overall"] = tot / n if n else 0.0
    return cache["overall"]


@factor("vert_momentum", "Keyword & industry sales", "econ", "Its industry selling more or less",
        "Sales in the last year against the 5-year average, pooled over every keyword of the name's industry: words "
        "with too few sales of their own still get a trend (needs yearly columns in the keyword file).",
        "-3 to +3", "S37", kind="import", on=_TRADES)
def _(c):
    if not c.sales:
        return None
    cat = _category(c)
    if not cat:
        return None
    y1, y5, *_ = _category_stats(c, cat)
    if y5 < 20:
        return None
    r = y1 / (y5 / 5)
    p = max(-3.0, min(3.0, (r - 1.05) / 0.45 * 3)) if r < 0.6 or r > 1.5 else round((r - 1.05) / 0.45 * 3, 1)
    p = max(-3.0, min(3.0, p))
    return (p, f"{cat.replace('_', ' ')} sales running {r:.1f}x their 5-year pace") if abs(p) >= 0.5 else None


@factor("vert_price_tier", "Keyword & industry sales", "econ", "Its industry's price level",
        "The industry's average sale price against all keywords', for names whose own words have under 5 sales.",
        "-2 to +2", "S37", kind="import", on=_TRADES)
def _(c):
    if not c.sales or any(c.sales.kw(w, "start")[0] + c.sales.kw(w, "end")[0] >= 5 for w in c.words):
        return None
    cat = _category(c)
    if not cat:
        return None
    _, _, n, avg = _category_stats(c, cat)
    base = _overall_avg(c)
    if n < 20 or not base:
        return None
    r = avg / base
    if r < 0.6:
        return -2, f"{cat.replace('_', ' ')} names sell for {r:.1f}x the average"
    if r > 1.5:
        return 2, f"{cat.replace('_', ' ')} names sell for {r:.1f}x the average"
    return None


@factor("sal_kw_sell_through", "Keyword & industry sales", "econ", "Sales per registration",
        "The keyword's sales over the registrations containing it: the closest offline proxy for the chance that "
        "an owner of such a name sells.",
        "-3 to +3", "S40", kind="import", kinds="word words mixed")
def _(c):
    if not c.sales or not c.words:
        return None
    regs = _m(c, "keyword_regs")
    if not regs:
        return None
    w = max(c.words, key=len)
    sold = sum(v[0] for v in c.sales.all_positions(w).values())
    rate = sold / max(regs, 1)
    if rate >= 0.05 and sold >= 5:
        return 3, f"'{w}': {sold:.0f} sales against {regs:,.0f} registrations"
    if rate < 0.0005 and regs >= 5000:
        return -3, f"'{w}': {sold:.0f} sales against {regs:,.0f} registrations"
    return None


def _other_form(w: str) -> str | None:
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        return w[:-1]
    if len(w) > 2:
        return w[:-1] + "ies" if w.endswith("y") and w[-2] not in "aeiou" else w + "s"
    return None


@factor("sal_variant_ratio", "Keyword & industry sales", "econ", "Plural or singular for this word",
        "For words with sales in both forms, how the form used sells against the other: some words sell better "
        "plural (news, kids), most singular.",
        "-2 to +1", "S37", kind="import", kinds="word words mixed")
def _(c):
    if not c.sales or not c.words:
        return None
    w = c.words[-1]
    o = _other_form(w)
    if not o:
        return None
    pos = "exact" if len(c.words) == 1 else "end"
    (n1, a1), (n2, a2) = c.sales.kw(w, pos), c.sales.kw(o, pos)
    if n1 < 3 or n2 < 3 or not a2:
        return None
    r = a1 / a2
    if r <= 0.5:
        return -2, f"'{w}' sells for {r:.1f}x '{o}'"
    if r >= 1.2:
        return 1, f"'{w}' sells for {r:.1f}x '{o}'"
    return None


@factor("sal_kw_dormant", "Keyword & industry sales", "econ", "A word that stopped selling",
        "A word with ten or more sales on record but almost none in the last five years: the market moved on "
        "(the metaverse pattern).",
        "0 or -3", "S37", kind="import", kinds="word words mixed")
def _(c):
    if not c.sales:
        return None
    for w in c.words:
        tr = c.sales.trend(w)
        if tr and (total := sum(v[0] for v in c.sales.all_positions(w).values())) >= 10 and tr[1] <= 0.1 * total:
            return -3, f"'{w}': {total:.0f} sales on record, {tr[1]:.0f} in five years"
    return None


# ============================================================================ buyer-pool fit
_PRONOUNS = {"we", "us", "you", "your", "our"}


@factor("sem_pronoun_phrase", "Buyer fit", "signals", "Slogan with we or you",
        "A phrase that speaks to the customer (growwithus, wecare, getyourquote): slogan names sell to small firms "
        "(GrowWithUs.com $27,500). In GoDaddy's file they drew twice the bids of names scored like them.",
        "0 or +1", "S40", kind="auto", on=_PRONOUNS)
def _(c):
    w = c.words
    if len(w) < 2 or not any(x in _PRONOUNS for x in w[1:]) or _tainted(c):
        return None
    return 1, "speaks to the customer: " + " ".join(w)


@factor("smb_trade_name", "Buyer fit", "signals", "Small-business trade name",
        "A descriptor plus a local trade (PrecisionRoofing, SummitPlumbing): the way thousands of small firms name "
        "themselves, each a possible buyer.",
        "0 or +2", "S40", kind="auto", on=N.TRADE_DESCRIPTORS)
def _(c):
    if len(c.words) == 2 and c.words[0] in N.TRADE_DESCRIPTORS and c.words[1] in N.LOCAL_TRADES and not _city(c):
        return 2, f"'{c.words[0]} {c.words[1]}' is how local firms name themselves"
    return None


@factor("geo_nonlocal_pairing", "Buyer fit", "signals", "City with a non-local product",
        "A city beside something nobody buys locally (dallasbitcoin, miamisoftware): neither a local firm nor a "
        "lead-gen buyer wants it.",
        "0 or -3", "S40", kind="auto", on=N.NONLOCAL_TERMS)
def _(c):
    city = _city(c)
    hit = next((w for w in c.words if w in N.NONLOCAL_TERMS), None)
    if city and hit:
        return -3, f"'{city[0]}' with '{hit}': nothing local to sell"
    return None


@factor("buy_personal_name", "Buyer fit", "signals", "A person's name",
        "First name plus surname, or a surname plus a trade (smithplumbing): only people with that name, or one "
        "firm, could buy it.",
        "-2 or -3", "S39 S40", kind="auto", on=N.FIRST_NAMES | N.SURNAMES)
def _(c):
    w = c.words
    if len(w) == 2 and w[0] in N.FIRST_NAMES and w[1] in N.SURNAMES and w[1] not in N.SURNAME_WORDS:
        return -2, f"'{w[0]} {w[1]}' is a person's name: one buyer"
    if len(w) == 2 and w[0] in N.SURNAMES and w[0] not in N.SURNAME_WORDS and w[1] in N.COMPANY_WORDS:
        return -3, f"'{w[0]} {w[1]}': one family's firm"
    return None


@factor("sem_obsolete_tech", "Buyer fit", "signals", "Dead product category",
        "Words for products nobody buys any more (dvd, fax, pager, mp3, netbook): no buyer is left.",
        "0 or -3", "S37", kind="auto", on=N.OBSOLETE_TECH)
def _(c):
    hit = next((w for w in c.words if w in N.OBSOLETE_TECH), None)
    return (-3, f"'{hit}' is a dead product category") if hit else None


# ============================================================================ sound, spelling and word-building
_SILENT = re.compile("|".join(f"(?:{p})" for p in N.SILENT_PATTERNS))


@lru_cache(maxsize=8192)
def _silent(w: str) -> bool:
    return bool(_SILENT.search(w))


@factor("snd_silent_letters", "Sound & spelling", "brand", "Silent letters",
        "Letters you don't say (knight, gnome, wrist, psych): people who hear the name spell it wrong. Worse in a "
        "made-up name, where nothing tells them the spelling.",
        "0 to -2", "S41", kind="auto", kinds="short word words brandable")
def _(c):
    if not c.is_letters:
        return None
    parts = c.words or [c.letters]
    hits = [w for w in parts if _silent(w)]
    if not hits:
        return None
    return (-1 if c.words else -2), f"silent letters in '{hits[0]}'"


_PLACE = {"P": 1, "B": 1, "M": 1, "F": 1, "V": 1, "W": 1, "T": 2, "D": 2, "N": 2, "S": 2, "Z": 2, "L": 2, "R": 2,
          "TH": 2, "DH": 2, "SH": 2, "ZH": 2, "CH": 2, "JH": 2, "K": 3, "G": 3, "NG": 3}
_LPLACE = {"p": 1, "b": 1, "m": 1, "f": 1, "v": 1, "w": 1, "t": 2, "d": 2, "n": 2, "s": 2, "z": 2, "l": 2,
           "r": 2, "k": 3, "g": 3, "q": 3}


@factor("snd_inward", "Sound & spelling", "brand", "Consonants move inward",
        "Consonants that travel from the lips back into the mouth (b-d-k, as in 'Bodika') raised liking, purchase "
        "intent and willingness to pay in 7 experiments with 1,261 people; the outward order did the opposite.",
        "-0.5 to +0.5", "S41", kind="auto", kinds="short word brandable")
def _(c):
    if not c.is_letters or c.kind == "words":
        return None
    ph = X.cmu().get(c.letters)
    seq = [x for p in ph.split() if (x := _PLACE.get(p))] if ph else [_LPLACE[x] for x in c.letters if x in _LPLACE]
    if len(seq) < 3:
        return None
    if seq[0] < seq[1] < seq[2]:
        return 0.5, "consonants move from the lips inward"
    if seq[0] > seq[1] > seq[2]:
        return -0.5, "consonants move outward toward the lips"
    return None


@table
def _bigrams() -> dict[str, float]:
    """Frequency-weighted letter bigram log-probabilities (with ^ and $ for word edges) from the English list."""
    counts: dict[str, float] = {}
    total, power = 0.0, {}
    for w, z in T.english().items():
        if not w.isalpha() or len(w) < 3:
            continue
        wt = power.get(z)
        if wt is None:
            wt = power[z] = 10 ** (z - 3)
        s = f"^{w}$"
        for a, b in zip(s, s[1:]):
            k = a + b
            counts[k] = counts.get(k, 0.0) + wt
            total += wt
    return {k: math.log(v / total) for k, v in counts.items()}


@factor("snd_phonotactic_prob", "Sound & spelling", "brand", "Built from common English sounds",
        "For made-up names: how common its letter sequences are in English, weighted by word frequency. Names built "
        "from familiar sequences were rated likelier to be bought.",
        "-1 to +0.5", "S41", kind="auto", kinds="brandable")
def _(c):
    if c.kind != "brandable" or c.words or len(c.letters) < 4 or _tainted(c):
        return None
    s = f"^{c.letters}$"
    mean = sum(map(_bigrams().get, [s[i:i + 2] for i in range(len(s) - 1)], repeat(-14.0))) / (len(s) - 1)
    if mean >= -5.6:
        return 0.5, "made of very common English letter pairs"
    if mean <= -7.6:
        return -1, "made of rare English letter pairs"
    return None


@factor("snd_internal_repetition", "Sound & spelling", "brand", "Repeated sound inside the word",
        "A syllable repeated once inside one word (kitkat, bonbon-like) helps memory and liking; repeated three "
        "times or more it grates.",
        "-1 to +1", "S41", kind="auto", kinds="short word brandable")
def _(c):
    if not c.is_letters or c.kind == "words" or len(c.letters) < 4:
        return None
    s = c.letters
    if len({s[i:i + 2] for i in range(len(s) - 1)}) == len(s) - 1:
        return None  # not even two letters come back
    reps = 0
    for k in (2, 3, 4):
        for i in range(len(s) - 2 * k + 1):
            a, b = s[i:i + k], s[i + k:i + 2 * k]
            if a == b and any(ch in L.VOWELS for ch in a):
                reps = max(reps, s.count(a))
    if reps >= 3:
        return -1, "the same sound three or more times"
    if reps == 2:
        return 1, "a repeated syllable"
    return None


def _swaps(s: str):
    for i in range(1, len(s) - 2):
        yield s[:i] + s[i + 1] + s[i] + s[i + 2:]


@table
def _any_order() -> frozenset[str]:
    """The letters, in order of the alphabet, of every brand and every word a name with two letters swapped could be."""
    return frozenset("".join(sorted(w)) for w in [*L.BRANDS, *(w for w, z in T.english().items() if z >= 3.5)] if len(w) >= 5)


@factor("orth_transposition_neighbour", "Sound & spelling", "risk", "Two letters swapped",
        "One swap of neighbouring letters away from a famous brand or a common word ('amzaon'): readers see the "
        "original. Edit-distance checks count a swap as two changes and miss it.",
        "-3 or -1", "S41", kind="auto", kinds="words brandable mixed idn")
def _(c):
    s = c.letters
    if len(s) < 5 or len(c.words) == 1 and c.words[0] == s or "".join(sorted(s)) not in _any_order():
        return None
    swaps = [v for v in _swaps(s) if v != s]
    for v in swaps:
        if v in L.BRANDS:
            return -3, f"'{s}' is '{v}' with two letters swapped"
    if not c.words:
        for v in swaps:
            if T.zipf(v) >= 3.5:
                return -1, f"reads as a misspelt '{v}'"
    return None


@factor("morph_abstract_suffix", "Sound & spelling", "words", "Abstract-noun ending",
        "-ness, -ity, -tion, -ment, -ism endings make abstract nouns: hard to picture, hard to build a brand on. "
        "Worse when the plain word exists (kindness vs kind).",
        "-1 or -2", "S41", kind="auto", kinds="word words mixed")
def _(c):
    if not c.words:
        return None
    w = c.words[-1]
    suf = next((s for s in N.ABSTRACT_SUFFIXES if w.endswith(s) and len(w) > len(s) + 2), None) if w.endswith(N.ABSTRACT_SUFFIXES) else None
    if not suf:
        return None
    info = X.wn(w)
    if not info or "n" not in info[0] or info[2] not in I.ABSTRACT_LEX or T.zipf(w) >= 4.5 \
            or any(w in ws for _, ws in L.INDUSTRIES.values()):
        return None
    stem = w[: -len(suf)]
    strong = len(c.words) > 1 and (T.zipf(stem) >= 3.5 or T.zipf(stem + "e") >= 3.5)
    return (-2 if strong else -1), f"'{w}' is an abstract noun"


@factor("lex_animacy", "Sound & spelling", "words", "A living thing",
        "The main word names an animal or plant (fox, falcon, oak): living things are remembered better than "
        "objects, even when matched on everything else. Weak in bids, so small.",
        "0 or +0.5", "S41", kind="auto", kinds="word words mixed")
def _(c):
    if not c.words:
        return None
    w = c.words[-1]
    info = X.wn(w)
    if not info or info[0] != "n" or info[2] not in ("animal", "plant") or _tainted(c) or w in ("bot", "pod") or w in L.NEGATIVE or w in {"rat", "rats", "roach", "lice",
                                                                                     "worm", "worms", "weed", "tick"}:
        return None
    return 0.5, f"'{w}' is a living thing"


@factor("sem_pair_relatedness", "Words & meaning", "words", "Keyword synergy",
        "Words that make sense together score more (petinsurance, dogtraining), even when nobody has written the pair "
        "before: a small offline model built from 86,000 real phrases judges how close the words are in meaning and "
        "whether the second is the kind of word that usually follows the first. A bonus only: a pair without synergy "
        "loses nothing. Three words count half, by their weakest join.",
        "0 to +5", "S1 S10 S41", kind="auto", kinds="words")
def _(c):
    fit = _synergy(c)
    if fit is None or fit <= 1:
        return None
    pts = min(5.0, 5 * (fit - 1) / 3) * (0.5 if len(c.words) == 3 else 1)
    how = "belong together" if fit >= 3 else "go well together" if fit >= 2 else "fit a little"
    return round(pts, 1), f"{' + '.join(c.words)} {how}"


@factor("hr_plural_modifier", "Sound & spelling", "words", "Plural in front",
        "A plural noun in front of another noun (dogswalker, shoesstore): English puts the singular there.",
        "0 or -2", "S40", kind="auto", kinds="words mixed")
def _(c):
    if len(c.words) != 2:
        return None
    a, b = c.words
    if a in N.LEXICALISED_PLURALS or not a.endswith("s") or a.endswith("ss") or len(a) < 4:
        return None
    sing = a[:-3] + "y" if a.endswith("ies") else a[:-1]
    if T.zipf(sing) < 3.5 or T.zipf(sing) <= T.zipf(a):
        return None
    info = X.wn(b)
    if not info or "n" not in info[0]:
        return None
    return -2, f"'{a}' should be '{sing}' in front of '{b}'"


@factor("lang_regional_spelling", "Sound & spelling", "words", "British spelling in .com",
        "Colour, centre, tyre: in .com the American spelling is the market. Fine in .uk, .au, .ca.",
        "0 or -1", "S40", kind="auto", on=N.BRITISH)
def _(c):
    if c.tld != "com":
        return None
    hit = next((w for w in c.words if w in N.BRITISH), None)
    return (-1, f"British '{hit}' (US: '{N.BRITISH[hit]}')") if hit else None


# ============================================================================ languages, law and culture
@factor("lang_vulgar_extended", "Languages & markets", "risk", "Rude in another big language",
        "An obscenity in a language the main foreign check doesn't cover (Nordic, Russian, Turkish, Arabic, Hindi, "
        "Japanese, Korean, Mandarin): the Fitta, Mondelez and Pajero renames.",
        "-3 or -5", "S39", kind="auto", on=N.VULGAR_EXTRA)
def _(c):
    s = c.letters
    if s in N.VULGAR_EXTRA:
        return -5, f"'{s}' is rude in another major language"
    hit = next((w for w in c.words if len(w) >= 4 and w in N.VULGAR_EXTRA), None)
    if hit:
        return -3, f"'{hit}' is rude in another major language"
    return None


@lru_cache(maxsize=4096)
def _pin_count(s: str) -> int | None:
    """Fewest pinyin syllables the string splits into, or None."""
    best = [0] + [None] * len(s)
    for i in range(1, len(s) + 1):
        for k in range(1, 7):
            if i - k >= 0 and best[i - k] is not None and s[i - k:i] in I.PINYIN:
                v = best[i - k] + 1
                if best[i] is None or v < best[i]:
                    best[i] = v
    return best[-1]


@factor("lang_pinyin_pin_count", "Languages & markets", "signals", "Too many pinyin syllables",
        "Chinese buyers prize two-syllable pinyin ('2-pin is king'); five or more syllables is unsellable to end "
        "users. (Four drew bids in GoDaddy's file, so only five or more count.)",
        "0 or -3", "S39", kind="auto", kinds="word words brandable idn")
def _(c):
    if len(c.sld) < 8 or not c.sld.isalpha() or _NEVER_PINYIN.search(c.sld) or c.words and T.zipf("".join(c.words)) >= 3:
        return None
    if any(T.zipf(w) >= 3.5 and len(w) >= 4 for w in c.words):
        return None  # English words that happen to split into pinyin
    n = _pin_count(c.sld)
    if n is None or n < 5:
        return None
    return -3, f"{n} pinyin syllables"


@table
def _only_german() -> frozenset[str]:
    en = T.english()
    return frozenset(w for w, z in X.foreign("de").items() if z >= 3.3 and len(w) >= 3 and en.get(w, 0) < 3.5)


def _de_split(s: str) -> tuple[str, str] | None:
    words = _only_german()
    for i in range(3, len(s) - 2):
        if s[:i] in words and s[i:] in words:
            return s[:i], s[i:]
    return None


@factor("lang_de_compound", "Languages & markets", "signals", "German compound word",
        "Two German words joined (ferienwohnung, autohaus): German buyers prefer their own language, the second "
        "biggest buyer nationality at Sedo; worth most in .de.",
        "+1 or +3", "S39", kind="auto", kinds="word words brandable idn")
def _(c):
    if c.tld not in ("com", "de", "at", "ch", "eu") or not c.sld.isalpha() or len(c.sld) < 7:
        return None
    sp = _de_split(c.sld)
    if not sp:
        return None
    return (3 if c.tld in ("de", "at", "ch") else 1), f"German: {sp[0]} + {sp[1]}"


_CELEBRITY = T.Inside(N.CELEBRITIES, 6)
_POLITICIAN = T.Inside(N.POLITICIANS, 5)


@factor("leg_celebrity_name", "Legal", "risk", "Celebrity's name",
        "A living celebrity's name: celebrities who trade on their names win UDRP cases, and nobody else can use it.",
        "-12", "S39", kind="auto", inside=N.CELEBRITIES)
def _(c):
    s = c.letters
    hit = _CELEBRITY.first(s)
    return (-12, f"contains the name of '{hit}'") if hit else None


@factor("leg_politician_name", "Legal", "risk", "Politician's name",
        "A sitting or recent politician's name: panels rarely transfer them, but the buyers vanish after the "
        "campaign.",
        "-4", "S39", kind="auto", inside=N.POLITICIANS)
def _(c):
    s = c.letters
    if not _POLITICIAN.first(s):
        return None
    hit = next((n for n in N.POLITICIANS if len(n) >= 5 and (n == s or s.startswith(n) and
                any(s.endswith(x) for x in N.POLITICAL_SUFFIXES) or len(n) >= 9 and n in s)), None)
    return (-4, f"'{hit}' is a politician's name") if hit else None


@factor("leg_gripe_pattern", "Legal", "risk", "Complaint name",
        "A brand plus sucks, scam, fraud or complaints: 'sucks' doesn't avoid confusing similarity, and parked "
        "use is bad faith. A generic word plus a complaint word has no buyer either.",
        "-4 or -10", "S39", kind="auto", on=N.PEJORATIVES)
def _(c):
    hit = next((w for w in c.words if w in N.PEJORATIVES), None)
    if not hit or len(c.words) < 2:
        return None
    brand = _find_brand(c) or next((w for w in c.words if w in L.BRAND_WORDS), None)
    if brand:
        return -10, f"'{brand}' with '{hit}': a complaint site"
    return -4, f"'{hit}': a complaint name"


@factor("leg_generic_phish_finance", "Legal", "risk", "Phishing shape",
        "A finance word plus login, verify or secure (securebanklogin, walletverify): the shape of phishing sites, "
        "blocked by browsers and registrars even with no brand in it.",
        "-8", "S39", kind="auto", on=N.PHISH_TOKENS)
def _(c):
    f = next((w for w in c.words if w in N.FINANCE_TOKENS), None)
    p = next((w for w in c.words if w in N.PHISH_TOKENS), None)
    if f and p:
        return -8, f"'{f}' + '{p}': looks like phishing"
    return None


@factor("leg_credential_claim", "Legal", "risk", "Claims a licence or degree",
        "University and accredited are restricted business-name words; a profession or diploma beside buy, fast or "
        "fake is a diploma mill.",
        "-3 or -10", "S39", kind="auto", on=N.MILL_WORDS | N.CREDENTIAL_TITLES)
def _(c):
    ws = set(c.words)
    if (ws & (N.PROFESSIONS | N.CREDENTIAL_PAPERS)) and (ws & N.MILL_WORDS) and len(ws) >= 2:
        return -10, "sounds like a diploma or licence mill"
    hit = next((w for w in c.words if w in N.CREDENTIAL_TITLES), None)
    if hit:
        return -3, f"'{hit}' needs approval to use in a name"
    return None


_EMBLEM, _CHILD, _EXTREME = T.Inside(N.EMBLEMS, 6), T.Inside(N.CHILD_HARD, 6), T.Inside(N.EXTREMIST, 5)


def _listed(entries, inside: T.Inside, words, s: str) -> str | None:
    """The longest entry that is one of the name's words, or a long one sitting anywhere inside the name."""
    if inside.first(s) is None and not any(w in entries for w in words):
        return None
    return max((e for e in entries if e in words or e in inside.words and e in s), key=lambda e: (len(e), e), default=None)


@factor("leg_charity_emblem", "Legal", "risk", "Protected emblem",
        "Olympic, Red Cross, UNICEF, Interpol: protected by treaty or statute, no private buyer can use them.",
        "-3 or -10", "S39", kind="auto", on={"charity"}, inside=N.EMBLEMS)
def _(c):
    s = c.letters
    hit = _listed(N.EMBLEMS, _EMBLEM, c.words, s)
    if hit:
        return -10, f"'{hit}' is a protected name"
    if "charity" in c.words:
        return -3, "'charity' is a regulated word"
    return None


@factor("leg_child_safety", "Legal", "risk", "Child safety",
        "A child term beside an adult one, or a term that only means abuse: registries suspend such names on sight. "
        "Caps the score at 5.",
        "-15, score capped at 5", "S39", kind="auto", on=N.CHILD_TERMS, inside=N.CHILD_HARD)
def _(c):
    s = c.letters
    hard = _listed(N.CHILD_HARD, _CHILD, c.words, s)
    child = next((w for w in c.words if w in N.CHILD_TERMS), None)
    adult = next((w for w in c.words if w in L.ADULT), None)
    if hard or (child and adult):
        c.cache["cap"] = min(c.cache.get("cap", 100), 5)
        return -15, "child-safety term: registries suspend these"
    return None


@factor("leg_extremist_terms", "Legal", "risk", "Extremist name or code",
        "Terrorist or hate-group names and codes (1488): registrars' policies forbid them. 88 alone is not counted: "
        "it is a lucky number in China.",
        "-12, score capped at 10", "S39", kind="auto", on={"isis"}, inside=N.EXTREMIST)
def _(c):
    s = c.sld.replace("-", "")
    hit = _listed(N.EXTREMIST, _EXTREME, (s, *c.words), s)
    if not hit and (s == "isis" or ("isis" in c.words and set(c.words) & L.NEGATIVE)):
        hit = "isis"
    if not hit:
        return None
    c.cache["cap"] = min(c.cache.get("cap", 100), 10)
    return -12, f"'{hit}' is an extremist name or code"


@factor("cul_religious_misuse", "Legal", "risk", "Sacred name misused",
        "A sacred name beside an adult, profane, negative, alcohol or pork word: the kind of pairing that forced "
        "product recalls. A sacred word alone is fine.",
        "-8", "S39", kind="auto", on=N.SACRED)
def _(c):
    sacred = next((w for w in c.words if w in N.SACRED), None)
    if not sacred:
        return None
    bad = next((w for w in c.words if w in L.ADULT or w in profane(c) or w in L.NEGATIVE or w in N.ALCOHOL_PORK),
               None)
    return (-8, f"'{sacred}' beside '{bad}'") if bad else None


@factor("leg_geo_brand_shield", "Legal", "risk", "Place name, not just a brand",
        "A brand word that is also a real city (Versailles-type cases) with nothing from the brand's trade beside "
        "it: panels refuse automatic rights to place names, so part of the brand-word risk falls away.",
        "0 or +3", "S39", kind="auto", on=L.BRAND_WORDS)
def _(c):
    hit = next((w for w in c.words if w in L.BRAND_WORDS and w in T.cities() and T.cities()[w][0] >= 50_000), None)
    if not hit or any(w in I.BRAND_COMMERCE for w in c.words):
        return None
    return 3, f"'{hit}' is also a city of {T.cities()[hit][0]:,}"
