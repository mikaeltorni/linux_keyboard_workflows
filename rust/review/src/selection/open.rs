//! Open note collections and initialize editor state.
use super::Obj;
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyList},
};

/// Begin a sync batch only on first entry.
/// Parameters: c - notes controller.
/// Returns: None.
pub(super) fn begin(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    if !c.getattr("active")?.is_truthy()? {
        c.getattr("store")?.call_method0("begin_sync_batch")?;
    }
    trace!("result=()");
    Ok(())
}

/// Show the centered overlay before its initial render.
/// Parameters: c - controller; color - overlay color.
/// Returns: None.
pub(super) fn show(c: &Obj, color: &Obj) -> PyResult<()> {
    trace!("c=<notes> color={color:?}");
    let overlay = c.getattr("overlay")?;
    overlay.call_method1("set_color", (color,))?;
    overlay.call_method(
        "show",
        ("",),
        Some(&[("centered", true)].into_py_dict(c.py())?),
    )?;
    trace!("result=()");
    Ok(())
}

/// Paint a list and synchronize the daily box.
/// Parameters: c - notes controller.
/// Returns: None.
fn paint(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    c.getattr("overlay")?
        .call_method1("update", (c.call_method0("_render_view")?,))?;
    c.call_method0("_refresh_daily_box")?;
    trace!("result=()");
    Ok(())
}

/// Initialize active browsing before background Git decoration.
/// Parameters: c - controller; top - select first row; paginated - limit initial rows; page - page size; color - overlay color; direction - timeline direction; hours - time span.
/// Returns: count of visible notes before pagination.
#[pyfunction]
fn open_active(
    c: &Obj,
    top: bool,
    paginated: bool,
    page: usize,
    color: &Obj,
    direction: &Obj,
    hours: &Obj,
) -> PyResult<usize> {
    trace!("c=<notes> top={top} paginated={paginated} page={page} color={color:?} direction={direction:?} hours={hours:?}");
    begin(c)?;
    c.setattr("mode", "view")?;
    c.setattr("list_kind", "active")?;
    c.call_method0("_clear_browse_move_hold_state")?;
    for (field, method) in [
        ("_projects", "read_projects"),
        ("_tags", "read_tags"),
        ("_groups", "read_groups"),
    ] {
        c.setattr(field, c.getattr("store")?.call_method0(method)?)?;
    }
    for method in [
        "_load_applied_filters_from_store",
        "_refresh_workspace_filter",
        "_reload_active_lists",
    ] {
        c.call_method0(method)?;
    }
    c.setattr("active", true)?;
    c.setattr("paginated", paginated)?;
    let total = first_page(c, page, top)?;
    c.call_method0("_focus_note_for_current_window")?;
    c.call_method0("_resume_browse_overlay")?;
    show(c, color)?;
    c.setattr("_timeline_direction", direction)?;
    c.setattr("_timeline_hours", hours)?;
    c.setattr("_timeline_user_cycled", false)?;
    c.call_method0("_refresh_event_timeline")?;
    paint(c)?;
    c.call_method0("_prefetch_unpushed_overview")?;
    trace!("result={total}");
    Ok(total)
}

/// Clear editor metadata and restore an available local draft.
/// Parameters: c - notes controller.
/// Returns: None.
fn reset(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    let editor = c.getattr("_editor")?;
    editor.call_method1("reset", ("",))?;
    for field in [
        "_editing_store",
        "_editing_index",
        "_compose_priority",
        "_compose_agent_harness",
        "_compose_agent_model",
        "_compose_agent_effort",
        "_deadline_value",
        "_notify_before_value",
        "_event_value",
        "_compose_time_focus",
    ] {
        c.setattr(field, c.py().None())?;
    }
    for field in [
        "_compose_pinned",
        "_compose_daily",
        "_compose_night_mode",
        "_compose_cannot_one_agent",
        "_todo_quick",
        "_brain_dump",
    ] {
        c.setattr(field, false)?;
    }
    c.setattr(
        "_compose_project",
        c.call_method0("_default_workspace_project")?,
    )?;
    for field in ["_deadline_field", "_notify_before_field", "_event_field"] {
        c.setattr(field, 0)?;
    }
    c.setattr("_compose_notify", true)?;
    for field in ["_compose_tags", "_compose_images"] {
        c.setattr(field, PyList::empty(c.py()))?;
    }
    c.call_method0("_reset_live_duplicates")?;
    super::edit::restore_draft(c, &editor, "compose", c)?;
    trace!("result=()");
    Ok(())
}

/// Open an editor or upgrade it to quick compose.
/// Parameters: c - controller; preserve - keep buffer; quick_color - optional quick compose color.
/// Returns: None.
#[pyfunction]
#[pyo3(signature=(c,preserve,quick_color=None))]
fn open_editor(c: &Obj, preserve: bool, quick_color: Option<&Obj>) -> PyResult<()> {
    trace!("c=<notes> preserve={preserve} quick_color={quick_color:?}");
    if let Some(color) = quick_color {
        c.setattr("_todo_quick", true)?;
        c.getattr("overlay")?.call_method1("set_color", (color,))?;
    } else {
        begin(c)?;
        c.setattr("active", true)?;
        c.setattr("mode", "compose")?;
        if !preserve {
            reset(c)?;
        }
        c.setattr("_draft_pending", false)?;
        let store = c.getattr("store")?;
        c.setattr("_projects", store.call_method0("read_projects")?)?;
        c.setattr("_agent_presets", store.call_method0("read_agent_presets")?)?;
        c.call_method0("_resume_browse_overlay")?;
        show(c, &c.call_method0("_compose_overlay_color")?)?;
    }
    c.getattr("overlay")?
        .call_method1("update", (c.call_method0("_render_compose")?,))?;
    if quick_color.is_none() {
        c.call_method0("_refresh_daily_box")?;
    }
    trace!("result=()");
    Ok(())
}

/// Build a full secondary list with board completions or daily filtering.
/// Parameters: c - controller; kind - collection name; color - overlay color.
/// Returns: displayed row count.
#[pyfunction]
fn open_collection(c: &Obj, kind: &str, color: &Obj) -> PyResult<usize> {
    trace!("c=<notes> kind={kind} color={color:?}");
    let name = match kind {
        "daily" => "store",
        "done" => "done_store",
        "history" => "history_store",
        _ => {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "unknown note collection",
            ))
        }
    };
    c.setattr("active", true)?;
    c.setattr("mode", "view")?;
    c.setattr("list_kind", kind)?;
    let store = c.getattr(name)?;
    if kind == "daily" {
        c.setattr("_projects", store.call_method0("read_projects")?)?;
    }
    for field in [
        "in_progress_entries",
        "scheduled_entries",
        "blocked_entries",
    ] {
        c.setattr(field, PyList::empty(c.py()))?;
    }
    let total = load_collection(c, &store, kind)?;
    c.setattr("paginated", false)?;
    c.setattr("expanded", false)?;
    c.setattr("revealed", total)?;
    c.setattr("cursor", 0)?;
    c.getattr("overlay")?.call_method1("set_color", (color,))?;
    paint(c)?;
    trace!("result={total}");
    Ok(total)
}

/// Register view and editor operations.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(open_active, module)?)?;
    module.add_function(wrap_pyfunction!(open_editor, module)?)?;
    module.add_function(wrap_pyfunction!(open_collection, module)?)?;
    trace!("result=()");
    Ok(())
}

/// Initialize the active page and selection after a reload.
/// Parameters: c - controller; page - page size; top - select the first row.
/// Returns: total note count.
pub(super) fn first_page(c: &Obj, page: usize, top: bool) -> PyResult<usize> {
    trace!("c=<notes> page={page} top={top}");
    c.setattr("expanded", false)?;
    let total = c.getattr("notes")?.len()?;
    let revealed = reveal_page(c, page, total)?;
    c.setattr("cursor", if top { 0 } else { revealed.saturating_sub(1) })?;
    trace!("result={total}");
    Ok(total)
}

/// Set the number of rows revealed when opening or restoring a list.
/// Parameters: c - controller; page - page size; total - available row count.
/// Returns: number of rows shown.
pub(super) fn reveal_page(c: &Obj, page: usize, total: usize) -> PyResult<usize> {
    trace!("c=<notes> page={page} total={total}");
    let result = if c.getattr("paginated")?.is_truthy()? {
        page.min(total)
    } else {
        total
    };
    c.setattr("revealed", result)?;
    trace!("result={result}");
    Ok(result)
}

/// Load collection rows and the corresponding visible text.
/// Parameters: c - controller; store - source collection; kind - active secondary view.
/// Returns: loaded row count.
pub(super) fn load_collection(c: &Obj, store: &Obj, kind: &str) -> PyResult<usize> {
    trace!("c=<notes> store=<store> kind={kind}");
    let rows = PyList::empty(c.py());
    if kind == "daily" || store.is_truthy()? {
        for row in store.call_method0("read_entries_sorted")?.try_iter()? {
            let row = row?;
            if kind != "daily" || row.getattr("daily")?.is_truthy()? {
                rows.append(row)?;
            }
        }
    }
    c.setattr("entries", &rows)?;
    if kind == "done" {
        let board = c.call_method(
            "_trello_entries",
            (),
            Some(&[("done", true)].into_py_dict(c.py())?),
        )?;
        c.setattr("entries", rows.call_method1("__add__", (board,))?)?;
    }
    let notes = PyList::empty(c.py());
    for row in c.getattr("entries")?.try_iter()? {
        notes.append(row?.getattr("text")?)?;
    }
    let total = notes.len();
    c.setattr("notes", notes)?;
    trace!("result={total}");
    Ok(total)
}
