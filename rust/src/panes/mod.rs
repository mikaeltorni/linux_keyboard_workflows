//! What agent terminals show.

pub mod capture;
pub mod facts;
pub mod model;
pub mod styling;
mod text;
mod text_box;

#[cfg(test)]
mod tests {
    use super::*;
    use crate::trace;

    /// Capture around an input box, between two rules.
    ///
    /// Parameters: above - agent output; typed - input line.
    /// Returns: pane text.
    fn screen(above: &str, typed: &str) -> String {
        trace!("screen: above={above} typed={typed}");
        let rule = "─".repeat(40);
        let result = format!("{above}\n{rule}\n{typed}\n{rule}\n  Opus 5 · medium | 370k/1.0M | $28\n");
        trace!("screen: result={result}");
        result
    }

    /// Typing and selecting are not agent activity, and new output is.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn hashes_only_agent_output() {
        trace!("hashes_only_agent_output: parameters=none");
        let hash = |above: &str, typed: &str| {
            serde_json::to_value(facts::read(&screen(above, typed))).unwrap()["fingerprint"].clone()
        };
        let idle = hash("● Done", "❯ ");
        assert_eq!(idle, hash("● Done", "❯ fix the tests"));
        assert_eq!(idle, hash("│ ● Done   │", "❯ "));
        assert_eq!(idle, hash("● Done\n• Working (3s)", "❯ "));
        assert_ne!(idle, hash("● Done\n● More", "❯ "));
        trace!("hashes_only_agent_output: result=()");
    }

    /// Drafts, hints, banners and goals are told apart.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn reads_the_input_box() {
        trace!("reads_the_input_box: parameters=none");
        let read = |text: &str| serde_json::to_value(facts::read(text)).unwrap();
        let typed = read(&screen("■ Conversation interrupted", "❯ fix it"));
        assert_eq!((&typed["draft"], &typed["text_box"]), (&"fix it".into(), &true.into()));
        assert_eq!(typed["interrupted"], "■ Conversation interrupted");
        assert_eq!(read("❯ sent\n• Working on it")["text_box"], false);
        assert_eq!(styling::plain("❯ \x1b[2mTry this\x1b[0m\n"), "❯\n");
        assert_eq!(styling::plain("❯ \x1b[1mreal\x1b[0m"), "❯ real");
        assert_eq!(read("  ◎ /goal active (19m)")["goal"], true);
        assert_eq!(read("he wrote ◎ /goal active (19m)")["goal"], false);
        trace!("reads_the_input_box: result=()");
    }

    /// Each agent program has its own status line.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn observes_models() {
        trace!("observes_models: parameters=none");
        let launch = |kind: &str, text: &str| {
            let found = serde_json::to_value(model::observe(kind, text)).unwrap();
            found["launch_model"].as_str().map(str::to_owned)
        };
        assert_eq!(launch("claude", "Sonnet 5 · x\nOpus 5 (1M) · high").as_deref(), Some("opus[1m]"));
        assert_eq!(launch("opencode", "~/p · Kimi K2.5 OpenCode Go · 3").as_deref(), Some("opencode-go/kimi-k2.5"));
        assert_eq!(launch("opencode", "model: grok-4").as_deref(), Some("grok-4"));
        assert_eq!(launch("claude", "model: grok-4"), None);
        assert_eq!(launch("bash", "model: grok-4"), None);
        trace!("observes_models: result=()");
    }
}
