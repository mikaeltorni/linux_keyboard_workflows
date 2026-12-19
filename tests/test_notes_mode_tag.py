"""Tests for test_notes_mode: tag scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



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
