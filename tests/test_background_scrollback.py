"""Verify Phrase Automation delegates background preservation to its owner."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_app_window_uses_shared_preservation():
    """Preserve diagnostics on starts and reloads without changing notes.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    source = (ROOT / "src/phrase_automation_tmux_supervisor.sh").read_text()
    assert 'tmux-background-output' in source
    assert 'scrollback/app' in source
    assert '--archive-dir' in source
    assert source.count('start_recorded_app ||') == 2
    assert 'tmux respawn-window -k' not in source
    print(None)
