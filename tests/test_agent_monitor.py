"""Tests for the tmux-backed agent monitor prototype.

This module is a thin facade over the SRP split of tests/test_agent_monitor.py: tests live in tests/test_agent_monitor_<area>.py and shared helpers in tests/test_agent_monitor_support*.py. Every original top-level name is re-exported below; __test__ = False keeps pytest from collecting the re-exports twice."""
from __future__ import annotations

__test__ = False  # tests live in the sibling modules re-exported below

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _clear_attention_pulses, _hex_rgb  # noqa: F401
from tests.test_agent_monitor_monitor import *  # noqa: F401,F403
from tests.test_agent_monitor_format import *  # noqa: F401,F403
from tests.test_agent_monitor_update import *  # noqa: F401,F403
from tests.test_agent_monitor_runner import *  # noqa: F401,F403
from tests.test_agent_monitor_project import *  # noqa: F401,F403
from tests.test_agent_monitor_exact import *  # noqa: F401,F403
from tests.test_agent_monitor_resolve import *  # noqa: F401,F403
from tests.test_agent_monitor_live import *  # noqa: F401,F403
from tests.test_agent_monitor_grok import *  # noqa: F401,F403
from tests.test_agent_monitor_map_tracker_agents_stale import *  # noqa: F401,F403
from tests.test_agent_monitor_map_tracker_agents_inactive import *  # noqa: F401,F403
from tests.test_agent_monitor_map_tracker_agents_blocked import *  # noqa: F401,F403
from tests.test_agent_monitor_interrupted import *  # noqa: F401,F403
from tests.test_agent_monitor_notify import *  # noqa: F401,F403
from tests.test_agent_monitor_misc1 import *  # noqa: F401,F403
from tests.test_agent_monitor_misc2 import *  # noqa: F401,F403
