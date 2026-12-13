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


def test_review_push_job_hides_tmux_name_without_ledger(monkeypatch, tmp_path):
    """Verify the panel message when a permanent window number is unavailable.
    Parameters: monkeypatch - isolated data sources, tmp_path - temporary tracker state.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch} tmp_path={tmp_path}")
    _fake_state(monkeypatch, tmp_path)
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path / "empty-state"))
    job = review_push_job("/repo", _sessions(), runner=lambda *a, **k: "")
    assert job is not None
    assert job.message == "Waiting for review"
    print(None)


def _write_model_status(state, agents):
    (state / "model_status_bar.json").write_text(json.dumps({"providers": [
        {"kind": "vibe", "agents": agents},
    ]}), encoding="utf-8")


def _write_sqlite_ledger(state, rows):
    import sqlite3

    connection = sqlite3.connect(state / "cli_window_id_ledger.sqlite3")
    connection.execute(
        "CREATE TABLE ids (instance_id TEXT PRIMARY KEY, display_id INTEGER NOT NULL)"
    )
    connection.executemany("INSERT INTO ids VALUES (?, ?)", rows)
    connection.commit()
    connection.close()


def test_cli_window_display_ids_merges_sqlite_ledger(tmp_path):
    state = _ledger_dir(tmp_path, [
        {"note_id": "note-live", "instance_id": "note-live", "display_id": 390},
    ])
    _write_sqlite_ledger(state, [("note-dead", 12), ("note-live", 999), ("bad", -1)])
    ids = cli_window_display_ids(state)
    assert ids["note-live"] == 390  # live JSON wins over the ledger
    assert ids["note-dead"] == 12
    assert "bad" not in ids


def test_model_status_worktree_owners(tmp_path):
    from src.notes.default_review_queue import model_status_worktree_owners

    state = tmp_path / "state"
    state.mkdir()
    _write_model_status(state, [
        {"tmux_name": "acc-vibe-59bd218f7d6d", "note_id": "note-391",
         "worktrees": ["/wt/a", "/wt/b"]},
        {"tmux_name": "acc-codex-111", "note_id": "", "worktrees": ["/wt/a"]},
        {"note_id": "note-orphan", "worktrees": ["/wt/c"]},
        "garbage",
    ])
    owners = model_status_worktree_owners(state)
    assert owners["/wt/a"] == (("acc-vibe-59bd218f7d6d", "note-391"), ("acc-codex-111", ""))
    assert owners["/wt/b"] == (("acc-vibe-59bd218f7d6d", "note-391"),)
    assert owners["/wt/c"] == (("", "note-orphan"),)
    assert model_status_worktree_owners(tmp_path / "missing") == {}


def test_review_push_job_resolves_blocker_via_model_status_worktrees(monkeypatch, tmp_path):
    _fake_state(monkeypatch, tmp_path, blocker="/wt/acc-fix-cx-weekly")
    state = _ledger_dir(tmp_path, [])
    _write_sqlite_ledger(state, [("note-391", 391)])
    _write_model_status(state, [
        {"tmux_name": "acc-vibe-59bd218f7d6d", "note_id": "note-391",
         "worktrees": ["/wt/acc-fix-cx-weekly"]},
    ])
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(state))
    monkeypatch.setattr(drq, "live_title_worktree_sessions", lambda lister=None: {})
    job = review_push_job("/repo", (), runner=lambda *a, **k: "")
    assert job is not None
    assert job.message == "Waiting on 391"


def test_review_push_job_resolves_live_checkout_blocker_via_worktree_path(monkeypatch, tmp_path):
    default = _fake_state(monkeypatch, tmp_path, blocker="/repo")  # delivery_checkout fell back to primary
    state = _ledger_dir(tmp_path, [
        {"note_id": "note-388", "instance_id": "acc-antigravity-19b95d256fc8", "display_id": 388},
    ])
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(state))
    monkeypatch.setattr(drq, "live_title_worktree_sessions", lambda lister=None: {})
    monkeypatch.setattr(drq, "model_status_worktree_owners", lambda state_dir=None: {})
    sessions = [{"tmux_name": "acc-antigravity-19b95d256fc8", "note_id": "note-388",
                 "worktree_path": "/repo", "review_worktrees": []}]
    job = review_push_job("/repo", sessions, runner=lambda *a, **k: "")
    assert job is not None
    assert job.message == "Waiting on 388"


def test_review_push_job_hides_hex_fallback_when_no_owner(monkeypatch, tmp_path):
    """Verify the panel message when a permanent window number is unavailable.
    Parameters: monkeypatch - isolated data sources, tmp_path - temporary tracker state.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch} tmp_path={tmp_path}")
    _fake_state(monkeypatch, tmp_path, blocker="/wt/unknown")
    state = _ledger_dir(tmp_path, [])
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(state))
    monkeypatch.setattr(drq, "live_title_worktree_sessions", lambda lister=None: {})
    monkeypatch.setattr(drq, "model_status_worktree_owners", lambda state_dir=None: {})
    monkeypatch.setattr(drq, "notes_worktree_owners", lambda notes_path=None: {})
    monkeypatch.setattr(drq, "workflow_worktree_owners", lambda state_dir=None: {})
    job = review_push_job("/repo", (), runner=lambda *a, **k: "")
    assert job is not None
    assert job.label == "repo"
    assert job.message == "Waiting for review"
    print(None)


def _write_notes(tmp_path, entries):
    notes = tmp_path / "notes.json"
    notes.write_text(json.dumps({"in_progress_notes": entries}), encoding="utf-8")
    return notes


def test_notes_worktree_owners_maps_titles_to_note_ids(tmp_path):
    notes = _write_notes(tmp_path, [
        {"id": "note-391", "agent_task": "CLI window ID display - proj_fix-thing"},
        {"id": "note-9", "agent_task": "no worktree task"},
        {"id": "note-385", "agent_task": "Docs - proj_docs-other"},
        "garbage",
    ])
    owners = drq.notes_worktree_owners(notes)
    assert owners == {"proj_fix-thing": ("note-391",), "proj_docs-other": ("note-385",)}
    assert drq.notes_worktree_owners(tmp_path / "missing.json") == {}


def test_workflow_worktree_owners_maps_plans_to_identities(tmp_path):
    state = tmp_path / "state"
    workflow = state / "workflow"
    workflow.mkdir(parents=True)
    (workflow / "sess1.md").write_text(
        "# Workflow\n\n## Edited worktrees\n- /home/mk/projects/.worktrees/proj/proj_fix-a\n",
        encoding="utf-8",
    )
    (workflow / "sess2.123.previous.md").write_text(
        "## Edited worktrees\n- /x/proj_fix-b\n- not-a-path\n", encoding="utf-8"
    )
    (state / "sessions").mkdir()
    (state / "sessions" / "registry.json").write_text(json.dumps({"sessions": {
        "sess1": {"tmux_name": "acc-vibe-aaaa", "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-391"}},
        "sess2": {"tmux_name": "acc-codex-bbbb", "launch_env": {}},
    }}), encoding="utf-8")
    owners = drq.workflow_worktree_owners(state)
    assert owners["proj_fix-a"] == (("acc-vibe-aaaa", "note-391"),)
    assert owners["proj_fix-b"] == (("acc-codex-bbbb", ""),)
    assert drq.workflow_worktree_owners(tmp_path / "missing") == {}


def test_review_push_job_resolves_blocker_via_note_title(monkeypatch, tmp_path):
    _fake_state(monkeypatch, tmp_path, blocker="/wt/proj_fix-thing")
    state = _ledger_dir(tmp_path, [])
    _write_sqlite_ledger(state, [("note-391", 391)])
    notes = _write_notes(tmp_path, [
        {"id": "note-391", "agent_task": "CLI window ID display - proj_fix-thing"},
    ])
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(state))
    monkeypatch.setattr(drq, "live_title_worktree_sessions", lambda lister=None: {})
    monkeypatch.setattr(drq, "model_status_worktree_owners", lambda state_dir=None: {})
    monkeypatch.setattr(drq, "workflow_worktree_owners", lambda state_dir=None: {})
    monkeypatch.setattr(drq, "notes_worktree_owners", lambda notes_path=None: {"proj_fix-thing": ("note-391",)})
    job = review_push_job("/repo", (), runner=lambda *a, **k: "")
    assert job is not None
    assert job.message == "Waiting on 391"


def test_review_push_job_resolves_blocker_via_workflow_plan(monkeypatch, tmp_path):
    _fake_state(monkeypatch, tmp_path, blocker="/wt/proj_fix-planned")
    state = _ledger_dir(tmp_path, [])
    _write_sqlite_ledger(state, [("note-333", 333)])
    workflow = state / "workflow"
    workflow.mkdir()
    (workflow / "sess9.md").write_text(
        "## Edited worktrees\n- /home/mk/projects/.worktrees/proj/proj_fix-planned\n",
        encoding="utf-8",
    )
    (state / "sessions").mkdir()
    (state / "sessions" / "registry.json").write_text(json.dumps({"sessions": {
        "sess9": {"tmux_name": "acc-codex-cccc", "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-333"}},
    }}), encoding="utf-8")
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(state))
    monkeypatch.setattr(drq, "live_title_worktree_sessions", lambda lister=None: {})
    monkeypatch.setattr(drq, "model_status_worktree_owners", lambda state_dir=None: {})
    monkeypatch.setattr(drq, "notes_worktree_owners", lambda notes_path=None: {})
    job = review_push_job("/repo", (), runner=lambda *a, **k: "")
    assert job is not None
    assert job.message == "Waiting on 333"


def test_push_panel_uses_cli_numbers_for_requests_and_blockers(monkeypatch, tmp_path):
    """Show each session once across merged requests and blocking reviews.
    Parameters: monkeypatch - isolated Git and owner inputs, tmp_path - temporary tracker state.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch} tmp_path={tmp_path}")
    from src.notes.job_queue import format_job_panel

    default = _fake_state(monkeypatch, tmp_path)
    requests = ("603ca297", "7a3b6633", "98460700")
    blockers = ("0cd008f5", "86190e10")
    monkeypatch.setattr(drq, "_pending_review_state", lambda primary, *, runner: (default, requests, blockers))
    monkeypatch.setattr(drq, "delivery_checkout", lambda default, tip, *, runner:
                        ("/repo-wt" if tip in blockers else "/repo-new", "branch"))
    state = _ledger_dir(tmp_path, [
        {"note_id": "note-1", "display_id": 402},
        {"note_id": "new", "display_id": 1000},
    ])
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(state))
    monkeypatch.setattr(drq, "live_title_worktree_sessions", lambda: {})
    monkeypatch.setattr(drq, "model_status_worktree_owners", lambda: {"/repo-new": (("", "new"),)})
    monkeypatch.setattr(drq, "notes_worktree_owners", lambda: {"repo-wt": ("note-1",)})
    monkeypatch.setattr(drq, "workflow_worktree_owners", lambda: {})
    job = review_push_job("/repo", _sessions(), runner=lambda *a, **k: "")
    assert format_job_panel([job]).splitlines()[-1] == "· Git push: repo · 1000  #1 in queue — Waiting on 402 (CX1)"
    assert job.review_requests == requests
    assert job.review_blockers == blockers
    print(None)


def test_push_panel_tracks_older_merges_of_advanced_branch(monkeypatch, tmp_path):
    """Recover the same owner after a docs merge moves the branch forward.
    Parameters: monkeypatch - replacement Git and owner sources, tmp_path - isolated tracker root.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch} tmp_path={tmp_path}")
    from src.notes.project_worktrees import WorktreeRecord

    default = _fake_state(monkeypatch, tmp_path, blocker="/repo")
    monkeypatch.setattr(drq, "_pending_review_state", lambda primary, *, runner:
                        (default, ("86190e10",), ("0cd008f5",)))
    state = _ledger_dir(tmp_path, [{"note_id": "closed", "display_id": 365}])
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(state))
    monkeypatch.setattr(drq, "live_title_worktree_sessions", lambda: {})
    monkeypatch.setattr(drq, "notes_worktree_owners", lambda: {})
    monkeypatch.setattr(drq, "workflow_worktree_owners", lambda: {"mt_stack_docs-live-iso-gnome": (("", "closed"),)})
    branch = "docs/mt_stack_live-iso-gnome"
    monkeypatch.setattr(drq, "list_worktree_records", lambda *a, **k:
                        [WorktreeRecord("/wt/mt_stack_docs-live-iso-gnome", branch)], raising=False)
    monkeypatch.setattr(drq, "_run_git", lambda *a, **k:
                        f"86190e10 a b\tMerge branch '{branch}'\n0cd008f5 c d\tMerge branch '{branch}'")
    job = review_push_job("/repo", ())
    assert job.label == "repo · 365"
    assert job.message == "Waiting on 365"
    print(None)
