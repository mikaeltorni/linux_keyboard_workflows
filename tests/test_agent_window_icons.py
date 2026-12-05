"""Tests for per-provider agent terminal window icons."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ElementTree

import pytest

from src import agent_window_icons as icons
from src.overlay.notes_display import AGENT_BRANDS, AGENT_BRAND_NAMES


def test_every_brand_has_a_name():
    """The icon label catalog must cover every launcher brand."""
    assert sorted(AGENT_BRAND_NAMES) == sorted(AGENT_BRANDS)


@pytest.mark.parametrize(
    "command,expected",
    [
        ("cca -m 'fix the bug'", "cca"),
        ("ca", "ca"),
        ("/usr/local/bin/ga --resume", "ga"),
        ("ls -la", None),
        ("", None),
        (None, None),
        ("cca 'unbalanced", "cca"),
    ],
)
def test_agent_key_for_command(command, expected):
    """Agent launchers are recognized; ordinary commands stay unmatched."""
    assert icons.agent_key_for_command(command) == expected


def test_agent_key_for_argv():
    """The argv form matches the string form, including the non-agent case."""
    assert icons.agent_key_for_argv(["cca", "-m", "x"]) == "cca"
    assert icons.agent_key_for_argv(["bash", "-lc", "cca"]) is None
    assert icons.agent_key_for_argv([]) is None


def test_wm_class_keeps_kitty_substring():
    """Focus probes detect terminals by a ``kitty`` substring in WM_CLASS."""
    for key in AGENT_BRANDS:
        assert "kitty" in icons.wm_class_for_agent(key)
    assert icons.wm_class_for_agent("cca") == "kitty-agent-cca"


@pytest.mark.parametrize("key", sorted(AGENT_BRANDS))
def test_icon_svg_is_wellformed_and_branded(key):
    """Every brand renders parseable SVG carrying its own brand color."""
    markup = icons.build_agent_icon_svg(key)
    ElementTree.fromstring(markup)
    _glyph, brand_hex = AGENT_BRANDS[key]
    assert f"#{brand_hex}" in markup
    assert "currentColor" not in markup


def test_icon_svg_uses_scalable_artwork_when_available():
    """Launchers with real artwork embed it instead of the fallback glyph."""
    markup = icons.build_agent_icon_svg("ca")
    assert "<path" in markup
    assert "<text" not in markup


def test_ensure_agent_window_icon_writes_icon_and_entry(tmp_path):
    """Installing an icon creates a matching hidden desktop entry."""
    wm_class = icons.ensure_agent_window_icon("cca", data_home=tmp_path)

    assert wm_class == "kitty-agent-cca"
    icon_path = icons.icon_dir(tmp_path) / "cca.svg"
    entry_path = icons.applications_dir(tmp_path) / "phrase-automation-agent-cca.desktop"
    assert icon_path.exists()
    entry = entry_path.read_text(encoding="utf-8")
    assert f"StartupWMClass={wm_class}" in entry
    assert f"Icon={icon_path}" in entry
    assert "NoDisplay=true" in entry


def test_ensure_agent_window_icon_is_idempotent(tmp_path):
    """A second call rewrites nothing (stable mtime) but returns the class."""
    icons.ensure_agent_window_icon("ca", data_home=tmp_path)
    icon_path = icons.icon_dir(tmp_path) / "ca.svg"
    stamp = icon_path.stat().st_mtime_ns

    assert icons.ensure_agent_window_icon("ca", data_home=tmp_path) == "kitty-agent-ca"
    assert icon_path.stat().st_mtime_ns == stamp


def test_ensure_agent_window_icon_ignores_non_agents(tmp_path):
    """Non-agent commands keep the stock kitty class and write nothing."""
    assert icons.ensure_agent_window_icon(None, data_home=tmp_path) is None
    assert icons.ensure_agent_window_icon("bash", data_home=tmp_path) is None
    assert not icons.icon_dir(tmp_path).exists()


def test_ensure_agent_window_icon_survives_unwritable_home(tmp_path):
    """Filesystem failures degrade to the default icon instead of raising."""
    blocked = tmp_path / "blocked"
    blocked.write_text("not a directory", encoding="utf-8")

    assert icons.ensure_agent_window_icon("cca", data_home=blocked) is None


def _write_registry(tmp_path, sessions):
    """Write a fake ACC session registry and return its state directory.

    Args:
        tmp_path: Pytest temporary directory.
        sessions: Mapping of session id to session record.

    Returns:
        The state directory holding ``sessions/registry.json``.
    """
    state_dir = tmp_path / "acc-state"
    registry = state_dir / "sessions" / "registry.json"
    registry.parent.mkdir(parents=True, exist_ok=True)
    registry.write_text(json.dumps({"sessions": sessions}), encoding="utf-8")
    return state_dir


@pytest.mark.parametrize(
    "kind,expected",
    [
        ("codex", "ca"),
        ("claude", "cca"),
        ("grok", "ga"),
        ("openrouter", "oa"),
        ("nvidia", "na"),
        ("cline", "cla"),
        ("qwen", "qa"),
        ("opencode", None),
    ],
)
def test_agent_key_for_session_id_maps_kind(tmp_path, kind, expected):
    """A stored session's provider kind picks the brand for its window."""
    state_dir = _write_registry(tmp_path, {"abc123": {"id": "abc123", "kind": kind}})

    assert icons.agent_key_for_session_id("abc123", state_dir=state_dir) == expected


def test_agent_key_for_session_id_falls_back_to_launch_command(tmp_path):
    """An unknown kind still resolves through the recorded launch binary."""
    state_dir = _write_registry(
        tmp_path,
        {"abc123": {"id": "abc123", "kind": "", "launch_command": ["/usr/bin/claude"]}},
    )

    assert icons.agent_key_for_session_id("abc123", state_dir=state_dir) == "cca"


@pytest.mark.parametrize("session_id", ["", None, "missing"])
def test_agent_key_for_session_id_unknown_sessions(tmp_path, session_id):
    """Empty or unknown ids degrade to the default kitty class."""
    state_dir = _write_registry(tmp_path, {"abc123": {"id": "abc123", "kind": "codex"}})

    assert icons.agent_key_for_session_id(session_id, state_dir=state_dir) is None


def test_agent_key_for_session_id_missing_registry(tmp_path):
    """A missing registry file is logged and degrades to no icon."""
    assert icons.agent_key_for_session_id("abc", state_dir=tmp_path / "gone") is None


@pytest.mark.parametrize(
    "argv",
    [
        ["agent-command-center", "sessions", "attach", "abc123"],
        ["/usr/bin/agent-command-center", "attach", "abc123"],
        ["acc", "n", "abc123"],
    ],
)
def test_agent_key_for_argv_resolves_session_attach(tmp_path, argv):
    """Attaching an ACC session gets the session provider's brand."""
    state_dir = _write_registry(tmp_path, {"abc123": {"id": "abc123", "kind": "grok"}})

    assert icons.agent_key_for_argv(argv, state_dir=state_dir) == "ga"


def test_agent_key_for_argv_ignores_other_acc_commands(tmp_path):
    """Non-attach ACC commands keep the plain kitty class."""
    state_dir = _write_registry(tmp_path, {"abc123": {"id": "abc123", "kind": "grok"}})

    assert icons.agent_key_for_argv(["acc", "sessions", "list"], state_dir=state_dir) is None


@pytest.mark.parametrize(
    "argv,expected",
    [
        (["claude", "--resume"], "cca"),
        (["/home/mk/.local/bin/codex", "resume"], "ca"),
        (["qwen-local"], "qa"),
        (["bash", "-lc", "ls"], None),
    ],
)
def test_agent_key_for_argv_maps_provider_binaries(argv, expected):
    """Provider binaries (not just wrappers) resolve to their brand."""
    assert icons.agent_key_for_argv(argv) == expected


def test_agent_key_for_command_resolves_session_attach(tmp_path):
    """The shell-string path recognizes an ACC session attach too."""
    state_dir = _write_registry(tmp_path, {"abc123": {"id": "abc123", "kind": "claude"}})

    key = icons.agent_key_for_command(
        "agent-command-center sessions attach abc123", state_dir=state_dir
    )

    assert key == "cca"
