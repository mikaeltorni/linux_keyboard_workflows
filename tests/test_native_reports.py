"""Public behavior of native note reports, Git pulls and text rules, compared with Python."""

import json
import os
import random
import shutil
import subprocess
import sys
import unicodedata

import pytest

from src.cli import CLIArgumentsParser
from src.cli_handlers import handle_audit_agent_tasks
from src.notes.agent_task_audit import find_agent_task_conflicts, repair_agent_task_conflicts
from src.notes.agent_title import is_agent_title, split_acc_title
from src.notes.duplicate_detection import normalize_for_comparison, tokens
from src.notes.git_sync import NotesGitConfig, NotesGitSync
from src.notes.notes_store import NotesStore
from tests.native_tools import example, run_pa
from tests.notes_documents import CURRENT_VERSION, document_for, note_for


def driver(command, values, folder):
    """Send a list to the native test driver.
    Parameters: command - driver command; values - JSON list; folder - scratch folder.
    Returns: one answer for each value.
    """
    print(f"command={command} values={len(values)} folder={folder}", file=sys.stderr)
    request = folder / f"{command}.json"
    request.write_text(json.dumps(values), encoding="utf-8")
    result = subprocess.run(
        [str(example("notes_document")), command, str(request)],
        capture_output=True, text=True, check=True,
    )
    reply = json.loads(result.stdout)["ok"]
    print(len(reply), file=sys.stderr)
    return reply


def test_words_follow_the_same_unicode_rules(tmp_path):
    """Every character Python knows is folded and split identically.
    Parameters: tmp_path - isolated folder.
    Returns: None
    """
    print(f"tmp_path={tmp_path}", file=sys.stderr)
    known = [
        chr(code) for code in range(sys.maxunicode + 1)
        if unicodedata.category(chr(code)) not in {"Cs", "Cn", "Co"}
    ]
    texts = [f"a{character}b {character}" for character in known]
    texts += ["", " \t\n", "Straße ＦＯＯ_bar  naïve\u00a0x", "e\u0301\u0327 İI ŉ ΑΣ"]
    replies = driver("words", texts, tmp_path)
    different = []
    for text, reply in zip(texts, replies, strict=True):
        normalized = normalize_for_comparison(text)
        if reply != [normalized, tokens(normalized)]:
            different.append((text, reply, normalized))
    assert different == []
    print(None, file=sys.stderr)


def test_titles_are_recognized_identically(tmp_path):
    """Generated and real title forms are split identically.
    Parameters: tmp_path - isolated folder.
    Returns: None
    """
    print(f"tmp_path={tmp_path}", file=sys.stderr)
    pieces = [
        " - ", " - ", " - ", "🪟", " ·2", " ·05", " ·", " · ", " [main]", " [a]b]", " [", "]", "Fix it",
        "no worktree", "wt-x", "app-wt-fix-a", "app_fix-login", "app_fix-", "_fix-a", "app_other-a",
        "a_b_feat-c.d", " ", "\u200b", "\u00a0", "é", "bash", "project", "日本_fix-a", "\n",
    ]
    source = random.Random(7)
    titles = ["".join(source.choices(pieces, k=source.randint(0, 8))) for _ in range(30000)]
    for title, reply in zip(titles, driver("titles", titles, tmp_path), strict=True):
        parts = split_acc_title(title)
        expected = [is_agent_title(title), [parts[0], parts[2]] if parts else None]
        assert reply == expected, title
    print(None, file=sys.stderr)


def seed(path, notes, collection="in_progress_notes"):
    """Create a valid document through the application's own store.
    Parameters: path - document; notes - field overrides with text; collection - destination list.
    Returns: the store.
    """
    print(f"path={path} notes={notes} collection={collection}", file=sys.stderr)
    store = NotesStore(path=path, collection=collection)
    for note in notes:
        store.add(note["text"])
    document = json.loads(path.read_text(encoding="utf-8"))
    rows = {row["text"]: row for row in document[collection]}
    for note in notes:
        rows[note["text"]].update(note)
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    print(store, file=sys.stderr)
    return store


def report(tmp_path, *arguments, **settings):
    """Run `pa` where the Python application is unavailable.
    Parameters: tmp_path - isolated folder; arguments - command line; settings - extra environment.
    Returns: the completed process.
    """
    print(f"tmp_path={tmp_path} arguments={arguments} settings={settings}", file=sys.stderr)
    result = run_pa(tmp_path, tmp_path / "cache", *arguments, **settings)
    print(result, file=sys.stderr)
    return result


@pytest.mark.parametrize("command", ["audit-agent-tasks", "ata"])
def test_shared_summaries_have_the_same_owner(tmp_path, command):
    """The report names the owner Python would keep.
    Parameters: tmp_path - isolated folder; command - command spelling.
    Returns: None
    """
    print(f"tmp_path={tmp_path} command={command}", file=sys.stderr)
    source = random.Random(11)
    words = ["kitty", "filter", "console", "naïve", "of", "fix", "parser", "tâche"]
    titles = ["Kitty filter - no worktree", "Naive parser - app - app-wt-fix-console", "🪟ai · x · y", "bash"]
    notes = [
        {
            "text": f"{' '.join(source.choices(words, k=4))} {index}",
            "agent_task": source.choice(titles),
            "created_at": f"2026-07-0{source.randint(1, 3)}T00:00:00+00:00",
        }
        for index in range(40)
    ]
    store = seed(tmp_path / "notes.json", notes)
    before = store.path.read_bytes()
    result = report(tmp_path, command, "--json", "--notes-file", str(store.path))
    assert result.returncode == 0, result.stderr
    expected = [
        {
            "title": conflict.title,
            "owner_id": conflict.owner_id,
            "duplicate_ids": list(conflict.duplicate_ids),
            "scores": {note: round(score, 3) for note, score in conflict.scores.items()},
        }
        for conflict in find_agent_task_conflicts(store.read_entries_sorted())
    ]
    assert len(expected) == 3
    assert json.loads(result.stdout) == {"fixed": False, "conflicts": expected}
    text = report(tmp_path, command, f"--notes-file={store.path}").stdout
    assert text.startswith("3 AI task summary(s) shared by several notes:\n\n  ")
    assert f"    owner  {expected[0]['owner_id']}  (evidence " in text
    assert store.path.read_bytes() == before
    print(None, file=sys.stderr)


def test_fix_clears_all_but_the_owner(tmp_path):
    """`--fix` still repairs the document and reports what it did.
    Parameters: tmp_path - isolated folder.
    Returns: None
    """
    print(f"tmp_path={tmp_path}", file=sys.stderr)
    title = "Kitty filter - no worktree"
    store = seed(tmp_path / "notes.json", [
        {"text": "kitty filter", "agent_task": title}, {"text": "other", "agent_task": title},
    ])
    result = report(tmp_path, "ata", "--fix", "--notes-file", str(store.path))
    assert result.returncode == 0, result.stderr
    assert "cleared from" in result.stdout
    owners = [entry.text for entry in store.read_entries_sorted() if entry.agent_task == title]
    assert owners == ["kitty filter"]
    after = report(tmp_path, "ata", "--notes-file", str(store.path))
    assert after.stdout == "No AI task summary is shared by two notes.\n"
    print(None, file=sys.stderr)


def test_fix_writes_what_the_application_would_write(tmp_path):
    """The command and the application repair equal documents to the same bytes.

    Parameters: tmp_path - isolated folder.
    Returns: None
    """
    print(f"tmp_path={tmp_path}", file=sys.stderr)
    source = random.Random(5)
    titles = ["Kitty filter - wt-kitty", "Naive parser - app - app-wt-fix", None, "plain"]
    notes = [
        {"text": source.choice(["kitty filter", "naive parser", "other"]) + f" {index}",
         "agent_task": source.choice(titles), "future": index}
        for index in range(30)
    ]
    store = seed(tmp_path / "python.json", notes)
    native = tmp_path / "native.json"
    native.write_bytes(store.path.read_bytes())
    result = report(tmp_path, "ata", "--fix", "--json", "--notes-file", str(native))
    conflicts = repair_agent_task_conflicts(store)
    payload = json.loads(result.stdout)
    assert payload["fixed"] is True
    assert [item["duplicate_ids"] for item in payload["conflicts"]] == [
        list(conflict.duplicate_ids) for conflict in conflicts
    ]
    assert conflicts and native.read_bytes() == store.path.read_bytes()
    print(None, file=sys.stderr)


@pytest.mark.parametrize("spelling,expected", [
    ([], []), (["--fi", "--js", "--notes", "n.json"], ["--notes-file=n.json", "--fix", "--json"]),
])
def test_python_hands_the_audit_to_the_native_command(monkeypatch, spelling, expected):
    """Shortened options reach the native program in full, so it never hands them back.

    Parameters: monkeypatch - program and argument override; spelling - typed options;
    expected - forwarded options.
    Returns: None
    """
    print(f"monkeypatch={monkeypatch} spelling={spelling} expected={expected}", file=sys.stderr)
    calls = []
    monkeypatch.setattr("src.cli_handlers.os.execv", lambda program, args: calls.append(args))
    monkeypatch.setattr(sys, "argv", ["pa", "ata", *spelling])
    handle_audit_agent_tasks(CLIArgumentsParser().parse())
    assert calls == [["pa", "audit-agent-tasks", *expected]]
    print(None, file=sys.stderr)


class Repositories:
    """A shared remote with a peer checkout and the checkout under test."""

    def __init__(self, folder):
        """Create the remote with one commit and two clones.
        Parameters: self - fixture; folder - isolated folder.
        Returns: None
        """
        print(f"self=Repositories folder={folder}", file=sys.stderr)
        self.local, self.peer = folder / "local", folder / "peer"
        self.git(folder, "init", "--bare", "-b", "master", "remote.git")
        self.git(folder, "clone", "remote.git", "peer")
        self.write(self.peer, ["base"])
        (self.peer / "other.txt").write_text("base\n", encoding="utf-8")
        self.commit(self.peer, "base")
        self.git(self.peer, "push", "-u", "origin", "HEAD:master")
        self.git(folder, "clone", "remote.git", "local")
        print(None, file=sys.stderr)

    def git(self, folder, *arguments):
        """Run Git.
        Parameters: self - fixture; folder - working folder; arguments - Git operands.
        Returns: its output.
        """
        print(f"self=Repositories folder={folder} arguments={arguments}", file=sys.stderr)
        result = subprocess.run(
            ["git", "-c", "init.defaultBranch=master", *arguments],
            cwd=folder, capture_output=True, text=True, check=True,
        ).stdout
        print(result, file=sys.stderr)
        return result

    def write(self, checkout, names, **fields):
        """Replace the notes document.
        Parameters: self - fixture; checkout - destination; names - note ids; fields - extra note fields.
        Returns: None
        """
        print(f"self=Repositories checkout={checkout} names={names} fields={fields}", file=sys.stderr)
        notes = [note_for(CURRENT_VERSION, name) | fields for name in names]
        document = document_for(CURRENT_VERSION, notes=1) | {"current_notes": notes}
        text = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
        (checkout / "notes.json").write_text(text, encoding="utf-8")
        print(None, file=sys.stderr)

    def commit(self, checkout, message):
        """Commit everything.
        Parameters: self - fixture; checkout - repository; message - subject.
        Returns: None
        """
        print(f"self=Repositories checkout={checkout} message={message}", file=sys.stderr)
        self.git(checkout, "add", "-A")
        self.git(checkout, "commit", "-m", message)
        print(None, file=sys.stderr)

    def state(self):
        """Describe everything a pull can change.
        Parameters: self - fixture.
        Returns: files, history, status, stash and remote history.
        """
        print("self=Repositories", file=sys.stderr)
        files = {
            path.name: path.read_text(encoding="utf-8")
            for path in sorted(self.local.iterdir()) if path.is_file()
        }
        result = [
            files,
            self.git(self.local, "log", "--topo-order", "--pretty=%s", "-20"),
            self.git(self.local, "status", "--porcelain"),
            self.git(self.local, "stash", "list", "--pretty=%gs"),
            self.git(self.local.parent / "remote.git", "log", "--pretty=%s", "-20"),
        ]
        print(result, file=sys.stderr)
        return result


def clean(repositories):
    """Leave both checkouts equal.
    Parameters: repositories - fixture.
    Returns: None
    """
    print(f"repositories={repositories}", file=sys.stderr)
    print(None, file=sys.stderr)


def behind(repositories):
    """Publish a remote note.
    Parameters: repositories - fixture.
    Returns: None
    """
    print(f"repositories={repositories}", file=sys.stderr)
    repositories.write(repositories.peer, ["base", "remote ü"])
    (repositories.peer / "other.txt").write_text("remote\n", encoding="utf-8")
    repositories.commit(repositories.peer, "remote")
    repositories.git(repositories.peer, "push", "origin", "HEAD:master")
    print(None, file=sys.stderr)


def diverged(repositories):
    """Publish a remote note and commit a different local one.
    Parameters: repositories - fixture.
    Returns: None
    """
    print(f"repositories={repositories}", file=sys.stderr)
    behind(repositories)
    repositories.write(repositories.local, ["base", "local"], priority="high")
    (repositories.local / "other.txt").write_text("local\n", encoding="utf-8")
    repositories.commit(repositories.local, "local")
    print(None, file=sys.stderr)


def uncommitted(repositories):
    """Leave local edits and a new file uncommitted while the remote advances.
    Parameters: repositories - fixture.
    Returns: None
    """
    print(f"repositories={repositories}", file=sys.stderr)
    behind(repositories)
    repositories.write(repositories.local, ["base", "draft"])
    (repositories.local / "other.txt").write_text("draft\n", encoding="utf-8")
    (repositories.local / "new.md").write_text("new\n", encoding="utf-8")
    print(None, file=sys.stderr)


def diverged_and_uncommitted(repositories):
    """Combine committed and uncommitted local changes with a remote one.
    Parameters: repositories - fixture.
    Returns: None
    """
    print(f"repositories={repositories}", file=sys.stderr)
    diverged(repositories)
    repositories.write(repositories.local, ["base", "local", "draft"])
    print(None, file=sys.stderr)


def damaged(repositories):
    """Commit an unreadable document on both sides.
    Parameters: repositories - fixture.
    Returns: None
    """
    print(f"repositories={repositories}", file=sys.stderr)
    for checkout in (repositories.peer, repositories.local):
        (checkout / "notes.json").write_text(f"{{{checkout.name}", encoding="utf-8")
        repositories.commit(checkout, checkout.name)
    repositories.git(repositories.peer, "push", "origin", "HEAD:master")
    (repositories.local / "new.md").write_text("new\n", encoding="utf-8")
    print(None, file=sys.stderr)


def unreachable(repositories):
    """Point the checkout at a missing remote with uncommitted work.
    Parameters: repositories - fixture.
    Returns: None
    """
    print(f"repositories={repositories}", file=sys.stderr)
    uncommitted(repositories)
    repositories.git(repositories.local, "remote", "set-url", "origin", "/missing.git")
    print(None, file=sys.stderr)


def detached(repositories):
    """Check out no branch.
    Parameters: repositories - fixture.
    Returns: None
    """
    print(f"repositories={repositories}", file=sys.stderr)
    uncommitted(repositories)
    repositories.git(repositories.local, "checkout", "--detach")
    print(None, file=sys.stderr)


def empty_object(repositories):
    """Truncate the current commit as an interrupted write does.
    Parameters: repositories - fixture.
    Returns: None
    """
    print(f"repositories={repositories}", file=sys.stderr)
    behind(repositories)
    local = repositories.local
    head = repositories.git(local, "rev-parse", "HEAD").strip()
    path = local / ".git" / "objects" / head[:2] / head[2:]
    path.parent.mkdir(exist_ok=True)
    path.unlink(missing_ok=True)
    path.write_bytes(b"")
    print(None, file=sys.stderr)


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """Hide the user's Git, GitHub, tmux and notes settings.
    Parameters: tmp_path - isolated folder; monkeypatch - environment override.
    Returns: the settings file for the notes repository.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}", file=sys.stderr)
    programs = tmp_path / "bin"
    programs.mkdir()
    for name, body in {"gh": 'echo "$GH_VISIBILITY"', "tmux": "exit 1"}.items():
        (programs / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        (programs / name).chmod(0o755)
    config = tmp_path / "notes-git.conf"
    settings = {
        "PATH": f"{programs}:{os.environ['PATH']}", "HOME": tmp_path, "GH_VISIBILITY": "PRIVATE",
        "KBW_NOTES_GIT_CONFIG": config, "XDG_RUNTIME_DIR": tmp_path / "runtime",
        "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C.UTF-8",
        "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }
    for name, value in settings.items():
        monkeypatch.setenv(name, str(value))
    for name in ("KBW_NOTES_FILE", "KBW_NOTES_SESSION_FILE", "KBW_PROJECT_DIR"):
        monkeypatch.delenv(name, raising=False)
    print(config, file=sys.stderr)
    return config


@pytest.mark.parametrize("visibility", ["PRIVATE", "PUBLIC"])
@pytest.mark.parametrize("change", [
    clean, behind, diverged, uncommitted, diverged_and_uncommitted, damaged, unreachable, detached,
    empty_object,
])
def test_pull_leaves_the_same_repository_as_python(tmp_path, monkeypatch, isolated, change, visibility):
    """Both implementations end with the same files, history, stash and remote.
    Parameters: tmp_path - isolated folder; monkeypatch - environment override; isolated - settings file; change - scenario; visibility - GitHub's answer.
    Returns: None
    """
    print(f"tmp_path={tmp_path} change={change.__name__} visibility={visibility}", file=sys.stderr)
    monkeypatch.setenv("GH_VISIBILITY", visibility)
    folder = tmp_path / "work"
    folder.mkdir()
    # Both runs use the same path, because the clones record where the remote is.
    repositories = Repositories(folder)
    change(repositories)
    shutil.copytree(folder, tmp_path / "saved")
    isolated.write_text(
        f"mode=git\nrepo_dir={repositories.local}\nrepo_slug=owner/notes\n"
        "auto_commit=true\nauto_push=true\nauto_pull=true\n", encoding="utf-8",
    )
    succeeded = NotesGitSync(NotesGitConfig.load()).pull()
    expected = repositories.state()
    shutil.rmtree(folder)
    shutil.copytree(tmp_path / "saved", folder)

    project = tmp_path / "project"
    project.mkdir()
    result = report(tmp_path, "fd", KBW_PROJECT_DIR=str(project))
    # A damaged document cannot be reported, but its repository is still restored.
    assert result.returncode == (1 if change is damaged else 0), result.stderr
    assert repositories.state() == expected
    skipped = change in (unreachable, detached)
    assert ("not" in result.stderr) == (not succeeded or skipped)
    session = project / ".notes-session"
    saved = repositories.local / "notes.json"
    if change is not damaged:
        before = json.loads(saved.read_text(encoding="utf-8"))["current_notes"]
        after = json.loads((session / "notes.json").read_text(encoding="utf-8"))["current_notes"]
        assert [note["id"] for note in after] == [note["id"] for note in before]
    assert (session / ".notes.json.baseline").stat().st_size == 96
    print(None, file=sys.stderr)


def test_pull_can_be_disabled(tmp_path, isolated):
    """The remote is not contacted, and an existing session copy is kept.
    Parameters: tmp_path - isolated folder; isolated - settings file.
    Returns: None
    """
    print(f"tmp_path={tmp_path} isolated={isolated}", file=sys.stderr)
    repositories = Repositories(tmp_path)
    behind(repositories)
    isolated.write_text(
        f"# auto_pull=true\nmode = git\nrepo_dir={repositories.local}\nrepo_slug=o/n\n", encoding="utf-8",
    )
    before = repositories.state()
    session = tmp_path / "project" / ".notes-session" / "notes.json"
    session.parent.mkdir(parents=True)
    seed(session, [{"text": "renew my passport"}, {"text": "Renew my passport!"}])
    result = report(tmp_path, "fd", "--json", KBW_PROJECT_DIR=str(tmp_path / "project"))
    assert [cluster["size"] for cluster in json.loads(result.stdout)["clusters"]] == [2]
    assert repositories.state() == before
    assert not (session.parent / ".notes.json.baseline").exists()
    print(None, file=sys.stderr)


def test_the_running_applications_document_is_found(tmp_path, isolated):
    """The active worktree, an explicit document and a foreign session copy are told apart.
    Parameters: tmp_path - isolated folder; isolated - settings file.
    Returns: None
    """
    print(f"tmp_path={tmp_path} isolated={isolated}", file=sys.stderr)
    for name, size in {"active": 2, "configured": 3, "named": 4}.items():
        folder = tmp_path / name / ".notes-session"
        folder.mkdir(parents=True)
        seed(folder / "notes.json", [{"text": f"renew my passport{'!' * mark}"} for mark in range(size)])
    configured = {"KBW_PROJECT_DIR": str(tmp_path / "configured")}

    def size(**settings):
        """Count the notes in the only group.
        Parameters: settings - environment for the command.
        Returns: the group's size.
        """
        print(f"settings={settings}", file=sys.stderr)
        result = report(tmp_path, "fd", "--json", **settings)
        count = json.loads(result.stdout)["clusters"][0]["size"]
        print(count, file=sys.stderr)
        return count

    assert size(**configured) == 3
    named = tmp_path / "named" / ".notes-session" / "notes.json"
    assert size(**configured, KBW_NOTES_FILE=str(named)) == 3
    shutil.copy(named, tmp_path / "exact.json")
    assert size(**configured, KBW_NOTES_FILE=str(tmp_path / "exact.txt")) == 4
    assert size(**configured, KBW_NOTES_SESSION_FILE=str(named)) == 4
    (tmp_path / "bin" / "tmux").write_text(
        f'#!/bin/sh\n[ "$3" = custom ] && echo "$4={tmp_path / "active"}"\n', encoding="utf-8",
    )
    assert size(**configured, KBW_TMUX_SESSION="custom") == 2
    print(None, file=sys.stderr)
