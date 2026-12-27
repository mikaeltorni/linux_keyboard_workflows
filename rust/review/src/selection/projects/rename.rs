//! Rename the checkout and preserve its stable notes identity.
use super::*;

/// Validate the rename editor before launching a worker.
/// Parameters: project - resolved project; name - normalized repository name.
/// Returns: optional correction to display.
fn correction(project: Option<&Obj>, name: &Obj) -> PyResult<Option<&'static str>> {
    trace!("project=<private> name=<private>");
    let message = match project {
        Some(row) if name.is_truthy()? => {
            if row.getattr("path")?.is_truthy()? {
                None
            } else {
                Some("Link a repository with R before renaming.")
            }
        }
        _ => Some("Enter a non-empty new name."),
    };
    trace!("result={message:?}");
    Ok(message)
}

/// Start at most one rename for the current editor.
/// Parameters: c - controller; api - facade; update - atomic backup and link callback.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_save_project_rename(c: &Obj, api: &Obj, update: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<facade> update=<callback>");
    let id = c.getattr("_project_rename_id")?;
    let name = api.call_method1(
        "normalize_project_name",
        (c.getattr("_project_rename_editor")?.getattr("buffer")?,),
    )?;
    if !id.is_none() {
        let project = find(&c.getattr("_projects")?, &id)?.map(|(_, r)| r);
        if let Some(message) = correction(project.as_ref(), &name)? {
            c.setattr("_project_rename_status", message)?;
            paint(c, "project_rename")?;
        } else if !c.getattr("_project_rename_running")?.is_truthy()? {
            if let Some(row) = project {
                c.setattr("_project_rename_running", true)?;
                c.setattr("_project_rename_status", "Queued repository rename…")?;
                let path = row.getattr("path")?;
                let old = api.call_method1("Path", (&path,))?.getattr("name")?;
                event!(c,"notes_mode.py__start_project_rename","project_id"=>&id,"old_name"=>&old,"new_name"=>&name,"path"=>&path);
                paint(c, "project_rename")?;
                let work = jobs::partial(c)?.call1((
                    wrap_pyfunction!(rename_worker, c.py())?,
                    c,
                    api,
                    update,
                    id,
                    path,
                    old,
                    name,
                ))?;
                c.call_method1("_project_rename_thread_runner", (work,))?;
            }
        }
    }
    trace!("result=()");
    Ok(())
}

/// Record a service or notes-store failure.
/// Parameters: c - controller; id - project identity; path - new path for link errors; detail - service error.
/// Returns: None.
fn report(c: &Obj, id: &Obj, path: Option<&Obj>, detail: &str) -> PyResult<()> {
    trace!("c=<notes> id=<private> path=<private> detail=<private>");
    let fields = PyDict::new(c.py());
    fields.set_item("project_id", id)?;
    fields.set_item("error", detail)?;
    let event = if let Some(new) = path {
        fields.set_item("new_path", new)?;
        "notes_mode.py:project_rename_link_update_failed"
    } else {
        "notes_mode.py:project_rename_worker_failed"
    };
    c.getattr("logger")?
        .call_method("error", (event,), Some(&fields))?;
    trace!("result=()");
    Ok(())
}

/// Preserve move metadata if updating the notes link failed.
/// Parameters: c - controller; api - facade; update - store transaction; id - stable identity; result - service result.
/// Returns: original result or partial failure.
fn relink<'py>(
    c: &Obj<'py>,
    api: &Obj<'py>,
    update: &Obj<'py>,
    id: &Obj<'py>,
    mut result: Obj<'py>,
) -> PyResult<Obj<'py>> {
    trace!("c=<notes> api=<facade> update=<callback> id=<private> result=<private>");
    if result.getattr("success")?.is_truthy()? {
        let path = result.getattr("new_path")?;
        let saved = match update.call1((c, id, &path)) {
            Ok(saved) => !saved.is_none(),
            Err(err) if err.is_instance_of::<PyException>(c.py()) => {
                report(c, id, Some(&path), &err.value(c.py()).str()?.to_string())?;
                false
            }
            Err(err) => return Err(err),
        };
        if !saved {
            let fields = PyDict::new(c.py());
            for key in [
                "primary_branch",
                "commit",
                "files_changed",
                "replacements",
                "new_path",
            ] {
                fields.set_item(key, result.getattr(key)?)?;
            }
            let message =
                format!("Repository moved to {path}, but its Notes link could not be updated.");
            result = api.call_method(
                "ProjectRenameResult",
                (
                    false,
                    "store_error",
                    message,
                    result.getattr("old_name")?,
                    result.getattr("new_name")?,
                ),
                Some(&fields),
            )?;
        }
    }
    trace!("result=<rename result>");
    Ok(result)
}

/// Move the repository and post its final state to the input loop.
/// Parameters: c - controller; api - facade; update - store transaction; id - project identity; path - checkout; old - original name; name - new name.
/// Returns: None.
#[pyfunction]
fn rename_worker<'py>(
    c: &Obj<'py>,
    api: &Obj<'py>,
    update: &Obj<'py>,
    id: &Obj<'py>,
    path: &Obj<'py>,
    old: &Obj<'py>,
    name: &Obj<'py>,
) -> PyResult<()> {
    trace!("c=<notes> api=<facade> update=<callback> id=<private> path=<private> old=<private> name=<private>");
    let result = match c
        .getattr("project_rename_service")?
        .call_method1("rename", (path, name))
        .and_then(|result| relink(c, api, update, id, result))
    {
        Ok(result) => result,
        Err(err) if err.is_instance_of::<PyException>(c.py()) => {
            let detail = err.value(c.py()).str()?.to_string();
            report(c, id, None, &detail)?;
            api.call_method1("ProjectRenameResult", (false, "error", detail, old, name))?
        }
        Err(err) => return Err(err),
    };
    jobs::notes_queue_progress(c, "rename", &result)?;
    trace!("result=()");
    Ok(())
}
