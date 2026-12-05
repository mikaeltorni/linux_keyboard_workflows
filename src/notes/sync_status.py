"""Notes sync-status badge: git state vs origin plus a compact last-edited age.

When the notes stash is linked to a private Git repository at install time
(``mode=git`` in ``notes-git.conf``), the notes overlay shows a small italic
indicator in its top-right corner describing how the local checkout relates to
``origin/<current-branch>`` and how long ago the notes document was last
edited. The relative age reuses :func:`format_relative_age` from the § command
suggestion menu so the units (``s/m/h/d/w/m/y``) match exactly.

The badge is produced here (in the interceptor process) and carried into the
GTK helper process as a marker line inside the normal overlay ``UPDATE``
payload (see :mod:`sync_badge`). The helper renders it as a separate corner
label, so none of the notes text-rendering code needs to change.

Sync labels:
    - ``synced``      local ``HEAD`` matches ``origin/<branch>``.
    - ``↑N``         N local commits not yet on ``origin/<branch>``.
    - ``↓N``         N remote commits not yet pulled locally.
    - ``↑N↓M``       the branches have diverged.
    - ``local``       no ``origin/<branch>`` remote-tracking ref exists yet.

Only local Git plumbing is used (``rev-parse`` / ``rev-list`` against the
existing remote-tracking ref), so the status never blocks on the network; it
reflects the state as of the last fetch or push.

Components:
    - compute_sync_label: Ahead/behind label vs ``origin/<current-branch>``.
    - format_sync_badge: Full ``"<label> <age>"`` badge string for the corner.
    - NotesSyncBadgeOverlay: Overlay controller decorator that injects the
      badge into every notes overlay update.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import Callable

from ..command_usage_store import format_relative_age
from ..overlay.overlay_protocol import NullOverlayController, OverlayController
from ..overlay.sync_badge import SYNC_BADGE_MARKER, inject_sync_badge
from .git_sync import NotesGitConfig

# Re-compute the (local) Git ahead/behind label at most this often during a
# single notes session, so a long browsing/compose session never spins Git on
# every keystroke. The relative edit age is cheap (a file stat) and is always
# fresh.
_SYNC_LABEL_TTL_SECONDS = 30.0


def _run_git(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    repo_dir: str,
    args: list[str],
) -> str:
    """Run a Git command in ``repo_dir`` and return stripped stdout, or ``""``.

    Any failure (non-zero exit, missing repo, exception) resolves to an empty
    string so sync status is strictly best-effort and never breaks notes.
    """
    try:
        result = runner(
            ["git", *args],
            cwd=repo_dir,
            text=True,
            capture_output=True,
            check=False,
        )
    except Exception:
        return ""
    if result.returncode != 0:
        return ""
    return (result.stdout or "").strip()


def compute_sync_label(
    config: NotesGitConfig,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> str:
    """Return the sync label comparing ``HEAD`` to ``origin/<current-branch>``.

    Args:
        config: Resolved notes Git configuration; local mode yields ``""``.
        runner: Subprocess runner (injectable for tests).

    Returns:
        One of ``synced`` / ``↑N`` / ``↓N`` / ``↑N↓M`` / ``local``, or ``""``
        when notes are not linked to a Git repository.
    """
    if config.mode != "git" or config.repo_dir is None:
        return ""
    repo_dir = str(config.repo_dir)
    branch = _run_git(runner, repo_dir, ["rev-parse", "--abbrev-ref", "HEAD"])
    if not branch or branch == "HEAD":
        # Detached HEAD or unreadable repo: no branch to compare against.
        return "local"
    counts = _run_git(
        runner,
        repo_dir,
        ["rev-list", "--left-right", "--count", f"origin/{branch}...HEAD"],
    )
    if not counts:
        # No origin/<branch> remote-tracking ref yet (never pushed/fetched).
        return "local"
    parts = counts.split()
    if len(parts) != 2:
        return "local"
    try:
        behind, ahead = int(parts[0]), int(parts[1])
    except ValueError:
        return "local"
    if ahead == 0 and behind == 0:
        return "synced"
    if ahead > 0 and behind == 0:
        return f"↑{ahead}"
    if behind > 0 and ahead == 0:
        return f"↓{behind}"
    return f"↑{ahead}↓{behind}"


def format_sync_badge(
    config: NotesGitConfig,
    *,
    now: float | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    label: str | None = None,
) -> str:
    """Return the full ``"<label> <age>"`` badge, or ``""`` when unavailable.

    The age is the relative time since the notes JSON document was last
    modified, formatted with :func:`format_relative_age` (the same compact
    units the § suggestion menu uses). When the label cannot be determined the
    badge degrades to just the age; when the notes file is missing the badge is
    empty so nothing is rendered.

    Args:
        config: Resolved notes Git configuration; local mode yields ``""``.
        now: Current Unix time (injectable for tests); defaults to ``time.time``.
        runner: Subprocess runner forwarded to :func:`compute_sync_label`.
        label: Precomputed sync label; when ``None`` it is computed via Git.
            Lets the overlay wrapper cache the (slightly costlier) Git lookup
            and reuse it across many quick updates.

    Returns:
        The badge string for the corner, or ``""``.
    """
    if config.mode != "git" or config.repo_dir is None:
        return ""
    notes_path = config.notes_path(Path())
    try:
        mtime = os.path.getmtime(notes_path)
    except OSError:
        return ""
    current = time.time() if now is None else float(now)
    age = format_relative_age(max(current - mtime, 0.0))
    if label is None:
        label = compute_sync_label(config, runner=runner)
    return f"{label} {age}" if label else age


class NotesSyncBadgeOverlay(OverlayController):
    """Decorator that injects the notes sync badge into every overlay update.

    Wraps the shared overlay controller handed to the notes mode controller.
    On each ``update`` it prepends a badge line (carrying the current sync
    label and a fresh last-edited age) so the GTK helper renders it in the
    corner. The Git ahead/behind label is cached for the session and refreshed
    at most every :data:`_SYNC_LABEL_TTL_SECONDS`; the edit age is recomputed
    from a file stat on every update so it stays live.

    The decorator is a transparent pass-through when notes are not linked to a
    Git repository, or when the wrapped controller is a
    :class:`NullOverlayController` (no display / headless / tests): in those
    cases no Git commands run and no badge is injected, keeping tests
    deterministic and headless runs free of side effects.
    """

    def __init__(
        self,
        inner: OverlayController,
        *,
        config: NotesGitConfig | None = None,
        logger=None,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    ):
        """Wrap ``inner`` with sync-badge injection.

        Args:
            inner: The underlying overlay controller to delegate to.
            config: Resolved notes Git configuration; defaults to
                :meth:`NotesGitConfig.load` (reads the installer-owned conf).
            logger: Debug logger forwarded to the base component.
            runner: Subprocess runner used for Git lookups (injectable).
        """
        super().__init__(logger)
        self._inner = inner
        self._config = config if config is not None else NotesGitConfig.load()
        self._runner = runner
        # Cached sync label (``None`` until the first computation) and the time
        # it was computed, so the Git lookup is throttled across updates.
        self._label: str | None = None
        self._label_at: float = 0.0
        # When True, browse-list UPDATEs are dropped after an intentional close
        # hide so a late render cannot reach the GTK helper.
        self._browse_updates_suppressed = False
        self.log_entry(
            "sync_status.py_NotesSyncBadgeOverlay.__init__",
            mode=self._config.mode,
            active=self._active(),
        )

    def _active(self) -> bool:
        """Return whether the badge should be produced for this controller.

        Only when notes are Git-linked and the wrapped controller is a real
        on-screen overlay (not the no-op null controller used headless/in tests).
        """
        return self._config.mode == "git" and not isinstance(
            self._inner, NullOverlayController
        )

    def _refresh_label(self) -> None:
        """Recompute the cached sync label if the TTL has elapsed."""
        now = time.time()
        if self._label is None or (now - self._label_at) > _SYNC_LABEL_TTL_SECONDS:
            self._label = compute_sync_label(self._config, runner=self._runner)
            self._label_at = now

    def _badge(self) -> str:
        """Return the current badge string, or ``""`` when inactive."""
        if not self._active():
            return ""
        self._refresh_label()
        return format_sync_badge(
            self._config,
            runner=self._runner,
            label=self._label,
        )

    def show(self, initial_text: str = "", centered: bool = False) -> None:
        """Refresh the cached sync label, then delegate the show to the inner controller."""
        if self._active():
            self._refresh_label()
        self._inner.show(initial_text, centered)

    def update(self, text: str) -> None:
        """Inject the badge line into ``text`` and delegate the update."""
        if self._browse_updates_suppressed:
            self.log_entry("sync_status.py:update_suppressed")
            return
        badge = self._badge()
        if badge:
            text = inject_sync_badge(text, badge)
        self._inner.update(text)

    def suppress_browse_updates(self) -> None:
        """Drop browse-list UPDATEs until :meth:`resume_browse_updates`."""
        self._browse_updates_suppressed = True

    def resume_browse_updates(self) -> None:
        """Allow browse-list UPDATEs again when notes mode reopens."""
        self._browse_updates_suppressed = False

    def hide(self) -> None:
        """Delegate the hide to the inner controller."""
        self._inner.hide()

    def set_color(self, color: str | None) -> None:
        """Delegate the color override to the inner controller."""
        self._inner.set_color(color)

    def set_position(self, position: str | None) -> None:
        """Delegate the placement to the inner controller."""
        self._inner.set_position(position)

    def set_hover_dim_enabled(self, enabled: bool) -> None:
        """Delegate notification-only hover dimming to the inner controller."""
        self._inner.set_hover_dim_enabled(enabled)

    def shutdown(self) -> None:
        """Delegate the shutdown to the inner controller."""
        self._inner.shutdown()


__all__ = [
    "SYNC_BADGE_MARKER",
    "NotesSyncBadgeOverlay",
    "compute_sync_label",
    "format_sync_badge",
]
