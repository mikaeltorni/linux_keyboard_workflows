//! Coordinate linked session export and outside-harness todo handoffs.
use super::*;

/// Export linked context or use plain goal copy for unstarted notes.
/// Parameters: c - controller; pending - confirmed snapshot; build - transfer builder; invoke - transfer callback.
/// Returns: None.
#[pyfunction]
pub(super) fn export_prompt(c: &Obj, pending: &Obj, build: &Obj, invoke: &Obj) -> PyResult<()> {
    trace!("c=<notes> pending=<private> build=<builder> invoke=<transfer>");
    let id = pending.call_method1("get", ("note_id", ""))?;
    let provider = c.getattr("_agent_session_provider")?;
    let session = if !provider.is_none() && id.is_truthy()? {
        provider.call1((id,))?
    } else {
        c.py().None().into_bound(c.py())
    };
    let linked = session.is_truthy()?;
    if !linked
        && !pending
            .call_method1("get", ("section",))?
            .eq("in_progress")?
    {
        c.call_method1("_copy_selected_worker", (pending.get_item("text")?,))?;
    } else {
        let mut success = false;
        if linked {
            let args = PyDict::new(c.py());
            args.set_item("worktree", "")?;
            args.set_item("source_session", session)?;
            args.set_item("copy_only", true)?;
            args.set_item("harness", pending.call_method1("get", ("harness",))?)?;
            args.set_item("note_text", pending.call_method1("get", ("note_text", ""))?)?;
            let argv = build.call((), Some(&args))?;
            success = invoke.call1((argv,))?.getattr("ok")?.is_truthy()?;
        }
        event!(c,"notes_mode.py__copy_handoff_result","success"=>success,"linked"=>linked);
        if !success && !c.getattr("copy_notifier")?.is_none() {
            c.getattr("copy_notifier")?.call_method(
                "show_copy",
                ("Handoff prompt unavailable",),
                Some(&[("success", false)].into_py_dict(c.py())?),
            )?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Look up the current sorted position of a stable identity.
/// Parameters: store - note collection; id - private identity.
/// Returns: current index or None.
#[pyfunction]
pub(super) fn clipboard_index(store: &Obj, id: &Obj) -> PyResult<Option<usize>> {
    trace!("store=<store> id=<private>");
    let result = find(&store.call_method0("read_entries_sorted")?, id)?.map(|(index, _)| index);
    trace!("result={result:?}");
    Ok(result)
}

/// Mark a live note and resolve its position again before moving it.
/// Parameters: c - controller; row - selected entry.
/// Returns: moved or marked.
fn mark(c: &Obj, row: &Obj) -> PyResult<&'static str> {
    trace!("c=<notes> row=<note>");
    let id = row.getattr("id")?;
    let source = c.call_method1("_store_for_note_id", (&id,))?;
    let mut outcome = "marked";
    if !source.is_none() {
        if let Some(index) = clipboard_index(&source, &id)? {
            if !c
                .call_method1("_effective_cannot_one_agent", (row,))?
                .is_truthy()?
            {
                source.call_method1("toggle_cannot_one_agent_at", (index,))?;
            }
            if !source.getattr("collection")?.eq("current_notes")? {
                if let Some(current) = clipboard_index(&source, &id)? {
                    source.call_method1("move_at_to", (current, "current_notes"))?;
                    outcome = "moved";
                }
            }
            if c.getattr("list_kind")?.eq("daily")? {
                let count = load_collection(c, &c.getattr("store")?, "daily")?;
                c.setattr("cursor", cursor(c, &c.getattr("notes")?)?.unwrap_or(0))?;
                c.setattr("revealed", count)?;
            } else {
                c.call_method1("_reload_active_selection", (id,))?;
            }
            paint(c, "view")?;
        }
    }
    trace!("result={outcome}");
    Ok(outcome)
}

/// Add an archived copy or mark the corresponding live entry.
/// Parameters: c - controller; row - active entry or None; text - note body; history - archive view.
/// Returns: handoff outcome.
#[pyfunction]
pub(super) fn queue_handoff(
    c: &Obj,
    row: &Obj,
    text: &Obj,
    history: bool,
) -> PyResult<&'static str> {
    trace!("c=<notes> row=<private> text=<private> history={history}");
    let outcome = if row.is_none() {
        let args =
            [("cannot_one_agent", true), ("detect_duplicates", false)].into_py_dict(c.py())?;
        c.getattr("store")?
            .call_method("add", (text,), Some(&args))?;
        c.call_method(
            "_refresh_after_mutation",
            (),
            Some(&[("is_history", history)].into_py_dict(c.py())?),
        )?;
        "added"
    } else {
        mark(c, row)?
    };
    trace!("result={outcome}");
    Ok(outcome)
}

/// Capture a handoff, queue its note and delegate clipboard I/O to a worker.
/// Parameters: c - controller; history - archive view; enqueue - clipboard worker adapter.
/// Returns: None.
#[pyfunction]
pub(super) fn copy_handoff(c: &Obj, history: bool, enqueue: &Obj) -> PyResult<()> {
    trace!("c=<notes> history={history} enqueue=<runner>");
    let notes = c.getattr("notes")?;
    if let Some(index) = cursor(c, &notes)? {
        let mut row = c.py().None().into_bound(c.py());
        if !history {
            let kind = c.getattr("list_kind")?;
            if kind.eq("daily")? {
                let entries = c.getattr("entries")?;
                if index < entries.len()? as isize {
                    row = entries.get_item(index)?;
                }
            } else if kind.eq("active")? {
                row = c.call_method1("_entry_at_unified_index", (index,))?;
            }
        }
        let (text, id) = if row.is_none() {
            (notes.get_item(index)?, c.py().None().into_bound(c.py()))
        } else {
            (row.getattr("text")?, row.getattr("id")?)
        };
        let args = [("is_history", history)].into_py_dict(c.py())?;
        let outcome = c.call_method("_queue_handoff_note", (row, &text), Some(&args))?;
        if !c.getattr("clipboard_manager")?.is_none() {
            enqueue.call1((&text,))?;
        }
        event!(c,"notes_mode.py__copy_selected_to_todo","index"=>index,"is_history"=>history,"outcome"=>&outcome,"note_id"=>id);
        c.call_method1("_flash_todo_handoff_popup", (text, outcome))?;
    }
    trace!("result=()");
    Ok(())
}

/// Render transient handoff feedback in the popup or inline fallback.
/// Parameters: c - controller; text - copied content; outcome - handoff result; marker - outside-agent indicator; color - popup color.
/// Returns: whether a timer should dismiss the popup.
#[pyfunction]
pub(super) fn flash_handoff(
    c: &Obj,
    text: &Obj,
    outcome: &str,
    marker: &str,
    color: &Obj,
) -> PyResult<bool> {
    trace!("c=<notes> text=<private> outcome={outcome} marker={marker} color={color:?}");
    let what = match outcome {
        "added" => "queued a copy in todo",
        "moved" => "moved to todo",
        "marked" => "kept in todo",
        _ => "queued in todo",
    };
    let body = format!(
        "📋 copied → {what} {marker} never auto-started\n{}",
        preview(text, true)?
    );
    let popup = !c.getattr("confirm_overlay")?.is_none();
    if popup {
        c.call_method0("_cancel_todo_handoff_timer")?;
        c.call_method(
            "_show_confirmation_popup",
            (body,),
            Some(&[("color", color)].into_py_dict(c.py())?),
        )?;
    } else if c.getattr("active")?.is_truthy()? {
        c.getattr("overlay")?.call_method1(
            "update",
            (format!("{body}\n{}", c.call_method0("_render_view")?),),
        )?;
    }
    trace!("result={popup}");
    Ok(popup)
}
