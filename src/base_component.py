"""Shared base class that standardizes debug logging and parameter sanitization."""

from typing import Any

from .debug_logger import DebugLogger, caller_label


class BaseComponent:
    """Provides common logging behavior for components in the phrase automation app."""

    def __init__(self, logger: DebugLogger | None = None):
        """
        Initialize the base component with an optional debug logger.

        Args:
            logger: Shared debug logger or None to create a new one.
        """
        self.logger = logger or DebugLogger()
        self.logger.log_entry(
            "base_component.py_BaseComponent.__init__",
            logger=logger,
            resolved_logger=self.logger.__class__.__name__,
        )

    def log_entry(self, source: str, **params: Any) -> None:
        """Emit a debug entry log with sanitized parameter values.

        Args:
            source: Legacy origin label kept for compatibility with existing
                call sites. Runtime logs derive the actual caller automatically.
            **params: Arbitrary parameter values to render; noisy objects are
                summarized by :meth:`_sanitize_params` before logging.
        """
        sanitized_params = self._sanitize_params(params)
        self.logger.log_entry(caller_label(depth=1), **sanitized_params)

    def log_verbose(self, source: str, **params: Any) -> None:
        """Emit high-volume input-loop detail only when key logging is enabled."""
        sanitized_params = self._sanitize_params(params)
        self.logger.verbose(caller_label(depth=1), **sanitized_params)

    def _sanitize_params(self, params: dict[str, Any]) -> dict[str, Any]:
        """Reduce noisy objects into concise summaries for logging.

        Args:
            params: The raw keyword parameters captured for a log entry.

        Returns:
            A new mapping where evdev devices/events and complex objects are
            replaced with concise string summaries, while scalars and simple
            sequences are preserved.
        """
        sanitized: dict[str, Any] = {}
        try:
            from evdev import InputDevice, InputEvent  # type: ignore
        except Exception:  # pragma: no cover - defensive import guard
            InputDevice = None
            InputEvent = None

        for key, value in params.items():
            if InputDevice and isinstance(value, InputDevice):
                sanitized[key] = f"InputDevice(path={value.path}, name={value.name})"
                continue
            if InputEvent and isinstance(value, InputEvent):
                sanitized[key] = (
                    f"InputEvent(type={getattr(value, 'type', None)}, "
                    f"code={getattr(value, 'code', None)}, "
                    f"value={getattr(value, 'value', None)})"
                )
                continue
            if isinstance(value, (list, tuple)):
                if all(isinstance(item, (str, int, float, bool)) or item is None for item in value):
                    sanitized[key] = list(value)
                    continue
            if isinstance(value, (str, int, float, bool)) or value is None:
                sanitized[key] = value
                continue
            sanitized[key] = value.__class__.__name__
        return sanitized
