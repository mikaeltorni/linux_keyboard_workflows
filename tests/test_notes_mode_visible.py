"""Tests for test_notes_mode: visible scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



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
