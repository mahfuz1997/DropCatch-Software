"""Regenerate docs/domain-scoring.md from the factor catalogue: python tools/gen_scoring_docs.py"""
from pathlib import Path

from dropcatch.scoring import FACTORS, PILLARS
from dropcatch.scoring.factors import PILLAR_WEIGHTS
from dropcatch.scoring.service import METRIC_SYNONYMS

SRC = {
    "S1": ("Dynadot: What makes a domain valuable", ["https://www.dynadot.com/hub/domain-investing/what-makes-domain-valuable"]),
    "S2": ("GoDaddy: How the domain value appraisal works; Pearl Street Ventures: GoDaddy appraisal vs EstiBot",
           ["https://www.godaddy.com/resources/news/godaddys-domain-value-appraisal",
            "https://pearlstreetventures.com/blog/godaddy-appraisal-vs-estibot-accuracy"]),
    "S3": ("Namefi: short LLLL and numeric domains in the Chinese market; SullysBlog: chip domains; seo.domains: LLL.com premiums",
           ["https://namefi.io/r/en/blog/short-llll-and-numeric-domains-chinese-market",
            "https://www.sullysblog.com/domain-name-dictionary/chip-domains",
            "https://seo.domains/seo-resources/premium-domains/lllcom-three-letter-premium-domains/"]),
    "S4": ("Domaincracy: Domain evaluation and appraisal", ["https://domaincracy.com/blog/domain-evaluation-appraisal"]),
    "S5": ("Pearl Street Ventures: premium domain value factors; seo.domains: premium domain liquidity; NamePros: what the first 500 sales taught me about liquidity",
           ["https://pearlstreetventures.com/blog/premium-domain-pricing-value-factors",
            "https://seo.domains/seo-resources/premium-domains/premium-domain-liquidity/",
            "https://www.namepros.com/blog/what-the-first-500-sales-taught-me-about-domain-liquidity.1395363/"]),
    "S6": ("DNJournal year-to-date sales charts; Domaindetails: preparing to invest in domain names",
           ["https://www.dnjournal.com/ytd-sales-charts-working.htm",
            "https://domaindetails.com/kb/domain-investing/preparing-to-invest-in-domain-names"]),
    "S7": ("seo.domains: LLLL.com four-letter premium domains", ["https://seo.domains/seo-resources/premium-domains/llllcom-four-letter-premium-domains/"]),
    "S8": ("Domain Value Estimator: Rate my domain name (radio test, pronounceability); Domaindetails: how to choose a domain name",
           ["https://domainvalueestimator.com/blog/rate-my-domain-name",
            "https://domaindetails.com/kb/getting-started/how-to-choose-domain-name"]),
    "S9": ("Domain Name Wire: an expired-domain metric investors use; SullysBlog: registered TLD count as a signal",
           ["https://domainnamewire.com/2019/02/25/expired-domain-metric/",
            "https://sullysblog.com/why-investors-look-at-registered-tld-count-as-a-domain-signal"]),
    "S10": ("Brandbulb: How EstiBot values domains; Domaindetails: brandable value, end users vs domainers; NamePros: multi-word names, prefixes and suffixes",
            ["https://brandbulb.com/blog/how-estibot-values-domains/",
             "https://domaindetails.com/kb/domain-investing/brandable-domain-names-value",
             "https://domaindetails.com/kb/domain-investing/selling-endusers-vs-domainers",
             "https://www.namepros.com/threads/beyond-the-single-word-unlocking-profit-in-multi-word-domain-names.1369615/",
             "https://www.namepros.com/blog/the-popularity-of-the-prefix-my-and-a-look-at-domain-name-prefixes-and-suffixes-in-general.1313643/"]),
    "S11": ("GoDaddy: domain investing pitfalls; Domaindetails and DN.org: common domain buying mistakes",
            ["https://www.godaddy.com/resources/skills/domain-investing-pitfalls",
             "https://domaindetails.com/kb/domain-investing/common-domain-buying-mistakes",
             "https://dn.org/literally-everything-you-need-to-know-about-domain-buying-mistakes/"]),
    "S12": ("NamePros: should repeated letters be avoided in two-word names? (no consensus)",
            ["https://www.namepros.com/blog/should-repeated-letters-be-avoided-in-two-word-domain-names.1395266/",
             "https://www.namepros.com/threads/consecutive-same-letters-question.488733/"]),
    "S13": ("Media Options and Domain Holdings: numeric domain value in Chinese culture",
            ["https://mediaoptions.com/blog/understanding-numeric-domain-value-in-chinese-culture/",
             "https://www.domainholdings.com/numeric-domains-chinese-culture-and-how-you-can-profit-with-domains/"]),
    "S14": ("DNJournal 2026 weekly sales reports (trend terms such as AI and agents)",
            ["https://www.dnjournal.com/archive/domainsales/2026/0909.htm"]),
    "S15": ("DN.org: geo domains and city + service naming; Media Options: local domain value",
            ["https://dn.org/geo-domains-cityservice-naming-and-local-lead-value",
             "https://mediaoptions.com/blog/local-domain-value-what-go-daddys-acquisition-of-locu-tells-us-about-local-domains/"]),
    "S16": ("seo.domains: pre-purchase due diligence and risks of expired domains; Domaindetails: expired domain risks",
            ["https://seo.domains/seo-resources/due-diligence-framework/pre-purchase-due-diligence-checklist/",
             "https://seo.domains/seo-resources/expired-domain-fundamentals/risks-buying-expired-domains/",
             "https://domaindetails.com/kb/domain-investing/expired-domain-risks"]),
    "S17": ("Wikipedia: domain drop catching and drop lists; 'Game of Registrars' drop-catch study (arXiv 1706.09335)",
            ["https://en.wikipedia.org/wiki/Domain_drop_catching", "https://en.wikipedia.org/wiki/Domain_name_drop_list",
             "https://arxiv.org/pdf/1706.09335"]),
    "S18": ("Aggregated retail sales statistics per keyword and per extension (NameBio stats files, December 2026). Used to "
            "check the built-in extension table, keyword lists and penalties; the data itself is not shipped. You can "
            "import your own copy to score with it", ["https://namebio.com/"]),
    "S19": ("GoDaddy Auctions public expired-auction inventory, 17 December 2026 (1,097,969 names): bid rates by name "
            "type, length and word count, used to check the short-name, numeric, brandable and word-count points",
            ["https://auctions.godaddy.com/"]),
}
KINDS = {"auto": "from the name", "lookup": "free registry lookup", "import": "imported data", "manual": "your own check"}
DESC = {"extension": ".com first, then .ai/.org/.net/.io/.co; liquidity and renewal cost",
        "length": "characters, words, syllables",
        "words": "real words and phrases, commercial keywords, cities, numeric and short-letter value",
        "brand": "pronounceability, radio test, rhythm, coined names"}


def main() -> None:
    o = [f"""# Domain scoring: {len(FACTORS)} parameters domain investors use

DropCatch scores every name from 0 to 100 the way a domain investor would judge it, so you only catch
names you can resell. Scoring runs **offline**: no AI, no paid service, no account. It uses the name itself, word
and phrase data bundled with the app, and optional free registry (RDAP) lookups. Numbers from other tools
(backlinks, search volume, CPC, sales statistics) can be imported and are used too.

This ranks names; it does not price them. Comparable sales and your own judgement still decide, so the manual
checklist at the end is part of the catalogue.

*This file is generated from the code: `python tools/gen_scoring_docs.py`.*

## How the score is built

| Pillar | Share of the name score | What it covers |
|---|---|---|
"""]
    for k, w in PILLAR_WEIGHTS.items():
        o.append(f"| {PILLARS[k][1]} | {w / sum(PILLAR_WEIGHTS.values()) * 100:.0f}% | {DESC[k]} |\n")
    o.append("""| Market signals | added on top (-10 to +25) | registry age, other extensions taken, backlinks, search volume, keyword and extension sales (only when known) |
| Risks | subtracted | trademarks, typos, hyphens, digits, negative words, spam history |

```
name score = extension share + (length + words + brand shares) x m           0-100, from the name alone
             m = 0.4 + 0.6 x extension/20, so a great word counts for less in a weak extension
score      = name score + market signals + risks, clamped to 0-100
```

A famous trademark, or a one-letter misspelling of one, caps the score at 10. Missing market data never lowers a
score. Number and short-letter names take their brandability from their pattern value. Grades: **A+** 85+,
**A** 75+, **B** 62+, **C** 50+, **D** 35+, **F** below.

Every parameter has a **weight** (default 1; 0 turns it off, up to 5) under *Scoring rules* in the app. Weights are
stored in your own database and apply everywhere. `tests/test_scoring_calibration.py` holds names investors broadly
agree on; run it after changing weights in the code.

### Use it to catch only good names

* *Domain scoring* screen: paste a drop list or open a `.txt`, `.csv` or `.zip`, filter by score, type and
  extension, open any score to see why, and send the names you want to *Auto-register* or a race.
* *Only auto-register good names* makes every auto-register watch skip names below your minimum (a watch can set its
  own). Skipped names are still watched and you are still emailed when they drop.
* Command line: `dropcatch score -f drops.zip --min 62 --top 200 > shortlist.csv`;
  `dropcatch score --explain example.com` for the breakdown.

### Importing data

**Per-domain numbers** (Domain scoring → *Add numbers from other tools*, or `dropcatch score --metrics file.csv`): a CSV
with a `domain` column and any of these headers:

| Number | Accepted headers |
|---|---|
""")
    for k, v in METRIC_SYNONYMS.items():
        o.append(f"| {k} | {', '.join(v)} |\n")
    o.append("""
**Sales statistics** (Domain scoring → *Real sales statistics*, or `dropcatch score --sales file.csv`):
* keyword stats: a `keyword` column with `exact_`, `start_`, `end_` and `middle_` `sale_count` / `price_avg` columns;
* extension stats: an `extension` column with `1y_sale_count`, `1y_price_avg`, `all_retail_price_avg`,
  `all_wholesale_price_avg`.

NameBio's keyword and extension stats files have this layout. The data stays in your database; import only files you are
licensed to use.

## The parameters
""")
    cat = None
    for i, f in enumerate(FACTORS, 1):
        if f.category != cat:
            cat = f.category
            o.append(f"\n### {cat}\n\n| # | Parameter | How it's measured | Points | Data | Sources |\n|---|---|---|---|---|---|\n")
        srcs = " ".join(f"[{s}](#sources)" for s in f.source.split())
        o.append(f"| {i} | **{f.name}** (`{f.id}`) | {f.description} | {f.points} | {KINDS[f.kind]} | {srcs} |\n")
    o.append("\n## Sources\n\n")
    for k, (title, urls) in SRC.items():
        o.append(f"* **{k}**: {title}. " + " · ".join(f"<{u}>" for u in urls) + "\n")
    o.append("""
## Bundled data

* English and Spanish word frequencies: [wordfreq](https://github.com/rspeer/wordfreq) 3.1.1 by Robyn Speer, CC BY-SA 4.0.
* Two-word phrase counts: [wordsegment](https://github.com/grantjenks/python-wordsegment) 1.3.1 by Grant Jenks,
  Apache 2.0, derived from Peter Norvig's counts of the Google Web Trillion Word Corpus.
* Cities of 100,000+ people: [GeoNames](https://www.geonames.org/) via geonamescache, CC BY 4.0.
* The word lists in `dropcatch/scoring/lexicon.py` are hand-made judgement calls based on the sources above. Renewal
  prices there are approximate.

See `dropcatch/scoring/data/NOTICE.md` for the licence terms.
""")
    Path(__file__).resolve().parent.parent.joinpath("docs/domain-scoring.md").write_text("".join(o), encoding="utf-8")
    print(f"wrote docs/domain-scoring.md ({len(FACTORS)} parameters)")


if __name__ == "__main__":
    main()
