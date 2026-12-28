//! Resolve stable note identities against visible rows and mutable stores.
use keyboard_workflows::trace;
use pyo3::{prelude::*, types::PySet};

mod binding;
mod browse;
mod daily;
mod dates;
mod accounts;
mod edit;
mod filters;
mod menus;
mod open;
mod paste;
#[macro_use]
mod screens;
mod actions;
mod attributes;
mod clipboard;
mod input;
mod hints;
mod projects;
mod models;
mod goals;
mod lists;
mod reset;
mod session;
mod views;
mod workspaces;
type Obj<'py> = Bound<'py, PyAny>;
const BLOCKS: [(&str, &str); 4] = [
    ("in_progress_entries", "in_progress_store"),
    ("scheduled_entries", "scheduled_store"),
    ("entries", "store"),
    ("blocked_entries", "blocked_store"),
];

/// Find an identifier in a single snapshot.
/// Parameters: entries - ordered notes; id - stable identity.
/// Returns: position and entry when present.
pub fn find<'py>(entries: &Obj<'py>, id: &Obj) -> PyResult<Option<(usize, Obj<'py>)>> {
    trace!("entries=<notes> id=<private>");
    for (index, row) in entries.try_iter()?.enumerate() {
        let row = row?;
        if row.getattr("id")?.eq(id)? {
            trace!("result=({index},<note>)");
            return Ok(Some((index, row)));
        }
    }
    trace!("result=None");
    Ok(None)
}

/// Locate an identifier after filtering, or in one of the writable stores.
/// Parameters: c - controller; id - stable identity; visible - whether to search visible rows.
/// Returns: combined display index or local store index, absent when missing.
#[pyfunction]
fn note_index(c: &Obj, id: &Obj, visible: bool) -> PyResult<Option<usize>> {
    trace!("c=<notes> id=<private> visible={visible}");
    let mut offset = 0;
    for block in if visible {
        &[0, 1, 2, 3][..]
    } else {
        &[2, 0, 3][..]
    } {
        let (rows, store) = BLOCKS[*block];
        let entries = if visible {
            c.getattr(rows)?
        } else {
            let source = c.getattr(store)?;
            if source.is_none() {
                continue;
            }
            source.call_method0("read_entries_sorted")?
        };
        if let Some((index, _)) = find(&entries, id)? {
            let result = offset + index;
            trace!("result={result}");
            return Ok(Some(result));
        }
        if visible {
            offset += entries.len()?;
        }
    }
    trace!("result=None");
    Ok(None)
}

/// Locate rows and storage for a workflow section.
/// Parameters: section - visible block.
/// Returns: entry and store attribute names.
fn section_fields(section: &str) -> (&'static str, &'static str) {
    trace!("section={section}");
    let fields = BLOCKS[match section {
        "in_progress" => 0,
        "scheduled" => 1,
        "blocked" => 3,
        _ => 2,
    }];
    trace!("result={fields:?}");
    fields
}

/// Translate an active block position to the unfiltered store.
/// Parameters: c - controller; section - visible block; index - local position.
/// Returns: current store position or original position when missing.
#[pyfunction]
fn section_index(c: &Obj, section: &str, index: isize) -> PyResult<isize> {
    trace!("c=<notes> section={section} index={index}");
    let (rows, store) = section_fields(section);
    let entries = c.getattr(rows)?;
    let source = c.getattr(store)?;
    let mut result = index;
    if !source.is_none() && index >= 0 && (index as usize) < entries.len()? {
        let id = entries.get_item(index)?.getattr("id")?;
        if let Some((position, _)) = find(&source.call_method0("read_entries_sorted")?, &id)? {
            result = position as isize;
        }
    }
    trace!("result={result}");
    Ok(result)
}

/// Resolve active ownership first, optionally including scheduled and finished notes.
/// Parameters: c - controller; id - stable identity; all - include finished phases.
/// Returns: owning store or None.
#[pyfunction]
fn note_owner<'py>(c: &Obj<'py>, id: &Obj, all: bool) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> id=<private> all={all}");
    for block in [0, 2, 3] {
        let (rows, store) = BLOCKS[block];
        if find(&c.getattr(rows)?, id)?.is_some() {
            let result = c.getattr(store)?;
            if !all || !result.is_none() {
                trace!("result=<store>");
                return Ok(Some(result));
            }
            break;
        }
    }
    if all {
        if find(&c.getattr("scheduled_entries")?, id)?.is_some() {
            let result = c.getattr("scheduled_store")?;
            trace!("result=<store>");
            return Ok(Some(result));
        }
        for name in ["done_store", "history_store"] {
            let store = c.getattr(name)?;
            if !store.is_none() && find(&store.call_method0("read_entries_sorted")?, id)?.is_some()
            {
                trace!("result=<store>");
                return Ok(Some(store));
            }
        }
    }
    trace!("result=None");
    Ok(None)
}

/// Gather marked visible rows, leaving scheduled entries unselectable.
/// Parameters: c - controller; marked - limit output to marked rows.
/// Returns: display positions, stable identifiers and texts in browse order.
#[pyfunction]
fn note_rows<'py>(
    c: &Obj<'py>,
    marked: bool,
) -> PyResult<(Vec<usize>, Vec<Obj<'py>>, Vec<Obj<'py>>)> {
    trace!("c=<notes> marked={marked}");
    let mut result = (vec![], vec![], vec![]);
    let marks = c.getattr("_marked_ids")?;
    let mut offset = 0;
    if !marked || marks.is_truthy()? {
        for (name, _) in BLOCKS {
            let entries = c.getattr(name)?;
            if !marked || name != "scheduled_entries" {
                for (i, row) in entries.try_iter()?.enumerate() {
                    let row = row?;
                    if !marked || marks.contains(row.getattr("id")?)? {
                        if marked {
                            result.0.push(offset + i);
                            result.1.push(row.getattr("id")?);
                        }
                        result.2.push(row.getattr("text")?);
                    }
                }
            }
            offset += entries.len()?;
        }
    }
    trace!("result=({:?},<ids>,<notes>)", result.0);
    Ok(result)
}

/// Replace the transient Shift range without removing earlier marks.
/// Parameters: c - controller; rows - selected display indices.
/// Returns: None.
#[pyfunction]
fn mark_range(c: &Obj, rows: Vec<usize>) -> PyResult<()> {
    trace!("c=<notes> rows={rows:?}");
    let selected = PySet::empty(c.py())?;
    for index in rows {
        let entry = c.call_method1("_entry_at_unified_index", (index,))?;
        if !entry.is_none() {
            selected.add(entry.getattr("id")?)?;
        }
    }
    let marks = c.getattr("_marked_ids")?;
    marks.call_method1("difference_update", (c.getattr("_shift_range_ids")?,))?;
    c.setattr("_shift_range_ids", &selected)?;
    marks.call_method1("update", (&selected,))?;
    trace!("result=()");
    Ok(())
}

/// Consume each marked row against a fresh store snapshot after earlier moves.
/// Parameters: c - controller; ids - ordered stable identities; keep - acknowledge only; destination - transfer routing callback.
/// Returns: None.
#[pyfunction]
fn consume_notes(c: &Obj, ids: &Obj, keep: bool, destination: &Obj) -> PyResult<()> {
    trace!("c=<notes> ids=<private> keep={keep} destination=<routing>");
    for id in ids.try_iter()? {
        let id = id?;
        let Some((source, index, row)) = actions::live(c, &id)? else {
            continue;
        };
        if keep {
            source.call_method1("acknowledge_notification_at", (index,))?;
            continue;
        }
        let (collection, store) = actions::completion::target(c, &row, destination)?;
        let moved = actions::transfer(
            &source,
            &index.into_pyobject(c.py())?.into_any(),
            collection,
            &store,
        )?;
        if !moved.is_none() {
            c.call_method1("_deactivate_linked_session", (&id,))?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Register note selection operations.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(note_index, module)?)?;
    module.add_function(wrap_pyfunction!(section_index, module)?)?;
    module.add_function(wrap_pyfunction!(note_owner, module)?)?;
    module.add_function(wrap_pyfunction!(note_rows, module)?)?;
    module.add_function(wrap_pyfunction!(mark_range, module)?)?;
    paste::register(module)?;
    open::register(module)?;
    daily::register(module)?;
    edit::register(module)?;
    browse::register(module)?;
    filters::register(module)?;
    dates::register(module)?;
    accounts::register(module)?;
    menus::register(module)?;
    screens::register(module)?;
    binding::register(module)?;
    session::register(module)?;
    actions::register(module)?;
    attributes::register(module)?;
    clipboard::register(module)?;
    input::register(module)?;
    hints::register(module)?;
    projects::register(module)?;
    models::register(module)?;
    goals::register(module)?;
    lists::register(module)?;
    workspaces::register(module)?;
    views::register(module)?;
    module.add_function(wrap_pyfunction!(consume_notes, module)?)?;
    trace!("result=()");
    Ok(())
}
