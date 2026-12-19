"""Tests for test_interceptor_lifecycle: order_keyboard_batch scenarios (moved from tests/test_interceptor_lifecycle.py)."""

from tests.test_interceptor_lifecycle_support import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_support import _order_keyboard_batch  # noqa: F401



class TestOrderKeyboardBatch:
    """Modifier presses in one evdev batch must be observed before other keys."""

    def test_modifier_press_moved_before_delete_in_same_batch(self):
        from evdev import ecodes  # noqa: F811

        delete = MagicMock(type=ecodes.EV_KEY, code=ecodes.KEY_DELETE, value=1)
        shift = MagicMock(type=ecodes.EV_KEY, code=ecodes.KEY_LEFTSHIFT, value=1)
        ordered = _order_keyboard_batch([delete, shift])
        assert [event.code for event in ordered] == [
            ecodes.KEY_LEFTSHIFT,
            ecodes.KEY_DELETE,
        ]

    def test_accepts_evdev_style_generator_batches(self):
        from evdev import ecodes  # noqa: F811

        delete = MagicMock(type=ecodes.EV_KEY, code=ecodes.KEY_DELETE, value=1)
        shift = MagicMock(type=ecodes.EV_KEY, code=ecodes.KEY_LEFTSHIFT, value=1)

        def read_batch():
            yield delete
            yield shift

        ordered = _order_keyboard_batch(read_batch())
        assert [event.code for event in ordered] == [
            ecodes.KEY_LEFTSHIFT,
            ecodes.KEY_DELETE,
        ]

    def test_event_loop_handles_modifier_press_before_delete_in_one_read(self):
        from evdev import ecodes  # noqa: F811

        delete = MagicMock(type=ecodes.EV_KEY, code=ecodes.KEY_DELETE, value=1)
        shift = MagicMock(type=ecodes.EV_KEY, code=ecodes.KEY_LEFTSHIFT, value=1)
        call_order: list[int] = []

        def track(event):
            call_order.append(event.code)
            return MagicMock(forward_event=False, flush_keycodes=None, binding=None)

        mock_tracker = MagicMock()
        mock_tracker.handle_event.side_effect = track
        dev = MagicMock()
        dev.fd = 3
        dev.read.return_value = [delete, shift]

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=mock_tracker,
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        with patch("select.select", side_effect=iter([([3], [], []), ([], [], [])])):
            interceptor._event_loop([dev], MagicMock())

        assert call_order == [ecodes.KEY_LEFTSHIFT, ecodes.KEY_DELETE]
