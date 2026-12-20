"""Worker-only Git snapshots and approval for edits made during review."""

from dataclasses import dataclass
from pathlib import Path
import os
import subprocess
from tempfile import TemporaryDirectory

from .models import DiffFile
from .repository import GitReviewError, WorktreeChangedError, parse_unified_diff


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


def git(root: Path, *args: str, index=None, data=None) -> bytes:
    """Use literal pathspecs and optionally isolate Git's index.
    Parameters: root - checkout; args - Git arguments; index - private index; data - patch bytes.
    Returns: raw command output.
    """
    print(f"{root=} {args=} {index=} data_bytes={len(data) if data is not None else None}")
    env = dict(os.environ, GIT_LITERAL_PATHSPECS="1")
    if index:
        env["GIT_INDEX_FILE"] = str(index)
    try:
        result = subprocess.run(
            ["git", "-c", "core.quotePath=false", *args], cwd=root, env=env,
            input=data, capture_output=True, timeout=60, check=True,
        ).stdout
    except subprocess.CalledProcessError as error:
        raise GitReviewError(error.stderr.decode(errors="replace").strip() or "Git operation failed") from error
    print(f"output_bytes={len(result)}")
    return result


def capture(root: Path) -> Snapshot:
    """Freeze tracked changes and nonignored additions outside root tmp/ without staging user files.
    Parameters: root - checkout.
    Returns: branch, parent and resulting worktree tree.
    """
    print(f"{root=}")
    head = git(root, "rev-parse", "HEAD").decode().strip()
    branch = git(root, "branch", "--show-current").decode().strip()
    with TemporaryDirectory() as directory:
        index = Path(directory) / "index"
        git(root, "read-tree", head, index=index)
        # Keep HEAD paths even under tmp/. Prune scratch before hashing new
        # files, including large build trees in linked task checkouts.
        git(root, "add", "-u", index=index)
        additions = git(root, "ls-files", "-z", "--others", "--exclude-standard",
                        "--exclude=/tmp/", index=index)
        if additions:
            git(root, "add", "--pathspec-from-file=-", "--pathspec-file-nul",
                data=additions, index=index)
        tree = git(root, "write-tree", index=index).decode().strip()
    result = Snapshot(root, branch, head, tree)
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


def changed_paths(root: Path, start: str, end: str) -> tuple[str, ...]:
    """Read exact paths including both sides of renames.
    Parameters: root - checkout; start - original tree; end - new tree.
    Returns: changed paths.
    """
    print(f"{root=} {start=} {end=}")
    raw = git(root, "diff", "--no-renames", "--name-only", "-z", start, end, "--")
    paths = tuple(os.fsdecode(path) for path in raw.split(b"\0") if path)
    print(paths)
    return paths


def files_between(root: Path, start: str, end: str) -> tuple[DiffFile, ...]:
    """Render the immutable change set with the normal review parser.
    Parameters: root - checkout; start - base tree; end - destination tree.
    Returns: review files.
    """
    print(f"{root=} {start=} {end=}")
    patch = git(root, "diff", "--no-ext-diff", "--no-color", "--no-renames", start, end, "--")
    files = parse_unified_diff(patch.decode(errors="replace"))
    print(files)
    return files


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
    paths = changed_paths(root, before.tree, current.tree)
    files = files_between(root, before.tree, current.tree)
    # A user may already have committed in the editor.
    dirty = set(changed_paths(root, current.head, current.tree))
    selected = tuple(path for path in paths if path in dirty)
    if not selected:
        result = Edits(current, "", files, "")
        print(result)
        return result
    subject = prompt_subject(root, selected)
    if not subject:
        print(None)
        return None
    combined = ()
    with TemporaryDirectory() as directory:
        index = Path(directory) / "index"
        git(root, "read-tree", current.head, index=index)
        patch = git(root, "diff", "--binary", "--no-renames", "--no-ext-diff",
                    before.tree, current.tree, "--", *selected)
        try:
            git(root, "apply", "--cached", "--3way", index=index, data=patch)
        except GitReviewError:
            # Never silently include older work on a conflicting path.
            git(root, "read-tree", "--reset", current.head, index=index)
            git(root, "restore", "--staged", "--source", current.tree, "--", *selected, index=index)
            combined = files_between(root, current.head, git(root, "write-tree", index=index).decode().strip())
        proposal = git(root, "write-tree", index=index).decode().strip()
    result = Edits(current, subject, files, proposal, combined)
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


def require_safe_index(root: Path, paths: tuple[str, ...], proposal: str) -> None:
    """Keep staged versions of the edited paths from being overwritten.
    Parameters: root - checkout; paths - changed paths; proposal - approved tree.
    Returns: None.
    """
    print(f"{root=} {paths=} {proposal=}")
    staged = git(root, "diff", "--cached", "--no-renames", "--name-only", "-z", "--", *paths)
    distinct = git(root, "diff", "--cached", "--no-renames", "--name-only", "-z", proposal, "--", *paths)
    if set(staged.split(b"\0")[:-1]).intersection(distinct.split(b"\0")[:-1]):
        raise GitReviewError("Unstage the edited files before retrying. Other staged files can stay.")
    print(None)


def commit(edits: Edits) -> None:
    """Commit only the approved tree with Git hooks, preserving unrelated staging.
    Parameters: edits - approved immutable proposal.
    Returns: None.
    """
    print(f"{edits=}")
    root = edits.current.root
    require_unchanged(edits.current, capture(root))
    if edits.proposal:
        paths = changed_paths(root, edits.current.head, edits.proposal)
        require_safe_index(root, paths, edits.proposal)
        with TemporaryDirectory() as directory:
            index = Path(directory) / "index"
            git(root, "read-tree", edits.proposal, index=index)
            git(root, "commit", "-m", edits.subject, index=index)
        git(root, "reset", "-q", "HEAD", "--", *paths)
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
    head = git(root, "rev-parse", "HEAD").decode().strip()
    if candidate.walkthrough:
        base = candidate.review_base
    if candidate.delivery_repo and Path(candidate.delivery_repo).resolve() != root:
        # A new task commit is not part of an older default-branch merge.
        base = git(root, "merge-base", base, before.head).decode().strip()
    span = f"{base}..{head}"
    subjects = git(root, "log", "-40", "--format=%h%x09%s", span).decode(errors="replace")
    commits = tuple(UnpushedCommit(*row.split("\t", 1)) for row in subjects.splitlines() if "\t" in row)
    result = replace(
        candidate, review_head=head, review_base=base, commits=commits, delivery_already_reviewed=False, walkthrough=None,
        count=int(git(root, "rev-list", "--count", span)),
        delivery_head=head if candidate.delivery_repo == str(root) else "",
    )
    print(result)
    return result
