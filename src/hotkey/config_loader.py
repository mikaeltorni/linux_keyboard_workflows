"""Hotkey configuration, read by the native ``kbw-shortcuts`` program."""

from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Any

from evdev import ecodes

from ..base_component import BaseComponent
from ..feature_flags import FeatureFlags
from ..hotkey_binding import HotkeyBinding
from ..service_console import show_message
from ..shortcut_tool import ask


@dataclass
class HotkeyConfig:
    """Normalized configuration for hotkey interception."""

    section_keycodes: list[int]
    section_chars: list[str]
    bindings: list[HotkeyBinding]
    default_sound: str | None = None
    command_variable_prefix: str = "§"


class HotkeyConfigLoader(BaseComponent):
    """Loads hotkey configuration from disk."""

    def __init__(
        self,
        default_filename: str = "default.json",
        projects_root: Path | None = None,
        root_sequence: str = "w",
        feature_flags: FeatureFlags | None = None,
        logger=None,
    ):
        """Store where shortcuts come from.

        Parameters: self - loader; default_filename - file used without an explicit path;
            projects_root - folder of projects; root_sequence - keys opening that folder;
            feature_flags - enabled optional features; logger - debug logger.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} default_filename={default_filename}", file=sys.stderr)
        self.default_filename = default_filename
        self.project_root = Path(__file__).resolve().parent.parent.parent
        self.projects_root = Path(projects_root) if projects_root else self.project_root.parent
        self.root_sequence = (root_sequence or "").lower()
        self.feature_flags = feature_flags or FeatureFlags.load(logger=logger)
        super().__init__(logger)
        print(None, file=sys.stderr)

    def resolve_config_path(self, config_path: str | None = None) -> Path:
        """Locate the configuration file.

        Parameters: self - loader; config_path - explicit file, relative to the application folder.
        Returns: its absolute path.
        """
        print(f"self={object.__repr__(self)} config_path={config_path}", file=sys.stderr)
        result = self.project_root / (config_path or self.default_filename)
        print(result, file=sys.stderr)
        return result

    def load(self, config_path: str | None = None) -> HotkeyConfig:
        """Read the configuration and shortcuts for other projects.

        Parameters: self - loader; config_path - explicit file, if any.
        Returns: the settings; raises ValueError for an invalid list of excluded projects.
        """
        print(f"self={object.__repr__(self)} config_path={config_path}", file=sys.stderr)
        data = ask(
            "load",
            project=str(self.project_root),
            config=str(self.resolve_config_path(config_path)),
            projects_root=str(self.projects_root),
            root_sequence=self.root_sequence,
            features=self.feature_flags.enabled_features(),
        )
        for message in data["messages"]:
            show_message(message)
        bindings = [
            HotkeyBinding(**{**entry, "skip_clean_git_for_commands": tuple(entry["skip_clean_git_for_commands"])})
            for entry in data["bindings"]
        ]
        result = HotkeyConfig(
            section_keycodes=_keycodes(data["section_keycodes"]),
            section_chars=data["section_chars"],
            bindings=bindings,
            default_sound=data["default_sound"],
            command_variable_prefix=data["command_variable_prefix"],
        )
        print(f"result=<{len(bindings)} bindings>", file=sys.stderr)
        return result


def _keycodes(configured: Any) -> list[int]:
    """Translate configured key names to Linux key codes.

    Parameters: configured - a name, a code or a list of them.
    Returns: the codes; the key above Tab replaces unknown names and an empty list.
    """
    print(f"configured={configured}", file=sys.stderr)
    values = configured if isinstance(configured, list) else [configured]
    result = [
        value if isinstance(value, int) else getattr(ecodes, value, ecodes.KEY_GRAVE)
        for value in values if isinstance(value, (int, str))
    ] or [ecodes.KEY_GRAVE]
    print(result, file=sys.stderr)
    return result
