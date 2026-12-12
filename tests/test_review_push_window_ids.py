"""Tests for labeling Background jobs rows with permanent CLI window ids."""

import json

from src.notes import default_review_queue as drq
from src.notes.default_branch_review import DefaultBranch
from src.notes.default_review_queue import (
    cli_window_display_ids,
    review_push_job,
    window_owner_label,
)


def _ledger_dir(tmp_path, windows):
    state = tmp_path / "state"
    state.mkdir()
    (state / "cli_window_ids.json").write_text(json.dumps({"windows": windows}), encoding="utf-8")
    return state


def test_cli_window_display_ids_reads_ledger(tmp_path):
    state = _ledger_dir(tmp_path, [
        {"note_id": "note-1", "instance_id": "acc-codex-abc", "display_id": 390},
        {"note_id": "note-2", "instance_id": "note-2", "display_id": 0},
        {"note_id": "note-3", "instance_id": "note-3", "display_id": -5},
        "garbage",
    ])
    assert cli_window_display_ids(state) == {"note-1": 390, "acc-codex-abc": 390}
    assert cli_window_display_ids(tmp_path / "missing") == {}


def test_window_owner_label_prefers_window_id_then_tmux_name():
    ids = {"note-1": 390, "acc-codex-abc": 391}
    row = {"tmux_name": "acc-codex-abc", "note_id": "note-1", "key": "k"}
    assert window_owner_label(row, ids) == "390"
    assert window_owner_label({"tmux_name": "acc-codex-abc"}, ids) == "391"
    assert window_owner_label({"tmux_name": "acc-codex-zzz"}, ids) == "acc-codex-zzz"
    assert window_owner_label({"tmux_name": "acc-codex-abc"}, {}) == "acc-codex-abc"


def _fake_state(monkeypatch, tmp_path, blocker="/repo-wt"):
    default = DefaultBranch(
        path="/repo", remote="origin", ref="refs/heads/main",
        tracking_ref="refs/remotes/origin/main", fingerprint="fp",
        published="published", head="head",
    )
    monkeypatch.setattr(drq, "_pending_review_state",
                        lambda primary, *, runner: (default, ("abc123def456",), ("def456abc789",)))
    monkeypatch.setattr(drq, "delivery_checkout",
                        lambda default, tip, *, runner: (blocker, "wt-branch"))
    return default


def _sessions():
    return [{"tmux_name": "acc-codex-49340a2b48", "note_id": "note-1",
             "codex_instance": "1", "review_worktrees": ["/repo-wt"]}]


def test_review_push_job_shows_window_id_in_waiting_on(monkeypatch, tmp_path):
    _fake_state(monkeypatch, tmp_path)
    state = _ledger_dir(tmp_path, [
        {"note_id": "note-1", "instance_id": "note-1", "display_id": 390},
    ])
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(state))
    job = review_push_job("/repo", _sessions(), runner=lambda *a, **k: "")
    assert job is not None
    assert job.message == "Waiting on 390 (CX1)"


def test_review_push_job_falls_back_to_tmux_name_without_ledger(monkeypatch, tmp_path):
    _fake_state(monkeypatch, tmp_path)
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path / "empty-state"))
    job = review_push_job("/repo", _sessions(), runner=lambda *a, **k: "")
    assert job is not None
    assert job.message == "Waiting on acc-codex-49340a2b48 (CX1)"
