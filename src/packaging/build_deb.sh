#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Build the z300-sane .deb (run inside Ubuntu/Kubuntu or the WSL build distro).
# Output: F:\Scanner\dist\z300-sane_<ver>_<arch>.deb  (plus a source tarball)
set -euo pipefail
VER=1.1.0
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$HERE/../driver"
DIST="$HERE/../../dist"
ARCH="$(dpkg --print-architecture)"
MA="$(dpkg-architecture -qDEB_HOST_MULTIARCH 2>/dev/null || gcc -print-multiarch)"
PKG="z300-sane_${VER}_${ARCH}"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

make -C "$SRC" clean all >/dev/null

R="$STAGE/$PKG"
install -d "$R/DEBIAN" "$R/usr/lib/$MA/sane" "$R/etc/sane.d/dll.d" "$R/usr/lib/udev/rules.d" \
           "$R/usr/bin" "$R/usr/share/doc/z300-sane"
install -m 0644 "$SRC/libsane-z300.so.1" "$R/usr/lib/$MA/sane/libsane-z300.so.1"
ln -s libsane-z300.so.1 "$R/usr/lib/$MA/sane/libsane-z300.so"
install -m 0755 "$SRC/z300-scan" "$R/usr/bin/z300-scan"
echo "z300" > "$R/etc/sane.d/dll.d/z300"
chmod 0644 "$R/etc/sane.d/dll.d/z300"
install -m 0644 "$HERE/65-plustek-z300.rules" "$R/usr/lib/udev/rules.d/65-plustek-z300.rules"
install -m 0644 "$HERE/README.txt" "$R/usr/share/doc/z300-sane/README.txt"
strip --strip-unneeded "$R/usr/lib/$MA/sane/libsane-z300.so.1" "$R/usr/bin/z300-scan"

# Photo scanning app (Qt)
GUI="$HERE/../gui"
install -d "$R/usr/share/applications" "$R/usr/share/icons/hicolor/scalable/apps"
install -m 0755 "$GUI/z300_photo.py" "$R/usr/bin/z300-photo"
install -m 0644 "$GUI/z300-photo.desktop" "$R/usr/share/applications/z300-photo.desktop"
install -m 0644 "$GUI/z300-photo.svg" "$R/usr/share/icons/hicolor/scalable/apps/z300-photo.svg"

cat > "$R/DEBIAN/control" <<EOF
Package: z300-sane
Version: $VER
Section: graphics
Priority: optional
Architecture: $ARCH
Depends: libc6, libusb-1.0-0, python3, python3-pyqt5
Recommends: libsane1 | libsane1t64, sane-utils
Maintainer: Z300 Linux driver <noreply@localhost>
Description: SANE backend for the Plustek ePhoto Z300 photo scanner
 Driver for the Plustek ePhoto Z300 sheet-fed photo scanner (USB 07b3:143d).
 Includes the photo scanning app "Z300 Foto-Scanner" (z300-photo), the SANE
 backend "z300" (works with Skanlite, simple-scan, GIMP, scanimage), a udev
 rule for non-root access and the command line tool z300-scan.
 Supports 300 and 600 dpi colour/gray with automatic cropping.
EOF
echo "/etc/sane.d/dll.d/z300" > "$R/DEBIAN/conffiles"

cat > "$R/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q /usr/share/icons/hicolor 2>/dev/null || true
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q 2>/dev/null || true
if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules 2>/dev/null || true
    udevadm trigger --subsystem-match=usb --attr-match=idVendor=07b3 2>/dev/null || true
fi
exit 0
EOF
chmod 0755 "$R/DEBIAN/postinst"

mkdir -p "$DIST"
dpkg-deb --root-owner-group --build "$R" "$DIST/$PKG.deb" >/dev/null
echo "built $DIST/$PKG.deb"

# Source tarball with build/install script for other distributions / architectures
T="$STAGE/z300-sane-$VER"
mkdir -p "$T/driver" "$T/packaging" "$T/gui"
cp "$SRC"/*.c "$SRC"/*.h "$SRC/Makefile" "$T/driver/"
cp "$GUI"/z300_photo.py "$GUI"/z300-photo.desktop "$GUI"/z300-photo.svg "$T/gui/"
cp "$HERE/65-plustek-z300.rules" "$HERE/README.txt" "$HERE/install_from_source.sh" "$HERE/build_deb.sh" "$T/packaging/"
tar -C "$STAGE" -czf "$DIST/z300-sane-$VER-src.tar.gz" "z300-sane-$VER"
echo "built $DIST/z300-sane-$VER-src.tar.gz"
