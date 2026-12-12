"""Persist approved push requests in Git and advance reviewed deliveries in order."""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from functools import partial
from pathlib import Path

from ..agent_monitor.tracker_state import default_state_dir
from .default_branch_review import (
    DefaultBranch,
    approval_prefix,
    build_delivery_candidate,
    default_deliveries,
    is_ancestor,
    missing_default_reviews,
    publish_reviewed_prefix,
    read_default_branch,
    record_default_review,
)
from .job_queue import BackgroundJob, KIND_REPO_PUSH
from .project_unpushed import UnpushedPushCandidate, _run_git

REQUESTS_REF = "refs/acc/push/"

CLI_WINDOW_IDS_FILENAME = "cli_window_ids.json"


def cli_window_display_ids(state_dir: Path | None = None) -> dict[str, int]:
    """Read ACC's permanent CLI window ids (``cli_window_ids.json`` ``display_id``).

    Parameters: state_dir - tracker state root override; defaults to the tracker
        state directory.
    Returns: map from note/instance identity to its permanent display id (the
        white digits painted at the terminal's top-left corner).
    """
    print(f"state_dir={state_dir}")
    path = (state_dir or default_state_dir()) / CLI_WINDOW_IDS_FILENAME
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        payload = {}
    result: dict[str, int] = {}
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
    print(result)
    return result


def window_owner_label(row: dict, display_ids: dict[str, int]) -> str:
    """Label one console row with its CLI window id, falling back to the tmux name.

    Parameters: row - ACC status entry carrying note_id/tmux_name/key;
        display_ids - permanent window id map from :func:`cli_window_display_ids`.
    Returns: the window's permanent id as text when published, else the tmux name.
    """
    print(f"row={row} display_ids={display_ids}")
    tmux_name = str(row.get("tmux_name") or "")
    for identity in (row.get("note_id"), row.get("tmux_name"), row.get("key")):
        found = display_ids.get(str(identity or ""))
        if found is not None:
            print(str(found))
            return str(found)
    print(tmux_name)
    return tmux_name


def request_review_push(
    candidate: UnpushedPushCandidate, *, publish: bool = True, runner=subprocess.run,
) -> str:
    """Persist an explicit push request and attempt it if the reviewed history is ready.

    Parameters: candidate - exact reviewed range; publish - attempt publication now;
        runner - Git subprocess runner.
    Returns: a status message, or raises when the request could not be saved.
    """
    print(f"candidate={candidate} publish={publish} runner={runner}")
    default = read_default_branch(candidate.delivery_repo, runner=runner)
    if not default or (default.remote, default.ref, default.fingerprint) != (
        candidate.push_remote, candidate.push_ref, candidate.review_remote_fingerprint,
    ):
        raise RuntimeError("The default push destination changed. Open REVIEW again.")
    if candidate.delivery_head:
        if not record_default_review(candidate, runner=runner):
            if is_ancestor(default.path, candidate.delivery_head, default.published, runner=runner):
                result = "Already published"
                print(result)
                return result
            raise RuntimeError("The reviewed delivery changed. Open REVIEW again.")
        suffix = f"merged/{candidate.delivery_head}"
    else:
        if not candidate.review_base or not candidate.review_head or not is_ancestor(
            default.path, candidate.review_base, candidate.review_head, runner=runner,
        ):
            raise RuntimeError("This worktree has no verifiable committed review.")
        suffix = f"worktree/{candidate.review_base}/{candidate.review_head}"
    ref = f"{request_prefix(default)}{suffix}"
    _run_git(runner, default.path, ["update-ref", ref, candidate.review_head])
    if _run_git(runner, default.path, ["rev-parse", "--verify", ref]) != candidate.review_head:
        raise RuntimeError("Git could not save the push request.")
    allowed = candidate.queued_request_heads
    if allowed is not None:
        allowed = (*allowed, candidate.review_head)
    published = advance_review_push_queue(default.path, allowed=allowed, runner=runner) if publish else ""
    if candidate.delivery_head and (
        published == candidate.delivery_head or (published and is_ancestor(
            default.path, candidate.delivery_head, published, runner=runner,
        ))
    ):
        result = f"Pushed to {candidate.display_target}"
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


def queued_deliveries(
    default: DefaultBranch, deliveries: tuple[tuple[str, str], ...], *, runner, allowed: tuple[str, ...] | None = None,
) -> dict[str, list[tuple[str, str]]]:
    """Resolve pending refs to unchanged integration patches.

    Parameters: default - pinned default branch; deliveries - ordered parent and tip pairs;
        runner - Git subprocess runner; allowed - optional request heads in this batch.
    Returns: integration tip to pending ref and object-id pairs.
    """
    print(f"default={default} deliveries={deliveries} runner={runner} allowed={allowed}")
    git = partial(_run_git, runner, default.path)
    prefix = request_prefix(default)
    refs = git(["for-each-ref", "--format=%(refname) %(objectname)", prefix])
    mapped: dict[str, list[tuple[str, str]]] = {}
    for line in refs.splitlines():
        ref, _, request_head = line.partition(" ")
        parts = ref.removeprefix(prefix).split("/")
        if allowed is not None and request_head not in allowed:
            continue
        if not request_head or parts[-1] != request_head:
            continue
        if is_ancestor(default.path, request_head, default.published, runner=runner):
            git(["update-ref", "-d", ref, request_head])
            continue
        if len(parts) == 2 and parts[0] == "merged":
            mapped.setdefault(request_head, []).append((ref, request_head))
        if len(parts) == 3 and parts[0] == "worktree":
            for parent, commit in deliveries:
                if not is_ancestor(default.path, request_head, commit, runner=runner):
                    continue
                missing = missing_default_reviews(default, commit, runner=runner)
                if missing is not None and commit in missing and unchanged_delivery(
                    default.path, parts[1], request_head, parent, commit, runner=runner,
                ):
                    candidate = build_delivery_candidate(
                        default, default.path, default.branch, parent, commit, True, runner=runner,
                    )
                    if candidate and record_default_review(candidate, runner=runner):
                        missing = tuple(item for item in missing if item != commit)
                if missing is not None and commit not in missing:
                    mapped.setdefault(commit, []).append((ref, request_head))
                break
    print(mapped)
    return mapped


def unchanged_delivery(
    path: str, task_base: str, task_tip: str, parent: str, tip: str, *, runner,
) -> bool:
    """Compare the reviewed patch to what actually landed on the default branch.

    Parameters: path - primary checkout; task_base - review base; task_tip - reviewed tip;
        parent - integration parent; tip - integration tip; runner - Git subprocess runner.
    Returns: whether both ranges produce the same nonempty binary-aware patch.
    """
    print(f"path={path} task_base={task_base} task_tip={task_tip} parent={parent} tip={tip} runner={runner}")
    command = ["diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames", "--binary", "--full-index"]
    task_patch = _run_git(runner, path, [*command, task_base, task_tip])
    result = bool(task_patch) and task_patch == _run_git(runner, path, [*command, parent, tip])
    print(result)
    return result


def advance_review_push_queue(
    primary: str, *, runner=subprocess.run, allowed: tuple[str, ...] | None = None,
) -> str:
    """Publish the furthest requested delivery that has a complete reviewed prefix.

    Parameters: primary - primary Git checkout; runner - Git subprocess runner; allowed - optional request heads in this batch.
    Returns: published integration commit, or an empty string while waiting.
    """
    print(f"primary={primary} runner={runner} allowed={allowed}")
    git = partial(_run_git, runner, primary)
    pending = git(["for-each-ref", "--count=1", "--format=%(refname)", REQUESTS_REF])
    default = read_default_branch(primary, runner=runner) if pending else None
    if default is None:
        print("")
        return ""
    deliveries = default_deliveries(default, runner=runner)
    queued = queued_deliveries(default, deliveries, runner=runner, allowed=allowed)
    tip = ""
    for _, commit in deliveries:
        if commit not in queued:
            continue
        if missing_default_reviews(default, commit, runner=runner) == ():
            tip = commit
        else:
            break
    if tip and publish_reviewed_prefix(default, tip, runner=runner)[0]:
        for commit, refs in queued.items():
            if is_ancestor(default.path, commit, tip, runner=runner):
                for ref, request_head in refs:
                    git(["update-ref", "-d", ref, request_head])
        print(tip)
        return tip
    print("")
    return ""


def earlier_delivery_review(
    candidate: UnpushedPushCandidate, *, runner=subprocess.run,
) -> UnpushedPushCandidate | None:
    """Open the closest earlier unreviewed delivery in its worktree when available.

    Parameters: candidate - current reviewed or in-progress delivery; runner - Git runner.
    Returns: the preceding unreviewed range, or None when no such range exists.
    """
    print(f"candidate={candidate} runner={runner}")
    default = read_default_branch(candidate.delivery_repo, runner=runner)
    if not default or (default.remote, default.ref, default.fingerprint) != (
        candidate.push_remote, candidate.push_ref, candidate.review_remote_fingerprint,
    ):
        print(None)
        return None
    deliveries = default_deliveries(default, runner=runner)
    if candidate.delivery_head:
        deliveries = tuple((parent, commit) for parent, commit in deliveries
                           if commit != candidate.delivery_head
                           and is_ancestor(default.path, commit, candidate.delivery_head, runner=runner))
    missing = missing_default_reviews(default, deliveries[-1][1], runner=runner) if deliveries else ()
    if not missing:
        print(None)
        return None
    tip = missing[-1]
    parent = next(before for before, after in deliveries if after == tip)
    path, branch = delivery_checkout(default, tip, runner=runner)
    result = build_delivery_candidate(default, path, branch, parent, tip, True, runner=runner)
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
    git = partial(_run_git, runner, primary)
    pending = git(["for-each-ref", "--count=1", "--format=%(refname)", REQUESTS_REF])
    default = read_default_branch(primary, runner=runner) if pending else None
    if default is None:
        result = (None, (), ())
        print(result)
        return result

    prefix = request_prefix(default)
    refs = git(["for-each-ref", "--format=%(refname) %(objectname)", prefix])
    requests = set()
    merged = set()
    worktree_heads = set()
    for line in refs.splitlines():
        ref, _, oid = line.partition(" ")
        parts = ref.removeprefix(prefix).split("/")
        if not oid or parts[-1] != oid or is_ancestor(primary, oid, default.published, runner=runner):
            continue
        if len(parts) == 2 and parts[0] == "merged":
            merged.add(oid)
            requests.add(oid)
        elif len(parts) == 3 and parts[0] == "worktree":
            worktree_heads.add(oid)
            requests.add(oid)

    deliveries = default_deliveries(default, runner=runner)
    blockers = ()
    for _, tip in deliveries:
        landed = {head for head in worktree_heads if is_ancestor(primary, head, tip, runner=runner)}
        worktree_heads.difference_update(landed)
        if tip not in merged and not landed:
            continue
        missing = missing_default_reviews(default, tip, runner=runner)
        if missing is not None:
            blockers = missing
    result = (default, tuple(sorted(requests)), blockers)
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
    primary: str, *, first_only: bool = False, snapshot: BackgroundJob | None = None, runner=subprocess.run,
) -> tuple[UnpushedPushCandidate, ...]:
    """Resolve missing integrations oldest first for a saved push.

    Parameters: primary - owning checkout; first_only - resolve only the F5 target; snapshot - original jobs row; runner - Git runner.
    Returns: exact committed ranges in publication order.
    """
    print(f"primary={primary} first_only={first_only} snapshot={snapshot} runner={runner}")
    default, requests, blockers = _pending_review_state(primary, runner=runner)
    if snapshot is not None and default is not None:
        if request_prefix(default) != snapshot.review_destination or not set(requests).intersection(snapshot.review_requests):
            print(())
            return ()
        blockers = tuple(tip for tip in blockers if tip in snapshot.review_blockers)
    candidates = []
    if default is not None and blockers:
        parents = {tip: base for base, tip in default_deliveries(default, runner=runner)}
        for blocker in blockers:
            path, branch = delivery_checkout(default, blocker, runner=runner)
            candidate = build_delivery_candidate(
                default, path, branch, parents[blocker], blocker, True, runner=runner,
            )
            if candidate is None:
                break
            if snapshot is not None:
                candidate = replace(candidate, queued_request_heads=snapshot.review_requests)
            candidates.append(candidate)
            if first_only:
                break
    result = tuple(candidates)
    print(result)
    return result


def review_push_job(primary: str, sessions, *, runner=subprocess.run):
    """Build a jobs-bar row from Git refs independently of the initiating window.

    Parameters: primary - owning checkout; sessions - fresh ACC status rows; runner - Git subprocess runner.
    Returns: one queued job for the destination or None without unpublished requests.
    """
    print(f"primary={primary} sessions={object.__repr__(sessions)} runner={runner}")

    default, requests, blockers = _pending_review_state(primary, runner=runner)
    result = None
    if default is not None and requests:
        waiting = []
        unknown = []
        display_ids = cli_window_display_ids()
        for blocker in blockers:
            path, _ = delivery_checkout(default, blocker, runner=runner)
            owners = [
                window_owner_label(row, display_ids) +
                (f" (CX{row['codex_instance']})" if row.get("codex_instance") else "")
                for row in sessions if row.get("tmux_name")
                and path != default.path and path in (row.get("review_worktrees") or ())
            ]
            waiting.extend(owners)
            if not owners:
                unknown.append(blocker[:8])
        detail = "Waiting on " + ", ".join(dict.fromkeys(waiting + unknown)) if waiting or unknown else "Waiting for merge or publish"
        heads = ", ".join(oid[:8] for oid in requests)
        result = BackgroundJob(f"review-push:{default.path}", KIND_REPO_PUSH,
                               f"{Path(primary).name} · {heads}", message=detail,
                               review_requests=requests, review_blockers=blockers,
                               review_destination=request_prefix(default))
    print(result)
    return result
