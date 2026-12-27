//! Silent hotkey transitions for project confirmations and return screens.
use super::super::input::swallowed;
use super::*;

/// Locate the highlighted row in a nonempty catalog.
/// Parameters: c - controller.
/// Returns: highlighted project.
fn current<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    c.getattr("_projects")?
        .get_item(c.getattr("_project_cursor")?)
}

/// Check that a distinct destination exists.
/// Parameters: c - controller.
/// Returns: whether a merge can start.
fn can_merge(c: &Obj) -> PyResult<bool> {
    let count = c.getattr("_projects")?.len()?;
    if count < 2 {
        event!(c,"notes_mode.py__arm_project_merge_rejected","reason"=>"need_two_projects","project_count"=>count);
    }
    Ok(count >= 2)
}

/// Begin destination selection for a merge.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_arm_project_merge(c: &Obj) -> PyResult<()> {
    if can_merge(c)? {
        let project = current(c)?;
        let pending = PyDict::new(c.py());
        pending.set_item("stage", "pick_dest")?;
        pending.set_item("source_id", project.getattr("id")?)?;
        pending.set_item("source_name", project.getattr("name")?)?;
        c.setattr("_pending_project_merge", pending)?;
        event!(c,"notes_mode.py__arm_project_merge","source_id"=>project.getattr("id")?,"source_name"=>project.getattr("name")?);
    }
    paint(c, "project_menu")
}

/// Return to the unmodified project list.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_cancel_project_merge(c: &Obj) -> PyResult<()> {
    let pending = c.getattr("_pending_project_merge")?;
    if !pending.is_none() {
        event!(c,"notes_mode.py__cancel_project_merge","source_id"=>pending.call_method1("get",("source_id",))?,"dest_id"=>pending.call_method1("get",("dest_id",))?,"stage"=>pending.call_method1("get",("stage",))?);
    }
    c.setattr("_pending_project_merge", c.py().None())?;
    c.call_method0("_hide_confirm_popup")?;
    c.setattr("mode", "project")?;
    paint(c, "project_menu")
}

/// Check a proposed merge destination against the source.
/// Parameters: c - controller; source - source identity; dest - proposed project.
/// Returns: whether confirmation is possible.
fn distinct(c: &Obj, source: &Obj, dest: &Obj) -> PyResult<bool> {
    if dest.getattr("id")?.eq(source)? {
        event!(c,"notes_mode.py__project_merge_dest_is_source","source_id"=>source);
        paint(c, "project_menu")?;
        return Ok(false);
    }
    Ok(true)
}

/// Open merge confirmation for a different destination.
/// Parameters: c - controller.
/// Returns: consumed key or cancellation route.
#[pyfunction]
pub(super) fn notes_pick_project_merge_destination<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    let pending = c.getattr("_pending_project_merge")?;
    if !pending.is_none() && pending.call_method1("get", ("stage",))?.eq("pick_dest")? {
        if !c.getattr("_projects")?.is_truthy()? {
            return c.call_method0("_cancel_project_merge");
        }
        let dest = current(c)?;
        let source = pending.get_item("source_id")?;
        if distinct(c, &source, &dest)? {
            let next = PyDict::new(c.py());
            next.set_item("stage", "confirm")?;
            next.set_item("source_id", &source)?;
            next.set_item("source_name", pending.get_item("source_name")?)?;
            next.set_item("dest_id", dest.getattr("id")?)?;
            next.set_item("dest_name", dest.getattr("name")?)?;
            c.setattr("_pending_project_merge", next)?;
            event!(c,"notes_mode.py__project_merge_confirm_armed","source_id"=>source,"dest_id"=>dest.getattr("id")?);
            c.call_method0("_show_project_merge_confirm_popup")?;
        }
    }
    swallowed(c)
}

/// Start type-name confirmation without mutating notes.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_arm_project_delete(c: &Obj) -> PyResult<()> {
    if c.getattr("_projects")?.is_truthy()? {
        let project = current(c)?;
        let id = project.getattr("id")?;
        let name = project.getattr("name")?;
        c.setattr(
            "_pending_project_delete",
            [("id", &id), ("name", &name)].into_py_dict(c.py())?,
        )?;
        c.getattr("_project_delete_name_editor")?
            .call_method1("reset", ("",))?;
        event!(c,"notes_mode.py__arm_project_delete","project_id"=>id,"name"=>name);
        c.call_method0("_show_project_delete_confirm_popup")?;
    }
    Ok(())
}

/// Render the name confirmation with current input.
/// Parameters: api - facade; c - controller.
/// Returns: message or empty text.
#[pyfunction]
pub(super) fn notes_project_delete_confirmation_line(api: &Obj, c: &Obj) -> PyResult<String> {
    let pending = c.getattr("_pending_project_delete")?;
    if pending.is_none() {
        return Ok(String::new());
    }
    let name = pending.get_item("name")?;
    let typed = c
        .getattr("_project_delete_name_editor")?
        .call_method0("render")?;
    api.call_method1(
        "_join_hint_segments",
        (
            format!("⚠ type project name «{name}» to delete"),
            format!("name: {typed}"),
            "enter-confirm",
            "esc-cancel",
        ),
    )?
    .extract()
}

/// Restore the draft or browse screen.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_leave_project_menu(c: &Obj) -> PyResult<()> {
    let screen = if c.getattr("_project_return")?.eq("compose")? {
        "compose"
    } else {
        "view"
    };
    c.setattr("mode", screen)?;
    paint(c, screen)
}

/// Refresh group membership before browsing.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_leave_group_menu(c: &Obj) -> PyResult<()> {
    c.setattr("_groups", c.getattr("store")?.call_method0("read_groups")?)?;
    c.call_method0("_reload_active_lists")?;
    c.setattr("mode", "view")?;
    paint(c, "view")
}

/// Resume the agent picker after tagging a checkout.
/// Parameters: c - controller; pending - optional project ID.
/// Returns: None.
fn resume_agent(c: &Obj, pending: &Obj) -> PyResult<()> {
    let rows = c.getattr("store")?.call_method0("read_projects")?;
    c.setattr("_agent_projects", &rows)?;
    if pending.is_truthy()? {
        if let Some((_, project)) = find(&rows, pending)? {
            let path = project.getattr("path")?;
            if path.is_truthy()? {
                c.call_method1("_persist_agent_project_pick", (project.getattr("id")?,))?;
                c.setattr("_agent_path", path)?;
                c.call_method0("_promote_agent_send_note_to_in_progress")?;
                c.setattr("_agent_stage", "cli")?;
                c.setattr("_agent_cursor", 0)?;
            }
        }
    }
    c.setattr("mode", "agent")?;
    paint(c, "agent_menu")
}

/// Return from repository selection without another detour.
/// Parameters: c - controller.
/// Returns: consumed key or worktree route.
#[pyfunction]
pub(super) fn notes_leave_project_repo<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    let origin = c.getattr("_repo_return")?;
    let pending = c.getattr("_agent_repo_confirm_after_tag")?;
    c.setattr("_repo_project_id", c.py().None())?;
    c.setattr("_repo_return", "project")?;
    c.setattr("_agent_repo_confirm_after_tag", c.py().None())?;
    if origin.eq("agent")? {
        resume_agent(c, &pending)?;
    } else if origin.eq("worktree")? {
        return c.call_method(
            "_enter_note_worktree",
            (),
            Some(&[("allow_repo_detour", false)].into_py_dict(c.py())?),
        );
    } else {
        c.setattr(
            "_projects",
            c.getattr("store")?.call_method0("read_projects")?,
        )?;
        c.setattr("mode", "project")?;
        paint(c, "project_menu")?;
    }
    swallowed(c)
}

/// Notify the existing coalescing timer on a background cache update.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_on_visibility_cache_update(c: &Obj) -> PyResult<()> {
    c.call_method0("_on_browse_git_cache_update")?;
    Ok(())
}
