"""Tests for src/keyboard/pointer_finder.py — PointerFinder."""

from unittest.mock import MagicMock, patch

from evdev import ecodes


class TestPointerFinder:
    """Test suite for PointerFinder."""

    def test_init_stores_logger(self):
        from src.keyboard.pointer_finder import PointerFinder

        finder = PointerFinder(logger=MagicMock())
        assert finder.logger is not None

    def test_find_pointers_grabs_wheel_capable_devices(self):
        from src.keyboard.pointer_finder import PointerFinder

        mouse = MagicMock()
        mouse.path = "/dev/input/event9"
        mouse.name = "Test Mouse"
        mouse.phys = "usb-0000:00:00.0"
        mouse.capabilities.return_value = {
            ecodes.EV_REL: [ecodes.REL_WHEEL, ecodes.REL_HWHEEL],
        }

        keyboard_only = MagicMock()
        keyboard_only.path = "/dev/input/event0"
        keyboard_only.name = "Keyboard"
        keyboard_only.capabilities.return_value = {ecodes.EV_KEY: [ecodes.KEY_A]}

        finder = PointerFinder(logger=MagicMock())
        with (
            patch("src.keyboard.pointer_finder.list_devices", return_value=["/dev/input/event9", "/dev/input/event0"]),
            patch.object(finder, "_open_device", side_effect=[mouse, keyboard_only]),
        ):
            result = finder.find_pointers()

        assert result == [mouse]
        mouse.grab.assert_called_once_with()
        keyboard_only.close.assert_called_once_with()

    def test_find_pointers_skips_excluded_paths(self):
        from src.keyboard.pointer_finder import PointerFinder

        mouse = MagicMock()
        mouse.path = "/dev/input/event9"
        mouse.name = "Combo Device"
        mouse.phys = "usb"
        mouse.capabilities.return_value = {ecodes.EV_REL: [ecodes.REL_WHEEL]}

        finder = PointerFinder(logger=MagicMock())
        with (
            patch("src.keyboard.pointer_finder.list_devices", return_value=["/dev/input/event9"]),
            patch.object(finder, "_open_device", return_value=mouse),
        ):
            result = finder.find_pointers(exclude_paths={"/dev/input/event9"})

        assert result == []
        mouse.grab.assert_not_called()
        mouse.close.assert_not_called()

    def test_find_pointers_at_paths_avoids_a_second_global_device_scan(self):
        """§ capture should grab cached wheel paths without scanning every node."""
        from src.keyboard.pointer_finder import PointerFinder

        mouse = MagicMock()
        mouse.path = "/dev/input/event9"
        mouse.name = "Mouse"
        mouse.phys = "usb"
        mouse.capabilities.return_value = {ecodes.EV_REL: [ecodes.REL_WHEEL]}
        finder = PointerFinder(logger=MagicMock())

        with (
            patch("src.keyboard.pointer_finder.list_devices") as list_devices,
            patch.object(finder, "_open_device", return_value=mouse),
        ):
            result = finder.find_pointers_at_paths([mouse.path])

        assert result == [mouse]
        mouse.grab.assert_called_once_with()
        list_devices.assert_not_called()

    def test_find_pointers_ignores_forwarding_device(self):
        from src.keyboard.finder import FORWARDING_DEVICE_NAME
        from src.keyboard.pointer_finder import PointerFinder

        mouse = MagicMock()
        mouse.path = "/dev/input/event8"
        mouse.name = FORWARDING_DEVICE_NAME
        mouse.capabilities.return_value = {ecodes.EV_REL: [ecodes.REL_WHEEL]}

        finder = PointerFinder(logger=MagicMock())
        with (
            patch("src.keyboard.pointer_finder.list_devices", return_value=["/dev/input/event8"]),
            patch.object(finder, "_open_device", return_value=mouse),
        ):
            result = finder.find_pointers()

        assert result == []
        mouse.close.assert_called_once_with()

    def test_find_pointers_grabs_foreign_relay_output(self):
        """A foreign relay's virtual pointer is grabbable wheel input.

        When another program exclusively owns the physical mouse, its uinput
        node is the only device still carrying wheel events; grabbing it is
        the only way to stop the desktop scrolling behind the § menu.
        """
        from src.keyboard.pointer_finder import PointerFinder

        virtual_pointer = MagicMock()
        virtual_pointer.path = "/dev/input/event30"
        virtual_pointer.name = "ctrl-back-window-tiler"
        virtual_pointer.phys = "py-evdev-uinput"
        virtual_pointer.capabilities.return_value = {ecodes.EV_REL: [ecodes.REL_WHEEL]}

        finder = PointerFinder(logger=MagicMock())
        with (
            patch("src.keyboard.pointer_finder.list_devices", return_value=[virtual_pointer.path]),
            patch.object(finder, "_open_device", return_value=virtual_pointer),
        ):
            result = finder.find_pointers()

        assert result == [virtual_pointer]
        virtual_pointer.grab.assert_called_once_with()

    def test_find_pointers_never_grabs_own_wheel_output(self):
        """Grabbing our own wheel uinput would echo forwarded events forever."""
        from src.keyboard.finder import WHEEL_FORWARDING_DEVICE_NAME
        from src.keyboard.pointer_finder import PointerFinder

        own_output = MagicMock()
        own_output.path = "/dev/input/event31"
        own_output.name = WHEEL_FORWARDING_DEVICE_NAME
        own_output.phys = "py-evdev-uinput"
        own_output.capabilities.return_value = {ecodes.EV_REL: [ecodes.REL_WHEEL]}

        finder = PointerFinder(logger=MagicMock())
        with (
            patch("src.keyboard.pointer_finder.list_devices", return_value=[own_output.path]),
            patch.object(finder, "_open_device", return_value=own_output),
        ):
            result = finder.find_pointers()

        assert result == []
        own_output.grab.assert_not_called()
        own_output.close.assert_called_once_with()

    def test_discover_pointer_paths_includes_foreign_relay_but_not_own_output(self):
        """Background discovery caches foreign relay outputs for § capture."""
        from src.keyboard.finder import WHEEL_FORWARDING_DEVICE_NAME
        from src.keyboard.pointer_finder import PointerFinder

        foreign = MagicMock()
        foreign.path = "/dev/input/event30"
        foreign.name = "ctrl-back-window-tiler"
        foreign.phys = "py-evdev-uinput"
        foreign.capabilities.return_value = {ecodes.EV_REL: [ecodes.REL_WHEEL]}

        own = MagicMock()
        own.path = "/dev/input/event31"
        own.name = WHEEL_FORWARDING_DEVICE_NAME
        own.phys = "py-evdev-uinput"
        own.capabilities.return_value = {ecodes.EV_REL: [ecodes.REL_WHEEL]}

        finder = PointerFinder(logger=MagicMock())
        with (
            patch(
                "src.keyboard.pointer_finder.list_devices",
                return_value=[foreign.path, own.path],
            ),
            patch.object(finder, "_open_device", side_effect=[foreign, own]),
        ):
            paths = finder.discover_pointer_paths()

        assert paths == [foreign.path]

    def test_find_pointers_continues_when_one_device_is_busy(self):
        from src.keyboard.pointer_finder import PointerFinder

        busy = MagicMock()
        busy.path = "/dev/input/event4"
        busy.name = "Busy Mouse"
        busy.phys = "usb"
        busy.capabilities.return_value = {ecodes.EV_REL: [ecodes.REL_WHEEL]}
        busy.grab.side_effect = OSError(16, "Device or resource busy")

        free = MagicMock()
        free.path = "/dev/input/event6"
        free.name = "Free Mouse"
        free.phys = "usb"
        free.capabilities.return_value = {ecodes.EV_REL: [ecodes.REL_WHEEL]}

        finder = PointerFinder(logger=MagicMock())
        with (
            patch(
                "src.keyboard.pointer_finder.list_devices",
                return_value=["/dev/input/event4", "/dev/input/event6"],
            ),
            patch.object(finder, "_open_device", side_effect=[busy, free]),
        ):
            result = finder.find_pointers()

        assert result == [free]
        busy.close.assert_called_once_with()
        free.grab.assert_called_once_with()


def test_pointer_discovery_closes_failed_probes_and_never_grabs():
    """Ensure an unplugged mouse cannot hide the next available wheel path.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.keyboard.pointer_finder import PointerFinder

    gone, wheel = MagicMock(), MagicMock()
    gone.capabilities.side_effect = OSError("removed")
    wheel.capabilities.return_value = {ecodes.EV_REL: [ecodes.REL_WHEEL]}
    finder = PointerFinder(logger=MagicMock())
    with (
        patch("src.keyboard.pointer_finder.list_devices", return_value=["c", "a", "b"]),
        patch.object(finder, "_open_device", side_effect=[gone, wheel]) as opened,
    ):
        assert finder.discover_pointer_paths({"b"}) == ["c"]
    assert [call.args[0] for call in opened.call_args_list] == ["a", "c"]
    for device in (gone, wheel):
        device.close.assert_called_once_with()
        device.grab.assert_not_called()
    print(None)
