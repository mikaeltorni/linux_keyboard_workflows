"""Incremental 7z backups of the working directory, invoked by §zp."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .fast_archive import (
    _require_7z,
    build_archive_target,
    cache_file_path,
    fast_archive_flags,
    record_latest_archive,
)

_WORKSPACE_DIRECTORIES = (".workspaces", ".worktrees")


def _validate_source(source: Path) -> None:
    """Ensure the archive can be written outside the directory being backed up.

    Parameters: source - resolved source directory.
    Returns: None.
    """
    print(f"source={source}", file=sys.stderr)
    if source == source.parent:
        raise ValueError("Zip partial requires a directory with a parent")
    print(None, file=sys.stderr)


def _read_checkpoint(path: Path, source_identity: list[int]) -> dict:
    """Read the last successful checkpoint for the current source directory.

    Parameters: path - per-source cache file; source_identity - device and inode.
    Returns: checkpoint data, or an empty mapping when a full backup is needed.
    """
    print(f"path={path}, source_identity={source_identity}", file=sys.stderr)
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if (
        not isinstance(state, dict)
        or state.get("source") != source_identity
        or type(state.get("started_ns")) is not int
        or not isinstance(state.get("workspaces"), dict)
    ):
        state = {}
    print(state, file=sys.stderr)
    return state


def _workspace_roots(source: Path) -> dict[str, list[int]]:
    """Find direct workspace containers and identify them across backups.

    Parameters: source - backup directory whose workspace containers will be scanned.
    Returns: container names mapped to device and inode.
    """
    print(f"source={source}", file=sys.stderr)
    roots = {}
    for name in _WORKSPACE_DIRECTORIES:
        try:
            info = (source / name).lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISDIR(info.st_mode):
            roots[name] = [info.st_dev, info.st_ino]
    print(roots, file=sys.stderr)
    return roots


def _modified_since(path: str, started_ns: int, ignored: set[str]) -> bool:
    """Check a backup unit for edits without reading file contents or following links.

    Parameters: path - absolute file or folder path; started_ns - previous backup start;
        ignored - absolute paths to backup bookkeeping.
    Returns: whether a file or directory in the unit has changed.
    """
    print(f"path={path}, started_ns={started_ns}, ignored={ignored}", file=sys.stderr)
    pending = [path]
    while pending:
        entry = pending.pop()
        info = os.lstat(entry)
        # On Linux ctime changes on writes, renames and metadata edits even if
        # a tool restores the original mtime afterwards.
        if info.st_ctime_ns >= started_ns:
            print(True, file=sys.stderr)
            return True
        if stat.S_ISDIR(info.st_mode):
            with os.scandir(entry) as children:
                pending.extend(child.path for child in children if child.path not in ignored)
    print(False, file=sys.stderr)
    return False


def _select_paths(
    source: Path, previous: dict, workspace_roots: dict[str, list[int]], ignored: set[str]
) -> list[str]:
    """Select whole changed folders and individual changed source files.

    Parameters: source - backup directory; previous - checkpoint or empty mapping;
        workspace_roots - current workspace container identities; ignored - bookkeeping paths.
    Returns: literal paths relative to the source, or a dot for a full backup.
    """
    print(
        f"source={source}, previous={previous}, workspace_roots={workspace_roots}, ignored={ignored}",
        file=sys.stderr,
    )
    if not previous:
        paths = ["."]
        print(paths, file=sys.stderr)
        return paths

    started_ns = previous["started_ns"]
    paths = []
    with os.scandir(source) as children:
        for child in children:
            if child.path in ignored:
                continue
            if child.name in workspace_roots:
                replaced = workspace_roots[child.name] != previous["workspaces"].get(child.name)
                with os.scandir(child.path) as members:
                    workspace_paths = [member for member in members if member.path not in ignored]
                if replaced and not workspace_paths:
                    paths.append(child.name)
                for member in workspace_paths:
                    if replaced or _modified_since(member.path, started_ns, ignored):
                        paths.append(f"{child.name}/{member.name}")
            elif _modified_since(child.path, started_ns, ignored):
                paths.append(child.name)

    print(paths, file=sys.stderr)
    return paths


def _create_archive(
    source: Path, executable: str, paths: list[str], ignored: set[str]
) -> Path:
    """Build and publish the requested archive after 7z reports complete success.

    Parameters: source - backup directory; executable - 7z program; paths - selected entries;
        ignored - absolute paths to backup bookkeeping.
    Returns: the published archive's collision-free path.
    """
    print(f"source={source}, executable={executable}, paths={paths}, ignored={ignored}", file=sys.stderr)
    with tempfile.TemporaryDirectory(prefix=".zp-", dir=source.parent) as scratch:
        staged = Path(scratch) / "backup.7z"
        exclusions = [
            f"-x!{Path(path).relative_to(source)}"
            for path in ignored
            if Path(path).is_relative_to(source)
        ]
        # List files keep large selections below the OS argument-size limit.
        # Pass unusual names literally via argv, since 7z trims list-file lines.
        list_file = Path(scratch) / "paths.txt"
        list_paths = []
        literal_paths = []
        for path in paths:
            if "\n" in path or "\r" in path or path != path.strip() or '"' in path:
                literal_paths.append(path)
            else:
                list_paths.append(path)
        arguments = []
        if list_paths:
            list_file.write_bytes(b"\n".join(map(os.fsencode, list_paths)) + b"\n")
            arguments.append(f"@{list_file}")
        if literal_paths:
            arguments.extend(["--", *literal_paths])

        subprocess.run(
            [executable, "a", *fast_archive_flags(), "-spd", "-snl", *exclusions,
             str(staged), *arguments],
            cwd=source,
            check=True,
        )
        while True:
            target = build_archive_target(source, exists=os.path.lexists)
            try:
                os.link(staged, target)
            except FileExistsError:
                continue
            break

    print(target, file=sys.stderr)
    return target


def run_partial_archive(source_dir: Path | None = None, *, logger=None) -> Path | None:
    """Back up the current source and checkpoint successful runs per directory.

    Parameters: source_dir - directory to back up, defaulting to cwd; logger - diagnostics
        for the shared latest-archive cache.
    Returns: the new archive path, or None when nothing has changed.
    """
    print(f"source_dir={source_dir}, logger={logger}", file=sys.stderr)
    source = (source_dir or Path.cwd()).resolve()
    _validate_source(source)
    executable = _require_7z()
    latest = cache_file_path().resolve()
    cache = latest.parent / "zip-partial"
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(os.fsencode(source)).hexdigest()
    checkpoint = cache / f"{key}.json"
    ignored = {str(cache), str(latest)}

    with (cache / f"{key}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if latest.is_relative_to(source) and not latest.exists():
            # Prepare the shared cache before taking the timestamp so its
            # first creation does not look like a new edit in the source.
            latest.touch(exist_ok=True)
        # Edits during this run can be picked up on the next run.
        started_ns = time.time_ns()
        info = source.stat()
        source_identity = [info.st_dev, info.st_ino]
        previous = _read_checkpoint(checkpoint, source_identity)
        workspace_roots = _workspace_roots(source)
        paths = _select_paths(source, previous, workspace_roots, ignored)
        if not paths:
            print(f"No changes to back up in {source}")
            print(None, file=sys.stderr)
            return None

        target = _create_archive(source, executable, paths, ignored)
        state = {"source": source_identity, "started_ns": started_ns, "workspaces": workspace_roots}
        pending = checkpoint.with_suffix(".tmp")
        pending.write_text(json.dumps(state), encoding="utf-8")
        pending.replace(checkpoint)
        # The existing integrity command reads one shared index. Serialize
        # updates from zp runs even when their source checkpoints are independent.
        with (cache / "latest.lock").open("a") as index_lock:
            fcntl.flock(index_lock, fcntl.LOCK_EX)
            record_latest_archive(source, target, logger=logger)

    print(f"Created {target}")
    print(target, file=sys.stderr)
    return target
