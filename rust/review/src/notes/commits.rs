//! Commit browsing and push review.
use super::{projects::marker, *};

/// Render the visible commit history.
/// Parameters: c - controller; f - display facade.
/// Returns: commit log.
#[pyfunction]
pub fn render_commit_log(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display>");
    let log = c.getattr("_commit_log")?;
    let project = c.call_method1(
        "_project_metrics_for_name",
        (c.getattr("_commit_log_project_name")?,),
    )?;
    let mut text = format!("⎇ commits — {project}");
    if !log.is_none() {
        let upstream = display_or(&log.getattr("upstream")?, "no upstream")?;
        text.push_str(&format!(" — {} → {upstream}", log.getattr("branch")?));
        let count = log.getattr("unpushed_count")?;
        if count.is_truthy()? {
            text.push_str(&format!(" — {count} unpushed"));
        }
    }
    if c.getattr("_commit_log_pending")?.is_truthy()? {
        text.push_str("\n   reading…");
    } else if c.getattr("_commit_log_message")?.is_truthy()? {
        text.push_str(&format!("\n   {}", c.getattr("_commit_log_message")?));
    } else if !log.is_none() && !log.getattr("commits")?.is_truthy()? {
        text.push_str("\n   no commits yet");
    }
    let now = f.getattr("time")?.call_method0("time")?.extract::<f64>()?;
    if !log.is_none() {
        let rows = log.getattr("commits")?;
        let cursor = c.getattr("_commit_log_cursor")?;
        let start = f
            .call_method1("_commit_log_window_start", (&cursor, rows.len()?))?
            .extract::<usize>()?;
        let limit = f.getattr("_COMMIT_LOG_ROWS")?.extract::<usize>()?;
        for i in start..rows.len()?.min(start + limit) {
            let row = rows.get_item(i)?;
            let focus = marker(cursor.eq(i)?);
            let state = if row.getattr("pushed")?.is_truthy()? {
                "✓"
            } else {
                "●"
            };
            let stamp = row.getattr("timestamp")?;
            let age = if stamp.is_truthy()? {
                f.call_method1(
                    "format_relative_age",
                    ((now - stamp.extract::<f64>()?).max(0.),),
                )?
                .to_string()
            } else {
                "?".into()
            };
            let mut subject = display_or(&row.getattr("subject")?, "(no message)")?;
            let width = f.getattr("_COMMIT_LOG_SUBJECT_WIDTH")?.extract::<usize>()?;
            if subject.chars().count() > width {
                subject = subject.chars().take(width.saturating_sub(1)).collect();
                subject.push('…');
            }
            text.push_str(&format!(
                "\n{focus}{state} {} {age:>5}  {subject}",
                row.getattr("sha")?
            ));
        }
    }
    text.push_str(&format!(
        "\n{}",
        f.call_method1(
            "_join_hint_segments",
            ("↑↓-scroll", "r-refresh", "←/esc-back")
        )?
    ));
    trace!("result=<private>");
    Ok(text)
}

/// Summarize selected commits without exposing subjects in diagnostics.
/// Parameters: selected - active branch.
/// Returns: commit preview.
fn preview(selected: &Obj) -> PyResult<String> {
    trace!("selected=<private>");
    let mut text = format!(
        "\n{} · {}:",
        selected.getattr("project_name")?,
        display_or(&selected.getattr("branch_name")?, "current branch")?
    );
    let commits = selected.getattr("commits")?;
    if commits.is_truthy()? {
        for item in commits.try_iter()?.take(4) {
            let item = item?;
            text.push_str(&format!(
                "\n  {} {}",
                item.getattr("sha")?,
                item.getattr("subject")?
            ));
        }
        if commits.len()? > 4 {
            text.push_str(&format!("\n  … {} more in review", commits.len()? - 4));
        }
    } else {
        text.push_str("\n  commit subjects unavailable");
    }
    trace!("result=<private>");
    Ok(text)
}

/// Show branch review requirements and the selected commit preview.
/// Parameters: c - controller; f - display facade.
/// Returns: push menu.
#[pyfunction]
pub fn render_unpushed_push_menu(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display>");
    let candidates = c.getattr("_unpushed_push_candidates")?;
    let count = candidates.len()?;
    let mut cursor = c.getattr("_unpushed_push_cursor")?.extract::<isize>()?;
    if count > 0 {
        cursor = cursor.rem_euclid(count as isize);
        c.setattr("_unpushed_push_cursor", cursor)?;
    }
    let page = cursor.div_euclid(5);
    let mut text = format!(
        "↑ outgoing branches — {count} target(s) · page {}/{}",
        page + 1,
        count.div_ceil(5).max(1)
    );
    if count == 0 {
        text.push_str("\nNo local branches with outgoing commits.\nEnter ignored · ←/esc-back");
    } else {
        let start = page as usize * 5;
        for i in start..count.min(start + 5) {
            let row = candidates.get_item(i)?;
            let focus = marker(i == cursor as usize);
            let visibility =
                f.call_method1("format_visibility_indicator", (row.getattr("visibility")?,))?;
            let review = if !c
                .call_method1("_candidate_requires_push_review", (&row,))?
                .is_truthy()?
            {
                " · VIBE MODE · review skipped"
            } else if c
                .getattr("_unpushed_push_reviewed_paths")?
                .contains(row.getattr("push_key")?)?
            {
                " ✓ reviewed"
            } else {
                " · review required"
            };
            let branch = display_or(&row.getattr("branch_name")?, "current branch")?;
            let behind = row.getattr("behind")?;
            let blocked = if behind.is_truthy()? {
                format!(" · ↓{behind} behind (blocked)")
            } else {
                String::new()
            };
            let project =
                c.call_method1("_project_metrics_for_name", (row.getattr("project_name")?,))?;
            text.push_str(&format!(
                "\n{focus}{project} · {branch} → {}{visibility} ↑{}{blocked}{review}",
                row.getattr("display_target")?,
                row.getattr("count")?
            ));
        }
        text.push_str(&preview(&candidates.get_item(cursor)?)?);
        text.push_str("\n↑↓ project · → review · Enter push selected · ←/esc-back");
    }
    trace!("result=<private>");
    Ok(text)
}
