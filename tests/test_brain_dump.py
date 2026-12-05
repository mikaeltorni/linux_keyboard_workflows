"""Tests for the Alt+Left brain dump capture and its Qwen Flash tagging pass.

The invariant these tests defend is AGENTS.md "Notes Data Is Sacred": every
typed line is stored before the network is touched, and the background pass may
only *add* a project tag to an already-stored note, never rewrite or drop it.
"""

import pytest

from src.notes.brain_dump import (
    BrainDumpAssignment,
    BrainDumpProgress,
    BrainDumpResult,
)

from src.notes.job_queue import KIND_BRAIN_DUMP

from tests.test_notes_mode import _controller


class _StubBrainDumpService:
    """Return a queued result (or raise) instead of calling OpenRouter."""

    def __init__(self, result=None, error=None):
        self._result = result
        self._error = error
        self.calls = []

    def assign(self, *, notes, projects, progress_callback=None):
        self.calls.append((tuple(notes), dict(projects)))
        if progress_callback is not None:
            progress_callback(BrainDumpProgress(50, "Tagging…"))
        if self._error is not None:
            raise self._error
        return self._result


def _brain_dump_controller(tmp_path, service, *, projects=()):
    """Build a controller whose brain dump worker runs inline on this thread."""
    controller, overlay, store = _controller(
        tmp_path,
        brain_dump_service=service,
        brain_dump_thread_runner=lambda target: target(),
    )
    created = [store.add_project(name, (10, 20, 30)) for name in projects]
    return controller, overlay, store, created


def _texts(store):
    """Stored note texts exactly as the notes list renders them."""
    return [entry.text for entry in store.read_entries_sorted()]


def _project_of(store, text):
    for entry in store.read_entries_sorted():
        if entry.text == text:
            return entry.project
    raise AssertionError(f"note {text!r} not found")


def test_brain_dump_stores_each_line_as_its_own_note(tmp_path):
    """Each typed line becomes an independent note, not one blob."""
    service = _StubBrainDumpService(BrainDumpResult("ready"))
    controller, _, store, _ = _brain_dump_controller(tmp_path, service)

    controller._save_brain_dump("first thing\nsecond thing\nthird thing")

    assert _texts(store) == ["first thing", "second thing", "third thing"]


def test_brain_dump_reads_back_in_the_order_it_was_typed(tmp_path):
    """A dumped list must not arrive upside down in the notes view.

    Notes are stored bottom-up precisely so the newest-first sort renders them
    top-to-bottom as typed; if that insertion order is ever "simplified" back
    to a forward loop this test catches the reversal.
    """
    service = _StubBrainDumpService(BrainDumpResult("ready"))
    controller, _, store, _ = _brain_dump_controller(tmp_path, service)

    controller._save_brain_dump("one\ntwo\nthree\nfour")

    assert _texts(store) == ["one", "two", "three", "four"]


def test_brain_dump_skips_blank_lines(tmp_path):
    """Blank and whitespace-only lines never become empty notes."""
    service = _StubBrainDumpService(BrainDumpResult("ready"))
    controller, _, store, _ = _brain_dump_controller(tmp_path, service)

    controller._save_brain_dump("alpha\n\n   \nbeta\n")

    assert _texts(store) == ["alpha", "beta"]


def test_brain_dump_stores_notes_even_when_tagging_raises(tmp_path):
    """Notes Data Is Sacred: a worker crash must not cost the typed lines."""
    service = _StubBrainDumpService(error=RuntimeError("openrouter down"))
    controller, _, store, _ = _brain_dump_controller(tmp_path, service)

    controller._save_brain_dump("keep me\nand me")
    controller.drain_brain_dump_progress()

    assert _texts(store) == ["keep me", "and me"]
    assert all(entry.project is None for entry in store.read_entries_sorted())
    assert controller._brain_dump_running is False


def test_brain_dump_applies_assignments_on_drain(tmp_path):
    """A ready result tags the stored notes by their stable ids."""
    service = _StubBrainDumpService(None)
    controller, _, store, projects = _brain_dump_controller(
        tmp_path, service, projects=("alpha", "beta")
    )
    alpha, beta = projects[0].id, projects[1].id

    def assign(*, notes, projects, progress_callback=None):
        service.calls.append((tuple(notes), dict(projects)))
        return BrainDumpResult(
            "ready",
            assignments=(
                BrainDumpAssignment(notes[0].id, alpha),
                BrainDumpAssignment(notes[1].id, beta),
            ),
        )

    service.assign = assign

    controller._save_brain_dump("ship the parser\nfix the overlay")
    controller.drain_brain_dump_progress()

    assert _project_of(store, "ship the parser") == alpha
    assert _project_of(store, "fix the overlay") == beta


def test_brain_dump_leaves_note_untagged_for_null_project(tmp_path):
    """A null project_id means "unsure" and must leave the note untagged."""
    service = _StubBrainDumpService(None)
    controller, _, store, projects = _brain_dump_controller(
        tmp_path, service, projects=("alpha",)
    )
    alpha = projects[0].id

    def assign(*, notes, projects, progress_callback=None):
        return BrainDumpResult(
            "ready",
            assignments=(
                BrainDumpAssignment(notes[0].id, alpha),
                BrainDumpAssignment(notes[1].id, None),
            ),
        )

    service.assign = assign

    controller._save_brain_dump("belongs to alpha\nunclear one")
    controller.drain_brain_dump_progress()

    assert _project_of(store, "belongs to alpha") == alpha
    assert _project_of(store, "unclear one") is None


def test_brain_dump_tagging_preserves_text_edited_during_the_pass(tmp_path):
    """Tagging by stable id must not resurrect the pre-edit note text."""
    service = _StubBrainDumpService(None)
    controller, _, store, projects = _brain_dump_controller(
        tmp_path, service, projects=("alpha",)
    )
    alpha = projects[0].id
    captured = {}

    def assign(*, notes, projects, progress_callback=None):
        captured["ids"] = [note.id for note in notes]
        return BrainDumpResult(
            "ready",
            assignments=(BrainDumpAssignment(notes[0].id, alpha),),
        )

    service.assign = assign
    controller._save_brain_dump("origional typo")
    # The user fixes the typo while the background pass is still in flight.
    store.update_text_by_id(captured["ids"][0], "original typo fixed")

    controller.drain_brain_dump_progress()

    assert _project_of(store, "original typo fixed") == alpha


def test_brain_dump_ignores_second_start_while_running(tmp_path):
    """One pass at a time: a concurrent start must not clobber the in-flight ids."""
    service = _StubBrainDumpService(BrainDumpResult("ready"))
    controller, _, store, _ = _brain_dump_controller(tmp_path, service)

    controller._brain_dump_running = True
    controller._save_brain_dump("still stored anyway")

    # The line is stored regardless; only the tagging pass is skipped.
    assert _texts(store) == ["still stored anyway"]
    assert service.calls == []


def test_brain_dump_empty_buffer_stores_nothing(tmp_path):
    """An empty capture is a no-op rather than a blank note plus an LLM call."""
    service = _StubBrainDumpService(BrainDumpResult("ready"))
    controller, _, store, _ = _brain_dump_controller(tmp_path, service)

    controller._save_brain_dump("   \n\n  ")

    assert _texts(store) == []
    assert service.calls == []


class _FakeCoordinator:
    """Minimal stand-in for the job panel coordinator (no GTK panel)."""

    def __init__(self):
        self.jobs: list[dict] = []
        self.progress: list[tuple[str, int, str]] = []

    def enqueue(self, *, kind, label, work):
        """Record one queued job so the test can run it deliberately."""
        self.jobs.append({"kind": kind, "label": label, "work": work})

    def run_all(self) -> None:
        """Execute every recorded job in enqueue order."""
        for job in self.jobs:

            def progress(percent, message="", _label=job["label"]):
                self.progress.append((_label, percent, message))

            job["work"](progress)


def test_brain_dump_enqueues_a_queue_job_instead_of_a_bare_thread(tmp_path):
    """With the panel wired, tagging shows up as a queued Brain dump job."""
    service = _StubBrainDumpService(BrainDumpResult("ready"))
    coordinator = _FakeCoordinator()
    controller, _, store, _ = _brain_dump_controller(tmp_path, service)
    controller.job_coordinator = coordinator

    controller._save_brain_dump("one\ntwo")

    assert [job["kind"] for job in coordinator.jobs] == [KIND_BRAIN_DUMP]
    assert coordinator.jobs[0]["label"] == "2 notes"
    # Nothing ran yet: the queue owns the scheduling now.
    assert service.calls == []


def test_brain_dump_queue_job_reports_progress_and_applies_tags(tmp_path):
    """Running the queued job still tags notes through the drain step."""
    coordinator = _FakeCoordinator()
    alpha_holder = {}

    class _Service:
        calls: list = []

        def assign(self, *, notes, projects, progress_callback=None):
            self.calls.append(tuple(notes))
            if progress_callback is not None:
                progress_callback(BrainDumpProgress(50, "Tagging…"))
            return BrainDumpResult(
                "ready",
                assignments=(
                    BrainDumpAssignment(notes[0].id, alpha_holder["id"]),
                ),
            )

    service = _Service()
    controller, _, store, created = _brain_dump_controller(
        tmp_path, service, projects=("Alpha",)
    )
    alpha_holder["id"] = created[0].id
    controller.job_coordinator = coordinator

    controller._save_brain_dump("tag me")
    coordinator.run_all()
    controller.drain_brain_dump_progress()

    assert _project_of(store, "tag me") == alpha_holder["id"]
    assert (50, "Tagging…") in [
        (percent, message) for _label, percent, message in coordinator.progress
    ]


def test_brain_dump_queue_job_raises_so_the_queue_marks_it_failed(tmp_path):
    """A failed tagging pass must surface as a failed job, not a silent done."""
    service = _StubBrainDumpService(error=RuntimeError("openrouter down"))
    coordinator = _FakeCoordinator()
    controller, _, store, _ = _brain_dump_controller(tmp_path, service)
    controller.job_coordinator = coordinator

    controller._save_brain_dump("still stored")

    with pytest.raises(RuntimeError):
        coordinator.run_all()

    # The note itself is never lost, and the controller unlocks for a retry.
    assert _texts(store) == ["still stored"]
    controller.drain_brain_dump_progress()
    assert controller._brain_dump_running is False
