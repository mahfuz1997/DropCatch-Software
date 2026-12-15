# Domain scoring: 111 parameters domain investors use

DropCatch scores every name from 0 to 100 the way a domain investor would judge it, so you only catch
names you can resell. Scoring runs **offline**: no AI, no paid service, no account needed. It uses the name
itself, word data bundled with the app, and optional free registry (RDAP) lookups. Numbers you get from other
tools (backlinks, search volume, CPC, past sales) can be imported as a CSV and are used too.

This is a ranking tool, not a price. Investors agree an automated score can't replace comparable sales and your own
judgement, so the manual checklist at the end is part of the catalogue.

## How the score is built

| Pillar | Points | What it covers |
|---|---|---|
| Extension | 0 to 20 | .com first, then .ai/.io/.net/.org/.co; liquidity and renewal cost |
| Length & shape | 0 to 15 | characters, words, syllables |
| Words & meaning | 0 to 25 | real words, how common they are, commercial keywords, cities, numeric and short-letter value |
| Brandability | 0 to 15 | pronounceability, radio test, rhythm, coined names |
| Market signals | 0 to 25 (bonus; -10 for bad data) | registry age, other extensions taken, backlinks, search volume, CPC, sales (only when known) |
| Risks | penalties | trademarks, typos, hyphens, digits, adult/negative words, spam history |

```
score = (extension + length + words + brand) / 75 x 100     from the name alone
      + market signals                                    only when a lookup or imported data exists
      + risks (negative)
clamped to 0-100; a famous trademark or one-letter misspelling of one caps the score at 10.
```

Missing market data never lowers a score. Grades: **A+** 85+, **A** 75+, **B** 62+, **C** 50+, **D** 35+, **F** below.

Every parameter has a **weight** (default 1). In the app, under *Scoring rules*, you can set it from 0 (off) to 5 or untick it.
Weights are stored in your own database (`score_factors` table) and apply everywhere.

### Use it to catch only good names

* *Domain scoring* screen: paste a drop list or open a `.txt`, `.csv` or `.zip` (e.g. a daily deleting-domains list),
  filter by minimum score, type and extension, open any score to see why, then send the names you want to
  *Auto-register* or a race.
* *Only auto-register good names* (same screen) makes every auto-register watch skip names below your minimum.
  A watch can also have its own minimum. A skipped name is still watched and you are still notified.
* Command line: `dropcatch score -f drops.zip --min 62 --top 200 > shortlist.csv`, and
  `dropcatch score --explain example.com` for the full breakdown.

### Importing numbers from other tools

A CSV with a `domain` column and any of these headers (case-insensitive) is understood:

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
| 8 | **Number of words** (`len_words`) | One or two words is the sweet spot; three needs everything else to be perfect; four or more rarely sells. | +1 to -5 | from the name | [S4](#sources) [S10](#sources) |
| 9 | **Syllables** (`len_syllables`) | Fewer syllables are easier to say and remember. | +2 to -2 | from the name | [S8](#sources) |
| 10 | **Total typed length** (`len_total`) | Name plus extension; very long addresses are rarely typed. | 0 or -2 | from the name | [S8](#sources) |
| 11 | **Three or more identical characters in a row** (`len_repeats`) | Hard to read in word names (e.g. 'baaad'); fine in numeric and letter patterns. | 0 or -2 | from the name | [S12](#sources) |

### Numeric names

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 12 | **Digits in a numeric name** (`num_length`) | NN and NNN .coms are scarce and liquid; value falls quickly after four digits. | 25 (1-2 digits) down to 1 (7+) | from the name | [S3](#sources) [S13](#sources) |
| 13 | **Lucky 8s** (`num_eights`) | 8 sounds like 'prosper' in Chinese; more 8s, higher value with Chinese buyers. | +2 per 8, up to +6 | from the name | [S13](#sources) |
| 14 | **Unlucky 4s** (`num_fours`) | 4 sounds like 'death' in Chinese; buyers avoid it. | -3 per 4, down to -9 | from the name | [S13](#sources) |
| 15 | **Leading zero** (`num_leading_zero`) | Numbers that start with 0 are usually worth less. | 0 or -4 | from the name | [S13](#sources) |
| 16 | **Repeating digit pattern** (`num_pattern`) | All-same (8888), pairs (1188) and alternating (1212) digits are prized. | +3 to +5 | from the name | [S13](#sources) |
| 17 | **Sequential digits** (`num_sequence`) | Runs like 123 or 9876 are memorable. | 0 or +3 | from the name | [S13](#sources) |
| 18 | **Palindrome** (`palindrome`) | Reads the same both ways (1221, abba): a small memorability boost. | 0 or +1 | from the name | [S12](#sources) |

### Short letter names

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 19 | **Short letter name (LL / LLL / LLLL)** (`short_length`) | Two- and three-letter names are finite and always in demand; four-letter names are plentiful. | 25 / 22 / 6 | from the name | [S3](#sources) [S7](#sources) |
| 20 | **Premium letters (Western buyers)** (`short_premium_letters`) | Letters common in acronyms and brands (A-I, L-P, R-T) are worth more. | 0 to +4 | from the name | [S3](#sources) [S7](#sources) |
| 21 | **Weak letters** (`short_weak_letters`) | J, K, Q, V, W, X, Y and Z lower demand among Western buyers. | -1 each, down to -4 | from the name | [S3](#sources) [S7](#sources) |
| 22 | **Chinese premium ('chips')** (`short_chips`) | Four-letter names with no vowels and no V suit Chinese pinyin initials, a deep wholesale market. | 0 or +4 | from the name | [S3](#sources) |
| 23 | **Pronounceable four letters (CVCV)** (`short_cvcv`) | Four letters that say like a word (e.g. 'kivo') double as brandables. | 0 or +3 | from the name | [S7](#sources) [S8](#sources) |
| 24 | **Repeating letter pattern** (`short_pattern`) | AAAA, ABAB and AABB letter patterns have collector appeal. | 0 or +2 | from the name | [S3](#sources) |

### Words & meaning

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 25 | **Single dictionary word** (`word_single`) | One real, common word is the classic premium name. | +14 to +20 | from the name | [S1](#sources) [S2](#sources) [S10](#sources) |
| 26 | **Every part is a real word** (`word_all_recognised`) | Two or three real words that read naturally (keyword + keyword). | +5 to +8 | from the name | [S10](#sources) |
| 27 | **How common the words are** (`word_commonness`) | Everyday words have more buyers than obscure ones. | +5 to -2 | from the name | [S1](#sources) [S10](#sources) |
| 28 | **Obscure word** (`word_rarest`) | One rare word drags a combination down. | 0 or -3 | from the name | [S10](#sources) |
| 29 | **Commercial keyword** (`word_commercial`) | Words from industries with strong advertising value (finance, insurance, legal, health, real estate, AI...). | +2 to +6 | from the name | [S1](#sources) [S2](#sources) [S4](#sources) [S10](#sources) |
| 30 | **Two commercial keywords** (`word_two_commercial`) | Keyword + keyword in money industries (e.g. car + insurance). | 0 or +2 | from the name | [S10](#sources) |
| 31 | **Trending term** (`word_trending`) | Terms in rising sectors (AI, agents, robotics, energy, biotech...). | 0 or +3 | from the name | [S6](#sources) [S14](#sources) |
| 32 | **Fading fad** (`word_fading`) | Terms whose moment has passed (NFT, metaverse...). | 0 or -4 | from the name | [S14](#sources) |
| 33 | **City name** (`geo_city`) | A real city: bigger cities have more local businesses to buy the name. | +2 to +4 | from the name | [S15](#sources) |
| 34 | **City + service** (`geo_service`) | City plus a local service (DallasRoofing) converts well for lead generation. | 0 or +5 | from the name | [S15](#sources) |
| 35 | **Country or US state** (`geo_place`) | Country and state names attract tourism, media and government buyers. | 0 or +3 | from the name | [S15](#sources) |
| 36 | **Plural form** (`word_plural`) | The singular usually sells for more than the plural. | 0 or -1 | from the name | [S11](#sources) |
| 37 | **Spanish word** (`word_spanish`) | A common Spanish word reaches a 500-million-speaker market. | 0 or +6 | from the name | [S6](#sources) |
| 38 | **Startup-style prefix** (`prefix_good`) | get-, try-, go-, use-, join-, hey-: accepted brand conventions. | 0 or +1 | from the name | [S10](#sources) |
| 39 | **Weak prefix** (`prefix_weak`) | best-, top-, cheap-, free-, i-, e- read as spammy or dated. | 0 or -2 | from the name | [S11](#sources) |
| 40 | **Startup-style suffix** (`suffix_good`) | -hq, -app, -labs, -hub, -ly, -ify: accepted brand conventions. | 0 or +1 | from the name | [S10](#sources) |
| 41 | **Weak suffix** (`suffix_weak`) | -online, -web, -site, -world, -zone, -usa, -4u: filler that lowers value. | 0 or -3 | from the name | [S11](#sources) |
| 42 | **Year or date** (`word_year`) | A year ties the name to a moment that passes. | 0 or -3 | from the name | [S11](#sources) |
| 43 | **Slang spelling** (`word_slang`) | kwik, xpress, boyz, luv: buyers must remember an odd spelling. | 0 or -4 | from the name | [S8](#sources) [S11](#sources) |
| 44 | **Very long word** (`word_longest`) | A single word of 12+ letters is hard to type correctly. | 0 or -1 | from the name | [S8](#sources) |

### Brandability

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 45 | **Pronounceable** (`brand_pronounce`) | Letter sequences that sound like English say and spell easily. | 0 to +6 | from the name | [S7](#sources) [S8](#sources) |
| 46 | **Radio test** (`brand_radio`) | Hear it once, type it right: no digits, hyphens, odd spellings or doubled letters at a join. | 0 or +4 | from the name | [S8](#sources) |
| 47 | **Pleasant letter rhythm** (`brand_cv`) | Alternating consonants and vowels (CVCV, CVCVC) give invented names a natural flow. | 0 or +3 | from the name | [S8](#sources) |
| 48 | **Hard consonant cluster** (`brand_cluster`) | Four or more consonants in a row are hard to say (e.g. 'strpl'). | 0 or -3 | from the name | [S8](#sources) |
| 49 | **Vowel balance** (`brand_vowel_ratio`) | Too few or too many vowels makes a name awkward. | 0 or -2 | from the name | [S8](#sources) |
| 50 | **Invented but sayable** (`brand_invented`) | A coined word that sounds right (Zillow, Hulu) is a brandable: start-ups buy these. | 0 or +4 | from the name | [S7](#sources) [S8](#sources) [S10](#sources) |
| 51 | **Brandable ending** (`brand_ending`) | Invented names ending in -ly, -ify, -io, -oo, -a, -o, -ix, -ex follow familiar brand patterns. | 0 or +1 | from the name | [S10](#sources) |
| 52 | **Doubled letter at a join** (`brand_junction`) | visittexas: the shared letter at the join invites typos. | 0 or -1 | from the name | [S12](#sources) |
| 53 | **Alliteration** (`brand_alliteration`) | Words that start with the same sound (PayPal, Coca-Cola) stick in memory. | 0 or +2 | from the name | [S8](#sources) |
| 54 | **Rhyme** (`brand_rhyme`) | Words that rhyme (FitBit, HotShot) are memorable. | 0 or +2 | from the name | [S8](#sources) |
| 55 | **Look-alike characters** (`brand_lookalike`) | l/1, o/0 and 'rn'/'m' get misread. | 0 or -1 | from the name | [S8](#sources) |
| 56 | **Hard-to-spell letters in a coined name** (`brand_hard_letters`) | Q, X, Z and J in invented names add spelling doubt. | -1 each, down to -3 | from the name | [S8](#sources) |

### Risks

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 57 | **Contains a famous brand** (`risk_trademark`) | A distinctive trademark in the name invites a UDRP complaint and loss of the domain. | -40 and the score is capped at 10 | from the name | [S16](#sources) [S11](#sources) |
| 58 | **Misspelling of a famous brand** (`risk_trademark_typo`) | Typosquatting a brand (gooogle, amazom) is the clearest UDRP loss. | -40 and the score is capped at 10 | from the name | [S16](#sources) |
| 59 | **Misspelling of a common word** (`risk_typo`) | Typo names have little end-user value. | 0 or -25 | from the name | [S11](#sources) |
| 60 | **Hyphens** (`risk_hyphen`) | A hyphenated name is worth a fraction of the unhyphenated one. | -8 (one) or -15 (two or more) | from the name | [S11](#sources) [S8](#sources) |
| 61 | **Digits mixed with letters** (`risk_mixed_digits`) | Letters plus numbers fail the radio test (except well-known forms like 247 or 360). | 0 or -6 | from the name | [S11](#sources) [S8](#sources) |
| 62 | **Digits standing in for words** (`risk_digit_words`) | 4u, 2day, b4: the listener can't tell how to spell it. | 0 or -5 | from the name | [S11](#sources) [S8](#sources) |
| 63 | **Adult term** (`risk_adult`) | Adult names sell, but to a small, separate market with ad and payment restrictions. | 0 or -10 | from the name | [S11](#sources) |
| 64 | **Negative meaning** (`risk_negative`) | Words like death, scam, hate, fail put buyers off. | 0 or -8 | from the name | [S11](#sources) |
| 65 | **Regulated industry** (`risk_regulated`) | Gambling, cannabis and pharmacy names face ad bans and licensing, shrinking the buyer pool. | 0 or -3 | from the name | [S11](#sources) |
| 66 | **Unintended reading** (`risk_hidden_word`) | Words can run together into something else (penisland, expertsexchange). | 0 or -8 | from the name | [S12](#sources) |
| 67 | **Too long to be practical** (`risk_too_long`) | Over 20 characters: almost no buyers. | 0 or -5 | from the name | [S4](#sources) |
| 68 | **Internationalised (non-Latin) name** (`risk_idn`) | IDNs are a separate, thinner market. | 0 or -10 | from the name | [S6](#sources) |
| 69 | **Junk pattern** (`risk_junk`) | www, http, or an extension inside the name (mysitecom). | 0 or -10 | from the name | [S11](#sources) |
| 70 | **Brand that is also a word** (`risk_brand_word`) | Words like amazon, apple or zoom are fine on their own but risky beside the brand's own trade. | 0 or -12 | from the name | [S16](#sources) |

### Short letter names

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 71 | **Known acronym** (`short_acronym`) | Letters that already mean something (CRM, SEO, HVAC) have obvious end buyers. | 0 or +5 | from the name | [S3](#sources) [S7](#sources) |

### Numeric names

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 72 | **Lucky 6s and 9s** (`num_lucky_six_nine`) | 6 ('smooth') and 9 ('long-lasting') are also favoured by Chinese buyers. | +1 each, up to +3 | from the name | [S13](#sources) |
| 73 | **Numeric year** (`num_year`) | A four-digit year (1999.com) has event and nostalgia buyers. | 0 or +2 | from the name | [S13](#sources) |

### Brandability

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 74 | **Short coined name** (`brand_short_coined`) | Invented names of six letters or fewer are the most sought-after brandables. | 0 or +2 | from the name | [S7](#sources) [S10](#sources) |

### Extension

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 75 | **Local extension matches the city** (`ext_cctld_geo`) | A city name in its own country's extension (london.uk, toronto.ca) suits local businesses. | 0 or +2 | from the name | [S15](#sources) |

### Words & meaning

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 76 | **Action word** (`word_verb_action`) | Short verbs (book, ship, hire, learn) make natural calls to action for brands. | 0 or +1 | from the name | [S8](#sources) |

### Market signals

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 77 | **Registered for years** (`mkt_age`) | Someone renewed it for a long time: it had value to them. Older names also tend to carry type-in traffic. | -2 to +6 | free registry lookup | [S4](#sources) [S9](#sources) |
| 78 | **Taken in other extensions** (`mkt_taken_tlds`) | How many of .com/.net/.org/.io/.ai/.co/... are registered for the same name: a demand signal investors watch. | +1.5 each, up to +9 | free registry lookup | [S5](#sources) [S9](#sources) |
| 79 | **.com of the same name is registered** (`mkt_com_taken`) | For a non-.com name, a registered .com shows the term has buyers. | 0 or +3 | free registry lookup | [S5](#sources) |
| 80 | **Was held by an investor** (`mkt_parked`) | Nameservers at a parking or for-sale service: another investor saw value. | 0 or +2 | free registry lookup | [S9](#sources) |
| 81 | **Was actively managed (DNSSEC)** (`mkt_dnssec`) | DNSSEC signing suggests a real, maintained site. | 0 or +1 | free registry lookup | [S9](#sources) |

### Catchability

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 82 | **Will it actually drop?** (`info_drop_status`) | Only names in pending delete are certain to drop; in grace or redemption the owner can still renew. | not scored | free registry lookup | [S17](#sources) |
| 83 | **Registrar auctions expired names** (`info_auction_registrar`) | Some registrars (GoDaddy) auction expiring names before they delete, so good ones rarely drop. | not scored | free registry lookup | [S17](#sources) |

### Market signals

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 84 | **Backlinks** (`imp_backlinks`) | Links from other sites carry traffic and SEO value (check they aren't spam). | 0 to +5 | imported number | [S4](#sources) [S9](#sources) |
| 85 | **Referring domains** (`imp_ref_domains`) | Distinct sites linking in: a stronger signal than raw backlinks. | 0 to +6 | imported number | [S4](#sources) [S9](#sources) |
| 86 | **Search volume** (`imp_search_volume`) | Monthly searches for the exact keyword: demand from people and advertisers. | 0 to +6 | imported number | [S1](#sources) [S2](#sources) [S4](#sources) |
| 87 | **Cost per click** (`imp_cpc`) | What advertisers pay per click on the keyword; $5+ signals commercial value. | 0 to +6 | imported number | [S1](#sources) [S4](#sources) |
| 88 | **First seen in the Web Archive** (`imp_archive_age`) | Years since the first archived snapshot: a history of real use. | 0 to +3 | imported number | [S9](#sources) |
| 89 | **Comparable sales** (`imp_comps`) | Reported sales of similar names (same extension, length, keyword). The most objective check. | 0 to +7 | imported number | [S1](#sources) [S2](#sources) [S4](#sources) |
| 90 | **Type-in traffic** (`imp_traffic`) | Visitors who type the name in directly: income while you hold it. | 0 to +3 | imported number | [S4](#sources) |
| 91 | **Third-party appraisal** (`imp_appraisal`) | An automated appraisal (EstiBot, GoDaddy). Useful for ranking, unreliable as a price. | 0 to +4 | imported number | [S2](#sources) [S3](#sources) |
| 92 | **Businesses using the term** (`imp_end_users`) | How many companies use this name or keyword: your list of potential buyers. | 0 to +4 | imported number | [S5](#sources) [S10](#sources) |
| 93 | **Domain authority / rating** (`imp_authority`) | An SEO tool's authority score for the old site. | 0 to +4 | imported number | [S4](#sources) |
| 94 | **Web Archive snapshots** (`imp_snapshots`) | Many snapshots over the years mean the site was real and visited. | 0 to +2 | imported number | [S9](#sources) |
| 95 | **Sold before** (`imp_past_sale`) | A reported past sale of this exact name sets a floor for its price. | 0 to +6 | imported number | [S1](#sources) [S4](#sources) |
| 96 | **Backorders elsewhere** (`imp_backorders`) | Other investors have backordered it: proof of demand, but also of competition for the catch. | 0 to +3 | imported number | [S17](#sources) |

### Risks

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 97 | **Spam score** (`imp_spam_score`) | A high spam score from an SEO tool means the old site did something shady. | 0 to -8 | imported number | [S16](#sources) |
| 98 | **On a blacklist** (`imp_blacklisted`) | Listed by Safe Browsing or a spam blocklist: email and ads won't work until it's cleared. | 0 or -15 | imported number | [S16](#sources) |
| 99 | **Trademark conflict found** (`imp_trademark`) | You (or a tool) found a live trademark for this name in its market. | -40 and the score is capped at 10 | imported number | [S16](#sources) |

### Due diligence

| # | Parameter | How it's measured | Points | Data | Sources |
|---|---|---|---|---|---|
| 100 | **Trademark search** (`chk_trademark_search`) | Search USPTO, EUIPO and WIPO for the name in your target market before buying. | not scored: check it yourself | your own check | [S16](#sources) |
| 101 | **UDRP history** (`chk_udrp_history`) | Search WIPO's UDRP case database for past disputes over the name. | not scored: check it yourself | your own check | [S16](#sources) |
| 102 | **Past content (Wayback Machine)** (`chk_wayback`) | Look through archived snapshots for spam, pharma, adult or hacked content. | not scored: check it yourself | your own check | [S16](#sources) |
| 103 | **Blacklists and Safe Browsing** (`chk_blacklists`) | Check Google Safe Browsing and spam blocklists such as Spamhaus. | not scored: check it yourself | your own check | [S16](#sources) |
| 104 | **Google index** (`chk_google_index`) | A site:name search returning nothing despite many backlinks can mean a penalty. | not scored: check it yourself | your own check | [S16](#sources) |
| 105 | **Backlink quality** (`chk_backlink_quality`) | A high share of toxic or spam backlinks is a walk-away sign. | not scored: check it yourself | your own check | [S16](#sources) |
| 106 | **Comparable sales on NameBio** (`chk_comps_namebio`) | Look up sold names with the same extension, length and keywords. | not scored: check it yourself | your own check | [S1](#sources) [S5](#sources) |
| 107 | **Meaning in other languages** (`chk_other_languages`) | Make sure the name isn't rude or unlucky in a big market language. | not scored: check it yourself | your own check | [S8](#sources) |
| 108 | **Who would buy it?** (`chk_buyers`) | List five businesses that would plausibly pay for it. No list, no buy. | not scored: check it yourself | your own check | [S5](#sources) [S10](#sources) |
| 109 | **Social handles** (`chk_social_handles`) | Matching handles on the big social networks make the name more attractive to a start-up. | not scored: check it yourself | your own check | [S10](#sources) |
| 110 | **Your maximum price** (`chk_max_bid`) | Decide the most you'll pay: wholesale resale is often 40-60% of retail, and most names take years to sell. | not scored: check it yourself | your own check | [S5](#sources) [S11](#sources) |
| 111 | **Competition for the drop** (`chk_drop_competition`) | Backorders at big drop-catch services mean you'll likely be outbid; catch the names they skip. | not scored: check it yourself | your own check | [S17](#sources) |

## Sources

* **S1**: Dynadot: What makes a domain valuable. <https://www.dynadot.com/hub/domain-investing/what-makes-domain-valuable>
* **S2**: GoDaddy: How GoDaddy's domain value appraisal works; Pearl Street Ventures: GoDaddy appraisal vs EstiBot. <https://www.godaddy.com/resources/news/godaddys-domain-value-appraisal> · <https://pearlstreetventures.com/blog/godaddy-appraisal-vs-estibot-accuracy>
* **S3**: Namefi: Short LLLL and numeric domains in the Chinese market; SullysBlog: chip domains; seo.domains: LLL.com and LLLL.com premiums. <https://namefi.io/r/en/blog/short-llll-and-numeric-domains-chinese-market> · <https://www.sullysblog.com/domain-name-dictionary/chip-domains> · <https://seo.domains/seo-resources/premium-domains/lllcom-three-letter-premium-domains/>
* **S4**: Domaincracy: Domain evaluation and appraisal. <https://domaincracy.com/blog/domain-evaluation-appraisal>
* **S5**: Pearl Street Ventures: Premium domain pricing and value factors; seo.domains: premium domain liquidity; NamePros: what the first 500 sales taught me about liquidity. <https://pearlstreetventures.com/blog/premium-domain-pricing-value-factors> · <https://seo.domains/seo-resources/premium-domains/premium-domain-liquidity/> · <https://www.namepros.com/blog/what-the-first-500-sales-taught-me-about-domain-liquidity.1395363/>
* **S6**: DNJournal 2026 year-to-date sales charts; Domaindetails: preparing to invest in domain names. <https://www.dnjournal.com/ytd-sales-charts-working.htm> · <https://domaindetails.com/kb/domain-investing/preparing-to-invest-in-domain-names>
* **S7**: seo.domains: LLLL.com four-letter premium domains; NamePros LLLL.com threads. <https://seo.domains/seo-resources/premium-domains/llllcom-four-letter-premium-domains/>
* **S8**: Domain Value Estimator: Rate my domain name (radio test, pronounceability); Domaindetails: how to choose a domain name. <https://domainvalueestimator.com/blog/rate-my-domain-name> · <https://domaindetails.com/kb/getting-started/how-to-choose-domain-name>
* **S9**: Domain Name Wire: An expired-domain metric investors use; SullysBlog: registered TLD count as a signal. <https://domainnamewire.com/2019/02/25/expired-domain-metric/> · <https://sullysblog.com/why-investors-look-at-registered-tld-count-as-a-domain-signal>
* **S10**: Brandbulb: How EstiBot values domains; Domaindetails: brandable domain value; Domaindetails: selling to end users vs domainers; NamePros: multi-word domain names, prefixes and suffixes. <https://brandbulb.com/blog/how-estibot-values-domains/> · <https://domaindetails.com/kb/domain-investing/brandable-domain-names-value> · <https://domaindetails.com/kb/domain-investing/selling-endusers-vs-domainers> · <https://www.namepros.com/threads/beyond-the-single-word-unlocking-profit-in-multi-word-domain-names.1369615/> · <https://www.namepros.com/blog/the-popularity-of-the-prefix-my-and-a-look-at-domain-name-prefixes-and-suffixes-in-general.1313643/>
* **S11**: GoDaddy: Domain investing pitfalls; Domaindetails: common domain buying mistakes; DN.org: domain buying mistakes. <https://www.godaddy.com/resources/skills/domain-investing-pitfalls> · <https://domaindetails.com/kb/domain-investing/common-domain-buying-mistakes> · <https://dn.org/literally-everything-you-need-to-know-about-domain-buying-mistakes/>
* **S12**: NamePros: Should repeated letters be avoided in two-word domain names? (no consensus); NamePros: consecutive same letters. <https://www.namepros.com/blog/should-repeated-letters-be-avoided-in-two-word-domain-names.1395266/> · <https://www.namepros.com/threads/consecutive-same-letters-question.488733/>
* **S13**: Media Options: Numeric domain value in Chinese culture; Domain Holdings: Numeric domains and Chinese culture. <https://mediaoptions.com/blog/understanding-numeric-domain-value-in-chinese-culture/> · <https://www.domainholdings.com/numeric-domains-chinese-culture-and-how-you-can-profit-with-domains/>
* **S14**: DNJournal 2026 weekly sales reports (trend terms such as AI and agents). <https://www.dnjournal.com/archive/domainsales/2026/0909.htm>
* **S15**: DN.org: Geo domains, city + service naming and local lead value; Media Options: local domain value. <https://dn.org/geo-domains-cityservice-naming-and-local-lead-value> · <https://mediaoptions.com/blog/local-domain-value-what-go-daddys-acquisition-of-locu-tells-us-about-local-domains/>
* **S16**: seo.domains: Pre-purchase due diligence checklist and risks of buying expired domains; Domaindetails: expired domain risks. <https://seo.domains/seo-resources/due-diligence-framework/pre-purchase-due-diligence-checklist/> · <https://seo.domains/seo-resources/expired-domain-fundamentals/risks-buying-expired-domains/> · <https://domaindetails.com/kb/domain-investing/expired-domain-risks>
* **S17**: Wikipedia: Domain drop catching and drop lists; Lauinger et al., 'Game of Registrars' (drop-catch study, arXiv 1706.09335). <https://en.wikipedia.org/wiki/Domain_drop_catching> · <https://en.wikipedia.org/wiki/Domain_name_drop_list> · <https://arxiv.org/pdf/1706.09335>

## Bundled data

* English and Spanish word frequencies come from [wordfreq](https://github.com/rspeer/wordfreq) 3.1.1 by Robyn Speer,
  licensed CC BY-SA 4.0 (it includes data from Google Books Ngrams, Wikipedia, OpenSubtitles, SUBTLEX, ParaCrawl and
  the Leeds Internet Corpus). Only ASCII words were kept.
* City names and populations (100,000+) come from [GeoNames](https://www.geonames.org/) via geonamescache,
  licensed CC BY 4.0.
* The word lists in `dropcatch/scoring/lexicon.py` (industries, trends, brands, risky words, extension facts) are
  hand-made judgement calls based on the sources above. Renewal prices there are approximate.

See `dropcatch/scoring/data/NOTICE.md` for the licence terms.
