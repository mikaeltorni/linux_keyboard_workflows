"""Public keyboard dispatch for code questions."""

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from evdev import ecodes as keys

from src.hotkey import focus_probe
from src.code_review.models import ReviewWorkspace
from src.hotkey.focus_probe import FocusedKittyWindow
from tests.test_event_router_notes import _event, _router_with_chars


@pytest.mark.parametrize("origin", ["focus", "hover", "super", "review"])
def test_question(tmp_path, monkeypatch, origin):
    """Pin the question to the initiating window even after hover clears.
    Parameters: tmp_path - isolated store, monkeypatch - worker substitutions, origin - entry context.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=} {origin=}")
    router, _ = _router_with_chars(tmp_path, {keys.KEY_A: "a", keys.KEY_B: "b"})
    window = FocusedKittyWindow(42, 101, "Same title")
    monkeypatch.setattr(focus_probe, "active_kitty", window)
    workspace = ReviewWorkspace(tmp_path, "master", (), ())
    router._review = SimpleNamespace(active=origin == "review", workspace=workspace, file_index=0)
    target = {"session_id": "id", "tmux_name": "acc-right", "worktree": str(tmp_path),
              "title": "Same title", "kind": "codex"}
    if origin in ("hover", "super"):
        router.set_acc_hover_target(target)
    if origin == "super":
        assert router.route(_event(keys.KEY_LEFTMETA, 1))[0]
    visible, sent, unblock = threading.Event(), threading.Event(), threading.Event()
    overlay = MagicMock()
    overlay.present_corner_toast.side_effect = lambda *a, **kw: (visible.set(), unblock.wait(2))
    monkeypatch.setattr("src.hotkey.code_question.build_overlay_controller", lambda: overlay)
    submit = MagicMock(side_effect=lambda *a: sent.set())
    monkeypatch.setattr("src.hotkey.code_question.submit", submit)
    assert not router.route(_event(keys.KEY_F1, 1))[0]
    assert visible.wait(1)
    router.set_acc_hover_target({})
    if origin == "super":
        assert router.route(_event(keys.KEY_LEFTMETA, 0))[0]
    for code in (keys.KEY_ENTER, keys.KEY_A, keys.KEY_B, keys.KEY_BACKSPACE, keys.KEY_ENTER):
        assert not router.route(_event(code, 1))[0]
        assert not router.route(_event(code, 0))[0]
    assert not sent.is_set()
    unblock.set()
    assert sent.wait(1)
    question, source, _ = submit.call_args.args
    assert question == "a"
    if origin == "review":
        assert source.workspace == workspace
    elif origin == "focus":
        assert source.window == window
    else:
        assert source.target == target
    router.reset_after_input_loss(reason="test finished")
    print(None)


def test_cancel_and_passthrough(tmp_path, monkeypatch):
    """Preserve normal F1 and stop capturing immediately on cancel or device loss.
    Parameters: tmp_path - isolated store, monkeypatch - focus and renderer doubles.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    router, _ = _router_with_chars(tmp_path, {keys.KEY_A: "a"})
    monkeypatch.setattr(focus_probe, "active_kitty", None)
    monkeypatch.setattr("src.hotkey.code_question.build_overlay_controller", MagicMock())
    assert router.route(_event(keys.KEY_F1, 1))[0]
    assert router.route(_event(keys.KEY_F1, 0))[0]
    monkeypatch.setattr(focus_probe, "active_kitty", FocusedKittyWindow(42, 101, "console"))
    for modifier in (keys.KEY_LEFTCTRL, keys.KEY_LEFTALT, keys.KEY_LEFTSHIFT):
        router.route(_event(modifier, 1))
        assert router.route(_event(keys.KEY_F1, 1))[0]
        router.route(_event(keys.KEY_F1, 0))
        router.route(_event(modifier, 0))
    for reset in (True, False):
        assert not router.route(_event(keys.KEY_F1, 1))[0]
        assert not router.route(_event(keys.KEY_A, 1))[0]
        assert not router.route(_event(keys.KEY_A, 0))[0]
        assert not router.route(_event(keys.KEY_F1, 0))[0]
        if reset:
            router.reset_after_input_loss(reason="test")
        else:
            assert not router.route(_event(keys.KEY_ESC, 1))[0]
        assert router.route(_event(keys.KEY_A, 1))[0]
        assert router.route(_event(keys.KEY_A, 0))[0]
    print(None)


@pytest.mark.parametrize("decision", ["open", "dismiss", "missing", "cancel", "failed"])
def test_global_result(tmp_path, monkeypatch, decision):
    """Offer exactly one global action without taking normal input while waiting.
    Parameters: tmp_path - disposable store, monkeypatch - external service doubles, decision - outcome.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=} {decision=}")
    from src.code_review.location import Location

    router, _ = _router_with_chars(tmp_path, {keys.KEY_A: "a"})
    monkeypatch.setattr(focus_probe, "active_kitty", FocusedKittyWindow(42, 101, "console"))
    overlay = MagicMock()
    monkeypatch.setattr("src.hotkey.code_question.build_overlay_controller", lambda: overlay)
    shown, closed = threading.Event(), threading.Event()
    entered, finish = threading.Event(), threading.Event()
    overlay.shutdown.side_effect = closed.set
    overlay.update.side_effect = lambda text: shown.set() if "Right Alt+Esc" in text and (
        "card.css" in text or "No matching" in text or "unavailable" in text) else None
    hit = Location(tmp_path, "ui/card.css", 3, "justify-content: center;")
    launch = MagicMock()
    monkeypatch.setattr("src.code_review.location.open_location", launch)

    def locate(question, source, **kwargs):
        """Hold the network operation until ordinary input has been checked.
        Parameters: question - synthetic query, source - pinned identity, kwargs - worker callbacks.
        Returns: synthetic location or missing result.
        """
        print(f"{question=} {source=} {kwargs=}")
        entered.set()
        assert finish.wait(3)
        if decision == "failed":
            raise RuntimeError("OpenRouter unavailable (no_key)")
        result = None if decision == "missing" else hit
        print(result)
        return result

    monkeypatch.setattr("src.code_review.search.locate", locate)
    for code in (keys.KEY_F1, keys.KEY_A, keys.KEY_ENTER):
        assert not router.route(_event(code, 1))[0]
        assert not router.route(_event(code, 0))[0]
    assert entered.wait(1)
    monkeypatch.setattr(focus_probe, "active_kitty", None)
    for value in (1, 0):
        assert router.route(_event(keys.KEY_B, value))[0]
    if decision != "cancel":
        finish.set()
        assert shown.wait(1)
        assert overlay.present_corner_toast.call_args.kwargs["corner"] == "bottom-right"
        if decision in ("open", "dismiss"):
            assert "Right Alt+Enter" in overlay.update.call_args.args[0]
    assert router.route(_event(keys.KEY_RIGHTALT, 1))[0]
    key = keys.KEY_ENTER if decision == "open" else keys.KEY_ESC
    for value in (1, 2, 0):
        assert not router.route(_event(key, value))[0]
    assert router.route(_event(keys.KEY_RIGHTALT, 0))[0]
    assert closed.wait(1)
    finish.set()
    if decision == "open":
        launch.assert_called_once_with(hit, None)
    else:
        launch.assert_not_called()
    assert router.route(_event(keys.KEY_RIGHTALT, 1))[0]
    assert router.route(_event(key, 1))[0]
    print(None)


def test_review_to_editor(tmp_path, monkeypatch):
    """Run F1 through Git, the HTTP boundary, confirmation and review suspension.
    Parameters: tmp_path - isolated review, monkeypatch - HTTP and overlay doubles.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    import json
    import subprocess
    from tests.test_code_review_controller import _controller

    root = tmp_path / "checkout"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    file = root / "card.css"
    file.write_text("body {\n  display: flex;\n}\n")
    controller, _, state, _, calls, _ = _controller(root)
    controller.open()
    router, _ = _router_with_chars(tmp_path, {keys.KEY_A: "a"})
    router._review = controller
    ready, closed = threading.Event(), threading.Event()
    overlay = MagicMock()
    overlay.update.side_effect = lambda text: ready.set() if "Right Alt+Enter" in text else None
    overlay.shutdown.side_effect = closed.set
    monkeypatch.setattr("src.hotkey.code_question.build_overlay_controller", lambda: overlay)
    network = MagicMock()
    monkeypatch.setenv("OPENROUTER_API_KEY", "synthetic")
    monkeypatch.setattr("src.openrouter_client.request.urlopen", network)
    answer = json.dumps({"path": "card.css", "line": 2, "quote": "display: flex;"})
    network.return_value.__enter__.return_value.read.return_value = json.dumps(
        {"choices": [{"message": {"content": answer}}]}).encode()
    for code in (keys.KEY_F1, keys.KEY_A, keys.KEY_ENTER):
        for value in (1, 0):
            assert not router.route(_event(code, value))[0]
    assert ready.wait(2)
    assert not calls and controller.active
    router.route(_event(keys.KEY_RIGHTALT, 1))
    assert not router.route(_event(keys.KEY_ENTER, 1))[0]
    assert closed.wait(2)
    assert calls == [(file, 2)] and not controller.active
    assert state.saved[-1].file_path == "src/a.py"
    print(None)


def test_render_search_steps(tmp_path, monkeypatch):
    """Exercise all three progress cards via the console shortcut and an isolated checkout.
    Parameters: tmp_path - disposable store, monkeypatch - network and renderer doubles.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    import subprocess
    from src.openrouter_client import TextResult

    project = tmp_path / "demo"
    project.mkdir()
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    (project / "app.py").write_text("print(2)\n")
    router, _ = _router_with_chars(tmp_path, {keys.KEY_A: "a"})
    router.set_acc_hover_target({"worktree": str(project)})
    overlay = MagicMock()
    notice = threading.Event()
    overlay.update.side_effect = lambda text: notice.set() if "No matching" in text else None
    monkeypatch.setattr("src.hotkey.code_question.build_overlay_controller", lambda: overlay)
    monkeypatch.setattr("src.openrouter_client.OpenRouterClient.generate_text",
                        lambda *a, **kw: TextResult("ok", '{"missing":true}'))
    for code in (keys.KEY_F1, keys.KEY_A, keys.KEY_ENTER):
        assert not router.route(_event(code, 1))[0]
        assert not router.route(_event(code, 0))[0]
    assert notice.wait(2)
    texts = [call.args[0] for call in overlay.update.call_args_list]
    for index, title in enumerate(("Changed code", "Agent search", "Full repository"), 1):
        assert any(f"{index}/3" in text and title in text and "█" in text
                   and "Right Alt+Esc" in text for text in texts), title
    router.reset_after_input_loss(reason="test finished")
    print(None)
