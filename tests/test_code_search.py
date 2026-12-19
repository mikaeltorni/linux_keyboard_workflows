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


@pytest.mark.parametrize("route", ["read", "find", "full", "absent", "repeat"])
def test_escalation(checkout, route):
    """Follow model-selected evidence, reject arbitrary reads and stop after one full scan.
    Parameters: checkout - disposable tree, route - requested lookup strategy.
    Returns: None.
    """
    print(f"{checkout=} {route=}")
    requests = []
    answer = {"path": "routes.py", "line": 2, "quote": "archive_report()"}
    lookup = {"read": ["routes.py"]} if route == "read" else {"find": "archive_report"}

    def respond(**kwargs):
        """Respond based on the actual source supplied.
        Parameters: kwargs - synthetic request.
        Returns: mock text reply.
        """
        print("kwargs=<synthetic>")
        data = json.loads(kwargs["user_prompt"])
        requests.append(data)
        reply = {"missing": True}
        if data.get("phase") == "lookup":
            assert "routes.py" in data["files"]
            reply = lookup if route != "full" else {"read": [".env", "../outside", "ui/leak.py"]}
            if route in ("read", "find") and "archive_report()" in data["source"].get("routes.py", ""):
                reply = answer
        elif data.get("phase") == "repository" and route == "full":
            reply = answer
        result = TextResult("ok", json.dumps(reply))
        print(result)
        return result

    client = MagicMock()
    client.generate_text.side_effect = respond
    result = locate("where is report archived?", Source(target={"worktree": str(checkout)}), client=client)
    assert result == (None if route in ("repeat", "absent") else Location(checkout, "routes.py", 2, "archive_report()"))
    assert requests[0]["phase"] == "changes"
    assert requests[1]["phase"] == "lookup"
    assert "FORBIDDEN" not in str(requests)
    if route in ("read", "find"):
        assert [r["phase"] for r in requests] == ["changes", "lookup", "lookup"]
    else:
        assert 3 <= len(requests) <= 5
        assert requests[-1]["phase"] == "repository"
        assert set(requests[-1]["source"]) == {".gitignore", "routes.py", "ui/card.css", "ui/index.html", "ui/new.js"}
        assert requests[-1]["source"]["routes.py"].endswith("2:    archive_report()")
    print(None)


def test_full_scan_covers_late_lines_once(checkout, monkeypatch):
    """Cover all text across requests without restarting after a miss.
    Parameters: checkout - disposable tree, monkeypatch - small chunk budget.
    Returns: None.
    """
    print(f"{checkout=} {monkeypatch=}")
    monkeypatch.setattr("src.code_review.source_context.BATCH_SIZE", 300)
    (checkout / "long.py").write_text("".join(f"row_{i} = {i}\n" for i in range(100)))
    client = MagicMock()
    client.generate_text.return_value = TextResult("ok", '{"missing":true}')
    assert locate("where?", Source(target={"worktree": str(checkout)}), client=client) is None
    data = [json.loads(call.kwargs["user_prompt"]) for call in client.generate_text.call_args_list]
    pages = [d["source"] for d in data if d["phase"] == "repository"]
    assert len(pages) > 1
    assert [line for page in pages for line in page.get("long.py", "").splitlines()] == [
        f"{i+1}:row_{i} = {i}" for i in range(100)]
    print(None)


def test_step_progress(checkout, monkeypatch):
    """Emit real work in order, with bounded progress for each stage.
    Parameters: checkout - disposable tree, monkeypatch - force multiple file batches.
    Returns: None.
    """
    print(f"{checkout=} {monkeypatch=}")
    monkeypatch.setattr("src.code_review.source_context.BATCH_SIZE", 100)
    frames = []
    client = MagicMock()
    client.generate_text.side_effect = lambda **kw: TextResult(
        "ok", '{"find":"report"}' if json.loads(kw["user_prompt"])["phase"] == "lookup"
        else '{"missing":true}')
    assert locate("where?", Source(target={"worktree": str(checkout)}), client=client,
                  progress=lambda *frame: frames.append(frame)) is None
    assert list(dict.fromkeys(frame[0] for frame in frames)) == [1, 2, 3]
    for phase in (1, 2, 3):
        fractions = [done / total for stage, done, total, _ in frames if stage == phase]
        assert fractions == sorted(fractions) and fractions[0] == 0 and fractions[-1] == 1
        assert any(0 < portion < 1 for portion in fractions)
    assert sum("batch" in detail for stage, _, _, detail in frames if stage == 3) > 1
    print(None)
