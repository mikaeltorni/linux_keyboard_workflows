//! Draft text, scheduling fields and compose badges.
use super::*;

/// Keep empty caret lines visible without counting them as notes.
/// Parameters: c - notes controller; f - display facade.
/// Returns: brain dump editor.
#[pyfunction]
pub fn render_brain_dump(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let caret = f.getattr("CARET")?.extract::<String>()?;
    let draft = c
        .getattr("_editor")?
        .call_method0("render")?
        .extract::<String>()?;
    let mut count = 0;
    let mut body = String::new();
    for line in draft.split('\n') {
        if !line.replace(&caret, "").trim().is_empty() {
            count += 1;
            body.push_str(&format!("\n{count}. {line}"));
        } else if line.contains(&caret) {
            body.push_str(&format!("\n{}. {line}", count + 1));
        }
    }
    let plural = if count == 1 { "" } else { "s" };
    let hint = f.call_method1(
        "_join_hint_segments",
        (
            "↑/↓ move lines",
            "Shift+Enter next note",
            "Enter/Esc save all",
        ),
    )?;
    let text=format!("🧠 Brain dump — {count} note{plural} · one line each, projects auto-assigned{body}\n{hint}");
    trace!("result=<private>");
    Ok(text)
}

/// Format a reminder or schedule duration.
/// Parameters: c - controller; value - duration; field - selected field if editing.
/// Returns: hours, minutes and seconds.
pub(super) fn duration(c: &Obj, value: &Obj, field: Option<Obj>) -> PyResult<String> {
    trace!("c=<private> value=<private> field=<private>");
    let parts = match field {
        Some(field) => c.call_method1("_bracketed_duration_fields", (value, field))?,
        None => c.call_method1("_format_duration", (value,))?,
    };
    let text = format!(
        "{}:{}:{}",
        parts.get_item(0)?,
        parts.get_item(1)?,
        parts.get_item(2)?
    );
    trace!("result=<private>");
    Ok(text)
}

/// Render the local time of a deadline or event.
/// Parameters: c - controller; f - facade; value - timestamp; field - selected field if editing.
/// Returns: weekday, time and date.
pub(super) fn date(c: &Obj, f: &Obj, value: &Obj, field: Option<Obj>) -> PyResult<String> {
    trace!("c=<private> f=<module> value=<private> field=<private>");
    let local = value.call_method0("astimezone")?;
    let day = f
        .getattr("_WEEKDAY_ABBREVIATIONS")?
        .get_item(local.call_method0("weekday")?)?;
    let label = if let Some(field) = field {
        let parts = c.call_method1("_bracketed_time_fields", (local, field))?;
        format!(
            "{}:{} {}.{}.{}",
            parts.get_item(0)?,
            parts.get_item(1)?,
            parts.get_item(2)?,
            parts.get_item(3)?,
            parts.get_item(4)?
        )
    } else {
        local
            .call_method1("strftime", ("%H:%M %d.%m.%Y",))?
            .to_string()
    };
    let text = format!("{day} {label}");
    trace!("result=<private>");
    Ok(text)
}

/// Indicate whether a reminder will sound.
/// Parameters: notify - enabled flag.
/// Returns: bell symbol.
pub(super) fn bell(notify: bool) -> &'static str {
    trace!("notify={notify}");
    let glyph = if notify { "🔔" } else { "🔕" };
    trace!("result={glyph}");
    glyph
}

/// Present every configured draft time in display order.
/// Parameters: c - controller; f - facade.
/// Returns: prefix for the draft body.
fn times(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let mut text = String::new();
    for name in ["schedule", "notify_before", "event", "deadline"] {
        let value = c.getattr(format!("_{name}_value").as_str())?;
        if value.is_none() {
            continue;
        }
        let field = if c.getattr("_compose_time_focus")?.eq(name)? {
            c.getattr(format!("_{name}_field").as_str())?
        } else {
            c.py().None().into_bound(c.py())
        };
        let marker = match name {
            "schedule" => "Sch:",
            "event" => "📅",
            _ => bell(c.getattr("_compose_notify")?.is_truthy()?),
        };
        let label = if matches!(name, "schedule" | "notify_before") {
            duration(c, &value, Some(field))?
        } else {
            date(c, f, &value, Some(field))?
        };
        text.push_str(&format!("{marker} {label} "));
    }
    trace!("result=<private>");
    Ok(text)
}

/// Include draft metadata and any inherited project restriction.
/// Parameters: c - controller; f - facade.
/// Returns: draft badges.
fn badges(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let project = c.getattr("_compose_project")?;
    let marker = c.call_method1("_project_marker", (&project,))?;
    let priority = f
        .getattr("PRIORITY_ROW_MARKERS")?
        .call_method1("get", (c.getattr("_compose_priority")?, ""))?;
    let mut text = format!("{marker}{priority}");
    for tag in c.getattr("_compose_tags")?.try_iter()? {
        text.push_str(&c.call_method1("_tag_marker_for_id", (tag?,))?.to_string());
    }
    if c.getattr("_compose_pinned")?.is_truthy()? {
        text.push_str(&format!("{} ", f.call_method0("build_pin_badge")?));
    }
    text.push_str(if c.getattr("_editor")?.getattr("buffer")?.is_truthy()? {
        "📝 "
    } else {
        "📝"
    });
    if c.getattr("_compose_daily")?.is_truthy()? {
        text.push_str("[DAILY] ");
    }
    if c.getattr("_compose_night_mode")?.is_truthy()? {
        text.push_str("🌙 ");
    }
    if c.getattr("_compose_cannot_one_agent")?.is_truthy()?
        || c.call_method1("_project_cannot_one_agent", (project,))?
            .is_truthy()?
    {
        text.push_str(&format!(
            "{} ",
            f.call_method0("build_cannot_one_agent_badge")?
        ));
    }
    let harness = c.getattr("_compose_agent_harness")?;
    if harness.is_truthy()? {
        let meta = c.call_method1(
            "_resolved_agent_metadata",
            (
                &harness,
                c.getattr("_compose_agent_model")?,
                c.getattr("_compose_agent_effort")?,
            ),
        )?;
        let agent = f.call_method1(
            "build_agent_config_badge",
            (harness, meta.get_item(0)?, meta.get_item(1)?),
        )?;
        text.push_str(&format!("{agent} "));
    }
    trace!("result=<private>");
    Ok(text)
}

/// Combine the draft, live duplicate notice and catalog hints.
/// Parameters: c - controller; f - display facade.
/// Returns: compose overlay.
#[pyfunction]
pub fn render_compose(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let result = if c.getattr("_brain_dump")?.is_truthy()? {
        c.call_method0("_render_brain_dump")?.extract()?
    } else {
        let banner = if c.getattr("_todo_quick")?.is_truthy()? {
            "↳ add straight to the In Progress list\n"
        } else {
            ""
        };
        let mut text = format!(
            "{banner}{}{}{}{}",
            badges(c, f)?,
            times(c, f)?,
            c.getattr("_editor")?.call_method0("render")?,
            c.call_method0("_live_duplicate_block")?
        );
        for name in [
            "_compose_project_catalog_lines",
            "_compose_model_catalog_lines",
        ] {
            for line in c.call_method0(name)?.try_iter()? {
                text.push_str(&format!("\n{}", line?));
            }
        }
        text.push_str(&format!("\n{}", c.call_method0("_compose_hint")?));
        text
    };
    trace!("result=<private>");
    Ok(result)
}
