use super::*;

/// Apply a line-editor command or insert the character from the current layout.
/// Parameters: c - controller; k - current press; context - active input screen.
/// Returns: None.
pub(super) fn type_key(c: &Obj, k: &Key, context: &str) -> PyResult<()> {
    trace!("c=<notes> k=<private> context={context}");
    let (field, screen, insert) = match context {
        "project_config" => ("_project_name_editor", "project_config", true),
        "project_label" => ("_project_label_editor", "project_config", true),
        "project_rename" => ("_project_rename_editor", "project_rename", true),
        "project_delete" => ("_project_delete_name_editor", "project_delete", true),
        "goal_refinement" => ("_goal_answer_editor", "goal_refinement", !(k.ctrl || k.alt)),
        "task_split_prompt" => (
            "_task_split_prompt_editor",
            "task_split_prompt",
            !(k.ctrl || k.alt),
        ),
        "retry_prompt" => ("_retry_editor", "retry_prompt", true),
        "transfer" => ("_transfer_editor", "transfer", true),
        "dispatch_prompt" => ("_dispatch_prompt_editor", "dispatch_prompt", true),
        "group_config" => ("_group_name_editor", "group_config", true),
        "tag_config" => ("_tag_name_editor", "tag_config", true),
        "agent" => ("_handoff_editor", "agent_menu", !k.ctrl),
        _ => ("_editor", "view", !(k.ctrl || k.alt || k.meta)),
    };
    let name = context.starts_with("project_") || matches!(context, "group_config" | "tag_config");
    let editor = c.getattr(field)?;
    let mut changed = editor
        .call_method1("apply_editing_key", (k.code, k.ctrl))?
        .is_truthy()?;
    if !changed && insert {
        if !name
            && !matches!(
                context,
                "text_edit" | "goal_refinement" | "task_split_prompt"
            )
            && k.is("KEY_SPACE")?
        {
            editor.call_method1("insert", (" ",))?;
            changed = true;
        } else {
            let ch = c.call_method1("_resolve_char", (k.code, &k.shift, k.caps))?;
            let resolved = if name { !ch.is_none() } else { ch.is_truthy()? };
            if resolved {
                editor.call_method1("insert", (ch,))?;
                changed = true;
            }
        }
    }
    if changed {
        if context == "transfer" {
            c.call_method0("_refresh_transfer_token_estimate_from_prompt")?;
        }
        match context {
            "project_delete" => {
                c.call_method0("_show_project_delete_confirm_popup")?;
            }
            "task_split_prompt" => {
                c.call_method0("_refresh_task_split_prompt")?;
            }
            _ => paint(c, screen)?,
        }
    }
    trace!("result=()");
    Ok(())
}

/// Apply metadata shortcuts while preserving inline editing after reordering.
/// Parameters: c - controller; k - current press.
/// Returns: the action result or None for ordinary typing.
fn metadata<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let kwargs = PyDict::new(c.py());
    kwargs.set_item("left_ctrl_down", k.left)?;
    kwargs.set_item("right_ctrl_down", k.right)?;
    let result = c.call_method(
        "_apply_text_edit_metadata_key",
        (k.code, k.ctrl, k.alt, k.meta),
        Some(&kwargs),
    )?;
    if !result.is_none() {
        c.setattr("mode", "text_edit")?;
        c.call_method0("_reselect_editing_note")?;
    }
    trace!("result=<route>");
    Ok(result)
}

/// Route text editing and retry confirmation.
/// Parameters: c - controller; k - current press; retry - use retry context.
/// Returns: routing decision.
pub(super) fn editor<'py>(c: &Obj<'py>, k: &Key, retry: bool) -> Decision<'py> {
    trace!("c=<notes> k=<private> retry={retry}");
    let result = if retry && k.enter {
        c.call_method0("_launch_retry")?
    } else if retry && k.is("KEY_ESC")? {
        event!(c,"notes_mode.py__retry_prompt_cancelled","note_id"=>c.getattr("_retry_note_id")?);
        c.setattr("_retry_note_id", c.py().None())?;
        c.setattr("mode", "view")?;
        paint(c, "view")?;
        swallowed(c)?
    } else if k.enter && k.shift.is_truthy()? && !k.alt {
        c.getattr("_editor")?.call_method1("insert", ("\n",))?;
        c.getattr("logger")?
            .call_method1("info", ("notes_mode.py:text_edit_newline",))?;
        paint(c, "view")?;
        swallowed(c)?
    } else if k.enter || k.is("KEY_ESC")? {
        c.call_method(
            "_exit_text_edit",
            (),
            Some(&[("save", true)].into_py_dict(c.py())?),
        )?
    } else {
        let handled = if !retry && !history(c)? {
            metadata(c, k)?
        } else {
            c.py().None().into_bound(c.py())
        };
        if handled.is_none() {
            type_key(c, k, if retry { "retry_prompt" } else { "text_edit" })?;
            swallowed(c)?
        } else {
            handled
        }
    };
    trace!("result=<route>");
    Ok(result)
}
