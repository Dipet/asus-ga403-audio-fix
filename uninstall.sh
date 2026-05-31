#!/usr/bin/env bash
# Remove the GA403 woofer-volume daemon and restore the woofers to 0 dB.
set -uo pipefail

bindir="$HOME/.local/bin"
unitdir="$HOME/.config/systemd/user"

systemctl --user disable --now asus-woofer-contour.service 2>/dev/null || true
rm -f "$unitdir/asus-woofer-contour.service" "$bindir/asus-woofer-contour.sh"
systemctl --user daemon-reload

# restore woofers to firmware default (0 dB == step 400)
amixer -c 2 sset 'AMP1 Speaker' 400 >/dev/null 2>&1 || true
amixer -c 2 sset 'AMP2 Speaker' 400 >/dev/null 2>&1 || true

echo "Removed. Woofers reset to 0 dB."
