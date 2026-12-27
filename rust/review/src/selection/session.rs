//! Route note openers and keep parked sessions intact across overlay closes.
use super::{find, open, Obj, BLOCKS};
use keyboard_workflows::trace;
use pyo3::types::PyDict;
use pyo3::{prelude::*, types::IntoPyDict};

/// Forward list placement flags to the existing public view controller.
/// Parameters: c - controller; top - select the first row; paginated - limit initial display.
/// Returns: route decision.
pub(super) fn view<'py>(c: &Obj<'py>, top: bool, paginated: bool) -> PyResult<Obj<'py>> {
    trace!("c=<notes> top={top} paginated={paginated}");
    let result = c.call_method(
        "enter_view",
        (),
        Some(&[("from_top", top), ("paginated", paginated)].into_py_dict(c.py())?),
    )?;
    trace!("result=<decision>");
    Ok(result)
}

/// Recalculate the visible row count for a fresh or restored overlay.
/// Parameters: c - controller; api - notes facade.
/// Returns: None.
fn geometry(c: &Obj, api: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<facade>");
    c.setattr(
        "_max_visible_rows",
        api.call_method1("visible_rows_for_primary_monitor", (c.getattr("logger")?,))?,
    )?;
    trace!("result=()");
    Ok(())
}

/// Apply keyboard trigger mappings, refreshing the monitor only for browse keys.
/// Parameters: c - controller; api - facade; key - evdev code.
/// Returns: route decision or None.
#[pyfunction]
fn note_trigger<'py>(c: &Obj<'py>, api: &Obj<'py>, key: &Obj<'py>) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> api=<facade> key={key:?}");
    let result = if key.eq(api.getattr("ecodes")?.getattr("KEY_LEFT")?)? {
        Some(c.call_method0("enter_compose")?)
    } else if let Some((top, paginated)) = api
        .getattr("_VIEW_TRIGGERS")?
        .call_method1("get", (key,))?
        .extract::<Option<(bool, bool)>>()?
    {
        let logger = c.getattr("logger")?;
        api.call_method(
            "refresh_primary_monitor",
            (),
            Some(&[("logger", &logger)].into_py_dict(c.py())?),
        )?;
        let previous = c.getattr("_max_visible_rows")?;
        geometry(c, api)?;
        let rows = c.getattr("_max_visible_rows")?;
        if rows.ne(&previous)? {
            logger.call_method(
                "info",
                ("notes_mode.py_visible_rows_refreshed",),
                Some(
                    &[("previous_rows", previous), ("max_visible_rows", rows)]
                        .into_py_dict(c.py())?,
                ),
            )?;
        }
        Some(view(c, top, paginated)?)
    } else {
        None
    };
    trace!("result=<optional decision>");
    Ok(result)
}

/// Open an unpaginated list for an upward or downward wheel step.
/// Parameters: c - controller; direction - parsed scroll direction.
/// Returns: route decision or None.
#[pyfunction]
fn note_wheel<'py>(c: &Obj<'py>, direction: &Obj) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> direction={direction:?}");
    let result = if direction.eq("down")? {
        Some(view(c, true, false)?)
    } else if direction.eq("up")? {
        Some(view(c, false, false)?)
    } else {
        None
    };
    trace!("result=<optional decision>");
    Ok(result)
}

/// Keep scrolling with the external editor or pass it to an active list.
/// Parameters: c - controller; modes - screens supporting navigation.
/// Returns: whether the overlay consumes scrolling.
#[pyfunction]
fn note_wheel_active(c: &Obj, modes: &Obj) -> PyResult<bool> {
    trace!("c=<notes> modes={modes:?}");
    let result = !c.getattr("_external_edit_in_progress")?.is_truthy()?
        && c.getattr("active")?.is_truthy()?
        && modes.contains(c.getattr("mode")?)?;
    trace!("result={result}");
    Ok(result)
}

/// Capture the visible session before closing and preserve draft attachments.
/// Parameters: c - controller; api - facade; notify - status callback.
/// Returns: None.
#[pyfunction]
fn park_notes(c: &Obj, api: &Obj, notify: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<facade> notify=<callback>");
    event!(c,"notes_mode.py_suspend_session","mode"=>c.getattr("mode")?);
    if c.getattr("active")?.is_truthy()? {
        let logger = c.getattr("logger")?;
        if c.getattr("_external_edit_in_progress")?.is_truthy()? {
            logger.call_method1(
                "info",
                ("notes_mode.py:suspend_session_skipped_external_edit",),
            )?;
        } else {
            let snapshot = api.call_method1("capture_session", (c,))?;
            c.setattr("_suspending", true)?;
            let reset = c.call_method0("reset");
            c.setattr("_suspending", false)?;
            reset?;
            c.setattr("_suspended_session", &snapshot)?;
            let args = PyDict::new(c.py());
            args.set_item("mode", snapshot.getattr("mode")?)?;
            for field in ["attributes", "editors"] {
                args.set_item(field, snapshot.getattr(field)?.len()?)?;
            }
            logger.call_method("info", ("notes_mode.py:session_suspended",), Some(&args))?;
            notify
                .call1(("§ session parked (Ctrl+Esc). Reopen with § + ↑/↓/Home or § + wheel.",))?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Refresh only when the current workspace changes the restored filter.
/// Parameters: c - controller; api - facade.
/// Returns: None.
fn refresh(c: &Obj, api: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<facade>");
    let prior = c.getattr("_workspace_filter")?;
    let active = c.getattr("_workspace_filter_active")?;
    c.call_method0("_refresh_workspace_filter")?;
    if c.getattr("_workspace_filter_active")?.ne(active)?
        || c.getattr("_workspace_filter")?.ne(prior)?
    {
        c.call_method0("_reload_active_lists")?;
        let total = c.getattr("notes")?.len()?;
        open::reveal_page(c, api.getattr("PAGE_SIZE")?.extract()?, total)?;
        let cursor = c.getattr("cursor")?.extract::<isize>()?;
        c.setattr("cursor", cursor.min(total.saturating_sub(1) as isize))?;
    }
    trace!("result=()");
    Ok(())
}

/// Reinstate the parked session or enter a fresh view when none remains.
/// Parameters: c - controller; api - facade; notify - status callback.
/// Returns: route decision.
#[pyfunction]
fn resume_notes<'py>(c: &Obj<'py>, api: &Obj<'py>, notify: &Obj) -> PyResult<Obj<'py>> {
    trace!("c=<notes> api=<facade> notify=<callback>");
    let snapshot = c.getattr("_suspended_session")?;
    c.setattr("_suspended_session", c.py().None())?;
    let result = if snapshot.is_none() {
        view(c, true, false)?
    } else {
        event!(c,"notes_mode.py_resume_suspended_session","mode"=>snapshot.getattr("mode")?);
        open::begin(c)?;
        c.setattr("active", true)?;
        api.call_method1("restore_session", (c, snapshot))?;
        refresh(c, api)?;
        c.call_method0("_clear_browse_move_hold_state")?;
        geometry(c, api)?;
        c.call_method0("_resume_browse_overlay")?;
        open::show(c, &c.call_method0("_resumed_overlay_color")?)?;
        c.call_method0("_restore_overlay_for_mode")?;
        c.call_method0("_refresh_daily_box")?;
        notify.call1((format!(
            "§ parked session restored ({}). Esc closes it normally.",
            c.getattr("mode")?
        ),))?;
        (false, c.py().None(), c.py().None())
            .into_pyobject(c.py())?
            .into_any()
    };
    trace!("result=<decision>");
    Ok(result)
}

/// Select the store behind an auxiliary view.
/// Parameters: c - controller.
/// Returns: active secondary store.
#[pyfunction]
fn secondary_store<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    trace!("c=<notes>");
    let result = c.getattr(if c.getattr("list_kind")?.eq("done")? {
        "done_store"
    } else {
        "history_store"
    })?;
    trace!("result=<store>");
    Ok(result)
}

/// Resolve a stable identity across visible blocks in their display order.
/// Parameters: c - controller; id - optional stable note identifier.
/// Returns: matching note or None.
#[pyfunction]
fn visible_note<'py>(c: &Obj<'py>, id: &Obj<'py>) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> id=<private>");
    if id.is_truthy()? {
        let wanted = id.call_method0("strip")?;
        if wanted.is_truthy()? {
            for (field, _) in BLOCKS {
                if let Some((_, entry)) = find(&c.getattr(field)?, &wanted)? {
                    trace!("result=<note>");
                    return Ok(Some(entry));
                }
            }
        }
    }
    trace!("result=None");
    Ok(None)
}

/// Register controller session operations.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(note_trigger, module)?)?;
    module.add_function(wrap_pyfunction!(note_wheel, module)?)?;
    module.add_function(wrap_pyfunction!(note_wheel_active, module)?)?;
    module.add_function(wrap_pyfunction!(park_notes, module)?)?;
    module.add_function(wrap_pyfunction!(resume_notes, module)?)?;
    module.add_function(wrap_pyfunction!(secondary_store, module)?)?;
    module.add_function(wrap_pyfunction!(visible_note, module)?)?;
    module.add_function(wrap_pyfunction!(super::reset::reset_notes, module)?)?;
    trace!("result=()");
    Ok(())
}
