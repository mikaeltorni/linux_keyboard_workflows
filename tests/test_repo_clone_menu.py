"""Unit tests for the projects-menu GitHub clone browser pure helpers."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from subprocess import CompletedProcess
from types import SimpleNamespace

from src.notes.repo_clone_menu import (
    CLONE_REPO_CACHE_TTL_SECONDS,
    DEFAULT_OWNER,
    CloneFetchProgress,
    CloneMenuRow,
    ClonePlanItem,
    RemoteRepoInfo,
    add_favourite_owner,
    age_seconds_from_epoch,
    build_clone_menu_rows,
    cache_is_fresh,
    clone_repo_primary_branch,
    format_clone_fetch_progress_line,
    format_clone_row_label,
    format_git_progress_bar,
    format_row_age_suffixes,
    format_status_markers,
    index_local_checkouts,
    list_owner_repos,
    normalize_owner,
    overall_clone_percent,
    parse_git_clone_progress_line,
    parse_iso_to_epoch,
    parse_remote_repo_payload,
    plan_clones,
    read_favourite_owners,
    read_last_owner,
    read_owner_repo_cache,
    remove_favourite_owner,
    suggest_project_label,
    suggest_project_name,
    write_favourite_owners,
    write_last_owner,
    write_owner_repo_cache,
)
from src.overlay.notes_display import format_commit_age_suffix, format_progress_bar


def _remote(
    name: str,
    *,
    owner: str = "mikaeltorni",
    pushed_at: float | None = 1_700_000_000.0,
    primary_at: float | None = 1_699_000_000.0,
    branch: str = "main",
    private: bool = True,
) -> RemoteRepoInfo:
    return RemoteRepoInfo(
        name=name,
        full_name=f"{owner}/{name}",
        owner=owner,
        is_private=private,
        default_branch=branch,
        pushed_at=pushed_at,
        primary_committed_at=primary_at,
    )


# --- normalize / parse -------------------------------------------------------


def test_normalize_owner_strips_at_url_and_slug():
    assert normalize_owner("@mikaeltorni") == "mikaeltorni"
    assert normalize_owner("mikaeltorni/phrase_automation") == "mikaeltorni"
    assert normalize_owner("https://github.com/acme/widgets") == "acme"
    assert normalize_owner("   ") == DEFAULT_OWNER
    assert normalize_owner(None) == DEFAULT_OWNER


def test_parse_iso_to_epoch_handles_z_suffix():
    epoch = parse_iso_to_epoch("2026-08-04T12:33:11Z")
    assert epoch is not None
    assert epoch > 1_700_000_000
    assert parse_iso_to_epoch("") is None
    assert parse_iso_to_epoch(None) is None


def test_parse_remote_repo_payload_from_cli_and_graphql_shapes():
    cli = {
        "name": "phrase_automation",
        "nameWithOwner": "mikaeltorni/phrase_automation",
        "isPrivate": True,
        "pushedAt": "2026-08-04T12:24:47Z",
        "defaultBranchRef": {"name": "master"},
    }
    parsed = parse_remote_repo_payload(cli, owner="mikaeltorni")
    assert parsed is not None
    assert parsed.name == "phrase_automation"
    assert parsed.default_branch == "master"
    assert parsed.pushed_at is not None
    assert parsed.primary_committed_at is None

    gql = {
        "name": "notes",
        "nameWithOwner": "mikaeltorni/notes",
        "isPrivate": True,
        "pushedAt": "2026-08-04T12:33:11Z",
        "defaultBranchRef": {
            "name": "main",
            "target": {"committedDate": "2026-08-04T12:33:10Z"},
        },
    }
    parsed_gql = parse_remote_repo_payload(gql, owner="mikaeltorni")
    assert parsed_gql is not None
    assert parsed_gql.default_branch == "main"
    assert parsed_gql.primary_committed_at is not None


# --- list via injectable runner ---------------------------------------------


def test_list_owner_repos_uses_graphql_payload_via_runner(tmp_path: Path):
    payload = {
        "data": {
            "repositoryOwner": {
                "repositories": {
                    "totalCount": 2,
                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                    "nodes": [
                        {
                            "name": "newer",
                            "nameWithOwner": "mikaeltorni/newer",
                            "isPrivate": True,
                            "pushedAt": "2026-08-04T12:00:00Z",
                            "defaultBranchRef": {
                                "name": "main",
                                "target": {"committedDate": "2026-08-04T11:00:00Z"},
                            },
                        },
                        {
                            "name": "older",
                            "nameWithOwner": "mikaeltorni/older",
                            "isPrivate": False,
                            "pushedAt": "2026-01-01T00:00:00Z",
                            "defaultBranchRef": {"name": "master", "target": None},
                        },
                    ],
                }
            }
        }
    }

    def fake_run(cmd, **kwargs):
        assert cmd[0] == "gh"
        assert "graphql" in cmd
        return CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")

    repos = list_owner_repos(
        "mikaeltorni",
        runner=fake_run,
        force_refresh=True,
        cache_path=tmp_path / "cache.json",
    )
    assert [r.name for r in repos] == ["newer", "older"]
    assert repos[0].default_branch == "main"
    assert repos[0].primary_committed_at is not None
    assert repos[1].default_branch == "master"


def test_list_owner_repos_falls_back_to_cli_when_graphql_fails(tmp_path: Path):
    cli_payload = [
        {
            "name": "only_cli",
            "nameWithOwner": "acme/only_cli",
            "isPrivate": False,
            "pushedAt": "2026-07-01T00:00:00Z",
            "defaultBranchRef": {"name": "main"},
        }
    ]
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(list(cmd))
        if "graphql" in cmd:
            return CompletedProcess(cmd, 1, stdout="", stderr="boom")
        if "repo" in cmd and "list" in cmd:
            return CompletedProcess(cmd, 0, stdout=json.dumps(cli_payload), stderr="")
        return CompletedProcess(cmd, 1, stdout="", stderr="nope")

    repos = list_owner_repos(
        "acme",
        runner=fake_run,
        force_refresh=True,
        cache_path=tmp_path / "cache.json",
    )
    assert len(repos) == 1
    assert repos[0].name == "only_cli"
    assert any("graphql" in c for c in calls)
    assert any("list" in c for c in calls)


# --- merge local + linked status --------------------------------------------


def test_build_rows_marks_local_linked_and_remote_only(tmp_path: Path):
    projects_root = tmp_path / "projects"
    projects_root.mkdir()
    local_repo = projects_root / "phrase_automation"
    local_repo.mkdir()
    (local_repo / ".git").mkdir()
    other_local = projects_root / "orphan_local"
    other_local.mkdir()
    (other_local / ".git").mkdir()

    remotes = [
        _remote("phrase_automation", pushed_at=300.0, primary_at=250.0, branch="master"),
        _remote("only_remote", pushed_at=200.0, primary_at=180.0),
        _remote("orphan_local", pushed_at=100.0, primary_at=90.0),
    ]
    projects = [
        SimpleNamespace(
            id="p1",
            name="Phrase",
            path=str(local_repo),
        )
    ]
    rows = build_clone_menu_rows(
        remotes,
        projects_root=projects_root,
        projects=projects,
        now=400.0,
    )
    assert [r.repo.name for r in rows] == [
        "phrase_automation",
        "only_remote",
        "orphan_local",
    ]
    linked = rows[0]
    assert linked.is_local and linked.is_linked
    assert linked.linked_project_names == ("Phrase",)
    assert linked.activity_age_seconds == 100.0
    assert linked.primary_age_seconds == 150.0

    remote_only = rows[1]
    assert not remote_only.is_local and not remote_only.is_linked

    local_unlinked = rows[2]
    assert local_unlinked.is_local and not local_unlinked.is_linked


def test_index_local_checkouts_only_git_top_level(tmp_path: Path):
    root = tmp_path / "projects"
    root.mkdir()
    (root / "with_git").mkdir()
    (root / "with_git" / ".git").mkdir()
    (root / "no_git").mkdir()
    (root / "file.txt").write_text("x", encoding="utf-8")
    index = index_local_checkouts(root)
    assert set(index) == {"with_git"}
    assert Path(index["with_git"]).name == "with_git"


# --- ages reuse notes display helpers ----------------------------------------


def test_row_age_suffixes_reuse_format_commit_age_suffix():
    row = CloneMenuRow(
        repo=_remote("x", pushed_at=0.0, primary_at=0.0, branch="main"),
        local_path=None,
        local_relative=None,
        linked_project_ids=(),
        linked_project_names=(),
        activity_age_seconds=3600.0,
        primary_age_seconds=7200.0,
    )
    text = format_row_age_suffixes(row)
    # Same helper the projects menu uses for the glyph/age token.
    assert format_commit_age_suffix(3600.0).strip() in text or "1h" in text
    assert "main" in text
    status = format_status_markers(row)
    assert "need clone" in status
    assert "✓disk" not in status
    label = format_clone_row_label(row, selected=True, marked=True)
    assert label.startswith("▶ ")
    assert "☑" in label
    assert "mikaeltorni/x" in label


# --- clone plan (primary branch only) ----------------------------------------


def test_plan_clones_skips_present_and_targets_primary_branch(tmp_path: Path):
    projects_root = tmp_path / "projects"
    projects_root.mkdir()
    existing = projects_root / "present"
    existing.mkdir()

    present_row = CloneMenuRow(
        repo=_remote("present", branch="master"),
        local_path=str(existing),
        local_relative="present",
        linked_project_ids=("p1",),
        linked_project_names=("P",),
        activity_age_seconds=10.0,
        primary_age_seconds=20.0,
    )
    missing_row = CloneMenuRow(
        repo=_remote("missing", branch="main"),
        local_path=None,
        local_relative=None,
        linked_project_ids=(),
        linked_project_names=(),
        activity_age_seconds=5.0,
        primary_age_seconds=6.0,
    )
    plan = plan_clones([present_row, missing_row], projects_root=projects_root)
    assert len(plan) == 2
    assert plan[0].action == "skip"
    assert plan[0].reason == "already present"
    assert plan[0].default_branch == "master"
    assert plan[1].action == "clone"
    assert plan[1].default_branch == "main"
    assert plan[1].target_path == str(projects_root / "missing")
    assert plan[1].full_name == "mikaeltorni/missing"
    # Multi-select mix: only clone actions would run; skip stays primary-flagged.
    assert all(isinstance(item, ClonePlanItem) for item in plan)
    assert all(item.default_branch in ("main", "master") for item in plan)


def test_plan_clones_empty_selection():
    assert plan_clones([], projects_root="/tmp/projects") == []


# --- favourite owners persistence --------------------------------------------


def test_favourite_owners_round_trip(tmp_path: Path):
    path = tmp_path / "clone_owners.json"
    assert read_favourite_owners(path) == []
    assert read_last_owner(path) == DEFAULT_OWNER

    written = write_favourite_owners(
        ["mikaeltorni", "@Acme", "mikaeltorni"],
        path,
        last_owner="acme",
    )
    assert written == ["mikaeltorni", "Acme"]
    assert read_favourite_owners(path) == ["mikaeltorni", "Acme"]
    assert read_last_owner(path) == "acme"

    add_favourite_owner("other", path)
    assert "other" in read_favourite_owners(path)
    remove_favourite_owner("ACME", path)
    assert "Acme" not in read_favourite_owners(path)
    assert "mikaeltorni" in read_favourite_owners(path)

    # Unknown keys preserved on rewrite.
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["future_flag"] = True
    path.write_text(json.dumps(raw), encoding="utf-8")
    write_last_owner("mikaeltorni", path)
    preserved = json.loads(path.read_text(encoding="utf-8"))
    assert preserved["future_flag"] is True
    assert preserved["last_owner"] == "mikaeltorni"


def test_default_owner_constant():
    assert DEFAULT_OWNER == "mikaeltorni"


# --- progress + disk cache ---------------------------------------------------


def test_format_clone_fetch_progress_line_uses_shared_progress_bar():
    progress = CloneFetchProgress(
        phase="page",
        message="found 12 repos of ~40 · page 1",
        found=12,
        total=40,
        page=1,
        owner="mikaeltorni",
        percent=34,
    )
    line = format_clone_fetch_progress_line(progress)
    assert format_progress_bar(34, width=12) in line
    assert "12/40" in line
    assert "found 12" in line


def test_owner_repo_cache_round_trip_and_freshness(tmp_path: Path):
    path = tmp_path / "clone_repos_cache.json"
    repos = [
        _remote("alpha", pushed_at=100.0, primary_at=90.0),
        _remote("beta", pushed_at=50.0, primary_at=40.0, branch="master"),
    ]
    write_owner_repo_cache("mikaeltorni", repos, path, fetched_at=1_000.0)
    loaded = read_owner_repo_cache("mikaeltorni", path)
    assert loaded is not None
    cached_repos, fetched_at = loaded
    assert fetched_at == 1_000.0
    assert [r.name for r in cached_repos] == ["alpha", "beta"]
    assert cached_repos[0].pushed_at == 100.0
    assert cached_repos[1].default_branch == "master"
    assert cache_is_fresh(1_000.0, now=1_000.0 + CLONE_REPO_CACHE_TTL_SECONDS - 1)
    assert not cache_is_fresh(1_000.0, now=1_000.0 + CLONE_REPO_CACHE_TTL_SECONDS + 1)


def test_list_owner_repos_cache_hit_skips_network(tmp_path: Path):
    path = tmp_path / "clone_repos_cache.json"
    write_owner_repo_cache(
        "mikaeltorni",
        [_remote("cached_one", pushed_at=10.0)],
        path,
        fetched_at=5_000.0,
    )
    calls: list[list[str]] = []

    def boom_run(cmd, **kwargs):
        calls.append(list(cmd))
        raise AssertionError("network must not run on fresh cache hit")

    progress: list[CloneFetchProgress] = []
    repos = list_owner_repos(
        "mikaeltorni",
        runner=boom_run,
        on_progress=progress.append,
        use_cache=True,
        force_refresh=False,
        cache_path=path,
        now=5_000.0 + 60.0,
    )
    assert [r.name for r in repos] == ["cached_one"]
    assert calls == []
    assert progress and progress[-1].from_cache is True
    assert progress[-1].found == 1


def test_list_owner_repos_force_refresh_and_progress_pages(tmp_path: Path):
    path = tmp_path / "clone_repos_cache.json"
    write_owner_repo_cache(
        "mikaeltorni",
        [_remote("stale", pushed_at=1.0)],
        path,
        fetched_at=1.0,
    )
    payload = {
        "data": {
            "repositoryOwner": {
                "repositories": {
                    "totalCount": 2,
                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                    "nodes": [
                        {
                            "name": "fresh_a",
                            "nameWithOwner": "mikaeltorni/fresh_a",
                            "isPrivate": True,
                            "pushedAt": "2026-08-04T12:00:00Z",
                            "defaultBranchRef": {
                                "name": "main",
                                "target": {"committedDate": "2026-08-04T11:00:00Z"},
                            },
                        },
                        {
                            "name": "fresh_b",
                            "nameWithOwner": "mikaeltorni/fresh_b",
                            "isPrivate": False,
                            "pushedAt": "2026-08-03T12:00:00Z",
                            "defaultBranchRef": {"name": "master", "target": None},
                        },
                    ],
                }
            }
        }
    }

    def fake_run(cmd, **kwargs):
        assert "graphql" in cmd
        return CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")

    progress: list[CloneFetchProgress] = []
    repos = list_owner_repos(
        "mikaeltorni",
        runner=fake_run,
        on_progress=progress.append,
        force_refresh=True,
        cache_path=path,
        now=10_000.0,
    )
    assert [r.name for r in repos] == ["fresh_a", "fresh_b"]
    phases = [p.phase for p in progress]
    assert "connect" in phases
    assert "page" in phases
    assert "done" in phases
    page_events = [p for p in progress if p.phase == "page"]
    assert page_events
    assert page_events[-1].found == 2
    assert page_events[-1].total == 2
    # Cache rewritten with network data.
    reloaded = read_owner_repo_cache("mikaeltorni", path)
    assert reloaded is not None
    assert [r.name for r in reloaded[0]] == ["fresh_a", "fresh_b"]


def test_list_owner_repos_reports_progress_without_total(tmp_path: Path):
    """CLI fallback still emits found counts for the progress bar."""
    path = tmp_path / "c.json"
    cli_payload = [
        {
            "name": f"r{i}",
            "nameWithOwner": f"acme/r{i}",
            "isPrivate": False,
            "pushedAt": "2026-07-01T00:00:00Z",
            "defaultBranchRef": {"name": "main"},
        }
        for i in range(1, 12)
    ]

    def fake_run(cmd, **kwargs):
        if "graphql" in cmd:
            return CompletedProcess(cmd, 1, stdout="", stderr="no gql")
        return CompletedProcess(cmd, 0, stdout=json.dumps(cli_payload), stderr="")

    progress: list[CloneFetchProgress] = []
    repos = list_owner_repos(
        "acme",
        runner=fake_run,
        on_progress=progress.append,
        force_refresh=True,
        cache_path=path,
    )
    assert len(repos) == 11
    assert any(p.phase == "cli" and p.found >= 10 for p in progress)


def test_age_suffixes_never_duplicate_identical_compact_labels():
    """Same compact ages must not render as smashed ``1y1y`` / ``5h 5h``."""
    year = 400 * 24 * 3600.0
    row = CloneMenuRow(
        repo=_remote("old", pushed_at=1.0, primary_at=1.0, branch="main"),
        local_path=None,
        local_relative=None,
        linked_project_ids=(),
        linked_project_names=(),
        activity_age_seconds=year,
        primary_age_seconds=year + 100.0,  # different seconds, same compact "1y"
    )
    text = format_row_age_suffixes(row)
    # Only one ◷ / one "1y" token for the shared age.
    assert text.count("1y") == 1
    assert "main" in text
    # Distinct compact labels keep both, without a second full ◷ marker.
    row2 = CloneMenuRow(
        repo=_remote("mix", pushed_at=1.0, primary_at=1.0, branch="master"),
        local_path=None,
        local_relative=None,
        linked_project_ids=(),
        linked_project_names=(),
        activity_age_seconds=3 * 3600.0,
        primary_age_seconds=2 * 24 * 3600.0,
    )
    text2 = format_row_age_suffixes(row2)
    assert "3h" in text2 and "2d" in text2 and "master" in text2
    assert text2.count("◷") == 1


def test_status_markers_say_disk_vs_need_clone():
    local = CloneMenuRow(
        repo=_remote("x"),
        local_path="/home/mk/projects/x",
        local_relative="x",
        linked_project_ids=("p1",),
        linked_project_names=("Proj",),
        activity_age_seconds=10.0,
        primary_age_seconds=10.0,
    )
    assert "✓disk" in format_status_markers(local)
    assert "linked:Proj" in format_status_markers(local)
    remote = CloneMenuRow(
        repo=_remote("y"),
        local_path=None,
        local_relative=None,
        linked_project_ids=(),
        linked_project_names=(),
        activity_age_seconds=None,
        primary_age_seconds=None,
    )
    assert format_status_markers(remote) == " [need clone]"


def test_local_match_by_github_slug_when_folder_renamed(tmp_path: Path):
    """A checkout whose folder ≠ repo name still counts as on-disk via origin."""
    projects_root = tmp_path / "projects"
    projects_root.mkdir()
    renamed = projects_root / "my-copy"
    renamed.mkdir()
    (renamed / ".git").mkdir()

    remotes = [_remote("phrase_automation", pushed_at=100.0, primary_at=90.0)]
    by_name = {"my-copy": str(renamed)}
    by_slug = {"mikaeltorni/phrase_automation": str(renamed)}
    rows = build_clone_menu_rows(
        remotes,
        projects_root=projects_root,
        projects=[],
        now=200.0,
        local_index=by_name,
        local_slug_index=by_slug,
    )
    assert len(rows) == 1
    assert rows[0].is_local
    assert rows[0].local_path == str(renamed)
    assert "✓disk" in format_status_markers(rows[0])


def test_corrupt_epoch_yields_no_age():
    # Epoch-0 with a modern clock is multi-decade noise — drop it.
    assert age_seconds_from_epoch(0.0, now=1_800_000_000.0) is None
    # Millisecond stamps normalise to seconds (~1s age here).
    age = age_seconds_from_epoch(1_800_000_000_000.0, now=1_800_000_001.0)
    assert age is not None and age < 10
    # Tiny synthetic offsets still work for unit tests (now=400, stamp=300).
    assert age_seconds_from_epoch(300.0, now=400.0) == 100.0


def test_parse_git_clone_progress_receiving_and_resolving():
    recv = parse_git_clone_progress_line(
        "Receiving objects:  45% (1234/2500), 1.20 MiB | 500.00 KiB/s"
    )
    assert recv is not None
    assert recv.percent == 45
    assert recv.stage == "Receiving objects"
    assert "1234/2500" in recv.detail
    resolve = parse_git_clone_progress_line("Resolving deltas:  80% (400/500), done.")
    assert resolve is not None
    assert resolve.percent == 80
    assert resolve.stage == "Resolving deltas"
    # CR-rewritten line
    cr = parse_git_clone_progress_line(
        "Receiving objects:  10% (1/10)\rReceiving objects:  90% (9/10)"
    )
    assert cr is not None and cr.percent == 90
    assert parse_git_clone_progress_line("Cloning into 'x'...") is None


def test_overall_clone_percent_and_label_suggestions():
    assert overall_clone_percent(repo_index=0, repo_count=2, stage_percent=50) == 25
    assert overall_clone_percent(repo_index=1, repo_count=2, stage_percent=100) == 100
    assert suggest_project_label("phrase_automation") == "PA"
    assert suggest_project_label("agent_command_center") == "ACC"
    assert suggest_project_label("webar-demo") == "WD"
    assert "Automation" in suggest_project_name("phrase_automation")
    bar = format_git_progress_bar(50, width=10)
    assert len(bar) == 10


def test_clone_streaming_invokes_progress_callback(tmp_path: Path):
    target = tmp_path / "fresh"
    item = ClonePlanItem(
        full_name="acme/fresh",
        name="fresh",
        default_branch="main",
        target_path=str(target),
        action="clone",
    )
    samples: list = []

    class FakeProc:
        def __init__(self):
            self.stderr = iter(
                list(
                    "Receiving objects:  50% (5/10)\n"
                    "Resolving deltas:  100% (2/2), done.\n"
                )
            )
            self.returncode = 0

        def read(self, n=1):
            try:
                return next(self.stderr)
            except StopIteration:
                return ""

        def wait(self, timeout=None):
            return 0

        def kill(self):
            return None

    class FakeStderr:
        def __init__(self, text):
            self._data = text
            self._i = 0

        def read(self, n=1):
            if self._i >= len(self._data):
                return ""
            ch = self._data[self._i]
            self._i += 1
            return ch

    class FakePopen:
        def __init__(self, cmd, **kwargs):
            self.stderr = FakeStderr(
                "Receiving objects:  50% (5/10)\n"
                "Resolving deltas: 100% (2/2), done.\n"
            )
            self.returncode = 0
            # Create the target so "exists" checks pass for later steps.
            Path(cmd[4]).mkdir(parents=True, exist_ok=True)

        def wait(self, timeout=None):
            return 0

        def kill(self):
            return None

    ok, msg = clone_repo_primary_branch(
        item,
        on_progress=samples.append,
        popen=FakePopen,
    )
    assert ok is True
    assert samples
    assert any(s.stage == "Receiving objects" for s in samples)
    assert any(s.percent == 100 for s in samples)
