"""Nonblocking feedback for unrelated typing at a green F4 confirmation."""

from functools import partial
import threading

from evdev import ecodes

from ..feature_flags import FeatureFlags, SOUND_EFFECTS
from ..sound_player import SoundPlayer
from .controller_constants import VIBE_COMPLETE_OVERLAY_COLOR as GREEN

_HIGHLIGHT = "rgba(156, 79, 10, 0.97)"
_QUIET_KEYS = {
    ecodes.KEY_LEFTSHIFT, ecodes.KEY_RIGHTSHIFT, ecodes.KEY_LEFTCTRL, ecodes.KEY_RIGHTCTRL,
    ecodes.KEY_LEFTALT, ecodes.KEY_RIGHTALT, ecodes.KEY_LEFTMETA, ecodes.KEY_RIGHTMETA,
    ecodes.KEY_CAPSLOCK, ecodes.KEY_UP, ecodes.KEY_DOWN,  # Wheel events also send Up/Down.
}


def _current_card(review, frame):
    """Check that the original confirmation is still on screen under the review lock.
    Parameters: review - controller owning the card; frame - presentation generation.
    Returns: whether this F4 confirmation can still receive feedback.
    """
    print(f"review={object.__repr__(review)} frame={frame}")
    current = (
        review._presentation_generation == frame and review._close_source == "f4"
        and review.active and review._overlay_presented and not review.accepting
        and (review.pending_completion is not None or review.pending_vibe_complete is not None)
    )
    print(current)
    return current


def _paint_card(review, frame, color):
    """Serialize a temporary background change with normal overlay presentation.
    Parameters: review - controller owning the card; frame - original generation; color - target background.
    Returns: whether the original card was repainted.
    """
    print(f"review={object.__repr__(review)} frame={frame} color={color}")
    with review._presentation_lock:
        with review._lock:
            if not _current_card(review, frame):
                print(False)
                return False
            review._presented_color = color
            if color == GREEN:
                review._warning_frame = None
        review.overlay.set_color(color)
    print(True)
    return True


def _flash_card(review, frame):
    """Flash once and play the installed cue off the keyboard thread.
    Parameters: review - controller owning the card; frame - original generation.
    Returns: None.
    """
    print(f"review={object.__repr__(review)} frame={frame}")
    if _paint_card(review, frame, _HIGHLIGHT):
        restore = threading.Timer(0.35, partial(_paint_card, review, frame, GREEN))
        restore.daemon = True
        restore.start()
        player = SoundPlayer(enabled=FeatureFlags.load().is_enabled(SOUND_EFFECTS))
        player.play("sounds/command.mp3")
    print(None)


def warn_on_blocked_key(review, code):
    """Coalesce ignored key presses while the locked controller shows an F4 card.
    Parameters: review - controller owning the card; code - unhandled evdev key.
    Returns: None.
    """
    print(f"review={object.__repr__(review)} code=<private key>")
    frame = review._presentation_generation
    if (code not in _QUIET_KEYS and review._presented_color == GREEN
            and getattr(review, "_warning_frame", None) != frame and _current_card(review, frame)):
        review._warning_frame = frame
        review._submit(partial(_flash_card, review, frame), name="review-close-feedback")
    print(None)
