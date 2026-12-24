# How DropCatch estimates a price

Beside a name you see an estimated price; a click on it opens where it comes from. The score (0 to 100) and the price
answer two different questions: the score says how good a name is, the price what someone who wants to use it would
likely pay.

## What a price is made of

1. **What such names usually sell for.** One-word, two-word, longer, invented and short names each have a level of their
   own, with .com apart from other extensions.
2. **What makes this one dearer or cheaper.** Its score, its length, how often its words sold and for how much (from the
   sales statistics in your own database, NameBio's figures), how well known the words are and whether people say them
   together, its extension, hyphens, a place in it. The panel lists each part with its share, and together they make
   the price.
3. **How often such names sell at all.** Names of a kind that is sold less often than the average expiring name cost less in
   proportion: half as often, half the price. The same figure gives the chance of a sale in a year.

**Low and high** leave out the lowest and highest fifth of what such names bring. **Strong, fair, weak** says how many sales
the least-sold word has (30 or more, 10 or more, fewer). There is no price where hardly anything ever sells: odd numbers inside a
name, letters without a vowel, extensions with fewer than 30 reported sales.

## How good it is

The numbers in the model were found on 10,570 sales to end users from 2013 to 2026 that Domain Name Wire reported, and on
27,733 expiring .com names nobody kept. For this test the model knew only sales up to the end of 2024 and had to price
the 1,717 sales of 2025 and 2026, with each sale taken out of the word statistics first:

| On sales it had never seen | Before | Now |
|---|---|---|
| Sales that get a price at all | 53% | 99% |
| Typical miss, up or down | 2.8 times | 1.6 times |
| Within three times the real price | 53% | 80% |
| Real price between low and high | 32% | 57% |
| Typical level against the real price | 0.4 times | 0.8 times |

For nine names both the value from Atom's appraisal tool and the real sale price were published (Domain Name Wire and
DomainInvesting, 2026). The typical miss there was 1.9 times for DropCatch and 1.8 times for Atom. Nine names are too few to
call a winner; they do say the two are in the same class.

What it can't do: say who will want a name and how much they have. Two names that look equally good often sell for prices that
differ five times, and no tool knows which one is which. So use a price as a starting point, not as a promise.

## Where the numbers are

`dropcatch/scoring/price.py` holds the model, `dropcatch/scoring/data/price_model.json` its numbers (no name and no sale is in
it), and `tools/fit_prices.py` finds them again from a list of sales, a list of expiring names and a database with word
statistics. `tests/test_advice.py` checks that better names get better prices.
