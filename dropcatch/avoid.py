"""What DropCatch may never buy by itself: topics you tick and words of your own (Settings, Never buy by itself).

Scores don't change, and a name you register yourself is still bought. The words come from the scoring word lists, read
in the name as the scoring splits it, so "Essex" is not about sex.
"""
from __future__ import annotations

import re

from .db import DB
from .scoring import lexicon as L
from .scoring import text as T
from .scoring.engine import context
from .scoring.factors import profane

_CAM = {"cam", "cams"}  # trafficcam and dashcams are not adult names
_ADULT = L.ADULT - L.PROFANITY - _CAM | {"hookers", "sluts", "whores", "milfs", "fetishes", "sexy", "pornos", "threesome",
                                         "blowjob", "dildo", "dildos", "striptease", "stripper", "strippers"}
# inside a word the splitter doesn't know ("pornhqz"); each of these can hardly be anything else
_ADULT_INSIDE = ("porn", "xxx", "hentai", "milf", "camgirl", "onlyfans", "bdsm", "pussy", "blowjob")
_DRUGS = L.RX_DRUGS | (L.REGULATED - L.GAMBLING_WORDS - {"firearms", "ammo"}) | {"thc", "hemp", "psilocybin", "ketamine", "cocaine"}
_WEAPONS = {"firearm", "firearms", "ammo", "ammunition", "gun", "guns", "weapon", "weapons", "rifle", "rifles", "pistol", "pistols", "bomb", "bombs"}

# key -> (label, what it covers, words)
TOPICS: dict[str, tuple[str, str, set[str]]] = {
    "adult": ("Adult", "Porn, escorts, webcams", _ADULT),
    "swear": ("Swear words", "Words most buyers and marketplaces refuse", set()),
    "gambling": ("Gambling", "Casino, poker, betting, lottery", L.GAMBLING_WORDS),
    "drugs": ("Drugs and pharmacy", "Cannabis, vapes, tobacco, prescription drugs", _DRUGS),
    "weapons": ("Weapons", "Guns, ammunition, bombs", _WEAPONS),
    "dark": ("Dark or negative", "Death, scam, hate, disease", L.NEGATIVE - _WEAPONS - {"porno"}),
}
MAX_WORDS = 500


def clean_settings(v: dict) -> dict:
    words = v.get("words") or []
    if isinstance(words, str):
        words = re.split(r"[\s,;]+", words)
    out = []
    for w in words:
        w = re.sub(r"[^a-z0-9]", "", str(w).lower())
        if not w:
            continue
        if len(w) < 3:
            raise ValueError(f'"{w}" is too short: it would match half of all names. Use 3 letters or more')
        if w not in out:
            out.append(w)
    if len(out) > MAX_WORDS:
        raise ValueError(f"at most {MAX_WORDS} words")
    return {"topics": [t for t in TOPICS if t in (v.get("topics") or [])], "words": out}


def why_not(cfg: dict, domain: str) -> str | None:
    """Why the app must leave this name to you, or None."""
    plain = domain.partition(".")[0].replace("-", "").lower()
    for w in cfg.get("words") or []:
        if w in plain:
            return f'contains "{w}", a word on your never-buy list'
    topics = cfg.get("topics") or []
    if not topics:
        return None
    c = context(domain)
    for key in topics:
        if key not in TOPICS:
            continue
        label, _, words = TOPICS[key]
        if key == "swear":
            hit = next(iter(profane(c)), None)
        else:
            hit = next((w for w in c.words if w in words), None)
            if not hit and key == "adult":
                hit = next((t for w in ([plain] if "".join(c.words) != plain else c.words) if w not in T.english()
                            for t in _ADULT_INSIDE if t in w), None)
        if hit:
            return f'"{hit}" is on your never-buy list ({label.lower()})'
    return None


class Avoid:
    def __init__(self, db: DB):
        self.db = db

    def why_not(self, domain: str) -> str | None:
        if self.db.one("SELECT 1 FROM rejected WHERE domain=?", (domain,)):
            return "you hid this name"
        listed = getattr(self.db, "_blocklist", None)  # set by the app (blocklist.py)
        return why_not(self.db.setting("avoid"), domain) or (listed.why_not(domain) if listed else None)

    def flags(self, domains) -> dict[str, str]:
        """The names among these that are held back, with the reason."""
        cfg = self.db.setting("avoid")
        return {d: w for d in domains if (w := why_not(cfg, d))}
