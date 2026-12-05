"""Commit-aware project-system-prompt generation from project-tagged notes."""

from __future__ import annotations

import subprocess
from pathlib import Path

from src.notes.git_sync import NotesGitConfig, NotesGitSync
from src.notes.notes_store import NotesStore
from src.notes.project_system_prompt import (
    CHATGPT_PROJECT_INSTRUCTION_LIMIT,
    INITIAL_SYSTEM_PROMPT,
    PROJECT_PROMPT_MAX_TOKENS,
    PROJECT_PROMPT_TEMPERATURE,
    UPDATE_SYSTEM_PROMPT,
    ProjectPromptResult,
    ProjectSystemPromptService,
)
from src.openrouter_client import DEFAULT_MODEL, STATUS_OK, TextResult


class _RecordingClient:
    """Text-generation stub recording model input and returning fixed Markdown."""

    def __init__(self, text: str):
        self.text = text
        self.calls: list[dict[str, object]] = []

    def generate_text(self, **kwargs) -> TextResult:
        self.calls.append(kwargs)
        return TextResult(STATUS_OK, self.text, "")


class _RecordingSync:
    """Artifact-sync stub recording the exact repository-relative path."""

    def __init__(self, result: bool = True):
        self.result = result
        self.calls: list[tuple[str, str]] = []

    def record_artifact_change(self, message: str, relative_path: str) -> bool:
        self.calls.append((message, relative_path))
        return self.result


def _stores(tmp_path):
    path = tmp_path / "session-notes.json"
    return {
        "Todo": NotesStore(path=path, collection="current_notes"),
        "In progress": NotesStore(path=path, collection="in_progress_notes"),
        "Scheduled": NotesStore(path=path, collection="scheduled_notes"),
        "Blocked": NotesStore(path=path, collection="blocked_notes"),
        "Done": NotesStore(path=path, collection="done_notes"),
        "History": NotesStore(path=path, collection="used_notes"),
    }


def _git(repo: Path, *args: str) -> str:
    """Run Git in one temporary repository and return stdout."""
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        text=True,
        capture_output=True,
    ).stdout.strip()


def _init_project_repo(path: Path) -> tuple[Path, str]:
    """Create a temporary project with one commit on local master."""
    path.mkdir()
    _git(path, "init", "-b", "master")
    _git(path, "config", "user.name", "Prompt Test")
    _git(path, "config", "user.email", "prompt-test@example.invalid")
    (path / "README.md").write_text("# Initial project\n", encoding="utf-8")
    _git(path, "add", "README.md")
    _git(path, "commit", "-m", "initial project")
    return path, _git(path, "rev-parse", "refs/heads/master")


def _commit_file(repo: Path, relative_path: str, text: str, message: str) -> str:
    """Commit one file on the currently checked-out temporary branch."""
    path = repo / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _git(repo, "add", "--", relative_path)
    _git(repo, "commit", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _tagged_project(stores, tmp_path, name="Phrase Automation"):
    """Add a project tag pointing at a temporary master repository."""
    project_repo, commit = _init_project_repo(tmp_path / "project-repo")
    project = stores["Todo"].add_project(name, (10, 20, 30))
    project = stores["Todo"].set_project_path(project.id, str(project_repo))
    assert project is not None
    return project, project_repo, commit


def _document(commit: str, body: str) -> str:
    """Build the persisted Markdown shape expected by the commit tracker."""
    return (
        f"<!-- phrase-automation-project-prompt master={commit} -->\n"
        f"{body.rstrip()}\n"
    )


def test_initial_generation_uses_distinct_prompt_and_records_master_commit(tmp_path):
    notes_repo = tmp_path / "notes-repo"
    (notes_repo / ".git").mkdir(parents=True)
    stores = _stores(tmp_path)
    project, _project_repo, master_commit = _tagged_project(stores, tmp_path)
    other = stores["Todo"].add_project("Other", (40, 50, 60))
    stores["Todo"].add("add project prompt", project=project.id)
    stores["In progress"].add("wire progress UI", project=project.id)
    stores["Done"].add("reuse cheap title model", project=project.id)
    stores["Todo"].add("must not leak", project=other.id)
    client = _RecordingClient("# Phrase Automation\n\nUse the project notes.")
    sync = _RecordingSync()
    service = ProjectSystemPromptService(
        repo_dir=notes_repo,
        client=client,
        sync=sync,
    )
    progress = []

    result = service.generate(project, stores, progress_callback=progress.append)

    assert result.status == "created"
    assert result.master_commit == master_commit
    assert result.path is not None
    assert result.path.read_text(encoding="utf-8") == _document(
        master_commit,
        "# Phrase Automation\n\nUse the project notes.",
    )
    assert len(client.calls) == 1
    call = client.calls[0]
    assert call["system_prompt"] == INITIAL_SYSTEM_PROMPT
    assert call["max_tokens"] == PROJECT_PROMPT_MAX_TOKENS == 65_536
    assert call["temperature"] == PROJECT_PROMPT_TEMPERATURE == 0.0
    assert call["model"] == DEFAULT_MODEL
    user_prompt = str(call["user_prompt"])
    assert master_commit in user_prompt
    assert "add project prompt" in user_prompt
    assert "wire progress UI" in user_prompt
    assert "reuse cheap title model" in user_prompt
    assert "must not leak" not in user_prompt
    assert "existing_prompt" not in user_prompt
    assert sync.calls == [
        (
            "Create project system prompt: Phrase Automation",
            str(result.path.relative_to(notes_repo)),
        )
    ]
    assert progress[-1].percent == 100


def test_changed_master_uses_update_prompt_and_complete_git_context(tmp_path):
    notes_repo = tmp_path / "notes-repo"
    prompt_dir = notes_repo / "project-prompts"
    (notes_repo / ".git").mkdir(parents=True)
    prompt_dir.mkdir()
    stores = _stores(tmp_path)
    project, project_repo, previous_commit = _tagged_project(
        stores,
        tmp_path,
        name="Renamed Project",
    )
    stores["Todo"].add("new research requirement", project=project.id)
    tail_marker = "COMPLETE_DIFF_TAIL_MARKER"
    current_commit = _commit_file(
        project_repo,
        "src/feature.txt",
        ("full changed context\n" * 8_000) + tail_marker + "\n",
        "add complete feature context",
    )
    existing = prompt_dir / f"old-name--{project.id}.md"
    existing.write_text(
        _document(previous_commit, "# Stable prompt\n\nKeep this wording."),
        encoding="utf-8",
    )
    client = _RecordingClient("# Stable prompt\n\nKeep this wording.\n\nAdd research.")
    sync = _RecordingSync()
    service = ProjectSystemPromptService(
        repo_dir=notes_repo,
        client=client,
        sync=sync,
    )

    result = service.generate(project, stores)

    assert result.status == "updated"
    assert result.path == existing
    assert result.master_commit == current_commit
    assert not (prompt_dir / f"renamed-project--{project.id}.md").exists()
    assert len(client.calls) == 1
    call = client.calls[0]
    assert call["system_prompt"] == UPDATE_SYSTEM_PROMPT
    assert call["system_prompt"] != INITIAL_SYSTEM_PROMPT
    assert call["max_tokens"] == 65_536
    assert call["temperature"] == 0.0
    user_prompt = str(call["user_prompt"])
    assert previous_commit in user_prompt
    assert current_commit in user_prompt
    assert "add complete feature context" in user_prompt
    assert "diff --git a/src/feature.txt b/src/feature.txt" in user_prompt
    assert tail_marker in user_prompt
    assert "# Stable prompt" in user_prompt
    assert "Keep this wording." in user_prompt
    assert existing.read_text(encoding="utf-8") == _document(
        current_commit,
        "# Stable prompt\n\nKeep this wording.\n\nAdd research.",
    )


def test_same_recorded_master_skips_notes_git_context_and_model(tmp_path):
    notes_repo = tmp_path / "notes-repo"
    prompt_dir = notes_repo / "project-prompts"
    (notes_repo / ".git").mkdir(parents=True)
    prompt_dir.mkdir()
    stores = _stores(tmp_path)
    project, _project_repo, master_commit = _tagged_project(stores, tmp_path)
    existing = prompt_dir / f"stable--{project.id}.md"
    existing.write_text(_document(master_commit, "# Stable"), encoding="utf-8")
    client = _RecordingClient("# Must never be used")
    sync = _RecordingSync()
    service = ProjectSystemPromptService(
        repo_dir=notes_repo,
        client=client,
        sync=sync,
    )

    result = service.generate(project, {"Todo": None})

    assert result == ProjectPromptResult(
        status="unchanged",
        path=existing,
        characters=len(existing.read_text(encoding="utf-8")),
        detail="master has not changed",
        master_commit=master_commit,
    )
    assert client.calls == []
    assert sync.calls == []


def test_generation_resolves_local_master_not_checked_out_feature_branch(tmp_path):
    notes_repo = tmp_path / "notes-repo"
    (notes_repo / ".git").mkdir(parents=True)
    stores = _stores(tmp_path)
    project, project_repo, master_commit = _tagged_project(stores, tmp_path)
    _git(project_repo, "switch", "-c", "feature/not-master")
    feature_commit = _commit_file(
        project_repo,
        "feature-only.txt",
        "must not define prompt baseline\n",
        "feature branch only",
    )
    client = _RecordingClient("# Master only")
    service = ProjectSystemPromptService(
        repo_dir=notes_repo,
        client=client,
        sync=_RecordingSync(),
    )

    result = service.generate(project, stores)

    assert result.master_commit == master_commit
    assert result.master_commit != feature_commit
    assert master_commit in str(client.calls[0]["user_prompt"])
    assert feature_commit not in str(client.calls[0]["user_prompt"])


def test_legacy_prompt_is_baseline_stamped_without_model_rewrite(tmp_path):
    notes_repo = tmp_path / "notes-repo"
    prompt_dir = notes_repo / "project-prompts"
    (notes_repo / ".git").mkdir(parents=True)
    prompt_dir.mkdir()
    stores = _stores(tmp_path)
    project, _project_repo, master_commit = _tagged_project(stores, tmp_path)
    existing = prompt_dir / f"legacy--{project.id}.md"
    existing.write_text("# Preserve this legacy prompt\n", encoding="utf-8")
    client = _RecordingClient("# Must never rewrite legacy content")
    sync = _RecordingSync()
    service = ProjectSystemPromptService(
        repo_dir=notes_repo,
        client=client,
        sync=sync,
    )

    result = service.generate(project, stores)

    assert result.status == "tracked"
    assert result.master_commit == master_commit
    assert existing.read_text(encoding="utf-8") == _document(
        master_commit,
        "# Preserve this legacy prompt",
    )
    assert client.calls == []
    assert sync.calls == [
        (
            "Track project system prompt master: Phrase Automation",
            str(existing.relative_to(notes_repo)),
        )
    ]


def test_generated_markdown_is_cleaned_and_hard_limited_with_metadata(tmp_path):
    notes_repo = tmp_path / "notes-repo"
    (notes_repo / ".git").mkdir(parents=True)
    stores = _stores(tmp_path)
    project, _project_repo, master_commit = _tagged_project(stores, tmp_path)
    stores["Todo"].add("context", project=project.id)
    oversized = (
        "<think>private reasoning</think>\n"
        "```markdown\n# Long\n\n"
        + ("🧭" * 5_000)
        + "\n```"
    )
    service = ProjectSystemPromptService(
        repo_dir=notes_repo,
        client=_RecordingClient(oversized),
        sync=_RecordingSync(),
    )

    result = service.generate(project, stores)

    saved = result.path.read_text(encoding="utf-8")
    assert saved.startswith(
        f"<!-- phrase-automation-project-prompt master={master_commit} -->\n"
    )
    assert "```" not in saved
    assert "private reasoning" not in saved
    ui_characters = len(saved.encode("utf-16-le")) // 2
    assert ui_characters <= CHATGPT_PROJECT_INSTRUCTION_LIMIT
    assert result.characters == ui_characters


def test_missing_project_repository_fails_before_model_call(tmp_path):
    notes_repo = tmp_path / "notes-repo"
    (notes_repo / ".git").mkdir(parents=True)
    stores = _stores(tmp_path)
    project = stores["Todo"].add_project("No repository", (1, 2, 3))
    client = _RecordingClient("# Must not run")
    service = ProjectSystemPromptService(
        repo_dir=notes_repo,
        client=client,
        sync=_RecordingSync(),
    )

    result = service.generate(project, stores)

    assert result.status == "project_repo_required"
    assert client.calls == []


def test_missing_recorded_commit_fails_instead_of_guessing_context(tmp_path):
    notes_repo = tmp_path / "notes-repo"
    prompt_dir = notes_repo / "project-prompts"
    (notes_repo / ".git").mkdir(parents=True)
    prompt_dir.mkdir()
    stores = _stores(tmp_path)
    project, _project_repo, _master_commit = _tagged_project(stores, tmp_path)
    missing_commit = "f" * 40
    existing = prompt_dir / f"missing--{project.id}.md"
    existing.write_text(_document(missing_commit, "# Stable"), encoding="utf-8")
    client = _RecordingClient("# Must not run")
    service = ProjectSystemPromptService(
        repo_dir=notes_repo,
        client=client,
        sync=_RecordingSync(),
    )

    result = service.generate(project, stores)

    assert result.status == "baseline_commit_missing"
    assert missing_commit in result.detail
    assert client.calls == []


def test_service_refuses_local_notes_mode_without_git_repo(tmp_path):
    stores = _stores(tmp_path)
    project, _project_repo, _master_commit = _tagged_project(stores, tmp_path)
    client = _RecordingClient("# Local")
    service = ProjectSystemPromptService(repo_dir=None, client=client, sync=None)

    result = service.generate(project, stores)

    assert result.status == "git_notes_required"
    assert result.path is None
    assert client.calls == []


def test_context_from_result_returns_marker_free_saved_summary(tmp_path):
    path = tmp_path / "project-prompts" / "web--id.md"
    path.parent.mkdir(parents=True)
    path.write_text(
        _document("a" * 40, "# Web\n\nKeep the OAuth migration compatible."),
        encoding="utf-8",
    )
    service = ProjectSystemPromptService(
        repo_dir=None,
        client=_RecordingClient("unused"),
        sync=None,
    )

    context = service.context_from_result(
        ProjectPromptResult("unchanged", path, master_commit="a" * 40)
    )

    assert context == "# Web\n\nKeep the OAuth migration compatible."
    assert "phrase-automation-project-prompt" not in context


def test_real_git_commit_contains_only_generated_prompt(tmp_path):
    """End-to-end artifact commit leaves the notes document untouched."""
    notes_repo = tmp_path / "notes-repo"
    notes_repo.mkdir()
    _git(notes_repo, "init", "-b", "main")
    _git(notes_repo, "config", "user.name", "Prompt Test")
    _git(notes_repo, "config", "user.email", "prompt-test@example.invalid")
    (notes_repo / "README.md").write_text("# Private notes\n", encoding="utf-8")
    _git(notes_repo, "add", "README.md")
    _git(notes_repo, "commit", "-m", "Initial notes repo")
    stores = _stores(tmp_path)
    project, _project_repo, master_commit = _tagged_project(stores, tmp_path)
    stores["Todo"].add("generate context", project=project.id)
    sync = NotesGitSync(
        NotesGitConfig("git", notes_repo, "owner/notes", False, False),
    )
    service = ProjectSystemPromptService(
        repo_dir=notes_repo,
        client=_RecordingClient("# Git Demo\n\nResearch carefully."),
        sync=sync,
    )

    result = service.generate(project, stores)

    changed = _git(notes_repo, "show", "--pretty=format:", "--name-only", "HEAD").split()
    assert changed == [str(result.path.relative_to(notes_repo))]
    assert result.master_commit == master_commit
    assert not (notes_repo / "notes.json").exists()


class _StreamingRecordingClient:
    """Streaming stub that emits live token progress before returning text."""

    def __init__(self, text: str, token_steps=(10, 250, 3000)):
        self.text = text
        self.token_steps = token_steps
        self.calls: list[dict[str, object]] = []
        self.blocking_calls = 0

    def generate_text_streaming(self, *, token_callback=None, **kwargs) -> TextResult:
        self.calls.append(kwargs)
        for index, tokens in enumerate(self.token_steps, start=1):
            if token_callback is not None:
                token_callback(tokens, tokens * 4, float(index))
        return TextResult(STATUS_OK, self.text, "")

    def generate_text(self, **kwargs) -> TextResult:  # pragma: no cover - guard
        self.blocking_calls += 1
        return TextResult(STATUS_OK, self.text, "")


def test_streaming_client_drives_live_token_progress(tmp_path):
    notes_repo = tmp_path / "notes-repo"
    (notes_repo / ".git").mkdir(parents=True)
    stores = _stores(tmp_path)
    project, _project_repo, _master_commit = _tagged_project(stores, tmp_path)
    stores["Todo"].add("add project prompt", project=project.id)
    client = _StreamingRecordingClient("# Phrase Automation\n\nUse the notes.")
    service = ProjectSystemPromptService(
        repo_dir=notes_repo,
        client=client,
        sync=_RecordingSync(),
    )
    progress = []

    result = service.generate(project, stores, progress_callback=progress.append)

    assert result.status == "created"
    # The streaming contract is preferred over the blocking one.
    assert len(client.calls) == 1
    assert client.blocking_calls == 0
    # Generation reports live token counts inside its own band, never stalling
    # on a single percent and never colliding with the next stage at 75.
    generation = [p for p in progress if "tokens" in p.message]
    assert len(generation) == 3
    percents = [p.percent for p in generation]
    assert percents == sorted(percents)
    assert len(set(percents)) > 1, "progress must advance while streaming"
    assert all(55 <= p < 75 for p in percents)
    assert "3000 tokens" in generation[-1].message
    assert progress[-1].percent == 100


def test_blocking_only_client_still_supported(tmp_path):
    notes_repo = tmp_path / "notes-repo"
    (notes_repo / ".git").mkdir(parents=True)
    stores = _stores(tmp_path)
    project, _project_repo, _master_commit = _tagged_project(stores, tmp_path)
    stores["Todo"].add("add project prompt", project=project.id)
    client = _RecordingClient("# Phrase Automation\n\nUse the notes.")
    service = ProjectSystemPromptService(
        repo_dir=notes_repo,
        client=client,
        sync=_RecordingSync(),
    )

    result = service.generate(project, stores)

    assert result.status == "created"
    assert len(client.calls) == 1


def test_default_client_prefers_streaming_when_key_available(monkeypatch, tmp_path):
    """The default client must stream, or the progress bar freezes mid-run."""
    import src.notes.project_system_prompt as psp

    monkeypatch.setattr(psp, "api_key", lambda: "sk-test-key")
    service = ProjectSystemPromptService(repo_dir=tmp_path, sync=_RecordingSync())

    assert isinstance(service.client, psp.OpenRouterClient)
    assert callable(getattr(service.client, "generate_text_streaming", None))


def test_default_client_falls_back_to_cli_without_key(monkeypatch, tmp_path):
    import src.notes.project_system_prompt as psp

    monkeypatch.setattr(psp, "api_key", lambda: "")
    service = ProjectSystemPromptService(repo_dir=tmp_path, sync=_RecordingSync())

    assert isinstance(service.client, psp.KittyOpenRouterClient)


def test_default_client_survives_key_lookup_failure(monkeypatch, tmp_path):
    """A broken key lookup must not take down prompt generation entirely."""
    import src.notes.project_system_prompt as psp

    def _boom():
        raise RuntimeError("no env file")

    monkeypatch.setattr(psp, "api_key", _boom)
    service = ProjectSystemPromptService(repo_dir=tmp_path, sync=_RecordingSync())

    assert isinstance(service.client, psp.KittyOpenRouterClient)
