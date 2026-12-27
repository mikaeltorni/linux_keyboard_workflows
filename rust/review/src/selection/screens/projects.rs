//! Repository selection, transfer and read-only project screens.
use super::*;
use pyo3::types::PySet;

/// Resolve the selected project from the latest store snapshot.
/// Parameters: c - controller; id - project identity.
/// Returns: optional project.
fn project<'py>(c: &Obj<'py>, id: &Obj) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> id=<private>");
    let rows = c.getattr("store")?.call_method0("read_projects")?;
    let result = find(&rows, id)?.map(|(_, entry)| entry);
    trace!("result=<optional project>");
    Ok(result)
}

/// Select the tagged checkout in the repository picker.
/// Parameters: c - controller; api - discovery facade; id - project identity; origin - return screen.
/// Returns: None.
pub(super) fn repo(c: &Obj, api: &Obj, id: &Obj, origin: &str) -> PyResult<()> {
    trace!("c=<notes> api=<screens> id=<private> origin={origin}");
    c.setattr("_repo_return", origin)?;
    c.setattr("_repo_project_id", id)?;
    let root = c.getattr("projects_root")?;
    let choices = api.call_method1("discover_git_repos", (&root,))?;
    c.setattr("_repo_choices", &choices)?;
    let mut cursor = 0usize;
    if let Some(row) = project(c, id)? {
        let path = row.getattr("path")?;
        if path.is_truthy()? {
            let relative = api
                .getattr("os")?
                .getattr("path")?
                .call_method1("relpath", (path, root))?;
            if choices.contains(&relative)? {
                cursor = choices.call_method1("index", (relative,))?.extract()?;
            }
        }
    }
    c.setattr("_repo_cursor", cursor)?;
    c.setattr("mode", "project_repo")?;
    event!(c,"notes_mode.py__enter_project_repo","project_id"=>id,"repos"=>choices.len()?);
    paint(c, "project_repo")?;
    trace!("result=()");
    Ok(())
}

/// Begin an asynchronous history read for a tagged project.
/// Parameters: c - controller; id - project identity.
/// Returns: None.
pub(super) fn commits(c: &Obj, id: &Obj) -> PyResult<()> {
    trace!("c=<notes> id=<private>");
    let row = project(c, id)?;
    c.setattr("_commit_log_project_id", id)?;
    let mut path = None;
    if let Some(row) = row {
        c.setattr("_commit_log_project_name", row.getattr("name")?)?;
        let value = row.getattr("path")?;
        if value.is_truthy()? {
            path = Some(value);
        }
    } else {
        c.setattr("_commit_log_project_name", "(project)")?;
    }
    if let Some(value) = &path {
        c.setattr("_commit_log_repo_path", value)?;
    } else {
        c.setattr("_commit_log_repo_path", "")?;
    }
    c.setattr("_commit_log", c.py().None())?;
    c.setattr("_commit_log_cursor", 0)?;
    c.setattr("_commit_log_pending", false)?;
    c.setattr("_commit_log_message", "")?;
    c.setattr("mode", "commit_log")?;
    if path.is_some() {
        c.call_method0("_start_commit_log_read")?;
    } else {
        c.setattr(
            "_commit_log_message",
            "no repo tagged — press R in the project menu",
        )?;
    }
    event!(c,"notes_mode.py__enter_commit_log","project_id"=>id,"repo"=>path);
    paint(c, "commit_log")?;
    trace!("result=()");
    Ok(())
}

/// Open the worktree breakdown without a project filter.
/// Parameters: c - controller.
/// Returns: None.
pub(super) fn diff(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    c.setattr("_worktree_diff_cursor", 0)?;
    c.setattr("_worktree_diff_filter", PySet::empty(c.py())?)?;
    c.setattr("_worktree_diff_page", 0)?;
    c.setattr("mode", "worktree_diff")?;
    c.call_method0("_collect_worktree_diff_rows")?;
    let fields = [("checkouts", c.getattr("_worktree_diff_rows")?.len()?)].into_py_dict(c.py())?;
    c.getattr("logger")?.call_method(
        "info",
        ("notes_mode.py:enter_worktree_diff_menu",),
        Some(&fields),
    )?;
    paint(c, "worktree_diff")?;
    trace!("result=()");
    Ok(())
}

/// Restore the selected checkout when the project has a repository.
/// Parameters: c - controller; api - discovery facade; row - selected note; project - optional project; transfer - use transfer wording.
/// Returns: None.
fn choices(c: &Obj, api: &Obj, row: &Obj, project: &Obj, transfer: bool) -> PyResult<()> {
    trace!("c=<notes> api=<screens> row=<note> project=<private> transfer={transfer}");
    if project.is_none() {
        let action = if transfer {
            "transferring"
        } else {
            "assigning a worktree"
        };
        c.setattr(
            "_worktree_message",
            format!("note has no project — tag one (P) before {action}"),
        )?;
    } else if !project.getattr("path")?.is_truthy()? {
        c.setattr(
            "_worktree_message",
            format!(
                "project {} has no tagged repo — tag one (P → R)",
                project.getattr("name")?
            ),
        )?;
    } else {
        let path = project.getattr("path")?;
        let rows = api.call_method1("list_repo_worktrees", (&path,))?;
        c.setattr("_worktree_choices", &rows)?;
        if !rows.is_truthy()? {
            c.setattr(
                "_worktree_message",
                format!("no git worktrees found for {path}"),
            )?;
        } else if row.getattr("agent_worktree")?.is_truthy()? {
            for (i, choice) in rows.try_iter()?.enumerate() {
                if choice?.get_item(0)?.eq(row.getattr("agent_worktree")?)? {
                    c.setattr("_worktree_cursor", i)?;
                    break;
                }
            }
        }
    }
    trace!("result=()");
    Ok(())
}

/// Open checkout assignment or transfer, allowing one detour for setup.
/// Parameters: c - controller; api - discovery facade; transfer - initialize transfer; detour - offer repository setup.
/// Returns: optional decision from the repository picker.
pub(super) fn worktrees<'py>(
    c: &Obj<'py>,
    api: &Obj,
    transfer: bool,
    detour: bool,
) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> api=<screens> transfer={transfer} detour={detour}");
    let row = c.call_method1("_entry_at_unified_index", (c.getattr("cursor")?,))?;
    if row.is_none() {
        trace!("result=None");
        return Ok(None);
    }
    let section = if transfer {
        Some(c.call_method0("_cursor_section")?)
    } else {
        None
    };
    let project = c.call_method(
        "_project_for_entry",
        (&row,),
        Some(&[("refresh", true)].into_py_dict(c.py())?),
    )?;
    if let Some(section) = &section {
        c.setattr("_transfer_note_id", row.getattr("id")?)?;
        c.setattr("_transfer_section", section)?;
        c.setattr("_transfer_compact", false)?;
        c.setattr("_transfer_message", c.py().None())?;
        c.setattr("_transfer_token_estimate", 0)?;
        c.setattr("_transfer_transcript_preview", c.py().None())?;
        c.getattr("_transfer_editor")?
            .call_method1("reset", ("",))?;
    }
    c.setattr("_worktree_choices", PyList::empty(c.py()))?;
    c.setattr("_worktree_cursor", 0)?;
    c.setattr("_worktree_message", c.py().None())?;
    if detour && !transfer && !project.is_none() && !project.getattr("path")?.is_truthy()? {
        let id = project.getattr("id")?;
        event!(c,"notes_mode.py__worktree_needs_repo","project_id"=>&id);
        let result = c.call_method(
            "_enter_project_repo",
            (id,),
            Some(&[("return_to", "worktree")].into_py_dict(c.py())?),
        )?;
        trace!("result=<decision>");
        return Ok(Some(result));
    }
    choices(c, api, &row, &project, transfer)?;
    let count = c.getattr("_worktree_choices")?.len()?;
    if let Some(section) = section {
        if section.eq("in_progress")? {
            c.call_method0("_refresh_transfer_token_estimate_from_prompt")?;
        }
        c.setattr("mode", "transfer")?;
        event!(c,"notes_mode.py__enter_transfer_mode","note_id"=>row.getattr("id")?,"section"=>section,"worktrees"=>count);
        paint(c, "transfer")?;
    } else {
        c.setattr("mode", "worktree")?;
        event!(c,"notes_mode.py__enter_note_worktree","note_id"=>row.getattr("id")?,"worktrees"=>count);
        paint(c, "note_worktree")?;
    }
    trace!("result=None");
    Ok(None)
}
