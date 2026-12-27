//! Tag labels and color editor.
use super::{projects::marker, *};

/// Join existing user tag labels followed by system labels.
/// Parameters: c - controller; entry - note metadata.
/// Returns: encoded tags.
#[pyfunction]
pub fn render_tag_markers_for_entry(c: &Obj, entry: &Obj) -> PyResult<String> {
    trace!("c=<private> entry=<private>");
    let ids = pyo3::types::PySet::empty(c.py())?;
    for tag in c.getattr("_tags")?.try_iter()? {
        ids.add(tag?.getattr("id")?)?;
    }
    let mut text = String::new();
    for item in entry.getattr("tags")?.try_iter()? {
        let key = item?;
        if ids.contains(&key)? {
            text.push_str(&c.call_method1("_tag_marker_for_id", (key,))?.to_string());
        }
    }
    for item in entry.getattr("system_tags")?.try_iter()? {
        text.push_str(&c.call_method1("_system_tag_marker", (item?,))?.to_string());
    }
    trace!("result=<private>");
    Ok(text)
}

/// Show the current draft or selected note and its tag page.
/// Parameters: c - controller; f - display facade.
/// Returns: paged tag selection.
#[pyfunction]
pub fn render_tag_menu(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display>");
    let (target, current) = if c.getattr("_tag_return")?.eq("compose")? {
        (
            display_or(&c.getattr("_editor")?.getattr("buffer")?, "(empty note)")?,
            c.getattr("_compose_tags")?,
        )
    } else {
        let notes = c.getattr("notes")?;
        let target = if notes.is_truthy()? {
            let i = c
                .getattr("cursor")?
                .extract::<isize>()?
                .min(notes.len()? as isize - 1);
            notes.get_item(i)?.to_string()
        } else {
            "(no note)".into()
        };
        (target, c.call_method0("_selected_entry_tags")?)
    };
    let mut text = format!("🏷 tag — {target}");
    let tags = c.getattr("_tags")?;
    let count = tags.len()?;
    if count == 0 {
        text.push_str("\n   no tags yet — press a to add one");
    }
    let pages = f.call_method1("_slot_page_count", (count,))?;
    let page = f
        .call_method1("_clamp_slot_page", (c.getattr("_tag_page")?, count))?
        .extract::<usize>()?;
    c.setattr("_tag_page", page)?;
    let size = f.getattr("_SLOT_PAGE_SIZE")?.extract::<usize>()?;
    let start = page * size;
    for i in start..count.min(start + size) {
        let entry = tags.get_item(i)?;
        let focus = marker(c.getattr("_tag_cursor")?.eq(i)?);
        let tagged = if current.contains(entry.getattr("id")?)? {
            " ✓"
        } else {
            ""
        };
        let digit = f.call_method1("slot_display_number", (i - start,))?;
        let color = f.call_method1("_color_hex", (entry.getattr("color")?,))?;
        text.push_str(&format!(
            "\n{}{color}{focus}{digit} {}{tagged}{}",
            f.getattr("TAG_ROW_MARKER")?,
            entry.getattr("name")?,
            f.getattr("TAG_NAME_TERMINATOR")?
        ));
    }
    let mut hints = vec![
        "↑↓-move",
        "alt+↑↓-reorder",
        "a-add",
        "e-edit",
        "→/enter-toggle",
        "1-9,0-toggle slot",
        "del-delete tag",
        "←/esc-back",
    ];
    if pages.gt(1)? {
        text.push_str(&format!(
            "\n{}",
            c.call_method1("_slot_page_indicator", (page, pages, "alt+←/→"))?
        ));
        hints.insert(2, "alt+←/→-page");
    }
    let hint = f.call_method1(
        "_join_hint_segments",
        pyo3::types::PyTuple::new(f.py(), hints)?,
    )?;
    text.push_str(&format!("\n{hint}"));
    trace!("result=<private>");
    Ok(text)
}

/// Render the editor caret only in the active field.
/// Parameters: editor - line editor; selected - field focus.
/// Returns: text for display.
pub(super) fn field(editor: &Obj, selected: bool) -> PyResult<String> {
    trace!("editor=<private> selected={selected}");
    let value = if selected {
        editor.call_method0("render")?
    } else {
        editor.getattr("buffer")?
    };
    let text = value.to_string();
    trace!("result=<private>");
    Ok(text)
}

/// Format a color channel using brackets for focus.
/// Parameters: channel - color component; selected - field focus.
/// Returns: decimal channel label.
pub(super) fn component(channel: &Obj, selected: bool) -> String {
    trace!("channel={channel} selected={selected}");
    let text = if selected {
        format!("[{channel}]")
    } else {
        channel.to_string()
    };
    trace!("result={text}");
    text
}

/// Show common key bindings for project and tag colors.
/// Parameters: f - display facade.
/// Returns: controls footer.
pub(super) fn color_hint(f: &Obj) -> PyResult<String> {
    trace!("f=<display>");
    let hint = f
        .call_method1(
            "_join_hint_segments",
            (
                "↑↓-field",
                "type-name",
                "←→-adjust color",
                "digits-set 0-255",
                "r-randomize color",
                "enter-save",
                "esc-save",
            ),
        )?
        .to_string();
    trace!("result={hint}");
    Ok(hint)
}

/// Preview the tag name and active color fields.
/// Parameters: c - controller; f - display facade.
/// Returns: tag configuration.
#[pyfunction]
pub fn render_tag_config(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display>");
    let mut text = if c.getattr("_tag_config_id")?.is_none() {
        "🏷 new tag"
    } else {
        "🏷 edit tag"
    }
    .to_owned();
    let color = c.getattr("_tag_color")?;
    for (i, label) in f.getattr("_PROJECT_CONFIG_FIELDS")?.try_iter()?.enumerate() {
        let selected = c.getattr("_tag_field")?.eq(i)?;
        let focus = marker(selected);
        if i == 0 {
            text.push_str(&format!(
                "\n{focus}name: {}",
                field(&c.getattr("_tag_name_editor")?, selected)?
            ));
        } else {
            text.push_str(&format!(
                "\n{focus}{}: {}",
                label?,
                component(&color.get_item(i - 1)?, selected)
            ));
        }
    }
    let rgb = (color.get_item(0)?, color.get_item(1)?, color.get_item(2)?);
    let hex = f.call_method1("_color_hex", (rgb,))?;
    text.push_str(&format!(
        "\n{}{hex}← preview{}\n{}",
        f.getattr("TAG_ROW_MARKER")?,
        f.getattr("TAG_NAME_TERMINATOR")?,
        color_hint(f)?
    ));
    trace!("result=<private>");
    Ok(text)
}
