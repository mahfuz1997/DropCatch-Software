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

## phrases_en.tsv.gz

Two-word phrase counts (log10) from **wordsegment 1.3.1** by Grant Jenks
(<https://github.com/grantjenks/python-wordsegment>), lower-cased, letters only. wordsegment is licensed under the
Apache License 2.0 (<https://www.apache.org/licenses/LICENSE-2.0>). Its bigram counts come from Peter Norvig's
processing of the Google Web Trillion Word Corpus ("Natural Language Corpus Data", in *Beautiful Data*, 2009).

## No sales data is bundled

Sales statistics (e.g. NameBio's keyword and extension stats) are never shipped with DropCatch. You can import your
own copy; it is stored only in your local database.
