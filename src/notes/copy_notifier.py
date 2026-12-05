"""Transient corner toast confirming a note's text was copied to the clipboard.

Opened with ``Ctrl+C`` while browsing the § notes menu, this notifier shows a
short top-center toast so the user gets clear feedback that the selected task's
full description landed on the system clipboard. It reuses the same
:class:`OverlayController.present_corner_toast` corner path the workflow
notifier uses, so the confirmation renders in its own overlay window and never
interferes with the centred notes list.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from ..base_component import BaseComponent

if TYPE_CHECKING:
    from ..overlay.overlay_protocol import OverlayController

CORNER = "top-center"
# Screen-centre placement used for the project-export confirmation: that action
# is deliberate and infrequent, so the summary is shown where the user is
# already looking instead of in the periphery like the per-note toasts.
CENTER = "center"
# Purple that stands out clearly at the top-center position so the copy
# confirmation reads as its own notes-family toast; the failure variant turns red.
COPY_RGB = (139, 92, 213)
# Green that reads as its own confirmation toast for a successful note duplicate;
# shares the corner path and styling with the copy toast.
DUPLICATE_RGB = (34, 160, 94)
# Teal that reads as its own confirmation toast for a whole-project clipboard
# export; distinct from the single-note purple so the user can tell the two
# copy actions apart. Shares the corner path and styling with the copy toast.
EXPORT_RGB = (20, 132, 150)
FAIL_RGB = (190, 60, 60)
DEFAULT_HIDE_SECONDS = 3.0
# Soft wrap width for copy toasts so long single-line task descriptions stay
# inside the primary-monitor corner cap like the other corner toasts.
COPY_NOTIFICATION_MAX_LINE_CHARS = 48
# Similarity at or above which the live duplicate preview escalates its header
# to a near-duplicate warning. Mirrors
# :data:`src.notes.duplicate_detection.DEFAULT_THRESHOLD` but is kept local so
# this presentation module stays free of a store-side import.
SIMILAR_DUPLICATE_THRESHOLD = 0.82
# Similarity rows carry a score prefix, so they wrap a little wider than the
# plain copy toast to keep each match readable on one line.
SIMILAR_NOTE_MAX_LINE_CHARS = 52


def _css_color(rgb: tuple[int, int, int]) -> str:
    """Return an opaque-enough CSS rgba string for the overlay background."""
    return f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.94)"


def wrap_copy_notification_text(
    note_text: str,
    *,
    max_line_chars: int = COPY_NOTIFICATION_MAX_LINE_CHARS,
) -> str:
    """Wrap a copied note onto short lines for the corner toast.

    Long single-line task descriptions are broken at word boundaries so the
    confirmation toast stays compact and inside the primary-monitor corner cap.

    Args:
        note_text: Raw note body (the copied task description).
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


def format_copy_notification_body(
    note_text: str,
    *,
    success: bool = True,
) -> str:
    """Return the copy-confirmation toast body.

    A header line states whether the copy succeeded; below it sits the
    word-wrapped task description that was copied (or attempted).

    Args:
        note_text: The copied note body.
        success: Whether the clipboard write succeeded.

    Returns:
        A two-part body: header plus wrapped note text.
    """
    header = "📋 Copied to clipboard" if success else "⚠ Copy failed"
    return f"{header}\n{wrap_copy_notification_text(note_text)}"


def format_duplicate_notification_body(note_text: str) -> str:
    """Return the duplicate-confirmation toast body.

    A green header announces the duplication succeeded; below it sits the
    word-wrapped task description that was cloned, mirroring the copy toast.

    Args:
        note_text: The cloned note body.

    Returns:
        A two-part body: header plus wrapped note text.
    """
    return f"✅ Duplicated note\n{wrap_copy_notification_text(note_text)}"


def format_similar_notes_body(
    matches: Sequence[Any],
    *,
    duplicate_threshold: float = SIMILAR_DUPLICATE_THRESHOLD,
    max_line_chars: int = SIMILAR_NOTE_MAX_LINE_CHARS,
) -> str:
    """Return the "closest existing notes" block body.

    This renders the ranked result of a similarity scan (see
    :meth:`src.notes.notes_store.NotesStore.rank_similar_notes`) as one
    ``score  text`` row per match, most similar first, so a 1.00 row makes an
    exact re-add obvious. The header escalates to a duplicate warning when the
    top match reaches ``duplicate_threshold``. The live duplicate preview under
    the compose editor is the only consumer; there is no post-save toast.

    Args:
        matches: Ranked ``NoteDuplicate``-like results (``note.text``,
            ``collection``, ``score``), most similar first. May be empty.
        duplicate_threshold: Top score at or above which the header warns about
            a near-duplicate instead of listing neutral "closest" matches.
        max_line_chars: Soft cap per rendered match line.

    Returns:
        The rendered block, or ``""`` when there is nothing similar to report
        (the caller then shows nothing at all).
    """
    if not matches:
        return ""
    top_score = max(float(match.score) for match in matches)
    if top_score >= duplicate_threshold:
        header = "⚠ Near-duplicate note already exists"
    else:
        header = "🔎 Closest existing notes"
    lines = [header]
    for match in matches:
        text = (getattr(match.note, "text", "") or "").strip().replace("\n", " ")
        # Reserve room for the fixed-width "0.00  " score prefix so the score
        # column stays aligned and the row still fits the corner cap.
        budget = max(max_line_chars - 6, 8)
        if len(text) > budget:
            text = text[: budget - 1] + "…"
        lines.append(f"{float(match.score):.2f}  {text or '(empty)'}")
    return "\n".join(lines)


def format_status_breakdown(status_counts: Sequence[tuple[str, int]] | None) -> str:
    """Return a one-line ``5 Todo · 2 In Progress`` status breakdown.

    Args:
        status_counts: Ordered ``(label, count)`` pairs as produced by
            :func:`notes.project_export.count_project_notes_by_status`; may be
            ``None`` or empty when no breakdown is available.

    Returns:
        The joined breakdown, or an empty string when there is nothing to show
        (so callers can omit the line entirely).
    """
    if not status_counts:
        return ""
    parts = [
        f"{count} {label}"
        for label, count in status_counts
        if count > 0 and str(label).strip()
    ]
    return " · ".join(parts)


def estimate_export_tokens(character_count: int) -> int:
    """Return a rough token estimate for a clipboard export body.

    Uses a simple ~4 characters-per-token heuristic so the confirmation toast
    can show size without a model tokenizer. Never returns less than 1 when
    any characters were copied.

    Args:
        character_count: Length of the exported document in Unicode characters.

    Returns:
        Estimated token count (0 when the export was empty).
    """
    chars = max(0, int(character_count))
    if chars <= 0:
        return 0
    return max(1, (chars + 3) // 4)


def format_project_export_body(
    project_name: str,
    note_count: int,
    *,
    success: bool = True,
    status_counts: Sequence[tuple[str, int]] | None = None,
    character_count: int | None = None,
    compressed: bool = False,
) -> str:
    """Return the project-export confirmation toast body.

    Unlike the single-note copy toast, this summarizes the export by project
    name and note count rather than echoing the (potentially long) exported
    document, so the confirmation stays compact when centred on screen. When
    per-status counts are supplied they are appended as a third line so the
    user can see the Todo/In Progress/Done split at a glance. When the
    clipboard document length is known, a fourth line reports characters and
    an approximate token count.

    Args:
        project_name: Display name of the exported project.
        note_count: How many notes the export contained (source notes, not
            output bullets).
        success: Whether the clipboard write succeeded; drives the header.
        status_counts: Optional ordered ``(label, count)`` pairs to break the
            total down per status list.
        character_count: Optional length of the document written to the
            clipboard; when set, size/tokens are shown on the toast.
        compressed: When True, label the toast as a compressed features list
            rather than a raw project history dump.

    Returns:
        A multi-line body: header, project/count summary, optional status
        breakdown, and optional character/token size line.
    """
    name = (project_name or "").strip() or "(unnamed project)"
    if not success:
        return f"⚠ Export failed\n{wrap_copy_notification_text(name)}"
    noun = "note" if note_count == 1 else "notes"
    summary = f"{name} — {note_count} {noun}"
    header = (
        "📋 Features list copied to clipboard"
        if compressed
        else "📋 Project history copied to clipboard"
    )
    lines = [
        header,
        wrap_copy_notification_text(summary),
    ]
    breakdown = format_status_breakdown(status_counts)
    if breakdown:
        lines.append(wrap_copy_notification_text(breakdown))
    if character_count is not None and int(character_count) >= 0:
        chars = int(character_count)
        tokens = estimate_export_tokens(chars)
        char_word = "character" if chars == 1 else "characters"
        token_word = "token" if tokens == 1 else "tokens"
        lines.append(
            wrap_copy_notification_text(
                f"{chars} {char_word} · ~{tokens} {token_word}"
            )
        )
    return "\n".join(lines)


class NotesCopyNotifier(BaseComponent):
    """Show a brief blue corner toast after copying a note to the clipboard."""

    def __init__(
        self,
        overlay: OverlayController,
        *,
        hide_seconds: float = DEFAULT_HIDE_SECONDS,
        logger=None,
    ):
        """Initialize a dedicated corner overlay presenter for clipboard copies.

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

    def show_duplicate(self, note_text: str) -> None:
        """Present a corner toast confirming a note was duplicated.

        Args:
            note_text: The cloned task description shown in the toast body.
        """
        body = format_duplicate_notification_body(note_text)
        self._present(body, DUPLICATE_RGB, event="duplicate", success=True)

    def show_copy(self, note_text: str, *, success: bool = True) -> None:
        """Present a corner toast confirming the clipboard copy.

        Args:
            note_text: The task description that was (attempted to be) copied.
            success: Whether the clipboard write succeeded; drives the color and
                header text so a failed copy is clearly distinguishable.
        """
        body = format_copy_notification_body(note_text, success=success)
        rgb = COPY_RGB if success else FAIL_RGB
        self._present(body, rgb, event="copy", success=success)

    def show_project_export(
        self,
        project_name: str,
        note_count: int,
        *,
        success: bool = True,
        status_counts: Sequence[tuple[str, int]] | None = None,
        character_count: int | None = None,
        compressed: bool = False,
        hide_seconds: float | None = None,
    ) -> None:
        """Present a centred toast confirming a project's notes were exported.

        Shown at screen centre rather than the corner used by the per-note
        toasts, because exporting a whole project is a deliberate action whose
        summary the user is waiting for. When ``character_count`` is set the
        toast reports document size and an approximate token count.

        Args:
            project_name: Display name of the exported project.
            note_count: How many tagged notes the export contained.
            success: Whether the clipboard write succeeded; drives the color and
                header so a failed export is clearly distinguishable.
            status_counts: Optional ordered ``(label, count)`` pairs rendered as
                a per-status breakdown line.
            character_count: Optional clipboard document length for the size
                line (characters and ~tokens).
            compressed: When True, label as a compressed features list.
            hide_seconds: Optional toast duration override; defaults to a
                slightly longer hold than per-note copies so size text is readable.
        """
        body = format_project_export_body(
            project_name,
            note_count,
            success=success,
            status_counts=status_counts,
            character_count=character_count,
            compressed=compressed,
        )
        rgb = EXPORT_RGB if success else FAIL_RGB
        previous_hide = self.hide_seconds
        if hide_seconds is not None:
            self.hide_seconds = max(float(hide_seconds), 0.5)
        elif success:
            # Project exports are infrequent; keep the size line readable.
            self.hide_seconds = max(previous_hide, 5.0)
        try:
            self._present(
                body, rgb, event="project_export", success=success, position=CENTER
            )
        finally:
            self.hide_seconds = previous_hide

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
        success: bool,
        position: str = CORNER,
    ) -> None:
        """Render one transient toast at ``position``.

        Args:
            body: Rendered toast text.
            rgb: Background color for this toast variant.
            event: Log label for the presenting action.
            success: Whether the underlying clipboard action succeeded.
            position: Overlay placement; defaults to the shared corner and is
                overridden to ``CENTER`` for the project-export summary.
        """
        self._cancel_hide_timer()
        self.overlay.hide()
        color = _css_color(rgb)
        present_corner = getattr(self.overlay, "present_corner_toast", None)
        if present_corner is not None:
            present_corner(body, corner=position, color=color)
        else:
            self.overlay.set_color(color)
            self.overlay.set_position(position)
            self.overlay.update(body)
        self._schedule_hide()
        self.logger.info(
            "copy_notifier.py:present",
            event=event,
            success=success,
            corner=position,
            rgb=rgb,
        )

    def _schedule_hide(self) -> None:
        """Auto-hide the toast after the configured duration."""
        timer = threading.Timer(self.hide_seconds, self._auto_hide)
        timer.daemon = True
        # Start the timer while still holding the lock so a concurrent
        # ``wait_for_dismiss`` (also lock-guarded) can never observe the
        # timer before it has actually been started.
        with self._timer_lock:
            self._hide_timer = timer
            timer.start()

    def _auto_hide(self) -> None:
        """Hide the overlay when the toast timer fires."""
        self.overlay.hide()
        self.logger.info("copy_notifier.py:auto_hide", corner=CORNER)

    def _cancel_hide_timer(self) -> None:
        """Cancel a pending auto-hide timer, if any."""
        with self._timer_lock:
            timer = self._hide_timer
            self._hide_timer = None
        if timer is not None:
            timer.cancel()
