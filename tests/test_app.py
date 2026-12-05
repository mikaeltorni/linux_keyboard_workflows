"""Tests for application-level logging setup."""

import sys

import src.app as app
from src.app import build_debug_logger


def test_build_debug_logger_uses_project_log_path(tmp_path, monkeypatch):
    """Key logging must default off when no explicit opt-in exists."""
    monkeypatch.delenv("PHRASE_AUTOMATION_DEBUG", raising=False)
    monkeypatch.delenv("PHRASE_AUTOMATION_KEYSTROKE_LOGGING", raising=False)
    monkeypatch.setenv("PHRASE_AUTOMATION_CONFIG_DIR", str(tmp_path / "config"))

    logger = build_debug_logger(tmp_path)

    assert logger.enabled is False
    assert logger.keystroke_logging is False
    assert logger.log_path == tmp_path / ".log" / "phrase_automation.log"


def test_build_debug_logger_reads_explicit_local_opt_in(tmp_path, monkeypatch):
    """The installer-owned config file should enable key logging explicitly."""
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "key-logging.conf").write_text("enabled=true\n", encoding="utf-8")
    monkeypatch.delenv("PHRASE_AUTOMATION_KEYSTROKE_LOGGING", raising=False)
    monkeypatch.setenv("PHRASE_AUTOMATION_CONFIG_DIR", str(config_dir))

    logger = build_debug_logger(tmp_path)

    assert logger.keystroke_logging is True


def test_build_debug_logger_honors_environment_flags(tmp_path, monkeypatch):
    """Environment flags should enable debug logs and suppress keystroke logs."""
    monkeypatch.setenv("PHRASE_AUTOMATION_DEBUG", "1")
    monkeypatch.setenv("PHRASE_AUTOMATION_KEYSTROKE_LOGGING", "0")

    logger = build_debug_logger(tmp_path)

    assert logger.enabled is True
    assert logger.keystroke_logging is False


def test_build_debug_logger_environment_can_enable_key_logging(tmp_path, monkeypatch):
    """A developer can temporarily override the persisted setting explicitly."""
    monkeypatch.setenv("PHRASE_AUTOMATION_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("PHRASE_AUTOMATION_KEYSTROKE_LOGGING", "1")

    logger = build_debug_logger(tmp_path)

    assert logger.keystroke_logging is True


def test_machine_command_logger_uses_active_project_dir(tmp_path, monkeypatch):
    """Machine commands use the active root without loading noisy hotkey config."""
    active_root = tmp_path / "active"
    captured = {}
    monkeypatch.setattr(sys, "argv", ["pa", "add-in-progress"])
    monkeypatch.setattr(app, "resolve_project_dir", lambda: active_root)
    monkeypatch.setattr(
        app,
        "build_debug_logger",
        lambda project_dir, console_output=True: captured.update(
            {
                "project_dir": project_dir,
                "console_output": console_output,
            }
        )
        or _StopLogger(),
    )
    monkeypatch.setattr(
        app,
        "HotkeySettings",
        lambda logger: (_ for _ in ()).throw(
            AssertionError("machine commands must not load hotkey settings")
        ),
    )
    monkeypatch.setattr(
        app,
        "CLIArgumentsParser",
        lambda logger, bindings: captured.update({"bindings": bindings})
        or _StopParser(),
    )

    try:
        app.main()
    except SystemExit:
        pass

    assert captured == {
        "project_dir": active_root,
        "console_output": False,
        "bindings": [],
    }


class _StopLogger:
    """Minimal logger double used to stop app setup after CLI parsing."""

    keystroke_logging = False

    def info(self, *args, **kwargs):
        """Accept application info logs."""

    def log_entry(self, *args, **kwargs):
        """Accept application entry logs."""


class _StopParser:
    """Parser double that ends the test before any command handler runs."""

    def parse(self):
        """Stop the application after logger construction."""
        raise SystemExit(0)
