//! Review handlers run under the controller lock on the evdev thread. Keep
//! this path silent, even with debugging enabled, so a stopped terminal
//! cannot block keyboard forwarding.

use pyo3::prelude::*;
use pyo3::types::{IntoPyDict, PyTuple};

type Object<'py> = Bound<'py, PyAny>;
type Decision<'py> = PyResult<Object<'py>>;

#[derive(FromPyObject)]
struct Key<'py> {
    code: i32,
    ctrl_down: bool,
    alt_down: bool,
    shift_down: bool,
    preview: bool,
    ordered_candidate: Object<'py>,
}

struct Press<'py> {
    key: Key<'py>,
    facade: Object<'py>,
    bindings: Object<'py>,
    unhandled: Object<'py>,
    consumed: Object<'py>,
    plain: bool,
    ctrl_only: bool,
    close: bool,
    enter: bool,
    vertical: Option<i32>,
    horizontal: Option<i32>,
    page: Option<i32>,
}

impl<'py> Press<'py> {
    /// Resolve common shortcuts through the live keymap.
    /// Parameters: key - typed press; context - lazy controller, keymap and routing constants.
    /// Returns: the press with resolved key families.
    fn resolve(key: Key<'py>, context: &Object<'py>) -> PyResult<Self> {
        let facade = context.call_method0("_facade")?;
        let codes = facade.getattr("ecodes")?;
        let matches = |name: &str| codes.getattr(name)?.eq(key.code);
        let direction = |before, after| -> PyResult<Option<i32>> {
            Ok(if matches(before)? {
                Some(-1)
            } else if matches(after)? {
                Some(1)
            } else {
                None
            })
        };
        Ok(Self {
            plain: !(key.ctrl_down || key.alt_down || key.shift_down),
            ctrl_only: key.ctrl_down && !key.alt_down && !key.shift_down,
            close: matches("KEY_ESC")? || matches("KEY_BACKSPACE")?,
            enter: matches("KEY_ENTER")? || matches("KEY_KPENTER")?,
            vertical: direction("KEY_UP", "KEY_DOWN")?,
            horizontal: direction("KEY_LEFT", "KEY_RIGHT")?,
            page: direction("KEY_PAGEUP", "KEY_PAGEDOWN")?,
            bindings: context.call_method0("_keymap")?,
            unhandled: context.getattr("UNHANDLED")?,
            consumed: context.getattr("CONSUMED")?,
            facade,
            key,
        })
    }

    /// Check a shortcut from notes_keymap.
    /// Parameters: self - press; name - binding attribute.
    /// Returns: whether the keycode matches.
    fn binding(&self, name: &str) -> PyResult<bool> {
        self.bindings.getattr(name)?.eq(self.key.code)
    }

    /// Recognize Ctrl+Right before preview filtering or file acceptance.
    /// Parameters: self - press.
    /// Returns: whether to skip this worktree.
    fn skip_tree(&self) -> PyResult<bool> {
        Ok(self.ctrl_only && self.binding("REVIEW_SKIP_WORKTREE_KEYCODE")?)
    }

    /// Confirm or cancel reverting the current file.
    /// Parameters: self - press; c - locked controller.
    /// Returns: consumed decision.
    fn decline(&self, c: &Object<'py>) -> Decision<'py> {
        if self.close || self.horizontal == Some(-1) {
            c.setattr("_decline_generation", c.py().None())?;
            c.call_method0("_present")?;
        } else if self.enter && self.plain {
            c.setattr("_decline_generation", c.py().None())?;
            c.setattr("confirm_accept", false)?;
            c.setattr("accepting", true)?;
            c.setattr("message", "Committing file revert…")?;
            c.call_method0("_present")?;
            let work = self.facade.call_method1(
                "partial",
                (
                    c.getattr("_commit_decline")?,
                    c.getattr("_generation")?,
                    c.getattr("workspace")?,
                    c.getattr("_baseline")?,
                    c.call_method0("_file")?,
                ),
            )?;
            let kwargs = [("name", "review-decline")].into_py_dict(c.py())?;
            c.call_method("_submit", (work,), Some(&kwargs))?;
        }
        Ok(self.consumed.clone())
    }
}

/// Give open prompts priority over history, push actions and navigation.
/// Parameters: c - locked controller; p - resolved key; context - review module.
/// Returns: handler decision or the shared unhandled sentinel.
fn review_prompt<'py>(c: &Object<'py>, p: &Press<'py>, context: &Object<'py>) -> Decision<'py> {
    let prompt = context.call_method1("current_prompt", (c,))?;
    if prompt.is_truthy()? {
        let handler = if prompt.is_instance(&context.getattr("QueueSkipPrompt")?)? {
            "handle_queue_skip_key"
        } else {
            "handle_skip_key"
        };
        return context.call_method1(handler, (c, prompt, p.key.code, p.plain));
    }
    if c.getattr("preparing_open")?.is_truthy()? {
        if p.close {
            c.call_method0("close")?;
        }
        return Ok(p.consumed.clone());
    }
    if c.getattr("_decline_generation")?
        .eq(c.getattr("_generation")?)?
    {
        return p.decline(c);
    }
    if c.getattr("_edits")?.is_truthy()? {
        let accepting = c.getattr("accepting")?.is_truthy()?;
        let navigation = p.close
            || p.page.is_some()
            || p.horizontal.is_some()
            || (p.vertical.is_some() && !p.key.alt_down);
        if accepting || p.enter || !navigation {
            if p.enter && p.plain && !accepting && c.getattr("confirm_accept")?.is_truthy()? {
                c.call_method0("_approve_edits")?;
            }
            return Ok(p.consumed.clone());
        }
    }
    Ok(p.unhandled.clone())
}

/// Toggle published files and prevent editing while viewing them.
/// Parameters: c - locked controller; p - resolved press.
/// Returns: handler decision or the shared unhandled sentinel.
fn review_history<'py>(c: &Object<'py>, p: &Press<'py>) -> Decision<'py> {
    let k = &p.key;
    let workspace = c.getattr("workspace")?;
    let toggle = p.plain && p.binding("REVIEW_PUBLISHED_KEYCODE")?;
    if workspace.is_truthy()?
        && ((k.preview && (toggle || p.close))
            || (toggle
                && workspace.getattr("published_files")?.is_truthy()?
                && !workspace.getattr("files")?.is_truthy()?
                && !c.getattr("loading")?.is_truthy()?
                && !c.getattr("accepting")?.is_truthy()?))
    {
        let files = if k.preview {
            PyTuple::empty(c.py()).into_any()
        } else {
            workspace.getattr("published_files")?
        };
        let kwargs = [("files", files)].into_py_dict(c.py())?;
        kwargs.set_item("viewing_published", !k.preview)?;
        c.setattr(
            "workspace",
            p.facade
                .call_method("replace", (workspace,), Some(&kwargs))?,
        )?;
        c.call_method0("_warm_visual_cache")?;
        c.getattr("reader")?.call_method1("select", (0,))?;
        c.call_method0("_present")?;
        return Ok(p.consumed.clone());
    }
    if k.preview
        && !(p.skip_tree()?
            || (p.vertical.is_some() && !k.alt_down)
            || p.page.is_some()
            || (p.horizontal.is_some() && k.alt_down))
    {
        return Ok(p.consumed.clone());
    }
    if c.call_method1(
        "_handle_delivery_choice",
        (k.code, k.ctrl_down, k.alt_down, k.shift_down),
    )?
    .is_truthy()?
    {
        return Ok(p.consumed.clone());
    }
    Ok(p.unhandled.clone())
}

impl<'py> Press<'py> {
    /// Handle an explicit push review before other delivery shortcuts.
    /// Parameters: self - press; c - locked controller.
    /// Returns: a decision when the push review owns this key.
    fn push(&self, c: &Object<'py>) -> PyResult<Option<Object<'py>>> {
        let k = &self.key;
        let candidate = &k.ordered_candidate;
        let push = self.binding("REVIEW_PUSH_KEYCODE")?;
        if self.plain && self.binding("REVIEW_SUBJECT_KEYCODE")? {
            c.call_method0("_next_subject")?;
        } else if k.alt_down && self.enter {
            // Alt+Enter must never publish.
        } else if self.close {
            return c.call_method0("close").map(Some);
        } else {
            let local = candidate.is_instance(&self.facade.getattr("LocalRange")?)?;
            if local && (self.enter || push) {
                if self.enter && self.plain && c.call_method0("_push_review_ready")?.is_truthy()? {
                    c.call_method0("_advance_completed_worktree")?;
                }
                return Ok(Some(self.consumed.clone()));
            }
            let ordered = candidate.is_truthy()?
                && !local
                && candidate.getattr("delivery_repo")?.is_truthy()?;
            if self.enter && ordered && !self.plain {
                return Ok(Some(self.consumed.clone()));
            }
            if !(self.enter || (ordered && push && self.plain)) {
                return Ok(None);
            }
            if c.call_method0("_push_review_ready")?.is_truthy()? {
                let kwargs = [("push", true)].into_py_dict(c.py())?;
                c.call_method("_check_push_approval", (), Some(&kwargs))?;
            } else {
                c.call_method0("_block_unpushed_push")?;
            }
        }
        Ok(Some(self.consumed.clone()))
    }

    /// Finish, publish or cancel an outstanding completion.
    /// Parameters: self - press; c - locked controller.
    /// Returns: completion decision.
    fn complete(&self, c: &Object<'py>) -> Decision<'py> {
        let candidate = &self.key.ordered_candidate;
        if !candidate.is_none() && self.enter {
            if self.plain {
                let kwargs = [("close_after", true)].into_py_dict(c.py())?;
                c.call_method("_push_from_close_confirmation", (candidate,), Some(&kwargs))?;
            }
            return Ok(self.consumed.clone());
        }
        let code = if !candidate.is_none() && self.plain && self.binding("REVIEW_CLOSE_KEYCODE")? {
            self.facade
                .getattr("ecodes")?
                .getattr("KEY_ENTER")?
                .extract()?
        } else {
            self.key.code
        };
        c.call_method1("_handle_pending_completion_key", (code,))
    }

    /// Route worktree, session and file changes before movement within a file.
    /// Parameters: self - press; c - locked controller.
    /// Returns: None after the action.
    fn navigate(&self, c: &Object<'py>) -> PyResult<()> {
        let k = &self.key;
        if self.skip_tree()? {
            if c.call_method0("_multiple_cli_worktrees")?.is_truthy()? {
                c.call_method1("_switch_worktree", (1,))?;
            }
            return Ok(());
        }
        let directions = self.bindings.getattr("REVIEW_WORKTREE_DIRECTIONS")?;
        if k.ctrl_down
            && directions.contains(k.code)?
            && (k.alt_down
                || (!k.shift_down && c.call_method0("_multiple_cli_worktrees")?.is_truthy()?))
        {
            c.call_method1("_switch_worktree", (directions.get_item(k.code)?,))?;
            return Ok(());
        }
        if let Some(step) = self.vertical.filter(|_| k.alt_down) {
            c.call_method1("_switch_session", (step,))?;
            return Ok(());
        }
        let workspace = c.getattr("workspace")?;
        if workspace.is_none() || !workspace.getattr("files")?.is_truthy()? {
            let kwargs = [("plain", self.plain)].into_py_dict(c.py())?;
            c.call_method("_handle_empty_review", (k.code,), Some(&kwargs))?;
        } else if self.plain && self.binding("REVIEW_DECLINE_KEYCODE")? {
            c.call_method0("request_decline")?;
        } else if self.plain && self.binding("REVIEW_AGENT_KEYCODE")? {
            c.call_method0("_jump_to_agent")?;
        } else if let Some(step) = self.horizontal.filter(|_| k.alt_down) {
            c.call_method1("_switch_file", (step,))?;
            if !k.preview {
                c.call_method0("_mark_current_page_visited")?;
            }
            c.call_method0("_present")?;
        } else {
            self.move_diff(c)?;
        }
        Ok(())
    }

    /// Scroll the current diff or accept the current review.
    /// Parameters: self - press; c - locked controller.
    /// Returns: None after any required redraw.
    fn move_diff(&self, c: &Object<'py>) -> PyResult<()> {
        let k = &self.key;
        if let Some(step) = self.vertical {
            let reader = c.getattr("reader")?;
            let file = c.call_method0("_file")?;
            if k.ctrl_down && k.shift_down {
                let last = file.getattr("lines")?.len()?.saturating_sub(1);
                reader.call_method1("select_line", (if step < 0 { 0 } else { last },))?;
            } else {
                let speed = if k.ctrl_down {
                    self.facade.getattr("FAST_SCROLL_LINES")?.extract::<i32>()?
                } else {
                    1
                };
                reader.call_method1("move_line", (file, step * speed))?;
            }
        } else if let Some(step) = self.page {
            c.call_method1(
                if k.shift_down {
                    "_jump_hunk"
                } else {
                    "_jump_page"
                },
                (step,),
            )?;
        } else if self.horizontal == Some(-1) {
            if c.getattr("confirm_accept")?.is_truthy()? {
                c.setattr("confirm_accept", false)?;
            } else {
                let index = c
                    .getattr("file_index")?
                    .extract::<usize>()?
                    .saturating_sub(1);
                c.getattr("reader")?.call_method1("select", (index,))?;
            }
        } else if self.enter && c.getattr("confirm_accept")?.is_truthy()? {
            c.call_method0("_accept")?;
            return Ok(());
        } else if self.horizontal == Some(1) {
            c.call_method0("_advance_or_accept")?;
            return Ok(());
        } else if k.ctrl_down
            && k.shift_down
            && !k.alt_down
            && self
                .facade
                .getattr("ecodes")?
                .getattr("KEY_E")?
                .eq(k.code)?
        {
            c.call_method0("open_editor")?;
            return Ok(());
        }
        if !k.preview {
            c.call_method0("_mark_current_page_visited")?;
            if c.call_method0("_current_file_pages_complete")?
                .is_truthy()?
            {
                c.setattr("_review_notice", "")?;
            }
        }
        c.call_method0("_present")?;
        Ok(())
    }
}

/// Apply delivery, completion and navigation in priority order.
/// Parameters: c - locked controller; p - resolved press with delivery candidate; context - review module.
/// Returns: the final routing decision.
fn review_action<'py>(c: &Object<'py>, p: &Press<'py>, context: &Object<'py>) -> Decision<'py> {
    let k = &p.key;
    let active = |name: &str| c.getattr(name)?.is_truthy();
    let push_review = active("_push_review")?;
    if push_review && !active("_edits")? {
        if let Some(decision) = p.push(c)? {
            return Ok(decision);
        }
    }
    if active("_vibe_result_visible")? {
        return context.getattr("FORWARDED");
    }
    if !push_review && p.plain && p.binding("REVIEW_PUSH_KEYCODE")? {
        if !active("loading")? && !active("accepting")? {
            if k.ordered_candidate.is_none() {
                return c.call_method0("_start_side_push");
            }
            c.call_method1("_push_from_close_confirmation", (&k.ordered_candidate,))?;
        }
        return Ok(p.consumed.clone());
    }
    let skip = p.ctrl_only && p.enter;
    if skip
        && active("_required_close")?
        && active("sessions")?
        && c.getattr("pending_completion")?.is_none()
        && !active("accepting")?
    {
        c.call_method0("_skip_review")?;
        return Ok(p.consumed.clone());
    }
    let loading = active("loading")?;
    if loading || active("_vibe_confirm_ui")? {
        if !loading && !c.getattr("pending_vibe_complete")?.is_none() {
            return c.call_method1("_handle_vibe_complete_confirm_key", (k.code,));
        }
        if p.close {
            return c.call_method0("close");
        }
        return Ok(p.consumed.clone());
    }
    if !c.getattr("pending_completion")?.is_none() {
        return p.complete(c);
    }
    if p.close {
        return c.call_method0("close");
    }
    if !active("accepting")? {
        if skip
            && active("_completion_review")?
            && !c.getattr("workspace")?.is_none()
            && active("sessions")?
            && c.getattr("sessions")?
                .get_item(c.getattr("session_index")?)?
                .getattr("note_id")?
                .is_truthy()?
        {
            c.call_method0("_skip_review")?;
        } else {
            p.navigate(c)?;
        }
    }
    Ok(p.consumed.clone())
}

/// Resolve each key once, preserving lazy candidate selection after prompts.
/// Parameters: c - locked controller; key - review key tuple; context - controller callbacks and bindings.
/// Returns: the first handler decision, including an explicit Python None.
#[pyfunction]
pub fn route_review<'py>(
    c: &Object<'py>,
    key: &Object<'py>,
    context: &Object<'py>,
) -> Decision<'py> {
    if !c.getattr("active")?.is_truthy()? {
        return context.getattr("CONSUMED");
    }
    let mut p = Press::resolve(key.extract()?, context)?;
    let prompt = review_prompt(c, &p, context)?;
    if !prompt.is(&p.unhandled) {
        return Ok(prompt);
    }
    let workspace = c.getattr("workspace")?;
    p.key.preview =
        workspace.is_truthy()? && workspace.getattr("viewing_published")?.is_truthy()?;
    let history = review_history(c, &p)?;
    if !history.is(&p.unhandled) {
        return Ok(history);
    }
    p.key.ordered_candidate = if c.getattr("_push_review")?.is_truthy()? {
        c.getattr("_push_candidate")?
    } else {
        c.call_method0("_final_review_push_candidate")?
    };
    let state = [("preview", p.key.preview)].into_py_dict(c.py())?;
    state.set_item("ordered_candidate", &p.key.ordered_candidate)?;
    let resolved = key.call_method("_replace", (), Some(&state))?;
    for handler in ["skip_queued_session", "confirm_empty_reviews"] {
        let result = context.call_method1(handler, (c, &resolved))?;
        if !result.is(&p.unhandled) {
            return Ok(result);
        }
    }
    review_action(c, &p, context)
}
