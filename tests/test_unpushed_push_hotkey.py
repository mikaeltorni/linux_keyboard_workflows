"""Notes-mode hotkey: push unpushed project commits (Ctrl+Shift+P)."""

from __future__ import annotations

from pathlib import Path
from subprocess import CompletedProcess
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from evdev import ecodes

from src.hotkey.notes_mode import (
    NotesModeController,
    PUSH_RESULT_OVERLAY_COLOR,
    UNPUSHED_PUSH_KEYCODE,
)
from src.notes.job_queue import KIND_REPO_PUSH, KIND_REPO_SCAN
from src.overlay.commit_graph import COMMIT_GRID_WEEKDAY_LABELS
from src.notes.notes_store import NotesStore
from src.notes.project_unpushed import UnpushedCommit, UnpushedPushCandidate
from tests.test_notes_mode import RecordingOverlay, _TYPING_KEYS


class _ConfirmOverlay(RecordingOverlay):
    """Recording overlay that accepts set_color like the real confirm popup."""

    def set_color(self, color):
        self.calls.append(("set_color", color))


def _controller(
    tmp_path,
    *,
    notes=("task",),
    unpushed_push_runner=None,
    unpushed_push_thread_runner=None,
    confirm_overlay=None,
):
    """Build a notes controller with injectable unpushed-push collaborators."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    for note in notes:
        store.add(note)
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=overlay,
        confirm_overlay=confirm_overlay,
        unpushed_push_runner=unpushed_push_runner,
        unpushed_push_thread_runner=unpushed_push_thread_runner
        or (lambda target: target()),
        session_open_thread_runner=lambda target: target(),
    )
    return controller, overlay, store


def _press(controller, code, *, ctrl=False, shift=False, alt=False):
    """Send a single key press through the browse handler."""
    shift_down = {ecodes.KEY_LEFTSHIFT} if shift else set()
    event = SimpleNamespace(code=code, value=1)
    return controller._handle_view(
        event,
        shift_down,
        ctrl_down=ctrl,
        alt_down=alt,
        meta_down=False,
    )


def _tag_project_with_path(store: NotesStore, repo: Path, name: str = "Demo"):
    """Create a project with a tagged path and attach the first note to it."""
    project = store.add_project(name, (40, 100, 180))
    assert project is not None
    store.set_project_path(project.id, str(repo))
    entries = store.read_entries_sorted()
    assert entries
    store.set_project_at(0, project.id)
    return project


def _visibility_runner(
    *,
    visibility: str = "PRIVATE",
    gh_ok: bool = True,
    log_lines: str = "abc1234\tfeat one\n",
    upstream_counts: str = "0\t1",
    push_ok: bool = True,
    push_calls: list | None = None,
):
    """Injectable runner covering gh visibility, identity, log, and git push."""

    def fake(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        cmd = list(command)
        if push_calls is not None and cmd[:2] == ["git", "push"]:
            push_calls.append({"cwd": cwd, "command": cmd})
            code = 0 if push_ok else 1
            return CompletedProcess(cmd, code, stdout="", stderr="err" if not push_ok else "")
        if cmd and cmd[0] == "gh":
            if not gh_ok:
                return CompletedProcess(cmd, 1, stdout="", stderr="nope")
            return CompletedProcess(cmd, 0, stdout=f"{visibility}\n", stderr="")
        if "remote" in cmd and "get-url" in cmd:
            name = Path(cwd).name if cwd else "repo"
            return CompletedProcess(
                cmd, 0, stdout=f"git@github.com:acme/{name}.git\n", stderr=""
            )
        if cmd[:2] == ["git", "remote"]:
            return CompletedProcess(cmd, 0, stdout="origin\n", stderr="")
        if cmd[:2] == ["git", "branch"] and "--show-current" in cmd:
            return CompletedProcess(cmd, 0, stdout="main\n", stderr="")
        if cmd[:3] == ["git", "worktree", "list"]:
            return CompletedProcess(
                cmd,
                0,
                stdout=(
                    f"worktree {Path(cwd).resolve()}\nHEAD abc1234\n"
                    "branch refs/heads/main\n\n"
                ),
                stderr="",
            )
        if "for-each-ref" in cmd:
            return CompletedProcess(
                cmd, 0,
                stdout="main\torigin/main\torigin\trefs/heads/main\n",
                stderr="",
            )
        if "config" in cmd:
            return CompletedProcess(cmd, 1, stdout="", stderr="missing")
        if "symbolic-ref" in cmd:
            return CompletedProcess(cmd, 0, stdout="origin/main\n", stderr="")
        if "log" in cmd:
            return CompletedProcess(cmd, 0, stdout=log_lines, stderr="")
        if "rev-parse" in cmd:
            return CompletedProcess(cmd, 0, stdout="main\n", stderr="")
        if "rev-list" in cmd:
            return CompletedProcess(cmd, 0, stdout=f"{upstream_counts}\n", stderr="")
        return CompletedProcess(cmd, 1, stdout="", stderr="unknown")

    return fake


def test_legacy_push_confirmation_rejects_multiple_candidates(tmp_path):
    """A stale confirmation cannot restore the removed push-all behavior."""
    scheduled = []
    push_calls = []

    def fake_push(command, **kwargs):
        if list(command)[:2] == ["git", "push"]:
            push_calls.append(list(command))
        return CompletedProcess(command, 1, stdout="", stderr="unexpected")

    controller, _overlay, _store = _controller(
        tmp_path,
        unpushed_push_runner=fake_push,
        unpushed_push_thread_runner=scheduled.append,
    )
    candidates = tuple(
        UnpushedPushCandidate(
            repo_path=str(tmp_path / name),
            project_name=name,
            identity=f"acme/{name.lower()}",
            count=1,
            visibility="private",
            commits=(UnpushedCommit("abc1234", "change"),),
            branch_name="main",
            push_remote="origin",
            push_ref="refs/heads/main",
        )
        for name in ("Alpha", "Beta")
    )
    controller._pending_unpushed_push = {"candidates": candidates}

    controller._handle_unpushed_push_confirmation(
        SimpleNamespace(code=ecodes.KEY_ENTER, value=1)
    )

    assert scheduled == []
    assert push_calls == []


def test_ctrl_shift_p_private_branch_pushes_without_selection_or_review(tmp_path):
    repo = tmp_path / "priv"
    repo.mkdir()
    (repo / ".git").mkdir()
    push_calls: list = []
    runner = _visibility_runner(
        visibility="PRIVATE", push_calls=push_calls, log_lines="a\tb\n"
    )
    confirm = _ConfirmOverlay()
    controller, _overlay, store = _controller(
        tmp_path, unpushed_push_runner=runner, confirm_overlay=confirm
    )
    _tag_project_with_path(store, repo, "Priv")
    controller.enter_view(from_top=True, paginated=False)
    # Seed the unpushed cache so the footer row reports ahead > 0.
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)

    assert controller._pending_unpushed_push is None
    assert controller.mode == "view"
    assert controller._unpushed_push_candidates == ()
    assert push_calls[0]["command"] == [
        "git", "push", "origin", "refs/heads/main:refs/heads/main"
    ]
    assert push_calls and push_calls[0]["cwd"] == str(repo.resolve())
    # Green result popup lists what was pushed and is armed for any-key dismiss.
    assert controller._pending_push_result is not None
    assert "Pushed" in controller._pending_push_result
    assert "Priv" in controller._pending_push_result
    assert any(
        call == ("set_color", PUSH_RESULT_OVERLAY_COLOR) for call in confirm.calls
    )


def test_push_result_popup_dismisses_on_any_key(tmp_path):
    repo = tmp_path / "priv"
    repo.mkdir()
    (repo / ".git").mkdir()
    runner = _visibility_runner(
        visibility="PRIVATE", push_calls=[], log_lines="deadbee\tfeat one\n"
    )
    confirm = _ConfirmOverlay()
    controller, _overlay, store = _controller(
        tmp_path, unpushed_push_runner=runner, confirm_overlay=confirm
    )
    _tag_project_with_path(store, repo, "Priv")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, alt=True)
    assert controller.mode == "view"
    assert controller._pending_push_result is not None
    assert "feat one" in controller._pending_push_result

    _press(controller, ecodes.KEY_ESC)
    assert controller._pending_push_result is None
    assert any(call[0] == "hide" for call in confirm.calls)

    # Re-arm and dismiss with a non-Esc key as well.
    controller._project_unpushed_cache.put(repo, 1)
    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, alt=True)
    assert controller._pending_push_result is not None
    _press(controller, ecodes.KEY_A)
    assert controller._pending_push_result is None


def test_ctrl_shift_p_public_pushes_without_review_menu(tmp_path):
    repo = tmp_path / "pub"
    repo.mkdir()
    (repo / ".git").mkdir()
    push_calls: list = []
    runner = _visibility_runner(
        visibility="PUBLIC",
        push_calls=push_calls,
        log_lines="deadbee\tfeat public\n",
    )
    controller, _overlay, store = _controller(
        tmp_path,
        unpushed_push_runner=runner,
    )
    _tag_project_with_path(store, repo, "Pub")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 2)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)

    assert controller.mode == "view"
    assert controller._pending_unpushed_push is None
    assert controller._unpushed_push_candidates == ()
    assert push_calls == [{
        "cwd": str(repo.resolve()),
        "command": ["git", "push", "origin", "refs/heads/main:refs/heads/main"],
    }]
    assert "feat public" in controller._pending_push_result


def test_public_reviewed_project_enter_schedules_push(tmp_path):
    repo = tmp_path / "pub2"
    repo.mkdir()
    (repo / ".git").mkdir()
    push_calls: list = []
    runner = _visibility_runner(
        visibility="PUBLIC", push_calls=push_calls, log_lines="a\tb\n"
    )
    controller, _overlay, store = _controller(
        tmp_path,
        unpushed_push_runner=runner,
    )
    _tag_project_with_path(store, repo, "Pub2")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    from src.notes.project_unpushed import build_local_branch_push_plan
    plan = build_local_branch_push_plan([("Pub2", str(repo))], runner=runner)
    controller._enter_unpushed_push_menu(plan.candidates)
    controller._unpushed_push_reviewed_paths.add(
        controller._unpushed_push_candidates[0].push_key
    )
    controller._handle_unpushed_push_menu(
        SimpleNamespace(code=ecodes.KEY_ENTER, value=1), False
    )
    assert controller._pending_unpushed_push is None
    assert any(c["command"][:2] == ["git", "push"] for c in push_calls)


def test_ctrl_shift_p_unknown_visibility_pushes_without_confirmation(tmp_path):
    repo = tmp_path / "mystery"
    repo.mkdir()
    (repo / ".git").mkdir()
    push_calls: list = []
    runner = _visibility_runner(gh_ok=False, push_calls=push_calls)
    controller, _overlay, store = _controller(
        tmp_path, unpushed_push_runner=runner, confirm_overlay=_ConfirmOverlay()
    )
    _tag_project_with_path(store, repo, "M")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)

    assert controller.mode == "view"
    assert controller._pending_unpushed_push is None
    assert len(push_calls) == 1
    assert "unknown" in controller._pending_push_result


def test_hotkey_does_not_run_push_synchronously_on_handler(tmp_path):
    """Regression: git push must not run on the hotkey-thread entry path."""
    repo = tmp_path / "priv"
    repo.mkdir()
    (repo / ".git").mkdir()
    push_calls: list = []
    deferred: list = []

    def queue_only(target):
        deferred.append(target)

    runner = _visibility_runner(visibility="PRIVATE", push_calls=push_calls)
    controller, _overlay, store = _controller(
        tmp_path,
        unpushed_push_runner=runner,
        unpushed_push_thread_runner=queue_only,
    )
    _tag_project_with_path(store, repo, "Priv")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)

    # Browse opening queues a recap scan before the push preparation worker.
    assert len(deferred) == 2
    assert push_calls == []
    # The worker scans and pushes directly; the handler never runs Git.
    deferred[1]()
    assert controller.mode == "view"
    assert len(push_calls) == 1
    assert len(deferred) == 2


def test_public_direct_push_also_off_thread(tmp_path):
    repo = tmp_path / "pub"
    repo.mkdir()
    (repo / ".git").mkdir()
    push_calls: list = []
    deferred: list = []

    def queue_only(target):
        deferred.append(target)

    runner = _visibility_runner(visibility="PUBLIC", push_calls=push_calls)
    controller, _overlay, store = _controller(
        tmp_path,
        unpushed_push_runner=runner,
        unpushed_push_thread_runner=queue_only,
        confirm_overlay=_ConfirmOverlay(),
    )
    _tag_project_with_path(store, repo, "Pub")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)
    # Browse recap and push preparation are queued, not run.
    assert len(deferred) == 2
    deferred[0]()
    deferred[1]()
    assert controller.mode == "view"
    assert len(push_calls) == 1
    assert len(deferred) == 2
    assert controller._pending_unpushed_push is None


def test_nothing_to_push_when_counts_zero(tmp_path):
    repo = tmp_path / "synced"
    repo.mkdir()
    (repo / ".git").mkdir()
    push_calls: list = []
    runner = _visibility_runner(
        visibility="PRIVATE", push_calls=push_calls, upstream_counts="0\t0"
    )
    controller, _overlay, store = _controller(
        tmp_path, unpushed_push_runner=runner
    )
    _tag_project_with_path(store, repo, "S")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 0)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)

    assert controller._pending_unpushed_push is None
    assert push_calls == []


def test_help_catalog_documents_ctrl_shift_p(tmp_path):
    """The push hotkey is documented on the F1 screen, not the compact hint."""
    from src.hotkey.notes_help import HELP_SECTIONS

    controller, _overlay, _store = _controller(tmp_path)
    controller.enter_view(from_top=True, paginated=False)
    assert "Ctrl+Shift+p-push unpushed" not in controller._hint(False)

    documented = {
        (hotkey.keys, hotkey.action)
        for section in HELP_SECTIONS
        for hotkey in section.entries
    }
    action = next(
        hotkey.action
        for section in HELP_SECTIONS
        for hotkey in section.entries
        if hotkey.keys == "Ctrl+Shift+P"
    )
    assert "instantly" in action
    assert "current branch" in action
    assert "Enter" not in action
    assert "Alt+Enter" not in action


def test_format_preview_lists_repo_and_commits():
    from src.notes.project_unpushed import format_public_push_preview
    from src.overlay.notes_display import format_visibility_indicator

    candidates = (
        UnpushedPushCandidate(
            repo_path="/tmp/x",
            project_name="Widget",
            identity="acme/widget",
            count=2,
            visibility="public",
            commits=(
                UnpushedCommit("aaa", "first"),
                UnpushedCommit("bbb", "second"),
            ),
        ),
    )
    text = format_public_push_preview(candidates)
    assert "Widget" in text
    assert "acme/widget" in text
    assert "aaa first" in text
    assert "bbb second" in text
    assert "[public]" in text
    assert format_visibility_indicator("public") in text


def test_project_menu_shows_cached_visibility_indicators(tmp_path):
    """Projects menu rows show private/public from the cache; untagged omit it."""
    from src.overlay.notes_display import (
        PRIVATE_VIS_TEXT_COLOR,
        PUBLIC_VIS_TEXT_COLOR,
        format_visibility_indicator,
        notes_overlay_markup,
    )

    private_repo = tmp_path / "priv"
    public_repo = tmp_path / "pub"
    private_repo.mkdir()
    public_repo.mkdir()
    controller, _overlay, store = _controller(tmp_path)
    priv = store.add_project("PrivateApp", (40, 100, 180))
    pub = store.add_project("PublicApp", (200, 80, 40))
    untagged = store.add_project("NoRepo", (10, 10, 10))
    assert priv is not None and pub is not None and untagged is not None
    store.set_project_path(priv.id, str(private_repo))
    store.set_project_path(pub.id, str(public_repo))
    controller.enter_view(from_top=True, paginated=False)
    controller._projects = store.read_projects()
    controller._project_return = "view"
    controller.mode = "project"
    # Inject classification so the render path never needs live ``gh``.
    controller._project_visibility_cache.put(private_repo, "private")
    controller._project_visibility_cache.put(public_repo, "public")

    menu = controller._render_project_menu()
    assert "PrivateApp" in menu
    assert "PublicApp" in menu
    assert "NoRepo" in menu
    assert format_visibility_indicator("private") in menu
    assert format_visibility_indicator("public") in menu
    # Untagged row must not invent a private label.
    no_repo_line = next(line for line in menu.splitlines() if "NoRepo" in line)
    assert "[private]" not in no_repo_line
    assert "[public]" not in no_repo_line

    plain, markup = notes_overlay_markup(menu)
    assert "[private]" in plain and "[public]" in plain
    assert (
        f'<span foreground="{PRIVATE_VIS_TEXT_COLOR}">[private]</span>' in markup
    )
    assert (
        f'<span foreground="{PUBLIC_VIS_TEXT_COLOR}">[public]</span>' in markup
    )
    assert PRIVATE_VIS_TEXT_COLOR != PUBLIC_VIS_TEXT_COLOR


def test_project_menu_shows_diff_stat_for_dirty_checkouts(tmp_path):
    """Dirty rows render green ``+A``/red ``-R``; clean and untagged omit it."""
    from src.notes.project_diffstat import (
        DiffStat,
        ProjectDiffSummary,
        WorktreeDiff,
    )
    from src.overlay.notes_display import (
        DIFF_ADD_TEXT_COLOR,
        DIFF_DEL_TEXT_COLOR,
        notes_overlay_markup,
    )

    dirty_repo = tmp_path / "dirty"
    clean_repo = tmp_path / "clean"
    dirty_repo.mkdir()
    clean_repo.mkdir()
    controller, _overlay, store = _controller(tmp_path)
    dirty = store.add_project("DirtyApp", (40, 100, 180))
    clean = store.add_project("CleanApp", (200, 80, 40))
    untagged = store.add_project("NoRepo", (10, 10, 10))
    assert dirty is not None and clean is not None and untagged is not None
    store.set_project_path(dirty.id, str(dirty_repo))
    store.set_project_path(clean.id, str(clean_repo))
    controller.enter_view(from_top=True, paginated=False)
    controller._projects = store.read_projects()
    controller._project_return = "view"
    controller.mode = "project"

    stats = {
        str(dirty_repo): DiffStat(added=60, removed=24),
        str(clean_repo): DiffStat(added=0, removed=0),
    }

    # DirtyApp's 60/-24 is spread over three checkouts; CleanApp has one.
    dirty_counts = {str(dirty_repo): 3, str(clean_repo): 1}

    class _StubCache:
        """Stand-in diff cache so the render path never shells out to Git."""

        def get(self, repo_path):
            """Return the canned stat for ``repo_path`` (``None`` when absent)."""
            return stats.get(str(repo_path))

        def get_summary(self, repo_path):
            """Return a canned project summary (``None`` for untagged paths)."""
            stat = stats.get(str(repo_path))
            if stat is None:
                return None
            entries = tuple(
                WorktreeDiff(
                    path=f"{repo_path}-wt{index}",
                    label=f"wt{index}",
                    branch="feat/x",
                    is_main=index == 0,
                    stat=stat if index == 0 else DiffStat(added=1, removed=0),
                )
                for index in range(dirty_counts.get(str(repo_path), 0))
            )
            return ProjectDiffSummary(stat=stat, entries=entries)

        def peek_summary(self, repo_path):
            """Browse footer reads summaries with peek; reuse canned values."""
            return self.get_summary(repo_path)

        def prime(self, repo_paths):
            """No-op: canned summaries are already warm."""
            return None

    controller._project_diff_stat_cache = _StubCache()

    menu = controller._render_project_menu()
    dirty_line = next(line for line in menu.splitlines() if "DirtyApp" in line)
    clean_line = next(line for line in menu.splitlines() if "CleanApp" in line)
    no_repo_line = next(line for line in menu.splitlines() if "NoRepo" in line)
    assert "+60" in dirty_line and "-24" in dirty_line
    # Clean and untagged rows keep their historical shape.
    assert "+0" not in clean_line and "-0" not in clean_line
    assert "+" not in no_repo_line.split("NoRepo")[1]

    plain, markup = notes_overlay_markup(menu)
    assert "+60/-24" in plain
    assert f'<span foreground="{DIFF_ADD_TEXT_COLOR}">+60</span>' in markup
    assert f'<span foreground="{DIFF_DEL_TEXT_COLOR}">-24</span>' in markup
    # The count of checkouts holding that diff sits green, left of the marker.
    assert "[3] +60/-24" in plain
    assert f'<span foreground="{DIFF_ADD_TEXT_COLOR}">[3]</span>' in markup
    # A single dirty checkout stays unannotated.
    assert "[1]" not in plain


def test_project_menu_render_does_not_call_gh_synchronously(tmp_path):
    """The projects menu must not invoke the visibility runner inline.

    Parameters: tmp_path - temporary directory for the notes store and repo.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    repo = tmp_path / "r"
    repo.mkdir()
    controller, _overlay, store = _controller(tmp_path)
    project = store.add_project("AsyncVis", (1, 2, 3))
    assert project is not None
    store.set_project_path(project.id, str(repo))
    controller.enter_view(from_top=True, paginated=False)
    controller._projects = store.read_projects()
    controller.mode = "project"

    calls: list[list[str]] = []

    def runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        calls.append(list(command))
        return CompletedProcess(command, 0, stdout="PRIVATE\n", stderr="")

    controller._project_visibility_cache._runner = runner
    # Hold the worker. Prefetch schedules before the row is drawn, so a live
    # thread can classify the repo before peek and paint a real "[private]".
    scheduled: list = []
    controller._project_visibility_cache._thread_factory = scheduled.append
    menu = controller._render_project_menu()
    assert "AsyncVis" in menu
    assert calls == []
    assert scheduled
    async_line = next(line for line in menu.splitlines() if "AsyncVis" in line)
    assert "[private]" not in async_line
    print(None)


class _FakeCoordinator:
    """Records enqueued jobs; runs them inline only when asked.

    Mirrors the ``enqueue(kind=, label=, work=)`` surface of
    :class:`src.notes.job_panel.JobCoordinator` without a GTK panel.
    """

    def __init__(self, *, autorun: bool = False):
        self.jobs: list[dict] = []
        self.autorun = autorun
        self.progress: list[tuple[str, int, str]] = []

    def enqueue(self, *, kind, label, work):
        """Store the job and optionally run it immediately."""
        self.jobs.append({"kind": kind, "label": label, "work": work})
        if self.autorun:
            self.run(len(self.jobs) - 1)

    def run(self, index: int) -> None:
        """Execute one recorded job with a recording progress sink."""
        job = self.jobs[index]

        def progress(percent, message=""):
            self.progress.append((job["label"], percent, message))

        job["work"](progress)

    def run_all(self) -> None:
        """Execute every recorded job in enqueue order."""
        for index in range(len(self.jobs)):
            self.run(index)


def _coordinator_controller(tmp_path, *, runner, coordinator, confirm=None):
    """Controller wired to a fake job coordinator (no live panel)."""
    controller, overlay, store = _controller(
        tmp_path, unpushed_push_runner=runner, confirm_overlay=confirm
    )
    controller.job_coordinator = coordinator
    return controller, overlay, store


def test_ctrl_shift_p_enqueues_repo_scan_job(tmp_path):
    repo = tmp_path / "priv"
    repo.mkdir()
    (repo / ".git").mkdir()
    coordinator = _FakeCoordinator()
    controller, _overlay, store = _coordinator_controller(
        tmp_path,
        runner=_visibility_runner(visibility="PRIVATE"),
        coordinator=coordinator,
    )
    _tag_project_with_path(store, repo, "Priv")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)

    assert [job["kind"] for job in coordinator.jobs] == [KIND_REPO_SCAN]
    assert coordinator.jobs[0]["label"] == "Unpushed commits"


def test_repo_scan_job_queues_each_current_project_branch_without_selection(tmp_path):
    repos = []
    for name in ("alpha", "beta"):
        repo = tmp_path / name
        repo.mkdir()
        (repo / ".git").mkdir()
        repos.append(repo)
    push_calls: list = []
    coordinator = _FakeCoordinator()
    confirm = _ConfirmOverlay()
    controller, _overlay, store = _coordinator_controller(
        tmp_path,
        runner=_visibility_runner(visibility="PRIVATE", push_calls=push_calls),
        coordinator=coordinator,
        confirm=confirm,
    )
    project_a = _tag_project_with_path(store, repos[0], "Alpha")
    assert project_a is not None
    store.set_project_vibe(project_a.id, True)
    project_b = store.add_project("Beta", (10, 20, 30))
    store.set_project_path(project_b.id, str(repos[1]))
    assert project_b is not None
    store.set_project_vibe(project_b.id, True)
    controller.enter_view(from_top=True, paginated=False)
    for repo in repos:
        controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)
    coordinator.run(0)  # the repo scan job

    push_jobs = [job for job in coordinator.jobs if job["kind"] == KIND_REPO_PUSH]
    assert len(push_jobs) == 2
    assert [job["label"] for job in push_jobs] == ["Alpha · main", "Beta · main"]
    assert controller.mode == "view"
    assert controller._pending_unpushed_push is None
    # Scan only planned; nothing pushed until the push jobs run.
    assert push_calls == []

    coordinator.run(1)
    coordinator.run(2)

    pushed_cwds = [call["cwd"] for call in push_calls]
    assert pushed_cwds == [str(repo.resolve()) for repo in repos]
    assert controller._pending_push_result is not None
    assert "Pushed" in controller._pending_push_result


def test_failed_push_job_raises_so_the_queue_marks_it_failed(tmp_path):
    repo = tmp_path / "priv"
    repo.mkdir()
    (repo / ".git").mkdir()
    push_calls: list = []
    coordinator = _FakeCoordinator()
    controller, _overlay, store = _coordinator_controller(
        tmp_path,
        runner=_visibility_runner(
            visibility="PRIVATE", push_calls=push_calls, push_ok=False
        ),
        coordinator=coordinator,
    )
    project = _tag_project_with_path(store, repo, "Priv")
    store.set_project_vibe(project.id, True)
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)
    coordinator.run(0)
    push_job = next(job for job in coordinator.jobs if job["kind"] == KIND_REPO_PUSH)

    with pytest.raises(RuntimeError):
        coordinator.run(coordinator.jobs.index(push_job))

    assert push_calls
    # Result popup still reported before the failure surfaced.
    assert controller._pending_push_result is not None


def test_without_coordinator_pushes_stay_inline(tmp_path):
    repo = tmp_path / "priv"
    repo.mkdir()
    (repo / ".git").mkdir()
    push_calls: list = []
    controller, _overlay, store = _controller(
        tmp_path,
        unpushed_push_runner=_visibility_runner(
            visibility="PRIVATE", push_calls=push_calls
        ),
        confirm_overlay=_ConfirmOverlay(),
    )
    project = _tag_project_with_path(store, repo, "Priv")
    store.set_project_vibe(project.id, True)
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)

    assert controller.mode == "view"
    assert controller._pending_unpushed_push is None
    assert push_calls


def _mixed_visibility_runner(push_calls: list):
    """Runner where repo ``priv`` is PRIVATE and repo ``pub`` is PUBLIC."""

    def fake(command, *, cwd=None, **kwargs):
        cmd = list(command)
        name = Path(cwd).name if cwd else "repo"
        if cmd[:2] == ["git", "push"]:
            push_calls.append({"cwd": cwd, "command": cmd})
            return CompletedProcess(cmd, 0, stdout="", stderr="")
        if cmd and cmd[0] == "gh":
            visibility = "PUBLIC" if name.startswith("pub") else "PRIVATE"
            return CompletedProcess(cmd, 0, stdout=f"{visibility}\n", stderr="")
        if "remote" in cmd and "get-url" in cmd:
            return CompletedProcess(
                cmd, 0, stdout=f"git@github.com:acme/{name}.git\n", stderr=""
            )
        if cmd[:2] == ["git", "remote"]:
            return CompletedProcess(cmd, 0, stdout="origin\n", stderr="")
        if cmd[:2] == ["git", "branch"] and "--show-current" in cmd:
            return CompletedProcess(cmd, 0, stdout="main\n", stderr="")
        if cmd[:3] == ["git", "worktree", "list"]:
            return CompletedProcess(
                cmd,
                0,
                stdout=(
                    f"worktree {Path(cwd).resolve()}\nHEAD abc1234\n"
                    "branch refs/heads/main\n\n"
                ),
                stderr="",
            )
        if "for-each-ref" in cmd:
            return CompletedProcess(
                cmd, 0,
                stdout="main\torigin/main\torigin\trefs/heads/main\n",
                stderr="",
            )
        if "config" in cmd:
            return CompletedProcess(cmd, 1, stdout="", stderr="missing")
        if "symbolic-ref" in cmd:
            return CompletedProcess(cmd, 0, stdout="origin/main\n", stderr="")
        if "log" in cmd:
            return CompletedProcess(cmd, 0, stdout=f"abc1234\tfeat {name}\n", stderr="")
        if "rev-parse" in cmd:
            return CompletedProcess(cmd, 0, stdout="main\n", stderr="")
        if "rev-list" in cmd:
            return CompletedProcess(cmd, 0, stdout="0\t1\n", stderr="")
        return CompletedProcess(cmd, 1, stdout="", stderr="unknown")

    return fake


def test_ctrl_alt_p_pushes_verified_private_branches_without_selection(tmp_path):
    """Ctrl+Alt+P directly pushes private projects and omits public ones."""
    push_calls: list = []
    repos = {}
    for name in ("priv", "pub"):
        repo = tmp_path / name
        repo.mkdir()
        (repo / ".git").mkdir()
        repos[name] = repo
    confirm = _ConfirmOverlay()
    controller, _overlay, store = _controller(
        tmp_path,
        notes=("task", "task2"),
        unpushed_push_runner=_mixed_visibility_runner(push_calls),
        confirm_overlay=confirm,
    )
    for index, (name, repo) in enumerate(repos.items()):
        project = store.add_project(name.title(), (40, 100, 180))
        store.set_project_path(project.id, str(repo))
        store.set_project_at(index, project.id)
        controller._project_unpushed_cache.put(repo, 1)
    controller.enter_view(from_top=True, paginated=False)
    for repo in repos.values():
        controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, alt=True)

    assert controller._pending_unpushed_push is None
    assert controller.mode == "view"
    assert controller._unpushed_push_candidates == ()

    pushed = {Path(call["cwd"]).name for call in push_calls}
    assert pushed == {"priv"}


def test_ctrl_alt_p_with_only_public_repos_pushes_nothing(tmp_path):
    """With no private candidates Ctrl+Alt+P notifies and never pushes."""
    repo = tmp_path / "pub"
    repo.mkdir()
    (repo / ".git").mkdir()
    push_calls: list = []
    confirm = _ConfirmOverlay()
    controller, _overlay, store = _controller(
        tmp_path,
        unpushed_push_runner=_visibility_runner(
            visibility="PUBLIC", push_calls=push_calls
        ),
        confirm_overlay=confirm,
    )
    _tag_project_with_path(store, repo, "Pub")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 2)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, alt=True)

    assert push_calls == []
    assert controller._pending_unpushed_push is None


class _StubCommitDaysCache:
    """Canned commits-per-day histograms, so the render never touches Git.

    Mirrors the render-thread half of :class:`ProjectCommitDaysCache`: ``peek``
    returns what is warm (``None`` for an unknown path, exactly as a cold cache
    does) and ``prime`` records the paths the caller asked to schedule without
    spawning a worker.
    """

    def __init__(self, counts_by_path: dict[str, dict[str, int]]):
        """Store the canned histograms keyed by repository path."""
        self.counts_by_path = counts_by_path
        self.primed: list[list[str | None]] = []

    def peek(self, repo_path):
        """Return the canned histogram for ``repo_path``, or None when cold."""
        if not repo_path:
            return None
        return self.counts_by_path.get(str(repo_path))

    def prime(self, repo_paths):
        """Record the scheduling request; never runs Git."""
        self.primed.append(list(repo_paths))


# Everything a rendered grid line may consist of: the blanks of idle days,
# future days and the row indent, the per-day commit counts (digits plus the
# "too many to spell out" marker), the axis captions -- the weekday names
# down the left edge and the week numbers along the top -- and the token
# meter suffix the week header paints when a token map is present (`0K`).
# Idle days carry no glyph because the cell's square is painted as the
# span's background, not written as text.
_GRID_CHARS = " 0123456789+.KMBTP>" + "".join(
    sorted({char for label in COMMIT_GRID_WEEKDAY_LABELS for char in label})
)


def _is_grid_row(line: str) -> bool:
    """Return whether one rendered overlay line carries commit-graph cells.

    The cells are painted squares, so a grid row has no glyph of its own in the
    plain text; the wire line still carries one
    :data:`COMMIT_CELL_MARKER` token per drawn day, which is what identifies it.

    Args:
        line: One line as produced by ``format_notes_overlay_text``.

    Returns:
        ``True`` when the line holds at least one commit-graph cell token.
    """
    from src.overlay.notes_display import COMMIT_CELL_MARKER

    return COMMIT_CELL_MARKER in line


def _busy_day_counts(days: int = 40) -> dict[str, int]:
    """Return a non-zero commits-per-day histogram ending today.

    Args:
        days: How far back the activity runs.

    Returns:
        A ``{"YYYY-MM-DD": count}`` mapping with a varying, non-zero count so
        the rendered grid exercises more than one opacity step.
    """
    from datetime import date, timedelta

    today = date.today()
    return {
        (today - timedelta(days=offset)).isoformat(): (offset % 4) + 1
        for offset in range(days)
    }


def _project_menu_controller(tmp_path, *, names_and_paths, hidden=()):
    """Return a controller parked in the projects submenu with tagged projects.

    Args:
        tmp_path: Pytest temp dir the fake repositories are created under.
        names_and_paths: ``(project name, repo dir name or None)`` in menu order.
        hidden: Project names to mark hidden.

    Returns:
        ``(controller, store, {name: repo path string or None})``.
    """
    controller, _overlay, store = _controller(tmp_path)
    paths: dict[str, str | None] = {}
    for name, repo_name in names_and_paths:
        project = store.add_project(name, (40, 100, 180))
        assert project is not None
        if repo_name is None:
            paths[name] = None
        else:
            repo = tmp_path / repo_name
            repo.mkdir()
            store.set_project_path(project.id, str(repo))
            paths[name] = str(repo)
        if name in hidden:
            store.set_project_hidden(project.id, True)
    controller.enter_view(from_top=True, paginated=False)
    controller._projects = store.read_projects()
    controller._project_return = "view"
    controller.mode = "project"
    # Pin the row budget so the graphs a test expects do not depend on the
    # monitor the suite happens to run on (see _project_commit_graph_budget).
    controller._max_visible_rows = 200
    return controller, store, paths


def test_project_menu_draws_a_graph_only_for_the_hovered_project(tmp_path):
    """Just the row under the cursor grows a grid; the rest stay one line each."""
    from src.overlay.commit_graph import (
        COMMIT_GRAPH_BASE_HEX,
        COMMIT_GRID_LINES,
        COMMIT_GRID_ROWS,
    )
    from src.overlay.notes_display import (
        COMMIT_GRAPH_GRID_CHARS,
        format_notes_overlay_text,
        notes_overlay_markup,
    )

    controller, _store, paths = _project_menu_controller(
        tmp_path, names_and_paths=[("Alpha", "alpha"), ("Beta", "beta")]
    )
    controller._project_commit_days_cache = _StubCommitDaysCache(
        {paths["Alpha"]: _busy_day_counts(), paths["Beta"]: _busy_day_counts(30)}
    )

    rendered = format_notes_overlay_text(
        controller._render_project_menu(), 200
    ).split("\n")
    plains = [notes_overlay_markup(line)[0] for line in rendered]
    alpha_at = next(i for i, plain in enumerate(plains) if "Alpha" in plain)
    beta_at = next(i for i, plain in enumerate(plains) if "Beta" in plain)

    # One grid in the whole menu, and it belongs to the hovered first row.
    # Only the seven weekday rows carry cells; the week-number header does not.
    assert sum(1 for line in rendered if _is_grid_row(line)) == COMMIT_GRID_ROWS
    assert beta_at == alpha_at + 1 + COMMIT_GRID_LINES
    grid = plains[alpha_at + 1: alpha_at + 1 + COMMIT_GRID_LINES]
    # Counts sit centred inside painted squares, so leading blanks belong to
    # the cells as often as to the indent; the grid's own indent is what is
    # left once every row's fixed grid width is taken off.
    assert len({len(row) for row in grid}) == 1
    indent = len(grid[0]) - COMMIT_GRAPH_GRID_CHARS
    assert indent > 0
    for row in grid:
        assert row.strip(_GRID_CHARS) == ""
        assert row.startswith(" " * indent)
    # The grid lines up under the row's text column, not the screen edge.
    row_indent = len(plains[alpha_at]) - len(plains[alpha_at].lstrip(" "))
    assert indent >= row_indent
    # The unhovered project keeps its single row.
    assert not _is_grid_row(rendered[beta_at + 1])

    # Cells reach Pango as individually tinted spans, one hue with many alphas.
    _plain, markup = notes_overlay_markup("\n".join(rendered))
    assert f'<span background="#{COMMIT_GRAPH_BASE_HEX}" background_alpha=' in markup


def test_project_menu_commit_graph_follows_the_cursor(tmp_path):
    """Moving the selection moves the grid instead of adding a second one."""
    from src.overlay.commit_graph import COMMIT_GRID_ROWS
    from src.overlay.notes_display import (
        format_notes_overlay_text,
        notes_overlay_markup,
    )

    controller, _store, paths = _project_menu_controller(
        tmp_path, names_and_paths=[("Alpha", "alpha"), ("Beta", "beta")]
    )
    controller._project_commit_days_cache = _StubCommitDaysCache(
        {paths["Alpha"]: _busy_day_counts(), paths["Beta"]: _busy_day_counts(30)}
    )
    controller._project_cursor = 1

    rendered = format_notes_overlay_text(
        controller._render_project_menu(), 200
    ).split("\n")
    plains = [notes_overlay_markup(line)[0] for line in rendered]
    alpha_at = next(i for i, plain in enumerate(plains) if "Alpha" in plain)
    beta_at = next(i for i, plain in enumerate(plains) if "Beta" in plain)

    assert sum(1 for line in rendered if _is_grid_row(line)) == COMMIT_GRID_ROWS
    assert not _is_grid_row(rendered[alpha_at + 1])
    # The hovered row is followed by the week-number header, then its cells.
    assert not _is_grid_row(rendered[beta_at + 1])
    assert all(
        _is_grid_row(line)
        for line in rendered[beta_at + 2: beta_at + 2 + COMMIT_GRID_ROWS]
    )


def test_project_menu_rows_without_counts_render_exactly_as_before(tmp_path):
    """Cold cache, no repo path, and hidden rows add no lines at all."""
    from src.overlay.notes_display import (
        format_notes_overlay_text,
        notes_overlay_markup,
    )

    controller, _store, paths = _project_menu_controller(
        tmp_path,
        names_and_paths=[
            ("Warm", "warm"),
            ("Cold", "cold"),
            ("NoRepo", None),
            ("Hushed", "hushed"),
        ],
        hidden=("Hushed",),
    )
    baseline = format_notes_overlay_text(
        controller._render_project_menu(), 200
    ).split("\n")

    controller._project_commit_days_cache = _StubCommitDaysCache(
        {paths["Warm"]: _busy_day_counts(), paths["Hushed"]: _busy_day_counts()}
    )
    rendered = format_notes_overlay_text(
        controller._render_project_menu(), 200
    ).split("\n")
    plains = [notes_overlay_markup(line)[0] for line in rendered]

    # Exactly one grid was added: only the warm, visible, repo-tagged project.
    from src.overlay.commit_graph import COMMIT_GRID_LINES, COMMIT_GRID_ROWS

    assert len(rendered) == len(baseline) + COMMIT_GRID_LINES
    assert sum(1 for line in rendered if _is_grid_row(line)) == COMMIT_GRID_ROWS
    # The unchanged rows are followed by whatever followed them before.
    for name in ("Cold", "NoRepo", "Hushed"):
        at = next(i for i, plain in enumerate(plains) if name in plain)
        assert not _is_grid_row(rendered[at + 1])


def test_project_menu_commit_graph_never_overflows_the_row_budget(tmp_path):
    """The one graph only spends spare rows on the unscrolled overlay."""
    from src.overlay.commit_graph import COMMIT_GRID_LINES
    from src.overlay.notes_display import (
        format_notes_overlay_text,
        notes_overlay_markup,
    )

    names = [(f"P{index}", f"repo{index}") for index in range(6)]
    controller, _store, paths = _project_menu_controller(
        tmp_path, names_and_paths=names
    )
    controller._project_commit_days_cache = _StubCommitDaysCache(
        {path: _busy_day_counts() for path in paths.values()}
    )
    # Baseline: a monitor with no spare rows at all draws the bare menu.
    controller._max_visible_rows = 0
    plain_menu = format_notes_overlay_text(
        controller._render_project_menu(), 200
    ).split("\n")
    assert all(not _is_grid_row(line) for line in plain_menu)

    # A monitor with spare rows grants the hovered project its grid -- and only
    # ever that one, however much room is left over.
    controller._max_visible_rows = len(plain_menu) + 3 * COMMIT_GRID_LINES
    rendered = format_notes_overlay_text(
        controller._render_project_menu(), 200
    ).split("\n")
    assert len(rendered) <= controller._max_visible_rows
    assert len(rendered) == len(plain_menu) + COMMIT_GRID_LINES
    plains = [notes_overlay_markup(line)[0] for line in rendered]
    # The hovered row is followed by its week-number header and then its cells;
    # an unhovered row is followed by the next menu row.
    for name, expect_graph in (("P0", True), ("P1", False), ("P2", False)):
        at = next(i for i, plain in enumerate(plains) if name in plain)
        assert _is_grid_row(rendered[at + 2]) is expect_graph

    # A monitor that the bare menu already fills grants none.
    controller._max_visible_rows = len(plain_menu)
    assert (
        format_notes_overlay_text(controller._render_project_menu(), 200).split("\n")
        == plain_menu
    )


def test_project_menu_primes_commit_days_for_visible_projects(tmp_path):
    """The submenu schedules its own histograms instead of relying on the footer."""
    controller, _store, paths = _project_menu_controller(
        tmp_path,
        names_and_paths=[("Alpha", "alpha"), ("Hushed", "hushed")],
        hidden=("Hushed",),
    )
    cache = _StubCommitDaysCache({})
    controller._project_commit_days_cache = cache

    controller._render_project_menu()

    # Primed once, for the visible project only; a hidden row draws no graph so
    # it must not cost a background ``git log`` walk either.
    assert cache.primed == [[paths["Alpha"]]]


@pytest.mark.parametrize("private_only", [False, True])
def test_direct_hotkey_pushes_unique_current_branches_and_excludes_worktrees(
    tmp_path, private_only
):
    """One gesture pushes eligible current branches, without touching notes."""
    push_calls = []
    repos = {}
    for name in ("priv", "pub", "mystery", "hidden", "linked"):
        repo = tmp_path / name
        repo.mkdir()
        if name == "linked":
            (repo / ".git").write_text("gitdir: ../priv/.git/worktrees/linked")
        else:
            (repo / ".git").mkdir()
        repos[name] = repo
    alias = tmp_path / "alias"
    alias.symlink_to(repos["priv"], target_is_directory=True)
    base_runner = _mixed_visibility_runner(push_calls)

    def runner(command, *, cwd=None, **kwargs):
        cmd = list(command)
        name = Path(cwd).name if cwd else ""
        if cmd[:3] == ["git", "branch", "--show-current"]:
            return CompletedProcess(cmd, 0, stdout="topic\n", stderr="")
        if "for-each-ref" in cmd:
            return CompletedProcess(cmd, 0, stdout=(
                "main\torigin/main\torigin\trefs/heads/main\n"
                "topic\torigin/topic\torigin\trefs/heads/topic\n"
                "parked\torigin/parked\torigin\trefs/heads/parked\n"
            ), stderr="")
        if cmd[:3] == ["git", "worktree", "list"]:
            primary = repos["priv"] if name == "linked" else Path(cwd)
            return CompletedProcess(cmd, 0, stdout=(
                f"worktree {primary}\nHEAD abc1234\nbranch refs/heads/topic\n\n"
                f"worktree {repos['linked']}\nHEAD abc1234\nbranch refs/heads/worktree\n\n"
            ), stderr="")
        if cmd[0] == "gh" and name == "mystery":
            return CompletedProcess(cmd, 1, stdout="", stderr="offline")
        return base_runner(cmd, cwd=cwd, **kwargs)

    coordinator = _FakeCoordinator()
    controller, overlay, store = _coordinator_controller(
        tmp_path, runner=runner, coordinator=coordinator, confirm=_ConfirmOverlay()
    )
    for name, repo in {**repos, "alias": alias}.items():
        project = store.add_project(name.title(), (40, 100, 180))
        store.set_project_path(project.id, str(repo))
        if name == "hidden":
            store.set_project_hidden(project.id, True)
    controller.enter_view(from_top=True, paginated=False)
    notes_before = store.path.read_bytes()

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True,
           shift=not private_only, alt=private_only)
    assert push_calls == []
    assert controller.mode == "view"
    coordinator.run(0)
    assert controller.mode == "view"
    assert controller._pending_unpushed_push is None
    assert controller._unpushed_push_candidates == ()
    expected = {"priv"} if private_only else {"priv", "pub", "mystery"}
    push_jobs = [job for job in coordinator.jobs if job["kind"] == KIND_REPO_PUSH]
    assert len(push_jobs) == len(expected)
    assert all(job["label"].endswith(" · topic") for job in push_jobs)
    for index in range(1, len(coordinator.jobs)):
        coordinator.run(index)
    assert {Path(call["cwd"]).name for call in push_calls} == expected
    assert len(push_calls) == len(expected)
    assert all(call["command"] == [
        "git", "push", "origin", "refs/heads/topic:refs/heads/topic"
    ] for call in push_calls)
    assert store.path.read_bytes() == notes_before
