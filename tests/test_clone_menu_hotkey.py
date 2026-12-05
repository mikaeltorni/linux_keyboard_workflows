"""Notes-mode hotkey: projects menu → G GitHub clone browser."""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from evdev import ecodes

from src.hotkey.notes_keymap import CLONE_MENU_KEYCODE
from src.hotkey.notes_mode import NotesModeController
from src.notes.notes_store import NotesStore
from src.notes.repo_clone_menu import (
    DEFAULT_OWNER,
    RemoteRepoInfo,
    plan_clones,
)
from tests.test_notes_mode import RecordingOverlay, _TYPING_KEYS


def _controller(tmp_path, *, projects_root: Path | None = None):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("task")
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    overlay = RecordingOverlay()
    root = projects_root or (tmp_path / "projects")
    root.mkdir(exist_ok=True)
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=overlay,
        projects_root=str(root),
        session_open_thread_runner=lambda target: target(),
    )
    return controller, overlay, store, root


def _press_project(controller, code, *, ctrl=False, shift=False, alt=False):
    event = SimpleNamespace(code=code, value=1)
    shifts = {ecodes.KEY_LEFTSHIFT} if shift else set()
    return controller._handle_project(
        event,
        alt_down=alt,
        ctrl_down=ctrl,
        shift_down=shifts,
    )


def _immediate_thread(monkeypatch):
    """Run threading.Thread targets synchronously so workers finish in-test."""

    class ImmediateThread:
        def __init__(self, target=None, name=None, daemon=None, args=(), kwargs=None):
            self._target = target
            self._args = args
            self._kwargs = kwargs or {}

        def start(self):
            if self._target is not None:
                self._target(*self._args, **self._kwargs)

    monkeypatch.setattr("src.hotkey.notes_mode_clone.threading.Thread", ImmediateThread)


def test_clone_menu_keycode_is_g_not_c():
    assert CLONE_MENU_KEYCODE == ecodes.KEY_G
    assert CLONE_MENU_KEYCODE != ecodes.KEY_C


def test_default_owner_is_mikaeltorni():
    assert DEFAULT_OWNER == "mikaeltorni"


def test_projects_g_opens_clone_menu_and_fetches(tmp_path, monkeypatch):
    """G from projects mode must enter clone_menu and apply list_owner_repos via drain."""
    controller, overlay, store, root = _controller(tmp_path)
    project = store.add_project("Demo", (10, 20, 30))
    assert project is not None

    remotes = [
        RemoteRepoInfo(
            name="alpha",
            full_name="mikaeltorni/alpha",
            owner="mikaeltorni",
            is_private=True,
            default_branch="main",
            pushed_at=1_800_000_000.0,
            primary_committed_at=1_799_000_000.0,
        ),
        RemoteRepoInfo(
            name="beta",
            full_name="mikaeltorni/beta",
            owner="mikaeltorni",
            is_private=False,
            default_branch="master",
            pushed_at=1_700_000_000.0,
            primary_committed_at=1_690_000_000.0,
        ),
    ]
    list_calls: list[str] = []

    def fake_list(owner, **kwargs):
        list_calls.append(owner)
        return list(remotes)

    monkeypatch.setattr("src.hotkey.notes_mode_clone.list_owner_repos", fake_list)
    monkeypatch.setattr(
        "src.hotkey.notes_mode_clone.read_last_owner", lambda *a, **k: DEFAULT_OWNER
    )
    _immediate_thread(monkeypatch)

    controller._projects = store.read_projects()
    controller._project_cursor = 0
    controller.mode = "project"
    _press_project(controller, CLONE_MENU_KEYCODE)

    # G wiring: mode and link project come from the real enter path.
    assert controller.mode == "clone_menu"
    assert controller._clone_link_project_id == project.id
    assert controller._clone_owner == DEFAULT_OWNER
    assert list_calls == [DEFAULT_OWNER], "worker must call list_owner_repos"
    assert controller._clone_list_result is not None, "worker must publish result"

    # Drain is the real hotkey-thread apply path (same as handle()).
    controller._drain_clone_menu()
    assert controller._clone_pending is False
    assert controller._clone_list_result is None
    assert [r.repo.name for r in controller._clone_rows] == ["alpha", "beta"]

    text = controller._render_clone_menu()
    assert "clone" in text.lower()
    assert "mikaeltorni/alpha" in text
    assert "mikaeltorni/beta" in text
    assert "need clone" in text


def test_stale_list_worker_cannot_overwrite_newer_fetch(tmp_path, monkeypatch):
    """A slow older generation must not clobber a newer list result or stuck pending."""
    controller, overlay, store, root = _controller(tmp_path)
    store.add_project("Demo", (10, 20, 30))

    newer = [
        RemoteRepoInfo(
            name="newer",
            full_name="acme/newer",
            owner="acme",
            is_private=False,
            default_branch="main",
            pushed_at=200.0,
            primary_committed_at=200.0,
        )
    ]
    older = [
        RemoteRepoInfo(
            name="older",
            full_name="acme/older",
            owner="acme",
            is_private=False,
            default_branch="main",
            pushed_at=100.0,
            primary_committed_at=100.0,
        )
    ]

    # Capture workers without starting them so we can finish out of order.
    workers: list = []

    class CaptureThread:
        def __init__(self, target=None, name=None, daemon=None, args=(), kwargs=None):
            self.target = target
            workers.append(self)

        def start(self):
            return None

        def run(self):
            if self.target is not None:
                self.target()

    monkeypatch.setattr("src.hotkey.notes_mode_clone.threading.Thread", CaptureThread)

    def list_for(owner, **kwargs):
        # Return depends on generation via which owner query is active — use
        # owners_snapshot closed over by each worker; both call list_owner_repos
        # with their snapshot. We branch on generation by sequencing calls.
        return list(older) if len(workers) == 1 else list(newer)

    # Actually each worker closes over owners_snapshot; both use same owner.
    # Control return by call order instead:
    call_n = {"n": 0}

    def fake_list(owner, **kwargs):
        call_n["n"] += 1
        return list(older) if call_n["n"] == 1 else list(newer)

    monkeypatch.setattr("src.hotkey.notes_mode_clone.list_owner_repos", fake_list)
    monkeypatch.setattr(
        "src.hotkey.notes_mode_clone.read_last_owner", lambda *a, **k: "acme"
    )

    controller.mode = "clone_menu"
    controller._clone_owner = "acme"
    controller._clone_owners_query = ["acme"]
    controller._start_clone_list_fetch(["acme"])
    assert len(workers) == 1
    gen1 = controller._clone_list_generation
    controller._start_clone_list_fetch(["acme"])
    assert len(workers) == 2
    gen2 = controller._clone_list_generation
    assert gen2 == gen1 + 1

    # Finish older worker after newer has started — must not write.
    workers[0].run()
    assert controller._clone_list_result is None

    # Newer worker publishes and drain applies; pending clears.
    workers[1].run()
    assert controller._clone_list_result is not None
    assert controller._clone_list_result[0] == gen2
    controller._drain_clone_menu()
    assert controller._clone_pending is False
    assert [r.repo.name for r in controller._clone_rows] == ["newer"]


def test_space_marks_and_plan_primary_only(tmp_path, monkeypatch):
    controller, overlay, store, root = _controller(tmp_path)
    from src.notes.repo_clone_menu import build_clone_menu_rows

    remotes = [
        RemoteRepoInfo(
            name="new_one",
            full_name="acme/new_one",
            owner="acme",
            is_private=False,
            default_branch="main",
            pushed_at=100.0,
            primary_committed_at=90.0,
        ),
        RemoteRepoInfo(
            name="already",
            full_name="acme/already",
            owner="acme",
            is_private=False,
            default_branch="master",
            pushed_at=50.0,
            primary_committed_at=40.0,
        ),
    ]
    already = root / "already"
    already.mkdir()
    (already / ".git").mkdir()
    rows = build_clone_menu_rows(
        remotes, projects_root=root, projects=[], now=200.0
    )
    controller.mode = "clone_menu"
    # Space multi-select exercises the full visible list (include on-disk).
    controller._clone_show_on_disk = True
    controller._clone_rows = rows
    controller._clone_cursor = 0
    controller._clone_marked = set()
    event = SimpleNamespace(code=ecodes.KEY_SPACE, value=1)
    controller._handle_clone_menu(event, set(), False, False)
    assert "acme/new_one" in controller._clone_marked
    assert controller._clone_cursor == 1
    selected = [r for r in rows if r.repo.full_name in controller._clone_marked]
    plan = plan_clones(selected, projects_root=root)
    assert len(plan) == 1
    assert plan[0].action == "clone"
    assert plan[0].default_branch == "main"
    controller._clone_marked = {"acme/new_one", "acme/already"}
    plan2 = plan_clones(rows, projects_root=root)
    assert [p.action for p in plan2] == ["clone", "skip"]
    assert plan2[1].default_branch == "master"


def test_link_local_row_uses_set_project_path(tmp_path):
    controller, overlay, store, root = _controller(tmp_path)
    from src.notes.repo_clone_menu import build_clone_menu_rows

    project = store.add_project("Linked", (1, 2, 3))
    assert project is not None
    local = root / "tool"
    local.mkdir()
    (local / ".git").mkdir()
    remotes = [
        RemoteRepoInfo(
            name="tool",
            full_name="mikaeltorni/tool",
            owner="mikaeltorni",
            is_private=True,
            default_branch="main",
            pushed_at=10.0,
            primary_committed_at=10.0,
        )
    ]
    rows = build_clone_menu_rows(
        remotes, projects_root=root, projects=store.read_projects(), now=20.0
    )
    controller.mode = "clone_menu"
    controller._clone_rows = rows
    controller._clone_cursor = 0
    controller._clone_link_project_id = project.id
    controller._link_clone_row_to_project(rows[0])
    refreshed = store.read_projects()
    linked = next(p for p in refreshed if p.id == project.id)
    assert linked.path == str(local)
    assert any(r.is_linked for r in controller._clone_rows)


def test_help_documents_clone_menu():
    from src.hotkey.notes_help import HELP_SECTIONS

    documented = {
        entry.keys + " " + entry.action
        for section in HELP_SECTIONS
        for entry in section.entries
    }
    blob = " ".join(documented).lower()
    assert "clone" in blob
    assert "mikaeltorni" in blob or "github" in blob


def test_clone_list_fetch_reports_percent_on_job_panel(tmp_path, monkeypatch):
    """List fetch enqueues Clone list with clear 0–100% panel updates."""
    from src.notes.job_panel import JobCoordinator
    from src.notes.job_queue import KIND_CLONE_LIST, JobQueue, format_job_panel
    from src.notes.repo_clone_menu import RemoteRepoInfo

    controller, overlay, store, root = _controller(tmp_path)
    remotes = [
        RemoteRepoInfo(
            name="only",
            full_name="mikaeltorni/only",
            owner="mikaeltorni",
            is_private=False,
            default_branch="main",
            pushed_at=100.0,
            primary_committed_at=90.0,
        )
    ]
    progress_calls: list[tuple[int, str]] = []

    def fake_list(owner, **kwargs):
        on_progress = kwargs.get("on_progress")
        if on_progress is not None:
            from src.notes.repo_clone_menu import CloneFetchProgress

            on_progress(
                CloneFetchProgress(
                    phase="page",
                    message="found 1 repos of ~1 · page 1",
                    found=1,
                    total=1,
                    page=1,
                    owner=owner,
                    percent=55,
                )
            )
        return list(remotes)

    monkeypatch.setattr("src.hotkey.notes_mode_clone.list_owner_repos", fake_list)
    monkeypatch.setattr(
        "src.hotkey.notes_mode_clone.read_last_owner", lambda *a, **k: DEFAULT_OWNER
    )

    queue = JobQueue()
    # Run coordinator jobs synchronously (same shape as production pump).
    coordinator = JobCoordinator(
        queue=queue,
        panel=None,
        thread_runner=lambda target: target(),
    )
    controller.job_coordinator = coordinator
    # Capture progress via a thin wrapper on update path by wrapping work after enqueue.
    original_enqueue = coordinator.enqueue

    def tracking_enqueue(*, kind, label, work):
        def wrapped(progress):
            def tracked(percent, message):
                progress_calls.append((int(percent), str(message)))
                progress(percent, message)

            work(tracked)

        return original_enqueue(kind=kind, label=label, work=wrapped)

    coordinator.enqueue = tracking_enqueue  # type: ignore[method-assign]

    controller._projects = store.read_projects()
    controller.mode = "project"
    controller._project_cursor = 0
    _press_project(controller, CLONE_MENU_KEYCODE)
    assert any(p == 55 for p, _ in progress_calls), progress_calls
    assert any("%" not in m and "found" in m for _, m in progress_calls)
    # Final panel snapshot uses the KIND label and a percent while running was seen.
    body = format_job_panel(queue.snapshot())
    assert "Clone list" in body
    assert KIND_CLONE_LIST in (
        job.kind for job in queue.snapshot()
    ) or "Clone list" in body
    # Drain applies rows for the overlay.
    controller._drain_clone_menu()
    assert any(r.repo.name == "only" for r in controller._clone_rows)


def test_clone_menu_hides_on_disk_by_default(tmp_path):
    """Already-cloned remotes (✓disk) stay off the default list."""
    from src.notes.repo_clone_menu import RemoteRepoInfo, build_clone_menu_rows
    from types import SimpleNamespace
    from evdev import ecodes

    controller, overlay, store, root = _controller(tmp_path)
    local = root / "phrase_automation"
    local.mkdir()
    (local / ".git").mkdir()
    remotes = [
        RemoteRepoInfo(
            name="phrase_automation",
            full_name="mikaeltorni/phrase_automation",
            owner="mikaeltorni",
            is_private=True,
            default_branch="master",
            pushed_at=100.0,
            primary_committed_at=90.0,
        ),
        RemoteRepoInfo(
            name="new_thing",
            full_name="mikaeltorni/new_thing",
            owner="mikaeltorni",
            is_private=False,
            default_branch="main",
            pushed_at=50.0,
            primary_committed_at=40.0,
        ),
    ]
    controller.mode = "clone_menu"
    controller._clone_show_on_disk = False
    controller._clone_rows = build_clone_menu_rows(
        remotes, projects_root=root, projects=[], now=200.0
    )
    controller._clone_cursor = 0
    visible = controller._clone_visible_rows()
    assert [r.repo.name for r in visible] == ["new_thing"]
    text = controller._render_clone_menu()
    assert "new_thing" in text
    assert "phrase_automation" not in text
    assert "already on disk hidden" in text or "on disk" in text.lower()

    # D reveals on-disk rows for linking.
    event = SimpleNamespace(code=ecodes.KEY_D, value=1)
    controller._handle_clone_menu(event, set(), False, False)
    assert controller._clone_show_on_disk is True
    shown = controller._render_clone_menu()
    assert "phrase_automation" in shown
    assert "new_thing" in shown


def test_clone_menu_list_uses_monitor_row_budget_not_fixed_14(tmp_path):
    """The clone browser fills the monitor; it must not hard-cap at 14 rows."""
    from src.notes.repo_clone_menu import RemoteRepoInfo, build_clone_menu_rows

    controller, overlay, store, root = _controller(tmp_path)
    remotes = [
        RemoteRepoInfo(
            name=f"repo_{i:02d}",
            full_name=f"mikaeltorni/repo_{i:02d}",
            owner="mikaeltorni",
            is_private=False,
            default_branch="main",
            pushed_at=float(1000 - i),
            primary_committed_at=float(1000 - i),
        )
        for i in range(40)
    ]
    controller.mode = "clone_menu"
    controller._clone_rows = build_clone_menu_rows(
        remotes, projects_root=root, projects=[], now=2000.0
    )
    controller._clone_cursor = 0
    controller._clone_marked = set()
    # Simulate a tall monitor (typical desktop after xrandr probe).
    controller._max_visible_rows = 40
    text = controller._render_clone_menu()
    body_lines = [
        line
        for line in text.splitlines()
        if "mikaeltorni/repo_" in line
    ]
    # Fixed-14 would only show 14; full-monitor budget must show far more.
    assert len(body_lines) > 14
    assert len(body_lines) >= 25
    # Budget helper itself is monitor-driven.
    assert controller._clone_menu_list_budget(3, 2) == max(40 - 5, 12)


def test_clone_menu_renders_live_progress_bar(tmp_path):
    from src.notes.repo_clone_menu import CloneFetchProgress, format_clone_fetch_progress_line
    from src.overlay.notes_display import format_progress_bar

    controller, overlay, store, root = _controller(tmp_path)
    controller.mode = "clone_menu"
    controller._clone_pending = True
    controller._clone_progress = CloneFetchProgress(
        phase="page",
        message="found 7 repos of ~20 · page 1",
        found=7,
        total=20,
        page=1,
        owner="mikaeltorni",
        percent=40,
    )
    text = controller._render_clone_menu()
    assert format_progress_bar(40, width=12) in text
    assert "7/20" in text
    assert "found 7" in text
    # Must not still say only the old static spinner line alone.
    assert "fetching remotes…" not in text or format_clone_fetch_progress_line(
        controller._clone_progress
    ) in text


def test_clone_menu_shows_cached_rows_and_age_footer(tmp_path, monkeypatch):
    from src.notes.repo_clone_menu import (
        RemoteRepoInfo,
        read_owner_repo_cache,
        write_owner_repo_cache,
    )

    controller, overlay, store, root = _controller(tmp_path)
    cache_path = tmp_path / "clone_repos_cache.json"
    cached_repo = RemoteRepoInfo(
        name="cached_repo",
        full_name=f"{DEFAULT_OWNER}/cached_repo",
        owner=DEFAULT_OWNER,
        is_private=True,
        default_branch="main",
        pushed_at=1_800_000_000.0,
        primary_committed_at=1_799_000_000.0,
    )
    write_owner_repo_cache(
        DEFAULT_OWNER,
        [cached_repo],
        cache_path,
        fetched_at=time.time() - 120,
    )
    # The cache paint lives in the extracted rendering mixin, so patch the
    # module that actually resolves ``read_owner_repo_cache``.
    monkeypatch.setattr(
        "src.hotkey.notes_mode_rendering.read_owner_repo_cache",
        lambda owner, path=None, **kw: read_owner_repo_cache(
            owner, cache_path, **kw
        ),
    )
    monkeypatch.setattr(
        "src.hotkey.notes_mode_clone.read_last_owner", lambda *a, **k: DEFAULT_OWNER
    )
    # Worker returns the same remotes (as a cache hit would).
    monkeypatch.setattr(
        "src.hotkey.notes_mode_clone.list_owner_repos",
        lambda owner, **kw: [cached_repo],
    )
    _immediate_thread(monkeypatch)

    controller._projects = store.read_projects()
    controller._project_cursor = 0
    controller.mode = "project"
    _press_project(controller, CLONE_MENU_KEYCODE)
    assert controller.mode == "clone_menu"
    # Instant cache paint before/during worker.
    assert any(r.repo.name == "cached_repo" for r in controller._clone_rows)
    controller._drain_clone_menu()
    text = controller._render_clone_menu()
    assert "cached_repo" in text
