use super::*;

/// Wrap a field selection around the available date components.
/// Parameters: c - controller; mode - editor name; index - current position; delta - arrow direction.
/// Returns: new field position.
fn cycle(c: &Obj, mode: &str, index: i32, delta: i32) -> PyResult<i32> {
    trace!("c=<notes> mode={mode} index={index} delta={delta}");
    let count = c.getattr(format!("_{mode}_fields").as_str())?.len()?;
    let result = (index + delta)
        .checked_rem_euclid(count as i32)
        .ok_or_else(|| pyo3::exceptions::PyZeroDivisionError::new_err("empty field list"))?;
    trace!("result={result}");
    Ok(result)
}

/// Adjust the optional start or end of a repeating event.
/// Parameters: c - controller; k - current press.
/// Returns: routing decision.
pub(super) fn window<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let draft = c.getattr("_recurrence_window")?;
    let result = if draft.is_none() || k.cancel {
        if !draft.is_none() {
            c.getattr("logger")?
                .call_method1("info", ("notes_mode.py:recurrence_window_skipped",))?;
        }
        c.call_method0("_close_recurrence_window")?
    } else if k.enter {
        c.call_method0("_save_recurrence_window")?
    } else {
        let end = draft.call_method1("get", ("editing_end",))?.is_truthy()?;
        if k.is("KEY_TAB")? {
            draft.set_item("editing_end", !end)?;
            draft.set_item("field", 0)?;
            draft.set_item("error", c.py().None())?;
        } else if let Some(delta) = k.horizontal {
            let i = draft.call_method1("get", ("field", 0))?.extract()?;
            draft.set_item("field", cycle(c, "recurrence_window", i, delta)?)?;
        } else if let Some(delta) = k.vertical {
            c.call_method1("_adjust_recurrence_window", (-delta,))?;
        } else if k.is("KEY_DELETE")? {
            draft.set_item(if end { "end" } else { "start" }, c.py().None())?;
            draft.set_item("error", c.py().None())?;
        }
        c.call_method0("_show_recurrence_window_popup")?;
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}

/// Clear a stored time and refresh the selected note.
/// Parameters: c - controller; mode - date editor.
/// Returns: routing decision.
fn clear<'py>(c: &Obj<'py>, mode: &str) -> Decision<'py> {
    trace!("c=<notes> mode={mode}");
    let end = mode == "event" && c.getattr("_event_editing_end")?.is_truthy()?;
    let cursor = c.getattr("cursor")?;
    let read = || c.call_method1("_entry_at_unified_index", (&cursor,));
    let entry = read()?;
    if end || !entry.is_none() {
        if mode == "event" && !end {
            c.call_method0("_remove_event")?;
        } else {
            let target = if end { "event_end" } else { mode };
            let store = c.call_method0("_active_store_for_cursor")?;
            let index = c.call_method1("_store_index", (cursor.clone(),))?;
            store.call_method1(
                format!("update_{target}_at").as_str(),
                (index, c.py().None()),
            )?;
            let row = if end { read()? } else { entry };
            if !row.is_none() {
                let id = row.getattr("id")?;
                if mode == "schedule" {
                    c.call_method1("_sync_schedule_collection", (&id,))?;
                }
                c.call_method1("_reload_active_selection", (id,))?;
            }
        }
    }
    let result = if end {
        c.setattr("_event_end_value", c.py().None())?;
        c.setattr("_event_editing_end", false)?;
        c.setattr("_event_field", 0)?;
        paint(c, "view")?;
        swallowed(c)?
    } else {
        c.call_method0(format!("_exit_{mode}_editor").as_str())?
    };
    trace!("result=<route>");
    Ok(result)
}

/// Route event-specific shortcuts and leave ordinary date controls to the shared editor.
/// Parameters: c - controller; k - current press.
/// Returns: a decision if the key was handled.
fn event_key<'py>(c: &Obj<'py>, k: &Key) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> k=<private>");
    let shift = k.shift.is_truthy()?;
    let result = if k.ctrl && k.is("KEY_E")? {
        if shift {
            Some(c.call_method1("_external_edit_selected", (history(c)?,))?)
        } else {
            c.call_method0("_remove_event")?;
            Some(c.call_method0("_exit_event_editor")?)
        }
    } else if k.ctrl || k.alt || shift {
        None
    } else if k.is("KEY_W")? {
        let entry = c.call_method1("_entry_at_unified_index", (c.getattr("cursor")?,))?;
        if !entry.is_none() && entry.call_method0("is_recurring")?.is_truthy()? {
            c.setattr("_recurrence_window_pending", false)?;
            c.call_method0("_reset_event_editor_state")?;
            Some(c.call_method1("_open_recurrence_window_prompt", (entry,))?)
        } else {
            Some(swallowed(c)?)
        }
    } else {
        let weekdays = k.api.getattr("_EVENT_WEEKDAY_KEYCODES")?;
        if k.is("KEY_E")? {
            c.call_method0("_toggle_event_end_editing")?;
        } else if weekdays.contains(k.code)? {
            c.call_method1("_toggle_event_weekday", (weekdays.get_item(k.code)?,))?;
        } else if k.is("KEY_0")? {
            c.call_method0("_clear_event_recurrence")?;
        } else if k.is("KEY_M")? || k.is("KEY_Y")? {
            c.call_method1(
                "_toggle_event_frequency",
                (if k.is("KEY_M")? { "monthly" } else { "yearly" },),
            )?;
        } else {
            trace!("result=None");
            return Ok(None);
        }
        paint(c, "view")?;
        Some(swallowed(c)?)
    };
    trace!("result=<optional route>");
    Ok(result)
}

/// Apply common date editor shortcuts to one selected time field.
/// Parameters: c - controller; k - current press; mode - date editor.
/// Returns: routing decision.
pub(super) fn editor<'py>(c: &Obj<'py>, k: &Key, mode: &str) -> Decision<'py> {
    trace!("c=<notes> k=<private> mode={mode}");
    let field = format!("_{mode}_field");
    let field = field.as_str();
    if mode == "event" {
        if let Some(result) = event_key(c, k)? {
            trace!("result=<route>");
            return Ok(result);
        }
    }
    let toggle = match mode {
        "schedule" => k.is("KEY_Y")?,
        "event" => false,
        _ => k.is("KEY_T")?,
    };
    let result = if !k.ctrl && !k.alt && k.shortcut("INLINE_EDIT_HELP_KEYCODE")? {
        c.call_method0("_toggle_inline_edit_help")?
    } else if k.is("KEY_DELETE")? || (mode == "schedule" && k.ctrl && toggle) {
        clear(c, mode)?
    } else if toggle || k.enter || k.cancel {
        c.call_method0(format!("_exit_{mode}_editor").as_str())?
    } else {
        if k.alt {
            if let Some(delta) = k.horizontal {
                let index = c.getattr(field)?.extract()?;
                c.setattr(field, cycle(c, mode, index, delta)?)?;
            } else if let Some(delta) = k.vertical {
                let name = if mode == "event" { "event_date" } else { mode };
                c.call_method1(format!("_adjust_{name}").as_str(), (-delta,))?;
            }
        } else if let Some(delta) = k.vertical {
            c.setattr("mode", "view")?;
            if mode == "event" {
                c.call_method0("_reset_event_editor_state")?;
            } else {
                c.setattr(format!("_{mode}_value").as_str(), c.py().None())?;
                c.setattr(field, 0)?;
                c.setattr("_inline_edit_help_visible", false)?;
            }
            move_row(c, delta)?;
            c.setattr("expanded", false)?;
        }
        paint(c, "view")?;
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}
