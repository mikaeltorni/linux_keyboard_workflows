"""Public behavior of `kbw-setup notes-storage`, with a stand-in `gh` and real Git."""

import copy
import json
import os
import random
import subprocess

import pytest

from src.notes.document_merge import merge_notes_documents
from src.notes.notes_store import NotesStore
from tests.native_tools import PROJECT, example, tool
from tests.notes_documents import CURRENT_VERSION, document_for, note_for

GH = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$GH_LOG"
case "$1 $2" in
  "repo create") touch "$GH_STATE/exists" ;;
  "repo clone") git clone -q "$GH_STATE/remote" "$4" ;;
  "repo view")
    [[ -e "$GH_STATE/exists" ]] || { echo "not found" >&2; exit 1; }
    case "$5" in
      visibility) echo "${GH_VISIBILITY:-PRIVATE}" ;;
      sshUrl) echo git@github.com:owner/notes.git ;;
      nameWithOwner) echo owner/notes ;;
    esac ;;
esac
"""


@pytest.fixture
def setup(tmp_path, monkeypatch):
    """Provide the command with isolated Git, GitHub and settings.

    Parameters: tmp_path - isolated folder; monkeypatch - environment override.
    Returns: a function running the command with extra options.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    programs = tmp_path / "bin"
    programs.mkdir()
    (programs / "gh").write_text(GH, encoding="utf-8")
    (programs / "gh").chmod(0o755)
    remote = tmp_path / "remote"
    settings = {"PATH": f"{programs}:{os.environ['PATH']}", "GH_LOG": tmp_path / "gh.log", "GH_STATE": tmp_path,
                "HOME": tmp_path, "XDG_CONFIG_HOME": tmp_path / "config", "XDG_RUNTIME_DIR": tmp_path / "runtime",
                "ACC_PROJECTS_BACKEND": tmp_path / "absent.py", "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    for name, value in settings.items():
        monkeypatch.setenv(name, str(value))
    subprocess.run(["git", "init", "-q", "-b", "master", str(remote)], check=True)

    def run(*extra, mode="git", repo="owner/notes"):
        """Run the command.

        Parameters: extra - more options; mode - storage kind; repo - repository name.
        Returns: the completed process.
        """
        print(f"extra={extra} mode={mode} repo={repo}")
        result = subprocess.run(
            [str(tool("kbw-setup")), "notes-storage", "--mode", mode, "--repo", repo,
             "--repo-dir", str(tmp_path / "repo"), "--fallback", str(tmp_path / "notes.txt"),
             "--config", str(tmp_path / "notes-git.conf"), *map(str, extra)],
            capture_output=True, text=True, timeout=60)
        print(result)
        return result

    print(run)
    return run


def git(folder, *arguments):
    """Run Git and read its output.

    Parameters: folder - checkout; arguments - Git operands.
    Returns: trimmed stdout.
    """
    print(f"folder={folder} arguments={arguments}")
    result = subprocess.run(["git", "-C", str(folder), *arguments], check=True, capture_output=True, text=True)
    print(result.stdout)
    return result.stdout.strip()


def test_existing_repository_is_cloned_and_never_pushed(setup, tmp_path):
    """Clone a private repository, keep its notes and add the local ones.

    Parameters: setup - command runner; tmp_path - isolated folder.
    Returns: None.
    """
    print(f"setup={setup} tmp_path={tmp_path}")
    (tmp_path / "exists").touch()
    stored = document_for(CURRENT_VERSION, notes=1)
    (tmp_path / "remote/notes.json").write_text(json.dumps(stored), encoding="utf-8")
    git(tmp_path / "remote", "add", ".")
    git(tmp_path / "remote", "commit", "-qm", "first")
    before = git(tmp_path / "remote", "rev-parse", "HEAD")
    local = document_for(CURRENT_VERSION, notes=1)
    local["current_notes"].append(note_for(CURRENT_VERSION, "local", "only here 日本"))
    source = tmp_path / "notes.json"
    source.write_text(json.dumps(local), encoding="utf-8")
    payload = source.read_bytes()

    result = setup("--source-json", source)

    assert result.returncode == 0, result.stderr
    assert "Configured private notes repository owner/notes" in result.stdout
    repo = tmp_path / "repo"
    merged = json.loads((repo / "notes.json").read_text(encoding="utf-8"))
    expected = copy.deepcopy(stored)
    merge_notes_documents(expected, local)
    assert merged == expected
    assert [note["id"] for note in merged["current_notes"]].count("local") == 1
    assert source.read_bytes() == payload
    assert not (tmp_path / "config").exists()
    assert git(repo, "log", "-1", "--pretty=%s") == "Merge local notes into private storage"
    assert git(repo, "status", "--porcelain") == ""
    assert git(repo, "remote", "get-url", "origin") == "git@github.com:owner/notes.git"
    assert git(tmp_path / "remote", "rev-parse", "HEAD") == before
    assert "repo create" not in (tmp_path / "gh.log").read_text()
    commit = git(repo, "rev-parse", "HEAD")
    assert setup("--source-json", source).returncode == 0
    assert git(repo, "rev-parse", "HEAD") == commit
    assert (tmp_path / "gh.log").read_text().count("repo clone") == 1
    print(None)


def test_missing_repository_is_created_private_from_text_notes(setup, tmp_path):
    """Create the repository and import the old text files.

    Parameters: setup - command runner; tmp_path - isolated folder.
    Returns: None.
    """
    print(f"setup={setup} tmp_path={tmp_path}")
    (tmp_path / "notes.txt").write_text("first\nsecond\n", encoding="utf-8")
    (tmp_path / "used_notes.txt").write_text("old\n", encoding="utf-8")
    result = setup("--source-json", tmp_path / "absent.json")
    assert result.returncode == 0, result.stderr
    log = (tmp_path / "gh.log").read_text()
    assert "repo create owner/notes --private --disable-issues --disable-wiki" in log
    assert "repo clone" not in log
    document = NotesStore(path=tmp_path / "repo/notes.json", collection="current_notes")._read_document()
    assert [note["text"] for note in document["current_notes"]] == ["first", "second"]
    assert [note["text"] for note in document["used_notes"]] == ["old"]
    assert (tmp_path / "repo/README.md").read_text().startswith("# Private Phrase Automation notes\n")
    print(None)


@pytest.mark.parametrize("visibility", ("PUBLIC", "INTERNAL", ""))
def test_repository_that_is_not_private_is_refused(setup, tmp_path, monkeypatch, visibility):
    """Refuse before touching files and keep the previous settings.

    Parameters: setup - command runner; tmp_path - isolated folder; monkeypatch - environment override;
        visibility - what GitHub reports.
    Returns: None.
    """
    print(f"setup={setup} tmp_path={tmp_path} monkeypatch={monkeypatch} visibility={visibility}")
    (tmp_path / "exists").touch()
    (tmp_path / "gh").write_text("")
    monkeypatch.setenv("GH_VISIBILITY", visibility or " ")
    (tmp_path / "notes-git.conf").write_text("mode=local\n")
    result = setup()
    assert result.returncode != 0
    assert "not PRIVATE" in result.stderr
    assert not (tmp_path / "repo").exists()
    assert (tmp_path / "notes-git.conf").read_text() == "mode=local\n"
    print(None)


@pytest.mark.parametrize("repo", ("bad name!", "", "a/b/c", "a/", "/b", "--help", "ø/notes", "a\n"))
def test_unsafe_names_are_refused_before_any_command(setup, tmp_path, repo):
    """Refuse a name GitHub would not accept.

    Parameters: setup - command runner; tmp_path - isolated folder; repo - the name.
    Returns: None.
    """
    print(f"setup={setup} tmp_path={tmp_path} repo={repo!r}")
    result = setup(repo=repo)
    assert result.returncode != 0
    assert "safe GitHub characters" in result.stderr
    assert not (tmp_path / "gh.log").exists()
    print(None)


@pytest.mark.parametrize("damaged", ("repo/notes.json", "notes.json"))
def test_damaged_notes_stop_setup_unchanged(setup, tmp_path, damaged):
    """Leave both documents alone when one cannot be read.

    Parameters: setup - command runner; tmp_path - isolated folder; damaged - the broken document.
    Returns: None.
    """
    print(f"setup={setup} tmp_path={tmp_path} damaged={damaged}")
    (tmp_path / "exists").touch()
    (tmp_path / "repo").mkdir()
    git(tmp_path / "repo", "init", "-q", "-b", "master")
    paths = [tmp_path / "repo/notes.json", tmp_path / "notes.json"]
    for path in paths:
        path.write_text(json.dumps(document_for(CURRENT_VERSION)), encoding="utf-8")
    (tmp_path / damaged).write_text('{"version": 23, "current_notes": [')
    before = [path.read_bytes() for path in paths]
    assert setup("--source-json", tmp_path / "notes.json").returncode == 1
    assert [path.read_bytes() for path in paths] == before
    assert not (tmp_path / "notes-git.conf").exists()
    print(None)


@pytest.mark.parametrize("version", (2, 9, 17))
def test_older_local_notes_are_upgraded_before_merging(setup, tmp_path, version):
    """Merge a document from an older version into a current one that stays readable.

    Parameters: setup - command runner; tmp_path - isolated folder; version - version of the local notes.
    Returns: None.
    """
    print(f"setup={setup} tmp_path={tmp_path} version={version}")
    source = tmp_path / "notes.json"
    source.write_text(json.dumps(document_for(version)), encoding="utf-8")
    result = setup("--source-json", source)
    assert result.returncode == 0, result.stderr
    document = NotesStore(path=tmp_path / "repo/notes.json", collection="current_notes")._read_document()
    assert len(document["current_notes"]) == 2
    assert json.loads(source.read_text())["version"] == version
    print(None)


def test_settings_keep_sync_switches(setup, tmp_path):
    """Keep automatic sync choices when the storage changes.

    Parameters: setup - command runner; tmp_path - isolated folder.
    Returns: None.
    """
    print(f"setup={setup} tmp_path={tmp_path}")
    config = tmp_path / "notes-git.conf"
    for old, commit, push, pull in (("", "false", "false", "false"),
                                    ("auto_commit=true\nauto_push=true\nauto_pull=true\n", "true", "true", "true"),
                                    ("auto_commit=false\nauto_push=true\n", "false", "false", "false")):
        config.write_text(old)
        assert setup(mode="local", repo="").returncode == 0
        assert config.read_text() == (f"mode=local\nrepo_dir={tmp_path / 'repo'}\nrepo_slug=\n"
                                      f"auto_commit={commit}\nauto_push={push}\nauto_pull={pull}\n")
    assert not (tmp_path / "gh.log").exists()
    assert setup(mode="cloud").returncode == 2
    assert setup("--unknown", "x").returncode == 2
    assert setup("--source-json").returncode == 2
    print(None)


def altered(document, chance):
    """Randomly remove, blank, rename and move parts of a document.

    Parameters: document - the original; chance - seeded random source.
    Returns: a changed copy.
    """
    print(f"document=<private> chance={chance}")
    result = copy.deepcopy(document)
    lists = [name for name, value in result.items() if isinstance(value, list)]
    for _ in range(chance.randint(1, 12)):
        name = chance.choice(lists)
        items = result.get(name) or []
        entries = [item for item in items if isinstance(item, dict)]
        action = chance.randrange(7)
        if action == 0 and items:
            items.pop(chance.randrange(len(items)))
        elif action == 1 and entries:
            entry = chance.choice(entries)
            entry[chance.choice(list(entry) or ["x"])] = chance.choice((None, "", "new", [1], {"b": 1, "a": 2}))
        elif action == 2 and entries:
            entry = chance.choice(entries)
            entry.pop(chance.choice(list(entry) or ["x"]), None)
        elif action == 3 and entries:
            result.setdefault(chance.choice(lists), []).append(copy.deepcopy(chance.choice(entries)))
        elif action == 4:
            result.setdefault(name, []).append({"id": chance.choice(("n1", "n2", "")), "text": "extra", "name": "x"})
        elif action == 5:
            result["future_root"] = {"keep": [1, {"b": 2, "a": chance.randint(0, 2)}], "more": {str(action): name}}
        else:
            result.pop(name, None)
    print("result=<private>")
    return result


def test_merge_matches_python(tmp_path):
    """Merge random pairs in both implementations.

    Parameters: tmp_path - isolated folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    chance = random.Random(11)
    base = document_for(CURRENT_VERSION, notes=3)
    changes = 0
    for index in range(300):
        target, source = altered(base, chance), altered(base, chance)
        paths = [tmp_path / "target.json", tmp_path / "source.json"]
        for path, document in zip(paths, (target, source), strict=True):
            path.write_text(json.dumps(document), encoding="utf-8")
        done = subprocess.run([str(example("notes_document")), "merge", *map(str, paths)],
                              capture_output=True, text=True, timeout=30, check=True)
        changed = merge_notes_documents(target, source)
        actual = json.loads(done.stdout)["ok"]
        # Python also creates empty lists it never fills; readers treat them alike.
        for name, value in list(target.items()):
            if value == [] and name not in actual[1]:
                del target[name]
        assert actual == [changed, target], index
        changes += changed
    assert 100 < changes
    print(None)


@pytest.mark.parametrize(("age", "builds"), (("missing", True), ("older", True), ("newer", False)))
def test_installer_rebuilds_an_outdated_program(tmp_path, age, builds):
    """Rebuild after an update, whose commands an old program would not know.

    Parameters: tmp_path - isolated folder; age - the program compared with its source;
        builds - whether a build is expected.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} age={age} builds={builds}")
    for folder in ("rust/src", "dist", "scripts"):
        (tmp_path / folder).mkdir(parents=True)
    for name in ("rust/src/main.rs", "rust/Cargo.lock"):
        (tmp_path / name).touch()
        os.utime(tmp_path / name, (1000, 1000))
    program = tmp_path / "dist/kbw-setup"
    text = '#!/bin/sh\necho "$@" >> "$0.calls"\n'
    (tmp_path / "program").write_text(text)
    (tmp_path / "scripts/build_rust_tools.sh").write_text(
        f"touch '{tmp_path}/built'\ninstall -m 755 '{tmp_path}/program' '{program}'\n")
    if age != "missing":
        program.write_text(text)
        program.chmod(0o755)
        moment = 500 if age == "older" else 2000
        os.utime(program, (moment, moment))
    script = f"""
set -euo pipefail
source {PROJECT / 'install.sh'}
PROJECT_DIR={tmp_path}
run_as_target() {{ "$@"; }}
install_native_linker() {{ :; }}
run_setup_tool notes-storage --mode local
"""
    subprocess.run(["bash", "-c", script], check=True, cwd=PROJECT)
    assert (tmp_path / "built").exists() is builds
    assert (tmp_path / "dist/kbw-setup.calls").read_text() == "notes-storage --mode local\n"
    print(None)
