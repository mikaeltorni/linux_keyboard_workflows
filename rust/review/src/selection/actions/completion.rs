//! Gate completion on review before changing any selected store.
use super::*;

/// Notify the workflow overlay of a change to an individual note.
/// Parameters: c - controller; row - private entry; done - closing instead of promoting.
/// Returns: None.
#[pyfunction]
pub(super) fn notify_workflow(c: &Obj, row: &Obj, done: bool) -> PyResult<()> {
    trace!("c=<notes> row=<note> done={done}");
    let notifier = c.getattr("workflow_notifier")?;
    if !notifier.is_none() {
        if !done {
            notifier.call_method1("show_in_progress", (row,))?;
        } else if !c.getattr("done_store")?.is_none() {
            notifier.call_method1("show_done", (row, c.getattr("store")?))?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Apply project review requirements before closing a note.
/// Parameters: c - controller; row - selected entry; policy - core library dispatcher.
/// Returns: reviewer route, blocked decision or None to continue.
#[pyfunction]
pub(super) fn completion_review<'py>(
    c: &Obj<'py>,
    row: &Obj<'py>,
    policy: &Obj,
) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> row=<note> policy=<core>");
    let py = c.py();
    let project = c.call_method(
        "_project_for_entry",
        (row,),
        Some(&[("refresh", true)].into_py_dict(py)?),
    )?;
    // The core library owns the registry snapshot shared by project discovery.
    let required = !project.is_none()
        && policy
            .call(
                ("stack_known",),
                Some(&[("text", project.getattr("path")?.str()?)].into_py_dict(py)?),
            )?
            .is_truthy()?;
    let id = row.getattr("id")?;
    if !project.is_none() && project.getattr("vibe")?.is_truthy()? && !required {
        event!(c,"notes_mode.py__completion_review_skipped_vibe","note_id"=>id,"project"=>project.getattr("name")?);
        trace!("result=None");
        return Ok(None);
    }
    let reviewer = c.getattr("review_controller")?;
    if reviewer.is_none() {
        event!(c,"notes_mode.py:completion_review_unavailable","note_id"=>id);
        if required {
            c.getattr("overlay")?.call_method1(
                "update",
                ("Review is unavailable. Reopen review before closing this stack session.",),
            )?;
            trace!("result=(false,None,None)");
            return Ok(Some(
                (false, py.None(), py.None()).into_pyobject(py)?.into_any(),
            ));
        }
        trace!("result=None");
        return Ok(None);
    }
    let name = if project.is_none() {
        "".into_pyobject(py)?.into_any()
    } else {
        project.getattr("name")?
    };
    event!(c,"notes_mode.py__completion_review_open","note_id"=>&id,"project"=>name);
    let args = [("on_close", c.getattr("_return_from_completion_review")?)].into_py_dict(py)?;
    let decision = reviewer.call_method("open_for_note", (id,), Some(&args))?;
    trace!("result=<decision>");
    Ok(Some(decision))
}

/// Restore browsing when the reviewer closes on an active controller.
/// Parameters: c - controller; color - browsing overlay color.
/// Returns: None.
#[pyfunction]
pub(super) fn review_closed(c: &Obj, color: &Obj) -> PyResult<()> {
    trace!("c=<notes> color={color:?}");
    if c.getattr("active")?.is_truthy()? {
        c.call_method0("_resume_browse_overlay")?;
        let overlay = c.getattr("overlay")?;
        overlay.call_method1("set_color", (color,))?;
        overlay.call_method(
            "show",
            ("",),
            Some(&[("centered", true)].into_py_dict(c.py())?),
        )?;
        refresh(c, false)?;
        event!(c, "notes_mode.py__completion_review_return");
    }
    trace!("result=()");
    Ok(())
}

/// Refresh lists and leave an empty view after completion.
/// Parameters: c - controller.
/// Returns: None.
fn finish(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    refresh(c, false)?;
    if !c.getattr("notes")?.is_truthy()? {
        c.call_method0("reset")?;
    }
    trace!("result=()");
    Ok(())
}

/// Review every in-progress selection before consuming the batch.
/// Parameters: c - controller; marked - selected positions.
/// Returns: pending review decision or None.
fn close_batch<'py>(c: &Obj<'py>, marked: &Obj<'py>) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> marked={marked:?}");
    let mut rows = vec![];
    let ids = PyList::empty(c.py());
    for index in marked.try_iter()? {
        let row = c.call_method1("_entry_at_unified_index", (index?,))?;
        if !row.is_none() {
            ids.append(row.getattr("id")?)?;
            rows.push(row);
        }
    }
    let store = c.getattr("in_progress_store")?;
    if !store.is_none() {
        let active = PySet::empty(c.py())?;
        for row in store.call_method0("read_entries_sorted")?.try_iter()? {
            active.add(row?.getattr("id")?)?;
        }
        for row in &rows {
            if active.contains(row.getattr("id")?)? {
                let decision = c.call_method1("_open_completion_review", (row,))?;
                if !decision.is_none() {
                    trace!("result=<decision>");
                    return Ok(Some(decision));
                }
            }
        }
    }
    event!(c,"notes_mode.py__mark_done_multi","count"=>rows.len());
    c.call_method(
        "_consume_marked",
        (ids,),
        Some(&[("keep", false)].into_py_dict(c.py())?),
    )?;
    for row in rows {
        c.call_method1("_notify_done", (row,))?;
    }
    c.call_method0("_clear_multi_select")?;
    finish(c)?;
    trace!("result=None");
    Ok(None)
}

/// Select the completion collection using the transfer policy and available stores.
/// Parameters: c - controller; row - selected entry; destination - transfer policy.
/// Returns: effective collection and corresponding store.
pub(in crate::selection) fn target<'py>(
    c: &Obj<'py>,
    row: &Obj,
    destination: &Obj,
) -> PyResult<(&'static str, Obj<'py>)> {
    trace!("c=<notes> row=<note> destination=<routing>");
    let transferred =
        row.hasattr("agent_transferred")? && row.getattr("agent_transferred")?.is_truthy()?;
    let kwargs = [("transferred", transferred)].into_py_dict(c.py())?;
    let target = destination.call((), Some(&kwargs))?;
    let result = if target.eq("done_notes")? && !c.getattr("done_store")?.is_none() {
        ("done_notes", c.getattr("done_store")?)
    } else {
        ("used_notes", c.getattr("history_store")?)
    };
    trace!("result=({},<store>)", result.0);
    Ok(result)
}

/// Resolve completion for marked, linked, reviewable and ordinary notes.
/// Parameters: c - controller; destination - transfer routing callback.
/// Returns: pending review decision or None.
#[pyfunction]
pub(super) fn mark_done<'py>(c: &Obj<'py>, destination: &Obj) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> destination=<routing>");
    if let Some(index) = cursor(c, &c.getattr("notes")?)? {
        let marked = c.call_method0("_marked_display_indices")?;
        if marked.is_truthy()? {
            let decision = close_batch(c, &marked)?;
            trace!("result=<optional decision>");
            return Ok(decision);
        }
        let section = c.call_method0("_cursor_section")?;
        let source = c.call_method1("_store_for_section", (&section,))?;
        let row = c.call_method1("_entry_at_unified_index", (index,))?;
        if !row.is_none()
            && c.call_method1("_trello_complete_note", (&row,))?
                .is_truthy()?
        {
            event!(c,"notes_mode.py__mark_done_trello","index"=>index);
            refresh(c, false)?;
            trace!("result=None");
            return Ok(None);
        }
        if section.eq("in_progress")? && !row.is_none() {
            let decision = c.call_method1("_open_completion_review", (&row,))?;
            if !decision.is_none() {
                trace!("result=<decision>");
                return Ok(Some(decision));
            }
        }
        event!(c,"notes_mode.py__mark_done","index"=>index,"section"=>section,"text"=>"<private>");
        let (collection, store) = target(c, &row, destination)?;
        let moved = if collection == "used_notes" {
            c.call_method1("_archive_active_at", (index,))?
        } else {
            transfer(
                &source,
                &c.call_method1("_store_index", (index,))?,
                collection,
                &store,
            )?
        };
        if !row.is_none() {
            if !moved.is_none() {
                c.call_method1("_deactivate_linked_session", (row.getattr("id")?,))?;
            }
            c.call_method1("_notify_done", (row,))?;
        }
        finish(c)?;
    }
    trace!("result=None");
    Ok(None)
}
