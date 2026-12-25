//! Provider icons for terminals that run a coding agent.
//!
//! The desktop picks a window's icon by matching its class with an installed
//! desktop entry, so every provider gets its own class, icon and hidden entry.
//! `src/agent_window_icons.py` writes the same files for the notes overlay;
//! both read the brands from `src/agent_brands.json`.

use super::{note, words};
use crate::trace;
use serde::Deserialize;
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::{fs, io};

const BRANDS: &str = include_str!("../../../src/agent_brands.json");
const ATTACH_COMMANDS: [&str; 4] = ["attach", "n", "open", "resume"];

/// Identity of one agent provider.
#[derive(Deserialize)]
struct Brand {
    name: String,
    color: String,
    artwork: String,
    binaries: Vec<String>,
    kinds: Vec<String>,
}

type Brands = BTreeMap<String, Brand>;

/// Install the icon of the agent a command starts.
///
/// Parameters: command - shell command of the new terminal.
/// Returns: the window class to use, or None for other commands and failures.
pub fn install_for(command: &str) -> Option<String> {
    trace!("install_for: command={command:?}");
    let brands: Brands = serde_json::from_str(BRANDS)
        .inspect_err(|error| note!("invalid agent brands: {error}"))
        .ok()?;
    let key = agent_key(&brands, command)?;
    let class = install(&key, &brands[&key])
        .inspect_err(|error| note!("keeping the kitty icon for {key}: {error}"))
        .ok()?;
    trace!("install_for: class={class}");
    Some(class)
}

/// Find the provider a command starts.
///
/// Parameters: brands - known providers; command - shell command.
/// Returns: the launcher key such as `cca`, or None for other commands.
fn agent_key(brands: &Brands, command: &str) -> Option<String> {
    trace!("agent_key: command={command:?}");
    let words = words::split(command)
        .unwrap_or_else(|| command.split_whitespace().map(String::from).collect());
    let head = words::base_name(words.first()?);
    let key = if matches!(head, "acc" | "agent-command-center") {
        let plain: Vec<_> = words[1..]
            .iter()
            .filter(|word| !word.starts_with('-'))
            .collect();
        match plain.as_slice() {
            [.., verb, session] if ATTACH_COMMANDS.contains(&verb.as_str()) => {
                session_key(brands, session)
            }
            _ => None,
        }
    } else {
        executable_key(brands, head)
    };
    trace!("agent_key: key={key:?}");
    key
}

/// Match an executable with a provider.
///
/// Parameters: brands - known providers; name - launcher or agent executable.
/// Returns: the launcher key, or None when it is not an agent.
fn executable_key(brands: &Brands, name: &str) -> Option<String> {
    let key = brands
        .iter()
        .find(|(key, brand)| *key == name || brand.binaries.iter().any(|binary| binary == name))
        .map(|(key, _)| key.clone());
    trace!("executable_key: name={name}, key={key:?}");
    key
}

/// Read the provider of a stored Agent Command Center session.
///
/// Parameters: brands - known providers; session - session ID.
/// Returns: the launcher key, or None for an unknown session or provider.
fn session_key(brands: &Brands, session: &str) -> Option<String> {
    trace!("session_key: session={session}");
    let state = std::env::var_os("ACC_TRACKER_STATE_DIR")
        .filter(|path| !path.is_empty())
        .map(PathBuf::from)
        .or_else(|| Some(std::env::home_dir()?.join(".local/state/codex-agent-tracker")))?;
    let registry = fs::read(state.join("sessions/registry.json")).ok()?;
    let registry: serde_json::Value = serde_json::from_slice(&registry).ok()?;
    let record = registry.get("sessions")?.get(session.trim())?;
    let kind = record["kind"]
        .as_str()
        .unwrap_or_default()
        .trim()
        .to_lowercase();
    let key = brands
        .iter()
        .find(|(_, brand)| brand.kinds.contains(&kind))
        .map(|(key, _)| key.clone())
        .or_else(|| {
            let program = record["launch_command"][0].as_str()?;
            executable_key(brands, words::base_name(program))
        });
    trace!("session_key: key={key:?}");
    key
}

/// Write the icon and hidden desktop entry of a provider.
///
/// Parameters: key - launcher key; brand - its identity.
/// Returns: the window class, or the failed write.
fn install(key: &str, brand: &Brand) -> io::Result<String> {
    trace!("install: key={key}");
    let class = format!("kitty-agent-{key}");
    let data = std::env::var_os("XDG_DATA_HOME")
        .filter(|path| !path.is_empty())
        .map(PathBuf::from)
        .or_else(|| Some(std::env::home_dir()?.join(".local/share")))
        .ok_or_else(|| io::Error::other("no home folder"))?;
    let icon = data.join(format!("phrase-automation/agent-icons/{key}.svg"));
    write_if_changed(&icon, &icon_svg(brand)?)?;
    let entry = format!(
        "[Desktop Entry]\nType=Application\nName={name} ({key})\n\
         Comment=Agent terminal launched by phrase automation ({key})\n\
         Exec=kitty\nTerminal=false\nNoDisplay=true\nIcon={icon}\nStartupWMClass={class}\n",
        name = brand.name,
        icon = icon.display(),
    );
    let path = data.join(format!(
        "applications/phrase-automation-agent-{key}.desktop"
    ));
    write_if_changed(&path, &entry)?;
    trace!("install: class={class}");
    Ok(class)
}

/// Draw the provider's mark on a dark rounded plate.
///
/// Parameters: brand - provider identity.
/// Returns: the SVG document, or an error for missing or malformed artwork.
fn icon_svg(brand: &Brand) -> io::Result<String> {
    trace!("icon_svg: name={}", brand.name);
    let artwork = artwork(&brand.artwork)
        .and_then(svg_content)
        .ok_or_else(|| io::Error::other(format!("no usable artwork {}", brand.artwork)))?;
    let mark = artwork.replace("currentColor", &format!("#{}", brand.color));
    let svg = format!(
        "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 64 64\" \
         width=\"64\" height=\"64\" role=\"img\">\n  \
         <title>{} agent terminal</title>\n  \
         <rect x=\"2\" y=\"2\" width=\"60\" height=\"60\" rx=\"14\" fill=\"#1b1d22\"/>\n  \
         <g transform=\"translate(9.6 9.6) scale(0.7)\">{}</g>\n</svg>\n",
        brand.name,
        mark.trim(),
    );
    trace!("icon_svg: length={}", svg.len());
    Ok(svg)
}

/// Look up embedded artwork.
///
/// Parameters: name - file name in `src/overlay/assets`.
/// Returns: the SVG text, or None for an unknown name.
fn artwork(name: &str) -> Option<&'static str> {
    trace!("artwork: name={name}");
    /// Match a name with the embedded files.
    macro_rules! embedded {
        ($($file:literal),*) => {
            match name {
                $($file => Some(include_str!(concat!("../../../src/overlay/assets/", $file))),)*
                _ => None,
            }
        };
    }
    let text = embedded!(
        "openai-knot.svg",
        "nvidia-eye.svg",
        "anthropic-burst.svg",
        "grok-x.svg",
        "cline-brackets.svg",
        "openrouter-compass.svg",
        "qwen-facet.svg"
    );
    trace!("artwork: found={}", text.is_some());
    text
}

/// Take the drawing out of an SVG document.
///
/// Parameters: svg - document text.
/// Returns: its content without title and description, or None if malformed.
fn svg_content(svg: &str) -> Option<String> {
    trace!("svg_content: length={}", svg.len());
    let body = &svg[svg.find("<svg")?..];
    let mut content = body[body.find('>')? + 1..body.rfind("</svg>")?].to_owned();
    for tag in ["title", "desc"] {
        let close = format!("</{tag}>");
        if let Some(start) = content.find(&format!("<{tag}")) {
            let end = start + content[start..].find(&close)? + close.len();
            content.replace_range(start..end, "");
        }
    }
    trace!("svg_content: result_length={}", content.len());
    Some(content)
}

/// Write a file only when its content differs.
///
/// Parameters: path - destination; content - complete new text.
/// Returns: unit, or the failed operation's error.
fn write_if_changed(path: &Path, content: &str) -> io::Result<()> {
    trace!("write_if_changed: path={}", path.display());
    if fs::read(path).is_ok_and(|current| current == content.as_bytes()) {
        trace!("write_if_changed: unchanged");
        return Ok(());
    }
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    fs::write(path, content)?;
    trace!("write_if_changed: written");
    Ok(())
}
