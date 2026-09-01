#!/usr/bin/env bash
# install_watcher.sh — Install the dc-comics background watcher (Linux/systemd)
#
# Creates three systemd user units that together watch input/ for new files
# and trigger the OpenCode orchestrator 10 minutes after the last arrival.
#
# Usage:
#   bash scripts/install_watcher.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

# Load INPUT_DIR and LOGS_DIR from config.py
INPUT_DIR=$(python3 -c "import sys; sys.path.insert(0,'$PROJECT_DIR'); import config; print(config.INPUT_DIR)")
LOGS_DIR=$(python3 -c "import sys; sys.path.insert(0,'$PROJECT_DIR'); import config; print(config.LOGS_DIR)")

SYSTEMD_USER_DIR="$HOME/.config/systemd/user"
WATCHER_SRC="$PROJECT_DIR/watcher"

echo "==> Installing dc-comics background watcher"
echo "    Project dir : $PROJECT_DIR"
echo "    Input dir   : $INPUT_DIR"
echo "    Logs dir    : $LOGS_DIR"

# Ensure systemd user dir exists
mkdir -p "$SYSTEMD_USER_DIR"
mkdir -p "$LOGS_DIR"

# Install and substitute placeholders in each unit file
for unit in dc-comics-watcher.path dc-comics-reset.service dc-comics-delay.timer dc-comics-process.service; do
    sed \
        -e "s|__PROJECT_DIR__|$PROJECT_DIR|g" \
        -e "s|__INPUT_DIR__|$INPUT_DIR|g" \
        -e "s|__LOGS_DIR__|$LOGS_DIR|g" \
        "$WATCHER_SRC/$unit" > "$SYSTEMD_USER_DIR/$unit"
    echo "    Installed   : $SYSTEMD_USER_DIR/$unit"
done

# Reload and enable
systemctl --user daemon-reload

# The .path unit starts the .timer (not the .service directly)
# The .timer then starts the .service after the delay
systemctl --user enable --now dc-comics-watcher.path
systemctl --user enable dc-comics-reset.service
systemctl --user enable dc-comics-delay.timer
systemctl --user enable dc-comics-process.service

echo ""
echo "==> Watcher active. Status:"
systemctl --user status dc-comics-watcher.path --no-pager
echo ""
echo "    To disable : bash scripts/uninstall_watcher.sh"
echo "    To check   : systemctl --user status dc-comics-watcher.path"
echo "    Live log   : tail -f $LOGS_DIR/watcher.log"
