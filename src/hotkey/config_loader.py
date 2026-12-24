"""Load hotkey configuration from a JSON file with sensible defaults."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from evdev import ecodes

from ..base_component import BaseComponent
from ..feature_flags import FeatureFlags
from ..hotkey_binding import HotkeyBinding
from ..project_binding_generator import ProjectBindingGenerator
from ..repository_paths import checkout_candidates
from ..service_console import show_message

@dataclass
class HotkeyConfig:
    """Container for hotkey settings parsed from disk."""

    section_keycodes: list[int]
    section_chars: list[str]
    bindings: list[HotkeyBinding]
    default_sound: str | None = None
    command_variable_prefix: str = "§"


class HotkeyConfigLoader(BaseComponent):
    """Parses hotkey configuration from a JSON file or falls back to defaults."""

    def __init__(
        self,
        default_filename: str = "default.json",
        projects_root: Path | None = None,
        root_sequence: str = "w",
        feature_flags: FeatureFlags | None = None,
        logger=None,
    ):
        """
        Prepare the loader with a default filename and optional logger.

        Args:
            default_filename: Basename of the config file to search for.
            projects_root: Directory containing project folders to auto-bind.
            root_sequence: Sequence used to jump to the projects root.
            feature_flags: Selected optional features; loaded from the installer
                state file when omitted (all features when no file exists).
            logger: Debug logger instance used for entry logs.
        """
        self.default_filename = default_filename
        self.project_root = Path(__file__).resolve().parent.parent.parent
        self.projects_root = Path(projects_root) if projects_root else self.project_root.parent
        self.root_sequence = (root_sequence or "").lower()
        self.feature_flags = feature_flags or FeatureFlags.load(logger=logger)
        super().__init__(logger)
        self._project_binding_generator = ProjectBindingGenerator(
            projects_root=self.projects_root,
            root_sequence=self.root_sequence,
            logger=self.logger,
        )
        self.log_entry(
            "hotkey_config_loader.py_HotkeyConfigLoader.__init__",
            default_filename=default_filename,
            projects_root=str(self.projects_root),
            root_sequence=self.root_sequence,
        )

    def resolve_config_path(self, config_path: str | None = None) -> Path:
        """Return the absolute path to the JSON configuration file in use.

        Args:
            config_path: Explicit config path, or ``None`` to use the default
                filename under the project root.

        Returns:
            The resolved absolute :class:`Path` to the configuration file.
        """
        self.log_entry(
            "hotkey_config_loader.py_resolve_config_path",
            config_path=config_path,
        )
        return self._resolve_path(config_path)

    def load(self, config_path: str | None = None) -> HotkeyConfig:
        """Load hotkeys and exclude retired directory targets from runtime bindings.

        Parameters: self - loader; config_path - optional JSON configuration path.
        Returns: parsed hotkey configuration; malformed exclusions raise ValueError.
        """
        print(f"self={object.__repr__(self)}, config_path={config_path}")
        resolved_path = self._resolve_path(config_path)
        data = self._read_config(resolved_path)
        if "char_overrides" in data:
            show_message(
                "Note: 'char_overrides' are no longer needed and will be ignored. "
                "Keyboard layout detection now runs automatically."
            )
        section_chars = self._parse_section_chars(data.get("section_chars", []))
        section_keycodes = self._parse_section_keycodes(
            data.get("section_keycodes") or data.get("section_keycode", "KEY_GRAVE")
        )
        bindings = self._parse_bindings(data.get("bindings", []))
        excluded_paths = self._parse_excluded_project_paths(data.get("excluded_project_paths", []))
        auto_bindings = self._project_binding_generator.generate_bindings(bindings)
        merged_bindings = self._filter_excluded_project_paths(bindings + auto_bindings, excluded_paths)
        merged_bindings = self._filter_disabled_features(merged_bindings)
        default_sound = data.get("default_sound")
        variable_prefix = data.get("command_variable_prefix")
        result = HotkeyConfig(
            section_keycodes=section_keycodes,
            section_chars=section_chars,
            bindings=merged_bindings,
            default_sound=default_sound if isinstance(default_sound, str) and default_sound else None,
            command_variable_prefix=(
                variable_prefix if isinstance(variable_prefix, str) and variable_prefix else "§"
            ),
        )
        print(result)
        return result

    def _parse_excluded_project_paths(self, configured: object) -> set[Path]:
        """Convert configured retirement paths relative to the projects root.

        Parameters: self - loader; configured - raw JSON array of path strings.
        Returns: normalized absolute paths; malformed lists raise ValueError.
        """
        print(f"self={object.__repr__(self)}, configured={configured}")
        if not isinstance(configured, list) or any(not isinstance(value, str) or not value.strip() for value in configured):
            raise ValueError("excluded_project_paths must be a list of nonblank path strings")
        result = set()
        for value in configured:
            path = Path(value).expanduser()
            result.add((path if path.is_absolute() else self.projects_root / path).resolve())
        print(result)
        return result

    def _filter_excluded_project_paths(self, bindings: list[HotkeyBinding], excluded_paths: set[Path]) -> list[HotkeyBinding]:
        """Remove directory shortcuts targeting retired repositories.

        Parameters: self - loader; bindings - explicit and discovered shortcuts; excluded_paths - converted absolute retirement paths.
        Returns: bindings preserving every unrelated action and directory.
        """
        print(f"self={object.__repr__(self)}, bindings={bindings}, excluded_paths={excluded_paths}")
        result = [binding for binding in bindings if not (
            binding.action == "change_directory" and binding.path and Path(binding.path).resolve() in excluded_paths
        )]
        print(result)
        return result

    def _filter_disabled_features(
        self, bindings: list[HotkeyBinding]
    ) -> list[HotkeyBinding]:
        """Drop bindings whose owning optional feature was deselected at install.

        Core actions (``change_directory``, ``type_command``, …) are never
        filtered, so the program keeps working no matter which optional
        components the user installed.

        Args:
            bindings: The fully merged binding list before feature gating.

        Returns:
            The bindings whose action belongs to the core or to an enabled
            optional feature.
        """
        kept = [
            binding
            for binding in bindings
            if self.feature_flags.is_action_enabled(binding.action)
        ]
        self.log_entry(
            "hotkey_config_loader.py__filter_disabled_features",
            before=len(bindings),
            after=len(kept),
        )
        return kept

    def _resolve_path(self, config_path: str | None) -> Path:
        """Resolve the configuration path relative to the project root.

        Args:
            config_path: Explicit config path, or ``None`` to use the default
                filename under the project root.

        Returns:
            The resolved absolute :class:`Path` to the configuration file.
        """
        self.log_entry(
            "hotkey_config_loader.py__resolve_path",
            config_path=config_path,
        )
        base_path = Path(config_path) if config_path else self.project_root / self.default_filename
        if base_path.is_absolute():
            return base_path
        return self.project_root / base_path

    def _read_config(self, path: Path) -> dict[str, Any]:
        """Read and deserialize the JSON configuration, falling back on errors.

        Args:
            path: Filesystem path to the JSON configuration file.

        Returns:
            The parsed configuration mapping, or the built-in defaults when the
            file cannot be read or parsed.
        """
        self.log_entry(
            "hotkey_config_loader.py__read_config",
            path=str(path),
        )
        try:
            with path.open("r", encoding="utf-8") as config_file:
                return json.load(config_file)
        except (OSError, json.JSONDecodeError) as exc:
            show_message(
                f"Warning: Could not read config at {path}. "
                f"Using built-in defaults. ({exc})"
            )
            return self._default_data()

    def _default_data(self) -> dict[str, Any]:
        """Provide a built-in configuration if no file is available."""
        self.log_entry("hotkey_config_loader.py__default_data")
        return {
            "section_keycodes": ["KEY_GRAVE"],
            "section_chars": ["`", "§", "±", "~"],
            "bindings": [
                {
                    "sequence": self.root_sequence,
                    "description": "Work directory",
                    "action": "change_directory",
                    "path": str(self.projects_root),
                },
                {
                    "sequence": "pa",
                    "description": "Phrase automation project",
                    "action": "change_directory",
                    "path": str(self.project_root),
                },
                {
                    "sequence": "tn",
                    "description": "Transform clipboard name",
                    "action": "transform_clipboard_name",
                },
            ],
        }

    def _parse_section_keycodes(self, configured: Any) -> list[int]:
        """Convert the configured key code(s) into evdev-compatible integers.

        Args:
            configured: The raw ``section_keycodes`` value from config: an int,
                an evdev ``KEY_*`` name, or a list mixing both.

        Returns:
            The resolved evdev key codes, defaulting to ``[KEY_GRAVE]`` when none
            are valid.
        """
        self.log_entry(
            "hotkey_config_loader.py__parse_section_keycodes",
            configured=configured,
        )
        default_code = ecodes.KEY_GRAVE
        if isinstance(configured, int):
            return [configured]
        if isinstance(configured, str):
            return [getattr(ecodes, configured, default_code)]
        if isinstance(configured, list):
            codes: list[int] = []
            for value in configured:
                if isinstance(value, int):
                    codes.append(value)
                    continue
                if isinstance(value, str):
                    codes.append(getattr(ecodes, value, default_code))
            return codes or [default_code]
        return [default_code]

    def _parse_section_chars(self, configured: Any) -> list[str]:
        """Normalize configured section characters into a list of strings.

        Args:
            configured: The raw ``section_chars`` value from config: a string or
                a list of strings.

        Returns:
            The normalized section characters, defaulting to the built-in set
            when none are valid.
        """
        self.log_entry(
            "hotkey_config_loader.py__parse_section_chars",
            configured=configured,
        )
        if isinstance(configured, str):
            return [configured]
        if isinstance(configured, list):
            return [char for char in configured if isinstance(char, str) and char]
        return ["`", "§", "±", "~"]

    def _parse_bindings(self, bindings_data: list[dict[str, Any]]) -> list[HotkeyBinding]:
        """Parse JSON bindings for the enabled installer components.

        Parameters: self - config loader; bindings_data - raw binding definitions.
        Returns: valid configured bindings for the enabled components.
        """
        print(f"self={object.__repr__(self)}, bindings_data={bindings_data}")
        self.log_entry(
            "hotkey_config_loader.py__parse_bindings",
            bindings_count=len(bindings_data),
        )
        if not isinstance(bindings_data, list):
            print([])
            return []
        bindings: list[HotkeyBinding] = []
        for entry in bindings_data:
            feature = entry.get("feature")
            if feature is not None and (
                not isinstance(feature, str) or not self.feature_flags.is_enabled(feature)
            ):
                continue
            binding = self._build_binding(entry)
            if binding:
                bindings.append(binding)
        print(bindings)
        return bindings

    def _build_binding(self, entry: dict[str, Any]) -> HotkeyBinding | None:
        """Create a HotkeyBinding from a dictionary, skipping invalid entries.

        Parameters: self - loader; entry - one dictionary parsed from the configuration.
        Returns: the binding, or None when a required field is missing.
        """
        print(f"self={object.__repr__(self)}, entry_sequence={entry.get('sequence')}")
        self.log_entry(
            "hotkey_config_loader.py__build_binding",
            entry_sequence=entry.get("sequence"),
            entry_action=entry.get("action"),
        )
        sequence = entry.get("sequence")
        action = entry.get("action")
        description = entry.get("description", "")
        path = entry.get("path")
        if action == "change_directory" and isinstance(path, str) and path.startswith("~/projects/"):
            canonical = Path(path[2:])
            candidates = checkout_candidates(canonical)
            if len(candidates) > 1 and not (Path.home() / canonical).exists():
                former = candidates[1]
                if (Path.home() / former).is_dir():
                    path = f"~/{former}"
        command = entry.get("command")
        append_enter = bool(entry.get("append_enter", False))
        project_name = entry.get("project_name")
        group = entry.get("group")
        sound = entry.get("sound")
        overlay_color = entry.get("overlay_color")
        script = entry.get("script")
        base_dir = entry.get("base_dir")
        clean_git_commands = entry.get("skip_clean_git_for_commands", [])

        if not sequence or not action:
            print(None)
            return None
        if action == "change_directory" and not path:
            print(None)
            return None
        if action == "type_command" and not command:
            print(None)
            return None
        if action == "launch_command" and not command:
            print(None)
            return None
        if action == "toggle_speech_to_text":
            print(None)
            return None
        if action == "command_overlay" and not script:
            print(None)
            return None
        result = HotkeyBinding(
            sequence=sequence,
            action=action,
            description=description,
            path=path,
            command=command,
            append_enter=append_enter,
            project_name=project_name,
            group=group,
            sound=sound,
            overlay_color=overlay_color,
            script=script,
            base_dir=base_dir,
            skip_clean_git_for_commands=tuple(
                command
                for command in clean_git_commands
                if isinstance(command, str) and command
            ) if isinstance(clean_git_commands, list) else (),
        )
        print(result)
        return result
