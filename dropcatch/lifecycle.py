"""Domain lifecycle model and drop-time estimation.

Generic gTLD lifecycle (ICANN / Verisign style):

    registered -> expires -> auto-renew grace (0-45d) -> redemption (30d)
               -> pendingDelete (5d) -> DROP (released to the public)

Once a domain is in ``pendingDelete`` it cannot be renewed or restored, so
the drop date is predictable to the day. Registries delete in a batch.
Verisign (.com/.net) now starts its delete run at about 12:00 UTC: on 18 Dec 2026
RDAP saw names deleted at 12:15-12:40 UTC, and drop catchers re-registered names at 12:19-12:37
UTC on five days (11-18 Dec). No name pending that day was deleted in the old
19:00 window. Names that entered pendingDelete at ~09:30 on 12 Dec dropped on
18 Dec, so .com/.net wait one more delete run after the 5 days.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum


class Stage(str, Enum):
    ACTIVE = "active"
    GRACE = "grace"  # expired, still renewable by the owner
    REDEMPTION = "redemption"
    PENDING_DELETE = "pending_delete"
    AVAILABLE = "available"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class TldPolicy:
    grace_days: int = 45
    redemption_days: int = 30
    pending_delete_days: int = 5
    # Hour (UTC) the registry's daily delete batch usually starts.
    drop_hour_utc: int = 19
    drop_minute_utc: int = 0
    # Delete runs that pass after pending_delete_days before the name goes (Verisign: one).
    delete_run_delay_days: int = 0
    # The registry renews an expired name for a year by itself and the registrar has grace_days
    # to delete it (gTLDs). The registry record then shows next year's expiry.
    auto_renew: bool = True

    @property
    def pending_days(self) -> int:
        """Days from entering pendingDelete to the delete run that frees the name."""
        return self.pending_delete_days + self.delete_run_delay_days


DEFAULT_POLICY = TldPolicy()

TLD_POLICIES: dict[str, TldPolicy] = {
    "com": TldPolicy(drop_hour_utc=12, drop_minute_utc=0, delete_run_delay_days=1),
    "net": TldPolicy(drop_hour_utc=12, drop_minute_utc=0, delete_run_delay_days=1),
    "org": TldPolicy(drop_hour_utc=17, drop_minute_utc=0),  # open to every registrar at noon in New York
    "info": TldPolicy(drop_hour_utc=18),
    "biz": TldPolicy(drop_hour_utc=18),
    "io": TldPolicy(grace_days=30, redemption_days=30, pending_delete_days=5, drop_hour_utc=15, auto_renew=False),
    "co": TldPolicy(drop_hour_utc=15),
}


def policy_for(domain: str) -> TldPolicy:
    tld = domain.rsplit(".", 1)[-1].lower()
    return TLD_POLICIES.get(tld, DEFAULT_POLICY)


@dataclass
class DomainState:
    domain: str
    stage: Stage
    statuses: list[str] = field(default_factory=list)
    expires: datetime | None = None
    last_changed: datetime | None = None
    estimated_drop: datetime | None = None
    note: str = ""
    # HIGH: pendingDelete has started, drop date is fixed.
    # MEDIUM: redemption, the owner can still restore.
    # LOW: expired, in grace; the owner can still renew.
    # PROJECTED: not expired yet; drops only if never renewed.
    confidence: str = ""
    source: str = "rdap"
    raw: dict | str | None = None
    # Registry record details (filled in when the registry returns them).
    registered: datetime | None = None
    registrar: str = ""
    registrar_iana_id: str = ""
    nameservers: list[str] = field(default_factory=list)
    dnssec: bool | None = None
    server: str = ""
    registrant_org: str = ""

    def timeline(self) -> list[dict]:
        """Lifecycle stages with their projected start/end, from the expiry date."""
        if not self.expires:
            return []
        p = policy_for(self.domain)
        t0 = self.expires
        if self.stage is Stage.GRACE and self.estimated_drop:  # also right when the registry auto-renewed it
            t0 = min(t0, self.estimated_drop - timedelta(
                days=p.grace_days + p.redemption_days + p.pending_days))
        g_end = t0 + timedelta(days=p.grace_days)
        r_end = g_end + timedelta(days=p.redemption_days)
        if self.stage is Stage.PENDING_DELETE and self.estimated_drop:
            r_end = self.estimated_drop - timedelta(days=p.pending_days)
        elif self.stage is Stage.REDEMPTION and self.last_changed:
            g_end = self.last_changed
            r_end = g_end + timedelta(days=p.redemption_days)
        drop = self.estimated_drop or (r_end + timedelta(days=p.pending_days))
        start = self.registered if self.registered and self.registered < t0 else None
        rows = [
            ("active", start, t0),
            ("grace", t0, g_end),
            ("redemption", g_end, r_end),
            ("pending_delete", r_end, drop),
            ("available", drop, None),
        ]
        return [
            {"stage": s, "start": a.isoformat() if a else None, "end": b.isoformat() if b else None,
             "current": s == self.stage.value}
            for s, a, b in rows
        ]


OVERDUE = timedelta(hours=3)  # past this after the expected drop time, a held name waits for the next run


def _at_drop_time(day: datetime, policy: TldPolicy) -> datetime:
    return day.astimezone(timezone.utc).replace(
        hour=policy.drop_hour_utc, minute=policy.drop_minute_utc, second=0, microsecond=0
    )


def _year_before(d: datetime) -> datetime:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:  # 29 February
        return d.replace(year=d.year - 1, day=28)


def classify(
    domain: str,
    statuses: list[str],
    expires: datetime | None,
    last_changed: datetime | None,
    now: datetime | None = None,
    registered: datetime | None = None,
) -> DomainState:
    """Classify a domain from its RDAP status list and dates, and estimate its drop."""
    now = now or datetime.now(timezone.utc)
    policy = policy_for(domain)
    norm = {s.lower().replace(" ", "") for s in statuses}
    state = DomainState(domain, Stage.UNKNOWN, statuses, expires, last_changed)

    if "pendingdelete" in norm:
        state.stage = Stage.PENDING_DELETE
        if last_changed:
            # lastChanged marks entry into pendingDelete.
            drop_day = last_changed + timedelta(days=policy.pending_days)
            state.estimated_drop = _at_drop_time(drop_day, policy)
            state.note = "pendingDelete: drop date is firm"
            state.confidence = "HIGH"
            late = 0
            while now > state.estimated_drop + OVERDUE and late < 7:  # the delete run can slip a day: roll to the next one
                state.estimated_drop += timedelta(days=1); late += 1
            if late:
                state.note = f"pendingDelete: still held {late} day(s) after its expected drop; expected at the next delete run"
                state.confidence = "MEDIUM"
        elif expires:
            drop_day = expires + timedelta(
                days=policy.grace_days + policy.redemption_days + policy.pending_days
            )
            state.estimated_drop = _at_drop_time(drop_day, policy)
            state.note = "pendingDelete: no lastChanged, estimated from expiry"
            state.confidence = "MEDIUM"
        return state

    if "redemptionperiod" in norm:
        state.stage = Stage.REDEMPTION
        start = last_changed or (expires + timedelta(days=policy.grace_days) if expires else None)
        if start:
            drop_day = start + timedelta(days=policy.redemption_days + policy.pending_days)
            state.estimated_drop = _at_drop_time(drop_day, policy)
        state.note = "redemption: owner may still restore"
        state.confidence = "MEDIUM"
        return state

    renewed_from = _year_before(expires) if expires and policy.auto_renew else None
    if renewed_from and registered and registered >= renewed_from - timedelta(days=1):
        renewed_from = None  # created in that window: a new one-year registration, not an auto-renewal
    if renewed_from and timedelta(0) <= now - renewed_from <= timedelta(days=policy.grace_days):
        # Expired recently and auto-renewed by the registry: the registrar can still delete it
        # (expired-name auctions run in this window). Count from the real expiry.
        state.stage = Stage.GRACE
        drop_day = renewed_from + timedelta(
            days=policy.grace_days + policy.redemption_days + policy.pending_days
        )
        state.estimated_drop = _at_drop_time(drop_day, policy)
        state.note = (f"expired {renewed_from:%Y-%m-%d} and auto-renewed by the registry; the registrar can still "
                      "delete it (expired-name auctions happen now). Drop is a worst-case estimate; owner may renew")
        state.confidence = "LOW"
        return state

    if expires and expires <= now:
        state.stage = Stage.GRACE
        drop_day = expires + timedelta(
            days=policy.grace_days + policy.redemption_days + policy.pending_days
        )
        state.estimated_drop = _at_drop_time(drop_day, policy)
        state.note = "expired, in grace: drop is a worst-case estimate; owner may renew"
        state.confidence = "LOW"
        return state

    state.stage = Stage.ACTIVE
    if expires:
        drop_day = expires + timedelta(
            days=policy.grace_days + policy.redemption_days + policy.pending_days
        )
        state.estimated_drop = _at_drop_time(drop_day, policy)
        state.note = "active: drops only if not renewed"
        state.confidence = "PROJECTED"
    return state
