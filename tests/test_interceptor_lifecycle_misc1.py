"""Tests for test_interceptor_lifecycle: misc1 scenarios (moved from tests/test_interceptor_lifecycle.py)."""

from tests.fake_devices import FAKE_FD
from tests.test_interceptor_lifecycle_support import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_support import _order_keyboard_batch  # noqa: F401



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
        device = MagicMock(fd=FAKE_FD)
        device.read.return_value = [MagicMock(type=ecodes.EV_KEY, code=ecodes.KEY_DOWN, value=1)]
        interceptor = HotkeyInterceptor(MagicMock(), MagicMock(), MagicMock(), MagicMock(), tracker, MagicMock(), MagicMock())
        ui = MagicMock()
        with patch("select.select", side_effect=iter([([FAKE_FD], [], []), ([], [], [])])):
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
    device = MagicMock(fd=FAKE_FD)
    device.read.return_value = [MagicMock(type=ecodes.EV_KEY, code=ecodes.KEY_A, value=1)]
    interceptor = HotkeyInterceptor(MagicMock(), MagicMock(), MagicMock(), MagicMock(), tracker, MagicMock(), MagicMock())
    ui = MagicMock()
    with patch("select.select", side_effect=iter([([FAKE_FD], [], []), ([], [], [])])):
        interceptor._event_loop([device], ui)
    ui.write.assert_called_once_with(ecodes.EV_KEY, ecodes.KEY_A, 1)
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
        device = MagicMock(fd=FAKE_FD)
        device.read.return_value = [MagicMock(type=ecodes.EV_KEY, code=code, value=1) for code in (ecodes.KEY_PLAYPAUSE, ecodes.KEY_A)]
        interceptor = HotkeyInterceptor(MagicMock(), MagicMock(), MagicMock(), MagicMock(), tracker, MagicMock(), MagicMock())
        ui = MagicMock()
        with patch("select.select", side_effect=iter([([FAKE_FD], [], []), ([], [], [])])):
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
