#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# WSL test helper: install GUI deps, rebuild + install the .deb, smoke-test the app offscreen.
set -e
export DEBIAN_FRONTEND=noninteractive
dpkg -s python3-pyqt5 >/dev/null 2>&1 || apt-get install -y -qq python3-pyqt5 fonts-noto-core >/dev/null
bash /mnt/f/Scanner/src/packaging/build_deb.sh
apt-get install -y -qq /mnt/f/Scanner/dist/z300-sane_1.1.0_amd64.deb >/dev/null 2>&1 || dpkg -i /mnt/f/Scanner/dist/z300-sane_1.1.0_amd64.deb
dpkg -L z300-sane | grep -E 'bin/|applications|icons'
z300-photo --version
python3 -m py_compile /usr/bin/z300-photo && echo "syntax ok"
# offscreen smoke test: start, take a screenshot, quit after 3 s
rm -rf /mnt/f/Scanner/tests/gui_shots
QT_QPA_PLATFORM=offscreen Z300_PHOTO_SHOT_DIR=/mnt/f/Scanner/tests/gui_shots timeout 4 z300-photo || true
ls /mnt/f/Scanner/tests/gui_shots
