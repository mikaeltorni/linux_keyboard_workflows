"""Persist approved push requests in Git and advance reviewed deliveries in order."""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
from dataclasses import replace
from functools import partial
from pathlib import Path

from ..agent_monitor.tracker_state import (
    KBW_IN_PROGRESS_NOTE_ID_ENV,
    KBW_NOTES_FILE_ENV,
    REGISTRY_RELATIVE,
    default_state_dir,
)
from .. import native
from .default_branch_review import (
    DefaultBranch,
    approval_prefix,
    approved_default_reviews,
    build_delivery_candidate,
    declared_branch,
    default_deliveries,
    is_ancestor,
    is_default_diverged,
    read_default_branch,
    review_targets,
    reviewed_range,
)
from .project_worktrees import list_worktree_records
from .running_review_filter import exclude_running_tips, live_published_sessions
from .skipped_reviews import skipped_deliveries
from .queue_walkthrough import with_walkthrough
from .job_queue import BackgroundJob, KIND_REPO_PUSH, STATUS_FAILED, STATUS_QUEUED
from .project_unpushed import UnpushedPushCandidate, _run_git

REQUESTS_REF = "refs/acc/push/"

CLI_WINDOW_IDS_FILENAME = "cli_window_ids.json"
CLI_WINDOW_LEDGER_FILENAME = "cli_window_id_ledger.sqlite3"
MODEL_STATUS_FILENAME = "model_status_bar.json"


def cli_window_display_ids(state_dir: Path | None = None) -> dict[str, int]:
    """Read ACC's permanent CLI window ids (the ``display_id`` digits).

    Parameters: state_dir - tracker state root override; defaults to the tracker
        state directory.
    Returns: map from note/instance identity to its permanent display id (the
        white digits painted at the terminal's top-left corner). Merges the live
        ``cli_window_ids.json`` windows with the full sqlite id ledger, so
        windows that already closed still resolve.
    """
    print(f"state_dir={state_dir}")
    root = state_dir or default_state_dir()
    result: dict[str, int] = {}
    path = root / CLI_WINDOW_IDS_FILENAME
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        payload = {}
    windows = payload.get("windows") if isinstance(payload, dict) else None
    for row in windows if isinstance(windows, list) else ():
        if not isinstance(row, dict):
            continue
        display_id = row.get("display_id")
        if isinstance(display_id, bool) or not isinstance(display_id, int) or display_id <= 0:
            continue
        for identity in (row.get("note_id"), row.get("instance_id")):
            if identity:
                result[str(identity)] = display_id
    ledger_path = root / CLI_WINDOW_LEDGER_FILENAME
    try:
        connection = sqlite3.connect(f"file:{ledger_path}?mode=ro", uri=True)
        try:
            for instance_id, display_id in connection.execute(
                "SELECT instance_id, display_id FROM ids"
            ):
                if (
                    instance_id
                    and isinstance(display_id, int)
                    and not isinstance(display_id, bool)
                    and display_id >= 0
                ):
                    result.setdefault(str(instance_id), display_id)
        finally:
            connection.close()
    except (sqlite3.Error, OSError):
        pass
    print(result)
    return result


def model_status_worktree_owners(state_dir: Path | None = None) -> dict[str, tuple[tuple[str, str], ...]]:
    """Map each published edited worktree path to its owning window identities.

    Parameters: state_dir - tracker state root override; defaults to the tracker
        state directory.
    Returns: map from absolute worktree path to ``(tmux_name, note_id)`` pairs
        taken from ``model_status_bar.json``, which persists worktree ownership
        beyond the live tmux sessions.
    """
    print(f"state_dir={state_dir}")
    path = (state_dir or default_state_dir()) / MODEL_STATUS_FILENAME
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        payload = {}
    owners: dict[str, list[tuple[str, str]]] = {}
    providers = payload.get("providers") if isinstance(payload, dict) else None
    for provider in providers if isinstance(providers, list) else ():
        agents = provider.get("agents") if isinstance(provider, dict) else None
        for agent in agents if isinstance(agents, list) else ():
            if not isinstance(agent, dict):
                continue
            tmux_name = str(agent.get("tmux_name") or "")
            note_id = str(agent.get("note_id") or "")
            if not tmux_name and not note_id:
                continue
            worktrees = agent.get("worktrees")
            for worktree in worktrees if isinstance(worktrees, list) else ():
                if isinstance(worktree, str) and worktree:
                    owners.setdefault(worktree, []).append((tmux_name, note_id))
    result = {key: tuple(dict.fromkeys(items)) for key, items in owners.items()}
    print(result)
    return result


def live_title_worktree_sessions(lister=None) -> dict[str, str]:
    """Map each live worktree directory name to the tmux session working in it.

    Parameters: lister - callable returning ``{tmux_name: window_title}`` for
        live ACC sessions; defaults to the live tmux probe.
    Returns: map from worktree directory name to tmux session name, parsed from
        live ACC window titles.
    """
    print(f"lister={lister}")
    from .agent_worktree_sessions import parse_session_title

    if lister is None:
        from ..agent_monitor.tmux_probe import default_list_tmux_window_titles

        lister = default_list_tmux_window_titles
    titles = lister() or {}
    result: dict[str, str] = {}
    for session_name in sorted(titles):
        record = parse_session_title(session_name, titles[session_name])
        if record is not None and record.worktree:
            result.setdefault(record.worktree, session_name)
    print(result)
    return result


NOTES_SESSION_DIRNAME = ".notes-session"
NOTES_FILENAME = "notes.json"
WORKFLOW_DIRNAME = "workflow"

_NOTES_OWNERS_CACHE: dict[str, tuple[float, dict[str, tuple[str, ...]]]] = {}
_PLAN_OWNERS_CACHE: dict[str, tuple[float, dict[str, tuple[tuple[str, str], ...]]]] = {}
_REGISTRY_CACHE: dict[str, tuple[float, dict[str, dict]]] = {}


def default_notes_path() -> Path:
    """Return the live notes document path for this app.

    Parameters: none.
    Returns: the ``KBW_NOTES_FILE`` override when set, else the
        project's ``.notes-session/notes.json`` when present, else the
        project-root ``notes.json``.
    """
    print("parameters=none")
    import os

    override = os.environ.get(KBW_NOTES_FILE_ENV)
    if override:
        result = Path(override)
        print(result)
        return result
    root = Path(__file__).resolve().parents[2]
    session = root / NOTES_SESSION_DIRNAME / NOTES_FILENAME
    result = session if session.exists() else root / NOTES_FILENAME
    print(result)
    return result


def notes_worktree_owners(notes_path: Path | None = None) -> dict[str, tuple[str, ...]]:
    """Map worktree directory names from persisted note titles to note ids.

    Parameters: notes_path - notes document override; defaults to
        :func:`default_notes_path`.
    Returns: map from worktree directory name to the note ids whose stored
        ``agent_task`` title names that worktree. Results are cached by file
        mtime so repeated panel refreshes stay cheap.
    """
    print(f"notes_path={notes_path}")
    from .agent_worktree_sessions import worktree_name_from_title

    path = notes_path or default_notes_path()
    try:
        mtime = path.stat().st_mtime
    except OSError:
        print({})
        return {}
    key = str(path)
    cached = _NOTES_OWNERS_CACHE.get(key)
    if cached is not None and cached[0] == mtime:
        print(cached[1])
        return cached[1]
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print({})
        return {}
    owners: dict[str, list[str]] = {}
    if isinstance(payload, dict):
        for collection in payload.values():
            if not isinstance(collection, list):
                continue
            for entry in collection:
                if not isinstance(entry, dict):
                    continue
                name = worktree_name_from_title(entry.get("agent_task"))
                note_id = str(entry.get("id") or "")
                if name and note_id:
                    owners.setdefault(name, []).append(note_id)
    result = {name: tuple(dict.fromkeys(ids)) for name, ids in owners.items()}
    _NOTES_OWNERS_CACHE[key] = (mtime, result)
    print(result)
    return result


def _registry_sessions(state_dir: Path | None) -> dict[str, dict]:
    """Read the tracker session registry, cached by file mtime.

    Parameters: state_dir - tracker state root override; defaults to the tracker
        state directory.
    Returns: map from session id to its registry record.
    """
    print(f"state_dir={state_dir}")
    path = (state_dir or default_state_dir()) / REGISTRY_RELATIVE
    try:
        mtime = path.stat().st_mtime
    except OSError:
        result: dict[str, dict] = {}
        print(f"session_count={len(result)}")
        return result
    key = str(path)
    cached = _REGISTRY_CACHE.get(key)
    if cached is not None and cached[0] == mtime:
        result = cached[1]
        print(f"session_count={len(result)}")
        return result
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        result = {}
        print(f"session_count={len(result)}")
        return result
    sessions = payload.get("sessions") if isinstance(payload, dict) else None
    result = sessions if isinstance(sessions, dict) else {}
    _REGISTRY_CACHE[key] = (mtime, result)
    print(f"session_count={len(result)}")
    return result


def workflow_worktree_owners(state_dir: Path | None = None) -> dict[str, tuple[tuple[str, str], ...]]:
    """Index workflow identities by basename for legacy taskbar labels.
    Parameters: state_dir - optional ACC state root.
    Returns: unique terminal and note pairs by checkout name.
    """
    print(f"state_dir={state_dir}")
    owners = {}
    for path, pairs in workflow_checkout_owners(state_dir).items():
        owners.setdefault(Path(path).name, []).extend(pairs)
    result = {name: tuple(dict.fromkeys(pairs)) for name, pairs in owners.items()}
    print(result)
    return result


def workflow_checkout_owners(state_dir: Path | None = None) -> dict[str, tuple[tuple[str, str], ...]]:
    """Map absolute checkout paths from saved workflow plans to window identities.

    Parameters: state_dir - tracker state root override; defaults to the tracker
        state directory.
    Returns: map from absolute checkout path to ``(tmux_name, note_id)`` pairs.
        Each plan file is named after its session id; the session registry maps
        that id to the window's tmux name and linked note id. Results are cached
        by the newest plan mtime.
    """
    print(f"state_dir={state_dir}")
    root = (state_dir or default_state_dir()) / WORKFLOW_DIRNAME
    try:
        plans = sorted(root.glob("*.md"))
        mtime = max((plan.stat().st_mtime for plan in plans), default=0.0)
    except OSError:
        print({})
        return {}
    if not plans:
        print({})
        return {}
    key = str(root)
    cached = _PLAN_OWNERS_CACHE.get(key)
    if cached is not None and cached[0] == mtime:
        print(cached[1])
        return cached[1]
    registry = _registry_sessions(state_dir)
    owners: dict[str, list[tuple[str, str]]] = {}
    for plan in plans:
        stem = plan.name.split(".")[0]
        try:
            text = plan.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        section = re.search(r"^## Edited worktrees[ \t]*$(.*?)(?=^#|\Z)", text, re.M | re.S)
        if not section:
            continue
        record = registry.get(stem) if isinstance(registry.get(stem), dict) else {}
        launch_env = record.get("launch_env") if isinstance(record.get("launch_env"), dict) else {}
        identity = (
            str(record.get("tmux_name") or ""),
            str(
                launch_env.get(KBW_IN_PROGRESS_NOTE_ID_ENV)
                or launch_env.get("PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID")
                or ""
            ),
        )
        if not any(identity):
            continue
        for line in section[1].splitlines():
            line = line.strip()
            if line.startswith("- "):
                entry = line[2:].strip().strip("`")
                if entry.startswith("/"):
                    owners.setdefault(entry, []).append(identity)
    result = {name: tuple(dict.fromkeys(ids)) for name, ids in owners.items()}
    _PLAN_OWNERS_CACHE[key] = (mtime, result)
    print(result)
    return result


def window_owner_label(row: dict, display_ids: dict[str, int], *, fallback=True) -> str:
    """Label one console row with its CLI window id, optionally falling back to the tmux name.

    Parameters: row - ACC status entry carrying note_id/tmux_name/key;
        display_ids - permanent window id map, fallback - allow a tmux label.
    Returns: the window's permanent id as text when published, else the tmux name or empty text.
    """
    print(f"row={row} display_ids={len(display_ids)} fallback={fallback}")
    tmux_name = str(row.get("tmux_name") or "")
    for identity in (row.get("note_id"), row.get("tmux_name"), row.get("key")):
        found = display_ids.get(str(identity or ""))
        if found is not None:
            print(str(found))
            return str(found)
    result = tmux_name if fallback else ""
    print(result)
    return result


def request_review_push(
    candidate: UnpushedPushCandidate, *, publish: bool = True, runner=subprocess.run,
) -> str:
    """Persist an explicit push request and attempt it if the reviewed history is ready.

    Parameters: candidate - exact reviewed range; publish - attempt publication now;
        runner - Git subprocess runner.
    Returns: a status message, or raises when the request could not be saved.
    """
    print(f"candidate={candidate} publish={publish} runner={runner}")
    try:
        saved = native.call("delivery_save", reviewed=reviewed_range(candidate),
                            declared=declared_branch(candidate.delivery_repo))
    except ValueError as error:
        raise RuntimeError(str(error)) from error
    result = advance_saved_submission(candidate, runner=runner, publish=publish) if saved else "Already published"
    print(result)
    return result


def advance_saved_submission(candidate: UnpushedPushCandidate, *, runner, publish=True) -> str:
    """Report a saved submission, advancing only the requested batch without recreating refs.
    Parameters: candidate - submitted delivery and original request snapshot; runner - Git runner;
        publish - try the remote now or report local queueing only.
    Returns: user-facing push or queue status.
    """
    print(f"candidate={candidate} runner={runner} publish={publish}")
    allowed = candidate.queued_request_heads
    if allowed is not None:
        allowed = (*allowed, candidate.review_head)
    published = advance_review_push_queue(candidate.delivery_repo, allowed=allowed, runner=runner) if publish else ""
    refreshed = read_default_branch(candidate.delivery_repo, runner=runner) if publish and not published else None
    if candidate.delivery_head and (
        published == candidate.delivery_head or (published and is_ancestor(
            candidate.delivery_repo, candidate.delivery_head, published, runner=runner,
        ))
    ):
        result = f"Pushed to {candidate.display_target}"
    elif refreshed is not None and is_default_diverged(refreshed, runner=runner):
        result = f"Push blocked for {candidate.display_target} · diverged from {refreshed.remote}/{refreshed.branch} — rebase before pushing"
    elif candidate.delivery_head:
        result = f"Queued for {candidate.display_target} · waiting for reviewed history or remote"
    else:
        result = f"Queued for {candidate.display_target} · waiting for the reviewed worktree to merge"
    print(result)
    return result


def request_prefix(default: DefaultBranch) -> str:
    """Match queue state to the exact reviewed destination.

    Parameters: default - pinned default branch.
    Returns: Git namespace for that remote and branch's requests.
    """
    print(f"default={default}")
    result = approval_prefix(default).replace("refs/acc/review/", REQUESTS_REF, 1)
    print(result)
    return result


def reviewed_task_base(primary: str, base: str, head: str, *, runner) -> str:
    """Advance the close diff only through verified reviews of this task.

    Parameters: primary - owning checkout; base - original task baseline;
        head - current linked checkout tip; runner - Git subprocess runner.
    Returns: last covered task revision, or the original baseline without proof.
    """
    print(f"primary={primary} base={base} head={head} runner={runner}")
    result = native.call("delivery_base", primary=str(primary), declared=declared_branch(primary), base=base, tip=head)
    print(result)
    return result


def advance_review_push_queue(
    primary: str, *, runner=subprocess.run, allowed: tuple[str, ...] | None = None,
) -> str:
    """Publish the furthest requested delivery that has a complete reviewed prefix.

    Parameters: primary - primary Git checkout; runner - Git subprocess runner; allowed - optional request heads in this batch.
    Returns: published integration commit, or an empty string while waiting or blocked by divergence.
    """
    print(f"primary={primary} runner={runner} allowed={allowed}")
    heads = None if allowed is None else list(allowed)
    published = native.call("delivery_advance", primary=str(primary), declared=declared_branch(primary), allowed=heads)
    result = published or ""
    print(result)
    return result


def delivery_checkout(default: DefaultBranch, tip: str, *, runner) -> tuple[str, str]:
    """Resolve a live linked worktree by the exact commit a merge integrated.

    Parameters: default - pinned default branch; tip - integration commit; runner - Git runner.
    Returns: checkout path and branch label, falling back to the primary checkout.
    """
    print(f"default={default} tip={tip} runner={runner}")
    git = partial(_run_git, runner, default.path)
    parents = git(["show", "-s", "--format=%P", tip]).split()
    heads = {tip, *parents[1:]}
    for record in git(["worktree", "list", "--porcelain", "-z"]).split("\0\0"):
        fields = dict(line.split(" ", 1) for line in record.strip("\0").split("\0") if " " in line)
        path, branch = fields.get("worktree"), fields.get("branch")
        if path and path != default.path and Path(path).is_dir() and fields.get("HEAD") in heads and branch:
            result = (path, branch.removeprefix("refs/heads/"))
            print(result)
            return result
    result = (default.path, default.branch)
    print(result)
    return result


def _pending_review_state(primary: str, *, runner) -> tuple[DefaultBranch | None, tuple[str, ...], tuple[str, ...]]:
    """Read saved requests and all earlier integrations blocking them.

    Parameters: primary - owning checkout; runner - Git subprocess runner.
    Returns: the destination, saved request heads, and blockers in delivery order.
    """
    print(f"primary={primary} runner={runner}")
    state = native.call("delivery_pending", primary=str(primary), declared=declared_branch(primary))
    result = (None, (), ())
    if state:
        result = (DefaultBranch.load(state["place"]), tuple(state["requests"]), tuple(state["blockers"]))
    print(result)
    return result


def _non_blocking_job_status(default: DefaultBranch, *, runner) -> tuple[str, str]:
    """Classify a queued push repository that currently has no review blockers.

    Parameters: default - pinned default branch; runner - Git subprocess runner.
    Returns: ``(status, message)`` pair distinguishing diverged remotes, publish-ready requests, and unmerged worktrees.
    """
    print(f"default={default} runner={runner}")
    if is_default_diverged(default, runner=runner):
        result = (STATUS_FAILED, f"Diverged from {default.remote}/{default.branch} — rebase before pushing")
        print(result)
        return result
    git = partial(_run_git, runner, default.path)
    prefix = request_prefix(default)
    refs = git(["for-each-ref", "--format=%(refname) %(objectname)", prefix])
    has_publishable = False
    has_unmerged = False
    for line in refs.splitlines():
        ref, _, oid = line.partition(" ")
        parts = ref.removeprefix(prefix).split("/")
        if not oid or parts[-1] != oid or is_ancestor(default.path, oid, default.published, runner=runner):
            continue
        if len(parts) == 2 and parts[0] == "merged":
            if is_ancestor(default.path, oid, default.head, runner=runner):
                has_publishable = True
        elif len(parts) == 3 and parts[0] == "worktree":
            if is_ancestor(default.path, oid, default.head, runner=runner):
                has_publishable = True
            else:
                has_unmerged = True
    if has_publishable or not has_unmerged:
        result = (STATUS_QUEUED, "Waiting to publish")
    else:
        result = (STATUS_QUEUED, "Waiting for worktree merge")
    print(result)
    return result


def next_queued_review(primary: str, *, runner=subprocess.run) -> UnpushedPushCandidate | None:
    """Load the oldest blocking delivery for the ten-second review shortcut.

    Parameters: primary - owning checkout; runner - Git subprocess runner.
    Returns: the next exact review or None.
    """
    print(f"primary={primary} runner={runner}")
    candidates = queued_review_candidates(primary, first_only=True, runner=runner)
    result = candidates[0] if candidates else None
    print(result)
    return result


def queued_review_candidates(
    primary: str,
    *,
    first_only: bool = False,
    snapshot: BackgroundJob | None = None,
    sessions=None,
    runner=subprocess.run,
) -> tuple[UnpushedPushCandidate, ...]:
    """Resolve saved blockers or discovered default deliveries in snapshot order, excluding running agents.

    Parameters: primary - owning checkout; first_only - resolve only the F5 target;
        snapshot - original jobs row; sessions - optional ACC status rows override; runner - Git runner.
    Returns: exact committed ranges in publication order, excluding deliveries owned by running agents.
    """
    print(
        f"primary={primary} first_only={first_only} snapshot={snapshot} "
        f"sessions={object.__repr__(sessions)} runner={runner}"
    )
    if snapshot and snapshot.review_head:
        default = read_default_branch(primary, runner=runner)
        if default is None or request_prefix(default) != snapshot.review_destination:
            print(())
            return ()
        current = review_targets(default, snapshot.review_requests, runner)
        blockers = tuple(tip for tip in current if tip in snapshot.review_blockers)
    else:
        default, requests, blockers = _pending_review_state(primary, runner=runner)
        if snapshot is not None and default is not None:
            if request_prefix(default) != snapshot.review_destination or not set(requests).intersection(snapshot.review_requests):
                print(())
                return ()
            blockers = tuple(tip for tip in blockers if tip in snapshot.review_blockers)
    if default is not None and blockers:
        active_sessions = live_published_sessions() if sessions is None else sessions
        blockers, _ = exclude_running_tips(default, blockers, active_sessions, runner=runner)
    candidates = []
    if default is not None and blockers:
        parents = {tip: base for base, tip in default_deliveries(default, runner=runner)}
        verified = approved_default_reviews(default, runner=runner) if snapshot and snapshot.review_head else set()
        skipped = skipped_deliveries(default) if snapshot else frozenset()
        for blocker in blockers:
            path, branch = delivery_checkout(default, blocker, runner=runner)
            candidate = build_delivery_candidate(
                default, path, branch, parents[blocker], blocker, True, runner=runner,
            )
            if candidate is None:
                break
            if snapshot is not None:
                candidate = replace(candidate, queued_request_heads=snapshot.review_requests,
                                    delivery_already_reviewed=blocker in verified)
            candidates.append(with_walkthrough(candidate, skipped, verified, snapshot, runner))
            if first_only:
                break
    result = tuple(candidates)
    print(result)
    return result


def _merge_paths(default, tips, runner):
    """Match saved merge subjects to linked checkouts even after their heads advance.
    Parameters: default - destination branch, tips - queued revisions, runner - Git runner.
    Returns: revision to checkout path for recognized local branch merges.
    """
    print(f"default={default} tips={tips} runner={runner}")
    paths = {row.branch: row.path for row in list_worktree_records(default.path, runner=runner)
             if row.branch and row.path != default.path}
    if not paths:
        print({})
        return {}
    history = _run_git(runner, default.path, ["show", "-s", "--format=%H %P%x09%s", *tips])
    result = {}
    for line in history.splitlines():
        revisions, _, subject = line.partition("\t")
        fields = revisions.split()
        match = re.fullmatch(r"Merge branch '([^']+)'(?:\s.*)?", subject)
        if len(fields) == 3 and match and match[1] in paths:
            result[fields[0]] = paths[match[1]]
    print(result)
    return result


def _job_window_numbers(path, primary, sessions, display_ids, worktree_owners,
                        title_owners, note_owners, plan_owners):
    """Resolve all published CLI numbers for one checkout, preferring live account labels.
    Parameters: path - delivery checkout, primary - main checkout, sessions - live ACC rows,
        display_ids - CLI ledger, worktree_owners - status map, title_owners - tmux titles,
        note_owners - note titles, plan_owners - recorded workflow edits.
    Returns: CLI numbers mapped to their panel labels.
    """
    print(f"path={path} primary={primary} sessions={object.__repr__(sessions)} "
          f"display_ids={object.__repr__(display_ids)} worktree_owners={object.__repr__(worktree_owners)} "
          f"title_owners={object.__repr__(title_owners)} note_owners={object.__repr__(note_owners)} "
          f"plan_owners={object.__repr__(plan_owners)}")
    rows = [row for row in sessions if path in (row.get("review_worktrees") or ())
            or row.get("worktree_path") == path]
    identities = list(worktree_owners.get(path, ()))
    if path != primary:
        name = Path(path).name
        identities.extend(plan_owners.get(name, ()))
        identities.extend(("", note) for note in note_owners.get(name, ()))
        if name in title_owners:
            identities.append((title_owners[name], ""))
    rows.extend({"tmux_name": tmux, "note_id": note} for tmux, note in identities)
    result = {}
    for row in rows:
        number = window_owner_label(row, display_ids, fallback=False)
        if number:
            instance = row.get("codex_instance")
            result.setdefault(number, f"{number} (CX{instance})" if instance else number)
    print(result)
    return result


def review_push_job(primary: str, sessions, *, runner=subprocess.run):
    """Build a jobs-bar row from Git refs independently of the initiating window.

    Parameters: primary - owning checkout; sessions - fresh ACC status rows; runner - Git subprocess runner.
    Returns: one queued or failed job for the destination, or None without unpublished requests.
    """
    print(f"primary={primary} sessions={object.__repr__(sessions)} runner={runner}")

    default, requests, blockers = _pending_review_state(primary, runner=runner)
    result = None
    if default is not None and requests:
        reviewable_blockers, running_blockers = exclude_running_tips(
            default, blockers, sessions, runner=runner,
        )
        sources = (sessions, cli_window_display_ids(), model_status_worktree_owners(),
                   live_title_worktree_sessions(), notes_worktree_owners(), workflow_worktree_owners())
        paths = _merge_paths(default, (*requests, *blockers), runner)
        owners = {}
        requested = {}
        waiting = {}
        display_blockers = reviewable_blockers or running_blockers
        for tips, labels in ((requests, requested), (display_blockers, waiting)):
            for tip in tips:
                path = paths.get(tip)
                if not path:
                    path, _ = delivery_checkout(default, tip, runner=runner)
                if path not in owners:
                    owners[path] = _job_window_numbers(path, default.path, *sources)
                labels.update(owners[path])
        label = Path(primary).name
        if requested:
            label += " · " + ", ".join(requested)
        if reviewable_blockers:
            status = STATUS_QUEUED
            detail = "Waiting on " + ", ".join(waiting.values()) if waiting else "Waiting for review"
        elif running_blockers:
            status = STATUS_QUEUED
            detail = (
                "Waiting on " + ", ".join(waiting.values()) + " (running)"
                if waiting else "Waiting for running agent"
            )
        else:
            status, detail = _non_blocking_job_status(default, runner=runner)
        result = BackgroundJob(f"review-push:{default.path}", KIND_REPO_PUSH, label, status=status, message=detail,
                               review_requests=requests, review_blockers=reviewable_blockers,
                               review_destination=request_prefix(default))
    print(result)
    return result


def clear_failed_review_push_requests(primary: str, *, runner=subprocess.run) -> bool:
    """Delete pending push requests only when the default branch is currently diverged.

    Parameters: primary - owning checkout; runner - Git subprocess runner.
    Returns: True when one or more failed push request refs were deleted, else False.
    """
    print(f"primary={primary} runner={runner}")
    result = native.call("delivery_clear", primary=str(primary), declared=declared_branch(primary))
    print(result)
    return result
