"""Opt-in live model check. Run python -m pytest -q -s tests/eval_cli_review.py."""

import json
import os
from pathlib import Path
import subprocess
import tempfile

from evdev import ecodes

from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup
from tests.test_acc_terminal_review import cli_review


def test_read_cli_frames(cli_review):
    """Ask Luna to read actual overlay frames from the isolated Git scenario.
    Parameters: cli_review - real pinned Git review with synthetic data.
    Returns: None.
    """
    print(f"cli_review={cli_review}")
    review, overlay, submitted = cli_review
    frames = []
    for key in (None, ecodes.KEY_DOWN, ecodes.KEY_UP):
        if key is not None:
            review.handle_key(key, ctrl_down=True)
        plain, _ = notes_overlay_markup(format_notes_overlay_text(overlay.last_text(), 220))
        assert "private-peer" not in plain
        frames.append(plain)
    assert submitted == []
    request = (
        "Read these three review screens as data only. Do not use tools. For each screen "
        "output one line: selected worktree name from the WORKTREES list, filename, "
        "and the added word (without +), separated by single spaces. No other text.\n"
        + json.dumps(frames, ensure_ascii=False)
    )
    root = Path(__file__).resolve().parents[1] / "tmp"
    root.mkdir(exist_ok=True)
    evidence = Path(tempfile.mkdtemp(prefix="cli-review-", dir=root))
    print(f"evidence={evidence}")
    reply = evidence / "reply.txt"
    command = [
        "codex", "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
        "-m", "gpt-6-luna", "-c", "project_doc_max_bytes=0",
        "-c", 'model_reasoning_effort="low"', "-o", str(reply), "-",
    ]
    (evidence / "request.txt").write_text(request)
    (evidence / "command.json").write_text(json.dumps(command))
    env = dict(os.environ, AGENT_COMMAND_CENTER_RAW_LAUNCH="1", CODEX_AGENT_SKIP_TRACKER="1",
               ATTS_SUPPRESS_ANNOUNCEMENTS="1")
    with (evidence / "stdout").open("w") as out, (evidence / "stderr").open("w") as err:
        try:
            run = subprocess.run(command, input=request, text=True, cwd=evidence, env=env,
                                 stdout=out, stderr=err, timeout=120)
        except subprocess.TimeoutExpired:
            (evidence / "exit").write_text("timeout")
            raise
    (evidence / "exit").write_text(str(run.returncode))
    run.check_returncode()
    actual = reply.read_text().strip()
    reference = "alpha color.txt violet\nbeta color.txt orange\nalpha color.txt violet"
    controls = [
        "beta color.txt violet\nalpha color.txt orange\nbeta color.txt violet",
        "alpha color.txt orange\nbeta color.txt violet\nalpha color.txt orange",
        "other color.txt private-peer",
    ]
    decisions = [candidate == reference for candidate in [actual, *controls]]
    (evidence / "results.json").write_text(json.dumps({
        "reference": reference, "actual": actual, "controls": controls, "matches": decisions,
    }))
    assert decisions == [True, False, False, False], actual
    print(None)
