"""Public picker regressions for ACC's account registry."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from evdev import InputEvent, ecodes

from src.hotkey.notes_mode_codex_instance import NotesCodexInstanceMixin, load_codex_instance_rows


def test_picker_uses_current_registry_with_stale_and_missing_status(tmp_path, monkeypatch):
    """Keep current ACC accounts and omit removed accounts despite stale usage data.

    Parameters: tmp_path - isolated temporary directory; monkeypatch - environment fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path))
    (tmp_path / "codex-instances.json").write_text(json.dumps({"selected": 1, "instances": [{"id": 1}, {"id": 2}]}))
    status = tmp_path / "status.json"
    status.write_text(json.dumps({"clis": {"codex": {"instances": [{"id": 1, "windows": [{"used_percent": 10}]}, {"id": 3}]}}}))
    rows = load_codex_instance_rows(status)
    assert [row["id"] for row in rows] == [1, 2]
    assert rows[0]["remaining"] == "90"
    assert rows[1]["remaining"] == "—"
    status.unlink()
    assert [row["id"] for row in load_codex_instance_rows(status)] == [1, 2]
    (tmp_path / "codex-instances.json").unlink()
    assert load_codex_instance_rows(status) == []
    print(None)


def test_picker_rejects_removed_account_after_open(tmp_path, monkeypatch):
    """Reject a stale open picker row without modifying the selected note.

    Parameters: tmp_path - isolated temporary directory; monkeypatch - environment fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path))
    (tmp_path / "codex-instances.json").write_text(json.dumps({"instances": [{"id": 1}, {"id": 2}]}))
    picker = NotesCodexInstanceMixin()
    picker.mode = "codex_instance"
    picker.log_entry = Mock()
    picker.overlay = SimpleNamespace(update=Mock())
    picker._render_codex_instance_picker = Mock(return_value="picker")
    store = SimpleNamespace(update_agent_codex_instance_by_id=Mock())
    picker._codex_instance_picker = {"purpose": "note_override", "note_id": "n", "store": store, "rows": [{"id": 3}], "cursor": 0}
    picker._handle_codex_instance(InputEvent(0, 0, ecodes.EV_KEY, ecodes.KEY_3, 1))
    store.update_agent_codex_instance_by_id.assert_not_called()
    print(None)
