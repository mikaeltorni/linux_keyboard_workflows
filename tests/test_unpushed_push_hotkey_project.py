"""Tests for test_unpushed_push_hotkey: project scenarios (moved from tests/test_unpushed_push_hotkey.py)."""
from __future__ import annotations

from tests import github_stub
from tests.test_unpushed_push_hotkey_support import *  # noqa: F401,F403
from tests.test_unpushed_push_hotkey_support import _ConfirmOverlay, _FakeCoordinator, _GRID_CHARS, _StubCommitDaysCache, _TYPING_KEYS, _busy_day_counts, _controller, _coordinator_controller, _is_grid_row, _mixed_visibility_runner, _press, _project_menu_controller, _tag_project_with_path, _visibility_runner  # noqa: F401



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

        def peek(self, repo_path):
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




def test_project_menu_render_does_not_call_gh_synchronously(tmp_path, monkeypatch):
    """The projects menu must not invoke the visibility runner inline.

    Parameters: tmp_path - temporary directory for the notes store and repo;
        monkeypatch - records gh calls.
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

    calls = tmp_path / "calls"
    monkeypatch.setenv(github_stub.LOG, str(calls))
    github_stub.set_visibility("*=PRIVATE")
    # Hold the worker. Prefetch schedules before the row is drawn, so a live
    # thread can classify the repo before peek and paint a real "[private]".
    scheduled: list = []
    controller._project_visibility_cache._thread_factory = scheduled.append
    menu = controller._render_project_menu()
    assert "AsyncVis" in menu
    assert not calls.exists()
    assert scheduled
    async_line = next(line for line in menu.splitlines() if "AsyncVis" in line)
    assert "[private]" not in async_line
    print(None)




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
    from src.notes.project_unpushed import ProjectVisibilityCache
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
    # Hold the lookups, so that no answer arrives between two drawings.
    controller._project_visibility_cache = ProjectVisibilityCache(thread_factory=[].append)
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
