"""Tests for test_interceptor_lifecycle: hotkey_interceptor_run scenarios (moved from tests/test_interceptor_lifecycle.py)."""

from tests.test_interceptor_lifecycle_support import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_support import _order_keyboard_batch  # noqa: F401



class TestHotkeyInterceptorRun:
    """Test suite for run — integration-style tests."""

    def test_run_builds_uinput_and_starts_event_loop(self):
        """run should build capabilities, resolve codes, and start the event loop."""
        from evdev import ecodes  # noqa: F811

        dev = MagicMock()
        dev.fd = 3
        dev.capabilities.return_value = {1: [ecodes.KEY_A]}
        dev.path = "/dev/input/event0"
        dev.name = "Test Keyboard"

        mock_keyboard_finder = MagicMock(find_keyboards=MagicMock(return_value=[dev]))
        mock_settings = MagicMock(
            get_section_keycodes=MagicMock(return_value=[96]),
            get_bindings=MagicMock(return_value=[]),
        )
        mock_resolver = MagicMock(
            pre_device_candidates=MagicMock(return_value=[96]),
            resolve_for_device=MagicMock(return_value=[96]),
            codes_to_names=MagicMock(return_value=["Backspace"]),
        )

        interceptor = HotkeyInterceptor(
            keyboard_finder=mock_keyboard_finder,
            hotkey_handler=MagicMock(),
            settings=mock_settings,
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=mock_resolver,
            translator=MagicMock(),
        )

        # Patch _event_loop so it doesn't actually block forever
        with patch.object(interceptor, "_event_loop") as mock_loop:
            interceptor.run()

        mock_keyboard_finder.find_keyboards.assert_called_once_with(preferred_keycodes=[96])
        mock_loop.assert_called_once()

    def test_run_does_not_regrab_devices_after_input_stall(self):
        """A stalled relay exits so the runner can restart it with a clean session."""
        keyboard = MagicMock(path="/dev/input/event3", name="Test Keyboard", fd=3)
        finder = MagicMock(find_keyboards=MagicMock(return_value=[keyboard]))
        interceptor = HotkeyInterceptor(
            keyboard_finder=finder,
            hotkey_handler=MagicMock(),
            settings=MagicMock(get_section_keycodes=MagicMock(return_value=[96])),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(
                pre_device_candidates=MagicMock(return_value=[96]),
                resolve_for_device=MagicMock(return_value=[96]),
                codes_to_names=MagicMock(return_value=["Backspace"]),
            ),
            translator=MagicMock(),
            logger=MagicMock(),
        )

        with patch.object(
            interceptor,
            "_run_device_session",
            side_effect=InputForwardingStalledError("stalled"),
        ):
            interceptor.run()

        finder.find_keyboards.assert_called_once()
        keyboard.ungrab.assert_called_once_with()
        keyboard.close.assert_called_once_with()

    def test_run_leaves_pointer_devices_ungrabbed_until_section_menu_opens(self):
        """Starting the relay must not monitor or grab a normal mouse."""
        from evdev import ecodes  # noqa: F811

        keyboard = MagicMock()
        keyboard.fd = 3
        keyboard.path = "/dev/input/event0"
        keyboard.name = "Test Keyboard"
        keyboard.capabilities.return_value = {ecodes.EV_KEY: [ecodes.KEY_A]}
        mouse = MagicMock()
        mouse.fd = 4
        mouse.path = "/dev/input/event9"
        mouse.name = "Test Mouse"
        mouse.capabilities.return_value = {ecodes.EV_REL: [ecodes.REL_WHEEL]}

        mock_keyboard_finder = MagicMock(
            find_keyboards=MagicMock(return_value=[keyboard])
        )
        mock_pointer_finder = MagicMock()
        mock_resolver = MagicMock(
            pre_device_candidates=MagicMock(return_value=[96]),
            resolve_for_device=MagicMock(return_value=[96]),
            codes_to_names=MagicMock(return_value=["Backspace"]),
        )
        interceptor = HotkeyInterceptor(
            keyboard_finder=mock_keyboard_finder,
            pointer_finder=mock_pointer_finder,
            hotkey_handler=MagicMock(),
            settings=MagicMock(
                get_section_keycodes=MagicMock(return_value=[96]),
                get_bindings=MagicMock(return_value=[]),
            ),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=mock_resolver,
            translator=MagicMock(),
        )

        with patch.object(interceptor, "_event_loop") as mock_loop:
            interceptor.run()

        mock_pointer_finder.find_pointers.assert_not_called()
        assert mock_loop.call_args.args[0] == [keyboard]

    def test_run_rediscovers_keyboard_after_disconnect(self):
        """A disconnected evdev handle should be replaced without restarting."""
        first = MagicMock(path="/dev/input/event3", name="First Keyboard", fd=3)
        second = MagicMock(path="/dev/input/event7", name="Replacement Keyboard", fd=7)
        finder = MagicMock(find_keyboards=MagicMock(side_effect=[[first], [second]]))
        resolver = MagicMock(
            pre_device_candidates=MagicMock(return_value=[96]),
            resolve_for_device=MagicMock(return_value=[96]),
            codes_to_names=MagicMock(return_value=["Backspace"]),
        )
        interceptor = HotkeyInterceptor(
            keyboard_finder=finder,
            hotkey_handler=MagicMock(),
            settings=MagicMock(
                get_section_keycodes=MagicMock(return_value=[96]),
                get_bindings=MagicMock(return_value=[]),
            ),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=resolver,
            translator=MagicMock(),
        )

        with (
            patch.object(
                interceptor,
                "_run_device_session",
                side_effect=[KeyboardTopologyChangedError("removed"), None],
            ) as run_session,
            patch("src.interceptor.time.sleep") as sleep,
        ):
            interceptor.run()

        assert run_session.call_args_list[0].args == ([first],)
        assert run_session.call_args_list[1].args == ([second],)
        first.ungrab.assert_called_once_with()
        first.close.assert_called_once_with()
        sleep.assert_not_called()

    def test_run_resets_capture_after_input_loss_once_devices_are_released(self):
        """Hotplug must not preserve a menu that consumes the replacement keyboard."""
        first = MagicMock(path="/dev/input/event3", name="First Keyboard", fd=3)
        second = MagicMock(path="/dev/input/event7", name="Replacement Keyboard", fd=7)
        finder = MagicMock(find_keyboards=MagicMock(side_effect=[[first], [second]]))
        tracker = MagicMock()
        order: list[str] = []
        first.ungrab.side_effect = lambda: order.append("ungrab")
        tracker.reset_after_input_loss.side_effect = lambda **_kwargs: order.append(
            "reset"
        )
        resolver = MagicMock(
            pre_device_candidates=MagicMock(return_value=[96]),
            resolve_for_device=MagicMock(return_value=[96]),
            codes_to_names=MagicMock(return_value=["Backspace"]),
        )
        interceptor = HotkeyInterceptor(
            keyboard_finder=finder,
            hotkey_handler=MagicMock(),
            settings=MagicMock(
                get_section_keycodes=MagicMock(return_value=[96]),
                get_bindings=MagicMock(return_value=[]),
            ),
            keystroke_emitter=MagicMock(),
            sequence_tracker=tracker,
            section_keycode_resolver=resolver,
            translator=MagicMock(),
        )

        with patch.object(
            interceptor,
            "_run_device_session",
            side_effect=[KeyboardTopologyChangedError("input device topology changed"), None],
        ):
            interceptor.run()

        tracker.reset_after_input_loss.assert_called_once_with(
            reason="input device topology changed"
        )
        assert order == ["ungrab", "reset"]

    def test_run_waits_for_keyboard_when_none_is_connected(self):
        """Startup should remain alive until any keyboard becomes available."""
        keyboard = MagicMock(path="/dev/input/event4", name="USB Keyboard", fd=4)
        finder = MagicMock(
            find_keyboards=MagicMock(
                side_effect=[NoKeyboardDevicesError("none"), [keyboard]]
            )
        )
        resolver = MagicMock(
            pre_device_candidates=MagicMock(return_value=[96]),
            resolve_for_device=MagicMock(return_value=[96]),
            codes_to_names=MagicMock(return_value=["Backspace"]),
        )
        interceptor = HotkeyInterceptor(
            keyboard_finder=finder,
            hotkey_handler=MagicMock(),
            settings=MagicMock(
                get_section_keycodes=MagicMock(return_value=[96]),
                get_bindings=MagicMock(return_value=[]),
            ),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=resolver,
            translator=MagicMock(),
        )

        with (
            patch.object(interceptor, "_run_device_session") as run_session,
            patch("src.interceptor.time.sleep") as sleep,
        ):
            interceptor.run()

        run_session.assert_called_once_with([keyboard])
        sleep.assert_called_once_with(interceptor.RECONNECT_DELAY_SECONDS)
