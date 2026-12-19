"""Tests for test_in_progress_cli: add scenarios (moved from tests/test_in_progress_cli.py)."""
from __future__ import annotations

from tests.test_in_progress_cli_support import *  # noqa: F401,F403
from tests.test_in_progress_cli_support import _ReloadLogger, _seed_project  # noqa: F401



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
