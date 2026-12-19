"""Tests for test_interceptor_lifecycle: hotkey_interceptor_multiple_devices scenarios (moved from tests/test_interceptor_lifecycle.py)."""

from tests.test_interceptor_lifecycle_support import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_support import _order_keyboard_batch  # noqa: F401



class TestHotkeyInterceptorMultipleDevices:
    """Test suite for multi-device scenarios."""

    def test_event_loop_fan_in_from_multiple_devices(self):
        """Should fan-in events from multiple grabbed devices."""
        from evdev import ecodes  # noqa: F811

        decision = MagicMock(forward_event=True, flush_keycodes=None, binding=None)

        mock_tracker = MagicMock(handle_event=MagicMock(return_value=decision))
        ui = MagicMock()

        dev_a = MagicMock(fd=3)
        dev_a.read.return_value = [MagicMock(type=ecodes.EV_KEY, code=4, value=1)]

        dev_b = MagicMock(fd=5)
        dev_b.read.return_value = [MagicMock(type=ecodes.EV_KEY, code=5, value=1)]

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=mock_tracker,
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        # First select returns fd 3, second returns fd 5
        with patch("select.select", side_effect=iter([([3], [], []), ([5], [], []), ([], [], [])])):
            interceptor._event_loop([dev_a, dev_b], ui)

        assert ui.write.call_count == 2
