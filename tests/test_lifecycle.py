from datetime import datetime, timedelta, timezone

from dropcatch.lifecycle import Stage, classify

NOW = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)


def test_com_pending_delete_drops_at_the_delete_run_after_five_days_at_12_15():
    st = classify("example.com", ["pending delete"], NOW - timedelta(days=80), NOW - timedelta(days=2), now=NOW)
    assert st.stage is Stage.PENDING_DELETE
    assert st.estimated_drop == datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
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


def test_auto_renewed_after_expiry_is_grace_not_active():
    from datetime import datetime, timedelta, timezone
    from dropcatch.lifecycle import Stage, classify
    now = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
    real_expiry = datetime(2026, 11, 9, 20, tzinfo=timezone.utc)  # 38 days ago
    st = classify("codeinos.com", ["client hold"], real_expiry.replace(year=2027), None, now=now)
    assert st.stage is Stage.GRACE and st.confidence == "LOW"
    assert st.estimated_drop.date() == (real_expiry + timedelta(days=81)).date()  # 45 + 30 + 5 + one delete run
    tl = {r["stage"]: r for r in st.timeline()}
    assert tl["grace"]["current"] and tl["grace"]["start"].startswith("2026-11-09")
    # renewed 2 months ago: an ordinary renewal, still active
    st = classify("x.com", [], datetime(2027, 10, 1, tzinfo=timezone.utc), None, now=now)
    assert st.stage is Stage.ACTIVE
    # .io has no registry auto-renew
    st = classify("x.io", [], real_expiry.replace(year=2027), None, now=now)
    assert st.stage is Stage.ACTIVE


def test_new_registration_after_a_drop_is_taken_not_grace():
    # cashexam.com dropped, then was registered again on 3 Dec: its expiry is a year out, like an auto-renewal
    now = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
    created = datetime(2026, 12, 3, 23, 34, tzinfo=timezone.utc)
    st = classify("cashexam.com", ["client transfer prohibited"], created.replace(year=2027), created, now=now,
                  registered=created)
    assert st.stage is Stage.ACTIVE
    # an old name auto-renewed by the registry is still grace
    st = classify("oldname.com", ["client hold"], created.replace(year=2027), None, now=now,
                  registered=datetime(2015, 12, 3, tzinfo=timezone.utc))
    assert st.stage is Stage.GRACE


def test_pending_delete_still_held_after_its_drop_rolls_to_the_next_run():
    lc = datetime(2026, 12, 12, 9, 43, tzinfo=timezone.utc)  # live case: deleted 18 Dec 12:40 UTC
    on_time = classify("example.com", ["pending delete"], None, lc, now=datetime(2026, 12, 18, 13, 5, tzinfo=timezone.utc))
    assert on_time.estimated_drop == datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc) and on_time.confidence == "HIGH"
    late = classify("example.com", ["pending delete"], None, lc, now=datetime(2026, 12, 18, 15, 30, tzinfo=timezone.utc))
    assert late.estimated_drop == datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    assert late.confidence == "MEDIUM" and "next delete run" in late.note


def test_live_18_dec_batch_com_entered_12_dec_drops_18_dec_and_org_keeps_its_hour():
    # faysalbanq.com / confirmation-id2189.com / anabolasteroideronline.com: lastChanged 12 Dec ~09:30,
    # deleted 18 Dec 12:15-12:40 UTC (run starts ~12:00)
    for lc in (datetime(2026, 12, 12, 9, 23, tzinfo=timezone.utc), datetime(2026, 12, 12, 9, 43, tzinfo=timezone.utc)):
        st = classify("faysalbanq.com", ["pending delete"], None, lc, now=datetime(2026, 12, 15, tzinfo=timezone.utc))
        assert st.estimated_drop == datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
    net = classify("x.net", ["pending delete"], None, datetime(2026, 12, 12, 9, 23, tzinfo=timezone.utc), now=NOW)
    assert net.estimated_drop == datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
    org = classify("x.org", ["pending delete"], None, datetime(2026, 12, 12, 9, 23, tzinfo=timezone.utc), now=NOW)
    assert org.estimated_drop == datetime(2026, 12, 17, 17, tzinfo=timezone.utc)
