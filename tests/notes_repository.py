"""A real private notes repository with a remote, for synchronization tests."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from src.notes.git_sync import NotesGitConfig


def wait_for(path: Path) -> None:
    """Wait until a file appears.

    Parameters: path - expected file.
    Returns: None.
    """
    print(f"path={path}")
    limit = time.monotonic() + 5
    while not path.exists():
        assert time.monotonic() < limit, f"{path} never appeared"
        time.sleep(0.01)
    print(None)


class NotesRepository:
    """A checkout, its remote, and a stand-in for GitHub's command line."""

    def __init__(self, folder: Path, monkeypatch, visibility: str = "PRIVATE"):
        """Create a published checkout with an empty notes document.

        Parameters: self - new repository; folder - empty parent folder;
            monkeypatch - environment override; visibility - GitHub's answer.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} folder={folder} monkeypatch={monkeypatch} visibility={visibility}")
        self.remote, self.local = folder / "remote.git", folder / "local"
        programs = folder / "programs"
        programs.mkdir()
        (programs / "gh").write_text(f"#!/bin/sh\necho {visibility}\n", encoding="utf-8")
        (programs / "gh").chmod(0o755)
        monkeypatch.setenv("PATH", f"{programs}:{os.environ['PATH']}")
        for role in ("AUTHOR", "COMMITTER"):
            monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
            monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.invalid")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "master", str(self.remote)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "master", str(self.local)], check=True)
        self.git("remote", "add", "origin", str(self.remote))
        self.write()
        self.git("add", "notes.json")
        self.git("commit", "-qm", "base")
        self.git("push", "-qu", "origin", "master")
        print(None)

    def git(self, *arguments: str) -> str:
        """Run Git in the checkout.

        Parameters: self - repository; arguments - Git operands.
        Returns: trimmed standard output.
        """
        print(f"self={self} arguments={arguments}")
        result = subprocess.run(
            ["git", *arguments], cwd=self.local, text=True, capture_output=True, check=True,
        ).stdout.strip()
        print(result)
        return result

    def write(self, *texts: str) -> None:
        """Replace the notes document without committing it.

        Parameters: self - repository; texts - notes to store.
        Returns: None.
        """
        print(f"self={self} texts={texts}")
        notes = [{"id": text, "text": text} for text in texts]
        document = {"version": 1, "current_notes": notes, "used_notes": [], "projects": []}
        (self.local / "notes.json").write_text(json.dumps(document), encoding="utf-8")
        print(None)

    def subjects(self, revision: str = "master") -> list[str]:
        """List commits made after the first one.

        Parameters: self - repository; revision - branch to list.
        Returns: commit subjects, newest first.
        """
        print(f"self={self} revision={revision}")
        result = self.git("log", "--format=%s", revision).splitlines()[:-1]
        print(result)
        return result

    def remote_commits(self) -> list[str]:
        """List the commits that the remote has.

        Parameters: self - repository.
        Returns: commit IDs, oldest first.
        """
        print(f"self={self}")
        result = subprocess.run(
            ["git", "rev-list", "--reverse", "master"],
            cwd=self.remote, text=True, capture_output=True, check=True,
        ).stdout.split()
        print(result)
        return result

    def published(self) -> bool:
        """Compare the remote with the checkout.

        Parameters: self - repository.
        Returns: True when the remote has the latest commit.
        """
        print(f"self={self}")
        result = self.git("ls-remote", "origin", "refs/heads/master").split()[0] == self.git("rev-parse", "HEAD")
        print(result)
        return result

    def config(self, auto_commit: bool = True, auto_push: bool = True) -> NotesGitConfig:
        """Describe this repository to the synchronizer.

        Parameters: self - repository; auto_commit - commit changes; auto_push - push commits.
        Returns: the settings.
        """
        print(f"self={self} auto_commit={auto_commit} auto_push={auto_push}")
        result = NotesGitConfig("git", self.local, "owner/notes", auto_commit, auto_push)
        print(result)
        return result

    def pause_commits(self) -> tuple[Path, Path]:
        """Make every commit wait, so a test can act during one.

        Parameters: self - repository.
        Returns: a file that appears when a commit starts, and one that lets commits finish.
        """
        print(f"self={self}")
        started, finish = self.local.parent / "started", self.local.parent / "finish"
        hook = self.local / ".git" / "hooks" / "pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(
            f"#!/bin/sh\ntouch '{started}'\n"
            f"for _ in $(seq 500); do [ -e '{finish}' ] && exit 0; sleep 0.02; done\nexit 1\n",
            encoding="utf-8",
        )
        hook.chmod(0o755)
        print((started, finish))
        return started, finish
