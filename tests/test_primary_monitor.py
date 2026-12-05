"""Tests for main-monitor discovery used as the default window placement."""

from __future__ import annotations

import subprocess

import pytest

from src.notes.primary_monitor import (
    PRIMARY_MONITOR_ENV,
    default_placement_monitor,
    monitor_layout_signature,
    probe_primary_monitor,
    refresh_primary_monitor,
    reset_primary_monitor_cache,
    resolve_primary_monitor,
)
from src.notes.xrandr_current import cached_monitor_geometry, xrandr_current_argv


def test_xrandr_current_argv_never_hardware_probes():
    """NVIDIA X11 treats bare xrandr --query as a DFP walk; --current is required."""
    assert xrandr_current_argv("--query") == ["xrandr", "--current", "--query"]

# Trimmed real ``GetCurrentState`` reply: three logical monitors whose second
# entry (DP-3) is primary, so the expected answer is monitor 2.
DISPLAY_CONFIG_PAYLOAD = (
    "(uint32 1, [(('DP-1', 'GSM', 'LG HDR 4K', '0x0004b7f5'), "
    "[('3840x2160@59.997', 3840, 2160, 59.996623992919922, 1.0, [1.0, 2.0], "
    "{'is-current': <true>})], {'is-builtin': <false>}), "
    "(('DP-3', 'SAM', 'Odyssey G70B', 'H1AK500000'), "
    "[('3840x2160@120.000', 3840, 2160, 120.0, 1.0, [1.0], {'is-current': <true>})], "
    "{'is-builtin': <false>})], "
    "[(0, 0, 1.0, uint32 0, false, [('DP-1', 'GSM', 'LG HDR 4K', '0x0004b7f5')], "
    "@a{sv} {}), (0, 2160, 1.0, 0, true, "
    "[('DP-3', 'SAM', 'Odyssey G70B', 'H1AK500000')], {}), "
    "(3840, 1523, 1.0, 3, false, [('HDMI-1', 'SAM', 'LU28R55', 'H4ZN600735')], {})], "
    "{'renderer': <'native'>})"
)

XRANDR_QUERY_PAYLOAD = """Screen 0: minimum 320 x 200, current 6000 x 5363
DP-1 connected 3840x2160+0+0 (normal left inverted right x axis y axis) 600mm x 340mm
   3840x2160     59.99*+
DP-3 connected primary 3840x2160+0+2160 (normal left inverted right) 700mm x 390mm
   3840x2160    120.00*+
HDMI-1 connected 2160x3840+3840+1523 right (normal left inverted right) 630mm x 360mm
DP-2 disconnected (normal left inverted right x axis y axis)
"""



class FakeRunner:
    """Injectable ``subprocess.run`` returning canned output per tool."""

    def __init__(self, outputs: dict[str, str], *, status: int = 0):
        self.outputs = outputs
        self.status = status
        self.calls: list[list[str]] = []

    def __call__(self, argv, **_kwargs):
        self.calls.append(list(argv))
        tool = argv[0].rsplit("/", 1)[-1]
        if tool not in self.outputs:
            return subprocess.CompletedProcess(argv, 1, "", "missing")
        return subprocess.CompletedProcess(argv, self.status, self.outputs[tool], "")

    @property
    def tools(self) -> list[str]:
        """Names of the executables invoked so far, in call order."""
        return [call[0].rsplit("/", 1)[-1] for call in self.calls]


def which_all(name: str) -> str:
    """Pretend every probe tool is installed."""
    return f"/usr/bin/{name}"


@pytest.fixture(autouse=True)
def _clear_cache():
    """Keep the module-level probe cache from leaking between tests."""
    reset_primary_monitor_cache()
    yield
    reset_primary_monitor_cache()


def test_display_config_primary_logical_monitor_wins():
    run = FakeRunner({"gdbus": DISPLAY_CONFIG_PAYLOAD})
    assert probe_primary_monitor(run=run, which=which_all, environ={}) == 2
    assert run.tools == ["gdbus"]


def test_xrandr_query_order_used_when_display_config_is_unavailable():
    run = FakeRunner({"xrandr": XRANDR_QUERY_PAYLOAD})
    # DP-1 is the first active output, DP-3 the second and the primary one, so
    # the answer must be 2 — not the listmonitors ordering, which puts the
    # primary output first.
    assert probe_primary_monitor(run=run, which=which_all, environ={}) == 2
    assert run.tools == ["gdbus", "xrandr"]


def test_environment_override_short_circuits_every_probe():
    run = FakeRunner({"gdbus": DISPLAY_CONFIG_PAYLOAD})
    monitor = probe_primary_monitor(
        run=run, which=which_all, environ={PRIMARY_MONITOR_ENV: "3"}
    )
    assert monitor == 3
    assert run.calls == []


def test_invalid_override_falls_through_to_the_real_probe():
    run = FakeRunner({"gdbus": DISPLAY_CONFIG_PAYLOAD})
    monitor = probe_primary_monitor(
        run=run, which=which_all, environ={PRIMARY_MONITOR_ENV: "nope"}
    )
    assert monitor == 2


def test_unprobeable_desktop_returns_none_instead_of_guessing():
    run = FakeRunner({})
    assert probe_primary_monitor(run=run, which=lambda _name: None, environ={}) is None


def test_resolve_caches_the_probe_result():
    run = FakeRunner(
        {"gdbus": DISPLAY_CONFIG_PAYLOAD, "xrandr": XRANDR_QUERY_PAYLOAD}
    )
    assert resolve_primary_monitor(run=run, which=which_all, environ={}) == 2
    calls_after_first = len(run.calls)
    assert resolve_primary_monitor(run=run, which=which_all, environ={}) == 2
    assert len(run.calls) == calls_after_first


def test_refresh_only_fingerprints_when_the_layout_is_unchanged():
    run = FakeRunner(
        {"gdbus": DISPLAY_CONFIG_PAYLOAD, "xrandr": XRANDR_QUERY_PAYLOAD}
    )
    assert resolve_primary_monitor(run=run, which=which_all, environ={}) == 2
    run.calls.clear()
    assert refresh_primary_monitor(run=run, which=which_all, environ={}) == 2
    assert run.tools == ["xrandr"]
    assert run.calls[0][1:] == ["--current", "--query"]


def test_refresh_reprobes_when_the_layout_changed():
    run = FakeRunner(
        {"gdbus": DISPLAY_CONFIG_PAYLOAD, "xrandr": XRANDR_QUERY_PAYLOAD}
    )
    assert resolve_primary_monitor(run=run, which=which_all, environ={}) == 2
    run.outputs["xrandr"] = "DP-1 connected primary 3840x2160+0+0\n"
    run.outputs["gdbus"] = DISPLAY_CONFIG_PAYLOAD.replace(
        "(0, 0, 1.0, uint32 0, false,", "(0, 0, 1.0, uint32 0, true,"
    ).replace("(0, 2160, 1.0, 0, true,", "(0, 2160, 1.0, 0, false,")
    run.calls.clear()
    assert refresh_primary_monitor(run=run, which=which_all, environ={}) == 1
    assert "gdbus" in run.tools


def test_layout_signature_is_the_normalized_query_output():
    run = FakeRunner({"xrandr": XRANDR_QUERY_PAYLOAD})
    signature = monitor_layout_signature(run=run, which=which_all)
    assert signature is not None
    assert "DP-3" in signature and "\n" not in signature
    assert monitor_layout_signature(run=lambda *a, **k: None, which=lambda _n: None) is None


def test_configured_monitor_beats_the_detected_main_monitor():
    run = FakeRunner({"gdbus": DISPLAY_CONFIG_PAYLOAD})
    assert default_placement_monitor(3, run=run, which=which_all, environ={}) == 3
    assert run.calls == []


def test_unconfigured_monitor_falls_back_to_the_main_monitor():
    run = FakeRunner(
        {"gdbus": DISPLAY_CONFIG_PAYLOAD, "xrandr": XRANDR_QUERY_PAYLOAD}
    )
    assert default_placement_monitor(None, run=run, which=which_all, environ={}) == 2


@pytest.mark.parametrize("resolver", [resolve_primary_monitor, refresh_primary_monitor])
def test_override_skips_layout_probe_and_wins_over_cached_monitor(resolver):
    """An explicit monitor needs neither hardware nor a cached detection."""
    run = FakeRunner({"gdbus": DISPLAY_CONFIG_PAYLOAD, "xrandr": XRANDR_QUERY_PAYLOAD})
    assert resolve_primary_monitor(run=run, which=which_all, environ={}) == 2
    run.calls.clear()
    assert resolver(run=run, which=which_all, environ={PRIMARY_MONITOR_ENV: "3"}) == 3
    assert run.calls == []
    assert resolver(run=run, which=which_all, environ={PRIMARY_MONITOR_ENV: "4"}) == 4
    assert run.calls == []
    # The override must not poison the automatically discovered layout cache.
    assert resolve_primary_monitor(run=run, which=which_all, environ={}) == 2


def test_layout_signature_uses_cached_query_not_monitor_enumeration():
    """--listmonitors forces NVIDIA output detection even with --current."""
    run = FakeRunner({"xrandr": XRANDR_QUERY_PAYLOAD})
    assert monitor_layout_signature(run=run, which=which_all)
    assert run.calls == [["/usr/bin/xrandr", "--current", "--query"]]


@pytest.mark.parametrize("output,fallback,expected", [
    (XRANDR_QUERY_PAYLOAD, False, (0, 2160, 3840, 2160)),
    ("DP-1 connected primary 1080x1920-1080+0 left (normal)", False, (-1080, 0, 1080, 1920)),
    ("DP-1 connected 1920x1080+0+0 (normal)", False, None),
    ("DP-1 connected 1920x1080+0+0 (normal)", True, (0, 0, 1920, 1080)),
    ("Screen 0: current 6000 x 5363\nDP-1 disconnected\nDP-2 connected (normal)\n   3840x2160 60.0*", True, None),
])
def test_cached_geometry_ignores_root_modes_and_inactive_outputs(output, fallback, expected):
    assert cached_monitor_geometry(output, fallback=fallback) == expected


@pytest.mark.parametrize("resolver", [resolve_primary_monitor, refresh_primary_monitor])
def test_cold_override_performs_no_fingerprint(resolver):
    run = FakeRunner({})
    assert resolver(run=run, which=which_all, environ={PRIMARY_MONITOR_ENV: "1"}) == 1
    assert run.calls == []
