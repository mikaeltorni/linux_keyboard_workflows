"""Warm browse navigation with a running monitor and linked project paths."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Thread
from time import monotonic
from unittest.mock import patch

from evdev import ecodes

from src.agent_monitor.status import AgentRunPhase, AgentRunStatus
from tests.test_notes_mode_support_1 import _controller, _event, _selected_line


def test_agent_timer_refresh_keeps_lists_until_notes_change(tmp_path):
    """Refresh running badges without reading every collection on clock ticks.

    Parameters: tmp_path - isolated store directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, store = _controller(
        tmp_path, in_progress=["active task"], notes=["first", "second"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    now = datetime.now(timezone.utc)
    with patch.object(store, "read_entries_sorted", wraps=store.read_entries_sorted) as reads:
        for minutes in (12, 14):
            status = AgentRunStatus(
                phase=AgentRunPhase.RUNNING,
                last_activity_at=now,
                run_started_at=now - timedelta(minutes=minutes, seconds=10),
            )
            controller.set_agent_status_provider(lambda note_id: status)
            controller.request_agent_monitor_refresh()
            controller.drain_agent_monitor_refresh()
            assert f"{minutes}:" in overlay.last_update()
        assert reads.call_count == 0
        store.add("new task from another writer")
        controller.request_agent_monitor_refresh()
        controller.drain_agent_monitor_refresh()
        assert "new task from another writer" in overlay.last_update()
        assert "active task" in _selected_line(overlay.last_update())
    print(None)


def test_linked_project_footer_stays_warm_during_arrow_repeats(tmp_path, monkeypatch):
    """Keep the linked footer on cursor moves and refresh new Git counts.

    Parameters: tmp_path - isolated checkout root; monkeypatch - hold background Git probes.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    monkeypatch.setattr(Thread, "start", lambda self: None)
    controller, overlay, store = _controller(tmp_path, notes=["first", "second", "third"])
    repo = tmp_path / "linked"
    repo.mkdir()
    project = store.add_project("linked", (40, 100, 160))
    store.set_project_path(project.id, str(repo))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    with patch.object(Path, "resolve", autospec=True, side_effect=Path.resolve) as resolve:
        for key, title in ((ecodes.KEY_DOWN, "first"), (ecodes.KEY_UP, "second")):
            controller.handle(_event(key, 2), shift_down=set())
            assert title in _selected_line(overlay.last_update()), key
            assert "linked" in overlay.last_update()
        assert sum(call.args[0] == repo for call in resolve.call_args_list) == 0

    controller._project_primary_unpushed_cache.put(repo, 2)
    with patch("src.hotkey.notes_mode_rendering.time") as clock:
        clock.monotonic.return_value = monotonic() + 3
        controller.handle(_event(ecodes.KEY_UP, 2), shift_down=set())
        assert "unpushed 2" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_UP, 0), shift_down=set())
    controller._project_primary_unpushed_cache.put(repo, 3)
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert "unpushed 3" in overlay.last_update()
    print(None)
