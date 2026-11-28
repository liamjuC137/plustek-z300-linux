#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# WSL test helper: run the app visibly through WSLg, saving scans under F:\Scanner\tests.
mkdir -p /root/.config/z300 /mnt/f/Scanner/tests/gui_scans
if [ ! -f /root/.config/z300/z300-photo.conf ]; then
  printf '[General]\nfolder=/mnt/f/Scanner/tests/gui_scans\n' > /root/.config/z300/z300-photo.conf
fi
rm -rf /mnt/f/Scanner/tests/gui_shots
export Z300_PHOTO_SHOT_DIR=/mnt/f/Scanner/tests/gui_shots
exec z300-photo
