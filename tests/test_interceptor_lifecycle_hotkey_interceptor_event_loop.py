"""Tests for test_interceptor_lifecycle: hotkey_interceptor_event_loop scenarios (moved from tests/test_interceptor_lifecycle.py)."""

from tests.test_interceptor_lifecycle_support import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_support import _order_keyboard_batch  # noqa: F401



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
