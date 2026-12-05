"""Tests for batched in-progress session reopen planning and launching."""

from __future__ import annotations

import sys
import types

import pytest

from src.notes.session_open_batch import (
    SessionOpenJob,
    build_session_open_jobs,
    parse_placement,
    plan_workspace_batches,
)
from src.notes.workspace_runtime import (
    PHRASE_AUTOMATION_MONITOR_ENV,
    PHRASE_AUTOMATION_TILE_ENV,
    PHRASE_AUTOMATION_WORKSPACE_ENV,
)


def _env(workspace=None, monitor=None, tile=None) -> dict[str, str]:
    env: dict[str, str] = {}
    if workspace is not None:
        env[PHRASE_AUTOMATION_WORKSPACE_ENV] = str(workspace)
    if monitor is not None:
        env[PHRASE_AUTOMATION_MONITOR_ENV] = str(monitor)
    if tile is not None:
        env[PHRASE_AUTOMATION_TILE_ENV] = tile
    return env


def _raw(note_id: str, workspace=None, monitor=None, tile=None):
    return (note_id, f"sess-{note_id}", f"acc-{note_id}", "/tmp/repo", _env(workspace, monitor, tile))


def test_parse_placement_reads_all_fields() -> None:
    workspace, monitor, tile = parse_placement(_env(workspace=3, monitor=2, tile="left"))
    assert workspace == 3
    assert monitor == 2
    assert tile == "left"


def test_parse_placement_missing_env_is_all_none() -> None:
    assert parse_placement(None) == (None, None, None)
    assert parse_placement({}) == (None, None, None)


def test_parse_placement_reports_invalid_values_and_drops_them() -> None:
    seen: list[tuple[str, str, str]] = []
    workspace, monitor, tile = parse_placement(
        {
            PHRASE_AUTOMATION_WORKSPACE_ENV: "nope",
            PHRASE_AUTOMATION_MONITOR_ENV: "2",
        },
        note_id="n1",
        on_invalid=lambda field, raw, note_id: seen.append((field, raw, note_id)),
    )
    assert workspace is None
    assert monitor == 2
    assert tile is None
    assert seen == [("workspace", "nope", "n1")]


def test_build_session_open_jobs_keeps_order_and_parses_placement() -> None:
    jobs = build_session_open_jobs([_raw("a", workspace=2), _raw("b")])
    assert [job.note_id for job in jobs] == ["a", "b"]
    assert jobs[0].workspace == 2
    assert jobs[0].session_id == "sess-a"
    assert jobs[0].tmux_name == "acc-a"
    assert jobs[1].workspace is None


def test_plan_workspace_batches_groups_by_workspace_first_seen_order() -> None:
    jobs = build_session_open_jobs(
        [
            _raw("a", workspace=2),
            _raw("b", workspace=5),
            _raw("c", workspace=2),
            _raw("d", workspace=5),
        ]
    )
    batches = plan_workspace_batches(jobs)
    assert [batch.workspace for batch in batches] == [2, 5]
    assert [job.note_id for job in batches[0].jobs] == ["a", "c"]
    assert [job.note_id for job in batches[1].jobs] == ["b", "d"]


def test_plan_workspace_batches_keeps_unplaced_jobs_in_their_own_batch() -> None:
    jobs = build_session_open_jobs([_raw("a"), _raw("b", workspace=1), _raw("c")])
    batches = plan_workspace_batches(jobs)
    assert [batch.workspace for batch in batches] == [None, 1]
    assert [job.note_id for job in batches[0].jobs] == ["a", "c"]


def test_plan_workspace_batches_empty() -> None:
    assert plan_workspace_batches([]) == []


class _Recorder:
    """Minimal stand-in exercising the launcher mixin's batch methods."""

    def __init__(self, open_windows: dict[str, int] | None = None) -> None:
        self.logger = None
        self.switches: list[int] = []
        self.backgrounds: list[bool] = []
        self.spawned: list[str] = []
        self.placed: list[tuple[str, int | None]] = []
        self.waits: list[list[str]] = []
        self._open_windows = open_windows or {}
        self.events: list[str] = []

    # -- seams the mixin calls ------------------------------------------------
    def log_entry(self, event: str, **_fields) -> None:
        self.events.append(event)

    def _resolve_session_window(self, note_id: str, _tmux: str | None) -> int:
        return self._open_windows.get(note_id, 0)

    def _place_session_window(self, window_id, *, workspace, monitor, tile, background=False) -> bool:
        self.events.append(f"place:{window_id}")
        self.placed.append((window_id, workspace))
        self.backgrounds.append(background)
        return True

    def _wait_for_session_windows(self, jobs, **_kwargs) -> dict[str, int]:
        self.events.append("wait")
        self.waits.append([job.note_id for job in jobs])
        return {job.note_id: 900 + index for index, job in enumerate(jobs)}

    def _spawn_session_attach(self, job) -> bool:
        self.events.append(f"spawn:{job.note_id}")
        self.spawned.append(job.note_id)
        return True


@pytest.fixture()
def launcher_batch(monkeypatch):
    """Bind the real batch methods onto a recorder, with a stubbed switcher."""
    from src.hotkey import notes_mode_agent_launch as module

    recorder = _Recorder()
    # Keep the batch hermetic: no desktop queries for the launch-time default
    # monitor, and no real workspace switching.
    monkeypatch.setattr(
        module,
        "default_placement_monitor",
        lambda monitor, logger=None: monitor,
    )
    monkeypatch.setattr(
        module,
        "switch_to_workspace",
        lambda workspace, logger=None: recorder.switches.append(workspace) or True,
    )
    monkeypatch.setattr(
        module,
        "tile_window_group",
        lambda window_id, logger=None: recorder.events.append(f"grid:{window_id}") or True,
    )
    monkeypatch.setattr(
        module,
        "tile_window_groups",
        lambda window_ids, logger=None: recorder.events.append(
            f"grids:{','.join(window_ids)}"
        ) or True,
    )
    recorder._launch_session_batches = types.MethodType(
        module.NotesAgentLaunchMixin._launch_session_batches, recorder
    )
    recorder._launch_background_session_jobs = types.MethodType(
        module.NotesAgentLaunchMixin._launch_background_session_jobs, recorder
    )
    recorder._launch_interactive_workspace_batch = types.MethodType(
        module.NotesAgentLaunchMixin._launch_interactive_workspace_batch, recorder
    )
    return recorder


def test_launch_batches_switches_once_per_workspace(launcher_batch) -> None:
    jobs = build_session_open_jobs(
        [
            _raw("a", workspace=2),
            _raw("b", workspace=2),
            _raw("c", workspace=5),
        ]
    )
    launcher_batch._launch_session_batches(jobs)
    # One switch per distinct workspace, not one per window.
    assert launcher_batch.switches == [2, 5]
    assert launcher_batch.spawned == ["a", "b", "c"]
    # The two workspace-2 windows are awaited together, in one interleaved wait.
    assert launcher_batch.waits == [["a", "b"], ["c"]]
    assert len(launcher_batch.placed) == 3
    assert [event for event in launcher_batch.events if event.startswith("grid:")] == [
        "grid:901", "grid:900"
    ]


def test_launch_batches_focuses_existing_windows_without_spawning(
    launcher_batch, capsys,
) -> None:
    """Focus existing windows and trace that action through builtin print.

    Parameters: launcher_batch - isolated launcher recorder; capsys - printed trace capture.
    Returns: None.
    """
    print(f"launcher_batch={launcher_batch} capsys={capsys}")
    launcher_batch._open_windows = {"a": 42}
    jobs = build_session_open_jobs([_raw("a", workspace=2), _raw("b", workspace=2)])
    launcher_batch._launch_session_batches(jobs)
    assert launcher_batch.spawned == ["b"]
    assert ("42", 2) in launcher_batch.placed
    assert "notes_mode.py:agent_session_focus_existing" in capsys.readouterr().out

    print(None)


def test_launch_batches_with_no_workspace_skips_switching(launcher_batch) -> None:
    launcher_batch._launch_session_batches(build_session_open_jobs([_raw("a")]))
    assert launcher_batch.switches == []
    assert launcher_batch.spawned == ["a"]


def test_background_batches_preserve_workspace_for_new_and_existing(launcher_batch):
    launcher_batch._open_windows = {"a": 42}
    jobs = build_session_open_jobs([_raw("a", workspace=2), _raw("b", workspace=5)])
    launcher_batch._launch_session_batches(jobs, background=True)
    assert launcher_batch.switches == []
    assert launcher_batch.spawned == ["b"]
    assert launcher_batch.placed == [("42", 2), ("900", 5)]

    assert launcher_batch.backgrounds == [True, True]


def test_background_batch_tiles_once_after_all_windows_on_same_workspace(launcher_batch):
    jobs = build_session_open_jobs([_raw("a", workspace=2), _raw("b", workspace=2)])
    launcher_batch._launch_session_batches(jobs, background=True)
    assert [event for event in launcher_batch.events if event.startswith("grids:")] == [
        "grids:900,901"
    ]
    assert launcher_batch.events.index("place:900") < launcher_batch.events.index("grids:900,901")
    assert launcher_batch.events.index("place:901") < launcher_batch.events.index("grids:900,901")


def test_background_batches_bypass_interactive_workspace_batch(launcher_batch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("bulk reopen entered the interactive workspace path")

    launcher_batch._launch_interactive_workspace_batch = forbidden
    jobs = build_session_open_jobs([_raw("a", workspace=2), _raw("b", workspace=5)])

    launcher_batch._launch_session_batches(jobs, background=True)


def test_background_batches_place_only_after_every_attach_is_resolved(launcher_batch):
    launcher_batch._open_windows = {"a": 42}
    jobs = build_session_open_jobs(
        [_raw("a", workspace=2), _raw("b", workspace=5), _raw("c", workspace=7)]
    )

    launcher_batch._launch_session_batches(jobs, background=True)

    assert launcher_batch.events[:3] == ["spawn:b", "spawn:c", "wait"]
    assert launcher_batch.events.index("wait") < launcher_batch.events.index("place:42")
    assert [event for event in launcher_batch.events if event.startswith("place:")] == [
        "place:42",
        "place:900",
        "place:901",
    ]


def test_background_batches_skip_partial_placement_when_an_attach_times_out(
    launcher_batch,
):
    launcher_batch._open_windows = {"a": 42}
    launcher_batch._wait_for_session_windows = lambda jobs, **_kwargs: {
        jobs[0].note_id: 900
    }
    jobs = build_session_open_jobs(
        [_raw("a", workspace=2), _raw("b", workspace=5), _raw("c", workspace=7)]
    )

    launcher_batch._launch_session_batches(jobs, background=True)

    assert launcher_batch.placed == []
    assert "notes_mode.py:agent_session_bulk_placement_deferred" in launcher_batch.events


@pytest.mark.parametrize("monitor,tile", [(None, None), (2, "right")])
def test_background_session_placement_never_activates(monkeypatch, monitor, tile):
    from src.hotkey import notes_mode_agent_launch as module
    calls = []
    monkeypatch.setattr(module, "move_window_to_workspace", lambda *a, **k: calls.append("move"))
    monkeypatch.setattr(module, "apply_workspace_monitor_placement", lambda *a, **k: calls.append("tile"))
    def forbidden(*a, **k):
        raise AssertionError("background placement activated the terminal")
    monkeypatch.setattr(module, "activate_window", forbidden)
    module.NotesAgentLaunchMixin._place_session_window(
        _Recorder(), "42", workspace=3, monitor=monitor, tile=tile, background=True)
    assert calls[0] == "move"
