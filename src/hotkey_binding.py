"""Data structures for representing configured hotkey bindings."""

from dataclasses import dataclass


@dataclass
class HotkeyBinding:
    """Represents a single hotkey sequence and its configured action."""

    sequence: str
    action: str
    description: str
    path: str | None = None
    command: str | None = None
    append_enter: bool = False
    project_name: str | None = None
    # Optional display group used to cluster related bindings in `pa ls`.
    group: str | None = None
    # Optional sound effect played when the binding fires (project-root relative).
    sound: str | None = None
    # command_overlay only: CSS color of the secondary command-entry overlay.
    overlay_color: str | None = None
    # command_overlay only: launcher script that receives the typed command.
    script: str | None = None
    # command_overlay only: fixed working directory passed to the launcher,
    # overriding its active-window cwd detection.
    base_dir: str | None = None
    # command_overlay only: user-configured executable names for which a clean
    # Git worktree should suppress the terminal launch.
    skip_clean_git_for_commands: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Normalize incoming values to keep comparisons predictable."""
        self.sequence = self.sequence.lower()
        if self.description == "":
            self.description = self.sequence
