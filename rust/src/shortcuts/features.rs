//! Optional features the user chose at install time.

use crate::trace;
use std::path::{Path, PathBuf};

/// Every optional feature. Component ids in `installer/components.sh` are the same.
const KNOWN: [&str; 8] = [
    "sequence_overlay",
    "sound_effects",
    "kitty_overlays",
    "notes_overlay",
    "deadline_notifications",
    "name_transformer",
    "api_commands",
    "devbuild",
];

/// Read the enabled features.
///
/// Parameters: path - file with one id per line, or nothing for the installed one.
/// Returns: the ids; all known ones when no readable file exists, so a plain checkout has everything.
pub fn load(path: Option<PathBuf>) -> Vec<String> {
    trace!("features::load: path={path:?}");
    let path = path
        .or_else(|| std::env::var_os("KBW_COMPONENTS_FILE").filter(|value| !value.is_empty()).map(PathBuf::from))
        .or_else(|| Some(Path::new(&std::env::var_os("HOME")?).join(".config/phrase-automation/enabled_features")));
    let result = match path.and_then(|path| std::fs::read_to_string(path).ok()) {
        Some(text) => text.lines().map(str::trim).filter(|line| !line.is_empty()).map(str::to_owned).collect(),
        None => KNOWN.map(str::to_owned).to_vec(),
    };
    trace!("features::load: result={result:?}");
    result
}

/// Report whether shortcuts with an action are available.
///
/// Parameters: action - action name; enabled - enabled features.
/// Returns: false only when the feature owning the action is off.
pub fn allows(action: &str, enabled: &[String]) -> bool {
    trace!("features::allows: action={action} enabled={}", enabled.len());
    let owner = match action {
        "command_overlay" => "kitty_overlays",
        "transform_clipboard_name" => "name_transformer",
        "api_command" => "api_commands",
        "devbuild_status" => "devbuild",
        _ => return true,
    };
    let result = enabled.iter().any(|feature| feature == owner);
    trace!("features::allows: result={result}");
    result
}
