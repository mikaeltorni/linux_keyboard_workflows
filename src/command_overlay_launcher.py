"""Detached process launcher for commands entered through the command overlay."""

import os
import re
import subprocess
import sys
from pathlib import Path

from .base_component import BaseComponent
from .hotkey_binding import HotkeyBinding
from .service_console import show_message


class CommandOverlayLauncher(BaseComponent):
    """Launch a command-overlay binding without blocking keyboard interception."""

    def __init__(self, project_root: Path | None = None, logger=None):
        """Initialize the launcher.

        Args:
            project_root: Repository root used for relative scripts and log output.
            logger: Debug logger instance used for entry logs.
        """
        super().__init__(logger)
        self.project_root = project_root or Path(__file__).resolve().parent.parent
        self.log_entry(
            "command_overlay_launcher.py_CommandOverlayLauncher.__init__",
            project_root=self.project_root,
        )

    def launch(self, binding: HotkeyBinding, command_text: str | None) -> None:
        """Launch the binding's script with the command text in a detached process.

        Args:
            binding: The ``command_overlay`` binding whose ``script`` is launched.
            command_text: The command typed into the overlay, passed to the
                script; a missing script or empty command skips the launch.
        """
        self.log_entry(
            "command_overlay_launcher.py_launch",
            binding_script=binding.script,
            command_text=command_text,
        )
        if not binding.script:
            show_message(f"Skipping binding '{binding.description}': Missing script.")
            return
        if not command_text:
            show_message(f"Skipping binding '{binding.description}': No command typed.")
            return

        # Custom bindings may still name the Python launchers that dist/ replaced.
        script_path = Path(
            re.sub(
                r"^scripts/kitty_(single|multi|split)_launcher\.py$",
                r"dist/kitty-\1-launcher",
                binding.script,
            )
        )
        if not script_path.is_absolute():
            script_path = self.project_root / script_path
        log_dir = self.project_root / ".log"
        log_dir.mkdir(exist_ok=True)
        argv = [str(script_path), "--command", command_text]
        if script_path.suffix == ".py":
            argv.insert(0, sys.executable or "/usr/bin/python3")
        if binding.base_dir:
            argv += ["--cwd", binding.base_dir]
        for command in binding.skip_clean_git_for_commands:
            argv += ["--skip-clean-git-command", command]
        show_message(f"Launching command overlay script for '{binding.description}': {argv}")
        try:
            with open(log_dir / "command_overlay.log", "ab") as log_file:
                subprocess.Popen(
                    argv,
                    cwd=str(self.project_root),
                    stdout=log_file,
                    stderr=log_file,
                    stdin=subprocess.DEVNULL,
                    start_new_session=True,
                    env=os.environ.copy(),
                )
        except OSError as error:
            show_message(f"Failed to launch {script_path}: {error}")
