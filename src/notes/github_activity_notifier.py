"""Transient top-right notifications for new GitHub stars and forks.

This presenter owns an isolated overlay and plays a soft two-note bell
through :class:`~src.sound_player.SoundPlayer`. GitHub polling remains
outside this module so notifications never block the input event thread.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from ..base_component import BaseComponent

if TYPE_CHECKING:
    from ..overlay.overlay_protocol import OverlayController
    from ..sound_player import SoundPlayer

CORNER = "top-right"
DEFAULT_HIDE_SECONDS = 20.0
SOUND_PATH = "sounds/github_bling.wav"

# Dark enough for the overlay's light text while retaining the star/fork hues.
STAR_RGB = (161, 111, 8)
FORK_RGB = (20, 105, 145)
REDSTAR_RGB = (178, 44, 44)


def _css_color(rgb: tuple[int, int, int]) -> str:
    """Return the overlay background color for an RGB triplet."""
    return f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.95)"


class GithubActivityNotifier(BaseComponent):
    """Show and sound a brief top-right toast for a star or fork gain."""

    def __init__(
        self,
        overlay: OverlayController,
        sound_player: SoundPlayer,
        *,
        hide_seconds: float = DEFAULT_HIDE_SECONDS,
        logger=None,
    ) -> None:
        """Initialize the dedicated GitHub activity presenter.

        Args:
            overlay: Isolated overlay controller used only for these toasts.
            sound_player: Shared asynchronous sound player.
            hide_seconds: Seconds before the toast disappears.
            logger: Shared debug logger for activity boundaries.
        """
        self.overlay = overlay
        self.sound_player = sound_player
        self.hide_seconds = max(float(hide_seconds), 0.5)
        self._hide_timer: threading.Timer | None = None
        self._timer_lock = threading.Lock()
        self._pending: list[
            tuple[str, str, str, str, tuple[int, int, int]]
        ] = []
        super().__init__(logger)

    def show_gain(self, kind: str, repository: str, username: str) -> None:
        """Present a transient notification for one gained star or fork.

        Unknown kinds are ignored so a future activity type cannot accidentally
        produce a misleading notification.

        Args:
            kind: ``star`` or ``fork``.
            repository: GitHub ``owner/name`` identifier.
            username: GitHub login responsible for the activity.
        """
        variants: dict[str, tuple[str, tuple[int, int, int]]] = {
            "star": ("★ New star", STAR_RGB),
            "fork": ("⑂ New fork", FORK_RGB),
        }
        variant = variants.get(kind)
        if variant is None:
            self.logger.warn("github_activity_notifier.py:unknown_kind", kind=kind)
            return
        self._enqueue_gain(variant, kind, repository, username)

    def show_loss(self, kind: str, repository: str, username: str) -> None:
        """Present a transient -REDSTAR notification for one removed star.

        Unknown kinds are ignored so a future activity type cannot accidentally
        produce a misleading notification.

        Args:
            kind: ``star`` for a removed star.
            repository: GitHub ``owner/name`` identifier.
            username: GitHub login that removed the star.
        """
        variants: dict[str, tuple[str, tuple[int, int, int]]] = {
            "star": ("-★ REDSTAR", REDSTAR_RGB),
        }
        variant = variants.get(kind)
        if variant is None:
            self.logger.warn("github_activity_notifier.py:unknown_loss_kind", kind=kind)
            return
        self._enqueue_gain(variant, kind, repository, username)

    def _enqueue_gain(
        self,
        variant: tuple[str, tuple[int, int, int]],
        kind: str,
        repository: str,
        username: str,
    ) -> None:
        """Queue or present one toast under ``_timer_lock``.

        Args:
            variant: ``(title, rgb)`` presentation pair for the kind.
            kind: Activity kind label used for logging.
            repository: GitHub ``owner/name`` identifier.
            username: GitHub login responsible for the activity.
        """
        title, rgb = variant
        body = f"{title} · @{username}\n{repository}"
        with self._timer_lock:
            notification = (body, kind, repository, username, rgb)
            if self._hide_timer is not None:
                self._pending.append(notification)
                self.logger.info(
                    "github_activity_notifier.py:queued",
                    kind=kind,
                    repository=repository,
                    username=username,
                    pending=len(self._pending),
                )
                return
            self._present_locked(notification)

    def _present_locked(
        self,
        notification: tuple[str, str, str, str, tuple[int, int, int]],
    ) -> None:
        """Present one queued item while ``_timer_lock`` is held."""
        body, kind, repository, username, rgb = notification
        self.overlay.hide()
        self.overlay.present_corner_toast(
            body,
            corner=CORNER,
            color=_css_color(rgb),
        )
        self.sound_player.play(SOUND_PATH)
        timer = threading.Timer(self.hide_seconds, self._auto_hide)
        timer.daemon = True
        self._hide_timer = timer
        timer.start()
        self.logger.info(
            "github_activity_notifier.py:present",
            kind=kind,
            repository=repository,
            username=username,
            corner=CORNER,
        )

    def stop(self) -> None:
        """Cancel auto-hide and shut down the dedicated overlay."""
        with self._timer_lock:
            timer = self._hide_timer
            self._hide_timer = None
            self._pending.clear()
        if timer is not None:
            timer.cancel()
        self.overlay.hide()
        shutdown = getattr(self.overlay, "shutdown", None)
        if shutdown is not None:
            shutdown()

    def _auto_hide(self) -> None:
        """Hide the current toast and show the next queued gain, if any."""
        self.overlay.hide()
        with self._timer_lock:
            self._hide_timer = None
            next_notification = self._pending.pop(0) if self._pending else None
            if next_notification is not None:
                self._present_locked(next_notification)
        self.logger.info("github_activity_notifier.py:auto_hide", corner=CORNER)
