"""Dispatch a stored task through the same launch path as the Notes menu."""

from dataclasses import replace
from pathlib import Path

from ..debug_logger import DebugLogger
from ..hotkey.model_catalog import effort_rows_for, model_option_for
from ..hotkey.notes_mode import NotesModeController
from .backup import create_notes_backup
from .codex_accounts import registered_codex_instances
from .notes_store import NoteEntry, NotesStore
from .tool_cli import _tool_store


def require_launch_note(store: NotesStore, note_id: str) -> tuple[NotesStore, NoteEntry]:
    """Find one active todo or in-progress task without changing the document.

    Parameters: store - resolved shared store; note_id - stable task identifier.
    Returns: the owning collection store and its task.
    """
    print(f"store={store}, note_id={note_id}")
    for collection in ("current_notes", "in_progress_notes"):
        candidate = NotesStore(store.path, collection=collection, sync=store.sync)
        entry = next((row for row in candidate.read_entries_sorted() if row.id == note_id), None)
        if entry is not None:
            result = candidate, entry
            print(result)
            return result
    raise ValueError(f"unknown launchable note id: {note_id}")


def require_launch_selection(entry, projects, model, effort, codex_instance):
    """Validate project, model, reasoning and an explicit account before launch.

    Parameters: entry - selected task; projects - configured projects; model - model override;
        effort - reasoning override; codex_instance - converted account override.
    Returns: project, harness, model flag and reasoning flag.
    """
    print(f"entry={entry}, projects={projects}, model={model}, effort={effort}, codex_instance={codex_instance}")
    project = next((row for row in projects if row.id == entry.project), None)
    if project is None or not project.path or not Path(project.path).is_dir():
        raise ValueError("task needs a configured project with an existing repository path")
    if entry.cannot_one_agent:
        raise ValueError("task requires the Notes confirmation before sending to one agent")
    harness = entry.agent_harness or "ca"
    selected_model = model or entry.agent_model
    option = model_option_for(harness, selected_model)
    if selected_model and option is None:
        raise ValueError(f"unknown model for {harness}: {selected_model}")
    selected_effort = effort or entry.agent_effort
    efforts = dict(effort_rows_for(harness, selected_model))
    if selected_effort and selected_effort not in efforts:
        raise ValueError(f"unsupported reasoning for {selected_model}: {selected_effort}")
    if codex_instance is not None:
        registered = registered_codex_instances()
        if harness != "ca" or registered is None or codex_instance not in registered:
            raise ValueError(f"unknown Codex instance: {codex_instance}")
    result = project, harness, option.launch_value if option else None, efforts.get(selected_effort)
    print(result)
    return result


def require_prepared_launch(plans):
    """Accept exactly one plan produced by the shared Notes launch builder.

    Parameters: plans - captured launcher argv, directory and environment tuples.
    Returns: the single prepared launch.
    """
    print(f"plans={plans}")
    if len(plans) != 1:
        raise ValueError("task launch could not be prepared")
    result = plans[0]
    print(result)
    return result


def require_started_terminal(launched, failures):
    """Reject a failed spawn or a failure reported by the startup watchdog.

    Parameters: launched - terminal spawn result; failures - watchdog failure messages.
    Returns: None.
    """
    print(f"launched={launched}, failures={failures}")
    if launched is False or failures:
        raise ValueError(failures[0] if failures else "agent terminal failed to open")
    print(None)


def launch_note_for_agent(note_id, *, notes_file=None, model=None, effort=None, codex_instance=None, logger=None):
    """Launch an existing task in its own tracked terminal and promote a todo.

    Parameters: note_id - stable task id; notes_file - exact document override or live store;
        model - optional model override; effort - optional reasoning override;
        codex_instance - optional registered login override; logger - existing diagnostics.
    Returns: JSON-compatible launch metadata and backup path; overrides remain launch-local.
    """
    print(f"note_id={note_id}, notes_file={notes_file}, model={model}, effort={effort}, codex_instance={codex_instance}, logger={logger}")
    from ..hotkey.notes_agent_launch import _default_agent_launcher

    active_logger = logger or DebugLogger(console_output=False)
    path, store = _tool_store(notes_file=notes_file, project_dir=None, logger=active_logger)
    source, entry = require_launch_note(store, note_id)
    projects = store.read_projects()
    project, harness, model_flag, effort_flag = require_launch_selection(
        entry, projects, model, effort, codex_instance,
    )
    launch_entry = replace(entry, agent_codex_instance=codex_instance) if codex_instance is not None else entry
    progress = NotesStore(path, collection="in_progress_notes", sync=store.sync)
    plans = []
    controller = NotesModeController(
        store=store, translator=None, overlay=None, in_progress_store=progress,
        projects_root=str(Path(project.path).parent),
        agent_launcher=lambda argv, cwd, env: plans.append((argv, cwd, env)),
        logger=active_logger,
    )
    controller._projects = projects
    controller._launch_agent_now(
        harness, model_flag, effort_flag, entry.text, project.path,
        extra_env={"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": entry.id,
                   "PHRASE_AUTOMATION_NOTES_FILE": str(path)},
        entry=launch_entry,
    )
    argv, cwd, env = require_prepared_launch(plans)
    failures = []
    launched = _default_agent_launcher(
        argv, cwd, logger=active_logger, extra_env=env,
        on_launch_failed=failures.append, thread_runner=lambda target: target(),
    )
    require_started_terminal(launched, failures)
    backup = None
    with store.mutation_transaction():
        source, _latest = require_launch_note(store, note_id)
        if source.collection == "current_notes":
            backup = create_notes_backup(path)
            index = next(i for i, row in enumerate(source.read_entries_sorted()) if row.id == note_id)
            source.move_at_to(index, "in_progress_notes")
    result = {"status": "launched", "note_id": note_id, "notes_file": str(path),
              "backup_file": str(backup) if backup else None, "argv": argv,
              "project_path": cwd, "codex_instance": env.get("ACC_CODEX_INSTANCE")}
    print(result)
    return result
