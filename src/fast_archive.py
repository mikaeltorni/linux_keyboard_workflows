"""Fast 7z archiving of a working directory, invoked by the ``pa fast-archive``
CLI subcommand (wired to the §za / §zt / §zw hotkeys in ``default.json``).

The hotkeys type only the bare, keyboard-layout-safe strings ``pa fast-archive``,
``pa fast-archive-test``, and ``pa fast-archive-noworktrees`` — the keystroke
emitter cannot type ``$``, ``{`` or ``}`` on AltGr layouts, so every piece of
logic that needs shell variables, command substitution, timestamps, or collision
handling lives here in Python instead of an inline shell command.

Behavior:
    - The archive filename starts with a sortable timestamp
      (``YYYY-MM-DD_HH-MM-SS``) so archives list chronologically in any file
      manager, followed by the source folder name: ``<timestamp>-<folder>.7z``.
    - The archive is written one directory up (the parent of the directory being
      archived) — e.g. archiving ``~/projects/notes`` produces
      ``~/projects/<timestamp>-notes.7z``. Writing outside the compressed tree
      also means the archive can never embed itself.
    - Existing files are never overwritten: ``-copy`` is appended (repeatedly)
      until a free name is found.
    - Fast settings: LZMA2 at ``-mx=1``, non-solid (``-ms=off``) so many
      files compress in parallel, ``-mmt=<n>`` pinned to every CPU this
      process can use, and ``-mhc=off`` so 7z does not sit at 100%
      compressing the archive header after the files are already packed.
      The same ``-mmt`` is passed to ``7z t`` (``§zt``).
    - The exact archive path is cached per source directory under
      ``$XDG_CACHE_HOME/phrase-automation/`` so ``pa fast-archive-test`` verifies
      the precise file just created (by name) instead of rescanning the parent,
      falling back to a directory scan only when nothing is cached.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

# Timestamp format chosen so lexical sort == chronological sort (year first),
# with only filename-safe characters (no ':').
TIMESTAMP_FORMAT = "%Y-%m-%d_%H-%M-%S"

# Fastest 7z method that can actually occupy every core: LZMA2 at the
# fastest level, non-solid so each file is its own parallel job. Solid
# ``-mx=1`` (the old default) only keeps a handful of LZMA2 threads busy.
# Header compression is off: after the last file, 7z otherwise single-thread
# LZMA-compresses the entire file list and the progress bar sits at 100%
# "Creating archive" / header for a long time on large trees.
_FAST_COMPRESSION_FLAGS = ["-m0=lzma2", "-mx=1", "-ms=off", "-mhc=off"]


def max_7z_threads() -> int:
    """Return every CPU thread this process can use for 7z.

    Uses :func:`os.process_cpu_count` (affinity-aware) and falls back to
    :func:`os.cpu_count`. Unknown or zero counts become ``1``.
    """
    count = os.process_cpu_count() or os.cpu_count() or 1
    return max(1, int(count))


def thread_flags() -> list[str]:
    """Return the 7z ``-mmt`` switch pinned to :func:`max_7z_threads`."""
    return [f"-mmt={max_7z_threads()}"]


def fast_archive_flags() -> list[str]:
    """Return fastest parallel 7z flags: LZMA2, non-solid, no header compression.

    ``-mhc=off`` skips the post-data header-compression pass that otherwise
    freezes the progress bar at 100% on large directories.
    """
    return [*_FAST_COMPRESSION_FLAGS, *thread_flags()]


# Directory name skipped entirely by ``pa fast-archive-noworktrees`` / §zw.
# Both the directory itself and every nested path under it are excluded so a
# parent such as ``~/projects`` can be archived without its ``.worktrees`` tree.
_WORKTREES_DIR = ".worktrees"
_WORKTREES_EXCLUDE_FLAGS = (
    f"-x!{_WORKTREES_DIR}",
    f"-xr!{_WORKTREES_DIR}",
    f"-x!{_WORKTREES_DIR}/*",
)

# Timestamp prefix pattern used to recognise archives this tool produced.
_TIMESTAMP_PREFIX = r"\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}-"


def cache_file_path() -> Path:
    """Return the JSON cache recording the latest archive per source directory.

    Stored under ``$XDG_CACHE_HOME`` (default ``~/.cache``) so it never touches
    project or notes data. The file maps an absolute source directory to the
    absolute path of the most recent archive created for it, letting
    ``pa fast-archive-test`` verify exactly the file ``pa fast-archive`` produced
    instead of rescanning the directory.
    """
    cache_home = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache_home) / "phrase-automation" / "fast_archive_latest.json"


def _read_cache(path: Path) -> dict[str, str]:
    """Load the cache mapping, returning an empty dict on any read/parse error."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def record_latest_archive(source_dir: Path, archive_path: Path, *, logger=None) -> None:
    """Persist ``archive_path`` as the latest archive for ``source_dir``.

    Best-effort: cache write failures are logged but never abort archiving.
    """
    key = str(source_dir.resolve())
    cache_path = cache_file_path()
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache = _read_cache(cache_path)
        cache[key] = str(archive_path)
        cache_path.write_text(json.dumps(cache, indent=2), encoding="utf-8")
        _log(
            logger,
            "fast_archive.py_record_latest_archive",
            source_dir=key,
            archive_path=str(archive_path),
        )
    except OSError as error:
        _log(
            logger,
            "fast_archive.py_record_latest_archive_failed",
            source_dir=key,
            error=str(error),
        )


def get_latest_archive(source_dir: Path) -> Path | None:
    """Return the cached latest archive path for ``source_dir``, if recorded.

    Returns ``None`` when nothing is cached for the directory; the returned path
    may or may not still exist on disk (the caller decides how to react).
    """
    key = str(source_dir.resolve())
    cached = _read_cache(cache_file_path()).get(key)
    return Path(cached) if cached else None


def _log(logger, event: str, **fields) -> None:
    """Best-effort structured log through the shared logger, if present."""
    if logger is not None:
        logger.info(event, **fields)


def build_archive_target(
    source_dir: Path,
    *,
    now: datetime | None = None,
    exists: "callable[[Path], bool]" = Path.exists,
) -> Path:
    """Return the collision-free archive path in the parent of ``source_dir``.

    Args:
        source_dir: Directory that will be archived.
        now: Timestamp source; defaults to :func:`datetime.now`. Injectable for
            deterministic tests.
        exists: Predicate used to detect an existing target; injectable so tests
            can simulate collisions without touching the filesystem.

    Returns:
        ``<parent>/<timestamp>-<folder>.7z``, with ``-copy`` appended before the
        extension as many times as needed to avoid clobbering an existing file.
    """
    source_dir = source_dir.resolve()
    folder_name = source_dir.name
    parent_dir = source_dir.parent
    timestamp = (now or datetime.now()).strftime(TIMESTAMP_FORMAT)

    stem = f"{timestamp}-{folder_name}"
    target = parent_dir / f"{stem}.7z"
    while exists(target):
        stem = f"{stem}-copy"
        target = parent_dir / f"{stem}.7z"
    return target


def find_archives_for_dir(source_dir: Path) -> list[Path]:
    """Return archives in the parent directory produced for ``source_dir``.

    Matches ``<timestamp>-<folder>.7z`` and its ``-copy`` variants, sorted so the
    newest (lexically greatest timestamp) comes last.
    """
    source_dir = source_dir.resolve()
    folder_name = source_dir.name
    parent_dir = source_dir.parent
    pattern = re.compile(
        rf"^{_TIMESTAMP_PREFIX}{re.escape(folder_name)}(-copy)*\.7z$"
    )
    matches = [
        entry
        for entry in parent_dir.iterdir()
        if entry.is_file() and pattern.match(entry.name)
    ]
    return sorted(matches, key=lambda path: path.name)


def _require_7z() -> str:
    """Return the 7z executable path or raise a clear error."""
    executable = shutil.which("7z")
    if executable is None:
        raise FileNotFoundError(
            "7z is not installed or not on PATH; install p7zip-full (e.g. "
            "'sudo apt install p7zip-full')."
        )
    return executable


# 7-Zip exit codes: 0 = OK, 1 = warning (non-fatal; some files may be skipped
# e.g. locked/unreadable during "Scan WARNINGS"), 2+ = fatal error.
_7Z_WARNING_EXIT = 1


def _raise_7z_failure(
    result: subprocess.CompletedProcess,
    *,
    target: Path,
    reason: str,
) -> None:
    """Raise CalledProcessError with context for a failed 7z invocation.

    Args:
        result: Completed process from ``subprocess.run`` (check=False).
        target: Intended archive path (included in the error message).
        reason: Short human-readable failure reason for logs/messages.
    """
    detail_parts = [reason, f"target={target}", f"returncode={result.returncode}"]
    stdout = (result.stdout or "").strip()
    stderr = (result.stderr or "").strip()
    if stdout:
        detail_parts.append(f"stdout={stdout[:500]}")
    if stderr:
        detail_parts.append(f"stderr={stderr[:500]}")
    raise subprocess.CalledProcessError(
        result.returncode,
        result.args,
        output=result.stdout,
        stderr=result.stderr or "\n".join(detail_parts),
    )


def _check_7z_create_result(
    result: subprocess.CompletedProcess,
    *,
    target: Path,
    logger=None,
) -> None:
    """Interpret 7z create exit codes: accept warnings when the archive exists.

    Args:
        result: Completed process from the ``7z a`` invocation.
        target: Expected archive path that 7z should have written.
        logger: Optional shared logger for diagnostics.

    Raises:
        subprocess.CalledProcessError: On fatal exit codes, or exit 1 when no
            archive file was produced.
    """
    code = result.returncode
    if code == 0:
        return
    if code == _7Z_WARNING_EXIT:
        if target.is_file():
            # Non-fatal: typically unreadable/locked files while scanning a large
            # tree. Archive was written; some entries may have been omitted.
            snippet = ((result.stdout or "") + (result.stderr or "")).strip()
            snippet = snippet[:800] if snippet else "(no 7z output captured)"
            _log(
                logger,
                "fast_archive.py_7z_warning",
                target=str(target),
                returncode=code,
                output=snippet,
            )
            print(
                f"Warning: 7z finished with non-fatal warnings (exit {code}); "
                f"archive exists. Some files may have been skipped.\n{snippet}"
            )
            return
        _raise_7z_failure(
            result,
            target=target,
            reason="7z reported warnings but no archive file was created",
        )
    _raise_7z_failure(
        result,
        target=target,
        reason="7z failed with a fatal exit code",
    )


def run_fast_archive(
    source_dir: Path | None = None,
    *,
    exclude_worktrees: bool = False,
    logger=None,
) -> Path:
    """Create a fast 7z archive of ``source_dir`` in its parent directory.

    Args:
        source_dir: Directory to archive; defaults to the current working
            directory (the terminal's cwd when the hotkey fires).
        exclude_worktrees: When True (``pa fast-archive-noworktrees`` / §zw),
            omit the ``.worktrees`` directory and everything under it. ``za``
            keeps this False so it still archives every folder.
        logger: Optional shared logger for diagnostics.

    Returns:
        Path to the archive that was created.

    Raises:
        FileNotFoundError: If 7z is unavailable.
        subprocess.CalledProcessError: If the 7z run fails fatally, or exits
            with a warning code but produces no archive file. Exit code 1 with
            a present archive is treated as success (non-fatal warnings such as
            scan warnings on locked/unreadable files).
    """
    source_dir = (source_dir or Path.cwd()).resolve()
    executable = _require_7z()
    target = build_archive_target(source_dir)
    exclude_flags = list(_WORKTREES_EXCLUDE_FLAGS) if exclude_worktrees else []
    flags = fast_archive_flags()
    threads = max_7z_threads()

    _log(
        logger,
        "fast_archive.py_run_fast_archive",
        source_dir=str(source_dir),
        target=str(target),
        exclude_worktrees=exclude_worktrees,
        exclude_flags=exclude_flags,
        threads=threads,
        flags=flags,
    )
    extra = f" (excluding {_WORKTREES_DIR})" if exclude_worktrees else ""
    print(f"Archiving {source_dir} -> {target}{extra} [{threads} threads]")
    # Archive the directory contents (".") from inside source_dir; the target
    # lives in the parent, so it is never included in itself.
    # check=False: 7z exit 1 means non-fatal warnings (e.g. Scan WARNINGS on
    # large trees); only fail when the archive is missing or exit >= 2.
    # Leave stdout/stderr uncaptured so progress streams on large trees.
    result = subprocess.run(
        [executable, "a", *flags, *exclude_flags, str(target), "."],
        cwd=source_dir,
        check=False,
    )
    _check_7z_create_result(result, target=target, logger=logger)
    print(f"Created {target}")
    # Remember exactly this archive so `pa fast-archive-test` can verify it by
    # name instead of rescanning the parent directory.
    record_latest_archive(source_dir, target, logger=logger)
    return target


def run_fast_archive_test(source_dir: Path | None = None, *, logger=None) -> int:
    """Integrity-test the archive(s) produced for ``source_dir``.

    Prefers the cached latest archive (the exact file the most recent
    ``pa fast-archive`` created) and tests just that one by name. Falls back to
    scanning the parent directory for ``<timestamp>-<folder>.7z`` (and ``-copy``
    variants) only when nothing is cached — e.g. archives made before caching
    existed.

    Args:
        source_dir: Directory whose archive to test; defaults to the current
            working directory.
        logger: Optional shared logger for diagnostics.

    Returns:
        Number of archives tested. ``0`` means none were found.
    """
    source_dir = (source_dir or Path.cwd()).resolve()
    executable = _require_7z()
    threads = max_7z_threads()
    mmt_flags = thread_flags()

    cached = get_latest_archive(source_dir)
    if cached is not None:
        if cached.exists():
            _log(
                logger,
                "fast_archive.py_run_fast_archive_test",
                source_dir=str(source_dir),
                cached_archive=str(cached),
                origin="cache",
                threads=threads,
            )
            print(f"Testing cached latest archive: {cached} [{threads} threads]")
            subprocess.run([executable, "t", *mmt_flags, str(cached)], check=True)
            return 1
        # Cached but the file is gone — say so clearly rather than silently
        # falling back to an unrelated archive.
        print(f"Cached latest archive no longer exists: {cached}")

    archives = find_archives_for_dir(source_dir)
    _log(
        logger,
        "fast_archive.py_run_fast_archive_test",
        source_dir=str(source_dir),
        archive_count=len(archives),
        origin="scan",
        threads=threads,
    )
    if not archives:
        print(f"No archives found for '{source_dir.name}' in {source_dir.parent}")
        return 0

    for archive in archives:
        print(f"Testing {archive} [{threads} threads]")
        subprocess.run([executable, "t", *mmt_flags, str(archive)], check=True)
    return len(archives)
