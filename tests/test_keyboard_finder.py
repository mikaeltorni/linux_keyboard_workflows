"""Tests for src/keyboard_finder.py — KeyboardFinder."""

from unittest.mock import MagicMock, patch

import pytest

from evdev import ecodes


class TestKeyboardCandidate:
    """Test suite for KeyboardCandidate dataclass."""

    def test_frozen(self):
        """KeyboardCandidate should be immutable (frozen)."""
        from src.keyboard.finder import KeyboardCandidate

        mock_device = MagicMock()
        candidate = KeyboardCandidate(device=mock_device, keycodes=[1, 2])
        with pytest.raises(Exception):
            candidate.device = None


class TestRankedKeyboard:
    """Test suite for RankedKeyboard dataclass."""

    def test_frozen(self):
        """RankedKeyboard should be immutable (frozen)."""
        from src.keyboard.finder import RankedKeyboard

        mock_device = MagicMock()
        ranked = RankedKeyboard(score=10, device=mock_device, keycodes=[1])
        with pytest.raises(Exception):
            ranked.score = 20


class TestKeyboardFinder:
    """Test suite for KeyboardFinder."""

    def test_init_stores_scorer(self):
        """__init__ should store the scorer reference."""
        from src.keyboard.finder import KeyboardFinder

        mock_scorer = MagicMock()
        finder = KeyboardFinder(scorer=mock_scorer)
        assert finder.scorer is mock_scorer

    def test_is_keyboard_caps_returns_true_for_a_key(self):
        """_is_keyboard_caps should return True when KEY_A is present."""
        from src.keyboard.finder import KeyboardFinder

        mock_scorer = MagicMock()
        finder = KeyboardFinder(scorer=mock_scorer)

        assert finder._is_keyboard_caps([ecodes.KEY_A]) is True

    def test_is_keyboard_caps_returns_true_for_q_key(self):
        """_is_keyboard_caps should return True when KEY_Q is present."""
        from src.keyboard.finder import KeyboardFinder

        mock_scorer = MagicMock()
        finder = KeyboardFinder(scorer=mock_scorer)

        assert finder._is_keyboard_caps([ecodes.KEY_Q]) is True

    def test_is_keyboard_caps_returns_false_for_non_keyboard(self):
        """_is_keyboard_caps should return False for non-keyboard keycodes."""
        from src.keyboard.finder import KeyboardFinder

        mock_scorer = MagicMock()
        finder = KeyboardFinder(scorer=mock_scorer)

        assert finder._is_keyboard_caps([ecodes.KEY_VOLUMEUP]) is False

    def test_filter_by_preference_returns_all_when_no_preferred(self):
        """_filter_by_preference should return all ranked devices when preferred_keycodes is None."""
        from src.keyboard.finder import KeyboardFinder, RankedKeyboard

        mock_scorer = MagicMock()
        finder = KeyboardFinder(scorer=mock_scorer)

        mock_device1 = MagicMock()
        mock_device2 = MagicMock()
        ranked = [
            RankedKeyboard(score=10, device=mock_device1, keycodes=[1]),
            RankedKeyboard(score=5, device=mock_device2, keycodes=[2]),
        ]

        result = finder._filter_by_preference(ranked, preferred_keycodes=None)
        assert len(result) == 2

    def test_filter_by_preference_orders_matches_without_dropping_keyboards(self):
        """A layout preference must never disable another connected keyboard."""
        from src.keyboard.finder import KeyboardFinder, RankedKeyboard

        mock_scorer = MagicMock()
        finder = KeyboardFinder(scorer=mock_scorer)

        mock_device1 = MagicMock()
        mock_device2 = MagicMock()
        ranked = [
            RankedKeyboard(score=10, device=mock_device1, keycodes=[ecodes.KEY_A]),
            RankedKeyboard(score=5, device=mock_device2, keycodes=[ecodes.KEY_GRAVE]),
        ]

        result = finder._filter_by_preference(ranked, preferred_keycodes=[ecodes.KEY_GRAVE])

        assert [entry.device for entry in result] == [mock_device2, mock_device1]

    def test_select_all_devices_preserves_ranked_order(self):
        """Scores may order keyboards but must never disable a model."""
        from src.keyboard.finder import KeyboardFinder, RankedKeyboard

        mock_scorer = MagicMock()
        finder = KeyboardFinder(scorer=mock_scorer)

        mock_device1 = MagicMock()
        mock_device2 = MagicMock()
        mock_device3 = MagicMock()
        ranked = [
            RankedKeyboard(score=10, device=mock_device1, keycodes=[1]),
            RankedKeyboard(score=10, device=mock_device2, keycodes=[2]),
            RankedKeyboard(score=5, device=mock_device3, keycodes=[3]),
        ]

        result = finder._select_all_devices(ranked)
        assert [entry.device for entry in result] == [
            mock_device1,
            mock_device2,
            mock_device3,
        ]

    def test_select_all_devices_empty_returns_empty(self):
        """_select_all_devices should return empty list when input is empty."""
        from src.keyboard.finder import KeyboardFinder

        mock_scorer = MagicMock()
        finder = KeyboardFinder(scorer=mock_scorer)

        result = finder._select_all_devices([])
        assert result == []

    def test_open_device_returns_none_on_oserror(self):
        """_open_device should return None when the device cannot be opened."""
        from src.keyboard.finder import KeyboardFinder

        mock_scorer = MagicMock()
        finder = KeyboardFinder(scorer=mock_scorer)

        with patch("src.keyboard.finder.InputDevice", side_effect=OSError("Permission denied")):
            result = finder._open_device("/dev/input/nonexistent")

        assert result is None

    def test_get_device_keycodes_returns_ev_key_codes(self):
        """_get_device_keycodes should return EV_KEY codes from device capabilities."""
        from src.keyboard.finder import KeyboardFinder

        mock_scorer = MagicMock()
        finder = KeyboardFinder(scorer=mock_scorer)

        mock_device = MagicMock()
        mock_device.capabilities.return_value = {1: [ecodes.KEY_A, ecodes.KEY_B]}

        keycodes = finder._get_device_keycodes(mock_device)
        assert ecodes.KEY_A in keycodes
        assert ecodes.KEY_B in keycodes

    def test_discovery_skips_device_removed_during_capability_probe(self):
        """A hotplug race must not terminate discovery of remaining devices."""
        from src.keyboard.finder import KeyboardFinder

        removed = MagicMock()
        removed.capabilities.side_effect = OSError(19, "No such device")
        available = MagicMock()
        available.capabilities.return_value = {1: [ecodes.KEY_A]}
        finder = KeyboardFinder(scorer=MagicMock())

        with (
            patch("src.keyboard.finder.list_devices", return_value=["event1", "event2"]),
            patch.object(finder, "_open_device", side_effect=[removed, available]),
        ):
            result = finder._discover_candidates()

        assert [candidate.device for candidate in result] == [available]
        removed.close.assert_called_once_with()

    def test_grab_failure_releases_devices_before_retry(self):
        """Partially grabbed candidates must be released after a hotplug race."""
        from src.keyboard.finder import KeyboardFinder, NoKeyboardDevicesError, RankedKeyboard

        first = MagicMock()
        second = MagicMock()
        second.grab.side_effect = OSError(19, "No such device")
        ranked = [
            RankedKeyboard(score=10, device=first, keycodes=[ecodes.KEY_A]),
            RankedKeyboard(score=10, device=second, keycodes=[ecodes.KEY_A]),
        ]
        finder = KeyboardFinder(scorer=MagicMock())

        with pytest.raises(NoKeyboardDevicesError):
            finder._grab_devices(ranked)

        first.ungrab.assert_called_once_with()
        first.close.assert_called_once_with()
        second.close.assert_called_once_with()

    def test_find_keyboards_grabs_every_ranked_keyboard(self):
        """Different keyboard models must work concurrently regardless of score."""
        from src.keyboard.finder import KeyboardCandidate, KeyboardFinder

        selected = MagicMock(path="event1")
        unselected = MagicMock(path="event2")
        finder = KeyboardFinder(scorer=MagicMock())
        candidates = [
            KeyboardCandidate(device=selected, keycodes=[ecodes.KEY_A]),
            KeyboardCandidate(device=unselected, keycodes=[ecodes.KEY_A]),
        ]
        ranked = [
            MagicMock(score=10, device=selected, keycodes=[ecodes.KEY_A]),
            MagicMock(score=5, device=unselected, keycodes=[ecodes.KEY_A]),
        ]

        with (
            patch.object(finder, "_discover_candidates", return_value=candidates),
            patch.object(finder, "_rank_candidates", return_value=ranked),
            patch.object(finder, "_print_candidates"),
            patch.object(finder, "_grab_devices") as grab_devices,
        ):
            result = finder.find_keyboards()

        assert result == [selected, unselected]
        grab_devices.assert_called_once_with(ranked)
        selected.close.assert_not_called()
        unselected.close.assert_not_called()

    def test_discovery_ignores_its_own_forwarding_device(self):
        """The section-interceptor uinput node must never feed back into itself."""
        from src.keyboard.finder import KeyboardFinder

        own_uinput = MagicMock(name="section-interceptor")
        own_uinput.name = "section-interceptor"
        own_uinput.capabilities.return_value = {1: [ecodes.KEY_A]}
        physical = MagicMock(name="Other Brand Keyboard")
        physical.name = "Other Brand Keyboard"
        physical.capabilities.return_value = {1: [ecodes.KEY_A]}
        finder = KeyboardFinder(scorer=MagicMock())

        with (
            patch("src.keyboard.finder.list_devices", return_value=["event1", "event2"]),
            patch.object(finder, "_open_device", side_effect=[own_uinput, physical]),
        ):
            result = finder._discover_candidates()

        assert [candidate.device for candidate in result] == [physical]
        own_uinput.close.assert_called_once_with()

    def test_discovery_ignores_other_uinput_devices(self):
        """Another program's virtual keyboard must not enter the relay chain."""
        from src.keyboard.finder import KeyboardFinder

        other_uinput = MagicMock()
        other_uinput.path = "event30"
        other_uinput.name = "ctrl-back-window-tiler"
        other_uinput.phys = "py-evdev-uinput"
        other_uinput.capabilities.return_value = {ecodes.EV_KEY: [ecodes.KEY_A]}
        physical = MagicMock()
        physical.path = "event15"
        physical.name = "Physical Keyboard"
        physical.phys = "usb-0000:00:00.0/input0"
        physical.capabilities.return_value = {ecodes.EV_KEY: [ecodes.KEY_A]}
        finder = KeyboardFinder(scorer=MagicMock())

        with (
            patch("src.keyboard.finder.list_devices", return_value=["event30", "event15"]),
            patch.object(finder, "_open_device", side_effect=[other_uinput, physical]),
        ):
            result = finder._discover_candidates()

        assert [candidate.device for candidate in result] == [physical]
        other_uinput.close.assert_called_once_with()


class TestWaitForAllKeysReleased:
    """Test suite for the pre-grab wait-for-release guard."""

    def _make_finder(self):
        from src.keyboard.finder import KeyboardFinder

        return KeyboardFinder(scorer=MagicMock(), logger=MagicMock())

    def _ranked(self, device):
        from src.keyboard.finder import RankedKeyboard

        return [RankedKeyboard(score=10, device=device, keycodes=[1])]

    def test_grab_waits_until_keys_released(self):
        """_grab_devices should poll active_keys and only grab once empty."""
        finder = self._make_finder()
        mock_device = MagicMock()
        mock_device.active_keys.side_effect = [[18], [18, 19], []]

        with patch("src.keyboard.finder.time.sleep") as mock_sleep:
            finder._grab_devices(self._ranked(mock_device))

        assert mock_device.active_keys.call_count == 3
        assert mock_sleep.call_count == 2
        mock_device.grab.assert_called_once()

    def test_grab_proceeds_after_timeout_with_stuck_key(self):
        """A hardware-stuck key must not prevent startup; warn and grab anyway."""
        finder = self._make_finder()
        mock_device = MagicMock()
        mock_device.active_keys.return_value = [41]

        with (
            patch("src.keyboard.finder.time.sleep"),
            patch(
                "src.keyboard.finder.time.monotonic",
                side_effect=[0.0, 0.0, 100.0],
            ),
        ):
            finder._grab_devices(self._ranked(mock_device))

        mock_device.grab.assert_called_once()
        finder.logger.warn.assert_any_call(
            "keyboard_finder.py_grab_with_keys_still_held",
            held_keycodes=[41],
        )

    def test_grab_does_not_wait_when_no_keys_held(self):
        """No held keys means no sleeping before the grab."""
        finder = self._make_finder()
        mock_device = MagicMock()
        mock_device.active_keys.return_value = []

        with patch("src.keyboard.finder.time.sleep") as mock_sleep:
            finder._grab_devices(self._ranked(mock_device))

        mock_sleep.assert_not_called()
        mock_device.grab.assert_called_once()

    def test_active_keys_oserror_does_not_block_grab(self):
        """A vanished device mid-wait must fall through to the grab path."""
        finder = self._make_finder()
        mock_device = MagicMock()
        mock_device.active_keys.side_effect = OSError("gone")

        with patch("src.keyboard.finder.time.sleep") as mock_sleep:
            finder._grab_devices(self._ranked(mock_device))

        mock_sleep.assert_not_called()
        mock_device.grab.assert_called_once()


@pytest.mark.parametrize("name, path, ids, count, expected", [
    ("AT Translated keyboard", "usb/input0", (2, 1), 71, 10),
    ("Virtual KBD Consumer Control", "", (1, 1), 70, -6),
    ("System Control", "usb/input1", (1, 2), 0, 1),
    (None, None, (2, 1), 70, 0),
])
def test_keyboard_preference(name, path, ids, count, expected):
    """Check how hardware and virtual devices rank at the key-count boundary.
    Parameters: name - device label; path - physical port; ids - vendor and product; count - keys; expected - ranking.
    Returns: None.
    """
    print(f"name={name} path={path} ids={ids} count={count} expected={expected}")
    from src.keyboard.scorer import DeviceScorer

    device = MagicMock()
    device.name, device.phys = name, path
    device.info.vendor, device.info.product = ids
    assert DeviceScorer().score(device, list(range(count))) == expected
    print(None)


def test_find_keyboards_preserves_ties_and_grabs_all_physical_devices():
    """Exercise discovery, scoring, stable preference and grabs together.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.keyboard.finder import KeyboardFinder

    devices = {}
    for path, keys in [("c", [ecodes.KEY_A]), ("b", [ecodes.KEY_Q]), ("a", [ecodes.KEY_Q])]:
        device = MagicMock(path=path, phys="usb")
        device.name = path
        device.capabilities.return_value = {ecodes.EV_KEY: keys}
        device.active_keys.return_value = []
        devices[path] = device
    scorer = MagicMock()
    scorer.score.side_effect = lambda device, keys: 5 if device.path == "c" else 1
    finder = KeyboardFinder(scorer)
    with (
        patch("src.keyboard.finder.list_devices", return_value=list(devices)),
        patch("src.keyboard.finder.InputDevice", side_effect=devices.__getitem__),
    ):
        result = finder.find_keyboards([ecodes.KEY_Q])
    assert [device.path for device in result] == ["a", "b", "c"]
    for device in devices.values():
        device.grab.assert_called_once_with()
    print(None)
