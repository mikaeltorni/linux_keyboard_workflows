//! Archive rows and defer permanent removal until confirmation.
use super::*;

/// Remove a row directly or retain it in the capped history.
/// Parameters: c - controller; source - owner; index - sorted index; permanent - bypass history.
/// Returns: archived entry, removed text or None.
fn remove<'py>(
    c: &Obj<'py>,
    source: &Obj<'py>,
    index: &Obj<'py>,
    permanent: bool,
) -> PyResult<Obj<'py>> {
    trace!("c=<notes> source=<store> index={index:?} permanent={permanent}");
    let result = if permanent {
        source.call_method1("remove_at", (index,))?
    } else {
        transfer(source, index, "used_notes", &c.getattr("history_store")?)?
    };
    trace!("result=<private>");
    Ok(result)
}

/// Resolve the highlighted section before removing one row.
/// Parameters: c - controller; index - unified index; permanent - bypass history.
/// Returns: archived entry, removed text or None.
#[pyfunction]
pub(super) fn remove_active<'py>(
    c: &Obj<'py>,
    index: isize,
    permanent: bool,
) -> PyResult<Obj<'py>> {
    trace!("c=<notes> index={index} permanent={permanent}");
    let source = c.call_method1("_store_for_section", (c.call_method0("_cursor_section")?,))?;
    let result = remove(
        c,
        &source,
        &c.call_method1("_store_index", (index,))?,
        permanent,
    )?;
    trace!("result=<private>");
    Ok(result)
}

/// Queue linked session cleanup after a successful deletion.
/// Parameters: c - controller; id - deleted identity.
/// Returns: None.
#[pyfunction]
pub(super) fn cleanup_deleted(c: &Obj, id: &Obj) -> PyResult<()> {
    trace!("c=<notes> id=<private>");
    event!(c,"notes_mode.py:delete_session_cleanup","note_id"=>id);
    c.call_method1("_deactivate_linked_session", (id,))?;
    trace!("result=()");
    Ok(())
}

/// Apply marked deletions in display order, resolving positions after every removal.
/// Parameters: c - controller; ids - marked identities; permanent - bypass history.
/// Returns: number of successful deletions.
#[pyfunction]
pub(super) fn delete_marked(c: &Obj, ids: &Obj, permanent: bool) -> PyResult<usize> {
    trace!("c=<notes> ids=<private> permanent={permanent}");
    let mut count = 0usize;
    for id in ids.try_iter()? {
        let id = id?;
        if let Some((source, index, _)) = live(c, &id)? {
            if !remove(
                c,
                &source,
                &index.into_pyobject(c.py())?.into_any(),
                permanent,
            )?
            .is_none()
            {
                count += 1;
                c.call_method1("_cleanup_deleted_session", (id,))?;
            }
        }
    }
    if count > 0 {
        event!(c,"notes_mode.py__delete_marked","count"=>count,"permanent"=>permanent);
    }
    trace!("result={count}");
    Ok(count)
}

/// Summarize a marked deletion without displaying private note text.
/// Parameters: count - selected rows.
/// Returns: confirmation preview.
#[pyfunction]
pub(super) fn delete_preview(count: isize) -> String {
    trace!("count={count}");
    let result = format!("{count} selected note{}", if count == 1 { "" } else { "s" });
    trace!("result={result}");
    result
}

/// Store a confirmation request before displaying the popup.
/// Parameters: c - controller; index - row; history - archive target; row - active entry; ids - selected identities.
/// Returns: None.
fn arm(c: &Obj, index: isize, history: bool, row: Option<&Obj>, ids: Option<&Obj>) -> PyResult<()> {
    trace!("c=<notes> index={index} history={history} row=<private> ids=<private>");
    let pending = PyDict::new(c.py());
    pending.set_item("index", index)?;
    if let Some(ids) = ids {
        let count = ids.len()?;
        event!(c,"notes_mode.py__arm_permanent_delete_multi","count"=>count);
        pending.set_item("kind", "active_multi")?;
        pending.set_item("note_ids", ids)?;
        pending.set_item(
            "preview",
            c.call_method1("_multi_delete_preview", (count,))?,
        )?;
    } else {
        let text = c.getattr("notes")?.get_item(index)?.extract::<String>()?;
        let preview = if text.chars().count() > 60 {
            format!("{}…", text.chars().take(57).collect::<String>())
        } else {
            text
        };
        pending.set_item("preview", preview)?;
        if history {
            event!(c,"notes_mode.py__arm_history_delete","index"=>index,"text"=>"<private>");
            pending.set_item("kind", "history")?;
        } else {
            event!(c,"notes_mode.py__arm_permanent_delete","index"=>index,"text"=>"<private>");
            pending.set_item("kind", "active")?;
            pending.set_item(
                "note_id",
                row.filter(|r| !r.is_none())
                    .map(|r| r.getattr("id"))
                    .transpose()?,
            )?;
        }
    }
    c.setattr("_pending_delete", pending)?;
    c.call_method0("_show_confirm_popup")?;
    paint(c, "view")?;
    trace!("result=()");
    Ok(())
}

/// Consume marked selection after an archive or permanent removal.
/// Parameters: c - controller; ids - marked identities; permanent - bypass archive.
/// Returns: None.
fn consume(c: &Obj, ids: &Obj, permanent: bool) -> PyResult<()> {
    trace!("c=<notes> ids=<private> permanent={permanent}");
    c.call_method(
        "_delete_marked",
        (ids,),
        Some(&[("permanent", permanent)].into_py_dict(c.py())?),
    )?;
    c.call_method0("_clear_multi_select")?;
    trace!("result=()");
    Ok(())
}

/// Route Delete to archive, immediate done removal, or permanent confirmation.
/// Parameters: c - controller; history - secondary list; shift - held Shift keys.
/// Returns: None.
#[pyfunction]
pub(super) fn delete_selected(c: &Obj, history: bool, shift: &Obj) -> PyResult<()> {
    trace!("c=<notes> history={history} shift={shift:?}");
    if let Some(index) = cursor(c, &c.getattr("notes")?)? {
        if history {
            if c.getattr("list_kind")?.eq("history")? {
                arm(c, index, true, None, None)?;
            } else {
                let source = c.call_method0("_aux_store")?;
                if !source.is_none() {
                    source.call_method1("remove_at", (index,))?;
                }
                refresh(c, true)?;
            }
        } else {
            let row = c.call_method1("_entry_at_unified_index", (index,))?;
            let ids = c.call_method0("_marked_note_ids")?;
            let marked = ids.is_truthy()?.then_some(&ids);
            if shift.is_truthy()? {
                arm(c, index, false, Some(&row), marked)?;
            } else {
                if let Some(ids) = marked {
                    event!(c,"notes_mode.py__delete_selected_multi","count"=>ids.len()?);
                    consume(c, ids, false)?;
                } else {
                    event!(c,"notes_mode.py__delete_selected","index"=>index,"is_history"=>false,"text"=>"<private>");
                    if !c.call_method1("_archive_active_at", (index,))?.is_none() && !row.is_none()
                    {
                        c.call_method1("_cleanup_deleted_session", (row.getattr("id")?,))?;
                    }
                }
                refresh(c, false)?;
            }
        }
    }
    trace!("result=()");
    Ok(())
}

/// Apply an already confirmed request to the intended list.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
pub(super) fn confirm_delete(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    let pending = c.getattr("_pending_delete")?;
    if !pending.is_none() {
        let kind = pending.get_item("kind")?;
        let index = pending.get_item("index")?;
        event!(c,"notes_mode.py__confirm_permanent_delete","kind"=>&kind,"index"=>&index);
        if kind.eq("active")? {
            let removed = c.call_method1("_permanently_delete_active_at", (index,))?;
            let id = pending.call_method1("get", ("note_id",))?;
            if !removed.is_none()
                && id.is_instance_of::<pyo3::types::PyString>()
                && id.is_truthy()?
            {
                c.call_method1("_cleanup_deleted_session", (id,))?;
            }
        } else if kind.eq("active_multi")? {
            let ids = pending.call_method1("get", ("note_ids", PyList::empty(c.py())))?;
            let copy = c.py().import("builtins")?.getattr("list")?.call1((ids,))?;
            consume(c, &copy, true)?;
        } else if kind.eq("history")? {
            let store = c.getattr("history_store")?;
            if !store.is_none() {
                store.call_method1("remove_at", (index,))?;
            }
        }
    }
    trace!("result=()");
    Ok(())
}
