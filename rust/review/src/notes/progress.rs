//! Progress and review screens for project and task generation.
use super::*;

/// Build the common heading and progress bar.
/// Parameters: f - display facade; progress - live progress; title - heading.
/// Returns: first three lines.
fn heading(f: &Obj, progress: Obj, title: String) -> PyResult<String> {
    trace!("f=<module> progress=<private> title=<private>");
    let percent = progress.getattr("percent")?;
    let bar = f.call_method(
        "format_progress_bar",
        (&percent,),
        Some(&[("width", 24)].into_py_dict(f.py())?),
    )?;
    let text = format!(
        "{title}\n{bar} {percent}%\n{}",
        progress.getattr("message")?
    );
    trace!("result=<private>");
    Ok(text)
}

/// Show project export completion and clipboard state.
/// Parameters: c - notes controller; f - display facade.
/// Returns: project export screen.
#[pyfunction]
pub fn render_project_export(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let name = c.call_method1(
        "_project_metrics_for_name",
        (c.getattr("_project_export_project_name")?,),
    )?;
    let mut text = heading(
        f,
        c.getattr("_project_export_progress")?,
        format!("📋 project features export — {name}"),
    )?;
    let result = c.getattr("_project_export_result")?;
    if result.is_none() {
        text.push_str("\nCollecting notes and compressing with Qwen Flash in the background.\n←/esc-back (compression continues)");
    } else {
        let copied = c.getattr("_project_export_clipboard_success")?;
        if result.getattr("status")?.eq(f.getattr("STATUS_OK")?)?
            && copied.is_instance_of::<pyo3::types::PyBool>()
            && copied.is_truthy()?
        {
            let doc = result.getattr("document")?;
            let chars = if doc.is_truthy()? { doc.len()? } else { 0 };
            let tokens = f.call_method1("estimate_export_tokens", (chars,))?;
            let count = result.getattr("note_count")?;
            let plural = if count.eq(1)? { "" } else { "s" };
            text.push_str(&format!("\nCopied {count} note{plural} as a features list ({chars} characters · ~{tokens} tokens)"));
        } else {
            text.push_str(&format!(
                "\n⚠ {}",
                c.call_method1("_project_export_error_message", (result, copied))?
            ));
        }
        text.push_str("\nenter/←/esc-back");
    }
    trace!("result=<private>");
    Ok(text)
}

/// Show system prompt generation and the local destination.
/// Parameters: c - notes controller; f - display facade.
/// Returns: prompt screen.
#[pyfunction]
pub fn render_project_prompt(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let name = c.call_method1(
        "_project_metrics_for_name",
        (c.getattr("_project_prompt_project_name")?,),
    )?;
    let mut text = heading(
        f,
        c.getattr("_project_prompt_progress")?,
        format!("🧭 project system prompt — {name}"),
    )?;
    let result = c.getattr("_project_prompt_result")?;
    if result.is_none() {
        text.push_str("\nReading notes, model output, file writes, and Git run in background.\n←/esc-back (generation continues)");
    } else {
        if matches!(
            result.getattr("status")?.extract::<String>()?.as_str(),
            "created" | "updated" | "tracked" | "unchanged"
        ) {
            text.push_str(&format!(
                "\nSaved {} characters",
                result.getattr("characters")?
            ));
            let commit = result.getattr("master_commit")?;
            if commit.is_truthy()? {
                text.push_str(&format!(
                    "\nLocal master {:.12}",
                    commit.extract::<String>()?
                ));
            }
            let path = result.getattr("path")?;
            if !path.is_none() {
                text.push_str(&format!(
                    "\nNOTES/{}/{}",
                    f.getattr("PROJECT_PROMPTS_DIR")?,
                    path.getattr("name")?
                ));
            }
        } else {
            text.push_str(&format!(
                "\n⚠ {}",
                c.call_method1("_project_prompt_error_message", (result,))?
            ));
        }
        text.push_str("\nenter/←/esc-back");
    }
    trace!("result=<private>");
    Ok(text)
}

/// Append the numbered proposals or questions.
/// Parameters: text - screen buffer; items - proposals; notes - items have a text attribute.
/// Returns: None.
fn numbered(text: &mut String, items: Obj, notes: bool) -> PyResult<()> {
    trace!("text=<private> items=<private> notes={notes}");
    for (i, item) in items.try_iter()?.enumerate() {
        let item = item?;
        let value = if notes { item.getattr("text")? } else { item };
        text.push_str(&format!("\n{}. {value}", i + 1));
    }
    trace!("result=()");
    Ok(())
}

/// Prefer the service's detail to its status code.
/// Parameters: result - failed proposal.
/// Returns: warning line.
fn warning(result: &Obj) -> PyResult<String> {
    trace!("result=<private>");
    let detail = result.getattr("detail")?;
    let label = if detail.is_truthy()? {
        detail
    } else {
        result.getattr("status")?
    };
    let text = format!("\n⚠ {label}");
    trace!("result=<private>");
    Ok(text)
}

/// Present questions or a proposed goal.
/// Parameters: c - notes controller; f - display facade.
/// Returns: refinement screen.
#[pyfunction]
pub fn render_goal_refinement(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let count = c.getattr("_goal_refinement_targets")?.len()?;
    let mut text = heading(
        f,
        c.getattr("_goal_refinement_progress")?,
        format!("🧭 improve notes toward a Goal — {count} selected"),
    )?;
    if c.getattr("_goal_refinement_running")?.is_truthy()? {
        text.push_str(if c.getattr("_goal_refinement_applying")?.is_truthy()? {
            "\nApplying accepted improvement in background.\nPlease wait"
        } else {
            "\nProject summary and Qwen generation run in background.\nesc-cancel"
        });
    } else {
        let result = c.getattr("_goal_refinement_result")?;
        if !result.is_none() {
            if result.getattr("status")?.eq("questions")? {
                text.push_str("\nAnswer every question together; append any further instructions:");
                numbered(&mut text, result.getattr("questions")?, false)?;
                text.push_str(&format!(
                    "\nAnswer: {}\nenter-refine · esc-cancel",
                    c.getattr("_goal_answer_editor")?.call_method0("render")?
                ));
            } else if result.getattr("status")?.eq("ready")? {
                text.push_str("\nProposed concise directions:");
                numbered(&mut text, result.getattr("refined_notes")?, true)?;
                text.push_str("\nQwen Flash generated only the improved Goal text.\nAgent model is chosen later when sending the note with Enter.\nenter-apply · esc-cancel");
            } else {
                text.push_str(&warning(&result)?);
                text.push_str("\nenter/esc-back");
            }
        }
    }
    trace!("result=<private>");
    Ok(text)
}

/// Display generation and child-task proposals.
/// Parameters: c - notes controller; _f - display facade.
/// Returns: split screen.
#[pyfunction]
pub fn render_task_split(c: &Obj, _f: &Obj) -> PyResult<String> {
    trace!("c=<private> _f=<module>");
    let mut text = "✂ split task with AI".to_owned();
    if c.getattr("_task_split_running")?.is_truthy()? {
        text.push_str(if c.getattr("_task_split_applying")?.is_truthy()? {
            "\nApplying accepted tasks…\nPlease wait"
        } else {
            "\nGenerating tasks in background…\nesc-cancel"
        });
    } else {
        let result = c.getattr("_task_split_result")?;
        if result.is_none() {
            text.push_str("\nNo proposal available.");
        } else if result.getattr("status")?.eq("ready")? {
            let target = c.getattr("_task_split_target")?;
            if !target.is_none() {
                text.push_str(&format!("\nOriginal task:\n{}\n", target.getattr("text")?));
            }
            let tasks = result.getattr("tasks")?;
            text.push_str(&format!("\n{} proposed tasks:", tasks.len()?));
            numbered(&mut text, tasks, false)?;
            text.push_str("\nenter-replace parent · r-reprompt · esc-cancel");
        } else {
            text.push_str(&warning(&result)?);
            text.push_str("\nesc-back");
        }
    }
    trace!("result=<private>");
    Ok(text)
}

/// Render the revision prompt editor.
/// Parameters: c - notes controller; _f - display facade.
/// Returns: split prompt screen.
#[pyfunction]
pub fn render_task_split_prompt(c: &Obj, _f: &Obj) -> PyResult<String> {
    trace!("c=<private> _f=<module>");
    let editor = c
        .getattr("_task_split_prompt_editor")?
        .call_method0("render")?;
    let text=format!("Revise task split\nAsk for more tasks, extra features, different boundaries, etc.\n> {editor}\nenter-regenerate · esc-keep current proposal");
    trace!("result=<private>");
    Ok(text)
}

/// Show the current todo and its project.
/// Parameters: c - notes controller; _f - display facade.
/// Returns: backlog review screen.
#[pyfunction]
pub fn render_backlog_review(c: &Obj, _f: &Obj) -> PyResult<String> {
    trace!("c=<private> _f=<module>");
    let entries = c.getattr("_backlog_review_entries")?;
    let count = entries.len()?;
    let index = c.getattr("_backlog_review_index")?.extract::<usize>()?;
    let mut text = "📋 Backlog review".to_owned();
    if count == 0 {
        text.push_str("\nNo todo tasks to review.\nesc-close");
    } else if index >= count {
        text.push_str(&format!(
            "\nReviewed {count}/{count} todo tasks.\n←-previous · esc-close"
        ));
    } else {
        let target = entries.get_item(index)?;
        text.push_str(&format!(" {}/{count}", index + 1));
        if c.getattr("_backlog_review_unavailable_ids")?
            .contains(target.getattr("id")?)?
        {
            text.push_str("\nThis original Todo was split or moved out of Todo.");
        } else {
            let project = find_project(c, &target.getattr("project")?)?;
            let name = match project {
                Some(item) => item.getattr("name")?.to_string(),
                None => "No project".to_string(),
            };
            text.push_str(&format!("\nProject: {name}\n\n{}\n\nF8-improve with project context · F12-split with project context",target.getattr("text")?));
        }
        text.push_str("\n→/Enter-next · ←-previous · esc-close");
    }
    trace!("result=<private>");
    Ok(text)
}
