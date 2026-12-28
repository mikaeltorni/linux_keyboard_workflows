//! Prepare the agent selection or retry prompt, without launching a process.
use super::super::dates::selected;
use super::*;

/// Arm retry for an in-progress row with a saved harness.
/// Parameters: c - controller.
/// Returns: None.
pub(super) fn retry(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    if c.getattr("notes")?.is_truthy()? && c.call_method0("_cursor_section")?.eq("in_progress")? {
        if let Some((row, _)) = selected(c)? {
            let id = row.getattr("id")?;
            if row.getattr("agent_harness")?.is_truthy()? {
                c.setattr("_retry_note_id", &id)?;
                c.getattr("_retry_editor")?.call_method1("reset", ("",))?;
                c.setattr("mode", "retry_prompt")?;
                event!(c,"notes_mode.py__retry_prompt_opened","note_id"=>id);
                paint(c, "retry_prompt")?;
            } else {
                event!(c,"notes_mode.py__retry_prompt_skipped","note_id"=>id,"reason"=>"no_agent_config");
            }
        }
    }
    trace!("result=()");
    Ok(())
}

/// Clear choices shared by each launch source.
/// Parameters: c - controller.
/// Returns: None.
pub(super) fn reset(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    c.call_method0("_clear_agent_config_state")?;
    for key in ["_agent_cli", "_agent_model_flag", "_agent_effort_flag"] {
        c.setattr(key, c.py().None())?;
    }
    c.setattr("_agent_cursor", 0)?;
    trace!("result=()");
    Ok(())
}

/// Set the first picker stage and optional target folder.
/// Parameters: c - controller; stage - first menu; path - optional repository path.
/// Returns: None.
pub(super) fn start(c: &Obj, stage: &str, path: Option<&Obj>) -> PyResult<()> {
    trace!("c=<notes> stage={stage} path=<private>");
    c.setattr("_agent_path", path)?;
    c.setattr("_agent_untagged_folder", c.py().None())?;
    c.setattr("_agent_stage", stage)?;
    c.setattr("mode", "agent")?;
    trace!("result=()");
    Ok(())
}

/// Open a shared picker for promoted notes.
/// Parameters: c - controller; ids - note identities.
/// Returns: None.
pub(super) fn multi(c: &Obj, ids: &Obj) -> PyResult<()> {
    trace!("c=<notes> ids=<private>");
    let count = ids.len()?;
    c.setattr(
        "_agent_multi_ids",
        c.py().import("builtins")?.getattr("list")?.call1((ids,))?,
    )?;
    c.setattr("_agent_note", format!("{count} selected notes"))?;
    c.setattr("_agent_note_id", ids.get_item(0)?)?;
    reset(c)?;
    start(c, "cli", None)?;
    event!(c,"notes_mode.py__enter_agent_menu_multi","count"=>count);
    paint(c, "agent_menu")?;
    trace!("result=()");
    Ok(())
}

/// Return a selected checkout row only for an in-range cursor.
/// Parameters: c - controller.
/// Returns: optional diff row.
fn checkout_row<'py>(c: &Obj<'py>) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes>");
    let rows = c.getattr("_worktree_diff_rows")?;
    let i = c.getattr("_worktree_diff_cursor")?.extract::<isize>()?;
    let result = if (0..rows.len()? as isize).contains(&i) {
        Some(rows.get_item(i)?)
    } else {
        None
    };
    trace!("result=<optional checkout>");
    Ok(result)
}

/// Start a picker from a checkout or explain why it is unavailable.
/// Parameters: c - controller; api - prompt provider.
/// Returns: None.
pub(super) fn checkout(c: &Obj, api: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<screens>");
    let Some(row) = checkout_row(c)? else {
        trace!("result=()");
        return Ok(());
    };
    let entry = row.getattr("entry")?;
    if entry.is_none() || !entry.getattr("path")?.is_truthy()? {
        event!(c, "notes_mode.py:worktree_agent_no_checkout");
        warn(c, "⚠ No checkout on this row")?;
        trace!("result=()");
        return Ok(());
    }
    let path = entry.getattr("path")?;
    reset(c)?;
    c.setattr("_agent_worktree_launch", &path)?;
    c.setattr(
        "_agent_note",
        api.call_method1("_worktree_agent_prompt", (&path,))?,
    )?;
    c.setattr("_agent_note_id", c.py().None())?;
    c.setattr("_agent_multi_ids", PyList::empty(c.py()))?;
    c.setattr("_agent_projects", PyList::empty(c.py()))?;
    start(c, "cli", Some(&path))?;
    event!(c,"notes_mode.py:worktree_agent_menu_opened","path"=>path);
    paint(c, "agent_menu")?;
    trace!("result=()");
    Ok(())
}

/// Center an unavailable-target explanation.
/// Parameters: c - controller; text - fixed warning.
/// Returns: None.
fn warn(c: &Obj, text: &str) -> PyResult<()> {
    trace!("c=<notes> text={text}");
    c.getattr("overlay")?.call_method(
        "show",
        (text,),
        Some(&[("centered", true)].into_py_dict(c.py())?),
    )?;
    trace!("result=()");
    Ok(())
}

/// Offer the configured folder for an untagged note.
/// Parameters: c - controller; api - folder provider; row - selected note.
/// Returns: None.
fn untagged(c: &Obj, api: &Obj, row: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<screens> row=<note>");
    let text = row.getattr("text")?;
    let pending = PyDict::new(c.py());
    pending.set_item("id", row.getattr("id")?)?;
    if text.len()? <= 60 {
        pending.set_item("preview", text)?;
    } else {
        pending.set_item(
            "preview",
            format!(
                "{}…",
                text.get_item(pyo3::types::PySlice::new(c.py(), 0, 57, 1))?
            ),
        )?;
    }
    let folder = api.getattr("uncategorized_send")?.call_method(
        "resolve_uncategorized_folder",
        (),
        Some(&[("logger", c.getattr("logger")?)].into_py_dict(c.py())?),
    )?;
    if folder.is_truthy()? {
        pending.set_item("folder", &folder)?;
    } else {
        pending.set_item("folder", "")?;
    }
    c.setattr("_pending_agent_untagged", pending)?;
    event!(c,"notes_mode.py__arm_agent_untagged_confirm","note_id"=>row.getattr("id")?,"folder"=>folder);
    c.call_method0("_show_agent_untagged_confirm_popup")?;
    paint(c, "view")?;
    trace!("result=()");
    Ok(())
}

/// Resolve the note's project before opening the picker.
/// Parameters: c - controller; api - folder provider.
/// Returns: None.
pub(super) fn single(c: &Obj, api: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<screens>");
    let index = c
        .getattr("cursor")?
        .extract::<isize>()?
        .min(c.getattr("notes")?.len()?.saturating_sub(1) as isize);
    let row = c.call_method1("_entry_at_unified_index", (index,))?;
    if row.is_none() {
        trace!("result=()");
        return Ok(());
    }
    let projects = c.getattr("store")?.call_method0("read_projects")?;
    let project = find(&projects, &row.getattr("project")?)?;
    c.setattr("_agent_note", row.getattr("text")?)?;
    c.setattr("_agent_note_id", row.getattr("id")?)?;
    c.setattr("_agent_multi_ids", PyList::empty(c.py()))?;
    reset(c)?;
    if let Some((_, project)) = project {
        let path = project.getattr("path")?;
        if path.is_truthy()? {
            c.setattr("_agent_projects", PyList::empty(c.py()))?;
            start(c, "cli", Some(&path))?;
            event!(c,"notes_mode.py__enter_agent_menu","project"=>project.getattr("id")?,"path"=>path);
        } else {
            event!(c,"notes_mode.py__enter_agent_menu_no_repo","project"=>row.getattr("project")?);
            c.setattr("_agent_projects", projects)?;
            start(c, "project", None)?;
        }
        paint(c, "agent_menu")?;
    } else if projects.is_truthy()? {
        untagged(c, api, &row)?;
    } else {
        paint(c, "view")?;
        warn(c, "⚠ No projects yet — add one in the project menu (p)")?;
    }
    trace!("result=()");
    Ok(())
}
