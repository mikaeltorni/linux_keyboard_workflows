//! Open sessions on workers and keep bulk placement all-or-nothing.
use super::*;

/// Open a live chat picker or submit an attach job to the session worker.
/// Parameters: c - controller; index - browse row; handoff - open the receiving model picker.
/// Returns: consumed key.
#[pyfunction]
pub(super) fn notes_session_action<'py>(
    c: &Obj<'py>,
    index: &Obj,
    handoff: bool,
) -> PyResult<Obj<'py>> {
    let entry = c.call_method1("_entry_at_unified_index", (index,))?;
    let provider = c.getattr("_agent_session_provider")?;
    let id = if entry.is_none() {
        c.py().None().into_bound(c.py())
    } else {
        entry.getattr("id")?
    };
    let session = if entry.is_none() || provider.is_none() {
        c.py().None().into_bound(c.py())
    } else {
        provider.call1((&id,))?
    };
    if !session.is_truthy()? {
        let (name, reason) = if handoff {
            ("notes_mode.py:chat_handoff_skipped", "no_live_session")
        } else {
            (
                "notes_mode.py:agent_session_attach_skipped",
                "no_attachable_session",
            )
        };
        event!(c,name,"note_id"=>id,"reason"=>reason);
        return swallowed(c);
    }
    let mut path = c.call_method1("_resolve_agent_path_for_note", (&entry,))?;
    if !path.is_truthy()? {
        path = c.getattr("projects_root")?;
    }
    if handoff {
        c.setattr("_handoff_session_id", &session)?;
        c.setattr("_handoff_note_id", &id)?;
        c.setattr("_handoff_repo_path", &path)?;
        c.getattr("_handoff_editor")?.call_method0("reset")?;
        c.setattr("_agent_note", entry.getattr("text")?)?;
        c.setattr("_agent_note_id", &id)?;
        c.setattr("_agent_multi_ids", PyList::empty(c.py()))?;
        agents::reset(c)?;
        c.setattr("_agent_preset_mode", false)?;
        c.setattr("_agent_preset_edit_id", c.py().None())?;
        c.setattr("_agent_projects", PyList::empty(c.py()))?;
        c.setattr("_agent_path", &path)?;
        c.setattr("_agent_stage", "cli")?;
        c.setattr("mode", "agent")?;
        event!(c,"notes_mode.py:chat_handoff_picker_opened","note_id"=>id,"session_id"=>session,"repo_path"=>path);
        paint(c, "agent_menu")?;
    } else {
        let env = c.call_method1("_workspace_env_for_entry", (entry, c.py().None()))?;
        let source = c.getattr("_live_tmux_provider")?;
        let tmux = if source.is_none() {
            c.py().None().into_bound(c.py())
        } else {
            source.call1((&id,))?
        };
        event!(c,"notes_mode.py:agent_session_open_dispatch","note_id"=>&id,"session_id"=>&session,"tmux"=>tmux.extract::<Option<String>>()?.unwrap_or_default());
        let job = c.py().import("functools")?.call_method1(
            "partial",
            (
                c.getattr("_focus_or_launch_session")?,
                id,
                session,
                tmux,
                path,
                env,
            ),
        )?;
        c.call_method1("_session_open_thread_runner", (job,))?;
    }
    swallowed(c)
}

/// Pass placement and focus policy to the window callback.
/// Parameters: c - controller; job - attach request; window - resolved ID; monitor - effective monitor; background - avoid activation.
/// Returns: activation result.
fn place<'py>(
    c: &Obj<'py>,
    job: &Obj,
    window: &Obj<'py>,
    monitor: &Obj,
    background: bool,
) -> PyResult<Obj<'py>> {
    let kw = PyDict::new(c.py());
    kw.set_item("workspace", job.getattr("workspace")?)?;
    kw.set_item("monitor", monitor)?;
    kw.set_item("tile", job.getattr("tile")?)?;
    kw.set_item("background", background)?;
    c.call_method("_place_session_window", (window.str()?,), Some(&kw))
}

/// Focus interactive windows or collect existing IDs for deferred placement.
/// Parameters: c - controller; jobs - ordered requests; existing - bulk result map or None; show - console callback.
/// Returns: requests that require attachment.
fn pending<'py>(
    c: &Obj<'py>,
    jobs: &Obj,
    existing: Option<&Bound<PyDict>>,
    show: Option<&Obj>,
) -> PyResult<Bound<'py, PyList>> {
    let pending = PyList::empty(c.py());
    for job in jobs.try_iter()? {
        let job = job?;
        let id = job.getattr("note_id")?;
        let window = c.call_method1("_resolve_session_window", (&id, job.getattr("tmux_name")?))?;
        if !window.is_truthy()? {
            pending.append(job)?;
        } else if let Some(map) = existing {
            map.set_item(
                id,
                c.py().import("builtins")?.call_method1("int", (window,))?,
            )?;
        } else if let Some(show) = show {
            let activated = place(c, &job, &window, &job.getattr("monitor")?, false)?;
            let info = PyDict::new(c.py());
            info.set_item("note_id", id)?;
            info.set_item("session_id", job.getattr("session_id")?)?;
            info.set_item("window_id", window)?;
            info.set_item("activated", activated)?;
            info.set_item("switched", true)?;
            info.set_item("workspace", job.getattr("workspace")?)?;
            show.call1(("notes_mode.py:agent_session_focus_existing", info))?;
        }
    }
    Ok(pending)
}

/// Restore monitor preferences and group new interactive windows by workspace.
/// Parameters: c - controller; api - placement facade; jobs - requests; background - defer placement; show - console callback.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_launch_session_batches(
    c: &Obj,
    api: &Obj,
    jobs: &Obj,
    background: bool,
    show: &Obj,
) -> PyResult<()> {
    let jobs = api.call_method1("restore_session_monitor_choices", (jobs,))?;
    if background {
        c.call_method1("_launch_background_session_jobs", (jobs,))?;
        return Ok(());
    }
    let pending = pending(c, &jobs, None, Some(show))?;
    let batches = api.call_method1("plan_workspace_batches", (&pending,))?;
    let info = [
        ("batches", batches.len()?),
        ("launching", pending.len()),
        ("focused", jobs.len()? - pending.len()),
    ]
    .into_py_dict(c.py())?;
    show.call1(("notes_mode.py:agent_session_batches_planned", info))?;
    for batch in batches.try_iter()? {
        let batch = batch?;
        c.call_method1(
            "_launch_interactive_workspace_batch",
            (
                batch.getattr("workspace")?,
                snapshot(&batch.getattr("jobs")?)?,
            ),
        )?;
    }
    Ok(())
}

/// Spawn in order, then wait once for all successful attachments.
/// Parameters: c - controller; jobs - missing windows.
/// Returns: launched requests and resolved IDs.
fn spawn<'py>(c: &Obj<'py>, jobs: &Obj) -> PyResult<(Bound<'py, PyList>, Obj<'py>)> {
    let launched = PyList::empty(c.py());
    for job in jobs.try_iter()? {
        let job = job?;
        if c.call_method1("_spawn_session_attach", (&job,))?
            .is_truthy()?
        {
            launched.append(job)?;
        }
    }
    let resolved = if launched.is_empty() {
        PyDict::new(c.py()).into_any()
    } else {
        c.call_method1("_wait_for_session_windows", (&launched,))?
    };
    Ok((launched, resolved))
}

/// Invoke a desktop operation with the controller logger.
/// Parameters: c - controller; api - placement callbacks; name - desktop operation; value - operation argument.
/// Returns: operation result.
fn desktop<'py>(c: &Obj<'py>, api: &Obj<'py>, name: &str, value: &Obj<'py>) -> PyResult<Obj<'py>> {
    let kw = [("logger", c.getattr("logger")?)].into_py_dict(c.py())?;
    api.call_method(name, (value,), Some(&kw))
}

/// Place a bulk selection only when every window is available.
/// Parameters: c - controller; api - placement callbacks; jobs - ordered requests.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_launch_background_session_jobs<'py>(
    c: &Obj<'py>,
    api: &Obj<'py>,
    jobs: &Obj<'py>,
) -> PyResult<()> {
    let windows = PyDict::new(c.py());
    let pending = pending(c, jobs, Some(&windows), None)?;
    let (launched, resolved) = spawn(c, &pending)?;
    windows.call_method1("update", (&resolved,))?;
    let count = jobs.len()?;
    if windows.len() != count {
        event!(c,"notes_mode.py:agent_session_bulk_placement_deferred","expected"=>count,"resolved"=>windows.len(),"launched"=>launched.len());
        return Ok(());
    }
    event!(c,"notes_mode.py:agent_session_bulk_windows_ready","count"=>count);
    let ids = PyList::empty(c.py());
    for job in jobs.try_iter()? {
        let job = job?;
        let id = job.getattr("note_id")?;
        let window = windows.as_any().get_item(&id)?;
        let mut monitor = job.getattr("monitor")?;
        if resolved.contains(&id)? {
            monitor = desktop(c, api, "default_placement_monitor", &monitor)?;
        }
        place(c, &job, &window, &monitor, true)?;
        ids.append(window.str()?)?;
        event!(c,"notes_mode.py:agent_session_bulk_window_placed","note_id"=>id,"window_id"=>window,"workspace"=>job.getattr("workspace")?,"monitor"=>monitor,"tile"=>text(&job,"tile")?);
    }
    let tiled = desktop(c, api, "tile_window_groups", &ids)?;
    event!(c,"notes_mode.py:agent_session_bulk_workspaces_tiled","window_count"=>count,"tiled"=>tiled);
    Ok(())
}

/// Select one workspace and tile the most recent window on each monitor.
/// Parameters: c - controller; api - placement callbacks; workspace - destination or None; jobs - ordered requests.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_launch_interactive_workspace_batch(
    c: &Obj,
    api: &Obj,
    workspace: &Obj,
    jobs: &Obj,
) -> PyResult<()> {
    if !workspace.is_none() {
        let switched = desktop(c, api, "switch_to_workspace", workspace)?;
        event!(c,"notes_mode.py:agent_session_workspace_selected","workspace"=>workspace,"switched"=>switched,"count"=>jobs.len()?);
    }
    let (launched, resolved) = spawn(c, jobs)?;
    let anchors = PyDict::new(c.py());
    for job in launched.iter() {
        let id = job.getattr("note_id")?;
        let window = resolved.call_method1("get", (&id, 0))?;
        if !window.is_truthy()? {
            continue;
        }
        let configured = job.getattr("monitor")?;
        let monitor = desktop(c, api, "default_placement_monitor", &configured)?;
        let activated = place(c, &job, &window, &monitor, false)?;
        event!(c,"notes_mode.py:agent_session_attach_window_placed","note_id"=>id,"session_id"=>job.getattr("session_id")?,"window_id"=>&window,"workspace"=>job.getattr("workspace")?,"monitor"=>&monitor,"configured_monitor"=>configured,"tile"=>text(&job,"tile")?,"activated"=>activated);
        anchors.set_item(monitor, window.str()?)?;
    }
    for (monitor, window) in anchors.iter() {
        let tiled = desktop(c, api, "tile_window_group", &window)?;
        event!(c,"notes_mode.py:agent_session_attach_window_tiled","workspace"=>workspace,"monitor"=>monitor,"window_id"=>window,"tiled"=>tiled);
    }
    Ok(())
}
