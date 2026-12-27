//! Notes overlay renderers. The facade supplies display constants and external callbacks.
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::{IntoPyDict, PyList, PyString};

type Obj<'py> = Bound<'py, PyAny>;
type Lines<'py> = Bound<'py, PyList>;

mod browse;
mod compose;
mod progress;
mod projects;
mod row;

/// Look up a project for rename and backlog display.
/// Parameters: c - notes controller; id - project key.
/// Returns: matching project when still available.
fn find_project<'py>(c: &Obj<'py>, id: &Obj) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<private> id=<private>");
    let mut found = None;
    for item in c.getattr("_projects")?.try_iter()? {
        let project = item?;
        if project.getattr("id")?.eq(id)? {
            found = Some(project);
            break;
        }
    }
    trace!("result=<private>");
    Ok(found)
}

/// Expose notes renderers to the controller.
/// Parameters: module - native extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=keyboard_review");
    module.add_function(wrap_pyfunction!(projects::render_project_menu, module)?)?;
    module.add_function(wrap_pyfunction!(projects::render_project_config, module)?)?;
    module.add_function(wrap_pyfunction!(projects::render_project_rename, module)?)?;
    module.add_function(wrap_pyfunction!(projects::render_github_activity, module)?)?;
    module.add_function(wrap_pyfunction!(progress::render_project_prompt, module)?)?;
    module.add_function(wrap_pyfunction!(progress::render_project_export, module)?)?;
    module.add_function(wrap_pyfunction!(progress::render_task_split, module)?)?;
    module.add_function(wrap_pyfunction!(
        progress::render_task_split_prompt,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(progress::render_goal_refinement, module)?)?;
    module.add_function(wrap_pyfunction!(progress::render_backlog_review, module)?)?;
    module.add_function(wrap_pyfunction!(compose::render_brain_dump, module)?)?;
    module.add_function(wrap_pyfunction!(compose::render_compose, module)?)?;
    module.add_function(wrap_pyfunction!(browse::render_active_view, module)?)?;
    module.add_function(wrap_pyfunction!(browse::render_view, module)?)?;
    module.add_function(wrap_pyfunction!(browse::render_search_box, module)?)?;
    module.add_function(wrap_pyfunction!(browse::render_completion_footer, module)?)?;
    module.add_function(wrap_pyfunction!(row::render_note_row, module)?)?;
    trace!("result=()");
    Ok(())
}
