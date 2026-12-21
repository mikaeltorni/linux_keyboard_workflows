"""Filter out default-branch deliveries owned by still-running ACC agents."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from functools import partial
from pathlib import Path
import re
import subprocess
from typing import Any

from ..agent_monitor import published_status
from ..agent_monitor.tracker_state import KBW_IN_PROGRESS_NOTE_ID_ENV, default_state_dir
from .default_branch_review import DefaultBranch
from .project_unpushed import _run_git, session_branch_start

_MERGE_BRANCH_RE = re.compile(r"Merge branch '([^']+)'(?:\s.*)?$")
_ACTIVE_PLAN_COMMIT_RE = re.compile(r"\b[0-9a-f]{7,40}\b")
_ACTIVE_PLAN_PATH_RE = re.compile(r"/[^\s`'\"<>|),;]+")
_LEGACY_NOTE_ID_ENV = "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID"
_MAX_ANCESTRY_STEPS = "512"


def is_running_session(row: object) -> bool:
    """Return whether one published ACC session row represents a still-running agent.

    Parameters: row - published ACC status row or arbitrary value.
    Returns: True when run_active is truthy or phase is RUNNING, else False.
    """
    print(f"row={object.__repr__(row)}")
    result = isinstance(row, Mapping) and (
        bool(row.get("run_active"))
        or str(row.get("phase") or "").strip().upper() == "RUNNING"
    )
    print(result)
    return result


def live_published_sessions() -> tuple[dict[str, Any], ...]:
    """Read fresh ACC published session rows for running-agent and owner checks.

    Parameters: none.
    Returns: tuple of session dicts when the snapshot is fresh, otherwise empty.
    """
    print("parameters=none")
    snapshot = published_status.read_published_snapshot()
    entries = snapshot.get("entries", ()) if published_status.snapshot_is_fresh(snapshot) else ()
    result = tuple(row for row in entries if isinstance(row, dict))
    print(f"session_count={len(result)}")
    return result


def _normalize_path(raw: object) -> str:
    """Normalize an absolute checkout path without requiring it to exist on disk.

    Parameters: raw - candidate path string or other value.
    Returns: resolved absolute path string, or empty string when invalid.
    """
    print(f"raw={raw!r}")
    result = ""
    if isinstance(raw, str):
        text = raw.strip()
        if text:
            try:
                result = str(Path(text).expanduser().resolve(strict=False))
            except OSError:
                result = text
    print(result)
    return result


def _running_active_plan_evidence(
    running_tmux: set[str],
    running_notes: set[str],
) -> tuple[set[str], set[str]]:
    """Read current active workflow plans (excluding archives) for running sessions.

    Parameters: running_tmux - active ACC tmux session names;
        running_notes - active ACC note ids.
    Returns: (normalized path candidates, lowercase 7-40 hex commit prefixes) from active plans.
    """
    print(f"running_tmux={sorted(running_tmux)} running_notes={sorted(running_notes)}")
    from . import default_review_queue as queue

    paths: set[str] = set()
    commits: set[str] = set()
    if not running_tmux and not running_notes:
        result = (paths, commits)
        print(result)
        return result
    workflow_dir = default_state_dir() / queue.WORKFLOW_DIRNAME
    registry = queue._registry_sessions(None)
    for session_id, record in registry.items():
        if not isinstance(record, dict):
            continue
        tmux = str(record.get("tmux_name") or "").strip()
        launch_env = record.get("launch_env") if isinstance(record.get("launch_env"), dict) else {}
        note = str(
            launch_env.get(KBW_IN_PROGRESS_NOTE_ID_ENV)
            or launch_env.get(_LEGACY_NOTE_ID_ENV)
            or ""
        ).strip()
        if not ((tmux and tmux in running_tmux) or (note and note in running_notes)):
            continue
        plan = workflow_dir / f"{session_id}.md"
        try:
            text = plan.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for match in _ACTIVE_PLAN_PATH_RE.findall(text):
            cleaned = match.rstrip(".,:")
            if "/.worktrees/" in cleaned:
                norm = _normalize_path(cleaned)
                if norm:
                    paths.add(norm)
        for token in _ACTIVE_PLAN_COMMIT_RE.findall(text.lower()):
            commits.add(token)
    result = (paths, commits)
    print(result)
    return result


def _running_owner_scope(
    primary: str,
    running_sessions: Sequence[Mapping[str, Any]],
) -> tuple[set[str], set[str], bool, set[str]]:
    """Collect linked worktree paths, basenames, primary activity, and plan commit prefixes for running agents.

    Parameters: primary - primary Git checkout path; running_sessions - active ACC rows.
    Returns: (linked worktree paths, linked worktree names, whether primary is active, active-plan commit prefixes).
    """
    print(f"primary={primary} running_sessions=<{len(running_sessions)} sessions>")
    from . import default_review_queue as queue

    primary_norm = _normalize_path(primary)
    running_paths: set[str] = set()
    running_names: set[str] = set()
    running_tmux: set[str] = set()
    running_notes: set[str] = set()
    running_commits: set[str] = set()
    primary_running = False

    for row in running_sessions:
        tmux = str(row.get("tmux_name") or "").strip()
        note = str(row.get("note_id") or "").strip()
        if tmux:
            running_tmux.add(tmux)
        if note:
            running_notes.add(note)
        raw_reviews = row.get("review_worktrees")
        review_paths = [
            norm for item in (raw_reviews if isinstance(raw_reviews, (list, tuple)) else ())
            if (norm := _normalize_path(item))
        ]
        for norm in review_paths:
            if norm == primary_norm:
                primary_running = True
            else:
                running_paths.add(norm)
                running_names.add(Path(norm).name)
        wt_norm = _normalize_path(row.get("worktree_path"))
        if wt_norm:
            if wt_norm == primary_norm:
                if not review_paths:
                    primary_running = True
            else:
                running_paths.add(wt_norm)
                running_names.add(Path(wt_norm).name)

    if running_tmux or running_notes:
        plan_paths, plan_commits = _running_active_plan_evidence(running_tmux, running_notes)
        running_commits.update(plan_commits)
        for norm in plan_paths:
            if norm != primary_norm:
                running_paths.add(norm)
                running_names.add(Path(norm).name)
        for path, pairs in queue.model_status_worktree_owners().items():
            if any((t and t in running_tmux) or (n and n in running_notes) for t, n in pairs):
                norm = _normalize_path(path)
                if norm == primary_norm:
                    primary_running = True
                elif norm:
                    running_paths.add(norm)
                    running_names.add(Path(norm).name)
        for name, pairs in queue.workflow_worktree_owners().items():
            if any((t and t in running_tmux) or (n and n in running_notes) for t, n in pairs):
                running_names.add(name)
        for name, note_ids in queue.notes_worktree_owners().items():
            if any(n in running_notes for n in note_ids):
                running_names.add(name)
        for name, tmux in queue.live_title_worktree_sessions().items():
            if tmux in running_tmux:
                running_names.add(name)

    result = (running_paths, running_names, primary_running, running_commits)
    print(result)
    return result


def _list_linked_worktrees(primary: str, *, runner) -> tuple[tuple[str, str, str], ...]:
    """Read live linked Git worktrees with their branch names and HEAD revisions.

    Parameters: primary - primary Git checkout path; runner - Git subprocess runner.
    Returns: tuple of (normalized_path, branch_name, head_sha) for existing linked worktrees.
    """
    print(f"primary={primary} runner={runner}")
    primary_norm = _normalize_path(primary)
    porcelain = _run_git(runner, primary, ["worktree", "list", "--porcelain", "-z"])
    items: list[tuple[str, str, str]] = []
    for record in porcelain.split("\0\0"):
        fields = dict(line.split(" ", 1) for line in record.strip("\0").split("\0") if " " in line)
        raw_path = fields.get("worktree", "")
        norm = _normalize_path(raw_path)
        if not norm or norm == primary_norm or not Path(raw_path).is_dir():
            continue
        branch = fields.get("branch", "").removeprefix("refs/heads/")
        head = fields.get("HEAD", "")
        items.append((norm, branch, head))
    result = tuple(items)
    print(result)
    return result


def _worktree_owns_tip(
    default: DefaultBranch,
    tip: str,
    parents: list[str],
    subject: str,
    running_worktrees: Sequence[tuple[str, str, str]],
    *,
    runner,
) -> bool:
    """Check whether any running linked worktree produced the given default-branch tip.

    Parameters: default - pinned default branch; tip - delivery commit SHA;
        parents - parent SHAs of tip; subject - commit subject line;
        running_worktrees - (path, branch, head) tuples for running linked worktrees;
        runner - Git subprocess runner.
    Returns: True when one of running_worktrees owns tip, else False.
    """
    print(f"default={default.path} tip={tip} parents={parents} worktrees={len(running_worktrees)} runner={runner}")
    git = partial(_run_git, runner, default.path)
    match = _MERGE_BRANCH_RE.fullmatch(subject)
    merge_branch = match[1] if match else ""
    side_parents = set(parents[1:])
    owned = False

    if side_parents:
        for _wt_path, wt_branch, wt_head in running_worktrees:
            if wt_head and (wt_head == tip or wt_head in side_parents):
                owned = True
                break
            if merge_branch and wt_branch == merge_branch:
                owned = True
                break
            if wt_head and parents:
                chain = git([
                    "rev-list", "--first-parent", f"--max-count={_MAX_ANCESTRY_STEPS}",
                    wt_head, "--not", parents[0],
                ]).splitlines()
                if side_parents.intersection(chain):
                    owned = True
                    break
    else:
        for wt_path, wt_branch, wt_head in running_worktrees:
            if not wt_head or not wt_branch or wt_branch == default.branch:
                continue
            wt_git = lambda *args, path=wt_path: _run_git(runner, path, list(args))
            start = session_branch_start(wt_git, wt_branch)
            if not start or start == wt_head:
                continue
            chain = git([
                "rev-list", "--first-parent", f"--max-count={_MAX_ANCESTRY_STEPS}",
                f"{start}..{wt_head}",
            ]).splitlines()
            if tip in chain:
                owned = True
                break

    print(owned)
    return owned


def running_delivery_tips(
    default: DefaultBranch,
    tips: Sequence[str],
    sessions: Sequence[Mapping[str, Any]],
    *,
    runner=subprocess.run,
) -> frozenset[str]:
    """Identify default-branch delivery tips owned by agents that are still running.

    Parameters: default - pinned default branch; tips - candidate delivery SHAs;
        sessions - published ACC status rows; runner - Git subprocess runner.
    Returns: frozenset of tip SHAs that belong to currently running agents.
    """
    print(f"default={default.path} tips={len(tips)} sessions={len(sessions)} runner={runner}")
    running_sessions = [row for row in sessions if is_running_session(row)]
    if not tips or not running_sessions:
        result: frozenset[str] = frozenset()
        print(result)
        return result

    running_paths, running_names, primary_running, running_commits = _running_owner_scope(
        default.path, running_sessions,
    )
    linked = _list_linked_worktrees(default.path, runner=runner)
    running_linked = tuple(
        wt for wt in linked if wt[0] in running_paths or Path(wt[0]).name in running_names
    )
    if not running_linked and not primary_running and not running_commits:
        result = frozenset()
        print(result)
        return result

    history = _run_git(runner, default.path, ["show", "-s", "--format=%H %P%x09%s", *tips])
    metadata: dict[str, tuple[list[str], str]] = {}
    for line in history.splitlines():
        revisions, _, subject = line.partition("\t")
        fields = revisions.split()
        if fields:
            metadata[fields[0]] = (fields[1:], subject)

    excluded: set[str] = set()
    for tip in tips:
        parents, subject = metadata.get(tip, ([], ""))
        commit_ids = (tip, *parents[1:])
        if running_commits and any(
            cid.lower().startswith(prefix) for cid in commit_ids for prefix in running_commits
        ):
            excluded.add(tip)
            continue
        if running_linked and _worktree_owns_tip(default, tip, parents, subject, running_linked, runner=runner):
            excluded.add(tip)
        elif primary_running and len(parents) <= 1 and not _MERGE_BRANCH_RE.fullmatch(subject):
            excluded.add(tip)

    result = frozenset(excluded)
    print(result)
    return result


def exclude_running_tips(
    default: DefaultBranch,
    tips: Sequence[str],
    sessions: Sequence[Mapping[str, Any]],
    *,
    runner=subprocess.run,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Partition delivery tips into reviewable tips and those deferred for running agents.

    Parameters: default - pinned default branch; tips - ordered delivery SHAs;
        sessions - published ACC status rows; runner - Git subprocess runner.
    Returns: (reviewable_tips, running_tips) preserving the original order.
    """
    print(f"default={default.path} tips={len(tips)} sessions={len(sessions)} runner={runner}")
    running = running_delivery_tips(default, tips, sessions, runner=runner)
    reviewable = tuple(tip for tip in tips if tip not in running)
    deferred = tuple(tip for tip in tips if tip in running)
    result = (reviewable, deferred)
    print(result)
    return result
