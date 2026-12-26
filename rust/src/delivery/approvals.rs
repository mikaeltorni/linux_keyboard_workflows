//! Saves and reads the user's approvals as Git refs.
use super::history::{self, Step};
use super::{digest, Destination, Reviewed};
use crate::trace;
use std::collections::HashSet;

/// Name the refs that hold approvals for one exact destination.
///
/// Parameters: place - destination.
/// Returns: the ref prefix.
pub fn prefix(place: &Destination) -> String {
    trace!("approvals::prefix: place={place:?}");
    let key = digest(&format!("{}:{}", place.fingerprint, place.reference));
    let result = format!("refs/acc/review/{key}/");
    trace!("approvals::prefix: result={result}");
    result
}

/// List the updates covered by a reviewed range.
///
/// Parameters: place - destination; reviewed - reviewed range.
/// Returns: the covered commits; empty when the range cannot be verified.
pub fn covered(place: &Destination, reviewed: &Reviewed) -> Vec<String> {
    trace!("approvals::covered: place={place:?} reviewed={reviewed:?}");
    let (base, tip) = (&reviewed.review_base, &reviewed.delivery_head);
    let mut result = Vec::new();
    if !base.is_empty() && !tip.is_empty() {
        let listed = history::commits(place, base, tip).unwrap_or_default();
        let parent = |commit: &str| place.git(&["rev-parse", &format!("{commit}^1")]);
        if listed.last() == Some(tip) && parent(&listed[0]).as_ref() == Some(base) {
            result = listed;
        } else if *base == place.published {
            if history::integration_tip(place).as_ref() == Some(tip) {
                result = vec![tip.clone()];
            }
        } else if base != tip {
            // A mixed update is shown relative to the release it imported.
            if let Some(parent) = parent(tip) {
                if history::release_bases(place, &[(parent, tip.clone())]).get(tip) == Some(base) {
                    result = vec![tip.clone()];
                }
            }
        }
    }
    trace!("approvals::covered: result={result:?}");
    result
}

/// Check that a reviewed range still describes a current update.
///
/// Parameters: reviewed - reviewed range; declared - required branch or empty text.
/// Returns: the current destination, or nothing when anything changed.
pub fn verify(reviewed: &Reviewed, declared: &str) -> Option<Destination> {
    trace!("approvals::verify: reviewed={reviewed:?} declared={declared}");
    let result = (!reviewed.delivery_repo.is_empty())
        .then(|| Destination::read(&reviewed.delivery_repo, declared))
        .flatten()
        .filter(|place| {
            place.accepts(reviewed)
                && reviewed.delivery_head == reviewed.review_head
                && history::deliveries(place).iter().any(|(_, tip)| *tip == reviewed.delivery_head)
                && !covered(place, reviewed).is_empty()
        });
    trace!("approvals::verify: result={result:?}");
    result
}

/// Save the user's approval of a reviewed range.
///
/// Parameters: reviewed - range the user approved; declared - required branch or empty text.
/// Returns: whether every covered commit is now approved.
pub fn record(reviewed: &Reviewed, declared: &str) -> bool {
    trace!("approvals::record: reviewed={reviewed:?}");
    let mut result = false;
    if let Some(place) = verify(reviewed, declared) {
        let commits = covered(&place, reviewed);
        let mut names = prefix(&place);
        if reviewed.review_base == place.published
            && history::integration_tip(&place).as_ref() == Some(&reviewed.delivery_head)
        {
            names += &format!("merged/{}/", place.published);
        }
        result = !commits.is_empty();
        for commit in &commits {
            let name = format!("{names}{commit}");
            place.git(&["update-ref", &name, commit]);
            result &= place.git(&["rev-parse", "--verify", &name]).as_ref() == Some(commit);
        }
    }
    trace!("approvals::record: result={result}");
    result
}

/// Read the approved commits for this destination.
///
/// Parameters: place - destination.
/// Returns: commits whose approval still points to them.
pub fn read(place: &Destination) -> HashSet<String> {
    trace!("approvals::read: place={place:?}");
    let names = prefix(place);
    let text = place.git(&["for-each-ref", "--format=%(refname) %(objectname)", &names]).unwrap_or_default();
    let refs: HashSet<(&str, &str)> = text.lines().filter_map(|line| line.split_once(' ')).collect();
    let mut result: HashSet<String> = refs
        .iter()
        .filter(|(name, id)| name.strip_prefix(names.as_str()) == Some(id))
        .map(|(_, id)| (*id).to_owned())
        .collect();
    if let Some(merge) = history::integration_tip(place).filter(|_| !refs.is_empty()) {
        // Approval against the local parent does not cover the range shown for this merge.
        let name = format!("{names}merged/{}/{merge}", place.published);
        if refs.contains(&(name.as_str(), merge.as_str())) {
            result.insert(merge);
        } else {
            result.remove(&merge);
        }
    }
    trace!("approvals::read: result={result:?}");
    result
}

/// List the updates that need the user's review, leaving out pure release imports.
///
/// Parameters: place - destination; steps - updates, oldest first.
/// Returns: their commits, oldest first.
pub fn reviewable(place: &Destination, steps: &[Step]) -> Vec<String> {
    trace!("approvals::reviewable: steps={steps:?}");
    let imports = history::release_bases(place, steps);
    let result: Vec<String> =
        steps.iter().map(|(_, tip)| tip).filter(|tip| imports.get(*tip) != Some(tip)).cloned().collect();
    trace!("approvals::reviewable: result={result:?}");
    result
}

/// List what must still be reviewed before a commit may be published.
///
/// Parameters: place - destination; through - commit to publish.
/// Returns: unapproved commits, or nothing when the commit is not a publishable update.
pub fn missing(place: &Destination, through: &str) -> Option<Vec<String>> {
    trace!("approvals::missing: place={place:?} through={through}");
    let steps = history::deliveries(place);
    let end = steps.iter().position(|(_, tip)| tip == through);
    let result = end.map(|end| {
        let approved = read(place);
        let mut waiting = reviewable(place, &steps[..=end]);
        waiting.retain(|tip| !approved.contains(tip));
        waiting
    });
    trace!("approvals::missing: result={result:?}");
    result
}
