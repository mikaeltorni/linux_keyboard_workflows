"""Placement behavior for the GTK overlay helper.

This module is a thin facade over the SRP split of tests/test_overlay_helper_placement.py: tests live in tests/test_overlay_helper_placement_<area>.py and shared helpers in tests/test_overlay_helper_placement_support*.py. Every original top-level name is re-exported below; __test__ = False keeps pytest from collecting the re-exports twice."""

__test__ = False  # tests live in the sibling modules re-exported below

from tests.test_overlay_helper_placement_support import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_support import _assert_all_moves_keep_monitor_center, _assert_final_placement_matches_window, _assert_top_center_placement, _expected_centered_move, _load_overlay_helper, _make_reusable_overlay, _set_gdk_monitor_at_point, _window_center_at_move  # noqa: F401
from tests.test_overlay_helper_placement_center import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_show import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_update import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_top import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_ensure import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_history import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_review import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_misc1 import *  # noqa: F401,F403
