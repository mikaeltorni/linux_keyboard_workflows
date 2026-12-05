"""Reproduce Ctrl+Shift+R overwriting an ACC session's saved monitor."""

import json
from types import SimpleNamespace

import pytest
from evdev import ecodes

from tests.test_notes_mode import _controller, _event


@pytest.mark.parametrize('trigger', ['bulk', 'enter'])
def test_reopen_keeps_monitor_saved_before_reboot(tmp_path, monkeypatch, trigger):
    """Restore the saved side display through the real Notes key entrypoint.

    Parameters: tmp_path - temporary notes and registry; monkeypatch - isolated desktop effects; trigger - Notes reopen action.
    Returns: None.
    """
    print(f'tmp_path={tmp_path} monkeypatch={monkeypatch} trigger={trigger}')
    controller, _, store = _controller(tmp_path, in_progress=['Resume this task'])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_agent_session_provider(lambda note_id: 'saved-session')
    controller.set_live_tmux_provider(lambda note_id: 'acc-saved')
    monkeypatch.setattr(controller, '_resolve_session_window', lambda *a: 0)
    monkeypatch.setattr(controller, '_wait_for_session_window', lambda *a, **kw: 321)
    monkeypatch.setattr(controller, '_wait_for_session_windows', lambda jobs: {job.note_id: 321 for job in jobs})
    placed = []
    launches = []
    controller.agent_launcher = lambda *a: launches.append(a)
    monkeypatch.setattr(controller, '_place_session_window', lambda window, **kw: placed.append((window, kw)) or True)
    import src.hotkey.notes_mode_agent_launch as launch
    monkeypatch.setattr(launch, 'default_placement_monitor', lambda value, logger=None: value or 2)
    monkeypatch.setattr(launch, 'tile_window_groups', lambda *a, **kw: True)
    monkeypatch.setattr(launch, 'tile_window_group', lambda *a, **kw: True)
    monkeypatch.setattr(launch, 'switch_to_workspace', lambda *a, **kw: True)
    state = tmp_path / 'tracker-state'
    (state / 'sessions').mkdir(parents=True)
    saved = {'connector': 'HDMI-0', 'vendor': 'Vendor', 'product': 'Side', 'serial': 'panel-side'}
    (state / 'sessions/registry.json').write_text(json.dumps({'sessions': {
        'saved-session': {'id': 'saved-session', 'tmux_name': 'acc-saved', 'terminal_monitor': saved}}}))
    monkeypatch.setenv('CODEX_AGENT_TRACKER_STATE_DIR', str(state))
    # The shared ACC resolver is independently tested against real display payloads.
    backend = SimpleNamespace(saved_monitor_target=lambda value: 3 if value == saved else None)
    import src.notes.session_monitors as bridge
    monkeypatch.setattr(bridge, 'backend', lambda: backend)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    if trigger == 'bulk':
        assert controller.handle(_event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True) == (False, None, None)
    else:
        assert controller.handle(_event(ecodes.KEY_ENTER), shift_down=set()) == (False, None, None)
    assert launches and launches[0][0] == ['agent-command-center', 'sessions', 'attach', 'saved-session']
    assert placed and all(options['monitor'] == 3 for _, options in placed)
    assert controller.in_progress_store.read_entries_sorted()[0].id == entry.id
    assert controller.in_progress_store.read_newest_first() == ['Resume this task']
    assert json.loads((state / 'sessions/registry.json').read_text())['sessions']['saved-session']['terminal_monitor'] == saved
    print(None)


@pytest.mark.parametrize('connected', [True, False])
def test_saved_monitor_precedes_pin_and_disconnected_uses_pin(tmp_path, monkeypatch, connected):
    """Preserve project workspace and tiling while resolving the saved display.

    Parameters: tmp_path - temporary Notes state; monkeypatch - isolated shared resolver; connected - saved display availability.
    Returns: None.
    """
    print(f'tmp_path={tmp_path} monkeypatch={monkeypatch} connected={connected}')
    from src.notes.session_open_batch import SessionOpenJob
    import src.notes.session_monitors as bridge
    saved = {'connector': 'Side', 'vendor': 'V', 'product': 'P', 'serial': 'S'}
    job = SessionOpenJob('note', 'session', None, '/repo', {}, 5, 1, 'left')
    rows = [{'id': 'session', 'terminal_monitor': saved}]
    monkeypatch.setattr(bridge, 'backend', lambda: SimpleNamespace(
        saved_monitor_target=lambda value: 3 if connected and value == saved else None))
    for _ in range(2):
        result = bridge.restore_session_monitor_choices([job], registry_rows=rows)
        assert result[0].monitor == (3 if connected else 1)
        assert result[0].workspace == 5 and result[0].tile == 'left'
        assert rows[0]['terminal_monitor'] == saved and job.monitor == 1
    print(None)


def test_monitor_lookup_waits_for_session_open_worker(tmp_path, monkeypatch):
    """Keep monitor subprocesses off the grabbed input event thread.

    Parameters: tmp_path - temporary Notes document; monkeypatch - queued worker isolation.
    Returns: None.
    """
    print(f'tmp_path={tmp_path} monkeypatch={monkeypatch}')
    from unittest.mock import Mock
    controller, _, _ = _controller(tmp_path, in_progress=['Resume later'])
    controller.set_agent_session_provider(lambda note_id: 'saved')
    workers = []
    controller._session_open_thread_runner = workers.append
    import src.hotkey.notes_mode_agent_launch as module
    lookup = Mock(return_value=[])
    monkeypatch.setattr(module, 'restore_session_monitor_choices', lookup)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert len(workers) == 1
    lookup.assert_not_called()
    workers[0]()
    lookup.assert_called_once()
    assert controller.in_progress_store.read_newest_first() == ['Resume later']
    print(None)


def test_notes_help_explains_saved_monitor_restore():
    """Document monitor restoration in the real Notes F1 catalog.

    Parameters: none.
    Returns: None.
    """
    print('parameters=none')
    from src.hotkey.notes_help import HELP_SECTIONS
    entry = next(entry for section in HELP_SECTIONS for entry in section.entries if entry.keys == 'Ctrl+Shift+R')
    assert 'saved monitor' in entry.action
    print(None)
