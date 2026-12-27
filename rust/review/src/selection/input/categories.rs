use super::*;

/// Change one draft filter, distinguishing toggle from explicit selection.
/// Parameters: c - controller; category - active filter; row - selected row; ensure - keep selected item enabled.
/// Returns: None.
fn choose(c: &Obj, category: &Obj, row: &Obj, ensure: bool) -> PyResult<()> {
    trace!("c=<notes> category=<filter> row=<private> ensure={ensure}");
    let kind = row.get_item(2)?;
    if ensure && kind.eq("clear")? {
        c.call_method(
            "_set_filter_for_category",
            (category, PySet::empty(c.py())?),
            Some(&[("draft", true)].into_py_dict(c.py())?),
        )?;
    } else {
        let fields = PyDict::new(c.py());
        if ensure {
            fields.set_item("ensure_present", true)?;
        }
        c.call_method(
            "_toggle_filter_row",
            (category, row.get_item(0)?, kind),
            Some(&fields),
        )?;
    }
    trace!("result=()");
    Ok(())
}

/// Navigate draft filters and apply quick assignments after the two special rows.
/// Parameters: c - controller; k - private press.
/// Returns: routing decision.
pub(super) fn filter<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let labels = k.api.getattr("_FILTER_CATEGORY_LABELS")?;
    let category = labels
        .get_item(c.getattr("_filter_category")?)?
        .get_item(0)?;
    let rows = c.call_method1("_filter_rows_for_category", (&category,))?;
    let count = rows.len()?;
    let result = if k.is("KEY_TAB")? {
        rotate(
            c,
            "_filter_category",
            if k.shift.is_truthy()? { -1 } else { 1 },
            labels.len()? as i64,
            false,
        )?;
        c.setattr("_filter_cursor", 0)?;
        paint(c, "filter")?;
        swallowed(c)?
    } else if let Some(step) = k.vertical {
        rotate(c, "_filter_cursor", step, count.max(1) as i64, false)?;
        paint(c, "filter")?;
        swallowed(c)?
    } else if k.is("KEY_SPACE")? || k.enter || k.horizontal == Some(1) {
        let apply = k.enter || k.horizontal == Some(1);
        let index = c.getattr("_filter_cursor")?.extract::<isize>()?;
        if index < count as isize {
            choose(c, &category, &rows.get_item(index)?, apply)?;
        }
        if apply {
            c.call_method0("_apply_filters")?
        } else {
            paint(c, "filter")?;
            swallowed(c)?
        }
    } else if k.is("KEY_DELETE")? {
        c.call_method0("_clear_all_filters")?
    } else if k.is("KEY_ESC")? {
        c.call_method0("_apply_filters")?
    } else if k.horizontal == Some(-1) || k.is("KEY_BACKSPACE")? {
        c.setattr("mode", "view")?;
        paint(c, "view")?;
        swallowed(c)?
    } else if let Some(slot) = digit(k)? {
        if slot + 2 < count
            && (category.eq("projects")? || category.eq("groups")? || category.eq("tags")?)
        {
            choose(c, &category, &rows.get_item(slot + 2)?, true)?;
            c.call_method0("_apply_filters")?
        } else {
            swallowed(c)?
        }
    } else {
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}

/// Reorder or navigate tags and keep the shortcut page aligned.
/// Parameters: c - controller; k - private press; rows - tag list; step - signed direction.
/// Returns: None.
fn move_tag(c: &Obj, k: &Key, rows: &Obj, step: i32) -> PyResult<()> {
    trace!("c=<notes> k=<private> rows=<private> step={step}");
    if k.alt {
        let id = rows.get_item(c.getattr("_tag_cursor")?)?.getattr("id")?;
        let updated = c.getattr("store")?.call_method1("move_tag", (&id, step))?;
        c.setattr("_tags", &updated)?;
        c.setattr(
            "_tag_cursor",
            find(&updated, &id)?.map_or(0, |(index, _)| index),
        )?;
    } else {
        rotate(c, "_tag_cursor", step, rows.len()? as i64, false)?;
    }
    c.setattr(
        "_tag_page",
        k.api
            .call_method1("_slot_page_for_index", (c.getattr("_tag_cursor")?,))?,
    )?;
    paint(c, "tag_menu")?;
    trace!("result=()");
    Ok(())
}

/// Resolve a tag digit against the currently displayed shortcut page.
/// Parameters: c - controller; k - private press; rows - tag list.
/// Returns: routing decision.
fn tag_slot<'py>(c: &Obj<'py>, k: &Key, rows: &Obj<'py>) -> Decision<'py> {
    trace!("c=<notes> k=<private> rows=<private>");
    let slot = k
        .api
        .getattr("_ALT_DIGIT_SLOTS")?
        .get_item(k.code)?
        .extract::<usize>()?;
    let index = page_start(c, k)? + slot;
    let result = if index < rows.len()? {
        c.call_method1("_toggle_tag", (rows.get_item(index)?.getattr("id")?,))?
    } else {
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}

/// Locate the first slot on a tag page.
/// Parameters: c - controller; k - keymap context.
/// Returns: zero-based slot.
fn page_start(c: &Obj, k: &Key) -> PyResult<usize> {
    trace!("c=<notes> k=<private>");
    let index = c.getattr("_tag_page")?.extract::<usize>()?
        * k.api.getattr("_SLOT_PAGE_SIZE")?.extract::<usize>()?;
    trace!("result={index}");
    Ok(index)
}

/// Route group and tag management, keeping Backspace non-destructive.
/// Parameters: c - controller; k - private press; tag - true for tag management.
/// Returns: routing decision.
pub(super) fn menu<'py>(c: &Obj<'py>, k: &Key, tag: bool) -> Decision<'py> {
    trace!("c=<notes> k=<private> tag={tag}");
    let (field, cursor, edit, select, delete, leave) = if tag {
        (
            "_tags",
            "_tag_cursor",
            "_enter_tag_config",
            "_toggle_tag",
            "_delete_selected_tag",
            "_leave_tag_menu",
        )
    } else {
        (
            "_groups",
            "_group_cursor",
            "_enter_group_config",
            "_enter_group_members",
            "_delete_selected_group",
            "_leave_group_menu",
        )
    };
    let rows = c.getattr(field)?;
    let count = rows.len()?;
    let pages = if tag && k.alt {
        k.api
            .call_method1("_slot_page_count", (count,))?
            .extract::<i64>()?
    } else {
        1
    };
    let result = if let Some(step) = k.horizontal.filter(|_| pages > 1) {
        rotate(c, "_tag_page", step, pages, true)?;
        c.setattr(cursor, page_start(c, k)?.min(count - 1))?;
        paint(c, "tag_menu")?;
        swallowed(c)?
    } else if let Some(step) = k.vertical.filter(|_| count > 0) {
        if tag {
            move_tag(c, k, &rows, step)?;
        } else {
            scroll(c, k, &rows, cursor, "group_menu")?;
        }
        swallowed(c)?
    } else if k.is("KEY_A")? {
        c.call_method1(edit, (c.py().None(),))?
    } else if tag && k.api.getattr("_ALT_DIGIT_SLOTS")?.contains(k.code)? {
        tag_slot(c, k, &rows)?
    } else if count > 0 && (k.is("KEY_E")? || k.enter || k.horizontal == Some(1)) {
        let id = rows.get_item(c.getattr(cursor)?)?.getattr("id")?;
        c.call_method1(if k.is("KEY_E")? { edit } else { select }, (id,))?
    } else if k.is("KEY_DELETE")? && (tag || count > 0) {
        c.call_method0(delete)?
    } else if k.cancel || k.horizontal == Some(-1) {
        c.call_method0(leave)?
    } else {
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}

/// Update group membership and refresh the group's stored projects.
/// Parameters: c - controller; k - private press.
/// Returns: routing decision.
pub(super) fn members<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let rows = c.getattr("_projects")?;
    if k.cancel || k.horizontal == Some(-1) {
        c.setattr("mode", "group")?;
        paint(c, "group_menu")?;
    } else if (k.enter || k.horizontal == Some(1) || k.is("KEY_SPACE")?)
        && rows.is_truthy()?
        && c.getattr("_group_members_id")?.is_truthy()?
    {
        let project = rows.get_item(c.getattr("_group_member_cursor")?)?;
        let store = c.getattr("store")?;
        store.call_method1(
            "toggle_group_project",
            (c.getattr("_group_members_id")?, project.getattr("id")?),
        )?;
        c.setattr("_groups", store.call_method0("read_groups")?)?;
        paint(c, "group_members")?;
    } else {
        scroll(c, k, &rows, "_group_member_cursor", "group_members")?;
    }
    let result = swallowed(c)?;
    trace!("result=<route>");
    Ok(result)
}

/// Change the selected color channel or generate a new RGB triple.
/// Parameters: c - controller; k - private press; index - channel offset; mode - tag or project.
/// Returns: None.
fn color(c: &Obj, k: &Key, index: usize, mode: &str) -> PyResult<()> {
    trace!("c=<notes> k=<private> index={index} mode={mode}");
    let attr = format!("_{mode}_color");
    if k.is("KEY_R")? {
        let random = k.api.getattr("random")?;
        let colors = PyList::empty(c.py());
        for _ in 0..3 {
            colors.append(random.call_method1("randint", (0, 255))?)?;
        }
        c.setattr(attr.as_str(), &colors)?;
        let hex = k.api.call_method1("_color_hex", (colors.to_tuple(),))?;
        event!(c,format!("notes_mode.py__randomize_{mode}_color"),"color"=>hex);
    } else {
        let channels = c.getattr(attr.as_str())?;

        let value = channels.get_item(index)?.extract::<i32>()?;
        if let Some(step) = k.horizontal {
            channels.set_item(index, (value + step).rem_euclid(256))?;
        } else if k.is("KEY_BACKSPACE")? {
            channels.set_item(index, value / 10)?;
        } else {
            let ch = c.call_method1("_resolve_char", (k.code, &k.shift, k.caps))?;
            if !ch.is_none() && ch.call_method0("isdigit")?.is_truthy()? {
                let digit = c
                    .py()
                    .import("builtins")?
                    .call_method1("int", (ch,))?
                    .extract::<i32>()?;
                let next = value * 10 + digit;
                channels.set_item(index, if next > 255 { digit } else { next })?;
            }
        }
    }
    paint(c, &format!("{mode}_config"))?;
    trace!("result=()");
    Ok(())
}

/// Edit names and colors and save changes on exit.
/// Parameters: c - controller; k - private press; mode - entity being edited.
/// Returns: routing decision.
pub(super) fn config<'py>(c: &Obj<'py>, k: &Key, mode: &str) -> Decision<'py> {
    trace!("c=<notes> k=<private> mode={mode}");
    let screen = format!("{mode}_menu");
    let config = format!("{mode}_config");
    let save = format!("_save_{mode}_config");
    let result = if k.enter {
        c.call_method0(save.as_str())?
    } else {
        if k.is("KEY_ESC")? {
            c.call_method0(save.as_str())?;
            if c.getattr("mode")?.eq(config.as_str())? {
                c.setattr("mode", mode)?;
                paint(c, &screen)?;
            }
        } else if mode == "group" {
            if k.horizontal == Some(-1) && !k.ctrl {
                c.setattr("mode", mode)?;
                paint(c, &screen)?;
            } else {
                text::type_key(c, k, &config)?;
            }
        } else {
            let field = format!("_{mode}_field");
            let (fields, offset) = if mode == "tag" {
                ("_PROJECT_CONFIG_FIELDS", 1)
            } else {
                ("_PROJECT_CONFIG_FIELDS_WITH_LABEL", 2)
            };
            if let Some(step) = k.vertical {
                rotate(c, &field, step, k.api.getattr(fields)?.len()? as i64, true)?;
                paint(c, &config)?;
            } else {
                let position = c.getattr(field.as_str())?.extract::<usize>()?;
                if position >= offset {
                    color(c, k, position - offset, mode)?;
                } else {
                    text::type_key(
                        c,
                        k,
                        if position == 1 {
                            "project_label"
                        } else {
                            &config
                        },
                    )?;
                }
            }
        }
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}
