//! Window placement and interleaved polling for the existing session-open worker.
use super::*;

/// Move and tile before optionally activating the window.
/// Parameters: c - controller; api - desktop callbacks; window - platform ID; workspace - destination; monitor - display; tile - tile mode; background - preserve focus.
/// Returns: activation result.
#[pyfunction]
pub(super) fn notes_place_session_window(
    c: &Obj,
    api: &Obj,
    window: &Obj,
    workspace: &Obj,
    monitor: &Obj,
    tile: &Obj,
    background: bool,
) -> PyResult<bool> {
    let kw = [("logger", c.getattr("logger")?)].into_py_dict(c.py())?;
    if !workspace.is_none() {
        api.call_method("move_window_to_workspace", (window, workspace), Some(&kw))?;
    }
    if !monitor.is_none() || !tile.is_none() {
        let placement = kw.copy()?;
        placement.set_item("monitor", monitor)?;
        placement.set_item("tile", tile)?;
        placement.set_item("activate", api.getattr("activate_window")?)?;
        api.call_method(
            "apply_workspace_monitor_placement",
            (PyList::new(c.py(), [window])?,),
            Some(&placement),
        )?;
    }
    if background {
        return Ok(false);
    }
    api.call_method("activate_window", (window,), Some(&kw))?
        .extract()
}

/// Invoke the attach launcher with placement deferred to the worker.
/// Parameters: c - controller; api - placement constants; job - requested session.
/// Returns: None on acceptance.
fn launch(c: &Obj, api: &Obj, job: &Obj) -> PyResult<()> {
    let env = job.getattr("env")?;
    let env = if env.is_truthy()? {
        c.py().import("builtins")?.call_method1("dict", (env,))?
    } else {
        PyDict::new(c.py()).into_any()
    };
    env.set_item(
        api.getattr("SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT_ENV")?,
        "1",
    )?;
    let args = PyList::new(c.py(), ["agent-command-center", "sessions", "attach"])?;
    args.append(job.getattr("session_id")?)?;
    c.call_method1("agent_launcher", (args, job.getattr("path")?, env))?;
    Ok(())
}

/// Report a rejected attach without aborting the rest of the batch.
/// Parameters: c - controller; api - placement constants; job - requested session.
/// Returns: whether the launcher accepted the request.
#[pyfunction]
pub(super) fn notes_spawn_session_attach(c: &Obj, api: &Obj, job: &Obj) -> PyResult<bool> {
    let id = job.getattr("note_id")?;
    let session = job.getattr("session_id")?;
    event!(c,"notes_mode.py:agent_session_attach","note_id"=>&id,"session_id"=>&session,"cwd"=>job.getattr("path")?,"workspace"=>job.getattr("workspace")?);
    if let Err(err) = launch(c, api, job) {
        if !err.is_instance_of::<PyException>(c.py()) {
            return Err(err);
        }
        let logger = c.getattr("logger")?;
        if !logger.is_none() {
            let kw = [
                ("note_id", id),
                ("session_id", session),
                ("error", err.value(c.py()).str()?.into_any()),
            ]
            .into_py_dict(c.py())?;
            logger.call_method(
                "error",
                ("notes_mode.py:agent_session_attach_failed",),
                Some(&kw),
            )?;
        }
        return Ok(false);
    }
    Ok(true)
}

/// Refresh a live name while retaining its last usable value after a failed probe.
/// Parameters: c - controller; id - task identity; tmux - most recent name.
/// Returns: None.
fn refresh<'py>(c: &Obj<'py>, id: &Obj<'py>, tmux: &mut Obj<'py>) -> PyResult<()> {
    let provider = c.getattr("_live_tmux_provider")?;
    if !provider.is_none() {
        match provider.call1((id,)) {
            Ok(name) if name.is_truthy()? => *tmux = name,
            Ok(_) => {}
            Err(err) if err.is_instance_of::<PyException>(c.py()) => {
                let logger = c.getattr("logger")?;
                if !logger.is_none() {
                    let kw = PyDict::new(c.py());
                    kw.set_item("note_id", id)?;
                    kw.set_item("error", err.value(c.py()).str()?)?;
                    logger.call_method(
                        "warn",
                        ("notes_mode.py:session_tmux_refresh_failed",),
                        Some(&kw),
                    )?;
                }
            }
            Err(err) => return Err(err),
        }
    }
    Ok(())
}

/// Poll each unresolved window once per round with one shared wait.
/// Parameters: c - controller; api - timer; requests - note and tmux pairs; attempts - round limit; delay - interval in seconds.
/// Returns: resolved window IDs by note.
fn poll<'py>(
    c: &Obj<'py>,
    api: &Obj,
    mut requests: Vec<(Obj<'py>, Obj<'py>)>,
    attempts: isize,
    delay: f64,
) -> PyResult<Bound<'py, PyDict>> {
    let resolved = PyDict::new(c.py());
    for round in 1..=attempts {
        for (id, tmux) in &mut requests {
            if resolved.contains(&*id)? {
                continue;
            }
            refresh(c, id, tmux)?;
            let window = c.call_method1("_resolve_session_window", (&*id, &*tmux))?;
            if window.is_truthy()? {
                resolved.set_item(&*id, &window)?;
                event!(c,"notes_mode.py:agent_session_attach_window_resolved","note_id"=>&*id,"tmux"=>tmux.extract::<Option<String>>()?.unwrap_or_default(),"window_id"=>window,"attempts"=>round);
            }
        }
        if resolved.len() == requests.len() {
            return Ok(resolved);
        }
        if round < attempts {
            api.getattr("time")?.call_method1("sleep", (delay,))?;
        }
    }
    for (id, tmux) in requests {
        if resolved.contains(&id)? {
            continue;
        }
        let logger = c.getattr("logger")?;
        if !logger.is_none() {
            let kw = PyDict::new(c.py());
            kw.set_item("note_id", id)?;
            kw.set_item(
                "tmux",
                tmux.extract::<Option<String>>()?.unwrap_or_default(),
            )?;
            kw.set_item("attempts", attempts)?;
            logger.call_method(
                "warn",
                ("notes_mode.py:agent_session_attach_window_timeout",),
                Some(&kw),
            )?;
        }
    }
    Ok(resolved)
}

/// Resolve a single window on the worker.
/// Parameters: c - controller; api - timer; id - note; tmux - initial session name; attempts - round limit; delay - interval in seconds.
/// Returns: window ID or zero.
#[pyfunction]
pub(super) fn notes_wait_for_session_window<'py>(
    c: &Obj<'py>,
    api: &Obj,
    id: &Obj<'py>,
    tmux: &Obj<'py>,
    attempts: isize,
    delay: f64,
) -> PyResult<Obj<'py>> {
    poll(c, api, vec![(id.clone(), tmux.clone())], attempts, delay)?.call_method1("get", (id, 0))
}

/// Keep single-window overrides while polling larger batches together.
/// Parameters: c - controller; api - timer; jobs - ordered session requests; attempts - round limit; delay - interval in seconds.
/// Returns: resolved window IDs by note.
#[pyfunction]
pub(super) fn notes_wait_for_session_windows<'py>(
    c: &Obj<'py>,
    api: &Obj,
    jobs: &Obj<'py>,
    attempts: isize,
    delay: f64,
) -> PyResult<Bound<'py, PyDict>> {
    let mut requests = vec![];
    for job in jobs.try_iter()? {
        let job = job?;
        requests.push((job.getattr("note_id")?, job.getattr("tmux_name")?));
    }
    if let [(id, tmux)] = requests.as_slice() {
        let kw = PyDict::new(c.py());
        kw.set_item("attempts", attempts)?;
        kw.set_item("delay", delay)?;
        let window = c.call_method("_wait_for_session_window", (id, tmux), Some(&kw))?;
        let resolved = PyDict::new(c.py());
        if window.is_truthy()? {
            resolved.set_item(id, window)?;
        }
        return Ok(resolved);
    }
    poll(c, api, requests, attempts, delay)
}
