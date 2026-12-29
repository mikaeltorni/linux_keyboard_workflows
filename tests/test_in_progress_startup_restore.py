"""Public reboot recovery checks with isolated notes and mocked agent launches."""

import os
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.notes.session_startup import open_in_progress_sessions_on_startup
from src.notes.workspace_runtime import claim_startup_open_for_boot


def note(note_id, *, benched=False, text='Fix project', project='web'):
    """Build a minimal saved In Progress note.

    Parameters: note_id - stable identity; benched - deferred status; text - original task; project - project tag.
    Returns: a read-only note fixture.
    """
    print(f'note_id={note_id} benched={benched} text={text} project={project}')
    result = SimpleNamespace(id=note_id, benched=benched, text=text, project=project, agent_task='')
    print(result)
    return result


def row(session_id, note_id='active', *, prompt='Fix project'):
    """Build one independently restorable registry bookmark.

    Parameters: session_id - registry identity; note_id - optional direct Notes link; prompt - recorded task prompt.
    Returns: the registry fixture.
    """
    print(f'session_id={session_id} note_id={note_id} prompt={prompt}')
    result = {'id': session_id, 'tmux_name': 'acc-' + session_id, 'kind': 'codex',
        'project_path': '/repo/web', 'launch_command': ['codex', '/goal ' + prompt],
        'launch_env': {'KBW_IN_PROGRESS_NOTE_ID': note_id} if note_id else {}}
    print(result)
    return result


@pytest.mark.parametrize('live', [False, True])
def test_startup_reopens_saved_in_progress_sessions_after_boot(tmp_path, live):
    """Restore missing conversations as well as live detached panes once per boot.

    Parameters: tmp_path - isolated boot marker; live - whether tmux survived.
    Returns: None.
    """
    print(f'tmp_path={tmp_path} live={live}')
    calls = []
    notes = [note('active'), note('benched', benched=True)]
    rows = [row('active'), row('done', 'done'), row('benched', 'benched')]
    marker = tmp_path / 'boot.json'
    claim = lambda: claim_startup_open_for_boot(boot_id=lambda: 'new-boot', marker_path=marker)
    for expected in (1, 0):
        assert open_in_progress_sessions_on_startup(notes,
            [SimpleNamespace(id='web', path='/repo/web')], session_rows=rows,
            has_session=lambda name: live, attached=lambda name: False,
            restore=lambda sid: calls.append(sid) or (), claim=claim,
            await_network=lambda: True) == expected
        assert calls == ['active']
    # The notes and saved bookmarks are not migrated or rewritten.
    assert [entry.id for entry in notes] == ['active', 'benched']
    assert rows[0]['launch_command'] == ['codex', '/goal Fix project']
    print(None)


def test_startup_skips_attached_windows_and_ambiguous_bookmarks():
    """Do not create duplicates or select a different conversation by accident.

    Parameters: none.
    Returns: None.
    """
    print('parameters=none')
    restore = Mock(return_value=())
    wait = Mock(return_value=True)
    notes = [note('attached'), note('ambiguous')]
    rows = [row('attached', 'attached'), row('first', 'ambiguous'), row('second', 'ambiguous')]
    assert open_in_progress_sessions_on_startup(notes, [], session_rows=rows,
        has_session=lambda name: name == 'acc-attached', attached=lambda name: True,
        restore=restore, claim=lambda: True, await_network=wait) == 0
    restore.assert_not_called()
    wait.assert_not_called()
    assert rows[1]['id'] == 'first' and rows[2]['id'] == 'second'
    print(None)


def test_startup_recovers_unlinked_exact_prompt_bookmarks():
    """Recover legacy saved sessions through the existing public identity matcher.

    Parameters: none.
    Returns: None.
    """
    print('parameters=none')
    restore = Mock(return_value=())
    assert open_in_progress_sessions_on_startup([note('legacy')],
        [SimpleNamespace(id='web', path='/repo/web')], session_rows=[row('saved', None)],
        has_session=lambda name: False, attached=lambda name: False, restore=restore,
        claim=lambda: True, await_network=lambda: True) == 1
    restore.assert_called_once_with('saved')
    print(None)


def test_startup_failed_restore_preserves_notes_and_other_sessions():
    """Continue independent restorations without changing a failing note.

    Parameters: none.
    Returns: None.
    """
    print('parameters=none')
    notes = [note('bad'), note('good')]
    rows = [row('bad', 'bad'), row('good', 'good')]
    restore = Mock(side_effect=[None, ()])
    assert open_in_progress_sessions_on_startup(notes, [], session_rows=rows,
        has_session=lambda name: False, attached=lambda name: False, restore=restore,
        claim=lambda: True, await_network=lambda: True) == 1
    assert [entry.id for entry in notes] == ['bad', 'good']
    assert [entry['id'] for entry in rows] == ['bad', 'good']
    print(None)


def test_builder_schedules_recovery_without_blocking_input(monkeypatch):
    """Use a daemon worker at the real interceptor startup boundary.

    Parameters: monkeypatch - isolated builder and launch effects.
    Returns: None.
    """
    print(f'monkeypatch={monkeypatch}')
    import src.interceptor_builder as module
    builder = module.HotkeyInterceptorBuilder(logger=Mock())
    threads = []
    monkeypatch.setattr(module.threading, 'Thread', lambda **kw: threads.append(kw) or Mock())
    stores = [Mock(), Mock()]
    builder._open_live_in_progress_workspace_sessions(*stores)
    assert len(threads) == 1 and threads[0]['daemon'] is True
    for store in stores:
        store.read_entries_sorted.assert_not_called()
    restore = Mock(return_value=1)
    monkeypatch.setattr(module, 'open_in_progress_sessions_on_startup', restore)
    monkeypatch.setattr(module, 'read_tracker_state', lambda: {})
    monkeypatch.setattr(module, 'all_tracker_agents', lambda state: [])
    threads[0]['target']()
    restore.assert_called_once()
    assert restore.call_args.args[0] is stores[1].read_entries_sorted.return_value
    print(None)


@pytest.mark.parametrize('status', [0, 1])
def test_default_startup_restore_uses_exact_public_attach(monkeypatch, status):
    """Invoke ACC’s attach command rather than launching a replacement prompt.

    Parameters: monkeypatch - isolated child process; status - returned launcher status.
    Returns: None.
    """
    print(f'monkeypatch={monkeypatch} status={status}')
    import src.notes.session_startup as module
    calls = []
    monkeypatch.setenv('KBW_IN_PROGRESS_NOTE_ID', 'parent-note')
    monkeypatch.setenv('KBW_NOTES_FILE', '/temporary/parent.json')
    monkeypatch.setattr(module.subprocess, 'run', lambda argv, **kw:
        calls.append((argv, kw)) or SimpleNamespace(returncode=status, stdout='ACC_STARTUP_READY_WINDOWS=321\n'))
    assert module.restore_startup_session('exact-conversation') == (('321',) if status == 0 else None)
    assert calls[0][0] == ['agent-command-center', 'sessions', 'attach', 'exact-conversation']
    assert 'KBW_IN_PROGRESS_NOTE_ID' not in calls[0][1]['env']
    assert 'KBW_NOTES_FILE' not in calls[0][1]['env']
    print(None)


def test_startup_attach_marks_automatic_restoration(monkeypatch):
    """Mark the ACC attach as an automatic startup restoration.

    Parameters: monkeypatch - isolated child process and environment.
    Returns: None.
    """
    print(f'monkeypatch={monkeypatch}')
    import src.notes.session_startup as module
    calls = []
    monkeypatch.setattr(module.subprocess, 'run', lambda argv, **kw:
        calls.append((argv, kw)) or SimpleNamespace(returncode=0, stdout=''))
    assert module.restore_startup_session('one') == ()
    assert calls[0][1]['env']['KBW_STARTUP_RESTORE'] == '1'
    print(None)


@pytest.mark.parametrize('second_output,second_status,opened,grid', [
    ('ACC_STARTUP_READY_WINDOWS=202\n', 0, 2, ['101', '202']),
    ('ACC_STARTUP_READY_WINDOWS=\n', 0, 2, []),
    ('ACC_STARTUP_READY_WINDOWS=202 invalid\n', 0, 2, []),
    ('', 1, 1, ['101']),
    ('', None, 1, []),
])
def test_startup_preserves_acc_visibility(monkeypatch, second_output, second_status, opened, grid):
    """Leave visibility to ACC even when placement or tiling fails.

    Parameters: monkeypatch - isolated desktop commands; second_output - second attach stdout;
        second_status - exit status or None on timeout; opened - successful attaches; grid - grid targets.
    Returns: None.
    """
    print(f'monkeypatch={monkeypatch} second_output={second_output!r} second_status={second_status} opened={opened} grid={grid}')
    import src.notes.session_startup as module

    calls = Mock()
    def run(argv, **kwargs):
        """Simulate attach and minimize commands without touching the live desktop.

        Parameters: argv - desktop or ACC command; kwargs - child-process options.
        Returns: the process result, or raises TimeoutExpired for the timeout case.
        """
        print(f'argv={argv} kwargs={object.__repr__(kwargs)}')
        if argv[0] == 'xdotool':
            assert argv[1] == 'windowminimize'
            calls.minimize(argv[-1])
            result = SimpleNamespace(returncode=1 if argv[-1] == '101' else 0)
        elif argv[-1] == 'first':
            calls.attach(argv[-1])
            result = SimpleNamespace(returncode=0, stdout='startup trace\nACC_STARTUP_READY_WINDOWS=101\n0\n')
        else:
            assert argv[-1] == 'second'
            calls.attach(argv[-1])
            if second_status is None:
                raise subprocess.TimeoutExpired(argv, kwargs['timeout'])
            result = SimpleNamespace(returncode=second_status, stdout=second_output)
        print(result)
        return result

    calls.tile.return_value = False
    monkeypatch.setattr(module.subprocess, 'run', run)
    monkeypatch.setattr('shutil.which', lambda name: name)
    monkeypatch.setattr(module, 'tile_window_groups', calls.tile)
    monkeypatch.setattr(module, 'resolve_tmux_kitty_platform_window_id', Mock(return_value=202), raising=False)
    notes = [note('first'), note('second')]
    rows = [row('first', 'first'), row('second', 'second')]
    assert open_in_progress_sessions_on_startup(
        notes, [], session_rows=rows, has_session=lambda name: False, claim=lambda: True,
        await_network=lambda: True,
    ) == opened
    assert sorted(call.args[0] for call in calls.attach.call_args_list) == ['first', 'second']
    calls.minimize.assert_not_called()
    if grid:
        calls.tile.assert_called_once_with(grid)
        assert [call[0] for call in calls.mock_calls][:3] == ['attach', 'attach', 'tile']
    else:
        calls.tile.assert_not_called()
    print(None)


def test_startup_launches_all_dummy_windows_before_waiting_for_placement(monkeypatch, tmp_path):
    """Run dummy ACC children and verify overlapping placement and the final grid.

    Parameters: monkeypatch - isolation for the child environment and desktop grid;
        tmp_path - dummy executable and per-window startup/placement markers.
    Returns: None.
    """
    print(f'monkeypatch={monkeypatch} tmp_path={tmp_path}')
    import src.notes.session_startup as module

    launcher = tmp_path / 'agent-command-center'
    launcher.write_text("""#!/bin/bash
set -eu
[[ "$#" == 3 && "$1" == sessions && "$2" == attach ]]
[[ "${KBW_STARTUP_RESTORE:-}" == 1 ]]
[[ -z "${KBW_IN_PROGRESS_NOTE_ID+x}" ]]
cd "$ACC_DUMMY_WINDOWS"
printf '%s\n' "$3" >> launched
case "$3" in
    slow)
        # A serial caller cannot start the other windows while this one maps.
        for ((attempt=0; attempt<300; attempt++)); do
            if [[ -f placed-fast && -f placed-detached && -f rejected ]]; then
                touch placed-slow
                printf 'ACC_STARTUP_READY_WINDOWS=101\n'
                exit 0
            fi
            sleep 0.02
        done
        exit 1
        ;;
    fast)
        touch placed-fast
        printf 'ACC_STARTUP_READY_WINDOWS=202\n'
        ;;
    detached)
        touch placed-detached
        printf 'ACC_STARTUP_READY_WINDOWS=303\n'
        ;;
    rejected)
        touch rejected
        exit 1
        ;;
    *) exit 2 ;;
esac
""")
    launcher.chmod(0o755)
    monkeypatch.setenv('PATH', f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv('ACC_DUMMY_WINDOWS', str(tmp_path))
    monkeypatch.setenv('KBW_IN_PROGRESS_NOTE_ID', 'invalid-parent')
    tile = Mock(return_value=True)
    monkeypatch.setattr(module, 'tile_window_groups', tile)

    notes = [note(sid) for sid in ('slow', 'fast', 'detached', 'rejected', 'already-open')]
    notes.append(note('benched', benched=True))
    rows = [row(entry.id, entry.id) for entry in notes]
    # The untitled original and title-derived alias both resolve to 'fast'.
    alias = note('alias')
    alias.agent_task = 'Recover fast - no worktree'
    notes.append(alias)
    rows[1]['summary'] = 'Recover fast'
    notes_file = str(tmp_path / 'notes.json')
    rows[1]['launch_env']['KBW_NOTES_FILE'] = notes_file

    opened = open_in_progress_sessions_on_startup(
        notes, [SimpleNamespace(id='web', path='/repo/web')], session_rows=rows,
        has_session=lambda name: name in {'acc-already-open', 'acc-detached'},
        attached=lambda name: name == 'acc-already-open', claim=lambda: True, notes_file=notes_file,
        await_network=lambda: True,
    )

    assert opened == 3
    assert (tmp_path / 'placed-slow').is_file()
    assert sorted((tmp_path / 'launched').read_text().splitlines()) == [
        'detached', 'fast', 'rejected', 'slow',
    ]
    tile.assert_called_once_with(['101', '202', '303'])
    print(None)


def test_wait_for_startup_network_retries_until_probe_succeeds():
    """Poll the probe until it answers instead of giving up after one failure.

    Parameters: none.
    Returns: None.
    """
    print('parameters=none')
    import src.notes.session_startup as module
    now = [0.0]
    sleeps = []
    probes = []

    def clock():
        """Read the fake monotonic clock.

        Parameters: none.
        Returns: the current fake time.
        """
        print('parameters=none')
        result = now[0]
        print(result)
        return result

    def sleep(seconds):
        """Advance the fake clock by the requested delay.

        Parameters: seconds - requested delay.
        Returns: None.
        """
        print(f'seconds={seconds}')
        sleeps.append(seconds)
        now[0] += seconds
        print(None)

    outcomes = iter([False, False, True])

    def probe():
        """Fail twice, then report connectivity.

        Parameters: none.
        Returns: the scripted probe outcome.
        """
        print('parameters=none')
        probes.append(now[0])
        result = next(outcomes)
        print(result)
        return result

    assert module.wait_for_startup_network(deadline_s=60.0, poll_s=2.0,
        probe=probe, clock=clock, sleep=sleep) is True
    assert len(probes) == 3
    assert sleeps == [2.0, 2.0]
    print(None)


def test_wait_for_startup_network_proceeds_after_deadline():
    """Stop waiting at the bounded deadline so an offline boot still restores.

    Parameters: none.
    Returns: None.
    """
    print('parameters=none')
    import src.notes.session_startup as module
    now = [0.0]
    sleeps = []

    def clock():
        """Read the fake monotonic clock.

        Parameters: none.
        Returns: the current fake time.
        """
        print('parameters=none')
        result = now[0]
        print(result)
        return result

    def sleep(seconds):
        """Advance the fake clock by the requested delay.

        Parameters: seconds - requested delay.
        Returns: None.
        """
        print(f'seconds={seconds}')
        sleeps.append(seconds)
        now[0] += seconds
        print(None)

    def probe():
        """Always report no connectivity.

        Parameters: none.
        Returns: False.
        """
        print('parameters=none')
        print(False)
        return False

    assert module.wait_for_startup_network(deadline_s=5.0, poll_s=2.0,
        probe=probe, clock=clock, sleep=sleep) is False
    assert sleeps == [2.0, 2.0, 1.0]
    assert now[0] == 5.0
    print(None)


def test_startup_waits_for_network_before_attaching():
    """Wait once for connectivity before any restored agent launches.

    Parameters: none.
    Returns: None.
    """
    print('parameters=none')
    events = []

    def wait():
        """Record the readiness gate.

        Parameters: none.
        Returns: True.
        """
        print('parameters=none')
        events.append('wait')
        print(True)
        return True

    def restore(session_id):
        """Record one attach.

        Parameters: session_id - restored registry identity.
        Returns: no placed windows.
        """
        print(f'session_id={session_id}')
        events.append('restore:' + session_id)
        print(())
        return ()

    notes = [note('one'), note('two')]
    rows = [row('one', 'one'), row('two', 'two')]
    assert open_in_progress_sessions_on_startup(notes, [], session_rows=rows,
        has_session=lambda name: False, attached=lambda name: False,
        restore=restore, claim=lambda: True, await_network=wait) == 2
    assert events[0] == 'wait'
    assert events.count('wait') == 1
    assert sorted(event for event in events if event.startswith('restore:')) == [
        'restore:one', 'restore:two',
    ]
    print(None)
