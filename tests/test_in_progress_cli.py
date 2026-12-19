"""Tests for the terminal-launched in-progress note bridge.

This module is a thin facade over the SRP split of tests/test_in_progress_cli.py: tests live in tests/test_in_progress_cli_<area>.py and shared helpers in tests/test_in_progress_cli_support*.py. Every original top-level name is re-exported below; __test__ = False keeps pytest from collecting the re-exports twice."""
from __future__ import annotations

__test__ = False  # tests live in the sibling modules re-exported below

from tests.test_in_progress_cli_support import *  # noqa: F401,F403
from tests.test_in_progress_cli_support import _ReloadLogger, _seed_project  # noqa: F401
from tests.test_in_progress_cli_add import *  # noqa: F401,F403
from tests.test_in_progress_cli_resolve import *  # noqa: F401,F403
from tests.test_in_progress_cli_default import *  # noqa: F401,F403
from tests.test_in_progress_cli_gtk import *  # noqa: F401,F403
from tests.test_in_progress_cli_register import *  # noqa: F401,F403
from tests.test_in_progress_cli_misc1 import *  # noqa: F401,F403
