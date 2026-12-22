"""Reuse Git answers while one review scan reads the same repositories repeatedly."""

from collections import OrderedDict
import re
import subprocess
import threading

_COMMIT = r"\^?[0-9a-f]{40}(?:\^\d*|\^\{\w+\})?"
_PINNED = re.compile(rf"{_COMMIT}(?:\.\.\.?{_COMMIT})?")
_OPEN_ENDED = ("--all", "--branches", "--tags", "--remotes", "--glob", "--stdin", "--reflog", "--walk-reflogs", "-g")
_HISTORY = {"rev-list", "merge-base", "show", "log", "rev-parse"}
_MOVING = {("worktree", "list"), ("reflog", "show"), ("remote", "get-url"), ("config", "--get")}
_LASTING_LIMIT = 4096
_LASTING_MAX_CHARS = 200_000
_lasting: OrderedDict = OrderedDict()
_lasting_lock = threading.Lock()


def _scope(args) -> str:
    """Classify how long a Git answer stays true.

    Parameters: args - full command line.
    Returns: "lasting" for commit-pinned history, "scan" for other known reads,
        "live" for uncached reads, or "write" for everything else.
    """
    print(f"args={len(args)}")
    command = args[1] if len(args) > 1 and args[0] == "git" else ""
    rest = args[2:]
    revisions = [arg for arg in rest if not arg.startswith("-")]
    pinned = bool(revisions) and all(map(_PINNED.fullmatch, revisions)) and not any(
        arg.startswith(_OPEN_ENDED) for arg in rest)
    if command in _HISTORY:
        result = "lasting" if pinned else "scan"
    elif command == "diff":
        # A diff against one commit reads the working tree, so it is never reused.
        result = "scan" if pinned and (len(revisions) > 1 or ".." in revisions[0]) else "live"
    elif command == "status":
        result = "live"
    elif command == "for-each-ref" or (command, *rest[:1]) in _MOVING or (command == "remote" and not rest):
        result = "scan"
    elif command == "config" and "--get" in rest:
        result = "scan"
    else:
        result = "write"
    print(result)
    return result


def _remember(key, value) -> None:
    """Keep one commit-pinned answer, dropping the least recently used.

    Parameters: key - command identity; value - completed process.
    Returns: None.
    """
    print(f"key={len(key)} value={value.returncode}")
    if len(value.stdout or "") <= _LASTING_MAX_CHARS:
        with _lasting_lock:
            _lasting[key] = value
            while len(_lasting) > _LASTING_LIMIT:
                _lasting.popitem(last=False)
    print(None)


def scan_runner(runner=subprocess.run):
    """Wrap a Git runner for one scan; never use it to approve or publish.

    Parameters: runner - subprocess-compatible runner doing the real work.
    Returns: a runner that reuses unchanged answers and always executes writes.
    """
    print(f"runner={runner}")
    current: dict = {}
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
        found = None
        if scope == "scan":
            found = current.get(key)
        elif scope == "lasting":
            with _lasting_lock:
                found = _lasting.get(key)
                if found is not None:
                    _lasting.move_to_end(key)
        if found is None:
            found = runner(args, **kwargs)
            if scope == "write":
                writes[0] += 1
                current.clear()
            elif found.returncode in (0, 1) and scope == "scan" and started == writes[0]:
                current[key] = found
            elif found.returncode in (0, 1) and scope == "lasting":
                _remember(key, found)
        print(found.returncode)
        return found

    print(run)
    return run
