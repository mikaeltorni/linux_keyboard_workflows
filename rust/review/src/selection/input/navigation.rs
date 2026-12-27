//! Help, calendar and dependency selection. Never print on the help path.
use super::*;

/// Update a help query and request the latest page asynchronously.
/// Parameters: c - controller; k - current press.
/// Returns: routing decision.
fn search<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    if k.shortcut("HELP_KEYCODE")? {
        return c.call_method0("_exit_help");
    }
    let mut query = c.getattr("_help_search_query")?.extract::<String>()?;
    if k.enter {
        c.setattr("_help_search_active", false)?;
    } else if k.is("KEY_ESC")? {
        if query.is_empty() {
            return c.call_method0("_toggle_help_search");
        }
        query.clear();
    } else if k.is("KEY_BACKSPACE")? {
        query.pop();
    } else if k.is("KEY_SPACE")? {
        query.push(' ');
    } else {
        let ch = c.call_method1("_resolve_char", (k.code, &k.shift, k.caps))?;
        if ch.is_truthy()? {
            query.push_str(&ch.extract::<String>()?);
        }
    }
    c.setattr("_help_search_query", query)?;
    c.setattr("_help_page", 0)?;
    c.call_method0("_queue_help_update")?;
    swallowed(c)
}

/// Navigate help without waiting for its worker.
/// Parameters: c - controller; k - current press; mode - help or direct search.
/// Returns: routing decision.
pub(super) fn help<'py>(c: &Obj<'py>, k: &Key, mode: &str) -> Decision<'py> {
    if mode == "help_search" {
        return search(c, k);
    }
    if k.ctrl && k.shortcut("HELP_SEARCH_KEYCODE")? {
        return c.call_method0("_toggle_help_search");
    }
    if c.getattr("_help_search_active")?.is_truthy()? {
        return search(c, k);
    }
    let close = k.shortcut("HELP_KEYCODE")?;
    if close || k.cancel || k.is("KEY_Q")? {
        if close || !c.getattr("_help_search_query")?.is_truthy()? {
            return c.call_method0("_exit_help");
        }
        c.setattr("_help_search_query", "")?;
        c.setattr("_help_page", 0)?;
        c.call_method0("_queue_help_update")?;
    } else if let Some(delta) = k.horizontal {
        let mut page = c.getattr("_help_page")?.extract::<i32>()?;
        let mut end = i32::MAX;
        if c.hasattr("_async_help_view")? {
            let view = c.getattr("_async_help_view")?;
            if !view.is_none() && view.getattr("pages")?.is_truthy()? {
                if !view.getattr("_running")?.is_truthy()? {
                    page = view.getattr("page")?.extract()?;
                }
                end = view.getattr("pages")?.extract::<i32>()? - 1;
            }
        }
        c.setattr("_help_page", (page + delta).max(0).min(end))?;
        c.call_method0("_queue_help_update")?;
    }
    swallowed(c)
}

/// Move a calendar month or recurring week, or return to browsing.
/// Parameters: c - controller; k - current press; recurring - use weekly calendar.
/// Returns: routing decision.
pub(super) fn calendar<'py>(c: &Obj<'py>, k: &Key, recurring: bool) -> Decision<'py> {
    trace!("c=<notes> k=<private> recurring={recurring}");
    let result = if k.cancel
        || if recurring {
            k.shortcut("RECURRING_TAB_KEYCODE")?
        } else {
            k.is("KEY_C")?
        } {
        c.call_method0(if recurring {
            "_exit_recurring"
        } else {
            "_exit_calendar"
        })?
    } else {
        if recurring {
            if k.horizontal.is_some() || k.is("KEY_HOME")? {
                let offset = if let Some(delta) = k.horizontal {
                    c.getattr("_recurring_week_offset")?.extract::<i32>()? + delta
                } else {
                    0
                };
                c.setattr("_recurring_week_offset", offset)?;
                c.getattr("logger")?.call_method(
                    "info",
                    ("notes_mode.py:_handle_recurring.week",),
                    Some(&[("offset", offset)].into_py_dict(c.py())?),
                )?;
                paint(c, "recurring")?;
            }
        } else if let Some(delta) = k.horizontal {
            c.call_method1("_shift_calendar_month", (delta,))?;
            paint(c, "calendar")?;
        } else if let Some(delta) = k.vertical {
            c.setattr(
                "_calendar_year",
                c.getattr("_calendar_year")?.extract::<i32>()? + delta,
            )?;
            paint(c, "calendar")?;
        }
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}

/// Release a previously chained task into Todo on explicit cancellation.
/// Parameters: c - controller.
/// Returns: None.
fn cancel_chain(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    let row = c.getattr("_chain_pick")?;
    let id = if row.is_none() {
        c.py().None().into_bound(c.py())
    } else {
        row.getattr("id")?
    };
    if !row.is_none()
        && !row.getattr("blocked_on")?.is_none()
        && !c.getattr("blocked_store")?.is_none()
    {
        if let Some((i, _)) = find(&c.getattr("blocked_entries")?, &id)? {
            let index = c.call_method1("_store_index_for_section", ("blocked", i))?;
            c.getattr("blocked_store")?
                .call_method1("move_at_to", (index, "current_notes"))?;
            c.call_method0("_reload_active_lists")?;
            let cursor = c.call_method1("_unified_index_for_note_id", (&id,))?;
            if !cursor.is_none() {
                c.setattr("cursor", cursor)?;
            }
            event!(c,"notes_mode.py__chain_pick_cancel_unblock","note_id"=>&id);
        }
    }
    event!(c,"notes_mode.py__chain_pick_cancel","note_id"=>id);
    c.setattr("_chain_pick", c.py().None())?;
    trace!("result=()");
    Ok(())
}

/// Apply chain navigation, acceptance or cancellation.
/// Parameters: c - controller; k - current press.
/// Returns: routing decision.
pub(super) fn chain<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let result = if k.enter {
        c.call_method0("_chain_confirm")?
    } else {
        if let Some(direction) = k.vertical {
            move_row(c, direction)?;
            paint(c, "view")?;
        } else if k.cancel {
            cancel_chain(c)?;
            paint(c, "view")?;
        }
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}
