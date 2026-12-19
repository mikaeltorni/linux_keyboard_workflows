"""Opt-in real OpenRouter evaluation using only synthetic source."""

import json
import re
from pathlib import Path
import tempfile

import pytest

from src.code_review.search import locate
from src.hotkey.code_question import Source
from src.openrouter_client import OpenRouterClient
from tests.test_code_search import checkout


class EvidenceClient(OpenRouterClient):
    """Keep the supplied synthetic request and model result outside Git."""

    def generate_text(self, **kwargs):
        """Record one actual API call without HTTP headers.
        Parameters: self - evidence client, kwargs - submitted prompts and settings.
        Returns: actual OpenRouter result.
        """
        print(f"self={object.__repr__(self)} kwargs=<synthetic request>")
        call = Path(tempfile.mkdtemp(dir=self.directory))
        (call / "request.json").write_text(json.dumps(kwargs))
        reply = super().generate_text(**kwargs)
        if reply.status != "ok":
            print("transport", re.sub(r"[a-zA-Z0-9_-]{20,}", "<redacted>", reply.detail))
            (call / "transport.txt").write_text(reply.detail.partition(":")[0])
        (call / "reply.json").write_text(json.dumps({"text": reply.text, "status": reply.status,
                                                    "exit": int(reply.status != "ok")}))
        print(f"status={reply.status} length={len(reply.text)}")
        return reply


@pytest.mark.parametrize("question,reference,wrong,required", [
    ("Which declaration now centers the card contents along the main axis?",
     ("ui/card.css", 3), ("ui/card.css", 2), "changes"),
    ("Inside save_report, where is archive_report invoked?",
     ("routes.py", 2), ("routes.py", 1), "lookup"),
    ("Where is the lunar_eclipse() function defined?", None, ("routes.py", 1), "repository"),
])
def test_real_locator(checkout, question, reference, wrong, required):
    """Judge synthetic locations by checkout, path and line including absent symbols.
    Parameters: checkout - synthetic repo, question - query, reference - independent target,
        wrong - negative control, required - phase expected to run.
    Returns: None.
    """
    print(f"{checkout=} {question=} {reference=} {wrong=} {required=}")
    client = EvidenceClient(logger=False)
    directory = Path("tmp")
    directory.mkdir(exist_ok=True)
    client.directory = Path(tempfile.mkdtemp(prefix="locator-", dir=directory))
    print(f"evidence={client.directory}")
    result = locate(question, Source(target={"worktree": str(checkout)}), client=client)
    actual = (result.path, result.line) if result else None
    phases = [json.loads(json.loads(path.read_text())["user_prompt"])["phase"]
              for path in client.directory.glob("*/request.json")]
    decisions = [candidate == reference for candidate in (actual, wrong, reference)]
    (client.directory / "decision.json").write_text(json.dumps({
        "actual": actual, "reference": reference, "decisions": decisions, "phases": phases,
    }))
    assert result is None or result.root == checkout
    assert decisions == [True, False, True]
    assert required in phases
    print(None)
