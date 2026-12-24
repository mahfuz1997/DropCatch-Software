# Bundled data notices

## words_en.tsv, words_es.tsv

Word frequencies (Zipf scale) exported from **wordfreq 3.1.1** by Robyn Speer,
<https://github.com/rspeer/wordfreq>. Filtered to ASCII-only words and rounded.

wordfreq's data is licensed under the Creative Commons Attribution-ShareAlike 4.0 license
(<https://creativecommons.org/licenses/by-sa/4.0/>). These two files are therefore also available under
CC BY-SA 4.0. wordfreq contains data from: Google Books Ngrams (CC BY 3.0), the Leeds Internet Corpus,
Wikipedia (CC BY-SA), OpenSubtitles 2018 via OPUS, SUBTLEX (SUBTLEX-US, SUBTLEX-UK and others),
ParaCrawl, Twitter, Reddit and the Common Crawl-derived corpora described in wordfreq's README.

## cities.tsv, places.txt

City names, populations and country codes from **GeoNames** (<https://www.geonames.org/>), via the
geonamescache 3.0.2 package. Licensed under Creative Commons Attribution 4.0
(<https://creativecommons.org/licenses/by/4.0/>). Filtered to cities of 100,000+ people and lower-cased
with spaces removed. Country and US-state names are from the same package.

## geo_places.tsv.gz

Place names, populations, country codes and regions from **GeoNames** (<https://www.geonames.org/>), via the
geonamescache 3.0.2 package (cities500, US counties, countries and US states; built by tools/gen_geo_places.py).
Licensed under Creative Commons Attribution 4.0 (<https://creativecommons.org/licenses/by/4.0/>). Lower-cased,
accents folded to ASCII, spaces removed.

## phrases_en.tsv.gz

Two-word phrase counts (log10) from **wordsegment 1.3.1** by Grant Jenks
(<https://github.com/grantjenks/python-wordsegment>), lower-cased, letters only. wordsegment is licensed under the
Apache License 2.0 (<https://www.apache.org/licenses/LICENSE-2.0>). Its bigram counts come from Peter Norvig's
processing of the Google Web Trillion Word Corpus ("Natural Language Corpus Data", in *Beautiful Data*, 2009).

## words_de.tsv.gz, words_fr.tsv.gz, words_it.tsv.gz, words_pt.tsv.gz, words_nl.tsv.gz

Word frequencies (Zipf 3.0 and up) from the "small" lists of **wordfreq 3.1.1** by Robyn Speer
(<https://github.com/rspeer/wordfreq>), accents folded to ASCII (German also as ae/oe/ue/ss). Licensed under
CC BY-SA 4.0 (<https://creativecommons.org/licenses/by-sa/4.0/>), like the English and Spanish files above.

## words_<language>.tsv.gz for 23 more languages

Built by tools/gen_word_lists.py from the "small" lists of **wordfreq 3.1.1** by Robyn Speer
(<https://github.com/rspeer/wordfreq>), CC BY-SA 4.0 (<https://creativecommons.org/licenses/by-sa/4.0/>): Polish, Swedish,
Danish, Norwegian, Finnish, Czech, Slovak, Hungarian, Romanian, Croatian/Serbian, Catalan, Turkish, Indonesian, Malay,
Filipino, Vietnamese, Russian, Chinese, Japanese, Korean, Hindi, Urdu and Bengali. Accents are folded to ASCII, and the
last seven are spelled in Latin letters. The Hindi, Urdu and Bengali spellings are from the **Dakshina dataset** by Google
Research (<https://github.com/google-research-datasets/dakshina>), CC BY-SA 4.0. These files are therefore also available
under CC BY-SA 4.0. Inflected forms were marked with simplemma (MIT).

## wordnet.tsv.gz

Derived from **WordNet 3.0**, Princeton University (<https://wordnet.princeton.edu/>): for each single-word lemma,
its parts of speech, number of senses, the lexicographer file of its first noun sense, and whether it is a
multi-word entry. WordNet 3.0 Copyright 2006 by Princeton University. All rights reserved. THIS SOFTWARE AND
DATABASE IS PROVIDED "AS IS" AND PRINCETON UNIVERSITY MAKES NO REPRESENTATIONS OR WARRANTIES, EXPRESS OR IMPLIED.
Used under the WordNet 3.0 license (<https://wordnet.princeton.edu/license-and-commercial-use>), which permits use,
copying, modification and distribution for any purpose, without fee, with this notice.

## cmudict.tsv.gz

First pronunciation of each word in **The CMU Pronouncing Dictionary** (<https://github.com/cmusphinx/cmudict>).
Copyright (C) 1993-2015 Carnegie Mellon University. All rights reserved. Redistributed under its BSD-style license:
redistributions must retain this copyright notice; the name of Carnegie Mellon University may not be used to
endorse products derived from it. THIS SOFTWARE IS PROVIDED BY CARNEGIE MELLON UNIVERSITY "AS IS" AND ANY EXPRESSED
OR IMPLIED WARRANTIES ARE DISCLAIMED.

## valence.tsv

Word valence (-4 to +4) from the **VADER** sentiment lexicon by C.J. Hutto
(<https://github.com/cjhutto/vaderSentiment>). Copyright (c) 2016 C.J. Hutto. MIT License: permission is granted,
free of charge, to deal in it without restriction, provided this notice is included. Provided "as is", without
warranty of any kind.

## bad_foreign.txt

Offensive words in German, French, Italian, Portuguese, Dutch and Spanish from the **List of Dirty, Naughty, Obscene,
and Otherwise Bad Words** (<https://github.com/LDNOOBW/List-of-Dirty-Naughty-Obscene-and-Otherwise-Bad-Words>),
licensed under Creative Commons Attribution 4.0 (<https://creativecommons.org/licenses/by/4.0/>). Folded to ASCII,
spaces removed, words of 4+ letters.

## word_meaning.tsv.gz

Built by `tools/build_word_meaning.py` from WordNet 3.0 (licence above) and three sets of word ratings, reduced to
classes, yes/no flags and four rounded ratings per word:

* **The Glasgow Norms**: Scott, Keitel, Becirspahic, Yao and Sereno (2019), <https://doi.org/10.3758/s13428-018-1099-3>
* **The Lancaster Sensorimotor Norms**: Lynott, Connell, Brysbaert, Brand and Carney (2020),
  <https://doi.org/10.3758/s13428-019-01316-z>
* **Humor norms for 4,997 English words**: Engelthaler and Hills (2018), <https://doi.org/10.3758/s13428-017-0930-6>

All three under Creative Commons Attribution 4.0 (<https://creativecommons.org/licenses/by/4.0/>).

## synergy.bin.gz

Built by `tools/build_synergy.py`: the meaning of 25,911 words as 48 small numbers each, and which kind of word usually
follows which. Made from three sources:

* **GloVe word vectors** (Pennington, Socher and Manning, 2014, <https://nlp.stanford.edu/projects/glove/>), public domain
  (PDDL 1.0), as packaged in `wink-embeddings-sg-100d` (MIT licence)
* the two-word phrases already bundled here
* WordNet 3.0 (licence above)

## towns.tsv.gz

Towns, counties and islands beyond the big cities, with their population, from **GeoNames**
(<https://www.geonames.org/>); built from `geo_places.tsv.gz` by `tools/gen_towns.py`. Same licence as above
(Creative Commons Attribution 4.0).

## letter_pairs.json, extra_words.txt, short_words.txt, split_trust.json, default_weights.json, price_model.json, fit_lists.json, fit_catalogue.json

Made for DropCatch. `letter_pairs.json` holds only how often each letter follows another in invented names of US-listed
companies, not the names. `split_trust.json` holds 102 numbers that say how far to trust a split with very short words,
fitted on names whose hyphens show the right split (public lists of expiring names); no name is in it.
`default_weights.json` holds the parameters' starting weights, found by comparing names that sold, drew bids or became
companies with names that did not; no name is in it.
`price_model.json` holds the numbers behind the price estimates, found with `tools/fit_prices.py` on sales reported by
Domain Name Wire (<https://domainnamewire.com/>) and on expiring names from the free daily lists of WhoisFreaks
(<https://github.com/WhoisFreaks/daily-expired-and-dropped-domains>); no name and no sale is in it.

## sold_words.tsv.gz

Made for DropCatch with `tools/fit_sold_words.py`: how many of 6,940 .com sales reported by Domain Name Wire since 2012, and how
many of 248,501 .com names from the free daily lists of WhoisFreaks (addresses above), have a word in front, at the end or
anywhere. Counts only: no name, no price and no sale is in it, and a word with a single sale is counted as none.

## No sales data is bundled

Sales statistics (e.g. NameBio's keyword and extension stats) are never shipped with DropCatch. You can import your
own copy; it is stored only in your local database.
