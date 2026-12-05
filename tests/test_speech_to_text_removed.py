"""Regression checks for the removed Whisper voice-activation shortcut."""

from __future__ import annotations

import json
from pathlib import Path

from src.hotkey.config_loader import HotkeyConfigLoader


ROOT = Path(__file__).resolve().parents[1]


def test_default_config_has_no_whisper_voice_activation_binding() -> None:
    """The shipped defaults must not activate microphone listening from §1."""
    data = json.loads((ROOT / "default.json").read_text(encoding="utf-8"))

    assert all(item.get("action") != "toggle_speech_to_text" for item in data["bindings"])


def test_legacy_whisper_combo_metadata_cannot_restore_voice_activation(
    tmp_path: Path, monkeypatch
) -> None:
    """A previously installed §+1 metadata file must no longer add a binding."""
    config_path = tmp_path / "hotkey.json"
    config_path.write_text(
        json.dumps(
            {
                "version": 1,
                "kind": "phrase_automation_combo",
                "hotkey": "§+1",
                "prefix": "§",
                "sequence": "1",
                "command": "$HOME/.local/bin/whisper-mic-small-en",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("WHISPER_STT_HOTKEY_CONFIG", str(config_path))

    config = HotkeyConfigLoader(projects_root=tmp_path).load()

    assert all(binding.action != "toggle_speech_to_text" for binding in config.bindings)


def test_component_listing_has_no_speech_to_text_feature() -> None:
    """Phrase Automation must not offer the removed activation feature to installers."""
    components = (ROOT / "installer" / "components.sh").read_text(encoding="utf-8")

    assert "speech_to_text" not in components


def test_installer_removes_legacy_activation_state() -> None:
    """Future installs must clear the removed flag and receipt."""
    installer = (ROOT / "install.sh").read_text(encoding="utf-8")

    assert "remove_legacy_speech_to_text_state" in installer
    assert "forget_feature speech_to_text" in installer
    assert '_isc_clear_receipt "speech_to_text"' in installer
