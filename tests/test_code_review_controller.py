"""Keyboard navigation and input-safety tests for the code-review controller.

This module is a thin facade over the SRP split of tests/test_code_review_controller.py: tests live in tests/test_code_review_controller_<area>.py and shared helpers in tests/test_code_review_controller_support*.py. Every original top-level name is re-exported below; __test__ = False keeps pytest from collecting the re-exports twice."""
from __future__ import annotations

__test__ = False  # tests live in the sibling modules re-exported below

from tests.test_code_review_controller_support import *  # noqa: F401,F403
from tests.test_code_review_controller_support import _Overlay, _Repository, _State, _archive_controller, _controller, _editor_checkout, _paged_workspace, _workspace, _wrapped_workspace  # noqa: F401
from tests.test_code_review_controller_review import *  # noqa: F401,F403
from tests.test_code_review_controller_present import *  # noqa: F401,F403
from tests.test_code_review_controller_open import *  # noqa: F401,F403
from tests.test_code_review_controller_note import *  # noqa: F401,F403
from tests.test_code_review_controller_empty import *  # noqa: F401,F403
from tests.test_code_review_controller_side import *  # noqa: F401,F403
from tests.test_code_review_controller_held import *  # noqa: F401,F403
from tests.test_code_review_controller_section import *  # noqa: F401,F403
from tests.test_code_review_controller_taskbar import *  # noqa: F401,F403
from tests.test_code_review_controller_push import *  # noqa: F401,F403
from tests.test_code_review_controller_misc1 import *  # noqa: F401,F403
