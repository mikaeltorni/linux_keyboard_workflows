"""Tests for test_notes_mode: misc2 scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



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




def test_block_toggle_advertised_in_the_help_catalog(tmp_path):
    """B is documented under TASK FLOW rather than in the compact hint."""
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "b-block" not in overlay.last_update().splitlines()[-1]
    _assert_help_documents("TASK FLOW", "move the note to (or out of) blocked")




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




def test_is_under_shared_worktrees_store_detects_family_store(tmp_path):
    """Shared-store paths are detected by a ``.worktrees`` path segment."""
    under = tmp_path / ".worktrees" / "demo-wt-feat"
    under.mkdir(parents=True)
    assert is_under_shared_worktrees_store(str(under)) is True
    assert is_under_shared_worktrees_store(str(tmp_path / "demo")) is False
    assert is_under_shared_worktrees_store(None) is False
    assert is_under_shared_worktrees_store("") is False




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
