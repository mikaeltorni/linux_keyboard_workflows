//! Color and corner of the deadline notification overlay.

use super::{color_editor, Failure};
use crate::trace;
use serde_json::{json, Map, Value};
use std::fs;
use std::io::IsTerminal;
use std::path::{Path, PathBuf};

pub const CORNERS: [&str; 4] = ["top-left", "top-right", "bottom-right", "bottom-left"];
pub const DEFAULT_RGB: [u8; 3] = [220, 70, 50];
pub const DEFAULT_CORNER: &str = "top-right";

/// Parsed command line.
#[derive(Debug, Default)]
struct Options {
    config: PathBuf,
    rgb: Option<[u8; 3]>,
    corner: Option<String>,
    non_interactive: bool,
    status: bool,
}

/// Show the settings, or change and save them.
///
/// Parameters: arguments - options after the command name.
/// Returns: unit, or why nothing was saved.
pub fn run(arguments: &[String]) -> Result<(), Failure> {
    trace!("deadline::run: arguments={arguments:?}");
    let options = parse(arguments).map_err(Failure::Usage)?;
    let mut config = load(&options.config);
    if options.status {
        println!("{}", describe(&config));
        trace!("deadline::run: result=()");
        return Ok(());
    }
    let overridden = options.rgb.is_some() || options.corner.is_some();
    if let Some(rgb) = options.rgb {
        config.insert("rgb".into(), json!(rgb));
    }
    if let Some(corner) = options.corner {
        config.insert("corner".into(), json!(corner));
    }
    if !options.non_interactive && !overridden && std::io::stdin().is_terminal() {
        let (rgb, corner) = color_editor::edit(stored_rgb(&config), stored_corner(&config))?;
        config.insert("rgb".into(), json!(rgb));
        config.insert("corner".into(), json!(corner));
    }
    save(&options.config, &config).map_err(|error| {
        Failure::Operation(format!(
            "could not save {}: {error}",
            options.config.display()
        ))
    })?;
    trace!("deadline::run: result=()");
    Ok(())
}

/// Read the command options.
///
/// Parameters: arguments - `--name value`, `--name=value` or flags.
/// Returns: the options, or an explanation of the invalid argument.
fn parse(arguments: &[String]) -> Result<Options, String> {
    trace!("deadline::parse: arguments={arguments:?}");
    let mut options = Options::default();
    let mut config = None;
    let mut remaining = arguments.iter();
    while let Some(argument) = remaining.next() {
        let (name, inline) = match argument.split_once('=') {
            Some((name, value)) => (name, Some(value.to_owned())),
            None => (argument.as_str(), None),
        };
        match (name, &inline) {
            ("--non-interactive", None) => options.non_interactive = true,
            ("--status", None) => options.status = true,
            ("--config" | "--rgb" | "--corner", _) => {
                let value = inline
                    .or_else(|| remaining.next().cloned())
                    .ok_or_else(|| format!("{name} needs a value"))?;
                match name {
                    "--config" => config = Some(PathBuf::from(value)),
                    "--rgb" => options.rgb = Some(parse_rgb(&value)?),
                    _ => options.corner = Some(require_corner(value)?),
                }
            }
            _ => return Err(format!("unknown argument {argument}")),
        }
    }
    options.config = config.ok_or("--config is required")?;
    trace!("deadline::parse: options={options:?}");
    Ok(options)
}

/// Convert `R,G,B` text to channels.
///
/// Parameters: text - three comma-separated values from 0 to 255.
/// Returns: the channels, or an explanation of the accepted form.
fn parse_rgb(text: &str) -> Result<[u8; 3], String> {
    trace!("parse_rgb: text={text}");
    let channels: Option<Vec<u8>> = text
        .split(',')
        .map(|part| part.trim().parse().ok())
        .collect();
    let rgb = channels
        .and_then(|channels| channels.try_into().ok())
        .ok_or("RGB must be three comma-separated values from 0 to 255")?;
    trace!("parse_rgb: rgb={rgb:?}");
    Ok(rgb)
}

/// Accept a known screen corner.
///
/// Parameters: corner - requested name.
/// Returns: the name, or an explanation listing the accepted names.
fn require_corner(corner: String) -> Result<String, String> {
    trace!("require_corner: corner={corner}");
    if !CORNERS.contains(&corner.as_str()) {
        return Err(format!("--corner must be one of {}", CORNERS.join(", ")));
    }
    trace!("require_corner: corner={corner}");
    Ok(corner)
}

/// Read the saved settings over the defaults.
///
/// Parameters: path - JSON settings file.
/// Returns: known settings only; defaults for a missing or damaged file.
fn load(path: &Path) -> Map<String, Value> {
    trace!("deadline::load: path={}", path.display());
    let saved: Value = fs::read(path)
        .ok()
        .and_then(|bytes| serde_json::from_slice(&bytes).ok())
        .unwrap_or_default();
    let mut config = Map::new();
    for (name, default) in [
        ("rgb", json!(DEFAULT_RGB)),
        ("corner", json!(DEFAULT_CORNER)),
        ("poll_seconds", json!(15)),
    ] {
        config.insert(name.into(), saved.get(name).cloned().unwrap_or(default));
    }
    trace!("deadline::load: config={config:?}");
    config
}

/// Read a usable color from settings.
///
/// Parameters: config - loaded settings.
/// Returns: the saved color, or the default when it is not valid.
fn stored_rgb(config: &Map<String, Value>) -> [u8; 3] {
    trace!("stored_rgb: config={config:?}");
    let rgb = serde_json::from_value(config["rgb"].clone()).unwrap_or(DEFAULT_RGB);
    trace!("stored_rgb: rgb={rgb:?}");
    rgb
}

/// Read a usable corner from settings.
///
/// Parameters: config - loaded settings.
/// Returns: the saved corner, or the default when it is not known.
fn stored_corner(config: &Map<String, Value>) -> &'static str {
    trace!("stored_corner: config={config:?}");
    let corner = CORNERS
        .into_iter()
        .find(|corner| config["corner"] == *corner)
        .unwrap_or(DEFAULT_CORNER);
    trace!("stored_corner: corner={corner}");
    corner
}

/// Summarize settings for the installer menu.
///
/// Parameters: config - loaded settings.
/// Returns: text such as `RGB 220,70,50; top-right`.
fn describe(config: &Map<String, Value>) -> String {
    trace!("describe: config={config:?}");
    let [red, green, blue] = stored_rgb(config);
    let text = format!("RGB {red},{green},{blue}; {}", stored_corner(config));
    trace!("describe: text={text}");
    text
}

/// Replace the settings file in one step.
///
/// Parameters: path - settings file; config - complete settings.
/// Returns: unit, or the failed operation's error.
fn save(path: &Path, config: &Map<String, Value>) -> std::io::Result<()> {
    trace!("deadline::save: path={}, config={config:?}", path.display());
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let mut name = std::ffi::OsString::from(".");
    name.push(path.file_name().unwrap_or_default());
    name.push(format!(".{}.tmp", std::process::id()));
    let pending = path.with_file_name(name);
    fs::write(&pending, serde_json::to_string_pretty(config)? + "\n")?;
    fs::rename(&pending, path)?;
    trace!("deadline::save: result=()");
    Ok(())
}
