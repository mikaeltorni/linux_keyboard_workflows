"""Tests for test_notes_mode: project_menu scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_project_menu_shift_v_public_override_is_documented():
    """Shift+V in the project menu stays discoverable in the F1 help catalog."""
    _assert_help_documents("P then Shift+V", "public repo")




def test_project_menu_enter_assigns_to_space_marked(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["a", "b", "c"])
    _add_projects(store, "alpha", "beta")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark b
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    alpha = store.read_projects()[0].id
    projects = {e.text: e.project for e in store.read_entries_sorted()}
    assert projects["b"] == alpha
    assert projects["c"] == alpha
    assert projects["a"] is None




def test_project_menu_delete_arms_red_type_name_confirm(tmp_path):
    """Delete in the projects menu opens a red type-the-name confirmation."""
    from src.hotkey.notes_mode import CONFIRM_OVERLAY_COLOR

    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "hab")
    # Assign the note so a mistaken untag would be observable; Delete must not
    # untag anymore — it only arms project deletion.
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert store.read_entries_sorted()[0].project is not None
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())

    assert controller.mode == "project"
    assert controller._pending_project_delete is not None
    assert store.read_projects()[0].name == "hab"
    assert store.read_entries_sorted()[0].project is not None
    assert ("show", "", True) in confirm.calls
    assert ("set_color", CONFIRM_OVERLAY_COLOR) in confirm.calls
    body = confirm.last_update()
    assert "type" in body.lower()
    assert "hab" in body
    assert "enter-confirm" in body
    assert "esc-cancel" in body




def test_project_menu_delete_wrong_name_keeps_confirm_and_project(tmp_path):
    """Enter with wrong/empty name leaves the project and confirmation open."""
    confirm = RecordingOverlay()
    controller, _, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "alpha")
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller._pending_project_delete is not None

    # Empty Enter is a silent failed confirmation.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_project_delete is not None
    assert [p.name for p in store.read_projects()] == ["alpha"]
    assert confirm.calls[-1][0] != "hide"

    # Wrong typed name also keeps the confirmation armed.
    _type(controller, "beta")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_project_delete is not None
    assert [p.name for p in store.read_projects()] == ["alpha"]
    assert confirm.calls[-1][0] != "hide"
    # Typed buffer remains so the user can correct it without re-arming.
    assert "beta" in confirm.last_update()




def test_project_menu_delete_matching_name_removes_project_and_refs(tmp_path):
    """Enter with the exact project name deletes it and cleans dependent refs."""
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "ship")
    # Tag the note, put the project in a group, and filter on it.
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    project_id = store.read_projects()[0].id
    group = store.add_group("bundle")
    store.toggle_group_project(group.id, project_id)
    store.write_browse_filters(BrowseFilterState(projects=[project_id]))
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    _type(controller, "ship")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller._pending_project_delete is None
    assert store.read_projects() == []
    assert store.read_entries_sorted()[0].project is None
    assert store.read_groups()[0].project_ids == []
    assert store.read_browse_filters().projects == []
    assert controller.mode == "project"
    assert confirm.calls[-1] == ("hide",)
    # Menu refreshed without the deleted project.
    assert "ship" not in overlay.last_update() or "no projects yet" in overlay.last_update()




def test_project_menu_delete_esc_cancels_without_removing(tmp_path):
    """Esc dismisses the type-name confirm and leaves the project intact."""
    confirm = RecordingOverlay()
    controller, _, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "keep")
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    _type(controller, "keep")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller._pending_project_delete is None
    assert [p.name for p in store.read_projects()] == ["keep"]
    assert confirm.calls[-1] == ("hide",)
    assert controller.mode == "project"




def test_project_menu_merge_confirm_moves_tags_and_drops_source(tmp_path):
    """M → pick dest → Enter reassigns notes and removes the source project."""
    from src.hotkey.notes_mode import CONFIRM_OVERLAY_COLOR

    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "alpha")
    _add_project(controller, "beta")
    # Still in project mode after adds; refresh list from store after side tags.
    projects = store.read_projects()
    alpha = next(p for p in projects if p.name == "alpha")
    beta = next(p for p in projects if p.name == "beta")
    store.set_project_at(0, alpha.id)
    group = store.add_group("bundle")
    store.toggle_group_project(group.id, alpha.id)
    store.write_browse_filters(BrowseFilterState(projects=[alpha.id, beta.id]))
    controller._projects = store.read_projects()

    _move_project_cursor_to(controller, project_id=alpha.id)
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert controller._pending_project_merge is not None
    assert controller._pending_project_merge["stage"] == "pick_dest"
    assert controller._pending_project_merge["source_id"] == alpha.id
    assert "merge" in overlay.last_update().lower()
    assert "alpha" in overlay.last_update()

    _move_project_cursor_to(controller, project_id=beta.id)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_project_merge["stage"] == "confirm"
    assert ("show", "", True) in confirm.calls
    assert ("set_color", CONFIRM_OVERLAY_COLOR) in confirm.calls
    body = confirm.last_update()
    assert "alpha" in body and "beta" in body
    assert "enter-confirm" in body and "esc-cancel" in body

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_project_merge is None
    assert [p.name for p in store.read_projects()] == ["beta"]
    assert store.read_entries_sorted()[0].project == beta.id
    assert store.read_groups()[0].project_ids == [beta.id]
    assert store.read_browse_filters().projects == [beta.id]
    assert controller.mode == "project"
    assert confirm.calls[-1] == ("hide",)
    assert "alpha" not in overlay.last_update() or "no projects" in overlay.last_update()




def test_project_menu_merge_esc_cancels_without_mutation(tmp_path):
    """Esc at destination pick or confirm aborts with no project/data change."""
    confirm = RecordingOverlay()
    controller, _, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "keepa")
    _add_project(controller, "keepb")
    projects = {p.name: p.id for p in store.read_projects()}
    store.set_project_at(0, projects["keepa"])
    controller._projects = store.read_projects()

    # Cancel during destination pick.
    _move_project_cursor_to(controller, name="keepa")
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert controller._pending_project_merge is not None
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._pending_project_merge is None
    assert {p.name for p in store.read_projects()} == {"keepa", "keepb"}
    assert store.read_entries_sorted()[0].project == projects["keepa"]

    # Cancel after the confirmation popup is armed.
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    _move_project_cursor_to(controller, name="keepb")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_project_merge["stage"] == "confirm"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._pending_project_merge is None
    assert {p.name for p in store.read_projects()} == {"keepa", "keepb"}
    assert store.read_entries_sorted()[0].project == projects["keepa"]
    assert confirm.calls[-1] == ("hide",)




def test_project_menu_merge_hint_and_help_document_m(tmp_path):
    """Projects-menu key catalog and F1 catalog document the merge binding."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "one")
    _add_project(controller, "two")
    menu = overlay.last_update()
    _assert_key_grid(menu, (("m", "merge into"),))
    _assert_help_documents("P then M", "merge")




def test_project_menu_merge_blocks_f1_and_cancel_restores_project_mode(tmp_path):
    """F1 is blocked while merge is armed; Esc cancel leaves mode=project.

    Mirrors project-delete confirm, which excludes F1 so Esc cannot leave
    mode/overlay desynced (help mode with the projects menu painted).
    """
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["task"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "alpha")
    _add_project(controller, "beta")
    controller._projects = store.read_projects()

    # pick_dest: F1 must not open help or change mode.
    _move_project_cursor_to(controller, name="alpha")
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert controller._pending_project_merge["stage"] == "pick_dest"
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "project"
    assert controller._pending_project_merge is not None
    assert controller._pending_project_merge["stage"] == "pick_dest"
    assert "help" not in (overlay.last_update() or "").lower() or "merge" in (
        overlay.last_update() or ""
    ).lower()

    # confirm: F1 still blocked; Esc cancels and restores project mode.
    _move_project_cursor_to(controller, name="beta")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_project_merge["stage"] == "confirm"
    assert controller.mode == "project"
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "project"
    assert controller._pending_project_merge is not None
    assert controller._pending_project_merge["stage"] == "confirm"

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._pending_project_merge is None
    assert controller.mode == "project"
    assert {p.name for p in store.read_projects()} == {"alpha", "beta"}
    assert confirm.calls[-1] == ("hide",)




def test_project_menu_n_opens_rename_screen_and_help_documents_it(tmp_path):
    """Plain N is scoped to the projects menu and advertised in both catalogs."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "oldname")

    menu = overlay.last_update()
    _assert_key_grid(menu, (("n", "rename repo"),))
    controller.handle(_event(ecodes.KEY_N), shift_down=set())

    assert controller.mode == "project_rename"
    assert controller._project_rename_id == store.read_projects()[0].id
    assert "new name" in overlay.last_update().lower()
    _assert_help_documents("P then N", "rename")




def test_project_menu_lists_every_project_without_pager(tmp_path):
    """Beyond ten projects the menu keeps one list instead of paging."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _add_projects(store, *[f"p{i:02d}" for i in range(12)])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    text = overlay.last_update()
    # The first ten projects keep the quick-assign slots 1-9 then 0.
    assert "1 - p00" in text and "0 - p09" in text
    # The overflow projects stay on the same list, just without a slot digit.
    assert "p10" in text and "p11" in text
    # No pager indicator and no page-cycle hotkey remain.
    assert "page 1/" not in text
    assert "ctrl+←/→" not in text




def test_project_menu_no_pager_when_ten_or_fewer(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _add_projects(store, *[f"p{i:02d}" for i in range(10)])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    text = overlay.last_update()
    assert "p09" in text
    # A single page must not advertise a pager or the cycle hotkey.
    assert "page 1/" not in text
    assert "ctrl+←/→" not in text




def test_project_menu_digit_assigns_first_ten_slots(tmp_path):
    """Quick-assign digits keep addressing the first ten projects in the list."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _add_projects(store, *[f"p{i:02d}" for i in range(12)])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_digit_event(1), shift_down=set())  # slot 1 == first project
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].project == store.read_projects()[0].id




def test_project_menu_shows_selected_overflow_project_in_one_list(tmp_path):
    """A selection past the tenth project stays visible on the single list."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _add_projects(store, *[f"p{i:02d}" for i in range(12)])
    store.set_project_at(0, store.read_projects()[10].id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    text = overlay.last_update()
    # The eleventh project is highlighted in place; no page indicator is drawn.
    assert any("▶" in line and "p10" in line for line in text.splitlines())
    assert "page 2/" not in text




def test_project_menu_down_walks_past_tenth_row_without_paging(tmp_path):
    """The cursor keeps walking the one list beyond the quick-assign slots."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _add_projects(store, *[f"p{i:02d}" for i in range(12)])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    # Walk the cursor from p00 past the tenth row; the list never pages.
    for _ in range(10):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    text = overlay.last_update()
    assert "page 1/" not in text
    assert "p00" in text
    assert any("▶" in line and "p10" in line for line in text.splitlines())




def test_project_menu_plain_i_starts_compressed_export_off_hotkey_thread(tmp_path):
    """Projects-submenu plain I compresses with the injectable service, not raw dump."""
    from src.notes.project_export import ProjectExportCompressResult

    queued: list[object] = []
    clipboard = MagicMock()
    clipboard.write_text.return_value = True
    compress = MagicMock()
    compress.compress.return_value = ProjectExportCompressResult(
        "ok",
        "# Key features\n\n- Auth analysis\n",
        note_count=1,
        status_counts=[("Todo", 1)],
    )
    controller, overlay, store = _controller(
        tmp_path,
        notes=["analyze auth"],
        clipboard_manager=clipboard,
        project_export_compress_service=compress,
        project_export_thread_runner=queued.append,
    )
    project = store.add_project("Web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"

    menu = controller._render_project_menu()
    _assert_key_grid(menu, (("i", "compress features list"),))
    _assert_key_grid(menu, (("ctrl+i", "copy full history"),))

    controller.handle(_event(ecodes.KEY_I), shift_down=set())

    # Immediate progress screen so a slow LLM call never looks like a dead key.
    assert controller.mode == "project_export"
    assert "project features export" in overlay.last_update().lower()
    assert "queued" in overlay.last_update().lower()
    assert len(queued) == 1
    compress.compress.assert_not_called()
    clipboard.write_text.assert_not_called()

    # Injected service must accept progress_callback like the real compressor.
    def _compress(project_arg, stores_arg, *, progress_callback=None):
        if progress_callback is not None:
            from src.notes.project_export import ProjectExportCompressProgress

            progress_callback(ProjectExportCompressProgress(55, "Compressing…"))
        return ProjectExportCompressResult(
            "ok",
            "# Key features\n\n- Auth analysis\n",
            note_count=1,
            status_counts=[("Todo", 1)],
        )

    compress.compress.side_effect = _compress
    queued[0]()
    controller.drain_project_export_progress()

    compress.compress.assert_called_once()
    call_project, call_stores = compress.compress.call_args.args[:2]
    assert call_project.id == project.id
    assert "History" not in call_stores
    assert "Todo" in call_stores and "Done" in call_stores
    clipboard.write_text.assert_called_once_with("# Key features\n\n- Auth analysis\n")
    assert "copied" in overlay.last_update().lower()
    assert controller.mode == "project_export"




def test_project_menu_ctrl_i_exports_raw_full_history_without_llm(tmp_path):
    """Projects-submenu Ctrl+I copies full raw history and never calls the compressor."""
    queued: list[object] = []
    clipboard = MagicMock()
    clipboard.write_text.return_value = True
    compress = MagicMock()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["active idea"],
        done=["shipped feature"],
        history=["pasted checklist"],
        clipboard_manager=clipboard,
        project_export_compress_service=compress,
        project_export_thread_runner=queued.append,
    )
    project = store.add_project("Web", (10, 20, 30))
    other = store.add_project("Other", (1, 2, 3))
    store.set_project_at(0, project.id)
    # Tag the seed notes onto the selected project (and one history note elsewhere).
    store.set_project_at(0, project.id)
    controller.done_store.set_project_at(0, project.id)
    controller.history_store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"

    controller.handle(_event(ecodes.KEY_I), shift_down=set(), ctrl_down=True)

    assert controller.mode == "project"
    assert len(queued) == 1
    compress.compress.assert_not_called()
    clipboard.write_text.assert_not_called()

    queued[0]()

    compress.compress.assert_not_called()
    clipboard.write_text.assert_called_once()
    document = clipboard.write_text.call_args.args[0]
    assert document.startswith("# Project notes: Web")
    assert "active idea" in document
    assert "shipped feature" in document
    assert "pasted checklist" in document
    assert "## History" in document
    # Other project was created but no notes were tagged to it; assert isolation
    # via project_export unit tests. Keep the symbol used so the fixture stays clear.
    assert other.name == "Other"




def test_project_menu_p_starts_prompt_generation_off_hotkey_thread(tmp_path):
    """Plain P starts the worker; M and S leave project mode and do not queue."""
    queued: list[object] = []
    service = MagicMock()
    service.available = True
    service.generate.return_value = MagicMock(
        status="created",
        path=tmp_path / "notes-repo/project-prompts/web--id.md",
        characters=321,
        detail="",
    )
    controller, overlay, store = _controller(
        tmp_path,
        notes=["analyze auth"],
        project_prompt_service=service,
        project_prompt_thread_runner=queued.append,
    )
    project = store.add_project("Web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"

    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    assert controller.mode == "project"
    assert queued == []

    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert controller.mode == "project"
    assert queued == []

    menu = controller._render_project_menu()
    _assert_key_grid(menu, (("p", "system prompt"),))
    _assert_key_grid(menu, (("ctrl+p", "system prompt"),))
    assert "clipboard" in menu
    assert "m-system prompt" not in menu

    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    assert controller.mode == "project_prompt"
    assert len(queued) == 1
    service.generate.assert_not_called()
    assert "project system prompt" in overlay.last_update().lower()
    assert "queued" in overlay.last_update().lower()
    assert "0%" in overlay.last_update()




def test_project_menu_ctrl_p_starts_prompt_without_leaving_project_mode(tmp_path):
    """Ctrl+P inside the project submenu starts prompt generation (no-clipboard path)."""
    queued: list[object] = []
    service = MagicMock()
    service.available = True
    service.generate.return_value = MagicMock(
        status="updated",
        path=tmp_path / "notes-repo/project-prompts/web--id.md",
        characters=100,
        detail="",
    )
    controller, overlay, store = _controller(
        tmp_path,
        notes=["analyze auth"],
        project_prompt_service=service,
        project_prompt_thread_runner=queued.append,
    )
    project = store.add_project("Web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"

    controller.handle(_event(ecodes.KEY_P), shift_down=set(), ctrl_down=True)

    assert controller.mode == "project_prompt"
    assert len(queued) == 1
    assert "project system prompt" in overlay.last_update().lower()




def test_project_menu_shift_z_scopes_the_dispatch_run(tmp_path, monkeypatch):
    """Shift+Z on a highlighted project opens the skill stage for it alone."""
    controller, overlay, _store, _launcher = _project_menu_dispatch_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})

    assert controller.mode == "dispatch_prompt"
    text = _project_metric_plain(overlay.last_update())
    assert "dispatch run on web ★? ⑂? — pick skills to run" in text
    assert "enter-launch" in text
    assert "alpha" in text and "beta" in text




def test_project_menu_dispatch_run_launches_the_scoped_project_only(
    tmp_path, monkeypatch
):
    """Enter on the skill stage skips project picking and launches one agent."""
    controller, _overlay, store, launcher = _project_menu_dispatch_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # pick alpha
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.mode == "agent"  # straight to the CLI stage, no projects
    _settle_dispatch_run(controller)

    launcher.assert_called_once()
    prompt = launcher.call_args.args[0][-1]
    web = next(p for p in store.read_projects() if p.name == "web")
    assert web.path in prompt
    assert str(tmp_path / "projects_root" / "api") not in prompt
    assert prompt.startswith(
        skill_invocation("alpha", launcher.call_args.args[0][0])
    )




def test_project_menu_dispatch_run_escape_returns_to_the_project_menu(
    tmp_path, monkeypatch
):
    """Esc backs a scoped run out to the submenu it was launched from."""
    controller, overlay, _store, launcher = _project_menu_dispatch_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "project"
    assert "🏷 project" in overlay.last_update()
    launcher.assert_not_called()




def test_project_menu_dispatch_run_needs_a_repo_backed_project(
    tmp_path, monkeypatch
):
    """A project with no repository path leaves the submenu untouched."""
    controller, overlay, store, launcher = _project_menu_dispatch_controller(
        tmp_path, monkeypatch
    )
    store.add_project("docs", (1, 2, 3))  # tagged with no repo path
    controller._projects = store.read_projects()
    controller._project_cursor = len(controller._projects) - 1
    controller.handle(_event(ecodes.KEY_Z), shift_down={ecodes.KEY_LEFTSHIFT})

    assert controller.mode == "project"
    assert "dispatch run" not in overlay.last_update()
    launcher.assert_not_called()




def test_project_menu_merge_right_selects_destination(tmp_path):
    """Route Right to destination selection during a project merge.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, store = _controller(tmp_path, notes=["task"])
    store.add_project("alpha", (1, 2, 3))
    store.add_project("beta", (4, 5, 6))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert controller._pending_project_merge["stage"] == "pick_dest"
    controller._pick_project_merge_destination = MagicMock(return_value=(False, None, None))
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    controller._pick_project_merge_destination.assert_called_once_with()
    print(None)
