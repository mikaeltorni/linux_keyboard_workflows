"""Configuration and private-remote synchronization for the notes stash."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

from ..debug_logger import DebugLogger
from .document_merge import merge_notes_documents
from .document_lock import document_lock
from .session_recovery import pending_commit

# Keys in the installer-owned notes-git.conf controlling automatic notes sync.
# ``auto_push`` is read/written by ``pa ap``; both settings are consulted live
# by NotesGitSync so installer changes apply without rebuilding the process.
_AUTO_PUSH_KEY = "auto_push"
_AUTO_PULL_KEY = "auto_pull"


def notes_git_config_path(
    path: str | os.PathLike[str] | None = None,
) -> Path:
    """Return the installer-owned notes-git configuration path.

    Args:
        path: Optional explicit conf path (tests, alternate profiles). When
            omitted, uses ``PHRASE_AUTOMATION_NOTES_GIT_CONFIG`` or the default
            under ``~/.config/phrase-automation/notes-git.conf``.
    """
    if path is not None:
        return Path(path)
    env = os.environ.get("PHRASE_AUTOMATION_NOTES_GIT_CONFIG")
    if env:
        return Path(env)
    return Path.home() / ".config/phrase-automation/notes-git.conf"


def _parse_conf_values(config_path: Path) -> dict[str, str]:
    """Parse ``key=value`` lines from a notes-git conf file.

    Args:
        config_path: Path to the conf file.

    Returns:
        Mapping of stripped keys to stripped values. Missing/unreadable files
        yield an empty mapping.
    """
    try:
        lines = config_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    values: dict[str, str] = {}
    for line in lines:
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def read_notes_auto_push(
    path: str | os.PathLike[str] | None = None,
    *,
    logger: Any = None,
) -> bool:
    """Return the configured notes-commit autopush flag from conf.

    Reports the raw ``auto_push`` value (not gated by ``auto_commit``) so
    ``pa ap`` status reflects what the user last set. Push decisions still
    require auto-commit via :meth:`NotesGitConfig.load`.

    Args:
        path: Optional explicit conf path.
        logger: Optional debug logger for a best-effort diagnostic on fallback.

    Returns:
        ``True`` when the conf has ``auto_push=true`` (case-insensitive).
    """
    config_path = notes_git_config_path(path)
    values = _parse_conf_values(config_path)
    enabled = values.get(_AUTO_PUSH_KEY, "false").lower() == "true"
    if logger is not None:
        logger.file_log(
            "info",
            "git_sync.py:read_notes_auto_push",
            path=str(config_path),
            auto_push=enabled,
        )
    return enabled


def write_notes_auto_push(
    enabled: bool,
    path: str | os.PathLike[str] | None = None,
    *,
    logger: Any = None,
) -> bool:
    """Persist the notes-commit autopush flag and return the stored value.

    Rewrites only the ``auto_push`` key, preserving every other conf entry so
    installer-owned fields (mode, repo_dir, repo_slug, auto_commit) stay intact.

    Args:
        enabled: Whether automatic push after notes commits should be on.
        path: Optional explicit conf path.
        logger: Optional debug logger for a write diagnostic.

    Returns:
        The boolean value written (same as ``enabled``).

    Raises:
        OSError: When the conf file cannot be created or written.
    """
    config_path = notes_git_config_path(path)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    values = _parse_conf_values(config_path)
    values[_AUTO_PUSH_KEY] = "true" if enabled else "false"
    # Preserve original key order where possible: rewrite known keys first.
    lines: list[str] = []
    seen = set()
    if config_path.is_file():
        try:
            for line in config_path.read_text(encoding="utf-8").splitlines():
                if "=" not in line or line.lstrip().startswith("#"):
                    lines.append(line)
                    continue
                key = line.split("=", 1)[0].strip()
                if key == _AUTO_PUSH_KEY:
                    lines.append(f"{_AUTO_PUSH_KEY}={values[_AUTO_PUSH_KEY]}")
                    seen.add(key)
                else:
                    lines.append(line)
                    seen.add(key)
        except OSError:
            lines = []
            seen = set()
    if _AUTO_PUSH_KEY not in seen:
        lines.append(f"{_AUTO_PUSH_KEY}={values[_AUTO_PUSH_KEY]}")
    config_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    if logger is not None:
        logger.file_log(
            "info",
            "git_sync.py:write_notes_auto_push",
            path=str(config_path),
            auto_push=enabled,
        )
    return enabled


def read_notes_auto_pull(
    path: str | os.PathLike[str] | None = None,
    *,
    logger: Any = None,
) -> bool:
    """Return whether startup pulls are enabled for the assigned notes repo.

    Args:
        path: Optional explicit conf path.
        logger: Optional debug logger for the read diagnostic.

    Returns:
        ``True`` when the conf contains ``auto_pull=true``.
    """
    config_path = notes_git_config_path(path)
    enabled = _parse_conf_values(config_path).get(_AUTO_PULL_KEY, "false").lower() == "true"
    if logger is not None:
        logger.file_log(
            "info",
            "git_sync.py:read_notes_auto_pull",
            path=str(config_path),
            auto_pull=enabled,
        )
    return enabled


def write_notes_auto_pull(
    enabled: bool,
    path: str | os.PathLike[str] | None = None,
    *,
    logger: Any = None,
) -> bool:
    """Persist the assigned-notes-repository startup-pull flag.

    Only ``auto_pull`` is rewritten; all other installer-owned and unknown
    configuration lines remain unchanged.

    Args:
        enabled: Whether startup pulls should run.
        path: Optional explicit conf path.
        logger: Optional debug logger for the write diagnostic.

    Returns:
        The boolean value written.
    """
    config_path = notes_git_config_path(path)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    value = "true" if enabled else "false"
    lines: list[str] = []
    seen = False
    if config_path.is_file():
        try:
            for line in config_path.read_text(encoding="utf-8").splitlines():
                if "=" not in line or line.lstrip().startswith("#"):
                    lines.append(line)
                    continue
                key = line.split("=", 1)[0].strip()
                if key == _AUTO_PULL_KEY:
                    lines.append(f"{_AUTO_PULL_KEY}={value}")
                    seen = True
                else:
                    lines.append(line)
        except OSError:
            lines = []
    if not seen:
        lines.append(f"{_AUTO_PULL_KEY}={value}")
    config_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if logger is not None:
        logger.file_log(
            "info",
            "git_sync.py:write_notes_auto_pull",
            path=str(config_path),
            auto_pull=enabled,
        )
    return enabled


@dataclass(frozen=True)
class NotesGitConfig:
    """Resolved notes storage and synchronization settings."""

    mode: str = "local"
    repo_dir: Path | None = None
    repo_slug: str = ""
    auto_commit: bool = False
    auto_push: bool = False
    auto_pull: bool = False
    # Path the settings were loaded from, when known. Lets NotesGitSync re-read
    # auto_pull/auto_push without restarting the daemon. Unit tests that inject
    # bare configs leave this None and keep the in-memory flags.
    config_path: Path | None = None

    @classmethod
    def load(cls, path: str | os.PathLike[str] | None = None) -> "NotesGitConfig":
        """Load the installer-owned key/value configuration.

        Invalid, missing, or incomplete Git configuration intentionally resolves
        to local mode so notes remain available. When a conf path is known it is
        stored on the result so live autopull/autopush re-reads can find it later.

        Args:
            path: Optional explicit conf path; otherwise uses
                :func:`notes_git_config_path`.
        """
        config_path = notes_git_config_path(path)
        values = _parse_conf_values(config_path)
        if not values:
            return cls(config_path=config_path if config_path.is_file() else None)
        repo_dir = Path(values["repo_dir"]).expanduser() if values.get("repo_dir") else None
        if (
            values.get("mode") != "git"
            or repo_dir is None
            or not (repo_dir / ".git").is_dir()
            or not values.get("repo_slug")
        ):
            return cls(config_path=config_path if config_path.is_file() else None)
        auto_commit = values.get("auto_commit", "false").lower() == "true"
        return cls(
            mode="git",
            repo_dir=repo_dir,
            repo_slug=values.get("repo_slug", ""),
            auto_commit=auto_commit,
            auto_push=auto_commit and values.get("auto_push", "false").lower() == "true",
            auto_pull=values.get("auto_pull", "false").lower() == "true",
            config_path=config_path,
        )

    def notes_path(self, fallback: Path) -> Path:
        """Return the repository JSON document or the supplied local fallback."""
        return self.repo_dir / "notes.json" if self.mode == "git" and self.repo_dir else fallback


class NotesGitSync:
    """Commit notes changes and push only to a GitHub-private repository."""

    def __init__(
        self,
        config: NotesGitConfig,
        *,
        logger: DebugLogger | None = None,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        pre_commit_flush: Callable[[], None] | None = None,
    ):
        self.config = config
        self.logger = logger or DebugLogger()
        self.runner = runner
        self._pre_commit_flush = pre_commit_flush
        # While a batch is open (hold-to-sweep key held), record_change defers
        # its messages here so the whole run lands in one commit on end_batch.
        # While at least one batch is open (notes UI on screen, and/or a
        # hold-to-sweep key held inside it), record_change defers its messages
        # here so the whole session lands in one commit when the outermost
        # batch closes. Batches nest via a depth counter.
        self._batch_depth = 0
        self._batch_messages: list[str] = []
        # Notes-session flushes and explicit generated-artifact commits both
        # run on background workers. Serialize their index/commit/push
        # sequences so they cannot race through the same NOTES repository.
        # Re-entrant because an agent mutation holds :meth:`transaction`
        # across document write -> record_change, and record_change enters the
        # same lock again on that thread.
        self._git_lock = threading.RLock()
        # ``_git_lock`` only protects one NotesGitSync instance. The resident
        # app, CLI tools, and background helpers each build their own instance,
        # often in different processes, so they also share this advisory lock
        # keyed by the canonical repository metadata path.
        self._repository_lock = (
            document_lock(self.config.repo_dir / ".git")
            if self.config.repo_dir is not None
            else None
        )

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Hold the cross-instance repository transaction lock.

        Agent-facing note mutations combine this with the notes document lock
        so no resident-app writer can insert a session change between the
        tool's JSON write and its Git commit. The lock is re-entrant: the
        subsequent :meth:`record_change` call safely enters it again.
        """
        with self._git_lock:
            if self._repository_lock is None:
                yield
                return
            with self._repository_lock:
                yield

    def _live_auto_push(self) -> bool:
        """Return whether this commit should be pushed after success.

        When the config was loaded from a conf file (``config_path`` set), the
        ``auto_push`` key is re-read from disk so ``pa ap`` takes effect without
        restarting the daemon. Unit tests that inject a bare
        :class:`NotesGitConfig` without a path keep the in-memory flag.

        Effective push still requires ``auto_commit`` (already required to
        reach the push step) and a verified-private remote checked by the
        caller.
        """
        if not self.config.auto_commit:
            return False
        path = self.config.config_path
        if path is not None and path.is_file():
            # Re-load so auto_push stays gated by auto_commit in conf.
            fresh = NotesGitConfig.load(path)
            enabled = fresh.auto_push
            self.logger.file_log(
                "info",
                "git_sync.py:_live_auto_push",
                path=str(path),
                auto_push=enabled,
            )
            return enabled
        return self.config.auto_push

    def _live_auto_pull(self) -> bool:
        """Return the current startup-pull setting without restarting the app."""
        path = self.config.config_path
        if path is not None and path.is_file():
            fresh = NotesGitConfig.load(path)
            enabled = fresh.auto_pull
            self.logger.file_log(
                "info",
                "git_sync.py:_live_auto_pull",
                path=str(path),
                auto_pull=enabled,
            )
            return enabled
        return self.config.auto_pull

    def pull(self) -> bool:
        """Pull the assigned notes repository and resolve merge conflicts.

        The operation is intended for application startup, before the notes
        session copy is seeded. It fetches the configured branch, merges it,
        and treats a conflict in ``notes.json`` as an additive merge: local
        notes and placement win while remote-only notes and metadata survive.
        Other conflicted files keep the local version so a remote artifact
        cannot silently overwrite local work. A resolved merge is pushed only
        when the existing private-remote auto-push setting permits it.

        Returns:
            ``True`` when pulling is disabled or completed, otherwise ``False``
            while leaving the repository in its pre-merge state when possible.
        """
        if self.config.mode != "git" or self.config.repo_dir is None:
            return True
        if not self._live_auto_pull():
            self.logger.info("git_sync.py:pull_skipped", reason="auto_pull_disabled")
            return True
        with self._git_lock:
            if self._repository_lock is None:
                return self._pull_locked()
            with self._repository_lock:
                return self._pull_locked()

    def _pull_locked(self) -> bool:
        """Run :meth:`pull` while holding the repository-operation lock."""
        if not self._ensure_repo_healthy(context="pre_pull"):
            return False
        stashed = self._stash_local_changes()
        if stashed is None:
            return False
        branch = self._git_stdout(["git", "symbolic-ref", "--short", "HEAD"])
        if not branch:
            self.logger.warn("git_sync.py:pull_skipped", reason="detached_head")
            return self._restore_local_stash(stashed)
        remote = self._git_stdout(["git", "config", "--get", f"branch.{branch}.remote"]) or "origin"
        if remote == ".":
            self.logger.warn("git_sync.py:pull_skipped", branch=branch, reason="local_upstream")
            return self._restore_local_stash(stashed)
        if not self._run(["git", "fetch", "--prune", remote, branch]):
            self.logger.warn("git_sync.py:pull_failed", branch=branch, remote=remote, stage="fetch")
            return self._restore_local_stash(stashed)

        upstream = f"{remote}/{branch}"
        merge = self.runner(
            ["git", "merge", "--no-edit", upstream],
            cwd=self.config.repo_dir,
            text=True,
            capture_output=True,
            check=False,
        )
        if merge.returncode == 0:
            restored = self._restore_local_stash(stashed)
            self.logger.info("git_sync.py:pull_complete", branch=branch, remote=remote, conflicted=False)
            return restored

        conflicts = self._conflicted_paths()
        if conflicts is None or not conflicts:
            self.logger.warn(
                "git_sync.py:pull_failed",
                branch=branch,
                remote=remote,
                stage="merge",
                stderr=self._stderr_summary(merge.stderr or ""),
            )
            self._run(["git", "merge", "--abort"])
            self._restore_local_stash(stashed)
            return False

        if not self._resolve_pull_conflicts(conflicts, upstream):
            self._run(["git", "merge", "--abort"])
            self._restore_local_stash(stashed)
            return False
        if not self._run(["git", "commit", "-m", "Merge remote notes updates"]):
            self._run(["git", "merge", "--abort"])
            self._restore_local_stash(stashed)
            return False
        if not self._restore_local_stash(stashed):
            return False
        self.logger.info(
            "git_sync.py:pull_complete",
            branch=branch,
            remote=remote,
            conflicted=True,
            conflicts=conflicts,
        )
        if not self._live_auto_push():
            return True
        if not self.config.repo_slug or not self._is_private():
            self.logger.warn("git_sync.py:pull_push_skipped", reason="remote_is_not_verified_private")
            return False
        return self._run(["git", "push", "--set-upstream", "origin", "HEAD"])

    def _stash_local_changes(self) -> bool | None:
        """Temporarily protect dirty notes/artifacts so fetch can merge them.

        Returns ``False`` for a clean worktree, ``True`` when a stash was
        created, and ``None`` when Git could not inspect or save the changes.
        The stash is restored before :meth:`pull` returns.
        """
        status = self.runner(
            ["git", "status", "--porcelain", "--untracked-files=all"],
            cwd=self.config.repo_dir,
            text=True,
            capture_output=True,
            check=False,
        )
        if status.returncode:
            self.logger.warn("git_sync.py:pull_failed", stage="status", returncode=status.returncode)
            return None
        if not (status.stdout or "").strip():
            return False
        stash = self.runner(
            ["git", "stash", "push", "--include-untracked", "-m", "phrase-automation autopull"],
            cwd=self.config.repo_dir,
            text=True,
            capture_output=True,
            check=False,
        )
        if stash.returncode:
            self.logger.warn(
                "git_sync.py:pull_failed",
                stage="stash",
                returncode=stash.returncode,
                stderr=self._stderr_summary(stash.stderr or ""),
            )
            return None
        self.logger.info("git_sync.py:pull_stashed_local_changes")
        return True

    def _restore_local_stash(self, stashed: bool | None) -> bool:
        """Restore protected local changes and resolve any stash conflicts."""
        if not stashed:
            return True
        restored = self.runner(
            ["git", "stash", "pop"],
            cwd=self.config.repo_dir,
            text=True,
            capture_output=True,
            check=False,
        )
        if restored.returncode == 0:
            self.logger.info("git_sync.py:pull_restored_local_changes", conflicted=False)
            return True
        conflicts = self._conflicted_paths()
        if conflicts is None or not conflicts:
            self.logger.warn(
                "git_sync.py:pull_failed",
                stage="stash_restore",
                returncode=restored.returncode,
                stderr=self._stderr_summary(restored.stderr or ""),
            )
            return False
        if not self._resolve_stash_conflicts(conflicts):
            return False
        if not self._run(["git", "stash", "drop"]):
            return False
        self.logger.info(
            "git_sync.py:pull_restored_local_changes",
            conflicted=True,
            conflicts=conflicts,
        )
        return True

    def _conflicted_paths(self) -> list[str] | None:
        """Return unmerged paths, or ``None`` when Git could not inspect them."""
        result = self.runner(
            ["git", "diff", "--name-only", "--diff-filter=U"],
            cwd=self.config.repo_dir,
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode:
            return None
        return [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]

    def _resolve_stash_conflicts(self, conflicts: list[str]) -> bool:
        """Resolve conflicts created by applying protected local changes."""
        for relative_path in conflicts:
            if relative_path == "notes.json":
                if not self._resolve_notes_conflict_revisions(":2", ":3"):
                    return False
                continue
            # During stash pop, stage 3 is the user's protected local version.
            if not self._run(["git", "checkout", "--theirs", "--", relative_path]):
                return False
            if not self._run(["git", "add", "--", relative_path]):
                return False
        return True

    def _resolve_pull_conflicts(self, conflicts: list[str], upstream: str) -> bool:
        """Resolve merge paths, semantically combining a conflicted notes file."""
        for relative_path in conflicts:
            if relative_path == "notes.json":
                if not self._resolve_notes_conflict(upstream):
                    return False
                continue
            if not self._run(["git", "checkout", "--ours", "--", relative_path]):
                return False
            if not self._run(["git", "add", "--", relative_path]):
                return False
        return True

    def _resolve_notes_conflict(self, upstream: str) -> bool:
        """Write an additive merge of the local and fetched notes documents."""
        return self._resolve_notes_conflict_revisions("HEAD", upstream)

    def _resolve_notes_conflict_revisions(self, local_revision: str, remote_revision: str) -> bool:
        """Merge two staged Git revisions into the worktree notes document."""
        local = self._show_json(local_revision, "notes.json")
        remote = self._show_json(remote_revision, "notes.json")
        if local is None and remote is None:
            self.logger.warn("git_sync.py:notes_conflict_failed", reason="both_versions_unreadable")
            return False
        merged = local if local is not None else {}
        if remote is not None:
            merge_notes_documents(merged, remote)
        notes_path = self.config.repo_dir / "notes.json"
        temporary = notes_path.with_name(f".{notes_path.name}.autopull.tmp")
        try:
            temporary.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(temporary, notes_path)
        except (OSError, TypeError, ValueError) as error:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            self.logger.warn("git_sync.py:notes_conflict_failed", error=str(error))
            return False
        self.logger.info(
            "git_sync.py:notes_conflict_resolved",
            local=local_revision,
            remote=remote_revision,
        )
        return self._run(["git", "add", "--", "notes.json"])

    def _show_json(self, revision: str, relative_path: str) -> dict[str, Any] | None:
        """Read a JSON file from a Git revision without touching the worktree."""
        result = self.runner(
            ["git", "show", f"{revision}:{relative_path}"],
            cwd=self.config.repo_dir,
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode:
            return None
        try:
            value = json.loads(result.stdout)
        except (TypeError, ValueError) as error:
            self.logger.warn(
                "git_sync.py:notes_conflict_failed",
                revision=revision,
                error=str(error),
            )
            return None
        if not isinstance(value, dict):
            self.logger.warn("git_sync.py:notes_conflict_failed", revision=revision, reason="document_not_object")
            return None
        return value

    _pending_session: threading.Thread | None = None

    def resume_pending_session(self) -> None:
        """Hold background mutations until the recovered session opens.
        Parameters: self - shared notes synchronizer after startup pull.
        Returns: None
        """
        print(f"self={object.__repr__(self)}", file=sys.stderr)
        self._pending_session = pending_commit(self)
        if self._pending_session:
            self._batch_depth = 1
        print(None, file=sys.stderr)

    def begin_batch(self) -> None:
        """Defer commits so a run of mutations lands in a single commit.

        Used for the whole notes-UI session (opened on entry, closed on exit)
        and while a hold-to-sweep key is held inside it: each mutation is
        recorded but not committed, keeping the input loop free of per-note
        git/network latency. Batches nest — only the outermost ``end_batch``
        commits.
        Parameters: self - shared notes synchronizer.
        Returns: None
        """
        print(f"self={object.__repr__(self)}", file=sys.stderr)
        if self._pending_session is not None:
            worker, self._pending_session = self._pending_session, None
            worker.start()
        else:
            self._batch_depth += 1
        print(None, file=sys.stderr)

    def end_batch(self) -> bool:
        """Close one batch level; the outermost close flushes as one commit.

        The commit message lists each deferred message once with an ``(xN)``
        count when it repeated, so a sweep that tagged many notes says so.
        A batch with no recorded changes commits nothing; an ``end_batch``
        without a matching ``begin_batch`` is a safe no-op.
        """
        if self._batch_depth > 0:
            self._batch_depth -= 1
        if self._batch_depth > 0:
            return True
        messages = self._batch_messages
        self._batch_messages = []
        if not messages:
            return True
        return self._commit(self._batch_message(messages))

    @staticmethod
    def _batch_message(messages: list[str]) -> str:
        counts: dict[str, int] = {}
        for message in messages:
            counts[message] = counts.get(message, 0) + 1
        return "; ".join(
            message if count == 1 else f"{message} (x{count})"
            for message, count in counts.items()
        )

    def record_change(self, message: str) -> bool:
        """Commit one notes mutation and optionally push it.

        While a batch is open the message is deferred instead (see
        ``begin_batch``). Push is fail-closed: immediately before every push,
        ``gh repo view`` must report ``PRIVATE`` for the configured repository.
        """
        if self._batch_depth > 0:
            self._batch_messages.append(message)
            return True
        return self._commit(message)

    def record_artifact_change(self, message: str, relative_path: str) -> bool:
        """Commit one generated file inside the NOTES repository.

        This explicit user action commits even when automatic notes commits are
        disabled. It stages and commits only ``relative_path`` and deliberately
        skips ``pre_commit_flush`` so generating a Markdown prompt never writes
        or stages ``notes.json`` as a side effect. Automatic push still follows
        the configured ``auto_push`` setting and private-remote verification.

        Args:
            message: Git commit subject describing the artifact update.
            relative_path: Repository-relative file path to stage and commit.

        Returns:
            ``True`` when the artifact is unchanged or committed successfully.
        """
        if self.config.mode != "git" or self.config.repo_dir is None:
            return False
        path = Path(relative_path)
        if (
            path.is_absolute()
            or not path.parts
            or any(part in ("", ".", "..") for part in path.parts)
        ):
            self.logger.warn(
                "git_sync.py:artifact_path_rejected",
                path=relative_path,
            )
            return False
        normalized = path.as_posix()
        with self._git_lock:
            if self._repository_lock is None:
                return self._record_artifact_change_locked(message, normalized)
            with self._repository_lock:
                return self._record_artifact_change_locked(message, normalized)

    def _record_artifact_change_locked(
        self,
        message: str,
        normalized: str,
    ) -> bool:
        """Commit one validated artifact while holding ``_git_lock``."""
        if not self._ensure_repo_healthy(context="pre_artifact_commit"):
            return False
        if not self._run(["git", "add", "--", normalized]):
            return False
        staged = self.runner(
            ["git", "diff", "--cached", "--quiet", "--", normalized],
            cwd=self.config.repo_dir,
            text=True,
            capture_output=True,
            check=False,
        )
        if staged.returncode == 0:
            return True
        if staged.returncode != 1 or not self._run(
            ["git", "commit", "-m", message, "--", normalized]
        ):
            return False
        if not self._ensure_repo_healthy(context="post_artifact_commit"):
            return False
        if not self._live_auto_push():
            return True
        if not self.config.repo_slug or not self._is_private():
            self.logger.warn(
                "git_sync.py:record_artifact_change",
                reason="remote is not verified private",
            )
            return False
        return self._run(["git", "push", "--set-upstream", "origin", "HEAD"])

    def _commit(self, message: str) -> bool:
        with self._git_lock:
            if self._repository_lock is None:
                return self._commit_locked(message)
            with self._repository_lock:
                return self._commit_locked(message)

    def _commit_locked(self, message: str) -> bool:
        """Commit a notes change while holding the shared Git-operation lock."""
        if not self.config.auto_commit or not self.config.repo_dir:
            return True
        if not self._ensure_repo_healthy(context="pre_commit"):
            return False
        if self._pre_commit_flush is not None:
            self._pre_commit_flush()
        if not self._run(["git", "add", "--", "notes.json"]):
            return False
        staged = self.runner(
            ["git", "diff", "--cached", "--quiet"], cwd=self.config.repo_dir,
            text=True, capture_output=True, check=False,
        )
        if staged.returncode == 0:
            return True
        if staged.returncode != 1 or not self._run(["git", "commit", "-m", message]):
            return False
        if not self._ensure_repo_healthy(context="post_commit"):
            return False
        if not self._live_auto_push():
            return True
        if not self.config.repo_slug or not self._is_private():
            self.logger.warn("git_sync.py:record_change", reason="remote is not verified private")
            return False
        return self._run(["git", "push", "--set-upstream", "origin", "HEAD"])

    def _ensure_repo_healthy(self, *, context: str) -> bool:
        """Verify the notes repository before git mutates note storage.

        A corrupt loose object can leave ``HEAD`` pointing at a zero-byte object.
        When the tracked upstream has the missing object, a forced fetch repairs
        the local object database without touching ``notes.json``.
        """
        if self._repo_health_check(context=context):
            return True
        if not self._recover_from_upstream(context=context):
            return False
        return self._repo_health_check(context=f"{context}_after_fetch")

    def _repo_health_check(self, *, context: str) -> bool:
        """Return whether ``HEAD`` and its reachable objects are usable."""
        checks = (
            ["git", "rev-parse", "--verify", "HEAD^{commit}"],
            ["git", "fsck", "--connectivity-only", "--no-dangling"],
        )
        for command in checks:
            result = self.runner(
                command,
                cwd=self.config.repo_dir,
                text=True,
                capture_output=True,
                check=False,
            )
            if result.returncode:
                self.logger.warn(
                    "git_sync.py:repo_unhealthy",
                    context=context,
                    command=" ".join(command),
                    returncode=result.returncode,
                    stderr=self._stderr_summary(result.stderr),
                )
                return False
        return True

    def _recover_from_upstream(self, *, context: str) -> bool:
        """Fetch the configured upstream branch after quarantining empty objects."""
        branch = self._git_stdout(["git", "symbolic-ref", "--short", "HEAD"])
        if not branch:
            self.logger.warn("git_sync.py:repo_repair_skipped", context=context, reason="missing branch")
            return False
        remote = self._git_stdout(["git", "config", "--get", f"branch.{branch}.remote"])
        merge_ref = self._git_stdout(["git", "config", "--get", f"branch.{branch}.merge"])
        if not remote or not merge_ref:
            self.logger.warn(
                "git_sync.py:repo_repair_skipped",
                context=context,
                branch=branch,
                reason="missing upstream",
            )
            return False
        remote_ref = merge_ref if merge_ref.startswith("refs/") else f"refs/heads/{merge_ref}"
        tracking_ref = remote_ref.removeprefix("refs/heads/")
        quarantined = self._quarantine_empty_loose_objects()
        fetch_spec = f"+{remote_ref}:refs/remotes/{remote}/{tracking_ref}"
        result = self.runner(
            ["git", "fetch", "--force", remote, fetch_spec],
            cwd=self.config.repo_dir,
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode:
            self.logger.warn(
                "git_sync.py:repo_repair_failed",
                context=context,
                branch=branch,
                remote=remote,
                returncode=result.returncode,
                stderr=self._stderr_summary(result.stderr),
            )
            return False
        self.logger.info(
            "git_sync.py:repo_repair_fetch",
            context=context,
            branch=branch,
            remote=remote,
            ref=remote_ref,
            quarantined_empty_objects=quarantined,
        )
        return True

    def _git_stdout(self, command: list[str]) -> str:
        """Run a git metadata command and return stripped stdout on success."""
        result = self.runner(
            command,
            cwd=self.config.repo_dir,
            text=True,
            capture_output=True,
            check=False,
        )
        return result.stdout.strip() if result.returncode == 0 else ""

    def _quarantine_empty_loose_objects(self) -> int:
        """Move zero-byte loose objects aside so fetch can repopulate them."""
        if self.config.repo_dir is None:
            return 0
        objects_dir = self.config.repo_dir / ".git" / "objects"
        if not objects_dir.is_dir():
            return 0
        quarantine_dir = self.config.repo_dir / ".git" / "phrase-automation-corrupt-objects"
        count = 0
        for prefix_dir in objects_dir.iterdir():
            if (
                not prefix_dir.is_dir()
                or len(prefix_dir.name) != 2
                or any(char not in "0123456789abcdef" for char in prefix_dir.name)
            ):
                continue
            for object_path in prefix_dir.iterdir():
                if (
                    not object_path.is_file()
                    or len(object_path.name) != 38
                    or any(char not in "0123456789abcdef" for char in object_path.name)
                ):
                    continue
                try:
                    if object_path.stat().st_size != 0:
                        continue
                    quarantine_dir.mkdir(parents=True, exist_ok=True)
                    target = quarantine_dir / f"{prefix_dir.name}{object_path.name}"
                    suffix = 1
                    while target.exists():
                        target = quarantine_dir / f"{prefix_dir.name}{object_path.name}.{suffix}"
                        suffix += 1
                    object_path.replace(target)
                    count += 1
                except OSError as error:
                    self.logger.warn(
                        "git_sync.py:quarantine_empty_object_failed",
                        path=str(object_path),
                        error=str(error),
                    )
        if count:
            self.logger.warn(
                "git_sync.py:quarantine_empty_objects",
                count=count,
                quarantine=str(quarantine_dir),
            )
        return count

    def _is_private(self) -> bool:
        result = self.runner(
            ["gh", "repo", "view", self.config.repo_slug, "--json", "visibility", "--jq", ".visibility"],
            cwd=self.config.repo_dir,
            text=True,
            capture_output=True,
            check=False,
        )
        return result.returncode == 0 and result.stdout.strip().upper() == "PRIVATE"

    def _run(self, command: list[str]) -> bool:
        result = self.runner(
            command,
            cwd=self.config.repo_dir,
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode:
            self.logger.warn("git_sync.py:_run", command=" ".join(command), returncode=result.returncode)
        return result.returncode == 0

    @staticmethod
    def _stderr_summary(stderr: str) -> str:
        """Return a compact git stderr summary for diagnostics."""
        return " ".join(stderr.split())[:300]
