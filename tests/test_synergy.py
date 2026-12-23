"""Keyword synergy: words that belong together earn points; nothing is ever taken away."""
import pytest

from dropcatch.scoring import FACTORS, score_domain
from dropcatch.scoring.synergy import pair


def points(d):
    f = next((f for f in score_domain(d).factors if f["id"] == "sem_pair_relatedness"), None)
    return f["points"] if f else 0


@pytest.mark.parametrize("d", ["petinsurance.com", "solarpanel.com", "homeloans.com", "dogwalker.com", "jobsearch.com"])
def test_words_that_belong_together(d):
    assert points(d) >= 2


@pytest.mark.parametrize("d", ["pestlook.com", "londonparis.com", "dentaldentist.com", "xqzvk.com", "pet-insurance.com", "insurance.com"])
def test_no_synergy_no_points(d):
    assert points(d) == 0


def test_a_bonus_of_five_at_most_and_never_a_penalty():
    from random import Random
    words = "pet solar home dog job tax car river stone cloud legal cheese window purple engine baby coffee travel".split()
    rng = Random(3)
    got = [points("".join(rng.sample(words, rng.choice([2, 3]))) + ".com") for _ in range(300)]
    assert min(got) >= 0 and max(got) <= 5 and any(got) and not all(got)


def test_order_and_unknown_words():
    assert pair("pet", "insurance") > pair("insurance", "pet")
    assert pair("pet", "zzqqx") is None


def test_still_666():
    assert len(FACTORS) == 666
