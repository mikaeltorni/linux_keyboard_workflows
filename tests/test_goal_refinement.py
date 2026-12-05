"""Goal-note clarification and concise Qwen text-refinement tests."""

from __future__ import annotations

import json
from pathlib import Path

from src.notes.goal_refinement import GoalRefinementService
from src.notes.notes_store import NotesStore
from src.notes.project_system_prompt import ProjectPromptProgress, ProjectPromptResult
from src.openrouter_client import DEFAULT_MODEL, STATUS_OK, TextResult


class _Client:
    """Return queued Qwen responses while recording complete request payloads."""

    def __init__(self, *responses: str):
        self.responses = list(responses)
        self.calls: list[dict[str, object]] = []

    def generate_text(self, **kwargs):
        self.calls.append(kwargs)
        return TextResult(STATUS_OK, self.responses.pop(0), "")


class _ProjectPromptService:
    """Record project-summary refreshes and expose their saved context."""

    def __init__(self, path: Path):
        self.path = path
        self.calls = []

    def generate(self, project, stores, *, progress_callback=None):
        self.calls.append((project, stores))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            "<!-- phrase-automation-project-prompt master=" + "a" * 40 + " -->\n"
            "# Project\n\nAuthentication is being redesigned.\n",
            encoding="utf-8",
        )
        return ProjectPromptResult("updated", self.path, 52, "", "a" * 40)

    def context_from_result(self, result):
        assert result.path == self.path
        return "Project\nAuthentication is being redesigned."


def _fixture(tmp_path):
    store = NotesStore(tmp_path / "notes.json", collection="current_notes")
    project = store.add_project("Web", (10, 20, 30))
    store.add("fix auth maybe", project=project.id)
    return store, project


def test_qwen_asks_every_clarifying_question_with_project_context_only(tmp_path):
    store, project = _fixture(tmp_path)
    client = _Client(
        json.dumps(
            {
                "action": "tool_call",
                "tool": "request_clarification",
                "questions": [
                    "Which authentication flow is failing?",
                    "What behavior should replace it?",
                ],
            }
        )
    )
    project_prompts = _ProjectPromptService(tmp_path / "project-prompts/web.md")
    service = GoalRefinementService(
        client=client,
        project_prompt_service=project_prompts,
    )

    result = service.generate(
        notes=tuple(store.read_entries_sorted()),
        projects={project.id: project},
        stores={"Todo": store},
    )

    assert result.status == "questions"
    assert result.questions == (
        "Which authentication flow is failing?",
        "What behavior should replace it?",
    )
    assert len(project_prompts.calls) == 1
    request = client.calls[0]
    assert request["model"] == DEFAULT_MODEL
    assert "does not select the coding-agent model" in request["system_prompt"]
    assert "request_clarification" in request["system_prompt"]
    prompt = str(request["user_prompt"])
    assert "fix auth maybe" in prompt
    assert "Authentication is being redesigned" in prompt
    assert "saved_presets" not in prompt
    assert "quota" not in prompt
    assert "forecast" not in prompt


def test_clarification_answer_produces_only_concise_plain_text(tmp_path):
    store, project = _fixture(tmp_path)
    note = store.read_entries_sorted()[0]
    client = _Client(
        json.dumps(
            {
                "action": "ready",
                "refined_notes": [
                    {
                        "note_id": note.id,
                        "text": (
                            "Replace the broken password login callback with the "
                            "existing OAuth callback. Add regression tests for "
                            "successful login and rejected state tokens."
                        ),
                    }
                ],
            }
        )
    )
    service = GoalRefinementService(
        client=client,
        project_prompt_service=_ProjectPromptService(tmp_path / "prompt.md"),
    )

    result = service.generate(
        notes=(note,),
        projects={project.id: project},
        stores={"Todo": store},
        clarification_questions=("Which flow?",),
        clarification_answers="The password callback. Also add state-token tests.",
    )

    assert result.status == "ready"
    assert result.refined_notes[0].note_id == note.id
    assert "\n" not in result.refined_notes[0].text
    assert "The password callback" in str(client.calls[0]["user_prompt"])


def test_ready_response_rejects_agent_model_selection_fields(tmp_path):
    """Qwen cannot smuggle agent selection back into the refinement result."""
    store, project = _fixture(tmp_path)
    note = store.read_entries_sorted()[0]
    client = _Client(
        json.dumps(
            {
                "action": "ready",
                "refined_notes": [
                    {"note_id": note.id, "text": "Implement and verify OAuth."}
                ],
                "recommendations": [
                    {"preset_id": "preset", "reason": "Choose this model."}
                ],
            }
        )
    )
    service = GoalRefinementService(
        client=client,
        project_prompt_service=_ProjectPromptService(tmp_path / "prompt.md"),
    )

    result = service.generate(
        notes=(note,),
        projects={project.id: project},
        stores={"Todo": store},
    )

    assert result.status == "invalid_response"
    assert "agent model selection" in result.detail


def test_refined_note_rejects_comprehensive_output(tmp_path):
    """A model response cannot turn one quick note into a long document."""
    store, project = _fixture(tmp_path)
    note = store.read_entries_sorted()[0]
    client = _Client(
        json.dumps(
            {
                "action": "ready",
                "refined_notes": [
                    {"note_id": note.id, "text": "Detailed scope. " * 100}
                ],
            }
        )
    )
    service = GoalRefinementService(
        client=client,
        project_prompt_service=_ProjectPromptService(tmp_path / "prompt.md"),
    )

    result = service.generate(
        notes=(note,),
        projects={project.id: project},
        stores={"Todo": store},
    )

    assert result.status == "invalid_response"
    assert "concise plain text" in result.detail


class _StagedProjectPromptService(_ProjectPromptService):
    """Report nested generation stages the way the real service does."""

    def generate(self, project, stores, *, progress_callback=None):
        for percent, message in (
            (0, "Reading git history…"),
            (50, "Asking model for a summary…"),
            (100, "Committing NOTES repository…"),
        ):
            if progress_callback is not None:
                progress_callback(ProjectPromptProgress(percent, message))
        return super().generate(project, stores)


def test_project_summary_stages_advance_outer_progress_past_band_start(tmp_path):
    store, project = _fixture(tmp_path)
    note = store.read_entries_sorted()[0]
    client = _Client(
        json.dumps(
            {
                "action": "ready",
                "refined_notes": [{"note_id": note.id, "text": "Fix the login flow."}],
            }
        )
    )
    service = GoalRefinementService(
        client=client,
        project_prompt_service=_StagedProjectPromptService(tmp_path / "prompt.md"),
    )
    seen: list[tuple[int, str]] = []

    result = service.generate(
        notes=(note,),
        projects={project.id: project},
        stores={"Todo": store},
        progress_callback=lambda update: seen.append(
            (update.percent, update.message)
        ),
    )

    assert result.status == "ready"
    band = [entry for entry in seen if 8 <= entry[0] <= 13]
    # The nested stages must surface, not leave the overlay pinned at 8%.
    assert [entry[0] for entry in band] == [8, 8, 10, 13]
    assert band[2][1] == "Web: Asking model for a summary…"
    assert [entry[0] for entry in seen] == sorted(entry[0] for entry in seen)
