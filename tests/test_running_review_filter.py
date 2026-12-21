"""Regressions ensuring bottom-bar queued review never reviews running agents."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

from evdev import ecodes

from src.code_review.repository import GitReviewRepository
from src.hotkey.notes_mode_push import NotesPushMixin
from src.notes.default_branch_review import record_default_review
from src.notes.default_review_queue import (
    queued_review_candidates,
    request_review_push,
    review_push_job,
)
from src.notes.job_panel import JobPanel
from src.notes.job_queue import JobQueue
from src.notes.project_unpushed import build_session_review_candidates
from src.notes.review_reconciliation import reconcile_review_job
from src.notes.vibe_auto_push import VibeAutoPush
from tests.test_acc_terminal_review import _git
from tests.test_code_review_controller import _controller
from tests.test_default_branch_review import deliveries  # noqa: F401


def _write_snapshot(state_dir, entries, *, age_seconds: float = 0.0):
    """Write an isolated ACC agent_status_snapshot.json for tests.

    Parameters: state_dir - isolated tracker state root; entries - session rows;
        age_seconds - snapshot age in seconds relative to now.
    Returns: path to the written snapshot file.
    """
    print(f"state_dir={state_dir} entries_count={len(entries)} age_seconds={age_seconds}")
    state_dir.mkdir(parents=True, exist_ok=True)
    updated = datetime.now(timezone.utc) - timedelta(seconds=age_seconds)
    path = state_dir / "agent_status_snapshot.json"
    path.write_text(
        json.dumps({"updated_at": updated.isoformat(), "entries": list(entries)}),
        encoding="utf-8",
    )
    print(path)
    return path


def _session_row(
    tmux_name: str,
    note_id: str,
    phase: str,
    *,
    run_active: bool | None = None,
    worktree_path: str = "",
    review_worktrees: list[str] | None = None,
):
    """Build one ACC published snapshot entry for a simulated agent session.

    Parameters: tmux_name - ACC tmux session id; note_id - linked note id;
        phase - ACC lifecycle phase; run_active - explicit running flag override;
        worktree_path - active checkout path; review_worktrees - edited linked worktrees.
    Returns: snapshot entry dictionary matching ACC's published schema.
    """
    print(
        f"tmux_name={tmux_name} note_id={note_id} phase={phase} "
        f"run_active={run_active} worktree_path={worktree_path} "
        f"review_worktrees={review_worktrees}"
    )
    active = (phase == "RUNNING") if run_active is None else run_active
    row = {
        "tmux_name": tmux_name,
        "note_id": note_id,
        "phase": phase,
        "run_active": active,
        "worktree_path": worktree_path,
        "review_worktrees": list(review_worktrees) if review_worktrees is not None else [],
    }
    print(row)
    return row


def _harness(primary):
    """Build a NotesPushMixin and JobPanel wired to real Git in primary.

    Parameters: primary - isolated primary Git checkout.
    Returns: tuple of (notes controller, job panel, vibe scan service).
    """
    print(f"primary={primary}")
    panel = JobPanel(None, JobQueue())
    notes = NotesPushMixin()
    notes.review_controller = _controller(primary)[0]
    notes.review_controller.repository = GitReviewRepository()
    notes.job_coordinator = SimpleNamespace(panel=panel)
    notes.active = False
    notes._unpushed_push_thread_runner = lambda work: work()
    notes._unpushed_push_runner = subprocess.run
    notes._notify_unpushed_push = Mock()
    service = VibeAutoPush(SimpleNamespace(path=primary / "absent"), notes.job_coordinator)
    result = (notes, panel, service)
    print(result)
    return result


def _setup_two_worktree_state(
    monkeypatch,
    tmp_path,
    earlier,
    later,
    earlier_phase: str,
    later_phase: str,
):
    """Initialize isolated tracker state with two worktree sessions and window IDs.

    Parameters: monkeypatch - env isolation; tmp_path - scratch root;
        earlier - first worktree path; later - second worktree path;
        earlier_phase - ACC phase for earlier; later_phase - ACC phase for later.
    Returns: tracker state directory path.
    """
    print(
        f"monkeypatch={monkeypatch} tmp_path={tmp_path} earlier={earlier} "
        f"later={later} earlier_phase={earlier_phase} later_phase={later_phase}"
    )
    state_dir = tmp_path / "tracker-state"
    monkeypatch.setenv("ACC_TRACKER_STATE_DIR", str(state_dir))
    monkeypatch.setenv("KBW_NOTES_FILE", str(tmp_path / "absent-notes.json"))
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "cli_window_ids.json").write_text(
        json.dumps({"windows": [
            {"note_id": "note-earlier", "instance_id": "acc-codex-earlier", "display_id": 401},
            {"note_id": "note-later", "instance_id": "acc-codex-later", "display_id": 402},
        ]}),
        encoding="utf-8",
    )
    _write_snapshot(state_dir, [
        _session_row("acc-codex-earlier", "note-earlier", earlier_phase,
                     worktree_path=str(earlier), review_worktrees=[str(earlier)]),
        _session_row("acc-codex-later", "note-later", later_phase,
                     worktree_path=str(later), review_worktrees=[str(later)]),
    ])
    print(state_dir)
    return state_dir


def test_both_running_agents_excluded_from_bottom_bar(deliveries, monkeypatch, tmp_path):
    """Do not queue or open bottom-bar reviews when every delivery belongs to a running agent.

    Parameters: deliveries - isolated origin and two integrated worktrees;
        monkeypatch - env isolation; tmp_path - isolated tracker state.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch} tmp_path={tmp_path}")
    primary, remote, earlier, later, base, _first, _second = deliveries
    _setup_two_worktree_state(monkeypatch, tmp_path, earlier, later, "RUNNING", "RUNNING")
    notes, panel, service = _harness(primary)
    service.scan_reviews(False)
    assert str(primary) not in panel.review_push_jobs
    notes.open_queued_push_review()
    assert not notes.review_controller.active
    assert _git(remote, "rev-parse", "master") == base
    print(None)


def test_later_running_agent_excluded_until_done(deliveries, monkeypatch, tmp_path):
    """Review and push an earlier finished delivery while deferring a later running agent.

    Parameters: deliveries - isolated origin and two integrated worktrees;
        monkeypatch - env isolation; tmp_path - isolated tracker state.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch} tmp_path={tmp_path}")
    primary, remote, earlier, later, _base, first, second = deliveries
    state_dir = _setup_two_worktree_state(monkeypatch, tmp_path, earlier, later, "DONE", "RUNNING")
    notes, panel, service = _harness(primary)
    service.scan_reviews(False)
    reviewer = notes.review_controller
    assert panel.review_push_jobs[str(primary)].review_blockers == (first,)
    notes.open_queued_push_review()
    assert reviewer.active and reviewer._push_candidate.delivery_head == first
    reviewer.handle_key(ecodes.KEY_RIGHT)
    reviewer.handle_key(ecodes.KEY_P)
    assert not reviewer.active
    assert _git(remote, "rev-parse", "master") == first
    assert str(primary) not in panel.review_push_jobs

    # Once later finishes, second becomes discoverable and reviewable.
    _write_snapshot(state_dir, [
        _session_row("acc-codex-earlier", "note-earlier", "DONE",
                     worktree_path=str(earlier), review_worktrees=[str(earlier)]),
        _session_row("acc-codex-later", "note-later", "DONE",
                     worktree_path=str(later), review_worktrees=[str(later)]),
    ])
    service.scan_reviews(False)
    assert panel.review_push_jobs[str(primary)].review_blockers == (second,)
    notes.open_queued_push_review()
    assert reviewer.active and reviewer._push_candidate.delivery_head == second
    reviewer.handle_key(ecodes.KEY_RIGHT)
    reviewer.handle_key(ecodes.KEY_P)
    assert not reviewer.active
    assert _git(remote, "rev-parse", "master") == second
    print(None)


def test_earlier_running_agent_defers_blocker_without_pushing_ahead(deliveries, monkeypatch, tmp_path):
    """Review a later finished delivery while keeping an earlier running blocker closed until done.

    Parameters: deliveries - isolated origin and two integrated worktrees;
        monkeypatch - env isolation; tmp_path - isolated tracker state.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch} tmp_path={tmp_path}")
    primary, remote, earlier, later, base, first, second = deliveries
    state_dir = _setup_two_worktree_state(monkeypatch, tmp_path, earlier, later, "RUNNING", "DONE")
    notes, panel, service = _harness(primary)
    service.scan_reviews(False)
    reviewer = notes.review_controller
    assert panel.review_push_jobs[str(primary)].review_blockers == (second,)
    notes.open_queued_push_review()
    assert reviewer.active and reviewer._push_candidate.delivery_head == second
    reviewer.handle_key(ecodes.KEY_RIGHT)
    reviewer.handle_key(ecodes.KEY_P)
    assert not reviewer.active
    assert _git(remote, "rev-parse", "master") == base
    waiting_job = panel.review_push_jobs[str(primary)]
    assert waiting_job.review_requests == (second,)
    assert waiting_job.review_blockers == ()
    assert "running" in waiting_job.message.lower() and "401" in waiting_job.message

    # Clicking bottom bar again while earlier is still running must never open first.
    notes._notify_unpushed_push.reset_mock()
    notes.open_queued_push_review()
    assert not reviewer.active
    assert "running" in notes._notify_unpushed_push.call_args.args[0].lower()
    assert _git(remote, "rev-parse", "master") == base

    # Once earlier finishes, clicking bottom bar reviews first and publishes both.
    _write_snapshot(state_dir, [
        _session_row("acc-codex-earlier", "note-earlier", "DONE",
                     worktree_path=str(earlier), review_worktrees=[str(earlier)]),
        _session_row("acc-codex-later", "note-later", "DONE",
                     worktree_path=str(later), review_worktrees=[str(later)]),
    ])
    service.scan_reviews(False)
    assert panel.review_push_jobs[str(primary)].review_blockers == (first,)
    notes.open_queued_push_review()
    assert reviewer.active and reviewer._push_candidate.delivery_head == first
    reviewer.handle_key(ecodes.KEY_RIGHT)
    reviewer.handle_key(ecodes.KEY_P)
    assert not reviewer.active
    assert _git(remote, "rev-parse", "master") == second
    assert str(primary) not in panel.review_push_jobs
    print(None)


def test_agent_starts_running_after_scan_before_bottom_bar_click(deliveries, monkeypatch, tmp_path):
    """Recheck live running agents on click so a newly running session is never opened.

    Parameters: deliveries - isolated origin and two integrated worktrees;
        monkeypatch - env isolation; tmp_path - isolated tracker state.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch} tmp_path={tmp_path}")
    primary, _remote, earlier, later, _base, first, second = deliveries
    state_dir = tmp_path / "tracker-state"
    monkeypatch.setenv("ACC_TRACKER_STATE_DIR", str(state_dir))
    monkeypatch.setenv("KBW_NOTES_FILE", str(tmp_path / "absent-notes.json"))
    _write_snapshot(state_dir, [
        _session_row("acc-codex-earlier", "note-earlier", "DONE",
                     worktree_path=str(earlier), review_worktrees=[str(earlier)]),
        _session_row("acc-codex-later", "note-later", "DONE",
                     worktree_path=str(later), review_worktrees=[str(later)]),
    ])
    notes, panel, service = _harness(primary)
    service.scan_reviews(False)
    assert panel.review_push_jobs[str(primary)].review_blockers == (first, second)

    # Agent resumes running between background scan and user click.
    _write_snapshot(state_dir, [
        _session_row("acc-codex-earlier", "note-earlier", "RUNNING",
                     worktree_path=str(earlier), review_worktrees=[str(earlier)]),
        _session_row("acc-codex-later", "note-later", "DONE",
                     worktree_path=str(later), review_worktrees=[str(later)]),
    ])
    notes.open_queued_push_review()
    reviewer = notes.review_controller
    assert reviewer.active and reviewer._push_candidate.delivery_head == second
    reviewer.handle_key(ecodes.KEY_ESC)

    # Both agents start running before click: nothing opens and row disappears.
    _write_snapshot(state_dir, [
        _session_row("acc-codex-earlier", "note-earlier", "RUNNING",
                     worktree_path=str(earlier), review_worktrees=[str(earlier)]),
        _session_row("acc-codex-later", "note-later", "RUNNING",
                     worktree_path=str(later), review_worktrees=[str(later)]),
    ])
    notes.open_queued_push_review()
    assert not reviewer.active
    assert str(primary) not in panel.review_push_jobs
    print(None)


def test_running_agent_matched_after_branch_advances_and_suffixed_merge(deliveries, monkeypatch, tmp_path):
    """Exclude running worktree merges even with suffixed/custom subjects and newer branch commits.

    Parameters: deliveries - isolated origin and two integrated worktrees;
        monkeypatch - env isolation; tmp_path - isolated tracker state.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch} tmp_path={tmp_path}")
    primary, _remote, earlier, later, _base, first, second = deliveries
    state_dir = tmp_path / "tracker-state"
    monkeypatch.setenv("ACC_TRACKER_STATE_DIR", str(state_dir))
    monkeypatch.setenv("KBW_NOTES_FILE", str(tmp_path / "absent-notes.json"))

    # Running agent makes a follow-up commit and merges with a suffixed subject,
    # then a third commit with a custom merge subject, then keeps committing in its worktree.
    (earlier / "extra1.txt").write_text("extra1\n")
    _git(earlier, "add", "extra1.txt")
    _git(earlier, "commit", "-m", "extra 1")
    _git(primary, "merge", "--no-ff", "earlier", "-m", "Merge branch 'earlier' (env-name fix)")

    (earlier / "extra2.txt").write_text("extra2\n")
    _git(earlier, "add", "extra2.txt")
    _git(earlier, "commit", "-m", "extra 2")
    _git(primary, "merge", "--no-ff", "earlier", "-m", "Integrate follow-up changes")

    # Advance worktree HEAD past all merged tips while agent is still running.
    (earlier / "wip.txt").write_text("wip\n")
    _git(earlier, "add", "wip.txt")
    _git(earlier, "commit", "-m", "wip on branch")

    _write_snapshot(state_dir, [
        _session_row("acc-vibe-earlier", "note-earlier", "RUNNING",
                     worktree_path=str(earlier), review_worktrees=[str(earlier)]),
        _session_row("acc-codex-later", "note-later", "DONE",
                     worktree_path=str(later), review_worktrees=[str(later)]),
    ])
    notes, panel, service = _harness(primary)
    service.scan_reviews(False)
    assert panel.review_push_jobs[str(primary)].review_blockers == (second,)
    notes.open_queued_push_review()
    reviewer = notes.review_controller
    assert reviewer.active and reviewer._push_candidate.delivery_head == second
    reviewer.handle_key(ecodes.KEY_ESC)
    print(None)


def test_running_agent_in_primary_blocks_direct_commits_but_not_done_worktree_merges(
    deliveries, monkeypatch, tmp_path
):
    """Exclude direct primary commits while an agent runs in primary without blocking done worktrees.

    Parameters: deliveries - isolated origin and two integrated worktrees;
        monkeypatch - env isolation; tmp_path - isolated tracker state.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch} tmp_path={tmp_path}")
    primary, _remote, earlier, later, _base, first, second = deliveries
    state_dir = tmp_path / "tracker-state"
    monkeypatch.setenv("ACC_TRACKER_STATE_DIR", str(state_dir))
    monkeypatch.setenv("KBW_NOTES_FILE", str(tmp_path / "absent-notes.json"))

    (primary / "direct.txt").write_text("direct edit\n")
    _git(primary, "add", "direct.txt")
    _git(primary, "commit", "-m", "direct commit on primary")
    direct_tip = _git(primary, "rev-parse", "HEAD")

    # Running agent launched in primary (no review_worktrees); linked worktree agents are DONE.
    _write_snapshot(state_dir, [
        _session_row("acc-antigravity-primary", "note-primary", "RUNNING",
                     worktree_path=str(primary), review_worktrees=[]),
        _session_row("acc-codex-earlier", "note-earlier", "DONE",
                     worktree_path=str(earlier), review_worktrees=[str(earlier)]),
        _session_row("acc-codex-later", "note-later", "DONE",
                     worktree_path=str(later), review_worktrees=[str(later)]),
    ])
    notes, panel, service = _harness(primary)
    service.scan_reviews(False)
    assert panel.review_push_jobs[str(primary)].review_blockers == (first, second)

    # Once primary agent finishes, direct_tip becomes reviewable too.
    _write_snapshot(state_dir, [
        _session_row("acc-antigravity-primary", "note-primary", "DONE",
                     worktree_path=str(primary), review_worktrees=[]),
    ])
    service.scan_reviews(False)
    assert panel.review_push_jobs[str(primary)].review_blockers == (first, second, direct_tip)
    print(None)


def test_running_agent_matched_via_workflow_plan_and_non_running_phases_allowed(
    deliveries, monkeypatch, tmp_path
):
    """Resolve running ownership from workflow plans and keep non-running phases reviewable.

    Parameters: deliveries - isolated origin and two integrated worktrees;
        monkeypatch - env isolation; tmp_path - isolated tracker state.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch} tmp_path={tmp_path}")
    primary, _remote, earlier, later, _base, first, second = deliveries
    state_dir = tmp_path / "tracker-state"
    monkeypatch.setenv("ACC_TRACKER_STATE_DIR", str(state_dir))
    monkeypatch.setenv("KBW_NOTES_FILE", str(tmp_path / "absent-notes.json"))

    workflow_dir = state_dir / "workflow"
    workflow_dir.mkdir(parents=True)
    (workflow_dir / "sess-run.md").write_text(
        f"# Workflow\n\n## Edited worktrees\n- `{earlier}`\n",
        encoding="utf-8",
    )
    sessions_dir = state_dir / "sessions"
    sessions_dir.mkdir(parents=True)
    (sessions_dir / "registry.json").write_text(
        json.dumps({"sessions": {
            "sess-run": {"tmux_name": "acc-codex-run", "launch_env": {"KBW_IN_PROGRESS_NOTE_ID": "note-run"}},
        }}),
        encoding="utf-8",
    )

    # Snapshot entry has empty review_worktrees, so ownership comes from the workflow plan.
    running_sessions = [
        _session_row("acc-codex-run", "note-run", "RUNNING",
                     worktree_path=str(tmp_path / "unrelated"), review_worktrees=[]),
        _session_row("acc-codex-later", "note-later", "STOPPED",
                     run_active=False, worktree_path=str(later), review_worktrees=[str(later)]),
    ]
    job = reconcile_review_job(str(primary), running_sessions, discover=True, refresh=False)
    assert job is not None
    assert job.review_blockers == (second,)

    # Non-running phases must never be excluded.
    for phase in ("DONE", "DRAFT", "STOPPED", "INTERRUPTED", "ATTN", "RATE", "TRANSFERRED"):
        idle = [
            _session_row("acc-codex-earlier", "note-earlier", phase,
                         run_active=False, worktree_path=str(earlier), review_worktrees=[str(earlier)]),
        ]
        idle_job = reconcile_review_job(str(primary), idle, discover=True, refresh=False)
        assert idle_job is not None and first in idle_job.review_blockers, f"phase={phase}"
    print(None)


def test_approved_running_delivery_and_stale_snapshot_behavior(deliveries, monkeypatch, tmp_path):
    """Exclude already-approved running deliveries and ignore stale ACC snapshots.

    Parameters: deliveries - isolated origin and two integrated worktrees;
        monkeypatch - env isolation; tmp_path - isolated tracker state.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch} tmp_path={tmp_path}")
    primary, _remote, earlier, later, _base, first, second = deliveries
    state_dir = tmp_path / "tracker-state"
    monkeypatch.setenv("ACC_TRACKER_STATE_DIR", str(state_dir))
    monkeypatch.setenv("KBW_NOTES_FILE", str(tmp_path / "absent-notes.json"))

    for path in (earlier, later):
        candidate, = build_session_review_candidates((path,))
        assert record_default_review(candidate)

    # Both deliveries approved (only confirm-push left), but later is still running.
    running = [
        _session_row("acc-codex-later", "note-later", "RUNNING",
                     worktree_path=str(later), review_worktrees=[str(later)]),
    ]
    assert reconcile_review_job(str(primary), running, discover=True, refresh=False) is None
    assert queued_review_candidates(str(primary), sessions=running) == ()

    # Explicit push request on second while first is unapproved? Already approved above;
    # test direct queued_review_candidates with a stale snapshot on disk (> 30s old).
    _write_snapshot(state_dir, running, age_seconds=120.0)
    candidate, = build_session_review_candidates((later,))
    request_review_push(candidate, publish=False)
    # Create a new unapproved commit on earlier and re-verify stale snapshot does not block it.
    (earlier / "after.txt").write_text("after\n")
    _git(earlier, "add", "after.txt")
    _git(earlier, "commit", "-m", "after")
    _git(primary, "merge", "--no-ff", "earlier")
    third = _git(primary, "rev-parse", "HEAD")
    _write_snapshot(
        state_dir,
        [_session_row("acc-codex-earlier", "note-earlier", "RUNNING",
                      worktree_path=str(earlier), review_worktrees=[str(earlier)])],
        age_seconds=120.0,
    )
    job = reconcile_review_job(str(primary), (), discover=True, refresh=False)
    assert job is not None and third in job.review_blockers
    loaded = queued_review_candidates(str(primary), snapshot=job)
    assert [item.delivery_head for item in loaded] == [third]
    print(None)


def test_is_running_session_handles_flags_casing_and_invalid_rows():
    """Classify running sessions across phase casing, run_active override, and malformed rows.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.notes.running_review_filter import is_running_session

    for row, expected in (
        ({"phase": "RUNNING", "run_active": True}, True),
        ({"phase": " running ", "run_active": False}, True),
        ({"phase": "DONE", "run_active": True}, True),
        ({"phase": "DONE", "run_active": False}, False),
        ({"phase": "STOPPED", "run_active": False}, False),
        ({"phase": "ATTN", "run_active": False}, False),
        ({}, False),
        (None, False),
        ("garbage", False),
    ):
        assert is_running_session(row) is expected, f"row={row!r}"
    print(None)


def test_running_active_plan_commits_and_legacy_note_env_exclude_deliveries(
    deliveries, monkeypatch, tmp_path
):
    """Exclude deliveries recorded in a running session's active plan or legacy-linked registry row.

    Parameters: deliveries - isolated origin and two integrated worktrees;
        monkeypatch - env isolation; tmp_path - isolated tracker state.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch} tmp_path={tmp_path}")
    primary, _remote, earlier, later, _base, first, second = deliveries
    state_dir = tmp_path / "tracker-state"
    monkeypatch.setenv("ACC_TRACKER_STATE_DIR", str(state_dir))
    monkeypatch.setenv("KBW_NOTES_FILE", str(tmp_path / "absent-notes.json"))

    workflow_dir = state_dir / "workflow"
    workflow_dir.mkdir(parents=True)
    # Active plan records first's short merge hash in Microsteps (outside ## Edited worktrees),
    # while an archived .previous.md plan mentions second's hash and must NOT block second.
    (workflow_dir / "sess543.md").write_text(
        f"# Workflow\n\n## Microsteps\n| 6 | Write code | - | 3.3 | Merge | in_progress | Merged: managed {first[:7]}. |\n",
        encoding="utf-8",
    )
    (workflow_dir / "sess543.20261221.previous.md").write_text(
        f"# Old Workflow\n\n| 6 | Write code | - | 3.3 | Merge | complete | Merged: managed {second[:7]}. |\n",
        encoding="utf-8",
    )
    sessions_dir = state_dir / "sessions"
    sessions_dir.mkdir(parents=True)
    # Legacy PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID key in registry (without tmux_name match).
    (sessions_dir / "registry.json").write_text(
        json.dumps({"sessions": {
            "sess543": {
                "tmux_name": "acc-vibe-other-name",
                "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-543"},
            },
        }}),
        encoding="utf-8",
    )

    running = [
        _session_row("acc-vibe-7400de9616f0", "note-543", "RUNNING",
                     worktree_path=str(tmp_path / "unrelated"), review_worktrees=[]),
    ]
    job = reconcile_review_job(str(primary), running, discover=True, refresh=False)
    assert job is not None
    assert job.review_blockers == (second,)

    # Also verify a feature-branch introducing commit (side parent of the merge) in the active plan excludes first.
    first_side_parent = _git(primary, "rev-parse", f"{first}^2")
    (workflow_dir / "sess543.md").write_text(
        f"# Workflow\n\n- Introducing commit hash: `{first_side_parent[:7]}`\n",
        encoding="utf-8",
    )
    job_side = reconcile_review_job(str(primary), running, discover=True, refresh=False)
    assert job_side is not None
    assert job_side.review_blockers == (second,)

    # Also verify legacy PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID resolves ## Edited worktrees via workflow_worktree_owners.
    (workflow_dir / "sess543.md").write_text(
        f"# Workflow\n\n## Edited worktrees\n- `{earlier}`\n",
        encoding="utf-8",
    )
    job_after = reconcile_review_job(str(primary), running, discover=True, refresh=False)
    assert job_after is not None
    assert job_after.review_blockers == (second,)
    print(None)
