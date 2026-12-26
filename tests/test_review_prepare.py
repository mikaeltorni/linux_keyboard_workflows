"""Require sessions and queued projects to be prepared before the review click."""

import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from tests.test_default_branch_review_support import deliveries

from src.notes import recent_fetch, review_prepare
from src.notes.git_scan_cache import scan_runner
from src.notes.review_prepare import ReviewPreparer, prepare_queue, prepare_session


def git(repo, *args):
    """Run Git in a test repository.

    Parameters: repo - checkout; args - Git arguments.
    Returns: stripped standard output.
    """
    print(f"repo={repo} args={args}")
    result = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=repo, check=True, capture_output=True, text=True,
    ).stdout.strip()
    print(result)
    return result


@pytest.fixture
def task(tmp_path):
    """Create a published primary checkout with one linked task commit.

    Parameters: tmp_path - temporary directory.
    Returns: primary and task checkout paths.
    """
    print(f"tmp_path={tmp_path}")
    remote, primary, linked = (tmp_path / name for name in ("remote.git", "primary", "linked"))
    git(tmp_path, "init", "-q", "--bare", "-b", "master", str(remote))
    git(tmp_path, "init", "-q", "-b", "master", str(primary))
    git(primary, "commit", "-q", "--allow-empty", "-m", "base")
    git(primary, "remote", "add", "origin", str(remote))
    git(primary, "push", "-q", "-u", "origin", "master")
    git(primary, "worktree", "add", "-q", "-b", "fix/task", str(linked))
    (linked / "one.txt").write_text("one\n")
    git(linked, "add", ".")
    git(linked, "commit", "-q", "-m", "one")
    result = SimpleNamespace(primary=primary, linked=linked)
    print(result)
    return result


def counted(calls):
    """Build a real runner that records each process.

    Parameters: calls - list receiving commands.
    Returns: a subprocess-compatible runner.
    """
    print(f"calls={len(calls)}")

    def run(args, **kwargs):
        """Record and run one command.

        Parameters: args - command; kwargs - subprocess options.
        Returns: the completed process.
        """
        print(f"args={args} kwargs={sorted(kwargs)}")
        calls.append(list(args))
        result = subprocess.run(args, **kwargs)
        print(result.returncode)
        return result

    print(run)
    return run


READS = (
    ("for-each-ref", "--format=%(refname) %(objectname)"),
    ("rev-parse", "--verify", "HEAD^{commit}"),
    ("branch", "--show-current"),
    ("reflog", "show", "--format=%H%x09%gs", "refs/heads/fix/task"),
)


def read_all(real, repo):
    """Read every moving answer through a new scan.

    Parameters: real - recording runner; repo - checkout.
    Returns: outputs in READS order.
    """
    print(f"real={real} repo={repo}")
    runner = scan_runner(real)
    result = [
        runner(["git", *args], cwd=str(repo), capture_output=True, text=True).stdout for args in READS
    ]
    print(result)
    return result


def test_unchanged_repository_needs_no_new_git(task):
    """Serve moving answers from the previous scan while refs are unchanged.

    Parameters: task - published repository and task checkout.
    Returns: None.
    """
    print(f"task={task}")
    calls = []
    real = counted(calls)
    first = read_all(real, task.linked)
    calls.clear()
    assert read_all(real, task.linked) == first
    assert calls == []
    print(None)


@pytest.mark.parametrize("change", [
    ("linked", "commit", "-q", "--allow-empty", "-m", "two"),
    ("linked", "commit", "-q", "--amend", "--allow-empty", "-m", "changed"),
    ("linked", "checkout", "-q", "-b", "fix/other"),
    ("linked", "checkout", "-q", "--detach"),
    ("primary", "branch", "extra"),
    ("primary", "branch", "-m", "fix/task", "fix/renamed"),
    ("primary", "pack-refs", "--all"),
    ("primary", "update-ref", "-d", "refs/remotes/origin/master"),
])
def test_any_ref_change_is_read_again(task, change):
    """Match plain Git after every kind of ref change made elsewhere.

    Parameters: task - repository fixture; change - checkout name and Git command.
    Returns: None.
    """
    print(f"task={task} change={change}")
    calls = []
    real = counted(calls)
    read_all(real, task.linked)
    git(getattr(task, change[0]), *change[1:])
    calls.clear()
    expected = [
        subprocess.run(["git", *args], cwd=task.linked, capture_output=True, text=True).stdout for args in READS
    ]
    assert read_all(real, task.linked) == expected
    assert len(calls) == len(READS)
    print(None)


@pytest.mark.parametrize("args", [
    ("status", "--porcelain"),
    ("worktree", "list", "--porcelain"),
    ("config", "--get", "user.name"),
    ("rev-parse", "-q", "--verify", "MERGE_HEAD"),
])
def test_answers_outside_refs_are_not_kept(task, args):
    """Read answers that refs cannot validate on every scan.

    Parameters: task - repository fixture; args - Git command.
    Returns: None.
    """
    print(f"task={task} args={args}")
    calls = []
    real = counted(calls)
    for _ in range(2):
        scan_runner(real)(["git", *args], cwd=str(task.linked), capture_output=True, text=True)
    assert len(calls) == 2
    print(None)


def test_prepared_session_opens_without_ref_or_history_reads(task, monkeypatch, tmp_path):
    """Leave only worktree and configuration checks for the click.

    Parameters: task - repository fixture; monkeypatch - environment; tmp_path - temporary directory.
    Returns: None.
    """
    print(f"task={task} monkeypatch={monkeypatch} tmp_path={tmp_path}")
    calls = []
    processes = git_processes(monkeypatch, tmp_path)
    real = counted(calls)
    row = {"tmux_name": "acc-task", "review_worktrees": [str(task.linked)]}
    first = prepare_session(row, scan_runner(real))
    opened = len(processes())
    calls.clear()
    second = prepare_session(row, scan_runner(real))
    assert first == second and len(first) == 1
    repeat = processes()[opened:]
    # Failed lookups are retried on purpose; every successful ref read must be reused.
    repeated = [call for call in calls if call[1] not in {"worktree", "config", "remote", "status"}]
    for call in repeated:
        assert subprocess.run(call, cwd=task.linked, capture_output=True, check=False).returncode not in (0, 1), call
    # Rust starts Git itself, so only the trace of Git counts every process.
    assert len(repeat) <= 9, repeat
    (task.linked / "two.txt").write_text("two\n")
    git(task.linked, "add", ".")
    git(task.linked, "commit", "-q", "-m", "two")
    latest = prepare_session(row, scan_runner(real))
    assert latest[0].candidate.review_head == git(task.linked, "rev-parse", "HEAD")
    print(None)


def queued_default(task):
    """Merge the task so the default branch has an unpublished commit.

    Parameters: task - repository fixture.
    Returns: primary checkout path.
    """
    print(f"task={task}")
    git(task.primary, "merge", "-q", "--no-ff", "--no-edit", "fix/task")
    result = str(task.primary)
    print(result)
    return result


def git_processes(monkeypatch, tmp_path):
    """List every Git process, including those that Rust starts.

    Parameters: monkeypatch - environment; tmp_path - temporary directory.
    Returns: a function giving the commands so far, in order.
    """
    print(f"monkeypatch={monkeypatch} tmp_path={tmp_path}")
    trace = tmp_path / "git-trace"
    trace.touch()
    monkeypatch.setenv("GIT_TRACE", str(trace))

    def result():
        """Read the commands started so far.

        Parameters: None.
        Returns: one command line for each process.
        """
        print("parameters=none")
        commands = [line.split("built-in: ", 1)[1] for line in trace.read_text().splitlines() if "built-in: " in line]
        print(commands)
        return commands

    print(result)
    return result


def fetch_counter(monkeypatch, tmp_path):
    """Count the fetches that Git itself reports.

    Parameters: monkeypatch - environment; tmp_path - temporary directory.
    Returns: a function giving the number of fetches so far.
    """
    print(f"monkeypatch={monkeypatch} tmp_path={tmp_path}")
    trace = tmp_path / "git-trace"
    trace.touch()
    monkeypatch.setenv("GIT_TRACE", str(trace))
    result = lambda: trace.read_text().count("built-in: git fetch ")
    print(result)
    return result


def test_click_reuses_the_background_fetch(task, monkeypatch, tmp_path):
    """Fetch once in the background and not again at a click soon after.

    Parameters: task - repository fixture; monkeypatch - clock substitute; tmp_path - temporary directory.
    Returns: None.
    """
    print(f"task={task} monkeypatch={monkeypatch} tmp_path={tmp_path}")
    clock = [1000.0]
    monkeypatch.setattr(recent_fetch, "monotonic", lambda: clock[0])
    primary, real = queued_default(task), subprocess.run
    fetches = fetch_counter(monkeypatch, tmp_path)
    recent_fetch.keep_fetched(primary, scan_runner(real))
    assert fetches() == 1
    prepare_queue(primary, None, (), scan_runner(real))
    assert fetches() == 1
    clock[0] += recent_fetch.RENEW_SECONDS + 1
    recent_fetch.keep_fetched(primary, scan_runner(real))
    assert fetches() == 2
    clock[0] += recent_fetch.REUSE_SECONDS + 1
    # Without a recent background fetch, every click asks the remote itself.
    for expected in (3, 4):
        prepare_queue(primary, None, (), scan_runner(real))
        assert fetches() == expected
    print(None)


def test_failed_fetch_is_tried_again(task, monkeypatch, tmp_path):
    """Never treat an unreachable remote as recently fetched.

    Parameters: task - repository fixture; monkeypatch - environment; tmp_path - temporary directory.
    Returns: None.
    """
    print(f"task={task} monkeypatch={monkeypatch} tmp_path={tmp_path}")
    primary, real = queued_default(task), subprocess.run
    git(task.primary, "remote", "set-url", "origin", str(task.primary / "missing"))
    fetches = fetch_counter(monkeypatch, tmp_path)
    for _ in range(2):
        recent_fetch.keep_fetched(primary, scan_runner(real))
    assert fetches() == 1  # Background retries are spaced out.
    prepare_queue(primary, None, (), scan_runner(real))
    assert fetches() == 2
    print(None)


@pytest.fixture
def preparer(task, monkeypatch):
    """Build a preparer for one queued project and one session.

    Parameters: task - repository fixture; monkeypatch - work substitutes.
    Returns: preparer plus queue and session doubles.
    """
    print(f"task={task} monkeypatch={monkeypatch}")
    row = {"tmux_name": "acc-task", "review_worktrees": [str(task.linked)]}
    job = SimpleNamespace(review_destination="refs/x")
    panel = SimpleNamespace(review_order=lambda: ((str(task.primary), job),))
    queue, session = Mock(), Mock(return_value=[])
    monkeypatch.setenv("ACC_TRACKER_STATE_DIR", str(task.primary.parent))
    monkeypatch.setattr(review_prepare, "live_published_sessions", lambda: (row,))
    monkeypatch.setattr(review_prepare, "prepare_queue", queue)
    monkeypatch.setattr(review_prepare, "prepare_session", session)
    monkeypatch.setattr(review_prepare, "keep_fetched", Mock())
    service = ReviewPreparer(SimpleNamespace(panel=panel))
    result = SimpleNamespace(service=service, queue=queue, session=session)
    print(result)
    return result


def test_only_changed_work_is_prepared_again(task, preparer):
    """Stay idle for an unchanged repository and react to a commit.

    Parameters: task - repository fixture; preparer - service and doubles.
    Returns: None.
    """
    print(f"task={task} preparer={preparer}")
    for _ in range(3):
        preparer.service.prepare()
    assert (preparer.queue.call_count, preparer.session.call_count) == (1, 1)
    git(task.linked, "commit", "-q", "--allow-empty", "-m", "two")
    preparer.service.prepare()
    assert (preparer.queue.call_count, preparer.session.call_count) == (2, 2)
    print(None)


def test_one_failure_does_not_block_other_work(preparer):
    """Continue with sessions and retry a project that failed.

    Parameters: preparer - service and doubles.
    Returns: None.
    """
    print(f"preparer={preparer}")
    preparer.queue.side_effect = OSError("unreadable")
    preparer.service.prepare()
    preparer.service.prepare()
    assert (preparer.queue.call_count, preparer.session.call_count) == (2, 1)
    print(None)


def test_stop_ends_the_worker(preparer, monkeypatch):
    """Finish the background thread promptly on shutdown.

    Parameters: preparer - service and doubles; monkeypatch - delay substitute.
    Returns: None.
    """
    print(f"preparer={preparer} monkeypatch={monkeypatch}")
    monkeypatch.setattr(review_prepare, "START_DELAY_SECONDS", 0)
    preparer.service.start()
    preparer.service.stop()
    preparer.service.thread.join(5)
    assert not preparer.service.thread.is_alive()
    print(None)


def test_preparation_waits_while_a_review_loads(task, monkeypatch):
    """Hold background Git while the reviewer loads, then share its answers.

    Parameters: task - repository fixture; monkeypatch - process substitute.
    Returns: None.
    """
    print(f"task={task} monkeypatch={monkeypatch}")
    reviewer = SimpleNamespace(active=True, loading=True, accepting=False, preparing_open=False)
    started, checked = [], []
    service = ReviewPreparer(SimpleNamespace(panel=None), reviewer)

    def wait(seconds):
        """Finish loading after two waits. Parameters: seconds - pause length. Returns: False."""
        print(f"seconds={seconds}")
        checked.append(len(started))
        reviewer.loading = len(checked) < 2
        print(False)
        return False

    def run(args, **kwargs):
        """Record one Git process. Parameters: args, kwargs - process values. Returns: a completed process."""
        print(f"args={args} kwargs={sorted(kwargs)}")
        started.append(args)
        result = subprocess.CompletedProcess(args, 0, "", "")
        print(result)
        return result

    monkeypatch.setattr(service.stop_event, "wait", wait)
    monkeypatch.setattr(review_prepare.subprocess, "run", run)
    pinned = ["git", "merge-base", "--is-ancestor", "a" * 40, "b" * 40]
    service._scan_runner()(pinned, cwd=str(task.primary))
    assert checked == [0, 0]
    assert started == [pinned]
    scan_runner(run)(pinned, cwd=str(task.primary))
    assert started == [pinned], "the reviewer repeated an answer preparation already read"
    print(None)


def test_session_review_stats(task, monkeypatch):
    """Publish only the review for each terminal, including cached scans.
    Parameters: task - linked Git checkout; monkeypatch - isolated ACC state.
    Returns: None.
    """
    print(f"task={task} monkeypatch={monkeypatch}")
    state = task.primary.parent
    monkeypatch.setenv("ACC_TRACKER_STATE_DIR", str(state))
    row = {"tmux_name": "acc-task", "review_worktrees": [str(task.linked)]}
    monkeypatch.setattr(review_prepare, "live_published_sessions", lambda: (row, {"tmux_name": "acc-other"}))
    service = ReviewPreparer(SimpleNamespace(panel=None))
    for count in (1, 1, 2):
        if count == 2:
            git(task.linked, "commit", "-q", "--allow-empty", "-m", "two")
        service.prepare()
        stats = json.loads((state / "session_review_stats.json").read_text())
        assert stats == {"acc-task": {"paths": [str(task.linked)], "commits": count, "additions": 1, "deletions": 0}}
    print(None)


def test_queued_review_updates_hover_totals(deliveries, task, monkeypatch):
    """Remove approved and published work without hiding another pending checkout.
    Parameters: deliveries - managed queue fixture; task - unrelated worktree; monkeypatch - ACC isolation.
    Returns: None.
    """
    print(f"deliveries={deliveries} task={task} monkeypatch={monkeypatch}")
    from src.notes.default_branch_review import record_default_review
    from src.notes.default_review_queue import advance_review_push_queue, request_review_push

    primary, _, earlier, later, _, _, tip = deliveries
    state = primary.parent
    monkeypatch.setenv("ACC_TRACKER_STATE_DIR", str(state))
    paths = [str(earlier), str(later)]
    row = {"tmux_name": "acc-mixed", "review_worktrees": paths}
    monkeypatch.setattr(review_prepare, "live_published_sessions", lambda: (row,))
    service = ReviewPreparer(SimpleNamespace(panel=None))
    first, last = review_prepare.build_session_review_candidates(paths)
    assert request_review_push(last).startswith("Queued")
    service.prepare()
    target = state / "session_review_stats.json"
    assert json.loads(target.read_text())["acc-mixed"]["additions"] == 1
    assert record_default_review(first)
    service.prepare()
    assert json.loads(target.read_text())["acc-mixed"]["commits"] == 0
    assert advance_review_push_queue(str(primary)) == tip
    for extra, count in (([], 0), ([str(task.linked)], 1)):
        row["review_worktrees"] = paths + extra
        service.prepare()
        assert json.loads(target.read_text())["acc-mixed"] == {
            "paths": paths + extra, "commits": count, "additions": count, "deletions": 0,
        }
    print(None)
