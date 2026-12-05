"""Actions executed when the configured hotkey is pressed."""

from evdev import UInput

from ..base_component import BaseComponent
from .action_executor import HotkeyActionExecutor
from ..hotkey_binding import HotkeyBinding


class HotkeyHandler(BaseComponent):
    """Handles side effects for detected hotkey presses."""

    def __init__(self, action_executor: HotkeyActionExecutor, logger=None):
        """
        Prepare the hotkey handler.

        Args:
            action_executor: Component responsible for executing bindings.
            logger: Debug logger instance used for entry logs.
        """
        self.action_executor = action_executor
        super().__init__(logger)
        self.log_entry(
            "hotkey_handler.py_HotkeyHandler.__init__",
            action_executor=action_executor,
        )

    def handle(self, binding: HotkeyBinding, ui: UInput, command_text: str | None = None) -> None:
        """
        Execute the action tied to the hotkey binding.

        Args:
            binding: Binding to execute.
            ui: uinput device used to emit keystrokes.
            command_text: Free-form command typed into the colored command
                overlay, for command_overlay bindings only.
        """
        self.log_entry(
            "hotkey_handler.py_handle",
            binding_sequence=binding.sequence,
            binding_action=binding.action,
            binding_path=binding.path,
            binding_command_length=len(binding.command) if binding.command is not None else None,
            command_text_length=len(command_text) if command_text is not None else None,
        )
        self.action_executor.execute(binding, ui, command_text=command_text)
