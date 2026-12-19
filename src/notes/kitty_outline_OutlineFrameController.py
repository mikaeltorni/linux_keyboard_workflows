"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/kitty_outline.py (SRP split): OutlineFrameController.

The facade kitty_outline.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO
from ..overlay.notes_display import AGENT_PHASE_BADGE_COLORS

import importlib as _importlib


def _facade():
    """Return the facade module notes.kitty_outline (lazy import avoids a cycle).

    Parameters: none.
    Returns: the notes.kitty_outline module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'kitty_outline')

from .kitty_outline_OutlineColor import OutlineColor
from .kitty_outline_constants import OUTLINE_THICKNESS


class OutlineFrameController:
    """Drive the system-Python GTK edge-frame helper over stdin.

    Args:
        spawn: Optional factory returning a started ``Popen`` with stdin pipe.
        logger: Centralized project logger.
    """

    def __init__(
        self,
        *,
        spawn: Callable[[], subprocess.Popen[Any]] | None = None,
        logger: Any = None,
    ) -> None:
        self._logger = logger
        self._spawn = spawn or self._default_spawn
        self._process: _facade().subprocess.Popen[_facade().Any] | None = None
        self._lock = _facade().threading.Lock()
        self._active: set[str] = set()

    def _default_spawn(self) -> subprocess.Popen[Any]:
        interpreter = _facade()._find_outline_helper_interpreter()
        if interpreter is None:
            raise RuntimeError("No Python with libX11 (ctypes) found for outline helper")
        project_root = str(_facade().Path(__file__).resolve().parents[2])
        env = dict(_facade().os.environ)
        _facade()._log(
            self._logger,
            "info",
            "kitty_outline.py:frame_helper_spawn",
            interpreter=interpreter,
            project_root=project_root,
            backend="x11-simple-window",
        )
        return _facade().subprocess.Popen(
            [interpreter, "-m", "src.notes.kitty_outline_helper"],
            cwd=project_root,
            env=env,
            stdin=_facade().subprocess.PIPE,
            stdout=_facade().subprocess.DEVNULL,
            stderr=_facade().subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )

    def _ensure(self) -> TextIO | None:
        with self._lock:
            if self._process is None or self._process.poll() is not None:
                try:
                    self._process = self._spawn()
                except Exception as error:
                    _facade()._log(
                        self._logger,
                        "warn",
                        "kitty_outline.py:frame_helper_spawn_failed",
                        error=str(error),
                    )
                    self._process = None
                    return None
            stdin = self._process.stdin
            return stdin

    def upsert(
        self,
        note_id: str,
        x11_window_id: int,
        color: OutlineColor,
        *,
        thickness: int = OUTLINE_THICKNESS,
    ) -> bool:
        """Create or update the visible edge frame for one note window."""
        if not note_id or not x11_window_id:
            return False
        line = _facade().build_frame_upsert_line(
            note_id, x11_window_id, color, thickness=thickness
        )
        ok = self._write(line)
        if ok:
            self._active.add(note_id)
        return ok

    def remove(self, note_id: str) -> bool:
        """Remove the edge frame for one note."""
        ok = self._write(_facade().build_frame_remove_line(note_id))
        if ok:
            self._active.discard(note_id)
        return ok

    def clear(self) -> bool:
        """Remove every edge frame."""
        ok = self._write("CLEAR")
        if ok:
            self._active.clear()
        return ok

    def sync_desired(
        self,
        desired: Mapping[str, tuple[int, OutlineColor]],
    ) -> None:
        """Apply frames for desired note→(x11_id, color); remove the rest.

        Args:
            desired: note_id → (platform_window_id, outline color).
        """
        for note_id, (x11_id, color) in desired.items():
            self.upsert(note_id, x11_id, color)
        for note_id in list(self._active - set(desired)):
            self.remove(note_id)

    def _write(self, line: str) -> bool:
        stdin = self._ensure()
        if stdin is None:
            return False
        try:
            stdin.write(line.rstrip("\n") + "\n")
            stdin.flush()
            return True
        except (BrokenPipeError, OSError) as error:
            _facade()._log(
                self._logger,
                "warn",
                "kitty_outline.py:frame_helper_write_failed",
                error=str(error),
                line=line[:80],
            )
            with self._lock:
                self._process = None
            return False

    def close(self) -> None:
        """Ask the helper to quit and drop the process handle."""
        try:
            self._write("QUIT")
        except Exception:
            pass
        with self._lock:
            process = self._process
            self._process = None
        if process is not None:
            try:
                process.terminate()
            except Exception:
                pass

