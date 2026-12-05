"""Notes-mode hotkey: merge primary into in-progress worktrees (O / Shift+O)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from evdev import ecodes

from src.code_review.models import ReviewSession
from src.hotkey.notes_help import HELP_SECTIONS
from src.hotkey.notes_mode import NotesModeController, WORKTREE_MERGE_KEYCODE
from src.notes.notes_store import NotesStore
from src.notes.worktree_behind import compute_behind_count
from src.notes.worktree_merge import merge_primary_into_worktree
from tests.test_notes_mode import RecordingOverlay, _TYPING_KEYS


def _git(cwd: Path, *args: str) -> str:
    """Run a real git command in ``cwd`` and return stripped stdout."""
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _init_repo(root: Path, name: str = "main") -> Path:
    """Create a real git repo with one base commit on its default branch."""
    repo = root / name
    repo.mkdir(parents=True)
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    (repo / "README.md").write_text("base\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "base")
    return repo


def _add_worktree(repo: Path, name: str) -> Path:
    """Add a linked worktree on a new branch cut from the current primary tip."""
    wt = repo.parent / name
    _git(repo, "worktree", "add", "-b", f"feat/{name}", str(wt))
    return wt


def _commit(checkout: Path, name: str, *, filename: str | None = None, text: str = "x\n") -> None:
    """Add one commit to ``checkout``."""
    path = checkout / (filename or f"{name}.txt")
    path.write_text(text)
    _git(checkout, "add", "-A")
    _git(checkout, "commit", "-m", name)


def _controller(
    tmp_path,
    *,
    in_progress=(),
    notes=(),
    blocked=(),
    worktree_merge_thread_runner=None,
    merge_prompt_run=None,
    merge_prompt_which=None,
    merge_prompt_sleep=None,
):
    """Build a notes controller with injectable merge collaborators."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    for note in notes:
        store.add(note)
    in_progress_store = NotesStore(path=path, collection="in_progress_notes")
    for note in in_progress:
        in_progress_store.add(note)
    blocked_store = NotesStore(path=path, collection="blocked_notes")
    for note in blocked:
        blocked_store.add(note)
    done_store = NotesStore(path=path, collection="done_notes")
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=overlay,
        in_progress_store=in_progress_store,
        blocked_store=blocked_store,
        done_store=done_store,
        worktree_merge_thread_runner=worktree_merge_thread_runner
        or (lambda target: target()),
        session_open_thread_runner=lambda target: target(),
        merge_prompt_run=merge_prompt_run,
        merge_prompt_which=merge_prompt_which
        or (lambda name: "/usr/bin/tmux" if name == "tmux" else None),
        merge_prompt_sleep=merge_prompt_sleep or (lambda _seconds: None),
    )
    return controller, overlay, store, in_progress_store, blocked_store, done_store


def _press(controller, code, *, shift=False, ctrl=False, alt=False):
    """Send a single key press through the notes handler."""
    shift_down = {ecodes.KEY_LEFTSHIFT} if shift else set()
    event = SimpleNamespace(code=code, value=1)
    return controller.handle(
        event,
        shift_down,
        ctrl_down=ctrl,
        alt_down=alt,
        meta_down=False,
    )


def _assign_worktree(store: NotesStore, text: str, worktree: Path) -> None:
    """Pin ``worktree`` onto the store entry whose text is ``text``."""
    for index, entry in enumerate(store.read_entries_sorted()):
        if entry.text == text:
            store.set_agent_worktree_at(index, str(worktree))
            return
    raise AssertionError(f"note {text!r} not in store")


def _focus_note(controller, text: str) -> None:
    """Move the browse cursor onto the row whose note text is ``text``."""
    for index in range(len(controller.notes)):
        entry = controller._entry_at_unified_index(index)
        if entry is not None and entry.text == text:
            controller.cursor = index
            return
    raise AssertionError(f"note {text!r} not on the browse list")


def test_unshifted_o_merges_only_the_highlighted_in_progress_worktree(tmp_path):
    repo_a = _init_repo(tmp_path / "a")
    wt_a = _add_worktree(repo_a, "task-a")
    _commit(repo_a, "primary-a")
    repo_b = _init_repo(tmp_path / "b")
    wt_b = _add_worktree(repo_b, "task-b")
    _commit(repo_b, "primary-b")
    assert compute_behind_count(wt_a) == 1
    assert compute_behind_count(wt_b) == 1

    controller, _overlay, store, ip_store, _blocked, _done = _controller(
        tmp_path,
        in_progress=("alpha", "beta"),
        notes=("todo-row",),
    )
    _assign_worktree(ip_store, "alpha", wt_a)
    _assign_worktree(ip_store, "beta", wt_b)
    controller.enter_view(from_top=True, paginated=False)
    _focus_note(controller, "alpha")

    _press(controller, WORKTREE_MERGE_KEYCODE)

    assert compute_behind_count(wt_a) == 0
    assert compute_behind_count(wt_b) == 1
    assert controller.mode == "view"
    assert controller._merge_instance_picker is None
    # Todo rows are untouched (notes data is not mutated by this feature).
    assert [entry.text for entry in store.read_entries_sorted()] == ["todo-row"]


def test_shift_o_merges_every_in_progress_worktree_and_skips_other_rows(tmp_path):
    repo_a = _init_repo(tmp_path / "a")
    wt_a = _add_worktree(repo_a, "task-a")
    _commit(repo_a, "primary-a")
    repo_b = _init_repo(tmp_path / "b")
    wt_b = _add_worktree(repo_b, "task-b")
    _commit(repo_b, "primary-b")
    repo_todo = _init_repo(tmp_path / "todo")
    wt_todo = _add_worktree(repo_todo, "todo-wt")
    _commit(repo_todo, "primary-todo")
    repo_blocked = _init_repo(tmp_path / "blocked")
    wt_blocked = _add_worktree(repo_blocked, "blocked-wt")
    _commit(repo_blocked, "primary-blocked")
    repo_done = _init_repo(tmp_path / "done")
    wt_done = _add_worktree(repo_done, "done-wt")
    _commit(repo_done, "primary-done")

    controller, _overlay, store, ip_store, blocked_store, done_store = _controller(
        tmp_path,
        in_progress=("alpha", "beta", "no-worktree"),
        notes=("todo-row",),
        blocked=("blocked-row",),
    )
    _assign_worktree(ip_store, "alpha", wt_a)
    _assign_worktree(ip_store, "beta", wt_b)
    _assign_worktree(store, "todo-row", wt_todo)
    _assign_worktree(blocked_store, "blocked-row", wt_blocked)
    done_store.add("done-row")
    _assign_worktree(done_store, "done-row", wt_done)
    controller.enter_view(from_top=True, paginated=False)
    _focus_note(controller, "todo-row")

    _press(controller, WORKTREE_MERGE_KEYCODE, shift=True)

    assert compute_behind_count(wt_a) == 0
    assert compute_behind_count(wt_b) == 0
    assert compute_behind_count(wt_todo) == 1
    assert compute_behind_count(wt_blocked) == 1
    assert compute_behind_count(wt_done) == 1
    assert controller.mode == "view"
    assert controller._merge_instance_picker is None


def test_merge_is_scheduled_off_the_hotkey_thread(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "lagging")
    _commit(repo, "primary-0")
    started: list = []

    def defer(target):
        started.append(target)

    controller, _overlay, _store, ip_store, _blocked, _done = _controller(
        tmp_path,
        in_progress=("alpha",),
        worktree_merge_thread_runner=defer,
    )
    _assign_worktree(ip_store, "alpha", wt)
    controller.enter_view(from_top=True, paginated=False)
    _focus_note(controller, "alpha")

    _press(controller, WORKTREE_MERGE_KEYCODE)

    assert started, "handler must arm a worker and return without running git"
    assert compute_behind_count(wt) == 1
    started[0]()
    assert compute_behind_count(wt) == 0


def test_todo_or_missing_worktree_is_a_noop(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "lagging")
    _commit(repo, "primary-0")
    controller, _overlay, store, ip_store, _blocked, _done = _controller(
        tmp_path,
        in_progress=("no-tree",),
        notes=("todo-row",),
    )
    _assign_worktree(store, "todo-row", wt)
    controller.enter_view(from_top=True, paginated=False)
    _focus_note(controller, "todo-row")
    _press(controller, WORKTREE_MERGE_KEYCODE)
    assert compute_behind_count(wt) == 1
    _focus_note(controller, "no-tree")
    _press(controller, WORKTREE_MERGE_KEYCODE)
    assert compute_behind_count(wt) == 1
    assert controller.mode == "view"


def test_clean_merge_does_not_open_the_instance_picker(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "lagging")
    _commit(repo, "primary-0")
    controller, overlay, _store, ip_store, _blocked, _done = _controller(
        tmp_path,
        in_progress=("alpha",),
    )
    _assign_worktree(ip_store, "alpha", wt)
    session = ReviewSession(
        token="tok",
        note_id=ip_store.read_entries_sorted()[0].id,
        project_path=str(wt),
        project_name="Demo",
        kind="grok",
        instance_number=1,
        task_description="fix things",
    )
    controller.set_review_session_provider(lambda: [session])
    controller.set_live_tmux_provider(lambda _note_id: "acc-grok-1")
    controller.enter_view(from_top=True, paginated=False)
    _focus_note(controller, "alpha")

    _press(controller, WORKTREE_MERGE_KEYCODE)

    assert compute_behind_count(wt) == 0
    assert controller.mode == "view"
    assert controller._merge_instance_picker is None
    rendered = "\n".join(
        call[1] for call in overlay.calls if call and call[0] == "update"
    )
    assert "pick an LLM instance" not in rendered


def test_conflicted_merge_opens_picker_and_sends_shipped_prompt(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "clash")
    (wt / "README.md").write_text("worktree side\n")
    _git(wt, "add", "README.md")
    _git(wt, "commit", "-m", "worktree edit")
    (repo / "README.md").write_text("primary side\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "primary edit")
    seeded = merge_primary_into_worktree(wt)
    assert seeded.conflicted

    sends: list[list[str]] = []

    def fake_run(command, **_kwargs):
        sends.append(list(command))
        return subprocess.CompletedProcess(list(command), 0, stdout="", stderr="")

    controller, overlay, _store, ip_store, _blocked, _done = _controller(
        tmp_path,
        in_progress=("alpha",),
        merge_prompt_run=fake_run,
    )
    _assign_worktree(ip_store, "alpha", wt)
    note_id = ip_store.read_entries_sorted()[0].id
    session = ReviewSession(
        token="tok",
        note_id=note_id,
        project_path=str(wt),
        project_name="Demo",
        kind="grok",
        instance_number=2,
        task_description="other task",
    )
    controller.set_review_session_provider(lambda: [session])
    controller.set_live_tmux_provider(
        lambda wanted: "acc-grok-2" if wanted == note_id else None
    )
    controller.enter_view(from_top=True, paginated=False)
    _focus_note(controller, "alpha")

    _press(controller, WORKTREE_MERGE_KEYCODE)

    assert controller.mode == "merge_instance"
    picker = overlay.last_update()
    assert "merge conflict" in picker.lower()
    assert "grok #2" in picker
    assert "pick an LLM instance" in picker

    _press(controller, ecodes.KEY_ENTER)

    assert controller.mode == "view"
    typed = [cmd for cmd in sends if cmd[:3] == ["tmux", "send-keys", "-t"]]
    assert typed, "conflict-fix prompt must go through tmux send-keys"
    literal = next(cmd for cmd in typed if "-l" in cmd)
    prompt = literal[-1]
    assert "conflict" in prompt.lower()
    assert str(wt.resolve()) in prompt
    assert "README.md" in prompt
    assert "acc-grok-2" in literal


def test_worktree_merge_keys_documented_in_the_help_catalog():
    """O and Shift+O are documented in GIT as merge-primary-into-worktree."""
    git_entries = [
        (entry.keys, entry.action.lower())
        for section in HELP_SECTIONS
        if section.title == "GIT"
        for entry in section.entries
    ]
    unshifted = next(action for keys, action in git_entries if keys == "O")
    shifted = next(action for keys, action in git_entries if keys == "Shift+O")
    assert "merge" in unshifted
    assert "primary" in unshifted or "master" in unshifted
    assert "worktree" in unshifted
    assert "merge" in shifted
    assert "primary" in shifted or "master" in shifted
    assert "in-progress" in shifted or "every" in shifted
