"""Deterministically rename a linked Git repository and its file references.

The service asks Git for tracked and non-ignored untracked paths, performs an
exact byte replacement without model involvement, stages only files it changed,
and records the whole operation in one commit on the repository's primary
branch. Then it moves the repository directory and repairs linked worktrees.
Git metadata and ignored paths never enter the replacement candidate set.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from ..base_component import BaseComponent

ProgressCallback = Callable[[int, str], None]


@dataclass(frozen=True)
class ProjectRenameResult:
    """Outcome of one deterministic repository rename operation."""

    success: bool
    status: str
    message: str
    old_name: str
    new_name: str
    primary_branch: str | None = None
    commit: str | None = None
    files_changed: int = 0
    replacements: int = 0
    new_path: str | None = None


def normalize_project_name(value: str) -> str:
    """Return a single-line project name suitable for content and commit text."""
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())


class ProjectRenameService(BaseComponent):
    """Rewrite exact repository-name references, commit, and move the root."""

    def __init__(self, logger=None, runner: Callable[..., object] | None = None):
        """Initialize with the shared logger and an injectable subprocess runner."""
        super().__init__(logger)
        self._runner = runner or subprocess.run

    def _git(
        self, repo: Path, args: Sequence[str]
    ) -> subprocess.CompletedProcess[bytes]:
        """Run one non-interactive Git command and capture byte output."""
        result = self._runner(
            ["git", "-C", str(repo), *args],
            check=False,
            capture_output=True,
        )
        return result  # type: ignore[return-value]

    @staticmethod
    def _detail(result: subprocess.CompletedProcess[bytes]) -> str:
        """Return a compact Git failure detail safe for the overlay/log."""
        payload = result.stderr or result.stdout or b"Git command failed"
        return os.fsdecode(payload).strip().splitlines()[0][:240]

    def _primary_branch(self, repo: Path) -> str | None:
        """Resolve a main/master primary branch without a network request."""
        remote = self._git(
            repo, ("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
        )
        if remote.returncode == 0:
            value = os.fsdecode(remote.stdout).strip()
            if "/" in value:
                branch = value.split("/", 1)[1]
                if branch in {"main", "master"}:
                    return branch
        for candidate in ("main", "master"):
            exists = self._git(
                repo, ("show-ref", "--verify", "--quiet", f"refs/heads/{candidate}")
            )
            if exists.returncode == 0:
                return candidate
        return None

    @staticmethod
    def _rollback(paths: Sequence[Path], originals: dict[Path, bytes]) -> None:
        """Restore files written before a later staging/commit failure."""
        for path in paths:
            path.write_bytes(originals[path])

    def rename(
        self,
        repo_path: str | os.PathLike[str],
        new_name: str,
        *,
        progress: ProgressCallback | None = None,
    ) -> ProjectRenameResult:
        """Rename the repository folder and exact name bytes in Git-visible files.

        Modified or staged tracked files reject the operation so unrelated work
        can never enter the rename commit. Non-ignored untracked files remain
        eligible, as required by Git's own ignore policy; only matching files
        are staged. Symlinks and submodule directories are not followed.

        Args:
            repo_path: Linked repository root selected in the projects menu.
            new_name: User-entered replacement directory name.
            progress: Optional percent/message callback for background UI.

        Returns:
            A structured result containing status, counts, and commit id.
        """
        old = ""
        new = normalize_project_name(new_name)

        def result(status: str, message: str, **kwargs) -> ProjectRenameResult:
            success = status == "renamed"
            self.logger.info(
                "project_rename.py:result",
                status=status,
                success=success,
                old_name=old,
                new_name=new,
                **kwargs,
            )
            return ProjectRenameResult(success, status, message, old, new, **kwargs)

        if (
            not new
            or new in {".", ".."}
            or "/" in new
            or "\\" in new
            or any(ord(char) < 32 for char in new)
        ):
            return result("invalid_name", "Enter a valid single directory name.")
        repo = Path(repo_path).expanduser()
        root_query = self._git(repo, ("rev-parse", "--show-toplevel"))
        if root_query.returncode != 0:
            return result("not_git_repo", self._detail(root_query))
        root = Path(os.fsdecode(root_query.stdout).strip()).resolve()
        try:
            requested = repo.resolve(strict=True)
        except OSError as error:
            return result("missing_repo", str(error))
        if requested != root:
            return result("not_repo_root", f"Linked path must be repository root: {root}")
        old = root.name
        if old == new:
            return result("unchanged_name", "The new name matches the repository name.")
        destination = root.with_name(new)
        if destination.exists() or destination.is_symlink():
            return result("target_exists", f"Repository destination already exists: {destination}")
        current_query = self._git(root, ("branch", "--show-current"))
        if current_query.returncode != 0:
            return result("branch_error", self._detail(current_query))
        current = os.fsdecode(current_query.stdout).strip()
        primary = self._primary_branch(root)
        if not current or primary is None or current != primary:
            return result(
                "not_primary_branch",
                f"Switch the repository to {primary or 'its primary branch'} first.",
                primary_branch=primary,
            )
        status_query = self._git(root, ("status", "--porcelain=v1", "-z"))
        if status_query.returncode != 0:
            return result("status_error", self._detail(status_query), primary_branch=primary)
        tracked_changes = [
            row for row in status_query.stdout.split(b"\0") if row and not row.startswith(b"?? ")
        ]
        if tracked_changes:
            return result(
                "dirty_repo",
                "Commit or stash existing tracked changes before renaming.",
                primary_branch=primary,
            )
        worktrees_query = self._git(root, ("worktree", "list", "--porcelain"))
        if worktrees_query.returncode != 0:
            return result("worktree_error", self._detail(worktrees_query), primary_branch=primary)
        linked_worktrees = [
            os.fsdecode(line.removeprefix(b"worktree "))
            for line in worktrees_query.stdout.splitlines()
            if line.startswith(b"worktree ")
            and Path(os.fsdecode(line.removeprefix(b"worktree "))).resolve() != root
        ]
        if progress is not None:
            progress(10, "Scanning Git-visible files…")
        listed = self._git(
            root, ("ls-files", "--cached", "--others", "--exclude-standard", "-z")
        )
        if listed.returncode != 0:
            return result("list_error", self._detail(listed), primary_branch=primary)
        old_bytes = old.encode("utf-8")
        new_bytes = new.encode("utf-8")
        originals: dict[Path, bytes] = {}
        replacements: dict[Path, bytes] = {}
        replacement_count = 0
        for raw_name in listed.stdout.split(b"\0"):
            if not raw_name:
                continue
            relative = PurePosixPath(os.fsdecode(raw_name))
            if ".git" in relative.parts or relative.is_absolute() or ".." in relative.parts:
                continue
            path = root.joinpath(*relative.parts)
            if path.is_symlink() or not path.is_file():
                continue
            try:
                original = path.read_bytes()
            except OSError as error:
                return result(
                    "read_error",
                    f"Could not read {relative}: {error}",
                    primary_branch=primary,
                )
            count = original.count(old_bytes)
            if count:
                originals[path] = original
                replacements[path] = original.replace(old_bytes, new_bytes)
                replacement_count += count
        changed_paths = tuple(replacements)
        relative_names = [os.fspath(path.relative_to(root)) for path in changed_paths]
        try:
            total = len(changed_paths)
            for index, path in enumerate(changed_paths, start=1):
                path.write_bytes(replacements[path])
                if progress is not None:
                    progress(10 + int(55 * index / total), f"Updating {index}/{total} files…")
            for offset in range(0, len(relative_names), 100):
                staged = self._git(root, ("add", "--", *relative_names[offset : offset + 100]))
                if staged.returncode != 0:
                    raise RuntimeError(self._detail(staged))
            if progress is not None:
                progress(75, "Creating the rename commit…")
            committed = self._git(
                root,
                (
                    "commit",
                    "--allow-empty",
                    "-m",
                    f"refactor: rename repository {old} to {new}",
                ),
            )
            if committed.returncode != 0:
                raise RuntimeError(self._detail(committed))
        except (OSError, RuntimeError) as error:
            for offset in range(0, len(relative_names), 100):
                self._git(
                    root,
                    (
                        "reset",
                        "--quiet",
                        "HEAD",
                        "--",
                        *relative_names[offset : offset + 100],
                    ),
                )
            self._rollback(changed_paths, originals)
            return result(
                "commit_error",
                str(error),
                primary_branch=primary,
                files_changed=len(changed_paths),
                replacements=replacement_count,
            )
        head = self._git(root, ("rev-parse", "HEAD"))
        commit = os.fsdecode(head.stdout).strip() if head.returncode == 0 else None
        moved = False
        try:
            self.logger.info(
                "project_rename.py:move_repository",
                old_path=str(root),
                destination=str(destination),
                linked_worktrees=len(linked_worktrees),
            )
            root.rename(destination)
            moved = True
            if linked_worktrees:
                repaired = self._git(destination, ("worktree", "repair", *linked_worktrees))
                if repaired.returncode != 0:
                    raise RuntimeError(self._detail(repaired))
                self.logger.info(
                    "project_rename.py:repair_worktrees",
                    destination=str(destination),
                    count=len(linked_worktrees),
                )
        except (OSError, RuntimeError) as error:
            if moved:
                try:
                    destination.rename(root)
                    if linked_worktrees:
                        self._git(root, ("worktree", "repair", *linked_worktrees))
                except OSError as rollback_error:
                    return result(
                        "move_error",
                        f"Repository committed at {destination}, but move/repair failed: {error}; rollback failed: {rollback_error}",
                        primary_branch=primary,
                        commit=commit,
                        files_changed=len(changed_paths),
                        replacements=replacement_count,
                        new_path=str(destination),
                    )
            return result(
                "move_error",
                f"Repository committed, but directory move failed: {error}",
                primary_branch=primary,
                commit=commit,
                files_changed=len(changed_paths),
                replacements=replacement_count,
            )
        if progress is not None:
            progress(100, f"Renamed repository and {len(changed_paths)} files.")
        return result(
            "renamed",
            f"Renamed repository and {replacement_count} references in {len(changed_paths)} files.",
            primary_branch=primary,
            commit=commit,
            files_changed=len(changed_paths),
            replacements=replacement_count,
            new_path=str(destination),
        )


__all__ = [
    "ProjectRenameResult",
    "ProjectRenameService",
    "normalize_project_name",
]
