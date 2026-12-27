//! Verify exactly the range selected on the input thread before committing.
use crate::navigation::selected;
use keyboard_workflows::trace;
use pyo3::exceptions::{PyException, PyOSError};
use pyo3::prelude::*;
use pyo3::types::{IntoPyDict, PyDict, PyList, PyString, PyTuple};
mod result;
pub(crate) use result::session_name;

type Object<'py> = Bound<'py, PyAny>;

/// The worker owns these references until it finishes. In particular, changing
/// the current selection cannot redirect a pending commit to another checkout.
#[pyclass(frozen)]
struct Approval {
    controller: Py<PyAny>,
    facade: Py<PyAny>,
    helpers: Py<PyAny>,
    action: Py<PyAny>,
    pinned: Py<PyAny>,
    session: Py<PyAny>,
    root: Py<PyAny>,
    baseline: Py<PyAny>,
    base: Py<PyAny>,
    position: Py<PyAny>,
    snapshot: Py<PyAny>,
    files: Py<PyAny>,
    generation: Py<PyAny>,
    completion: bool,
    required: bool,
    offer_push: bool,
    advance_only: bool,
}

struct Accepted<'py> {
    commit: Object<'py>,
    subject: Object<'py>,
    label: &'static str,
    refreshed: Object<'py>,
    clean: bool,
}

/// Capture the review and submit a worker to the existing Git queue.
/// Parameters: c - controller; facade - shared bindings; helpers - acceptance callbacks; action - requested delivery; advance_only - pause before local commits.
/// Returns: None.
#[pyfunction]
fn accept(
    c: &Object,
    facade: &Object,
    helpers: &Object,
    action: &Object,
    advance_only: bool,
) -> PyResult<()> {
    trace!("c=<controller> facade=<module> helpers=<callbacks> action={action} advance_only={advance_only}");
    let py = c.py();
    let workspace = c.getattr("workspace")?;
    let session = selected(c)?;
    let root = c.call_method0("_worktree_path")?;
    let required = c.getattr("_required_close")?.is_truthy()?;
    let completion = c.getattr("_completion_review")?.is_truthy()?;
    let empty = PyString::new(py, "").into_any();
    let job = Approval {
        controller: c.clone().unbind(),
        facade: facade.clone().unbind(),
        helpers: helpers.clone().unbind(),
        action: action.clone().unbind(),
        pinned: if action.is_truthy()? {
            workspace.getattr("close_delivery")?.unbind()
        } else {
            py.None()
        },
        session: session.clone().unbind(),
        root: root.clone().unbind(),
        baseline: c.getattr("_baseline")?.unbind(),
        base: if workspace.is_truthy()? {
            workspace.getattr("review_base")?.unbind()
        } else {
            empty.clone().unbind()
        },
        position: c.call_method0("_position")?.unbind(),
        snapshot: if workspace.is_none() {
            empty.unbind()
        } else {
            workspace.getattr("snapshot")?.unbind()
        },
        files: if workspace.is_none() {
            PyTuple::empty(py).into_any().unbind()
        } else {
            workspace.getattr("files")?.unbind()
        },
        generation: c.getattr("_generation")?.unbind(),
        completion,
        required,
        advance_only,
        offer_push: required
            && c.getattr("_window_action")?
                .eq(facade.getattr("WINDOW_ACTION_COMPLETE")?)?,
    };
    c.setattr("accepting", true)?;
    c.setattr("confirm_accept", false)?;
    c.setattr(
        "message",
        if completion {
            "Verifying the reviewed task diff…"
        } else {
            "Qwen is generating a conventional commit message…"
        },
    )?;
    c.call_method0("_present")?;
    let opts = [("name", "phrase-automation-review-accept")].into_py_dict(py)?;
    c.call_method("_submit", (Py::new(py, job)?,), Some(&opts))?;
    let fields = PyDict::new(py);
    fields.set_item("worktree", root.str()?)?;
    fields.set_item("note_id", session.getattr("note_id")?)?;
    c.call_method("_log", ("accept_started",), Some(&fields))?;
    trace!("result=()");
    Ok(())
}

/// Keep the controller's reentrant lock through a short state transition.
/// Parameters: c - controller; operation - transition that does no Git I/O.
/// Returns: None.
fn locked(c: &Object, operation: impl FnOnce() -> PyResult<()>) -> PyResult<()> {
    trace!("c=<controller> operation=<transition>");
    let lock = c.getattr("_lock")?;
    lock.call_method0("acquire")?;
    let outcome = operation();
    lock.call_method0("release")?;
    outcome?;
    trace!("result=()");
    Ok(())
}

/// Send a recoverable warning through the controller's existing event callback.
/// Parameters: c - controller; event - warning name; error - private error text.
/// Returns: None.
fn warn(c: &Object, event: &str, error: &Object) -> PyResult<()> {
    trace!("c=<controller> event={event} error=<private>");
    let opts = PyDict::new(c.py());
    opts.set_item("error", error)?;
    opts.set_item("level", "warn")?;
    c.call_method("_log", (event,), Some(&opts))?;
    trace!("result=()");
    Ok(())
}

impl Approval {
    /// Reload the exact selected checkout outside the input lock.
    /// Parameters: self - queued review; py - interpreter token.
    /// Returns: current checkout state.
    fn reload<'py>(&self, py: Python<'py>) -> PyResult<Object<'py>> {
        trace!("self=<approval> py=<interpreter>");
        let result = self.controller.bind(py).call_method1(
            "_load_selected_review",
            (self.root.bind(py), self.completion, self.required),
        )?;
        trace!("result=<private workspace>");
        Ok(result)
    }

    /// Check editor saves, reviewed content and the local working copy before writing.
    /// Parameters: self - queued review; py - interpreter token.
    /// Returns: accepted revision or None if review must continue.
    fn verify<'py>(&self, py: Python<'py>) -> PyResult<Option<Accepted<'py>>> {
        trace!("self=<approval> py=<interpreter>");
        let c = self.controller.bind(py);
        let facade = self.facade.bind(py);
        let helpers = self.helpers.bind(py);
        let root = self.root.bind(py);
        let generation = self.generation.bind(py);
        let baseline = self.baseline.bind(py);
        if baseline.is_truthy()?
            && c.call_method1("_redirect_saved_changes", (generation, baseline))?
                .is_truthy()?
        {
            trace!("result=None");
            return Ok(None);
        }
        let repo = c.getattr("repository")?;
        let base = self.base.bind(py);
        let refreshed = if base.is_truthy()? {
            let resolve = helpers.call_method1(
                "target_resolver",
                (facade.getattr("build_session_review_candidates")?,),
            )?;
            helpers.call_method1("reload_task", (&repo, root, base, self.offer_push, resolve))?
        } else {
            self.reload(py)?
        };
        let pinned = self.pinned.bind(py);
        let reason = helpers.call_method1(
            "review_changed",
            (
                &refreshed,
                self.snapshot.bind(py),
                self.files.bind(py),
                self.required,
                pinned,
            ),
        )?;
        if reason.is_truthy()? {
            locked(c, || {
                if generation.eq(c.getattr("_generation")?)? {
                    c.call_method1("_apply_review_refresh", (root, refreshed, reason))?;
                }
                Ok(())
            })?;
            trace!("result=None");
            return Ok(None);
        }
        let dirty = repo.call_method1("load_workspace", (root,))?;
        if self.advance_only
            && helpers
                .call_method1("confirm_local_commit", (c, generation, &dirty))?
                .is_truthy()?
        {
            trace!("result=None");
            return Ok(None);
        }
        let clean = !dirty.getattr("files")?.is_truthy()?;
        require_stable_target(facade, pinned, clean)?;
        let result = self.commit(py, refreshed, clean)?;
        trace!("result=<private acceptance>");
        Ok(Some(result))
    }

    /// Avoid empty task commits and require the verified snapshot for local changes.
    /// Parameters: self - queued review; py - interpreter token; refreshed - verified workspace; clean - working tree has no files to commit.
    /// Returns: revision and description for the result callbacks.
    fn commit<'py>(
        &self,
        py: Python<'py>,
        refreshed: Object<'py>,
        clean: bool,
    ) -> PyResult<Accepted<'py>> {
        trace!("self=<approval> py=<interpreter> refreshed=<private> clean={clean}");
        let c = self.controller.bind(py);
        let root = self.root.bind(py);
        let repo = c.getattr("repository")?;
        let (commit, subject, label) =
            if clean && (self.completion || self.base.bind(py).is_truthy()?) {
                let identity = repo.call_method1("head_identity", (root,))?;
                (identity.get_item(0)?, identity.get_item(1)?, "Reviewed")
            } else {
                let diff = repo.call_method1("diff_for_commit_message", (root,))?;
                let subject = c
                    .getattr("commit_message_generator")?
                    .call_method1("generate", (root, diff))?;
                let mut snapshot = refreshed.getattr("task_snapshot")?;
                if !snapshot.is_truthy()? {
                    snapshot = refreshed.getattr("snapshot")?;
                }
                if !snapshot.is_truthy()? {
                    snapshot = py.None().into_bound(py);
                }
                let opts = [("expected_snapshot", snapshot)].into_py_dict(py)?;
                let commit = repo.call_method("commit_all", (root, &subject), Some(&opts))?;
                (commit, subject, "Committed")
            };
        trace!("result=<private {label}>");
        Ok(Accepted {
            commit,
            subject,
            label,
            refreshed,
            clean,
        })
    }

    /// Keep a clean task cursor across sibling reviews and discard other accepted positions.
    /// Parameters: self - queued review; py - interpreter token; clean - working tree had no changes.
    /// Returns: None.
    fn persist(&self, py: Python, clean: bool) -> PyResult<()> {
        trace!("self=<approval> py=<interpreter> clean={clean}");
        let c = self.controller.bind(py);
        let position = self.position.bind(py);
        if !position.is_none() {
            let store = c.getattr("state_store")?;
            if store.is_instance(&self.facade.bind(py).getattr("ReviewStateStore")?)? {
                let keep = self.completion
                    && clean
                    && self
                        .session
                        .bind(py)
                        .getattr("review_worktrees")?
                        .is_truthy()?;
                if let Err(error) =
                    store.call_method1(if keep { "save" } else { "discard" }, (position,))
                {
                    if !error.is_instance_of::<PyOSError>(py) {
                        return Err(error);
                    }
                    warn(c, "state_clear_failed", error.value(py).str()?.as_any())?;
                }
            }
        }
        trace!("result=()");
        Ok(())
    }

    /// Apply a verified submission or ask for confirmation before closing a task.
    /// Parameters: self - queued review; py - interpreter token; accepted - verified revision.
    /// Returns: None.
    fn finish(&self, py: Python, accepted: Accepted) -> PyResult<()> {
        trace!("self=<approval> py=<interpreter> accepted=<private>");
        self.persist(py, accepted.clean)?;
        let c = self.controller.bind(py);
        let session = self.session.bind(py);
        let generation = self.generation.bind(py);
        let pinned = self.pinned.bind(py);
        let helpers = self.helpers.bind(py);
        if pinned.is_truthy()? {
            locked(c, || {
                if c.getattr("active")?.is_truthy()? && generation.eq(c.getattr("_generation")?)? {
                    helpers.call_method1(
                        "submit_delivery",
                        (
                            self.action.bind(py),
                            pinned,
                            session,
                            c.getattr("_record_delivery_review")?,
                            c.getattr("close")?,
                            c.getattr("_queue_side_push")?,
                            c.getattr("_queue_note_completion")?,
                        ),
                    )?;
                }
                Ok(())
            })?;
        } else if (session.getattr("note_id")?.is_truthy()? || self.required)
            && c.getattr("_confirm_completion")?.is_truthy()?
        {
            let opts = PyDict::new(py);
            opts.set_item("result_label", accepted.label)?;
            opts.set_item("generation", generation)?;
            if self.offer_push {
                let changes = helpers.call_method1("reviewed_changes", (accepted.refreshed,))?;
                let pair =
                    c.call_method1("_approved_close_delivery", (self.root.bind(py), changes))?;
                opts.set_item("push_candidate", pair.get_item(0)?)?;
                opts.set_item("push_reviewed", pair.get_item(1)?)?;
            } else {
                opts.set_item("push_candidate", py.None())?;
                opts.set_item("push_reviewed", false)?;
            }
            c.call_method(
                "_apply_accept_pending",
                (session, accepted.commit, accepted.subject),
                Some(&opts),
            )?;
        } else {
            complete_link(c, session, accepted)?;
        }
        trace!("result=()");
        Ok(())
    }
}

/// Refuse an approved delivery if local edits appeared after verification.
/// Parameters: facade - error type; pinned - selected delivery; clean - no pending files.
/// Returns: None.
fn require_stable_target(facade: &Object, pinned: &Object, clean: bool) -> PyResult<()> {
    trace!("facade=<module> pinned=<private> clean={clean}");
    if pinned.is_truthy()? && !clean {
        return Err(PyErr::from_value(facade.call_method1(
            "WorktreeChangedError",
            ("Checkout changed. Review it again.",),
        )?));
    }
    trace!("result=()");
    Ok(())
}

/// Complete unscoped notes without losing a successful commit on note errors.
/// Parameters: c - controller; session - original terminal; accepted - verified revision.
/// Returns: None.
fn complete_link(c: &Object, session: &Object, accepted: Accepted) -> PyResult<()> {
    trace!("c=<controller> session=<private> accepted=<private>");
    let py = c.py();
    let note = session.getattr("note_id")?;
    let linked = note.is_truthy()? && session.getattr("review_worktrees")?.is_none();
    let opts = PyDict::new(py);
    opts.set_item("linked_note", linked)?;
    opts.set_item("note_completed", false)?;
    opts.set_item("note_error", "")?;
    if linked {
        if !c.getattr("job_coordinator")?.is_none() {
            locked(c, || {
                let name = result::session_name(session)?;
                c.call_method1("_queue_note_completion", (PyList::new(py, [note])?, name))?;
                Ok(())
            })?;
            trace!("result=()");
            return Ok(());
        }
        match c
            .call_method1("complete_note", (note,))
            .and_then(|value| value.is_truthy())
        {
            Ok(done) => opts.set_item("note_completed", done)?,
            Err(error) if error.is_instance_of::<PyException>(py) => {
                let text = error.value(py).str()?;
                opts.set_item("note_error", &text)?;
                warn(c, "note_completion_failed", &text)?;
            }
            Err(error) => return Err(error),
        }
    }
    c.call_method(
        "_apply_accept_success",
        (accepted.commit, accepted.subject),
        Some(&opts),
    )?;
    trace!("result=()");
    Ok(())
}

#[pymethods]
impl Approval {
    /// Reopen a changed checkout and leave other failures retryable.
    /// Parameters: self - queued review; py - interpreter token.
    /// Returns: None.
    fn __call__(&self, py: Python) -> PyResult<()> {
        trace!("self=<approval> py=<interpreter>");
        let c = self.controller.bind(py);
        match self.verify(py) {
            Ok(Some(accepted)) => self.finish(py, accepted)?,
            Ok(None) => (),
            Err(error)
                if error
                    .is_instance(py, &self.facade.bind(py).getattr("WorktreeChangedError")?) =>
            {
                match self.reload(py) {
                    Ok(refreshed) => {
                        c.call_method1(
                            "_apply_review_refresh",
                            (self.root.bind(py), refreshed, error.value(py).str()?),
                        )?;
                    }
                    Err(reload) if reload.is_instance_of::<PyException>(py) => {
                        c.call_method1("_apply_accept_error", (reload.value(py),))?;
                    }
                    Err(reload) => return Err(reload),
                }
            }
            Err(error) if error.is_instance_of::<PyException>(py) => {
                c.call_method1("_apply_accept_error", (error.value(py),))?;
            }
            Err(error) => return Err(error),
        }
        trace!("result=()");
        Ok(())
    }
}

/// Export the worker entrypoint and result handlers.
/// Parameters: module - Python review extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(accept, module)?)?;
    result::register(module)?;
    trace!("result=()");
    Ok(())
}
