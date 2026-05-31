#!/usr/bin/env bash
# Install the GA403 woofer-volume daemon as a user service. No root required.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
bindir="$HOME/.local/bin"
unitdir="$HOME/.config/systemd/user"

echo "Installing woofer-contour daemon..."
mkdir -p "$bindir" "$unitdir"
install -m 0755 "$here/asus-woofer-contour.sh" "$bindir/asus-woofer-contour.sh"
install -m 0644 "$here/asus-woofer-contour.service" "$unitdir/asus-woofer-contour.service"

systemctl --user daemon-reload
systemctl --user enable --now asus-woofer-contour.service

echo
echo "Done. Service status:"
systemctl --user --no-pager --lines=0 status asus-woofer-contour.service || true
echo
echo "Tune OFFSET_DB / SLOPE in $bindir/asus-woofer-contour.sh,"
echo "then: systemctl --user restart asus-woofer-contour"
