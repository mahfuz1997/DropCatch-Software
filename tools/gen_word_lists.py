"""Build dropcatch/scoring/data/words_<lang>.tsv.gz: word (folded to a-z), Zipf frequency, "i" if it is an inflected form.

Run once by a developer, never by the app. Needs: pip install wordfreq simplemma pypinyin fugashi unidic-lite korean-romanizer
and, for Hindi, Bengali and Urdu, the "lexicons" folders of Google's Dakshina dataset:
    python tools/gen_word_lists.py <folder that holds dakshina_dataset_v1.0>
"""
from __future__ import annotations

import gzip
import math
import re
import sys
import unicodedata
from pathlib import Path

from wordfreq import get_frequency_dict

OUT = Path(__file__).resolve().parent.parent / "dropcatch" / "scoring" / "data"
LATIN = {"pl": "pl", "sv": "sv", "da": "da", "nb": "nb", "fi": "fi", "cs": "cs", "hu": "hu", "ro": "ro", "tr": "tr",
         "id": "id", "ms": "ms", "fil": "tl", "vi": None, "ca": "ca", "sh": "hbs", "sk": "sk"}
SPECIAL = str.maketrans({"ı": "i", "ł": "l", "ø": "o", "æ": "ae", "đ": "d", "ð": "d", "þ": "th", "ß": "ss", "œ": "oe"})
RU = dict(zip("абвгдеёзийклмнопрстуфыэ", "a b v g d e e z i y k l m n o p r s t u f y e".split()),
          ж="zh", х="kh", ц="ts", ч="ch", ш="sh", щ="shch", ю="yu", я="ya", ъ="", ь="")
KANA = {}
for row, cons in (("アイウエオ", ""), ("カキクケコ", "k"), ("サシスセソ", "s"), ("タチツテト", "t"), ("ナニヌネノ", "n"), ("ハヒフヘホ", "h"),
                  ("マミムメモ", "m"), ("ラリルレロ", "r"), ("ガギグゲゴ", "g"), ("ザジズゼゾ", "z"), ("ダヂヅデド", "d"), ("バビブベボ", "b"),
                  ("パピプペポ", "p")):
    KANA.update({k: cons + v for k, v in zip(row, "aiueo")})
KANA.update({"シ": "shi", "チ": "chi", "ツ": "tsu", "フ": "fu", "ジ": "ji", "ヂ": "ji", "ヅ": "zu", "ヤ": "ya", "ユ": "yu", "ヨ": "yo",
             "ワ": "wa", "ヲ": "o", "ン": "n", "ヴ": "vu"})


def zipf(f: float) -> float:
    return round(math.log10(f) + 9, 2)


def fold(w: str) -> str:
    w = w.lower().translate(SPECIAL)
    return "".join(c for c in unicodedata.normalize("NFKD", w) if not unicodedata.combining(c))


def romaji(kana: str) -> str:
    out = ""
    for i, c in enumerate(kana):
        if c in "ャュョ" and out.endswith("i"):
            y = {"ャ": "a", "ュ": "u", "ョ": "o"}[c]
            out = out[:-1] + (y if out.endswith(("shi", "chi", "ji")) else "y" + y)
        elif c == "ッ":
            nxt = KANA.get(kana[i + 1], "") if i + 1 < len(kana) else ""
            out += "t" if nxt.startswith("ch") else nxt[:1]
        elif c == "ー":
            continue
        elif c in KANA:
            out += KANA[c]
        else:
            return ""
    return out.replace("ou", "o").replace("oo", "o").replace("uu", "u")  # tokyo, not toukyou


def latin(lang: str, lemma_lang: str | None):
    import simplemma
    for w, f in get_frequency_dict(lang, "small").items():
        infl = False
        if lemma_lang:
            try:
                infl = simplemma.lemmatize(w, lang=lemma_lang).lower() != w
            except ValueError:
                pass
        yield fold(w), zipf(f), infl


def russian():
    import simplemma
    for w, f in get_frequency_dict("ru", "small").items():
        infl = simplemma.lemmatize(w, lang="ru").lower() != w
        r = "".join(RU.get(c, "?") for c in w)
        yield r, zipf(f), infl


def chinese():
    from pypinyin import lazy_pinyin
    for w, f in get_frequency_dict("zh", "small").items():
        if 2 <= len(w) <= 4 and all("\u4e00" <= c <= "\u9fff" for c in w) and zipf(f) >= 4.0:
            yield "".join(lazy_pinyin(w)).replace("ü", "v"), zipf(f), False


def japanese():
    import fugashi
    tag = fugashi.Tagger()
    for w, f in get_frequency_dict("ja", "small").items():
        if zipf(f) < 3.5 or not re.search("[\u3040-\u30ff\u4e00-\u9fff]", w):
            continue
        toks = tag(w)
        if len(toks) == 1 and toks[0].feature.pos1 in ("名詞", "形容詞", "動詞", "形状詞", "副詞", "感動詞"):
            t = toks[0].feature
            # native and Sino-Japanese words only: katakana loans are mostly English words in disguise
            if t.goshu in ("和", "漢", "混") and t.kana:
                yield romaji(t.kana), zipf(f), t.pos1 == "動詞" and (t.cForm or "") != "終止形-一般"


def korean():
    from korean_romanizer.romanizer import Romanizer
    for w, f in get_frequency_dict("ko", "small").items():
        if len(w) >= 2 and zipf(f) >= 3.7 and all("\uac00" <= c <= "\ud7a3" for c in w):
            yield Romanizer(w).romanize().lower(), zipf(f), False


def dakshina(lang: str, root: Path):
    freq = get_frequency_dict(lang, "small")
    best: dict[str, list[tuple[int, str]]] = {}
    for p in sorted(root.rglob(f"{lang}/lexicons/*.tsv")):
        for line in p.read_text(encoding="utf-8").splitlines():
            native, roman, n = line.split("\t")
            best.setdefault(native, []).append((int(n), roman.lower()))
    for native, forms in best.items():
        f = freq.get(native)
        if f:
            top = max(n for n, _ in forms)
            for n, roman in forms:
                if n == top or n >= 3:  # how most people typed it
                    yield roman, zipf(f), False


def write(lang: str, rows) -> None:
    out: dict[str, tuple[float, bool]] = {}
    for w, z, infl in rows:
        if z >= (3.5 if infl else 3.0) and re.fullmatch(r"[a-z]{3,18}", w):
            old = out.get(w)
            if old is None or (z, not infl) > (old[0], not old[1]):
                out[w] = (z, infl and (old is None or old[1]))
    text = "".join(f"{w}\t{z:g}{chr(9) + 'i' if i else ''}\n" for w, (z, i) in sorted(out.items(), key=lambda x: (-x[1][0], x[0])))
    with open(OUT / f"words_{lang}.tsv.gz", "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as g:
        g.write(text.encode())
    print(lang, len(out), "words", sum(not i for _, i in out.values()), "base forms")


if __name__ == "__main__":
    for k, v in LATIN.items():
        write(k, latin(k, v))
    write("ru", russian())
    write("zh", chinese())
    write("ja", japanese())
    write("ko", korean())
    if len(sys.argv) > 1:
        for k in ("hi", "bn", "ur"):
            write(k, dakshina(k, Path(sys.argv[1])))
