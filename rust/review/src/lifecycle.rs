//! Invalidate old workers and dispose of review state under the controller lock.
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::PyDict;
type Object<'py> = Bound<'py, PyAny>;

/// Invalidate pending callbacks before changing the displayed request.
/// Parameters: c - locked controller.
/// Returns: new generation number.
pub(crate) fn advance<'py>(c: &Object<'py>) -> PyResult<Object<'py>> {
    trace!("c=<controller>");
    let generation = c.getattr("_generation")?.add(1)?;
    c.setattr("_generation", &generation)?;
    trace!("result={generation}");
    Ok(generation)
}

/// Release the pinned candidate and its publication callbacks.
/// Parameters: c - locked controller.
/// Returns: None.
pub(crate) fn reset_push(c: &Object) -> PyResult<()> {
    trace!("c=<controller>");
    c.setattr("_push_review", false)?;
    for attr in [
        "_push_candidate",
        "_push_on_project",
        "_push_on_reviewed",
        "_push_on_close",
    ] {
        c.setattr(attr, c.py().None())?;
    }
    c.setattr("_push_review_notified", false)?;
    trace!("result=()");
    Ok(())
}

/// Cancel the timer before releasing its last controller reference.
/// Parameters: c - controller owning the result card.
/// Returns: None.
#[pyfunction]
fn cancel_result(c: &Object) -> PyResult<()> {
    trace!("c=<controller>");
    let timer = c.getattr("_vibe_result_timer")?;
    c.setattr("_vibe_result_timer", c.py().None())?;
    if !timer.is_none() {
        timer.call_method0("cancel")?;
    }
    trace!("result=()");
    Ok(())
}

/// Ignore stale timers and leave pending decisions on screen.
/// Parameters: c - locked controller; timer - fired callback owner.
/// Returns: whether the result was closed.
#[pyfunction]
fn expire_result(c: &Object, timer: &Object) -> PyResult<bool> {
    trace!("c=<controller> timer=<callback>");
    let current = c.getattr("_vibe_result_timer")?.is(timer)
        && c.getattr("active")?.is_truthy()?
        && c.getattr("_vibe_confirm_ui")?.is_truthy()?
        && c.getattr("pending_vibe_complete")?.is_none()
        && !c.getattr("accepting")?.is_truthy()?;
    if current {
        c.setattr("_vibe_result_timer", c.py().None())?;
        c.call_method0("close")?;
    }
    trace!("result={current}");
    Ok(current)
}

/// Stage a stable position, clear the review and hide its overlay.
/// Parameters: c - locked controller; facade - default completion action.
/// Returns: position to persist outside the controller lock, or None.
#[pyfunction]
fn close_review<'py>(c: &Object<'py>, facade: &Object<'py>) -> PyResult<Object<'py>> {
    trace!("c=<controller> facade=<module>");
    c.call_method0("_cancel_vibe_result_timer")?;
    advance(c)?;
    let position = if c.getattr("preparing_open")?.is_truthy()?
        || c.getattr("loading")?.is_truthy()?
        || c.getattr("accepting")?.is_truthy()?
    {
        c.py().None().into_bound(c.py())
    } else {
        c.call_method0("_stage_current_review")?
    };
    for field in ["_edits", "_baseline", "_open_request"] {
        c.setattr(field, c.py().None())?;
    }
    c.setattr("_scan_message", "")?;
    for flag in [
        "preparing_open",
        "_scan_handoff",
        "_completion_without_review",
        "active",
    ] {
        c.setattr(flag, false)?;
    }
    c.getattr("reader")?.call_method0("release")?;
    let after = c.getattr(if c.getattr("_push_review")?.is_truthy()? {
        "_push_on_close"
    } else {
        "_completion_on_close"
    })?;
    for field in [
        "pending_vibe_complete",
        "_vibe_confirm_center",
        "_session_plan",
        "_queue_skip",
        "_session_skip",
        "_scope",
        "_scope_progress",
        "_close_push_candidate",
        "_completion_on_close",
    ] {
        c.setattr(field, c.py().None())?;
    }
    c.setattr("_window_action", facade.getattr("WINDOW_ACTION_COMPLETE")?)?;
    for flag in [
        "_vibe_confirm_ui",
        "_vibe_result_visible",
        "_completion_review",
        "_required_close",
    ] {
        c.setattr(flag, false)?;
    }
    reset_push(c)?;
    let opts = PyDict::new(c.py());
    opts.set_item("visible", false)?;
    opts.set_item("after", after)?;
    c.call_method("_present", (), Some(&opts))?;
    trace!("position=<private>");
    Ok(position)
}

/// Register review closing operations.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(close_review, module)?)?;
    module.add_function(wrap_pyfunction!(expire_result, module)?)?;
    module.add_function(wrap_pyfunction!(cancel_result, module)?)?;
    trace!("result=()");
    Ok(())
}
