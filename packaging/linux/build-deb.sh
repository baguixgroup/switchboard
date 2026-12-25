#!/usr/bin/env bash
# Build tiwizi_<version>_<arch>.deb for Raspberry Pi OS / Debian / Ubuntu (Python included).
#   bash packaging/linux/build-deb.sh
# The package needs the newest glibc any bundled program or library needs, and says so in its Depends line.
# The C++ runtime comes from the computer it's installed on, so release builds made on Debian 13 Trixie run on
# Ubuntu 22.04, Debian 12 / Raspberry Pi OS Bookworm and newer. Needs: uv or Python 3.11+, dpkg-deb, readelf.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
PYVER="${PYVER:-3.13}"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' switchboard/__init__.py)"
ARCH="$(dpkg --print-architecture)"
VENV="build/venv-linux-$ARCH"

UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
if [ -x "$UV" ]; then
  [ -x "$VENV/bin/python" ] || "$UV" venv -q -p "$PYVER" "$VENV"
  VIRTUAL_ENV="$VENV" "$UV" pip install -q ".[documents,voice]" "pyinstaller>=6.10"
else
  [ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
  "$VENV/bin/pip" install -q --upgrade pip
  "$VENV/bin/pip" install -q ".[documents,voice]" "pyinstaller>=6.10"
fi
"$VENV/bin/pyinstaller" --noconfirm --clean --log-level WARN --distpath dist --workpath build/pyinstaller packaging/switchboard.spec

PKG="build/deb/switchboard_${VERSION}_${ARCH}"
rm -rf "$PKG"
mkdir -p "$PKG/DEBIAN" "$PKG/opt" "$PKG/usr/bin"
cp -a dist/switchboard "$PKG/opt/switchboard"
ln -s /opt/switchboard/switchboard "$PKG/usr/bin/switchboard"
ln -s /opt/switchboard/tiwizi "$PKG/usr/bin/tiwizi"
ln -s /opt/switchboard/tazrivo "$PKG/usr/bin/tazrivo"   # earlier name
SIZE="$(du -sk "$PKG/opt" | cut -f1)"
# apt then refuses an older system with a clear message, instead of the app failing to start.
GLIBC="$( { find "$PKG/opt" -type f -exec readelf -V --wide {} + 2>/dev/null || true; } \
  | grep -o 'Name: GLIBC_[0-9][0-9.]*' | sed 's/.*GLIBC_//' | sort -V | tail -1 || true)"
cat > "$PKG/DEBIAN/control" <<EOF
Package: switchboard
Version: $VERSION
Architecture: $ARCH
Maintainer: Tiwizi <noreply@switchboard.local>
Installed-Size: $SIZE
Depends: libc6${GLIBC:+ (>= $GLIBC)}, libgcc-s1, libstdc++6
Recommends: git, rsync, openssh-client, espeak-ng
Section: utils
Priority: optional
Homepage: https://github.com/baguixgroup/switchboard
Description: Tiwizi - one control plane for your AI models, credits, tools and machines
 Runs the Tiwizi hub (dashboard, router, credit ledger) or an agent that
 connects this computer to your hub. Python is included.
EOF
cat > "$PKG/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
  U="${SUDO_USER:-}"
  echo
  echo "Tiwizi is installed. Set it up as your normal user (not root):"
  echo "    tiwizi setup"
  echo "It asks whether this computer is your hub or connects to one, then starts by itself at boot."
  if [ -n "$U" ] && command -v loginctl >/dev/null 2>&1; then
    loginctl enable-linger "$U" 2>/dev/null || true  # keep it running when nobody is logged in
  fi
  # Already set up (upgrade): restart the user's service so it runs the new version.
  if [ -n "$U" ] && [ -d "/home/$U/.config/systemd/user" ]; then
    for s in switchboard-hub switchboard-agent; do
      if [ -f "/home/$U/.config/systemd/user/$s.service" ]; then
        su - "$U" -c "XDG_RUNTIME_DIR=/run/user/\$(id -u) systemctl --user restart $s" 2>/dev/null || true
      fi
    done
  fi
fi
EOF
chmod 0755 "$PKG/DEBIAN/postinst"
mkdir -p dist
dpkg-deb --build --root-owner-group "$PKG" "dist/tiwizi_${VERSION}_${ARCH}.deb" >/dev/null
echo "Built dist/tiwizi_${VERSION}_${ARCH}.deb (needs glibc ${GLIBC:-unknown} or newer)"
