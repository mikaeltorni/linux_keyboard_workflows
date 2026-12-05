"""Background Git metadata lookup for the optional §d development overlay."""

from __future__ import annotations

import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .base_component import BaseComponent
from .overlay.overlay_protocol import OverlayController

DEVBUILD_OVERLAY_COLOR = "rgba(22, 78, 99, 0.94)"
GIT_TIMEOUT_SECONDS = 2


@dataclass(frozen=True)
class DevbuildStatus:
    """Git metadata identifying the exact source code loaded by the app."""

    commit: str
    branch: str
    worktree: Path

    def render(self) -> str:
        """Format concise, user-visible build metadata for the status overlay."""
        return (
            f"Loaded commit: {self.commit}\n"
            f"Branch: {self.branch or 'detached'}\n"
            f"Worktree: {self.worktree.name}"
        )


def _run_git(repo_root: Path, *args: str) -> str:
    """Run one bounded Git query and return its stripped standard output."""
    result = subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        check=True,
        text=True,
        timeout=GIT_TIMEOUT_SECONDS,
    )
    return result.stdout.strip()


def read_devbuild_status(project_root: Path) -> DevbuildStatus:
    """Read the commit, branch, and worktree of the source currently loaded by the app."""
    worktree = Path(_run_git(project_root, "rev-parse", "--show-toplevel").strip())
    return DevbuildStatus(
        commit=_run_git(project_root, "rev-parse", "--short=12", "HEAD").strip(),
        branch=_run_git(project_root, "branch", "--show-current").strip(),
        worktree=worktree,
    )


class DevbuildStatusNotifier(BaseComponent):
    """Present §d data without allowing Git or overlay I/O to stall evdev input."""

    def __init__(
        self,
        overlay: OverlayController,
        project_root: Path,
        *,
        status_reader: Callable[[Path], DevbuildStatus] = read_devbuild_status,
        logger=None,
    ):
        self._overlay = overlay
        self._project_root = Path(project_root)
        self._status_reader = status_reader
        self._generation = 0
        self._state_lock = threading.Lock()
        self._present_lock = threading.Lock()
        super().__init__(logger)

    def show(self) -> None:
        """Queue the Git lookup and bottom-centre presentation for §d."""
        generation = self._next_generation()
        self.logger.info("devbuild_status.py_show_requested", generation=generation)
        self._start_worker(self._show_worker, generation, "devbuild-status-show")

    def dismiss(self) -> None:
        """Supersede older requests and hide the status off the hotkey thread."""
        generation = self._next_generation()
        self._start_worker(self._dismiss_worker, generation, "devbuild-status-dismiss")

    def _next_generation(self) -> int:
        with self._state_lock:
            self._generation += 1
            return self._generation

    def _is_current(self, generation: int) -> bool:
        with self._state_lock:
            return generation == self._generation

    @staticmethod
    def _start_worker(target, generation: int, name: str) -> None:
        threading.Thread(target=target, args=(generation,), daemon=True, name=name).start()

    def _show_worker(self, generation: int) -> None:
        try:
            text = self._status_reader(self._project_root).render()
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            self.logger.warn("devbuild_status.py_status_read_failed", error=str(error))
            text = "Loaded build status unavailable"
        with self._present_lock:
            if not self._is_current(generation):
                return
            self._overlay.set_color(DEVBUILD_OVERLAY_COLOR)
            self._overlay.set_hover_dim_enabled(True)
            self._overlay.set_position("bottom-center")
            self._overlay.update(text)
            self.logger.info("devbuild_status.py_status_presented", generation=generation)

    def _dismiss_worker(self, generation: int) -> None:
        with self._present_lock:
            if self._is_current(generation):
                self._overlay.hide()
