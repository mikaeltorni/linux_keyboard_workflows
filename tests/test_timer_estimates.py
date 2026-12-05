from copy import deepcopy
from datetime import datetime, timezone
import pytest
from src.agent_monitor.published_status import statuses_from_published_snapshot, merge_published_statuses
from src.agent_monitor.status_prefix import format_agent_status_badge, format_agent_status_badge_parts, format_agent_status_prefix

NOW = datetime(2026, 10, 7, 12, 2, 5, tzinfo=timezone.utc)

@pytest.mark.parametrize("label", ["~9m left", "learning time estimates", "past estimate"])
def test_published_estimate_reaches_all_notes_badges_without_writes(label):
    snapshot = {"by_note_id": {"note": {"phase": "RUNNING", "run_active": True,
        "last_activity_at": NOW.isoformat(), "run_started_at": "2026-10-07T12:00:00Z",
        "task_time_estimate": {"status": "estimated", "label": label}}}}
    original = deepcopy(snapshot)
    statuses = merge_published_statuses({}, statuses_from_published_snapshot(snapshot, now=NOW))
    status = statuses["note"]
    assert format_agent_status_badge(status, now=NOW) == (f"2:05 · {label} — 0s ago", "RUNNING")
    assert format_agent_status_prefix(status, now=NOW) == f"[2:05 · {label} — 0s ago] "
    assert format_agent_status_badge_parts(status, now=NOW) == (f"2:05 · {label}", "— 0s ago", "RUNNING")
    assert snapshot == original

@pytest.mark.parametrize("estimate", [None, [], {"label": 123}, {"status": [], "label": "bad"}, {"status": "complete", "label": "~9m left"}])
def test_absent_invalid_and_completed_estimates_keep_elapsed_timer(estimate):
    status = statuses_from_published_snapshot({"by_note_id": {"note": {
        "phase": "RUNNING", "last_activity_at": NOW.isoformat(),
        "run_started_at": "2026-10-07T12:00:00Z", "task_time_estimate": estimate}}}, now=NOW)["note"]
    assert format_agent_status_badge(status, now=NOW) == ("2:05 — 0s ago", "RUNNING")

def test_idle_hides_estimate_and_reset_keeps_work_forecast():
    row = {"phase": "DONE", "last_activity_at": NOW.isoformat(),
        "task_time_estimate": {"status": "estimated", "label": "~9m left"}}
    def badge():
        status = statuses_from_published_snapshot({"by_note_id": {"note": row}}, now=NOW)["note"]
        return format_agent_status_badge(status, now=NOW)[0]
    assert badge() == "DONE — 0s ago"
    row.update(phase="STOPPED", queued_reset_at="2026-10-07T12:03:05Z")
    assert badge() == "-1:00 · ~9m left STOPPED — 0s ago"
