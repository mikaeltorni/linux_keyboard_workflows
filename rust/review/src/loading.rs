//! Capture immutable request settings on the input thread. The controller's worker
//! still owns Git access and checks the generation when publishing results.
use keyboard_workflows::trace;
use pyo3::exceptions::PyException;
use pyo3::prelude::*;
use pyo3::types::{IntoPyDict, PyDict, PyList, PyString, PyTuple};

type Object<'py> = Bound<'py, PyAny>;

/// Reset a pinned patch and request its diff without clearing the previous frame.
/// Parameters: c - locked controller; facade - session type; candidate - pinned patch; following - remaining totals; reopen - show loading screen.
/// Returns: None.
#[pyfunction]
fn load_push_candidate(
    c: &Object,
    facade: &Object,
    candidate: &Object,
    following: &Object,
    reopen: bool,
) -> PyResult<()> {
    trace!("c=<controller> facade=<module> candidate=<private> following=<totals> reopen={reopen}");
    let py = c.py();
    c.setattr("_edits", py.None())?;
    c.setattr("_baseline", py.None())?;
    c.setattr("_following", following)?;
    c.call_method1("_select_push_candidate", (candidate,))?;
    c.setattr("_push_review_notified", false)?;
    let fields = PyDict::new(py);
    let branch = candidate.getattr("branch_name")?;
    let reference = if branch.is_truthy()? {
        branch
    } else {
        PyString::new(py, "HEAD").into_any()
    };
    let path = candidate.getattr("repo_path")?;
    fields.set_item(
        "token",
        PyString::new(py, "push:{}:{}").call_method1("format", (&path, reference))?,
    )?;
    fields.set_item("project_path", path)?;
    fields.set_item("project_name", candidate.getattr("project_name")?)?;
    fields.set_item("note_id", "")?;
    fields.set_item("kind", "push")?;
    fields.set_item("instance_number", 0)?;
    fields.set_item("task_description", "")?;
    let session = facade.call_method("ReviewSession", (), Some(&fields))?;
    c.setattr("sessions", PyList::new(py, [session])?)?;
    c.setattr("session_index", 0)?;
    c.setattr("active", true)?;
    c.setattr("loading", true)?;
    for flag in [
        "accepting",
        "confirm_accept",
        "_confirm_completion",
        "_completion_review",
        "_required_close",
        "_included_vibe",
        "_vibe_confirm_ui",
        "_vibe_result_visible",
    ] {
        c.setattr(flag, false)?;
    }
    for field in [
        "_completion_on_close",
        "pending_completion",
        "pending_vibe_complete",
        "_vibe_confirm_center",
        "workspace",
    ] {
        c.setattr(field, py.None())?;
    }
    c.getattr("reader")?.call_method0("clear")?;
    c.setattr("_review_notice", "")?;
    c.setattr("message", "Loading committed branch diff…")?;
    if reopen {
        let kwargs = [("reopen", true)].into_py_dict(py)?;
        c.call_method("_present", (), Some(&kwargs))?;
    }
    c.call_method1("_queue_unpushed_load", (candidate,))?;
    trace!("result=()");
    Ok(())
}

/// Resolve a checkout's task range and include its eligible delivery on close.
/// Parameters: c - controller; facade - repository callbacks; root - checkout; completion - include task history; required_close - enforce scope; resolve - candidate lookup; include - delivery loader.
/// Returns: requested review workspace.
#[pyfunction]
fn load_selected_review<'py>(
    c: &Object<'py>,
    facade: &Object<'py>,
    root: &Object<'py>,
    completion: bool,
    required_close: bool,
    resolve: &Object<'py>,
    include: &Object<'py>,
) -> PyResult<Object<'py>> {
    trace!("c=<controller> facade=<module> root=<private> completion={completion} required_close={required_close} resolve=<lookup> include=<loader>");
    let options = PyDict::new(c.py());
    if required_close
        && root
            .call_method1("joinpath", (".git",))?
            .call_method0("is_dir")?
            .is_truthy()?
    {
        let candidates = resolve.call1(((root,),))?;
        if candidates.is_truthy()? {
            let first = candidates.get_item(0)?;
            if first.getattr("delivery_head")?.is_truthy()?
                && first.getattr("delivery_repo")?.eq(root.str()?)?
            {
                options.set_item("base_ref", first.getattr("review_base")?)?;
            }
        }
    }
    let repo = c.getattr("repository")?;
    let mut result = if completion {
        repo.call_method("load_completion_workspace", (root,), Some(&options))?
    } else {
        repo.call_method1("load_workspace", (root,))?
    };
    if required_close && completion {
        result = facade.call_method1("apply_close_dismissal", (result,))?;
        if c.getattr("_window_action")?
            .eq(facade.getattr("WINDOW_ACTION_COMPLETE")?)?
        {
            let head = result.getattr("reviewed_head")?;
            result = if head.is_truthy()?
                && !result.getattr("files")?.is_truthy()?
                && !c.getattr("job_coordinator")?.is_none()
            {
                let runner = [("runner", resolve.getattr("keywords")?.get_item("runner")?)]
                    .into_py_dict(c.py())?;
                let delivery = facade.call_method(
                    "approved_session_delivery",
                    (result.getattr("root")?, head),
                    Some(&runner),
                )?;
                let kwargs = [("close_delivery", delivery)].into_py_dict(c.py())?;
                facade.call_method("replace", (result,), Some(&kwargs))?
            } else {
                include.call1((result, repo, resolve))?
            };
        }
    }
    trace!("result=<private workspace>");
    Ok(result)
}

/// Bind the generation and checkout flags to the submitted callback.
/// Parameters: c - controller; facade - scheduling helpers; worker - load operation; args - request snapshot; name - thread label.
/// Returns: None.
fn submit(c: &Object, facade: &Object, worker: &Object, args: &Object, name: &str) -> PyResult<()> {
    trace!("c=<controller> facade=<module> worker=<callback> args=<private> name={name}");
    c.setattr("_completion_without_review", false)?;
    let generation = c.getattr("_generation")?.add(1)?;
    c.setattr("_generation", &generation)?;
    let work = facade.call_method1("partial", (worker, c, facade, generation, args))?;
    let kwargs = [("name", name)].into_py_dict(c.py())?;
    c.call_method("_submit", (work,), Some(&kwargs))?;
    trace!("result=()");
    Ok(())
}

/// Snapshot the selected sessions before a checkout load.
/// Parameters: c - controller; facade - scheduling helpers; path - explicit checkout or None for initial selection; resume - restore saved session; action - summary navigation.
/// Returns: None.
#[pyfunction]
fn queue_checkout(
    c: &Object,
    facade: &Object,
    path: &Object,
    resume: bool,
    action: &Object,
) -> PyResult<()> {
    trace!("c=<controller> facade=<module> path=<private> resume={resume} action={action}");
    let py = c.py();
    let args = PyDict::new(py);
    args.set_item("completion", c.getattr("_completion_review")?)?;
    args.set_item("required", c.getattr("_required_close")?)?;
    args.set_item("path", path)?;
    let name = if path.is_none() {
        let sessions = c.getattr("sessions")?;
        args.set_item(
            "sessions",
            PyTuple::new(py, sessions.downcast::<PyList>()?.iter())?,
        )?;
        args.set_item("resume", resume)?;
        args.set_item("action", action)?;
        if resume && c.call_method0("_multiple_cli_worktrees")?.is_truthy()? {
            args.set_item("scope", c.getattr("_scope")?)?;
        }
        "phrase-automation-review-initial-load"
    } else {
        "phrase-automation-review-load"
    };
    let worker = wrap_pyfunction!(checkout_worker, py)?;
    submit(c, facade, &worker, &args, name)?;
    trace!("result=()");
    Ok(())
}

/// Submit a committed range without blocking the keyboard thread.
/// Parameters: c - controller; facade - scheduling helpers; candidate - pinned range; load - repository loader; scan - sibling checklist loader.
/// Returns: None.
#[pyfunction]
fn queue_patch(
    c: &Object,
    facade: &Object,
    candidate: &Object,
    load: &Object,
    scan: &Object,
) -> PyResult<()> {
    trace!("c=<controller> facade=<module> candidate=<private> load=<callback> scan=<callback>");
    let worker = wrap_pyfunction!(patch_worker, c.py())?;
    let args = PyTuple::new(c.py(), [candidate, load, scan])?;
    submit(
        c,
        facade,
        &worker,
        &args,
        "phrase-automation-push-review-load",
    )?;
    trace!("result=()");
    Ok(())
}

/// Publish a successfully loaded checkout using only a matching saved cursor.
/// Parameters: c - controller; facade - position helpers; generation - request id; requested - selected root; workspace - diff; positions - saved cursors; kwargs - selection options.
/// Returns: None.
fn publish(
    c: &Object,
    facade: &Object,
    generation: &Object,
    requested: &Object,
    workspace: &Object,
    positions: &Object,
    kwargs: &Bound<PyDict>,
) -> PyResult<()> {
    trace!("c=<controller> facade=<module> generation={generation} requested=<private> workspace=<private> positions=<private> kwargs=<options>");
    kwargs.set_item(
        "restore",
        facade.call_method1("matching_position", (positions, workspace))?,
    )?;
    c.call_method(
        "_apply_workspace",
        (generation, requested, workspace),
        Some(kwargs),
    )?;
    trace!("result=()");
    Ok(())
}

/// Load one pinned range before filling the remaining checklist.
/// Parameters: c - controller; facade - saved positions; generation - request id; args - candidate, loader and scanner.
/// Returns: None.
#[pyfunction]
fn patch_worker(c: &Object, facade: &Object, generation: &Object, args: &Object) -> PyResult<()> {
    trace!("c=<controller> facade=<module> generation={generation} args=<private>");
    match args
        .get_item(1)?
        .call1((c.getattr("repository")?, args.get_item(0)?))
    {
        Ok(pair) => {
            let positions =
                facade.call_method1("saved_positions", (c.getattr("state_store")?, "push"))?;
            publish(
                c,
                facade,
                generation,
                &pair.get_item(0)?,
                &pair.get_item(1)?,
                &positions,
                &PyDict::new(c.py()),
            )?;
            args.get_item(2)?.call1((c, generation))?;
        }
        Err(error) if error.is_instance_of::<PyException>(c.py()) => {
            c.call_method1("_apply_load_error", (generation, error.value(c.py())))?;
        }
        Err(error) => return Err(error),
    }
    trace!("result=()");
    Ok(())
}

/// Choose the first checkout and collect its remaining siblings for the worker.
/// Parameters: facade - target helpers; args - request settings; positions - saved positions; kwargs - output selection; siblings - output paths.
/// Returns: selected root.
fn initial<'py>(
    facade: &Object<'py>,
    args: &Object<'py>,
    positions: &Object<'py>,
    kwargs: &Bound<PyDict>,
    siblings: &Bound<PyList>,
) -> PyResult<Object<'py>> {
    trace!("facade=<module> args=<private> positions=<private> kwargs=<options> siblings=<paths>");
    let sessions = args.get_item("sessions")?;
    let saved = if args.get_item("resume")?.is_truthy()? {
        positions.clone()
    } else {
        PyTuple::empty(args.py()).into_any()
    };
    let target = facade.call_method1(
        "initial_target",
        (&sessions, saved, args.get_item("completion")?),
    )?;
    let index = target.get_item(0)?;
    let root = target.get_item(1)?;
    kwargs.set_item("session_index", &index)?;
    let paths = sessions.get_item(index)?.getattr("review_worktrees")?;
    if args.call_method1("get", ("scope",))?.is_truthy()? && paths.is_truthy()? {
        let selected = root.str()?;
        for path in paths.try_iter()? {
            let path = path?;
            if !path.eq(&selected)? {
                siblings.append(path)?;
            }
        }
    }
    trace!("result=<private root>");
    Ok(root)
}

/// Load a checkout and defer sibling scans unless a settled summary needs them.
/// Parameters: c - controller; facade - repository callbacks; generation - request id; args - request snapshot.
/// Returns: None.
#[pyfunction]
fn checkout_worker(
    c: &Object,
    facade: &Object,
    generation: &Object,
    args: &Object,
) -> PyResult<()> {
    trace!("c=<controller> facade=<module> generation={generation} args=<private>");
    let py = c.py();
    let completion = args.get_item("completion")?.is_truthy()?;
    let required = args.get_item("required")?.is_truthy()?;
    let mode = if completion { "task" } else { "working" };
    let mut positions =
        facade.call_method1("saved_positions", (c.getattr("state_store")?, mode))?;
    let path = args.get_item("path")?;
    let siblings = PyList::empty(py);
    let kwargs = PyDict::new(py);
    let requested = if path.is_none() {
        if required {
            let kept = PyList::empty(py);
            for item in positions.try_iter()? {
                let item = item?;
                if item.getattr("mode")?.is_truthy()? {
                    kept.append(item)?;
                }
            }
            positions = kept.to_tuple().into_any();
        }
        initial(facade, args, &positions, &kwargs, &siblings)?
    } else {
        facade
            .call_method1("Path", (path.clone(),))?
            .call_method0("resolve")?
    };
    let scope = args.call_method1("get", ("scope",))?;
    let scan = || {
        c.call_method1(
            "_scan_scope_files",
            (&scope, siblings.to_tuple(), &positions, required),
        )
    };
    match c.call_method1("_load_selected_review", (&requested, completion, required)) {
        Ok(workspace) => {
            let first = path.is_none()
                && required
                && facade.call_method1("settled", (&workspace,))?.is_truthy()?
                && !workspace.getattr("external_delta")?.is_truthy()?;
            if first && scope.is_truthy()? {
                scan()?;
            }
            if path.is_none() {
                let action = args.get_item("action")?;
                kwargs.set_item(
                    "continue_published",
                    facade.call_method1("advance_summary", (&workspace, &action))?,
                )?;
                kwargs.set_item("selected", action.eq("browse")?)?;
            }
            publish(
                c, facade, generation, &requested, &workspace, &positions, &kwargs,
            )?;
            if !first && scope.is_truthy()? {
                scan()?;
            }
        }
        Err(error) if error.is_instance_of::<PyException>(py) => {
            c.call_method1("_apply_load_error", (generation, error.value(py)))?;
            if scope.is_truthy()? {
                scan()?;
            }
        }
        Err(error) => return Err(error),
    }
    trace!("result=()");
    Ok(())
}

/// Install loading operations on the review extension.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(load_push_candidate, module)?)?;
    module.add_function(wrap_pyfunction!(load_selected_review, module)?)?;
    module.add_function(wrap_pyfunction!(queue_checkout, module)?)?;
    module.add_function(wrap_pyfunction!(queue_patch, module)?)?;
    trace!("result=()");
    Ok(())
}
