#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Build and install the z300 SANE backend from source (alternative to the .deb).
#   sudo ./install_from_source.sh
set -euo pipefail
cd "$(dirname "$0")"
if [ "$(id -u)" -ne 0 ]; then
    echo "Bitte mit sudo starten: sudo $0"; exit 1
fi
apt-get install -y build-essential libusb-1.0-0-dev libsane-dev sane-utils
make -C ../driver clean all
MA="$(dpkg-architecture -qDEB_HOST_MULTIARCH 2>/dev/null || gcc -print-multiarch)"
install -m 0644 ../driver/libsane-z300.so.1 "/usr/lib/$MA/sane/libsane-z300.so.1"
ln -sf libsane-z300.so.1 "/usr/lib/$MA/sane/libsane-z300.so"
install -m 0755 ../driver/z300-scan /usr/local/bin/z300-scan
echo z300 > /etc/sane.d/dll.d/z300
install -m 0644 65-plustek-z300.rules /etc/udev/rules.d/65-plustek-z300.rules
udevadm control --reload-rules || true
udevadm trigger --subsystem-match=usb --attr-match=idVendor=07b3 || true
echo "Fertig. Scanner einmal aus- und wieder einstecken, dann z.B. Skanlite starten."
