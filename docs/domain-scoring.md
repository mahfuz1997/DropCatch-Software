# Domain scoring: 120 parameters domain investors use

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
| Extension | 27% | .com first, then .ai/.org/.net/.io/.co; liquidity and renewal cost |
| Length & shape | 13% | characters, words, syllables |
| Words & meaning | 47% | real words and phrases, commercial keywords, cities, numeric and short-letter value |
| Brandability | 13% | pronounceability, radio test, rhythm, coined names |
| Market signals | added on top (-10 to +25) | registry age, other extensions taken, backlinks, search volume, keyword and extension sales (only when known) |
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
| backlinks | backlinks, bl, links, external links, majestic bl, total backlinks |
| ref_domains | ref_domains, referring domains, rd, refdomains, ref domains, domain pop, dp |
| search_volume | search_volume, search volume, volume, sv, searches, monthly searches, avg monthly searches |
| cpc | cpc, cost per click, top of page bid (high range), avg cpc |
| archive_year | archive_year, wayback, wb, archive, birth, first seen, aby, archive birth year |
| snapshots | snapshots, wayback snapshots, archive snapshots, acr |
| comps | comps, comparable, comparables, comparable sales, namebio |
| tld_count | tld_count, tld, tlds, tld count, tlds registered, extensions |
| traffic | traffic, visits, type-in, type in traffic, monthly visits |
| appraisal | appraisal, estibot, godaddy appraisal, gdv, value, valuation |
| end_users | end_users, end users, businesses, companies, buyers |
| authority | authority, da, dr, domain authority, domain rating, tf, trust flow, cf |
| last_sale | last_sale, last sale, sale price, sold, previous sale |
| backorders | backorders, backorder, bids, bidders |
| spam_score | spam_score, spam score, spam |
| blacklisted | blacklisted, blacklist, blocklisted, unsafe |
| trademark | trademark, tm, tm conflict |

**Sales statistics** (Domain scoring → *Real sales statistics*, or `dropcatch score --sales file.csv`):
* keyword stats: a `keyword` column with `exact_`, `start_`, `end_` and `middle_` `sale_count` / `price_avg` columns;
* extension stats: an `extension` column with `1y_sale_count`, `1y_price_avg`, `all_retail_price_avg`,
  `all_wholesale_price_avg`.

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
| 8 | **Number of words** (`len_words`) | One or two words is the sweet spot; three needs everything else to be perfect; four or more rarely sells. | +1 to -14 | from the name | [S4](#sources) [S10](#sources) [S19](#sources) |
| 9 | **Syllables** (`len_syllables`) | Fewer syllables are easier to say and remember. | +2 to -2 | from the name | [S8](#sources) |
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
| 26 | **Single dictionary word** (`word_single`) | One real, common word is the classic premium name. | +12 to +18 | from the name | [S1](#sources) [S2](#sources) [S10](#sources) |
| 27 | **Every part is a real word** (`word_all_recognised`) | Two or three real words. Full points when they form a real phrase, fewer when one word at least gives the name a buyer (an industry keyword, a city, a brand prefix/suffix); random pairs like clothswait get almost nothing. | 0 to +8 | from the name | [S10](#sources) |
| 28 | **Real phrase people use** (`word_phrase`) | The words form a phrase people actually search and write (car insurance, coffee shop), measured against counts from a web-scale corpus. Phrases rank as keywords and have obvious buyers. | +2 to +7 | from the name | [S1](#sources) [S10](#sources) |
| 29 | **How common the words are** (`word_commonness`) | Everyday words have more buyers than obscure ones. | +5 to -2 | from the name | [S1](#sources) [S10](#sources) |
| 30 | **Grammar word** (`word_function`) | their, were, quite: frequent words with no subject. Nouns and verbs a business could be named after sell far better. | 0 or -8 | from the name | [S1](#sources) [S10](#sources) |
| 31 | **Inflected word form** (`word_inflected`) | Past tenses (passed, yanked) and adverbs (kindly) make weak names; the base form (pass, kind) sells better. | -3 to -8 | from the name | [S10](#sources) [S11](#sources) |
| 32 | **No obvious buyer** (`word_no_buyer`) | Two or more words with no industry keyword, city or brand convention: who would buy it? (e.g. clothswait, tulipstrip). | 0 or -4 | from the name | [S5](#sources) [S10](#sources) |
| 33 | **Words don't form a phrase** (`word_not_phrase`) | A keyword plus an unrelated word (solarwandering, windcompliant) isn't something anyone searches for. Exempt: city + service, brand prefixes/suffixes (getbloom, bloomhq), two brand words (bluestar), and pairs whose words both sell in those positions (when sales statistics are imported). | 0 or -4 | from the name | [S10](#sources) |
| 34 | **Obscure word** (`word_rarest`) | One rare word drags a combination down. | 0 or -3 | from the name | [S10](#sources) |
| 35 | **Commercial keyword** (`word_commercial`) | Words from industries with strong advertising value (finance, insurance, legal, health, real estate, AI...). | +2 to +6 | from the name | [S1](#sources) [S2](#sources) [S4](#sources) [S10](#sources) |
| 36 | **Two commercial keywords** (`word_two_commercial`) | Keyword + keyword in money industries (e.g. car + insurance). | 0 or +2 | from the name | [S10](#sources) |
| 37 | **Trending term** (`word_trending`) | Terms in rising sectors (AI, agents, robotics, energy, biotech...). | 0 or +3 | from the name | [S6](#sources) [S14](#sources) |
| 38 | **Fading fad** (`word_fading`) | Terms whose moment has passed (NFT, metaverse...). | 0 or -4 | from the name | [S14](#sources) |
| 39 | **City name** (`geo_city`) | A real city: bigger cities have more local businesses to buy the name. | +2 to +4 | from the name | [S15](#sources) |
| 40 | **City + service** (`geo_service`) | City plus a local service (DallasRoofing) converts well for lead generation. | 0 or +5 | from the name | [S15](#sources) |
| 41 | **Country or US state** (`geo_place`) | Country and state names attract tourism, media and government buyers. | 0 or +3 | from the name | [S15](#sources) |
| 42 | **Plural form** (`word_plural`) | The singular usually sells for more than the plural. | 0 or -1 | from the name | [S11](#sources) |
| 43 | **Spanish word** (`word_spanish`) | A common Spanish word reaches a 500-million-speaker market. | 0 or +6 | from the name | [S6](#sources) |
| 44 | **Startup-style prefix** (`prefix_good`) | get-, try-, go-, use-, join-, hey-: accepted brand conventions. | 0 or +1 | from the name | [S10](#sources) |
| 45 | **Weak prefix** (`prefix_weak`) | best-, top-, cheap-, free-, i-, e- read as spammy or dated. | 0 or -2 | from the name | [S11](#sources) |
| 46 | **Startup-style suffix** (`suffix_good`) | -hq, -app, -labs, -hub, -ly, -ify: accepted brand conventions. | 0 or +1 | from the name | [S10](#sources) |
| 47 | **Weak suffix** (`suffix_weak`) | -online, -web, -site, -world, -zone, -usa, -4u: filler that lowers value. | 0 or -3 | from the name | [S11](#sources) |
| 48 | **Year or date** (`word_year`) | A year ties the name to a moment that passes. | 0 or -3 | from the name | [S11](#sources) |
| 49 | **Slang spelling** (`word_slang`) | kwik, xpress, boyz, luv: buyers must remember an odd spelling. | 0 or -4 | from the name | [S8](#sources) [S11](#sources) |
| 50 | **Very long word** (`word_longest`) | A single word of 12+ letters is hard to type correctly. | 0 or -1 | from the name | [S8](#sources) |

### Brandability

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 51 | **Pronounceable** (`brand_pronounce`) | Letter sequences that sound like English say and spell easily. | 0 to +6 | from the name | [S7](#sources) [S8](#sources) |
| 52 | **Radio test** (`brand_radio`) | Hear it once, type it right: no digits, hyphens, odd spellings or doubled letters at a join. | 0 or +4 | from the name | [S8](#sources) |
| 53 | **Pleasant letter rhythm** (`brand_cv`) | Alternating consonants and vowels (CVCV, CVCVC) give invented names a natural flow. | 0 or +3 | from the name | [S8](#sources) |
| 54 | **Hard consonant cluster** (`brand_cluster`) | Four or more consonants in a row are hard to say (e.g. 'strpl'). | 0 or -3 | from the name | [S8](#sources) |
| 55 | **Vowel balance** (`brand_vowel_ratio`) | Too few or too many vowels makes a name awkward. | 0 or -2 | from the name | [S8](#sources) |
| 56 | **Invented but sayable** (`brand_invented`) | A coined word that sounds right (Zillow, Hulu) is a brandable: start-ups buy these. | 0 or +4 | from the name | [S7](#sources) [S8](#sources) [S10](#sources) |
| 57 | **Brandable ending** (`brand_ending`) | Invented names ending in -ly, -ify, -io, -oo, -a, -o, -ix, -ex follow familiar brand patterns. | 0 or +1 | from the name | [S10](#sources) |
| 58 | **Doubled letter at a join** (`brand_junction`) | visittexas: the shared letter at the join invites typos. | 0 or -1 | from the name | [S12](#sources) |
| 59 | **Alliteration** (`brand_alliteration`) | Words that start with the same sound (PayPal, Coca-Cola) stick in memory. | 0 or +2 | from the name | [S8](#sources) |
| 60 | **Rhyme** (`brand_rhyme`) | Words that rhyme (FitBit, HotShot) are memorable. | 0 or +2 | from the name | [S8](#sources) |
| 61 | **Look-alike characters** (`brand_lookalike`) | l/1, o/0 and 'rn'/'m' get misread. | 0 or -1 | from the name | [S8](#sources) |
| 62 | **Hard-to-spell letters in a coined name** (`brand_hard_letters`) | Q, X, Z and J in invented names add spelling doubt. | -1 each, down to -3 | from the name | [S8](#sources) |

### Risks

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 63 | **Contains a famous brand** (`risk_trademark`) | A distinctive trademark in the name invites a UDRP complaint and loss of the domain. | -40 and the score is capped at 10 | from the name | [S16](#sources) [S11](#sources) |
| 64 | **Misspelling of a famous brand** (`risk_trademark_typo`) | Typosquatting a brand (gooogle, amazom) is the clearest UDRP loss. | -40 and the score is capped at 10 | from the name | [S16](#sources) |
| 65 | **Misspelling of a common word** (`risk_typo`) | Typo names have little end-user value. Short coined brands one letter from a word lose less. | 0, -8 (coined, 6 letters or fewer) or -25 | from the name | [S11](#sources) [S19](#sources) |
| 66 | **Hyphens** (`risk_hyphen`) | A hyphenated name is worth a fraction of the unhyphenated one. | -8 (one) or -15 (two or more); -25 if it splits one word | from the name | [S11](#sources) [S8](#sources) |
| 67 | **Digits mixed with letters** (`risk_mixed_digits`) | Letters plus numbers fail the radio test (except well-known forms like 247 or 360). | 0 or -6 | from the name | [S11](#sources) [S8](#sources) |
| 68 | **Digits standing in for words** (`risk_digit_words`) | 4u, 2day, b4: the listener can't tell how to spell it. | 0 or -5 | from the name | [S11](#sources) [S8](#sources) |
| 69 | **Adult term** (`risk_adult`) | Adult keywords sell for high prices, but many marketplaces, ad networks and payment processors refuse them, so fewer buyers can act. Set the weight to 0 if adult names are your niche. | 0 or -3 | from the name | [S11](#sources) [S18](#sources) |
| 70 | **Negative meaning** (`risk_negative`) | Words like death, scam, hate, fail put buyers off. | 0 or -8 | from the name | [S11](#sources) |
| 71 | **Regulated industry** (`risk_regulated`) | Gambling, cannabis and pharmacy buyers need licences and face ad bans. Retail prices are strong (casino, poker), so this is a small deduction for the narrower buyer pool. | 0 or -1 | from the name | [S11](#sources) [S18](#sources) |
| 72 | **Unintended reading** (`risk_hidden_word`) | Words can run together into something else (penisland, expertsexchange). | 0 or -8 | from the name | [S12](#sources) |
| 73 | **Unpronounceable random letters** (`risk_gibberish`) | Five or more letters that don't say like a word (fjkqwz): no end user wants them. | 0 or -15 | from the name | [S8](#sources) [S11](#sources) |
| 74 | **Too long to be practical** (`risk_too_long`) | Over 20 characters: almost no buyers. | 0 or -8 | from the name | [S4](#sources) |
| 75 | **Internationalised (non-Latin) name** (`risk_idn`) | IDNs are a separate, thinner market. | 0 or -10 | from the name | [S6](#sources) |
| 76 | **Junk pattern** (`risk_junk`) | www, http, or an extension inside the name (mysitecom). | 0 or -10 | from the name | [S11](#sources) |
| 77 | **Brand that is also a word** (`risk_brand_word`) | Words like amazon, apple or zoom are fine on their own but risky beside the brand's own trade. | 0 or -28 | from the name | [S16](#sources) |

### Short letter names

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 78 | **Known acronym** (`short_acronym`) | Letters that already mean something (CRM, SEO, HVAC) have obvious end buyers. | 0 or +5 | from the name | [S3](#sources) [S7](#sources) |

### Numeric names

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 79 | **Lucky 6s and 9s** (`num_lucky_six_nine`) | 6 ('smooth') and 9 ('long-lasting') are also favoured by Chinese buyers. | +1 each, up to +3 | from the name | [S13](#sources) |
| 80 | **Numeric year** (`num_year`) | A four-digit year (1999.com) has event and nostalgia buyers. | 0 or +2 | from the name | [S13](#sources) |

### Brandability

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 81 | **Short coined name** (`brand_short_coined`) | Invented names of six letters or fewer are the most sought-after brandables. | +6 (5 letters or fewer) or +3 (6 letters) | from the name | [S7](#sources) [S10](#sources) [S19](#sources) |

### Extension

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 82 | **Local extension matches the city** (`ext_cctld_geo`) | A city name in its own country's extension (london.uk, toronto.ca) suits local businesses. | 0 or +2 | from the name | [S15](#sources) |

### Words & meaning

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 83 | **Action word** (`word_verb_action`) | Short verbs (book, ship, hire, learn) make natural calls to action for brands. | 0 or +1 | from the name | [S8](#sources) |

### Market signals

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 84 | **Registered for years** (`mkt_age`) | Someone renewed it for a long time: it had value to them. Older names also tend to carry type-in traffic. | -2 to +6 | free registry lookup | [S4](#sources) [S9](#sources) |
| 85 | **Taken in other extensions** (`mkt_taken_tlds`) | How many of .com/.net/.org/.io/.ai/.co/... are registered for the same name: a demand signal investors watch. | +1.5 each, up to +9 | free registry lookup | [S5](#sources) [S9](#sources) |
| 86 | **.com of the same name is registered** (`mkt_com_taken`) | For a non-.com name, a registered .com shows the term has buyers. | 0 or +3 | free registry lookup | [S5](#sources) |
| 87 | **Was held by an investor** (`mkt_parked`) | Nameservers at a parking or for-sale service: another investor saw value. | 0 or +2 | free registry lookup | [S9](#sources) |
| 88 | **Was actively managed (DNSSEC)** (`mkt_dnssec`) | DNSSEC signing suggests a real, maintained site. | 0 or +1 | free registry lookup | [S9](#sources) |

### Catchability

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 89 | **Will it actually drop?** (`info_drop_status`) | Only names in pending delete are certain to drop; in grace or redemption the owner can still renew. | not scored | free registry lookup | [S17](#sources) |
| 90 | **Registrar auctions expired names** (`info_auction_registrar`) | Some registrars (GoDaddy) auction expiring names before they delete, so good ones rarely drop. | not scored | free registry lookup | [S17](#sources) |

### Market signals

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 91 | **Backlinks** (`imp_backlinks`) | Links from other sites carry traffic and SEO value (check they aren't spam). | 0 to +5 | imported data | [S4](#sources) [S9](#sources) |
| 92 | **Referring domains** (`imp_ref_domains`) | Distinct sites linking in: a stronger signal than raw backlinks. | 0 to +6 | imported data | [S4](#sources) [S9](#sources) |
| 93 | **Search volume** (`imp_search_volume`) | Monthly searches for the exact keyword: demand from people and advertisers. | 0 to +6 | imported data | [S1](#sources) [S2](#sources) [S4](#sources) |
| 94 | **Cost per click** (`imp_cpc`) | What advertisers pay per click on the keyword; $5+ signals commercial value. | 0 to +6 | imported data | [S1](#sources) [S4](#sources) |
| 95 | **First seen in the Web Archive** (`imp_archive_age`) | Years since the first archived snapshot: a history of real use. | 0 to +3 | imported data | [S9](#sources) |
| 96 | **Comparable sales** (`imp_comps`) | Reported sales of similar names (same extension, length, keyword). The most objective check. | 0 to +7 | imported data | [S1](#sources) [S2](#sources) [S4](#sources) |
| 97 | **Type-in traffic** (`imp_traffic`) | Visitors who type the name in directly: income while you hold it. | 0 to +3 | imported data | [S4](#sources) |
| 98 | **Third-party appraisal** (`imp_appraisal`) | An automated appraisal (EstiBot, GoDaddy). Useful for ranking, unreliable as a price. | 0 to +4 | imported data | [S2](#sources) [S3](#sources) |
| 99 | **Businesses using the term** (`imp_end_users`) | How many companies use this name or keyword: your list of potential buyers. | 0 to +4 | imported data | [S5](#sources) [S10](#sources) |
| 100 | **Domain authority / rating** (`imp_authority`) | An SEO tool's authority score for the old site. | 0 to +4 | imported data | [S4](#sources) |
| 101 | **Web Archive snapshots** (`imp_snapshots`) | Many snapshots over the years mean the site was real and visited. | 0 to +2 | imported data | [S9](#sources) |
| 102 | **Sold before** (`imp_past_sale`) | A reported past sale of this exact name sets a floor for its price. | 0 to +6 | imported data | [S1](#sources) [S4](#sources) |
| 103 | **Backorders elsewhere** (`imp_backorders`) | Other investors have backordered it: proof of demand, but also of competition for the catch. | 0 to +3 | imported data | [S17](#sources) |

### Risks

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 104 | **Spam score** (`imp_spam_score`) | A high spam score from an SEO tool means the old site did something shady. | 0 to -8 | imported data | [S16](#sources) |
| 105 | **On a blacklist** (`imp_blacklisted`) | Listed by Safe Browsing or a spam blocklist: email and ads won't work until it's cleared. | 0 or -15 | imported data | [S16](#sources) |
| 106 | **Trademark conflict found** (`imp_trademark`) | You (or a tool) found a live trademark for this name in its market. | -40 and the score is capped at 10 | imported data | [S16](#sources) |

### Market signals

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 107 | **Keyword sales history** (`imp_keyword_sales`) | How often names with these words, in this position (start, end, or the whole name), have sold at retail, and for how much. Needs keyword sales statistics imported on the Domain scoring screen (e.g. NameBio's). | -6 to +9 | imported data | [S18](#sources) |
| 108 | **Extension sales volume** (`imp_extension_sales`) | Reported sales in this extension over the last year: how liquid it really is. Adjusts the built-in extension estimate. Needs extension statistics imported on the Domain scoring screen. | -3 to +1 | imported data | [S18](#sources) |

### Due diligence

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 109 | **Trademark search** (`chk_trademark_search`) | Search USPTO, EUIPO and WIPO for the name in your target market before buying. | not scored: check it yourself | your own check | [S16](#sources) |
| 110 | **UDRP history** (`chk_udrp_history`) | Search WIPO's UDRP case database for past disputes over the name. | not scored: check it yourself | your own check | [S16](#sources) |
| 111 | **Past content (Wayback Machine)** (`chk_wayback`) | Look through archived snapshots for spam, pharma, adult or hacked content. | not scored: check it yourself | your own check | [S16](#sources) |
| 112 | **Blacklists and Safe Browsing** (`chk_blacklists`) | Check Google Safe Browsing and spam blocklists such as Spamhaus. | not scored: check it yourself | your own check | [S16](#sources) |
| 113 | **Google index** (`chk_google_index`) | A site:name search returning nothing despite many backlinks can mean a penalty. | not scored: check it yourself | your own check | [S16](#sources) |
| 114 | **Backlink quality** (`chk_backlink_quality`) | A high share of toxic or spam backlinks is a walk-away sign. | not scored: check it yourself | your own check | [S16](#sources) |
| 115 | **Comparable sales on NameBio** (`chk_comps_namebio`) | Look up sold names with the same extension, length and keywords. | not scored: check it yourself | your own check | [S1](#sources) [S5](#sources) |
| 116 | **Meaning in other languages** (`chk_other_languages`) | Make sure the name isn't rude or unlucky in a big market language. | not scored: check it yourself | your own check | [S8](#sources) |
| 117 | **Who would buy it?** (`chk_buyers`) | List five businesses that would plausibly pay for it. No list, no buy. | not scored: check it yourself | your own check | [S5](#sources) [S10](#sources) |
| 118 | **Social handles** (`chk_social_handles`) | Matching handles on the big social networks make the name more attractive to a start-up. | not scored: check it yourself | your own check | [S10](#sources) |
| 119 | **Your maximum price** (`chk_max_bid`) | Decide the most you'll pay: wholesale resale is often 40-60% of retail, and most names take years to sell. | not scored: check it yourself | your own check | [S5](#sources) [S11](#sources) |
| 120 | **Competition for the drop** (`chk_drop_competition`) | Backorders at big drop-catch services mean you'll likely be outbid; catch the names they skip. | not scored: check it yourself | your own check | [S17](#sources) |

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

## Bundled data

* English and Spanish word frequencies: [wordfreq](https://github.com/rspeer/wordfreq) 3.1.1 by Robyn Speer, CC BY-SA 4.0.
* Two-word phrase counts: [wordsegment](https://github.com/grantjenks/python-wordsegment) 1.3.1 by Grant Jenks,
  Apache 2.0, derived from Peter Norvig's counts of the Google Web Trillion Word Corpus.
* Cities of 100,000+ people: [GeoNames](https://www.geonames.org/) via geonamescache, CC BY 4.0.
* The word lists in `dropcatch/scoring/lexicon.py` are hand-made judgement calls based on the sources above. Renewal
  prices there are approximate.

See `dropcatch/scoring/data/NOTICE.md` for the licence terms.
