"""Operator-armed idle-agent auto-shutdown for the notes overlay.

Alt+S in the active list arms a system shutdown that fires once the running
agent fleet goes quiet; the pinned top-of-menu banner renders the live
countdown. :class:`NotesShutdownMixin` owns that toggle, its refusal warning,
the countdown formatter, and the banner builder. It is mixed into
:class:`~src.hotkey.notes_mode.NotesModeController`, which supplies the
controller state it reads (``_auto_shutdown``, ``_pending_reset_warning``) and
the rendering helpers it calls.
"""

from __future__ import annotations

from .notes_mode_constants import RouteDecision
from ..agent_monitor.auto_shutdown import (
    AutoShutdownController,
    REASON_NO_AGENTS,
    ShutdownSnapshot,
)


class NotesShutdownMixin:
    """Arm, warn about, and render the idle-agent auto-shutdown countdown."""

    def set_auto_shutdown_controller(
        self, controller: AutoShutdownController | None
    ) -> None:
        """Register the operator-armed idle-agent shutdown controller.

        When set, Alt+S in the active list toggles the shutdown and the pinned
        top-of-menu countdown banner is rendered from the controller's snapshot.
        """
        self._auto_shutdown = controller

    def _toggle_auto_shutdown(self) -> RouteDecision:
        """Arm or disarm the idle-agent auto-shutdown from the active list.

        Pressing Alt+S arms a system shutdown that fires once every running
        agent tmux session has printed no new output for the controller's idle
        window; a big countdown banner is then pinned at the top of the notes
        menu. Pressing Alt+S again disarms it. Arming is refused when no agent is
        running — the operator is told to start one first, matching the "never
        with zero agents" rule — so the machine can never power off on an empty
        desktop.
        """
        controller = self._auto_shutdown
        if controller is None:
            return False, None, None
        outcome = controller.toggle()
        if not outcome.ok and outcome.reason == REASON_NO_AGENTS:
            self.logger.info("notes_mode.py:auto_shutdown_arm_refused_no_agents")
            return self._warn_shutdown(
                "⚠ start an agent first — auto-shutdown needs a running agent to arm"
            )
        self.logger.info(
            "notes_mode.py:auto_shutdown_toggled",
            armed=outcome.armed,
            active_count=outcome.active_count,
        )
        self.overlay.update(self._render_view())
        return False, None, None

    def _warn_shutdown(self, message: str) -> RouteDecision:
        """Show a transient red warning that auto-shutdown could not arm.

        Reuses the shared pending-warning slot (rendered as a footer line, or the
        danger-confirmation popup when one is wired), so the message clears on the
        next key press exactly like the reset-schedule warning.
        """
        self._pending_reset_warning = message
        self.logger.info("notes_mode.py:auto_shutdown_warn", message=message)
        if self.confirm_overlay is not None:
            self._show_confirmation_popup(message)
        else:
            self.overlay.update(self._render_view())
        return False, None, None

    @staticmethod
    def _format_shutdown_countdown(seconds: float) -> str:
        """Format a remaining-seconds value as ``M:SS`` (or ``H:MM:SS``)."""
        total = max(int(round(seconds)), 0)
        hours, remainder = divmod(total, 3600)
        minutes, secs = divmod(remainder, 60)
        if hours:
            return f"{hours}:{minutes:02d}:{secs:02d}"
        return f"{minutes}:{secs:02d}"

    def _shutdown_snapshot(self) -> ShutdownSnapshot | None:
        """Return the current armed-shutdown snapshot, or ``None`` when inert."""
        controller = self._auto_shutdown
        if controller is None:
            return None
        snapshot = controller.snapshot()
        if not snapshot.armed and not snapshot.fired:
            return None
        return snapshot

    def _shutdown_banner_lines(self) -> list[str]:
        """Build the pinned top-of-menu auto-shutdown countdown banner.

        Returns an empty list when nothing is armed so no rows are reserved. When
        armed, renders a prominent multi-line banner whose big countdown holds
        near the full window while agents are actively printing and shrinks once
        the fleet goes quiet. A fired shutdown shows a terminal notice.
        """
        snapshot = self._shutdown_snapshot()
        if snapshot is None:
            return []
        # Open rules rather than a closed box: the ⏻/⏳ glyphs render wider than
        # one cell, so a right border would sit ragged against the padded text.
        rule = "━" * 46
        if snapshot.fired:
            # The shutdown was issued but the OS grace period is still running,
            # so cancelling is still possible — say so rather than implying the
            # machine is already gone.
            return [
                rule,
                "⏻  SHUTDOWN ISSUED — all agents idle",
                "Alt+S to abort it now",
                rule,
            ]
        agents = snapshot.active_count
        # Report who is actually printing, not how many tmux windows exist —
        # parked windows made this read "13 agents still working" with two live.
        working = min(snapshot.working_count, agents)
        agent_word = "agent" if agents == 1 else "agents"
        if agents == 0:
            # Armed but the fleet momentarily shows empty (a poll is imminent
            # that will auto-disarm); tell the operator plainly.
            status = "waiting for an agent — will disarm if none runs"
        elif (
            snapshot.seconds_remaining is not None
            and snapshot.seconds_remaining < snapshot.idle_seconds - 1
        ):
            status = f"all {agents} {agent_word} quiet — powering off"
        else:
            status = f"holding — {working} of {agents} {agent_word} still working"
        remaining = snapshot.seconds_remaining
        clock = self._format_shutdown_countdown(remaining) if remaining is not None else "--:--"
        return [
            rule,
            f"⏻  AUTO-SHUTDOWN IN   ⏳  {clock}",
            f"{status}   ·   Alt+S to cancel",
            rule,
        ]
