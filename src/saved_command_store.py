"""Persist project-scoped and global terminal commands outside user notes.

The runtime-generated document stores command text separately from notes and
hotkey configuration. It supports the ``§scp`` / ``§scg`` save flows and the
``§e`` search overlay, where project commands are visible only in the focused
terminal's project while global commands remain available everywhere.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from .base_component import BaseComponent
from .service_console import show_message

_SCOPES = {"global", "project"}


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
        self._commands = self._load()
        super().__init__(logger)
        self.log_entry(
            "saved_command_store.py_SavedCommandStore.__init__",
            path=str(self.path),
            entries=len(self._commands),
        )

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
        normalized_command = command.strip()
        normalized_path = self._normalize_project_path(project_path)
        if not normalized_command or scope not in _SCOPES:
            print(None, file=sys.stderr)
            return
        if scope == "project" and not normalized_path:
            self.logger.warn(
                "saved_command_store.py_save_missing_project_path",
                command_length=len(normalized_command),
            )
            print(None, file=sys.stderr)
            return
        if scope == "global":
            normalized_path = None
        timestamp = time.time() if now is None else now
        candidate = SavedCommand(
            command=normalized_command,
            scope=scope,
            project_path=normalized_path,
            saved_at=timestamp,
        )
        with self._lock:
            for index, existing in enumerate(self._commands):
                if self._same_identity(existing, candidate):
                    self._commands[index] = SavedCommand(
                        command=existing.command,
                        scope=existing.scope,
                        project_path=existing.project_path,
                        saved_at=timestamp,
                        last_used_at=existing.last_used_at,
                    )
                    break
            else:
                self._commands.append(candidate)
            self._save_locked()
        self.logger.info(
            "saved_command_store.py_save",
            scope=scope,
            project_path=normalized_path,
            command_length=len(normalized_command),
        )

        print(None, file=sys.stderr)

    def search(self, query: str, *, project_path: str | None) -> list[SavedCommand]:
        """Return commands visible to *project_path* matching a text fragment.

        Parameters: self - store; query - private substring; project_path - focused directory.
        Returns: visible matches ordered by last use then save time.
        """
        print(f"self={object.__repr__(self)} query=<private> project_path={project_path}", file=sys.stderr)
        normalized_path = self._normalize_project_path(project_path)
        normalized_query = query.casefold()
        with self._lock:
            matches = [
                entry
                for entry in self._commands
                if normalized_query in entry.command.casefold()
                and (
                    entry.scope == "global"
                    or (normalized_path is not None and entry.project_path == normalized_path)
                )
            ]
        result = sorted(
            matches,
            key=lambda entry: (
                entry.last_used_at is not None,
                entry.last_used_at if entry.last_used_at is not None else entry.saved_at,
            ),
            reverse=True,
        )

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
        normalized_path = self._normalize_project_path(project_path)
        if scope == "global":
            normalized_path = None
        timestamp = time.time() if now is None else now
        with self._lock:
            for index, entry in enumerate(self._commands):
                if (
                    entry.command == command
                    and entry.scope == scope
                    and entry.project_path == normalized_path
                ):
                    self._commands[index] = SavedCommand(
                        command=entry.command,
                        scope=entry.scope,
                        project_path=entry.project_path,
                        saved_at=entry.saved_at,
                        last_used_at=timestamp,
                    )
                    self._save_locked()
                    self.logger.info(
                        "saved_command_store.py_record_use",
                        scope=scope,
                        project_path=normalized_path,
                        command_length=len(command),
                    )
                    print(None, file=sys.stderr)
                    return
        print(None, file=sys.stderr)

    def _load(self) -> list[SavedCommand]:
        """Load valid command entries, treating malformed runtime state as empty."""
        try:
            with self.path.open(encoding="utf-8") as handle:
                data = json.load(handle)
        except FileNotFoundError:
            return []
        except (OSError, json.JSONDecodeError) as error:
            show_message(f"Saved command file {self.path} unreadable, starting fresh: {error}")
            return []
        entries = data.get("commands") if isinstance(data, dict) else None
        if not isinstance(entries, list):
            return []
        loaded: list[SavedCommand] = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            command = entry.get("command")
            scope = entry.get("scope")
            saved_at = entry.get("saved_at")
            last_used_at = entry.get("last_used_at")
            project_path = self._normalize_project_path(entry.get("project_path"))
            if (
                not isinstance(command, str)
                or not command.strip()
                or scope not in _SCOPES
                or not isinstance(saved_at, (int, float))
                or (scope == "project" and not project_path)
                or (last_used_at is not None and not isinstance(last_used_at, (int, float)))
            ):
                continue
            loaded.append(
                SavedCommand(
                    command=command.strip(),
                    scope=scope,
                    project_path=project_path if scope == "project" else None,
                    saved_at=float(saved_at),
                    last_used_at=float(last_used_at) if last_used_at is not None else None,
                )
            )
        return loaded

    def _save_locked(self) -> None:
        """Atomically write the current command list while holding ``_lock``."""
        temp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with temp_path.open("w", encoding="utf-8") as handle:
                json.dump({"commands": [asdict(entry) for entry in self._commands]}, handle, indent=2)
            os.replace(temp_path, self.path)
        except OSError as error:
            show_message(f"Failed to persist saved commands to {self.path}: {error}")

    @staticmethod
    def _normalize_project_path(project_path: str | None) -> str | None:
        """Return a stable absolute project path, if a usable path was supplied."""
        if not isinstance(project_path, str) or not project_path.strip():
            return None
        return os.path.abspath(os.path.expanduser(os.path.expandvars(project_path)))

    @staticmethod
    def _same_identity(first: SavedCommand, second: SavedCommand) -> bool:
        """Return whether two entries represent the same scoped command."""
        return (
            first.command == second.command
            and first.scope == second.scope
            and first.project_path == second.project_path
        )
