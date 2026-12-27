//! Save multiline captures and apply returned project assignments.
use super::*;

/// Enter the compose editor with brain dump colors and key handling.
/// Parameters: c - controller; preserve - keep draft; color - editor color.
/// Returns: original route decision.
#[pyfunction]
pub(super) fn compose_dump<'py>(c: &Obj<'py>, preserve: bool, color: &Obj) -> PyResult<Obj<'py>> {
    trace!("c=<notes> preserve={preserve} color={color:?}");
    let args = [("preserve", preserve)].into_py_dict(c.py())?;
    let result = c.call_method("enter_compose", (), Some(&args))?;
    c.setattr("_brain_dump", true)?;
    c.getattr("overlay")?.call_method1("set_color", (color,))?;
    paint(c, "compose")?;
    c.call_method(
        "log_entry",
        ("notes_mode.py_enter_brain_dump_compose",),
        Some(&args),
    )?;
    trace!("result=<decision>");
    Ok(result)
}

/// Insert nonblank lines in reverse so the store displays them in draft order.
/// Parameters: c - controller; note - raw draft; uuid - identity generator.
/// Returns: None.
#[pyfunction]
pub(super) fn save_dump(c: &Obj, note: &Obj, uuid: &Obj) -> PyResult<()> {
    trace!("c=<notes> note=<private> uuid=<factory>");
    let mut lines = vec![];
    for line in note.call_method0("splitlines")?.try_iter()? {
        let line = line?.call_method0("strip")?;
        if line.is_truthy()? {
            lines.push(line);
        }
    }
    let count = lines.len();
    if count > 0 {
        let mut ids = vec![];
        let store = c.getattr("store")?;
        for line in lines.into_iter().rev() {
            let id = uuid.call0()?.str()?;
            let args = metadata(c, false)?;
            args.set_item("note_id", &id)?;
            if store
                .call_method("add", (line,), Some(&args))?
                .is_truthy()?
            {
                ids.push(id);
            }
        }
        let fields = [("lines", count), ("stored", ids.len())].into_py_dict(c.py())?;
        c.call_method(
            "log_entry",
            ("notes_mode.py__save_brain_dump",),
            Some(&fields),
        )?;
        if !ids.is_empty() {
            ids.reverse();
            c.call_method1("_start_brain_dump", (PyTuple::new(c.py(), ids)?,))?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Resolve saved entries before queuing a single assignment worker.
/// Parameters: c - controller; ids - saved identities; progress - progress type.
/// Returns: ordered entries or None when busy or empty.
#[pyfunction]
pub(super) fn prepare_dump<'py>(
    c: &Obj<'py>,
    ids: &Obj<'py>,
    progress: &Obj,
) -> PyResult<Option<Bound<'py, PyTuple>>> {
    trace!("c=<notes> ids=<private> progress=<type>");
    if c.getattr("_brain_dump_running")?.is_truthy()? {
        let fields = [("note_ids", ids.len()?)].into_py_dict(c.py())?;
        c.getattr("logger")?.call_method(
            "warn",
            ("notes_mode.py:brain_dump_already_running",),
            Some(&fields),
        )?;
        trace!("result=None");
        return Ok(None);
    }
    let rows = index_by(
        &c.getattr("store")?.call_method0("read_entries_sorted")?,
        "id",
        false,
    )?;
    let mut targets = vec![];
    for id in ids.try_iter()? {
        if let Some(row) = rows.get_item(id?)? {
            targets.push(row);
        }
    }
    if targets.is_empty() {
        trace!("result=None");
        return Ok(None);
    }
    c.setattr("_brain_dump_running", true)?;
    c.setattr("_brain_dump_result", c.py().None())?;
    c.setattr("_brain_dump_note_ids", ids)?;
    c.setattr("_brain_dump_progress", progress.call1((0, "Queued…"))?)?;
    let result = PyTuple::new(c.py(), targets)?;
    trace!("result=<notes>");
    Ok(Some(result))
}

/// Submit a project assignment job using the worker's progress callback.
/// Parameters: c - controller; targets - saved notes; callback - progress sink.
/// Returns: assignment result.
#[pyfunction]
pub(super) fn assign_dump<'py>(c: &Obj<'py>, targets: &Obj, callback: &Obj) -> PyResult<Obj<'py>> {
    trace!("c=<notes> targets=<private> callback=<sink>");
    let args = PyDict::new(c.py());
    args.set_item("notes", targets)?;
    args.set_item(
        "projects",
        index_by(
            &c.getattr("store")?.call_method0("read_projects")?,
            "id",
            false,
        )?,
    )?;
    args.set_item("progress_callback", callback)?;
    let result = c
        .getattr("brain_dump_service")?
        .call_method("assign", (), Some(&args))?;
    trace!("result=<private>");
    Ok(result)
}

/// Persist ready assignments on the input thread and refresh visible notes.
/// Parameters: c - controller; pending - progress and optional assignment result.
/// Returns: None.
#[pyfunction]
pub(super) fn drain_dump(c: &Obj, pending: &Obj) -> PyResult<()> {
    trace!("c=<notes> pending=<private>");
    if pending.is_none() {
        trace!("result=()");
        return Ok(());
    }
    c.setattr("_brain_dump_progress", pending.get_item(0)?)?;
    let result = pending.get_item(1)?;
    if result.is_none() {
        trace!("result=()");
        return Ok(());
    }
    c.setattr("_brain_dump_result", &result)?;
    c.setattr("_brain_dump_running", false)?;
    let logger = c.getattr("logger")?;
    if !ready(&result)? {
        let args = PyDict::new(c.py());
        args.set_item("status", result.getattr("status")?)?;
        args.set_item(
            "detail",
            result
                .getattr("detail")?
                .get_item(pyo3::types::PySlice::new(c.py(), 0, 300, 1))?,
        )?;
        logger.call_method("warn", ("notes_mode.py:brain_dump_failed",), Some(&args))?;
        trace!("result=()");
        return Ok(());
    }
    let mut tagged = 0usize;
    for row in result.getattr("assignments")?.try_iter()? {
        let row = row?;
        let project = row.getattr("project_id")?;
        if !project.is_none()
            && c.getattr("store")?
                .call_method1("set_project_by_id", (row.getattr("note_id")?, project))?
                .is_truthy()?
        {
            tagged += 1;
        }
    }
    let args = [
        ("notes", c.getattr("_brain_dump_note_ids")?.len()?),
        ("tagged", tagged),
    ]
    .into_py_dict(c.py())?;
    logger.call_method("info", ("notes_mode.py:brain_dump_applied",), Some(&args))?;
    c.setattr("_brain_dump_note_ids", PyTuple::empty(c.py()))?;
    if c.getattr("mode")?.eq("view")? {
        c.call_method0("_reload_active_lists")?;
        paint(c, "view")?;
    }
    trace!("result=()");
    Ok(())
}
