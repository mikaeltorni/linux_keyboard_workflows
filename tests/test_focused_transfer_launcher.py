"""Tests for the non-blocking focused-window transfer bridge."""

from __future__ import annotations

import json
import subprocess

from src.hotkey.focused_transfer_launcher import (
    FocusedPromptHistoryLauncher,
    FocusedPromptCopyLauncher,
    FocusedTransferLauncher,
    StoppedCodexBatchTransferLauncher,
)


def test_prompt_history_launcher_uses_shared_title_scoped_worker():
    """§+H fetches exact title-scoped JSON without opening a desktop window."""
    calls: list[tuple[list[str], dict]] = []
    ready = []
    def run(argv, **kwargs):
        calls.append((list(argv), kwargs))
        return subprocess.CompletedProcess(argv, 0, '{"title":"Prompt history — Demo","prompts":["/goal one","continue"]}')
    launcher = FocusedPromptHistoryLauncher(
        title_provider=lambda: "AI - Demo project - worktree",
        center_provider=lambda: (200, 300),
        history_ready=lambda *args: ready.append(args),
        process_runner=run,
    )
    launcher._launch_worker()
    assert calls == [([
        "agent-command-center", "prompt-history", "--title",
        "AI - Demo project - worktree", "--json",
    ], {"capture_output": True, "text": True, "timeout": 10, "check": False})]
    assert ready == [("Prompt history — Demo", ["/goal one", "continue"], None, (200, 300))]


def test_prompt_history_launcher_passes_ordered_speaker_turns():
    turns = [{"role": "user", "text": "hello"},
             {"role": "work", "text": "Agent worked for 3 minutes with 2 messages"},
             {"role": "agent", "text": "hi"}]
    ready = []
    launcher = FocusedPromptHistoryLauncher(
        title_provider=lambda: "AI - Demo",
        history_ready=lambda *args: ready.append(args),
        process_runner=lambda argv, **kwargs: subprocess.CompletedProcess(
            argv, 0, json.dumps({"title": "History", "prompts": ["hello"], "turns": turns})
        ),
    )
    launcher._launch_worker()
    assert ready == [("History", turns, None, None)]


def test_prompt_history_missing_title_reports_error_without_running_acc():
    ready = []
    launcher = FocusedPromptHistoryLauncher(
        title_provider=lambda: None,
        history_ready=lambda *args: ready.append(args),
        process_runner=lambda *_args, **_kwargs: 1 / 0,
    )
    launcher._launch_worker()
    assert ready == [("Prompt history", [],
                      "Focus an ACC agent console to view its prompts.", None)]


def test_launch_defers_window_probe_to_background_thread():
    """Starting a transfer never performs xprop or process I/O on evdev."""
    probe_calls: list[bool] = []
    threads: list[object] = []

    class DeferredThread:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.started = False
            threads.append(self)

        def start(self):
            self.started = True

    launcher = FocusedTransferLauncher(
        title_provider=lambda: probe_calls.append(True) or "ACC title",
        thread_factory=DeferredThread,
    )

    launcher.launch()

    assert probe_calls == []
    assert len(threads) == 1
    assert threads[0].started is True
    assert threads[0].kwargs["daemon"] is True


def test_worker_invokes_acc_title_resolver_without_a_shell():
    """Focused titles are passed as one argv value, including spaces."""
    calls: list[tuple[list[str], dict[str, object]]] = []

    def spawn(argv, **kwargs):
        calls.append((list(argv), dict(kwargs)))
        return object()

    launcher = FocusedTransferLauncher(
        title_provider=lambda: "AI - Demo - old provider",
        process_launcher=spawn,
    )

    launcher._launch_worker()

    assert calls == [
        (
            [
                "agent-command-center",
                "transfer-window",
                "--title",
                "AI - Demo - old provider",
            ],
            {
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
                "start_new_session": True,
            },
        )
    ]


def test_worker_does_not_spawn_without_focused_kitty_title():
    """A desktop or unrelated focus leaves the current session untouched."""
    calls: list[list[str]] = []
    launcher = FocusedTransferLauncher(
        title_provider=lambda: None,
        process_launcher=lambda argv, **_kwargs: calls.append(list(argv)),
    )

    launcher._launch_worker()

    assert calls == []


def test_stopped_batch_worker_launches_title_free_acc_command_off_input_thread():
    """The global §+Ä action uses the same daemon dispatch path as §+9."""
    calls: list[list[str]] = []
    threads = []

    class DeferredThread:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            threads.append(self)

        def start(self):
            pass

    launcher = StoppedCodexBatchTransferLauncher(
        process_launcher=lambda argv, **_kwargs: calls.append(list(argv)),
        thread_factory=DeferredThread,
    )
    launcher.launch()
    assert calls == []
    assert threads[0].kwargs["daemon"] is True
    threads[0].kwargs["target"]()
    assert calls == [["agent-command-center", "transfer-stopped"]]


def test_prompt_copy_launcher_confirms_title_before_spawning_copy_bridge():
    """Prompt copy probes focus first, then launches only after confirmation."""
    calls: list[tuple[list[str], dict[str, object]]] = []
    titles: list[str] = []

    class ImmediateThread:
        def __init__(self, *, target, **_kwargs):
            self.target = target

        def start(self):
            self.target()

    launcher = FocusedPromptCopyLauncher(
        title_provider=lambda: "AI - Demo - codex",
        title_ready=titles.append,
        process_launcher=lambda argv, **kwargs: calls.append((list(argv), kwargs)),
        thread_factory=ImmediateThread,
    )

    launcher.launch()
    assert titles == ["AI - Demo - codex"]
    assert calls == []

    launcher.confirm("AI - Demo - codex")

    assert calls[0][0] == [
        "agent-command-center",
        "copy-window",
        "--title",
        "AI - Demo - codex",
    ]
