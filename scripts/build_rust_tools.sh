#!/usr/bin/env bash
# build_rust_tools.sh — Build the native command-line tools into dist/.
#
# Usage: bash scripts/build_rust_tools.sh
#   Uses cargo from PATH or ~/.cargo. When neither exists, a checksum-pinned
#   rustup adds a minimal toolchain under ~/.cargo and ~/.rustup, without root.
#   Diagnostics go to stderr; the last stdout line is the output directory.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST_DIR="$REPO_ROOT/dist"
MANIFEST="$REPO_ROOT/rust/Cargo.toml"
RUSTUP_INIT_VERSION=1.29.3
RUSTUP_INIT_TARGET=x86_64-unknown-linux-gnu
RUSTUP_INIT_SHA256=b1c8cb14e30889e7e2999e6b69e62d9e9b9ffc0f4df8180564d306d9680e6c55
RUSTUP_INIT_URL="https://static.rust-lang.org/rustup/archive/$RUSTUP_INIT_VERSION/$RUSTUP_INIT_TARGET/rustup-init"

# Write one diagnostic line.
# Parameters: $* - message. Returns: zero.
log() { printf '[build_rust_tools] %s\n' "$*" >&2; }

# Install a minimal Rust toolchain for the current user from the pinned rustup.
# Parameters: none. Returns: zero after installation; exits nonzero on any download,
# checksum or setup failure.
bootstrap_rust() {
  local installer
  if [ "$(uname -m)" != x86_64 ]; then
    log "ERROR: cargo is missing and the pinned rustup is only for x86_64. Install Rust, then rerun."
    return 1
  fi
  log "cargo not found; installing a minimal Rust toolchain for $USER"
  installer="$(mktemp)"
  if ! curl --proto '=https' --tlsv1.2 -fsSL "$RUSTUP_INIT_URL" -o "$installer" ||
    ! printf '%s  %s\n' "$RUSTUP_INIT_SHA256" "$installer" | sha256sum -c - >&2; then
    rm -f "$installer"
    log "ERROR: could not download a verified rustup"
    return 1
  fi
  chmod u+x "$installer"
  # rustup-init chooses its behavior from its own file name.
  mv "$installer" "$installer-rustup-init"
  installer="$installer-rustup-init"
  "$installer" -y --profile minimal --default-toolchain stable --no-modify-path >&2 || {
    rm -f "$installer"
    return 1
  }
  rm -f "$installer"
}

# Build every tool and publish each one with an atomic rename, so a running copy
# is never overwritten.
# Parameters: none. Returns: zero after printing the output directory.
main() {
  local binary mode
  if ! command -v cc >/dev/null 2>&1; then
    log "ERROR: a C linker is missing. Install it with: sudo apt install gcc libc6-dev"
    return 1
  fi
  export PATH="$PATH:${CARGO_HOME:-$HOME/.cargo}/bin"
  command -v cargo >/dev/null 2>&1 || bootstrap_rust
  cargo build --release --locked --workspace --manifest-path "$MANIFEST" --target-dir "$REPO_ROOT/rust/target" >&2
  mkdir -p "$DIST_DIR"
  for binary in pa kitty-launcher kitty-clipboard-clone kbw-setup kbw-job-indicator libkeyboard_workflows.so libkeyboard_review.so; do
    install -m 0755 "$REPO_ROOT/rust/target/release/$binary" "$DIST_DIR/.$binary.new"
    mv -f "$DIST_DIR/.$binary.new" "$DIST_DIR/$binary"
  done
  # The launcher chooses its mode from the name it is started by.
  for mode in single multi split; do
    ln -sfn kitty-launcher "$DIST_DIR/kitty-$mode-launcher"
  done
  printf '%s\n' "$DIST_DIR"
}

main
