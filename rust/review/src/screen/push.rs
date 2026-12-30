//! Committed changes, grouped approvals and local read-only review screens.
use super::{extend, Lines, Object};
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyString};

/// Group change IDs by project and destination in first-seen order.
/// Parameters: c - queued review controller; frame - overlay formatter.
/// Returns: confirmation card with bounded commit previews.
#[pyfunction]
pub(super) fn render_confirmation<'py>(
    c: &Object<'py>,
    frame: &Object<'py>,
) -> PyResult<Object<'py>> {
    trace!("c=<controller> frame=<formatter>");
    let py = c.py();
    let batch = c.getattr("_batch_position")?;
    let patches = c.getattr("_session_plan")?.getattr("patches")?;
    let groups = PyDict::new(py);
    for entry in patches.try_iter()? {
        let item = entry?.getattr("candidate")?;
        let key = (
            item.getattr("project_name")?,
            item.getattr("display_target")?,
        );
        let heads = groups.call_method1("setdefault", (key, PyList::empty(py)))?;
        heads.call_method1("append", (item.getattr("review_head")?,))?;
    }
    let count = patches.len()?;
    let noun = if count == 1 { "change" } else { "changes" };
    let lines = PyList::empty(py);
    lines.append(format!(
        "Queued review {}/{} · {count} {noun} with no files left to review",
        batch.get_item(0)?,
        batch.get_item(1)?
    ))?;
    lines.append(
        "Already skipped, submitted or without a diff. Pushing still needs your approval.",
    )?;
    lines.append("")?;
    for (key, heads) in groups.iter() {
        let mut ids = Vec::new();
        for head in heads.try_iter()?.take(4) {
            ids.push(
                head?
                    .extract::<String>()?
                    .chars()
                    .take(8)
                    .collect::<String>(),
            );
        }
        let more = if heads.len()? > 4 {
            format!(" and {} more", heads.len()? - 4)
        } else {
            String::new()
        };
        lines.append(PyString::new(py, "{} → {} · {}{}").call_method1(
            "format",
            (key.get_item(0)?, key.get_item(1)?, ids.join(", "), more),
        )?)?;
    }
    let notice = c.getattr("_review_notice")?;
    if notice.is_truthy()? {
        lines.append("")?;
        lines.append(notice)?;
    }
    let result = frame.call1((
        lines,
        vec!["P / Enter = approve and push all · Esc end review"],
    ))?;
    trace!("result=<confirmation>");
    Ok(result)
}

/// Label the selected review and its terminal in a batch.
/// Parameters: c - current review controller.
/// Returns: the review title.
fn review_title<'py>(c: &Object<'py>) -> PyResult<Object<'py>> {
    trace!("c=<controller>");
    let py = c.py();
    let batch = c.getattr("_batch_position")?;
    let title = if batch.is_truthy()? {
        let mut title = PyString::new(py, "Queued review {}/{}")
            .call_method1("format", (batch.get_item(0)?, batch.get_item(1)?))?;
        let plan = c.getattr("_session_plan")?;
        if plan.is_truthy()? && plan.getattr("tmux_name")?.is_truthy()? {
            title = title.add(" · ")?.add(plan.getattr("tmux_name")?)?;
        }
        title
    } else {
        PyString::new(
            py,
            if c.call_method0("_multiple_cli_worktrees")?.is_truthy()? {
                "CLI review"
            } else {
                "Single review"
            },
        )
        .into_any()
    };
    trace!("result=<review title>");
    Ok(title)
}

/// Describe the current queue position, destination and selected commit subject.
/// Parameters: c - active review; facade - shared display constants; candidate - selected range;
/// local - read-only review; lines - body rows; controls - footer commands.
/// Returns: None.
fn header(
    c: &Object,
    facade: &Object,
    candidate: &Object,
    local: bool,
    lines: &Lines,
    controls: &Lines,
) -> PyResult<()> {
    trace!("c=<controller> facade=<module> candidate=<private> local={local} lines=<private> controls=<footer>");
    let py = c.py();
    let title = review_title(c)?;
    let branch = candidate.getattr("branch_name")?;
    let branch = if branch.is_truthy()? {
        branch
    } else {
        PyString::new(py, "HEAD").into_any()
    };
    let repo = candidate.getattr("repo_path")?;
    let (destination, context) = if local {
        (PyString::new(py, "review only").into_any(), repo)
    } else {
        (
            PyString::new(py, "→ {}")
                .call_method1("format", (candidate.getattr("display_target")?,))?,
            PyString::new(py, "{} · {}")
                .call_method1("format", (candidate.getattr("identity")?, repo))?,
        )
    };
    lines.append(PyString::new(py, "{} · {}     {} {}").call_method1(
        "format",
        (
            title,
            candidate.getattr("project_name")?,
            branch,
            destination,
        ),
    )?)?;
    lines.append(facade.getattr("REVIEW_CONTEXT_ROW_MARKER")?.add(context)?)?;
    let plan = c.getattr("_session_plan")?;
    if plan.is_truthy()? {
        let mut names = Vec::new();
        for patch in plan.getattr("patches")?.try_iter()? {
            names.push(patch?.getattr("candidate")?.getattr("project_name")?.extract()?);
        }
        super::repositories(lines, names)?;
    }
    let pages = c.getattr("_subject_pages")?;
    if pages.is_truthy()? {
        let index = c.getattr("_subject_page")?;
        let hint = if pages.len()? > 1 {
            controls.append("Tab next")?;
            format!(" {}/{}", index.add(1)?, pages.len()?)
        } else {
            String::new()
        };
        lines.append(
            PyString::new(py, "Log{}   {}")
                .call_method1("format", (hint, pages.get_item(index)?))?,
        )?;
    }
    let message = c.getattr("message")?;
    if message.is_truthy()? {
        extend(lines, &message.call_method0("splitlines")?)?;
    }
    trace!("result=()");
    Ok(())
}

/// Select the precise action offered after all files have been reviewed.
/// Parameters: c - active review; candidate - selected range; skipped - includes previously skipped work.
/// Returns: the push instruction without its color marker.
fn push_action(c: &Object, candidate: &Object, skipped: bool) -> PyResult<&'static str> {
    trace!("c=<controller> candidate=<private> skipped={skipped}");
    let result = if c.getattr("_push_closes_task")?.is_truthy()? {
        "✓ reviewed · P / Enter = push or queue and close task · Esc = cancel"
    } else if c.getattr("_batch_position")?.is_truthy()? {
        if skipped {
            "Includes skipped changes · P / Enter = push and continue · Esc = end review"
        } else {
            "✓ reviewed · P / Enter = push and continue · Esc = end review"
        }
    } else if candidate.getattr("delivery_repo")?.is_truthy()? {
        "✓ reviewed · P / Enter = push or queue · Esc-close"
    } else {
        "✓ all files reviewed · Enter push this branch · Esc close"
    };
    trace!("result={result}");
    Ok(result)
}

/// Render the loaded patch and offer navigation or approval according to its checklist.
/// Parameters: c - active review; facade - shared display constants; candidate - selected range;
/// local - read-only review; lines - body rows; controls - footer commands.
/// Returns: None.
fn patch(
    c: &Object,
    facade: &Object,
    candidate: &Object,
    local: bool,
    lines: &Lines,
    controls: &Lines,
) -> PyResult<()> {
    trace!("c=<controller> facade=<module> candidate=<private> local={local} lines=<private> controls=<footer>");
    let skipped =
        candidate.hasattr("walkthrough")? && candidate.getattr("walkthrough")?.is_truthy()?;
    let files = c.getattr("workspace")?.getattr("files")?.is_truthy()?;
    if files {
        extend(lines, &c.call_method0("_render_page_with_map")?)?;
        if local {
            controls.append("A agent · Ctrl+Super+J return")?;
        } else {
            controls.append(facade.getattr("EDITOR_BUTTON")?)?;
        }
        if c.call_method0("_can_decline")?.is_truthy()? {
            controls.append(facade.getattr("DECLINE_BUTTON")?)?;
        }
    } else {
        lines.append(if skipped {
            "No files left to walk through."
        } else {
            "No code changes found in the reviewed commits."
        })?;
        extend(lines, &c.call_method0("_standalone_sidebar")?)?;
    }
    let notice = c.getattr("_review_notice")?;
    if notice.is_truthy()? {
        lines.append(notice)?;
    }
    if files && !c.getattr("confirm_accept")?.is_truthy()? {
        controls.append(c.call_method0("_navigation_hint")?)?;
        let mut hint = c.call_method0("_review_action_hint")?;
        if !local {
            let escape = if c.getattr("_batch_position")?.is_truthy()? {
                "Esc end review"
            } else {
                "Esc close"
            };
            hint = hint
                .add("    Enter after all files are checked    ")?
                .add(escape)?;
        }
        controls.append(hint)?;
    } else if !local {
        controls.append(
            facade
                .getattr("REVIEW_HUNK_ROW_MARKER")?
                .add(push_action(c, candidate, skipped)?)?,
        )?;
    } else {
        let plan = c.getattr("_session_plan")?;
        let more = plan.is_truthy()?
            && plan.getattr("patches")?.len()? > 1
            && crate::session::next_pending_offset(&plan, &facade.getattr("LocalRange")?)?
                .is_some();
        let prompt = if more {
            "✓ reviewed · → or Enter next worktree"
        } else {
            "✓ all files reviewed · → or Enter close"
        };
        controls.append(facade.getattr("REVIEW_HUNK_ROW_MARKER")?.add(prompt)?)?;
    }
    if local {
        controls.append("Local commits · review only · Esc close")?;
    }
    trace!("result=()");
    Ok(())
}

/// Build a committed review, including the empty and confirmation-only screens.
/// Parameters: c - active review; facade - shared display helpers; confirmation_open - queue predicate;
/// confirmation - grouped approval renderer; progress - committed totals formatter.
/// Returns: overlay body and controls.
#[pyfunction]
pub(super) fn render_push<'py>(
    c: &Object<'py>,
    facade: &Object<'py>,
    confirmation_open: &Object<'py>,
    confirmation: &Object<'py>,
    progress: &Object<'py>,
) -> PyResult<Object<'py>> {
    trace!("c=<controller> facade=<module> confirmation_open=<predicate> confirmation=<renderer> progress=<formatter>");
    let candidate = c.getattr("_push_candidate")?;
    let result = if candidate.is_none() {
        PyString::new(c.py(), "🔎 push review\nNo project selected.")
            .add(facade.getattr("REVIEW_FOOTER")?)?
            .add("Esc-close")?
    } else if confirmation_open.call1((c,))?.is_truthy()? {
        confirmation.call1((c,))?
    } else {
        let lines = PyList::empty(c.py());
        let controls = PyList::empty(c.py());
        let local = candidate.is_instance(&facade.getattr("LocalRange")?)?;
        header(c, facade, &candidate, local, &lines, &controls)?;
        let workspace = c.getattr("workspace")?;
        if c.getattr("loading")?.is_truthy()? || workspace.is_none() {
            extend(&lines, &c.call_method0("_standalone_sidebar")?)?;
            controls.append("Esc-close")?;
        } else {
            extend(
                &lines,
                &progress.call1((
                    &candidate,
                    workspace,
                    c.getattr("reviewed_files")?,
                    c.getattr("_following")?,
                    c.getattr("reader")?.getattr("DIFF_COLUMN_CHARS")?,
                ))?,
            )?;
            patch(c, facade, &candidate, local, &lines, &controls)?;
        }
        if c.call_method0("session_skip_enabled")?.is_truthy()? {
            controls.append("Ctrl+Enter skip this session")?;
        }
        if c.call_method0("queue_skip_enabled")?.is_truthy()? {
            controls.append("Skip all queued - Ctrl+Left Alt+Enter")?;
        }
        facade.call_method1("review_frame", (lines, controls))?
    };
    trace!("result=<review>");
    Ok(result)
}
