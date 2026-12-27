//! Project service failures and prompt clipboard publication.
use super::*;

/// Format a project service failure.
/// Parameters: api - service facade; result - response; clipboard - write outcome; prompt - prompt operation.
/// Returns: concise failure message.
#[pyfunction]
pub(super) fn notes_project_error_message(
    api: &Obj,
    result: &Obj,
    clipboard: Option<bool>,
    prompt: bool,
) -> PyResult<String> {
    trace!("api=<facade> result=<private> clipboard={clipboard:?} prompt={prompt}");
    let message = if result.is_none() {
        "Project export failed".into()
    } else {
        let status = result.getattr("status")?;
        let text: String = status.extract()?;
        match text.as_str() {
            _ if !prompt && status.eq(api.getattr("STATUS_OK")?)? && clipboard == Some(false) => {
                "Compression succeeded but clipboard write failed".into()
            }
            "no_key" => "No OPENROUTER_API_KEY configured".into(),
            "rate_limited" => "OpenRouter rate limited the request".into(),
            "out_of_credits" => "OpenRouter account is out of credits".into(),
            "empty" if !prompt => "Model returned an empty features list".into(),
            "git_notes_required" if prompt => "Git-backed NOTES repository required".into(),
            "project_repo_required" if prompt => {
                "Tag this project with its Git repository first".into()
            }
            "master_required" if prompt => {
                "The tagged repository needs a local master branch".into()
            }
            "baseline_commit_missing" if prompt => {
                "The prompt's recorded master commit is unavailable".into()
            }
            "git_context_failed" if prompt => {
                "Could not read the complete local-master changes".into()
            }
            _ => {
                let detail = result.getattr("detail")?;
                if prompt && text == "commit_failed" {
                    if detail.is_truthy()? {
                        detail.extract()?
                    } else {
                        "Markdown saved, but NOTES Git commit failed".into()
                    }
                } else if detail.is_truthy()? {
                    detail.extract::<String>()?.chars().take(240).collect()
                } else {
                    format!(
                        "Project {} failed ({text})",
                        if prompt { "prompt" } else { "export" }
                    )
                }
            }
        }
    };
    trace!("result=<private>");
    Ok(message)
}

/// Report clipboard skip reasons without exposing prompt content.
/// Parameters: c - controller; status - service state; reason - skip reason.
/// Returns: None.
fn skip(c: &Obj, status: &str, reason: &str) -> PyResult<()> {
    trace!("c=<notes> status={status} reason={reason}");
    let args = [("status", status), ("reason", reason)].into_py_dict(c.py())?;
    c.getattr("logger")?.call_method(
        "info",
        ("notes_mode.py:project_prompt_clipboard_skip",),
        Some(&args),
    )?;
    trace!("result=()");
    Ok(())
}

/// Report a clipboard exception without exposing prompt content.
/// Parameters: c - controller; stage - failed operation; error - Python exception.
/// Returns: None.
fn warn(c: &Obj, stage: &str, error: PyErr) -> PyResult<()> {
    trace!("c=<notes> stage={stage} error=<private>");
    let args = [("error", error.value(c.py()).str()?)].into_py_dict(c.py())?;
    c.getattr("logger")?.call_method(
        "warn",
        (format!(
            "notes_mode.py:project_prompt_clipboard_{stage}_failed"
        ),),
        Some(&args),
    )?;
    trace!("result=()");
    Ok(())
}

/// Publish successful prompt bodies from the project worker.
/// Parameters: c - controller; result - service response.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_copy_project_prompt_body_to_clipboard(c: &Obj, result: &Obj) -> PyResult<()> {
    trace!("c=<notes> result=<private>");
    let status: String = result.getattr("status")?.extract()?;
    if !matches!(
        status.as_str(),
        "created" | "updated" | "tracked" | "unchanged"
    ) {
        skip(c, &status, "unsuccessful")?;
    } else if c.getattr("clipboard_manager")?.is_none() {
        skip(c, &status, "no_clipboard_manager")?;
    } else {
        match c
            .getattr("project_prompt_service")?
            .call_method1("context_from_result", (result,))
        {
            Err(e) if e.is_instance_of::<PyException>(c.py()) => warn(c, "context", e)?,
            Err(e) => return Err(e),
            Ok(body) if !body.is_instance_of::<pyo3::types::PyString>() || body.is_empty()? => {
                skip(c, &status, "empty_body")?
            }
            Ok(body) => {
                let success = match c
                    .getattr("clipboard_manager")?
                    .call_method1("write_text", (&body,))
                    .and_then(|v| v.is_truthy())
                {
                    Ok(value) => value,
                    Err(e) if e.is_instance_of::<PyException>(c.py()) => {
                        warn(c, "write", e)?;
                        false
                    }
                    Err(e) => return Err(e),
                };
                let args = PyDict::new(c.py());
                args.set_item("success", success)?;
                args.set_item("characters", body.len()?)?;
                args.set_item("project_id", c.getattr("_project_prompt_project_id")?)?;
                c.getattr("logger")?.call_method(
                    "info",
                    ("notes_mode.py:project_prompt_clipboard",),
                    Some(&args),
                )?;
            }
        }
    }
    trace!("result=()");
    Ok(())
}
