"""Tests for test_notes_mode: project_github scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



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
