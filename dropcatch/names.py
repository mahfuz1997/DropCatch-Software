"""Turn whatever a person pastes (URLs, www., capitals, Unicode) into a registrable domain name."""

from __future__ import annotations

import re

_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
_TLD = re.compile(r"^(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59})$")


def normalize(raw: str) -> str | None:
    """'HTTPS://www.Example.COM./path' -> 'example.com'; None if it can't be a domain name."""
    s = (raw or "").strip().lower()
    if "://" in s:
        s = s.split("://", 1)[1]
    s = re.split(r"[/?#]", s, maxsplit=1)[0]
    s = s.rsplit("@", 1)[-1].split(":", 1)[0].strip().rstrip(".")
    if s.startswith("www.") and s.count(".") >= 2:
        s = s[4:]
    if not s.isascii():
        try:
            s = s.encode("idna").decode("ascii")
        except UnicodeError:
            return None
    labels = s.split(".")
    if len(labels) < 2 or len(s) > 253 or not _TLD.match(labels[-1]):
        return None
    if not all(_LABEL.match(lb) for lb in labels):
        return None
    return s


def clean(items: list[str]) -> tuple[list[str], list[str]]:
    """(valid names, de-duplicated and in order; the lines that were not domain names)."""
    good, bad = {}, []
    for item in items:
        if not str(item).strip():
            continue
        d = normalize(str(item))
        if d:
            good[d] = None
        else:
            bad.append(str(item).strip())
    return list(good), bad
