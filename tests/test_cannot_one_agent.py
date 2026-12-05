"""Cannot-one-agent mark: store flag, badge, Ctrl+X toggle, send confirm gate."""

from __future__ import annotations

import json
from unittest.mock import ANY

from evdev import ecodes

from src.hotkey.notes_help import HELP_SECTIONS
from src.hotkey.notes_keymap import CANNOT_ONE_AGENT_KEYCODE
from src.notes.notes_store import NotesStore
from src.overlay.notes_display import (
    CANNOT_ONE_AGENT_MARKER,
    CANNOT_ONE_AGENT_ROBOT,
    CANNOT_ONE_AGENT_STOP,
    build_cannot_one_agent_badge,
    notes_overlay_markup,
)
from tests.test_notes_mode import _event, _repo_controller


def _configured_project(store, root, name="web"):
    """Create a project tag pointing at a real git repo under the test root."""
    project = store.add_project(name, (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    return project


def _add_configured_note(store, project_id, text, *, cannot_one_agent=False):
    """Add a fully agent-configured note tagged to the given project."""
    store.add(
        text,
        project=project_id,
        cannot_one_agent=cannot_one_agent,
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="high",
    )


# -- Store (temp path only; never live notes.json) ----------------------------


def test_add_persists_cannot_one_agent_flag(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("ship it", cannot_one_agent=True)
    entry = store.read_entries_sorted()[0]
    assert entry.cannot_one_agent is True
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert document["current_notes"][0]["cannot_one_agent"] is True


def test_default_cannot_one_agent_is_false(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("ship it")
    assert store.read_entries_sorted()[0].cannot_one_agent is False


def test_update_preserves_cannot_one_agent_when_unset(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("ship it", cannot_one_agent=True)
    updated = store.update_text_and_metadata_at(
        0,
        "ship it",
        deadline=None,
        notify=True,
        priority=None,
        project=None,
        daily=False,
        tags=[],
        agent_harness=None,
        agent_model=None,
        agent_effort=None,
    )
    assert updated.cannot_one_agent is True
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert document["current_notes"][0]["cannot_one_agent"] is True


def test_toggle_cannot_one_agent_round_trips(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("ship it")
    assert store.read_entries_sorted()[0].cannot_one_agent is False
    toggled = store.toggle_cannot_one_agent_at(0)
    assert toggled.cannot_one_agent is True
    assert store.read_entries_sorted()[0].cannot_one_agent is True
    assert store.toggle_cannot_one_agent_at(0).cannot_one_agent is False


def test_unknown_fields_preserved_alongside_cannot_one_agent(tmp_path):
    """Writing the flag must not drop newer worktree fields on the same note."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("keep this note")
    document = json.loads(path.read_text(encoding="utf-8"))
    document["current_notes"][0]["future_extra_field"] = "preserve-me"
    path.write_text(json.dumps(document), encoding="utf-8")

    reopened = NotesStore(path=path, collection="current_notes")
    reopened.toggle_cannot_one_agent_at(0)
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert persisted["current_notes"][0]["cannot_one_agent"] is True
    assert persisted["current_notes"][0]["future_extra_field"] == "preserve-me"


# -- Badge --------------------------------------------------------------------


def test_cannot_one_agent_badge_is_robot_plus_stop():
    badge = build_cannot_one_agent_badge()
    plain_text, _markup = notes_overlay_markup(badge)
    assert CANNOT_ONE_AGENT_ROBOT in plain_text
    assert CANNOT_ONE_AGENT_STOP in plain_text
    assert plain_text == CANNOT_ONE_AGENT_MARKER
    # Sequential (not stacked): robot then stop.
    assert plain_text.index(CANNOT_ONE_AGENT_ROBOT) < plain_text.index(
        CANNOT_ONE_AGENT_STOP
    )


def test_browse_row_shows_badge_only_when_marked(tmp_path):
    controller, overlay, store, _launcher, root = _repo_controller(
        tmp_path, notes=()
    )
    project = _configured_project(store, root)
    store.add("plain note", project=project.id)
    store.add("hard note", project=project.id, cannot_one_agent=True)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = "\n".join(
        call[1] for call in overlay.calls if call[0] == "update" and call[1]
    )
    assert CANNOT_ONE_AGENT_MARKER in text
    assert text.count(CANNOT_ONE_AGENT_ROBOT) == 1


# -- Keymap + help ------------------------------------------------------------


def test_cannot_one_agent_keycode_is_x_and_documented():
    # Not KEY_O: Ctrl+O is too easy to confuse with Ctrl+0 (project slot 10).
    assert CANNOT_ONE_AGENT_KEYCODE == ecodes.KEY_X
    documented = {
        entry.keys: entry.action
        for section in HELP_SECTIONS
        for entry in section.entries
    }
    assert "Ctrl+X" in documented
    action = documented["Ctrl+X"].lower()
    assert "one agent" in action or "not doable" in action
    assert "Ctrl+O" not in documented or "one agent" not in documented.get(
        "Ctrl+O", ""
    ).lower()


# -- Browse / compose toggle --------------------------------------------------


def test_ctrl_x_toggles_mark_in_browse(tmp_path):
    controller, _overlay, store, _launcher, root = _repo_controller(
        tmp_path, notes=()
    )
    project = _configured_project(store, root)
    store.add("ship it", project=project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert store.read_entries_sorted()[0].cannot_one_agent is False
    controller.handle(
        _event(CANNOT_ONE_AGENT_KEYCODE),
        shift_down=set(),
        ctrl_down=True,
    )
    assert store.read_entries_sorted()[0].cannot_one_agent is True
    controller.handle(
        _event(CANNOT_ONE_AGENT_KEYCODE),
        shift_down=set(),
        ctrl_down=True,
    )
    assert store.read_entries_sorted()[0].cannot_one_agent is False


def test_ctrl_x_toggles_compose_draft_flag(tmp_path):
    controller, overlay, store, _launcher, _root = _repo_controller(
        tmp_path, notes=()
    )
    controller.enter_compose()
    assert controller._compose_cannot_one_agent is False
    controller.handle(
        _event(CANNOT_ONE_AGENT_KEYCODE),
        shift_down=set(),
        ctrl_down=True,
    )
    assert controller._compose_cannot_one_agent is True
    text = "\n".join(
        call[1] for call in overlay.calls if call[0] == "update" and call[1]
    )
    assert CANNOT_ONE_AGENT_MARKER in text
    # Saving the draft persists the flag (set buffer then Enter).
    controller._editor.reset("draft task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    entry = store.read_entries_sorted()[0]
    assert entry.text == "draft task"
    assert entry.cannot_one_agent is True


def test_enter_compose_clears_cannot_one_agent_after_prior_draft_send(tmp_path):
    """A brand-new compose must not keep the previous draft's cannot-one mark.

    Alt+Enter save+send returns through the agent path without ``reset()``, so
    ``enter_compose(preserve=False)`` is what has to clear the draft flag —
    otherwise the next note would show 🤖🛑 and persist the mark without Ctrl+X.
    """
    controller, overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=()
    )
    project = _configured_project(store, root)
    controller.enter_compose()
    controller._compose_project = project.id
    controller._compose_agent_harness = "ca"
    controller._compose_agent_model = "gpt-6-astra"
    controller._compose_agent_effort = "high"
    controller.handle(
        _event(CANNOT_ONE_AGENT_KEYCODE),
        shift_down=set(),
        ctrl_down=True,
    )
    assert controller._compose_cannot_one_agent is True
    controller._editor.reset("hard multi-agent draft")
    # Alt+Enter: save + send (arms cannot-one confirm, then confirm).
    controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True
    )
    assert controller._pending_cannot_one_agent is not None
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # Sent note kept the mark; launcher ran.
    assert store.read_entries_sorted() or controller.in_progress_store.read_entries_sorted()
    launcher.assert_called()
    # Brand-new compose (not preserve) must start clean — no flag, no badge.
    controller.enter_compose(preserve=False)
    assert controller._compose_cannot_one_agent is False
    text = "\n".join(
        call[1] for call in overlay.calls if call[0] == "update" and call[1]
    )
    # Last compose render is the fresh one; robot badge must not appear on it.
    last_compose = ""
    for call in reversed(overlay.calls):
        if call[0] == "update" and call[1] and "📝" in call[1]:
            last_compose = call[1]
            break
    assert CANNOT_ONE_AGENT_MARKER not in last_compose
    assert CANNOT_ONE_AGENT_ROBOT not in last_compose


# -- Send confirmation gate ---------------------------------------------------


def test_send_marked_note_arms_confirm_and_does_not_launch(tmp_path):
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=()
    )
    project = _configured_project(store, root)
    _add_configured_note(
        store, project.id, "hard multi-agent job", cannot_one_agent=True
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_cannot_one_agent is not None
    line = controller._cannot_one_agent_confirmation_line()
    assert "not doable with one agent" in line
    assert "enter-confirm" in line
    assert "esc-cancel" in line
    launcher.assert_not_called()


def test_confirm_enter_continues_send_flow(tmp_path):
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=()
    )
    project = _configured_project(store, root)
    _add_configured_note(
        store, project.id, "hard multi-agent job", cannot_one_agent=True
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_cannot_one_agent is not None
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_cannot_one_agent is None
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-h", "hard multi-agent job"],
        str(root / "web"),
        ANY,
    )


def test_confirm_esc_cancels_without_launch(tmp_path):
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=()
    )
    project = _configured_project(store, root)
    _add_configured_note(
        store, project.id, "hard multi-agent job", cannot_one_agent=True
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._pending_cannot_one_agent is None
    launcher.assert_not_called()
    # Note stays in todo (not promoted) when cancel aborts the send.
    assert store.read_entries_sorted()[0].text == "hard multi-agent job"


def test_unmarked_send_goes_straight_through(tmp_path):
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=()
    )
    project = _configured_project(store, root)
    _add_configured_note(store, project.id, "simple job")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_cannot_one_agent is None
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-h", "simple job"],
        str(root / "web"),
        ANY,
    )


def test_cannot_one_toggle_does_not_change_project_or_leave_filter(tmp_path):
    """Ctrl+X mark must not clear project and must stay visible under filters."""
    controller, _overlay, store, _launcher, root = _repo_controller(
        tmp_path, notes=()
    )
    project = _configured_project(store, root)
    store.add("irl note", project=project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Simulate a tight project filter (only this project — no "none").
    controller._project_filter = {project.id}
    controller._reload_active_lists()
    assert len(controller.notes) >= 1
    entry_before = store.read_entries_sorted()[0]
    assert entry_before.project == project.id
    controller.handle(
        _event(CANNOT_ONE_AGENT_KEYCODE),
        shift_down=set(),
        ctrl_down=True,
    )
    entry_after = store.read_entries_sorted()[0]
    assert entry_after.cannot_one_agent is True
    assert entry_after.project == project.id  # mark never touches project
    ids = [
        e.id
        for i in range(len(controller.notes))
        if (e := controller._entry_at_unified_index(i)) is not None
    ]
    assert entry_after.id in ids


def test_project_slot_clear_refused_when_filter_would_hide_note(tmp_path):
    """Clearing the only matching project under a tight filter is refused."""
    controller, _overlay, store, _launcher, root = _repo_controller(
        tmp_path, notes=()
    )
    project = _configured_project(store, root)
    store.add("irl note", project=project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._project_filter = {project.id}  # no FILTER_NONE
    controller._reload_active_lists()
    # Slot 0 is the only project in the test store.
    controller._assign_project_by_slot(0, ecodes.KEY_1)
    entry = store.read_entries_sorted()[0]
    assert entry.project == project.id  # still tagged
    ids = [
        e.id
        for i in range(len(controller.notes))
        if (e := controller._entry_at_unified_index(i)) is not None
    ]
    assert entry.id in ids


def test_multi_select_send_gates_when_any_marked(tmp_path):
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=()
    )
    project = _configured_project(store, root)
    _add_configured_note(store, project.id, "plain")
    _add_configured_note(store, project.id, "hard", cannot_one_agent=True)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Newest-first: hard, plain. Space marks and advances; mark both.
    assert len(controller._marked_ids) == 0
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # hard
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # plain
    assert len(controller._marked_ids) == 2
    # Sanity: at least one marked entry carries the flag.
    marked_entries = [
        e
        for e in store.read_entries_sorted()
        if e.id in controller._marked_ids
    ]
    assert any(e.cannot_one_agent for e in marked_entries)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_cannot_one_agent is not None
    launcher.assert_not_called()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_cannot_one_agent is None
    assert launcher.call_count == 2
