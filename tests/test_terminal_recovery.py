"""Exercise terminal launch recovery through the CLI bridge and monitor polls."""

import json

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

from src.agent_monitor.runner import AgentMonitorRunner
from src.notes.in_progress_cli import add_in_progress_note
from src.notes.notes_store import NotesStore


@pytest.mark.parametrize("interruption", ["stale", "incomplete", "probe", "registry"])
def test_recover_only_abandoned_terminal_launches(tmp_path, monkeypatch, interruption):
    """Keep live, deferred and manual notes while recovering abandoned launches.
    Parameters: tmp_path - isolated store and tracker; monkeypatch - isolate runtime paths;
        interruption - temporary loss of authoritative session evidence.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=} {interruption=}")
    path = tmp_path / "notes.json"
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path))
    progress = NotesStore(path, collection="in_progress_notes")
    todo = NotesStore(path, collection="current_notes")
    progress.add("manual", agent_harness="ca", note_id="manual")
    ids = [
        add_in_progress_note(text, project_dir=tmp_path, harness="ca")["note_id"]
        for text in ("retry", "retry", "deferred", "restoring")
    ]
    failed, active, deferred, restoring = ids
    document = json.loads(path.read_text())
    for item in document["in_progress_notes"]:
        item["benched"] = item["id"] == deferred
        item["future_field"] = 42
    path.write_text(json.dumps(document))
    registry = [
        {"id": sid, "tmux_name": "acc-" + sid,
         "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": uid}}
        for sid, uid in [("active", active), ("saved", restoring)]
    ]
    panes = {"acc-active": "Active"}
    monitor = AgentMonitorRunner(
        state_dir=tmp_path, read_state=lambda: {"agents": {}}, read_registry=lambda: [] if fault == "registry" else registry,
        list_tmux_sessions=lambda: list(panes), list_tmux_window_titles=lambda: None if fault == "probe" else dict(panes),
        list_tmux_session_starts=lambda: {}, capture_pane_tail=lambda name: "",
        history_size_for=lambda name: 0, logger=Mock(),
    )
    monitor.terminal_store = progress
    start = datetime.now(timezone.utc)
    snapshot = tmp_path / "agent_status_snapshot.json"
    row = {"tmux_name": "acc-active", "note_id": active, "phase": "DONE"}
    for second in range(0, 331, 15):
        now = start + timedelta(seconds=second)
        if second == 195:
            panes.clear()
        fault = interruption if second == 60 else None
        if fault != "stale":
            payload = {"updated_at": now.isoformat(), "entries": [row] if panes else [],
                       "by_note_id": {active: row} if panes else {}}
            if fault == "incomplete":
                payload["entries"] = []
            snapshot.write_text(json.dumps(payload))
        else:
            snapshot.write_text(json.dumps({**payload, "updated_at": start.isoformat()}))
        monitor.poll_once(now)
        recovered = {entry.id for entry in todo.read_entries_sorted()}
        if second < 195:
            assert not recovered
        elif second == 195:
            assert recovered == {failed}
            assert todo.move_by_id(failed, "in_progress_notes")
    assert {entry.id for entry in todo.read_entries_sorted()} == {active}
    assert {entry.id for entry in progress.read_entries_sorted()} == {failed, deferred, restoring, "manual"}
    final = json.loads(path.read_text())
    assert len(list((tmp_path / "phrase-automation/note-backups").glob("*.json"))) == 2
    assert final["current_notes"][0]["future_field"] == 42
    assert next(item for item in final["in_progress_notes"] if item["id"] == deferred)["benched"]
    print(None)
