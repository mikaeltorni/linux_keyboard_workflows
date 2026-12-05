"""Tests for src/debug_logger.py — centralized logging helpers."""

import logging
import os

from src.debug_logger import DebugLogger, get_logger, log_call


class TestDebugLogger:
    """Test suite for the DebugLogger component."""

    def test_init_defaults(self):
        """DebugLogger should keep sensitive keystroke logging off by default."""
        logger = DebugLogger()
        assert logger.enabled is False
        assert logger.keystroke_logging is False

    def test_init_custom_values(self):
        """DebugLogger should accept custom initialization values."""
        logger = DebugLogger(enabled=True, keystroke_logging=False)
        assert logger.enabled is True
        assert logger.keystroke_logging is False

    def test_log_entry_disabled_does_not_print(self, capsys):
        """When enabled=False, log_entry should not produce any output."""
        logger = DebugLogger(enabled=False)
        logger.log_entry("test_module_test_function", param1="value1", param2=42)
        captured = capsys.readouterr()
        assert captured.out == ""

    def test_log_entry_enabled_prints_formatted(self, tmp_path, capsys):
        """When enabled=True, log_entry should print formatted debug message."""
        logger = DebugLogger(enabled=True, log_path=tmp_path / ".log" / "phrase_automation.log")
        logger.log_entry("test_module_test_function", param1="value1", param2=42)
        captured = capsys.readouterr()
        assert "[test_debug_logger.py:test_log_entry_enabled_prints_formatted]" in captured.out
        assert "param1: value1" in captured.out
        assert "param2: 42" in captured.out

    def test_log_entry_no_params_prints_source_only(self, tmp_path, capsys):
        """When no parameters are provided, log_entry should print source name only."""
        logger = DebugLogger(enabled=True, log_path=tmp_path / ".log" / "phrase_automation.log")
        logger.log_entry("test_module_test_function")
        captured = capsys.readouterr()
        assert "[test_debug_logger.py:test_log_entry_no_params_prints_source_only]" in captured.out

    def test_log_keystroke_respects_flag(self, capsys):
        """log_keystroke should respect the keystroke_logging flag."""
        logger = DebugLogger(enabled=True, keystroke_logging=False)
        logger.log_keystroke("test_module_keystroke", event="keydown")
        captured = capsys.readouterr()
        assert captured.out == ""

    def test_log_keystroke_enabled_prints(self, tmp_path, capsys):
        """log_keystroke should print when keystroke_logging=True."""
        logger = DebugLogger(
            enabled=False,
            keystroke_logging=True,
            log_path=tmp_path / ".log" / "phrase_automation.log",
        )
        logger.log_keystroke("test_module_keystroke", event="keydown")
        captured = capsys.readouterr()
        assert "[test_debug_logger.py:test_log_keystroke_enabled_prints]" in captured.out
        assert "event: keydown" in captured.out

    def test_log_format_with_multiple_params(self, tmp_path, capsys):
        """log_entry should format multiple parameters with ' | ' separator."""
        logger = DebugLogger(enabled=True, log_path=tmp_path / ".log" / "phrase_automation.log")
        logger.log_entry("test_module_func", a=1, b="two", c=True)
        captured = capsys.readouterr()
        assert "a: 1" in captured.out
        assert "b: two" in captured.out
        assert "c: True" in captured.out

    def test_info_writes_timestamped_file_line(self, tmp_path, capsys):
        """info should always mirror a timestamped level line to the configured log file."""
        log_path = tmp_path / ".log" / "phrase_automation.log"
        logger = DebugLogger(log_path=log_path)

        logger.info("service_started", project_dir="/repo")

        captured = capsys.readouterr()
        assert "[service_started]" in captured.out
        assert "project_dir: /repo" in captured.out
        log_text = log_path.read_text(encoding="utf-8")
        assert "INFO [phrase_automation] [service_started]" in log_text
        assert "project_dir=/repo" in log_text

    def test_file_log_preserves_machine_readable_stdout(self, tmp_path, capsys):
        """File-only diagnostics must not corrupt a JSON-producing CLI command."""
        log_path = tmp_path / ".log" / "phrase_automation.log"
        logger = DebugLogger(log_path=log_path)

        logger.file_log("info", "bridge_completed", note_id="note-1")

        assert capsys.readouterr().out == ""
        assert "INFO [phrase_automation] [bridge_completed]" in log_path.read_text(
            encoding="utf-8"
        )

    def test_debug_respects_enabled_flag_for_file_sink(self, tmp_path, capsys):
        """debug should stay silent unless general debug logging is enabled."""
        log_path = tmp_path / ".log" / "phrase_automation.log"
        logger = DebugLogger(enabled=False, log_path=log_path)

        logger.debug("debug_suppressed", value=1)

        captured = capsys.readouterr()
        assert captured.out == ""
        assert not log_path.exists()

    def test_warn_and_error_always_log(self, tmp_path, capsys):
        """warn and error should capture recoverable and boundary failures."""
        log_path = tmp_path / ".log" / "phrase_automation.log"
        logger = DebugLogger(log_path=log_path)

        logger.warn("recoverable", reason="missing display")
        logger.error("failed", reason="device")

        captured = capsys.readouterr()
        assert "[recoverable]" in captured.out
        assert "[failed]" in captured.out
        log_text = log_path.read_text(encoding="utf-8")
        assert "WARNING [phrase_automation] [recoverable]" in log_text
        assert "ERROR [phrase_automation] [failed]" in log_text

    def test_get_logger_is_idempotent_and_writes_to_log_dir(self, tmp_path):
        """get_logger should configure one file handler under the provided log root."""
        logger_name = f"phrase_automation_test_{id(tmp_path)}"

        first = get_logger(logger_name, "central.log", log_root=tmp_path / ".log")
        second = get_logger(logger_name, "central.log", log_root=tmp_path / ".log")
        first.info("centralized")

        assert first is second
        assert len(first.handlers) == 1
        assert "centralized" in (tmp_path / ".log" / "central.log").read_text(encoding="utf-8")

    def test_get_logger_restricts_local_log_permissions(self, tmp_path):
        """Potentially sensitive local logs should be private to their owner."""
        log_dir = tmp_path / ".log"
        logger = get_logger(
            f"phrase_automation_permissions_{id(tmp_path)}",
            "private.log",
            log_root=log_dir,
        )

        logger.info("private")

        assert log_dir.stat().st_mode & 0o777 == 0o700
        assert (log_dir / "private.log").stat().st_mode & 0o777 == 0o600

    def test_get_logger_rotates_at_the_configured_size(self, tmp_path):
        """Repeated diagnostics should stay within a bounded set of log files."""
        log_dir = tmp_path / ".log"
        logger = get_logger(
            f"phrase_automation_rotation_{id(tmp_path)}",
            "bounded.log",
            log_root=log_dir,
            max_bytes=180,
            backup_count=2,
        )

        for index in range(20):
            logger.info("diagnostic-%02d-%s", index, "x" * 40)

        assert (log_dir / "bounded.log.1").exists()
        assert len(list(log_dir.glob("bounded.log*"))) <= 3

    def test_log_file_permissions_are_not_reset_for_every_record(
        self, tmp_path, monkeypatch
    ):
        """The input loop must not issue a chmod syscall for every diagnostic."""
        log_path = tmp_path / ".log" / "private.log"
        real_chmod = os.chmod
        chmod_paths: list[str] = []

        def recording_chmod(path, mode):
            chmod_paths.append(os.fspath(path))
            real_chmod(path, mode)

        monkeypatch.setattr(os, "chmod", recording_chmod)
        logger = get_logger(
            f"phrase_automation_chmod_{id(tmp_path)}",
            log_path.name,
            log_root=log_path.parent,
        )

        logger.info("first")
        logger.info("second")

        assert chmod_paths.count(str(log_path)) == 1

    def test_log_call_records_arguments_and_return_value(self, tmp_path):
        """log_call should emit only entry arguments and the return value."""
        logger = get_logger(
            f"phrase_automation_trace_{id(tmp_path)}",
            "trace.log",
            log_root=tmp_path / ".log",
        )

        @log_call(logger, level=logging.INFO)
        def combine(left, right="b"):
            return f"{left}-{right}"

        assert combine("a", right="c") == "a-c"

        log_text = (tmp_path / ".log" / "trace.log").read_text(encoding="utf-8")
        assert "ENTER test_debug_logger.py:" in log_text
        assert "left='a'" in log_text
        assert "right='c'" in log_text
        assert "EXIT test_debug_logger.py:" in log_text
        assert "-> 'a-c'" in log_text
