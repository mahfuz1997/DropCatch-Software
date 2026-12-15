from datetime import datetime, timedelta, timezone

from dropcatch.lifecycle import Stage, classify

NOW = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)


def test_pending_delete_drop_is_five_days_after_last_changed_at_drop_hour():
    st = classify("example.com", ["pending delete"], NOW - timedelta(days=80), NOW - timedelta(days=2), now=NOW)
    assert st.stage is Stage.PENDING_DELETE
    assert st.estimated_drop == datetime(2026, 12, 18, 19, tzinfo=timezone.utc)
    assert st.confidence == "HIGH"


def test_redemption_adds_redemption_and_pending_delete():
    st = classify("example.org", ["redemption period"], None, NOW, now=NOW)
    assert st.stage is Stage.REDEMPTION
    assert st.estimated_drop.date() == (NOW + timedelta(days=35)).date()
    assert st.confidence == "MEDIUM"


def test_expired_is_grace_with_low_confidence():
    st = classify("example.net", ["client hold"], NOW - timedelta(days=1), None, now=NOW)
    assert st.stage is Stage.GRACE and st.confidence == "LOW"


def test_active_is_projected():
    st = classify("example.com", ["active"], NOW + timedelta(days=100), None, now=NOW)
    assert st.stage is Stage.ACTIVE and st.confidence == "PROJECTED"
    assert st.estimated_drop > NOW + timedelta(days=100)


def test_timeline_marks_current_stage():
    st = classify("example.com", ["pending delete"], NOW - timedelta(days=80), NOW - timedelta(days=2), now=NOW)
    tl = st.timeline()
    assert [t["stage"] for t in tl] == ["active", "grace", "redemption", "pending_delete", "available"]
    assert [t["stage"] for t in tl if t["current"]] == ["pending_delete"]
    assert tl[3]["end"] == st.estimated_drop.isoformat()
