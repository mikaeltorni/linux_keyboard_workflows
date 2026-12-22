"""Reuse Git answers while one review scan reads the same repositories repeatedly."""

from collections import OrderedDict
import re
import subprocess
import threading

from .repository_state import common_git_dir, repository_state

_COMMIT = r"\^?[0-9a-f]{40}(?:\^\d*|\^\{\w+\})?"
_PINNED = re.compile(rf"{_COMMIT}(?:\.\.\.?{_COMMIT})?")
_OPEN_ENDED = ("--all", "--branches", "--tags", "--remotes", "--glob", "--stdin", "--reflog", "--walk-reflogs", "-g")
_HISTORY = {"rev-list", "merge-base", "show", "log", "rev-parse"}
_MOVING = {("worktree", "list"), ("remote", "get-url"), ("config", "--get")}
# Answers that depend on the clock, standard input, the index or an unfinished merge.
_UNTRACKED = re.compile(r"--(?:since|until|after|before|stdin)\b.*|:.*|.*_HEAD\b.*", re.S)
_LASTING_LIMIT = 16384
_LASTING_MAX_CHARS = 200_000
_lasting: OrderedDict = OrderedDict()
_lasting_lock = threading.Lock()


def _scope(args) -> str:
    """Classify how long a Git answer stays true.

    Parameters: args - full command line.
    Returns: "lasting" for commit-pinned history, "refs" for reads that change only with
        repository_state, "scan" for other known reads, "live" for uncached reads, or "write" for everything else.
    """
    print(f"args={len(args)}")
    command = args[1] if len(args) > 1 and args[0] == "git" else ""
    rest = args[2:]
    revisions = [arg for arg in rest if not arg.startswith("-")]
    pinned = bool(revisions) and all(map(_PINNED.fullmatch, revisions)) and not any(
        arg.startswith(_OPEN_ENDED) for arg in rest)
    tracked = "scan" if any(map(_UNTRACKED.fullmatch, rest)) else "refs"
    if command in _HISTORY:
        result = "lasting" if pinned else tracked
    elif command == "diff":
        # A diff against one commit reads the working tree, so it is never reused.
        result = tracked if pinned and (len(revisions) > 1 or ".." in revisions[0]) else "live"
    elif command == "status":
        result = "live"
    elif command == "for-each-ref" or (command, *rest[:1]) == ("reflog", "show") or (
            command == "branch" and rest == ["--show-current"]) or (
            command == "symbolic-ref" and len(revisions) == 1 and set(rest) <= {"-q", "--quiet", "--short", *revisions}):
        result = tracked
    elif (command, *rest[:1]) in _MOVING or (command == "remote" and not rest):
        result = "scan"
    elif command == "config" and "--get" in rest:
        result = "scan"
    else:
        result = "write"
    print(result)
    return result


def _remember(key, value, state=None) -> None:
    """Keep one reusable answer, dropping the least recently used.

    Parameters: key - command identity; value - completed process;
        state - repository state the answer belongs to, or None for pinned history.
    Returns: None.
    """
    print(f"key={len(key)} value={value.returncode} state={state}")
    if len(value.stdout or "") <= _LASTING_MAX_CHARS:
        with _lasting_lock:
            _lasting[key] = value if state is None else (state, value)
            _lasting.move_to_end(key)
            while len(_lasting) > _LASTING_LIMIT:
                _lasting.popitem(last=False)
    print(None)


def scan_runner(runner=subprocess.run, *, before=None):
    """Wrap a Git runner for one scan; never use it to approve or publish.

    Parameters: runner - subprocess-compatible runner doing the real work;
        before - optional callable invoked ahead of each real process.
    Returns: a runner that reuses unchanged answers and always executes writes.
    """
    print(f"runner={runner} before={before}")
    current: dict = {}
    states: dict = {}
    writes = [0]

    def run(args, **kwargs):
        """Answer one command from the narrowest safe cache or run it.

        Parameters: args - command line; kwargs - subprocess options.
        Returns: the completed process.
        """
        print(f"args={len(args)} kwargs={sorted(kwargs)}")
        scope = _scope(args)
        options = tuple(sorted((name, str(value)) for name, value in kwargs.items() if name != "timeout"))
        key = (runner, tuple(args), options)
        started = writes[0]
        found = state = None
        if scope == "refs":
            checkout = str(kwargs.get("cwd") or "")
            if checkout not in states:
                # Read before Git runs, so a concurrent change invalidates the answer.
                states[checkout] = repository_state(common_git_dir(checkout)) if checkout else None
            state = states.get(checkout)
            if state is None:
                scope = "scan"
        if scope == "scan":
            found = current.get(key)
        elif scope == "lasting":
            with _lasting_lock:
                found = _lasting.get(key)
                if found is not None:
                    _lasting.move_to_end(key)
        elif scope == "refs":
            with _lasting_lock:
                saved_state, saved = _lasting.get(key, (None, None))
                if saved_state == state:
                    found = saved
                    _lasting.move_to_end(key)
        if found is None:
            if before is not None:
                before()
            found = runner(args, **kwargs)
            if scope == "write":
                writes[0] += 1
                current.clear()
                states.clear()
            elif found.returncode in (0, 1) and scope == "scan" and started == writes[0]:
                current[key] = found
            elif found.returncode in (0, 1) and scope == "lasting":
                _remember(key, found)
            elif found.returncode in (0, 1) and scope == "refs" and started == writes[0]:
                _remember(key, found, state)
        print(found.returncode)
        return found

    print(run)
    return run
