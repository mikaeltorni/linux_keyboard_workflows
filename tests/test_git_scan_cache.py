"""Require review scans to reuse Git answers that cannot have changed."""

import subprocess

import pytest

from src.notes.git_scan_cache import scan_runner


def git(repo, *args):
    """Run Git in a test repository.

    Parameters: repo - checkout; args - Git arguments.
    Returns: stripped standard output.
    """
    print(f"repo={repo} args={args}")
    result = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=repo, capture_output=True, text=True, check=True,
    ).stdout.strip()
    print(result)
    return result


@pytest.fixture
def repo(tmp_path):
    """Create a repository with two commits.

    Parameters: tmp_path - temporary directory.
    Returns: the checkout path.
    """
    print(f"tmp_path={tmp_path}")
    git(tmp_path, "init", "-q", "-b", "main")
    for name in ("one", "two"):
        git(tmp_path, "commit", "-q", "--allow-empty", "-m", name)
    print(tmp_path)
    return tmp_path


def counted(calls):
    """Build a real runner that records each process it starts.

    Parameters: calls - list receiving argument tuples.
    Returns: a subprocess-compatible runner.
    """
    print(f"calls={calls}")

    def run(args, **kwargs):
        """Record and run one command.

        Parameters: args - command; kwargs - subprocess options.
        Returns: the completed process.
        """
        print(f"args={args} kwargs={kwargs}")
        calls.append(tuple(args))
        result = subprocess.run(args, **kwargs)
        print(result.returncode)
        return result

    print(run)
    return run


def read(runner, repo, *args, **kwargs):
    """Read Git through a runner under test.

    Parameters: runner - runner; repo - checkout; args - Git arguments; kwargs - extra options.
    Returns: the completed process.
    """
    print(f"runner={runner} repo={repo} args={args} kwargs={kwargs}")
    result = runner(["git", *args], cwd=str(repo), capture_output=True, text=True, **kwargs)
    print(result)
    return result


def test_pinned_answers_survive_between_scans(repo):
    """Reuse commit-pinned answers, including a negative ancestry answer.

    Parameters: repo - test checkout.
    Returns: None.
    """
    print(f"repo={repo}")
    calls = []
    old, new = git(repo, "rev-parse", "HEAD^"), git(repo, "rev-parse", "HEAD")
    real = counted(calls)
    for _ in range(2):
        runner = scan_runner(real)
        assert read(runner, repo, "rev-list", "--first-parent", new, "--not", old).stdout.split() == [new]
        assert read(runner, repo, "merge-base", "--is-ancestor", new, old).returncode == 1
    assert len(calls) == 2
    print(None)


@pytest.mark.parametrize("args", [
    ("for-each-ref", "--format=%(objectname)", "refs/heads/"),
    ("worktree", "list", "--porcelain", "-z"),
    ("rev-parse", "main"),
])
def test_moving_answers_are_reused_only_within_one_scan(repo, args):
    """Read refs and worktrees once per scan and again for the next click.

    Parameters: repo - test checkout; args - command whose answer can change.
    Returns: None.
    """
    print(f"repo={repo} args={args}")
    calls = []
    runner = scan_runner(counted(calls))
    first = read(runner, repo, *args).stdout
    git(repo, "commit", "-q", "--allow-empty", "-m", "three")
    assert read(runner, repo, *args).stdout == first
    assert read(scan_runner(counted(calls)), repo, *args).stdout != first
    assert len(calls) == 2
    print(None)


@pytest.mark.parametrize("write", [
    ("update-ref", "refs/heads/extra", "HEAD"),
    ("config", "--local", "test.key", "value"),
    ("worktree", "add", "-q", "--detach", "linked"),
])
def test_writes_run_every_time_and_refresh_the_scan(repo, write):
    """Never replay a write, and re-read moving answers after it.

    Parameters: repo - test checkout; write - mutating command.
    Returns: None.
    """
    print(f"repo={repo} write={write}")
    calls = []
    runner = scan_runner(counted(calls))
    moving = ("for-each-ref", "--format=%(refname)")
    read(runner, repo, *moving)
    read(runner, repo, *write)
    read(runner, repo, *moving)
    read(runner, repo, *write)
    assert calls.count(("git", *moving)) == 2
    assert calls.count(("git", *write)) == 2
    print(None)


@pytest.mark.parametrize("args", [
    ("diff", "--numstat", "SHA"),
    ("status", "--porcelain"),
    ("rev-list", "--count", "--since=1.day", "HEAD"),
])
def test_working_tree_and_open_ended_reads_are_not_pinned(repo, args):
    """Keep answers that depend on more than the named commit out of the lasting cache.

    Parameters: repo - test checkout; args - command template.
    Returns: None.
    """
    print(f"repo={repo} args={args}")
    calls = []
    args = [git(repo, "rev-parse", "HEAD") if arg == "SHA" else arg for arg in args]
    real = counted(calls)
    for _ in range(2):
        read(scan_runner(real), repo, *args)
    assert len(calls) == 2
    print(None)


def test_failures_are_retried(repo):
    """Retry a missing commit and keep check=True raising.

    Parameters: repo - test checkout.
    Returns: None.
    """
    print(f"repo={repo}")
    calls = []
    runner = scan_runner(counted(calls))
    for _ in range(2):
        with pytest.raises(subprocess.CalledProcessError):
            read(runner, repo, "rev-list", "1" * 40, check=True)
    assert len(calls) == 2
    print(None)
