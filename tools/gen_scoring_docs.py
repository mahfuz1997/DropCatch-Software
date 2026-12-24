"""Regenerate docs/domain-scoring.md from the factor catalogue: python tools/gen_scoring_docs.py"""
from pathlib import Path

from dropcatch.scoring import FACTORS, PILLARS
from dropcatch.scoring.factors import PILLAR_WEIGHTS, default_weight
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
    "S20": ("Marketplace sold-keyword charts: Afternic monthly top keywords (2025-2026) and Atom's 2025 root-word report",
            ["https://domainnamewire.com/2025/07/08/12-month-analysis-which-keywords-are-most-popular-in-afternic-domain-sales/",
             "https://domainnamewire.com/2025/04/07/agent-jumps-into-top-keywords-at-afternic/",
             "https://tldinvestors.com/2025/12/atom-releases-data-on-the-root-words-that-drove-the-most-sales-in-2025.html",
             "https://www.billhartzer.com/domain-names/the-hidden-pattern-in-afternics-best-selling-domains/"]),
    "S21": ("Lead values by trade and end-user sale reports: what a customer is worth to the business that would buy the name",
            ["https://pipelineon.com/blog/cost-per-lead-by-trade-2026/",
             "https://leadsmartinc.com/news/press-pay-per-call-benchmark-august-2026",
             "https://webfx.com/blog/home-services/home-services-marketing-benchmarks/",
             "https://domainnamewire.com/2026/12/15/twenty-new-end-user-domain-sales-up-to-55000/"]),
    "S22": ("Startup naming studies: word patterns of funded startups and Y Combinator companies, dated suffixes and prefixes",
            ["https://tldinvestors.com/2025/05/forbes-what-5000-startup-domains-reveal-about-naming-in-2025.html",
             "https://hackernoon.com/what-2393-y-combinator-startups-reveal-about-the-future-of-ai",
             "https://dn.org/the-end-of-the-ly-craze-and-the-next-suffix-wave/",
             "https://dn.org/underused-try-get-join-prefixes-in-domain-strategy/",
             "https://news.crunchbase.com/venture/startup-names-trends-cool/"]),
    "S23": ("Psychology of names: processing fluency (Alter & Oppenheimer), sound symbolism, concrete language and recall",
            ["https://www.princeton.edu/news/2006/05/29/study-stock-performance-tied-ease-pronouncing-companys-name",
             "https://ideas.repec.org/a/oup/jconrs/v34y2007i3p406-414.html",
             "https://daily.jstor.org/whats-brand-name-sounds-persuasion",
             "https://www.marketingweek.com/strong-memories-concrete-language/",
             "https://safe-frankfurt.de/de/publikationen/working-papers/details/publicationname/alphabetic-bias-investor-recognition-and-trading-behavior.html"]),
    "S24": ("Expired-auction behaviour: GoDaddy auction fields, bidding, closeouts and auction timing",
            ["https://www.godaddy.com/resources/news/evaluate-expired-domains-godaddy-auctions-revamped-domain-details-page",
             "https://domainnamewire.com/2021/01/15/godaddy-to-change-closeout-auction-pricing/",
             "https://www.namepros.com/blog/who-bids-on-high-value-domain-auctions.1220609/",
             "https://dn.org/expired-auction-volume-curves-when-competition-is-lowest/",
             "https://www.thedomains.com/2018/11/24/you-have-to-pay-attention-to-what-time-you-close-your-auction/"]),
    "S25": ("Expired domains for SEO: Majestic Trust Flow, backlink vetting and Google's 2024 expired-domain abuse policy",
            ["https://de.majestic.com/flow-metric-scores",
             "https://www.domavest.com/2026/08/analyzing-backlink-profiles-for-expired.html",
             "https://developers.google.com/search/blog/2024/03/core-update-spam-policies",
             "https://techcrunch.com/2022/04/23/seo-scammers-buy-expired-domains-vexing-google-trust"]),
    "S26": ("Portfolio economics: sell-through rates, holding costs, break-even pricing, lease-to-own, wholesale vs retail",
            ["https://www.namepros.com/threads/sell-through-rates.1193687/",
             "https://dn.org/break-even-sale-price-in-domain-name-investing-renewal-fees-holding-time-and-target-margin/",
             "https://dn.org/the-hidden-weight-of-carrying-costs-in-domain-name-investing-roi/",
             "https://domainnamewire.com/2026/06/01/lease-to-own-statistics-from-a-large-domain-portfolio/",
             "https://domaindetails.com/kb/domain-investing/wholesale-vs-retail-domain-pricing",
             "https://dnchase.com/article/high-value-liquid-asset-sales-2-letter-and-3-letter-com-price-floors",
             "https://www.afternic.com/legal/agreements/pricing-and-fees"]),
    "S27": ("Market trends: dollar volume over time from NameBio data, extension booms and busts (.ai, .io), market cycles",
            ["https://www.namepros.com/blog/2025-domain-name-market-dollar-volume-trends-based-on-namebio-data.1374269/",
             "https://www.escrow.com/news/articles/ai_domains_triple_in_value",
             "https://www.namepros.com/threads/from-3-010-in-2016-to-just-331-in-2025-jhn-nets-stunning-89-fall.1364513/",
             "https://domainnamewire.com/2026/03/04/escrow-com-released-domain-investment-indexes-for-q3-and-q4/"]),
    "S28": ("Registry lifecycle and drop-catching research: EPP status codes, renewals, re-registration and residual trust",
            ["https://www.icann.org/resources/pages/epp-status-codes-2014-06-16-en",
             "https://www.rfc-editor.org/rfc/rfc8056.html",
             "https://www.usenix.org/conference/usenixsecurity17/technical-sessions/presentation/lauinger",
             "https://www.researchgate.net/publication/324507981_Panning_for_goldcom_Understanding_the_Dynamics_of_Domain_Dropcatching",
             "https://seo.domains/seo-resources/domain-lifecycle/why-some-domains-skip-drop/",
             "https://welivesecurity.com/2018/09/11/abandoning-domain-name-research-shows"]),
    "S29": ("Abuse and reputation: Spamhaus DBL, abuse.ch, abused expired government domains, domain-reputation studies",
            ["https://check.spamhaus.org/faqs/domain-blocklist/", "https://threatfox.abuse.ch/faq/",
             "https://blog.talosintelligence.com/domain-dumpster-diving/",
             "https://www.gamblingnews.com/news/offshore-gambling-sites-nick-expired-gov-domains-to-misdirect-visitors/",
             "https://www.securitee.org/files/domainreputation_oakland2022.pdf"]),
    "S30": ("Disputes and policy: WIPO UDRP statistics and overview 3.0, typosquatting research, reverse hijacking",
            ["https://www.wipo.int/en/web/amc/domain-name-disputes/overview/3.0",
             "https://domainnamewire.com/2026/01/15/wipo-handles-record-number-of-domain-disputes-in-2025/",
             "https://www.ndss-symposium.org/ndss-paper/repairing-trust-in-domain-name-disputes-practices-insights-from-a-quarter-centurys-worth-of-squabbles/",
             "https://domainnamewire.com/2026/01/06/2025-in-review-reverse-domain-name-hijacking/"]),
    "S31": ("Registry pricing and extension risk: premium renewals, price rises, the .io / Chagos question",
            ["https://www.networksolutions.com/blog/why-are-new-tlds-expensive/",
             "https://thedomains.com/2019/01/11/club-domain-registration-renewal-prices-to-rise-in-2019-2020-and-2021",
             "https://www.icann.org/en/blogs/details/the-chagos-archipelago-and-the-io-domain-14-11-2024-en",
             "https://www.eurodns.com/blog/end-of-io-domain"]),
    "S32": ("The Chinese market: pinyin names, lucky and unlucky numbers, short-name price floors",
            ["https://mediaoptions.com/blog/understanding-numeric-domain-value-in-chinese-culture/",
             "https://tldinvestors.com/2019/09/the-best-pinyin-domains.html",
             "https://dn.org/numeric-domains-liquidity-lessons-from-the-chinese-market/",
             "https://qz.com/581248/chinas-latest-investment-craze-is-short-domain-names"]),
    "S33": ("End-user demand datasets: USPTO trademark files, SEC company names, European buyers of generic names",
            ["https://www.uspto.gov/trademarks/trademark-updates-and-announcements/trademark-bulk-data-us-patent-and-trademark-office",
             "https://www.uspto.gov/ip-policy/economic-research/research-datasets/trademark-case-files-dataset",
             "https://www.sec.gov/Archives/edgar/cik-lookup-data.txt",
             "https://www.entrepreneur.com/growing-a-business/why-european-companies-are-buying-up-premium-us-domains/500900"]),
    "S34": ("Academic studies of domain prices: hedonic and regression models of what words, length and meaning are worth",
            ["https://www.researchgate.net/publication/236989855_Valuable_Words_The_Price_Dynamics_of_Internet_Domain_Names",
             "https://link.springer.com/article/10.1007/s11146-016-9547-2", "https://arxiv.org/pdf/2212.08879",
             "https://www.domavest.com/2026/04/using-regression-analysis-to-study.html",
             "https://opensea.io/blog/articles/predicting-ens-domain-value"]),
    "S35": ("Comparable sales: reported-sales archives and how investors use keyword comps",
            ["https://mail.dnjournal.com/archive/domainsales-archive.htm",
             "https://www.namepros.com/blog/number-crunching-looking-beyond-reported-domain-name-sales-volumes.1358364/",
             "https://namebio.com/"]),
    "S36": ("Drop-catching research: how many deleted names are re-registered, and when",
            ["https://www.usenix.org/conference/usenixsecurity17/technical-sessions/presentation/lauinger",
             "https://tobias.lauinger.name/papers/day0-imc2018.pdf",
             "https://compas.cs.stonybrook.edu/~mferdman/downloads.php/WWW18_Panning_for_gold.com_Understanding_the_Dynamics_of_Domain_Dropcatching.pdf"]),
    "S37": ("Keyword demand: registration counts, taken extensions, keyword sales trends and comps",
            ["https://namecheap.com/blog/registration-count-evaluating-domain-names",
             "https://sullysblog.com/why-investors-look-at-registered-tld-count-as-a-domain-signal",
             "https://domainnamewire.com/2025/07/08/12-month-analysis-which-keywords-are-most-popular-in-afternic-domain-sales/",
             "https://pouncedomains.com/blog/using-namebio-comps",
             "https://dn.org/plural-vs-singular-domains-when-each-wins-in-domain-name-investing/"]),
    "S38": ("Closeouts and expired-name stats: price steps, Dynadot revenue and traffic, link checks",
            ["https://domainnamewire.com/2021/01/15/godaddy-to-change-closeout-auction-pricing/",
             "https://www.dynadot.com/help/question/what-is-a-closeout",
             "https://www.dynadot.com/help/question/expired-traffic-stats",
             "https://www.dynadot.com/blog/how-to-evaluate-an-expired-domain",
             "https://www.namepros.com/threads/buying-domain-names-taken-in-multiple-extensions-advantages-value.1292898/"]),
    "S39": ("Disputes, regulation and culture: personal names, gripe sites, restricted words, child safety, translations",
            ["https://www.arnoldporter.com/en/perspectives/publications/2017/05/a-better-udrp-standard-for-personal-names-part-1",
             "https://www.arnoldporter.com/en/perspectives/publications/2017/12/does-sucks-really-suck",
             "https://www.legislation.gov.uk/uksi/2014/3140/schedule/1/part/1/made?view=plain",
             "https://iwf.org.uk/our-services/domain-alerts",
             "https://www.hoganlovells.com/-/media/hogan-lovells/pdf/2017-general-pdfs/versaillesfailstorecoverdomainname.pdf",
             "https://blog.hubspot.com/marketing/international-brand-names",
             "https://cdn.sedo.com/fileadmin/documents/pressdownload/Domain-Market-Study-Q4-2012.pdf"]),
    "S40": ("Investor practice: sell-through, outbound selling, who buys which names",
            ["https://www.namesilo.com/blog/en/domain-name-search/domain-portfolio-sell-through-rate-str-explained",
             "https://www.namepros.com/threads/outbound-selling-process-and-pricing-for-business-names.1241135/",
             "https://domainsherpa.com/andrew-rosener-mediaoptions-inverview/",
             "https://www.namepros.com/threads/how-bulk-dropping-expiring-domains-in-the-same-niches-may-indicate-bad-investments.1353459/",
             "https://domaininvesting.com/successful-end-user-sale-from-start-to-finish/"]),
    "S41": ("Brand-name linguistics: inward consonants, phonotactic probability, repetition, reading",
            ["https://frontiersin.org/articles/10.3389/fpsyg.2015.00585/full",
             "https://scalda.mijn.bsl.nl/phonotactic-probability-of-brand-names-i-d-buy-that/521664",
             "https://link.springer.com/article/10.3758/s13421-013-0368-8",
             "https://ideas.repec.org/a/kap/mktlet/v25y2014i1p13-24.html"]),
    "S42": ("Company names compared with ordinary expiring .coms (own test, December 2026): Y Combinator's company list and "
            "a 2015 Crunchbase export of funded companies. Used for testing only; neither list is shipped",
            ["https://raw.githubusercontent.com/yc-oss/api/main/companies/all.json", "https://github.com/notpeter/crunchbase-data"]),
    "S43": ("Names that say something: benefit-suggesting names are remembered (Keller et al. 1998), real words are recalled "
            "better than made-up ones (Lerman and Garbarino 2002)",
            ["https://www.scinapse.io/papers/2137370768",
             "https://www.bohrium.com/paper-details/recall-and-recognition-of-brand-names-a-comparison-of-word-and-nonword-name-types/812456365703299073-7792"]),
    "S44": ("Word ratings: Glasgow Norms, Lancaster Sensorimotor Norms, humor norms (Engelthaler and Hills 2018)",
            ["https://doi.org/10.3758/s13428-018-1099-3", "https://doi.org/10.3758/s13428-019-01316-z",
             "https://doi.org/10.3758/s13428-017-0930-6"]),
    "S45": ("Brandable marketplaces and spelling: Atom's acceptance guidelines; respelled brand names are chosen less often "
            "(Costello et al. 2023)",
            ["https://helpdesk.atom.com/en/articles/4393395-premium-marketplace-acceptance-guidelines",
             "https://www.ama.org/2023/04/25/lyft-tumblr-flickr-how-do-consumers-respond-to-unconventionally-spelled-brand-names/"]),
    "S46": ("Sound of brand names: ten sensory-marketing findings repeated (Motoki and Iseki 2022), name gender and brand "
            "choice (Pogacar et al. 2021). The effects are small, so the points are too",
            ["https://www.frontiersin.org/articles/10.3389/fcomm.2022.1048896",
             "https://journals.sagepub.com/doi/10.1177/0022242921993060"]),
    "S47": ("What a trade pays for a customer and how many small firms it has: LocaliQ search advertising benchmarks; US Census",
            ["https://localiq.com/blog/search-advertising-benchmarks/", "https://census.gov/library/stories/2025/07/nes-gig-economy.html"]),
    "S48": ("Names with and without bids on the GoDaddy expired-auction lists of 17 and 22 December 2026, compared at equal "
            "score without these parameters", ["https://auctions.godaddy.com/"]),
    "S49": ("The review of December 2026 (own test, 94,493 names): GoDaddy auctions that closed, deleted names that were caught "
            "or not, sales to end users 2012-2026 reported by Domain Name Wire, and company names, each compared with names "
            "of the same kind and length that did not. Used for testing only; none of the lists is shipped",
            ["https://domainnamewire.com/category/domain-sales/", "https://auctions.godaddy.com/"]),
    "S50": ("Words that keep selling (own count, December 2026): the words of 6,940 .com names sold to end users since 2012, as "
            "reported by Domain Name Wire, and of 248,501 .com names from the free daily lists of expired and dropped names of "
            "WhoisFreaks. Only the counts are shipped, no names",
            ["https://domainnamewire.com/category/domain-sales/", "https://github.com/WhoisFreaks/daily-expired-and-dropped-domains"]),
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

This ranks names; it does not price them ([price estimates](price-estimates.md) are a model of their own). Comparable sales
and your own judgement still decide, so the manual checklist at the end is part of the catalogue.

*This file is generated from the code: `python tools/gen_scoring_docs.py`.*

## How the score is built

| Pillar | Share of the name score | What it covers |
|---|---|---|
"""]
    for k, w in PILLAR_WEIGHTS.items():
        o.append(f"| {PILLARS[k][1]} | {w / sum(PILLAR_WEIGHTS.values()) * 100:.0f}% | {DESC[k]} |\n")
    o.append("""| Market signals | added on top (-10 to +25) | registry age, other extensions taken, backlinks, search volume, auction bids, keyword and extension sales (only when known) |
| Investor signals | added on top (-10 to +10) | meaning, sound, word-building, languages and end-user demand; gains shrink as the name score nears 100 |
| Company & brand fit | added on top (-6 to +8) | would a company choose it: imagery, invented names, sound, how funded companies name themselves |
| Buyer demand | added on top (-5 to +6) | the trade behind the name, and name shapes that draw more or fewer bids than the rest of the score expects |
| Sales & economics | added on top (-8 to +1) | price, sell-through and holding-cost estimates from your imported sales history; mostly warnings, since a word's sales upside is already in market signals |
| Risks | subtracted | trademarks, typos, hyphens, digits, negative words, spam history, policy and registry risk |

```
name score = extension share + (length + words + brand shares) x m           0-100, from the name alone
             m = 0.4 + 0.6 x extension/20, so a great word counts for less in a weak extension
score      = name score + investor signals x min(1, (100 - name score)/50)  (gains; losses count in full)
             + (company & brand fit + buyer demand) gains x m x min(1, (100 - name score)/50), losses in full
             + market signals + sales & economics + risks
             above 80 the score bends toward 100 (80 + 20 x tanh((s - 80)/20)) instead of being cut off,
             so strong names with extra evidence (bids, sales) still rank above each other
             a hyphenated name keeps 40% of every point above 50 (on the 17 Dec 2026 GoDaddy list, hyphenated
             .coms scoring 70-89 drew bids as rarely as plain names scoring 40-60); then 0-100
```

Expired-domain SEO buyers pay for an old site's links, not its name. The app works out that value separately, from
Majestic Trust Flow and referring domains (cut 20% for Google's 2024 expired-domain abuse policy) or from the Semrush
Authority Score (5+ gives 48, 10+ 62, 15+ 70, 20+ 76, 25+ 82; +3 for a site 5+ years old, +6 for 15+). Half of the
name's risk points are taken off it, and adult names get none. When that value beats the score above it is used
instead, and the verdict and breakdown say the name is an SEO asset. On the 17 Dec 2026 GoDaddy list, dropped names
with an Authority Score of 10-14 drew bids about as often as names scoring 80-89.

### Company fit and buyer demand are two different questions

The last 333 parameters were tested on names kept back while their points were set. (The ideas themselves came from
studying company lists, so expect a little less on new companies.) How often a better name outscores a worse one, where
50% is chance:

| Test | Before | With them | Difference, 95% range |
|---|---|---|---|
| Startups (Y Combinator) against expiring .coms | 84.5% | 86.4% | +1.6 to +2.1 |
| Funded companies against expiring .coms | 78.0% | 80.3% | +2.1 to +2.5 |
| Names that just drew bids against names that didn't | 89.2% | 89.4% | 0.0 to +0.4 |
| Expiring .coms with and without bids, a later list | 59.2% | 59.5% | -0.1 to +0.9 |
| Other extensions, with and without bids | 83.7% | 83.6% | -0.5 to +0.4 |

So they mostly teach the score what companies like. Any gain in telling which names draw auction bids is too small to be sure of, and none of the
sources ties a parameter to the price an end user paid. Parameters marked *a reasoned guess* start with small points.
When several of them reward the same idea (an image word, a coined ending, one real word), only the strongest gain
and the strongest loss count; a second trade counts at half value. A swear word or a grim word gets no gains here.

### The review of December 2026

All parameters were checked against what really happened to 94,493 names. Rules that pointed the wrong way were changed
(a misspelling penalty that hit brands such as klassroom and uboost, for one), names are read better (short trade words,
towns), and 27 parameters start with another weight than 1. The weights were learned on one half of the names and tried
on the other half; the figures are for the names they were not learned from. How often the better name gets the higher
score, .com only, 50% is chance:

| Test | Before | After |
|---|---|---|
| Closed GoDaddy auctions: names with bids against names without | 58.6% | 59.6% |
| Deleted names: caught within a day against still free | 66.3% | 66.9% |
| Reported sales to end users 2012-2026 against names nobody kept | 86.5% | 88.9% |
| Company names (startups, funded companies) against names nobody kept | 81.8% | 84.8% |

The scale itself stays where it was: the weights were chosen so that as many expiring names reach 50, 62 and 70 as before,
and as many sold names reach 95. Of 60,000 dropped names, 223 reached 62 before and 240 do now, because about 400 more
everyday business words (payroll, trucking, compliance...) count as somebody's trade. A minimum you set keeps its meaning.

### Words that keep selling

`sem_proven_root` compares two counts: how often a word stands in front or at the end of .com names that sold to end users, and
how often it does in names that expire. *Energy* at the end is 9 times as common among the sold ones, *the* in front less
common than among the expired. Only words with three or more sales in that place count, few sales count less, and there is a
bonus only, never a penalty. Names that sold in 2025 and 2026 were judged with the sales until 2024 only, companies with all
of them. Share of two-word .com names that score above the best 1% of two-word names that expired:

| Test | Without | With it |
|---|---|---|
| Sold to end users in 2025 and 2026 (489 names) | 23.9% | 26.2% |
| Company names (4,394 names) | 19.7% | 20.9% |

For auctions, caught names and one-word names it changes next to nothing, and no name in the test reached 95 because of it.
The newest 3,000 .com sales you paste under Research, Sales reports add to the counts, as far as the app may learn from their
source. Not more: daily reports are mostly auctions between investors. As many names with bids at GoDaddy's auctions, added to
the counts in their place, changed nothing in this test, but twelve times their weight undid the gain. A word that only your
sales bring in also has to stand out from chance, by two standard deviations.

A famous trademark, a one-letter misspelling of one, or a brand next to login/shop/pay caps the score at 10. Missing market data never lowers a
score. Number and short-letter names take their brandability from their pattern value. Grades: **A+** 85+,
**A** 75+, **B** 62+, **C** 50+, **D** 35+, **F** below.

Every parameter has a **weight** (1 for most to begin with; 0 turns it off, up to 5) under *Scoring rules* in the app. Weights are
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
* keyword stats: a `keyword` column with `exact_`, `start_`, `end_` and `middle_` `sale_count` / `price_avg` columns,
  and when present `price_max` and `price_stddev` (record sale and price spread) and `1y_sale_count` /
  `5y_sale_count` (the keyword's trend);
* extension stats: an `extension` column with any of the time windows (`all_`, `5y_`, `3y_`, `2y_`, `1y_`, `3m_`,
  `1m_`, `1w_`) and splits (`all_retail_`, `all_wholesale_`) of `sale_count`, `price_sum`, `price_avg`,
  `price_max`, `price_stddev`. Every column is kept, so the extension's history is scored.

The *Sales & economics* parameters turn these into a price estimate (a lognormal fit of the words' sales), a yearly
sell-through rate, expected value per year after renewals, break-even, payback and how long a name can be held.

**Auction files.** The daily GoDaddy list adds bids, price, auction type, end time, page views and Majestic numbers
to every name automatically, and remembers yesterday's bids for the momentum signals. A CSV from another tool can
carry the same columns (`numberOfBids`, `price`, `auctionType`, `auctionEndTime`, `majesticTf`, ...).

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
        w = default_weight(f.id)
        pts = f"{f.points} (weight 0 by default: shows its note, adds no points; see Rules)" if w == 0 else \
            f"{f.points}, times {w:g}" if w != 1 else f.points
        o.append(f"| {i} | **{f.name}** (`{f.id}`) | {f.description} | {pts} | {KINDS[f.kind]} | {srcs} |\n")
    o.append("\n## Sources\n\n")
    for k, (title, urls) in SRC.items():
        o.append(f"* **{k}**: {title}. " + " · ".join(f"<{u}>" for u in urls) + "\n")
    o.append("""
## Bundled data

* English and Spanish word frequencies: [wordfreq](https://github.com/rspeer/wordfreq) 3.1.1 by Robyn Speer, CC BY-SA 4.0.
* Two-word phrase counts: [wordsegment](https://github.com/grantjenks/python-wordsegment) 1.3.1 by Grant Jenks,
  Apache 2.0, derived from Peter Norvig's counts of the Google Web Trillion Word Corpus.
* Cities, towns, counties and islands: [GeoNames](https://www.geonames.org/) via geonamescache, CC BY 4.0.
* Word senses and parts of speech: [WordNet 3.0](https://wordnet.princeton.edu/), Princeton University, WordNet licence.
* Pronunciations: [CMU Pronouncing Dictionary](https://github.com/cmusphinx/cmudict), BSD licence.
* Word classes and ratings: WordNet 3.0, the [Glasgow Norms](https://doi.org/10.3758/s13428-018-1099-3),
  [Lancaster Sensorimotor Norms](https://doi.org/10.3758/s13428-019-01316-z) and
  [humor norms](https://doi.org/10.3758/s13428-017-0930-6), CC BY 4.0.
* Word sentiment: [VADER](https://github.com/cjhutto/vaderSentiment) lexicon, MIT licence.
* German, French, Italian, Portuguese and Dutch word frequencies: wordfreq 3.1.1, CC BY-SA 4.0.
* Offensive words in other languages: [LDNOOBW](https://github.com/LDNOOBW/List-of-Dirty-Naughty-Obscene-and-Otherwise-Bad-Words), CC BY 4.0.
* The word lists in `dropcatch/scoring/lexicon.py` and `investor_lists.py` are hand-made judgement calls based on the sources above. Renewal
  prices there are approximate.

See `dropcatch/scoring/data/NOTICE.md` for the licence terms.
""")
    Path(__file__).resolve().parent.parent.joinpath("docs/domain-scoring.md").write_text("".join(o), encoding="utf-8")
    print(f"wrote docs/domain-scoring.md ({len(FACTORS)} parameters)")


if __name__ == "__main__":
    main()
