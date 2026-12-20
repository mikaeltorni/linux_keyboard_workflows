"""Tests for test_notes_mode: f1 scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_f1_from_project_menu_opens_main_sheet_and_restores(tmp_path):
    """Verify the requested F1 interaction.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"
    assert "project" in overlay.last_update().lower()

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "help"
    _wait_help_render(controller)
    _assert_main_help_sheet(overlay.last_update())
    _assert_help_documents("Left Alt+Enter", "skip walkthrough")
    _assert_help_documents("P then Right Ctrl+1…9 / 0", "set project workspace 1–10")
    assert controller._help_return_mode == "project"

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "project"
    assert "project" in overlay.last_update().lower()
    assert controller._help_return_mode is None
    print(None)




def test_f1_from_tag_filter_calendar_and_agent_menus_restores_origin(tmp_path):
    """Verify the requested F1 interaction.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    cases = (
        (ecodes.KEY_G, {"shift_down": _SHIFT}, "tag", "tag"),
        (ecodes.KEY_S, {"shift_down": set()}, "filter", "filter"),
        (ecodes.KEY_C, {"shift_down": set()}, "calendar", "📅"),
        (ecodes.KEY_U, {"shift_down": set()}, "agent", "configure note"),
    )
    for open_code, open_kwargs, expected_mode, origin_marker in cases:
        controller.mode = "view"
        controller.overlay.update(controller._render_view())
        controller.handle(_event(open_code), **open_kwargs)
        assert controller.mode == expected_mode, expected_mode

        controller.handle(_event(HELP_KEYCODE), shift_down=set())
        assert controller.mode == "help", expected_mode
        _wait_help_render(controller)
        _assert_main_help_sheet(overlay.last_update())
        assert controller._help_return_mode == expected_mode

        # Esc closes help the same way F1 does and restores the origin menu.
        controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
        assert controller.mode == expected_mode, expected_mode
        assert origin_marker.lower() in overlay.last_update().lower(), expected_mode
    print(None)




def test_f1_from_event_editor_opens_main_sheet_and_restores_event(tmp_path):
    """The modal date popup keeps ownership until it is explicitly closed."""
    controller, overlay, store = _controller(tmp_path, notes=["meeting"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "event"

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "event"
    assert controller._date_editor_popup is not None
    assert "event date" in overlay.last_update().lower()




def test_f1_does_not_steal_keys_from_compose_text_entry(tmp_path):
    """Compose is free-text: F1 must not open the help sheet while typing."""
    controller, overlay, _ = _controller(tmp_path, notes=["existing"])
    controller.open_for_trigger(ecodes.KEY_LEFT)
    assert controller.mode == "compose"
    before = overlay.last_update()

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "compose"
    assert "NOTES HOTKEYS" not in (overlay.last_update() or "")
    # Overlay may redraw, but help mode must not have been entered.
    assert controller._help_return_mode is None
    assert before is not None




def test_f1_from_view_still_opens_and_restores_browse(tmp_path):
    """Verify the requested F1 interaction.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.mode == "view"

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "help"
    _wait_help_render(controller)
    _assert_main_help_sheet(overlay.last_update())

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "view"
    assert "task" in overlay.last_update()
    print(None)





def test_f1_open_returns_while_help_render_is_delayed(tmp_path, monkeypatch):
    """Keep Notes F1 responsive while a background help render is delayed.

    Parameters: tmp_path - isolated notes directory; monkeypatch - worker replacement.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")
    from threading import Event, Thread

    controller, _overlay, _store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    started, release, finished = Event(), Event(), Event()
    workers = []

    def delayed_start(request, results, wakeup):
        """Start a controlled worker that waits until released by the test.

        Parameters: request - render settings; results - result queue; wakeup - completion callback.
        Returns: the started test worker.
        """
        print(f"request={request}, results={results}, wakeup={wakeup}")
        def run():
            """Publish the test page after the test releases the worker.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            started.set()
            release.wait(3)
            results.put({"text": "delayed help", "pages": 1})
            wakeup()
            finished.set()
            print(None)
        worker = Thread(target=run, daemon=True)
        workers.append(worker)
        worker.start()
        print(worker)
        return worker

    returned = Event()

    def press_f1():
        """Send F1 and signal that its input handler returned.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        controller.handle(_event(HELP_KEYCODE), shift_down=set())
        returned.set()
        print(None)

    monkeypatch.setattr("src.hotkey.help_worker.start_help_render", delayed_start)
    input_thread = Thread(target=press_f1, daemon=True)
    input_thread.start()
    try:
        assert started.wait(1), "F1 did not start the help render"
        assert returned.wait(0.5), "F1 input waited for the help render"
        assert controller.mode == "help"
    finally:
        release.set()
        input_thread.join(timeout=3)
        for worker in workers:
            worker.join(timeout=3)
    assert finished.wait(1)
    print(None)




@pytest.mark.parametrize("origin", ["project", "codex_instance"])
def test_f1_restores_picker_without_synchronous_output(tmp_path, monkeypatch, origin):
    """Restore an open project or CX picker without printing on the input thread.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing output; origin - picker to restore.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} origin={origin}")
    import builtins
    import threading

    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path / "tracker"))
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    store.add_project("project", (1, 2, 3))
    controller._codex_instance_rows = lambda: [{"id": 1}, {"id": 2}]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P if origin == "project" else ecodes.KEY_RIGHTBRACE), shift_down=set())
    assert controller.mode == origin
    before_help = overlay.last_update()
    original_print = builtins.print
    input_thread = threading.current_thread()
    reject_input_print = lambda *args, **kwargs: (  # noqa: E731
        (_ for _ in ()).throw(AssertionError("F1 picker restore attempted synchronous output"))
        if threading.current_thread() is input_thread else original_print(*args, **kwargs)
    )
    with monkeypatch.context() as patch:
        patch.setattr(builtins, "print", reject_input_print)
        if origin == "project":
            patch.setattr(store, "read_workspace_placements", lambda: (_ for _ in ()).throw(AssertionError("F1 restore read workspace placements")))
        controller.handle(_event(HELP_KEYCODE), shift_down=set())
        assert controller.mode == "help"
        controller.handle(_event(HELP_KEYCODE), shift_down=set())
        assert controller.mode == origin
        assert overlay.last_update() == before_help
    print(None)
