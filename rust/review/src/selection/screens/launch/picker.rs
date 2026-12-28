//! Confirm launches and move between skill, project and provider screens.
use super::*;

/// Cancel the unsaved skill selection.
/// Parameters: c - notes controller.
/// Returns: consumed key.
#[pyfunction]
pub(super) fn notes_cancel_dispatch_skills<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    event!(c,"notes_mode.py__cancel_dispatch_skills","note_id"=>text(c,"_dispatch_skill_note_id")?,"discarded"=>snapshot(&c.getattr("_dispatch_skill_picked")?)?);
    c.setattr("_dispatch_skill_note_id", c.py().None())?;
    c.setattr("_dispatch_skill_picked", PyList::empty(c.py()))?;
    browse(c)?;
    swallowed(c)
}

/// Forget the pending dispatch run.
/// Parameters: c - notes controller.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_clear_dispatch_prompt(c: &Obj) -> PyResult<()> {
    c.setattr("_dispatch_prompt_stage", c.py().None())?;
    for field in [
        "_dispatch_prompt_catalog",
        "_dispatch_prompt_skills",
        "_dispatch_prompt_rows",
        "_dispatch_prompt_projects",
    ] {
        c.setattr(field, PyList::empty(c.py()))?;
    }
    c.setattr("_dispatch_prompt_scoped", false)?;
    c.setattr("_dispatch_prompt_cursor", 0)?;
    c.getattr("_dispatch_prompt_editor")?
        .call_method1("reset", ("",))?;
    Ok(())
}

/// Count the active choices.
/// Parameters: c - notes controller.
/// Returns: number of selectable rows.
#[pyfunction]
pub(super) fn notes_dispatch_prompt_row_count(c: &Obj) -> PyResult<usize> {
    choices(c)?.0.len()
}

/// Select the highlighted row when the selection is empty.
/// Parameters: c - controller; field - active selection.
/// Returns: whether a row is now selected.
fn selected(c: &Obj, field: &str) -> PyResult<bool> {
    if !c.getattr(field)?.is_truthy()? {
        c.call_method0("_toggle_dispatch_prompt_row")?;
    }
    c.getattr(field)?.is_truthy()
}

/// Advance a valid dispatch selection into the shared harness picker.
/// Parameters: c - notes controller.
/// Returns: consumed key.
#[pyfunction]
pub(super) fn notes_advance_dispatch_prompt<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    if c.getattr("_dispatch_prompt_stage")?.eq("skills")? {
        if !selected(c, "_dispatch_prompt_skills")? {
            return swallowed(c);
        }
        if !c.getattr("_dispatch_prompt_scoped")?.is_truthy()? {
            c.setattr("_dispatch_prompt_stage", "projects")?;
            c.setattr("_dispatch_prompt_cursor", 0)?;
            paint(c, "dispatch_prompt")?;
            return swallowed(c);
        }
    }
    if !selected(c, "_dispatch_prompt_projects")? {
        return swallowed(c);
    }
    let count = c.getattr("_dispatch_prompt_projects")?.len()?;
    event!(c,"notes_mode.py__dispatch_prompt_confirmed","skills"=>snapshot(&c.getattr("_dispatch_prompt_skills")?)?,"projects"=>count,"context"=>c.getattr("_dispatch_prompt_editor")?.getattr("buffer")?.call_method0("strip")?.len()?);
    c.setattr("_dispatch_prompt_stage", "launch")?;
    c.setattr("_agent_multi_ids", PyList::empty(c.py()))?;
    c.setattr("_agent_note", format!("dispatch run · {count} projects"))?;
    c.setattr("_agent_note_id", c.py().None())?;
    agents::reset(c)?;
    c.setattr("_agent_projects", PyList::empty(c.py()))?;
    agents::start(c, "cli", None)?;
    paint(c, "agent_menu")?;
    swallowed(c)
}

/// Apply the one-shot override or prompt for marked notes.
/// Parameters: c - controller; entries - proposed notes; resume - continuation; note_id - saved note.
/// Returns: consumed key when confirmation is needed or None.
#[pyfunction]
pub(super) fn notes_maybe_confirm_cannot_one_agent<'py>(
    c: &Obj<'py>,
    entries: &Obj,
    resume: &str,
    note_id: &Obj,
) -> PyResult<Obj<'py>> {
    if c.getattr("_cannot_one_agent_bypass")?.is_truthy()? {
        c.setattr("_cannot_one_agent_bypass", false)?;
        return Ok(c.py().None().into_bound(c.py()));
    }
    let mut marked = Vec::new();
    for row in entries.try_iter()? {
        let row = row?;
        if c.call_method1("_effective_cannot_one_agent", (&row,))?
            .is_truthy()?
        {
            marked.push(row);
        }
    }
    let Some(first) = marked.first() else {
        return Ok(c.py().None().into_bound(c.py()));
    };
    let mut preview = if first.is_none() {
        String::new()
    } else {
        text(first, "text")?
    };
    if preview.chars().count() > 40 {
        preview = preview.chars().take(37).chain(['…']).collect();
    }
    let pending = PyDict::new(c.py());
    pending.set_item("preview", preview)?;
    pending.set_item("resume", resume)?;
    pending.set_item("note_id", note_id)?;
    c.setattr("_pending_cannot_one_agent", pending)?;
    let id = if note_id.is_truthy()? {
        note_id.extract()?
    } else if first.is_none() {
        String::new()
    } else {
        text(first, "id")?
    };
    event!(c,"notes_mode.py__arm_cannot_one_agent_confirm","resume"=>resume,"note_id"=>id,"marked_count"=>marked.len());
    c.call_method0("_show_cannot_one_agent_confirm_popup")?;
    if c.getattr("active")?.is_truthy()? {
        paint(c, "view")?;
    }
    swallowed(c)
}

/// Replace the chosen folder only after the chooser succeeds.
/// Parameters: c - controller; api - launch callbacks.
/// Returns: consumed key.
#[pyfunction]
pub(super) fn notes_change_agent_untagged_folder<'py>(
    c: &Obj<'py>,
    api: &Obj,
) -> PyResult<Obj<'py>> {
    let pending = c.getattr("_pending_agent_untagged")?;
    if !pending.is_none() {
        let start = pending.call_method1("get", ("folder",))?;
        let kw = PyDict::new(c.py());
        kw.set_item("start", start.is_truthy()?.then_some(start))?;
        kw.set_item("logger", c.getattr("logger")?)?;
        let chosen = api.getattr("uncategorized_send")?.call_method(
            "pick_and_remember_folder",
            (),
            Some(&kw),
        )?;
        if !chosen.is_none() {
            pending.set_item("folder", &chosen)?;
        }
        event!(c,"notes_mode.py__change_agent_untagged_folder","folder"=>&chosen,"cancelled"=>chosen.is_none());
        c.call_method0("_show_agent_untagged_confirm_popup")?;
        paint(c, "view")?;
    }
    swallowed(c)
}

/// Render the pending override or folder confirmation.
/// Parameters: c - controller; api - hint formatter; folder - whether choosing a folder.
/// Returns: formatted hint.
#[pyfunction]
pub(super) fn notes_launch_hint<'py>(c: &Obj, api: &Obj<'py>, folder: bool) -> PyResult<Obj<'py>> {
    if folder {
        let pending = c.getattr("_pending_agent_untagged")?;
        let preview = pending.get_item("preview")?;
        let path = pending.call_method1("get", ("folder",))?;
        let path = if path.is_truthy()? {
            path.str()?.to_string()
        } else {
            "choose a folder".into()
        };
        return api.call_method1(
            "_join_hint_segments",
            (
                format!("⚠ send «{preview}» to an uncategorized project?"),
                format!("→ {path}"),
                "enter-pick project",
                "alt+enter-send here",
                "alt+r-change folder",
                "esc-cancel",
            ),
        );
    }
    let pending = c.getattr("_pending_cannot_one_agent")?;
    let mut preview = "this note".to_string();
    if pending.is_truthy()? {
        let value = pending.call_method1("get", ("preview",))?;
        if value.is_truthy()? {
            preview = value.str()?.to_string();
        }
    }
    api.call_method1(
        "_join_hint_segments",
        (
            format!(
                "⚠ «{preview}» was marked as not doable with one agent — really send to an agent?"
            ),
            "enter-confirm",
            "esc-cancel",
        ),
    )
}

/// Show the corresponding popup only while its confirmation is pending.
/// Parameters: c - controller; folder - whether this is an untagged note.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_show_launch_popup(c: &Obj, folder: bool) -> PyResult<()> {
    let (pending, line) = if folder {
        (
            "_pending_agent_untagged",
            "_agent_untagged_confirmation_line",
        )
    } else {
        (
            "_pending_cannot_one_agent",
            "_cannot_one_agent_confirmation_line",
        )
    };
    if !c.getattr("confirm_overlay")?.is_none() && !c.getattr(pending)?.is_none() {
        c.call_method1("_show_confirmation_popup", (c.call_method0(line)?,))?;
    }
    Ok(())
}

/// Persist dispatch choices by stable note identity.
/// Parameters: c - controller.
/// Returns: consumed key.
#[pyfunction]
pub(super) fn notes_save_dispatch_skills<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    let store = c.getattr("store")?;
    let id = c.getattr("_dispatch_skill_note_id")?;
    if let Some((index, _)) = find(&store.call_method0("read_entries_sorted")?, &id)? {
        let picked = c.getattr("_dispatch_skill_picked")?;
        store.call_method1("set_dispatch_skills_at", (index, &picked))?;
        event!(c,"notes_mode.py__save_dispatch_skills","note_id"=>text(c,"_dispatch_skill_note_id")?,"picked"=>snapshot(&picked)?);
    }
    c.setattr("_dispatch_skill_note_id", c.py().None())?;
    c.setattr("mode", "view")?;
    c.call_method0("_reload_active_lists")?;
    paint(c, "view")?;
    swallowed(c)
}

/// Resolve the current dispatch catalog and selection.
/// Parameters: c - controller.
/// Returns: rows, selected values and key attribute.
fn choices<'py>(c: &Obj<'py>) -> PyResult<(Obj<'py>, Obj<'py>, &'static str)> {
    if c.getattr("_dispatch_prompt_stage")?.eq("projects")? {
        Ok((
            c.getattr("_dispatch_prompt_rows")?,
            c.getattr("_dispatch_prompt_projects")?,
            "id",
        ))
    } else {
        Ok((
            c.getattr("_dispatch_prompt_catalog")?,
            c.getattr("_dispatch_prompt_skills")?,
            "name",
        ))
    }
}

/// Toggle a skill or project while preserving selection order.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_toggle_dispatch_prompt_row(c: &Obj) -> PyResult<()> {
    let (rows, picked, field) = choices(c)?;
    if !rows.is_truthy()? {
        return Ok(());
    }
    let key = rows
        .get_item(c.getattr("_dispatch_prompt_cursor")?)?
        .getattr(field)?;
    if key.is_truthy()? {
        let action = if picked.contains(&key)? {
            "remove"
        } else {
            "append"
        };
        picked.call_method1(action, (&key,))?;
        event!(c,"notes_mode.py__toggle_dispatch_prompt_row","stage"=>text(c,"_dispatch_prompt_stage")?,"row"=>key,"picked"=>picked.len()?);
    }
    Ok(())
}
