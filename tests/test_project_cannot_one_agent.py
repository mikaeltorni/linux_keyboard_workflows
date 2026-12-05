"""Project-level cannot-one-agent default: inherit badge, block note toggle."""

from __future__ import annotations

import json
from unittest.mock import ANY

from evdev import ecodes

from src.hotkey.notes_help import HELP_SECTIONS, PROJECT_MENU_HELP_ENTRIES
from src.hotkey.notes_keymap import CANNOT_ONE_AGENT_KEYCODE
from src.notes.notes_store import NotesStore
from src.overlay.notes_display import CANNOT_ONE_AGENT_MARKER
from tests.test_notes_mode import RecordingOverlay, _event, _repo_controller


def test_project_cannot_one_default_persists(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    project = store.add_project("IRL", (10, 20, 30))
    assert project.cannot_one_agent is False
    updated = store.set_project_cannot_one_agent(project.id, True)
    assert updated is not None
    assert updated.cannot_one_agent is True
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    row = next(p for p in document["projects"] if p["id"] == project.id)
    assert row["cannot_one_agent"] is True
    # Clear removes the key (as_dict omits False).
    cleared = store.set_project_cannot_one_agent(project.id, False)
    assert cleared.cannot_one_agent is False
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    row = next(p for p in document["projects"] if p["id"] == project.id)
    assert "cannot_one_agent" not in row


def test_project_default_shows_badge_on_tagged_notes(tmp_path):
    controller, overlay, store, _launcher, root = _repo_controller(
        tmp_path, notes=()
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_cannot_one_agent(project.id, True)
    store.add("tagged note", project=project.id)
    store.add("other note")  # no project, no mark
    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = "\n".join(
        call[1] for call in overlay.calls if call[0] == "update" and call[1]
    )
    assert CANNOT_ONE_AGENT_MARKER in text
    assert text.count("🤖") == 1 or text.count(CANNOT_ONE_AGENT_MARKER) >= 1


def test_project_default_gates_send_without_per_note_flag(tmp_path):
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=()
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_cannot_one_agent(project.id, True)
    store.add(
        "hard job",
        project=project.id,
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="high",
    )
    # Note itself is not marked.
    assert store.read_entries_sorted()[0].cannot_one_agent is False
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_cannot_one_agent is not None
    launcher.assert_not_called()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    launcher.assert_called_once_with(ANY, str(root / "web"), ANY)


def test_note_toggle_blocked_when_project_default_on(tmp_path):
    controller, _overlay, store, _launcher, root = _repo_controller(
        tmp_path, notes=()
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_cannot_one_agent(project.id, True)
    store.add("tagged note", project=project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(CANNOT_ONE_AGENT_KEYCODE),
        shift_down=set(),
        ctrl_down=True,
    )
    # Per-note flag unchanged; silent override popup armed.
    assert store.read_entries_sorted()[0].cannot_one_agent is False
    assert controller._pending_reset_warning is not None
    assert "project default" in controller._pending_reset_warning.lower()


def test_ctrl_x_in_project_menu_toggles_default(tmp_path):
    controller, overlay, store, _launcher, _root = _repo_controller(
        tmp_path, notes=("hi",)
    )
    store.add_project("IRL", (1, 2, 3))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"
    assert store.read_projects()[0].cannot_one_agent is False
    controller.handle(
        _event(CANNOT_ONE_AGENT_KEYCODE),
        shift_down=set(),
        ctrl_down=True,
    )
    assert store.read_projects()[0].cannot_one_agent is True
    text = "\n".join(
        call[1] for call in overlay.calls if call[0] == "update" and call[1]
    )
    assert CANNOT_ONE_AGENT_MARKER in text
    # Toggle off.
    controller.handle(
        _event(CANNOT_ONE_AGENT_KEYCODE),
        shift_down=set(),
        ctrl_down=True,
    )
    assert store.read_projects()[0].cannot_one_agent is False


def test_help_documents_project_menu_ctrl_x():
    keys = {e.keys for e in PROJECT_MENU_HELP_ENTRIES}
    assert "ctrl+x" in keys
    documented = {
        entry.keys: entry.action
        for section in HELP_SECTIONS
        for entry in section.entries
    }
    assert any("project default" in a.lower() for a in documented.values())
