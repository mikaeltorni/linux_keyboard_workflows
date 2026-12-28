//! Explains a review that has no diff to show, or that is about to close.

use keyboard_workflows::trace;
use pyo3::prelude::*;

/// Counts merges that the user dismissed from the review queue.
pub(crate) const DISMISSED: &str = "Merged locally · dismissed from queue";

const CLEAN_ACTION: &str = "No remaining task diff · Enter continue · Ctrl+Enter skip review";

/// What a loaded checkout still has to show.
struct Checkout {
    files: bool,
    /// Whether commits from elsewhere are included.
    external: bool,
    reviewed: bool,
    /// The remote branch that already has its commits, or nothing.
    published: String,
    published_files: bool,
}

/// Read one checkout.
///
/// Parameters: workspace - Python workspace.
/// Returns: its state.
fn read(workspace: &Bound<PyAny>) -> PyResult<Checkout> {
    trace!("read: parameters=workspace");
    let set = |name: &str| workspace.getattr(name)?.is_truthy();
    let result = Checkout {
        files: set("files")?,
        external: set("external_delta")?,
        reviewed: set("reviewed_head")?,
        published: workspace.getattr("published_ref")?.extract::<Option<String>>()?.unwrap_or_default(),
        published_files: set("published_files")?,
    };
    trace!("read: files={} published={}", result.files, result.published);
    Ok(result)
}

/// Explain a clean checkout and offer the available actions.
///
/// Parameters: workspace - selected checkout; pending - whether a confirmation is shown;
/// completion - whether the task can be finished; required - whether the stack needs this review;
/// published_step - whether this publication can be passed.
/// Returns: text lines, and action lines for the footer.
#[pyfunction]
pub fn empty_review(
    workspace: &Bound<PyAny>,
    pending: bool,
    completion: bool,
    required: bool,
    published_step: bool,
) -> PyResult<(Vec<String>, Vec<&'static str>)> {
    trace!("empty_review: pending={pending} completion={completion} required={required} step={published_step}");
    let checkout = read(workspace)?;
    let (mut lines, mut controls) = (Vec::new(), Vec::new());
    if !pending {
        lines.push("Working tree is clean.".to_owned());
        controls.push("Alt+↑/↓ sessions · Ctrl+Alt+↑/↓ worktrees · Esc-close");
    }
    if checkout.reviewed {
        lines.push("Already reviewed. No changes since review.".to_owned());
    }
    if !checkout.published.is_empty() {
        lines.push(format!("Already published on {}.", checkout.published));
        if checkout.published_files {
            controls.push("H = view published diff");
        }
    }
    if !pending && completion {
        controls.push(if published_step {
            "→ / Enter continue · Ctrl+Enter skip review"
        } else if required {
            CLEAN_ACTION
        } else {
            "No remaining task diff · Ctrl+Enter finish task without review; Enter confirms moving it to Done"
        });
    }
    trace!("empty_review: lines={lines:?} controls={controls:?}");
    Ok((lines, controls))
}

/// Write the small prompt shown while a close is checked or confirmed.
///
/// Parameters: workspace - selected checkout, if loaded; message - confirmation text;
/// scope - task checkouts, if known; required - whether the stack needs this review;
/// loading - whether Git is read; pending - whether a confirmation is shown;
/// visible - whether the full review is on screen.
/// Returns: the prompt, or empty text to keep the full review.
#[pyfunction]
pub fn close_prompt(
    workspace: Option<&Bound<PyAny>>,
    message: &str,
    scope: Option<&Bound<PyAny>>,
    required: bool,
    loading: bool,
    pending: bool,
    visible: bool,
) -> PyResult<String> {
    trace!("close_prompt: required={required} loading={loading} pending={pending} visible={visible}");
    let checkout = workspace.map(read).transpose()?;
    let count = |name: &str| scope.map_or(Ok(0), |scope| scope.getattr(name)?.len());
    let result = if required && loading && checkout.is_none() {
        // Switching checkouts keeps the open review and its checklist in place.
        if visible && count("files")? > 0 {
            String::new()
        } else {
            "Checking session changes…\nCtrl+Enter skip review · Esc cancel".to_owned()
        }
    } else if !required || checkout.as_ref().is_some_and(|item| item.files || item.external) {
        String::new()
    } else if !pending {
        // A clean checkout still needs the Enter recheck. Keep an existing
        // checklist when the user is browsing between worktrees.
        if !visible && checkout.as_ref().is_some_and(|item| !item.reviewed && item.published.is_empty()) {
            format!("{message}\n{CLEAN_ACTION} · Esc cancel").trim_start().to_owned()
        } else {
            String::new()
        }
    } else {
        let mut lines = vec![message.to_owned()];
        if let Some(checkout) = checkout {
            if !checkout.published.is_empty() {
                lines.push(format!("Already published on {}.", checkout.published));
                if checkout.published_files {
                    lines.push("H = view published diff".to_owned());
                }
            } else if checkout.reviewed {
                lines.push("Already reviewed. No changes since review.".to_owned());
            }
        }
        let dismissed = count("dismissed")?;
        if dismissed > 0 {
            lines.push(format!("{DISMISSED} ({dismissed})"));
        }
        lines.join("\n")
    };
    trace!("close_prompt: chars={}", result.len());
    Ok(result)
}
