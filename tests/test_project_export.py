"""Tests for project notes clipboard export and LLM compression."""

from __future__ import annotations

from src.notes.project_export import (
    COMPRESS_SYSTEM_PROMPT,
    EXPORT_COMPRESS_MAX_TOKENS,
    EXPORT_COMPRESS_TEMPERATURE,
    EXPORT_EMPTY_BODY,
    ProjectExportCompressResult,
    ProjectExportCompressService,
    collect_project_entries,
    count_project_notes,
    count_project_notes_by_status,
    format_project_export,
)
from src.notes.notes_store import NotesStore
from src.openrouter_client import DEFAULT_MODEL, STATUS_OK, TextResult


class _RecordingClient:
    """Text-generation stub recording model input and returning fixed Markdown."""

    def __init__(self, text: str = "# Features\n\n- Built export compression\n"):
        self.text = text
        self.calls: list[dict[str, object]] = []

    def generate_text(self, **kwargs) -> TextResult:
        self.calls.append(kwargs)
        return TextResult(STATUS_OK, self.text, "")


def _stores(tmp_path, *, with_history: bool = False):
    path = tmp_path / "session-notes.json"
    stores = {
        "Todo": NotesStore(path=path, collection="current_notes"),
        "In progress": NotesStore(path=path, collection="in_progress_notes"),
        "Scheduled": NotesStore(path=path, collection="scheduled_notes"),
        "Blocked": NotesStore(path=path, collection="blocked_notes"),
        "Done": NotesStore(path=path, collection="done_notes"),
    }
    if with_history:
        stores["History"] = NotesStore(path=path, collection="used_notes")
    return stores


def test_export_groups_notes_by_status_with_counts(tmp_path):
    stores = _stores(tmp_path)
    project = stores["Todo"].add_project("Rocket", (10, 20, 30))
    other = stores["Todo"].add_project("Other", (1, 2, 3))
    stores["Todo"].add("design the fins", project=project.id, priority="high")
    stores["In progress"].add("wire the igniter", project=project.id)
    stores["Done"].add("pick a fuel", project=project.id)
    stores["Todo"].add("unrelated task", project=other.id)

    document = format_project_export(project, stores)

    assert document.startswith("# Project notes: Rocket")
    assert "“Rocket”" in document
    assert "## Todo (1)" in document
    assert "## In progress (1)" in document
    assert "## Done (1)" in document
    assert "design the fins" in document
    assert "priority: high" in document
    # A note tagged with a different project must never leak into the export.
    assert "unrelated task" not in document
    assert "_Total: 3 notes across 3 lists._" in document


def test_export_empty_project_has_valid_document(tmp_path):
    stores = _stores(tmp_path)
    project = stores["Todo"].add_project("Empty", (5, 5, 5))

    document = format_project_export(project, stores)

    assert document.startswith("# Project notes: Empty")
    assert EXPORT_EMPTY_BODY in document
    assert "## " not in document


def test_export_singular_wording(tmp_path):
    stores = _stores(tmp_path)
    project = stores["Todo"].add_project("Solo", (9, 9, 9))
    stores["Todo"].add("only task", project=project.id)

    document = format_project_export(project, stores)

    assert "_Total: 1 note across 1 list._" in document


def test_multiline_note_continuation_is_indented(tmp_path):
    stores = _stores(tmp_path)
    project = stores["Todo"].add_project("Multi", (7, 7, 7))
    stores["Todo"].add("line one\nline two", project=project.id, multiline=True)

    document = format_project_export(project, stores)

    assert "1. line one\n   line two" in document


def test_collect_skips_none_stores_and_empty_sections(tmp_path):
    stores = _stores(tmp_path)
    project = stores["Todo"].add_project("Mixed", (2, 4, 6))
    stores["Todo"].add("a", project=project.id)
    stores["Done"].add("b", project=project.id)
    passed = {"Todo": stores["Todo"], "Missing": None, "Done": stores["Done"]}

    sections = collect_project_entries(project.id, passed)

    assert [label for label, _ in sections] == ["Todo", "Done"]
    assert count_project_notes(project.id, passed) == 2


def test_count_by_status_returns_ordered_nonempty_labels(tmp_path):
    stores = _stores(tmp_path)
    project = stores["Todo"].add_project("Rocket", (10, 20, 30))
    other = stores["Todo"].add_project("Other", (1, 2, 3))
    stores["Todo"].add("fins", project=project.id)
    stores["Todo"].add("nose cone", project=project.id)
    stores["In progress"].add("igniter", project=project.id)
    stores["Done"].add("fuel", project=project.id)
    stores["Blocked"].add("someone else's task", project=other.id)

    counts = count_project_notes_by_status(project.id, stores)

    # Store order preserved, statuses without tagged notes omitted entirely.
    assert counts == [("Todo", 2), ("In progress", 1), ("Done", 1)]
    # The breakdown must always add up to the headline total.
    assert sum(count for _, count in counts) == count_project_notes(project.id, stores)


def test_count_by_status_empty_project(tmp_path):
    stores = _stores(tmp_path)
    project = stores["Todo"].add_project("Empty", (4, 5, 6))

    assert count_project_notes_by_status(project.id, stores) == []


def test_raw_full_history_export_includes_history_section(tmp_path):
    """Ctrl+I raw path must include used/history notes, not only active+done."""
    stores = _stores(tmp_path, with_history=True)
    project = stores["Todo"].add_project("Rocket", (10, 20, 30))
    other = stores["Todo"].add_project("Other", (1, 2, 3))
    stores["Todo"].add("design the fins", project=project.id)
    stores["Done"].add("pick a fuel", project=project.id)
    stores["History"].add("pasted launch checklist", project=project.id)
    stores["History"].add("other project history", project=other.id)

    document = format_project_export(project, stores)

    assert "## History (1)" in document
    assert "pasted launch checklist" in document
    assert "design the fins" in document
    assert "pick a fuel" in document
    assert "other project history" not in document
    assert "_Total: 3 notes across 3 lists._" in document


def test_compress_service_uses_qwen_flash_and_comprehensive_features_prompt(tmp_path):
    """Plain I compression path builds a features prompt from real project notes."""
    stores = _stores(tmp_path)
    project = stores["Todo"].add_project("Phrase Automation", (10, 20, 30))
    other = stores["Todo"].add_project("Other", (1, 2, 3))
    stores["Todo"].add("add LLM project export compression", project=project.id)
    stores["In progress"].add("wire Ctrl+I raw history export", project=project.id)
    stores["Done"].add("ship notes project export Markdown", project=project.id)
    stores["Done"].add("implement project system prompt P hotkey", project=project.id)
    stores["Todo"].add("must not leak into compression", project=other.id)
    client = _RecordingClient(
        "# Key features completed\n\n"
        "- Project notes Markdown export\n"
        "- Project system prompt hotkey\n"
        "- Export compression and raw history chords\n"
    )
    service = ProjectExportCompressService(client=client)
    progress: list[object] = []

    result = service.compress(project, stores, progress_callback=progress.append)

    assert isinstance(result, ProjectExportCompressResult)
    assert result.status == STATUS_OK
    assert result.note_count == 4
    assert result.status_counts == [
        ("Todo", 1),
        ("In progress", 1),
        ("Done", 2),
    ]
    assert "Key features completed" in result.document
    assert "Project notes Markdown export" in result.document
    assert len(client.calls) == 1
    call = client.calls[0]
    assert call["system_prompt"] == COMPRESS_SYSTEM_PROMPT
    assert call["max_tokens"] == EXPORT_COMPRESS_MAX_TOKENS
    assert call["temperature"] == EXPORT_COMPRESS_TEMPERATURE
    assert call["model"] == DEFAULT_MODEL
    assert call["event"] == "project_export_compress"
    user_prompt = str(call["user_prompt"])
    assert "Phrase Automation" in user_prompt
    assert "add LLM project export compression" in user_prompt
    assert "wire Ctrl+I raw history export" in user_prompt
    assert "ship notes project export Markdown" in user_prompt
    assert "implement project system prompt P hotkey" in user_prompt
    assert "must not leak into compression" not in user_prompt
    # Contract: model must be steered to comprehensive completed-work features,
    # grounded only in supplied notes (no invention).
    assert "comprehensive" in COMPRESS_SYSTEM_PROMPT.lower()
    assert "key feature" in COMPRESS_SYSTEM_PROMPT.lower()
    assert "never invent" in COMPRESS_SYSTEM_PROMPT.lower()
    assert "done" in COMPRESS_SYSTEM_PROMPT.lower() or "completed" in COMPRESS_SYSTEM_PROMPT.lower()
    assert progress[-1].percent == 100


def test_compress_service_empty_project_skips_model_and_returns_safe_document(tmp_path):
    stores = _stores(tmp_path)
    project = stores["Todo"].add_project("Empty", (5, 5, 5))
    client = _RecordingClient()
    service = ProjectExportCompressService(client=client)

    result = service.compress(project, stores)

    assert result.status == STATUS_OK
    assert result.note_count == 0
    assert result.document.startswith("# Project features: Empty")
    assert EXPORT_EMPTY_BODY in result.document or "no notes" in result.document.lower()
    assert client.calls == []


def test_compress_service_propagates_model_failure(tmp_path):
    stores = _stores(tmp_path)
    project = stores["Todo"].add_project("Rocket", (10, 20, 30))
    stores["Done"].add("pick a fuel", project=project.id)

    class _FailingClient:
        def generate_text(self, **kwargs):
            return TextResult("no_key", "", "no OPENROUTER_API_KEY")

    service = ProjectExportCompressService(client=_FailingClient())
    result = service.compress(project, stores)

    assert result.status == "no_key"
    assert result.document == ""
    assert "OPENROUTER_API_KEY" in result.detail


def test_compress_service_strips_fenced_markdown_and_think_blocks(tmp_path):
    stores = _stores(tmp_path)
    project = stores["Todo"].add_project("Rocket", (10, 20, 30))
    stores["Done"].add("pick a fuel", project=project.id)
    client = _RecordingClient(
        "<think>internal</think>\n```markdown\n# Features\n\n- Fuel selection\n```\n"
    )
    service = ProjectExportCompressService(client=client)

    result = service.compress(project, stores)

    assert result.status == STATUS_OK
    assert result.document.startswith("# Features")
    assert "Fuel selection" in result.document
    assert "```" not in result.document
    assert "<think>" not in result.document
