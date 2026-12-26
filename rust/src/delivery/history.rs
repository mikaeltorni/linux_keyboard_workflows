//! Lists unpublished default-branch commits in the order they were integrated.
use super::Destination;
use crate::trace;
use std::collections::{HashMap, HashSet};

/// A first parent and the commit that follows it.
pub type Step = (String, String);

/// Tell whether one commit contains another.
///
/// Parameters: place - checkout; older - expected ancestor; newer - descendant.
/// Returns: the answer, or nothing when Git could not tell.
pub fn is_ancestor(place: &Destination, older: &str, newer: &str) -> Option<bool> {
    trace!("history::is_ancestor: older={older} newer={newer}");
    let result = place
        .git(&["rev-list", "--max-count=1", older, &format!("^{newer}"), "--"])
        .map(|extra| extra.is_empty());
    trace!("history::is_ancestor: result={result:?}");
    result
}

/// Find the local merge whose second parent is the published commit.
///
/// Parameters: place - destination.
/// Returns: the earliest such merge.
pub fn integration_tip(place: &Destination) -> Option<String> {
    trace!("history::integration_tip: place={place:?}");
    let range = format!("{}..{}", place.published, place.head);
    let rows = place.git(&["log", "--first-parent", "--merges", "--reverse", "--format=%H %P", &range])?;
    let result = rows.lines().find_map(|row| {
        let fields: Vec<&str> = row.split_whitespace().collect();
        (fields.len() == 3 && fields[2] == place.published).then(|| fields[0].to_owned())
    });
    trace!("history::integration_tip: result={result:?}");
    result
}

/// Join commits to the commit before each one.
///
/// Parameters: base - commit before the first; commits - commits, oldest first.
/// Returns: the steps.
fn steps(base: &str, commits: &[String]) -> Vec<Step> {
    trace!("history::steps: base={base} commits={}", commits.len());
    let parents = std::iter::once(base.to_owned()).chain(commits.iter().cloned());
    let result: Vec<Step> = parents.zip(commits.iter().cloned()).collect();
    trace!("history::steps: result={}", result.len());
    result
}

/// List first-parent commits after a base, oldest first.
///
/// Parameters: place - checkout; base - excluded commit; tip - last commit.
/// Returns: the commits, or nothing when Git failed.
pub fn commits(place: &Destination, base: &str, tip: &str) -> Option<Vec<String>> {
    trace!("history::commits: base={base} tip={tip}");
    let range = format!("{base}..{tip}");
    let text = place.git(&["rev-list", "--first-parent", "--reverse", &range])?;
    let result: Vec<String> = text.lines().map(str::to_owned).collect();
    trace!("history::commits: result={}", result.len());
    Some(result)
}

/// List the updates that can be published as a fast-forward.
///
/// Parameters: place - destination.
/// Returns: the steps, oldest first; empty when nothing can be published safely.
pub fn deliveries(place: &Destination) -> Vec<Step> {
    trace!("history::deliveries: place={place:?}");
    let history = commits(place, &place.published, &place.head).unwrap_or_default();
    let mut result = Vec::new();
    if let Some(first) = history.first() {
        if place.git(&["rev-parse", &format!("{first}^1")]).as_deref() == Some(&place.published) {
            result = steps(&place.published, &history);
        } else if let Some(at) =
            integration_tip(place).and_then(|merge| history.iter().position(|commit| *commit == merge))
        {
            // Earlier local commits cannot be pushed alone, so the merge is reviewed as a whole.
            result = steps(&place.published, &history[at..]);
        }
    }
    trace!("history::deliveries: result={result:?}");
    result
}

/// Tell whether local history left the published history.
///
/// Parameters: place - destination.
/// Returns: whether local commits exist that cannot be published.
pub fn is_diverged(place: &Destination) -> bool {
    trace!("history::is_diverged: place={place:?}");
    let result = place.head != place.published
        && is_ancestor(place, &place.head, &place.published) != Some(true)
        && deliveries(place).is_empty();
    trace!("history::is_diverged: result={result}");
    result
}

/// Find updates that only import an upstream release, and the import inside mixed ones.
///
/// Parameters: place - checkout; steps - updates to examine.
/// Returns: each such commit with its import; a pure import maps to itself.
pub fn release_bases(place: &Destination, steps: &[Step]) -> HashMap<String, String> {
    trace!("history::release_bases: steps={steps:?}");
    let releases: HashSet<&str> = place.releases.iter().map(String::as_str).collect();
    let mut result = HashMap::new();
    if !releases.is_empty() && !steps.is_empty() {
        let bases: HashMap<&str, &str> = steps.iter().map(|(base, tip)| (tip.as_str(), base.as_str())).collect();
        let mut arguments = vec!["show", "--no-patch", "--format=%H %T %P"];
        // A fixed order lets the answer be reused.
        let mut tips: Vec<&str> = bases.keys().copied().collect();
        tips.sort_unstable();
        arguments.extend(tips);
        for row in place.git(&arguments).unwrap_or_default().lines() {
            let fields: Vec<&str> = row.split_whitespace().collect();
            let [tip, tree, base, side] = fields[..] else { continue };
            if bases.get(tip) != Some(&base) {
                continue;
            }
            if releases.contains(side) {
                result.insert(tip.to_owned(), tip.to_owned());
                continue;
            }
            // The import must fork from the same base, so earlier local work stays visible.
            let range = format!("{base}..{side}");
            let text = place
                .git(&["log", "-1", "--first-parent", "--merges", "--format=%H %T %P", &range])
                .unwrap_or_default();
            let inner: Vec<&str> = text.split_whitespace().collect();
            if inner.len() == 4 && inner[2] == base && releases.contains(inner[3]) {
                let whole = inner[0] == side && inner[1] == tree;
                result.insert(tip.to_owned(), if whole { tip } else { inner[0] }.to_owned());
            }
        }
    }
    trace!("history::release_bases: result={result:?}");
    result
}
