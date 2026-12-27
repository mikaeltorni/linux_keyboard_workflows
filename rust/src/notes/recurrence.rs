//! Calendar recurrence rules shared by event editing and day expansion.
use super::{instant::civil, text::strip, Outcome};
use crate::trace;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::BTreeSet;

const CODES: [&str; 7] = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"];
const LABELS: [&str; 7] = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const EPOCH: i64 = 719_163;

#[derive(Default, Deserialize, Serialize)]
struct Rule {
    kind: String,
    weekdays: BTreeSet<usize>,
    monthdays: BTreeSet<i64>,
    yeardays: BTreeSet<(i64, i64)>,
}

/// Accept a calendar component within a rule's stored range.
/// Parameters: token - numeric text; maximum - largest accepted calendar component.
/// Returns: accepted number or a malformed calendar error.
fn component(token: &str, maximum: i64) -> Outcome<i64> {
    trace!("component: token={token:?} maximum={maximum}");
    if !token.bytes().all(|byte| byte.is_ascii_digit()) {
        return Err("invalid recurrence number".into());
    }
    let number = token
        .parse::<i64>()
        .map_err(|_| "invalid recurrence number")?;
    if !(1..=maximum).contains(&number) {
        return Err("recurrence number out of range".into());
    }
    trace!("component: result={number}");
    Ok(number)
}

/// Check Monday-first weekday indexes supplied by the editor.
/// Parameters: index - weekday number.
/// Returns: accepted weekday or an out-of-range error.
fn weekday(index: usize) -> Outcome<usize> {
    trace!("weekday: index={index}");
    if index >= CODES.len() {
        return Err(format!("recurrence weekday out of range: {index}"));
    }
    trace!("weekday: result={index}");
    Ok(index)
}

/// Decode editor selections or stored rules, deduplicating days in calendar order.
/// Parameters: value - weekly index array or frequency and selection text.
/// Returns: a rule or the first malformed selection error.
fn parse(value: &Value) -> Outcome<Rule> {
    trace!("recurrence::parse: value=<private>");
    let mut rule = Rule::default();
    if let Some(items) = value.as_array() {
        rule.kind = "weekly".into();
        for item in items {
            let index = item
                .as_u64()
                .ok_or("recurrence weekdays must be integers 0-6")?;
            rule.weekdays.insert(weekday(index as usize)?);
        }
    } else {
        let text = value
            .as_str()
            .ok_or("recurrence must be a <frequency>:<selection> rule")?;
        let (prefix, selection) = text.split_once(':').ok_or("unsupported recurrence rule")?;
        rule.kind = strip(prefix).to_ascii_lowercase();
        let mut tokens = selection
            .split(',')
            .map(strip)
            .filter(|token| !token.is_empty())
            .peekable();
        if tokens.peek().is_none() {
            return Err("recurrence must name at least one day".into());
        }
        for token in tokens {
            match rule.kind.as_str() {
                "weekly" => {
                    let index = CODES
                        .iter()
                        .position(|code| token.eq_ignore_ascii_case(code))
                        .ok_or("unknown recurrence weekday")?;
                    rule.weekdays.insert(index);
                }
                "monthly" => {
                    rule.monthdays.insert(component(token, 31)?);
                }
                "yearly" => {
                    let (month, day) = token
                        .split_once('-')
                        .ok_or("invalid yearly recurrence day")?;
                    rule.yeardays
                        .insert((component(month, 12)?, component(day, 31)?));
                }
                _ => return Err("unsupported recurrence rule".into()),
            }
        }
    }
    trace!("recurrence::parse: result=<rule>");
    Ok(rule)
}

/// Build the weekly editor selection using the same codes as stored rules.
/// Parameters: days - selected Monday-first indexes; toggle - optional weekday to flip.
/// Returns: canonical weekly rule or None for a cleared selection.
pub fn weekly_selection(days: Vec<usize>, toggle: Option<usize>) -> Outcome<Option<String>> {
    trace!("days={days:?} toggle={toggle:?}");
    let mut rule = Rule {
        kind: "weekly".into(),
        weekdays: days.into_iter().collect(),
        ..Rule::default()
    };
    if let Some(day) = toggle {
        if !rule.weekdays.remove(&day) {
            rule.weekdays.insert(day);
        }
    }
    let result = if rule.weekdays.is_empty() {
        None
    } else {
        Some(rule.format()?.0)
    };
    trace!("result={result:?}");
    Ok(result)
}

/// Toggle a date-based recurrence anchored to the event's local day.
/// Parameters: monthly - select monthly instead of annual repetition; month - local month; day - local day; previous - stored rule.
/// Returns: replacement rule or None when the active frequency is cleared.
pub fn date_selection(
    monthly: bool,
    month: i64,
    day: i64,
    previous: Option<&str>,
) -> Outcome<Option<String>> {
    trace!("monthly={monthly} month={month} day={day} previous={previous:?}");
    let mut rule = Rule::default();
    if monthly {
        rule.kind = "monthly".into();
        rule.monthdays.insert(day);
    } else {
        rule.kind = "yearly".into();
        rule.yeardays.insert((month, day));
    }
    let stored = rule.format()?.0;
    let result = (previous != Some(stored.as_str())).then_some(stored);
    trace!("result={result:?}");
    Ok(result)
}

impl Rule {
    /// Format a stored selection and its short display label together.
    /// Parameters: self - parsed recurrence rule.
    /// Returns: canonical rule and calendar label.
    fn format(&self) -> Outcome<(String, String)> {
        trace!("Rule::format: self=<rule>");
        let mut stored = Vec::new();
        let mut labels = Vec::new();
        let prefix = match self.kind.as_str() {
            "monthly" => {
                for day in &self.monthdays {
                    stored.push(day.to_string());
                    labels.push(format!("{day}."));
                }
                "Monthly "
            }
            "yearly" => {
                for (month, day) in &self.yeardays {
                    stored.push(format!("{month:02}-{day:02}"));
                    labels.push(format!("{day}.{month:02}."));
                }
                "Yearly "
            }
            _ => {
                for &index in &self.weekdays {
                    let day = weekday(index)?;
                    stored.push(CODES[day].to_owned());
                    labels.push(LABELS[day].to_owned());
                }
                ""
            }
        };
        let result = (
            format!("{}:{}", self.kind, stored.join(",")),
            format!("{prefix}{}", labels.join(", ")),
        );
        trace!("Rule::format: result={result:?}");
        Ok(result)
    }

    /// Check a calendar day without rolling missing month days into the next month.
    /// Parameters: self - recurrence rule; ordinal - one-based proleptic Gregorian day.
    /// Returns: whether the rule fires on the day.
    fn matches(&self, ordinal: i64) -> bool {
        trace!("Rule::matches: self=<rule> ordinal={ordinal}");
        let (_, month, day) = civil(ordinal - EPOCH);
        let result = match self.kind.as_str() {
            "monthly" => self.monthdays.contains(&day),
            "yearly" => self.yeardays.contains(&(month, day)),
            _ => self
                .weekdays
                .contains(&((ordinal - 1).rem_euclid(7) as usize)),
        };
        trace!("Rule::matches: result={result}");
        result
    }
}

#[derive(Deserialize)]
struct Window {
    rule: Rule,
    first: i32,
    last: i32,
    template: i32,
    start: Option<i32>,
    end: Option<i32>,
}

/// Expand the intersection of a calendar window and optional inclusive rule bounds.
/// Parameters: arguments - parsed rule and local Gregorian day ordinals.
/// Returns: matching ordinals in chronological order.
pub fn days(arguments: Value) -> Outcome<Value> {
    trace!("recurrence::days: arguments=<calendar>");
    let window: Window = serde_json::from_value(arguments).map_err(|error| error.to_string())?;
    let first = window.first.max(window.start.unwrap_or(window.template));
    let last = window.last.min(window.end.unwrap_or(window.last));
    let result: Vec<_> = (first..=last)
        .filter(|&day| window.rule.matches(i64::from(day)))
        .collect();
    trace!("recurrence::days: result={result:?}");
    Ok(json!(result))
}

/// Decode a stored rule or render an already decoded rule for a caller.
/// Parameters: arguments - raw value or structured calendar rule.
/// Returns: rule fields, canonical storage text and short display label.
pub fn describe(arguments: Value) -> Outcome<Value> {
    trace!("recurrence::describe: arguments=<calendar>");
    let rule = match arguments.get("rule") {
        Some(fields) => {
            serde_json::from_value(fields.clone()).map_err(|error| error.to_string())?
        }
        None => parse(&arguments["value"])?,
    };
    let (canonical, label) = rule.format()?;
    let result = json!({"rule": rule, "canonical": canonical, "label": label});
    trace!("recurrence::describe: result={result}");
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Verify canonical formatting for every supported frequency.
    /// Parameters: none.
    /// Returns: none; assertions stop on a formatting mismatch.
    #[test]
    fn formats_canonical_rules_and_labels() {
        trace!("formats_canonical_rules_and_labels: parameters=none");
        let weekly = describe(json!({"value": "weekly:tu,mo,tu"})).unwrap();
        assert_eq!(weekly["canonical"], "weekly:MO,TU");
        assert_eq!(weekly["label"], "Mon, Tue");
        let monthly = describe(json!({"value": "monthly:15,1,15"})).unwrap();
        assert_eq!(monthly["canonical"], "monthly:1,15");
        assert_eq!(monthly["label"], "Monthly 1., 15.");
        let yearly = describe(json!({"value": "yearly:03-15"})).unwrap();
        assert_eq!(yearly["canonical"], "yearly:03-15");
        assert_eq!(yearly["label"], "Yearly 15.03.");
        trace!("formats_canonical_rules_and_labels: result=ok");
    }

    /// Verify Gregorian matching, short-month skipping, and inclusive bounds.
    /// Parameters: none.
    /// Returns: none; assertions stop on a calendar mismatch.
    #[test]
    fn expands_gregorian_days_and_bounds() {
        trace!("expands_gregorian_days_and_bounds: parameters=none");
        let monthly = describe(json!({"value": "monthly:31"})).unwrap();
        let monthly_days = days(json!({
            "rule": monthly["rule"], "first": 739_647, "last": 739_706,
            "template": 739_647, "start": null, "end": null
        }))
        .unwrap();
        assert_eq!(monthly_days, json!([739_647, 739_706]));

        let weekly = describe(json!({"value": "weekly:MO,WE"})).unwrap();
        let bounded = days(json!({
            "rule": weekly["rule"], "first": 739_803, "last": 739_810,
            "template": 739_803, "start": 739_805, "end": 739_805
        }))
        .unwrap();
        assert_eq!(bounded, json!([739_805]));

        let yearly = describe(json!({"value": "yearly:03-15"})).unwrap();
        let yearly_days = days(json!({
            "rule": yearly["rule"], "first": 739_690, "last": 740_055,
            "template": 739_690, "start": null, "end": null
        }))
        .unwrap();
        assert_eq!(yearly_days, json!([739_690, 740_055]));
        trace!("expands_gregorian_days_and_bounds: result=ok");
    }

    /// Verify malformed frequencies, selections, and weekday indexes are refused.
    /// Parameters: none.
    /// Returns: none; assertions stop when invalid input is accepted.
    #[test]
    fn refuses_malformed_rules() {
        trace!("refuses_malformed_rules: parameters=none");
        for value in [
            "daily:MO",
            "weekly:",
            "weekly:XX",
            "monthly:32",
            "yearly:13-01",
        ] {
            assert!(
                describe(json!({"value": value})).is_err(),
                "accepted {value}"
            );
        }
        assert!(describe(json!({"value": [true]})).is_err());
        assert!(describe(json!({"value": [7]})).is_err());
        trace!("refuses_malformed_rules: result=ok");
    }
}
