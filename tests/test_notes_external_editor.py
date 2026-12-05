"""Tests for VS Code external note editing and multiline browse affordances."""

import shutil
import threading
import time
from functools import partial
from pathlib import Path
from unittest.mock import patch

from evdev import ecodes

from src.hotkey.notes_mode import EXTERNAL_EDIT_PERSIST_FAILED, NotesModeController
from src.notes.external_editor import VSCODE_MISSING_MESSAGE, edit_note_in_vscode
from src.notes.git_sync import NotesGitConfig
from src.notes.notes_store import NotesStore
from src.notes.sync_status import NotesSyncBadgeOverlay
from src.notes.workspace_runtime import current_workspace
from src.overlay.overlay_protocol import NullOverlayController
from src.overlay.notes_display import (
    COLLAPSED_MULTILINE_PENDING,
    format_extra_lines_hint,
    format_notes_overlay_text,
    note_extra_line_count,
    note_first_line,
)

_DISPLAY_WRAP = 80


class RecordingOverlay:
    def __init__(self):
        self.updates: list[str] = []
        self.hide_calls = 0

    def show(self, initial_text="", centered=False):
        pass

    def update(self, text):
        self.updates.append(text)

    def hide(self):
        self.hide_calls += 1

    def set_color(self, color):
        pass


def _vscode_only_which(name):
    """Resolve only ``code`` to the VS Code CLI; leave every other lookup unresolved.

    Stubbing ``shutil.which`` with a blanket ``return_value`` makes *every*
    executable lookup in the whole process resolve to the VS Code CLI. The notes
    controller's background workspace threads look up ``xdotool`` and then run
    ``[xdotool, "get_desktop"]``, so a blanket stub turns that into a real
    ``code get_desktop`` launch: a VS Code window opens on a phantom
    ``get_desktop`` file in the repository directory, and VS Code's hot-exit
    store then restores that untitled tab on every later start.

    Args:
        name: Executable name being resolved by the code under test.

    Returns:
        The VS Code CLI path for ``code``; ``None`` for any other name, which
        keeps the suite hermetic and stops it from spawning real GUI binaries.
    """
    return "/usr/bin/code" if name == "code" else None


def _event(code, value=1):
    from unittest.mock import MagicMock

    event = MagicMock()
    event.type = ecodes.EV_KEY
    event.code = code
    event.value = value
    return event


def test_edit_note_in_vscode_reads_back_on_nonzero_exit(tmp_path):
    edited = "Create me a monitor with a running-status banner"

    def launch(argv, cwd):
        Path(argv[-1]).write_text(edited, encoding="utf-8")
        return 1

    with patch.object(shutil, "which", side_effect=_vscode_only_which):
        updated = edit_note_in_vscode(
            "note-123",
            "Create a monitor",
            temp_dir=tmp_path / "edits",
            launch_editor=launch,
        )
    assert updated == edited


def test_which_stub_does_not_leak_vscode_cli_into_other_lookups():
    """Regression: a blanket ``shutil.which`` stub opened real VS Code windows.

    ``patch.object(shutil, "which", return_value="/usr/bin/code")`` resolved
    *every* executable name to the VS Code CLI, so the notes workspace helpers
    ran ``code get_desktop`` instead of ``xdotool get_desktop`` and left a
    phantom untitled ``get_desktop`` tab behind in the repository directory.
    """
    calls: list[list[str]] = []

    def fake_run(argv, **_kwargs):
        calls.append(list(argv))
        raise AssertionError(f"unexpected subprocess launch: {argv}")

    with patch.object(shutil, "which", side_effect=_vscode_only_which):
        assert shutil.which("code") == "/usr/bin/code"
        assert shutil.which("xdotool") is None
        assert current_workspace(run=fake_run) is None
    assert calls == []


def test_edit_note_in_vscode_round_trip_with_mock_launcher(tmp_path):
    received: dict[str, str] = {}

    def launch(argv, cwd):
        received["argv"] = list(argv)
        received["cwd"] = str(cwd)
        edit_path = argv[-1]
        open(edit_path, "w", encoding="utf-8").write("line one\nline two")
        return 0

    updated = edit_note_in_vscode(
        "note-123",
        "seed",
        temp_dir=tmp_path / "edits",
        launch_editor=launch,
    )
    assert updated == "line one\nline two"
    assert received["argv"][0] != ""
    assert "note-123.txt" in received["argv"][-1]


def test_ctrl_e_persists_edited_temp_file_via_shipped_editor(tmp_path):
    """Regression: temp file changed but store text stayed at the seed phrase."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("Create a monitor")
    entry = store.read_entries_sorted()[0]
    overlay = RecordingOverlay()
    edit_dir = tmp_path / "edits"
    edited = (
        "Create me a monitor that once the agent is fired to be used with the "
        "handoff from our program, it will show in the phrase automation too."
    )
    done = threading.Event()

    def launch(argv, cwd):
        Path(argv[-1]).write_text(edited, encoding="utf-8")
        done.set()
        return 0

    editor = partial(
        edit_note_in_vscode,
        temp_dir=edit_dir,
        launch_editor=launch,
    )
    with patch.object(shutil, "which", side_effect=_vscode_only_which):
        controller = NotesModeController(
            store=store,
            translator=__import__("unittest.mock").mock.MagicMock(),
            overlay=overlay,
            external_editor=editor,
        )
        controller.open_for_trigger(ecodes.KEY_DOWN)
        controller.set_external_edit_wakeup(controller.drain_external_edit_completion)
        controller.handle(_event(ecodes.KEY_E), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
        assert done.wait(timeout=2)
        deadline = time.time() + 2
        while time.time() < deadline:
            controller.drain_external_edit_completion()
            persisted = next(
                item for item in store.read_entries_sorted() if item.id == entry.id
            )
            if persisted.text == edited:
                break
            time.sleep(0.01)
    persisted = next(
        item for item in store.read_entries_sorted() if item.id == entry.id
    )
    assert persisted.text == edited


def test_ctrl_e_updates_selected_note_from_mock_editor(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("before")
    entry = store.read_entries_sorted()[0]
    overlay = RecordingOverlay()
    done = threading.Event()
    captured: dict[str, str] = {}

    def editor(note_id, text, logger=None):
        captured["note_id"] = note_id
        captured["text"] = text
        done.set()
        return "edited\nsecond line"

    controller = NotesModeController(
        store=store,
        translator=__import__("unittest.mock").mock.MagicMock(),
        overlay=overlay,
        external_editor=editor,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.set_external_edit_wakeup(controller.drain_external_edit_completion)
    controller.handle(_event(ecodes.KEY_E), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert done.wait(timeout=2)
    assert captured == {"note_id": entry.id, "text": "before"}
    deadline = time.time() + 2
    while time.time() < deadline:
        controller.drain_external_edit_completion()
        if store.read_entries_sorted()[0].text == "edited\nsecond line":
            break
        time.sleep(0.01)
    assert store.read_entries_sorted()[0].text == "edited\nsecond line"


def test_ctrl_e_without_editor_shows_install_message(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("hold")
    overlay = RecordingOverlay()

    controller = NotesModeController(
        store=store,
        translator=__import__("unittest.mock").mock.MagicMock(),
        overlay=overlay,
        external_editor=lambda *_a, **_k: None,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.set_external_edit_wakeup(controller.drain_external_edit_completion)
    controller.handle(_event(ecodes.KEY_E), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    deadline = time.time() + 2
    while time.time() < deadline and not any(
        VSCODE_MISSING_MESSAGE in text for text in overlay.updates
    ):
        controller.drain_external_edit_completion()
        time.sleep(0.01)
    assert any(VSCODE_MISSING_MESSAGE in text for text in overlay.updates)


def test_multiline_note_shows_inline_ellipsis_and_x_expands(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("alpha")
    store.update_text_at(0, "alpha\nbeta\ngamma", multiline=True)
    overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=__import__("unittest.mock").mock.MagicMock(),
        overlay=overlay,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    rendered = overlay.updates[-1]
    assert "▶ alpha" in rendered
    assert COLLAPSED_MULTILINE_PENDING in rendered
    assert "+2 lines" not in rendered
    assert "+1 line" not in rendered
    assert "beta" not in rendered
    assert "gamma" not in rendered
    shipped = format_notes_overlay_text(rendered, _DISPLAY_WRAP)
    assert "▶ alpha ..." in shipped
    controller.handle(_event(ecodes.KEY_X), shift_down=set())
    expanded = overlay.updates[-1]
    assert "  beta" in expanded
    assert "  gamma" in expanded
    controller.handle(_event(ecodes.KEY_X), shift_down=set())
    collapsed = overlay.updates[-1]
    assert "+2 lines" not in collapsed
    assert "  beta" not in collapsed
    assert "▶ alpha ..." in format_notes_overlay_text(collapsed, _DISPLAY_WRAP)


def test_ctrl_e_force_hides_when_inactive_at_completion(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("before")
    overlay = RecordingOverlay()
    done = threading.Event()

    def editor(note_id, text, logger=None):
        done.set()
        return "edited\nsecond line"

    controller = NotesModeController(
        store=store,
        translator=__import__("unittest.mock").mock.MagicMock(),
        overlay=overlay,
        external_editor=editor,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.set_external_edit_wakeup(controller.drain_external_edit_completion)
    controller.handle(_event(ecodes.KEY_E), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert done.wait(timeout=2)
    controller.reset()
    assert not controller.active
    deadline = time.time() + 2
    while time.time() < deadline:
        controller.drain_external_edit_completion()
        if not controller._external_edit_in_progress:
            break
        time.sleep(0.01)
    assert store.read_entries_sorted()[0].text == "edited\nsecond line"
    assert not controller.active
    assert controller.notes == []
    assert overlay.hide_calls >= 1


def test_ctrl_e_hides_browse_overlay_while_vscode_open(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("first")
    overlay = RecordingOverlay()
    started = threading.Event()

    def editor(note_id, text, logger=None):
        started.set()
        time.sleep(0.2)
        return text

    controller = NotesModeController(
        store=store,
        translator=__import__("unittest.mock").mock.MagicMock(),
        overlay=overlay,
        external_editor=editor,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert started.wait(timeout=2)
    assert not controller.active
    assert overlay.hide_calls >= 1


def test_external_edit_blocks_browse_navigation_while_vscode_open(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("first")
    store.add("second")
    overlay = RecordingOverlay()
    started = threading.Event()

    def editor(note_id, text, logger=None):
        started.set()
        time.sleep(0.2)
        return text

    controller = NotesModeController(
        store=store,
        translator=__import__("unittest.mock").mock.MagicMock(),
        overlay=overlay,
        external_editor=editor,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    before = len(overlay.updates)
    controller.handle(_event(ecodes.KEY_E), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert started.wait(timeout=2)
    assert not controller.active
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert len(overlay.updates) == before


def test_esc_and_ctrl_e_share_active_browse_close_helper(tmp_path, monkeypatch):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("before")
    controller = NotesModeController(
        store=store,
        translator=__import__("unittest.mock").mock.MagicMock(),
        overlay=RecordingOverlay(),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    reset_calls: list[bool] = []
    original_reset = controller.reset

    def recording_reset(*, force: bool = False):
        reset_calls.append(force)
        return original_reset(force=force)

    monkeypatch.setattr(controller, "reset", recording_reset)
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert reset_calls == [False]
    assert not controller.active


def test_ctrl_e_save_closes_via_same_reset_flush(tmp_path):
    class RecordingSync:
        def __init__(self):
            self.messages: list[str] = []
            self.end_batch_calls = 0
            self._batch_depth = 0

        def begin_batch(self) -> None:
            self._batch_depth += 1

        def end_batch(self) -> bool:
            if self._batch_depth > 0:
                self._batch_depth -= 1
            self.end_batch_calls += 1
            return True

        def record_change(self, message: str) -> bool:
            if self._batch_depth > 0:
                self.messages.append(message)
            return True

    sync = RecordingSync()
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes", sync=sync)
    store.add("before")
    overlay = RecordingOverlay()
    done = threading.Event()

    def editor(note_id, text, logger=None):
        done.set()
        return "edited\nsecond line"

    controller = NotesModeController(
        store=store,
        translator=__import__("unittest.mock").mock.MagicMock(),
        overlay=overlay,
        external_editor=editor,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert sync._batch_depth == 1
    reset_calls: list[bool] = []
    original_reset = controller.reset

    def recording_reset(*, force: bool = False):
        reset_calls.append(force)
        return original_reset(force=force)

    controller.reset = recording_reset
    controller.set_external_edit_wakeup(controller.drain_external_edit_completion)
    controller.handle(_event(ecodes.KEY_E), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert done.wait(timeout=2)
    deadline = time.time() + 2
    while time.time() < deadline:
        controller.drain_external_edit_completion()
        if not controller.active and sync.end_batch_calls >= 1:
            break
        time.sleep(0.01)
    assert reset_calls == [True]
    assert store.read_entries_sorted()[0].text == "edited\nsecond line"
    assert not controller.active
    assert "Edit note" in sync.messages
    assert sync.end_batch_calls == 1


def test_ctrl_e_close_suppresses_late_browse_updates(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("before")
    inner = RecordingOverlay()
    overlay = NotesSyncBadgeOverlay(NullOverlayController(), config=NotesGitConfig(mode="local"))
    overlay._inner = inner  # type: ignore[attr-defined]
    done = threading.Event()

    def editor(note_id, text, logger=None):
        done.set()
        return "edited"

    controller = NotesModeController(
        store=store,
        translator=__import__("unittest.mock").mock.MagicMock(),
        overlay=overlay,
        external_editor=editor,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert done.wait(timeout=2)
    controller.drain_external_edit_completion()
    updates_after_hide = len(inner.updates)
    controller._refresh_after_mutation(is_history=False)
    assert len(inner.updates) == updates_after_hide
    assert not controller.active


def test_refresh_after_mutation_skips_overlay_when_inactive(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("one")
    store.add("two")
    overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=__import__("unittest.mock").mock.MagicMock(),
        overlay=overlay,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    updates_before = len(overlay.updates)
    controller.reset()
    store.remove_at(0)
    controller._refresh_after_mutation(is_history=False)
    assert len(overlay.updates) == updates_before


def test_multiline_collapses_on_space_select(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("older\nextra-old")
    store.add("newer\nextra-new")
    store.update_text_at(0, "older\nextra-old", multiline=True)
    store.update_text_at(1, "newer\nextra-new", multiline=True)
    overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=__import__("unittest.mock").mock.MagicMock(),
        overlay=overlay,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_X), shift_down=set())
    expanded = overlay.updates[-1]
    assert "  extra-old" in expanded
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    after_select = overlay.updates[-1]
    assert COLLAPSED_MULTILINE_PENDING in after_select
    assert "+1 line" not in after_select
    assert "  extra-new" not in after_select
    assert "▶ newer ..." in format_notes_overlay_text(after_select, _DISPLAY_WRAP)


def test_wide_multiline_first_line_row_has_no_collapsed_marker(tmp_path):
    """A collapsed multiline row shows its first line, never a " ..." marker.

    The row still ends with the right-hand age column, so a first line wide
    enough to reach the wrap width is tail-truncated with a single "…". What
    must never appear is the collapsed-multiline marker or the hidden second
    line.
    """
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    first = "x" * 38
    store.add(first)
    store.update_text_at(0, f"{first}\nsecond line", multiline=True)
    overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=__import__("unittest.mock").mock.MagicMock(),
        overlay=overlay,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    rendered = overlay.updates[-1]
    wrap = 40
    assert COLLAPSED_MULTILINE_PENDING in rendered
    shipped = format_notes_overlay_text(rendered, wrap)
    selected = next(line for line in shipped.splitlines() if line.startswith("▶ "))
    assert selected.startswith(f"▶ {first[:20]}")
    assert " ..." not in selected
    assert selected.count("…") <= 1
    assert "second line" not in shipped
    assert "x-expand" in shipped
    controller.handle(_event(ecodes.KEY_X), shift_down=set())
    expanded = format_notes_overlay_text(overlay.updates[-1], wrap)
    assert "  second line" in expanded


def test_filtered_ctrl_e_updates_the_highlighted_note_by_id(tmp_path):
    """Filtered browse indices must not send Ctrl+E edits to the wrong note."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("alpha")
    store.add("beta")
    store.add("gamma")
    pa = store.add_project("aa", (10, 20, 30))
    pb = store.add_project("bb", (40, 50, 60))
    store.set_project_at(0, pa.id)
    store.set_project_at(1, pb.id)
    overlay = RecordingOverlay()
    captured: dict[str, str] = {}

    def editor(note_id, text, logger=None):
        captured["note_id"] = note_id
        return "beta edited externally"

    controller = NotesModeController(
        store=store,
        translator=__import__("unittest.mock").mock.MagicMock(),
        overlay=overlay,
        external_editor=editor,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down=set())  # filter to bb (beta)
    assert controller.notes == ["beta"]
    controller.set_external_edit_wakeup(controller.drain_external_edit_completion)
    controller.handle(_event(ecodes.KEY_E), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    controller.drain_external_edit_completion()
    beta = next(entry for entry in store.read_entries_sorted() if entry.text.startswith("beta"))
    assert beta.text == "beta edited externally"
    assert captured["note_id"] == beta.id


def test_ctrl_e_persist_failure_surfaces_overlay_warning(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("before")
    overlay = RecordingOverlay()
    done = threading.Event()

    def editor(*_a, **_k):
        done.set()
        return "   "

    controller = NotesModeController(
        store=store,
        translator=__import__("unittest.mock").mock.MagicMock(),
        overlay=overlay,
        external_editor=editor,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.set_external_edit_wakeup(controller.drain_external_edit_completion)
    controller.handle(_event(ecodes.KEY_E), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert done.wait(timeout=2)
    deadline = time.time() + 2
    while time.time() < deadline and not any(
        EXTERNAL_EDIT_PERSIST_FAILED in text for text in overlay.updates
    ):
        controller.drain_external_edit_completion()
        time.sleep(0.01)
    assert any(EXTERNAL_EDIT_PERSIST_FAILED in text for text in overlay.updates)
    assert controller.active
    assert store.read_entries_sorted()[0].text == "before"


def test_multiline_display_helpers():
    text = "first\nsecond\nthird"
    assert note_first_line(text) == "first"
    assert note_extra_line_count(text) == 2
    assert format_extra_lines_hint(2) == "+2 lines"