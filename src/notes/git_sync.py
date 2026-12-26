"""Configuration and private-remote synchronization for the notes stash."""

from __future__ import annotations

import os
import sys
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

from ..debug_logger import DebugLogger
from .. import native
from .document_lock import document_lock
from .session_recovery import pending_commit


def notes_git_config_path(
    path: str | os.PathLike[str] | None = None,
) -> Path:
    """Return the installer-owned notes-git configuration path.

    Args:
        path: Optional explicit conf path (tests, alternate profiles). When
            omitted, uses ``KBW_NOTES_GIT_CONFIG`` or the default
            under ``~/.config/phrase-automation/notes-git.conf``.
    """
    if path is not None:
        return Path(path)
    env = os.environ.get("KBW_NOTES_GIT_CONFIG")
    if env:
        return Path(env)
    return Path.home() / ".config/phrase-automation/notes-git.conf"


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
        row = native.call("sync_settings", path=str(config_path))
        if row is None:
            return cls(config_path=config_path if config_path.is_file() else None)
        row.update(repo_dir=Path(row["repo_dir"]), config_path=config_path)
        return cls(mode="git", **row)

    def dump(self) -> dict[str, Any]:
        """Give these settings to the native library.

        Parameters: self - repository settings.
        Returns: the settings by name, with paths as text.
        """
        print(f"self={self}", file=sys.stderr)
        result = {
            "repo_dir": str(self.repo_dir),
            "repo_slug": self.repo_slug,
            "auto_commit": self.auto_commit,
            "auto_pull": self.auto_pull,
            "auto_push": self.auto_push,
            "config_path": str(self.config_path) if self.config_path else None,
        }
        print(f"result={result}", file=sys.stderr)
        return result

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
        pre_commit_flush: Callable[[], None] | None = None,
    ):
        self.config = config
        self.logger = logger or DebugLogger()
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
        with self.transaction():
            return self._native("sync_pull")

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
        with self.transaction():
            return self._native("sync_commit_file", path=relative_path, message=message)

    def _commit(self, message: str) -> bool:
        if not self.config.auto_commit or not self.config.repo_dir:
            return True
        with self.transaction():
            # A damaged repository must not receive the session's notes.
            if not self._native("sync_check"):
                return False
            if self._pre_commit_flush is not None:
                self._pre_commit_flush()
            return self._native("sync_commit", message=message)

    def _native(self, operation: str, **arguments: str) -> bool:
        """Run one repository operation while this object holds the repository's lock.

        Parameters: self - notes synchronizer; operation - native operation name;
            arguments - its text values.
        Returns: True when it finished; its failure is logged.
        """
        print(f"self={object.__repr__(self)} operation={operation} arguments={sorted(arguments)}", file=sys.stderr)
        try:
            native.call(operation, config=self.config.dump(), **arguments)
            result = True
        except ValueError as error:
            self.logger.warn(f"git_sync.py:{operation}_failed", error=str(error))
            result = False
        print(f"result={result}", file=sys.stderr)
        return result
