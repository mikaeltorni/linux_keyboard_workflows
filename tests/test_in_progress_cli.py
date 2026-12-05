"""Tests for the terminal-launched in-progress note bridge."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import src.notes.in_progress_cli as in_progress_cli
from src.notes.browse_filter import FILTER_NONE, BrowseFilterState, filter_browse_entries
from src.notes.in_progress_cli import add_in_progress_note, mark_in_progress_done
from src.notes.notes_store import MAX_PROJECTS, NotesStore


def _seed_project(path, project_path):
    """Create a project tag whose path can be matched by a terminal launch."""
    store = NotesStore(path=path, collection="in_progress_notes")
    project = store.add_project("Demo", (200, 100, 30))
    store.set_project_path(project.id, str(project_path))
    return project.id


def test_add_in_progress_preserves_prompt_metadata_and_project(tmp_path, monkeypatch):
    """A terminal prompt is stored in the active collection with launch metadata."""
    notes_file = tmp_path / "notes.json"
    project_id = _seed_project(notes_file, tmp_path)
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))

    result = add_in_progress_note(
        "  quick   terminal idea  ",
        project_dir=tmp_path,
        project_path=str(tmp_path) + "/",
        harness="cca",
        model="opus-test",
        effort="high",
    )

    assert result["note_id"]
    assert result["notes_file"] == str(notes_file)
    entry = NotesStore(path=notes_file, collection="in_progress_notes").read_entries_sorted()[0]
    assert entry.text == "quick terminal idea"
    assert entry.project == project_id
    assert entry.agent_harness == "cca"
    assert entry.agent_model == "opus-test"
    assert entry.agent_effort == "high"


def test_add_in_progress_matches_a_worktree_to_its_configured_project(
    tmp_path, monkeypatch
):
    """A launch inside a linked worktree inherits the main checkout's project tag."""
    repo = tmp_path / "demo"
    worktree = tmp_path / "demo-wt-feature"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "test@example.invalid"],
        check=True,
    )
    (repo / "README.md").write_text("demo\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "init"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-qb", "feat/test", str(worktree)],
        check=True,
    )
    notes_file = tmp_path / "notes.json"
    project_id = _seed_project(notes_file, repo)
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))

    add_in_progress_note(
        "worktree idea",
        project_dir=tmp_path,
        project_path=str(worktree),
        harness="ca",
    )

    entry = NotesStore(path=notes_file, collection="in_progress_notes").read_entries_sorted()[0]
    assert entry.project == project_id


def test_add_in_progress_blank_prompt_is_a_noop(tmp_path, monkeypatch):
    """Blank terminal input must not create an in-progress note."""
    notes_file = tmp_path / "notes.json"
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))

    result = add_in_progress_note("  ", project_dir=tmp_path)

    assert result == {
        "note_id": None,
        "notes_file": str(notes_file),
        "similar_notes": [],
    }
    assert NotesStore(path=notes_file, collection="in_progress_notes").read_entries_sorted() == []


def test_add_in_progress_uses_the_running_session_copy_without_override(
    tmp_path, monkeypatch
):
    """Without an explicit file, the bridge writes the same session copy as the app."""
    monkeypatch.delenv("PHRASE_AUTOMATION_NOTES_FILE", raising=False)
    monkeypatch.setenv(
        "PHRASE_AUTOMATION_NOTES_GIT_CONFIG",
        str(tmp_path / "missing-notes-git.conf"),
    )
    session_file = tmp_path / ".notes-session" / "notes.json"
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_SESSION_FILE", str(session_file))

    result = add_in_progress_note("session-backed prompt", project_dir=tmp_path)

    assert result["notes_file"] == str(session_file)
    assert session_file.exists()
    assert NotesStore(path=session_file, collection="in_progress_notes").read_entries_sorted()[
        0
    ].text == "session-backed prompt"


def test_add_in_progress_prefers_the_tmux_active_worktree_over_stale_env(
    tmp_path, monkeypatch
):
    """A stale inherited project-dir variable cannot select an inactive session copy."""
    stale_root = tmp_path / "stale"
    active_root = tmp_path / "active"
    monkeypatch.setenv(
        "PHRASE_AUTOMATION_NOTES_FILE",
        str(stale_root / ".notes-session" / "notes.json"),
    )
    monkeypatch.delenv("PHRASE_AUTOMATION_NOTES_SESSION_FILE", raising=False)
    monkeypatch.setenv("PHRASE_AUTOMATION_PROJECT_DIR", str(stale_root))
    monkeypatch.setenv(
        "PHRASE_AUTOMATION_NOTES_GIT_CONFIG",
        str(tmp_path / "missing-notes-git.conf"),
    )
    monkeypatch.setattr(
        in_progress_cli,
        "_tmux_active_project_dir",
        lambda: active_root,
    )

    result = add_in_progress_note("active worktree prompt")

    assert result["notes_file"] == str(active_root / ".notes-session" / "notes.json")
    assert not (stale_root / ".notes-session" / "notes.json").exists()


def test_resolve_project_dir_prefers_the_tmux_active_worktree(tmp_path, monkeypatch):
    """Machine commands and their logs share the worktree selected by the app."""
    stale_root = tmp_path / "stale"
    active_root = tmp_path / "active"
    monkeypatch.setenv("PHRASE_AUTOMATION_PROJECT_DIR", str(stale_root))
    monkeypatch.setattr(
        in_progress_cli,
        "_tmux_active_project_dir",
        lambda: active_root,
    )

    assert in_progress_cli.resolve_project_dir() == active_root.resolve()


def test_add_in_progress_preserves_legacy_root_notes_before_app_start(
    tmp_path, monkeypatch
):
    """A terminal launch cannot overwrite an unseeded legacy notes file."""
    monkeypatch.delenv("PHRASE_AUTOMATION_NOTES_FILE", raising=False)
    monkeypatch.setenv(
        "PHRASE_AUTOMATION_NOTES_GIT_CONFIG",
        str(tmp_path / "missing-notes-git.conf"),
    )
    monkeypatch.setenv(
        "PHRASE_AUTOMATION_NOTES_SESSION_FILE",
        str(tmp_path / ".notes-session" / "notes.json"),
    )
    (tmp_path / "notes.txt").write_text("legacy idea\n", encoding="utf-8")

    add_in_progress_note("terminal idea", project_dir=tmp_path)

    session_file = tmp_path / ".notes-session" / "notes.json"
    in_progress = NotesStore(
        path=session_file,
        collection="in_progress_notes",
    ).read_entries_sorted()
    current = NotesStore(
        path=session_file,
        collection="current_notes",
    ).read_entries_sorted()
    assert {entry.text for entry in in_progress} == {"terminal idea"}
    assert {entry.text for entry in current} == {"legacy idea"}


def test_mark_in_progress_done_moves_linked_note_and_preserves_metadata(tmp_path):
    """The tracker completion bridge archives exactly the linked note."""
    notes_file = tmp_path / "notes.json"
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    store.add(
        "finish this",
        note_id="note-1",
        project=None,
        agent_harness="ca",
        agent_model="codex-test",
        agent_effort="low",
    )

    assert mark_in_progress_done("note-1", notes_file=notes_file)
    assert NotesStore(path=notes_file, collection="in_progress_notes").read_entries_sorted() == []
    done = NotesStore(path=notes_file, collection="done_notes").read_entries_sorted()
    assert done[0].id == "note-1"
    assert done[0].agent_harness == "ca"
    assert done[0].agent_model == "codex-test"


def test_mark_in_progress_done_rejects_unknown_note(tmp_path):
    """A missing id fails rather than reporting a false completion."""
    assert not mark_in_progress_done("missing", notes_file=tmp_path / "notes.json")


def test_mark_in_progress_done_preserves_additive_note_fields(tmp_path):
    """Moving a note must retain fields written by a newer checkout."""
    notes_file = tmp_path / "notes.json"
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    store.add("future metadata", note_id="note-future")
    document = json.loads(notes_file.read_text(encoding="utf-8"))
    document["in_progress_notes"][0]["future_field"] = {"kept": True}
    notes_file.write_text(json.dumps(document), encoding="utf-8")

    assert mark_in_progress_done("note-future", notes_file=notes_file)
    moved = json.loads(notes_file.read_text(encoding="utf-8"))["done_notes"][0]
    assert moved["future_field"] == {"kept": True}


def test_add_in_progress_known_path_does_not_prompt(tmp_path, monkeypatch):
    """An already-registered launch path tags the note without offering to add."""
    notes_file = tmp_path / "notes.json"
    project_id = _seed_project(notes_file, tmp_path / "known-repo")
    (tmp_path / "known-repo").mkdir()
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))
    prompts: list[str] = []

    add_in_progress_note(
        "known path prompt",
        project_dir=tmp_path,
        project_path=str(tmp_path / "known-repo"),
        prompt_project_identifier=lambda path, name: prompts.append(path) or "nope",
    )

    assert prompts == []
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    assert store.read_entries_sorted()[0].project == project_id
    assert len(store.read_projects()) == 1


def test_add_in_progress_unknown_path_accept_creates_project(
    tmp_path, monkeypatch
):
    """Confirming a typed identifier registers random color and tags the note."""
    notes_file = tmp_path / "notes.json"
    launch = tmp_path / "rocket-ship"
    launch.mkdir()
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))
    fixed_color = (11, 22, 33)
    seen: list[tuple[str, str]] = []
    binds: list[tuple[str, str]] = []

    def prompt(path: str, suggested: str) -> str:
        seen.append((path, suggested))
        return "kwad"

    monkeypatch.setattr(
        in_progress_cli,
        "_register_project_jump_binding",
        lambda sequence, path, logger=None: binds.append((sequence, path)) or True,
    )
    monkeypatch.setattr(in_progress_cli, "_soft_reload_app_bindings", lambda logger=None: None)

    result = add_in_progress_note(
        "new project prompt",
        project_dir=tmp_path,
        project_path=str(launch),
        prompt_project_identifier=prompt,
        random_color=lambda: fixed_color,
    )

    assert result["note_id"]
    assert seen == [(str(launch.resolve()), "rocket-ship")]
    assert binds == [("kwad", str(launch.resolve()))]
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    projects = store.read_projects()
    assert len(projects) == 1
    project = projects[0]
    assert project.name == "kwad"
    assert project.color == fixed_color
    assert Path(project.path).resolve() == launch.resolve()
    assert store.read_entries_sorted()[0].project == project.id


def test_add_in_progress_unknown_path_decline_leaves_untagged(
    tmp_path, monkeypatch
):
    """Cancelling the identifier dialog creates no project and leaves the note untagged."""
    notes_file = tmp_path / "notes.json"
    launch = tmp_path / "orphan-repo"
    launch.mkdir()
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))

    add_in_progress_note(
        "declined project",
        project_dir=tmp_path,
        project_path=str(launch),
        prompt_project_identifier=lambda path, name: None,
        random_color=lambda: (1, 2, 3),
    )

    store = NotesStore(path=notes_file, collection="in_progress_notes")
    assert store.read_projects() == []
    assert store.read_entries_sorted()[0].project is None


def test_add_in_progress_unknown_path_blank_identifier_skips(tmp_path, monkeypatch):
    """Blank identifier (Enter on cleared field) records an untagged note."""
    notes_file = tmp_path / "notes.json"
    launch = tmp_path / "silent-repo"
    launch.mkdir()
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))

    result = add_in_progress_note(
        "silent launch",
        project_dir=tmp_path,
        project_path=str(launch),
        prompt_project_identifier=lambda path, name: "  ",
    )

    assert result["note_id"]
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    assert store.read_projects() == []
    assert store.read_entries_sorted()[0].project is None


def test_default_prompt_project_identifier_prefers_gtk_dialog(monkeypatch):
    """Default prompt uses the always-on-top GTK dialog first."""
    monkeypatch.setattr(
        in_progress_cli,
        "_gtk_project_identifier_dialog",
        lambda path, suggested: "kwad",
    )
    monkeypatch.setattr(
        in_progress_cli,
        "_zenity_project_identifier_dialog",
        lambda path, suggested: (_ for _ in ()).throw(AssertionError("zenity")),
    )
    assert (
        in_progress_cli._default_prompt_project_identifier(
            "/home/mk/projects/webar-demo", "webar-demo"
        )
        == "kwad"
    )


def test_default_prompt_project_identifier_falls_back_to_zenity(monkeypatch):
    """When GTK cannot start, Zenity entry is used and stays until Enter/cancel."""
    calls: list[list[str]] = []

    class _Result:
        returncode = 0
        stdout = "WebAR\n"

    def fake_run(cmd, **kwargs):
        calls.append(list(cmd))
        return _Result()

    monkeypatch.setattr(
        in_progress_cli,
        "_gtk_project_identifier_dialog",
        lambda path, suggested: (_ for _ in ()).throw(RuntimeError("no gtk")),
    )
    monkeypatch.setattr(in_progress_cli.subprocess, "run", fake_run)

    got = in_progress_cli._default_prompt_project_identifier(
        "/home/mk/projects/webar-demo", "webar-demo"
    )

    assert got == "WebAR"
    assert calls and calls[0][0] == "zenity"
    assert "--entry" in calls[0]
    assert any(part.startswith("--entry-text=webar-demo") for part in calls[0])


def test_default_prompt_project_identifier_cancel_returns_none(monkeypatch):
    """Cancel fails closed without a project name."""
    monkeypatch.setattr(
        in_progress_cli,
        "_gtk_project_identifier_dialog",
        lambda path, suggested: None,
    )
    assert (
        in_progress_cli._default_prompt_project_identifier("/tmp/x", "x") is None
    )


def test_gtk_dialog_builds_window_with_focus_and_selection(monkeypatch):
    """GTK dialog keeps above, selects suggestion text, Enter confirms."""
    created: dict[str, object] = {}

    class FakeEntry:
        def __init__(self) -> None:
            self._text = ""
            self.selected: tuple[int, int] | None = None
            self.focused = False

        def set_text(self, text: str) -> None:
            self._text = text

        def get_text(self) -> str:
            return self._text

        def set_activates_default(self, *_: object) -> None:
            return None

        def set_visibility(self, *_: object) -> None:
            return None

        def set_can_focus(self, *_: object) -> None:
            return None

        def grab_focus(self) -> None:
            self.focused = True

        def select_region(self, start: int, end: int) -> None:
            self.selected = (start, end)

        def connect(self, *_: object) -> None:
            return None

    class FakeButton:
        def __init__(self, label: str = "") -> None:
            self.label = label

        def get_style_context(self) -> object:
            return type("Ctx", (), {"add_class": lambda *a, **k: None})()

        def set_can_default(self, *_: object) -> None:
            return None

        def connect(self, *_: object) -> None:
            return None

    class FakeLabel:
        def __init__(self, label: str = "") -> None:
            self.label = label

        def set_markup(self, *_: object) -> None:
            return None

        def set_halign(self, *_: object) -> None:
            return None

        def set_line_wrap(self, *_: object) -> None:
            return None

        def set_max_width_chars(self, *_: object) -> None:
            return None

    class FakeBox:
        def __init__(self, **_: object) -> None:
            self.children: list[object] = []

        def set_margin_top(self, *_: object) -> None:
            return None

        def set_margin_bottom(self, *_: object) -> None:
            return None

        def set_margin_start(self, *_: object) -> None:
            return None

        def set_margin_end(self, *_: object) -> None:
            return None

        def set_halign(self, *_: object) -> None:
            return None

        def pack_start(self, child: object, *_: object) -> None:
            self.children.append(child)

    class FakeWindow:
        def __init__(self, **_: object) -> None:
            created["window"] = self
            self.keep_above = False
            self.modal = False
            self.default = None
            self.handlers: dict[str, object] = {}

        def set_title(self, *_: object) -> None:
            return None

        def set_modal(self, value: bool) -> None:
            self.modal = value

        def set_keep_above(self, value: bool) -> None:
            self.keep_above = value

        def set_resizable(self, *_: object) -> None:
            return None

        def set_default_size(self, *_: object) -> None:
            return None

        def set_position(self, *_: object) -> None:
            return None

        def set_type_hint(self, *_: object) -> None:
            return None

        def set_urgency_hint(self, *_: object) -> None:
            return None

        def set_accept_focus(self, *_: object) -> None:
            return None

        def set_focus_on_map(self, *_: object) -> None:
            return None

        def set_skip_taskbar_hint(self, *_: object) -> None:
            return None

        def add(self, *_: object) -> None:
            return None

        def set_default(self, widget: object) -> None:
            self.default = widget

        def connect(self, name: str, handler: object) -> None:
            self.handlers[name] = handler

        def show_all(self) -> None:
            return None

        def present(self) -> None:
            return None

        def destroy(self) -> None:
            return None

    entry = FakeEntry()

    class FakeGtk:
        Window = FakeWindow
        WindowType = type("WT", (), {"TOPLEVEL": 0})()
        WindowPosition = type("WP", (), {"CENTER": 0})()
        Box = FakeBox
        Label = FakeLabel
        Entry = lambda *a, **k: entry  # noqa: E731
        Button = FakeButton
        Orientation = type("O", (), {"VERTICAL": 0, "HORIZONTAL": 1})()
        Align = type("A", (), {"START": 0, "END": 1})()

        @staticmethod
        def main() -> None:
            # Simulate user replacing the suggestion with kwad and confirming.
            entry.set_text("kwad")
            handler = created["window"].handlers.get("key-press-event")
            assert created["window"].keep_above is True
            assert created["window"].modal is True
            assert entry.focused is True
            assert entry.selected == (0, -1)
            # Call OK via activate path stored on entry.connect - use ok_btn via default
            created["window"].default  # exists
            # Directly invoke finish by calling the activate handler registered on entry
            # Entry.connect was no-op; trigger via ok button's first connect is also no-op.
            # Drive through _gtk by patching Entry.connect to capture activate.

        @staticmethod
        def main_quit() -> None:
            return None

    # Re-run dialog with connect capturing activate
    activate_handlers: list = []

    def entry_connect(name: str, handler: object) -> None:
        if name == "activate":
            activate_handlers.append(handler)

    entry.connect = entry_connect  # type: ignore[method-assign]

    class FakeGtk2(FakeGtk):
        @staticmethod
        def main() -> None:
            assert created["window"].keep_above is True
            assert entry.focused is True
            assert entry.selected == (0, -1)
            entry.set_text("kwad")
            assert activate_handlers
            activate_handlers[0](entry)

    class FakeGdk:
        WindowTypeHint = type("WTH", (), {"DIALOG": 0})()
        KEY_Escape = 65307

    class FakeGLib:
        @staticmethod
        def idle_add(fn):  # noqa: ANN001
            fn()
            return 0

        @staticmethod
        def timeout_add(_ms, fn):  # noqa: ANN001
            fn()
            return 0

        @staticmethod
        def timeout_add_seconds(_s, fn):  # noqa: ANN001
            return 0

    import sys
    import types

    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *a, **k: None  # type: ignore[attr-defined]
    repo = types.ModuleType("gi.repository")
    repo.Gtk = FakeGtk2  # type: ignore[attr-defined]
    repo.Gdk = FakeGdk  # type: ignore[attr-defined]
    repo.GLib = FakeGLib  # type: ignore[attr-defined]
    gi_mod.repository = repo  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "gi", gi_mod)
    monkeypatch.setitem(sys.modules, "gi.repository", repo)

    got = in_progress_cli._gtk_project_identifier_dialog(
        "/home/mk/projects/webar-demo", "webar-demo"
    )
    assert got == "kwad"
    assert entry._text == "kwad"


def test_add_in_progress_unknown_worktree_binds_main_checkout(
    tmp_path, monkeypatch
):
    """Confirming a worktree path binds the main checkout; suggested name is basename."""
    repo = tmp_path / "main-app"
    worktree = tmp_path / "main-app-wt-feature"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "test@example.invalid"],
        check=True,
    )
    (repo / "README.md").write_text("app\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "init"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-qb", "feat/x", str(worktree)],
        check=True,
    )
    notes_file = tmp_path / "notes.json"
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))
    seen: list[tuple[str, str]] = []

    def prompt(path: str, suggested: str) -> str:
        seen.append((path, suggested))
        return suggested

    monkeypatch.setattr(
        in_progress_cli,
        "_register_project_jump_binding",
        lambda sequence, path, logger=None: True,
    )
    monkeypatch.setattr(in_progress_cli, "_soft_reload_app_bindings", lambda logger=None: None)

    add_in_progress_note(
        "worktree new project",
        project_dir=tmp_path,
        project_path=str(worktree),
        prompt_project_identifier=prompt,
        random_color=lambda: (9, 8, 7),
    )

    store = NotesStore(path=notes_file, collection="in_progress_notes")
    project = store.read_projects()[0]
    assert seen == [(str(repo.resolve()), "main-app")]
    assert project.name == "main-app"
    assert Path(project.path).resolve() == repo.resolve()
    assert store.read_entries_sorted()[0].project == project.id


def test_add_in_progress_full_project_list_still_records_untagged_note(
    tmp_path, monkeypatch
):
    """A full project list must not drop the note when the user confirms the dialog."""
    notes_file = tmp_path / "notes.json"
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    for index in range(MAX_PROJECTS):
        created = store.add_project(f"p{index}", (index % 256, 0, 0))
        assert created is not None
    launch = tmp_path / "overflow-app"
    launch.mkdir()
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))

    monkeypatch.setattr(
        in_progress_cli,
        "_register_project_jump_binding",
        lambda sequence, path, logger=None: True,
    )
    monkeypatch.setattr(in_progress_cli, "_soft_reload_app_bindings", lambda logger=None: None)

    result = add_in_progress_note(
        "still record me",
        project_dir=tmp_path,
        project_path=str(launch),
        prompt_project_identifier=lambda path, name: "Overflow",
        random_color=lambda: (9, 9, 9),
    )

    assert result["note_id"]
    reloaded = NotesStore(path=notes_file, collection="in_progress_notes")
    assert len(reloaded.read_projects()) == MAX_PROJECTS
    assert reloaded.read_entries_sorted()[0].project is None
    assert reloaded.read_entries_sorted()[0].text == "still record me"


def test_jump_sequence_from_identifier_strips_to_alnum():
    """§ sequences come from the typed identifier, lowercased alphanumeric."""
    assert in_progress_cli._jump_sequence_from_identifier("Kwad") == "kwad"
    assert in_progress_cli._jump_sequence_from_identifier("  my-app ") == "myapp"
    assert in_progress_cli._jump_sequence_from_identifier("§kwad") == "kwad"


def test_register_project_jump_binding_writes_default_json(tmp_path, monkeypatch):
    """Jump bind writes §sequence into the live default.json without scripts import."""
    config = tmp_path / "default.json"
    target = tmp_path / "webar-demo"
    target.mkdir()
    config.write_text(
        json.dumps(
            {
                "section_keycodes": ["KEY_GRAVE"],
                "section_chars": ["§"],
                "bindings": [
                    {
                        "sequence": "ki",
                        "action": "command_overlay",
                        "description": "kitty",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        in_progress_cli,
        "resolve_project_dir",
        lambda project_dir=None: tmp_path,
    )
    # Avoid git commit noise in the temp tree.
    monkeypatch.setattr(
        in_progress_cli.subprocess,
        "run",
        lambda *a, **k: type("R", (), {"returncode": 0})(),
    )
    from src.debug_logger import DebugLogger

    ok = in_progress_cli._register_project_jump_binding(
        "kwad",
        str(target),
        logger=DebugLogger(console_output=False),
    )
    assert ok is True
    data = json.loads(config.read_text(encoding="utf-8"))
    hits = [
        b
        for b in data["bindings"]
        if isinstance(b, dict) and b.get("sequence") == "kwad"
    ]
    assert len(hits) == 1
    assert Path(hits[0]["path"]).resolve() == target.resolve()
    assert hits[0]["action"] == "change_directory"


def test_default_prompt_enables_keyboard_passthrough(monkeypatch):
    """Dialog open sets pass-through so the interceptor does not steal keys."""
    states: list[str] = []

    monkeypatch.setattr(
        in_progress_cli,
        "enable_keyboard_passthrough",
        lambda: states.append("on"),
    )
    monkeypatch.setattr(
        in_progress_cli,
        "disable_keyboard_passthrough",
        lambda: states.append("off"),
    )
    monkeypatch.setattr(
        in_progress_cli,
        "_gtk_project_identifier_dialog",
        lambda path, suggested: "kwad",
    )

    assert (
        in_progress_cli._default_prompt_project_identifier("/tmp/p", "p") == "kwad"
    )
    assert states == ["on", "off"]


def test_keyboard_passthrough_flag_roundtrip(tmp_path, monkeypatch):
    """Pass-through flag create/remove is visible to the interceptor probe."""
    flag = tmp_path / "keyboard_passthrough"
    monkeypatch.setattr(
        "src.keyboard_passthrough._PASSTHROUGH_FLAG",
        flag,
    )
    from src import keyboard_passthrough as kp

    assert not kp.keyboard_passthrough_enabled()
    kp.enable_keyboard_passthrough()
    assert kp.keyboard_passthrough_enabled()
    assert flag.is_file()
    kp.disable_keyboard_passthrough()
    assert not kp.keyboard_passthrough_enabled()


def test_default_project_display_name_pascal_cases_tokens():
    """Folder basenames become PascalCase display names for new projects."""
    assert in_progress_cli.default_project_display_name("prompt_challenge_generator") == (
        "PromptChallengeGenerator"
    )
    assert in_progress_cli.default_project_display_name("ARC-AGI-3-Agents") == "ArcAgi3Agents"
    assert in_progress_cli.default_project_display_name("pxpipe") == "Pxpipe"
    assert in_progress_cli.default_project_display_name(
        "FluxImageGenerationAgentSystem"
    ) == "FluxImageGenerationAgentSystem"


def test_register_project_for_path_creates_project_and_binds_jump(tmp_path, monkeypatch):
    """Non-interactive registration creates a path-tagged project and jump bind."""
    notes_file = tmp_path / "notes.json"
    launch = tmp_path / "coding_tools"
    launch.mkdir()
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))
    binds: list[tuple[str, str]] = []
    reloads: list[int] = []
    monkeypatch.setattr(
        in_progress_cli,
        "_register_project_jump_binding",
        lambda sequence, path, logger=None: binds.append((sequence, path)) or True,
    )
    monkeypatch.setattr(
        in_progress_cli,
        "_soft_reload_app_bindings",
        lambda logger=None: reloads.append(1),
    )

    result = in_progress_cli.register_project_for_path(
        str(launch),
        project_dir=tmp_path,
        random_color=lambda: (10, 20, 30),
    )

    assert result["status"] == "created"
    assert result["name"] == "CodingTools"
    assert result["project_id"]
    assert Path(result["path"]).resolve() == launch.resolve()
    assert result["color"] == [10, 20, 30]
    assert result["jump_bound"] is True
    assert binds  # sequence is path-derived (e.g. ct)
    assert binds[0][1] == str(launch.resolve())
    assert reloads == [1]
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    projects = store.read_projects()
    assert len(projects) == 1
    assert projects[0].name == "CodingTools"
    assert Path(projects[0].path).resolve() == launch.resolve()


def test_register_project_for_path_is_idempotent_for_same_path(tmp_path, monkeypatch):
    """Re-registering an already-tagged path returns exists without duplicating."""
    notes_file = tmp_path / "notes.json"
    launch = tmp_path / "pxpipe"
    launch.mkdir()
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))
    monkeypatch.setattr(
        in_progress_cli,
        "_register_project_jump_binding",
        lambda sequence, path, logger=None: True,
    )
    monkeypatch.setattr(in_progress_cli, "_soft_reload_app_bindings", lambda logger=None: None)

    first = in_progress_cli.register_project_for_path(
        str(launch),
        name="Pxpipe",
        project_dir=tmp_path,
        random_color=lambda: (1, 2, 3),
        reload_bindings=False,
    )
    second = in_progress_cli.register_project_for_path(
        str(launch),
        name="OtherName",
        project_dir=tmp_path,
        random_color=lambda: (4, 5, 6),
        reload_bindings=False,
    )

    assert first["status"] == "created"
    assert second["status"] == "exists"
    assert second["project_id"] == first["project_id"]
    assert second["name"] == "Pxpipe"
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    assert len(store.read_projects()) == 1


def test_register_project_for_path_rejects_missing_directory(tmp_path, monkeypatch):
    """A non-directory path fails closed without creating a project."""
    notes_file = tmp_path / "notes.json"
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))
    missing = tmp_path / "does-not-exist"

    result = in_progress_cli.register_project_for_path(
        str(missing),
        project_dir=tmp_path,
        reload_bindings=False,
    )

    assert result["status"] == "error"
    assert "not a directory" in (result.get("detail") or "").lower()
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    assert store.read_projects() == []


def test_register_project_for_path_honors_explicit_name_and_skips_jump(
    tmp_path, monkeypatch
):
    """Explicit name is stored; bind_jump=False leaves hotkeys untouched."""
    notes_file = tmp_path / "notes.json"
    launch = tmp_path / "scripts"
    launch.mkdir()
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))
    binds: list[tuple[str, str]] = []
    monkeypatch.setattr(
        in_progress_cli,
        "_register_project_jump_binding",
        lambda sequence, path, logger=None: binds.append((sequence, path)) or True,
    )
    monkeypatch.setattr(in_progress_cli, "_soft_reload_app_bindings", lambda logger=None: None)

    result = in_progress_cli.register_project_for_path(
        str(launch),
        name="Handy Scripts",
        label="scr",
        project_dir=tmp_path,
        bind_jump=False,
        random_color=lambda: (7, 8, 9),
        reload_bindings=False,
    )

    assert result["status"] == "created"
    assert result["name"] == "Handy Scripts"
    assert result["jump_bound"] is False
    assert binds == []
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    project = store.read_projects()[0]
    assert project.name == "Handy Scripts"
    assert project.label == "scr"


def test_add_in_progress_expands_browse_filter_so_project_note_is_visible(
    tmp_path, monkeypatch
):
    """Terminal ca notes for a filtered-out project become visible after add.

    Reproduces the UV openrouter / CAT failure mode: the bridge stored the row
    but an active project whitelist omitted the launch project, so browse hid it.
    """
    notes_file = tmp_path / "notes.json"
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    visible = store.add_project("Visible", (10, 20, 30))
    cat = store.add_project("CAT", (40, 50, 60))
    store.set_project_path(cat.id, str(tmp_path))
    # Active whitelist like the live session: several projects, no CAT.
    store.write_browse_filters(
        BrowseFilterState(projects=[visible.id, FILTER_NONE])
    )

    result = add_in_progress_note(
        "make mvp with UV openrouter python using gpt5.6 luna to ping the model",
        project_dir=tmp_path,
        project_path=str(tmp_path),
        harness="ca",
        model="gpt-6-astra",
        effort="low",
    )

    assert result["note_id"]
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    filters = store.read_browse_filters()
    assert cat.id in filters.projects
    assert visible.id in filters.projects  # pre-existing selection preserved
    entries = store.read_entries_sorted()
    filtered = filter_browse_entries(
        entries,
        project_filter=set(filters.projects),
        group_filter=set(filters.groups),
        tag_filter=set(filters.tags),
        harness_filter=set(filters.harness),
        model_filter=set(filters.model),
        effort_filter=set(filters.effort),
        groups=store.read_groups(),
    )
    assert any(entry.id == result["note_id"] for entry in filtered)
    note = next(entry for entry in entries if entry.id == result["note_id"])
    assert note.agent_harness == "ca"
    assert note.agent_model == "gpt-6-astra"
    assert note.project == cat.id


def test_add_in_progress_expands_harness_filter_when_active(tmp_path, monkeypatch):
    """An active harness whitelist gains the launch harness so the row is visible."""
    notes_file = tmp_path / "notes.json"
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    store.write_browse_filters(BrowseFilterState(harness=["cca"]))

    result = add_in_progress_note(
        "terminal ca under harness filter",
        project_dir=tmp_path,
        harness="ca",
        model="gpt-6-astra",
    )

    assert result["note_id"]
    filters = NotesStore(path=notes_file, collection="in_progress_notes").read_browse_filters()
    assert set(filters.harness) == {"cca", "ca"}


def test_add_in_progress_leaves_empty_browse_filters_untouched(tmp_path, monkeypatch):
    """Empty filter dimensions mean show-all; the bridge must not invent a whitelist."""
    notes_file = tmp_path / "notes.json"
    project_id = _seed_project(notes_file, tmp_path)
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))

    add_in_progress_note(
        "no filter active",
        project_dir=tmp_path,
        project_path=str(tmp_path),
        harness="ca",
    )

    filters = NotesStore(path=notes_file, collection="in_progress_notes").read_browse_filters()
    assert filters.projects == []
    assert filters.harness == []
    # Note still stored and tagged.
    entry = NotesStore(path=notes_file, collection="in_progress_notes").read_entries_sorted()[0]
    assert entry.project == project_id
    assert entry.agent_harness == "ca"


def test_resolve_project_dir_canonicalizes_a_worktree_package_checkout(
    tmp_path, monkeypatch
):
    """A ``pa`` installed from a linked worktree still writes the live notes.

    The editable console script is pinned to whatever checkout it was installed
    from. When that is a linked git worktree, the package-location fallback used
    to resolve the worktree root, so terminal ``ca``/``cca`` launches registered
    their in-progress note in the worktree's ``.notes-session`` document — the
    running app never saw it.
    """
    canonical = tmp_path / "phrase_automation"
    worktree = tmp_path / ".worktrees" / "phrase_automation-wt-old"
    canonical.mkdir(parents=True)
    worktree.mkdir(parents=True)
    monkeypatch.delenv("PHRASE_AUTOMATION_PROJECT_DIR", raising=False)
    monkeypatch.setattr(in_progress_cli, "_tmux_active_project_dir", lambda: None)
    monkeypatch.setattr(in_progress_cli, "_package_checkout_root", lambda: worktree)
    monkeypatch.setattr(
        in_progress_cli,
        "_git_common_root",
        lambda path: canonical if path == worktree else None,
    )

    assert in_progress_cli.resolve_project_dir() == canonical.resolve()


def test_resolve_project_dir_keeps_the_package_checkout_outside_git(
    tmp_path, monkeypatch
):
    """Without git metadata the package checkout stays the resolved root."""
    checkout = tmp_path / "phrase_automation"
    checkout.mkdir(parents=True)
    monkeypatch.delenv("PHRASE_AUTOMATION_PROJECT_DIR", raising=False)
    monkeypatch.setattr(in_progress_cli, "_tmux_active_project_dir", lambda: None)
    monkeypatch.setattr(in_progress_cli, "_package_checkout_root", lambda: checkout)
    monkeypatch.setattr(in_progress_cli, "_git_common_root", lambda path: None)

    assert in_progress_cli.resolve_project_dir() == checkout.resolve()


def test_resolve_project_dir_still_honors_an_explicit_env_root(tmp_path, monkeypatch):
    """An explicit ``PHRASE_AUTOMATION_PROJECT_DIR`` is never canonicalized."""
    chosen = tmp_path / ".worktrees" / "phrase_automation-wt-active"
    chosen.mkdir(parents=True)
    monkeypatch.setenv("PHRASE_AUTOMATION_PROJECT_DIR", str(chosen))
    monkeypatch.setattr(in_progress_cli, "_tmux_active_project_dir", lambda: None)
    monkeypatch.setattr(
        in_progress_cli,
        "_git_common_root",
        lambda path: tmp_path / "phrase_automation",
    )

    assert in_progress_cli.resolve_project_dir() == chosen.resolve()


class _ReloadLogger:
    """Capture file_log kwargs from a soft-reload."""

    def __init__(self) -> None:
        self.events: list[tuple[str, str, dict]] = []

    def file_log(self, level, event, **fields):
        self.events.append((level, event, fields))


def test_soft_reload_does_not_respawn_the_interceptor(monkeypatch):
    """Jump-binding reload must not tmux-respawn the live interceptor.

    Each respawn destroys/recreates uinput and starts the NVIDIA DFP loop.
    """
    calls: list[list[str]] = []

    def fake_run(argv, **kwargs):
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(in_progress_cli.subprocess, "run", fake_run)
    logger = _ReloadLogger()

    in_progress_cli._soft_reload_app_bindings(logger)

    assert calls == []
    assert logger.events[0][1] == "in_progress_cli.py:soft_reload_app_skipped"
