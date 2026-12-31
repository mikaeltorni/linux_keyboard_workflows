# Install, change and remove components

[Back to the README](../README.md)

Requirements in detail, component choices, and every installer option.

## System packages and prerequisites

- **Agent Command Center:** the installer checks for its worktree lag API before it changes anything. It looks in `~/.local/bin` first, then in `ACC_DIR/scripts`. Both repositories can be cloned without signing in to GitHub.
- **Native tools (required):** the installer installs a missing C linker and bootstraps a checksum-pinned minimal Rust toolchain when needed, then builds the Rust workspace before component configuration. If build or publication fails, the installer stops before component configuration or service restart; prerequisite packages, a bootstrapped toolchain, and artifacts already published during that attempt can remain. For a manual build, run `bash scripts/build_rust_tools.sh`.
- **Overlays:** `python3-gi`, `python3-gi-cairo`, `gir1.2-gtk-3.0`, `x11-utils`, and `x11-xserver-utils`.
- **Sound effects:** `ffmpeg`.
- **Archive commands:** `7z` (`p7zip-full`) is required for `pa fast-archive*`. Core setup checks the target user's `PATH` and installs a missing package automatically when run as root. Without root, it records the manual sudo step and continues with the runtime error available. If `p7zip-full` is already installed but `7z` is absent from the target user's `PATH`, it warns about the PATH/package installation instead of reinstalling blindly.
- **Kitty overlays:** `kitty`.
- **Clipboard name transforms:** `wl-clipboard` and `xclip`. Clipboard hotkeys accept `wl-clipboard`, `xclip`, or `xsel`, and fall back to GTK or Tk when available.

## Repository dependencies

Linux Keyboard Workflows runs from its own checkout and requires **Agent Command
Center (ACC)**. ACC provides the worktree lag API and the agent session
commands and status consumed by Notes.

- **Installer support:** the maintained MIT library is included in
  `.installer-support/`, with its license and verifiable source manifest.
  Framework discovery works offline without a private checkout or credentials.
- **Runtime (optional, review acceptance/editing):**
  [`linux_kitty_terminal_description`](https://github.com/mikaeltorni/linux_kitty_terminal_description)
  owns the shared OpenRouter/Qwen request and key loading used to generate a
  conventional commit subject, while Grok Build or Cursor provides the jump-to-line editor
  handoff. The desktop setup chain installs both before Linux Keyboard Workflows. A
  standalone install keeps review/browsing available and fails an unavailable
  action clearly without committing or losing review state.
- **Runtime (optional, notes reset-scheduling):**
  [`linux_taskbar_agentic_coding_cli_status_bar`](https://github.com/mikaeltorni/linux_taskbar_agentic_coding_cli_status_bar)
  (the `agentic-cli-status` taskbar poller) publishes every coding CLI's
  rate-limit windows — including each window's reset instant — to
  `$XDG_STATE_HOME/agentic-cli-status/status.json`. The notes overlay's **R**
  key reads that snapshot to arm a note for the next reset (see the Notes
  Overlay section). When the service is not installed the **R** affordance is
  hidden and every other feature is unaffected.

See the [MT Stack linked projects](https://github.com/mikaeltorni/mt_stack#linked-public-projects) for the other workstation components.

## Run

For a manual run from a fresh checkout, first run `bash scripts/build_rust_tools.sh`, then `uv run python main.py`. The build publishes the required native libraries, `pa`, setup/job helpers, clipboard-clone helper, and kitty launcher symlinks in `dist/`.

```bash
bash scripts/build_rust_tools.sh
uv run python main.py
```

The interceptor automatically scans available `/dev/input/event*` devices, prints the ranked keyboard candidates, and grabs every suitable candidate in ranked order. Scores affect order and diagnostics only, and input topology is checked every 100 ms. You may need `sudo` or udev rules to access `/dev/input/event*`.
It also inspects each grabbed keyboard for section/backtick key codes (e.g., `KEY_GRAVE`, `KEY_102ND`, `KEY_BACKSLASH`) using your active keymap (characters like `` ` ``, `~`, and `§`). Layout-aware checks prevent ordinary layout keys such as Nordic `<`/`>` from being treated as section hotkeys.

## Component selection

Run this repository's `install.sh` directly for an interactive component menu. MT Stack also passes component selections to the same installer.

```bash
bash install.sh                 # interactive component selection (TTY), else defaults
bash install.sh --default       # install all default-on components, no prompts
bash install.sh --all           # install every component, no prompts
bash install.sh --select a,b    # install exactly these component ids
bash install.sh --list-components  # print: id<TAB>label<TAB>default
```

In the interactive menu, **space** toggles a component, `a`/`n` select all
or none, and **Enter** installs the selection. The core interceptor, `pa`
command, input-device permission setup, and tmux service are always installed
for any real install command; the menu controls only optional feature modules.
The selected optional feature ids are recorded in
`~/.config/phrase-automation/enabled_features`, and the running service uses
that file to hide deselected bindings while keeping core shortcuts available.

Optional components:

| Component id | Description | Default |
|---|---|---|
| `sequence_overlay` | Normal on-screen sequence suggestions (GTK/X11 overlay packages) | on |
| `sound_effects` | Binding sounds and F4 close alerts (`ffmpeg`/`ffplay`) | on |
| `kitty_overlays` | `§ki` / `§km` / `§ks` kitty command overlays (`kitty` plus overlay packages) | on |
| `notes_overlay` | `§` + arrow-key notes plus `§` + Right worktree review (GTK, Git, Zenity; Grok Build/Cursor and Qwen integrations) | on |
| `deadline_notifications` | Due-note colored overlay with Ubuntu Yaru message chime | on |
| `git_notes` | Git-backed notes storage (private GitHub repo) | off |
| `notes_auto_commit` | Automatically commit notes changes (requires `git_notes`) | off |
| `notes_auto_push` | Automatically push notes commits (requires `git_notes`, `notes_auto_commit`) | on |
| `notes_auto_pull` | Automatically pull notes updates (requires `git_notes`) | on |
| `name_transformer` | `§tn` clipboard name transformer (`wl-clipboard`/`xclip`) | on |
| `api_commands` | `§ac` AI terminal-command generation via OpenRouter qwen Flash (also provisions the project-prompt `OPENROUTER_API_KEY`) | on |
| `devbuild` | `§d` loaded commit, branch, and worktree overlay | off |
| `key_logging` | Developer key-event diagnostics (records typed keys locally — security-sensitive) | off |

Normal diagnostics rotate automatically at 25 MiB and retain two backups
(75 MiB maximum across the active file and rotations). General
`KBW_DEBUG=1` diagnostics exclude per-input-event and repeated
browse-render traces; those high-volume, potentially sensitive details require
the explicit `key_logging` component below.

> [!WARNING]
> **Key-logging privacy notice**
>
> Linux Keyboard Workflows can log pressed key codes and typed hotkey/command sequence
> content to `.log/phrase_automation.log` and the managed local tmux output. This
> may capture passwords, commands, personal messages, or other sensitive text.
> Key logging is disabled by default,
> is intended only for short-lived developer debugging, and must not be enabled
> for normal use. The files remain local to this machine and are restricted to
> the current user, but local storage does not make sensitive content safe.
>
> Explicitly enable it with `bash install.sh --select key_logging`, and turn it
> off immediately after debugging with
> `bash install.sh --uninstall key_logging`. Both commands restart
> `phrase-automation-tmux.service` so the setting takes effect. Disabling future
> logging does not erase previously recorded content; remove the affected local
> log files separately if they are no longer needed.

The deadline-notification component has an installer configurator. Press
**R/G/B** to select a color channel, **↑/↓** to adjust it from 0–255, and **→**
to cycle top-left, top-right, bottom-right, and bottom-left on the primary
monitor. Press **Enter** to save. Unattended installs can set
`KBW_NOTIFICATION_RGB=R,G,B` and
`KBW_NOTIFICATION_CORNER=<corner>`; otherwise idempotent reruns
preserve the existing configuration.

## Detect, reconfigure, and uninstall

This installer tracks what it has installed and can re-apply or remove it, so you
can refresh configuration after a repo update or cleanly back a feature out.

```bash
bash install.sh --detect            # show each component as installed|absent
bash install.sh --reconfigure a,b   # re-apply (idempotent) these component ids
bash install.sh --uninstall a,b     # uninstall these component ids
```

In the interactive menu (run `bash install.sh` on a terminal, or via the master
installer), already-installed components show a green `✓`. Select one with
**space** to **reconfigure** it (`~`), press **`u`** to mark it for **uninstall**
(`✗`), or press **`r`** to reconfigure every installed component at once. Detection
uses a live check where deterministic and otherwise an install receipt under
`${XDG_STATE_HOME:-~/.local/state}/isc/receipts/`; a component without a reversal
step simply clears that receipt on uninstall.

## What the installer changes

Every install run sets up the core, whichever optional components you choose:

- the `pa` command in `~/.local/bin`, with its helper `pa-python`, which is linked to this checkout. Keep the checkout where it is; run the installer again if you move it.
- the background service `~/.config/systemd/user/phrase-automation-tmux.service`, which starts at login. The installer also asks the system to keep your user services running without a login (lingering), when it is allowed to.
- the shared helper `~/.local/bin/tmux-background-output`, which saves terminal output from the service.
- the folder `~/.config/phrase-automation`, for [settings files](configuration.md#settings-files).
- permission to read the keyboard and send key presses. This part needs `sudo`.

The `notes_overlay` component also turns off GNOME's dynamic workspaces, so numbered workspaces stay in place.

### What needs sudo

Without `sudo`, the installer skips these steps and lists them at the end:

- installing missing system packages
- creating `/etc/udev/rules.d/99-phrase-automation-input.rules` and adding you to the `input` and `uinput` groups

To do everything in one run, use `sudo bash install.sh`. The program is still installed for your own user. Log out and back in afterwards so the new groups apply.

To do only the keyboard permission step:

```bash
sudo bash src/configure_input_permissions.sh "$USER"
```

If you manage keyboard permissions yourself, skip that step with `sudo INPUT_PERMISSIONS=off bash install.sh`. The shortcuts do not work until your user can read `/dev/input/event*` and write to `/dev/uinput`.

### System packages by component

The installer adds only the packages that are missing.

| Component | Packages |
| --- | --- |
| `sequence_overlay`, `devbuild`, `api_commands` | GTK overlay packages: `python3-gi`, `python3-gi-cairo`, `gir1.2-gtk-3.0`, `x11-utils`, `x11-xserver-utils` |
| `sound_effects` | `ffmpeg` |
| `kitty_overlays` | GTK overlay packages, `kitty`, `git`, `wl-clipboard`, `xclip` |
| `notes_overlay` | GTK overlay packages, `gnome-shell-extension-appindicator`, `xdotool`, `zenity`, `wl-clipboard`, `xclip`, `git`; also VS Code (`code`) for `Ctrl+E` when your package sources offer it |
| `deadline_notifications` | GTK overlay packages, `ffmpeg`, `yaru-theme-sound` |
| `git_notes` | `git`, `gh` |
| `name_transformer` | `wl-clipboard`, `xclip` |

## Update

```bash
git pull
bash install.sh --default
systemctl --user restart phrase-automation-tmux
```

`--default` also installs any default component you removed earlier. To refresh only some components, use `bash install.sh --reconfigure ID,ID`.

The service also tries to update the checkout each time it starts. It skips the update when you have uncommitted changes or no network.

## Remove everything

`--uninstall` removes optional components only. To remove the whole program:

1. **Back up your data.** `notes.json`, `used_notes.txt`, `saved_commands.json`, `command_usage.json` and `.env` are in the checkout by default. Deleting the checkout deletes them. Notes kept in Git have their own folder next to the checkout, which these steps leave alone.
2. Remove the optional components:

   ```bash
   bash install.sh --uninstall sequence_overlay,sound_effects,kitty_overlays,notes_overlay,deadline_notifications,notes_auto_push,notes_auto_pull,notes_auto_commit,git_notes,name_transformer,api_commands,devbuild,key_logging
   ```

3. Remove the service and the `pa` command:

   ```bash
   systemctl --user disable --now phrase-automation-tmux
   rm ~/.config/systemd/user/phrase-automation-tmux.service
   systemctl --user daemon-reload
   uv tool uninstall phrase-automation
   rm ~/.local/bin/pa
   ```

   If `uv` was not installed when you ran the installer, use `python3 -m pip uninstall phrase-automation` instead of the `uv` line.
4. Remove the keyboard permission rule:

   ```bash
   sudo rm /etc/udev/rules.d/99-phrase-automation-input.rules
   sudo udevadm control --reload-rules
   ```

5. Delete `~/.config/phrase-automation` and the checkout.

System packages, your `input` and `uinput` group membership, lingering and `~/.local/bin/tmux-background-output` stay, because other programs may use them. To let GNOME add workspaces by itself again, run `gsettings reset org.gnome.mutter dynamic-workspaces`.

## Installer lifecycle

Run these commands from this checkout. The component IDs printed by discovery
are the same IDs used by the terminal menu and programmatic actions.

| Command | Behavior |
| --- | --- |
| `bash install.sh` | Open component selection on a terminal; use the default/config selection otherwise. |
| `bash install.sh --help` | Show accepted options (`-h` is equivalent). |
| `bash install.sh --list-components` | Print component IDs, labels and defaults. |
| `bash install.sh --default` | Apply default-on components. |
| `bash install.sh --all` | Apply every component. |
| `bash install.sh --select ID,...` | Apply exactly the named components. |
| `bash install.sh --reconfigure ID,...` | Reapply those components through the same install operations. |
| `bash install.sh --uninstall ID,...` | Run the selected removal operations. |
| `bash install.sh --detect` | Print `ID<TAB>installed` or `ID<TAB>absent`. |
| `bash install.sh --export-selection` | Print selection JSON without applying it. |

The shared interface also accepts `--config NAME` (an installation JSON name
or path) and `--auth` (explicit permission for authenticated component actions).
`--config=NAME`, `--select=ID,...`, `--reconfigure=ID,...`,
`--uninstall=ID,...` and `--configure-component=ID` are equivalent forms.
Advanced discovery is available through `--list-configurable-components`,
`--list-select-configure-components` and `--list-component-config-values`;
`--configure-component ID` opens an available nested screen. Atomic owners
return empty advanced listings and reject unavailable nested configuration.

Explicit `--select ""` selects no optional components; a defined mandatory core
or installation preflight still runs. `--uninstall ""` is a no-op. Unknown or
duplicate IDs, missing operands and conflicting modes reject before component
installation/removal. Help, discovery, detection and export perform no installation.
Cancelling the component menu performs no install/removal. Configuration screens
may save their own settings when explicitly accepted.

The shared terminal screen uses arrows to move, Space to toggle, Enter to
apply and `q`/Escape to cancel; installed components support `u` for removal.
A right-arrow detail action appears where the owner provides configuration.
Removal-only selections skip core installation.

The licensed `.installer-support/` package is generated by
`linux_installation_scripts_functions`; `manifest.json` records provenance and
SHA-256 hashes, and `LICENSE.md` retains the MIT grant. It is a shared library
subset, not an application checkout. The default bootstrap requires no private
download or sibling repository. Explicit `ISC_COMPONENT_LIB_DIR` /
`ISC_FUNCTIONS_DIR` overrides remain available for development and the old setup
chain. Regenerate support from its owner rather than editing copies. Bash and
Python 3 are needed for this library; project build/runtime requirements above
still apply.

The [MIT license](../LICENSE.md) grants reuse; the separate
[disclaimer](../DISCLAIMER.md) adds no permission restrictions. Input permissions,
private notes storage and optional account integrations retain their documented
requirements. Naming `key_logging` explicitly in `--select`/`--reconfigure`
retains explicit selection consent; broad selections retain confirmation.

For example, inspect IDs first, then use the same ID with either interface:

```bash
bash install.sh --list-components
bash install.sh --select sequence_overlay
bash install.sh --detect
bash install.sh --uninstall sequence_overlay
```
