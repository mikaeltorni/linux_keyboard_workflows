"""Tests for test_agent_monitor: notify scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _clear_attention_pulses, _hex_rgb  # noqa: F401



def test_notify_log_permission_request_records_attention_via_classifier(
    tmp_path, pulses_path
):
    """Production path: notify.log → classify_attention_payload → ATTN pulse."""
    log_path = tmp_path / "notify.log"
    stamp = NOW.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    log_path.write_text(
        f"{stamp} INFO [tts_announcements] [notify] "
        "Claude event=PermissionRequest project=demo cwd=/proj/demo\n",
        encoding="utf-8",
    )
    agents = [
        {
            "phrase_automation_note_id": "attn-note",
            "cwd": "/proj/demo",
            "token": "tok-1",
            "kind": "claude",
        }
    ]
    tail = NotifyLogTailState()
    ingest_attention_from_notify_logs(
        agents,
        state=tail,
        now=NOW,
        log_paths=[log_path],
        pulses_path=pulses_path,
    )
    payload = payload_from_notify_log_line(log_path.read_text(encoding="utf-8").strip())
    assert classify_attention_payload(payload)
    assert "attn-note" in active_attention_note_ids(now=NOW, pulses_path=pulses_path)




def test_notify_log_cline_tool_call_clarify_records_attention_across_polls(
    tmp_path, pulses_path
):
    """Cline tool_call in poll N + clarify in poll N+1 must record ATTN."""
    log_path = tmp_path / "notify.log"
    stamp = NOW.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    log_path.write_text(
        f"{stamp} INFO [tts_announcements] [notify] "
        "Cline event=tool_call project=demo\n",
        encoding="utf-8",
    )
    agents = [
        {
            "phrase_automation_note_id": "cline-note",
            "project_name": "demo",
            "project_path": "/home/mk/projects/demo",
            "token": "cline-1",
            "kind": "cline",
        }
    ]
    tail = NotifyLogTailState()
    ingest_attention_from_notify_logs(
        agents,
        state=tail,
        now=NOW,
        log_paths=[log_path],
        pulses_path=pulses_path,
    )
    assert "cline-note" not in active_attention_note_ids(now=NOW, pulses_path=pulses_path)
    assert str(log_path) in tail.pending_by_path

    with log_path.open("a", encoding="utf-8") as handle:
        next_stamp = (NOW + timedelta(seconds=1)).astimezone().strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        handle.write(
            f"{next_stamp} DEBUG [tts_announcements] [notify] "
            "tracker ok for args ['clarify']\n"
        )
    ingest_attention_from_notify_logs(
        agents,
        state=tail,
        now=NOW,
        log_paths=[log_path],
        pulses_path=pulses_path,
    )
    assert "cline-note" in active_attention_note_ids(now=NOW, pulses_path=pulses_path)
    assert str(log_path) not in tail.pending_by_path




def test_notify_log_idle_notification_does_not_record_attention(tmp_path, pulses_path):
    log_path = tmp_path / "notify.log"
    log_path.write_text(
        "2026-07-10 12:00:00 DEBUG [tts_announcements] [notify] "
        "skip clarify for idle notification: 'Claude is waiting for your input'\n",
        encoding="utf-8",
    )
    agents = [
        {
            "phrase_automation_note_id": "idle-note",
            "cwd": "/proj/demo",
            "token": "tok-1",
        }
    ]
    ingest_attention_from_notify_logs(
        agents,
        state=NotifyLogTailState(),
        now=NOW,
        log_paths=[log_path],
        pulses_path=pulses_path,
    )
    assert "idle-note" not in active_attention_note_ids(now=NOW, pulses_path=pulses_path)
