# Linux Keyboard Workflows — Linux hotkeys and Git worktree review

This repository is part of [Mt_stack](https://github.com/mikaeltorni/mt_stack), a collection of independent Linux setup projects.

Core setup and every optional component require [Linux Agent Command Center](https://github.com/mikaeltorni/linux_agent_command_center) (ACC) for worktree status in notes. The Mt_stack workstation installer prepares ACC on a clean system and reuses an existing installation. For a standalone install, set `ACC_DIR` to your ACC checkout if it is outside `~/projects/linux_agent_command_center`.

Linux Keyboard Workflows provides keyboard shortcuts, text expansion, saved commands, notes, agent session controls, and Git worktree review for Linux desktops.

It is for people who run coding agents in terminals and want to work from the keyboard. Press the section key `§` (the key above Tab, `` ` `` on US layouts) and then a short sequence such as `§ki`. The program types a command, opens a project, or shows an overlay on top of your desktop.

[![Last commit](https://img.shields.io/github/last-commit/mikaeltorni/linux_keyboard_workflows)](https://github.com/mikaeltorni/linux_keyboard_workflows/commits/master)
[![Commit activity](https://img.shields.io/github/commit-activity/m/mikaeltorni/linux_keyboard_workflows)](https://github.com/mikaeltorni/linux_keyboard_workflows/graphs/commit-activity)
[![Issues](https://img.shields.io/github/issues/mikaeltorni/linux_keyboard_workflows)](https://github.com/mikaeltorni/linux_keyboard_workflows/issues)

[Install](#install) · [Usage](#usage) · [Hotkeys](#hotkeys) · [Configuration](#configuration) · [FAQ](#frequently-asked-questions) · [All documentation](#documentation)

## Features

- **Hotkey sequences:** jump to any project folder, run commands, and see what you have typed so far on screen.
- **Notes and tasks:** keep a task list with deadlines, tags, and projects, and start a coding agent from a task.
- **Git worktree review:** read an agent's changes in a full-screen diff, comment, and deliver them.
- **Saved commands and terminals:** save commands you repeat, and open one or many kitty terminals at once.
- **Window tidy-up on close:** closing an agent session with F4 or Alt+click retiles the remaining same-app windows on that workspace and monitor.
- **AI commands (optional):** describe a command in plain words and have it typed for you through OpenRouter.
- **`pa` command line:** add notes, archive folders, and list settings from a terminal or script.

## Requirements

- **Tested on:** Ubuntu 24.04.5 LTS (x86_64) with GNOME Shell 46 on X11.
- **Python 3.13 or newer.** [uv](https://docs.astral.sh/uv/) is recommended for installing `pa`.
- **Rust and a C linker**: parts of the program are built from Rust source. The installer adds missing prerequisites before building; Rust bootstrap needs no `sudo`, while installing `gcc`/`libc6-dev` does. If the native build or publication fails, the installer stops before component configuration or service restart; prerequisite packages, a bootstrapped toolchain, and artifacts already published during that attempt can remain.
- **Access to keyboard devices.** The program reads `/dev/input/event*`. The installer sets this up, and that step needs `sudo`.
- **A clipboard tool:** `wl-clipboard`, `xclip`, or `xsel`.
- **7z for archives:** `pa fast-archive`, `pa fast-archive-noworktrees`, `pa fast-archive-partial`, and `pa fast-archive-test` require `7z` on `PATH` (Ubuntu package `p7zip-full`). Core setup installs a missing package automatically when run as root; a non-root run records the manual sudo step and continues. If the package is already installed but `7z` is absent from the target user's `PATH`, the installer warns instead of reinstalling.
- **Optional accounts:** an [OpenRouter](https://openrouter.ai/) key for AI features, a Trello key for board links, and GitHub for notes kept in a private repository.

The installer adds the system packages each component needs, such as GTK 3 for the overlays, `ffmpeg` for sounds, and `kitty`.

## Install

The easiest way is the [MT Stack workstation profile](https://github.com/mikaeltorni/mt_stack#install-the-workstation-profile). Select `linux_keyboard_workflows` there.

To install directly, first run `bash install.sh --default` in an [ACC checkout](https://github.com/mikaeltorni/linux_agent_command_center). Then run:

```bash
git clone --depth 1 https://github.com/mikaeltorni/linux_keyboard_workflows.git
cd linux_keyboard_workflows
bash install.sh --list-components
bash install.sh --default
```

Steps that need root are listed at the end if you run without `sudo`; run `sudo bash install.sh` to apply them. See [what the installer changes](docs/installation.md#what-the-installer-changes). Log out and back in after your user is added to the input group.

### Check, update, or uninstall

```bash
pa help                                          # the command is installed
systemctl --user status phrase-automation-tmux   # the background service is running
bash install.sh --detect                         # which components are installed
git pull && bash install.sh --default            # update and reapply the default components
bash install.sh --uninstall sound_effects        # remove a component by ID
```

Run `bash install.sh` with no options to choose components from a menu. See [install, change and remove components](docs/installation.md) for the component list and all options.

`--uninstall` removes optional components. To remove the program itself, [follow these steps](docs/installation.md#remove-everything) and back up your notes first.

## Usage

The program runs in the background after installation. Press `§`, then a sequence. An overlay shows matching shortcuts as you type.

### Hotkeys

| Keys | What happens |
| --- | --- |
| `§` then **←** | Write a new note |
| `§` then **↓** / **↑** | Browse notes from the newest / oldest |
| `§` then **→** | Review Git worktree changes |
| **F3** or **F4** in an ACC terminal | See the current CLI’s repositories above the review. **Ctrl+Enter** in **F3** (or the terminal commit-count review) skips the session, approves and requests its eligible pushes, and closes the review without closing the terminal. **F4** preloads upcoming worktree diffs as you review and shows a green close prompt when nothing remains. If you type an unrelated key, the prompt flashes amber and plays a short sound. |
| **Left Alt+click** an ACC taskbar tile | **Enter** confirms **Close and mark Done**. **Esc** cancels. Approved changes are pushed or queued without another prompt. New changes open review. |
| Right-click the taskbar’s queued count | Review pending commits by session, including unmerged work from interrupted MT stack sessions. **F4** skips approved commits and still checks local edits. |
| **Ctrl+Left Alt+Enter** in the queued review | See each repository once before skipping review and requesting pushes. Press **Enter** twice to approve or **Esc** to cancel. |
| **Ctrl+→** in a multi-worktree review | Jump to the next worktree and save your place in this one |
| `§ki` / `§km` | Open one kitty terminal / one per subfolder, running a command |
| `§scp` / `§scg` | Save a command for this project / for everywhere |
| `§ac` | Generate a terminal command with AI |
| `§gcl` | Clone the Git URL on the clipboard into `~/projects` |
| `§tn` | Turn clipboard text into an identifier |
| `§pam` / `§par` | Attach to / restart the background service |

Opening another review with **F4** or from the taskbar saves your place and closes the current review just like **Esc**. You can reopen it later to continue.

Every folder in `~/projects` also gets its own shortcut, made from its initials. Press **F1** in the notes list for its key help. See [all hotkeys](docs/hotkeys.md), [notes](docs/notes.md), and [code review](docs/code-review.md).

### Commands

```bash
pa ls                              # list configured hotkeys
pa sc                              # print the shortcut for this folder
pa note-add --text "Fix the build" # add a task
pa find-duplicates                 # list near-duplicate notes
pa fast-archive                    # archive this folder (needs 7z/p7zip-full)
pa help note-add                   # options for one command
```

See [the pa command line](docs/cli.md) for every command.

## Configuration

Hotkeys live in `default.json` in the repository. Edit it to add your own, then press `§par` to restart the service. See [the format and an example](docs/configuration.md#edit-hotkeys-in-defaultjson).

These are the environment variables you are most likely to set. Put API keys in a `.env` file in the repository (copy `.env.example`), and never commit it. Settings for the background service go in `~/.config/phrase-automation/env`.

| Variable | Default | What it does |
| --- | --- | --- |
| `OPENROUTER_API_KEY` | not set | Turns on AI features |
| `OPENROUTER_API_COMMAND_MODEL` | `qwen/qwen3.7-flash` | Model used by `§ac` |
| `TRELLO_API_KEY`, `TRELLO_API_TOKEN` | not set | Connect Trello ([setup](docs/trello-setup.md)) |
| `KBW_PRIMARY_MONITOR` | detected | Main monitor number, 1–6 |
| `KBW_REVIEW_MONITOR` | `vertical` | Show code review on the `vertical` or `primary` monitor |
| `KBW_LIST_ROWS` | sized to fit | Rows shown in the notes list |
| `KBW_NOTES_FILE` | `notes.json` in the repository | Where notes are stored |
| `KBW_NOTES_MODE` | `git` | Unattended install: keep notes in `git` or `local` |
| `KBW_CONFIG_DIR` | `~/.config/phrase-automation` | Settings folder |
| `KBW_DISABLE_OVERLAY` | not set | Set to `1` to turn off the overlay |
| `ACC_DIR` | `~/projects/linux_agent_command_center` | Where ACC is checked out |

Run `pa env` to print the maintained environment-variable reference, or read [all environment variables](docs/configuration.md#environment-variables).

> [!WARNING]
> The optional `key_logging` component records what you type, including passwords. It is off by default and meant only for short debugging sessions.

## Troubleshooting

- **Nothing happens when you press `§`:** check the service with `systemctl --user status phrase-automation-tmux`, then log out and in so the device permissions apply.
- **The installer stops at the ACC check:** install ACC first, or set `ACC_DIR` to its checkout.
- **`§ac` says there is no key:** set `OPENROUTER_API_KEY` in `.env`.
- **Something else:** press `§pam` to see the running program, or read `.log/phrase_automation.log`.

See [all troubleshooting steps](docs/troubleshooting.md).

## Frequently asked questions

### What does Linux Keyboard Workflows do?

It adds `§` keyboard sequences for text expansion, saved commands, project shortcuts, and notes. It also has overlays for managing coding agents and reviewing Git worktrees.

### What does it require before installation?

It needs Linux, Python 3.13 or newer, and Linux Agent Command Center. It has been tested on Ubuntu 24.04 with GNOME on X11.

### Can I inspect the installer without applying changes?

Yes. `bash install.sh --list-components` shows the components and their defaults. `bash install.sh --detect` shows what is already installed.

### Which command opens the keyboard workflows tools?

The tools open with `§` sequences. In a terminal, use `pa`; run `pa help` to see its commands.

### How do I enable or remove an optional feature?

Run `bash install.sh --select ID` to add a component and `bash install.sh --uninstall ID` to remove one. IDs come from `--list-components`.

## Documentation

- [Hotkeys and command overlays](docs/hotkeys.md)
- [Notes and task overlay](docs/notes.md)
- [Projects, workspaces and activity](docs/projects.md)
- [Coding agent tasks from the terminal](docs/agent-tasks.md)
- [Git worktree code review](docs/code-review.md)
- [The pa command line](docs/cli.md)
- [Configuration and environment variables](docs/configuration.md)
- [Installation and components](docs/installation.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Trello setup](docs/trello-setup.md)
- [Architecture and project structure](docs/development.md)

## Related projects

- [Linux Agent Command Center](https://github.com/mikaeltorni/linux_agent_command_center) provides the agent sessions shown in notes.
- [Linux Kitty Terminal Description](https://github.com/mikaeltorni/linux_kitty_terminal_description) writes the suggested commit subjects during review.
- [Linux Taskbar Agentic Coding CLI Status Bar](https://github.com/mikaeltorni/linux_taskbar_agentic_coding_cli_status_bar) supplies the usage-limit times that notes can wait for.
- [Mt_stack](https://github.com/mikaeltorni/mt_stack#linked-public-projects) lists the other projects.

## Contributing and development

For a fresh checkout, run `bash scripts/build_rust_tools.sh` before `uv sync --extra test`. This requires Rust and a C linker and publishes `pa`, `kitty-launcher` plus the `kitty-single-launcher`, `kitty-multi-launcher`, and `kitty-split-launcher` symlinks, `kitty-clipboard-clone`, `kbw-setup`, `kbw-job-indicator`, `libkeyboard_workflows.so`, and `libkeyboard_review.so` in `dist/`. Then run `uv sync --extra test`, followed by `uv run pytest` for the tests or `uv run python main.py` to start the program by hand. [AGENTS.md](AGENTS.md) has the project rules.

## License

[MIT License](LICENSE.md). The software comes without warranty; see the [disclaimer](DISCLAIMER.md).
