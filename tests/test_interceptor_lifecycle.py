"""Lifecycle and integration tests for HotkeyInterceptor — run, event loop, multi-device."""

import os
import threading
from unittest.mock import MagicMock, patch

import pytest
from src.interceptor import (  # noqa: E402
    HotkeyInterceptor,
    InputForwardingStalledError,
    KeyboardTopologyChangedError,
    PointerCapture,
    _order_keyboard_batch,
)
from src.keyboard.finder import NoKeyboardDevicesError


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


class TestHotkeyInterceptorEventLoop:
    """Test suite for _event_loop."""

    def test_forwards_events_when_decision_says_forward(self):
        """Events with forward_event=True should be forwarded through uinput."""
        from evdev import ecodes  # noqa: F811

        decision = MagicMock(forward_event=True, flush_keycodes=None, binding=None)

        mock_tracker = MagicMock(handle_event=MagicMock(return_value=decision))
        ui = MagicMock()

        dev = MagicMock()
        dev.fd = 3
        event = MagicMock(type=ecodes.EV_KEY, code=4, value=1)
        dev.read.return_value = [event]

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=mock_tracker,
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        # Patch select.select to return our fd once then stop
        with patch("select.select", side_effect=iter([([3], [], []), ([], [], [])])):
            interceptor._event_loop([dev], ui)

        ui.write.assert_called_once_with(ecodes.EV_KEY, 4, 1)
        ui.syn.assert_called_once()

    def test_emits_keycodes_when_decision_says_flush(self):
        """Events with flush_keycodes should trigger keystroke emission."""
        decision = MagicMock(forward_event=False, flush_keycodes=[96], binding=None)

        mock_tracker = MagicMock(handle_event=MagicMock(return_value=decision))
        ui = MagicMock()

        dev = MagicMock()
        dev.fd = 3
        event = MagicMock(type=1, code=4, value=1)
        dev.read.return_value = [event]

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
            interceptor._event_loop([dev], ui)

        interceptor.keystroke_emitter.emit_keycodes.assert_called_once_with(ui, [96])

    def test_executes_binding_when_decision_says_match(self):
        """Events with a binding should trigger _execute_binding."""
        mock_binding = MagicMock(sequence="§", action="command")
        decision = MagicMock(forward_event=False, flush_keycodes=None, binding=mock_binding, command_text=None)

        mock_tracker = MagicMock(handle_event=MagicMock(return_value=decision))
        ui = MagicMock()

        dev = MagicMock()
        dev.fd = 3
        event = MagicMock(type=1, code=4, value=1)
        dev.read.return_value = [event]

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
            interceptor._event_loop([dev], ui)

        interceptor.hotkey_handler.handle.assert_called_once_with(mock_binding, ui, command_text=None)

    def test_external_edit_wakeup_drains_completion(self):
        """A wakeup-byte on the pipe should drain Ctrl+E completion on the hotkey thread."""
        mock_tracker = MagicMock()
        ui = MagicMock()
        dev = MagicMock()
        dev.fd = 3
        dev.read.side_effect = BlockingIOError()

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=mock_tracker,
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )
        os.write(interceptor._wakeup_write, b"\0")
        wakeup_fd = interceptor._wakeup_read

        with patch(
            "select.select",
            side_effect=iter([([wakeup_fd], [], []), ([], [], [])]),
        ):
            interceptor._event_loop([dev], ui)

        mock_tracker.drain_external_edit_completion.assert_called_once()

    def test_handles_blocking_io_error_gracefully(self):
        """BlockingIOError from dev.read() should be silently skipped."""
        decision = MagicMock(forward_event=True, flush_keycodes=None, binding=None)

        mock_tracker = MagicMock(handle_event=MagicMock(return_value=decision))
        ui = MagicMock()

        dev = MagicMock()
        dev.fd = 3
        dev.read.side_effect = BlockingIOError()

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=mock_tracker,
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        # Should not raise; just continue the loop
        with patch("select.select", side_effect=iter([([3], [], []), ([], [], [])])):
            interceptor._event_loop([dev], ui)

        ui.write.assert_not_called()

    def test_device_read_error_requests_rediscovery(self):
        """Kernel removal errors should end only the current device session."""
        dev = MagicMock(fd=3, path="/dev/input/event3", name="USB Keyboard")
        dev.read.side_effect = OSError(19, "No such device")
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        with (
            patch("select.select", return_value=([3], [], [])),
            pytest.raises(KeyboardTopologyChangedError),
        ):
            interceptor._event_loop([dev], MagicMock())

    def test_new_input_device_requests_rediscovery_while_keyboard_remains(self):
        """Plugging another keyboard should re-run discovery within one poll."""
        dev = MagicMock(fd=3, path="/dev/input/event3", name="Built-in Keyboard")
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        with (
            patch("select.select", return_value=([], [], [])) as select_call,
            patch.object(
                interceptor,
                "_input_device_paths",
                return_value={"/dev/input/event3", "/dev/input/event7"},
            ),
            pytest.raises(KeyboardTopologyChangedError, match="topology changed"),
        ):
            interceptor._event_loop(
                [dev], MagicMock(), watched_paths={"/dev/input/event3"}
            )

        assert select_call.call_args.args[3] == interceptor.RECONNECT_DELAY_SECONDS

    def test_input_topology_tracks_only_physical_keyboard_capable_devices(self):
        """Joystick and uinput churn must not tear down physical keyboards."""
        from evdev import ecodes  # noqa: F811

        keyboard = MagicMock()
        keyboard.phys = "usb-0000:00:00.0/input0"
        keyboard.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.KEY_A, ecodes.KEY_Q],
        }
        joystick = MagicMock()
        joystick.phys = "usb-0000:00:00.0/input1"
        joystick.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.BTN_TRIGGER],
            ecodes.EV_ABS: [ecodes.ABS_X, ecodes.ABS_Y],
        }
        virtual = MagicMock()
        virtual.phys = "py-evdev-uinput"
        virtual.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.KEY_A, ecodes.KEY_Q],
        }
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        with (
            patch(
                "src.interceptor.list_devices",
                return_value=["event15", "event30", "event31"],
            ),
            patch(
                "src.interceptor.InputDevice",
                side_effect=lambda path: {
                    "event15": keyboard,
                    "event30": joystick,
                    "event31": virtual,
                }[path],
            ),
        ):
            paths = interceptor._input_device_paths()

        assert paths == {"event15"}
        keyboard.close.assert_called_once_with()
        joystick.close.assert_called_once_with()
        virtual.close.assert_called_once_with()

    def test_input_topology_ignores_own_section_interceptor_even_when_unnamed(self):
        """Our relay node must not look like a newly plugged keyboard.

        Overnight logs showed topology growing ``/dev/input/event256`` (the
        section-interceptor uinput) then tearing the session down, which
        recreates uinput and starts the NVIDIA RandR probe loop.
        """
        from evdev import ecodes  # noqa: F811

        keyboard = MagicMock()
        keyboard.name = "AT Translated Set 2 keyboard"
        keyboard.phys = "usb-0000:00:00.0/input0"
        keyboard.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.KEY_A, ecodes.KEY_Q],
        }
        own = MagicMock()
        own.name = "section-interceptor"
        own.phys = ""
        own.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.KEY_A, ecodes.KEY_Q],
        }
        unnamed = MagicMock()
        unnamed.name = ""
        unnamed.phys = ""
        unnamed.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.KEY_A, ecodes.KEY_Q],
        }
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )
        interceptor._own_uinput_paths.add("event256")

        with (
            patch(
                "src.interceptor.list_devices",
                return_value=["event15", "event256", "event257"],
            ),
            patch(
                "src.interceptor.InputDevice",
                side_effect=lambda path: {
                    "event15": keyboard,
                    "event256": own,
                    "event257": unnamed,
                }[path],
            ),
        ):
            paths = interceptor._input_device_paths()

        assert paths == {"event15"}

    def test_keyboard_uinput_is_reused_across_topology_reconnects(self):
        """A joystick-driven rediscovery must not udev-add section-interceptor again."""
        first_ui = MagicMock(name="keyboard-uinput")
        first_ui.device.path = "/dev/input/event256"
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )
        with patch("src.interceptor.UInput", return_value=first_ui) as uinput_cls:
            ui1 = interceptor._ensure_keyboard_forwarding_ui([MagicMock()])
            ui2 = interceptor._ensure_keyboard_forwarding_ui([MagicMock()])
        assert ui1 is first_ui
        assert ui2 is first_ui
        uinput_cls.assert_called_once()
        assert "/dev/input/event256" in interceptor._own_uinput_paths
        interceptor._close_keyboard_forwarding_ui()
        first_ui.close.assert_called_once_with()

    def test_device_session_precreates_pointer_uinput_before_notes_menu(self):
        """Opening § two hours later must not udev-add section-wheel-interceptor."""
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )
        keyboard_ui = MagicMock()
        keyboard_ui.device.path = "/dev/input/event256"
        pointer_ui = MagicMock()
        pointer_ui.device.path = "/dev/input/event257"

        def fake_uinput(capabilities, name=""):
            if name == "section-interceptor":
                return keyboard_ui
            return pointer_ui

        with (
            patch("src.interceptor.UInput", side_effect=fake_uinput),
            patch.object(interceptor, "_input_device_paths", return_value=set()),
            patch.object(interceptor, "_register_caps_lock_reader"),
            patch.object(interceptor, "_event_loop"),
        ):
            interceptor._run_device_session([MagicMock(fd=3)])

        assert interceptor._pointer_forwarding_ui is pointer_ui
        assert interceptor._keyboard_forwarding_ui is keyboard_ui

    def test_input_topology_ignores_joystick_disconnect_and_reconnect(self):
        """A cycling joystick must leave the keyboard topology fingerprint stable."""
        from evdev import ecodes  # noqa: F811

        keyboard = MagicMock()
        keyboard.phys = "usb-0000:00:00.0/input0"
        keyboard.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.KEY_A, ecodes.KEY_Q],
        }
        joystick = MagicMock()
        joystick.phys = "usb-0000:00:00.0/input1"
        joystick.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.BTN_TRIGGER],
            ecodes.EV_ABS: [ecodes.ABS_X, ecodes.ABS_Y],
        }
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        with (
            patch(
                "src.interceptor.list_devices",
                side_effect=[
                    ["event15", "event30"],
                    ["event15"],
                    ["event15", "event30"],
                ],
            ),
            patch(
                "src.interceptor.InputDevice",
                side_effect=lambda path: {
                    "event15": keyboard,
                    "event30": joystick,
                }[path],
            ),
        ):
            connected = interceptor._input_device_paths()
            disconnected = interceptor._input_device_paths()
            reconnected = interceptor._input_device_paths()

        assert connected == disconnected == reconnected == {"event15"}

    def test_input_topology_detects_physical_keyboard_disconnect(self):
        """Removing a keyboard must still change the monitored topology."""
        from evdev import ecodes  # noqa: F811

        keyboard = MagicMock()
        keyboard.phys = "usb-0000:00:00.0/input0"
        keyboard.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.KEY_A, ecodes.KEY_Q],
        }
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        with (
            patch(
                "src.interceptor.list_devices",
                side_effect=[["event15"], []],
            ),
            patch("src.interceptor.InputDevice", return_value=keyboard),
        ):
            connected = interceptor._input_device_paths()
            disconnected = interceptor._input_device_paths()

        assert connected == {"event15"}
        assert disconnected == set()

    def test_input_topology_retries_transient_capability_probe_failure(self):
        """A hotplug race must not permanently hide a newly connected keyboard."""
        from evdev import ecodes  # noqa: F811

        unavailable = MagicMock()
        unavailable.phys = "usb-0000:00:00.0/input0"
        unavailable.capabilities.side_effect = OSError(19, "No such device")
        keyboard = MagicMock()
        keyboard.phys = "usb-0000:00:00.0/input0"
        keyboard.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.KEY_A, ecodes.KEY_Q],
        }
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        with (
            patch(
                "src.interceptor.list_devices",
                return_value=["event15"],
            ),
            patch(
                "src.interceptor.InputDevice",
                side_effect=[unavailable, keyboard],
            ),
            patch("src.interceptor.time.monotonic", side_effect=[10.0, 12.0]),
        ):
            first_probe = interceptor._input_device_paths()
            retry_probe = interceptor._input_device_paths()

        assert first_probe == set()
        assert retry_probe == {"event15"}

    def test_pointer_capture_attaches_only_for_an_active_section_menu(self):
        """Wheel device fds are added after § activation and removed on close."""
        tracker = MagicMock(wheel_capture_active=True)
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            pointer_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=tracker,
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )
        pointer = MagicMock(fd=9, path="/dev/input/event9")
        capture = PointerCapture(devices=[pointer], ui=MagicMock())
        interceptor._pointer_capture_requested = True
        interceptor._pointer_capture_attempted = True
        interceptor._pending_pointer_capture = capture
        fd_to_device = {3: MagicMock(fd=3, path="/dev/input/event3")}
        pointer_fds: set[int] = set()

        with patch.object(interceptor, "_release_pointer_capture_async") as release:
            attached = interceptor._sync_pointer_capture(
                fd_to_device,
                pointer_fds,
                None,
                {"/dev/input/event3"},
            )
            tracker.wheel_capture_active = False
            detached = interceptor._sync_pointer_capture(
                fd_to_device,
                pointer_fds,
                attached,
                {"/dev/input/event3"},
            )

        assert attached is capture
        assert detached is None
        assert 9 not in fd_to_device
        assert pointer_fds == set()
        release.assert_called_once_with(capture)

    def test_pointer_capture_routes_only_vertical_wheel_events_to_section_menu(self):
        """Movement reaches the desktop in one sync per physical input packet."""
        from evdev import ecodes

        decision = MagicMock(forward_event=False, flush_keycodes=None, binding=None)
        tracker = MagicMock(handle_event=MagicMock(return_value=decision))
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=tracker,
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )
        ui = MagicMock()
        capture = PointerCapture(devices=[], ui=ui)
        wheel = MagicMock(type=ecodes.EV_REL, code=ecodes.REL_WHEEL, value=-1)
        movement = MagicMock(type=ecodes.EV_REL, code=ecodes.REL_X, value=5)
        click = MagicMock(type=ecodes.EV_KEY, code=ecodes.BTN_LEFT, value=1)
        packet_end = MagicMock(
            type=ecodes.EV_SYN,
            code=ecodes.SYN_REPORT,
            value=0,
        )

        interceptor._handle_captured_pointer_event(capture, wheel)
        interceptor._handle_captured_pointer_event(capture, movement)
        interceptor._handle_captured_pointer_event(capture, click)
        ui.syn.assert_not_called()
        interceptor._handle_captured_pointer_event(capture, packet_end)

        tracker.handle_event.assert_called_once_with(wheel)
        ui.write.assert_any_call(ecodes.EV_REL, ecodes.REL_X, 5)
        ui.write.assert_any_call(ecodes.EV_KEY, ecodes.BTN_LEFT, 1)
        ui.syn.assert_called_once_with()
        assert capture.held_button_codes == {ecodes.BTN_LEFT}

    def test_pointer_capture_releases_forwarded_button_before_teardown(self):
        """A capture that ends mid-click must not leave the desktop button stuck."""
        from evdev import ecodes

        ui = MagicMock()
        capture = PointerCapture(
            devices=[], ui=ui, held_button_codes={ecodes.BTN_LEFT}
        )
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        interceptor._release_pointer_capture(capture)

        ui.write.assert_called_once_with(ecodes.EV_KEY, ecodes.BTN_LEFT, 0)
        ui.syn.assert_called_once_with()
        ui.close.assert_not_called()
        assert capture.held_button_codes == set()

    def test_pointer_capture_reuses_session_uinput_instead_of_udev_churn(self):
        """Closing notes mode must not destroy section-wheel-interceptor.

        Each UInput create/destroy is a udev add/remove. On NVIDIA X11 that
        starts mutter's RandR probe loop (~16 Hz DFP walk, mouse SYN_DROPPED).
        """
        from evdev import ecodes

        first_ui = MagicMock(name="pointer-uinput")
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )
        with patch(
            "src.interceptor.UInput", return_value=first_ui
        ) as uinput_cls:
            ui1 = interceptor._ensure_pointer_forwarding_ui([MagicMock()])
            ui2 = interceptor._ensure_pointer_forwarding_ui([MagicMock()])
        assert ui1 is first_ui
        assert ui2 is first_ui
        uinput_cls.assert_called_once()
        interceptor._close_pointer_forwarding_ui()
        first_ui.close.assert_called_once_with()

    def test_pointer_discovery_excludes_keyboard_paths(self):
        """Background discovery must not reopen paths owned by the keyboard grab."""
        pointer_finder = MagicMock()
        pointer_finder.discover_pointer_paths.return_value = ["/dev/input/event9"]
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

        interceptor._discover_pointer_paths_in_background({"/dev/input/event3"})

        pointer_finder.discover_pointer_paths.assert_called_once_with(
            exclude_paths={"/dev/input/event3"}
        )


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


def test_grabbed_key_activity_reaches_afk_watcher_without_affecting_forwarding(tmp_path, monkeypatch):
    """Report consumed keyboard activity without blocking or forwarding it.

    Parameters: tmp_path - isolated runtime directory; monkeypatch - isolated environment.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import socket
    from evdev import ecodes
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as receiver:
        receiver.bind("\0acc-afk-" + __import__("hashlib").sha256(os.fsencode(tmp_path)).hexdigest())
        receiver.settimeout(0.1)
        tracker = MagicMock()
        tracker.handle_event.return_value = MagicMock(forward_event=False, flush_keycodes=None, binding=None)
        device = MagicMock(fd=31)
        device.read.return_value = [MagicMock(type=ecodes.EV_KEY, code=ecodes.KEY_DOWN, value=1)]
        interceptor = HotkeyInterceptor(MagicMock(), MagicMock(), MagicMock(), MagicMock(), tracker, MagicMock(), MagicMock())
        ui = MagicMock()
        with patch("select.select", side_effect=iter([([31], [], []), ([], [], [])])):
            interceptor._event_loop([device], ui)
        assert receiver.recv(100) == b"activity"
        ui.write.assert_not_called()
    print(None)


def test_forwarding_continues_when_afk_indicator_is_absent(tmp_path, monkeypatch):
    """Forward grabbed input even when the optional AFK receiver is absent.

    Parameters: tmp_path - isolated runtime directory; monkeypatch - isolated environment.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from evdev import ecodes
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    tracker = MagicMock()
    tracker.handle_event.return_value = MagicMock(forward_event=True, flush_keycodes=None, binding=None)
    device = MagicMock(fd=31)
    device.read.return_value = [MagicMock(type=ecodes.EV_KEY, code=ecodes.KEY_A, value=1)]
    interceptor = HotkeyInterceptor(MagicMock(), MagicMock(), MagicMock(), MagicMock(), tracker, MagicMock(), MagicMock())
    ui = MagicMock()
    with patch("select.select", side_effect=iter([([31], [], []), ([], [], [])])):
        interceptor._event_loop([device], ui)
    ui.write.assert_called_once_with(ecodes.EV_KEY, ecodes.KEY_A, 1)
    print(None)


def test_media_keys_do_not_report_afk_activity(tmp_path, monkeypatch):
    """Forward media keys without reporting them as AFK wake activity.

    Parameters: tmp_path - isolated runtime directory; monkeypatch - isolated environment.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import socket
    from evdev import ecodes
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as receiver:
        receiver.bind("\0acc-afk-" + __import__("hashlib").sha256(os.fsencode(tmp_path)).hexdigest())
        receiver.settimeout(0.1)
        tracker = MagicMock()
        tracker.handle_event.return_value = MagicMock(forward_event=True, flush_keycodes=None, binding=None)
        device = MagicMock(fd=31)
        codes = [ecodes.KEY_PLAYPAUSE, ecodes.KEY_PLAY, ecodes.KEY_PAUSECD, ecodes.KEY_PREVIOUSSONG, ecodes.KEY_NEXTSONG, ecodes.KEY_STOPCD, ecodes.KEY_REWIND, ecodes.KEY_FASTFORWARD, ecodes.KEY_PLAYCD, ecodes.KEY_PAUSE, ecodes.KEY_STOP, ecodes.KEY_MEDIA_REPEAT, ecodes.KEY_NEXT, ecodes.KEY_PREVIOUS, ecodes.KEY_MICMUTE, ecodes.KEY_UNMUTE]
        device.read.return_value = [MagicMock(type=ecodes.EV_KEY, code=code, value=value) for code in codes for value in (1, 0)]
        interceptor = HotkeyInterceptor(MagicMock(), MagicMock(), MagicMock(), MagicMock(), tracker, MagicMock(), MagicMock())
        ui = MagicMock()
        with patch("select.select", side_effect=iter([([31], [], []), ([], [], [])])):
            interceptor._event_loop([device], ui)
        assert ui.write.call_count == len(codes) * 2
        assert receiver.recv(100).startswith(b"media:")
    print(None)


def test_mixed_media_and_regular_key_report_activity(tmp_path, monkeypatch):
    """Treat a batch containing ordinary input as AFK wake activity.

    Parameters: tmp_path - isolated runtime directory; monkeypatch - isolated environment.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import socket
    from evdev import ecodes
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as receiver:
        receiver.bind("\0acc-afk-" + __import__("hashlib").sha256(os.fsencode(tmp_path)).hexdigest())
        receiver.settimeout(0.1)
        tracker = MagicMock()
        tracker.handle_event.return_value = MagicMock(forward_event=True, flush_keycodes=None, binding=None)
        device = MagicMock(fd=31)
        device.read.return_value = [MagicMock(type=ecodes.EV_KEY, code=code, value=1) for code in (ecodes.KEY_PLAYPAUSE, ecodes.KEY_A)]
        interceptor = HotkeyInterceptor(MagicMock(), MagicMock(), MagicMock(), MagicMock(), tracker, MagicMock(), MagicMock())
        ui = MagicMock()
        with patch("select.select", side_effect=iter([([31], [], []), ([], [], [])])):
            interceptor._event_loop([device], ui)
        assert receiver.recv(100) == b"activity"
        assert ui.write.call_count == 2
    print(None)


def test_separate_media_device_reports_without_grabbing(tmp_path, monkeypatch):
    """Observe an independent media device without intercepting its keys.

    Parameters: tmp_path - isolated runtime directory; monkeypatch - isolated input devices.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import socket
    import threading
    from evdev import ecodes
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    stop = threading.Event()
    device = MagicMock(fd=41, name="consumer controls", phys="usb-test")
    device.capabilities.return_value = {ecodes.EV_KEY: [ecodes.KEY_PLAYPAUSE]}
    device.read.return_value = [MagicMock(type=ecodes.EV_KEY, code=ecodes.KEY_PLAYPAUSE, value=1)]
    interceptor = HotkeyInterceptor(MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock())
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as receiver:
        receiver.bind("\0acc-afk-" + __import__("hashlib").sha256(os.fsencode(tmp_path)).hexdigest())
        receiver.settimeout(0.2)
        def ready_then_stop(readers, writers, errors, timeout):
            """Return a media event and stop the observer on its next iteration.

            Parameters: readers - watched devices; writers - unused; errors - unused; timeout - wait duration.
            Returns: ready device tuple.
            """
            print(f"readers={readers} writers={writers} errors={errors} timeout={timeout}")
            stop.set()
            result = ([device], [], [])
            print(result)
            return result
        with patch("src.interceptor.list_devices", return_value=["/dev/input/test"]), patch("src.interceptor.InputDevice", return_value=device), patch("src.interceptor.media_select", side_effect=ready_then_stop):
            interceptor._watch_media_devices(stop)
        assert receiver.recv(100).startswith(b"media:")
        device.grab.assert_not_called()
        device.close.assert_called_once()
    print(None)


def test_media_observer_reads_ready_device_and_sends_timestamp(tmp_path, monkeypatch):
    """Exercise the observer's real select and datagram path with isolated input.

    Parameters: tmp_path - isolated socket location; monkeypatch - isolated devices.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import socket
    import threading
    from evdev import ecodes
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    read_fd, write_fd = os.pipe()
    stop = threading.Event()
    device = MagicMock(fd=read_fd, name="consumer controls", phys="usb-test")
    device.fileno.return_value = read_fd
    device.capabilities.return_value = {ecodes.EV_KEY: [ecodes.KEY_PLAYPAUSE]}
    device.read.side_effect = lambda: (os.read(read_fd, 1), [MagicMock(type=ecodes.EV_KEY, code=ecodes.KEY_PLAYPAUSE)])[1]
    interceptor = HotkeyInterceptor(MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock())
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as receiver:
        receiver.bind("\0acc-afk-" + __import__("hashlib").sha256(os.fsencode(tmp_path)).hexdigest())
        receiver.settimeout(2)
        with patch("src.interceptor.list_devices", return_value=["/dev/input/test"]), patch("src.interceptor.InputDevice", return_value=device):
            observer = threading.Thread(target=interceptor._watch_media_devices, args=(stop,))
            observer.start()
            try:
                os.write(write_fd, b"x")
                message = receiver.recv(100)
                assert message.startswith(b"media:")
                assert float(message[6:]) > 0
            finally:
                stop.set()
                observer.join(timeout=2)
                os.close(read_fd)
                os.close(write_fd)
            assert not observer.is_alive()
            device.grab.assert_not_called()
    print(None)
