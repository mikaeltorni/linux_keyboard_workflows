from src.hotkey.notes_agent_launch import AGENT_STARTUP_INSTRUCTIONS
STARTUP_SUFFIX = "\n\n" + AGENT_STARTUP_INSTRUCTIONS

import time
"""Tests for NotesModeController: browse, paginate, compose, select."""

import calendar
import json
import os
import random
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, MagicMock, patch

import pytest
from evdev import ecodes

from src.hotkey.notes_mode import (
    ACC_MAIN_CHECKOUT_WORKTREE_LABEL,
    BRAIN_DUMP_OVERLAY_COLOR,
    CHRONOTYPE_SORT_KEYCODE,
    LAST_EDITED_KEYCODE,
    NOTES_OVERLAY_COLOR,
    NOTIFY_BEFORE_MINUTE_STEP,
    NotesModeController,
    PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV,
    PHRASE_AUTOMATION_NOTES_FILE_ENV,
    TODO_DONE_KEYCODE,
    TODO_QUICK_OVERLAY_COLOR,
    _REASONING_EFFORT_LEVELS,
    _agent_launch_env,
    _default_agent_launcher,
    discover_git_repos,
    is_under_shared_worktrees_store,
    main_checkout_for_path,
    resolve_default_project_checkout,
    sanitize_agent_title,
    visible_rows_for_primary_monitor,
)
from src.hotkey.notes_mode_codex_instance import ACC_CODEX_INSTANCE_ENV
from src.notes.browse_filter import BrowseFilterState
from src.notes.date_phrase import (
    STATUS_OK,
    STATUS_UNPARSED,
    DatePhraseResult,
)
from src.notes.notes_store import TRANSFER_NOTE_SYSTEM_TAG, NotesStore
from src.notes.backup import create_notes_backup
from src.notes.goal_refinement import (
    GoalRefinedNote,
    GoalRefinementProgress,
    GoalRefinementResult,
)
from src.notes.workflow_notifier import CORNER, IN_PROGRESS_RGB, DONE_RGB, WorkflowNotifier
from src.notes.copy_notifier import NotesCopyNotifier
from src.notes.chat_handoff import (
    GOAL_READ_INSTRUCTION,
    NIGHT_MODE_PROMPT_SUFFIX,
    RETRY_CONTEXT_HEADER,
)
from src.notes.card_images import CardImageManager
from src.notes.dispatch_skills import skill_invocation
from src.overlay.notes_display import (
    AGE_COLUMN_GAP,
    AGE_FIELD_WIDTH,
    AI_REWRITTEN_BACKGROUND_HEX,
    BENCHED_BACKGROUND_HEX,
    DEADLINE_BG_ROW_MARKER,
    deadline_background_hex,
    HIDDEN_PROJECT_ROW_MARKER,
    HIDDEN_PROJECT_TEXT_COLOR,
    NOTIFYING_BACKGROUND_HEX,
    PRIORITY_ROW_MARKERS,
    PRIORITY_TEXT_COLORS,
    PROJECT_ROW_MARKER,
    RED_FG_END,
    RED_FG_MARKER,
    TAG_ROW_MARKER,
    TAG_NAME_TERMINATOR,
    build_agent_config_badge,
    build_night_mode_badge,
    build_pin_badge,
    NIGHT_MODE_MARKER,
    PIN_MARKER,
    format_notes_overlay_text,
    format_progress_bar,
    notes_overlay_window_width_px,
    notes_overlay_markup,
    required_content_width_px,
    selected_line_visible_in_viewport,
)
from src.hotkey.notes_help import HELP_SECTIONS
from src.hotkey.notes_keymap import (
    DATE_PHRASE_PROMPT_KEYCODE,
    HELP_KEYCODE,
    HELP_SEARCH_KEYCODE,
)
from tests.test_overlay_helper_placement import _make_reusable_overlay


def _help_catalog_text() -> str:
    """Flatten the F1 hotkey help catalog into one searchable string."""
    return "\n".join(
        "\n".join([section.title] + [f"{e.keys} {e.action}" for e in section.entries])
        for section in HELP_SECTIONS
    )


def _wait_help_render(controller):
    """Wait for the current asynchronous F1 render in a temporary test session.

    Parameters: controller - notes controller owning the worker.
    Returns: None.
    """
    print(f"controller={object.__repr__(controller)}")
    import time
    deadline = time.monotonic() + 5
    while controller._async_help_view._running and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not controller._async_help_view._running, "help render did not finish"
    print(None)


def test_side_menu_push_key_is_documented():
    """The side-menu P binding stays discoverable in the notes F1 catalog."""
    from src.hotkey.notes_keymap import REVIEW_PUSH_KEYCODE

    assert REVIEW_PUSH_KEYCODE == ecodes.KEY_P
    _assert_help_documents("P (side menu)", "without moving the task to Done")


def test_project_menu_shift_v_public_override_is_documented():
    """Shift+V in the project menu stays discoverable in the F1 help catalog."""
    _assert_help_documents("P then Shift+V", "public repo")


def _assert_help_documents(*needles: str) -> None:
    """Assert each fragment appears in the categorized F1 help catalog.

    Keys that used to be crammed into the toolbar hint line now live on the
    F1 help screen, so their coverage is asserted here instead.
    """
    catalog = _help_catalog_text()
    for needle in needles:
        assert needle in catalog, f"missing {needle!r} in the F1 help catalog"


def test_f12_task_split_runs_off_input_thread_and_is_documented(tmp_path):
    from src.notes.task_split import TaskSplitResult

    queued = []
    controller, overlay, store = _controller(tmp_path, notes=["Build a settings page"])
    controller._task_split_thread_runner = queued.append
    service = MagicMock()
    service.generate.return_value = TaskSplitResult("ready", ("Add controls", "Save changes"))
    controller.task_split_service = service
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_F12), shift_down=set())

    assert controller.mode == "task_split"
    assert len(queued) == 1
    service.generate.assert_not_called()
    assert store.read_newest_first() == ["Build a settings page"]
    queued.pop(0)()
    controller.drain_task_split_progress()
    review = overlay.last_update()
    assert "Original task:" in review
    assert "Build a settings page" in review
    assert "2 proposed tasks" in review
    assert "1. Add controls" in review
    assert "2. Save changes" in review
    _assert_help_documents("F12", "split")


def test_backlog_review_visits_all_todos_and_opens_one_split(tmp_path):
    from src.notes.task_split import TaskSplitResult

    controller, overlay, store = _controller(
        tmp_path, notes=["Build settings", "Write docs"], in_progress=["Ongoing"]
    )
    queued = []
    controller._task_split_thread_runner = queued.append
    controller.task_split_service = MagicMock()
    controller.task_split_service.generate.return_value = TaskSplitResult(
        "ready", ("Add controls", "Save settings")
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set(), ctrl_down=True)

    assert controller.mode == "backlog_review"
    assert "1/2" in overlay.last_update()
    assert "Ongoing" not in overlay.last_update()
    _assert_help_documents("Ctrl+F12", "every todo")
    first = controller._backlog_review_ids[0]
    controller.handle(_event(ecodes.KEY_F12), shift_down=set())
    assert controller.mode == "task_split"
    assert len(queued) == 1
    assert store.read_newest_first() == ["Write docs", "Build settings"]
    queued.pop()()
    controller.drain_task_split_progress()
    assert controller._task_split_target.id == first
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "backlog_review"
    assert "1/2" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert "2/2" in overlay.last_update()


def test_backlog_review_passes_project_to_split_worker(tmp_path):
    from src.notes.task_split import TaskSplitResult

    controller, overlay, store = _controller(tmp_path, notes=["Build settings"])
    project = store.add_project("Widget", (20, 30, 40))
    entry = store.read_entries_sorted()[0]
    store.set_project_by_id(entry.id, project.id)
    queued = []
    controller._task_split_thread_runner = queued.append
    controller.task_split_service = MagicMock()
    controller.task_split_service.generate.return_value = TaskSplitResult(
        "ready", ("Add controls", "Save settings")
    )
    controller.project_prompt_service = MagicMock()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set(), ctrl_down=True)
    assert "Project: Widget" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_F12), shift_down=set())
    queued.pop()()

    kwargs = controller.task_split_service.generate.call_args.kwargs
    assert kwargs["project"].id == project.id
    assert kwargs["stores"]["Todo"] is store
    assert kwargs["project_prompt_service"] is controller.project_prompt_service


def test_focused_in_progress_window_marks_and_selects_its_note(tmp_path):
    from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup

    controller, overlay, _store = _controller(
        tmp_path, notes=["Todo item"], in_progress=["Focused agent"]
    )
    focused_entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_focused_note_id_provider(lambda: focused_entry.id)

    controller.enter_view(from_top=False, paginated=False)

    plain, markup = notes_overlay_markup(
        format_notes_overlay_text(overlay.last_update(), 160)
    )
    focused_row = next(line for line in plain.splitlines() if "Focused agent" in line)
    todo_row = next(line for line in plain.splitlines() if "Todo item" in line)
    assert "┃" in focused_row
    assert "┃" not in todo_row
    assert "#00ffe6" in markup
    assert controller._entry_at_unified_index(controller.cursor).id == focused_entry.id


def test_focused_window_change_moves_notes_caret_to_new_note(tmp_path):
    controller, _overlay, _store = _controller(
        tmp_path, in_progress=["First agent", "Second agent"]
    )
    entries = controller.in_progress_store.read_entries_sorted()
    focused_id = [entries[0].id]
    controller.set_focused_note_id_provider(lambda: focused_id[0])

    controller.enter_view(from_top=True, paginated=False)
    focused_id[0] = entries[1].id
    controller.request_focused_note_refresh()
    controller.drain_focused_note_refresh()

    assert controller._entry_at_unified_index(controller.cursor).id == entries[1].id


def test_notes_open_at_top_when_focus_has_no_active_note(tmp_path):
    controller, _overlay, _store = _controller(
        tmp_path, notes=["Todo item"], in_progress=["Agent item"]
    )
    controller.set_focused_note_id_provider(lambda: None)

    controller.enter_view(from_top=False, paginated=False)

    assert controller.cursor == 0
    assert controller._entry_at_unified_index(controller.cursor).text == "Agent item"


def test_backlog_review_refines_one_task_then_advances(tmp_path):
    from src.notes.goal_refinement import GoalRefinedNote, GoalRefinementResult
    import shutil

    controller, overlay, store = _controller(tmp_path, notes=["First", "Second"])
    queued = []
    controller._goal_refinement_thread_runner = queued.append
    controller._notes_backup = lambda source: shutil.copy2(source, tmp_path / "review-backup.json")
    service = MagicMock()
    controller.goal_refinement_service = service
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set(), ctrl_down=True)
    first = controller._backlog_review_ids[0]
    service.generate.return_value = GoalRefinementResult(
        "ready", refined_notes=(GoalRefinedNote(first, "First clarified"),)
    )
    controller.handle(_event(ecodes.KEY_F8), shift_down=set())
    assert controller.mode == "goal_refinement"
    assert controller._goal_refinement_targets[0].id == first
    assert len(queued) == 1
    assert {entry.text for entry in store.read_entries_sorted()} == {"First", "Second"}
    queued.pop()()
    controller.drain_goal_refinement_progress()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    queued.pop()()
    controller.drain_goal_refinement_progress()
    assert controller.mode == "backlog_review"
    assert "2/2" in overlay.last_update()
    assert {entry.text for entry in store.read_entries_sorted()} == {
        "First", "First clarified"
    }


def test_backlog_review_accepts_split_then_marks_parent_unavailable(tmp_path):
    from src.notes.task_split import TaskSplitResult
    import shutil

    controller, overlay, store = _controller(tmp_path, notes=["Build settings", "Write docs"])
    queued = []
    controller._task_split_thread_runner = queued.append
    controller._notes_backup = lambda source: shutil.copy2(source, tmp_path / "split-backup.json")
    controller.task_split_service = MagicMock()
    controller.task_split_service.generate.return_value = TaskSplitResult(
        "ready", ("Add controls", "Save settings")
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set())
    queued.pop()()
    controller.drain_task_split_progress()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    queued.pop()()
    controller.drain_task_split_progress()

    assert controller.mode == "backlog_review"
    assert "2/2" in overlay.last_update()
    assert {entry.text for entry in store.read_entries_sorted()} == {
        "Build settings", "Add controls", "Save settings"
    }
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert "split or moved" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_F12), shift_down=set())
    assert controller.mode == "backlog_review"


def test_backlog_review_can_cancel_one_generation_and_start_next(tmp_path):
    from src.notes.goal_refinement import GoalRefinedNote, GoalRefinementResult

    controller, overlay, store = _controller(tmp_path, notes=["First", "Second"])
    queued = []
    controller._goal_refinement_thread_runner = queued.append
    service = MagicMock()
    controller.goal_refinement_service = service
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set(), ctrl_down=True)
    first, second = controller._backlog_review_ids
    controller.handle(_event(ecodes.KEY_F8), shift_down=set())
    old_run = queued.pop()
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "backlog_review"
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    controller.handle(_event(ecodes.KEY_F8), shift_down=set())
    new_run = queued.pop()
    service.generate.side_effect = [
        GoalRefinementResult("ready", refined_notes=(GoalRefinedNote(second, "Second ready"),)),
        GoalRefinementResult("ready", refined_notes=(GoalRefinedNote(first, "First stale"),)),
    ]
    new_run()
    old_run()
    controller.drain_goal_refinement_progress()
    assert controller._goal_refinement_targets[0].id == second
    assert "Second ready" in overlay.last_update()
    assert "First stale" not in overlay.last_update()
    assert {item.text for item in store.read_entries_sorted()} == {"First", "Second"}


def test_f12_task_split_ignores_stale_generation_after_cancel(tmp_path):
    from src.notes.task_split import TaskSplitResult

    queued = []
    controller, overlay, _store = _controller(tmp_path, notes=["Build settings"])
    controller._task_split_thread_runner = queued.append
    service = MagicMock()
    service.generate.side_effect = [
        TaskSplitResult("ready", ("New one", "New two")),
        TaskSplitResult("ready", ("Old one", "Old two")),
    ]
    controller.task_split_service = service
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set())
    old_run = queued.pop()
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_F12), shift_down=set())
    new_run = queued.pop()
    new_run()
    old_run()
    controller.drain_task_split_progress()

    assert "New one" in overlay.last_update()
    assert "Old one" not in overlay.last_update()


def test_task_split_r_opens_centered_reprompt_and_regenerates(tmp_path):
    from src.notes.task_split import TaskSplitResult

    queued = []
    popup = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["Build settings"],
        confirm_overlay=popup,
    )
    controller._task_split_thread_runner = queued.append
    service = MagicMock()
    service.generate.side_effect = [
        TaskSplitResult("ready", ("Add controls", "Save changes")),
        TaskSplitResult("ready", ("Design fields", "Add a11y", "Test fields")),
    ]
    controller.task_split_service = service
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set())
    queued.pop(0)()
    controller.drain_task_split_progress()

    controller.handle(_event(ecodes.KEY_R), shift_down=set())

    assert controller.mode == "task_split_prompt"
    assert ("show", "", True) in popup.calls
    assert "Revise task split" in popup.last_update()
    _type(controller, "split into more tasks")
    assert "split into more tasks" in popup.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "task_split"
    assert popup.calls[-1] == ("hide",)
    assert len(queued) == 1
    assert store.read_newest_first() == ["Build settings"]
    queued.pop(0)()
    controller.drain_task_split_progress()

    service.generate.assert_called_with(
        controller._task_split_target,
        instructions="split into more tasks",
    )
    review = overlay.last_update()
    assert "3 proposed tasks" in review
    assert "Add a11y" in review


def test_task_split_reprompt_escape_keeps_current_proposal(tmp_path):
    from src.notes.task_split import TaskSplitResult

    queued = []
    popup = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["Parent"], confirm_overlay=popup
    )
    controller._task_split_thread_runner = queued.append
    controller.task_split_service = MagicMock()
    controller.task_split_service.generate.return_value = TaskSplitResult(
        "ready", ("Child one", "Child two")
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set())
    queued.pop(0)()
    controller.drain_task_split_progress()
    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    _type(controller, "discard this")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "task_split"
    assert "Child one" in overlay.last_update()
    assert store.read_newest_first() == ["Parent"]
    assert not queued


class RecordingOverlay:
    """Overlay double recording lifecycle and text calls in order."""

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

    def last_update(self):
        for call in reversed(self.calls):
            if call[0] == "update":
                return call[1]
        return None

    @property
    def updates(self):
        """All update texts in call order."""
        return [call[1] for call in self.calls if call[0] == "update"]


_TYPING_KEYS = {
    ecodes.KEY_A: "a",
    ecodes.KEY_B: "b",
    ecodes.KEY_C: "c",
    ecodes.KEY_D: "d",
    ecodes.KEY_E: "e",
    ecodes.KEY_F: "f",
    ecodes.KEY_G: "g",
    ecodes.KEY_H: "h",
    ecodes.KEY_I: "i",
    ecodes.KEY_J: "j",
    ecodes.KEY_K: "k",
    ecodes.KEY_L: "l",
    ecodes.KEY_M: "m",
    ecodes.KEY_N: "n",
    ecodes.KEY_O: "o",
    ecodes.KEY_P: "p",
    ecodes.KEY_Q: "q",
    ecodes.KEY_R: "r",
    ecodes.KEY_S: "s",
    ecodes.KEY_T: "t",
    ecodes.KEY_U: "u",
    ecodes.KEY_V: "v",
    ecodes.KEY_W: "w",
    ecodes.KEY_X: "x",
    ecodes.KEY_Y: "y",
    ecodes.KEY_Z: "z",
    ecodes.KEY_SPACE: " ",
}


def _event(code, value=1):
    event = MagicMock()
    event.type = ecodes.EV_KEY
    event.code = code
    event.value = value
    return event


_SHIFT = {ecodes.KEY_LEFTSHIFT}


class WorkflowRecordingOverlay(RecordingOverlay):
    """Recording overlay that also implements set_position for workflow toasts."""

    def set_position(self, position):
        self.calls.append(("set_position", position))

    def present_corner_toast(self, text, *, corner="top-right", color=None):
        if color:
            self.calls.append(("set_color", color))
        self.set_position(corner)
        self.update(text)


def _workflow_notifier():
    return WorkflowNotifier(WorkflowRecordingOverlay(), hide_seconds=0.2)


def _controller(
    tmp_path,
    notes=(),
    in_progress=(),
    blocked=(),
    scheduled=(),
    history=(),
    done=(),
    with_done_store=True,
    with_in_progress_store=True,
    with_blocked_store=True,
    with_scheduled_store=True,
    workflow_notifier=None,
    clipboard_manager=None,
    copy_notifier=None,
    confirm_overlay=None,
    image_manager=None,
    model_catalog_path=None,
    model_catalog_save_runner=None,
    project_prompt_service=None,
    project_prompt_thread_runner=None,
    project_export_compress_service=None,
    project_export_thread_runner=None,
    job_coordinator=None,
    goal_refinement_service=None,
    goal_refinement_thread_runner=None,
    brain_dump_service=None,
    brain_dump_thread_runner=None,
    project_rename_service=None,
    project_rename_thread_runner=None,
    notes_backup=None,
    review_controller=None,
):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    for note in notes:
        store.add(note)
    in_progress_store = None
    if with_in_progress_store:
        in_progress_store = NotesStore(path=path, collection="in_progress_notes")
        for note in in_progress:
            in_progress_store.add(note)
    blocked_store = None
    if with_blocked_store:
        blocked_store = NotesStore(path=path, collection="blocked_notes")
        for note in blocked:
            blocked_store.add(note)
    scheduled_store = None
    if with_scheduled_store:
        scheduled_store = NotesStore(path=path, collection="scheduled_notes")
        for note in scheduled:
            scheduled_store.add(note)
    history_store = NotesStore(path=path, collection="used_notes", max_entries=200)
    for note in history:
        history_store.add(note)
    # When a done store is configured, Home surfaces the done view; the used
    # history is only reachable from Home when no done store exists.
    done_store = None
    if with_done_store:
        done_store = NotesStore(path=path, collection="done_notes", max_entries=200)
        for note in done:
            done_store.add(note)
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=overlay,
        in_progress_store=in_progress_store,
        blocked_store=blocked_store,
        scheduled_store=scheduled_store,
        history_store=history_store,
        done_store=done_store,
        workflow_notifier=workflow_notifier,
        clipboard_manager=clipboard_manager,
        copy_notifier=copy_notifier,
        confirm_overlay=confirm_overlay,
        image_manager=image_manager,
        model_catalog_path=model_catalog_path,
        model_catalog_save_runner=model_catalog_save_runner,
        project_prompt_service=project_prompt_service,
        project_prompt_thread_runner=project_prompt_thread_runner,
        project_export_compress_service=project_export_compress_service,
        project_export_thread_runner=project_export_thread_runner,
        job_coordinator=job_coordinator,
        goal_refinement_service=goal_refinement_service,
        goal_refinement_thread_runner=goal_refinement_thread_runner,
        brain_dump_service=brain_dump_service,
        brain_dump_thread_runner=brain_dump_thread_runner,
        project_rename_service=project_rename_service,
        project_rename_thread_runner=project_rename_thread_runner,
        notes_backup=notes_backup,
        review_controller=review_controller,
        session_open_thread_runner=lambda target: target(),
        # Run the duplicate scan inline so renders are deterministic; the app
        # injects a real worker thread.
        live_dupe_thread_runner=lambda target: target(),
    )
    return controller, overlay, store


def _type(controller, text):
    reverse = {char: code for code, char in _TYPING_KEYS.items()}
    for char in text:
        controller.handle(_event(reverse[char]), shift_down=set())


def test_unpushed_overview_hotkey_reuses_parallel_prefetch(tmp_path):
    """Reuse the existing local-only repository scan and its completed recap.

    Parameters: tmp_path - isolated Notes document.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.hotkey.notes_keymap import UNPUSHED_OVERVIEW_KEYCODE
    from src.notes.project_unpushed import UnpushedRepoSummary
    from src.overlay.notes_display import format_visibility_indicator

    assert UNPUSHED_OVERVIEW_KEYCODE == ecodes.KEY_U
    assert any(
        entry.keys == "Ctrl+Shift+U"
        for section in HELP_SECTIONS for entry in section.entries
    )
    controller, overlay, _ = _controller(tmp_path, notes=["keep"])
    workers = []
    controller._unpushed_push_thread_runner = workers.append
    controller.open_for_trigger(ecodes.KEY_DOWN)
    row = UnpushedRepoSummary(
        "Example", "/repo", "owner/repo", "private", "main", "origin/main",
        2, 1, "abc123 2026-01-01 12:00:00 +0000 latest", False,
    )
    with patch("src.hotkey.notes_mode_push.scan_unpushed_repos", return_value=(row,)):
        controller.handle(_event(ecodes.KEY_U), shift_down=_SHIFT, ctrl_down=True)
        assert controller.mode == "unpushed_overview"
        assert len(workers) == 1
        assert "scanning" in overlay.updates[-1]
        controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
        assert controller.mode == "view"
        workers.pop()()
        assert controller._unpushed_overview_ready is False

        controller.handle(_event(ecodes.KEY_U), shift_down=_SHIFT, ctrl_down=True)
        assert controller.mode == "unpushed_overview"
        assert len(workers) == 1
        workers.pop()()
        assert format_visibility_indicator("private") in overlay.updates[-1]
        assert "local-only 2" in overlay.updates[-1]
        assert "↓1" in overlay.updates[-1]
        assert "latest" in overlay.updates[-1]
        controller.handle(_event(ecodes.KEY_F1), shift_down=set())
        controller.handle(_event(ecodes.KEY_F1), shift_down=set())
        assert controller.mode == "unpushed_overview"
        assert format_visibility_indicator("private") in overlay.updates[-1]
        controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
        assert controller.mode == "view"
        controller.handle(_event(ecodes.KEY_U), shift_down=_SHIFT, ctrl_down=True)
        assert controller.mode == "unpushed_overview"
        assert workers == []
        assert format_visibility_indicator("private") in overlay.updates[-1]
        controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
        assert controller.mode == "view"

    print(None)


def test_unpushed_overview_uses_project_menu_visibility_colors(tmp_path):
    """Private, public and unknown rows use the shared project-menu markers."""
    from src.notes.project_unpushed import UnpushedRepoSummary
    from src.overlay.notes_display import (
        PRIVATE_VIS_TEXT_COLOR,
        PUBLIC_VIS_TEXT_COLOR,
        UNKNOWN_VIS_TEXT_COLOR,
        format_visibility_indicator,
    )

    controller, _overlay, _store = _controller(tmp_path)
    controller._unpushed_overview_loading = False
    controller._unpushed_overview_rows = tuple(
        UnpushedRepoSummary(
            name, f"/{name}", name, visibility, "main", "origin/main",
            1, 0, "abc123 2026-01-01 latest", False,
        )
        for name, visibility in (
            ("Private", "private"),
            ("Public", "public"),
            ("Unknown", "unknown"),
        )
    )

    rendered = controller._render_unpushed_overview()
    for visibility in ("private", "public", "unknown"):
        assert format_visibility_indicator(visibility) in rendered
    plain, markup = notes_overlay_markup(rendered)
    for label, color in (
        ("private", PRIVATE_VIS_TEXT_COLOR),
        ("public", PUBLIC_VIS_TEXT_COLOR),
        ("unknown", UNKNOWN_VIS_TEXT_COLOR),
    ):
        assert f"[{label}]" in plain
        assert f'<span foreground="{color}">[{label}]</span>' in markup


class _QueuedGoalRefinementService:
    """Return queued clarification/final results from background test workers."""

    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def generate(self, **kwargs):
        self.calls.append(kwargs)
        callback = kwargs["progress_callback"]
        callback(GoalRefinementProgress(55, "Qwen Flash is improving the selected notes…"))
        return self.results.pop(0)


# -- Opening triggers -------------------------------------------------------

def test_section_down_opens_list_at_top(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["old", "mid", "new"])
    decision = controller.open_for_trigger(ecodes.KEY_DOWN)
    assert decision == (False, None, None)
    assert controller.active is True
    assert controller.mode == "view"
    assert controller.cursor == 0  # newest at top
    assert ("set_color", controller.overlay.calls[0][1]) == overlay.calls[0]
    assert "▶ new" in overlay.last_update()


def test_section_up_opens_list_at_bottom(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["old", "mid", "new"])
    controller.open_for_trigger(ecodes.KEY_UP)
    assert controller.cursor == 2  # oldest at bottom
    assert "▶ old" in overlay.last_update()


def test_i_opens_card_image_manager_and_delete_requires_confirmation(tmp_path):
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["card"], confirm_overlay=confirm
    )
    entry = store.read_entries_sorted()[0]
    assert store.add_image_by_id(entry.id, "b" * 32 + ".png")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # Untagged note: plain I still opens images.
    controller.handle(_event(ecodes.KEY_I), shift_down=set())

    assert controller.mode == "images"
    assert "🖼 card images" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.mode == "image_confirm"
    assert "remove image" in confirm.last_update()


def test_main_list_i_compresses_selected_note_project(tmp_path):
    """Main browse I exports the selected note's project (not only projects menu)."""
    from src.notes.project_export import ProjectExportCompressResult

    queued: list[object] = []
    clipboard = MagicMock()
    clipboard.write_text.return_value = True
    compress = MagicMock()
    compress.compress.return_value = ProjectExportCompressResult(
        "ok",
        "# Key features\n\n- Shipped export\n",
        note_count=2,
        status_counts=[("Done", 2)],
    )
    controller, overlay, store = _controller(
        tmp_path,
        notes=["tagged task"],
        clipboard_manager=clipboard,
        project_export_compress_service=compress,
        project_export_thread_runner=queued.append,
    )
    project = store.add_project("PhraseAutomation", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.mode == "view"

    controller.handle(_event(ecodes.KEY_I), shift_down=set())

    assert controller.mode == "project_export"
    assert "project features export" in overlay.last_update().lower()
    assert len(queued) == 1
    compress.compress.assert_not_called()
    queued[0]()
    controller.drain_project_export_progress()
    compress.compress.assert_called_once()
    call_project = compress.compress.call_args.args[0]
    assert call_project.id == project.id
    clipboard.write_text.assert_called_once()
    assert "Shipped export" in clipboard.write_text.call_args.args[0]


def test_main_list_ctrl_i_raw_history_for_selected_project(tmp_path):
    """Main browse Ctrl+I copies full raw history without calling the compressor."""
    queued: list[object] = []
    clipboard = MagicMock()
    clipboard.write_text.return_value = True
    compress = MagicMock()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["active idea"],
        done=["shipped feature"],
        history=["pasted checklist"],
        clipboard_manager=clipboard,
        project_export_compress_service=compress,
        project_export_thread_runner=queued.append,
    )
    project = store.add_project("Web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.done_store.set_project_at(0, project.id)
    controller.history_store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_I), shift_down=set(), ctrl_down=True)

    assert controller.mode == "view"
    assert len(queued) == 1
    queued[0]()
    compress.compress.assert_not_called()
    document = clipboard.write_text.call_args.args[0]
    assert document.startswith("# Project notes: Web")
    assert "pasted checklist" in document
    assert "## History" in document


def test_main_list_shift_i_opens_images_even_when_project_tagged(tmp_path):
    """Shift+I always opens the image manager, including on project-tagged notes."""
    controller, overlay, store = _controller(tmp_path, notes=["tagged card"])
    project = store.add_project("Web", (1, 2, 3))
    store.set_project_at(0, project.id)
    entry = store.read_entries_sorted()[0]
    assert store.add_image_by_id(entry.id, "a" * 32 + ".png")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(
        _event(ecodes.KEY_I),
        shift_down={ecodes.KEY_LEFTSHIFT},
    )

    assert controller.mode == "images"
    assert "🖼 card images" in overlay.last_update()


def test_compose_plain_i_types_but_ctrl_i_opens_draft_image_manager(tmp_path):
    controller, _, _ = _controller(tmp_path)
    controller.enter_compose()

    controller.handle(_event(ecodes.KEY_I), shift_down=set())
    assert controller._editor.buffer == "i"
    controller.handle(_event(ecodes.KEY_I), shift_down=set(), ctrl_down=True)
    assert controller.mode == "images"
    assert controller._editor.buffer == "i"


def test_image_manager_payload_contains_thumbnail_path_for_attached_card(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["card"])
    entry = store.read_entries_sorted()[0]
    image_name = "c" * 32 + ".png"
    assert store.add_image_by_id(entry.id, image_name)
    manager = CardImageManager(notes_path=store.path)
    manager.path_for(image_name).parent.mkdir(parents=True, exist_ok=True)
    manager.path_for(image_name).write_bytes(b"png")
    controller.image_manager = manager
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # Untagged note uses plain I for images (project-tagged notes use Shift+I).
    controller.handle(_event(ecodes.KEY_I), shift_down=set())

    assert str(manager.path_for(image_name)) in overlay.last_update()


def test_section_wheel_down_opens_list_at_top(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["old", "mid", "new"])
    controller.open_for_wheel("down")
    assert controller.active is True
    assert controller.mode == "view"
    assert controller.cursor == 0
    assert "▶ new" in overlay.last_update()


def test_section_wheel_up_opens_list_at_bottom(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["old", "mid", "new"])
    controller.open_for_wheel("up")
    assert controller.cursor == 2
    assert "▶ old" in overlay.last_update()


def test_due_schedule_promotes_and_launches_configured_agent(tmp_path):
    """Verify Notes launch behavior with explicit startup instructions.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, store = _controller(tmp_path)
    store.add(
        "run this",
        schedule_duration="00:00:01",
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="high",
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append((argv, cwd, extra_env))
    entry = store.read_entries_sorted()[0]

    assert controller.run_due_schedules(entry.schedule_due_at()) == 1
    assert store.read_entries_sorted() == []
    promoted = controller.in_progress_store.read_entries_sorted()[0]
    assert promoted.schedule_duration is None
    assert promoted.schedule_started_at is None
    assert launched[0][0] == ["ca", "-gpt-6-astra", "-h", "run this" + STARTUP_SUFFIX]
    assert launched[0][2][PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV] == entry.id
    print(None)


def test_due_schedule_without_model_stays_visible_with_warning(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    store.add("needs model", schedule_duration="00:00:01", agent_harness="ca")
    entry = store.read_entries_sorted()[0]

    assert controller.run_due_schedules(entry.schedule_due_at()) == 0
    cleared = store.read_entries_sorted()[0]
    assert cleared.schedule_duration is None
    assert cleared.schedule_started_at is None
    controller.enter_view(from_top=True, paginated=False)
    overlay_text = overlay.last_update()
    assert "Sch:" not in overlay_text
    assert "00:00:00" not in overlay_text


def test_oa_schedule_uses_fixed_model_without_a_warning(tmp_path):
    """Verify launch operands and startup instructions remain intact.

    Parameters: tmp_path - isolated test fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, store = _controller(tmp_path)
    store.add("run through oa", schedule_duration="00:00:01", agent_harness="oa")
    entry = store.read_entries_sorted()[0]
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)

    controller.enter_view(from_top=True, paginated=False)
    assert "⚠ model" not in overlay.last_update()
    assert controller.run_due_schedules(entry.schedule_due_at()) == 1
    assert launched[0][0] == "oa"
    assert launched[0][-1] == "run through oa" + STARTUP_SUFFIX
    print(None)


def test_scheduled_priority_row_keeps_its_priority_color(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    store.add("important", schedule_duration="01:00:00", priority="high")

    controller.enter_view(from_top=True, paginated=False)
    _plain, markup = notes_overlay_markup(overlay.last_update())
    assert PRIORITY_TEXT_COLORS["high"] in markup


class _FakeResetProvider:
    """Test double for ResetScheduleProvider returning a fixed reset instant."""

    def __init__(self, reset_at=None, cli_map=None):
        self._reset_at = reset_at
        self._cli_map = cli_map or {
            "ca": "codex",
            "cca": "claude_code",
            "ga": "grok",
            "oa": "openrouter",
        }

    def installed(self):
        return True

    def cli_for_harness(self, harness):
        return self._cli_map.get(harness or "")

    def next_reset_for(self, harness, now=None, codex_instance=None):
        self.last_codex_instance = codex_instance
        return self._reset_at


def _open_and_press_r(controller):
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_R), shift_down=set())


def test_r_arms_selected_note_for_the_minute_after_next_reset(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    store.add("ship it", agent_harness="ca", agent_model="gpt-6-astra", agent_effort="high")
    reset_at = datetime.now(timezone.utc) + timedelta(hours=2, minutes=17, seconds=42)
    controller.set_reset_schedule_provider(_FakeResetProvider(reset_at=reset_at))

    _open_and_press_r(controller)

    scheduled = controller.scheduled_store.read_entries_sorted()
    assert len(scheduled) == 1
    assert store.read_entries_sorted() == []
    due = scheduled[0].schedule_due_at()
    expected = reset_at.replace(second=0, microsecond=0) + timedelta(minutes=1)
    assert abs((due - expected).total_seconds()) < 5


def _arming_status(path, now):
    """Write a snapshot where CX1 resets in 1h and CX3's week resets in 4h."""
    cx1_reset = int(now.timestamp()) + 3600
    cx3_week = int(now.timestamp()) + 4 * 3600
    path.write_text(
        json.dumps(
            {
                "clis": {
                    "codex": {
                        "selected": 1,
                        "windows": [
                            {"label": "5h", "used_percent": 100, "resets_at": cx1_reset}
                        ],
                        "instances": [
                            {
                                "id": 1,
                                "selected": True,
                                "windows": [
                                    {
                                        "label": "5h",
                                        "used_percent": 100,
                                        "resets_at": cx1_reset,
                                    }
                                ],
                            },
                            {
                                "id": 2,
                                "windows": [
                                    {
                                        "label": "5h",
                                        "used_percent": 0,
                                        "resets_at": int(now.timestamp()) + 900,
                                    }
                                ],
                            },
                            {
                                "id": 3,
                                "windows": [
                                    {
                                        "label": "5h",
                                        "used_percent": 0,
                                        "resets_at": int(now.timestamp()) + 1800,
                                    },
                                    {
                                        "label": "week",
                                        "used_percent": 100,
                                        "resets_at": cx3_week,
                                    },
                                ],
                            },
                        ],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    return cx3_week


def _assert_scheduled_at(controller, reset_epoch):
    scheduled = controller.scheduled_store.read_entries_sorted()
    assert len(scheduled) == 1
    expected = datetime.fromtimestamp(reset_epoch, tz=timezone.utc).replace(
        second=0, microsecond=0
    ) + timedelta(minutes=1)
    assert abs((scheduled[0].schedule_due_at() - expected).total_seconds()) < 5


def test_r_arms_from_the_note_cx_instead_of_cx1(tmp_path):
    """A note CX supplies the reset; top-level CX1 windows do not."""
    from src.notes.reset_schedule import ResetScheduleProvider

    controller, _overlay, store = _controller(tmp_path)
    project = store.add_project("web", (10, 20, 30))
    store.set_project_codex_instance(project.id, 2)
    store.add(
        "ship it",
        agent_harness="ca",
        agent_model="gpt-6-astra",
        project=project.id,
    )
    entry = store.read_entries_sorted()[0]
    store.update_agent_codex_instance_by_id(entry.id, 3)
    now = datetime.now(timezone.utc)
    status = tmp_path / "status.json"
    cx3_week = _arming_status(status, now)
    controller.set_reset_schedule_provider(ResetScheduleProvider(status_path=status))

    _open_and_press_r(controller)

    _assert_scheduled_at(controller, cx3_week)


def test_r_arms_from_the_project_cx_when_the_note_has_none(tmp_path):
    from src.notes.reset_schedule import ResetScheduleProvider

    controller, _overlay, store = _controller(tmp_path)
    project = store.add_project("web", (10, 20, 30))
    store.set_project_codex_instance(project.id, 3)
    store.add(
        "ship it",
        agent_harness="ca",
        agent_model="gpt-6-astra",
        project=project.id,
    )
    now = datetime.now(timezone.utc)
    status = tmp_path / "status.json"
    cx3_week = _arming_status(status, now)
    controller.set_reset_schedule_provider(ResetScheduleProvider(status_path=status))

    _open_and_press_r(controller)

    _assert_scheduled_at(controller, cx3_week)


def test_r_without_a_cx_uses_the_account_with_the_most_room(tmp_path):
    from src.notes.reset_schedule import ResetScheduleProvider

    controller, _overlay, store = _controller(tmp_path)
    store.add("ship it", agent_harness="ca", agent_model="gpt-6-astra")
    now = datetime.now(timezone.utc)
    cx1_reset = int(now.timestamp()) + 3600
    cx2_reset = int(now.timestamp()) + 6 * 3600
    status = tmp_path / "status.json"
    status.write_text(
        json.dumps(
            {
                "clis": {
                    "codex": {
                        "selected": 1,
                        "windows": [
                            {"label": "5h", "used_percent": 100, "resets_at": cx1_reset}
                        ],
                        "instances": [
                            {
                                "id": 1,
                                "windows": [
                                    {"label": "5h", "used_percent": 0, "resets_at": cx1_reset},
                                    {
                                        "label": "week",
                                        "used_percent": 90,
                                        "resets_at": cx1_reset + 86400,
                                    },
                                ],
                            },
                            {
                                "id": 2,
                                "windows": [
                                    {"label": "5h", "used_percent": 40, "resets_at": cx2_reset},
                                    {
                                        "label": "week",
                                        "used_percent": 10,
                                        "resets_at": cx2_reset + 86400,
                                    },
                                ],
                            },
                        ],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    controller.set_reset_schedule_provider(ResetScheduleProvider(status_path=status))

    _open_and_press_r(controller)

    _assert_scheduled_at(controller, cx2_reset)


def test_r_arming_supports_resets_more_than_24_hours_away(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    store.add("weekly", agent_harness="cca", agent_model="opus 1m")
    reset_at = datetime.now(timezone.utc) + timedelta(days=5, hours=3)
    controller.set_reset_schedule_provider(_FakeResetProvider(reset_at=reset_at))

    _open_and_press_r(controller)

    scheduled = controller.scheduled_store.read_entries_sorted()
    assert len(scheduled) == 1
    # A multi-day duration is stored and parses back (no 24h cap on the timer).
    assert scheduled[0].schedule_duration_value() > timedelta(hours=24)
    expected = reset_at.replace(second=0, microsecond=0) + timedelta(minutes=1)
    assert abs((scheduled[0].schedule_due_at() - expected).total_seconds()) < 5


def test_r_without_model_shows_red_warning_and_does_not_arm(tmp_path):
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["no model here"], confirm_overlay=confirm
    )
    controller.set_reset_schedule_provider(
        _FakeResetProvider(reset_at=datetime.now(timezone.utc) + timedelta(hours=1))
    )

    _open_and_press_r(controller)

    assert "select a model" in confirm.last_update()
    assert confirm.calls[-2][0] == "show"  # centered danger popup was shown
    assert controller.scheduled_store.read_entries_sorted() == []
    # The next key press dismisses the transient warning.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert ("hide",) in confirm.calls


def test_r_without_reset_data_warns_about_missing_reset_time(tmp_path):
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(tmp_path, confirm_overlay=confirm)
    store.add("codex task", agent_harness="ca", agent_model="gpt-6-astra")
    controller.set_reset_schedule_provider(_FakeResetProvider(reset_at=None))

    _open_and_press_r(controller)

    assert "no rate-limit reset time available for codex" in confirm.last_update()
    assert controller.scheduled_store.read_entries_sorted() == []


def test_r_again_disarms_an_armed_note(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    store.add("toggle me", agent_harness="ca", agent_model="gpt-6-astra")
    controller.set_reset_schedule_provider(
        _FakeResetProvider(reset_at=datetime.now(timezone.utc) + timedelta(hours=1))
    )

    _open_and_press_r(controller)
    assert len(controller.scheduled_store.read_entries_sorted()) == 1

    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    assert controller.scheduled_store.read_entries_sorted() == []
    remaining = store.read_entries_sorted()
    assert len(remaining) == 1
    assert remaining[0].schedule_duration_value() is None


def test_r_reset_schedule_is_documented_in_the_help_catalog(tmp_path):
    """R only acts with a provider wired, and F1 documents what it does.

    The toolbar hint no longer advertises R (the compact line points at F1
    instead), so the discoverability contract lives in the help catalog.
    """
    controller, overlay, store = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "r-reset-sched" not in overlay.last_update()

    controller.set_reset_schedule_provider(_FakeResetProvider())
    controller.enter_view(from_top=True, paginated=False)
    assert "r-reset-sched" not in overlay.last_update()
    _assert_help_documents("schedule for this CX, else the fullest CX (CX1 if reset)")


def test_r_is_inert_when_no_provider_is_wired(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    store.add("x", agent_harness="ca", agent_model="gpt-6-astra")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_R), shift_down=set())

    assert controller.scheduled_store.read_entries_sorted() == []
    assert store.read_entries_sorted()[0].schedule_duration_value() is None


def test_section_left_opens_compose(tmp_path):
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    assert controller.active is True
    assert controller.mode == "compose"
    assert overlay.last_update().startswith("📝")
    # An empty buffer must not render a stray space in front of the
    # typing caret (📝 █); the marker should sit flush against it (📝█).
    assert overlay.last_update().splitlines()[0] == "📝█"


def test_ctrl_left_in_browse_opens_todo_quick_compose(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_LEFT), shift_down=set(), ctrl_down=True
    )
    assert controller.mode == "compose"
    assert controller._todo_quick is True
    assert ("set_color", TODO_QUICK_OVERLAY_COLOR) in overlay.calls
    assert "add straight to the In Progress list" in overlay.last_update()
    assert "Enter/Esc add to in progress" in overlay.last_update()


def test_alt_left_in_browse_opens_brain_dump(tmp_path):
    """Alt+Left must actually reach the brain dump from the key route.

    Regression guard: ``enter_brain_dump_compose`` originally shipped with no
    caller at all, so the whole feature was unreachable while its unit tests
    (which called the method directly) still passed. This test presses the key.
    """
    controller, overlay, _ = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_LEFT), shift_down=set(), alt_down=True
    )
    assert controller.mode == "compose"
    assert controller._brain_dump is True
    assert ("set_color", BRAIN_DUMP_OVERLAY_COLOR) in overlay.calls


def test_brain_dump_numbers_each_line_as_its_own_note(tmp_path):
    """The dump view lists every typed line as a numbered note-to-be."""
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_brain_dump_compose()
    _type(controller, "milk")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=_SHIFT)
    _type(controller, "call bob")
    controller.overlay.update(controller._render_brain_dump())

    text = overlay.last_update()
    assert "1. milk" in text
    assert "2. call bob" in text


def test_brain_dump_header_counts_only_non_empty_lines(tmp_path):
    """The live count ignores blank separator lines, matching what gets saved."""
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_brain_dump_compose()
    assert "0 notes" in overlay.last_update()

    _type(controller, "one")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=_SHIFT)
    # A blank line in the middle must not be counted or numbered.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=_SHIFT)
    _type(controller, "two")
    controller.overlay.update(controller._render_brain_dump())

    text = overlay.last_update()
    assert "2 notes" in text
    assert "1. one" in text
    assert "2. two" in text
    assert "3." not in text


def test_brain_dump_view_drops_per_note_compose_chrome(tmp_path):
    """Priority/project/time hints belong to single notes, not to a dump."""
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_brain_dump_compose()
    _type(controller, "x")
    controller.overlay.update(controller._render_brain_dump())

    text = overlay.last_update()
    assert "Ctrl+H/M/L priority" not in text
    assert "Ctrl+P project" not in text
    assert "Ctrl+T add time" not in text
    # Its own hint line still explains the two keys that do apply.
    assert "Shift+Enter next note" in text
    assert "Enter/Esc save all" in text


def test_brain_dump_view_keeps_the_caret_visible(tmp_path):
    """The caret must survive the numbering so typing stays trackable."""
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_brain_dump_compose()
    _type(controller, "ab")
    controller.overlay.update(controller._render_brain_dump())

    assert "ab█" in overlay.last_update()


def test_brain_dump_empty_line_shows_a_placeholder_row(tmp_path):
    """A blank current line still renders a row so the caret has a home."""
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_brain_dump_compose()

    text = overlay.last_update()
    assert "█" in text
    assert "0 notes" in text


def test_plain_compose_keeps_the_single_note_editor(tmp_path):
    """Only the brain dump swaps the renderer; plain compose is untouched."""
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_compose()
    _type(controller, "x")
    controller.overlay.update(controller._render_compose())

    text = overlay.last_update()
    assert "Ctrl+P project" in text
    assert "Brain dump" not in text


def test_alt_left_in_deadline_keeps_time_field_navigation(tmp_path):
    """Alt+Left in the deadline editor stays its time-field picker.

    ``_handle_deadline`` owns Alt+←/→; the brain dump gate must not steal it,
    or inline deadline editing silently breaks.
    """
    controller, _, _ = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_T), shift_down=set())
    assert controller.mode == "deadline"

    controller.handle(
        _event(ecodes.KEY_LEFT), shift_down=set(), alt_down=True
    )

    assert controller._brain_dump is False
    assert controller.mode == "deadline"  # still editing the time


def test_alt_left_in_compose_does_not_hijack_text_entry(tmp_path):
    """Alt+Left while typing must not convert the draft into a brain dump."""
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi there")
    controller.handle(
        _event(ecodes.KEY_LEFT), shift_down=set(), alt_down=True
    )
    assert controller._brain_dump is False
    assert controller._editor.buffer == "hi there"
    assert ("set_color", BRAIN_DUMP_OVERLAY_COLOR) not in overlay.calls


def test_ctrl_left_in_compose_moves_cursor_word_left(tmp_path):
    # While the user can type, Ctrl+Left must stay word-left cursor motion
    # (fast editing) and never hijack the draft into the quick-add variant.
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi there")
    controller.handle(
        _event(ecodes.KEY_LEFT), shift_down=set(), ctrl_down=True
    )
    assert controller._todo_quick is False
    assert controller.mode == "compose"
    assert controller._editor.buffer == "hi there"
    assert controller._editor.cursor == len("hi ")
    assert ("set_color", TODO_QUICK_OVERLAY_COLOR) not in overlay.calls


def test_ctrl_left_in_text_edit_moves_cursor_word_left(tmp_path):
    """Ctrl+Left in the F2 inline editor stays word-left cursor motion.

    It must not fire the global Ctrl+Left quick-add-to-In-Progress opener,
    which would silently abandon the in-progress F2 edit and drop its text.
    The user saves/stops the edit (Enter/Esc) first, then Ctrl+Left opens
    quick-add from plain browse — matching the compose editor's contract.
    """
    controller, overlay, store = _controller(tmp_path, notes=["hi there"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == "text_edit"
    assert controller._editor.cursor == len("hi there")

    controller.handle(
        _event(ecodes.KEY_LEFT), shift_down=set(), ctrl_down=True
    )

    assert controller._todo_quick is False
    assert controller.mode == "text_edit"  # still editing in place
    assert controller._editor.buffer == "hi there"  # edit text preserved
    assert controller._editor.cursor == len("hi ")  # caret jumped one word left
    assert ("set_color", TODO_QUICK_OVERLAY_COLOR) not in overlay.calls
    # The note text in the store is unchanged (the edit was not forced out).
    assert store.read_entries_sorted()[0].text == "hi there"


def test_ctrl_left_in_browse_still_opens_todo_quick_after_text_edit_saved(tmp_path):
    """After the F2 edit is saved back to view, Ctrl+Left opens quick-add."""
    controller, overlay, _ = _controller(tmp_path, notes=["hi there"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    # Stop the edit (Enter saves), returning to plain browse.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"

    controller.handle(
        _event(ecodes.KEY_LEFT), shift_down=set(), ctrl_down=True
    )

    assert controller._todo_quick is True
    assert controller.mode == "compose"
    assert ("set_color", TODO_QUICK_OVERLAY_COLOR) in overlay.calls


def test_shift_enter_inserts_newline_and_saves_multiline_note(tmp_path):
    """Shift+Enter breaks the line inline; plain Enter still saves the note."""
    controller, _, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "ab")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=_SHIFT)
    assert controller.mode == "compose"  # newline did not save/close
    assert controller._editor.buffer == "ab\n"
    _type(controller, "cd")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == ["ab\ncd"]
    assert controller.active is False


def test_up_down_move_between_lines_of_a_multiline_draft(tmp_path):
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "ab")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=_SHIFT)
    _type(controller, "cd")
    assert controller._editor.buffer == "ab\ncd"
    assert controller._editor.cursor == len("ab\ncd")
    # Up moves onto the first line (still composing, list not peeked).
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert controller.mode == "compose"
    assert controller._editor.cursor == len("ab")
    # Down returns to the second line.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller.mode == "compose"
    assert controller._editor.cursor == len("ab\ncd")


def test_up_at_top_line_still_peeks_the_notes_list(tmp_path):
    """A single-line draft keeps the historical Up=peek behavior at the top."""
    controller, _, _ = _controller(tmp_path, notes=["existing"])
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "draft")
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert controller.mode == "view"
    assert controller._draft_pending is True


def test_f2_edit_of_multiline_note_preserves_line_breaks(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    store.add("line1\nline2", multiline=True)
    assert store.read_newest_first() == ["line1\nline2"]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    # F2 edits the note in place inside the list, not in a separate box.
    assert controller.mode == "text_edit"
    assert controller._editor.buffer == "line1\nline2"
    # The list is still rendered: the edited row shows the live editor.
    assert "📝" in overlay.last_update()
    # Append a third line inline, then save (and stop editing) with Enter.
    controller.handle(_event(ecodes.KEY_END), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=_SHIFT)
    _type(controller, "l")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == ["line1\nline2\nl"]
    assert controller.mode == "view"  # back to plain browsing
    assert controller.active is True  # list stays open


def test_todo_quick_compose_save_adds_to_in_progress_store(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.enter_todo_quick_compose()
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.in_progress_store.read_newest_first() == ["hi"]
    assert store.read_newest_first() == []
    assert controller.active is False


def test_schedule_actions_keep_in_progress_note_out_of_scheduled_collection(tmp_path):
    """Scheduling an in-progress note never moves it into scheduled_notes."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["active"])
    controller.in_progress_store.update_text_and_metadata_at(
        0,
        "active",
        deadline=None,
        notify=True,
        priority=None,
        agent_harness="ca",
        agent_model="gpt-6-astra",
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert controller.mode == "schedule"
    assert controller.in_progress_store.read_entries_sorted()[0].schedule_duration_value() == timedelta(hours=1)
    assert controller.scheduled_store.read_entries_sorted() == []
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)
    assert controller.in_progress_store.read_entries_sorted()[0].schedule_duration_value() is None

    controller.set_reset_schedule_provider(
        _FakeResetProvider(reset_at=datetime.now(timezone.utc) + timedelta(hours=1))
    )
    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    assert controller.mode == "view"
    assert controller.in_progress_store.read_entries_sorted()[0].schedule_duration_value() is not None
    assert controller.scheduled_store.read_entries_sorted() == []

    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)
    assert controller.mode == "view"
    assert controller.in_progress_store.read_entries_sorted()[0].schedule_duration_value() is None
    assert controller.scheduled_store.read_entries_sorted() == []


def test_quick_add_schedule_stays_in_progress_collection(tmp_path):
    """A scheduled quick-add remains in progress instead of entering scheduled_notes."""
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_todo_quick_compose()

    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)

    assert controller._schedule_value == timedelta(hours=1)
    assert "schedule" in overlay.last_update().lower()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    _type(controller, "active")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    saved = controller.in_progress_store.read_entries_sorted()[0]
    assert saved.schedule_duration_value() == timedelta(hours=1)
    assert controller.scheduled_store.read_entries_sorted() == []


def test_editing_in_progress_note_remains_available(tmp_path):
    """The collection guard must not prevent editing the running task itself."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["active"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())

    _type(controller, " updated")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.in_progress_store.read_entries_sorted()[0].text == "active updated"
    assert controller.scheduled_store.read_entries_sorted() == []


def test_todo_quick_render_has_banner_and_amber_color(tmp_path):
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_todo_quick_compose()
    rendered = overlay.last_update()
    assert rendered.startswith("↳ add straight to the In Progress list")
    assert "Enter/Esc add to in progress" in rendered
    colors = [call[1] for call in overlay.calls if call[0] == "set_color"]
    assert TODO_QUICK_OVERLAY_COLOR in colors
    assert NOTES_OVERLAY_COLOR not in colors[-1:]


def test_wheel_navigation_inactive_in_compose(tmp_path):
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    assert controller.wheel_navigation_active is False
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.wheel_navigation_active is True


def test_non_trigger_key_returns_none(tmp_path):
    controller, _, _ = _controller(tmp_path)
    assert controller.open_for_trigger(ecodes.KEY_A) is None
    assert controller.active is False


# -- Navigation & pagination ------------------------------------------------

def test_down_moves_selection(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller.cursor == 1
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert controller.cursor == 0


def test_down_navigation_does_not_drain_inactive_trello(tmp_path, monkeypatch):
    """The second Down after the section opener stays in normal notes code."""
    controller, _, _ = _controller(tmp_path, notes=["a", "b", "c"])
    drain_trello = MagicMock()
    monkeypatch.setattr(type(controller), "_drain_trello", drain_trello, raising=False)

    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())

    assert controller.cursor == 1
    drain_trello.assert_not_called()

    controller.mode = "trello"
    controller._drain_optional_integration_results()
    drain_trello.assert_called_once_with()


def test_sustained_arrow_repeat_does_not_recompute_completion_from_disk(tmp_path):
    """Held browse arrows must not reparse the shared notes file per redraw."""
    controller, overlay, store = _controller(
        tmp_path, notes=[f"note {index}" for index in range(20)]
    )
    project = store.add_project("repeat", (10, 20, 30))
    store.set_project_at(0, project.id)
    completion = MagicMock(wraps=store.project_completion)
    store.project_completion = completion

    controller.open_for_trigger(ecodes.KEY_DOWN)
    for index in range(100):
        keycode = ecodes.KEY_DOWN if index % 2 == 0 else ecodes.KEY_UP
        controller.handle(_event(keycode, value=2), shift_down=set())

    assert completion.call_count == 1
    assert "repeat" in overlay.last_update()

    controller.done_store.add("finished", project=project.id)
    controller.handle(_event(ecodes.KEY_DOWN, value=2), shift_down=set())
    assert completion.call_count == 2
    assert "50% 1/2" in overlay.last_update()


def test_sustained_arrow_repeat_uses_loaded_project_metadata(tmp_path):
    """Browse redraws must not reload projects once for every visible row."""
    controller, _, store = _controller(
        tmp_path, notes=[f"project note {index}" for index in range(12)]
    )
    project = store.add_project("repeat", (10, 20, 30))
    while True:
        entries = store.read_entries_sorted()
        unassigned = next(
            (index for index, entry in enumerate(entries) if entry.project is None),
            None,
        )
        if unassigned is None:
            break
        store.set_project_at(unassigned, project.id)
    read_projects = MagicMock(wraps=store.read_projects)
    store.read_projects = read_projects

    controller.open_for_trigger(ecodes.KEY_DOWN)
    for index in range(25):
        keycode = ecodes.KEY_DOWN if index % 2 == 0 else ecodes.KEY_UP
        controller.handle(_event(keycode, value=2), shift_down=set())

    assert read_projects.call_count == 1


def test_ctrl_down_jumps_ten_and_clamps_at_bottom(tmp_path):
    notes = [f"n{i}" for i in range(25)]
    controller, _, _ = _controller(tmp_path, notes=notes)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.cursor == 0
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 10
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 20
    # Clamps at the last row instead of wrapping past it.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 24
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 24


def test_ctrl_up_jumps_ten_and_clamps_at_top(tmp_path):
    notes = [f"n{i}" for i in range(25)]
    controller, _, _ = _controller(tmp_path, notes=notes)
    controller.open_for_trigger(ecodes.KEY_UP)
    assert controller.cursor == 24
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 14
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 4
    # Clamps at the top instead of wrapping to the bottom.
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 0
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 0


def test_ctrl_shift_down_jumps_to_section_bottom_then_next_section(tmp_path):
    """Ctrl+Shift+Down goes to the section's last row, then crosses sections."""
    controller, _, _ = _controller(
        tmp_path,
        notes=["t1", "t2", "t3"],
        in_progress=["ip1", "ip2"],
        blocked=["b1"],
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.cursor == 0
    controller.handle(
        _event(ecodes.KEY_DOWN),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 1  # bottom of In Progress
    controller.handle(
        _event(ecodes.KEY_DOWN),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 4  # bottom of Todo
    controller.handle(
        _event(ecodes.KEY_DOWN),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 5  # bottom of Blocked
    # Clamps at the very bottom instead of wrapping.
    controller.handle(
        _event(ecodes.KEY_DOWN),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 5


def test_ctrl_shift_up_jumps_to_section_top_then_previous_section(tmp_path):
    """Ctrl+Shift+Up goes to the section's first row, then crosses sections."""
    controller, _, _ = _controller(
        tmp_path,
        notes=["t1", "t2", "t3"],
        in_progress=["ip1", "ip2"],
        blocked=["b1"],
    )
    controller.open_for_trigger(ecodes.KEY_UP)
    assert controller.cursor == 5
    controller.handle(
        _event(ecodes.KEY_UP),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 2  # top of Todo
    controller.handle(
        _event(ecodes.KEY_UP),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 0  # top of In Progress
    # Clamps at the very top instead of wrapping.
    controller.handle(
        _event(ecodes.KEY_UP),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 0


def test_ctrl_shift_up_from_mid_section_stops_at_section_top(tmp_path):
    """From the middle of a section, Ctrl+Shift+Up stops at its first row."""
    controller, _, _ = _controller(
        tmp_path, notes=["t1", "t2", "t3"], in_progress=["ip1"]
    )
    controller.open_for_trigger(ecodes.KEY_UP)
    assert controller.cursor == 3
    controller.handle(
        _event(ecodes.KEY_UP),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 1  # top of Todo, not into In Progress


def test_ctrl_shift_jump_spans_scheduled_section_too(tmp_path):
    """Section jumps treat every _SECTION_ORDER block uniformly (extensible)."""
    controller, _, _ = _controller(
        tmp_path, notes=["t1"], in_progress=["ip1"], blocked=["b1"]
    )
    controller.scheduled_store.add("timed", schedule_duration="01:00:00")
    controller.enter_view(from_top=True, paginated=False)
    seen = [controller.cursor]
    for _ in range(4):
        controller.handle(
            _event(ecodes.KEY_DOWN),
            shift_down={ecodes.KEY_LEFTSHIFT},
            ctrl_down=True,
        )
        seen.append(controller.cursor)
    # Visits the bottom of each of the four sections, one per press.
    assert seen == [0, 1, 2, 3, 3]


def test_wheel_moves_selection_like_arrows(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle_wheel("down", shift_down=set())
    assert controller.cursor == 1
    controller.handle_wheel("up", shift_down=set())
    assert controller.cursor == 0


def test_wheel_up_at_top_wraps_to_bottom(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle_wheel("up", shift_down=set())
    assert controller.cursor == 2


def test_wheel_down_at_bottom_wraps_to_top(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_UP)
    controller.handle_wheel("down", shift_down=set())
    assert controller.cursor == 0


def test_home_paginated_wheel_down_reveals_pages_before_wrap(tmp_path):
    notes = [f"note{i}" for i in range(25)]
    controller, _, _ = _controller(tmp_path, notes=notes)
    controller.open_for_trigger(ecodes.KEY_HOME)
    for _ in range(9):
        controller.handle_wheel("down", shift_down=set())
    assert controller.cursor == 9
    controller.handle_wheel("down", shift_down=set())
    assert controller.revealed == 20
    assert controller.cursor == 10


def test_t_edits_time_in_a_popup_with_plain_arrows(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_T), shift_down=set())
    assert controller.mode == "deadline"
    first_deadline = store.read_entries_sorted()[0].deadline
    assert first_deadline is not None
    assert "deadline" in overlay.last_update().lower()
    assert "Alt+" not in overlay.last_update()

    # Plain ↑ adjusts the highlighted (hour) field and writes it immediately.
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert store.read_entries_sorted()[0].deadline != first_deadline
    # Plain → moves to the minute field.
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert controller._deadline_field == 1
    # Enter finishes and the temporary hint row disappears.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    assert "deadline" not in overlay.last_update().lower()


def test_t_hold_alt_arrow_adjusts_time_repeatedly(tmp_path):
    """Holding Alt+↓ must keep adjusting the deadline field across repeats.

    Before this fix Alt+↑/↓ was single-fire in the inline time editor, so a
    held key adjusted the value exactly once and the user had to tap the arrow
    once per step.
    """
    controller, _, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_T), shift_down=set())
    assert controller.mode == "deadline"
    # Move to the minute field so the change is visible in the ISO string, and
    # so plain-list navigation (which shared the ↑/↓ keys) is not involved.
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set(), alt_down=True)
    assert controller._deadline_field == 1
    start = store.read_entries_sorted()[0].deadline

    for _ in range(5):
        controller.handle(
            _event(ecodes.KEY_DOWN, value=2), shift_down=set(), alt_down=True
        )
    end = store.read_entries_sorted()[0].deadline
    # Five repeated Alt+Down steps must move the minute field by five minutes
    # (Down decreases the value). The point of the test is that repeats keep
    # adjusting rather than applying the change only once; we check the minute
    # field modulo 60 so a wrap past 00 does not break the assertion.
    assert end != start
    from datetime import datetime
    start_dt = datetime.fromisoformat(start)
    end_dt = datetime.fromisoformat(end)
    assert (start_dt.minute - end_dt.minute) % 60 == 5


def test_t_hold_alt_left_right_cycles_field_repeatedly(tmp_path):
    """Holding Alt+→ must keep cycling the active time field across repeats."""
    controller, _, _ = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_T), shift_down=set())
    assert controller.mode == "deadline"
    assert controller._deadline_field == 0
    for _ in range(3):
        controller.handle(
            _event(ecodes.KEY_RIGHT, value=2), shift_down=set(), alt_down=True
        )
    assert controller._deadline_field == 3


def test_t_plain_arrows_adjust_time_without_leaving_the_popup(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["second", "first"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_T), shift_down=set())
    assert controller.mode == "deadline"
    start = controller._deadline_value

    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())

    assert controller.mode == "deadline"
    assert controller._deadline_value != start
    assert "deadline" in overlay.last_update().lower()


def test_t_edits_existing_deadline(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["existing"])
    store.update_deadline_at(0, "2030-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_T), shift_down=set())

    assert controller._deadline_value.isoformat() == "2030-01-02T03:04:00+00:00"

def test_e_edits_existing_event(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["existing"])
    store.update_event_date_at(0, "2030-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_E), shift_down=set())

    assert controller._event_value.isoformat() == "2030-01-02T03:04:00+00:00"


def test_e_in_event_editor_toggles_end_and_seeds_plus_one_hour(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["existing"])
    store.update_event_date_at(0, "2030-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())  # open editor

    controller.handle(_event(ecodes.KEY_E), shift_down=set())  # toggle to end

    assert controller._event_editing_end is True
    # End seeded one hour after the start and persisted.
    assert controller._event_end_value.isoformat() == "2030-01-02T04:04:00+00:00"
    assert (
        store.read_entries_sorted()[0].event_end_datetime().isoformat()
        == "2030-01-02T04:04:00+00:00"
    )
    # Toggling again returns focus to the start without touching the end.
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller._event_editing_end is False


def test_alt_up_adjusts_end_when_editing_end(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["existing"])
    store.update_event_date_at(0, "2030-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    controller.handle(_event(ecodes.KEY_E), shift_down=set())  # editing end (04:04)

    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)  # +1 hour

    assert (
        store.read_entries_sorted()[0].event_end_datetime().isoformat()
        == "2030-01-02T05:04:00+00:00"
    )
    # The start is untouched by end adjustments.
    assert (
        store.read_entries_sorted()[0].event_date_datetime().isoformat()
        == "2030-01-02T03:04:00+00:00"
    )


def test_delete_clears_end_when_editing_end(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["existing"])
    store.update_event_date_at(0, "2030-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    controller.handle(_event(ecodes.KEY_E), shift_down=set())  # editing end

    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())

    assert store.read_entries_sorted()[0].event_end is None
    # Event itself survives; editor stays open on the start.
    assert store.read_entries_sorted()[0].event_date_datetime() is not None
    assert controller.mode == "event"
    assert controller._event_editing_end is False


def test_ctrl_e_removes_event_while_editing(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["dated"])
    store.update_event_date_at(0, "2030-01-02T03:04:00+00:00")
    store.update_notify_before_at(0, "00:15:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "event"

    controller.handle(
        _event(ecodes.KEY_E), shift_down=set(), ctrl_down=True
    )

    assert store.read_entries_sorted()[0].event_date_datetime() is None
    assert store.read_entries_sorted()[0].notify_before_duration() is None
    assert controller.mode == "view"
    assert controller._event_value is None


def test_ctrl_e_removes_auto_created_event_while_editing(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["plain"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "event"
    assert store.read_entries_sorted()[0].event_date_datetime() is not None

    controller.handle(
        _event(ecodes.KEY_E), shift_down=set(), ctrl_down=True
    )

    assert store.read_entries_sorted()[0].event_date_datetime() is None
    assert controller.mode == "view"
    assert controller._event_value is None


def test_n_opens_deadline_editor_for_undated_note(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["schedule this"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_N), shift_down=set())

    assert controller.mode == "deadline"
    assert controller._deadline_value is not None
    assert store.read_entries_sorted()[0].deadline is not None
    assert "←/→ field" in overlay.last_update()


def test_n_toggles_selected_note_bell(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["quiet this"])
    store.update_deadline_at(0, "2030-01-02T03:04:00+00:00")
    dismissed = MagicMock()
    store.subscribe_notification_dismissed(dismissed)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    note_id = store.read_entries_sorted()[0].id
    assert "🔔" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_N), shift_down=set())

    assert store.read_entries_sorted()[0].notify is False
    assert "🔕" in overlay.last_update()
    dismissed.assert_called_once_with(note_id)


def test_undated_note_does_not_show_notification_bell(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["not scheduled"])

    controller.open_for_trigger(ecodes.KEY_DOWN)

    assert "🔔" not in overlay.last_update()
    assert "🔕" not in overlay.last_update()


def test_deadline_row_places_bell_weekday_time_and_date_before_note(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["ship release"])
    store.update_deadline_at(0, "2030-01-02T03:04:00+00:00")

    controller.open_for_trigger(ecodes.KEY_DOWN)

    deadline = store.read_entries_sorted()[0].deadline_datetime().astimezone()
    weekday = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[deadline.weekday()]
    expected = f"▶ 🔔 {weekday} {deadline:%H:%M %d.%m.%Y} — ship release"
    assert expected in _row_bodies(overlay.last_update())


def test_overdue_deadline_row_gets_red_proximity_wash(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["late", "future"])
    late_index = next(
        index for index, entry in enumerate(store.read_entries_sorted()) if entry.text == "late"
    )
    store.update_deadline_at(late_index, "2000-01-02T03:04:00+00:00")
    # Setting a deadline arms the bell, and this one is already overdue, so
    # acknowledge it: an alert still on screen would take the notifying wash
    # instead, and this test is about the proximity ramp.
    store.acknowledge_notification_at(
        next(
            index
            for index, entry in enumerate(store.read_entries_sorted())
            if entry.text == "late"
        )
    )
    future_index = next(
        index for index, entry in enumerate(store.read_entries_sorted()) if entry.text == "future"
    )
    store.update_deadline_at(future_index, "2999-01-02T03:04:00+00:00")

    controller.open_for_trigger(ecodes.KEY_DOWN)

    rows = overlay.last_update().splitlines()
    late_row = next(row for row in rows if "late" in row)
    future_row = next(row for row in rows if "future" in row)
    # The overdue note carries the deadline background marker with the red
    # (overdue) color; the far-future note is outside the day-ahead window and
    # gets no wash.
    assert late_row.startswith(DEADLINE_BG_ROW_MARKER + deadline_background_hex(-1))
    assert not future_row.startswith(DEADLINE_BG_ROW_MARKER)


def test_deadline_within_a_day_gets_a_green_leaning_wash(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["soon"])
    # ~20 hours out: inside the window but well before the deadline, so the wash
    # leans green (green channel above red) rather than red.
    soon = (datetime.now().astimezone() + timedelta(hours=20)).isoformat()
    store.update_deadline_at(0, soon)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # The deadline now also appears as a row in the pinned top timeline; select
    # the actual note row (the one carrying the deadline-wash marker), not the
    # timeline's plain summary row.
    row = next(
        row
        for row in overlay.last_update().splitlines()
        if "soon" in row and row.startswith(DEADLINE_BG_ROW_MARKER)
    )
    assert row.startswith(DEADLINE_BG_ROW_MARKER)
    bg_hex = row[len(DEADLINE_BG_ROW_MARKER) : len(DEADLINE_BG_ROW_MARKER) + 6]
    assert int(bg_hex[2:4], 16) > int(bg_hex[0:2], 16)  # green dominates red


def test_ai_rewritten_note_gets_the_fixed_purple_wash(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["plain", "rewritten"])
    target = next(
        entry for entry in store.read_entries_sorted() if entry.text == "rewritten"
    )
    store.update_text_by_id(target.id, "rewritten by ai", record_original=True)

    controller.open_for_trigger(ecodes.KEY_DOWN)

    rows = overlay.last_update().splitlines()
    ai_row = next(row for row in rows if "rewritten by ai" in row)
    plain_row = next(row for row in rows if "plain" in row)
    # The AI-authored note carries the row background marker with the one fixed
    # purple; the untouched note gets no wash at all.
    assert ai_row.startswith(DEADLINE_BG_ROW_MARKER + AI_REWRITTEN_BACKGROUND_HEX)
    assert not plain_row.startswith(DEADLINE_BG_ROW_MARKER)


def _index_of(store, text):
    """Return the active-list index of the note whose text is ``text``."""
    return next(
        index
        for index, entry in enumerate(store.read_entries_sorted())
        if entry.text == text
    )


def test_note_with_a_visible_notification_gets_the_dark_blue_wash(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["alerting", "quiet"])
    # Overdue + bell on + never acknowledged: the notifier is showing this one.
    store.update_text_and_metadata_at(
        _index_of(store, "alerting"),
        "alerting",
        deadline="2000-01-02T03:04:00+00:00",
        notify=True,
        priority=None,
    )

    controller.open_for_trigger(ecodes.KEY_DOWN)

    rows = overlay.last_update().splitlines()
    alert_row = next(
        row
        for row in rows
        if "alerting" in row and row.startswith(DEADLINE_BG_ROW_MARKER)
    )
    quiet_row = next(row for row in rows if "quiet" in row)
    # The dark blue outranks the overdue red that would otherwise wash the row,
    # and the note with no alert on screen keeps no wash at all.
    assert alert_row.startswith(DEADLINE_BG_ROW_MARKER + NOTIFYING_BACKGROUND_HEX)
    assert not quiet_row.startswith(DEADLINE_BG_ROW_MARKER)


def test_acknowledged_notification_falls_back_to_the_deadline_wash(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["alerting"])
    store.update_deadline_at(0, "2000-01-02T03:04:00+00:00")
    store.acknowledge_notification_at(0)

    controller.open_for_trigger(ecodes.KEY_DOWN)

    row = next(
        row
        for row in overlay.last_update().splitlines()
        if "alerting" in row and row.startswith(DEADLINE_BG_ROW_MARKER)
    )
    # The toast is gone once acknowledged, so the overdue red keeps the row.
    assert row.startswith(DEADLINE_BG_ROW_MARKER + deadline_background_hex(-1))


def test_in_progress_rows_never_take_the_notifying_wash(tmp_path):
    # The notifier only polls the todo and blocked collections, so a due note
    # promoted into the in-progress block has no toast on screen to mirror.
    controller, overlay, store = _controller(tmp_path, in_progress=["running"])
    controller.in_progress_store.update_text_and_metadata_at(
        0,
        "running",
        deadline="2000-01-02T03:04:00+00:00",
        notify=True,
        priority=None,
    )

    controller.open_for_trigger(ecodes.KEY_DOWN)

    rows = overlay.last_update().splitlines()
    assert any("running" in row for row in rows)
    assert not any(NOTIFYING_BACKGROUND_HEX in row for row in rows)


def test_deadline_wash_outranks_the_ai_rewritten_purple(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["urgent"])
    target = store.read_entries_sorted()[0]
    store.update_text_by_id(target.id, "urgent rewritten", record_original=True)
    store.update_deadline_at(0, "2000-01-02T03:04:00+00:00")
    # Acknowledge the (now overdue) alert so the notifying wash steps aside and
    # the deadline-vs-purple precedence is what this test measures.
    store.acknowledge_notification_at(0)

    controller.open_for_trigger(ecodes.KEY_DOWN)

    row = next(
        row
        for row in overlay.last_update().splitlines()
        if "urgent rewritten" in row and row.startswith(DEADLINE_BG_ROW_MARKER)
    )
    # Urgency outranks provenance: the overdue proximity wash keeps the row.
    assert row.startswith(DEADLINE_BG_ROW_MARKER + deadline_background_hex(-1))


def test_restoring_the_original_text_clears_the_purple_wash(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["draft"])
    target = store.read_entries_sorted()[0]
    store.update_text_by_id(target.id, "draft rewritten", record_original=True)
    store.restore_original_by_id(target.id)

    controller.open_for_trigger(ecodes.KEY_DOWN)

    row = next(row for row in overlay.last_update().splitlines() if "draft" in row)
    assert not row.startswith(DEADLINE_BG_ROW_MARKER)


def test_h_m_l_set_and_toggle_selected_note_priority(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    assert store.read_entries_sorted()[0].priority == "high"
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert store.read_entries_sorted()[0].priority == "medium"
    controller.handle(_event(ecodes.KEY_L), shift_down=set())
    assert store.read_entries_sorted()[0].priority == "low"
    # Pressing the current priority key again clears it.
    controller.handle(_event(ecodes.KEY_L), shift_down=set())
    assert store.read_entries_sorted()[0].priority is None
    assert controller.active is True


def test_priority_rows_carry_color_markers(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["low", "medium", "high"])
    for text, priority in (("high", "high"), ("medium", "medium"), ("low", "low")):
        index = [entry.text for entry in store.read_entries_sorted()].index(text)
        store.set_priority_at(index, priority)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    rows = overlay.last_update().splitlines()
    for text, priority in (("high", "high"), ("medium", "medium"), ("low", "low")):
        row = next(row for row in rows if text in row)
        assert row.startswith(PRIORITY_ROW_MARKERS[priority])


def test_priority_setting_reorders_list_and_keeps_selection(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["older", "newer"])
    controller.open_for_trigger(ecodes.KEY_UP)  # cursor on "older" (bottom)
    assert controller.cursor == 1  # "older" at the bottom
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    # The list re-sorts so "older" (now high priority) jumps to the top, but
    # the cursor stays on the same list row it was on (the bottom), not on the
    # note that moved. The selection therefore follows the row, not the note.
    assert store.read_newest_first() == ["older", "newer"]
    assert controller.cursor == 1
    # After a HIGH priority the bottom row is now "newer"; the highlight is on
    # it rather than on the relocated "older".
    assert "▶ newer" in overlay.last_update()
    assert "▶ older" not in overlay.last_update()


def test_priority_setting_keeps_cursor_row(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["top", "mid", "bottom"])
    # Newest notes land at the top; DOWN walks toward the oldest ("top").
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller.cursor == 2  # landed on "top"
    controller.handle(_event(ecodes.KEY_H), shift_down=set())  # make "top" HIGH
    # The list re-sorts so "top" jumps to the top, but the cursor stays on the
    # same list row (index 2), not on the note that moved.
    assert controller.cursor == 2
    # The row under the cursor is no longer the promoted note.
    assert controller._entry_at_unified_index(2).text != "top"
    assert "▶ top" not in overlay.last_update()


def test_project_slot_follows_the_tagged_note(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["one", "two"])
    controller.open_for_trigger(ecodes.KEY_UP)  # cursor on "two" (bottom)
    assert controller.cursor == 1
    # Give the store a project so the slot exists.
    project_id = store.add_project("proj", color=(255, 255, 255))
    controller._reload_active_lists()
    controller._projects = store.read_projects()
    # Arm the project slot on the bottom row.
    target_id = controller._entry_at_unified_index(controller.cursor).id
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    # Tagging re-sorts the list, and the selection follows the note by stable
    # id into its new row so it never looks like the note vanished.
    assert controller._entry_at_unified_index(controller.cursor).id == target_id
    # The project was applied to the note that was under the cursor, even
    # though the list re-sorted that note into a new row.
    applied = next(
        e for e in controller.store.read_entries_sorted() if e.id == target_id
    )
    assert applied.project == project_id.id


def test_schedule_removal_keeps_cursor_row(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["sched"])
    # Schedule the only note so it lives in the Scheduled tab.
    store.update_schedule_at(0, __import__("datetime").timedelta(hours=1))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    sched_index = controller.cursor
    assert controller._entry_at_unified_index(sched_index).schedule_duration_value() is not None
    # Ctrl+Y removes the schedule; the note returns to the todo list but the
    # cursor stays on the same row.
    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)
    assert controller.cursor == sched_index
    # The note is no longer scheduled.
    assert controller.scheduled_store.read_entries_sorted() == []


def test_enter_send_keeps_cursor_row(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["todo1", "todo2"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Cursor on "todo2" (the top todo row after newest-first ordering).
    assert controller.cursor == 0
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # "todo2" was promoted into in-progress and the agent flow opened, but the
    # cursor stays on the same list row it sat on before the promotion.
    assert controller.cursor == 0
    # The agent menu is pointed at the promoted note (by stable id), not the
    # row under the restored cursor.
    assert controller._agent_note_id is not None


def test_deadline_wash_supersedes_priority_marker(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["late"])
    store.set_priority_at(0, "medium")
    store.update_deadline_at(0, "2000-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    row = next(row for row in overlay.last_update().splitlines() if "late" in row)
    # An in-window/overdue note shows the proximity wash instead of the priority
    # text color, so its light text stays readable over the background.
    assert row.startswith(DEADLINE_BG_ROW_MARKER)
    assert PRIORITY_ROW_MARKERS["medium"] not in row


def test_future_deadline_row_keeps_priority_color(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["timed"])
    store.set_priority_at(0, "high")
    store.update_deadline_at(0, "2999-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    row = next(row for row in overlay.last_update().splitlines() if "timed" in row)
    assert row.startswith(PRIORITY_ROW_MARKERS["high"])


def test_priority_keys_ignored_in_history_view(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a"], history=["used one"], with_done_store=False)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())  # history view
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    assert controller.history_store.read_entries_sorted()[0].priority is None
    assert controller.list_kind == "history"


def test_help_catalog_advertises_priority_keys(tmp_path):
    """Priority keys are documented under ORGANIZING on the F1 screen."""
    controller, overlay, _ = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "h/m/l-priority" not in overlay.last_update().splitlines()[-1]
    _assert_help_documents("ORGANIZING", "H / M / L", "high / medium / low priority")


def test_menu_view_is_not_limited_to_ten(tmp_path):
    notes = [f"note{i}" for i in range(25)]
    controller, _, _ = _controller(tmp_path, notes=notes)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # §Down opens the full menu, so every note is revealed immediately.
    assert controller.revealed == 25


def test_home_paginates_ten_then_reveals_more(tmp_path):
    notes = [f"note{i}" for i in range(25)]
    controller, _, _ = _controller(tmp_path, notes=notes)
    controller.open_for_trigger(ecodes.KEY_HOME)
    assert controller.revealed == 10
    # Scroll to the bottom of the revealed page; the next Down reveals 10 more.
    for _ in range(9):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller.cursor == 9
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller.revealed == 20
    assert controller.cursor == 10


# -- Selection (paste + delete / keep) --------------------------------------

def test_enter_opens_agent_not_paste_when_probe_blocks(tmp_path):
    controller, overlay, store, _launcher, root = _repo_controller(
        tmp_path, notes=["a", "b"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    for index in range(2):
        store.set_project_at(index, project.id)
    probe = MagicMock()
    probe.editable_text_focused.return_value = False
    controller.focus_probe = probe
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set()
    )
    # Plain Enter sends to agent; never paste, forward, or beep.
    assert forward is False and binding is None and flush is None
    assert store.read_newest_first() == ["a"]
    assert controller.in_progress_store.read_newest_first() == ["b"]
    assert controller.active is True
    assert not any(
        "Can't paste" in call[1] for call in overlay.calls if call[0] == "show"
    )


def test_enter_opens_agent_menu_not_paste(tmp_path):
    controller, overlay, store, _launcher, root = _repo_controller(
        tmp_path, notes=["a"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    probe = MagicMock()
    probe.editable_text_focused.return_value = None
    controller.focus_probe = probe
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward, binding, _ = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert forward is False and binding is None
    assert controller.in_progress_store.read_newest_first() == ["a"]


def test_space_multi_select_ctrl_enter_pastes_all_marked_notes(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    # Space marks "c" and steps to "b"; space again marks "b".
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    assert "☑" in overlay.last_update()
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True
    )
    assert binding is not None and binding.action == "paste_command"
    # Marked notes paste top-to-bottom, joined by a blank line.
    assert binding.command == "c\n\nb"
    # Ctrl+Enter pastes but keeps every marked note in the active list.
    assert store.read_newest_first() == ["c", "b", "a"]
    assert controller.done_store.read_newest_first() == []
    assert controller.active is False


def test_space_multi_select_marks_all_done_on_right(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark b
    forward, binding, flush = controller.handle(
        _event(TODO_DONE_KEYCODE), shift_down=set()
    )
    assert (forward, binding, flush) == (False, None, None)
    assert store.read_newest_first() == ["a"]
    assert sorted(controller.done_store.read_newest_first()) == ["b", "c"]
    assert controller.active is True


def test_shift_down_range_selects_and_marks_done(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    # Shift+↓ anchors the range on "c" and extends it to "b".
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})
    view = overlay.last_update()
    assert "☑ c" in view and "☑ b" in view and "☑ a" not in view
    forward, binding, flush = controller.handle(
        _event(TODO_DONE_KEYCODE), shift_down=set()
    )
    assert (forward, binding, flush) == (False, None, None)
    assert store.read_newest_first() == ["a"]
    assert sorted(controller.done_store.read_newest_first()) == ["b", "c"]


def test_shift_up_shrinks_range_and_esc_clears(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})
    view = overlay.last_update()
    assert "☑ c" in view and "☑ b" in view and "☑ a" in view
    # Stepping back toward the anchor deselects the row just left.
    controller.handle(_event(ecodes.KEY_UP), shift_down={ecodes.KEY_LEFTSHIFT})
    view = overlay.last_update()
    assert "☑ c" in view and "☑ b" in view and "☑ a" not in view
    # A first Esc only clears the selection; the list stays open.
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert "☑" not in overlay.last_update()
    assert controller.active is True


def test_enter_sends_all_selected_notes_to_agent(tmp_path):
    """Shift multi-select + Enter promotes every repo-ready note into IP."""
    controller, overlay, store, _launcher, root = _repo_controller(
        tmp_path, notes=["a", "b", "c"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    for index in range(3):
        store.set_project_at(index, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})
    forward, binding, _ = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set()
    )
    assert forward is False and binding is None
    # Both selected notes promote to in progress; one selector run fans out.
    assert sorted(controller.in_progress_store.read_newest_first()) == ["b", "c"]
    assert store.read_newest_first() == ["a"]
    assert controller.mode == "agent"
    assert "2 selected notes" in overlay.last_update()


def test_space_multi_select_enter_promotes_all_repo_ready_to_in_progress(tmp_path):
    """Space multi-select + Enter lands every eligible note in In Progress."""
    controller, overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["alpha", "beta", "gamma"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    for index in range(3):
        store.set_project_at(index, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Newest-first: gamma, beta, alpha. Space marks and steps down.
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # gamma
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # beta

    forward, binding, _ = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set()
    )

    assert forward is False and binding is None
    assert sorted(controller.in_progress_store.read_newest_first()) == [
        "beta",
        "gamma",
    ]
    assert store.read_newest_first() == ["alpha"]
    assert controller.mode == "agent"
    assert "2 selected notes" in overlay.last_update()
    launcher.assert_not_called()


def test_pathless_project_send_does_not_enter_in_progress(tmp_path):
    """Enter on a pathless project shows the repo UI and leaves the note in todo."""
    controller, overlay, store, launcher, _root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))  # no repo path tagged
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.mode == "agent"
    assert controller._agent_stage == "project"
    assert store.read_newest_first() == ["ship it"]
    assert controller.in_progress_store.read_newest_first() == []
    launcher.assert_not_called()

    # Esc cancel must leave the note in its original collection.
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert store.read_newest_first() == ["ship it"]
    assert controller.in_progress_store.read_newest_first() == []


def test_mixed_multi_select_promotes_only_repo_ready_notes(tmp_path):
    """Mixed Space multi-select: only notes with a project repo promote/send."""
    controller, overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ready", "pathless", "also-ready"]
    )
    web = store.add_project("web", (10, 20, 30))
    store.set_project_path(web.id, str(root / "web"))
    bare = store.add_project("bare", (1, 2, 3))  # no path
    # Newest-first store order: also-ready, pathless, ready.
    pathless_id = next(
        entry.id
        for entry in store.read_entries_sorted()
        if entry.text == "pathless"
    )
    store.set_project_at(
        next(
            i
            for i, entry in enumerate(store.read_entries_sorted())
            if entry.text == "ready"
        ),
        web.id,
    )
    store.set_project_at(
        next(
            i
            for i, entry in enumerate(store.read_entries_sorted())
            if entry.text == "also-ready"
        ),
        web.id,
    )
    store.set_project_at(
        next(
            i
            for i, entry in enumerate(store.read_entries_sorted())
            if entry.text == "pathless"
        ),
        bare.id,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Mark all three with Space.
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # also-ready
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # pathless
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # ready

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert sorted(controller.in_progress_store.read_newest_first()) == [
        "also-ready",
        "ready",
    ]
    assert store.read_newest_first() == ["pathless"]
    assert controller.mode == "agent"
    assert "2 selected notes" in overlay.last_update()
    launcher.assert_not_called()
    # Pathless note must never have been promoted.
    assert pathless_id not in {
        entry.id for entry in controller.in_progress_store.read_entries_sorted()
    }


def test_right_promotes_every_selected_todo_note(tmp_path):
    """Right applies the todo-to-in-progress action to the whole selection."""
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=_SHIFT)

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())

    assert store.read_newest_first() == ["a"]
    assert sorted(controller.in_progress_store.read_newest_first()) == ["b", "c"]
    assert "☑" not in overlay.last_update()


def test_block_applies_to_every_selected_active_note(tmp_path):
    """B moves all selected todo rows to Blocked, not only the cursor row."""
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=_SHIFT)

    controller.handle(_event(ecodes.KEY_B), shift_down=set())

    assert store.read_newest_first() == ["a"]
    assert sorted(controller.blocked_store.read_newest_first()) == ["b", "c"]
    assert "☑" not in overlay.last_update()


def test_shift_left_demotes_every_selected_in_progress_note(tmp_path):
    """Shift+Left demotes all selected In Progress rows back to Todo."""
    controller, overlay, store = _controller(
        tmp_path, in_progress=["a", "b", "c"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=_SHIFT)

    controller.handle(_event(ecodes.KEY_LEFT), shift_down=_SHIFT)

    assert controller.in_progress_store.read_newest_first() == ["a"]
    assert sorted(store.read_newest_first()) == ["b", "c"]
    assert "☑" not in overlay.last_update()


def test_tag_applies_to_every_selected_active_note(tmp_path):
    """The tag submenu toggles the chosen tag on every marked active note."""
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    tag = store.add_tag("release", (20, 40, 60))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    marked_entries = store.read_entries_sorted()
    assert {entry.text for entry in marked_entries if tag.id in entry.tags} == {"b", "c"}


def test_scheduled_note_cannot_join_multi_selection(tmp_path):
    """Schedule rows remain single-note time controls, never batch targets."""
    controller, overlay, _ = _controller(
        tmp_path, notes=["todo"], scheduled=["scheduled"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=_SHIFT)

    assert controller._marked_ids == set()
    assert "☑" not in overlay.last_update()


def test_space_toggle_unmarks_note(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c, move to b
    # Move back up to c and toggle it off.
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    assert "☑" not in overlay.last_update()
    # Toggling off also stepped down to "b"; move back to "c".
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    # With nothing marked, Ctrl+Enter pastes the single selected note.
    _, binding, _ = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True
    )
    assert binding.command == "c"
    assert store.read_newest_first() == ["c", "b", "a"]


def test_f_on_todo_marks_done_without_pasting(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    forward, binding, flush = controller.handle(
        _event(TODO_DONE_KEYCODE), shift_down=set()
    )
    # No paste binding: the note leaves the active list, lands in done, and
    # the view stays open showing the remaining notes.
    assert (forward, binding, flush) == (False, None, None)
    assert store.read_newest_first() == ["b", "a"]
    assert controller.done_store.read_newest_first() == ["c"]
    assert controller.active is True
    assert "▶ c" not in overlay.last_update()


def test_ctrl_enter_pastes_keeps_note_with_deadline(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    store.update_deadline_at(0, "2030-01-02T03:04:00+00:00")
    dismissed = MagicMock()
    store.subscribe_notification_dismissed(dismissed)
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    note_id = store.read_entries_sorted()[0].id
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True
    )
    assert forward is False and flush is None
    assert binding is not None
    assert binding.action == "paste_command"
    assert binding.command == "c"
    assert binding.append_enter is False
    # Ctrl+Enter pastes but keeps the note in the active list.
    assert store.read_newest_first() == ["c", "b", "a"]
    assert controller.done_store.read_newest_first() == []
    assert controller.active is False
    assert overlay.calls[-1] == ("hide",)
    dismissed.assert_called_once_with(note_id)


def test_ctrl_enter_pastes_but_keeps(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True
    )
    assert binding.command == "c"
    # Kept in the store.
    assert store.read_newest_first() == ["c", "b", "a"]


def test_ctrl_enter_acknowledges_persistent_deadline_notification(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["due"])
    store.update_deadline_at(0, "2029-01-01T12:00:00+00:00")
    dismissed = MagicMock()
    store.subscribe_notification_dismissed(dismissed)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    note_id = store.read_entries_sorted()[0].id

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True)

    dismissed.assert_called_once_with(note_id)
    assert store.read_entries_sorted()[0].notified_at is not None


def test_right_on_empty_list_closes_view(tmp_path):
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert decision == (False, None, None)
    assert controller.active is False
    assert overlay.calls[-1] == ("hide",)


def test_navigation_on_empty_list_closes_view(tmp_path):
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert decision == (False, None, None)
    assert controller.active is False
    assert overlay.calls[-1] == ("hide",)


# -- Delete & used-notes history --------------------------------------------

def test_delete_removes_note_but_keeps_list_open(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    decision = controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert decision == (False, None, None)
    # Removed from the active stash, but the overlay stays open in view mode.
    assert store.read_newest_first() == ["b", "a"]
    assert controller.active is True
    assert controller.mode == "view"
    assert overlay.calls[-1][0] == "update"
    assert "▶ b" in overlay.last_update()


def test_delete_records_into_used_history(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c"
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.history_store.read_newest_first() == ["c"]


def test_delete_in_progress_deactivates_its_linked_session(tmp_path):
    """Deleting a live task queues the same session cleanup as marking it done."""
    controller, _, _ = _controller(tmp_path, in_progress=["working"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    cleaned: list[str] = []
    controller.set_agent_session_provider(
        lambda note_id: "sess-42" if note_id == entry.id else None
    )
    controller.set_session_cleanup(
        lambda session_id: cleaned.append(session_id) or True,
        thread_runner=lambda target: target(),
    )

    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())

    assert controller.in_progress_store.read_entries_sorted() == []
    assert controller.history_store.read_newest_first() == ["working"]
    assert cleaned == ["sess-42"]


def test_permanent_delete_in_progress_deactivates_its_linked_session(tmp_path):
    """Confirmed permanent deletion also queues linked session cleanup."""
    controller, _, _ = _controller(tmp_path, in_progress=["working"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    cleaned: list[str] = []
    controller.set_agent_session_provider(
        lambda note_id: "sess-42" if note_id == entry.id else None
    )
    controller.set_session_cleanup(
        lambda session_id: cleaned.append(session_id) or True,
        thread_runner=lambda target: target(),
    )

    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.in_progress_store.read_entries_sorted() == []
    assert controller.history_store.read_newest_first() == []
    assert cleaned == ["sess-42"]


def test_f_on_todo_moves_note_into_done(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" in Todo
    controller.handle(_event(TODO_DONE_KEYCODE), shift_down=set())
    assert store.read_newest_first() == ["b", "a"]
    assert controller.done_store.read_newest_first() == ["c"]
    assert controller.history_store.read_newest_first() == []


def test_f_marks_selected_todo_done_on_vibe_project(tmp_path):
    """F marks the keyboard-selected todo done even when its project is vibe.

    Regression for the § browse path: open with Down, move the cursor onto a
    non-default row whose project has vibe=True, press F. Only that highlighted
    note must land in done_notes; vibe must not block or divert todo→done
    (vibe only skips §+Right code review).
    """
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    # Plain project first so its notes sort above the vibe-tagged one (project
    # slot is a sort key), guaranteeing the vibe row is not the default cursor.
    plain_project = store.add_project("PlainShip", color=(10, 20, 30))
    vibe_project = store.add_project("VibeShip", color=(40, 80, 120))
    assert vibe_project is not None and plain_project is not None
    store.set_project_vibe(vibe_project.id, True)
    store.add("other plain A", project=plain_project.id)
    store.add("selected vibe", project=vibe_project.id)
    store.add("other plain B", project=plain_project.id)
    done_store = NotesStore(path=path, collection="done_notes", max_entries=200)
    controller = NotesModeController(
        store=store,
        translator=MagicMock(),
        overlay=RecordingOverlay(),
        in_progress_store=NotesStore(path=path, collection="in_progress_notes"),
        done_store=done_store,
    )
    assert TODO_DONE_KEYCODE == ecodes.KEY_F
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert len(controller.notes) == 3
    target = "selected vibe"
    # Default open lands on the top row, which must not be the vibe note.
    assert controller.notes[controller.cursor] != target
    while controller.notes[controller.cursor] != target:
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller.notes[controller.cursor] == target
    assert controller.cursor != 0
    assert controller._cursor_section() == "todo"
    decision = controller.handle(_event(TODO_DONE_KEYCODE), shift_down=set())
    assert decision == (False, None, None)
    active = store.read_newest_first()
    done = done_store.read_newest_first()
    assert done == ["selected vibe"]
    assert sorted(active) == ["other plain A", "other plain B"]
    assert "selected vibe" not in active
    # Vibe flag still set on the project after the mark-done move.
    reloaded = next(p for p in store.read_projects() if p.id == vibe_project.id)
    assert reloaded.vibe is True


def test_right_on_in_progress_moves_note_into_done(tmp_path):
    controller, _, store = _controller(
        tmp_path, notes=["a"], in_progress=["working"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert store.read_newest_first() == ["a"]
    assert controller.in_progress_store.read_newest_first() == []
    assert controller.done_store.read_newest_first() == ["working"]


class _CompletionReviewOpener:
    """Capture notes-list completion reviews without touching Git or notes."""

    def __init__(self):
        self.opened = []
        self.on_close = None

    def open_for_note(self, note_id, *, on_close):
        self.opened.append(note_id)
        self.on_close = on_close
        return False, None, None


def test_right_on_non_vibe_in_progress_opens_review_before_done(tmp_path):
    review = _CompletionReviewOpener()
    controller, _overlay, store = _controller(
        tmp_path, notes=["todo"], in_progress=["working"], review_controller=review
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller._entry_at_unified_index(controller.cursor)
    assert entry is not None

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())

    assert review.opened == [entry.id]
    assert controller.in_progress_store.read_newest_first() == ["working"]
    assert controller.done_store.read_newest_first() == []
    assert store.read_newest_first() == ["todo"]


def test_completion_review_close_refreshes_notes_after_confirmed_done(tmp_path):
    review = _CompletionReviewOpener()
    controller, overlay, _store = _controller(
        tmp_path, notes=["todo"], in_progress=["working"], review_controller=review
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert review.on_close is not None
    moved = controller.in_progress_store.move_at_to(0, "done_notes")
    assert moved is not None

    review.on_close()

    assert controller.in_progress_store.read_newest_first() == []
    assert controller.notes == ["todo"]
    assert ("set_color", NOTES_OVERLAY_COLOR) in overlay.calls
    assert ("show", "", True) in overlay.calls
    assert overlay.calls[-1][0] == "update"


def test_right_on_vibe_in_progress_keeps_direct_done_path(tmp_path):
    review = _CompletionReviewOpener()
    controller, _overlay, store = _controller(
        tmp_path, in_progress=["working"], review_controller=review
    )
    project = store.add_project("Fast", (40, 80, 120))
    assert project is not None
    store.set_project_vibe(project.id, True)
    controller.in_progress_store.set_project_at(0, project.id)
    controller.enter_view(from_top=True, paginated=False)

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())

    assert review.opened == []
    assert controller.in_progress_store.read_newest_first() == []
    assert controller.done_store.read_newest_first() == ["working"]


def test_enter_on_in_progress_attaches_live_acc_session(tmp_path, monkeypatch, session_placement):
    """Check session reopening through the Notes interface.

    Parameters: tmp_path - temporary notes directory; monkeypatch - dependency fixture; session_placement - captured workspace switch and move calls.
    Returns: None.
    """
    print(f'tmp_path={tmp_path} monkeypatch={monkeypatch} session_placement={session_placement}')
    controller, _, store = _controller(
        tmp_path, notes=["a"], in_progress=["working"]
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(
        (argv, cwd, extra_env)
    )
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_agent_session_provider(
        lambda note_id: "sess-42" if note_id == entry.id else None
    )
    monkeypatch.setattr(controller, "_wait_for_session_window", lambda *_args, **_kwargs: 0)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert decision == (False, None, None)
    assert launched == [
        (
            ["agent-command-center", "sessions", "attach", "sess-42"],
            controller.projects_root,
            {"PHRASE_AUTOMATION_WORKSPACE": "6", "_NOTES_SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT": "1"},
        )
    ]
    # The note stays exactly where it was: attach never mutates the lists.
    assert controller.in_progress_store.read_newest_first() == ["working"]
    assert store.read_newest_first() == ["a"]
    assert session_placement, "session reopen must place the unassigned window"
    print(None)


def test_enter_on_open_in_progress_focuses_window_without_relaunch(tmp_path, monkeypatch, session_placement):
    """Check session reopening through the Notes interface.

    Parameters: tmp_path - temporary notes directory; monkeypatch - dependency fixture; session_placement - captured workspace switch and move calls.
    Returns: None.
    """
    print(f'tmp_path={tmp_path} monkeypatch={monkeypatch} session_placement={session_placement}')
    controller, _, store = _controller(
        tmp_path, notes=["a"], in_progress=["working"]
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_agent_session_provider(lambda note_id: "sess-42")
    controller.set_live_tmux_provider(lambda note_id: "acc-working")
    # The session already owns an on-screen Kitty window.
    monkeypatch.setattr(controller, "_resolve_session_window", lambda nid, tmux: 4242)
    activated = []
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.activate_window",
        lambda window_id, logger=None: activated.append(window_id) or True,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert decision == (False, None, None)
    # No duplicate attach; the existing window is activated (switching to its
    # workspace when different) instead.
    assert launched == []
    assert activated == ["4242"]
    assert controller.in_progress_store.read_newest_first() == ["working"]
    assert session_placement, "session reopen must place the unassigned window"
    print(None)


def test_enter_on_closed_in_progress_launches_attach(tmp_path, monkeypatch, session_placement):
    """Check session reopening through the Notes interface.

    Parameters: tmp_path - temporary notes directory; monkeypatch - dependency fixture; session_placement - captured workspace switch and move calls.
    Returns: None.
    """
    print(f'tmp_path={tmp_path} monkeypatch={monkeypatch} session_placement={session_placement}')
    controller, _, _ = _controller(tmp_path, in_progress=["working"])
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)
    controller.set_agent_session_provider(lambda note_id: "sess-42")
    controller.set_live_tmux_provider(lambda note_id: "acc-working")
    # No window resolves for the live session, so a fresh attach must launch.
    monkeypatch.setattr(controller, "_resolve_session_window", lambda nid, tmux: 0)
    monkeypatch.setattr(controller, "_wait_for_session_window", lambda *_args, **_kwargs: 0)
    activated = []
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.activate_window",
        lambda window_id, logger=None: activated.append(window_id) or True,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert launched == [["agent-command-center", "sessions", "attach", "sess-42"]]
    assert activated == []
    assert session_placement, "session reopen must place the unassigned window"
    print(None)


def test_ctrl_shift_r_reuses_open_path_for_all_in_progress_sessions(
    tmp_path, monkeypatch
):
    controller, _, _ = _controller(
        tmp_path, in_progress=["one", "two", "three"]
    )
    entries = controller.in_progress_store.read_entries_sorted()
    sessions = {entry.id: f"sess-{entry.text}" for entry in entries}
    controller.set_agent_session_provider(lambda note_id: sessions.get(note_id))
    controller.set_live_tmux_provider(lambda note_id: "acc-live")
    # "two" is already on screen; the other two have no window.
    open_ids = {entries[1].id}
    monkeypatch.setattr(
        controller,
        "_resolve_session_window",
        lambda nid, tmux: 999 if nid in open_ids else 0,
    )
    monkeypatch.setattr(controller, "_wait_for_session_windows", lambda *_args, **_kwargs: {})
    activated = []
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.activate_window",
        lambda window_id, logger=None: activated.append(window_id) or True,
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv[-1])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(
        _event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True
    )
    assert decision == (False, None, None)
    # Bulk reopen attaches closed sessions without activating existing windows.
    assert sorted(launched) == ["sess-one", "sess-three"]
    assert activated == []


def test_ctrl_shift_r_without_sessions_is_a_noop(tmp_path):
    controller, _, _ = _controller(tmp_path, in_progress=["one"])
    controller.set_agent_session_provider(lambda note_id: None)
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(
        _event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True
    )
    assert decision == (False, None, None)
    assert launched == []


def test_enter_on_in_progress_without_live_session_is_a_noop(tmp_path):
    controller, _, store = _controller(
        tmp_path, notes=["a"], in_progress=["working"]
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)
    controller.set_agent_session_provider(lambda note_id: None)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # Swallowed with no launch, no paste, and no forward to the OS.
    assert decision == (False, None, None)
    assert launched == []
    assert controller.in_progress_store.read_newest_first() == ["working"]
    assert store.read_newest_first() == ["a"]


def test_enter_on_in_progress_without_provider_is_a_noop(tmp_path):
    controller, _, _ = _controller(tmp_path, in_progress=["working"])
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert decision == (False, None, None)
    assert launched == []
    assert controller.in_progress_store.read_newest_first() == ["working"]


def test_ctrl_enter_does_not_record_kept_note(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True)
    # Kept notes stay in the active list, so nothing is recorded as "used".
    assert controller.history_store.read_newest_first() == []


def test_home_opens_used_notes_view(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["a"], history=["x", "y"], with_done_store=False)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    assert controller.list_kind == "history"
    assert "🗂 archive" in overlay.last_update()
    assert "▶ y" in overlay.last_update()  # newest archived note on top


def test_home_toggles_back_to_active_list(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a"], history=["x"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    assert controller.list_kind == "active"


def test_home_from_empty_active_list_still_shows_history(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=[], history=["kept"], with_done_store=False)
    controller.open_for_trigger(ecodes.KEY_DOWN)  # empty active list
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    assert controller.list_kind == "history"
    assert "▶ kept" in overlay.last_update()


def test_history_right_pastes_used_note(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["a"], history=["x", "y"], with_done_store=False)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())  # history view
    _, binding, _ = controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert binding is not None
    assert binding.command == "y"  # newest used note
    assert controller.active is False
    assert overlay.calls[-1] == ("hide",)


def test_history_delete_drops_from_history_only(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["a"], history=["x", "y"], with_done_store=False
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())  # history view
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())  # arm drop "y"
    assert controller.history_store.read_newest_first() == ["y", "x"]
    assert "enter-confirm" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.history_store.read_newest_first() == ["x"]
    assert controller.list_kind == "history"
    assert controller.active is True
    assert store.read_newest_first() == ["a"]  # active list untouched


def test_history_r_recovers_note_to_active_list(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a"], history=["x", "y"], with_done_store=False)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())

    controller.handle(_event(ecodes.KEY_R), shift_down=set())

    assert store.read_newest_first() == ["y", "a"]
    assert controller.history_store.read_newest_first() == ["x"]
    assert controller.list_kind == "history"
    assert controller.active is True
    _assert_help_documents("recover the note into the active list")


def test_pagedown_opens_used_archive_and_toggles_back(tmp_path):
    controller, overlay, _ = _controller(
        tmp_path, notes=["a"], history=["x", "y"], with_done_store=True, done=["b"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_PAGEDOWN), shift_down=set())
    assert controller.list_kind == "history"
    rendered = overlay.last_update()
    assert "🗂 archive" in rendered
    assert "PgDn-back" in rendered.splitlines()[-1]
    controller.handle(_event(ecodes.KEY_PAGEDOWN), shift_down=set())
    assert controller.list_kind == "active"
    # The way back into the archive is documented on the F1 screen.
    _assert_help_documents("PgDn", "archive list")


def test_pagedown_reaches_used_archive_when_done_store_configured(tmp_path):
    controller, overlay, _ = _controller(
        tmp_path, notes=["a"], history=["archived"], with_done_store=True, done=["b"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_PAGEDOWN), shift_down=set())
    assert controller.list_kind == "history"
    assert "🗂 archive" in overlay.last_update()
    assert "▶ archived" in overlay.last_update()


def test_pagedown_toggles_back_from_empty_used_archive(tmp_path):
    controller, overlay, _ = _controller(
        tmp_path, notes=["a"], history=[], with_done_store=True, done=["b"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_PAGEDOWN), shift_down=set())
    assert controller.list_kind == "history"
    assert controller.active is True
    assert "no archived notes" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_PAGEDOWN), shift_down=set())
    assert controller.list_kind == "active"
    assert controller.active is True
    assert "F1-hotkeys" in overlay.last_update().splitlines()[-1]


def test_delete_archives_every_marked_note(tmp_path):
    """Plain Delete with a multi-selection archives the whole selection."""
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark b
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert store.read_newest_first() == ["a"]
    assert sorted(controller.history_store.read_newest_first()) == ["b", "c"]
    # The selection is consumed so the next Delete acts on the cursor row only.
    assert controller._marked_ids == set()


def test_shift_delete_confirmation_permanently_drops_every_marked_note(tmp_path):
    """Shift+Delete arms one prompt covering all marks and drops them on Enter."""
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["a", "b", "c"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark b
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=_SHIFT)
    # One prompt, counting the selection rather than naming a single note.
    assert "2 selected notes" in confirm.last_update()
    assert store.read_newest_first() == ["c", "b", "a"]
    # Esc keeps every marked note.
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert store.read_newest_first() == ["c", "b", "a"]
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == ["a"]
    # Permanent delete never records the notes in the used archive.
    assert controller.history_store.read_newest_first() == []
    assert controller._marked_ids == set()


def test_shift_delete_requires_confirmation_before_permanent_removal(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c"
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=_SHIFT)
    assert store.read_newest_first() == ["c", "b", "a"]
    assert controller.history_store.read_newest_first() == []
    assert "enter-confirm" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert store.read_newest_first() == ["c", "b", "a"]
    assert controller.history_store.read_newest_first() == []
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == ["b", "a"]
    assert controller.history_store.read_newest_first() == []


def test_shift_delete_shows_confirmation_popup_window(tmp_path):
    """Shift+Delete routes the prompt to a centred popup, not the bottom footer.

    With a dedicated ``confirm_overlay`` wired, the main notes list keeps its
    normal browse hint (no inline ``enter-confirm`` footer) while the popup
    window shows the danger confirmation, and it is hidden again on
    cancel/confirm.
    """
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["a", "b", "c"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c"
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=_SHIFT)
    # The main list footer stays the normal browse hint.
    assert "enter-confirm" not in overlay.last_update()
    # The popup window was shown with the confirmation text.
    assert ("show", "", True) in confirm.calls
    assert "enter-confirm" in confirm.last_update()
    assert "esc-cancel" in confirm.last_update()
    assert "permanently delete" in confirm.last_update()
    # Esc cancels: note survives and the popup is hidden.
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert store.read_newest_first() == ["c", "b", "a"]
    assert confirm.calls[-1] == ("hide",)
    # Footer returns to the normal browse hint (no inline confirmation).
    assert "enter-confirm" not in overlay.last_update()
    # Re-arm and confirm with Enter: note is permanently removed, popup hidden.
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == ["b", "a"]
    assert controller.history_store.read_newest_first() == []
    assert confirm.calls[-1] == ("hide",)


def test_archive_delete_cancel_then_confirm(tmp_path):
    controller, overlay, _ = _controller(
        tmp_path, notes=["a"], history=["x", "y"], with_done_store=False
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_PAGEDOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.history_store.read_newest_first() == ["y", "x"]
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.history_store.read_newest_first() == ["y", "x"]
    assert "del-delete(confirm)" in overlay.last_update().splitlines()[-1]
    # Release the first physical Delete press; without it the duplicate
    # value-1 guard treats the second press as the same hold and drops it.
    controller.handle(_event(ecodes.KEY_DELETE, value=0), shift_down=set())
    # Simulate the anti-repeat cooldown window elapsing between the two
    # deliberate presses (a human re-press is slower than 0.28s).
    controller._browse_move_cool_until.clear()
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.history_store.read_newest_first() == ["x"]


def test_history_escape_returns_to_active_list(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a"], history=["x"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())  # history view
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.list_kind == "active"
    assert controller.active is True


@pytest.mark.parametrize("view_key", [ecodes.KEY_D, ecodes.KEY_HOME])
def test_backspace_returns_from_daily_and_history_views(tmp_path, view_key):
    """Return from a secondary notes list with Backspace.

    Parameters: tmp_path - isolated notes directory; view_key - key selecting the secondary list.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, view_key={view_key}")
    controller, _, _ = _controller(tmp_path, notes=["active"], history=["old"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(view_key), shift_down=set())
    assert controller.list_kind != "active"
    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    assert controller.list_kind == "active"
    assert controller.active
    print(None)


# -- Compose ----------------------------------------------------------------

def test_compose_enter_saves_note(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    decision = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert decision == (False, None, None)
    assert store.read_newest_first() == ["hi"]
    assert controller.active is False
    assert overlay.calls[-1] == ("hide",)


def test_compose_hides_time_editing_hotkeys_until_time_is_configured(tmp_path):
    controller, overlay, _ = _controller(tmp_path)

    controller.open_for_trigger(ecodes.KEY_LEFT)

    rendered = overlay.last_update()
    for token in ("Ctrl+H/M/L priority", "Ctrl+T add time"):
        assert token in rendered
    for token in ("Alt+←/→", "Alt+↑/↓", "Ctrl+N notification"):
        assert token not in rendered


def test_compose_ctrl_priority_is_inline_and_persisted(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_H), shift_down=set(), ctrl_down=True)
    high_line = overlay.last_update().splitlines()[0]
    assert high_line.startswith(PRIORITY_ROW_MARKERS["high"])
    plain, markup = notes_overlay_markup(high_line)
    assert "HIGH" not in plain
    assert f'foreground="{PRIORITY_TEXT_COLORS["high"]}"' in markup
    assert controller._editor.buffer == "hi"

    controller.handle(_event(ecodes.KEY_M), shift_down=set(), ctrl_down=True)
    assert overlay.last_update().splitlines()[0].startswith(
        PRIORITY_ROW_MARKERS["medium"]
    )
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), ctrl_down=True)
    assert overlay.last_update().splitlines()[0].startswith(
        PRIORITY_ROW_MARKERS["low"]
    )
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), ctrl_down=True)
    assert not overlay.last_update().splitlines()[0].startswith(
        tuple(PRIORITY_ROW_MARKERS.values())
    )
    controller.handle(_event(ecodes.KEY_H), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_entries_sorted()[0].priority == "high"


def test_compose_ctrl_j_toggles_pin_and_saves_it(tmp_path):
    """Ctrl+J toggles the pin on a draft without inserting or losing text."""
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "ship it")

    controller.handle(
        _event(ecodes.KEY_J), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True
    )
    assert controller._compose_pinned is False
    controller.handle(_event(ecodes.KEY_J), shift_down=set())
    assert controller._editor.buffer == "ship itj"
    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())

    controller.handle(_event(ecodes.KEY_J), shift_down=set(), ctrl_down=True)
    assert controller._compose_pinned is True
    assert PIN_MARKER in overlay.last_update().splitlines()[0]
    assert controller._editor.buffer == "ship it"

    controller.handle(_event(ecodes.KEY_J), shift_down=set(), ctrl_down=True)
    assert controller._compose_pinned is False
    controller.handle(_event(ecodes.KEY_J), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    saved = store.read_entries_sorted()[0]
    assert saved.text == "ship it"
    assert saved.pinned is True


def test_compose_ctrl_t_adds_time_without_leaving_text_editor(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)

    assert controller.mode == "compose"
    assert controller._editor.buffer == "hi"
    assert controller._date_editor_popup["kind"] == "deadline"
    assert "deadline" in overlay.last_update().lower()
    assert "Alt+" not in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # Close the metadata popup, then submit the compose draft.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_entries_sorted()[0].deadline is not None


def test_f2_text_edit_leaves_metadata_alone_and_list_ctrl_t_removes_time(tmp_path):
    """F2 edits only text; a note's deadline is removed with the list's Ctrl+T."""
    controller, overlay, store = _controller(tmp_path, notes=["hi"])
    store.update_deadline_at(0, "2030-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # F2 enters inline text editing without touching the deadline metadata.
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == "text_edit"
    _type(controller, " x")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].text == "hi x"
    assert store.read_entries_sorted()[0].deadline is not None  # preserved

    # Removing the deadline is done straight from the list with Ctrl+T.
    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    assert store.read_entries_sorted()[0].deadline is None


# -- Compose project quick-assign (Ctrl+1-0) ---------------------------------


def _add_projects(store, *names):
    """Create projects directly in the store with distinct colors."""
    for index, name in enumerate(names):
        store.add_project(name, (index * 30 % 256, (index * 60 + 40) % 256, (index * 90 + 80) % 256))


def _expanded_overlay(text: str, width: int = 120) -> str:
    """Return overlay text with catalog payload lines packed into columns.

    The compose catalogs ship as a single encoded payload line that only the
    GTK helper can size, so tests run the display formatter to see the rows the
    user actually reads.

    Args:
        text: Raw overlay body as the controller rendered it.
        width: Character budget the helper is pretending to have.

    Returns:
        The formatted overlay body.
    """
    from src.overlay.notes_display import format_notes_overlay_text

    return format_notes_overlay_text(text, width)


def _project_metric_plain(text: str) -> str:
    """Strip invisible color delimiters to assert what a project row displays."""
    from src.overlay.notes_display import (
        FORK_FG_END,
        FORK_FG_MARKER,
        STAR_FG_END,
        STAR_FG_MARKER,
    )

    for marker in (STAR_FG_MARKER, STAR_FG_END, FORK_FG_MARKER, FORK_FG_END):
        text = text.replace(marker, "")
    return text


def test_compose_lists_projects_with_slot_hotkeys(tmp_path):
    """Compose shows every project with its bare slot number, tagged one checked."""
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, *[f"p{index}" for index in range(11)])
    controller.enter_compose()

    text = _expanded_overlay(overlay.last_update())
    assert "projects" in text
    assert " 1 p0" in text
    # The label counts the slot the user sees, not the key: slot 10 reads
    # "10" (typed with 0) and the Right Ctrl bank continues at 11.
    assert "10 p9" in text
    assert "11 p10" in text
    # The chord prefixes live in the hint line, never on the rows.
    assert "LCtrl+1 p0" not in text
    assert "RCtrl+11 p10" not in text
    assert "✓" not in text

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True)
    assert " 1 p0 ✓" in _project_metric_plain(
        _expanded_overlay(overlay.last_update())
    )


def test_compose_catalogs_pack_into_columns(tmp_path):
    """Twenty projects occupy a handful of packed rows, not twenty lines."""
    controller, _overlay, store = _controller(tmp_path)
    _add_projects(store, *[f"p{index}" for index in range(20)])
    controller.enter_compose()

    from src.overlay.notes_display import _cells_from_catalog_payload, pack_display_columns

    lines = controller._compose_project_catalog_lines()
    # A header plus one payload line the helper packs at its measured width.
    assert len(lines) == 2
    assert lines[0] == "projects"
    cells = _cells_from_catalog_payload(lines[1])
    assert cells is not None and len(cells) == 20

    rows = pack_display_columns(cells, columns=3)
    assert len(rows) == 7
    # Reading order is row-major: the first row carries slots 1, 2, 3 and the
    # second row picks up at 4 — left to right, then down.
    assert " 1 p0" in rows[0]
    assert " 2 p1" in rows[0]
    assert " 3 p2" in rows[0]
    assert " 4 p3" in rows[1]
    assert "20 p19" in rows[6]


def test_compose_project_catalog_empty_without_projects(tmp_path):
    """No projects means no catalog rows — nothing to advertise."""
    controller, overlay, _store = _controller(tmp_path)
    controller.enter_compose()

    assert controller._compose_project_catalog_lines() == []
    assert "projects\n" not in overlay.last_update()


def test_compose_lists_projects_added_after_last_browse(tmp_path):
    """The project cache is refreshed on compose entry, not only on browse."""
    controller, overlay, store = _controller(tmp_path)
    controller.enter_compose()
    _add_projects(store, "late")
    controller.enter_compose()

    assert " 1 late" in _expanded_overlay(overlay.last_update())


def test_compose_lists_agent_presets_with_super_hotkeys(tmp_path):
    """Compose shows stored agent presets with their bare slot numbers."""
    controller, overlay, store = _controller(tmp_path)
    store.add_agent_preset("ca", "gpt-6-astra", "xhigh")
    controller.enter_compose()

    text = _expanded_overlay(overlay.last_update())
    assert "models" in text
    assert " 1 ca · gpt-6-astra · xhigh" in text
    assert " 1 ca · gpt-6-astra · xhigh ✓" not in text
    assert "Super+1 ca" not in text

    controller._apply_compose_agent_preset_by_slot(0)  # slots are zero-based
    assert " 1 ca · gpt-6-astra · xhigh ✓" in _expanded_overlay(controller._render_compose())


def test_compose_ctrl_digit_tags_first_project_by_slot(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, "alpha", "beta")
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True)

    assert controller.mode == "compose"
    assert controller._compose_project == store.read_projects()[0].id
    # The colored project square appears at the row's left edge.
    assert PROJECT_ROW_MARKER in overlay.last_update()
    # No literal digit is inserted into the note text.
    assert controller._editor.buffer == "hi"
    # The compose legend advertises Left/Right Ctrl project banks.
    footer = overlay.last_update().splitlines()[-1]
    assert "LCtrl+1-0" in footer or "Ctrl+1-0" in footer


def test_compose_ctrl_digit_selects_second_slot(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, "alpha", "beta")
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_2), shift_down=set(), ctrl_down=True)

    assert controller._compose_project == store.read_projects()[1].id


def test_compose_ctrl_digit_toggle_clears_project(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, "alpha")
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True)
    assert controller._compose_project is not None

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True)

    assert controller._compose_project is None
    # Only the draft line is checked: the compose catalog below it always
    # renders a color square per project, tagged or not.
    assert PROJECT_ROW_MARKER not in overlay.last_update().splitlines()[0]
    assert controller._editor.buffer == "hi"


def test_compose_ctrl_digit_persists_project_on_save(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, "alpha", "beta")
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True)

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert store.read_entries_sorted()[0].project == store.read_projects()[0].id
    assert controller.active is False


def test_compose_ctrl_digit_out_of_range_is_noop(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, "alpha")  # only one project
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_2), shift_down=set(), ctrl_down=True)

    assert controller._compose_project is None
    assert controller.mode == "compose"
    assert controller._editor.buffer == "hi"


def test_compose_ctrl_zero_selects_tenth_slot(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, *(f"p{i}" for i in range(10)))
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_0), shift_down=set(), ctrl_down=True)

    assert controller._compose_project == store.read_projects()[9].id


def test_compose_ctrl_digit_without_projects_is_noop(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True)

    assert controller._compose_project is None
    assert controller._editor.buffer == "hi"
    assert controller.mode == "compose"


# -- LCtrl / RCtrl project banks (1–10 / 11–20) --------------------------------


def _twenty_project_names():
    """Return twenty distinct project names for full L/R Ctrl bank coverage."""
    return tuple(f"p{i:02d}" for i in range(20))


def test_compose_left_ctrl_digit_tags_first_bank_project(tmp_path):
    """Left Ctrl+1 tags project index 0; Left Ctrl+0 tags index 9 while composing."""
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, *_twenty_project_names())
    projects = store.read_projects()
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=True,
        right_ctrl_down=False,
    )
    assert controller._compose_project == projects[0].id
    assert controller._editor.buffer == "hi"

    controller.handle(
        _event(ecodes.KEY_0),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=True,
        right_ctrl_down=False,
    )
    assert controller._compose_project == projects[9].id
    assert controller._editor.buffer == "hi"
    assert controller.mode == "compose"


def test_compose_right_ctrl_digit_tags_second_bank_project(tmp_path):
    """Right Ctrl+1/2/0 tags projects at indices 10, 11, 19 while composing."""
    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, *_twenty_project_names())
    projects = store.read_projects()
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "draft")

    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=False,
        right_ctrl_down=True,
    )
    assert controller._compose_project == projects[10].id
    assert controller._editor.buffer == "draft"

    controller.handle(
        _event(ecodes.KEY_2),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=False,
        right_ctrl_down=True,
    )
    assert controller._compose_project == projects[11].id

    controller.handle(
        _event(ecodes.KEY_0),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=False,
        right_ctrl_down=True,
    )
    assert controller._compose_project == projects[19].id
    assert controller._editor.buffer == "draft"
    assert controller.mode == "compose"


def test_compose_right_ctrl_digit_out_of_range_is_noop(tmp_path):
    """Right Ctrl+1 with only ten projects does not change the draft project."""
    controller, _, store = _controller(tmp_path)
    _add_projects(store, *(f"p{i}" for i in range(10)))
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=False,
        right_ctrl_down=True,
    )

    assert controller._compose_project is None
    assert controller._editor.buffer == "hi"
    assert controller.mode == "compose"


def test_compose_right_ctrl_digit_toggle_clears_project(tmp_path):
    """Second press of the same Right Ctrl chord clears the compose project tag."""
    controller, _, store = _controller(tmp_path)
    _add_projects(store, *_twenty_project_names())
    projects = store.read_projects()
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=False,
        right_ctrl_down=True,
    )
    assert controller._compose_project == projects[10].id

    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=False,
        right_ctrl_down=True,
    )

    assert controller._compose_project is None
    assert controller._editor.buffer == "hi"


def test_compose_both_ctrl_digit_uses_left_bank(tmp_path):
    """When both Ctrl keys are held, the Left bank (indices 0–9) wins."""
    controller, _, store = _controller(tmp_path)
    _add_projects(store, *_twenty_project_names())
    projects = store.read_projects()
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=True,
        right_ctrl_down=True,
    )

    assert controller._compose_project == projects[0].id
    assert controller._editor.buffer == "hi"


def test_view_left_ctrl_digit_tags_first_bank_project(tmp_path):
    """Left Ctrl+1 / +0 tags project indices 0 and 9 on the browse list."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    _add_projects(store, *_twenty_project_names())
    projects = store.read_projects()
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=True,
        right_ctrl_down=False,
    )
    assert store.read_entries_sorted()[0].project == projects[0].id

    controller.handle(
        _event(ecodes.KEY_0),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=True,
        right_ctrl_down=False,
    )
    assert store.read_entries_sorted()[0].project == projects[9].id


def test_view_right_ctrl_digit_tags_second_bank_project(tmp_path):
    """Right Ctrl+1/2/0 tags project indices 10, 11, 19 on the browse list."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    _add_projects(store, *_twenty_project_names())
    projects = store.read_projects()
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=False,
        right_ctrl_down=True,
    )
    assert store.read_entries_sorted()[0].project == projects[10].id

    controller.handle(
        _event(ecodes.KEY_2),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=False,
        right_ctrl_down=True,
    )
    assert store.read_entries_sorted()[0].project == projects[11].id

    controller.handle(
        _event(ecodes.KEY_0),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=False,
        right_ctrl_down=True,
    )
    assert store.read_entries_sorted()[0].project == projects[19].id


def test_view_right_ctrl_digit_out_of_range_is_noop(tmp_path):
    """Right Ctrl+1 with only ten projects leaves the note's project unchanged."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    _add_projects(store, *(f"p{i}" for i in range(10)))
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=False,
        right_ctrl_down=True,
    )

    assert store.read_entries_sorted()[0].project is None


def test_view_right_ctrl_digit_toggle_clears_project(tmp_path):
    """Second press of the same Right Ctrl browse chord clears the project tag."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    _add_projects(store, *_twenty_project_names())
    projects = store.read_projects()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=False,
        right_ctrl_down=True,
    )
    assert store.read_entries_sorted()[0].project == projects[10].id

    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=False,
        right_ctrl_down=True,
    )

    assert store.read_entries_sorted()[0].project is None


def test_text_edit_right_ctrl_digit_assigns_second_bank_project(tmp_path):
    """Right Ctrl+1 assigns project index 10 while editing note text inline."""
    controller, _, store = _controller(tmp_path, notes=["hi"])
    _add_projects(store, *_twenty_project_names())
    projects = store.read_projects()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())

    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=False,
        right_ctrl_down=True,
    )

    assert controller.mode == "text_edit"
    assert controller._editor.buffer == "hi"
    assert store.read_entries_sorted()[0].project == projects[10].id


def test_project_quick_assign_slot_helper_banks():
    """Pure slot helper: Right Ctrl alone offsets by ten; Left/both stay page 1."""
    from src.hotkey.notes_mode import project_quick_assign_slot

    assert project_quick_assign_slot(0, left_ctrl_down=True, right_ctrl_down=False) == 0
    assert project_quick_assign_slot(9, left_ctrl_down=True, right_ctrl_down=False) == 9
    assert project_quick_assign_slot(0, left_ctrl_down=False, right_ctrl_down=True) == 10
    assert project_quick_assign_slot(1, left_ctrl_down=False, right_ctrl_down=True) == 11
    assert project_quick_assign_slot(9, left_ctrl_down=False, right_ctrl_down=True) == 19
    assert project_quick_assign_slot(0, left_ctrl_down=False, right_ctrl_down=False) == 0
    assert project_quick_assign_slot(0, left_ctrl_down=True, right_ctrl_down=True) == 0


def test_compose_plain_arrows_navigate_and_adjust_time_without_moving_caret(tmp_path):
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    initial_deadline = controller._deadline_value
    initial_caret = controller._editor.cursor

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert controller._deadline_field == 1
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())

    assert controller._deadline_value != initial_deadline
    assert controller._editor.cursor == initial_caret
    assert "deadline" in overlay.last_update().lower()


def test_compose_ctrl_n_toggles_notification_and_ctrl_b_keeps_readline_behavior(
    tmp_path,
):
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_B), shift_down=set(), ctrl_down=True)
    assert "🔕" not in overlay.last_update()
    assert controller._editor.cursor == 1  # Existing readline Ctrl+B behavior.
    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    assert "deadline" in overlay.last_update().lower()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_B), shift_down=set(), ctrl_down=True)
    assert controller._editor.cursor == 0
    assert "🔔" in overlay.last_update().splitlines()[0]
    controller.handle(_event(ecodes.KEY_N), shift_down=set(), ctrl_down=True)
    assert "🔕" in overlay.last_update().splitlines()[0]
    controller.handle(_event(ecodes.KEY_N), shift_down=set(), ctrl_down=True)
    assert "🔔" in overlay.last_update().splitlines()[0]


def test_text_edit_only_changes_text_and_keeps_all_other_metadata(tmp_path):
    """Inline F2 editing writes only the note text; metadata is left intact.

    (Priority/deadline/etc. are changed straight from the list with their own
    keys — no longer inside the note editor, which is text-only now.)
    """
    controller, _, store = _controller(tmp_path, notes=["hi"])
    store.set_priority_at(0, "low")
    store.update_deadline_at(0, "2030-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())

    _type(controller, " there")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.text == "hi there"
    assert entry.priority == "low"  # untouched
    assert entry.deadline is not None  # untouched


def test_f2_edits_selected_note_and_preserves_metadata(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["hi"])
    store.set_priority_at(0, "high")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    # Editing happens in place; the list is still on screen with the edited
    # row shown as a live editor.
    assert controller.mode == "text_edit"
    assert "📝" in overlay.last_update()
    assert "hi" in overlay.last_update()
    _type(controller, " a")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.text == "hi a"
    assert entry.priority == "high"  # metadata preserved through a text edit
    assert controller.active is True
    assert controller.mode == "view"
    assert controller.list_kind == "active"
    assert "▶ hi a" in overlay.last_update()


def test_f2_keeps_all_other_notes_visible_while_editing(tmp_path):
    """The whole list stays on screen; only the selected row becomes an editor."""
    controller, overlay, store = _controller(tmp_path, notes=["first", "second", "third"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "third" (newest)

    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == "text_edit"
    rendered = overlay.last_update()
    # Every other note is still listed while the selected one is edited.
    assert "first" in rendered
    assert "second" in rendered
    assert "📝 third█" in rendered
    # The editing hint is shown at the bottom, listing the metadata keymap.
    assert "📝 editing" in rendered
    assert "Enter/Esc save & stop" in rendered
    assert "Ctrl+H/M/L priority" in rendered
    assert "Super+1-0 model" in rendered


def test_f2_editing_row_uses_expanded_caret_so_long_text_auto_wraps(tmp_path):
    """The edited row carries the ▶⤷ expanded caret so its text wraps instead of
    being cut with an ellipsis at the screen edge (auto-expand while editing)."""
    from src.overlay.notes_display import format_notes_overlay_text

    controller, overlay, store = _controller(tmp_path, notes=["hi"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " " + "word " * 40)

    rendered = overlay.last_update()
    edit_row = next(line for line in rendered.splitlines() if "📝" in line and "editing" not in line)
    assert edit_row.startswith("▶⤷ ")  # expanded caret, not the truncating "▶ "

    # Through the display formatter the long row wraps to several lines with no
    # ellipsis, so the whole note stays visible while typing.
    formatted = format_notes_overlay_text(edit_row, 40)
    assert "…" not in formatted
    assert len(formatted.splitlines()) > 1
    assert formatted.replace("\n", " ").count("word") == 40


def test_f2_esc_also_saves_the_text_edit_and_stops_editing(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["hi"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " there")

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "view"
    assert controller.active is True  # Esc stops editing, does not close the list
    assert store.read_entries_sorted()[0].text == "hi there"


def test_f2_esc_stays_on_the_edited_note_instead_of_jumping_to_the_top(tmp_path):
    """Esc saves in place: the cursor stays on the note, like Enter."""
    controller, _, store = _controller(
        tmp_path, notes=["t1"], in_progress=["ip1"]
    )
    controller.enter_view(from_top=False, paginated=False)
    controller.expanded = True
    assert controller.cursor == 1  # the Todo row, below the In Progress block
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " x")

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert store.read_entries_sorted()[0].text == "t1 x"
    # The row is resolved across every rendered block, so the saved note keeps
    # the selection rather than dropping back to row 0.
    assert controller.cursor == 1
    # The view is refreshed in place, never reopened, so view state survives.
    assert controller.expanded is True


def test_f2_enter_stays_on_the_edited_note_across_blocks(tmp_path):
    """Enter saves in place too, keeping the cursor on the edited note."""
    controller, _, _ = _controller(tmp_path, notes=["t1"], in_progress=["ip1"])
    controller.enter_view(from_top=False, paginated=False)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " x")

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.cursor == 1


def test_text_edit_ctrl_hml_sets_priority_without_typing(tmp_path):
    """Ctrl+H/M/L set priority while editing; the letters are not typed as text."""
    controller, overlay, store = _controller(tmp_path, notes=["hi"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())

    controller.handle(_event(ecodes.KEY_H), shift_down=set(), ctrl_down=True)

    assert controller.mode == "text_edit"  # still editing in place
    assert controller._editor.buffer == "hi"  # "h" was not inserted
    assert store.read_entries_sorted()[0].priority == "high"
    # Pressing the same priority again clears it.
    controller.handle(_event(ecodes.KEY_H), shift_down=set(), ctrl_down=True)
    assert store.read_entries_sorted()[0].priority is None


def test_text_edit_ctrl_digit_assigns_project(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["hi"])
    _add_projects(store, "alpha", "beta")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True)

    assert controller.mode == "text_edit"
    assert controller._editor.buffer == "hi"  # the "1" was not typed
    assert store.read_entries_sorted()[0].project == store.read_projects()[0].id


def test_text_edit_super_digit_applies_agent_preset_model(tmp_path):
    """Super+1 assigns the agent preset (model) in slot 1 while editing text."""
    controller, overlay, store = _controller(tmp_path, notes=["hi"])
    store.add_agent_preset("ca", "gpt-6-astra", "high")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), meta_down=True)

    assert controller.mode == "text_edit"
    assert controller._editor.buffer == "hi"  # the "1" was not typed
    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        "ca", "gpt-6-astra", "high"
    )


def test_view_super_digit_applies_agent_preset_like_shift_digit(tmp_path):
    """Super+1 is the canonical number-row alias for the agent-preset slot."""
    controller, overlay, store = _controller(tmp_path, notes=["hi"])
    store.add_agent_preset("ca", "gpt-6-astra", "high")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), meta_down=True)

    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        "ca", "gpt-6-astra", "high"
    )


def test_compose_super_digit_applies_agent_preset_to_draft(tmp_path):
    """Super+1 applies the slot-1 agent preset while composing a new note.

    This mirrors the browse-list and inline-editor Super+digit slot so the
    model slot is reachable the same way in every note-text context.
    """
    controller, overlay, store = _controller(tmp_path)
    store.add_agent_preset("ca", "gpt-6-astra", "high")
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), meta_down=True)

    assert controller.mode == "compose"
    # The "1" was applied as a slot, not typed into the note text.
    assert controller._editor.buffer == "hi"
    assert (
        controller._compose_agent_harness,
        controller._compose_agent_model,
        controller._compose_agent_effort,
    ) == ("ca", "gpt-6-astra", "high")


def test_compose_super_digit_toggles_preset_off_when_repressed(tmp_path):
    """Re-pressing the slot clears the draft's agent config, matching browse."""
    controller, overlay, store = _controller(tmp_path)
    store.add_agent_preset("ca", "gpt-6-astra", "high")
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), meta_down=True)
    assert controller._compose_agent_model == "gpt-6-astra"

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), meta_down=True)

    assert (
        controller._compose_agent_harness,
        controller._compose_agent_model,
        controller._compose_agent_effort,
    ) == (None, None, None)
    assert controller._editor.buffer == "hi"


def test_compose_super_digit_empty_slot_is_noop(tmp_path):
    """An out-of-range Super+digit slot leaves the draft untouched and open."""
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_9), shift_down=set(), meta_down=True)

    assert controller.mode == "compose"
    assert controller._editor.buffer == "hi"
    assert controller._compose_agent_model is None


def test_text_edit_priority_resort_keeps_editor_on_the_same_note(tmp_path):
    """A priority change re-sorts the list but the editor stays on its note."""
    controller, overlay, store = _controller(tmp_path, notes=["aaa", "bbb", "ccc"])
    controller.open_for_trigger(ecodes.KEY_UP)  # cursor on oldest "aaa" (bottom)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller._editor.buffer == "aaa"

    # High priority sorts "aaa" to the top; the editor must follow it, not the row.
    controller.handle(_event(ecodes.KEY_H), shift_down=set(), ctrl_down=True)
    assert controller._editor.buffer == "aaa"
    assert "📝 aaa█" in overlay.last_update()

    # Saving writes the edit to the correct (moved) note.
    _type(controller, " x")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    entry = next(e for e in store.read_entries_sorted() if e.text.startswith("aaa"))
    assert entry.text == "aaa x"
    assert entry.priority == "high"


def test_editing_used_note_returns_to_used_notes_menu(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["active"], history=["used"], with_done_store=False)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " a")

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.active is True
    assert controller.mode == "view"
    assert controller.list_kind == "history"
    assert "▶ used a" in overlay.last_update()


def test_escape_saves_selected_note_edit(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["hi"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " a")

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert store.read_newest_first() == ["hi a"]


def test_compose_escape_saves(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert store.read_newest_first() == ["hi"]
    assert controller.active is False
    assert overlay.calls[-1] == ("hide",)


def test_view_left_switches_to_compose(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert controller.mode == "compose"


def test_compose_down_browses_without_discarding_draft(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a", "b"])
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    # Switched to browsing, but the draft is still held.
    assert controller.mode == "view"
    assert controller.cursor == 0  # newest at top for Down
    assert controller._editor.buffer == "hi"


def test_compose_up_browses_from_bottom(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a", "b"])
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert controller.mode == "view"
    assert controller.cursor == 1  # oldest at bottom for Up


def test_browse_left_returns_to_preserved_draft(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["a", "b"])
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # browse
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())  # back to draft
    assert controller.mode == "compose"
    assert controller._editor.buffer == "hi"
    assert "hi" in overlay.last_update()


def test_browse_escape_returns_to_preserved_draft(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a", "b"])
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # browse
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())   # back to draft
    assert controller.mode == "compose"
    assert controller._editor.buffer == "hi"


def test_compose_browse_then_save_persists_draft(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # browse
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())  # back to draft
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == ["hi", "a"]


def test_compose_browse_with_no_notes_keeps_composing(tmp_path):
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    # No notes to browse, so composition continues uninterrupted.
    assert controller.mode == "compose"
    assert controller._editor.buffer == "hi"


def test_view_left_without_draft_starts_fresh_note(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert controller.mode == "compose"
    assert controller._editor.buffer == ""


def test_view_escape_closes(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.active is False
    assert overlay.calls[-1] == ("hide",)


def test_empty_list_renders_hint(tmp_path):
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "no todo" in overlay.last_update()


def _long_note(prefix: str = "x") -> str:
    """Return a note far longer than narrow test wrap widths."""
    return prefix + "a" * 72


def _wrapped_note_body(shipped: str) -> str:
    """Concatenate marker and continuation/list row bodies from shipped text."""
    return "".join(
        line[2:] for line in shipped.splitlines() if line[:2] in ("▶ ", "  ")
    )


def _selected_line(rendered: str) -> str:
    """Return the selected overlay row with any trailing age run stripped.

    The last-edited age column is padded on at render time, so tests that
    compare the selected row against literal note text must not see it.

    Args:
        rendered: Full overlay payload text.

    Returns:
        The ``▶ `` row without its right-aligned age suffix or padding.
    """
    for line in _row_bodies(rendered):
        if line.startswith("▶ "):
            return line
    raise AssertionError("no selected row in render")


def _visible_width(line: str) -> int:
    """Return the on-screen character count of one rendered overlay line.

    The age-column markers are zero-width control codepoints that GTK strips
    before display, so they must not count against the wrap budget.

    Args:
        line: One rendered overlay line.

    Returns:
        Number of characters the user actually sees.
    """
    from src.overlay.notes_display import AGE_SUFFIX_END, AGE_SUFFIX_MARKER

    return len(line) - line.count(AGE_SUFFIX_MARKER) - line.count(AGE_SUFFIX_END)


def _row_bodies(rendered: str) -> list[str]:
    """Return the overlay rows with their right-aligned age runs removed.

    Args:
        rendered: Full overlay payload text.

    Returns:
        One entry per rendered line, stripped of the age suffix and the
        padding that right-aligns it.
    """
    from src.overlay.notes_display import split_age_suffix

    return [split_age_suffix(line)[0].rstrip() for line in rendered.splitlines()]


_SHIPPED_BASE_WIDTH = 640
_SHIPPED_WRAP = 12
_SHIPPED_MONITOR = 1920
_PIXELS_PER_CHAR = 8.0


def _shipped_display(rendered: str, *, wrap_char_count: int = _SHIPPED_WRAP) -> str:
    """Return the same string the GTK overlay shows for a narrow wrap width."""
    overlay = _make_reusable_overlay()
    overlay._max_width = _SHIPPED_BASE_WIDTH
    overlay._wrap_char_count = wrap_char_count
    return overlay._wrapped_display_text(rendered)


def _assert_selected_line_visible(
    shipped: str,
    *,
    wrap_char_count: int = _SHIPPED_WRAP,
    monitor_width: int = _SHIPPED_MONITOR,
) -> None:
    overlay = _make_reusable_overlay()
    overlay._max_width = _SHIPPED_BASE_WIDTH
    overlay._wrap_char_count = wrap_char_count
    overlay._pixels_per_char = _PIXELS_PER_CHAR
    overlay._viewport_width_px = monitor_width
    overlay._label.set_text(shipped)
    overlay._content_width_px = overlay._measure_content_width(shipped)
    expected_width = notes_overlay_window_width_px(
        shipped,
        overlay._content_width_px,
        monitor_width,
        pixels_per_char=_PIXELS_PER_CHAR,
    )
    assert overlay.preferred_width() == expected_width
    assert overlay.content_width_px() == required_content_width_px(
        shipped,
        pixels_per_char=_PIXELS_PER_CHAR,
        base_max_width_px=_SHIPPED_BASE_WIDTH,
    )
    assert selected_line_visible_in_viewport(
        shipped,
        pixels_per_char=_PIXELS_PER_CHAR,
        base_max_width_px=_SHIPPED_BASE_WIDTH,
        monitor_width_px=monitor_width,
        horizontal_scroll_offset=0,
    )


def test_selected_note_truncated_until_expanded(tmp_path):
    long = _long_note("sel-")
    long_other = _long_note("oth-")
    # Store adds oldest-first; newest sits at cursor index 0.
    controller, overlay, _ = _controller(tmp_path, notes=[long_other, long])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    rendered = overlay.last_update()
    # Rows ship their full text; the formatter cuts them at the width budget.
    assert _selected_line(rendered) == f"▶ {long}"
    shipped = _shipped_display(rendered)
    budget = _SHIPPED_WRAP - AGE_FIELD_WIDTH - AGE_COLUMN_GAP
    assert _selected_line(shipped) == ("▶ " + long)[: budget - 1] + "…"
    assert all(_visible_width(line) <= _SHIPPED_WRAP for line in shipped.splitlines())
    # Pressing X continues the full note below the selected row.
    controller.handle(_event(ecodes.KEY_X), shift_down=set())
    expanded = overlay.last_update()
    assert f"▶⤷ {long}" in _row_bodies(expanded)
    shipped = _shipped_display(expanded)
    assert long in _wrapped_note_body(shipped)
    # Continuation, not duplication: the note body appears exactly once.
    assert _wrapped_note_body(shipped).count(long) == 1
    assert format_notes_overlay_text(expanded, _SHIPPED_WRAP) == shipped
    # A second X collapses it again.
    controller.handle(_event(ecodes.KEY_X), shift_down=set())
    assert f"▶ {long}" in _row_bodies(overlay.last_update())


_MAIN_BROWSE_HINT_TOKENS = (
    "↑↓-move",
    "space/shift+↑↓-select",
    "←new",
    "s-filter",
    "x-expand",
    "home-done",
    "esc-close",
    "F1-hotkeys",
)


def test_compose_preset_is_saved_on_a_new_in_progress_note(tmp_path):
    """Ctrl+U applies a reusable config before the quick-add draft is saved."""
    controller, _overlay, store = _controller(tmp_path)
    store.add_agent_preset("ca", "gpt-6-astra", "high")
    controller.enter_todo_quick_compose()
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    assert controller.mode == "agent_preset_pick"
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        "ca", "gpt-6-astra", "high"
    )



def test_compose_agent_badge_matches_browse_badge(tmp_path):
    """The edit-note agent badge mirrors the browse row: logo+model+effort.

    It must show the brand logo glyph, the full ALL-CAPS model, and the
    reasoning effort — exactly like :meth:`NotesModeController._agent_config_badge`
    — and must NOT carry the robot glyph or the bare harness/env-var name a
    legacy ``[🤖 ca · ...]`` badge would have shown.
    """
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    store.add_agent_preset("ca", "gpt-6-astra", "xhigh")
    controller.enter_compose()
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # pick preset

    # Apply the picked reusable config to the draft.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    text = overlay.last_update()
    expected = build_agent_config_badge("ca", "gpt-6-astra", "xhigh")
    assert expected in text
    # Badge assertions cover the draft line only: the model catalog rendered
    # below it deliberately spells out the harness for each Super+digit slot.
    draft = text.splitlines()[0]
    # Robot glyph must be gone from the edit-note model display.
    assert "🤖" not in draft
    # The harness/env-var name (e.g. "ca") must not leak into the badge.
    assert "ca ·" not in draft
    assert "[ca" not in draft


def test_compose_agent_badge_resolves_fixed_defaults_like_browse(tmp_path):
    """A harness-only draft shows the same fixed model/effort as the browse row."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    # Wire the draft with only a harness, no explicit model/effort.
    controller.enter_compose()
    controller._compose_agent_harness = "oa"
    controller._compose_agent_model = None
    controller._compose_agent_effort = None
    controller.overlay.update(controller._render_compose())

    text = overlay.last_update()
    expected = build_agent_config_badge("oa", "stealth/ox-alpha", "high")
    assert expected in text
    assert "🤖" not in text


def test_ctrl_u_on_main_list_manages_agent_presets(tmp_path):
    """The main-list shortcut opens a separate CRUD menu from note config U."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    preset = store.add_agent_preset("ca", "gpt-6-astra", "high")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    assert controller.mode == "agent_presets"
    assert "gpt-6-astra" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert store.read_agent_presets() == []


@pytest.mark.parametrize("exit_key", [ecodes.KEY_ESC, ecodes.KEY_LEFT])
def test_preset_manager_navigation_and_exit(tmp_path, exit_key):
    """Navigate saved presets and exit without changing them.

    Parameters: tmp_path - isolated notes directory; exit_key - requested cancellation key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, exit_key={exit_key}")
    controller, _, store = _controller(tmp_path, notes=["task"])
    first = store.add_agent_preset("ca", "gpt-6-astra", "high")
    second = store.add_agent_preset("ga", "grok-4.5", None)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller._agent_presets[controller._agent_preset_cursor].id == second.id
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert controller._agent_presets[controller._agent_preset_cursor].id == first.id
    controller.handle(_event(exit_key), shift_down=set())
    assert controller.mode == "view"
    assert [item.id for item in store.read_agent_presets()] == [first.id, second.id]
    print(None)


def test_alt_arrows_reorder_agent_presets_and_renumber_slots(tmp_path):
    """Alt+Down/Up persists catalog order and keeps the moved preset selected."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    first = store.add_agent_preset("ca", "gpt-6-astra", "high")
    second = store.add_agent_preset("ga", "grok-4.5", None)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)

    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set(), alt_down=True)
    assert [preset.id for preset in store.read_agent_presets()] == [second.id, first.id]
    assert controller._agent_presets[controller._agent_preset_cursor].id == first.id
    assert "1 ga · grok-4.5" in overlay.last_update()
    assert "2 ca · gpt-6-astra · high" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)
    assert [preset.id for preset in store.read_agent_presets()] == [first.id, second.id]
    assert controller._agent_presets[controller._agent_preset_cursor].id == first.id
    assert "alt+↑↓-reorder" in overlay.last_update().splitlines()[-1]


def test_agent_preset_menu_adds_a_model_and_reasoning_effort(tmp_path):
    """Preset creation reuses the agent selector instead of duplicating its catalog."""
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # first ca model
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # high

    preset = store.read_agent_presets()[0]
    assert preset.harness == "ca"
    assert preset.model is not None
    assert preset.effort == "high"


def test_agent_preset_menu_keeps_single_option_values(tmp_path):
    """Adding an OpenRouter preset records its fixed model and effort instantly."""
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    controller.handle(_event(ecodes.KEY_5), shift_down=set())  # oa

    preset = store.read_agent_presets()[0]
    assert (preset.harness, preset.model, preset.effort) == ("oa", "stealth/ox-alpha", "high")


def test_legacy_oa_preset_displays_and_applies_fixed_defaults(tmp_path):
    """Existing harness-only OpenRouter presets remain fully informative."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    store.add_agent_preset("oa", None, None)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    assert "oa · stealth/ox-alpha · high" in overlay.last_update()

    controller.mode = "compose"
    controller._apply_compose_agent_preset(store.read_agent_presets()[0])
    assert (
        controller._compose_agent_harness,
        controller._compose_agent_model,
        controller._compose_agent_effort,
    ) == ("oa", "stealth/ox-alpha", "high")


def _seed_fable_astra_oa_presets(store):
    """Seed the user's canonical agent-preset catalog order for Super+digit tests."""
    store.add_agent_preset("cca", "fable", "low")
    store.add_agent_preset("ca", "gpt-6-astra", "medium")
    store.add_agent_preset("oa", None, None)


def test_super_agent_preset_quick_apply_slots_1_2_3(tmp_path):
    """Super+digit instantly applies browse-list presets without leaving view."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _seed_fable_astra_oa_presets(store)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.mode == "view"

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), meta_down=True)
    assert controller.mode == "view"
    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        "cca", "fable", "low"
    )

    controller.handle(_event(ecodes.KEY_2), shift_down=set(), meta_down=True)
    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        "ca", "gpt-6-astra", "medium"
    )

    controller.handle(_event(ecodes.KEY_3), shift_down=set(), meta_down=True)
    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        "oa", None, None
    )
    assert build_agent_config_badge("oa", "stealth/ox-alpha", "high") in overlay.last_update()


def test_super_agent_preset_toggles_off_when_repressed(tmp_path):
    """Pressing the same Super+digit again clears a matching agent preset."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _seed_fable_astra_oa_presets(store)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), meta_down=True)
    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        "cca", "fable", "low"
    )
    assert build_agent_config_badge("cca", "fable", "low") in overlay.last_update()

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), meta_down=True)
    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        None, None, None
    )
    assert "🤖" not in overlay.last_update().split("task")[0]


def test_super_agent_preset_empty_slot_is_noop(tmp_path):
    """Super+digit on an empty preset slot leaves the note unchanged."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    store.add("other", agent_harness="ca", agent_model="gpt-6-astra", agent_effort="high")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    before = store.read_entries_sorted()[0]
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), meta_down=True)
    after = store.read_entries_sorted()[0]
    assert (
        after.agent_harness,
        after.agent_model,
        after.agent_effort,
    ) == (
        before.agent_harness,
        before.agent_model,
        before.agent_effort,
    )
    assert controller.mode == "view"


def test_super_agent_preset_in_progress_note(tmp_path):
    """Super+digit applies the preset through the in-progress backing store."""
    controller, _, store = _controller(tmp_path, notes=["waiting"], in_progress=["active"])
    _seed_fable_astra_oa_presets(store)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "in_progress":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down=set(), meta_down=True)
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        "ca", "gpt-6-astra", "medium"
    )
    assert controller.mode == "view"


def test_super_agent_preset_does_not_interfere_with_project_or_tag_shortcuts(tmp_path):
    """Plain digit, Alt+digit, Ctrl+U, and U bindings stay unchanged."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    _seed_fable_astra_oa_presets(store)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "a")
    _add_project(controller, "b")
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down=set())
    assert store.read_entries_sorted()[0].project == store.read_projects()[1].id
    assert store.read_entries_sorted()[0].agent_harness is None

    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "a")
    _add_tag(controller, "b")
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].tags == [store.read_tags()[1].id]

    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    assert controller.mode == "agent"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    assert controller.mode == "agent_presets"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"


def test_shift_digit_does_not_select_model_or_project_in_browse_list(tmp_path):
    """Shift+digit is a pure no-op for slots: never a model, never a project."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    _seed_fable_astra_oa_presets(store)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.mode == "view"

    controller.handle(_event(ecodes.KEY_1), shift_down=_SHIFT)

    entry = store.read_entries_sorted()[0]
    # No agent preset/model was applied ...
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        None, None, None,
    )
    # ... and no project was assigned either, so Shift+digit stays a true no-op.
    assert entry.project is None
    assert controller.mode == "view"


_ARCHIVE_HINT_TOKENS = (
    "↑↓-move",
    "→paste",
    "del-delete(confirm)",
    "x-expand",
    "PgDn-back",
    "home/←-back",
    "esc-back",
    "F1-hotkeys",
)

_DONE_HINT_TOKENS = (
    "↑↓-move",
    "→paste",
    "del-drop",
    "x-expand",
    "home/←-back",
    "esc-back",
    "F1-hotkeys",
)

_FILTER_PICKER_HINT_TOKENS = (
    "tab-category",
    "↑↓-move",
    "space-toggle",
    "→/enter-apply",
    "1-9,0-show slot",
    "del-clear all",
    "←/esc-back",
)

_COMPOSE_HINT_TOKENS = (
    "↑/↓ move lines",
    "Ctrl+H/M/L priority",
    "Ctrl+J pin",
    "Ctrl+P project",
    "LCtrl+1-0 / RCtrl+11-20",
    "Ctrl+Shift+D daily",
    "Ctrl+Shift+G tag",
    "Alt+1-0 tag slot",
    "Ctrl+T add time",
    "Ctrl+V add event",
    "Shift+Enter newline",
    "Enter/Esc save",
)


def _assert_hint_tokens(hint: str, tokens: tuple[str, ...]) -> None:
    for token in tokens:
        assert token in hint, f"missing {token!r} in {hint!r}"


def _assert_key_grid(text: str, pairs: tuple[tuple[str, str], ...]) -> None:
    """Assert the projects-menu key catalog lists each ``(key, action)`` pair.

    The catalog renders as aligned columns under the project list, so a pair is
    present when some rendered line holds the key followed by its action label.

    :param text: Full overlay text containing the key catalog block.
    :param pairs: ``(key, action)`` tuples that must appear on one line each.
    """
    lines = text.splitlines()
    for key, action in pairs:
        assert any(
            key in line and action in line and line.index(key) < line.index(action)
            for line in lines
        ), f"missing {key!r} -> {action!r} in {text!r}"


def test_hint_line_lists_every_interaction(tmp_path):
    controller, overlay, _ = _controller(
        tmp_path, notes=["a"], history=["used"], done=["b"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _assert_hint_tokens(overlay.last_update().splitlines()[-1], _MAIN_BROWSE_HINT_TOKENS)
    controller.handle(_event(ecodes.KEY_PAGEDOWN), shift_down=set())
    _assert_hint_tokens(overlay.last_update().splitlines()[-1], _ARCHIVE_HINT_TOKENS)
    controller.handle(_event(ecodes.KEY_X), shift_down=set())
    assert "x-collapse" in overlay.last_update().splitlines()[-1]


def test_done_view_hint_lists_every_bound_key(tmp_path):
    controller, overlay, _ = _controller(
        tmp_path, notes=["a"], history=["used"], done=["b"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    _assert_hint_tokens(overlay.last_update().splitlines()[-1], _DONE_HINT_TOKENS)


def test_compose_hint_lists_every_bound_key(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["existing note"])
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _assert_hint_tokens(overlay.last_update().splitlines()[-1], _COMPOSE_HINT_TOKENS)


def test_submenu_hint_lines_list_every_bound_key(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _assert_hint_tokens(overlay.last_update().splitlines()[-1], _FILTER_PICKER_HINT_TOKENS)

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_G), shift_down=set(), ctrl_down=True)
    _assert_hint_tokens(
        overlay.last_update().splitlines()[-1],
        ("↑↓-move", "a-add", "e-edit", "→/enter-projects", "del-delete", "←/esc-back"),
    )

    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _assert_hint_tokens(
        overlay.last_update().splitlines()[-1],
        ("type-name", "enter-save", "esc-save"),
    )

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    store.add_group("grp")
    controller.handle(_event(ecodes.KEY_G), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    _assert_hint_tokens(
        overlay.last_update().splitlines()[-1],
        ("↑↓-move", "space-toggle", "→/enter-toggle", "←/esc-back"),
    )

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    # The projects menu documents its keys in the column catalog, not a hint line.
    _assert_key_grid(
        overlay.last_update(),
        (
            ("↑↓", "move"),
            ("alt+↑↓", "reorder"),
            ("a", "add"),
            ("F2", "edit"),
            ("r", "repo"),
            ("h", "hide footer"),
            ("→/enter", "select"),
            ("1-9,0", "assign slot"),
            ("del", "delete project"),
            ("←/esc", "back"),
        ),
    )

    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _assert_hint_tokens(
        overlay.last_update().splitlines()[-1],
        (
            "↑↓-field",
            "type-name",
            "←→-adjust color",
            "digits-set 0-255",
            "r-randomize color",
            "enter-save",
            "esc-save",
        ),
    )

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _assert_hint_tokens(
        overlay.last_update().splitlines()[-1],
        (
            "↑↓-move",
            "alt+↑↓-reorder",
            "a-add",
            "e-edit",
            "→/enter-toggle",
            "1-9,0-toggle slot",
            "del-delete tag",
            "←/esc-back",
        ),
    )

    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _assert_hint_tokens(
        overlay.last_update().splitlines()[-1],
        (
            "↑↓-field",
            "type-name",
            "←→-adjust color",
            "digits-set 0-255",
            "r-randomize color",
            "enter-save",
            "esc-save",
        ),
    )

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    _assert_hint_tokens(
        overlay.last_update().splitlines()[-1],
        ("↑↓-move", "→/enter-select", "1-9,0-pick", "←/esc-back"),
    )

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    _assert_hint_tokens(
        overlay.last_update().splitlines()[-1],
        ("←/→ month", "↑/↓ year", "c/esc close"),
    )


def test_inline_edit_hints_list_every_bound_key(tmp_path):
    deadline_controller, deadline_overlay, _ = _controller(
        tmp_path / "deadline", notes=["timed note"]
    )
    deadline_controller.open_for_trigger(ecodes.KEY_DOWN)
    deadline_controller.handle(_event(ecodes.KEY_T), shift_down=set())
    _assert_hint_tokens(
        deadline_overlay.last_update(),
        ("⏰", "←/→ field", "↑/↓", "del clear", "enter save"),
    )

    notify_controller, notify_overlay, notify_store = _controller(
        tmp_path / "notify", notes=["gig"]
    )
    notify_store.update_event_date_at(0, "2030-05-10T00:00:00+00:00")
    notify_controller.open_for_trigger(ecodes.KEY_DOWN)
    notify_controller.handle(_event(ecodes.KEY_T), shift_down=set())
    _assert_hint_tokens(
        notify_overlay.last_update(),
        (
            "🔔",
            "←/→ field",
            "↑/↓",
            "del clear",
            "enter save",
        ),
    )

    event_controller, event_overlay, event_store = _controller(
        tmp_path / "event", notes=["show"]
    )
    event_store.update_event_date_at(0, "2030-05-10T00:00:00+00:00")
    event_controller.open_for_trigger(ecodes.KEY_DOWN)
    event_controller.handle(_event(ecodes.KEY_E), shift_down=set())
    _assert_hint_tokens(
        event_overlay.last_update(),
        (
            "📅 event date",
            "▶ start",
            "end —",
            "←/→ field",
            "↑/↓ adjust",
            "tab or e start/end",
            "enter save",
        ),
    )


def test_block_toggle_advertised_in_the_help_catalog(tmp_path):
    """B is documented under TASK FLOW rather than in the compact hint."""
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "b-block" not in overlay.last_update().splitlines()[-1]
    _assert_help_documents("TASK FLOW", "move the note to (or out of) blocked")


def test_help_catalog_chords_match_handlers_for_ctrl_shift_m_ctrl_e_and_bench(
    tmp_path,
):
    """Drive the real controller: catalog modifier wording must match handlers.

    The F1 sheet lists Ctrl+Shift+M (model catalog), Ctrl+E (remove event),
    F6 (bench). Each must do what the sheet says — not the adjacent bare key.
    """
    controller, overlay, store = _controller(tmp_path, notes=["meeting"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # Catalog claims Ctrl+Shift+M opens the model catalog.
    _assert_help_documents("Ctrl+Shift+M", "browse the model catalog")
    controller.handle(
        _event(ecodes.KEY_M),
        shift_down=_SHIFT,
        ctrl_down=True,
    )
    assert controller.mode == "model_catalog"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"

    # Plain Ctrl+M must NOT open the catalog (medium priority / no-op on event).
    controller.handle(_event(ecodes.KEY_M), shift_down=set(), ctrl_down=True)
    assert controller.mode != "model_catalog"

    # Catalog claims plain E opens the popup and Ctrl+E removes the event.
    _assert_help_documents("E", "open the note's calendar-event popup")
    _assert_help_documents("Ctrl+E", "remove the note's calendar event")
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "event"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].event_date is not None
    controller.handle(_event(ecodes.KEY_E), shift_down=set(), ctrl_down=True)
    assert store.read_entries_sorted()[0].event_date is None

    # Catalog claims F6 benches.
    _assert_help_documents("F6", "bench")
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    assert any(e.benched for e in store.read_entries_sorted())


def test_workspace_filter_chords_reach_the_f1_help_catalog(tmp_path):
    """Find both workspace filters across the rendered F1 pages.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    _wait_help_render(controller)
    pages = []
    for index in range(controller._help_pages_now()):
        pages.append(overlay.last_update())
        if index + 1 < controller._help_pages_now():
            controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
            _wait_help_render(controller)
    text = "\n".join(pages)
    assert "Ctrl+W" in text and "hide tasks with" in text
    assert "Ctrl+Shift+W" in text and "including tasks" in text
    _assert_help_documents("hide tasks with no project", "including tasks with no project")
    print(None)


def test_compose_pin_chord_is_documented_on_the_f1_help_screen(tmp_path):
    """Find the compose pin shortcut through F1 search.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    _type(controller, "note being written")
    _wait_help_render(controller)
    assert "Ctrl+J" in overlay.last_update()
    assert "note being written" in overlay.last_update()
    print(None)


def test_help_pages_horizontally_only(tmp_path):
    """Page horizontally and leave vertical keys unused in F1.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._max_visible_rows = 16
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    _wait_help_render(controller)
    first = overlay.last_update()
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert controller._help_page == 0
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    _wait_help_render(controller)
    assert controller._help_page == 1 and overlay.last_update() != first
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    _wait_help_render(controller)
    assert controller._help_page == 0 and overlay.last_update() == first
    print(None)


def _assert_main_help_sheet(text: str) -> None:
    """Assert *text* is the shared F1 categorized hotkey catalog body."""
    assert "NOTES HOTKEYS" in text
    # Categories from the shared HELP_SECTIONS catalog must appear.
    assert "OPENING & CLOSING" in text or "NOTE EDITING" in text
    assert "F1" in text


def test_section_prefix_f1_opens_help_before_notes_list(tmp_path):
    """Notes mode leaves the direct §+F1 trigger to the event router."""
    controller, overlay, _ = _controller(tmp_path, notes=["task"])

    assert controller.active is False
    assert controller.open_for_trigger(HELP_KEYCODE) is None
    assert controller.active is False
    assert overlay.last_update() is None


def test_f1_from_project_menu_opens_main_sheet_and_restores(tmp_path):
    """Verify the requested F1 interaction.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"
    assert "project" in overlay.last_update().lower()

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "help"
    _wait_help_render(controller)
    _assert_main_help_sheet(overlay.last_update())
    _assert_help_documents("P then Right Ctrl+1…9 / 0", "set project workspace 1–10")
    assert controller._help_return_mode == "project"

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "project"
    assert "project" in overlay.last_update().lower()
    assert controller._help_return_mode is None
    print(None)


def test_f1_from_tag_filter_calendar_and_agent_menus_restores_origin(tmp_path):
    """Verify the requested F1 interaction.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    cases = (
        (ecodes.KEY_G, {"shift_down": _SHIFT}, "tag", "tag"),
        (ecodes.KEY_S, {"shift_down": set()}, "filter", "filter"),
        (ecodes.KEY_C, {"shift_down": set()}, "calendar", "📅"),
        (ecodes.KEY_U, {"shift_down": set()}, "agent", "configure note"),
    )
    for open_code, open_kwargs, expected_mode, origin_marker in cases:
        controller.mode = "view"
        controller.overlay.update(controller._render_view())
        controller.handle(_event(open_code), **open_kwargs)
        assert controller.mode == expected_mode, expected_mode

        controller.handle(_event(HELP_KEYCODE), shift_down=set())
        assert controller.mode == "help", expected_mode
        _wait_help_render(controller)
        _assert_main_help_sheet(overlay.last_update())
        assert controller._help_return_mode == expected_mode

        # Esc closes help the same way F1 does and restores the origin menu.
        controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
        assert controller.mode == expected_mode, expected_mode
        assert origin_marker.lower() in overlay.last_update().lower(), expected_mode
    print(None)


def test_f1_from_event_editor_opens_main_sheet_and_restores_event(tmp_path):
    """The modal date popup keeps ownership until it is explicitly closed."""
    controller, overlay, store = _controller(tmp_path, notes=["meeting"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "event"

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "event"
    assert controller._date_editor_popup is not None
    assert "event date" in overlay.last_update().lower()


def test_f1_does_not_steal_keys_from_compose_text_entry(tmp_path):
    """Compose is free-text: F1 must not open the help sheet while typing."""
    controller, overlay, _ = _controller(tmp_path, notes=["existing"])
    controller.open_for_trigger(ecodes.KEY_LEFT)
    assert controller.mode == "compose"
    before = overlay.last_update()

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "compose"
    assert "NOTES HOTKEYS" not in (overlay.last_update() or "")
    # Overlay may redraw, but help mode must not have been entered.
    assert controller._help_return_mode is None
    assert before is not None


def test_f1_from_view_still_opens_and_restores_browse(tmp_path):
    """Verify the requested F1 interaction.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.mode == "view"

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "help"
    _wait_help_render(controller)
    _assert_main_help_sheet(overlay.last_update())

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "view"
    assert "task" in overlay.last_update()
    print(None)


def test_compose_hint_lists_arrow_keys_for_showing_notes(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["existing note"])
    controller.open_for_trigger(ecodes.KEY_LEFT)

    hint = overlay.last_update().splitlines()[-1]

    assert "↑/↓ move lines" in hint
    assert "show notes" in hint


def test_expand_hint_only_shipped_for_truncated_selected_note(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["short"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    fits = format_notes_overlay_text(overlay.last_update(), 60)
    assert "x-expand" not in fits
    assert "↑↓-move" in fits
    long_controller, long_overlay, _ = _controller(tmp_path / "l", notes=[_long_note()])
    long_controller.open_for_trigger(ecodes.KEY_DOWN)
    truncated = format_notes_overlay_text(long_overlay.last_update(), 40)
    assert "x-expand" in truncated


def test_selected_history_note_truncated_until_expanded(tmp_path):
    long = _long_note("hist-")
    long_other = _long_note("oth-")
    controller, overlay, _ = _controller(tmp_path, notes=["a"], history=[long_other, long], with_done_store=False)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    rendered = overlay.last_update()
    assert _selected_line(rendered) == f"▶ {long}"
    shipped = _shipped_display(rendered)
    assert _selected_line(shipped).endswith("…")
    controller.handle(_event(ecodes.KEY_X), shift_down=set())
    expanded = overlay.last_update()
    assert f"▶⤷ {long}" in _row_bodies(expanded)
    shipped = _shipped_display(expanded)
    assert long in _wrapped_note_body(shipped)
    assert _wrapped_note_body(shipped).count(long) == 1
    assert format_notes_overlay_text(expanded, _SHIPPED_WRAP) == shipped


def test_huge_expanded_note_wraps_below_within_monitor(tmp_path):
    """Expanded notes wider than the monitor wrap below; the popup never grows."""
    huge = "wide-" + "z" * 200
    monitor_width = 500
    controller, overlay, _ = _controller(tmp_path, notes=[huge])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert _selected_line(_shipped_display(overlay.last_update())).endswith("…")
    controller.handle(_event(ecodes.KEY_X), shift_down=set())
    rendered = overlay.last_update()
    assert f"▶⤷ {huge}" in _row_bodies(rendered)
    shipped = _shipped_display(rendered)
    assert huge in _wrapped_note_body(shipped)
    assert all(_visible_width(line) <= _SHIPPED_WRAP for line in shipped.splitlines())
    _assert_selected_line_visible(shipped, monitor_width=monitor_width)
    ov = _make_reusable_overlay()
    ov._max_width = _SHIPPED_BASE_WIDTH
    ov._wrap_char_count = _SHIPPED_WRAP
    ov._pixels_per_char = _PIXELS_PER_CHAR
    ov._viewport_width_px = monitor_width
    ov._label.set_text(shipped)
    ov._content_width_px = ov._measure_content_width(shipped)
    ov._scrolled._h_value = 50.0
    ov._scrolled.set_max_content_width(ov.preferred_width())
    ov.ensure_selected_note_visible()
    assert ov._scrolled._h_value == 0.0
    assert ov.preferred_width() <= monitor_width


def test_moving_selection_collapses_expansion(tmp_path):
    long_top = _long_note("top-")
    long_bottom = _long_note("bot-")
    controller, overlay, _ = _controller(tmp_path, notes=[long_bottom, long_top])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert _selected_line(overlay.last_update()).startswith("▶ top-")
    controller.handle(_event(ecodes.KEY_X), shift_down=set())
    assert f"▶⤷ {long_top}" in _row_bodies(overlay.last_update())
    # Moving the selection collapses the expanded note.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    rendered = overlay.last_update()
    assert _selected_line(rendered).startswith("▶ bot-")
    assert "▶⤷" not in rendered
    shipped = _shipped_display(rendered)
    assert _selected_line(shipped).endswith("…")
    assert format_notes_overlay_text(rendered, _SHIPPED_WRAP) == shipped
    _assert_selected_line_visible(shipped)


def test_release_of_forwarded_key_is_forwarded(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward = MagicMock(return_value=(True, None, None))
    event = _event(ecodes.KEY_RIGHTALT, 0)
    decision = controller.handle(
        event, shift_down=set(), forwarded_down={ecodes.KEY_RIGHTALT}, forward=forward
    )
    assert decision == (True, None, None)
    forward.assert_called_once_with(event)


def test_visible_rows_budget_env_override_and_fallback(monkeypatch):
    monkeypatch.setenv("PHRASE_AUTOMATION_LIST_ROWS", "37")
    assert visible_rows_for_primary_monitor() == 37
    monkeypatch.setenv("PHRASE_AUTOMATION_LIST_ROWS", "0")
    assert visible_rows_for_primary_monitor() == 1


def test_visible_rows_retries_after_boot_time_display_probe_failure(monkeypatch):
    """A transient login-time xrandr failure must not cache the short fallback."""
    from src.hotkey import notes_mode, notes_mode_constants

    monkeypatch.delenv("PHRASE_AUTOMATION_LIST_ROWS", raising=False)
    # The probe and its cache live in the extracted constants module, so patch
    # there — notes_mode only re-exports the (immutable) imported binding.
    monkeypatch.setattr(notes_mode_constants, "_VISIBLE_ROWS_CACHE", None)
    responses = iter(
        [
            subprocess.CompletedProcess(["xrandr", "--query"], 1, "", "not ready"),
            subprocess.CompletedProcess(
                ["xrandr", "--query"],
                0,
                "DP-1 connected 3840x2160+0+0\n"
                "DP-3 connected primary 3840x2160+0+2160\n",
                "",
            ),
        ]
    )
    run = MagicMock(side_effect=lambda *args, **kwargs: next(responses))
    monkeypatch.setattr(notes_mode_constants.subprocess, "run", run)

    assert notes_mode.visible_rows_for_primary_monitor() == notes_mode.MAX_VISIBLE_ROWS
    assert notes_mode.visible_rows_for_primary_monitor() == 76
    assert run.call_count == 2


def test_visible_rows_uses_lower_primary_instead_of_monitor_at_origin(monkeypatch):
    """Viewport sizing must follow the configured overlay display."""
    from src.hotkey import notes_mode, notes_mode_constants

    class StrictLogger:
        """Mirror DebugLogger's positional ``source`` argument contract."""

        def __init__(self):
            self.fields = None

        def info(self, source, **fields):
            self.fields = (source, fields)

    monkeypatch.delenv("PHRASE_AUTOMATION_LIST_ROWS", raising=False)
    # The probe and its cache live in the extracted constants module, so patch
    # there — notes_mode only re-exports the (immutable) imported binding.
    monkeypatch.setattr(notes_mode_constants, "_VISIBLE_ROWS_CACHE", None)
    monkeypatch.setattr(
        notes_mode_constants.subprocess,
        "run",
        MagicMock(
            return_value=subprocess.CompletedProcess(
                ["xrandr", "--query"],
                0,
                "DP-1 connected 3840x1080+0+0\n"
                "DP-3 connected primary 3840x2160+0+1080\n",
                "",
            )
        ),
    )

    logger = StrictLogger()

    assert notes_mode.visible_rows_for_primary_monitor(logger) == 76
    assert logger.fields == (
        "notes_mode.py_visible_rows_monitor_selected",
        {
            "monitor_source": "primary",
            "height": 2160,
            "max_visible_rows": 76,
        },
    )


def test_visible_rows_leave_symmetric_top_and_bottom_margins(monkeypatch):
    """The row budget must reserve the top/bottom margin that frees the task bar."""
    from src.hotkey import notes_mode, notes_mode_constants

    monkeypatch.delenv("PHRASE_AUTOMATION_LIST_ROWS", raising=False)
    monkeypatch.setattr(notes_mode_constants, "_VISIBLE_ROWS_CACHE", None)
    monkeypatch.setattr(
        notes_mode_constants.subprocess,
        "run",
        MagicMock(
            return_value=subprocess.CompletedProcess(
                ["xrandr", "--query"],
                0,
                "DP-4 connected primary 3840x2160+0+0\n",
                "",
            )
        ),
    )

    margin = notes_mode_constants._VERTICAL_MARGIN_PIXELS
    row_pixels = notes_mode_constants._ROW_PIXELS_ESTIMATE
    reserve = notes_mode_constants._NON_LIST_ROWS_RESERVE
    expected = (2160 - 2 * margin) // row_pixels - reserve

    rows = notes_mode.visible_rows_for_primary_monitor()

    assert rows == expected
    # The rendered window keeps at least the task bar free at the bottom, and
    # centring mirrors that margin at the top.
    assert 2160 - (rows + reserve) * row_pixels >= 2 * 48


def test_opening_notes_refreshes_boot_time_fallback_row_budget(tmp_path, monkeypatch):
    """The first real notes open should replace an initialization-time fallback."""
    from src.hotkey import notes_mode

    row_budgets = iter((notes_mode.MAX_VISIBLE_ROWS, 76))
    monkeypatch.setattr(
        notes_mode,
        "visible_rows_for_primary_monitor",
        lambda logger=None: next(row_budgets),
    )
    controller, _, _ = _controller(tmp_path, notes=[f"note {i}" for i in range(90)])

    controller.open_for_trigger(ecodes.KEY_DOWN)

    assert controller._max_visible_rows == 76


def test_viewport_reaches_monitor_row_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("PHRASE_AUTOMATION_LIST_ROWS", "40")
    controller, overlay, _ = _controller(tmp_path, notes=[f"note {i}" for i in range(60)])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    rows = [line for line in overlay.last_update().splitlines() if line[:2] in ("▶ ", "  ")]
    list_rows = [line for line in rows if "more" not in line]
    assert len(list_rows) == 40


# -- Project tags -----------------------------------------------------------

def _add_project(controller, name="a"):
    """From the project submenu, add a project via a → type name → Enter."""
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, name)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())


def _add_tag(controller, name="a"):
    """From the tag submenu, add a tag via a → type name → Enter."""
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, name)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())


def test_p_opens_project_submenu_with_tooltip(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"
    text = overlay.last_update()
    assert "🏷 project — task" in text
    assert "no projects yet — press a to add one" in text
    _assert_key_grid(
        text, (("a", "add"), ("alt+↑↓", "reorder"), ("←/esc", "back"))
    )


def test_a_opens_config_and_enter_saves_project(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    assert controller.mode == "project_config"
    text = overlay.last_update()
    assert "🏷 new project" in text
    assert "name:" in text and "R:" in text and "G:" in text and "B:" in text
    assert "← preview" in text
    _type(controller, "hab")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "project"
    projects = store.read_projects()
    assert [p.name for p in projects] == ["hab"]
    assert "1 - hab" in overlay.last_update()


def test_config_label_field_edits_and_persists_external_tag(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    assert "label:" in overlay.last_update()
    _type(controller, "hab")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # name -> label
    assert controller._project_field == 1
    _type(controller, "acc")
    # r on the label field stays a literal character, never a color reroll.
    before = list(controller._project_color)
    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    assert controller._project_color == before
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "project"
    saved = store.read_projects()[0]
    assert saved.label == "accr"
    # The selector row renders the label to the left of the colored square.
    plain, markup = notes_overlay_markup(
        format_notes_overlay_text(overlay.last_update(), 200)
    )
    project_line = [ln for ln in plain.split("\n") if "1 - hab" in ln][0]
    assert "accr ■ 1 - hab" in project_line
    assert f'<span foreground="#{_color_hex(saved.color)}">accr </span>' in markup


def _add_labeled_project(controller, name, label):
    """From the project submenu, add a project with a name and external label."""
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, name)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # name -> label
    _type(controller, label)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())


def test_tagged_note_row_shows_project_label_left_of_square(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_labeled_project(controller, "hab", "acc")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())  # assign to note
    assert controller.mode == "view"
    plain, markup = notes_overlay_markup(
        format_notes_overlay_text(overlay.last_update(), 200)
    )
    note_line = [ln for ln in plain.split("\n") if "task" in ln][0]
    assert "acc ■ task" in note_line
    color = _color_hex(store.read_projects()[0].color)
    assert f'<span foreground="#{color}">acc </span>' in markup


def test_completion_footer_shows_project_label(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_labeled_project(controller, "hab", "acc")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())  # tag the note
    plain, _ = notes_overlay_markup(
        format_notes_overlay_text(overlay.last_update(), 200)
    )
    footer_line = [ln for ln in plain.split("\n") if "hab" in ln and "%" in ln][0]
    assert "acc ■" in footer_line


def test_esc_saves_project_config(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, "hab")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # name -> label
    _type(controller, "acc")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())  # Esc saves, not cancels
    assert controller.mode == "project"
    assert [(p.name, p.label) for p in store.read_projects()] == [("hab", "acc")]


def test_esc_on_blank_new_project_exits_without_trapping(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())  # nothing to save
    assert controller.mode == "project"
    assert store.read_projects() == []


def test_esc_saves_tag_config(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)  # open tag menu
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, "ship")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())  # Esc saves
    assert controller.mode == "tag"
    assert [t.name for t in store.read_tags()] == ["ship"]


def test_config_color_fields_take_digits_and_arrows(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, "hab")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # field label
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # field R
    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())  # R -> 0
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())  # R -> 1
    assert "▶ R: [1]" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_projects()[0].color[0] == 1


def test_config_tooltip_advertises_randomize_key(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    assert "r-randomize color" in overlay.last_update()


def test_r_randomizes_color_on_color_field(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, "hab")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # move to label field
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # move to R field
    random.seed(1234)
    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    random.seed(1234)
    expected = tuple(random.randint(0, 255) for _ in range(3))
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_projects()[0].color == expected


def test_r_on_name_field_does_not_randomize(tmp_path):
    # On the name field r must remain a literal character, never a reroll.
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, "hab")
    assert controller._project_field == 0  # still on name field
    before = list(controller._project_color)
    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    assert controller._project_color == before


def test_right_assigns_selected_project_to_note(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert controller.mode == "view"
    tagged = store.read_entries_sorted()[0]
    assert tagged.project == store.read_projects()[0].id
    # The list row now carries the leftmost colored project square marker.
    assert PROJECT_ROW_MARKER in overlay.last_update()


def test_project_square_renders_with_priority_not_raw_hex(tmp_path):
    # Regression: a note carrying BOTH a project and a priority must render
    # the colored square (■), not the raw "marker+hex" string. The mode
    # layer must emit the project marker left-most so the display layer can
    # split it off the line start; emitting it after the priority marker
    # leaks the raw glyph into the rendered row.
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert controller.mode == "view"
    store.set_priority_at(0, "high")
    raw = overlay.last_update()
    plain, markup = notes_overlay_markup(format_notes_overlay_text(raw, 200))
    selected_plain = [ln for ln in plain.split("\n") if ln.startswith("▶")][0]
    # The square is rendered, the raw project marker + hex are gone.
    assert "■ " in selected_plain
    assert PROJECT_ROW_MARKER not in markup
    assert '<span foreground="#' in markup and "■" in markup
    # No leaked "marker + 6 hex" token anywhere in the line.
    assert "\ue00f" not in selected_plain


def test_digit_quick_assigns_project_slot(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "a")
    _add_project(controller, "b")
    controller.handle(_event(ecodes.KEY_2), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].project == store.read_projects()[1].id


def test_digit_quick_assigns_project_to_all_marked(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["a", "b", "c"])
    _add_projects(store, "alpha", "beta")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Shift+Down selects the cursor row plus the next one (2 marked).
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    alpha = store.read_projects()[0].id
    projects = {e.text: e.project for e in store.read_entries_sorted()}
    assert projects["b"] == alpha
    assert projects["c"] == alpha
    assert projects["a"] is None


def test_project_menu_enter_assigns_to_space_marked(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["a", "b", "c"])
    _add_projects(store, "alpha", "beta")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark b
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    alpha = store.read_projects()[0].id
    projects = {e.text: e.project for e in store.read_entries_sorted()}
    assert projects["b"] == alpha
    assert projects["c"] == alpha
    assert projects["a"] is None


def test_project_menu_delete_arms_red_type_name_confirm(tmp_path):
    """Delete in the projects menu opens a red type-the-name confirmation."""
    from src.hotkey.notes_mode import CONFIRM_OVERLAY_COLOR

    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "hab")
    # Assign the note so a mistaken untag would be observable; Delete must not
    # untag anymore — it only arms project deletion.
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert store.read_entries_sorted()[0].project is not None
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())

    assert controller.mode == "project"
    assert controller._pending_project_delete is not None
    assert store.read_projects()[0].name == "hab"
    assert store.read_entries_sorted()[0].project is not None
    assert ("show", "", True) in confirm.calls
    assert ("set_color", CONFIRM_OVERLAY_COLOR) in confirm.calls
    body = confirm.last_update()
    assert "type" in body.lower()
    assert "hab" in body
    assert "enter-confirm" in body
    assert "esc-cancel" in body


def test_project_menu_delete_wrong_name_keeps_confirm_and_project(tmp_path):
    """Enter with wrong/empty name leaves the project and confirmation open."""
    confirm = RecordingOverlay()
    controller, _, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "alpha")
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller._pending_project_delete is not None

    # Empty Enter is a silent failed confirmation.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_project_delete is not None
    assert [p.name for p in store.read_projects()] == ["alpha"]
    assert confirm.calls[-1][0] != "hide"

    # Wrong typed name also keeps the confirmation armed.
    _type(controller, "beta")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_project_delete is not None
    assert [p.name for p in store.read_projects()] == ["alpha"]
    assert confirm.calls[-1][0] != "hide"
    # Typed buffer remains so the user can correct it without re-arming.
    assert "beta" in confirm.last_update()


def test_project_menu_delete_matching_name_removes_project_and_refs(tmp_path):
    """Enter with the exact project name deletes it and cleans dependent refs."""
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "ship")
    # Tag the note, put the project in a group, and filter on it.
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    project_id = store.read_projects()[0].id
    group = store.add_group("bundle")
    store.toggle_group_project(group.id, project_id)
    store.write_browse_filters(BrowseFilterState(projects=[project_id]))
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    _type(controller, "ship")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller._pending_project_delete is None
    assert store.read_projects() == []
    assert store.read_entries_sorted()[0].project is None
    assert store.read_groups()[0].project_ids == []
    assert store.read_browse_filters().projects == []
    assert controller.mode == "project"
    assert confirm.calls[-1] == ("hide",)
    # Menu refreshed without the deleted project.
    assert "ship" not in overlay.last_update() or "no projects yet" in overlay.last_update()


def test_project_menu_delete_esc_cancels_without_removing(tmp_path):
    """Esc dismisses the type-name confirm and leaves the project intact."""
    confirm = RecordingOverlay()
    controller, _, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "keep")
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    _type(controller, "keep")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller._pending_project_delete is None
    assert [p.name for p in store.read_projects()] == ["keep"]
    assert confirm.calls[-1] == ("hide",)
    assert controller.mode == "project"


def test_browse_delete_does_not_arm_project_delete_confirm(tmp_path):
    """Plain Delete outside the project menu must not open project delete."""
    confirm = RecordingOverlay()
    controller, _, store = _controller(
        tmp_path, notes=["a", "b"], confirm_overlay=confirm
    )
    _add_projects(store, "solo")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())

    assert controller._pending_project_delete is None
    assert store.read_projects()  # project definitions untouched
    # Browse Delete archives the note, not project deletion.
    assert controller.mode == "view"
    assert store.read_newest_first() == ["a"]


def _move_project_cursor_to(controller, *, name: str | None = None, project_id: str | None = None) -> None:
    """Move the projects-menu cursor to the named/id project (bounded)."""
    for _ in range(max(len(controller._projects), 1) + 2):
        current = controller._projects[controller._project_cursor]
        if name is not None and current.name == name:
            return
        if project_id is not None and current.id == project_id:
            return
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    raise AssertionError(f"project not found in menu: name={name!r} id={project_id!r}")


def test_project_menu_merge_confirm_moves_tags_and_drops_source(tmp_path):
    """M → pick dest → Enter reassigns notes and removes the source project."""
    from src.hotkey.notes_mode import CONFIRM_OVERLAY_COLOR

    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "alpha")
    _add_project(controller, "beta")
    # Still in project mode after adds; refresh list from store after side tags.
    projects = store.read_projects()
    alpha = next(p for p in projects if p.name == "alpha")
    beta = next(p for p in projects if p.name == "beta")
    store.set_project_at(0, alpha.id)
    group = store.add_group("bundle")
    store.toggle_group_project(group.id, alpha.id)
    store.write_browse_filters(BrowseFilterState(projects=[alpha.id, beta.id]))
    controller._projects = store.read_projects()

    _move_project_cursor_to(controller, project_id=alpha.id)
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert controller._pending_project_merge is not None
    assert controller._pending_project_merge["stage"] == "pick_dest"
    assert controller._pending_project_merge["source_id"] == alpha.id
    assert "merge" in overlay.last_update().lower()
    assert "alpha" in overlay.last_update()

    _move_project_cursor_to(controller, project_id=beta.id)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_project_merge["stage"] == "confirm"
    assert ("show", "", True) in confirm.calls
    assert ("set_color", CONFIRM_OVERLAY_COLOR) in confirm.calls
    body = confirm.last_update()
    assert "alpha" in body and "beta" in body
    assert "enter-confirm" in body and "esc-cancel" in body

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_project_merge is None
    assert [p.name for p in store.read_projects()] == ["beta"]
    assert store.read_entries_sorted()[0].project == beta.id
    assert store.read_groups()[0].project_ids == [beta.id]
    assert store.read_browse_filters().projects == [beta.id]
    assert controller.mode == "project"
    assert confirm.calls[-1] == ("hide",)
    assert "alpha" not in overlay.last_update() or "no projects" in overlay.last_update()


def test_project_menu_merge_esc_cancels_without_mutation(tmp_path):
    """Esc at destination pick or confirm aborts with no project/data change."""
    confirm = RecordingOverlay()
    controller, _, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "keepa")
    _add_project(controller, "keepb")
    projects = {p.name: p.id for p in store.read_projects()}
    store.set_project_at(0, projects["keepa"])
    controller._projects = store.read_projects()

    # Cancel during destination pick.
    _move_project_cursor_to(controller, name="keepa")
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert controller._pending_project_merge is not None
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._pending_project_merge is None
    assert {p.name for p in store.read_projects()} == {"keepa", "keepb"}
    assert store.read_entries_sorted()[0].project == projects["keepa"]

    # Cancel after the confirmation popup is armed.
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    _move_project_cursor_to(controller, name="keepb")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_project_merge["stage"] == "confirm"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._pending_project_merge is None
    assert {p.name for p in store.read_projects()} == {"keepa", "keepb"}
    assert store.read_entries_sorted()[0].project == projects["keepa"]
    assert confirm.calls[-1] == ("hide",)


def test_project_menu_merge_hint_and_help_document_m(tmp_path):
    """Projects-menu key catalog and F1 catalog document the merge binding."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "one")
    _add_project(controller, "two")
    menu = overlay.last_update()
    _assert_key_grid(menu, (("m", "merge into"),))
    _assert_help_documents("P then M", "merge")


def test_project_menu_merge_blocks_f1_and_cancel_restores_project_mode(tmp_path):
    """F1 is blocked while merge is armed; Esc cancel leaves mode=project.

    Mirrors project-delete confirm, which excludes F1 so Esc cannot leave
    mode/overlay desynced (help mode with the projects menu painted).
    """
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "alpha")
    _add_project(controller, "beta")
    controller._projects = store.read_projects()

    # pick_dest: F1 must not open help or change mode.
    _move_project_cursor_to(controller, name="alpha")
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert controller._pending_project_merge["stage"] == "pick_dest"
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "project"
    assert controller._pending_project_merge is not None
    assert controller._pending_project_merge["stage"] == "pick_dest"
    assert "help" not in (overlay.last_update() or "").lower() or "merge" in (
        overlay.last_update() or ""
    ).lower()

    # confirm: F1 still blocked; Esc cancels and restores project mode.
    _move_project_cursor_to(controller, name="beta")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_project_merge["stage"] == "confirm"
    assert controller.mode == "project"
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "project"
    assert controller._pending_project_merge is not None
    assert controller._pending_project_merge["stage"] == "confirm"

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._pending_project_merge is None
    assert controller.mode == "project"
    assert {p.name for p in store.read_projects()} == {"alpha", "beta"}
    assert confirm.calls[-1] == ("hide",)


def test_alt_arrows_reorder_projects_and_renumber_slots(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "a")
    _add_project(controller, "b")
    # Selector sits on b (just saved); Alt+Up moves it to slot 1.
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)
    assert [p.name for p in store.read_projects()] == ["b", "a"]
    text = overlay.last_update()
    assert "1 - b" in text and "2 - a" in text


def test_f2_edits_selected_project(tmp_path):
    """F2 opens project config for the selected project; plain e does not."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "a")
    # Plain e must no longer open project edit/config.
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "project"
    assert "🏷 edit project" not in overlay.last_update()
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == "project_config"
    assert "🏷 edit project" in overlay.last_update()
    _type(controller, "b")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_projects()[0].name == "ab"


def test_project_rename_screen_accepts_a_new_name_and_preserves_identity(tmp_path):
    """Repository work uses its folder name without changing the Notes tag."""
    repo = tmp_path / "oldname"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.name", "Rename Test"], check=True
    )
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "rename@example.invalid"],
        check=True,
    )
    (repo / "README.md").write_text("oldname project\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-m", "chore: baseline"], check=True
    )
    workers = []
    controller, overlay, store = _controller(
        tmp_path,
        notes=["task"],
        project_rename_thread_runner=workers.append,
        notes_backup=lambda path: create_notes_backup(
            path, backup_dir=tmp_path / "backups"
        ),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "unrelated label")
    project = store.read_projects()[0]
    store.set_project_path(project.id, str(repo))
    controller._projects = store.read_projects()

    controller._enter_project_rename(project.id)

    assert controller.mode == "project_rename"
    assert "rename repository" in overlay.last_update().lower()
    assert "notes tag: unrelated label (unchanged)" in overlay.last_update()
    assert "oldname" in overlay.last_update()
    assert str(repo) in overlay.last_update()
    _type(controller, "newname")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert len(workers) == 1
    assert store.read_projects()[0].name == "unrelated label"
    assert (repo / "README.md").read_text(encoding="utf-8") == "oldname project\n"

    workers.pop()()
    controller.handle(_event(ecodes.KEY_F5), shift_down=set())

    renamed = store.read_projects()[0]
    assert renamed.id == project.id
    assert renamed.name == "unrelated label"
    assert renamed.path == str(tmp_path / "newname")
    backups = list((tmp_path / "backups").glob("notes-*.json"))
    assert len(backups) == 1
    assert json.loads(backups[0].read_text(encoding="utf-8"))["projects"][0]["path"] == str(repo)
    assert controller.mode == "project"
    assert not repo.exists()
    assert (tmp_path / "newname" / "README.md").read_text(encoding="utf-8") == "newname project\n"
    assert subprocess.run(
        ["git", "-C", str(tmp_path / "newname"), "rev-list", "--count", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip() == "2"


def test_project_rename_screen_rejects_blank_and_esc_cancels(tmp_path):
    """Blank Enter stays in the editor, while Esc leaves without mutation."""
    workers = []
    controller, overlay, store = _controller(
        tmp_path,
        notes=["task"],
        project_rename_thread_runner=workers.append,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "oldname")
    project = store.read_projects()[0]

    controller._enter_project_rename(project.id)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "project_rename"
    assert store.read_projects()[0].name == "oldname"
    assert workers == []

    _type(controller, "discardedname")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "project"
    assert store.read_projects()[0].name == "oldname"
    assert "oldname" in overlay.last_update()


def test_project_menu_n_opens_rename_screen_and_help_documents_it(tmp_path):
    """Plain N is scoped to the projects menu and advertised in both catalogs."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "oldname")

    menu = overlay.last_update()
    _assert_key_grid(menu, (("n", "rename repo"),))
    controller.handle(_event(ecodes.KEY_N), shift_down=set())

    assert controller.mode == "project_rename"
    assert controller._project_rename_id == store.read_projects()[0].id
    assert "new name" in overlay.last_update().lower()
    _assert_help_documents("P then N", "rename")


def test_left_leaves_submenu_without_changes(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "a")
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].project is None


# -- Project/tag menu pagination -------------------------------------------

def _digit_event(page_slot):
    """Return the number-row key event for a 1-based page slot (10 -> KEY_0)."""
    digit_keys = {
        1: ecodes.KEY_1, 2: ecodes.KEY_2, 3: ecodes.KEY_3, 4: ecodes.KEY_4,
        5: ecodes.KEY_5, 6: ecodes.KEY_6, 7: ecodes.KEY_7, 8: ecodes.KEY_8,
        9: ecodes.KEY_9, 10: ecodes.KEY_0,
    }
    return _event(digit_keys[page_slot])


def _add_tags(store, *names):
    """Create tags directly in the store with distinct colors."""
    for index, name in enumerate(names):
        store.add_tag(name, (index * 20 % 256, (index * 50 + 30) % 256, (index * 70 + 60) % 256))


def test_project_menu_lists_every_project_without_pager(tmp_path):
    """Beyond ten projects the menu keeps one list instead of paging."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _add_projects(store, *[f"p{i:02d}" for i in range(12)])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    text = overlay.last_update()
    # The first ten projects keep the quick-assign slots 1-9 then 0.
    assert "1 - p00" in text and "0 - p09" in text
    # The overflow projects stay on the same list, just without a slot digit.
    assert "p10" in text and "p11" in text
    # No pager indicator and no page-cycle hotkey remain.
    assert "page 1/" not in text
    assert "ctrl+←/→" not in text


def test_project_menu_no_pager_when_ten_or_fewer(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _add_projects(store, *[f"p{i:02d}" for i in range(10)])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    text = overlay.last_update()
    assert "p09" in text
    # A single page must not advertise a pager or the cycle hotkey.
    assert "page 1/" not in text
    assert "ctrl+←/→" not in text


def test_project_menu_digit_assigns_first_ten_slots(tmp_path):
    """Quick-assign digits keep addressing the first ten projects in the list."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _add_projects(store, *[f"p{i:02d}" for i in range(12)])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_digit_event(1), shift_down=set())  # slot 1 == first project
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].project == store.read_projects()[0].id


def test_project_menu_shows_selected_overflow_project_in_one_list(tmp_path):
    """A selection past the tenth project stays visible on the single list."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _add_projects(store, *[f"p{i:02d}" for i in range(12)])
    store.set_project_at(0, store.read_projects()[10].id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    text = overlay.last_update()
    # The eleventh project is highlighted in place; no page indicator is drawn.
    assert any("▶" in line and "p10" in line for line in text.splitlines())
    assert "page 2/" not in text


def test_project_menu_down_walks_past_tenth_row_without_paging(tmp_path):
    """The cursor keeps walking the one list beyond the quick-assign slots."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _add_projects(store, *[f"p{i:02d}" for i in range(12)])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    # Walk the cursor from p00 past the tenth row; the list never pages.
    for _ in range(10):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    text = overlay.last_update()
    assert "page 1/" not in text
    assert "p00" in text
    assert any("▶" in line and "p10" in line for line in text.splitlines())


def test_tag_menu_paginates_and_alt_cycles(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _add_tags(store, *[f"t{i:02d}" for i in range(12)])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # The tag menu opens with Shift+G on the browse list.
    controller.handle(_event(ecodes.KEY_G), shift_down={ecodes.KEY_LEFTSHIFT})
    text = overlay.last_update()
    assert controller.mode == "tag"
    assert "t00" in text and "t09" in text
    assert "t10" not in text
    assert "page 1/2" in text
    assert "alt+←/→" in text
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set(), alt_down=True)
    text = overlay.last_update()
    assert "page 2/2" in text
    assert "1 t10" in text


def test_tag_menu_digit_toggles_current_page_slot(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _add_tags(store, *[f"t{i:02d}" for i in range(12)])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set(), alt_down=True)
    controller.handle(_digit_event(1), shift_down=set())  # slot 1 on page 2
    assert store.read_entries_sorted()[0].tags == [store.read_tags()[10].id]


def test_tag_menu_no_pager_when_ten_or_fewer(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _add_tags(store, *[f"t{i:02d}" for i in range(10)])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down={ecodes.KEY_LEFTSHIFT})
    text = overlay.last_update()
    assert "t09" in text
    assert "page 1/" not in text
    assert "alt+←/→" not in text


def test_tag_menu_backspace_backs_out_without_deleting(tmp_path):
    """Backspace leaves the tag submenu like Left/Esc, matching every sibling.

    Previously Backspace deleted the highlighted tag definition, so a user
    backing out of the submenu the same way they do everywhere else would
    silently drop a tag. Backspace must be a non-destructive back.
    """
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _add_tags(store, "keep")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down={ecodes.KEY_LEFTSHIFT})

    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())

    # The tag definition survives and the submenu closed back to the list.
    assert [t.name for t in store.read_tags()] == ["keep"]
    assert controller.mode == "view"


def test_tag_menu_delete_removes_the_highlighted_tag(tmp_path):
    """Delete (alone) still removes the tag definition."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _add_tags(store, "drop")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down={ecodes.KEY_LEFTSHIFT})

    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())

    assert store.read_tags() == []


def test_ctrl_p_opens_project_submenu_from_compose_and_saves_tag(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_P), shift_down=set(), ctrl_down=True)
    assert controller.mode == "project"
    _add_project(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert controller.mode == "compose"
    assert PROJECT_ROW_MARKER in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    saved = store.read_entries_sorted()[0]
    assert saved.text == "hi"
    assert saved.project == store.read_projects()[0].id


def test_editing_note_preserves_its_project_tag(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())  # edit note
    _type(controller, " a")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    saved = store.read_entries_sorted()[0]
    assert saved.text == "task a"
    assert saved.project == store.read_projects()[0].id


def test_editing_a_todo_then_enter_saves_then_enter_sends_to_agent(tmp_path):
    """F2 edits text in place; a second Enter (in the list) sends it to agents.

    The old one-shot Alt+Enter edit-and-send is gone by design: Enter/Esc just
    stop editing, so sending is the normal list Enter afterwards.
    """
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["task"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " updated")

    # First Enter: save the text and stop editing, staying in the list.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    assert store.read_newest_first() == ["task updated"]

    # Second Enter: send the (now edited) selected note to an agent.
    decision = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert decision == (False, None, None)
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["task updated"]
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    launcher.assert_not_called()


def test_main_view_shows_project_completion_footer(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task a"])
    alpha = store.add_project("alpha", (10, 20, 30))
    store.set_project_at(0, alpha.id)
    # A done note under the same project drives the percentage up.
    done_store = controller.done_store
    done_store.add("task done", project=alpha.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = overlay.last_update()
    # The footer packs the colored square, the gauge, the percent and done/total.
    assert "alpha" in text
    assert "50% 1/2" in text
    assert "█" in text and "░" in text


def test_completion_footer_shows_unpushed_count_for_tagged_repo(tmp_path):
    """Verify the project completion footer.

    Parameters: tmp_path - temporary test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    bare = tmp_path / "remote.git"
    local = tmp_path / "proj"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    subprocess.run(
        ["git", "clone", str(bare), str(local)], check=True, capture_output=True
    )
    for key, value in (
        ("user.email", "test@example.com"),
        ("user.name", "Test"),
    ):
        subprocess.run(
            ["git", "config", key, value],
            cwd=local,
            check=True,
            capture_output=True,
        )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "base"],
        cwd=local,
        check=True,
        capture_output=True,
    )
    branch = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=local,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    subprocess.run(
        ["git", "push", "-u", "origin", branch],
        cwd=local,
        check=True,
        capture_output=True,
    )
    for index in range(2):
        subprocess.run(
            ["git", "commit", "--allow-empty", "-m", f"local-{index}"],
            cwd=local,
            check=True,
            capture_output=True,
        )

    controller, overlay, store = _controller(tmp_path, notes=["task a"])
    alpha = store.add_project("alpha", (10, 20, 30))
    store.set_project_path(alpha.id, str(local))
    # Pathless sibling must not invent brackets.
    store.add_project("plain", (40, 50, 60))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # First browse paint primes Git asynchronously. Wait boundedly for the
    # worker instead of calling get() while its in-flight placeholder is still
    # None, then repaint so the assertion cannot race the optimized path.
    deadline = time.monotonic() + 2.0
    while (
        (controller._project_unpushed_cache.peek(local) is None
         or controller._footer_primary_unpushed_cache().peek(local) is None)
        and time.monotonic() < deadline
    ):
        time.sleep(0.01)
    assert controller._project_unpushed_cache.peek(local) == 2
    controller.overlay.update(controller._render_view())
    text = overlay.last_update()
    assert "alpha" in text
    # The (2) counter rides inside the red-foreground marker run after alpha
    # (the raw pre-markup payload carries RED_FG_MARKER/END). Empty 0/0
    # gauges are omitted so hollow bars no longer pad the packed strip.
    assert "0% 0/0" not in text
    assert "(2)" in text
    assert RED_FG_MARKER in text
    assert RED_FG_END in text
    # The footer also gains the centered top header: a red unpushed
    # counter (summed across visible projects). alpha has 2 unpushed and plain
    # has none, so the total is 2. TOTAL progress is omitted while no project
    # has tagged notes (no hollow 0% 0/0 aggregate bar).
    assert "unpushed 2 | 0" in text
    assert "TOTAL " not in text
    # plain project has no path → no trailing (N) and no hollow gauge.
    assert "plain" in text
    assert "2 - plain" in text
    plain_idx = text.index("2 - plain")
    plain_tail = text[plain_idx : plain_idx + 80]
    assert "0% 0/0" not in plain_tail
    assert "(2)" not in plain_tail
    print(None)


def test_completion_footer_empty_when_no_projects(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # With no projects there is no completion footer at all (no gauge blocks).
    assert "█" not in overlay.last_update()


def test_completion_footer_omits_off_main_count_for_saved_branches(tmp_path):
    """Verify the project completion footer.

    Parameters: tmp_path - temporary test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    first = store.add_project("first", (10, 20, 30))
    duplicate = store.add_project("duplicate", (40, 50, 60))
    assert first is not None and duplicate is not None
    store.set_project_path(first.id, str(repo))
    store.set_project_path(duplicate.id, str(repo))
    controller._project_unpushed_cache.put(repo, 2)
    controller._footer_primary_unpushed_cache().put(repo, 2)
    controller._project_off_main_cache.put(repo, 3)

    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = overlay.last_update()

    assert "unpushed 2 | 0" in text
    assert "off main" not in text.lower()
    assert "OFF MAIN/MASTER: 6" not in text
    print(None)


def test_direct_push_hotkeys_are_reachable_from_f1_help(tmp_path):
    """Find the direct push shortcut through the rendered F1 search.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    _type(controller, "current branch")
    _wait_help_render(controller)
    _assert_help_documents("Ctrl+Shift+P", "instantly", "current branch")
    assert "Ctrl+Shift+P" in overlay.last_update()
    print(None)


def test_completion_footer_not_shown_in_done_view(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["task a"], done=["done task"]
    )
    alpha = store.add_project("alpha", (10, 20, 30))
    store.set_project_at(0, alpha.id)
    controller.done_store.add("done task", project=alpha.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Home surfaces the done view when a done store is configured; the
    # per-project completion strip is only on the main list, so the footer bar
    # must not be present there.
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    text = overlay.last_update()
    assert "✔ done" in text
    assert "█" not in text


def test_h_toggles_project_hidden_in_submenu(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    store.add_project("hab", (10, 20, 30))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    project = store.read_projects()[0]
    assert project.hidden is False
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    assert controller.mode == "project"
    assert store.read_projects()[0].hidden is True
    _assert_key_grid(overlay.last_update(), (("h", "hide footer"),))
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    assert store.read_projects()[0].hidden is False


def test_hidden_project_excluded_from_completion_footer(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task a"])
    alpha = store.add_project("alpha", (10, 20, 30))
    beta = store.add_project("beta", (40, 50, 60))
    store.set_project_at(0, alpha.id)
    store.set_project_hidden(alpha.id, True)
    controller.done_store.add("done beta", project=beta.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = overlay.last_update()
    assert "beta" in text
    assert "alpha" not in text
    # Alpha keeps slot 1 while hidden; beta stays slot 2 in the footer.
    assert "2 - beta" in text


def test_hidden_project_shown_dimmed_in_submenu(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    alpha = store.add_project("alpha", (10, 20, 30))
    store.set_project_hidden(alpha.id, True)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    raw = overlay.last_update()
    assert "1 - alpha" in raw
    assert HIDDEN_PROJECT_ROW_MARKER in raw
    _, markup = notes_overlay_markup(raw)
    assert HIDDEN_PROJECT_TEXT_COLOR in markup


def test_project_submenu_shows_selected_completion_line(tmp_path):
    # Two tagged todos + one tagged done note => 1/3 = 33% for alpha.
    controller, overlay, store = _controller(tmp_path, notes=["task a", "task b"])
    alpha = store.add_project("alpha", (10, 20, 30))
    store.set_project_at(0, alpha.id)
    store.set_project_at(1, alpha.id)
    controller.done_store.add("done alpha", project=alpha.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    text = overlay.last_update()
    assert "33% 1/3" in text


def test_project_submenu_omits_hollow_selected_completion_line(tmp_path):
    """An empty selected project must not insert a 0% 0/0 gap above the key grid."""
    controller, overlay, store = _controller(tmp_path, notes=["task a"])
    store.add_project("alpha", (10, 20, 30))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    lines = overlay.last_update().split("\n")
    # Row still carries its compact alignment gauge, but there is no extra
    # full-width selected-completion line between the list and the help grid.
    alpha_rows = [line for line in lines if "1 - alpha" in line]
    assert len(alpha_rows) == 1
    assert alpha_rows[0].endswith("░░░░░░░░   0% 0/0")
    standalone = [
        line
        for line in lines
        if line.strip().startswith("░") and "0% 0/0" in line and "alpha" not in line
    ]
    assert standalone == []


def test_project_submenu_row_shows_own_progress_bar(tmp_path):
    """Every project row carries its own gauge, not just the selected one."""
    # alpha: 1 done + 1 todo => 50%. beta: 3 done + 1 todo => 75%.
    controller, overlay, store = _controller(tmp_path, notes=["task a", "task b"])
    alpha = store.add_project("alpha", (10, 20, 30))
    beta = store.add_project("beta", (40, 50, 60))
    store.set_project_at(0, alpha.id)
    store.set_project_at(1, beta.id)
    controller.done_store.add("done alpha", project=alpha.id)
    for index in range(3):
        controller.done_store.add(f"done beta {index}", project=beta.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    text = overlay.last_update()
    alpha_row = [line for line in text.split("\n") if "1 - alpha" in line][0]
    beta_row = [line for line in text.split("\n") if "2 - beta" in line][0]
    assert alpha_row.endswith("████░░░░  50% 1/2")
    assert beta_row.endswith("██████░░  75% 3/4")


def test_project_count_indicators_follow_names_in_menu_and_footer(tmp_path):
    """Project names carry star and fork placeholders until counts arrive."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    project = store.add_project("CAT", (40, 50, 60))
    store.set_project_path(project.id, str(tmp_path / "CAT"))
    controller._project_github_stats_cache = SimpleNamespace(get=lambda path: None)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "CAT ★? ⑂?" in _project_metric_plain(overlay.last_update())
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert "CAT ★? ⑂?" in _project_metric_plain(overlay.last_update())


def test_unlinked_project_omits_github_count_indicators(tmp_path):
    """A project without a repository path shows only its name in every view."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    store.add_project("OfflineIdeas", (40, 50, 60))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    footer = _project_metric_plain(overlay.last_update())
    assert "OfflineIdeas" in footer
    assert "OfflineIdeas ★" not in footer

    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    menu = _project_metric_plain(overlay.last_update())
    assert "OfflineIdeas" in menu
    assert "OfflineIdeas ★" not in menu


def test_named_projects_keep_indicators_immediately_right_of_name(tmp_path):
    """All named examples use the same indicator position in project views."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    for name in ("CAT", "ProgrammingPrompts", "LinuxConfProjects"):
        project = store.add_project(name, (40, 50, 60))
        store.set_project_path(project.id, str(tmp_path / name))
    controller._project_github_stats_cache = SimpleNamespace(get=lambda path: None)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    footer = _project_metric_plain(overlay.last_update())
    for name in ("CAT", "ProgrammingPrompts", "LinuxConfProjects"):
        assert f"{name} ★? ⑂?" in footer

    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    menu = _project_metric_plain(overlay.last_update())
    for name in ("CAT", "ProgrammingPrompts", "LinuxConfProjects"):
        assert f"{name} ★? ⑂?" in menu

    controller._commit_log_project_name = "ProgrammingPrompts"
    assert "ProgrammingPrompts ★? ⑂?" in _project_metric_plain(controller._render_commit_log())


def test_project_indicators_render_cached_github_counts(tmp_path):
    """A repo-backed project shows API counts in its menu row and footer."""
    from src.notes.project_github_stats import ProjectGithubStats

    controller, overlay, store = _controller(tmp_path, notes=["task"])
    project = store.add_project("CAT", (40, 50, 60))
    store.set_project_path(project.id, str(tmp_path / "CAT"))
    controller._project_github_stats_cache = SimpleNamespace(
        get=lambda path: ProjectGithubStats(12, 3)
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "CAT ★12 ⑂3" in _project_metric_plain(overlay.last_update())
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert "CAT ★12 ⑂3" in _project_metric_plain(overlay.last_update())


def test_project_submenu_row_gauge_empty_without_tagged_notes(tmp_path):
    """An untagged project still renders a full-width 0% bar so rows align."""
    controller, overlay, store = _controller(tmp_path, notes=["task a"])
    store.add_project("alpha", (10, 20, 30))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    row = [
        line for line in overlay.last_update().split("\n") if "1 - alpha" in line
    ][0]
    assert row.endswith("░░░░░░░░   0% 0/0")


def test_project_submenu_row_gauge_follows_tagging(tmp_path):
    """Tagging a note updates that row's gauge on the next render."""
    controller, overlay, store = _controller(tmp_path, notes=["task a"])
    alpha = store.add_project("alpha", (10, 20, 30))
    controller.done_store.add("done alpha", project=alpha.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    row = [
        line for line in overlay.last_update().split("\n") if "1 - alpha" in line
    ][0]
    assert row.endswith("████████ 100% 1/1")
    # Tagging the pending note drops alpha to 1 of 2 done.
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    row = [
        line for line in overlay.last_update().split("\n") if "1 - alpha" in line
    ][0]
    assert row.endswith("████░░░░  50% 1/2")


def test_project_config_shows_completion_line(tmp_path):
    # Two tagged todos + one tagged done note => 1/3 = 33% for alpha.
    controller, overlay, store = _controller(tmp_path, notes=["task a", "task b"])
    alpha = store.add_project("alpha", (10, 20, 30))
    store.set_project_at(0, alpha.id)
    store.set_project_at(1, alpha.id)
    controller.done_store.add("done alpha", project=alpha.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    text = overlay.last_update()
    assert "33% 1/3" in text


def test_project_key_is_advertised_for_browse_and_compose(tmp_path):
    """Browse documents P on the F1 screen; compose still shows Ctrl+P inline."""
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _assert_help_documents("projects menu", "assign the note to project slot 1-10")
    controller.open_for_trigger(ecodes.KEY_LEFT)
    assert "Ctrl+P project" in overlay.last_update()


# -- Unified browse filter (S) ---------------------------------------------

_FILTER_CATEGORY_INDEX = {
    "projects": 0,
    "groups": 1,
    "tags": 2,
    "harness": 3,
    "model": 4,
    "effort": 5,
}


def _switch_filter_category(controller, category: str) -> None:
    target = _FILTER_CATEGORY_INDEX[category]
    guard = 0
    while controller._filter_category != target:
        controller.handle(_event(ecodes.KEY_TAB), shift_down=set())
        guard += 1
        assert guard < 8


def _filter_setup(tmp_path):
    """Three notes with two projects; gamma→aa, beta→bb, alpha untagged."""
    controller, overlay, store = _controller(
        tmp_path, notes=["alpha", "beta", "gamma"]
    )
    pa = store.add_project("aa", (10, 20, 30))
    pb = store.add_project("bb", (40, 50, 60))
    # read_entries_sorted is newest-first: gamma(0), beta(1), alpha(2).
    store.set_project_at(0, pa.id)
    store.set_project_at(1, pb.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    return controller, overlay, store, pa, pb


def test_s_opens_unified_filter_menu_with_all_dimensions(tmp_path):
    controller, overlay, *_ = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    assert controller.mode == "filter"
    text = overlay.last_update()
    assert "🔎 filter" in text
    for label in ("projects", "groups", "tags", "harness", "model", "effort"):
        assert label in text
    assert "✻ all notes" in text
    assert "aa" in text and "bb" in text
    assert "tab-category" in text and "space-toggle" in text
    assert "→/enter-apply" in text and "del-clear all" in text


def test_space_toggles_multiple_projects_into_filter(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    # Rows: all, none(untagged), aa, bb — so aa needs two downs from "all".
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> aa
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # toggle aa
    assert controller.mode == "filter"  # picker stays open
    assert "☑" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # aa -> bb
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # toggle bb
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # apply both
    assert controller.mode == "view"
    assert controller._project_filter == {pa.id, pb.id}
    # Both tagged notes show; untagged alpha is hidden.
    assert controller.notes == ["gamma", "beta"]


def test_space_toggle_off_removes_project_from_filter_draft(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> aa
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # toggle aa on
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # toggle aa off
    assert controller._filter_draft["projects"] == set()
    assert controller._project_filter == set()


def test_filter_esc_applies_tag_filter(tmp_path):
    controller, overlay, store, ta, tb = _tag_filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "tags")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> aa
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # aa -> bb
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert controller._tag_filter == {tb.id}
    shown = overlay.last_update()
    assert "beta" in shown
    assert "alpha" not in shown and "gamma" not in shown


def test_filter_left_cancels_without_applying_tag_filter(tmp_path):
    controller, overlay, store, ta, tb = _tag_filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "tags")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> aa
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # aa -> bb
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # draft only
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert controller.mode == "view"
    assert controller._tag_filter == set()
    assert "beta" in overlay.last_update()
    assert "alpha" in overlay.last_update()


def test_search_finds_note_hidden_by_active_browse_filter(tmp_path):
    """Ctrl+F must find notes outside the currently selected S-filter."""
    controller, overlay, _store, pa, _pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set())  # show only aa/gamma
    assert controller.notes == ["gamma"]

    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    _type(controller, "beta")

    assert controller.mode == "search"
    assert controller.notes == ["beta"]
    assert controller._project_filter == {pa.id}
    assert "beta" in overlay.last_update()


def test_browse_filters_persist_to_notes_json(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    ta = store.add_tag("ship", (1, 2, 3))
    store.set_tags_at(0, [ta.id])
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "tags")
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    assert controller.notes == ["gamma"]
    saved = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert saved["browse_filters"]["tags"] == [ta.id]
    controller.reset()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller._tag_filter == {ta.id}
    assert controller.notes == ["gamma"]


def test_s_digit_filters_to_project_slot(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    assert controller.mode == "view"
    assert controller._project_filter == {pa.id}
    assert controller.notes == ["gamma"]
    todo_header = next(
        line for line in overlay.last_update().splitlines() if line.startswith("📋 Todo")
    )
    assert todo_header == "📋 Todo 1/1"


def test_filter_picker_arrows_select_and_enter_applies(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> aa
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # aa -> bb
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._project_filter == {pb.id}
    assert controller.notes == ["beta"]


def test_filter_all_notes_row_clears_filter(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set())  # filter to aa
    assert controller.notes == ["gamma"]
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    # Rows: all(0), none(1), aa(2), bb(3); two ups from aa land back on "all".
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())  # aa -> none
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())  # none -> all
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._project_filter == set()
    assert controller.notes == ["gamma", "beta", "alpha"]


def test_delete_in_picker_clears_filter(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller._project_filter == set()
    assert controller.notes == ["gamma", "beta", "alpha"]


def test_left_in_picker_keeps_current_filter(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set())  # filter to aa
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())  # back, no change
    assert controller.mode == "view"
    assert controller._project_filter == {pa.id}
    assert controller.notes == ["gamma"]


def test_filter_hint_toggles_between_filter_and_clear(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    assert "s-filter" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    assert "s-clear filter" in overlay.last_update()


def test_filter_picker_opens_on_project_of_active_filter(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down=set())  # filter to bb
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    # Rows: all, none, aa, bb — bb sits at slot 3.
    assert controller._filter_cursor == 3  # cursor sits on bb, not "all"


def test_filtered_empty_list_stays_open_and_s_reopens_picker(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["alpha"])
    pa = store.add_project("aa", (1, 2, 3))  # no note tagged with it
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    assert controller.notes == []
    assert "no notes matching proj:aa" in overlay.last_update()
    # S must still work to change the filter on the empty filtered list.
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    assert controller.mode == "filter"


def test_due_notifications_bypass_filters_only_for_todo_and_blocked(tmp_path):
    """Overdue Todo/Blocked cards remain visible through an empty filter."""
    controller, _, store = _controller(
        tmp_path,
        notes=["todo due"],
        in_progress=["in progress due"],
        scheduled=["scheduled due"],
        blocked=["blocked due"],
    )
    for active_store in (
        store,
        controller.in_progress_store,
        controller.scheduled_store,
        controller.blocked_store,
    ):
        assert active_store is not None
        active_store.update_deadline_at(0, "2020-01-01T00:00:00+00:00")
    empty_project = store.add_project("empty", (1, 2, 3))
    assert empty_project is not None
    controller._projects = store.read_projects()
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller._project_filter = {empty_project.id}
    controller._reload_active_lists()

    assert [entry.text for entry in controller.entries] == ["todo due"]
    assert [entry.text for entry in controller.blocked_entries] == ["blocked due"]
    assert controller.in_progress_entries == []
    assert controller.scheduled_entries == []


def test_inactive_notifications_do_not_bypass_filters(tmp_path):
    """Future, disabled, and acknowledged notifications stay filtered out."""
    controller, _, store = _controller(
        tmp_path,
        notes=["future", "disabled", "acknowledged"],
    )

    def index_of(text):
        return next(
            index
            for index, entry in enumerate(store.read_entries_sorted())
            if entry.text == text
        )

    store.update_deadline_at(index_of("future"), "2099-01-01T00:00:00+00:00")
    store.update_deadline_at(index_of("disabled"), "2020-01-01T00:00:00+00:00")
    store.toggle_notification_at(index_of("disabled"))
    store.update_deadline_at(index_of("acknowledged"), "2020-01-01T00:00:00+00:00")
    store.acknowledge_notification_at(index_of("acknowledged"))
    empty_project = store.add_project("empty", (1, 2, 3))
    assert empty_project is not None
    controller._projects = store.read_projects()
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller._project_filter = {empty_project.id}
    controller._reload_active_lists()

    assert controller.entries == []


def test_deleting_note_keeps_filter_applied(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set())  # filter to aa (gamma)
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())  # delete gamma
    assert controller._project_filter == {pa.id}
    assert controller.notes == []


def test_filtered_mark_done_moves_the_selected_note(tmp_path):
    """Right on a filtered list must mark the highlighted note done, not another.

    Regression: display indices from the filtered list were passed straight to
    the store, so the wrong note was moved and the selected one "disappeared"
    without ever reaching the done view.
    """
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down=set())  # filter to bb (beta)
    assert controller.notes == ["beta"]
    controller.handle(_event(TODO_DONE_KEYCODE), shift_down=set())  # mark done
    done = NotesStore(path=tmp_path / "notes.json", collection="done_notes")
    assert [entry.text for entry in done.read_entries_sorted()] == ["beta"]
    active = [entry.text for entry in store.read_entries_sorted()]
    assert sorted(active) == ["alpha", "gamma"]


def test_filtered_enter_opens_agent_not_paste(tmp_path):
    """Plain Enter on a filtered todo promotes and opens agent, never paste."""
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    # Agent send only promotes notes whose project has a tagged repo path.
    repo = tmp_path / "filter_repo"
    (repo / ".git").mkdir(parents=True)
    store.set_project_path(pa.id, str(repo))
    store.set_project_path(pb.id, str(repo))
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down=set())  # filter to bb (beta)
    forward, binding, _ = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert forward is False and binding is None
    assert controller.in_progress_store.read_newest_first() == ["beta"]
    done = NotesStore(path=tmp_path / "notes.json", collection="done_notes")
    assert done.read_entries_sorted() == []
    assert sorted(entry.text for entry in store.read_entries_sorted()) == [
        "alpha",
        "gamma",
    ]


def test_unified_filter_shows_two_dimensions_before_apply(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    ta = store.add_tag("ship", (1, 2, 3))
    store.set_tags_at(1, [ta.id])
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> aa
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # project aa on
    _switch_filter_category(controller, "tags")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> ship
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # tag on
    text = overlay.last_update()
    assert "projects ☑1" in text
    assert "tags ☑1" in text
    assert "☑" in text


def test_project_and_tag_filters_apply_together(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    ta = store.add_tag("ship", (1, 2, 3))
    store.set_tags_at(0, [ta.id])
    store.set_project_at(0, pa.id)
    store.set_project_at(1, pb.id)
    store.set_tags_at(1, [ta.id])
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set())  # project aa only
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "tags")
    controller.handle(_event(ecodes.KEY_1), shift_down=set())  # tag ship
    assert controller.notes == ["gamma"]


def test_harness_model_effort_filters_apply(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["full", "partial", "plain"]
    )
    store.update_text_and_metadata_at(
        0,
        "full",
        deadline=None,
        notify=True,
        priority=None,
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="high",
    )
    store.update_text_and_metadata_at(
        1,
        "partial",
        deadline=None,
        notify=True,
        priority=None,
        agent_harness="cca",
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "harness")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # ca
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    _switch_filter_category(controller, "model")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # gpt-6-astra
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    _switch_filter_category(controller, "effort")
    for _ in range(4):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # high
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.notes == ["full"]
    assert "harness:ca" in overlay.last_update()


def test_plain_g_and_alt_s_do_not_open_filter_picker(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=set())
    assert controller.mode == "view"
    assert "group filter" not in overlay.last_update()
    controller.handle(_event(ecodes.KEY_S), shift_down=set(), alt_down=True)
    assert controller.mode == "view"


# -- Group management (Ctrl+G) ----------------------------------------------


def _group_filter_setup(tmp_path):
    """Three notes with two projects; gamma→aa, beta→bb, alpha untagged."""
    controller, overlay, store = _controller(
        tmp_path, notes=["alpha", "beta", "gamma"]
    )
    pa = store.add_project("aa", (10, 20, 30))
    pb = store.add_project("bb", (40, 50, 60))
    store.set_project_at(0, pa.id)
    store.set_project_at(1, pb.id)
    group = store.add_group("aa-group")
    store.toggle_group_project(group.id, pa.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    return controller, overlay, store, pa, pb, group


def test_group_filter_applies_and_shows_header(tmp_path):
    controller, overlay, store, pa, pb, group = _group_filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "groups")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> group
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # toggle on
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    assert controller._group_filter == {group.id}
    shown = overlay.last_update()
    assert "gamma" in shown
    assert "beta" not in shown and "alpha" not in shown
    assert "grp:aa-group" in shown


def test_group_filter_delete_clears_and_restores_all_notes(tmp_path):
    controller, overlay, store, pa, pb, group = _group_filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "groups")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> group
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.notes == ["gamma"]
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller._group_filter == set()
    assert controller.notes == ["gamma", "beta", "alpha"]


def test_ctrl_g_manages_groups_and_project_membership(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["alpha", "beta", "gamma"]
    )
    pa = store.add_project("aa", (10, 20, 30))
    pb = store.add_project("bb", (40, 50, 60))
    store.set_project_at(0, pa.id)
    store.set_project_at(1, pb.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=set(), ctrl_down=True)
    assert controller.mode == "group"
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, "mix")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "group"
    group = store.read_groups()[0]
    assert group.name == "mix"
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # open members
    assert controller.mode == "group_members"
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # toggle aa
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # toggle bb
    updated = store.read_groups()[0]
    assert set(updated.project_ids) == {pa.id, pb.id}
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert store.read_groups() == []


def test_leaving_group_menu_reloads_active_group_filter(tmp_path):
    """Membership edits under Ctrl+G must refresh a live group filter on return."""
    controller, overlay, store, pa, pb, group = _group_filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "groups")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> group
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.notes == ["gamma"]
    controller.handle(_event(ecodes.KEY_G), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # members for aa-group
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # aa -> bb
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # add pb to group
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())  # members -> group menu
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())  # group menu -> view
    assert controller.mode == "view"
    assert controller._group_filter == {group.id}
    assert controller.notes == ["gamma", "beta"]
    assert "Todo 1/2" in overlay.last_update()


def test_filter_hint_clears_after_group_filter(tmp_path):
    controller, overlay, *_ = _group_filter_setup(tmp_path)
    assert "s-filter" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "groups")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert "s-clear filter" in overlay.last_update()


# -- Repo tagging & Enter send-to-agent flow ---------------------------------


def test_agent_launch_env_strips_tmux_markers_for_outer_terminal(monkeypatch):
    """Outer kitty launches must not inherit nested-tmux markers from phrase_automation."""
    monkeypatch.setenv("TMUX", "/tmp/tmux-0/phrase_automation,1,0")
    monkeypatch.setenv("TMUX_PANE", "%1")
    monkeypatch.setenv("CODEX_AGENT_FEATURE_KEY", "stale-parent-feature")
    monkeypatch.setenv("CODEX_AGENT_LABEL", "Stale parent agent")
    monkeypatch.setenv(ACC_CODEX_INSTANCE_ENV, "3")
    monkeypatch.setenv("HOME", "/home/tester")
    extra = {
        PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: "note-42",
        PHRASE_AUTOMATION_NOTES_FILE_ENV: "/tmp/notes.json",
    }
    env = _agent_launch_env(extra)
    assert "TMUX" not in env
    assert "TMUX_PANE" not in env
    assert "CODEX_AGENT_FEATURE_KEY" not in env
    assert "CODEX_AGENT_LABEL" not in env
    assert ACC_CODEX_INSTANCE_ENV not in env
    assert env["HOME"] == "/home/tester"
    assert env[PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV] == "note-42"
    assert env[PHRASE_AUTOMATION_NOTES_FILE_ENV] == "/tmp/notes.json"


def test_default_agent_launcher_spawns_single_terminal_without_tmux_inheritance(
    monkeypatch, tmp_path,
):
    """Spawn one isolated Kitty terminal with the note link and no inherited identity.

    Parameters: monkeypatch - child environment fixture; tmp_path - temporary launch directory.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch} tmp_path={tmp_path}")
    monkeypatch.setenv("TMUX", "/tmp/tmux-0/phrase_automation,1,0")
    monkeypatch.setenv("TMUX_PANE", "%1")
    monkeypatch.setenv("CODEX_AGENT_LABEL", "Stale parent agent")
    monkeypatch.setenv("CODEX_AGENT_FEATURE_KEY", "stale-parent-feature")
    monkeypatch.setenv("CODEX_AGENT_RUN_ID", "stale-parent-run")
    monkeypatch.setenv("AGENT_COMMAND_CENTER_SESSION_RUN", "1")
    monkeypatch.setenv("AGENT_COMMAND_CENTER_RAW_LAUNCH", "1")
    monkeypatch.setenv("ACC_WORKFLOW_FILE", str(tmp_path / "parent.md"))
    cwd = str(tmp_path)
    argv = ["ga", "ship it"]
    extra = {PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: "note-99"}

    def fake_which(name):
        """Choose the deterministic terminal executable for this launch.

        Parameters: name - requested executable name.
        Returns: the fixture Kitty path or None for other tools.
        """
        print(f"name={name}")
        result = "/usr/bin/kitty" if name == "kitty" else None
        print(result)
        return result

    from src.notes.workspace_runtime import launch_terminal_window as real_launch
    monkeypatch.setattr("src.hotkey.notes_agent_launch.launch_terminal_window",
        lambda *args, **kwargs: real_launch(*args, which=fake_which, **kwargs))
    launch_logger = MagicMock()
    with (
        patch("shutil.which", side_effect=fake_which),
        # Kitty only gets ``--class`` when a per-agent icon exists in the real
        # user HOME; pin it off so the assertion does not depend on desktop state.
        patch(
            "src.notes.workspace_runtime.ensure_agent_window_icon",
            return_value=None,
        ),
        # _default_agent_launcher passes popen=subprocess.Popen from its own
        # module (notes_agent_launch), not the notes_mode re-export. Patch the
        # defining module so spawn stays fully stubbed and no real kitty window
        # opens on the desktop.
        patch("src.hotkey.notes_agent_launch.subprocess.Popen") as popen,
    ):
        _default_agent_launcher(argv, cwd, logger=launch_logger, extra_env=extra)

    popen.assert_called_once()
    command, kwargs = popen.call_args.args[0], popen.call_args.kwargs
    assert command == [
        "/usr/bin/kitty",
        "--hold",
        "--directory",
        cwd,
        "ga",
        "ship it",
    ]
    assert kwargs["cwd"] == cwd
    assert kwargs["start_new_session"] is True
    child_env = kwargs["env"]
    assert "TMUX" not in child_env
    assert "TMUX_PANE" not in child_env
    assert "CODEX_AGENT_LABEL" not in child_env
    assert "CODEX_AGENT_FEATURE_KEY" not in child_env
    assert child_env[PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV] == "note-99"
    launch_logger.info.assert_any_call(
        "workspace_runtime.py:agent_ownership_scrubbed",
        keys=["CODEX_AGENT_FEATURE_KEY", "CODEX_AGENT_LABEL", "CODEX_AGENT_RUN_ID",
              "AGENT_COMMAND_CENTER_SESSION_RUN", "AGENT_COMMAND_CENTER_RAW_LAUNCH", "ACC_WORKFLOW_FILE"],
    )

    print(None)


def _repo_controller(tmp_path, notes=("hi",), in_progress=()):
    """Controller with a projects root holding two git repos and a launcher spy."""
    root = tmp_path / "projects_root"
    (root / "web" / ".git").mkdir(parents=True)
    (root / "api" / "svc" / ".git").mkdir(parents=True)
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    for note in notes:
        store.add(note)
    in_progress_store = NotesStore(path=path, collection="in_progress_notes")
    for note in in_progress:
        in_progress_store.add(note)
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    overlay = RecordingOverlay()
    launcher = MagicMock()
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=overlay,
        in_progress_store=in_progress_store,
        projects_root=str(root),
        agent_launcher=launcher,
    )
    return controller, overlay, store, launcher, root


def test_discover_git_repos_sorted_skipping_nested_and_hidden(tmp_path):
    (tmp_path / "web" / ".git").mkdir(parents=True)
    (tmp_path / "web" / "vendor" / ".git").mkdir(parents=True)  # inside a repo
    (tmp_path / "api" / "svc" / ".git").mkdir(parents=True)
    (tmp_path / ".hidden" / "repo" / ".git").mkdir(parents=True)
    (tmp_path / "docs").mkdir()  # no .git → excluded
    assert discover_git_repos(str(tmp_path)) == ["api/svc", "web"]


def test_project_repo_picker_tags_and_untags(tmp_path):
    controller, _overlay, store, _launcher, root = _repo_controller(tmp_path)
    project = store.add_project("web", (10, 20, 30))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"
    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    assert controller.mode == "project_repo"
    # Choices are sorted: ["api/svc", "web"]; move down to "web" and tag it.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "project"
    assert store.read_projects()[0].path == str(root / "web")
    # Del inside the picker clears the tag again.
    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert store.read_projects()[0].path is None


def test_project_export_and_prompt_enqueue_on_shared_llm_panel(tmp_path):
    """Queue the second LLM job on the taskbar while the first runs.

    Parameters: tmp_path - isolated notes and output directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.notes.job_panel import JobCoordinator, JobPanel
    from src.notes.job_queue import (
        KIND_EXPORT_COMPRESS,
        KIND_PROJECT_PROMPT,
        STATUS_DONE,
        STATUS_QUEUED,
        STATUS_RUNNING,
        JobQueue,
        format_job_panel,
    )
    from src.notes.project_export import (
        ProjectExportCompressProgress,
        ProjectExportCompressResult,
    )

    release = []
    order: list[str] = []
    threads: list = []

    def thread_runner(target):
        import threading

        t = threading.Thread(target=target, daemon=True)
        threads.append(t)
        t.start()

    queue = JobQueue()
    overlay_panel = type("O", (), {"calls": []})()
    overlay_panel.update = overlay_panel.calls.append
    overlay_panel.hide = lambda: None
    coordinator = JobCoordinator(
        queue=queue,
        panel=JobPanel(overlay_panel, queue, dismiss_seconds=60.0),
        thread_runner=thread_runner,
    )
    clipboard = MagicMock()
    clipboard.write_text.return_value = True
    compress = MagicMock()

    def _compress(project_arg, stores_arg, *, progress_callback=None):
        order.append("compress-start")
        if progress_callback is not None:
            progress_callback(ProjectExportCompressProgress(20, "Compressing…"))
        # Block until second job is enqueued so we observe queued state.
        import time

        for _ in range(50):
            if len(queue.snapshot()) >= 2:
                break
            time.sleep(0.02)
        if progress_callback is not None:
            progress_callback(ProjectExportCompressProgress(100, "Copied."))
        order.append("compress-end")
        return ProjectExportCompressResult(
            "ok",
            "# Features\n",
            note_count=1,
            status_counts=[("Done", 1)],
        )

    compress.compress.side_effect = _compress
    prompt_service = MagicMock()
    prompt_service.available = True

    def _generate(project, stores, *, progress_callback=None):
        order.append("prompt-start")
        if progress_callback is not None:
            progress_callback(
                type("P", (), {"percent": 50, "message": "Analyzing…"})()
            )
        order.append("prompt-end")
        return MagicMock(
            status="created",
            path=tmp_path / "p.md",
            characters=10,
            detail="",
        )

    prompt_service.generate.side_effect = _generate

    controller, overlay, store = _controller(
        tmp_path,
        notes=["task"],
        clipboard_manager=clipboard,
        project_export_compress_service=compress,
        project_prompt_service=prompt_service,
        job_coordinator=coordinator,
    )
    project = store.add_project("Web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Stay on main list: I starts compress without stealing notes overlay.
    controller.handle(_event(ecodes.KEY_I), shift_down=set())
    assert controller.mode == "view"
    # Immediately start a system prompt for another project while compress runs.
    other = store.add_project("Other", (1, 2, 3))
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    # Move cursor to Other if needed — prompt starts for highlighted project.
    controller._project_cursor = next(
        i for i, p in enumerate(controller._projects) if p.id == other.id
    )
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"  # panel path does not force modal

    import time

    for _ in range(100):
        if any(j.status == STATUS_QUEUED for j in queue.snapshot()):
            break
        time.sleep(0.02)
    snap = queue.snapshot()
    kinds = [j.kind for j in snap]
    assert KIND_EXPORT_COMPRESS in kinds
    assert KIND_PROJECT_PROMPT in kinds
    assert any(j.status == STATUS_RUNNING for j in snap)
    assert any(j.status == STATUS_QUEUED for j in snap)
    body = format_job_panel(snap)
    assert "Features:" in body and "System prompt:" in body
    # Hotkey path only enqueues — no sync model work on this thread.
    assert compress.compress.call_count <= 1

    for t in threads:
        t.join(timeout=3.0)
    final = queue.snapshot()
    assert all(j.status == STATUS_DONE for j in final)
    assert "compress-start" in order and "prompt-start" in order
    # Compress completes before prompt starts (serial pump).
    assert order.index("compress-end") < order.index("prompt-start")
    print(None)


def test_project_menu_plain_i_starts_compressed_export_off_hotkey_thread(tmp_path):
    """Projects-submenu plain I compresses with the injectable service, not raw dump."""
    from src.notes.project_export import ProjectExportCompressResult

    queued: list[object] = []
    clipboard = MagicMock()
    clipboard.write_text.return_value = True
    compress = MagicMock()
    compress.compress.return_value = ProjectExportCompressResult(
        "ok",
        "# Key features\n\n- Auth analysis\n",
        note_count=1,
        status_counts=[("Todo", 1)],
    )
    controller, overlay, store = _controller(
        tmp_path,
        notes=["analyze auth"],
        clipboard_manager=clipboard,
        project_export_compress_service=compress,
        project_export_thread_runner=queued.append,
    )
    project = store.add_project("Web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"

    menu = controller._render_project_menu()
    _assert_key_grid(menu, (("i", "compress features list"),))
    _assert_key_grid(menu, (("ctrl+i", "copy full history"),))

    controller.handle(_event(ecodes.KEY_I), shift_down=set())

    # Immediate progress screen so a slow LLM call never looks like a dead key.
    assert controller.mode == "project_export"
    assert "project features export" in overlay.last_update().lower()
    assert "queued" in overlay.last_update().lower()
    assert len(queued) == 1
    compress.compress.assert_not_called()
    clipboard.write_text.assert_not_called()

    # Injected service must accept progress_callback like the real compressor.
    def _compress(project_arg, stores_arg, *, progress_callback=None):
        if progress_callback is not None:
            from src.notes.project_export import ProjectExportCompressProgress

            progress_callback(ProjectExportCompressProgress(55, "Compressing…"))
        return ProjectExportCompressResult(
            "ok",
            "# Key features\n\n- Auth analysis\n",
            note_count=1,
            status_counts=[("Todo", 1)],
        )

    compress.compress.side_effect = _compress
    queued[0]()
    controller.drain_project_export_progress()

    compress.compress.assert_called_once()
    call_project, call_stores = compress.compress.call_args.args[:2]
    assert call_project.id == project.id
    assert "History" not in call_stores
    assert "Todo" in call_stores and "Done" in call_stores
    clipboard.write_text.assert_called_once_with("# Key features\n\n- Auth analysis\n")
    assert "copied" in overlay.last_update().lower()
    assert controller.mode == "project_export"


def test_project_menu_ctrl_i_exports_raw_full_history_without_llm(tmp_path):
    """Projects-submenu Ctrl+I copies full raw history and never calls the compressor."""
    queued: list[object] = []
    clipboard = MagicMock()
    clipboard.write_text.return_value = True
    compress = MagicMock()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["active idea"],
        done=["shipped feature"],
        history=["pasted checklist"],
        clipboard_manager=clipboard,
        project_export_compress_service=compress,
        project_export_thread_runner=queued.append,
    )
    project = store.add_project("Web", (10, 20, 30))
    other = store.add_project("Other", (1, 2, 3))
    store.set_project_at(0, project.id)
    # Tag the seed notes onto the selected project (and one history note elsewhere).
    store.set_project_at(0, project.id)
    controller.done_store.set_project_at(0, project.id)
    controller.history_store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"

    controller.handle(_event(ecodes.KEY_I), shift_down=set(), ctrl_down=True)

    assert controller.mode == "project"
    assert len(queued) == 1
    compress.compress.assert_not_called()
    clipboard.write_text.assert_not_called()

    queued[0]()

    compress.compress.assert_not_called()
    clipboard.write_text.assert_called_once()
    document = clipboard.write_text.call_args.args[0]
    assert document.startswith("# Project notes: Web")
    assert "active idea" in document
    assert "shipped feature" in document
    assert "pasted checklist" in document
    assert "## History" in document
    # Other project was created but no notes were tagged to it; assert isolation
    # via project_export unit tests. Keep the symbol used so the fixture stays clear.
    assert other.name == "Other"


def test_project_menu_p_starts_prompt_generation_off_hotkey_thread(tmp_path):
    """Plain P starts the worker; M and S leave project mode and do not queue."""
    queued: list[object] = []
    service = MagicMock()
    service.available = True
    service.generate.return_value = MagicMock(
        status="created",
        path=tmp_path / "notes-repo/project-prompts/web--id.md",
        characters=321,
        detail="",
    )
    controller, overlay, store = _controller(
        tmp_path,
        notes=["analyze auth"],
        project_prompt_service=service,
        project_prompt_thread_runner=queued.append,
    )
    project = store.add_project("Web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"

    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    assert controller.mode == "project"
    assert queued == []

    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert controller.mode == "project"
    assert queued == []

    menu = controller._render_project_menu()
    _assert_key_grid(menu, (("p", "system prompt"),))
    _assert_key_grid(menu, (("ctrl+p", "system prompt"),))
    assert "clipboard" in menu
    assert "m-system prompt" not in menu

    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    assert controller.mode == "project_prompt"
    assert len(queued) == 1
    service.generate.assert_not_called()
    assert "project system prompt" in overlay.last_update().lower()
    assert "queued" in overlay.last_update().lower()
    assert "0%" in overlay.last_update()


def test_project_menu_ctrl_p_starts_prompt_without_leaving_project_mode(tmp_path):
    """Ctrl+P inside the project submenu starts prompt generation (no-clipboard path)."""
    queued: list[object] = []
    service = MagicMock()
    service.available = True
    service.generate.return_value = MagicMock(
        status="updated",
        path=tmp_path / "notes-repo/project-prompts/web--id.md",
        characters=100,
        detail="",
    )
    controller, overlay, store = _controller(
        tmp_path,
        notes=["analyze auth"],
        project_prompt_service=service,
        project_prompt_thread_runner=queued.append,
    )
    project = store.add_project("Web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"

    controller.handle(_event(ecodes.KEY_P), shift_down=set(), ctrl_down=True)

    assert controller.mode == "project_prompt"
    assert len(queued) == 1
    assert "project system prompt" in overlay.last_update().lower()


def test_project_prompt_plain_p_copies_marker_free_body_to_clipboard(tmp_path):
    """Successful plain-P generation writes the marker-free body to the clipboard."""
    from src.notes.project_system_prompt import (
        ProjectPromptProgress,
        ProjectPromptResult,
    )

    prompt_path = tmp_path / "project-prompts" / "web--id.md"
    prompt_path.parent.mkdir(parents=True)
    marker_free = (
        "# Web instructions\n\n"
        "Build auth carefully and keep the NOTES artifact current."
    )
    prompt_path.write_text(
        "<!-- phrase-automation-project-prompt master="
        + ("a" * 40)
        + " -->\n"
        + marker_free
        + "\n",
        encoding="utf-8",
    )
    queued: list[object] = []
    clipboard = MagicMock()
    clipboard.write_text.return_value = True

    class _Service:
        available = True

        def generate(self, project, stores, *, progress_callback):
            progress_callback(ProjectPromptProgress(90, "Committing NOTES repository…"))
            return ProjectPromptResult(
                "created",
                prompt_path,
                len(marker_free),
                "",
                "a" * 40,
            )

        def context_from_result(self, result):
            assert result.status == "created"
            assert result.path == prompt_path
            return marker_free

    controller, overlay, store = _controller(
        tmp_path,
        notes=["analyze auth"],
        project_prompt_service=_Service(),
        project_prompt_thread_runner=queued.append,
        clipboard_manager=clipboard,
    )
    project = store.add_project("Web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    assert controller.mode == "project_prompt"
    clipboard.write_text.assert_not_called()

    queued[0]()
    controller.drain_project_prompt_progress()

    clipboard.write_text.assert_called_once_with(marker_free)
    assert "Saved" in overlay.last_update()
    assert "100%" in overlay.last_update()


def test_project_prompt_ctrl_p_does_not_write_clipboard(tmp_path):
    """Ctrl+P updates the prompt without writing the system clipboard."""
    from src.notes.project_system_prompt import (
        ProjectPromptProgress,
        ProjectPromptResult,
    )

    prompt_path = tmp_path / "project-prompts" / "web--id.md"
    prompt_path.parent.mkdir(parents=True)
    body = "Stable project instructions for clipboard-skip path."
    prompt_path.write_text(body + "\n", encoding="utf-8")
    queued: list[object] = []
    clipboard = MagicMock()
    clipboard.write_text.return_value = True

    class _Service:
        available = True

        def generate(self, project, stores, *, progress_callback):
            progress_callback(ProjectPromptProgress(100, "Saved"))
            return ProjectPromptResult(
                "updated",
                prompt_path,
                len(body),
                "",
                "b" * 40,
            )

        def context_from_result(self, result):
            return body

    controller, overlay, store = _controller(
        tmp_path,
        notes=["analyze auth"],
        project_prompt_service=_Service(),
        project_prompt_thread_runner=queued.append,
        clipboard_manager=clipboard,
    )
    project = store.add_project("Web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_P), shift_down=set(), ctrl_down=True)

    queued[0]()
    controller.drain_project_prompt_progress()

    clipboard.write_text.assert_not_called()
    assert "Saved" in overlay.last_update()


def test_project_prompt_failure_does_not_write_clipboard(tmp_path):
    """Failed/unavailable prompt runs must not invent clipboard content."""
    from src.notes.project_system_prompt import ProjectPromptResult

    clipboard = MagicMock()
    clipboard.write_text.return_value = True

    class _FailService:
        available = True

        def generate(self, project, stores, *, progress_callback):
            return ProjectPromptResult("error", None, detail="model down")

        def context_from_result(self, result):
            raise AssertionError("context_from_result must not run on failure")

    controller, overlay, store = _controller(
        tmp_path,
        notes=["task"],
        project_prompt_service=_FailService(),
        project_prompt_thread_runner=lambda target: target(),
        clipboard_manager=clipboard,
    )
    store.add_project("Web", (1, 2, 3))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.drain_project_prompt_progress()

    clipboard.write_text.assert_not_called()
    assert "model down" in overlay.last_update().lower()


def test_project_prompt_progress_and_completion_render_in_overlay(tmp_path):
    queued: list[object] = []

    class _Service:
        available = True

        def generate(self, project, stores, *, progress_callback):
            from src.notes.project_system_prompt import (
                ProjectPromptProgress,
                ProjectPromptResult,
            )

            progress_callback(ProjectPromptProgress(55, "Updating with Qwen Flash…"))
            progress_callback(ProjectPromptProgress(90, "Committing NOTES repository…"))
            return ProjectPromptResult(
                "created",
                tmp_path / f"project-prompts/web--{project.id}.md",
                456,
                "",
                "a" * 40,
            )

    controller, overlay, store = _controller(
        tmp_path,
        notes=["analyze auth"],
        project_prompt_service=_Service(),
        project_prompt_thread_runner=queued.append,
    )
    project = store.add_project("Web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    queued[0]()
    controller.drain_project_prompt_progress()

    assert "100%" in overlay.last_update()
    assert "Saved 456 characters" in overlay.last_update()
    assert "Local master aaaaaaaaaaaa" in overlay.last_update()
    assert "web--" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "project"


def test_project_prompt_requires_git_backed_notes(tmp_path):
    service = MagicMock()
    service.available = False
    clipboard = MagicMock()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["task"],
        project_prompt_service=service,
        project_prompt_thread_runner=lambda target: target(),
        clipboard_manager=clipboard,
    )
    store.add_project("Local", (1, 2, 3))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    assert controller.mode == "project_prompt"
    assert "Git-backed NOTES repository required" in overlay.last_update()
    service.generate.assert_not_called()
    clipboard.write_text.assert_not_called()


def test_plain_p_from_browse_list_still_enters_project_mode(tmp_path):
    """Browse-list plain P opens the project submenu (not prompt generation)."""
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    store.add_project("Web", (10, 20, 30))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.mode == "view"

    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    assert controller.mode == "project"


def test_f8_refines_text_without_selecting_or_changing_agent_models(tmp_path):
    """Qwen improves Goal text; model selection remains in the later send flow."""
    queued: list[object] = []
    backup = MagicMock(return_value=tmp_path / "backup.json")
    path = tmp_path / "notes.json"
    seed = NotesStore(path, collection="current_notes")
    seed.add(
        "vague auth",
        agent_harness="cca",
        agent_model="fable",
        agent_effort="medium",
    )
    seed.add(
        "tests maybe",
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="high",
    )
    selected = seed.read_entries_sorted()
    seed.add_agent_preset("cca", "fable", "high")
    seed.add_agent_preset("ca", "gpt-6-astra", "high")
    questions = GoalRefinementResult(
        "questions",
        questions=("Which auth flow?", "Which failures need tests?"),
    )
    ready = GoalRefinementResult(
        "ready",
        refined_notes=(
            GoalRefinedNote(selected[0].id, "Add regression tests for rejected OAuth state tokens."),
            GoalRefinedNote(selected[1].id, "Replace the password callback with the existing OAuth callback."),
        ),
    )
    service = _QueuedGoalRefinementService(questions, ready)
    controller, overlay, store = _controller(
        tmp_path,
        goal_refinement_service=service,
        goal_refinement_thread_runner=queued.append,
        notes_backup=backup,
    )
    # _controller reused the seeded path and therefore sees both existing notes.
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    preset_reader = MagicMock(wraps=store.read_agent_presets)
    store.read_agent_presets = preset_reader

    controller.handle(_event(ecodes.KEY_F8), shift_down=set())

    assert controller.mode == "goal_refinement"
    assert len(queued) == 1
    assert service.calls == []
    preset_reader.assert_not_called()
    assert "0%" in overlay.last_update()
    queued.pop(0)()
    preset_reader.assert_not_called()
    controller.drain_goal_refinement_progress()
    assert "1. Which auth flow?" in overlay.last_update()
    assert "2. Which failures need tests?" in overlay.last_update()
    assert store.read_newest_first() == ["tests maybe", "vague auth"]

    _type(controller, "oauth state tests")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert len(queued) == 1
    queued.pop(0)()
    controller.drain_goal_refinement_progress()

    rendered = overlay.last_update()
    assert "Agent model is chosen later when sending the note" in rendered
    assert "Selected agent" not in rendered
    assert "RATE LIMITED" not in rendered
    assert "forecast" not in rendered.lower()
    before_alt_model = rendered
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert overlay.last_update() == before_alt_model
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert len(queued) == 1
    assert backup.call_count == 0
    queued.pop(0)()
    controller.drain_goal_refinement_progress()

    backup.assert_called_once_with(path)
    assert controller.mode == "view"
    entries = store.read_entries_sorted()
    assert {entry.text for entry in entries} == {
        "Add regression tests for rejected OAuth state tokens.",
        "Replace the password callback with the existing OAuth callback.",
    }
    assert {
        (entry.agent_harness, entry.agent_model, entry.agent_effort)
        for entry in entries
    } == {
        ("cca", "fable", "medium"),
        ("ca", "gpt-6-astra", "high"),
    }


def test_refined_unconfigured_note_selects_agent_only_after_accept_enter_release(
    tmp_path,
):
    """Accepting Goal text cannot cascade into the later agent-model flow."""
    queued: list[object] = []
    controller, _overlay, store = _controller(
        tmp_path,
        notes=["make auth better"],
        goal_refinement_thread_runner=queued.append,
        notes_backup=MagicMock(return_value=tmp_path / "backup.json"),
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "web"))
    store.set_project_at(0, project.id)
    note = store.read_entries_sorted()[0]
    controller.goal_refinement_service = _QueuedGoalRefinementService(
        GoalRefinementResult(
            "ready",
            refined_notes=(
                GoalRefinedNote(
                    note.id,
                    "Replace the auth callback and add focused regression tests.",
                ),
            ),
        )
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F8), shift_down=set())
    queued.pop(0)()
    controller.drain_goal_refinement_progress()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    queued.pop(0)()
    controller.drain_goal_refinement_progress()

    refined = store.read_entries_sorted()[0]
    assert refined.agent_harness is None
    assert refined.agent_model is None
    assert refined.agent_effort is None

    # A duplicate press from another grabbed input interface can arrive before
    # the physical acceptance key is released. It must not open agent config.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"

    controller.handle(_event(ecodes.KEY_ENTER, value=0), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"


def test_f8_goal_refinement_never_routes_to_model_dependent_reset_schedule(tmp_path):
    """The Goal hotkey stays disjoint from plain-R reset scheduling."""
    queued: list[object] = []
    confirm = RecordingOverlay()
    controller, _overlay, _store = _controller(
        tmp_path,
        notes=["make auth better"],
        confirm_overlay=confirm,
        goal_refinement_thread_runner=queued.append,
    )
    controller.set_reset_schedule_provider(
        _FakeResetProvider(reset_at=datetime.now(timezone.utc) + timedelta(hours=1))
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_F8), shift_down=set())

    assert controller.mode == "goal_refinement"
    assert len(queued) == 1
    assert not any(call[0] == "show" for call in confirm.calls)


_FAKE_WORKTREES = [
    ("/repo/.claude/worktrees/wt-new", "wt-new-idea", 2_000_000_000),
    ("/repo", "master", 1_900_000_000),
    ("/repo/.claude/worktrees/wt-old", "", 0),
]


def _worktree_controller(tmp_path, monkeypatch, worktrees=None, notes=("hi",)):
    """Repo controller with a repo-tagged project and a stubbed worktree list."""
    import src.hotkey.notes_mode as notes_mode_module

    controller, overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=notes
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    import src.hotkey.notes_mode_screens as notes_screens_module

    for module in (notes_mode_module, notes_screens_module):
        monkeypatch.setattr(
            module,
            "list_repo_worktrees",
            lambda repo: list(
                _FAKE_WORKTREES if worktrees is None else worktrees
            ),
        )
    return controller, overlay, store, launcher, root


def test_shift_w_opens_worktree_picker_and_assigns(tmp_path, monkeypatch):
    controller, overlay, store, _launcher, _root = _worktree_controller(
        tmp_path, monkeypatch
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_W), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.mode == "worktree"
    text = overlay.updates[-1]
    assert "wt-new" in text and "master" in text
    # Detached worktree renders a placeholder branch and unknown age.
    assert "(detached)" in text and "?]" in text
    # Assign the second row (the main checkout).
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].agent_worktree == "/repo"


def test_worktree_picker_preselects_and_del_clears(tmp_path, monkeypatch):
    controller, _overlay, store, _launcher, _root = _worktree_controller(
        tmp_path, monkeypatch
    )
    store.set_agent_worktree_at(0, "/repo")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_W), shift_down={ecodes.KEY_LEFTSHIFT})
    # Cursor starts on the currently assigned worktree, not the first row.
    assert controller._worktree_cursor == 1
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].agent_worktree is None


def test_shift_w_without_project_shows_hint(tmp_path, monkeypatch):
    import src.hotkey.notes_mode as notes_mode_module

    controller, overlay, _store, _launcher, _root = _repo_controller(tmp_path)
    import src.hotkey.notes_mode_screens as notes_screens_module

    for module in (notes_mode_module, notes_screens_module):
        monkeypatch.setattr(module, "list_repo_worktrees", lambda repo: [])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_W), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.mode == "worktree"
    assert "no project" in overlay.updates[-1]
    # Esc returns to the browse list without touching the note.
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"


def test_shift_w_untagged_project_detours_to_repo_picker(tmp_path, monkeypatch):
    controller, overlay, store, _launcher, root = _worktree_controller(
        tmp_path, monkeypatch
    )
    store.set_project_path(store.read_projects()[0].id, None)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_W), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.mode == "project_repo"
    # Cancelling the detour lands on the worktree hint, not back in the
    # picker (regression guard against an Esc loop).
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "worktree"
    assert "no tagged repo" in overlay.updates[-1]
    # Retag via the detour: tagging "web" then reopens the worktree list.
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_W), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.mode == "project_repo"
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "worktree"
    assert store.read_projects()[0].path == str(root / "web")
    assert "wt-new" in overlay.updates[-1]


def _git_repo_with_shared_worktree(tmp_path: Path):
    """Create ``projects/demo`` plus ``projects/.worktrees/demo-wt-feat``."""
    projects = tmp_path / "projects"
    main = projects / "demo"
    main.mkdir(parents=True)
    subprocess.run(
        ["git", "init", "-b", "main"],
        cwd=main,
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Launch Path Test"],
        cwd=main,
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "launch@example.invalid"],
        cwd=main,
        check=True,
        capture_output=True,
        text=True,
    )
    (main / "tracked.txt").write_text("seed\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", "tracked.txt"],
        cwd=main,
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "commit", "-m", "test: seed"],
        cwd=main,
        check=True,
        capture_output=True,
        text=True,
    )
    worktree = projects / ".worktrees" / "demo-wt-feat"
    worktree.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "worktree", "add", "-b", "feat/demo", str(worktree)],
        cwd=main,
        check=True,
        capture_output=True,
        text=True,
    )
    return main.resolve(), worktree.resolve(), projects.resolve()


def test_is_under_shared_worktrees_store_detects_family_store(tmp_path):
    """Shared-store paths are detected by a ``.worktrees`` path segment."""
    under = tmp_path / ".worktrees" / "demo-wt-feat"
    under.mkdir(parents=True)
    assert is_under_shared_worktrees_store(str(under)) is True
    assert is_under_shared_worktrees_store(str(tmp_path / "demo")) is False
    assert is_under_shared_worktrees_store(None) is False
    assert is_under_shared_worktrees_store("") is False


def test_resolve_default_project_checkout_maps_shared_worktree_to_main(tmp_path):
    """A path under ``.worktrees`` resolves to the repository main checkout."""
    main, worktree, _projects = _git_repo_with_shared_worktree(tmp_path)
    assert resolve_default_project_checkout(str(main)) == str(main)
    assert resolve_default_project_checkout(str(worktree)) == str(main)
    assert main_checkout_for_path(str(worktree)) == str(main)


def test_resolve_agent_path_prefers_main_checkout_without_agent_worktree(tmp_path):
    """Tagged project path launches at the main checkout when no WIP is set."""
    main, _worktree, projects = _git_repo_with_shared_worktree(tmp_path)
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("launch me")
    project = store.add_project("Demo", (10, 20, 30))
    store.set_project_path(project.id, str(main))
    store.set_project_at(0, project.id)
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=RecordingOverlay(),
        projects_root=str(projects),
        agent_launcher=MagicMock(),
    )
    entry = store.read_entries_sorted()[0]
    assert entry.agent_worktree is None
    assert controller._resolve_agent_path_for_note(entry) == str(main)


def test_resolve_agent_path_normalizes_project_path_under_worktrees(tmp_path):
    """A project tagged with a ``.worktrees`` path still launches at main."""
    main, worktree, projects = _git_repo_with_shared_worktree(tmp_path)
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("normalize me")
    project = store.add_project("Demo", (10, 20, 30))
    # Simulate a mistaken tag pointing at a linked worktree under the store.
    store.set_project_path(project.id, str(worktree))
    store.set_project_at(0, project.id)
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=RecordingOverlay(),
        projects_root=str(projects),
        agent_launcher=MagicMock(),
    )
    entry = store.read_entries_sorted()[0]
    assert controller._resolve_agent_path_for_note(entry) == str(main)


def test_resolve_agent_path_keeps_explicit_agent_worktree(tmp_path):
    """Shift+W ``agent_worktree`` still overrides the project main checkout."""
    main, worktree, projects = _git_repo_with_shared_worktree(tmp_path)
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("continue wip")
    project = store.add_project("Demo", (10, 20, 30))
    store.set_project_path(project.id, str(main))
    store.set_project_at(0, project.id)
    store.set_agent_worktree_at(0, str(worktree))
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=RecordingOverlay(),
        projects_root=str(projects),
        agent_launcher=MagicMock(),
    )
    entry = store.read_entries_sorted()[0]
    assert entry.agent_worktree == str(worktree)
    assert controller._resolve_agent_path_for_note(entry) == str(worktree)


def test_launch_agent_now_uses_main_checkout_without_agent_worktree(tmp_path):
    """``_launch_agent_now`` cwd is the main checkout when no WIP is assigned."""
    main, worktree, projects = _git_repo_with_shared_worktree(tmp_path)
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="in_progress_notes")
    store.add("ship it")
    project = store.add_project("Demo", (10, 20, 30))
    # Project path wrongly points at a worktree — launch must still use main.
    store.set_project_path(project.id, str(worktree))
    store.set_project_at(0, project.id)
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    launched: list[tuple] = []
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=RecordingOverlay(),
        in_progress_store=store,
        projects_root=str(projects),
        agent_launcher=lambda argv, cwd, extra_env=None: launched.append(
            (argv, cwd, extra_env)
        ),
    )
    controller._reload_active_lists()
    entry = controller.in_progress_entries[0]
    controller._launch_agent_now(
        "ga",
        "-grok45",
        None,
        entry.text,
        str(worktree),  # stale path from caller must not win
        extra_env={PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: entry.id},
        entry=entry,
    )
    assert launched, "agent launcher should have been called"
    _argv, cwd, _env = launched[0]
    assert cwd == str(main)
    assert not is_under_shared_worktrees_store(cwd)


def test_launch_agent_now_honors_explicit_agent_worktree(tmp_path):
    """Explicit WIP assignment still launches inside the shared worktree."""
    main, worktree, projects = _git_repo_with_shared_worktree(tmp_path)
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="in_progress_notes")
    store.add("resume wip")
    project = store.add_project("Demo", (10, 20, 30))
    store.set_project_path(project.id, str(main))
    store.set_project_at(0, project.id)
    store.set_agent_worktree_at(0, str(worktree))
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    launched: list[tuple] = []
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=RecordingOverlay(),
        in_progress_store=store,
        projects_root=str(projects),
        agent_launcher=lambda argv, cwd, extra_env=None: launched.append(
            (argv, cwd, extra_env)
        ),
    )
    controller._reload_active_lists()
    entry = controller.in_progress_entries[0]
    controller._launch_agent_now(
        "ga",
        None,
        None,
        entry.text,
        str(main),
        extra_env={PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: entry.id},
        entry=entry,
    )
    assert launched
    _argv, cwd, _env = launched[0]
    assert cwd == str(worktree)
    assert is_under_shared_worktrees_store(cwd)


def test_plain_x_toggles_multiline_expand_not_plain_w(tmp_path, monkeypatch):
    """Multiline expand is X only; plain W cycles the timeline window instead."""
    controller, _overlay, store, _launcher, _root = _worktree_controller(
        tmp_path, monkeypatch, notes=("line one",)
    )
    # ``add`` collapses newlines; only external-editor round-trips persist
    # multiline text, so write the second line the same way the app does.
    entry = store.read_entries_sorted()[0]
    store.update_text_by_id(entry.id, "line one\nline two", multiline=True)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Plain W no longer expands multiline rows — it steps the next timeline
    # window (Q/W adjacent cycle). Expand remains on X.
    controller.handle(_event(ecodes.KEY_W), shift_down=set())
    assert controller.mode == "view"
    assert controller.multiline_expanded is False
    assert controller._timeline_direction == "next"
    assert controller._timeline_hours == 48
    controller.handle(_event(ecodes.KEY_X), shift_down=set())
    assert controller.multiline_expanded is True


def test_phrase_automation_commit_agent_launch_from_in_progress_sets_linkage_env(tmp_path):
    controller, _overlay, _store = _controller(tmp_path, in_progress=["ship it"])
    controller._reload_active_lists()
    launcher = MagicMock()
    controller.agent_launcher = launcher
    entry = controller.in_progress_entries[0]
    controller._agent_note_id = entry.id
    controller._agent_note = entry.text
    controller._agent_cli = "ga"
    controller._agent_path = str(tmp_path)
    controller._launch_agent()
    launcher.assert_called_once()
    extra_env = launcher.call_args.args[2]
    assert extra_env[PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV] == entry.id
    assert extra_env[PHRASE_AUTOMATION_NOTES_FILE_ENV] == str(
        controller.in_progress_store.path
    )


def test_phrase_automation_commit_agent_launch_from_todo_omits_linkage(tmp_path):
    controller, _overlay, store = _controller(tmp_path, notes=["todo only"])
    controller._agent_note_id = store.read_entries_sorted()[0].id
    controller._agent_note = "todo only"
    controller._agent_cli = "ga"
    controller._agent_path = str(tmp_path)
    assert controller._agent_launch_extra_env() == {}


def test_alt_enter_on_todo_sends_to_agent(tmp_path):
    """Alt+Enter sends a todo row through the plain-Enter agent flow."""
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True
    )
    assert (forward, binding, flush) == (False, None, None)
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["ship it"]
    launcher.assert_not_called()


def test_alt_enter_on_blocked_sends_to_agent(tmp_path):
    """Alt+Enter sends a blocked row through the shared promotion path."""
    controller, _overlay, store = _controller(tmp_path, blocked=["blocked task"])
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path))
    controller.blocked_store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    decision = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True
    )

    assert decision == (False, None, None)
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    assert controller.blocked_store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["blocked task"]


def test_agent_menu_enter_never_forwards(tmp_path):
    """Enter inside the agent menu is swallowed even when paste would be blocked."""
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    probe = MagicMock()
    probe.editable_text_focused.return_value = False
    controller.focus_probe = probe
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "agent"
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set()
    )
    assert (forward, binding, flush) == (False, None, None)
    assert controller.mode == "agent"
    assert controller._agent_stage == "model"
    launcher.assert_not_called()


def test_enter_launches_cca_with_model_and_effort(tmp_path):
    """Verify Notes launch behavior with explicit startup instructions.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "agent"
    # CLI stage: cc, cca, gk, cla → pick cca.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # Model stage: opus 1m, fable 1m → pick fable 1m.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # Effort stage: low, medium, high, xhigh → pick medium.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    launcher.assert_called_once_with(
        ["cca", "-fable", "-m", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    assert controller.mode == "view"
    print(None)


def test_alt_enter_grok_prompts_for_composer_or_grok_models(tmp_path):
    """Verify Notes launch behavior with explicit startup instructions.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # CLI stage → Grok (third row) opens Composer, Grok 4.7, 4.6, and 4.5.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._agent_stage == "model"
    assert [value for _label, value in controller._agent_options()] == [
        "-comp",
        "-grok",
        "-grok46",
        "-grok45",
    ]
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    launcher.assert_called_once_with(["ga", "-comp", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY)
    assert controller.mode == "view"
    print(None)


def test_enter_with_pathless_project_opens_project_picker(tmp_path):
    controller, overlay, store, launcher, _root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))  # no repo path tagged
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "agent"
    assert controller._agent_stage == "project"
    # Pathless send must not promote before a repo is tagged.
    assert store.read_newest_first() == ["ship it"]
    assert controller.in_progress_store.read_newest_first() == []
    launcher.assert_not_called()


def test_agent_menu_esc_steps_back_through_stages(tmp_path):
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cca → model
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())  # back to cli
    assert controller.mode == "agent"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())  # leave flow
    assert controller.mode == "view"
    launcher.assert_not_called()


def _ca_effort_labels(tmp_path, model_flag):
    """Drive a ca note to the effort stage for a given model and return labels."""
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cli
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    models = [flag for _label, flag in controller._agent_options()]
    idx = models.index(model_flag)
    for _ in range(idx):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # model → effort
    return [label for label, _flag in controller._agent_options()]


def test_ca_effort_menu_matches_per_model_reasoning_levels(tmp_path, tmp_path_factory):
    """Effort rows mirror each model's catalog, including Sol's max ceiling."""
    assert _ca_effort_labels(tmp_path_factory.mktemp("astra"), "-gpt-6-astra") == [
        "low", "medium", "high", "xhigh", "max", "ultra",
    ]
    assert _ca_effort_labels(tmp_path_factory.mktemp("sol"), "-gpt-6.1-sol") == [
        "low", "medium", "high", "xhigh", "max",
    ]
    # GPT-5.5/5.4/5.4-mini expose only the four shared levels.
    for model in ("-gpt-5.5", "-gpt-5.4", "-gpt-5.4-mini", "-gpt-5.3-codex-spark"):
        assert _ca_effort_labels(tmp_path_factory.mktemp(model), model) == [
            "low", "medium", "high", "xhigh",
        ], model


def test_ca_terra_effort_menu_launches_high_reasoning(tmp_path):
    """Select Terra and high effort in Notes and launch the exact Codex flags.

    Parameters: tmp_path - isolated Notes state.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cli
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    model_flags = [flag for _label, flag in controller._agent_options()]
    terra_index = model_flags.index("-gpt-6.1-terra")
    for _ in range(terra_index):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # Terra → effort
    for _ in range(2):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # high → launch

    launcher.assert_called_once_with(
        ["ca", "-gpt-6.1-terra", "-h", "ship it" + STARTUP_SUFFIX],
        str(root / "web"),
        ANY,
    )
    print(None)


def test_alt_enter_ca_offers_max_and_ultra_effort(tmp_path, tmp_path_factory):
    """The ca effort stage exposes the GPT-6-astra max/ultra levels and launches them.

    Parameters: tmp_path - isolated notes directory; tmp_path_factory - test fixture or input.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} tmp_path_factory={tmp_path_factory}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    # Flow: open agent menu (cli) → pick ca (model) → pick gpt-6-astra (effort).
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cli
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # gpt-6-astra → effort
    # Effort rows: low, medium, high, xhigh, max, ultra. max is the 5th row
    # (4 downs from the top); ultra is the 6th row (5 downs).
    for _ in range(4):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # max → launch
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-max", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    launcher.reset_mock()
    # A fresh controller/note (separate scratch dir) exercises ultra: the note
    # from the first launch already moved into the in-progress store, which
    # opens a different flow. Effort rows: low, medium, high, xhigh, max, ultra
    # → 5 downs to reach ultra.
    controller2, _overlay2, store2, launcher2, root2 = _repo_controller(
        tmp_path_factory.mktemp("ultra"), notes=["ship it"]
    )
    project2 = store2.add_project("web", (10, 20, 30))
    store2.set_project_path(project2.id, str(root2 / "web"))
    store2.set_project_at(0, project2.id)
    controller2.open_for_trigger(ecodes.KEY_DOWN)
    controller2.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cli
    controller2.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    controller2.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # gpt-6-astra → effort
    for _ in range(5):
        controller2.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller2.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ultra → launch
    launcher2.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-ultra", "ship it" + STARTUP_SUFFIX], str(root2 / "web"), ANY
    )
    print(None)


def test_alt_enter_cca_offers_max_effort(tmp_path):
    """Verify Notes launch behavior with explicit startup instructions.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cca
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # opus 1m
    # Effort stage now ends with max as the fifth row.
    for _ in range(4):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    launcher.assert_called_once_with(
        ["cca", "-opus", "-max", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    print(None)


def test_backing_out_of_cca_does_not_leak_model_flag_into_ca(tmp_path):
    """Esc from cca's menus then picking cc must launch ca without -opus.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cca → model
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # opus → effort
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())  # back to model
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())  # back to cli
    # Retreating resets the cursor to the top (ca) row; Enter selects it
    # directly. ca now opens a model stage (top row is gpt-6-astra) before the
    # effort stage, so pick the model then the low effort to launch.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # gpt-6-astra → effort
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # low → launch
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-l", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    print(None)


def test_alt_enter_untagged_note_picks_project_first(tmp_path):
    """A note without a project opens the project picker before the CLI menu.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    store.add_project("api", (1, 2, 3))
    web = store.add_project("web", (10, 20, 30))
    store.set_project_path(web.id, str(root / "web"))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # Untagged note: confirm the uncategorized send first.
    assert controller._pending_agent_untagged is not None
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "agent"
    assert controller._agent_stage == "project"
    controller.handle(_event(ecodes.KEY_2), shift_down=set())  # digit picks web
    assert controller._agent_stage == "cli"
    # Grok (third CLI row) then Grok 4.7 (second model) launches in the repo.
    controller.handle(_event(ecodes.KEY_3), shift_down=set())
    assert controller._agent_stage == "model"
    controller.handle(_event(ecodes.KEY_2), shift_down=set())
    launcher.assert_called_once_with(["ga", "-grok", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY)
    # Enter promotes the todo into in-progress; the project pick is saved.
    assert store.read_entries_sorted() == []
    assert controller.in_progress_store.read_entries_sorted()[0].project == web.id
    print(None)


def test_agent_project_picker_opens_repo_picker_for_pathless_project(tmp_path):
    controller, overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    api = store.add_project("api", (1, 2, 3))  # no repo tagged
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # Untagged note: a Shift+Del-style confirmation stands before the picker.
    assert controller._pending_agent_untagged is not None
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # confirm uncategorized send
    assert controller.mode == "agent"
    assert controller._agent_stage == "project"
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # pick api → repo picker
    assert controller.mode == "project_repo"
    assert "repo for api" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # tag api/svc
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    assert store.read_projects()[0].path == str(root / "api" / "svc")
    assert controller.in_progress_store.read_entries_sorted()[0].project == api.id
    launcher.assert_not_called()


def test_agent_project_stage_r_opens_repo_picker(tmp_path):
    controller, overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    store.add_project("api", (1, 2, 3))  # no repo tagged
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # confirm uncategorized send
    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    assert controller.mode == "project_repo"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "agent"
    assert controller._agent_stage == "project"
    launcher.assert_not_called()


def test_alt_enter_esc_from_cli_returns_to_project_picker(tmp_path):
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    web = store.add_project("web", (10, 20, 30))
    store.set_project_path(web.id, str(root / "web"))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # confirm uncategorized send
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # pick web → cli
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "agent"
    assert controller._agent_stage == "project"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    launcher.assert_not_called()


def test_alt_enter_without_any_projects_warns(tmp_path):
    controller, overlay, _store, launcher, _root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    launcher.assert_not_called()
    assert any(
        call[0] == "show" and "No projects" in call[1] for call in overlay.calls
    )


# -- Tags (Shift+G / Ctrl+Shift+G submenu, Alt+digit quick-tag) -------------


def test_shift_g_opens_tag_submenu_with_tooltip(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    assert controller.mode == "tag"
    text = overlay.last_update()
    assert "🏷 tag — task" in text
    assert "no tags yet — press a to add one" in text
    assert "a-add" in text and "alt+↑↓-reorder" in text and "←/esc-back" in text


def test_a_opens_tag_config_and_enter_saves_tag(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    assert controller.mode == "tag_config"
    text = overlay.last_update()
    assert "🏷 new tag" in text
    assert "name:" in text and "R:" in text and "G:" in text and "B:" in text
    assert "← preview" in text
    _type(controller, "hab")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "tag"
    tags = store.read_tags()
    assert [t.name for t in tags] == ["hab"]
    assert "1 hab" in overlay.last_update()


def _configured_controller(tmp_path, harness="ca", model="gpt-6-astra", effort="high", in_progress=False):
    """Controller whose single note already carries a stored agent config.

    The note is tagged with a project whose repo path is set so Enter/Alt+Enter
    send can promote and launch (repo-less notes stay out of In Progress).
    """
    notes = ("ship it",)
    ip = ("ship it",) if in_progress else ()
    controller, overlay, store, launcher, root = _repo_controller(tmp_path, notes=notes, in_progress=ip)
    target_store = controller.in_progress_store if in_progress else store
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    target_store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=True, priority=None,
        agent_harness=harness, agent_model=model, agent_effort=effort,
    )
    # Metadata update can clear project; re-tag after so the repo gate passes.
    target_store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._reload_active_lists()
    return controller, overlay, store, launcher, root, target_store


def test_u_opens_config_menu_for_selected_in_progress_note(tmp_path):
    """u on an in-progress note opens the agent selector in configure mode."""
    controller, overlay, store, _launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str((tmp_path / "projects_root" / "web")))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    assert controller.mode == "agent"
    assert controller._agent_config_store is not None
    text = overlay.last_update()
    assert "configure note" in text
    assert "configure note — pick CLI" in text


def test_u_config_menu_saves_harness_model_effort_to_note(tmp_path):
    """Picking ca + gpt-6-luna + medium writes that config onto the note."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    # CLI stage: top row is ca.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    # Model stage: gpt-6-astra, gpt-6.1-sol, gpt-6-luna … pick gpt-6-luna (third row).
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # gpt-6-luna → effort
    # Effort stage: low, medium … pick medium (second row).
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # medium → save
    launcher.assert_not_called()
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert entry.agent_harness == "ca"
    assert entry.agent_model == "gpt-6-luna"
    assert entry.agent_effort == "medium"
    assert controller.mode == "view"


def test_u_config_menu_prefills_stored_harness_model_effort(tmp_path):
    """Opening the config editor on a configured note resumes its selections."""
    controller, overlay, store, _launcher, _root, _target = _configured_controller(
        tmp_path, harness="cca", model="fable", effort="max", in_progress=True
    )
    # Move cursor onto the in-progress note (it is the only entry).
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    assert controller.mode == "agent"
    # The stored harness is cca (second CLI row) and model/effort are prefilled.
    assert controller._agent_cli == "cca"
    assert controller._agent_model_flag == "-fable"
    assert controller._agent_effort_flag == "-max"


def test_enter_on_configured_in_progress_without_session_is_a_noop(tmp_path):
    """Configured in-progress work does not relaunch without a session link."""
    controller, _overlay, store, launcher, root, _target = _configured_controller(
        tmp_path, harness="ca", model="gpt-6-astra", effort="high", in_progress=True
    )
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    launcher.assert_not_called()
    assert controller.mode == "view"


def test_enter_on_linked_agent_session_opens_its_console_instead_of_relaunching(tmp_path, monkeypatch, session_placement):
    """Enter asks ACC to attach or restore without sending a new prompt.

    Parameters: tmp_path - temporary notes directory; monkeypatch - dependency fixture; session_placement - captured workspace switch and move calls.
    Returns: None.
    """
    print(f'tmp_path={tmp_path} monkeypatch={monkeypatch} session_placement={session_placement}')
    controller, _overlay, _store, launcher, root, _target = _configured_controller(
        tmp_path, harness="ca", model="gpt-6-astra", effort="high", in_progress=True
    )
    controller._session_open_thread_runner = lambda target: target()
    controller.set_agent_session_provider(lambda note_id: "session-42")
    monkeypatch.setattr(controller, "_wait_for_session_window", lambda *_args, **_kwargs: 0)

    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    launcher.assert_called_once_with(
        ["agent-command-center", "sessions", "attach", "session-42"],
        str(root / "web"),
        {"PHRASE_AUTOMATION_WORKSPACE": "6", "_NOTES_SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT": "1"},
    )
    assert controller.mode == "view"
    assert session_placement, "session reopen must place the unassigned window"
    print(None)


def test_enter_on_in_progress_without_agent_session_link_is_a_noop(tmp_path):
    """An absent session link must not start another agent run."""
    controller, _overlay, _store, launcher, _root, _target = _configured_controller(
        tmp_path, harness="ca", model="gpt-6-astra", effort="high", in_progress=True
    )
    controller.set_agent_session_provider(lambda _note_id: None)

    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    launcher.assert_not_called()
    assert controller.mode == "view"


def test_enter_on_configured_todo_promotes_and_instasends(tmp_path):
    """Enter on a configured todo promotes to in progress and launches immediately.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=True, priority=None,
        agent_harness="ca", agent_model="gpt-6-astra", agent_effort="high",
    )
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["ship it"]
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-h", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    assert controller.mode == "view"
    entry = controller.in_progress_store.read_entries_sorted()[0]
    extra_env = launcher.call_args.args[2]
    assert extra_env[PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV] == entry.id
    assert extra_env[PHRASE_AUTOMATION_NOTES_FILE_ENV] == str(
        controller.in_progress_store.path
    )
    print(None)


def test_note_codex_instance_override_is_forwarded_for_ca_launch(tmp_path):
    """A selected CX account is a one-launch env override for the note."""
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=True, priority=None,
        agent_harness="ca", agent_model="gpt-6-astra", agent_effort="high",
    )
    entry = store.read_entries_sorted()[0]
    store.update_agent_codex_instance_by_id(entry.id, 2)
    store.set_project_at(0, project.id)

    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    launch_env = launcher.call_args.args[2]
    assert launch_env[ACC_CODEX_INSTANCE_ENV] == "2"


def test_ca_launch_without_note_override_drops_process_level_override(
    tmp_path, monkeypatch
):
    """An unconfigured note follows ACC's saved default, not app process env."""
    monkeypatch.setenv(ACC_CODEX_INSTANCE_ENV, "3")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=True, priority=None,
        agent_harness="ca", agent_model="gpt-6-astra", agent_effort="high",
    )
    store.set_project_at(0, project.id)

    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert ACC_CODEX_INSTANCE_ENV not in launcher.call_args.args[2]


def test_bare_nordic_dead_key_opens_selected_note_codex_override_picker(
    tmp_path, monkeypatch,
):
    """Open the per-note CX picker using the isolated account registry.

    Parameters: tmp_path - isolated notes directory; monkeypatch - account registry replacement.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")

    def registered_accounts():
        """Provide the independently specified three-account registry.

        Parameters: none.
        Returns: registered account IDs.
        """
        print("parameters=none")
        result = frozenset({1, 2, 3})
        print(result)
        return result

    monkeypatch.setattr("src.notes.codex_accounts.registered_codex_instances", registered_accounts)
    monkeypatch.setattr("src.notes.codex_accounts.restricted_codex_instances", lambda: frozenset())
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    store.update_text_and_metadata_at(
        0,
        "ship it",
        deadline=None,
        notify=True,
        priority=None,
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="high",
    )
    status = tmp_path / "status.json"
    status.write_text(
        json.dumps(
            {
                "clis": {
                    "codex": {
                        "selected": 1,
                        "instances": [
                            {"id": 1, "selected": True, "windows": []},
                            {"id": 2, "windows": []},
                            {"id": 3, "windows": []},
                        ],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    controller._reset_schedule = SimpleNamespace(_status_path=status)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_RIGHTBRACE), shift_down=set())

    assert controller.mode == "codex_instance"
    assert controller._codex_instance_picker["purpose"] == "note_override"
    assert [
        row["id"] for row in controller._codex_instance_picker["rows"]
    ] == [1, 2, 3]
    assert "Codex account override" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_2), shift_down=set())

    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].agent_codex_instance == 2
    plain, _markup = notes_overlay_markup(overlay.last_update())
    row = next(line for line in plain.splitlines() if "ship it" in line)
    assert row.index("CX2") < row.index("GPT-6-ASTRA") < row.index("HIGH")
    print(None)


def test_enter_on_configured_blocked_promotes_and_instasends(tmp_path):
    """Enter on a configured blocked note promotes and launches without a menu.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    root = tmp_path / "projects_root"
    (root / "web" / ".git").mkdir(parents=True)
    controller, _overlay, store = _controller(tmp_path, blocked=["send me"])
    launcher = MagicMock()
    controller.agent_launcher = launcher
    controller.projects_root = str(root)
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    controller.blocked_store.update_text_and_metadata_at(
        0, "send me", deadline=None, notify=True, priority=None,
        agent_harness="ca", agent_model="gpt-6-astra", agent_effort="high",
    )
    controller.blocked_store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.blocked_store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["send me"]
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-h", "send me" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    assert controller.mode == "view"
    entry = controller.in_progress_store.read_entries_sorted()[0]
    extra_env = launcher.call_args.args[2]
    assert extra_env[PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV] == entry.id
    assert extra_env[PHRASE_AUTOMATION_NOTES_FILE_ENV] == str(
        controller.in_progress_store.path
    )
    print(None)


def test_enter_on_todo_without_full_config_opens_agent_menu_after_promotion(tmp_path):
    """Enter on an unconfigured todo still promotes then opens the agent selector."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, notes=["send me"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["send me"]
    assert controller.mode == "agent"
    launcher.assert_not_called()


def test_enter_on_in_progress_without_config_or_session_is_a_noop(tmp_path):
    """An in-progress task without a registry link must not open a new flow."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    launcher.assert_not_called()


def test_oa_and_na_appear_in_agent_cli_menu(tmp_path):
    """The agent CLI menu lists OpenRouter and NVIDIA alongside ca/cca/ga/cla."""
    controller, overlay, store, launcher, _root = _repo_controller(tmp_path, in_progress=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # The config editor reaches the CLI list directly without a project prompt.
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    text = overlay.last_update()
    for label in ("ca — Codex", "cca — Claude Code", "ga — Grok", "cla — Cline",
                  "oa — OpenRouter", "na — NVIDIA", "qa — Local/Qwen",
                  "oca — OpenCode"):
        assert label in text


def test_oa_send_flow_resolves_fixed_model_and_effort_instantly(tmp_path):
    """Picking OpenRouter auto-selects its only model and effort level.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    controller.handle(_event(ecodes.KEY_5), shift_down=set())  # oa — OpenRouter
    launcher.assert_called_once_with(["oa", "-h", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY)
    assert controller.mode == "view"
    print(None)


def test_u_config_menu_saves_oa_fixed_model_and_effort(tmp_path):
    """Picking OpenRouter stores its fixed model and high reasoning level."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    assert controller._agent_stage == "cli"
    controller.handle(_event(ecodes.KEY_5), shift_down=set())  # oa — OpenRouter
    launcher.assert_not_called()
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert entry.agent_harness == "oa"
    assert entry.agent_model == "stealth/ox-alpha"
    assert entry.agent_effort == "high"
    assert controller.mode == "view"


def test_oa_legacy_in_progress_without_session_is_a_noop(tmp_path):
    """Older harness-only OpenRouter tasks also require a linked ACC session."""
    controller, _overlay, store, launcher, root, _target = _configured_controller(
        tmp_path, harness="oa", model=None, effort=None, in_progress=True
    )
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    launcher.assert_not_called()
    assert controller.mode == "view"


def test_enter_on_oa_legacy_todo_promotes_and_uses_fixed_defaults(tmp_path):
    """A harness-only OpenRouter todo inherits hy3/high when it launches.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=True, priority=None,
        agent_harness="oa", agent_model=None, agent_effort=None,
    )
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["ship it"]
    launcher.assert_called_once_with(["oa", "-h", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY)
    assert controller.mode == "view"
    print(None)


def test_note_row_shows_agent_config_badge(tmp_path):
    """A note with a stored config renders a 🤖 harness/model/effort badge."""
    controller, overlay, store, _launcher, _root, target_store = _configured_controller(
        tmp_path, harness="ca", model="gpt-6-astra", effort="xhigh", in_progress=True
    )
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    text = overlay.last_update()
    assert build_agent_config_badge("ca", "gpt-6-astra", "xhigh") in text


def test_note_row_shows_codex_instance_left_of_model(tmp_path):
    """A note override renders CXn MODEL EFFORT in the browse row."""
    controller, overlay, _store, _launcher, _root, target_store = (
        _configured_controller(
            tmp_path,
            harness="ca",
            model="gpt-6-astra",
            effort="xhigh",
            in_progress=True,
        )
    )
    entry = target_store.read_entries_sorted()[0]
    target_store.update_agent_codex_instance_by_id(entry.id, 2)
    controller._reload_active_lists()
    controller.overlay.update(controller._render_view())

    plain, _markup = notes_overlay_markup(overlay.last_update())
    row = next(line for line in plain.splitlines() if "ship it" in line)
    assert row.index("CX2") < row.index("GPT-6-ASTRA") < row.index("XHIGH")


def test_oa_note_row_shows_fixed_model_and_effort(tmp_path):
    """A configured OpenRouter note displays the fixed model and effort."""
    controller, overlay, _store, _launcher, _root, _target = _configured_controller(
        tmp_path, harness="oa", model="stealth/ox-alpha", effort="high", in_progress=True
    )
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert build_agent_config_badge("oa", "stealth/ox-alpha", "high") in overlay.last_update()


def test_oa_legacy_note_row_shows_implicit_model_and_effort(tmp_path):
    """Existing harness-only OpenRouter notes display their fixed defaults."""
    controller, overlay, _store, _launcher, _root, _target = _configured_controller(
        tmp_path, harness="oa", model=None, effort=None, in_progress=True
    )
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert build_agent_config_badge("oa", "stealth/ox-alpha", "high") in overlay.last_update()


def test_oa_fixed_values_are_available_to_agent_filters(tmp_path):
    """The unified browse filters include OpenRouter's fixed metadata."""
    from src.hotkey.notes_mode import NotesModeController

    assert ("Ox Alpha", "stealth/ox-alpha") in NotesModeController._filter_model_choices()
    assert ("high", "high") in NotesModeController._filter_effort_choices()


def test_ga_agent_argv_uses_composer_and_grok_model_flags(tmp_path):
    """A harness-only Grok note launches the Grok 4.7 default.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, _store = _controller(tmp_path, notes=["task"])
    assert controller._build_agent_argv("ga", "-comp", None, "ship it") == [
        "ga", "-comp", "ship it" + STARTUP_SUFFIX
    ]
    assert controller._build_agent_argv(
        "ga",
        controller._agent_model_flag_for("ga", None),
        None,
        "ship it",
    ) == ["ga", "-grok", "ship it" + STARTUP_SUFFIX]
    assert controller._build_agent_argv(
        "ga",
        controller._agent_model_flag_for("ga", "grok-4.7"),
        None,
        "ship it",
    ) == ["ga", "-grok", "ship it" + STARTUP_SUFFIX]
    assert controller._build_agent_argv(
        "ga",
        controller._agent_model_flag_for("ga", "grok-4.6"),
        None,
        "ship it",
    ) == ["ga", "-grok46", "ship it" + STARTUP_SUFFIX]
    assert controller._build_agent_argv(
        "ga",
        controller._agent_model_flag_for("ga", "grok-4.5"),
        None,
        "ship it",
    ) == ["ga", "-grok45", "ship it" + STARTUP_SUFFIX]
    print(None)


def test_note_images_are_forwarded_to_every_agent_harness(tmp_path):
    """Every notes-menu harness receives each cached image before the prompt.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store = _controller(tmp_path, notes=["inspect both images"])
    launcher = MagicMock()
    controller.agent_launcher = launcher
    entry = store.read_entries_sorted()[0]
    image_names = ["a" * 32 + ".png", "b" * 32 + ".jpg"]
    for image_name in image_names:
        assert store.add_image_by_id(entry.id, image_name)
    entry = store.read_entries_sorted()[0]
    expected_paths = [
        str(controller.image_manager.path_for(image_name))
        for image_name in image_names
    ]

    for cli in ("ca", "cca", "ga", "cla", "oa", "na", "qa", "oca"):
        launcher.reset_mock()
        controller._launch_agent_now(
            cli,
            None,
            None,
            "inspect both images carefully",
            str(tmp_path),
            entry=entry,
        )

        argv, _cwd, _env = launcher.call_args.args
        assert argv[0] == cli
        assert argv[-1] == "inspect both images carefully" + STARTUP_SUFFIX
        assert argv[1:-1] == [
            "--image",
            expected_paths[0],
            "--image",
            expected_paths[1],
        ]
    print(None)


def test_u_config_menu_saves_ga_composer_model(tmp_path):
    """Picking Grok then Composer stores the exact model without an effort row."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    controller.handle(_event(ecodes.KEY_3), shift_down=set())  # ga — Grok
    assert controller._agent_stage == "model"
    controller.handle(_event(ecodes.KEY_1), shift_down=set())  # Composer 2.5
    launcher.assert_not_called()
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert entry.agent_harness == "ga"
    assert entry.agent_model == "grok-composer-2.5-fast"
    assert entry.agent_effort is None
    assert controller.mode == "view"


def test_u_config_menu_saves_ga_grok_4_7_model(tmp_path):
    """Picking Grok then Grok 4.7 stores the default xAI model."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    controller.handle(_event(ecodes.KEY_3), shift_down=set())  # ga — Grok
    controller.handle(_event(ecodes.KEY_2), shift_down=set())  # Grok 4.7

    launcher.assert_not_called()
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert entry.agent_harness == "ga"
    assert entry.agent_model == "grok-4.7"
    assert entry.agent_effort is None
    assert controller.mode == "view"


def test_u_config_menu_saves_ga_grok_4_6_model(tmp_path):
    """Picking Grok then Grok 4.6 keeps the previous xAI model selectable."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    controller.handle(_event(ecodes.KEY_3), shift_down=set())  # ga — Grok
    controller.handle(_event(ecodes.KEY_3), shift_down=set())  # Grok 4.6

    launcher.assert_not_called()
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert entry.agent_harness == "ga"
    assert entry.agent_model == "grok-4.6"
    assert entry.agent_effort is None
    assert controller.mode == "view"


def test_u_config_menu_saves_ga_grok_4_5_model(tmp_path):
    """Picking Grok then Grok 4.5 stores the older xAI model."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    controller.handle(_event(ecodes.KEY_3), shift_down=set())  # ga — Grok
    controller.handle(_event(ecodes.KEY_4), shift_down=set())  # Grok 4.5

    launcher.assert_not_called()
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert entry.agent_harness == "ga"
    assert entry.agent_model == "grok-4.5"
    assert entry.agent_effort is None
    assert controller.mode == "view"


def test_ga_legacy_note_row_shows_implicit_model(tmp_path):
    """Harness-only Grok notes display the fixed Grok 4.7 default."""
    controller, overlay, _store, _launcher, _root, _target = _configured_controller(
        tmp_path, harness="ga", model=None, effort=None, in_progress=True
    )
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert build_agent_config_badge(
        "ga", "grok-4.7", None
    ) in overlay.last_update()


def test_compose_agent_badge_resolves_ga_fixed_defaults_like_browse(tmp_path):
    """A harness-only Grok draft shows the same fixed model as the browse row."""
    controller, overlay, _store = _controller(tmp_path, notes=["task"])
    controller.enter_compose()
    controller._compose_agent_harness = "ga"
    controller._compose_agent_model = None
    controller._compose_agent_effort = None
    controller.overlay.update(controller._render_compose())

    expected = build_agent_config_badge("ga", "grok-4.7", None)
    assert expected in overlay.last_update()
    assert "🤖" not in overlay.last_update()


def test_send_flow_after_config_save_launches_with_picked_flags(tmp_path):
    """Verify launch operands and startup instructions remain intact.

    Parameters: tmp_path - isolated test fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["send me"], in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    controller.in_progress_store.set_project_at(0, project.id)
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Configure the in-progress note via u (cursor starts on it) and save.
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # model → effort
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # effort → save
    assert controller.mode == "view"
    # Now Enter on the todo below: promote + agent menu, pick cli/model/effort.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # promote → menu
    assert controller.mode == "agent"
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # model → effort
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # effort → LAUNCH
    launcher.assert_called_once()
    args = launcher.call_args.args[0]
    assert args[0] == "ca"
    assert args[-1] == "send me" + STARTUP_SUFFIX
    assert controller.mode == "view"
    print(None)


def test_agent_config_esc_clears_config_state(tmp_path):
    """Backing out of the config editor drops the per-note edit context."""
    controller, _overlay, store, _launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    assert controller._agent_config_store is not None
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert controller._agent_config_store is None


def test_r_randomizes_tag_color_on_color_field(tmp_path):
    # Tags reuse the project color component verbatim, so r rerolls all three
    # channels the same way (seed determinism mirrors the project test).
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, "hab")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # move to R field
    random.seed(1234)
    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    random.seed(1234)
    expected = tuple(random.randint(0, 255) for _ in range(3))
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_tags()[0].color == expected


def test_alt_arrows_reorder_tags_and_renumber_slots(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "a")
    _add_tag(controller, "b")
    # Selector sits on b (just saved); Alt+Up moves it to slot 1.
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)
    assert [t.name for t in store.read_tags()] == ["b", "a"]
    text = overlay.last_update()
    assert "1 b" in text and "2 a" in text


def test_right_assigns_selected_tag_to_note_and_renders_marker(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert controller.mode == "view"
    tagged = store.read_entries_sorted()[0]
    assert tagged.tags == [store.read_tags()[0].id]
    # The browse row now carries a colored user-named tag token at its tail.
    assert TAG_ROW_MARKER in overlay.last_update()


def test_delete_removes_highlighted_tag_in_tag_menu(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    tag_id = store.read_tags()[0].id
    assert store.read_entries_sorted()[0].tags == [tag_id]
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.mode == "tag"
    assert store.read_entries_sorted()[0].tags == []
    assert store.read_tags() == []


def test_backspace_backs_out_of_tag_menu_and_keeps_assignment(tmp_path):
    """Backspace backs out of the tag submenu without deleting anything.

    It mirrors Left/Esc and every sibling submenu (project, group, repo,
    worktree, agent presets), where Backspace is a non-destructive back. The
    tag definition and the note's existing tag assignment both survive.
    """
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())  # assign to note
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].tags == [store.read_tags()[0].id]
    assert [t.name for t in store.read_tags()] == ["hab"]


def test_delete_removes_highlighted_tag_in_tag_menu_with_tag_filter(tmp_path):
    controller, _, store, ta, tb = _tag_filter_setup(tmp_path)
    # Filter to tb only: beta is the sole visible row (display index 0, store index 1).
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "tags")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> aa
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # aa -> bb
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.mode == "tag"
    entries = {e.text: e for e in store.read_entries_sorted()}
    assert entries["beta"].tags == []
    assert entries["gamma"].tags == [ta.id]
    assert [t.id for t in store.read_tags()] == [ta.id]


def test_tag_marker_survives_overlay_markup_and_colorizes_name(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "hi")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    plain, markup = notes_overlay_markup(overlay.last_update())
    assert TAG_ROW_MARKER not in markup  # stripped into spans
    assert TAG_NAME_TERMINATOR not in markup
    tag = store.read_tags()[0]
    # Tag now sits between the project square and the note text, with no
    # brackets and rendered in cursive (italic) in its own color.
    assert f'<span foreground="#{_color_hex(tag.color)}"><i>hi</i></span>' in markup
    assert "▶ hi task" in plain


def test_shift_digit_quick_tags_selected_note(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "a")
    _add_tag(controller, "b")
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())  # back to view
    controller.handle(_event(ecodes.KEY_2), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].tags == [store.read_tags()[1].id]


def test_shift_digit_toggles_tag_off_when_repressed(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "a")
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].tags == []


def test_tag_filter_applies_from_unified_menu(tmp_path):
    controller, overlay, store, *_ = _tag_filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "tags")
    text = overlay.last_update()
    assert "🔎 filter" in text
    assert "✻ all notes" in text
    assert TAG_ROW_MARKER in text
    assert TAG_NAME_TERMINATOR in text
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> aa
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # aa -> bb
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    # AND-match: only the note carrying the chosen tag remains.
    shown = overlay.last_update()
    assert "beta" in shown
    assert "alpha" not in shown and "gamma" not in shown


def test_tag_filter_is_and_matched_for_two_tags(tmp_path):
    controller, overlay, store, ta, tb = _tag_filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "tags")
    # Space-toggle both tags into the filter: down to aa, space; down to bb, space.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> aa
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # aa -> bb
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    assert controller.mode == "filter"  # picker stays open while toggling
    assert "☑" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    shown = overlay.last_update()
    # No note carries both tags, so the AND filter hides everything.
    assert "alpha" not in shown and "beta" not in shown and "gamma" not in shown


def test_ctrl_shift_g_opens_tag_submenu_from_compose_and_saves_tag(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT, ctrl_down=True)
    assert controller.mode == "tag"
    _add_tag(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert controller.mode == "compose"
    assert TAG_ROW_MARKER in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    saved = store.read_entries_sorted()[0]
    assert saved.text == "hi"
    assert saved.tags == [store.read_tags()[0].id]


def test_ctrl_alt_digit_tags_compose_draft_in_memory(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT, ctrl_down=True)
    _add_tag(controller, "a")
    _add_tag(controller, "b")
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    controller.handle(
        _event(ecodes.KEY_2), shift_down=set(), alt_down=True, ctrl_down=True
    )
    # In-memory compose tag: shows in the draft but not yet persisted.
    assert TAG_ROW_MARKER in overlay.last_update()
    assert store.read_entries_sorted() == []  # nothing saved yet
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    saved = store.read_entries_sorted()[0]
    assert saved.text == "hi"
    assert saved.tags == [store.read_tags()[1].id]


def test_alt_digit_tags_compose_draft_without_ctrl(tmp_path):
    # Alt+digit quick-tags the note being written without requiring Ctrl,
    # mirroring the browse-list Alt+digit quick-tag binding.
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT, ctrl_down=True)
    _add_tag(controller, "a")
    _add_tag(controller, "b")
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    controller.handle(
        _event(ecodes.KEY_2), shift_down=set(), alt_down=True
    )
    assert TAG_ROW_MARKER in overlay.last_update()
    assert store.read_entries_sorted() == []
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    saved = store.read_entries_sorted()[0]
    assert saved.text == "hi"
    assert saved.tags == [store.read_tags()[1].id]


def test_alt_digit_does_not_insert_digit_into_note_text(tmp_path):
    # Alt held with a digit must be swallowed by the tag binding instead of
    # typing the digit into the compose buffer.
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    saved = store.read_entries_sorted()[0]
    # No tag exists for slot 1, so the key is swallowed but types nothing.
    assert saved.text == "hi"
    assert saved.tags == []


def test_compose_saves_tags_from_edited_note(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())  # tag note
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())  # edit note
    _type(controller, " a")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    saved = store.read_entries_sorted()[0]
    assert saved.text == "task a"
    assert saved.tags == [store.read_tags()[0].id]


def test_f2_edits_selected_note(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " updated")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert store.read_entries_sorted()[0].text == "task updated"


def test_plain_e_enters_event_editor(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_E), shift_down=set())

    assert controller.mode == "event"
    assert store.read_entries_sorted()[0].event_date is not None


def test_tag_keys_are_advertised_for_browse_and_compose(tmp_path):
    """Tag/group keys live under ORGANIZING; only S stays in the hint line."""
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "s-filter" in overlay.last_update()
    _assert_help_documents("Shift+G", "tags menu", "Ctrl+G", "groups menu")
    assert "g-filter" not in overlay.last_update()
    assert "alt+s-tag filter" not in overlay.last_update()
    controller.open_for_trigger(ecodes.KEY_LEFT)
    assert "Ctrl+Shift+G tag" in overlay.last_update()
    assert "Alt+1-0 tag slot" in overlay.last_update()


def _color_hex(color):
    """Return the 6-digit hex the renderer uses for a (r,g,b) tuple."""
    return "%02x%02x%02x" % color


def _tag_filter_setup(tmp_path):
    """Three notes with two tags; gamma→ta, beta→tb, alpha untagged."""
    controller, overlay, store = _controller(
        tmp_path, notes=["alpha", "beta", "gamma"]
    )
    ta = store.add_tag("aa", (10, 20, 30))
    tb = store.add_tag("bb", (40, 50, 60))
    # read_entries_sorted is newest-first: gamma(0), beta(1), alpha(2).
    store.set_tags_at(0, [ta.id])
    store.set_tags_at(1, [tb.id])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    return controller, overlay, store, ta, tb


# -- Event date editor (E) ---------------------------------------------------


def test_e_enters_event_editor_and_writes_immediately(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["conf call"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "event"
    assert store.read_entries_sorted()[0].event_date is not None
    assert "←/→ field" in overlay.last_update()

    # Alt+↑ adjusts the highlighted (hour) field.
    first_hour = store.read_entries_sorted()[0].event_date_datetime().hour
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)
    assert controller.mode == "event"
    assert store.read_entries_sorted()[0].event_date_datetime().hour != first_hour

    # Enter finishes event editing.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    assert "event date" not in overlay.last_update().lower()


def test_e_clears_event_date_with_delete(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["one-off"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert store.read_entries_sorted()[0].event_date is not None

    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert store.read_entries_sorted()[0].event_date is None
    assert controller.mode == "view"


def test_plain_v_does_not_open_event_editor(tmp_path):
    """Plain V is reserved for vibe mode; it must not open the event editor.

    Event editing is owned by E, and V toggles vibe mode (projects submenu),
    so a bare V in the notes list must leave the browse mode intact rather
    than switching into the event editor.
    """
    controller, _, store = _controller(tmp_path, notes=["one-off"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_V), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].event_date is None


def test_ctrl_e_removes_event_and_notify_before_from_plain_list(tmp_path):
    """Ctrl+E clears an event and its event-only notification offset."""
    controller, overlay, store = _controller(tmp_path, notes=["meeting"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    store.update_notify_before_at(0, "01:00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_E), shift_down=set(), ctrl_down=True)

    saved = store.read_entries_sorted()[0]
    assert saved.event_date is None
    assert saved.notify_before is None
    assert controller.mode == "view"
    assert "📅" not in overlay.last_update()


def test_ctrl_e_is_noop_for_non_event_notes(tmp_path):
    """Ctrl+E only removes events and does not launch VS Code otherwise."""
    controller, _, _ = _controller(tmp_path, notes=["plain note"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._external_edit_selected = MagicMock(return_value=(False, None, None))

    controller.handle(_event(ecodes.KEY_E), shift_down=set(), ctrl_down=True)

    controller._external_edit_selected.assert_not_called()


def test_ctrl_shift_e_opens_external_edit_for_non_event_notes(tmp_path):
    """Ctrl+Shift+E is the external-editor shortcut for ordinary notes."""
    controller, _, _ = _controller(tmp_path, notes=["plain note"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._external_edit_selected = MagicMock(return_value=(False, None, None))

    controller.handle(
        _event(ecodes.KEY_E),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )

    controller._external_edit_selected.assert_called_once_with(False)


def test_y_enters_schedule_editor_and_writes_immediately(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert controller.mode == "schedule"
    # Adding a schedule relocates the note into the Scheduled tab immediately.
    assert store.read_entries_sorted() == []
    saved = controller.scheduled_store.read_entries_sorted()[0]
    assert saved.schedule_duration_value() == timedelta(hours=1)
    # A newly added schedule starts counting immediately (not frozen).
    assert saved.schedule_started_at is not None
    assert "←/→ field" in overlay.last_update()
    assert "▶ [01]:00:00" in overlay.last_update()

    # Alt+↑ adjusts the highlighted (hour) field by one hour.
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)
    assert controller.mode == "schedule"
    assert controller.scheduled_store.read_entries_sorted()[
        0
    ].schedule_duration_value() == timedelta(hours=2)

    # Enter finishes schedule editing.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    assert "←/→ field" not in overlay.last_update()


def test_y_ctrl_y_toggles_schedule_off_from_view(tmp_path):
    """Plain Y toggles the schedule on; Ctrl+Y removes it from the plain list."""
    controller, overlay, store = _controller(tmp_path, notes=["remind me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Plain Y adds a schedule (starts at 01:00:00), opens the editor, and
    # relocates the note into the Scheduled tab.
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    scheduled = controller.scheduled_store.read_entries_sorted()
    assert scheduled[0].schedule_duration_value() is not None
    assert controller.mode == "schedule"
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"

    # Ctrl+Y (from the plain list) clears the schedule and returns the note
    # to the todo list.
    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)
    assert controller.scheduled_store.read_entries_sorted() == []
    assert store.read_entries_sorted()[0].schedule_duration_value() is None
    assert controller.mode == "view"


def test_y_ctrl_y_clears_schedule_from_inline_editor(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["tick"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert (
        controller.scheduled_store.read_entries_sorted()[0].schedule_duration_value()
        is not None
    )
    assert controller.mode == "schedule"

    # Ctrl+Y inside the inline editor clears the schedule, exits it, and
    # returns the note to the todo list.
    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)
    assert controller.scheduled_store.read_entries_sorted() == []
    assert store.read_entries_sorted()[0].schedule_duration_value() is None
    assert controller.mode == "view"


def test_y_delete_clears_schedule_and_exits_editor(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["one-off"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert (
        controller.scheduled_store.read_entries_sorted()[0].schedule_duration_value()
        is not None
    )

    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.scheduled_store.read_entries_sorted() == []
    assert store.read_entries_sorted()[0].schedule_duration_value() is None
    assert controller.mode == "view"


def test_y_alt_left_right_cycles_schedule_field(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["loop"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert controller.mode == "schedule"
    assert controller._schedule_field == 0

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set(), alt_down=True)
    assert controller._schedule_field == 1
    # Alt+↑ on the minute field (index 1) advances the schedule by 60 seconds.
    start = controller.scheduled_store.read_entries_sorted()[0].schedule_duration_value()
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)
    end = controller.scheduled_store.read_entries_sorted()[0].schedule_duration_value()
    assert end != start
    assert (end - start).total_seconds() == 60
    # A third RIGHT wraps back to the second field (index 2).
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set(), alt_down=True)
    assert controller._schedule_field == 2


def test_y_plain_arrows_adjust_schedule_without_moving_selection(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["second", "first"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert controller.mode == "schedule"
    start = controller.cursor
    before = controller._schedule_value

    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())

    assert controller.mode == "schedule"
    assert controller.cursor == start
    assert controller._schedule_value < before
    assert "←/→ field" in overlay.last_update()


def test_y_edits_existing_schedule(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["existing"])
    store.update_schedule_at(0, "03:04:05")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_Y), shift_down=set())

    assert controller._schedule_value == timedelta(hours=3, minutes=4, seconds=5)
    # The stored schedule is preserved, not reset to 01:00:00.
    assert store.read_entries_sorted()[0].schedule_duration_value() == timedelta(
        hours=3, minutes=4, seconds=5
    )


def test_y_schedule_row_brackets_active_field_while_editing(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["countdown"])
    store.update_schedule_at(0, "02:30:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set(), alt_down=True)
    rendered = overlay.last_update()
    assert "02:[30]:00" in rendered  # active minute field bracketed
    assert "⏳ schedule" in rendered


def test_y_hold_alt_arrow_adjusts_schedule_repeatedly(tmp_path):
    """Holding Alt+↑ must keep adjusting the schedule field across repeats.

    Before this fix Alt+↑/↓ was single-fire in the inline schedule editor, so a
    held key adjusted the value exactly once and the user had to tap the arrow
    once per step, unlike the deadline/event editors.
    """
    controller, _, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert controller.mode == "schedule"
    # Stay on the hour field so the change is a clean +1 hour per repeat.
    assert controller._schedule_field == 0
    start = controller.scheduled_store.read_entries_sorted()[0].schedule_duration_value()

    for _ in range(5):
        controller.handle(
            _event(ecodes.KEY_UP, value=2), shift_down=set(), alt_down=True
        )
    end = controller.scheduled_store.read_entries_sorted()[0].schedule_duration_value()
    # Five repeated Alt+Up steps must advance the hour field by five hours.
    assert end != start
    assert (end - start).total_seconds() == 5 * 3600


def test_y_hold_alt_left_right_cycles_schedule_field_repeatedly(tmp_path):
    """Holding Alt+→ must keep cycling the active schedule field across repeats."""
    controller, _, _ = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert controller.mode == "schedule"
    assert controller._schedule_field == 0
    # Two repeats on the three-field cycle land on the second field (field 2).
    for _ in range(2):
        controller.handle(
            _event(ecodes.KEY_RIGHT, value=2), shift_down=set(), alt_down=True
        )
    assert controller._schedule_field == 2
    # A third repeat wraps back to the first field (field 0).
    controller.handle(
        _event(ecodes.KEY_RIGHT, value=2), shift_down=set(), alt_down=True
    )
    assert controller._schedule_field == 0




def test_ctrl_y_removes_schedule_from_plain_list(tmp_path):
    """Ctrl+Y removes a configured schedule straight from the browse list."""
    controller, overlay, store = _controller(tmp_path, notes=["remind me"])
    store.update_schedule_at(0, "01:00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert store.read_entries_sorted()[0].schedule_duration_value() is not None
    assert controller.mode == "view"

    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)
    assert store.read_entries_sorted()[0].schedule_duration_value() is None
    assert controller.mode == "view"
    # The Sch: marker disappears from the rendered row.
    assert "Sch:" not in overlay.last_update()


def test_ctrl_t_removes_deadline_from_plain_list(tmp_path):
    """Ctrl+T removes a configured deadline straight from the browse list."""
    controller, overlay, store = _controller(tmp_path, notes=["due soon"])
    store.update_deadline_at(0, "2030-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert store.read_entries_sorted()[0].deadline is not None
    assert controller.mode == "view"

    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    assert store.read_entries_sorted()[0].deadline is None
    assert controller.mode == "view"


def test_ctrl_t_removes_notify_before_from_plain_list_for_events(tmp_path):
    """Ctrl+T on an event note removes its notify-before offset, not its date."""
    controller, _, store = _controller(tmp_path, notes=["meeting"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    store.update_notify_before_at(0, "01:00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert store.read_entries_sorted()[0].event_date is not None
    assert store.read_entries_sorted()[0].notify_before is not None

    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    # notify-before cleared, event date preserved
    assert store.read_entries_sorted()[0].notify_before is None
    assert store.read_entries_sorted()[0].event_date is not None
    assert controller.mode == "view"


def test_ctrl_t_is_distinct_from_plain_t_which_opens_editor(tmp_path):
    """Ctrl+T removes; plain T (no Ctrl) opens the inline editor."""
    controller, overlay, store = _controller(tmp_path, notes=["untimed"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # Plain T opens the deadline editor (no time yet -> creates a deadline).
    controller.handle(_event(ecodes.KEY_T), shift_down=set())
    assert controller.mode == "deadline"
    assert store.read_entries_sorted()[0].deadline is not None
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"

    # Ctrl+T then removes that deadline straight from the list.
    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].deadline is None


def test_event_row_shows_calendar_prefix_in_list(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["launch"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    event = store.read_entries_sorted()[0].event_date_datetime().astimezone()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    rendered = overlay.last_update()
    assert "📅" in rendered
    assert event.strftime("%H:%M") in rendered
    assert "launch" in rendered


def test_event_row_shows_notify_before_and_event_date(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["phase"])
    store.update_event_date_at(0, "2030-05-10T00:00:00+00:00")
    store.update_notify_before_at(0, "01:30:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    rendered = overlay.last_update()
    assert "📅" in rendered
    assert "🔔 01:30:00" in rendered
    assert "phase" in rendered


def test_t_on_event_enters_notify_before_editor(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["gig"])
    store.update_event_date_at(0, "2030-05-10T00:00:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_T), shift_down=set())
    assert controller.mode == "notify_before"
    assert store.read_entries_sorted()[0].notify_before == "01:00:00"
    assert store.read_entries_sorted()[0].deadline is None
    assert "←/→ field" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].notify_before != "01:00:00"
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"


def test_notify_before_minute_field_steps_by_five(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["gig"])
    store.update_event_date_at(0, "2030-05-10T00:00:00+00:00")
    store.update_notify_before_at(0, "01:00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_T), shift_down=set())
    # Move focus from the hour field onto the minute field.
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set(), alt_down=True)

    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].notify_before == "01:05:00"
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].notify_before == "01:10:00"
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].notify_before == "01:05:00"


def test_notify_before_hour_and_second_fields_keep_single_steps(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["gig"])
    store.update_event_date_at(0, "2030-05-10T00:00:00+00:00")
    store.update_notify_before_at(0, "01:00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_T), shift_down=set())

    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].notify_before == "02:00:00"

    # Two Alt+→ presses move focus hour -> minute -> second.
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].notify_before == "02:00:01"


@pytest.mark.parametrize(
    ("minutes", "amount", "expected"),
    [
        (0, 1, 5),
        (0, -1, 55),
        (55, 1, 0),
        (7, 1, 10),  # off-grid values snap in the direction of travel
        (7, -1, 5),
        (10, -1, 5),
        (10, 2, 20),
        (12, 0, 12),
    ],
)
def test_adjust_notify_before_duration_minute_grid(minutes, amount, expected):
    value = timedelta(hours=1, minutes=minutes, seconds=30)
    adjusted = NotesModeController._adjust_notify_before_duration(
        value, "minute", amount
    )
    assert adjusted == timedelta(hours=1, minutes=expected, seconds=30)


def test_notify_before_inline_hint_documents_minute_step(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["gig"])
    store.update_event_date_at(0, "2030-05-10T00:00:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_T), shift_down=set())

    assert f"{NOTIFY_BEFORE_MINUTE_STEP}-min steps" in overlay.last_update()


def test_compose_notify_before_minute_field_steps_by_five(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    assert controller._notify_before_value == timedelta(hours=1)

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())

    assert controller._notify_before_value == timedelta(hours=1, minutes=5)


def test_n_toggles_bell_on_event_with_notify_before(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["show"])
    store.update_event_date_at(0, "2030-05-10T00:00:00+00:00")
    store.update_notify_before_at(0, "00:30:00")
    dismissed = MagicMock()
    store.subscribe_notification_dismissed(dismissed)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    note_id = store.read_entries_sorted()[0].id
    assert "🔔" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_N), shift_down=set())

    assert store.read_entries_sorted()[0].notify is False
    assert "🔕" in overlay.last_update()
    dismissed.assert_called_once_with(note_id)


# -- Calendar view (C) -------------------------------------------------------


def test_c_opens_calendar_with_events(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b"])
    store.update_event_date_at(0, "2030-07-15T00:00:00+00:00")  # "b" (newest) -> July 15
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    assert controller.mode == "calendar"
    rendered = overlay.last_update()
    assert "📅" in rendered
    assert "July" in rendered or "2030" in rendered
    assert "•15" in rendered
    assert "b" in rendered


def test_c_opens_empty_calendar(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["plain"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    assert controller.mode == "calendar"
    rendered = overlay.last_update()
    assert "no events yet" in rendered


def test_calendar_left_right_move_months(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["ev"])
    store.update_event_date_at(0, "2030-03-10T00:00:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    assert "March" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert "April" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert "March" in overlay.last_update()


def test_calendar_c_closes_back_to_list(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["x"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    assert controller.mode == "calendar"

    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    assert controller.mode == "view"


def test_c_opens_calendar_from_empty_list(tmp_path):
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    assert controller.mode == "calendar"
    assert "no events yet" in overlay.last_update()


# -- Compose event date (Ctrl+V) --------------------------------------------


def test_compose_ctrl_v_adds_event_date(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)

    assert controller.mode == "compose"
    assert controller._event_value is not None
    assert controller._compose_time_focus == "event"
    assert controller._date_editor_popup["kind"] == "event"
    assert "📅" in overlay.last_update()
    assert "Alt+" not in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    entry = store.read_entries_sorted()[0]
    assert entry.event_date is not None
    assert entry.is_event() is True


def test_compose_ctrl_v_plain_arrows_adjust_event_hour(tmp_path):
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    initial_hour = controller._event_value.hour

    controller.handle(_event(ecodes.KEY_UP), shift_down=set())

    assert controller._event_value.hour != initial_hour
    assert "[" in overlay.last_update()


def test_compose_ctrl_t_adds_notify_before_when_event_set(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)

    assert controller._notify_before_value is not None
    assert controller._deadline_value is None
    assert "🔔" in overlay.last_update().splitlines()[0]
    hint = overlay.last_update().splitlines()[-1]
    assert "clear notify-before" in hint
    assert "↑/↓" in hint
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    entry = store.read_entries_sorted()[0]
    assert entry.notify_before == "01:00:00"
    assert entry.deadline is None


# -- In Progress / Todo workflow --------------------------------------------


def test_active_view_renders_in_progress_above_todo(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("todo task")
    in_progress_store = NotesStore(path=path, collection="in_progress_notes")
    in_progress_store.add("active task", priority="high")
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=overlay,
        in_progress_store=in_progress_store,
        done_store=NotesStore(path=path, collection="done_notes", max_entries=200),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    rendered = overlay.last_update()
    ip_pos = rendered.find("In Progress")
    todo_pos = rendered.find("Todo")
    assert ip_pos != -1 and todo_pos != -1
    assert ip_pos < todo_pos
    assert "▶ active task" in rendered
    assert "  todo task" in rendered
    assert PRIORITY_ROW_MARKERS["high"] in rendered


def test_right_on_todo_moves_to_in_progress(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["start me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["start me"]
    assert "▶ start me" in overlay.last_update()
    assert overlay.last_update().find("In Progress") < overlay.last_update().find("Todo")


def test_alt_enter_on_todo_moves_to_in_progress(tmp_path):
    controller, overlay, store, _launcher, root = _repo_controller(
        tmp_path, notes=["send me"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["send me"]
    # Agent menu is open; the note is still listed under In Progress after promote.
    assert controller.mode == "agent"
    assert controller.in_progress_store.read_newest_first() == ["send me"]


def test_right_on_todo_shows_yellow_workflow_notification(tmp_path):
    notifier = _workflow_notifier()
    controller, _overlay, store = _controller(
        tmp_path, notes=["start me"], workflow_notifier=notifier
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    toast_overlay = notifier.overlay
    assert ("set_color", f"rgba({IN_PROGRESS_RGB[0]}, {IN_PROGRESS_RGB[1]}, {IN_PROGRESS_RGB[2]}, 0.94)") in toast_overlay.calls
    assert ("set_position", CORNER) in toast_overlay.calls
    assert ("update", "start me") in toast_overlay.calls
    assert store.read_newest_first() == []


def test_alt_enter_on_todo_shows_yellow_workflow_notification(tmp_path):
    """Enter-send on a repo-tagged todo promotes and fires the IP toast."""
    notifier = _workflow_notifier()
    controller, _overlay, store = _controller(
        tmp_path, notes=["send me"], workflow_notifier=notifier
    )
    project = store.add_project("web", (10, 20, 30))
    repo = tmp_path / "projects_root" / "web"
    (repo / ".git").mkdir(parents=True)
    store.set_project_path(project.id, str(repo))
    store.set_project_at(0, project.id)
    controller.projects_root = str(tmp_path / "projects_root")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    toast_overlay = notifier.overlay
    assert ("update", "send me") in toast_overlay.calls
    assert ("set_position", CORNER) in toast_overlay.calls
    assert store.read_newest_first() == []


def test_right_on_in_progress_shows_green_workflow_notification_with_progress(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    project = store.add_project("Ship", color=(40, 80, 120))
    assert project is not None
    store.add("todo left", project=project.id)
    in_progress_store = NotesStore(path=path, collection="in_progress_notes")
    in_progress_store.add("finish me", project=project.id)
    notifier = _workflow_notifier()
    controller = NotesModeController(
        store=store,
        translator=MagicMock(),
        overlay=RecordingOverlay(),
        in_progress_store=in_progress_store,
        done_store=NotesStore(path=path, collection="done_notes", max_entries=200),
        workflow_notifier=notifier,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    completion = store.project_completion()[project.id]
    gauge = format_progress_bar(completion.percent)
    assert len(gauge) == 8
    toast_overlay = notifier.overlay
    update_text = next(call[1] for call in toast_overlay.calls if call[0] == "update")
    assert "finish me" in update_text
    assert f"{gauge} {completion.percent}% {completion.done}/{completion.total}" in update_text
    assert ("set_color", f"rgba({DONE_RGB[0]}, {DONE_RGB[1]}, {DONE_RGB[2]}, 0.94)") in toast_overlay.calls
    assert ("set_position", CORNER) in toast_overlay.calls


def test_f_on_todo_shows_green_workflow_notification_with_progress(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    project = store.add_project("Ship", color=(40, 80, 120))
    assert project is not None
    store.add("close it", project=project.id)
    notifier = _workflow_notifier()
    controller = NotesModeController(
        store=store,
        translator=MagicMock(),
        overlay=RecordingOverlay(),
        in_progress_store=NotesStore(path=path, collection="in_progress_notes"),
        done_store=NotesStore(path=path, collection="done_notes", max_entries=200),
        workflow_notifier=notifier,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(TODO_DONE_KEYCODE), shift_down=set())
    completion = store.project_completion()[project.id]
    gauge = format_progress_bar(completion.percent)
    assert len(gauge) == 8
    update_text = next(
        call[1] for call in notifier.overlay.calls if call[0] == "update"
    )
    assert "close it" in update_text
    assert f"{gauge} {completion.percent}% {completion.done}/{completion.total}" in update_text


def test_left_on_in_progress_opens_compose_without_demoting(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["waiting"], in_progress=["active"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert controller.mode == "compose"
    assert controller.in_progress_store.read_newest_first() == ["active"]
    assert store.read_newest_first() == ["waiting"]
    assert overlay.last_update().startswith("📝")


def test_shift_left_on_in_progress_demotes_to_todo(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["waiting"], in_progress=["active"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=_SHIFT)
    assert controller.in_progress_store.read_newest_first() == []
    assert store.read_newest_first() == ["active", "waiting"]
    assert "▶ active" in overlay.last_update()
    assert "Todo" in overlay.last_update()


def test_active_view_renders_three_blocks_in_progress_todo_blocked(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("todo task")
    in_progress_store = NotesStore(path=path, collection="in_progress_notes")
    in_progress_store.add("active task", priority="high")
    blocked_store = NotesStore(path=path, collection="blocked_notes")
    blocked_store.add("stuck task", priority="medium")
    overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=MagicMock(),
        overlay=overlay,
        in_progress_store=in_progress_store,
        blocked_store=blocked_store,
        done_store=NotesStore(path=path, collection="done_notes", max_entries=200),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    rendered = overlay.last_update()
    ip_pos = rendered.find("In Progress")
    todo_pos = rendered.find("Todo")
    blocked_pos = rendered.find("Blocked")
    assert ip_pos != -1 and todo_pos != -1 and blocked_pos != -1
    assert ip_pos < todo_pos < blocked_pos
    assert "▶ active task" in rendered
    assert "  todo task" in rendered
    assert "stuck task" in rendered
    assert PRIORITY_ROW_MARKERS["high"] in rendered


def test_b_on_todo_moves_to_blocked(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["start me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down=set())
    assert store.read_newest_first() == []
    assert controller.blocked_store.read_newest_first() == ["start me"]
    assert "Blocked" in overlay.last_update()
    assert "start me" in overlay.last_update()


def test_b_on_blocked_moves_back_to_todo(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["stay here"], blocked=["wait on api"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_B), shift_down=set())
    assert controller.blocked_store.read_newest_first() == []
    assert {entry.text for entry in store.read_entries_sorted()} == {
        "stay here",
        "wait on api",
    }
    # The cursor stays on the blocked row slot, not on the note that moved to todo.
    assert _selected_line(overlay.last_update()) == "▶ stay here"


def test_b_on_blocked_keeps_cursor_on_next_blocked_row(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, blocked=["keep blocked", "unblock me"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    while _selected_line(overlay.last_update()) != "▶ unblock me":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_B), shift_down=set())
    assert controller._cursor_section() == "blocked"
    assert _selected_line(overlay.last_update()) == "▶ keep blocked"


def _completion_gauge_in_overlay(overlay) -> str | None:
    """Return the first ``NN% done/total`` gauge substring from the overlay."""
    import re

    text = overlay.last_update()
    match = re.search(r"\d+% \d+/\d+", text)
    return match.group(0) if match else None


def test_completion_footer_stable_across_block_and_unblock(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task a"])
    alpha = store.add_project("alpha", (10, 20, 30))
    store.set_project_at(0, alpha.id)
    controller.done_store.add("task done", project=alpha.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    gauge_before = _completion_gauge_in_overlay(overlay)
    assert gauge_before == "50% 1/2"

    controller.handle(_event(ecodes.KEY_B), shift_down=set())
    assert _completion_gauge_in_overlay(overlay) == gauge_before

    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_B), shift_down=set())
    assert _completion_gauge_in_overlay(overlay) == gauge_before


def test_completion_footer_stable_across_shift_left_unblock(tmp_path):
    controller, overlay, store = _controller(tmp_path, blocked=["blocked task"])
    alpha = store.add_project("alpha", (10, 20, 30))
    controller.blocked_store.set_project_at(0, alpha.id)
    controller.done_store.add("task done", project=alpha.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    gauge_before = _completion_gauge_in_overlay(overlay)
    assert gauge_before == "50% 1/2"

    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=_SHIFT)
    assert _completion_gauge_in_overlay(overlay) == gauge_before


def test_completion_footer_stable_when_in_progress_blocked_via_b(tmp_path):
    controller, overlay, store = _controller(tmp_path, in_progress=["active task"])
    alpha = store.add_project("alpha", (10, 20, 30))
    controller.in_progress_store.set_project_at(0, alpha.id)
    controller.done_store.add("task done", project=alpha.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    gauge_before = _completion_gauge_in_overlay(overlay)
    assert gauge_before == "50% 1/2"

    controller.handle(_event(ecodes.KEY_B), shift_down=set())
    assert _completion_gauge_in_overlay(overlay) == gauge_before


def test_completion_footer_stable_when_blocked_promoted_to_in_progress(tmp_path):
    controller, overlay, store = _controller(tmp_path, blocked=["blocked task"])
    alpha = store.add_project("alpha", (10, 20, 30))
    controller.blocked_store.set_project_at(0, alpha.id)
    controller.done_store.add("task done", project=alpha.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    gauge_before = _completion_gauge_in_overlay(overlay)
    assert gauge_before == "50% 1/2"

    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert _completion_gauge_in_overlay(overlay) == gauge_before


def test_b_on_in_progress_moves_to_blocked(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["waiting"], in_progress=["active"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down=set())
    assert controller.in_progress_store.read_newest_first() == []
    assert controller.blocked_store.read_newest_first() == ["active"]
    assert store.read_newest_first() == ["waiting"]
    assert _selected_line(overlay.last_update()) == "▶ waiting"


def test_b_without_blocked_store_demotes_to_todo(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["waiting"], in_progress=["active"], with_blocked_store=False
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "in_progress":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_B), shift_down=set())
    # No blocked store: note stays in todo (current_notes), in-progress cleared.
    assert controller.in_progress_store.read_newest_first() == []
    assert store.read_newest_first() == ["active", "waiting"]


def test_right_on_blocked_promotes_to_in_progress(tmp_path):
    """The Blocked tab shares the todo tab's Right key: it promotes to in progress."""
    controller, overlay, store = _controller(tmp_path, blocked=["stuck"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert controller.blocked_store.read_newest_first() == []
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["stuck"]
    assert "In Progress" in overlay.last_update()


def test_f_on_blocked_marks_done(tmp_path):
    """The Blocked tab shares the todo tab's f key: it marks the task done."""
    controller, overlay, store = _controller(tmp_path, blocked=["stuck"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(TODO_DONE_KEYCODE), shift_down=set())
    assert controller.blocked_store.read_newest_first() == []
    assert controller.done_store.read_newest_first() == ["stuck"]


def test_left_on_blocked_opens_compose_without_unblocking(tmp_path):
    controller, overlay, store = _controller(tmp_path, blocked=["stuck"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert controller.mode == "compose"
    assert controller.blocked_store.read_newest_first() == ["stuck"]
    assert store.read_newest_first() == []
    assert overlay.last_update().startswith("📝")


def test_shift_left_on_blocked_returns_to_todo(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["stay here"], blocked=["stuck"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=_SHIFT)
    assert controller.blocked_store.read_newest_first() == []
    assert {entry.text for entry in store.read_entries_sorted()} == {
        "stay here",
        "stuck",
    }
    assert _selected_line(overlay.last_update()) == "▶ stay here"


def test_alt_enter_on_blocked_promotes_to_in_progress_then_agent(tmp_path):
    """Alt+Enter on the Blocked tab acts like the todo tab: promote then agent."""
    controller, overlay, store = _controller(tmp_path, blocked=["send me"])
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    # Tag the blocked note with the repo project so the agent flow can open.
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # assign + return to list
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.blocked_store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["send me"]
    assert controller.mode == "agent"


def test_compose_ctrl_v_toggles_event_date_off(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    assert controller._event_value is not None
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    assert controller._event_value is None
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_entries_sorted()[0].event_date is None

# -- Ctrl+C copy to clipboard ----------------------------------------------

class _ClipboardManagerSpy:
    """Clipboard double recording the last written text."""

    def __init__(self):
        self.written = None
        self.calls = []

    def write_text(self, text):
        self.calls.append(text)
        self.written = text
        return True

    def read_text(self):
        return None


class CopyRecordingOverlay(RecordingOverlay):
    """Recording overlay that implements present_corner_toast for copy toasts."""

    def set_position(self, position):
        self.calls.append(("set_position", position))

    def present_corner_toast(self, text, *, corner="top-right", color=None):
        if color:
            self.calls.append(("set_color", color))
        self.set_position(corner)
        self.calls.append(("toast", text))


def _wait_for_copy(clipboard, timeout=1.0):
    """Block until the offloaded copy worker writes the clipboard."""
    import time
    deadline = time.time() + timeout
    while clipboard.written is None and time.time() < deadline:
        time.sleep(0.01)
    return clipboard.written


def _copy_notifier():
    return NotesCopyNotifier(CopyRecordingOverlay(), hide_seconds=0.2)


def test_ctrl_c_copies_every_marked_note(tmp_path):
    """Ctrl+C with a multi-selection copies the whole selection as one block."""
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path, notes=["a", "b", "c"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark b
    controller.handle(_event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True)
    # Same top-to-bottom, blank-line-joined format as a multi-note paste.
    assert _wait_for_copy(clipboard) == "c\n\nb"
    # Copying consumes nothing: the notes and the selection both survive.
    assert store.read_newest_first() == ["c", "b", "a"]
    assert controller._marked_ids == {
        entry.id for entry in store.read_entries_sorted() if entry.text in ("b", "c")
    }


def test_ctrl_d_duplicates_every_marked_note(tmp_path):
    """Ctrl+D with a multi-selection clones each marked note once."""
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark b
    controller.handle(_event(ecodes.KEY_D, 1), shift_down=set(), ctrl_down=True)
    texts = store.read_newest_first()
    assert sorted(texts) == ["a", "b", "b", "c", "c"]
    # The unmarked note is untouched and the list stays open.
    assert texts.count("a") == 1
    assert controller.active is True


def test_ctrl_d_multi_duplicate_toast_reports_the_count(tmp_path):
    notifier = _copy_notifier()
    controller, overlay, store = _controller(
        tmp_path, notes=["a", "b", "c"], copy_notifier=notifier
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_D, 1), shift_down=set(), ctrl_down=True)
    notifier.wait_for_dismiss()
    toast = next(call[1] for call in notifier.overlay.calls if call[0] == "toast")
    assert "2 notes duplicated" in toast


def test_alt_digit_tag_slot_converges_across_marked_notes(tmp_path):
    """Alt+1 with a multi-selection tags every marked note, not just the cursor."""
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c", "d"])
    _add_tags(store, "release")
    tag_id = store.read_tags()[0].id
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "d" (newest)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark d
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c

    # Cursor now rests on "b"; the tag lands on it and on the marked notes.
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), alt_down=True)

    tagged = {
        entry.text: list(entry.tags) for entry in store.read_entries_sorted()
    }
    assert tagged["b"] == [tag_id]
    assert tagged["c"] == [tag_id] and tagged["d"] == [tag_id]
    # The note outside both the cursor row and the selection is untouched.
    assert tagged["a"] == []


def test_alt_digit_tag_slot_untags_every_marked_note(tmp_path):
    """A second Alt+1 removes the tag from the whole selection, not one row."""
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    _add_tags(store, "release")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark b
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), alt_down=True)
    assert all(entry.tags for entry in store.read_entries_sorted())

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), alt_down=True)

    assert all(entry.tags == [] for entry in store.read_entries_sorted())


def test_alt_dot_effort_nudge_converges_across_marked_notes(tmp_path):
    """Alt+. raises the reasoning effort of every marked note to the cursor's."""
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c", "d"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "d" (newest)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark d
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c

    # Two raises on the cursor row ("b"): blank -> low -> medium.
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)

    efforts = {
        entry.text: entry.agent_effort for entry in store.read_entries_sorted()
    }
    # Marked notes are set to the cursor's rung rather than stepping alone.
    assert efforts["b"] == "medium"
    assert efforts["c"] == "medium" and efforts["d"] == "medium"
    assert efforts["a"] is None


def test_alt_l_model_cycle_converges_across_marked_notes(tmp_path):
    """Alt+L copies the cursor's harness/model/effort onto every marked note."""
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c", "d"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "d" (newest)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark d
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c

    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)

    by_text = {entry.text: entry for entry in store.read_entries_sorted()}
    cursor = by_text["b"]
    assert cursor.agent_model is not None
    for text in ("c", "d"):
        assert by_text[text].agent_harness == cursor.agent_harness
        assert by_text[text].agent_model == cursor.agent_model
        assert by_text[text].agent_effort == cursor.agent_effort
    # The note outside the selection stays unconfigured.
    assert by_text["a"].agent_model is None


def test_ctrl_c_copies_selected_note_to_clipboard(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path, notes=["first", "second"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)  # newest ("second") selected
    controller.handle(
        _event(ecodes.KEY_LEFTCTRL, 1), shift_down=set(), ctrl_down=True
    )
    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    controller.handle(
        _event(ecodes.KEY_LEFTCTRL, 0), shift_down=set(), ctrl_down=False
    )
    assert _wait_for_copy(clipboard) == "second"


def test_ctrl_c_does_not_remove_note(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path, notes=["first", "second"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    # The copy must not mutate the notes storage.
    assert _wait_for_copy(clipboard) == "second"
    assert store.read_newest_first() == ["second", "first"]
    assert controller.active is True


def test_ctrl_c_shows_confirmation_toast(tmp_path):
    clipboard = _ClipboardManagerSpy()
    notifier = _copy_notifier()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["ship the release"],
        clipboard_manager=clipboard,
        copy_notifier=notifier,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    notifier.wait_for_dismiss()
    toast = next(
        call[1] for call in notifier.overlay.calls if call[0] == "toast"
    )
    assert "Copied to clipboard" in toast
    assert "ship the release" in toast


def test_shift_c_confirms_cursor_ready_prompt_copy_without_mutating_note(tmp_path):
    """Shift+C asks first, then copies a /goal prompt and keeps Notes open."""
    clipboard = _ClipboardManagerSpy()
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["ship the release"],
        clipboard_manager=clipboard,
        confirm_overlay=confirm,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(
        _event(ecodes.KEY_C, 1),
        shift_down={ecodes.KEY_LEFTSHIFT},
    )

    assert clipboard.calls == []
    assert controller._pending_prompt_copy is not None
    assert "enter-confirm" in confirm.last_update()

    controller.handle(_event(ecodes.KEY_ENTER, 1), shift_down=set())

    assert _wait_for_copy(clipboard) == "/goal ship the release"
    assert controller._pending_prompt_copy is None
    assert controller.active is True
    assert store.read_newest_first() == ["ship the release"]


@pytest.mark.parametrize("linked,ok", [(True, True), (True, False), (False, False)])
def test_shift_c_exports_linked_handoff_after_confirmation(tmp_path, monkeypatch, linked, ok):
    """A running note exports its session context, never the original note text."""
    from types import SimpleNamespace
    from src.hotkey import notes_mode_clipboard as clipboard_module

    clipboard = _ClipboardManagerSpy()
    controller, _, _ = _controller(
        tmp_path, notes=[], in_progress=["finish parser with quoted 'args'"],
        clipboard_manager=clipboard, confirm_overlay=RecordingOverlay(),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller.in_progress_store.read_entries_sorted()[0]
    before = controller.in_progress_store.path.read_bytes()
    controller.set_agent_session_provider(lambda note_id: "acc-source" if linked else None)
    workers = []
    controller._handoff_thread_runner = workers.append
    calls = []
    notifications = []
    controller.copy_notifier = SimpleNamespace(
        show_copy=lambda text, **kwargs: notifications.append(kwargs["success"]),
    )
    monkeypatch.setattr(
        clipboard_module, "invoke_acc_transfer",
        lambda argv: calls.append(argv) or SimpleNamespace(ok=ok, detail="failed"),
    )
    controller.handle(_event(ecodes.KEY_C, 1), shift_down=_SHIFT)
    assert calls == []
    assert workers == []
    controller.handle(_event(ecodes.KEY_ENTER, 1), shift_down=set())
    assert calls == []  # No subprocess work on the evdev thread.
    assert len(workers) == 1
    workers[0]()
    if linked:
        assert len(calls) == 1
        argv = calls[0]
        assert argv[:2] == ["agent-command-center", "transfer"]
        assert argv[argv.index("--source-session") + 1] == "acc-source"
        assert argv[argv.index("--note-text") + 1] == entry.text
        assert "--copy" in argv
        assert "--dry-run" not in argv
    else:
        assert calls == []
    assert clipboard.calls == []  # No fallback to the incomplete original prompt.
    assert notifications == ([] if ok else [False])  # ACC owns the success toast.
    assert controller.active is True
    assert controller.in_progress_store.path.read_bytes() == before


def test_shift_c_escape_cancels_cursor_ready_prompt_copy(tmp_path):
    """Esc cancels Shift+C without touching the clipboard or note store."""
    clipboard = _ClipboardManagerSpy()
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["keep this note"],
        clipboard_manager=clipboard,
        confirm_overlay=confirm,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_C, 1), shift_down={ecodes.KEY_LEFTSHIFT})

    controller.handle(_event(ecodes.KEY_ESC, 1), shift_down=set())

    assert clipboard.calls == []
    assert controller._pending_prompt_copy is None
    assert controller.active is True
    assert store.read_newest_first() == ["keep this note"]


def test_ctrl_alt_c_copies_and_marks_todo_note_cannot_one_agent(tmp_path):
    clipboard = _ClipboardManagerSpy()
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["paste me into cursor"],
        clipboard_manager=clipboard,
        confirm_overlay=confirm,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True, alt_down=True
    )

    assert _wait_for_copy(clipboard) == "paste me into cursor"
    entries = store.read_entries_sorted()
    # The note stays a single todo entry -- nothing is duplicated.
    assert [entry.text for entry in entries] == ["paste me into cursor"]
    assert entries[0].cannot_one_agent is True
    body = confirm.last_update()
    assert "copied" in body and "todo" in body
    assert "\U0001F916\U0001F6D1" in body  # robot + stop mark


def test_ctrl_alt_c_moves_in_progress_note_back_into_todo_queue(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path,
        in_progress=["hand this to cursor"],
        clipboard_manager=clipboard,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True, alt_down=True
    )

    assert _wait_for_copy(clipboard) == "hand this to cursor"
    assert controller.in_progress_store.read_newest_first() == []
    todo = store.read_entries_sorted()
    assert [entry.text for entry in todo] == ["hand this to cursor"]
    assert todo[0].cannot_one_agent is True


def test_ctrl_alt_c_queues_a_copy_from_the_done_view(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path, done=["already finished"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME, 1), shift_down=set())  # done view

    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True, alt_down=True
    )

    assert _wait_for_copy(clipboard) == "already finished"
    todo = store.read_entries_sorted()
    assert [entry.text for entry in todo] == ["already finished"]
    assert todo[0].cannot_one_agent is True
    # The archived note is untouched -- history is never consumed by a copy.
    assert controller.done_store.read_newest_first() == ["already finished"]


def test_ctrl_alt_c_leaves_plain_ctrl_c_copy_untouched(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path, notes=["plain copy"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True)

    assert _wait_for_copy(clipboard) == "plain copy"
    assert store.read_entries_sorted()[0].cannot_one_agent is False


def test_ctrl_c_is_silent_noop_without_clipboard(tmp_path):
    # Without a clipboard helper the key is swallowed but nothing is written.
    controller, overlay, store = _controller(
        tmp_path, notes=["only"], clipboard_manager=None
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    assert (forward, binding, flush) == (False, None, None)
    assert controller.active is True


def test_ctrl_c_works_in_used_history_view(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path,
        history=["archived task"],
        with_done_store=False,
        clipboard_manager=clipboard,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)  # active list
    controller.handle(_event(ecodes.KEY_HOME, 1), shift_down=set())  # used-notes view
    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    assert _wait_for_copy(clipboard) == "archived task"


def test_ctrl_c_works_in_done_view(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path, done=["done task"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)  # active list
    controller.handle(_event(ecodes.KEY_HOME, 1), shift_down=set())  # done view
    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    assert _wait_for_copy(clipboard) == "done task"


def test_ctrl_c_copies_full_multiline_note(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path, notes=["line one line two line three"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    # The full stored text (all lines) is copied, not just the first line.
    assert _wait_for_copy(clipboard) == "line one line two line three"


def test_ctrl_c_toast_reports_failure(tmp_path):
    class _FailingClipboard:
        def write_text(self, text):
            return False

    notifier = _copy_notifier()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["won't copy"],
        clipboard_manager=_FailingClipboard(),
        copy_notifier=notifier,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True
    )
    notifier.wait_for_dismiss()
    toast = next(
        call[1] for call in notifier.overlay.calls if call[0] == "toast"
    )
    assert "Copy failed" in toast


def test_ctrl_d_duplicates_selected_note_in_active_list(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["first", "second"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)  # newest ("second") selected
    controller.handle(
        _event(ecodes.KEY_D, 1), shift_down=set(), ctrl_down=True
    )
    # The clone keeps the list open and sits alongside the original.
    assert store.read_newest_first() == ["second", "second", "first"]
    assert controller.active is True


def test_ctrl_d_duplicates_into_daily_view(tmp_path):
    # Daily-view rows live in the active stash; duplicating there adds a clone
    # back into the daily list rather than the used/done history.
    controller, overlay, store = _controller(tmp_path, notes=[])
    # Flag a note daily through the store, then open the list and enter the
    # daily view with the bare-D toggle before duplicating.
    store.add("morning standup", daily=True)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_D, 1), shift_down=set())  # toggle to daily view
    assert controller.list_kind == "daily"
    controller.handle(_event(ecodes.KEY_D, 1), shift_down=set(), ctrl_down=True)
    daily = [e for e in store.read_entries_sorted() if e.daily]
    assert len(daily) == 2
    assert all(e.text == "morning standup" for e in daily)


def test_ctrl_d_is_noop_in_used_history_view(tmp_path):
    # The used/done history is read-only for duplication: the key is swallowed
    # and no note is cloned.
    controller, overlay, store = _controller(
        tmp_path, history=["archived task"], with_done_store=False
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)  # active list
    controller.handle(_event(ecodes.KEY_HOME, 1), shift_down=set())  # used-notes view
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_D, 1), shift_down=set(), ctrl_down=True
    )
    assert (forward, binding, flush) == (False, None, None)
    assert store.read_newest_first() == []


def test_ctrl_d_shows_duplicate_toast(tmp_path):
    notifier = _copy_notifier()
    controller, overlay, store = _controller(
        tmp_path, notes=["ship the release"], copy_notifier=notifier
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_D, 1), shift_down=set(), ctrl_down=True
    )
    notifier.wait_for_dismiss()
    toast = next(
        call[1] for call in notifier.overlay.calls if call[0] == "toast"
    )
    assert "Duplicated note" in toast
    assert "ship the release" in toast


def test_compose_ctrl_shift_d_flags_daily(tmp_path):
    # The daily flag moved from bare Ctrl+D to Ctrl+Shift+D so Ctrl+D can
    # duplicate in the browse list; verify the compose badge now toggles on
    # Ctrl+Shift+D.
    controller, overlay, store = _controller(tmp_path, notes=[])
    controller.open_for_trigger(ecodes.KEY_LEFT)  # enter compose
    controller.handle(
        _event(ecodes.KEY_D, 1), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True
    )
    assert "[DAILY]" in overlay.last_update()


def test_compose_ctrl_d_is_noop_not_literal_d(tmp_path):
    # Bare Ctrl+D must not type "d" into the editor (which would also trigger
    # the line editor's delete-forward); it is a silent swallow.
    controller, overlay, store = _controller(tmp_path, notes=[])
    controller.open_for_trigger(ecodes.KEY_LEFT)  # enter compose
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_D, 1), shift_down=set(), ctrl_down=True
    )
    assert (forward, binding, flush) == (False, None, None)
    # No literal "d" was inserted into the editor buffer (the buffer stays
    # empty; the only "d" on screen now is the updated hint legend).
    assert controller._editor.buffer == ""


# -- Autorepeat: block data-changing keys, allow navigation -----------------


def test_autorepeat_right_on_todo_promotes_without_repeat_done(tmp_path):
    """Held Right after promote must not keep marking notes done."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["task"]
    assert controller.done_store.read_newest_first() == []
    for _ in range(5):
        controller.handle(_event(ecodes.KEY_RIGHT, value=2), shift_down=set())
    assert controller.in_progress_store.read_newest_first() == ["task"]
    assert controller.done_store.read_newest_first() == []


def _wait_browse_move_cooldown(controller) -> None:
    """Advance past the collection-move cooldown so a fresh press can fire."""
    # Use the shipped constant so tests track policy changes.
    time.sleep(controller._BROWSE_MOVE_COOLDOWN_S + 0.02)


def _full_release_browse_move(controller, code: int, *, shift_down=None) -> None:
    """Release until unmatched press depth is cleared (multi-device needs two)."""
    shift = set() if shift_down is None else shift_down
    # Two value-0 events cover single-device and dual-interface holds.
    controller.handle(_event(code, value=0), shift_down=shift)
    controller.handle(_event(code, value=0), shift_down=shift)


def test_held_right_on_in_progress_marks_only_one_done_until_release(tmp_path):
    """Duplicate press/repeat events in one Right hold must complete one task."""
    controller, _, _ = _controller(
        tmp_path, in_progress=["first", "second", "third"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.logger = MagicMock()

    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT, value=2), shift_down=set())

    assert len(controller.done_store.read_entries_sorted()) == 1
    assert len(controller.in_progress_store.read_entries_sorted()) == 2
    controller.logger.info.assert_called_once_with(
        "notes_mode.py:browse_move_hold_suppressed",
        code=ecodes.KEY_RIGHT,
        list_kind="active",
    )

    # The Right latch must not disable the existing held-arrow navigation path.
    assert controller.cursor == 0
    controller.handle(_event(ecodes.KEY_DOWN, value=2), shift_down=set())
    assert controller.cursor == 1

    _full_release_browse_move(controller, ecodes.KEY_RIGHT)
    _wait_browse_move_cooldown(controller)
    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    assert len(controller.done_store.read_entries_sorted()) == 2
    assert len(controller.in_progress_store.read_entries_sorted()) == 1


def test_dual_device_right_hold_marks_only_one_done(tmp_path):
    """Unmatched press depth survives one interface releasing while another holds.

    Multi-interface keyboards (e.g. Keychron) deliver the same physical key on
    two grabbed devices. A boolean latch cleared on the first value-0 would
    re-arm after the cooldown and complete another task while the second
    interface is still mid-hold; depth keeps the latch armed until both
    releases arrive.
    """
    controller, _, _ = _controller(
        tmp_path, in_progress=["first", "second", "third", "fourth"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # Both device interfaces press, then one releases early mid-hold.
    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT, value=2), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT, value=0), shift_down=set())
    # Past cooldown alone must not re-arm while unmatched depth remains.
    _wait_browse_move_cooldown(controller)
    controller.handle(_event(ecodes.KEY_RIGHT, value=2), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT, value=2), shift_down=set())

    assert len(controller.done_store.read_entries_sorted()) == 1
    assert len(controller.in_progress_store.read_entries_sorted()) == 3

    # Second interface fully releases; quiet then one intentional press.
    controller.handle(_event(ecodes.KEY_RIGHT, value=0), shift_down=set())
    _wait_browse_move_cooldown(controller)
    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    assert len(controller.done_store.read_entries_sorted()) == 2
    assert len(controller.in_progress_store.read_entries_sorted()) == 2


def test_dual_device_early_release_past_cooldown_still_single_fire(tmp_path):
    """Regression: early value-0 + wait past cooldown + value-1 must not multi-fire.

    Demonstrates the hole where a short cooldown alone re-armed after one
    interface released while the physical key was still held on another.
    """
    controller, _, _ = _controller(
        tmp_path, in_progress=["first", "second", "third", "fourth"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    # One interface releases; depth stays positive for the other.
    controller.handle(_event(ecodes.KEY_RIGHT, value=0), shift_down=set())
    assert len(controller.done_store.read_entries_sorted()) == 1

    # Quiet longer than the cooldown (no value-1 in the cool window).
    _wait_browse_move_cooldown(controller)
    # Optional value-2 spam (other interface still generating autorepeat).
    for _ in range(3):
        controller.handle(_event(ecodes.KEY_RIGHT, value=2), shift_down=set())
    # Press-shaped event after cool must still be suppressed.
    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    assert len(controller.done_store.read_entries_sorted()) == 1
    assert len(controller.in_progress_store.read_entries_sorted()) == 3

    # True full release of remaining depth, then intentional new press.
    controller.handle(_event(ecodes.KEY_RIGHT, value=0), shift_down=set())
    _wait_browse_move_cooldown(controller)
    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    assert len(controller.done_store.read_entries_sorted()) == 2


def test_synthetic_press_release_repeat_marks_only_one_done(tmp_path):
    """Stacks that repeat as value-1/0 cycles must still complete only one task."""
    controller, _, _ = _controller(
        tmp_path, in_progress=["first", "second", "third"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    for _ in range(5):
        controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
        controller.handle(_event(ecodes.KEY_RIGHT, value=0), shift_down=set())

    assert len(controller.done_store.read_entries_sorted()) == 1
    assert len(controller.in_progress_store.read_entries_sorted()) == 2


def test_held_f_on_todo_marks_only_one_done_until_release(tmp_path):
    """Held ``f`` (mark-done) must not multi-complete todo rows during one hold."""
    controller, _, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(TODO_DONE_KEYCODE, value=1), shift_down=set())
    controller.handle(_event(TODO_DONE_KEYCODE, value=1), shift_down=set())
    controller.handle(_event(TODO_DONE_KEYCODE, value=2), shift_down=set())

    assert len(controller.done_store.read_entries_sorted()) == 1
    assert len(store.read_newest_first()) == 2

    _full_release_browse_move(controller, TODO_DONE_KEYCODE)
    _wait_browse_move_cooldown(controller)
    controller.handle(_event(TODO_DONE_KEYCODE, value=1), shift_down=set())
    assert len(controller.done_store.read_entries_sorted()) == 2
    assert len(store.read_newest_first()) == 1


def test_held_b_toggles_only_one_note_until_release(tmp_path):
    """Held ``b`` must move at most one note into blocked per physical hold."""
    controller, _, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_B, value=1), shift_down=set())
    controller.handle(_event(ecodes.KEY_B, value=1), shift_down=set())
    controller.handle(_event(ecodes.KEY_B, value=2), shift_down=set())

    assert len(controller.blocked_store.read_entries_sorted()) == 1
    assert len(store.read_newest_first()) == 2

    _full_release_browse_move(controller, ecodes.KEY_B)
    _wait_browse_move_cooldown(controller)
    controller.handle(_event(ecodes.KEY_B, value=1), shift_down=set())
    assert len(controller.blocked_store.read_entries_sorted()) == 2
    assert len(store.read_newest_first()) == 1


def test_held_shift_left_demotes_only_one_until_release(tmp_path):
    """Held Shift+Left must demote at most one in-progress note per hold."""
    controller, _, store = _controller(
        tmp_path, in_progress=["first", "second", "third"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    shift = {ecodes.KEY_LEFTSHIFT}

    controller.handle(_event(ecodes.KEY_LEFT, value=1), shift_down=shift)
    controller.handle(_event(ecodes.KEY_LEFT, value=1), shift_down=shift)
    controller.handle(_event(ecodes.KEY_LEFT, value=2), shift_down=shift)

    assert len(controller.in_progress_store.read_entries_sorted()) == 2
    assert len(store.read_newest_first()) == 1

    _full_release_browse_move(controller, ecodes.KEY_LEFT, shift_down=shift)
    _wait_browse_move_cooldown(controller)
    controller.handle(_event(ecodes.KEY_LEFT, value=1), shift_down=shift)
    assert len(controller.in_progress_store.read_entries_sorted()) == 1
    assert len(store.read_newest_first()) == 2


def test_browse_move_latch_resets_when_list_reopens(tmp_path):
    """A latch armed by a lost release must not outlive a browse reopen.

    A collection-move press that hands the session off to another controller
    (Right opening the code reviewer) or closes the overlay delivers its key
    release to the next controller, so notes mode never sees value-0 and the
    single-fire latch stays armed. Reopening the list must re-arm collection
    moves instead of suppressing every later press as hold spam.
    """
    controller, _, _ = _controller(
        tmp_path, in_progress=["first", "second", "third"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.logger = MagicMock()

    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    assert len(controller.done_store.read_entries_sorted()) == 1

    # The release is consumed by the handed-off controller; the list later
    # reopens with the latch still holding KEY_RIGHT and depth stuck at 1.
    controller.enter_view(from_top=True, paginated=False)
    _wait_browse_move_cooldown(controller)

    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    assert len(controller.done_store.read_entries_sorted()) == 2
    assert not any(
        call.args and call.args[0] == "notes_mode.py:browse_move_hold_suppressed"
        for call in controller.logger.info.call_args_list
    )


def test_autorepeat_enter_in_agent_menu_advances_once(tmp_path):
    """Held Enter in the agent selector must not march through every stage."""
    controller, _, store, launcher, root = _repo_controller(tmp_path, notes=["ship it"])
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    for _ in range(5):
        controller.handle(_event(ecodes.KEY_ENTER, value=2), shift_down=set())
    assert controller._agent_stage == "cli"
    launcher.assert_not_called()


def test_autorepeat_ctrl_enter_paste_binding_fires_once(tmp_path):
    """Held Ctrl+Enter must not emit multiple paste bindings."""
    controller, _, _ = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    bindings = []
    for repeat in range(5):
        _, binding, _ = controller.handle(
            _event(ecodes.KEY_ENTER, value=1 if repeat == 0 else 2),
            shift_down=set(),
            ctrl_down=True,
        )
        if binding is not None:
            bindings.append(binding)
    assert len(bindings) == 1
    assert bindings[0].action == "paste_command"


def test_autorepeat_up_down_moves_browse_cursor(tmp_path):
    """Held ↑/↓ must still move the browse cursor across repeats."""
    controller, _, _ = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.cursor == 0
    for _ in range(2):
        controller.handle(_event(ecodes.KEY_DOWN, value=2), shift_down=set())
    assert controller.cursor == 2


def test_autorepeat_filter_up_down_moves_cursor(tmp_path):
    """Held ↑/↓ in the unified S filter menu must move _filter_cursor."""
    controller, _, *_ = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    assert controller.mode == "filter"
    assert controller._filter_cursor == 0
    for _ in range(2):
        controller.handle(_event(ecodes.KEY_DOWN, value=2), shift_down=set())
    assert controller._filter_cursor == 2


def test_autorepeat_sweep_priority_with_held_up_down(tmp_path):
    """Armed priority sweep must still replicate onto neighbors on held ↑/↓."""
    controller, _, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    assert store.read_entries_sorted()[0].priority == "high"
    for _ in range(2):
        controller.handle(_event(ecodes.KEY_DOWN, value=2), shift_down=set())
    for entry in store.read_entries_sorted():
        assert entry.priority == "high"


def test_autorepeat_sweep_key_does_not_retoggle(tmp_path):
    """The armed sweep key's own autorepeat must not re-toggle the first note."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    assert store.read_entries_sorted()[0].priority == "high"
    for _ in range(5):
        controller.handle(_event(ecodes.KEY_H, value=2), shift_down=set())
    assert store.read_entries_sorted()[0].priority == "high"


def test_autorepeat_compose_enter_saves_once(tmp_path):
    """Held Enter in compose must not save duplicate notes."""
    controller, _, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    for repeat in range(5):
        controller.handle(
            _event(ecodes.KEY_ENTER, value=1 if repeat == 0 else 2),
            shift_down=set(),
        )
    assert store.read_newest_first() == ["hi"]
    assert controller.mode == "view"


def test_autorepeat_compose_typing_repeats(tmp_path):
    """Held typing keys in compose must still insert characters."""
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    for _ in range(3):
        controller.handle(_event(ecodes.KEY_H, value=2), shift_down=set())
    assert controller._editor.buffer == "hhhh"


def test_autorepeat_compose_alt_up_adjusts_deadline_repeatedly(tmp_path):
    """Holding Alt+↑ in compose must keep adjusting the deadline field.

    Before this fix Alt+↑/↓ was single-fire inside the compose editor's time
    block, so a held key adjusted the value only once and the user had to tap
    the arrow once per step.
    """
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    initial_deadline = controller._deadline_value
    initial_caret = controller._editor.cursor

    for _ in range(5):
        controller.handle(
            _event(ecodes.KEY_UP, value=2), shift_down=set(), alt_down=True
        )
    # Five repeated Alt+Up steps advance the hour field by five hours.
    assert controller._deadline_value != initial_deadline
    hours = (controller._deadline_value - initial_deadline).total_seconds() / 3600
    assert int(hours) % 24 == 5
    # The text caret must not move while adjusting the time block.
    assert controller._editor.cursor == initial_caret


def test_autorepeat_compose_alt_up_blocked_without_time_block(tmp_path):
    """Held Alt+↑ in compose must not browse-from-compose when no time is shown."""
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    assert controller._compose_time_focus is None
    initial = controller._editor.cursor
    for _ in range(5):
        controller.handle(
            _event(ecodes.KEY_UP, value=2), shift_down=set(), alt_down=True
        )
    # With no time block, Alt+Up must stay single-fire and never browse.
    assert controller._editor.cursor == initial


# -- Chain mode (a: pick up, hover, enter to chain) --------------------------

def _select_note(controller, text):
    """Move the browse cursor onto the note with ``text`` (wraps as needed)."""
    for _ in range(len(controller.notes) + 1):
        entry = controller._entry_at_unified_index(controller.cursor)
        if entry is not None and entry.text == text:
            return
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    raise AssertionError(f"note {text!r} not reachable in the browse list")


def test_a_picks_up_note_and_shows_hover_preview(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["child task", "parent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    rendered = overlay.last_update()
    # The picked row is tagged and the hover row explains the drop target.
    assert "⛓·picked up" in rendered
    assert "(pick a different note to chain after)" in rendered
    assert "esc-cancel" in rendered
    # Nothing is written until Enter.
    assert controller.blocked_store.read_newest_first() == []


def test_chain_hover_preview_follows_cursor(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["child task", "parent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    rendered = overlay.last_update()
    assert "⛓↳ child task" in rendered
    # The preview sits directly under the highlighted parent row.
    lines = rendered.splitlines()
    parent_row = next(i for i, line in enumerate(lines) if "parent task" in line)
    assert "⛓↳ child task" in lines[parent_row + 1]


def test_enter_chains_picked_note_behind_highlighted_parent(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["child task", "parent task"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    blocked = controller.blocked_store.read_entries_sorted()
    assert [entry.text for entry in blocked] == ["child task"]
    parent = next(
        entry for entry in store.read_entries_sorted() if entry.text == "parent task"
    )
    assert blocked[0].blocked_on == parent.id
    assert controller._chain_pick is None
    # The browse list stays open with the parent still selected.
    assert controller.active is True
    selected = controller._entry_at_unified_index(controller.cursor)
    assert selected is not None and selected.id == parent.id


def test_chained_notes_render_as_a_two_column_blocked_table(tmp_path):
    """Waiting tasks are shown as flat rows with their dependency beside them."""
    controller, overlay, _ = _controller(
        tmp_path, notes=["child task", "parent task"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    lines = overlay.last_update().splitlines()
    blocked_header = next(index for index, line in enumerate(lines) if "⛔ Blocked" in line)
    table_header = next(index for index, line in enumerate(lines) if "WAITING TASK" in line)
    child_row = next(index for index, line in enumerate(lines) if "child task" in line)
    assert table_header > blocked_header
    assert "STARTS AFTER" in lines[table_header]
    assert "│" in lines[table_header]
    assert child_row > table_header
    assert "parent task" in lines[child_row]
    assert "│" in lines[child_row]
    assert "⛓↳" not in lines[child_row]


def test_chained_task_still_shows_live_inline_editor(tmp_path):
    """The compact table must keep a selected task's F2 editor visible."""
    controller, overlay, _ = _controller(tmp_path, notes=["child task", "parent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    _select_note(controller, "child task")

    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " more")
    assert "▶⤷ " in overlay.last_update()
    assert "📝 child task more█" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    edited = controller.blocked_store.read_entries_sorted()[0]
    assert edited.text == "child task more"
    assert edited.blocked_on is not None


def test_chained_table_keeps_persisted_agent_summary(tmp_path):
    """A waiting task's saved AI summary remains visible beside its dependency."""
    controller, _, _ = _controller(tmp_path, notes=["child task", "parent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    child = controller.blocked_store.read_entries_sorted()[0]
    controller.blocked_store.update_agent_task_by_id(
        child.id, "🪟Repair parser · phrase_automation · feature/repair-parser"
    )
    controller.set_agent_title_provider(lambda note_id: None)
    controller._reload_active_lists()

    rendered = controller._render_view()
    assert "Repair parser" in rendered
    assert "parent task" in next(line for line in rendered.splitlines() if "Repair parser" in line)


def test_chained_table_keeps_dependency_visible_with_long_task(tmp_path):
    """A long first-column task cannot crowd its dependency off the screen."""
    from src.overlay.notes_display import text_display_width

    controller, _, _ = _controller(
        tmp_path, notes=["🎯" * 80 + " child task", "parent task"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "🎯" * 80 + " child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller._completion_max_line_chars = lambda: 50

    row = next(
        line for line in controller._render_view().splitlines()
        if "│" in line and "parent task" in line
    )
    assert "…" in row.split("│")[0]
    assert row.endswith("parent task")
    assert text_display_width(row) <= 50


def test_down_from_parent_follows_flat_task_sections(tmp_path):
    """Arrow navigation follows the displayed sections after chaining."""
    controller, _, _ = _controller(
        tmp_path, notes=["later task", "parent task", "child task"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    selected = controller._entry_at_unified_index(controller.cursor)
    assert selected is not None and selected.text == "later task"
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    selected = controller._entry_at_unified_index(controller.cursor)
    assert selected is not None and selected.text == "parent task"


def test_esc_cancels_chain_pick_without_saving(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["child task", "parent task"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._chain_pick is None
    assert controller.blocked_store.read_newest_first() == []
    assert sorted(store.read_newest_first()) == ["child task", "parent task"]
    # The overlay stays open in plain browse mode, hover affordances gone.
    assert controller.active is True
    assert "⛓" not in overlay.last_update()


def test_backspace_cancels_chain_pick_without_saving(tmp_path):
    """Cancel a pending chain through the public key handler.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, store = _controller(tmp_path, notes=["child task", "parent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    assert controller._chain_pick is not None
    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    assert controller._chain_pick is None
    assert controller.blocked_store.read_newest_first() == []
    assert sorted(store.read_newest_first()) == ["child task", "parent task"]
    assert controller.active
    print(None)


def test_esc_while_rechaining_child_returns_it_to_todo(tmp_path):
    """Cancelling a picked chained child detaches it from its old parent."""
    controller, _, store = _controller(
        tmp_path, notes=["child task", "parent task"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())

    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.blocked_store.read_newest_first() == []
    assert sorted(store.read_newest_first()) == ["child task", "parent task"]
    selected = controller._entry_at_unified_index(controller.cursor)
    assert selected is not None and selected.text == "child task"


def test_enter_on_picked_note_itself_keeps_hovering(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["only task", "other"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "only task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._chain_pick is not None
    assert controller.blocked_store.read_newest_first() == []


def test_chain_mode_swallows_other_keys(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["child task", "parent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    # Delete/right/b must not archive, promote, or block while hovering.
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    controller.handle(_event(ecodes.KEY_B), shift_down=set())
    assert sorted(store.read_newest_first()) == ["child task", "parent task"]
    assert controller.in_progress_store.read_newest_first() == []
    assert controller.blocked_store.read_newest_first() == []
    assert controller._chain_pick is not None


def test_chains_stack_behind_blocked_parents(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["leaf", "mid", "root"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Chain mid behind root, then leaf behind the (now blocked) mid.
    _select_note(controller, "mid")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "root")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    _select_note(controller, "leaf")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "mid")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    blocked = controller.blocked_store.read_entries_sorted()
    by_text = {entry.text: entry for entry in blocked}
    assert set(by_text) == {"mid", "leaf"}
    root = next(
        entry for entry in store.read_entries_sorted() if entry.text == "root"
    )
    assert by_text["mid"].blocked_on == root.id
    assert by_text["leaf"].blocked_on == by_text["mid"].id
    lines = overlay.last_update().splitlines()
    mid_row = next(line for line in lines if "mid" in line and "root" in line)
    leaf_row = next(line for line in lines if "leaf" in line and "mid" in line)
    assert mid_row.index("root") == leaf_row.rindex("mid")


def test_wheel_moves_hovering_chain_pick(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["child task", "parent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    before = controller.cursor
    controller.handle_wheel("down", shift_down=set())
    assert controller.cursor != before
    assert controller._chain_pick is not None
    assert "⛓↳" in overlay.last_update()


def test_a_is_ignored_in_history_and_daily_views(tmp_path):
    controller, _, _ = _controller(
        tmp_path, notes=["task"], history=["old"], done=["shipped"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    assert controller.list_kind != "active"
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    assert controller._chain_pick is None


def test_help_catalog_advertises_chain_key(tmp_path):
    """A (chain after another note) is documented under TASK FLOW."""
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "a-chain" not in overlay.last_update()
    _assert_help_documents("chain the note after another one")


# -- Temporary Ctrl+F search box --------------------------------------------


def test_ctrl_f_opens_search_box_on_browse_list(tmp_path):
    controller, overlay, _ = _controller(
        tmp_path, notes=["alpha task", "beta task", "gamma task"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    assert decision == (False, None, None)
    assert controller.mode == "search"
    # The search input row is rendered at the bottom of the list.
    text = overlay.last_update()
    assert "🔎" in text
    assert "type to filter" in text


def test_ctrl_f_ignored_in_compose_and_other_modes(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["alpha task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())  # enter compose
    assert controller.mode == "compose"
    decision = controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    # Ctrl+F must not steal the readline back-char in compose.
    assert decision == (False, None, None)
    assert controller.mode == "compose"


def test_search_narrows_current_filter_results(tmp_path):
    controller, overlay, _ = _controller(
        tmp_path, notes=["alpha task", "beta task", "gamma alpha note"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    _type(controller, "alpha")
    # Only the two notes containing "alpha" remain (store order preserved).
    visible = [e.text for e in controller.entries]
    assert visible == ["alpha task", "gamma alpha note"] or set(visible) == {"alpha task", "gamma alpha note"}
    assert "🔎" in overlay.last_update()
    assert "(2 matches)" in overlay.last_update()


def test_search_is_case_and_accent_insensitive(tmp_path):
    controller, _, _ = _controller(
        tmp_path, notes=["Résumé draft", "plain note"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    _type(controller, "resume")
    assert [e.text for e in controller.entries] == ["Résumé draft"]


def test_search_matches_project_name_and_tags(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["untitled note"])
    project = store.add_project("work project", (90, 141, 214))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    _type(controller, "work")
    assert [e.text for e in controller.entries] == ["untitled note"]


def test_search_empty_query_falls_back_to_filter(tmp_path):
    controller, overlay, _ = _controller(
        tmp_path, notes=["alpha task", "beta task"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    _type(controller, "alpha")
    assert len(controller.entries) == 1
    # Backspace the whole query away: the full list comes back.
    for _ in range(5):
        controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    assert len(controller.entries) == 2
    assert controller._search_query == ""


def test_search_backspace_typing_and_caret_motion(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["alpha", "beta"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    _type(controller, "alp")
    assert controller._search_query == "alp"
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())  # caret at index 1
    _type(controller, "x")
    assert controller._search_query == "axlp"  # inserted x after a
    # Delete removes the char after the caret.
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller._search_query == "axp"  # the l after x is removed
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    controller.handle(_event(ecodes.KEY_END), shift_down=set())
    assert controller._search_caret == len(controller._search_query)


def test_esc_with_empty_query_closes_search_box(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["alpha", "beta"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    assert controller.mode == "search"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert controller._search_query == ""


def test_esc_with_query_keeps_search_applied(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["alpha", "beta"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    _type(controller, "alpha")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert controller._search_query == "alpha"
    # The browse list is still narrowed by the applied query.
    assert [e.text for e in controller.entries] == ["alpha"]


def test_search_no_matches_keeps_full_list_chrome(tmp_path):
    """An empty search result keeps the full-size list layout, not a lone box.

    The overlay must not collapse into a tiny window containing only the
    search input row: the section headers, completion footer and hotkey hints
    stay, with the sections simply rendered empty.
    """
    controller, overlay, _ = _controller(tmp_path, notes=["alpha", "beta"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    _type(controller, "zzz")
    assert controller.entries == []
    text = overlay.last_update()
    # Search row still present, with the no-matches status.
    assert "🔎" in text
    assert "(no matches)" in text
    # Full chrome: empty section headers and the usual footer hints remain.
    assert "⚡ In Progress — empty" in text
    assert "📋 Todo — empty" in text
    assert len(text.splitlines()) > 3


def test_ctrl_f_again_toggles_box_closed_when_empty(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["alpha", "beta"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    assert controller.mode == "view"


def test_ctrl_f_again_toggles_box_closed_keeping_query(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["alpha", "beta"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    _type(controller, "alpha")
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    assert controller.mode == "view"
    assert controller._search_query == "alpha"


def test_search_bypasses_browse_filter(tmp_path):
    """Ctrl+F finds every active match even when the S filter hides it."""
    controller, _, store = _controller(
        tmp_path,
        notes=["alpha work", "alpha home", "beta work"],
    )
    pa = store.add_project("work", (90, 141, 214))
    pb = store.add_project("home", (141, 90, 214))
    controller._projects = store.read_projects()
    entries = store.read_entries_sorted()
    store.set_project_at(0, pa.id)
    store.set_project_at(1, pb.id)
    store.set_project_at(2, pa.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Apply a project filter to "work" only (the S browse filter).
    controller._project_filter = {pa.id}
    controller._reload_active_lists()
    assert {e.text for e in controller.entries} == {"alpha work", "beta work"}
    # Ctrl+F searches all active notes, including the hidden home match.
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    _type(controller, "alpha")
    assert {e.text for e in controller.entries} == {"alpha work", "alpha home"}


def test_search_reset_clears_query(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["alpha", "beta"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    _type(controller, "alpha")
    assert controller._search_query
    controller.reset()
    assert controller._search_query == ""
    assert controller.mode == "view"


def test_in_progress_row_places_agent_status_before_task_body(tmp_path):
    """The live status leads the task body when no AI title is available."""
    from datetime import datetime, timedelta, timezone

    from src.agent_monitor.status import AgentRunPhase, AgentRunStatus

    controller, overlay, _ = _controller(
        tmp_path,
        in_progress=["linked task"],
        notes=["todo task"],
    )
    stored = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_text_and_metadata_at(
        0,
        stored.text,
        deadline=None,
        notify=False,
        priority=None,
        schedule_duration="01:00:00",
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller.in_progress_entries[0]

    now = datetime.now(timezone.utc)

    def provider(note_id: str):
        if note_id == entry.id:
            return AgentRunStatus(
                phase=AgentRunPhase.RUNNING,
                last_activity_at=now - timedelta(seconds=12),
                run_started_at=now - timedelta(minutes=12, seconds=34),
            )
        return None

    controller.set_agent_status_provider(provider)
    controller.overlay.update(controller._render_view())
    row = overlay.last_update()
    assert "12:34" in row
    assert "ago" not in row
    assert "RUNNING" not in row
    assert row.index("12:34") < row.index("linked task") < row.index("Sch:")
    assert "🪟" not in row


def test_in_progress_row_live_timer_omits_running_word(tmp_path):
    """A live run with a known start shows the yellow clock, not RUNNING."""
    import re
    from datetime import datetime, timedelta, timezone

    from src.agent_monitor.status import AgentRunPhase, AgentRunStatus

    controller, overlay, _ = _controller(
        tmp_path,
        in_progress=["rename project"],
        notes=["todo task"],
    )
    stored = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_text_and_metadata_at(
        0,
        stored.text,
        deadline=None,
        notify=False,
        priority=None,
        schedule_duration="01:00:00",
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller.in_progress_entries[0]
    now = datetime.now(timezone.utc)
    started = now - timedelta(minutes=12, seconds=34)

    def provider(note_id: str):
        if note_id == entry.id:
            return AgentRunStatus(
                phase=AgentRunPhase.RUNNING,
                last_activity_at=now - timedelta(seconds=12),
                run_started_at=started,
            )
        return None

    controller.set_agent_status_provider(provider)
    controller.overlay.update(controller._render_view())
    row = overlay.last_update()
    assert re.search(r"\d+:\d{2}", row), row
    assert "RUNNING" not in row
    assert "DONE" not in row
    clock = re.search(r"\d+:\d{2}", row).group(0)
    assert "ago" not in row
    assert row.index(clock) < row.index("rename project")


def test_scheduled_task_timer_hides_notes_row_age(tmp_path):
    """A ticking schedule countdown replaces the row's stale edit age."""
    from src.overlay.notes_display import split_age_suffix

    controller, _, _ = _controller(tmp_path)
    controller.scheduled_store.add("scheduled task", schedule_duration="01:00:00")
    notes_path = tmp_path / "notes.json"
    document = json.loads(notes_path.read_text())
    document["scheduled_notes"][0]["edited_at"] = (
        datetime.now(timezone.utc) - timedelta(seconds=59)
    ).isoformat()
    notes_path.write_text(json.dumps(document))

    controller.enter_view(from_top=True, paginated=False)

    row = next(
        line for line in controller._render_view().splitlines()
        if "scheduled task" in line
    )
    assert "Sch:" in row
    assert split_age_suffix(row)[1] == ""


def test_running_agent_timer_hides_age_in_notes_row(tmp_path):
    """A live linked run shows its clock without a competing ``59s ago`` label."""
    import re

    from src.agent_monitor.status import AgentRunPhase, AgentRunStatus
    from src.overlay.notes_display import split_age_suffix

    controller, _, _ = _controller(tmp_path, in_progress=["running task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller.in_progress_entries[0]
    now = datetime.now(timezone.utc)
    controller.set_agent_status_provider(
        lambda note_id: AgentRunStatus(
            phase=AgentRunPhase.RUNNING,
            last_activity_at=now - timedelta(seconds=59),
            run_started_at=now - timedelta(minutes=2),
            task_time_estimate_label="~9m left",
            last_worked_at=now - timedelta(seconds=59),
        )
        if note_id == entry.id else None
    )

    row = next(
        line for line in controller._render_view().splitlines()
        if "running task" in line
    )
    assert re.search(r"\d+:\d{2}", row), row
    assert "~9m left" in row
    assert row.index("~9m left") < row.index("running task")
    assert "59s ago" not in row
    assert split_age_suffix(row)[1] == ""


def test_notes_row_keeps_age_when_no_timer_runs(tmp_path):
    """A task without an active timer still shows its last-edit age."""
    from src.overlay.notes_display import split_age_suffix

    controller, _, _ = _controller(tmp_path, notes=["untimed task"])
    notes_path = tmp_path / "notes.json"
    document = json.loads(notes_path.read_text())
    document["current_notes"][0]["edited_at"] = (
        datetime.now(timezone.utc) - timedelta(minutes=3)
    ).isoformat()
    notes_path.write_text(json.dumps(document))
    controller.open_for_trigger(ecodes.KEY_DOWN)

    row = next(
        line for line in controller._render_view().splitlines()
        if "untimed task" in line
    )
    assert split_age_suffix(row)[1] == "3m"


def test_in_progress_age_resets_from_published_agent_work_without_editing_note(tmp_path):
    """The row age follows ACC work activity while stored text age stays intact."""
    from src.agent_monitor.published_status import statuses_from_published_snapshot
    from src.overlay.notes_display import split_age_suffix

    controller, _, _ = _controller(
        tmp_path, in_progress=["rename project"], notes=["untouched todo"]
    )
    notes_path = tmp_path / "notes.json"
    document = json.loads(notes_path.read_text())
    now = datetime.now(timezone.utc)
    old = (now - timedelta(hours=3, minutes=1)).isoformat()
    for collection in ("in_progress_notes", "current_notes"):
        document[collection][0]["created_at"] = old
        document[collection][0]["edited_at"] = None
    notes_path.write_text(json.dumps(document))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    note_id = controller.in_progress_entries[0].id

    def row_age(text, rendered):
        return next(
            split_age_suffix(line)[1]
            for line in rendered.splitlines()
            if text in line
        )

    assert row_age("rename project", controller._render_view()) == "3h"
    snapshot = {
        "by_note_id": {
            note_id: {
                "phase": "DONE",
                "last_activity_at": (now - timedelta(hours=2)).isoformat(),
                "last_worked_at": now.isoformat(),
            }
        }
    }
    statuses = statuses_from_published_snapshot(snapshot, now=now)
    controller.set_agent_status_provider(statuses.get)
    rendered = controller._render_view()
    assert row_age("rename project", rendered) in {"0s", "1s"}
    assert row_age("untouched todo", rendered) == "3h"
    assert json.loads(notes_path.read_text())["in_progress_notes"][0]["edited_at"] is None


def test_in_progress_row_prefers_live_agent_model_over_saved_model(tmp_path):
    """The notes list shows the model currently reported by the live pane."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    stored = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_text_and_metadata_at(
        0,
        stored.text,
        deadline=None,
        notify=False,
        priority=None,
        agent_harness="ca",
        agent_model="gpt-5.5",
        agent_effort="high",
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller.in_progress_entries[0]
    controller.set_agent_model_provider(
        lambda note_id: "gpt-6-astra" if note_id == entry.id else None
    )

    controller.overlay.update(controller._render_view())
    row = overlay.last_update()

    assert "GPT-6-ASTRA" in row
    assert "GPT-5.5" not in row


def test_in_progress_row_shows_live_ai_title_without_window_icon(tmp_path):
    """The generated terminal task title appears before live agent status."""
    from datetime import datetime, timedelta, timezone

    from src.agent_monitor.status import AgentRunPhase, AgentRunStatus

    controller, overlay, store = _controller(
        tmp_path,
        in_progress=["linked task"],
        notes=["todo task"],
    )
    stored = controller.in_progress_store.read_entries_sorted()[0]
    project = store.add_project("work", (10, 20, 30))
    tag = store.add_tag("focus", (40, 50, 60))
    controller.in_progress_store.update_text_and_metadata_at(
        0,
        stored.text,
        deadline=None,
        notify=False,
        priority=None,
        schedule_duration="01:00:00",
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="xhigh",
    )
    controller.in_progress_store.set_project_at(0, project.id)
    controller.in_progress_store.set_tags_at(0, [tag.id])
    controller._projects = store.read_projects()
    controller._tags = store.read_tags()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller.in_progress_entries[0]
    now = datetime.now(timezone.utc)
    controller.set_agent_status_provider(
        lambda note_id: AgentRunStatus(
            phase=AgentRunPhase.RUNNING,
            last_activity_at=now - timedelta(seconds=12),
            run_started_at=now - timedelta(minutes=12, seconds=34),
        )
        if note_id == entry.id
        else None
    )
    controller.set_agent_title_provider(
        lambda note_id: "Align task · phrase_automation · feature/align-task"
        if note_id == entry.id
        else None
    )
    controller.overlay.update(controller._render_view())
    row = next(line for line in overlay.last_update().splitlines() if "Align task" in line)
    model_badge = build_agent_config_badge("ca", "gpt-6-astra", "xhigh")
    assert "Align task" in row
    assert "phrase_automation" not in row
    assert "feature/align-task" not in row
    assert "🪟" not in row
    assert row.index(PROJECT_ROW_MARKER) < row.index("Align task")
    assert row.index(PROJECT_ROW_MARKER) < row.index(TAG_ROW_MARKER)
    assert row.index(TAG_ROW_MARKER) < row.index("12:34") < row.index("Align task")
    assert row.index("Align task") < row.index(model_badge)
    assert row.index("12:34") < row.index("Sch:")
    assert "ago" not in row
    assert "RUNNING" not in row


def test_in_progress_row_keeps_selector_arrow_leftmost(tmp_path):
    """Busy in-progress rows (agent prefix + schedule) must NOT push the ``▶``.

    The selection caret stays pinned to the leftmost column even when the row
    also carries the handoff RUNNING/ATTN prefix and a Sch: countdown,
    so the selector arrow never drifts right under prefixes.
    """
    from datetime import datetime, timedelta, timezone

    from src.agent_monitor.status import AgentRunPhase, AgentRunStatus

    from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup

    controller, overlay, _ = _controller(
        tmp_path,
        in_progress=["linked task"],
        notes=["todo task"],
    )
    stored = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_text_and_metadata_at(
        0,
        stored.text,
        deadline=None,
        notify=False,
        priority=None,
        schedule_duration="01:00:00",
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    entry = controller.in_progress_entries[0]

    now = datetime.now(timezone.utc)

    def provider(note_id: str):
        if note_id == entry.id:
            return AgentRunStatus(
                phase=AgentRunPhase.RUNNING,
                last_activity_at=now - timedelta(seconds=12),
            )
        return None

    controller.set_agent_status_provider(provider)
    controller.overlay.update(controller._render_view())
    raw = overlay.last_update()
    # The selected browse row begins with the color/project markers, then the
    # caret, then the prefixes — never a prefix before the caret.
    selected = next(line for line in raw.splitlines() if line[:2] in ("▶ ", "▶⤷"))
    from src.overlay.notes_display import PROJECT_ROW_MARKER

    # Everything before the caret must be a display-layer marker (project/color),
    # not visible text like the agent prefix or Sch:.
    caret_pos = selected.index("▶")
    before_caret = selected[:caret_pos]
    assert "[" not in before_caret  # no RUNNING/ATTN bracket
    assert "Sch:" not in before_caret
    # Shipped/formatted version keeps the caret as the first visible glyph.
    shipped = format_notes_overlay_text(selected, 200)
    plain, _ = notes_overlay_markup(shipped)
    assert plain.startswith("▶ "), plain


def test_selected_projectand_priority_row_keeps_arrow_left_of_square(tmp_path):
    """Arrow stays left of the project square even with a priority color.

    A selected note that carries BOTH a project tag and a high/medium/low
    (or overdue) priority must still render ``▶ ■`` — the selection caret in
    the leftmost column, the colored project square directly after it — rather
    than letting the priority/overdue color marker push the square ahead of the
    caret (``■ ▶``). The color styling is still applied to the whole row.
    """
    from datetime import datetime, timedelta, timezone

    from src.overlay.notes_display import (
        DEADLINE_BG_ALPHA,
        SELECTED_DEADLINE_LIGHTEN,
        deadline_background_hex,
        format_notes_overlay_text,
        lighten_hex_color,
        notes_overlay_markup,
    )

    controller, overlay, store = _controller(tmp_path)
    _add_projects(store, "alpha")
    project_id = store.read_projects()[0].id
    # Past deadline => red proximity wash; also high priority, with a project tag.
    past = (datetime.now(timezone.utc) - timedelta(days=1)).replace(microsecond=0)
    store.add("colored project note", project=project_id, priority="high", deadline=past)
    # The overdue alert would otherwise put the notifying wash on this row;
    # acknowledge it so the red proximity color this test asserts is in play.
    store.acknowledge_notification_at(0)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.overlay.update(controller._render_view())
    raw = overlay.last_update()
    # The selected row carries leading deadline/project markers before the caret;
    # locate it by the note text and the selection caret.
    selected = next(
        line for line in raw.splitlines() if "colored project note" in line and "▶" in line
    )
    shipped = format_notes_overlay_text(selected, 200)
    plain, markup = notes_overlay_markup(shipped)
    # Caret is the first visible glyph; the square follows it (not before it).
    assert plain.startswith("▶ ■ "), plain
    assert "■ ▶" not in plain
    # The overdue proximity wash (past deadline) still frames the whole row,
    # proving the deadline/project styling survived the caret/square reorder.
    # The selected row lightens that wash instead of nesting a flat selection
    # background over it (Pango cannot composite nested background spans).
    overdue_hex = deadline_background_hex(-1)
    assert overdue_hex is not None
    assert (
        f'<span background="#{lighten_hex_color(overdue_hex, SELECTED_DEADLINE_LIGHTEN)}" '
        f'background_alpha="{DEADLINE_BG_ALPHA}">'
    ) in markup


# --- Ctrl+Alt+Enter chat handoff ----------------------------------------------

def _handoff_controller(tmp_path):
    """Configured in-progress controller with all handoff collaborators faked."""
    controller, _overlay, _store, launcher, root, _target = _configured_controller(
        tmp_path, harness="ca", model="gpt-6-astra", effort="high", in_progress=True
    )
    controller.set_agent_session_provider(lambda note_id: "sess-42")
    controller._chat_capturer = lambda session_id: f"chat of {session_id}"
    controller._handoff_worktree_factory = lambda repo: f"{repo}/.claude/worktrees/agent-handoff-x"
    controller._handoff_thread_runner = lambda target: target()  # run inline for tests
    return controller, launcher, root


def _complete_default_handoff(controller):
    """Choose the first Codex model and low effort in the handoff picker."""
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # model → effort
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # launch


def test_ctrl_alt_enter_opens_picker_then_hands_chat_to_selected_model(tmp_path):
    controller, launcher, root = _handoff_controller(tmp_path)
    decision = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    assert decision == (False, None, None)
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    assert "handoff chat" in controller._render_agent_menu()
    launcher.assert_not_called()

    # Pick Claude Code, its second model, and medium effort to prove the
    # receiving model is chosen at handoff time instead of copied from the note.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cca → model
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # fable → effort
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # medium → launch

    (argv, cwd, extra_env), _ = launcher.call_args
    repo_path = root / "web"
    assert cwd == f"{repo_path}/.claude/worktrees/agent-handoff-x"
    assert argv[:3] == ["cca", "-fable", "-m"]
    assert "-ng" not in argv
    prompt = argv[-1]
    matching = list(Path(cwd, "tmp").glob("handoff-transcript-*.md"))
    assert len(matching) == 1
    assert "chat of sess-42" in matching[0].read_text(encoding="utf-8")
    assert str(matching[0].resolve()) in prompt
    assert GOAL_READ_INSTRUCTION in prompt
    assert "--- BEGIN CHAT TRANSCRIPT ---" not in prompt
    assert "ship it" in prompt
    assert extra_env["ACC_TRANSFER_SOURCE_TMUX"] == "sess-42"
    assert not prompt.lstrip().startswith("/goal")
    transferred = controller.in_progress_store.read_entries_sorted()[0]
    assert transferred.agent_transferred is True
    assert transferred.system_tags == [TRANSFER_NOTE_SYSTEM_TAG]
    assert controller.mode == "view"


def test_handoff_agent_picker_types_context_and_reserves_arrows_for_editing(tmp_path):
    """Transfer picker navigates with Up/Down while text owns Left/Right."""
    controller, launcher, _root = _handoff_controller(tmp_path)
    controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )

    for code in (ecodes.KEY_A, ecodes.KEY_B):
        controller.handle(_event(code), shift_down=set())
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    controller.handle(_event(ecodes.KEY_X), shift_down=set())
    controller.translator.keycode_to_char.side_effect = {
        **_TYPING_KEYS,
        ecodes.KEY_2: "2",
    }.get
    controller.handle(_event(ecodes.KEY_2), shift_down=set())

    assert controller._handoff_editor.buffer == "ax2b"
    assert controller._agent_stage == "cli"
    assert "extra instructions: ax2█b" in controller._render_agent_menu()
    # Up/Down still select the receiving CLI and do not move the text caret.
    caret = controller._handoff_editor.cursor
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller._agent_cursor == 1
    assert controller._handoff_editor.cursor == caret
    launcher.assert_not_called()


def test_handoff_typed_context_reaches_launched_agent_prompt(tmp_path):
    """Verify Notes launch behavior with explicit startup instructions.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, launcher, _root = _handoff_controller(tmp_path)
    controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    for code in (
        ecodes.KEY_C,
        ecodes.KEY_H,
        ecodes.KEY_E,
        ecodes.KEY_C,
        ecodes.KEY_K,
    ):
        controller.handle(_event(code), shift_down=set())
    _complete_default_handoff(controller)

    prompt = launcher.call_args.args[0][-1]
    assert "Additional transfer instructions from the user:" in prompt
    assert prompt.endswith("check" + STARTUP_SUFFIX)
    print(None)


def test_ctrl_alt_enter_falls_back_to_repo_when_worktree_fails(tmp_path):
    controller, launcher, root = _handoff_controller(tmp_path)
    controller._handoff_worktree_factory = lambda repo: None
    controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    _complete_default_handoff(controller)
    (argv, cwd, _extra_env), _ = launcher.call_args
    assert cwd == str(root / "web")
    assert argv[:2] == ["ca", "-gpt-6-astra"]
    assert "-ng" not in argv
    matching = list(Path(cwd, "tmp").glob("handoff-transcript-*.md"))
    assert len(matching) == 1


def test_handoff_never_adds_no_goal_flag(tmp_path):
    """Supported ACC CLIs launch with goal enabled; none receive ``-ng``."""
    controller, launcher, _root = _handoff_controller(tmp_path)
    controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    for _ in range(3):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cla → model
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # model → effort
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # launch

    argv = launcher.call_args.args[0]
    assert argv[0] == "cla"
    assert "-ng" not in argv


def test_ctrl_alt_enter_without_live_session_is_a_noop(tmp_path):
    controller, launcher, _root = _handoff_controller(tmp_path)
    controller.set_agent_session_provider(lambda note_id: None)
    decision = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    assert decision == (False, None, None)
    launcher.assert_not_called()


def test_ctrl_alt_enter_abandons_handoff_when_transcript_is_empty(tmp_path):
    controller, launcher, _root = _handoff_controller(tmp_path)
    controller._chat_capturer = lambda session_id: None
    controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    _complete_default_handoff(controller)
    launcher.assert_not_called()
    assert controller.mode == "view"


def test_ctrl_alt_enter_abandons_handoff_when_transcript_write_fails(tmp_path):
    controller, launcher, _root = _handoff_controller(tmp_path)
    controller._handoff_transcript_writer = lambda cwd, transcript: None
    controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    _complete_default_handoff(controller)
    launcher.assert_not_called()
    assert controller.mode == "view"


def test_ctrl_alt_enter_without_stored_agent_config_opens_receiver_picker(tmp_path):
    controller, _overlay, _store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    controller.set_agent_session_provider(lambda note_id: "sess-42")
    controller._handoff_thread_runner = lambda target: target()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    launcher.assert_not_called()


def test_ctrl_alt_enter_handoff_appends_night_mode_suffix_when_flagged(tmp_path):
    """A night-mode in-progress note hands off with the autonomous night suffix.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, launcher, root = _handoff_controller(tmp_path)
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.toggle_night_mode_at(
        controller.in_progress_store.read_entries_sorted().index(entry)
    )
    # The handoff reads the flag from the controller's cached entries, so
    # reload the active lists as the live UI would after a toggle.
    controller._reload_active_lists()
    controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    _complete_default_handoff(controller)
    (argv, cwd, _extra_env), _ = launcher.call_args
    prompt = argv[-1]
    assert NIGHT_MODE_PROMPT_SUFFIX in prompt
    # The overnight no-questions instruction lands once at the very end.
    assert prompt.endswith(STARTUP_SUFFIX + NIGHT_MODE_PROMPT_SUFFIX)
    assert prompt.count(NIGHT_MODE_PROMPT_SUFFIX) == 1
    matching = list(Path(cwd, "tmp").glob("handoff-transcript-*.md"))
    assert len(matching) == 1
    assert "chat of sess-42" in matching[0].read_text(encoding="utf-8")
    assert str(matching[0].resolve()) in prompt
    assert GOAL_READ_INSTRUCTION in prompt
    assert "ship it" in prompt
    print(None)


def test_handoff_picker_escape_clears_pending_chat(tmp_path):
    controller, launcher, _root = _handoff_controller(tmp_path)
    controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "view"
    assert controller._handoff_session_id is None
    assert controller._handoff_note_id is None
    launcher.assert_not_called()


def test_plain_alt_enter_on_in_progress_does_not_start_handoff(tmp_path):
    """The existing Alt+Enter chord stays free of the new handoff behavior."""
    controller, launcher, _root = _handoff_controller(tmp_path)

    decision = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True
    )

    assert decision == (False, None, None)
    assert controller.mode == "view"
    assert controller._handoff_session_id is None
    launcher.assert_not_called()


def test_alt_enter_on_todo_row_instasends_configured_agent(tmp_path):
    """Verify Notes launch behavior with explicit startup instructions.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, _store, launcher, root, _target = _configured_controller(
        tmp_path, in_progress=False
    )
    decision = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True
    )
    assert decision == (False, None, None)
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-h", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    assert controller.mode == "view"
    print(None)
# -- Ctrl+V paste a new note from the clipboard ------------------------------

class _PasteClipboardSpy:
    """Clipboard double returning a fixed read payload."""

    def __init__(self, text):
        self.text = text
        self.reads = 0

    def read_text(self):
        self.reads += 1
        return self.text

    def write_text(self, text):
        return True


def _wait_for_pending_paste(controller, timeout=1.0):
    """Block until the offloaded clipboard read arms the paste prompt."""
    import time
    deadline = time.time() + timeout
    while controller._pending_paste is None and time.time() < deadline:
        time.sleep(0.01)
    return controller._pending_paste


def _wait_for_paste_footer(overlay, timeout=1.0):
    """Block until the paste confirmation line reaches the overlay."""
    import time
    deadline = time.time() + timeout
    while time.time() < deadline:
        text = overlay.last_update() or ""
        if "paste text from clipboard" in text:
            return text
        time.sleep(0.01)
    return overlay.last_update() or ""


def _arm_paste(controller, clipboard):
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True
    )
    return _wait_for_pending_paste(controller)


def test_ctrl_v_arms_paste_confirmation_at_bottom(tmp_path):
    clipboard = _PasteClipboardSpy("from clipboard")
    controller, overlay, _ = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    pending = _arm_paste(controller, clipboard)
    assert pending is not None
    assert clipboard.reads == 1
    footer = _wait_for_paste_footer(overlay).splitlines()[-1]
    assert "paste text from clipboard" in footer
    assert "from clipboard" in footer
    assert "enter-confirm" in footer
    assert "esc-cancel" in footer


def test_enter_confirms_paste_and_adds_note(tmp_path):
    clipboard = _PasteClipboardSpy("pasted note")
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    assert _arm_paste(controller, clipboard) is not None
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_paste is None
    assert "pasted note" in [e.text for e in store.read_entries_sorted()]
    assert "paste text from clipboard" not in overlay.last_update()


def test_confirmed_paste_moves_cursor_to_the_new_note(tmp_path):
    """The pasted note is selected so it can be edited straight away."""
    clipboard = _PasteClipboardSpy("pasted note")
    controller, overlay, store = _controller(
        tmp_path, notes=["one", "two", "three"], clipboard_manager=clipboard
    )
    assert _arm_paste(controller, clipboard) is not None
    # Browse away from wherever a fresh note happens to land, so the assertion
    # below only passes when the paste actively moves the cursor.
    controller.cursor = len(controller.notes) - 1
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    selected = controller._entry_at_unified_index(controller.cursor)
    assert selected is not None
    assert selected.text == "pasted note"


def test_confirmed_paste_moves_cursor_past_the_in_progress_block(tmp_path):
    """With every active block populated the cursor still lands on the paste.

    Mirrors the live menu, where In Progress sits above the todo list: the
    pasted note is appended to the bottom of the todo block, so a focus that
    silently failed would leave the cursor parked on the first In Progress row.
    """
    clipboard = _PasteClipboardSpy("pasted note")
    controller, overlay, store = _controller(
        tmp_path,
        notes=["one", "two", "three"],
        in_progress=["running"],
        scheduled=["later"],
        blocked=["waiting"],
        clipboard_manager=clipboard,
    )
    assert _arm_paste(controller, clipboard) is not None
    controller.cursor = 0
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.cursor != 0
    selected = controller._entry_at_unified_index(controller.cursor)
    assert selected is not None
    assert selected.text == "pasted note"
    assert controller.revealed > controller.cursor


def test_esc_cancels_paste_without_adding(tmp_path):
    clipboard = _PasteClipboardSpy("pasted note")
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    assert _arm_paste(controller, clipboard) is not None
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._pending_paste is None
    assert "pasted note" not in [e.text for e in store.read_entries_sorted()]
    assert "paste text from clipboard" not in overlay.last_update()


def test_other_keys_are_swallowed_while_paste_pending(tmp_path):
    clipboard = _PasteClipboardSpy("pasted note")
    controller, overlay, store = _controller(
        tmp_path, notes=["one", "two"], clipboard_manager=clipboard
    )
    assert _arm_paste(controller, clipboard) is not None
    cursor = controller.cursor
    decision = controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert decision == (False, None, None)
    assert controller.cursor == cursor
    assert controller._pending_paste is not None


def test_ctrl_v_is_silent_noop_without_clipboard(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["existing"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(
        _event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True
    )
    assert decision == (False, None, None)
    assert controller._pending_paste is None
    assert controller.mode == "view"


def test_blank_clipboard_does_not_arm_paste(tmp_path):
    clipboard = _PasteClipboardSpy("   \n")
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    assert _arm_paste(controller, clipboard) is None
    assert "paste text from clipboard" not in overlay.last_update()


def test_reset_clears_pending_paste(tmp_path):
    clipboard = _PasteClipboardSpy("pasted note")
    controller, _, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    assert _arm_paste(controller, clipboard) is not None
    controller.reset(force=True)
    assert controller._pending_paste is None


# -- Ctrl+V paste note from clipboard ---------------------------------------

class _ReadableClipboard(_ClipboardManagerSpy):
    """Clipboard double that also serves text for read_text()."""

    def __init__(self, text):
        super().__init__()
        self.text = text
        self.reads = 0

    def read_text(self):
        self.reads += 1
        return self.text


def _wait_for_paste_prompt(controller, timeout=1.0):
    """Block until the offloaded clipboard read arms the confirmation."""
    import time
    deadline = time.time() + timeout
    while controller._pending_paste is None and time.time() < deadline:
        time.sleep(0.01)
    return controller._pending_paste


def test_ctrl_v_arms_paste_confirmation_with_preview(tmp_path):
    clipboard = _ReadableClipboard("from the clipboard")
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True
    )
    assert (forward, binding, flush) == (False, None, None)
    pending = _wait_for_paste_prompt(controller)
    assert pending is not None and pending["text"] == "from the clipboard"
    # The confirmation renders at the bottom of the list.
    last_line = _wait_for_paste_footer(overlay).splitlines()[-1]
    assert "paste text from clipboard" in last_line
    assert "from the clipboard" in last_line
    assert "enter-confirm" in last_line and "esc-cancel" in last_line


def test_ctrl_v_shows_confirmation_popup_window(tmp_path):
    """Ctrl+V uses the same centered confirmation popup as Shift+Delete."""
    clipboard = _ReadableClipboard("from the clipboard")
    confirm = RecordingOverlay()
    controller, overlay, _ = _controller(
        tmp_path,
        notes=["existing"],
        clipboard_manager=clipboard,
        confirm_overlay=confirm,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True)

    assert _wait_for_paste_prompt(controller) is not None
    assert ("show", "", True) in confirm.calls
    assert "paste text from clipboard" in confirm.last_update()
    assert "enter-confirm" in confirm.last_update()
    assert "esc-cancel" in confirm.last_update()
    assert "enter-confirm" not in overlay.last_update()

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert confirm.calls[-1] == ("hide",)

    controller.handle(_event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True)
    assert _wait_for_paste_prompt(controller) is not None
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert confirm.calls[-1] == ("hide",)


def test_paste_confirmation_enter_adds_note(tmp_path):
    clipboard = _ReadableClipboard("  pasted note  ")
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True)
    assert _wait_for_paste_prompt(controller) is not None
    controller.handle(_event(ecodes.KEY_ENTER, 1), shift_down=set())
    texts = [entry.text for entry in store.read_entries_sorted()]
    # Stored stripped of surrounding whitespace, alongside the old note.
    assert "pasted note" in texts and "existing" in texts
    assert controller._pending_paste is None
    assert controller.active is True


def test_paste_confirmation_esc_cancels_without_adding(tmp_path):
    clipboard = _ReadableClipboard("dropped text")
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True)
    assert _wait_for_paste_prompt(controller) is not None
    controller.handle(_event(ecodes.KEY_ESC, 1), shift_down=set())
    assert controller._pending_paste is None
    assert controller.active is True
    texts = [entry.text for entry in store.read_entries_sorted()]
    assert texts == ["existing"]


def test_paste_confirmation_swallows_other_keys(tmp_path):
    clipboard = _ReadableClipboard("held text")
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True)
    assert _wait_for_paste_prompt(controller) is not None
    # Navigation/other keys neither resolve nor leak while the prompt shows.
    for code in (ecodes.KEY_DOWN, ecodes.KEY_UP, ecodes.KEY_A):
        forward, binding, flush = controller.handle(
            _event(code, 1), shift_down=set()
        )
        assert (forward, binding, flush) == (False, None, None)
    assert controller._pending_paste is not None
    controller.handle(_event(ecodes.KEY_ENTER, 1), shift_down=set())
    texts = [entry.text for entry in store.read_entries_sorted()]
    assert "held text" in texts


def test_ctrl_v_empty_clipboard_is_silent_noop(tmp_path):
    clipboard = _ReadableClipboard("   ")
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True
    )
    assert (forward, binding, flush) == (False, None, None)
    import time
    deadline = time.time() + 0.5
    while clipboard.reads == 0 and time.time() < deadline:
        time.sleep(0.01)
    time.sleep(0.05)
    assert controller._pending_paste is None
    assert controller.active is True


def test_ctrl_v_without_clipboard_is_silent_noop(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=None
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True
    )
    assert (forward, binding, flush) == (False, None, None)
    assert controller._pending_paste is None


def test_ctrl_v_result_dropped_after_close(tmp_path):
    clipboard = _ReadableClipboard("late text")
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ESC, 1), shift_down=set())  # close list
    import time
    time.sleep(0.1)
    assert controller._pending_paste is None

# -- Scheduled tab ------------------------------------------------------------

def test_setting_schedule_moves_todo_note_into_scheduled_collection(tmp_path):
    """Ctrl+Y on a todo note relocates it into the Scheduled tab, timer intact."""
    controller, overlay, store = _controller(tmp_path, notes=["later"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)

    assert store.read_entries_sorted() == []
    scheduled = controller.scheduled_store.read_entries_sorted()
    assert [entry.text for entry in scheduled] == ["later"]
    assert scheduled[0].schedule_duration_value() == timedelta(hours=1)
    assert scheduled[0].schedule_started_at is not None
    # The centered editor stays open on the moved note.
    assert controller.mode == "schedule"
    assert "⏳ schedule" in overlay.last_update()


def test_clearing_schedule_returns_scheduled_note_to_todo(tmp_path):
    """Clearing the timer from the inline editor moves the note back to Todo."""
    controller, _, store = _controller(tmp_path, notes=["later"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)
    assert controller.scheduled_store.read_entries_sorted() != []

    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)

    assert controller.scheduled_store.read_entries_sorted() == []
    restored = store.read_entries_sorted()[0]
    assert restored.text == "later"
    assert restored.schedule_duration is None
    assert restored.schedule_started_at is None


def test_due_scheduled_note_promotes_to_in_progress_and_launches(tmp_path):
    """An expired Scheduled-tab note lands in In Progress and starts its agent.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, store = _controller(tmp_path)
    controller.scheduled_store.add(
        "run this",
        schedule_duration="00:00:01",
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="high",
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append((argv, cwd, extra_env))
    entry = controller.scheduled_store.read_entries_sorted()[0]

    assert controller.run_due_schedules(entry.schedule_due_at()) == 1
    assert controller.scheduled_store.read_entries_sorted() == []
    assert store.read_entries_sorted() == []
    promoted = controller.in_progress_store.read_entries_sorted()[0]
    assert promoted.text == "run this"
    assert promoted.schedule_duration is None
    assert promoted.schedule_started_at is None
    assert launched[0][0] == ["ca", "-gpt-6-astra", "-h", "run this" + STARTUP_SUFFIX]
    assert launched[0][2][PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV] == entry.id
    print(None)


def test_not_yet_due_scheduled_note_stays_in_scheduled(tmp_path):
    """A Scheduled note whose timer has not expired must not move anywhere."""
    controller, _, store = _controller(tmp_path)
    controller.scheduled_store.add(
        "wait", schedule_duration="01:00:00", agent_harness="ca", agent_model="m"
    )
    entry = controller.scheduled_store.read_entries_sorted()[0]

    assert controller.run_due_schedules(entry.schedule_due_at() - timedelta(minutes=30)) == 0
    still = controller.scheduled_store.read_entries_sorted()
    assert [value.text for value in still] == ["wait"]
    assert still[0].schedule_duration == "01:00:00"
    assert controller.in_progress_store.read_entries_sorted() == []
    assert store.read_entries_sorted() == []


def test_scheduled_section_renders_between_in_progress_and_todo(tmp_path):
    """The active browse view shows In Progress, Scheduled, Todo, Blocked in order."""
    controller, overlay, _ = _controller(
        tmp_path, notes=["todo task"], in_progress=["busy task"], blocked=["stuck task"]
    )
    controller.scheduled_store.add("timed task", schedule_duration="01:00:00")

    controller.enter_view(from_top=True, paginated=False)
    text = overlay.last_update()
    ip = text.index("⚡ In Progress")
    scheduled = text.index("⏳ Scheduled")
    todo = text.index("📋 Todo")
    blocked = text.index("⛔ Blocked")
    assert ip < scheduled < todo < blocked
    assert "timed task" in text[scheduled:todo]


# -- Alt+, / Alt+. reasoning-effort fast toggle ------------------------------

def test_alt_dot_raises_effort_on_todo_note(tmp_path):
    """Alt+. steps a todo note's reasoning effort up the canonical ladder."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    # The inline rung only renders alongside a model, so seed one.
    store.update_agent_model_by_id(
        store.read_entries_sorted()[0].id, "gpt-6-astra"
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # Blank -> low on first raise.
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort == "low"
    # low -> medium.
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort == "medium"
    # medium -> high.
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort == "high"
    assert controller.active is True
    assert "⚡HIGH" in overlay.last_update()


def test_alt_comma_lowers_effort_on_todo_note(tmp_path):
    """Alt+, steps a todo note's reasoning effort down the canonical ladder."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    # The inline rung only renders alongside a model, so seed one.
    store.update_agent_model_by_id(
        store.read_entries_sorted()[0].id, "gpt-6-astra"
    )
    # Seed a high effort so the down step has somewhere to go.
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort == "high"
    # high -> medium.
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort == "medium"
    assert "⚡MEDIUM" in overlay.last_update()


def test_effort_indicator_hidden_when_model_absent(tmp_path):
    """A note with an effort but no model shows no reasoning indicator."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)

    assert store.read_entries_sorted()[0].agent_effort == "low"
    assert store.read_entries_sorted()[0].agent_model is None
    assert "⚡LOW" not in overlay.last_update()


def test_alt_dot_clamps_at_top_of_ladder(tmp_path):
    """Repeated Alt+. past the top rung stays at ultra (no out-of-range value)."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    for _ in range(10):
        controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort == "ultra"


def test_alt_comma_from_blank_is_noop_at_bottom(tmp_path):
    """Alt+, on a note with no effort is a silent no-op (already at the floor)."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort is None


def test_alt_comma_clears_low_effort_without_crashing_toast(tmp_path):
    """Clearing the lowest rung keeps the evdev route alive and stays silent."""
    toast_overlay = WorkflowRecordingOverlay()
    notifier = WorkflowNotifier(toast_overlay, hide_seconds=0.2)
    controller, _, store = _controller(
        tmp_path, notes=["task"], workflow_notifier=notifier
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)

    assert store.read_entries_sorted()[0].agent_effort is None
    assert not [call for call in toast_overlay.calls if call[0] == "update"]
    assert controller.active is True


def test_alt_effort_is_noop_for_grok_models_without_reasoning_control(tmp_path):
    """Grok model rows cannot acquire an unsupported reasoning-effort value."""
    toast_overlay = WorkflowRecordingOverlay()
    notifier = WorkflowNotifier(toast_overlay, hide_seconds=0.2)
    controller, _, store = _controller(
        tmp_path, notes=["task"], workflow_notifier=notifier
    )
    store.update_text_and_metadata_at(
        0,
        "task",
        deadline=None,
        event_date=None,
        notify_before=None,
        notify=False,
        priority=None,
        project=None,
        daily=False,
        tags=[],
        agent_harness="ga",
        agent_model="grok-composer-2.5-fast",
        agent_effort=None,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)

    assert store.read_entries_sorted()[0].agent_effort is None
    assert not [call for call in toast_overlay.calls if call[0] == "update"]
    assert controller.active is True


def test_alt_effort_keys_ignored_without_alt(tmp_path):
    """Plain comma/dot (no Alt) must not change effort; they stay unbound."""
    controller, _, store = _controller(tmp_path, notes=["task"], in_progress=["run"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set())
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set())
    assert store.read_entries_sorted()[0].agent_effort is None


def test_alt_effort_works_on_in_progress_note(tmp_path):
    """Alt+,/. retunes an in-progress note's stored effort ahead of a Ctrl+R retry."""
    controller, overlay, store = _controller(tmp_path, notes=["todo"], in_progress=["run"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Move into the in-progress block.
    while controller._cursor_section() != "in_progress":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller._cursor_section() == "in_progress"
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert controller.in_progress_store.read_entries_sorted()[0].agent_effort == "low"
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)
    assert controller.in_progress_store.read_entries_sorted()[0].agent_effort is None
    assert controller.active is True


# -- Ctrl+R retry popup on in-progress notes ---------------------------------

def _retry_ready_controller(tmp_path):
    """Repo-backed controller with a configured in-progress note under the cursor."""
    controller, overlay, _store, launcher, root = _repo_controller(
        tmp_path, notes=["todo"], in_progress=["fix login"]
    )
    controller.in_progress_store.update_text_and_metadata_at(
        0, "fix login", deadline=None, notify=True, priority=None,
        agent_harness="ca", agent_model="gpt-6-astra", agent_effort="high",
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "in_progress":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    return controller, overlay, launcher, root


def test_ctrl_r_opens_retry_popup_on_configured_in_progress_note(tmp_path):
    controller, overlay, launcher, _root = _retry_ready_controller(tmp_path)
    controller.handle(_event(ecodes.KEY_R), shift_down=set(), ctrl_down=True)
    assert controller.mode == "retry_prompt"
    assert "retry fix login" in overlay.last_update()
    assert "extra context:" in overlay.last_update()
    launcher.assert_not_called()


def test_retry_enter_relaunches_with_extra_context(tmp_path):
    """Verify launch operands and startup instructions remain intact.

    Parameters: tmp_path - isolated test fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, launcher, root = _retry_ready_controller(tmp_path)
    controller.handle(_event(ecodes.KEY_R), shift_down=set(), ctrl_down=True)
    _type(controller, "more")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-h", f"fix login\n\n{RETRY_CONTEXT_HEADER}\nmore" + STARTUP_SUFFIX],
        str(root),
        ANY,
    )
    assert controller.mode == "view"
    # The retry never re-promotes or duplicates the note.
    assert controller.in_progress_store.read_newest_first() == ["fix login"]
    print(None)


def test_retry_blank_enter_relaunches_unchanged(tmp_path):
    """Verify Notes launch behavior with explicit startup instructions.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, launcher, root = _retry_ready_controller(tmp_path)
    controller.handle(_event(ecodes.KEY_R), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-h", "fix login" + STARTUP_SUFFIX], str(root), ANY
    )
    assert controller.mode == "view"
    print(None)


def test_retry_esc_cancels_without_launch(tmp_path):
    controller, _overlay, launcher, _root = _retry_ready_controller(tmp_path)
    controller.handle(_event(ecodes.KEY_R), shift_down=set(), ctrl_down=True)
    _type(controller, "more")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    launcher.assert_not_called()
    assert controller.mode == "view"
    assert controller.active is True


def test_ctrl_r_skipped_on_unconfigured_in_progress_note(tmp_path):
    """Without a stored agent harness there is nothing to retry: silent no-op."""
    controller, _overlay, _store, launcher, _root = _repo_controller(
        tmp_path, notes=["todo"], in_progress=["fix login"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "in_progress":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_R), shift_down=set(), ctrl_down=True)
    assert controller.mode == "view"
    launcher.assert_not_called()


def test_ctrl_r_skipped_outside_in_progress_section(tmp_path):
    controller, _overlay, launcher, _root = _retry_ready_controller(tmp_path)
    # Move back up to the todo section before pressing the chord.
    while controller._cursor_section() == "in_progress":
        controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_R), shift_down=set(), ctrl_down=True)
    assert controller.mode == "view"
    launcher.assert_not_called()


def test_alt_effort_works_on_blocked_note(tmp_path):
    """Blocked notes respond to Alt+,/. just like todo and scheduled notes."""
    controller, overlay, store = _controller(tmp_path, blocked=["stuck"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert controller.blocked_store.read_entries_sorted()[0].agent_effort == "low"
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)
    assert controller.blocked_store.read_entries_sorted()[0].agent_effort is None


def test_alt_effort_works_on_scheduled_note(tmp_path):
    """Scheduled notes respond to Alt+,/. just like todo and blocked notes."""
    controller, overlay, store = _controller(tmp_path, scheduled=["later"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "scheduled":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert controller.scheduled_store.read_entries_sorted()[0].agent_effort == "low"


def test_alt_effort_keys_ignored_in_history_view(tmp_path):
    """Alt+,/. must not mutate a note while browsing the archive/history."""
    controller, _, _ = _controller(tmp_path, notes=["a"], history=["used one"], with_done_store=False)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())  # history view
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert controller.history_store.read_entries_sorted()[0].agent_effort is None
    assert controller.list_kind == "history"


def test_alt_effort_change_shows_no_corner_toast(tmp_path):
    """Alt+. raises the effort silently: no corner popup interrupts the user."""
    toast_overlay = WorkflowRecordingOverlay()
    notifier = WorkflowNotifier(toast_overlay, hide_seconds=0.2)
    controller, overlay, store = _controller(
        tmp_path, notes=["task"], workflow_notifier=notifier
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort == "low"
    assert not toast_overlay.calls, "effort nudges must not raise a corner toast"


def test_help_catalog_advertises_alt_effort_keys(tmp_path):
    """Reasoning-effort keys are documented under AGENTS & MODELS."""
    controller, overlay, _ = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "alt+,/.effort" not in overlay.last_update().splitlines()[-1]
    _assert_help_documents("AGENTS & MODELS", "Alt+, / Alt+.", "lower / raise reasoning effort")

# -- Alt+K / Alt+L model fast-cycle -----------------------------------------

def test_alt_l_advances_model_across_providers(tmp_path):
    """Alt+L steps a todo note's model forward through the cross-provider cycle."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # No model yet -> first Alt+L lands on a concrete model (gpt-6-astra).
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_model == "gpt-6-astra"
    assert controller.active is True
    # Advance a few more steps; it must keep cycling distinct model ids.
    seen = {store.read_entries_sorted()[0].agent_model}
    for _ in range(3):
        controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
        seen.add(store.read_entries_sorted()[0].agent_model)
    assert len(seen) >= 2
    _assert_help_documents("Alt+K / Alt+L", "previous / next model")


def test_alt_k_steps_backward_and_wraps(tmp_path):
    """Alt+K steps the model backward and wraps around the cycle."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Step forward once to a concrete model, then back should return toward
    # the cleared slot (no model).
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_model is not None
    controller.handle(_event(ecodes.KEY_K), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_model is None


def test_alt_backspace_clears_model_in_one_press(tmp_path):
    """Alt+Backspace jumps straight to the cleared model slot without cycling."""
    toast_overlay = WorkflowRecordingOverlay()
    notifier = WorkflowNotifier(toast_overlay, hide_seconds=0.2)
    controller, _, store = _controller(
        tmp_path, notes=["task"], workflow_notifier=notifier
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Land on a concrete model first.
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model) != (None, None)

    # Alt+Backspace clears it in one press, without stepping the cycle.
    controller.handle(
        _event(ecodes.KEY_BACKSPACE), shift_down=set(), alt_down=True
    )

    entry = store.read_entries_sorted()[0]
    assert entry.agent_harness is None
    assert entry.agent_model is None
    # The overlay stayed open (plain Backspace closes it; Alt must not).
    assert controller.active is True
    # The clear toast uses the dedicated "✕" marker, not the cycle arrow.
    updates = [call[1] for call in toast_overlay.calls if call[0] == "update"]
    # Earlier Alt+L toast also has the ✕ only on the LAST clear toast:
    # the final update is the clear's toast (the WorkflowNotifier's hide
    # re-renders the underlying overlay, not a corner toast).
    last_update = updates[-1]
    assert "NO MODEL" in last_update
    assert "✕" in last_update
    assert "◀" not in last_update and "▶" not in last_update


def test_alt_backspace_preserves_reasoning_effort(tmp_path):
    """Clearing the model keeps the stored effort across the cleared slot."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    raise_event = _event(ecodes.KEY_DOT)
    controller.handle(raise_event, shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort is not None

    controller.handle(
        _event(ecodes.KEY_BACKSPACE), shift_down=set(), alt_down=True
    )

    # Effort survives the cleared slot via the fallback ladder.
    assert store.read_entries_sorted()[0].agent_effort is not None
    assert store.read_entries_sorted()[0].agent_model is None


def test_plain_backspace_in_browse_still_closes_overlay(tmp_path):
    """Plain Backspace keeps closing the browse overlay, not clearing the model."""
    controller, _, _store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.active is True

    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    assert controller.active is False


def test_alt_l_preserves_reasoning_effort_when_supported(tmp_path):
    """Alt+L keeps the stored effort when the new model supports it."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Raise effort from blank to "low" via the existing Alt+. nudge.
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort == "low"
    # Step the model forward; gpt-6-astra supports low, so effort stays.
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_model == "gpt-6-astra"
    assert store.read_entries_sorted()[0].agent_effort == "low"


def test_alt_l_snaps_unsupported_effort_to_closest_rung(tmp_path):
    """Alt+L from ultra on GPT-6 Astra to gpt-5.5 snaps effort down to xhigh."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Raise effort to ultra (gpt-6-astra ladder).
    for _ in range(6):
        controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort == "ultra"
    # Cycle forward until the model becomes gpt-5.5 (no ultra/max rung).
    for _ in range(20):
        controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
        entry = store.read_entries_sorted()[0]
        if entry.agent_model == "gpt-5.5":
            # gpt-5.5 ladder stops at xhigh: ultra must snap down to xhigh.
            assert entry.agent_effort == "xhigh"
            break
    else:
        raise AssertionError("never reached gpt-5.5 in the cycle")


def test_alt_k_ignored_without_alt(tmp_path):
    """Plain K/L (no Alt) must not change the model; night mode/priority stay."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Plain L sets low priority (its existing unmodified binding).
    controller.handle(_event(ecodes.KEY_L), shift_down=set())
    assert store.read_entries_sorted()[0].agent_model is None
    assert store.read_entries_sorted()[0].priority == "low"
    # Plain K still toggles night mode (not swallowed by the Alt+K model binding).
    controller.handle(_event(ecodes.KEY_K), shift_down=set())
    assert store.read_entries_sorted()[0].night_mode is True


def test_alt_l_works_on_in_progress_note(tmp_path):
    """Alt+K/L retunes an in-progress note's stored model ahead of a Ctrl+R retry."""
    controller, overlay, store = _controller(
        tmp_path, notes=["todo"], in_progress=["run"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "in_progress":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller._cursor_section() == "in_progress"
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert (
        controller.in_progress_store.read_entries_sorted()[0].agent_model
        == "gpt-6-astra"
    )
    # Alt+K steps back to the cleared slot, proving both directions write.
    controller.handle(_event(ecodes.KEY_K), shift_down=set(), alt_down=True)
    assert controller.in_progress_store.read_entries_sorted()[0].agent_model is None


def test_alt_l_works_on_blocked_note(tmp_path):
    """Blocked notes respond to Alt+K/L just like todo notes."""
    controller, overlay, store = _controller(tmp_path, blocked=["stuck"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert controller.blocked_store.read_entries_sorted()[0].agent_model == "gpt-6-astra"


def test_alt_l_cycle_is_cross_provider(tmp_path):
    """The cycle visits models from more than one launcher (ca and cca)."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    models: set[str] = set()
    for _ in range(40):
        controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
        model = store.read_entries_sorted()[0].agent_model
        if model is not None:
            models.add(model)
        if len(models) >= 2:
            # Confirm at least two distinct providers appear: a gpt-5.x id and
            # an opus/fable id.
            has_gpt = any(m.startswith("gpt-") for m in models)
            has_opus = any(m.startswith(("opus", "fable")) for m in models)
            if has_gpt and has_opus:
                break
    else:
        raise AssertionError("cycle did not cross providers in 40 steps")
    assert has_gpt and has_opus


def test_alt_o_skips_to_the_next_provider(tmp_path):
    """Alt+O jumps from Codex's models to Claude's first enabled model."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_harness == "ca"
    controller.handle(_event(ecodes.KEY_O), shift_down=set(), alt_down=True)

    entry = store.read_entries_sorted()[0]
    assert entry.agent_harness == "cca"
    assert entry.agent_model == "opus 1m"
    rendered = overlay.last_update()
    assert "OPUS 1M" in rendered
    assert "GPT-6-ASTRA" not in rendered


def test_alt_i_skips_to_the_previous_provider(tmp_path):
    """Alt+I jumps backward to the last model of the previous provider."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_O), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_harness == "cca"
    controller.handle(_event(ecodes.KEY_I), shift_down=set(), alt_down=True)

    entry = store.read_entries_sorted()[0]
    assert entry.agent_harness == "ca"
    assert entry.agent_model == "gpt-5.3-codex-spark"


def test_provider_skip_ignores_a_provider_with_no_enabled_models(tmp_path):
    """Ctrl+M visibility choices are honored by Alt+I/O provider jumps."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.model_catalog_preferences.set_all(
        "cca", False, controller._catalog_options_for("cca")
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_O), shift_down=set(), alt_down=True)

    entry = store.read_entries_sorted()[0]
    assert entry.agent_harness == "ga"
    assert entry.agent_model == "grok-composer-2.5-fast"


def test_model_transition_normalizes_a_model_not_owned_by_destination_provider(tmp_path):
    """A provider transition can never persist a foreign model identifier."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    target = store.read_entries_sorted()[0]

    controller._persist_model_selection(
        0,
        target,
        "gpt-6-astra",
        "cca",
        "forward",
        action="test_model_pair",
    )

    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model) == ("cca", "opus 1m")


def test_alt_i_and_alt_o_do_not_change_plain_key_bindings(tmp_path):
    """The provider shortcuts require Alt and leave plain I's image action intact."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_I), shift_down=set())
    controller.handle(_event(ecodes.KEY_O), shift_down=set())

    assert store.read_entries_sorted()[0].agent_model is None
    assert controller.mode == "images"


def test_alt_l_updates_provider_and_snaps_effort_for_cross_provider_model(tmp_path):
    """A model from another launcher carries its provider and nearest effort."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    store.update_text_and_metadata_at(
        0,
        "task",
        deadline=None,
        event_date=None,
        notify_before=None,
        notify=False,
        priority=None,
        project=None,
        daily=False,
        tags=[],
        agent_harness="ca",
        agent_model="gpt-5.3-codex-spark",
        agent_effort="ultra",
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # Claude owns the destination provider and supports max as the closest
    # enabled rung below ultra.
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)

    entry = store.read_entries_sorted()[0]
    assert entry.agent_harness == "cca"
    assert entry.agent_model == "opus 1m"
    assert entry.agent_effort == "max"


def test_alt_l_shows_corner_toast(tmp_path):
    """Alt+L changes the model and surfaces a corner toast with the new value."""
    toast_overlay = WorkflowRecordingOverlay()
    notifier = WorkflowNotifier(toast_overlay, hide_seconds=0.2)
    controller, overlay, store = _controller(
        tmp_path, notes=["task"], workflow_notifier=notifier
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    updates = [call[1] for call in toast_overlay.calls if call[0] == "update"]
    color_calls = [call for call in toast_overlay.calls if call[0] == "set_color"]
    positions = [call[1] for call in toast_overlay.calls if call[0] == "set_position"]
    assert updates, "expected a corner toast after changing model"
    assert any("GPT-6-ASTRA" in text for text in updates)
    assert color_calls, "expected a high-contrast toast color to be applied"
    assert "top-center" in positions


def test_alt_l_keys_ignored_in_history_view(tmp_path):
    """Alt+K/L must not mutate a note while browsing the archive/history."""
    controller, _, _ = _controller(
        tmp_path, notes=["a"], history=["used one"], with_done_store=False
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())  # history view
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert controller.history_store.read_entries_sorted()[0].agent_model is None
    assert controller.list_kind == "history"


def test_closest_effort_for_model_snaps_within_ladder():
    """Closest-rung snapping clamps to the nearest allowed endpoint."""
    # The helper is a method that only reads module-level ladders, so it can be
    # called unbound with a throwaway self (no controller/store needed).
    snap = NotesModeController._closest_effort_for_model
    # ultra on a gpt-5.5 note (stops at xhigh) snaps down to xhigh.
    assert snap(None, "gpt-5.5", "ca", "ultra") == "xhigh"
    # medium on a gpt-5.5 note is supported verbatim.
    assert snap(None, "gpt-5.5", "ca", "medium") == "medium"
    # ultra on GPT-6 Astra is a supported rung and stays put.
    assert snap(None, "gpt-6-astra", "ca", "ultra") == "ultra"
    # A saved GPT-6 Sol assignment resolves to GPT-6.1 Sol and clamps ultra to max.
    assert snap(None, "gpt-6-sol", "ca", "ultra") == "max"
    # None effort stays None.
    assert snap(None, "gpt-5.5", "ca", None) is None
    # cleared model slot falls back to the launcher ladder (ca -> low ok).
    assert snap(None, None, "ca", "low") == "low"


def test_ctrl_m_opens_model_catalog_and_persists_a_toggle(tmp_path):
    """Ctrl+Shift+M configures an enabled model without writing the notes store."""
    save_calls = []
    controller, overlay, _store = _controller(
        tmp_path,
        notes=["task"],
        model_catalog_path=tmp_path / "model-catalog.json",
        model_catalog_save_runner=lambda target: (save_calls.append(True), target()),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_M), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert controller.mode == "model_catalog"
    assert controller._model_catalog_stage == "harness"
    assert "Cline" in overlay.last_update()
    assert "OpenCode" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._model_catalog_stage == "models"
    assert "gpt-6-astra" in overlay.last_update()
    assert "gpt-6-astra" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())

    assert not controller.model_catalog_preferences.is_enabled("ca", "gpt-6-astra")
    assert save_calls
    assert controller.mode == "model_catalog"


def test_ctrl_m_sets_medium_priority_in_main_list(tmp_path):
    """Ctrl+M sets the selected note's priority to medium in the main list.

    The model-catalog editor moved to Ctrl+Shift+M so plain Ctrl+M rejoins
    Ctrl+H / Ctrl+L as a priority chord in the browse view, mirroring the
    inline editor's Ctrl+H/M/L behaviour.
    """
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert store.read_entries_sorted()[0].priority is None

    controller.handle(_event(ecodes.KEY_M), shift_down=set(), ctrl_down=True)

    assert store.read_entries_sorted()[0].priority == "medium"
    assert controller.mode == "view"


def test_complete_catalog_models_are_available_to_agent_and_native_launchers(tmp_path):
    """Sonnet, Haiku, GLM, and OpenCode models use their native argv shape.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, _store = _controller(
        tmp_path,
        notes=["task"],
        model_catalog_path=tmp_path / "model-catalog.json",
    )

    controller._agent_cli = "cca"
    controller._agent_stage = "model"
    claude_models = dict(controller._agent_options())
    assert "sonnet 5 1m" in claude_models
    assert "haiku 4.5" in claude_models

    controller._agent_cli = "oca"
    controller._agent_stage = "model"
    opencode_models = dict(controller._agent_options())
    assert any(model.endswith("/glm-5.2") for model in opencode_models)
    assert controller._build_agent_argv(
        "oca", opencode_models["opencode-go/glm-5.2"], "-h", "task"
    ) == ["oca", "--model", "opencode-go/glm-5.2", "-h", "task" + STARTUP_SUFFIX]
    print(None)


# -- Night mode (moon icon + autonomous launch) -----------------------------


def test_k_toggles_night_mode_on_selected_note(tmp_path):
    """Plain K flips the additive night_mode flag and re-renders the list."""
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert store.read_entries_sorted()[0].night_mode is False

    controller.handle(_event(ecodes.KEY_K), shift_down=set())

    assert store.read_entries_sorted()[0].night_mode is True
    # Toggling again returns to False.
    controller.handle(_event(ecodes.KEY_K), shift_down=set())
    assert store.read_entries_sorted()[0].night_mode is False


def test_j_toggles_pin_on_selected_note(tmp_path):
    """Plain J flips the additive pin flag via the shipped notes-mode path."""
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert store.read_entries_sorted()[0].pinned is False

    controller.handle(_event(ecodes.KEY_J), shift_down=set())

    assert store.read_entries_sorted()[0].pinned is True
    assert PIN_MARKER in overlay.last_update()
    # Toggling again returns to unpinned.
    controller.handle(_event(ecodes.KEY_J), shift_down=set())
    assert store.read_entries_sorted()[0].pinned is False


def test_pin_keeps_the_selector_row_instead_of_following_the_note(tmp_path):
    """Pinning must leave the caret on its row; the pinned note moves alone."""
    controller, _overlay, store = _controller(
        tmp_path, notes=[f"n{i}" for i in range(5)]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    row = controller.cursor
    assert row == 2
    target_id = controller._entry_at_unified_index(row).id

    controller.handle(_event(ecodes.KEY_J), shift_down=set())

    # The note was pinned and re-sorted to the top of its band...
    entries = store.read_entries_sorted()
    assert entries[0].id == target_id
    assert entries[0].pinned is True
    # ...but the selector stayed on the same row rather than jumping with it.
    assert controller.cursor == row
    assert controller._entry_at_unified_index(row).id != target_id


def test_j_is_inert_when_ctrl_or_alt_held(tmp_path):
    """Ctrl+J / Alt+J must not toggle pin."""
    controller, _overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_J), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_J), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].pinned is False


def test_pin_glyph_renders_on_pinned_note(tmp_path):
    """A pinned note shows the pushpin glyph in the browse row."""
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    store.toggle_pin_at(0)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = overlay.last_update()
    assert PIN_MARKER in text
    assert build_pin_badge() in text


def test_chronotype_glyph_renders_for_each_band(tmp_path):
    """F5 banding puts a distinct moon-phase glyph on the row for every band."""
    from src.notes.notes_store import CHRONOTYPES
    from src.overlay.notes_display import build_chronotype_badge

    seen = set()
    for band in CHRONOTYPES:
        controller, overlay, store = _controller(tmp_path / band, notes=["ship it"])
        store.set_chronotype_at(0, band)
        controller.open_for_trigger(ecodes.KEY_DOWN)
        text = overlay.last_update()
        badge = build_chronotype_badge(band)
        assert badge, f"{band} must have a glyph"
        assert badge in text
        seen.add(badge)
    assert len(seen) == len(CHRONOTYPES), "each band needs its own glyph"


def test_chronotype_glyph_absent_for_unbanded_note(tmp_path):
    """A note with no chronotype renders no band glyph at all."""
    from src.notes.notes_store import CHRONOTYPES
    from src.overlay.notes_display import build_chronotype_badge

    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = overlay.last_update()
    assert store.read_entries_sorted()[0].chronotype is None
    for band in CHRONOTYPES:
        assert build_chronotype_badge(band) not in text


def test_chronotype_cycle_key_adds_glyph_to_row(tmp_path):
    """Pressing F5 on a note immediately shows its new band glyph."""
    from src.hotkey.notes_keymap import CHRONOTYPE_KEYCODE
    from src.overlay.notes_display import build_chronotype_badge

    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(CHRONOTYPE_KEYCODE), shift_down=set())
    band = store.read_entries_sorted()[0].chronotype
    assert band is not None
    assert build_chronotype_badge(band) in overlay.last_update()


def test_pin_glyph_is_leftmost_after_caret_and_before_project_square(tmp_path):
    """Pin sits right of ``▶`` and left of the project square with tight spacing."""
    from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup

    controller, overlay, store = _controller(tmp_path, notes=["ship it", "other"])
    project = store.add_project("web", (10, 20, 30))
    # Pin + project + night on "ship it" only; sort may move it but pin stays on it.
    index = next(
        i for i, entry in enumerate(store.read_entries_sorted()) if entry.text == "ship it"
    )
    store.set_project_at(index, project.id)
    index = next(
        i for i, entry in enumerate(store.read_entries_sorted()) if entry.text == "ship it"
    )
    store.toggle_pin_at(index)
    index = next(
        i for i, entry in enumerate(store.read_entries_sorted()) if entry.text == "ship it"
    )
    store.toggle_night_mode_at(index)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Ensure selection is on the pinned note.
    for _ in range(3):
        raw = overlay.last_update()
        selected = next(
            (line for line in raw.splitlines() if "ship it" in line and "▶" in line),
            None,
        )
        if selected is not None:
            break
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert selected is not None
    # Raw: caret before pin (never pin before caret); pin before night.
    caret_at = selected.index("▶")
    pin_at = selected.index(PIN_MARKER)
    night_at = selected.index(NIGHT_MODE_MARKER)
    assert caret_at < pin_at < night_at
    assert PROJECT_ROW_MARKER in selected
    # Shipped plain: ▶ 📌 ■ 🌙 ship it (caret, pin, square, night).
    plain, _ = notes_overlay_markup(format_notes_overlay_text(selected, 200))
    assert plain.startswith("▶ 📌 ■ 🌙 ship it"), plain
    # Unselected pinned row keeps pin leftmost after indent (no caret).
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    raw = overlay.last_update()
    unselected = next(line for line in raw.splitlines() if "ship it" in line)
    assert "▶" not in unselected or unselected.index("▶") > unselected.index("ship it")
    plain_u, _ = notes_overlay_markup(format_notes_overlay_text(unselected, 200))
    # Indent + pin + square + night + text; no double spaces.
    assert plain_u.startswith("  📌 ■ 🌙 ship it"), plain_u
    assert "  📌" in plain_u or plain_u.startswith("📌")
    assert "📌  " not in plain_u
    assert "■  " not in plain_u


def test_unpinned_row_has_no_leading_pin_gap(tmp_path):
    """Unpinned rows must not reserve empty space where the pin would sit."""
    from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup

    controller, overlay, store = _controller(tmp_path, notes=["loose note"])
    project = store.add_project("web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    selected = next(
        line for line in overlay.last_update().splitlines() if "loose note" in line and "▶" in line
    )
    plain, _ = notes_overlay_markup(format_notes_overlay_text(selected, 200))
    assert plain.startswith("▶ ■ loose note"), plain
    assert PIN_MARKER not in plain


def test_k_is_inert_when_ctrl_or_alt_held(tmp_path):
    """Ctrl+K / Alt+K must not toggle night mode (that combination is compose)."""
    controller, _overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_K), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_K), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].night_mode is False


def test_night_mode_moon_glyph_renders_right_of_project_square(tmp_path):
    """A tagged, night-mode note shows the moon immediately right of the square."""
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    project = store.add_project("web", (10, 20, 30))
    store.set_project_at(0, project.id)
    store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=False, priority=None,
        project=project.id, daily=False, tags=[], night_mode=True,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = overlay.last_update()

    assert NIGHT_MODE_MARKER in text
    square_index = text.index(PROJECT_ROW_MARKER)
    moon_index = text.index(NIGHT_MODE_MARKER)
    assert moon_index > square_index


def test_night_mode_launch_appends_autonomous_suffix(tmp_path):
    """Alt+Enter on a configured, night-mode todo insta-sends with the suffix.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=True, priority=None,
        project=project.id, daily=False, tags=[], agent_harness="ca",
        agent_model="gpt-6-astra", agent_effort="high", night_mode=True,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    launcher.assert_called_once()
    argv = launcher.call_args.args[0]
    assert argv[-1].endswith(STARTUP_SUFFIX + NIGHT_MODE_PROMPT_SUFFIX)
    assert argv[-1].count(NIGHT_MODE_PROMPT_SUFFIX) == 1
    assert "not ask any questions" in argv[-1].lower()
    assert "overnight" in argv[-1].lower()
    assert "morning" in argv[-1].lower()
    assert NIGHT_MODE_PROMPT_SUFFIX not in argv[0]
    print(None)


def test_compose_ctrl_k_toggles_night_mode_badge(tmp_path):
    """Ctrl+K in compose flips the compose night-mode flag and shows the moon."""
    controller, overlay, _store = _controller(tmp_path)
    controller.enter_compose()
    assert controller._compose_night_mode is False

    controller.handle(_event(ecodes.KEY_K), shift_down=set(), ctrl_down=True)

    assert controller._compose_night_mode is True
    assert NIGHT_MODE_MARKER in overlay.last_update()
    # The hint mentions the binding.
    assert "Ctrl+K night mode" in overlay.last_update()


def test_compose_night_mode_persists_on_save(tmp_path):
    """Saving a compose with night mode on writes the flag to the store."""
    controller, overlay, store = _controller(tmp_path)
    controller.enter_compose()
    controller.handle(_event(ecodes.KEY_K), shift_down=set(), ctrl_down=True)
    _type(controller, "ship it")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert store.read_entries_sorted()[0].night_mode is True


def test_navigation_indices_follows_flat_section_order_for_chained_notes(tmp_path):
    """Navigation follows section order when chained notes render in Blocked."""
    controller, overlay, _ = _controller(
        tmp_path,
        notes=["child task", "later task", "parent task"],
        blocked=["standalone blocked"],
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Chain "child task" behind "parent task".
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    indices = controller._navigation_indices()
    entries = [controller._entry_at_unified_index(i) for i in indices]
    texts = [entry.text for entry in entries if entry is not None]
    assert indices == list(range(len(controller.notes)))
    assert texts.index("parent task") < texts.index("child task")
    assert texts.index("later task") < texts.index("child task")
    manually_blocked = next(
        line for line in overlay.last_update().splitlines()
        if "standalone blocked" in line
    )
    assert "Manually blocked" in manually_blocked


def test_navigation_indices_is_cached_across_keypresses(tmp_path):
    """Up/Down reuse the active row order across repeated keypresses.

    _navigation_indices is invoked on every arrow press, so repeated presses
    reuse the same list object until the active notes change.
    """
    controller, _, _ = _controller(
        tmp_path, notes=[f"task {i}" for i in range(300)]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    first = controller._navigation_indices()
    # Simulate a long autorepeat hold: many consecutive down moves.
    for _ in range(200):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    second = controller._navigation_indices()
    assert first is second  # same cached list identity => no recompute
    assert second == list(range(len(controller.notes)))


def test_navigation_indices_cache_invalidated_on_reload(tmp_path):
    """Mutating the lists must rebuild the cached order, not reuse a stale one.

    This guards against a list change (e.g. a note promoted into In Progress)
    leaving the cursor navigating a frozen copy of the old order.
    """
    controller, _, store = _controller(
        tmp_path, notes=["todo a", "todo b"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    before = controller._navigation_indices()
    assert before == [0, 1]
    # Promote a new task into In Progress, then reload the active lists.
    controller.in_progress_store.add("in progress task")
    controller._reload_active_lists()
    after = controller._navigation_indices()
    after_entries = [controller._entry_at_unified_index(i).text for i in after]
    # The promoted in-progress task leads the active order; the two todos and
    # the new task are all present (store sorts independently of insertion).
    assert after_entries[0] == "in progress task"
    assert set(after_entries) == {"in progress task", "todo a", "todo b"}
    assert after is not before


def test_navigation_indices_stay_fast_under_repeated_down_moves(tmp_path):
    """200 consecutive Down moves must not recompute the O(n^2) order.

    Regression for the notes-menu lag: each arrow press used to rebuild the
    navigation order from scratch (a recursive subtree walk with a linear-scan
    index lookup per note), so the per-step cost grew with the square of the
    list size and holding the key stalled the evdev thread. With the order
    cached, each move is just an index lookup plus a cursor advance.

    ``_move_down`` is exercised directly to isolate the navigation cost from the
    (separate, O(n) per step) overlay render, which dominates only at lists far
    larger than the real menu.
    """
    n = 2000
    controller, _, _ = _controller(
        tmp_path, notes=[f"task {i}" for i in range(n)]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Warm the cache: the order is built once (O(n^2)) here, not per keypress.
    controller._navigation_indices()
    start = time.perf_counter()
    for _ in range(200):
        controller._move_down()
    elapsed = time.perf_counter() - start
    # Each of the 200 moves reuses the cached order: sub-millisecond total.
    assert elapsed < 0.05, f"navigation took {elapsed*1000:.0f}ms for 200 moves"
    # The cursor advanced through the list without disturbing the cached order.
    assert controller._navigation_indices() is controller._navigation_indices_cache


def test_agent_title_falls_back_to_persisted_task_after_reboot(tmp_path):
    """With no live tmux title, the row shows the stored agent_task summary."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_agent_task_by_id(
        entry.id, "🪟Align task · phrase_automation · feature/align-task"
    )
    controller.set_agent_title_provider(lambda note_id: None)
    controller._reload_active_lists()
    stored = controller.in_progress_entries[0]

    assert controller._agent_title_for_entry(stored) == "Align task"


def test_agent_title_survives_moving_task_to_done(tmp_path):
    """A task marked done keeps rendering its persisted AI summary.

    Regression: the row renderer only showed the AI title for in-progress rows
    in the active list, so the summary vanished the moment the task moved to
    ``done_notes`` even though ``agent_task`` was persisted on the note.
    """
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_agent_task_by_id(
        entry.id, "🪟Align task · phrase_automation · feature/align-task"
    )
    controller.set_agent_title_provider(lambda note_id: None)
    moved = controller.in_progress_store.move_at_to(0, "done_notes")
    assert moved is not None and moved.agent_task is not None

    controller.enter_done_view()

    assert controller.list_kind == "done"
    assert "Align task" in overlay.last_update()


def test_agent_title_survives_deleting_task_into_history(tmp_path):
    """A task deleted into the used-notes history keeps its AI summary row."""
    controller, overlay, _ = _controller(
        tmp_path, in_progress=["linked task"], with_done_store=False
    )
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_agent_task_by_id(
        entry.id, "🪟Align task · phrase_automation · feature/align-task"
    )
    controller.set_agent_title_provider(lambda note_id: None)
    moved = controller.in_progress_store.move_at_to(
        0, "used_notes", target_cap=controller.history_store.max_entries
    )
    assert moved is not None and moved.agent_task is not None

    controller.enter_history_view()

    assert controller.list_kind == "history"
    assert "Align task" in overlay.last_update()


def test_agent_title_survives_demotion_back_to_todo(tmp_path):
    """A note demoted from in-progress back to todo keeps its AI summary."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_agent_task_by_id(
        entry.id, "🪟Align task · phrase_automation · feature/align-task"
    )
    controller.set_agent_title_provider(lambda note_id: None)
    assert controller.in_progress_store.move_at_to(0, "current_notes") is not None

    controller.open_for_trigger(ecodes.KEY_DOWN)

    assert "Align task" in overlay.last_update()


def test_agent_title_keeps_worktree_but_drops_project(tmp_path):
    """``ai - project - worktree`` titles render as ``ai - worktree``."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_agent_title_provider(
        lambda note_id: (
            "Align task - phrase_automation - phrase_automation-wt-align"
            if note_id == entry.id
            else None
        )
    )

    assert (
        controller._agent_title_for_entry(entry)
        == "Align task - phrase_automation-wt-align"
    )


def test_agent_title_main_checkout_drops_duplicate_project_label(tmp_path):
    """When worktree == project (main checkout) only the AI summary shows."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_agent_title_provider(
        lambda note_id: (
            "Align task - phrase_automation - phrase_automation"
            if note_id == entry.id
            else None
        )
    )

    assert controller._agent_title_for_entry(entry) == "Align task"


def test_agent_title_hyphenated_prose_left_untouched(tmp_path):
    """`` - `` inside plain prose (segments with spaces) is not stripped."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_agent_title_provider(
        lambda note_id: (
            "Fix a bug - then run tests - and report back"
            if note_id == entry.id
            else None
        )
    )

    assert (
        controller._agent_title_for_entry(entry)
        == "Fix a bug - then run tests - and report back"
    )


def test_sanitize_agent_title_main_checkout_no_worktree_placeholder():
    """ACC main-checkout label ``no worktree`` drops project + placeholder.

    Live ACC titles for Codex/Claude/Grok all use this multi-word placeholder
    when the session is on the main checkout. The space inside the placeholder
    must not disqualify the ``ai - project - worktree`` shape.
    """
    assert ACC_MAIN_CHECKOUT_WORKTREE_LABEL == "no worktree"
    assert (
        sanitize_agent_title(
            "Fix workspace display for all harnesses - phrase_automation - no worktree"
        )
        == "Fix workspace display for all harnesses"
    )
    # AI body itself may contain `` - ``; right-split keeps it intact.
    assert (
        sanitize_agent_title(
            "Add hotkey to remove model - and keep it - phrase_automation - no worktree"
        )
        == "Add hotkey to remove model - and keep it"
    )


def test_sanitize_agent_title_harness_main_and_linked_worktree_fixtures():
    """Codex / Claude / Grok title samples map to the same display rules.

    Each harness publishes the shared ACC ``ai - project - worktree`` contract;
    sanitization must be harness-agnostic.
    """
    harness_cases = [
        # Codex — main checkout
        (
            "Auto schedule rate limited instances - phrase_automation - no worktree",
            "Auto schedule rate limited instances",
        ),
        # Codex — linked worktree
        (
            "Auto schedule rate limited instances - phrase_automation"
            " - phrase_automation-wt-feat-ratelimit-autoschedule",
            "Auto schedule rate limited instances"
            " - phrase_automation-wt-feat-ratelimit-autoschedule",
        ),
        # Claude — main checkout
        (
            "Daily 24hr timeline - phrase_automation - no worktree",
            "Daily 24hr timeline",
        ),
        # Claude — linked worktree (short basename)
        (
            "Kitty Code Review Automation - phrase_automation - review-window-size",
            "Kitty Code Review Automation - review-window-size",
        ),
        # Claude — linked worktree (shared-store basename)
        (
            "Fix notes hotkey consistency - phrase_automation"
            " - phrase_automation-wt-fix-notes-hotkey-consistency",
            "Fix notes hotkey consistency"
            " - phrase_automation-wt-fix-notes-hotkey-consistency",
        ),
        # Grok — main checkout
        (
            "Dynamic background color - phrase_automation - no worktree",
            "Dynamic background color",
        ),
        # Grok — linked worktree
        (
            "Workspace audio indicators - phrase_automation"
            " - phrase_automation-wt-feat-workspace-ready-sounds",
            "Workspace audio indicators"
            " - phrase_automation-wt-feat-workspace-ready-sounds",
        ),
        # Grok — this goal's own title shape
        (
            "Fix workspace display for all harnesses - phrase_automation - no worktree",
            "Fix workspace display for all harnesses",
        ),
    ]
    for raw, expected in harness_cases:
        assert sanitize_agent_title(raw) == expected, raw


def test_sanitize_agent_title_legacy_dot_and_prose_and_project_eq_worktree():
    """Legacy · titles, hyphenated prose, and project==worktree stay correct."""
    assert (
        sanitize_agent_title("🪟Align task · phrase_automation · feature/align-task")
        == "Align task"
    )
    assert (
        sanitize_agent_title("Align task - phrase_automation - phrase_automation")
        == "Align task"
    )
    assert (
        sanitize_agent_title("Fix a bug - then run tests - and report back")
        == "Fix a bug - then run tests - and report back"
    )
    # Mid-prompt hyphens + linked worktree keep the AI body intact.
    assert (
        sanitize_agent_title(
            "Do A - then B - phrase_automation - phrase_automation-wt-task"
        )
        == "Do A - then B - phrase_automation-wt-task"
    )


def test_agent_title_for_entry_uses_no_worktree_placeholder_path(tmp_path):
    """``_agent_title_for_entry`` routes ACC main-checkout titles through the
    pure sanitizer so in-progress rows never show `` - project - no worktree``.
    """
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_agent_title_provider(
        lambda note_id: (
            "Fix workspace display for all harnesses - phrase_automation - no worktree"
            if note_id == entry.id
            else None
        )
    )

    assert (
        controller._agent_title_for_entry(entry)
        == "Fix workspace display for all harnesses"
    )


def test_agent_title_for_entry_persisted_no_worktree_agent_task(tmp_path):
    """Persisted agent_task with ACC main-checkout shape also sanitizes."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_agent_task_by_id(
        entry.id,
        "Daily 24hr timeline - phrase_automation - no worktree",
    )
    controller.set_agent_title_provider(lambda note_id: None)
    controller._reload_active_lists()
    stored = controller.in_progress_entries[0]

    assert controller._agent_title_for_entry(stored) == "Daily 24hr timeline"


def test_priority_key_applies_to_all_marked_notes(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    # Shift+Down marks "c" and "b"; H must set BOTH high, not just the cursor.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    priorities = {e.text: e.priority for e in store.read_entries_sorted()}
    assert priorities["b"] == "high"
    assert priorities["c"] == "high"
    assert priorities["a"] is None


def test_priority_converges_mixed_selection_instead_of_toggling(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    # "c" is already high; the cursor note "b" is not. Pressing H with both
    # marked converges the pair on the cursor note's resulting state (high)
    # rather than toggling "c" back off.
    index = [e.text for e in store.read_entries_sorted()].index("c")
    store.set_priority_at(index, "high")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    priorities = {e.text: e.priority for e in store.read_entries_sorted()}
    assert priorities["b"] == "high"
    assert priorities["c"] == "high"


def test_night_mode_key_applies_to_all_marked_notes(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_K), shift_down=set())
    flags = {e.text: e.night_mode for e in store.read_entries_sorted()}
    assert flags["b"] is True
    assert flags["c"] is True
    assert flags["a"] is False

# -- Ctrl+W workspace filters ----------------------------------------------


def _workspace_filter_setup(tmp_path, workspace=2):
    """Three notes: one tagged to a workspace-2 project, one tagged to a
    different workspace, and one with no project at all."""
    controller, overlay, store = _controller(
        tmp_path, notes=["on-workspace", "other-workspace", "unprojected"]
    )
    pa = store.add_project("aa", (10, 20, 30))
    pb = store.add_project("bb", (40, 50, 60))
    store.set_project_workspace(pa.id, workspace)
    store.set_project_workspace(pb.id, (workspace % 10) + 1)
    for text, project_id in (("on-workspace", pa.id), ("other-workspace", pb.id)):
        index = next(
            i
            for i, entry in enumerate(store.read_entries_sorted())
            if entry.text == text
        )
        store.set_project_at(index, project_id)
    return controller, overlay, store, pa, pb


def test_ctrl_w_hides_unprojected_notes_from_workspace_filter(tmp_path):
    controller, overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ):
        controller.handle(
            _event(ecodes.KEY_W), shift_down=set(), ctrl_down=True, right_ctrl_down=False
        )
    assert controller._workspace_filter_active is True
    assert "on-workspace" in controller.notes
    assert "unprojected" not in controller.notes
    # Notes tagged to a different workspace must stay hidden.
    assert "other-workspace" not in controller.notes


def test_ctrl_w_without_any_assigned_project_shows_no_notes(tmp_path):
    # No project is assigned to the active workspace (both projects live on
    # another workspace), so the project-only filter has no matching notes.
    controller, overlay, store = _controller(
        tmp_path, notes=["on-other", "unprojected"]
    )
    pa = store.add_project("aa", (10, 20, 30))
    pb = store.add_project("bb", (40, 50, 60))
    store.set_project_workspace(pa.id, 1)
    store.set_project_workspace(pb.id, 1)
    store.set_project_at(1, pa.id)  # "on-other" lives on workspace 1
    controller.open_for_trigger(ecodes.KEY_DOWN)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=5
    ):
        controller.handle(
            _event(ecodes.KEY_W), shift_down=set(), ctrl_down=True, right_ctrl_down=False
        )
    assert controller._workspace_filter_active is True
    assert controller.notes == []


def test_ctrl_w_filter_set_excludes_none(tmp_path):
    controller, overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ):
        controller.handle(
            _event(ecodes.KEY_W), shift_down=set(), ctrl_down=True, right_ctrl_down=False
        )
    # Plain Ctrl+W is the project-only view.
    from src.notes.browse_filter import FILTER_NONE
    assert FILTER_NONE not in controller._workspace_filter
    assert len(controller._workspace_filter) == 1  # one project id


def test_ctrl_shift_w_keeps_the_previous_unprojected_workspace_view(tmp_path):
    controller, overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ):
        controller.handle(
            _event(ecodes.KEY_W),
            shift_down={ecodes.KEY_LEFTSHIFT},
            ctrl_down=True,
            right_ctrl_down=False,
        )
    assert controller._workspace_filter_active is True
    assert controller._workspace_filter_include_unprojected is True
    assert "on-workspace" in controller.notes
    assert "unprojected" in controller.notes
    assert "other-workspace" not in controller.notes

    from src.notes.browse_filter import FILTER_NONE
    assert FILTER_NONE in controller._workspace_filter


def test_workspace_filter_chords_switch_views_and_toggle_off(tmp_path):
    controller, overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ):
        controller.handle(
            _event(ecodes.KEY_W), shift_down=set(), ctrl_down=True, right_ctrl_down=False
        )
        assert "unprojected" not in controller.notes
        controller.handle(
            _event(ecodes.KEY_W),
            shift_down={ecodes.KEY_LEFTSHIFT},
            ctrl_down=True,
            right_ctrl_down=False,
        )
        assert controller._workspace_filter_active is True
        assert "unprojected" in controller.notes
        controller.handle(
            _event(ecodes.KEY_W),
            shift_down={ecodes.KEY_LEFTSHIFT},
            ctrl_down=True,
            right_ctrl_down=False,
        )
    assert controller._workspace_filter_active is False
    assert controller._workspace_filter_include_unprojected is False
    assert sorted(controller.notes) == [
        "on-workspace",
        "other-workspace",
        "unprojected",
    ]


def test_ctrl_w_toggle_off_clears_filter_and_shows_everything(tmp_path):
    controller, overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ):
        controller.handle(
            _event(ecodes.KEY_W), shift_down=set(), ctrl_down=True, right_ctrl_down=False
        )
        assert "other-workspace" not in controller.notes
        controller.handle(
            _event(ecodes.KEY_W), shift_down=set(), ctrl_down=True, right_ctrl_down=False
        )
    assert controller._workspace_filter_active is False
    assert sorted(controller.notes) == [
        "on-workspace",
        "other-workspace",
        "unprojected",
    ]


def _press_ctrl_w(controller, workspace, *, shift=False):
    """Press Ctrl+W (or Ctrl+Shift+W) as if the desktop were on ``workspace``."""
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=workspace
    ):
        controller.handle(
            _event(ecodes.KEY_W),
            shift_down={ecodes.KEY_LEFTSHIFT} if shift else set(),
            ctrl_down=True,
            right_ctrl_down=False,
        )


def _reopen_on(controller, workspace):
    """Close the overlay and reopen it as if the desktop were on ``workspace``."""
    controller.reset(force=True)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=workspace
    ):
        controller.open_for_trigger(ecodes.KEY_DOWN)


def _park_and_resume_on(controller, workspace):
    """Park the session with Ctrl+Esc and resume it on ``workspace``."""
    controller.suspend_session()
    assert controller._suspended_session is not None
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=workspace
    ):
        controller.open_for_trigger(ecodes.KEY_DOWN)


def test_parked_session_resumed_on_another_workspace_re_resolves_the_filter(tmp_path):
    # Reported live: Ctrl+W on workspace 4, park, reopen on workspace 5 -> the
    # workspace 4 wall was still in force there because the resume path
    # restored the snapshot verbatim and never re-resolved it.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=4)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 4, shift=False)
    assert controller._workspace_filter_active is True

    _park_and_resume_on(controller, 5)
    assert controller._workspace_filter_active is False
    assert sorted(controller.notes) == [
        "on-workspace",
        "other-workspace",
        "unprojected",
    ]

    _park_and_resume_on(controller, 4)
    assert controller._workspace_filter_active is True
    assert controller._workspace_filter_workspace == 4


def test_turning_the_filter_off_on_a_resumed_workspace_leaves_the_original_on(tmp_path):
    # The second half of the live report: turning it off on workspace 5 also
    # turned it off back on workspace 4, because the toggle forgot whichever
    # workspace the stale resolved view pointed at instead of the live desktop.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=4)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 4, shift=False)
    _park_and_resume_on(controller, 5)

    # Press Ctrl+W twice on workspace 5: on, then off again.
    _press_ctrl_w(controller, 5, shift=False)
    assert controller._workspace_filter_modes.get(5) is False
    _press_ctrl_w(controller, 5, shift=False)
    assert 5 not in controller._workspace_filter_modes

    # Workspace 4 must be untouched by all of that.
    assert controller._workspace_filter_modes.get(4) is False
    _park_and_resume_on(controller, 4)
    assert controller._workspace_filter_active is True


def test_toggle_reads_the_live_desktop_not_the_resolved_view(tmp_path):
    # Even without a park, a press must act on the desktop the user is on now.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=4)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 4, shift=False)
    # Same chord, but the desktop moved under the still-open session: this is
    # workspace 5's first press, so it arms 5 rather than disarming 4.
    _press_ctrl_w(controller, 5, shift=False)
    assert controller._workspace_filter_modes == {4: False, 5: False}
    assert controller._workspace_filter_workspace == 5


def test_workspace_filter_setting_is_remembered_per_workspace(tmp_path):
    # Ctrl+Shift+W on workspace 2 must not follow the user to workspace 5:
    # each desktop keeps whatever it was last set to.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 2, shift=True)
    assert controller._workspace_filter_active is True
    assert controller._workspace_filter_include_unprojected is True

    # Workspace 5 has no remembered setting, so it opens unfiltered.
    _reopen_on(controller, 5)
    assert controller._workspace_filter_active is False
    assert sorted(controller.notes) == [
        "on-workspace",
        "other-workspace",
        "unprojected",
    ]

    # Returning to workspace 2 restores its Ctrl+Shift+W view.
    _reopen_on(controller, 2)
    assert controller._workspace_filter_active is True
    assert controller._workspace_filter_include_unprojected is True


def test_each_workspace_remembers_its_own_filter_variant(tmp_path):
    # Workspace 2 on plain Ctrl+W, workspace 5 on Ctrl+Shift+W: reopening on
    # either restores that workspace's own variant, not the other's.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 2, shift=False)
    _reopen_on(controller, 5)
    _press_ctrl_w(controller, 5, shift=True)

    _reopen_on(controller, 2)
    assert controller._workspace_filter_active is True
    assert controller._workspace_filter_include_unprojected is False

    _reopen_on(controller, 5)
    assert controller._workspace_filter_active is True
    assert controller._workspace_filter_include_unprojected is True


def test_toggling_off_only_forgets_the_current_workspace(tmp_path):
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 2, shift=False)
    _reopen_on(controller, 5)
    _press_ctrl_w(controller, 5, shift=False)

    # Turn it back off on workspace 5 only.
    _press_ctrl_w(controller, 5, shift=False)
    assert controller._workspace_filter_active is False

    _reopen_on(controller, 5)
    assert controller._workspace_filter_active is False
    # Workspace 2 kept its own setting.
    _reopen_on(controller, 2)
    assert controller._workspace_filter_active is True


def test_unknown_desktop_falls_back_to_no_filter_but_keeps_the_memory(tmp_path):
    # A failing desktop lookup must not filter against a stale workspace, and
    # must not wipe the remembered setting either — it returns with the desktop.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 2, shift=False)

    _reopen_on(controller, None)
    assert controller._workspace_filter_active is False
    assert sorted(controller.notes) == [
        "on-workspace",
        "other-workspace",
        "unprojected",
    ]

    _reopen_on(controller, 2)
    assert controller._workspace_filter_active is True


def test_workspace_filter_modes_persist_across_controller_restart(tmp_path):
    """A second controller on the same store restores each saved view."""
    controller, _overlay, _store, _a, _b = _workspace_filter_setup(
        tmp_path, workspace=2
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 2, shift=False)
    _press_ctrl_w(controller, 5, shift=True)

    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert document["workspace_filter_modes"] == {"2": False, "5": True}

    restarted, _overlay, _store, _a, _b = _workspace_filter_setup(
        tmp_path, workspace=2
    )
    assert restarted._workspace_filter_modes == {2: False, 5: True}

    restarted.open_for_trigger(ecodes.KEY_DOWN)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=5
    ):
        pass
    # The fresh open above was on the test host desktop; force a reopen on 5.
    _reopen_on(restarted, 5)
    assert restarted._workspace_filter_active is True
    assert restarted._workspace_filter_include_unprojected is True

    _reopen_on(restarted, 2)
    assert restarted._workspace_filter_active is True
    assert restarted._workspace_filter_include_unprojected is False


def test_workspace_filter_toggle_off_persists_the_removal(tmp_path):
    """Turning a view off removes its saved key for the next start too."""
    controller, _overlay, _store, _a, _b = _workspace_filter_setup(
        tmp_path, workspace=2
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 2, shift=True)
    _press_ctrl_w(controller, 2, shift=True)

    assert controller._workspace_filter_modes == {}
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert "workspace_filter_modes" not in document


def test_persisting_workspace_filter_mode_failure_keeps_toggle_working(tmp_path):
    """A failed best-effort write must not break the chord or lose state."""
    controller, _overlay, store, _a, _b = _workspace_filter_setup(
        tmp_path, workspace=2
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    with patch.object(
        store,
        "write_workspace_filter_modes",
        side_effect=OSError("disk unavailable"),
    ):
        _press_ctrl_w(controller, 2, shift=True)

    assert controller._workspace_filter_modes == {2: True}
    assert controller._workspace_filter_active is True


def test_workspace_is_captured_once_and_reused_for_list_reloads(tmp_path):
    # Capture the desktop on entry for workspace pinning and Trello, then
    # reuse it during CX/model edits instead of blocking the evdev thread.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ) as lookup:
        controller.open_for_trigger(ecodes.KEY_DOWN)
        assert lookup.call_count == 1
        controller._reload_active_lists()
        controller._reload_active_lists()
    assert lookup.call_count == 1
    assert controller._workspace_filter_active is False


def test_project_cycle_default_follows_the_reopened_workspace(tmp_path):
    # The Ctrl+Alt+←/→ scope and the new-note default read the resolved view,
    # so they follow the workspace the overlay was reopened on.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    on_two = store.add_project("aa", (10, 20, 30))
    on_five = store.add_project("bb", (40, 50, 60))
    store.set_project_workspace(on_two.id, 2)
    store.set_project_workspace(on_five.id, 5)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 2, shift=True)
    # Reopen before arming workspace 5: pressing the same chord twice inside
    # one session is the toggle-off path (the desktop cannot change while the
    # overlay holds its grab, so a second press is always a deliberate toggle).
    _reopen_on(controller, 5)
    _press_ctrl_w(controller, 5, shift=True)

    _reopen_on(controller, 5)
    controller.enter_compose()
    assert controller._compose_project == on_five.id

    _reopen_on(controller, 2)
    controller.enter_compose()
    assert controller._compose_project == on_two.id


def test_compose_alt_l_cycles_draft_model_forward(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.enter_compose()
    cycle = controller._model_cycle()
    assert len(cycle) > 2

    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)

    expected_model, expected_cli = cycle[1]
    assert controller.mode == "compose"
    assert controller._compose_agent_model == expected_model
    assert controller._compose_agent_harness == expected_cli
    # The draft badge now shows the selected model in the compose overlay.
    assert expected_model.upper() in overlay.last_update()
    # No note text was typed by the Alt-chorded key.
    assert controller._editor.buffer == ""


def test_compose_alt_k_cycles_draft_model_back_and_wraps(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.enter_compose()
    cycle = controller._model_cycle()

    controller.handle(_event(ecodes.KEY_K), shift_down=set(), alt_down=True)

    expected_model, expected_cli = cycle[-1]
    assert controller._compose_agent_model == expected_model
    assert controller._compose_agent_harness == expected_cli

    # Stepping forward from the last entry wraps back to the cleared slot.
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert controller._compose_agent_model is None
    assert controller._compose_agent_harness is None


def test_compose_plain_k_and_l_still_type_note_text(tmp_path):
    controller, _overlay, _store = _controller(tmp_path)
    controller.enter_compose()

    controller.handle(_event(ecodes.KEY_K), shift_down=set())
    controller.handle(_event(ecodes.KEY_L), shift_down=set())

    assert controller._editor.buffer == "kl"
    assert controller._compose_agent_harness is None
    assert controller._compose_agent_model is None


def test_compose_plain_backspace_still_deletes_a_character(tmp_path):
    """Plain Backspace must keep editing the note text, not clear the model."""
    controller, _overlay, _store = _controller(tmp_path)
    controller.enter_compose()
    controller.handle(_event(ecodes.KEY_K), shift_down=set())
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert controller._editor.buffer == "k"
    assert controller._compose_agent_model is not None

    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())

    assert controller._editor.buffer == ""
    # The model that Alt+L set is untouched by plain Backspace.
    assert controller._compose_agent_model is not None


def test_compose_alt_backspace_clears_draft_model_in_one_press(tmp_path):
    """Alt+Backspace clears the draft's model+provider without stepping the cycle."""
    toast_overlay = WorkflowRecordingOverlay()
    notifier = WorkflowNotifier(toast_overlay, hide_seconds=0.2)
    controller, overlay, _store = _controller(
        tmp_path, workflow_notifier=notifier
    )
    controller.enter_compose()
    cycle = controller._model_cycle()
    assert len(cycle) > 2

    # Set a concrete model on the draft.
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert controller._compose_agent_model is not None
    assert controller._compose_agent_harness is not None

    # Alt+Backspace clears it in one press.
    controller.handle(
        _event(ecodes.KEY_BACKSPACE), shift_down=set(), alt_down=True
    )

    assert controller._compose_agent_model is None
    assert controller._compose_agent_harness is None
    assert controller.mode == "compose"
    # No note text was typed by the chorded key.
    assert controller._editor.buffer == ""
    # The clear toast uses the dedicated "✕" marker.
    updates = [call[1] for call in toast_overlay.calls if call[0] == "update"]
    last_update = updates[-1]
    assert "NO MODEL" in last_update
    assert "✕" in last_update


def test_compose_alt_dot_and_comma_nudge_draft_reasoning_effort(tmp_path):
    controller, _overlay, _store = _controller(tmp_path)
    controller.enter_compose()

    # Raising from empty lands on the bottom canonical rung.
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert controller._compose_agent_effort == _REASONING_EFFORT_LEVELS[0]

    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert controller._compose_agent_effort == _REASONING_EFFORT_LEVELS[1]

    # Lowering steps back down, and lowering the bottom rung clears it.
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)
    assert controller._compose_agent_effort == _REASONING_EFFORT_LEVELS[0]
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)
    assert controller._compose_agent_effort is None
    # Lowering from cleared stays a no-op.
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)
    assert controller._compose_agent_effort is None
    assert controller.mode == "compose"


def test_compose_model_cycle_snaps_effort_and_persists_on_save(tmp_path):
    controller, _overlay, store = _controller(tmp_path)
    controller.enter_compose()
    cycle = controller._model_cycle()
    expected_model, expected_cli = cycle[1]

    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    expected_effort = controller._closest_effort_for_model(
        expected_model, expected_cli, _REASONING_EFFORT_LEVELS[0]
    )
    assert controller._compose_agent_effort == expected_effort

    _type(controller, "agent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.text == "agent task"
    assert entry.agent_harness == expected_cli
    assert entry.agent_model == expected_model
    assert entry.agent_effort == expected_effort


def test_compose_hint_advertises_model_and_effort_hotkeys(tmp_path):
    controller, overlay, _store = _controller(tmp_path)
    controller.enter_compose()

    hint = controller._compose_hint()
    assert "Alt+K/L model" in hint
    assert "Alt+I/O provider" in hint
    assert "Alt+,/. effort" in hint


def test_compose_provider_skip_forward_and_back(tmp_path):
    controller, _overlay, store = _controller(tmp_path)
    controller.enter_compose()
    groups = controller._model_provider_groups()
    assert groups, "expected at least one enabled provider group"

    # Unconfigured draft + Alt+O lands on the first model of the first group.
    controller.handle(_event(ecodes.KEY_O), shift_down=set(), alt_down=True)
    first_cli, first_models = groups[0]
    assert controller._compose_agent_harness == first_cli
    assert controller._compose_agent_model == first_models[0][0]

    # Alt+I from the first group wraps back to the last model of the
    # previous (wrapping) group, mirroring the browse-list behavior.
    controller.handle(_event(ecodes.KEY_I), shift_down=set(), alt_down=True)
    prev_cli, prev_models = groups[-1 if len(groups) > 1 else 0]
    assert controller._compose_agent_harness == prev_cli
    assert controller._compose_agent_model == prev_models[-1][0]

    # Draft state persists on save like the model-cycle hotkey.
    _type(controller, "provider task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    entry = store.read_entries_sorted()[0]
    assert entry.text == "provider task"
    assert entry.agent_harness == prev_cli
    assert entry.agent_model == prev_models[-1][0]


def test_compose_provider_skip_without_alt_types_text(tmp_path):
    controller, _overlay, _store = _controller(tmp_path)
    controller.enter_compose()

    controller.handle(_event(ecodes.KEY_I), shift_down=set())
    controller.handle(_event(ecodes.KEY_O), shift_down=set())

    assert controller._editor.buffer == "io"
    assert controller._compose_agent_harness is None
    assert controller._compose_agent_model is None


def _refined_note(store, text, refined):
    """Add a note and rewrite its text, keeping the original for F9 restore."""
    store.add(text)
    note_id = store.read_entries_sorted()[-1].id
    store.update_text_by_id(note_id, refined, record_original=True)
    return note_id


def test_f9_arms_restore_prompt_with_original_preview(tmp_path):
    from src.hotkey.notes_mode import ORIGINAL_RESTORE_KEYCODE

    controller, overlay, store = _controller(tmp_path)
    _refined_note(store, "buy milk", "Purchase whole milk from the corner shop")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    forward, binding, flush = controller.handle(
        _event(ORIGINAL_RESTORE_KEYCODE), shift_down=set()
    )

    assert (forward, binding, flush) == (False, None, None)
    assert controller._pending_original_restore is not None
    footer = overlay.last_update().splitlines()[-1]
    assert "restore original form" in footer
    assert "buy milk" in footer
    assert "enter-restore" in footer
    assert "esc-cancel" in footer


def test_f9_enter_restores_original_text(tmp_path):
    from src.hotkey.notes_mode import ORIGINAL_RESTORE_KEYCODE

    controller, _, store = _controller(tmp_path)
    _refined_note(store, "buy milk", "Purchase whole milk")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ORIGINAL_RESTORE_KEYCODE), shift_down=set())

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.text == "buy milk"
    # The undo copy is consumed so a later rewrite can capture a fresh one.
    assert entry.original_text is None
    assert controller._pending_original_restore is None
    assert controller.active is True


def test_f9_esc_leaves_refined_text_untouched(tmp_path):
    from src.hotkey.notes_mode import ORIGINAL_RESTORE_KEYCODE

    controller, _, store = _controller(tmp_path)
    _refined_note(store, "buy milk", "Purchase whole milk")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ORIGINAL_RESTORE_KEYCODE), shift_down=set())

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.text == "Purchase whole milk"
    assert entry.original_text == "buy milk"
    assert controller._pending_original_restore is None
    assert controller.active is True


def test_f9_on_note_without_saved_original_says_so(tmp_path):
    from src.hotkey.notes_mode import (
        NO_ORIGINAL_TEXT_MESSAGE,
        ORIGINAL_RESTORE_KEYCODE,
    )

    controller, overlay, store = _controller(tmp_path, notes=["never rewritten"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    forward, binding, flush = controller.handle(
        _event(ORIGINAL_RESTORE_KEYCODE), shift_down=set()
    )

    # Swallowed so the key never leaks to the focused window, but no prompt.
    assert (forward, binding, flush) == (False, None, None)
    assert controller._pending_original_restore is None
    assert store.read_entries_sorted()[0].text == "never rewritten"
    # A silent no-op reads as a dead key — the overlay has to explain itself.
    assert NO_ORIGINAL_TEXT_MESSAGE in overlay.last_update()


def test_f9_without_saved_original_flashes_red_popup_that_self_dismisses(
    tmp_path, monkeypatch
):
    from src.hotkey import notes_mode as notes_mode_module
    from src.hotkey.notes_mode import (
        CONFIRM_OVERLAY_COLOR,
        NO_ORIGINAL_TEXT_MESSAGE,
        ORIGINAL_RESTORE_KEYCODE,
    )

    monkeypatch.setattr(notes_mode_module, "MISSING_ORIGINAL_FLASH_SECONDS", 0.05)
    confirm = RecordingOverlay()
    controller, _, _ = _controller(
        tmp_path, notes=["never rewritten"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    hides_before = confirm.calls.count(("hide",))

    controller.handle(_event(ORIGINAL_RESTORE_KEYCODE), shift_down=set())

    # Danger red, not the purple restore color: nothing is being recovered.
    assert confirm.calls[-3] == ("set_color", CONFIRM_OVERLAY_COLOR)
    assert NO_ORIGINAL_TEXT_MESSAGE in confirm.last_update()
    assert controller._pending_original_restore is None
    # It is a warning, not a prompt: it goes away without any keypress.
    deadline = time.time() + 3.0
    while time.time() < deadline and confirm.calls.count(("hide",)) == hides_before:
        time.sleep(0.02)
    assert confirm.calls.count(("hide",)) == hides_before + 1


def test_missing_original_flash_never_closes_a_newer_popup(tmp_path, monkeypatch):
    from src.hotkey import notes_mode as notes_mode_module
    from src.hotkey.notes_mode import ORIGINAL_RESTORE_KEYCODE

    monkeypatch.setattr(notes_mode_module, "MISSING_ORIGINAL_FLASH_SECONDS", 0.05)
    confirm = RecordingOverlay()
    controller, _, _ = _controller(
        tmp_path, notes=["never rewritten"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ORIGINAL_RESTORE_KEYCODE), shift_down=set())

    # A real confirmation takes over the popup surface before the tick fires.
    controller._show_confirmation_popup("delete this note?")
    hides_after_takeover = confirm.calls.count(("hide",))
    time.sleep(0.3)

    assert confirm.calls.count(("hide",)) == hides_after_takeover
    assert confirm.last_update() == "delete this note?"


def test_f9_restore_prompt_swallows_unrelated_keys(tmp_path):
    from src.hotkey.notes_mode import ORIGINAL_RESTORE_KEYCODE

    controller, _, store = _controller(tmp_path)
    _refined_note(store, "buy milk", "Purchase whole milk")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ORIGINAL_RESTORE_KEYCODE), shift_down=set())

    for code in (ecodes.KEY_DOWN, ecodes.KEY_UP, ecodes.KEY_A):
        forward, binding, flush = controller.handle(_event(code), shift_down=set())
        assert (forward, binding, flush) == (False, None, None)

    assert controller._pending_original_restore is not None
    assert store.read_entries_sorted()[0].text == "Purchase whole milk"


# -- Ctrl+Alt+←/→ project cycling -------------------------------------------


def _enable_workspace_filter(controller, workspace=2, shift=False):
    """Turn on the Ctrl+W (or Ctrl+Shift+W) workspace filter for a test."""
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=workspace
    ):
        controller.handle(
            _event(ecodes.KEY_W),
            shift_down={ecodes.KEY_LEFTSHIFT} if shift else set(),
            ctrl_down=True,
            right_ctrl_down=False,
        )
    assert controller._workspace_filter_active is True


def _cycle(controller, code):
    """Press the Ctrl+Alt+←/→ project-cycle chord."""
    return controller.handle(
        _event(code), shift_down=set(), ctrl_down=True, alt_down=True
    )


def test_ctrl_alt_arrow_cycle_is_scoped_to_workspace_projects(tmp_path):
    # Two projects on workspace 2 and one elsewhere: with Ctrl+W on, the cycle
    # must visit only the workspace pair and never the outside project.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    on_a = store.add_project("aa", (10, 20, 30))
    on_b = store.add_project("bb", (40, 50, 60))
    off = store.add_project("cc", (70, 80, 90))
    store.set_project_workspace(on_a.id, 2)
    store.set_project_workspace(on_b.id, 2)
    store.set_project_workspace(off.id, 5)
    store.set_project_at(0, on_a.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _enable_workspace_filter(controller, workspace=2)

    _cycle(controller, ecodes.KEY_RIGHT)
    assert store.read_entries_sorted()[0].project == on_b.id
    # Wrapping forward off the last workspace project returns to the first
    # rather than stepping into the workspace-5 project.
    _cycle(controller, ecodes.KEY_RIGHT)
    assert store.read_entries_sorted()[0].project == on_a.id


def test_ctrl_shift_w_filter_scopes_the_cycle_and_the_new_note_default(tmp_path):
    # Ctrl+Shift+W (workspace filter that also shows unprojected notes) must
    # scope the cycle exactly like Ctrl+W. Its filter set carries FILTER_NONE,
    # so the scope has to come from the project's workspace assignment, not
    # from the filter set itself.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    on_a = store.add_project("aa", (10, 20, 30))
    on_b = store.add_project("bb", (40, 50, 60))
    off = store.add_project("cc", (70, 80, 90))
    store.set_project_workspace(on_a.id, 2)
    store.set_project_workspace(on_b.id, 2)
    store.set_project_workspace(off.id, 5)
    store.set_project_at(0, on_a.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _enable_workspace_filter(controller, workspace=2, shift=True)

    controller.enter_compose()
    assert controller._compose_project == on_a.id

    _cycle(controller, ecodes.KEY_RIGHT)
    assert controller._compose_project == on_b.id
    _cycle(controller, ecodes.KEY_RIGHT)
    assert controller._compose_project == on_a.id


def test_ctrl_alt_arrow_cycles_all_projects_when_workspace_has_none(tmp_path):
    # Workspace filter on but no project is assigned to this workspace: fall
    # back to the full list so the chord is never a dead key. Exercised through
    # compose, because the browse list is empty in this state (every note is
    # filtered out) and so has no row to retag.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    a = store.add_project("aa", (10, 20, 30))
    b = store.add_project("bb", (40, 50, 60))
    store.set_project_workspace(a.id, 1)
    store.set_project_workspace(b.id, 1)
    store.set_project_at(0, a.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _enable_workspace_filter(controller, workspace=2)

    controller.enter_compose()
    # No project belongs to this workspace, so there is no sensible default.
    assert controller._compose_project is None

    _cycle(controller, ecodes.KEY_RIGHT)
    assert controller._compose_project == a.id
    _cycle(controller, ecodes.KEY_RIGHT)
    assert controller._compose_project == b.id


def test_ctrl_alt_left_wraps_from_first_project_to_last(tmp_path):
    # The user's stated requirement: on project 1, Alt-style left goes to the
    # last project, and right from there comes back to the first.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    first = store.add_project("aa", (10, 20, 30))
    _mid = store.add_project("bb", (40, 50, 60))
    last = store.add_project("cc", (70, 80, 90))
    store.set_project_at(0, first.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    _cycle(controller, ecodes.KEY_LEFT)
    assert store.read_entries_sorted()[0].project == last.id

    _cycle(controller, ecodes.KEY_RIGHT)
    assert store.read_entries_sorted()[0].project == first.id


def test_ctrl_alt_arrow_without_workspace_filter_cycles_every_project(tmp_path):
    # Filter off: the cycle ignores workspace assignment entirely.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    on_ws = store.add_project("aa", (10, 20, 30))
    off_ws = store.add_project("cc", (70, 80, 90))
    store.set_project_workspace(on_ws.id, 2)
    store.set_project_workspace(off_ws.id, 5)
    store.set_project_at(0, on_ws.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller._workspace_filter_active is False

    _cycle(controller, ecodes.KEY_RIGHT)

    assert store.read_entries_sorted()[0].project == off_ws.id


def test_new_note_defaults_to_first_workspace_project(tmp_path):
    # With Ctrl+W on, a fresh compose starts pre-tagged with the workspace's
    # first assigned project instead of "no project".
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    first = store.add_project("aa", (10, 20, 30))
    second = store.add_project("bb", (40, 50, 60))
    store.set_project_workspace(first.id, 2)
    store.set_project_workspace(second.id, 2)
    store.set_project_at(0, first.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _enable_workspace_filter(controller, workspace=2)

    controller.enter_compose()

    assert controller._compose_project == first.id


def test_new_note_has_no_project_without_workspace_filter(tmp_path):
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    project = store.add_project("aa", (10, 20, 30))
    store.set_project_workspace(project.id, 2)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.enter_compose()

    assert controller._compose_project is None


def test_ctrl_alt_arrow_cycles_the_compose_draft_project(tmp_path):
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    first = store.add_project("aa", (10, 20, 30))
    second = store.add_project("bb", (40, 50, 60))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.enter_compose()
    assert controller._compose_project is None

    _cycle(controller, ecodes.KEY_RIGHT)
    assert controller._compose_project == first.id

    _cycle(controller, ecodes.KEY_RIGHT)
    assert controller._compose_project == second.id
    # Nothing is written to the store until the draft is saved.
    assert store.read_entries_sorted()[0].project is None


def test_ctrl_alt_left_in_compose_does_not_open_the_brain_dump(tmp_path):
    # Alt+Left alone is the brain-dump editor; adding Ctrl must cycle instead.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    project = store.add_project("aa", (10, 20, 30))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.enter_compose()

    _cycle(controller, ecodes.KEY_LEFT)

    assert controller.mode == "compose"
    assert controller._compose_project == project.id


def test_ctrl_alt_left_in_browse_does_not_open_quick_todo(tmp_path):
    # Ctrl+Left alone is the quick-add opener; adding Alt must cycle instead.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    project = store.add_project("aa", (10, 20, 30))
    controller.open_for_trigger(ecodes.KEY_DOWN)

    _cycle(controller, ecodes.KEY_LEFT)

    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].project == project.id


def test_ctrl_alt_arrow_is_inert_without_any_project(tmp_path):
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    assert _cycle(controller, ecodes.KEY_RIGHT) == (False, None, None)

    assert store.read_entries_sorted()[0].project is None
    assert controller.mode == "view"


def test_ctrl_alt_arrow_release_flushes_the_batched_commit(tmp_path):
    # The cycle opens a sync batch so a held spin is one commit; releasing the
    # arrow must close it instead of leaving the batch open for the session.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    store.add_project("aa", (10, 20, 30))
    controller.open_for_trigger(ecodes.KEY_DOWN)

    _cycle(controller, ecodes.KEY_RIGHT)
    assert controller._sweep_batch_open is True
    # No sweep action is armed, so ↑/↓ during the hold stay plain navigation.
    assert controller._sweep_action is None

    controller.handle(_event(ecodes.KEY_RIGHT, value=0), shift_down=set())

    assert controller._sweep_batch_open is False


# -- Last-edited sort (F10) -------------------------------------------------

def test_f10_sorts_the_active_list_by_edit_recency(tmp_path):
    """F10 re-orders the list already on screen — it opens nothing."""
    controller, overlay, store = _controller(
        tmp_path, notes=["todo one", "todo two", "todo three"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    oldest = next(
        entry for entry in store.read_entries_sorted() if entry.text == "todo one"
    )
    assert store.update_text_by_id(oldest.id, "todo one edited") is not None
    controller._reload_active_lists()

    decision = controller.handle(_event(LAST_EDITED_KEYCODE, 1), shift_down=set())

    assert decision == (False, None, None)  # F10 is swallowed
    assert controller.list_kind == "active"  # no view of its own
    assert controller.cursor == 0
    assert controller.notes == ["todo one edited", "todo three", "todo two"]
    assert "🕒 last edited" in overlay.last_update()


def test_f10_keeps_notes_inside_their_own_section(tmp_path):
    """Each section sorts independently, so no note migrates between lists."""
    controller, _, _ = _controller(
        tmp_path,
        notes=["todo one", "todo two"],
        in_progress=["wip one"],
        blocked=["blocked one"],
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(LAST_EDITED_KEYCODE, 1), shift_down=set())

    assert [entry.text for entry in controller.in_progress_entries] == ["wip one"]
    assert [entry.text for entry in controller.blocked_entries] == ["blocked one"]
    assert sorted(entry.text for entry in controller.entries) == [
        "todo one",
        "todo two",
    ]


def test_f10_sort_ignores_pinning(tmp_path):
    """"What did I touch last?" must not be reshuffled by a pinned note."""
    controller, _, store = _controller(tmp_path, notes=["todo one", "todo two"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    pinned_index = next(
        index
        for index, entry in enumerate(store.read_entries_sorted())
        if entry.text == "todo one"
    )
    assert store.toggle_pin_at(pinned_index) is not None
    controller._reload_active_lists()
    assert controller.notes[0] == "todo one"  # pin leads under the normal sort

    controller.handle(_event(LAST_EDITED_KEYCODE, 1), shift_down=set())

    assert controller.notes == ["todo two", "todo one"]


def test_f10_again_restores_the_normal_ordering(tmp_path):
    """F10 is a toggle, not a one-way sort."""
    controller, overlay, _ = _controller(tmp_path, notes=["todo one", "todo two"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    before = list(controller.notes)
    controller.handle(_event(LAST_EDITED_KEYCODE, 1), shift_down=set())

    controller.handle(_event(LAST_EDITED_KEYCODE, 1), shift_down=set())

    assert controller.list_kind == "active"
    assert controller.notes == before
    assert "🕒 last edited" not in overlay.last_update()


def test_f10_on_an_empty_store_stays_on_the_active_list(tmp_path):
    """With nothing to sort F10 must not dismiss the overlay as unbound."""
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    decision = controller.handle(_event(LAST_EDITED_KEYCODE, 1), shift_down=set())

    assert decision == (False, None, None)
    assert controller.active is True
    assert controller.list_kind == "active"


# --- P → C: recent commit log submenu ---------------------------------------


def _commit_log_fixture():
    """Return a two-row log: one pushed commit, one local-only commit."""
    from src.notes.project_commits import RecentCommit, RecentCommitLog

    now = int(time.time())
    return RecentCommitLog(
        branch="feat/x",
        upstream="origin/feat/x",
        commits=(
            RecentCommit("24c4787", "Add commit log view", now - 120, False),
            RecentCommit("53ac210", "Fix badge alignment", now - 7200, True),
        ),
    )


def _await_commit_log(controller, timeout=2.0):
    """Block until the commit-log worker published a result, then drain it."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        with controller._commit_log_lock:
            ready = controller._commit_log_result is not None
        if ready:
            break
        time.sleep(0.01)
    controller._drain_commit_log()


def _project_with_repo(root, store, name="web"):
    """Create a project tagged with one of the repos under the projects root."""
    project = store.add_project(name, (10, 20, 30))
    store.set_project_path(project.id, str(root / name))
    return project, root / name


def test_commit_log_marks_pushed_and_local_rows(tmp_path, monkeypatch):
    """C in the project menu lists commits with a pushed/local indicator.

    ✓ marks history already contained in the upstream, ● marks work that only
    exists locally — the whole point of the view is answering "what did I push".
    """
    controller, overlay, store, _launcher, root = _repo_controller(tmp_path)
    _project_with_repo(root, store)
    monkeypatch.setattr(
        "src.hotkey.notes_mode_transfer.list_recent_commits",
        lambda path: _commit_log_fixture(),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_C), shift_down=set())

    assert controller.mode == "commit_log"
    _await_commit_log(controller)
    rendered = overlay.last_update()
    assert "● 24c4787" in rendered
    assert "✓ 53ac210" in rendered
    # Header carries the branch/upstream context and the outstanding count.
    assert "feat/x → origin/feat/x" in rendered
    assert "1 unpushed" in rendered


def test_commit_log_without_repo_tag_explains_how_to_tag(tmp_path, monkeypatch):
    """An untagged project opens the view with guidance, not an empty pane."""
    controller, overlay, store, _launcher, _root = _repo_controller(tmp_path)
    store.add_project("web", (10, 20, 30))
    calls = []
    monkeypatch.setattr(
        "src.hotkey.notes_mode_transfer.list_recent_commits",
        lambda path: calls.append(path),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_C), shift_down=set())

    assert controller.mode == "commit_log"
    assert calls == []  # no repo → no Git work at all
    assert "no repo tagged" in overlay.last_update()


def test_commit_log_scrolls_wraps_and_returns_to_project_menu(tmp_path, monkeypatch):
    """↑↓ wrap around the rows and ←/esc returns to the project menu."""
    controller, overlay, store, _launcher, root = _repo_controller(tmp_path)
    _project_with_repo(root, store)
    monkeypatch.setattr(
        "src.hotkey.notes_mode_transfer.list_recent_commits",
        lambda path: _commit_log_fixture(),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    _await_commit_log(controller)

    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller._commit_log_cursor == 1
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller._commit_log_cursor == 0  # wraps at the end
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert controller._commit_log_cursor == 1  # wraps backwards too

    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert controller.mode == "project"
    assert controller._commit_log is None


def test_commit_log_drops_result_for_a_project_left_behind(tmp_path):
    """A worker finishing after the user switched projects is discarded.

    Without the guard the slow read of project A would paint itself over the
    log of project B and silently misattribute the commits.
    """
    controller, overlay, store, _launcher, _root = _repo_controller(tmp_path)
    controller._commit_log_project_id = "project-b"
    controller._commit_log_project_name = "beta"
    controller.mode = "commit_log"
    with controller._commit_log_lock:
        controller._commit_log_result = ("project-a", _commit_log_fixture(), None)

    controller._drain_commit_log()

    assert controller._commit_log is None


def test_commit_log_read_failure_surfaces_in_the_view(tmp_path, monkeypatch):
    """A Git failure is reported in the pane instead of leaving it blank."""
    controller, overlay, store, _launcher, root = _repo_controller(tmp_path)
    _project_with_repo(root, store)

    def _boom(path):
        raise OSError("git missing")

    monkeypatch.setattr("src.hotkey.notes_mode_transfer.list_recent_commits", _boom)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    _await_commit_log(controller)

    assert "git read failed: git missing" in overlay.last_update()
    assert controller._commit_log_pending is False


def test_commit_log_window_start_keeps_cursor_visible():
    """The row window slides with the cursor and never runs past the end."""
    from src.hotkey.notes_mode import (
        _COMMIT_LOG_ROWS,
        _commit_log_window_start,
    )

    # Everything fits → always start at the top.
    assert _commit_log_window_start(5, _COMMIT_LOG_ROWS) == 0
    total = _COMMIT_LOG_ROWS + 8
    # Early cursors stay pinned to the top rather than scrolling negatively.
    assert _commit_log_window_start(0, total) == 0
    # A deep cursor stays inside the window...
    start = _commit_log_window_start(total - 1, total)
    assert start <= total - 1 < start + _COMMIT_LOG_ROWS
    # ...and the window never scrolls past the final row.
    assert start == total - _COMMIT_LOG_ROWS
# -- Idle-agent auto-shutdown (Alt+S) ---------------------------------------

def _shutdown_controller(idle_seconds=100.0):
    """Build a disarmed AutoShutdownController with a recording trigger."""
    from src.agent_monitor.auto_shutdown import AutoShutdownConfig, AutoShutdownController

    fired = []
    controller = AutoShutdownController(
        AutoShutdownConfig(idle_seconds=idle_seconds),
        trigger=lambda: fired.append(True),
        logger=MagicMock(),
    )
    return controller, fired


def test_alt_s_arm_refused_without_agents(tmp_path):
    controller, overlay, _ = _controller(tmp_path, in_progress=["work"])
    shutdown, _fired = _shutdown_controller()
    controller.set_auto_shutdown_controller(shutdown)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.list_kind == "active"

    controller.handle(_event(ecodes.KEY_S), shift_down=set(), alt_down=True)

    assert shutdown.is_armed is False
    assert "start an agent first" in overlay.last_update()


def test_alt_s_arms_and_pins_countdown_banner(tmp_path):
    controller, overlay, _ = _controller(tmp_path, in_progress=["work"])
    shutdown, _fired = _shutdown_controller()
    controller.set_auto_shutdown_controller(shutdown)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # A live agent session is observed, so arming is now allowed.
    shutdown.observe(
        live_sessions=["acc-codex-demo"],
        last_writes={},
        now=datetime.now(timezone.utc),
    )

    controller.handle(_event(ecodes.KEY_S), shift_down=set(), alt_down=True)
    assert shutdown.is_armed is True
    assert "AUTO-SHUTDOWN IN" in overlay.last_update()

    # Pressing Alt+S again disarms and removes the banner.
    controller.handle(_event(ecodes.KEY_S), shift_down=set(), alt_down=True)
    assert shutdown.is_armed is False
    assert "AUTO-SHUTDOWN IN" not in overlay.last_update()


def test_plain_s_still_opens_filter_with_shutdown_wired(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["a", "b"], in_progress=["work"])
    shutdown, _fired = _shutdown_controller()
    controller.set_auto_shutdown_controller(shutdown)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # Plain S (no Alt) must remain the filter action, not arm shutdown.
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    assert shutdown.is_armed is False
    assert controller.mode == "filter"


def test_shutdown_banner_reserves_viewport_rows(tmp_path):
    controller, _overlay, _ = _controller(tmp_path, in_progress=["work"])
    shutdown, _fired = _shutdown_controller()
    controller.set_auto_shutdown_controller(shutdown)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller._event_timeline_line_count() == 0  # disarmed: nothing pinned

    shutdown.observe(
        live_sessions=["acc-codex-demo"],
        last_writes={},
        now=datetime.now(timezone.utc),
    )
    shutdown.arm()
    banner = controller._shutdown_banner_lines()
    assert banner  # armed → banner present
    # Every banner row is reserved out of the list's row budget so the pinned
    # block never scrolls off the top of the notes menu.
    assert controller._event_timeline_line_count() == len(banner)


def test_shutdown_banner_counts_only_working_agents(tmp_path):
    """The banner reports printing agents, not the size of the tmux fleet.

    Regression: parked windows stay live forever, so a 13-window fleet with two
    busy agents rendered "13 agents still working" and made the countdown look
    stuck.
    """
    controller, _overlay, _ = _controller(tmp_path, in_progress=["work"])
    shutdown, _fired = _shutdown_controller()
    controller.set_auto_shutdown_controller(shutdown)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    now = datetime.now(timezone.utc)
    live = [f"acc-claude-{index}" for index in range(13)]
    shutdown.observe(
        live_sessions=live,
        last_writes={name: now for name in live[:2]},
        working_sessions=live[:2],
        now=now,
    )
    shutdown.arm()

    body = "\n".join(controller._shutdown_banner_lines())
    assert "2 of 13 agents still working" in body
    # The bare fleet size must never stand alone as the working count.
    assert "— 13 agents still working" not in body




def test_compose_save_shows_no_similarity_toast(tmp_path):
    """Saving a duplicate stays toast-free: the live preview already showed it.

    Regression: the post-save amber similarity toast covered the notes list on
    every write; the always-visible compose preview replaced it.
    """
    notifier = _copy_notifier()
    controller, overlay, store = _controller(
        tmp_path, notes=["Add"], copy_notifier=notifier
    )
    controller.open_for_trigger(ecodes.KEY_LEFT)  # compose
    _type(controller, "add")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    notifier.wait_for_dismiss()
    assert not [call for call in notifier.overlay.calls if call[0] == "toast"]
    # The note itself is still stored — dropping the toast changed nothing else.
    assert len(store.read_newest_first()) == 2


def test_compose_live_preview_lists_closest_notes_while_typing(tmp_path):
    """Typing an existing note shows the ranked matches under the editor.

    The user must see the 1.00 row *before* pressing Enter, not only in the
    live preview only.
    """
    controller, overlay, store = _controller(tmp_path, notes=["Add"])
    controller._dupecheck_interval = 0.0  # rescan on every keystroke
    controller._dupecheck_initial_delay = 0.0  # no first-scan grace period
    controller.open_for_trigger(ecodes.KEY_LEFT)  # compose
    _type(controller, "add")
    rendered = controller._render_compose()
    assert "1.00" in rendered
    assert "Add" in rendered


def test_compose_live_preview_is_throttled_by_dupecheck_interval(tmp_path):
    """Keystrokes inside the interval reuse the previous scan."""
    controller, overlay, store = _controller(tmp_path, notes=["Add"])
    controller._dupecheck_interval = 30.0
    controller._dupecheck_initial_delay = 0.0
    scans = []
    original = store.rank_similar_notes

    def counting(text, **kwargs):
        scans.append(text)
        return original(text, **kwargs)

    store.rank_similar_notes = counting  # type: ignore[assignment]
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "add")
    controller._render_compose()
    controller._render_compose()
    # Only the first keystroke scanned; the rest fall inside the 30s window.
    assert scans == ["a"]


def test_compose_live_preview_waits_for_the_initial_delay(tmp_path):
    """No scan runs until the initial delay elapses from the first keystroke."""
    controller, _overlay, store = _controller(tmp_path, notes=["Add"])
    controller._dupecheck_interval = 0.0
    controller._dupecheck_initial_delay = 5.0
    scans = []
    original = store.rank_similar_notes

    def counting(text, **kwargs):
        scans.append(text)
        return original(text, **kwargs)

    store.rank_similar_notes = counting  # type: ignore[assignment]
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "add")
    rendered = controller._render_compose()
    assert scans == []
    assert "first duplicate check in" in rendered
    # Pretend the user started writing more than the delay ago.
    controller._live_dupe_typing_started_at = time.monotonic() - 6.0
    rendered = controller._render_compose()
    assert scans == ["add"]
    assert "1.00" in rendered


def test_compose_initial_delay_starts_when_typing_starts(tmp_path):
    """Opening compose and idling does not consume the initial delay."""
    controller, _overlay, _store = _controller(tmp_path, notes=["Add"])
    controller._dupecheck_interval = 0.0
    controller._dupecheck_initial_delay = 5.0
    controller.open_for_trigger(ecodes.KEY_LEFT)
    # Empty buffer: the clock has not started yet.
    controller._render_compose()
    assert controller._live_dupe_typing_started_at is None
    before = time.monotonic()
    _type(controller, "a")
    controller._render_compose()
    assert controller._live_dupe_typing_started_at is not None
    assert controller._live_dupe_typing_started_at >= before


def test_compose_live_preview_clears_on_empty_buffer(tmp_path):
    """Deleting the draft removes the preview block instead of pinning it."""
    controller, overlay, store = _controller(tmp_path, notes=["Add"])
    controller._dupecheck_interval = 0.0
    controller._dupecheck_initial_delay = 0.0
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "add")
    assert "1.00" in controller._render_compose()
    for _ in range(3):
        controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    rendered = controller._render_compose()
    assert "1.00" not in rendered
    assert not controller._live_dupe_matches


# -- Shift+R continue-resume on Done notes ---------------------------------


def _done_note_ready_for_continue(tmp_path, *, harness="cca", reset_at=None):
    """Build a controller sitting on one Done note that owns a live window."""
    controller, overlay, _store = _controller(tmp_path)
    controller.done_store.add("finished feature", agent_harness=harness)
    controller.set_reset_schedule_provider(
        _FakeResetProvider(
            reset_at=reset_at or (datetime.now(timezone.utc) + timedelta(hours=3))
        )
    )
    controller._note_registry_link = lambda note_id: True
    controller.enter_done_view()
    return controller, overlay


def test_shift_r_on_done_note_arms_continue_for_the_minute_after_reset(tmp_path):
    reset_at = datetime.now(timezone.utc) + timedelta(hours=2, minutes=17, seconds=42)
    controller, _overlay = _done_note_ready_for_continue(tmp_path, reset_at=reset_at)

    controller.handle(_event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT})

    entry = controller.done_store.read_entries_sorted()[0]
    due = entry.schedule_due_at()
    expected = reset_at.replace(second=0, microsecond=0) + timedelta(minutes=1)
    assert due is not None
    assert abs((due - expected).total_seconds()) < 5
    # Continue-resume never promotes the note out of done.
    assert controller.scheduled_store.read_entries_sorted() == []


def test_shift_r_twice_disarms_the_done_note(tmp_path):
    controller, _overlay = _done_note_ready_for_continue(tmp_path)

    controller.handle(_event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.done_store.read_entries_sorted()[0].schedule_due_at() is not None

    controller.handle(_event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller.done_store.read_entries_sorted()[0].schedule_due_at() is None


def test_shift_r_without_linked_window_warns_and_does_not_arm(tmp_path):
    confirm = RecordingOverlay()
    controller, _overlay, _store = _controller(tmp_path, confirm_overlay=confirm)
    controller.done_store.add("orphan", agent_harness="cca")
    controller.set_reset_schedule_provider(
        _FakeResetProvider(reset_at=datetime.now(timezone.utc) + timedelta(hours=1))
    )
    controller._note_registry_link = lambda note_id: False
    controller.enter_done_view()

    controller.handle(_event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT})

    assert "no agent window is linked" in confirm.last_update()
    assert controller.done_store.read_entries_sorted()[0].schedule_due_at() is None


def test_plain_r_in_done_view_still_recovers_the_note(tmp_path):
    controller, _overlay = _done_note_ready_for_continue(tmp_path)

    controller.handle(_event(ecodes.KEY_R), shift_down=set())

    # The note left done (recovered back into the active list) and nothing armed.
    assert controller.done_store.read_entries_sorted() == []


def test_due_done_schedule_types_continue_into_that_notes_own_window(tmp_path):
    controller, _overlay = _done_note_ready_for_continue(tmp_path)
    controller.handle(_event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT})
    entry = controller.done_store.read_entries_sorted()[0]
    continued = []
    controller._continue_agent = lambda note_id, **kw: (
        continued.append((note_id, kw.get("harness"))) or "acc-cca-0001"
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)

    fired = controller.run_due_schedules(entry.schedule_due_at() + timedelta(seconds=1))

    assert fired == 1
    assert continued == [(entry.id, "cca")]
    assert launched == []  # resumed in place, never a fresh agent
    # Schedule is consumed, so a later tick does not re-fire it.
    assert controller.done_store.read_entries_sorted()[0].schedule_due_at() is None


def test_unreachable_window_consumes_the_schedule_without_relaunching(tmp_path):
    controller, _overlay = _done_note_ready_for_continue(tmp_path)
    controller.handle(_event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT})
    entry = controller.done_store.read_entries_sorted()[0]
    controller._continue_agent = lambda note_id, **kw: None
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)

    fired = controller.run_due_schedules(entry.schedule_due_at() + timedelta(seconds=1))

    assert fired == 0
    assert launched == []
    assert controller.done_store.read_entries_sorted()[0].schedule_due_at() is None


# -- Weekday recurrence picker inside the event editor (1-7) -----------------


def test_event_editor_digits_toggle_weekdays(tmp_path):
    """1-7 inside the event editor toggle Mon-Sun and write immediately."""
    controller, overlay, store = _controller(tmp_path, notes=["standup"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "event"

    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence == "weekly:MO"
    controller.handle(_event(ecodes.KEY_3), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence == "weekly:MO,WE"
    # The editor stays open and surfaces the rule in its hint row.
    assert controller.mode == "event"
    assert "Mon, Wed" in overlay.last_update()

    # Re-pressing a selected weekday removes it again.
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence == "weekly:WE"
    controller.handle(_event(ecodes.KEY_3), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence is None


def test_event_editor_zero_clears_the_whole_rule(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["standup"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    for code in (ecodes.KEY_2, ecodes.KEY_4, ecodes.KEY_7):
        controller.handle(_event(code), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence == "weekly:TU,TH,SU"

    controller.handle(_event(ecodes.KEY_0), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence is None
    assert controller.mode == "event"


def test_event_editor_hint_documents_the_weekday_picker(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["standup"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert "1-7 weekly" in overlay.last_update()
    assert "F4 close" in overlay.last_update()


def test_f4_reopens_and_closes_the_date_popup(tmp_path):
    """F4 is a reusable popup toggle instead of an inline Alt-help panel."""
    controller, overlay, store = _controller(tmp_path, notes=["meeting"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "event"
    assert controller._date_editor_popup["kind"] == "event"
    assert "event date" in overlay.last_update().lower()
    assert "Alt+" not in overlay.last_update()

    controller.handle(_event(ecodes.KEY_F4), shift_down=set())
    assert controller._date_editor_popup is None
    assert controller.mode == "view"
    assert "event date" not in overlay.last_update().lower()


def test_f3_from_browse_still_opens_recurring_tab(tmp_path):
    """Outside event edit, F3 keeps its existing recurring-tab meaning."""
    controller, overlay, store = _controller(tmp_path, notes=["meeting"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    store.update_recurrence_at(0, "weekly:MO")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.mode == "view"

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())
    assert controller.mode == "recurring"
    assert controller._inline_edit_help_visible is False


def test_f3_in_event_popup_is_swallowed_without_changing_the_screen(tmp_path):
    """The recurring-tab key cannot break the modal date editor."""
    controller, overlay, store = _controller(tmp_path, notes=["meeting"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "event"

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())
    assert controller.mode == "event"
    assert controller._date_editor_popup is not None


def test_f4_in_time_editor_toggles_key_panel(tmp_path):
    """F4 closes the active time popup and can reopen the event popup."""
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_T), shift_down=set())
    assert controller.mode == "deadline"
    assert "deadline" in overlay.last_update().lower()

    controller.handle(_event(ecodes.KEY_F4), shift_down=set())
    assert controller.mode == "view"
    assert controller._date_editor_popup is None

    controller.handle(_event(ecodes.KEY_F4), shift_down=set())
    assert controller._date_editor_popup["kind"] == "event"


def test_f4_in_notify_before_and_schedule_editors(tmp_path):
    """The same popup is used for notify-before and schedule editing."""
    controller, overlay, store = _controller(tmp_path, notes=["meeting"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_T), shift_down=set())
    assert controller.mode == "notify_before"
    assert "notify-before" in overlay.last_update().lower()
    controller.handle(_event(ecodes.KEY_F4), shift_down=set())
    assert controller.mode == "view"

    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert controller.mode == "schedule"
    assert "schedule" in overlay.last_update().lower()
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"


def test_recurrence_survives_leaving_and_reopening_the_event_editor(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["standup"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    controller.handle(_event(ecodes.KEY_5), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # Confirming a fresh rule now asks for its optional from/until days; Esc
    # skips that question and leaves the rule unbounded.
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].recurrence == "weekly:FR"

    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert "Fri" in overlay.last_update()


def test_event_editor_is_a_centered_popup_with_plain_arrow_controls(tmp_path):
    """E opens the date popup and arrows edit its focused field without Alt."""
    popup = RecordingOverlay()
    controller, _overlay, store = _controller(
        tmp_path, notes=["standup"], confirm_overlay=popup
    )
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_E), shift_down=set())

    assert controller.mode == "event"
    assert controller._date_editor_popup["kind"] == "event"
    assert any(call[0] == "show" and call[2] is True for call in popup.calls)
    assert "event date" in popup.last_update().lower()
    before = store.read_entries_sorted()[0].event_date_datetime()

    controller.handle(_event(ecodes.KEY_UP), shift_down=set())

    after = store.read_entries_sorted()[0].event_date_datetime()
    assert after - before == timedelta(hours=1)
    assert controller._date_editor_popup["field"] == 0

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._date_editor_popup is None
    assert controller.mode == "view"


def test_f4_reopens_the_date_popup_from_the_notes_list(tmp_path):
    """F4 is the reusable popup opener for the selected note's event date."""
    popup = RecordingOverlay()
    controller, _overlay, store = _controller(
        tmp_path, notes=["meeting"], confirm_overlay=popup
    )
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_F4), shift_down=set())

    assert controller._date_editor_popup["kind"] == "event"
    assert "event date" in popup.last_update().lower()


@pytest.mark.parametrize(("hour", "next_hour"), ((12, 13), (23, 0)))
def test_compose_event_toggle_opens_the_same_date_popup(tmp_path, hour, next_hour):
    """Open a draft event's date popup and cycle its focused hour.

    Parameters: tmp_path - isolated Notes directory; hour - initial hour; next_hour - expected hour after Up.
    Returns: None after verifying the same date and continued compose mode.
    """
    print(f"tmp_path={tmp_path}, hour={hour}, next_hour={next_hour}")
    popup = RecordingOverlay()
    controller, _overlay, _store = _controller(tmp_path, confirm_overlay=popup)
    controller.enter_compose()

    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)

    assert controller.mode == "compose"
    assert controller._date_editor_popup["kind"] == "event"
    assert "event date" in popup.last_update().lower()
    before = controller._event_value.replace(hour=hour)
    controller._event_value = before
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert controller._event_value == before.replace(hour=next_hour)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._date_editor_popup is None
    assert controller.mode == "compose"
    print(None)


@pytest.mark.parametrize(
    ("open_key", "kind"),
    ((ecodes.KEY_T, "deadline"), (ecodes.KEY_Y, "schedule")),
)
def test_other_time_hotkeys_use_the_plain_arrow_popup(tmp_path, open_key, kind):
    """Deadline and schedule editing use the same popup interaction model."""
    popup = RecordingOverlay()
    controller, _overlay, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=popup
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(open_key), shift_down=set())

    assert controller._date_editor_popup["kind"] == kind
    assert "alt+" not in popup.last_update().lower()
    selected = controller._entry_at_unified_index(0)
    before = (
        selected.deadline_datetime()
        if kind == "deadline"
        else selected.schedule_duration_value()
    )
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    selected = controller._entry_at_unified_index(0)
    after = (
        selected.deadline_datetime()
        if kind == "deadline"
        else selected.schedule_duration_value()
    )
    assert after != before


def test_removing_the_event_also_clears_its_recurrence(tmp_path):
    """A repeat rule without an event date is meaningless, so Ctrl+E drops it."""
    controller, _, store = _controller(tmp_path, notes=["standup"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence == "weekly:MO"

    controller.handle(_event(ecodes.KEY_E), shift_down=set(), ctrl_down=True)
    entry = store.read_entries_sorted()[0]
    assert entry.event_date is None
    assert entry.recurrence is None
    assert controller.mode == "view"


def test_recurring_note_row_shows_the_repeat_label(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["standup"])
    store.update_event_date_at(0, "2030-05-10T09:00:00+00:00")
    store.update_recurrence_at(0, "weekly:MO,WE")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = overlay.last_update()
    assert "🔁" in text
    assert "Mon, Wed" in text


# -- Recurring tab (F3) ------------------------------------------------------


def _week_label(offset_weeks: int = 0) -> str:
    """Return the recurring tab's week header for ``offset_weeks`` from today."""
    today = datetime.now().astimezone().date()
    monday = today - timedelta(days=today.weekday()) + timedelta(weeks=offset_weeks)
    return f"{monday:%d.%m.%Y}"


def _recurring_controller(tmp_path, weekdays="weekly:MO,WE", text="standup"):
    """Build a controller whose single note is a recurring event started in 2020."""
    controller, overlay, store = _controller(tmp_path, notes=[text])
    store.update_event_date_at(0, "2020-01-06T09:00:00+00:00")
    store.update_recurrence_at(0, weekdays)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    return controller, overlay, store


def test_f3_opens_the_recurring_tab(tmp_path):
    controller, overlay, _ = _recurring_controller(tmp_path)

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    assert controller.mode == "recurring"
    rendered = overlay.last_update()
    assert "🔁" in rendered
    assert "Mon, Wed" in rendered
    assert "standup" in rendered


def test_recurring_tab_shows_the_current_week(tmp_path):
    controller, overlay, _ = _recurring_controller(tmp_path, weekdays="weekly:MO")

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    assert _week_label() in overlay.last_update()


def test_recurring_tab_left_right_move_weeks(tmp_path):
    controller, overlay, _ = _recurring_controller(tmp_path)
    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert _week_label(1) in overlay.last_update()
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert _week_label() in overlay.last_update()


def test_recurring_tab_lists_every_weekday_instance(tmp_path):
    controller, overlay, _ = _recurring_controller(
        tmp_path, weekdays="weekly:MO,TU,WE,TH,FR,SA,SU", text="daily ping"
    )

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    rendered = overlay.last_update()
    assert rendered.count("daily ping") >= 7


def test_recurring_tab_skips_plain_events(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["one off"])
    store.update_event_date_at(0, "2030-05-10T09:00:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    rendered = overlay.last_update()
    assert "one off" not in rendered
    assert "no recurring events" in rendered


def test_recurring_tab_f3_closes_back_to_the_list(tmp_path):
    controller, _, _ = _recurring_controller(tmp_path)
    controller.handle(_event(ecodes.KEY_F3), shift_down=set())
    assert controller.mode == "recurring"

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    assert controller.mode == "view"


def test_recurring_tab_esc_closes_back_to_the_list(tmp_path):
    controller, _, _ = _recurring_controller(tmp_path)
    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "view"


# -- Recurrences in the month calendar ---------------------------------------


def _weekdays_in_shown_month(weekday: int) -> list[int]:
    """Return the day numbers of ``weekday`` (0=Mon) in the current month."""
    today = datetime.now().astimezone()
    return [
        day
        for week in calendar.monthcalendar(today.year, today.month)
        if (day := week[weekday])
    ]


def test_calendar_opens_on_this_month_when_only_recurring(tmp_path):
    # The template's own date is just the rule's start (2020 here), so it must
    # not drag the calendar back to a long-past month.
    controller, overlay, _ = _recurring_controller(tmp_path, weekdays="weekly:MO")

    controller.handle(_event(ecodes.KEY_C), shift_down=set())

    today = datetime.now().astimezone()
    assert controller._calendar_month == today.month
    assert controller._calendar_year == today.year
    assert "no events yet" not in overlay.last_update()


def test_calendar_marks_every_recurring_instance_day(tmp_path):
    controller, overlay, _ = _recurring_controller(tmp_path, weekdays="weekly:MO")

    controller.handle(_event(ecodes.KEY_C), shift_down=set())

    rendered = overlay.last_update()
    for day in _weekdays_in_shown_month(0):
        assert f"•{day:>2d}" in rendered


def test_calendar_lists_recurring_instances_with_the_repeat_marker(tmp_path):
    controller, overlay, _ = _recurring_controller(tmp_path, weekdays="weekly:MO")

    controller.handle(_event(ecodes.KEY_C), shift_down=set())

    rendered = overlay.last_update()
    mondays = _weekdays_in_shown_month(0)
    assert rendered.count("🔁") == len(mondays)
    assert rendered.count("standup") == len(mondays)


def test_calendar_shows_recurrences_in_a_browsed_month(tmp_path):
    controller, overlay, _ = _recurring_controller(tmp_path, weekdays="weekly:MO")
    controller.handle(_event(ecodes.KEY_C), shift_down=set())

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())

    assert "standup" in overlay.last_update()


def test_calendar_keeps_plain_events_alongside_recurrences(tmp_path):
    controller, overlay, store = _recurring_controller(tmp_path, weekdays="weekly:MO")
    store.add("one off")  # appended after the template, so index 1
    store.update_event_date_at(1, "2030-07-15T09:00:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_C), shift_down=set())

    rendered = overlay.last_update()
    assert "July" in rendered and "2030" in rendered
    assert "one off" in rendered
    assert "standup" in rendered  # the rule keeps firing in a browsed month


# -- The bench: sidelined tasks ----------------------------------------------


def test_f6_benches_selected_task_and_hides_it_from_the_active_list(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["keep", "bench me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    target = controller._entry_at_unified_index(0)
    decision = controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    assert decision == (False, None, None)
    # The note left the visible list but is still stored, benched.
    assert target.text not in "\n".join(controller.notes)
    stored = {
        entry.id: entry.benched for entry in controller.store.read_entries_sorted()
    }
    assert stored[target.id] is True
    assert len(controller.notes) == 1


def test_f6_closes_benched_window_without_running_session_cleanup(tmp_path, monkeypatch):
    """F6 closes the task window but leaves the linked tmux cleanup untouched."""
    import src.hotkey.notes_mode_sessions as notes_mode_sessions

    controller, _, _ = _controller(tmp_path, notes=["bench me"])
    controller.set_live_tmux_provider(lambda _note_id: "acc-bench")
    closed: list[tuple[str, dict[str, object]]] = []
    cleaned: list[str] = []
    monkeypatch.setattr(
        notes_mode_sessions,
        "close_tmux_attached_window",
        lambda tmux_name, **kwargs: closed.append((tmux_name, kwargs)) or True,
    )
    controller._bench_window_close_thread_runner = lambda target: target()
    controller._session_cleanup = lambda session_id: cleaned.append(session_id) or True

    controller.open_for_trigger(ecodes.KEY_DOWN)
    target = controller._entry_at_unified_index(0)
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())

    assert target is not None
    assert closed == [("acc-bench", {"logger": controller.logger, "note_id": target.id})]
    assert cleaned == []


def test_bench_footer_counts_hidden_tasks_and_f7_reveals_them(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["keep", "bench me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    view = controller._render_view()
    assert "1 benched task" in view
    assert "bench me" not in view
    # F7 reveals the bench in place; the count stays on screen while shown.
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    revealed = controller._render_view()
    assert "bench me" in revealed
    assert "1 benched task shown" in revealed
    assert len(controller.notes) == 2
    # F7 again re-hides it.
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    assert len(controller.notes) == 1


def test_bench_colors_are_purple():
    """Benched rows and their footer share the parked-purple palette."""
    from src.overlay.notes_display import (
        BENCHED_BACKGROUND_HEX,
        BENCH_FOOTER_TEXT_COLOR,
    )

    assert BENCHED_BACKGROUND_HEX == "5b3f8f"
    assert BENCH_FOOTER_TEXT_COLOR == "#c0a6e8"


def test_bench_footer_is_purple_status_text_under_the_in_progress_block(tmp_path):
    from src.overlay.notes_display import (
        BENCH_FOOTER_MARKER,
        BENCH_FOOTER_TEXT_COLOR,
        _MARKER_COLORS,
    )

    controller, _, _ = _controller(tmp_path, notes=["keep", "bench me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())

    lines = controller._render_view().split("\n")
    bench_lines = [line for line in lines if "benched" in line]
    assert len(bench_lines) == 1
    # The marker prefixes the row so the GTK boundary paints it muted purple.
    assert bench_lines[0].startswith(BENCH_FOOTER_MARKER)
    assert _MARKER_COLORS[BENCH_FOOTER_MARKER] == BENCH_FOOTER_TEXT_COLOR
    # It closes the In Progress block instead of trailing the whole list, so it
    # sits between the In Progress header and the Scheduled header.
    bench_index = lines.index(bench_lines[0])
    in_progress_index = next(
        index for index, line in enumerate(lines) if "In Progress" in line
    )
    scheduled_index = next(
        index for index, line in enumerate(lines) if "Scheduled" in line
    )
    blocked_index = next(index for index, line in enumerate(lines) if "Blocked" in line)
    assert in_progress_index < bench_index < scheduled_index < blocked_index


def test_bench_footer_pluralizes_and_disappears_with_an_empty_bench(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["one", "two", "three"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller._bench_footer_line() is None

    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    assert "2 benched tasks" in controller._render_view()

    # Un-benching a revealed row drops the count back to the singular wording.
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    assert "1 benched task shown" in controller._render_view()


def test_f6_unbenches_a_revealed_task(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["bench me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    assert all(
        entry.benched is False for entry in controller.store.read_entries_sorted()
    )
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    # Back to a plain visible task with no bench indicator at all.
    view = controller._render_view()
    assert "bench me" in view
    assert "benched" not in view


def test_ctrl_shift_r_never_launches_benched_tasks_even_when_revealed(tmp_path, monkeypatch):
    controller, _, _ = _controller(tmp_path, in_progress=["one", "two"])
    entries = controller.in_progress_store.read_entries_sorted()
    sessions = {entry.id: f"sess-{entry.text}" for entry in entries}
    controller.set_agent_session_provider(lambda note_id: sessions.get(note_id))
    controller.set_live_tmux_provider(lambda note_id: "acc-live")
    monkeypatch.setattr(controller, "_resolve_session_window", lambda nid, tmux: 0)
    monkeypatch.setattr(controller, "_wait_for_session_window", lambda *_args, **_kwargs: 0)
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.activate_window",
        lambda window_id, logger=None: True,
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv[-1])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    benched_session = sessions[controller.in_progress_store.read_entries_sorted()[0].id]
    # Reveal the bench first: being on screen must not make it launchable.
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    controller.handle(
        _event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True
    )
    assert benched_session not in launched
    assert len(launched) == 1


def test_bench_keys_are_inert_in_the_history_list(tmp_path):
    controller, _, _ = _controller(tmp_path, history=["old"])
    controller.open_for_trigger(ecodes.KEY_HOME)
    before = controller._render_view()
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    assert controller.bench_revealed is False
    assert controller._render_view() == before
# -- Optional recurrence window popup (from day X / until day X) --------------


def _rule_editor(tmp_path, *, weekday_code=ecodes.KEY_1):
    """Open the event editor on a fresh note and create a weekly rule in it.

    Returns:
        ``(controller, overlay, store, popup)`` with the rule already created
        but the window prompt not yet opened (the editor is still on screen).
    """
    popup = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["standup"], confirm_overlay=popup
    )
    # A fixed mid-month event day keeps the ↑/↓ day arithmetic in these tests
    # away from the month-end wrap that the date fields deliberately apply.
    store.update_event_date_at(0, "2030-05-06T09:00:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    controller.handle(_event(weekday_code), shift_down=set())
    return controller, overlay, store, popup


def _event_day(store):
    """Return the selected note's event date as a local ``date``."""
    return store.read_entries_sorted()[0].event_date_datetime().date()


def test_creating_a_rule_asks_for_the_window_on_confirm(tmp_path):
    """Finishing the editor after creating a rule opens the bounds popup."""
    controller, _, _, popup = _rule_editor(tmp_path)
    assert controller.mode == "event"

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.mode == "recurrence_window"
    rendered = popup.last_update()
    assert "from" in rendered and "until" in rendered
    assert "esc-skip" in rendered


def test_picking_more_weekdays_does_not_interrupt_with_the_popup(tmp_path):
    """The prompt waits for the whole rule; mid-pick the editor stays put."""
    controller, _, store, popup = _rule_editor(tmp_path)

    controller.handle(_event(ecodes.KEY_3), shift_down=set())

    assert controller.mode == "event"
    assert store.read_entries_sorted()[0].recurrence == "weekly:MO,WE"
    assert "from" not in popup.last_update().lower()
    assert "event date" in popup.last_update().lower()


def test_skipping_the_window_leaves_the_rule_unbounded(tmp_path):
    """Esc answers "no bounds" — the historical always-on rule."""
    controller, _, store, _ = _rule_editor(tmp_path)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "view"
    entry = store.read_entries_sorted()[0]
    assert entry.recurrence == "weekly:MO"
    assert entry.recurrence_start is None and entry.recurrence_end is None


def test_window_prompt_sets_only_a_start_day(tmp_path):
    """Answering just "from day X" leaves the end open."""
    controller, _, store, _ = _rule_editor(tmp_path)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    expected = _event_day(store) + timedelta(days=1)

    # The first ↑ seeds the empty bound from the event's day; the second moves it.
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.recurrence_start == expected.isoformat()
    assert entry.recurrence_end is None
    assert controller.mode == "view"


def test_window_prompt_sets_only_an_end_day(tmp_path):
    """Tab jumps to "until", so a start-free rule can still be closed off."""
    controller, _, store, _ = _rule_editor(tmp_path)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    expected = _event_day(store) + timedelta(days=1)

    controller.handle(_event(ecodes.KEY_TAB), shift_down=set())
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.recurrence_start is None
    assert entry.recurrence_end == expected.isoformat()


def test_window_prompt_sets_both_bounds(tmp_path):
    controller, _, store, _ = _rule_editor(tmp_path)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    day = _event_day(store)

    for _ in range(2):
        controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_TAB), shift_down=set())
    for _ in range(4):
        controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.recurrence_start == (day + timedelta(days=1)).isoformat()
    assert entry.recurrence_end == (day + timedelta(days=3)).isoformat()


def test_window_prompt_left_right_pick_the_date_part(tmp_path):
    """←/→ move between day, month, and year of the focused bound."""
    controller, _, store, _ = _rule_editor(tmp_path)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    day = _event_day(store)

    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.recurrence_start == day.replace(year=day.year + 1).isoformat()


def test_window_prompt_delete_clears_the_focused_bound(tmp_path):
    controller, _, store, popup = _rule_editor(tmp_path)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.mode == "recurrence_window"
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.recurrence_start is None and entry.recurrence_end is None


def test_window_prompt_refuses_an_inverted_range(tmp_path):
    """An "until" before the "from" keeps the popup open with a warning."""
    controller, _, store, popup = _rule_editor(tmp_path)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    for _ in range(3):
        controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_TAB), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.mode == "recurrence_window"
    assert "⚠" in popup.last_update()
    assert store.read_entries_sorted()[0].recurrence_start is None


def test_clearing_the_rule_cancels_the_pending_window_prompt(tmp_path):
    """No rule, no bounds to ask about."""
    controller, _, store, popup = _rule_editor(tmp_path)

    controller.handle(_event(ecodes.KEY_0), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].recurrence is None


def test_w_reopens_the_window_prompt_for_an_existing_rule(tmp_path):
    """The bounds stay editable later — W in the event editor reopens them."""
    popup = RecordingOverlay()
    controller, _, store = _controller(
        tmp_path, notes=["standup"], confirm_overlay=popup
    )
    store.update_event_date_at(0, "2030-05-06T09:00:00+00:00")
    store.update_recurrence_at(0, "weekly:MO")
    store.update_recurrence_window_at(0, "2030-05-06", "2030-06-24")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())

    controller.handle(_event(ecodes.KEY_W), shift_down=set())

    assert controller.mode == "recurrence_window"
    rendered = popup.last_update().replace("[", "").replace("]", "")
    assert "06.05.2030" in rendered and "24.06.2030" in rendered


def test_w_is_ignored_when_the_note_does_not_repeat(tmp_path):
    popup = RecordingOverlay()
    controller, _, store = _controller(
        tmp_path, notes=["one off"], confirm_overlay=popup
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())

    controller.handle(_event(ecodes.KEY_W), shift_down=set())

    assert controller.mode == "event"


def test_note_row_shows_the_recurrence_window(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["standup"])
    store.update_event_date_at(0, "2030-05-06T09:00:00+00:00")
    store.update_recurrence_at(0, "weekly:MO")
    store.update_recurrence_window_at(0, None, "2030-06-24")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    assert "until 24.06.2030" in overlay.last_update()


def test_recurring_tab_shows_the_window_on_the_template_row(tmp_path):
    controller, overlay, store = _recurring_controller(
        tmp_path, weekdays="weekly:MO"
    )
    store.update_recurrence_window_at(0, "2020-01-06", None)

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    assert "from 06.01.2020" in overlay.last_update()


def test_revealed_benched_row_gets_a_grey_background(tmp_path):
    """A benched note shown by F7 carries the grey row-background prefix."""
    # The newest note ("bench me") is the selected top row when the list opens.
    controller, _, _ = _controller(tmp_path, notes=["keep", "bench me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())

    grey_prefix = DEADLINE_BG_ROW_MARKER + BENCHED_BACKGROUND_HEX
    rows = [line for line in controller._render_view().split("\n") if grey_prefix in line]
    assert rows, controller._render_view()
    assert all("bench me" in row for row in rows)

    # Hiding the bench again removes the washed row entirely.
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    assert grey_prefix not in controller._render_view()


def test_active_rows_never_get_the_benched_background(tmp_path):
    """Only benched notes are washed grey; ordinary rows keep their color."""
    # The newest note ("bench me") is the selected top row when the list opens.
    controller, _, _ = _controller(tmp_path, notes=["keep", "bench me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())

    grey_prefix = DEADLINE_BG_ROW_MARKER + BENCHED_BACKGROUND_HEX
    for line in controller._render_view().split("\n"):
        if "keep" in line:
            assert grey_prefix not in line


def test_f7_bench_reveal_survives_a_restart(tmp_path):
    """F7 persists to the store so a new controller opens with the bench shown."""
    controller, _, store = _controller(tmp_path, notes=["keep", "bench me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    assert controller.bench_revealed is False
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    assert controller.bench_revealed is True
    assert store.read_bench_revealed() is True

    restarted, _, _ = _controller(tmp_path)
    restarted.open_for_trigger(ecodes.KEY_DOWN)
    assert restarted.bench_revealed is True
    assert "bench me" in "\n".join(restarted.notes)

    restarted.handle(_event(ecodes.KEY_F7), shift_down=set())
    assert restarted.bench_revealed is False
    again, _, _ = _controller(tmp_path)
    again.open_for_trigger(ecodes.KEY_DOWN)
    assert again.bench_revealed is False


# -- Monthly (M) and yearly (Y) recurrence inside the event editor -----------


def test_event_editor_m_repeats_monthly_on_the_event_day(tmp_path):
    """M inside the event editor repeats the event on its day of the month."""
    controller, overlay, store = _controller(tmp_path, notes=["rent"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())

    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    day = store.read_entries_sorted()[0].event_date_datetime().astimezone().day
    assert store.read_entries_sorted()[0].recurrence == f"monthly:{day}"
    assert controller.mode == "event"
    assert f"Monthly {day}." in overlay.last_update()

    # Pressing M again turns the rule back off.
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence is None


def test_event_editor_y_repeats_yearly_on_the_event_date(tmp_path):
    """Y inside the event editor repeats the event on its month and day."""
    controller, overlay, store = _controller(tmp_path, notes=["birthday"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())

    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    local = store.read_entries_sorted()[0].event_date_datetime().astimezone()
    assert store.read_entries_sorted()[0].recurrence == (
        f"yearly:{local.month:02d}-{local.day:02d}"
    )
    assert f"Yearly {local.day}.{local.month:02d}." in overlay.last_update()

    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence is None


def test_monthly_and_yearly_replace_each_other_and_the_weekly_rule(tmp_path):
    """One event carries one frequency: the newest choice wins."""
    controller, _, store = _controller(tmp_path, notes=["rent"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())

    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence == "weekly:MO"
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence.startswith("monthly:")
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence.startswith("yearly:")
    # A weekday key switches the event back to a weekly rule from scratch.
    controller.handle(_event(ecodes.KEY_3), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence == "weekly:WE"
    controller.handle(_event(ecodes.KEY_0), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence is None


def test_monthly_and_yearly_keys_are_documented(tmp_path):
    """The hint row and the F3 panel both advertise the new frequencies."""
    from src.hotkey.notes_help import render_event_edit_help_lines

    controller, overlay, store = _controller(tmp_path, notes=["rent"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    rendered = overlay.last_update()
    assert "m/y monthly/yearly" in rendered
    panel = "\n".join(render_event_edit_help_lines())
    assert "repeat monthly on this day" in panel
    assert "repeat yearly on this date" in panel


def test_recurring_tab_lists_monthly_and_yearly_events(tmp_path):
    """The recurring tab renders non-weekly templates with their own label."""
    controller, overlay, store = _controller(tmp_path, notes=["rent"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    store.update_recurrence_at(0, "monthly:10")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F3), shift_down=set())
    assert "Monthly 10." in overlay.last_update()


def _dispatch_ready_note(tmp_path, skills=(), night_mode=False):
    """Repo controller whose single note is fully configured for insta-send.

    Alt+Enter only launches when the note carries a complete agent config and
    a project with a resolvable repository path, so every dispatch-skill launch
    test shares this setup.

    Args:
        tmp_path: pytest temporary directory for the store and projects root.
        skills: Dispatch skill names to pick on the note, in menu order.
        night_mode: Whether to also flag the note autonomous.

    Returns:
        The ``(controller, store, launcher)`` triple under test.
    """
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=True, priority=None,
        project=project.id, daily=False, tags=[], agent_harness="ca",
        agent_model="gpt-6-astra", agent_effort="high", night_mode=night_mode,
    )
    if skills:
        store.set_dispatch_skills_at(0, list(skills))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    return controller, store, launcher


def test_dispatch_skill_launch_prepends_invocation(tmp_path):
    """A note with a dispatch skill sends the skill invocation before the task.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _store, launcher = _dispatch_ready_note(
        tmp_path, skills=["github-seo-outreach"]
    )
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    launcher.assert_called_once()
    prompt = launcher.call_args.args[0][-1]
    assert prompt.startswith(skill_invocation("github-seo-outreach", "ca"))
    assert prompt.endswith("ship it" + STARTUP_SUFFIX)
    print(None)


def test_dispatch_skill_launch_keeps_night_mode_suffix(tmp_path):
    """Skill invocation leads and the night-mode suffix still trails the prompt.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _store, launcher = _dispatch_ready_note(
        tmp_path, skills=["github-seo-outreach"], night_mode=True
    )
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    prompt = launcher.call_args.args[0][-1]
    assert prompt.startswith(skill_invocation("github-seo-outreach", "ca"))
    assert prompt.endswith(STARTUP_SUFFIX + NIGHT_MODE_PROMPT_SUFFIX)
    assert prompt.count(NIGHT_MODE_PROMPT_SUFFIX) == 1
    assert "ship it" in prompt
    print(None)


def test_dispatch_skill_launch_lists_every_picked_skill_in_order(tmp_path):
    """Multi-select order is preserved in the prompt preamble."""
    controller, _store, launcher = _dispatch_ready_note(
        tmp_path, skills=["github-seo-outreach", "refactoring"]
    )
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    prompt = launcher.call_args.args[0][-1]
    first = prompt.index(skill_invocation("github-seo-outreach", "ca"))
    second = prompt.index(skill_invocation("refactoring", "ca"))
    assert first < second < prompt.index("ship it")


def test_launch_without_dispatch_skills_preserves_task_and_startup(tmp_path):
    """Notes with no picked skill keep the bare task text as the prompt.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _store, launcher = _dispatch_ready_note(tmp_path)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    assert launcher.call_args.args[0][-1] == "ship it" + STARTUP_SUFFIX
    print(None)


def _picker_controller(tmp_path, monkeypatch, names=("alpha", "beta", "gamma")):
    """Controller in browse mode with a stub dispatchable-skill catalog.

    The picker reads the catalog from the folder named by
    ``PHRASE_AUTOMATION_DISPATCH_SKILLS_DIR``, so each test points that at a
    temporary folder holding one ``SKILL.md`` per requested name.

    Args:
        tmp_path: pytest temporary directory for the store and skill folder.
        monkeypatch: pytest fixture used to set the catalog directory env var.
        names: Skill folder names to create, in alphabetical menu order.

    Returns:
        The ``(controller, overlay, store)`` triple under test.
    """
    skills_dir = tmp_path / "dispatchable-skills"
    for name in names:
        skill = skills_dir / name / "SKILL.md"
        skill.parent.mkdir(parents=True, exist_ok=True)
        skill.write_text(
            f"---\nname: {name}\ndescription: v1.0.0 — {name} skill.\n---\n",
            encoding="utf-8",
        )
    monkeypatch.setenv("PHRASE_AUTOMATION_DISPATCH_SKILLS_DIR", str(skills_dir))
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    return controller, overlay, store


def test_dispatch_skill_picker_opens_with_z(tmp_path, monkeypatch):
    """z on a browse row opens the picker listing every catalog skill."""
    controller, overlay, _store = _picker_controller(tmp_path, monkeypatch)
    controller.handle(_event(ecodes.KEY_Z), shift_down=set())

    assert controller.mode == "dispatch_skills"
    rendered = overlay.last_update()
    assert "alpha" in rendered and "beta" in rendered and "gamma" in rendered


def test_dispatch_skill_picker_space_persists_pick_order(tmp_path, monkeypatch):
    """Space checks rows and Enter stores the picks in the order they were made."""
    controller, _overlay, store = _picker_controller(tmp_path, monkeypatch)
    controller.handle(_event(ecodes.KEY_Z), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].dispatch_skills == ["beta", "alpha"]


def test_dispatch_skill_picker_reopens_with_current_picks(tmp_path, monkeypatch):
    """Reopening the picker seeds the checked set from the note's stored skills."""
    controller, overlay, store = _picker_controller(tmp_path, monkeypatch)
    store.set_dispatch_skills_at(0, ["gamma"])
    controller.handle(_event(ecodes.KEY_Z), shift_down=set())

    assert controller._dispatch_skill_picked == ["gamma"]
    assert "1" in overlay.last_update()


def test_dispatch_skill_picker_escape_discards_changes(tmp_path, monkeypatch):
    """Esc leaves the picker without writing the toggled skills to the note."""
    controller, _overlay, store = _picker_controller(tmp_path, monkeypatch)
    controller.handle(_event(ecodes.KEY_Z), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].dispatch_skills == []


def test_dispatch_skill_picker_space_toggles_off(tmp_path, monkeypatch):
    """A second Space on the same row unchecks it instead of duplicating it."""
    controller, _overlay, store = _picker_controller(tmp_path, monkeypatch)
    controller.handle(_event(ecodes.KEY_Z), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert store.read_entries_sorted()[0].dispatch_skills == []


def test_dispatch_skill_picker_without_catalog_stays_in_browse(
    tmp_path, monkeypatch
):
    """An empty catalog folder leaves the browse list untouched."""
    controller, _overlay, _store = _picker_controller(
        tmp_path, monkeypatch, names=()
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down=set())

    assert controller.mode == "view"


def test_priority_low_keeps_l_while_picker_uses_z(tmp_path, monkeypatch):
    """l stays the priority-low hotkey; only z reaches the skill picker.

    Regression guard for the first binding of this picker, which used l and was
    silently shadowed by ``PRIORITY_KEYS`` earlier in the browse handler: the
    note simply became low priority and the picker never opened.
    """
    controller, _overlay, store = _picker_controller(tmp_path, monkeypatch)
    controller.handle(_event(ecodes.KEY_L), shift_down=set())

    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].priority == "low"

    controller.handle(_event(ecodes.KEY_Z), shift_down=set())
    assert controller.mode == "dispatch_skills"


# -- Shift+Z: run dispatchable skills as the task itself, with no note --------


def _dispatch_run_controller(tmp_path, monkeypatch, names=("alpha", "beta")):
    """Browse-mode controller with a skill catalog and two repo-backed projects.

    Shift+Z needs both halves to open: a non-empty dispatchable-skill catalog
    and at least one project carrying a repository path.

    Args:
        tmp_path: pytest temporary directory for the store, repos, and catalog.
        monkeypatch: pytest fixture used to point the catalog env var at it.
        names: Skill folder names to create, in alphabetical menu order.

    Returns:
        The ``(controller, overlay, store, launcher)`` tuple under test.
    """
    skills_dir = tmp_path / "dispatchable-skills"
    for name in names:
        skill = skills_dir / name / "SKILL.md"
        skill.parent.mkdir(parents=True, exist_ok=True)
        skill.write_text(
            f"---\nname: {name}\ndescription: v1.0.0 — {name} skill.\n---\n",
            encoding="utf-8",
        )
    monkeypatch.setenv("PHRASE_AUTOMATION_DISPATCH_SKILLS_DIR", str(skills_dir))
    controller, overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    for name in ("web", "api/svc"):
        project = store.add_project(name, (10, 20, 30))
        store.set_project_path(project.id, str(root / name))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    return controller, overlay, store, launcher


def _settle_dispatch_run(controller, cli_row=0):
    """Walk the shared agent menu to the launch, mirroring real keypresses.

    Args:
        controller: Controller sitting in the agent menu's CLI stage.
        cli_row: Rows to step down before confirming the launcher.
    """
    for _ in range(cli_row):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    for _ in range(6):  # cli → (model) → (effort) → launch
        if controller.mode != "agent":
            break
        controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())


def test_dispatch_run_opens_without_a_note(tmp_path, monkeypatch):
    """Shift+Z opens the skill stage of the note-less dispatch picker."""
    controller, overlay, _store, _launcher = _dispatch_run_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})

    assert controller.mode == "dispatch_prompt"
    rendered = overlay.last_update()
    assert "alpha" in rendered and "beta" in rendered


def test_dispatch_run_launches_one_agent_per_picked_project(
    tmp_path, monkeypatch
):
    """Each picked project gets its own launch in its own repository."""
    controller, _overlay, _store, launcher = _dispatch_run_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # pick alpha
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # → projects
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # → agent menu

    assert controller.mode == "agent"
    _settle_dispatch_run(controller)

    assert launcher.call_count == 2
    cwds = {call.args[1] for call in launcher.call_args_list}
    assert cwds == {
        str(tmp_path / "projects_root" / "api/svc"),
        str(tmp_path / "projects_root" / "web"),
    }
    for call in launcher.call_args_list:
        prompt = call.args[0][-1]
        assert prompt.startswith(skill_invocation("alpha", call.args[0][0]))
    assert controller.mode == "view"


def test_dispatch_run_prompt_carries_repo_and_typed_context(
    tmp_path, monkeypatch
):
    """The prompt names the target repository and appends the typed context.

    Parameters: tmp_path - isolated notes directory; monkeypatch - dependency fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    controller, _overlay, _store, launcher = _dispatch_run_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # → projects
    for code in (ecodes.KEY_H, ecodes.KEY_I):  # typed into the context line
        controller.handle(_event(code), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # → agent menu
    _settle_dispatch_run(controller)

    launcher.assert_called_once()
    prompt = launcher.call_args.args[0][-1]
    assert str(tmp_path / "projects_root" / "web") in prompt
    assert prompt.endswith("hi" + STARTUP_SUFFIX)
    print(None)


def test_dispatch_run_enter_picks_the_highlighted_rows(tmp_path, monkeypatch):
    """Enter with nothing checked falls back to the row under the cursor."""
    controller, _overlay, _store, launcher = _dispatch_run_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    _settle_dispatch_run(controller)

    launcher.assert_called_once()
    assert launcher.call_args.args[0][-1].startswith(
        skill_invocation("alpha", launcher.call_args.args[0][0])
    )


def test_dispatch_run_escape_steps_back_then_leaves(tmp_path, monkeypatch):
    """Esc walks projects → skills → browse without launching anything."""
    controller, _overlay, _store, launcher = _dispatch_run_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "dispatch_prompt"
    assert controller._dispatch_prompt_stage == "skills"

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "view"
    assert controller._dispatch_prompt_stage is None
    launcher.assert_not_called()


def test_dispatch_run_abandoned_in_agent_menu_frees_the_next_launch(
    tmp_path, monkeypatch
):
    """Esc out of the agent menu drops the run instead of hijacking a note send.

    The pending run is flagged by ``_dispatch_prompt_stage``; leaving it set
    would make the next ordinary note launch fan out over the stale project
    picks.
    """
    controller, _overlay, _store, launcher = _dispatch_run_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # → projects
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # → agent menu

    assert controller.mode == "agent"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "view"
    assert controller._dispatch_prompt_stage is None
    launcher.assert_not_called()


def test_dispatch_run_without_repo_backed_projects_stays_in_browse(
    tmp_path, monkeypatch
):
    """No project carries a repository path, so there is nothing to run in."""
    skills_dir = tmp_path / "dispatchable-skills"
    (skills_dir / "alpha").mkdir(parents=True)
    (skills_dir / "alpha" / "SKILL.md").write_text(
        "---\nname: alpha\ndescription: v1.0.0 — alpha skill.\n---\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PHRASE_AUTOMATION_DISPATCH_SKILLS_DIR", str(skills_dir))
    controller, _overlay, store, _launcher, _root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    store.add_project("web", (10, 20, 30))  # tagged with no repo path
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})

    assert controller.mode == "view"


def _project_menu_dispatch_controller(tmp_path, monkeypatch):
    """Dispatch-run fixture parked in the project submenu on a repo project.

    Args:
        tmp_path: pytest temporary directory for the store, repos, and catalog.
        monkeypatch: pytest fixture used to point the catalog env var at it.

    Returns:
        The ``(controller, overlay, store, launcher)`` tuple under test, with
        the project submenu open and the first project ("web") highlighted.
    """
    controller, overlay, store, launcher = _dispatch_run_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"
    return controller, overlay, store, launcher


def test_project_menu_shift_z_scopes_the_dispatch_run(tmp_path, monkeypatch):
    """Shift+Z on a highlighted project opens the skill stage for it alone."""
    controller, overlay, _store, _launcher = _project_menu_dispatch_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})

    assert controller.mode == "dispatch_prompt"
    text = _project_metric_plain(overlay.last_update())
    assert "dispatch run on web ★? ⑂? — pick skills to run" in text
    assert "enter-launch" in text
    assert "alpha" in text and "beta" in text


def test_project_menu_dispatch_run_launches_the_scoped_project_only(
    tmp_path, monkeypatch
):
    """Enter on the skill stage skips project picking and launches one agent."""
    controller, _overlay, store, launcher = _project_menu_dispatch_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # pick alpha
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.mode == "agent"  # straight to the CLI stage, no projects
    _settle_dispatch_run(controller)

    launcher.assert_called_once()
    prompt = launcher.call_args.args[0][-1]
    web = next(p for p in store.read_projects() if p.name == "web")
    assert web.path in prompt
    assert str(tmp_path / "projects_root" / "api") not in prompt
    assert prompt.startswith(
        skill_invocation("alpha", launcher.call_args.args[0][0])
    )


def test_project_menu_dispatch_run_escape_returns_to_the_project_menu(
    tmp_path, monkeypatch
):
    """Esc backs a scoped run out to the submenu it was launched from."""
    controller, overlay, _store, launcher = _project_menu_dispatch_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "project"
    assert "🏷 project" in overlay.last_update()
    launcher.assert_not_called()


def test_project_menu_dispatch_run_needs_a_repo_backed_project(
    tmp_path, monkeypatch
):
    """A project with no repository path leaves the submenu untouched."""
    controller, overlay, store, launcher = _project_menu_dispatch_controller(
        tmp_path, monkeypatch
    )
    store.add_project("docs", (1, 2, 3))  # tagged with no repo path
    controller._projects = store.read_projects()
    controller._project_cursor = len(controller._projects) - 1
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})

    assert controller.mode == "project"
    assert "dispatch run" not in overlay.last_update()
    launcher.assert_not_called()


# -- Alt+Enter in compose: save the draft and send it straight to an agent ----


def _compose_send_controller(tmp_path, *, configured=True, tagged=True, quick=False):
    """Compose editor holding a typed draft, ready for an Alt+Enter send.

    Args:
        tmp_path: pytest temporary directory for the store and projects root.
        configured: Whether the draft carries a complete agent config, which is
            what separates an insta-send from the interactive agent selector.
        tagged: Whether the draft is tagged with a repo-backed project.
        quick: Whether to compose the Ctrl+Left quick-add variant, which saves
            straight into the In Progress list instead of the todo list.

    Returns:
        The ``(controller, store, launcher, root)`` tuple under test.
    """
    controller, _overlay, store, launcher, root = _repo_controller(tmp_path, notes=())
    if quick:
        controller.enter_todo_quick_compose()
    else:
        controller.enter_compose()
    if tagged:
        project = store.add_project("web", (10, 20, 30))
        store.set_project_path(project.id, str(root / "web"))
        controller._compose_project = project.id
    if configured:
        controller._compose_agent_harness = "ca"
        controller._compose_agent_model = "gpt-6-astra"
        controller._compose_agent_effort = "high"
    _type(controller, "ship it")
    return controller, store, launcher, root


def test_compose_alt_enter_instasends_configured_draft(tmp_path):
    """Alt+Enter saves the draft and launches its agent without any menu.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, store, launcher, root = _compose_send_controller(tmp_path)

    decision = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True
    )

    assert decision == (False, None, None)
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-h", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    # The note was promoted out of todo into In Progress by the send.
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["ship it"]
    assert controller.mode == "view"
    print(None)


def test_compose_alt_enter_opens_agent_menu_without_agent_config(tmp_path):
    """An unconfigured draft is saved, then the interactive selector opens."""
    controller, store, launcher, _root = _compose_send_controller(
        tmp_path, configured=False
    )

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    launcher.assert_not_called()
    assert controller.active is True
    assert controller.mode == "agent"
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["ship it"]


def test_compose_alt_enter_on_untagged_draft_keeps_note_in_todo(tmp_path):
    """Without a resolvable repo the draft stays in todo while the flow asks."""
    controller, store, launcher, _root = _compose_send_controller(
        tmp_path, tagged=False
    )

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    launcher.assert_not_called()
    assert controller.active is True
    assert controller.mode != "compose"
    assert store.read_newest_first() == ["ship it"]
    assert controller.in_progress_store.read_newest_first() == []


def test_compose_alt_enter_instasends_quick_add_draft(tmp_path):
    """A Ctrl+Left quick-add draft also sends instantly on Alt+Enter.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _store, launcher, root = _compose_send_controller(
        tmp_path, quick=True
    )

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-h", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    assert controller.in_progress_store.read_newest_first() == ["ship it"]
    assert controller.mode == "view"
    print(None)


def test_compose_plain_enter_still_only_saves(tmp_path):
    """Regression guard: plain Enter must keep saving and closing, never send."""
    controller, store, launcher, _root = _compose_send_controller(tmp_path)

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    launcher.assert_not_called()
    assert controller.active is False
    assert store.read_newest_first() == ["ship it"]


def test_compose_alt_enter_on_empty_draft_just_closes(tmp_path):
    """An empty buffer has nothing to save and nothing to send."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, notes=()
    )
    controller.enter_compose()

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    launcher.assert_not_called()
    assert controller.active is False
    assert store.read_newest_first() == []


def test_compose_alt_enter_shift_enter_still_inserts_newline(tmp_path):
    """Shift+Alt+Enter keeps the newline behavior instead of sending."""
    controller, _store, launcher, _root = _compose_send_controller(tmp_path)

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=_SHIFT, alt_down=True)

    launcher.assert_not_called()
    assert controller.mode == "compose"
    assert controller._editor.buffer == "ship it\n"


def test_f5_cycles_selected_note_through_the_chronotype_bands(tmp_path):
    """F5 walks day order and the press after "night" clears the band."""
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    for expected in ("morning", "midday", "night"):
        controller.handle(_event(ecodes.KEY_F5), shift_down=set())
        assert store.read_entries_sorted()[0].chronotype == expected
    # One more press unsets the band, so the same key both sets and clears.
    controller.handle(_event(ecodes.KEY_F5), shift_down=set())
    assert store.read_entries_sorted()[0].chronotype is None
    assert controller.active is True


def test_f5_chronotype_applies_to_all_marked_notes(tmp_path):
    """A multi-selection converges on the cursor note's resulting band."""
    controller, _overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})

    controller.handle(_event(ecodes.KEY_F5), shift_down=set())

    bands = {e.text: e.chronotype for e in store.read_entries_sorted()}
    assert bands["b"] == "morning"
    assert bands["c"] == "morning"
    assert bands["a"] is None


def test_f5_converges_mixed_chronotype_selection_instead_of_cycling_each(tmp_path):
    """Marked notes are set to the cursor's band, not stepped individually."""
    controller, _overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    index = [e.text for e in store.read_entries_sorted()].index("c")
    store.set_chronotype_at(index, "night")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})

    controller.handle(_event(ecodes.KEY_F5), shift_down=set())

    bands = {e.text: e.chronotype for e in store.read_entries_sorted()}
    # The cursor note "b" was unset, so it steps to "morning"; "c" is dragged
    # back from "night" to match rather than advancing past it.
    assert bands["b"] == "morning"
    assert bands["c"] == "morning"


def test_f5_ignored_in_history_view(tmp_path):
    """Finished notes have no energy band left to decide anything."""
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.enter_history_view()

    controller.handle(_event(ecodes.KEY_F5), shift_down=set())

    assert all(e.chronotype is None for e in store.read_entries_sorted())


def test_help_catalog_advertises_the_chronotype_key(tmp_path):
    """F5 is discoverable in the help overlay next to the bench keys."""
    entries = [
        entry
        for section in HELP_SECTIONS
        for entry in section.entries
        if entry.keys == "F5"
    ]
    assert len(entries) == 1
    assert "chronotype" in entries[0].action.lower()


# --- Chronotype sort (F11) -------------------------------------------------


def _chronotype_sorted_controller(tmp_path, bands, *, hour=8):
    """Open a browse list of todo notes tagged with ``bands`` at a fixed hour.

    Args:
        tmp_path: Pytest temporary directory for the store.
        bands: Note text -> chronotype band to tag it with (``None`` = anytime).
        hour: Local hour the controller should treat as "now" when sorting.

    Returns:
        The ``(controller, overlay, store)`` triple with the list already open.
    """
    controller, overlay, store = _controller(tmp_path, notes=list(bands))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    for text, band in bands.items():
        if band is None:
            continue
        index = next(
            i
            for i, entry in enumerate(store.read_entries_sorted())
            if entry.text == text
        )
        store.set_chronotype_at(index, band)
    controller._chronotype_sort_now = lambda: datetime(2026, 8, 5, hour, 0)
    controller._reload_active_lists()
    return controller, overlay, store


def test_f11_sorts_the_active_list_by_the_current_energy_band(tmp_path):
    """F11 re-orders the list already on screen — it opens nothing."""
    controller, overlay, store = _chronotype_sorted_controller(
        tmp_path,
        {"night task": "night", "morning task": "morning", "anytime task": None},
        hour=8,
    )

    decision = controller.handle(_event(CHRONOTYPE_SORT_KEYCODE, 1), shift_down=set())

    assert decision == (False, None, None)  # F11 is swallowed
    assert controller.list_kind == "active"  # no view of its own
    assert controller.cursor == 0
    # 08:00 is the morning band: morning leads, then the bands still to come,
    # and the untagged note trails as "anytime".
    assert controller.notes == ["morning task", "night task", "anytime task"]
    assert "🌓 morning first" in overlay.last_update()


def test_f11_again_restores_the_normal_ordering(tmp_path):
    """The sort is a toggle: a second press hands the list back to pin/priority."""
    controller, overlay, store = _chronotype_sorted_controller(
        tmp_path,
        {"night task": "night", "morning task": "morning"},
        hour=8,
    )
    before = list(controller.notes)

    controller.handle(_event(CHRONOTYPE_SORT_KEYCODE, 1), shift_down=set())
    controller.handle(_event(CHRONOTYPE_SORT_KEYCODE, 1), shift_down=set())

    assert controller._chronotype_sort is False
    assert controller.notes == before
    assert "🌓 morning first" not in overlay.last_update()


def test_f11_keeps_notes_inside_their_own_section(tmp_path):
    """Each section sorts independently, so no note migrates between lists."""
    controller, overlay, store = _controller(
        tmp_path,
        notes=["todo night", "todo morning"],
        with_in_progress_store=True,
        in_progress=["wip night"],
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    for target_store, bands in (
        (store, {"todo night": "night", "todo morning": "morning"}),
        (controller.in_progress_store, {"wip night": "night"}),
    ):
        for text, band in bands.items():
            index = next(
                i
                for i, entry in enumerate(target_store.read_entries_sorted())
                if entry.text == text
            )
            target_store.set_chronotype_at(index, band)
    controller._chronotype_sort_now = lambda: datetime(2026, 8, 5, 8, 0)
    controller._reload_active_lists()

    controller.handle(_event(CHRONOTYPE_SORT_KEYCODE, 1), shift_down=set())

    # The night-tagged in-progress note stays in its own block instead of
    # sinking behind the morning todo.
    assert controller.notes[0] == "wip night"
    assert controller.notes[1:] == ["todo morning", "todo night"]


def test_f11_state_persists_across_sessions(tmp_path):
    """The sort survives a restart, like the F7 bench reveal."""
    controller, _overlay, store = _chronotype_sorted_controller(
        tmp_path, {"morning task": "morning"}
    )

    controller.handle(_event(CHRONOTYPE_SORT_KEYCODE, 1), shift_down=set())

    assert store.read_chronotype_sort() is True
    restarted, _overlay2, _store2 = _controller(tmp_path, notes=[])
    assert restarted._chronotype_sort is True


def test_f11_is_inert_in_the_history_view(tmp_path):
    """Finished notes have no energy band left to order, so F11 does nothing."""
    controller, _overlay, _store = _chronotype_sorted_controller(
        tmp_path, {"morning task": "morning"}
    )
    controller.list_kind = "history"

    controller.handle(_event(CHRONOTYPE_SORT_KEYCODE, 1), shift_down=set())

    assert controller._chronotype_sort is False


def test_help_catalog_advertises_the_chronotype_sort_key(tmp_path):
    """F11 is discoverable in the help overlay next to the F10 sort."""
    entries = [
        entry
        for section in HELP_SECTIONS
        for entry in section.entries
        if entry.keys == "F11"
    ]
    assert len(entries) == 1
    assert "chronotype" in entries[0].action.lower()


def test_ctrl_f_on_the_help_sheet_filters_the_catalog(tmp_path):
    """Verify the requested F1 interaction.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "help"
    _wait_help_render(controller)
    full = overlay.last_update()

    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    assert controller._help_search_active is True
    _wait_help_render(controller)
    assert "Search:" in overlay.last_update()

    for code in (ecodes.KEY_A, ecodes.KEY_G, ecodes.KEY_E, ecodes.KEY_N, ecodes.KEY_T):
        controller.handle(_event(code), shift_down=set())
    assert controller._help_search_query == "agent"
    _wait_help_render(controller)
    filtered = overlay.last_update()
    assert filtered != full
    assert "Search: agent" in filtered
    # Filtering retains a matching section and removes unrelated chronotype rows.
    assert "AGENTS & MODELS" in filtered
    assert "chronotype" not in filtered.lower()
    assert controller.mode == "help"
    print(None)


def test_help_search_backspace_and_esc_restore_the_full_sheet(tmp_path):
    """Verify the requested F1 interaction.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    _wait_help_render(controller)
    full = overlay.last_update()
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    for code in (ecodes.KEY_A, ecodes.KEY_G):
        controller.handle(_event(code), shift_down=set())
    assert controller._help_search_query == "ag"

    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    assert controller._help_search_query == "a"

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._help_search_query == ""
    assert controller.mode == "help"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._help_search_active is False
    assert controller.mode == "help"
    _wait_help_render(controller)
    assert overlay.last_update() == full
    print(None)


def test_help_search_enter_keeps_the_filter_and_f1_closes_the_sheet(tmp_path):
    """Verify the requested F1 interaction.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    for code in (ecodes.KEY_A, ecodes.KEY_G):
        controller.handle(_event(code), shift_down=set())

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._help_search_active is False
    assert controller._help_search_query == "ag"
    _wait_help_render(controller)
    assert "Ctrl+F search" in overlay.last_update()

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "view"
    # Reopening the sheet starts from a clean, unfiltered catalog.
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller._help_search_query == ""
    _wait_help_render(controller)
    _assert_main_help_sheet(overlay.last_update())
    print(None)


def test_park_in_compose_resumed_on_another_workspace_keeps_the_draft(tmp_path):
    # The resume-time filter re-resolve reloads browse lists; a session parked
    # mid-compose must still come back with its draft and mode intact.
    controller, _overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=4)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _press_ctrl_w(controller, 4, shift=False)
    controller.enter_compose()
    _type(controller, "hello")
    parked_text = controller._editor.buffer

    _park_and_resume_on(controller, 5)
    assert controller.mode == "compose"
    assert controller._editor.buffer == parked_text
    assert controller._workspace_filter_active is False


def test_worktree_merge_hotkey_documented_in_the_help_catalog(tmp_path):
    """O / Shift+O are discoverable on the F1 sheet, not the compact hint."""
    controller, overlay, _store = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    hint = overlay.last_update() or ""
    assert "o-merge" not in hint.lower()
    _assert_help_documents(
        "merge primary/master into the highlighted in-progress worktree",
        "merge primary/master into every in-progress worktree",
    )


# -- Natural-language date prompt ("p" inside the date editor) ---------------

def _open_event_popup(tmp_path, note="meeting"):
    """Open the modal event date editor on a single note."""
    controller, overlay, store = _controller(tmp_path, notes=[note])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller._date_editor_popup["kind"] == "event"
    return controller, overlay, store


def test_p_opens_the_date_phrase_prompt_inside_the_event_popup(tmp_path):
    """``p`` swaps the field row for a free-text line instead of adjusting."""
    controller, overlay, _ = _open_event_popup(tmp_path)
    assert controller._date_editor_popup.get("prompt_active") is False

    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    assert controller._date_editor_popup["prompt_active"] is True
    assert controller.mode == "event"
    assert "tuesday" in overlay.last_update().lower()


def test_typed_phrase_fills_the_event_start_and_end(tmp_path):
    """A locally understood phrase is applied without touching the network."""
    controller, _overlay, _store = _open_event_popup(tmp_path)
    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    _type(controller, "tomorrow")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller._date_editor_popup["prompt_active"] is False
    expected = (datetime.now() + timedelta(days=1)).date()
    assert controller._event_value is not None
    assert controller._event_value.date() == expected


def test_typed_phrase_survives_into_the_saved_note(tmp_path):
    """Enter on the popup persists the phrase-filled datetime to the store."""
    controller, _overlay, store = _open_event_popup(tmp_path)
    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    _type(controller, "tomorrow")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    stored = store.read_entries_sorted()[0].event_date_datetime()
    assert stored is not None
    assert stored.date() == (datetime.now() + timedelta(days=1)).date()


def test_unparsable_phrase_keeps_the_prompt_open_with_a_status(tmp_path):
    """Nonsense text must not close the prompt or wipe the note's date."""
    controller, overlay, _store = _open_event_popup(tmp_path)
    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    _type(controller, "zzz qqq")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller._date_editor_popup["prompt_active"] is True
    assert controller._date_phrase_status
    assert controller._date_editor_popup is not None
    assert "zzz" in overlay.last_update() or controller._date_phrase_status


def test_esc_leaves_the_prompt_but_keeps_the_date_popup(tmp_path):
    """Esc is a one-level back out of the prompt, not out of the editor."""
    controller, _overlay, _store = _open_event_popup(tmp_path)
    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    _type(controller, "tomorrow")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller._date_editor_popup is not None
    assert controller._date_editor_popup["prompt_active"] is False
    assert controller.mode == "event"


def test_prompt_letters_do_not_reach_the_editor_shortcuts(tmp_path):
    """While typing, ``e``/``m``/``y`` are characters, not editor commands."""
    controller, _overlay, _store = _open_event_popup(tmp_path)
    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    _type(controller, "me")

    assert controller._date_editor_popup["prompt_active"] is True
    assert controller._date_editor_popup.get("recurrence") in (None, "")


def test_prompt_reopens_clean_after_a_previous_use(tmp_path):
    """Reopening the popup must not show a stale phrase or status line."""
    controller, _overlay, _store = _open_event_popup(tmp_path)
    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    _type(controller, "zzz")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._date_phrase_status

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller._date_editor_popup["prompt_active"] is False
    assert controller._date_phrase_status == ""


def test_phrase_prompt_fills_a_schedule_duration(tmp_path):
    """Duration editors accept "90 min" style phrases from the same prompt."""
    controller, _overlay, _store = _controller(tmp_path, notes=["sprint"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert controller._date_editor_popup["kind"] == "schedule"

    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    controller._date_phrase_editor.reset("90 min")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller._schedule_value == timedelta(minutes=90)
    assert controller._date_editor_popup["prompt_active"] is False


class _StubDatePhraseService:
    """Date parser that only ever answers through the (stubbed) model."""

    def __init__(self, result):
        self.result = result
        self.calls = []

    def parse(self, phrase, *, kind, now=None, allow_model=True, **kwargs):
        self.calls.append((phrase, kind, allow_model))
        if not allow_model:
            return DatePhraseResult(status=STATUS_UNPARSED, detail="offline")
        return self.result


def test_phrase_the_grammar_misses_is_resolved_by_the_model_worker(tmp_path):
    """An exotic phrase goes to the worker and lands on the hotkey thread."""
    resolved = datetime.now().astimezone().replace(
        microsecond=0
    ) + timedelta(days=5)
    service = _StubDatePhraseService(
        DatePhraseResult(status=STATUS_OK, start=resolved, source="model")
    )
    controller, _overlay, _store = _open_event_popup(tmp_path)
    controller.date_phrase_service = service
    controller._date_phrase_thread_runner = lambda run: run()

    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    _type(controller, "the day after the sprint review")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    # The worker ran synchronously here, but the answer must still be applied
    # by the drain on the hotkey thread, never from the worker itself.
    assert controller._event_value is None or controller._event_value != resolved
    controller.drain_date_phrase_result()
    assert controller._event_value == resolved
    assert [call[2] for call in service.calls] == [False, True]


def test_model_answer_is_dropped_when_the_popup_already_closed(tmp_path):
    """A late model reply must not resurrect a dismissed editor."""
    service = _StubDatePhraseService(
        DatePhraseResult(status=STATUS_OK, start=datetime.now(), source="model")
    )
    controller, _overlay, _store = _open_event_popup(tmp_path)
    controller.date_phrase_service = service
    controller._date_phrase_thread_runner = lambda run: run()

    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    _type(controller, "whenever")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._date_editor_popup is None

    controller.drain_date_phrase_result()
    assert controller._date_editor_popup is None


def _workspace_top_setup(tmp_path, *, workspace=2):
    """Build a controller whose In Progress block spans two workspaces.

    The newest-first store order puts the *other* desktop's task first, so any
    reordering the pinning performs is visible in the rendered list.

    Args:
        tmp_path: Pytest temporary directory for the notes document.
        workspace: Desktop the "mine" task's project is assigned to.

    Returns:
        ``(controller, overlay, store)`` with "mine" tagged to a project on
        ``workspace`` and "theirs" tagged to a project on another desktop.
    """
    controller, overlay, store = _controller(
        tmp_path, in_progress=["mine", "theirs"]
    )
    mine_project = store.add_project("mine-project", (10, 20, 30))
    other_project = store.add_project("other-project", (40, 50, 60))
    store.set_project_workspace(mine_project.id, workspace)
    store.set_project_workspace(other_project.id, (workspace % 10) + 1)
    in_progress = controller.in_progress_store
    for text, project_id in (
        ("mine", mine_project.id),
        ("theirs", other_project.id),
    ):
        index = next(
            i
            for i, entry in enumerate(in_progress.read_entries_sorted())
            if entry.text == text
        )
        in_progress.set_project_at(index, project_id)
    return controller, overlay, store


def test_current_workspace_in_progress_tasks_are_pinned_to_the_top(tmp_path):
    """This desktop's In Progress work leads the block, closed by the rule."""
    from src.overlay.notes_display import WORKSPACE_TOP_RULE_MARKER

    controller, _overlay, _store = _workspace_top_setup(tmp_path, workspace=2)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ):
        controller.open_for_trigger(ecodes.KEY_DOWN)

    assert [entry.text for entry in controller.in_progress_entries] == [
        "mine",
        "theirs",
    ]
    assert controller._workspace_top_count == 1
    lines = controller._render_view().split("\n")
    rule_index = lines.index(WORKSPACE_TOP_RULE_MARKER)
    mine_index = next(i for i, line in enumerate(lines) if "mine" in line)
    theirs_index = next(i for i, line in enumerate(lines) if "theirs" in line)
    assert mine_index < rule_index < theirs_index


def test_workspace_filter_view_draws_no_workspace_top_rule(tmp_path):
    """With Ctrl+W on, every row is already this desktop's — no rule."""
    from src.overlay.notes_display import WORKSPACE_TOP_RULE_MARKER

    controller, _overlay, _store = _workspace_top_setup(tmp_path, workspace=2)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ):
        controller.open_for_trigger(ecodes.KEY_DOWN)
        controller.handle(
            _event(ecodes.KEY_W),
            shift_down=set(),
            ctrl_down=True,
            right_ctrl_down=False,
        )

    assert controller._workspace_filter_active is True
    assert controller._workspace_top_count == 0
    assert WORKSPACE_TOP_RULE_MARKER not in controller._render_view()


def test_no_workspace_top_rule_when_every_task_is_on_this_workspace(tmp_path):
    """A rule at the very bottom of the block would separate nothing."""
    from src.overlay.notes_display import WORKSPACE_TOP_RULE_MARKER

    controller, _overlay, _store = _workspace_top_setup(tmp_path, workspace=2)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=3
    ):
        controller.open_for_trigger(ecodes.KEY_DOWN)

    # Workspace 3 owns "theirs" only... every other task is foreign, so the
    # single match still splits the block; workspace 9 owns nothing at all.
    assert controller._workspace_top_count == 1
    controller._session_workspace = 9
    controller._reload_active_lists()
    assert controller._workspace_top_count == 0
    assert WORKSPACE_TOP_RULE_MARKER not in controller._render_view()


def test_unknown_workspace_leaves_the_in_progress_order_untouched(tmp_path):
    """A failed desktop lookup never reorders the list."""
    controller, _overlay, _store = _workspace_top_setup(tmp_path, workspace=2)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=None
    ):
        controller.open_for_trigger(ecodes.KEY_DOWN)

    assert controller._workspace_top_count == 0
    untouched = [
        entry.text
        for entry in controller.in_progress_store.read_entries_sorted()
    ]
    assert [entry.text for entry in controller.in_progress_entries] == untouched


def test_workspace_top_rule_renders_as_a_light_blue_dashed_full_width_line():
    """The helper expands the marker to a dashed rule spanning the window."""
    from src.overlay.notes_display import (
        WORKSPACE_TOP_RULE_MARKER,
        WORKSPACE_TOP_RULE_TEXT_COLOR,
        _MARKER_COLORS,
        format_notes_overlay_text,
    )

    rendered = format_notes_overlay_text(
        f"head\n{WORKSPACE_TOP_RULE_MARKER}\ntail", 40
    )
    rule_line = next(
        line
        for line in rendered.split("\n")
        if line.startswith(WORKSPACE_TOP_RULE_MARKER)
    )
    body = rule_line[len(WORKSPACE_TOP_RULE_MARKER) :]
    assert body.startswith("- - -")
    assert set(body) <= {"-", " "}
    assert 38 <= len(body) <= 40
    assert _MARKER_COLORS[WORKSPACE_TOP_RULE_MARKER] == WORKSPACE_TOP_RULE_TEXT_COLOR
    assert WORKSPACE_TOP_RULE_TEXT_COLOR == "#7fc7ff"


def test_project_codex_picker_sets_default_and_returns_to_project(tmp_path):
    """Project ¨ reuses the picker and changes only project metadata."""
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    project = store.add_project("web", (10, 20, 30))
    controller._codex_instance_rows = lambda: [{"id": 1}, {"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHTBRACE), shift_down=set())
    assert controller.mode == "codex_instance"
    assert "project" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_2), shift_down=set())
    assert controller.mode == "project"
    assert store.read_projects()[0].agent_codex_instance == 2
    assert store.read_entries_sorted()[0].agent_codex_instance is None
    assert "CX2" in notes_overlay_markup(overlay.last_update())[0]
    controller.handle(_event(ecodes.KEY_RIGHTBRACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_0), shift_down=set())
    assert store.read_projects()[0].agent_codex_instance is None
    controller.handle(_event(ecodes.KEY_F1), shift_down=set())
    assert controller.mode == "help"
    assert any(e.keys == "P then ¨" for section in HELP_SECTIONS for e in section.entries)


@pytest.mark.parametrize("project_menu", [False, True])
def test_codex_number_shortcut_assigns_project_without_retagging(tmp_path, project_menu):
    """Ctrl+Shift+digits owns neither project slots nor monitor placement."""
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    project = store.add_project("web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller._codex_instance_rows = lambda: [{"id": 1}, {"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    if project_menu:
        controller.handle(_event(ecodes.KEY_P), shift_down=set())
    for key, expected in ((ecodes.KEY_1, 1), (ecodes.KEY_2, 2), (ecodes.KEY_0, None)):
        assert controller.handle(_event(key), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True) == (False, None, None)
        assert store.read_projects()[0].agent_codex_instance == expected
        assert store.read_entries_sorted()[0].project == project.id
        assert controller.mode == ("project" if project_menu else "view")
    controller.handle(_event(ecodes.KEY_9), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert store.read_projects()[0].agent_codex_instance is None
    assert any(e.keys == "Ctrl+Shift+1…9 / 0" for section in HELP_SECTIONS for e in section.entries)


def test_codex_number_shortcut_repeat_and_modifier_release(tmp_path):
    """Repeats never assign twice and OS-visible modifier releases pass through."""
    controller, _, store = _controller(tmp_path, notes=["ship it"])
    controller._codex_instance_rows = lambda: [{"id": 1}, {"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_2, value=2), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert store.read_entries_sorted()[0].agent_codex_instance is None
    forwarded = []
    release = _event(ecodes.KEY_LEFTCTRL, value=0)
    controller.handle(release, shift_down=set(), forwarded_down={ecodes.KEY_LEFTCTRL}, forward=lambda event: forwarded.append(event))
    assert forwarded == [release]


@pytest.mark.parametrize("picker", [False, True])
@pytest.mark.parametrize("harness,model", [(None, None), ("oa", "stealth/ox-alpha"), ("ca", None), ("ca", "gpt-6-astra")])
def test_codex_assignment_selects_first_gpt_only_when_needed(tmp_path, picker, harness, model):
    """CX assignment activates a Codex model without changing other marked rows."""
    controller, overlay, store = _controller(tmp_path)
    store.add("target", agent_harness=harness, agent_model=model, agent_effort="high")
    controller._codex_instance_rows = lambda: [{"id": 1}, {"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    first_gpt = next(o.model_id for o in controller._enabled_catalog_options("ca") if o.model_id.startswith("gpt-"))
    if picker:
        controller.handle(_event(ecodes.KEY_RIGHTBRACE), shift_down=set())
        controller.handle(_event(ecodes.KEY_2), shift_down=set())
    else:
        controller.handle(_event(ecodes.KEY_2), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    entry = store.read_entries_sorted()[0]
    assert entry.agent_harness == "ca"
    assert entry.agent_model == (model if harness == "ca" and model else first_gpt)
    assert entry.agent_effort == "high"
    assert entry.agent_codex_instance == 2
    assert "CX2" in notes_overlay_markup(overlay.last_update())[0]


def test_codex_assignment_no_enabled_gpt_is_noop_and_clear_preserves_model(tmp_path):
    controller, _, store = _controller(tmp_path)
    store.add("target", agent_harness="oa", agent_model="stealth/ox-alpha")
    controller._codex_instance_rows = lambda: [{"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._enabled_catalog_options = lambda cli: ()
    controller.handle(_event(ecodes.KEY_2), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    entry = store.read_entries_sorted()[0]
    assert entry.agent_codex_instance is None
    assert entry.agent_harness == "oa"
    store.update_agent_codex_instance_by_id(entry.id, 2)
    controller.handle(_event(ecodes.KEY_0), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    entry = store.read_entries_sorted()[0]
    assert entry.agent_codex_instance is None
    assert entry.agent_harness == "oa"


@pytest.mark.parametrize("project_menu", [False, True])
def test_project_cx_fallback_changes_only_matching_selected_task(tmp_path, project_menu):
    controller, _, store = _controller(tmp_path)
    project = store.add_project("web", (10, 20, 30))
    store.add("target", project=project.id, agent_harness="oa", agent_model="stealth/ox-alpha")
    store.add("other", project=project.id, agent_harness="oa", agent_model="stealth/ox-alpha")
    controller._codex_instance_rows = lambda: [{"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    selected = controller._entry_at_unified_index(controller.cursor)
    other = next(e for e in store.read_entries_sorted() if e.id != selected.id)
    controller._marked_ids = {selected.id, other.id}
    if project_menu:
        controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    rows = {e.id: e for e in store.read_entries_sorted()}
    assert rows[selected.id].agent_harness == "ca"
    assert rows[other.id].agent_harness == "oa"
    assert store.read_projects()[0].agent_codex_instance == 2
    assert controller.mode == ("project" if project_menu else "view")


def test_codex_shortcut_does_not_spawn_processes(tmp_path, monkeypatch):
    """The evdev shortcut returns without invoking any external process."""
    controller, _, store = _controller(tmp_path, notes=["target"])
    controller._codex_instance_rows = lambda: [{"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    def forbidden(*args, **kwargs):
        raise AssertionError("CX assignment must not spawn on the input thread")
    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    controller.handle(_event(ecodes.KEY_2), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert store.read_entries_sorted()[0].agent_codex_instance == 2


def test_project_cx_from_compose_does_not_change_existing_note_model(tmp_path):
    """Project settings opened by a draft never normalize a stale browse row."""
    controller, _, store = _controller(tmp_path)
    project = store.add_project("web", (10, 20, 30))
    store.add("existing", project=project.id, agent_harness="oa", agent_model="stealth/ox-alpha")
    controller._codex_instance_rows = lambda: [{"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller._project_return = "compose"
    controller.handle(_event(ecodes.KEY_RIGHTBRACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down=set())
    assert store.read_projects()[0].agent_codex_instance == 2
    assert store.read_entries_sorted()[0].agent_harness == "oa"


@pytest.mark.parametrize("model", ["gpt-6-astra", "-gpt-6-astra", "gpt-6-astra"])
def test_legacy_nvidia_gpt_launch_uses_codex_without_editing_note(tmp_path, model):
    """Old catalog selections route to Codex with prompt and account intact.

    Parameters: tmp_path - isolated notes directory; model - selected model identifier.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} model={model}")
    controller, _overlay, store, launcher, root, target = _configured_controller(
        tmp_path, harness="na", model=model, effort="xhigh", in_progress=True
    )
    target.update_agent_codex_instance_by_id(target.read_entries_sorted()[0].id, 2)
    before = controller.in_progress_store.path.read_bytes()
    flag = controller._agent_model_flag_for("na", model)
    controller._launch_agent_now(
        "na", flag, "-xh", "Resolve skill agent conflicts with quoted 'words'",
        str(root / "web"), entry=target.read_entries_sorted()[0],
    )
    argv = launcher.call_args.args[0]
    assert argv == [
        "ca", "-" + model.lstrip("-"), "-xh",
        "Resolve skill agent conflicts with quoted 'words'" + STARTUP_SUFFIX,
    ]
    assert launcher.call_args.args[2]["ACC_CODEX_INSTANCE"] == "2"
    assert controller.in_progress_store.path.read_bytes() == before
    print(None)


def test_nvidia_default_launch_still_uses_its_configured_wrapper(tmp_path):
    """Verify Notes launch behavior with explicit startup instructions.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, *_ = _repo_controller(tmp_path)
    assert controller._build_agent_argv("na", None, "-h", "two words") == [
        "na", "-h", "two words" + STARTUP_SUFFIX,
    ]
    print(None)


def test_model_hotkey_cycle_lists_luna_only_under_codex(tmp_path):
    """The hotkey cannot select the formerly duplicated NVIDIA/Luna entry."""
    controller, *_ = _repo_controller(tmp_path)
    assert [cli for model, cli in controller._model_cycle() if model == "gpt-6-astra"] == ["ca"]


def test_retry_hotkey_routes_legacy_nvidia_luna_to_codex(tmp_path):
    """Ctrl+R retries the existing task and returns control to the notes list.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _, launcher, root, target = _configured_controller(
        tmp_path, harness="na", model="gpt-6-astra", effort="xhigh",
        in_progress=True,
    )
    while controller._cursor_section() != "in_progress":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    before = target.path.read_bytes()
    controller.handle(_event(ecodes.KEY_R), shift_down=set(), ctrl_down=True)
    assert controller.mode == "retry_prompt"
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-xh", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY,
    )
    assert controller.mode == "view"
    assert target.path.read_bytes() == before
    print(None)


def test_global_transfer_hotkey_is_reexported_and_documented():
    """The centralized binding remains visible through notes_mode and F1."""
    from src.hotkey.notes_mode import FOCUSED_TRANSFER_KEYCODE

    assert FOCUSED_TRANSFER_KEYCODE == ecodes.KEY_F6
    assert any(
        entry.keys == "F6 (console)"
        for section in HELP_SECTIONS
        for entry in section.entries
    )


def test_stopped_batch_hotkey_is_reexported_and_documented():
    """The Nordic Ä key is centralized and appears in the help catalog."""
    from src.hotkey.notes_mode import STOPPED_BATCH_TRANSFER_KEYCODE

    assert STOPPED_BATCH_TRANSFER_KEYCODE == ecodes.KEY_F7
    assert any(
        entry.keys == "F7 (console)"
        for section in HELP_SECTIONS
        for entry in section.entries
    )


def test_global_prompt_history_hotkey_is_reexported_and_documented():
    """The F8 binding appears in both the keymap re-export and F1 catalog."""
    from src.hotkey.notes_mode import FOCUSED_PROMPT_HISTORY_KEYCODE

    assert FOCUSED_PROMPT_HISTORY_KEYCODE == ecodes.KEY_F8
    assert any(
        entry.keys == "F8 (console)"
        for section in HELP_SECTIONS
        for entry in section.entries
    )
    assert any(
        entry.keys == "Ctrl+↑/↓ (history)" and "message" in entry.action
        for section in HELP_SECTIONS
        for entry in section.entries
    )


@pytest.mark.parametrize("live", [True, False])
def test_enter_on_recovered_duplicate_link_queues_attach_without_editing_notes(tmp_path, monkeypatch, live, session_placement):
    """The real Notes Enter path consumes recovered identities off-thread.

    Parameters: tmp_path - temporary notes directory; monkeypatch - dependency fixture; live - test fixture or case parameter; session_placement - captured workspace switch and move calls.
    Returns: None.
    """
    print(f'tmp_path={tmp_path} monkeypatch={monkeypatch} live={live} session_placement={session_placement}')
    from src.agent_monitor.handoff_notes import HandoffNote
    from src.agent_monitor.runner import AgentMonitorRunner

    prompt = "Remove the UM tags"
    title = "Remove UM tags - project_fix-remove-um-tags"
    controller, _overlay, store = _controller(tmp_path, in_progress=[prompt])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    registry = [{
        "id": "saved-session", "tmux_name": "acc-codex-saved",
        "project_path": "/project", "summary": "Remove UM tags",
        "launch_command": ["codex", "/goal " + prompt],
        "launch_env": {
            "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "duplicate",
            "PHRASE_AUTOMATION_NOTES_FILE": str(store.path),
        },
    }]
    monitor = AgentMonitorRunner(logger=MagicMock())
    monitor._update_attachable_session_ids(
        [], registry, registry, {"acc-codex-saved"} if live else set(),
        handoff_notes=[HandoffNote(entry.id, str(store.path), "/project", prompt, title)],
    )
    controller.set_agent_session_provider(monitor.get_attachable_session_id)
    controller.set_live_tmux_provider(monitor.get_live_tmux_session)
    workers = []
    launched = []
    controller._session_open_thread_runner = workers.append
    controller.agent_launcher = lambda argv, *_args: launched.append(argv)
    monkeypatch.setattr(controller, "_resolve_session_window", lambda *_args: 0)
    monkeypatch.setattr(controller, "_wait_for_session_window", lambda *_args, **_kwargs: 0)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    before = store.path.read_bytes()

    assert controller.handle(_event(ecodes.KEY_ENTER), shift_down=set()) == (False, None, None)
    assert launched == []
    assert len(workers) == 1
    workers[0]()
    assert launched == [["agent-command-center", "sessions", "attach", "saved-session"]]
    assert store.path.read_bytes() == before
    assert session_placement, "session reopen must place the unassigned window"
    print(None)


def test_notes_menu_displays_published_star_loss(tmp_path, monkeypatch):
    """Show an ACC removal in the Notes footer and hovered project calendar.

    Parameters: tmp_path - isolated ACC snapshot and Notes store; monkeypatch - date and state overrides.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import json
    import re
    from datetime import date

    from src.notes.acc_activity import AccActivityCache
    from src.overlay import notes_display

    monkeypatch.setattr(notes_display, "date", MagicMock(wraps=date))
    notes_display.date.today.return_value = date(2026, 12, 3)
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path))
    controller, overlay, store = _controller(tmp_path, notes=["Check stars"])
    repo = str(tmp_path / "programming_prompts")
    project = store.add_project("Programming prompts", (10, 20, 30))
    store.set_project_path(project.id, repo)
    store.set_project_at(0, project.id)
    activity = {
        "stars": {"2026-12-01": 2},
        "minus_stars": {"2026-11-24": 1, "2026-12-01": 3, "2026-12-04": 99},
    }
    snapshot = {"daily": activity, "projects": {repo: activity}}
    (tmp_path / "daily_activity.json").write_text(json.dumps(snapshot))
    controller._project_commit_days_cache = AccActivityCache(
        tmp_path, thread_factory=lambda read: read(),
    )
    controller._project_commit_days_cache.prime()

    controller.open_for_trigger(ecodes.KEY_DOWN)
    footer = overlay.last_update()
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"
    project_menu = overlay.last_update()

    for view, payload in (("Notes footer", footer), ("Projects menu", project_menu)):
        rendered = notes_display.format_notes_overlay_text(payload, 200)
        plain, markup = notes_display.notes_overlay_markup(rendered)
        tuesday = next(line for line in plain.splitlines() if "Tue" in line)
        assert "★1" in tuesday and re.search(r"★3 +★2", tuesday), (view, tuesday)
        assert '<span foreground="#ff6b6b">★1</span>' in markup, view
        assert '<span foreground="#ff6b6b">★3</span>' in markup, view
        assert '<span foreground="#f6cf53">★2</span>' in markup, view
        assert "-★" not in plain and "★99" not in plain, view
        assert all(len(line) <= 200 for line in plain.splitlines()), view
    print(None)


def test_project_github_activity_log_shows_timestamped_actor_and_returns(tmp_path):
    """P then L opens the persisted cross-project star/fork activity log."""
    from src.hotkey.notes_keymap import PROJECT_ACTIVITY_LOG_KEYCODE
    from src.notes.notes_store import GithubActivityEntry

    controller, overlay, store = _controller(tmp_path, notes=["task"])
    store.append_github_activity(
        [
            GithubActivityEntry(
                kind="starred",
                repository="owner/repository",
                username="alice",
                occurred_at="2026-09-18T10:00:00Z",
                detected_at="2026-09-18T10:01:00Z",
            ),
            GithubActivityEntry(
                kind="unstarred",
                repository="owner/repository",
                username="bob",
                occurred_at="2026-09-18T11:00:00Z",
                detected_at="2026-09-18T11:00:00Z",
            )
        ]
    )
    controller.queue_github_activity_poll_complete(store.read_github_activity())
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    controller.handle(_event(PROJECT_ACTIVITY_LOG_KEYCODE), shift_down=set())

    assert controller.mode == "github_activity"
    rendered = overlay.last_update()
    assert "GitHub activity" in rendered
    assert "2026-09-18" in rendered
    assert "★ @alice starred owner/repository" in rendered
    assert "-★ @bob REDSTAR owner/repository" in rendered

    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert controller.mode == "project"


def test_project_github_activity_log_sorts_backfill_by_event_time(tmp_path):
    """Historical imports display newest first regardless of import order."""
    from src.hotkey.notes_keymap import PROJECT_ACTIVITY_LOG_KEYCODE
    from src.notes.notes_store import GithubActivityEntry

    controller, overlay, store = _controller(tmp_path, notes=[])
    entries = [
        GithubActivityEntry("starred", "owner/repo", "newer", "2026-02-01T00:00:00Z", "now"),
        GithubActivityEntry("starred", "owner/repo", "older", "2025-01-01T00:00:00Z", "now"),
    ]
    controller.queue_github_activity_poll_complete(entries)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(PROJECT_ACTIVITY_LOG_KEYCODE), shift_down=set())

    rendered = overlay.last_update()
    assert rendered.index("@newer") < rendered.index("@older")


def test_empty_notes_list_can_open_and_hold_github_activity_log(tmp_path):
    """P then L remains usable when no note is visible in the browse list."""
    from src.hotkey.notes_keymap import PROJECT_ACTIVITY_LOG_KEYCODE

    controller, overlay, _store = _controller(tmp_path, notes=[])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.active
    assert controller.mode == "project"

    controller.handle(_event(PROJECT_ACTIVITY_LOG_KEYCODE), shift_down=set())
    assert controller.active
    assert controller.mode == "github_activity"
    assert "GitHub activity" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "github_activity"
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert controller.mode == "project"


def test_github_activity_log_refreshes_after_background_poll(tmp_path):
    """Entering the log queues a scan and repaints when its result is ready."""
    from src.hotkey.notes_keymap import PROJECT_ACTIVITY_LOG_KEYCODE
    from src.notes.notes_store import GithubActivityEntry

    controller, overlay, store = _controller(tmp_path, notes=[])
    requested = []
    wakeups = []
    controller.set_github_activity_refresh(lambda: requested.append(True))
    controller.set_external_edit_wakeup(lambda: wakeups.append(True))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(PROJECT_ACTIVITY_LOG_KEYCODE), shift_down=set())

    assert requested == [True]
    assert "checking GitHub" in overlay.last_update()

    store.append_github_activity([
        GithubActivityEntry(
            kind="starred",
            repository="mikaeltorni/programming_prompts",
            username="mikaeltorni",
            occurred_at="2026-09-20T20:00:00Z",
            detected_at="2026-09-20T20:01:00Z",
        )
    ])
    controller.queue_github_activity_poll_complete(store.read_github_activity())
    assert wakeups == [True]
    controller.drain_github_activity_poll_complete()

    assert "★ @mikaeltorni starred mikaeltorni/programming_prompts" in overlay.last_update()
    assert "checking GitHub" not in overlay.last_update()


def test_github_activity_log_never_reads_notes_store_on_input_thread(tmp_path):
    """Opening and repainting the log must not block grabbed device input."""
    from src.hotkey.notes_keymap import PROJECT_ACTIVITY_LOG_KEYCODE
    from src.notes.notes_store import GithubActivityEntry

    controller, overlay, store = _controller(tmp_path, notes=[])
    entry = GithubActivityEntry(
        kind="starred", repository="owner/repo", username="alice",
        occurred_at="2026-09-18T10:00:00Z", detected_at="2026-09-18T10:01:00Z",
    )
    controller.queue_github_activity_poll_complete([entry])
    store.read_github_activity = lambda: (_ for _ in ()).throw(
        AssertionError("notes I/O on input thread")
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(PROJECT_ACTIVITY_LOG_KEYCODE), shift_down=set())
    controller.drain_github_activity_poll_complete()

    assert "★ @alice starred owner/repo" in overlay.last_update()


@pytest.fixture
def session_placement(monkeypatch):
    """Capture workspace placement for nonvisual session reopen tests.

    Parameters: monkeypatch - dependency fixture.
    Returns: captured placement calls, each targeting default workspace six.
    """
    print(f"monkeypatch={monkeypatch}")
    calls = []
    monkeypatch.setattr("src.hotkey.notes_mode_agent_launch.switch_to_workspace", lambda workspace, **kwargs: calls.append(("switch", workspace)) or True)
    monkeypatch.setattr("src.hotkey.notes_mode_agent_launch.move_window_to_workspace", lambda window, workspace, **kwargs: calls.append((window, workspace)) or True)
    print(calls)
    yield calls
    assert all(workspace == 6 for window, workspace in calls)
    print(None)


def test_history_merge_key_is_reexported_and_scoped_to_history():
    """Publish F3's history meaning while retaining the recurring-tab binding.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey.notes_mode import PROMPT_HISTORY_MERGE_KEYCODE
    from src.hotkey.notes_keymap import RECURRING_TAB_KEYCODE
    assert PROMPT_HISTORY_MERGE_KEYCODE == ecodes.KEY_F3
    assert RECURRING_TAB_KEYCODE == ecodes.KEY_F3
    assert any(entry.keys == "F3 (history)" and "merge" in entry.action
               for section in HELP_SECTIONS for entry in section.entries)
    print(None)


def _autopush_footer_controller(tmp_path, monkeypatch, auto_push, auto_commit=True):
    """Build a notes overlay with isolated Git settings and deterministic counts.

    Parameters: tmp_path - scratch root; monkeypatch - patch fixture;
        auto_push - configured flag; auto_commit - configured commit gate.
    Returns: controller, overlay, settings path.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}, auto_push={auto_push}, auto_commit={auto_commit}")
    from src.notes.git_sync import NotesGitConfig, NotesGitSync
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    config = tmp_path / "notes-git.conf"
    config.write_text(f"mode=git\nrepo_dir={repo}\nrepo_slug=test/notes\nauto_commit={str(auto_commit).lower()}\nauto_push={str(auto_push).lower()}\n")
    monkeypatch.setattr("src.hotkey.notes_mode_rendering.format_relative_age", lambda elapsed: "0s")
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    store.sync = NotesGitSync(NotesGitConfig.load(config), logger=MagicMock())
    monkeypatch.setattr(controller, "_project_completion_rows", lambda: [(1, "alpha", "aabbcc", 40, 4, 10, 5)])
    monkeypatch.setattr(controller, "_completion_max_line_chars", lambda: 240)
    monkeypatch.setattr(controller, "_commit_graph_payload_line", lambda: "")
    monkeypatch.setattr(controller, "_local_unpushed_commit_total", lambda: 5)
    monkeypatch.setattr(controller, "_public_unpushed_total", lambda: 2)
    monkeypatch.setattr(controller, "_off_main_commit_total", lambda: 3)
    result = controller, overlay, config
    print(result)
    return result


@pytest.mark.parametrize("auto_push,auto_commit,disabled", [(False, True, True), (True, True, False), (True, False, True)])
def test_browse_footer_shows_only_effectively_disabled_autopush(tmp_path, monkeypatch, auto_push, auto_commit, disabled):
    """Render the disabled indicator using the effective notes sync configuration.

    Parameters: tmp_path - scratch root; monkeypatch - patch fixture;
        auto_push - push flag; auto_commit - commit gate; disabled - expected badge.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}, auto_push={auto_push}, auto_commit={auto_commit}, disabled={disabled}")
    controller, overlay, config = _autopush_footer_controller(tmp_path, monkeypatch, auto_push, auto_commit)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = format_notes_overlay_text(overlay.last_update(), wrap_char_count=240)
    assert ("AUTO-PUSH OFF" in text) is disabled
    assert "unpushed 3 | 2" in text
    assert "off main" not in text.lower()
    controller.active = False
    print(None)


def test_autopush_toggle_repaints_open_browse_without_moving_rows(tmp_path, monkeypatch):
    """Adopt both live setting transitions without editing notes or status positions.

    Parameters: tmp_path - scratch root; monkeypatch - patch fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")
    import time
    from src.notes.git_sync import write_notes_auto_push
    controller, overlay, config = _autopush_footer_controller(tmp_path, monkeypatch, True)
    original_notes = controller.store.path.read_bytes()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    before = notes_overlay_markup(format_notes_overlay_text(overlay.last_update(), wrap_char_count=240))[0].splitlines()
    for enabled in (False, True, False, True):
        write_notes_auto_push(enabled, config)
        deadline = time.monotonic() + 3
        while ("AUTO-PUSH OFF" in format_notes_overlay_text(overlay.last_update(), wrap_char_count=240)) is enabled and time.monotonic() < deadline:
            time.sleep(0.01)
        after = notes_overlay_markup(format_notes_overlay_text(overlay.last_update(), wrap_char_count=240))[0].splitlines()
        assert ("AUTO-PUSH OFF" in "\n".join(after)) is (not enabled)
        assert len(after) == len(before)
        for original, current in zip(before, after):
            if "unpushed" in original:
                assert original.index("unpushed") == current.index("unpushed")
                assert original.index("TOTAL") == current.index("TOTAL")
            else:
                assert current == original
        assert controller.store.path.read_bytes() == original_notes
    controller.active = False
    print(None)


def test_autopush_setting_io_does_not_block_browse_input(tmp_path, monkeypatch):
    """Return from browse open and input while the configuration reader is stalled.

    Parameters: tmp_path - scratch root; monkeypatch - patch fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")
    import threading
    import time
    controller, overlay, config = _autopush_footer_controller(tmp_path, monkeypatch, False)
    entered = threading.Event()
    release = threading.Event()

    def blocked_read():
        """Hold the simulated config read on its worker until released.

        Parameters: none.
        Returns: False.
        """
        print("parameters=none")
        entered.set()
        release.wait(3)
        print(False)
        return False

    monkeypatch.setattr(controller.store.sync, "_live_auto_push", blocked_read)
    try:
        started = time.monotonic()
        controller.open_for_trigger(ecodes.KEY_DOWN)
        assert time.monotonic() - started < 0.5
        assert entered.wait(1)
        started = time.monotonic()
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
        assert time.monotonic() - started < 0.5
    finally:
        controller.active = False
        release.set()
    print(None)


def test_agent_preset_add_inserts_after_selected_slot(tmp_path):
    """Insert a new preset after the selected preset through the menu.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    first = store.add_agent_preset("ca", "gpt-6-astra", "high")
    last = store.add_agent_preset("ga", "grok-4.5", None)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    controller.handle(_event(ecodes.KEY_5), shift_down=set())
    presets = store.read_agent_presets()
    assert [item.id for item in presets][::2] == [first.id, last.id]
    assert presets[1].harness == "oa"
    print(None)


def test_agent_preset_menu_displays_provider_branding(tmp_path):
    """Display the existing provider glyphs and colors in both preset menus.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    store.add_agent_preset("ca", "gpt-6-astra", "high")
    store.add_agent_preset("cca", "fable", "low")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    for picking in (False, True):
        if picking:
            controller.enter_compose()
            controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
        text = overlay.last_update()
        assert "\ue00910a37f✾" in text
        assert "\ue009d97757✳" in text
        assert "\ue00910a37f1 ca · gpt-6-astra · high" in text
        assert "\ue009d977572 cca · fable · low" in text
    print(None)


def test_acc_session_binding_hotkey_opens_picker(tmp_path, monkeypatch):
    """Open session binding for the selected note from the public key handler.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {"entries": []})
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [])
    controller, overlay, _store = _controller(tmp_path, notes=["dependent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(
        _event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True
    )
    assert decision == (False, None, None)
    assert controller.mode == "acc_session_binding"
    assert "session" in overlay.last_update().lower()
    print(None)


def test_acc_session_binding_selects_and_persists_exact_session(tmp_path, monkeypatch):
    """Bind the highlighted note to the chosen live ACC session.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {
        "entries": [
            {"tmux_name": "acc-first", "kind": "codex", "phase": "RUNNING"},
            {"tmux_name": "acc-second", "kind": "claude", "phase": "RUNNING"},
        ]
    })
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [
        {"id": "session-1", "tmux_name": "acc-first", "summary": "First agent"},
        {"id": "session-2", "tmux_name": "acc-second", "summary": "Second agent"},
        {"id": "session-old", "tmux_name": "acc-old", "summary": "Old agent"},
    ])
    controller, overlay, store = _controller(tmp_path, notes=["dependent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert "First agent" in overlay.last_update()
    assert "Second agent" in overlay.last_update()
    assert "Old agent" not in overlay.last_update()
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    note = store.read_entries_sorted()[0]
    assert note.watched_acc_session_id == "session-2"
    assert note.watched_acc_tmux_name == "acc-second"
    assert note.watched_acc_session_name == "Second agent"
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert "✓ Second agent" in overlay.last_update()
    print(None)


def test_acc_session_binding_cancel_does_not_change_note(tmp_path, monkeypatch):
    """Cancel the session picker without changing the selected note.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {"entries": []})
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [])
    controller, _overlay, store = _controller(tmp_path, notes=["dependent task"])
    before = store.read_entries_sorted()[0]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0] == before
    print(None)


def test_acc_session_binding_workers_do_not_block_input(tmp_path, monkeypatch):
    """Keep input responsive while ACC discovery or note saving is pending.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    pending = []
    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-a", "phase": "RUNNING"}]
    })
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [
        {"id": "a", "tmux_name": "acc-a", "summary": "A"}
    ])
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller._session_open_thread_runner = pending.append
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True) == (False, None, None)
    assert "Loading" in overlay.last_update()
    assert len(pending) == 1
    assert controller.handle(_event(ecodes.KEY_DOWN), shift_down=set()) == (False, None, None)
    pending.pop(0)()
    assert "A" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    assert len(pending) == 1
    assert not store.read_entries_sorted()[0].watched_acc_tmux_name
    assert controller.handle(_event(ecodes.KEY_DOWN), shift_down=set()) == (False, None, None)
    pending.pop(0)()
    assert store.read_entries_sorted()[0].watched_acc_tmux_name == "acc-a"
    print(None)


def test_acc_binding_preserves_unknown_shared_document_fields(tmp_path, monkeypatch):
    """Keep newer shared-document fields while saving a session association.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-a", "phase": "RUNNING"}]
    })
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [
        {"id": "a", "tmux_name": "acc-a", "summary": "A"}
    ])
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    document = json.loads(store.path.read_text())
    document["version"] = 9999
    document["future_top_level"] = {"retained": True}
    document["current_notes"][0]["future_note_field"] = {"retained": True}
    store.path.write_text(json.dumps(document))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    after = json.loads(store.path.read_text())
    assert after["version"] == 9999
    assert after["future_top_level"] == {"retained": True}
    assert after["current_notes"][0]["future_note_field"] == {"retained": True}
    assert after["current_notes"][0]["watched_acc_session_id"] == "a"
    print(None)


def test_acc_binding_lists_unregistered_session_by_tracker_key(tmp_path, monkeypatch):
    """Allow an ACC taskbar session without a tmux registry entry to be bound.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {
        "entries": [{"key": "tracker-42", "kind": "codex", "task_description": "Direct agent"}]
    })
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [])
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert "Direct agent" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    note = store.read_entries_sorted()[0]
    assert note.watched_acc_key == "tracker-42"
    assert note.watched_acc_tmux_name == ""
    print(None)


def test_acc_session_picker_restores_after_help_and_forwards_release(tmp_path, monkeypatch):
    """Restore the session picker after help and preserve forwarded key releases.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    pending = []
    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-a", "kind": "codex"}]
    })
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [
        {"id": "a", "tmux_name": "acc-a", "summary": "Agent A"}
    ])
    controller, overlay, _store = _controller(tmp_path, notes=["task"])
    controller._session_open_thread_runner = pending.append
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    forward = MagicMock(return_value=(True, None, None))
    released = _event(ecodes.KEY_RIGHTALT, 0)
    assert controller.handle(released, shift_down=set(), forwarded_down={ecodes.KEY_RIGHTALT}, forward=forward) == (True, None, None)
    forward.assert_called_once_with(released)
    controller.handle(_event(ecodes.KEY_F1), shift_down=set())
    assert controller.mode == "help"
    pending.pop(0)()
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "acc_session_binding"
    assert "Agent A" in overlay.last_update()
    print(None)


def test_acc_binding_canceled_before_discovery_does_not_reopen(tmp_path, monkeypatch):
    """Ignore an ACC discovery result after its picker has been canceled.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    pending = []
    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-a", "kind": "codex"}]
    })
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [
        {"id": "a", "tmux_name": "acc-a", "summary": "Agent A"}
    ])
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller._session_open_thread_runner = pending.append
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    before = overlay.last_update()
    pending.pop(0)()
    assert controller.mode == "view"
    assert overlay.last_update() == before
    assert not store.read_entries_sorted()[0].watched_acc_tmux_name
    print(None)


def test_acc_binding_uses_the_taskbar_published_sessions(tmp_path, monkeypatch):
    """Choose the session name and identity actually published to the taskbar.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: {
        "providers": [{"kind": "codex", "agents": [
            {"session_id": "session-7", "tmux_name": "acc-seven", "key": "run-7", "title": "Taskbar title"}
        ]}]
    })
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert "Taskbar title" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    note = store.read_entries_sorted()[0]
    assert (note.watched_acc_session_id, note.watched_acc_tmux_name, note.watched_acc_key, note.watched_acc_session_name) == (
        "session-7", "acc-seven", "run-7", "Taskbar title"
    )
    print(None)


def test_acc_binding_chord_preserves_plain_blocked_action(tmp_path):
    """Keep plain B assigned to the existing blocked-list action.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.handle(_event(ecodes.KEY_B), shift_down=set()) == (False, None, None)
    assert not store.read_entries_sorted()
    assert controller.blocked_store.read_newest_first() == ["task"]
    print(None)


def test_acc_binding_most_recent_choice_wins_when_workers_finish_out_of_order(tmp_path, monkeypatch):
    """Keep the last selection if delayed background saves run out of order.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: {
        "providers": [{"agents": [
            {"session_id": "a", "tmux_name": "acc-a", "title": "A"},
            {"session_id": "b", "tmux_name": "acc-b", "title": "B"},
        ]}]
    })
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    pending = []
    controller._session_open_thread_runner = pending.append
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    pending.pop(0)()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    first_save = pending.pop(0)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    pending.pop(0)()
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    pending.pop(0)()
    first_save()
    assert store.read_entries_sorted()[0].watched_acc_session_id == "b"
    print(None)


def test_acc_binding_chord_does_not_interrupt_delete_confirmation(tmp_path):
    """Leave an existing delete confirmation in control of the browse overlay.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DELETE), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller._pending_delete is not None
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert controller.mode != "acc_session_binding"
    assert controller._pending_delete is not None
    assert store.read_newest_first() == ["task"]
    print(None)


@pytest.mark.parametrize("registered", [True, False])
def test_note_send_ignores_removed_project_codex_account(tmp_path, monkeypatch, registered):
    """Launch an AFK task with an existing account, preserving its saved project.

    Parameters: tmp_path - isolated notes root; monkeypatch - environment overrides; registered - whether the saved login still exists.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}, registered={registered}")
    state = tmp_path / "acc-state"
    state.mkdir()
    (state / "codex-instances.json").write_text(json.dumps({
        "selected": 1,
        "instances": [{"id": 1}, *([{"id": 3}] if registered else [])],
    }))
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(state))
    controller, _overlay, store, launcher, root = _repo_controller(tmp_path, notes=["Create an afk indicator"])
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_codex_instance(project.id, 3)
    store.update_text_and_metadata_at(
        0, "Create an afk indicator", deadline=None, notify=True, priority=None,
        agent_harness="ca", agent_model="gpt-6.1-terra", agent_effort="high",
    )
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    launcher.assert_called_once()
    argv, cwd, launch_env = launcher.call_args.args
    assert argv[:3] == ["ca", "-gpt-6.1-terra", "-h"]
    assert argv[-1].startswith("Create an afk indicator\n\nSession startup:")
    assert cwd == str(root / "web")
    assert launch_env.get(ACC_CODEX_INSTANCE_ENV) == ("3" if registered else None)
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert launch_env["PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID"] == entry.id
    assert store.read_projects()[0].agent_codex_instance == 3
    print(None)


def test_footer_counts_primary_branches_in_totals_and_project_badges(tmp_path):
    """Show only primary pending work throughout the footer; preserve detail counts.

    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    repo = tmp_path / "footer-repo"
    repo.mkdir()
    for args in (
        ("init", "-b", "main"),
        ("config", "user.name", "Test"),
        ("config", "user.email", "test@example.invalid"),
        ("commit", "--allow-empty", "-m", "base"),
        ("update-ref", "refs/remotes/origin/main", "HEAD"),
        ("commit", "--allow-empty", "-m", "primary"),
        ("switch", "-c", "side"),
        ("commit", "--allow-empty", "-m", "side"),
    ):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    project = store.add_project("example", (10, 20, 30))
    store.set_project_path(project.id, str(repo))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        controller.overlay.update(controller._render_view())
        text = overlay.last_update()
        if "unpushed 1 | 0" in text and "(1)" in text:
            break
        time.sleep(0.01)
    assert "unpushed 1 | 0" in text
    assert "(1)" in text
    assert "(2)" not in text
    assert controller._project_unpushed_cache.peek(repo) == 2
    print(None)


def test_bound_acc_completion_promotes_alert_above_pinned_notes(tmp_path, monkeypatch):
    """Show a completed bound ACC session above pinned notes in the notes menu.

    Parameters: tmp_path - isolated notes directory; monkeypatch - isolated ACC payload.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding
    from src.notes.acc_completion import AccCompletionPoller, read_note_bindings

    row = {"session_id": "session-7", "tmux_name": "acc-seven", "key": "run-7",
           "title": "Research agent", "phase": "RUNNING", "ready_completed_at": ""}
    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: {
        "providers": [{"kind": "codex", "agents": [row]}]
    })
    controller, overlay, store = _controller(tmp_path, notes=["pinned task", "dependent task"])
    pinned = next(i for i, item in enumerate(store.read_entries_sorted()) if item.text == "pinned task")
    store.toggle_pin_at(pinned)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._entry_at_unified_index(controller.cursor).text != "dependent task":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    poller = AccCompletionPoller(lambda: read_note_bindings([store]),
                                 notes_mode_acc_binding.read_taskbar_payload,
                                 controller.update_acc_completion_alerts)
    poller.poll_once()
    row.update(phase="DONE", ready_completed_at="2026-11-07T19:00:00+00:00")
    poller.poll_once()
    controller.request_agent_monitor_refresh()
    controller.drain_agent_monitor_refresh()
    text = overlay.last_update()
    assert text.index("dependent task") < text.index("pinned task")
    alert = next(line for line in text.splitlines() if "dependent task" in line)
    assert "!" in alert and "Research agent" in alert
    assert DEADLINE_BG_ROW_MARKER in alert
    print(None)


def test_bound_acc_alert_flashes_without_moving_or_editing_note(tmp_path, monkeypatch):
    """Alternate alert row colors while preserving the bound note in its store.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture controlling the animation clock.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    controller, overlay, store = _controller(tmp_path, notes=["dependent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    note = store.read_entries_sorted()[0]
    controller.update_acc_completion_alerts({note.id: ("stamp", "Research agent")})
    monkeypatch.setattr(notes_mode_acc_binding.time, "monotonic", lambda: 0.0)
    controller.drain_agent_monitor_refresh()
    first = next(line for line in overlay.last_update().splitlines() if "dependent task" in line)
    monkeypatch.setattr(notes_mode_acc_binding.time, "monotonic", lambda: 0.6)
    controller.update_acc_completion_alerts({note.id: ("stamp", "Research agent")})
    controller.drain_agent_monitor_refresh()
    second = next(line for line in overlay.last_update().splitlines() if "dependent task" in line)
    assert first != second
    assert DEADLINE_BG_ROW_MARKER in first and DEADLINE_BG_ROW_MARKER in second
    assert store.read_entries_sorted()[0] == note
    print(None)


def test_acc_alert_navigation_follows_promoted_display_order(tmp_path):
    """Navigate from a promoted alert to the pinned row immediately below it.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store = _controller(tmp_path, notes=["other task", "pinned task", "dependent task"])
    pinned = next(i for i, item in enumerate(store.read_entries_sorted()) if item.text == "pinned task")
    store.toggle_pin_at(pinned)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    target = next(entry for entry in store.read_entries_sorted() if entry.text == "dependent task")
    controller.update_acc_completion_alerts({target.id: ("stamp", "Agent")})
    controller.drain_agent_monitor_refresh()
    controller._focus_note_id(target.id)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller._entry_at_unified_index(controller.cursor).text == "pinned task"
    print(None)


def test_acc_completion_monitor_does_not_block_keyboard_while_reader_waits(tmp_path):
    """Keep navigation and forwarded releases working while polling is blocked.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    import threading
    from src.notes.acc_completion import AccCompletionPoller

    started = threading.Event()
    release = threading.Event()
    def read_bindings():
        """Wait for the test to release the simulated slow notes reader.

        Parameters: none.
        Returns: an empty binding map.
        """
        print("parameters=none")
        started.set()
        release.wait(2)
        result = {}
        print(result)
        return result
    controller, _overlay, _store = _controller(tmp_path, notes=["one", "two"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    poller = AccCompletionPoller(read_bindings, lambda: {}, controller.update_acc_completion_alerts)
    poller.start()
    try:
        assert started.wait(2)
        before = controller.cursor
        assert controller.handle(_event(ecodes.KEY_DOWN), shift_down=set()) == (False, None, None)
        assert controller.cursor != before
        forward = MagicMock(return_value=(True, None, None))
        event = _event(ecodes.KEY_RIGHTALT, 0)
        assert controller.handle(event, shift_down=set(), forwarded_down={ecodes.KEY_RIGHTALT}, forward=forward) == (True, None, None)
        forward.assert_called_once_with(event)
    finally:
        release.set()
        poller.stop()
    print(None)


def test_escape_acknowledges_selected_acc_alert_without_editing_note(tmp_path):
    """Dismiss a selected completion alert while leaving the note and menu intact.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, store = _controller(tmp_path, notes=["dependent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    note = store.read_entries_sorted()[0]
    acknowledged = []
    controller.set_acc_completion_poller(SimpleNamespace(acknowledge=acknowledged.append))
    controller.update_acc_completion_alerts({note.id: ("stamp", "Agent")})
    controller.drain_agent_monitor_refresh()
    assert controller.handle(_event(ecodes.KEY_ESC), shift_down=set()) == (False, None, None)
    assert acknowledged == [note.id]
    assert controller.active and controller.mode == "view"
    assert store.read_entries_sorted()[0] == note
    print(None)


def test_escape_in_confirmation_does_not_acknowledge_acc_alert(tmp_path):
    """Let a pending delete confirmation consume Escape before an alert can.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    note = store.read_entries_sorted()[0]
    acknowledged = []
    controller.set_acc_completion_poller(SimpleNamespace(acknowledge=acknowledged.append))
    controller.update_acc_completion_alerts({note.id: ("stamp", "Agent")})
    controller.handle(_event(ecodes.KEY_DELETE), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller._pending_delete is not None
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._pending_delete is None
    assert acknowledged == []
    assert store.read_entries_sorted()[0] == note
    print(None)


def test_acc_alert_does_not_duplicate_when_flash_changes_mid_render(tmp_path, monkeypatch):
    """Render one promoted alert even if its flash phase changes mid-frame.

    Parameters: tmp_path - isolated notes directory; monkeypatch - controlled animation clock.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    controller, _overlay, store = _controller(tmp_path, notes=["pinned task", "dependent task"])
    pinned = next(i for i, entry in enumerate(store.read_entries_sorted()) if entry.text == "pinned task")
    store.toggle_pin_at(pinned)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    target = next(entry for entry in store.read_entries_sorted() if entry.text == "dependent task")
    controller.update_acc_completion_alerts({target.id: ("stamp", "Agent")})
    ticks = iter([0.0, 0.6])
    monkeypatch.setattr(notes_mode_acc_binding, "time", SimpleNamespace(monotonic=lambda: next(ticks, 0.6)))
    rendered = controller._render_active_view()
    assert rendered.count("dependent task") == 1
    assert rendered.index("dependent task") < rendered.index("pinned task")
    print(None)


def test_bound_session_stays_visible_on_note_before_completion(tmp_path):
    """Show the saved session and a readable marker for bound active notes.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, store = _controller(tmp_path, notes=["bound task", "ordinary task"])
    entry = next(item for item in store.read_entries_sorted() if item.text == "bound task")
    store.set_watched_acc_session_by_id(entry.id, "session-7", "acc-seven", "Research agent", "run-7")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    raw = overlay.last_update()
    bound = next(line for line in raw.splitlines() if "bound task" in line)
    ordinary = next(line for line in raw.splitlines() if "ordinary task" in line)
    assert DEADLINE_BG_ROW_MARKER in bound
    assert "Research agent" in bound
    assert "Research agent" not in ordinary
    shown = format_notes_overlay_text(raw, 80)
    plain, markup = notes_overlay_markup(shown)
    bound = next(line for line in plain.splitlines() if "bound task" in line)
    assert bound.rstrip().endswith("Research agent")
    assert 'background="#3e203d"' in markup
    print(None)


def test_binding_a_session_refreshes_the_visible_note_without_a_keypress(tmp_path, monkeypatch):
    """Refresh the selected row after the background binding is saved.

    Parameters: tmp_path - isolated notes directory; monkeypatch - isolated ACC payload.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: {
        "providers": [{"agents": [{"session_id": "a", "tmux_name": "acc-a", "title": "Research agent"}]}]
    })
    controller, overlay, _store = _controller(tmp_path, notes=["dependent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.drain_agent_monitor_refresh()
    assert "Research agent" in overlay.last_update()
    print(None)


def test_acc_picker_shows_session_model_and_its_linked_note_priority(tmp_path, monkeypatch):
    """Show each ACC session's model and linked task priority in its picker row.

    Parameters: tmp_path - isolated notes directory; monkeypatch - isolated ACC payload.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    controller, overlay, _store = _controller(tmp_path, notes=["dependent task"], in_progress=["source task"])
    source_store = controller.in_progress_store
    source_store.set_priority_at(0, "high")
    source = source_store.read_entries_sorted()[0]
    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: {
        "providers": [{"kind": "codex", "agents": [
            {"session_id": "a", "tmux_name": "acc-a", "title": "Research agent", "note_id": source.id,
             "kind": "codex", "model": "gpt-6.1-terra", "phase": "RUNNING"},
            {"session_id": "b", "tmux_name": "acc-b", "title": "Independent", "kind": "claude", "model": "fable"},
        ]}]
    })
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    lines = overlay.last_update().splitlines()
    linked = next(line for line in lines if "Research agent" in line)
    direct = next(line for line in lines if "Independent" in line)
    assert "gpt-6.1-terra" in linked.lower() and "high" in linked.lower()
    assert "fable" in direct.lower() and "high" not in direct.lower()
    assert linked.startswith(PRIORITY_ROW_MARKERS["high"])
    rendered = format_notes_overlay_text(overlay.last_update(), 160)
    plain, markup = notes_overlay_markup(rendered)
    assert "GPT-6.1-TERRA" in plain and "HIGH" in plain
    assert 'foreground="' in markup
    print(None)


def test_acc_picker_keeps_model_and_priority_visible_before_long_task(tmp_path, monkeypatch):
    """Keep key session details visible when the task title must be truncated.

    Parameters: tmp_path - isolated notes directory; monkeypatch - isolated ACC payload.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    controller, overlay, _store = _controller(tmp_path, notes=["dependent"], in_progress=["source"])
    controller.in_progress_store.set_priority_at(0, "high")
    source = controller.in_progress_store.read_entries_sorted()[0]
    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: {
        "providers": [{"agents": [{"session_id": "a", "tmux_name": "acc-a", "note_id": source.id,
          "title": "A very long task title " * 8, "kind": "codex", "model": "model-x"}]}]
    })
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    shown, _markup = notes_overlay_markup(format_notes_overlay_text(overlay.last_update(), 60))
    assert "HIGH" in shown and "MODEL-X" in shown
    print(None)


def test_acc_picker_uses_linked_note_model_when_taskbar_omits_it(tmp_path, monkeypatch):
    """Show configured model and effort when ACC does not publish a live model.

    Parameters: tmp_path - isolated notes directory; monkeypatch - isolated ACC payload.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    controller, overlay, _store = _controller(tmp_path, notes=["dependent"], in_progress=["source"])
    source_store = controller.in_progress_store
    source_store.update_text_and_metadata_at(0, "source", deadline=None, notify=True,
        priority="medium", agent_harness="ca", agent_model="model-fallback", agent_effort="high")
    source = source_store.read_entries_sorted()[0]
    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: {
        "providers": [{"agents": [{"session_id": "a", "tmux_name": "acc-a", "note_id": source.id,
                                    "title": "Working agent", "kind": "codex"}]}]
    })
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    shown, _markup = notes_overlay_markup(format_notes_overlay_text(overlay.last_update(), 120))
    assert "MODEL-FALLBACK" in shown and "MEDIUM" in shown and "HIGH" in shown
    print(None)


@pytest.mark.parametrize("unavailable", [False, True])
def test_add_cline_low_preset_with_unavailable_project_filter(tmp_path, unavailable):
    """Add Cline low while preserving a filter for a project unavailable here.

    Parameters: tmp_path - isolated notes directory; unavailable - whether filters refer to unavailable resources.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, unavailable={unavailable}")
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    first = store.add_agent_preset("ca", "gpt-6-astra", "high")
    last = store.add_agent_preset("ga", "grok-4.5", None)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    controller.handle(_event(ecodes.KEY_4), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._agent_stage == "effort"
    document = json.loads(store.path.read_text())
    if unavailable:
        document["version"] = 999
        document["future_field"] = {"keep": True}
        document["browse_filters"]["projects"] = ["remote-project"]
        document["browse_filters"]["tags"] = ["remote-tag"]
        document["browse_filters"]["groups"] = ["remote-group"]
        document["browse_filters"]["future"] = ["keep"]
        store.path.write_text(json.dumps(document))
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    presets = store.read_agent_presets()
    assert [p.id for p in presets][::2] == [first.id, last.id]
    assert (presets[1].harness, presets[1].model, presets[1].effort) == ("cla", "cline-pass/glm-5.2", "low")
    saved = json.loads(store.path.read_text())
    assert saved["browse_filters"] == document["browse_filters"]
    if unavailable:
        assert saved["version"] == 999
        assert saved["future_field"] == {"keep": True}
    assert controller.mode == "agent_presets"
    assert "cline-pass/glm-5.2" in overlay.last_update()
    print(None)


def test_malformed_browse_filter_is_rejected_without_changing_presets(tmp_path):
    """Reject malformed filter data while leaving the isolated document unchanged.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    _controller_instance, _overlay, store = _controller(tmp_path, notes=["task"])
    store.add_agent_preset("ca", "gpt-6-astra", "high")
    document = json.loads(store.path.read_text())
    document["browse_filters"]["projects"] = [42]
    store.path.write_text(json.dumps(document))
    before = store.path.read_bytes()
    with pytest.raises(ValueError, match="browse_filters.projects.*string list"):
        store.add_agent_preset("cla", "cline-pass/glm-5.2", "low")
    assert store.path.read_bytes() == before
    print(None)


def test_bound_note_alerts_when_source_task_is_done_and_session_disappears(tmp_path):
    """Promote the dependent when its bound session's source task enters Done.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.notes.acc_completion import AccCompletionPoller, read_note_bindings

    controller, overlay, store = _controller(tmp_path, notes=["pinned", "dependent"], in_progress=["syntax highlighting"])
    source = controller.in_progress_store.read_entries_sorted()[0]
    dependent = next(item for item in store.read_entries_sorted() if item.text == "dependent")
    pinned = next(i for i, item in enumerate(store.read_entries_sorted()) if item.text == "pinned")
    store.toggle_pin_at(pinned)
    store.set_watched_acc_session_by_id(dependent.id, "session-7", "acc-seven", "Syntax highlighting", "turn-7")
    payload = {"providers": [{"agents": [{"session_id": "session-7", "tmux_name": "acc-seven", "phase": "RUNNING"}]}]}
    registry = [{"id": "session-7", "summary": "Syntax highlighting", "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": source.id}}]
    poller = AccCompletionPoller(lambda: read_note_bindings([store]), lambda: payload, controller.update_acc_completion_alerts,
                                 read_done_sessions=lambda: (registry, {item.id for item in controller.done_store.read_entries_sorted()}))
    controller.set_acc_completion_poller(poller)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert poller.poll_once() == {}
    assert controller.in_progress_store.move_by_id(source.id, "done_notes") is not None
    payload["providers"][0]["agents"].clear()
    alerts = poller.poll_once()
    controller.drain_agent_monitor_refresh()
    assert dependent.id in alerts
    text = overlay.last_update()
    assert text.index("dependent") < text.index("pinned")
    line = next(line for line in text.splitlines() if "dependent" in line)
    assert "!" in line and "Syntax highlighting" in line and DEADLINE_BG_ROW_MARKER in line
    assert store.read_entries_sorted()[0].text == "pinned"
    poller.acknowledge(dependent.id)
    assert poller.poll_once() == {}
    print(None)


def test_bound_note_alerts_for_source_already_done_at_startup(tmp_path):
    """Recover an unacknowledged completed source even after an app restart.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.notes.acc_completion import AccCompletionPoller, read_note_bindings

    controller, overlay, store = _controller(tmp_path, notes=["dependent"], done=["syntax highlighting"])
    source = controller.done_store.read_entries_sorted()[0]
    dependent = store.read_entries_sorted()[0]
    store.set_watched_acc_session_by_id(dependent.id, "session-7", "acc-seven", "Syntax highlighting", "turn-7")
    registry = [{"id": "session-7", "summary": "Syntax highlighting", "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": source.id}}]
    poller = AccCompletionPoller(lambda: read_note_bindings([store]), lambda: {"providers": []}, controller.update_acc_completion_alerts,
                                 read_done_sessions=lambda: (registry, {source.id}))
    controller.set_acc_completion_poller(poller)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert dependent.id in poller.poll_once()
    controller.drain_agent_monitor_refresh()
    assert "! Syntax highlighting" in overlay.last_update()
    print(None)



def test_f1_open_returns_while_help_render_is_delayed(tmp_path, monkeypatch):
    """Keep Notes F1 responsive while a background help render is delayed.

    Parameters: tmp_path - isolated notes directory; monkeypatch - worker replacement.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")
    from threading import Event, Thread

    controller, _overlay, _store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    started, release, finished = Event(), Event(), Event()
    workers = []

    def delayed_start(request, results, wakeup):
        """Start a controlled worker that waits until released by the test.

        Parameters: request - render settings; results - result queue; wakeup - completion callback.
        Returns: the started test worker.
        """
        print(f"request={request}, results={results}, wakeup={wakeup}")
        def run():
            """Publish the test page after the test releases the worker.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            started.set()
            release.wait(3)
            results.put({"text": "delayed help", "pages": 1})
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
        """Send F1 and signal that its input handler returned.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        controller.handle(_event(HELP_KEYCODE), shift_down=set())
        returned.set()
        print(None)

    monkeypatch.setattr("src.hotkey.help_worker.start_help_render", delayed_start)
    input_thread = Thread(target=press_f1, daemon=True)
    input_thread.start()
    try:
        assert started.wait(1), "F1 did not start the help render"
        assert returned.wait(0.5), "F1 input waited for the help render"
        assert controller.mode == "help"
    finally:
        release.set()
        input_thread.join(timeout=3)
        for worker in workers:
            worker.join(timeout=3)
    assert finished.wait(1)
    print(None)


@pytest.mark.parametrize("park", [False, True])
def test_delayed_f1_render_cannot_reopen_closed_help(tmp_path, monkeypatch, park):
    """Ignore a late help render after the user closes or parks Notes.

    Parameters: tmp_path - isolated notes directory; monkeypatch - worker replacement; park - whether to park the session.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}, park={park}")
    from threading import Event, Thread

    controller, overlay, _store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    started, release, finished = Event(), Event(), Event()
    workers = []

    def delayed_start(request, results, wakeup):
        """Start a test worker whose result is delivered only after release.

        Parameters: request - render settings; results - result queue; wakeup - completion callback.
        Returns: the started test worker.
        """
        print(f"request={request}, results={results}, wakeup={wakeup}")
        def run():
            """Deliver the deliberately late result.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            started.set()
            release.wait(3)
            results.put({"text": "stale help result", "pages": 1})
            wakeup()
            finished.set()
            print(None)
        worker = Thread(target=run, daemon=True)
        workers.append(worker)
        worker.start()
        print(worker)
        return worker

    monkeypatch.setattr("src.hotkey.help_worker.start_help_render", delayed_start)
    try:
        controller.handle(_event(HELP_KEYCODE), shift_down=set())
        assert started.wait(1), "F1 did not start the help render"
        if park:
            controller.handle(_event(ecodes.KEY_ESC), shift_down=set(), ctrl_down=True)
            assert not controller.active
        else:
            controller.handle(_event(HELP_KEYCODE), shift_down=set())
            assert controller.mode == "view"
    finally:
        release.set()
        for worker in workers:
            worker.join(timeout=3)
    assert finished.wait(1)
    assert "stale help result" not in (overlay.last_update() or "")
    print(None)


def test_model_and_effort_shortcuts_are_discoverable_through_f1(tmp_path):
    """Find the model shortcut in F1 and apply model and effort keys.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    _type(controller, "previous model")
    _wait_help_render(controller)
    text = overlay.last_update()
    assert "Alt+K / Alt+L" in text
    assert "previous" in text and "model" in text
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    _type(controller, "reasoning effort")
    _wait_help_render(controller)
    assert "Alt+, / Alt+." in overlay.last_update()
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "view"
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    note = store.read_entries_sorted()[0]
    assert note.agent_model == "gpt-6-astra"
    assert note.agent_effort == "low"
    print(None)


def test_cx_picker_is_discoverable_through_real_f1_search(tmp_path):
    """Find the CX shortcut in F1 and open the picker after closing help.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller._codex_instance_rows = lambda: [{"id": 1}, {"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    _type(controller, "override")
    _wait_help_render(controller)
    text = overlay.last_update()
    assert "¨ then 1…9 / 0" in text
    assert "Codex account" in text and "override" in text
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "view"
    controller.handle(_event(ecodes.KEY_RIGHTBRACE), shift_down=set())
    assert controller.mode == "codex_instance"
    assert [row["id"] for row in controller._codex_instance_picker["rows"]] == [1, 2]
    assert "Codex account override" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    print(None)


def test_real_f1_worker_renders_and_filters_catalog(tmp_path):
    """Render and search the actual F1 catalog through the isolated worker.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    import time

    controller, overlay, _store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    def wait_for_render():
        """Wait for the current background help request to finish.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        deadline = time.monotonic() + 5
        while controller._async_help_view._running and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not controller._async_help_view._running, "help render did not finish"
        print(None)

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    wait_for_render()
    assert "NOTES HOTKEYS" in overlay.last_update()
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    for code in (ecodes.KEY_A, ecodes.KEY_G, ecodes.KEY_E, ecodes.KEY_N, ecodes.KEY_T):
        controller.handle(_event(code), shift_down=set())
    wait_for_render()
    assert "Search: agent" in overlay.last_update()
    assert controller.mode == "help"
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "view"
    print(None)


def test_parked_f1_restores_through_background_renderer(tmp_path):
    """Reopen a parked help screen and receive a fresh rendered page.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    _wait_help_render(controller)
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set(), ctrl_down=True)
    assert not controller.active
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.mode == "help"
    _wait_help_render(controller)
    assert "NOTES HOTKEYS" in overlay.last_update()
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "view"
    print(None)


@pytest.mark.parametrize(
    ("keycode", "priority"),
    [(ecodes.KEY_H, "high"), (ecodes.KEY_M, "medium"), (ecodes.KEY_L, "low")],
)
def test_documented_ctrl_priority_chords_change_selected_note(tmp_path, keycode, priority):
    """Verify each documented Ctrl priority chord through the Notes controller.

    Parameters: tmp_path - isolated notes directory; keycode - pressed evdev key; priority - expected priority.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, keycode={keycode}, priority={priority}")
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(keycode), shift_down=set(), ctrl_down=True)
    assert store.read_entries_sorted()[0].priority == priority
    _assert_help_documents("Ctrl+H / M / L (list)", "high / medium / low priority")
    print(None)


@pytest.mark.parametrize("mode", ["event", "deadline", "notify_before", "schedule"])
@pytest.mark.parametrize("keycode", [ecodes.KEY_BACKSPACE, ecodes.KEY_KPENTER])
def test_legacy_time_editor_alternate_close_keys(tmp_path, mode, keycode):
    """Close each legacy time editor using either alternate close key.

    Parameters: tmp_path - isolated notes directory; mode - editor mode; keycode - key to press.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, mode={mode}, keycode={keycode}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.mode = mode
    controller._date_editor_popup = None
    controller.handle(_event(keycode), shift_down=set())
    assert controller.mode == "view", (mode, keycode)
    print(None)


@pytest.mark.parametrize("field", ["phrase", "owner"])
def test_phrase_and_owner_route_shared_editing_keys(tmp_path, field):
    """Apply word and line deletion through each field's input route.

    Parameters: tmp_path - isolated notes directory; field - editor to exercise.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, field={field}")
    if field == "phrase":
        controller, _, _ = _open_event_popup(tmp_path)
        controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
        editor = controller._date_phrase_editor
    else:
        controller, _, _ = _controller(tmp_path, notes=["isolated task"])
        controller.open_for_trigger(ecodes.KEY_DOWN)
        controller.mode = "clone_owner"
        editor = controller._clone_owner_editor
    editor.reset("one two")
    controller.handle(_event(ecodes.KEY_W), shift_down=set(), ctrl_down=True)
    assert editor.buffer == "one ", field
    controller.handle(_event(ecodes.KEY_A), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_K), shift_down=set(), ctrl_down=True)
    assert editor.buffer == "", field
    print(None)


@pytest.mark.parametrize("field", ["phrase", "owner"])
@pytest.mark.parametrize(
    ("keycode", "ctrl", "start", "expected_text", "expected_cursor"),
    [
        (ecodes.KEY_LEFT, False, 4, "one two", 3),
        (ecodes.KEY_RIGHT, False, 4, "one two", 5),
        (ecodes.KEY_HOME, False, 4, "one two", 0),
        (ecodes.KEY_END, False, 4, "one two", 7),
        (ecodes.KEY_BACKSPACE, False, 4, "onetwo", 3),
        (ecodes.KEY_DELETE, False, 4, "one wo", 4),
        (ecodes.KEY_RIGHT, True, 0, "one two", 3),
        (ecodes.KEY_BACKSPACE, True, 7, "one ", 4),
        (ecodes.KEY_DELETE, True, 0, " two", 0),
        (ecodes.KEY_A, True, 4, "one two", 0),
        (ecodes.KEY_E, True, 4, "one two", 7),
        (ecodes.KEY_B, True, 4, "one two", 3),
        (ecodes.KEY_U, True, 4, "two", 0),
        (ecodes.KEY_K, True, 4, "one ", 4),
        (ecodes.KEY_W, True, 7, "one ", 4),
        (ecodes.KEY_D, True, 4, "one wo", 4),
        (ecodes.KEY_H, True, 4, "onetwo", 3),
    ],
)
def test_phrase_and_owner_documented_editing_keys(tmp_path, field, keycode, ctrl, start, expected_text, expected_cursor):
    """Apply each documented editing key through the real controller route.

    Parameters: tmp_path - isolated notes directory; field - editor; keycode - input key; ctrl - modifier state; start - initial cursor; expected_text - resulting text; expected_cursor - resulting cursor.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, field={field}, keycode={keycode}, ctrl={ctrl}, start={start}, expected_text={expected_text}, expected_cursor={expected_cursor}")
    if field == "phrase":
        controller, _, _ = _open_event_popup(tmp_path)
        controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
        editor = controller._date_phrase_editor
    else:
        controller, _, _ = _controller(tmp_path, notes=["isolated task"])
        controller.open_for_trigger(ecodes.KEY_DOWN)
        controller.mode = "clone_owner"
        editor = controller._clone_owner_editor
    editor.reset("one two")
    editor.cursor = start
    controller.handle(_event(keycode), shift_down=set(), ctrl_down=ctrl)
    assert (editor.buffer, editor.cursor) == (expected_text, expected_cursor), (field, keycode, ctrl)
    print(None)


@pytest.mark.parametrize(("keycode", "start", "expected"), [(ecodes.KEY_LEFT, 7, 4), (ecodes.KEY_F, 4, 5)])
def test_date_phrase_extra_cursor_keys(tmp_path, keycode, start, expected):
    """Route the date phrase's additional Ctrl cursor shortcuts.

    Parameters: tmp_path - isolated notes directory; keycode - input key; start - initial cursor; expected - resulting cursor.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, keycode={keycode}, start={start}, expected={expected}")
    controller, _, _ = _open_event_popup(tmp_path)
    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    controller._date_phrase_editor.reset("one two")
    controller._date_phrase_editor.cursor = start
    controller.handle(_event(keycode), shift_down=set(), ctrl_down=True)
    assert controller._date_phrase_editor.cursor == expected, keycode
    print(None)


@pytest.mark.parametrize("field", ["group", "tag", "project", "project_label"])
def test_name_editors_route_word_shortcuts(tmp_path, field):
    """Route word movement and deletion while editing names or labels.

    Parameters: tmp_path - isolated notes directory; field - editor being exercised.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, field={field}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    if field == "group":
        controller.mode = "group_config"
        editor = controller._group_name_editor
    elif field == "tag":
        controller.mode = "tag_config"
        controller._tag_field = 0
        editor = controller._tag_name_editor
    else:
        controller.mode = "project_config"
        controller._project_field = 1 if field == "project_label" else 0
        editor = controller._project_label_editor if field == "project_label" else controller._project_name_editor
    editor.reset("one two")
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set(), ctrl_down=True)
    assert editor.cursor == 4, field
    controller.handle(_event(ecodes.KEY_W), shift_down=set(), ctrl_down=True)
    assert editor.buffer == "two", field
    print(None)


@pytest.mark.parametrize("field", ["group", "tag", "project", "project_label"])
@pytest.mark.parametrize(
    ("keycode", "ctrl", "start", "expected_text", "expected_cursor"),
    [
        (ecodes.KEY_RIGHT, False, 4, "one two", 5),
        (ecodes.KEY_HOME, False, 4, "one two", 0),
        (ecodes.KEY_END, False, 4, "one two", 7),
        (ecodes.KEY_BACKSPACE, False, 4, "onetwo", 3),
        (ecodes.KEY_DELETE, False, 4, "one wo", 4),
        (ecodes.KEY_LEFT, True, 7, "one two", 4),
        (ecodes.KEY_RIGHT, True, 0, "one two", 3),
        (ecodes.KEY_BACKSPACE, True, 7, "one ", 4),
        (ecodes.KEY_DELETE, True, 0, " two", 0),
        (ecodes.KEY_A, True, 4, "one two", 0),
        (ecodes.KEY_E, True, 4, "one two", 7),
        (ecodes.KEY_B, True, 4, "one two", 3),
        (ecodes.KEY_U, True, 4, "two", 0),
        (ecodes.KEY_K, True, 4, "one ", 4),
        (ecodes.KEY_W, True, 7, "one ", 4),
        (ecodes.KEY_D, True, 4, "one wo", 4),
        (ecodes.KEY_H, True, 4, "onetwo", 3),
    ],
)
def test_name_editors_documented_keys(tmp_path, field, keycode, ctrl, start, expected_text, expected_cursor):
    """Route each documented common name-editing key in each field.

    Parameters: tmp_path - isolated notes directory; field - editor; keycode - input key; ctrl - modifier state; start - initial cursor; expected_text - resulting text; expected_cursor - resulting cursor.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, field={field}, keycode={keycode}, ctrl={ctrl}, start={start}, expected_text={expected_text}, expected_cursor={expected_cursor}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    if field == "group":
        controller.mode = "group_config"
        editor = controller._group_name_editor
    elif field == "tag":
        controller.mode = "tag_config"
        controller._tag_field = 0
        editor = controller._tag_name_editor
    else:
        controller.mode = "project_config"
        controller._project_field = 1 if field == "project_label" else 0
        editor = controller._project_label_editor if field == "project_label" else controller._project_name_editor
    editor.reset("one two")
    editor.cursor = start
    controller.handle(_event(keycode), shift_down=set(), ctrl_down=ctrl)
    assert (editor.buffer, editor.cursor) == (expected_text, expected_cursor), (field, keycode, ctrl)
    print(None)


@pytest.mark.parametrize("field", ["group", "tag", "project", "project_label"])
def test_name_editor_plain_left_context(tmp_path, field):
    """Move left in project/tag names and leave the group editor on Left.

    Parameters: tmp_path - isolated notes directory; field - editor being exercised.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, field={field}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    if field == "group":
        controller.mode = "group_config"
        editor = controller._group_name_editor
    elif field == "tag":
        controller.mode = "tag_config"
        controller._tag_field = 0
        editor = controller._tag_name_editor
    else:
        controller.mode = "project_config"
        controller._project_field = 1 if field == "project_label" else 0
        editor = controller._project_label_editor if field == "project_label" else controller._project_name_editor
    editor.reset("one two")
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    if field == "group":
        assert controller.mode == "group"
    else:
        assert editor.cursor == 6, field
    print(None)


@pytest.mark.parametrize("field", ["retry", "dispatch", "goal", "split", "rename"])
def test_prompt_fields_route_shared_editing(tmp_path, field):
    """Route word and line deletion through each prompt's public input.

    Parameters: tmp_path - isolated notes directory; field - prompt being exercised.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, field={field}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    if field == "retry":
        controller.mode = "retry_prompt"
        editor = controller._retry_editor
        controller._render_retry_prompt = MagicMock(return_value="")
    elif field == "dispatch":
        controller.mode = "dispatch_prompt"
        editor = controller._dispatch_prompt_editor
        controller._dispatch_prompt_row_count = MagicMock(return_value=0)
        controller._render_dispatch_prompt = MagicMock(return_value="")
    elif field == "goal":
        controller.mode = "goal_refinement"
        controller._goal_refinement_result = SimpleNamespace(status="questions")
        editor = controller._goal_answer_editor
        controller._render_goal_refinement = MagicMock(return_value="")
    elif field == "split":
        controller.mode = "task_split_prompt"
        editor = controller._task_split_prompt_editor
        controller._refresh_task_split_prompt = MagicMock()
    else:
        controller.mode = "project_rename"
        editor = controller._project_rename_editor
        controller._render_project_rename = MagicMock(return_value="")
    editor.reset("one two")
    if field in ("goal", "split"):
        controller.handle(_event(ecodes.KEY_LEFT), shift_down=set(), ctrl_down=True)
        assert editor.cursor == 4, field
        editor.reset("one two")
    controller.handle(_event(ecodes.KEY_W), shift_down=set(), ctrl_down=True)
    assert editor.buffer == "one ", field
    controller.handle(_event(ecodes.KEY_A), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_K), shift_down=set(), ctrl_down=True)
    assert editor.buffer == "", field
    print(None)


@pytest.mark.parametrize("field", ["retry", "dispatch", "goal", "split", "rename"])
@pytest.mark.parametrize(
    ("keycode", "ctrl", "start", "expected_text", "expected_cursor"),
    [
        (ecodes.KEY_LEFT, False, 4, "one two", 3),
        (ecodes.KEY_RIGHT, False, 4, "one two", 5),
        (ecodes.KEY_HOME, False, 4, "one two", 0),
        (ecodes.KEY_END, False, 4, "one two", 7),
        (ecodes.KEY_BACKSPACE, False, 4, "onetwo", 3),
        (ecodes.KEY_DELETE, False, 4, "one wo", 4),
        (ecodes.KEY_RIGHT, True, 0, "one two", 3),
        (ecodes.KEY_BACKSPACE, True, 7, "one ", 4),
        (ecodes.KEY_DELETE, True, 0, " two", 0),
        (ecodes.KEY_A, True, 4, "one two", 0),
        (ecodes.KEY_E, True, 4, "one two", 7),
        (ecodes.KEY_B, True, 4, "one two", 3),
        (ecodes.KEY_U, True, 4, "two", 0),
        (ecodes.KEY_K, True, 4, "one ", 4),
        (ecodes.KEY_W, True, 7, "one ", 4),
        (ecodes.KEY_D, True, 4, "one wo", 4),
        (ecodes.KEY_H, True, 4, "onetwo", 3),
    ],
)
def test_prompt_fields_documented_keys(tmp_path, field, keycode, ctrl, start, expected_text, expected_cursor):
    """Route each documented shared key through every prompt input path.

    Parameters: tmp_path - isolated notes directory; field - prompt; keycode - input key; ctrl - modifier state; start - initial cursor; expected_text - resulting text; expected_cursor - resulting cursor.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, field={field}, keycode={keycode}, ctrl={ctrl}, start={start}, expected_text={expected_text}, expected_cursor={expected_cursor}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    if field == "retry":
        controller.mode = "retry_prompt"
        editor = controller._retry_editor
        controller._render_retry_prompt = MagicMock(return_value="")
    elif field == "dispatch":
        controller.mode = "dispatch_prompt"
        editor = controller._dispatch_prompt_editor
        controller._dispatch_prompt_row_count = MagicMock(return_value=0)
        controller._render_dispatch_prompt = MagicMock(return_value="")
    elif field == "goal":
        controller.mode = "goal_refinement"
        controller._goal_refinement_result = SimpleNamespace(status="questions")
        editor = controller._goal_answer_editor
        controller._render_goal_refinement = MagicMock(return_value="")
    elif field == "split":
        controller.mode = "task_split_prompt"
        editor = controller._task_split_prompt_editor
        controller._refresh_task_split_prompt = MagicMock()
    else:
        controller.mode = "project_rename"
        editor = controller._project_rename_editor
        controller._render_project_rename = MagicMock(return_value="")
    editor.reset("one two")
    editor.cursor = start
    controller.handle(_event(keycode), shift_down=set(), ctrl_down=ctrl)
    assert (editor.buffer, editor.cursor) == (expected_text, expected_cursor), (field, keycode, ctrl)
    print(None)


@pytest.mark.parametrize("field", ["handoff", "transfer"])
def test_handoff_and_transfer_route_text_editing(tmp_path, field):
    """Route word and line deletion in handoff and transfer prompts.

    Parameters: tmp_path - isolated notes directory; field - prompt being exercised.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, field={field}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    if field == "handoff":
        controller.mode = "agent"
        controller._handoff_session_id = "isolated-session"
        editor = controller._handoff_editor
        controller._agent_options = MagicMock(return_value=[])
        controller._render_agent_menu = MagicMock(return_value="")
    else:
        controller.mode = "transfer"
        editor = controller._transfer_editor
        controller._refresh_transfer_token_estimate_from_prompt = MagicMock()
        controller._render_transfer = MagicMock(return_value="")
    editor.reset("one two")
    controller.handle(_event(ecodes.KEY_W), shift_down=set(), ctrl_down=True)
    assert editor.buffer == "one ", field
    controller.handle(_event(ecodes.KEY_A), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_K), shift_down=set(), ctrl_down=True)
    assert editor.buffer == "", field
    print(None)


@pytest.mark.parametrize("field", ["handoff", "transfer"])
@pytest.mark.parametrize(
    ("keycode", "ctrl", "start", "expected_text", "expected_cursor"),
    [
        (ecodes.KEY_RIGHT, False, 4, "one two", 5),
        (ecodes.KEY_HOME, False, 4, "one two", 0),
        (ecodes.KEY_END, False, 4, "one two", 7),
        (ecodes.KEY_BACKSPACE, False, 4, "onetwo", 3),
        (ecodes.KEY_DELETE, False, 4, "one wo", 4),
        (ecodes.KEY_RIGHT, True, 0, "one two", 3),
        (ecodes.KEY_BACKSPACE, True, 7, "one ", 4),
        (ecodes.KEY_DELETE, True, 0, " two", 0),
        (ecodes.KEY_A, True, 4, "one two", 0),
        (ecodes.KEY_E, True, 4, "one two", 7),
        (ecodes.KEY_B, True, 4, "one two", 3),
        (ecodes.KEY_U, True, 4, "two", 0),
        (ecodes.KEY_K, True, 4, "one ", 4),
        (ecodes.KEY_W, True, 7, "one ", 4),
        (ecodes.KEY_D, True, 4, "one wo", 4),
        (ecodes.KEY_H, True, 4, "onetwo", 3),
    ],
)
def test_handoff_and_transfer_documented_text_keys(tmp_path, field, keycode, ctrl, start, expected_text, expected_cursor):
    """Route every documented shared text key through both input paths.

    Parameters: tmp_path - isolated notes directory; field - prompt; keycode - input key; ctrl - modifier state; start - initial cursor; expected_text - resulting text; expected_cursor - resulting cursor.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, field={field}, keycode={keycode}, ctrl={ctrl}, start={start}, expected_text={expected_text}, expected_cursor={expected_cursor}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    if field == "handoff":
        controller.mode = "agent"
        controller._handoff_session_id = "isolated-session"
        editor = controller._handoff_editor
        controller._agent_options = MagicMock(return_value=[])
        controller._render_agent_menu = MagicMock(return_value="")
    else:
        controller.mode = "transfer"
        editor = controller._transfer_editor
        controller._refresh_transfer_token_estimate_from_prompt = MagicMock()
        controller._render_transfer = MagicMock(return_value="")
    editor.reset("one two")
    editor.cursor = start
    controller.handle(_event(keycode), shift_down=set(), ctrl_down=ctrl)
    assert (editor.buffer, editor.cursor) == (expected_text, expected_cursor), (field, keycode, ctrl)
    print(None)


@pytest.mark.parametrize("field", ["clone_name", "clone_label", "delete_name"])
def test_setup_and_delete_name_route_text_editing(tmp_path, field):
    """Route word and line editing without confirming or changing projects.

    Parameters: tmp_path - isolated notes directory; field - text field being exercised.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, field={field}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    if field == "delete_name":
        controller.mode = "project"
        controller._pending_project_delete = {"id": "isolated", "name": "expected"}
        editor = controller._project_delete_name_editor
        controller._show_project_delete_confirm_popup = MagicMock()
    else:
        controller.mode = "clone_setup"
        controller._clone_setup_field = 1 if field == "clone_label" else 0
        editor = controller._clone_setup_label_editor if field == "clone_label" else controller._clone_setup_name_editor
        controller._render_clone_setup = MagicMock(return_value="")
    editor.reset("one two")
    if field == "delete_name":
        controller.handle(_event(ecodes.KEY_LEFT), shift_down=set(), ctrl_down=True)
        assert editor.cursor == 4
        editor.reset("one two")
    controller.handle(_event(ecodes.KEY_W), shift_down=set(), ctrl_down=True)
    assert editor.buffer == "one ", field
    controller.handle(_event(ecodes.KEY_A), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_K), shift_down=set(), ctrl_down=True)
    assert editor.buffer == "", field
    print(None)


@pytest.mark.parametrize("field", ["clone_name", "clone_label", "delete_name"])
@pytest.mark.parametrize(
    ("keycode", "ctrl", "start", "expected_text", "expected_cursor"),
    [
        (ecodes.KEY_LEFT, False, 4, "one two", 3),
        (ecodes.KEY_RIGHT, False, 4, "one two", 5),
        (ecodes.KEY_HOME, False, 4, "one two", 0),
        (ecodes.KEY_END, False, 4, "one two", 7),
        (ecodes.KEY_BACKSPACE, False, 4, "onetwo", 3),
        (ecodes.KEY_DELETE, False, 4, "one wo", 4),
        (ecodes.KEY_RIGHT, True, 0, "one two", 3),
        (ecodes.KEY_BACKSPACE, True, 7, "one ", 4),
        (ecodes.KEY_DELETE, True, 0, " two", 0),
        (ecodes.KEY_A, True, 4, "one two", 0),
        (ecodes.KEY_E, True, 4, "one two", 7),
        (ecodes.KEY_B, True, 4, "one two", 3),
        (ecodes.KEY_U, True, 4, "two", 0),
        (ecodes.KEY_K, True, 4, "one ", 4),
        (ecodes.KEY_W, True, 7, "one ", 4),
        (ecodes.KEY_D, True, 4, "one wo", 4),
        (ecodes.KEY_H, True, 4, "onetwo", 3),
    ],
)
def test_setup_and_delete_name_documented_keys(tmp_path, field, keycode, ctrl, start, expected_text, expected_cursor):
    """Route documented editing keys in setup and deletion confirmation.

    Parameters: tmp_path - isolated notes directory; field - text field; keycode - input key; ctrl - modifier state; start - initial cursor; expected_text - resulting text; expected_cursor - resulting cursor.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, field={field}, keycode={keycode}, ctrl={ctrl}, start={start}, expected_text={expected_text}, expected_cursor={expected_cursor}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    if field == "delete_name":
        controller.mode = "project"
        controller._pending_project_delete = {"id": "isolated", "name": "expected"}
        editor = controller._project_delete_name_editor
        controller._show_project_delete_confirm_popup = MagicMock()
    else:
        controller.mode = "clone_setup"
        controller._clone_setup_field = 1 if field == "clone_label" else 0
        editor = controller._clone_setup_label_editor if field == "clone_label" else controller._clone_setup_name_editor
        controller._render_clone_setup = MagicMock(return_value="")
    editor.reset("one two")
    editor.cursor = start
    controller.handle(_event(keycode), shift_down=set(), ctrl_down=ctrl)
    assert (editor.buffer, editor.cursor) == (expected_text, expected_cursor), (field, keycode, ctrl)
    print(None)


def test_ctrl_escape_closes_date_popup_without_parking(tmp_path):
    """Keep modal Ctrl+Escape behavior distinct from session parking.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _open_event_popup(tmp_path)
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set(), ctrl_down=True)
    assert controller._date_editor_popup is None
    assert controller.active
    print(None)


def test_ctrl_escape_returns_from_date_phrase_to_popup(tmp_path):
    """Keep the date popup open when Ctrl+Escape closes its phrase editor.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _open_event_popup(tmp_path)
    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    assert controller._date_editor_popup["prompt_active"]
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set(), ctrl_down=True)
    assert controller._date_editor_popup is not None
    assert not controller._date_editor_popup["prompt_active"]
    assert controller.active
    print(None)


def test_ctrl_escape_cancels_acc_picker_without_parking(tmp_path):
    """Cancel the ACC picker before the general session-parking shortcut.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.mode = "acc_session_binding"
    controller._acc_binding_picker = {"candidates": [], "cursor": 0}
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set(), ctrl_down=True)
    assert controller.mode == "view"
    assert controller._acc_binding_picker is None
    assert controller.active
    print(None)


def test_backspace_cancels_acc_picker(tmp_path):
    """Return to the notes view when Backspace cancels the ACC picker.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.mode = "acc_session_binding"
    controller._acc_binding_picker = {"candidates": [], "cursor": 0}
    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    assert controller.mode == "view"
    assert controller._acc_binding_picker is None
    assert controller.active
    print(None)


def test_delete_done_note_removes_it_without_confirmation(tmp_path):
    """Delete from the Done list immediately using isolated notes data.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _controller(tmp_path, done=["finished task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    assert controller.list_kind == "done"
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.done_store.read_newest_first() == []
    assert controller._pending_delete is None
    print(None)


def test_compose_notification_key_needs_deadline_or_notify_before(tmp_path):
    """Ignore Ctrl+N when the draft has no applicable time setting.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    before = controller._compose_notify
    controller.handle(_event(ecodes.KEY_N), shift_down=set(), ctrl_down=True)
    assert controller._deadline_value is None
    assert controller._notify_before_value is None
    assert controller._compose_notify == before
    print(None)


def test_compose_event_shortcut_clears_existing_deadline(tmp_path):
    """Replace a draft deadline when the event shortcut adds an event.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    assert controller._deadline_value is not None
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    assert controller._event_value is not None
    assert controller._deadline_value is None
    print(None)


def test_compose_event_removal_clears_notify_before(tmp_path):
    """Clear the draft notification offset when its event is removed.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    assert controller._notify_before_value is not None
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    assert controller._event_value is None
    assert controller._notify_before_value is None
    print(None)


@pytest.mark.parametrize(
    ("keycode", "from_top", "paginated"),
    [(ecodes.KEY_F14, True, False), (ecodes.KEY_F15, False, False), (ecodes.KEY_F16, True, True)],
)
def test_rebound_notes_entry_keys_route_table_arguments(tmp_path, monkeypatch, keycode, from_top, paginated):
    """Route each configured Notes opener with its documented view options.

    Parameters: tmp_path - isolated notes directory; monkeypatch - keymap fixture; keycode - configured entry key; from_top - expected list direction; paginated - expected pagination state.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}, keycode={keycode}, from_top={from_top}, paginated={paginated}")
    from src.hotkey import notes_mode

    monkeypatch.setattr(notes_mode, "_VIEW_TRIGGERS", {ecodes.KEY_F14: (True, False), ecodes.KEY_F15: (False, False), ecodes.KEY_F16: (True, True)})
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.enter_view = MagicMock(return_value=(False, None, None))
    assert controller.open_for_trigger(keycode) == (False, None, None)
    controller.enter_view.assert_called_once_with(from_top=from_top, paginated=paginated)
    print(None)


def test_acc_picker_uses_configured_help_key(tmp_path, monkeypatch):
    """Open and close help from the ACC picker with the configured key.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing key and ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_keymap, notes_mode_acc_binding, notes_mode_input

    monkeypatch.setattr(notes_keymap, "HELP_KEYCODE", ecodes.KEY_F13)
    monkeypatch.setattr(notes_mode_input, "HELP_KEYCODE", ecodes.KEY_F13)
    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)
    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {"entries": []})
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [])
    controller, _, _ = _controller(tmp_path, notes=["task"])
    controller._session_open_thread_runner = lambda work: None
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert controller.mode == "acc_session_binding"
    controller.handle(_event(ecodes.KEY_F1), shift_down=set())
    assert controller.mode == "acc_session_binding"
    controller.handle(_event(ecodes.KEY_F13), shift_down=set())
    assert controller.mode == "help"
    controller.handle(_event(ecodes.KEY_F13), shift_down=set())
    assert controller.mode == "acc_session_binding"
    print(None)


def test_rebound_help_search_does_not_change_list_search(tmp_path, monkeypatch):
    """Route help search by its key without changing Ctrl+F list search.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing the help-search binding.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_input

    monkeypatch.setattr(notes_mode_input, "HELP_SEARCH_KEYCODE", ecodes.KEY_G)
    controller, _, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    assert controller.mode == "search"
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    assert controller.mode == "view"
    controller.handle(_event(ecodes.KEY_F1), shift_down=set())
    assert controller.mode == "help"
    controller.handle(_event(ecodes.KEY_G), shift_down=set(), ctrl_down=True)
    assert controller._help_search_active is True
    controller.handle(_event(ecodes.KEY_G), shift_down=set(), ctrl_down=True)
    assert controller._help_search_active is False
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    assert controller._help_search_active is False
    print(None)


def test_project_one_agent_uses_configured_key(tmp_path, monkeypatch):
    """Route the configured one-agent chord through the public project menu.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing the key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_input

    monkeypatch.setattr(notes_mode_input, "CANNOT_ONE_AGENT_KEYCODE", ecodes.KEY_F13)
    controller, _, store = _controller(tmp_path, notes=["task"])
    project = store.add_project("project", (1, 2, 3))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"
    controller._toggle_project_cannot_one_agent = MagicMock(return_value=(False, None, None))
    controller.handle(_event(ecodes.KEY_F13), shift_down=set(), ctrl_down=True)
    controller._toggle_project_cannot_one_agent.assert_called_once_with(project.id)
    print(None)


@pytest.mark.parametrize("has_project", [False, True])
def test_browse_i_routes_project_export_or_images(tmp_path, has_project):
    """Choose project export or image management from the public I key.

    Parameters: tmp_path - isolated notes directory; has_project - whether a project resolves.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, has_project={has_project}")
    controller, _, store = _controller(tmp_path, notes=["task"])
    project = store.add_project("alpha", (1, 2, 3)) if has_project else None
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._resolve_export_project = MagicMock(return_value=project)
    controller._export_project_notes = MagicMock(return_value=(False, None, None))
    controller._open_images_for_selected = MagicMock(return_value=(False, None, None))
    controller.handle(_event(ecodes.KEY_I), shift_down=set())
    if has_project:
        controller._export_project_notes.assert_called_once_with(project, compress=True, full_history=False)
        controller._open_images_for_selected.assert_not_called()
    else:
        controller._open_images_for_selected.assert_called_once_with(False)
        controller._export_project_notes.assert_not_called()
    print(None)


def test_project_menu_merge_right_selects_destination(tmp_path):
    """Route Right to destination selection during a project merge.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, store = _controller(tmp_path, notes=["task"])
    store.add_project("alpha", (1, 2, 3))
    store.add_project("beta", (4, 5, 6))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert controller._pending_project_merge["stage"] == "pick_dest"
    controller._pick_project_merge_destination = MagicMock(return_value=(False, None, None))
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    controller._pick_project_merge_destination.assert_called_once_with()
    print(None)


def test_workspace_filter_uses_configured_key(tmp_path, monkeypatch):
    """Route the configured workspace filter through the public controller.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing the key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_input

    monkeypatch.setattr(notes_mode_input, "WORKSPACE_FILTER_KEYCODE", ecodes.KEY_F13)
    controller, _, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._toggle_workspace_filter = MagicMock(return_value=(False, None, None))
    controller.handle(_event(ecodes.KEY_F13), shift_down=set(), ctrl_down=True)
    controller._toggle_workspace_filter.assert_called_once_with(include_unprojected=False)
    print(None)


@pytest.mark.parametrize("with_project", [False, True])
def test_notes_help_input_does_not_print_synchronously(tmp_path, monkeypatch, with_project):
    """Keep F1 input responsive when the output stream cannot accept writes.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing the output stream; with_project - include a project completion footer.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} with_project={with_project}")
    import builtins
    import threading

    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path / "tracker"))
    controller, _, store = _controller(tmp_path, notes=["task"])
    if with_project:
        project = store.add_project("project", (1, 2, 3))
        store.set_project_path(project.id, str(tmp_path / "checkout"))
        store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    original_print = builtins.print
    input_thread = threading.current_thread()

    reject_input_print = lambda *args, **kwargs: (  # noqa: E731
        (_ for _ in ()).throw(AssertionError("F1 input attempted synchronous output"))
        if threading.current_thread() is input_thread else original_print(*args, **kwargs)
    )

    with monkeypatch.context() as patch:
        patch.setattr(builtins, "print", reject_input_print)
        controller.handle(_event(HELP_KEYCODE), shift_down=set())
        assert controller.mode == "help"
        controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
        controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
        controller.handle(_event(ecodes.KEY_A), shift_down=set())
        controller.handle(_event(HELP_KEYCODE), shift_down=set())
        assert controller.mode == "view"
    print(None)


@pytest.mark.parametrize("origin", ["project", "codex_instance"])
def test_f1_restores_picker_without_synchronous_output(tmp_path, monkeypatch, origin):
    """Restore an open project or CX picker without printing on the input thread.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing output; origin - picker to restore.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} origin={origin}")
    import builtins
    import threading

    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path / "tracker"))
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    store.add_project("project", (1, 2, 3))
    controller._codex_instance_rows = lambda: [{"id": 1}, {"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P if origin == "project" else ecodes.KEY_RIGHTBRACE), shift_down=set())
    assert controller.mode == origin
    before_help = overlay.last_update()
    original_print = builtins.print
    input_thread = threading.current_thread()
    reject_input_print = lambda *args, **kwargs: (  # noqa: E731
        (_ for _ in ()).throw(AssertionError("F1 picker restore attempted synchronous output"))
        if threading.current_thread() is input_thread else original_print(*args, **kwargs)
    )
    with monkeypatch.context() as patch:
        patch.setattr(builtins, "print", reject_input_print)
        if origin == "project":
            patch.setattr(store, "read_workspace_placements", lambda: (_ for _ in ()).throw(AssertionError("F1 restore read workspace placements")))
        controller.handle(_event(HELP_KEYCODE), shift_down=set())
        assert controller.mode == "help"
        controller.handle(_event(HELP_KEYCODE), shift_down=set())
        assert controller.mode == origin
        assert overlay.last_update() == before_help
    print(None)


@pytest.mark.parametrize("pending_name", ["_pending_paste", "_pending_delete", "_pending_prompt_copy", "_pending_cannot_one_agent"])
def test_backspace_cancels_notes_confirmation(tmp_path, pending_name):
    """Cancel a pending Notes confirmation without changing the note.

    Parameters: tmp_path - isolated notes directory; pending_name - confirmation state to arm.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} pending_name={pending_name}")
    controller, _, store = _controller(tmp_path, notes=["keep this note"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    setattr(controller, pending_name, {"text": "pending"})
    assert controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set()) == (False, None, None)
    assert getattr(controller, pending_name) is None
    assert store.read_newest_first() == ["keep this note"]
    print(None)


@pytest.mark.parametrize("keycode", [ecodes.KEY_ESC, ecodes.KEY_LEFT])
def test_image_manager_and_confirmation_cancel_keys(tmp_path, keycode):
    """Cancel image removal and close the manager with its documented keys.

    Parameters: tmp_path - isolated notes directory; keycode - cancellation key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} keycode={keycode}")
    controller, _, store = _controller(tmp_path, notes=["card"], confirm_overlay=RecordingOverlay())
    entry = store.read_entries_sorted()[0]
    image_name = "b" * 32 + ".png"
    assert store.add_image_by_id(entry.id, image_name)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_I), shift_down=set())
    assert controller.mode == "images"
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.mode == "image_confirm"
    controller.handle(_event(keycode), shift_down=set())
    assert controller.mode == "images"
    assert store.read_entries_sorted()[0].images == [image_name]
    controller.handle(_event(keycode), shift_down=set())
    assert controller.mode == "view"
    print(None)


@pytest.mark.parametrize("keycode", [ecodes.KEY_ENTER, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE])
def test_untagged_agent_prompt_selects_project_or_cancels(tmp_path, keycode):
    """Route the untagged prompt keys without launching an agent.

    Parameters: tmp_path - isolated notes directory; keycode - prompt key to exercise.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} keycode={keycode}")
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    note_id = store.read_entries_sorted()[0].id
    controller._pending_agent_untagged = {"id": note_id}
    controller._enter_agent_project_picker = MagicMock(return_value=(False, None, None))
    assert controller.handle(_event(keycode), shift_down=set()) == (False, None, None)
    assert controller._pending_agent_untagged is None
    if keycode == ecodes.KEY_ENTER:
        controller._enter_agent_project_picker.assert_called_once_with(note_id)
    else:
        controller._enter_agent_project_picker.assert_not_called()
    assert store.read_newest_first() == ["task"]
    print(None)


@pytest.mark.parametrize("keycode", [ecodes.KEY_ENTER, ecodes.KEY_ESC, ecodes.KEY_LEFT, ecodes.KEY_BACKSPACE])
def test_github_activity_exit_keys_return_to_projects(tmp_path, keycode):
    """Return from the activity log using each supported exit key.

    Parameters: tmp_path - isolated notes directory; keycode - activity exit key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} keycode={keycode}")
    controller, _, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.mode = "github_activity"
    assert controller.handle(_event(keycode), shift_down=set()) == (False, None, None)
    assert controller.mode == "project"
    print(None)


@pytest.mark.parametrize("mode,running_name", [("project_export", "_project_export_running"), ("project_prompt", "_project_prompt_running")])
def test_project_progress_backspace_and_finished_enter_return(tmp_path, mode, running_name):
    """Return from project progress with Backspace or Enter after completion.

    Parameters: tmp_path - isolated notes directory; mode - project progress screen; running_name - running flag attribute.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} mode={mode} running_name={running_name}")
    controller, _, store = _controller(tmp_path, notes=["task"])
    store.add_project("project", (1, 2, 3))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.mode = mode
    setattr(controller, running_name, True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == mode
    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    assert controller.mode == "project"
    controller.mode = mode
    setattr(controller, running_name, False)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "project"
    print(None)


@pytest.mark.parametrize("mode,keycode", [("goal_refinement", ecodes.KEY_LEFT), ("task_split", ecodes.KEY_LEFT), ("backlog_review", ecodes.KEY_ESC)])
def test_task_review_exit_keys_return_to_prior_view(tmp_path, mode, keycode):
    """Route task review exit keys through the public input handler.

    Parameters: tmp_path - isolated notes directory; mode - review screen; keycode - exit key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} mode={mode} keycode={keycode}")
    controller, _, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.mode = mode
    controller._return_from_backlog_action = MagicMock()
    if mode == "goal_refinement":
        controller._goal_refinement_running = True
        controller._goal_refinement_applying = False
        controller._cancel_goal_generation = MagicMock()
    elif mode == "task_split":
        controller._task_split_running = True
        controller._task_split_applying = False
    else:
        controller._backlog_review_active = True
    assert controller.handle(_event(keycode), shift_down=set()) == (False, None, None)
    controller._return_from_backlog_action.assert_called_once_with()
    print(None)


def test_original_restore_backspace_cancels(tmp_path):
    """Cancel original-text restoration without changing the note.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._pending_original_restore = {"id": store.read_entries_sorted()[0].id, "store": store}
    assert controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set()) == (False, None, None)
    assert controller._pending_original_restore is None
    assert store.read_newest_first() == ["task"]
    print(None)


@pytest.mark.parametrize("model,expected_flag,effort", [
    ("gpt-6.2-sol", "-gpt-6.2-sol", "ultra"),
    ("gpt-6.2-astra", "-gpt-6.2-astra", "xhigh"),
    ("GPT-6.1-Sol", "-gpt-6.1-sol", "xhigh"),
])
def test_scheduled_codex_model_variants_launch_with_effort(tmp_path, model, expected_flag, effort):
    """Launch scheduled Notes with current and legacy Codex model settings.

    Parameters: tmp_path - isolated notes; model - saved model label;
        expected_flag - canonical launcher flag; effort - requested reasoning tier.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} model={model} expected_flag={expected_flag} effort={effort}")
    controller, _, store = _controller(tmp_path)
    store.add("run this", schedule_duration="00:00:01", agent_harness="ca", agent_model=model, agent_effort=effort)
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)
    entry = store.read_entries_sorted()[0]
    assert controller.run_due_schedules(entry.schedule_due_at()) == 1
    assert launched == [["ca", expected_flag, "-ultra" if effort == "ultra" else "-xh", "run this" + STARTUP_SUFFIX]], model
    print(None)


def test_scheduled_legacy_nvidia_gpt_assignment_preserves_ultra(tmp_path):
    """Route legacy NVIDIA GPT assignments to Codex with their model effort.

    Parameters: tmp_path - isolated notes storage.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, store = _controller(tmp_path)
    store.add("run this", schedule_duration="00:00:01", agent_harness="na", agent_model="gpt-6.2-sol", agent_effort="ultra")
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)
    entry = store.read_entries_sorted()[0]
    assert controller.run_due_schedules(entry.schedule_due_at()) == 1
    assert launched == [["ca", "-gpt-6.2-sol", "-ultra", "run this" + STARTUP_SUFFIX]]
    print(None)


def test_clipboard_clone_phrase_reaches_f1_help(tmp_path):
    """Find the clipboard clone phrase through the F1 overlay.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    _type(controller, "gcl")
    _wait_help_render(controller)
    assert "§gcl" in overlay.last_update()
    print(None)


def test_ctrl_alt_arrows_move_project_to_list_edges(tmp_path):
    """Jump across the quick slots in one keypress and retain the moved selection.

    Parameters: tmp_path - temporary notes and project store directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    names = list("abcdefghijkl")
    for name in names:
        _add_project(controller, name)

    for arrow, expected in (
        (ecodes.KEY_UP, names[-1:] + names[:-1]),
        (ecodes.KEY_UP, names[-1:] + names[:-1]),
        (ecodes.KEY_DOWN, names),
    ):
        assert controller.handle(
            _event(arrow), shift_down=set(), alt_down=True, ctrl_down=True
        ) == (False, None, None)
        assert [project.name for project in store.read_projects()] == expected
        selected = "▶ 1 - l" if arrow == ecodes.KEY_UP else "▶     l"
        assert selected in overlay.last_update()

    controller.handle(_event(ecodes.KEY_F1), shift_down=set())
    assert controller.mode == "help"
    _assert_help_documents("P then Ctrl+Alt+↑ / Ctrl+Alt+↓", "top")
    print(None)


def test_review_return_chord_is_documented_on_the_f1_help_screen(tmp_path):
    """Find the review return shortcut through F1 search.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    _type(controller, "return to review")
    _wait_help_render(controller)
    assert "Super+J" in overlay.last_update()
    assert "agent" in overlay.last_update()
    assert "return to review" in overlay.last_update()
    print(None)


def test_review_subject_help(tmp_path):
    """Find review paging through F1 search.
    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    _type(controller, "commit subjects")
    _wait_help_render(controller)
    assert "Tab (review)" in overlay.last_update()
    print(None)


def test_find_cli_review_arrows(tmp_path):
    """Find worktree switching on the rendered F1 page.
    Parameters: tmp_path - temporary Notes store.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    _type(controller, "cli worktrees")
    _wait_help_render(controller)
    assert "Ctrl+↑ / Ctrl+↓" in overlay.last_update()
    print(None)


def test_find_decline_file(tmp_path):
    """Find the file revert action through F1 search.
    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"{tmp_path=}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    _type(controller, "decline file")
    _wait_help_render(controller)
    assert "D (review)" in overlay.last_update()
    print(None)
