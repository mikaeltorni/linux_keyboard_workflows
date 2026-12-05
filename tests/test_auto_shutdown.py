"""Tests for the hotkey-armed idle-agent auto-shutdown controller and config."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

from src.hotkey.event_router import EventRouter
from src.hotkey.sequence_tracker import HotkeySequenceTracker

from src.agent_monitor.auto_shutdown import (
    DEFAULT_CANCEL_COMMAND,
    DEFAULT_IDLE_SECONDS,
    DEFAULT_SHUTDOWN_COMMAND,
    MIN_IDLE_SECONDS,
    REASON_NO_AGENTS,
    AutoShutdownConfig,
    AutoShutdownController,
    default_shutdown_trigger,
)


def _controller(idle_seconds: float = 100.0, arm_on_start: bool = False):
    """Build a controller with a recording trigger; returns (controller, fired)."""
    fired: list[bool] = []
    config = AutoShutdownConfig(idle_seconds=idle_seconds, arm_on_start=arm_on_start)
    controller = AutoShutdownController(
        config, trigger=lambda: fired.append(True), logger=MagicMock()
    )
    return controller, fired


def _at(seconds: float) -> datetime:
    """Reference clock: an absolute instant `seconds` after a fixed epoch."""
    return datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds)


# --- Config loading -------------------------------------------------------


def test_config_defaults():
    config = AutoShutdownConfig()
    assert config.command == DEFAULT_SHUTDOWN_COMMAND
    assert config.idle_seconds == DEFAULT_IDLE_SECONDS
    assert config.arm_on_start is False


def test_config_missing_file_returns_defaults(tmp_path):
    config = AutoShutdownConfig.load(tmp_path / "nope.json")
    assert config.arm_on_start is False
    assert config.idle_seconds == DEFAULT_IDLE_SECONDS


def test_config_loads_and_validates(tmp_path):
    path = tmp_path / "auto-shutdown.json"
    path.write_text(
        json.dumps(
            {"idle_seconds": 45, "command": ["shutdown", "-h", "now"], "arm_on_start": True}
        ),
        encoding="utf-8",
    )
    config = AutoShutdownConfig.load(path)
    assert config.idle_seconds == 45
    assert config.command == ("shutdown", "-h", "now")
    assert config.arm_on_start is True


def test_config_floors_idle_seconds(tmp_path):
    path = tmp_path / "auto-shutdown.json"
    path.write_text(json.dumps({"idle_seconds": 1}), encoding="utf-8")
    assert AutoShutdownConfig.load(path).idle_seconds == MIN_IDLE_SECONDS


def test_config_command_string_is_split(tmp_path):
    path = tmp_path / "auto-shutdown.json"
    path.write_text(json.dumps({"command": "systemctl poweroff"}), encoding="utf-8")
    assert AutoShutdownConfig.load(path).command == ("systemctl", "poweroff")


def test_config_empty_command_falls_back(tmp_path):
    path = tmp_path / "auto-shutdown.json"
    path.write_text(json.dumps({"command": []}), encoding="utf-8")
    assert AutoShutdownConfig.load(path).command == DEFAULT_SHUTDOWN_COMMAND


def test_config_legacy_enabled_maps_to_arm_on_start(tmp_path):
    path = tmp_path / "auto-shutdown.json"
    path.write_text(json.dumps({"enabled": True}), encoding="utf-8")
    assert AutoShutdownConfig.load(path).arm_on_start is True


def test_config_env_override(tmp_path, monkeypatch):
    path = tmp_path / "env-config.json"
    path.write_text(json.dumps({"idle_seconds": 300}), encoding="utf-8")
    monkeypatch.setenv("PHRASE_AUTOMATION_AUTOSHUTDOWN_CONFIG", str(path))
    assert AutoShutdownConfig.load().idle_seconds == 300


def test_config_malformed_json_returns_default(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    assert AutoShutdownConfig.load(path).arm_on_start is False


# --- Arming rules ---------------------------------------------------------


def test_cannot_arm_with_zero_agents():
    controller, fired = _controller()
    # No observe yet → no agents known → arming is refused.
    outcome = controller.arm()
    assert outcome.ok is False
    assert outcome.reason == REASON_NO_AGENTS
    assert controller.is_armed is False


def test_can_arm_after_an_agent_is_observed():
    controller, fired = _controller()
    controller.observe(live_sessions=["acc-a"], last_writes={}, now=_at(0))
    outcome = controller.arm()
    assert outcome.ok is True
    assert outcome.armed is True
    assert controller.is_armed is True


def test_toggle_arms_then_disarms():
    controller, fired = _controller()
    controller.observe(live_sessions=["acc-a"], last_writes={}, now=_at(0))
    first = controller.toggle()
    assert first.armed is True and first.ok is True
    second = controller.toggle()
    assert second.armed is False and second.ok is True
    assert controller.is_armed is False


def test_toggle_refused_when_no_agents():
    controller, fired = _controller()
    outcome = controller.toggle()
    assert outcome.ok is False
    assert outcome.reason == REASON_NO_AGENTS


# --- Firing behavior ------------------------------------------------------


def test_disarmed_controller_never_fires():
    controller, fired = _controller()
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(10_000))
    assert fired == []


def test_fires_after_idle_window_once_armed():
    controller, fired = _controller(idle_seconds=100.0)
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    controller.arm()  # arms at t=0, countdown restarts from now
    # 99s: not yet.
    assert controller.observe(
        live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(99)
    ) is False
    # 100s: fire.
    assert controller.observe(
        live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(100)
    ) is True
    assert fired == [True]
    assert controller.has_fired is True


def test_arming_restarts_countdown_on_already_quiet_pane():
    controller, fired = _controller(idle_seconds=100.0)
    # Pane last wrote long ago; observe at t=200 records that stale activity.
    controller.observe(
        live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(200)
    )
    controller.arm()  # arm resets last-activity to now (~t=200)
    # 99s after arming: no fire despite the ancient last write.
    assert controller.observe(
        live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(299)
    ) is False


def test_ongoing_activity_resets_countdown():
    controller, fired = _controller(idle_seconds=100.0)
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    controller.arm()
    for t in range(50, 500, 50):
        controller.observe(
            live_sessions=["acc-a"], last_writes={"acc-a": _at(t)}, now=_at(t)
        )
    assert fired == []


def test_all_sessions_must_be_quiet():
    controller, fired = _controller(idle_seconds=100.0)
    controller.observe(
        live_sessions=["acc-a", "acc-b"],
        last_writes={"acc-a": _at(0), "acc-b": _at(0)},
        now=_at(0),
    )
    controller.arm()
    for t in range(50, 400, 50):
        # acc-b keeps writing; the fleet is never fully quiet.
        assert controller.observe(
            live_sessions=["acc-a", "acc-b"],
            last_writes={"acc-a": _at(0), "acc-b": _at(t)},
            now=_at(t),
        ) is False
    assert fired == []


def test_auto_disarms_when_all_agents_disappear():
    """The 'never with zero agents' rule cancels a pending shutdown."""
    controller, fired = _controller(idle_seconds=100.0)
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    controller.arm()
    # Every agent session ends before the window elapses.
    assert controller.observe(live_sessions=[], last_writes={}, now=_at(50)) is False
    assert controller.is_armed is False
    # Even long after, it never fires because it auto-disarmed.
    assert controller.observe(live_sessions=[], last_writes={}, now=_at(1000)) is False
    assert fired == []


def test_fires_at_most_once():
    controller, fired = _controller(idle_seconds=100.0)
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    controller.arm()
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(200))
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(400))
    assert fired == [True]


def test_arm_on_start_fires_when_fleet_goes_quiet():
    controller, fired = _controller(idle_seconds=100.0, arm_on_start=True)
    assert controller.is_armed is True
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    assert controller.observe(
        live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(150)
    ) is True
    assert fired == [True]


def test_trigger_failure_still_marks_fired():
    def boom() -> None:
        raise RuntimeError("no shutdown perms")

    config = AutoShutdownConfig(idle_seconds=100.0)
    controller = AutoShutdownController(config, trigger=boom, logger=MagicMock())
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    controller.arm()
    assert controller.observe(
        live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(200)
    ) is True
    assert controller.has_fired is True


# --- Snapshot for the overlay banner --------------------------------------


def test_snapshot_disarmed():
    controller, _ = _controller()
    controller.observe(live_sessions=["acc-a"], last_writes={}, now=_at(0))
    snap = controller.snapshot(now=_at(0))
    assert snap.armed is False
    assert snap.seconds_remaining is None
    assert snap.active_count == 1


def test_snapshot_counts_down_after_quiet():
    controller, _ = _controller(idle_seconds=100.0)
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    controller.arm()  # last-activity ~ t=0
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(30))
    snap = controller.snapshot(now=_at(30))
    assert snap.armed is True
    assert snap.seconds_remaining is not None
    assert 69 <= snap.seconds_remaining <= 71  # ~100 - 30


def test_snapshot_holds_full_window_while_active():
    controller, _ = _controller(idle_seconds=100.0)
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    controller.arm()
    # Fresh write keeps activity current, so remaining stays near full.
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(40)}, now=_at(40))
    snap = controller.snapshot(now=_at(40))
    assert snap.seconds_remaining == 100.0


def test_default_shutdown_trigger_invokes_subprocess(monkeypatch):
    calls: list[list[str]] = []

    def fake_run(argv, check):  # noqa: ANN001 - test stub
        calls.append(list(argv))

    monkeypatch.setattr("src.agent_monitor.auto_shutdown.subprocess.run", fake_run)
    default_shutdown_trigger(["systemctl", "poweroff"])()
    assert calls == [["systemctl", "poweroff"]]


# --- Cancelling a shutdown that already fired -----------------------------


def _cancellable(idle_seconds: float = 100.0, warn_seconds: float = 60.0):
    """Build a controller recording both fire and cancel invocations."""
    fired: list[bool] = []
    cancelled: list[bool] = []
    warned: list[float] = []
    controller = AutoShutdownController(
        AutoShutdownConfig(idle_seconds=idle_seconds, warn_seconds=warn_seconds),
        trigger=lambda: fired.append(True),
        cancel_trigger=lambda: cancelled.append(True),
        on_warning=warned.append,
        logger=MagicMock(),
    )
    return controller, fired, cancelled, warned


def test_default_command_is_scheduled_so_it_stays_abortable():
    """The default poweroff is scheduled, not immediate, so it can be cancelled."""
    assert DEFAULT_SHUTDOWN_COMMAND == ("shutdown", "-h", "+1")
    assert DEFAULT_CANCEL_COMMAND == ("shutdown", "-c")


def test_disarm_after_fire_runs_cancel_command():
    controller, fired, cancelled, _warned = _cancellable()
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    controller.arm()
    assert controller.observe(
        live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(200)
    ) is True
    assert fired == [True]
    # Alt+S after the countdown hit zero aborts the pending shutdown.
    controller.disarm()
    assert cancelled == [True]
    assert controller.has_fired is False
    assert controller.is_armed is False


def test_toggle_after_fire_cancels():
    controller, fired, cancelled, _warned = _cancellable()
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    controller.arm()
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(200))
    controller.toggle()
    assert cancelled == [True]
    assert controller.has_fired is False


def test_can_rearm_after_cancelling():
    controller, fired, cancelled, _warned = _cancellable()
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    controller.arm()
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(200))
    controller.disarm()
    # A cancelled shutdown must not leave the controller permanently latched.
    assert controller.arm().ok is True
    assert controller.observe(
        live_sessions=["acc-a"], last_writes={"acc-a": _at(200)}, now=_at(400)
    ) is True
    assert fired == [True, True]


def test_cancel_failure_keeps_fired_latch():
    def boom() -> None:
        raise RuntimeError("cannot cancel")

    controller = AutoShutdownController(
        AutoShutdownConfig(idle_seconds=100.0),
        trigger=lambda: None,
        cancel_trigger=boom,
        logger=MagicMock(),
    )
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    controller.arm()
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(200))
    controller.disarm()
    # The cancel did not take effect, so the fired latch must not be cleared.
    assert controller.has_fired is True


# --- Imminent-shutdown warning --------------------------------------------


def test_warns_once_when_countdown_crosses_threshold():
    controller, _fired, _cancelled, warned = _cancellable(idle_seconds=100.0, warn_seconds=60.0)
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    controller.arm()
    # 30s quiet → 70s remaining, above the threshold: silent.
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(30))
    assert warned == []
    # 50s quiet → 50s remaining: warn.
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(50))
    assert len(warned) == 1
    assert 49 <= warned[0] <= 51
    # Still counting down: no repeat spam.
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(70))
    assert len(warned) == 1


def test_warning_rearms_after_fresh_activity():
    controller, _fired, _cancelled, warned = _cancellable(idle_seconds=100.0, warn_seconds=60.0)
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    controller.arm()
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(50))
    assert len(warned) == 1
    # The agent starts printing again, pushing the countdown back out.
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(60)}, now=_at(60))
    # It goes quiet again and re-approaches zero: warn a second time.
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(60)}, now=_at(110))
    assert len(warned) == 2


def test_no_warning_when_disarmed():
    controller, _fired, _cancelled, warned = _cancellable()
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(0))
    controller.observe(live_sessions=["acc-a"], last_writes={"acc-a": _at(0)}, now=_at(50))
    assert warned == []


def test_config_parses_cancel_command_and_warn_seconds(tmp_path):
    path = tmp_path / "auto-shutdown.json"
    path.write_text(
        json.dumps({"cancel_command": "shutdown -c", "warn_seconds": 15}),
        encoding="utf-8",
    )
    config = AutoShutdownConfig.load(path)
    assert config.cancel_command == ("shutdown", "-c")
    assert config.warn_seconds == 15


# --- Wiring: tracker -> router -> notes controller -------------------------


def test_sequence_tracker_forwards_auto_shutdown_controller_to_router():
    """`interceptor_builder` calls this on the tracker, so it must exist there."""
    tracker = object.__new__(HotkeySequenceTracker)
    tracker._router = MagicMock()
    controller = MagicMock()

    tracker.set_auto_shutdown_controller(controller)

    tracker._router.set_auto_shutdown_controller.assert_called_once_with(controller)


def test_event_router_forwards_auto_shutdown_controller_to_notes():
    router = object.__new__(EventRouter)
    router._notes = MagicMock()
    controller = MagicMock()

    router.set_auto_shutdown_controller(controller)

    router._notes.set_auto_shutdown_controller.assert_called_once_with(controller)


def test_event_router_auto_shutdown_wiring_survives_missing_notes():
    router = object.__new__(EventRouter)
    router._notes = None

    router.set_auto_shutdown_controller(MagicMock())  # must not raise


def test_every_sequence_tracker_call_in_the_builder_exists():
    """Guard against merges that wire a builder call to a missing delegate."""
    source = Path("src/interceptor_builder.py").read_text(encoding="utf-8")
    called = set(re.findall(r"\bsequence_tracker\.(\w+)\(", source))
    assert called, "expected the builder to wire the sequence tracker"
    missing = sorted(name for name in called if not hasattr(HotkeySequenceTracker, name))
    assert missing == []


# --- working-count reporting -------------------------------------------------


def test_snapshot_reports_working_subset_not_fleet_size():
    """Snapshot separates "live tmux windows" from "agents still printing"."""
    config = AutoShutdownConfig(idle_seconds=100.0)
    controller = AutoShutdownController(config, trigger=lambda: None, logger=MagicMock())
    now = _at(0)
    live = [f"acc-{index}" for index in range(13)]
    controller.observe(
        live_sessions=live,
        last_writes={name: now for name in live[:2]},
        working_sessions=live[:2],
        now=now,
    )

    snap = controller.snapshot(now=now)
    assert snap.active_count == 13
    assert snap.working_count == 2


def test_working_sessions_default_falls_back_to_live_count():
    """Callers that omit the working set keep the old fleet-sized reporting."""
    config = AutoShutdownConfig(idle_seconds=100.0)
    controller = AutoShutdownController(config, trigger=lambda: None, logger=MagicMock())
    now = _at(0)
    controller.observe(live_sessions=["acc-a", "acc-b"], last_writes={}, now=now)

    assert controller.snapshot(now=now).working_count == 2


def test_working_sessions_ignores_names_that_are_not_live():
    """A stale working name cannot inflate the count above the live fleet."""
    config = AutoShutdownConfig(idle_seconds=100.0)
    controller = AutoShutdownController(config, trigger=lambda: None, logger=MagicMock())
    now = _at(0)
    controller.observe(
        live_sessions=["acc-a"],
        last_writes={"acc-a": now},
        working_sessions=["acc-a", "acc-gone"],
        now=now,
    )

    snap = controller.snapshot(now=now)
    assert snap.active_count == 1
    assert snap.working_count == 1


def test_zero_working_agents_does_not_disarm():
    """Everyone going quiet is the goal state — it must not cancel the arm."""
    config = AutoShutdownConfig(idle_seconds=100.0)
    fired: list[bool] = []
    controller = AutoShutdownController(
        config, trigger=lambda: fired.append(True), logger=MagicMock()
    )
    controller.observe(live_sessions=["acc-a"], last_writes={}, now=_at(0))
    assert controller.arm().armed is True

    controller.observe(
        live_sessions=["acc-a"],
        last_writes={"acc-a": _at(0)},
        working_sessions=[],
        now=_at(10),
    )

    assert controller.is_armed is True
    assert fired == []
