"""Contract tests for the notes-monolith breakdown.

``src/hotkey/notes_mode.py`` is being split into focused component modules.
Every extracted helper must stay importable from ``notes_mode`` under its
original name and must be the *same object* as the one in its new home, so
existing call sites — and tests that monkeypatch ``notes_mode.<helper>`` —
keep working unchanged.

Each new component module adds its names to ``COMPONENT_REEXPORTS`` below.


This module is a thin facade over the SRP split of tests/test_notes_mode_components.py: tests live in tests/test_notes_mode_components_<area>.py and shared helpers in tests/test_notes_mode_components_support*.py. Every original top-level name is re-exported below; __test__ = False keeps pytest from collecting the re-exports twice."""
from __future__ import annotations

__test__ = False  # tests live in the sibling modules re-exported below

from tests.test_notes_mode_components_support import *  # noqa: F401,F403
from tests.test_notes_mode_components_support import _assert_owned_by, _cases, _controller_methods  # noqa: F401
from tests.test_notes_mode_components_selection import *  # noqa: F401,F403
from tests.test_notes_mode_components_agent import *  # noqa: F401,F403
from tests.test_notes_mode_components_misc1 import *  # noqa: F401,F403
from tests.test_notes_mode_components_misc2 import *  # noqa: F401,F403
