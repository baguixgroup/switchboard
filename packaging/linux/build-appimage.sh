#!/usr/bin/env bash
# Build Tiwizi-<version>-<arch>.AppImage: one file that runs on Linux without apt (Fedora, Arch, openSUSE...).
#   bash packaging/linux/build-deb.sh && bash packaging/linux/build-appimage.sh
# It packs the same program folder as the .deb (dist/switchboard), so it needs the same glibc or newer.
# Needs: curl, file, and network access to github.com for appimagetool and the AppImage runtime it adds.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' switchboard/__init__.py)"
case "$(uname -m)" in
  x86_64|amd64) ARCH=x86_64 ;;
  aarch64|arm64) ARCH=aarch64 ;;
  *) echo "No AppImage tools for $(uname -m)." >&2; exit 1 ;;
esac
[ -x dist/switchboard/tiwizi ] || { echo "Run packaging/linux/build-deb.sh first." >&2; exit 1; }
command -v file >/dev/null || { echo "appimagetool needs the file command (apt install file)." >&2; exit 1; }

APPDIR=build/appimage/Tiwizi.AppDir
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib"
cp -a dist/switchboard "$APPDIR/usr/lib/tiwizi"
# Start the program by its own path, so `tiwizi quit` can tell Tiwizi apart from other AppImages.
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/tiwizi/tiwizi" "$@"
EOF
chmod 0755 "$APPDIR/AppRun"
cat > "$APPDIR/tiwizi.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Tiwizi
Comment=Your AI. Working together.
Exec=tiwizi
Icon=tiwizi
Terminal=false
Categories=Utility;
X-AppImage-Version=$VERSION
EOF
cp switchboard/web/static/icon-512.png "$APPDIR/tiwizi.png"
ln -s tiwizi.png "$APPDIR/.DirIcon"

TOOL="build/appimagetool-$ARCH.AppImage"
if [ ! -x "$TOOL" ]; then
  curl -fsSL -o "$TOOL" "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$ARCH.AppImage"
  chmod +x "$TOOL"
fi
mkdir -p dist
OUT="dist/Tiwizi-$VERSION-$ARCH.AppImage"
# Build containers have no FUSE, so appimagetool unpacks itself and runs from there.
ARCH="$ARCH" APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream "$APPDIR" "$OUT" >/dev/null
echo "Built $OUT"
