//! Start a global or scoped review while holding the existing controller lock.
mod target;
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::{IntoPyDict, PyDict, PyList, PySet, PyString, PyTuple};
type Object<'py> = Bound<'py, PyAny>;

/// Clear previous publication handlers before opening a new review.
/// Parameters: c - controller; generation - request identity; names - refreshed project flags.
/// Returns: whether the request is current.
fn begin(c: &Object, generation: &Object, names: &Object) -> PyResult<bool> {
    trace!("c=<controller> generation={generation} names=<projects>");
    let current = generation.eq(c.getattr("_generation")?)?;
    if current {
        if !names.is_none() {
            c.setattr("vibe_project_names", names)?;
        }
        c.call_method0("_cancel_vibe_result_timer")?;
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
    }
    trace!("result={current}");
    Ok(current)
}

/// Reset reader and confirmation state for the chosen session list.
/// Parameters: c - controller; sessions - selected terminals; included - vibe sessions visible; scoped - task confirmation required; on_close - optional exit callback; center - optional confirmation anchor.
/// Returns: None.
fn activate(
    c: &Object,
    sessions: &Object,
    included: bool,
    scoped: bool,
    on_close: &Object,
    center: &Object,
) -> PyResult<()> {
    trace!("c=<controller> sessions=<private> included={included} scoped={scoped} on_close=<callback> center={center}");
    c.setattr("sessions", sessions)?;
    c.setattr("_included_vibe", included)?;
    c.setattr("session_index", 0)?;
    c.setattr("active", true)?;
    c.setattr("loading", sessions.is_truthy()?)?;
    c.setattr("accepting", false)?;
    c.setattr("confirm_accept", false)?;
    c.setattr("_confirm_completion", scoped)?;
    c.setattr("_completion_review", scoped)?;
    c.setattr("_completion_on_close", on_close)?;
    c.setattr("pending_completion", c.py().None())?;
    c.getattr("reader")?.call_method0("clear")?;
    c.setattr("_review_notice", "")?;
    c.setattr("_vibe_confirm_ui", false)?;
    c.setattr("_vibe_confirm_center", center)?;
    c.setattr("_vibe_result_visible", false)?;
    trace!("result=()");
    Ok(())
}

/// Draw the first frame before the initial worker can replace it.
/// Parameters: c - controller; scoped - use loading state for empty task summaries.
/// Returns: None.
fn present(c: &Object, scoped: bool) -> PyResult<()> {
    trace!("c=<controller> scoped={scoped}");
    let opts = [("reopen", true)].into_py_dict(c.py())?;
    c.call_method("_present", (), Some(&opts))?;
    if c.getattr(if scoped { "loading" } else { "sessions" })?
        .is_truthy()?
    {
        c.call_method0("_queue_initial_load")?;
    }
    c.setattr("preparing_open", false)?;
    trace!("result=()");
    Ok(())
}

/// Apply project filtering and show a global review.
/// Parameters: c - locked controller; facade - session classifiers; generation - request identity; all_sessions - live terminals; names - project flags; force - include skipped terminals.
/// Returns: whether this request opened the review.
#[pyfunction]
fn open_global(
    c: &Object,
    facade: &Object,
    generation: &Object,
    all_sessions: &Object,
    names: &Object,
    force: bool,
) -> PyResult<bool> {
    trace!("c=<controller> facade=<module> generation={generation} all_sessions=<private> names=<projects> force={force}");
    if !begin(c, generation, names)? {
        trace!("result=false");
        return Ok(false);
    }
    let groups = facade.call_method1("_classify_vibe", (all_sessions, names))?;
    let vibe = groups.get_item(0)?;
    let normal = groups.get_item(1)?;
    let sessions = if force { normal.add(&vibe)? } else { normal };
    let none = c.py().None().into_bound(c.py());
    c.setattr("_required_close", false)?;
    activate(
        c,
        &sessions,
        force && vibe.is_truthy()?,
        false,
        &none,
        &none,
    )?;
    let message = if sessions.is_truthy()? {
        "Loading exact worktree diff…"
    } else if facade
        .call_method1("_vibe_and_skipped", (all_sessions, names))?
        .is_truthy()?
    {
        "No reviewable sessions — vibe-mode projects are skipped. Hold Ctrl + Right to force a review."
    } else {
        "No live in-progress agent sessions to review."
    };
    c.setattr("message", message)?;
    present(c, false)?;
    trace!("result=true");
    Ok(true)
}

/// Start each terminal at its first explicitly reported checkout.
/// Parameters: facade - session copy helper; sessions - requested terminals.
/// Returns: task review terminals preserving original order.
fn scoped_sessions<'py>(
    facade: &Object<'py>,
    sessions: &Object<'py>,
) -> PyResult<Bound<'py, PyList>> {
    trace!("facade=<module> sessions=<private>");
    let result = PyList::empty(sessions.py());
    for item in sessions.try_iter()? {
        let session = item?;
        let paths = session.getattr("review_worktrees")?;
        if paths.is_truthy()? {
            let opts = [("project_path", paths.get_item(0)?)].into_py_dict(sessions.py())?;
            result.append(facade.call_method("replace", (session,), Some(&opts))?)?;
        } else {
            result.append(session)?;
        }
    }
    trace!("result=<{} sessions>", result.len());
    Ok(result)
}

/// Open an explicit task and preserve the no-edits confirmation gate.
/// Parameters: c - locked controller; facade - session helpers; generation - request identity; sessions - requested terminals; empty - no-match message; on_close - exit callback; names - optional project flags; required - stack policy; action - requested operation; center - confirmation anchor.
/// Returns: whether the request was current.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn open_scoped(
    c: &Object,
    facade: &Object,
    generation: &Object,
    sessions: &Object,
    empty: &Object,
    on_close: &Object,
    names: &Object,
    required: bool,
    action: &Object,
    center: &Object,
) -> PyResult<bool> {
    trace!("c=<controller> facade=<module> generation={generation} sessions=<private> empty=<message> on_close=<callback> names=<projects> required={required} action={action} center={center}");
    if !begin(c, generation, names)? {
        trace!("result=false");
        return Ok(false);
    }
    let py = c.py();
    c.setattr("_required_close", required)?;
    c.setattr("_window_action", action)?;
    c.setattr("_close_push_candidate", py.None())?;
    c.setattr("_accepted_worktrees", PySet::empty(py)?)?;
    c.setattr("_scope", facade.call_method0("CompletionScope")?)?;
    c.setattr("_scope_progress", PyDict::new(py))?;
    c.setattr("workspace", py.None())?;
    let chosen = scoped_sessions(facade, sessions)?;
    let included = !chosen.is_empty()
        && facade
            .call_method1(
                "_classify_vibe",
                (&chosen, c.getattr("vibe_project_names")?),
            )?
            .get_item(0)?
            .is_truthy()?;
    activate(c, &chosen, included, true, on_close, center)?;
    if chosen.is_empty() {
        c.setattr("message", empty)?;
    } else {
        c.setattr("message", "Loading complete task diff…")?;
    }
    if chosen.len() == 1
        && chosen
            .get_item(0)?
            .getattr("review_worktrees")?
            .eq(PyTuple::empty(py))?
    {
        let session = chosen.get_item(0)?;
        c.setattr("loading", false)?;
        c.setattr("_completion_without_review", true)?;
        c.setattr(
            "pending_completion",
            (session.getattr("note_id")?, "", "", "No edited worktrees"),
        )?;
        let detail = c.call_method1("_close_confirmation_text", (session,))?;
        c.setattr(
            "message",
            PyString::new(
                py,
                "No edited worktrees reported by ACC. No diff reviewed.\n",
            )
            .add(detail)?,
        )?;
    }
    present(c, true)?;
    trace!("result=true");
    Ok(true)
}

/// Register the two review opening modes.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    target::register(module)?;
    module.add_function(wrap_pyfunction!(open_global, module)?)?;
    module.add_function(wrap_pyfunction!(open_scoped, module)?)?;
    trace!("result=()");
    Ok(())
}
