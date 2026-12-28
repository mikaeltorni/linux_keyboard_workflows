//! Determine which notes can move to In Progress and where they launch.
use super::*;

/// Check launch directories against the live filesystem provider.
/// Parameters: api - launch callbacks; path - candidate directory.
/// Returns: whether the directory exists.
pub(super) fn directory(api: &Obj, path: &Obj) -> PyResult<bool> {
    Ok(path.is_truthy()?
        && api
            .getattr("os")?
            .getattr("path")?
            .call_method1("isdir", (path,))?
            .is_truthy()?)
}

/// Prefer assigned WIP, then the main project checkout, then an untagged choice.
/// Parameters: c - controller; api - repository callbacks; entry - note or None.
/// Returns: launch directory.
#[pyfunction]
pub(super) fn notes_resolve_agent_path_for_note<'py>(
    c: &Obj<'py>,
    api: &Obj<'py>,
    entry: &Obj<'py>,
) -> PyResult<Obj<'py>> {
    let event = "notes_mode.py:_resolve_agent_path_for_note";
    let id = if entry.is_none() {
        c.py().None().into_bound(c.py())
    } else {
        entry.getattr("id")?
    };
    if !entry.is_none() {
        let worktree = entry.getattr("agent_worktree")?;
        if directory(api, &worktree)? {
            event!(c,event,"note_id"=>id,"path"=>&worktree,"path_source"=>"agent_worktree");
            return Ok(worktree);
        }
        let project = entry.getattr("project")?;
        if project.is_truthy()? {
            let projects = c.getattr("store")?.call_method0("read_projects")?;
            if let Some((_, row)) = find(&projects, &project)? {
                let path = row.getattr("path")?;
                if directory(api, &path)? {
                    let resolved =
                        api.call_method1("resolve_default_project_checkout", (&path,))?;
                    let os = api.getattr("os")?.getattr("path")?;
                    let source = if api
                        .call_method1("is_under_shared_worktrees_store", (&path,))?
                        .is_truthy()?
                        && !resolved.eq(os.call_method1(
                            "abspath",
                            (os.call_method1("expanduser", (&path,))?,),
                        )?)? {
                        "project_normalized_from_worktree"
                    } else {
                        "project"
                    };
                    event!(c,event,"note_id"=>id,"path"=>&resolved,"path_source"=>source,"project_path"=>path);
                    return Ok(resolved);
                }
            }
        }
    }
    let folder = c.getattr("_agent_untagged_folder")?;
    let (path, source) = if directory(api, &folder)? {
        (folder, "uncategorized_send_folder")
    } else {
        (c.getattr("projects_root")?, "projects_root")
    };
    event!(c,event,"note_id"=>id,"path"=>&path,"path_source"=>source);
    Ok(path)
}

/// Ask the common confirmation gate before any note changes collection.
/// Parameters: c - controller; rows - proposed notes; resume - continuation; id - optional saved identity.
/// Returns: decision when blocked or None.
fn confirm<'py>(
    c: &Obj<'py>,
    rows: &Bound<'py, PyList>,
    resume: &str,
    id: Option<&Obj>,
) -> PyResult<Obj<'py>> {
    let kw = [("resume", resume)].into_py_dict(c.py())?;
    if let Some(id) = id {
        kw.set_item("note_id", id)?;
    }
    c.call_method("_maybe_confirm_cannot_one_agent", (rows,), Some(&kw))
}

/// Promote only marked notes with a repository, then use saved configurations when complete.
/// Parameters: c - controller.
/// Returns: selected launch flow decision.
#[pyfunction]
pub(super) fn notes_send_marked_to_agent<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    let marked = PyList::empty(c.py());
    for index in c.call_method0("_marked_display_indices")?.try_iter()? {
        let row = c.call_method1("_entry_at_unified_index", (index?,))?;
        if !row.is_none() {
            marked.append(row)?;
        }
    }
    if marked.is_empty() || c.getattr("in_progress_store")?.is_none() {
        return swallowed(c);
    }
    let gate = confirm(c, &marked, "send_marked", None)?;
    if !gate.is_none() {
        return Ok(gate);
    }
    let ready = PyList::empty(c.py());
    for row in marked.iter() {
        if c.call_method1("_entry_has_resolvable_repo", (&row,))?
            .is_truthy()?
        {
            ready.append(row.getattr("id")?)?;
        }
    }
    if marked.len() > ready.len() {
        event!(c,"notes_mode.py__multi_send_skip_no_repo","skipped"=>marked.len()-ready.len(),"ready"=>ready.len());
    }
    if ready.is_empty() {
        let first = marked.get_item(0)?;
        c.call_method0("_clear_multi_select")?;
        c.call_method1("_focus_note_id", (first.getattr("id")?,))?;
        return c.call_method0("_enter_agent_menu");
    }
    c.call_method1("_promote_marked_to_in_progress", (&ready,))?;
    let mut entries = vec![];
    for id in ready.iter() {
        let entry = c.call_method1("_entry_by_id", (id,))?;
        if !entry.is_none() {
            entries.push(entry);
        }
    }
    c.call_method0("_clear_multi_select")?;
    if entries.is_empty() {
        paint(c, "view")?;
        return swallowed(c);
    }
    for entry in &entries {
        if !c
            .call_method1("_entry_has_full_agent_config", (entry,))?
            .is_truthy()?
        {
            let ids = PyList::empty(c.py());
            for row in &entries {
                ids.append(row.getattr("id")?)?;
            }
            return c.call_method1("_enter_agent_menu_multi", (ids,));
        }
    }
    for entry in &entries {
        c.call_method1("_instasend_entry", (entry,))?;
    }
    event!(c,"notes_mode.py__multi_send_instasend","count"=>entries.len());
    browse(c)?;
    swallowed(c)
}

/// Keep the row visible after a send or promotion.
/// Parameters: c - controller; index - row to focus; count - optional limit after promotion.
/// Returns: None.
fn focus(c: &Obj, index: usize, count: Option<usize>) -> PyResult<()> {
    let index = count.map_or(index, |n| index.min(n.saturating_sub(1)));
    c.setattr("cursor", index)?;
    let needed = count.map_or(index + 1, |n| n.min(index + 1));
    c.setattr(
        "revealed",
        c.getattr("revealed")?.extract::<usize>()?.max(needed),
    )
}

/// Promote a todo after confirmation and restore the old browse position.
/// Parameters: c - controller.
/// Returns: launch decision.
#[pyfunction]
pub(super) fn notes_promote_todo_to_in_progress_and_agent<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    let index = c
        .getattr("cursor")?
        .extract::<usize>()?
        .min(c.getattr("notes")?.len()?.saturating_sub(1));
    let entry = c.call_method1("_entry_at_unified_index", (index,))?;
    if entry.is_none() {
        return swallowed(c);
    }
    let gate = confirm(
        c,
        &PyList::new(c.py(), [&entry])?,
        "promote_and_agent",
        None,
    )?;
    if !gate.is_none() {
        return Ok(gate);
    }
    if !c
        .call_method1("_entry_has_resolvable_repo", (&entry,))?
        .is_truthy()?
    {
        event!(c,"notes_mode.py__send_skip_promote_no_repo","note_id"=>entry.getattr("id")?,"project"=>text(&entry,"project")?);
        return c.call_method0("_enter_agent_menu");
    }
    let full = c
        .call_method1("_note_has_full_agent_config", (index,))?
        .is_truthy()?;
    if c.call_method0("_promote_todo_to_in_progress")?.is_none() {
        return swallowed(c);
    }
    let result = c.call_method0(if full {
        "_alt_enter_instasend"
    } else {
        "_enter_agent_menu"
    })?;
    focus(c, index, Some(c.getattr("notes")?.len()?))?;
    if c.getattr("mode")?.eq("view")? {
        paint(c, "view")?;
    }
    Ok(result)
}

/// Promote the single note after deferred repository selection.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_promote_agent_send_note_to_in_progress(c: &Obj) -> PyResult<()> {
    let id = c.getattr("_agent_note_id")?;
    if !id.is_truthy()?
        || c.getattr("in_progress_store")?.is_none()
        || c.getattr("_agent_multi_ids")?.is_truthy()?
    {
        return Ok(());
    }
    let source = c.call_method1("_store_for_note_id", (&id,))?;
    if !source.is_none() && !source.is(&c.getattr("in_progress_store")?) {
        event!(c,"notes_mode.py__promote_agent_send_note_to_in_progress","note_id"=>&id);
        c.call_method1(
            "_promote_marked_to_in_progress",
            (PyList::new(c.py(), [id])?,),
        )?;
    }
    Ok(())
}

/// Reopen a saved row and reuse the appropriate send path.
/// Parameters: c - controller; id - stable identity.
/// Returns: routing decision.
#[pyfunction]
pub(super) fn notes_send_saved_note_to_agent<'py>(
    c: &Obj<'py>,
    id: &Obj<'py>,
) -> PyResult<Obj<'py>> {
    let kw = [("from_top", true), ("paginated", false)].into_py_dict(c.py())?;
    c.call_method("enter_view", (), Some(&kw))?;
    let index = c.call_method1("_unified_index_for_note_id", (id,))?;
    if index.is_none() {
        event!(c,"notes_mode.py__send_saved_note_missing","note_id"=>id);
        paint(c, "view")?;
        return swallowed(c);
    }
    focus(c, index.extract()?, None)?;
    let section = c.call_method0("_cursor_section")?;
    event!(c,"notes_mode.py__send_saved_note_to_agent","note_id"=>id,"section"=>&section);
    let entry = c.call_method1("_entry_at_unified_index", (&index,))?;
    if !entry.is_none() {
        let gate = confirm(c, &PyList::new(c.py(), [&entry])?, "send_saved", Some(id))?;
        if !gate.is_none() {
            return Ok(gate);
        }
    }
    if section.eq("todo")? || section.eq("blocked")? {
        c.setattr("_cannot_one_agent_bypass", true)?;
        return c.call_method0("_promote_todo_to_in_progress_and_agent");
    }
    if c.call_method1("_note_has_full_agent_config", (index,))?
        .is_truthy()?
        && c.call_method1("_entry_has_resolvable_repo", (entry,))?
            .is_truthy()?
    {
        return c.call_method0("_alt_enter_instasend");
    }
    c.call_method0("_enter_agent_menu")
}

/// Confirm a folder without changing the note's project.
/// Parameters: c - controller; api - folder chooser.
/// Returns: launch or picker decision.
#[pyfunction]
pub(super) fn notes_send_agent_untagged_to_folder<'py>(
    c: &Obj<'py>,
    api: &Obj<'py>,
) -> PyResult<Obj<'py>> {
    let pending = c.getattr("_pending_agent_untagged")?;
    if pending.is_none() {
        return swallowed(c);
    }
    let mut folder = pending.call_method1("get", ("folder",))?;
    if !folder.is_truthy()? {
        let kw = [("logger", c.getattr("logger")?)].into_py_dict(c.py())?;
        folder = api.getattr("uncategorized_send")?.call_method(
            "pick_and_remember_folder",
            (),
            Some(&kw),
        )?;
        if !folder.is_truthy()? {
            folder = "".into_pyobject(c.py())?.into_any();
        }
        pending.set_item("folder", &folder)?;
    }
    if !folder.is_truthy()? {
        event!(c, "notes_mode.py__agent_untagged_send_no_folder");
        c.call_method0("_show_agent_untagged_confirm_popup")?;
        paint(c, "view")?;
        return swallowed(c);
    }
    let id = pending.get_item("id")?;
    c.setattr("_pending_agent_untagged", c.py().None())?;
    c.call_method0("_hide_confirm_popup")?;
    let entry = c.call_method1("_entry_by_id", (&id,))?;
    if entry.is_none() {
        paint(c, "view")?;
        return swallowed(c);
    }
    c.setattr("_agent_note", entry.getattr("text")?)?;
    c.setattr("_agent_note_id", entry.getattr("id")?)?;
    c.setattr("_agent_projects", PyList::empty(c.py()))?;
    c.setattr("_agent_path", &folder)?;
    c.setattr("_agent_untagged_folder", &folder)?;
    c.setattr("_agent_stage", "cli")?;
    c.setattr("_agent_cursor", 0)?;
    let cli = entry.getattr("agent_harness")?;
    if cli.is_truthy()? {
        c.setattr("_agent_cli", &cli)?;
        let model = entry.getattr("agent_model")?;
        c.setattr(
            "_agent_model_flag",
            c.call_method1("_agent_model_flag_for", (&cli, &model))?,
        )?;
        c.setattr(
            "_agent_effort_flag",
            c.call_method1(
                "_agent_effort_flag_for",
                (&cli, entry.getattr("agent_effort")?),
            )?,
        )?;
        event!(c,"notes_mode.py__send_agent_untagged_instasend","note_id"=>id,"folder"=>folder,"harness"=>cli,"model"=>model);
        return c.call_method0("_launch_agent");
    }
    c.setattr("mode", "agent")?;
    event!(c,"notes_mode.py__send_agent_untagged_to_folder","note_id"=>id,"folder"=>folder);
    paint(c, "agent_menu")?;
    swallowed(c)
}
