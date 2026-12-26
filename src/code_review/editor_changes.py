"""Approval of edits that were saved in an editor during a review. Runs on workers only."""

from dataclasses import dataclass
from pathlib import Path
import os
import subprocess
from typing import Any

from .. import native
from .models import DiffFile
from .repository import GitReviewError, WorktreeChangedError, _diff_files, _wire


@dataclass(frozen=True)
class Snapshot:
    root: Path
    branch: str
    head: str
    tree: str


@dataclass(frozen=True)
class Edits:
    current: Snapshot
    subject: str
    files: tuple[DiffFile, ...]
    proposal: str
    combined: tuple[DiffFile, ...] = ()


def _call(operation: str, **values: Any) -> Any:
    """Run one native edit operation.
    Parameters: operation - native name; values - its arguments.
    Returns: the decoded result. Raises GitReviewError when Git fails.
    """
    print(f"{operation=} {values=}")
    try:
        result = native.call(operation, **values)
    except (OSError, ValueError) as error:
        raise GitReviewError(str(error)) from error
    print(f"result={type(result).__name__}")
    return result


def capture(root: Path) -> Snapshot:
    """Store the content of a checkout without staging files.
    Parameters: root - checkout.
    Returns: branch, commit and content.
    """
    print(f"{root=}")
    result = Snapshot(root, **_call("review_edits_capture", text=_wire(root)))
    print(result)
    return result


def prompt_subject(root: Path, paths: tuple[str, ...]) -> str | None:
    """Collect a message before showing the saved edits. Cancel keeps review suspended.
    Parameters: root - checkout; paths - changed file names.
    Returns: trimmed message or None.
    """
    print(f"{root=} {paths=}")
    dialog = subprocess.run([
        "zenity", "--entry", "--no-markup", "--title=Review saved edits",
        "--text", f"{root.name} · {len(paths)} changed file(s)\nEnter a commit message, then review before committing.",
        "--ok-label=Review edits", "--cancel-label=Keep editing",
    ], capture_output=True, text=True)
    if dialog.returncode not in (0, 1):
        raise GitReviewError(dialog.stderr or "Could not open commit prompt")
    result = (dialog.stdout.strip() or None) if dialog.returncode == 0 else None
    print(result)
    return result


def require_branch(before: Snapshot, current: Snapshot) -> None:
    """Prevent edits from following a checkout switch.
    Parameters: before - original checkout; current - latest snapshot.
    Returns: None.
    """
    print(f"{before=} {current=}")
    if before.branch != current.branch:
        raise GitReviewError("Switch back to the reviewed branch before returning")
    print(None)


def prepare(before: Snapshot, current: Snapshot) -> Edits | None:
    """Isolate new edits and require a second pass for inseparable earlier changes.
    Parameters: before - original review tree; current - saved editor content.
    Returns: review proposal or None when cancelled.
    """
    print(f"{before=} {current=}")
    require_branch(before, current)
    root = current.root
    request = {"root": _wire(root), "before": before.tree, "after": current.tree, "head": current.head}
    found = _call("review_edits", **request)
    files = _diff_files(found["files"])
    if not found["paths"]:
        result = Edits(current, "", files, "")
    else:
        names = tuple(os.fsdecode(path.encode("latin-1")) for path in found["paths"])
        subject = prompt_subject(root, names)
        if subject is None:
            print(None)
            return None
        proposal = _call("review_edits_propose", paths=found["paths"], **request)
        result = Edits(current, subject, files, proposal["tree"], _diff_files(proposal["combined"]))
    print(result)
    return result


def require_unchanged(expected: Snapshot, actual: Snapshot) -> None:
    """Reject changes after the user inspected the patch.
    Parameters: expected - approved tree; actual - current checkout.
    Returns: None.
    """
    print(f"{expected=} {actual=}")
    if expected != actual:
        raise WorktreeChangedError("Files changed again. Review the latest edits.")
    print(None)


def commit(edits: Edits) -> None:
    """Commit only the approved tree with Git hooks, preserving unrelated staging.
    Parameters: edits - approved immutable proposal.
    Returns: None.
    """
    print(f"{edits=}")
    require_unchanged(edits.current, capture(edits.current.root))
    if edits.proposal:
        _call("review_edits_commit", root=_wire(edits.current.root), head=edits.current.head,
              tree=edits.proposal, subject=edits.subject)
    print(None)


def revised_candidate(candidate, before: Snapshot, base: str):
    """Pin the renewed review without changing the configured push destination.
    Parameters: candidate - existing push target; before - original checkout; base - review start.
    Returns: push candidate for the current committed range.
    """
    print(f"{candidate=} {before=} {base=}")
    from dataclasses import replace
    from ..notes.project_unpushed import UnpushedCommit

    root = before.root
    if candidate.walkthrough:
        base = candidate.review_base
    delivery = candidate.delivery_repo
    found = _call("review_edits_commits", root=_wire(root), base=base, before=before.head,
                  is_other_checkout=bool(delivery and Path(delivery).resolve() != root))
    result = replace(
        candidate, review_head=found["head"], review_base=found["base"],
        commits=tuple(UnpushedCommit(*commit) for commit in found["commits"]), delivery_already_reviewed=False,
        walkthrough=None, count=found["count"], delivery_head=found["head"] if delivery == str(root) else "",
    )
    print(result)
    return result
