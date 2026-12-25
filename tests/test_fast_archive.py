"""Public behavior of ``pa fast-archive`` and its test command."""

import json
import re
import shutil
import subprocess

import pytest

from tests.native_tools import run_pa, tool

requires_7z = pytest.mark.skipif(shutil.which("7z") is None, reason="7z not installed")
STAMP = r"\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d"


def make_source(tmp_path, name="notes"):
    """Create a small source directory with a worktree folder.

    Parameters: tmp_path - test directory; name - source folder name.
    Returns: the source path.
    """
    print(f"tmp_path={tmp_path}, name={name}")
    source = tmp_path / "projects" / name
    (source / "nested").mkdir(parents=True)
    (source / "a.txt").write_text("hello", encoding="utf-8")
    (source / "nested" / "b.txt").write_text("world", encoding="utf-8")
    (source / ".worktrees" / "task").mkdir(parents=True)
    (source / ".worktrees" / "task" / "wt.txt").write_text("tree", encoding="utf-8")
    print(source)
    return source


def fake_7z(tmp_path, code, create=True):
    """Create a 7z stand-in with a chosen exit code.

    Parameters: tmp_path - test directory; code - exit status; create - write the archive.
    Returns: a PATH value that finds the stand-in first.
    """
    print(f"tmp_path={tmp_path}, code={code}, create={create}")
    folder = tmp_path / "fake-bin"
    folder.mkdir()
    program = folder / "7z"
    write = 'case "$arg" in *.7z) echo data > "$arg";; esac' if create else ":"
    program.write_text(f'#!/bin/sh\nfor arg in "$@"; do {write}; done\nexit {code}\n')
    program.chmod(0o755)
    result = f"{folder}:/usr/bin:/bin"
    print(result)
    return result


@requires_7z
@pytest.mark.parametrize(
    ("command", "has_worktrees"),
    [("fast-archive", True), ("fast-archive-noworktrees", False)],
)
def test_archive_is_written_beside_source_and_verified(tmp_path, command, has_worktrees):
    """Create, list, remember and test one archive.

    Parameters: tmp_path - test directory; command - archive command; has_worktrees -
        whether .worktrees belongs in it.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, command={command}, has_worktrees={has_worktrees}")
    source, cache = make_source(tmp_path), tmp_path / "cache"
    created = run_pa(source, cache, command)
    assert created.returncode == 0, created.stderr
    (archive,) = source.parent.glob("*.7z")
    assert re.fullmatch(rf"{STAMP}-notes\.7z", archive.name)
    assert f"Created {archive}" in created.stdout
    assert ("(excluding .worktrees)" in created.stdout) is not has_worktrees
    listing = subprocess.run(
        ["7z", "l", "-ba", str(archive)], text=True, capture_output=True, check=True
    ).stdout
    assert "a.txt" in listing and "nested/b.txt" in listing
    assert ("wt.txt" in listing) is has_worktrees
    index = json.loads((cache / "phrase-automation" / "fast_latest_archive.json").read_text())
    assert index == {str(source): str(archive)}
    tested = run_pa(source, cache, "fast-archive-test")
    assert tested.returncode == 0, tested.stderr
    assert f"Testing cached latest archive: {archive}" in tested.stdout
    print(None)


def test_runs_in_the_same_second_do_not_overwrite(tmp_path):
    """Keep every archive when several start together.

    Parameters: tmp_path - test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    source, path = make_source(tmp_path), fake_7z(tmp_path, 0)
    for _ in range(4):
        assert run_pa(source, tmp_path / "cache", "fast-archive", path=path).returncode == 0
    names = [item.name for item in source.parent.glob("*.7z")]
    assert len(names) == 4
    assert all(re.fullmatch(rf"{STAMP}-notes(-copy)*\.7z", name) for name in names)
    print(None)


@pytest.mark.parametrize(
    ("code", "create", "expected", "message"),
    [
        (1, True, 0, "Some files may have been skipped"),
        (1, False, 1, "no archive file was created"),
        (2, True, 1, "fatal exit code"),
    ],
)
def test_7z_exit_codes(tmp_path, code, create, expected, message):
    """Accept warnings only with an archive, and never remember a failed one.

    Parameters: tmp_path - test directory; code - 7z status; create - archive written;
        expected - pa status; message - required explanation.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, code={code}, create={create}, expected={expected}, message={message}")
    source, cache = make_source(tmp_path), tmp_path / "cache"
    result = run_pa(source, cache, "fast-archive", path=fake_7z(tmp_path, code, create))
    assert result.returncode == expected
    assert message in result.stdout + result.stderr
    index = cache / "phrase-automation" / "fast_latest_archive.json"
    assert index.exists() is (expected == 0)
    print(None)


@pytest.mark.parametrize("command", ["fast-archive", "fast-archive-partial", "fast-archive-test"])
def test_missing_7z_explains_installation(tmp_path, command):
    """Name the package when 7z is absent.

    Parameters: tmp_path - test directory; command - archive command.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, command={command}")
    result = run_pa(make_source(tmp_path), tmp_path / "cache", command, path=str(tmp_path))
    assert result.returncode == 1
    assert "7z is not installed" in result.stderr
    print(None)


@requires_7z
def test_test_command_falls_back_to_scanning(tmp_path):
    """Survive a damaged cache, then a removed archive, then no archives.

    Parameters: tmp_path - test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    source, cache = make_source(tmp_path), tmp_path / "cache"
    assert run_pa(source, cache, "fast-archive").returncode == 0
    (archive,) = source.parent.glob("*.7z")
    index = cache / "phrase-automation" / "fast_latest_archive.json"
    remembered = index.read_text()
    index.write_text("not json {{{")
    unrelated = source.parent / "2026-01-01_00-00-00-other.7z"
    unrelated.write_text("not an archive")
    scanned = run_pa(source, cache, "fast-archive-test")
    assert scanned.returncode == 0, scanned.stderr
    assert f"Testing {archive}" in scanned.stdout
    index.write_text(remembered)
    archive.unlink()
    missing = run_pa(source, cache, "fast-archive-test")
    assert missing.returncode == 1
    assert "no longer exists" in missing.stdout
    assert "No archives found for 'notes'" in missing.stdout
    print(None)


@requires_7z
def test_test_command_reports_a_damaged_archive(tmp_path):
    """Exit nonzero when 7z rejects the remembered archive.

    Parameters: tmp_path - test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    source, cache = make_source(tmp_path), tmp_path / "cache"
    assert run_pa(source, cache, "fast-archive").returncode == 0
    (archive,) = source.parent.glob("*.7z")
    archive.write_bytes(b"damaged")
    result = run_pa(source, cache, "fast-archive-test")
    assert result.returncode == 1
    assert "integrity test failed" in result.stderr
    print(None)


def test_other_commands_reach_python_unchanged(tmp_path):
    """Hand commands, arguments and exit status to the Python application.

    Parameters: tmp_path - test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    folder = tmp_path / "python-first"
    folder.mkdir()
    program = folder / "pa-python"
    program.write_text('#!/bin/sh\nprintf "%s|" "$@"\nexit 7\n')
    program.chmod(0o755)
    result = subprocess.run(
        [str(tool("pa")), "note-add", "two words", "", "å"],
        env={"PATH": f"{folder}:/usr/bin:/bin"}, text=True, capture_output=True,
    )
    assert (result.returncode, result.stdout) == (7, "note-add|two words||å|")
    print(None)
