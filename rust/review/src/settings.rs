//! Apply settings inside the store's existing document transaction.
use keyboard_workflows::trace;
mod collections;
use pyo3::{
    exceptions::PyValueError,
    prelude::*,
    types::{IntoPyDict, PyDict, PyList, PySet},
};
type Obj<'p> = Bound<'p, PyAny>;

/// Locate a stable project id in the current snapshot.
/// Parameters: document - locked document; id - requested project.
/// Returns: matching project record if present.
fn project<'p>(document: &Obj<'p>, id: &Obj) -> PyResult<Option<Obj<'p>>> {
    trace!("document=<private> id=<private>");
    let mut found = None;
    for row in document.get_item("projects")?.try_iter()? {
        let row = row?;
        if row.get_item("id")?.eq(id)? {
            found = Some(row);
            break;
        }
    }
    trace!("result=<project>");
    Ok(found)
}

/// Apply a project flag while retaining unknown keys in all matching records.
/// Parameters: api - store facade; document - locked snapshot; id - project identifier; flag - field name; value - requested state; consent - public repository guard; allow - explicit override.
/// Returns: updated project, or None for a missing identifier.
#[pyfunction]
fn project_flag<'p>(
    api: &Obj<'p>,
    document: &Obj<'p>,
    id: &Obj<'p>,
    flag: &str,
    value: bool,
    consent: &Obj,
    allow: bool,
) -> PyResult<Option<Obj<'p>>> {
    trace!("api=<store> document=<private> id=<private> flag={flag} value={value} consent=<guard> allow={allow}");
    if !matches!(flag, "hidden" | "vibe" | "cannot_one_agent") {
        return Err(PyValueError::new_err("Unknown project flag"));
    }
    let Some(row) = project(document, id)? else {
        trace!("result=None");
        return Ok(None);
    };
    if flag == "vibe" && value {
        let path = row.call_method1("get", ("path",))?;
        if path.is_truthy()? {
            consent.call1((path, allow))?;
        }
    }
    let changes = PyDict::new(api.py());
    changes.set_item(flag, value)?;
    let result = merge_project(api, document, id, &row, &changes)?;
    trace!("result=<project>");
    Ok(Some(result))
}

/// Update a project location or presentation without modifying its automation flags.
/// Parameters: api - store facade; document - locked snapshot; id - project identifier; changes - validated location or presentation fields.
/// Returns: replacement project or None for a missing identifier.
#[pyfunction]
fn project_edit<'p>(
    api: &Obj<'p>,
    document: &Obj<'p>,
    id: &Obj<'p>,
    changes: &Bound<'p, PyDict>,
) -> PyResult<Option<Obj<'p>>> {
    trace!("api=<store> document=<private> id=<private> changes=<private>");
    for (key, _) in changes.iter() {
        if !matches!(
            key.extract::<&str>()?,
            "path" | "workspace" | "name" | "color" | "label"
        ) {
            return Err(PyValueError::new_err("Unknown project field"));
        }
    }
    let result = project(document, id)?
        .map(|row| merge_project(api, document, id, &row, changes))
        .transpose()?;
    trace!("result=<project>");
    Ok(result)
}

/// Rebuild owned fields while preserving account overrides and unknown metadata.
/// Parameters: api - store facade; document - locked snapshot; id - project identifier; row - original record; changes - owned replacements.
/// Returns: project projection used by the editing command.
fn merge_project<'p>(
    api: &Obj<'p>,
    document: &Obj<'p>,
    id: &Obj<'p>,
    row: &Obj<'p>,
    changes: &Bound<'p, PyDict>,
) -> PyResult<Obj<'p>> {
    trace!("api=<store> document=<private> id=<private> row=<project> changes=<private>");
    let copy = row.call_method0("copy")?;
    copy.call_method1("update", (changes,))?;
    // The edit result omits the account override, which stays on the stored record.
    copy.call_method1("pop", ("agent_codex_instance", api.py().None()))?;
    let updated = api.call_method1("_project_from_value", (copy,))?;
    let fields = updated.call_method0("as_dict")?;
    let mut keys = vec!["path", "hidden", "workspace", "vibe", "cannot_one_agent"];
    if changes.contains("label")? {
        keys.push("label");
    }
    let clear =
        [("clear_missing", pyo3::types::PyTuple::new(api.py(), keys)?)].into_py_dict(api.py())?;
    let output = PyList::empty(api.py());
    for item in document.get_item("projects")?.try_iter()? {
        let item = item?;
        if item.get_item("id")?.eq(id)? {
            output.append(api.call_method("_merge_record", (item, &fields), Some(&clear))?)?;
        } else {
            output.append(item)?;
        }
    }
    document.set_item("projects", output)?;
    trace!("result=<project>");
    Ok(updated)
}

/// Update only the launch default, skipping writes for unchanged accounts.
/// Parameters: api - store facade; document - locked snapshot; id - project identifier; account - validated identifier or None.
/// Returns: current project and whether persistence is needed.
#[pyfunction]
fn project_account<'p>(
    api: &Obj<'p>,
    document: &Obj<'p>,
    id: &Obj<'p>,
    account: &Obj,
) -> PyResult<(Option<Obj<'p>>, bool)> {
    trace!("api=<store> document=<private> id=<private> account=<private>");
    let Some(row) = project(document, id)? else {
        trace!("result=None,false");
        return Ok((None, false));
    };
    let changed = !row
        .call_method1("get", ("agent_codex_instance",))?
        .eq(account)?;
    if changed {
        if account.is_none() {
            row.call_method1("pop", ("agent_codex_instance", api.py().None()))?;
        } else {
            row.set_item("agent_codex_instance", account)?;
        }
    }
    let updated = api.call_method1("_project_from_value", (row,))?;
    trace!("result=<project> changed={changed}");
    Ok((Some(updated), changed))
}

/// Retain known tag identifiers once, in assignment order.
/// Parameters: document - locked snapshot; ids - requested tags.
/// Returns: ordered assigned tags.
fn tags<'p>(document: &Obj<'p>, ids: &Obj<'p>) -> PyResult<Bound<'p, PyList>> {
    trace!("document=<private> ids=<tags>");
    let known = PySet::empty(document.py())?;
    for tag in document.get_item("tags")?.try_iter()? {
        known.add(tag?.get_item("id")?)?;
    }
    let ordered = PyList::empty(document.py());
    for id in ids.try_iter()? {
        let id = id?;
        if known.contains(&id)? {
            known.discard(&id)?;
            ordered.append(id)?;
        }
    }
    trace!("result=<tags>");
    Ok(ordered)
}

/// Build the replacement note using the store's field conversion rules.
/// Parameters: api - store facade; target - selected note; key - setting; value - normalized value.
/// Returns: new note entry.
fn changed_note<'p>(
    api: &Obj<'p>,
    target: &Obj<'p>,
    key: &str,
    value: &Obj<'p>,
) -> PyResult<Obj<'p>> {
    trace!("api=<store> target=<note> key={key} value=<private>");
    let data = api.call_method1("asdict", (target,))?;
    match key {
        "agent_transferred" => {
            let system = api.call_method1(
                "_transfer_system_tags",
                (target.getattr("system_tags")?, value),
            )?;
            data.set_item("system_tags", system)?;
            data.set_item(key, value.is_truthy()?)?;
        }
        "daily" => {
            data.set_item(key, value)?;
            if !value.is_truthy()? {
                data.set_item("daily_done_at", api.py().None())?;
            }
        }
        "agent_worktree" if !value.is_truthy()? => data.set_item(key, api.py().None())?,
        "agent_worktree" | "project" | "tags" => data.set_item(key, value)?,
        _ => return Err(PyValueError::new_err("Unknown note setting")),
    }
    let result = api
        .getattr("NoteEntry")?
        .call((), Some(data.downcast::<PyDict>()?))?;
    trace!("result=<note>");
    Ok(result)
}

/// Resolve a visible note before replacing its selected setting.
/// Parameters: api - store facade; store - owner; document - locked snapshot; index - visible position; key - field; value - requested value.
/// Returns: replacement note or None for missing targets.
#[pyfunction]
fn note_setting<'p>(
    api: &Obj<'p>,
    document: &Obj<'p>,
    store: &Obj<'p>,
    index: &Obj<'p>,
    key: &str,
    value: &Obj<'p>,
) -> PyResult<Option<Obj<'p>>> {
    trace!(
        "api=<store> store=<private> document=<private> index={index} key={key} value=<private>"
    );
    if key == "project" && !value.is_none() && project(document, value)?.is_none() {
        trace!("result=None");
        return Ok(None);
    }
    let normalized = if key == "tags" {
        tags(document, value)?.into_any()
    } else {
        value.clone()
    };
    let target = store.call_method1("_entry_at", (document, index))?;
    if target.is_none() {
        trace!("result=None");
        return Ok(None);
    }
    let updated = changed_note(api, &target, key, &normalized)?;
    store.call_method1("_replace", (document, &updated))?;
    trace!("result=<note>");
    Ok(Some(updated))
}

/// Update the first note matching a stable id without consulting browse order.
/// Parameters: api - store facade; rows - current collection; wanted - stable identifier; transferred - transfer state.
/// Returns: replacement note or None for an unknown identifier.
#[pyfunction]
fn note_transfer<'p>(
    api: &Obj<'p>,
    rows: &Obj<'p>,
    wanted: &str,
    transferred: &Obj<'p>,
) -> PyResult<Option<Obj<'p>>> {
    trace!("api=<store> rows=<notes> wanted=<private> transferred={transferred}");
    let mut result = None;
    for (index, item) in rows.try_iter()?.enumerate() {
        let item = item?;
        if !item.is_instance_of::<PyDict>() {
            continue;
        }
        let id = item.call_method1("get", ("id",))?;
        if !id.is_truthy()? || !id.str()?.eq(wanted) {
            continue;
        }
        let target = api.call_method1("_note_entry_from_value", (&item,))?;
        let updated = changed_note(api, &target, "agent_transferred", transferred)?;
        let merged = api.call_method1(
            "_merge_record",
            (item, api.call_method1("asdict", (&updated,))?),
        )?;
        rows.set_item(index, merged)?;
        result = Some(updated);
        break;
    }
    trace!("result=<note>");
    Ok(result)
}

/// Bind document operations to the review extension.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<review>");
    collections::register(module)?;
    module.add_function(wrap_pyfunction!(project_edit, module)?)?;
    module.add_function(wrap_pyfunction!(project_flag, module)?)?;
    module.add_function(wrap_pyfunction!(project_account, module)?)?;
    module.add_function(wrap_pyfunction!(note_setting, module)?)?;
    module.add_function(wrap_pyfunction!(note_transfer, module)?)?;
    trace!("result=None");
    Ok(())
}
