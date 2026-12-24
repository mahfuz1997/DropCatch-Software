# Domain scoring: 666 parameters domain investors use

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
| Extension | 27% | .com first, then .ai/.org/.net/.io/.co; liquidity and renewal cost |
| Length & shape | 13% | characters, words, syllables |
| Words & meaning | 47% | real words and phrases, commercial keywords, cities, numeric and short-letter value |
| Brandability | 13% | pronounceability, radio test, rhythm, coined names |
| Market signals | added on top (-10 to +25) | registry age, other extensions taken, backlinks, search volume, auction bids, keyword and extension sales (only when known) |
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
| backlinks | backlinks, bl, links, external links, majestic bl, total backlinks, majesticbacklinks |
| ref_domains | ref_domains, referring domains, rd, refdomains, ref domains, domain pop, dp, majesticreferringdomains |
| search_volume | semrushsearchvolume, search_volume, search volume, volume, sv, searches, monthly searches, avg monthly searches |
| cpc | semrushcpc, cpc, cost per click, top of page bid (high range), avg cpc |
| archive_year | archive_year, wayback, wb, archive, birth, first seen, aby, archive birth year |
| snapshots | snapshots, wayback snapshots, archive snapshots, acr |
| comps | comps, comparable, comparables, comparable sales, namebio |
| tld_count | tld_count, tld, tlds, tld count, tlds registered, extensions, exactmatchtlds |
| traffic | traffic, visits, type-in, type in traffic, monthly visits |
| appraisal | appraisal, estibot, godaddy appraisal, gdv, value, valuation, govalue |
| end_users | end_users, end users, businesses, companies, buyers |
| authority | authority, da, dr, domain authority, domain rating, cf |
| trust_flow | trust_flow, tf, trust flow, majestictf, majestic tf |
| last_sale | last_sale, last sale, sale price, sold, previous sale |
| backorders | backorders, backorder, bids, bidders |
| spam_score | spam_score, spam score, spam |
| blacklisted | blacklisted, blacklist, blocklisted, unsafe |
| trademark | trademark, tm, tm conflict |
| bids | numberofbids, number of bids, bid count, auction bids |
| auction_price | auction_price, price, current price, auction price, current bid, min bid |
| pageviews | pageviews, page views |
| listed_age | listed_age, domainage, domain age, age |
| auction_type | auction_type, auctiontype, auction type, listing type |
| auction_end | auction_end, auctionendtime, auction end, end time, ends |
| authority_score | authority_score, authority score, semrushas |
| keyword_regs | keyword_regs, keywordregistrations, keyword registrations |
| developed_tlds | developed_tlds, developedtlds, developed tlds |
| tm_count | tm_count |
| sec_count | sec_count |
| tm_growth | tm_growth |
| zone_count | zone_count |
| prefixed_taken | prefixed_taken |
| alt_tld_active | alt_tld_active |
| pbn_share | pbn_share |
| topic_drift | topic_drift |
| spam_content | spam_content |
| churn | churn |
| catch_history | catch_history |
| cert_count | cert_count |
| dangling | dangling |
| ex_gov | ex_gov |
| cluster_size | cluster_size |
| malware_months | malware_months |
| dbl_listed | dbl_listed |
| disposable_email | disposable_email |
| brand_ppc | brand_ppc |
| tranco_near_rank | tranco_near_rank |
| tld_abuse_rate | tld_abuse_rate |
| tm_after_creation | tm_after_creation |
| renewal_price | renewal_price |
| reserved | reserved |
| pattern_change_3y | pattern_change_3y |
| portfolio_share | portfolio_share |
| portfolio_avg_renewal | portfolio_avg_renewal |
| best_tld | best_tld |
| unsold_drops | unsold_drops |
| acq_cost | acq_cost |
| hours_left | hours_left |
| days_seen | days_seen |
| prev_bids | prev_bids |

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

### Extension

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 1 | **Extension tier** (`ext_tier`) | .com is worth most; then .ai, .io, .net, .org, .co; most new extensions sell rarely. | 0 to 16 | from the name | [S1](#sources) [S2](#sources) [S6](#sources) |
| 2 | **Aftermarket liquidity of the extension** (`ext_liquidity`) | How easily names in this extension resell to investors (wholesale) and end users. | 0 to 4 | from the name | [S5](#sources) [S6](#sources) |
| 3 | **Renewal cost (carrying cost)** (`ext_renewal`) | Expensive yearly renewals eat into profit while you wait for a buyer. | 0 to -3 | from the name | [S11](#sources) |
| 4 | **Restricted extension** (`ext_restricted`) | Extensions that require local presence shrink the pool of buyers. | 0 or -2 | from the name | [S6](#sources) |
| 5 | **Domain hack** (`ext_hack`) | The name and extension read as one word (e.g. instagr.am). A niche, but real, buyer pool. | 0 or +3 | from the name | [S6](#sources) |
| 6 | **Extension matches the topic** (`ext_keyword_match`) | A topical extension that fits the keyword (e.g. pizza.menu, solar.energy). | 0 or +2 | from the name | [S6](#sources) |

### Length & shape

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 7 | **Length of the name** (`len_chars`) | Shorter names are rarer, easier to remember and sell more often. | 15 (1-3 chars) down to 0 (19+) | from the name | [S1](#sources) [S2](#sources) [S4](#sources) [S9](#sources) |
| 8 | **Number of words** (`len_words`) | One or two words is the sweet spot. Three-word .coms draw bids a third as often as two-word ones; four or more rarely sell. Taken straight off the score. | 0, -10 (three), -15 (four), -20 (five or more) | from the name | [S4](#sources) [S10](#sources) [S19](#sources) |
| 9 | **Syllables** (`len_syllables`) | Fewer syllables are easier to say and remember. | +2 to -2, times 0.75 | from the name | [S8](#sources) |
| 10 | **Total typed length** (`len_total`) | Name plus extension; very long addresses are rarely typed. | 0 or -2 | from the name | [S8](#sources) |
| 11 | **Three or more identical characters in a row** (`len_repeats`) | Hard to read in word names (e.g. 'baaad'); fine in numeric and letter patterns. | 0 or -2 | from the name | [S12](#sources) |

### Numeric names

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 12 | **Digits in a numeric name** (`num_length`) | NN and NNN .coms are scarce and liquid; value falls quickly after four digits. | 25 (1-2 digits) down to 1 (7+) | from the name | [S3](#sources) [S13](#sources) [S19](#sources) |
| 13 | **Number or letter name outside .com** (`pattern_not_com`) | NNNN and LLLL value is almost entirely a .com market; the same pattern in .net or .org sells for a fraction. | 0 or -10 (-5 for .ai/.io/.co/.cn) | from the name | [S3](#sources) [S13](#sources) |
| 14 | **Lucky 8s** (`num_eights`) | 8 sounds like 'prosper' in Chinese; more 8s, higher value with Chinese buyers. | +2 per 8, up to +6 | from the name | [S13](#sources) |
| 15 | **Unlucky 4s** (`num_fours`) | 4 sounds like 'death' in Chinese; buyers avoid it. | -3 per 4, down to -9 | from the name | [S13](#sources) |
| 16 | **Leading zero** (`num_leading_zero`) | Numbers that start with 0 are usually worth less. | 0 or -4 | from the name | [S13](#sources) |
| 17 | **Repeating digit pattern** (`num_pattern`) | All-same (8888), pairs (1188) and alternating (1212) digits are prized. | +3 to +5 | from the name | [S13](#sources) |
| 18 | **Sequential digits** (`num_sequence`) | Runs like 123 or 9876 are memorable. | 0 or +3 | from the name | [S13](#sources) |
| 19 | **Palindrome** (`palindrome`) | Reads the same both ways (1221, abba): a small memorability boost. | 0 or +1 | from the name | [S12](#sources) |

### Short letter names

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 20 | **Short name (LL / LLL / LLLL, or letters and digits)** (`short_length`) | Two- and three-character names are finite and always in demand; four-letter .coms are plentiful but liquid (over half of those in a day's expired auctions draw bids). | 25 / 22 / 10 (letters and digits: 25 / 22 / 5) | from the name | [S3](#sources) [S7](#sources) [S19](#sources) |
| 21 | **Premium letters (Western buyers)** (`short_premium_letters`) | Letters common in acronyms and brands (A-I, L-P, R-T) are worth more. | 0 to +4 | from the name | [S3](#sources) [S7](#sources) |
| 22 | **Weak letters** (`short_weak_letters`) | J, K, Q, V, W, X, Y and Z lower demand among Western buyers. | -1 each, down to -4 | from the name | [S3](#sources) [S7](#sources) |
| 23 | **Chinese premium ('chips')** (`short_chips`) | Four-letter names with no vowels and no V suit Chinese pinyin initials, a deep wholesale market. | 0 or +4 | from the name | [S3](#sources) |
| 24 | **Pronounceable four letters (CVCV)** (`short_cvcv`) | Four letters that say like a word (e.g. 'kivo') double as brandables. | 0 or +6 | from the name | [S7](#sources) [S8](#sources) |
| 25 | **Repeating letter pattern** (`short_pattern`) | AAAA, ABAB and AABB letter patterns have collector appeal. | 0 or +2 | from the name | [S3](#sources) |

### Words & meaning

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 26 | **Single dictionary word** (`word_single`) | One real, common word is the classic premium name. A grammar word (their, were) is one that nobody can own: +8. | +8 to +18, times 1.5 | from the name | [S1](#sources) [S2](#sources) [S10](#sources) |
| 27 | **Every part is a real word** (`word_all_recognised`) | Two or three real words. Full points when they form a real phrase, fewer when one word at least gives the name a buyer (an industry keyword, a city, a brand prefix/suffix); random pairs like clothswait get almost nothing. | 0 to +8, times 1.5 | from the name | [S10](#sources) |
| 28 | **Real phrase people use** (`word_phrase`) | The words form a phrase people actually search and write (car insurance, coffee shop), measured against counts from a web-scale corpus. Phrases rank as keywords and have obvious buyers. With a grammar word in it (are air, for cameras) the counts come from running text and say less: +2, unless they are very high (for sale). | +2 to +7, times 0.85 | from the name | [S1](#sources) [S10](#sources) [S49](#sources) |
| 29 | **How common the words are** (`word_commonness`) | Everyday words have more buyers than obscure ones. | +5 to -2, times 0.7 | from the name | [S1](#sources) [S10](#sources) |
| 30 | **Grammar word** (`word_function`) | their, were, quite: frequent words with no subject, alone, leading a name (areair, orgift) or ending it. Nouns and verbs a business could be named after sell far better. In the middle of a name they cost nothing: such names are sold and bid on as often as their score says. | 0 to -12 | from the name | [S1](#sources) [S10](#sources) [S49](#sources) |
| 31 | **Inflected word form** (`word_inflected`) | Past tenses (passed, yanked) and adverbs (kindly) make weak names; the base form (pass, kind) sells better. | -3 to -8 | from the name | [S10](#sources) [S11](#sources) |
| 32 | **No obvious buyer** (`word_no_buyer`) | Two or more words with no industry keyword, city or brand convention: who would buy it? (e.g. clothswait, tulipstrip). | 0 or -4 | from the name | [S5](#sources) [S10](#sources) |
| 33 | **Words don't form a phrase** (`word_not_phrase`) | A keyword plus an unrelated word (solarwandering, windcompliant) isn't something anyone searches for. Exempt: city + service, brand prefixes/suffixes (getbloom, bloomhq), two brand words (bluestar), and pairs whose words both sell in those positions (when sales statistics are imported). | 0 or -4 | from the name | [S10](#sources) |
| 34 | **Obscure word** (`word_rarest`) | One rare word drags a combination down. | 0 or -3, times 0.4 | from the name | [S10](#sources) |
| 35 | **Commercial keyword** (`word_commercial`) | Words from industries with strong advertising value (finance, insurance, legal, health, real estate, AI...). In 6,972 names deleted on 22 Dec 2026, those with such a word were caught a quarter less often than their scores said, and GoDaddy bids agreed, so it counts for less than it used to. | +1 to +4, times 0.4 | from the name | [S1](#sources) [S2](#sources) [S4](#sources) [S10](#sources) |
| 36 | **Two commercial keywords** (`word_two_commercial`) | Keyword + keyword in money industries (e.g. car + insurance). | 0 or +1, times 0.7 | from the name | [S10](#sources) |
| 37 | **Trending term** (`word_trending`) | Terms in rising sectors (AI, agents, robotics, energy, biotech...). | 0 or +3 | from the name | [S6](#sources) [S14](#sources) |
| 38 | **Stutter** (`word_stutter`) | A word that repeats the end of the one before (downloadload, homelessless, leisuresure) reads as a typo. None of 80 such names in GoDaddy's 17 Dec expiring list drew a bid. | 0 or -10 | from the name | [S1](#sources) |
| 39 | **Crowded trend** (`word_crowded`) | Names built on today's buzzwords (...ai, ...hub, ...labs, smart..., solar...) flood the drop lists. In GoDaddy's expiring auctions, 'ai' compounds drew about a sixth of the bids of names with the same score, and other buzzword or startup-suffix compounds under half; plain two-word names drew as expected. | 0, -6 or -14, times 0.4 | from the name | [S6](#sources) [S14](#sources) |
| 40 | **Fading fad** (`word_fading`) | Terms whose moment has passed (NFT, metaverse...). | 0 or -4 | from the name | [S14](#sources) |
| 41 | **City name** (`geo_city`) | A real city: bigger cities have more local businesses to buy the name. | +2 to +4 | from the name | [S15](#sources) |
| 42 | **City + service** (`geo_service`) | City plus a local service (DallasRoofing) converts well for lead generation. Full points for a city and a trade that buys leads (roofing, law, insurance), fewer for other services of the City + service tab and for smaller towns, counties and islands. In GoDaddy auctions that closed on 17-18 and 22-23 Dec 2026 such names drew twice the bids their scores promised, and 1.4 times as many reported end-user sales as expected, but those that dropped were seldom caught. | 0 or +2 to +5 | from the name | [S15](#sources) |
| 43 | **Country or US state** (`geo_place`) | Country and state names attract tourism, media and government buyers. A small plus: such names are neither sold nor bid on more often than others of the same kind and length. | 0 or +1 | from the name | [S15](#sources) [S49](#sources) |
| 44 | **Plural form** (`word_plural`) | The singular usually sells for more than the plural, though plurals sell just as often. | 0 or -0.5 | from the name | [S11](#sources) [S49](#sources) |
| 45 | **Spanish word** (`word_spanish`) | A common Spanish word reaches a 500-million-speaker market. | 0 or +6 | from the name | [S6](#sources) |
| 46 | **Startup-style prefix** (`prefix_good`) | get-, try-, go-, use-, join-, hey-: accepted brand conventions. | 0 or +1 | from the name | [S10](#sources) |
| 47 | **Weak prefix** (`prefix_weak`) | best-, top-, cheap-, free-, i-, e- read as spammy or dated. | 0 or -2, times 0.85 | from the name | [S11](#sources) |
| 48 | **Startup-style suffix** (`suffix_good`) | -hq, -app, -labs, -hub, -ly, -ify: accepted brand conventions. | 0 or +1 | from the name | [S10](#sources) |
| 49 | **Weak suffix** (`suffix_weak`) | -llc, -zone, -guru, -4u, -247 lower a name's value, -usa, -web, -inc a little. -online, -world, -city and -central cost nothing: they sell at least as often as other names of the same length. | 0, -0.5 or -3 | from the name | [S11](#sources) [S49](#sources) |
| 50 | **Year or date** (`word_year`) | A year ties the name to a moment that passes. | 0 or -3 | from the name | [S11](#sources) |
| 51 | **Slang spelling** (`word_slang`) | kwik, xpress, boyz, luv: buyers must remember an odd spelling. | 0 or -4 | from the name | [S8](#sources) [S11](#sources) |
| 52 | **Very long word** (`word_longest`) | A single word of 12+ letters is hard to type correctly. | 0 or -1 | from the name | [S8](#sources) |

### Brandability

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 53 | **Pronounceable** (`brand_pronounce`) | Letter sequences that sound like English say and spell easily. | 0 to +6, times 1.45 | from the name | [S7](#sources) [S8](#sources) |
| 54 | **Radio test** (`brand_radio`) | Hear it once, type it right: no digits, hyphens, odd spellings or doubled letters at a join. | 0 or +4, times 0.4 | from the name | [S8](#sources) |
| 55 | **Pleasant letter rhythm** (`brand_cv`) | Alternating consonants and vowels (CVCV, CVCVC) give invented names a natural flow. | 0 or +3, times 0.55 | from the name | [S8](#sources) |
| 56 | **Hard consonant cluster** (`brand_cluster`) | Four or more consonants in a row are hard to say (e.g. 'strpl'). | 0 or -3 | from the name | [S8](#sources) |
| 57 | **Vowel balance** (`brand_vowel_ratio`) | Too few or too many vowels makes a name awkward. | 0 or -2 | from the name | [S8](#sources) |
| 58 | **Invented but sayable** (`brand_invented`) | A coined word that sounds right (Zillow, Hulu) is a brandable: start-ups buy these. | 0 or +4 | from the name | [S7](#sources) [S8](#sources) [S10](#sources) |
| 59 | **Brandable ending** (`brand_ending`) | Invented names ending in -ly, -ify, -io, -oo, -a, -o, -ix, -ex follow familiar brand patterns. | 0 or +1 | from the name | [S10](#sources) |
| 60 | **Doubled letter at a join** (`brand_junction`) | visittexas: the shared letter at the join invites typos. | 0 or -1 | from the name | [S12](#sources) |
| 61 | **Alliteration** (`brand_alliteration`) | Words that start with the same sound (PayPal, Coca-Cola) stick in memory. | 0 or +2 | from the name | [S8](#sources) |
| 62 | **Rhyme** (`brand_rhyme`) | Words that rhyme (FitBit, HotShot) are memorable. | 0 or +2 | from the name | [S8](#sources) |
| 63 | **Look-alike characters** (`brand_lookalike`) | l/1, o/0 and 'rn'/'m' get misread. | 0 or -1 | from the name | [S8](#sources) |
| 64 | **Hard-to-spell letters in a coined name** (`brand_hard_letters`) | Q, X, Z and J in invented names add spelling doubt. | -1 each, down to -3, times 0.75 | from the name | [S8](#sources) |

### Risks

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 65 | **Contains a famous brand** (`risk_trademark`) | A distinctive trademark in the name invites a UDRP complaint and loss of the domain. | -40 and the score is capped at 10 | from the name | [S16](#sources) [S11](#sources) |
| 66 | **Misspelling of a famous brand** (`risk_trademark_typo`) | Typosquatting a brand (gooogle, amazom) is the clearest UDRP loss. | -40 and the score is capped at 10 | from the name | [S16](#sources) |
| 67 | **Misspelling of a common word** (`risk_typo`) | A slip inside a longer word (sheduled, insurnace, newspapor) has little end-user value: a letter left out, doubled or swapped is what people mistype. Short names, and a letter added or changed at the start or end (gcheck, uboost, pictory), are how many brands are made: they lose nothing. | 0, -5 or -25 | from the name | [S11](#sources) [S19](#sources) [S49](#sources) |
| 68 | **Hyphens** (`risk_hyphen`) | A hyphenated name is worth a fraction of the unhyphenated one. | -8 (one) or -15 (two or more); -50 if it splits one word | from the name | [S11](#sources) [S8](#sources) |
| 69 | **Digits mixed with letters** (`risk_mixed_digits`) | Letters plus numbers fail the radio test (except well-known forms like 247 or 360). | 0 or -6 | from the name | [S11](#sources) [S8](#sources) |
| 70 | **Digits standing in for words** (`risk_digit_words`) | 4u, 2day, b4: the listener can't tell how to spell it. | 0 or -5 | from the name | [S11](#sources) [S8](#sources) |
| 71 | **Adult term** (`risk_adult`) | Adult keywords sell for high prices, but many marketplaces, ad networks and payment processors refuse them, so fewer buyers can act. Set the weight to 0 if adult names are your niche. | 0 or -3 | from the name | [S11](#sources) [S18](#sources) |
| 72 | **Swear word** (`risk_profanity`) | Swear words shut out nearly every business buyer, marketplace and ad network, and unlike adult terms there is no niche that pays for them: NameBio shows a few dozen sales ever. | 0 or -25 | from the name | [S11](#sources) |
| 73 | **Negative meaning** (`risk_negative`) | Words like death, scam, hate, fail put buyers off. | 0 or -8 | from the name | [S11](#sources) |
| 74 | **Regulated industry** (`risk_regulated`) | Gambling, cannabis and pharmacy buyers need licences and face ad bans. Retail prices are strong (casino, poker), so this is a small deduction for the narrower buyer pool. | 0 or -1 | from the name | [S11](#sources) [S18](#sources) |
| 75 | **Prescription drug** (`risk_rx_drug`) | Valium, Xanax, tramadol: the words of spam pharmacies. Brand names are trademarks, and every such name faces ad bans and pharmacy licensing, so no legitimate buyer pays for one. | 0 or -15 | from the name | [S11](#sources) [S18](#sources) |
| 76 | **Unintended reading** (`risk_hidden_word`) | Words can run together into something else (penisland, expertsexchange). | 0 or -8 | from the name | [S12](#sources) |
| 77 | **Unpronounceable random letters** (`risk_gibberish`) | Five or more letters that don't say like a word (fjkqwz): no end user wants them. Five and six letters in .com lose less: about a third of those checked from 22 Dec 2026 were caught within a day, mostly as Chinese initials. | -6 (5-letter .com), -10 (6-letter .com), else -15 | from the name | [S8](#sources) [S11](#sources) |
| 78 | **Too long to be practical** (`risk_too_long`) | Over 20 characters: almost no buyers. | 0 or -8 | from the name | [S4](#sources) |
| 79 | **Internationalised (non-Latin) name** (`risk_idn`) | IDNs are a separate, thinner market. | 0 or -10 | from the name | [S6](#sources) |
| 80 | **Junk pattern** (`risk_junk`) | www, http, or an extension inside the name (mysitecom). | 0 or -10 | from the name | [S11](#sources) |
| 81 | **Brand that is also a word** (`risk_brand_word`) | Words like amazon, apple or zoom are fine on their own but risky beside the brand's own trade. | 0 or -28 | from the name | [S16](#sources) |

### Short letter names

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 82 | **Known acronym** (`short_acronym`) | Letters that already mean something (CRM, SEO, HVAC) have obvious end buyers. | 0 or +5 | from the name | [S3](#sources) [S7](#sources) |

### Numeric names

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 83 | **Lucky 6s and 9s** (`num_lucky_six_nine`) | 6 ('smooth') and 9 ('long-lasting') are also favoured by Chinese buyers. | +1 each, up to +3 | from the name | [S13](#sources) |
| 84 | **Numeric year** (`num_year`) | A four-digit year (1999.com) has event and nostalgia buyers. | 0 or +2 | from the name | [S13](#sources) |

### Brandability

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 85 | **Short coined name** (`brand_short_coined`) | Invented names of six letters or fewer are the most sought-after brandables. | +6 (5 letters or fewer) or +3 (6 letters), times 1.05 | from the name | [S7](#sources) [S10](#sources) [S19](#sources) |

### Extension

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 86 | **Local extension matches the city** (`ext_cctld_geo`) | A city name in its own country's extension (london.uk, toronto.ca) suits local businesses. | 0 or +2 | from the name | [S15](#sources) |

### Words & meaning

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 87 | **Action word** (`word_verb_action`) | Short verbs (book, ship, hire, learn) make natural calls to action for brands. | 0 or +1 | from the name | [S8](#sources) |

### Market signals

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 88 | **Registered for years** (`mkt_age`) | Someone renewed it for a long time: it had value to them. Older names also tend to carry type-in traffic. From a registry lookup, or the age an auction list gives. | -2 to +6 | free registry lookup | [S4](#sources) [S9](#sources) |
| 89 | **Taken in other extensions** (`mkt_taken_tlds`) | How many of .com/.net/.org/.io/.ai/.co/... are registered for the same name: a demand signal investors watch. | +1.5 each, up to +9 | free registry lookup | [S5](#sources) [S9](#sources) |
| 90 | **.com of the same name is registered** (`mkt_com_taken`) | For a non-.com name, a registered .com shows the term has buyers. | 0 or +3 | free registry lookup | [S5](#sources) |
| 91 | **Was held by an investor** (`mkt_parked`) | Nameservers at a parking or for-sale service: another investor saw value. | 0 or +2 | free registry lookup | [S9](#sources) |
| 92 | **Was actively managed (DNSSEC)** (`mkt_dnssec`) | DNSSEC signing suggests a real, maintained site. | 0 or +1 | free registry lookup | [S9](#sources) |

### Catchability

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 93 | **Will it actually drop?** (`info_drop_status`) | Only names in pending delete are certain to drop; in grace or redemption the owner can still renew. | not scored | free registry lookup | [S17](#sources) |
| 94 | **Registrar auctions expired names** (`info_auction_registrar`) | Some registrars (GoDaddy) auction expiring names before they delete, so good ones rarely drop. | not scored | free registry lookup | [S17](#sources) |

### Market signals

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 95 | **Backlinks** (`imp_backlinks`) | Links from other sites carry traffic and SEO value (check they aren't spam). | 0 to +5 | imported data | [S4](#sources) [S9](#sources) |
| 96 | **Referring domains** (`imp_ref_domains`) | Distinct sites linking in: a stronger signal than raw backlinks. | 0 to +6 | imported data | [S4](#sources) [S9](#sources) |
| 97 | **Search volume** (`imp_search_volume`) | Monthly searches for the exact keyword: demand from people and advertisers. | 0 to +6 | imported data | [S1](#sources) [S2](#sources) [S4](#sources) |
| 98 | **Cost per click** (`imp_cpc`) | What advertisers pay per click on the keyword; $5+ signals commercial value. | 0 to +6 | imported data | [S1](#sources) [S4](#sources) |
| 99 | **First seen in the Web Archive** (`imp_archive_age`) | Years since the first archived snapshot: a history of real use. | 0 to +3 | imported data | [S9](#sources) |
| 100 | **Comparable sales** (`imp_comps`) | Reported sales of similar names (same extension, length, keyword). The most objective check. | 0 to +7 | imported data | [S1](#sources) [S2](#sources) [S4](#sources) |
| 101 | **Type-in traffic** (`imp_traffic`) | Visitors who type the name in directly: income while you hold it. | 0 to +3 | imported data | [S4](#sources) |
| 102 | **Third-party appraisal** (`imp_appraisal`) | An automated appraisal (EstiBot, GoDaddy). Useful for ranking, unreliable as a price. | 0 to +4 | imported data | [S2](#sources) [S3](#sources) |
| 103 | **Businesses using the term** (`imp_end_users`) | How many companies use this name or keyword: your list of potential buyers. | 0 to +4 | imported data | [S5](#sources) [S10](#sources) |
| 104 | **Domain authority / rating** (`imp_authority`) | An SEO tool's authority score for the old site. | 0 to +4 | imported data | [S4](#sources) |
| 105 | **Web Archive snapshots** (`imp_snapshots`) | Many snapshots over the years mean the site was real and visited. | 0 to +2 | imported data | [S9](#sources) |
| 106 | **Sold before** (`imp_past_sale`) | A reported past sale of this exact name sets a floor for its price. | 0 to +6 | imported data | [S1](#sources) [S4](#sources) |
| 107 | **Backorders elsewhere** (`imp_backorders`) | Other investors have backordered it: proof of demand, but also of competition for the catch. | 0 to +3 | imported data | [S17](#sources) |

### Risks

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 108 | **Spam score** (`imp_spam_score`) | A high spam score from an SEO tool means the old site did something shady. | 0 to -8 | imported data | [S16](#sources) |
| 109 | **On a blacklist** (`imp_blacklisted`) | Listed by Safe Browsing or a spam blocklist: email and ads won't work until it's cleared. | 0 or -15 | imported data | [S16](#sources) |
| 110 | **Trademark conflict found** (`imp_trademark`) | You (or a tool) found a live trademark for this name in its market. | -40 and the score is capped at 10 | imported data | [S16](#sources) |

### Market signals

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 111 | **Keyword sales history** (`imp_keyword_sales`) | How often names with these words, in this position (start, end, or the whole name), have sold at retail, and for how much. Needs keyword sales statistics imported on the Domain scoring screen (e.g. NameBio's). | -6 to +9 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S18](#sources) |
| 112 | **Extension sales volume** (`imp_extension_sales`) | Reported sales in this extension over the last year: how liquid it really is. Adjusts the built-in extension estimate. Needs extension statistics imported on the Domain scoring screen. | -3 to +1 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S18](#sources) |

### Due diligence

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 113 | **Trademark search** (`chk_trademark_search`) | Search USPTO, EUIPO and WIPO for the name in your target market before buying. | not scored: check it yourself | your own check | [S16](#sources) |
| 114 | **UDRP history** (`chk_udrp_history`) | Search WIPO's UDRP case database for past disputes over the name. | not scored: check it yourself | your own check | [S16](#sources) |
| 115 | **Past content (Wayback Machine)** (`chk_wayback`) | Look through archived snapshots for spam, pharma, adult or hacked content. | not scored: check it yourself | your own check | [S16](#sources) |
| 116 | **Blacklists and Safe Browsing** (`chk_blacklists`) | Check Google Safe Browsing and spam blocklists such as Spamhaus. | not scored: check it yourself | your own check | [S16](#sources) |
| 117 | **Google index** (`chk_google_index`) | A site:name search returning nothing despite many backlinks can mean a penalty. | not scored: check it yourself | your own check | [S16](#sources) |
| 118 | **Backlink quality** (`chk_backlink_quality`) | A high share of toxic or spam backlinks is a walk-away sign. | not scored: check it yourself | your own check | [S16](#sources) |
| 119 | **Comparable sales on NameBio** (`chk_comps_namebio`) | Look up sold names with the same extension, length and keywords. | not scored: check it yourself | your own check | [S1](#sources) [S5](#sources) |
| 120 | **Meaning in other languages** (`chk_other_languages`) | Make sure the name isn't rude or unlucky in a big market language. | not scored: check it yourself | your own check | [S8](#sources) |
| 121 | **Who would buy it?** (`chk_buyers`) | List five businesses that would plausibly pay for it. No list, no buy. | not scored: check it yourself | your own check | [S5](#sources) [S10](#sources) |
| 122 | **Social handles** (`chk_social_handles`) | Matching handles on the big social networks make the name more attractive to a start-up. | not scored: check it yourself | your own check | [S10](#sources) |
| 123 | **Your maximum price** (`chk_max_bid`) | Decide the most you'll pay: wholesale resale is often 40-60% of retail, and most names take years to sell. | not scored: check it yourself | your own check | [S5](#sources) [S11](#sources) |
| 124 | **Competition for the drop** (`chk_drop_competition`) | Backorders at big drop-catch services mean you'll likely be outbid; catch the names they skip. | not scored: check it yourself | your own check | [S17](#sources) |

### Meaning

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 125 | **Concrete words** (`sem_concrete`) | Names made of things you can picture (apple, rocket, harbor) are recalled better than abstract ideas (notion, quality). Uses WordNet's noun classes. | +2 / -1, times 0.45 | from the name | [S23](#sources) [S34](#sources) |
| 126 | **Positive or negative tone** (`sem_valence`) | Average sentiment of the words (VADER lexicon): positive, trustworthy words (bright, happy, trust) help; soft negatives (dull, lonely, gloomy) hurt even when they aren't offensive. | +1 / -3 | from the name | [S23](#sources) [S34](#sources) |
| 127 | **Strong or alarming words** (`sem_dominance`) | High-alarm words (panic, chaos) put off brand buyers. (Strength words like titan showed no lift in bid data.) | 0 or -1 | from the name | [S23](#sources) |
| 128 | **Word-type pattern** (`sem_pos_pattern`) | Noun + noun (coffeeshop), adjective + noun (bluesky) and verb + noun (paybill) are how products are named; noun + adjective or adjective + adjective (bluebright) read as broken English. Uses WordNet. | +2 / -2 | from the name | [S22](#sources) [S34](#sources) |
| 129 | **Words in the wrong order** (`sem_word_order`) | People say 'red car', not 'car red': when the reverse order is far more common, buyers want that one. | 0 or -3 | from the name | [S1](#sources) [S22](#sources) |
| 130 | **Ends in a category word** (`sem_category_head`) | Commercial names usually end in what the business is: -hub, -labs, -pay, -health, -capital, -group. These endings recur in reported sales. | +1 to +2, times 1.25 | from the name | [S20](#sources) |
| 131 | **A real compound word** (`sem_compound`) | Joined words that form an established compound or term (sunflower, firewall, realestate) are worth more than an ad-hoc pair. | 0 or +2 | from the name | [S34](#sources) |
| 132 | **Many meanings, many buyers** (`sem_polysemy`) | A word with several everyday senses (spring, bank, pilot) has buyers in several industries; a single technical sense narrows the market. | +1 / -1, times 0.75 | from the name | [S34](#sources) |
| 133 | **Names a product category** (`sem_product_class`) | The main word is a thing people buy (shoes, coffee, boats, paint) rather than a feeling or quality. Retail and e-commerce are the largest group of domain buyers. | 0 or +1 | from the name | [S33](#sources) [S34](#sources) |
| 134 | **Word that keeps selling** (`sem_proven_root`) | The first or the last word stands there more often in .com names that sold to end users (6,940 sales since 2012, and those of the sales reports you paste) than in .com names that expire (248,501). Cloud, pay and energy lead; the, bet and studio sell no more often than they expire. | 0 to +4.5 | from the name | [S50](#sources) |
| 135 | **AI-agent vocabulary** (`sem_agentic`) | agent, agentic, copilot, workflow, llm: the fastest-growing AI words in registrations and sales. | 0 or +1 | from the name | [S20](#sources) [S22](#sources) |
| 136 | **'AI' tacked onto a .com** (`sem_ai_decay`) | Explicit 'ai' in new startup names fell about 42% from 2023 to 2026: the bonus for word+ai.com is fading. | -1 to -2 | from the name | [S22](#sources) |
| 137 | **Boom-and-bust keyword** (`sem_volatile_root`) | crypto, token, dao, defi, coin: prices swing with the market (bet went from 5th to 18th in a month). | 0 or -2 | from the name | [S20](#sources) [S27](#sources) |

### End-user demand

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 138 | **Ad-restricted industry** (`dem_ad_restricted`) | Pharmacy, loans, casino, CBD, crypto: these businesses can't easily buy search ads, so a keyword domain is worth more to them. (The regulated-industry risk still applies.) | 0 or +2 | from the name | [S21](#sources) |
| 139 | **Valuable service leads** (`dem_lead_value`) | How much a lead for the service costs: roofing, solar and injury law leads cost $200+; cleaning leads a few dollars. Lead-gen buyers pay for names in expensive trades. | +1 to +4 | from the name | [S21](#sources) |
| 140 | **Emergency service** (`dem_emergency`) | emergency / same-day / 24-hour plus a service: urgent calls pay the most per lead. | 0 or +2 | from the name | [S21](#sources) |
| 141 | **Buyer-intent word** (`dem_leadgen_intent`) | service + quotes / estimate / cost / near me: the words people type when ready to buy. | 0 or +1 | from the name | [S21](#sources) |
| 142 | **Directory or comparison site** (`dem_portal`) | category + compare / finder / directory / reviews: lead-gen portals are steady buyers. | 0 or +2 | from the name | [S21](#sources) |
| 143 | **High-ticket product** (`dem_high_ticket`) | mortgage, yacht, implants, luxury, realty: one customer is worth thousands, so buyers pay more for names. | 0 or +1 | from the name | [S21](#sources) |
| 144 | **Industrial / B2B word** (`dem_b2b`) | Industrial firms (valves, forklifts, freight, packaging) buy exact-match names and rarely haggle. | 0 or +1 | from the name | [S33](#sources) |
| 145 | **Health and wellness tone** (`dem_wellness`) | health was in Afternic's top-20 sold keywords 11 months of 12; calm, sleep, therapy follow. | 0 or +2 | from the name | [S20](#sources) |
| 146 | **Kids and family** (`dem_family`) | kids, baby, family, toys: a broad consumer market. | 0 or +1 | from the name | [S33](#sources) |
| 147 | **Eco and green** (`dem_eco`) | eco, green, carbon, renewable: steady demand from energy and consumer brands. | 0 or +0.5 | from the name | [S33](#sources) |

### Meaning

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 148 | **Tied to a dated event** (`sem_event`) | worldcup2026, election2028: valuable before the event, worthless after it. | +1 / -3 | from the name | [S11](#sources) |

### End-user demand

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 149 | **Newly legal market** (`dem_reg_opening`) | sportsbook, telehealth, psilocybin, stablecoin: new legal markets create new buyers. | 0 or +1 | from the name | [S33](#sources) |

### Sound & spelling

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 150 | **Stress on the first syllable** (`snd_stress`) | English brand names stressed up front (TAR-get, AP-ple) are easier to say and remember. | 0 or +1 | from the name | [S23](#sources) [S34](#sources) |
| 151 | **Strong opening sound** (`snd_plosive`) | Names that start with p, b, t, d, k or g (Pepsi, Kodak, Google) are punchy and memorable. | 0 or +1, times 0.7 | from the name | [S23](#sources) |
| 152 | **Sound fits the industry** (`snd_category_fit`) | Front vowels and soft sounds (i, e, f, s) feel small, fast and light; back vowels and stops (o, u, k, g) feel big and strong. A match with the industry helps. | +1 / -1 | from the name | [S23](#sources) |
| 153 | **Open vowel ending** (`snd_vowel_ending`) | Short invented names ending in a or o (Nokia, Volvo) are easy to say. Reported sales and companies hold about twice as many as chance would; longer ones, and names ending in i or u, are no more common than others. | 0 or +1 | from the name | [S23](#sources) [S49](#sources) |
| 154 | **One way to spell it** (`snd_spellings`) | Say it on the phone: how many ways could someone write it down? (ph/f, c/k, ee/ea, double letters...) Counts for names that can be said at all. | +0.5 / -1, times 0.8 | from the name | [S23](#sources) [S49](#sources) |
| 155 | **A more common word sounds the same** (`snd_homophone`) | If the name sounds like a more common word (pear / pair, nite / night), buyers type the other one. | 0 or -2 | from the name | [S23](#sources) [S34](#sources) |
| 156 | **Clunky letter sequence** (`snd_fluency`) | Easy-to-read names sell better (pronounceable stock tickers earned more on day one). Catches names in the grey zone between fluent and gibberish. | 0 or +1 | from the name | [S23](#sources) |
| 157 | **Echoes a familiar word** (`snd_neighbours`) | A short invented name one letter away from a common word (klassroom, pictory, uboost) sounds familiar at once. Among reported sales and companies such names are many times more common than among random names of the same length, and bidders do not avoid them. | 0, +3 or +4, times 1.25 | from the name | [S23](#sources) [S49](#sources) |
| 158 | **Starts with A, B or C** (`snd_early_alpha`) | Alphabetical lists put A-names first: a small attention edge. | 0 or +0.5 | from the name | [S23](#sources) |
| 159 | **Easy to type** (`str_keyboard`) | Letters that alternate hands type fast; the same finger twice in a row (ce, my, ed) slows typing. | +1 / -1, times 0.7 | from the name | [S23](#sources) |
| 160 | **Hard-to-read i/l runs** (`str_il_cluster`) | Three or more thin letters in a row (illi, lil1) blur together in logos and address bars. | 0 or -2 | from the name | [S12](#sources) |
| 161 | **Wordmark shape** (`str_descenders`) | Many letters that hang below the line (g, j, p, q, y) make a cluttered logo. | 0 or -1 | from the name | [S12](#sources) |
| 162 | **Letter palindrome or ambigram** (`str_letter_palindrome`) | Reads the same backwards (level, abba) or upside down (suns, pod): memorable and logo-friendly. | 0 or +2 | from the name | [S12](#sources) |

### Structure

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 163 | **Splits two ways** (`str_segmentation`) | If the letters also split into other words (nowhere = now here / no where), people misread it. | 0 or -2 | from the name | [S12](#sources) |
| 164 | **Letters blend at the join** (`str_boundary_digraph`) | hothouse, pothole, mishap: the join forms 'th', 'sh', 'ph' or 'ng' and changes how it's read. | 0 or -2 | from the name | [S12](#sources) |
| 165 | **Dated naming trend** (`str_dated_affix`) | -ly, -ify, -ster, -zilla and e-/i- prefixes peaked a decade ago: 600,000 .com names already end in -ly. Only a small loss: they are still sold and chosen by companies as often as other names. | -0.5 | from the name | [S22](#sources) [S49](#sources) |
| 166 | **get- / try- / use- prefix** (`str_command_prefix`) | Only about half of startups get their exact .com; prefixed names are the fallback and sell for roughly half of the bare word. | -1 to -2 | from the name | [S22](#sources) |
| 167 | **'the' prefix** (`str_article_prefix`) | 'the' is the most frequent word in sold names (thebakery, theguide). | +1 | from the name | [S20](#sources) |
| 168 | **Filler words** (`str_filler`) | global, central, world, zone, 247, express: padding that adds length but no meaning. | -1 to -4 | from the name | [S11](#sources) [S49](#sources) |
| 169 | **Clever blend** (`str_blend`) | An invented name built from two recognisable words (groupon = group + coupon) reads as a brand with meaning. | 0 or +2 | from the name | [S22](#sources) |
| 170 | **Latin or Greek root** (`str_latin_root`) | Coined names built on two roots like bio, terra, nova, lux, vita sound established. | 0 or +1 | from the name | [S22](#sources) |
| 171 | **Natural or awkward short form** (`str_clipping`) | Accepted clips (auto, info, promo, bio) are fine; chopped-off words (insura, financ) look like mistakes. | +1 / -1 | from the name | [S12](#sources) |
| 172 | **Roman numeral or company suffix** (`str_numeral_suffix`) | -ii, -iii, -corp, -intl, -mgmt at the end: reads like a second-choice name. | 0 or -2 | from the name | [S11](#sources) |
| 173 | **Length and extension together** (`str_tld_length`) | Names of 1 to 5 characters sell for about 1.6 times the market average in strong extensions; for long names the .com premium shrinks, so .net and .org close the gap. | +1 to +2, times 1.5 | from the name | [S27](#sources) |

### Languages & markets

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 174 | **Chinese pinyin name** (`lang_pinyin`) | Spells one or two Mandarin syllables (yi, haoren, jinfu): Chinese buyers pay well for short pinyin, especially lucky syllables. | +1 to +5 | from the name | [S32](#sources) |
| 175 | **Chinese lucky number pattern** (`lang_cn_numbers`) | 168 (prosperity all the way), 518, 520, 888: Chinese buyers pay up; 14 and 74 sound like 'death'. | +2 / -2 | from the name | [S32](#sources) |
| 176 | **European generic word** (`lang_euro_generic`) | A common German, French, Italian, Portuguese or Dutch word that isn't English (ferienhaus, voyage, seguros). European end users buy their own language's generics; ferienhaus.de sold for $414,156. | +2 to +4 | from the name | [S33](#sources) [S34](#sources) |
| 177 | **Rude in another language** (`lang_foreign_vulgar`) | Offensive in German, French, Italian, Portuguese, Dutch or Spanish: a problem for global buyers. | 0 or -4 | from the name | [S34](#sources) |
| 178 | **Understood in many languages** (`lang_cognate`) | Words spelled the same in English and three or more major languages (hotel, taxi, radio, pizza) have a global buyer pool. | 0 or +2 | from the name | [S33](#sources) [S34](#sources) |

### End-user demand

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 179 | **Live trademarks using the word** (`dem_tm_count`) | How many live USPTO trademarks contain the main word: many companies are potential buyers. Import it as column 'tm_count'. | +1 to +6 | imported data | [S33](#sources) |
| 180 | **Public companies using the word** (`dem_sec_count`) | How many SEC EDGAR registrant names contain the word. Import it as column 'sec_count'. | +1 to +3 | imported data | [S33](#sources) |
| 181 | **Trademark filings growing** (`dem_tm_growth`) | New trademark filings with the word in the last 3 years compared with the 3 before (1.0 = flat). Import it as column 'tm_growth'. | +0 to +3 | imported data | [S33](#sources) |
| 182 | **Names registered with the word** (`dem_zone_count`) | How many .com names contain the word as a part (from zone files): a busy word has buyers. Import it as column 'zone_count'. | +1 to +4 | imported data | [S33](#sources) |
| 183 | **Startup on a prefixed version** (`dem_prefixed_taken`) | get/try/use + this word in .com is registered (1): that company is a natural buyer for the bare name. Import it as column 'prefixed_taken'. | +2 to +2 | imported data | [S22](#sources) |
| 184 | **Brand live on .ai / .io** (`dem_alt_tld_active`) | The same name (or name+ai) runs a site on .ai or .io (1): an upgrade buyer for the .com. Import it as column 'alt_tld_active'. | +4 to +4 | imported data | [S22](#sources) |
| 185 | **Live sites on other extensions** (`dem_developed_tlds`) | How many other extensions of the same name run a real website (GoDaddy's auction list gives it as developedTlds): businesses already using the name are buyers. Names with 3+ drew bids 4.5x as often as similar names on the 17 Dec 2026 list. Import it as column 'developed_tlds'. | +2 to +3 | imported data | [S24](#sources) |
| 186 | **Registrations containing the name** (`dem_keyword_regs`) | How many registered domains contain this exact name (GoDaddy's keywordRegistrations): others building on the same term. 10+ drew bids 4x as often as similar names on the 17 Dec 2026 list. Import it as column 'keyword_regs'. | +1 to +3 | imported data | [S24](#sources) |

### SEO signals

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 187 | **Semrush Authority Score** (`seo_authority_score`) | Semrush's 0-100 score of the old site's link profile, which filters out spam links (GoDaddy's auction list gives it as semrushAs). Most dropped names score 2; 10+ drew bids about 40x as often as similar names on the 17 Dec 2026 list. Import it as column 'authority_score'. | 0 to +6 | imported data | [S24](#sources) [S25](#sources) |

### End-user demand

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 188 | **.com is a working business** (`dem_com_developed`) | For a .net/.org/.io name: a .com that runs a real site means a business may want the match; a free .com means buyers will pick that instead. | -4 / +1 | free registry lookup | [S5](#sources) [S28](#sources) |
| 189 | **Obvious search term** (`dem_obvious_term`) | Very common words and phrases (insurance, car rental) get unsolicited offers: buyers come to you. | 0 or +0.5 | from the name | [S1](#sources) [S26](#sources) |

### Auction signals

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 190 | **Bids already placed** (`auc_bids`) | Real bidders are the strongest demand signal in an auction file (a lower bound: bids after the snapshot are missing). | 0 to +10 | imported data | [S24](#sources) |
| 191 | **Early or fast bidding** (`auc_conviction`) | Investors avoid bidding early (it starts wars), so bids with days to go, or bids arriving fast, show conviction. | +2 to +4 | imported data | [S24](#sources) |
| 192 | **Passed over by bidders** (`auc_passed_over`) | No bids with under 12 hours left, or already in closeout: the market has looked and declined. | -4 to -6 | imported data | [S24](#sources) |
| 193 | **Auction type** (`auc_type`) | A bid auction is normal; Buy Now means no one bid at the start price; closeout means it went unsold. | 0 to -4 | imported data | [S24](#sources) |
| 194 | **Price against GoDaddy's estimate** (`auc_price_value`) | Current price divided by GoDaddy's valuation. Valuations of $1,399-1,499 are a known floor that says little, so they count less. | +3 / -3 | imported data | [S24](#sources) |
| 195 | **Bids and estimate agree** (`auc_bids_value`) | Many bids and a high estimate confirm each other; a high estimate nobody bids on near the end doesn't. | +3 / -3 | imported data | [S24](#sources) |
| 196 | **Broad or narrow interest** (`auc_price_per_bid`) | Many small bids mean broad interest; a high price from very few bids means two people fighting. | +2 / -2 | imported data | [S24](#sources) |
| 197 | **Bids rising since yesterday** (`auc_momentum`) | Compares today's bids with yesterday's file: rising interest is a strong buy signal. | 0 to +3 | imported data | [S24](#sources) |
| 198 | **Ends at a quiet time** (`auc_off_peak`) | Auctions ending overnight in the US or on weekends draw fewer bidders: a buying chance, not a value signal. | not scored | imported data | [S24](#sources) |
| 199 | **Estimate per character** (`auc_value_per_char`) | GoDaddy's estimate divided by length: a tie-breaker that favours short names with high estimates. | +1 / -1 | imported data | [S24](#sources) |

### SEO signals

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 200 | **Majestic Trust Flow** (`seo_trust_flow`) | Link quality from Majestic. Expired-domain buyers screen for Trust Flow of 10-20+. | 0 to +9 | imported data | [S25](#sources) |
| 201 | **Backlinks per linking site** (`seo_link_ratio`) | Many links from few sites (50+ each) means sitewide or network links: a spam footprint. | +2 to -5 | imported data | [S25](#sources) |
| 202 | **Strong links from few sites** (`seo_tf_per_site`) | High Trust Flow from a handful of sites can be one great link, or a manipulated profile: verify it. | 0 or +1 | imported data | [S25](#sources) |
| 203 | **Private blog network footprint** (`seo_pbn`) | Share of linking sites on the same IP block or nameservers (0-1): a link network Google penalises. Import it as column 'pbn_share'. | -10 to 0 | imported data | [S25](#sources) [S29](#sources) |
| 204 | **Topic changed in its history** (`seo_topic_drift`) | 1 when archived pages show the site's subject changed (a hallmark of expired-domain abuse). Import it as column 'topic_drift'. | -10 to 0 | imported data | [S25](#sources) [S29](#sources) |
| 205 | **Spam content in its past** (`seo_spam_content`) | Share of archived snapshots with gambling, pharma or slot content (0-1). Import it as column 'spam_content'. | -15 to 0 | imported data | [S25](#sources) [S29](#sources) |
| 206 | **Value to SEO buyers** (`seo_buyer_value`) | Expired-domain SEO buyers pay for links, not the name. This separate score, from Majestic links (after a 20% cut for Google's 2024 expired-domain abuse policy) or the Semrush Authority Score and site age, less half the name's risks, replaces the name score when it's higher. Adult names get no lift. | replaces the score when higher | imported data | [S25](#sources) |
| 207 | **Only worth its links** (`seo_only_asset`) | Strong links but a weak name: sell it to SEO buyers, don't hold it for end users. | not scored | imported data | [S25](#sources) |
| 208 | **Visitors before it expired** (`seo_pageviews`) | Pageviews GoDaddy recorded on the expiring name: residual or type-in traffic. Halved when the link profile looks spammy. | 0 to +7 | imported data | [S24](#sources) |
| 209 | **Traffic for the price** (`seo_pageviews_per_dollar`) | Pageviews per dollar of current price: cheap traffic. | 0 or +3 | imported data | [S24](#sources) |

### Registry & history

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 210 | **Where it is in the drop cycle** (`reg_lifecycle`) | Pending delete will drop in days; redemption usually drops; an auto-renew past expiry means the registrar holds it for its own auction. | +3 to -2 | free registry lookup | [S28](#sources) |
| 211 | **Already renewed** (`reg_renewed`) | The expiry date moved forward, or the record changed in the last week with a later expiry: the owner kept it and it will not drop. | -2 to -10 | free registry lookup | [S28](#sources) |
| 212 | **Suspended by the registry** (`reg_hold`) | serverHold or clientHold means the name was switched off, often for abuse or non-payment disputes. | -4 to -15 | free registry lookup | [S28](#sources) |
| 213 | **Continuously registered** (`reg_age_ratio`) | Registry creation date compared with GoDaddy's age: if the registry says it's much younger, it dropped before (and dropped names are twice as likely to have been abused). | +2 / -2 | free registry lookup | [S28](#sources) |
| 214 | **Registered before 2000** (`reg_pre2000`) | Continuously held since the 1990s: early names are disproportionately strong. | 0 or +3 | free registry lookup | [S4](#sources) |
| 215 | **Who held it** (`reg_registrar_class`) | A corporate brand-protection registrar (MarkMonitor, CSC) means a company owned it; drop-catch and investor registrars mean it already cycled through investors. | +2 / -1 | free registry lookup | [S28](#sources) |
| 216 | **Ran on real hosting** (`reg_hosting_ns`) | Nameservers at Cloudflare, AWS, Shopify, Wix...: it ran a real site, so it may carry type-in traffic. | +2 / -1 | free registry lookup | [S28](#sources) |
| 217 | **Email was in use** (`reg_email`) | Mail records mean people emailed this name: real past use, but you will receive the previous owner's mail. Never turn on catch-all for it. | +2 / -5 | free registry lookup | [S29](#sources) |
| 218 | **Pointed to a real site** (`reg_live_site`) | Resolved to an address that isn't a parking page before it expired. | 0 or +1 | free registry lookup | [S28](#sources) |
| 219 | **Owned by a named company** (`reg_registrant_org`) | The registry record shows a company name (not privacy): a business let it go. | 0 or +1 | free registry lookup | [S28](#sources) |
| 220 | **Dropped and re-registered before** (`reg_churn`) | How many times the name was deleted and registered again (zone history). Import it as column 'churn'. | -8 to -3 | imported data | [S28](#sources) |
| 221 | **Caught at the drop before** (`reg_catch_history`) | 1 if it was caught on its delete day before (investors fought for it); -1 if caught then deleted within a year. Import it as column 'catch_history'. | -3 to +3 | imported data | [S28](#sources) |
| 222 | **Certificates issued** (`reg_cert_history`) | Number of TLS certificates in public logs (crt.sh): a site really ran on it. Import it as column 'cert_count'. | +1 to +3 | imported data | [S28](#sources) |
| 223 | **Other domains depend on it** (`reg_dangling`) | 1 if other domains still use it as a nameserver or CNAME target: traffic you inherit and a security duty. Import it as column 'dangling'. | -5 to -5 | imported data | [S28](#sources) |
| 224 | **Previously a government or school site** (`reg_ex_gov`) | 1 if archived pages show a government, school or council owned it: attracts abuse reports and gambling-spam buyers. Import it as column 'ex_gov'. | -10 to -10 | imported data | [S29](#sources) |
| 225 | **Part of a portfolio dump** (`reg_cluster`) | Names expiring together from the same owner: a portfolio being let go (mixed signal). Import it as column 'cluster_size'. | +1 to +1 | imported data | [S24](#sources) |
| 226 | **Malware or phishing history** (`reg_malware_age`) | Months since it last appeared on a malware or phishing feed (URLhaus, ThreatFox, PhishTank). Import it as column 'malware_months'. | -20 to -5 | imported data | [S29](#sources) |
| 227 | **On a spam blocklist** (`reg_dbl`) | 1 if listed on a domain blocklist (licensed Spamhaus DBL or similar): email from it won't deliver. Import it as column 'dbl_listed'. | -15 to -15 | imported data | [S29](#sources) |
| 228 | **On disposable-email lists** (`reg_disposable`) | 1 if listed as a throwaway email domain. Import it as column 'disposable_email'. | -10 to -10 | imported data | [S29](#sources) |
| 229 | **Parked with brand ads before** (`reg_brand_ppc`) | 1 if old parked pages showed ads for a brand: evidence a complainant can use. Import it as column 'brand_ppc'. | -5 to -5 | imported data | [S30](#sources) |

### Sales history

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 230 | **Dollar depth of the weakest word** (`sal_depth`) | Total reported sales (count x average) of the weakest word in its position. On a day's GoDaddy list, two-word .coms whose weaker word had $100k+ of sales drew bids 6 times as often as those under $10k. | -2 to +4 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S18](#sources) [S35](#sources) |
| 231 | **Typical price of each word** (`sal_typical_price`) | The typical (median-like) sale price of each word in its position, ignoring the single record sale. The weakest word sets the level. | -1 to +3 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S18](#sources) [S35](#sources) |
| 232 | **Record sale with these words** (`sal_record`) | The highest reported sale using these words in these positions: the upside a buyer can imagine. | -1 to +1 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S18](#sources) [S35](#sources) |
| 233 | **Word in its best position** (`sal_position_fit`) | Some words sell at the start (pay-), others at the end (-hub). A word used where it rarely sells loses value; one used where it sells for more gains. | +1 / -2 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S18](#sources) [S35](#sources) |
| 234 | **The word sold on its own** (`sal_exact_comps`) | A one-word name whose word has sold by itself (exact match) before: direct comparable sales. | +1 to +3 | imported data | [S18](#sources) |
| 235 | **The whole term has sold** (`sal_compound_comps`) | The joined term itself (realestate, carinsurance) appears in sales: comparables exist for this exact phrase. | 0 or +3 | imported data | [S18](#sources) [S35](#sources) |
| 236 | **Chance of a $5,000+ sale** (`sal_upper_tail`) | Share of this word's sales estimated above $5,000, from the spread of its prices. | 0 or +1 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S18](#sources) [S26](#sources) |
| 237 | **Big sales happen** (`sal_dispersion`) | Prices for the word vary a lot (a few big sales among many small ones). On the auction list, wide spreads went with more bidding. | 0 or +1 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S35](#sources) |
| 238 | **How many sales use the word** (`sal_buyer_breadth`) | Sales of the main word in any position: a broad buyer pool. | -1 to +1 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S18](#sources) |
| 239 | **Word selling more than before** (`sal_kw_momentum`) | Sales of the word in the last year against its 5-year average (needs a keyword file with yearly columns). | -3 to +3 | imported data | [S27](#sources) |

### Investment economics

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 240 | **Estimated resale price** (`eco_price`) | What the name would typically sell for to an end user, estimated from its words' sales, the extension's price level and length (or a pattern floor for short .coms). | -2 to +4 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S18](#sources) [S26](#sources) |
| 241 | **Expected yearly sell-through** (`eco_sell_through`) | The chance it sells in a given year. Portfolios average 1-2% a year; deep keywords, short names and liquid extensions sell more often. | -2 to +2 | imported data | [S26](#sources) |
| 242 | **Expected profit per year held** (`eco_ev_year`) | Chance of selling x price after a 15% commission, minus the renewal fee. | -3 to +3 | imported data | [S26](#sources) |
| 243 | **Sell-through needed to break even** (`eco_break_even`) | Renewal fee divided by the net sale price: a $200 name needs about 4% a year just to pay its renewals. | -4 to +2 | imported data | [S26](#sources) |
| 244 | **Payback multiple** (`eco_payback`) | Estimated price divided by what it costs to get plus three years of renewals. | -3 to +2 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S26](#sources) |
| 245 | **Expected years to sell** (`eco_hold_years`) | One divided by the sell-through rate: how long you're likely to hold it. | -2 to +1 | imported data | [S26](#sources) |
| 246 | **Fits a Buy Now price** (`eco_bin_band`) | Names worth $1,000-5,000 sell well at a fixed Buy Now price; under $300 barely covers fees. | -1 / +1 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S26](#sources) |
| 247 | **Suits lease-to-own** (`eco_lease_to_own`) | $2,500-25,000 commercial names in liquid extensions sell on payment plans, at about 35% higher average prices than Buy Now (59% of plans complete). | 0 or +2 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S26](#sources) |
| 248 | **What you could dump it for** (`eco_liquidation`) | Wholesale value (what other investors pay): the downside protection if no end user comes. | -1 to +2 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S26](#sources) |
| 249 | **Retail over wholesale** (`eco_retail_spread`) | How much more end users pay than investors in this extension: a wide spread rewards holding for retail. | 0 or -1 | imported data | [S26](#sources) |
| 250 | **Liquid .com pattern** (`eco_floor_class`) | LLL, NNN, NNNN, CVCV and premium LLLL .coms trade between investors at known floors: easy to resell. | 0 or +2 | from the name | [S26](#sources) |
| 251 | **Pattern prices falling** (`eco_floor_drawdown`) | Median price of this pattern over 3 years (-0.3 = down 30%). JHN.net fell from $3,010 to $331. | 0 or -3 | imported data | [S26](#sources) |
| 252 | **Investor-only extension** (`eco_wholesale_market`) | Most sales in this extension are cheap trades between investors: hard to reach end users. | 0 or -2 | imported data | [S26](#sources) |
| 253 | **Keyword's best-selling extension** (`eco_best_extension`) | 1 if this extension is where the keyword sells best, 0 if it sells far better elsewhere. | -2 / +2 | imported data | [S18](#sources) |
| 254 | **This exact name's sales history** (`eco_name_history`) | A past sale above today's cost is a strong comparable; repeated unsold drops are a warning. | -3 to +4 | imported data | [S18](#sources) [S24](#sources) |
| 255 | **Extension sales trend** (`eco_tld_momentum`) | Dollar sales in the extension last year against its yearly average over the 4 years before, compared with .com's own trend: falling behind .com is a warning sign. | -2 to 0 | imported data | [S27](#sources) |
| 256 | **Extension hot right now** (`eco_tld_recent`) | Sales in the last 3 months (x4) against the last year: an extension that is cooling off. | 0 or -1 | imported data | [S27](#sources) |
| 257 | **Extension prices rising or falling** (`eco_tld_price_trend`) | Average sale price in the extension last year against its 5-year average. | -1 / +1 | imported data | [S27](#sources) |
| 258 | **End users buy in this extension** (`eco_tld_end_users`) | Share of the extension's sales that went to end users (retail) rather than investors. | -1 / +1 | imported data | [S26](#sources) |
| 259 | **Market cycle** (`eco_market_cycle`) | The whole market's .com prices last year against the 5-year average: buy cheaper in downturns, expect less when it's hot... the index tracks tech stocks. | -1 / +1 | imported data | [S27](#sources) |
| 260 | **Too many like it in your portfolio** (`eco_niche_concentration`) | Share of your portfolio already in the same keyword or extension (0-1): concentration risk. | 0 to -4 | imported data | [S26](#sources) |
| 261 | **Renewal above your usual** (`eco_renewal_burden`) | Renewal fee more than 3x your portfolio's average (import 'portfolio_avg_renewal'). | 0 or -2 | imported data | [S26](#sources) |

### Policy & legal

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 262 | **One typo from a top website** (`pol_tranco_near`) | Rank of a top-100k website one typo away (from the Tranco list; import as 'tranco_near_rank'). About 99% of typosquats are one edit away, and complainants win most disputes. | -10 to -30 | imported data | [S30](#sources) |
| 263 | **Brand plus login / shop / pay** (`pol_brand_commerce`) | A famous brand next to login, shop, pay, wallet or support is a phishing pattern: certain to be lost in a dispute and often blocked. | -20 | from the name | [S30](#sources) |
| 264 | **Sounds official** (`pol_authority`) | gov, police, passport, irs, dmv: impersonating authorities draws takedowns and complaints. | -6 to -10 | from the name | [S29](#sources) |
| 265 | **Crypto-scam wording** (`pol_crypto_scam`) | airdrop, giveaway, recover, walletconnect with crypto words: classic scam names, blocked quickly. | -5 to -12 | from the name | [S29](#sources) [S30](#sources) |
| 266 | **Abused extension** (`pol_tld_abuse`) | Extensions with the highest abuse rates get blocked by filters and email providers. | -2 to -8 | from the name | [S29](#sources) |
| 267 | **Sanctioned place** (`pol_sanctions`) | Names tied to embargoed regions (Crimea, North Korea, Iran, Syria): registrars and payment processors may refuse them. | 0 or -6 | from the name | [S30](#sources) |
| 268 | **Protected product name** (`pol_geo_indication`) | champagne, cognac, feta, parmigiano: protected geographic names whose owners police them. | 0 or -6 | from the name | [S30](#sources) |
| 269 | **Illegal claim or product** (`pol_regulated_claim`) | 'no prescription', 'cure', firearms, or gambling aimed where it's illegal. | -4 to -12 | from the name | [S30](#sources) |
| 270 | **Trademark filed after the name** (`pol_trademark_after`) | 1 if an exact-match trademark was filed after the name was first created: catching it resets the creation date, so the owner can claim bad faith. | 0 or -5 | imported data | [S30](#sources) |
| 271 | **Premium renewal or reserved** (`pol_premium_renewal`) | Registry premium names renew at many times the normal price; reserved names can't be registered at all. | -10 to -30 | imported data | [S31](#sources) |
| 272 | **Registry price risk** (`pol_registry_risk`) | Extensions whose prices are uncapped and have been raised, or whose future is uncertain (.io). | -1 to -3 | from the name | [S31](#sources) |
| 273 | **Few owners renew in this extension** (`pol_renewal_retention`) | When most registrations aren't renewed (.xyz, .online, .top renew in the 20s% vs ~75% for .com), the aftermarket is thin. | 0 or -2 | from the name | [S31](#sources) |
| 274 | **Safe generic word** (`pol_generic_defensible`) | A plain dictionary word with no famous-brand overlap is hard to take in a dispute: reverse hijacking findings hit a record in 2025. | +1 to +2 | from the name | [S30](#sources) |

### Drop & market history

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 275 | **Closeout steps fallen through** (`auc_closeout_depth`) | How many closeout price steps the name has dropped through unsold in the lists this app read (GoDaddy steps down from $50 to $5, Dynadot from $30 to $5): each step is one more price the whole market declined. | 0 to -4 | imported data | [S36](#sources) [S38](#sources) |
| 276 | **Already refused by the market** (`hist_market_rejection`) | The name was offered before and nobody took it: seen unsold at the $5 floor, or back in the expiring lists 6-18 months after an earlier cycle. A name that drew bids last time keeps a small plus. | -4 to +1 | imported data | [S36](#sources) [S38](#sources) |
| 277 | **Days free after the drop** (`drop_unclaimed_days`) | Days since the name dropped with nobody registering it. Drop-catchers decide within the first hour: about 10% of deleted .com names are caught on the day, so each free day after that is a no from the market. | -1 to -5 | imported data | [S36](#sources) |
| 278 | **Catch rate of names like it** (`seg_catch_rate`) | How often dropped names of the same kind (pattern and length) were registered by someone within two weeks, from Daily drops' own follow-up checks, against the rate for all names followed up. Needs 30 follow-ups of that kind and 100 in all; the kind's rate is pulled towards the overall rate until it has many. | -2 to +4 | imported data | [S36](#sources) |
| 279 | **Other extensions lapsing too** (`drop_sibling_tlds`) | The same name in other extensions is on the same list: one owner letting a whole set go. The taken-extension count then overstates demand. A .com with traffic whose siblings lapse was a real project. | -3 to +1 | imported data | [S36](#sources) [S38](#sources) |
| 280 | **Bidding stalled** (`auc_bid_stall`) | Bids and price unchanged across two or more daily files with under 48 hours left: the interest has run out. | 0 to -3 | imported data | [S36](#sources) |
| 281 | **Bids on the name alone** (`auc_bid_without_metrics`) | Two or more bids on a name with no traffic, links or authority: bidders want the name itself. | 0 or +2 | imported data | [S36](#sources) |
| 282 | **Owner may still renew** (`reg_redeem_risk`) | In grace or redemption a real business can still rescue its name. Signs of one (an organisation as registrant, a corporate registrar, live hosting, DNSSEC, a recent change) make the drop less likely. | 0 to -3 | free registry lookup | [S38](#sources) |
| 283 | **A company's own name lapsed** (`reg_brand_match`) | The registrant organisation is the name itself: a company let its own brand go. Real once; but if the mark is live, expect a redemption or a dispute. | +1 or -2 | free registry lookup | [S38](#sources) |
| 284 | **Investor gave up on it** (`dem_investor_abandoned`) | Parked or listed for sale for five years or more, then left to drop: a sale test it failed. Planning sell-through is 1-2% a year, so pruning such names is what investors do. | -3 or -1 | free registry lookup | [S40](#sources) |
| 285 | **Hand registration giving up** (`reg_one_year_drop`) | Registered less than two years before it expired, with no site and no mail: a speculative registration dropping at its first renewal. | 0 or -2 | free registry lookup | [S40](#sources) |
| 286 | **Paying extra for nothing** (`clo_premium_unjustified`) | A closeout or auction price above 1.5x the renewal for a name with no age, links or traffic: an expired name with none of an expired name's benefits. | 0 or -2 | imported data | [S40](#sources) |

### Closeout money

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 287 | **Parking revenue against cost** (`dyn_revenue_yield`) | Dynadot's expired-name revenue for a year against the price plus renewal: a closeout that pays for itself. | 0 to +5 | imported data | [S38](#sources) |
| 288 | **Revenue per visitor** (`dyn_revenue_per_visitor`) | Revenue per monthly visitor separates commercial type-in traffic from bots: 2 cents or more is real; a thousand visitors earning nothing are not. | -3 to +2 | imported data | [S38](#sources) |
| 289 | **Appraisal against our estimate** (`appraisal_model_gap`) | The list's appraisal (GoDaddy's or EstiBot's) against this engine's own sales-based price: agreement backs both; an appraisal over 5x ours is the usual automated over-estimate. | -2 to +1 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S38](#sources) |
| 290 | **Traffic without links** (`seo_traffic_per_link`) | Visitors per linking site: 50+ visitors a month with almost no links is type-in demand for the name itself; hundreds of links and no traffic is a dead shell. | -2 to +3 | imported data | [S38](#sources) |
| 291 | **Links without trust** (`seo_trust_mismatch`) | Authority and Majestic Trust Flow that agree back each other (the Trust/Citation Flow check SEO buyers make first). Low Trust Flow behind big numbers still drew bids in GoDaddy's file, so it is not marked down. | 0 or +1 | imported data | [S38](#sources) |
| 292 | **Links for its age** (`seo_link_age_balance`) | Linking sites per year of age: a young name with hundreds was link-blasted; a steady few a year is a real site. (Old names with no links still drew bids in GoDaddy's file: age sells on its own.) | -2 to +2 | imported data | [S38](#sources) |
| 293 | **Links falling away** (`seo_link_decay`) | Linking sites fell between two of this app's snapshots a week or more apart: the profile is rotting. | 0 to -3 | imported data | [S38](#sources) |
| 294 | **Advertiser money on the keyword** (`imp_ad_value`) | Search volume times cost per click: what advertisers spend on the term each month. A high CPC with no searches behind it is noise. | -2 to +3 | imported data | [S37](#sources) |

### End-user demand

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 295 | **Taken extensions in real use** (`dem_developed_share`) | Of the extensions taken with this name, the share running real sites: working businesses are buyers. | 0 to +2 | imported data | [S37](#sources) [S40](#sources) |
| 296 | **Nobody else wanted it** (`dem_zero_echo`) | No other extension taken, no other registration containing it, nothing built on it: the clearest sign of no end-user demand. Short patterns and single dictionary words are exempt. | 0 or -3 | imported data | [S40](#sources) |
| 297 | **One brand or many users** (`dem_brand_vs_generic`) | Ten or more registrations containing the term for each extension taken: a generic term with many users. (The opposite, one owner holding many extensions, still drew bids in GoDaddy's file, so it is not marked down.) | 0 or +1 | imported data | [S40](#sources) |
| 298 | **Seasonal word** (`eco_seasonal_keyword`) | Christmas, Halloween, ski, pool, tax, wedding: demand comes once a year and buyers know it. In GoDaddy's file such names drew about 30% fewer bids than names scored like them. | 0 or -1 | from the name | [S37](#sources) |
| 299 | **Registrations rising** (`dem_keyword_regs_growth`) | Registrations containing the term now against a month or more ago, from this app's daily files: a leading sign of rising demand. | -1 to +2 | imported data | [S37](#sources) |
| 300 | **Registrations for its length** (`dem_keyword_regs_density`) | Registrations containing the name against names of the same length: short strings collect chance hits, so a raw count misleads. Far below its length's norm, almost nobody bids (0.15x in GoDaddy's 1.1M-name file). | 0 or -2 | imported data | [S37](#sources) |

### Keyword & industry sales

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 301 | **Its industry selling more or less** (`vert_momentum`) | Sales in the last year against the 5-year average, pooled over every keyword of the name's industry: words with too few sales of their own still get a trend (needs yearly columns in the keyword file). | -3 to +3 | imported data | [S37](#sources) |
| 302 | **Its industry's price level** (`vert_price_tier`) | The industry's average sale price against all keywords', for names whose own words have under 5 sales. | -2 to +2 | imported data | [S37](#sources) |
| 303 | **Sales per registration** (`sal_kw_sell_through`) | The keyword's sales over the registrations containing it: the closest offline proxy for the chance that an owner of such a name sells. | -3 to +3 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S40](#sources) |
| 304 | **Plural or singular for this word** (`sal_variant_ratio`) | For words with sales in both forms, how the form used sells against the other: some words sell better plural (news, kids), most singular. | -2 to +1 (weight 0 by default: shows its note, adds no points; see Rules) | imported data | [S37](#sources) |
| 305 | **A word that stopped selling** (`sal_kw_dormant`) | A word with ten or more sales on record but almost none in the last five years: the market moved on (the metaverse pattern). | 0 or -3 | imported data | [S37](#sources) |

### Buyer fit

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 306 | **Slogan with we or you** (`sem_pronoun_phrase`) | A phrase that speaks to the customer (growwithus, wecare, getyourquote): slogan names sell to small firms (GrowWithUs.com $27,500). In GoDaddy's file they drew twice the bids of names scored like them. | 0 or +1 | from the name | [S40](#sources) |
| 307 | **Small-business trade name** (`smb_trade_name`) | A descriptor plus a local trade (PrecisionRoofing, SummitPlumbing): the way thousands of small firms name themselves, each a possible buyer. | 0 or +2 | from the name | [S40](#sources) |
| 308 | **City with a non-local product** (`geo_nonlocal_pairing`) | A city beside something nobody buys locally (dallasbitcoin, miamisoftware): neither a local firm nor a lead-gen buyer wants it. | 0 or -3 | from the name | [S40](#sources) |
| 309 | **A person's name** (`buy_personal_name`) | First name plus surname, or a surname plus a trade (smithplumbing): only people with that name, or one firm, could buy it. | -2 or -3 | from the name | [S39](#sources) [S40](#sources) |
| 310 | **Dead product category** (`sem_obsolete_tech`) | Words for products nobody buys any more (dvd, fax, pager, mp3, netbook): no buyer is left. | 0 or -3 | from the name | [S37](#sources) |

### Sound & spelling

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 311 | **Silent letters** (`snd_silent_letters`) | Letters you don't say (knight, gnome, wrist, psych): people who hear the name spell it wrong. Worse in a made-up name, where nothing tells them the spelling. | 0 to -2 | from the name | [S41](#sources) |
| 312 | **Consonants move inward** (`snd_inward`) | Consonants that travel from the lips back into the mouth (b-d-k, as in 'Bodika') raised liking, purchase intent and willingness to pay in 7 experiments with 1,261 people; the outward order did the opposite. | -0.5 to +0.5 | from the name | [S41](#sources) |
| 313 | **Built from common English sounds** (`snd_phonotactic_prob`) | For made-up names: how common its letter sequences are in English, weighted by word frequency. Names built from familiar sequences were rated likelier to be bought. | -1 to +0.5 | from the name | [S41](#sources) |
| 314 | **Repeated sound inside the word** (`snd_internal_repetition`) | A syllable repeated once inside one word (kitkat, bonbon-like) helps memory and liking; repeated three times or more it grates. | -1 to +1 | from the name | [S41](#sources) |
| 315 | **Two letters swapped** (`orth_transposition_neighbour`) | One swap of neighbouring letters away from a famous brand or a common word ('amzaon'): readers see the original. Edit-distance checks count a swap as two changes and miss it. | -3 or -1 | from the name | [S41](#sources) |
| 316 | **Abstract-noun ending** (`morph_abstract_suffix`) | -ness, -ity, -tion, -ment, -ism endings make abstract nouns: hard to picture, hard to build a brand on. Worse when the plain word exists (kindness vs kind). | -1 or -2 | from the name | [S41](#sources) |
| 317 | **A living thing** (`lex_animacy`) | The main word names an animal or plant (fox, falcon, oak): living things are remembered better than objects, even when matched on everything else. Weak in bids, so small. | 0 or +0.5 | from the name | [S41](#sources) |

### Words & meaning

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 318 | **Keyword synergy** (`sem_pair_relatedness`) | Words that make sense together score more (petinsurance, dogtraining), even when nobody has written the pair before: a small offline model built from 86,000 real phrases judges how close the words are in meaning and whether the second is the kind of word that usually follows the first. A bonus only: a pair without synergy loses nothing. Three words count half, by their weakest join. | 0 to +5 | from the name | [S1](#sources) [S10](#sources) [S41](#sources) |

### Sound & spelling

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 319 | **Plural in front** (`hr_plural_modifier`) | A plural noun in front of another noun (dogswalker, shoesstore): English puts the singular there. | 0 or -2 | from the name | [S40](#sources) |
| 320 | **British spelling in .com** (`lang_regional_spelling`) | Colour, centre, tyre: in .com the American spelling is the market. Fine in .uk, .au, .ca. | 0 or -1 | from the name | [S40](#sources) |

### Languages & markets

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 321 | **Rude in another big language** (`lang_vulgar_extended`) | An obscenity in a language the main foreign check doesn't cover (Nordic, Russian, Turkish, Arabic, Hindi, Japanese, Korean, Mandarin): the Fitta, Mondelez and Pajero renames. | -3 or -5 | from the name | [S39](#sources) |
| 322 | **Too many pinyin syllables** (`lang_pinyin_pin_count`) | Chinese buyers prize two-syllable pinyin ('2-pin is king'); five or more syllables is unsellable to end users. (Four drew bids in GoDaddy's file, so only five or more count.) | 0 or -3 | from the name | [S39](#sources) |
| 323 | **German compound word** (`lang_de_compound`) | Two German words joined (ferienwohnung, autohaus): German buyers prefer their own language, the second biggest buyer nationality at Sedo; worth most in .de. | +1 or +3 | from the name | [S39](#sources) |

### Legal

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 324 | **Celebrity's name** (`leg_celebrity_name`) | A living celebrity's name: celebrities who trade on their names win UDRP cases, and nobody else can use it. | -12 | from the name | [S39](#sources) |
| 325 | **Politician's name** (`leg_politician_name`) | A sitting or recent politician's name: panels rarely transfer them, but the buyers vanish after the campaign. | -4 | from the name | [S39](#sources) |
| 326 | **Complaint name** (`leg_gripe_pattern`) | A brand plus sucks, scam, fraud or complaints: 'sucks' doesn't avoid confusing similarity, and parked use is bad faith. A generic word plus a complaint word has no buyer either. | -4 or -10 | from the name | [S39](#sources) |
| 327 | **Phishing shape** (`leg_generic_phish_finance`) | A finance word plus login, verify or secure (securebanklogin, walletverify): the shape of phishing sites, blocked by browsers and registrars even with no brand in it. | -8 | from the name | [S39](#sources) |
| 328 | **Claims a licence or degree** (`leg_credential_claim`) | University and accredited are restricted business-name words; a profession or diploma beside buy, fast or fake is a diploma mill. | -3 or -10 | from the name | [S39](#sources) |
| 329 | **Protected emblem** (`leg_charity_emblem`) | Olympic, Red Cross, UNICEF, Interpol: protected by treaty or statute, no private buyer can use them. | -3 or -10 | from the name | [S39](#sources) |
| 330 | **Child safety** (`leg_child_safety`) | A child term beside an adult one, or a term that only means abuse: registries suspend such names on sight. Caps the score at 5. | -15, score capped at 5 | from the name | [S39](#sources) |
| 331 | **Extremist name or code** (`leg_extremist_terms`) | Terrorist or hate-group names and codes (1488): registrars' policies forbid them. 88 alone is not counted: it is a lucky number in China. | -12, score capped at 10 | from the name | [S39](#sources) |
| 332 | **Sacred name misused** (`cul_religious_misuse`) | A sacred name beside an adult, profane, negative, alcohol or pork word: the kind of pairing that forced product recalls. A sacred word alone is fine. | -8 | from the name | [S39](#sources) |
| 333 | **Place name, not just a brand** (`leg_geo_brand_shield`) | A brand word that is also a real city (Versailles-type cases) with nothing from the brand's trade beside it: panels refuse automatic rights to place names, so part of the brand-word risk falls away. | 0 or +3 | from the name | [S39](#sources) |

### Sound & speech

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 334 | **All front vowels** (`phon_bright_vowels`) | Every vowel is made at the front of the mouth (ee, i, ay, e, a as in cat), which people hear as bright, light and quick. Checked on real names. | 0 to +0.55 | from the name | [S46](#sources) [S42](#sources) |
| 335 | **Galloping three beats** (`phon_dactyl`) | Strong-weak-weak (Amazon, Oracle, Wikipedia-style endings): an easy chant. A reasoned guess, kept small. | 0 to +0.55 | from the name | [S46](#sources) [S42](#sources) |
| 336 | **Coined and unlike any word** (`phon_distinct_and_sayable`) | A sayable coined name with no common word one sound or one letter away is clearly its own brand. A reasoned guess, kept small. | 0 to +0.2 | from the name | [S46](#sources) [S42](#sources) |
| 337 | **Vowel missing near the end** (`phon_dropped_vowel`) | checkr, drapr, roofr: the listener will type the missing vowel. Checked on real names. | -0.25 to 0 | from the name | [S46](#sources) [S42](#sources) |
| 338 | **Two equal beats** (`phon_equal_beats`) | Two one-syllable content words (BrightDeck, FoxTrail, StoneBridge): the most compact compound. A reasoned guess, kept small. | 0 to +1.4 | from the name | [S46](#sources) [S42](#sources) |
| 339 | **Heavy buzzing consonants** (`phon_harsh_load`) | Three or more voiced hard sounds (b, d, g, v, z, j) and few others: heard as harsh. Exempt for tough trades. Checked on real names. | -0.12 to 0 | from the name | [S46](#sources) [S42](#sources) |
| 340 | **Ends in a consonant pile** (`phon_heavy_ending`) | The last syllable ends in three consonants, or two hard stops (abrupt, contracts), which people drop in speech. Checked on real names. | -0.2 to 0 | from the name | [S46](#sources) [S42](#sources) |
| 341 | **Start English does not allow** (`phon_impossible_start`) | A coined name opens with letters no common English word starts with (vl, mb, rd, zl). A reasoned guess, kept small. | -0.2 to 0 | from the name | [S46](#sources) [S42](#sources) |
| 342 | **Extra vowels in Japanese** (`phon_ja_added_vowels`) | Counts consonants a Japanese speaker must pad with a vowel ("strike" becomes su-to-ra-i-ku). Checked on real names. | -0.57 to +0.57 | from the name | [S46](#sources) [S42](#sources) |
| 343 | **Dense syllables** (`phon_letters_per_syllable`) | Five or more letters packed into each syllable is slow to read (strengths, breakthroughs). A reasoned guess, kept small. | -0.1 to 0 | from the name | [S46](#sources) [S42](#sources) |
| 344 | **Opens with V or Z** (`phon_lively_start`) | Starts with the v or z sound, which a leading naming agency rates the most alive and the fastest. A reasoned guess, kept small. | 0 to +0.53 | from the name | [S46](#sources) [S42](#sources) |
| 345 | **Two or more doubled letters** (`phon_many_doubles`) | coffeeballoon, bookkeeper: every double is a chance to miss or add a letter. A reasoned guess, kept small. | -0.8 to 0 | from the name | [S46](#sources) [S42](#sources) |
| 346 | **Odd spelling of a real word** (`phon_respelled_word`) | A coined name that sounds exactly like a common word (quik, slik, krab): people distrust it and type the real one. Checked on real names. | -0.4 to 0 | from the name | [S46](#sources) [S42](#sources) |
| 347 | **Letters read alike in most languages** (`phon_same_everywhere`) | A coined name built only from letters with one value across European languages, in simple syllables. A reasoned guess, kept small. | 0 to +0.1 | from the name | [S46](#sources) [S42](#sources) |
| 348 | **Tongue twister** (`phon_tongue_twister`) | Switches between near sounds (s and sh, r and l) too often to say fast. A reasoned guess, kept small. | -1 to 0 | from the name | [S46](#sources) [S42](#sources) |
| 349 | **Three-consonant start** (`phon_triple_onset`) | A syllable that starts with str, spr, spl, scr or skw is hard for children, learners and speech tools. A reasoned guess, kept small. | -0.1 to 0 | from the name | [S46](#sources) [S42](#sources) |
| 350 | **Vowel runs into vowel** (`phon_vowel_gap`) | Two vowel sounds meet at the join (radioapp, ecoart): speakers insert a glide or a pause. A reasoned guess, kept small. | -0.1 to 0 | from the name | [S46](#sources) [S42](#sources) |
| 351 | **Faint first sound** (`phon_weak_first_sound`) | Starts with h, f, th or a weak "uh": the first sound is the quietest and gets cut by phones and voice tools. A reasoned guess, kept small. | -0.1 to 0 | from the name | [S46](#sources) [S42](#sources) |

### Invented & brandable names

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 352 | **Blend with even halves** (`brnd_blend_balanced`) | Neither word is squeezed to a scrap. Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) [S45](#sources) |
| 353 | **Blend whose words share letters** (`brnd_blend_overlap`) | The two source words overlap at the join (travel+velocity, net+flicks): nothing is lost. Checked on real names. | 0 to +0.9 | from the name | [S42](#sources) [S45](#sources) |
| 354 | **Both source words easy to guess** (`brnd_blend_recoverable`) | Each half points to one word only (ver-izon: horizon). Checked on real names. | 0 to +0.9 | from the name | [S42](#sources) [S45](#sources) |
| 355 | **Blend that keeps its first word whole** (`brnd_blend_whole_front`) | People recognise the start first, so a full first word plus a recognisable end works (snap+chat, spot+ify). Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S45](#sources) |
| 356 | **Blend no longer than its longer word** (`brnd_blend_word_length`) | A good blend sounds as long as one of its parts (groupon has two beats, like coupon). Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) [S45](#sources) |
| 357 | **Brand-like at both ends** (`brnd_both_ends_brand`) | A brand-like start and a brand-like finish together: a strong sign someone built the name on purpose. Checked on real names. | -0.68 to +0.45 | from the name | [S42](#sources) [S45](#sources) |
| 358 | **New first letter on a known word** (`brnd_changed_first`) | Binance (finance), Vanta (Santa/manta), Zenter (center): a rhyme that is easy to recall. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S45](#sources) |
| 359 | **New last letter on a known word** (`brnd_changed_last`) | Coveo, nativo, indix: a word with its last letter swapped for a, o, i, y or x. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S45](#sources) |
| 360 | **Clear opening of a known word** (`brnd_clipped_root_clear`) | Four to six letters that can only be the start of one common word (verit-, cogni-, algo-): hinted meaning without spelling it out. Checked on real names. | 0 to +0.4 | from the name | [S42](#sources) [S45](#sources) |
| 361 | **Closing consonant group** (`brnd_closing_cluster`) | A name can close on -nt or -ct; an unseen closing group (-mbgf, -fvt) cannot be said. Checked on real names. | -0.4 to +0.2 | from the name | [S42](#sources) [S45](#sources) |
| 362 | **Closing two letters** (`brnd_closing_pair`) | Scores the last two letters the same way: -ix, -ly, -ic, -er rise; -ts, -ps, -ai, -aa fall. Checked on real names. | -0.65 to +0.98 | from the name | [S42](#sources) [S45](#sources) |
| 363 | **Ends on a doubled consonant** (`brnd_double_ending`) | Ends -gg, -tt, -dd, -zz, -rr, -pp (not -ll or -ss). Checked on real names. | -0.2 to 0 | from the name | [S42](#sources) [S45](#sources) |
| 364 | **Starts with a doubled letter** (`brnd_double_opening`) | aatlasio, mmifits, fftyzr: chosen because the plain name was taken. Checked on real names. | -0.3 to 0 | from the name | [S42](#sources) [S45](#sources) |
| 365 | **Double that English avoids** (`brnd_double_rare`) | jj, hh, kk, vv, ww, xx, yy, qq, uu, aa, ii look like a stuck key. Checked on real names. | -0.2 to 0 | from the name | [S42](#sources) [S45](#sources) |
| 366 | **Two doubled pairs** (`brnd_double_two_sets`) | Two doubles to remember (yottaa, unffikrr). Checked on real names. | -0.55 to 0 | from the name | [S42](#sources) [S45](#sources) |
| 367 | **Known root at the end** (`brnd_end_classic_root`) | -gen, -nova, -vera, -lux, -lytics, -metrics, -logix close a coined name with meaning. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S45](#sources) |
| 368 | **Ends in aa, ii, uu, oa, ae, ao** (`brnd_end_double_vowel`) | A tail nobody can say or spell after hearing it. Checked on real names. | -0.3 to 0 | from the name | [S42](#sources) [S45](#sources) |
| 369 | **-ent, -ant, -ence, -ance ending** (`brnd_end_ent_ant`) | Reads like a real noun or adjective (Joyent, Nexant, Momence). Checked on real names. | 0 to +0.52 | from the name | [S42](#sources) [S45](#sources) |
| 370 | **-ic, -iq, -ics ending** (`brnd_end_ic`) | An adjective-like close (Automattic, Hologic, Optic). Checked on real names. | 0 to +2.55 | from the name | [S42](#sources) [S45](#sources) |
| 371 | **-ify on a real word** (`brnd_end_ify_on_word`) | Shopify, Spotify, Expensify: the front must be a word to work. Checked on real names. | 0 to +0.3 | from the name | [S42](#sources) [S45](#sources) |
| 372 | **-io, -eo ending** (`brnd_end_io_eo`) | Vimeo, Twilio, Rubrio: light and open. Checked on real names. | 0 to +0.3 | from the name | [S42](#sources) [S45](#sources) |
| 373 | **-ity, -ety ending** (`brnd_end_ity`) | Udacity, Doximity, Cohesity: borrowed trust from words like quality. Checked on real names. | 0 to +0.6 | from the name | [S42](#sources) [S45](#sources) |
| 374 | **-ium, -ion, -eon ending** (`brnd_end_ium_ion`) | Sounds like an element or a finished thing (Cerebrium, Tealium). Checked on real names. | 0 to +0.38 | from the name | [S42](#sources) [S45](#sources) |
| 375 | **-ix, -ox ending** (`brnd_end_ix_ox`) | A crisp technical close (Netflix, Xerox, Nutanix). Checked on real names. | 0 to +0.52 | from the name | [S42](#sources) [S45](#sources) |
| 376 | **-ly on a real word** (`brnd_end_ly_on_word`) | Grammarly, Speechly, Scopely: -ly works when the front is a real word and the whole is not an adverb. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S45](#sources) |
| 377 | **Ends in z** (`brnd_end_plural_z`) | -z standing in for a plural -s (stickerz), or an unfamiliar foreign close. Checked on real names. | -0.2 to 0 | from the name | [S42](#sources) [S45](#sources) |
| 378 | **Short coined head + image word** (`brnd_end_scene_word`) | A two-to-four-letter head on base, flow, wave, box, forge, sphere... (Supabase, Uiflow). Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S45](#sources) |
| 379 | **Name ending repeats the extension** (`brnd_ext_echo`) | stackio.io or kivai.ai says the extension twice and is misheard. A reasoned guess, kept small. | -0.5 to 0 | from the name | [S42](#sources) [S45](#sources) |
| 380 | **Short coined name in a start-up extension** (`brnd_ext_short_coined`) | A sayable coined name of six letters or fewer still sells outside .com when the extension is .ai, .io, .co or .app. A reasoned guess, kept small. | 0 to +0.5 | from the name | [S42](#sources) [S45](#sources) |
| 381 | **First letter brands favour** (`brnd_first_letter`) | C, V, E and P start far more company names than ordinary domains; J and H fewer. Checked on real names. | -0.8 to +0.8 | from the name | [S42](#sources) [S45](#sources) |
| 382 | **Light opening syllable** (`brnd_first_syllable_open`) | Starts consonant-vowel-consonant-vowel (ki-vo, za-pi, ro-ku), whatever follows. Checked on real names. | 0 to +0.15 | from the name | [S42](#sources) [S45](#sources) |
| 383 | **Fresh but not odd** (`brnd_fresh_not_odd`) | The sweet spot: company-like letters, not a near-copy of an everyday word, and not too ordinary. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S45](#sources) |
| 384 | **Inner consonant pair** (`brnd_join_unseen`) | Between two vowels, familiar pairs (nt, rd, ll) read smoothly; pairs English never uses there (kb, gv) trip the tongue. Checked on real names. | -0.25 to +0.12 | from the name | [S42](#sources) [S45](#sources) |
| 385 | **Last letter brands favour** (`brnd_last_letter`) | Names end well in o, y, e, x or r; endings in f, j, w, b, v, g look unfinished. Checked on real names. | -0.3 to +0.2 | from the name | [S42](#sources) [S45](#sources) |
| 386 | **Length curve for coined names** (`brnd_len_coined`) | Invented names past eight letters lose company buyers quickly; seven letters is still in the good zone. Checked on real names. | -2.55 to +0.85, times 0.75 | from the name | [S42](#sources) [S45](#sources) |
| 387 | **Letters per syllable** (`brnd_letters_per_syllable`) | How much spelling each spoken beat costs: light syllables (ka-yo-ko) against packed ones (strength). Checked on real names. | -0.2 to +0.1 | from the name | [S42](#sources) [S45](#sources) |
| 388 | **Flowing consonants** (`brnd_liquid_sound`) | Mostly l, m, n and r (Lumen, Mimir, Armani): the smooth-sounding group. Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) [S45](#sources) |
| 389 | **Reads like a listed company name** (`brnd_listed_company_pairs`) | Average letter-pair likelihood under coined names of US-listed companies, not general English. Checked on real names. | -0.68 to +0.68 | from the name | [S42](#sources) [S45](#sources) |
| 390 | **Sayable with no near neighbour** (`brnd_lone_island`) | No everyday word within two edits: distinctive to say, search and protect. Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) [S45](#sources) |
| 391 | **Long and nothing to hold on to** (`brnd_long_no_root`) | Eight or more letters with no word, blend or Romance word in sight. Checked on real names. | -1.2 to 0 | from the name | [S42](#sources) [S45](#sources) |
| 392 | **One striking letter** (`brnd_one_hook_letter`) | A single z, x, v or q in a short sayable name is a hook (Zillow, Canva); three or more is noise. Checked on real names. | -0.7 to +0.35 | from the name | [S42](#sources) [S45](#sources) |
| 393 | **Every syllable ends in a vowel** (`brnd_open_syllables`) | No consonant ever closes a syllable (nu-vo-la, to-yo-ta), so the name says the same in most languages. Checked on real names. | 0 to +0.55 | from the name | [S42](#sources) [S45](#sources) |
| 394 | **Opening consonant group** (`brnd_opening_cluster`) | Sp-, tr-, cl-, pl- and similar open names well; a group English never starts with (mcl-, xs-, dj-) stops people. Checked on real names. | -0.4 to +0.2 | from the name | [S42](#sources) [S45](#sources) |
| 395 | **Opening two letters** (`brnd_opening_pair`) | Scores the first two letters by how much more often companies use them than ordinary registrants. Checked on real names. | -1.1 to +1.65 | from the name | [S42](#sources) [S45](#sources) |
| 396 | **Number word in the pair** (`brnd_pair_number_word`) | OneSignal, FiveStars, ZeroCater: a spelled-out number is concrete and memorable. Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) [S45](#sources) |
| 397 | **Plural second word** (`brnd_pair_plural_end`) | DataClinics, IdleJobs: plural makes it a list, not a brand. Checked on real names. | -0.2 to 0 | from the name | [S42](#sources) [S45](#sources) |
| 398 | **Both words familiar** (`brnd_pair_rare_word`) | Brand pairs use words everyone knows; a rare half breaks the pair. Checked on real names. | -0.1 to +0.1 | from the name | [S42](#sources) [S45](#sources) |
| 399 | **Word + image word** (`brnd_pair_scene_end`) | Second word is a picture people build brands on: base, flow, wave, forge, bird, bridge, stack. Checked on real names. | 0 to +0.5 | from the name | [S42](#sources) [S45](#sources) |
| 400 | **Short word first** (`brnd_pair_short_front`) | A three-to-five-letter first word, no longer than the second, gives a quick start. Checked on real names. | 0 to +0.8 | from the name | [S42](#sources) [S45](#sources) |
| 401 | **Two words in nine letters** (`brnd_pair_total_length`) | Two short words that fit in nine letters are bought as brands; past thirteen it is a phrase. Checked on real names. | -1.2 to +1.2 | from the name | [S42](#sources) [S45](#sources) |
| 402 | **Two one-beat words** (`brnd_pair_two_beats`) | Hub-Spot, Snap-Chat, Mail-Chimp: two stressed beats and done. Checked on real names. | 0 to +0.25 | from the name | [S42](#sources) [S45](#sources) |
| 403 | **Romance word with a new last vowel** (`brnd_romance_near`) | One vowel away from a Romance word (vert+o, nov+o): sounds meaningful, legally fresher. Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) [S45](#sources) |
| 404 | **Romance-language word** (`brnd_romance_word`) | The name is a real Spanish, Italian, French or Portuguese word, any part of speech (nuvola, avvio, resolver). Checked on real names. | 0 to +0.3 | from the name | [S42](#sources) [S45](#sources) |
| 405 | **Business word inside a coined name** (`brnd_root_business`) | A money, health, data, travel or work word at either edge of a coined name tells buyers the trade. Checked on real names. | 0 to +1.2 | from the name | [S42](#sources) [S45](#sources) |
| 406 | **Five-letter sound shape** (`brnd_shape_5`) | Rates the consonant-vowel shape of a five-letter coined name. Checked on real names. | -1.95 to +1.3 | from the name | [S42](#sources) [S45](#sources) |
| 407 | **Six-letter sound shape** (`brnd_shape_6`) | Rates the consonant-vowel shape of a six-letter coined name. Checked on real names. | -1.2 to +0.8 | from the name | [S42](#sources) [S45](#sources) |
| 408 | **Seven-letter sound shape** (`brnd_shape_7`) | Rates the consonant-vowel shape of a seven-letter coined name. Checked on real names. | -1.5 to +1 | from the name | [S42](#sources) [S45](#sources) |
| 409 | **Eight-letter sound shape** (`brnd_shape_8`) | Rates the consonant-vowel shape of an eight-letter coined name. Checked on real names. | -0.4 to +0.3 | from the name | [S42](#sources) [S45](#sources) |
| 410 | **Two beats, seven letters or fewer** (`brnd_short_syllable_brief`) | Meets the brandable brief: two syllables in five to seven letters. Checked on real names. | 0 to +1.27, times 0.6 | from the name | [S42](#sources) [S45](#sources) |
| 411 | **gh, kh, dh, bh, jh, zh, rh** (`brnd_silent_gh`) | Letter pairs English speakers cannot place: silent, hard or breathy? Checked on real names. | -0.3 to 0 | from the name | [S42](#sources) [S45](#sources) |
| 412 | **Known root at the start** (`brnd_start_classic_root`) | nova-, omni-, veri-, neuro-, cogni-, aero- followed by a short coined tail. Checked on real names. | 0 to +0.35 | from the name | [S42](#sources) [S45](#sources) |
| 413 | **re-, en-, un-, co- on a real word** (`brnd_start_verb_prefix`) | Retool, Unbabel, Encord, Cohere: a prefix that turns a word into an action. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S45](#sources) |
| 414 | **Three consonants jammed inside** (`brnd_three_consonants`) | Three consonants between vowels are fine if they split into a real ending and a real start (ns-t), clumsy if not. Checked on real names. | -0.2 to 0 | from the name | [S42](#sources) [S45](#sources) |
| 415 | **Set width of the name** (`brnd_vis_compact`) | Drawn width, not letter count: i, l, t are narrow, m and w wide. Checked on real names. | -0.12 to +0.12 | from the name | [S42](#sources) [S45](#sources) |
| 416 | **Flat, even wordmark** (`brnd_vis_flat_word`) | No letter rises or drops (verizon, xerox, canva): a clean band in a logo. Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) [S45](#sources) |
| 417 | **Two or more m/w** (`brnd_vis_wide_letters`) | m and w are the widest letters and blur together in small sizes. Checked on real names. | -0.1 to 0 | from the name | [S42](#sources) [S45](#sources) |
| 418 | **Vowel start with a clean second beat** (`brnd_vowel_opening`) | Opens vowel-consonant(-consonant)-vowel (a-tari, o-lympus, e-vernote). Checked on real names. | 0 to +0.5 | from the name | [S42](#sources) [S45](#sources) |
| 419 | **Unfamiliar vowel pair** (`brnd_vowel_pair_odd`) | uo, iu, ao, ae, aa, ii, uu, yi, eu, oe and ue inside a name have no agreed sound. Checked on real names. | -0.2 to 0 | from the name | [S42](#sources) [S45](#sources) |
| 420 | **Three vowels in a row** (`brnd_vowel_run`) | Nobody knows where the syllables break (gaiia, jeuxkakioui). Checked on real names. | -0.6 to 0 | from the name | [S42](#sources) [S45](#sources) |
| 421 | **Three different vowels** (`brnd_vowel_variety`) | Three vowels, all different (zapier, vimeo, verizon) make a name easy to tell from others. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S45](#sources) |
| 422 | **Weakest letter pair** (`brnd_weakest_pair`) | One impossible pair spoils a name even if the rest is smooth, so judge the worst pair. Checked on real names. | -0.6 to +0.4 | from the name | [S42](#sources) [S45](#sources) |
| 423 | **Sayable head + real word** (`brnd_word_back_open_head`) | A light syllable in front of a word (re+tool, jop+well) reads as one name; a clump of consonants reads as initials. Checked on real names. | -0.3 to +0.1 | from the name | [S42](#sources) [S45](#sources) |
| 424 | **Word buried in the middle** (`brnd_word_buried`) | A real word with stray letters on both sides cannot be seen (lap+art+ycr). A reasoned guess, kept small. | -1 to 0 | from the name | [S42](#sources) [S45](#sources) |
| 425 | **Real word + proven short tail** (`brnd_word_front_short_tail`) | A whole common word, then a one-to-three-letter tail that companies use (spot+ify, fond+o). Checked on real names. | 0 to +0.35 | from the name | [S42](#sources) [S45](#sources) |
| 426 | **Real word + a, o, i or y** (`brnd_word_plus_open_vowel`) | Clerky, flinto, craftsy: whole word, open ending. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S45](#sources) |

### Company fit

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 427 | **Bare name startups cannot get** (`corp_affix_ready_noun`) | A real noun in .com: most startups with such a name run on get-, use-, try-, -hq or another extension and would want the bare one. Checked on real names. | 0 to +0.4 | from the name | [S42](#sources) |
| 428 | **Good word behind get- or -app** (`corp_affix_stem_quality`) | For get-, use-, try-, with-, -hq and -app names: whether what is left is short enough to be a company. Checked on real names. | -1.2 to +0.6 | from the name | [S42](#sources) |
| 429 | **Tied to one group of customers** (`corp_audience_limited`) | Names the customer (moms, teens, seniors), which shuts out every other customer. Checked on real names. | -0.2 to 0 | from the name | [S42](#sources) |
| 430 | **Biotech-style invented name** (`corp_biotech_coin`) | Invented name with a life-science start or end (immun-, onco-, -gen, -thera, -bio). Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) |
| 431 | **Ending companies avoid** (`corp_coined_ending_down`) | An invented name ending the way expiring names do and company names do not (-ng, -rs, -ns, -es). Checked on real names. | -0.5 to 0 | from the name | [S42](#sources) |
| 432 | **Company-style invented ending** (`corp_coined_ending_up`) | An easy-to-say invented name with an ending startups over-use (-ora, -ium, -io, -ix, -iq, -ta). Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) |
| 433 | **Opening companies avoid** (`corp_coined_opening_down`) | An invented name opening the way expiring names do more than companies. Checked on real names. | -0.1 to 0 | from the name | [S42](#sources) |
| 434 | **Company-style invented opening** (`corp_coined_opening_up`) | An easy-to-say invented name with an opening startups over-use (syn-, ver-, lum-, vel-, rev-). Checked on real names. | 0 to +0.25 | from the name | [S42](#sources) |
| 435 | **Ending past its peak** (`corp_fading_ending`) | Ends in hub, verse, genie, ninja, guru and similar endings that have fallen out of new startup names. Checked on real names. | -0.12 to 0 | from the name | [S42](#sources) |
| 436 | **Shape brand** (`corp_field_shape`) | Built on a shape: an image companies borrow for their name. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) |
| 437 | **Tree and plant brand** (`corp_field_tree`) | Built on a tree or plant: an image companies borrow for their name. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) |
| 438 | **Weather brand** (`corp_field_weather`) | Built on weather: an image companies borrow for their name. Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) |
| 439 | **First word companies favour** (`corp_first_word_up`) | Starts with a word that opens funded-company names far more often than expiring names. Checked on real names. | 0 to +1.05 | from the name | [S42](#sources) |
| 440 | **Company-name fluency score** (`corp_fluency_composite`) | Short, real-word, easy-to-say names, scored the way finance studies of company names do. Checked on real names. | -2 to +4, times 0.75 | from the name | [S42](#sources) |
| 441 | **Word from a well-funded industry** (`corp_funded_sector_word`) | Contains a word from industries where companies raise large rounds (therapeutics, energy, semiconductor, networks, robotics). Checked on real names. | 0 to +2 | from the name | [S42](#sources) |
| 442 | **Established-company adjective** (`corp_heritage_adjective`) | National, general, united, first, pacific or similar in front of a real word: the listed-company style. Checked on real names. | 0 to +0.25 | from the name | [S42](#sources) |
| 443 | **Boastful adjective** (`corp_hype_adjective`) | Contains elite, premium, ultimate, trusted and the like: names say it, funded companies do not. Checked on real names. | -0.35 to 0 | from the name | [S42](#sources) |
| 444 | **Ends in -iq, -db, -fy, -fi** (`corp_iq_db_fy_ending`) | Invented name with a compact product ending. Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) |
| 445 | **Joined by "and"** (`corp_joined_by_and`) | Two things joined with "and" (salt and stone): a shop or restaurant style, rare in funded companies. Checked on real names. | -0.23 to 0 | from the name | [S42](#sources) |
| 446 | **Labs, not lab** (`corp_labs_not_lab`) | Ends in "labs" after a short real word; the singular "lab" does not carry the same signal. Checked on real names. | -0.12 to +0.25 | from the name | [S42](#sources) |
| 447 | **Last word companies favour** (`corp_last_word_up`) | Ends in a word that closes funded-company names far more often than expiring names. Checked on real names. | 0 to +0.85 | from the name | [S42](#sources) |
| 448 | **Word from listed companies** (`corp_listed_company_word`) | Contains a word much more common in stock-listed company names than in expiring names. Checked on real names. | 0 to +1.1 | from the name | [S42](#sources) |
| 449 | **Image + tech or money word** (`corp_metaphor_plus_tech`) | An unrelated image word joined to a software, data or money word (oakdata, mangopay). Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) |
| 450 | **Tied to one narrow product** (`corp_narrow_product`) | Ends in one small product (candles, gutters, wigs): the firm outgrows it. Checked on real names. | -0.2 to 0 | from the name | [S42](#sources) |
| 451 | **Tied to one place** (`corp_place_limited`) | A city of 300,000+ or a country or state at the start or end, with no local service in the name. Checked on real names. | -1.5 to 0 | from the name | [S42](#sources) |
| 452 | **Plural last word** (`corp_plural_ending`) | Ends in an ordinary plural (startups rarely do), leaving out company endings such as labs, robotics, foods and systems. Checked on real names. | -0.75 to 0 | from the name | [S42](#sources) |
| 453 | **Startup respelling of a word** (`corp_respelled_word`) | An invented name that is a common word with one regular startup respelling (blendr, stryde, klarity). Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) |
| 454 | **Ending on the rise** (`corp_rising_ending`) | Ends in a company word whose share of new YC names has grown since 2023: industries, robotics, machines, company, line, wise. Checked on real names. | 0 to +0.45 | from the name | [S42](#sources) |
| 455 | **Room to grow** (`corp_room_to_grow`) | An image or quality word that ties the firm to no product, place or customer, so it still fits after a change of business. Checked on real names. | 0 to +0.5 | from the name | [S42](#sources) |
| 456 | **Two-syllable invented name** (`corp_short_two_syllable_coin`) | Invented, easy to say, 4-7 letters, two syllables at most. Checked on real names. | 0 to +1.35, times 0.7 | from the name | [S42](#sources) |
| 457 | **One-person-business ending** (`corp_solo_trade_ending`) | Ends in a word used by sole traders (photography, coaching, boutique): real businesses, but tiny budgets. Checked on real names. | -1.7 to 0 | from the name | [S42](#sources) |
| 458 | **Hyper-, omni-, poly- names** (`corp_tech_prefix`) | A strong prefix joined to a short ending (hyperloop, polymarket pattern). Checked on real names. | 0 to +0.4 | from the name | [S42](#sources) |
| 459 | **"The" in front of a long name** (`corp_the_long`) | "the" followed by two or more words, not the "company" style. Checked on real names. | -1.3 to 0 | from the name | [S42](#sources) |
| 460 | **The ___ company** (`corp_the_x_company`) | "the" + word + "company" or "co": a deliberate brand style used by recent startups. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) |
| 461 | **Biotech name** (`corp_trade_bio`) | A distinct first word plus a biotech and pharma ending (the way funded and listed firms in that field are named), not a generic word plus the ending. Checked on real names. | -0.6 to +1.2 | from the name | [S42](#sources) |
| 462 | **Robotics, space, defence or chip name** (`corp_trade_deeptech`) | A distinct first word plus a robotics, aerospace, defence and chips ending (the way funded and listed firms in that field are named), not a generic word plus the ending. Checked on real names. | -0.6 to +1.2 | from the name | [S42](#sources) |
| 463 | **Software and data product name** (`corp_trade_devtools`) | A distinct first word plus a software and data ending (the way funded and listed firms in that field are named), not a generic word plus the ending. Checked on real names. | -0.3 to +0.6 | from the name | [S42](#sources) |
| 464 | **Energy company name** (`corp_trade_energy`) | A distinct first word plus a energy ending (the way funded and listed firms in that field are named), not a generic word plus the ending. Checked on real names. | -0.2 to +0.4 | from the name | [S42](#sources) |
| 465 | **Payments and finance product name** (`corp_trade_fintech`) | A distinct first word plus a payments, lending and tax ending (the way funded and listed firms in that field are named), not a generic word plus the ending. Checked on real names. | -0.2 to +0.4 | from the name | [S42](#sources) |
| 466 | **Health brand name** (`corp_trade_health`) | A distinct first word plus a health care ending (the way funded and listed firms in that field are named), not a generic word plus the ending. Checked on real names. | -0.4 to +0.8 | from the name | [S42](#sources) |
| 467 | **Industrial company name** (`corp_trade_industrial`) | A distinct first word plus a manufacturing ending (the way funded and listed firms in that field are named), not a generic word plus the ending. Checked on real names. | -0.2 to +0.4 | from the name | [S42](#sources) |
| 468 | **Two-beat name** (`corp_two_beat`) | Two one-syllable words back to back (door-dash, fire-leaf): the classic two-beat company name. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) |
| 469 | **Colour word brand** (`corp_two_color`) | Built on a colour: an image companies borrow for their name. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) |
| 470 | **Clear and honest adjective brand** (`corp_two_virtue`) | Built on a plain positive quality such as clear, open or true: an image companies borrow for their name. Checked on real names. | 0 to +0.35 | from the name | [S42](#sources) |
| 471 | **Uncommon real word** (`corp_uncommon_real_word`) | A real word that is known but not everyday (ramp, plaid, gusto type): where startups pick most one-word names. Checked on real names. | 0 to +2.7 | from the name | [S42](#sources) |
| 472 | **Short verb + noun** (`corp_verb_noun_short`) | A short everyday verb joined to a noun (snapfish, sendbird). Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) |
| 473 | **Ends in x** (`corp_x_ending_coin`) | Short invented name ending in x, xa or xo. Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) |
| 474 | **Finance house name** (`corp_trade_capital`) | A distinct first word plus a finance and investment ending (the way funded and listed firms in that field are named), not a generic word plus the ending. Checked on real names. | -0.2 to +0.4 | from the name | [S42](#sources) |

### Meaning & imagery

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 475 | **Adjective + idea word** (`mean_adjective_idea`) | A quality in front of a mind word: FreshIdea, DeepLogic. Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) [S43](#sources) |
| 476 | **Word with several live meanings** (`mean_balanced_senses`) | No single meaning dominates (match, charge, scale): room to grow the brand. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S43](#sources) |
| 477 | **Beginning word** (`mean_beginning`) | Launch, origin, dawn, genesis, first: a fresh start. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S43](#sources) |
| 478 | **Word of legs and movement** (`mean_body_movement`) | Words people link to moving the legs: run, trail, dance, climb. A reasoned guess, kept small. | 0 to +0.1 | from the name | [S42](#sources) [S44](#sources) |
| 479 | **Building word** (`mean_build_verb`) | Build, brick, block, scaffold, tower: solid work. A reasoned guess, kept small. | 0 to +0.1 | from the name | [S42](#sources) [S43](#sources) |
| 480 | **Clothing item word** (`mean_clothing_item`) | Shirt, socks, boots, hats: ties the name to one product. Checked on real names. | -0.1 to 0 | from the name | [S42](#sources) [S43](#sources) |
| 481 | **Colour word** (`mean_color`) | A plain colour (blue, green, red, white) in front of or behind another word: BlueApron, RedHat. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S43](#sources) |
| 482 | **Colour + thing** (`mean_color_thing`) | A colour in front of something you can see: RedHat, BlueApron, GreenLantern. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S43](#sources) |
| 483 | **Connecting word** (`mean_connection`) | Link, bridge, mesh, join: words for bringing things together. Checked on real names. | 0 to +0.75 | from the name | [S42](#sources) [S43](#sources) |
| 484 | **House, home, nest, haven** (`mean_dwelling_cliche`) | Shelter words are the default for small home and family brands. Checked on real names. | -0.28 to 0 | from the name | [S42](#sources) [S43](#sources) |
| 485 | **Edge and point word** (`mean_edge`) | Sharp, edge, point, arrow, blade: precision and being ahead. Checked on real names. | 0 to +0.38 | from the name | [S42](#sources) [S43](#sources) |
| 486 | **Energy and power word** (`mean_energy`) | Volt, energy, charge, dynamo: words of stored or moving energy. Checked on real names. | 0 to +0.35 | from the name | [S42](#sources) [S43](#sources) |
| 487 | **Names a feeling** (`mean_feeling_word`) | Passion, desire, anger, delight: said directly instead of suggested. Checked on real names. | -0.1 to 0 | from the name | [S42](#sources) [S43](#sources) |
| 488 | **Flow word** (`mean_flow`) | Flow, stream, tide, drift: smooth movement. Checked on real names. | 0 to +0.3 | from the name | [S42](#sources) [S43](#sources) |
| 489 | **Core and foundation word** (`mean_foundation`) | Core, base, keystone, pillar: the thing others stand on. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S43](#sources) |
| 490 | **Word people find funny** (`mean_funny_word`) | Monkey, turkey, buddy, circus: funny words cost seriousness. Checked on real names. | -0.1 to 0 | from the name | [S42](#sources) [S44](#sources) |
| 491 | **Future and horizon word** (`mean_future`) | Future, next, horizon, ahead, beyond: the name points forward. Checked on real names. | 0 to +0.3 | from the name | [S42](#sources) [S43](#sources) |
| 492 | **Strongly feminine or masculine word** (`mean_gendered_word`) | Words rated far to one side (doll, lace, beard, razor) halve the audience. Checked on real names. | -0.6 to 0 | from the name | [S42](#sources) [S44](#sources) |
| 493 | **Geometry and shape word** (`mean_geometry`) | Vector, axis, prism, cube: exact shapes that signal structure without naming a trade. Checked on real names. | 0 to +0.68 | from the name | [S42](#sources) [S43](#sources) |
| 494 | **Giving and sending verb** (`mean_give_verb`) | Send, share, give, deliver: the name offers something. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S43](#sources) |
| 495 | **Word of doing with the hands** (`mean_hand_action`) | Words linked to hands: grab, build, write, fold. Checked on real names. | 0 to +0.17 | from the name | [S42](#sources) [S44](#sources) |
| 496 | **Ends in a condition word** (`mean_head_condition`) | The last word is a state of being: disorder, poverty, status, silence. Checked on real names. | -0.1 to 0 | from the name | [S42](#sources) [S43](#sources) |
| 497 | **Ends in a word for a group** (`mean_head_group`) | The last word is a body of people: league, crew, team, union. Checked on real names. | 0 to +0.45 | from the name | [S42](#sources) [S43](#sources) |
| 498 | **Ends in an idea or method word** (`mean_head_idea`) | The last word names a way of thinking or a field: logic, vision, method, science. Checked on real names. | 0 to +1.8 | from the name | [S42](#sources) [S43](#sources) |
| 499 | **Ends in a kind of person** (`mean_head_person`) | The last word is a person: SalesDoctor, RoofHunter, CakeBaker. Checked on real names. | -0.35 to 0 | from the name | [S42](#sources) [S43](#sources) |
| 500 | **Idea word + picture word** (`mean_idea_then_picture`) | An abstract word anchored by something visible: FairBridge, QuickHorse, TrueLamp. Checked on real names. | 0 to +0.4 | from the name | [S42](#sources) [S44](#sources) |
| 501 | **Image word + business word** (`mean_image_business_head`) | A picture word in front of what the company is: HarborCapital, BeaconHealth, OrbitLabs. Checked on real names. | 0 to +1.5 | from the name | [S42](#sources) [S43](#sources) |
| 502 | **-ing word** (`mean_ing_word`) | Baking, trading, running: describes an activity, not a company. Checked on real names. | -0.45 to 0 | from the name | [S42](#sources) [S43](#sources) |
| 503 | **Family member word** (`mean_kinship`) | Mom, dad, grandma, uncle, sister: narrow and homely. Checked on real names. | -0.2 to 0 | from the name | [S42](#sources) [S43](#sources) |
| 504 | **Word learned later in life** (`mean_learned_word`) | Words learned at school age or after (property, insurance, contract) sound professional. Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) [S44](#sources) |
| 505 | **Light and glow word** (`mean_light`) | Light, beam, glow, lantern, spark: the most natural image for an idea or for hope. Checked on real names. | 0 to +0.3 | from the name | [S42](#sources) [S43](#sources) |
| 506 | **Thinking word** (`mean_mind`) | Mind, insight, logic, brain, wise: words about intelligence. Checked on real names. | 0 to +0.3 | from the name | [S42](#sources) [S43](#sources) |
| 507 | **Calm, unloaded word** (`mean_neutral_tone`) | Neither pleasant nor unpleasant, and not exciting: line, frame, board. Leaves the meaning to the company. Checked on real names. | 0 to +0.15 | from the name | [S42](#sources) [S44](#sources) |
| 508 | **Works as a noun and a verb** (`mean_noun_and_verb`) | One word that is both a thing and an action: launch, spark, bridge. Checked on real names. | 0 to +0.25 | from the name | [S42](#sources) [S43](#sources) |
| 509 | **Opening word** (`mean_open`) | Open, door, gate, key, unlock: access and possibility. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S43](#sources) |
| 510 | **Luxury claim** (`mean_overused_luxury`) | Luxury, elite, exclusive, premium, VIP: says expensive instead of showing it. Checked on real names. | -0.25 to 0 | from the name | [S42](#sources) [S43](#sources) |
| 511 | **Royal cliche** (`mean_overused_royal`) | King, queen, royal, crown, empire: registered by thousands, chosen by almost no funded company. Checked on real names. | -0.35 to 0 | from the name | [S42](#sources) [S43](#sources) |
| 512 | **Guys, girls and ladies** (`mean_people_type`) | Guy, girl, boys, man, lady, dude as part of the name. Checked on real names. | -0.3 to 0 | from the name | [S42](#sources) [S43](#sources) |
| 513 | **Religious word** (`mean_religious`) | Church, bible, gospel, angel, blessed: a narrow set of buyers. Checked on real names. | -0.5 to 0 | from the name | [S42](#sources) [S43](#sources) |
| 514 | **Season word** (`mean_season`) | Spring, summer, autumn, winter, solstice. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S43](#sources) |
| 515 | **Protection word** (`mean_shield`) | Guard, shield, vault, armor: words for keeping things safe. Checked on real names. | 0 to +0.68 | from the name | [S42](#sources) [S43](#sources) |
| 516 | **Seeing word** (`mean_sight`) | Vision, lens, scope, view: words about seeing clearly. Checked on real names. | 0 to +0.83 | from the name | [S42](#sources) [S43](#sources) |
| 517 | **Signal and pulse word** (`mean_signal`) | Signal, pulse, beacon, radar, ping: something sent out and noticed. Checked on real names. | 0 to +0.45 | from the name | [S42](#sources) [S43](#sources) |
| 518 | **One image word alone** (`mean_single_image_word`) | The whole name is one picture word: Beacon, Compass, Prism. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S43](#sources) |
| 519 | **Small and precise size word** (`mean_small`) | Little, mini, micro, bit, dot, drop: modest and friendly. Checked on real names. | 0 to +0.25 | from the name | [S42](#sources) [S43](#sources) |
| 520 | **Layer and stack word** (`mean_stack`) | Stack, layer, deck, tier: how builders of software and systems describe order. Checked on real names. | 0 to +0.38 | from the name | [S42](#sources) [S43](#sources) |
| 521 | **Word linked to the head** (`mean_thinking_strength`) | Words people link to thinking and attention: learn, vision, logic. Checked on real names. | 0 to +0.15 | from the name | [S42](#sources) [S44](#sources) |
| 522 | **Two images side by side** (`mean_two_images`) | Two picture words from different themes make a brand with no trade: RocketLane, StarBridge. Checked on real names. | 0 to +0.75 | from the name | [S42](#sources) [S43](#sources) |
| 523 | **Verb + adjective** (`mean_verb_adjective`) | An order with a result: ThinkBig, StaySafe, LearnFast. Checked on real names. | 0 to +0.35 | from the name | [S42](#sources) [S43](#sources) |
| 524 | **Verb + object you can hold** (`mean_verb_thing`) | Do something with a real thing: BuildBox, SendCrate. Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) [S43](#sources) |
| 525 | **Two verbs** (`mean_verb_verb`) | Two actions together: LearnGrow, SendBring. Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) [S43](#sources) |
| 526 | **Word everybody uses** (`mean_very_familiar`) | Every word is rated as part of daily life: home, phone, coffee. A reasoned guess, kept small. | 0 to +0.1 | from the name | [S42](#sources) [S44](#sources) |
| 527 | **Strongly visual word** (`mean_visual_strength`) | A word known mainly by sight: logo-ready. Checked on real names. | 0 to +0.1 | from the name | [S42](#sources) [S44](#sources) |
| 528 | **Weather word** (`mean_weather`) | Storm, thunder, breeze, frost, cloud: natural force. Checked on real names. | 0 to +0.2 | from the name | [S42](#sources) [S43](#sources) |
| 529 | **Desk and table word** (`mean_workspace`) | Desk, table, bench, board: the place where work happens. Checked on real names. | 0 to +0.3 | from the name | [S42](#sources) [S43](#sources) |
| 530 | **Zero, one and first** (`mean_zero_one`) | Zero, one, single, dual, double, triple: a number that is an idea, not a count. Checked on real names. | 0 to +0.3 | from the name | [S42](#sources) [S43](#sources) |

### Industry demand

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 531 | **Addiction and recovery** (`ind_addiction`) | Names rehab, detox or sobriety: few buyers, but very high value per patient. Checked on real names. | 0 to +0.17 | from the name | [S47](#sources) [S48](#sources) |
| 532 | **AI models and computing power** (`ind_aiinfra`) | Names the machinery behind AI (models, chips, inference) rather than 'ai' itself. Checked on real names. | 0 to +0.88 | from the name | [S47](#sources) [S48](#sources) |
| 533 | **Wine, beer and spirits** (`ind_alcohol`) | Names alcoholic drinks or the places that make them. Checked on real names. | 0 to +0.2 | from the name | [S47](#sources) [S48](#sources) |
| 534 | **Clothing and streetwear** (`ind_apparel`) | Names clothes: vast numbers of small shops, modest prices. Checked on real names. | 0 to +0.33 | from the name | [S47](#sources) [S48](#sources) |
| 535 | **Private aviation and flight** (`ind_aviation`) | Names jets, charters or pilots: few buyers, very high spend. Checked on real names. | 0 to +0.75 | from the name | [S47](#sources) [S48](#sources) |
| 536 | **Bakery, sweets and snacks** (`ind_bakery`) | Names baked goods, sweets or snacks. Checked on real names. | 0 to +0.53 | from the name | [S47](#sources) [S48](#sources) |
| 537 | **Biotech and life sciences** (`ind_biotech`) | Names drug discovery, genes, cells or lab science. Checked on real names. | 0 to +5 | from the name | [S47](#sources) [S48](#sources) |
| 538 | **Camping and the outdoors** (`ind_camping`) | Names camping, hiking or outdoor kit. A reasoned guess, kept small. | 0 to +0.15 | from the name | [S47](#sources) [S48](#sources) |
| 539 | **Chips, photonics and electronics** (`ind_chips`) | Names semiconductors or electronic parts. Checked on real names. | 0 to +0.3 | from the name | [S47](#sources) [S48](#sources) |
| 540 | **Carbon, climate and sustainability services** (`ind_climate`) | Names carbon accounting or climate work: interest has cooled since 2023. Checked on real names. | 0 to +0.2 | from the name | [S47](#sources) [S48](#sources) |
| 541 | **Coffee and tea** (`ind_coffee`) | Names coffee or tea, a steady maker of small brands. Checked on real names. | 0 to +2.7 | from the name | [S47](#sources) [S48](#sources) |
| 542 | **Collectibles, cards and antiques** (`ind_collecting`) | Names collecting: trading cards, coins, antiques. Checked on real names. | 0 to +0.85 | from the name | [S47](#sources) [S48](#sources) |
| 543 | **Martial arts and boxing** (`ind_combat`) | Names a fight sport or its school. A reasoned guess, kept small. | 0 to +0.15 | from the name | [S47](#sources) [S48](#sources) |
| 544 | **Defence and national security** (`ind_defence`) | Names military or security technology, with record venture funding in 2025. A reasoned guess, kept small. | 0 to +0.3 | from the name | [S47](#sources) [S48](#sources) |
| 545 | **Dental specialties** (`ind_dental`) | Names a dental treatment or practice, a trade with dense local practices and costly ads. Checked on real names. | 0 to +3.7 | from the name | [S47](#sources) [S48](#sources) |
| 546 | **Developer tools and data** (`ind_devtools`) | Names software for programmers and data teams. Checked on real names. | 0 to +2.2 | from the name | [S47](#sources) [S48](#sources) |
| 547 | **E-commerce tools and wholesale** (`ind_ecomtools`) | Names selling online or in bulk. Checked on real names. | 0 to +0.45 | from the name | [S47](#sources) [S48](#sources) |
| 548 | **Running, cycling and triathlon** (`ind_endurance`) | Names running, cycling or endurance sport. A reasoned guess, kept small. | 0 to +0.3 | from the name | [S47](#sources) [S48](#sources) |
| 549 | **Events, parties and venues** (`ind_events`) | Names planning or hosting an event. Checked on real names. | 0 to +0.1 | from the name | [S47](#sources) [S48](#sources) |
| 550 | **Roofing, siding and exterior trades** (`ind_exterior`) | Names big-ticket work on the outside of a house, among the dearest trade leads. Checked on real names. | 0 to +3 | from the name | [S47](#sources) [S48](#sources) |
| 551 | **Eye care and hearing** (`ind_eyeear`) | Names glasses, eye clinics or hearing aids. Checked on real names. | 0 to +0.23 | from the name | [S47](#sources) [S48](#sources) |
| 552 | **Furniture and home decor** (`ind_furniture`) | Names furniture, lighting or home textiles. Checked on real names. | 0 to +0.9 | from the name | [S47](#sources) [S48](#sources) |
| 553 | **Golf** (`ind_golf`) | Names golf: older, richer buyers. Checked on real names. | 0 to +4 | from the name | [S47](#sources) [S48](#sources) |
| 554 | **Healthy, plant-based and special diets** (`ind_healthyfood`) | Names food bought for health or ethics. A reasoned guess, kept small. | 0 to +0.12 | from the name | [S47](#sources) [S48](#sources) |
| 555 | **Hotels and places to stay** (`ind_hotels`) | Names a place to stay. Checked on real names. | 0 to +5 | from the name | [S47](#sources) [S48](#sources) |
| 556 | **IT support and managed services** (`ind_itservices`) | Names outsourced IT, sold on monthly contracts. Checked on real names. | 0 to +0.45 | from the name | [S47](#sources) [S48](#sources) |
| 557 | **Longevity and biohacking** (`ind_longevity`) | Names living longer, hormones or recovery technology. A reasoned guess, kept small. | 0 to +0.1 | from the name | [S47](#sources) [S48](#sources) |
| 558 | **Manufacturing and machining** (`ind_manufacturing`) | Names making parts and goods: direct industrial buyers, little price haggling. Checked on real names. | 0 to +0.25 | from the name | [S47](#sources) [S48](#sources) |
| 559 | **Boats, yachts and marine** (`ind_marine`) | Names boats or the services around them. Checked on real names. | 0 to +0.75 | from the name | [S47](#sources) [S48](#sources) |
| 560 | **Plumbing, heating and electrical** (`ind_mechanical`) | Names urgent mechanical trades with steady local buyers. A reasoned guess, kept small. | 0 to +0.2 | from the name | [S47](#sources) [S48](#sources) |
| 561 | **Medical devices and supplies** (`ind_meddevice`) | Names medical equipment, scanners or hospital supply. Checked on real names. | 0 to +0.3 | from the name | [S47](#sources) [S48](#sources) |
| 562 | **Medical specialties** (`ind_medpractice`) | Names a doctor's specialty or a kind of clinic. Checked on real names. | 0 to +3.25 | from the name | [S47](#sources) [S48](#sources) |
| 563 | **Mental health and counselling** (`ind_mentalhealth`) | Names therapy, counselling or a mental condition. A reasoned guess, kept small. | 0 to +0.1 | from the name | [S47](#sources) [S48](#sources) |
| 564 | **Mortgages and home buying** (`ind_mortgage`) | Names mortgages, home finance or closing a house purchase. A reasoned guess, kept small. | 0 to +0.2 | from the name | [S47](#sources) [S48](#sources) |
| 565 | **Tickets, shows and nightlife** (`ind_nightlife`) | Names tickets, clubs or live shows. Checked on real names. | 0 to +1.5 | from the name | [S47](#sources) [S48](#sources) |
| 566 | **Payments and fintech** (`ind_payments`) | Names moving money: cards, checkout, billing, banking software. Checked on real names. | 0 to +2 | from the name | [S47](#sources) [S48](#sources) |
| 567 | **RVs, motorcycles and powersports** (`ind_powersports`) | Names motorhomes, motorbikes and off-road machines. A reasoned guess, kept small. | 0 to +0.12 | from the name | [S47](#sources) [S48](#sources) |
| 568 | **Printing, signs and packaging** (`ind_printsign`) | Names printing, signage or packaging: steady orders from other businesses. A reasoned guess, kept small. | 0 to +0.12 | from the name | [S47](#sources) [S48](#sources) |
| 569 | **Funds, private equity and ventures** (`ind_privatecapital`) | Reads like an investment firm: these firms pay well for a matching .com. Checked on real names. | 0 to +0.5 | from the name | [S47](#sources) [S48](#sources) |
| 570 | **Rentals and property management** (`ind_proprental`) | Names renting or managing property: recurring monthly revenue. Checked on real names. | 0 to +1.5 | from the name | [S47](#sources) [S48](#sources) |
| 571 | **Quantum technology** (`ind_quantum`) | Names quantum computing or physics-led deep tech. A reasoned guess, kept small. | 0 to +0.3 | from the name | [S47](#sources) [S48](#sources) |
| 572 | **Home sales and realty** (`ind_realtors`) | Names buying, selling or agents of homes: one of the largest pools of small firms. Checked on real names. | 0 to +1.4 | from the name | [S47](#sources) [S48](#sources) |
| 573 | **Restaurants and cuisines** (`ind_restaurants`) | Names a restaurant or a cuisine: many buyers, small budgets. Checked on real names. | 0 to +2 | from the name | [S47](#sources) [S48](#sources) |
| 574 | **Damage restoration and pests** (`ind_restoration`) | Names urgent damage work paid by insurers, or pest control. A reasoned guess, kept small. | 0 to +0.35 | from the name | [S47](#sources) [S48](#sources) |
| 575 | **Robots and physical AI** (`ind_robotics`) | Names robots: record venture money in 2025. Checked on real names. | 0 to +1.25 | from the name | [S47](#sources) [S48](#sources) |
| 576 | **Senior care and ageing at home** (`ind_seniorcare`) | Names care for older people, a market growing with the population. A reasoned guess, kept small. | 0 to +0.2 | from the name | [S47](#sources) [S48](#sources) |
| 577 | **Sleep and mattresses** (`ind_sleep`) | Names sleep, beds or a sleep problem. Checked on real names. | 0 to +2.3 | from the name | [S47](#sources) [S48](#sources) |
| 578 | **Solar, batteries and home energy** (`ind_solarstorage`) | Names solar panels or energy storage. Checked on real names. | 0 to +0.4 | from the name | [S47](#sources) [S48](#sources) |
| 579 | **Sports betting and fantasy** (`ind_sportsbetting`) | Names betting products: rich buyers, licensed and volatile. Checked on real names. | 0 to +0.25 | from the name | [S47](#sources) [S48](#sources) |
| 580 | **Tools and hardware** (`ind_tools`) | Names a hand tool, power tool or hardware item. Checked on real names. | 0 to +0.5 | from the name | [S47](#sources) [S48](#sources) |
| 581 | **Waste, recycling and scrap** (`ind_waste`) | Names collecting or reusing waste: dull, steady business buyers. A reasoned guess, kept small. | 0 to +0.1 | from the name | [S47](#sources) [S48](#sources) |
| 582 | **Water treatment and supply** (`ind_water`) | Names clean water, filters or wells. A reasoned guess, kept small. | 0 to +0.1 | from the name | [S47](#sources) [S48](#sources) |
| 583 | **Weddings** (`ind_weddings`) | Names weddings: one-off but high-value orders. Checked on real names. | 0 to +2.1 | from the name | [S47](#sources) [S48](#sources) |
| 584 | **Weight loss and metabolic health** (`ind_weightloss`) | Names weight loss, appetite or blood sugar, the spending wave started by GLP-1 medicines. Checked on real names. | 0 to +1.15 | from the name | [S47](#sources) [S48](#sources) |
| 585 | **Fertility, pregnancy and women's health** (`ind_womenshealth`) | Names fertility, pregnancy, birth or menopause care. A reasoned guess, kept small. | 0 to +0.1 | from the name | [S47](#sources) [S48](#sources) |
| 586 | **Sells to businesses** (`ind_x_b2b_buyer`) | A business-buying word (procurement, wholesale, enterprise, vendor) with a product or trade. Checked on real names. | 0 to +0.45 | from the name | [S47](#sources) [S48](#sources) |
| 587 | **The whole name is a category** (`ind_x_bare_category`) | One industry word and nothing else (Mortgages, Kayak, Payroll): often the dearest names of all. Checked on real names. | 0 to +0.8 | from the name | [S47](#sources) [S48](#sources) |
| 588 | **Clinic or practice name** (`ind_x_clinic_shape`) | A health field plus clinic, center, institute, care or specialists: how practices and clinic groups are named. Checked on real names. | 0 to +0.3 | from the name | [S47](#sources) [S48](#sources) |
| 589 | **Expensive ad clicks** (`ind_x_cpc_high`) | From an industry where a search click costs $7 or more: a name that brings visitors saves that money. Checked on real names. | 0 to +3 | from the name | [S47](#sources) [S48](#sources) |
| 590 | **Data about one industry** (`ind_x_data_word`) | An industry plus data, insights, index or report: names for paid information products. Checked on real names. | 0 to +0.2 | from the name | [S47](#sources) [S48](#sources) |
| 591 | **Franchise-style name** (`ind_x_franchise_shape`) | A trade plus a chain-store noun (MattressDepot, JunkKings, TireBarn): a proven shape for multi-location brands. Checked on real names. | 0 to +1.4 | from the name | [S47](#sources) [S48](#sources) |
| 592 | **Free-content topic** (`ind_x_free_content`) | A topic people expect free (lyrics, wallpapers, jokes, printables): traffic without paying buyers. Checked on real names. | -0.6 to 0 | from the name | [S47](#sources) [S48](#sources) |
| 593 | **Jobs in one field** (`ind_x_job_board`) | A field plus jobs, careers, staffing or hiring: niche job boards and agencies. A reasoned guess, kept small. | 0 to +0.35 | from the name | [S47](#sources) [S48](#sources) |
| 594 | **Trade that needs a licence** (`ind_x_licensed_trade`) | The buyer must hold a licence, which keeps rivals out and prices up. Checked on real names. | 0 to +0.53 | from the name | [S47](#sources) [S48](#sources) |
| 595 | **Customers who stay for years** (`ind_x_lifetime_value`) | A service people keep paying for (insurance, storage, payroll, alarm monitoring, daycare). Checked on real names. | 0 to +1.1 | from the name | [S47](#sources) [S48](#sources) |
| 596 | **Local trade on a tech extension** (`ind_x_local_on_tech_tld`) | A plumber on .io or a daycare on .xyz: the buyers of such names want .com or a local extension. A reasoned guess, kept small. | -1 to 0 | from the name | [S47](#sources) [S48](#sources) |
| 597 | **Marketplace or exchange** (`ind_x_marketplace`) | A place to trade one thing (exchange, auctions, listings, resale) with the thing named. Checked on real names. | 0 to +2.92 | from the name | [S47](#sources) [S48](#sources) |
| 598 | **Built on speed or ease** (`ind_x_need_save_time`) | Promises to save time (instant, quick, same day, easy) on something people buy. Checked on real names. | 0 to +0.35 | from the name | [S47](#sources) [S48](#sources) |
| 599 | **Shop, studio or cafe for one thing** (`ind_x_physical_store`) | A product plus store, shop, boutique, studio or cafe. Checked on real names. | 0 to +2 | from the name | [S47](#sources) [S48](#sources) |
| 600 | **Names a painful problem** (`ind_x_problem`) | The name contains a problem people pay to end (mould, snoring, debt, clogs). Checked on real names. | 0 to +0.85 | from the name | [S47](#sources) [S48](#sources) |
| 601 | **Recurring revenue** (`ind_x_recurring`) | A word for repeat payment (membership, subscription, plan, rental, maintenance) with a product: such buyers earn back a name faster. Checked on real names. | 0 to +0.45 | from the name | [S47](#sources) [S48](#sources) |
| 602 | **Trade with very many small firms** (`ind_x_small_firm_trades`) | Belongs to a trade with hundreds of thousands of one-person firms: many possible buyers, small budgets. Checked on real names. | 0 to +2 | from the name | [S47](#sources) [S48](#sources) |
| 603 | **Supplier to a trade** (`ind_x_supply_house`) | A trade or product plus supply, equipment, wholesale or distributors. Checked on real names. | 0 to +0.55 | from the name | [S47](#sources) [S48](#sources) |
| 604 | **School for one subject** (`ind_x_vertical_school`) | A subject plus academy, school or training: popular to register, weak at resale. Checked on real names. | -0.25 to 0 | from the name | [S47](#sources) [S48](#sources) |
| 605 | **Software for one industry** (`ind_x_vertical_software`) | An industry plus a software word (DentalCRM, FreightAI): the shape of niche software companies. Checked on real names. | 0 to +0.45 | from the name | [S47](#sources) [S48](#sources) |

### Sold vs unsold

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 606 | **Idea word in front** (`sell_abstract_lead`) | Money, energy, wisdom, time and other idea nouns in front fit more kinds of buyer than object nouns. Checked on real names. | 0 to +0.7 | from the name | [S48](#sources) |
| 607 | **Long coined name on .ai** (`sell_ai_coined`) | A made-up name of 8+ letters on .ai competes with free registrations and carries a high renewal. A reasoned guess, kept small. | -0.5 to 0 | from the name | [S48](#sources) |
| 608 | **AI said twice** (`sell_ai_doubled`) | Smartai.ai repeats itself: the extension already says AI. A reasoned guess, kept small. | -1 to 0 | from the name | [S48](#sources) |
| 609 | **One real word on .ai** (`sell_ai_single_word`) | Single words lead .ai resales: short descriptive English words sell best there. A reasoned guess, kept small. | 0 to +1.5 | from the name | [S48](#sources) |
| 610 | **Animal ending** (`sell_animal_tail`) | Animal names (hatchfox, codeowl) give a mascot and are easy to remember. Checked on real names. | 0 to +0.15 | from the name | [S48](#sources) |
| 611 | **Action or tool name on .app or .dev** (`sell_app_dev_tool`) | These extensions are used for products, so a verb or tool word fits. A reasoned guess, kept small. | 0 to +0.5 | from the name | [S48](#sources) |
| 612 | **Phone area code + word** (`sell_area_code_name`) | 615solar only works in one city, and lists are full of machine-made versions; none of 8,118 drew a bid. Checked on real names. | -6 to 0 | from the name | [S48](#sources) |
| 613 | **Bank or trust needs approval** (`sell_bank_licence_word`) | Many US states need regulator approval before a company can use bank or trust in its name. A reasoned guess, kept small. | -0.5 to 0 | from the name | [S48](#sources) |
| 614 | **Book, games, music, story ending** (`sell_book_movie_tail`) | Media-product endings suit games, music and publishing buyers. A reasoned guess, kept small. | 0 to +0.42 | from the name | [S48](#sources) |
| 615 | **Bold, bright, pure, wild in front** (`sell_brand_adjective_lead`) | Short adjectives with a feeling (brightharbor, boldnatural) are the usual front half of a two-word brand. Checked on real names. | 0 to +0.25 | from the name | [S48](#sources) |
| 616 | **Church and ministry words** (`sell_church_words`) | One congregation is usually the only user, on a small budget. A reasoned guess, kept small. | -0.1 to 0 | from the name | [S48](#sources) |
| 617 | **Two common words, 14-20 letters, .com** (`sell_com_long_pair`) | Two clear words in .com stay worth having well past the usual 12-letter rule. Checked on real names. | 0 to +2 | from the name | [S48](#sources) |
| 618 | **Starts with a comparative** (`sell_comparative_lead`) | Better, smarter, faster, safer in front of a noun make a promise a buyer can use. Checked on real names. | 0 to +0.1 | from the name | [S48](#sources) |
| 619 | **Three words that read as two** (`sell_compound_inside`) | Viewcreditcard has three dictionary words but two ideas, so it is easier than a true three-word name. A reasoned guess, kept small. | 0 to +0.35 | from the name | [S48](#sources) |
| 620 | **Coaching, bootcamp, blueprint ending** (`sell_course_tail`) | Online-course names are made for one launch, so few others want them afterwards. Checked on real names. | -0.45 to 0 | from the name | [S48](#sources) |
| 621 | **Summit, expo, festival ending** (`sell_event_tail`) | An event's name is tied to its organiser. A reasoned guess, kept small. | -0.1 to 0 | from the name | [S48](#sources) |
| 622 | **Medicare, Medicaid and other programme names** (`sell_federal_program`) | US law bars using these words in a way that suggests a government link, with a penalty for each message. A reasoned guess, kept small. | -6 to 0 | from the name | [S48](#sources) |
| 623 | **First name in front** (`sell_firstname_lead`) | Joemotor, angelamarketing: a given name with a word points to one small owner. Checked on real names. | -0.2 to 0 | from the name | [S48](#sources) |
| 624 | **First name at the end** (`sell_firstname_tail`) | Repjoe, chefmaria: the name belongs to a person, so few others can use it. Checked on real names. | -0.3 to 0 | from the name | [S48](#sources) |
| 625 | **Two or more mild flaws** (`sell_flaw_stack`) | One small fault can be forgiven; two together usually end the sale. A reasoned guess, kept small. | -0.6 to 0 | from the name | [S48](#sources) |
| 626 | **Foods, coffee, bakery, farm ending** (`sell_food_tail`) | Food endings drew twice the bids predicted: small food brands name themselves this way. Checked on real names. | 0 to +1.85 | from the name | [S48](#sources) |
| 627 | **Group, company, collective ending** (`sell_group_co_tail`) | Adding group or company to a name usually means the shorter name was taken. A reasoned guess, kept small. | -0.35 to 0 | from the name | [S48](#sources) |
| 628 | **Super, mega, hyper, max in front** (`sell_intensifier_prefix`) | Super, ultra, mega and the like sound dated, yet buyers still take them. Checked on real names. | 0 to +0.1 | from the name | [S48](#sources) |
| 629 | **Industry adjective in front** (`sell_latinate_adjective_lead`) | Medical, digital, creative, financial, organic: long adjectives that name a field work well in first place. Checked on real names. | 0 to +0.28 | from the name | [S48](#sources) |
| 630 | **Life, living, style ending** (`sell_life_style_tail`) | Lifestyle endings suit media and consumer brands. Checked on real names. | 0 to +0.1 | from the name | [S48](#sources) |
| 631 | **Two-word .net with no tech word** (`sell_net_nontech`) | .net still suits networks, hosting and software; other pairs look like the .com was taken. Checked on real names. | -0.25 to 0 | from the name | [S48](#sources) |
| 632 | **Two or more words on a new extension** (`sell_newgtld_multi`) | Anyone who would pay for a two-word name wants the .com. A reasoned guess, kept small. | -0.5 to 0 | from the name | [S48](#sources) |
| 633 | **One real word on a new extension** (`sell_newgtld_single`) | On new extensions nearly all interest goes to single words (art.fun, expansions.agency). Checked on real names. | 0 to +3 | from the name | [S48](#sources) |
| 634 | **Two words that are only nouns** (`sell_noun_noun_exact`) | When neither word can be read as a verb or adjective, there is one clear meaning (cairostorage, hairvan). Checked on real names. | 0 to +1.95 | from the name | [S48](#sources) |
| 635 | **Both words work as noun and verb** (`sell_noun_verb_both`) | Words like trade, share, spark, link can be a thing or an action, so more kinds of company can use them. Checked on real names. | 0 to +0.95 | from the name | [S48](#sources) |
| 636 | **Now, today, daily ending** (`sell_now_today_tail`) | Now, today and daily add urgency and suit services and news. Checked on real names. | 0 to +0.1 | from the name | [S48](#sources) |
| 637 | **Cause or community word on .org** (`sell_org_cause`) | Foundations, health, education and community names fit .org and draw more bids than their scores. Checked on real names. | 0 to +0.5 | from the name | [S48](#sources) |
| 638 | **Ends in a past participle** (`sell_participle_tail`) | A name ending in an -ed form (paintfinished) stops on an action already over, with nothing named. Checked on real names. | -0.45 to 0 | from the name | [S48](#sources) |
| 639 | **Pay, bank, card, cash ending in .com** (`sell_pay_tail_com`) | Money endings in .com suit payment companies; in .xyz they flood the drops. Checked on real names. | 0 to +0.1 | from the name | [S48](#sources) |
| 640 | **Peptide in the name** (`sell_peptide_word`) | 19 of 200 peptide names on the 17 Dec 2026 list drew bids, far above any other word tested; it is a boom, so review it every few months. Checked on real names. | 0 to +1 | from the name | [S48](#sources) |
| 641 | **Photography, studio, art ending** (`sell_photo_art_tail`) | Photographers and artists mostly use their own names, so few buy these. Checked on real names. | -0.65 to 0 | from the name | [S48](#sources) |
| 642 | **Center, spot, room, station ending** (`sell_place_tail`) | A place word makes a topic into somewhere to go (yogacorner, petvillage). Checked on real names. | 0 to +0.55 | from the name | [S48](#sources) |
| 643 | **Singular modifier + plural product** (`sell_plural_tail_after_singular`) | One noun describing many things (carparts, petdoors) is the normal shape of a shop or category name. Checked on real names. | 0 to +2 | from the name | [S48](#sources) |
| 644 | **News, times, daily, weekly ending** (`sell_press_tail`) | A media ending gives any topic or place a clear use. Checked on real names. | 0 to +0.6 | from the name | [S48](#sources) |
| 645 | **Lotto, raffle, sweepstakes, prize** (`sell_prize_draw`) | Prize words drew three times the bids their scores predicted, from a licensed and restricted market. Checked on real names. | 0 to +0.7 | from the name | [S48](#sources) |
| 646 | **Contains realtor** (`sell_realtor_mark`) | Realtor is a live trademark: its owner lets members use it only with their own name and pursues others. A reasoned guess, kept small. | -4 to 0 | from the name | [S48](#sources) |
| 647 | **Bio, eco, cyber, nano in front** (`sell_science_prefix`) | A science prefix plus a real word tells the field in three to five letters. Checked on real names. | 0 to +0.55 | from the name | [S48](#sources) |
| 648 | **Safe, guard, shield, lock ending** (`sell_security_tail`) | Protection endings (toiletsplashguard, beansafe) work for cyber, home and insurance products alike. Checked on real names. | 0 to +0.1 | from the name | [S48](#sources) |
| 649 | **Short commercial pair nobody says** (`sell_short_money_no_phrase`) | Tokenshed, hairvan: short, real, commercial, yet not a phrase. The word checks alone overrate it. Checked on real names. | -0.2 to 0 | from the name | [S48](#sources) |
| 650 | **One real word on .net, .org, .co, .io or .tv** (`sell_single_ext`) | A single dictionary word stays wanted when the .com is gone: it drew far more bids than its score predicts. Checked on real names. | 0 to +4.5 | from the name | [S48](#sources) |
| 651 | **One real word of 9+ letters** (`sell_single_long_any`) | Hourglass, underwater: a long word is still one idea, and draws far more bids than its length score implies. Checked on real names. | 0 to +0.5 | from the name | [S48](#sources) |
| 652 | **Stack, desk, track, sync ending** (`sell_software_tail`) | Workflow endings read as software at once. Checked on real names. | 0 to +0.3 | from the name | [S48](#sources) |
| 653 | **Solutions, systems, consulting ending** (`sell_solutions_tail`) | Solutions, services and similar corporate endings are overused and say nothing. Checked on real names. | -0.45 to 0 | from the name | [S48](#sources) |
| 654 | **Stone, brook, field, bloom ending** (`sell_stone_wood_tail`) | Nature endings give a coined-looking but readable company name (brightbrook, socialhill). Checked on real names. | 0 to +0.25 | from the name | [S48](#sources) |
| 655 | **Third-person verb inside** (`sell_third_person_verb`) | Words like finds, goes, makes or needs turn a name into half a sentence. A reasoned guess, kept small. | -0.25 to 0 | from the name | [S48](#sources) |
| 656 | **Daily, sunday, midnight in front** (`sell_time_lead`) | Day and time words in front suit media, booking and habit products. Checked on real names. | 0 to +0.1 | from the name | [S48](#sources) |
| 657 | **Mr, Dr, Captain, Coach in front** (`sell_title_lead`) | A title makes a character out of a trade (doctorsource, captainroof). Checked on real names. | 0 to +0.2 | from the name | [S48](#sources) |
| 658 | **One good word, one bad word** (`sell_tone_clash`) | Firepeace, injuryideal: averages to neutral but reads as odd. A reasoned guess, kept small. | -0.2 to 0 | from the name | [S48](#sources) |
| 659 | **Buy, sell, rent, find, book in front** (`sell_trade_verb_lead`) | A shopping verb plus a noun (rentboats, bookyoga) says what the site does. A reasoned guess, kept small. | 0 to +0.35 | from the name | [S48](#sources) |
| 660 | **Real words on .tv** (`sell_tv_media`) | Word names on .tv drew ten times the bids their scores predicted, on a small sample. Checked on real names. | 0 to +0.5 | from the name | [S48](#sources) |
| 661 | **Two long real words in .com** (`sell_two_full_words_com`) | Melbourneattorneys, retirementsingapore: two clear words of 7+ letters are worth more than their length score says. Checked on real names. | 0 to +4 | from the name | [S48](#sources) |
| 662 | **House, cafe, bar, kitchen ending** (`sell_venue_tail`) | Venue endings fit thousands of local businesses and drew three times the bids their scores predicted. Checked on real names. | 0 to +2 | from the name | [S48](#sources) |
| 663 | **Verb-only word leading** (`sell_verb_noun_strict`) | A first word that is only ever a verb (navigatecoaching, optlawyer) reads as an instruction, not a name. A reasoned guess, kept small. | -0.1 to 0 | from the name | [S48](#sources) |
| 664 | **Way, path, point, bridge ending** (`sell_way_path_tail`) | Route words are neutral brand endings that fit any industry. Checked on real names. | 0 to +0.2 | from the name | [S48](#sources) |
| 665 | **Half real word, half unknown** (`sell_word_plus_coined`) | Notshfoods, welasolar: a known word tied to an unreadable half is neither a keyword nor a clean brand. A reasoned guess, kept small. | -1 to 0 | from the name | [S48](#sources) |
| 666 | **Multi-word or coined .xyz** (`sell_xyz_multi`) | 206,440 such names in one day's list drew 8 bids where 82 were predicted. Checked on real names. | -2 to 0 | from the name | [S48](#sources) |

## Sources

* **S1**: Dynadot: What makes a domain valuable. <https://www.dynadot.com/hub/domain-investing/what-makes-domain-valuable>
* **S2**: GoDaddy: How the domain value appraisal works; Pearl Street Ventures: GoDaddy appraisal vs EstiBot. <https://www.godaddy.com/resources/news/godaddys-domain-value-appraisal> · <https://pearlstreetventures.com/blog/godaddy-appraisal-vs-estibot-accuracy>
* **S3**: Namefi: short LLLL and numeric domains in the Chinese market; SullysBlog: chip domains; seo.domains: LLL.com premiums. <https://namefi.io/r/en/blog/short-llll-and-numeric-domains-chinese-market> · <https://www.sullysblog.com/domain-name-dictionary/chip-domains> · <https://seo.domains/seo-resources/premium-domains/lllcom-three-letter-premium-domains/>
* **S4**: Domaincracy: Domain evaluation and appraisal. <https://domaincracy.com/blog/domain-evaluation-appraisal>
* **S5**: Pearl Street Ventures: premium domain value factors; seo.domains: premium domain liquidity; NamePros: what the first 500 sales taught me about liquidity. <https://pearlstreetventures.com/blog/premium-domain-pricing-value-factors> · <https://seo.domains/seo-resources/premium-domains/premium-domain-liquidity/> · <https://www.namepros.com/blog/what-the-first-500-sales-taught-me-about-domain-liquidity.1395363/>
* **S6**: DNJournal year-to-date sales charts; Domaindetails: preparing to invest in domain names. <https://www.dnjournal.com/ytd-sales-charts-working.htm> · <https://domaindetails.com/kb/domain-investing/preparing-to-invest-in-domain-names>
* **S7**: seo.domains: LLLL.com four-letter premium domains. <https://seo.domains/seo-resources/premium-domains/llllcom-four-letter-premium-domains/>
* **S8**: Domain Value Estimator: Rate my domain name (radio test, pronounceability); Domaindetails: how to choose a domain name. <https://domainvalueestimator.com/blog/rate-my-domain-name> · <https://domaindetails.com/kb/getting-started/how-to-choose-domain-name>
* **S9**: Domain Name Wire: an expired-domain metric investors use; SullysBlog: registered TLD count as a signal. <https://domainnamewire.com/2019/02/25/expired-domain-metric/> · <https://sullysblog.com/why-investors-look-at-registered-tld-count-as-a-domain-signal>
* **S10**: Brandbulb: How EstiBot values domains; Domaindetails: brandable value, end users vs domainers; NamePros: multi-word names, prefixes and suffixes. <https://brandbulb.com/blog/how-estibot-values-domains/> · <https://domaindetails.com/kb/domain-investing/brandable-domain-names-value> · <https://domaindetails.com/kb/domain-investing/selling-endusers-vs-domainers> · <https://www.namepros.com/threads/beyond-the-single-word-unlocking-profit-in-multi-word-domain-names.1369615/> · <https://www.namepros.com/blog/the-popularity-of-the-prefix-my-and-a-look-at-domain-name-prefixes-and-suffixes-in-general.1313643/>
* **S11**: GoDaddy: domain investing pitfalls; Domaindetails and DN.org: common domain buying mistakes. <https://www.godaddy.com/resources/skills/domain-investing-pitfalls> · <https://domaindetails.com/kb/domain-investing/common-domain-buying-mistakes> · <https://dn.org/literally-everything-you-need-to-know-about-domain-buying-mistakes/>
* **S12**: NamePros: should repeated letters be avoided in two-word names? (no consensus). <https://www.namepros.com/blog/should-repeated-letters-be-avoided-in-two-word-domain-names.1395266/> · <https://www.namepros.com/threads/consecutive-same-letters-question.488733/>
* **S13**: Media Options and Domain Holdings: numeric domain value in Chinese culture. <https://mediaoptions.com/blog/understanding-numeric-domain-value-in-chinese-culture/> · <https://www.domainholdings.com/numeric-domains-chinese-culture-and-how-you-can-profit-with-domains/>
* **S14**: DNJournal 2026 weekly sales reports (trend terms such as AI and agents). <https://www.dnjournal.com/archive/domainsales/2026/0909.htm>
* **S15**: DN.org: geo domains and city + service naming; Media Options: local domain value. <https://dn.org/geo-domains-cityservice-naming-and-local-lead-value> · <https://mediaoptions.com/blog/local-domain-value-what-go-daddys-acquisition-of-locu-tells-us-about-local-domains/>
* **S16**: seo.domains: pre-purchase due diligence and risks of expired domains; Domaindetails: expired domain risks. <https://seo.domains/seo-resources/due-diligence-framework/pre-purchase-due-diligence-checklist/> · <https://seo.domains/seo-resources/expired-domain-fundamentals/risks-buying-expired-domains/> · <https://domaindetails.com/kb/domain-investing/expired-domain-risks>
* **S17**: Wikipedia: domain drop catching and drop lists; 'Game of Registrars' drop-catch study (arXiv 1706.09335). <https://en.wikipedia.org/wiki/Domain_drop_catching> · <https://en.wikipedia.org/wiki/Domain_name_drop_list> · <https://arxiv.org/pdf/1706.09335>
* **S18**: Aggregated retail sales statistics per keyword and per extension (NameBio stats files, December 2026). Used to check the built-in extension table, keyword lists and penalties; the data itself is not shipped. You can import your own copy to score with it. <https://namebio.com/>
* **S19**: GoDaddy Auctions public expired-auction inventory, 17 December 2026 (1,097,969 names): bid rates by name type, length and word count, used to check the short-name, numeric, brandable and word-count points. <https://auctions.godaddy.com/>
* **S20**: Marketplace sold-keyword charts: Afternic monthly top keywords (2025-2026) and Atom's 2025 root-word report. <https://domainnamewire.com/2025/07/08/12-month-analysis-which-keywords-are-most-popular-in-afternic-domain-sales/> · <https://domainnamewire.com/2025/04/07/agent-jumps-into-top-keywords-at-afternic/> · <https://tldinvestors.com/2025/12/atom-releases-data-on-the-root-words-that-drove-the-most-sales-in-2025.html> · <https://www.billhartzer.com/domain-names/the-hidden-pattern-in-afternics-best-selling-domains/>
* **S21**: Lead values by trade and end-user sale reports: what a customer is worth to the business that would buy the name. <https://pipelineon.com/blog/cost-per-lead-by-trade-2026/> · <https://leadsmartinc.com/news/press-pay-per-call-benchmark-august-2026> · <https://webfx.com/blog/home-services/home-services-marketing-benchmarks/> · <https://domainnamewire.com/2026/12/15/twenty-new-end-user-domain-sales-up-to-55000/>
* **S22**: Startup naming studies: word patterns of funded startups and Y Combinator companies, dated suffixes and prefixes. <https://tldinvestors.com/2025/05/forbes-what-5000-startup-domains-reveal-about-naming-in-2025.html> · <https://hackernoon.com/what-2393-y-combinator-startups-reveal-about-the-future-of-ai> · <https://dn.org/the-end-of-the-ly-craze-and-the-next-suffix-wave/> · <https://dn.org/underused-try-get-join-prefixes-in-domain-strategy/> · <https://news.crunchbase.com/venture/startup-names-trends-cool/>
* **S23**: Psychology of names: processing fluency (Alter & Oppenheimer), sound symbolism, concrete language and recall. <https://www.princeton.edu/news/2006/05/29/study-stock-performance-tied-ease-pronouncing-companys-name> · <https://ideas.repec.org/a/oup/jconrs/v34y2007i3p406-414.html> · <https://daily.jstor.org/whats-brand-name-sounds-persuasion> · <https://www.marketingweek.com/strong-memories-concrete-language/> · <https://safe-frankfurt.de/de/publikationen/working-papers/details/publicationname/alphabetic-bias-investor-recognition-and-trading-behavior.html>
* **S24**: Expired-auction behaviour: GoDaddy auction fields, bidding, closeouts and auction timing. <https://www.godaddy.com/resources/news/evaluate-expired-domains-godaddy-auctions-revamped-domain-details-page> · <https://domainnamewire.com/2021/01/15/godaddy-to-change-closeout-auction-pricing/> · <https://www.namepros.com/blog/who-bids-on-high-value-domain-auctions.1220609/> · <https://dn.org/expired-auction-volume-curves-when-competition-is-lowest/> · <https://www.thedomains.com/2018/11/24/you-have-to-pay-attention-to-what-time-you-close-your-auction/>
* **S25**: Expired domains for SEO: Majestic Trust Flow, backlink vetting and Google's 2024 expired-domain abuse policy. <https://de.majestic.com/flow-metric-scores> · <https://www.domavest.com/2026/08/analyzing-backlink-profiles-for-expired.html> · <https://developers.google.com/search/blog/2024/03/core-update-spam-policies> · <https://techcrunch.com/2022/04/23/seo-scammers-buy-expired-domains-vexing-google-trust>
* **S26**: Portfolio economics: sell-through rates, holding costs, break-even pricing, lease-to-own, wholesale vs retail. <https://www.namepros.com/threads/sell-through-rates.1193687/> · <https://dn.org/break-even-sale-price-in-domain-name-investing-renewal-fees-holding-time-and-target-margin/> · <https://dn.org/the-hidden-weight-of-carrying-costs-in-domain-name-investing-roi/> · <https://domainnamewire.com/2026/06/01/lease-to-own-statistics-from-a-large-domain-portfolio/> · <https://domaindetails.com/kb/domain-investing/wholesale-vs-retail-domain-pricing> · <https://dnchase.com/article/high-value-liquid-asset-sales-2-letter-and-3-letter-com-price-floors> · <https://www.afternic.com/legal/agreements/pricing-and-fees>
* **S27**: Market trends: dollar volume over time from NameBio data, extension booms and busts (.ai, .io), market cycles. <https://www.namepros.com/blog/2025-domain-name-market-dollar-volume-trends-based-on-namebio-data.1374269/> · <https://www.escrow.com/news/articles/ai_domains_triple_in_value> · <https://www.namepros.com/threads/from-3-010-in-2016-to-just-331-in-2025-jhn-nets-stunning-89-fall.1364513/> · <https://domainnamewire.com/2026/03/04/escrow-com-released-domain-investment-indexes-for-q3-and-q4/>
* **S28**: Registry lifecycle and drop-catching research: EPP status codes, renewals, re-registration and residual trust. <https://www.icann.org/resources/pages/epp-status-codes-2014-06-16-en> · <https://www.rfc-editor.org/rfc/rfc8056.html> · <https://www.usenix.org/conference/usenixsecurity17/technical-sessions/presentation/lauinger> · <https://www.researchgate.net/publication/324507981_Panning_for_goldcom_Understanding_the_Dynamics_of_Domain_Dropcatching> · <https://seo.domains/seo-resources/domain-lifecycle/why-some-domains-skip-drop/> · <https://welivesecurity.com/2018/09/11/abandoning-domain-name-research-shows>
* **S29**: Abuse and reputation: Spamhaus DBL, abuse.ch, abused expired government domains, domain-reputation studies. <https://check.spamhaus.org/faqs/domain-blocklist/> · <https://threatfox.abuse.ch/faq/> · <https://blog.talosintelligence.com/domain-dumpster-diving/> · <https://www.gamblingnews.com/news/offshore-gambling-sites-nick-expired-gov-domains-to-misdirect-visitors/> · <https://www.securitee.org/files/domainreputation_oakland2022.pdf>
* **S30**: Disputes and policy: WIPO UDRP statistics and overview 3.0, typosquatting research, reverse hijacking. <https://www.wipo.int/en/web/amc/domain-name-disputes/overview/3.0> · <https://domainnamewire.com/2026/01/15/wipo-handles-record-number-of-domain-disputes-in-2025/> · <https://www.ndss-symposium.org/ndss-paper/repairing-trust-in-domain-name-disputes-practices-insights-from-a-quarter-centurys-worth-of-squabbles/> · <https://domainnamewire.com/2026/01/06/2025-in-review-reverse-domain-name-hijacking/>
* **S31**: Registry pricing and extension risk: premium renewals, price rises, the .io / Chagos question. <https://www.networksolutions.com/blog/why-are-new-tlds-expensive/> · <https://thedomains.com/2019/01/11/club-domain-registration-renewal-prices-to-rise-in-2019-2020-and-2021> · <https://www.icann.org/en/blogs/details/the-chagos-archipelago-and-the-io-domain-14-11-2024-en> · <https://www.eurodns.com/blog/end-of-io-domain>
* **S32**: The Chinese market: pinyin names, lucky and unlucky numbers, short-name price floors. <https://mediaoptions.com/blog/understanding-numeric-domain-value-in-chinese-culture/> · <https://tldinvestors.com/2019/09/the-best-pinyin-domains.html> · <https://dn.org/numeric-domains-liquidity-lessons-from-the-chinese-market/> · <https://qz.com/581248/chinas-latest-investment-craze-is-short-domain-names>
* **S33**: End-user demand datasets: USPTO trademark files, SEC company names, European buyers of generic names. <https://www.uspto.gov/trademarks/trademark-updates-and-announcements/trademark-bulk-data-us-patent-and-trademark-office> · <https://www.uspto.gov/ip-policy/economic-research/research-datasets/trademark-case-files-dataset> · <https://www.sec.gov/Archives/edgar/cik-lookup-data.txt> · <https://www.entrepreneur.com/growing-a-business/why-european-companies-are-buying-up-premium-us-domains/500900>
* **S34**: Academic studies of domain prices: hedonic and regression models of what words, length and meaning are worth. <https://www.researchgate.net/publication/236989855_Valuable_Words_The_Price_Dynamics_of_Internet_Domain_Names> · <https://link.springer.com/article/10.1007/s11146-016-9547-2> · <https://arxiv.org/pdf/2212.08879> · <https://www.domavest.com/2026/04/using-regression-analysis-to-study.html> · <https://opensea.io/blog/articles/predicting-ens-domain-value>
* **S35**: Comparable sales: reported-sales archives and how investors use keyword comps. <https://mail.dnjournal.com/archive/domainsales-archive.htm> · <https://www.namepros.com/blog/number-crunching-looking-beyond-reported-domain-name-sales-volumes.1358364/> · <https://namebio.com/>
* **S36**: Drop-catching research: how many deleted names are re-registered, and when. <https://www.usenix.org/conference/usenixsecurity17/technical-sessions/presentation/lauinger> · <https://tobias.lauinger.name/papers/day0-imc2018.pdf> · <https://compas.cs.stonybrook.edu/~mferdman/downloads.php/WWW18_Panning_for_gold.com_Understanding_the_Dynamics_of_Domain_Dropcatching.pdf>
* **S37**: Keyword demand: registration counts, taken extensions, keyword sales trends and comps. <https://namecheap.com/blog/registration-count-evaluating-domain-names> · <https://sullysblog.com/why-investors-look-at-registered-tld-count-as-a-domain-signal> · <https://domainnamewire.com/2025/07/08/12-month-analysis-which-keywords-are-most-popular-in-afternic-domain-sales/> · <https://pouncedomains.com/blog/using-namebio-comps> · <https://dn.org/plural-vs-singular-domains-when-each-wins-in-domain-name-investing/>
* **S38**: Closeouts and expired-name stats: price steps, Dynadot revenue and traffic, link checks. <https://domainnamewire.com/2021/01/15/godaddy-to-change-closeout-auction-pricing/> · <https://www.dynadot.com/help/question/what-is-a-closeout> · <https://www.dynadot.com/help/question/expired-traffic-stats> · <https://www.dynadot.com/blog/how-to-evaluate-an-expired-domain> · <https://www.namepros.com/threads/buying-domain-names-taken-in-multiple-extensions-advantages-value.1292898/>
* **S39**: Disputes, regulation and culture: personal names, gripe sites, restricted words, child safety, translations. <https://www.arnoldporter.com/en/perspectives/publications/2017/05/a-better-udrp-standard-for-personal-names-part-1> · <https://www.arnoldporter.com/en/perspectives/publications/2017/12/does-sucks-really-suck> · <https://www.legislation.gov.uk/uksi/2014/3140/schedule/1/part/1/made?view=plain> · <https://iwf.org.uk/our-services/domain-alerts> · <https://www.hoganlovells.com/-/media/hogan-lovells/pdf/2017-general-pdfs/versaillesfailstorecoverdomainname.pdf> · <https://blog.hubspot.com/marketing/international-brand-names> · <https://cdn.sedo.com/fileadmin/documents/pressdownload/Domain-Market-Study-Q4-2012.pdf>
* **S40**: Investor practice: sell-through, outbound selling, who buys which names. <https://www.namesilo.com/blog/en/domain-name-search/domain-portfolio-sell-through-rate-str-explained> · <https://www.namepros.com/threads/outbound-selling-process-and-pricing-for-business-names.1241135/> · <https://domainsherpa.com/andrew-rosener-mediaoptions-inverview/> · <https://www.namepros.com/threads/how-bulk-dropping-expiring-domains-in-the-same-niches-may-indicate-bad-investments.1353459/> · <https://domaininvesting.com/successful-end-user-sale-from-start-to-finish/>
* **S41**: Brand-name linguistics: inward consonants, phonotactic probability, repetition, reading. <https://frontiersin.org/articles/10.3389/fpsyg.2015.00585/full> · <https://scalda.mijn.bsl.nl/phonotactic-probability-of-brand-names-i-d-buy-that/521664> · <https://link.springer.com/article/10.3758/s13421-013-0368-8> · <https://ideas.repec.org/a/kap/mktlet/v25y2014i1p13-24.html>
* **S42**: Company names compared with ordinary expiring .coms (own test, December 2026): Y Combinator's company list and a 2015 Crunchbase export of funded companies. Used for testing only; neither list is shipped. <https://raw.githubusercontent.com/yc-oss/api/main/companies/all.json> · <https://github.com/notpeter/crunchbase-data>
* **S43**: Names that say something: benefit-suggesting names are remembered (Keller et al. 1998), real words are recalled better than made-up ones (Lerman and Garbarino 2002). <https://www.scinapse.io/papers/2137370768> · <https://www.bohrium.com/paper-details/recall-and-recognition-of-brand-names-a-comparison-of-word-and-nonword-name-types/812456365703299073-7792>
* **S44**: Word ratings: Glasgow Norms, Lancaster Sensorimotor Norms, humor norms (Engelthaler and Hills 2018). <https://doi.org/10.3758/s13428-018-1099-3> · <https://doi.org/10.3758/s13428-019-01316-z> · <https://doi.org/10.3758/s13428-017-0930-6>
* **S45**: Brandable marketplaces and spelling: Atom's acceptance guidelines; respelled brand names are chosen less often (Costello et al. 2023). <https://helpdesk.atom.com/en/articles/4393395-premium-marketplace-acceptance-guidelines> · <https://www.ama.org/2023/04/25/lyft-tumblr-flickr-how-do-consumers-respond-to-unconventionally-spelled-brand-names/>
* **S46**: Sound of brand names: ten sensory-marketing findings repeated (Motoki and Iseki 2022), name gender and brand choice (Pogacar et al. 2021). The effects are small, so the points are too. <https://www.frontiersin.org/articles/10.3389/fcomm.2022.1048896> · <https://journals.sagepub.com/doi/10.1177/0022242921993060>
* **S47**: What a trade pays for a customer and how many small firms it has: LocaliQ search advertising benchmarks; US Census. <https://localiq.com/blog/search-advertising-benchmarks/> · <https://census.gov/library/stories/2025/07/nes-gig-economy.html>
* **S48**: Names with and without bids on the GoDaddy expired-auction lists of 17 and 22 December 2026, compared at equal score without these parameters. <https://auctions.godaddy.com/>
* **S49**: The review of December 2026 (own test, 94,493 names): GoDaddy auctions that closed, deleted names that were caught or not, sales to end users 2012-2026 reported by Domain Name Wire, and company names, each compared with names of the same kind and length that did not. Used for testing only; none of the lists is shipped. <https://domainnamewire.com/category/domain-sales/> · <https://auctions.godaddy.com/>
* **S50**: Words that keep selling (own count, December 2026): the words of 6,940 .com names sold to end users since 2012, as reported by Domain Name Wire, and of 248,501 .com names from the free daily lists of expired and dropped names of WhoisFreaks. Only the counts are shipped, no names. <https://domainnamewire.com/category/domain-sales/> · <https://github.com/WhoisFreaks/daily-expired-and-dropped-domains>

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
