"""Tests for test_notes_mode: misc5 scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_current_workspace_in_progress_tasks_are_pinned_to_the_top(tmp_path):
    """This desktop's In Progress work leads the block, closed by the rule."""
    from src.overlay.notes_display import WORKSPACE_TOP_RULE_MARKER

    controller, _overlay, _store = _workspace_top_setup(tmp_path, workspace=2)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ):
        controller.open_for_trigger(ecodes.KEY_DOWN)

    assert [entry.text for entry in controller.in_progress_entries] == [
        "mine",
        "theirs",
    ]
    assert controller._workspace_top_count == 1
    lines = controller._render_view().split("\n")
    rule_index = lines.index(WORKSPACE_TOP_RULE_MARKER)
    mine_index = next(i for i, line in enumerate(lines) if "mine" in line)
    theirs_index = next(i for i, line in enumerate(lines) if "theirs" in line)
    assert mine_index < rule_index < theirs_index




def test_no_workspace_top_rule_when_every_task_is_on_this_workspace(tmp_path):
    """A rule at the very bottom of the block would separate nothing."""
    from src.overlay.notes_display import WORKSPACE_TOP_RULE_MARKER

    controller, _overlay, _store = _workspace_top_setup(tmp_path, workspace=2)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=3
    ):
        controller.open_for_trigger(ecodes.KEY_DOWN)

    # Workspace 3 owns "theirs" only... every other task is foreign, so the
    # single match still splits the block; workspace 9 owns nothing at all.
    assert controller._workspace_top_count == 1
    controller._session_workspace = 9
    controller._reload_active_lists()
    assert controller._workspace_top_count == 0
    assert WORKSPACE_TOP_RULE_MARKER not in controller._render_view()




def test_unknown_workspace_leaves_the_in_progress_order_untouched(tmp_path):
    """A failed desktop lookup never reorders the list."""
    controller, _overlay, _store = _workspace_top_setup(tmp_path, workspace=2)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=None
    ):
        controller.open_for_trigger(ecodes.KEY_DOWN)

    assert controller._workspace_top_count == 0
    untouched = [
        entry.text
        for entry in controller.in_progress_store.read_entries_sorted()
    ]
    assert [entry.text for entry in controller.in_progress_entries] == untouched




def test_project_codex_picker_sets_default_and_returns_to_project(tmp_path):
    """Project ¨ reuses the picker and changes only project metadata."""
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    project = store.add_project("web", (10, 20, 30))
    controller._codex_instance_rows = lambda: [{"id": 1}, {"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHTBRACE), shift_down=set())
    assert controller.mode == "codex_instance"
    assert "project" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_2), shift_down=set())
    assert controller.mode == "project"
    assert store.read_projects()[0].agent_codex_instance == 2
    assert store.read_entries_sorted()[0].agent_codex_instance is None
    assert "CX2" in notes_overlay_markup(overlay.last_update())[0]
    controller.handle(_event(ecodes.KEY_RIGHTBRACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_0), shift_down=set())
    assert store.read_projects()[0].agent_codex_instance is None
    controller.handle(_event(ecodes.KEY_F1), shift_down=set())
    assert controller.mode == "help"
    assert any(e.keys == "P then ¨" for section in HELP_SECTIONS for e in section.entries)




@pytest.mark.parametrize("project_menu", [False, True])
def test_project_cx_fallback_changes_only_matching_selected_task(tmp_path, project_menu):
    controller, _, store = _controller(tmp_path)
    project = store.add_project("web", (10, 20, 30))
    store.add("target", project=project.id, agent_harness="oa", agent_model="stealth/ox-alpha")
    store.add("other", project=project.id, agent_harness="oa", agent_model="stealth/ox-alpha")
    controller._codex_instance_rows = lambda: [{"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    selected = controller._entry_at_unified_index(controller.cursor)
    other = next(e for e in store.read_entries_sorted() if e.id != selected.id)
    controller._marked_ids = {selected.id, other.id}
    if project_menu:
        controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    rows = {e.id: e for e in store.read_entries_sorted()}
    assert rows[selected.id].agent_harness == "ca"
    assert rows[other.id].agent_harness == "oa"
    assert store.read_projects()[0].agent_codex_instance == 2
    assert controller.mode == ("project" if project_menu else "view")




def test_project_cx_from_compose_does_not_change_existing_note_model(tmp_path):
    """Project settings opened by a draft never normalize a stale browse row."""
    controller, _, store = _controller(tmp_path)
    project = store.add_project("web", (10, 20, 30))
    store.add("existing", project=project.id, agent_harness="oa", agent_model="stealth/ox-alpha")
    controller._codex_instance_rows = lambda: [{"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller._project_return = "compose"
    controller.handle(_event(ecodes.KEY_RIGHTBRACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down=set())
    assert store.read_projects()[0].agent_codex_instance == 2
    assert store.read_entries_sorted()[0].agent_harness == "oa"




def test_nvidia_default_launch_still_uses_its_configured_wrapper(tmp_path):
    """Verify Notes launch behavior with explicit startup instructions.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, *_ = _repo_controller(tmp_path)
    assert controller._build_agent_argv("na", None, "-h", "two words") == [
        "na", "-h", "two words" + STARTUP_SUFFIX,
    ]
    print(None)




def test_global_transfer_hotkey_is_reexported_and_documented():
    """The centralized binding remains visible through notes_mode and F1."""
    from src.hotkey.notes_mode import FOCUSED_TRANSFER_KEYCODE

    assert FOCUSED_TRANSFER_KEYCODE == ecodes.KEY_F6
    assert any(
        entry.keys == "F6 (console)"
        for section in HELP_SECTIONS
        for entry in section.entries
    )




def test_stopped_batch_hotkey_is_reexported_and_documented():
    """The Nordic Ä key is centralized and appears in the help catalog."""
    from src.hotkey.notes_mode import STOPPED_BATCH_TRANSFER_KEYCODE

    assert STOPPED_BATCH_TRANSFER_KEYCODE == ecodes.KEY_F7
    assert any(
        entry.keys == "F7 (console)"
        for section in HELP_SECTIONS
        for entry in section.entries
    )




def test_global_prompt_history_hotkey_is_reexported_and_documented():
    """The F8 binding appears in both the keymap re-export and F1 catalog."""
    from src.hotkey.notes_mode import FOCUSED_PROMPT_HISTORY_KEYCODE

    assert FOCUSED_PROMPT_HISTORY_KEYCODE == ecodes.KEY_F8
    assert any(
        entry.keys == "F8 (console)"
        for section in HELP_SECTIONS
        for entry in section.entries
    )
    assert any(
        entry.keys == "Ctrl+↑/↓ (history)" and "message" in entry.action
        for section in HELP_SECTIONS
        for entry in section.entries
    )




def test_empty_notes_list_can_open_and_hold_github_activity_log(tmp_path):
    """P then L remains usable when no note is visible in the browse list."""
    from src.hotkey.notes_keymap import PROJECT_ACTIVITY_LOG_KEYCODE

    controller, overlay, _store = _controller(tmp_path, notes=[])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.active
    assert controller.mode == "project"

    controller.handle(_event(PROJECT_ACTIVITY_LOG_KEYCODE), shift_down=set())
    assert controller.active
    assert controller.mode == "github_activity"
    assert "GitHub activity" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "github_activity"
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert controller.mode == "project"




def test_footer_counts_primary_branches_in_totals_and_project_badges(tmp_path):
    """Show only primary pending work throughout the footer; preserve detail counts.

    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    repo = tmp_path / "footer-repo"
    repo.mkdir()
    for args in (
        ("init", "-b", "main"),
        ("config", "user.name", "Test"),
        ("config", "user.email", "test@example.invalid"),
        ("commit", "--allow-empty", "-m", "base"),
        ("update-ref", "refs/remotes/origin/main", "HEAD"),
        ("commit", "--allow-empty", "-m", "primary"),
        ("switch", "-c", "side"),
        ("commit", "--allow-empty", "-m", "side"),
    ):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    project = store.add_project("example", (10, 20, 30))
    store.set_project_path(project.id, str(repo))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        controller.overlay.update(controller._render_view())
        text = overlay.last_update()
        if "unpushed 1 | 0" in text and "(1)" in text:
            break
        time.sleep(0.01)
    assert "unpushed 1 | 0" in text
    assert "(1)" in text
    assert "(2)" not in text
    assert controller._project_unpushed_cache.peek(repo) == 2
    print(None)




def test_binding_a_session_refreshes_the_visible_note_without_a_keypress(tmp_path, monkeypatch):
    """Refresh the selected row after the background binding is saved.

    Parameters: tmp_path - isolated notes directory; monkeypatch - isolated ACC payload.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: {
        "providers": [{"agents": [{"session_id": "a", "tmux_name": "acc-a", "title": "Research agent"}]}]
    })
    controller, overlay, _store = _controller(tmp_path, notes=["dependent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.drain_agent_monitor_refresh()
    assert "Research agent" in overlay.last_update()
    print(None)




@pytest.mark.parametrize("unavailable", [False, True])
def test_add_cline_low_preset_with_unavailable_project_filter(tmp_path, unavailable):
    """Add Cline low while preserving a filter for a project unavailable here.

    Parameters: tmp_path - isolated notes directory; unavailable - whether filters refer to unavailable resources.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, unavailable={unavailable}")
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    first = store.add_agent_preset("ca", "gpt-6-astra", "high")
    last = store.add_agent_preset("ga", "grok-4.5", None)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    controller.handle(_event(ecodes.KEY_4), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._agent_stage == "effort"
    document = json.loads(store.path.read_text())
    if unavailable:
        document["version"] = 999
        document["future_field"] = {"keep": True}
        document["browse_filters"]["projects"] = ["remote-project"]
        document["browse_filters"]["tags"] = ["remote-tag"]
        document["browse_filters"]["groups"] = ["remote-group"]
        document["browse_filters"]["future"] = ["keep"]
        store.path.write_text(json.dumps(document))
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    presets = store.read_agent_presets()
    assert [p.id for p in presets][::2] == [first.id, last.id]
    assert (presets[1].harness, presets[1].model, presets[1].effort) == ("cla", "cline-pass/glm-5.2", "low")
    saved = json.loads(store.path.read_text())
    assert saved["browse_filters"] == document["browse_filters"]
    if unavailable:
        assert saved["version"] == 999
        assert saved["future_field"] == {"keep": True}
    assert controller.mode == "agent_presets"
    assert "cline-pass/glm-5.2" in overlay.last_update()
    print(None)




def test_malformed_browse_filter_is_rejected_without_changing_presets(tmp_path):
    """Reject malformed filter data while leaving the isolated document unchanged.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    _controller_instance, _overlay, store = _controller(tmp_path, notes=["task"])
    store.add_agent_preset("ca", "gpt-6-astra", "high")
    document = json.loads(store.path.read_text())
    document["browse_filters"]["projects"] = [42]
    store.path.write_text(json.dumps(document))
    before = store.path.read_bytes()
    with pytest.raises(ValueError, match="browse_filters.projects.*string list"):
        store.add_agent_preset("cla", "cline-pass/glm-5.2", "low")
    assert store.path.read_bytes() == before
    print(None)




def test_cx_picker_is_discoverable_through_real_f1_search(tmp_path):
    """Find the CX shortcut in F1 and open the picker after closing help.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller._codex_instance_rows = lambda: [{"id": 1}, {"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    _type(controller, "override")
    _wait_help_render(controller)
    text = overlay.last_update()
    assert "¨ then 1…9 / 0" in text
    assert "Codex account" in text and "override" in text
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "view"
    controller.handle(_event(ecodes.KEY_RIGHTBRACE), shift_down=set())
    assert controller.mode == "codex_instance"
    assert [row["id"] for row in controller._codex_instance_picker["rows"]] == [1, 2]
    assert "Codex account override" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    print(None)




def test_real_f1_worker_renders_and_filters_catalog(tmp_path):
    """Render and search the actual F1 catalog through the isolated worker.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    import time

    controller, overlay, _store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    def wait_for_render():
        """Wait for the current background help request to finish.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        deadline = time.monotonic() + 5
        while controller._async_help_view._running and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not controller._async_help_view._running, "help render did not finish"
        print(None)

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    wait_for_render()
    assert "NOTES HOTKEYS" in overlay.last_update()
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    for code in (ecodes.KEY_A, ecodes.KEY_G, ecodes.KEY_E, ecodes.KEY_N, ecodes.KEY_T):
        controller.handle(_event(code), shift_down=set())
    wait_for_render()
    assert "Search: agent" in overlay.last_update()
    assert controller.mode == "help"
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "view"
    print(None)




def test_parked_f1_restores_through_background_renderer(tmp_path):
    """Reopen a parked help screen and receive a fresh rendered page.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    _wait_help_render(controller)
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set(), ctrl_down=True)
    assert not controller.active
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.mode == "help"
    _wait_help_render(controller)
    assert "NOTES HOTKEYS" in overlay.last_update()
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "view"
    print(None)




@pytest.mark.parametrize(
    ("keycode", "priority"),
    [(ecodes.KEY_H, "high"), (ecodes.KEY_M, "medium"), (ecodes.KEY_L, "low")],
)
def test_documented_ctrl_priority_chords_change_selected_note(tmp_path, keycode, priority):
    """Verify each documented Ctrl priority chord through the Notes controller.

    Parameters: tmp_path - isolated notes directory; keycode - pressed evdev key; priority - expected priority.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, keycode={keycode}, priority={priority}")
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(keycode), shift_down=set(), ctrl_down=True)
    assert store.read_entries_sorted()[0].priority == priority
    _assert_help_documents("Ctrl+H / M / L (list)", "high / medium / low priority")
    print(None)




@pytest.mark.parametrize(("keycode", "start", "expected"), [(ecodes.KEY_LEFT, 7, 4), (ecodes.KEY_F, 4, 5)])
def test_date_phrase_extra_cursor_keys(tmp_path, keycode, start, expected):
    """Route the date phrase's additional Ctrl cursor shortcuts.

    Parameters: tmp_path - isolated notes directory; keycode - input key; start - initial cursor; expected - resulting cursor.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, keycode={keycode}, start={start}, expected={expected}")
    controller, _, _ = _open_event_popup(tmp_path)
    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    controller._date_phrase_editor.reset("one two")
    controller._date_phrase_editor.cursor = start
    controller.handle(_event(keycode), shift_down=set(), ctrl_down=True)
    assert controller._date_phrase_editor.cursor == expected, keycode
    print(None)




def test_compose_notification_key_needs_deadline_or_notify_before(tmp_path):
    """Ignore Ctrl+N when the draft has no applicable time setting.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    before = controller._compose_notify
    controller.handle(_event(ecodes.KEY_N), shift_down=set(), ctrl_down=True)
    assert controller._deadline_value is None
    assert controller._notify_before_value is None
    assert controller._compose_notify == before
    print(None)




def test_project_one_agent_uses_configured_key(tmp_path, monkeypatch):
    """Route the configured one-agent chord through the public project menu.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing the key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_input

    monkeypatch.setattr(notes_mode_input, "CANNOT_ONE_AGENT_KEYCODE", ecodes.KEY_F13)
    controller, _, store = _controller(tmp_path, notes=["task"])
    project = store.add_project("project", (1, 2, 3))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"
    controller._toggle_project_cannot_one_agent = MagicMock(return_value=(False, None, None))
    controller.handle(_event(ecodes.KEY_F13), shift_down=set(), ctrl_down=True)
    controller._toggle_project_cannot_one_agent.assert_called_once_with(project.id)
    print(None)




@pytest.mark.parametrize("keycode", [ecodes.KEY_ESC, ecodes.KEY_LEFT])
def test_image_manager_and_confirmation_cancel_keys(tmp_path, keycode):
    """Cancel image removal and close the manager with its documented keys.

    Parameters: tmp_path - isolated notes directory; keycode - cancellation key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} keycode={keycode}")
    controller, _, store = _controller(tmp_path, notes=["card"], confirm_overlay=RecordingOverlay())
    entry = store.read_entries_sorted()[0]
    image_name = "b" * 32 + ".png"
    assert store.add_image_by_id(entry.id, image_name)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_I), shift_down=set())
    assert controller.mode == "images"
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.mode == "image_confirm"
    controller.handle(_event(keycode), shift_down=set())
    assert controller.mode == "images"
    assert store.read_entries_sorted()[0].images == [image_name]
    controller.handle(_event(keycode), shift_down=set())
    assert controller.mode == "view"
    print(None)




@pytest.mark.parametrize("keycode", [ecodes.KEY_ENTER, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE])
def test_untagged_agent_prompt_selects_project_or_cancels(tmp_path, keycode):
    """Route the untagged prompt keys without launching an agent.

    Parameters: tmp_path - isolated notes directory; keycode - prompt key to exercise.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} keycode={keycode}")
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    note_id = store.read_entries_sorted()[0].id
    controller._pending_agent_untagged = {"id": note_id}
    controller._enter_agent_project_picker = MagicMock(return_value=(False, None, None))
    assert controller.handle(_event(keycode), shift_down=set()) == (False, None, None)
    assert controller._pending_agent_untagged is None
    if keycode == ecodes.KEY_ENTER:
        controller._enter_agent_project_picker.assert_called_once_with(note_id)
    else:
        controller._enter_agent_project_picker.assert_not_called()
    assert store.read_newest_first() == ["task"]
    print(None)




@pytest.mark.parametrize("mode,running_name", [("project_export", "_project_export_running"), ("project_prompt", "_project_prompt_running")])
def test_project_progress_backspace_and_finished_enter_return(tmp_path, mode, running_name):
    """Return from project progress with Backspace or Enter after completion.

    Parameters: tmp_path - isolated notes directory; mode - project progress screen; running_name - running flag attribute.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} mode={mode} running_name={running_name}")
    controller, _, store = _controller(tmp_path, notes=["task"])
    store.add_project("project", (1, 2, 3))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.mode = mode
    setattr(controller, running_name, True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == mode
    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    assert controller.mode == "project"
    controller.mode = mode
    setattr(controller, running_name, False)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "project"
    print(None)




def test_original_restore_backspace_cancels(tmp_path):
    """Cancel original-text restoration without changing the note.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._pending_original_restore = {"id": store.read_entries_sorted()[0].id, "store": store}
    assert controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set()) == (False, None, None)
    assert controller._pending_original_restore is None
    assert store.read_newest_first() == ["task"]
    print(None)




def test_clipboard_clone_phrase_reaches_f1_help(tmp_path):
    """Find the clipboard clone phrase through the F1 overlay.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    _type(controller, "gcl")
    _wait_help_render(controller)
    assert "§gcl" in overlay.last_update()
    print(None)




def test_review_return_chord_is_documented_on_the_f1_help_screen(tmp_path):
    """Find the review return shortcut through F1 search.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    _type(controller, "return to review")
    _wait_help_render(controller)
    assert "Super+J" in overlay.last_update()
    assert "agent" in overlay.last_update()
    assert "return to review" in overlay.last_update()
    print(None)




def test_review_subject_help(tmp_path):
    """Find review paging through F1 search.
    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    _type(controller, "commit subjects")
    _wait_help_render(controller)
    assert "Tab (review)" in overlay.last_update()
    print(None)




def test_find_cli_review_arrows(tmp_path):
    """Find worktree switching on the rendered F1 page.
    Parameters: tmp_path - temporary Notes store.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    _type(controller, "cli worktrees")
    _wait_help_render(controller)
    assert "Ctrl+↑ / Ctrl+↓" in overlay.last_update()
    print(None)




def test_find_decline_file(tmp_path):
    """Find the file revert action through F1 search.
    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"{tmp_path=}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    _type(controller, "decline file")
    _wait_help_render(controller)
    assert "D (review)" in overlay.last_update()
    print(None)
