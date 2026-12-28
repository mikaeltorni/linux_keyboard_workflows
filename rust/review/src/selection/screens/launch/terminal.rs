//! Prepare a terminal command without logging private prompts or attachment paths.
use super::*;

/// Build the final command after resolving legacy model aliases.
/// Parameters: c - controller; api - launch callbacks; cli - requested harness; model - model flag; effort - reasoning flag; note - prompt; images - ordered paths; night - enable overnight instructions.
/// Returns: launch arguments.
#[pyfunction]
pub(super) fn notes_build_agent_argv<'py>(
    c: &Obj<'py>,
    api: &Obj,
    cli: &str,
    model: &Obj,
    effort: &Obj,
    note: &Obj<'py>,
    images: &Obj,
    night: bool,
) -> PyResult<Bound<'py, PyList>> {
    let cli = c.call_method1("_launch_harness_for_model", (cli, model))?;
    let argv = PyList::empty(c.py());
    argv.append(&cli)?;
    let option = c.call_method1("_model_option_for_selection", (&cli, model))?;
    let oa = cli.eq("oa")?;
    let legacy = oa && (model.eq("stealth/ox-alpha")? || model.eq("-hy3")?);
    if model.is_truthy()? && !legacy && !cli.eq("qa")? {
        if option.is_none() {
            if oa {
                argv.append("--model")?;
            }
            argv.append(model)?;
        } else {
            argv.call_method1(
                "extend",
                (api.call_method1("model_launch_args", (option,))?,),
            )?;
        }
    }
    if effort.is_truthy()? {
        argv.append(effort)?;
    }
    for path in images.try_iter()? {
        argv.append("--image")?;
        argv.append(path?)?;
    }
    if night
        || note
            .call_method1("endswith", (api.getattr("NIGHT_MODE_PROMPT_SUFFIX")?,))?
            .is_truthy()?
    {
        let body = api.call_method1("strip_night_mode_suffix", (note,))?;
        argv.append(api.call_method1("append_night_mode_suffix", (body,))?)?;
    } else {
        argv.append(note)?;
    }
    Ok(argv)
}

/// Link a confirmed in-progress note to the launch.
/// Parameters: c - controller; api - environment constants; id - confirmed note.
/// Returns: task linkage mapping.
pub(super) fn linkage<'py>(c: &Obj<'py>, api: &Obj, id: &Obj) -> PyResult<Bound<'py, PyDict>> {
    let env = PyDict::new(c.py());
    let store = c.getattr("in_progress_store")?;
    if !store.is_none() {
        env.set_item(api.getattr("KBW_IN_PROGRESS_NOTE_ID_ENV")?, id)?;
        env.set_item(
            api.getattr("KBW_NOTES_FILE_ENV")?,
            store.getattr("path")?.str()?,
        )?;
    }
    Ok(env)
}

/// Include a link only when the current note belongs to In Progress.
/// Parameters: c - controller; api - environment constants.
/// Returns: linkage mapping or empty dict.
#[pyfunction]
pub(super) fn notes_agent_launch_extra_env<'py>(
    c: &Obj<'py>,
    api: &Obj,
) -> PyResult<Bound<'py, PyDict>> {
    let id = text(c, "_agent_note_id")?;
    let id = id.trim().into_pyobject(c.py())?.into_any();
    if id.is_truthy()?
        && !c.getattr("in_progress_store")?.is_none()
        && find(&c.getattr("in_progress_entries")?, &id)?.is_some()
    {
        return linkage(c, api, &id);
    }
    Ok(PyDict::new(c.py()))
}

/// Select the assigned checkout and apply note-specific instructions.
/// Parameters: c - controller; api - checkout callbacks; entry - launch note; path - supplied directory; note - original prompt; cli - resolved harness; allow - keep explicit worktree.
/// Returns: effective directory and prompt.
fn prepare<'py>(
    c: &Obj<'py>,
    api: &Obj<'py>,
    entry: &Obj<'py>,
    path: &Obj<'py>,
    note: &Obj<'py>,
    cli: &Obj<'py>,
    allow: bool,
) -> PyResult<(Obj<'py>, Obj<'py>)> {
    if entry.is_none() {
        let path = if !allow && path.is_truthy()? {
            api.call_method1("resolve_default_project_checkout", (path,))?
        } else {
            path.clone()
        };
        return Ok((path, note.clone()));
    }
    let path = c.call_method1("_resolve_agent_path_for_note", (entry,))?;
    let worktree = entry.getattr("agent_worktree")?;
    let mut prompt = note.clone();
    if worktree.is_truthy()?
        && api
            .getattr("os")?
            .getattr("path")?
            .call_method1("isdir", (&worktree,))?
            .is_truthy()?
    {
        prompt = prompt.add(api.call_method1("_wip_worktree_prompt", (worktree,))?)?;
    }
    let skills = entry.getattr("dispatch_skills")?;
    if skills.is_truthy()? {
        prompt = api.call_method1("_prepend_dispatch_skills", (prompt, &skills, cli))?;
        event!(c,"notes_mode.py:dispatch_skills_prepended","skills"=>snapshot(&skills)?,"harness"=>cli);
    }
    Ok((path, prompt))
}

/// Resolve valid attachments while skipping rejected cache names.
/// Parameters: c - controller; entry - optional note.
/// Returns: ordered attachment paths.
fn attachments<'py>(c: &Obj<'py>, entry: &Obj) -> PyResult<Bound<'py, PyList>> {
    let paths = PyList::empty(c.py());
    if !entry.is_none() {
        for name in entry.getattr("images")?.try_iter()? {
            match c
                .getattr("image_manager")?
                .call_method1("path_for", (name?,))
                .and_then(|path| path.str())
            {
                Ok(path) => paths.append(path)?,
                Err(err) if err.is_instance_of::<PyValueError>(c.py()) => {
                    let logger = c.getattr("logger")?;
                    if !logger.is_none() {
                        let kw = [("note_id", entry.getattr("id")?)].into_py_dict(c.py())?;
                        logger.call_method(
                            "warn",
                            ("notes_mode.py:agent_image_skipped_invalid_name",),
                            Some(&kw),
                        )?;
                    }
                }
                Err(err) => return Err(err),
            }
        }
    }
    Ok(paths)
}

/// Apply the note's account override without modifying shared placement settings.
/// Parameters: c - controller; api - launch constants; entry - optional note; extra - linkage; codex - whether this is ca; instance - resolved account.
/// Returns: launch environment or None.
fn environment<'py>(
    c: &Obj<'py>,
    api: &Obj,
    entry: &Obj<'py>,
    extra: &Obj<'py>,
    codex: bool,
    instance: &Obj,
) -> PyResult<Obj<'py>> {
    let env = c.call_method1("_workspace_env_for_entry", (entry, extra))?;
    if !codex || (env.is_none() && instance.is_none()) {
        return Ok(env);
    }
    let copy = if env.is_none() {
        PyDict::new(c.py()).into_any()
    } else {
        c.py().import("builtins")?.call_method1("dict", (env,))?
    };
    let key = api.getattr("ACC_CODEX_INSTANCE_ENV")?;
    if instance.is_none() {
        copy.call_method1("pop", (key, c.py().None()))?;
    } else {
        copy.set_item(key, instance.str()?)?;
    }
    Ok(copy)
}

/// Launch a prepared command through the injected terminal callback.
/// Parameters: c - controller; api - launch facade; cli - requested harness; model - model selector; effort - reasoning; note - task; path - working directory; extra - linkage; entry - optional note; allow - keep explicit worktree.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_launch_agent_now<'py>(
    c: &Obj<'py>,
    api: &Obj<'py>,
    cli: &Obj,
    model: &Obj,
    effort: &Obj,
    note: &Obj<'py>,
    path: &Obj<'py>,
    extra: &Obj<'py>,
    entry: &Obj<'py>,
    allow: bool,
) -> PyResult<()> {
    let harness = c.call_method1("_launch_harness_for_model", (cli, model))?;
    if !harness.eq(cli)? {
        event!(c,"notes_mode.py:legacy_model_harness_resolved","previous_harness"=>cli,"harness"=>&harness,"model"=>model);
    }
    let id = if extra.is_truthy()? {
        extra.call_method1("get", (api.getattr("KBW_IN_PROGRESS_NOTE_ID_ENV")?, ""))?
    } else {
        "".into_pyobject(c.py())?.into_any()
    };
    let entry = if entry.is_truthy()? {
        entry.clone()
    } else {
        let key = if id.is_truthy()? {
            id.clone()
        } else {
            c.py()
                .import("builtins")?
                .call_method1("getattr", (c, "_agent_note_id", c.py().None()))?
        };
        c.call_method1("_entry_by_id", (key,))?
    };
    let (path, prompt) = prepare(c, api, &entry, path, note, &harness, allow)?;
    let night = !entry.is_none() && entry.getattr("night_mode")?.is_truthy()?;
    let images = attachments(c, &entry)?;
    let kw = [("night_mode", night)].into_py_dict(c.py())?;
    let argv = c.call_method(
        "_build_agent_argv",
        (&harness, model, effort, prompt, &images),
        Some(&kw),
    )?;
    let end = -((images.len() * 2 + 1) as isize);
    let logged = argv.get_item(pyo3::types::PySlice::new(c.py(), 0, end, 1))?;
    let codex = harness.eq("ca")?;
    let instance = if codex && !entry.is_none() {
        api.call_method1(
            "available_codex_instance",
            (c.call_method1("_effective_codex_instance", (&entry,))?,),
        )?
    } else {
        c.py().None().into_bound(c.py())
    };
    event!(c,"notes_mode.py__launch_agent","argv"=>logged,"cwd"=>&path,"image_count"=>images.len(),"codex_instance"=>&instance,"in_progress_note_id"=>id);
    let env = environment(c, api, &entry, extra, codex, &instance)?;
    let cwd = if path.is_truthy()? {
        path
    } else {
        c.getattr("projects_root")?
    };
    if let Err(err) = c.call_method1("agent_launcher", (argv, cwd, env)) {
        if !err.is_instance_of::<PyException>(c.py()) {
            return Err(err);
        }
        let logger = c.getattr("logger")?;
        if !logger.is_none() {
            let kw = [("error", err.value(c.py()).str()?)].into_py_dict(c.py())?;
            logger.call_method("error", ("notes_mode.py:_launch_agent_failed",), Some(&kw))?;
        }
    }
    Ok(())
}
