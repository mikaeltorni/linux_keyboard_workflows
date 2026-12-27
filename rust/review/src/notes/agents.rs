//! Agent selection, preset and catalog screens.
use super::{projects::marker, *};

/// Show available harnesses or their model preferences.
/// Parameters: c - notes controller; f - display facade.
/// Returns: catalog screen.
#[pyfunction]
pub fn render_model_catalog(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display>");
    let mut lines = Vec::new();
    if c.getattr("_model_catalog_stage")?.eq("harness")? {
        lines.push("🧩 model catalog — choose harness".into());
        for (i, row) in c
            .call_method0("_model_catalog_harness_rows")?
            .try_iter()?
            .enumerate()
        {
            let row = row?;
            let cli = row.get_item(1)?;
            let enabled = c.call_method1("_enabled_catalog_options", (&cli,))?.len()?;
            let total = c.call_method1("_catalog_options_for", (cli,))?.len()?;
            let focus = marker(c.getattr("_model_catalog_harness_cursor")?.eq(i)?);
            lines.push(format!(
                "{focus}{} {} [{enabled}/{total}]",
                f.call_method1("slot_display_number", (i,))?,
                row.get_item(0)?
            ));
        }
        lines.push("↑↓-move  →/enter-models  esc-back".into());
    } else {
        let cli = display_or(&c.getattr("_model_catalog_harness")?, "")?;
        let mut label = cli.clone();
        for pair in f.getattr("_AGENT_CLIS")?.try_iter()? {
            let pair = pair?;
            if pair.get_item(1)?.eq(&cli)? {
                label = pair.get_item(0)?.to_string();
                break;
            }
        }
        let rows = c.call_method0("_model_catalog_model_rows")?;
        lines.push(format!("🧩 {label} — enable models"));
        if !rows.is_truthy()? {
            lines.push("   no models discovered".into());
        }
        for (i, row) in rows.try_iter()?.enumerate() {
            let row = row?;
            let enabled = c
                .getattr("model_catalog_preferences")?
                .call_method1("is_enabled", (&cli, row.getattr("model_id")?))?
                .is_truthy()?;
            let checked = if enabled { "☑" } else { "☐" };
            let focus = marker(c.getattr("_model_catalog_model_cursor")?.eq(i)?);
            let mut efforts = Vec::new();
            for pair in row.getattr("efforts")?.try_iter()? {
                efforts.push(pair?.get_item(0)?.to_string());
            }
            let mut names = efforts.join(",");
            if names.is_empty() {
                names = "no reasoning control".into();
            }
            lines.push(format!(
                "{focus}{} {checked} {}  [{names}]",
                f.call_method1("slot_display_number", (i,))?,
                row.getattr("label")?
            ));
        }
        lines.push("↑↓-move  space-toggle  a-all  n-none  r-refresh  ←/esc-harness".into());
    }
    let result = lines.join("\n");
    trace!("result=<private>");
    Ok(result)
}

/// Show configured presets in edit or apply mode.
/// Parameters: c - controller; f - display facade; picking - select a preset.
/// Returns: preset rows and hints.
#[pyfunction]
pub fn render_agent_presets(c: &Obj, f: &Obj, picking: bool) -> PyResult<String> {
    trace!("c=<private> f=<display> picking={picking}");
    let mut text = String::from(if picking {
        "🤖 apply agent preset"
    } else {
        "🤖 agent presets"
    });
    let presets = c.getattr("_agent_presets")?;
    if !presets.is_truthy()? {
        text.push_str("\n   no presets yet");
    }
    for (i, preset) in presets.try_iter()?.enumerate() {
        let preset = preset?;
        let focus = marker(c.getattr("_agent_preset_cursor")?.eq(i)?);
        let harness = preset.getattr("harness")?;
        let meta = c.call_method1(
            "_resolved_agent_metadata",
            (
                &harness,
                preset.getattr("model")?,
                preset.getattr("effort")?,
            ),
        )?;
        let mut parts = Vec::new();
        for part in [&harness, &meta.get_item(0)?, &meta.get_item(1)?] {
            if part.is_truthy()? {
                parts.push(part.to_string());
            }
        }
        let brand = f
            .getattr("AGENT_BRANDS")?
            .call_method1("get", (harness, f.getattr("DEFAULT_AGENT_BRAND")?))?;
        let color = format!("{}{}", f.getattr("AGENT_BADGE_MARKER")?, brand.get_item(1)?);
        let end = f.getattr("TAG_NAME_TERMINATOR")?;
        text.push_str(&format!(
            "\n{focus}{color}{}{end} {color}{} {}{end}",
            brand.get_item(0)?,
            f.call_method1("slot_display_number", (i,))?,
            parts.join(" · ")
        ));
    }
    text.push_str(if picking {
        "\n↑↓-move · →/enter-apply · 1-9,0-pick · esc-back"
    } else {
        "\n↑↓-move · alt+↑↓-reorder · a-add · e-edit · del-remove · esc-back"
    });
    trace!("result=<private>");
    Ok(text)
}

/// Describe the current launch target and configuration stage.
/// Parameters: c - controller; stage - active option kind; handoff - transferring a chat.
/// Returns: title including the current note.
fn title(c: &Obj, stage: &str, handoff: bool) -> PyResult<String> {
    trace!("c=<private> stage={stage} handoff={handoff}");
    let launch = c.getattr("_agent_worktree_launch")?;
    let config = !c.getattr("_agent_config_store")?.is_none();
    let preset = c.getattr("_agent_preset_mode")?.is_truthy()?;
    let prefix = if launch.is_truthy()? {
        "new worktree instance"
    } else if config {
        "configure note"
    } else if preset {
        "edit agent preset"
    } else if handoff {
        "handoff chat"
    } else {
        "send note"
    };
    let prompt = match stage {
        "project" => "pick project".into(),
        "cli" => "pick CLI".into(),
        "model" => format!("{} model", c.getattr("_agent_cli")?),
        "effort" => format!("{} reasoning effort", c.getattr("_agent_cli")?),
        _ => return Err(pyo3::exceptions::PyKeyError::new_err(stage.to_owned())),
    };
    let note = if launch.is_truthy()? {
        launch.to_string()
    } else if preset {
        "reusable configuration".into()
    } else if config {
        display_or(&c.getattr("_agent_config_note")?, "")?
    } else {
        c.getattr("_agent_note")?.to_string()
    };
    let text = format!("🤖 {prefix} — {prompt} — {note}");
    trace!("result=<private>");
    Ok(text)
}

/// Paint the launch chooser with optional project metadata.
/// Parameters: c - controller; f - display facade.
/// Returns: screen with launch options.
#[pyfunction]
pub fn render_agent_menu(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display>");
    let handoff = !c.getattr("_handoff_session_id")?.is_none();
    let stage = c.getattr("_agent_stage")?.extract::<String>()?;
    let mut text = title(c, &stage, handoff)?;
    if handoff {
        text.push_str(&format!(
            "\nextra instructions: {}",
            c.getattr("_handoff_editor")?.call_method0("render")?
        ));
    }
    for (i, pair) in c.call_method0("_agent_options")?.try_iter()?.enumerate() {
        let pair = pair?;
        let focus = marker(c.getattr("_agent_cursor")?.eq(i)?);
        let digit = f.call_method1("slot_display_number", (i,))?;
        let mut color = String::new();
        let mut repo = "";
        if stage == "project" {
            repo = " (no repo)";
            for entry in c.getattr("_agent_projects")?.try_iter()? {
                let entry = entry?;
                if entry.getattr("id")?.eq(pair.get_item(1)?)? {
                    let rgb = f.call_method1("_color_hex", (entry.getattr("color")?,))?;
                    color = f
                        .call_method1("project_row_prefix", (rgb, entry.getattr("label")?))?
                        .to_string();
                    if entry.getattr("path")?.is_truthy()? {
                        repo = "";
                    }
                    break;
                }
            }
        }
        text.push_str(&format!(
            "\n{color}{focus}{digit} {}{repo}",
            pair.get_item(0)?
        ));
    }
    let mut hints = if handoff {
        vec![
            "↑↓-move",
            "type-extra",
            "←→-edit",
            "enter-select",
            "esc-back",
        ]
    } else {
        vec!["↑↓-move", "→/enter-select", "1-9,0-pick", "←/esc-back"]
    };
    if stage == "project" {
        hints.splice(1..1, ["r-tag repo", "saved-to-note"]);
    }
    text.push_str(&format!(
        "\n{}",
        f.call_method1(
            "_join_hint_segments",
            pyo3::types::PyTuple::new(f.py(), hints)?
        )?
    ));
    trace!("result=<private>");
    Ok(text)
}
