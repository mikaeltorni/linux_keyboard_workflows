"""Tests for test_notes_mode: compose_agent scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401




def test_compose_agent_badge_matches_browse_badge(tmp_path):
    """The edit-note agent badge mirrors the browse row: logo+model+effort.

    It must show the brand logo glyph, the full ALL-CAPS model, and the
    reasoning effort — exactly like :meth:`NotesModeController._agent_config_badge`
    — and must NOT carry the robot glyph or the bare harness/env-var name a
    legacy ``[🤖 ca · ...]`` badge would have shown.
    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"{tmp_path=}")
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
    # below it deliberately spells out the harness for each Ctrl+Super+digit slot.
    draft = text.splitlines()[0]
    # Robot glyph must be gone from the edit-note model display.
    assert "🤖" not in draft
    # The harness/env-var name (e.g. "ca") must not leak into the badge.
    assert "ca ·" not in draft
    assert "[ca" not in draft
    print(None)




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
