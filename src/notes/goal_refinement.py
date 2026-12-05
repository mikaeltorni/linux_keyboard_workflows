"""Qwen-backed clarification and concise Goal-note text improvement."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import json
import os
import re

from ..base_component import BaseComponent
from ..kitty_openrouter_client import KittyOpenRouterClient
from ..openrouter_client import DEFAULT_MODEL, STATUS_OK
from .notes_store import NoteEntry, NotesStore, ProjectEntry
from .project_system_prompt import ProjectSystemPromptService

GOAL_REFINEMENT_MAX_TOKENS = 8_192
GOAL_REFINEMENT_TEMPERATURE = 0.1
GOAL_REFINED_NOTE_MAX_CHARS = 1_200

_SYSTEM_PROMPT = """
You improve vague quick notes into Goal-based directions for coding agents.
The Qwen model handling this request is only the text-refinement generator. It
does not select the coding-agent model, provider, harness, preset, or reasoning
effort; the user makes those choices later in the separate send-to-agent flow.

First decide whether missing intent would materially change the implementation.
If so, call the request_clarification UI tool with every necessary question at
once. Do not ask questions that the note, project context, or supplied metadata
already answers. Questions must be short, specific, and answerable together.
If clarification answers are present, produce the final result rather than
calling the tool again.

Final refined notes must be plain text, usually a few sentences. State the
desired outcome, important scope, and verification expectations. Do not emit
Markdown headings, lists, code fences, hidden reasoning, comprehensive
documents, model recommendations, or agent configuration. Preserve one output
per input note and never merge note ids.

Return JSON only in exactly one of these shapes:
{"action":"tool_call","tool":"request_clarification","questions":["question 1","question 2"]}
{"action":"ready","refined_notes":[{"note_id":"exact input id","text":"plain text"}]}

For a ready response, return every input note exactly once and in input order.
""".strip()

_THINK_RE = re.compile(r"<think>.*?</think>|<think>.*$", re.I | re.S)
_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n(?P<body>.*)\n```\s*$", re.I | re.S)
_MODEL_SELECTION_FIELDS = frozenset(
    {
        "agent_model",
        "effort",
        "forecast",
        "harness",
        "model",
        "preset_id",
        "provider",
        "quota",
        "reasoning_effort",
        "recommendations",
    }
)


@dataclass(frozen=True)
class GoalRefinementProgress:
    """One user-visible refinement stage."""

    percent: int
    message: str


@dataclass(frozen=True)
class GoalRefinedNote:
    """One stable note id and its proposed plain-text replacement."""

    note_id: str
    text: str


@dataclass(frozen=True)
class GoalRefinementResult:
    """Structured clarification, ready, applied, or failure result."""

    status: str
    questions: tuple[str, ...] = ()
    refined_notes: tuple[GoalRefinedNote, ...] = ()
    detail: str = ""


class GoalRefinementService(BaseComponent):
    """Refresh project context and ask Qwen to clarify or improve note text."""

    def __init__(
        self,
        logger=None,
        *,
        client=None,
        project_prompt_service: ProjectSystemPromptService | None = None,
    ):
        """Initialize the text-only refinement service.

        Args:
            logger: Centralized application logger.
            client: Optional Qwen-compatible text-generation client.
            project_prompt_service: Existing project-summary generator reused
                to create or update context before note refinement.
        """
        super().__init__(logger)
        self.client = client or KittyOpenRouterClient(logger=self.logger)
        self.project_prompt_service = project_prompt_service

    def generate(
        self,
        *,
        notes: tuple[NoteEntry, ...],
        projects: Mapping[str, ProjectEntry],
        stores: Mapping[str, NotesStore | None],
        clarification_questions: tuple[str, ...] = (),
        clarification_answers: str = "",
        progress_callback: Callable[[GoalRefinementProgress], None] | None = None,
    ) -> GoalRefinementResult:
        """Produce one clarification batch or final text-only refinements.

        Args:
            notes: Selected stable note entries in display order.
            projects: Project ids mapped to their shared project records.
            stores: Read-only status stores used by project-summary generation.
            clarification_questions: Questions shown in a previous round.
            clarification_answers: The user's combined answers and instructions.
            progress_callback: Optional background progress receiver.

        Returns:
            A question batch, concise refined note text, or a structured error.
        """
        if not notes:
            return GoalRefinementResult("no_notes", detail="No notes selected")
        self._progress(progress_callback, 5, "Refreshing project context…")
        project_context = self._project_contexts(
            notes, projects, stores, progress_callback
        )
        self._progress(progress_callback, 35, "Preparing selected notes for Qwen…")
        payload = {
            "notes": [
                {
                    "note_id": note.id,
                    "text": note.text,
                    "project_id": note.project,
                }
                for note in notes
            ],
            "project_context_by_id": project_context,
            "clarification_questions": list(clarification_questions),
            "clarification_answers_and_further_instructions": (
                clarification_answers.strip()
            ),
        }
        self._progress(
            progress_callback,
            55,
            "Qwen Flash is improving the selected Goal text…",
        )
        generated = self.client.generate_text(
            system_prompt=_SYSTEM_PROMPT,
            user_prompt=json.dumps(payload, ensure_ascii=False, indent=2),
            max_tokens=GOAL_REFINEMENT_MAX_TOKENS,
            temperature=GOAL_REFINEMENT_TEMPERATURE,
            event="goal_note_refinement",
            model=(
                (os.environ.get("OPENROUTER_GOAL_REFINEMENT_MODEL") or "").strip()
                or DEFAULT_MODEL
            ),
        )
        if generated.status != STATUS_OK:
            self.logger.warn(
                "goal_refinement.py:generation_failed",
                status=generated.status,
                detail=generated.detail[:300],
            )
            return GoalRefinementResult(
                generated.status,
                detail=generated.detail,
            )
        self._progress(progress_callback, 85, "Validating concise plain-text results…")
        result = self._parse_response(
            generated.text,
            notes=notes,
            answers_supplied=bool(clarification_answers.strip()),
        )
        self._progress(
            progress_callback,
            100,
            "Questions ready." if result.status == "questions" else "Improvement ready.",
        )
        return result

    def _project_contexts(
        self,
        notes,
        projects,
        stores,
        progress_callback,
    ) -> dict[str, str]:
        """Create/update and return context for each tagged selected project."""
        contexts: dict[str, str] = {}
        service = self.project_prompt_service
        if service is None:
            return contexts
        project_ids = list(dict.fromkeys(note.project for note in notes if note.project))
        for offset, project_id in enumerate(project_ids):
            project = projects.get(project_id)
            if project is None:
                continue
            band_start = min(30, 8 + offset * 5)
            band_end = min(30, band_start + 5)
            self._progress(
                progress_callback,
                band_start,
                f"Updating {project.name} project summary…",
            )
            result = service.generate(
                project,
                stores,
                progress_callback=self._nested_progress(
                    progress_callback,
                    project.name,
                    band_start,
                    band_end,
                ),
            )
            context = service.context_from_result(result)
            if context:
                contexts[project_id] = context
            else:
                self.logger.warn(
                    "goal_refinement.py:project_context_unavailable",
                    project_id=project_id,
                    status=result.status,
                )
        return contexts

    def _parse_response(
        self,
        text: str,
        *,
        notes,
        answers_supplied,
    ) -> GoalRefinementResult:
        """Validate Qwen's strict clarification or text-only JSON response."""
        cleaned = _THINK_RE.sub("", text or "").strip()
        fence = _FENCE_RE.match(cleaned)
        if fence:
            cleaned = fence.group("body").strip()
        try:
            payload = json.loads(cleaned)
        except (json.JSONDecodeError, TypeError) as error:
            return GoalRefinementResult(
                "invalid_response",
                detail=f"Qwen returned invalid JSON: {error}",
            )
        if not isinstance(payload, dict):
            return GoalRefinementResult(
                "invalid_response",
                detail="Qwen response must be a JSON object",
            )
        if _MODEL_SELECTION_FIELDS.intersection(payload):
            return GoalRefinementResult(
                "invalid_response",
                detail=(
                    "Qwen returned agent model selection data; this workflow "
                    "accepts improved note text only"
                ),
            )
        action = payload.get("action")
        if action in ("ask_questions", "tool_call"):
            if set(payload) - {"action", "tool", "questions"}:
                return GoalRefinementResult(
                    "invalid_response",
                    detail="Qwen returned fields outside the clarification contract",
                )
            if action == "tool_call" and payload.get("tool") != "request_clarification":
                return GoalRefinementResult(
                    "invalid_response",
                    detail="Qwen called an unknown clarification tool",
                )
            if answers_supplied:
                return GoalRefinementResult(
                    "invalid_response",
                    detail="Qwen asked questions after the user already answered",
                )
            raw_questions = payload.get("questions")
            questions = tuple(
                " ".join(str(question).split())
                for question in raw_questions or []
                if str(question).strip()
            )
            if not questions:
                return GoalRefinementResult(
                    "invalid_response",
                    detail="Qwen requested clarification without questions",
                )
            return GoalRefinementResult("questions", questions=questions)
        if action != "ready":
            return GoalRefinementResult(
                "invalid_response",
                detail="Qwen returned an unknown action",
            )
        if set(payload) != {"action", "refined_notes"}:
            return GoalRefinementResult(
                "invalid_response",
                detail="Qwen returned fields outside the text-refinement contract",
            )
        expected_note_ids = [note.id for note in notes]
        raw_notes = payload.get("refined_notes")
        if not isinstance(raw_notes, list):
            raw_notes = []
        refined: list[GoalRefinedNote] = []
        for item in raw_notes:
            if not isinstance(item, dict) or set(item) != {"note_id", "text"}:
                continue
            note_id = str(item.get("note_id") or "")
            raw_text = str(item.get("text") or "").strip()
            plain_text = " ".join(raw_text.split())
            if (
                not note_id
                or not plain_text
                or len(plain_text) > GOAL_REFINED_NOTE_MAX_CHARS
                or "```" in raw_text
                or raw_text.lstrip().startswith("#")
            ):
                continue
            refined.append(GoalRefinedNote(note_id, plain_text))
        if [item.note_id for item in refined] != expected_note_ids:
            return GoalRefinementResult(
                "invalid_response",
                detail=(
                    "Qwen must return concise plain text for every selected note "
                    "exactly once and in order"
                ),
            )
        return GoalRefinementResult("ready", refined_notes=tuple(refined))

    @staticmethod
    def _progress(callback, percent: int, message: str) -> None:
        """Emit one progress update when a UI callback is available."""
        if callback is not None:
            callback(GoalRefinementProgress(percent, message))

    @classmethod
    def _nested_progress(cls, callback, project_name: str, start: int, end: int):
        """Map nested project-prompt stages into one outer percent band.

        Without this the overlay freezes at the band start for the whole
        project-prompt pipeline (git reads, a Qwen call, then a commit), which
        takes tens of seconds and reads as a hang.

        Args:
            callback: Optional outer UI progress receiver.
            project_name: Project label shown alongside the nested stage.
            start: Inclusive outer percent already reported for this project.
            end: Exclusive outer percent reserved for the next project.

        Returns:
            Callable receiving nested progress, or None when unobserved.
        """
        if callback is None:
            return None
        span = max(0, end - start)

        def forward(nested) -> None:
            percent = start + (max(0, min(nested.percent, 100)) * span) // 100
            cls._progress(
                callback,
                min(percent, end),
                f"{project_name}: {nested.message}",
            )

        return forward


__all__ = [
    "GoalRefinedNote",
    "GoalRefinementProgress",
    "GoalRefinementResult",
    "GoalRefinementService",
]
