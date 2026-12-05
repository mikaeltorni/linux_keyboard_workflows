"""P from the main notes list must paint every project without synchronous Git.

Coverage inventory:
- Success: unshifted KEY_P lists every project name, including a hidden one,
  on the first overlay update, twice in a row.
- Boundary: 6 tagged repos and 24 tagged repos keep notes-document reads flat
  (not one read per project). Cap is 8 reads per open.
- Rejection: a Git runner that records and raises is not called during handle.
  The same cache callback does not repaint after the mode leaves the menu.
- Seeded memory: gauge, workspace placement, commit age, diff, visibility, and
  GitHub star/fork text are on the first paint. A later cache callback adds
  an age that was cold at open.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

from evdev import ecodes

from src.hotkey.notes_mode import NotesModeController
from src.notes.notes_store import NotesStore
from src.notes.project_commits import ProjectCommitAgeCache, ProjectCommitDaysCache
from src.notes.project_diffstat import ProjectDiffStatCache
from src.notes.project_github_stats import ProjectGithubStats, ProjectGithubStatsCache
from src.notes.project_unpushed import ProjectUnpushedCache, ProjectVisibilityCache
from tests.test_notes_mode import RecordingOverlay, _controller, _event

_MAX_DOCUMENT_READS = 8


def _repo(root: Path, name: str) -> Path:
    """Create a directory that the project caches accept as a checkout.

    Parameters: root - temporary parent; name - directory name.
    Returns: the created repository path.
    """
    print(f"root={root} name={name}")
    path = root / name
    path.mkdir()
    (path / ".git").mkdir()
    print(path)
    return path


def _raising_runner(calls: list):
    """Return a subprocess runner that records the call and refuses it.

    Parameters: calls - shared list of observed runner invocations.
    Returns: the runner callable.
    """
    print(f"calls={calls}")

    def runner(*args, **kwargs):
        """Record one forbidden Git or gh call and raise.

        Parameters: args - command positional args; kwargs - runner keywords.
        Returns: None. Raises AssertionError.
        """
        print(f"args={args} kwargs={kwargs}")
        calls.append(("git", args, kwargs))
        raise AssertionError("Git must not run during the projects-menu open")

    print(runner)
    return runner


def _hold_threads(calls: list):
    """Return a thread factory that records work and does not run it.

    Parameters: calls - shared list that receives scheduled callables.
    Returns: the factory callable.
    """
    print(f"calls={calls}")

    def factory(target):
        """Remember one background job.

        Parameters: target - zero-argument worker the cache wanted to start.
        Returns: None.
        """
        print(f"target={target}")
        calls.append(("scheduled", target))
        print(None)

    print(factory)
    return factory


def _install_caches(controller: NotesModeController, calls: list) -> None:
    """Replace menu Git caches so an open can only schedule work.

    Parameters: controller - notes controller under test; calls - recorded
        runner and thread-factory activity.
    Returns: None.
    """
    print(f"controller={object.__repr__(controller)} calls={calls}")
    runner = _raising_runner(calls)
    hold = _hold_threads(calls)
    controller._project_unpushed_cache = ProjectUnpushedCache(
        runner=runner,
        thread_factory=hold,
        on_update=controller._on_browse_git_cache_update,
    )
    controller._project_commit_age_cache = ProjectCommitAgeCache(
        runner=runner,
        thread_factory=hold,
        on_update=controller._on_browse_git_cache_update,
    )
    controller._project_commit_days_cache = ProjectCommitDaysCache(
        runner=runner,
        thread_factory=hold,
        on_update=controller._on_browse_git_cache_update,
    )
    controller._project_diff_stat_cache = ProjectDiffStatCache(
        runner=runner,
        thread_factory=hold,
        on_update=controller._on_browse_git_cache_update,
    )
    controller._project_visibility_cache = ProjectVisibilityCache(
        runner=runner,
        thread_factory=hold,
        on_update=controller._on_visibility_cache_update,
    )
    controller._project_github_stats_cache = ProjectGithubStatsCache(
        runner=runner,
        thread_factory=hold,
        on_update=controller._on_visibility_cache_update,
    )
    print(None)


def _add_catalog(store: NotesStore, root: Path, count: int) -> list[str]:
    """Add path-tagged projects plus one hidden project and one pathless project.

    Parameters: store - temporary notes store; root - directory for fake
        checkouts; count - how many ordinary tagged projects to add.
    Returns: every project name that the menu must paint.
    """
    print(f"store={object.__repr__(store)} root={root} count={count}")
    names: list[str] = []
    for index in range(count):
        name = f"proj-{count}-{index:02d}"
        project = store.add_project(name, (index % 200, 20, 40))
        assert project is not None
        store.set_project_path(project.id, str(_repo(root, name)))
        names.append(name)
    hidden = store.add_project(f"hidden-{count}", (9, 9, 9))
    assert hidden is not None
    store.set_project_path(hidden.id, str(_repo(root, f"hidden-{count}")))
    store.set_project_hidden(hidden.id, True)
    names.append(hidden.name)
    plain = store.add_project(f"plain-{count}", (8, 8, 8))
    assert plain is not None
    names.append(plain.name)
    print(names)
    return names


def _watch_document_reads(monkeypatch, notes_path: Path) -> list[int]:
    """Count NotesStore document loads for one notes file.

    Parameters: monkeypatch - pytest patch fixture; notes_path - notes.json
        whose loads should be counted.
    Returns: a list that grows by one per matching ``_read_document`` call.
    """
    print(f"monkeypatch={monkeypatch} notes_path={notes_path}")
    target = notes_path.resolve()
    real = NotesStore._read_document
    calls: list[int] = []

    def wrapped(self, *args, **kwargs):
        """Count a document load, then perform the real read.

        Parameters: self - notes store; args - unused positional args;
            kwargs - unused keyword args.
        Returns: the parsed notes document.
        """
        print(f"self={object.__repr__(self)} args={args} kwargs={kwargs}")
        if Path(self.path).resolve() == target:
            calls.append(1)
        result = real(self, *args, **kwargs)
        print(result)
        return result

    monkeypatch.setattr(NotesStore, "_read_document", wrapped)
    print(calls)
    return calls


def _press_p(controller: NotesModeController, overlay: RecordingOverlay, reads: list[int], git_calls: list):
    """Press unshifted P from the main list and collect the first paint.

    Parameters: controller - open notes controller; overlay - recording
        overlay; reads - document-read counter cleared for this press;
        git_calls - runner/scheduler log cleared for this press.
    Returns: the menu text from the latest overlay update.
    """
    print(
        f"controller={object.__repr__(controller)} overlay={object.__repr__(overlay)} "
        f"reads={reads} git_calls={git_calls}"
    )
    overlay.calls.clear()
    reads.clear()
    git_calls.clear()
    decision = controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert decision == (False, None, None)
    assert controller.mode == "project"
    text = overlay.updates[-1]
    print(text)
    return text


def _assert_names(text: str, names: list[str]) -> None:
    """Require every catalog name on one menu paint.

    Parameters: text - overlay update; names - expected project names.
    Returns: None.
    """
    print(f"text={text} names={names}")
    for name in names:
        assert name in text
    assert "no projects yet" not in text
    print(None)


def test_project_menu_p_open_paints_names_without_git(tmp_path, monkeypatch):
    """Two catalog sizes open twice without Git and without per-row reads.

    Parameters: tmp_path - temporary directory; monkeypatch - pytest patch fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    read_totals: list[int] = []
    for count in (6, 24):
        root = tmp_path / f"case-{count}"
        root.mkdir()
        controller, overlay, store = _controller(root, notes=["anchor task"])
        names = _add_catalog(store, root, count)
        reads = _watch_document_reads(monkeypatch, store.path)
        git_calls: list = []
        _install_caches(controller, git_calls)
        assert controller.open_for_trigger(ecodes.KEY_DOWN) == (False, None, None)
        for _round in range(2):
            if controller.mode != "view":
                controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
                assert controller.mode == "view"
            text = _press_p(controller, overlay, reads, git_calls)
            _assert_names(text, names)
            assert [item for item in git_calls if item[0] == "git"] == []
            assert len(reads) <= _MAX_DOCUMENT_READS
            read_totals.append(len(reads))
    small = read_totals[0]
    large = read_totals[2]
    assert large - small <= 2
    print(None)


def _seed_runner(age_seconds: float):
    """Return a Git runner that reports one commit age and one diff.

    Parameters: age_seconds - age the commit-age cache should observe.
    Returns: the runner callable.
    """
    print(f"age_seconds={age_seconds}")

    def runner(command, **kwargs):
        """Answer the Git commands used by a cold age or diff fill.

        Parameters: command - argv list; kwargs - unused runner keywords.
        Returns: a completed process with canned stdout.
        """
        print(f"command={command} kwargs={kwargs}")
        from subprocess import CompletedProcess

        args = list(command)
        if "log" in args:
            stamp = str(int(time.time() - age_seconds))
            result = CompletedProcess(args, 0, stdout=f"{stamp}\n", stderr="")
            print(result)
            return result
        if "rev-parse" in args:
            result = CompletedProcess(args, 0, stdout="abc\n", stderr="")
            print(result)
            return result
        if "diff" in args:
            result = CompletedProcess(args, 0, stdout="60\t24\tfile.py\n", stderr="")
            print(result)
            return result
        result = CompletedProcess(args, 0, stdout="", stderr="")
        print(result)
        return result

    print(runner)
    return runner


class _FakeTimer:
    """Record a deferred repaint without starting a real timer thread.

    Parameters: none on the class.
    Returns: None.
    """

    scheduled: list["_FakeTimer"] = []

    def __init__(self, interval, target):
        """Remember the timer callback.

        Parameters: self - the timer; interval - delay in seconds; target -
            callable the production timer would run.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} interval={interval} target={target}")
        self.interval = interval
        self.target = target
        self.daemon = False
        print(None)

    def start(self):
        """Record this timer as armed.

        Parameters: self - the timer.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        _FakeTimer.scheduled.append(self)
        print(None)

    def cancel(self):
        """Ignore cancellation; the test runs targets itself.

        Parameters: self - the timer.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        print(None)


def _flush_repaint(controller: NotesModeController) -> None:
    """Run the coalesced repaint once the quiet window has elapsed.

    Parameters: controller - notes controller holding the repaint timer.
    Returns: None.
    """
    print(f"controller={object.__repr__(controller)}")
    assert _FakeTimer.scheduled, "cache callback did not schedule a repaint"
    _FakeTimer.scheduled[-1].target()
    controller._browse_git_repaint_last_update_at = 0.0
    assert _FakeTimer.scheduled, "repaint debounce did not re-arm"
    _FakeTimer.scheduled[-1].target()
    print(None)


def test_project_menu_paints_cached_rows_and_refreshes_when_git_lands(
    tmp_path, monkeypatch
):
    """Seeded decorations paint immediately, and a later result repaints only this menu.

    Parameters: tmp_path - temporary directory; monkeypatch - pytest patch fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    controller, overlay, store = _controller(tmp_path, notes=["anchor task"])
    focus_path = _repo(tmp_path, "focus")
    late_path = _repo(tmp_path, "late")
    focus = store.add_project("FocusApp", (10, 20, 30))
    late = store.add_project("LateApp", (30, 20, 10))
    assert focus is not None and late is not None
    store.set_project_path(focus.id, str(focus_path))
    store.set_project_path(late.id, str(late_path))
    store.set_project_workspace(focus.id, 4)
    store.set_workspace_monitor(4, 2)
    store.set_workspace_tile(4, "right")
    store.add("open work", project=focus.id)
    assert controller.done_store is not None
    controller.done_store.add("finished work", project=focus.id)
    git_calls: list = []
    _install_caches(controller, git_calls)
    controller._project_commit_age_cache._runner = _seed_runner(7200)
    controller._project_diff_stat_cache._runner = _seed_runner(7200)
    seeded_age = controller._project_commit_age_cache.get(focus_path)
    seeded_diff = controller._project_diff_stat_cache.get_summary(focus_path)
    assert seeded_age is not None and seeded_diff is not None
    controller._project_visibility_cache.put(focus_path, "public")
    key = str(focus_path.expanduser().resolve(strict=False))
    controller._project_github_stats_cache._entries[key] = (
        ProjectGithubStats(7, 2, "acme/focus"),
        time.monotonic(),
        False,
    )
    controller._project_commit_age_cache._runner = _raising_runner(git_calls)
    controller._project_diff_stat_cache._runner = _raising_runner(git_calls)
    assert controller.open_for_trigger(ecodes.KEY_DOWN) == (False, None, None)
    reads = _watch_document_reads(monkeypatch, store.path)
    text = _press_p(controller, overlay, reads, git_calls)
    assert [item for item in git_calls if item[0] == "git"] == []
    focus_line = next(line for line in text.splitlines() if "FocusApp" in line)
    assert "50%" in focus_line and "1/2" in focus_line
    assert "W4" in focus_line and "M2" in focus_line and "TILE-RIGHT" in focus_line
    assert "2h" in focus_line
    assert "+60" in focus_line and "-24" in focus_line
    assert "[public]" in focus_line
    assert "★7" in focus_line and "⑂2" in focus_line
    assert "5h" not in text
    for line in text.splitlines():
        if "LateApp" in line or "FocusApp" in line:
            assert "%" in line

    controller._project_commit_age_cache._runner = _seed_runner(18000)
    controller._project_commit_age_cache.invalidate(late_path)
    late_age = controller._project_commit_age_cache.get(late_path)
    assert late_age is not None
    controller._project_commit_age_cache._runner = _raising_runner(git_calls)
    # Browse open and the menu prime can already hold a real coalescing
    # timer. Cancel it before the test timer is installed, or the burst
    # only increments the pending count and never arms a new timer.
    controller._cancel_browse_git_repaint()
    _FakeTimer.scheduled = []
    monkeypatch.setattr(threading, "Timer", _FakeTimer)
    overlay.calls.clear()
    for _burst in range(8):
        controller._project_commit_age_cache._on_update()
    assert len(_FakeTimer.scheduled) == 1
    _flush_repaint(controller)
    refreshed = overlay.updates[-1]
    assert "5h" in refreshed
    assert "LateApp" in refreshed and "FocusApp" in refreshed

    overlay.calls.clear()
    controller.mode = "agent"
    before = len(overlay.calls)
    controller._project_commit_age_cache._on_update()
    if _FakeTimer.scheduled:
        controller._browse_git_repaint_last_update_at = 0.0
        _FakeTimer.scheduled[-1].target()
    assert len(overlay.calls) == before
    assert controller.mode == "agent"
    print(None)
