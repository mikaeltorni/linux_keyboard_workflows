//! Route confirmed sends without re-entering the model picker.
use super::*;

/// Retry the saved note with the additional context.
/// Parameters: c - controller; api - retry prompt callback.
/// Returns: consumed key.
#[pyfunction]
pub(super) fn notes_launch_retry<'py>(c: &Obj<'py>, api: &Obj) -> PyResult<Obj<'py>> {
    let entry = c.call_method1("_entry_by_id", (c.getattr("_retry_note_id")?,))?;
    c.setattr("_retry_note_id", c.py().None())?;
    c.setattr("mode", "view")?;
    if entry.is_none() || !entry.getattr("agent_harness")?.is_truthy()? {
        event!(c,"notes_mode.py__retry_launch_skipped","reason"=>"note_missing_or_unconfigured");
    } else {
        let context = c.getattr("_retry_editor")?.getattr("buffer")?;
        let prompt = api.call_method1("build_retry_prompt", (entry.getattr("text")?, &context))?;
        let kw = [("prompt_text", prompt)].into_py_dict(c.py())?;
        c.call_method("_instasend_entry", (&entry,), Some(&kw))?;
        event!(c,"notes_mode.py__retry_launched","note_id"=>entry.getattr("id")?,"harness"=>entry.getattr("agent_harness")?,"model"=>entry.getattr("agent_model")?,"effort"=>entry.getattr("agent_effort")?,"extra_context_chars"=>context.call_method0("strip")?.len()?);
    }
    paint(c, "view")?;
    swallowed(c)
}

/// Resolve the optional reasoning choice.
/// Parameters: c - controller.
/// Returns: reasoning flag or None.
fn effort<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    c.py()
        .import("builtins")?
        .call_method1("getattr", (c, "_agent_effort_flag", c.py().None()))
}

/// Send the selected skills to every configured project in selection order.
/// Parameters: c - controller; api - prompt callbacks.
/// Returns: consumed key.
#[pyfunction]
pub(super) fn notes_launch_dispatch_prompt<'py>(c: &Obj<'py>, api: &Obj) -> PyResult<Obj<'py>> {
    let cli = text(c, "_agent_cli")?;
    let model = c.getattr("_agent_model_flag")?;
    let effort = effort(c)?;
    let skills = snapshot(&c.getattr("_dispatch_prompt_skills")?)?;
    let context = c.getattr("_dispatch_prompt_editor")?.getattr("buffer")?;
    let mut launched = 0;
    for id in snapshot(&c.getattr("_dispatch_prompt_projects")?)?.try_iter()? {
        let id = id?;
        let row = find(&c.getattr("_dispatch_prompt_rows")?, &id)?;
        if let Some((_, project)) = row {
            if dispatch::has_repo(&project)? {
                let path = project.getattr("path")?.call_method0("strip")?;
                let body = api.call_method1(
                    "_dispatch_prompt_body",
                    (project.getattr("name")?, &path, &context),
                )?;
                let prompt = api.call_method1("_prepend_dispatch_skills", (body, &skills, &cli))?;
                c.call_method1("_launch_agent_now", (&cli, &model, &effort, prompt, path))?;
                launched += 1;
                continue;
            }
        }
        event!(c,"notes_mode.py__launch_dispatch_prompt_skipped","project_id"=>id);
    }
    event!(c,"notes_mode.py__launch_dispatch_prompt","skills"=>skills,"launched"=>launched,"harness"=>cli);
    c.call_method0("_clear_dispatch_prompt")?;
    c.setattr("_agent_effort_flag", c.py().None())?;
    browse(c)?;
    swallowed(c)
}

/// Capture handoff data before clearing the editor and queueing the worker.
/// Parameters: c - controller; effort - reasoning choice.
/// Returns: None.
fn handoff(c: &Obj, effort: &Obj) -> PyResult<()> {
    let id = c.getattr("_handoff_note_id")?;
    let entry = c.call_method1("_entry_by_id", (&id,))?;
    let note = if entry.is_none() {
        text(c, "_agent_note")?
    } else {
        text(&entry, "text")?
    };
    let session = c.getattr("_handoff_session_id")?;
    let mut path = c.getattr("_handoff_repo_path")?;
    if !path.is_truthy()? {
        path = c.getattr("_agent_path")?;
    }
    if !path.is_truthy()? {
        path = c.getattr("projects_root")?;
    }
    let cli = text(c, "_agent_cli")?;
    let model = c.getattr("_agent_model_flag")?;
    let context = c.getattr("_handoff_editor")?.getattr("buffer")?;
    c.call_method0("_clear_handoff_state")?;
    c.setattr("_agent_effort_flag", c.py().None())?;
    browse(c)?;
    event!(c,"notes_mode.py:chat_handoff_started","note_id"=>&id,"session_id"=>&session,"harness"=>&cli);
    let worker = c.py().import("functools")?.call_method1(
        "partial",
        (
            c.getattr("_run_chat_handoff")?,
            id,
            note,
            session,
            path,
            cli,
            model,
            effort,
            context,
        ),
    )?;
    c.call_method1("_handoff_thread_runner", (worker,))?;
    Ok(())
}

/// Launch promoted notes using separate per-note linkage.
/// Parameters: c - controller; api - linkage constants; ids - marked note identities; effort - reasoning choice.
/// Returns: None.
fn multi(c: &Obj, api: &Obj, ids: &Obj, effort: &Obj) -> PyResult<()> {
    for id in ids.try_iter()? {
        let entry = c.call_method1("_entry_by_id", (id?,))?;
        if entry.is_none() {
            continue;
        }
        let kw = PyDict::new(c.py());
        kw.set_item(
            "extra_env",
            terminal::linkage(c, api, &entry.getattr("id")?)?,
        )?;
        kw.set_item("entry", &entry)?;
        let path = c.call_method1("_resolve_agent_path_for_note", (&entry,))?;
        c.call_method(
            "_launch_agent_now",
            (
                text(c, "_agent_cli")?,
                c.getattr("_agent_model_flag")?,
                effort,
                entry.getattr("text")?,
                path,
            ),
            Some(&kw),
        )?;
    }
    event!(c,"notes_mode.py__launch_agent_multi","count"=>ids.len()?,"harness"=>c.getattr("_agent_cli")?);
    Ok(())
}

/// Route the confirmed choice to its launch source.
/// Parameters: c - controller; api - launch callbacks.
/// Returns: route decision.
#[pyfunction]
pub(super) fn notes_launch_agent<'py>(c: &Obj<'py>, api: &Obj) -> PyResult<Obj<'py>> {
    let effort = effort(c)?;
    if c.getattr("_dispatch_prompt_stage")?.eq("launch")? {
        return c.call_method0("_launch_dispatch_prompt");
    }
    let path = c.getattr("_agent_worktree_launch")?;
    if path.is_truthy()? {
        c.setattr("_agent_worktree_launch", c.py().None())?;
        c.setattr("_agent_effort_flag", c.py().None())?;
        let kw = [("allow_worktree_path", true)].into_py_dict(c.py())?;
        let prompt = api.call_method1("_worktree_agent_prompt", (&path,))?;
        c.call_method(
            "_launch_agent_now",
            (
                text(c, "_agent_cli")?,
                c.getattr("_agent_model_flag")?,
                effort,
                prompt,
                &path,
            ),
            Some(&kw),
        )?;
        event!(c,"notes_mode.py:worktree_agent_launched","path"=>path,"harness"=>c.getattr("_agent_cli")?);
        c.setattr("mode", "worktree_diff")?;
        paint(c, "worktree_diff")?;
        return swallowed(c);
    }
    if c.getattr("_handoff_session_id")?.is_truthy()?
        && c.getattr("_handoff_note_id")?.is_truthy()?
    {
        handoff(c, &effort)?;
        return swallowed(c);
    }
    let ids = snapshot(&c.getattr("_agent_multi_ids")?)?;
    c.setattr("_agent_multi_ids", PyList::empty(c.py()))?;
    if ids.is_truthy()? {
        multi(c, api, &ids, &effort)?;
    } else {
        c.call_method0("_promote_agent_send_note_to_in_progress")?;
        let kw =
            [("extra_env", c.call_method0("_agent_launch_extra_env")?)].into_py_dict(c.py())?;
        c.call_method(
            "_launch_agent_now",
            (
                text(c, "_agent_cli")?,
                c.getattr("_agent_model_flag")?,
                effort,
                text(c, "_agent_note")?,
                c.getattr("_agent_path")?,
            ),
            Some(&kw),
        )?;
    }
    c.setattr("_agent_effort_flag", c.py().None())?;
    browse(c)?;
    swallowed(c)
}
