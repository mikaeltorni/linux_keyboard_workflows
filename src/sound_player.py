"""Asynchronous sound effect playback for hotkey bindings.

Plays short audio files (mp3/wav) through the first available command-line
audio backend without blocking the interceptor's event loop. Playback failures
are logged and swallowed so a missing player or sound file never disturbs
keyboard interception.

Components:
    - SoundPlayer: Resolves sound paths and spawns a detached playback process.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .base_component import BaseComponent
from .service_console import show_message

# Candidate backends, ordered by preference. Each entry is the argv prefix the
# sound file path is appended to. ffplay/mpv decode mp3; paplay handles wav.
_BACKEND_CANDIDATES: tuple[tuple[str, list[str]], ...] = (
    ("ffplay", ["-nodisp", "-autoexit", "-loglevel", "quiet"]),
    ("mpv", ["--no-video", "--really-quiet"]),
    ("paplay", []),
    ("aplay", ["-q"]),
)


class SoundPlayer(BaseComponent):
    """Plays sound files via a detached subprocess, failing closed.

    Relative sound paths are resolved against the project root so config
    entries like ``sounds/kitten.mp3`` work regardless of the service's
    working directory.
    """

    def __init__(
        self,
        backend_command: list[str] | None = None,
        project_root: str | None = None,
        enabled: bool = True,
        logger=None,
    ):
        """Initialize the player and pick a playback backend.

        Args:
            backend_command: Explicit argv prefix to play a file with. When
                omitted, the first available backend from the candidates is used.
            project_root: Base directory for resolving relative sound paths.
                Defaults to the repository root.
            enabled: When ``False`` the player is inert and :meth:`play` never
                spawns a process; used when the ``sound_effects`` component was
                not installed so callers need no ``None`` handling.
            logger: Debug logger instance used for entry logs.
        """
        super().__init__(logger)
        self.enabled = enabled
        self.project_root = Path(project_root) if project_root else Path(__file__).resolve().parent.parent
        self.backend_command = self._detect_backend() if backend_command is None else backend_command
        self.log_entry(
            "sound_player.py_SoundPlayer.__init__",
            backend_command=self.backend_command,
            project_root=str(self.project_root),
            enabled=self.enabled,
        )

    def _detect_backend(self) -> list[str] | None:
        """Return the argv prefix of the first installed audio backend, or None.

        Returns:
            The argv prefix (executable plus fixed args) of the first available
            backend in :data:`_BACKEND_CANDIDATES`, or ``None`` when none are
            installed.
        """
        self.log_entry("sound_player.py__detect_backend")
        for name, extra_args in _BACKEND_CANDIDATES:
            executable = shutil.which(name)
            if executable:
                return [executable, *extra_args]
        return None

    def play(self, sound_path: str | None) -> bool:
        """Play a sound file asynchronously.

        Args:
            sound_path: Absolute or project-root-relative path to the file, or
                None to do nothing.

        Returns:
            True when a playback process was spawned, False otherwise.
        """
        self.log_entry("sound_player.py_play", sound_path=sound_path)
        if not self.enabled or not sound_path or not self.backend_command:
            return False
        resolved = Path(sound_path)
        if not resolved.is_absolute():
            resolved = self.project_root / resolved
        if not resolved.is_file():
            show_message(f"Sound file not found, skipping playback: {resolved}")
            return False
        try:
            subprocess.Popen(
                [*self.backend_command, str(resolved)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as error:
            show_message(f"Sound playback failed for {resolved}: {error}")
            return False
        return True
