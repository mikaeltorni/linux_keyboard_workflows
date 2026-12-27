use super::*;

/// Adjust transfer model settings while keeping the prompt open.
/// Parameters: c - controller; k - private press.
/// Returns: whether a model shortcut matched.
fn model(c: &Obj, k: &Key) -> PyResult<bool> {
    trace!("c=<notes> k=<private>");
    let mut handled = false;
    if k.alt {
        if k.shortcut("MODEL_CLEAR_KEYCODE")? {
            c.call_method0("_clear_selected_model")?;
            handled = true;
        } else {
            for (back, next, method, down, up) in [
                (
                    "MODEL_CYCLE_BACK_KEYCODE",
                    "MODEL_CYCLE_FWD_KEYCODE",
                    "_cycle_selected_model",
                    "back",
                    "forward",
                ),
                (
                    "MODEL_PROVIDER_BACK_KEYCODE",
                    "MODEL_PROVIDER_FWD_KEYCODE",
                    "_skip_selected_provider",
                    "back",
                    "forward",
                ),
                (
                    "REASONING_EFFORT_DOWN_KEYCODE",
                    "REASONING_EFFORT_UP_KEYCODE",
                    "_nudge_selected_reasoning_effort",
                    "down",
                    "up",
                ),
            ] {
                let direction = if k.shortcut(back)? {
                    down
                } else if k.shortcut(next)? {
                    up
                } else {
                    continue;
                };
                c.call_method1(method, (direction,))?;
                handled = true;
                break;
            }
        }
    }
    trace!("result={handled}");
    Ok(handled)
}

/// Route transfer editing, compact mode and worktree selection.
/// Parameters: c - controller; k - private press.
/// Returns: routing decision.
pub(super) fn transfer<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let result = if k.is("KEY_ESC")? || k.horizontal == Some(-1) {
        c.call_method0("_leave_transfer_mode")?
    } else if model(c, k)? {
        c.call_method0("_stay_in_transfer_after_model_edit")?
    } else if scroll(
        c,
        k,
        &c.getattr("_worktree_choices")?,
        "_worktree_cursor",
        "transfer",
    )? {
        swallowed(c)?
    } else if k.shortcut("TRANSFER_COMPACT_TOGGLE_KEYCODE")?
        && c.getattr("_transfer_section")?.eq("in_progress")?
    {
        let compact = !c.getattr("_transfer_compact")?.is_truthy()?;
        c.setattr("_transfer_compact", compact)?;
        event!(c,"notes_mode.py__transfer_compact_toggle","compact"=>compact);
        paint(c, "transfer")?;
        swallowed(c)?
    } else if k.enter {
        c.call_method0("_confirm_transfer")?
    } else {
        text::type_key(c, k, "transfer")?;
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}

/// Route the agent picker or edit receiver guidance during a handoff.
/// Parameters: c - controller; k - private press.
/// Returns: routing decision.
pub(super) fn select<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let rows = c.call_method0("_agent_options")?;
    let result = if scroll(c, k, &rows, "_agent_cursor", "agent_menu")? {
        swallowed(c)?
    } else if !c.getattr("_handoff_session_id")?.is_none() {
        if k.enter && rows.is_truthy()? {
            c.call_method1("_advance_agent_stage", (rows,))?
        } else if k.is("KEY_ESC")? {
            c.call_method0("_retreat_agent_stage")?
        } else {
            text::type_key(c, k, "agent")?;
            swallowed(c)?
        }
    } else if k.is("KEY_R")? && c.getattr("_agent_stage")?.eq("project")? && rows.is_truthy()? {
        let index = c
            .getattr("_agent_cursor")?
            .extract::<isize>()?
            .min(rows.len()? as isize - 1);
        c.call_method(
            "_enter_project_repo",
            (rows.get_item(index)?.get_item(1)?,),
            Some(&[("return_to", "agent")].into_py_dict(c.py())?),
        )?
    } else if k.cancel || k.horizontal == Some(-1) {
        c.call_method0("_retreat_agent_stage")?
    } else {
        let count = rows.len()?;
        let slot = digit(k)?.filter(|s| *s < count);
        if let Some(index) = slot {
            c.setattr("_agent_cursor", index)?;
        }
        if slot.is_some() || ((k.enter || k.horizontal == Some(1)) && count > 0) {
            c.call_method1("_advance_agent_stage", (rows,))?
        } else {
            swallowed(c)?
        }
    };
    trace!("result=<route>");
    Ok(result)
}

/// Confirm, redirect or cancel sending an untagged note.
/// Parameters: c - controller; k - private press.
/// Returns: routing decision.
pub(super) fn untagged<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let result = if k.alt && k.is("KEY_R")? {
        c.call_method0("_change_agent_untagged_folder")?
    } else if k.alt && k.enter {
        c.call_method0("_send_agent_untagged_to_folder")?
    } else if k.enter || k.cancel {
        let pending = c.getattr("_pending_agent_untagged")?;
        if k.cancel {
            event!(c, "notes_mode.py__cancel_agent_untagged_send");
        }
        c.setattr("_pending_agent_untagged", c.py().None())?;
        c.call_method0("_hide_confirm_popup")?;
        if k.enter {
            let id = if pending.is_none() {
                pending
            } else {
                pending.get_item("id")?
            };
            event!(c,"notes_mode.py__confirm_agent_untagged_send","note_id"=>&id);
            c.call_method1("_enter_agent_project_picker", (id,))?
        } else {
            paint(c, "view")?;
            swallowed(c)?
        }
    } else {
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}
