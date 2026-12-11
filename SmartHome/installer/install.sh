#!/usr/bin/env bash
# Hearth-Berry: compile the Arduino Mega sensor program and upload it (Linux and macOS).
#
# What it does, all inside this bundle folder (nothing is installed system-wide):
#   1. downloads the official arduino-cli @@CLI_VERSION@@ and checks its SHA-256 against the
#      value written below (pinned from the official release checksum file);
#   2. installs the pinned Arduino AVR core and libraries into .arduino/ next to this file;
#   3. compiles SmartHome/ for the Arduino Mega 2560;
#   4. lists the serial ports, lets you choose the board and uploads after you confirm.
# Inputs: SmartHome/ (with Secrets.h), the USB-connected board, an internet connection.
# Options: --compile-only (no upload), --port PORT (skip the port menu), --yes (no confirmation).
# Side effects: about 450 MB in .arduino/; uploading replaces the program on the board and
# resets it. Delete the whole folder to remove everything. Compatible with bash 3.2 (macOS).
set -u
set -f

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TOOLS="$ROOT/.arduino"
CLI="$TOOLS/bin/arduino-cli"
SKETCH="$ROOT/SmartHome"
BUILD="$TOOLS/build"
FQBN="arduino:avr:mega"
CLI_VERSION="@@CLI_VERSION@@"
AVR_CORE="@@AVR_CORE@@"
export ARDUINO_DIRECTORIES_DATA="$TOOLS/data"
export ARDUINO_DIRECTORIES_DOWNLOADS="$TOOLS/downloads"
export ARDUINO_DIRECTORIES_USER="$TOOLS/user"
export ARDUINO_UPDATER_ENABLE_NOTIFICATION=false

COMPILE_ONLY=0
PORT=""
ASSUME_YES=0
while [ $# -gt 0 ]; do
  case "$1" in
    --compile-only) COMPILE_ONLY=1 ;;
    --port) shift; PORT="${1:-}" ;;
    --yes) ASSUME_YES=1 ;;
    *) printf '%s\n' "@@USAGE@@: install.sh [--compile-only] [--port PORT] [--yes]"; exit 2 ;;
  esac
  shift
done

finish() {
  if [ "${HB_PAUSE:-0}" = 1 ] && [ -t 0 ]; then
    printf '\n%s' "@@PRESS_ENTER@@"
    read -r _ || true
  fi
}
step() { printf '\n== %s\n' "$*"; }
fail() {
  printf '\n%s %s\n' "@@ERROR@@" "$*" >&2
  finish
  exit 1
}

step "@@STEP_CHECK@@"
case "$(uname -s)" in
  Linux) OS_NAME=Linux ;;
  Darwin) OS_NAME=macOS ;;
  *) fail "@@UNSUPPORTED_OS@@" ;;
esac
case "$(uname -m)" in
  x86_64|amd64) ARCH=64bit ;;
  aarch64|arm64) ARCH=ARM64 ;;
  armv7l) ARCH=ARMv7 ;;
  armv6l) ARCH=ARMv6 ;;
  i386|i686) ARCH=32bit ;;
  *) fail "@@UNSUPPORTED_OS@@ ($(uname -m))" ;;
esac
[ -f "$SKETCH/SmartHome.ino" ] || fail "@@NO_SKETCH@@"
[ -f "$SKETCH/Secrets.h" ] || fail "@@NO_SECRETS@@"

ASSET="arduino-cli_${CLI_VERSION}_${OS_NAME}_${ARCH}.tar.gz"
case "$ASSET" in
@@SHELL_CHECKSUMS@@
  *) fail "@@UNSUPPORTED_OS@@ ($ASSET)" ;;
esac

if [ ! -x "$CLI" ]; then
  step "@@STEP_DOWNLOAD@@"
  mkdir -p "$TOOLS/bin" "$TOOLS/downloads" || fail "@@NO_WRITE@@"
  ARCHIVE="$TOOLS/downloads/$ASSET"
  URL="https://downloads.arduino.cc/arduino-cli/$ASSET"
  if command -v curl >/dev/null 2>&1; then
    curl -fL --retry 3 -o "$ARCHIVE" "$URL" || fail "@@DOWNLOAD_FAILED@@"
  elif command -v wget >/dev/null 2>&1; then
    wget -O "$ARCHIVE" "$URL" || fail "@@DOWNLOAD_FAILED@@"
  else
    fail "@@NO_DOWNLOADER@@"
  fi
  if command -v sha256sum >/dev/null 2>&1; then
    ACTUAL="$(sha256sum "$ARCHIVE" | cut -d' ' -f1)"
  else
    ACTUAL="$(shasum -a 256 "$ARCHIVE" | cut -d' ' -f1)"
  fi
  if [ "$ACTUAL" != "$EXPECTED" ]; then
    rm -f "$ARCHIVE"
    fail "@@BAD_CHECKSUM@@"
  fi
  tar -xzf "$ARCHIVE" -C "$TOOLS/bin" arduino-cli || fail "@@DOWNLOAD_FAILED@@"
  chmod +x "$CLI"
fi

step "@@STEP_CORE@@"
"$CLI" core update-index || fail "@@INDEX_FAILED@@"
"$CLI" core install "arduino:avr@$AVR_CORE" || fail "@@CORE_FAILED@@"
"$CLI" lib update-index || fail "@@INDEX_FAILED@@"
"$CLI" lib install --no-deps @@SHELL_LIBRARIES@@ || fail "@@CORE_FAILED@@"

step "@@STEP_COMPILE@@"
mkdir -p "$BUILD"
"$CLI" compile --fqbn "$FQBN" --build-path "$BUILD" "$SKETCH" || fail "@@COMPILE_FAILED@@"
printf '%s\n' "@@COMPILE_OK@@"

if [ "$COMPILE_ONLY" = 1 ]; then
  printf '\n%s\n' "@@DONE_COMPILE_ONLY@@"
  finish
  exit 0
fi

step "@@STEP_PORT@@"
if [ -z "$PORT" ]; then
  PORTS=()
  MEGA=""
  while IFS= read -r LINE; do
    set -- $LINE
    [ "${2:-}" = "serial" ] || continue
    case "$1" in *Bluetooth*|*debug-console*|/dev/ttyS[0-9]*) continue ;; esac
    PORTS+=("$1")
    printf '  %s) %s\n' "${#PORTS[@]}" "$LINE"
    case "$LINE" in *"$FQBN"*) if [ -z "$MEGA" ]; then MEGA="${#PORTS[@]}"; else MEGA="many"; fi ;; esac
  done < <("$CLI" board list 2>/dev/null | tail -n +2)
  [ "${#PORTS[@]}" -gt 0 ] || fail "@@NO_PORTS@@"
  DEFAULT=""
  case "$MEGA" in ""|many) ;; *) DEFAULT="$MEGA" ;; esac
  if [ -z "$DEFAULT" ] && [ "${#PORTS[@]}" -eq 1 ]; then DEFAULT=1; fi
  if [ -n "$DEFAULT" ]; then
    printf '%s [%s]: ' "@@CHOOSE_PORT@@" "$DEFAULT"
  else
    printf '%s: ' "@@CHOOSE_PORT@@"
  fi
  read -r CHOICE || CHOICE=""
  [ -n "$CHOICE" ] || CHOICE="$DEFAULT"
  case "$CHOICE" in ''|*[!0-9]*) fail "@@BAD_CHOICE@@" ;; esac
  [ "$CHOICE" -ge 1 ] && [ "$CHOICE" -le "${#PORTS[@]}" ] || fail "@@BAD_CHOICE@@"
  PORT="${PORTS[$((CHOICE - 1))]}"
fi
printf '%s %s\n' "@@PORT_CHOSEN@@" "$PORT"
if [ "$OS_NAME" = Linux ] && [ -e "$PORT" ] && [ ! -w "$PORT" ]; then
  GROUP="$(stat -c %G "$PORT" 2>/dev/null || echo dialout)"
  case "$GROUP" in
    dialout|uucp|plugdev) ;;
    *) printf '\n%s %s\n' "@@PERM_UNKNOWN@@" "$GROUP"; finish; exit 1 ;;
  esac
  printf '\n%s\n\n%s\n\n    sudo usermod -aG %s %s\n\n' "@@NO_PERMISSION@@" "@@PERM_STEP1@@" "$GROUP" "$(id -un)"
  printf '%s\n\n    newgrp %s\n    bash Install-Arduino.sh\n\n' "@@PERM_STEP2@@" "$GROUP"
  printf '%s\n\n%s %s\n' "@@PERM_FALLBACK@@" "@@PERM_CHECK@@" "$GROUP"
  finish
  exit 1
fi

if [ "$ASSUME_YES" != 1 ]; then
  printf '\n%s\n%s [y/N]: ' "@@UPLOAD_WARNING@@" "@@CONFIRM@@"
  read -r ANSWER || ANSWER=""
  case "$ANSWER" in y|Y|yes|YES|d|D|da|DA) ;; *) printf '%s\n' "@@CANCELLED@@"; finish; exit 0 ;; esac
fi

step "@@STEP_UPLOAD@@"
"$CLI" upload --fqbn "$FQBN" --input-dir "$BUILD" -p "$PORT" "$SKETCH" || fail "@@UPLOAD_FAILED@@"
printf '\n%s\n' "@@DONE@@"
finish
