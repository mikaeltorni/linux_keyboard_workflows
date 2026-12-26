"""Public differentials for focused ACC argv and prompt-history contracts."""

import json
import math
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.hotkey.focused_transfer_launcher import (
    FocusedPromptHistoryLauncher,
    FocusedTransferLauncher,
    FocusedWindowCommandLauncher,
)

GENERIC_ERROR = "Prompt history unavailable for this console."
MISSING_FOCUS_ERROR = "Focus an ACC agent console to view its prompts."


def test_private_command_preserves_argv_and_session_id_precedence():
    """Keep the private argv helper and its exact session/title precedence.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    launcher = FocusedTransferLauncher(title_provider=lambda: "provider")
    assert launcher._command("AI ▶ title", "session id") == [
        "agent-command-center", "transfer-window", "--session-id", "session id",
    ]
    assert launcher._command("AI ▶ title", "") == [
        "agent-command-center", "transfer-window", "--title", "AI ▶ title",
    ]
    assert launcher._command("", "") == ["agent-command-center", "transfer-window"]
    print(None)


def test_history_dispatch_appends_json_and_skips_center_for_session_id():
    """Preserve private dispatch, argv order and session-center suppression.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    events = []
    center = Mock(side_effect=lambda: events.append("center") or (10, 20))
    runner = Mock(side_effect=lambda argv, **kwargs: events.append(("run", argv, kwargs)) or subprocess.CompletedProcess(
        argv, 0, json.dumps({"title": "History", "prompts": ["hello"]})
    ))
    ready = Mock(side_effect=lambda *args: events.append(("ready", args)))
    launcher = FocusedPromptHistoryLauncher(
        title_provider=lambda: "provider",
        center_provider=center,
        history_ready=ready,
        process_runner=runner,
    )
    launcher._dispatch_title("ignored title", session_id="session id")
    assert events == [
        (
            "run",
            ["agent-command-center", "prompt-history", "--session-id", "session id", "--json"],
            {"capture_output": True, "text": True, "timeout": 10, "check": False},
        ),
        ("ready", ("History", ["hello"], None, None)),
    ]
    center.assert_not_called()
    print(None)


@pytest.mark.parametrize(
    ("raw", "title", "turns"),
    [
        ('{"prompts":["one","two"]}', "Prompt history", ["one", "two"]),
        ('{"title":"","prompts":["one"]}', "Prompt history", ["one"]),
        ('{"title":123,"prompts":["one"]}', "123", ["one"]),
        ('{"title":true,"prompts":["one"]}', "True", ["one"]),
        ('{"title":NaN,"prompts":["one"]}', "nan", ["one"]),
        ('{"title":Infinity,"prompts":["one"]}', "inf", ["one"]),
        ('{"title":"History","prompts":["ok"],"ignored":NaN}', "History", ["ok"]),
        ('{"title":"first","title":"last","prompts":["one"],"prompts":["two"]}', "last", ["two"]),
        (
            '{"title":" ▶ History","prompts":["fallback"],"turns":['
            '"plain",{"role":"user","text":"hello"},'
            '{"role":"work","text":"worked"},{"role":"agent","text":"done"}]}',
            " ▶ History",
            ["plain", {"role": "user", "text": "hello"}, {"role": "work", "text": "worked"}, {"role": "agent", "text": "done"}],
        ),
    ],
)
def test_prompt_history_accepts_original_json_contract(raw, title, turns):
    """Match Python JSON parsing, title conversion and turn extraction exactly.
    Parameters: raw - original JSON text; title - expected heading; turns - expected turns.
    Returns: None.
    """
    print(f"raw={raw!r} title={title!r} turns=<redacted>")
    ready = []
    launcher = FocusedPromptHistoryLauncher(
        title_provider=lambda: "AI",
        history_ready=lambda *args: ready.append(args),
        process_runner=lambda argv, **kwargs: subprocess.CompletedProcess(argv, 0, raw),
    )
    launcher._dispatch_title("AI")
    assert ready == [(title, turns, None, None)]
    print(None)


def test_prompt_history_preserves_surrogates_and_ignores_extra_turn_fields():
    """Keep Python-only string and ignored-field behavior across the boundary.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    raw = '{"title":"\\ud800","prompts":["\\ud800"],"turns":[{"role":"user","text":"\\ud800","extra":NaN}]}'
    expected = chr(0xD800)
    ready = []
    launcher = FocusedPromptHistoryLauncher(
        title_provider=lambda: "AI",
        history_ready=lambda *args: ready.append(args),
        process_runner=lambda argv, **kwargs: subprocess.CompletedProcess(argv, 0, raw),
    )
    launcher._dispatch_title("AI")
    assert ready[0][0] == expected
    assert ready[0][1][0]["role"] == "user"
    assert ready[0][1][0]["text"] == expected
    assert math.isnan(ready[0][1][0]["extra"])
    assert ready[0][2:] == (None, None)
    print(None)


@pytest.mark.parametrize(
    "raw",
    [
        "{",
        "[]",
        "{}",
        '{"prompts":"bad"}',
        '{"prompts":[1]}',
        '{"prompts":["ok"],"turns":null}',
        '{"prompts":["ok"],"turns":{}}',
        '{"prompts":["ok"],"turns":[1]}',
        '{"prompts":["ok"],"turns":[{"role":"root","text":"x"}]}',
        '{"prompts":["ok"],"turns":[{"role":"user","text":1}]}',
        '{"prompts":["ok"],"turns":[{"role":"user","text":{"__kbw_surrogate_string__":true}}]}',
        '{"prompts":["ok"],"turns":[{"role":"user"}]}',
    ],
)
def test_prompt_history_rejects_invalid_json_payloads(raw):
    """Return the original generic callback error for invalid response shapes.
    Parameters: raw - malformed or invalid original JSON text.
    Returns: None.
    """
    print(f"raw={raw!r}")
    ready = []
    launcher = FocusedPromptHistoryLauncher(
        title_provider=lambda: "AI",
        history_ready=lambda *args: ready.append(args),
        process_runner=lambda argv, **kwargs: subprocess.CompletedProcess(argv, 0, raw),
    )
    launcher._dispatch_title("AI")
    assert ready == [("Prompt history", [], GENERIC_ERROR, None)]
    print(None)


@pytest.mark.parametrize(
    "failure",
    [
        subprocess.CompletedProcess([], 2, '{"prompts":["hidden"]}'),
        OSError("missing ACC"),
        subprocess.TimeoutExpired(cmd="agent-command-center", timeout=10),
    ],
)
def test_prompt_history_preserves_process_failures(failure):
    """Keep nonzero exits and process exceptions on the generic error path.
    Parameters: failure - completed nonzero result or injected process exception.
    Returns: None.
    """
    print(f"failure={type(failure).__name__}")
    ready = []
    if isinstance(failure, subprocess.CompletedProcess):
        runner = Mock(return_value=failure)
    else:
        runner = Mock(side_effect=failure)
    launcher = FocusedPromptHistoryLauncher(
        title_provider=lambda: "AI",
        history_ready=lambda *args: ready.append(args),
        process_runner=runner,
    )
    launcher._dispatch_title("AI")
    assert ready == [("Prompt history", [], GENERIC_ERROR, None)]
    print(None)


def test_center_probe_failure_is_nonfatal_and_precedes_callback():
    """Keep center probe errors nonfatal and preserve provider/callback order.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    events = []
    center = Mock(side_effect=lambda: events.append("center") or (_ for _ in ()).throw(OSError("no center")))
    runner = Mock(side_effect=lambda argv, **kwargs: events.append("run") or subprocess.CompletedProcess(
        argv, 0, '{"prompts":["ok"]}'
    ))
    ready = Mock(side_effect=lambda *args: events.append(("ready", args)))
    launcher = FocusedPromptHistoryLauncher(
        title_provider=lambda: "AI",
        center_provider=center,
        history_ready=ready,
        process_runner=runner,
    )
    launcher._dispatch_title("AI")
    assert events == [
        "center",
        "run",
        ("ready", ("Prompt history", ["ok"], None, None)),
    ]
    print(None)


def test_missing_or_failing_title_uses_specific_callback_without_process():
    """Keep title-provider failures distinct and avoid center/process calls.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    for provider in (Mock(return_value=None), Mock(side_effect=OSError("no title"))):
        center = Mock()
        runner = Mock()
        ready = Mock()
        launcher = FocusedPromptHistoryLauncher(
            title_provider=provider,
            center_provider=center,
            history_ready=ready,
            process_runner=runner,
        )
        launcher._launch_worker()
        provider.assert_called_once_with()
        center.assert_not_called()
        runner.assert_not_called()
        ready.assert_called_once_with("Prompt history", [], MISSING_FOCUS_ERROR, None)
    print(None)


def test_title_ready_callback_replaces_process_dispatch_in_order():
    """Preserve injectable title provider and title-ready callback ordering.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    events = []
    provider = Mock(side_effect=lambda: events.append("provider") or "AI title")
    process = Mock(side_effect=lambda *args, **kwargs: events.append("process"))
    ready = Mock(side_effect=lambda *args, **kwargs: events.append(("ready", args, kwargs)))
    launcher = FocusedWindowCommandLauncher(
        title_provider=provider,
        action="copy-window",
        worker_name="worker",
        title_ready=ready,
        process_launcher=process,
    )
    launcher._launch_worker()
    assert events == ["provider", ("ready", ("AI title",), {})]
    process.assert_not_called()
    print(None)


def test_session_id_title_ready_uses_id_without_probing_provider():
    """Preserve hovered-session callback arguments and provider suppression.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    provider = Mock(return_value="provider")
    process = Mock()
    ready = Mock()
    launcher = FocusedWindowCommandLauncher(
        title_provider=provider,
        action="copy-window",
        worker_name="worker",
        title_ready=ready,
        process_launcher=process,
    )
    launcher._launch_worker(session_id="session", title="")
    provider.assert_not_called()
    process.assert_not_called()
    ready.assert_called_once_with("session", session_id="session")
    print(None)


def test_confirm_uses_injected_thread_and_session_argv_in_order():
    """Keep confirmation thread naming, injection and dispatch ordering intact.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    events = []

    def start_target(target):
        """Run one injected target after recording its start.
        Parameters: target - zero-argument worker callback.
        Returns: the target result.
        """
        print(f"target={target}")
        events.append("start")
        result = target()
        print("result=None")
        return result

    factory = Mock(side_effect=lambda **kwargs: SimpleNamespace(
        start=lambda: start_target(kwargs["target"])
    ))
    process = Mock(side_effect=lambda argv, **kwargs: events.append(("process", argv, kwargs)))
    launcher = FocusedTransferLauncher(
        title_provider=lambda: "provider",
        thread_factory=factory,
        process_launcher=process,
    )
    launcher.confirm("ignored", session_id="session")
    assert events[0] == "start"
    assert events[1][0] == "process"
    assert events[1][1] == [
        "agent-command-center", "transfer-window", "--session-id", "session",
    ]
    assert factory.call_args.kwargs["name"] == "phrase-focused-transfer-confirmed"
    assert factory.call_args.kwargs["daemon"] is True
    print(None)
