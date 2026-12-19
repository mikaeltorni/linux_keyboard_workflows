"""Tests for notes overlay display formatting and layout (gi-free).

This module is a thin facade over the SRP split of tests/test_notes_display.py: tests live in tests/test_notes_display_<area>.py and shared helpers in tests/test_notes_display_support*.py. Every original top-level name is re-exported below; __test__ = False keeps pytest from collecting the re-exports twice."""

__test__ = False  # tests live in the sibling modules re-exported below

from tests.test_notes_display_support import *  # noqa: F401,F403
from tests.test_notes_display_support import _age_column, _age_start_px, _assert_project_rows_are_left_aligned_in_order, _commit_graph_counts, _footer_line_has_intact_project, _long_note, _measure_stub, _repack_footer_for_test, _split_age_pad  # noqa: F401
from tests.test_notes_display_project import *  # noqa: F401,F403
from tests.test_notes_display_format import *  # noqa: F401,F403
from tests.test_notes_display_wide import *  # noqa: F401,F403
from tests.test_notes_display_selected import *  # noqa: F401,F403
from tests.test_notes_display_deadline import *  # noqa: F401,F403
from tests.test_notes_display_notes import *  # noqa: F401,F403
from tests.test_notes_display_completion import *  # noqa: F401,F403
from tests.test_notes_display_age import *  # noqa: F401,F403
from tests.test_notes_display_pack import *  # noqa: F401,F403
from tests.test_notes_display_row import *  # noqa: F401,F403
from tests.test_notes_display_commit import *  # noqa: F401,F403
from tests.test_notes_display_misc1 import *  # noqa: F401,F403
from tests.test_notes_display_misc2 import *  # noqa: F401,F403
