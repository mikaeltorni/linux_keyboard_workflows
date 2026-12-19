"""Tests for per-project unpushed counts and push planning helpers.

This module is a thin facade over the SRP split of tests/test_project_unpushed.py: tests live in tests/test_project_unpushed_<area>.py and shared helpers in tests/test_project_unpushed_support*.py. Every original top-level name is re-exported below; __test__ = False keeps pytest from collecting the re-exports twice."""
from __future__ import annotations

__test__ = False  # tests live in the sibling modules re-exported below

from tests.test_project_unpushed_support import *  # noqa: F401,F403
from tests.test_project_unpushed_support import _candidate, _git_runner, _init_local_branch_repo, _init_repo_with_upstream, _visibility_only_runner  # noqa: F401
from tests.test_project_unpushed_local import *  # noqa: F401,F403
from tests.test_project_unpushed_off import *  # noqa: F401,F403
from tests.test_project_unpushed_compute import *  # noqa: F401,F403
from tests.test_project_unpushed_cache import *  # noqa: F401,F403
from tests.test_project_unpushed_branch import *  # noqa: F401,F403
from tests.test_project_unpushed_push import *  # noqa: F401,F403
from tests.test_project_unpushed_build import *  # noqa: F401,F403
from tests.test_project_unpushed_format import *  # noqa: F401,F403
from tests.test_project_unpushed_visibility import *  # noqa: F401,F403
from tests.test_project_unpushed_current import *  # noqa: F401,F403
from tests.test_project_unpushed_misc1 import *  # noqa: F401,F403
