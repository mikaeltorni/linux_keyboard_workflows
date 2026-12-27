//! Apply lifecycle changes against live store positions, keeping display rows independent.
use super::{
    dates::selected, find, note_owner, open, paste::cursor, screens::paint, session::view, Obj,
};
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyDict, PyList, PySet},
};
pub(super) mod completion;
mod deletion;
mod movement;

/// Re-resolve the row after preceding changes may have shifted sorted indices.
/// Parameters: c - controller; id - stable identity.
/// Returns: current store, position and row when present.
pub(super) fn live<'py>(c: &Obj<'py>, id: &Obj) -> PyResult<Option<(Obj<'py>, usize, Obj<'py>)>> {
    trace!("c=<notes> id=<private>");
    if let Some(source) = note_owner(c, id, false)? {
        if !source.is_none() {
            if let Some((index, row)) = find(&source.call_method0("read_entries_sorted")?, id)? {
                trace!("result=(<store>,{index},<note>)");
                return Ok(Some((source, index, row)));
            }
        }
    }
    trace!("result=None");
    Ok(None)
}

/// Move a row to a capped collection or remove it when absent.
/// Parameters: source - owning store; index - sorted row; collection - target name; store - optional destination.
/// Returns: moved note, removed text or None.
pub(super) fn transfer<'py>(
    source: &Obj<'py>,
    index: &Obj<'py>,
    collection: &str,
    store: &Obj<'py>,
) -> PyResult<Obj<'py>> {
    trace!("source=<store> index={index:?} collection={collection} store=<store>");
    let result = if store.is_none() {
        source.call_method1("remove_at", (index,))?
    } else {
        let args = [("target_cap", store.getattr("max_entries")?)].into_py_dict(source.py())?;
        source.call_method("move_at_to", (index, collection), Some(&args))?
    };
    trace!("result=<private>");
    Ok(result)
}

/// Rebuild the affected list and its overlay.
/// Parameters: c - controller; history - choose secondary store.
/// Returns: None.
fn refresh(c: &Obj, history: bool) -> PyResult<()> {
    trace!("c=<notes> history={history}");
    c.call_method(
        "_refresh_after_mutation",
        (),
        Some(&[("is_history", history)].into_py_dict(c.py())?),
    )?;
    trace!("result=()");
    Ok(())
}

/// Refresh a successful duplication and report its result once.
/// Parameters: c - controller; text - private clone text; count - successful copies.
/// Returns: None.
fn copied(c: &Obj, text: &Obj, count: usize) -> PyResult<()> {
    trace!("c=<notes> text=<private> count={count}");
    refresh(c, false)?;
    if c.getattr("list_kind")?.eq("daily")? {
        let total = open::load_collection(c, &c.getattr("store")?, "daily")?;
        c.setattr("revealed", total)?;
        paint(c, "view")?;
    }
    let notifier = c.getattr("copy_notifier")?;
    if !notifier.is_none() {
        if count == 1 {
            notifier.call_method1("show_duplicate", (text,))?;
        } else {
            notifier.call_method1("show_duplicate", (format!("{count} notes duplicated"),))?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Copy marked notes in order without consuming their selection.
/// Parameters: c - controller; ids - stable identities.
/// Returns: None.
#[pyfunction]
fn duplicate_marked(c: &Obj, ids: &Obj) -> PyResult<()> {
    trace!("c=<notes> ids=<private>");
    let mut count = 0usize;
    let mut last = None;
    for id in ids.try_iter()? {
        if let Some((source, index, _)) = live(c, &id?)? {
            let clone = source.call_method1("duplicate_at", (index,))?;
            if !clone.is_none() {
                count += 1;
                last = Some(clone.getattr("text")?);
            }
        }
    }
    event!(c,"notes_mode.py__duplicate_marked","marked"=>ids.len()?,"clones"=>count);
    if let Some(text) = last {
        copied(c, &text, count)?;
    }
    trace!("result=()");
    Ok(())
}

/// Duplicate the highlighted or marked notes in writable lists.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
fn duplicate_selected(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    let kind = c.getattr("list_kind")?;
    if kind.eq("active")? || kind.eq("daily")? {
        if let Some(index) = cursor(c, &c.getattr("notes")?)? {
            let ids = c.call_method0("_marked_note_ids")?;
            if ids.is_truthy()? {
                c.call_method1("_duplicate_marked", (ids,))?;
            } else {
                let position = c.call_method1("_store_index", (index,))?;
                let clone = c
                    .call_method0("_active_store_for_cursor")?
                    .call_method1("duplicate_at", (&position,))?;
                if !clone.is_none() {
                    event!(c,"notes_mode.py__duplicate_selected","index"=>index,"store_index"=>position,"note_id"=>clone.getattr("id")?);
                    copied(c, &clone.getattr("text")?, 1)?;
                }
            }
        }
    }
    trace!("result=()");
    Ok(())
}

/// Switch between used notes and the active list, clearing pending prompts.
/// Parameters: c - controller; used - currently showing the used archive.
/// Returns: view decision or None if the archive is unavailable.
#[pyfunction]
fn toggle_archive<'py>(c: &Obj<'py>, used: bool) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> used={used}");
    for field in ["_pending_delete", "_pending_paste", "_pending_prompt_copy"] {
        c.setattr(field, c.py().None())?;
    }
    c.call_method0("_hide_confirm_popup")?;
    let result = if used {
        Some(view(c, true, c.getattr("_return_paginated")?.is_truthy()?)?)
    } else if c.getattr("history_store")?.is_none() {
        None
    } else {
        c.setattr("_return_paginated", c.getattr("paginated")?)?;
        Some(c.call_method0("enter_history_view")?)
    };
    trace!("result=<optional decision>");
    Ok(result)
}

/// Apply the cursor pin state to marked notes and arm a held-key sweep.
/// Parameters: c - controller; sweep - optional held key.
/// Returns: None.
#[pyfunction]
fn pin_selected(c: &Obj, sweep: &Obj) -> PyResult<()> {
    trace!("c=<notes> sweep={sweep:?}");
    if let Some((entry, index)) = selected(c)? {
        let source = c.call_method0("_active_store_for_cursor")?;
        if !source.is_none() {
            let pinned = !entry.getattr("pinned")?.is_truthy()?;
            let id = entry.getattr("id")?;
            event!(c,"notes_mode.py__toggle_selected_pin","note_id"=>&id,"pinned"=>pinned);
            if !sweep.is_none() {
                source.call_method0("begin_sync_batch")?;
                c.setattr("_sweep_batch_open", true)?;
            }
            source.call_method1(
                "toggle_pin_at",
                (c.call_method1("_store_index", (index,))?,),
            )?;
            c.call_method(
                "_apply_to_marked",
                ("pin", pinned),
                Some(&[("skip_id", id)].into_py_dict(c.py())?),
            )?;
            if !sweep.is_none() {
                c.setattr("_sweep_code", sweep)?;
                c.setattr("_sweep_action", ("pin", pinned))?;
            }
            c.call_method0("_reload_active_keeping_cursor")?;
            paint(c, "view")?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Expose lifecycle handlers to the controller.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(duplicate_marked, module)?)?;
    module.add_function(wrap_pyfunction!(duplicate_selected, module)?)?;
    module.add_function(wrap_pyfunction!(toggle_archive, module)?)?;
    module.add_function(wrap_pyfunction!(pin_selected, module)?)?;
    module.add_function(wrap_pyfunction!(completion::notify_workflow, module)?)?;
    module.add_function(wrap_pyfunction!(completion::completion_review, module)?)?;
    module.add_function(wrap_pyfunction!(completion::review_closed, module)?)?;
    module.add_function(wrap_pyfunction!(completion::mark_done, module)?)?;
    module.add_function(wrap_pyfunction!(deletion::remove_active, module)?)?;
    module.add_function(wrap_pyfunction!(deletion::cleanup_deleted, module)?)?;
    module.add_function(wrap_pyfunction!(deletion::delete_marked, module)?)?;
    module.add_function(wrap_pyfunction!(deletion::delete_preview, module)?)?;
    module.add_function(wrap_pyfunction!(deletion::delete_selected, module)?)?;
    module.add_function(wrap_pyfunction!(deletion::confirm_delete, module)?)?;
    module.add_function(wrap_pyfunction!(movement::move_section, module)?)?;
    module.add_function(wrap_pyfunction!(movement::move_marked, module)?)?;
    module.add_function(wrap_pyfunction!(movement::promote_marked, module)?)?;
    module.add_function(wrap_pyfunction!(movement::transition, module)?)?;
    module.add_function(wrap_pyfunction!(movement::promote_route, module)?)?;
    module.add_function(wrap_pyfunction!(movement::relocate, module)?)?;
    module.add_function(wrap_pyfunction!(movement::toggle_blocked, module)?)?;
    trace!("result=()");
    Ok(())
}
