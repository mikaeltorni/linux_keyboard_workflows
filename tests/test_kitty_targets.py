"""Tests for finding the kitty windows of a tmux session."""

from unittest.mock import MagicMock

from src.notes.kitty_targets import resolve_kitty_targets_for_tmux


def test_resolve_kitty_targets_for_tmux_uses_client_environ():
    def run(argv, **_kwargs):
        result = MagicMock()
        result.returncode = 0
        # list-clients for session acc-x returns pid 42
        if "list-clients" in argv:
            result.stdout = "42\n"
        else:
            result.stdout = ""
        result.stderr = ""
        return result

    targets = resolve_kitty_targets_for_tmux(
        {"note-1": "acc-x"},
        run=run,
        which=lambda name: f"/bin/{name}",
        environ_for=lambda pid: {
            "KITTY_WINDOW_ID": "7",
            "KITTY_LISTEN_ON": "unix:@agent-command-center-kitty-99",
        }
        if pid == 42
        else {},
    )
    assert len(targets) == 1
    assert targets[0].note_id == "note-1"
    assert targets[0].window_id == "7"
    assert targets[0].listen_on == "unix:@agent-command-center-kitty-99"
