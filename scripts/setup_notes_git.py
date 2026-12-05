#!/usr/bin/env python3
"""Provision local or GitHub-private storage for Phrase Automation notes.

Provisioning clones an already-existing private repository instead of
re-creating it, merges the full local ``notes.json`` document (priorities,
projects, deadlines, done/used history) into the repository without
duplicating notes, and commits the result locally. Nothing is ever pushed.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from src.debug_logger import DebugLogger
from src.notes.document_merge import merge_notes_documents
from src.notes.notes_store import NotesStore

LOGGER = DebugLogger()
SLUG_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?$")

def run(command: list[str], *, cwd: Path | None = None, capture: bool = False) -> str:
    """Run a setup command and return stripped stdout when requested."""
    LOGGER.info("setup_notes_git.py:run", command=" ".join(command))
    result = subprocess.run(command, cwd=cwd, text=True, capture_output=capture, check=False)
    if result.returncode:
        detail = result.stderr.strip() if capture else "command failed"
        raise RuntimeError(f"{' '.join(command)}: {detail}")
    return result.stdout.strip() if capture else ""


def write_config(path: Path, *, mode: str, repo_dir: Path, slug: str) -> None:
    """Atomically write installer-owned notes storage configuration."""
    path.parent.mkdir(parents=True, exist_ok=True)
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    auto_commit = "true" if "auto_commit=true" in old else "false"
    auto_push = "true" if "auto_push=true" in old and auto_commit == "true" else "false"
    auto_pull = "true" if "auto_pull=true" in old else "false"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        f"mode={mode}\nrepo_dir={repo_dir}\nrepo_slug={slug}\n"
        f"auto_commit={auto_commit}\nauto_push={auto_push}\nauto_pull={auto_pull}\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def setup_private_repo(slug: str, repo_dir: Path, fallback: Path, source_json: Path | None = None) -> str:
    """Create or clone a private GitHub repository without pushing anything.

    A repository that already exists is cloned into ``repo_dir`` (when there
    is no local checkout yet) and used as-is; a missing one is created
    ``--private``. Either way its visibility must report ``PRIVATE`` or setup
    refuses. The full local notes document (``source_json``) is then merged
    into the repository's ``notes.json`` without duplicating notes, and the
    result is committed locally only — the first push is a manual user
    decision, and every later automatic push re-verifies privacy.
    """
    if not SLUG_PATTERN.fullmatch(slug):
        raise ValueError("repository must be NAME or OWNER/NAME using safe GitHub characters")
    repo_exists = True
    try:
        visibility = run(["gh", "repo", "view", slug, "--json", "visibility", "--jq", ".visibility"], capture=True)
    except RuntimeError:
        repo_exists = False
        run(["gh", "repo", "create", slug, "--private", "--disable-issues", "--disable-wiki"])
        visibility = run(["gh", "repo", "view", slug, "--json", "visibility", "--jq", ".visibility"], capture=True)
    if visibility.upper() != "PRIVATE":
        raise RuntimeError("refusing setup: GitHub repository visibility is not PRIVATE")

    if repo_exists and not (repo_dir / ".git").is_dir():
        # The repository already lives on GitHub: pull it to this machine and
        # continue from its contents instead of re-initializing from scratch.
        repo_dir.parent.mkdir(parents=True, exist_ok=True)
        run(["gh", "repo", "clone", slug, str(repo_dir)])
    repo_dir.mkdir(parents=True, exist_ok=True)
    if not (repo_dir / ".git").is_dir():
        run(["git", "init", "-b", "master"], cwd=repo_dir)
    remote = run(["gh", "repo", "view", slug, "--json", "sshUrl", "--jq", ".sshUrl"], capture=True)
    remotes = run(["git", "remote"], cwd=repo_dir, capture=True).splitlines()
    run(["git", "remote", "set-url", "origin", remote] if "origin" in remotes else ["git", "remote", "add", "origin", remote], cwd=repo_dir)
    notes = repo_dir / "notes.json"
    NotesStore(
        path=notes,
        collection="current_notes",
        legacy_current_path=repo_dir / "notes.txt" if (repo_dir / "notes.txt").exists() else fallback,
        legacy_used_path=fallback.with_name("used_notes.txt"),
        logger=LOGGER,
    ).ensure_exists()
    if source_json is not None and source_json.exists() and source_json.resolve() != notes.resolve():
        # Merge the full local document so metadata (priority, projects,
        # deadlines, done/used history) survives instead of the bare text
        # lines the legacy migration produced.
        document = json.loads(notes.read_text(encoding="utf-8"))
        if merge_notes_documents(document, json.loads(source_json.read_text(encoding="utf-8"))):
            temporary = notes.with_suffix(".tmp")
            temporary.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
            temporary.replace(notes)
            LOGGER.info("setup_notes_git.py:setup_private_repo", merged_from=str(source_json))
    readme = repo_dir / "README.md"
    if not readme.exists():
        readme.write_text(
            "# Private Phrase Automation notes\n\nThis repository contains personal notes synchronized by Phrase Automation. Keep it private.\n",
            encoding="utf-8",
        )
    run(["git", "add", "--", "notes.json", "README.md"], cwd=repo_dir)
    staged = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=repo_dir, check=False)
    if staged.returncode == 1:
        run(["git", "commit", "-m", "Merge local notes into private storage"], cwd=repo_dir)
    elif staged.returncode != 0:
        raise RuntimeError("could not inspect staged notes changes")
    # Deliberately no push here: setup only prepares the local repository and
    # the verified-private remote. The first push is a manual user decision.
    return run(["gh", "repo", "view", slug, "--json", "nameWithOwner", "--jq", ".nameWithOwner"], capture=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("local", "git"), required=True)
    parser.add_argument("--repo", default="")
    parser.add_argument("--repo-dir", type=Path, required=True)
    parser.add_argument("--fallback", type=Path, required=True)
    parser.add_argument("--source-json", type=Path, default=None,
                        help="full local notes.json merged into the repository without duplicates")
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    slug = ""
    if args.mode == "git":
        try:
            slug = setup_private_repo(args.repo, args.repo_dir, args.fallback, args.source_json)
        except (ValueError, RuntimeError) as error:
            # Interactive installer surface: report the refusal reason cleanly
            # instead of a traceback, leaving any existing config untouched.
            LOGGER.warn("setup_notes_git.py:main", error=str(error))
            print(f"ERROR: {error}", file=sys.stderr)
            return 2
    write_config(args.config, mode=args.mode, repo_dir=args.repo_dir, slug=slug)
    if args.mode == "git":
        print(
            f"Configured private notes repository {slug} in {args.repo_dir}.\n"
            "Nothing has been pushed. When you are ready, publish the initial commit with:\n"
            f"  git -C {args.repo_dir} push --set-upstream origin HEAD"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
