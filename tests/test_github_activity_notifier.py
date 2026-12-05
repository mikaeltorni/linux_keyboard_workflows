"""Tests for transient GitHub star and fork gain notifications."""

import wave
from pathlib import Path

from unittest.mock import MagicMock

from src.notes.github_activity_notifier import (
    CORNER,
    DEFAULT_HIDE_SECONDS,
    FORK_RGB,
    REDSTAR_RGB,
    SOUND_PATH,
    STAR_RGB,
    GithubActivityNotifier,
)


def test_github_activity_toast_last_twenty_seconds_by_default() -> None:
    assert DEFAULT_HIDE_SECONDS == 20.0


class RecordingOverlay:
    """Capture corner toast calls without opening a visible overlay."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str | None]] = []
        self.hide_calls = 0
        self.shutdown_calls = 0

    def present_corner_toast(self, text: str, *, corner: str, color: str | None = None) -> None:
        self.calls.append((text, corner, color))

    def hide(self) -> None:
        self.hide_calls += 1

    def shutdown(self) -> None:
        self.shutdown_calls += 1


def test_bling_sound_is_a_short_wave_asset() -> None:
    """The dedicated notification sound stays short and broadly playable."""
    path = Path(__file__).resolve().parents[1] / SOUND_PATH

    with wave.open(str(path), "rb") as sound:
        duration = sound.getnframes() / sound.getframerate()

    assert path.suffix == ".wav"
    assert 0.3 <= duration <= 0.8


def test_star_gain_uses_top_right_yellow_toast_and_bling() -> None:
    overlay = RecordingOverlay()
    sounds = MagicMock()
    notifier = GithubActivityNotifier(overlay, sounds, hide_seconds=0.2)

    notifier.show_gain("star", "owner/repository", "alice")

    assert overlay.calls == [
        (
            "★ New star · @alice\nowner/repository",
            CORNER,
            f"rgba({STAR_RGB[0]}, {STAR_RGB[1]}, {STAR_RGB[2]}, 0.95)",
        )
    ]
    assert CORNER == "top-right"
    sounds.play.assert_called_once_with(SOUND_PATH)
    notifier.stop()


def test_fork_gain_uses_blue_toast_and_bling() -> None:
    overlay = RecordingOverlay()
    sounds = MagicMock()
    notifier = GithubActivityNotifier(overlay, sounds, hide_seconds=0.2)

    notifier.show_gain("fork", "owner/repository", "bob")

    assert overlay.calls == [
        (
            "⑂ New fork · @bob\nowner/repository",
            CORNER,
            f"rgba({FORK_RGB[0]}, {FORK_RGB[1]}, {FORK_RGB[2]}, 0.95)",
        )
    ]
    sounds.play.assert_called_once_with(SOUND_PATH)
    notifier.stop()


def test_unknown_gain_kind_is_ignored() -> None:
    overlay = RecordingOverlay()
    sounds = MagicMock()
    notifier = GithubActivityNotifier(overlay, sounds)

    notifier.show_gain("watch", "owner/repository", "carol")

    assert overlay.calls == []
    sounds.play.assert_not_called()
    notifier.stop()


def test_star_loss_uses_red_redstar_toast_and_bling() -> None:
    overlay = RecordingOverlay()
    sounds = MagicMock()
    notifier = GithubActivityNotifier(overlay, sounds, hide_seconds=0.2)

    notifier.show_loss("star", "owner/repository", "bob")

    assert overlay.calls == [
        (
            "-★ REDSTAR · @bob\nowner/repository",
            CORNER,
            f"rgba({REDSTAR_RGB[0]}, {REDSTAR_RGB[1]}, {REDSTAR_RGB[2]}, 0.95)",
        )
    ]
    sounds.play.assert_called_once_with(SOUND_PATH)
    notifier.stop()


def test_unknown_loss_kind_is_ignored() -> None:
    overlay = RecordingOverlay()
    sounds = MagicMock()
    notifier = GithubActivityNotifier(overlay, sounds)

    notifier.show_loss("fork", "owner/repository", "carol")

    assert overlay.calls == []
    sounds.play.assert_not_called()
    notifier.stop()


def test_multiple_gains_are_shown_one_at_a_time() -> None:
    overlay = RecordingOverlay()
    sounds = MagicMock()
    notifier = GithubActivityNotifier(overlay, sounds, hide_seconds=10)

    notifier.show_gain("star", "owner/one", "alice")
    notifier.show_gain("fork", "owner/two", "bob")

    assert [call[0] for call in overlay.calls] == ["★ New star · @alice\nowner/one"]
    assert sounds.play.call_count == 1

    notifier._hide_timer.cancel()
    notifier._auto_hide()

    assert [call[0] for call in overlay.calls] == [
        "★ New star · @alice\nowner/one",
        "⑂ New fork · @bob\nowner/two",
    ]
    assert sounds.play.call_count == 2
    notifier.stop()
