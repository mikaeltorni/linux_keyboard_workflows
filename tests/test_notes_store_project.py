"""Tests for test_notes_store: project scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_project_label_round_trips_through_add_and_reload(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    project = store.add_project("agent command center", (10, 20, 30), "ACC")
    assert project is not None
    assert project.label == "ACC"
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["projects"][0]["label"] == "ACC"
    reopened = NotesStore(path=path, collection="current_notes")
    assert reopened.read_projects()[0].label == "ACC"




def test_project_without_label_omits_key_and_defaults_empty(tmp_path):
    store = _store(tmp_path)
    project = store.add_project("alpha", (1, 2, 3))
    assert project.label == ""
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert "label" not in document["projects"][0]




def test_project_slot_outranks_recency_within_undated_band(tmp_path):
    store = _store(tmp_path)
    # Projects created in slot order: alpha=slot1, bravo=slot2, charlie=slot3.
    alpha = store.add_project("alpha", (1, 1, 1))
    bravo = store.add_project("bravo", (2, 2, 2))
    charlie = store.add_project("charlie", (3, 3, 3))

    # Add notes in an order whose recency sort would NEVER match slot order:
    # newest-first by creation would give charlie, bravo, alpha, untagged, but
    # the project-slot grouping must win over recency.
    store.add("tagged alpha")
    store.add("tagged charlie")
    store.add("tagged bravo")
    store.add("untagged")

    def index_of(text):
        return [entry.text for entry in store.read_entries_sorted()].index(text)

    store.set_project_at(index_of("tagged alpha"), alpha.id)
    store.set_project_at(index_of("tagged bravo"), bravo.id)
    store.set_project_at(index_of("tagged charlie"), charlie.id)

    # Project quick-assign slot orders the band; untagged notes sort after every
    # tagged one, regardless of when each note was created.
    assert [entry.text for entry in store.read_entries_sorted()] == [
        "tagged alpha",
        "tagged bravo",
        "tagged charlie",
        "untagged",
    ]




def test_project_completion_counts_done_and_todo_under_project(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    done = NotesStore(path=tmp_path / "notes.json", collection="done_notes", max_entries=200)
    alpha = store.add_project("alpha", (10, 20, 30))
    beta = store.add_project("beta", (40, 50, 60))
    # Two todo + one done under alpha, one todo + two done under beta.
    store.add("a-todo-1", project=alpha.id)
    store.add("a-todo-2", project=alpha.id)
    done.add("a-done", project=alpha.id)
    store.add("b-todo", project=beta.id)
    done.add("b-done-1", project=beta.id)
    done.add("b-done-2", project=beta.id)
    # An untagged note must not count toward any project.
    store.add("untagged")

    completion = store.project_completion()
    assert completion[alpha.id] == ProjectCompletion(
        project_id=alpha.id, name="alpha", color=(10, 20, 30),
        done=1, total=3,
    )
    assert completion[beta.id].done == 2
    assert completion[beta.id].total == 3
    # Percentages round to whole numbers.
    assert completion[alpha.id].percent == 33
    assert completion[beta.id].percent == 67




def test_project_completion_reports_zero_for_empty_project(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    gamma = store.add_project("gamma", (1, 2, 3))
    completion = store.project_completion()
    assert completion[gamma.id].done == 0
    assert completion[gamma.id].total == 0
    assert completion[gamma.id].percent == 0
    assert completion[gamma.id].remaining == 0




def test_project_completion_rounds_half_to_even_and_clamps_remaining():
    """Verify Python rounding and nonnegative remaining-count compatibility.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    down = ProjectCompletion("p", "project", (0, 0, 0), done=1, total=8)
    up = ProjectCompletion("p", "project", (0, 0, 0), done=3, total=8)
    over = ProjectCompletion("p", "project", (0, 0, 0), done=2, total=1)
    assert down.percent == 12
    assert up.percent == 38
    assert over.remaining == 0
    print(None)



def test_project_completion_preserves_python_true_division_rounding():
    """Verify exact integer multiplication precedes correctly rounded division.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    done = 46116860184268890
    total = 9223372036853777900
    completion = ProjectCompletion(
        "p", "project", (0, 0, 0), done=done, total=total
    )
    expected = round(100 * done / total)
    assert expected == 0
    assert completion.percent == expected
    assert completion.remaining == total - done
    print(None)



def test_project_completion_accepts_arbitrary_precision_python_integers():
    """Verify zero, signed, rounded, over-complete, and huge integer boundaries.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    cases = (
        (0, 0),
        (1, 8),
        (3, 8),
        (2, 1),
        (-1, 3),
        (1, -3),
        (-1, -3),
        ((1 << 63) - 1, 1),
        (1 << 63, 1),
        (10**100, 10**100),
        (-(1 << 63) - 1, 3),
    )
    for done, total in cases:
        completion = ProjectCompletion(
            "p", "project", (0, 0, 0), done=done, total=total
        )
        expected = (
            max(total - done, 0),
            0 if total == 0 else round(100 * done / total),
        )
        actual = (completion.remaining, completion.percent)
        assert actual == expected, (done, total, expected, actual)
    print(None)



def test_project_completion_overflow_does_not_change_remaining():
    """Verify percent overflow is independent of the remaining property.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    completion = ProjectCompletion(
        "p", "project", (0, 0, 0), done=10**400, total=1
    )
    assert completion.remaining == 0
    with pytest.raises(
        OverflowError, match="integer division result too large for a float"
    ):
        completion.percent
    print(None)




def test_project_completion_counts_in_progress_under_project(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    done = NotesStore(path=tmp_path / "notes.json", collection="done_notes", max_entries=200)
    alpha = store.add_project("alpha", (10, 20, 30))
    # One todo + one in-progress + one done under alpha.
    store.add("a-todo", project=alpha.id)
    done.add("a-done", project=alpha.id)
    # A task already promoted into in progress is still open work.
    in_progress = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    in_progress.add("a-in-progress", project=alpha.id)

    completion = store.project_completion()
    # The promoted task must still count as pending, not vanish from the total.
    assert completion[alpha.id] == ProjectCompletion(
        project_id=alpha.id, name="alpha", color=(10, 20, 30),
        done=1, total=3,
    )
    assert completion[alpha.id].percent == 33
    assert completion[alpha.id].remaining == 2




def test_project_completion_full_project_is_one_hundred_percent(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    done = NotesStore(path=tmp_path / "notes.json", collection="done_notes", max_entries=200)
    alpha = store.add_project("alpha", (10, 20, 30))
    done.add("a-done", project=alpha.id)
    completion = store.project_completion()
    assert completion[alpha.id].done == 1
    assert completion[alpha.id].total == 1
    assert completion[alpha.id].percent == 100
    assert completion[alpha.id].remaining == 0




def test_project_completion_counts_blocked_under_project(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    done = NotesStore(path=tmp_path / "notes.json", collection="done_notes", max_entries=200)
    blocked = NotesStore(path=tmp_path / "notes.json", collection="blocked_notes")
    alpha = store.add_project("alpha", (10, 20, 30))
    store.add("a-todo", project=alpha.id)
    done.add("a-done", project=alpha.id)
    blocked.add("a-blocked", project=alpha.id)

    completion = store.project_completion()
    assert completion[alpha.id] == ProjectCompletion(
        project_id=alpha.id, name="alpha", color=(10, 20, 30),
        done=1, total=3,
    )
    assert completion[alpha.id].percent == 33
    assert completion[alpha.id].remaining == 2




def test_project_completion_invariant_across_blocked_toggle(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    done = NotesStore(path=tmp_path / "notes.json", collection="done_notes", max_entries=200)
    blocked = NotesStore(path=tmp_path / "notes.json", collection="blocked_notes")
    alpha = store.add_project("alpha", (10, 20, 30))
    store.add("a-todo", project=alpha.id)
    done.add("a-done", project=alpha.id)

    before = store.project_completion()[alpha.id]
    store.move_at_to(0, "blocked_notes")
    after_block = store.project_completion()[alpha.id]
    blocked.move_at_to(0, "current_notes")
    after_unblock = store.project_completion()[alpha.id]

    assert after_block == before
    assert after_unblock == before
    assert before.done == 1
    assert before.total == 2
    assert before.percent == 50




def test_project_vibe_flag_toggles_and_persists(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    project = store.add_project("skin", (10, 20, 30))
    assert project is not None
    assert project.vibe is False

    updated = store.set_project_vibe(project.id, True)
    assert updated is not None
    assert updated.vibe is True
    reloaded = store.read_projects()[0]
    assert reloaded.vibe is True
    # The flag is serialized as the additive "vibe" key, not a hardcoded default.
    raw = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert raw["projects"][0].get("vibe") is True

    cleared = store.set_project_vibe(project.id, False)
    assert cleared is not None
    assert cleared.vibe is False
    assert store.read_projects()[0].vibe is False
    reloaded_raw = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert "vibe" not in reloaded_raw["projects"][0]




def test_project_vibe_is_preserved_by_sibling_field_writes(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    project = store.add_project("skin", (10, 20, 30))
    store.set_project_vibe(project.id, True)

    # Renaming / recoloring / tagging a repo must keep the vibe flag intact.
    store.update_project(project.id, name="Skin", color=(1, 2, 3))
    store.set_project_path(project.id, str(tmp_path / "repo"))
    store.set_project_hidden(project.id, True)
    store.set_project_workspace(project.id, 3)

    reloaded = store.read_projects()[0]
    assert reloaded.vibe is True
    assert reloaded.name == "Skin"
    assert reloaded.path == str(tmp_path / "repo")
    assert reloaded.hidden is True
    assert reloaded.workspace == 3




def test_project_vibe_is_additive_for_legacy_documents(tmp_path):
    # A document produced by an older checkout (no vibe key on any project)
    # must load without error and default the flag to False for forward
    # compatibility. We build a valid document by writing a project through the
    # store (which never sets vibe) and confirming read-back yields False.
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.ensure_exists()
    legacy = store.add_project("legacy", (1, 2, 3))
    assert legacy is not None
    assert legacy.vibe is False

    # The on-disk record has no "vibe" key (additive flag), so a sibling
    # worktree that does not know the flag still loads it cleanly as False.
    raw = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert "vibe" not in raw["projects"][0]
    reread = store.read_projects()[0]
    assert reread.vibe is False
