"""Tests for src/interceptor.py — HotkeyInterceptor."""

from unittest.mock import MagicMock, patch

import pytest
from evdev import ecodes  # noqa: F402

# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


@pytest.fixture()
def mock_keyboard_finder():
    """Return a fully mocked KeyboardFinder."""
    return MagicMock()


@pytest.fixture()
def mock_hotkey_handler():
    """Return a fully mocked HotkeyHandler."""
    return MagicMock()


@pytest.fixture()
def mock_settings():
    """Return a fully mocked HotkeySettings."""
    m = MagicMock()
    m.get_section_keycodes.return_value = [96]  # backtick
    m.get_bindings.return_value = []
    return m


@pytest.fixture()
def mock_keystroke_emitter():
    """Return a fully mocked KeystrokeEmitter."""
    return MagicMock()


@pytest.fixture()
def mock_sequence_tracker():
    """Return a fully mocked HotkeySequenceTracker."""
    return MagicMock()


@pytest.fixture()
def mock_section_keycode_resolver():
    """Return a fully mocked SectionKeycodeResolver."""
    m = MagicMock()
    m.pre_device_candidates.return_value = [96]
    m.resolve_for_device.return_value = []
    m.codes_to_names.return_value = ["Backspace"]
    return m


@pytest.fixture()
def mock_translator():
    """Return a fully mocked KeyTranslator."""
    return MagicMock()


# ---------------------------------------------------------------------------
# Import under test — use the NEW location
# ---------------------------------------------------------------------------

from src.interceptor import HotkeyInterceptor  # noqa: E402


class TestHotkeyInterceptorInit:
    """Test suite for HotkeyInterceptor.__init__."""

    def test_init_stores_all_dependencies(
        self,
        mock_keyboard_finder,
        mock_hotkey_handler,
        mock_settings,
        mock_keystroke_emitter,
        mock_sequence_tracker,
        mock_section_keycode_resolver,
        mock_translator,
    ):
        """__init__ should store all dependency references."""
        interceptor = HotkeyInterceptor(
            keyboard_finder=mock_keyboard_finder,
            hotkey_handler=mock_hotkey_handler,
            settings=mock_settings,
            keystroke_emitter=mock_keystroke_emitter,
            sequence_tracker=mock_sequence_tracker,
            section_keycode_resolver=mock_section_keycode_resolver,
            translator=mock_translator,
        )

        assert interceptor.keyboard_finder is mock_keyboard_finder
        assert interceptor.hotkey_handler is mock_hotkey_handler
        assert interceptor.settings is mock_settings
        assert interceptor.keystroke_emitter is mock_keystroke_emitter
        assert interceptor.sequence_tracker is mock_sequence_tracker
        assert interceptor.section_keycode_resolver is mock_section_keycode_resolver
        assert interceptor.translator is mock_translator

    def test_init_calls_get_section_keycodes(self, mock_settings):
        """__init__ should call settings.get_section_keycodes()."""
        HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=mock_settings,
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )
        mock_settings.get_section_keycodes.assert_called_once()

    def test_init_sets_section_keycodes_attribute(self, mock_settings):
        """__init__ should store the result of get_section_keycodes()."""
        expected = [96, 102]
        mock_settings.get_section_keycodes.return_value = expected
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=mock_settings,
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )
        assert interceptor.section_keycodes == expected


class TestHotkeyInterceptorRequiredForwardKeycodes:
    """Test suite for _required_forward_keycodes."""

    def test_returns_expected_set(self):
        """_required_forward_keycodes should return the baseline key set."""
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

        result = interceptor._required_forward_keycodes()

        assert isinstance(result, set)
        assert ecodes.KEY_BACKSPACE in result
        assert ecodes.KEY_DELETE in result
        assert ecodes.KEY_SPACE in result
        assert ecodes.KEY_ENTER in result
        assert ecodes.KEY_KPENTER in result
        assert ecodes.KEY_LEFTSHIFT in result
        assert ecodes.KEY_RIGHTSHIFT in result


class TestHotkeyInterceptorBuildUinputCapabilities:
    """Test suite for _build_uinput_capabilities."""

    def test_merges_keycodes_from_devices(self):
        """Should merge EV_KEY capabilities from all devices."""
        from evdev import ecodes  # noqa: F811

        dev_a = MagicMock()
        dev_a.capabilities.return_value = {1: [ecodes.KEY_A, ecodes.KEY_B]}

        dev_b = MagicMock()
        dev_b.capabilities.return_value = {1: [ecodes.KEY_C, ecodes.KEY_D]}

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        result = interceptor._build_uinput_capabilities([dev_a, dev_b])

        # Should contain A, B, C, D plus the required baseline keys
        assert ecodes.KEY_A in result[1]
        assert ecodes.KEY_B in result[1]
        assert ecodes.KEY_C in result[1]
        assert ecodes.KEY_D in result[1]

    def test_includes_required_keycodes(self):
        """Should always include the required forward keycodes."""
        from evdev import ecodes  # noqa: F811

        dev = MagicMock()
        dev.capabilities.return_value = {1: [ecodes.KEY_A]}

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        result = interceptor._build_uinput_capabilities([dev])

        assert ecodes.KEY_BACKSPACE in result[1]
        assert ecodes.KEY_DELETE in result[1]
        assert ecodes.KEY_SPACE in result[1]

    def test_empty_devices_returns_baseline_only(self):
        """With no devices, should return only the required keycodes."""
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

        result = interceptor._build_uinput_capabilities([])

        assert ecodes.KEY_BACKSPACE in result[1]

    def test_preserves_non_key_capabilities_from_all_keyboard_interfaces(self):
        """Auxiliary events must remain valid when every keyboard is grabbed."""
        from evdev import ecodes  # noqa: F811

        dev_a = MagicMock()
        dev_a.capabilities.return_value = {
            ecodes.EV_SYN: [ecodes.SYN_REPORT],
            ecodes.EV_KEY: [ecodes.KEY_A],
            ecodes.EV_MSC: [ecodes.MSC_SCAN],
            ecodes.EV_LED: [ecodes.LED_CAPSL],
        }
        dev_b = MagicMock()
        dev_b.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.KEY_B],
            ecodes.EV_REL: [ecodes.REL_HWHEEL],
            ecodes.EV_ABS: [ecodes.ABS_VOLUME],
            ecodes.EV_FF: [ecodes.FF_RUMBLE],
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

        result = interceptor._build_uinput_capabilities([dev_a, dev_b])

        assert result[ecodes.EV_MSC] == [ecodes.MSC_SCAN]
        assert result[ecodes.EV_LED] == [ecodes.LED_CAPSL]
        assert result[ecodes.EV_REL] == [ecodes.REL_HWHEEL]
        assert result[ecodes.EV_ABS] == [ecodes.ABS_VOLUME]
        assert ecodes.EV_SYN not in result
        assert ecodes.EV_FF not in result

    def test_includes_rel_wheel_from_pointer_devices(self):
        """Wheel-capable pointer devices must expose REL_WHEEL on the uinput fan-in."""
        from evdev import ecodes  # noqa: F811

        keyboard = MagicMock()
        keyboard.capabilities.return_value = {ecodes.EV_KEY: [ecodes.KEY_A]}
        mouse = MagicMock()
        mouse.capabilities.return_value = {
            ecodes.EV_REL: [ecodes.REL_WHEEL, ecodes.REL_HWHEEL],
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

        result = interceptor._build_uinput_capabilities([keyboard, mouse])

        assert ecodes.REL_WHEEL in result[ecodes.EV_REL]


class TestHotkeyInterceptorPointerCapabilities:
    """Pointer capabilities must reach the forwarding uinput verbatim.

    The interceptor grabs pointer devices for wheel navigation; the kernel
    silently drops any REL/ABS/BTN event whose code the uinput does not
    advertise, which would freeze the mouse while a § overlay is open. The
    capability merge must therefore carry the grabbed pointer's axis and button
    codes through unchanged.
    """

    def _build(self):
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )
        return interceptor, ecodes

    def test_rel_axes_carried_from_pointer(self):
        keyboard = MagicMock()
        keyboard.capabilities.return_value = {ecodes.EV_KEY: [ecodes.KEY_A]}
        mouse = MagicMock()
        mouse.capabilities.return_value = {
            ecodes.EV_REL: [ecodes.REL_X, ecodes.REL_Y, ecodes.REL_WHEEL],
        }
        interceptor, _ec = self._build()
        result = interceptor._build_uinput_capabilities([keyboard, mouse])
        assert ecodes.REL_X in result[ecodes.EV_REL]
        assert ecodes.REL_Y in result[ecodes.EV_REL]
        assert ecodes.REL_WHEEL in result[ecodes.EV_REL]

    def test_abs_axes_carried_from_pointer(self):
        mouse = MagicMock()
        mouse.capabilities.return_value = {
            ecodes.EV_ABS: [ecodes.ABS_X, ecodes.ABS_Y, ecodes.ABS_PRESSURE],
        }
        interceptor, _ec = self._build()
        result = interceptor._build_uinput_capabilities([mouse])
        assert ecodes.ABS_X in result[ecodes.EV_ABS]
        assert ecodes.ABS_PRESSURE in result[ecodes.EV_ABS]

    def test_button_codes_carried_from_pointer(self):
        mouse = MagicMock()
        mouse.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.BTN_LEFT, ecodes.BTN_RIGHT, ecodes.BTN_TOUCH],
        }
        interceptor, _ec = self._build()
        result = interceptor._build_uinput_capabilities([mouse])
        assert ecodes.BTN_LEFT in result[ecodes.EV_KEY]
        assert ecodes.BTN_RIGHT in result[ecodes.EV_KEY]
        assert ecodes.BTN_TOUCH in result[ecodes.EV_KEY]


class TestHotkeyInterceptorResolveSectionCodes:
    """Test suite for _resolve_section_codes_for_devices."""

    def test_unions_section_codes_resolved_for_different_keyboards(
        self, mock_section_keycode_resolver
    ):
        """Each connected keyboard's layout-specific section key must trigger."""
        dev_a = MagicMock()
        dev_b = MagicMock()

        mock_section_keycode_resolver.resolve_for_device.side_effect = [[41], [96]]

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=mock_section_keycode_resolver,
            translator=MagicMock(),
        )

        result = interceptor._resolve_section_codes_for_devices([dev_a, dev_b])

        assert result == [41, 96]
        assert mock_section_keycode_resolver.resolve_for_device.call_count == 2

    def test_falls_back_to_configured_when_none_resolve(self, mock_settings):
        """Should fall back to configured keycodes when no device resolves."""
        fallback = [102]
        mock_settings.get_section_keycodes.return_value = fallback

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=mock_settings,
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        result = interceptor._resolve_section_codes_for_devices([])

        assert result == fallback


class TestHotkeyInterceptorForwardEvent:
    """Test suite for _forward_event."""

    def test_forwards_ev_key_events(self):
        """EV_KEY events should be forwarded via _forward_key_event."""
        from evdev import ecodes  # noqa: F811

        ui = MagicMock()
        event = MagicMock(type=ecodes.EV_KEY, code=4, value=1)

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        interceptor._forward_event(ui, event)

        ui.write.assert_called_once_with(ecodes.EV_KEY, 4, 1)
        ui.syn.assert_called_once()

    def test_non_ev_key_events_pass_through(self):
        """Non-EV_KEY events should be forwarded directly."""
        from evdev import ecodes  # noqa: F811

        ui = MagicMock()
        event = MagicMock(type=ecodes.EV_ABS, code=0, value=5)

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        interceptor._forward_event(ui, event)

        ui.write.assert_called_once_with(ecodes.EV_ABS, 0, 5)
        ui.syn.assert_called_once()

    def test_forwarding_trace_requires_explicit_key_logging(self):
        """General debug must not synchronously log every forwarded input event."""
        logger = MagicMock()
        ui = MagicMock()
        event = MagicMock(type=ecodes.EV_ABS, code=0, value=5)
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
            logger=logger,
        )
        logger.reset_mock()

        interceptor._forward_event(ui, event)

        logger.log_entry.assert_not_called()
        logger.verbose.assert_called_once()


class TestHotkeyInterceptorForwardKeyEvent:
    """Test suite for _forward_key_event."""

    def test_emits_clean_key_event(self):
        """Should emit EV_KEY with code and value, then syn."""
        from evdev import ecodes  # noqa: F811

        ui = MagicMock()
        event = MagicMock(type=ecodes.EV_KEY, code=42, value=1)

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        interceptor._forward_key_event(ui, event)

        ui.write.assert_called_once_with(ecodes.EV_KEY, 42, 1)
        ui.syn.assert_called_once()


def _make_interceptor():
    """Build a HotkeyInterceptor with fully mocked collaborators."""
    from src.interceptor import HotkeyInterceptor  # noqa: E402

    return HotkeyInterceptor(
        keyboard_finder=MagicMock(),
        hotkey_handler=MagicMock(),
        settings=MagicMock(),
        keystroke_emitter=MagicMock(),
        sequence_tracker=MagicMock(),
        section_keycode_resolver=MagicMock(),
        translator=MagicMock(),
    )


class TestHotkeyInterceptorHeldKeyTracking:
    """Forwarding tracks held keys so releases are never lost."""

    def test_press_then_release_balances_held_set(self):
        """A forwarded press is recorded as held and its release clears it."""
        from evdev import ecodes  # noqa: F811

        interceptor = _make_interceptor()
        ui = MagicMock()

        interceptor._forward_key_event(ui, MagicMock(code=ecodes.KEY_E, value=1))
        assert interceptor._held_keycodes == {ecodes.KEY_E}

        interceptor._forward_key_event(ui, MagicMock(code=ecodes.KEY_E, value=0))
        assert interceptor._held_keycodes == set()

    def test_orphan_autorepeat_is_promoted_to_press(self):
        """A repeat for a key with no press on record is emitted as a press.

        This is the post-reconnect / post-flush case: the display server never
        saw the press, so a bare repeat would leave the key stuck. Promoting it
        to a real press makes the eventual release balance it.
        """
        from evdev import ecodes  # noqa: F811

        interceptor = _make_interceptor()
        ui = MagicMock()

        interceptor._forward_key_event(ui, MagicMock(code=ecodes.KEY_E, value=2))

        ui.write.assert_called_once_with(ecodes.EV_KEY, ecodes.KEY_E, 1)
        assert interceptor._held_keycodes == {ecodes.KEY_E}

    def test_autorepeat_of_held_key_is_forwarded_unchanged(self):
        """A repeat for a key already pressed passes through as a repeat."""
        from evdev import ecodes  # noqa: F811

        interceptor = _make_interceptor()
        ui = MagicMock()

        interceptor._forward_key_event(ui, MagicMock(code=ecodes.KEY_E, value=1))
        ui.write.reset_mock()

        interceptor._forward_key_event(ui, MagicMock(code=ecodes.KEY_E, value=2))

        ui.write.assert_called_once_with(ecodes.EV_KEY, ecodes.KEY_E, 2)
        assert interceptor._held_keycodes == {ecodes.KEY_E}


class TestHotkeyInterceptorReleaseHeldKeys:
    """Teardown releases every key still held on the uinput device."""

    def test_releases_each_held_key_then_clears(self):
        """Every held keycode gets a release event and the set is emptied."""
        from evdev import ecodes  # noqa: F811

        interceptor = _make_interceptor()
        ui = MagicMock()
        interceptor._forward_key_event(ui, MagicMock(code=ecodes.KEY_E, value=1))
        interceptor._forward_key_event(ui, MagicMock(code=ecodes.KEY_LEFTSHIFT, value=1))
        ui.write.reset_mock()
        ui.syn.reset_mock()

        interceptor._release_held_keys(ui)

        released = {call.args for call in ui.write.call_args_list}
        assert released == {
            (ecodes.EV_KEY, ecodes.KEY_E, 0),
            (ecodes.EV_KEY, ecodes.KEY_LEFTSHIFT, 0),
        }
        ui.syn.assert_called_once()
        assert interceptor._held_keycodes == set()

    def test_noop_when_nothing_held(self):
        """With no held keys the release path writes nothing."""
        interceptor = _make_interceptor()
        ui = MagicMock()

        interceptor._release_held_keys(ui)

        ui.write.assert_not_called()

    def test_continues_after_write_error(self):
        """A failing release write is logged and the rest are still attempted."""
        from evdev import ecodes  # noqa: F811

        interceptor = _make_interceptor()
        ui = MagicMock()
        interceptor._held_keycodes = {ecodes.KEY_A, ecodes.KEY_B}
        ui.write.side_effect = [OSError("gone"), None]

        interceptor._release_held_keys(ui)

        assert ui.write.call_count == 2
        assert interceptor._held_keycodes == set()


class TestHotkeyInterceptorExecuteBinding:
    """Test suite for _execute_binding."""

    def test_delegates_to_hotkey_handler(self):
        """Should delegate a matched binding to the hotkey handler."""
        mock_binding = MagicMock(sequence="§", action="command")
        decision = MagicMock(binding=mock_binding, forward_event=False, flush_keycodes=None, command_text=None)

        ui = MagicMock()
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        interceptor._execute_binding(decision, ui)

        interceptor.hotkey_handler.handle.assert_called_once_with(mock_binding, ui, command_text=None)

    def test_noop_when_no_binding(self):
        """Should do nothing when decision has no binding."""
        decision = MagicMock(binding=None, forward_event=False, flush_keycodes=None)

        ui = MagicMock()
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        interceptor._execute_binding(decision, ui)

        interceptor.hotkey_handler.handle.assert_not_called()


class TestHotkeyInterceptorAnnounceBindings:
    """Test suite for _announce_bindings."""

    def test_prints_no_bindings_message(self):
        """Should print 'No bindings configured.' when empty."""
        mock_settings = MagicMock(get_bindings=MagicMock(return_value=[]))

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=mock_settings,
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        with patch("builtins.print") as mock_print:
            interceptor._announce_bindings()

        mock_print.assert_called_with("No bindings configured.")

    def test_prints_binding_summaries(self):
        """Should print each binding's sequence, description, and target."""
        binding = MagicMock(sequence="§", action="command", command="echo hi", description="Test")
        mock_settings = MagicMock(get_bindings=MagicMock(return_value=[binding]))

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=mock_settings,
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        with patch("builtins.print") as mock_print:
            interceptor._announce_bindings()

        # Should have printed "Configured bindings:" header and the binding line
        calls = [c[0][0] for c in mock_print.call_args_list]
        assert "Configured bindings:" in calls


class TestHotkeyInterceptorBindingTarget:
    """Test suite for _binding_target."""

    def test_returns_command_when_present(self):
        """Should return the command string when available."""
        binding = MagicMock(command="echo hello", path=None)
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        result = interceptor._binding_target(binding)
        assert result == "echo hello"

    def test_returns_path_when_no_command(self):
        """Should return the path when command is None."""
        binding = MagicMock(command=None, script=None, path="/some/dir")
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        result = interceptor._binding_target(binding)
        assert result == "/some/dir"


class TestHotkeyInterceptorAnnounceDevices:
    """Test suite for _announce_devices."""

    def test_prints_device_paths_and_names(self):
        """Should print each device's path and name."""
        dev1 = MagicMock()
        dev1.path = "/dev/input/event0"
        dev1.name = "Keyboard 1"
        dev2 = MagicMock()
        dev2.path = "/dev/input/event1"
        dev2.name = "Keyboard 2"

        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        with patch("builtins.print") as mock_print:
            interceptor._announce_devices([dev1, dev2])

        calls = [c[0][0] for c in mock_print.call_args_list]
        assert "Using devices:" in calls
        assert any("/dev/input/event0" in call for call in calls)
        assert any("Keyboard 1" in call for call in calls)
