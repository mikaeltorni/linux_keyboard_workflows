"""Tests for the public unpushed-commit review menu and handoff."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from subprocess import CompletedProcess, run

import pytest
from evdev import ecodes

from src.code_review.controller import CodeReviewController
from src.code_review.models import DiffFile, DiffLine, ReviewWorkspace, WorktreeInfo
from src.code_review.repository import GitReviewRepository
from src.hotkey.notes_mode import NotesModeController
from src.notes.notes_store import NotesStore
from src.notes.project_unpushed import UnpushedCommit, UnpushedPushCandidate


class _Overlay:
    """Small overlay double for menu and reviewer assertions."""

    def __init__(self):
        self.calls = []

    def set_color(self, color):
        self.calls.append(("color", color))

    def show(self, initial_text="", centered=False):
        self.calls.append(("show", initial_text, centered))

    def update(self, text):
        self.calls.append(("update", text))

    def hide(self):
        self.calls.append(("hide",))

    def last_text(self):
        return next(call[1] for call in reversed(self.calls) if call[0] == "update")


class _ReviewRepository:
    """Repository double returning a committed branch diff."""

    def __init__(self, workspace):
        self.workspace = workspace

    def load_unpushed_workspace(self, path, *, branch=None, base_ref=None):
        assert Path(path) == self.workspace.root
        return self.workspace


class _State:
    def load(self):
        return None

    def clear(self):
        return None

    def save(self, value):
        return None


def _candidate(tmp_path, name="Public"):
    repo = tmp_path / name.lower()
    repo.mkdir(exist_ok=True)
    (repo / ".git").mkdir(exist_ok=True)
    return UnpushedPushCandidate(
        repo_path=str(repo),
        project_name=name,
        identity=f"acme/{name.lower()}",
        count=2,
        visibility="public",
        commits=(
            UnpushedCommit("abc1234", "first change"),
            UnpushedCommit("def5678", "second change"),
        ),
    )


def _workspace(tmp_path):
    lines = (
        DiffLine("hunk", "@@ -1 +1,2 @@", None, None),
        DiffLine("context", "one", 1, 1),
        DiffLine("added", "two", None, 2),
    )
    root = tmp_path / "public"
    return ReviewWorkspace(
        root=root,
        branch="main",
        files=(DiffFile("app.py", "app.py", "modified", lines, additions=1),),
        worktrees=(WorktreeInfo(root, "main"),),
        snapshot="upstream:head",
    )


def test_unpushed_repository_review_loads_the_upstream_to_head_diff(tmp_path):
    """The shared repository loader exposes committed, not dirty-tree, code.

    Parameters: tmp_path - test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    root = tmp_path / "repo"
    root.mkdir()

    def git(*args: str) -> str:
        """Run Git in the test checkout.

        Parameters: args - Git operands.
        Returns: trimmed output.
        """
        print(f"args={args}")
        result = run(
            ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=t@example.com", *args],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        print(result)
        return result

    git("init", "-b", "main")
    (root / "code.py").write_text("one\n")
    git("add", "-A")
    git("commit", "-m", "published")
    base = git("rev-parse", "HEAD")
    git("update-ref", "refs/remotes/origin/main", base)
    git("config", "remote.origin.url", str(root))
    git("config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
    git("config", "branch.main.remote", "origin")
    git("config", "branch.main.merge", "refs/heads/main")
    (root / "code.py").write_text("one\ntwo\n")
    git("commit", "-am", "local")
    head = git("rev-parse", "HEAD")
    (root / "code.py").write_text("one\ntwo\ndirty\n")
    (root / "untracked.py").write_text("new\n")

    workspace = GitReviewRepository().load_unpushed_workspace(root)

    assert workspace.root == root.resolve()
    assert workspace.branch == "main"
    assert workspace.snapshot == f"{base}:{head}"
    assert [file.path for file in workspace.files] == ["code.py"]
    assert [line.text for line in workspace.files[0].lines if line.kind == "added"] == ["two"]
    print(None)


def test_review_enter_requires_file_walk_before_pushing_current_project(tmp_path):
    candidate = _candidate(tmp_path)
    pushed = []
    closed = []
    controller = CodeReviewController(
        overlay=_Overlay(),
        repository=_ReviewRepository(_workspace(tmp_path)),
        state_store=_State(),
        submit=lambda work: work(),
    )

    controller.open_for_unpushed_project(
        candidate,
        on_push=lambda item: pushed.append(item),
        on_reviewed=lambda item: None,
        on_close=lambda: closed.append(True),
    )
    controller.handle_key(ecodes.KEY_ENTER)

    assert pushed == []
    assert "review every file" in controller.overlay.last_text().lower()

    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER)

    assert pushed == [candidate]
    assert closed == []
    assert controller.active is False


@pytest.mark.parametrize("close_key", [ecodes.KEY_ESC, ecodes.KEY_BACKSPACE])
def test_review_alt_enter_never_pushes_all_and_enter_pushes_only_selected(tmp_path, close_key):
    """Check menu return and push selection through review keys.

    Parameters: tmp_path - isolated repository parent; close_key - explicit exit key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} close_key={close_key}")
    candidate = _candidate(tmp_path)
    pushed = []
    closed = []
    workspace = _workspace(tmp_path)
    second = replace(workspace.files[0], path="second.py", old_path="second.py")
    controller = CodeReviewController(
        overlay=_Overlay(),
        repository=_ReviewRepository(replace(workspace, files=(*workspace.files, second))),
        state_store=_State(),
        submit=lambda work: work(),
    )
    controller.open_for_unpushed_project(
        candidate,
        on_push=lambda item: pushed.append(item),
        on_reviewed=lambda item: None,
        on_close=lambda: closed.append(True),
    )

    controller.handle_key(ecodes.KEY_RIGHT)
    assert controller.file_index == 1
    for _ in range(2):
        controller.handle_key(ecodes.KEY_LEFT)
        assert closed == []
        assert controller.active and controller.file_index == 0
        assert "← previous file" in controller.overlay.last_text()
    assert pushed == []
    controller.handle_key(close_key)
    assert closed == [True]

    controller.open_for_unpushed_project(
        candidate,
        on_push=lambda item: pushed.append(item),
        on_reviewed=lambda item: None,
        on_close=lambda: closed.append(True),
    )
    controller.handle_key(ecodes.KEY_ENTER, alt_down=True)
    assert pushed == []

    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_RIGHT)
    assert controller.confirm_accept
    controller.handle_key(ecodes.KEY_LEFT)
    assert controller.active and not controller.confirm_accept
    assert controller.file_index == 1
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER, alt_down=True)

    assert pushed == []
    controller.handle_key(ecodes.KEY_ENTER)
    assert pushed == [candidate]
    assert controller.active is False
    print(None)


class _ReviewOpener:
    """Review opener double retaining callbacks supplied by the menu."""

    def __init__(self):
        self.opened = []
        self.on_push = None
        self.on_reviewed = None
        self.on_close = None

    def open_for_unpushed_project(
        self, candidate, *, on_push, on_reviewed, on_close
    ):
        self.opened.append(candidate)
        self.on_push = on_push
        self.on_reviewed = on_reviewed
        self.on_close = on_close
        return False, None, None


def _menu_controller(tmp_path, review):
    path = tmp_path / "notes.json"
    store = NotesStore(path, collection="current_notes")
    store.add("task")
    push_calls = []

    def fake_push(command, **kwargs):
        if list(command)[:2] == ["git", "push"]:
            push_calls.append(kwargs.get("cwd"))
        return CompletedProcess(command, 0, stdout="", stderr="")

    controller = NotesModeController(
        store=store,
        translator=object(),
        overlay=_Overlay(),
        review_controller=review,
        unpushed_push_runner=fake_push,
        unpushed_push_thread_runner=lambda target: target(),
        session_open_thread_runner=lambda target: target(),
    )
    controller.test_push_calls = push_calls
    return controller


def _event(code):
    return type("Event", (), {"code": code, "value": 1})()


def test_push_menu_navigates_reviews_and_pushes_after_return(tmp_path):
    review = _ReviewOpener()
    controller = _menu_controller(tmp_path, review)
    first = _candidate(tmp_path, "First")
    second = _candidate(tmp_path, "Second")
    controller.active = True
    controller._enter_unpushed_push_menu((first, second))

    controller._handle_unpushed_push_menu(_event(ecodes.KEY_ENTER), False)
    assert review.opened == []

    controller._handle_unpushed_push_menu(_event(ecodes.KEY_DOWN), False)
    controller._handle_unpushed_push_menu(_event(ecodes.KEY_RIGHT), False)
    assert review.opened == [second]

    review.on_close()
    controller._handle_unpushed_push_menu(_event(ecodes.KEY_ENTER), False)
    assert controller.mode == "unpushed_push"

    controller._handle_unpushed_push_menu(_event(ecodes.KEY_RIGHT), False)
    review.on_reviewed(second)
    review.on_close()
    controller._handle_unpushed_push_menu(_event(ecodes.KEY_ENTER), False)
    assert controller.mode == "view"
    assert controller._pending_unpushed_push is None
    assert controller.test_push_calls == [second.repo_path]


def test_push_menu_alt_enter_does_not_push_or_select_all(tmp_path):
    review = _ReviewOpener()
    controller = _menu_controller(tmp_path, review)
    candidates = (_candidate(tmp_path, "First"), _candidate(tmp_path, "Second"))
    controller.active = True
    controller._enter_unpushed_push_menu(candidates)

    controller._handle_unpushed_push_menu(
        _event(ecodes.KEY_ENTER), True
    )

    assert controller.mode == "unpushed_push"
    assert review.opened == []
    assert controller._unpushed_push_candidates == candidates


def test_vibe_candidate_keeps_explicit_push_review_bypass(tmp_path):
    review = _ReviewOpener()
    controller = _menu_controller(tmp_path, review)
    candidate = _candidate(tmp_path, "Vibe")
    project = controller.store.add_project("Vibe", (40, 80, 120))
    assert project is not None
    controller.store.set_project_path(project.id, candidate.repo_path)
    controller.store.set_project_vibe(project.id, True)
    controller._projects = controller.store.read_projects()
    controller.active = True
    controller._enter_unpushed_push_menu((candidate,))

    controller._handle_unpushed_push_menu(_event(ecodes.KEY_ENTER), False)

    assert controller.mode == "view"
    assert review.opened == []


def test_duplicate_repo_link_cannot_bypass_review_through_vibe_alias(tmp_path):
    controller = _menu_controller(tmp_path, _ReviewOpener())
    candidate = _candidate(tmp_path, "Vibe")
    vibe = controller.store.add_project("Vibe", (40, 80, 120))
    regular = controller.store.add_project("Regular", (70, 90, 110))
    assert vibe is not None and regular is not None
    controller.store.set_project_path(vibe.id, candidate.repo_path)
    controller.store.set_project_path(regular.id, candidate.repo_path)
    controller.store.set_project_vibe(vibe.id, True)
    controller._projects = controller.store.read_projects()
    controller.active = True
    controller._enter_unpushed_push_menu((candidate,))

    controller._handle_unpushed_push_menu(_event(ecodes.KEY_ENTER), False)

    assert controller.mode == "unpushed_push"
    assert controller.review_controller.opened == []


def test_empty_push_menu_ignores_enter(tmp_path):
    controller = _menu_controller(tmp_path, _ReviewOpener())
    controller.active = True
    controller._enter_unpushed_push_menu(())

    controller._handle_unpushed_push_menu(_event(ecodes.KEY_ENTER), False)

    assert controller.mode == "unpushed_push"


def test_push_review_marks_branches_independently_inside_one_repo(tmp_path):
    from dataclasses import replace

    controller = _menu_controller(tmp_path, _ReviewOpener())
    root = str(tmp_path / "same-repo")
    first = replace(
        _candidate(tmp_path),
        repo_path=root,
        branch_name="feature/first",
        push_remote="origin",
        push_ref="refs/heads/feature/first",
    )
    second = replace(
        _candidate(tmp_path),
        repo_path=root,
        branch_name="feature/second",
        push_remote="origin",
        push_ref="refs/heads/feature/second",
    )
    controller.active = True
    controller._enter_unpushed_push_menu((first, second))
    controller._mark_unpushed_push_reviewed(first)

    rendered = controller._render_unpushed_push_menu()

    assert first.push_key != second.push_key
    assert "feature/first → origin:feature/first" in rendered
    first_line = next(line for line in rendered.splitlines() if "feature/first →" in line)
    assert "✓ reviewed" in first_line
    assert "feature/second → origin:feature/second" in rendered
    second_line = next(line for line in rendered.splitlines() if "feature/second →" in line)
    assert "· review required" in second_line
