"""Regression coverage for hybrid keyboard+pointer nodes (e.g. Logitech X2).

A Logitech gaming mouse often exposes one evdev node that reports both full
keyboard keycaps and ``REL_X``/``REL_Y`` movement. ``KeyboardFinder`` must keep
that pointer-first hybrid out of the permanent keyboard grab when a normal
keyboard is present, leaving its movement on the kernel/compositor path.

Pure mice and pointer-first hybrids only attach during menu-scoped pointer
capture. The temporary relay forwards a complete hardware packet before one
``SYN_REPORT`` instead of synchronizing every individual axis event.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from evdev import ecodes


def _hybrid_logitech_like_device(*, path: str = "/dev/input/event10") -> MagicMock:
    """Build a mock resembling Logitech X2 SUPERSTRIKE (kbd + mouse on one node)."""
    device = MagicMock()
    device.path = path
    device.name = "Logitech X2 SUPERSTRIKE"
    device.phys = "usb-0000:00:00.0-1/input2:1"
    # Alphabetic keys → keyboard finder; REL axes → pointer movement on same node.
    device.capabilities.return_value = {
        ecodes.EV_KEY: [
            ecodes.KEY_A,
            ecodes.KEY_B,
            ecodes.KEY_Q,
            ecodes.KEY_LEFTCTRL,
            ecodes.BTN_LEFT,
            ecodes.BTN_RIGHT,
        ],
        ecodes.EV_REL: [
            ecodes.REL_X,
            ecodes.REL_Y,
            ecodes.REL_WHEEL,
            ecodes.REL_WHEEL_HI_RES,
        ],
        ecodes.EV_MSC: [],
        ecodes.EV_LED: [],
    }
    return device


def _pure_mouse_device(*, path: str = "/dev/input/event6") -> MagicMock:
    """Build a pure pointer node (Razer/Keychron-style mouse, no letter keys)."""
    device = MagicMock()
    device.path = path
    device.name = "Razer Razer Naga V2 HyperSpeed Mouse"
    device.capabilities.return_value = {
        ecodes.EV_KEY: [ecodes.BTN_LEFT, ecodes.BTN_RIGHT, ecodes.BTN_MIDDLE],
        ecodes.EV_REL: [ecodes.REL_X, ecodes.REL_Y, ecodes.REL_WHEEL],
    }
    return device


class TestHybridDeviceKeyboardSelection:
    """KeyboardFinder avoids permanently grabbing pointer-first hybrids."""

    def test_hybrid_device_matches_keyboard_caps(self):
        """Hybrid nodes with letter keys are keyboard-capable (selection gate)."""
        from src.keyboard.finder import KeyboardFinder

        finder = KeyboardFinder(scorer=MagicMock())
        hybrid = _hybrid_logitech_like_device()
        keycodes = hybrid.capabilities()[ecodes.EV_KEY]

        assert finder._is_keyboard_caps(keycodes) is True

    def test_pure_mouse_does_not_match_keyboard_caps(self):
        """Pure mice with only BTN_* must not enter the permanent keyboard grab."""
        from src.keyboard.finder import KeyboardFinder

        finder = KeyboardFinder(scorer=MagicMock())
        mouse = _pure_mouse_device()
        keycodes = mouse.capabilities()[ecodes.EV_KEY]

        assert finder._is_keyboard_caps(keycodes) is False

    def test_discover_candidates_skips_hybrid_when_keyboard_is_available(self):
        """A normal keyboard keeps a pointer-first hybrid on the desktop path."""
        from src.keyboard.finder import KeyboardFinder

        hybrid = _hybrid_logitech_like_device()
        keyboard = MagicMock()
        keyboard.path = "/dev/input/event15"
        keyboard.name = "Keychron Keyboard"
        keyboard.phys = "usb-0000:00:00.0/input0"
        keyboard.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.KEY_A, ecodes.KEY_Q, ecodes.KEY_GRAVE],
        }
        finder = KeyboardFinder(scorer=MagicMock())

        with (
            patch(
                "src.keyboard.finder.list_devices",
                return_value=[hybrid.path, keyboard.path],
            ),
            patch.object(
                finder, "_open_device", side_effect=[hybrid, keyboard]
            ),
            patch(
                "src.keyboard.finder.is_virtual_uinput_device",
                return_value=False,
            ),
        ):
            candidates = finder._discover_candidates()

        assert [c.device for c in candidates] == [keyboard]
        hybrid.close.assert_called_once_with()
        keyboard.close.assert_not_called()

    def test_discover_candidates_uses_hybrid_only_as_last_keyboard_fallback(self):
        """A hybrid remains usable on a system with no normal keyboard node."""
        from src.keyboard.finder import KeyboardFinder

        hybrid = _hybrid_logitech_like_device()
        finder = KeyboardFinder(scorer=MagicMock())

        with (
            patch("src.keyboard.finder.list_devices", return_value=[hybrid.path]),
            patch.object(finder, "_open_device", return_value=hybrid),
            patch("src.keyboard.finder.is_virtual_uinput_device", return_value=False),
        ):
            candidates = finder._discover_candidates()

        assert [candidate.device for candidate in candidates] == [hybrid]
        hybrid.close.assert_not_called()


class TestHybridRelSoftwareRelayPath:
    """EV_REL on a grabbed hybrid keyboard node is software-relayed end-to-end."""

    def test_router_always_forwards_rel_motion(self):
        """Non-EV_KEY events (including REL_X) always request forward."""
        from src.hotkey.event_router import EventRouter
        from src.keyboard.translator import KeyTranslator

        router = EventRouter(
            section_keycodes=[ecodes.KEY_GRAVE],
            section_chars=["§"],
            bindings=[],
            translator=KeyTranslator(),
        )
        move = MagicMock(
            type=ecodes.EV_REL, code=ecodes.REL_X, value=12, sec=0, usec=0
        )

        forward, binding, flush = router.route(move)

        assert forward is True
        assert binding is None
        assert flush is None

    def test_forward_event_writes_rel_and_syns(self):
        """Each REL event is emitted through uinput with an immediate syn."""
        from src.interceptor import HotkeyInterceptor

        ui = MagicMock()
        event = MagicMock(type=ecodes.EV_REL, code=ecodes.REL_X, value=7)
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

        ui.write.assert_called_once_with(ecodes.EV_REL, ecodes.REL_X, 7)
        ui.syn.assert_called_once()

    def test_handle_keyboard_event_relays_forwarded_rel_motion(self):
        """Keyboard-session path relays hybrid REL via sequence decision + forward."""
        from src.hotkey.sequence_tracker import SequenceDecision
        from src.interceptor import HotkeyInterceptor

        ui = MagicMock()
        event = MagicMock(type=ecodes.EV_REL, code=ecodes.REL_Y, value=-3)
        tracker = MagicMock()
        tracker.handle_event.return_value = SequenceDecision(forward_event=True)
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=tracker,
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        interceptor._handle_keyboard_event(ui, event)

        tracker.handle_event.assert_called_once_with(event)
        ui.write.assert_called_once_with(ecodes.EV_REL, ecodes.REL_Y, -3)
        ui.syn.assert_called_once()

    def test_uinput_capabilities_include_hybrid_rel_axes(self):
        """Forwarding uinput must advertise hybrid REL axes or the kernel drops them."""
        from src.interceptor import HotkeyInterceptor

        hybrid = _hybrid_logitech_like_device()
        interceptor = HotkeyInterceptor(
            keyboard_finder=MagicMock(),
            hotkey_handler=MagicMock(),
            settings=MagicMock(),
            keystroke_emitter=MagicMock(),
            sequence_tracker=MagicMock(),
            section_keycode_resolver=MagicMock(),
            translator=MagicMock(),
        )

        caps = interceptor._build_uinput_capabilities([hybrid])

        assert ecodes.REL_X in caps[ecodes.EV_REL]
        assert ecodes.REL_Y in caps[ecodes.EV_REL]
        assert ecodes.REL_WHEEL in caps[ecodes.EV_REL]
        assert ecodes.KEY_A in caps[ecodes.EV_KEY]
