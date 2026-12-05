"""Detect and repair AI task summaries that ended up on more than one note.

``agent_task`` is the ACC-published Kitty title of a live agent session
(``summary - worktree`` now; legacy titles also contain the project). The notes
overlay reads the worktree the note was worked in straight out of that string,
so a summary sitting on two notes does not merely look odd — it advertises the
wrong worktree for real work.

:mod:`src.notes.notes_store` now refuses to hand one title to a second note at
the write boundary, and the tmux monitor no longer correlates a shared session
to several notes. This module cleans up documents that were written *before*
those guards existed:

* :func:`find_agent_task_conflicts` reports every title held by 2+ notes and
  names the note that most plausibly owns it.
* :func:`repair_agent_task_conflicts` clears the summary from the other notes
  through the store's single write boundary, leaving one owner per title.

Owner selection uses the only evidence the document itself carries: the words
of the title (its summary and the worktree slug, which is derived from the
branch the agent created for that task) against the note's own text, with the
most recently created note winning ties — a stale title copied onto an old,
unrelated note scores nothing, while the note the run was actually started
from usually shares its distinctive words.

Major components:
    ``AgentTaskConflict``    One title, its chosen owner, and the losers.
    ``title_keywords``       Evidence words extracted from an ACC title.
    ``ownership_score``      Fraction of those words present in a note.
    ``find_agent_task_conflicts`` / ``repair_agent_task_conflicts``.

Usage:
    ``pa audit-agent-tasks`` reports conflicts; ``--fix`` repairs them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Sequence

from src.notes.agent_title import is_agent_title, split_acc_title
from src.notes.duplicate_detection import tokens

if TYPE_CHECKING:  # pragma: no cover - typing only
    from src.notes.notes_store import NoteEntry, NotesStore


# Words that carry no ownership evidence: branch-type prefixes, worktree
# markers and English filler that every note shares.
_EVIDENCE_STOPWORDS = frozenset(
    {
        "and",
        "are",
        "but",
        "chore",
        "docs",
        "feat",
        "fix",
        "for",
        "from",
        "its",
        "not",
        "perf",
        "refactor",
        "test",
        "that",
        "the",
        "then",
        "this",
        "with",
        "wt",
    }
)

# Shorter tokens ("of", "ai", "ca1") match by accident far too often.
_MIN_EVIDENCE_LENGTH = 3


@dataclass(frozen=True)
class AgentTaskConflict:
    """One AI task summary found on more than one note.

    Attributes:
        title: The duplicated ``agent_task`` string.
        owner_id: Id of the note that keeps the title.
        duplicate_ids: Ids of the notes the title is cleared from, best
            candidate first.
        scores: Ownership score per note id, for reporting and diagnostics.
    """

    title: str
    owner_id: str
    duplicate_ids: tuple[str, ...]
    scores: dict[str, float] = field(default_factory=dict)


def title_keywords(title: str) -> set[str]:
    """Return the distinctive words an ACC title contributes as evidence.

    The summary segment and the worktree slug are used (the project segment is
    identical for every note of a project, so it cannot discriminate). Dashes
    and underscores in the slug are split into words.

    Args:
        title: Raw ``agent_task`` string.

    Returns:
        Lowercase evidence words, possibly empty.
    """
    raw = str(title or "")
    segments = split_acc_title(raw)
    if segments is not None:
        summary, _project, worktree_slug = segments
        worktree = worktree_slug.replace("-", " ").replace("_", " ")
    else:
        parts = raw.rsplit(" - ", 2)
        summary = parts[0] if parts else ""
        worktree = (
            parts[2].replace("-", " ").replace("_", " ")
            if len(parts) == 3
            else ""
        )
    return {
        word
        for word in tokens(f"{summary} {worktree}")
        if len(word) >= _MIN_EVIDENCE_LENGTH and word not in _EVIDENCE_STOPWORDS
    }


def ownership_score(title: str, text: str) -> float:
    """Score how strongly a note's own text supports owning ``title``.

    Args:
        title: Raw ``agent_task`` string.
        text: The note's user-written text.

    Returns:
        Fraction (0.0-1.0) of the title's evidence words present in the note,
        or 0.0 when the title carries no usable evidence.
    """
    keywords = title_keywords(title)
    if not keywords:
        return 0.0
    present = keywords & set(tokens(str(text or "")))
    return len(present) / len(keywords)


def _owner_rank(entry: "NoteEntry", score: float) -> tuple[float, str, str]:
    """Return the sort key that decides which note keeps a contested title.

    Highest evidence score wins; the most recently created note breaks a tie
    (an old note that merely inherited the title has nothing to do with the
    run), and the id breaks a remaining tie so repairs stay deterministic.

    Args:
        entry: Candidate note.
        score: Its :func:`ownership_score` for the contested title.

    Returns:
        Descending-sort key ``(score, created_at, id)``.
    """
    return (score, str(entry.created_at or ""), str(entry.id))


def find_agent_task_conflicts(
    entries: Sequence["NoteEntry"],
) -> list[AgentTaskConflict]:
    """Group notes by AI task summary and report every title held by several.

    Args:
        entries: Notes to inspect (typically ``store.read_entries_sorted()``).

    Returns:
        One :class:`AgentTaskConflict` per duplicated ACC title, ordered by
        title for stable reports.
    """
    by_title: dict[str, list["NoteEntry"]] = {}
    for entry in entries:
        title = str(getattr(entry, "agent_task", "") or "").strip()
        if not title or not is_agent_title(title):
            continue
        by_title.setdefault(title, []).append(entry)

    conflicts: list[AgentTaskConflict] = []
    for title in sorted(by_title):
        holders = by_title[title]
        if len(holders) < 2:
            continue
        scores = {str(entry.id): ownership_score(title, entry.text) for entry in holders}
        ranked = sorted(
            holders,
            key=lambda entry: _owner_rank(entry, scores[str(entry.id)]),
            reverse=True,
        )
        conflicts.append(
            AgentTaskConflict(
                title=title,
                owner_id=str(ranked[0].id),
                duplicate_ids=tuple(str(entry.id) for entry in ranked[1:]),
                scores=scores,
            )
        )
    return conflicts


def repair_agent_task_conflicts(
    store: "NotesStore", *, dry_run: bool = False, logger=None
) -> list[AgentTaskConflict]:
    """Leave one owner per AI task summary in ``store``.

    Every note that lost the contest has its ``agent_task`` cleared, so the
    overlay stops showing a foreign task description (and worktree) on it. The
    winner is untouched, and notes are never deleted or otherwise edited.

    Args:
        store: Notes store to audit and (unless ``dry_run``) repair.
        dry_run: When true, report the conflicts without writing.
        logger: Optional shared logger for file-only diagnostics.

    Returns:
        The conflicts that were found (and repaired when not ``dry_run``).
    """
    conflicts = find_agent_task_conflicts(store.read_entries_sorted())
    if not conflicts:
        return []
    if logger is not None:
        logger.warn(
            "agent_task_audit.py:conflicts_found",
            collection=store.collection,
            conflicts=len(conflicts),
            dry_run=dry_run,
        )
    if dry_run:
        return conflicts
    for conflict in conflicts:
        for note_id in conflict.duplicate_ids:
            cleared = store.clear_agent_task_by_id(note_id)
            if logger is not None:
                logger.warn(
                    "agent_task_audit.py:duplicate_title_cleared",
                    note_id=note_id,
                    owner_id=conflict.owner_id,
                    cleared=cleared is not None,
                    title=conflict.title[:120],
                )
    return conflicts


def format_conflicts(conflicts: Sequence[AgentTaskConflict], *, fixed: bool) -> str:
    """Render a human-readable audit report.

    Args:
        conflicts: Conflicts from :func:`find_agent_task_conflicts`.
        fixed: Whether the duplicates were cleared (past tense) or only found.

    Returns:
        Multi-line report; a single reassuring line when nothing is wrong.
    """
    if not conflicts:
        return "No AI task summary is shared by two notes."
    verb = "cleared from" if fixed else "also on"
    lines = [
        f"{len(conflicts)} AI task summary(s) shared by several notes:",
    ]
    for conflict in conflicts:
        lines.append(f"\n  {conflict.title}")
        owner_score = conflict.scores.get(conflict.owner_id, 0.0)
        lines.append(f"    owner  {conflict.owner_id}  (evidence {owner_score:.2f})")
        for note_id in conflict.duplicate_ids:
            score = conflict.scores.get(note_id, 0.0)
            lines.append(f"    {verb} {note_id}  (evidence {score:.2f})")
    return "\n".join(lines)


__all__ = [
    "AgentTaskConflict",
    "find_agent_task_conflicts",
    "format_conflicts",
    "ownership_score",
    "repair_agent_task_conflicts",
    "title_keywords",
]
