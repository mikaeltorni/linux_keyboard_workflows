"""Tests for the categorized F1 hotkey help catalog and its paging.

This module is a thin facade over the SRP split of tests/test_notes_help.py: tests live in tests/test_notes_help_<area>.py and shared helpers in tests/test_notes_help_support*.py. Every original top-level name is re-exported below; __test__ = False keeps pytest from collecting the re-exports twice."""
from __future__ import annotations

__test__ = False  # tests live in the sibling modules re-exported below

from tests.test_notes_help_support import *  # noqa: F401,F403
from tests.test_notes_help_support import _COLUMNS  # noqa: F401
from tests.test_notes_help_catalog import *  # noqa: F401,F403
from tests.test_notes_help_task import *  # noqa: F401,F403
from tests.test_notes_help_agent import *  # noqa: F401,F403
from tests.test_notes_help_git import *  # noqa: F401,F403
from tests.test_notes_help_project import *  # noqa: F401,F403
from tests.test_notes_help_misc1 import *  # noqa: F401,F403
from tests.test_notes_help_misc2 import *  # noqa: F401,F403
