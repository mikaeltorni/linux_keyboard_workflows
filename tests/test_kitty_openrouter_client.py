"""Tests for the shared kitty-terminal-description OpenRouter CLI adapter."""

from __future__ import annotations

import json
from subprocess import CompletedProcess

from src.kitty_openrouter_client import KittyOpenRouterClient
from src.openrouter_client import DEFAULT_MODEL, STATUS_NO_KEY, STATUS_OK
from src.openrouter_client import STATUS_REQUEST_FAILED


def test_generate_text_sends_json_on_stdin_and_parses_json_result():
    calls: list[tuple[list[str], dict[str, object]]] = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return CompletedProcess(
            command,
            0,
            stdout=json.dumps(
                {"status": "ok", "text": "# Shared result", "detail": ""}
            ),
            stderr="",
        )

    client = KittyOpenRouterClient(
        executable="/installed/kitty-terminal-description",
        runner=run,
    )

    result = client.generate_text(
        system_prompt="Update only changed facts.",
        user_prompt="Complete Git diff.",
        model=DEFAULT_MODEL,
        max_tokens=65_536,
        temperature=0.0,
        event="project_system_prompt_update",
    )

    assert result.status == STATUS_OK
    assert result.text == "# Shared result"
    assert calls[0][0] == [
        "/installed/kitty-terminal-description",
        "generate-json",
    ]
    request = json.loads(str(calls[0][1]["input"]))
    assert request == {
        "system_prompt": "Update only changed facts.",
        "user_prompt": "Complete Git diff.",
        "model": DEFAULT_MODEL,
        "max_tokens": 65_536,
        "temperature": 0.0,
    }
    assert calls[0][1]["text"] is True
    assert calls[0][1]["capture_output"] is True
    assert calls[0][1]["check"] is False


def test_generate_text_preserves_structured_shared_cli_failures():
    def run(command, **_kwargs):
        return CompletedProcess(
            command,
            0,
            stdout=json.dumps(
                {
                    "status": "no_key",
                    "text": "",
                    "detail": "no OPENROUTER_API_KEY",
                }
            ),
            stderr="",
        )

    result = KittyOpenRouterClient(executable="kitty", runner=run).generate_text(
        system_prompt="system",
        user_prompt="user",
        model="model",
        max_tokens=1,
        temperature=0.0,
    )

    assert result.status == STATUS_NO_KEY
    assert result.detail == "no OPENROUTER_API_KEY"


def test_generate_text_reports_missing_shared_cli_without_running(monkeypatch):
    monkeypatch.setattr("src.kitty_openrouter_client.shutil.which", lambda _name: None)
    client = KittyOpenRouterClient(runner=lambda *_args, **_kwargs: None)

    result = client.generate_text(
        system_prompt="system",
        user_prompt="user",
        model="model",
        max_tokens=1,
    )

    assert result.status == STATUS_REQUEST_FAILED
    assert result.detail == "kitty-terminal-description CLI not found"
