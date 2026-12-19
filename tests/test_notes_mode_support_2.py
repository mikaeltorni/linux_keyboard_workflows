"""Shared helpers for tests/test_notes_mode_*.py (split from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401



def _git_repo_with_shared_worktree(tmp_path: Path):
    """Create ``projects/demo`` plus ``projects/.worktrees/demo-wt-feat``."""
    projects = tmp_path / "projects"
    main = projects / "demo"
    main.mkdir(parents=True)
    subprocess.run(
        ["git", "init", "-b", "main"],
        cwd=main,
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Launch Path Test"],
        cwd=main,
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "launch@example.invalid"],
        cwd=main,
        check=True,
        capture_output=True,
        text=True,
    )
    (main / "tracked.txt").write_text("seed\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", "tracked.txt"],
        cwd=main,
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "commit", "-m", "test: seed"],
        cwd=main,
        check=True,
        capture_output=True,
        text=True,
    )
    worktree = projects / ".worktrees" / "demo-wt-feat"
    worktree.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "worktree", "add", "-b", "feat/demo", str(worktree)],
        cwd=main,
        check=True,
        capture_output=True,
        text=True,
    )
    return main.resolve(), worktree.resolve(), projects.resolve()




def _ca_effort_labels(tmp_path, model_flag):
    """Drive a ca note to the effort stage for a given model and return labels."""
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cli
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    models = [flag for _label, flag in controller._agent_options()]
    idx = models.index(model_flag)
    for _ in range(idx):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # model → effort
    return [label for label, _flag in controller._agent_options()]




def _configured_controller(tmp_path, harness="ca", model="gpt-6-astra", effort="high", in_progress=False):
    """Controller whose single note already carries a stored agent config.

    The note is tagged with a project whose repo path is set so Enter/Alt+Enter
    send can promote and launch (repo-less notes stay out of In Progress).
    """
    notes = ("ship it",)
    ip = ("ship it",) if in_progress else ()
    controller, overlay, store, launcher, root = _repo_controller(tmp_path, notes=notes, in_progress=ip)
    target_store = controller.in_progress_store if in_progress else store
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    target_store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=True, priority=None,
        agent_harness=harness, agent_model=model, agent_effort=effort,
    )
    # Metadata update can clear project; re-tag after so the repo gate passes.
    target_store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._reload_active_lists()
    return controller, overlay, store, launcher, root, target_store




def _color_hex(color):
    """Return the 6-digit hex the renderer uses for a (r,g,b) tuple."""
    return "%02x%02x%02x" % color




def _tag_filter_setup(tmp_path):
    """Three notes with two tags; gamma→ta, beta→tb, alpha untagged."""
    controller, overlay, store = _controller(
        tmp_path, notes=["alpha", "beta", "gamma"]
    )
    ta = store.add_tag("aa", (10, 20, 30))
    tb = store.add_tag("bb", (40, 50, 60))
    # read_entries_sorted is newest-first: gamma(0), beta(1), alpha(2).
    store.set_tags_at(0, [ta.id])
    store.set_tags_at(1, [tb.id])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    return controller, overlay, store, ta, tb




def _completion_gauge_in_overlay(overlay) -> str | None:
    """Return the first ``NN% done/total`` gauge substring from the overlay."""
    import re

    text = overlay.last_update()
    match = re.search(r"\d+% \d+/\d+", text)
    return match.group(0) if match else None



# -- Ctrl+C copy to clipboard ----------------------------------------------

class _ClipboardManagerSpy:
    """Clipboard double recording the last written text."""

    def __init__(self):
        self.written = None
        self.calls = []

    def write_text(self, text):
        self.calls.append(text)
        self.written = text
        return True

    def read_text(self):
        return None




class CopyRecordingOverlay(RecordingOverlay):
    """Recording overlay that implements present_corner_toast for copy toasts."""

    def set_position(self, position):
        self.calls.append(("set_position", position))

    def present_corner_toast(self, text, *, corner="top-right", color=None):
        if color:
            self.calls.append(("set_color", color))
        self.set_position(corner)
        self.calls.append(("toast", text))




def _wait_for_copy(clipboard, timeout=1.0):
    """Block until the offloaded copy worker writes the clipboard."""
    import time
    deadline = time.time() + timeout
    while clipboard.written is None and time.time() < deadline:
        time.sleep(0.01)
    return clipboard.written




def _copy_notifier():
    return NotesCopyNotifier(CopyRecordingOverlay(), hide_seconds=0.2)




def _wait_browse_move_cooldown(controller) -> None:
    """Advance past the collection-move cooldown so a fresh press can fire."""
    # Use the shipped constant so tests track policy changes.
    time.sleep(controller._BROWSE_MOVE_COOLDOWN_S + 0.02)




def _full_release_browse_move(controller, code: int, *, shift_down=None) -> None:
    """Release until unmatched press depth is cleared (multi-device needs two)."""
    shift = set() if shift_down is None else shift_down
    # Two value-0 events cover single-device and dual-interface holds.
    controller.handle(_event(code, value=0), shift_down=shift)
    controller.handle(_event(code, value=0), shift_down=shift)




# -- Chain mode (a: pick up, hover, enter to chain) --------------------------

def _select_note(controller, text):
    """Move the browse cursor onto the note with ``text`` (wraps as needed)."""
    for _ in range(len(controller.notes) + 1):
        entry = controller._entry_at_unified_index(controller.cursor)
        if entry is not None and entry.text == text:
            return
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    raise AssertionError(f"note {text!r} not reachable in the browse list")




# --- Ctrl+Alt+Enter chat handoff ----------------------------------------------

def _handoff_controller(tmp_path):
    """Configured in-progress controller with all handoff collaborators faked."""
    controller, _overlay, _store, launcher, root, _target = _configured_controller(
        tmp_path, harness="ca", model="gpt-6-astra", effort="high", in_progress=True
    )
    controller.set_agent_session_provider(lambda note_id: "sess-42")
    controller._chat_capturer = lambda session_id: f"chat of {session_id}"
    controller._handoff_worktree_factory = lambda repo: f"{repo}/.claude/worktrees/agent-handoff-x"
    controller._handoff_thread_runner = lambda target: target()  # run inline for tests
    return controller, launcher, root




def _complete_default_handoff(controller):
    """Choose the first Codex model and low effort in the handoff picker."""
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # model → effort
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # launch


# -- Ctrl+V paste a new note from the clipboard ------------------------------

class _PasteClipboardSpy:
    """Clipboard double returning a fixed read payload."""

    def __init__(self, text):
        self.text = text
        self.reads = 0

    def read_text(self):
        self.reads += 1
        return self.text

    def write_text(self, text):
        return True




def _wait_for_pending_paste(controller, timeout=1.0):
    """Block until the offloaded clipboard read arms the paste prompt."""
    import time
    deadline = time.time() + timeout
    while controller._pending_paste is None and time.time() < deadline:
        time.sleep(0.01)
    return controller._pending_paste




def _wait_for_paste_footer(overlay, timeout=1.0):
    """Block until the paste confirmation line reaches the overlay."""
    import time
    deadline = time.time() + timeout
    while time.time() < deadline:
        text = overlay.last_update() or ""
        if "paste text from clipboard" in text:
            return text
        time.sleep(0.01)
    return overlay.last_update() or ""




def _arm_paste(controller, clipboard):
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_V, 1), shift_down=set(), ctrl_down=True
    )
    return _wait_for_pending_paste(controller)




# -- Ctrl+V paste note from clipboard ---------------------------------------

class _ReadableClipboard(_ClipboardManagerSpy):
    """Clipboard double that also serves text for read_text()."""

    def __init__(self, text):
        super().__init__()
        self.text = text
        self.reads = 0

    def read_text(self):
        self.reads += 1
        return self.text




def _wait_for_paste_prompt(controller, timeout=1.0):
    """Block until the offloaded clipboard read arms the confirmation."""
    import time
    deadline = time.time() + timeout
    while controller._pending_paste is None and time.time() < deadline:
        time.sleep(0.01)
    return controller._pending_paste




# -- Ctrl+R retry popup on in-progress notes ---------------------------------

def _retry_ready_controller(tmp_path):
    """Repo-backed controller with a configured in-progress note under the cursor."""
    controller, overlay, _store, launcher, root = _repo_controller(
        tmp_path, notes=["todo"], in_progress=["fix login"]
    )
    controller.in_progress_store.update_text_and_metadata_at(
        0, "fix login", deadline=None, notify=True, priority=None,
        agent_harness="ca", agent_model="gpt-6-astra", agent_effort="high",
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "in_progress":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    return controller, overlay, launcher, root



# -- Ctrl+W workspace filters ----------------------------------------------


def _workspace_filter_setup(tmp_path, workspace=2):
    """Three notes: one tagged to a workspace-2 project, one tagged to a
    different workspace, and one with no project at all."""
    controller, overlay, store = _controller(
        tmp_path, notes=["on-workspace", "other-workspace", "unprojected"]
    )
    pa = store.add_project("aa", (10, 20, 30))
    pb = store.add_project("bb", (40, 50, 60))
    store.set_project_workspace(pa.id, workspace)
    store.set_project_workspace(pb.id, (workspace % 10) + 1)
    for text, project_id in (("on-workspace", pa.id), ("other-workspace", pb.id)):
        index = next(
            i
            for i, entry in enumerate(store.read_entries_sorted())
            if entry.text == text
        )
        store.set_project_at(index, project_id)
    return controller, overlay, store, pa, pb




def _press_ctrl_w(controller, workspace, *, shift=False):
    """Press Ctrl+W (or Ctrl+Shift+W) as if the desktop were on ``workspace``."""
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=workspace
    ):
        controller.handle(
            _event(ecodes.KEY_W),
            shift_down={ecodes.KEY_LEFTSHIFT} if shift else set(),
            ctrl_down=True,
            right_ctrl_down=False,
        )




def _reopen_on(controller, workspace):
    """Close the overlay and reopen it as if the desktop were on ``workspace``."""
    controller.reset(force=True)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=workspace
    ):
        controller.open_for_trigger(ecodes.KEY_DOWN)




def _park_and_resume_on(controller, workspace):
    """Park the session with Ctrl+Esc and resume it on ``workspace``."""
    controller.suspend_session()
    assert controller._suspended_session is not None
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=workspace
    ):
        controller.open_for_trigger(ecodes.KEY_DOWN)




def _refined_note(store, text, refined):
    """Add a note and rewrite its text, keeping the original for F9 restore."""
    store.add(text)
    note_id = store.read_entries_sorted()[-1].id
    store.update_text_by_id(note_id, refined, record_original=True)
    return note_id




# -- Ctrl+Alt+←/→ project cycling -------------------------------------------


def _enable_workspace_filter(controller, workspace=2, shift=False):
    """Turn on the Ctrl+W (or Ctrl+Shift+W) workspace filter for a test."""
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=workspace
    ):
        controller.handle(
            _event(ecodes.KEY_W),
            shift_down={ecodes.KEY_LEFTSHIFT} if shift else set(),
            ctrl_down=True,
            right_ctrl_down=False,
        )
    assert controller._workspace_filter_active is True




def _cycle(controller, code):
    """Press the Ctrl+Alt+←/→ project-cycle chord."""
    return controller.handle(
        _event(code), shift_down=set(), ctrl_down=True, alt_down=True
    )




# --- P → C: recent commit log submenu ---------------------------------------


def _commit_log_fixture():
    """Return a two-row log: one pushed commit, one local-only commit."""
    from src.notes.project_commits import RecentCommit, RecentCommitLog

    now = int(time.time())
    return RecentCommitLog(
        branch="feat/x",
        upstream="origin/feat/x",
        commits=(
            RecentCommit("24c4787", "Add commit log view", now - 120, False),
            RecentCommit("53ac210", "Fix badge alignment", now - 7200, True),
        ),
    )




def _await_commit_log(controller, timeout=2.0):
    """Block until the commit-log worker published a result, then drain it."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        with controller._commit_log_lock:
            ready = controller._commit_log_result is not None
        if ready:
            break
        time.sleep(0.01)
    controller._drain_commit_log()




def _project_with_repo(root, store, name="web"):
    """Create a project tagged with one of the repos under the projects root."""
    project = store.add_project(name, (10, 20, 30))
    store.set_project_path(project.id, str(root / name))
    return project, root / name


# -- Idle-agent auto-shutdown (Alt+S) ---------------------------------------

def _shutdown_controller(idle_seconds=100.0):
    """Build a disarmed AutoShutdownController with a recording trigger."""
    from src.agent_monitor.auto_shutdown import AutoShutdownConfig, AutoShutdownController

    fired = []
    controller = AutoShutdownController(
        AutoShutdownConfig(idle_seconds=idle_seconds),
        trigger=lambda: fired.append(True),
        logger=MagicMock(),
    )
    return controller, fired




# -- Shift+R continue-resume on Done notes ---------------------------------


def _done_note_ready_for_continue(tmp_path, *, harness="cca", reset_at=None):
    """Build a controller sitting on one Done note that owns a live window."""
    controller, overlay, _store = _controller(tmp_path)
    controller.done_store.add("finished feature", agent_harness=harness)
    controller.set_reset_schedule_provider(
        _FakeResetProvider(
            reset_at=reset_at or (datetime.now(timezone.utc) + timedelta(hours=3))
        )
    )
    controller._note_registry_link = lambda note_id: True
    controller.enter_done_view()
    return controller, overlay




# -- Recurring tab (F3) ------------------------------------------------------


def _week_label(offset_weeks: int = 0) -> str:
    """Return the recurring tab's week header for ``offset_weeks`` from today."""
    today = datetime.now().astimezone().date()
    monday = today - timedelta(days=today.weekday()) + timedelta(weeks=offset_weeks)
    return f"{monday:%d.%m.%Y}"




def _recurring_controller(tmp_path, weekdays="weekly:MO,WE", text="standup"):
    """Build a controller whose single note is a recurring event started in 2020."""
    controller, overlay, store = _controller(tmp_path, notes=[text])
    store.update_event_date_at(0, "2020-01-06T09:00:00+00:00")
    store.update_recurrence_at(0, weekdays)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    return controller, overlay, store




# -- Recurrences in the month calendar ---------------------------------------


def _weekdays_in_shown_month(weekday: int) -> list[int]:
    """Return the day numbers of ``weekday`` (0=Mon) in the current month."""
    today = datetime.now().astimezone()
    return [
        day
        for week in calendar.monthcalendar(today.year, today.month)
        if (day := week[weekday])
    ]


# -- Optional recurrence window popup (from day X / until day X) --------------


def _rule_editor(tmp_path, *, weekday_code=ecodes.KEY_1):
    """Open the event editor on a fresh note and create a weekly rule in it.

    Returns:
        ``(controller, overlay, store, popup)`` with the rule already created
        but the window prompt not yet opened (the editor is still on screen).
    """
    popup = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["standup"], confirm_overlay=popup
    )
    # A fixed mid-month event day keeps the ↑/↓ day arithmetic in these tests
    # away from the month-end wrap that the date fields deliberately apply.
    store.update_event_date_at(0, "2030-05-06T09:00:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    controller.handle(_event(weekday_code), shift_down=set())
    return controller, overlay, store, popup




def _event_day(store):
    """Return the selected note's event date as a local ``date``."""
    return store.read_entries_sorted()[0].event_date_datetime().date()




def _dispatch_ready_note(tmp_path, skills=(), night_mode=False):
    """Repo controller whose single note is fully configured for insta-send.

    Alt+Enter only launches when the note carries a complete agent config and
    a project with a resolvable repository path, so every dispatch-skill launch
    test shares this setup.

    Args:
        tmp_path: pytest temporary directory for the store and projects root.
        skills: Dispatch skill names to pick on the note, in menu order.
        night_mode: Whether to also flag the note autonomous.

    Returns:
        The ``(controller, store, launcher)`` triple under test.
    """
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=True, priority=None,
        project=project.id, daily=False, tags=[], agent_harness="ca",
        agent_model="gpt-6-astra", agent_effort="high", night_mode=night_mode,
    )
    if skills:
        store.set_dispatch_skills_at(0, list(skills))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    return controller, store, launcher




def _picker_controller(tmp_path, monkeypatch, names=("alpha", "beta", "gamma")):
    """Controller in browse mode with a stub dispatchable-skill catalog.

    The picker reads the catalog from the folder named by
    ``PHRASE_AUTOMATION_DISPATCH_SKILLS_DIR``, so each test points that at a
    temporary folder holding one ``SKILL.md`` per requested name.

    Args:
        tmp_path: pytest temporary directory for the store and skill folder.
        monkeypatch: pytest fixture used to set the catalog directory env var.
        names: Skill folder names to create, in alphabetical menu order.

    Returns:
        The ``(controller, overlay, store)`` triple under test.
    """
    skills_dir = tmp_path / "dispatchable-skills"
    for name in names:
        skill = skills_dir / name / "SKILL.md"
        skill.parent.mkdir(parents=True, exist_ok=True)
        skill.write_text(
            f"---\nname: {name}\ndescription: v1.0.0 — {name} skill.\n---\n",
            encoding="utf-8",
        )
    monkeypatch.setenv("PHRASE_AUTOMATION_DISPATCH_SKILLS_DIR", str(skills_dir))
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    return controller, overlay, store




# -- Shift+Z: run dispatchable skills as the task itself, with no note --------


def _dispatch_run_controller(tmp_path, monkeypatch, names=("alpha", "beta")):
    """Browse-mode controller with a skill catalog and two repo-backed projects.

    Shift+Z needs both halves to open: a non-empty dispatchable-skill catalog
    and at least one project carrying a repository path.

    Args:
        tmp_path: pytest temporary directory for the store, repos, and catalog.
        monkeypatch: pytest fixture used to point the catalog env var at it.
        names: Skill folder names to create, in alphabetical menu order.

    Returns:
        The ``(controller, overlay, store, launcher)`` tuple under test.
    """
    skills_dir = tmp_path / "dispatchable-skills"
    for name in names:
        skill = skills_dir / name / "SKILL.md"
        skill.parent.mkdir(parents=True, exist_ok=True)
        skill.write_text(
            f"---\nname: {name}\ndescription: v1.0.0 — {name} skill.\n---\n",
            encoding="utf-8",
        )
    monkeypatch.setenv("PHRASE_AUTOMATION_DISPATCH_SKILLS_DIR", str(skills_dir))
    controller, overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    for name in ("web", "api/svc"):
        project = store.add_project(name, (10, 20, 30))
        store.set_project_path(project.id, str(root / name))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    return controller, overlay, store, launcher




def _settle_dispatch_run(controller, cli_row=0):
    """Walk the shared agent menu to the launch, mirroring real keypresses.

    Args:
        controller: Controller sitting in the agent menu's CLI stage.
        cli_row: Rows to step down before confirming the launcher.
    """
    for _ in range(cli_row):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    for _ in range(6):  # cli → (model) → (effort) → launch
        if controller.mode != "agent":
            break
        controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())




def _project_menu_dispatch_controller(tmp_path, monkeypatch):
    """Dispatch-run fixture parked in the project submenu on a repo project.

    Args:
        tmp_path: pytest temporary directory for the store, repos, and catalog.
        monkeypatch: pytest fixture used to point the catalog env var at it.

    Returns:
        The ``(controller, overlay, store, launcher)`` tuple under test, with
        the project submenu open and the first project ("web") highlighted.
    """
    controller, overlay, store, launcher = _dispatch_run_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert controller.mode == "project"
    return controller, overlay, store, launcher




# -- Alt+Enter in compose: save the draft and send it straight to an agent ----


def _compose_send_controller(tmp_path, *, configured=True, tagged=True, quick=False):
    """Compose editor holding a typed draft, ready for an Alt+Enter send.

    Args:
        tmp_path: pytest temporary directory for the store and projects root.
        configured: Whether the draft carries a complete agent config, which is
            what separates an insta-send from the interactive agent selector.
        tagged: Whether the draft is tagged with a repo-backed project.
        quick: Whether to compose the Ctrl+Left quick-add variant, which saves
            straight into the In Progress list instead of the todo list.

    Returns:
        The ``(controller, store, launcher, root)`` tuple under test.
    """
    controller, _overlay, store, launcher, root = _repo_controller(tmp_path, notes=())
    if quick:
        controller.enter_todo_quick_compose()
    else:
        controller.enter_compose()
    if tagged:
        project = store.add_project("web", (10, 20, 30))
        store.set_project_path(project.id, str(root / "web"))
        controller._compose_project = project.id
    if configured:
        controller._compose_agent_harness = "ca"
        controller._compose_agent_model = "gpt-6-astra"
        controller._compose_agent_effort = "high"
    _type(controller, "ship it")
    return controller, store, launcher, root




# --- Chronotype sort (F11) -------------------------------------------------


def _chronotype_sorted_controller(tmp_path, bands, *, hour=8):
    """Open a browse list of todo notes tagged with ``bands`` at a fixed hour.

    Args:
        tmp_path: Pytest temporary directory for the store.
        bands: Note text -> chronotype band to tag it with (``None`` = anytime).
        hour: Local hour the controller should treat as "now" when sorting.

    Returns:
        The ``(controller, overlay, store)`` triple with the list already open.
    """
    controller, overlay, store = _controller(tmp_path, notes=list(bands))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    for text, band in bands.items():
        if band is None:
            continue
        index = next(
            i
            for i, entry in enumerate(store.read_entries_sorted())
            if entry.text == text
        )
        store.set_chronotype_at(index, band)
    controller._chronotype_sort_now = lambda: datetime(2026, 8, 5, hour, 0)
    controller._reload_active_lists()
    return controller, overlay, store
