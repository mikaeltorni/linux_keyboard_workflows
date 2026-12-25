//! Private Git storage for the notes, prepared without publishing anything.

use super::Failure;
use crate::notes::{file, merge, migrate, paths, store::Store};
use crate::trace;
use serde_json::Value;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

const README: &str = "# Private Phrase Automation notes\n\nThis repository contains personal notes \
synchronized by Phrase Automation. Keep it private.\n";

/// Parsed command line.
#[derive(Debug, Default)]
struct Options {
    git: bool,
    repo: String,
    repo_dir: PathBuf,
    /// Text file of active notes, imported when the repository has none.
    fallback: PathBuf,
    /// Local document merged into the repository.
    source: Option<PathBuf>,
    config: PathBuf,
}

/// Select where notes are stored, preparing the private repository when asked.
///
/// Parameters: arguments - options after the command name.
/// Returns: unit, or why the previous settings were kept.
pub fn run(arguments: &[String]) -> Result<(), Failure> {
    trace!("notes_storage::run: arguments={arguments:?}");
    let options = parse(arguments).map_err(Failure::Usage)?;
    let slug = if options.git { prepare(&options).map_err(Failure::Operation)? } else { String::new() };
    write_config(&options, &slug).map_err(Failure::Operation)?;
    if options.git {
        let folder = options.repo_dir.display();
        println!(
            "Configured private notes repository {slug} in {folder}.\n\
             Nothing has been pushed. When you are ready, publish the initial commit with:\n  \
             git -C {folder} push --set-upstream origin HEAD"
        );
    }
    trace!("notes_storage::run: result=()");
    Ok(())
}

/// Read the command line.
///
/// Parameters: arguments - options after the command name.
/// Returns: the options, or the problem found.
fn parse(arguments: &[String]) -> Result<Options, String> {
    trace!("notes_storage::parse: arguments={arguments:?}");
    let mut result = Options::default();
    let mut mode = None;
    let mut rest = arguments.iter();
    while let Some(name) = rest.next() {
        let value = rest.next().ok_or_else(|| format!("{name} needs a value"))?;
        match name.as_str() {
            "--mode" => mode = Some(value.as_str()),
            "--repo" => result.repo = value.clone(),
            "--repo-dir" => result.repo_dir = value.into(),
            "--fallback" => result.fallback = value.into(),
            "--source-json" => result.source = Some(value.into()),
            "--config" => result.config = value.into(),
            _ => return Err(format!("unknown option {name}")),
        }
    }
    result.git = match mode {
        Some("git") => true,
        Some("local") => false,
        _ => return Err("--mode must be local or git".into()),
    };
    let required = [
        ("--repo-dir", &result.repo_dir),
        ("--fallback", &result.fallback),
        ("--config", &result.config),
    ];
    if let Some((name, _)) = required.iter().find(|(_, path)| path.as_os_str().is_empty()) {
        return Err(format!("{name} is required"));
    }
    trace!("notes_storage::parse: result={result:?}");
    Ok(result)
}

/// Create or clone the private repository and commit the local notes to it.
///
/// Nothing is pushed: the first push is the user's own decision.
///
/// Parameters: options - the command line.
/// Returns: the repository as OWNER/NAME, or why setup was refused.
fn prepare(options: &Options) -> Result<String, String> {
    trace!("notes_storage::prepare: options={options:?}");
    let slug = options.repo.as_str();
    let folder = options.repo_dir.as_path();
    if !safe_slug(slug) {
        return Err("repository must be NAME or OWNER/NAME using safe GitHub characters".into());
    }
    let (exists, visibility) = match view(slug, "visibility") {
        Ok(visibility) => (true, visibility),
        Err(_) => {
            run_shown("gh", &["repo", "create", slug, "--private", "--disable-issues", "--disable-wiki"], None)?;
            (false, view(slug, "visibility")?)
        }
    };
    if !visibility.eq_ignore_ascii_case("PRIVATE") {
        return Err("refusing setup: GitHub repository visibility is not PRIVATE".into());
    }
    let describe = |error: std::io::Error| format!("{}: {error}", folder.display());
    if exists && !folder.join(".git").is_dir() {
        std::fs::create_dir_all(folder.parent().unwrap_or(folder)).map_err(describe)?;
        run_shown("gh", &["repo", "clone", slug, &folder.to_string_lossy()], None)?;
    }
    std::fs::create_dir_all(folder).map_err(describe)?;
    if !folder.join(".git").is_dir() {
        run_shown("git", &["init", "-b", "master"], Some(folder))?;
    }
    let remote = view(slug, "sshUrl")?;
    let known = capture("git", &["remote"], Some(folder))?.lines().any(|name| name == "origin");
    let action = if known { "set-url" } else { "add" };
    run_shown("git", &["remote", action, "origin", &remote], Some(folder))?;
    merge_notes(options)?;
    let readme = folder.join("README.md");
    if !readme.exists() {
        std::fs::write(&readme, README).map_err(describe)?;
    }
    run_shown("git", &["add", "--", "notes.json", "README.md"], Some(folder))?;
    let staged = command("git", &["diff", "--cached", "--quiet"], Some(folder)).status().map_err(describe)?;
    match staged.code() {
        Some(0) => {}
        Some(1) => run_shown("git", &["commit", "-m", "Merge local notes into private storage"], Some(folder))?,
        _ => return Err("could not inspect staged notes changes".into()),
    }
    let result = view(slug, "nameWithOwner")?;
    trace!("notes_storage::prepare: result={result}");
    Ok(result)
}

/// Create the repository's notes document and add the local notes to it.
///
/// The shared project catalogue is left alone; it belongs to the local document.
///
/// Parameters: options - the command line.
/// Returns: unit once saved, or why the repository's document was kept.
fn merge_notes(options: &Options) -> Result<(), String> {
    trace!("notes_storage::merge_notes: options={options:?}");
    let path = options.repo_dir.join("notes.json");
    let text = options.repo_dir.join("notes.txt");
    let store = Store {
        legacy_current: Some(if text.exists() { text } else { options.fallback.clone() }),
        legacy_used: Some(options.fallback.with_file_name("used_notes.txt")),
        registry: None,
        path,
    };
    let source = match &options.source {
        Some(source) if paths::physical(source)? != paths::physical(&store.path)? => file::read(source)?,
        _ => None,
    };
    let source = match source {
        None => None,
        Some(Value::Object(mut fields)) => {
            // Notes from an older version need today's fields before they join newer ones.
            migrate::upgrade(&mut fields)?;
            Some(fields)
        }
        Some(_) => return Err("local notes JSON document must be an object".into()),
    };
    store.update(|document| {
        if let Some(source) = &source {
            merge::documents(&mut document.fields, source);
        }
        Ok(())
    })?;
    trace!("notes_storage::merge_notes: result=()");
    Ok(())
}

/// Report whether a repository name is safe to pass on.
///
/// Parameters: slug - NAME or OWNER/NAME.
/// Returns: whether each part uses only GitHub's characters.
fn safe_slug(slug: &str) -> bool {
    trace!("notes_storage::safe_slug: slug={slug}");
    let safe = |part: &str| {
        !part.is_empty() && part.chars().all(|c| c.is_ascii_alphanumeric() || "_.-".contains(c))
    };
    let result = slug.split('/').count() <= 2 && slug.split('/').all(safe) && !slug.starts_with('-');
    trace!("notes_storage::safe_slug: result={result}");
    result
}

/// Ask GitHub for one property of the repository.
///
/// Parameters: slug - repository name; field - property name.
/// Returns: its value, or the failure text.
fn view(slug: &str, field: &str) -> Result<String, String> {
    trace!("notes_storage::view: slug={slug} field={field}");
    let result = capture("gh", &["repo", "view", slug, "--json", field, "--jq", &format!(".{field}")], None)?;
    trace!("notes_storage::view: result={result}");
    Ok(result)
}

/// Describe a program to start.
///
/// Parameters: program - its name; arguments - its operands; folder - working folder.
/// Returns: the command, not yet started.
fn command(program: &str, arguments: &[&str], folder: Option<&Path>) -> Command {
    trace!("notes_storage::command: program={program} arguments={arguments:?} folder={folder:?}");
    let mut result = Command::new(program);
    result.args(arguments);
    if let Some(folder) = folder {
        result.current_dir(folder);
    }
    trace!("notes_storage::command: result={result:?}");
    result
}

/// Run a program that shows its own output.
///
/// Parameters: program - its name; arguments - its operands; folder - working folder.
/// Returns: unit, or the failure text.
fn run_shown(program: &str, arguments: &[&str], folder: Option<&Path>) -> Result<(), String> {
    trace!("notes_storage::run_shown: program={program} arguments={arguments:?} folder={folder:?}");
    let status = command(program, arguments, folder).status().map_err(|error| format!("{program}: {error}"))?;
    if !status.success() {
        return Err(format!("{program} {}: command failed", arguments.join(" ")));
    }
    trace!("notes_storage::run_shown: result=()");
    Ok(())
}

/// Run a program and read its output.
///
/// Parameters: program - its name; arguments - its operands; folder - working folder.
/// Returns: trimmed stdout, or its error output.
fn capture(program: &str, arguments: &[&str], folder: Option<&Path>) -> Result<String, String> {
    trace!("notes_storage::capture: program={program} arguments={arguments:?} folder={folder:?}");
    let output = command(program, arguments, folder)
        .stdin(Stdio::inherit())
        .output()
        .map_err(|error| format!("{program}: {error}"))?;
    if !output.status.success() {
        let detail = String::from_utf8_lossy(&output.stderr);
        return Err(format!("{program} {}: {}", arguments.join(" "), detail.trim()));
    }
    let result = String::from_utf8_lossy(&output.stdout).trim().to_owned();
    trace!("notes_storage::capture: result={result}");
    Ok(result)
}

/// Save the storage choice, keeping the automatic sync switches.
///
/// Parameters: options - the command line; slug - repository name, empty for local storage.
/// Returns: unit, or why the old settings were kept.
fn write_config(options: &Options, slug: &str) -> Result<(), String> {
    trace!("notes_storage::write_config: options={options:?} slug={slug}");
    let path = options.config.as_path();
    let describe = |error: std::io::Error| format!("{}: {error}", path.display());
    std::fs::create_dir_all(path.parent().unwrap_or(path)).map_err(describe)?;
    let old = match std::fs::read_to_string(path) {
        Ok(old) => old,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => String::new(),
        Err(error) => return Err(describe(error)),
    };
    let commit = old.contains("auto_commit=true");
    let push = commit && old.contains("auto_push=true");
    let pull = old.contains("auto_pull=true");
    let mode = if options.git { "git" } else { "local" };
    let folder = options.repo_dir.display();
    let temporary = path.with_extension("tmp");
    std::fs::write(
        &temporary,
        format!(
            "mode={mode}\nrepo_dir={folder}\nrepo_slug={slug}\n\
             auto_commit={commit}\nauto_push={push}\nauto_pull={pull}\n"
        ),
    )
    .map_err(describe)?;
    std::fs::rename(&temporary, path).map_err(describe)?;
    trace!("notes_storage::write_config: result=()");
    Ok(())
}
