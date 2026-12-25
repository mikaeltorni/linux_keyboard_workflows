"""Tests for test_in_progress_cli: register scenarios (moved from tests/test_in_progress_cli.py)."""
from __future__ import annotations

from tests.test_in_progress_cli_support import *  # noqa: F401,F403
from tests.test_in_progress_cli_support import _ReloadLogger, _seed_project  # noqa: F401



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




def test_register_project_for_path_creates_project_and_binds_jump(tmp_path, monkeypatch):
    """Non-interactive registration creates a path-tagged project and jump bind."""
    notes_file = tmp_path / "notes.json"
    launch = tmp_path / "coding_tools"
    launch.mkdir()
    monkeypatch.setenv("KBW_NOTES_FILE", str(notes_file))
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
    monkeypatch.setenv("KBW_NOTES_FILE", str(notes_file))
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
    monkeypatch.setenv("KBW_NOTES_FILE", str(notes_file))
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
    monkeypatch.setenv("KBW_NOTES_FILE", str(notes_file))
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


def test_jump_binding_commit_leaves_staged_files_alone(tmp_path, monkeypatch):
    """Registering a shortcut commits only the configuration.

    Parameters: tmp_path - isolated repository; monkeypatch - project folder override.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import subprocess

    from src.debug_logger import DebugLogger

    def git(*arguments):
        """Run Git in the test repository.

        Parameters: arguments - command.
        Returns: its output.
        """
        print(f"arguments={arguments}")
        result = subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *arguments],
            cwd=tmp_path, text=True, capture_output=True, check=True,
        ).stdout
        print(result)
        return result

    for name in ("NAME", "EMAIL"):
        monkeypatch.setenv(f"GIT_AUTHOR_{name}", "test@example.com")
        monkeypatch.setenv(f"GIT_COMMITTER_{name}", "test@example.com")
    (tmp_path / "default.json").write_text('{"bindings": []}', encoding="utf-8")
    git("init", "-q")
    git("add", "default.json")
    git("commit", "-qm", "initial")
    (tmp_path / "other.txt").write_text("unfinished", encoding="utf-8")
    git("add", "other.txt")
    (tmp_path / "webar-demo").mkdir()
    monkeypatch.setattr(in_progress_cli, "resolve_project_dir", lambda project_dir=None: tmp_path)

    assert in_progress_cli._register_project_jump_binding(
        "kwad", str(tmp_path / "webar-demo"), logger=DebugLogger(console_output=False),
    )

    assert git("show", "--format=", "--name-only").split() == ["default.json"]
    assert "A  other.txt" in git("status", "--porcelain")
    print(None)
