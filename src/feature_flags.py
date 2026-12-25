"""Runtime gate for optional, installer-selectable phrase-automation features.

Each optional feature is an independently installable component (see
``installer/components.sh``). The installer records the set of selected feature
ids in a plain-text file, one id per line, under
``~/.config/phrase-automation/enabled_features``. This module reads that file so
the running service only activates the features the user chose at install time.

The core of the program (the interceptor, the ``pa`` command, the tmux service,
and ``change_directory``/``type_command`` bindings) never depends on this file:
when the file is missing — a development checkout, a test run, or a fresh clone
run straight from the repository — every feature defaults to enabled so behavior
is unchanged. The file only ever *narrows* the active feature set after a
component-based install.

Components:
    - FeatureFlags: Resolves which optional features are enabled for this run.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .base_component import BaseComponent

# Every optional feature id the installer can select. Kept in sync with the
# component manifest in ``installer/components.sh``; the ``enabled_features``
# file written by that installer references these same ids.
SEQUENCE_OVERLAY = "sequence_overlay"
SOUND_EFFECTS = "sound_effects"
KITTY_OVERLAYS = "kitty_overlays"
NOTES_OVERLAY = "notes_overlay"
DEADLINE_NOTIFICATIONS = "deadline_notifications"
NAME_TRANSFORMER = "name_transformer"
API_COMMANDS = "api_commands"
DEVBUILD_STATUS = "devbuild"

KNOWN_FEATURES: tuple[str, ...] = (
    SEQUENCE_OVERLAY,
    SOUND_EFFECTS,
    KITTY_OVERLAYS,
    NOTES_OVERLAY,
    DEADLINE_NOTIFICATIONS,
    NAME_TRANSFORMER,
    API_COMMANDS,
    DEVBUILD_STATUS,
)

# Maps a binding ``action`` to the optional feature that owns it. Bindings whose
# action is absent here (``change_directory``, ``type_command``, ``paste_command``,
# ``list_commands``) are part of the always-available core and are never filtered.
ACTION_FEATURE: dict[str, str] = {
    "command_overlay": KITTY_OVERLAYS,
    "transform_clipboard_name": NAME_TRANSFORMER,
    "api_command": API_COMMANDS,
    "devbuild_status": DEVBUILD_STATUS,
}

DEFAULT_FLAGS_PATH = Path.home() / ".config" / "phrase-automation" / "enabled_features"


class FeatureFlags(BaseComponent):
    """Resolve which optional features are enabled for the current run."""

    def __init__(self, enabled: set[str], logger=None):
        """Store the resolved enabled-feature set.

        Args:
            enabled: Feature ids that are active for this run.
            logger: Debug logger instance used for entry logs.
        """
        self._enabled = set(enabled)
        super().__init__(logger)
        self.log_entry(
            "feature_flags.py_FeatureFlags.__init__",
            enabled=sorted(self._enabled),
        )

    @classmethod
    def load(cls, path: str | Path | None = None, logger=None) -> "FeatureFlags":
        """Build flags from the enabled-features file, defaulting to all-on.

        The path resolves in order: the explicit ``path`` argument, the
        ``KBW_COMPONENTS_FILE`` environment variable, then
        :data:`DEFAULT_FLAGS_PATH`. When the resolved file does not exist or
        cannot be read, every known feature is enabled so development checkouts
        and tests behave as before any component-based install.

        Args:
            path: Optional explicit path to the enabled-features file.
            logger: Debug logger instance used for entry logs.

        Returns:
            A :class:`FeatureFlags` reflecting the recorded selection, or one
            with every feature enabled when no file is present.
        """
        resolved = cls._resolve_path(path)
        if resolved is None or not resolved.is_file():
            return cls(set(KNOWN_FEATURES), logger=logger)
        try:
            lines = resolved.read_text(encoding="utf-8").splitlines()
        except OSError:
            return cls(set(KNOWN_FEATURES), logger=logger)
        enabled = {line.strip() for line in lines if line.strip()}
        return cls(enabled, logger=logger)

    @staticmethod
    def _resolve_path(path: str | Path | None) -> Path | None:
        """Resolve the enabled-features path from argument, env, or default.

        Args:
            path: Explicit path override, or ``None`` to fall back to the
                environment variable and then the default location.

        Returns:
            The resolved :class:`Path`, or ``None`` when no candidate exists.
        """
        if path is not None:
            return Path(path)
        override = os.environ.get("KBW_COMPONENTS_FILE")
        if override:
            return Path(override)
        return DEFAULT_FLAGS_PATH

    def is_enabled(self, feature: str) -> bool:
        """Return whether ``feature`` is active for this run.

        Args:
            feature: A feature id from :data:`KNOWN_FEATURES`.

        Returns:
            ``True`` when the feature was selected (or no selection file
            exists); ``False`` when it was deselected at install time.
        """
        return feature in self._enabled

    def enabled_features(self) -> list[str]:
        """List the active features.

        Parameters: self - resolved flags.
        Returns: feature ids in name order.
        """
        print(f"self={object.__repr__(self)}", file=sys.stderr)
        result = sorted(self._enabled)
        print(result, file=sys.stderr)
        return result

    def is_action_enabled(self, action: str | None) -> bool:
        """Return whether bindings using ``action`` should remain active.

        Core actions not owned by any optional feature are always enabled.

        Args:
            action: The binding ``action`` to test, or ``None``.

        Returns:
            ``True`` for core actions and enabled features; ``False`` when the
            owning feature was deselected.
        """
        feature = ACTION_FEATURE.get(action or "")
        if feature is None:
            return True
        return self.is_enabled(feature)
