"""F2 AI summary editing through the Notes public key interface."""
from unittest.mock import MagicMock
from evdev import ecodes
from tests.test_notes_mode import _controller, _event, _type


def test_f2_edits_summary_without_rewriting_note(tmp_path):
    """Save a title edit while keeping the original task text.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f'tmp_path={tmp_path}')
    controller, overlay, _ = _controller(tmp_path, in_progress=['Task body'])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_agent_task_by_id(entry.id, 'Old summary - no worktree')
    controller.set_agent_session_provider(lambda note_id: 'session-one')
    controller._save_summary_async = MagicMock()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == 'summary_edit'
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    _type(controller, 'ab')
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller._save_summary_async.assert_called_once_with('session-one', 'ab')
    assert controller.in_progress_store.read_entries_sorted()[0].text == 'Task body'
    assert controller.mode == 'view'
    print(None)


def test_summary_edit_cancels_without_saving(tmp_path):
    """Cancel a draft and preserve task text and summary.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f'tmp_path={tmp_path}')
    controller, overlay, _ = _controller(tmp_path, in_progress=['Task body'])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_agent_task_by_id(entry.id, 'Original - no worktree')
    controller.set_agent_session_provider(lambda note_id: 'session-one')
    controller._save_summary_async = MagicMock()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == 'summary_edit'
    _type(controller, 'ab')
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller._save_summary_async.assert_not_called()
    stored = controller.in_progress_store.read_entries_sorted()[0]
    assert stored.text == 'Task body'
    assert stored.agent_task == 'Original - no worktree'
    print(None)


def test_summary_edit_readline_deletion_keys(tmp_path):
    """Edit the summary through the public key route before saving.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _controller(tmp_path, in_progress=["Task body"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_agent_task_by_id(entry.id, "abcdef - no worktree")
    controller.set_agent_session_provider(lambda note_id: "session-one")
    controller._save_summary_async = MagicMock()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == "summary_edit"
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    controller.handle(_event(ecodes.KEY_D), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    controller.handle(_event(ecodes.KEY_K), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller._save_summary_async.assert_called_once_with("session-one", "b")
    print(None)


def test_inline_edit_vertical_arrows_move_between_lines(tmp_path):
    """Move the inline caret between lines and save at the selected position.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, store = _controller(tmp_path)
    store.add("one\ntwo", multiline=True)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == "text_edit"
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    _type(controller, "x")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_entries_sorted()[0].text == "onex\ntwo"
    print(None)


def test_f2_without_summary_keeps_note_editor(tmp_path):
    """Retain F2 note editing when no AI title is present.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f'tmp_path={tmp_path}')
    controller, overlay, _ = _controller(tmp_path, in_progress=['Task body'])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == 'text_edit'
    print(None)


def test_blank_summary_preserves_store(tmp_path):
    """Leave a saved title unchanged when the draft is empty.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f'tmp_path={tmp_path}')
    controller, overlay, _ = _controller(tmp_path, in_progress=['Task body'])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_agent_task_by_id(entry.id, 'Original - no worktree')
    controller.set_agent_session_provider(lambda note_id: 'session-one')
    controller._save_summary_async = MagicMock()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller._save_summary_async.assert_not_called()
    stored = controller.in_progress_store.read_entries_sorted()[0]
    assert stored.agent_task == 'Original - no worktree'
    assert stored.text == 'Task body'
    print(None)


def test_summary_worker_is_scheduled_off_input_thread(tmp_path):
    """Schedule ACC persistence without performing I/O on the key caller.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f'tmp_path={tmp_path}')
    from unittest.mock import patch
    from src.hotkey.notes_mode_summary import save_summary_worker
    controller, _, _ = _controller(tmp_path)
    with patch('src.hotkey.notes_mode_summary.threading.Thread') as thread:
        controller._save_summary_async('session-one', 'New summary')
    thread.assert_called_once_with(target=save_summary_worker, args=('session-one', 'New summary'),
                                   name='notes-summary-save', daemon=True)
    thread.return_value.start.assert_called_once()
    with patch('src.hotkey.notes_mode_summary.subprocess.run') as run:
        save_summary_worker('session-one', 'New summary')
    assert run.call_args.args[0] == ['agent-command-center', 'sessions', 'rename', 'session-one', 'New summary']
    print(None)

def test_f2_renames_in_progress_live_summary(tmp_path):
    """Edit a running task's title while preserving its task body.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f'tmp_path={tmp_path}')
    controller, overlay, _ = _controller(tmp_path, in_progress=['Running task'])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_agent_title_provider(lambda note_id: 'Live summary - no worktree')
    controller.set_agent_session_provider(lambda note_id: 'running-session')
    controller._save_summary_async = MagicMock()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == 'summary_edit'
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    assert 'Live summarya' in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller._save_summary_async.assert_called_once_with('running-session', 'Live summarya')
    assert controller.in_progress_store.read_entries_sorted()[0].text == 'Running task'
    print(None)


import pytest

@pytest.mark.parametrize('section', ['notes', 'blocked', 'scheduled', 'done', 'history'])
def test_f2_non_progress_keeps_task_text_editor(tmp_path, section):
    """Keep summary renaming out of every non-progress collection.

    Parameters: tmp_path - isolated notes directory; section - tested collection.
    Returns: None.
    """
    print(f'tmp_path={tmp_path} section={section}')
    controller, overlay, _ = _controller(tmp_path, **{section: ['Task body']}, with_done_store=section != 'history')
    store = {'notes': controller.store, 'blocked': controller.blocked_store,
             'scheduled': controller.scheduled_store, 'done': controller.done_store,
             'history': controller.history_store}[section]
    entry = store.read_entries_sorted()[0]
    store.update_agent_task_by_id(entry.id, 'Original - no worktree')
    controller.set_agent_session_provider(lambda note_id: 'session-one')
    controller._save_summary_async = MagicMock()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    if section in ('done', 'history'):
        controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == 'text_edit'
    _type(controller, 'ab')
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller._save_summary_async.assert_not_called()
    stored = store.read_entries_sorted()[0]
    assert stored.agent_task == 'Original - no worktree'
    assert stored.text == 'Task bodyab'
    print(None)
