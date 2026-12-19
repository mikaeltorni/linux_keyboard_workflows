"""Workspace assignment, placement, startup recovery, and cleanup tests.

This module is a thin facade over the SRP split of tests/test_project_workspaces.py: tests live in tests/test_project_workspaces_<area>.py and shared helpers in tests/test_project_workspaces_support*.py. Every original top-level name is re-exported below; __test__ = False keeps pytest from collecting the re-exports twice."""
from __future__ import annotations

__test__ = False  # tests live in the sibling modules re-exported below

from tests.test_project_workspaces_support import *  # noqa: F401,F403
from tests.test_project_workspaces_support import _FakeDesktop, _XDOTOOL, _controller, _default_agent_launcher, _event, _project_note_controller  # noqa: F401
from tests.test_project_workspaces_project import *  # noqa: F401,F403
from tests.test_project_workspaces_fresh import *  # noqa: F401,F403
from tests.test_project_workspaces_recovered import *  # noqa: F401,F403
from tests.test_project_workspaces_ctrl import *  # noqa: F401,F403
from tests.test_project_workspaces_place import *  # noqa: F401,F403
from tests.test_project_workspaces_startup import *  # noqa: F401,F403
from tests.test_project_workspaces_app import *  # noqa: F401,F403
from tests.test_project_workspaces_done import *  # noqa: F401,F403
from tests.test_project_workspaces_misc1 import *  # noqa: F401,F403
