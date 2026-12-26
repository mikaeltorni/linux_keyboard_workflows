"""Tests for test_agent_monitor: resolve scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _hex_rgb  # noqa: F401
from tests.agent_monitor_harness import resolve_last_activity_at, resolve_tmux_session_for_agent



def test_resolve_last_activity_at_prefers_tmux_pane_write():
    agent = {
        "active_started_at": (NOW - timedelta(hours=1)).isoformat(),
        "started_at": (NOW - timedelta(hours=2)).isoformat(),
    }
    tmux_write = NOW - timedelta(seconds=12)
    resolved = resolve_last_activity_at(agent, now=NOW, tmux_last_write_at=tmux_write)
    assert resolved == tmux_write




def test_resolve_tmux_session_for_agent_matches_registry_project_and_kind():
    agent = {
        "kind": "openrouter",
        "cwd": "/home/mk/projects/demo",
        "token": "openrouter-733441-1783633685-7303",
    }
    registry = [
        {
            "kind": "openrouter",
            "project_path": "/home/mk/projects/demo",
            "tmux_name": "acc-openrouter-8206125e8f12",
            "last_opened_at": "2026-07-10T12:00:00+00:00",
        }
    ]
    session = resolve_tmux_session_for_agent(
        agent,
        registry,
        live_tmux={"acc-openrouter-8206125e8f12"},
    )
    assert session == "acc-openrouter-8206125e8f12"




def test_resolve_tmux_session_for_agent_refuses_ambiguous_project_fallback():
    """Reboot recovery must not choose one same-project instance by recency."""
    agent = {
        "kind": "codex",
        "cwd": "/home/mk/projects/demo",
    }
    registry = [
        {
            "kind": "codex",
            "project_path": "/home/mk/projects/demo",
            "tmux_name": "acc-codex-first",
            "last_opened_at": "2026-07-10T12:00:00+00:00",
        },
        {
            "kind": "codex",
            "project_path": "/home/mk/projects/demo",
            "tmux_name": "acc-codex-second",
            "last_opened_at": "2026-07-10T13:00:00+00:00",
        },
    ]

    assert resolve_tmux_session_for_agent(
        agent,
        registry,
        live_tmux={"acc-codex-first", "acc-codex-second"},
    ) is None
