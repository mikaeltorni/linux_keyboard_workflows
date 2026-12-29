"""Installer component contract tests for the phrase_automation repository."""

from __future__ import annotations

import subprocess
from pathlib import Path


def test_list_components_exposes_only_optional_features():
    """Core setup must not be deselectable from the component menu."""
    result = subprocess.run(
        ["bash", "install.sh", "--list-components"],
        check=True,
        cwd=Path(__file__).resolve().parents[1],
        text=True,
        capture_output=True,
    )
    component_ids = [line.split("\t", 1)[0] for line in result.stdout.splitlines()]

    assert component_ids == [
        "sequence_overlay",
        "sound_effects",
        "kitty_overlays",
        "notes_overlay",
        "deadline_notifications",
        "git_notes",
        "notes_auto_commit",
        "notes_auto_push",
        "notes_auto_pull",
        "name_transformer",
        "api_commands",
        "devbuild",
        "key_logging",
    ]
    assert "input_permissions" not in component_ids
    assert "user_setup" not in component_ids


def test_readonly_configurator_flags_bypass_core_install():
    """The nested-configurator contract flags must answer instantly and
    read-only: the master installer probes them to expose the git_notes
    repo-name edit field in its component menu, and any fall-through would
    run the full core install instead."""
    project_root = Path(__file__).resolve().parents[1]
    configurable = subprocess.run(
        ["bash", "install.sh", "--list-configurable-components"],
        check=True, cwd=project_root, text=True, capture_output=True,
    )
    assert configurable.stdout.split() == ["deadline_notifications", "git_notes"]

    values = subprocess.run(
        ["bash", "install.sh", "--list-component-config-values"],
        check=True, cwd=project_root, text=True, capture_output=True,
    )
    value_ids = [line.split("\t", 1)[0] for line in values.stdout.splitlines()]
    assert "git_notes" in value_ids

    select_configure = subprocess.run(
        ["bash", "install.sh", "--list-select-configure-components"],
        check=True, cwd=project_root, text=True, capture_output=True,
    )
    assert select_configure.stdout.split() == ["git_notes"]

    unknown = subprocess.run(
        ["bash", "install.sh", "--configure-component", "bogus_component"],
        cwd=project_root, text=True, capture_output=True, stdin=subprocess.DEVNULL,
    )
    assert unknown.returncode == 2
    assert "Installing Phrase Automation core" not in unknown.stdout


def test_git_notes_settings_prompt_only_saves_pending_name(tmp_path):
    """The phase-1.5 menu prompt must do no provisioning: it only validates
    and stores the typed name; GitHub/git work happens when the selection is
    applied (configure_git_notes), which reads pending_repo back."""
    project_root = Path(__file__).resolve().parents[1]
    config_file = tmp_path / "notes-git.conf"
    script = f"""
set -euo pipefail
source {project_root / 'install.sh'}
PA_NOTES_GIT_CONFIG={config_file}
run_as_target() {{ "$@"; }}
restart_phrase_automation_service() {{ :; }}
python3() {{ echo "provisioning must not run at prompt time" >&2; exit 9; }}
KBW_NOTES_REPO=owner/my-notes configure_git_notes_settings
grep -qxF pending_repo=owner/my-notes "$PA_NOTES_GIT_CONFIG"
! grep -q '^mode=git' "$PA_NOTES_GIT_CONFIG"
test "$(git_notes_status)" = "pending: owner/my-notes"
if KBW_NOTES_REPO='bad name!' configure_git_notes_settings; then exit 1; fi
"""

    subprocess.run(["bash", "-c", script], check=True, cwd=project_root)


def test_git_notes_components_have_required_dependencies_and_configurator():
    manifest = Path("installer/components.sh").read_text(encoding="utf-8")

    assert "git_notes|Git-backed notes storage" in manifest
    # select_configure makes SPACE-toggling git_notes open the repo-name
    # prompt immediately in every component menu.
    assert "|Notes|notes_overlay|configure_git_notes_settings|git_notes_status|select_configure" in manifest
    assert "notes_auto_commit" in manifest and "uninstall_notes_auto_commit|Notes|git_notes" in manifest
    assert "notes_auto_push" in manifest and "uninstall_notes_auto_push|Notes|git_notes,notes_auto_commit" in manifest
    assert "notes_auto_pull" in manifest and "uninstall_notes_auto_pull|Notes|git_notes" in manifest


def test_notes_auto_push_is_selected_by_default():
    """New notes installations select auto-push while existing state is separate."""
    manifest = Path("installer/components.sh").read_text(encoding="utf-8")

    assert "notes_auto_push|Automatically push notes commits|on|" in manifest


def test_deadline_notification_component_is_default_on_and_configurable():
    manifest = Path("installer/components.sh").read_text(encoding="utf-8")
    installer = Path("install.sh").read_text(encoding="utf-8")

    assert "deadline_notifications|Deadline notification overlay|on" in manifest
    assert "configure_deadline_notification_settings" in manifest
    assert "deadline_notification_status" in manifest
    assert "KBW_NOTIFICATION_RGB" in installer
    assert "KBW_NOTIFICATION_CORNER" in installer
    assert 'install_apt_packages "deadline notification sound" ffmpeg yaru-theme-sound' in installer


def test_notes_overlay_installs_git_and_reports_review_integrations():
    """A clean notes/review install must not assume local Git/Cursor/Qwen tools."""
    installer = Path("install.sh").read_text(encoding="utf-8")
    body = installer.split("configure_notes_overlay()", 1)[1].split("\n}", 1)[0]

    assert 'install_apt_packages "worktree code review" git' in body
    assert "command -v cursor" in body
    assert "command -v kitty-terminal-description" in body
    assert "fail closed" in body
    assert "Goal refinement" in body


def test_installer_displays_git_notes_privacy_warning():
    installer = Path("install.sh").read_text(encoding="utf-8")

    assert "Git-backed notes can push the text of your notes" in installer
    assert "\\033[31m" in installer


def test_key_logging_component_is_explicitly_opt_in_with_security_warning():
    """Sensitive key-event logging must never be selected by default."""
    manifest = Path("installer/components.sh").read_text(encoding="utf-8")
    installer = Path("install.sh").read_text(encoding="utf-8")

    assert "key_logging|Developer key-event logging" in manifest
    assert "|off|configure_key_logging|detect_key_logging|uninstall_key_logging" in manifest
    assert "KEY LOGGING SECURITY WARNING" in installer
    assert "developer purposes only" in installer
    assert "keys and typed sequence content" in installer
    assert "stored only on this machine" in installer
    assert "turn it off when debugging is complete" in installer
    assert "ENABLE KEY LOGGING" in installer


def test_notes_overlay_installer_provisions_vscode_cli():
    installer = Path("install.sh").read_text(encoding="utf-8")
    vscode_lib = Path("lib/vscode_install.sh").read_text(encoding="utf-8")

    assert "source \"$PROJECT_DIR/lib/vscode_install.sh\"" in installer
    assert "install_vscode_for_notes" in installer
    assert "detect_vscode_code" in vscode_lib
    assert "code.visualstudio.com" in vscode_lib


def test_devbuild_component_records_an_idempotent_runtime_flag(tmp_path):
    """Selecting devbuild must enable §d without installing unrelated state."""
    project_root = Path(__file__).resolve().parents[1]
    flags_file = tmp_path / "config" / "enabled_features"
    script = f"""
set -euo pipefail
source {project_root / 'install.sh'}
PA_FEATURE_FLAGS_DIR={flags_file.parent}
PA_FEATURE_FLAGS_FILE={flags_file}
run_as_target() {{ "$@"; }}
install_overlay_packages() {{ :; }}
_isc_mark_installed() {{ :; }}
dpkg() {{ return 0; }}
configure_devbuild
configure_devbuild
test "$(grep -cxF devbuild "$PA_FEATURE_FLAGS_FILE")" -eq 1
detect_devbuild
uninstall_devbuild
! detect_devbuild
"""

    subprocess.run(["bash", "-c", script], check=True, cwd=project_root)


def test_key_logging_can_be_enabled_and_disabled_through_component_cli(tmp_path):
    """The shared component CLI should persist both states and restart the service."""
    project_root = Path(__file__).resolve().parents[1]
    config_file = tmp_path / "config" / "key-logging.conf"
    restart_log = tmp_path / "restarts"
    script = f"""
set -euo pipefail
export XDG_STATE_HOME={tmp_path / 'state'}
source {project_root / 'install.sh'}
PA_KEY_LOGGING_CONFIG={config_file}
run_as_target() {{ "$@"; }}
restart_phrase_automation_service() {{ printf '%s\\n' restart >> {restart_log}; }}
run_optional_components --select key_logging
grep -qxF enabled=true "$PA_KEY_LOGGING_CONFIG"
component_main --uninstall key_logging
grep -qxF enabled=false "$PA_KEY_LOGGING_CONFIG"
test "$(wc -l < {restart_log})" -eq 2
"""

    subprocess.run(["bash", "-c", script], check=True, cwd=project_root)


def test_key_logging_rejects_unconfirmed_noninteractive_enable(tmp_path):
    """Broad unattended selections must not silently opt into key logging."""
    project_root = Path(__file__).resolve().parents[1]
    config_file = tmp_path / "config" / "key-logging.conf"
    script = f"""
set -euo pipefail
source {project_root / 'install.sh'}
PA_KEY_LOGGING_CONFIG={config_file}
run_as_target() {{ "$@"; }}
restart_phrase_automation_service() {{ :; }}
if configure_key_logging; then
  exit 1
fi
test ! -e "$PA_KEY_LOGGING_CONFIG"
"""

    subprocess.run(["bash", "-c", script], check=True, cwd=project_root)


def test_sync_feature_flags_without_receipts_keeps_existing_selection(tmp_path):
    """A receipt-less run must not blank-truncate the enabled-features file.

    An empty file disables every feature (unlike a missing file, which enables
    all), so a machine set up before receipt tracking must keep its selection.
    """
    project_root = Path(__file__).resolve().parents[1]
    flags_file = tmp_path / "config" / "enabled_features"
    flags_file.parent.mkdir(parents=True)
    flags_file.write_text("notes_overlay\nsequence_overlay\n", encoding="utf-8")
    receipts = tmp_path / "receipts"
    receipts.mkdir()
    script = f"""
set -euo pipefail
source {project_root / 'install.sh'}
PA_FEATURE_FLAGS_DIR={flags_file.parent}
PA_FEATURE_FLAGS_FILE={flags_file}
run_as_target() {{ "$@"; }}
_isc_receipt_dir() {{ printf '%s\\n' {receipts}; }}
sync_feature_flags
grep -qxF notes_overlay "$PA_FEATURE_FLAGS_FILE"
grep -qxF sequence_overlay "$PA_FEATURE_FLAGS_FILE"
touch {receipts}/notes_overlay
sync_feature_flags
grep -qxF notes_overlay "$PA_FEATURE_FLAGS_FILE"
! grep -qxF sequence_overlay "$PA_FEATURE_FLAGS_FILE"
"""

    subprocess.run(["bash", "-c", script], check=True, cwd=project_root)


def test_sync_feature_flags_on_a_fresh_machine_starts_from_nothing_enabled(tmp_path):
    """A fresh machine has no receipts *and* no flags file.

    The missing-file default means "every feature enabled", so leaving it
    absent makes a blank or partial install advertise optional features the
    user never installed and the runtime then calls helpers that do not exist.
    The receipt-less guard must therefore only protect an existing selection.
    """
    project_root = Path(__file__).resolve().parents[1]
    flags_file = tmp_path / "config" / "enabled_features"
    receipts = tmp_path / "receipts"
    receipts.mkdir()
    script = f"""
set -euo pipefail
source {project_root / 'install.sh'}
PA_FEATURE_FLAGS_DIR={flags_file.parent}
PA_FEATURE_FLAGS_FILE={flags_file}
run_as_target() {{ "$@"; }}
_isc_receipt_dir() {{ printf '%s\\n' {receipts}; }}
sync_feature_flags
test -f "$PA_FEATURE_FLAGS_FILE"
! test -s "$PA_FEATURE_FLAGS_FILE"
record_feature notes_overlay
grep -qxF notes_overlay "$PA_FEATURE_FLAGS_FILE"
! grep -qxF sound_effects "$PA_FEATURE_FLAGS_FILE"
"""

    subprocess.run(["bash", "-c", script], check=True, cwd=project_root)


def test_installer_runs_core_before_optional_dispatch():
    """Keep accepted core setup ahead of the shared optional plan.

    Parameters: none.
    Returns: None.
    """
    print('parameters=none')
    installer = Path("install.sh").read_text(encoding="utf-8")
    main = installer.split('main() {', 1)[1]
    assert main.index('isc_plan_install') < main.index('configure_core_setup')
    assert main.index('configure_core_setup') < main.index('apply_optional_plan')
    assert 'sync_feature_flags' in installer.split('apply_optional_plan() {', 1)[1].split('\n}', 1)[0]
    print(None)


def test_blank_default_install_skips_unsatisfiable_optional_components():
    """A fresh `--default` run must complete successfully.

    `notes_auto_push` is default-on but requires the default-off `git_notes`
    and `notes_auto_commit`. On a blank machine that requirement can never be
    met, and the shared framework must auto-skip the dependent rather than
    mark the run failed — a non-zero return here aborts `main()` under
    `set -euo pipefail` before `report_sudo_required`, so the user never sees
    the manual follow-up steps. This pins the guarantee end to end against the
    real manifest with every component installer stubbed out.
    """
    project_root = Path(__file__).resolve().parents[1]
    harness = """
    set -uo pipefail
    source ./install.sh
    _isc_is_installed() { return 1; }        # simulate a fresh machine
    _isc_mark_installed() { :; }
    isc_mark_installed() { :; }
    INSTALLED=()
    for entry in "${ISC_COMPONENTS[@]}"; do
      IFS='|' read -r id _desc _def cfg _rest <<<"$entry"
      eval "${cfg}() { INSTALLED+=(\\"${id}\\"); }"
    done
    _isc_run_selected "$(_isc_default_ids)"
    echo "RC=$?"
    printf 'INSTALLED=%s\\n' "${INSTALLED[*]:-}"
    """
    result = subprocess.run(
        ["bash", "-c", harness],
        cwd=project_root, text=True, capture_output=True,
    )
    assert "RC=0" in result.stdout, result.stdout + result.stderr

    installed = next(
        line.split("=", 1)[1].split()
        for line in result.stdout.splitlines()
        if line.startswith("INSTALLED=")
    )
    # The unsatisfiable dependent is skipped ...
    assert "notes_auto_push" not in installed
    assert "git_notes" not in installed
    # ... while every self-contained default still installs.
    for component in ("sequence_overlay", "notes_overlay", "name_transformer"):
        assert component in installed


def test_core_setup_checks_acc_before_input_packages_or_services(tmp_path):
    """Check core-only installation using the real ACC import preflight.
    Parameters: tmp_path - isolated target home and simulated ACC installation.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    root = Path(__file__).resolve().parents[1]
    script = """
    source ./install.sh
    export ACC_DIR="$1/missing-source-checkout"
    # Preserve the installer invocation while substituting external effects.
    target_home="$1"
    run_as_target() { env HOME="$target_home" "$@"; }
    prepare_native_tools() { echo native; }
    remove_legacy_speech_to_text_state() { echo migration; }
    configure_input_permissions() { echo permissions; }
    configure_user_setup() { echo service; }
    sync_feature_flags() { echo flags; }
    if isc_route_readonly_args --select ""; then exit $?; fi
    main --select ""
    """
    command = ["bash", "-c", script, "_", str(tmp_path)]
    missing = subprocess.run(command, cwd=root, text=True, capture_output=True)
    assert missing.returncode == 1
    assert "Install Linux Agent Command Center before Linux Keyboard Workflows" in missing.stderr
    effects = {"migration", "permissions", "service", "flags"}
    assert effects.isdisjoint(missing.stdout.splitlines()), missing.stdout

    installed_module = tmp_path / ".local/bin/worktree_behind.py"
    installed_module.parent.mkdir(parents=True)
    installed_module.write_text("compute_behind_count = object()\nWorktreeBehindCache = object()\n")
    installed = subprocess.run(command, cwd=root, text=True, capture_output=True)
    assert installed.returncode == 0, installed.stderr
    assert [line for line in installed.stdout.splitlines() if line in effects] == [
        "migration", "permissions", "service", "flags",
    ]
    print(None)


def test_overlay_installer_includes_cairo_signal_support_without_installing_packages(tmp_path):
    """Clean installs provide the Cairo context required by GTK draw callbacks."""
    project_root = Path(__file__).resolve().parents[1]
    script = f"""
set -euo pipefail
source '{project_root / 'install.sh'}'
install_apt_packages() {{ printf '%s\n' "$@"; }}
install_overlay_packages 'test overlay'
"""
    result = subprocess.run(["bash", "-c", script], cwd=project_root,
                            check=True, text=True, capture_output=True)
    assert "python3-gi-cairo" in result.stdout.splitlines()
    assert "gir1.2-gtk-3.0" in result.stdout.splitlines()


def test_kitty_component_provisions_clipboard_clone_dependencies_idempotently(tmp_path):
    """Exercise the selected Kitty component with isolated user files and stub packages.

    Parameters: tmp_path - clean home and package log directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    script = """
source ./install.sh
TARGET_HOME="$1"
PA_FEATURE_FLAGS_DIR="$TARGET_HOME/.config/phrase-automation"
PA_FEATURE_FLAGS_FILE="$PA_FEATURE_FLAGS_DIR/enabled_features"
run_as_target() { "$@"; }
_isc_mark_installed() { :; }
install_overlay_packages() { :; }
install_apt_packages() { shift; printf '%s\\n' "$@"; }
configure_kitty_overlays
configure_kitty_overlays
"""
    result = subprocess.run(
        ["bash", "-c", script, "test-installer", str(tmp_path)],
        cwd=Path(__file__).resolve().parents[1],
        check=True, capture_output=True, text=True,
    )
    for package in ("kitty", "git", "wl-clipboard", "xclip"):
        assert result.stdout.splitlines().count(package) == 2, package
    assert (tmp_path / ".config/phrase-automation/enabled_features").read_text() == "kitty_overlays\n"
    print(None)


def test_notes_component_provisions_job_indicator_dependencies(tmp_path):
    """Exercise notes dependency setup twice against a clean temporary home.

    Parameters: tmp_path - isolated user configuration directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    source = (Path(__file__).resolve().parents[1] / "install.sh").read_text()
    body = source.split("configure_notes_overlay() {", 1)[1].split("\n}", 1)[0]
    script = """
set -euo pipefail
TARGET_HOME="$1"
msg() { :; }
install_overlay_packages() { :; }
configure_notes_workspaces() { :; }
install_apt_packages() { shift; printf '%s\\n' "$@"; }
run_as_target() { "$@"; }
register_pa_feature() { :; }
configure_notes_overlay() {
""" + body.partition('  # Ctrl+E')[0] + """
}
configure_notes_overlay
configure_notes_overlay
"""
    result = subprocess.run(
        ["bash", "-c", script, "test-installer", str(tmp_path)],
        check=True, text=True, capture_output=True,
    )
    for package in ("gnome-shell-extension-appindicator",):
        assert result.stdout.splitlines().count(package) == 2, package
    print(None)


def install_pa(tmp_path, build):
    """Run the installer's native command step with a stand-in builder.

    Parameters: tmp_path - isolated home and project; build - builder script body.
    Returns: completed installer process.
    """
    print(f"tmp_path={tmp_path}, build={build}")
    root = Path(__file__).resolve().parents[1]
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "build_rust_tools.sh").write_text(build, encoding="utf-8")
    bin_dir = tmp_path / ".local" / "bin"
    bin_dir.mkdir(parents=True)
    (tmp_path / "old-pa").write_text("old release", encoding="utf-8")
    (bin_dir / "pa").symlink_to(tmp_path / "old-pa")
    script = """source ./install.sh
TARGET_HOME="$1"
PROJECT_DIR="$1"
run_as_target() { "$@"; }
prepare_native_tools && install_pa_command
"""
    result = subprocess.run(
        ["bash", "-c", script, "_", str(tmp_path)], cwd=root, text=True, capture_output=True
    )
    print(result)
    return result


def test_native_pa_replaces_the_old_link_without_changing_its_target(tmp_path):
    """Install the built program over the link of an earlier release.

    Parameters: tmp_path - isolated home and project.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result = install_pa(tmp_path, f"mkdir -p '{tmp_path}/dist'; echo native > '{tmp_path}/dist/pa'; echo '{tmp_path}/dist'\n")
    assert result.returncode == 0, result.stderr
    installed = tmp_path / ".local" / "bin" / "pa"
    assert not installed.is_symlink() and installed.stat().st_mode & 0o111
    assert installed.read_text() == "native\n"
    assert (tmp_path / "old-pa").read_text() == "old release"
    print(None)


def test_failed_native_build_leaves_the_installed_command(tmp_path):
    """Stop with a clear message and keep the earlier pa command.

    Parameters: tmp_path - isolated home and project.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result = install_pa(tmp_path, "exit 1\n")
    assert result.returncode == 1
    assert "native tools could not be built" in result.stdout
    assert (tmp_path / ".local" / "bin" / "pa").readlink() == tmp_path / "old-pa"
    print(None)


def test_failed_native_build_stops_install_before_any_change(tmp_path):
    """Run the whole install with a failing build and expect no later step.

    Parameters: tmp_path - isolated home and project.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    root = Path(__file__).resolve().parents[1]
    module = tmp_path / ".local/bin/worktree_behind.py"
    module.parent.mkdir(parents=True)
    module.write_text("compute_behind_count = object()\nWorktreeBehindCache = object()\n", encoding="utf-8")
    (tmp_path / "bin").mkdir()
    for name, body in (("cargo", "exit 101"), ("systemctl", "echo EFFECT")):
        (tmp_path / "bin" / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        (tmp_path / "bin" / name).chmod(0o755)
    script = """source ./install.sh
export ACC_DIR="$1/missing"
target_home="$1"
run_as_target() { env HOME="$target_home" PATH="$target_home/bin:$PATH" "$@"; }
install_native_linker() { :; }
remove_legacy_speech_to_text_state() { echo EFFECT; }
configure_input_permissions() { echo EFFECT; }
configure_user_setup() { echo EFFECT; }
apply_optional_plan() { echo EFFECT; }
if isc_route_readonly_args --select ""; then exit $?; fi
main --select ""
"""
    result = subprocess.run(
        ["bash", "-c", script, "_", str(tmp_path)], cwd=root, text=True, capture_output=True
    )
    assert result.returncode == 1, result.stderr
    assert "native tools could not be built" in result.stdout
    assert "EFFECT" not in result.stdout
    assert "Setup Complete" not in result.stdout
    print(None)


def remove_replaced(tmp_path, programs, restart):
    """Run the core setup with stand-ins and report the programs left in dist.

    Parameters: tmp_path - isolated project; programs - file names in dist; restart - restart exit code.
    Returns: completed installer process and the remaining file names.
    """
    print(f"tmp_path={tmp_path} programs={programs} restart={restart}")
    (tmp_path / "dist").mkdir()
    for name in programs:
        (tmp_path / "dist" / name).write_text("program", encoding="utf-8")
    script = f"""source ./install.sh
PROJECT_DIR="$1" build="$2"
prepare_native_tools() {{ [ -z "$build" ] || return 1; }}
remove_legacy_speech_to_text_state() {{ :; }}
configure_input_permissions() {{ :; }}
configure_user_setup() {{ :; }}
run_as_target() {{
  case "$1" in
    systemctl) echo "RESTART with $(ls "$PROJECT_DIR/dist" | wc -l)"; return {restart};;
    rm) "$@";;
  esac
}}
configure_core_setup"""
    result = subprocess.run(
        ["bash", "-c", script, "_", str(tmp_path), "" if restart is not None else "broken"],
        cwd=Path(__file__).resolve().parents[1], text=True, capture_output=True,
    )
    left = sorted(item.name for item in (tmp_path / "dist").iterdir())
    print((result, left))
    return result, left


REPLACED = ["kbw-date-phrase", "kbw-help", "kbw-shortcuts", "kbw-similar"]


def test_install_removes_replaced_programs_after_restarting_the_service(tmp_path):
    """The old service may start the programs until it restarts, so they go last.

    Parameters: tmp_path - isolated project.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result, left = remove_replaced(tmp_path, [*REPLACED, "pa"], 0)
    assert result.returncode == 0, result.stderr
    assert "RESTART with 5" in result.stdout
    assert left == ["pa"]
    print(None)


def test_install_keeps_replaced_programs_when_build_or_restart_fails(tmp_path):
    """A service still on the old code must keep every program it starts.

    Parameters: tmp_path - isolated projects.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    for name, restart, code in (("restart", 1, 0), ("build", None, 1)):
        (tmp_path / name).mkdir()
        result, left = remove_replaced(tmp_path / name, REPLACED, restart)
        assert (result.returncode, left) == (code, REPLACED), name
        assert ("RESTART" in result.stdout) == (name == "restart")
    print(None)


def test_install_without_replaced_programs_leaves_the_service_running(tmp_path):
    """An up-to-date checkout needs no restart.

    Parameters: tmp_path - isolated project.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result, left = remove_replaced(tmp_path, ["pa"], 0)
    assert result.returncode == 0, result.stderr
    assert "RESTART" not in result.stdout
    assert left == ["pa"]
    print(None)


def test_core_setup_forwards_acc_checkout_across_sudo(tmp_path):
    """Check the worktree dependency when sudo clears the environment.
    Parameters: tmp_path - isolated target home and ACC checkout.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    checkout = tmp_path / "custom ACC"
    module = checkout / "scripts/worktree_behind.py"
    module.parent.mkdir(parents=True)
    module.write_text("compute_behind_count = object()\nWorktreeBehindCache = object()\n")
    sudo = tmp_path / "sudo"
    sudo.write_text('#!/bin/sh\nshift 3\nexec env -i PATH="$PATH" "$@"\n')
    sudo.chmod(0o755)
    script = """
    export ACC_DIR="$1/custom ACC"
    source ./install.sh
    TARGET_HOME="$1"
    TARGET_USER="fixture-user"
    PATH="$1:$PATH"
    # Stop before real builds or installation.
    # Parameters: none. Returns: exits the fixture successfully.
    prepare_native_tools() { echo parameters=none >&2; echo native; echo 0 >&2; exit 0; }
    if isc_route_readonly_args --select ""; then exit $?; fi
    main --select ""
    """
    result = subprocess.run(
        ["bash", "-c", script, "_", str(tmp_path)],
        cwd=Path(__file__).resolve().parents[1], text=True, capture_output=True, timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "native" in result.stdout.splitlines()
    print(None)
