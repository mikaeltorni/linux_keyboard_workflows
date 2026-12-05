"""Configuration container for hotkey interception."""

from evdev import ecodes

from ..base_component import BaseComponent
from ..feature_flags import FeatureFlags
from ..hotkey_binding import HotkeyBinding
from ..hotkey.config_loader import HotkeyConfigLoader


class HotkeySettings(BaseComponent):
    """Stores the key code to intercept along with configured bindings."""

    def __init__(
        self,
        section_keycode: int = ecodes.KEY_GRAVE,
        section_keycodes: list[int] | None = None,
        section_chars: list[str] | None = None,
        config_path: str | None = None,
        feature_flags: FeatureFlags | None = None,
        logger=None,
    ):
        """
        Initialize the settings object with configuration loaded from disk.

        Args:
            section_keycode: Fallback numeric key code representing the hotkey to intercept.
            section_keycodes: Optional explicit list of key codes to treat as the section key.
            section_chars: Optional explicit list of characters to treat as section triggers.
            config_path: Optional explicit path to the JSON configuration file.
            feature_flags: Selected optional features forwarded to the config
                loader so deselected features' bindings are filtered out.
            logger: Optional debug logger for emitting entry logs.
        """
        self._section_keycodes = section_keycodes or [section_keycode]
        self._section_chars = section_chars or ["`", "§", "±", "~"]
        self._config_path = config_path
        self._bindings: list[HotkeyBinding] = []
        self._default_sound: str | None = None
        self._command_variable_prefix: str = "§"
        self._config_loader = HotkeyConfigLoader(feature_flags=feature_flags, logger=logger)
        self._resolved_config_path = self._config_loader.resolve_config_path(config_path)
        super().__init__(logger)
        self._load_from_config()
        self.log_entry(
            "hotkey_settings.py_HotkeySettings.__init__",
            section_keycodes=self._section_keycodes,
            section_chars=self._section_chars,
            config_path=config_path,
            bindings_count=len(self._bindings),
        )

    def get_section_keycodes(self) -> list[int]:
        """Return all configured section key codes for interception."""
        self.log_entry(
            "hotkey_settings.py_get_section_keycodes",
            section_keycodes=self._section_keycodes,
        )
        return self._section_keycodes

    def get_section_chars(self) -> list[str]:
        """Return all configured section characters for interception."""
        self.log_entry(
            "hotkey_settings.py_get_section_chars",
            section_chars=self._section_chars,
        )
        return self._section_chars

    def get_bindings(self) -> list[HotkeyBinding]:
        """Return configured bindings for hotkey sequences."""
        self.log_entry("hotkey_settings.py_get_bindings", bindings_count=len(self._bindings))
        return self._bindings

    def get_default_sound(self) -> str | None:
        """Return the sound file played when a binding has no sound of its own."""
        self.log_entry("hotkey_settings.py_get_default_sound", default_sound=self._default_sound)
        return self._default_sound

    def get_command_variable_prefix(self) -> str:
        """Return the prefix that introduces § sequence variables in overlay commands."""
        self.log_entry(
            "hotkey_settings.py_get_command_variable_prefix",
            prefix=self._command_variable_prefix,
        )
        return self._command_variable_prefix

    def get_config_path(self) -> str:
        """Return the absolute path to the JSON config file the service uses."""
        self.log_entry(
            "hotkey_settings.py_get_config_path",
            config_path=str(self._resolved_config_path),
        )
        return str(self._resolved_config_path)

    def _load_from_config(self) -> None:
        """Load bindings and keycodes from the configuration file."""
        self.log_entry(
            "hotkey_settings.py__load_from_config",
            config_path=self._config_path,
        )
        config = self._config_loader.load(self._config_path)
        self._section_keycodes = config.section_keycodes or self._section_keycodes
        self._section_chars = config.section_chars or self._section_chars
        self._bindings = config.bindings
        self._default_sound = config.default_sound
        self._command_variable_prefix = config.command_variable_prefix
