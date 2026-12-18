#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Build and install the z300 SANE backend + photo app on Fedora (and other dnf/RPM distros).
#   sudo ./install_fedora.sh
set -euo pipefail
cd "$(dirname "$0")"
if [ "$(id -u)" -ne 0 ]; then
    echo "Bitte mit sudo starten: sudo $0"; exit 1
fi

dnf install -y gcc make libusb1-devel sane-backends sane-backends-devel python3-qt5

# Bauen als normaler User, damit im Repo keine root-Dateien entstehen
BUILD_USER="${SUDO_USER:-root}"
sudo -u "$BUILD_USER" make -C ../driver clean all

SANE_DIR=/usr/lib64/sane
[ -d "$SANE_DIR" ] || SANE_DIR=/usr/lib/sane

install -m 0755 ../driver/libsane-z300.so.1 "$SANE_DIR/libsane-z300.so.1"
ln -sf libsane-z300.so.1 "$SANE_DIR/libsane-z300.so"
install -m 0755 ../driver/z300-scan /usr/local/bin/z300-scan
install -d /etc/sane.d/dll.d
echo z300 > /etc/sane.d/dll.d/z300
install -m 0644 65-plustek-z300.rules /etc/udev/rules.d/65-plustek-z300.rules

# Foto-App
install -m 0755 ../gui/z300_photo.py /usr/local/bin/z300-photo
install -d /usr/local/share/applications /usr/local/share/icons/hicolor/scalable/apps
install -m 0644 ../gui/z300-photo.desktop /usr/local/share/applications/z300-photo.desktop
install -m 0644 ../gui/z300-photo.svg /usr/local/share/icons/hicolor/scalable/apps/z300-photo.svg
gtk-update-icon-cache -q /usr/local/share/icons/hicolor 2>/dev/null || true
update-desktop-database -q /usr/local/share/applications 2>/dev/null || true

# SELinux-Kontexte für die neuen Dateien setzen
command -v restorecon >/dev/null && restorecon -F \
    "$SANE_DIR/libsane-z300.so.1" "$SANE_DIR/libsane-z300.so" /usr/local/bin/z300-scan \
    /usr/local/bin/z300-photo /etc/sane.d/dll.d/z300 /etc/udev/rules.d/65-plustek-z300.rules || true

udevadm control --reload-rules || true
udevadm trigger --subsystem-match=usb --attr-match=idVendor=07b3 || true
echo "Fertig. Scanner einmal aus- und wieder einstecken, dann „Z300 Foto-Scanner“ starten."
