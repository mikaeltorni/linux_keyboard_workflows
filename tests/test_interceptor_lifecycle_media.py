"""Tests for test_interceptor_lifecycle: media scenarios (moved from tests/test_interceptor_lifecycle.py)."""

from tests.fake_devices import FAKE_FD
from tests.test_interceptor_lifecycle_support import *  # noqa: F401,F403
from tests.test_interceptor_lifecycle_support import _order_keyboard_batch  # noqa: F401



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
        device = MagicMock(fd=FAKE_FD)
        codes = [ecodes.KEY_PLAYPAUSE, ecodes.KEY_PLAY, ecodes.KEY_PAUSECD, ecodes.KEY_PREVIOUSSONG, ecodes.KEY_NEXTSONG, ecodes.KEY_STOPCD, ecodes.KEY_REWIND, ecodes.KEY_FASTFORWARD, ecodes.KEY_PLAYCD, ecodes.KEY_PAUSE, ecodes.KEY_STOP, ecodes.KEY_MEDIA_REPEAT, ecodes.KEY_NEXT, ecodes.KEY_PREVIOUS, ecodes.KEY_MICMUTE, ecodes.KEY_UNMUTE]
        device.read.return_value = [MagicMock(type=ecodes.EV_KEY, code=code, value=value) for code in codes for value in (1, 0)]
        interceptor = HotkeyInterceptor(MagicMock(), MagicMock(), MagicMock(), MagicMock(), tracker, MagicMock(), MagicMock())
        ui = MagicMock()
        with patch("select.select", side_effect=iter([([FAKE_FD], [], []), ([], [], [])])):
            interceptor._event_loop([device], ui)
        assert ui.write.call_count == len(codes) * 2
        assert receiver.recv(100).startswith(b"media:")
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
