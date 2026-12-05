"""Tests for the pure browse-list filter predicate."""

from src.notes.browse_filter import FILTER_NONE, filter_browse_entries
from src.notes.notes_store import NoteEntry, NotesStore


def _entry(
    text: str,
    *,
    project: str | None = None,
    tags: list[str] | None = None,
    harness: str | None = None,
    model: str | None = None,
    effort: str | None = None,
    daily: bool = False,
) -> NoteEntry:
    return NoteEntry(
        id=text,
        text=text,
        created_at="2026-01-01T00:00:00+00:00",
        project=project,
        tags=tags or [],
        agent_harness=harness,
        agent_model=model,
        agent_effort=effort,
        daily=daily,
    )


def test_filter_excludes_daily_tasks(tmp_path):
    entries = [_entry("daily", daily=True), _entry("todo")]
    visible = filter_browse_entries(entries, project_filter=set(), group_filter=set(), tag_filter=set(), harness_filter=set(), model_filter=set(), effort_filter=set(), groups=[])
    assert [entry.text for entry in visible] == ["todo"]


def test_filter_project_and_tag_together(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json")
    pa = store.add_project("aa", (1, 2, 3))
    ta = store.add_tag("ship", (4, 5, 6))
    entries = [
        _entry("match", project=pa.id, tags=[ta.id]),
        _entry("proj-only", project=pa.id),
        _entry("tag-only", tags=[ta.id]),
        _entry("other"),
    ]
    visible = filter_browse_entries(
        entries,
        project_filter={pa.id},
        group_filter=set(),
        tag_filter={ta.id},
        harness_filter=set(),
        model_filter=set(),
        effort_filter=set(),
        groups=[],
    )
    assert [entry.text for entry in visible] == ["match"]


def test_filter_agent_harness_model_effort(tmp_path):
    entries = [
        _entry("full", harness="ca", model="gpt-6-astra", effort="high"),
        _entry("harness-only", harness="cca"),
        _entry("unset"),
    ]
    visible = filter_browse_entries(
        entries,
        project_filter=set(),
        group_filter=set(),
        tag_filter=set(),
        harness_filter={"ca"},
        model_filter={"gpt-6-astra"},
        effort_filter={"high"},
        groups=[],
    )
    assert [entry.text for entry in visible] == ["full"]

    unset_only = filter_browse_entries(
        entries,
        project_filter=set(),
        group_filter=set(),
        tag_filter=set(),
        harness_filter={FILTER_NONE},
        model_filter={FILTER_NONE},
        effort_filter={FILTER_NONE},
        groups=[],
    )
    assert [entry.text for entry in unset_only] == ["unset"]


def test_filter_uses_fixed_agent_metadata_for_legacy_entries():
    """Harness-only fixed-model agents remain discoverable by model and effort."""
    entries = [_entry("legacy oa", harness="oa"), _entry("unset")]
    visible = filter_browse_entries(
        entries,
        project_filter=set(),
        group_filter=set(),
        tag_filter=set(),
        harness_filter={"oa"},
        model_filter={"hy3"},
        effort_filter={"high"},
        groups=[],
        agent_defaults={"oa": ("hy3", "high")},
    )
    assert [entry.text for entry in visible] == ["legacy oa"]


def _group(group_id: str, project_ids: list[str]):
    from src.notes.notes_store import GroupEntry

    return GroupEntry(id=group_id, name=group_id, project_ids=project_ids)


def test_project_filter_none_shows_untagged_notes(tmp_path):
    entries = [
        _entry("tagged", project="p1"),
        _entry("untagged"),
    ]
    assert filter_browse_entries(
        entries,
        project_filter={FILTER_NONE},
        group_filter=set(),
        tag_filter=set(),
        harness_filter=set(),
        model_filter=set(),
        effort_filter=set(),
        groups=[],
    ) == [_entry("untagged")]


def test_project_filter_or_combines_none_and_positive(tmp_path):
    entries = [
        _entry("tagged", project="p1"),
        _entry("other", project="p2"),
        _entry("untagged"),
    ]
    visible = filter_browse_entries(
        entries,
        project_filter={"p1", FILTER_NONE},
        group_filter=set(),
        tag_filter=set(),
        harness_filter=set(),
        model_filter=set(),
        effort_filter=set(),
        groups=[],
    )
    assert sorted(e.text for e in visible) == ["tagged", "untagged"]


def test_group_filter_none_shows_untagged_and_unlisted_projects(tmp_path):
    groups = [_group("g1", ["p1"])]
    entries = [
        _entry("in-group", project="p1"),
        _entry("other-proj", project="p2"),
        _entry("untagged"),
    ]
    visible = filter_browse_entries(
        entries,
        project_filter=set(),
        group_filter={"g1", FILTER_NONE},
        tag_filter=set(),
        harness_filter=set(),
        model_filter=set(),
        effort_filter=set(),
        groups=groups,
    )
    # Group g1 keeps "in-group"; FILTER_NONE additionally keeps the untagged and
    # the project that belongs to no group ("other-proj").
    assert sorted(e.text for e in visible) == ["in-group", "other-proj", "untagged"]


def test_tag_filter_none_shows_untagged_alongside_and_match(tmp_path):
    entries = [
        _entry("has-both", tags=["t1", "t2"]),
        _entry("has-t1", tags=["t1"]),
        _entry("untagged"),
    ]
    visible = filter_browse_entries(
        entries,
        project_filter=set(),
        group_filter=set(),
        tag_filter={"t1", FILTER_NONE},
        harness_filter=set(),
        model_filter=set(),
        effort_filter=set(),
        groups=[],
    )
    # AND match on t1 still requires t1; untagged adds the untagged note.
    assert sorted(e.text for e in visible) == ["has-both", "has-t1", "untagged"]


def test_tag_filter_none_alone_excludes_tagged(tmp_path):
    entries = [
        _entry("has-t1", tags=["t1"]),
        _entry("untagged"),
    ]
    visible = filter_browse_entries(
        entries,
        project_filter=set(),
        group_filter=set(),
        tag_filter={FILTER_NONE},
        harness_filter=set(),
        model_filter=set(),
        effort_filter=set(),
        groups=[],
    )
    assert [e.text for e in visible] == ["untagged"]


def test_every_dimension_empty_passes_through(tmp_path):
    entries = [_entry("a", project="p1", tags=["t1"]), _entry("b")]
    visible = filter_browse_entries(
        entries,
        project_filter=set(),
        group_filter=set(),
        tag_filter=set(),
        harness_filter=set(),
        model_filter=set(),
        effort_filter=set(),
        groups=[],
    )
    assert [e.text for e in visible] == ["a", "b"]
