# Background scrollback integration

Run `.venv/bin/python -m pytest tests/test_background_scrollback.py tests/test_tmux_supervisor.py tests/test_tmux_autostart.py`
from a checkout with its configured environment. The task worktree uses the live
checkout's virtualenv. The supervisor fake recorder delegates to fake tmux only;
no desktop windows or notes are modified.

The app delegates both new-window startup and stale-runner replacement to the
shared recorder (test_app_window_uses_shared_preservation). Existing supervisor
tests retain transient-failure retries, canonical live-checkout ownership,
worktree environment handling and shell-window preservation. Exact archival
fidelity and memory bounds use the shared framework's private-server tests.
