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
97,970 expiring .com names from the free daily lists of [WhoisFreaks](https://github.com/WhoisFreaks/daily-expired-and-dropped-domains).
For this test the model knew only sales up to the end of 2024 and had to price the 1,717 sales of 2025 and 2026, with each
sale taken out of the word statistics first:

| On sales it had never seen | Before | Now |
|---|---|---|
| Sales that get a price at all | 53% | 99% |
| Typical miss, up or down | 2.8 times | 1.6 times |
| Within three times the real price | 53% | 79% |
| Real price between low and high | 32% | 56% |
| Typical level against the real price | 0.4 times | 0.8 times |

For nine names both the value from Atom's appraisal tool and the real sale price were published (Domain Name Wire and
DomainInvesting, 2026). The typical miss there was 1.9 times for DropCatch and 1.8 times for Atom. Nine names are too few to
call a winner; they do say the two are in the same class.

What it can't do: say who will want a name and how much they have. Two names that look equally good often sell for prices that
differ five times, and no tool knows which one is which. So use a price as a starting point, not as a promise.

## Checking and correcting it with sales reports

Under Research, Sales reports, the app reads NameHot's new sales by itself, and you paste what else sold on a day. Names and
prices are enough, and several days in one paste are fine. If the venues are in it too, the app can tell which sales were
auctions between investors. The 100 highest sales of each day are kept, on your PC only.

- **The reminder.** Every day at the time you choose, 19:00 by your PC's clock at first, the app asks for the sales of the
  day before: a note in the corner, a number in the menu, a line on Today and, if you use them, one message by Telegram or
  email. In the app it stays until the sales are in, for a week at most. A day without a report can be skipped.
- **The day.** A date in the text decides, and with several days a line with the date above each day's names is enough. A
  table without a date is taken for the latest day that is still missing; click another day under "Still to paste" if it is
  about that one. The app also says when the same sales are already here.
- **NameHot.** [namehot.com](https://namehot.com) collects sales from sellers' posts, marketplaces and auctions. The app reads
  its feed every three hours, twelve lists of its newest sales once a day, and its pages with all sales of an extension when
  they are made anew, about once a week. The first visit takes about three minutes and brings every sale since June 2026. It
  asks for one page every two seconds and for none while a race is near, and a "no" from the site ends the visit until the
  next day. NameHot's rules allow this. They ask that NameHot is named with a link to the page of the sale, that "reported" or
  "last price seen" stays with a price, and that its collection isn't published again, so the sales stay on your PC. A switch
  on the page ends it, and then a button removes them.
- **Each sale once.** The same name at about the same price (5%) within a year is one sale. If NameHot has one that is in your
  reports, your own finds or a file you imported too, it is counted once, and "Closest real sales" names both sources. Remove
  your report, and NameHot's copy counts again.
- **The check.** For every sale the app works out what it would have estimated had this sale been unknown, and shows how far
  off it was, sale by sale, day by day and overall. Auctions between investors and sales under $2,000 don't count: the
  estimate is about someone who wants to use the name. Sales that people post themselves, as many at NameHot are, don't count
  either: those are mostly their best ones, about 70% above the estimates where other sales are close to them.
- **The lesson.** From four days with 100 usable sales on, it looks for a few corrections: the level of all prices, of a kind
  of name, an extension or a topic, and how much a better score is worth. It learns them from the older days and keeps them
  only if they price the newest days better, which it hasn't seen. One correction never more than halves or doubles a price,
  newer sales count more, and what it learned is dropped again once it no longer helps. Plain statistics, no AI service. The
  same sales then also count in the score's own daily learning, and their words among the words that keep selling, which
  get a bonus in the score.
- **The switch.** Each source has one: "Learn from these sales". It is off at first for NameBio, whose terms ask for its
  written permission before anything learns from its sales, and for Domain Name Wire, whose terms ask for it before a
  program uses its site. NameBio also reports sales to NameHot: those follow NameBio's switch. The check works without it.
  Once you switch it on it stays on, and the sales you added before count too.

Tried on made-up reports of 100 sales a day: with prices that hadn't changed it changed nothing in 48 lessons. With all prices
28% lower it was off by a quarter of that after 16 days. A change in one kind of name only takes longer to show, because a day
holds few of each.

## Where the numbers are

`dropcatch/scoring/price.py` holds the model, `dropcatch/scoring/data/price_model.json` its numbers (no name and no sale is
in it), and `tools/fit_prices.py` finds them again from a list of sales, a list of expiring names and a database with word
statistics. `tests/test_advice.py` checks that better names get better prices. The reader of the reports and the check are
in `dropcatch/salesreport.py`, the daily visit to NameHot in `dropcatch/namehot.py`, the lessons in
`dropcatch/scoring/lessons.py`.
