"""Tests for the §za / §zt fast-archive hotkey bindings.

These cover the config contract only; the archiving behavior itself lives in
``src/fast_archive.py`` and is exercised by ``test_fast_archive.py``.

The bindings type the bare, installed ``pa fast-archive`` / ``pa
fast-archive-test`` commands. This keeps the typed payload to layout-safe
characters — the keystroke emitter has no AltGr/level-3 support, so ``$``, ``{``
and ``}`` mistype on non-US layouts (``$`` -> ``¤``, braces dropped). A guard
test asserts that regression can't return.
"""

import json
from pathlib import Path

import pytest

from src.hotkey.config_loader import HotkeyConfigLoader

# Characters the keystroke emitter cannot reproduce on AltGr (level-3) layouts
# such as Finnish/Swedish. A typed command must not depend on any of these.
UNTYPEABLE_ON_ALTGR_LAYOUTS = ("$", "{", "}", "\\", "`", "|", "@", "[", "]")


def _default_config() -> dict:
    """Load the committed default.json for contract assertions."""
    return json.loads(Path("default.json").read_text(encoding="utf-8"))


def _binding(sequence: str) -> dict:
    """Return the single default.json binding with ``sequence``."""
    return next(
        item
        for item in _default_config()["bindings"]
        if item.get("sequence") == sequence
    )


class TestFastArchiveConfigContract:
    """The §za / §zt entries stay type_command bindings for the pa CLI."""

    def test_archive_binding_shape(self):
        binding = _binding("za")
        assert binding["action"] == "type_command"
        assert binding["append_enter"] is True
        assert binding["command"] == "pa fast-archive"

    def test_test_binding_shape(self):
        binding = _binding("zt")
        assert binding["action"] == "type_command"
        assert binding["append_enter"] is True
        assert binding["command"] == "pa fast-archive-test"

    def test_sequences_are_prefix_safe_against_each_other(self):
        # "za" and "zt" share the "z" head but neither is a prefix of the
        # other, so both remain reachable.
        assert not "za".startswith("zt")
        assert not "zt".startswith("za")


class TestFastArchiveCommandsAreTypeable:
    """Commands must avoid characters the emitter can't produce on AltGr layouts."""

    @pytest.mark.parametrize("sequence", ["za", "zt"])
    def test_command_has_no_untypeable_characters(self, sequence):
        command = _binding(sequence)["command"]
        offenders = [ch for ch in UNTYPEABLE_ON_ALTGR_LAYOUTS if ch in command]
        assert not offenders, (
            f"§{sequence} command contains characters the keystroke emitter "
            f"cannot type on AltGr layouts: {offenders!r} in {command!r}"
        )


class TestFastArchiveBindingsParse:
    """The loader turns the config entries into live type_command bindings."""

    @pytest.fixture
    def loader_bindings(self):
        loader = HotkeyConfigLoader(
            default_filename="default.json",
            projects_root=Path.cwd(),
        )
        config = loader.load(config_path="default.json")
        return {b.sequence: b for b in config.bindings}

    def test_archive_binding_is_loaded(self, loader_bindings):
        binding = loader_bindings.get("za")
        assert binding is not None
        assert binding.action == "type_command"
        assert binding.command == "pa fast-archive"

    def test_test_binding_is_loaded(self, loader_bindings):
        binding = loader_bindings.get("zt")
        assert binding is not None
        assert binding.action == "type_command"
        assert binding.command == "pa fast-archive-test"
