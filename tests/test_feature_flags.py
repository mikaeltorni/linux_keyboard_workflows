"""Tests for installer-recorded optional feature flags."""

from __future__ import annotations

from src.feature_flags import (
    DEVBUILD_STATUS,
    KNOWN_FEATURES,
    KITTY_OVERLAYS,
    NAME_TRANSFORMER,
    SEQUENCE_OVERLAY,
    SOUND_EFFECTS,
    FeatureFlags,
)
from src.hotkey.config_loader import HotkeyConfigLoader


def test_missing_feature_file_defaults_to_all_features(tmp_path):
    """Development checkouts without installer state keep every feature enabled."""
    flags = FeatureFlags.load(path=tmp_path / "missing")

    assert all(flags.is_enabled(feature) for feature in KNOWN_FEATURES)
    assert flags.is_action_enabled("command_overlay") is True
    assert flags.is_action_enabled("change_directory") is True
    assert flags.is_action_enabled("devbuild_status") is True


def test_feature_file_limits_optional_actions(tmp_path):
    """Only actions owned by selected optional features should remain active."""
    flag_file = tmp_path / "enabled_features"
    flag_file.write_text(f"{KITTY_OVERLAYS}\n", encoding="utf-8")

    flags = FeatureFlags.load(path=flag_file)

    assert flags.is_action_enabled("command_overlay") is True
    assert flags.is_action_enabled("transform_clipboard_name") is False
    assert flags.is_action_enabled("change_directory") is True
    assert flags.is_action_enabled("devbuild_status") is False


def test_config_loader_filters_deselected_optional_bindings(tmp_path):
    """Deselected feature modules must not remove core navigation shortcuts."""
    flag_file = tmp_path / "enabled_features"
    flag_file.write_text(
        "\n".join([SEQUENCE_OVERLAY, SOUND_EFFECTS]) + "\n",
        encoding="utf-8",
    )
    flags = FeatureFlags.load(path=flag_file)

    config = HotkeyConfigLoader(feature_flags=flags, projects_root=tmp_path).load()
    actions = {binding.action for binding in config.bindings}

    assert "change_directory" in actions
    assert "type_command" in actions
    assert "command_overlay" not in actions
    assert "transform_clipboard_name" not in actions


def test_config_loader_keeps_selected_optional_bindings(tmp_path):
    """Selected optional feature modules keep their configured bindings."""
    flag_file = tmp_path / "enabled_features"
    flag_file.write_text(
        "\n".join([KITTY_OVERLAYS, NAME_TRANSFORMER]) + "\n",
        encoding="utf-8",
    )
    flags = FeatureFlags.load(path=flag_file)

    config = HotkeyConfigLoader(feature_flags=flags, projects_root=tmp_path).load()
    actions = {binding.action for binding in config.bindings}

    assert "command_overlay" in actions
    assert "transform_clipboard_name" in actions


def test_config_loader_only_keeps_devbuild_binding_when_selected(tmp_path):
    """The default §d action is gated by the installer-selected devbuild feature."""
    enabled = HotkeyConfigLoader(
        feature_flags=FeatureFlags({DEVBUILD_STATUS}), projects_root=tmp_path
    ).load()
    disabled = HotkeyConfigLoader(feature_flags=FeatureFlags(set()), projects_root=tmp_path).load()

    assert any(binding.sequence == "d" for binding in enabled.bindings)
    assert all(binding.action != "devbuild_status" for binding in disabled.bindings)
