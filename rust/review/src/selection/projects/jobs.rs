//! Preserve panel and legacy modal execution for prompt and export jobs.
use super::*;

const REQUIRED: &str = "Git-backed NOTES repository required";

/// Post a worker result under its corresponding controller lock.
/// Parameters: c - controller; kind - job name; pending - progress or final result.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_queue_progress(c: &Obj, kind: &str, pending: &Obj) -> PyResult<()> {
    trace!("c=<notes> kind={kind} pending=<private>");
    let lock = c.getattr(format!("_project_{kind}_lock").as_str())?;
    lock.call_method0("acquire")?;
    let posted = c.setattr(format!("_project_{kind}_pending").as_str(), pending);
    lock.call_method0("release")?;
    posted?;
    wake(c)?;
    trace!("result=()");
    Ok(())
}

/// Resolve the partial function constructor for deferred jobs.
/// Parameters: c - controller.
/// Returns: Python callable.
pub(super) fn partial<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    trace!("c=<notes>");
    let result = c.py().import("functools")?.getattr("partial")?;
    trace!("result=<partial>");
    Ok(result)
}

/// Populate the modal error when the notes store cannot host a prompt.
/// Parameters: c - controller; api - facade.
/// Returns: None.
fn missing_repository(c: &Obj, api: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<facade>");
    c.setattr(
        "_project_prompt_progress",
        api.call_method1("ProjectPromptProgress", (100, format!("{REQUIRED}.")))?,
    )?;
    c.setattr(
        "_project_prompt_result",
        failure(api, "git_notes_required", REQUIRED)?,
    )?;
    trace!("result=()");
    Ok(())
}

/// Enqueue a panel job or open the legacy progress window.
/// Parameters: c - controller; api - facade; project - selected project; prompt - prompt job; work - deferred callback; available - service readiness.
/// Returns: None.
fn start(
    c: &Obj,
    api: &Obj,
    project: &Obj,
    prompt: bool,
    work: &Obj,
    available: bool,
) -> PyResult<()> {
    trace!("c=<notes> api=<facade> project=<private> prompt={prompt} work=<callback> available={available}");
    let queue = c.getattr("job_coordinator")?;
    let name = project.getattr("name")?;
    if !queue.is_none() {
        let fields = PyDict::new(c.py());
        fields.set_item(
            "kind",
            api.getattr(if prompt {
                "KIND_PROJECT_PROMPT"
            } else {
                "KIND_EXPORT_COMPRESS"
            })?,
        )?;
        fields.set_item("label", name)?;
        fields.set_item("work", work)?;
        queue.call_method("enqueue", (), Some(&fields))?;
    } else {
        let screen = if prompt {
            "project_prompt"
        } else {
            "project_export"
        };
        let prefix = format!("_{screen}");
        mode(
            c,
            screen,
            &api.getattr(if prompt {
                "PROJECT_PROMPT_OVERLAY_COLOR"
            } else {
                "PROJECT_EXPORT_OVERLAY_COLOR"
            })?,
        )?;
        if !available {
            missing_repository(c, api)?;
            paint(c, screen)?;
        } else if c
            .getattr(format!("{prefix}_running").as_str())?
            .is_truthy()?
        {
            paint(c, screen)?;
        } else {
            c.setattr(
                format!("{prefix}_project_id").as_str(),
                project.getattr("id")?,
            )?;
            c.setattr(format!("{prefix}_project_name").as_str(), name)?;
            c.setattr(format!("{prefix}_running").as_str(), true)?;
            let progress = if prompt {
                "ProjectPromptProgress"
            } else {
                "ProjectExportCompressProgress"
            };
            c.setattr(
                format!("{prefix}_progress").as_str(),
                api.call_method1(progress, (0, "Queued…"))?,
            )?;
            c.setattr(format!("{prefix}_result").as_str(), c.py().None())?;
            if !prompt {
                c.setattr("_project_export_clipboard_success", c.py().None())?;
            }
            paint(c, screen)?;
            c.call_method1(format!("{prefix}_thread_runner").as_str(), (work,))?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Record a project job start with its job-specific option.
/// Parameters: c - controller; project - selection; event - event name; key - option; value - option value.
/// Returns: None.
fn log_start(c: &Obj, project: &Obj, event: &str, key: &str, value: &Obj) -> PyResult<()> {
    trace!("c=<notes> project=<private> event={event} key={key} value={value}");
    let fields = PyDict::new(c.py());
    fields.set_item("project_id", project.getattr("id")?)?;
    fields.set_item("project_name", project.getattr("name")?)?;
    fields.set_item(key, value)?;
    fields.set_item("via_coordinator", !c.getattr("job_coordinator")?.is_none())?;
    c.getattr("logger")?
        .call_method("info", (event,), Some(&fields))?;
    trace!("result=()");
    Ok(())
}

/// Schedule compression with the selected store snapshot.
/// Parameters: c - controller; api - facade; project - selection; sources - stores; count - note count; counts - status counts; forward - stage adapter.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_start_project_export_compress(
    c: &Obj,
    api: &Obj,
    project: &Obj,
    sources: &Obj,
    count: &Obj,
    counts: &Obj,
    forward: &Obj,
) -> PyResult<()> {
    trace!("c=<notes> api=<facade> project=<private> sources=<stores> count={count} counts=<private> forward=<callback>");
    log_start(
        c,
        project,
        "notes_mode.py:project_export_compress_start",
        "note_count",
        count,
    )?;
    let work = partial(c)?.call1((
        wrap_pyfunction!(compress, c.py())?,
        c,
        project,
        sources,
        count,
        counts,
        forward,
    ))?;
    start(c, api, project, false, &work, true)?;
    trace!("result=()");
    Ok(())
}

/// Attach panel progress when compression runs on the coordinator.
/// Parameters: c - controller; project - selection; sources - stores; count - note count; counts - status counts; forward - stage adapter; progress - panel callback.
/// Returns: None.
#[pyfunction(signature=(c,project,sources,count,counts,forward,progress=None))]
fn compress(
    c: &Obj,
    project: &Obj,
    sources: &Obj,
    count: &Obj,
    counts: &Obj,
    forward: &Obj,
    progress: Option<&Obj>,
) -> PyResult<()> {
    trace!("c=<notes> project=<private> sources=<stores> count={count} counts=<private> forward=<callback> progress=<callback>");
    let args = PyDict::new(c.py());
    if let Some(panel) = progress {
        args.set_item("progress_callback", partial(c)?.call1((forward, panel))?)?;
    }
    c.call_method(
        "_export_project_notes_compress_worker",
        (project, sources, count, counts),
        Some(&args),
    )?;
    trace!("result=()");
    Ok(())
}

/// Create a structured prompt error for the modal window.
/// Parameters: api - facade; status - failure category; detail - service explanation.
/// Returns: prompt result.
fn failure<'py>(api: &Obj<'py>, status: &str, detail: &str) -> PyResult<Obj<'py>> {
    trace!("api=<facade> status={status} detail=<private>");
    let result = api.call_method(
        "ProjectPromptResult",
        (status, api.py().None()),
        Some(&[("detail", detail)].into_py_dict(api.py())?),
    )?;
    trace!("result=<prompt result>");
    Ok(result)
}

/// Snapshot prompt inputs before scheduling generation.
/// Parameters: c - controller; api - facade; project - selection; copy - copy successful prompt; forward - stage adapter.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_start_project_prompt(
    c: &Obj,
    api: &Obj,
    project: &Obj,
    copy: &Obj,
    forward: &Obj,
) -> PyResult<()> {
    trace!("c=<notes> api=<facade> project=<private> copy={copy} forward=<callback>");
    log_start(
        c,
        project,
        "notes_mode.py:project_prompt_start",
        "copy_to_clipboard",
        copy,
    )?;
    let available = c
        .getattr("project_prompt_service")?
        .getattr("available")?
        .is_truthy()?;
    let sources = if available {
        Some(notes_project_export_stores(c, true)?)
    } else {
        None
    };
    let work = partial(c)?.call1((
        wrap_pyfunction!(generate, c.py())?,
        c,
        api,
        project,
        sources,
        copy,
        forward,
    ))?;
    start(c, api, project, true, &work, available)?;
    trace!("result=()");
    Ok(())
}

/// Generate a project prompt and publish its result to the original caller.
/// Parameters: c - controller; api - facade; project - selection; sources - optional stores; copy - copy successful prompt; forward - stage adapter; progress - panel callback.
/// Returns: None.
#[pyfunction(signature=(c,api,project,sources,copy,forward,progress=None))]
fn generate(
    c: &Obj,
    api: &Obj,
    project: &Obj,
    sources: &Obj,
    copy: bool,
    forward: &Obj,
    progress: Option<&Obj>,
) -> PyResult<()> {
    trace!("c=<notes> api=<facade> project=<private> sources=<stores> copy={copy} forward=<callback> progress=<callback>");
    if sources.is_none() {
        return Err(PyRuntimeError::new_err(REQUIRED));
    }
    let callback = if let Some(panel) = progress {
        partial(c)?.call1((forward, panel))?
    } else {
        c.getattr("_queue_project_prompt_progress")?
    };
    let fields = [("progress_callback", callback)].into_py_dict(c.py())?;
    let result = match c.getattr("project_prompt_service")?.call_method(
        "generate",
        (project, sources),
        Some(&fields),
    ) {
        Ok(result) => result,
        Err(err) if err.is_instance_of::<PyException>(c.py()) => {
            let detail = err.value(c.py()).str()?.to_string();
            let fields = PyDict::new(c.py());
            fields.set_item("project_id", project.getattr("id")?)?;
            fields.set_item("error", &detail)?;
            c.getattr("logger")?.call_method(
                "error",
                ("notes_mode.py:project_prompt_worker_failed",),
                Some(&fields),
            )?;
            if progress.is_some() {
                let failure = PyRuntimeError::new_err(detail);
                failure.set_cause(c.py(), Some(err));
                return Err(failure);
            }
            failure(api, "error", &detail)?
        }
        Err(err) => return Err(err),
    };
    if copy {
        c.call_method1("_copy_project_prompt_body_to_clipboard", (&result,))?;
    }
    let success = matches!(
        result.getattr("status")?.extract::<String>()?.as_str(),
        "created" | "updated" | "tracked" | "unchanged"
    );
    let message = if success {
        "Project prompt complete.".to_owned()
    } else {
        c.call_method1("_project_prompt_error_message", (&result,))?
            .extract()?
    };
    if let Some(panel) = progress {
        if !success {
            return Err(PyRuntimeError::new_err(message));
        }
        panel.call1((100, message))?;
    } else {
        let update = api.call_method1("ProjectPromptProgress", (100, message))?;
        c.call_method(
            "_queue_project_prompt_progress",
            (update,),
            Some(&[("result", result)].into_py_dict(c.py())?),
        )?;
    }
    trace!("result=()");
    Ok(())
}
