"""Generate validated, text-only child-task proposals with the existing API client."""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping
import json
import os
import re

from ..base_component import BaseComponent
from ..kitty_openrouter_client import KittyOpenRouterClient
from ..openrouter_client import DEFAULT_MODEL, STATUS_OK
from .notes_store import NoteEntry, NotesStore, ProjectEntry
from .project_system_prompt import ProjectSystemPromptService

_MAX_TASKS = 20
_MAX_TEXT = 1200
_THINK_RE = re.compile(r"<think>.*?</think>|<think>.*$", re.I | re.S)
_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n(?P<body>.*)\n```\s*$", re.I | re.S)
_SYSTEM_PROMPT = """Split one task into distinct, independently actionable tasks.
Together they must cover the original scope. Do not invent requirements, remove
constraints, assign priorities, dates, projects, tags, or agent settings. Those
properties are copied from the parent by the application. Return only JSON in
this exact shape: {"tasks":["first task","second task"]}. Use 2 to 20 concise
plain-text tasks, each at most 1200 characters. Never repeat the parent verbatim.
When project context is supplied, use it to identify concrete boundaries and
terminology, but keep the user's task scope and constraints authoritative.
When revision_instructions is non-empty, revise the split accordingly while
still preserving the original task and this JSON-only response contract.
""".strip()


@dataclass(frozen=True)
class TaskSplitResult:
    """Validated child text or a failure that leaves the parent untouched."""

    status: str
    tasks: tuple[str, ...] = ()
    detail: str = ""


class TaskSplitService(BaseComponent):
    """Ask the configured Qwen API model for text-only child tasks."""

    def __init__(self, logger=None, *, client=None):
        """Use the shared Kitty OpenRouter adapter unless a test client is supplied."""
        super().__init__(logger)
        self.client = client or KittyOpenRouterClient(logger=self.logger)

    def generate(
        self,
        note: NoteEntry,
        *,
        instructions: str = "",
        project: ProjectEntry | None = None,
        stores: Mapping[str, NotesStore | None] | None = None,
        project_prompt_service: ProjectSystemPromptService | None = None,
    ) -> TaskSplitResult:
        """Generate a proposal using project context when supplied by review."""
        self.logger.info("task_split.py:generation_started", note_id=note.id)
        context = ""
        if project is not None and project_prompt_service is not None and stores is not None:
            summary = project_prompt_service.generate(project, stores)
            context = project_prompt_service.context_from_result(summary)
            if not context:
                self.logger.warn(
                    "task_split.py:project_context_unavailable",
                    project_id=project.id,
                    status=summary.status,
                )
        generated = self.client.generate_text(
            system_prompt=_SYSTEM_PROMPT,
            user_prompt=json.dumps(
                {
                    "task": note.text,
                    "revision_instructions": instructions.strip(),
                    **({
                        "project": {"id": project.id, "name": project.name, "path": project.path},
                        "project_context": context,
                    } if project is not None else {}),
                },
                ensure_ascii=False,
            ),
            max_tokens=8192,
            temperature=0.1,
            event="task_split",
            model=(os.environ.get("OPENROUTER_TASK_SPLIT_MODEL") or "").strip()
            or DEFAULT_MODEL,
        )
        if generated.status != STATUS_OK:
            self.logger.warn(
                "task_split.py:generation_failed",
                note_id=note.id,
                status=generated.status,
            )
            return TaskSplitResult(generated.status, detail=generated.detail)
        cleaned = _THINK_RE.sub("", generated.text or "").strip()
        fence = _FENCE_RE.match(cleaned)
        if fence:
            cleaned = fence.group("body").strip()
        try:
            payload = json.loads(cleaned)
        except (json.JSONDecodeError, TypeError):
            payload = None
        raw_tasks = payload.get("tasks") if isinstance(payload, dict) else None
        valid = (
            isinstance(payload, dict)
            and set(payload) == {"tasks"}
            and isinstance(raw_tasks, list)
            and 2 <= len(raw_tasks) <= _MAX_TASKS
            and all(
                isinstance(item, str)
                and item.strip()
                and len(item.strip()) <= _MAX_TEXT
                and "\n" not in item
                for item in raw_tasks or []
            )
        )
        if valid:
            tasks = tuple(item.strip() for item in raw_tasks)
            valid = (
                len({item.casefold() for item in tasks}) == len(tasks)
                and note.text.strip().casefold() not in {item.casefold() for item in tasks}
            )
        if not valid:
            self.logger.warn("task_split.py:invalid_response", note_id=note.id)
            return TaskSplitResult(
                "invalid_response", detail="The model did not return distinct child tasks"
            )
        self.logger.info(
            "task_split.py:generation_ready", note_id=note.id, count=len(tasks)
        )
        return TaskSplitResult("ready", tasks)
