//! Transfer decisions. ACC owns compaction unless the binary is missing.
use super::*;

/// Refresh the visible size estimate using only already available text.
/// Parameters: c - controller; api - token estimator.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_refresh_transfer_token_estimate_from_prompt(
    c: &Obj,
    api: &Obj,
) -> PyResult<()> {
    let editor = c.getattr("_transfer_editor")?;
    let parts = [
        text(&editor, "buffer")?,
        text(c, "_transfer_transcript_preview")?,
    ];
    let body = parts
        .into_iter()
        .filter(|s| !s.is_empty())
        .collect::<Vec<_>>()
        .join("\n");
    c.setattr(
        "_transfer_token_estimate",
        api.call_method1("estimate_transfer_tokens", (body,))?,
    )
}

/// Restore the transfer screen after a shared model edit.
/// Parameters: c - controller.
/// Returns: consumed key.
#[pyfunction]
pub(super) fn notes_stay_in_transfer_after_model_edit<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    c.setattr("mode", "transfer")?;
    paint(c, "transfer")?;
    swallowed(c)
}

/// Mark the note only after an accepted transfer.
/// Parameters: c - controller; fields - transfer arguments; via - launch route.
/// Returns: None.
fn accepted(c: &Obj, fields: &Obj, via: &str) -> PyResult<()> {
    let id = fields.get_item("note_id")?;
    c.call_method1("_mark_note_transferred", (&id,))?;
    event!(c,"notes_mode.py__transfer_launched","note_id"=>id,"worktree"=>fields.get_item("worktree")?,"via"=>via);
    Ok(())
}

/// Capture a missing-binary fallback transcript without blocking the input thread.
/// Parameters: c - worker controller; fields - transfer arguments.
/// Returns: transcript or None.
fn capture<'py>(c: &Obj<'py>, fields: &Obj<'py>) -> PyResult<Obj<'py>> {
    let session = fields.get_item("session_id")?;
    if session.is_truthy()? {
        match c.call_method1("_chat_capturer", (session,)) {
            Ok(data) => return Ok(data),
            Err(err) if err.is_instance_of::<PyException>(c.py()) => {
                event!(c,"notes_mode.py__transfer_capture_failed","note_id"=>fields.get_item("note_id")?,"error"=>err.value(c.py()).str()?);
            }
            Err(err) => return Err(err),
        }
    }
    Ok(c.py().None().into_bound(c.py()))
}

/// Validate the local fallback against the existing transfer policy.
/// Parameters: c - worker controller; api - transfer callbacks; fields - transfer arguments.
/// Returns: None.
fn fallback<'py>(c: &Obj<'py>, api: &Obj<'py>, fields: &Bound<'py, PyDict>) -> PyResult<()> {
    let args = fields.as_any();
    let transcript = capture(c, args)?;
    let compact = args.get_item("compact")?;
    let available = transcript.is_truthy()?;
    let body = if compact.is_truthy()? && available {
        api.call_method1("compact_transcript_text", (&transcript,))?
    } else {
        c.py().None().into_bound(c.py())
    };
    let check = PyDict::new(c.py());
    check.set_item("user_prompt", args.get_item("user_prompt")?)?;
    check.set_item("compact", compact)?;
    check.set_item("transcript_available", available)?;
    check.set_item("compact_text", &body)?;
    let result = api.call_method("transfer_launch_allowed", (), Some(&check))?;
    if !result.get_item(0)?.is_truthy()? {
        event!(c,"notes_mode.py__transfer_launch_refused","note_id"=>args.get_item("note_id")?,"reason"=>result.get_item(1)?);
        return Ok(());
    }
    let local = fields.copy()?;
    local.del_item("session_id")?;
    local.set_item("transcript", transcript)?;
    local.set_item("compact_body", body)?;
    c.call_method("_run_transfer_launch_fallback", (), Some(&local))?;
    Ok(())
}

/// Dispatch transfer to ACC or its local fallback on a missing binary.
/// Parameters: c - worker controller; api - transfer callbacks; fields - typed transfer arguments.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_run_transfer_launch<'py>(
    c: &Obj<'py>,
    api: &Obj<'py>,
    fields: &Bound<'py, PyDict>,
) -> PyResult<()> {
    let argv_fields = fields.copy()?;
    let binary = api.call_method0("resolve_acc_binary")?;
    if binary.is_truthy()? {
        argv_fields.set_item("binary", binary)?;
    } else {
        argv_fields.set_item("binary", "agent-command-center")?;
    }
    argv_fields.set_item("prompt", argv_fields.call_method1("pop", ("user_prompt",))?)?;
    argv_fields.set_item("compact", fields.as_any().get_item("compact")?.is_truthy()?)?;
    let argv = api.call_method("build_acc_transfer_argv", (), Some(&argv_fields))?;
    let result = api.call_method1("invoke_acc_transfer", (argv,))?;
    if result.getattr("ok")?.is_truthy()? {
        return accepted(c, fields, "acc");
    }
    let detail = result.getattr("detail")?;
    if detail.eq("acc_binary_missing")? {
        return fallback(c, api, fields);
    }
    let stderr = text(&result, "stderr")?
        .chars()
        .take(300)
        .collect::<String>();
    event!(c,"notes_mode.py__transfer_acc_failed","note_id"=>fields.as_any().get_item("note_id")?,"returncode"=>result.getattr("returncode")?,"detail"=>detail,"stderr"=>stderr);
    Ok(())
}

/// Package an optional transcript and compose local launch instructions.
/// Parameters: api - packaging callback; fields - local transfer arguments; builder - shared prompt builder.
/// Returns: agent prompt.
fn prompt<'py>(api: &Obj<'py>, fields: &Obj<'py>, builder: &Obj<'py>) -> PyResult<Obj<'py>> {
    let transcript = fields.get_item("transcript")?;
    let compact = fields.get_item("compact")?.is_truthy()?;
    let body = fields.get_item("compact_body")?;
    let worktree = fields.get_item("worktree")?;
    let path = if transcript.is_truthy()? {
        let kw = [("compact_body", compact.then_some(&body))].into_py_dict(api.py())?;
        api.call_method(
            "package_transcript_markdown",
            (&worktree, transcript),
            Some(&kw),
        )?
    } else {
        api.py().None().into_bound(api.py())
    };
    let options = PyDict::new(api.py());
    options.set_item("worktree_path", worktree)?;
    options.set_item("user_prompt", fields.get_item("user_prompt")?)?;
    options.set_item("transcript_path", path)?;
    options.set_item("compact", compact && body.is_truthy()?)?;
    options.set_item("note_text", fields.get_item("note_text")?)?;
    builder.call((), Some(&options))
}

/// Launch locally in the chosen worktree, preserving task linkage.
/// Parameters: c - worker controller; api - launch callbacks; fields - local transfer arguments; builder - prompt callback.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_run_transfer_launch_fallback<'py>(
    c: &Obj<'py>,
    api: &Obj<'py>,
    fields: &Obj<'py>,
    builder: &Obj<'py>,
) -> PyResult<()> {
    let prompt = prompt(api, fields, builder)?;
    let mut cli = fields.get_item("harness")?;
    if !cli.is_truthy()? {
        cli = "ca".into_pyobject(c.py())?.into_any();
    }
    let model = fields.get_item("model")?;
    let flag = c.call_method1("_agent_model_flag_for", (&cli, &model))?;
    let effort = c.call_method1(
        "_agent_effort_flag_for",
        (&cli, fields.get_item("effort")?, model),
    )?;
    let env = PyDict::new(c.py());
    let id = fields.get_item("note_id")?;
    env.set_item(api.getattr("KBW_IN_PROGRESS_NOTE_ID_ENV")?, &id)?;
    let file = fields.get_item("notes_file")?;
    if file.is_truthy()? {
        env.set_item(api.getattr("KBW_NOTES_FILE_ENV")?, file)?;
    }
    let worktree = fields.get_item("worktree")?;
    let result = c
        .call_method1("_build_agent_argv", (cli, flag, effort, prompt))
        .and_then(|argv| c.call_method1("agent_launcher", (argv, worktree, env)));
    match result {
        Ok(_) => accepted(c, fields, "fallback"),
        Err(err) if err.is_instance_of::<PyException>(c.py()) => {
            event!(c,"notes_mode.py__transfer_fallback_failed","note_id"=>id,"error"=>err.value(c.py()).str()?);
            Ok(())
        }
        Err(err) => Err(err),
    }
}
