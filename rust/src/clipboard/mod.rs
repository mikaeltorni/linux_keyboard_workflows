//! Clipboard utility selection in desktop preference order.

mod process;
mod toolkit;
use crate::trace;
pub use process::execute;
use std::env;

/// One attempt. Toolkit providers and the environment need no child process.
pub struct Strategy {
    pub name: &'static str,
    pub group: &'static str,
    pub command: Vec<String>,
}

/// Check for a controlling kitty before offering the OSC-52 kitten.
/// Parameters: none.
/// Returns: true for kitty sessions.
pub fn in_kitty_terminal() -> bool {
    trace!("in_kitty_terminal: parameters=none");
    let found = ["KITTY_WINDOW_ID", "KITTY_LISTEN_ON"]
        .iter()
        .any(|key| env::var_os(key).is_some_and(|v| !v.is_empty()))
        || env::var("TERM").is_ok_and(|term| term.contains("kitty"));
    trace!("in_kitty_terminal: result={found}");
    found
}

/// Select the utility arguments without interpolating clipboard text into a shell.
/// Parameters: writing - true to copy, false to paste.
/// Returns: the available attempts in fallback order.
pub fn strategies(writing: bool) -> Vec<Strategy> {
    trace!("strategies: writing={writing}");
    let mut list = Vec::new();
    let mut add = |group, name, args: &[&str]| {
        list.push(Strategy {
            group,
            name,
            command: args.iter().map(|arg| arg.to_string()).collect(),
        })
    };
    if writing {
        add("wayland", "wl-copy", &["wl-copy"]);
        add("wayland", "wl-copy-primary", &["wl-copy", "--primary"]);
    } else {
        add("env", "env", &[]);
        add("wayland", "wl-paste", &["wl-paste", "-n"]);
        add("wayland", "wl-paste", &["wl-paste"]);
        add(
            "wayland",
            "wl-paste-primary",
            &["wl-paste", "-n", "--primary"],
        );
        add("wayland", "wl-paste-primary", &["wl-paste", "--primary"]);
    }
    if in_kitty_terminal() {
        for (name, selection) in [
            ("kitty-clipboard", "clipboard"),
            ("kitty-primary", "primary"),
        ] {
            if writing {
                add(
                    "terminal",
                    name,
                    &["kitty", "+kitten", "clipboard", "--type", selection],
                );
            } else {
                add(
                    "terminal",
                    name,
                    &[
                        "kitty",
                        "+kitten",
                        "clipboard",
                        &format!("--get-{selection}"),
                    ],
                );
            }
        }
    }
    let mac = if writing { "pbcopy" } else { "pbpaste" };
    add("macos", mac, &[mac]);
    // Do not leak pasted text through argv or interpret it as PowerShell code.
    let action = if writing {
        "Set-Clipboard -Value ([Console]::In.ReadToEnd())"
    } else {
        "Get-Clipboard"
    };
    for (name, program) in [("powershell", "powershell.exe"), ("pwsh", "pwsh")] {
        add(
            "powershell",
            name,
            &[program, "-noprofile", "-command", action],
        );
    }
    add(
        "termux",
        "termux",
        &[if writing {
            "termux-clipboard-set"
        } else {
            "termux-clipboard-get"
        }],
    );
    for (name, selection) in [
        ("xclip-clipboard", "clipboard"),
        ("xclip-primary", "primary"),
    ] {
        let args = ["xclip", "-selection", selection, "-o"];
        add("x11", name, &args[..if writing { 3 } else { 4 }]);
    }
    for (name, selection) in [
        ("xsel-clipboard", "--clipboard"),
        ("xsel-primary", "--primary"),
    ] {
        add(
            "x11",
            name,
            &[
                "xsel",
                selection,
                if writing { "--input" } else { "--output" },
            ],
        );
    }
    add("toolkit", "gtk", &[]);
    add("toolkit", "tk", &[]);
    trace!(
        "strategies: result={:?}",
        list.iter().map(|item| item.name).collect::<Vec<_>>()
    );
    list
}

/// Read from a non-command source or set the native selection.
/// Parameters: name - provider; text - payload, absent for a read.
/// Returns: clipboard contents, an empty string after writing or None on failure.
pub fn local(name: &str, text: Option<&str>) -> Option<String> {
    trace!("local: name={name} text=<redacted>");
    let result = match name {
        "env" => env::var("KBW_CLIPBOARD")
            .ok()
            .map(|s| s.trim().to_owned())
            .filter(|s| !s.is_empty()),
        "gtk" => toolkit::gtk(text),
        "tk" => toolkit::tk(text),
        _ => None,
    };
    trace!("local: result=<redacted> success={}", result.is_some());
    result
}
