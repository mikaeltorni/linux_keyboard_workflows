//! Coordinate workspace modes and external browse integrations.
use super::{open::first_page, Obj};
use keyboard_workflows::trace;
use pyo3::{
    exceptions::{PyException, PyOSError, PyValueError},
    prelude::*,
    types::{IntoPyDict, PyDict, PyList, PySet},
};

/// Enable or suppress overlay updates when supported.
/// Parameters: c - controller; resume - enable updates.
/// Returns: None.
#[pyfunction]
fn overlay_updates(c: &Obj, resume: bool) -> PyResult<()> {
    trace!("c=<notes> resume={resume}");
    let method = if resume {
        "resume_browse_updates"
    } else {
        "suppress_browse_updates"
    };
    let overlay = c.getattr("overlay")?;
    if overlay.hasattr(method)? {
        let action = overlay.getattr(method)?;
        if !action.is_none() {
            action.call0()?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Suspend the list for an external editor or restore it after failure.
/// Parameters: c - controller; restore - return after failure.
/// Returns: None.
#[pyfunction]
fn external_browse(c: &Obj, restore: bool) -> PyResult<()> {
    trace!("c=<notes> restore={restore}");
    if restore {
        if c.getattr("_external_edit_suspended_browse")?.is_truthy()? {
            c.setattr("_external_edit_suspended_browse", false)?;
            c.setattr("active", true)?;
            c.call_method0("_resume_browse_overlay")?;
            c.getattr("logger")?
                .call_method1("info", ("notes_mode.py:external_edit_restore",))?;
        }
    } else {
        c.setattr("_external_edit_suspended_browse", true)?;
        c.call_method0("_suppress_browse_overlay")?;
        c.getattr("overlay")?.call_method0("hide")?;
        c.setattr("active", false)?;
        c.getattr("logger")?
            .call_method1("info", ("notes_mode.py:external_edit_suspend",))?;
    }
    trace!("result=()");
    Ok(())
}

/// Query the active workspace through the configured provider.
/// Parameters: c - controller; api - browse module.
/// Returns: workspace number or None.
fn current<'py>(c: &Obj<'py>, api: &Obj<'py>) -> PyResult<Obj<'py>> {
    trace!("c=<notes> api=<browse>");
    let ws = api.call_method(
        "current_workspace",
        (),
        Some(&[("logger", c.getattr("logger")?)].into_py_dict(c.py())?),
    )?;
    trace!("result={ws}");
    Ok(ws)
}

/// Read the selected workspace's optional board binding.
/// Parameters: c - controller; api - browse module; workspace - explicit number or None.
/// Returns: binding or None.
#[pyfunction]
fn board_binding<'py>(
    c: &Obj<'py>,
    api: &Obj<'py>,
    workspace: Obj<'py>,
) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> api=<browse> workspace={workspace}");
    let ws = if workspace.is_none() {
        current(c, api)?
    } else {
        workspace
    };
    if ws.is_none() {
        trace!("result=None");
        return Ok(None);
    }
    let result = match api.call_method1("binding_for_workspace", (ws,)) {
        Ok(binding) => Some(binding),
        Err(err) if err.is_instance_of::<PyException>(c.py()) => {
            c.getattr("logger")?.call_method1(
                "debug",
                ("notes_mode.py:trello_binding_failed %s", err.value(c.py())),
            )?;
            None
        }
        Err(err) => return Err(err),
    };
    trace!("result=<optional binding>");
    Ok(result)
}

/// Resolve project membership for a workspace.
/// Parameters: c - controller; ws - workspace number; include - allow untagged notes.
/// Returns: matching project identities.
fn projects<'py>(c: &Obj<'py>, ws: &Obj<'py>, include: bool) -> PyResult<Obj<'py>> {
    trace!("c=<notes> ws={ws} include={include}");
    let result = c.call_method(
        "_workspace_project_ids",
        (ws,),
        Some(&[("include_unprojected", include)].into_py_dict(c.py())?),
    )?;
    trace!("result=<identities>");
    Ok(result)
}

/// Convert the board snapshot using the first assigned project.
/// Parameters: c - controller; api - browse module; done - completed cards.
/// Returns: note rows.
#[pyfunction]
fn board_rows<'py>(c: &Obj<'py>, api: &Obj<'py>, done: bool) -> PyResult<Obj<'py>> {
    trace!("c=<notes> api=<browse> done={done}");
    let empty = PyList::empty(c.py()).into_any();
    if !c.hasattr("_session_workspace")? {
        trace!("result=[]");
        return Ok(empty);
    }
    let ws = c.getattr("_session_workspace")?;
    if ws.is_none() {
        trace!("result=[]");
        return Ok(empty);
    }
    let binding = c.call_method1("_trello_binding", (&ws,))?;
    if binding.is_none() {
        trace!("result=[]");
        return Ok(empty);
    }
    let sync = api.getattr("trello_sync")?;
    let snapshot = sync.call_method1("snapshot_for_workspace", (binding,))?;
    let assigned = c
        .py()
        .import("builtins")?
        .getattr("sorted")?
        .call1((projects(c, &ws, false)?,))?;
    let args = PyDict::new(c.py());
    let project = if assigned.is_truthy()? {
        Some(assigned.get_item(0)?)
    } else {
        None
    };
    args.set_item("project_id", project)?;
    args.set_item("done", done)?;
    let result = sync.call_method("entries_for_snapshot", (snapshot,), Some(&args))?;
    trace!("result=<notes>");
    Ok(result)
}

/// Read or persist per-workspace options with compatibility for older stores.
/// Parameters: c - controller; write - save current choices.
/// Returns: loaded mapping or None after a write.
#[pyfunction]
fn workspace_modes<'py>(c: &Obj<'py>, write: bool) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> write={write}");
    let store = c.getattr("store")?;
    let key = if write {
        "write_workspace_filter_modes"
    } else {
        "read_workspace_filter_modes"
    };
    let mut result = if write {
        None
    } else {
        Some(PyDict::new(c.py()).into_any())
    };
    if store.hasattr(key)? {
        let action = store.getattr(key)?;
        if !action.is_none() {
            let call = if write {
                action.call1((c.getattr("_workspace_filter_modes")?,))
            } else {
                action
                    .call0()
                    .and_then(|rows| c.py().import("builtins")?.getattr("dict")?.call1((rows,)))
            };
            match call {
                Ok(value) if !write => result = Some(value),
                Ok(_) => {}
                Err(err)
                    if err.is_instance_of::<PyOSError>(c.py())
                        || err.is_instance_of::<PyValueError>(c.py()) =>
                {
                    let event = if write {
                        "notes_mode.py__persist_workspace_filter_modes"
                    } else {
                        "notes_mode.py__load_persisted_workspace_filter_modes"
                    };
                    event!(c,event,"error"=>err.value(c.py()).str()?);
                }
                Err(err) => return Err(err),
            }
        }
    }
    trace!("result=<optional modes>");
    Ok(result)
}

/// Apply active or disabled workspace settings.
/// Parameters: c - controller; ws - current workspace; choice - optional inclusion of untagged notes; toggle - explicit key action.
/// Returns: None.
fn apply<'py>(c: &Obj<'py>, ws: &Obj<'py>, choice: Option<bool>, toggle: bool) -> PyResult<()> {
    trace!("c=<notes> ws={ws} choice={choice:?} toggle={toggle}");
    c.setattr("_workspace_filter_active", choice.is_some())?;
    c.setattr(
        "_workspace_filter_include_unprojected",
        choice.unwrap_or(false),
    )?;
    c.setattr("_workspace_filter_workspace", choice.map(|_| ws))?;
    if let Some(include) = choice {
        let ids = projects(c, ws, include)?;
        c.setattr("_workspace_filter", &ids)?;
        let key = if toggle {
            "notes_mode.py__workspace_filter_on"
        } else {
            "notes_mode.py__refresh_workspace_filter"
        };
        event!(c,key,"workspace"=>ws,"project_ids"=>c.py().import("builtins")?.getattr("sorted")?.call1((ids,))?,"include_unprojected"=>include);
    } else {
        c.setattr("_workspace_filter", PySet::empty(c.py())?)?;
    }
    trace!("result=()");
    Ok(())
}

/// Refresh or toggle the current workspace filter, keeping board filters enabled.
/// Parameters: c - controller; api - browse module; toggle - selected inclusion flag or None on refresh.
/// Returns: None.
#[pyfunction(signature=(c,api,toggle=None))]
fn workspace_filter<'py>(c: &Obj<'py>, api: &Obj<'py>, toggle: Option<bool>) -> PyResult<()> {
    trace!("c=<notes> api=<browse> toggle={toggle:?}");
    let ws = current(c, api)?;
    let modes = c.getattr("_workspace_filter_modes")?;
    if let Some(include) = toggle {
        if ws.is_none() {
            event!(c, "notes_mode.py__workspace_filter_no_workspace");
        } else {
            let bound = !c.call_method1("_trello_binding", (&ws,))?.is_none();
            if !bound && modes.call_method1("get", (&ws,))?.eq(include)? {
                modes.del_item(&ws)?;
                apply(c, &ws, None, true)?;
                event!(c,"notes_mode.py__workspace_filter_off","workspace"=>&ws,"include_unprojected"=>include);
            } else {
                modes.set_item(&ws, include)?;
                apply(c, &ws, Some(include), true)?;
            }
            c.call_method0("_persist_workspace_filter_modes")?;
            c.setattr("mode", "view")?;
            c.call_method0("_reload_active_lists")?;
            first_page(c, api.getattr("PAGE_SIZE")?.extract()?, true)?;
        }
        c.getattr("overlay")?
            .call_method1("update", (c.call_method0("_render_view")?,))?;
    } else {
        c.setattr("_session_workspace", &ws)?;
        if ws.is_none() {
            if modes.is_truthy()? {
                event!(c, "notes_mode.py__workspace_filter_lost_workspace");
            }
        } else if !modes.contains(&ws)? && !c.call_method1("_trello_binding", (&ws,))?.is_none() {
            modes.set_item(&ws, false)?;
            event!(c,"notes_mode.py__workspace_filter_forced_trello","workspace"=>&ws);
        }
        let choice = if ws.is_none() {
            None
        } else {
            modes.call_method1("get", (&ws,))?.extract()?
        };
        apply(c, &ws, choice, false)?;
    }
    trace!("result=()");
    Ok(())
}

/// Move the current workspace's running notes to the front, preserving order.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
fn pin_workspace(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    c.setattr("_workspace_top_count", 0)?;
    if c.getattr("_workspace_filter_active")?.is_truthy()?
        || !c.getattr("in_progress_entries")?.is_truthy()?
    {
        trace!("result=()");
        return Ok(());
    }
    let ws = c.getattr("_session_workspace")?;
    if ws.is_none() {
        event!(c, "notes_mode.py__workspace_top_no_workspace");
        trace!("result=()");
        return Ok(());
    }
    let ids = projects(c, &ws, false)?;
    let top = PyList::empty(c.py());
    let rest = PyList::empty(c.py());
    for row in c.getattr("in_progress_entries")?.try_iter()? {
        let row = row?;
        let id = row.getattr("project")?;
        if ids.contains(&id)? && !id.eq(c.getattr("_WORKSPACE_FILTER_MATCH_NOTHING")?)? {
            top.append(row)?;
        } else {
            rest.append(row)?;
        }
    }
    if !top.is_empty() && !rest.is_empty() {
        c.setattr(
            "in_progress_entries",
            top.call_method1("__add__", (&rest,))?,
        )?;
        c.setattr("_workspace_top_count", top.len())?;
        event!(c,"notes_mode.py__workspace_top_pinned","workspace"=>ws,"pinned"=>top.len(),"rest"=>rest.len());
    }
    trace!("result=()");
    Ok(())
}

/// Register workspace operations.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(overlay_updates, module)?)?;
    module.add_function(wrap_pyfunction!(external_browse, module)?)?;
    module.add_function(wrap_pyfunction!(board_binding, module)?)?;
    module.add_function(wrap_pyfunction!(board_rows, module)?)?;
    module.add_function(wrap_pyfunction!(workspace_modes, module)?)?;
    module.add_function(wrap_pyfunction!(workspace_filter, module)?)?;
    module.add_function(wrap_pyfunction!(pin_workspace, module)?)?;
    trace!("result=()");
    Ok(())
}
