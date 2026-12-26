"""Persist project-scoped and global terminal commands outside user notes.

The runtime-generated document stores command text separately from notes and
hotkey configuration. It supports the ``§scp`` / ``§scg`` save flows and the
``§e`` search overlay, where project commands are visible only in the focused
terminal's project while global commands remain available everywhere.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .base_component import BaseComponent
from .native import review_module
from .service_console import show_message


@dataclass(frozen=True)
class SavedCommand:
    """One command available to the saved-command search overlay.

    Args:
        command: Shell command text to type into the focused terminal.
        scope: ``"global"`` or ``"project"`` visibility.
        project_path: Focused project path for project-scoped commands.
        saved_at: Unix timestamp from the most recent save.
        last_used_at: Unix timestamp from the most recent selection, if any.
    """

    command: str
    scope: str
    project_path: str | None
    saved_at: float
    last_used_at: float | None = None


class SavedCommandStore(BaseComponent):
    """Atomically persist and search saved terminal commands.

    Args:
        path: JSON runtime-state path. It is intentionally gitignored and never
            shares storage with notes or the hotkey configuration.
        logger: Shared application logger.
    """

    def __init__(self, path: Path | str, logger=None):
        """Load the saved command list.
        Parameters: self - store; path - command file; logger - service diagnostics.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} path={path} logger={type(logger).__name__}", file=sys.stderr)
        self.path = Path(path)
        self._lock = threading.RLock()
        self._commands = review_module().SavedCommands(
            self.path, self._normalize_project_path, show_message
        )
        super().__init__(logger)
        print(None, file=sys.stderr)

    def save(
        self,
        command: str,
        *,
        scope: str,
        project_path: str | None = None,
        now: float | None = None,
    ) -> None:
        """Save or refresh one command without creating duplicate entries.

        Parameters: self - store; command - private shell text; scope - global or project;
            project_path - focused directory; now - optional Unix timestamp.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} command=<private> scope={scope} "
              f"project_path={project_path} now={now}", file=sys.stderr)
        self._update(command, scope, project_path, now, used=False)
        print(None, file=sys.stderr)

    def search(self, query: str, *, project_path: str | None) -> list[SavedCommand]:
        """Return commands visible to *project_path* matching a text fragment.

        Parameters: self - store; query - private substring; project_path - focused directory.
        Returns: visible matches ordered by last use then save time.
        """
        print(f"self={object.__repr__(self)} query=<private> project_path={project_path}", file=sys.stderr)
        normalized_path = self._normalize_project_path(project_path)
        with self._lock:
            matches = self._commands.search(query, normalized_path)
        result = [SavedCommand(*row) for row in matches]
        print(f"result=<{len(result)} private commands>", file=sys.stderr)
        return result

    def record_use(
        self,
        command: str,
        *,
        scope: str,
        project_path: str | None = None,
        now: float | None = None,
    ) -> None:
        """Record that a saved command was selected from the search overlay.

        Parameters: self - store; command - private shell text; scope - global or project;
            project_path - focused directory; now - optional Unix timestamp.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} command=<private> scope={scope} "
              f"project_path={project_path} now={now}", file=sys.stderr)
        self._update(command, scope, project_path, now, used=True)
        print(None, file=sys.stderr)

    def _update(
        self, command: str, scope: str, project_path: str | None, now: float | None, *, used: bool
    ) -> None:
        """Serialize access while native storage releases the interpreter for disk writes.
        Parameters: self - store; command - private text; scope - visibility; project_path - directory;
            now - optional timestamp; used - record a selection instead of saving.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} command=<private> scope={scope} "
              f"project_path={project_path} now={now} used={used}", file=sys.stderr)
        path = self._normalize_project_path(project_path)
        timestamp = time.time() if now is None else now
        try:
            with self._lock:
                self._commands.update(command, scope, path, timestamp, used)
        except OSError as error:
            show_message(f"Failed to persist saved commands to {self.path}: {error}")
        print(None, file=sys.stderr)

    @staticmethod
    def _normalize_project_path(project_path: str | None) -> str | None:
        """Return a stable absolute project path, if a usable path was supplied."""
        if not isinstance(project_path, str) or not project_path.strip():
            return None
        return os.path.abspath(os.path.expanduser(os.path.expandvars(project_path)))
