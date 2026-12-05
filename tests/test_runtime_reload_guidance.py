"""Direct checks for the documented reload and notes-protection contract."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_runtime_reload_is_authorized_without_notes_edit_approval():
    """Keep ordinary lifecycle delivery distinct from agent-authored notes edits.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    guidance = (ROOT / "AGENTS.md").read_text()
    assert "Routine runtime reloads are authorized by the implementation request" in guidance
    assert "Do not stop a feature or block its goal pending reload approval" in guidance
    assert "configured startup pull, session seeding, and shutdown/pre-commit flush" in guidance
    assert "never author, migrate, normalize, or repair note contents" in guidance
    assert "unless the user explicitly requests that exact change" in guidance
    print(None)


def test_runtime_reload_retains_background_output_and_other_sessions():
    """Document the installed app-only preservation helper as the reload entrypoint.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    guidance = (ROOT / "AGENTS.md").read_text().split("# Runtime Verification", 1)[1]
    assert "tmux-background-output start --target phrase_automation:app" in guidance
    assert '--archive-dir "$LIVE/.log/scrollback/app" --cwd "$LIVE"' in guidance
    assert "tmux respawn-window -k" not in guidance
    assert "Do NOT use `systemctl --user restart phrase-automation-tmux.service`" in guidance
    assert "Do NOT set `PHRASE_AUTOMATION_ACTIVE_WORKTREE`" in guidance
    print(None)
