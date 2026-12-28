//! Collection operations on the caller's locked notes document.
use super::Obj;
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyDict, PyList, PyString},
};

/// Sort decorated records stably without comparing note objects on equal keys.
/// Parameters: ranked - tuples containing a key, input position and note.
/// Returns: ordered notes.
fn ordered<'p>(ranked: &Bound<'p, PyList>) -> PyResult<Bound<'p, PyList>> {
    trace!("ranked=<notes>");
    ranked.call_method0("sort")?;
    let result = PyList::empty(ranked.py());
    for row in ranked.iter() {
        result.append(row.get_item(2)?)?;
    }
    trace!("result=<notes>");
    Ok(result)
}

/// Resolve visible notification rows using the same clock and slot maps for every note.
/// Parameters: api - store facade; entries - candidate notes; instant - UTC clock; projects - project slots; tags - tag slots.
/// Returns: sorted due notifications.
#[pyfunction]
fn due_notes<'p>(
    api: &Obj<'p>,
    entries: &Obj<'p>,
    instant: &Obj,
    projects: &Obj,
    tags: &Obj,
) -> PyResult<Bound<'p, PyList>> {
    trace!("api=<store> entries=<notes> instant=<clock> projects=<slots> tags=<slots>");
    let ranked = PyList::empty(api.py());
    for (i, item) in entries.try_iter()?.enumerate() {
        let note = item?;
        if note
            .call_method1("notification_is_due", (instant,))?
            .is_truthy()?
        {
            let key = api.call_method1("_active_sort_key", (&note, projects, tags))?;
            ranked.append((key, i, note))?;
        }
    }
    let result = ordered(&ranked)?;
    trace!("result=<notes>");
    Ok(result)
}

/// Filter dated events or recurring templates and calculate the corresponding sort key.
/// Parameters: entries - candidate notes; recurring - use wall-clock time and text for templates.
/// Returns: ordered event notes.
#[pyfunction]
fn event_notes<'p>(entries: &Obj<'p>, recurring: bool) -> PyResult<Bound<'p, PyList>> {
    trace!("entries=<notes> recurring={recurring}");
    let ranked = PyList::empty(entries.py());
    for (i, item) in entries.try_iter()?.enumerate() {
        let note = item?;
        if recurring && !note.call_method0("is_recurring")?.is_truthy()? {
            continue;
        }
        let when = note.call_method0("event_date_datetime")?;
        if when.is_none() {
            continue;
        }
        if recurring {
            ranked.append((
                (
                    when.getattr("hour")?,
                    when.getattr("minute")?,
                    note.getattr("text")?,
                ),
                i,
                note,
            ))?;
        } else {
            ranked.append((when, i, note))?;
        }
    }
    let result = ordered(&ranked)?;
    trace!("result=<events>");
    Ok(result)
}

/// Evaluate the inclusive local timeline for one-off events or deadlines.
/// Parameters: api - store facade; entries - candidates; now - optional clock; within - horizon interval; deadlines - select deadline entries.
/// Returns: matching notes in chronological order.
#[pyfunction]
fn upcoming_notes<'p>(
    api: &Obj<'p>,
    entries: &Obj<'p>,
    now: &Obj<'p>,
    within: &Obj<'p>,
    deadlines: bool,
) -> PyResult<Bound<'p, PyList>> {
    trace!("api=<store> entries=<notes> now=<clock> within={within} deadlines={deadlines}");
    let mut start = if now.is_truthy()? {
        now.clone()
    } else {
        api.getattr("datetime")?
            .call_method0("now")?
            .call_method0("astimezone")?
    };
    if start.getattr("tzinfo")?.is_none() {
        start = start.call_method0("astimezone")?;
    }
    let end = start.add(within)?;
    let found = PyList::empty(api.py());
    for (i, item) in entries.try_iter()?.enumerate() {
        let note = item?;
        let when = if deadlines {
            if !note.getattr("event_date")?.is_none() {
                continue;
            }
            note.call_method0("deadline_datetime")?
        } else {
            if note.call_method0("is_recurring")?.is_truthy()? {
                continue;
            }
            note.call_method0("event_date_datetime")?
        };
        if !when.is_none() && start.le(&when)? && when.le(&end)? {
            if deadlines {
                found.append((when, i, note))?;
            } else {
                found.append(note)?;
            }
        }
    }
    let result = if deadlines { ordered(&found)? } else { found };
    trace!("result=<timeline>");
    Ok(result)
}

/// Count completed and pending project notes from one snapshot.
/// Parameters: api - store facade; document - notes snapshot.
/// Returns: completion records keyed by registered project id.
#[pyfunction]
fn completion_counts<'p>(api: &Obj<'p>, document: &Obj<'p>) -> PyResult<Bound<'p, PyDict>> {
    trace!("api=<store> document=<private>");
    let mut counts = std::collections::HashMap::<String, (usize, usize)>::new();
    for name in [
        "done_notes",
        "current_notes",
        "in_progress_notes",
        "blocked_notes",
    ] {
        let rows = document.call_method1("get", (name, PyList::empty(api.py())))?;
        for item in rows.try_iter()? {
            let id = item?.call_method1("get", ("project",))?;
            if !id.is_instance_of::<PyString>() {
                continue;
            }
            let count = counts.entry(id.extract()?).or_default();
            count.0 += usize::from(name == "done_notes");
            count.1 += 1;
        }
    }
    let result = PyDict::new(api.py());
    for item in document.get_item("projects")?.try_iter()? {
        let project = api.call_method1("_project_from_value", (item?,))?;
        let id = project.getattr("id")?;
        let (done, total) = counts
            .get(&id.extract::<String>()?)
            .copied()
            .unwrap_or_default();
        let kw = PyDict::new(api.py());
        kw.set_item("project_id", &id)?;
        kw.set_item("name", project.getattr("name")?)?;
        kw.set_item("color", project.getattr("color")?)?;
        kw.set_item("done", done)?;
        kw.set_item("total", total)?;
        result.set_item(id, api.getattr("ProjectCompletion")?.call((), Some(&kw))?)?;
    }
    trace!("result=<project counts>");
    Ok(result)
}

/// Clamp a signed move to the available slots with arbitrary-precision offsets.
/// Parameters: index - current position; last - final position; offset - signed displacement; edge - jump to boundary.
/// Returns: target position.
fn destination(index: usize, last: usize, offset: &Obj, edge: bool) -> PyResult<usize> {
    trace!("index={index} last={last} offset={offset} edge={edge}");
    let result = if edge && !offset.eq(0)? {
        if offset.lt(0)? {
            0
        } else {
            last
        }
    } else {
        let target = index.into_pyobject(offset.py())?.into_any().add(offset)?;
        if target.lt(0)? {
            0
        } else if target.gt(last)? {
            last
        } else {
            target.extract()?
        }
    };
    trace!("result={result}");
    Ok(result)
}

/// Apply a project or tag reorder and record only effective changes.
/// Parameters: api - store facade; store - transaction owner; document - locked snapshot; projects - select project catalog; id - stable identifier; offset - signed displacement; edge - jump to boundary.
/// Returns: ordered entries.
#[pyfunction]
fn reorder_catalog<'p>(
    api: &Obj<'p>,
    store: &Obj<'p>,
    document: &Obj<'p>,
    projects: bool,
    id: &Obj,
    offset: &Obj,
    edge: bool,
) -> PyResult<Bound<'p, PyList>> {
    trace!("api=<store> store=<private> document=<private> projects={projects} id=<private> offset={offset} edge={edge}");
    let (key, convert, change) = if projects {
        ("projects", "_project_from_value", "Reorder projects")
    } else {
        ("tags", "_tag_from_value", "Reorder tags")
    };
    let rows = document.get_item(key)?.call_method0("copy")?;
    for (index, item) in rows.try_iter()?.enumerate() {
        if !item?.get_item("id")?.eq(id)? {
            continue;
        }
        let target = destination(index, rows.len()? - 1, offset, edge)?;
        if index != target {
            let moved = rows.call_method1("pop", (index,))?;
            rows.call_method1("insert", (target, moved))?;
            document.set_item(key, &rows)?;
            store.call_method1("_write_document", (document,))?;
            store.call_method1("_record_change", (change,))?;
        }
        break;
    }
    let result = PyList::empty(api.py());
    for item in rows.try_iter()? {
        result.append(api.call_method1(convert, (item?,))?)?
    }
    trace!("result=<catalog>");
    Ok(result)
}

/// Adjust schedule and notification state for the destination collection.
/// Parameters: api - store facade; document - locked snapshot; moved - merged note; id - stable identifier; destination - collection name; clear - discard schedule.
/// Returns: None.
fn adjust(
    api: &Obj,
    document: &Obj,
    moved: &Obj,
    id: &Obj,
    destination: &str,
    clear: bool,
) -> PyResult<()> {
    trace!("api=<store> document=<private> moved=<note> id=<private> destination={destination} clear={clear}");
    let py = api.py();
    if clear {
        moved.set_item("schedule_duration", py.None())?;
        moved.set_item("schedule_started_at", py.None())?;
    }
    if destination != "blocked_notes" {
        moved.set_item("blocked_on", py.None())?;
        if moved
            .call_method1("get", ("schedule_duration",))?
            .is_truthy()?
            && moved
                .call_method1("get", ("schedule_started_at",))?
                .is_none()
        {
            let now = api
                .getattr("datetime")?
                .call_method1("now", (api.getattr("timezone")?.getattr("utc")?,))?;
            let kw = [("timespec", "microseconds")].into_py_dict(py)?;
            moved.set_item(
                "schedule_started_at",
                now.call_method("isoformat", (), Some(&kw))?,
            )?;
        }
    }
    if !api.getattr("_ACTIVE_COLLECTIONS")?.contains(destination)? {
        moved.set_item("notify", false)?;
        moved.set_item("notified_at", py.None())?;
        api.call_method1("_release_chained_children", (document, id))?;
    }
    trace!("result=None");
    Ok(())
}

/// Move a note without discarding fields owned by newer store versions.
/// Parameters: api - store facade; document - locked snapshot; source - origin collection; id - stable identifier; destination - target collection; cap - optional retention limit; clear - discard schedule.
/// Returns: moved entry or None for a missing identifier.
#[pyfunction]
fn move_record<'p>(
    api: &Obj<'p>,
    document: &Obj<'p>,
    source: &str,
    id: &Obj,
    destination: &str,
    cap: &Obj,
    clear: bool,
) -> PyResult<Option<Obj<'p>>> {
    trace!("api=<store> document=<private> source={source} id=<private> destination={destination} cap={cap} clear={clear}");
    let py = api.py();
    let rows = document.get_item(source)?;
    let mut found = None;
    for item in rows.try_iter()? {
        let row = item?;
        if row.get_item("id")?.eq(id)? {
            found = Some(row.call_method0("copy")?);
            break;
        }
    }
    let Some(moved) = found else {
        trace!("result=None");
        return Ok(None);
    };
    let target = api.call_method1("_note_entry_from_value", (&moved,))?;
    let key = target.getattr("id")?;
    moved.call_method1("update", (api.call_method1("asdict", (target,))?,))?;
    moved.call_method1("pop", ("terminal_launch", py.None()))?;
    let remaining = PyList::empty(py);
    for item in rows.try_iter()? {
        let row = item?;
        if !row.get_item("id")?.eq(&key)? {
            remaining.append(row)?;
        }
    }
    document.set_item(source, remaining)?;
    adjust(api, document, &moved, &key, destination, clear)?;
    let output = document.get_item(destination)?;
    output.call_method1("append", (&moved,))?;
    if !cap.is_none() && cap.lt(output.len()?)? {
        let slice = py
            .import("builtins")?
            .getattr("slice")?
            .call1((cap.neg()?, py.None()))?;
        document.set_item(destination, output.get_item(slice)?)?;
    }
    let result = api.call_method1("_note_entry_from_value", (moved,))?;
    trace!("result=<note>");
    Ok(Some(result))
}

/// Register collection operations in the native module.
/// Parameters: module - Python extension.
/// Returns: None.
pub(super) fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<review>");
    module.add_function(wrap_pyfunction!(due_notes, module)?)?;
    module.add_function(wrap_pyfunction!(event_notes, module)?)?;
    module.add_function(wrap_pyfunction!(upcoming_notes, module)?)?;
    module.add_function(wrap_pyfunction!(completion_counts, module)?)?;
    module.add_function(wrap_pyfunction!(reorder_catalog, module)?)?;
    module.add_function(wrap_pyfunction!(move_record, module)?)?;
    trace!("result=None");
    Ok(())
}
