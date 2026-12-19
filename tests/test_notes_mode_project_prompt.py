"""Tests for test_notes_mode: project_prompt scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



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
