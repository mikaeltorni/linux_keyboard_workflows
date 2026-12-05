"""Pure browse-list filter predicate and persisted filter state for notes mode."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .notes_store import GroupEntry, NoteEntry

# Sentinel stored in harness/model/effort filter sets meaning "note has no value".
FILTER_NONE = "__none__"

FILTER_CATEGORIES = (
    "projects",
    "groups",
    "tags",
    "harness",
    "model",
    "effort",
)

_EMPTY_FILTER_DICT: dict[str, list[str]] = {
    category: [] for category in FILTER_CATEGORIES
}


@dataclass
class BrowseFilterState:
    """Persisted browse-list filter selections stored in ``notes.json``."""

    projects: list[str] = field(default_factory=list)
    groups: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    harness: list[str] = field(default_factory=list)
    model: list[str] = field(default_factory=list)
    effort: list[str] = field(default_factory=list)

    def as_sets(self) -> dict[str, set[str]]:
        """Return each dimension as a set for predicate evaluation."""
        return {category: set(getattr(self, category)) for category in FILTER_CATEGORIES}

    @classmethod
    def from_sets(cls, state: Mapping[str, set[str]]) -> BrowseFilterState:
        """Build a persisted state from in-memory filter sets."""
        return cls(
            **{
                category: sorted(state.get(category, set()))
                for category in FILTER_CATEGORIES
            }
        )

    def as_dict(self) -> dict[str, list[str]]:
        """Serialize to the ``browse_filters`` JSON object."""
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any] | None) -> BrowseFilterState:
        """Load a persisted state, ignoring unknown keys and coercing lists."""
        if not raw:
            return cls()
        return cls(
            **{
                category: [
                    value
                    for value in raw.get(category, [])
                    if isinstance(value, str)
                ]
                for category in FILTER_CATEGORIES
            }
        )

    @classmethod
    def empty_dict(cls) -> dict[str, list[str]]:
        """Return the default empty ``browse_filters`` document shape."""
        return dict(_EMPTY_FILTER_DICT)


def project_ids_for_group_filter(
    groups: Sequence[GroupEntry], group_filter: set[str]
) -> set[str]:
    """Return the union of project ids referenced by the active group filter."""
    project_ids: set[str] = set()
    for group in groups:
        if group.id in group_filter:
            project_ids.update(group.project_ids)
    return project_ids


def _matches_or_dimension(
    value: str | None, selected: set[str], *, none_sentinel: str = FILTER_NONE
) -> bool:
    """Return whether ``value`` matches an OR-style agent-metadata filter."""
    if not selected:
        return True
    if none_sentinel in selected and not value:
        return True
    return bool(value and value in selected)


def _matches_group_dimension(
    project: str | None,
    selected: set[str],
    selected_project_ids: set[str],
    all_project_ids: set[str],
) -> bool:
    """Return whether a note's project matches a group filter plus ``none``.

    ``selected_project_ids`` is the union of the *selected* groups' project ids
    (a note whose project is in it matches the group dimension). When
    ``FILTER_NONE`` is selected the note also matches if it is untagged or its
    project belongs to no group at all.
    """
    if not selected:
        return True
    if FILTER_NONE in selected and (project is None or project not in all_project_ids):
        return True
    return bool(project and project in selected_project_ids)


def _matches_tag_dimension(tags: list[str], selected: set[str]) -> bool:
    """Return whether ``tags`` match a tag filter that may include ``FILTER_NONE``.

    Real tag ids are AND-matched (the note must carry every selected tag). When
    ``FILTER_NONE`` is selected an otherwise-untagged note also matches, so the
    dimension becomes an OR between "untagged" and "has all selected tags".
    """
    if not selected:
        return True
    if FILTER_NONE in selected and not tags:
        return True
    real = selected - {FILTER_NONE}
    return bool(real and real.issubset(set(tags)))


def filter_workspace_entries(
    entries: Sequence[NoteEntry], workspace_filter: set[str]
) -> list[NoteEntry]:
    """Narrow entries to the saved per-workspace project selection.

    The workspace filter is a saved set of project ids attached to one desktop
    workspace: while it is non-empty only notes tagged with one of those
    projects are visible on that workspace. Selecting ``FILTER_NONE`` also
    shows notes that carry no project tag. An empty filter (no selection saved
    for the workspace) leaves every entry visible.
    """
    if not workspace_filter:
        return list(entries)
    return [
        entry
        for entry in entries
        if _matches_or_dimension(entry.project, workspace_filter)
    ]


def filter_browse_entries(
    entries: list[NoteEntry],
    *,
    project_filter: set[str],
    group_filter: set[str],
    tag_filter: set[str],
    harness_filter: set[str],
    model_filter: set[str],
    effort_filter: set[str],
    groups: Sequence[GroupEntry],
    exclude_daily: bool = True,
    agent_defaults: Mapping[str, tuple[str | None, str | None]] | None = None,
) -> list[NoteEntry]:
    """Narrow browse-list entries to the active filter dimensions.

    Daily tasks are removed when ``exclude_daily`` is true. Within each
    dimension selections are OR-matched except tags, which are AND-matched.
    Every dimension with a non-empty selection must pass (AND across kinds).
    ``agent_defaults`` supplies metadata for fixed-model harnesses when an
    older note stores only the harness; it never changes the entry itself.

    Selecting the ``FILTER_NONE`` sentinel in the projects, groups, or tags
    dimension shows the untagged notes for that dimension (notes with no
    project, no group membership, or no tags), so they are no longer left out
    when a positive selection is also active in that dimension.
    """
    result = list(entries)
    if exclude_daily:
        result = [entry for entry in result if not entry.daily]
    if project_filter:
        result = [
            entry
            for entry in result
            if _matches_or_dimension(entry.project, project_filter)
        ]
    if group_filter:
        selected_project_ids = project_ids_for_group_filter(groups, group_filter)
        all_project_ids = (
            set().union(*[group.project_ids for group in groups]) if groups else set()
        )
        result = [
            entry
            for entry in result
            if _matches_group_dimension(
                entry.project, group_filter, selected_project_ids, all_project_ids
            )
        ]
    if tag_filter:
        result = [entry for entry in result if _matches_tag_dimension(entry.tags, tag_filter)]
    if harness_filter:
        result = [
            entry
            for entry in result
            if _matches_or_dimension(entry.agent_harness, harness_filter)
        ]
    defaults = agent_defaults or {}
    if model_filter:
        result = [
            entry
            for entry in result
            if _matches_or_dimension(
                entry.agent_model
                or defaults.get(entry.agent_harness or "", (None, None))[0],
                model_filter,
            )
        ]
    if effort_filter:
        result = [
            entry
            for entry in result
            if _matches_or_dimension(
                entry.agent_effort
                or defaults.get(entry.agent_harness or "", (None, None))[1],
                effort_filter,
            )
        ]
    return result


def any_filter_active(
    *,
    project_filter: set[str],
    group_filter: set[str],
    tag_filter: set[str],
    harness_filter: set[str],
    model_filter: set[str],
    effort_filter: set[str],
) -> bool:
    """Return whether any browse-list filter dimension is active."""
    return bool(
        project_filter
        or group_filter
        or tag_filter
        or harness_filter
        or model_filter
        or effort_filter
    )
