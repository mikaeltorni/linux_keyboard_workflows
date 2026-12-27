use super::*;

/// Handle checkout selection, including deletion and return to the originating menu.
/// Parameters: c - controller; k - press; repo - project rather than note selection.
/// Returns: routing decision.
pub(super) fn pick<'py>(c: &Obj<'py>, k: &Key<'py>, repo: bool) -> Decision<'py> {
    trace!("c=<notes> k=<private> repo={repo}");
    let (choices, cursor, screen, leave) = if repo {
        (
            "_repo_choices",
            "_repo_cursor",
            "project_repo",
            "_leave_project_repo",
        )
    } else {
        (
            "_worktree_choices",
            "_worktree_cursor",
            "note_worktree",
            "_leave_note_worktree",
        )
    };
    let rows = c.getattr(choices)?;
    let result = if scroll(c, k, &rows, cursor, screen)? {
        swallowed(c)?
    } else if k.cancel || k.horizontal == Some(-1) {
        c.call_method0(leave)?
    } else if k.is("KEY_DELETE")? || ((k.enter || k.horizontal == Some(1)) && rows.is_truthy()?) {
        if repo && c.getattr("_repo_project_id")?.is_none() {
            let result = swallowed(c)?;
            trace!("result=<route>");
            return Ok(result);
        }
        let chosen = if k.is("KEY_DELETE")? {
            c.py().None().into_bound(c.py())
        } else {
            let item = rows.get_item(c.getattr(cursor)?)?;
            if repo {
                k.api
                    .getattr("os")?
                    .getattr("path")?
                    .call_method1("join", (c.getattr("projects_root")?, item))?
            } else {
                item.get_item(0)?
            }
        };
        if repo {
            let id = c.getattr("_repo_project_id")?;
            c.getattr("store")?
                .call_method1("set_project_path", (id, chosen))?;
            c.call_method0(leave)?
        } else {
            c.call_method1("_assign_note_worktree", (chosen,))?
        }
    } else {
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}

/// Navigate read-only commit rows and refresh when idle.
/// Parameters: c - controller; k - press.
/// Returns: routing decision.
pub(super) fn commits<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let log = c.getattr("_commit_log")?;
    let result = if k.cancel || k.horizontal == Some(-1) {
        c.call_method0("_leave_commit_log")?
    } else {
        if k.is("KEY_R")? && !c.getattr("_commit_log_pending")?.is_truthy()? {
            c.setattr("_commit_log_message", "")?;
            c.call_method0("_start_commit_log_read")?;
            paint(c, "commit_log")?;
        } else if log.is_truthy()? {
            scroll(
                c,
                k,
                &log.getattr("commits")?,
                "_commit_log_cursor",
                "commit_log",
            )?;
        }
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}

/// Resolve a digit bank relative to the visible project page.
/// Parameters: c - controller; k - press; digit - digit slot.
/// Returns: routing decision.
fn filter<'py>(c: &Obj<'py>, k: &Key, digit: usize) -> Decision<'py> {
    trace!("c=<notes> k=<private> digit={digit}");
    let left = k.left.unwrap_or(k.ctrl && !k.right);
    let slot = k
        .api
        .call_method(
            "project_quick_assign_slot",
            (digit,),
            Some(&[("left_ctrl_down", left), ("right_ctrl_down", k.right)].into_py_dict(c.py())?),
        )?
        .extract::<usize>()?;
    let index = c.getattr("_worktree_diff_page")?.extract::<usize>()?
        * k.api.getattr("_SLOT_PAGE_SIZE")?.extract::<usize>()?
        + slot;
    let fields = PyDict::new(c.py());
    fields.set_item("digit_slot", digit)?;
    fields.set_item("absolute_index", index)?;
    fields.set_item("left_ctrl", left)?;
    fields.set_item("right_ctrl", k.right)?;
    c.getattr("logger")?.call_method(
        "info",
        ("notes_mode.py:worktree_diff_slot_bank",),
        Some(&fields),
    )?;
    let result = c.call_method1("_toggle_worktree_diff_filter", (index,))?;
    trace!("result=<route>");
    Ok(result)
}

/// Page, filter or refresh the worktree summary.
/// Parameters: c - controller; k - press.
/// Returns: routing decision.
pub(super) fn diff<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let result = if let Some(step) = k.horizontal.filter(|_| k.ctrl) {
        let count = k
            .api
            .call_method1(
                "_slot_page_count",
                (c.getattr("_worktree_diff_projects")?.len()?,),
            )?
            .extract::<i64>()?;
        if count > 1 {
            rotate(c, "_worktree_diff_page", step, count, true)?;
            paint(c, "worktree_diff")?;
        }
        swallowed(c)?
    } else if let Some(slot) = digit(k)? {
        filter(c, k, slot)?
    } else if k.is("KEY_A")? && !k.ctrl {
        c.call_method0("_enter_worktree_diff_agent_menu")?
    } else if k.cancel || k.horizontal == Some(-1) {
        c.call_method0("_leave_worktree_diff_menu")?
    } else {
        if k.is("KEY_R")? {
            if !k.ctrl {
                c.setattr("_worktree_diff_filter", PySet::empty(c.py())?)?;
                c.setattr("_worktree_diff_cursor", 0)?;
            }
            c.call_method0("_collect_worktree_diff_rows")?;
            paint(c, "worktree_diff")?;
        } else {
            scroll(
                c,
                k,
                &c.getattr("_worktree_diff_rows")?,
                "_worktree_diff_cursor",
                "worktree_diff",
            )?;
        }
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}

/// Keep explicit review checks on Enter and private-only approval.
/// Parameters: c - controller; k - press.
/// Returns: routing decision.
pub(super) fn push<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let rows = c.getattr("_unpushed_push_candidates")?;
    let result = if k.horizontal == Some(1) && !k.alt && rows.is_truthy()? {
        c.call_method0("_open_unpushed_push_review")?
    } else if k.cancel || k.horizontal == Some(-1) {
        c.call_method0("_leave_unpushed_push_menu")?
    } else {
        if k.enter && !k.alt {
            let candidate = c.call_method0("_current_unpushed_push_candidate")?;
            if candidate.is_none() {
                let path = c.getattr("_unpushed_push_reviewed_path")?;
                let path = if path.is_truthy()? {
                    path.extract::<String>()?
                } else {
                    String::new()
                };
                event!(c,"notes_mode.py:unpushed_push_enter_ignored","reviewed_path"=>path);
            } else {
                let bypass = c.getattr("_unpushed_private_only_push_menu")?.is_truthy()?
                    && candidate.getattr("visibility")?.eq("private")?;
                c.call_method1(
                    if bypass {
                        "_queue_approved_unpushed_push"
                    } else {
                        "_push_reviewed_candidate"
                    },
                    (candidate,),
                )?;
            }
        } else if let Some(step) = k.vertical {
            if rows.is_truthy()? {
                rotate(c, "_unpushed_push_cursor", step, rows.len()? as i64, true)?;
                paint(c, "unpushed_push_menu")?;
            }
        }
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}
