"""Transient top-center overlays for todo workflow status changes."""

from __future__ import annotations

import os
import threading
from datetime import datetime
from typing import TYPE_CHECKING, Mapping

from ..base_component import BaseComponent
from ..command_usage_store import format_relative_age
from ..overlay.notes_display import format_completion_text
from .agent_title import sanitize_agent_title

if TYPE_CHECKING:
    from ..overlay.overlay_protocol import OverlayController
    from .notes_store import NoteEntry, NotesStore, ProjectCompletion

CORNER = "top-center"
# Darkened amber so white overlay text stays readable (matches the
# TODO_QUICK_OVERLAY_COLOR fix in hotkey/notes_mode.py; bright (234, 179, 8)
# yellow washed out light text).
IN_PROGRESS_RGB = (150, 82, 12)
DONE_RGB = (34, 197, 94)
DEFAULT_HIDE_SECONDS = 4.0
# Green done toasts are intentionally brief so completion feedback does not
# distract from the user's active work.
DONE_HIDE_SECONDS = 5.0
# Soft wrap width for corner toasts so long single-line todos match the green
# done toast layout and stay inside the primary-monitor corner cap.
CORNER_NOTIFICATION_MAX_LINE_CHARS = 48


def _css_color(rgb: tuple[int, int, int]) -> str:
    """Return an opaque-enough CSS rgba string for the overlay background."""
    return f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.94)"


def wrap_corner_notification_text(
    note_text: str,
    *,
    max_line_chars: int = CORNER_NOTIFICATION_MAX_LINE_CHARS,
) -> str:
    """Wrap note text onto short lines for primary-monitor corner toasts.

    Long single-line todos are broken at word boundaries so yellow in-progress
    toasts use the same compact multi-line layout as green done toasts (note
    line plus an optional progress-gauge line).

    Args:
        note_text: Raw note body.
        max_line_chars: Soft character cap per wrapped line.

    Returns:
        Trimmed text, word-wrapped when needed, or ``(empty)`` when blank.
    """
    normalized = (note_text or "").strip()
    if not normalized:
        return "(empty)"
    words = normalized.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) <= max_line_chars:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return "\n".join(lines)


def format_in_progress_notification_body(note_text: str) -> str:
    """Return the yellow in-progress toast body for one note.

    Args:
        note_text: The promoted note's stored text.

    Returns:
        Word-wrapped note text, or ``(empty)`` when the buffer is blank.
    """
    return wrap_corner_notification_text(note_text)


def _format_stamp(value: str | None, *, with_date: bool = True) -> str | None:
    """Render a stored ISO timestamp as ``YYYY-MM-DD HH:MM`` (or ``HH:MM``).

    Args:
        value: Persisted timezone-aware ISO string, or ``None``.
        with_date: When False only the clock part is returned (used for an
            event's end, which shares its start's date in the common case).

    Returns:
        The formatted stamp, or ``None`` when ``value`` is missing or unparsable.
    """
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    return parsed.strftime("%Y-%m-%d %H:%M" if with_date else "%H:%M")


def _relative_age(value: str | None, now: datetime | None = None) -> str | None:
    """Return a compact ``3d``-style age for a stored ISO timestamp."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    reference = (now or datetime.now().astimezone()).astimezone()
    return format_relative_age((reference - parsed).total_seconds())


def _done_detail_lines(
    entry: NoteEntry,
    completion: ProjectCompletion | None,
    tag_names: Mapping[str, str] | None,
    now: datetime | None,
) -> list[str]:
    """Build the labeled metadata lines shown under the done toast headline.

    Every populated field on the note is reported, one labeled ``key: value``
    run per aspect; empty fields are skipped so a bare todo still yields a
    compact toast.

    Args:
        entry: The note that was just marked done.
        completion: Post-move project completion stats, or ``None``.
        tag_names: Tag id → display name map for resolving ``entry.tags``.
        now: Reference instant for relative ages (injectable for tests).

    Returns:
        Unwrapped detail lines in display order.
    """
    details: list[str] = []
    if completion is not None:
        details.append(f"project: {completion.name}")
        details.append(
            format_completion_text(completion.percent, completion.done, completion.total)
        )
    elif entry.project:
        details.append(f"project: {entry.project}")
    if entry.priority:
        details.append(f"priority: {entry.priority}")
    if entry.tags:
        names = [(tag_names or {}).get(tag, tag) for tag in entry.tags]
        details.append(f"tags: {', '.join(names)}")

    agent_bits = [
        bit
        for bit in (entry.agent_harness, entry.agent_model, entry.agent_effort)
        if bit
    ]
    if entry.night_mode:
        agent_bits.append("night")
    if agent_bits:
        details.append(f"agent: {' · '.join(agent_bits)}")
    if entry.agent_worktree:
        details.append(f"worktree: {os.path.basename(entry.agent_worktree.rstrip('/'))}")

    deadline = _format_stamp(entry.deadline)
    if deadline:
        details.append(f"deadline: {deadline}")
    event_start = _format_stamp(entry.event_date)
    if event_start:
        event_end = _format_stamp(entry.event_end, with_date=False)
        details.append(f"event: {event_start}{f' → {event_end}' if event_end else ''}")
    if entry.notify_before:
        details.append(f"notify before: {entry.notify_before}")
    if not entry.notify:
        details.append("notify: off")
    if entry.schedule_duration:
        started = _format_stamp(entry.schedule_started_at)
        details.append(
            f"schedule: {entry.schedule_duration}"
            + (f" (started {started})" if started else "")
        )
    if entry.blocked_on:
        details.append(f"blocked on: {entry.blocked_on}")

    flags = []
    if entry.daily:
        flags.append("daily")
    if entry.pinned:
        flags.append("pinned")
    if entry.original_text:
        flags.append("AI-rewritten")
    if flags:
        details.append(" · ".join(flags))
    if entry.images:
        details.append(f"images: {len(entry.images)}")

    created = _relative_age(entry.created_at, now)
    edited = _relative_age(entry.edited_at, now)
    if created:
        details.append(
            f"created: {created} ago" + (f" · edited: {edited} ago" if edited else "")
        )
    details.append(f"id: {entry.id}")
    return details


def format_done_notification_body(
    entry: NoteEntry,
    completion: ProjectCompletion | None = None,
    *,
    tag_names: Mapping[str, str] | None = None,
    now: datetime | None = None,
) -> str:
    """Return the green done toast body: AI title headline plus all note data.

    The headline is the note's AI-compressed description — the ACC-generated
    agent window title persisted on ``agent_task``, sanitized by
    :func:`~src.notes.agent_title.sanitize_agent_title` exactly as the notes
    browse rows show it. When an AI title exists, the long human-written todo
    is omitted so it is not repeated in the toast. One labeled line per
    populated metadata field follows (project gauge, priority, tags, agent
    config, deadline/event, schedule, flags, images, ages, id). Notes without
    an ``agent_task`` fall back to the wrapped note text as headline.

    Args:
        entry: The note that was just marked done.
        completion: Post-move project completion stats, or ``None`` when the
            note has no project tag or the project has no completion row.
        tag_names: Tag id → display name map used to render ``entry.tags``.
        now: Reference instant for relative ages (injectable for tests).

    Returns:
        A multi-line, soft-wrapped toast body.
    """
    title = sanitize_agent_title(entry.agent_task) if entry.agent_task else ""
    lines: list[str] = []
    if title:
        lines.append(wrap_corner_notification_text(title))
    else:
        lines.append(wrap_corner_notification_text(entry.text))
    lines.extend(
        wrap_corner_notification_text(detail)
        for detail in _done_detail_lines(entry, completion, tag_names, now)
    )
    return "\n".join(lines)


class WorkflowNotifier(BaseComponent):
    """Show brief yellow/green corner toasts for in-progress and done moves."""

    def __init__(
        self,
        overlay: OverlayController,
        *,
        hide_seconds: float = DEFAULT_HIDE_SECONDS,
        logger=None,
    ):
        """Initialize a dedicated corner overlay presenter.

        Args:
            overlay: Isolated overlay controller (its own GTK helper process).
            hide_seconds: Seconds before an shown toast auto-hides.
            logger: Shared debug logger for entry logs.
        """
        self.overlay = overlay
        self.hide_seconds = max(float(hide_seconds), 0.5)
        self._hide_timer: threading.Timer | None = None
        self._timer_lock = threading.Lock()
        super().__init__(logger)

    def show_in_progress(self, entry: NoteEntry) -> None:
        """Present a yellow top-center toast for a todo promoted to in progress.

        Args:
            entry: The note after it landed in ``in_progress_notes``.
        """
        body = format_in_progress_notification_body(entry.text)
        self._present(body, IN_PROGRESS_RGB, event="in_progress", note_id=entry.id)

    def show_done(self, entry: NoteEntry, store: NotesStore) -> None:
        """Present a green top-center toast for a note moved into ``done_notes``.

        Args:
            entry: The note that was just marked done.
            store: Notes store used to read post-move project completion stats.
        """
        completion = None
        if entry.project:
            completion = store.project_completion().get(entry.project)
        tag_names: dict[str, str] = {}
        if entry.tags:
            try:
                tag_names = {tag.id: tag.name for tag in store.read_tags()}
            except Exception as error:  # pragma: no cover - storage boundary
                self.logger.warn("workflow_notifier.py:show_done_tags", error=str(error))
        body = format_done_notification_body(
            entry, completion, tag_names=tag_names
        )
        self._present(
            body,
            DONE_RGB,
            event="done",
            note_id=entry.id,
            hide_seconds=DONE_HIDE_SECONDS,
        )

    def stop(self) -> None:
        """Cancel any pending auto-hide timer and shut down the overlay."""
        self._cancel_hide_timer()
        self.overlay.hide()
        shutdown = getattr(self.overlay, "shutdown", None)
        if shutdown is not None:
            shutdown()

    def wait_for_dismiss(self, timeout: float | None = None) -> None:
        """Block until the current toast auto-hides or ``timeout`` elapses.

        Args:
            timeout: Optional upper bound in seconds; defaults to hide duration
                plus a short grace period.
        """
        wait = timeout if timeout is not None else self.hide_seconds + 0.5
        timer = None
        with self._timer_lock:
            timer = self._hide_timer
        if timer is not None:
            timer.join(timeout=wait)

    def _present(
        self,
        body: str,
        rgb: tuple[int, int, int],
        *,
        event: str,
        note_id: str,
        hide_seconds: float | None = None,
    ) -> None:
        """Render one transient toast at the configured corner.

        Args:
            body: Toast text, possibly multi-line.
            rgb: Background color channels.
            event: Log tag for the workflow transition being announced.
            note_id: Stable id of the note the toast describes.
            hide_seconds: Override for this toast's auto-hide delay; ``None``
                uses the notifier's configured duration.
        """
        self._cancel_hide_timer()
        self.overlay.hide()
        color = _css_color(rgb)
        present_corner = getattr(self.overlay, "present_corner_toast", None)
        if present_corner is not None:
            present_corner(body, corner=CORNER, color=color)
        else:
            self.overlay.set_color(color)
            self.overlay.set_position(CORNER)
            self.overlay.update(body)
        self._schedule_hide(hide_seconds)
        self.logger.info(
            "workflow_notifier.py:present",
            event=event,
            note_id=note_id,
            corner=CORNER,
            rgb=rgb,
            hide_seconds=hide_seconds if hide_seconds is not None else self.hide_seconds,
            lines=len(body.splitlines()),
        )

    def present_corner_toast(
        self, text: str, *, corner: str = CORNER, color: str | None = None
    ) -> None:
        """Show a one-off corner toast (e.g. an effort change confirmation).

        Thin wrapper over the overlay's ``present_corner_toast`` that also arms
        the same auto-hide timer the workflow toasts use, so a transient
        confirmation disappears on its own. The shared store-consumer notifiers
        (workflow status, copy) call this through the overlay's corner path;
        exposing it here lets the notes overlay confirm actions such as a
        reasoning-effort nudge without coupling to the overlay controller type.

        Args:
            text: Toast body, possibly multi-line.
            corner: Primary-monitor corner placement (defaults to ``CORNER``).
            color: Optional CSS background color for the toast.
        """
        present_corner = getattr(self.overlay, "present_corner_toast", None)
        if present_corner is None:
            return
        self._cancel_hide_timer()
        self.overlay.hide()
        try:
            present_corner(text, corner=corner, color=color)
        except Exception as error:  # pragma: no cover - defensive overlay boundary
            self.logger.warn("workflow_notifier.py:present_corner_toast", error=str(error))
            return
        self._schedule_hide()
        self.logger.info(
            "workflow_notifier.py:present_corner_toast",
            corner=corner,
            color=color,
        )

    def _schedule_hide(self, hide_seconds: float | None = None) -> None:
        """Auto-hide the toast after the configured (or overridden) duration.

        Args:
            hide_seconds: Per-toast delay override (the long green done-toast
                window); ``None`` falls back to ``self.hide_seconds``.
        """
        delay = self.hide_seconds if hide_seconds is None else max(float(hide_seconds), 0.5)
        timer = threading.Timer(delay, self._auto_hide)
        timer.daemon = True
        with self._timer_lock:
            self._hide_timer = timer
        timer.start()

    def _auto_hide(self) -> None:
        """Hide the overlay when the toast timer fires."""
        self.overlay.hide()
        self.logger.info("workflow_notifier.py:auto_hide", corner=CORNER)

    def _cancel_hide_timer(self) -> None:
        """Cancel a pending auto-hide timer, if any."""
        with self._timer_lock:
            timer = self._hide_timer
            self._hide_timer = None
        if timer is not None:
            timer.cancel()
