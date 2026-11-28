#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
cd /mnt/f/Scanner/captures
for f in 01 02; do
  echo "== $f"
  python3 -I /mnt/f/Scanner/src/tools/scanloop.py "${f}_phases.txt" | fold -w 220
done
