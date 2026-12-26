"""Tests for test_notes_mode: selected scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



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
        deadline_background_hex,
        format_notes_overlay_text,
        notes_overlay_markup,
    )
    from tests.overlay_colors import (
        DEADLINE_BG_ALPHA,
        SELECTED_DEADLINE_LIGHTEN,
        lighten_hex_color,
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
