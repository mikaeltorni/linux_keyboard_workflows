use super::*;

/// Resolve the original-text confirmation and refresh the current list.
/// Parameters: c - controller; k - private press.
/// Returns: consumed decision.
pub(super) fn restore<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let pending = c.getattr("_pending_original_restore")?;
    if k.enter || k.cancel {
        if !k.enter {
            event!(c, "notes_mode.py__cancel_original_restore");
        }
        c.setattr("_pending_original_restore", c.py().None())?;
        c.call_method0("_hide_confirm_popup")?;
        if k.enter {
            if !pending.is_none() {
                let id = pending.get_item("id")?;
                let restored = pending
                    .get_item("store")?
                    .call_method1("restore_original_by_id", (&id,))?;
                event!(c,"notes_mode.py__confirm_original_restore","note_id"=>id,"restored"=>!restored.is_none());
            }
            c.call_method1("_refresh_after_mutation", (history(c)?,))?;
        } else {
            paint(c, "view")?;
        }
    }
    let result = swallowed(c)?;
    trace!("result=<route>");
    Ok(result)
}

/// Mark the accepting press held before queuing the chosen operation.
/// Parameters: c - controller; action - apply callback.
/// Returns: None.
fn accept(c: &Obj, action: &str) -> PyResult<()> {
    trace!("c=<notes> action={action}");
    c.setattr("_goal_accept_enter_held", true)?;
    c.call_method0(action)?;
    trace!("result=()");
    Ok(())
}

/// Handle generation, questions, approval and failure screens.
/// Parameters: c - controller; k - private press.
/// Returns: consumed decision.
pub(super) fn goal<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let esc = k.is("KEY_ESC")?;
    let back = esc || k.horizontal == Some(-1);
    if c.getattr("_goal_refinement_running")?.is_truthy()? {
        if back && !c.getattr("_goal_refinement_applying")?.is_truthy()? {
            c.call_method0("_cancel_goal_generation")?;
            c.call_method0("_return_from_backlog_action")?;
        }
    } else {
        let result = c.getattr("_goal_refinement_result")?;
        if !result.is_none() {
            let status = result.getattr("status")?;
            if status.eq("questions")? {
                if esc {
                    c.call_method0("_return_from_backlog_action")?;
                } else if k.enter {
                    let answers = c
                        .getattr("_goal_answer_editor")?
                        .getattr("buffer")?
                        .call_method0("strip")?;
                    if answers.is_truthy()? {
                        c.call_method1("_queue_goal_generation", (answers,))?;
                    }
                } else {
                    text::type_key(c, k, "goal_refinement")?;
                }
            } else if status.eq("ready")? {
                if k.enter {
                    accept(c, "_queue_goal_apply")?;
                } else if back {
                    c.call_method0("_return_from_backlog_action")?;
                } else {
                    paint(c, "goal_refinement")?;
                }
            } else if back || k.is("KEY_ENTER")? {
                c.call_method0("_return_from_backlog_action")?;
            }
        }
    }
    let result = swallowed(c)?;
    trace!("result=<route>");
    Ok(result)
}

/// Invalidate cancelled requests and apply or revise ready splits.
/// Parameters: c - controller; k - private press.
/// Returns: routing decision.
pub(super) fn split<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let running = c.getattr("_task_split_running")?.is_truthy()?;
    let ready = if running {
        false
    } else {
        let result = c.getattr("_task_split_result")?;
        !result.is_none() && result.getattr("status")?.eq("ready")?
    };
    let result = if ready && k.enter {
        accept(c, "_queue_task_split_apply")?;
        swallowed(c)?
    } else if ready && k.shortcut("TASK_SPLIT_REPROMPT_KEYCODE")? {
        c.call_method0("_open_task_split_prompt")?
    } else {
        if (k.is("KEY_ESC")? || k.horizontal == Some(-1))
            && !(running && c.getattr("_task_split_applying")?.is_truthy()?)
        {
            let id = c.getattr("_task_split_request_id")?.extract::<i64>()?;
            c.setattr("_task_split_request_id", id + 1)?;
            c.setattr("_task_split_running", false)?;
            c.setattr("_task_split_result", c.py().None())?;
            c.call_method0("_return_from_backlog_action")?;
        }
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}

/// Edit the follow-up request and queue it for the original target.
/// Parameters: c - controller; k - private press.
/// Returns: consumed decision.
pub(super) fn prompt<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    if k.is("KEY_ESC")? {
        c.call_method0("_hide_confirm_popup")?;
        c.setattr("mode", "task_split")?;
        paint(c, "task_split")?;
        c.getattr("logger")?
            .call_method1("info", ("notes_mode.py:task_split_reprompt_cancelled",))?;
    } else if k.enter {
        let instructions = c
            .getattr("_task_split_prompt_editor")?
            .getattr("buffer")?
            .call_method0("strip")?;
        if instructions.is_truthy()? && !c.getattr("_task_split_target")?.is_none() {
            c.call_method0("_hide_confirm_popup")?;
            c.setattr("mode", "task_split")?;
            let kwargs = PyDict::new(c.py());
            kwargs.set_item("instructions", instructions)?;
            c.call_method(
                "_queue_task_split_generation",
                (c.getattr("_task_split_target")?,),
                Some(&kwargs),
            )?;
        }
    } else {
        text::type_key(c, k, "task_split_prompt")?;
    }
    let result = swallowed(c)?;
    trace!("result=<route>");
    Ok(result)
}

/// Review backlog items or start work on the selected item.
/// Parameters: c - controller; k - private press.
/// Returns: routing decision.
pub(super) fn review<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let mut result = swallowed(c)?;
    if k.is("KEY_ESC")? {
        c.setattr("_backlog_review_active", false)?;
        c.call_method0("_return_from_backlog_action")?;
        c.getattr("logger")?
            .call_method1("info", ("notes_mode.py:backlog_review_closed",))?;
    } else if !k.ctrl && !k.alt && !k.shift.is_truthy()? {
        if k.enter || k.horizontal.is_some() {
            let old = c.getattr("_backlog_review_index")?.extract::<i64>()?;
            let next = if k.horizontal == Some(-1) {
                (old - 1).max(0)
            } else {
                (old + 1).min(c.getattr("_backlog_review_entries")?.len()? as i64)
            };
            c.setattr("_backlog_review_index", next)?;
            let kwargs = PyDict::new(c.py());
            kwargs.set_item("position", next)?;
            c.getattr("logger")?.call_method(
                "info",
                ("notes_mode.py:backlog_review_moved",),
                Some(&kwargs),
            )?;
            paint(c, "backlog_review")?;
        } else {
            let target = c.call_method0("_backlog_review_target")?;
            if !target.is_none() {
                if k.shortcut("GOAL_REFINEMENT_KEYCODE")? {
                    result = c.call_method1("_start_goal_refinement", (target,))?;
                } else if k.shortcut("TASK_SPLIT_KEYCODE")? {
                    result = c.call_method1("_start_task_split", (target,))?;
                }
            }
        }
    }
    trace!("result=<route>");
    Ok(result)
}
