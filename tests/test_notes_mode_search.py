"""Tests for test_notes_mode: search scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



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
