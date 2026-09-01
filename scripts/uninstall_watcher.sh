#!/usr/bin/env bash
# uninstall_watcher.sh — Remove the dc-comics background watcher
#
# Usage:
#   bash scripts/uninstall_watcher.sh

set -euo pipefail

SYSTEMD_USER_DIR="$HOME/.config/systemd/user"
UNITS=(dc-comics-watcher.path dc-comics-reset.service dc-comics-delay.timer dc-comics-process.service)

echo "==> Removing dc-comics background watcher"

for unit in "${UNITS[@]}"; do
    if systemctl --user is-active "$unit" &>/dev/null; then
        systemctl --user stop "$unit"
        echo "    Stopped  : $unit"
    fi
    if systemctl --user is-enabled "$unit" &>/dev/null; then
        systemctl --user disable "$unit"
        echo "    Disabled : $unit"
    fi
    if [[ -f "$SYSTEMD_USER_DIR/$unit" ]]; then
        rm "$SYSTEMD_USER_DIR/$unit"
        echo "    Removed  : $SYSTEMD_USER_DIR/$unit"
    fi
done

systemctl --user daemon-reload

echo ""
echo "==> Watcher removed. Run 'bash scripts/install_watcher.sh' to re-enable."
