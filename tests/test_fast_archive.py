"""Tests for src/fast_archive.py — timestamped parent-directory 7z archiving."""

import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from src.fast_archive import (
    build_archive_target,
    cache_file_path,
    find_archives_for_dir,
    get_latest_archive,
    record_latest_archive,
    run_fast_archive,
    run_fast_archive_test,
)

FIXED_NOW = datetime(2026, 7, 22, 23, 5, 30)
EXPECTED_STAMP = "2026-07-22_23-05-30"

# Skip the functional layer when 7z is unavailable (e.g. minimal CI image).
requires_7z = pytest.mark.skipif(
    shutil.which("7z") is None, reason="7z not installed on PATH"
)


@pytest.fixture(autouse=True)
def _isolate_cache(tmp_path, monkeypatch):
    """Point the archive cache at a throwaway dir so tests never touch ~/.cache."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg-cache"))


class TestBuildArchiveTarget:
    """Target path: parent directory, sortable timestamp prefix, no clobber."""

    def test_target_is_in_parent_directory(self, tmp_path):
        source = tmp_path / "projects" / "notes"
        source.mkdir(parents=True)

        target = build_archive_target(source, now=FIXED_NOW, exists=lambda _p: False)

        assert target.parent == source.parent
        assert target.name == f"{EXPECTED_STAMP}-notes.7z"

    def test_timestamp_prefix_sorts_chronologically(self, tmp_path):
        source = tmp_path / "notes"
        source.mkdir()

        earlier = build_archive_target(
            source, now=datetime(2026, 1, 2, 3, 4, 5), exists=lambda _p: False
        )
        later = build_archive_target(
            source, now=datetime(2026, 12, 31, 23, 59, 59), exists=lambda _p: False
        )

        # Lexical order == chronological order (year-first stamp).
        assert sorted([later.name, earlier.name]) == [earlier.name, later.name]

    def test_collision_appends_copy(self, tmp_path):
        source = tmp_path / "notes"
        source.mkdir()
        base_name = f"{EXPECTED_STAMP}-notes.7z"
        taken = {base_name}

        target = build_archive_target(
            source, now=FIXED_NOW, exists=lambda p: p.name in taken
        )

        assert target.name == f"{EXPECTED_STAMP}-notes-copy.7z"

    def test_collision_appends_copy_repeatedly(self, tmp_path):
        source = tmp_path / "notes"
        source.mkdir()
        taken = {
            f"{EXPECTED_STAMP}-notes.7z",
            f"{EXPECTED_STAMP}-notes-copy.7z",
        }

        target = build_archive_target(
            source, now=FIXED_NOW, exists=lambda p: p.name in taken
        )

        assert target.name == f"{EXPECTED_STAMP}-notes-copy-copy.7z"


class TestFindArchivesForDir:
    """Discovery matches this folder's archives (and copies) in the parent."""

    def test_matches_timestamped_archives_and_copies_only(self, tmp_path):
        source = tmp_path / "notes"
        source.mkdir()
        parent = source.parent
        wanted = [
            parent / f"{EXPECTED_STAMP}-notes.7z",
            parent / f"{EXPECTED_STAMP}-notes-copy.7z",
            parent / "2026-01-01_00-00-00-notes.7z",
        ]
        unrelated = [
            parent / f"{EXPECTED_STAMP}-other.7z",  # different folder
            parent / "notes.7z",  # no timestamp prefix
            parent / "readme.txt",
        ]
        for path in wanted + unrelated:
            path.write_text("x", encoding="utf-8")

        found = {p.name for p in find_archives_for_dir(source)}

        assert found == {p.name for p in wanted}


class TestRunFastArchive:
    """End-to-end archive + test against light files using the real 7z binary."""

    @requires_7z
    def test_archive_created_in_parent_and_tests_ok(self, tmp_path):
        source = tmp_path / "sample"
        source.mkdir()
        (source / "a.txt").write_text("hello", encoding="utf-8")
        (source / "nested").mkdir()
        (source / "nested" / "b.txt").write_text("world", encoding="utf-8")

        target = run_fast_archive(source)

        assert target.exists()
        assert target.parent == tmp_path  # parent of source
        assert target.name.endswith("-sample.7z")

        # Archive must not contain a copy of itself (it lives outside source).
        listing = subprocess.run(
            ["7z", "l", "-ba", str(target)],
            capture_output=True,
            text=True,
        )
        assert "a.txt" in listing.stdout
        assert target.name not in listing.stdout

        # The test command finds and verifies it.
        tested = run_fast_archive_test(source)
        assert tested == 1

    @requires_7z
    def test_second_run_does_not_overwrite(self, tmp_path, monkeypatch):
        source = tmp_path / "proj"
        source.mkdir()
        (source / "file.txt").write_text("data", encoding="utf-8")

        # Pin the timestamp so both runs would collide without the -copy guard.
        import src.fast_archive as fast_archive

        class _FixedDatetime:
            @staticmethod
            def now():
                return FIXED_NOW

        monkeypatch.setattr(fast_archive, "datetime", _FixedDatetime)

        first = run_fast_archive(source)
        second = run_fast_archive(source)

        assert first != second
        assert first.exists() and second.exists()
        assert second.name == f"{EXPECTED_STAMP}-proj-copy.7z"
        # The test command verifies the cached latest (the second run), one file.
        assert run_fast_archive_test(source) == 1

    def test_missing_7z_raises_clear_error(self, tmp_path, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda _name: None)
        with pytest.raises(FileNotFoundError, match="7z is not installed"):
            run_fast_archive(tmp_path)

    def test_exit_code_1_with_archive_present_succeeds(
        self, tmp_path, monkeypatch, capsys
    ):
        """7z exit 1 is a non-fatal warning (e.g. Scan WARNINGS); archive OK."""
        import src.fast_archive as fast_archive

        source = tmp_path / "projects"
        source.mkdir()
        (source / "file.txt").write_text("data", encoding="utf-8")

        def fake_run(cmd, *, cwd=None, check=False, capture_output=False, text=False, **_kw):
            # cmd is [exe, "a", "-mx=1", "-mmt=on", target, "."]
            # Simulate 7z writing the archive then exiting 1 (warnings only).
            archive_path = Path(cmd[-2])
            archive_path.write_bytes(b"7z-fake")
            return subprocess.CompletedProcess(
                cmd, 1, stdout="Scan WARNINGS: 2\n", stderr=""
            )

        monkeypatch.setattr(fast_archive, "_require_7z", lambda: "/usr/bin/7z")
        monkeypatch.setattr(fast_archive.subprocess, "run", fake_run)

        result = run_fast_archive(source)

        assert result.exists()
        assert result.parent == tmp_path
        assert result.name.endswith("-projects.7z")
        assert get_latest_archive(source) == result
        out = capsys.readouterr().out
        assert "Created" in out
        assert "warning" in out.lower() or "Warning" in out

    def test_exit_code_2_raises(self, tmp_path, monkeypatch):
        """Fatal 7z exit codes (>= 2) must still fail the archive run."""
        import src.fast_archive as fast_archive

        source = tmp_path / "projects"
        source.mkdir()
        (source / "file.txt").write_text("data", encoding="utf-8")

        def fake_run(cmd, **_kw):
            return subprocess.CompletedProcess(cmd, 2, stdout="", stderr="fatal")

        monkeypatch.setattr(fast_archive, "_require_7z", lambda: "/usr/bin/7z")
        monkeypatch.setattr(fast_archive.subprocess, "run", fake_run)

        with pytest.raises(subprocess.CalledProcessError) as exc:
            run_fast_archive(source)
        assert exc.value.returncode == 2
        assert get_latest_archive(source) is None

    def test_exit_code_1_without_archive_raises(self, tmp_path, monkeypatch):
        """Exit 1 with no archive file written is still a failure."""
        import src.fast_archive as fast_archive

        source = tmp_path / "projects"
        source.mkdir()
        (source / "file.txt").write_text("data", encoding="utf-8")

        def fake_run(cmd, **_kw):
            # Do not create the target archive.
            return subprocess.CompletedProcess(
                cmd, 1, stdout="Scan WARNINGS: 1\n", stderr=""
            )

        monkeypatch.setattr(fast_archive, "_require_7z", lambda: "/usr/bin/7z")
        monkeypatch.setattr(fast_archive.subprocess, "run", fake_run)

        with pytest.raises(subprocess.CalledProcessError) as exc:
            run_fast_archive(source)
        assert exc.value.returncode == 1
        assert get_latest_archive(source) is None


class TestLatestArchiveCache:
    """The latest archive is cached per directory and tested by name."""

    def test_cache_file_is_under_xdg_cache_home(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
        path = cache_file_path()
        assert path == tmp_path / "xdg" / "phrase-automation" / "fast_archive_latest.json"

    def test_record_and_get_roundtrip(self, tmp_path):
        source = tmp_path / "notes"
        source.mkdir()
        archive = tmp_path / "2026-07-22_23-05-30-notes.7z"

        assert get_latest_archive(source) is None
        record_latest_archive(source, archive)
        assert get_latest_archive(source) == archive

    def test_record_is_keyed_per_directory(self, tmp_path):
        a = tmp_path / "a"
        b = tmp_path / "b"
        a.mkdir()
        b.mkdir()
        record_latest_archive(a, tmp_path / "arc-a.7z")
        record_latest_archive(b, tmp_path / "arc-b.7z")

        assert get_latest_archive(a) == tmp_path / "arc-a.7z"
        assert get_latest_archive(b) == tmp_path / "arc-b.7z"

    def test_get_returns_none_for_unknown_dir(self, tmp_path):
        assert get_latest_archive(tmp_path / "never-archived") is None

    def test_corrupt_cache_is_ignored(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
        cache = cache_file_path()
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text("not json {{{", encoding="utf-8")
        # Must not raise; treated as empty and overwritten cleanly.
        assert get_latest_archive(tmp_path) is None
        record_latest_archive(tmp_path, tmp_path / "x.7z")
        assert get_latest_archive(tmp_path) == tmp_path / "x.7z"

    @requires_7z
    def test_test_uses_cached_archive_not_directory_scan(self, tmp_path):
        source = tmp_path / "notes"
        source.mkdir()
        (source / "a.txt").write_text("hi", encoding="utf-8")

        created = run_fast_archive(source)
        assert get_latest_archive(source) == created

        # An unrelated older archive in the parent must be ignored in favour of
        # the cached latest.
        stray = source.parent / "2020-01-01_00-00-00-notes.7z"
        shutil.copy(created, stray)

        assert run_fast_archive_test(source) == 1  # only the cached one

    @requires_7z
    def test_missing_cached_file_reports_and_falls_back(self, tmp_path, capsys):
        source = tmp_path / "notes"
        source.mkdir()
        (source / "a.txt").write_text("hi", encoding="utf-8")

        created = run_fast_archive(source)
        created.unlink()  # cached path now dangles

        # No other archives exist -> returns 0, and warns about the missing file.
        assert run_fast_archive_test(source) == 0
        out = capsys.readouterr().out
        assert "no longer exists" in out


class TestCliWiring:
    """The pa CLI exposes and dispatches the fast-archive subcommands."""

    @pytest.mark.parametrize("command", ["fast-archive", "fast-archive-test"])
    def test_parser_accepts_subcommand(self, command, monkeypatch):
        from src.cli import CLIArgumentsParser

        monkeypatch.setattr("sys.argv", ["pa", command])
        args = CLIArgumentsParser().parse()
        assert args.command == command

    def test_handle_fast_archive_delegates(self, monkeypatch):
        from src import cli

        called = {}

        def record_archive(*, logger=None, exclude_worktrees=False):
            called.update(logger=logger, exclude_worktrees=exclude_worktrees)

        monkeypatch.setattr(
            cli, "run_fast_archive", record_archive
        )
        cli.handle_fast_archive()
        assert called == {"logger": None, "exclude_worktrees": False}

    def test_handle_fast_archive_passes_worktree_exclusion(self, monkeypatch):
        from src import cli

        called = {}

        def record_archive(*, logger=None, exclude_worktrees=False):
            called.update(logger=logger, exclude_worktrees=exclude_worktrees)

        monkeypatch.setattr(cli, "run_fast_archive", record_archive)
        cli.handle_fast_archive(exclude_worktrees=True)

        assert called == {"logger": None, "exclude_worktrees": True}

    def test_handle_fast_archive_test_exits_when_none_found(self, monkeypatch):
        from src import cli

        monkeypatch.setattr(cli, "run_fast_archive_test", lambda logger=None: 0)
        with pytest.raises(SystemExit) as exc:
            cli.handle_fast_archive_test()
        assert exc.value.code == 1

    def test_handle_fast_archive_test_ok_when_found(self, monkeypatch):
        from src import cli

        monkeypatch.setattr(cli, "run_fast_archive_test", lambda logger=None: 2)
        cli.handle_fast_archive_test()  # should not raise
