//! Keep draft filter sets independent from applied and persisted selections.
use super::Obj;
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{PyDict, PySet},
};

pub(super) const FIELDS: [(&str, &str); 6] = [
    ("projects", "_project_filter"),
    ("groups", "_group_filter"),
    ("tags", "_tag_filter"),
    ("harness", "_harness_filter"),
    ("model", "_model_filter"),
    ("effort", "_effort_filter"),
];

/// Read the applied choices as a mapping, optionally copying each set.
/// Parameters: c - controller; copy - isolate the draft.
/// Returns: category mapping.
fn snapshot<'py>(c: &Obj<'py>, copy: bool) -> PyResult<Bound<'py, PyDict>> {
    trace!("c=<notes> copy={copy}");
    let result = PyDict::new(c.py());
    for (key, field) in FIELDS {
        let value = c.getattr(field)?;
        result.set_item(
            key,
            if copy {
                value.call_method0("copy")?
            } else {
                value
            },
        )?;
    }
    trace!("result=<filters>");
    Ok(result)
}

/// Record applied choices in the controller's existing diagnostic event.
/// Parameters: c - controller; event - transition name.
/// Returns: None.
fn record(c: &Obj, event: &str) -> PyResult<()> {
    trace!("c=<notes> event={event}");
    let sorted = c.py().import("builtins")?.getattr("sorted")?;
    let fields = PyDict::new(c.py());
    for (key, field) in FIELDS {
        fields.set_item(key, sorted.call1((c.getattr(field)?,))?)?;
    }
    c.call_method("log_entry", (event,), Some(&fields))?;
    trace!("result=()");
    Ok(())
}

/// Promote draft choices or restore applied filters from storage.
/// Parameters: c - controller; load - read the store instead of the draft.
/// Returns: None.
#[pyfunction]
fn commit_filters(c: &Obj, load: bool) -> PyResult<()> {
    trace!("c=<notes> load={load}");
    let source = if load {
        c.getattr("store")?
            .call_method0("read_browse_filters")?
            .call_method0("as_sets")?
    } else {
        c.getattr("_filter_draft")?
    };
    for (key, field) in FIELDS {
        let values = source.get_item(key)?;
        c.setattr(
            field,
            if load {
                values
            } else {
                values.call_method0("copy")?
            },
        )?;
    }
    if load {
        record(c, "notes_mode.py__load_applied_filters_from_store")?;
    }
    trace!("result=()");
    Ok(())
}

/// Persist the applied choices through the existing note store.
/// Parameters: c - controller; state - filter state class.
/// Returns: None.
#[pyfunction]
fn persist_filters(c: &Obj, state: &Obj) -> PyResult<()> {
    trace!("c=<notes> state=<filter class>");
    let value = state.call_method1("from_sets", (snapshot(c, false)?,))?;
    c.getattr("store")?
        .call_method1("write_browse_filters", (value,))?;
    trace!("result=()");
    Ok(())
}

/// Start an independent draft from either the active choices or empty sets.
/// Parameters: c - controller; clear - discard all choices.
/// Returns: None.
#[pyfunction]
fn begin_filters(c: &Obj, clear: bool) -> PyResult<()> {
    trace!("c=<notes> clear={clear}");
    let draft = if clear {
        let empty = PyDict::new(c.py());
        for (key, _) in FIELDS {
            empty.set_item(key, PySet::empty(c.py())?)?;
        }
        empty
    } else {
        snapshot(c, true)?
    };
    c.setattr("_filter_draft", draft)?;
    trace!("result=()");
    Ok(())
}

/// Resolve the mutable selection for a filter dimension.
/// Parameters: c - controller; category - dimension; draft - read pending choices.
/// Returns: selected IDs.
#[pyfunction]
pub(super) fn filter_set<'py>(c: &Obj<'py>, category: &str, draft: bool) -> PyResult<Obj<'py>> {
    trace!("c=<notes> category={category} draft={draft}");
    let result = if draft {
        c.getattr("_filter_draft")?.get_item(category)?
    } else {
        snapshot(c, false)?.into_any().get_item(category)?
    };
    trace!("result=<filters>");
    Ok(result)
}

/// Replace one filter set without retaining its caller's mutable reference.
/// Parameters: c - controller; category - dimension; values - selected IDs; draft - target pending choices.
/// Returns: None.
#[pyfunction]
fn replace_filter(c: &Obj, category: &str, values: &Obj, draft: bool) -> PyResult<()> {
    trace!("c=<notes> category={category} values=<filters> draft={draft}");
    let copy = c
        .py()
        .import("builtins")?
        .getattr("set")?
        .call1((values,))?;
    if draft {
        c.getattr("_filter_draft")?.set_item(category, copy)?;
    } else if let Some((_, field)) = FIELDS.iter().find(|(key, _)| *key == category) {
        c.setattr(*field, copy)?;
    }
    trace!("result=()");
    Ok(())
}

/// Toggle, force or clear a draft selection.
/// Parameters: c - controller; category - dimension; id - selected ID; kind - row type; ensure - keep selected.
/// Returns: None.
#[pyfunction]
fn toggle_filter(c: &Obj, category: &str, id: &Obj, kind: &str, ensure: bool) -> PyResult<()> {
    trace!("c=<notes> category={category} id=<private> kind={kind} ensure={ensure}");
    if kind == "clear" {
        replace_filter(c, category, &PySet::empty(c.py())?.into_any(), true)?;
    } else {
        let active = filter_set(c, category, true)?;
        let method = if active.contains(id)? && !ensure {
            "discard"
        } else {
            "add"
        };
        active.call_method1(method, (id,))?;
    }
    trace!("result=()");
    Ok(())
}

/// Reload filter choices before editing or committing a menu.
/// Parameters: c - controller.
/// Returns: None.
pub(super) fn reload_choices(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    for (field, method) in [
        ("_projects", "read_projects"),
        ("_groups", "read_groups"),
        ("_tags", "read_tags"),
    ] {
        c.setattr(field, c.getattr("store")?.call_method0(method)?)?;
    }
    trace!("result=()");
    Ok(())
}

/// Commit the menu and restore the active list to its first page.
/// Parameters: c - controller; page - page size.
/// Returns: None.
#[pyfunction]
fn apply_filters(c: &Obj, page: usize) -> PyResult<()> {
    trace!("c=<notes> page={page}");
    c.call_method0("_commit_filter_draft")?;
    reload_choices(c)?;
    c.call_method0("_persist_applied_filters")?;
    record(c, "notes_mode.py__apply_filters")?;
    c.setattr("mode", "view")?;
    c.setattr("list_kind", "active")?;
    c.call_method0("_reload_active_lists")?;
    super::open::first_page(c, page, true)?;
    c.getattr("overlay")?
        .call_method1("update", (c.call_method0("_render_view")?,))?;
    trace!("result=()");
    Ok(())
}

/// Register filter transitions.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(commit_filters, module)?)?;
    module.add_function(wrap_pyfunction!(persist_filters, module)?)?;
    module.add_function(wrap_pyfunction!(begin_filters, module)?)?;
    module.add_function(wrap_pyfunction!(filter_set, module)?)?;
    module.add_function(wrap_pyfunction!(replace_filter, module)?)?;
    module.add_function(wrap_pyfunction!(toggle_filter, module)?)?;
    module.add_function(wrap_pyfunction!(apply_filters, module)?)?;
    trace!("result=()");
    Ok(())
}
