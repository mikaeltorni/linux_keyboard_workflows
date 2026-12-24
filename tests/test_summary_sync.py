"""ACC title renames reach the linked Notes summary through monitor polling."""
import os
import sys
from pathlib import Path
from unittest.mock import patch
from src.agent_monitor.runner import AgentMonitorRunner
from src.notes.notes_store import NotesStore
from src.repository_paths import ACC_OWNER


def test_cli_rename_updates_linked_notes_summary(tmp_path):
    """Persist a renamed live title while retaining note body and worktree.

    Parameters: tmp_path - isolated registry and notes directory.
    Returns: None.
    """
    print(f'tmp_path={tmp_path}')
    scripts = Path(os.environ.get('ACC_TEST_SCRIPTS', Path.home() / 'projects' / ACC_OWNER / 'scripts'))
    sys.path.insert(0, str(scripts))
    from tracker_sessions import record_session, list_sessions, session_window_title
    from summary_rename import rename_summary
    store = NotesStore(path=tmp_path / 'notes.json', collection='in_progress_notes')
    store.add('Original task body')
    note = store.read_entries_sorted()[0]
    root = tmp_path / 'tracker'
    entry = record_session(kind='codex', project_path='/tmp/demo', project_name='demo',
                           summary='Original summary', tmux_name='acc-demo', session_id='session-one', root=root,
                           launch_env={'KBW_IN_PROGRESS_NOTE_ID': note.id,
                                       'KBW_NOTES_FILE': str(store.path)})
    titles = {'acc-demo': session_window_title(entry)}
    monitor = AgentMonitorRunner(state_dir=root, read_state=lambda: {},
                                 read_registry=lambda: list_sessions(root=root),
                                 list_tmux_sessions=lambda: ['acc-demo'],
                                 list_tmux_window_titles=lambda: titles,
                                 list_tmux_session_starts=lambda: {},
                                 capture_pane_tail=lambda name: '', history_size_for=lambda name: 0,
                                 sync_note_task=store.update_agent_task_by_id)
    monitor.poll_once()
    assert store.read_entries_sorted()[0].agent_task.startswith('Original summary')
    with patch('summary_rename.apply_session_window_title') as apply:
        rename_summary('session-one', 'Manual summary', root=root)
    titles['acc-demo'] = apply.call_args.args[1]
    monitor.poll_once()
    stored = store.read_entries_sorted()[0]
    assert monitor.get_live_title(note.id).startswith('Manual summary')
    assert stored.agent_task.startswith('Manual summary')
    assert stored.agent_task.endswith(' - no worktree')
    assert stored.text == 'Original task body'
    print(None)
