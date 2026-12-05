"""Tests for src/openrouter_client.py — command parsing and response handling."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.openrouter_client import (
    DEFAULT_MODEL,
    STATUS_OK,
    CommandResult,
    OpenRouterClient,
    parse_commands,
)


def test_parse_fenced_bash_block():
    text = "Here you go:\n```bash\nls -la\npwd\n```\nDone."
    assert parse_commands(text) == ["ls -la", "pwd"]


def test_parse_multiple_fenced_blocks_concatenated():
    text = "```\necho a\n```\nand\n```\necho b\n```"
    assert parse_commands(text) == ["echo a", "echo b"]


def test_parse_raw_lines_without_fence():
    assert parse_commands("du -sh *\nfind . -name '*.py'") == [
        "du -sh *",
        "find . -name '*.py'",
    ]


def test_parse_strips_trailing_comments():
    assert parse_commands("ls -la  # list all files") == ["ls -la"]


def test_parse_joins_line_continuations():
    text = "find /home -name '*.log' \\\n  -mtime +30"
    assert parse_commands(text) == ["find /home -name '*.log' -mtime +30"]


def test_parse_dedupes_repeated_commands():
    assert parse_commands("echo hi\necho hi") == ["echo hi"]


def test_parse_empty_yields_empty_list():
    assert parse_commands("") == []
    assert parse_commands("   \n  ") == []


def test_parse_trailing_comment_is_stripped_after_text():
    assert parse_commands("grep -n 'pattern' file.py  # find matches") == [
        "grep -n 'pattern' file.py"
    ]


def test_parse_comment_only_line_is_dropped():
    assert parse_commands("# just a comment\nls -la") == ["ls -la"]


def test_generate_commands_accepts_debug_logger(monkeypatch):
    """Regression: DebugLogger must not crash the worker thread on stdlib-style calls."""
    from src.debug_logger import DebugLogger
    from src.openrouter_client import OpenRouterClient

    monkeypatch.setattr(
        "src.openrouter_client._read_cache",
        lambda prompt, model: "echo cached",
    )
    result = OpenRouterClient(logger=DebugLogger(enabled=True)).generate_commands("anything")
    assert result.status == STATUS_OK
    assert result.commands == ["echo cached"]


def test_generate_commands_uses_cache_without_network(monkeypatch):
    """A cache hit returns parsed commands without reading the key or network."""
    from src.openrouter_client import OpenRouterClient

    network_hit = []

    def fake_urlopen(*args, **kwargs):
        network_hit.append(True)
        raise AssertionError("network must not be hit on a cache hit")

    monkeypatch.setattr("src.openrouter_client.request.urlopen", fake_urlopen)
    monkeypatch.setattr(
        "src.openrouter_client._read_cache",
        lambda prompt, model: "echo cached",
    )
    result = OpenRouterClient(logger=MagicMock()).generate_commands("anything")
    assert result.status == STATUS_OK
    assert result.commands == ["echo cached"]
    assert result.detail == "cache"
    assert network_hit == []


def test_generate_text_reuses_openrouter_request_path(monkeypatch):
    """Project prompts use the same dependency-free model request as §ac."""

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"choices":[{"message":{"content":"# Project prompt"}}]}'

    requests = []

    def fake_urlopen(req, timeout):
        requests.append((req, timeout))
        return _Response()

    monkeypatch.setattr("src.openrouter_client.request.urlopen", fake_urlopen)
    result = OpenRouterClient(
        logger=MagicMock(),
        model=DEFAULT_MODEL,
        key="secret",
    ).generate_text(
        system_prompt="Edit minimally.",
        user_prompt="Existing prompt and notes.",
        max_tokens=2400,
        event="project_system_prompt",
    )

    assert result.status == STATUS_OK
    assert result.text == "# Project prompt"
    assert len(requests) == 1


class _FakeStream:
    """Minimal urlopen stand-in yielding raw SSE byte lines."""

    def __init__(self, lines):
        self._lines = list(lines)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self._lines)


def _sse(*payloads: str) -> list[bytes]:
    return [line.encode("utf-8") for line in payloads]


def _delta(text: str) -> str:
    import json as _json

    return "data: " + _json.dumps({"choices": [{"delta": {"content": text}}]})


def test_streaming_accumulates_and_skips_keepalives(monkeypatch):
    lines = _sse(
        ": OPENROUTER PROCESSING",
        "",
        _delta("Hello"),
        ": OPENROUTER PROCESSING",
        _delta(" world"),
        "data: [DONE]",
        _delta(" never-read-after-done"),
    )
    monkeypatch.setattr(
        "src.openrouter_client.request.urlopen",
        lambda req, timeout=None: _FakeStream(lines),
    )
    client = OpenRouterClient(logger=MagicMock(), key="test-key")
    result = client.generate_text_streaming(
        system_prompt="sys", user_prompt="usr", max_tokens=64
    )
    assert result.status == STATUS_OK
    assert result.text == "Hello world"


def test_streaming_reports_tokens_to_callback(monkeypatch):
    lines = _sse(_delta("a"), _delta("b"), _delta("c"), "data: [DONE]")
    monkeypatch.setattr(
        "src.openrouter_client.request.urlopen",
        lambda req, timeout=None: _FakeStream(lines),
    )
    seen: list[tuple[int, int]] = []
    client = OpenRouterClient(logger=MagicMock(), key="test-key")
    result = client.generate_text_streaming(
        system_prompt="sys",
        user_prompt="usr",
        max_tokens=64,
        token_callback=lambda tokens, chars, elapsed: seen.append((tokens, chars)),
        log_interval_seconds=0.0,
    )
    assert result.status == STATUS_OK
    # Progress is reported live, monotonically, before the response completes.
    assert seen, "expected live token progress"
    assert [t for t, _ in seen] == sorted(t for t, _ in seen)
    assert seen[-1][0] >= 3


def test_streaming_prefers_reported_usage_tokens(monkeypatch):
    import json as _json

    lines = _sse(
        _delta("a"),
        "data: " + _json.dumps({"choices": [], "usage": {"completion_tokens": 42}}),
        _delta("b"),
        "data: [DONE]",
    )
    monkeypatch.setattr(
        "src.openrouter_client.request.urlopen",
        lambda req, timeout=None: _FakeStream(lines),
    )
    seen: list[int] = []
    client = OpenRouterClient(logger=MagicMock(), key="test-key")
    client.generate_text_streaming(
        system_prompt="sys",
        user_prompt="usr",
        max_tokens=64,
        token_callback=lambda tokens, chars, elapsed: seen.append(tokens),
        log_interval_seconds=0.0,
    )
    assert 42 in seen, "usage.completion_tokens should override the delta count"


def test_streaming_survives_failing_callback(monkeypatch):
    lines = _sse(_delta("a"), _delta("b"), "data: [DONE]")
    monkeypatch.setattr(
        "src.openrouter_client.request.urlopen",
        lambda req, timeout=None: _FakeStream(lines),
    )

    def _boom(*args):
        raise RuntimeError("progress sink exploded")

    client = OpenRouterClient(logger=MagicMock(), key="test-key")
    result = client.generate_text_streaming(
        system_prompt="sys",
        user_prompt="usr",
        max_tokens=64,
        token_callback=_boom,
        log_interval_seconds=0.0,
    )
    assert result.status == STATUS_OK
    assert result.text == "ab"


def test_streaming_malformed_json_lines_are_skipped(monkeypatch):
    lines = _sse(_delta("ok"), "data: {not json", "data: [DONE]")
    monkeypatch.setattr(
        "src.openrouter_client.request.urlopen",
        lambda req, timeout=None: _FakeStream(lines),
    )
    client = OpenRouterClient(logger=MagicMock(), key="test-key")
    result = client.generate_text_streaming(
        system_prompt="sys", user_prompt="usr", max_tokens=64
    )
    assert result.status == STATUS_OK
    assert result.text == "ok"


def test_default_model_and_api_command_override(monkeypatch):
    """DEFAULT_MODEL is Qwen3.7 Flash; OPENROUTER_API_COMMAND_MODEL still wins."""
    from src import openrouter_client as orc

    assert orc.DEFAULT_MODEL == "qwen/qwen3.7-flash"
    monkeypatch.delenv("OPENROUTER_API_COMMAND_MODEL", raising=False)
    assert orc._resolve_model() == orc.DEFAULT_MODEL
    monkeypatch.setenv("OPENROUTER_API_COMMAND_MODEL", "vendor/override-model")
    assert orc._resolve_model() == "vendor/override-model"

