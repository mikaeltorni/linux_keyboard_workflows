//! Asks GitHub which repositories an owner has.
use super::{cache, owners};
use crate::command;
use crate::jobs::Progress;
use crate::notes::instant::days_from_civil;
use crate::trace;
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::path::Path;
use std::sync::LazyLock;
use std::time::Duration;

/// Longest wait for one answer.
const LIMIT: Duration = Duration::from_secs(45);
/// Most repositories to list per owner.
const MOST: usize = 200;
/// Most repositories in one answer.
const PAGE: usize = 100;
const QUERY: &str = "query($login: String!, $first: Int!, $after: String) {
  repositoryOwner(login: $login) {
    repositories(first: $first, after: $after, orderBy: {field: PUSHED_AT, direction: DESC}, ownerAffiliations: [OWNER]) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes {
        name nameWithOwner isPrivate pushedAt updatedAt
        defaultBranchRef { name target { ... on Commit { committedDate } } }
      }
    }
  }
}";

/// Date and time as GitHub writes them.
static INSTANT: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(\.\d+)?(?:Z|([+-])(\d\d):(\d\d))$").expect("fixed pattern")
});

/// One repository on GitHub.
#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct Repo {
    pub name: String,
    pub full_name: String,
    pub owner: String,
    pub is_private: bool,
    pub default_branch: String,
    /// Seconds since 1970 of the last push.
    #[serde(default)]
    pub pushed_at: Option<f64>,
    /// Seconds since 1970 of the newest commit on the default branch.
    #[serde(default)]
    pub primary_committed_at: Option<f64>,
}

/// Progress of a listing.
#[derive(Serialize, Default, Debug, PartialEq)]
pub struct Fetch {
    phase: &'static str,
    message: String,
    found: usize,
    total: usize,
    page: usize,
    owner: String,
    percent: usize,
    from_cache: bool,
    cache_age_seconds: Option<f64>,
}

/// A list from GitHub and whether it is whole.
struct Listing {
    repos: Vec<Repo>,
    whole: bool,
}

impl Repo {
    /// Read a stored repository.
    ///
    /// Parameters: value - stored object.
    /// Returns: the repository, or nothing when it is damaged.
    pub fn deserialize_checked(value: &Value) -> Option<Self> {
        trace!("Repo::deserialize_checked: value={}", value.is_object());
        let result = Self::deserialize(value).ok().filter(|repo| !repo.name.is_empty());
        trace!("Repo::deserialize_checked: result={}", result.is_some());
        result
    }

    /// Read a repository from an answer of GitHub.
    ///
    /// Parameters: value - one repository object; owner - whose list it is.
    /// Returns: the repository, or nothing without a name.
    fn from_answer(value: &Value, owner: &str) -> Option<Self> {
        trace!("Repo::from_answer: value=object owner={owner}");
        let text = |value: &Value| value.as_str().map(str::trim).filter(|text| !text.is_empty()).map(str::to_owned);
        let name = text(&value["name"])?;
        let full_name = text(&value["nameWithOwner"]).unwrap_or_else(|| format!("{owner}/{name}"));
        let branch = &value["defaultBranchRef"];
        let result = Self {
            owner: full_name.split('/').next().unwrap_or(owner).to_owned(),
            is_private: value["isPrivate"].as_bool().unwrap_or(false),
            default_branch: text(&branch["name"]).unwrap_or_else(|| "main".into()),
            pushed_at: text(&value["pushedAt"]).or_else(|| text(&value["updatedAt"])).and_then(|text| seconds(&text)),
            primary_committed_at: text(&branch["target"]["committedDate"]).and_then(|text| seconds(&text)),
            name,
            full_name,
        };
        trace!("Repo::from_answer: result={result:?}");
        Some(result)
    }

    /// Create a repository for tests.
    ///
    /// Parameters: name - its name; pushed_at - time of the last push.
    /// Returns: the repository.
    #[cfg(test)]
    pub fn sample(name: &str, pushed_at: Option<f64>) -> Self {
        trace!("Repo::sample: name={name} pushed_at={pushed_at:?}");
        let result = Self {
            name: name.into(),
            full_name: format!("acme/{name}"),
            owner: "acme".into(),
            is_private: false,
            default_branch: "main".into(),
            pushed_at,
            primary_committed_at: None,
        };
        trace!("Repo::sample: result={result:?}");
        result
    }
}

/// Convert a date and time of GitHub.
///
/// Parameters: text - such as `2026-08-04T12:33:11Z`.
/// Returns: seconds since 1970, or nothing for other text.
fn seconds(text: &str) -> Option<f64> {
    trace!("remote::seconds: text={text}");
    let parts = INSTANT.captures(text)?;
    let number = |index: usize| parts.get(index).map_or(0, |part| part.as_str().parse::<i64>().unwrap_or(0));
    let days = days_from_civil(number(1), number(2), number(3));
    let zone = (number(9) * 60 + number(10)) * 60 * if &text[text.len() - 1..] != "Z" && parts.get(8).is_some_and(|sign| sign.as_str() == "-") { -1 } else { 1 };
    let whole = days * 86_400 + number(4) * 3600 + number(5) * 60 + number(6) - zone;
    let result = whole as f64 + parts.get(7).map_or(0.0, |part| part.as_str().parse().unwrap_or(0.0));
    trace!("remote::seconds: result={result}");
    Some(result)
}

/// Sort repositories by their last push; those without one come last.
///
/// Parameters: repos - list to sort.
/// Returns: nothing.
pub fn newest_first(repos: &mut [Repo]) {
    trace!("remote::newest_first: length={}", repos.len());
    repos.sort_by(|one, two| two.pushed_at.unwrap_or(-1.0).total_cmp(&one.pushed_at.unwrap_or(-1.0)));
    trace!("remote::newest_first: result=()");
}

/// Ask `gh` a question with a JSON answer.
///
/// Parameters: arguments - operands of gh.
/// Returns: the answer, or why there is none.
fn ask(arguments: &[&str]) -> Result<Value, String> {
    trace!("remote::ask: arguments={}", arguments.len());
    let output = command::run("gh", Path::new("/"), arguments, LIMIT)?;
    let result = serde_json::from_slice(&output).map_err(|error| format!("invalid answer: {error}"))?;
    trace!("remote::ask: length={}", output.len());
    Ok(result)
}

/// List repositories page by page.
///
/// Parameters: owner - whose; progress - receives each page.
/// Returns: the list, or why the first page failed.
fn pages(owner: &str, progress: &Progress) -> Result<Listing, String> {
    trace!("remote::pages: owner={owner}");
    let mut repos: Vec<Repo> = Vec::new();
    let mut after = String::new();
    let mut whole = false;
    for page in 1.. {
        // Text operands go with -f: with -F, gh would turn a numeric name into a number.
        let first = format!("first={}", PAGE.min(MOST - repos.len()));
        let (query, login) = (format!("query={QUERY}"), format!("login={owner}"));
        let cursor = format!("after={after}");
        let mut arguments = vec!["api", "graphql", "-f", &query, "-f", &login, "-F", &first];
        if !after.is_empty() {
            arguments.extend(["-f", &cursor]);
        }
        let answer = match ask(&arguments) {
            Ok(answer) => answer,
            Err(error) if page == 1 => return Err(error),
            Err(_) => break,
        };
        let list = &answer["data"]["repositoryOwner"]["repositories"];
        let nodes = list["nodes"].as_array().map(Vec::as_slice).unwrap_or_default();
        repos.extend(nodes.iter().filter_map(|node| Repo::from_answer(node, owner)));
        repos.truncate(MOST);
        let total = MOST.min(list["totalCount"].as_u64().unwrap_or(0) as usize);
        let found = repos.len();
        let share = if total > 0 { 10 + 80 * found.min(total) / total } else { (10 + page * 25).min(90) };
        let of = if total > 0 { format!(" of ~{total}") } else { String::new() };
        progress.send(Fetch {
            phase: "page",
            message: format!("found {found} repos{of} · page {page}"),
            found,
            total,
            page,
            owner: owner.into(),
            percent: share,
            ..Fetch::default()
        });
        after = list["pageInfo"]["endCursor"].as_str().unwrap_or("").to_owned();
        if list["pageInfo"]["hasNextPage"] != true || found >= MOST || after.is_empty() {
            whole = true;
            break;
        }
    }
    trace!("remote::pages: length={} whole={whole}", repos.len());
    Ok(Listing { repos, whole })
}

/// List repositories with one plain command.
///
/// Parameters: owner - whose.
/// Returns: the list, or why it failed.
fn plain(owner: &str) -> Result<Listing, String> {
    trace!("remote::plain: owner={owner}");
    let most = MOST.to_string();
    let fields = "name,nameWithOwner,isPrivate,pushedAt,updatedAt,defaultBranchRef";
    let answer = ask(&["repo", "list", owner, "--limit", &most, "--json", fields])?;
    let items = answer.as_array().ok_or("the answer is not a list")?;
    let repos: Vec<Repo> = items.iter().filter_map(|item| Repo::from_answer(item, owner)).collect();
    trace!("remote::plain: length={}", repos.len());
    Ok(Listing { repos, whole: true })
}

/// List the repositories of one owner.
///
/// Only a whole list is stored, so a failure never hides the stored one.
///
/// Parameters: owner - whose; refresh - skip the stored list; store - file with the stored
/// lists; now - current time; progress - receives each stage.
/// Returns: the repositories, newest first; empty when GitHub does not answer.
fn list_one(owner: &str, refresh: bool, store: &Path, now: f64, progress: &Progress) -> Vec<Repo> {
    trace!("remote::list_one: owner={owner} refresh={refresh} now={now}");
    let report = |phase, message: String, percent| {
        progress.send(Fetch { phase, message, percent, owner: owner.into(), ..Fetch::default() });
    };
    let stored = if refresh { None } else { cache::read(store, owner) };
    if let Some((repos, fetched)) = stored.filter(|(_, fetched)| cache::fresh(*fetched, now)) {
        progress.send(Fetch {
            phase: "cache",
            message: format!("cached · {} repos", repos.len()),
            found: repos.len(),
            total: repos.len(),
            owner: owner.into(),
            percent: 100,
            from_cache: true,
            cache_age_seconds: Some((now - fetched).max(0.0)),
            ..Fetch::default()
        });
        trace!("remote::list_one: cached={}", repos.len());
        return repos;
    }
    report("connect", format!("connecting to GitHub… ({owner})"), 5);
    let listing = pages(owner, progress).or_else(|error| {
        trace!("remote::list_one: pages failed: {error}");
        report("cli", "GraphQL unavailable — trying gh repo list…".into(), 40);
        plain(owner)
    });
    let mut listing = listing.unwrap_or_else(|error| {
        trace!("remote::list_one: list failed: {error}");
        Listing { repos: Vec::new(), whole: false }
    });
    newest_first(&mut listing.repos);
    if listing.whole {
        if let Err(error) = cache::write(store, owner, &listing.repos, now) {
            eprintln!("The repository list was not stored: {error}");
        }
    }
    let found = listing.repos.len();
    progress.send(Fetch {
        phase: "done",
        message: format!("listed {found} repos"),
        found,
        total: found,
        owner: owner.into(),
        percent: 100,
        ..Fetch::default()
    });
    trace!("remote::list_one: length={found}");
    listing.repos
}

/// List the repositories of several owners without repeats.
///
/// Parameters: names - owners as typed; refresh - skip stored lists; now - current time;
/// progress - receives each stage.
/// Returns: the repositories, newest first.
pub fn list(names: &[String], refresh: bool, now: f64, progress: &Progress) -> Vec<Repo> {
    trace!("remote::list: names={names:?} refresh={refresh} now={now}");
    let names = owners::unique(names.iter().map(String::as_str));
    let store = cache::path();
    let mut result: Vec<Repo> = Vec::new();
    let mut seen = std::collections::HashSet::new();
    for (index, owner) in names.iter().enumerate() {
        if names.len() > 1 {
            progress.send(Fetch {
                phase: "start",
                message: format!("owner {}/{}: {owner}", index + 1, names.len()),
                owner: owner.clone(),
                percent: 100 * index / names.len(),
                ..Fetch::default()
            });
        }
        let repos = list_one(owner, refresh, &store, now, progress);
        result.extend(repos.into_iter().filter(|repo| seen.insert(repo.full_name.to_lowercase())));
    }
    newest_first(&mut result);
    trace!("remote::list: length={}", result.len());
    result
}

/// Read the stored lists of several owners, however old they are.
///
/// Parameters: names - owners as typed.
/// Returns: the repositories, newest first, and the time of the oldest list; nothing when none is stored.
pub fn stored(names: &[String]) -> Option<(Vec<Repo>, f64)> {
    trace!("remote::stored: names={names:?}");
    let store = cache::path();
    let names = owners::unique(names.iter().map(String::as_str));
    let lists: Vec<(Vec<Repo>, f64)> = names.iter().filter_map(|owner| cache::read(&store, owner)).collect();
    let oldest = lists.iter().map(|(_, fetched)| *fetched).reduce(f64::min)?;
    let mut repos: Vec<Repo> = lists.into_iter().flat_map(|(repos, _)| repos).collect();
    newest_first(&mut repos);
    let mut seen = std::collections::HashSet::new();
    repos.retain(|repo| seen.insert(repo.full_name.to_lowercase()));
    trace!("remote::stored: length={} oldest={oldest}", repos.len());
    Some((repos, oldest))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    /// Convert times with any zone and refuse other text.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn converts_times() {
        trace!("converts_times: parameters=none");
        assert_eq!(seconds("1970-01-02T00:00:01Z"), Some(86_401.0));
        assert_eq!(seconds("1970-01-01T02:00:00.5+02:00"), Some(0.5));
        assert_eq!(seconds("1970-01-01T00:00:00-01:30"), Some(5400.0));
        assert_eq!(seconds("yesterday"), None);
        trace!("converts_times: result=()");
    }

    /// Fill in what an answer leaves out.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn reads_answers() {
        trace!("reads_answers: parameters=none");
        let full = json!({"name": "app", "nameWithOwner": "Acme/app", "isPrivate": true, "pushedAt": null,
            "updatedAt": "1970-01-01T00:00:09Z",
            "defaultBranchRef": {"name": "master", "target": {"committedDate": "1970-01-01T00:00:07Z"}}});
        let repo = Repo::from_answer(&full, "x").unwrap();
        assert_eq!((repo.owner.as_str(), repo.default_branch.as_str(), repo.is_private), ("Acme", "master", true));
        assert_eq!((repo.pushed_at, repo.primary_committed_at), (Some(9.0), Some(7.0)));
        let bare = Repo::from_answer(&json!({"name": "app", "defaultBranchRef": null}), "acme").unwrap();
        assert_eq!(bare, Repo::sample("app", None));
        assert_eq!(Repo::from_answer(&json!({"name": " "}), "acme"), None);
        trace!("reads_answers: result=()");
    }
}
