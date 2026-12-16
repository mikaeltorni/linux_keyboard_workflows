"""Tests for opening and driving the § notes overlay through the EventRouter."""

from unittest.mock import MagicMock
import pytest
from datetime import datetime, timedelta, timezone
import json
import subprocess
import threading

from evdev import InputEvent, ecodes

import src.hotkey.event_router as event_router
from src.code_review.controller import CodeReviewController
from src.hotkey.event_router import EventRouter, _format_history_timestamp
from src.hotkey.focused_transfer_launcher import FocusedPromptHistoryLauncher
from src.hotkey.notes_mode import BRAIN_DUMP_OVERLAY_COLOR, TODO_QUICK_OVERLAY_COLOR
from src.hotkey.sequence_tracker import HotkeySequenceTracker
from src.hotkey_binding import HotkeyBinding
from src.interceptor import HotkeyInterceptor
from src.notes.document_lock import document_lock
from src.notes.notes_store import NotesStore
from src.overlay.notes_display import (
    HISTORY_FINISH_ROW_MARKER,
    HISTORY_FINISH_TEXT_COLOR,
    HISTORY_TIMESTAMP_FG_MARKER,
    HISTORY_TIMESTAMP_FG_END,
    HISTORY_TIMESTAMP_TEXT_COLOR,
    HISTORY_USER_ROW_MARKER,
    PROMPT_HISTORY_COUNTER_ROW_MARKER,
    format_notes_overlay_text,
    notes_overlay_markup,
    split_history_timestamp_suffix,
)

SECTION = ecodes.KEY_GRAVE
CHAR_MAP = {
    ecodes.KEY_K: "k",
    ecodes.KEY_H: "h",
    ecodes.KEY_I: "i",
}


class _RecordingOverlay:
    """Minimal overlay double for router-level color/text assertions."""

    def __init__(self):
        self.calls = []

    def show(self, initial_text="", centered=False):
        self.calls.append(("show", initial_text, centered))

    def update(self, text):
        self.calls.append(("update", text))

    def hide(self):
        self.calls.append(("hide",))

    def set_color(self, color):
        self.calls.append(("set_color", color))

    def set_center_at(self, x, y):
        self.calls.append(("set_center_at", x, y))

    def last_update(self):
        for call in reversed(self.calls):
            if call[0] == "update":
                return call[1]
        return None


def _router_with_chars(tmp_path, char_map, notes=(), bindings=None):
    """Build a router whose translator maps the given keycode->char map."""
    router, store = _router(tmp_path, notes=notes, bindings=bindings)
    router.translator.keycode_to_char.side_effect = char_map.get
    router.translator.keycode_to_shifted_char.side_effect = lambda code: None
    return router, store


def _event(code, value):
    event = MagicMock()
    event.type = ecodes.EV_KEY
    event.code = code
    event.value = value
    return event


def _wheel_event(value):
    event = MagicMock()
    event.type = ecodes.EV_REL
    event.code = ecodes.REL_WHEEL
    event.value = value
    return event


def _button_event(code, value):
    """A mouse button press/release (BTN_* range, EV_KEY type)."""
    event = MagicMock()
    event.type = ecodes.EV_KEY
    event.code = code
    event.value = value
    return event


def _router(
    tmp_path,
    notes=(),
    history=(),
    done=(),
    with_done_store=True,
    bindings=None,
    overlay=None,
):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    for note in notes:
        store.add(note)
    history_store = NotesStore(path=path, collection="used_notes", max_entries=200)
    for note in history:
        history_store.add(note)
    done_store = None
    if with_done_store:
        done_store = NotesStore(path=path, collection="done_notes", max_entries=200)
        for note in done:
            done_store.add(note)
    in_progress_store = NotesStore(path=path, collection="in_progress_notes")
    translator = MagicMock()
    translator.keycode_to_char.side_effect = lambda code: CHAR_MAP.get(code)
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    router = EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=bindings or [],
        translator=translator,
        overlay=overlay,
        notes_store=store,
        notes_in_progress_store=in_progress_store,
        notes_history_store=history_store,
        notes_done_store=done_store,
        codex_tmux_provider=lambda: "",
    )
    # The real FocusProbe may report "no editable field focused" in the test
    # environment, which would block pastes; these tests exercise routing, not
    # the guard, so neutralize it here (guard behavior is covered in
    # tests/test_notes_mode.py).
    router._notes.focus_probe = None
    return router, store


@pytest.mark.parametrize("direction", [ecodes.KEY_DOWN, ecodes.KEY_UP])
def test_browse_arrow_release_discards_queued_repeats(tmp_path, monkeypatch, direction):
    """Exercise a held arrow through evdev dispatch with a queued release.

    Parameters: tmp_path - temporary notes directory; monkeypatch - test patches;
        direction - the held vertical arrow.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} direction={direction}")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    passthrough_flag = tmp_path / "keyboard_passthrough"
    monkeypatch.setattr("src.keyboard_passthrough._PASSTHROUGH_FLAG", passthrough_flag)
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    for index in range(20):
        store.add(f"note {index}")
    overlay = _RecordingOverlay()
    tracker = HotkeySequenceTracker(
        [SECTION], [], [], MagicMock(), overlay=overlay, notes_store=store
    )
    interceptor = HotkeyInterceptor(
        MagicMock(), MagicMock(), MagicMock(), MagicMock(), tracker, MagicMock(), MagicMock()
    )
    # Open at the corresponding end of the list. A desktop Shift press must
    # still be released through the relay after the overlay has opened.
    for key, value in [
        (ecodes.KEY_LEFTSHIFT, 1), (SECTION, 1), (direction, 1), (direction, 0)
    ]:
        interceptor._handle_keyboard_event(MagicMock(), _event(key, value))
    initial = tracker._router._notes.cursor
    now = 1_800_000_000
    keyboard = MagicMock(fd=31)
    keyboard.read.side_effect = [
        [InputEvent(now, 0, ecodes.EV_KEY, ecodes.KEY_LEFTSHIFT, 0),
         InputEvent(now, 0, ecodes.EV_KEY, direction, 1)],
        [InputEvent(now, 0, ecodes.EV_KEY, direction, 2)],
        [InputEvent(now - 1, 0, ecodes.EV_KEY, direction, 2)] * 5,
        [InputEvent(now, 0, ecodes.EV_KEY, direction, 2)] * 4
        + [InputEvent(now, 0, ecodes.EV_KEY, direction, 0),
           InputEvent(now, 0, ecodes.EV_KEY, direction, 1),
           InputEvent(now, 0, ecodes.EV_KEY, direction, 0)],
    ]
    monkeypatch.setattr("src.interceptor.time.time", lambda: now)
    select_ready = MagicMock(side_effect=[([31], [], [])] * 4 + [([], [], [])])
    monkeypatch.setattr("src.interceptor.select.select", select_ready)
    relay = MagicMock()
    interceptor._event_loop([keyboard], relay)

    relay.write.assert_called_once_with(ecodes.EV_KEY, ecodes.KEY_LEFTSHIFT, 0)
    step = 1 if direction == ecodes.KEY_DOWN else -1
    assert tracker._router._notes.cursor == initial + 3 * step
    assert sum(call[0] == "update" for call in overlay.calls) == 4

    # An external dialog owns the same events while keyboard passthrough is set.
    passthrough_flag.touch()
    keyboard.read.side_effect = [[
        InputEvent(now - 2, 0, ecodes.EV_KEY, direction, 1),
        InputEvent(now - 1, 0, ecodes.EV_KEY, direction, 2),
        InputEvent(now, 0, ecodes.EV_KEY, direction, 0),
    ]]
    select_ready.side_effect = [([31], [], []), ([], [], [])]
    relay.reset_mock()
    interceptor._event_loop([keyboard], relay)
    assert [call.args for call in relay.write.call_args_list] == [
        (ecodes.EV_KEY, direction, 1),
        (ecodes.EV_KEY, direction, 2),
        (ecodes.EV_KEY, direction, 0),
    ]
    assert tracker._router._notes.cursor == initial + 3 * step
    print(None)


@pytest.mark.parametrize(("visibility", "allowed"), [("PUBLIC", False), ("PRIVATE", True)])
def test_browse_opens_and_releases_shift_during_slow_github_probe(
    tmp_path, monkeypatch, visibility, allowed
):
    """Keep evdev forwarding when browse loads a cold vibe project permission.

    Parameters: tmp_path - isolated runtime and project; monkeypatch - I/O doubles;
        visibility - classification from the slow probe; allowed - effective vibe flag.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} visibility={visibility} allowed={allowed}")
    from src.notes import vibe_auto_push

    router, store = _router(tmp_path, notes=["Check the keyboard"])
    project = store.add_project("Demo", (30, 60, 90))
    repo = str(tmp_path / "demo")
    store.set_project_path(project.id, repo)
    with monkeypatch.context() as setup:
        setup.setattr(vibe_auto_push, "public_vibe_blocked", lambda path: False)
        assert store.set_project_vibe(project.id, True).vibe
    probe_entered = threading.Event()
    probe_release = threading.Event()
    loop_returned = threading.Event()
    probe_threads = []

    def blocked_target(repo_path):
        """Hold the GitHub classification response until the test releases it.

        Parameters: repo_path - checkout whose remote is being checked.
        Returns: a GitHub destination and its visibility.
        """
        print(f"repo_path={repo_path}")
        probe_threads.append(threading.current_thread())
        probe_entered.set()
        assert probe_release.wait(5)
        result = ("acme/demo", visibility)
        print(result)
        return result

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(vibe_auto_push, "read_repo_target", blocked_target)
    monkeypatch.setattr(vibe_auto_push, "read_public_consent_slug", lambda path: None)
    tracker = HotkeySequenceTracker([SECTION], [], [], MagicMock())
    tracker._router = router
    interceptor = HotkeyInterceptor(
        MagicMock(), MagicMock(), MagicMock(), MagicMock(), tracker, MagicMock(), MagicMock()
    )
    keyboard = MagicMock(fd=31)
    keyboard.read.return_value = [
        InputEvent(0, 0, ecodes.EV_KEY, code, value)
        for code, value in [
            (ecodes.KEY_LEFTSHIFT, 1), (SECTION, 1), (ecodes.KEY_DOWN, 1),
            (ecodes.KEY_LEFTSHIFT, 0),
        ]
    ]
    monkeypatch.setattr("src.interceptor.select.select", MagicMock(side_effect=[
        ([31], [], []), ([], [], []),
    ]))
    relay = MagicMock()

    def forward_batch():
        """Run the actual input loop with a mocked physical device and relay.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        interceptor._event_loop([keyboard], relay)
        loop_returned.set()
        print(None)

    loop = threading.Thread(target=forward_batch, daemon=True)
    loop.start()
    try:
        assert probe_entered.wait(2)
        assert loop_returned.wait(0.5), "browsing waited for GitHub on the input thread"
        assert router.in_notes_mode
        assert [call.args for call in relay.write.call_args_list] == [
            (ecodes.EV_KEY, ecodes.KEY_LEFTSHIFT, 1),
            (ecodes.EV_KEY, ecodes.KEY_LEFTSHIFT, 0),
        ]
    finally:
        probe_release.set()
        loop.join(timeout=2)
    assert len(probe_threads) == 1
    probe_threads[0].join(timeout=2)
    assert not probe_threads[0].is_alive()
    # Reopen through evdev to read the worker's result, without running a new probe.
    router.reset_after_input_loss(reason="next browse")
    keyboard.read.return_value = [
        InputEvent(0, 0, ecodes.EV_KEY, SECTION, 1),
        InputEvent(0, 0, ecodes.EV_KEY, ecodes.KEY_DOWN, 1),
    ]
    monkeypatch.setattr("src.interceptor.select.select", MagicMock(side_effect=[
        ([31], [], []), ([], [], []),
    ]))
    interceptor._event_loop([keyboard], relay)
    assert router._notes._projects[0].vibe is allowed
    assert len(probe_threads) == 1
    print(None)


def test_section_then_down_opens_notes(tmp_path):
    router, _ = _router(tmp_path, notes=["a", "b"])
    router.route(_event(SECTION, 1))
    forward, binding, flush = router.route(_event(ecodes.KEY_DOWN, 1))
    assert (forward, binding, flush) == (False, None, None)
    assert router.in_notes_mode is True


@pytest.mark.parametrize(
    ("key", "workspace"),
    [(ecodes.KEY_1, 1), (ecodes.KEY_8, 8), (ecodes.KEY_0, 10)],
)
def test_project_menu_right_control_digit_sets_highlighted_workspace(
    tmp_path, key, workspace
):
    """Set the highlighted project's workspace through physical key events.

    Parameters: tmp_path - isolated notes directory; key - number-row keycode;
        workspace - expected one-based workspace.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} key={key} workspace={workspace}")
    overlay = _RecordingOverlay()
    router, store = _router(tmp_path, notes=["task"], overlay=overlay)
    for slot in range(1, 11):
        store.add_project(f"project-{slot:02}", (10, 20, 30))
    highlighted = store.read_projects()[1]

    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_event(ecodes.KEY_P, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert router._notes.mode == "project"
    router.route(_event(ecodes.KEY_RIGHTCTRL, 1))
    assert router.route(_event(key, 1)) == (False, None, None)
    router.route(_event(key, 0))
    router.route(_event(ecodes.KEY_RIGHTCTRL, 0))

    assert router._notes.mode == "project"
    reopened = NotesStore(tmp_path / "notes.json")
    assert {
        project.id: project.workspace
        for project in reopened.read_projects()
        if project.workspace is not None
    } == {highlighted.id: workspace}
    assert reopened.read_entries_sorted()[0].project is None
    assert any(
        highlighted.name in line and f"W{workspace}" in line
        for line in overlay.last_update().splitlines()
    )
    print(None)


def test_section_then_f1_opens_help_without_opening_notes_first(tmp_path):
    """Open terminal help without activating the Notes menu.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    import time
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, notes=["a"], overlay=overlay)

    router.route(_event(SECTION, 1))
    decision = router.route(_event(ecodes.KEY_F1, 1))

    assert decision == (False, None, None)
    assert router.in_section_help_mode is True
    assert router.in_notes_mode is False
    deadline = time.monotonic() + 5
    while router._async_section_help._running and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not router._async_section_help._running
    assert "TERMINAL HOTKEYS" in overlay.last_update()
    assert "F4" in overlay.last_update()
    assert "NOTES HOTKEYS" not in overlay.last_update()

    close_decision = router.route(_event(ecodes.KEY_ESC, 1))
    assert close_decision == (False, None, None)
    assert router.in_section_help_mode is False
    assert router.in_notes_mode is False
    print(None)


def test_terminal_help_routes_paging_and_backspace(tmp_path):
    """Page terminal help and close it using the public event router.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    router, _ = _router(tmp_path, overlay=_RecordingOverlay())
    router._queue_section_help_update = MagicMock()
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_F1, 1))
    assert router.in_section_help_mode
    router.route(_event(ecodes.KEY_RIGHT, 1))
    assert router._section_help_page == 1
    router.route(_event(ecodes.KEY_LEFT, 1))
    assert router._section_help_page == 0
    router.route(_event(ecodes.KEY_BACKSPACE, 1))
    assert not router.in_section_help_mode
    print(None)


def test_f9_opens_codex_instance_picker(tmp_path):
    """Bare F9 opens the Codex login picker, not a sequence."""
    router, _ = _router(tmp_path, notes=["a"])
    router._codex_tmux_provider = lambda: "acc-codex0"
    forward, binding, flush = router.route(_event(ecodes.KEY_F9, 1))
    assert (forward, binding, flush) == (False, None, None)
    assert router.in_notes_mode is True
    assert router._notes.mode == "codex_instance"
    assert router._notes._codex_instance_picker["tmux_name"] == "acc-codex0"


def test_old_section_cx_chords_no_longer_open_the_picker(tmp_path):
    """§+¨ and §+å flushed to sequences when the picker moved to bare F9."""
    router, _ = _router(tmp_path, notes=["a"])
    for code in (ecodes.KEY_RIGHTBRACE, ecodes.KEY_LEFTBRACE):
        router.route(_event(SECTION, 1))
        forward, binding, flush = router.route(_event(code, 1))
        assert (forward, binding) == (False, None)
        assert flush == [code]
        assert router._notes.mode != "codex_instance"
        assert router._notes._codex_instance_picker is None


def test_codex_picker_renders_rows_after_notes_close_and_reopen(tmp_path):
    """A prior Notes close must not discard the CX picker's visible updates."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, notes=["temporary test note"], overlay=overlay)
    router._notes.overlay._active = lambda: False
    router._codex_tmux_provider = lambda: "acc-codex-focused"
    router._notes._codex_instance_rows = lambda: [
        {"id": 1, "remaining": "54·36", "selected": True},
        {"id": 2, "remaining": "90·83", "selected": False},
    ]
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_event(ecodes.KEY_ESC, 1))
    assert router.in_notes_mode is False

    # Repeated picker opens must work too: closing it uses the same suppression.
    for _ in range(2):
        overlay.calls.clear()
        router.route(_event(ecodes.KEY_F9, 1))
        text = overlay.last_update()
        assert text is not None, "CX rows were suppressed after closing Notes"
        assert "acc-codex-focused" in text
        assert "▶ CX1" in text and "CX2" in text
        assert "54·36" in text and "90·83" in text
        router.route(_event(ecodes.KEY_DOWN, 1))
        assert "▶ CX2" in overlay.last_update()
        router.route(_event(ecodes.KEY_ESC, 1))
        assert router.in_notes_mode is False


def test_bare_rightbrace_is_forwarded_without_opening_picker(tmp_path):
    """The ¨ key remains inert unless the user pressed § first."""
    router, _ = _router(tmp_path, notes=["a"])
    router._codex_tmux_provider = lambda: pytest.fail(
        "bare ¨ must not inspect the focused tmux client"
    )
    forward, binding, flush = router.route(_event(ecodes.KEY_RIGHTBRACE, 1))
    assert (forward, binding, flush) == (True, None, None)
    assert router.in_notes_mode is False
    assert router._notes._codex_instance_picker is None


def test_failed_codex_switch_keeps_picker_and_displays_error(tmp_path):
    """A rejected retarget is visible and does not masquerade as success."""
    from types import SimpleNamespace

    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._notes.overlay._active = lambda: False
    router._codex_tmux_provider = lambda: "acc-codex-test"
    router._notes._codex_instance_rows = lambda: [{"id": 2, "remaining": "90·83"}]
    router._notes._codex_retarget_run = lambda *a, **k: SimpleNamespace(
        returncode=2, stdout="", stderr="acc ca instance: conversation is missing"
    )
    router.route(_event(ecodes.KEY_F9, 1))
    router.route(_event(ecodes.KEY_ENTER, 1))
    assert router.in_notes_mode
    assert router._notes.mode == "codex_instance"
    assert "Switch failed" in overlay.last_update()
    assert "conversation is missing" in overlay.last_update()
    assert "CX2" in overlay.last_update()


def test_bare_aring_key_does_not_open_codex_instance_picker(tmp_path):
    """Ordinary å typing must not open the picker."""
    router, _ = _router(tmp_path, notes=["a"])
    forward, binding, flush = router.route(_event(ecodes.KEY_LEFTBRACE, 1))
    assert forward is True
    assert router.in_notes_mode is False


def test_f8_routes_goal_refinement_without_any_modifier_state(tmp_path):
    """The physical F8 event opens Goal refinement without touching R routing."""
    router, _ = _router(tmp_path, notes=["make auth better"])
    queued = []
    router._notes._goal_refinement_thread_runner = queued.append
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))

    decision = router.route(_event(ecodes.KEY_F8, 1))

    assert decision == (False, None, None)
    assert router._notes.mode == "goal_refinement"
    assert len(queued) == 1


def test_section_then_right_opens_worktree_review_without_blocking_router(tmp_path):
    review = MagicMock()
    review.active = False

    def open_review(*args, **kwargs):
        review.active = True
        return False, None, None

    review.open.side_effect = open_review
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    router.route(_event(SECTION, 1))
    # Plain Right opens the review without forcing vibe-mode override.
    decision = router.route(_event(ecodes.KEY_RIGHT, 1))

    assert decision == (False, None, None)
    assert router.in_review_mode is True
    review.open.assert_called_once_with(force=False)


def test_review_routes_arrows_with_modifiers_and_forwards_seen_releases(tmp_path):
    review = MagicMock(active=True)
    review.handle_key.return_value = (False, None, None)
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    # Alt was pressed into the desktop before review opened, so its release
    # must still reach the OS after Alt+Down switches review sessions.
    router._modifiers.forwarded_down.add(ecodes.KEY_LEFTALT)
    router.route(_event(ecodes.KEY_LEFTALT, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    release = router.route(_event(ecodes.KEY_LEFTALT, 0))

    review.handle_key.assert_called_with(
        ecodes.KEY_DOWN,
        shift_down=False,
        ctrl_down=False,
        alt_down=True,
    )
    assert release == (True, None, None)


def test_review_right_autorepeat_cannot_advance_or_accept(tmp_path):
    review = MagicMock(active=True)
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    decision = router.route(_event(ecodes.KEY_RIGHT, 2))

    assert decision == (False, None, None)
    review.handle_key.assert_not_called()


def test_review_arrow_and_page_autorepeat_reaches_navigation(tmp_path):
    review = MagicMock(active=True)
    review.handle_key.return_value = (False, None, None)
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    router.route(_event(ecodes.KEY_DOWN, 2))
    router.route(_event(ecodes.KEY_PAGEDOWN, 2))

    assert review.handle_key.call_count == 2
    review.handle_key.assert_any_call(
        ecodes.KEY_DOWN,
        shift_down=False,
        ctrl_down=False,
        alt_down=False,
    )
    review.handle_key.assert_any_call(
        ecodes.KEY_PAGEDOWN,
        shift_down=False,
        ctrl_down=False,
        alt_down=False,
    )


def _tag_note_with_repo_project(store, text, repo_path):
    """Tag the note whose text is ``text`` with a project pointing at a repo.

    The send flow's repo gate only promotes notes that resolve to a real
    project path, so tests that want the promotion path must set one up.

    Args:
        store: The ``current_notes`` store holding the note.
        text: Exact note text to tag.
        repo_path: Filesystem path stored on the project.

    Returns:
        The stable id of the tagged note.
    """
    project = store.add_project("proj", (10, 20, 30))
    store.set_project_path(project.id, str(repo_path))
    entry = next(item for item in store.read_entries_sorted() if item.text == text)
    store.set_project_by_id(entry.id, project.id)
    return entry.id


def test_section_then_enter_untagged_note_neither_pastes_nor_promotes(tmp_path):
    """Enter no longer pastes, and the repo gate holds the note in place.

    Enter used to return a ``paste_command`` binding; it now starts the
    send-to-agent flow instead. An untagged note must not leave the todo
    collection while the user is still being asked to tag a project, so the
    key is swallowed, nothing is promoted, and the overlay stays open.
    """
    router, store = _router(tmp_path, notes=["a", "b"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))  # cursor on "b" (newest)
    forward, binding, flush = router.route(_event(ecodes.KEY_ENTER, 1))
    assert forward is False and flush is None
    assert binding is None
    assert store.read_newest_first() == ["b", "a"]
    assert router._notes.in_progress_store.read_newest_first() == []
    assert router.in_notes_mode is True


def test_section_then_enter_promotes_repo_tagged_note_to_in_progress(tmp_path):
    """A note whose project resolves to a repo is promoted and opens the menu."""
    router, store = _router(tmp_path, notes=["a", "b"])
    _tag_note_with_repo_project(store, "b", tmp_path)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))  # cursor on "b" (newest)
    forward, binding, flush = router.route(_event(ecodes.KEY_ENTER, 1))
    assert forward is False and flush is None
    assert binding is None
    assert store.read_newest_first() == ["a"]
    assert router._notes.in_progress_store.read_newest_first() == ["b"]
    assert router._notes.mode == "agent"
    assert router.in_notes_mode is True


def test_alt_enter_while_editing_todo_just_saves_and_stops_editing(tmp_path):
    """Alt+Enter no longer sends while editing: it saves the text and exits edit.

    F2 now edits the note's text in place inside the list; Enter/Esc (with or
    without Alt) only stop editing, so the note stays a todo and sending is the
    normal list Enter afterwards.
    """
    router, store = _router(tmp_path, notes=["task"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_event(ecodes.KEY_F2, 1))
    assert router._notes.mode == "text_edit"
    router.route(_event(ecodes.KEY_LEFTALT, 1))

    decision = router.route(_event(ecodes.KEY_ENTER, 1))

    assert decision == (False, None, None)
    # Saved and back to browsing; the note is still an unpromoted todo.
    assert router._notes.mode == "view"
    assert store.read_newest_first() == ["task"]
    assert router._notes.in_progress_store.read_newest_first() == []
    assert router.in_notes_mode is True


def test_ctrl_alt_enter_on_in_progress_reaches_chat_handoff(tmp_path):
    """The physical Ctrl+Alt+Enter chord reaches only the chat-handoff path."""
    router, _store = _router(tmp_path, notes=["task"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_event(ecodes.KEY_RIGHT, 1))
    router._notes._handoff_chat_to_agent = MagicMock(
        return_value=(False, None, None)
    )
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    router.route(_event(ecodes.KEY_LEFTALT, 1))

    decision = router.route(_event(ecodes.KEY_ENTER, 1))

    assert decision == (False, None, None)
    router._notes._handoff_chat_to_agent.assert_called_once_with(0)


def test_section_then_left_composes_and_saves(tmp_path):
    router, store = _router(tmp_path)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_LEFT, 1))
    assert router.in_notes_mode is True
    router.route(_event(ecodes.KEY_H, 1))
    router.route(_event(ecodes.KEY_I, 1))
    router.route(_event(ecodes.KEY_ENTER, 1))
    assert store.read_newest_first() == ["hi"]
    assert router.in_notes_mode is False


def test_section_ctrl_left_opens_todo_quick_compose(tmp_path):
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    forward, binding, flush = router.route(_event(ecodes.KEY_LEFT, 1))
    assert (forward, binding, flush) == (False, None, None)
    assert router.in_notes_mode is True
    assert router._notes.mode == "compose"
    assert router._notes._todo_quick is True
    assert ("set_color", TODO_QUICK_OVERLAY_COLOR) in overlay.calls
    assert "add straight to the In Progress list" in overlay.last_update()


def test_section_ctrl_left_mid_sequence_opens_todo_quick_compose(tmp_path):
    binding = HotkeyBinding(sequence="kd", action="type_command", description="x", command="x")
    router, store = _router(tmp_path, bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    router.route(_event(ecodes.KEY_LEFT, 1))
    assert router.in_notes_mode is True
    assert router._notes._todo_quick is True
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    router.route(_event(ecodes.KEY_H, 1))
    router.route(_event(ecodes.KEY_I, 1))
    router.route(_event(ecodes.KEY_ENTER, 1))
    assert router._notes.in_progress_store.read_newest_first() == ["hi"]
    assert store.read_newest_first() == []


def test_router_passes_plain_arrows_to_compose_deadline_popup(tmp_path):
    router, store = _router(tmp_path)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_LEFT, 1))
    router.route(_event(ecodes.KEY_H, 1))
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    router.route(_event(ecodes.KEY_T, 1))
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    initial = router._notes._deadline_value

    router.route(_event(ecodes.KEY_UP, 1))
    router.route(_event(ecodes.KEY_ENTER, 1))
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    router.route(_event(ecodes.KEY_N, 1))
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    router.route(_event(ecodes.KEY_ENTER, 1))

    assert store.read_entries_sorted()[0].deadline is not None
    assert store.read_entries_sorted()[0].deadline_datetime() != initial
    assert store.read_entries_sorted()[0].notify is False


def test_arrow_without_section_is_not_captured(tmp_path):
    router, _ = _router(tmp_path, notes=["a"])
    # No § prefix: a bare Down arrow must forward normally, not open notes.
    forward, binding, flush = router.route(_event(ecodes.KEY_DOWN, 1))
    assert forward is True
    assert router.in_notes_mode is False


def test_arrow_after_a_sequence_char_navigates_suggestions_not_notes(tmp_path):
    # A "kd" binding keeps the capture active after "k" (prefix match), so the
    # subsequent Down arrives mid-sequence with a non-empty buffer.
    binding = HotkeyBinding(sequence="kd", action="type_command", description="x", command="x")
    router, _ = _router(tmp_path, notes=["a"], bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))  # buffer now "k", still capturing
    # Buffer is non-empty, so Down highlights the live suggestion list rather
    # than opening the notes browse menu or flushing the sequence.
    forward, binding_out, flush = router.route(_event(ecodes.KEY_DOWN, 1))
    assert router.in_notes_mode is False
    assert (forward, binding_out, flush) == (False, None, None)


def test_right_after_a_sequence_char_selects_the_highlighted_suggestion(tmp_path):
    # §k narrows to the single "kd" binding; Right executes it without the user
    # having to type the final "d".
    binding = HotkeyBinding(sequence="kd", action="type_command", description="x", command="x")
    router, _ = _router(tmp_path, notes=["a"], bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))  # buffer "k", suggestion list shows "kd"
    forward, binding_out, flush = router.route(_event(ecodes.KEY_RIGHT, 1))
    assert forward is False and flush is None
    assert binding_out is binding


def test_left_after_a_sequence_char_opens_note_compose(tmp_path):
    # Left has no role while narrowing a sequence, so it starts a new note.
    binding = HotkeyBinding(sequence="kd", action="type_command", description="x", command="x")
    router, store = _router(tmp_path, bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))  # buffer "k"
    router.route(_event(ecodes.KEY_LEFT, 1))
    assert router.in_notes_mode is True
    router.route(_event(ecodes.KEY_H, 1))
    router.route(_event(ecodes.KEY_I, 1))
    router.route(_event(ecodes.KEY_ENTER, 1))
    assert store.read_newest_first() == ["hi"]


def test_delete_archives_note_through_router(tmp_path):
    router, store = _router(tmp_path, notes=["a", "b"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_event(ecodes.KEY_DELETE, 1))
    assert store.read_newest_first() == ["a"]
    assert router._notes.history_store.read_newest_first() == ["b"]


def test_shift_delete_through_router_arms_confirmation(tmp_path):
    router, store = _router(tmp_path, notes=["a", "b"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_event(ecodes.KEY_LEFTSHIFT, 1))
    router.route(_event(ecodes.KEY_DELETE, 1))
    assert store.read_newest_first() == ["b", "a"]
    assert router._notes.history_store.read_newest_first() == []
    assert router._notes._pending_delete is not None


def test_pagedown_opens_used_archive_not_done_through_router(tmp_path):
    router, _ = _router(
        tmp_path, notes=["a"], history=["archived"], done=["finished"]
    )
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_event(ecodes.KEY_HOME, 1))
    assert router._notes.list_kind == "done"
    router.route(_event(ecodes.KEY_PAGEDOWN, 1))
    assert router._notes.list_kind == "history"
    assert router._notes.history_store.read_newest_first() == ["archived"]


def test_section_then_wheel_down_opens_notes_at_top(tmp_path):
    router, _ = _router(tmp_path, notes=["old", "new"])
    router.route(_event(SECTION, 1))
    forward, binding, flush = router.route(_wheel_event(-1))
    assert (forward, binding, flush) == (False, None, None)
    assert router.in_notes_mode is True
    assert router._notes.cursor == 0


def test_section_then_wheel_up_opens_notes_at_bottom(tmp_path):
    router, _ = _router(tmp_path, notes=["old", "mid", "new"])
    router.route(_event(SECTION, 1))
    router.route(_wheel_event(1))
    assert router.in_notes_mode is True
    assert router._notes.cursor == 2


def test_wheel_moves_selection_like_arrows_in_open_list(tmp_path):
    router, _ = _router(tmp_path, notes=["a", "b", "c"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_wheel_event(-1))
    assert router._notes.cursor == 1
    router.route(_wheel_event(1))
    assert router._notes.cursor == 0


def test_wheel_up_at_top_wraps_to_bottom(tmp_path):
    router, _ = _router(tmp_path, notes=["a", "b", "c"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert router._notes.cursor == 0
    router.route(_wheel_event(1))
    assert router._notes.cursor == 2


def test_wheel_down_at_bottom_wraps_to_top(tmp_path):
    router, _ = _router(tmp_path, notes=["a", "b", "c"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_UP, 1))
    assert router._notes.cursor == 2
    router.route(_wheel_event(-1))
    assert router._notes.cursor == 0


def test_wheel_without_section_forwards(tmp_path):
    router, _ = _router(tmp_path, notes=["a"])
    forward, binding, flush = router.route(_wheel_event(1))
    assert forward is True
    assert router.in_notes_mode is False


def test_wheel_forwards_in_compose_mode(tmp_path):
    router, _ = _router(tmp_path)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_LEFT, 1))
    assert router.in_notes_mode is True
    assert router._notes.mode == "compose"
    forward, binding, flush = router.route(_wheel_event(1))
    assert forward is True
    assert binding is None and flush is None


def test_wheel_mid_sequence_scrolls_suggestions(tmp_path):
    # After typing "k" the capture buffer is non-empty, so a wheel step must
    # scroll the live suggestion list (swallowing the step) rather than being
    # forwarded to the focused app.
    binding = HotkeyBinding(sequence="kd", action="type_command", description="x", command="x")
    router, _ = _router(tmp_path, notes=["a"], bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))
    forward, binding_out, flush = router.route(_wheel_event(1))
    assert (forward, binding_out, flush) == (False, None, None)
    assert router.in_notes_mode is False
    # A wheel-up step without an arrow press must also scroll, not open notes.
    router2, _ = _router(tmp_path, notes=["a"], bindings=[binding])
    router2.route(_event(SECTION, 1))
    router2.route(_event(ecodes.KEY_K, 1))
    fwd2, _, _ = router2.route(_wheel_event(-1))
    assert fwd2 is False


def test_wheel_after_prefix_highlight_moves_like_arrows(tmp_path):
    # §c opens the suggestion list for every c* binding; wheel-down/up should
    # move the highlight the same way Down/Up arrows do.
    c_bindings = [
        HotkeyBinding(sequence="cm", action="type_command", description="cm", command="cm"),
        HotkeyBinding(sequence="cat", action="type_command", description="cat", command="cat"),
        HotkeyBinding(sequence="casb", action="type_command", description="casb", command="casb"),
    ]
    char_map = {
        ecodes.KEY_C: "c",
        ecodes.KEY_M: "m",
        ecodes.KEY_A: "a",
        ecodes.KEY_T: "t",
        ecodes.KEY_S: "s",
        ecodes.KEY_B: "b",
    }
    router, _ = _router_with_chars(tmp_path, char_map, notes=["a"], bindings=c_bindings)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_C, 1))
    assert router._context.buffer == "c"
    assert router._context.selection == 0
    forward, _, _ = router.route(_wheel_event(-1))  # down -> row 1
    assert (forward, router._context.selection) == (False, 1)
    forward, _, _ = router.route(_wheel_event(-1))  # down -> row 2
    assert (forward, router._context.selection) == (False, 2)
    forward, _, _ = router.route(_wheel_event(1))  # up -> back to row 1
    assert (forward, router._context.selection) == (False, 1)


def test_wheel_after_prefix_wraps_around_ends(tmp_path):
    c_bindings = [
        HotkeyBinding(sequence="cm", action="type_command", description="cm", command="cm"),
        HotkeyBinding(sequence="cat", action="type_command", description="cat", command="cat"),
    ]
    char_map = {
        ecodes.KEY_C: "c",
        ecodes.KEY_M: "m",
        ecodes.KEY_A: "a",
        ecodes.KEY_T: "t",
    }
    router, _ = _router_with_chars(tmp_path, char_map, notes=["a"], bindings=c_bindings)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_C, 1))
    # At top (row 0), wheel-up wraps to the bottom row.
    forward, _, _ = router.route(_wheel_event(1))
    assert (forward, router._context.selection) == (False, 1)


def test_wheel_after_prefix_opens_notes_only_with_empty_buffer(tmp_path):
    # With a non-empty buffer the wheel scrolls suggestions, never notes.
    char_map = {ecodes.KEY_C: "c", ecodes.KEY_M: "m"}
    binding = HotkeyBinding(sequence="cm", action="type_command", description="x", command="x")
    router, _ = _router_with_chars(tmp_path, char_map, notes=["a"], bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_C, 1))
    router.route(_wheel_event(-1))
    assert router.in_notes_mode is False
    # With an empty buffer (bare §) the wheel still opens notes.
    router2, _ = _router(tmp_path, notes=["a", "b"])
    router2.route(_event(SECTION, 1))
    router2.route(_wheel_event(-1))
    assert router2.in_notes_mode is True


def test_notes_disabled_without_store(tmp_path):
    translator = MagicMock()
    translator.keycode_to_char.side_effect = lambda code: None
    router = EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=[],
        translator=translator,
    )
    router.route(_event(SECTION, 1))
    forward, binding, flush = router.route(_event(ecodes.KEY_DOWN, 1))
    # With no store, §+Down is just a charless capture key -> flush, no notes.
    assert router.in_notes_mode is False
    assert flush is not None


def test_mouse_button_forwards_while_notes_browse_open(tmp_path):
    router, _ = _router(tmp_path, notes=["a", "b"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert router.in_notes_mode is True
    # A left-click press/release must reach the desktop, not be swallowed by the
    # browse list handler while the overlay is open.
    forward, binding, flush = router.route(_button_event(ecodes.BTN_LEFT, 1))
    assert (forward, binding, flush) == (True, None, None)
    forward, binding, flush = router.route(_button_event(ecodes.BTN_LEFT, 0))
    assert (forward, binding, flush) == (True, None, None)


def test_mouse_button_forwards_while_notes_compose_open(tmp_path):
    router, _ = _router(tmp_path)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_LEFT, 1))
    assert router.in_notes_mode is True
    assert router._notes.mode == "compose"
    forward, binding, flush = router.route(_button_event(ecodes.BTN_RIGHT, 1))
    assert forward is True


def test_mouse_button_forwards_during_capture_without_overlay_nav(tmp_path):
    binding = HotkeyBinding(sequence="kd", action="type_command", description="x", command="x")
    router, _ = _router(tmp_path, bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))
    assert router._context.active is True
    forward, binding_out, flush = router.route(_button_event(ecodes.BTN_LEFT, 1))
    assert forward is True


def test_mouse_button_does_not_open_notes(tmp_path):
    router, _ = _router(tmp_path, notes=["a"])
    # A click with no § prefix must forward and must NOT start notes mode.
    forward, binding, flush = router.route(_button_event(ecodes.BTN_LEFT, 1))
    assert forward is True
    assert router.in_notes_mode is False


def test_external_edit_suspends_notes_and_forwards_mouse(tmp_path):
    """Ctrl+Shift+E must hide the browse UI and release pointer/keyboard capture."""
    import threading
    import time

    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, notes=["edit me"], overlay=overlay)
    started = threading.Event()

    def editor(note_id, text, logger=None):
        started.set()
        time.sleep(0.3)
        return text

    router._notes._external_editor = editor
    router._notes.set_external_edit_wakeup(router._notes.drain_external_edit_completion)

    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert router.in_notes_mode is True
    # External edit lives on Ctrl+Shift+E; plain Ctrl+E is reserved for event
    # removal (see notes_mode._handle_browse_key ctrl_e dispatch).
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    router.route(_event(ecodes.KEY_LEFTSHIFT, 1))
    router.route(_event(ecodes.KEY_E, 1))
    assert started.wait(timeout=2)
    assert router._notes._external_edit_in_progress is True
    assert router.in_notes_mode is False
    assert ("hide",) in overlay.calls

    move = MagicMock()
    move.type = ecodes.EV_REL
    move.code = ecodes.REL_Y
    move.value = -3
    forward, binding, flush = router.route(move)
    assert (forward, binding, flush) == (True, None, None)

    forward, binding, flush = router.route(_button_event(ecodes.BTN_LEFT, 1))
    assert (forward, binding, flush) == (True, None, None)

    forward, binding, flush = router.route(_wheel_event(1))
    assert (forward, binding, flush) == (True, None, None)


def test_section_then_ctrl_right_forces_review_open(tmp_path):
    review = MagicMock(active=False)
    captured = {}

    def open_review(*args, **kwargs):
        captured.update(kwargs)
        review.active = True
        return False, None, None

    review.open.side_effect = open_review
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    router.route(_event(SECTION, 1))
    # Holding Ctrl overrides vibe mode and forces the review to include its sessions.
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    decision = router.route(_event(ecodes.KEY_RIGHT, 1))

    assert decision == (False, None, None)
    assert router.in_review_mode is True
    review.open.assert_called_once_with(force=True)


def test_f4_opens_title_scoped_review_when_kitty_focused(tmp_path):
    """F4 routes to open_for_title when a kitty window title is available."""
    review = MagicMock(active=False)
    review.open_for_title.return_value = (False, None, None)
    review.active = False

    def open_for_title(title):
        review.active = True
        return False, None, None

    review.open_for_title.side_effect = open_for_title
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: "Ship it - Demo - feature/x"

    decision = router.route(_event(ecodes.KEY_F4, 1))

    assert decision == (False, None, None)
    assert router.in_review_mode is True
    review.open_for_title.assert_called_once_with("Ship it - Demo - feature/x")
    review.open.assert_not_called()


def test_kp0_no_longer_opens_title_scoped_review(tmp_path):
    """Keypad 0 flushed to a sequence when the review entry moved to bare F4."""
    review = MagicMock(active=False)
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: "Ship it - Demo - feature/x"

    router.route(_event(SECTION, 1))
    decision = router.route(_event(ecodes.KEY_KP0, 1))

    assert decision == (False, None, [ecodes.KEY_KP0])
    review.open_for_title.assert_not_called()


def test_f4_forwards_without_kitty_title(tmp_path):
    """Non-kitty focus must not swallow F4 into a broken title-review path."""
    review = MagicMock(active=False)
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: None

    decision = router.route(_event(ecodes.KEY_F4, 1))

    review.open_for_title.assert_not_called()
    assert decision == (True, None, None)
    assert router.in_review_mode is False


def test_focused_review_keeps_routing_input_during_notes_lock(tmp_path):
    """Keep evdev routing live while F4 waits for the notes document.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    router, store = _router(tmp_path)
    title = "Ship it - Demo - feature/x"
    lookup_started = threading.Event()
    input_routed = threading.Event()
    shown = threading.Event()
    overlay = MagicMock()
    overlay.show.side_effect = lambda *args, **kwargs: shown.set()
    complete = MagicMock()

    def read_vibe_projects():
        """Read projects using the same real document lock as the service.

        Parameters: none.
        Returns: names of projects treated as vibe projects in this scenario.
        """
        print("parameters=none")
        lookup_started.set()
        store.read_projects()
        result = {"demo"}
        print(result)
        return result

    router._review = CodeReviewController(
        overlay=overlay,
        vibe_project_provider=read_vibe_projects,
        resolve_note_ids_for_title=lambda focused: ["note-1"] if focused == title else [],
        complete_note=complete,
    )
    router._kitty_title_provider = lambda: title
    decisions = []

    def route_keys():
        """Route the review shortcut and a complete ordinary keypress.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        for code, value in [
            (ecodes.KEY_F4, 1), (ecodes.KEY_F4, 0), (ecodes.KEY_A, 1),
            (ecodes.KEY_A, 2), (ecodes.KEY_A, 0),
        ]:
            decisions.append(router.route(_event(code, value)))
        decisions.append(router.route(_wheel_event(1)))
        input_routed.set()
        print(None)

    worker = threading.Thread(target=route_keys, daemon=True)
    try:
        with document_lock(store.path):
            worker.start()
            assert lookup_started.wait(2)
            assert input_routed.wait(0.5), "the grabbed input thread waited on the notes lock"
            assert decisions == [
                (False, None, None), (False, None, None),
                (True, None, None), (True, None, None), (True, None, None),
                (True, None, None),
            ]
            assert not shown.is_set()
        assert shown.wait(2)
        assert router.in_review_mode
        assert router._review.pending_vibe_complete == ("note-1",)
        router.route(_event(ecodes.KEY_ESC, 1))
        assert not router.in_review_mode
        complete.assert_not_called()
    finally:
        worker.join(timeout=2)
    print(None)


@pytest.mark.parametrize("cancel", ["escape", "new_section", "unplug"])
def test_cancel_pending_review_does_not_open_stale_confirmation(tmp_path, cancel):
    """Keep a cancelled review out of newer keyboard interactions.

    Parameters: tmp_path - isolated notes directory; cancel - cancellation path.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} cancel={cancel}")
    router, _ = _router(tmp_path)
    overlay = MagicMock()
    queued = []
    complete = MagicMock()

    def cancel_during_lookup():
        """Cancel after a worker begins resolving the original target.

        Parameters: none.
        Returns: the vibe project set for the superseded request.
        """
        print("parameters=none")
        if cancel == "unplug":
            router.reset_after_input_loss(reason="keyboard unplugged")
        else:
            code = SECTION if cancel == "new_section" else ecodes.KEY_ESC
            assert router.route(_event(code, 1)) == (False, None, None)
        result = {"demo"}
        print(result)
        return result

    router._review = CodeReviewController(
        overlay=overlay,
        vibe_project_provider=cancel_during_lookup,
        resolve_note_ids_for_title=lambda _: ["old-note"],
        complete_note=complete,
        submit=queued.append,
    )
    router._kitty_title_provider = lambda: "Old task - Demo - feature/old"
    router.route(_event(ecodes.KEY_F4, 1))
    assert router._review.preparing_open
    queued.pop(0)()
    assert not router.in_review_mode
    assert router._review.pending_vibe_complete is None
    assert router._context.active == (cancel == "new_section")
    overlay.show.assert_not_called()
    complete.assert_not_called()
    print(None)


def test_f6_launches_focused_transfer_and_returns_immediately(tmp_path):
    """F6 swallows the key and delegates without blocking the input loop."""
    launched: list[bool] = []
    router, _ = _router(tmp_path, notes=["a"])
    router._focused_transfer_launcher = lambda: launched.append(True)

    decision = router.route(_event(ecodes.KEY_F6, 1))

    assert decision == (False, None, None)
    assert launched == [True]
    assert router._context.active is False


def test_f7_launches_stopped_batch_without_blocking(tmp_path):
    """F7 reaches ACC's batch picker without an active note."""
    launched: list[bool] = []
    router, _ = _router(tmp_path, notes=["a"])
    router._stopped_batch_transfer_launcher = lambda: launched.append(True)

    assert router.route(_event(ecodes.KEY_F7, 1)) == (False, None, None)
    assert launched == [True]
    assert router._context.active is False


def test_f8_launches_focused_prompt_history_without_blocking(tmp_path):
    """F8 hands off to a worker and leaves the evdev loop free."""
    launched: list[bool] = []
    router, _ = _router(tmp_path, notes=["a"])
    router._focused_prompt_history_launcher = lambda: launched.append(True)

    assert router.route(_event(ecodes.KEY_F8, 1)) == (False, None, None)
    assert launched == [True]
    assert router._context.active is False


def test_f8_is_available_without_notes_overlay():
    """The focused console history shortcut does not depend on notes state."""
    launched: list[bool] = []
    router = EventRouter(
        section_keycodes=[SECTION], section_chars=[], bindings=[],
        translator=MagicMock(),
        focused_prompt_history_launcher=lambda: launched.append(True),
    )
    assert router.route(_event(ecodes.KEY_F8, 1)) == (False, None, None)
    assert launched == [True]


def test_prompt_history_uses_centered_buttonless_overlay_and_esc_closes(tmp_path):
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._focused_prompt_history_launcher = lambda: None
    assert router.route(_event(ecodes.KEY_F8, 1)) == (False, None, None)
    router._show_focused_prompt_history(
        "Prompt history — Demo", ["/goal first", "continue"], None, (200, 300))
    assert ("set_center_at", 200, 300) in overlay.calls
    assert ("show", "", True) in overlay.calls
    assert "/goal first" in overlay.last_update()
    assert "continue" in overlay.last_update()
    assert "Cancel" not in overlay.last_update()
    assert router.route(_event(ecodes.KEY_ESC, 1)) == (False, None, None)
    assert ("hide",) in overlay.calls
    assert router._prompt_history_active is False


def test_prompt_history_renders_ordered_user_and_agent_turns(tmp_path):
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History", [{"role": "user", "text": "hello"},
                    {"role": "work", "text": "Agent worked for 3 minutes with 2 messages"},
                    {"role": "agent", "text": "hi there"}], None, None,
    )
    body = overlay.last_update()
    assert body.index("\thello") < body.index("Agent worked for 3 minutes with 2 messages") < body.index("hi there")
    assert "\n\ue032\thello" in body
    assert "\nhi there" in body
    assert "\ue032hi there" not in body
    assert "User:" not in body
    assert "Agent:" not in body
    assert "Lines 1" not in body


def test_prompt_history_worker_shows_one_compact_model_label_per_turn(tmp_path):
    """Each finish description carries its turn settings without duplicate labels."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    turns = []
    for number, model, effort in [
        (1, "gpt-6-luna", "xhigh"), (2, "gpt-6.1-sol", "high"),
    ]:
        settings = {"model": model, "effort": effort}
        turns.extend([
            {"role": "user", "text": f"prompt {number}", **settings},
            {"role": "work", "text": "Agent finished after 2 messages",
             "at": f"2026-09-30T08:0{number}:00Z", **settings},
            {"role": "agent", "text": f"reply {number}", **settings},
        ])
    launcher = FocusedPromptHistoryLauncher(
        title_provider=lambda: "ACC — model changes",
        history_ready=router._show_focused_prompt_history,
        process_runner=lambda argv, **kwargs: subprocess.CompletedProcess(
            argv, 0, json.dumps({"title": "History", "prompts": ["prompt 1", "prompt 2"],
                                 "turns": turns}),
        ),
    )

    launcher._launch_worker()

    formatted = format_notes_overlay_text(overlay.last_update(), 120)
    plain, markup = notes_overlay_markup(formatted)
    visible = " ".join(plain.split())
    for model, label, effort in [
        ("gpt-6-luna", "GPT-6 Luna", "xhigh"),
        ("gpt-6.1-sol", "GPT-6.1 Sol", "high"),
    ]:
        description = f"Agent finished after 2 messages | {label} {effort}"
        assert description in visible
        assert plain.count(label) == 1
        assert model not in plain
        assert "Model:" not in plain
        assert "Reasoning effort:" not in plain
    assert (
        plain.index("prompt 1") < plain.index("GPT-6 Luna xhigh")
        < plain.index("reply 1")
    )
    assert (
        plain.index("reply 1") < plain.index("prompt 2")
        < plain.index("GPT-6.1 Sol high")
    )
    finish_rows = [row for row in router._prompt_history_lines
                   if row.startswith(HISTORY_FINISH_ROW_MARKER)]
    assert [row.split(HISTORY_TIMESTAMP_FG_MARKER, 1)[0] for row in finish_rows] == [
        HISTORY_FINISH_ROW_MARKER + "Agent finished after 2 messages | GPT-6 Luna xhigh",
        HISTORY_FINISH_ROW_MARKER + "Agent finished after 2 messages | GPT-6.1 Sol high",
    ]
    user_rows = [row for row in router._prompt_history_lines
                 if row.startswith(HISTORY_USER_ROW_MARKER)]
    assert all(
        model not in row
        for model in ("GPT-6 Luna", "GPT-6.1 Sol")
        for row in user_rows
    )
    assert markup.count(f'<span foreground="{HISTORY_TIMESTAMP_TEXT_COLOR}">') == 2


def test_prompt_history_colors_finish_and_keeps_recorded_times_close(tmp_path):
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History", [
            {"role": "user", "text": "hello", "at": "2026-09-23T08:00:00+00:00"},
            {"role": "work", "text": "Agent finished in 3 minutes", "at": "2026-09-23T08:03:00+00:00"},
            {"role": "agent", "text": "hi there", "at": "2026-09-23T08:03:00+00:00"},
        ], None, None,
    )
    rows = overlay.last_update().splitlines()
    dated = [row for row in rows if HISTORY_TIMESTAMP_FG_MARKER in row]
    assert len(dated) == 3
    assert all(row.endswith(HISTORY_TIMESTAMP_FG_END) for row in dated)
    assert any(row.startswith(HISTORY_FINISH_ROW_MARKER + "Agent finished") for row in dated)
    local_time = datetime.fromisoformat("2026-09-23T08:03:00+00:00").astimezone()
    assert local_time.strftime("%H:%M") in dated[1]
    formatted = format_notes_overlay_text(overlay.last_update(), 120)
    dated_rows = [split_history_timestamp_suffix(row) for row in formatted.splitlines()]
    dated_rows = [(body, stamp) for body, stamp in dated_rows if stamp]
    assert len(dated_rows) == 3
    assert all(body.endswith("  ") and not body.endswith("   ") for body, _ in dated_rows)
    plain, markup = notes_overlay_markup(formatted)
    assert HISTORY_TIMESTAMP_FG_MARKER not in plain
    assert f'<span foreground="{HISTORY_FINISH_TEXT_COLOR}">' in markup
    assert markup.count(f'<span foreground="{HISTORY_TIMESTAMP_TEXT_COLOR}">') == 3


def test_prompt_history_omits_repeated_age_on_agent_reply(tmp_path, monkeypatch):
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True

    def format_timestamp(stamp, now, local_tz=None, *, include_relative_age=True):
        return "12:45 · 2 hours ago" if include_relative_age else "12:45"

    monkeypatch.setattr(event_router, "_format_history_timestamp", format_timestamp)
    router._show_focused_prompt_history(
        "History", [
            {"role": "work", "text": "Agent finished in 3 minutes", "at": "2026-09-24T09:45:00Z"},
            {"role": "agent", "text": "final answer", "at": "2026-09-24T09:45:00Z"},
        ], None, None,
    )
    rows = overlay.last_update().splitlines()
    finish = next(row for row in rows if "Agent finished" in row)
    reply = next(row for row in rows if "final answer" in row)
    assert "12:45 · 2 hours ago" in finish
    assert "12:45" in reply
    assert "ago" not in reply


def test_history_time_uses_relative_today_and_dates_for_older_days():
    zone = timezone(timedelta(hours=3))
    now = datetime(2026, 9, 24, 12, 0, tzinfo=timezone.utc)
    assert _format_history_timestamp("2026-09-24T11:53:00Z", now, zone) == (
        "14:53 · 7 minutes ago"
    )
    assert _format_history_timestamp("2026-09-24T11:59:00Z", now, zone) == (
        "14:59 · 1 minute ago"
    )
    assert _format_history_timestamp("2026-09-24T09:45:00Z", now, zone) == (
        "12:45 · 2 hours ago"
    )
    assert _format_history_timestamp("2026-09-24T11:00:00Z", now, zone) == (
        "14:00 · 1 hour ago"
    )
    assert _format_history_timestamp("2026-09-23T11:00:00Z", now, zone) == (
        "23 Sep 14:00"
    )
    assert _format_history_timestamp("2026-01-02T11:00:00Z", now, zone) == (
        "2 Jan 14:00"
    )
    just_after_midnight = datetime(2026, 9, 23, 21, 10, tzinfo=timezone.utc)
    assert _format_history_timestamp("2026-09-23T20:50:00Z", just_after_midnight, zone) == (
        "23 Sep 23:50"
    )
    assert _format_history_timestamp("2025-09-23T11:00:00Z", now, zone) == (
        "23 Sep 2025 14:00"
    )
    assert _format_history_timestamp("bad", now, zone) == ""


def test_history_time_can_omit_repeated_age_on_today_agent_reply():
    zone = timezone(timedelta(hours=3))
    now = datetime(2026, 9, 24, 12, 0, tzinfo=timezone.utc)
    assert _format_history_timestamp(
        "2026-09-24T09:45:00Z", now, zone, include_relative_age=False,
    ) == "12:45"
    assert _format_history_timestamp(
        "2026-09-23T11:00:00Z", now, zone, include_relative_age=False,
    ) == "23 Sep 14:00"


def test_prompt_history_finish_and_summary_share_one_navigation_block(tmp_path):
    """Each finish header stays adjacent to its reply and owns one Ctrl stop."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History", ["first\ncontinued",
                    {"role": "work", "text": "Agent finished first"},
                    {"role": "agent", "text": "First summary\nMore detail"},
                    "next request",
                    {"role": "work", "text": "Agent finished second"},
                    {"role": "agent", "text": "Second summary"}], None, None)
    body = overlay.last_update()
    assert "Agent finished first\nFirst summary\nMore detail" in body
    assert "Agent finished second\nSecond summary" in body
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert "Agent finished first" in overlay.last_update().splitlines()[3]
    assert "First summary" == overlay.last_update().splitlines()[4]
    router.route(_event(ecodes.KEY_DOWN, 2))
    assert "next request" in overlay.last_update().splitlines()[3]
    router.route(_event(ecodes.KEY_DOWN, 2))
    assert "Agent finished second" in overlay.last_update().splitlines()[3]
    last_offset = router._prompt_history_offset
    router.route(_event(ecodes.KEY_DOWN, 2))
    assert router._prompt_history_offset == last_offset
    router.route(_event(ecodes.KEY_UP, 1))
    assert "next request" in overlay.last_update().splitlines()[3]
    router.route(_event(ecodes.KEY_UP, 2))
    assert "Agent finished first" in overlay.last_update().splitlines()[3]


def test_prompt_history_unpaired_finish_and_reply_keep_separate_blocks(tmp_path):
    """A user prompt breaks pairing; a lone finish remains navigable."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History", [{"role": "work", "text": "Agent finished without summary"},
                    "new request", {"role": "agent", "text": "Standalone reply"}],
        None, None)
    router.route(_event(ecodes.KEY_RIGHTCTRL, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert "new request" in overlay.last_update().splitlines()[3]
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert "Standalone reply" == overlay.last_update().splitlines()[3]


def test_prompt_history_ctrl_arrows_jump_messages_and_repeat_at_boundaries(tmp_path):
    """Held Ctrl jumps complete turns, including the short final reply."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History", ["\n".join(f"first {n}" for n in range(40)),
                    {"role": "agent", "text": "second\ncontinued"},
                    {"role": "user", "text": "final"}], None, None)

    assert router.route(_event(ecodes.KEY_DOWN, 1)) == (False, None, None)
    assert router._prompt_history_offset == 1
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    assert router.route(_event(ecodes.KEY_DOWN, 1)) == (False, None, None)
    assert router._prompt_history_offset == 41
    assert overlay.last_update().splitlines()[3] == "second"
    router.route(_event(ecodes.KEY_DOWN, 2))
    assert router._prompt_history_offset == 44
    assert "final" in overlay.last_update().splitlines()[3]
    router.route(_event(ecodes.KEY_DOWN, 2))
    assert router._prompt_history_offset == 44
    router.route(_event(ecodes.KEY_UP, 1))
    assert router._prompt_history_offset == 41
    router.route(_event(ecodes.KEY_UP, 2))
    assert router._prompt_history_offset == 0
    router.route(_event(ecodes.KEY_UP, 2))
    assert router._prompt_history_offset == 0
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert router._prompt_history_offset == 1


def test_prompt_history_right_ctrl_handles_wrapped_messages_and_short_history(tmp_path):
    """Wrapping creates rows, while navigation still follows message boundaries."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    # This modifier press reached the desktop before the history opened.
    assert router.route(_event(ecodes.KEY_RIGHTCTRL, 1))[0] is True
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History", ["word " * 40, "next"], None, None)
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert "next" in overlay.last_update().splitlines()[3]
    assert router.route(_event(ecodes.KEY_RIGHTCTRL, 0))[0] is True
    assert router._modifiers.ctrl_pressed is False
    router.route(_event(ecodes.KEY_ESC, 1))
    router._prompt_history_pending = True
    router._show_focused_prompt_history("Empty", [], None, None)
    router.route(_event(ecodes.KEY_RIGHTCTRL, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert router._prompt_history_offset == 0


def test_prompt_history_captures_mouse_wheel_until_closed_and_forwards_pointer(tmp_path):
    """Wheel input scrolls history while movement and clicks reach the desktop."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    assert router.wheel_capture_active is False
    router._focused_prompt_history_launcher = lambda: None
    router.route(_event(ecodes.KEY_F8, 1))
    # The asynchronous lookup does not own wheel input yet.
    assert router.wheel_capture_active is False
    router._show_focused_prompt_history(
        "History", ["\n".join(f"line {n}" for n in range(60)), "last"], None, None)
    # The interceptor reads this property to attach the physical wheel device.
    assert router.wheel_capture_active is True
    assert router.route(_wheel_event(-1)) == (False, None, None)
    assert router._prompt_history_offset == 3
    assert "line 3" in overlay.last_update().splitlines()[3]
    assert router.route(_wheel_event(1)) == (False, None, None)
    assert router._prompt_history_offset == 0
    router.route(_wheel_event(1))
    assert router._prompt_history_offset == 0

    motion = MagicMock(type=ecodes.EV_REL, code=ecodes.REL_X, value=7)
    assert router.route(motion) == (True, None, None)
    assert router.route(_button_event(ecodes.BTN_LEFT, 1)) == (True, None, None)
    assert router.route(_button_event(ecodes.BTN_LEFT, 0)) == (True, None, None)
    router.route(_event(ecodes.KEY_END, 1))
    assert router._prompt_history_offset == 61
    router.route(_wheel_event(-1))
    assert router._prompt_history_offset == 61
    router.route(_wheel_event(1))
    assert router._prompt_history_offset == 58
    router.route(_event(ecodes.KEY_ESC, 1))
    assert router.wheel_capture_active is False
    assert router.route(_wheel_event(-1)) == (True, None, None)


def test_prompt_history_pages_through_all_lines_and_escape_cancels_pending(tmp_path):
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._focused_prompt_history_launcher = lambda: None
    router.route(_event(ecodes.KEY_F8, 1))
    router._show_focused_prompt_history(
        "Prompt history", ["\n".join(f"line {n}" for n in range(60))], None, None)
    assert "─" * 120 in overlay.last_update()
    assert "line 25" in overlay.last_update()
    assert "line 30" not in overlay.last_update()
    assert "line 59" not in overlay.last_update()
    router.route(_event(ecodes.KEY_END, 1))
    assert "line 59" in overlay.last_update()
    router.route(_event(ecodes.KEY_HOME, 1))
    assert "line 0" in overlay.last_update()
    router.route(_event(ecodes.KEY_ESC, 1))
    router.route(_event(ecodes.KEY_F8, 1))
    assert router.route(_event(ecodes.KEY_ESC, 1)) == (False, None, None)
    router._show_focused_prompt_history("Late", ["stale"], None, None)
    assert "stale" not in overlay.last_update()


def test_f6_is_independent_of_notes_overlay(tmp_path):
    """The global transfer launcher remains available when notes are disabled."""
    translator = MagicMock()
    launched: list[bool] = []
    router = EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=[],
        translator=translator,
        focused_transfer_launcher=lambda: launched.append(True),
    )

    assert router.route(_event(ecodes.KEY_F6, 1)) == (False, None, None)
    assert launched == [True]


def test_f5_arms_prompt_copy_and_enter_confirms_without_closing_source(
    tmp_path,
):
    """F5 confirms the focused prompt copy while leaving the agent untouched."""
    launcher = MagicMock()
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, notes=["a"])
    router._focused_prompt_copy_launcher = launcher
    router._confirm_overlay = overlay

    assert router.route(_event(ecodes.KEY_F5, 1)) == (False, None, None)
    launcher.launch.assert_called_once_with()
    assert router._context.active is False

    router._arm_focused_prompt_copy("AI - Demo - codex")
    assert "enter-confirm" in overlay.last_update()
    assert router.route(_event(ecodes.KEY_ENTER, 1)) == (False, None, None)
    launcher.confirm.assert_called_once_with("AI - Demo - codex")
    assert router._pending_focused_prompt_copy_title is None
    assert ("hide",) in overlay.calls


def test_section_then_8_escape_cancels_without_copying(tmp_path):
    """Esc cancels the focused prompt copy without invoking ACC."""
    launcher = MagicMock()
    router, _ = _router(tmp_path, notes=["a"])
    router._focused_prompt_copy_launcher = launcher
    router._arm_focused_prompt_copy("AI - Demo - codex")

    assert router.route(_event(ecodes.KEY_ESC, 1)) == (False, None, None)
    launcher.confirm.assert_not_called()
    assert router._pending_focused_prompt_copy_title is None


def test_vibe_result_forwards_keys_and_wheel_without_capture(tmp_path):
    """A completed §+0 card is visual-only while its auto-close timer runs."""
    review = MagicMock(active=True)
    review.input_passthrough = True
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    assert router.route(_event(ecodes.KEY_LEFTCTRL, 1)) == (True, None, None)
    assert router.route(_event(ecodes.KEY_ESC, 1)) == (True, None, None)
    assert router.route(_event(ecodes.KEY_A, 2)) == (True, None, None)
    assert router.route(_wheel_event(1)) == (True, None, None)
    assert router.route(_event(ecodes.KEY_LEFTCTRL, 0)) == (True, None, None)
    assert router.wheel_capture_active is False
    review.handle_key.assert_not_called()


def test_section_dismisses_vibe_result_and_opens_notes(tmp_path):
    """§ must reopen the notes menu on top of a background §+0 result card."""
    review = MagicMock(active=True)
    review.input_passthrough = True

    def close():
        review.active = False
        review.input_passthrough = False
        return False, None, None

    review.close.side_effect = close
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    assert router.route(_event(SECTION, 1)) == (False, None, None)
    review.close.assert_called_once_with()
    review.handle_key.assert_not_called()
    assert router.route(_event(ecodes.KEY_DOWN, 1)) == (False, None, None)
    assert router.in_notes_mode is True


def test_section_release_still_passes_through_vibe_result(tmp_path):
    """Only the § press dismisses the card; its release keeps passing through."""
    review = MagicMock(active=True)
    review.input_passthrough = True
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    assert router.route(_event(SECTION, 0)) == (True, None, None)
    review.close.assert_not_called()


def test_section_then_right_opens_review_without_force(tmp_path):
    review = MagicMock(active=False)
    captured = {}

    def open_review(*args, **kwargs):
        captured.update(kwargs)
        review.active = True
        return False, None, None

    review.open.side_effect = open_review
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    router.route(_event(SECTION, 1))
    decision = router.route(_event(ecodes.KEY_RIGHT, 1))

    assert decision == (False, None, None)
    assert router.in_review_mode is True
    review.open.assert_called_once_with(force=False)


def test_movement_event_forwards_while_notes_open(tmp_path):
    router, _ = _router(tmp_path, notes=["a"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert router.in_notes_mode is True
    move = MagicMock()
    move.type = ecodes.EV_REL
    move.code = ecodes.REL_X
    move.value = 12
    forward, binding, flush = router.route(move)
    assert forward is True


def test_wakeup_drain_applies_goal_refinement_progress(tmp_path):
    """The wakeup pipe must apply goal-refinement progress, not just key events.

    Regression: the F8 refinement worker queued 9% -> 100% while the only
    drain_goal_refinement_progress caller lived in notes_mode.handle, so the
    overlay froze on the last keystroke's frame ("Reading existing prompt…"
    at 9%) even though the pipeline had already finished.
    """
    from src.notes.goal_refinement import GoalRefinementProgress

    router, _ = _router(tmp_path, notes=["refine me"])
    notes = router._notes

    notes._queue_goal_refinement_progress(
        GoalRefinementProgress(55, "Asking model for a summary…")
    )
    assert notes._goal_refinement_pending is not None

    # This is exactly what interceptor's wakeup-pipe branch calls.
    router.drain_external_edit_completion()

    assert notes._goal_refinement_pending is None
    assert notes._goal_refinement_progress.percent == 55
    assert notes._goal_refinement_progress.message == "Asking model for a summary…"


def test_wakeup_drain_applies_task_split_result(tmp_path):
    """A completed task split must repaint without waiting for another key event."""
    from src.notes.task_split import TaskSplitResult

    router, _ = _router(tmp_path, notes=["split me"])
    notes = router._notes
    notes.active = True
    notes.mode = "task_split"
    notes._task_split_running = True
    notes._task_split_request_id = 1
    notes._task_split_pending = (
        1,
        TaskSplitResult("ready", tasks=("First task", "Second task")),
    )

    router.drain_external_edit_completion()

    assert notes._task_split_pending is None
    assert notes._task_split_running is False
    assert notes._task_split_result.status == "ready"


def test_alt_shift_left_opens_brain_dump_from_the_desktop(tmp_path):
    """The global chord opens the brain dump with no § prefix and no overlay open."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)

    router.route(_event(ecodes.KEY_LEFTALT, 1))
    router.route(_event(ecodes.KEY_LEFTSHIFT, 1))
    decision = router.route(_event(ecodes.KEY_LEFT, 1))

    assert decision == (False, None, None)
    assert router.in_notes_mode is True
    assert router._notes.mode == "compose"
    assert router._notes._brain_dump is True
    assert ("set_color", BRAIN_DUMP_OVERLAY_COLOR) in overlay.calls


def test_plain_alt_left_is_forwarded_so_browser_back_still_works(tmp_path):
    """Alt+Left alone is the universal Back chord; it must reach the app."""
    router, _ = _router(tmp_path)

    router.route(_event(ecodes.KEY_LEFTALT, 1))
    forward, binding, flush = router.route(_event(ecodes.KEY_LEFT, 1))

    assert forward is True
    assert (binding, flush) == (None, None)
    assert router.in_notes_mode is False


def test_alt_shift_left_mid_sequence_opens_brain_dump(tmp_path):
    """The chord abandons an in-progress § capture rather than being eaten by it."""
    binding = HotkeyBinding(sequence="kd", action="type_command", description="x", command="x")
    router, _ = _router(tmp_path, bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))
    router.route(_event(ecodes.KEY_LEFTALT, 1))
    router.route(_event(ecodes.KEY_LEFTSHIFT, 1))

    router.route(_event(ecodes.KEY_LEFT, 1))

    assert router.in_notes_mode is True
    assert router._notes._brain_dump is True
    assert router._context.active is False


def test_alt_shift_left_ignored_while_command_mode_owns_the_keyboard(tmp_path):
    """Modes that swallow every key keep priority over the global chord."""
    router, _ = _router(tmp_path)
    router._command_mode.active = True

    router.route(_event(ecodes.KEY_LEFTALT, 1))
    router.route(_event(ecodes.KEY_LEFTSHIFT, 1))
    router.route(_event(ecodes.KEY_LEFT, 1))

    assert router.in_notes_mode is False


def test_f11_archives_the_focused_window_note(tmp_path):
    """F11 routes to the archive confirm for the focused kitty note."""
    review = MagicMock(active=False)

    def open_for_title_action(title, action):
        review.active = True
        return False, None, None

    review.open_for_title_action.side_effect = open_for_title_action
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: "Ship it - Demo - feature/x"

    decision = router.route(_event(ecodes.KEY_F11, 1))

    assert decision == (False, None, None)
    review.open_for_title_action.assert_called_once_with(
        "Ship it - Demo - feature/x", "archive"
    )
    review.open_for_title.assert_not_called()


def test_f11_forwards_when_no_note_resolves(tmp_path):
    """An unresolved window leaves F11 to the app instead of swallowing it."""
    review = MagicMock(active=False)
    review.open_for_title_action.return_value = None
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: "plain shell"

    decision = router.route(_event(ecodes.KEY_F11, 1))

    review.open_for_title_action.assert_called_once_with("plain shell", "archive")
    assert router.in_review_mode is False
    assert decision == (True, None, None)


def test_f12_deletes_the_focused_window_note(tmp_path):
    """F12 routes to the delete warning for the focused kitty note."""
    review = MagicMock(active=False)

    def open_for_title_action(title, action):
        review.active = True
        return False, None, None

    review.open_for_title_action.side_effect = open_for_title_action
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: "Ship it - Demo - feature/x"

    decision = router.route(_event(ecodes.KEY_F12, 1))

    assert decision == (False, None, None)
    review.open_for_title_action.assert_called_once_with(
        "Ship it - Demo - feature/x", "delete"
    )


def test_section_then_home_returns_the_focused_window_task_to_todo(tmp_path):
    """§ + Home on an agent window confirms a move back to the todo list."""
    review = MagicMock(active=False)

    def open_for_title_action(title, action):
        review.active = True
        return False, None, None

    review.open_for_title_action.side_effect = open_for_title_action
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: "Ship it - Demo - feature/x"

    router.route(_event(SECTION, 1))
    decision = router.route(_event(ecodes.KEY_HOME, 1))

    assert decision == (False, None, None)
    review.open_for_title_action.assert_called_once_with(
        "Ship it - Demo - feature/x", "todo"
    )
    assert router._notes.active is False  # the browse list did not open


def test_section_then_home_still_opens_the_paginated_browse_list(tmp_path):
    """Outside an agent window § + Home keeps its paginated notes opener."""
    review = MagicMock(active=False)
    review.open_for_title_action.return_value = None
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: "plain shell"

    router.route(_event(SECTION, 1))
    decision = router.route(_event(ecodes.KEY_HOME, 1))

    assert decision == (False, None, None)
    review.open_for_title_action.assert_called_once_with("plain shell", "todo")
    assert router._notes.active is True
    assert router._notes.paginated is True


def test_prompt_history_line_counters_follow_keyboard_and_wheel_scroll(tmp_path):
    """The §+H view shows exact hidden row counts at both page boundaries."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History", ["\n".join(f"line {n}" for n in range(60))], None, None,
    )

    def check_page(above, below, first, last):
        """Check the visible rows, counters, and unchanged overlay row budget."""
        rows = overlay.last_update().splitlines()
        above_unit = "line" if above == 1 else "lines"
        below_unit = "line" if below == 1 else "lines"
        first_visible = 2
        if above:
            assert rows[2] == (
                f"{PROMPT_HISTORY_COUNTER_ROW_MARKER}… {above} "
                f"{above_unit} available above"
            )
            first_visible += 1
        else:
            assert "available above" not in overlay.last_update()
        if below:
            assert rows[first_visible + 28] == (
                f"{PROMPT_HISTORY_COUNTER_ROW_MARKER}… {below} {below_unit} below"
            )
        else:
            assert "lines below" not in overlay.last_update()
        assert len(rows) == 34 - int(above == 0) - int(below == 0)
        assert rows[first_visible] == HISTORY_USER_ROW_MARKER + f"\tline {first}"
        assert rows[first_visible + 27] == HISTORY_USER_ROW_MARKER + f"\tline {last}"
        displayed = format_notes_overlay_text(overlay.last_update(), 120)
        plain, markup = notes_overlay_markup(displayed)
        assert "available above" not in plain or above > 0
        assert "lines below" not in plain or below > 0
        if above or below:
            assert "#a5b0bd" in markup
        assert PROMPT_HISTORY_COUNTER_ROW_MARKER not in plain
        assert PROMPT_HISTORY_COUNTER_ROW_MARKER not in markup

    check_page(0, 32, 0, 27)
    assert router.route(_wheel_event(-1)) == (False, None, None)
    check_page(3, 29, 3, 30)
    assert router.route(_event(ecodes.KEY_PAGEDOWN, 1)) == (False, None, None)
    check_page(31, 1, 31, 58)
    assert router.route(_event(ecodes.KEY_END, 1)) == (False, None, None)
    check_page(32, 0, 32, 59)
    assert router.route(_event(ecodes.KEY_HOME, 1)) == (False, None, None)
    check_page(0, 32, 0, 27)


def test_prompt_history_counters_include_wrapped_rows_and_empty_history(tmp_path):
    """Counters count wrapped page rows and remain visible for short histories."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history("History", ["x" * (119 * 29)], None, None)
    rows = overlay.last_update().splitlines()
    assert "available above" not in overlay.last_update()
    assert rows[-3] == f"{PROMPT_HISTORY_COUNTER_ROW_MARKER}… 1 line below"
    router.route(_event(ecodes.KEY_DOWN, 1))
    rows = overlay.last_update().splitlines()
    assert rows[2] == f"{PROMPT_HISTORY_COUNTER_ROW_MARKER}… 1 line available above"
    assert "lines below" not in overlay.last_update()
    router._prompt_history_pending = True
    router._show_focused_prompt_history("History", [], None, None)
    assert "No user prompts were found for this session." in overlay.last_update()
    assert "available above" not in overlay.last_update()
    assert "lines below" not in overlay.last_update()


def test_prompt_history_pages_are_accepted_by_real_pango(tmp_path):
    """Parse real history payloads with the helper's Pango, without opening a GUI."""
    import pytest
    from src.overlay.overlay_controller import _find_gi_interpreter

    interpreter = _find_gi_interpreter()
    if interpreter is None:
        pytest.skip("The overlay's PyGObject interpreter is unavailable")
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history(
        "History <&>", ["\n".join(f"line {n} <&>" for n in range(60))], None, None,
    )
    frames = []
    for code in (None, ecodes.KEY_DOWN, ecodes.KEY_END, ecodes.KEY_HOME):
        if code is not None:
            router.route(_event(code, 1))
        plain, markup = notes_overlay_markup(
            format_notes_overlay_text(overlay.last_update(), 120)
        )
        frames.append({"plain": plain, "markup": markup})
    router._prompt_history_pending = True
    router._show_focused_prompt_history("History", [], None, None)
    plain, markup = notes_overlay_markup(
        format_notes_overlay_text(overlay.last_update(), 120)
    )
    frames.append({"plain": plain, "markup": markup})
    result = subprocess.run(
        [interpreter, "-c", """
import json
import sys
import gi
gi.require_version('Pango', '1.0')
from gi.repository import Pango
for frame in json.load(sys.stdin):
    accepted, attributes, text, _ = Pango.parse_markup(frame['markup'], -1, '\\0')
    assert accepted and text == frame['plain']
    scales = [attr.as_float().value for attr in attributes.get_attributes()
              if attr.klass.type == Pango.AttrType.SCALE]
    expected = sum('… ' in row for row in text.splitlines())
    assert scales == [0.67] * expected, scales
"""],
        input=json.dumps(frames), capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr


def test_prompt_history_hotkey_uses_focused_window_dimensions(tmp_path):
    """Carry focused geometry from the history worker into a scoped viewport.

    Parameters: tmp_path - isolated notes fixture directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    overlay = _RecordingOverlay()
    overlay.set_center_at = MagicMock()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    launcher = FocusedPromptHistoryLauncher(
        title_provider=lambda: "ACC Demo",
        center_provider=lambda: (700, 400, 1000, 600),
        history_ready=router._show_focused_prompt_history,
        process_runner=lambda argv, **kwargs: subprocess.CompletedProcess(
            argv, 0, json.dumps({"prompts": ["line\n" * 90]})),
    )
    router._focused_prompt_history_launcher = launcher._launch_worker
    router.route(_event(ecodes.KEY_F8, 1))
    overlay.set_center_at.assert_called_once_with(700, 400, 900, 540)
    assert router._prompt_history_page_rows == 13
    assert router._prompt_history_width == 73
    router.route(_event(ecodes.KEY_PAGEDOWN, 1))
    assert router._prompt_history_offset == 13
    router.route(_event(ecodes.KEY_ESC, 1))
    assert router._prompt_history_active is False
    print(None)


def test_default_history_worker_probes_focused_window_geometry(tmp_path, monkeypatch):
    """Use the geometry probe on the default F8 integration path.

    Parameters: tmp_path - isolated notes directory; monkeypatch - restores focus providers.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    monkeypatch.setattr(event_router, "xprop_active_kitty_window_geometry", lambda: (700, 400, 1000, 600))
    monkeypatch.setattr(event_router, "xprop_active_kitty_window_title", lambda: "ACC Demo")
    overlay = _RecordingOverlay()
    overlay.set_center_at = MagicMock()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    worker = router._focused_prompt_history_launcher.__self__
    worker._process_runner = lambda argv, **kwargs: subprocess.CompletedProcess(argv, 0, '{"prompts":["hello"]}')
    router._focused_prompt_history_launcher = worker._launch_worker
    router.route(_event(ecodes.KEY_F8, 1))
    overlay.set_center_at.assert_called_once_with(700, 400, 900, 540)
    print(None)



@pytest.mark.parametrize("reset", [False, True])
def test_section_f1_returns_while_terminal_help_render_is_delayed(tmp_path, monkeypatch, reset):
    """Keep global F1 responsive and discard its result after input reset.

    Parameters: tmp_path - isolated notes directory; monkeypatch - worker replacement; reset - whether to reset input state.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}, reset={reset}")
    from threading import Event, Thread

    overlay = _RecordingOverlay()
    router, _store = _router(tmp_path, notes=["task"], overlay=overlay)
    started, release, finished = Event(), Event(), Event()
    workers = []

    def delayed_start(request, results, wakeup):
        """Start a controlled render without waiting for its result.

        Parameters: request - render settings; results - result queue; wakeup - completion callback.
        Returns: the started test worker.
        """
        print(f"request={request}, results={results}, wakeup={wakeup}")
        def run():
            """Deliver terminal help after the test releases the worker.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            started.set()
            release.wait(3)
            results.put({"text": "terminal help", "pages": 1})
            wakeup()
            finished.set()
            print(None)
        worker = Thread(target=run, daemon=True)
        workers.append(worker)
        worker.start()
        print(worker)
        return worker

    returned = Event()

    def press_f1():
        """Send the section-key F1 sequence and signal when routing returns.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        router.route(_event(SECTION, 1))
        router.route(_event(ecodes.KEY_F1, 1))
        returned.set()
        print(None)

    monkeypatch.setattr("src.hotkey.help_worker.start_help_render", delayed_start)
    input_thread = Thread(target=press_f1, daemon=True)
    input_thread.start()
    try:
        assert started.wait(1), "terminal F1 did not start its render"
        assert returned.wait(0.5), "terminal F1 waited for its render"
        assert router.in_section_help_mode
        if reset:
            router.reset_after_input_loss(reason="test")
    finally:
        release.set()
        input_thread.join(timeout=3)
        for worker in workers:
            worker.join(timeout=3)
    assert finished.wait(1)
    if reset:
        assert overlay.last_update() != "terminal help"
    print(None)


def test_terminal_f1_forwards_previously_forwarded_modifier_release(tmp_path, monkeypatch):
    """Keep a forwarded modifier from sticking while terminal help is open.

    Parameters: tmp_path - isolated notes directory; monkeypatch - help worker replacement.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")
    overlay = _RecordingOverlay()
    router, _store = _router(tmp_path, notes=["task"], overlay=overlay)

    def hold_render(request, results, wakeup):
        """Keep the render pending without starting a real background process.

        Parameters: request - render settings; results - result queue; wakeup - completion callback.
        Returns: None.
        """
        print(f"request={request}, results={results}, wakeup={wakeup}")
        print(None)

    monkeypatch.setattr("src.hotkey.help_worker.start_help_render", hold_render)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_F1, 1))
    router._modifiers.forwarded_down.add(ecodes.KEY_LEFTCTRL)
    assert router.route(_event(ecodes.KEY_LEFTCTRL, 0)) == (True, None, None)
    assert ecodes.KEY_LEFTCTRL not in router._modifiers.forwarded_down
    router.route(_event(ecodes.KEY_ESC, 1))
    print(None)


def test_rebound_cx_function_key_opens_picker_bare(tmp_path, monkeypatch):
    """Rebinding the CX picker constant moves the bare function key with it.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing the keymap binding.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import event_router, notes_keymap

    monkeypatch.setattr(notes_keymap, "FOCUSED_CODEX_INSTANCE_KEYCODE", ecodes.KEY_F13)
    monkeypatch.setattr(event_router, "FOCUSED_CODEX_INSTANCE_KEYCODE", ecodes.KEY_F13)
    router, _ = _router(tmp_path, notes=["a"])
    assert router.route(_event(ecodes.KEY_F9, 1)) == (True, None, None)
    assert not router.in_notes_mode
    assert router.route(_event(ecodes.KEY_F13, 1)) == (False, None, None)
    assert router._notes.mode == "codex_instance"
    print(None)


def test_terminal_help_input_does_not_print_synchronously(tmp_path, monkeypatch):
    """Keep terminal help input responsive when output cannot accept writes.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing the output stream.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import builtins
    import threading

    router, _ = _router(tmp_path, notes=["task"])
    router.route(_event(SECTION, 1))
    original_print = builtins.print
    input_thread = threading.current_thread()
    reject_input_print = lambda *args, **kwargs: (  # noqa: E731
        (_ for _ in ()).throw(AssertionError("terminal help attempted synchronous output"))
        if threading.current_thread() is input_thread else original_print(*args, **kwargs)
    )
    with monkeypatch.context() as patch:
        patch.setattr(builtins, "print", reject_input_print)
        router.route(_event(ecodes.KEY_F1, 1))
        assert router.in_section_help_mode
        router.route(_event(ecodes.KEY_RIGHT, 1))
        router.route(_event(ecodes.KEY_ESC, 1))
        assert not router.in_section_help_mode
    print(None)


def test_console_function_key_with_modifier_is_forwarded(tmp_path):
    """Only the bare F-keys act on the console; a modifier chord passes through.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    launched: list[bool] = []
    router, _ = _router(tmp_path, notes=["a"])
    router._focused_transfer_launcher = lambda: launched.append(True)
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    assert router.route(_event(ecodes.KEY_F6, 1)) == (True, None, None)
    assert launched == []
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    assert router.route(_event(ecodes.KEY_F6, 1)) == (False, None, None)
    assert launched == [True]
    print(None)


@pytest.mark.parametrize(("key", "scope"), [
    (ecodes.KEY_F4, "review"), (ecodes.KEY_F5, "copy"), (ecodes.KEY_F6, "transfer"),
    (ecodes.KEY_F7, "batch"), (ecodes.KEY_F8, "history"), (ecodes.KEY_F9, "account"),
    (ecodes.KEY_F10, "directory"), (ecodes.KEY_F11, "archive"), (ecodes.KEY_F12, "delete"),
])
def test_taskbar_hover_uses_console_action_for_exact_session(tmp_path, key, scope):
    """Route the real console keys without using the focused terminal.
    Parameters: tmp_path - isolated notes directory; key - console key; scope - expected action.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} key={key} scope={scope}")
    router, _ = _router(tmp_path, notes=["a"])
    router._kitty_title_provider = MagicMock(return_value="Wrong focused title")
    router._codex_tmux_provider = MagicMock(return_value="acc-wrong")
    router._review = MagicMock(active=False, preparing_open=False)
    router._review.open_for_title.return_value = (False, None, None)
    router._review.open_for_title_action.return_value = (False, None, None)
    router._notes.open_codex_instance_menu = MagicMock(return_value=(False, None, None))
    router._bind_directory = MagicMock(active=False)
    router._bind_directory.enter.return_value = (False, None, None)
    router._focused_prompt_copy_launcher = MagicMock()
    router._focused_prompt_copy_launcher.launch.side_effect = lambda **kwargs: router._arm_focused_prompt_copy(**kwargs)
    router._focused_transfer_launcher = MagicMock()
    router._stopped_batch_transfer_launcher = MagicMock()
    router._focused_prompt_history_launcher = MagicMock()
    router.set_acc_hover_target({
        "session_id": "exact", "tmux_name": "acc-correct", "title": "Shared title",
        "worktree": str(tmp_path), "kind": "codex",
    })
    if scope != "batch":
        router.route(_event(ecodes.KEY_LEFTMETA, 1))
    assert router.route(_event(key, 1)) == (False, None, None)
    if scope == "review":
        router._review.open_for_title.assert_called_once_with("Shared title", tmux_name="acc-correct")
    elif scope == "copy":
        router._focused_prompt_copy_launcher.launch.assert_called_once_with(session_id="exact", title="Shared title")
        assert router.route(_event(ecodes.KEY_LEFTMETA, 0)) == (True, None, None)
        router.set_acc_hover_target({})
        router.route(_event(ecodes.KEY_ENTER, 1))
        router._focused_prompt_copy_launcher.confirm.assert_called_once_with("Shared title", session_id="exact")
    elif scope == "transfer":
        router._focused_transfer_launcher.assert_called_once_with(session_id="exact")
    elif scope == "history":
        router._focused_prompt_history_launcher.assert_called_once_with(session_id="exact")
    elif scope == "account":
        router._notes.open_codex_instance_menu.assert_called_once_with("acc-correct")
    elif scope == "directory":
        router._bind_directory.enter.assert_called_once_with(target_path=str(tmp_path))
    elif scope == "batch":
        router._stopped_batch_transfer_launcher.assert_called_once_with()
    else:
        router._review.open_for_title_action.assert_called_once_with("Shared title", scope, tmux_name="acc-correct")
    router._kitty_title_provider.assert_not_called()
    router._codex_tmux_provider.assert_not_called()
    print(None)


def test_taskbar_hover_socket_and_clear_preserve_focused_dispatch(tmp_path):
    """Decode authenticated packets and keep close requests bound to their exact terminal.
    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    import socket
    from src.interceptor import _read_terminal_review_request

    router, _ = _router(tmp_path, notes=["a"])
    router._focused_transfer_launcher = MagicMock()
    router._review = MagicMock()
    router._review.active = False
    target = {"session_id": "id", "tmux_name": "acc-id", "title": "Shared title",
              "worktree": str(tmp_path), "kind": "codex"}
    listener, sender = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    with listener, sender:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_PASSCRED, 1)
        for packet, expected in (("bad\ninput", None), ("note-review", "note-review"),
                                 ("hover\n" + json.dumps(target), target), ("hover\nnull", {}),
                                 ("close\nacc-exact", ("close", "acc-exact")),
                                 ("close\nacc-exact\nother", None)):
            sender.send(packet.encode())
            message = _read_terminal_review_request(listener)
            assert message == expected
            if isinstance(message, dict):
                router.set_acc_hover_target(message)
                router.route(_event(ecodes.KEY_F6, 1))
            elif isinstance(message, tuple):
                router.open_acc_session_close(message[1])
        router._review.open_for_title.assert_called_once_with("acc-exact", tmux_name="acc-exact")
        assert router._focused_transfer_launcher.call_args_list[0].kwargs == {"session_id": "id"}
        assert router._focused_transfer_launcher.call_args_list[1].kwargs == {}
    router.set_acc_hover_target(target)
    router._acc_hover_expiry = 0
    router.route(_event(ecodes.KEY_F6, 1))
    router._focused_transfer_launcher.assert_called_with()
    print(None)


def test_queued_review_hint_preserves_input_and_expires(tmp_path):
    """Keep normal keyboard input and only redirect F5 while the toast is actionable.

    Parameters: tmp_path - isolated notes and review state.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from unittest.mock import Mock

    from src.code_review.queued_review_hint import QueuedReviewHint
    from src.notes.project_unpushed import UnpushedPushCandidate
    from tests.test_code_review_controller import _controller

    router, _ = _router(tmp_path)
    controller, *_ = _controller(tmp_path)
    router._review = controller
    normal_f5 = Mock(return_value=(True, None, None))
    router._maybe_handle_console_function_key = normal_f5
    toast, factory = Mock(), Mock(side_effect=lambda *args: Mock())
    hint = QueuedReviewHint(toast, timer_factory=factory)
    controller.queued_review_hint = hint
    controller._open_queued_review = Mock()
    candidate = UnpushedPushCandidate(str(tmp_path), "Demo", "demo", 1, "unknown", ())

    hint.show("Queued", candidate)
    assert factory.call_args.args[0] == 10.0
    assert router.route(_event(ecodes.KEY_A, 1))[0]
    assert router.route(_event(ecodes.KEY_ESC, 1))[0]
    toast.hide.assert_called_once()
    controller._open_queued_review.assert_not_called()
    assert router.route(_event(ecodes.KEY_F5, 1))[0]
    hint.show("Queued again", candidate)
    stale_expiry = factory.call_args.args[1]
    hint.show("New blocker", candidate)
    stale_expiry()
    assert not router.route(_event(ecodes.KEY_F5, 1))[0]
    controller._open_queued_review.assert_called_once()
    hint.show("Last blocker", candidate)
    factory.call_args.args[1]()
    assert router.route(_event(ecodes.KEY_F5, 1))[0]
    print(None)


def test_system_review_return_only_consumes_suspended_chord(tmp_path):
    """Consume only Super+J with a suspended review and preserve Super release.
    Parameters: tmp_path - isolated router fixture.
    Returns: None.
    """
    print(f"{tmp_path=}")
    tracker = HotkeySequenceTracker.__new__(HotkeySequenceTracker)
    router, _ = _router(tmp_path, notes=["a"])
    tracker._router = router
    review = MagicMock(active=False, preparing_open=False)
    router._review = review
    press = _event(ecodes.KEY_J, 1)
    assert not tracker.handle_review_return(press)
    assert router.route(_event(ecodes.KEY_LEFTMETA, 1))[0]
    review.return_to_review.return_value = False
    assert not tracker.handle_review_return(press)
    review.return_to_review.return_value = True
    assert tracker.handle_review_return(press)
    review.active = True
    assert tracker.handle_review_return(_event(ecodes.KEY_J, 2))
    assert router.route(_event(ecodes.KEY_LEFTMETA, 0))[0]
    assert tracker.handle_review_return(_event(ecodes.KEY_J, 0))
    assert not tracker.handle_review_return(press)
    assert review.return_to_review.call_count == 2
    print(None)


@pytest.mark.parametrize("probe_error", [False, True])
def test_console_review_with_runtime_logger_releases_function_keys(tmp_path, monkeypatch, probe_error):
    """Open F4 with production diagnostics, close it and use F8 on the same console.

    Parameters: tmp_path - isolated review and notes store; monkeypatch - replaces monitor discovery;
        probe_error - simulate an unexpected monitor failure.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} probe_error={probe_error}")
    from src.code_review import controller
    from src.code_review.review_monitor import ReviewTarget
    from src.debug_logger import DebugLogger
    from tests.test_code_review_controller import _controller

    target = ReviewTarget((0, 0, 1920, 1080), None, "primary", "primary")
    probe = MagicMock(return_value=target, side_effect=RuntimeError("monitor unavailable") if probe_error else None)
    monkeypatch.setattr(controller, "probe_review_target", probe)
    review, overlay, *_ = _controller(tmp_path)
    review.logger = DebugLogger(console_output=False)
    router, _ = _router(tmp_path)
    router._review = review
    router._kitty_title_provider = lambda: "first - Demo - feature/review"
    router._focused_prompt_history_launcher = MagicMock()

    assert router.route(_event(ecodes.KEY_F4, 1)) == (False, None, None)
    probe.assert_any_call(logger=review.logger)
    assert not review.preparing_open
    assert "src/a.py" in overlay.last_text()
    router.route(_event(ecodes.KEY_F4, 0))
    router.route(_event(ecodes.KEY_ESC, 1))
    router.route(_event(ecodes.KEY_ESC, 0))
    assert not review.active
    assert router.route(_event(ecodes.KEY_F8, 1)) == (False, None, None)
    router._focused_prompt_history_launcher.assert_called_once_with()
    print(None)
