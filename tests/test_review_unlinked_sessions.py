"""Regress finished direct launches disappearing from focused-window review."""

from copy import deepcopy
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.code_review.controller import CodeReviewController
from src.code_review.models import ReviewWorkspace
from src.code_review.sessions import build_review_sessions, match_sessions_for_title


TITLE = "Restore cursor pointer - linux_window_selection_indicator_fix-restore-pointer ·2"
WORKTREE = "/home/mk/projects/.worktrees/linux_window_selection_indicator/linux_window_selection_indicator_fix-restore-pointer"
TMUX = "acc-codex-68758d42fec5"


@pytest.fixture
def direct_launch():
    """Reproduce the reported terminal's completed, unlinked launch metadata.

    Parameters: none.
    Returns: independent tracker agent and exact registered launch.
    """
    print("parameters=none")
    agent = {
        "token": "codex-3201941-1791545816-20304", "kind": "codex",
        "project_path": "/home/mk/projects/installation_scripts",
        "project_name": "Installation scripts", "active_turn": False,
        "feature_key": "launch-3195356-1791545809026910247",
        "phrase_automation_note_id": "", "instance_number": "4",
    }
    entry = {
        "id": "68758d42fec543c68a29582948603087", "kind": "codex",
        "project_path": agent["project_path"], "tmux_name": TMUX,
        "summary": "Restore cursor pointer",
        "runtime_session_id": "01a12073-d1aa-7ee3-8668-35e6dc0d075c",
        "launch_env": {"CODEX_AGENT_FEATURE_KEY": agent["feature_key"],
                       "CODEX_HOME": "/home/mk/.codex"},
    }
    result = agent, entry
    print(result)
    return result


@pytest.mark.parametrize("kind,active", [("codex", False), ("claude", False),
                                         ("grok", False), ("codex", True)])
def test_direct_live_launch_remains_reviewable(direct_launch, kind, active):
    """Keep finished direct launches and resolve only their owned task worktree.

    Parameters: direct_launch - fresh launch fixture; kind - harness; active - turn activity.
    Returns: None.
    """
    print(f"direct_launch={direct_launch} kind={kind} active={active}")
    agent, entry = direct_launch
    agent.update(kind=kind, active_turn=active)
    entry["kind"] = kind
    before = deepcopy((agent, entry))
    resolver = MagicMock(return_value=WORKTREE)
    sessions = build_review_sessions(
        [agent], registry=[entry], tmux_sessions=[TMUX],
        resolve_project_path=resolver, tmux_titles={TMUX: TITLE},
    )
    assert [(s.token, s.note_id, s.project_path, s.source_project_path) for s in sessions] == [
        (agent["token"], "", WORKTREE, "/home/mk/projects/installation_scripts")
    ]
    assert match_sessions_for_title(sessions, TITLE) == sessions
    resolver.assert_called_once()
    assert resolver.call_args.args[0]["review_window_title"] == TITLE
    assert resolver.call_args.args[0]["runtime_session_id"] == entry["runtime_session_id"]
    assert (agent, entry) == before
    print(None)


@pytest.mark.parametrize("rejected", ["nonlive", "wrong-feature", "wrong-kind",
                                       "wrong-project", "missing-token", "ambiguous"])
def test_direct_idle_review_requires_exact_live_launch(direct_launch, rejected):
    """Reject stale or mismatched ownership without altering cached metadata.

    Parameters: direct_launch - fresh launch fixture; rejected - ownership failure class.
    Returns: None.
    """
    print(f"direct_launch={direct_launch} rejected={rejected}")
    agent, entry = direct_launch
    entries = [entry]
    live = [TMUX]
    if rejected == "nonlive":
        live = []
    elif rejected == "wrong-feature":
        entry["launch_env"]["CODEX_AGENT_FEATURE_KEY"] = "another-launch"
    elif rejected == "wrong-kind":
        entry["kind"] = "claude"
    elif rejected == "wrong-project":
        entry["project_path"] = "/other-repo"
    elif rejected == "missing-token":
        agent["token"] = ""
    elif rejected == "ambiguous":
        entries.append({**deepcopy(entry), "id": "sibling", "tmux_name": "acc-sibling"})
        live.append("acc-sibling")
    before = deepcopy((agent, entries))
    resolver = MagicMock(return_value=WORKTREE)
    assert build_review_sessions(
        [agent], registry=entries, tmux_sessions=live, resolve_project_path=resolver,
    ) == []
    assert (agent, entries) == before
    resolver.assert_not_called()
    print(None)


def test_idle_linked_note_still_requires_in_progress_membership(direct_launch):
    """Preserve exclusion of archived or completed linked notes.

    Parameters: direct_launch - fresh launch fixture.
    Returns: None.
    """
    print(f"direct_launch={direct_launch}")
    agent, entry = direct_launch
    entry["launch_env"]["PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID"] = "linked-note"
    assert build_review_sessions([agent], registry=[entry], tmux_sessions=[TMUX]) == []
    sessions = build_review_sessions(
        [agent], registry=[entry], tmux_sessions=[TMUX], in_progress_note_ids={"linked-note"},
    )
    assert [s.note_id for s in sessions] == ["linked-note"]
    print(None)


def test_reported_title_opens_focused_review_without_gui_or_notes_edits(direct_launch):
    """Route the screenshot title to its exact checkout through the public controller.

    Parameters: direct_launch - fresh launch fixture.
    Returns: None.
    """
    print(f"direct_launch={direct_launch}")
    agent, entry = direct_launch
    sessions = build_review_sessions(
        [agent], registry=[entry], tmux_sessions=[TMUX],
        resolve_project_path=MagicMock(return_value=WORKTREE), tmux_titles={TMUX: TITLE},
    )
    queued = []
    repository = MagicMock()
    repository.load_completion_workspace.return_value = ReviewWorkspace(
        root=Path(WORKTREE), branch="fix/restore-pointer", files=(), worktrees=(),
    )
    state = MagicMock()
    state.load.return_value = None
    controller = CodeReviewController(
        overlay=MagicMock(), session_provider=lambda: sessions,
        state_store=state, repository=repository, submit=queued.append,
        focused_window_center_provider=lambda: None,
    )
    assert controller.open_for_title(TITLE) == (False, None, None)
    queued.pop(0)()
    assert [s.token for s in controller.sessions] == [agent["token"]]
    assert controller.sessions[0].project_path == WORKTREE
    assert controller.loading is True
    while queued:
        queued.pop(0)()
    repository.load_completion_workspace.assert_called_once_with(Path(WORKTREE))
    assert controller.workspace.root == Path(WORKTREE)
    controller.close()
    queued.clear()
    repository.reset_mock()
    controller.open_for_title("Unrelated terminal - no worktree")
    while queued:
        queued.pop(0)()
    assert controller.sessions == []
    repository.load_completion_workspace.assert_not_called()
    controller.close()
    print(None)
