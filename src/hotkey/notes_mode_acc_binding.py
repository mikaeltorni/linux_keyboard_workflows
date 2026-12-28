"""Select a visible ACC session for a note without blocking input handling."""

from dataclasses import replace
import sys
import threading
import time

from evdev import ecodes

from ..native import review_module
from ..json_document_cache import read_json_document
from ..agent_monitor.published_status import read_published_snapshot
from ..agent_monitor.tracker_state import default_state_dir, read_session_registry
from ..notes.acc_session_binding import parse_session_candidates, parse_taskbar_candidates
from . import notes_keymap
from .notes_keymap import ACC_COMPLETION_DISMISS_KEYCODE, ACC_SESSION_BIND_KEYCODE

_api = sys.modules[__name__]


def read_taskbar_payload():
    """Read the ACC taskbar's published session list on a worker.

    Parameters: none.
    Returns: the taskbar document, or None if unavailable or invalid.
    """
    try:
        payload = read_json_document(default_state_dir() / "model_status_bar.json")
    except (OSError, ValueError):
        return None
    result = payload if isinstance(payload, dict) and isinstance(payload.get("providers"), list) else None
    return result


class NotesAccBindingMixin:
    """Add the ACC session picker to the notes controller.

    Key handlers deliberately avoid synchronous stdout I/O: a blocked input
    thread would stop every grabbed keyboard and pointer device.
    """

    def set_acc_completion_poller(self, poller):
        """Store the worker used to acknowledge completion alerts.

        Parameters: self - notes controller; poller - background completion poller.
        Returns: None.
        """
        self._acc_completion_poller = poller

    def update_acc_completion_alerts(self, alerts):
        """Queue new completion alerts for the next notes overlay refresh.

        Parameters: self - notes controller; alerts - pending alerts keyed by note id.
        Returns: None.
        """
        return review_module().acc_update(self, alerts)

    def handle(self, event, shift_down, ctrl_down=False, alt_down=False,
               meta_down=False, left_alt_down=None, left_ctrl_down=None,
               right_ctrl_down=False, caps_lock=False, forwarded_down=None,
               forward=None):
        """Route binding-picker keys and delegate all other events normally.

        Parameters: self - notes controller; event - evdev event; shift_down - held shifts; ctrl_down - Ctrl state; alt_down - Alt state; meta_down - Super state; left_alt_down - left Alt state; left_ctrl_down - left Ctrl state; right_ctrl_down - right Ctrl state; caps_lock - Caps Lock state; forwarded_down - forwarded keys; forward - forwarding callback.
        Returns: the input routing decision.
        """
        result = review_module().acc_route(
            self, _api, event, bool(shift_down), bool(ctrl_down), bool(alt_down), bool(meta_down)
        )
        if result is not None:
            return result
        return super().handle(event, shift_down, ctrl_down=ctrl_down, alt_down=alt_down,
                              meta_down=meta_down, left_alt_down=left_alt_down,
                              left_ctrl_down=left_ctrl_down, right_ctrl_down=right_ctrl_down,
                              caps_lock=caps_lock, forwarded_down=forwarded_down, forward=forward)

    def drain_agent_monitor_refresh(self):
        """Apply completion-alert updates on the event loop before normal refreshes.

        Parameters: self - notes controller.
        Returns: None.
        """
        review_module().acc_drain(self, replace)
        super().drain_agent_monitor_refresh()

    def _render_note_row(self, index, *, is_history):
        """Show a bound session and highlight its confirmed completion.

        Parameters: self - notes controller; index - unified note index; is_history - whether a history list is shown.
        Returns: rendered note row with session label and binding or alert background.
        """
        from ..overlay.notes_display import DEADLINE_BG_ROW_MARKER

        row = super()._render_note_row(index, is_history=is_history)
        return review_module().acc_row(self, index, is_history, row, DEADLINE_BG_ROW_MARKER, time.monotonic)

    def _navigation_order(self) -> list[int] | None:
        """Visit notes with completion alerts first, matching the drawn order.

        Parameters: self - notes controller.
        Returns: the rows in order, or None for top to bottom.
        """
        return review_module().acc_order(self)

    def _render_active_view(self):
        """Place alerting notes above the active list while preserving their indices.

        Parameters: self - notes controller.
        Returns: rendered active view with pending alerts at its top.
        """
        from ..overlay.notes_display import DEADLINE_BG_ROW_MARKER

        return review_module().acc_promote(self, super()._render_active_view(), DEADLINE_BG_ROW_MARKER)

    def _render_text_for_mode(self, mode):
        """Restore the picker after closing the shared F1 help screen.

        Parameters: self - notes controller; mode - requested overlay mode.
        Returns: rendered overlay text.
        """
        if mode == "acc_session_binding":
            return self._render_acc_binding_picker()
        return super()._render_text_for_mode(mode)

    def _open_acc_binding_picker(self):
        """Open a picker and request the ACC session list on a worker.

        Parameters: self - notes controller.
        Returns: a swallowed input decision.
        """
        return review_module().acc_open(self, _api)

    def _load_acc_binding_candidates(self, pending):
        """Read ACC data on a worker and repaint the still-open picker.

        Parameters: self - notes controller; pending - identity of the open picker.
        Returns: None.
        """
        return review_module().acc_load(self, _api, pending)

    def _render_acc_binding_picker(self):
        """Render the selected note's ACC session picker.

        Parameters: self - notes controller.
        Returns: picker text with choices and controls.
        """
        from ..overlay import notes_display

        return review_module().acc_picker(self._acc_binding_picker, notes_display)

    def _handle_acc_binding_key(self, event):
        """Navigate, cancel, or asynchronously save the chosen session.

        Parameters: self - notes controller; event - pressed key event.
        Returns: a swallowed input decision.
        """
        return review_module().acc_key(self, ecodes, event)

    def _save_acc_binding(self, pending, chosen, generation):
        """Persist the chosen association off the grabbed input thread.

        Parameters: self - notes controller; pending - selected note and store; chosen - selected ACC session; generation - latest-selection sequence.
        Returns: None.
        """
        with self._acc_binding_save_lock:
            return review_module().acc_save(self, pending, chosen, generation)
