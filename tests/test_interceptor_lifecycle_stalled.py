"""Tests for test_interceptor_lifecycle: stalled scenarios (moved from tests/test_interceptor_lifecycle.py)."""

from tests.test_interceptor_lifecycle_support import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_support import _order_keyboard_batch  # noqa: F401



def test_stalled_input_loop_releases_keyboard_and_pointer_grabs():
    """A blocked hotkey callback must not keep physical input grabbed indefinitely."""
    from evdev import ecodes

    entered = threading.Event()
    resume = threading.Event()
    keyboard_released = threading.Event()
    pointer_released = threading.Event()
    keyboard = MagicMock(fd=3, path="/dev/input/event3")
    keyboard.ungrab.side_effect = keyboard_released.set
    keyboard.read.return_value = [
        MagicMock(type=ecodes.EV_KEY, code=ecodes.KEY_A, value=1)
    ]
    pointer = MagicMock(fd=4, path="/dev/input/event4")
    pointer.ungrab.side_effect = pointer_released.set
    capture = PointerCapture(devices=[pointer], ui=MagicMock())

    def blocked_handler(_event):
        entered.set()
        assert resume.wait(2), "the test did not release the blocked handler"
        return MagicMock(forward_event=True, flush_keycodes=None, binding=None)

    tracker = MagicMock(handle_event=blocked_handler, wheel_capture_active=True)
    interceptor = HotkeyInterceptor(
        keyboard_finder=MagicMock(),
        hotkey_handler=MagicMock(),
        settings=MagicMock(),
        keystroke_emitter=MagicMock(),
        sequence_tracker=tracker,
        section_keycode_resolver=MagicMock(),
        translator=MagicMock(),
        logger=MagicMock(),
    )
    interceptor.INPUT_STALL_TIMEOUT_SECONDS = 0.05
    interceptor.INPUT_STALL_CHECK_SECONDS = 0.01
    interceptor._held_keycodes.add(ecodes.KEY_LEFTSHIFT)
    errors = []
    relay = MagicMock()

    def record_relay_write(*_args):
        assert keyboard_released.is_set()
        assert pointer_released.is_set()

    relay.write.side_effect = record_relay_write

    def run_loop():
        try:
            interceptor._event_loop([keyboard], relay, watched_paths=set())
        except KeyboardTopologyChangedError as error:
            errors.append(error)

    with (
        patch.object(interceptor, "_sync_pointer_capture", return_value=capture),
        patch.object(interceptor, "_input_device_paths", return_value=set()),
        patch("src.interceptor.select.select", side_effect=[([3], [], []), OSError("stop")]),
    ):
        worker = threading.Thread(target=run_loop, daemon=True)
        worker.start()
        try:
            assert entered.wait(1)
            assert keyboard_released.wait(1)
            assert pointer_released.wait(1)
        finally:
            resume.set()
            worker.join(timeout=2)
    assert not worker.is_alive()
    assert len(errors) == 1
    assert isinstance(errors[0], InputForwardingStalledError)
    relay.write.assert_called_once_with(ecodes.EV_KEY, ecodes.KEY_LEFTSHIFT, 0)
