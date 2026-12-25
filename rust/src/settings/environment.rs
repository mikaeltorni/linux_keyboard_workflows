//! The reference of environment variables behind `pa env`.
//!
//! `environment.json` holds the text; `tests/test_env_reference.py` checks that it
//! names every variable the source uses, and no others.

use crate::report::json as one_line;
use crate::trace;
use serde::{Deserialize, Serialize};

/// Every documented variable, in display order.
const REFERENCE: &str = include_str!("environment.json");

/// Variables that belong together.
#[derive(Deserialize, Serialize)]
struct Section {
    title: String,
    variables: Vec<Variable>,
}

/// One variable.
#[derive(Deserialize, Serialize)]
struct Variable {
    name: String,
    description: String,
}

/// The variables matching a filter.
#[derive(Serialize)]
struct Report {
    count: usize,
    sections: Vec<Section>,
}

/// Print the variables whose name contains a word.
///
/// Parameters: filter - the word, in any letter case; json - data instead of text.
/// Returns: exit status 0, or why the reference is unusable.
pub fn print(filter: Option<&str>, json: bool) -> Result<u8, String> {
    trace!("environment::print: filter={filter:?} json={json}");
    let mut sections: Vec<Section> =
        serde_json::from_str(REFERENCE).map_err(|error| format!("environment list: {error}"))?;
    let count = |sections: &[Section]| sections.iter().map(|part| part.variables.len()).sum();
    let documented: usize = count(&sections);
    let wanted = filter.unwrap_or_default().trim().to_lowercase();
    for section in &mut sections {
        section.variables.retain(|variable| variable.name.to_lowercase().contains(&wanted));
    }
    sections.retain(|section| !section.variables.is_empty());
    let report = Report { count: count(&sections), sections };
    if json {
        println!("{}", one_line::line(&report));
    } else if report.count == 0 {
        println!(
            "No environment variable matches '{}'. Run `pa env` to list all {documented}.\n",
            filter.unwrap_or_default()
        );
    } else {
        println!("{}", describe(&report));
    }
    trace!("environment::print: result=0");
    Ok(0)
}

/// Write the report for people.
///
/// Parameters: report - matching variables.
/// Returns: its text.
fn describe(report: &Report) -> String {
    trace!("environment::describe: count={}", report.count);
    let mut text = String::from("PHRASE AUTOMATION ENVIRONMENT VARIABLES\n");
    for section in &report.sections {
        text.push_str(&format!("\n{}\n", section.title));
        for variable in &section.variables {
            text.push_str(&format!("  {}\n      {}\n", variable.name, variable.description));
        }
    }
    trace!("environment::describe: result={} bytes", text.len());
    text
}
