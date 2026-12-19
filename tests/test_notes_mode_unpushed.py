"""Tests for test_notes_mode: unpushed scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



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
