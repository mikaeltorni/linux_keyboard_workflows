"""Public locator behaviors against isolated Git checkouts."""

import json
import subprocess
from unittest.mock import MagicMock

import pytest

from src.code_review.location import Location
from src.code_review.models import ReviewWorkspace
from src.code_review.search import locate
from src.hotkey.code_question import Source
from src.hotkey.focus_probe import FocusedKittyWindow
from src.openrouter_client import TextResult


@pytest.fixture
def checkout(tmp_path):
    """Make a changed UI, a sibling, and unrelated source.
    Parameters: tmp_path - disposable Git root.
    Returns: root path.
    """
    print(f"{tmp_path=}")
    git = lambda *args: subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)
    git("init", "-q")
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "card.css").write_text(".card {\n  display: block;\n}\n")
    (ui / "index.html").write_text('<div class="card">Example</div>\n')
    (tmp_path / "routes.py").write_text("def save_report():\n    archive_report()\n")
    (tmp_path / ".gitignore").write_text("ignored.py\n")
    git("add", ".")
    git("-c", "user.email=test@example.com", "-c", "user.name=Test", "commit", "-qm", "base")
    (ui / "card.css").write_text(".card {\n  display: flex;\n  justify-content: center;\n}\n")
    git("add", "ui/card.css")
    (ui / "card.css").write_text((ui / "card.css").read_text() + "/* edited */\n")
    (ui / "new.js").write_text("export const padding = 3;\n")
    for path in (".env", "ignored.py", "notes.json", "credentials.json", "private.key"):
        (tmp_path / path).write_text("FORBIDDEN")
    (ui / "binary.png").write_bytes(b"\x00FORBIDDEN")
    (ui / "leak.py").symlink_to(tmp_path / ".env")
    print(tmp_path)
    return tmp_path


@pytest.mark.parametrize("origin", ["focus", "hover", "review"])
def test_changed_context(checkout, origin, monkeypatch):
    """Use the precise edited tree and verify the cited line before returning.
    Parameters: checkout - staged and dirty tree, origin - source, monkeypatch - local clients.
    Returns: None.
    """
    print(f"{checkout=} {origin=} {monkeypatch=}")
    monkeypatch.setenv("OPENROUTER_CODEX_MODEL", "test/selected")
    row = {"tmux_name": "acc-vibe-right", "review_worktrees": [str(checkout)]}
    monkeypatch.setattr("src.hotkey.code_target.read_published_snapshot",
                        lambda: {"entries": [dict(row, tmux_name="acc-wrong", review_worktrees=["/wrong"]), row]})
    attached = MagicMock(return_value="acc-vibe-right")
    monkeypatch.setattr("src.hotkey.code_target.tmux_name_for_kitty_pid", attached)
    sources = {"review": Source(workspace=ReviewWorkspace(checkout, "main", (), ())),
               "hover": Source(target={"tmux_name": "acc-vibe-right", "worktree": "/wrong"}),
               "focus": Source(window=FocusedKittyWindow(42, 101, "same title"))}
    client = MagicMock()
    client.generate_text.return_value = TextResult("ok", json.dumps({
        "path": "ui/card.css", "line": 3, "quote": "justify-content: center;",
    }))
    result = locate("where is the card centered?", sources[origin], client=client)
    assert result == Location(checkout, "ui/card.css", 3, "justify-content: center;")
    if origin == "focus":
        attached.assert_called_once_with(101, 42, prefix="acc-")
    else:
        attached.assert_not_called()
    client.generate_text.assert_called_once()
    request = client.generate_text.call_args.kwargs
    assert request["model"] == "test/selected"
    data = json.loads(request["user_prompt"])
    assert data["question"] == "where is the card centered?"
    for expected in ("-  display: block;", "+  display: flex;", "/* edited */", "ui/index.html",
                     "ui/new.js", "export const padding", "3:  justify-content: center;"):
        assert expected in str(data), expected
    assert "FORBIDDEN" not in str(data)
    assert "archive_report" not in str(data)
    print(None)


@pytest.mark.parametrize("reply", ["bad", "[]", '{"missing":true}',
    '{"path":"../other","line":2,"quote":"bad"}',
    '{"path":"ui/card.css","line":2,"quote":"wrong"}',
    '{"path":"ui/card.css","line":"2","quote":"display: flex;"}'])
def test_unwitnessed_answer(checkout, reply):
    """Never use a fabricated location or malformed reply.
    Parameters: checkout - temporary project, reply - synthetic model output.
    Returns: None.
    """
    print(f"{checkout=} {reply=}")
    client = MagicMock()
    client.generate_text.return_value = TextResult("ok", reply)
    assert locate("where?", Source(target={"worktree": str(checkout)}), client=client) is None
    print(None)


def test_locator_transport(checkout, monkeypatch):
    """Send only synthetic context, use native model reasoning and preserve other clients.
    Parameters: checkout - disposable tree, monkeypatch - mock network and private configuration.
    Returns: None.
    """
    print(f"{checkout=} {monkeypatch=}")
    from src.openrouter_client import OpenRouterClient

    monkeypatch.setenv("OPENROUTER_CODEX_MODEL", "stealth/ox-alpha")
    monkeypatch.setenv("OPENROUTER_API_KEY", "unit-test-value")
    network = MagicMock()
    monkeypatch.setattr("src.openrouter_client.request.urlopen", network)
    answer = json.dumps({"path": "ui/card.css", "line": 2, "quote": "display: flex;"})
    network.return_value.__enter__.return_value.read.return_value = json.dumps(
        {"choices": [{"message": {"content": answer}}]}).encode()
    assert locate("where is flex?", Source(target={"worktree": str(checkout)})).line == 2
    request = network.call_args.args[0]
    assert request.get_header("Authorization") == "Bearer unit-test-value"
    data = json.loads(request.data)
    assert data["model"] == "z-ai/glm-5.3-flash"
    assert "reasoning" not in data and "unit-test-value" not in str(data)
    OpenRouterClient(logger=False).generate_text(system_prompt="x", user_prompt="y", max_tokens=50)
    assert json.loads(network.call_args.args[0].data)["reasoning"] == {"enabled": False}
    print(None)
