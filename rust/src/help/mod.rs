//! Hotkey help pages: search, column layout and paging.

mod layout;
mod wrap;

use crate::trace;
use layout::Section;
use serde::{Deserialize, Serialize};
use std::io;

const SEARCH_CARET: &str = "\u{258c}";

/// One page request. The service owns the catalog and its wording.
#[derive(Debug, Deserialize)]
struct Request {
    /// Zero-based page, clamped to the pages that exist.
    page: i64,
    /// Rows the overlay can show, including title and footer.
    rows: usize,
    query: String,
    /// Whether the search box owns the keyboard.
    active: bool,
    /// Characters available to one column.
    width: usize,
    title: String,
    footer: String,
    sections: Vec<Section>,
}

/// The rendered page.
#[derive(Debug, PartialEq, Serialize)]
struct Page {
    text: String,
    pages: usize,
}

/// Render the page requested on standard input.
///
/// Parameters: none, reads JSON from stdin and writes JSON to stdout.
/// Returns: unit, or an error for a malformed request.
pub fn run() -> serde_json::Result<()> {
    trace!("help::run: parameters=none");
    let request = serde_json::from_reader(io::stdin().lock())?;
    println!("{}", serde_json::to_string(&render(&request))?);
    trace!("help::run: result=()");
    Ok(())
}

/// Lay out the matching hotkeys and format one page.
///
/// Parameters: request - page, search and catalog.
/// Returns: the page text and the page count.
fn render(request: &Request) -> Page {
    trace!("render: page={}, rows={}", request.page, request.rows);
    let searching = request.active || !request.query.is_empty();
    // The title, footer and overlay margin take three rows.
    let body = request.rows.saturating_sub(3 + usize::from(searching));
    let matches = layout::filter(&request.sections, &request.query);
    let pages = layout::pages(&matches, body.max(1), request.width);
    let index = usize::try_from(request.page).map_or(0, |page| page.min(pages.len() - 1));

    let mut lines = vec![request.title.clone()];
    if pages.len() > 1 {
        lines[0] += &format!(" \u{2014} page {}/{}", index + 1, pages.len());
    }
    if searching {
        let hits = matches.iter().map(|section| section.entries.len()).sum();
        lines.push(search_line(&request.query, request.active, hits));
    }
    lines.extend_from_slice(&pages[index]);
    lines.push(request.footer.clone());
    let result = Page {
        text: lines.join("\n"),
        pages: pages.len(),
    };
    trace!("render: pages={}", result.pages);
    result
}

/// Format the search box.
///
/// Parameters: query - search text; active - draw the caret; hits - matching hotkeys.
/// Returns: the search row.
fn search_line(query: &str, active: bool, hits: usize) -> String {
    trace!("search_line: query={query:?}, active={active}, hits={hits}");
    let caret = if active { SEARCH_CARET } else { "" };
    let mut line = format!("   Search: {query}{caret}");
    if !query.is_empty() {
        let plural = if hits == 1 { "" } else { "es" };
        line += &format!("   ({hits} match{plural})");
    }
    trace!("search_line: line={line:?}");
    line
}
