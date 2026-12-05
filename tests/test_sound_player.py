"""Tests for the SoundPlayer component.

SoundPlayer must resolve relative paths against the project root, skip missing
files without raising, and launch a detached audio backend process for valid
files.
"""

import os
import sys
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.sound_player import SoundPlayer  # noqa: E402


def test_play_missing_file_does_not_spawn(tmp_path):
    """A nonexistent sound file must be skipped without spawning a process."""
    player = SoundPlayer(backend_command=["true"])
    with patch("src.sound_player.subprocess.Popen") as popen:
        played = player.play(str(tmp_path / "missing.mp3"))
    assert played is False
    popen.assert_not_called()


def test_play_existing_file_spawns_backend(tmp_path):
    """An existing file must be handed to the configured backend command."""
    sound = tmp_path / "blip.mp3"
    sound.write_bytes(b"\x00")
    player = SoundPlayer(backend_command=["fakeplayer", "-q"])
    with patch("src.sound_player.subprocess.Popen") as popen:
        played = player.play(str(sound))
    assert played is True
    args = popen.call_args[0][0]
    assert args[:2] == ["fakeplayer", "-q"]
    assert args[-1] == str(sound)


def test_play_relative_path_resolves_against_project_root(tmp_path):
    """Relative paths must resolve against the configured project root."""
    sound = tmp_path / "kitten1.mp3"
    sound.write_bytes(b"\x00")
    player = SoundPlayer(backend_command=["fakeplayer"], project_root=str(tmp_path))
    with patch("src.sound_player.subprocess.Popen") as popen:
        assert player.play("kitten1.mp3") is True
    assert popen.call_args[0][0][-1] == str(sound)


def test_play_none_is_noop():
    """A None path must be ignored quietly."""
    player = SoundPlayer(backend_command=["fakeplayer"])
    with patch("src.sound_player.subprocess.Popen") as popen:
        assert player.play(None) is False
    popen.assert_not_called()


def test_disabled_player_never_spawns_backend(tmp_path):
    """Deselected sound effects must make playback inert."""
    sound = tmp_path / "blip.mp3"
    sound.write_bytes(b"\x00")
    player = SoundPlayer(backend_command=["fakeplayer"], enabled=False)
    with patch("src.sound_player.subprocess.Popen") as popen:
        assert player.play(str(sound)) is False
    popen.assert_not_called()


def test_backend_failure_is_swallowed(tmp_path):
    """A backend spawn failure must not propagate to the caller."""
    sound = tmp_path / "blip.mp3"
    sound.write_bytes(b"\x00")
    player = SoundPlayer(backend_command=["fakeplayer"])
    with patch("src.sound_player.subprocess.Popen", side_effect=OSError("boom")):
        assert player.play(str(sound)) is False


def test_default_backend_detected():
    """Without an explicit backend, the player must pick an available one."""
    with patch("src.sound_player.shutil.which", side_effect=lambda name: "/usr/bin/ffplay" if name == "ffplay" else None):
        player = SoundPlayer()
    assert player.backend_command[0] == "/usr/bin/ffplay"
