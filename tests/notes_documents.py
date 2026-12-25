"""Synthetic notes documents for every schema version."""

from src import native

CURRENT_VERSION = 23
UNKNOWN_ROOT = {
    "future_root": {"keep": ["ø", "日本", "👩‍💻", "\u2028", "\x7f"], "empty": {}, "none": []},
    "future_big": 123456789012345678901234567890,
}
UNKNOWN_NOTE = {"future_note": {"nested": [1, 2.5, None, True, "\t\"\\\b"]}}
# The version that introduced each note field, with the value a fixture stores.
NOTE_FIELDS = (
    (3, {"priority": "high"}),
    (4, {"project": "p1"}),
    (6, {"daily": True, "daily_done_at": None}),
    (7, {"tags": ["t1"]}),
    (8, {"event_date": None}),
    (10, {"notify_before": "00:15:00"}),
    (12, {"agent_harness": "ca", "agent_model": None, "agent_effort": "high"}),
    (16, {"blocked_on": None}),
    (18, {"schedule_duration": None, "schedule_started_at": None}),
    (20, {"images": ["0" * 32 + ".png"]}),
)
# The version that introduced each collection.
COLLECTIONS = (
    (2, "current_notes"),
    (9, "in_progress_notes"),
    (19, "scheduled_notes"),
    (13, "blocked_notes"),
    (2, "used_notes"),
    (5, "done_notes"),
)


def note_for(version, identity, text="Fix the café ☕ build"):
    """Build one note holding exactly the fields its version knew, plus an unknown one.

    Parameters: version - schema version from 2; identity - stable id; text - note text.
    Returns: the note mapping.
    """
    print(f"version={version} identity={identity} text={text!r}")
    note = {
        "id": identity,
        "text": text,
        "created_at": "2030-01-01T08:00:00.000001+02:00",
        "deadline": "2030-01-02T09:30+02:00",
        "notify": True,
        "notified_at": None,
    }
    for introduced, fields in NOTE_FIELDS:
        if version >= introduced:
            note.update(fields)
    if version in (8, 9) and identity.startswith("done"):
        note["event_date"] = "2030-02-01T10:00+02:00"
    if version >= 17 and identity.startswith("current"):
        note["chronotype"] = "midday" if version >= 23 else "afternoon"
    note.update(UNKNOWN_NOTE)
    print(note)
    return note


def document_for(version, notes=2):
    """Build a valid document of one schema version with unknown fields.

    Parameters: version - schema version from 1 through 23; notes - notes per collection.
    Returns: the document mapping.
    """
    print(f"version={version} notes={notes}")
    document = {"version": version}
    if version == 1:
        document.update(current_notes=["first ☕", "second"], used_notes=["old"])
    else:
        for introduced, name in COLLECTIONS:
            if version >= introduced:
                prefix = name.removesuffix("_notes")
                document[name] = [note_for(version, f"{prefix}{index}") for index in range(notes)]
    if version >= 4:
        project = {"id": "p1", "name": "Prosjekt Å", "color": [1, 2, 3], "future_project": "ja"}
        document["projects"] = [project | ({"hidden": True} if version >= 14 else {})]
    if version >= 7:
        document["tags"] = [{"id": "t1", "name": "tag", "color": [0, 255, 9], "future_tag": 1}]
    if version >= 11:
        document["groups"] = [{"id": "g1", "name": "group", "project_ids": ["p1"]}]
    if version >= 15:
        document["browse_filters"] = {
            "projects": ["p1"], "groups": [], "tags": [], "harness": ["__none__"],
            "model": [], "effort": [], "future_filter": ["x"],
        }
    if version >= 17:
        document["agent_presets"] = [{"id": "a1", "harness": "ca", "model": None, "effort": "max"}]
    if version >= 21:
        document["workspace_filters"] = {"3": ["p1"]}
    if version >= 22:
        document["workspace_placements"] = {"3": {"monitor": 2, "tile": "left"}}
    document.update(UNKNOWN_ROOT)
    print(f"document={sorted(document)}")
    return document


def merge_into(target, source):
    """Add the source to a target document through the native merge.

    Parameters: target - document changed in place; source - document to add.
    Returns: whether the target changed.
    """
    print(f"target={target} source={source}")
    merged = native.call("merge_notes", target=target, source=source)
    target.clear()
    target.update(merged["document"])
    print(merged["changed"])
    return merged["changed"]
