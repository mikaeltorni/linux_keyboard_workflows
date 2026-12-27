//! Resolve cached worktree counts and choose the current repaint target.
use super::*;
use pyo3::types::{PyDict, PyTuple};

/// Read optional controller data without suppressing callback errors.
/// Parameters: c - controller or entry; name - field name.
/// Returns: value or Python None.
pub(super) fn optional<'py>(c: &Obj<'py>, name: &str) -> PyResult<Obj<'py>> {
    trace!("c=<private> name={name}");
    let result = match c.getattr(name) {
        Ok(value) => value,
        Err(error) if error.is_instance_of::<pyo3::exceptions::PyAttributeError>(c.py()) => {
            c.py().None().into_bound(c.py())
        }
        Err(error) => return Err(error),
    };
    trace!("result=<private>");
    Ok(result)
}

/// Resolve the checkout in order of worktree, session, title and project.
/// Parameters: c - controller; entry - note; paths - project paths.
/// Returns: checkout path or None.
#[pyfunction]
pub fn behind_checkout<'py>(
    c: &Obj<'py>,
    entry: &Obj<'py>,
    paths: &Obj<'py>,
) -> PyResult<Obj<'py>> {
    trace!("c=<private> entry=<private> paths=<private>");
    let mut result = entry.getattr("agent_worktree")?;
    if !result.is_truthy()? {
        result = c.call_method1("_session_checkout_for_note", (entry.getattr("id")?,))?;
    }
    if !result.is_truthy()? {
        let project = optional(entry, "project")?;
        let path = if project.is_truthy()? {
            paths.call_method1("get", (project,))?
        } else {
            paths.call_method1("get", ("",))?
        };
        let path = if path.is_truthy()? {
            path
        } else {
            c.py().None().into_bound(c.py())
        };
        result = c.call_method1("_published_title_checkout", (entry, &path))?;
        if !result.is_truthy()? {
            result = path;
        }
    }
    trace!("result=<private>");
    Ok(result)
}

/// Read each unique visible checkout once and normalize the badge scale.
/// Parameters: c - controller with filtered in-progress entries.
/// Returns: None.
#[pyfunction]
pub fn refresh_behind(c: &Obj) -> PyResult<()> {
    trace!("c=<private>");
    let cache = optional(c, "_worktree_behind_cache")?;
    let entries = optional(c, "in_progress_entries")?;
    let counts = PyDict::new(c.py());
    let mut max_count = 0usize;
    if !cache.is_none() && entries.is_truthy()? {
        let projects = PyDict::new(c.py());
        for project in c.getattr("_projects")?.try_iter()? {
            let project = project?;
            let path = project.getattr("path")?;
            let value = if path.is_truthy()? {
                path.call_method0("strip")?.to_string()
            } else {
                String::new()
            };
            projects.set_item(project.getattr("id")?, value)?;
        }
        let checkouts = PyDict::new(c.py());
        for entry in entries.try_iter()? {
            let entry = entry?;
            let path = c.call_method1("_behind_checkout_for_entry", (&entry, &projects))?;
            if !path.is_none() {
                checkouts.set_item(entry.getattr("id")?, path)?;
            }
        }
        let unique = PyDict::new(c.py());
        for (_, path) in checkouts.iter() {
            unique.set_item(path, c.py().None())?;
        }
        let paths = PyTuple::new(c.py(), unique.keys().iter())?;
        cache.call_method1("prime", (&paths,))?;
        for path in paths.iter() {
            unique.set_item(&path, cache.call_method1("peek", (&path,))?)?;
        }
        for (id, path) in checkouts.iter() {
            let count = unique.as_any().get_item(path)?;
            if count.is_truthy()? {
                max_count = max_count.max(count.extract::<usize>()?);
                counts.set_item(id, count)?;
            }
        }
    }
    c.setattr("_behind_by_note_id", counts)?;
    c.setattr("_behind_scale_max", max_count)?;
    trace!("result=()");
    Ok(())
}

/// Choose the screen that may accept a cache refresh.
/// Parameters: c - controller.
/// Returns: project or browse target, or None for inactive screens.
#[pyfunction]
pub fn repaint_target(c: &Obj) -> PyResult<Option<&'static str>> {
    trace!("c=<private>");
    let result = if !c.getattr("active")?.is_truthy()? {
        None
    } else if c.getattr("mode")?.eq("project")? {
        Some("project")
    } else if c.getattr("list_kind")?.eq("active")?
        && matches!(
            c.getattr("mode")?.extract::<String>()?.as_str(),
            "view" | "search"
        )
    {
        Some("browse")
    } else {
        None
    };
    trace!("result={result:?}");
    Ok(result)
}
