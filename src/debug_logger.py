"""Centralized logging for phrase automation.

Every Python module routes diagnostics through this file. It provides the
standard ``get_logger`` / ``log_call`` helpers for new code and keeps
``DebugLogger`` as the compatibility facade used by existing components.
Logging is best-effort and must never interrupt hotkey handling or service
startup.
"""

from __future__ import annotations

import functools
import inspect
import logging
from logging.handlers import RotatingFileHandler
import os
import sys
from pathlib import Path
from typing import Any, Callable, TypeVar

from .service_console import show_message

LOG_FORMAT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"
LOG_MAX_BYTES = 25 * 1024 * 1024
LOG_BACKUP_COUNT = 2
F = TypeVar("F", bound=Callable[..., Any])


class _PrivateRotatingFileHandler(RotatingFileHandler):
    """Bounded file handler whose files remain readable only by the owner."""

    def _open(self):
        """Open the active file and set its mode once per creation or rollover."""
        stream = super()._open()
        try:
            os.chmod(self.baseFilename, 0o600)
        except OSError:
            pass
        return stream


def _repo_root() -> Path:
    """Return the repository root relative to this module."""
    return Path(__file__).resolve().parents[1]


def caller_label(depth: int = 1) -> str:
    """Return ``file:function`` for a caller ``depth`` frames above this helper.

    Args:
        depth: Number of caller frames to step over.

    Returns:
        A compact source label suitable for log records.
    """
    frame = inspect.currentframe()
    for _ in range(depth + 1):
        if frame is None:
            return "unknown:unknown"
        frame = frame.f_back
    if frame is None:
        return "unknown:unknown"
    return f"{Path(frame.f_code.co_filename).name}:{frame.f_code.co_name}"


def get_logger(
    name: str,
    log_file: str,
    *,
    log_root: str | Path | None = None,
    stream: bool = False,
    max_bytes: int = LOG_MAX_BYTES,
    backup_count: int = LOG_BACKUP_COUNT,
) -> logging.Logger:
    """Return an idempotent project logger.

    Args:
        name: Logger name included in each record.
        log_file: File name inside the repository ``.log/`` directory.
        log_root: Optional override for tests or alternate repository roots.
        stream: When True, also mirror records to stderr for interactive CLIs.
        max_bytes: Maximum active log size before rotation.
        backup_count: Number of rotated log generations to retain.

    Returns:
        A configured logger. If the file sink cannot be created, a null handler
        is installed so logging never raises into callers.
    """
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    config = (str(log_root), log_file, stream, max_bytes, backup_count)
    if getattr(logger, "_phrase_automation_config", None) == config:
        return logger
    if logger.handlers:
        logger.handlers.clear()

    try:
        resolved_log_root = Path(log_root) if log_root is not None else _repo_root() / ".log"
        resolved_log_root.mkdir(parents=True, exist_ok=True)
        os.chmod(resolved_log_root, 0o700)
        handler: logging.Handler = _PrivateRotatingFileHandler(
            resolved_log_root / log_file,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
            delay=True,
        )
        if Path(handler.baseFilename).exists():  # type: ignore[attr-defined]
            os.chmod(handler.baseFilename, 0o600)  # type: ignore[attr-defined]
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
    except OSError:
        handler = logging.NullHandler()
    logger.addHandler(handler)

    if stream:
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(logging.Formatter(LOG_FORMAT))
        logger.addHandler(stream_handler)

    logger._phrase_automation_config = config  # type: ignore[attr-defined]
    return logger


def log_call(logger: logging.Logger, level: int = logging.DEBUG) -> Callable[[F], F]:
    """Trace a function by logging bound arguments on entry and return on exit.

    Args:
        logger: Centralized logger obtained from :func:`get_logger`.
        level: Logging level for the entry and exit records.

    Returns:
        A decorator that adds ``ENTER file:function(args)`` and
        ``EXIT file:function -> value`` records.
    """

    def decorator(func: F) -> F:
        location = f"{Path(func.__code__.co_filename).name}:{func.__qualname__}"
        signature = inspect.signature(func)

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            bound = signature.bind(*args, **kwargs)
            bound.apply_defaults()
            rendered = ", ".join(
                f"{name}={value!r}" for name, value in bound.arguments.items()
            )
            logger.log(level, "ENTER %s(%s)", location, rendered)
            result = func(*args, **kwargs)
            logger.log(level, "EXIT %s -> %r", location, result)
            return result

        return wrapper  # type: ignore[return-value]

    return decorator


class DebugLogger:
    """Compatibility facade over the centralized project logger."""

    def __init__(
        self,
        enabled: bool = False,
        keystroke_logging: bool = False,
        log_path: str | Path | None = None,
        console_output: bool = True,
    ):
        """
        Initialize the logger with optional controls for verbosity.

        Args:
            enabled: When False, suppress normal entry logs.
            keystroke_logging: When True, allow keystroke-specific logs.
            log_path: Optional file path for timestamped diagnostic logs.
            console_output: Whether diagnostics are mirrored to stdout.
        """
        self.enabled = enabled
        self.keystroke_logging = keystroke_logging
        self.console_output = console_output
        self.log_path = Path(log_path) if log_path is not None else None
        log_root = self.log_path.parent if self.log_path is not None else None
        log_file = self.log_path.name if self.log_path is not None else "phrase_automation.log"
        self._logger = get_logger("phrase_automation", log_file, log_root=log_root)

    def log_entry(self, source: str, **params: Any) -> None:
        """
        Log the provided parameters using the standardized debug format.

        The expected format is: [file.py_FunctionName] param1: value | param2: value

        Args:
            source: Origin label rendered inside the brackets, in
                ``file.py_FunctionName`` form.
            **params: Parameter name/value pairs rendered after the label.
        """
        if not self.enabled:
            return
        self._emit("debug", self._source_or_caller(source), params)

    def log_keystroke(self, source: str, **params: Any) -> None:
        """
        Log keystroke-related events, even when general logging is suppressed.

        Args:
            source: Name of the origin function.
            **params: Additional parameters to render.
        """
        if not self.keystroke_logging:
            return
        self._emit("verbose", self._source_or_caller(source), params)

    def verbose(self, source: str, **params: Any) -> None:
        """Log very high-volume diagnostic details when keystroke logging is enabled."""
        if not self.keystroke_logging:
            return
        self._emit("verbose", source, params)

    def debug(self, source: str, **params: Any) -> None:
        """Log detailed diagnostic context when general debug logging is enabled."""
        if not self.enabled:
            return
        self._emit("debug", source, params)

    def info(self, *args: Any, **params: Any) -> None:
        """Log an important state transition or user-visible action.

        Parameters: self - logger; args - zero or one positional label; params - structured context
            and the legacy keyword label, with source retained as metadata after a positional label.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} args=<redacted count={len(args)}> params=<redacted keys={sorted(params)}>", file=sys.stderr)
        if len(args) > 1:
            if "source" in params:
                raise TypeError("DebugLogger.info() got multiple values for argument 'source'")
            raise TypeError(f"DebugLogger.info() takes 2 positional arguments but {len(args) + 1} were given")
        if args:
            source = args[0]
        elif "source" in params:
            source = params.pop("source")
        else:
            raise TypeError("DebugLogger.info() missing 1 required positional argument: 'source'")
        self._emit("info", source, params)
        print(None, file=sys.stderr)

    def warn(self, source: str, **params: Any) -> None:
        """Log a recoverable failure or degraded behavior."""
        self._emit("warn", source, params)

    def error(self, source: str, **params: Any) -> None:
        """Log an unrecoverable boundary failure before surfacing it to the caller."""
        self._emit("error", source, params)

    def file_log(self, level: str, source: str, **params: Any) -> None:
        """Write one diagnostic to the central file sink without stdout.

        Args:
            level: Logging level name such as ``info`` or ``error``.
            source: Source label for the diagnostic.
            **params: Structured context written to the log record.
        """
        self._emit(level, source, params, console=False)

    def _print(self, source: str, params: dict[str, Any]) -> None:
        """Render a message using the standard debug format.

        Args:
            source: Origin label rendered inside the brackets.
            params: Parameter name/value pairs joined with `` | `` after the label.
        """
        formatted_params = " | ".join(f"{key}: {value}" for key, value in params.items())
        message = f"[{source}] {formatted_params}" if formatted_params else f"[{source}]"
        show_message(message)

    def _source_or_caller(self, source: str) -> str:
        """Return an inferred caller label unless ``source`` is already normalized."""
        if ":" in source:
            return source
        return caller_label(depth=2)

    def _emit(
        self,
        level: str,
        source: str,
        params: dict[str, Any],
        *,
        console: bool | None = None,
    ) -> None:
        """Write one log event to the configured console and central file sink."""
        if console is None:
            console = self.console_output
        if console:
            self._print(source, params)
        formatted_params = " | ".join(f"{key}={value}" for key, value in params.items())
        suffix = f" | {formatted_params}" if formatted_params else ""
        self._logger.log(getattr(logging, level.upper(), logging.INFO), "[%s]%s", source, suffix)
