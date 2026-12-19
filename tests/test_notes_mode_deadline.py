"""Tests for test_notes_mode: deadline scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_deadline_row_places_bell_weekday_time_and_date_before_note(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["ship release"])
    store.update_deadline_at(0, "2030-01-02T03:04:00+00:00")

    controller.open_for_trigger(ecodes.KEY_DOWN)

    deadline = store.read_entries_sorted()[0].deadline_datetime().astimezone()
    weekday = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[deadline.weekday()]
    expected = f"▶ 🔔 {weekday} {deadline:%H:%M %d.%m.%Y} — ship release"
    assert expected in _row_bodies(overlay.last_update())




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
