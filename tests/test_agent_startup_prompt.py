"""Notes startup ordering checks; run with pytest tests/test_agent_startup_prompt.py."""

from types import SimpleNamespace

import pytest

from src.hotkey.notes_mode_agent_launch import NotesAgentLaunchMixin
from src.hotkey.notes_agent_launch import _worktree_agent_prompt, _wip_worktree_prompt


@pytest.mark.parametrize("cli", ["ca", "cca", "ga", "oa", "na", "qa", "oca", "cla"])
def test_notes_launch_requires_checkout_before_planning(cli):
    """Put explicit startup ordering into each Notes harness's prompt argument.

    Parameters: cli - configured Notes harness command.
    Returns: None.
    """
    print(f"cli={cli}")
    receiver = SimpleNamespace(_launch_harness_for_model=lambda cli, model: cli,
                              _model_option_for_selection=lambda cli, model: None)
    argv = NotesAgentLaunchMixin._build_agent_argv(receiver, cli, None, None,
                                                 "$debug\n\nFix the reported failure", ("/tmp/image.png",))
    assert argv[:-1] == [cli, "--image", "/tmp/image.png"]
    prompt = argv[-1]
    assert prompt.startswith("$debug\n\nFix the reported failure")
    assert "before detailed planning" in prompt
    assert "immediately" in prompt
    assert "ACC_WORKFLOW_FILE" in prompt
    assert "read-only" in prompt
    assert "existing" in prompt
    print(None)


def test_existing_worktree_prompts_verify_checkout_before_plan(monkeypatch):
    """Continue an assigned worktree without retired skills or another checkout.

    Parameters: monkeypatch - isolated Git probe fixture.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    monkeypatch.setattr("src.hotkey.notes_agent_launch._git_lines", lambda args: ["fix/current"])
    for prompt in (_worktree_agent_prompt("/work/task"), _wip_worktree_prompt("/work/task")):
        assert "/work/task" in prompt
        assert "fix/current" in prompt
        assert "before detailed planning" in prompt
        assert "do not create another" in prompt.lower()
        assert "general-programming-guidelines" not in prompt
    print(None)
