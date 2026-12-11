#!/usr/bin/env bash
# Launcher: double-click (macOS) or run in a terminal. Keeps the window open at the end.
cd "$(dirname "$0")" || exit 1
HB_PAUSE=1 exec bash ./tools/install.sh "$@"
