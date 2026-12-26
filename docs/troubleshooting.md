# Troubleshoot Linux Keyboard Workflows

[Back to the README](../README.md)

Start with these two commands. They change nothing:

```bash
systemctl --user status phrase-automation-tmux   # is the background service running?
bash install.sh --detect                         # which optional components are installed?
```

The log is `.log/phrase_automation.log` in the checkout. The service start-up log is `.log/phrase_automation_runner.log`.

| Problem | What to do |
| --- | --- |
| The installer stops at the Agent Command Center check | Install [Linux Agent Command Center](https://github.com/mikaeltorni/linux_agent_command_center) first. If its checkout is not in `~/projects/linux_agent_command_center`, run `ACC_DIR=/path/to/checkout bash install.sh`. |
| The installer lists skipped steps | Those steps need root. Run `sudo bash install.sh`, then log out and back in. See [what needs sudo](installation.md#what-needs-sudo). |
| Nothing happens when you press `§` | Check the service status. If the log says `/dev/uinput` is not writable, run the `sudo` command it prints, log out and back in, then restart the service. |
| Shortcuts work but no overlay appears | Check that `sequence_overlay` is installed and that `KBW_DISABLE_OVERLAY` is not set. The overlay needs the GTK packages listed in [system packages by component](installation.md#system-packages-by-component). |
| `pa: command not found` | Check that `~/.local/bin` is in your `PATH`, then open a new terminal. |
| `§ac` says there is no key | Put `OPENROUTER_API_KEY=your-key` in `.env` in the checkout and restart the service. |
| A changed setting has no effect | Restart the service. Check that service settings are in `~/.config/phrase-automation/env`; the service does not read `~/.bashrc`. |
| The service did not update itself | It skips the update when the checkout has uncommitted changes, is not on a branch, or has no network. Commit or remove your changes, then restart. |
| Code review opens on the wrong monitor | Set `KBW_REVIEW_MONITOR` to `vertical` or `primary` in `~/.config/phrase-automation/env` and restart the service. |
| `Enter` or `E` in code review does not open an editor | Install `grok-build` (preferred) or `cursor` on `PATH`. The installer does not install either. |
| A native library or launcher is missing | Run `bash scripts/build_rust_tools.sh` with Rust and a C linker, or rerun `bash install.sh --default`; keep the generated `dist/` artifacts and launcher symlinks. |
| `pa fast-archive*` reports that `7z` is missing | Run `sudo bash install.sh --default` to apply missing-package installation. A non-root run continues and reports the manual sudo step. If `p7zip-full` is already installed but `7z` is absent from the target user's `PATH`, follow the warning to fix the PATH or package installation; the installer does not reinstall it blindly. |

Restart the service with:

```bash
systemctl --user restart phrase-automation-tmux
```

For more detail in the log, add `KBW_DEBUG=1` to `~/.config/phrase-automation/env` and restart. Remove it when you are done. This is separate from the `key_logging` component, which records what you type.
