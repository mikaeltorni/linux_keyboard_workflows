"""Tests for test_interceptor_lifecycle: pointer_capture_grab_retry scenarios (moved from tests/test_interceptor_lifecycle.py)."""

from tests.test_interceptor_lifecycle_support import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_support import _order_keyboard_batch  # noqa: F401



class TestPointerCaptureGrabRetry:
    """Reopening a § menu must survive the async release of the last capture."""

    @staticmethod
    def _make_interceptor(pointer_finder):
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            pointer_finder=pointer_finder,
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )
        interceptor.POINTER_CAPTURE_RETRY_SECONDS = 0.5
        interceptor.POINTER_CAPTURE_RETRY_INTERVAL_SECONDS = 0.001
        return interceptor

    def test_capture_retries_until_previous_release_frees_the_device(self):
        """A grab racing the previous capture's async ungrab must retry, not die."""
        pointer = MagicMock(fd=9, path="/dev/input/event9")
        pointer_finder = MagicMock()
        # First attempt loses the race (EBUSY -> no devices); a retry wins.
        pointer_finder.find_pointers_at_paths.return_value = []
        pointer_finder.find_pointers.side_effect = [[], [], [pointer]]
        interceptor = self._make_interceptor(pointer_finder)
        interceptor._known_pointer_paths = ["/dev/input/event9"]
        interceptor._pointer_capture_requested = True

        with patch("src.interceptor.UInput", return_value=MagicMock()), patch.object(
            interceptor, "_build_uinput_capabilities", return_value={}
        ):
            interceptor._capture_pointers_in_background(
                interceptor._pointer_capture_generation, {"/dev/input/event3"}
            )

        pending = interceptor._take_pending_pointer_capture()
        assert pending is not None
        assert pending.devices == [pointer]
        pointer_finder.find_pointers_at_paths.assert_called_once_with(
            ["/dev/input/event9"], exclude_paths={"/dev/input/event3"}
        )
        assert pointer_finder.find_pointers.call_count == 3

    def test_empty_cached_paths_fall_back_to_a_full_scan(self):
        """A stale/empty discovery cache must not leave the wheel permanently dead."""
        pointer = MagicMock(fd=9, path="/dev/input/event9")
        pointer_finder = MagicMock()
        pointer_finder.find_pointers.return_value = [pointer]
        interceptor = self._make_interceptor(pointer_finder)
        interceptor._known_pointer_paths = []
        interceptor._pointer_capture_requested = True

        with patch("src.interceptor.UInput", return_value=MagicMock()), patch.object(
            interceptor, "_build_uinput_capabilities", return_value={}
        ):
            interceptor._capture_pointers_in_background(
                interceptor._pointer_capture_generation, set()
            )

        pending = interceptor._take_pending_pointer_capture()
        assert pending is not None and pending.devices == [pointer]
        pointer_finder.find_pointers_at_paths.assert_not_called()

    def test_empty_capture_rearms_while_the_menu_stays_open(self):
        """A failed grab must be retried without requiring a menu reopen."""
        pointer_finder = MagicMock()
        pointer_finder.find_pointers.return_value = []
        interceptor = self._make_interceptor(pointer_finder)
        interceptor.POINTER_CAPTURE_RETRY_SECONDS = 0
        interceptor._pointer_capture_requested = True
        interceptor._pointer_capture_attempted = True
        generation = interceptor._pointer_capture_generation

        with patch.object(interceptor, "_signal_external_edit_wakeup"):
            interceptor._capture_pointers_in_background(generation, set())

        assert interceptor._take_pending_pointer_capture() is None
        assert interceptor._pointer_capture_attempted is False
        pointer_finder.find_pointers.assert_called_once_with(exclude_paths=set())

    def test_retry_stops_once_the_menu_closes(self):
        """A cancelled capture request must stop retrying instead of spinning."""
        pointer_finder = MagicMock()
        pointer_finder.find_pointers.return_value = []
        interceptor = self._make_interceptor(pointer_finder)
        generation = interceptor._pointer_capture_generation
        interceptor._pointer_capture_requested = False  # menu already closed

        interceptor._capture_pointers_in_background(generation, set())

        assert interceptor._take_pending_pointer_capture() is None
        pointer_finder.find_pointers.assert_called_once_with(exclude_paths=set())
