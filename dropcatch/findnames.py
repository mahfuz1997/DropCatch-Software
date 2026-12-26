"""Pick the domain names out of any pasted text: tables copied from a web page, e-mails, HTML, CSV, logs, chat.

Real extensions only (the IANA list), so prices, dates, versions, file names and glued words are left behind."""

from __future__ import annotations

import csv
import html
import io
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

from .scoring.engine import TWO_PART

COMMON = frozenset("com net org info biz io ai co app dev xyz online shop store us uk de eu in ca me tv".split())
_GLUE = frozenset("com net org info biz io ai app dev xyz online shop store".split())  # "foo.comBuy now", "foo.com12"
_AMBIGUOUS = frozenset("zip mov py sh md rs pl ps so".split())  # extensions that are also file endings
_FILES = frozenset("txt csv tsv json xml html htm php asp aspx jsp js ts tsx jsx css scss png jpg jpeg gif svg webp ico pdf doc "
                   "docx xls xlsx ppt pptx exe msi dll log gz tar rar mp3 mp4 avi woff woff2 yml yaml ini cfg sql db bak".split())
_CODE = frozenset("window document this self event item data obj object module console math json node element style props "
                  "state e el i x req res app config process system string array user err error args params options".split())
# Sites a list was copied from: only taken when nothing else is there, or when alone on a line.
_SITES = frozenset("godaddy.com sedo.com dynadot.com namecheap.com afternic.com dan.com namebio.com expireddomains.net "
                   "spaceship.com dropcatch.com snapnames.com namejet.com park.io porkbun.com atom.com whois.com estibot.com "
                   "google.com gmail.com archive.org ahrefs.com moz.com majestic.com semrush.com dnhub.io icann.org "
                   "facebook.com twitter.com x.com t.co linkedin.com youtube.com outlook.com hotmail.com yahoo.com w3.org".split())
_LATIN = "0-9A-Za-z\u00c0-\u024f"
_LABEL = rf"(?:[{_LATIN}-]+|[^\W_{_LATIN}]+)"
_ENDLESS = re.compile(r"[\w-]{300,}")  # data, not a word: no part of a name has more than 63 letters, and looking for one in there takes minutes
_RUN = re.compile(rf"{_LABEL}(?:\.{_LABEL})+")
_SIMPLE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.([a-z]{2,24})", re.I | re.A)
_LINE = re.compile(r"^[ \t]*([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.[a-z]{2,24})[ \t\r]*$", re.M)
_HEADING = re.compile(r"(?!.*dot)[\w \t]+\r?\n", re.A | re.I)  # "Domain name". Not "example dot com"
_OK = re.compile(r"(?!-)[a-z0-9-]{1,63}(?<!-)")
_TAG = re.compile(r"</?[a-z][a-z0-9]*(?:\s[^<>]*)?/?>|<!--.*?-->|<(script|style)\b.*?</\1>", re.I | re.S)
_ZERO = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad\u200e\u200f\u202a\u202b\u202c\u202d\u202e"))
_DOTS = str.maketrans({"\u3002": ".", "\uff0e": ".", "\u2024": "."})
_BOXED = re.compile(r"\s*[\[({]\s*(?:\.|dot)\s*[\])}]\s*", re.I)
_SPOKEN = re.compile(r"(?<=[a-z0-9])\s+dot\s+(?=(?:com|net|org|io|ai|co|app|dev|info|biz)\b)", re.I)
_APART = re.compile(r"\W*([a-z0-9-]+)\s*\.\s*([a-z]{2,24})\W*", re.I)
_URL = re.compile(r"\b[a-z][a-z0-9+-]*://([^\s/?#\"'<>|,;)\]]+)([^\s\"'<>|,;]*)", re.I)
_PATH = re.compile(rf"(?<![\w@./-])({_LABEL}(?:\.{_LABEL})+)(?::\d+)?([/?][^\s\"'<>|,;]*)")
_MAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")


@lru_cache(1)
def tlds() -> frozenset[str]:
    text = (Path(__file__).parent / "scoring" / "data" / "tlds.txt").read_text("utf-8")
    return frozenset(t for t in text.split("\n") if t and not t.startswith("#"))


def _ending(raw: str, whole: bool) -> str | None:
    """The extension a label holds, also with a word or number stuck to its end; None if it holds none."""
    low = raw.lower()
    if not low.isascii():
        try:
            low = low.encode("idna").decode("ascii")
        except UnicodeError:
            return None
    if low in tlds():
        # "It works great.The next": a capital after the dot starts a sentence, not an extension
        return None if raw[0].isupper() and raw[1:].islower() and low not in COMMON and not whole else low
    for i in range(2, len(raw)):
        a, b = raw[i - 1], raw[i]
        if low[:i] in _GLUE and (not b.isalpha() or (a.islower() and b.isupper()) or (raw[:i].isupper() and (
                b.islower() or (b.isupper() and raw[i + 1:i + 2].islower())))):
            return low[:i]
    return None


def _name(run: str, whole: bool, called: bool) -> tuple[str, bool] | None:
    """(registrable name, sure) from dotted text such as 'www.shop.Example.comBuy', or None."""
    labels, tld = run.split("."), None
    while len(labels) >= 2 and not (tld := _ending(labels[-1], whole)):
        if labels.pop().lower() in _FILES:
            return None
    if not tld:
        return None
    head = [x.lower() for x in labels[:-1]]
    keep = 1
    if len(head) >= 2 and (f"{head[-1]}.{tld}" in TWO_PART or (len(tld) == 2 and head[-1] in (
            "com", "co", "net", "org", "gov", "edu", "ac"))):
        keep = 2
    sld = head[-keep].strip("-")
    if not sld.isascii():
        try:
            sld = sld.encode("idna").decode("ascii")
        except UnicodeError:
            return None
    name = ".".join([sld, *head[len(head) - keep + 1:], tld])
    if not _OK.fullmatch(sld) or sld == "www" or name in TWO_PART:
        return None
    if whole:
        return name, True
    if tld not in COMMON and (called or sld in _CODE or (sld.isdigit() and len(sld) < 3) or len(sld) == 1):
        return None  # item.id, open(…), 5.mm, 10.km
    server = len(head) > keep and re.fullmatch(r"(?:ns|dns|mx|smtp)\d*", head[0])
    return name, not (server or tld in _AMBIGUOUS or name in _SITES)


def _address(m: re.Match) -> str:
    """A web address becomes its host; an address at a marketplace becomes the names inside it."""
    host, rest = m.group(1).rsplit("@", 1)[-1].split(":")[0], unquote(m.group(2))
    known = _name(host, False, False)
    inner = re.sub(r"[/?&=#+%:]", " ", rest)
    if known and (known[0] in _SITES or "://" not in m.group(0)):
        found = [n for n, sure in _scan(inner) if sure and n.rsplit(".", 1)[1] in COMMON]
        if found:
            return " " + " ".join(found if known[0] in _SITES else [host, *found]) + " "
    return f" {host} "


def _scan(line: str) -> list[tuple[str, bool]]:
    out: list[tuple[str, bool]] = []
    if (m := _APART.fullmatch(line)) and m.group(2).lower() in COMMON and not re.search(r"\.\s+[A-Z][a-z]", line):
        if m.end(1) != m.start(2) - 1:  # "foo .com": may also be a word beside a loose ".com", so never beats a clear name
            n = _name(f"{m.group(1)}.{m.group(2)}", True, False)
            return [(n[0], False)] if n else []
    if len(line) > 300:
        line = _ENDLESS.sub(" ", line)
    if "://" in line:
        line = _URL.sub(_address, line)
    if "@" in line:
        out += [(n[0], False) for m in _MAIL.finditer(line) if (n := _name(m.group(1), False, False))]
        line = _MAIL.sub(" ", line)
    if "/" in line or "?" in line:
        line = _PATH.sub(_address, line)
    core = re.sub(r"^\W+|\W+$", "", line)
    for m in _RUN.finditer(line):
        a, b, run = m.start(), m.end(), m.group()
        if a > 1 and line[a - 1] == "_" and line[a - 2].isalnum():
            continue  # part of an identifier such as foo_bar.com
        if n := _name(run, run.strip("-") == core, line[b:b + 1] == "("):
            out.append(n)
    return out


_KEYS = ("domain", "domainname", "domain_name", "domain name", "fqdn", "name")
_JSON_FIELD = re.compile(r'"(?:domain|domainName|domain_name|DomainName|Domain|fqdn)"\s*:\s*"([^"]{3,260})"')


def from_field(text: str) -> list[str] | None:
    """Only the domain column of a CSV, or the domain field of a JSON export (GoDaddy, Dynadot,
    ExpiredDomains...), so links and descriptions in the same file are not mistaken for names.
    None when the text has no such column or field."""
    if text.lstrip()[:1] in ("[", "{"):
        return _JSON_FIELD.findall(text) or None
    first, _, rest = text.lstrip().partition("\n")
    if not rest:
        return None
    delim = max(",;\t|", key=first.count)
    cols = [c.strip().strip('"').strip().lower() for c in first.split(delim)]
    idx = next((cols.index(k) for k in _KEYS if k in cols), None)
    if idx is None or len(cols) < 2:
        return None
    try:
        return [row[idx] for row in csv.reader(io.StringIO(rest), delimiter=delim) if len(row) > idx]
    except csv.Error:
        return None


def _tidy(text: str) -> list[str] | None:
    """The names of a list with one on each line and nothing else but a heading: a million of them in half a second.
    None: there is more in the text, or a line that only looks like a name."""
    names, known, at = {}, tlds(), 0
    if _HEADING.match(text):
        at = text.find("\n") + 1
    while at < len(text):
        end = text.find("\n", at + 100_000) + 1 or len(text)  # in pieces: nothing else runs during a search
        part = text[at:end].lower()
        got, at = _LINE.findall(part), end
        if len(got) != len(part.split()) or not {d.rpartition(".")[2] for d in got} <= known:
            return None
        names.update(dict.fromkeys(got))
    return [d for d in names if d not in TWO_PART and not d.startswith("www.")]


def find_names(text: str) -> list[str]:
    """Every domain name in the text, once each and in order."""
    if len(text) > 5000 and (names := _tidy(text)):
        return names
    sure: dict[str, None] = {}
    maybe: dict[str, None] = {}
    cells, known = from_field(text), tlds()

    def read(rows) -> None:
        for line in rows:
            line = line.strip()
            m = _SIMPLE.fullmatch(line)
            if m and m.group(1).lower() in known:  # a tidy list: the quick way, for lists of a million names
                low = line.lower()
                if low not in TWO_PART and not low.startswith("www."):
                    sure[low] = None
                continue
            if "." in line or "dot" in line.lower():
                for n, ok in _scan(line):
                    (sure if ok else maybe)[n] = None

    if cells:
        read(cells)
    if not sure:
        text = text.translate(_ZERO) if not text.isascii() else text
        if "&" in text:
            text = html.unescape(text)
        if "<" in text:
            text = _TAG.sub(" \n ", text)
        if not text.isascii():
            text = unicodedata.normalize("NFKC", text.translate(_DOTS))
        if "\\" in text:
            text = re.sub(r"\\[nrt]", "\n", text).replace("\\/", "/")
        if re.search(r"\bdot\b|[\[({]\s*\.", text, re.I):
            text = _SPOKEN.sub(".", _BOXED.sub(".", text))
        read(text.splitlines())
    return list(sure or maybe)
