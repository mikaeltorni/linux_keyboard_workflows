"""Hotkey-armed system shutdown once every agent tmux session goes quiet.

The agent monitor already fingerprints each live ``acc-*`` tmux pane every poll
and reports the instant of each session's last genuine write (see
:mod:`.tmux_activity`). This module rides on that signal: the operator arms a
shutdown from the notes overlay (a single hotkey), a big countdown appears
pinned at the top of the notes menu, and once no agent session has printed new
output for a configured idle window the shutdown command fires exactly once.

The design is deliberately conservative so a machine is never powered off by
accident:

- Nothing is armed until the operator presses the arm hotkey.
- **Arming is refused when zero agent sessions are running** — the operator is
  told to start an agent first. A host with no agents can never arm or fire.
- If every agent session ends while armed, the countdown auto-disarms rather
  than powering off an idle desktop the operator returned to.
- The idle countdown restarts from the moment of arming, so already-quiet panes
  do not trip an immediate shutdown.
- The shutdown command fires at most once per process lifetime.

Components:
    - AutoShutdownConfig: Optional timing/command overrides loaded from JSON.
    - ArmOutcome: Result of an arm/toggle attempt (armed, refused, disarmed).
    - ShutdownSnapshot: Immutable render state for the notes-overlay countdown.
    - AutoShutdownController: Thread-safe arm state + per-poll idle detector.
    - default_shutdown_trigger: Build the real ``subprocess`` shutdown runner.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from ..base_component import BaseComponent

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "phrase-automation" / "auto-shutdown.json"
CONFIG_ENV_VAR = "PHRASE_AUTOMATION_AUTOSHUTDOWN_CONFIG"

# Default quiet window before an armed shutdown fires: long enough that a brief
# pause between an agent's turns never trips it.
DEFAULT_IDLE_SECONDS = 600.0
MIN_IDLE_SECONDS = 30.0

# Default shutdown command. ``shutdown -h +1`` deliberately schedules the
# poweroff one minute out rather than going down immediately: the OS broadcasts
# a wall warning to every terminal and the shutdown stays abortable with
# ``shutdown -c`` (see :data:`DEFAULT_CANCEL_COMMAND`) even if this app is
# unresponsive or its overlay is closed. ``systemctl poweroff`` has no such
# escape hatch, so it is not the default.
DEFAULT_SHUTDOWN_COMMAND: tuple[str, ...] = ("shutdown", "-h", "+1")

# Command that aborts an already-issued shutdown during its grace period.
DEFAULT_CANCEL_COMMAND: tuple[str, ...] = ("shutdown", "-c")

# Remaining-seconds threshold at which the operator is warned out-of-band (a
# corner toast), so a pending poweroff is never silent while the notes overlay
# happens to be closed.
DEFAULT_WARN_SECONDS = 60.0

# Reason string returned when arming is refused because no agent is running.
REASON_NO_AGENTS = "no_agents"


@dataclass(frozen=True)
class AutoShutdownConfig:
    """Optional timing/command overrides for the idle-agent shutdown.

    Attributes:
        idle_seconds: How long every agent session must be silent (no new pane
            output) after arming before the shutdown command fires. Floored at
            :data:`MIN_IDLE_SECONDS`.
        command: The command (argv list) executed to shut the system down.
            Defaults to a *scheduled* poweroff so it stays abortable.
        cancel_command: The command that aborts an already-issued shutdown while
            its grace period runs, letting the operator cancel even after the
            countdown reached zero.
        warn_seconds: Remaining-seconds threshold at which an out-of-band
            warning fires, so a pending poweroff is visible with the notes
            overlay closed.
        arm_on_start: When ``True`` the controller comes up already armed (still
            subject to the "needs a live agent" rule before it can ever fire).
            Defaults to ``False``; arming is normally a manual hotkey action.
    """

    idle_seconds: float = DEFAULT_IDLE_SECONDS
    command: tuple[str, ...] = DEFAULT_SHUTDOWN_COMMAND
    cancel_command: tuple[str, ...] = DEFAULT_CANCEL_COMMAND
    warn_seconds: float = DEFAULT_WARN_SECONDS
    arm_on_start: bool = False

    @classmethod
    def load(cls, path: str | Path | None = None) -> "AutoShutdownConfig":
        """Load overrides from JSON, falling back safely when absent or malformed.

        The path resolves in order: the explicit ``path`` argument, the
        :data:`CONFIG_ENV_VAR` environment variable, then
        :data:`DEFAULT_CONFIG_PATH`. A missing or invalid file yields the
        defaults, so the feature works out of the box with no config at all.

        Args:
            path: Optional explicit path to the JSON config file.

        Returns:
            A validated :class:`AutoShutdownConfig`; defaults on any error.
        """
        resolved = cls._resolve_path(path)
        try:
            raw = json.loads(Path(resolved).read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, ValueError, TypeError, json.JSONDecodeError):
            return cls()
        if not isinstance(raw, Mapping):
            return cls()
        try:
            idle_seconds = max(float(raw.get("idle_seconds", cls.idle_seconds)), MIN_IDLE_SECONDS)
        except (TypeError, ValueError):
            idle_seconds = cls.idle_seconds
        command = cls._parse_command(raw.get("command"))
        cancel_command = cls._parse_command(
            raw.get("cancel_command"), default=DEFAULT_CANCEL_COMMAND
        )
        try:
            warn_seconds = max(float(raw.get("warn_seconds", cls.warn_seconds)), 0.0)
        except (TypeError, ValueError):
            warn_seconds = cls.warn_seconds
        # Accept the legacy ``enabled`` key as an alias for arming on start so an
        # older config file keeps a sensible meaning under the hotkey model.
        arm_on_start = bool(raw.get("arm_on_start", raw.get("enabled", cls.arm_on_start)))
        return cls(
            idle_seconds=idle_seconds,
            command=command,
            cancel_command=cancel_command,
            warn_seconds=warn_seconds,
            arm_on_start=arm_on_start,
        )

    @staticmethod
    def _resolve_path(path: str | Path | None) -> Path:
        """Resolve the config path from argument, environment, then default."""
        if path is not None:
            return Path(path)
        override = os.environ.get(CONFIG_ENV_VAR)
        if override:
            return Path(override)
        return DEFAULT_CONFIG_PATH

    @staticmethod
    def _parse_command(
        value: object,
        *,
        default: tuple[str, ...] = DEFAULT_SHUTDOWN_COMMAND,
    ) -> tuple[str, ...]:
        """Normalize a configured command into a non-empty argv tuple.

        Accepts either a list of argv tokens or a single string (split on
        whitespace). Any empty or non-string result falls back to ``default`` so
        the controller always has something valid to run.

        Args:
            value: The raw configured value (list, string, or missing).
            default: Fallback argv when the value is absent or unusable.
        """
        if isinstance(value, str):
            parts = tuple(part for part in value.split() if part)
            return parts or default
        if isinstance(value, (list, tuple)):
            parts = tuple(str(part) for part in value if str(part).strip())
            return parts or default
        return default


@dataclass(frozen=True)
class ArmOutcome:
    """Result of an arm/disarm/toggle attempt, for the caller to surface.

    Attributes:
        armed: The armed state after the attempt.
        ok: ``True`` when the requested change took effect; ``False`` when it was
            refused (see :attr:`reason`).
        reason: Machine-readable refusal reason (:data:`REASON_NO_AGENTS`), or
            an empty string on success.
        active_count: Live agent sessions observed at attempt time.
    """

    armed: bool
    ok: bool
    reason: str = ""
    active_count: int = 0


@dataclass(frozen=True)
class ShutdownSnapshot:
    """Immutable countdown state read by the notes overlay each render.

    Attributes:
        armed: Whether a shutdown is currently armed.
        active_count: Number of live agent tmux sessions being monitored. A
            session stays "live" while its tmux window exists, so this counts
            parked/finished agents too — it is the fleet size, not a measure of
            who is busy.
        working_count: Subset of :attr:`active_count` whose pane wrote recently
            enough to still read as RUNNING in the notes list. This is what the
            banner reports as "still working"; the two differ sharply in
            practice (13 live sessions, 2 actually printing).
        seconds_remaining: Seconds until shutdown fires, or ``None`` when not
            armed. Holds near :attr:`idle_seconds` while agents are actively
            printing and counts down once they go quiet.
        idle_seconds: The configured quiet window.
        fired: Whether the shutdown command has already been triggered.
    """

    armed: bool
    active_count: int
    seconds_remaining: float | None
    idle_seconds: float
    fired: bool
    working_count: int = 0


def default_shutdown_trigger(command: Iterable[str]) -> Callable[[], None]:
    """Return a callable that launches ``command`` to shut the system down.

    The returned callable runs the argv via :func:`subprocess.run`. It is
    invoked on the monitor's daemon poll thread only after the fleet is
    confirmed idle, so a short block while the system tears down is acceptable.

    Args:
        command: The shutdown argv (e.g. ``["systemctl", "poweroff"]``).

    Returns:
        A zero-argument callable performing the shutdown.
    """
    argv = list(command)

    def _run() -> None:
        subprocess.run(argv, check=False)

    return _run


@dataclass
class _ControllerState:
    """Mutable arm + idle-tracking state carried across monitor polls."""

    armed: bool = False
    first_seen: dict[str, datetime] = field(default_factory=dict)
    last_activity_at: datetime | None = None
    # Most recent poll clock, so arming can restart the countdown against the
    # monitor's own reference rather than an out-of-band wall clock.
    last_reference_at: datetime | None = None
    active_count: int = 0
    # Live sessions that were still printing on the last poll. Reported by the
    # banner; deliberately NOT used for the zero-agents rule, since the whole
    # point of an armed shutdown is to survive the fleet falling quiet.
    working_count: int = 0
    fired: bool = False
    # True once the imminent-shutdown warning fired for the current countdown;
    # reset whenever fresh activity lifts the remaining time back above the
    # threshold, so each approach to zero warns exactly once.
    warned: bool = False


class AutoShutdownController(BaseComponent):
    """Thread-safe arm state and per-poll idle detector for agent shutdown.

    The controller is fed live agent sessions and their last-write instants once
    per monitor poll via :meth:`observe` (daemon thread), while :meth:`toggle`,
    :meth:`arm`, :meth:`disarm`, and :meth:`snapshot` are called from the hotkey
    and render threads. All access is guarded by a lock.

    Args:
        config: Timing/command overrides. See :class:`AutoShutdownConfig`.
        trigger: Zero-argument callable invoked to perform the shutdown. Injected
            for tests; defaults to :func:`default_shutdown_trigger` over the
            configured command.
        cancel_trigger: Zero-argument callable that aborts an already-issued
            shutdown during its grace period. Injected for tests; defaults to
            :func:`default_shutdown_trigger` over the configured cancel command.
        on_warning: Optional callback invoked once, on the monitor thread, when
            the countdown drops to :attr:`AutoShutdownConfig.warn_seconds`. It
            receives the remaining seconds so callers can surface an out-of-band
            alert (a corner toast) while the notes overlay is closed. Must not
            block for long.
        logger: Shared application logger.
    """

    def __init__(
        self,
        config: AutoShutdownConfig | None = None,
        *,
        trigger: Callable[[], None] | None = None,
        cancel_trigger: Callable[[], None] | None = None,
        on_warning: Callable[[float], None] | None = None,
        logger=None,
    ):
        self._config = config or AutoShutdownConfig()
        self._trigger = trigger or default_shutdown_trigger(self._config.command)
        self._cancel_trigger = cancel_trigger or default_shutdown_trigger(
            self._config.cancel_command
        )
        self._on_warning = on_warning
        self._state = _ControllerState(armed=self._config.arm_on_start)
        self._lock = threading.RLock()
        super().__init__(logger)
        self.log_entry(
            "auto_shutdown.py_AutoShutdownController.__init__",
            armed=self._state.armed,
            idle_seconds=self._config.idle_seconds,
            command=list(self._config.command),
        )

    @property
    def idle_seconds(self) -> float:
        """Return the configured quiet window before an armed shutdown fires."""
        return self._config.idle_seconds

    @property
    def is_armed(self) -> bool:
        """Return whether a shutdown is currently armed."""
        with self._lock:
            return self._state.armed

    @property
    def has_fired(self) -> bool:
        """Return whether the shutdown command has already been triggered."""
        with self._lock:
            return self._state.fired

    def toggle(self) -> ArmOutcome:
        """Arm when disarmed, disarm when armed; refuse to arm with no agents.

        Returns:
            An :class:`ArmOutcome` describing the resulting state. Arming is
            refused with :data:`REASON_NO_AGENTS` when no agent session is live.
        """
        with self._lock:
            if self._state.armed:
                return self._disarm_locked(manual=True)
            return self._arm_locked()

    def arm(self) -> ArmOutcome:
        """Arm the shutdown, refusing when no agent session is running.

        Returns:
            An :class:`ArmOutcome`; ``ok`` is ``False`` with
            :data:`REASON_NO_AGENTS` when there is nothing to monitor.
        """
        with self._lock:
            return self._arm_locked()

    def disarm(self) -> ArmOutcome:
        """Disarm any pending shutdown. Always succeeds."""
        with self._lock:
            return self._disarm_locked(manual=True)

    def _arm_locked(self) -> ArmOutcome:
        """Arm under the held lock, enforcing the live-agent requirement."""
        active = self._state.active_count
        if active < 1:
            self.logger.info(
                "agent_monitor/auto_shutdown.py:arm_refused_no_agents",
                active_count=active,
            )
            return ArmOutcome(armed=False, ok=False, reason=REASON_NO_AGENTS, active_count=active)
        # Restart the countdown from the latest poll clock so already-quiet
        # panes never trip an immediate shutdown the instant the operator arms.
        self._state.armed = True
        self._state.warned = False
        self._state.last_activity_at = self._state.last_reference_at or datetime.now(timezone.utc)
        self.logger.info(
            "agent_monitor/auto_shutdown.py:armed",
            active_count=active,
            idle_seconds=self._config.idle_seconds,
        )
        return ArmOutcome(armed=True, ok=True, active_count=active)

    def _disarm_locked(self, *, manual: bool) -> ArmOutcome:
        """Disarm under the held lock; ``manual`` distinguishes operator vs auto.

        When the shutdown already fired, this also runs the cancel command to
        abort the pending poweroff during its grace period — so the operator can
        still call it off after the countdown reached zero. A successful cancel
        clears the fired latch so the controller can be armed again later.
        """
        was_armed = self._state.armed
        self._state.armed = False
        self._state.warned = False
        if self._state.fired:
            self._cancel_fired_locked()
        if was_armed:
            self.logger.info(
                "agent_monitor/auto_shutdown.py:disarmed",
                manual=manual,
                active_count=self._state.active_count,
            )
        return ArmOutcome(armed=False, ok=True, active_count=self._state.active_count)

    def _cancel_fired_locked(self) -> None:
        """Abort an already-issued shutdown, clearing the fired latch on success."""
        self.logger.info(
            "agent_monitor/auto_shutdown.py:cancelling_pending_shutdown",
            command=list(self._config.cancel_command),
        )
        try:
            self._cancel_trigger()
        except Exception as error:  # pragma: no cover - defensive boundary
            self.logger.error(
                "agent_monitor/auto_shutdown.py:shutdown_cancel_failed",
                error=str(error),
                command=list(self._config.cancel_command),
            )
            return
        self._state.fired = False

    def snapshot(self, now: datetime | None = None) -> ShutdownSnapshot:
        """Return the current countdown state for the notes-overlay banner.

        Args:
            now: Reference clock; defaults to UTC now.

        Returns:
            A :class:`ShutdownSnapshot`. ``seconds_remaining`` is ``None`` when
            disarmed, holds near ``idle_seconds`` while agents actively print,
            and counts down toward zero once the fleet goes quiet.
        """
        reference = self._normalize(now) or datetime.now(timezone.utc)
        with self._lock:
            armed = self._state.armed
            active = self._state.active_count
            working = min(self._state.working_count, active)
            fired = self._state.fired
            last_activity = self._state.last_activity_at
            idle = self._config.idle_seconds
        if not armed:
            remaining: float | None = None
        elif last_activity is None or active == 0:
            # Armed but nothing to count against yet (or agents just vanished):
            # show the full window rather than a bogus countdown.
            remaining = idle
        else:
            quiet = (reference - last_activity).total_seconds()
            remaining = max(idle - quiet, 0.0)
        return ShutdownSnapshot(
            armed=armed,
            active_count=active,
            working_count=working,
            seconds_remaining=remaining,
            idle_seconds=idle,
            fired=fired,
        )

    def observe(
        self,
        *,
        live_sessions: Iterable[str],
        last_writes: Mapping[str, datetime],
        working_sessions: Iterable[str] | None = None,
        now: datetime | None = None,
    ) -> bool:
        """Fold one monitor poll into the idle tracker and maybe fire shutdown.

        Args:
            live_sessions: Currently live ``acc-*`` agent tmux session names.
                A tmux window outlives the work done in it, so this is the fleet
                size and not a count of busy agents.
            last_writes: Session name → instant of that session's last detected
                pane write, as produced by
                :func:`.tmux_activity.update_tmux_pane_activity`. Sessions with
                no recorded write yet are simply absent.
            working_sessions: Names among ``live_sessions`` that are still
                printing, using the same recency rule the notes list applies to
                render a run as RUNNING. Reported by the countdown banner so it
                stops claiming every parked window is "still working". When
                omitted, it falls back to the live-session count (the previous,
                fleet-sized behavior).
            now: Reference clock; defaults to UTC now.

        Returns:
            ``True`` iff the shutdown command was triggered on this call.
        """
        reference = self._normalize(now) or datetime.now(timezone.utc)
        sessions = {name.strip() for name in live_sessions if name and name.strip()}
        if working_sessions is None:
            working = set(sessions)
        else:
            working = {
                name.strip() for name in working_sessions if name and name.strip()
            } & sessions
        with self._lock:
            self._state.active_count = len(sessions)
            self._state.working_count = len(working)
            self._state.last_reference_at = reference

            # A newly appeared session is fresh agent activity: it (re)starts the
            # idle countdown so a just-launched agent is never treated as quiet.
            appeared = sessions - set(self._state.first_seen.keys())
            for name in appeared:
                self._state.first_seen[name] = reference
            for name in set(self._state.first_seen.keys()) - sessions:
                self._state.first_seen.pop(name, None)

            candidates: list[datetime] = []
            if appeared:
                candidates.append(reference)
            for name in sessions:
                write_at = self._normalize(last_writes.get(name))
                if write_at is not None:
                    candidates.append(write_at)
            if candidates:
                newest = max(candidates)
                if self._state.last_activity_at is None or newest > self._state.last_activity_at:
                    self._state.last_activity_at = newest

            if not self._state.armed or self._state.fired:
                return False

            # Never fire — or even stay armed — with zero agents. If the fleet
            # emptied while armed, cancel rather than power off a desktop the
            # operator has returned to.
            if self._state.active_count == 0:
                self._disarm_locked(manual=False)
                return False

            if self._state.last_activity_at is None:
                return False
            quiet_seconds = (reference - self._state.last_activity_at).total_seconds()
            remaining = self._config.idle_seconds - quiet_seconds
            warn_at: float | None = None
            if remaining > self._config.warn_seconds:
                # Fresh activity pushed the countdown back out; re-arm the
                # warning so the next approach to zero alerts again.
                self._state.warned = False
            elif not self._state.warned:
                self._state.warned = True
                warn_at = max(remaining, 0.0)
            if quiet_seconds < self._config.idle_seconds:
                fired_now = False
            else:
                fired_now = self._fire_locked(quiet_seconds=quiet_seconds)
        # Emitted outside the lock: the callback paints a corner toast and must
        # never hold the controller lock while doing overlay work.
        if warn_at is not None and not fired_now:
            self._emit_warning(warn_at)
        return fired_now

    def _emit_warning(self, remaining_seconds: float) -> None:
        """Notify the caller that a shutdown is imminent (once per countdown).

        Args:
            remaining_seconds: Seconds left before the shutdown command fires.
        """
        self.logger.info(
            "agent_monitor/auto_shutdown.py:shutdown_imminent",
            remaining_seconds=round(remaining_seconds, 1),
        )
        if self._on_warning is None:
            return
        try:
            self._on_warning(remaining_seconds)
        except Exception as error:  # pragma: no cover - defensive worker boundary
            self.logger.warn(
                "agent_monitor/auto_shutdown.py:warning_callback_failed",
                error=str(error),
            )

    def _fire_locked(self, *, quiet_seconds: float) -> bool:
        """Trigger the shutdown command once under the held lock."""
        self._state.fired = True
        self.logger.info(
            "agent_monitor/auto_shutdown.py:firing_shutdown",
            quiet_seconds=round(quiet_seconds, 1),
            idle_seconds=self._config.idle_seconds,
            active_count=self._state.active_count,
            command=list(self._config.command),
        )
        try:
            self._trigger()
        except Exception as error:  # pragma: no cover - defensive boundary
            self.logger.error(
                "agent_monitor/auto_shutdown.py:shutdown_trigger_failed",
                error=str(error),
                command=list(self._config.command),
            )
        return True

    @staticmethod
    def _normalize(value: datetime | None) -> datetime | None:
        """Coerce a datetime to timezone-aware UTC, tolerating ``None``."""
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
