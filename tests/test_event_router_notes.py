"""Tests for opening and driving the § notes overlay through the EventRouter.

This module is a thin facade over the SRP split of tests/test_event_router_notes.py: tests live in tests/test_event_router_notes_<area>.py and shared helpers in tests/test_event_router_notes_support*.py. Every original top-level name is re-exported below; __test__ = False keeps pytest from collecting the re-exports twice."""

__test__ = False  # tests live in the sibling modules re-exported below

from tests.test_event_router_notes_support import *  # noqa: F401,F403
from tests.test_event_router_notes_support import _RecordingOverlay, _button_event, _event, _format_history_timestamp, _router, _router_with_chars, _tag_note_with_repo_project, _wheel_event  # noqa: F401
from tests.test_event_router_notes_browse import *  # noqa: F401,F403
from tests.test_event_router_notes_section import *  # noqa: F401,F403
from tests.test_event_router_notes_terminal import *  # noqa: F401,F403
from tests.test_event_router_notes_review import *  # noqa: F401,F403
from tests.test_event_router_notes_alt import *  # noqa: F401,F403
from tests.test_event_router_notes_wheel import *  # noqa: F401,F403
from tests.test_event_router_notes_focused import *  # noqa: F401,F403
from tests.test_event_router_notes_cancel import *  # noqa: F401,F403
from tests.test_event_router_notes_prompt import *  # noqa: F401,F403
from tests.test_event_router_notes_wakeup import *  # noqa: F401,F403
from tests.test_event_router_notes_console import *  # noqa: F401,F403
from tests.test_event_router_notes_taskbar import *  # noqa: F401,F403
from tests.test_event_router_notes_misc1 import *  # noqa: F401,F403
from tests.test_event_router_notes_misc2 import *  # noqa: F401,F403
