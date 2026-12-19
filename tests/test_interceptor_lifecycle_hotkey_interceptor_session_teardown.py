"""Tests for test_interceptor_lifecycle: hotkey_interceptor_session_teardown scenarios (moved from tests/test_interceptor_lifecycle.py)."""

from tests.test_interceptor_lifecycle_support import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_support import _order_keyboard_batch  # noqa: F401



class TestHotkeyInterceptorSessionTeardown:
    """A device session must release held keys before its uinput closes."""

    def test_release_held_keys_runs_on_topology_change(self):
        """A session that ends mid-keypress releases held keys through uinput."""
        from evdev import ecodes  # noqa: F811

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        captured = {}

        def fake_event_loop(keyboards, ui, watched_paths=None):
            # Simulate a key press forwarded to the OS, then a hotplug tearing
            # the session down before the release arrives.
            interceptor._forward_key_event(ui, MagicMock(code=ecodes.KEY_E, value=1))
            captured["ui"] = ui
            raise KeyboardTopologyChangedError("device removed")

        fake_ui = MagicMock()
        with (
            patch("src.interceptor.UInput", return_value=fake_ui) as uinput_ctor,
            patch.object(interceptor, "_input_device_paths", return_value=set()),
            patch.object(interceptor, "_register_caps_lock_reader"),
            patch.object(interceptor, "_build_uinput_capabilities", return_value={}),
            patch.object(interceptor, "_event_loop", side_effect=fake_event_loop),
            pytest.raises(KeyboardTopologyChangedError),
        ):
            interceptor._run_device_session([MagicMock(fd=3)])

        fake_ui.write.assert_any_call(ecodes.EV_KEY, ecodes.KEY_E, 0)
        assert interceptor._held_keycodes == set()
        assert uinput_ctor.call_count == 2
