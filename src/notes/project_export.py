"""Render one project's notes into a chat-ready Markdown export.

Backs the projects submenu ``i`` / ``Ctrl+I`` hotkeys (see notes_mode
``_export_project_notes``):

- Plain **I** collects tagged notes from the active and done stores, then asks
  the shared Qwen Flash model to compress them into a comprehensive
  key-features / completed-work list for the clipboard.
- **Ctrl+I** formats the full project history (including used/history notes)
  as raw Markdown with no model call.

The pure formatters and the compression service are side-effect free with
respect to notes data so they are unit-testable without a clipboard, overlay,
or live notes document; stores are only read, never mutated (see AGENTS.md
"Notes Data Is Sacred").
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from ..base_component import BaseComponent
from ..kitty_openrouter_client import KittyOpenRouterClient
from ..openrouter_client import DEFAULT_MODEL, STATUS_OK
from .notes_store import NoteEntry, NotesStore, ProjectEntry

# Lead-in placed under the title so a pasted export reads as a request for
# analysis rather than a raw data dump. Filled with the project name.
EXPORT_INTRO_TEMPLATE = (
    "Below are my notes for the project “{name}”, grouped by status. "
    "Please review them and help me think through the ideas, priorities, and "
    "next steps for this project."
)
# Shown in place of the note sections when the project has no tagged notes in
# any of the supplied stores.
EXPORT_EMPTY_BODY = "_This project has no notes yet._"

# Compressed-export empty body (no model call when there is nothing to summarize).
COMPRESS_EMPTY_BODY = "_This project has no notes yet to summarize._"

EXPORT_COMPRESS_MAX_TOKENS = 16_384
EXPORT_COMPRESS_TEMPERATURE = 0.0

COMPRESS_SYSTEM_PROMPT = """
You compress one software project's notes into a comprehensive key-features and
completed-work list for pasting into a chat.

Ground every bullet only in the supplied notes. Prefer Done/completed work and
material capabilities that the notes clearly show were built or shipped. Include
important in-progress and planned work only when it is already concrete in the
notes, and label unfinished items clearly so they are not mistaken for shipped
features.

Rules:
- Produce a comprehensive list of the project's key features and completed work.
- Never invent architecture, features, releases, or completed work that the notes
  do not support.
- Do not drop material completed items that appear in Done (or equivalent)
  sections; group related notes into clear feature bullets when helpful.
- Return only the final Markdown document: a short title, then bullet lists
  under clear headings (for example Key features completed, In progress, Planned).
- No code fences, hidden reasoning, chain-of-thought, or preamble.
""".strip()

_FENCE_RE = re.compile(
    r"^\s*```(?:markdown|md)?\s*\n(?P<body>.*)\n```\s*$",
    re.IGNORECASE | re.DOTALL,
)
_THINK_RE = re.compile(
    r"<think>.*?</think>|<think>.*$",
    re.IGNORECASE | re.DOTALL,
)


@dataclass(frozen=True)
class ProjectExportCompressProgress:
    """One user-visible compression stage."""

    percent: int
    message: str


@dataclass(frozen=True)
class ProjectExportCompressResult:
    """Outcome of one project-export compression run."""

    status: str
    document: str
    detail: str = ""
    note_count: int = 0
    status_counts: list[tuple[str, int]] = field(default_factory=list)


def collect_project_entries(
    project_id: str,
    stores: Mapping[str, NotesStore | None],
) -> list[tuple[str, list[NoteEntry]]]:
    """Return per-status note lists for one project, skipping empty sections.

    Args:
        project_id: Stable id of the project whose notes are exported.
        stores: Ordered mapping of a status label (``"Todo"``, ``"Done"``, …)
            to the store holding that collection; ``None`` values are ignored
            so callers can pass optional stores directly.

    Returns:
        A list of ``(label, entries)`` pairs preserving the ``stores`` order,
        containing only labels that have at least one note tagged with
        ``project_id``. The stores are read, never modified.
    """
    sections: list[tuple[str, list[NoteEntry]]] = []
    for label, store in stores.items():
        if store is None:
            continue
        entries = [
            entry
            for entry in store.read_entries_sorted()
            if entry.project == project_id
        ]
        if entries:
            sections.append((label, entries))
    return sections


def _note_block(index: int, entry: NoteEntry) -> str:
    """Return one numbered Markdown bullet with the note text and metadata.

    Continuation lines of a multi-line note are indented so the numbered list
    stays readable when pasted into a chat interface. Optional metadata
    (priority, deadline, event date, and the latest agent analysis summary) is
    appended as short parenthetical annotations only when present.

    Args:
        index: 1-based position of the note within its status section.
        entry: The note to render.

    Returns:
        A Markdown list item, possibly spanning several indented lines.
    """
    metadata: list[str] = []
    if entry.priority:
        metadata.append(f"priority: {entry.priority}")
    if entry.deadline:
        metadata.append(f"deadline: {entry.deadline}")
    if entry.event_date:
        metadata.append(f"event: {entry.event_date}")
    if entry.agent_task:
        metadata.append(f"analysis: {entry.agent_task}")
    suffix = f" ({'; '.join(metadata)})" if metadata else ""
    text = entry.text.strip().replace("\r\n", "\n").replace("\r", "\n")
    # Indent wrapped/continuation lines under the "N. " marker so multi-line
    # notes stay visually attached to their number in the pasted export.
    body = text.replace("\n", "\n   ")
    return f"{index}. {body}{suffix}"


def format_project_export(
    project: ProjectEntry,
    stores: Mapping[str, NotesStore | None],
) -> str:
    """Return a chat-ready Markdown export of one project's notes.

    The document opens with the project name as a heading and a short lead-in
    inviting analysis, then lists every tagged note grouped under its status
    (``## Todo (n)`` …), and closes with a total count. Projects with no tagged
    notes still produce a valid document with an explicit empty-state line so
    the clipboard write and pasted result are never blank.

    Args:
        project: The selected project whose notes are exported.
        stores: Ordered status-label to store mapping (see
            :func:`collect_project_entries`).

    Returns:
        The complete Markdown export string.
    """
    sections = collect_project_entries(project.id, stores)
    lines = [f"# Project notes: {project.name}", "", EXPORT_INTRO_TEMPLATE.format(name=project.name)]
    total = 0
    for label, entries in sections:
        total += len(entries)
        lines.append("")
        lines.append(f"## {label} ({len(entries)})")
        for position, entry in enumerate(entries, start=1):
            lines.append(_note_block(position, entry))
    lines.append("")
    if total == 0:
        lines.append(EXPORT_EMPTY_BODY)
    else:
        list_count = len(sections)
        plural = "list" if list_count == 1 else "lists"
        note_word = "note" if total == 1 else "notes"
        lines.append(f"_Total: {total} {note_word} across {list_count} {plural}._")
    return "\n".join(lines)


def count_project_notes(
    project_id: str,
    stores: Mapping[str, NotesStore | None],
) -> int:
    """Return how many notes are tagged with ``project_id`` across ``stores``.

    Used for the copy-confirmation toast so the feedback can state how many
    notes were exported without re-formatting the whole document.

    Args:
        project_id: Stable id of the project.
        stores: Same status-label to store mapping used for the export.

    Returns:
        The total tagged-note count.
    """
    return sum(len(entries) for _, entries in collect_project_entries(project_id, stores))


def count_project_notes_by_status(
    project_id: str,
    stores: Mapping[str, NotesStore | None],
) -> list[tuple[str, int]]:
    """Return per-status tagged-note counts for one project.

    Used by the export confirmation popup so the feedback can break the total
    down per status (``5 Todo``, ``2 In Progress``, …) instead of only stating
    a grand total. Shares :func:`collect_project_entries` with the export
    itself, so the stores are read once per call and never modified.

    Args:
        project_id: Stable id of the project.
        stores: Same status-label to store mapping used for the export.

    Returns:
        A list of ``(label, count)`` pairs preserving the ``stores`` order and
        containing only statuses that have at least one tagged note.
    """
    return [
        (label, len(entries))
        for label, entries in collect_project_entries(project_id, stores)
    ]


def clean_compressed_export_text(model_text: str) -> str:
    """Strip think blocks and optional Markdown fences from model output.

    Args:
        model_text: Raw text returned by the text-generation client.

    Returns:
        Cleaned Markdown suitable for the clipboard, possibly empty.
    """
    cleaned = _THINK_RE.sub("", model_text or "").strip()
    match = _FENCE_RE.fullmatch(cleaned)
    if match:
        cleaned = match.group("body").strip()
    return cleaned


class ProjectExportCompressService(BaseComponent):
    """Compress project notes into a key-features list via Qwen Flash."""

    def __init__(self, *, client=None, logger=None):
        """Initialize the compression service.

        Args:
            client: Text generator implementing ``generate_text`` (defaults to
                the shared Kitty OpenRouter adapter).
            logger: Centralized project logger.
        """
        super().__init__(logger)
        self.client = client or KittyOpenRouterClient(logger=self.logger)
        self.log_entry(
            "project_export.py_ProjectExportCompressService.__init__",
            client=type(self.client).__name__,
        )

    def compress(
        self,
        project: ProjectEntry,
        stores: Mapping[str, NotesStore | None],
        *,
        progress_callback: Callable[[ProjectExportCompressProgress], None] | None = None,
    ) -> ProjectExportCompressResult:
        """Build a comprehensive features list from project-tagged notes.

        Reads stores only. Empty projects return a safe non-blank document
        without calling the model. Failures return a structured status with an
        empty document so callers never invent clipboard content.

        Args:
            project: Selected project whose notes are summarized.
            stores: Status-label to read-only notes store mapping.
            progress_callback: Optional stage receiver for UI feedback.

        Returns:
            :class:`ProjectExportCompressResult` with compressed Markdown on
            success (``status == STATUS_OK``).
        """
        self.log_entry(
            "project_export.py_compress",
            project_id=project.id,
            project_name=project.name,
        )
        self._progress(progress_callback, 10, "Collecting project notes…")
        status_counts = count_project_notes_by_status(project.id, stores)
        note_count = sum(count for _, count in status_counts)
        notes_document = format_project_export(project, stores)
        if note_count == 0:
            document = (
                f"# Project features: {project.name}\n\n{COMPRESS_EMPTY_BODY}"
            )
            self._progress(progress_callback, 100, "No notes to compress.")
            self.logger.info(
                "project_export.py:compress_empty",
                project_id=project.id,
            )
            return ProjectExportCompressResult(
                STATUS_OK,
                document,
                note_count=0,
                status_counts=status_counts,
            )

        self._progress(progress_callback, 40, "Compressing with Qwen Flash…")
        user_prompt = self._user_prompt(project, notes_document)
        model = (
            (os.environ.get("OPENROUTER_PROJECT_EXPORT_MODEL") or "").strip()
            or DEFAULT_MODEL
        )
        generated = self.client.generate_text(
            system_prompt=COMPRESS_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            max_tokens=EXPORT_COMPRESS_MAX_TOKENS,
            temperature=EXPORT_COMPRESS_TEMPERATURE,
            event="project_export_compress",
            model=model,
        )
        if generated.status != STATUS_OK:
            self.logger.warn(
                "project_export.py:compress_failed",
                project_id=project.id,
                status=generated.status,
                detail=(generated.detail or "")[:300],
            )
            self._progress(progress_callback, 100, "Compression failed.")
            return ProjectExportCompressResult(
                generated.status,
                "",
                detail=generated.detail,
                note_count=note_count,
                status_counts=status_counts,
            )

        self._progress(progress_callback, 85, "Cleaning compressed Markdown…")
        document = clean_compressed_export_text(generated.text)
        if not document:
            self.logger.warn(
                "project_export.py:compress_empty_model",
                project_id=project.id,
            )
            self._progress(progress_callback, 100, "Model returned empty document.")
            return ProjectExportCompressResult(
                "empty",
                "",
                detail="model returned no Markdown",
                note_count=note_count,
                status_counts=status_counts,
            )

        self.logger.info(
            "project_export.py:compress_complete",
            project_id=project.id,
            note_count=note_count,
            characters=len(document),
        )
        self._progress(progress_callback, 100, "Compression complete.")
        return ProjectExportCompressResult(
            STATUS_OK,
            document,
            note_count=note_count,
            status_counts=status_counts,
        )

    @staticmethod
    def _user_prompt(project: ProjectEntry, notes_document: str) -> str:
        """Build the model user message from the raw export document.

        Args:
            project: Project being compressed (name used for framing).
            notes_document: Full raw Markdown export of tagged notes.

        Returns:
            User prompt text including the notes document.
        """
        return (
            f"Project name: {project.name}\n"
            f"Project id: {project.id}\n\n"
            "Compress the following project notes into a comprehensive key-features "
            "and completed-work list. Cover every material capability the notes show "
            "was built or completed; do not invent features.\n\n"
            f"<project_notes>\n{notes_document}\n</project_notes>\n\n"
            "Return only the final Markdown features list now."
        )

    @staticmethod
    def _progress(
        callback: Callable[[ProjectExportCompressProgress], None] | None,
        percent: int,
        message: str,
    ) -> None:
        """Send one bounded stage update when a callback is configured."""
        if callback is not None:
            callback(
                ProjectExportCompressProgress(max(0, min(percent, 100)), message)
            )


__all__ = [
    "COMPRESS_EMPTY_BODY",
    "COMPRESS_SYSTEM_PROMPT",
    "EXPORT_COMPRESS_MAX_TOKENS",
    "EXPORT_COMPRESS_TEMPERATURE",
    "EXPORT_EMPTY_BODY",
    "EXPORT_INTRO_TEMPLATE",
    "ProjectExportCompressProgress",
    "ProjectExportCompressResult",
    "ProjectExportCompressService",
    "clean_compressed_export_text",
    "collect_project_entries",
    "count_project_notes",
    "count_project_notes_by_status",
    "format_project_export",
]
