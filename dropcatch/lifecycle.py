"""Domain lifecycle model and drop-time estimation.

Generic gTLD lifecycle (ICANN / Verisign style):

    registered -> expires -> auto-renew grace (0-45d) -> redemption (30d)
               -> pendingDelete (5d) -> DROP (released to the public)

Once a domain is in ``pendingDelete`` it cannot be renewed or restored, so
the drop date is predictable to the day. Registries delete in a batch;
Verisign (.com/.net) typically runs its daily drop around 19:00 UTC.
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


DEFAULT_POLICY = TldPolicy()

TLD_POLICIES: dict[str, TldPolicy] = {
    "com": TldPolicy(drop_hour_utc=19),
    "net": TldPolicy(drop_hour_utc=19),
    "org": TldPolicy(drop_hour_utc=18, drop_minute_utc=0),
    "info": TldPolicy(drop_hour_utc=18),
    "biz": TldPolicy(drop_hour_utc=18),
    "io": TldPolicy(grace_days=30, redemption_days=30, pending_delete_days=5, drop_hour_utc=15),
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

    def timeline(self) -> list[dict]:
        """Lifecycle stages with their projected start/end, from the expiry date."""
        if not self.expires:
            return []
        p = policy_for(self.domain)
        t0 = self.expires
        g_end = t0 + timedelta(days=p.grace_days)
        r_end = g_end + timedelta(days=p.redemption_days)
        if self.stage is Stage.PENDING_DELETE and self.estimated_drop:
            r_end = self.estimated_drop - timedelta(days=p.pending_delete_days)
        elif self.stage is Stage.REDEMPTION and self.last_changed:
            g_end = self.last_changed
            r_end = g_end + timedelta(days=p.redemption_days)
        drop = self.estimated_drop or (r_end + timedelta(days=p.pending_delete_days))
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


def _at_drop_time(day: datetime, policy: TldPolicy) -> datetime:
    return day.astimezone(timezone.utc).replace(
        hour=policy.drop_hour_utc, minute=policy.drop_minute_utc, second=0, microsecond=0
    )


def classify(
    domain: str,
    statuses: list[str],
    expires: datetime | None,
    last_changed: datetime | None,
    now: datetime | None = None,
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
            drop_day = last_changed + timedelta(days=policy.pending_delete_days)
            state.estimated_drop = _at_drop_time(drop_day, policy)
            state.note = "pendingDelete: drop date is firm"
            state.confidence = "HIGH"
        elif expires:
            drop_day = expires + timedelta(
                days=policy.grace_days + policy.redemption_days + policy.pending_delete_days
            )
            state.estimated_drop = _at_drop_time(drop_day, policy)
            state.note = "pendingDelete: no lastChanged, estimated from expiry"
            state.confidence = "MEDIUM"
        return state

    if "redemptionperiod" in norm:
        state.stage = Stage.REDEMPTION
        start = last_changed or (expires + timedelta(days=policy.grace_days) if expires else None)
        if start:
            drop_day = start + timedelta(days=policy.redemption_days + policy.pending_delete_days)
            state.estimated_drop = _at_drop_time(drop_day, policy)
        state.note = "redemption: owner may still restore"
        state.confidence = "MEDIUM"
        return state

    if expires and expires <= now:
        state.stage = Stage.GRACE
        drop_day = expires + timedelta(
            days=policy.grace_days + policy.redemption_days + policy.pending_delete_days
        )
        state.estimated_drop = _at_drop_time(drop_day, policy)
        state.note = "expired, in grace: drop is a worst-case estimate; owner may renew"
        state.confidence = "LOW"
        return state

    state.stage = Stage.ACTIVE
    if expires:
        drop_day = expires + timedelta(
            days=policy.grace_days + policy.redemption_days + policy.pending_delete_days
        )
        state.estimated_drop = _at_drop_time(drop_day, policy)
        state.note = "active: drops only if not renewed"
        state.confidence = "PROJECTED"
    return state
