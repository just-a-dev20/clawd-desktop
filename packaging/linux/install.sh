#!/usr/bin/env sh
# Install Clawd for the current user (no root needed):
#   ~/.local/share/clawd-desktop/   the app
#   ~/.local/bin/clawd              launcher
#   an application-menu entry
#
#   ./install.sh               install or update
#   ./install.sh --autostart   also start Clawd when you log in
#   ./install.sh --uninstall   remove all of the above
set -e
here=$(cd "$(dirname "$0")" && pwd)
data="${XDG_DATA_HOME:-$HOME/.local/share}"
dest="$data/clawd-desktop"
bin="$HOME/.local/bin"
menu="$data/applications/clawd.desktop"
autostart="${XDG_CONFIG_HOME:-$HOME/.config}/autostart/clawd.desktop"

if [ "$1" = "--uninstall" ]; then
  pkill -x -u "$(id -u)" clawd 2>/dev/null || true
  rm -rf "$dest"
  rm -f "$bin/clawd" "$menu" "$autostart"
  echo "Clawd removed."
  exit 0
fi

pkill -x -u "$(id -u)" clawd 2>/dev/null || true
rm -rf "$dest"
mkdir -p "$dest" "$bin" "$(dirname "$menu")"
cp -R "$here/clawd/." "$dest/"
cp "$here/icon.png" "$dest/icon.png"
ln -sf "$dest/clawd" "$bin/clawd"

cat >"$menu" <<EOF
[Desktop Entry]
Type=Application
Name=Clawd
Comment=Desktop pet that types while T3 Code threads work
Exec="$dest/clawd"
Icon=$dest/icon.png
Terminal=false
Categories=Utility;
EOF

if [ "$1" = "--autostart" ]; then
  mkdir -p "$(dirname "$autostart")"
  cp "$menu" "$autostart"
fi

echo "Clawd installed to $dest. Start it from your app menu or run: $bin/clawd"
