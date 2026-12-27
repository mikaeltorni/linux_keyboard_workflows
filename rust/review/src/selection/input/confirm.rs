use super::*;

/// Navigate attachment rows and delegate disk work to the image queue.
/// Parameters: c - controller; k - current press; confirming - awaiting removal.
/// Returns: routing decision.
pub(super) fn images<'py>(c: &Obj<'py>, k: &Key, confirming: bool) -> Decision<'py> {
    trace!("c=<notes> k=<private> confirming={confirming}");
    let back = k.is("KEY_ESC")? || k.horizontal == Some(-1);
    if confirming {
        if back || k.enter {
            let pending = c.getattr("_pending_image_delete")?;
            c.setattr("_pending_image_delete", c.py().None())?;
            c.setattr("mode", "images")?;
            c.call_method0("_hide_confirm_popup")?;
            if k.enter && !pending.is_none() {
                c.call_method1("_queue_image_remove", (pending.get_item("name")?.str()?,))?;
            }
        }
    } else {
        let names = c.call_method0("_image_names")?;
        if back {
            let result = c.call_method0("_leave_images")?;
            trace!("result=<route>");
            return Ok(result);
        }
        if let Some(delta) = k.vertical {
            let count = names.len()?;
            if count > 0 {
                let pos = c.getattr("_image_cursor")?.extract::<i32>()?;
                c.setattr("_image_cursor", (pos + delta).clamp(0, count as i32 - 1))?;
            }
        } else if k.is("KEY_A")? || (k.ctrl && k.shift.is_truthy()? && k.is("KEY_V")?) {
            let args = [("clipboard", k.is("KEY_V")?)].into_py_dict(c.py())?;
            c.call_method("_queue_image_import", (), Some(&args))?;
        } else if k.is("KEY_DELETE")? && names.is_truthy()? {
            let name = names.get_item(c.getattr("_image_cursor")?)?;
            c.setattr(
                "_pending_image_delete",
                [("name", name)].into_py_dict(c.py())?,
            )?;
            c.setattr("mode", "image_confirm")?;
            c.call_method0("_show_image_confirm_popup")?;
        }
    }
    paint(c, "images")?;
    let result = swallowed(c)?;
    trace!("result=<route>");
    Ok(result)
}

/// Add the snapshot and select its generated identity after the list reloads.
/// Parameters: c - controller; api - live input facade; pending - captured paste.
/// Returns: None.
fn paste(c: &Obj, api: &Obj, pending: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<facade> pending=<private>");
    let mut added = None;
    if !pending.is_none() {
        let id = api.getattr("uuid")?.call_method0("uuid4")?.str()?;
        event!(c, "notes_mode.py__confirm_paste_note");
        let args = [("note_id", &id)].into_py_dict(c.py())?;
        if c.getattr("store")?
            .call_method("add", (pending.get_item("text")?,), Some(&args))?
            .is_truthy()?
        {
            added = Some(id);
        }
    }
    c.call_method0("_hide_confirm_popup")?;
    c.call_method1("_refresh_after_mutation", (false,))?;
    if let Some(id) = added {
        if c.call_method1("_focus_note_id", (&id,))?.is_truthy()? {
            event!(c,"notes_mode.py__focus_pasted_note","note_id"=>id);
            paint(c, "view")?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Resume the original send after enabling the one-shot bypass.
/// Parameters: c - controller; pending - confirmed send.
/// Returns: resumed routing decision.
fn send<'py>(c: &Obj<'py>, pending: &Obj) -> Decision<'py> {
    trace!("c=<notes> pending=<private>");
    let field = |name: &str| -> PyResult<String> {
        if pending.is_none() {
            return Ok(String::new());
        }
        let value = pending.call_method1("get", (name,))?;
        Ok(if value.is_truthy()? {
            value.str()?.to_string()
        } else {
            String::new()
        })
    };
    let resume = field("resume")?;
    let id = field("note_id")?;
    event!(c,"notes_mode.py__confirm_cannot_one_agent_send","resume"=>&resume,"note_id"=>&id);
    c.setattr("_cannot_one_agent_bypass", true)?;
    let result = match resume.as_str() {
        "send_marked" => c.call_method0("_send_marked_to_agent")?,
        "send_saved" if !id.is_empty() => c.call_method1("_send_saved_note_to_agent", (id,))?,
        _ => c.call_method0("_promote_todo_to_in_progress_and_agent")?,
    };
    trace!("result=<route>");
    Ok(result)
}

/// Validate a single approved candidate before queueing work.
/// Parameters: c - controller; pending - proposed candidates; enqueue - worker callback.
/// Returns: None.
fn push(c: &Obj, pending: &Obj, enqueue: Option<Obj>) -> PyResult<()> {
    trace!("c=<notes> pending=<private> enqueue=<runner>");
    let raw = if pending.is_none() {
        c.py().None().into_bound(c.py())
    } else {
        pending.call_method1("get", ("candidates",))?
    };
    let count = if raw.is_instance_of::<PyList>() || raw.is_instance_of::<PyTuple>() {
        raw.len()?
    } else {
        0
    };
    event!(c,"notes_mode.py__confirm_unpushed_push","count"=>count);
    if count == 1 {
        if let Some(run) = enqueue {
            run.call1((raw.get_item(0)?,))?;
        }
    } else if count > 1 {
        event!(c,"notes_mode.py:multi_candidate_push_confirmation_rejected","count"=>count);
    }
    trace!("result=()");
    Ok(())
}

/// Resolve a confirmation once, preserving its original operation and cancel rules.
/// Parameters: c - controller; k - current press; mode - prompt kind; enqueue - asynchronous push callback.
/// Returns: routing decision.
pub(super) fn resolve<'py>(
    c: &Obj<'py>,
    k: &Key,
    mode: &str,
    enqueue: Option<Obj>,
) -> Decision<'py> {
    trace!("c=<notes> k=<private> mode={mode} enqueue=<runner>");
    if k.enter || k.cancel {
        let (field, cancel) = match mode {
            "paste_confirmation" => ("_pending_paste", "notes_mode.py__cancel_paste_confirmation"),
            "delete_confirmation" => (
                "_pending_delete",
                "notes_mode.py__cancel_delete_confirmation",
            ),
            "cannot_one_agent_confirmation" => (
                "_pending_cannot_one_agent",
                "notes_mode.py__cancel_cannot_one_agent_send",
            ),
            _ => (
                "_pending_unpushed_push",
                "notes_mode.py__cancel_unpushed_push",
            ),
        };
        let pending = c.getattr(field)?;
        if k.cancel {
            event!(c, cancel);
        } else if mode == "delete_confirmation" {
            c.call_method0("_execute_pending_delete")?;
        }
        c.setattr(field, c.py().None())?;
        if k.enter && mode == "paste_confirmation" {
            paste(c, &k.api, &pending)?;
        } else {
            if k.cancel && mode == "cannot_one_agent_confirmation" {
                c.setattr("_cannot_one_agent_bypass", false)?;
            }
            c.call_method0("_hide_confirm_popup")?;
            match mode {
                "delete_confirmation" if k.enter => {
                    c.call_method1("_refresh_after_mutation", (history(c)?,))?;
                }
                "delete_confirmation" => {
                    c.call_method0("_clear_browse_move_hold_state")?;
                    paint(c, "view")?;
                }
                "paste_confirmation" => paint(c, "view")?,
                "cannot_one_agent_confirmation" if k.enter => {
                    let result = send(c, &pending)?;
                    trace!("result=<route>");
                    return Ok(result);
                }
                _ => {
                    if k.enter {
                        push(c, &pending, enqueue)?;
                    }
                    if c.getattr("active")?.is_truthy()? {
                        paint(c, "view")?;
                    }
                }
            }
        }
    }
    let result = swallowed(c)?;
    trace!("result=<route>");
    Ok(result)
}
