"""Qwen-backed project assignment for brain-dumped note lines.

The brain dump capture (Alt+Left) stores every typed line as a note straight
away so nothing the user wrote can be lost, then hands the stored notes to this
service. It asks Qwen Flash which existing project each note belongs to and
returns validated ``note_id -> project_id`` assignments. The service never
creates projects, never rewrites note text, and never invents project ids: any
id the model returns that is not already in the shared projects list is
discarded and the note simply stays untagged.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
import json
import os
import re

from ..base_component import BaseComponent
from ..kitty_openrouter_client import KittyOpenRouterClient
from ..openrouter_client import DEFAULT_MODEL, STATUS_OK
from .notes_store import NoteEntry, ProjectEntry
from .project_system_prompt import ProjectSystemPromptService

BRAIN_DUMP_MAX_TOKENS = 4_096
BRAIN_DUMP_TEMPERATURE = 0.0
# Per-project context is only a disambiguation hint, so a short slice of each
# stored project prompt keeps the request small even with many projects.
BRAIN_DUMP_PROJECT_CONTEXT_CHARS = 1_200

_SYSTEM_PROMPT = """
You tag quick "brain dump" notes with the project they belong to.

You are given a list of existing projects (stable id, name, and optional
context) and a list of notes. For every note choose the single project it most
plainly belongs to, or choose nothing when no project clearly fits.

Rules:
- Only ever use a project_id copied exactly from the supplied projects list.
- Never invent, rename, merge, or create projects.
- Never rewrite, summarize, translate, or reorder the note text.
- Prefer leaving project_id null over a weak guess; an untagged note is
  cheap to fix, a wrongly tagged note hides from its owner.
- Return every supplied note exactly once, in the input order.

Return JSON only, in exactly this shape:
{"assignments":[{"note_id":"exact input id","project_id":"exact project id or null"}]}
""".strip()

_THINK_RE = re.compile(r"<think>.*?</think>|<think>.*$", re.I | re.S)
_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n(?P<body>.*)\n```\s*$", re.I | re.S)


@dataclass(frozen=True)
class BrainDumpProgress:
    """One user-visible brain dump stage."""

    percent: int
    message: str


@dataclass(frozen=True)
class BrainDumpAssignment:
    """One stored note id and the project id chosen for it."""

    note_id: str
    project_id: str | None


@dataclass(frozen=True)
class BrainDumpResult:
    """Validated assignments, or a structured failure."""

    status: str
    assignments: tuple[BrainDumpAssignment, ...] = ()
    detail: str = ""


class BrainDumpService(BaseComponent):
    """Ask Qwen Flash which existing project each dumped note belongs to."""

    def __init__(
        self,
        logger=None,
        *,
        client=None,
        project_prompt_service: ProjectSystemPromptService | None = None,
    ):
        """Initialize the assignment-only brain dump service.

        Args:
            logger: Centralized application logger.
            client: Optional Qwen-compatible text-generation client.
            project_prompt_service: Optional existing project-summary service,
                read (never regenerated) for per-project disambiguation
                context.
        """
        super().__init__(logger)
        self.client = client or KittyOpenRouterClient(logger=self.logger)
        self.project_prompt_service = project_prompt_service

    def assign(
        self,
        *,
        notes: Sequence[NoteEntry],
        projects: Mapping[str, ProjectEntry],
        progress_callback: Callable[[BrainDumpProgress], None] | None = None,
    ) -> BrainDumpResult:
        """Choose an existing project for each already-stored dumped note.

        Args:
            notes: Notes created by the capture, in typed order.
            projects: Project ids mapped to their shared project records.
            progress_callback: Optional background progress receiver.

        Returns:
            Validated assignments, or a structured error result. Notes the
            model left unassigned are returned with ``project_id`` ``None``.
        """
        if not notes:
            return BrainDumpResult("no_notes", detail="No notes captured")
        if not projects:
            return BrainDumpResult("no_projects", detail="No projects defined")
        self._progress(progress_callback, 10, "Collecting project context…")
        payload = {
            "projects": self._project_payload(projects),
            "notes": [
                {"note_id": note.id, "text": note.text} for note in notes
            ],
        }
        self._progress(
            progress_callback,
            45,
            f"Qwen Flash is tagging {len(notes)} note(s)…",
        )
        generated = self.client.generate_text(
            system_prompt=_SYSTEM_PROMPT,
            user_prompt=json.dumps(payload, ensure_ascii=False, indent=2),
            max_tokens=BRAIN_DUMP_MAX_TOKENS,
            temperature=BRAIN_DUMP_TEMPERATURE,
            event="brain_dump_project_assignment",
            model=(
                (os.environ.get("OPENROUTER_BRAIN_DUMP_MODEL") or "").strip()
                or DEFAULT_MODEL
            ),
        )
        if generated.status != STATUS_OK:
            self.logger.warn(
                "brain_dump.py:assignment_failed",
                status=generated.status,
                detail=generated.detail[:300],
            )
            return BrainDumpResult(generated.status, detail=generated.detail)
        self._progress(progress_callback, 85, "Validating project choices…")
        result = self._parse_response(generated.text, notes=notes, projects=projects)
        self._progress(
            progress_callback,
            100,
            "Brain dump tagged."
            if result.status == "ready"
            else "Brain dump tagging failed.",
        )
        return result

    def _project_payload(
        self, projects: Mapping[str, ProjectEntry]
    ) -> list[dict[str, str]]:
        """Render each project as an id, name, and short stored context."""
        service = self.project_prompt_service
        entries: list[dict[str, str]] = []
        for project_id, project in projects.items():
            context = ""
            if service is not None:
                try:
                    context = service.stored_context(project)
                except Exception as error:  # defensive: context is optional
                    self.logger.warn(
                        "brain_dump.py:project_context_unavailable",
                        project_id=project_id,
                        error=str(error),
                    )
                    context = ""
            entries.append(
                {
                    "project_id": project_id,
                    "name": project.name,
                    "context": context[:BRAIN_DUMP_PROJECT_CONTEXT_CHARS],
                }
            )
        return entries

    def _parse_response(
        self,
        text: str,
        *,
        notes: Sequence[NoteEntry],
        projects: Mapping[str, ProjectEntry],
    ) -> BrainDumpResult:
        """Validate the model's JSON against the stored notes and projects."""
        cleaned = _THINK_RE.sub("", text or "").strip()
        match = _FENCE_RE.fullmatch(cleaned)
        if match:
            cleaned = match.group("body").strip()
        try:
            payload = json.loads(cleaned)
        except (TypeError, ValueError) as error:
            self.logger.warn(
                "brain_dump.py:bad_response",
                error=str(error),
                text=cleaned[:300],
            )
            return BrainDumpResult("bad_response", detail=str(error))
        if not isinstance(payload, dict):
            return BrainDumpResult("bad_response", detail="Response is not an object")
        raw = payload.get("assignments")
        if not isinstance(raw, list):
            return BrainDumpResult("bad_response", detail="Missing assignments list")
        chosen: dict[str, str | None] = {}
        for item in raw:
            if not isinstance(item, dict):
                continue
            note_id = str(item.get("note_id") or "").strip()
            project_id = str(item.get("project_id") or "").strip() or None
            if note_id not in {note.id for note in notes}:
                self.logger.warn(
                    "brain_dump.py:unknown_note_id", note_id=note_id[:120]
                )
                continue
            if project_id is not None and project_id not in projects:
                self.logger.warn(
                    "brain_dump.py:unknown_project_id",
                    note_id=note_id,
                    project_id=project_id[:120],
                )
                project_id = None
            chosen[note_id] = project_id
        assignments = tuple(
            BrainDumpAssignment(note.id, chosen.get(note.id)) for note in notes
        )
        self.logger.info(
            "brain_dump.py:assignments_ready",
            notes=len(assignments),
            tagged=sum(1 for item in assignments if item.project_id),
        )
        return BrainDumpResult("ready", assignments=assignments)

    def _progress(
        self,
        progress_callback: Callable[[BrainDumpProgress], None] | None,
        percent: int,
        message: str,
    ) -> None:
        """Report one stage, ignoring receiver failures."""
        if progress_callback is None:
            return
        try:
            progress_callback(BrainDumpProgress(percent, message))
        except Exception as error:  # defensive: progress must never break work
            self.logger.warn("brain_dump.py:progress_failed", error=str(error))


__all__ = [
    "BRAIN_DUMP_MAX_TOKENS",
    "BRAIN_DUMP_PROJECT_CONTEXT_CHARS",
    "BRAIN_DUMP_TEMPERATURE",
    "BrainDumpAssignment",
    "BrainDumpProgress",
    "BrainDumpResult",
    "BrainDumpService",
]
