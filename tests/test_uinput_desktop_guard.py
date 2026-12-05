"""The test suite must never hotplug production uinput names into Xorg."""

from evdev import UInput as RealUInput

from src import interceptor
from src import keystroke_emitter


def test_suite_does_not_bind_real_evdev_uinput():
    """Autouse fixture replaces UInput so pytest cannot start the DFP loop."""
    assert interceptor.UInput is not RealUInput
    assert keystroke_emitter.UInput is not RealUInput
    fake = interceptor.UInput({}, name="section-interceptor")
    assert fake.name == "section-interceptor"
    assert getattr(fake.device, "path", "").startswith("/dev/input/event-fake")


def test_interceptor_opens_stub_uinput_under_pytest():
    """Even without the conftest patch, pytest must not open /dev/uinput."""
    stub = interceptor._open_relay_uinput({}, "section-interceptor")
    assert stub is not RealUInput
    assert getattr(stub.device, "path", "").startswith("/dev/input/event-fake")
    stub.write()
    stub.close()
