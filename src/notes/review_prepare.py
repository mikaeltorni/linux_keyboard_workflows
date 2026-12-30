"""Read each session's and queued project's review before it is opened."""

import json
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile
import threading

from ..agent_monitor.published_status import edited_worktrees, published_snapshot_path
from ..code_review.models import LocalRange
from ..code_review.repository import local_range
from ..code_review.progress import Totals, already_reviewed, patch_inventory, review_plan
from ..code_review.resume import ReviewStateStore, saved_positions
from ..code_review.session_review import SessionPatch, remaining_work
from ..service_console import show_message
from .default_review_queue import queued_review_candidates
from .git_scan_cache import scan_runner
from .project_unpushed import _run_git, build_session_review_candidates
from .recent_fetch import keep_fetched
from .repository_state import common_git_dir, repository_state
from .review_reconciliation import reconcile_review_job
from .running_review_filter import is_running_session, live_published_sessions

START_DELAY_SECONDS = 10
POLL_SECONDS = 15
BUSY_WAIT_SECONDS = 0.1


def prepare_queue(primary: str, job, sessions, runner) -> list:
    """Read what the queued review click reads for one project.

    Parameters: primary - project checkout; job - its panel row or None; sessions - ACC rows; runner - scan runner.
    Returns: the ordered review plan.
    """
    print(f"primary={primary} job={object.__repr__(job)} sessions={len(sessions)} runner={runner}")
    current = reconcile_review_job(primary, sessions, discover=True, refresh=True, runner=runner)
    candidates = queued_review_candidates(primary, snapshot=job or current, sessions=sessions, runner=runner)
    result = review_plan(candidates, runner, sessions) if candidates else []
    print(len(result))
    return result


def _review_state_signature() -> tuple[int, int, int] | None:
    """Read the private review state file's stat identity without parsing it.

    Parameters: none.
    Returns: (inode, mtime_ns, size) when present, or None when absent or unreadable.
    """
    print("parameters=none")
    try:
        stat = ReviewStateStore().path.stat()
        result = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
    except OSError:
        result = None
    print(result)
    return result


def _apply_saved_local_reviews(patches: list[SessionPatch]) -> None:
    """Clear pending totals for local ranges completely reviewed in saved state.

    Parameters: patches - prepared session patches updated in place.
    Returns: None.
    """
    print(f"patches={len(patches)}")
    local_patches = [patch for patch in patches if isinstance(patch.candidate, LocalRange)]
    if local_patches:
        positions = saved_positions(ReviewStateStore(), "push")
        by_identity = {}
        for pos in positions:
            key = (pos.worktree_path, pos.branch, pos.review_base, pos.snapshot)
            by_identity.setdefault(key, pos)
        for patch in local_patches:
            cand = patch.candidate
            if cand.review_base and cand.review_head:
                pos = by_identity.get((
                    cand.repo_path, cand.branch_name, cand.review_base, f"{cand.review_base}:{cand.review_head}",
                ))
                if pos is not None and remaining_work(patch, pos).commits == 0:
                    patch.remaining = Totals()
    print(None)


def prepare_session(row, runner) -> list:
    """Prepare one terminal’s review ranges for the pending workload display.

    Parameters: row - published ACC session; runner - scan runner.
    Returns: measured patches in worktree order, excluding published fallback ranges and reviewed local ranges.
    """
    print(f"row={object.__repr__(row)} runner={runner}")
    paths = edited_worktrees(row)
    found = {item.repo_path: item for item in build_session_review_candidates(
        paths, runner=runner, exact_checkout=True)} if paths else {}
    result = []
    for path in paths:
        item = found.get(path)
        if item is None and len(paths) > 1:
            # F3 keeps published files available as read-only context in a
            # mixed session. They no longer contribute to the pending totals.
            item = local_range(path)
            if item and not _run_git(runner, path, [
                "rev-list", "--max-count=1", item.review_head, "--not", "--remotes",
            ]):
                continue
        if item is not None:
            result.append(SessionPatch(item, *patch_inventory(item, runner)))
    _apply_saved_local_reviews(result)
    print(len(result))
    return result


def session_stats(paths, patches):
    """Count pending commits and available line changes for a single prepared terminal.
    Parameters: paths - ordered session checkouts; patches - measured review ranges.
    Returns: taskbar summary excluding approved deliveries.
    """
    print(f"paths={paths} patches={len(patches)}")
    pending = [patch.remaining for patch in patches if not already_reviewed(patch.candidate)]
    result = {"paths": paths, "commits": sum(item.commits for item in pending)}
    if all(item.available for item in pending):
        result["additions"] = sum(item.additions for item in pending)
        result["deletions"] = sum(item.deletions for item in pending)
    print(result)
    return result


class ReviewPreparer:
    """Keep reviews ready on a daemon thread, working only after a change."""

    def __init__(self, coordinator, reviewer=None):
        """Create the periodic service.

        Parameters: self - service; coordinator - background job coordinator owning the panel;
            reviewer - review controller whose loading takes priority, or None.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} coordinator={object.__repr__(coordinator)} "
              f"reviewer={object.__repr__(reviewer)}")
        self.coordinator = coordinator
        self.reviewer = reviewer
        self.stop_event = threading.Event()
        self.thread = None
        self.prepared = {}
        self.stats = {}
        print(None)

    def _scan_runner(self):
        """Build a scan runner that yields to the reviewer and shares its cached answers.

        Parameters: self - service.
        Returns: a cached Git runner for one background scan.
        """
        print(f"self={object.__repr__(self)}")
        result = scan_runner(subprocess.run, before=self._wait_for_reviewer)
        print(result)
        return result

    def _wait_for_reviewer(self) -> None:
        """Hold the next background Git process until the reviewer finishes loading.

        Parameters: self - service.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        while self._reviewer_busy() and not self.stop_event.wait(BUSY_WAIT_SECONDS):
            pass
        print(None)

    def _reviewer_busy(self) -> bool:
        """Tell whether someone is waiting for the review window.

        Parameters: self - service.
        Returns: True while the reviewer opens, loads or accepts a checkout.
        """
        print(f"self={object.__repr__(self)}")
        reviewer = self.reviewer
        # Closing leaves an unfinished accept flagged, so only an open window counts.
        result = reviewer is not None and bool(reviewer.active and (
            reviewer.loading or reviewer.accepting or reviewer.preparing_open))
        print(result)
        return result

    def _prepare_changed(self, key, paths, states, work, owners=()) -> None:
        """Run one preparation when its repositories differ from last time.

        Parameters: self - service; key - work identity; paths - checkouts it reads;
            states - repository states already read on this pass; work - preparation to run;
            owners - session details that select which commits are shown.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} key={key} paths={paths} states={len(states)} work={work} owners={len(owners)}")
        state = [owners]
        if key[0] == "session":
            state.append(_review_state_signature())
        for path in paths:
            common = common_git_dir(path)
            if common not in states:
                states[common] = repository_state(common)
            state.append((path, states[common]))
        if self.prepared.get(key) != state:
            try:
                result = work()
                if key[0] == "session":
                    self.stats[key[1]] = session_stats(paths, result)
                self.prepared[key] = state
            except Exception as error:
                if key[0] == "session":
                    self.stats.pop(key[1], None)
                show_message(f"review preparation failed: {key} {type(error).__name__}")
        print(None)

    def prepare(self) -> None:
        """Prepare queued projects first, then every live session.

        Parameters: self - service.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        panel = self.coordinator.panel
        rows = [(path, job) for path, job in (panel.review_order() if panel is not None else ())
                if getattr(job, "review_destination", "")]
        sessions = live_published_sessions()
        for path, _job in rows:
            if self.stop_event.is_set():
                break
            try:
                keep_fetched(path, self._scan_runner())
            except Exception as error:
                show_message(f"review fetch failed: {path} {type(error).__name__}")
        states, wanted = {}, set()
        # A session that starts or stops running changes which commits the queue offers.
        owners = tuple((row.get("tmux_name"), is_running_session(row), edited_worktrees(row)) for row in sessions)
        tasks = [(("queue", path), (path,), lambda path=path, job=job: prepare_queue(
            path, job, sessions, self._scan_runner())) for path, job in rows]
        tasks += [(("session", str(row.get("tmux_name") or row.get("note_id"))), edited_worktrees(row),
                   lambda row=row: prepare_session(row, self._scan_runner())) for row in sessions]
        for key, paths, work in tasks:
            if paths and not self.stop_event.is_set():
                wanted.add(key)
                self._prepare_changed(key, paths, states, work, owners if key[0] == "queue" else ())
        self.prepared = {key: state for key, state in self.prepared.items() if key in wanted}
        self.stats = {name: stats for name, stats in self.stats.items() if ("session", name) in wanted}
        target = published_snapshot_path().with_name("session_review_stats.json")
        if target.parent.is_dir() and not self.stop_event.is_set():
            with NamedTemporaryFile("w", dir=target.parent, delete=False) as stream:
                json.dump(self.stats, stream)
            Path(stream.name).replace(target)
        print(None)

    def run(self) -> None:
        """Prepare reviews until the application stops.

        Parameters: self - service.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        delay = START_DELAY_SECONDS
        while not self.stop_event.wait(delay):
            delay = POLL_SECONDS
            try:
                self.prepare()
            except Exception as error:
                show_message(f"review preparation pass failed: {type(error).__name__}")
        print(None)

    def start(self) -> None:
        """Start the background worker.

        Parameters: self - service.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self.thread = threading.Thread(target=self.run, name="review-prepare", daemon=True)
        self.thread.start()
        print(None)

    def stop(self) -> None:
        """Ask the worker to finish.

        Parameters: self - service.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self.stop_event.set()
        print(None)
