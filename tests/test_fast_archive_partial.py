"""Exercise the configured partial-backup CLI against isolated real 7z archives."""

import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("7z") is None, reason="7z not installed")
PROJECT = Path(__file__).resolve().parents[1]


def run_pa(source, cache, *args, path=None):
    """Invoke the pa entrypoint from a temporary source directory.

    Parameters: source - working directory; cache - isolated cache; args - CLI tokens;
        path - optional executable search path for the 7z failure case.
    Returns: completed CLI process with its captured output.
    """
    print(f"source={source}, cache={cache}, args={args}, path={path}")
    env = {
        **os.environ,
        "PYTHONPATH": str(PROJECT),
        "XDG_CACHE_HOME": str(cache),
        "PHRASE_AUTOMATION_PROJECT_DIR": str(PROJECT),
        "PHRASE_AUTOMATION_CONFIG_DIR": str(cache.parent / "config"),
        "PHRASE_AUTOMATION_DEBUG": "",
    }
    if path is not None:
        env["PATH"] = str(path)
    result = subprocess.run(
        [sys.executable, "-c", "from src.app import main; main()", *args],
        cwd=source,
        env=env,
        text=True,
        capture_output=True,
        timeout=30,
    )
    print(result)
    return result


def write_files(source, files):
    """Create example files in a temporary backup source.

    Parameters: source - isolated source directory; files - relative paths and text payloads.
    Returns: None.
    """
    print(f"source={source}, files={files}")
    for relative, contents in files.items():
        file = source / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(contents, encoding="utf-8")
    print(None)


def archived_files(archive, destination):
    """Check archive integrity and return its extracted file contents.

    Parameters: archive - real 7z created by pa; destination - fresh extraction directory.
    Returns: extracted relative file paths mapped to contents.
    """
    print(f"archive={archive}, destination={destination}")
    subprocess.run(["7z", "t", str(archive)], check=True, capture_output=True, timeout=30)
    subprocess.run(
        ["7z", "x", f"-o{destination}", str(archive)],
        check=True,
        capture_output=True,
        timeout=30,
    )
    result = {
        file.relative_to(destination).as_posix(): file.read_text(encoding="utf-8")
        for file in destination.rglob("*") if file.is_file()
    }
    print(result)
    return result


def test_zp_backs_up_full_then_only_changed_folders(tmp_path):
    """Verify full and incremental backups through the configured zp command.

    Parameters: tmp_path - isolated sources, cache, archive, and extraction directories.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    bindings = json.loads((PROJECT / "default.json").read_text(encoding="utf-8"))["bindings"]
    matches = [item for item in bindings if item.get("sequence") == "zp"]
    assert len(matches) == 1, "§zp must be configured once"
    binding = matches[0]
    assert binding["action"] == "type_command"
    assert binding["command"] == "pa fast-archive-partial"
    assert binding["append_enter"] is True
    command = binding["command"].split()[1]

    source = tmp_path / "projects"
    cache = tmp_path / "cache"
    baseline = {
        "top.txt": "root file",
        "steady/main.txt": "unchanged project",
        "active/nested/main.txt": "original",
        "active/retained.txt": "include the whole active project",
        ".workspaces/steady/settings": "unchanged workspace",
        ".workspaces/active/nested/task": "original workspace",
        ".workspaces/active/keep": "include the whole active workspace",
        ".workspaces/active/remove": "will be removed",
        ".worktrees/steady/task": "unchanged worktree",
        ".worktrees/active/task": "original worktree",
    }
    write_files(source, baseline)
    (source / "empty").mkdir()
    (source / ".workspaces" / "empty").mkdir()

    rejected = run_pa(source, cache, command, "unexpected")
    assert rejected.returncode == 2
    assert "unrecognized arguments: unexpected" in rejected.stderr
    assert list(tmp_path.glob("*.7z")) == []
    assert not cache.exists()

    first = run_pa(source, cache, command)
    assert first.returncode == 0, first.stderr
    full, = tmp_path.glob("*.7z")
    assert archived_files(full, tmp_path / "first") == baseline
    assert (tmp_path / "first" / "empty").is_dir()
    assert (tmp_path / "first" / ".workspaces" / "empty").is_dir()
    checkpoint, = (cache / "phrase-automation" / "zip-partial").glob("*.json")
    timestamp = json.loads(checkpoint.read_text(encoding="utf-8"))["started_ns"]
    assert isinstance(timestamp, int) and timestamp > 0

    modified = {
        "active/nested/main.txt": "changed project",
        ".workspaces/active/nested/task": "changed workspace",
        ".worktrees/active/task": "changed worktree",
        ".workspaces/-new [task]/settings": "new workspace",
        "new-root.txt": "new standalone file",
    }
    write_files(source, modified)
    os.utime(source / "active/nested/main.txt", ns=(0, 0))
    (source / ".workspaces/active/remove").unlink()

    second = run_pa(source, cache, command)
    assert second.returncode == 0, second.stderr
    partial, = set(tmp_path.glob("*.7z")) - {full}
    expected = {
        **modified,
        "active/retained.txt": baseline["active/retained.txt"],
        ".workspaces/active/keep": baseline[".workspaces/active/keep"],
    }
    assert archived_files(partial, tmp_path / "second") == expected
    assert not (tmp_path / "second" / ".workspaces" / "steady").exists()
    assert not (tmp_path / "second" / "steady").exists()
    integrity = run_pa(source, cache, "fast-archive-test")
    assert integrity.returncode == 0
    assert f"Testing cached latest archive: {partial}" in integrity.stdout
    assert json.loads(checkpoint.read_text(encoding="utf-8"))["started_ns"] > timestamp

    third = run_pa(source, cache, command)
    assert third.returncode == 0, third.stderr
    assert "No changes" in third.stdout
    assert set(tmp_path.glob("*.7z")) == {full, partial}

    independent = tmp_path / "elsewhere" / "projects"
    write_files(independent, {"first.txt": "independent first run"})
    other = run_pa(independent, cache, command)
    assert other.returncode == 0, other.stderr
    other_archive, = independent.parent.glob("*.7z")
    assert archived_files(other_archive, tmp_path / "independent") == {
        "first.txt": "independent first run"
    }
    print(None)


def test_zp_retries_changes_after_7z_warning(tmp_path):
    """Ensure an incomplete archive cannot advance or replace a successful backup.

    Parameters: tmp_path - isolated source, cache, archives and warning executable.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    source = tmp_path / "projects"
    cache = tmp_path / "cache"
    command = "fast-archive-partial"
    write_files(source, {"project/file": "initial"})
    first = run_pa(source, cache, command)
    assert first.returncode == 0, first.stderr
    full, = tmp_path.glob("*.7z")
    first_bytes = full.read_bytes()
    checkpoint, = (cache / "phrase-automation" / "zip-partial").glob("*.json")
    checkpoint_bytes = checkpoint.read_bytes()

    write_files(source, {"project/file": "updated"})
    bin_path = tmp_path / "bin"
    bin_path.mkdir()
    fake = bin_path / "7z"
    fake.write_text(
        '#!/bin/bash\nfor arg in "$@"; do\n'
        '  if [[ "$arg" == /*.7z ]]; then printf broken > "$arg"; fi\n'
        'done\nexit 1\n',
        encoding="utf-8",
    )
    fake.chmod(0o755)

    failed = run_pa(source, cache, command, path=bin_path)
    assert failed.returncode != 0
    assert set(tmp_path.glob("*.7z")) == {full}
    assert full.read_bytes() == first_bytes
    assert checkpoint.read_bytes() == checkpoint_bytes
    retried = run_pa(source, cache, command)
    assert retried.returncode == 0, retried.stderr
    partial, = set(tmp_path.glob("*.7z")) - {full}
    assert archived_files(partial, tmp_path / "retry") == {"project/file": "updated"}
    print(None)


def test_zp_backs_up_deletion_only_workspace_with_cache_inside_source(tmp_path):
    """Verify removals inside a workspace and ignore cache bookkeeping.

    Parameters: tmp_path - isolated source and outside extraction directories.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    source = tmp_path / "projects"
    cache = source / ".cache"
    command = "fast-archive-partial"
    kept = {".workspaces/edit/keep.txt": "keep in next backup"}
    baseline = {
        **kept,
        ".workspaces/edit/nested/remove.txt": "remove from next backup",
        ".workspaces/steady/main.txt": "untouched workspace",
        ".cache/keep.txt": "unrelated data in cache directory",
    }
    write_files(source, baseline)
    first = run_pa(source, cache, command)
    assert first.returncode == 0, first.stderr
    full, = tmp_path.glob("*.7z")
    assert archived_files(full, tmp_path / "first") == baseline

    (source / ".workspaces/edit/nested/remove.txt").unlink()
    next_run = run_pa(source, cache, command)
    assert next_run.returncode == 0, next_run.stderr
    partial, = set(tmp_path.glob("*.7z")) - {full}
    assert archived_files(partial, tmp_path / "second") == kept
    assert (tmp_path / "second/.workspaces/edit/nested").is_dir()

    unchanged = run_pa(source, cache, command)
    assert unchanged.returncode == 0, unchanged.stderr
    assert "No changes" in unchanged.stdout
    assert set(tmp_path.glob("*.7z")) == {full, partial}
    print(None)


def test_zp_concurrent_first_runs_share_one_checkpoint(tmp_path):
    """Verify two independent CLI invocations publish one first backup.

    Parameters: tmp_path - isolated sources, shared cache and extraction directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    source = tmp_path / "projects"
    cache = tmp_path / "cache"
    files = {".workspaces/example/file.txt": "first backup"}
    write_files(source, files)

    with ThreadPoolExecutor(max_workers=2) as executor:
        runs = [
            executor.submit(run_pa, source, cache, "fast-archive-partial")
            for _ in range(2)
        ]
        results = [run.result() for run in runs]

    assert all(result.returncode == 0 for result in results)
    assert sum("No changes" in result.stdout for result in results) == 1
    full, = tmp_path.glob("*.7z")
    assert archived_files(full, tmp_path / "first") == files
    print(None)
