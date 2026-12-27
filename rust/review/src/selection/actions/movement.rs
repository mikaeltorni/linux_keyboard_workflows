//! Move notes across workflow sections while preserving the visible cursor.
use super::*;

/// Resolve an available destination, falling back to the main list.
/// Parameters: c - controller; target - requested section.
/// Returns: effective section and collection.
fn destination<'a>(c: &Obj, target: &'a str) -> PyResult<(&'a str, &'static str)> {
    trace!("c=<notes> target={target}");
    let name = if target != "todo" && c.getattr(format!("{target}_store").as_str())?.is_none() {
        "todo"
    } else {
        target
    };
    let collection = match name {
        "in_progress" => "in_progress_notes",
        "blocked" => "blocked_notes",
        "scheduled" => "scheduled_notes",
        "todo" => "current_notes",
        _ => return Err(pyo3::exceptions::PyKeyError::new_err(name.to_owned())),
    };
    trace!("result=({name},{collection})");
    Ok((name, collection))
}

/// Move the highlighted row unless it is already in the requested section.
/// Parameters: c - controller; index - display position; target - requested section.
/// Returns: None.
#[pyfunction]
pub(super) fn move_section(c: &Obj, index: isize, target: &str) -> PyResult<()> {
    trace!("c=<notes> index={index} target={target}");
    let section = c.call_method0("_cursor_section")?;
    if !section.eq(target)? {
        let source = c.call_method1("_store_for_section", (section,))?;
        let (_, collection) = destination(c, target)?;
        source.call_method1(
            "move_at_to",
            (c.call_method1("_store_index", (index,))?, collection),
        )?;
    }
    trace!("result=()");
    Ok(())
}

/// Resolve each marked position immediately before moving it.
/// Parameters: c - controller; ids - stable identities; collection - target collection.
/// Returns: successful identities in selection order.
fn batch<'py>(c: &Obj<'py>, ids: &Obj<'py>, collection: &str) -> PyResult<Vec<Obj<'py>>> {
    trace!("c=<notes> ids=<private> collection={collection}");
    let mut moved = vec![];
    for id in ids.try_iter()? {
        let id = id?;
        if let Some((source, index, _)) = live(c, &id)? {
            if !source.getattr("collection")?.eq(collection)?
                && !source
                    .call_method1("move_at_to", (index, collection))?
                    .is_none()
            {
                moved.push(id);
            }
        }
    }
    trace!("result=<private>");
    Ok(moved)
}

/// Transfer the current selection to a workflow section.
/// Parameters: c - controller; target - destination section.
/// Returns: count of moved notes.
#[pyfunction]
pub(super) fn move_marked(c: &Obj, target: &str) -> PyResult<usize> {
    trace!("c=<notes> target={target}");
    let ids = c.call_method0("_marked_note_ids")?;
    let mut count = 0;
    if ids.is_truthy()? {
        let (name, collection) = destination(c, target)?;
        count = batch(c, &ids, collection)?.len();
        if count > 0 {
            event!(c,"notes_mode.py__move_marked_section","count"=>count,"target"=>name);
        }
    }
    trace!("result={count}");
    Ok(count)
}

/// Collapse expanded details after a successful section change.
/// Parameters: c - controller.
/// Returns: None.
fn redraw(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    c.setattr("expanded", false)?;
    paint(c, "view")?;
    trace!("result=()");
    Ok(())
}

/// Move selected notes, then notify using newly loaded rows.
/// Parameters: c - controller; ids - ordered stable identities.
/// Returns: None.
#[pyfunction]
pub(super) fn promote_marked(c: &Obj, ids: &Obj) -> PyResult<()> {
    trace!("c=<notes> ids=<private>");
    if !c.getattr("in_progress_store")?.is_none() {
        let moved = batch(c, ids, "in_progress_notes")?;
        c.call_method0("_reload_active_lists")?;
        for id in &moved {
            if let Some((_, row)) = find(&c.getattr("in_progress_entries")?, id)? {
                c.call_method1("_notify_in_progress", (row,))?;
            }
        }
        if !moved.is_empty() {
            event!(c,"notes_mode.py__promote_marked_to_in_progress","count"=>moved.len());
        }
    }
    trace!("result=()");
    Ok(())
}

/// Return the refreshed cursor to its source section.
/// Parameters: c - controller; section - original section; local - section position.
/// Returns: None.
fn restore(c: &Obj, section: &str, local: &Obj) -> PyResult<()> {
    trace!("c=<notes> section={section} local={local:?}");
    c.call_method0("_reload_active_lists")?;
    c.call_method1("_keep_cursor_in_section", (section, local))?;
    redraw(c)?;
    trace!("result=()");
    Ok(())
}

/// Move the current row into progress or back to todo.
/// Parameters: c - controller; from - explicit section for demotion, empty for promotion.
/// Returns: affected identity, if available.
#[pyfunction]
pub(super) fn transition<'py>(c: &Obj<'py>, from: &str) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> from={from}");
    let promote = from.is_empty();
    let section = if promote {
        c.call_method0("_cursor_section")?.extract::<String>()?
    } else {
        from.to_owned()
    };
    let (entries, store) = super::super::section_fields(&section);
    let rows = c.getattr(entries)?;
    let source = c.getattr(store)?;
    if !rows.is_truthy()?
        || source.is_none()
        || (promote && (section == "in_progress" || c.getattr("in_progress_store")?.is_none()))
    {
        trace!("result=None");
        return Ok(None);
    }
    let local = c.call_method0("_section_local_index")?;
    let id = rows.get_item(&local)?.getattr("id")?;
    if promote {
        event!(c,"notes_mode.py__promote_todo_to_in_progress","note_id"=>&id,"local_index"=>&local,"from_section"=>&section);
    } else {
        let event = if from == "blocked" {
            "notes_mode.py__unblock_note_route"
        } else {
            "notes_mode.py__demote_in_progress_to_todo"
        };
        event!(c,event,"note_id"=>&id,"local_index"=>&local);
    }
    let index = c.call_method1("_store_index_for_section", (&section, &local))?;
    source.call_method1(
        "move_at_to",
        (
            index,
            if promote {
                "in_progress_notes"
            } else {
                "current_notes"
            },
        ),
    )?;
    if promote {
        c.call_method0("_reload_active_lists")?;
        if let Some((index, row)) = find(&c.getattr("in_progress_entries")?, &id)? {
            c.setattr("cursor", index)?;
            c.call_method1("_notify_in_progress", (row,))?;
        }
    } else {
        restore(c, &section, &local)?;
    }
    trace!("result=<private>");
    Ok(Some(id))
}

/// Promote selected or highlighted notes and close details.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
pub(super) fn promote_route(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    if c.getattr("_marked_ids")?.is_truthy()? {
        c.call_method1(
            "_promote_marked_to_in_progress",
            (c.call_method0("_marked_note_ids")?,),
        )?;
        c.call_method0("_clear_multi_select")?;
        redraw(c)?;
    } else if !c.call_method0("_promote_todo_to_in_progress")?.is_none() {
        redraw(c)?;
    }
    trace!("result=()");
    Ok(())
}

/// Clear selection and clamp the cursor after a batch transfer.
/// Parameters: c - controller; target - destination section.
/// Returns: None.
#[pyfunction]
pub(super) fn relocate(c: &Obj, target: &str) -> PyResult<()> {
    trace!("c=<notes> target={target}");
    if c.call_method1("_move_marked_to_section", (target,))?
        .is_truthy()?
    {
        c.call_method0("_clear_multi_select")?;
        c.call_method0("_reload_active_lists")?;
        c.setattr("cursor", cursor(c, &c.getattr("notes")?)?.unwrap_or(0))?;
        redraw(c)?;
    }
    trace!("result=()");
    Ok(())
}

/// Toggle blocked status for the current row or marked selection.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
pub(super) fn toggle_blocked(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    if let Some(index) = cursor(c, &c.getattr("notes")?)? {
        let section = c.call_method0("_cursor_section")?.extract::<String>()?;
        let local = c.call_method0("_section_local_index")?;
        let target = if section == "blocked" {
            "todo"
        } else {
            "blocked"
        };
        if c.getattr("_marked_ids")?.is_truthy()?
            && matches!(section.as_str(), "in_progress" | "todo" | "blocked")
        {
            relocate(c, target)?;
        } else {
            let row = c.call_method1("_entry_at_unified_index", (index,))?;
            let id = if row.is_none() {
                c.py().None().into_bound(c.py())
            } else {
                row.getattr("id")?
            };
            c.call_method1("_move_section_at", (index, target))?;
            if section == "blocked" {
                event!(c,"notes_mode.py__unblock_note","note_id"=>id);
            } else {
                event!(c,"notes_mode.py__block_note","note_id"=>id,"from_section"=>&section);
            }
            restore(c, &section, &local)?;
        }
    }
    trace!("result=()");
    Ok(())
}
