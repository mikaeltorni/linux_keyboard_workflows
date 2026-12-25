//! `pa ls` and `pa sc`.

use super::load::Source;
use super::{listing, Binding};
use crate::notes::{paths, storage};
use crate::trace;
use std::path::{Path, PathBuf};

/// Requested command.
#[derive(Clone, Copy, Debug)]
pub enum Request {
    /// Print every shortcut.
    List,
    /// Print the shortcut of the current folder.
    Current,
}

impl Request {
    /// Recognize the command.
    ///
    /// Parameters: words - command name and options.
    /// Returns: the request, or nothing for another command or any option.
    pub fn parse(words: &[&str]) -> Option<Self> {
        trace!("shortcuts::Request::parse: words={words:?}");
        let result = match words {
            ["ls"] => Some(Self::List),
            ["sc"] => Some(Self::Current),
            _ => None,
        };
        trace!("shortcuts::Request::parse: result={result:?}");
        result
    }

    /// Run the command.
    ///
    /// Parameters: self - the request.
    /// Returns: the exit status, or why the shortcuts are unavailable.
    pub fn run(self) -> Result<u8, String> {
        trace!("shortcuts::Request::run: self={self:?}");
        let loaded = Source::installed(storage::built_from()).load()?;
        // Standard output holds only the answer, so scripts can use it directly.
        for message in &loaded.messages {
            eprintln!("{message}");
        }
        let code = match self {
            Self::List => {
                println!("{}", listing::format(&loaded.bindings));
                0
            }
            Self::Current => {
                let folder = std::env::current_dir().map_err(|error| format!("sc: could not resolve the current directory ({error})"))?;
                match nearest(&loaded.bindings, &folder) {
                    Some(sequence) => {
                        println!("{sequence}");
                        0
                    }
                    None => {
                        eprintln!("pa sc: no configured shortcut for {}", folder.display());
                        1
                    }
                }
            }
        };
        trace!("shortcuts::Request::run: result={code}");
        Ok(code)
    }
}

/// Find the shortcut of a folder or of its closest parent that has one.
///
/// Parameters: bindings - shortcuts; folder - physical path.
/// Returns: the keys; the first shortcut wins when several open the same folder.
pub fn nearest<'a>(bindings: &'a [Binding], folder: &Path) -> Option<&'a str> {
    trace!("shortcuts::nearest: bindings={} folder={}", bindings.len(), folder.display());
    let mut best: Option<(usize, &str)> = None;
    for binding in bindings.iter().filter(|binding| binding.action == "change_directory") {
        let Some(path) = target(binding).filter(|path| folder.starts_with(path)) else { continue };
        let depth = path.components().count();
        if best.is_none_or(|(deepest, _)| depth > deepest) {
            best = Some((depth, &binding.sequence));
        }
    }
    let result = best.map(|(_, sequence)| sequence);
    trace!("shortcuts::nearest: result={result:?}");
    result
}

/// Locate the folder a shortcut opens.
///
/// Parameters: binding - the shortcut.
/// Returns: the physical path with variables and `~` replaced, or nothing when unusable.
fn target(binding: &Binding) -> Option<PathBuf> {
    trace!("shortcuts::target: sequence={}", binding.sequence);
    let path = binding.path.as_deref().filter(|path| !path.trim().is_empty())?;
    let result = paths::resolve(&paths::expand_user(Path::new(&expand_variables(path)))).ok();
    trace!("shortcuts::target: result={result:?}");
    result
}

/// Replace `$NAME` and `${NAME}` with environment values.
///
/// Parameters: text - configured path.
/// Returns: the text; unknown variables stay as written.
pub fn expand_variables(text: &str) -> String {
    trace!("shortcuts::expand_variables: text={text}");
    let mut result = String::new();
    let mut rest = text;
    while let Some(start) = rest.find('$') {
        result.push_str(&rest[..start]);
        rest = &rest[start..];
        let braced = rest[1..].strip_prefix('{').and_then(|inner| inner.split_once('}')).map(|(name, _)| (name, name.len() + 3));
        let plain = rest[1..].find(|c: char| !c.is_ascii_alphanumeric() && c != '_').unwrap_or(rest.len() - 1);
        let (name, length) = braced.unwrap_or((&rest[1..=plain], plain + 1));
        match std::env::var(name).ok().filter(|_| !name.is_empty() && !name.contains(['=', '\0'])) {
            Some(value) => result.push_str(&value),
            None => result.push_str(&rest[..length]),
        }
        rest = &rest[length..];
    }
    result.push_str(rest);
    trace!("shortcuts::expand_variables: result={result}");
    result
}
