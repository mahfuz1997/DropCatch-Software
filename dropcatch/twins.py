"""Names that are nearly the same as one you own or are about to buy: another extension, a plural, a hyphen, one letter.

Only a warning. Sometimes you want both, but two spellings of one idea rarely sell to two buyers.
"""
from __future__ import annotations

from .db import DB

LEAST = 6  # letters from which one different letter still means the same name


def stem(sld: str) -> str:
    """bluefoxes, blue-fox and bluefox are one name."""
    s = sld.replace("-", "")
    if len(s) > 4 and s.endswith("s") and not s.endswith("ss"):
        s = s[:-1]
        if s.endswith(("xe", "che", "she", "sse", "ze")):
            s = s[:-1]
        elif s.endswith("ie") and len(s) > 5:
            s = s[:-2] + "y"
    return s


def near(a: str, b: str) -> bool:
    """One letter added, missing, changed or swapped with its neighbour."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1 or min(la, lb) < LEAST:
        return False
    i = 0
    while i < min(la, lb) and a[i] == b[i]:
        i += 1
    if la == lb:
        return a[i + 1:] == b[i + 1:] or (a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:])
    return a[i + 1:] == b[i:] if la > lb else a[i:] == b[i + 1:]


def _how(a: str, b: str) -> str | None:
    (x, _, tx), (y, _, ty) = a.partition("."), b.partition(".")
    if x == y:
        return f"the same name in .{ty}" if tx != ty else None
    if x.replace("-", "") == y.replace("-", ""):
        return "the same name with a hyphen" if "-" in y else "the same name without the hyphen"
    if stem(x) == stem(y):
        return "the same word, singular or plural"
    return "one letter different" if near(x.replace("-", ""), y.replace("-", "")) else None


class Twins:
    def __init__(self, db: DB):
        self.db = db

    def _mine(self) -> list[tuple[str, str]]:
        return [(r["domain"], r["state"]) for r in self.db.q(
            "SELECT domain, 'you own it' state FROM portfolio WHERE status='owned' UNION ALL SELECT domain, 'on Auto-register' FROM watches WHERE mode='auto' "
            "AND status NOT IN ('secured', 'lost', 'practiced') UNION ALL SELECT domain, 'backordered' FROM backorders WHERE status='placed' UNION ALL "
            "SELECT domain, 'has a drop window' FROM schedules WHERE status IN ('queued', 'armed', 'running')")]

    def of(self, domain: str, mine: list[tuple[str, str]] | None = None) -> list[dict]:
        out: dict[str, dict] = {}
        for d, state in self._mine() if mine is None else mine:
            if d != domain and d not in out and (how := _how(domain, d)):
                out[d] = {"domain": d, "how": how, "state": state}
        return list(out.values())[:8]

    def among(self, domains: list[str]) -> dict[str, list[dict]]:
        """For a list: the names that are close to one of yours or to a better name in the same list (earlier = better)."""
        mine, out = self._mine(), {}
        own = {d for d, _ in mine}
        for i, d in enumerate(domains):
            got = self.of(d, [*mine, *((x, "higher in this list") for x in domains[:i] if x not in own)])
            if got:
                out[d] = got
        return out

    def note(self, domain: str) -> str:
        """For the decision log and messages: '' or a sentence."""
        got = self.of(domain)
        return f"Nearly the same as {got[0]['domain']} ({got[0]['how']}, {got[0]['state']})" if got else ""
