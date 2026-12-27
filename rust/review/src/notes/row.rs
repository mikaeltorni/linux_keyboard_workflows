//! Note metadata, deadline emphasis and live task display.
use super::compose::{bell, date, duration};
use super::*;

/// Read current UTC time from the display clock.
/// Parameters: f - display facade.
/// Returns: timezone-aware timestamp.
fn utc<'py>(f: &Obj<'py>) -> PyResult<Obj<'py>> {
    trace!("f=<module>");
    let now = f
        .getattr("datetime")?
        .call_method1("now", (f.getattr("timezone")?.getattr("utc")?,))?;
    trace!("result=<private>");
    Ok(now)
}

/// Return the system-local clock for age and deadline calculations.
/// Parameters: f - display facade.
/// Returns: timezone-aware local timestamp.
fn local<'py>(f: &Obj<'py>) -> PyResult<Obj<'py>> {
    trace!("f=<module>");
    let now = f
        .getattr("datetime")?
        .call_method0("now")?
        .call_method0("astimezone")?;
    trace!("result=<private>");
    Ok(now)
}

/// Show remaining schedule duration and a missing-model warning.
/// Parameters: c - controller; f - facade; e - note; due - scheduled instant; mode - selected editor.
/// Returns: schedule label.
fn schedule(c: &Obj, f: &Obj, e: &Obj, due: &Obj, mode: &str) -> PyResult<String> {
    trace!("c=<private> f=<module> e=<private> due=<private> mode={mode}");
    let value = e.call_method0("schedule_duration_value")?;
    let mut text = String::new();
    if !value.is_none() {
        let model = c
            .call_method1("_live_agent_model_for_entry", (e,))?
            .is_truthy()?
            || e.getattr("agent_model")?.is_truthy()?
            || e.getattr("agent_harness")?.eq("oa")?;
        if !model {
            text.push_str("⚠ model ");
        }
        text.push_str("Sch: ");
        if due.is_none() {
            text.push_str("frozen ");
        }
        let label = if mode == "schedule" {
            duration(c, &value, Some(c.getattr("_schedule_field")?))?
        } else if due.is_none() {
            duration(c, &value, None)?
        } else {
            let left = due.sub(utc(f)?)?;
            let zero = f.getattr("timedelta")?.call0()?;
            duration(c, if left.lt(&zero)? { &zero } else { &left }, None)?
        };
        text.push_str(&format!("{label} "));
    }
    trace!("result=<private>");
    Ok(text)
}

/// Format event dates, recurrence, reminders and deadlines.
/// Parameters: c - controller; f - facade; e - note; deadline - deadline timestamp; mode - selected editor.
/// Returns: prefix before the note body.
fn times(c: &Obj, f: &Obj, e: &Obj, deadline: &Obj, mode: &str) -> PyResult<String> {
    trace!("c=<private> f=<module> e=<private> deadline=<private> mode={mode}");
    let mut parts = Vec::new();
    let notify = e.call_method0("notify_before_duration")?;
    if !notify.is_none() {
        let field = if mode == "notify_before" {
            Some(c.getattr("_notify_before_field")?)
        } else {
            None
        };
        parts.push(format!(
            "{} {}",
            bell(e.getattr("notify")?.is_truthy()?),
            duration(c, &notify, field)?
        ));
    }
    let event = e.call_method0("event_date_datetime")?;
    if !event.is_none() {
        let field = if mode == "event" {
            Some(c.getattr("_event_field")?)
        } else {
            None
        };
        parts.push(format!("📅 {}", date(c, f, &event, field)?));
        let repeat = f.call_method1("recurrence_label", (e.getattr("recurrence")?,))?;
        if repeat.is_truthy()? {
            let window = f.call_method1(
                "recurrence_window_label",
                (e.getattr("recurrence_start")?, e.getattr("recurrence_end")?),
            )?;
            parts.push(if window.is_truthy()? {
                format!("🔁 {repeat} {window}")
            } else {
                format!("🔁 {repeat}")
            });
        }
    }
    if !deadline.is_none() {
        let field = if mode == "deadline" {
            Some(c.getattr("_deadline_field")?)
        } else {
            None
        };
        parts.push(format!(
            "{} {}",
            bell(e.getattr("notify")?.is_truthy()?),
            date(c, f, deadline, field)?
        ));
    }
    let text = if parts.is_empty() {
        String::new()
    } else {
        format!("{} — ", parts.join("  "))
    };
    trace!("result=<private>");
    Ok(text)
}

/// Give notifications and deadlines precedence over other colors.
/// Parameters: c - controller; f - facade; e - note; deadline - deadline timestamp; index - row index.
/// Returns: background then priority markup.
fn colors(c: &Obj, f: &Obj, e: &Obj, deadline: &Obj, index: usize) -> PyResult<(String, String)> {
    trace!("c=<private> f=<module> e=<private> deadline=<private> index={index}");
    let mut color = None;
    if c.call_method1("_notification_is_on_screen", (e, index))?
        .is_truthy()?
    {
        color = Some(f.getattr("NOTIFYING_BACKGROUND_HEX")?);
    } else if c.getattr("list_kind")?.eq("active")? && !deadline.is_none() {
        let seconds = deadline
            .call_method0("astimezone")?
            .sub(local(f)?)?
            .call_method0("total_seconds")?;
        let bg = f.call_method1("deadline_background_hex", (seconds,))?;
        if !bg.is_none() {
            color = Some(bg);
        }
    }
    if color.is_none() {
        color = if e.getattr("benched")?.is_truthy()? {
            Some(f.getattr("BENCHED_BACKGROUND_HEX")?)
        } else if e.hasattr("agent_transferred")? && e.getattr("agent_transferred")?.is_truthy()? {
            Some(f.getattr("TRANSFERRED_BACKGROUND_HEX")?)
        } else if !e.getattr("original_text")?.is_none() {
            Some(f.getattr("AI_REWRITTEN_BACKGROUND_HEX")?)
        } else {
            None
        };
    }
    let result = match color {
        Some(bg) => (
            format!("{}{bg}", f.getattr("DEADLINE_BG_ROW_MARKER")?),
            String::new(),
        ),
        None => (
            String::new(),
            f.getattr("PRIORITY_ROW_MARKERS")?
                .call_method1("get", (e.getattr("priority")?, ""))?
                .extract()?,
        ),
    };
    trace!("result=<private>");
    Ok(result)
}

/// Mark the active task associated with the focused window.
/// Parameters: c - controller; f - facade; id - note key; ip - in progress.
/// Returns: highlighted strip or empty text.
fn focus_marker(c: &Obj, f: &Obj, id: &Obj, ip: bool) -> PyResult<String> {
    trace!("c=<private> f=<module> id=<private> ip={ip}");
    let provider = c.getattr("_focused_note_id_provider")?;
    let focused = if ip
        && c.getattr("list_kind")?.eq("active")?
        && !provider.is_none()
        && id.eq(provider.call0()?)?
    {
        format!(
            "{}┃{}",
            f.getattr("WINDOW_FOCUS_FG_MARKER")?,
            f.getattr("WINDOW_FOCUS_FG_END")?
        )
    } else {
        String::new()
    };
    trace!("result=<private>");
    Ok(focused)
}

/// Hide relative age during a running task or countdown.
/// Parameters: c - controller; f - facade; e - note; running - active countdown; ip - in progress.
/// Returns: age suffix.
fn age(c: &Obj, f: &Obj, e: &Obj, mut running: bool, ip: bool) -> PyResult<String> {
    trace!("c=<private> f=<module> e=<private> running={running} ip={ip}");
    let mut latest = e.call_method0("edited_at_datetime")?;
    if ip {
        let provider = c.getattr("_agent_status_provider")?;
        if !provider.is_none() {
            let status = provider.call1((e.getattr("id")?,))?;
            if !status.is_none() {
                let worked = status.getattr("last_worked_at")?;
                if !worked.is_none() && worked.gt(&latest)? {
                    latest = worked;
                }
                if !running {
                    let phase = status.getattr("phase")?;
                    let phase = if phase.hasattr("value")? {
                        phase.getattr("value")?
                    } else {
                        phase
                    };
                    running = phase.eq("RUNNING")?
                        && !status.getattr("run_started_at")?.is_none()
                        && status.getattr("queued_reset_at")?.is_none();
                }
            }
        }
    }
    let text = if running {
        String::new()
    } else {
        let elapsed = local(f)?.sub(latest)?.call_method0("total_seconds")?;
        f.call_method1(
            "format_age_suffix",
            (f.call_method1("format_relative_age", (elapsed,))?,),
        )?
        .extract()?
    };
    trace!("result=<private>");
    Ok(text)
}

/// Combine status, tag, worktree and agent markers.
/// Parameters: c - controller; f - facade; e - note; ip - in progress.
/// Returns: badges and whether the schedule follows the body.
fn badges(c: &Obj, f: &Obj, e: &Obj, ip: bool) -> PyResult<(String, bool)> {
    trace!("c=<private> f=<module> e=<private> ip={ip}");
    let mut text = String::new();
    for (flag, builder) in [
        ("pinned", "build_pin_badge"),
        ("night_mode", "build_night_mode_badge"),
    ] {
        if e.getattr(flag)?.is_truthy()? {
            text.push_str(&format!("{} ", f.call_method0(builder)?));
        }
    }
    if c.call_method1("_effective_cannot_one_agent", (e,))?
        .is_truthy()?
    {
        text.push_str(&format!(
            "{} ",
            f.call_method0("build_cannot_one_agent_badge")?
        ));
    }
    let chrono = f.call_method1("build_chronotype_badge", (e.getattr("chronotype")?,))?;
    if chrono.is_truthy()? {
        text.push_str(&format!("{chrono} "));
    }
    let before = text.len();
    let tags = c.call_method1("_render_tag_markers_for_entry", (e,))?;
    if tags.is_truthy()? {
        text.push_str(&format!("{tags} "));
    }
    if ip {
        text.push_str(&c.call_method1("_worktree_behind_badge", (e,))?.to_string());
        text.push_str(
            &c.call_method1("_agent_status_badge_for_entry", (e,))?
                .to_string(),
        );
    }
    if ip || e.getattr("agent_task")?.is_truthy()? {
        let title = c.call_method1("_agent_title_for_entry", (e,))?;
        if title.is_truthy()? {
            text.push_str(&format!("{title} "));
        }
    }
    let trailing = before != text.len();
    trace!("result=<private>");
    Ok((text, trailing))
}

/// Decorate the note text with media and model configuration.
/// Parameters: c - controller; f - facade; e - note; body - first line or editor; suffix - multiline hint.
/// Returns: decorated text.
fn content(c: &Obj, f: &Obj, e: &Obj, body: String, suffix: String) -> PyResult<String> {
    trace!("c=<private> f=<module> e=<private> body=<private> suffix=<private>");
    let mut text = String::new();
    let images = e.getattr("images")?;
    if images.is_truthy()? {
        text.push_str(&format!("🖼{} ", images.len()?));
    }
    let mut badge = c.call_method1("_agent_config_badge", (e,))?;
    if !badge.is_truthy()? && e.getattr("agent_model")?.is_truthy()? {
        badge = f.call_method1("build_effort_badge", (e.getattr("agent_effort")?,))?;
    }
    if badge.is_truthy()? {
        text.push_str(&format!("{badge} "));
    }
    text.push_str(&body);
    text.push_str(&suffix);
    trace!("result=<private>");
    Ok(text)
}

/// Paint one unified row without reading note data from disk.
/// Parameters: c - controller; f - facade; index - unified index; is_history - archived list.
/// Returns: marked note row.
#[pyfunction]
pub fn render_note_row(c: &Obj, f: &Obj, index: usize, is_history: bool) -> PyResult<String> {
    trace!("c=<private> f=<module> index={index} is_history={is_history}");
    let selected = c.getattr("cursor")?.eq(index)?;
    let mode = if selected {
        c.getattr("mode")?.extract::<String>()?
    } else {
        String::new()
    };
    let edit = mode == "text_edit";
    let expanded = selected && (edit || c.getattr("expanded")?.is_truthy()?);
    let marker = if expanded {
        "▶⤷ "
    } else if selected {
        "▶ "
    } else {
        "  "
    };
    let e = c.call_method1("_entry_at_unified_index", (index,))?;
    let body = if edit {
        format!("📝 {}", c.getattr("_editor")?.call_method0("render")?)
    } else {
        f.call_method1("note_first_line", (c.getattr("notes")?.get_item(index)?,))?
            .to_string()
    };
    let result = if e.is_none() {
        format!("{marker}{body}")
    } else {
        let ip = !is_history && c.call_method0("_in_progress_count")?.gt(index)?;
        let id = e.getattr("id")?;
        let mark = if !is_history && c.getattr("_marked_ids")?.contains(&id)? {
            "☑ "
        } else {
            ""
        };
        let focused = focus_marker(c, f, &id, ip)?;
        let deadline = e.call_method0("deadline_datetime")?;
        let due = e.call_method0("schedule_due_at")?;
        let scheduled = schedule(c, f, &e, &due, &mode)?;
        let prefix = times(c, f, &e, &deadline, &mode)?;
        let suffix = if selected
            && !expanded
            && !c.getattr("multiline_expanded")?.is_truthy()?
            && f.call_method1(
                "note_extra_line_count",
                (c.getattr("notes")?.get_item(index)?,),
            )?
            .gt(0)?
        {
            f.getattr("COLLAPSED_MULTILINE_PENDING")?.to_string()
        } else {
            String::new()
        };
        let body = content(c, f, &e, format!("{prefix}{body}"), suffix)?;
        let (bg, priority) = colors(c, f, &e, &deadline, index)?;
        let (badges, trailing) = badges(c, f, &e, ip)?;
        let project = c.call_method1("_project_marker", (e.getattr("project")?,))?;
        let mut row = format!("{bg}{project}{priority}{marker}{focused}{mark}{badges}");
        if !trailing {
            row.push_str(&scheduled);
        }
        row.push_str(&body);
        if trailing {
            row.push_str(&scheduled);
        }
        if !edit {
            row.push_str(&age(
                c,
                f,
                &e,
                !is_history && !due.is_none() && due.gt(utc(f)?)?,
                ip,
            )?);
        }
        row
    };
    trace!("result=<private>");
    Ok(result)
}
