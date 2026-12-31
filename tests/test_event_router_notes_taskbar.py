"""Tests for test_event_router_notes: taskbar scenarios (moved from tests/test_event_router_notes.py)."""

from tests.test_event_router_notes_support import *  # noqa: F401,F403
from tests.test_event_router_notes_support import _RecordingOverlay, _button_event, _event, _format_history_timestamp, _router, _router_with_chars, _tag_note_with_repo_project, _wheel_event  # noqa: F401



@pytest.mark.parametrize(("key", "scope"), [
    (ecodes.KEY_F4, "review"), (ecodes.KEY_F5, "copy"), (ecodes.KEY_F6, "transfer"),
    (ecodes.KEY_F7, "batch"), (ecodes.KEY_F8, "history"), (ecodes.KEY_F9, "account"),
    (ecodes.KEY_F10, "directory"), (ecodes.KEY_F11, "archive"), (ecodes.KEY_F12, "delete"),
])
def test_taskbar_hover_uses_console_action_for_exact_session(tmp_path, key, scope):
    """Route the real console keys without using the focused terminal.
    Parameters: tmp_path - isolated notes directory; key - console key; scope - expected action.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} key={key} scope={scope}")
    router, _ = _router(tmp_path, notes=["a"])
    router._kitty_title_provider = MagicMock(return_value="Wrong focused title")
    router._codex_tmux_provider = MagicMock(return_value="acc-wrong")
    router._review = MagicMock(active=False, preparing_open=False)
    router._review.open_for_title.return_value = (False, None, None)
    router._review.open_for_title_action.return_value = (False, None, None)
    router._notes.open_codex_instance_menu = MagicMock(return_value=(False, None, None))
    router._bind_directory = MagicMock(active=False)
    router._bind_directory.enter.return_value = (False, None, None)
    router._focused_prompt_copy_launcher = MagicMock()
    router._focused_prompt_copy_launcher.launch.side_effect = lambda **kwargs: router._arm_focused_prompt_copy(**kwargs)
    router._focused_transfer_launcher = MagicMock()
    router._stopped_batch_transfer_launcher = MagicMock()
    router._focused_prompt_history_launcher = MagicMock()
    router.set_acc_hover_target({
        "session_id": "exact", "tmux_name": "acc-correct", "title": "Shared title",
        "worktree": str(tmp_path), "kind": "codex",
    })
    if scope != "batch":
        router.route(_event(ecodes.KEY_LEFTMETA, 1))
    assert router.route(_event(key, 1)) == (False, None, None)
    if scope == "review":
        router._review.open_for_title.assert_called_once_with("Shared title", tmux_name="acc-correct")
    elif scope == "copy":
        router._focused_prompt_copy_launcher.launch.assert_called_once_with(session_id="exact", title="Shared title")
        assert router.route(_event(ecodes.KEY_LEFTMETA, 0)) == (True, None, None)
        router.set_acc_hover_target({})
        router.route(_event(ecodes.KEY_ENTER, 1))
        router._focused_prompt_copy_launcher.confirm.assert_called_once_with("Shared title", session_id="exact")
    elif scope == "transfer":
        router._focused_transfer_launcher.assert_called_once_with(session_id="exact")
    elif scope == "history":
        router._focused_prompt_history_launcher.assert_called_once_with(session_id="exact")
    elif scope == "account":
        router._notes.open_codex_instance_menu.assert_called_once_with("acc-correct")
    elif scope == "directory":
        router._bind_directory.enter.assert_called_once_with(target_path=str(tmp_path))
    elif scope == "batch":
        router._stopped_batch_transfer_launcher.assert_called_once_with()
    else:
        router._review.open_for_title_action.assert_called_once_with("Shared title", scope, tmux_name="acc-correct")
    router._kitty_title_provider.assert_not_called()
    router._codex_tmux_provider.assert_not_called()
    print(None)




def test_taskbar_hover_socket_and_clear_preserve_focused_dispatch(tmp_path):
    """Decode authenticated packets and keep close requests bound to their exact terminal.
    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    import socket
    from src.interceptor import _read_terminal_review_request

    router, _ = _router(tmp_path, notes=["a"])
    router._focused_transfer_launcher = MagicMock()
    router._review = MagicMock()
    router._review.active = False
    target = {"session_id": "id", "tmux_name": "acc-id", "title": "Shared title",
              "worktree": str(tmp_path), "kind": "codex"}
    listener, sender = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    with listener, sender:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_PASSCRED, 1)
        for packet, expected in (("bad\ninput", None), ("note-review", "note-review"),
                                 ("hover\n" + json.dumps(target), target), ("hover\nnull", {}),
                                 ("close\nacc-exact", ("close", "acc-exact")),
                                 ("close\nacc-exact\nother", None)):
            sender.send(packet.encode())
            message = _read_terminal_review_request(listener)
            assert message == expected
            if isinstance(message, dict):
                router.set_acc_hover_target(message)
                router.route(_event(ecodes.KEY_F6, 1))
            elif isinstance(message, tuple):
                router.open_acc_session_close(message[1])
        router._review.open_for_title.assert_called_once_with("acc-exact", tmux_name="acc-exact", source="taskbar")
        assert router._focused_transfer_launcher.call_args_list[0].kwargs == {"session_id": "id"}
        assert router._focused_transfer_launcher.call_args_list[1].kwargs == {}
    router.set_acc_hover_target(target)
    router._acc_hover_expiry = 0
    router.route(_event(ecodes.KEY_F6, 1))
    router._focused_transfer_launcher.assert_called_with()
    print(None)
