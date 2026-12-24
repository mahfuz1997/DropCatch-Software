"""One look at a name gives both its score and what its price is worked out from."""
import pytest

from dropcatch.scoring import engine
from dropcatch.scoring.engine import FACTORS, context, score_both, score_domain
from dropcatch.scoring.price import model, usual_of
from dropcatch.scoring.sales import SalesStats

NAMES = ["carinsurance.com", "dallas-roofing.net", "kuvora.io", "4821.com", "xqzvkw.info", "goo.ai", "mortgagerates.org", "googlepay.com", "solar.xyz", "bestbuycars.co"]
SALES = SalesStats({w: {"start": [50, 3000], "end": [50, 3000], "exact": [5, 9000]} for w in ("car", "insurance", "dallas", "solar")}, {})
METRICS = {"bids": 12, "price": 40, "age": 14, "backlinks": 900, "tlds": 5}
WEIGHTS = {f.id: 0.5 + i % 5 / 3 for i, f in enumerate(FACTORS)}
OFF = {f.id: False for f in FACTORS[::7]}


@pytest.mark.parametrize("sales", [None, SALES])
@pytest.mark.parametrize("metrics,lookup", [(None, None), (METRICS, None), (METRICS, {"age_days": 4000, "tlds_taken": ["net", "org"]})])
@pytest.mark.parametrize("weights,enabled", [({}, {}), (WEIGHTS, OFF)])
def test_the_same_as_one_after_the_other(weights, enabled, metrics, lookup, sales):
    for d in NAMES:
        mine, plain, com, c = score_both(d, weights, lookup, metrics, enabled, sales)
        assert mine == score_domain(d, weights, lookup, metrics, enabled, sales, lean=True), d
        assert plain == score_domain(d).score and com == score_domain(f"{c.sld}.com").score, d
        if sales:
            assert model().estimate(d, sales, usual_of(sales), None, plain, com, c) == model().estimate(d, sales, usual_of(sales)), d


def test_rules_left_out_without_figures_say_nothing():
    """A rule about imported numbers is skipped for a name without any. So it must have nothing to say about one."""
    left = [f for f in FACTORS if f.fn and f.kind in ("lookup", "import") and engine._of_figures(f.fn)]
    assert len(left) > 60
    for d in NAMES:
        c = context(d, sales=SALES)
        for f in left:
            assert f.fn(c) is None, f"{f.id} {d}"


def test_rules_that_look_beyond_the_name_are_known():
    beyond = {f.id for f in FACTORS if f.fn and f.kind == "auto" and not engine._of_name(f.fn)}
    for f in FACTORS:  # the others say the same whatever else is known
        if f.fn and f.kind == "auto" and f.id not in beyond:
            for d in NAMES:
                assert f.fn(context(d)) == f.fn(context(d, {"age_days": 4000}, METRICS, SALES)), f"{f.id} {d}"
    assert beyond
