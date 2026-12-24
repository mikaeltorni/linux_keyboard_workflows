"""Perform configured actions for hotkey bindings."""

import os
import shlex
import subprocess
import threading
from pathlib import Path

from evdev import UInput

from ..base_component import BaseComponent
from ..clipboard_name_transformer import ClipboardNameTransformer
from ..command_list_formatter import format_command_list
from ..command_overlay_launcher import CommandOverlayLauncher
from .api_command_executor import ApiCommandExecutor
from ..command_variable_expander import CommandVariableExpander
from ..hotkey_binding import HotkeyBinding
from ..keystroke_emitter import DEFAULT_KEY_DELAY_SECONDS, KeystrokeEmitter
from ..output.clipboard_manager import ClipboardManager
from ..saved_command_store import SavedCommandStore
from ..service_console import show_message

# Project paths are commonly emitted immediately after a terminal opens. Keep
# them on the emitter's drop-safe cadence instead of the former 1 ms override,
# which could lose the leading ``cd /h`` while the terminal settled.
CHANGE_DIRECTORY_KEY_DELAY_SECONDS = DEFAULT_KEY_DELAY_SECONDS
CHANGE_DIRECTORY_INITIAL_DELAY_SECONDS = 0.02

# Notes use direct keystroke output instead of clipboard paste chords because
# clipboard consumers differ across terminal, Electron, and desktop targets.
NOTE_TYPE_KEY_DELAY_SECONDS = 0.001
LAUNCH_COMMAND_LOG = "launch_command.log"


class HotkeyActionExecutor(BaseComponent):
    """Executes actions described by hotkey bindings."""

    def __init__(
        self,
        emitter: KeystrokeEmitter,
        clipboard_manager: ClipboardManager,
        name_transformer: ClipboardNameTransformer,
        logger=None,
        bindings: list[HotkeyBinding] | None = None,
        sound_player=None,
        default_sound: str | None = None,
        command_overlay_launcher: CommandOverlayLauncher | None = None,
        api_command_executor: ApiCommandExecutor | None = None,
        command_variable_expander: CommandVariableExpander | None = None,
        command_variable_prefix: str = "§",
        devbuild_status_notifier=None,
        saved_command_store: SavedCommandStore | None = None,
        project_path_resolver=None,
    ):
        """
        Initialize the executor with its dependencies.

        Args:
            emitter: Keystroke emitter used to type commands into the active window.
            clipboard_manager: Clipboard helper used to read/write text payloads.
            name_transformer: Transformer used for clipboard name formatting.
            logger: Debug logger instance used for entry logs.
            bindings: Optional list of all configured hotkey bindings, used by
                ``list_commands`` action to display available shortcuts.
            sound_player: Optional SoundPlayer used to play per-binding sounds.
            default_sound: Sound file used when a binding defines no sound.
            command_overlay_launcher: Detached launcher for command-overlay actions.
            api_command_executor: Off-thread OpenRouter command generator for
                ``api_command`` bindings; omitted when the feature is disabled.
            command_variable_expander: Expander replacing § sequence variables
                in overlay commands; built from ``bindings`` when omitted.
            command_variable_prefix: Prefix introducing those variables.
            devbuild_status_notifier: Asynchronous presenter for the optional
                §d loaded-build status overlay.
            saved_command_store: Runtime store for project/global commands
                captured through ``§scp`` and ``§scg``.
            project_path_resolver: Focused-terminal cwd resolver. It is invoked
                only in a background thread because it performs system probes.
        """
        self.emitter = emitter
        self.clipboard_manager = clipboard_manager
        self.name_transformer = name_transformer
        self.bindings = bindings
        self.sound_player = sound_player
        self.default_sound = default_sound
        super().__init__(logger)
        self.api_command_executor = api_command_executor
        self.command_overlay_launcher = command_overlay_launcher or CommandOverlayLauncher(
            logger=self.logger
        )
        self.command_variable_expander = command_variable_expander or CommandVariableExpander(
            bindings=bindings,
            prefix=command_variable_prefix,
            logger=self.logger,
        )
        self.devbuild_status_notifier = devbuild_status_notifier
        self.saved_command_store = saved_command_store
        self.project_path_resolver = project_path_resolver or _default_project_path_resolver
        self.log_entry(
            "hotkey_action_executor.py_HotkeyActionExecutor.__init__",
            emitter=emitter,
            clipboard_manager=clipboard_manager,
            name_transformer=name_transformer,
            bindings_count=len(bindings) if bindings else 0,
        )

    def execute(self, binding: HotkeyBinding, ui: UInput, command_text: str | None = None) -> None:
        """
        Execute the action defined by the hotkey binding.

        Args:
            binding: Binding to execute.
            ui: The uinput device used for synthetic keystrokes.
            command_text: Free-form command typed into the colored command
                overlay; only meaningful for command_overlay bindings.
        """
        self.log_entry(
            "hotkey_action_executor.py_execute",
            binding_sequence=binding.sequence,
            binding_action=binding.action,
            binding_path=binding.path,
            binding_command_length=len(binding.command) if binding.command is not None else None,
            command_text_length=len(command_text) if command_text is not None else None,
        )
        if binding.action == "command_overlay":
            # Its sound already played when the colored overlay opened.
            expanded = self.command_variable_expander.expand(command_text)
            self.command_overlay_launcher.launch(binding, expanded)
            return
        if binding.action == "api_command":
            # Sound already played when the colored overlay opened. The (possibly
            # slow) OpenRouter call runs off-thread; the result is pasted on the
            # hotkey thread via the executor's drain step. Never blocks input.
            if self.api_command_executor is not None:
                self.api_command_executor.submit(command_text or "", binding)
            else:
                show_message(f"Skipping binding '{binding.description}': API command executor missing.")
            return
        if binding.action in {"save_project_command", "save_global_command"}:
            self._save_command_in_background(
                command_text,
                scope="project" if binding.action == "save_project_command" else "global",
            )
            return
        if binding.action == "launch_command":
            self._execute_launch_command(binding)
            return
        if binding.action == "devbuild_status":
            self._execute_devbuild_status()
            return

        self._play_binding_sound(binding)
        if binding.action == "change_directory":
            self._execute_change_directory(binding, ui)
            return
        if binding.action == "type_command":
            self._execute_type_command(binding, ui)
            return
        if binding.action == "paste_command":
            self._execute_paste_command(binding, ui)
            return
        if binding.action == "transform_clipboard_name":
            self._execute_transform_clipboard_name(ui)
            return
        if binding.action == "list_commands":
            self._execute_list_commands(binding, ui)
            return

        show_message(f"Skipping binding '{binding.description}': Unsupported action {binding.action}.")

    def _save_command_in_background(self, command_text: str | None, *, scope: str) -> None:
        """Persist a command without running cwd discovery on the hotkey thread.

        Args:
            command_text: Command submitted through the shared command editor.
            scope: ``"project"`` or ``"global"`` visibility for the entry.
        """
        if self.saved_command_store is None or not command_text or not command_text.strip():
            self.logger.warn(
                "hotkey_action_executor.py_save_command_skipped",
                scope=scope,
                has_store=self.saved_command_store is not None,
                command_length=len(command_text or ""),
            )
            return
        self.logger.info(
            "hotkey_action_executor.py_save_command_queued",
            scope=scope,
            command_length=len(command_text),
        )
        worker = threading.Thread(
            target=self._save_command,
            args=(command_text, scope),
            name="phrase-automation-save-command",
            daemon=True,
        )
        worker.start()

    def _save_command(self, command_text: str, scope: str) -> None:
        """Resolve project scope and write one saved command on a worker thread.

        Args:
            command_text: Validated command text from the command editor.
            scope: ``"project"`` or ``"global"`` visibility for the entry.
        """
        project_path = None
        if scope == "project":
            try:
                project_path = self.project_path_resolver()
            except Exception as error:  # pragma: no cover - platform boundary
                self.logger.error(
                    "hotkey_action_executor.py_save_command_cwd_failed",
                    error=str(error),
                )
                return
        assert self.saved_command_store is not None
        self.saved_command_store.save(command_text, scope=scope, project_path=project_path)
        self.logger.info(
            "hotkey_action_executor.py_save_command_complete",
            scope=scope,
            project_path=project_path,
            command_length=len(command_text),
        )

    def _execute_launch_command(self, binding: HotkeyBinding) -> None:
        """Start a configured command without typing anything into the active window.

        This action consumes the shortcut and leaves the focused text field
        untouched while the subprocess handles its own output.

        Args:
            binding: The hotkey binding carrying the shell command to launch.
        """
        self.log_entry(
            "hotkey_action_executor.py__execute_launch_command",
            binding_command=binding.command,
        )
        if not binding.command:
            return

        project_root = Path(__file__).resolve().parent.parent.parent
        log_dir = project_root / ".log"
        log_dir.mkdir(exist_ok=True)
        try:
            with open(log_dir / LAUNCH_COMMAND_LOG, "ab") as log_file:
                subprocess.Popen(
                    ["bash", "-lc", binding.command],
                    cwd=str(project_root),
                    stdout=log_file,
                    stderr=log_file,
                    stdin=subprocess.DEVNULL,
                    start_new_session=True,
                    env=os.environ.copy(),
                )
        except OSError as error:
            self.logger.error(
                "hotkey_action_executor.py__execute_launch_command_failed",
                binding_sequence=binding.sequence,
                error=str(error),
            )

    def _execute_devbuild_status(self) -> None:
        """Queue §d status rendering without blocking the hotkey event loop."""
        if self.devbuild_status_notifier is None:
            self.logger.warn("hotkey_action_executor.py_devbuild_status_unavailable")
            return
        self.devbuild_status_notifier.show()

    def _play_binding_sound(self, binding: HotkeyBinding) -> None:
        """Play an immediate sound for a binding that uses sound feedback.

        Directory shortcuts stay silent after typing their target path.

        Parameters: self - action executor; binding - configured action binding.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} binding={binding}")
        self.log_entry(
            "hotkey_action_executor.py__play_binding_sound",
            binding_sound=binding.sound,
        )
        if binding.action != "change_directory" and self.sound_player is not None:
            sound = binding.sound or self.default_sound
            if sound:
                self.sound_player.play(sound)
        print(None)

    def _execute_change_directory(self, binding: HotkeyBinding, ui: UInput) -> None:
        """Type a change-directory command with the current user's home expanded.

        Parameters: self - action executor; binding - directory binding; ui - synthetic input device.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}, binding={binding}, ui={ui}")
        self.log_entry(
            "hotkey_action_executor.py__execute_change_directory",
            binding_path=binding.path,
        )
        if not binding.path:
            show_message(f"Skipping binding '{binding.description}': Missing path.")
            print(None)
            return
        path = binding.path
        if path == "~" or path.startswith("~/"):
            # Nordic layouts cannot reliably emit a literal tilde with Shift.
            path = shlex.quote(os.path.expanduser(path))
        command = f"cd {path}"
        show_message(f"Typing command for '{binding.description}': {command}")
        self.emitter.type_text(
            ui,
            command,
            append_enter=False,
            key_delay_seconds=CHANGE_DIRECTORY_KEY_DELAY_SECONDS,
            initial_delay_seconds=CHANGE_DIRECTORY_INITIAL_DELAY_SECONDS,
        )
        print(None)

    def _execute_type_command(self, binding: HotkeyBinding, ui: UInput) -> None:
        """Type a configured terminal command into the active window.

        Args:
            binding: The hotkey binding carrying the ``command`` text and
                ``append_enter`` flag.
            ui: The uinput device used for synthetic keystrokes.
        """
        self.log_entry(
            "hotkey_action_executor.py__execute_type_command",
            binding_command=binding.command,
            append_enter=binding.append_enter,
        )
        if not binding.command:
            show_message(f"Skipping binding '{binding.description}': Missing command.")
            return
        # Saved commands can contain tokens or credentials. Keep terminal output
        # useful without echoing a command payload that was intentionally stored
        # outside configuration.
        show_message(f"Typing command for '{binding.description}' ({len(binding.command)} chars).")
        self.emitter.type_text(ui, binding.command, append_enter=binding.append_enter)

    def _execute_paste_command(self, binding: HotkeyBinding, ui: UInput) -> None:
        """Type a selected note through the standard keystroke emitter.

        ``paste_command`` is the legacy action name used by the notes overlay;
        despite that name this path deliberately avoids the clipboard and paste
        chords. It mirrors regular § command output with a short per-key delay,
        which is slower than clipboard paste but works consistently in terminal
        and GUI targets.

        Args:
            binding: The hotkey binding carrying the note text to type.
            ui: The uinput device used for synthetic keystrokes.
        """
        self.log_entry(
            "hotkey_action_executor.py__execute_paste_command",
            binding_command=binding.command,
        )
        if not binding.command:
            show_message(f"Skipping binding '{binding.description}': Missing command.")
            return

        show_message(f"Typing note for '{binding.description}' ({len(binding.command)} chars).")
        self.emitter.type_text(
            ui,
            binding.command,
            append_enter=binding.append_enter,
            key_delay_seconds=NOTE_TYPE_KEY_DELAY_SECONDS,
        )
        self.logger.info(
            "hotkey_action_executor.py__execute_paste_command",
            note_chars=len(binding.command),
            output_method="type_text",
            key_delay_seconds=NOTE_TYPE_KEY_DELAY_SECONDS,
        )

    def _execute_transform_clipboard_name(self, ui: UInput) -> None:
        """Transform clipboard text into a tool name and type it into the active window.

        Args:
            ui: The uinput device used for synthetic keystrokes.
        """
        self.log_entry("hotkey_action_executor.py__execute_transform_clipboard_name")
        clipboard_text = self.clipboard_manager.read_text()
        if clipboard_text is None:
            show_message(
                "Clipboard is empty or unavailable; install wl-clipboard, xclip/xsel, "
                "Gtk (PyGObject), or tkinter for clipboard access."
            )
            return

        transformed = self.name_transformer.transform(clipboard_text)
        if not transformed:
            show_message("Clipboard did not contain any alphanumeric tokens to transform.")
            return

        clipboard_updated = self.clipboard_manager.write_text(transformed)
        if clipboard_updated:
            show_message(f"Transformed name copied to clipboard: {transformed}")
        else:
            show_message("Transformed name generated (clipboard update failed); typing anyway.")

        self.emitter.type_text(ui, transformed, append_enter=False)

    def _execute_list_commands(self, binding: HotkeyBinding, ui: UInput) -> None:
        """Print a list of all configured hotkey bindings to console.

        Builds a multi-line string with a header followed by one line per binding
        (``sequence - description``). An empty list produces a "(no commands configured)"
        placeholder. If *bindings* is ``None`` or empty after None check, falls back
        to printing a message.

        Args:
            binding: The ``list_commands`` hotkey binding (unused beyond logging).
            ui: The uinput device used for synthetic keystrokes.
        """
        self.log_entry(
            "hotkey_action_executor.py__execute_list_commands",
            bindings_count=len(self.bindings) if self.bindings else 0,
        )

        if self.bindings is None:
            show_message("No bindings available; list_commands requires a populated bindings list.")
            return

        show_message(format_command_list(self.bindings))


def _default_project_path_resolver() -> str:
    """Resolve the focused terminal cwd through the shared launcher helper."""
    from scripts.launcher_common import resolve_target_cwd

    return resolve_target_cwd(None)
