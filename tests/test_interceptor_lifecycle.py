"""Lifecycle and integration tests for HotkeyInterceptor — run, event loop, multi-device.

This module is a thin facade over the SRP split of tests/test_interceptor_lifecycle.py: tests live in tests/test_interceptor_lifecycle_<area>.py and shared helpers in tests/test_interceptor_lifecycle_support*.py. Every original top-level name is re-exported below; __test__ = False keeps pytest from collecting the re-exports twice."""

__test__ = False  # tests live in the sibling modules re-exported below

from tests.test_interceptor_lifecycle_support import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_support import _order_keyboard_batch  # noqa: F401
from tests.test_interceptor_lifecycle_hotkey_interceptor_run import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_order_keyboard_batch import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_hotkey_interceptor_event_loop import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_pointer_capture_grab_retry import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_hotkey_interceptor_session_teardown import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_stalled import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_hotkey_interceptor_multiple_devices import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_media import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_misc1 import *  # noqa: F401,F403
