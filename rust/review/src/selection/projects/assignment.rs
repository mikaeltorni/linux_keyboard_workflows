//! Assignment paths run synchronously on the silent keyboard thread.
use super::super::{dates::selected, goals::marked_rows, paste::cursor};
use super::*;

/// Resolve a shortcut against the current catalog.
/// Parameters: c - controller; slot - zero-based shortcut.
/// Returns: optional project ID.
fn slot_id<'py>(c: &Obj<'py>, slot: isize) -> PyResult<Option<Obj<'py>>> {
    let projects = c.getattr("store")?.call_method0("read_projects")?;
    if slot >= projects.len()? as isize {
        return Ok(None);
    }
    Ok(Some(projects.get_item(slot)?.getattr("id")?))
}

/// Toggle the supplied project against the current tag.
/// Parameters: current - previous tag; id - selected project.
/// Returns: replacement tag.
fn toggle<'py>(current: &Obj, id: Obj<'py>) -> PyResult<Obj<'py>> {
    Ok(if current.eq(&id)? {
        id.py().None().into_bound(id.py())
    } else {
        id
    })
}

/// Open a sweep and prevent project cycling from repeating the previous action.
/// Parameters: c - controller; source - store to batch; cycle - cycling key when applicable.
/// Returns: None.
fn begin(c: &Obj, source: &Obj, cycle: Option<i64>) -> PyResult<()> {
    source.call_method0("begin_sync_batch")?;
    c.setattr("_sweep_batch_open", true)?;
    if let Some(code) = cycle {
        c.setattr("_sweep_code", code)?;
        c.setattr("_sweep_action", c.py().None())?;
    }
    Ok(())
}

/// Resolve each marked identity against its own current sorted store.
/// Parameters: c - controller; id - new project; slot - optional shortcut; cycle - direction and held key.
/// Returns: whether marks handled the assignment.
fn multi(c: &Obj, id: &Obj, slot: Option<isize>, cycle: Option<(i64, i64)>) -> PyResult<bool> {
    let ids = marked_rows(c)?
        .iter()
        .map(|r| r.getattr("id"))
        .collect::<PyResult<Vec<_>>>()?;
    if ids.is_empty() {
        return Ok(false);
    }
    if slot.is_some() || cycle.is_some() {
        begin(c, &c.getattr("store")?, cycle.map(|(_, code)| code))?;
    }
    for note in &ids {
        let source = c.call_method1("_store_for_note_id", (note,))?;
        if source.is_none() {
            continue;
        }
        if let Some((index, _)) = find(&source.call_method0("read_entries_sorted")?, note)? {
            source.call_method1("set_project_at", (index, id))?;
        }
    }
    if let Some(slot) = slot {
        event!(c,"notes_mode.py__assign_project_by_slot_multi","count"=>ids.len(),"slot"=>slot,"project_id"=>id);
    } else if let Some((direction, _)) = cycle {
        event!(c,"notes_mode.py__cycle_selected_project_multi","count"=>ids.len(),"direction"=>direction,"project_id"=>id);
    } else {
        event!(c,"notes_mode.py__assign_project_multi","count"=>ids.len(),"project_id"=>id);
    }
    c.call_method0("_reload_preserving_selection")?;
    if slot.is_some() || cycle.is_some() {
        paint(c, "view")?;
    }
    Ok(true)
}

/// Assign through the menu, respecting drafts and marked notes.
/// Parameters: c - controller; id - optional tag.
/// Returns: route from leaving the menu.
#[pyfunction]
pub(super) fn notes_assign_project<'py>(c: &Obj<'py>, id: &Obj) -> PyResult<Obj<'py>> {
    event!(c,"notes_mode.py__assign_project","project_id"=>id);
    if c.getattr("_project_return")?.eq("compose")? {
        c.setattr("_compose_project", id)?;
    } else if let Some(index) = cursor(c, &c.getattr("notes")?)? {
        if !multi(c, id, None, None)? {
            c.call_method0("_active_store_for_cursor")?.call_method1(
                "set_project_at",
                (c.call_method1("_store_index", (index,))?, id),
            )?;
            c.call_method0("_reload_preserving_selection")?;
        }
    }
    c.call_method0("_leave_project_menu")
}

/// Keep a cleared note visible under the active project filter.
/// Parameters: api - facade; c - controller; id - replacement tag; target - selected note; slot - shortcut.
/// Returns: whether the edit can proceed.
fn visible(api: &Obj, c: &Obj, id: &Obj, target: &Obj, slot: isize) -> PyResult<bool> {
    if id.is_none() {
        let filter = c.getattr("_project_filter")?;
        if filter.is_truthy()?
            && !api
                .call_method1("_matches_or_dimension", (c.py().None(), &filter))?
                .is_truthy()?
        {
            event!(c,"notes_mode.py__refuse_project_clear_would_hide","note_id"=>target.getattr("id")?,"slot"=>slot,"project_filter"=>c.py().import("builtins")?.call_method1("sorted",(filter,))?);
            return Ok(false);
        }
    }
    Ok(true)
}

/// Apply a keyboard assignment and restore the same note.
/// Parameters: c - controller; target - selected note; index - display row; id - replacement tag; code - held key; cycle - cycle rather than repeat a slot.
/// Returns: None.
fn assign_one(
    c: &Obj,
    target: &Obj,
    index: isize,
    id: &Obj,
    code: i64,
    cycle: bool,
) -> PyResult<()> {
    let source = c.call_method0("_active_store_for_cursor")?;
    begin(c, &source, cycle.then_some(code))?;
    source.call_method1(
        "set_project_at",
        (c.call_method1("_store_index", (index,))?, id),
    )?;
    if !cycle {
        c.setattr("_sweep_code", code)?;
        c.setattr("_sweep_action", ("project", id))?;
    }
    c.call_method1("_reload_active_selection", (target.getattr("id")?,))?;
    paint(c, "view")
}

/// Toggle the selected shortcut or apply it to all marks.
/// Parameters: api - facade; c - controller; slot - shortcut; code - held key.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_assign_project_by_slot(
    api: &Obj,
    c: &Obj,
    slot: isize,
    code: i64,
) -> PyResult<()> {
    if !c.getattr("notes")?.is_truthy()? {
        return Ok(());
    }
    let Some(id) = slot_id(c, slot)? else {
        return Ok(());
    };
    if multi(c, &id, Some(slot), None)? {
        return Ok(());
    }
    let Some((target, index)) = selected(c)? else {
        return Ok(());
    };
    let next = toggle(&target.getattr("project")?, id)?;
    if visible(api, c, &next, &target, slot)? {
        event!(c,"notes_mode.py__assign_project_by_slot","note_id"=>target.getattr("id")?,"slot"=>slot,"project_id"=>&next);
        assign_one(c, &target, index, &next, code, false)?;
    }
    Ok(())
}

/// Apply a quick tag to the draft.
/// Parameters: c - controller; slot - shortcut.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_assign_compose_project_by_slot(c: &Obj, slot: isize) -> PyResult<()> {
    if let Some(id) = slot_id(c, slot)? {
        let next = toggle(&c.getattr("_compose_project")?, id)?;
        c.setattr("_compose_project", &next)?;
        event!(c,"notes_mode.py__assign_compose_project_by_slot","slot"=>slot,"project_id"=>next);
        paint(c, "compose")?;
    }
    Ok(())
}

/// Select the first project assigned to the active workspace.
/// Parameters: c - controller.
/// Returns: optional project ID.
#[pyfunction]
pub(super) fn notes_default_workspace_project<'py>(c: &Obj<'py>) -> PyResult<Option<Obj<'py>>> {
    if c.getattr("_workspace_filter_active")?.is_truthy()? {
        let ws = c.getattr("_workspace_filter_workspace")?;
        if !ws.is_none() {
            for row in c
                .getattr("store")?
                .call_method0("read_projects")?
                .try_iter()?
            {
                let row = row?;
                if row.getattr("workspace")?.eq(&ws)? {
                    return Ok(Some(row.getattr("id")?));
                }
            }
        }
    }
    Ok(None)
}

/// Advance the draft tag.
/// Parameters: c - controller; direction - signed step.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_cycle_compose_project(c: &Obj, direction: i64) -> PyResult<()> {
    let id = c.call_method1(
        "_step_project_cycle",
        (c.getattr("_compose_project")?, direction),
    )?;
    if !id.is_none() {
        c.setattr("_compose_project", &id)?;
        event!(c,"notes_mode.py__cycle_compose_project","direction"=>direction,"project_id"=>id);
        paint(c, "compose")?;
    }
    Ok(())
}

/// Advance all marks or the single selection from its current tag.
/// Parameters: c - controller; direction - signed step; code - held key.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_cycle_selected_project(c: &Obj, direction: i64, code: i64) -> PyResult<()> {
    let Some((target, index)) = selected(c)? else {
        return Ok(());
    };
    let id = c.call_method1(
        "_step_project_cycle",
        (target.getattr("project")?, direction),
    )?;
    if !id.is_none() && !multi(c, &id, None, Some((direction, code)))? {
        event!(c,"notes_mode.py__cycle_selected_project","note_id"=>target.getattr("id")?,"direction"=>direction,"project_id"=>&id);
        assign_one(c, &target, index, &id, code, true)?;
    }
    Ok(())
}
