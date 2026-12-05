"""Tests for deriving reviewable worktree sessions from tracker snapshots."""

from src.code_review.sessions import (
    build_review_sessions,
    match_note_ids_for_agent_title,
    match_sessions_for_title,
)
from src.code_review.models import ReviewSession


def test_idle_claude_review_recovers_registry_note_and_live_title():
    """Restarted Claude trackers omit the note id retained by their launch."""
    agent = dict(token="claude", kind="claude", active_turn=False,
                 project_path="/repo", feature_key="exact")
    registry = [dict(kind="claude", project_path="/repo", tmux_name="live",
                     summary="Improve code generation", launch_env={
                         "CODEX_AGENT_FEATURE_KEY": "exact",
                         "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "target"})]
    resolved = []
    sessions = build_review_sessions(
        [agent], registry=registry, tmux_sessions=["live"],
        in_progress_note_ids={"target"},
        tmux_titles={"live": "Improve code generation - repo-wt-task"},
        resolve_project_path=lambda row: resolved.append(row) or "/repo-wt-task",
    )
    assert [(s.note_id, s.project_path) for s in sessions] == [("target", "/repo-wt-task")]
    assert resolved[0]["review_window_title"] == "Improve code generation - repo-wt-task"
    assert "review_window_title" not in agent
    assert build_review_sessions(
        [agent], registry=registry, tmux_sessions=[], in_progress_note_ids={"target"},
    ) == []
    assert build_review_sessions(
        [agent], registry=registry, tmux_sessions=["live"], in_progress_note_ids=set(),
    ) == []


def test_focused_title_selects_one_task_not_same_folder_siblings():
    sessions = [
        ReviewSession("other", "other-note", "/home/test", "Home", "claude", 1, "Other cleanup"),
        ReviewSession("target", "target-note", "/home/test", "Home", "claude", 2, "Clean expired worktrees"),
        ReviewSession("wrong", "wrong-note", "/repo", "worktrees", "codex", 1, "Something else"),
    ]
    assert match_sessions_for_title(sessions, "Clean expired worktrees - no worktree") == [sessions[1]]
    assert match_sessions_for_title(sessions[:2], "Home") == []


def test_exact_registry_launch_wins_over_legacy_same_folder():
    agent = dict(token="target", kind="claude", project_path="/home/test",
                 feature_key="exact", active_turn=False)
    registry = [
        dict(kind="claude", project_path="/home/test", tmux_name="legacy", summary="Wrong task"),
        dict(kind="claude", project_path="/home/test", tmux_name="target", summary="Clean expired worktrees",
             launch_env={"CODEX_AGENT_FEATURE_KEY": "exact", "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note"}),
    ]
    sessions = build_review_sessions([agent], registry=registry,
                                    tmux_sessions=["legacy", "target"], in_progress_note_ids={"note"})
    assert len(sessions) == 1
    assert sessions[0].note_id == "note"
    assert sessions[0].task_description == "Clean expired worktrees"


def test_build_review_sessions_keeps_exact_worktree_and_linked_note():
    worktree = "/home/mk/projects/.worktrees/demo-feature"
    agents = [
        {
            "token": "codex-token",
            "kind": "codex",
            "active_turn": True,
            "started_at": "2026-07-10T12:00:00+00:00",
            "project_path": worktree,
            "project_name": "Demo feature",
            "instance_number": 2,
            "task_description": "Build review UI",
            "phrase_automation_note_id": "note-123",
        }
    ]
    registry = [
        {
            "id": "session-1",
            "kind": "codex",
            "project_path": worktree,
            "tmux_name": "acc-codex-session",
        }
    ]

    sessions = build_review_sessions(
        agents,
        registry=registry,
        tmux_sessions=["acc-codex-session"],
    )

    assert len(sessions) == 1
    assert sessions[0].project_path == worktree
    assert sessions[0].note_id == "note-123"
    assert sessions[0].instance_number == 2


def test_build_review_sessions_uses_resolved_task_worktree():
    root = "/home/mk/projects/demo"
    worktree = "/home/mk/projects/.worktrees/demo-review"
    agent = {
        "token": "codex-token",
        "kind": "codex",
        "active_turn": True,
        "project_path": root,
    }
    registry = [
        {
            "id": "session-1",
            "kind": "codex",
            "project_path": root,
            "tmux_name": "acc-codex-session",
        }
    ]

    sessions = build_review_sessions(
        [agent],
        registry=registry,
        tmux_sessions=["acc-codex-session"],
        resolve_project_path=lambda _agent: worktree,
    )

    assert sessions[0].project_path == worktree


def test_build_review_sessions_excludes_inactive_or_nonlive_agents():
    agents = [
        {"token": "inactive", "active_turn": False, "project_path": "/repo/a"},
        {"token": "missing-tmux", "active_turn": True, "project_path": "/repo/b", "kind": "codex"},
    ]

    assert build_review_sessions(agents, registry=[], tmux_sessions=[]) == []


def test_build_review_sessions_keeps_finished_turn_linked_to_in_progress_note():
    root = "/home/mk/projects/demo"
    agent = {
        "token": "finished-turn",
        "kind": "codex",
        "active_turn": False,
        "project_path": root,
        "phrase_automation_note_id": "note-review",
    }
    registry = [
        {
            "id": "session-review",
            "kind": "codex",
            "project_path": root,
            "tmux_name": "acc-codex-review",
        }
    ]

    sessions = build_review_sessions(
        [agent],
        registry=registry,
        tmux_sessions=["acc-codex-review"],
        in_progress_note_ids={"note-review"},
    )

    assert [session.token for session in sessions] == ["finished-turn"]
    assert sessions[0].note_id == "note-review"


def test_build_review_sessions_matches_resumed_session_by_registry_summary():
    """A resumed command can still match ACC's projectless focused title."""
    launch_root = "/home/mk/projects/installation_scripts"
    agent = {
        "token": "resumed-turn",
        "kind": "codex",
        "active_turn": False,
        "project_path": launch_root,
        "project_name": "installation_scripts",
        "feature_key": "launch-123",
        "task_description": "codex --cd /home/mk/projects/installation_scripts resume session-id",
        "phrase_automation_note_id": "note-review",
    }
    registry = [
        {
            "id": "session-review",
            "kind": "codex",
            "project_path": launch_root,
            "tmux_name": "acc-codex-review",
            "summary": "Fix broken desktop",
            "launch_env": {"CODEX_AGENT_FEATURE_KEY": "launch-123"},
        }
    ]

    sessions = build_review_sessions(
        [agent],
        registry=registry,
        tmux_sessions=["acc-codex-review"],
        in_progress_note_ids={"note-review"},
    )

    assert sessions[0].task_description == "Fix broken desktop"
    matched = match_sessions_for_title(
        sessions,
        "Fix broken desktop - linux_workspaces_setup-wt-fix-app-monitor-pins",
    )
    assert [session.token for session in matched] == ["resumed-turn"]


def test_match_note_ids_for_agent_title_matches_show_ai_title_style():
    """Full ACC AI titles and summary-only titles resolve the same note."""
    full = (
        "Show ai title for 15 seconds - phrase_automation - "
        "phrase_automation-wt-feat-done-toast-ai-title"
    )
    notes = [
        ("other", "Kitty Code Review Automation - phrase_automation - wt-a"),
        ("target", full),
        ("empty", None),
    ]
    assert match_note_ids_for_agent_title(notes, full) == ["target"]
    assert match_note_ids_for_agent_title(
        notes, "Show ai title for 15 seconds"
    ) == ["target"]


def test_match_note_ids_for_agent_title_accepts_projectless_acc_title():
    """Projectless persisted titles retain exact-summary match priority."""
    notes = [
        (
            "target",
            "Fix broken desktop - linux_workspaces_setup-wt-fix-app-monitor-pins",
        ),
        (
            "other",
            "Fix broken desktop thoroughly - other_project - "
            "other_project-wt-fix-task",
        ),
    ]

    assert match_note_ids_for_agent_title(
        notes,
        "Fix broken desktop - linux_workspaces_setup-wt-fix-app-monitor-pins",
    ) == ["target"]
    assert match_note_ids_for_agent_title(notes, "Fix broken desktop") == ["target"]


def test_match_sessions_for_title_hits_project_basename_in_ai_title():
    sessions = [
        ReviewSession(
            "a",
            "n1",
            "/home/mk/projects/phrase_automation",
            "Phrase automation",
            "codex",
            1,
            "long cli command not in title",
        ),
        ReviewSession(
            "b",
            "n2",
            "/home/mk/projects/other",
            "Other",
            "claude",
            1,
            "other task",
        ),
    ]
    matched = match_sessions_for_title(
        sessions,
        "Show ai title for 15 seconds - phrase_automation - wt-x",
    )
    assert [s.token for s in matched] == ["a"]
