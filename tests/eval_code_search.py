"""Opt-in real OpenRouter evaluation using only synthetic source."""

import json
import re
from pathlib import Path
import tempfile

from src.code_review.location import Location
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


def test_real_locator(checkout):
    """Require the independently identified CSS declaration.
    Parameters: checkout - isolated synthetic repository.
    Returns: None.
    """
    print(f"{checkout=}")
    client = EvidenceClient(logger=False)
    directory = Path("tmp")
    directory.mkdir(exist_ok=True)
    client.directory = Path(tempfile.mkdtemp(prefix="locator-", dir=directory))
    print(f"evidence={client.directory}")
    expected = Location(checkout, "ui/card.css", 3, "justify-content: center;")
    wrong = Location(checkout, "ui/card.css", 2, "display: flex;")
    question = "Which declaration now centers the card contents along the main axis?"
    result = locate(question, Source(target={"worktree": str(checkout)}), client=client)
    decisions = [candidate is not None and (candidate.root, candidate.path, candidate.line)
                 == (expected.root, expected.path, expected.line) for candidate in (result, wrong, None)]
    (client.directory / "decision.json").write_text(json.dumps({
        "actual": repr(result), "reference": repr(expected), "decisions": decisions,
    }))
    assert decisions == [True, False, False]
    print(None)
