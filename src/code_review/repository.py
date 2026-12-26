"""Read and accept Git worktree changes for the review overlay.

Every subprocess in this module is invoked by ``CodeReviewController`` workers,
never by the grabbed-input event thread.
"""

from __future__ import annotations

from functools import lru_cache, partial
import os
from pathlib import Path
import subprocess
from typing import TYPE_CHECKING, Any

from .. import native
from ..notes.release_imports import session_range
from .models import DiffFile, DiffLine, LocalRange, ReviewWorkspace, WorktreeInfo
from ..notes.default_review_queue import reviewed_task_base
from ..notes.project_unpushed import session_branch_start

if TYPE_CHECKING:
    from .editor_changes import Snapshot


class GitReviewError(RuntimeError):
    """Raised when a bounded Git review operation cannot be completed."""


class CompletionReviewUnavailableError(GitReviewError):
    """No Git repository/history exists; task completion may be confirmed alone."""


class WorktreeChangedError(GitReviewError):
    """Raised when worktree contents drift after the displayed review."""


class GitReviewRepository:
    """Load unified diffs, discover linked worktrees, and accept changes."""

    def __init__(self, *, timeout: float = 20.0, runner=subprocess.run):
        """Configure Git command execution.

        Args:
            timeout: Maximum seconds for each non-commit Git command.
            runner: Injectable ``subprocess.run`` compatible callable.
        """
        self.timeout = max(float(timeout), 1.0)
        self._runner = runner

    def load_workspace(self, path: str | os.PathLike[str]) -> ReviewWorkspace:
        """Resolve ``path`` as a worktree and load all tracked/untracked changes."""
        root = Path(self._git(path, "rev-parse", "--show-toplevel").strip()).resolve()
        branch = self._git(root, "branch", "--show-current").strip()
        if not branch:
            branch = f"detached@{self._git(root, 'rev-parse', '--short', 'HEAD').strip()}"
        files = self._changed_files(root, "HEAD", untracked=True)
        return ReviewWorkspace(
            root=root,
            branch=branch,
            files=files,
            worktrees=tuple(self.list_worktrees(root)),
            snapshot=self.snapshot(root),
        )

    def load_unpushed_workspace(
        self,
        path: str | os.PathLike[str],
        *,
        branch: str | None = None,
        base_ref: str | None = None,
        head_ref: str | None = None,
    ) -> ReviewWorkspace:
        """Load the committed diff for an upstream or selected local branch.

        This read-only path is used by the public-push reviewer. It ignores
        dirty working-tree and untracked files so the screen represents exactly
        the commits that ``git push`` would publish.

        Parameters: self - review repository; path - checkout; branch - branch label;
            base_ref - start of the outgoing range; head_ref - optional reviewed commit.
        Returns: the selected branch's committed review workspace.

        Raises:
            GitReviewError: If the checkout or upstream ref cannot be read.
        """
        print(f"self={object.__repr__(self)} path={path} branch={branch} base_ref={base_ref} head_ref={head_ref}")
        root = Path(self._git(path, "rev-parse", "--show-toplevel").strip()).resolve()
        selected_branch = branch or self._git(root, "branch", "--show-current").strip()
        if not selected_branch:
            selected_branch = f"detached@{self._git(root, 'rev-parse', '--short', 'HEAD').strip()}"
        if branch:
            branch_ref = head_ref or f"refs/heads/{branch}"
            head = self._git(root, "rev-parse", "--verify", f"{branch_ref}^{{commit}}").strip()
            upstream = base_ref or ""
        else:
            branch_ref = "HEAD"
            head = self._git(root, "rev-parse", "HEAD").strip()
            upstream = base_ref or self._git(root, "rev-parse", "@{upstream}").strip()
        if base_ref:
            # Resolve a moving upstream before displaying a reversible patch.
            upstream = self._git(root, "rev-parse", "--verify", f"{base_ref}^{{commit}}").strip()
        if not upstream or not head:
            raise GitReviewError("selected checkout has no readable upstream range")
        local_base, imported_from, commits = session_range(
            root, selected_branch, upstream, head, self._runner,
        )
        if local_base != upstream:
            upstream, branch_ref = local_base, head
        files = self._changed_files(root, f"{upstream}..{branch_ref}")
        result = ReviewWorkspace(
            root=root,
            branch=selected_branch,
            files=files,
            worktrees=(WorktreeInfo(root, selected_branch),),
            snapshot=f"{upstream}:{head}",
            review_base=upstream,
            external_delta=self._external_delta(root, imported_from, upstream),
            local_commits=commits,
        )
        print(f"root={root} snapshot={result.snapshot} files={len(files)}")
        return result

    @lru_cache(maxsize=32)
    def _external_delta(self, root, start, end):
        """Measure imported lines without loading their contents.
        Parameters: self - Git repository; root - checkout; start - import parent or empty; end - import boundary.
        Returns: added and deleted counts or None without a release.
        """
        print(f"self={self} root={root} start={start} end={end}")
        result = None
        if start:
            counts = self._native("review_inventory", path=_wire(root), base=start, head=end)
            result = counts["added"], counts["removed"]
        print(result)
        return result

    def load_completion_workspace(
        self, path: str | os.PathLike[str], *, base_ref: str | None = None,
    ) -> ReviewWorkspace:
        """Load committed and dirty task changes for non-vibe completion.

        Feature worktrees are compared with the primary worktree branch from
        their merge base. If Features were already merged with ``--no-ff``, the
        first task merge's merge base includes all deliveries. Verified approvals
        advance that baseline so only subsequent changes need review.
        Comparing the base with the current working tree folds committed,
        staged, and unstaged changes into one final-state diff; untracked files
        use the same safe synthetic representation as ordinary worktree review.

        Parameters: self - review repository; path - exact task checkout;
            base_ref - exact integration baseline when selected, otherwise inferred.
        Returns: remaining changes, a snapshot, and verified reviewed paths or published history.
        """
        print(f"self={self}, path={path} base_ref={base_ref}")
        try:
            root = Path(self._git(path, "rev-parse", "--show-toplevel").strip()).resolve()
        except GitReviewError as error:
            if "not a git repository" not in str(error).lower():
                raise
            raise CompletionReviewUnavailableError("This task has no Git repository.") from error
        # Empty output from a successful query positively identifies an unborn
        # repository. Permission, corruption and command failures still block.
        if not self._git(root, "rev-list", "--all", "--max-count=1").strip():
            raise CompletionReviewUnavailableError("This repository has no commit history.")
        branch = self._git(root, "branch", "--show-current").strip()
        if not branch:
            branch = f"detached@{self._git(root, 'rev-parse', '--short', 'HEAD').strip()}"
        worktrees = tuple(self.list_worktrees(root))
        head = self._git(root, "rev-parse", "HEAD").strip()
        base, task_base, published_ref, reviewed_head, imported_from = self._completion_range(
            root, branch, worktrees, head, base_ref,
        )
        files = self._changed_files(root, base, untracked=True)
        approved = ()
        if reviewed_head and not files:
            approved = self._changed_files(root, task_base, head)
        reviewed_paths = tuple(f.path for f in approved)
        published = (
            self._published_task_review(root, branch, head, published_ref)
            if published_ref and not files else None
        )
        result = ReviewWorkspace(
            root=root,
            branch=branch,
            files=files,
            worktrees=worktrees or (WorktreeInfo(root, branch),),
            snapshot=self.snapshot(root),
            published_ref=published_ref.removeprefix("refs/remotes/"),
            published_files=published.files if published else (),
            external_delta=published.external_delta if published else self._external_delta(root, imported_from, task_base),
            review_base=base,
            approved_bases=self._approved_bases(root, task_base, base),
            reviewed_head=reviewed_head,
            reviewed_paths=reviewed_paths, approved_files=approved,
        )
        print(f"root={root} snapshot={result.snapshot} files={len(files)} reviewed_paths={reviewed_paths}")
        return result

    def _approved_bases(self, root, task_base, base):
        """List baselines this task was shown from before approvals advanced it.
        Parameters: self - repository; root - checkout; task_base - original baseline; base - current one.
        Returns: earlier task revisions, or an empty tuple when the baseline has not advanced.
        """
        print(f"self={self} root={root} task_base={task_base} base={base}")
        result = ()
        if base != task_base:
            covered = self._git(root, "rev-list", "--first-parent", f"{task_base}..{base}").split()
            result = (task_base, *(revision for revision in covered if revision != base))
        print(result)
        return result

    def _completion_range(self, root, branch, worktrees, head, base_ref):
        """Resolve local task history before requesting a patch.
        Parameters: self - repository; root - checkout; branch - branch label; worktrees - registered
            checkouts; head - pinned task tip; base_ref - explicit baseline or None.
        Returns: pending base, local task base, publication ref, reviewed tip and import start.
        """
        print(f"self={self} root={root} branch={branch} worktrees={worktrees} head={head} base_ref={base_ref}")
        published_ref = ""
        task_start = ""
        no_task_commits = False
        if not base_ref and worktrees and root != worktrees[0].path:
            if not branch.startswith("detached@"):
                task_start = session_branch_start(partial(self._git, root), branch)
                no_task_commits = task_start == head
            if not no_task_commits:
                published_ref = self._published_primary_ref(root, worktrees[0].branch, head)
        base = base_ref or (
            head if published_ref or no_task_commits else self._completion_base(root, branch, worktrees)
        )
        reviewed_head = ""
        base, imported_from, _ = session_range(
            root, branch, base, head, self._runner, task_start=task_start,
        )
        task_base = base
        if not base_ref and base != head and worktrees and root != worktrees[0].path:
            base = reviewed_task_base(str(worktrees[0].path), base, head, runner=self._runner)
            if base == head:
                reviewed_head = head
        result = base, task_base, published_ref, reviewed_head, imported_from
        print(result)
        return result

    def _published_primary_ref(self, root: Path, primary_branch: str, head: str) -> str:
        """Find the primary branch's remote-tracking ref that contains a task commit.

        Parameters: self - review repository; root - task checkout; primary_branch - local primary branch;
            head - task commit to check.
        Returns: the containing remote-tracking ref or an empty string.
        """
        print(f"self={self} root={root} primary_branch={primary_branch} head={head}")
        result = self._native("review_published_ref", path=_wire(root), branch=primary_branch, head=head)
        print(result)
        return result

    def _published_task_review(
        self, root: Path, branch: str, head: str, published_ref: str,
    ) -> ReviewWorkspace | None:
        """Load the exact published integration or a provable fast-forward patch.

        Parameters: self - review repository; root - task checkout; branch - task branch;
            head - task tip; published_ref - primary remote-tracking ref containing that tip.
        Returns: historical review or None when the range is ambiguous.
        """
        print(f"self={self} root={root} branch={branch} head={head} published_ref={published_ref}")
        found = self._native(
            "review_published_range", path=_wire(root), branch=branch, head=head, published=published_ref,
        )
        result = (
            self.load_unpushed_workspace(root, branch=branch, head_ref=found["tip"], base_ref=found["base"])
            if found else None
        )
        print(result)
        return result

    def head_identity(self, path: str | os.PathLike[str]) -> tuple[str, str]:
        """Return the current commit id and subject for a clean reviewed task."""
        root = Path(path).resolve()
        commit = self._git(root, "rev-parse", "HEAD").strip()
        subject = self._git(root, "log", "-1", "--pretty=%s").strip()
        return commit, subject

    def _completion_base(self, root: Path, branch: str, worktrees: tuple[WorktreeInfo, ...]) -> str:
        """Resolve the base tree for a task-completion diff.

        Parameters: self - review repository; root - exact checkout; branch - checkout branch;
            worktrees - registered worktrees in primary-first order.
        Returns: the revision before the task changes that still require review.
        """
        print(f"self={self} root={root} branch={branch} worktrees={worktrees}")
        is_task = bool(worktrees) and (root, branch) != (worktrees[0].path, worktrees[0].branch)
        result = self._native(
            "review_start", path=_wire(root), branch=branch, primary=worktrees[0].branch if is_task else None,
        )
        print(result)
        return result

    def list_worktrees(self, path: str | os.PathLike[str]) -> list[WorktreeInfo]:
        """Return every linked worktree in Git's stable porcelain order.

        Parameters: self - review repository; path - any checkout.
        Returns: checkouts with their branches, the main one first.
        """
        print(f"self={self} path={path}")
        rows = self._native("review_worktrees", path=_wire(path))
        result = [WorktreeInfo(Path(os.fsdecode(row["path"].encode("latin-1"))), row["branch"]) for row in rows]
        print(result)
        return result

    def _native(self, operation: str, **values: Any) -> Any:
        """Read the checkout with the native library.

        Parameters: self - review repository; operation - library function; values - its arguments.
        Returns: the decoded result; raises GitReviewError when the checkout cannot be read.
        """
        print(f"self={object.__repr__(self)} operation={operation} values={values}")
        try:
            result = native.call(operation, timeout=self.timeout, **values)
        except (OSError, ValueError) as error:
            raise GitReviewError(str(error)) from error
        print(f"result={type(result).__name__}")
        return result

    def _changed_files(self, root: Path, *revisions: str, untracked: bool = False) -> tuple[DiffFile, ...]:
        """Read changed files, sorted by name.

        Parameters: self - review repository; root - checkout; revisions - what to compare;
            untracked - whether to add files that Git does not track.
        Returns: review files.
        """
        print(f"self={object.__repr__(self)} root={root} revisions={revisions} untracked={untracked}")
        rows = self._native("review_files", root=_wire(root), revisions=revisions, untracked=untracked)
        result = _diff_files(rows)
        print(f"result={len(result)} files")
        return result

    def diff_for_commit_message(self, path: str | os.PathLike[str]) -> str:
        """Return the complete review patch supplied to the Qwen generator.

        Parameters: self - review repository; path - checkout.
        Returns: patch text with untracked files as additions.
        """
        print(f"self={object.__repr__(self)} path={path}")
        root = _wire(Path(path).resolve())
        result = self._native("review_patch", root=root, revisions=["HEAD"], untracked=True)
        print(f"result={len(result)} chars")
        return result

    def snapshot(self, path: str | os.PathLike[str]) -> str:
        """Hash the changed files, so that later edits are noticed.

        Staging a change keeps the hash. Ignored files are left out, because
        they are not committed.

        Parameters: self - review repository; path - checkout.
        Returns: hexadecimal hash.
        """
        print(f"self={object.__repr__(self)} path={path}")
        result = self._native("review_snapshot", path=_wire(path))
        print(f"result={result}")
        return result

    def commit_all(
        self,
        path: str | os.PathLike[str],
        subject: str,
        *,
        expected_snapshot: str | None = None,
    ) -> str:
        """Stage reviewed changes and create one verified conventional commit.

        Parameters: self - review repository; path - exact checkout; subject - conventional commit subject;
            expected_snapshot - digest captured from the review, if available.
        Returns: the created commit's full object ID.
        """
        print(f"self={self} path={path} subject={subject} expected_snapshot={expected_snapshot}")
        reply = self._native("review_commit", root=_wire(Path(path).resolve()), subject=subject or "", expected=expected_snapshot)
        if reply["commit"] is None:
            raise WorktreeChangedError(
                "Worktree changed during review; the diff must be refreshed before committing"
            )
        print(reply["commit"])
        return reply["commit"]

    def decline(self, workspace: ReviewWorkspace, before: Snapshot, file: DiffFile) -> None:
        """Reverse one reviewed file with a new commit, undoing a failed one.

        Parameters: self - review repository; workspace - displayed range;
            before - loaded checkout; file - confirmed file.
        Returns: None.
        """
        print(f"{self=} workspace={workspace.root} {before=} file={file.path}")
        if not workspace.review_base or workspace.viewing_published or not before.branch or before.branch != workspace.branch:
            raise GitReviewError("Open the committed change on its checked-out branch")
        if before.root != workspace.root:
            raise GitReviewError("The checkout changed. Reopen review.")
        paths = (file.old_path, file.path) if file.status == "renamed" else (file.path,)
        self._native(
            "review_decline", root=_wire(workspace.root), branch=workspace.branch, head=before.head,
            base=workspace.review_base, snapshot=workspace.snapshot, paths=[_wire(path) for path in paths],
        )
        print(None)

    def _git(self, path, *args: str, timeout: float | None = None) -> str:
        result = self._run_git(path, *args, timeout=timeout)
        return result.stdout

    def _run_git(
        self,
        path,
        *args: str,
        timeout: float | None = None,
        check: bool = True,
        text: bool = True,
    ):
        try:
            # Folder names need not be UTF-8.
            encoding = {"encoding": "utf-8", "errors": "surrogateescape"} if text else {}
            return self._runner(
                ["git", "-C", str(Path(path).resolve()), *args],
                check=check,
                capture_output=True,
                timeout=timeout or self.timeout,
                **encoding,
            )
        except (OSError, subprocess.SubprocessError) as error:
            detail = getattr(error, "stderr", "") or str(error)
            raise GitReviewError(str(detail).strip()) from error


def _wire(path: str | os.PathLike[str]) -> str:
    """Write a path with one character per byte, because names need not be UTF-8.

    Parameters: path - file path.
    Returns: text for the native library.
    """
    print(f"path={path!r}")
    result = os.fsencode(path).decode("latin-1")
    print(f"result={result!r}")
    return result


def _diff_lines(kinds: str, texts: str, old: str, new: str) -> tuple[DiffLine, ...]:
    """Build display lines from the columns of a native reply.

    Parameters: kinds - space-separated line kinds; texts - newline-separated line texts;
        old - comma-separated line numbers before the change; new - line numbers after it.
    Returns: display lines.
    """
    print(f"kinds={len(kinds)} chars texts={len(texts)} chars old={len(old)} chars new={len(new)} chars")
    numbers = ((int(cell) if cell else None for cell in side.split(",")) for side in (old, new))
    result = tuple(map(DiffLine._make, zip(kinds.split(), texts.split("\n"), *numbers)))
    print(f"result={len(result)} lines")
    return result


def _diff_files(rows: list[dict[str, Any]]) -> tuple[DiffFile, ...]:
    """Build review files from a native reply.

    Parameters: rows - files with their display lines.
    Returns: review files.
    """
    print(f"rows={len(rows)}")
    result = tuple(
        DiffFile(**{
            **row,
            "path": os.fsdecode(row["path"].encode("latin-1")),
            "old_path": os.fsdecode(row["old_path"].encode("latin-1")),
            "lines": _diff_lines(*row["lines"]),
        })
        for row in rows
    )
    print(f"result={len(result)} files")
    return result


def parse_unified_diff(patch: str) -> tuple[DiffFile, ...]:
    """Read a Git patch into display rows. A deleted file has one notice instead of its contents.

    Parameters: patch - output of ``git diff``.
    Returns: review files in patch order.
    """
    print(f"patch={len(patch)} chars")
    result = _diff_files(native.call("parse_patch", text=patch))
    print(f"result={len(result)} files")
    return result


def local_range(path: str) -> LocalRange | None:
    """Find the task commits of a linked worktree, whether or not they were pushed.

    Parameters: path - checkout.
    Returns: the range, or None without commits or a recorded start.
    """
    print(f"path={path}")
    found = native.call("review_local_range", path=_wire(path), timeout=5)
    result = None
    if found:
        primary = os.fsdecode(found["primary"].encode("latin-1"))
        result = LocalRange(path, Path(primary).name, found["branch"], found["base"], found["head"], found["count"])
    print(result)
    return result
