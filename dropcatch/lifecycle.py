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
        elif expires:
            drop_day = expires + timedelta(
                days=policy.grace_days + policy.redemption_days + policy.pending_delete_days
            )
            state.estimated_drop = _at_drop_time(drop_day, policy)
            state.note = "pendingDelete: no lastChanged, estimated from expiry"
        return state

    if "redemptionperiod" in norm:
        state.stage = Stage.REDEMPTION
        start = last_changed or (expires + timedelta(days=policy.grace_days) if expires else None)
        if start:
            drop_day = start + timedelta(days=policy.redemption_days + policy.pending_delete_days)
            state.estimated_drop = _at_drop_time(drop_day, policy)
        state.note = "redemption: owner may still restore"
        return state

    if expires and expires <= now:
        state.stage = Stage.GRACE
        drop_day = expires + timedelta(
            days=policy.grace_days + policy.redemption_days + policy.pending_delete_days
        )
        state.estimated_drop = _at_drop_time(drop_day, policy)
        state.note = "expired, in grace: drop is a worst-case estimate; owner may renew"
        return state

    state.stage = Stage.ACTIVE
    if expires:
        drop_day = expires + timedelta(
            days=policy.grace_days + policy.redemption_days + policy.pending_delete_days
        )
        state.estimated_drop = _at_drop_time(drop_day, policy)
        state.note = "active: drops only if not renewed"
    return state
