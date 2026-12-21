"""Shared helpers for tests/test_notes_mode_*.py (split from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401



def _help_catalog_text() -> str:
    """Flatten the F1 hotkey help catalog into one searchable string."""
    return "\n".join(
        "\n".join([section.title] + [f"{e.keys} {e.action}" for e in section.entries])
        for section in HELP_SECTIONS
    )




def _wait_help_render(controller):
    """Wait for the current asynchronous F1 render in a temporary test session.

    Parameters: controller - notes controller owning the worker.
    Returns: None.
    """
    print(f"controller={object.__repr__(controller)}")
    import time
    deadline = time.monotonic() + 5
    while controller._async_help_view._running and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not controller._async_help_view._running, "help render did not finish"
    print(None)




def _assert_help_documents(*needles: str) -> None:
    """Assert each fragment appears in the categorized F1 help catalog.

    Keys that used to be crammed into the toolbar hint line now live on the
    F1 help screen, so their coverage is asserted here instead.
    """
    catalog = _help_catalog_text()
    for needle in needles:
        assert needle in catalog, f"missing {needle!r} in the F1 help catalog"




class RecordingOverlay:
    """Overlay double recording lifecycle and text calls in order."""

    def __init__(self):
        self.calls = []

    def show(self, initial_text="", centered=False):
        self.calls.append(("show", initial_text, centered))

    def update(self, text):
        self.calls.append(("update", text))

    def hide(self):
        self.calls.append(("hide",))

    def set_color(self, color):
        self.calls.append(("set_color", color))

    def last_update(self):
        for call in reversed(self.calls):
            if call[0] == "update":
                return call[1]
        return None

    @property
    def updates(self):
        """All update texts in call order."""
        return [call[1] for call in self.calls if call[0] == "update"]




def _event(code, value=1):
    event = MagicMock()
    event.type = ecodes.EV_KEY
    event.code = code
    event.value = value
    return event




class WorkflowRecordingOverlay(RecordingOverlay):
    """Recording overlay that also implements set_position for workflow toasts."""

    def set_position(self, position):
        self.calls.append(("set_position", position))

    def present_corner_toast(self, text, *, corner="top-right", color=None):
        if color:
            self.calls.append(("set_color", color))
        self.set_position(corner)
        self.update(text)




def _workflow_notifier():
    return WorkflowNotifier(WorkflowRecordingOverlay(), hide_seconds=0.2)




def _controller(
    tmp_path,
    notes=(),
    in_progress=(),
    blocked=(),
    scheduled=(),
    history=(),
    done=(),
    with_done_store=True,
    with_in_progress_store=True,
    with_blocked_store=True,
    with_scheduled_store=True,
    workflow_notifier=None,
    clipboard_manager=None,
    copy_notifier=None,
    confirm_overlay=None,
    image_manager=None,
    model_catalog_path=None,
    model_catalog_save_runner=None,
    project_prompt_service=None,
    project_prompt_thread_runner=None,
    project_export_compress_service=None,
    project_export_thread_runner=None,
    job_coordinator=None,
    goal_refinement_service=None,
    goal_refinement_thread_runner=None,
    brain_dump_service=None,
    brain_dump_thread_runner=None,
    project_rename_service=None,
    project_rename_thread_runner=None,
    notes_backup=None,
    review_controller=None,
):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    for note in notes:
        store.add(note)
    in_progress_store = None
    if with_in_progress_store:
        in_progress_store = NotesStore(path=path, collection="in_progress_notes")
        for note in in_progress:
            in_progress_store.add(note)
    blocked_store = None
    if with_blocked_store:
        blocked_store = NotesStore(path=path, collection="blocked_notes")
        for note in blocked:
            blocked_store.add(note)
    scheduled_store = None
    if with_scheduled_store:
        scheduled_store = NotesStore(path=path, collection="scheduled_notes")
        for note in scheduled:
            scheduled_store.add(note)
    history_store = NotesStore(path=path, collection="used_notes", max_entries=200)
    for note in history:
        history_store.add(note)
    # When a done store is configured, Home surfaces the done view; the used
    # history is only reachable from Home when no done store exists.
    done_store = None
    if with_done_store:
        done_store = NotesStore(path=path, collection="done_notes", max_entries=200)
        for note in done:
            done_store.add(note)
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=overlay,
        in_progress_store=in_progress_store,
        blocked_store=blocked_store,
        scheduled_store=scheduled_store,
        history_store=history_store,
        done_store=done_store,
        workflow_notifier=workflow_notifier,
        clipboard_manager=clipboard_manager,
        copy_notifier=copy_notifier,
        confirm_overlay=confirm_overlay,
        image_manager=image_manager,
        model_catalog_path=model_catalog_path,
        model_catalog_save_runner=model_catalog_save_runner,
        project_prompt_service=project_prompt_service,
        project_prompt_thread_runner=project_prompt_thread_runner,
        project_export_compress_service=project_export_compress_service,
        project_export_thread_runner=project_export_thread_runner,
        job_coordinator=job_coordinator,
        goal_refinement_service=goal_refinement_service,
        goal_refinement_thread_runner=goal_refinement_thread_runner,
        brain_dump_service=brain_dump_service,
        brain_dump_thread_runner=brain_dump_thread_runner,
        project_rename_service=project_rename_service,
        project_rename_thread_runner=project_rename_thread_runner,
        notes_backup=notes_backup,
        review_controller=review_controller,
        session_open_thread_runner=lambda target: target(),
        # Run the duplicate scan inline so renders are deterministic; the app
        # injects a real worker thread.
        live_dupe_thread_runner=lambda target: target(),
    )
    return controller, overlay, store




def _type(controller, text):
    reverse = {char: code for code, char in _TYPING_KEYS.items()}
    for char in text:
        controller.handle(_event(reverse[char]), shift_down=set())




class _QueuedGoalRefinementService:
    """Return queued clarification/final results from background test workers."""

    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def generate(self, **kwargs):
        self.calls.append(kwargs)
        callback = kwargs["progress_callback"]
        callback(GoalRefinementProgress(55, "Qwen Flash is improving the selected notes…"))
        return self.results.pop(0)




class _FakeResetProvider:
    """Test double for ResetScheduleProvider returning a fixed reset instant."""

    def __init__(self, reset_at=None, cli_map=None):
        self._reset_at = reset_at
        self._cli_map = cli_map or {
            "ca": "codex",
            "cca": "claude_code",
            "ga": "grok",
            "oa": "openrouter",
        }

    def installed(self):
        return True

    def cli_for_harness(self, harness):
        return self._cli_map.get(harness or "")

    def next_reset_for(self, harness, now=None, codex_instance=None):
        self.last_codex_instance = codex_instance
        return self._reset_at




def _open_and_press_r(controller):
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_R), shift_down=set())




def _arming_status(path, now):
    """Write a snapshot where CX1 resets in 1h and CX3's week resets in 4h."""
    cx1_reset = int(now.timestamp()) + 3600
    cx3_week = int(now.timestamp()) + 4 * 3600
    path.write_text(
        json.dumps(
            {
                "clis": {
                    "codex": {
                        "selected": 1,
                        "windows": [
                            {"label": "5h", "used_percent": 100, "resets_at": cx1_reset}
                        ],
                        "instances": [
                            {
                                "id": 1,
                                "selected": True,
                                "windows": [
                                    {
                                        "label": "5h",
                                        "used_percent": 100,
                                        "resets_at": cx1_reset,
                                    }
                                ],
                            },
                            {
                                "id": 2,
                                "windows": [
                                    {
                                        "label": "5h",
                                        "used_percent": 0,
                                        "resets_at": int(now.timestamp()) + 900,
                                    }
                                ],
                            },
                            {
                                "id": 3,
                                "windows": [
                                    {
                                        "label": "5h",
                                        "used_percent": 0,
                                        "resets_at": int(now.timestamp()) + 1800,
                                    },
                                    {
                                        "label": "week",
                                        "used_percent": 100,
                                        "resets_at": cx3_week,
                                    },
                                ],
                            },
                        ],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    return cx3_week




def _assert_scheduled_at(controller, reset_epoch):
    scheduled = controller.scheduled_store.read_entries_sorted()
    assert len(scheduled) == 1
    expected = datetime.fromtimestamp(reset_epoch, tz=timezone.utc).replace(
        second=0, microsecond=0
    ) + timedelta(minutes=1)
    assert abs((scheduled[0].schedule_due_at() - expected).total_seconds()) < 5




def _index_of(store, text):
    """Return the active-list index of the note whose text is ``text``."""
    return next(
        index
        for index, entry in enumerate(store.read_entries_sorted())
        if entry.text == text
    )




class _CompletionReviewOpener:
    """Capture notes-list completion reviews without touching Git or notes."""

    def __init__(self):
        self.opened = []
        self.on_close = None

    def open_for_note(self, note_id, *, on_close):
        self.opened.append(note_id)
        self.on_close = on_close
        return False, None, None




# -- Compose project quick-assign (Ctrl+1-0) ---------------------------------


def _add_projects(store, *names):
    """Create projects directly in the store with distinct colors."""
    for index, name in enumerate(names):
        store.add_project(name, (index * 30 % 256, (index * 60 + 40) % 256, (index * 90 + 80) % 256))




def _expanded_overlay(text: str, width: int = 120) -> str:
    """Return overlay text with catalog payload lines packed into columns.

    The compose catalogs ship as a single encoded payload line that only the
    GTK helper can size, so tests run the display formatter to see the rows the
    user actually reads.

    Args:
        text: Raw overlay body as the controller rendered it.
        width: Character budget the helper is pretending to have.

    Returns:
        The formatted overlay body.
    """
    from src.overlay.notes_display import format_notes_overlay_text

    return format_notes_overlay_text(text, width)




def _project_metric_plain(text: str) -> str:
    """Strip invisible color delimiters to assert what a project row displays."""
    from src.overlay.notes_display import (
        FORK_FG_END,
        FORK_FG_MARKER,
        STAR_FG_END,
        STAR_FG_MARKER,
    )

    for marker in (STAR_FG_MARKER, STAR_FG_END, FORK_FG_MARKER, FORK_FG_END):
        text = text.replace(marker, "")
    return text




# -- LCtrl / RCtrl project banks (1–10 / 11–20) --------------------------------


def _twenty_project_names():
    """Return twenty distinct project names for full L/R Ctrl bank coverage."""
    return tuple(f"p{i:02d}" for i in range(20))




def _long_note(prefix: str = "x") -> str:
    """Return a note far longer than narrow test wrap widths."""
    return prefix + "a" * 72




def _wrapped_note_body(shipped: str) -> str:
    """Concatenate marker and continuation/list row bodies from shipped text."""
    return "".join(
        line[2:] for line in shipped.splitlines() if line[:2] in ("▶ ", "  ")
    )




def _selected_line(rendered: str) -> str:
    """Return the selected overlay row with any trailing age run stripped.

    The last-edited age column is padded on at render time, so tests that
    compare the selected row against literal note text must not see it.

    Args:
        rendered: Full overlay payload text.

    Returns:
        The ``▶ `` row without its right-aligned age suffix or padding.
    """
    for line in _row_bodies(rendered):
        if line.startswith("▶ "):
            return line
    raise AssertionError("no selected row in render")




def _visible_width(line: str) -> int:
    """Return the on-screen character count of one rendered overlay line.

    The age-column markers are zero-width control codepoints that GTK strips
    before display, so they must not count against the wrap budget.

    Args:
        line: One rendered overlay line.

    Returns:
        Number of characters the user actually sees.
    """
    from src.overlay.notes_display import AGE_SUFFIX_END, AGE_SUFFIX_MARKER

    return len(line) - line.count(AGE_SUFFIX_MARKER) - line.count(AGE_SUFFIX_END)




def _row_bodies(rendered: str) -> list[str]:
    """Return the overlay rows with their right-aligned age runs removed.

    Args:
        rendered: Full overlay payload text.

    Returns:
        One entry per rendered line, stripped of the age suffix and the
        padding that right-aligns it.
    """
    from src.overlay.notes_display import split_age_suffix

    return [split_age_suffix(line)[0].rstrip() for line in rendered.splitlines()]




def _shipped_display(rendered: str, *, wrap_char_count: int = _SHIPPED_WRAP) -> str:
    """Return the same string the GTK overlay shows for a narrow wrap width."""
    overlay = _make_reusable_overlay()
    overlay._max_width = _SHIPPED_BASE_WIDTH
    overlay._wrap_char_count = wrap_char_count
    return overlay._wrapped_display_text(rendered)




def _assert_selected_line_visible(
    shipped: str,
    *,
    wrap_char_count: int = _SHIPPED_WRAP,
    monitor_width: int = _SHIPPED_MONITOR,
) -> None:
    overlay = _make_reusable_overlay()
    overlay._max_width = _SHIPPED_BASE_WIDTH
    overlay._wrap_char_count = wrap_char_count
    overlay._pixels_per_char = _PIXELS_PER_CHAR
    overlay._viewport_width_px = monitor_width
    overlay._label.set_text(shipped)
    overlay._content_width_px = overlay._measure_content_width(shipped)
    expected_width = notes_overlay_window_width_px(
        shipped,
        overlay._content_width_px,
        monitor_width,
        pixels_per_char=_PIXELS_PER_CHAR,
    )
    assert overlay.preferred_width() == expected_width
    assert overlay.content_width_px() == required_content_width_px(
        shipped,
        pixels_per_char=_PIXELS_PER_CHAR,
        base_max_width_px=_SHIPPED_BASE_WIDTH,
    )
    assert selected_line_visible_in_viewport(
        shipped,
        pixels_per_char=_PIXELS_PER_CHAR,
        base_max_width_px=_SHIPPED_BASE_WIDTH,
        monitor_width_px=monitor_width,
        horizontal_scroll_offset=0,
    )




def _seed_fable_astra_oa_presets(store):
    """Seed the user's canonical agent-preset catalog order for Ctrl+Super+digit tests.
    Parameters: store - test Notes store.
    Returns: None.
    """
    print("store=<test Notes store>")
    store.add_agent_preset("cca", "fable", "low")
    store.add_agent_preset("ca", "gpt-6-astra", "medium")
    store.add_agent_preset("oa", None, None)
    print(None)




def _assert_hint_tokens(hint: str, tokens: tuple[str, ...]) -> None:
    for token in tokens:
        assert token in hint, f"missing {token!r} in {hint!r}"




def _assert_key_grid(text: str, pairs: tuple[tuple[str, str], ...]) -> None:
    """Assert the projects-menu key catalog lists each ``(key, action)`` pair.

    The catalog renders as aligned columns under the project list, so a pair is
    present when some rendered line holds the key followed by its action label.

    :param text: Full overlay text containing the key catalog block.
    :param pairs: ``(key, action)`` tuples that must appear on one line each.
    """
    lines = text.splitlines()
    for key, action in pairs:
        assert any(
            key in line and action in line and line.index(key) < line.index(action)
            for line in lines
        ), f"missing {key!r} -> {action!r} in {text!r}"




def _assert_main_help_sheet(text: str) -> None:
    """Assert *text* is the shared F1 categorized hotkey catalog body."""
    assert "NOTES HOTKEYS" in text
    # Categories from the shared HELP_SECTIONS catalog must appear.
    assert "OPENING & CLOSING" in text or "NOTE EDITING" in text
    assert "F1" in text




# -- Project tags -----------------------------------------------------------

def _add_project(controller, name="a"):
    """From the project submenu, add a project via a → type name → Enter."""
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, name)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())




def _add_tag(controller, name="a"):
    """From the tag submenu, add a tag via a → type name → Enter."""
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, name)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())




def _add_labeled_project(controller, name, label):
    """From the project submenu, add a project with a name and external label."""
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, name)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # name -> label
    _type(controller, label)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())




def _move_project_cursor_to(controller, *, name: str | None = None, project_id: str | None = None) -> None:
    """Move the projects-menu cursor to the named/id project (bounded)."""
    for _ in range(max(len(controller._projects), 1) + 2):
        current = controller._projects[controller._project_cursor]
        if name is not None and current.name == name:
            return
        if project_id is not None and current.id == project_id:
            return
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    raise AssertionError(f"project not found in menu: name={name!r} id={project_id!r}")




# -- Project/tag menu pagination -------------------------------------------

def _digit_event(page_slot):
    """Return the number-row key event for a 1-based page slot (10 -> KEY_0)."""
    digit_keys = {
        1: ecodes.KEY_1, 2: ecodes.KEY_2, 3: ecodes.KEY_3, 4: ecodes.KEY_4,
        5: ecodes.KEY_5, 6: ecodes.KEY_6, 7: ecodes.KEY_7, 8: ecodes.KEY_8,
        9: ecodes.KEY_9, 10: ecodes.KEY_0,
    }
    return _event(digit_keys[page_slot])




def _add_tags(store, *names):
    """Create tags directly in the store with distinct colors."""
    for index, name in enumerate(names):
        store.add_tag(name, (index * 20 % 256, (index * 50 + 30) % 256, (index * 70 + 60) % 256))




def _switch_filter_category(controller, category: str) -> None:
    target = _FILTER_CATEGORY_INDEX[category]
    guard = 0
    while controller._filter_category != target:
        controller.handle(_event(ecodes.KEY_TAB), shift_down=set())
        guard += 1
        assert guard < 8




def _filter_setup(tmp_path):
    """Three notes with two projects; gamma→aa, beta→bb, alpha untagged."""
    controller, overlay, store = _controller(
        tmp_path, notes=["alpha", "beta", "gamma"]
    )
    pa = store.add_project("aa", (10, 20, 30))
    pb = store.add_project("bb", (40, 50, 60))
    # read_entries_sorted is newest-first: gamma(0), beta(1), alpha(2).
    store.set_project_at(0, pa.id)
    store.set_project_at(1, pb.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    return controller, overlay, store, pa, pb




# -- Group management (Ctrl+G) ----------------------------------------------


def _group_filter_setup(tmp_path):
    """Three notes with two projects; gamma→aa, beta→bb, alpha untagged."""
    controller, overlay, store = _controller(
        tmp_path, notes=["alpha", "beta", "gamma"]
    )
    pa = store.add_project("aa", (10, 20, 30))
    pb = store.add_project("bb", (40, 50, 60))
    store.set_project_at(0, pa.id)
    store.set_project_at(1, pb.id)
    group = store.add_group("aa-group")
    store.toggle_group_project(group.id, pa.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    return controller, overlay, store, pa, pb, group




def _repo_controller(tmp_path, notes=("hi",), in_progress=()):
    """Controller with a projects root holding two git repos and a launcher spy."""
    root = tmp_path / "projects_root"
    (root / "web" / ".git").mkdir(parents=True)
    (root / "api" / "svc" / ".git").mkdir(parents=True)
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    for note in notes:
        store.add(note)
    in_progress_store = NotesStore(path=path, collection="in_progress_notes")
    for note in in_progress:
        in_progress_store.add(note)
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    overlay = RecordingOverlay()
    launcher = MagicMock()
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=overlay,
        in_progress_store=in_progress_store,
        projects_root=str(root),
        agent_launcher=launcher,
    )
    return controller, overlay, store, launcher, root




def _worktree_controller(tmp_path, monkeypatch, worktrees=None, notes=("hi",)):
    """Repo controller with a repo-tagged project and a stubbed worktree list."""
    import src.hotkey.notes_mode as notes_mode_module

    controller, overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=notes
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    import src.hotkey.notes_mode_screens as notes_screens_module

    for module in (notes_mode_module, notes_screens_module):
        monkeypatch.setattr(
            module,
            "list_repo_worktrees",
            lambda repo: list(
                _FAKE_WORKTREES if worktrees is None else worktrees
            ),
        )
    return controller, overlay, store, launcher, root
