use super::*;

/// Format tokens through the controller's shared hint formatter.
/// Parameters: api - rendering callbacks; tokens - ordered text.
/// Returns: assembled hint.
fn join(api: &Obj, tokens: &[&str]) -> PyResult<String> {
    api.call_method1("_join_hint_segments", PyTuple::new(api.py(), tokens)?)?
        .extract()
}

/// Build the active compose shortcuts.
/// Parameters: api - rendering callbacks; c - notes controller.
/// Returns: compose hint.
#[pyfunction]
pub(super) fn notes_compose_hint(api: &Obj, c: &Obj) -> PyResult<String> {
    let mut parts = vec![
        "↑/↓ move lines (top/bottom: show notes)",
        "Ctrl+H/M/L priority",
        "Ctrl+J pin",
        "Ctrl+P project",
        "LCtrl+1-0 / RCtrl+11-20",
        "Ctrl+Shift+D daily",
        "Ctrl+D daily",
        "Ctrl+K night mode",
        "Ctrl+U agent preset",
        "Ctrl+Super+1-0 model",
        "Alt+K/L model",
        "Alt+I/O provider",
        "Alt+,/. effort",
        "Ctrl+I images",
        "Ctrl+Y schedule",
        "Ctrl+Shift+G tag",
        "Alt+1-0 tag slot",
    ];
    let focus = c.getattr("_compose_time_focus")?;
    let event = !c.getattr("_event_value")?.is_none();
    if focus.eq("schedule")? && !c.getattr("_schedule_value")?.is_none() {
        parts.extend(["F4 edit schedule popup", "Ctrl+Y remove schedule"]);
    } else if event {
        if c.getattr("_notify_before_value")?.is_none() {
            parts.push("Ctrl+T add notify-before");
        } else {
            if focus.eq("notify_before")? {
                parts.push("F4 edit notify popup");
            }
            parts.extend(["Ctrl+T remove notify-before", "Ctrl+N notification"]);
        }
    } else if !c.getattr("_deadline_value")?.is_none() {
        parts.extend([
            "F4 edit deadline popup",
            "Ctrl+T remove time",
            "Ctrl+N notification",
        ]);
    } else {
        parts.push("Ctrl+T add time");
    }
    if event && focus.eq("event")? {
        parts.push("F4 edit event popup");
    }
    parts.push(if event {
        "Ctrl+V remove event"
    } else {
        "Ctrl+V add event"
    });
    parts.push(if c.getattr("_todo_quick")?.is_truthy()? {
        "Shift+Enter newline  Enter/Esc add to in progress"
    } else {
        "Shift+Enter newline  Enter/Esc save"
    });
    join(api, &parts)
}

/// Format the static editor and chain shortcuts.
/// Parameters: api - rendering callbacks; mode - hint identifier.
/// Returns: one editor hint.
#[pyfunction]
pub(super) fn notes_editor_hint(api: &Obj, mode: &str) -> PyResult<String> {
    match mode {
        "chain_pick_hint" => join(
            api,
            &[
                "⛓ ↑/↓/wheel-hover",
                "enter-chain after highlighted",
                "esc-cancel",
            ],
        ),
        "text_edit_hint" => join(
            api,
            &[
                "📝 editing",
                "Shift+Enter newline",
                "↑/↓/←/→ move",
                "Ctrl+H/M/L priority",
                "LCtrl+1-0 / RCtrl+11-20",
                "Ctrl+Super+1-0 model",
                "Alt+1-0 tag",
                "Alt+K/L model",
                "Alt+I/O provider",
                "Alt+,/. effort",
                "Enter/Esc save & stop",
            ],
        ),
        "time_edit_hint" => join(
            api,
            &[
                "⏰ ←/→ time field",
                "↑/↓ edit time",
                "del-clear",
                "F4-keys",
                "t/enter-done",
            ],
        ),
        "notify_before_edit_hint" => join(
            api,
            &[
                "⏰ ←/→ H:M:S field",
                &format!(
                    "↑/↓ edit field ({} min steps)",
                    api.getattr("NOTIFY_BEFORE_MINUTE_STEP")?
                ),
                "del-clear",
                "F4-keys",
                "t/enter-done",
            ],
        ),
        _ => join(
            api,
            &[
                "⏰ ←/→ H:M:S field",
                "↑/↓ edit field",
                "del/ctrl+y-clear",
                "F4-keys",
                "y/enter-done",
            ],
        ),
    }
}

/// Display event times and repeat controls.
/// Parameters: api - rendering callbacks; c - notes controller.
/// Returns: event hint.
#[pyfunction]
pub(super) fn notes_event_edit_hint(api: &Obj, c: &Obj) -> PyResult<String> {
    let start = c.getattr("_event_value")?;
    let end = c.getattr("_event_end_value")?;
    let start = if start.is_truthy()? {
        start.call_method1("strftime", ("%H:%M",))?.to_string()
    } else {
        "--:--".into()
    };
    let end = if end.is_none() {
        "none".into()
    } else {
        end.call_method1("strftime", ("%H:%M",))?.to_string()
    };
    let editing = if c.getattr("_event_editing_end")?.is_truthy()? {
        "editing END"
    } else {
        "editing START"
    };
    let entry = c.call_method1("_entry_at_unified_index", (c.getattr("cursor")?,))?;
    let rule = if entry.is_none() {
        entry
    } else {
        entry.getattr("recurrence")?
    };
    let repeat = api.call_method1("recurrence_label", (rule,))?;
    let repeat = if repeat.is_truthy()? {
        format!("🔁 {repeat}")
    } else {
        "🔁 once".into()
    };
    join(
        api,
        &[
            &format!("📅 start {start} → end {end}"),
            editing,
            &repeat,
            "←/→ field",
            "↑/↓ adjust",
            "e-start/end",
            "1-7 weekdays",
            "m-monthly",
            "y-yearly",
            "0-no repeat",
            "del-clear",
            "F4-keys",
            "enter-done",
        ],
    )
}

/// Add active filter and selection counts.
/// Parameters: c - controller; base - header prefix; todo - omit project labels for Todo.
/// Returns: completed header.
fn details(c: &Obj, mut base: String, todo: bool) -> PyResult<String> {
    let label = if todo {
        let kwargs = PyDict::new(c.py());
        kwargs.set_item("include_projects", false)?;
        c.call_method("_active_filter_label", (), Some(&kwargs))?
    } else {
        c.call_method0("_active_filter_label")?
    };
    if label.is_truthy()? {
        base.push_str(&format!(" · 🔎 {label}"));
    }
    let marked = c.getattr("_marked_ids")?.len()?;
    if marked > 0 {
        base.push_str(&format!(" · ☑ {marked}"));
    }
    Ok(base)
}

/// Show the selected offset and any active Todo sort modes.
/// Parameters: c - controller; cursor - block offset; total - block size; mode - block identifier.
/// Returns: header.
#[pyfunction]
pub(super) fn notes_block_header(c: &Obj, cursor: i64, total: i64, mode: &str) -> PyResult<String> {
    let label = match mode {
        "in_progress_header" => "⚡ In Progress",
        "scheduled_header" => "⏳ Scheduled",
        "blocked_header" => "⛔ Blocked",
        _ => "📋 Todo",
    };
    let todo = mode == "todo_header";
    let position = if todo {
        cursor + 1
    } else {
        (cursor + 1).max(0)
    };
    let mut base = if total == 0 {
        format!("{label} — empty")
    } else {
        format!("{label} {position}/{total}")
    };
    if todo {
        if c.getattr("_last_edited_sort")?.is_truthy()? {
            base.push_str(" · 🕒 last edited");
        }
        if c.getattr("_chronotype_sort")?.is_truthy()? {
            base.push_str(&format!(
                " · 🌓 {} first",
                c.call_method0("_current_sort_band")?
            ));
        }
        details(c, base, true)
    } else {
        Ok(base)
    }
}

/// Name the empty list action.
/// Parameters: c - controller; history - viewing past notes.
/// Returns: placeholder.
#[pyfunction]
pub(super) fn notes_empty_text(c: &Obj, history: bool) -> PyResult<&'static str> {
    let kind = c.getattr("list_kind")?;
    Ok(if kind.eq("daily")? {
        "★ no daily tasks — flag one with Ctrl+Shift+D while composing (d/←/esc back)"
    } else if !history {
        "📋 no todo tasks yet — press ← to write one"
    } else if kind.eq("done")? {
        "✔ no done notes yet — paste a note to mark it done (home/← back)"
    } else {
        "🗂 no archived notes yet — paste or delete a note (PgDn/← back)"
    })
}

/// Display list position and active filters.
/// Parameters: c - controller; total - row count; history - viewing past notes.
/// Returns: header.
#[pyfunction]
pub(super) fn notes_header(c: &Obj, total: i64, history: bool) -> PyResult<String> {
    let kind = c.getattr("list_kind")?;
    let position = c.getattr("cursor")?.extract::<i64>()? + 1;
    if kind.eq("daily")? {
        Ok(format!("★ daily {position}/{total}"))
    } else if history {
        let label = if kind.eq("done")? {
            "✔ done"
        } else {
            "🗂 archive"
        };
        Ok(format!("{label} {position}/{total}"))
    } else {
        details(
            c,
            format!("📝 notes {position}/{total} · I features · Ctrl+I history · Shift+I images"),
            false,
        )
    }
}

/// Build the trailing browse controls.
/// Parameters: api - rendering callbacks; c - controller; history - viewing past notes.
/// Returns: toolbar hint.
#[pyfunction]
pub(super) fn notes_hint(api: &Obj, c: &Obj, history: bool) -> PyResult<String> {
    let expand =
        if c.getattr("expanded")?.is_truthy()? || c.getattr("multiline_expanded")?.is_truthy()? {
            "x-collapse"
        } else {
            "x-expand"
        };
    let help = api.getattr("HELP_HINT")?.extract::<String>()?;
    let mut parts = vec!["↑↓-move"];
    if history {
        let archive = c.getattr("list_kind")?.eq("history")?;
        parts.extend([
            "→paste",
            if archive {
                "del-delete(confirm)"
            } else {
                "del-drop"
            },
            expand,
        ]);
        if archive {
            parts.push("PgDn-back");
        }
        parts.extend(["home/←-back", "esc-back"]);
    } else {
        parts.push(if c.getattr("_marked_ids")?.is_truthy()? {
            "enter-send all/esc-unselect"
        } else {
            "space/shift+↑↓-select"
        });
        parts.push(if c.getattr("_draft_pending")?.is_truthy()? {
            "←draft"
        } else {
            "←new"
        });
        parts.push(if c.call_method0("_any_filter_active")?.is_truthy()? {
            "s-clear filter"
        } else {
            "s-filter"
        });
        parts.extend([
            expand,
            if c.getattr("done_store")?.is_none() {
                "home-archive"
            } else {
                "home-done"
            },
            "esc-close",
        ]);
    }
    parts.push(&help);
    join(api, &parts)
}
