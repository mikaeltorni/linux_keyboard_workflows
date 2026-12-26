"""Park a live § notes session and restore it on the next open (Ctrl+Esc).

Ctrl+Esc "parks" whatever is on screen — the browse list, any submenu, a time
editor, a picker, or a half-typed note in compose — instead of closing the
session normally. The parked screen is kept in memory and the overlay goes
away, so the user can type somewhere else and come back later: the next
``§ + ↑/↓/Home`` or ``§ + wheel`` reopens on exactly that screen with the same
mode, cursor, buffers, and submenu selections. Quitting normally with Esc after
that consumes nothing extra, so the following open is a plain fresh list again.

The snapshot is taken generically from the controller's own attributes rather
than from a hand-maintained field list, because the notes controller owns ~40
modes and several hundred state attributes: an explicit list would silently rot
every time a new submenu is added. Three kinds of attributes are deliberately
*not* captured:

    - Collaborators and infrastructure (stores, overlays, services, locks,
      background runners). They are shared objects that must never be rolled
      back to an older value.
    - Transient popup/hold state (``_pending_*`` confirmations, key-hold
      latches, in-flight background progress). A confirmation dialog that is
      no longer on screen must not silently keep owning the keyboard, so these
      stay cleared by the normal session teardown.
    - Derived caches, which are cheaper to recompute than to keep coherent.

Text editors (:class:`~src.hotkey.line_editor.LineEditor` and its multi-line
subclass) are mutable objects reused across sessions, so their ``buffer`` and
``cursor`` are captured by value and written back on restore.

Components:
    - SessionSnapshot: one captured § session (attributes + editor buffers).
    - capture_session: build a snapshot from a live controller.
    - restore_session: write a snapshot back onto the same controller.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .line_editor import LineEditor
from .screen import Screen

# Controller properties kept in its native screen, which is reused like an editor.
_SCREEN_FIELDS = ("cursor", "revealed", "paginated", "_shift_select_anchor")

# Injected collaborators and long-lived helpers. Restoring these would hand the
# controller a stale store/overlay/service reference.
_SKIP_NAMES: frozenset[str] = frozenset(
    {
        "logger",
        "store",
        "translator",
        "overlay",
        "in_progress_store",
        "blocked_store",
        "scheduled_store",
        "history_store",
        "done_store",
        "focus_probe",
        "daily_overlay",
        "confirm_overlay",
        "workflow_notifier",
        "clipboard_manager",
        "copy_notifier",
        "job_coordinator",
        "image_manager",
        "agent_launcher",
        "model_catalog_preferences",
        "projects_root",
        "active",
        "_external_editor",
        "_chat_capturer",
        "_notes_backup",
        "_reset_schedule",
        "_session_cleanup",
        "_dupecheck_interval",
        "_dupecheck_initial_delay",
        "_max_visible_rows",
        # Transient popups, hold latches and hand-off flags: the screen they
        # belonged to is gone, so they must not survive the park.
        "_chain_pick",
        "_confirm_popup_generation",
        "_daily_box_shown",
        "_external_edit_in_progress",
        "_external_edit_suspended_browse",
        "_goal_accept_enter_held",
        "_sweep_code",
        "_todo_handoff_timer",
        "_sweep_batch_open",
        "_suspending",
        "_suspended_session",
    }
)

# Attribute name shapes that are always infrastructure, transient, or derived.
_SKIP_PREFIXES: tuple[str, ...] = ("_pending_", "_browse_move_")
_SKIP_SUFFIXES: tuple[str, ...] = (
    "_lock",
    "_runner",
    "_service",
    "_ticker_stop",
    "_thread",
    "_running",
    "_progress",
    "_pending",
    "_cache",
    "_factory",
    "_writer",
    "_capturer",
    "_link",
)


def _is_skipped(name: str) -> bool:
    """Return whether an attribute must be left out of a session snapshot.

    Args:
        name: Attribute name on the notes controller.

    Returns:
        True when the attribute is a collaborator, transient popup/hold state,
        a background-work flag, or a derived cache.
    """
    if name in _SKIP_NAMES:
        return True
    if name.startswith(_SKIP_PREFIXES):
        return True
    return name.endswith(_SKIP_SUFFIXES)


def _copy_value(value: Any) -> Any:
    """Return a snapshot-safe copy of one captured attribute value.

    Containers are copied one level deep so the session teardown that follows
    the capture cannot empty the snapshot in place; the elements themselves are
    shared by reference (notes and dataclasses are treated as immutable here).

    Args:
        value: The live attribute value.

    Returns:
        A copy for containers, or the original value for everything else.
    """
    if isinstance(value, dict):
        return {key: _copy_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return list(value)
    if isinstance(value, set):
        return set(value)
    return value


@dataclass(frozen=True)
class SessionSnapshot:
    """One parked § session: the screen to return to and the state behind it.

    Attributes:
        mode: The controller mode string that was on screen when parked.
        attributes: Captured controller attributes, by name.
        editors: Captured text editors as ``name -> (buffer, cursor)``.
    """

    mode: str
    attributes: dict[str, Any] = field(default_factory=dict)
    editors: dict[str, tuple[str, int]] = field(default_factory=dict)


def capture_session(controller: Any) -> SessionSnapshot:
    """Capture the controller's current screen and UI state.

    Args:
        controller: The live ``NotesModeController``.

    Returns:
        A snapshot that :func:`restore_session` can replay onto the same
        controller after it has been torn down.
    """
    attributes: dict[str, Any] = {}
    editors: dict[str, tuple[str, int]] = {}
    for name, value in vars(controller).items():
        if _is_skipped(name):
            continue
        if isinstance(value, LineEditor):
            editors[name] = (value.buffer, value.cursor)
            continue
        if isinstance(value, Screen):
            attributes.update({key: getattr(controller, key) for key in _SCREEN_FIELDS})
            continue
        if callable(value):
            continue
        attributes[name] = _copy_value(value)
    return SessionSnapshot(
        mode=getattr(controller, "mode", "view"),
        attributes=attributes,
        editors=editors,
    )


def restore_session(controller: Any, snapshot: SessionSnapshot) -> None:
    """Write a parked session back onto the controller.

    Only attributes that already exist on the controller are restored, so a
    snapshot taken before an upgrade can never inject unknown fields.

    Args:
        controller: The ``NotesModeController`` to restore into.
        snapshot: The snapshot produced by :func:`capture_session`.
    """
    for name, value in snapshot.attributes.items():
        if not hasattr(controller, name):
            continue
        setattr(controller, name, value)
    for name, (buffer, cursor) in snapshot.editors.items():
        editor = getattr(controller, name, None)
        if not isinstance(editor, LineEditor):
            continue
        editor.reset(buffer)
        editor.cursor = max(0, min(cursor, len(editor.buffer)))
