#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Rebuild + reinstall the .deb in the WSL test distro, then list devices and options.
set -e
bash /mnt/f/Scanner/src/packaging/build_deb.sh
dpkg -i /mnt/f/Scanner/dist/z300-sane_1.0.0_amd64.deb >/dev/null
scanimage -L
scanimage -d z300:usb --help 2>&1 | awk '/Options specific/{p=1} p'
