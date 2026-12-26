//! Render acceptance results and dispatch the confirmed task action.
use super::Object;
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::{IntoPyDict, PyDict, PyList, PySlice, PyString};

/// Select a task label for a completion queue entry.
/// Parameters: session - original terminal.
/// Returns: task description or project name.
pub(super) fn session_name<'py>(session: &Object<'py>) -> PyResult<Object<'py>> {
    trace!("session=<private>");
    let task = session.getattr("task_description")?;
    let result = if task.is_truthy()? {
        task
    } else {
        session.getattr("project_name")?
    };
    trace!("result=<private>");
    Ok(result)
}

/// Replace the accepted diff with a result card under the controller lock.
/// Parameters: c - controller; commit - accepted revision; subject - private summary; label - operation; detail - next actions.
/// Returns: None.
fn card(
    c: &Object,
    commit: &Object,
    subject: &Object,
    label: &Object,
    detail: &Object,
) -> PyResult<()> {
    trace!("c=<controller> commit={commit} subject=<private> label={label} detail=<private>");
    let py = c.py();
    let short = commit.get_item(PySlice::new(py, 0, 12, 1))?;
    let message = PyString::new(py, "✓ {} {}\n{}\n{}")
        .call_method1("format", (label, short, subject, detail))?;
    c.setattr("message", message)?;
    if c.getattr("active")?.is_truthy()? {
        c.call_method0("_present")?;
    }
    trace!("result=()");
    Ok(())
}

/// Clear the diff before calculating any controls on a result card.
/// Parameters: c - locked controller.
/// Returns: None.
fn clear(c: &Object) -> PyResult<()> {
    trace!("c=<controller>");
    c.setattr("workspace", c.py().None())?;
    c.getattr("reader")?.call_method0("clear")?;
    c.setattr("_review_notice", "")?;
    trace!("result=()");
    Ok(())
}

/// Preserve the selected checkout while asking for confirmation.
/// Parameters: c - locked controller; session - original terminal; commit - accepted revision; subject - private summary; label - operation; generation - request identity; candidate - delivery; reviewed - delivery approval; replace - session copy helper.
/// Returns: whether the confirmation appeared.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn pending(
    c: &Object,
    session: &Object,
    commit: &Object,
    subject: &Object,
    label: &Object,
    generation: &Object,
    candidate: &Object,
    reviewed: bool,
    replace: &Object,
) -> PyResult<bool> {
    trace!("c=<controller> session=<private> commit={commit} subject=<private> label={label} generation={generation} candidate=<private> reviewed={reviewed} replace=<helper>");
    if !c.getattr("active")?.is_truthy()?
        || (!generation.is_none() && !generation.eq(c.getattr("_generation")?)?)
    {
        trace!("result=false");
        return Ok(false);
    }
    c.setattr("accepting", false)?;
    if c.call_method1("_continue_scoped_worktree_review", (session,))?
        .is_truthy()?
    {
        trace!("result=false");
        return Ok(false);
    }
    c.setattr("_close_push_candidate", candidate)?;
    c.setattr("_close_push_reviewed", reviewed)?;
    let workspace = c.getattr("workspace")?;
    if !workspace.is_none() {
        let opts = [("project_path", workspace.getattr("root")?.str()?)].into_py_dict(c.py())?;
        let updated = replace.call((session,), Some(&opts))?;
        c.getattr("sessions")?
            .set_item(c.getattr("session_index")?, updated)?;
    }
    clear(c)?;
    c.setattr(
        "pending_completion",
        (session.getattr("note_id")?, commit, subject, label),
    )?;
    let detail = c.call_method1("_close_confirmation_text", (session,))?;
    card(c, commit, subject, label, &detail)?;
    trace!("result=true");
    Ok(true)
}

/// Display the actual linked-note outcome after a successful commit.
/// Parameters: c - locked controller; commit - accepted revision; subject - private summary; linked - linked note; completed - note movement; error - private note failure; label - operation.
/// Returns: None.
#[pyfunction]
fn success(
    c: &Object,
    commit: &Object,
    subject: &Object,
    linked: bool,
    completed: bool,
    error: &Object,
    label: &Object,
) -> PyResult<()> {
    trace!("c=<controller> commit={commit} subject=<private> linked={linked} completed={completed} error=<private> label={label}");
    let py = c.py();
    let note = if error.is_truthy()? {
        PyString::new(
            py,
            "Commit succeeded, but moving the linked feature to Done failed: ",
        )
        .add(error)?
    } else {
        PyString::new(
            py,
            if completed {
                "Feature moved to done."
            } else if linked {
                "Linked feature was already absent from In Progress."
            } else {
                "No Phrase Automation feature was linked to this session."
            },
        )
        .into_any()
    };
    c.setattr("accepting", false)?;
    clear(c)?;
    let detail = note.add(" Esc closes; Alt+↑/↓ reviews another session.")?;
    card(c, commit, subject, label, &detail)?;
    trace!("result=()");
    Ok(())
}

/// Keep the current checkout available after a failed commit.
/// Parameters: c - locked controller; error - private worker failure.
/// Returns: None.
#[pyfunction]
fn acceptance_error(c: &Object, error: &Object) -> PyResult<()> {
    trace!("c=<controller> error=<private>");
    c.setattr("accepting", false)?;
    c.setattr(
        "message",
        PyString::new(c.py(), "Acceptance failed; changes remain for retry.\n{}")
            .call_method1("format", (error,))?,
    )?;
    c.call_method0("_present")?;
    trace!("result=()");
    Ok(())
}

/// Close an unlinked terminal or enqueue the selected note's confirmed completion.
/// Parameters: c - controller; facade - partial callback helper; session - terminal; commit - accepted revision; subject - summary; label - result text; silent - omit completion progress.
/// Returns: input routing decision.
#[pyfunction]
fn complete_scoped<'py>(
    c: &Object<'py>,
    facade: &Object<'py>,
    session: &Object<'py>,
    commit: &Object<'py>,
    subject: &Object<'py>,
    label: &Object<'py>,
    silent: bool,
) -> PyResult<Object<'py>> {
    trace!("c=<controller> facade=<module> session=<private> commit={commit} subject=<private> label=<private> silent={silent}");
    let py = c.py();
    let note = session.getattr("note_id")?;
    let result = if !note.is_truthy()? {
        let decision = c.call_method0("close")?;
        let tmux = session.getattr("tmux_name")?;
        if tmux.call_method1("startswith", ("acc-",))?.is_truthy()? {
            let work = facade.call_method1("partial", (c.getattr("close_session")?, tmux))?;
            let opts = [("name", "review-close-session")].into_py_dict(py)?;
            c.call_method("_submit", (work,), Some(&opts))?;
        }
        decision
    } else {
        let opts = PyDict::new(py);
        if c.getattr("_required_close")?.is_truthy()? {
            opts.set_item("tmux_name", session.getattr("tmux_name")?)?;
        } else {
            opts.set_item("tmux_name", "")?;
        }
        if !c.getattr("job_coordinator")?.is_none() {
            c.call_method(
                "_queue_note_completion",
                (PyList::new(py, [note])?, session_name(session)?),
                Some(&opts),
            )?
        } else {
            c.setattr("pending_completion", py.None())?;
            let decision = if silent {
                c.call_method0("close")?
            } else {
                c.setattr("accepting", true)?;
                c.setattr("message", "Moving the feature to Done…")?;
                c.call_method0("_present")?;
                (false, py.None(), py.None()).into_pyobject(py)?.into_any()
            };
            opts.set_item("result_label", label)?;
            let work = facade.call_method(
                "partial",
                (c.getattr("_complete_pending_note")?, &note, commit, subject),
                Some(&opts),
            )?;
            let options = [("name", "phrase-automation-review-complete-note")].into_py_dict(py)?;
            c.call_method("_submit", (work,), Some(&options))?;
            let fields = [("note_id", note)].into_py_dict(py)?;
            c.call_method("_log", ("pending_completion_confirmed",), Some(&fields))?;
            decision
        }
    };
    trace!("result=<routing decision>");
    Ok(result)
}

/// Expose commit result and session completion handlers.
/// Parameters: module - Python review extension.
/// Returns: None.
pub(super) fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(pending, module)?)?;
    module.add_function(wrap_pyfunction!(success, module)?)?;
    module.add_function(wrap_pyfunction!(acceptance_error, module)?)?;
    module.add_function(wrap_pyfunction!(complete_scoped, module)?)?;
    trace!("result=()");
    Ok(())
}
