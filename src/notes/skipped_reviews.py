"""Private walkthrough choices. These never create Git approvals or push requests."""

import hashlib
import os
from pathlib import Path
import subprocess

from ..service_console import show_message
from .default_branch_review import read_default_branch
from .project_unpushed import _run_git, primary_review_checkout, session_branch_start


def _directory(default):
    """Separate local decisions by physical repository and push destination.
    Parameters: default - pinned default branch.
    Returns: the private state directory for this destination.
    """
    print(f"default={default}")
    root = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    identity = "\0".join((str(Path(default.path).resolve()), default.remote, default.ref, default.fingerprint))
    key = hashlib.sha256(identity.encode()).hexdigest()
    result = root / "phrase-automation" / "skipped-reviews" / key
    print(result)
    return result


def skipped_deliveries(default):
    """Load exact skipped integrations without consulting publication state.
    Parameters: default - pinned default branch.
    Returns: immutable commit IDs, empty on unreadable state.
    """
    print(f"default={default}")
    try:
        result = frozenset(entry.name for entry in _directory(default).iterdir() if entry.is_file())
    except OSError:
        result = frozenset()
    print(result)
    return result


def _tip_at(git, ref, confirmed):
    """Resolve the branch tip as of confirmation, even when the worker runs later.
    Parameters: git - local probe; ref - exact ref name; confirmed - Unix confirmation time.
    Returns: recorded commit or empty text without evidence.
    """
    print(f"git={git} ref={ref} confirmed={confirmed}")
    result = ""
    for row in git("reflog", "show", "--date=unix", "--format=%H%x09%gD", ref).splitlines():
        oid, _, entry = row.partition("\t")
        stamp = entry.rpartition("@{")[2].removesuffix("}")
        if stamp.isdecimal() and int(stamp) <= confirmed:
            result = oid
            break
    print(result)
    return result


def _task_deliveries(path, default, confirmed, runner):
    """Match only integrations from this checkout's own branch since its creation.
    Parameters: path - edited checkout; default - destination; confirmed - Unix skip time; runner - Git runner.
    Returns: exact local delivery IDs present at confirmation.
    """
    print(f"path={path} default={default} confirmed={confirmed} runner={runner}")
    git = lambda *args: _run_git(runner, path, list(args))
    branch = git("branch", "--show-current")
    tip = _tip_at(git, default.ref, confirmed)
    head = _tip_at(git, "HEAD", confirmed)
    result = set()
    if branch and tip and head:
        if path == default.path and branch == default.branch and head == tip:
            result.add(tip)
        elif path != default.path:
            start = session_branch_start(git, branch)
            if (start and _tip_at(git, f"refs/heads/{branch}", confirmed) == head
                    and git("merge-base", start, head) == start):
                task = set(git("rev-list", "--first-parent", f"{start}..{head}").splitlines())
                history = git("log", "--first-parent", "--format=%H %P", f"{start}..{tip}")
                for row in history.splitlines():
                    fields = row.split()
                    if (len(fields) == 3 and fields[2] in task) or (fields and fields[0] in task):
                        result.add(fields[0])
    print(result)
    return result


def remember_skipped_worktrees(paths, confirmed, *, runner=subprocess.run):
    """Remember a confirmed close without touching any checkout or authorizing publication.
    Parameters: paths - selected session roots; confirmed - Unix skip time; runner - Git worker.
    Returns: saved integration IDs by owning repository.
    """
    print(f"paths={paths} confirmed={confirmed} runner={runner}")
    saved = {}
    for raw in paths:
        try:
            path = str(Path(raw).resolve())
            primary = primary_review_checkout(path, runner=runner)
            default = read_default_branch(primary, runner=runner) if primary else None
            if default is None:
                continue
            for oid in _task_deliveries(path, default, confirmed, runner):
                directory = _directory(default)
                directory.mkdir(mode=0o700, parents=True, exist_ok=True)
                (directory / oid).touch(mode=0o600)
                saved.setdefault(primary, set()).add(oid)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            show_message(f"Could not save walkthrough skip for {raw}: {type(error).__name__}")
    print(saved)
    return saved
