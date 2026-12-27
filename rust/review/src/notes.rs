//! Notes overlay renderers. The facade supplies display constants and external callbacks.
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::{IntoPyDict, PyList, PyString};

type Obj<'py> = Bound<'py, PyAny>;
type Lines<'py> = Bound<'py, PyList>;

mod activity;
mod agents;
mod browse;
mod catalog;
mod checkouts;
mod clones;
mod commits;
mod compose;
mod dispatch;
mod menus;
mod progress;
mod projects;
mod row;
mod status;
mod tags;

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
    module.add_function(wrap_pyfunction!(
        dispatch::render_merge_instance_picker,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(dispatch::render_dispatch_prompt, module)?)?;
    module.add_function(wrap_pyfunction!(dispatch::render_group_members, module)?)?;
    module.add_function(wrap_pyfunction!(
        tags::render_tag_markers_for_entry,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(tags::render_tag_menu, module)?)?;
    module.add_function(wrap_pyfunction!(tags::render_tag_config, module)?)?;
    module.add_function(wrap_pyfunction!(clones::render_project_repo, module)?)?;
    module.add_function(wrap_pyfunction!(clones::render_clone_menu, module)?)?;
    module.add_function(wrap_pyfunction!(clones::render_clone_owner, module)?)?;
    module.add_function(wrap_pyfunction!(clones::render_clone_progress, module)?)?;
    module.add_function(wrap_pyfunction!(clones::render_clone_setup, module)?)?;
    module.add_function(wrap_pyfunction!(clones::render_clone_favourites, module)?)?;
    module.add_function(wrap_pyfunction!(checkouts::render_worktree_diff, module)?)?;
    module.add_function(wrap_pyfunction!(checkouts::render_transfer, module)?)?;
    module.add_function(wrap_pyfunction!(checkouts::render_note_worktree, module)?)?;
    module.add_function(wrap_pyfunction!(
        commits::render_unpushed_push_menu,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(commits::render_commit_log, module)?)?;
    module.add_function(wrap_pyfunction!(agents::render_agent_menu, module)?)?;
    module.add_function(wrap_pyfunction!(agents::render_agent_presets, module)?)?;
    module.add_function(wrap_pyfunction!(agents::render_model_catalog, module)?)?;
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
    module.add_function(wrap_pyfunction!(menus::render_text_for_mode, module)?)?;
    module.add_function(wrap_pyfunction!(menus::image_body, module)?)?;
    module.add_function(wrap_pyfunction!(menus::render_retry_prompt, module)?)?;
    module.add_function(wrap_pyfunction!(menus::render_group_config, module)?)?;
    module.add_function(wrap_pyfunction!(menus::render_group_menu, module)?)?;
    module.add_function(wrap_pyfunction!(menus::render_dispatch_skills, module)?)?;
    module.add_function(wrap_pyfunction!(menus::account_picker, module)?)?;
    module.add_function(wrap_pyfunction!(catalog::compose_catalog, module)?)?;
    module.add_function(wrap_pyfunction!(catalog::render_filter, module)?)?;
    module.add_function(wrap_pyfunction!(status::behind_checkout, module)?)?;
    module.add_function(wrap_pyfunction!(status::refresh_behind, module)?)?;
    module.add_function(wrap_pyfunction!(status::repaint_target, module)?)?;
    module.add_function(wrap_pyfunction!(activity::graph_budget, module)?)?;
    module.add_function(wrap_pyfunction!(activity::join_menu, module)?)?;
    module.add_function(wrap_pyfunction!(activity::activity_graph, module)?)?;
    trace!("result=()");
    Ok(())
}

/// Format an optional display field using its screen default.
/// Parameters: value - field to display; fallback - placeholder for empty values.
/// Returns: unescaped display string.
fn display_or(value: &Obj, fallback: &str) -> PyResult<String> {
    trace!("value=<private> fallback={fallback}");
    let text = if value.is_truthy()? {
        value.to_string()
    } else {
        fallback.to_owned()
    };
    trace!("result=<private>");
    Ok(text)
}
