#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Local vertical R/B-vs-G offsets along the page (windows of N lines)."""
import sys
import numpy as np
raw, bpl = sys.argv[1], int(sys.argv[2])
win = int(sys.argv[3]) if len(sys.argv) > 3 else 64
d = np.fromfile(raw, dtype=np.uint8)
lines = len(d) // bpl
a = d[:lines * bpl].reshape(lines, bpl // 3, 3).astype(np.float32)
# use high-pass along y, full width
hp = a[1:] - a[:-1]
def shift_at(y0, c, maxs=20):
    g = hp[y0:y0 + win, :, 1]
    best, bv = 0, -1e18
    for s in range(-maxs, maxs + 1):
        if y0 + s < 0 or y0 + s + win > len(hp):
            continue
        v = float((hp[y0 + s:y0 + s + win, :, c] * g).sum())
        if v > bv:
            best, bv = s, v
    return best
for y0 in range(300, lines - 400, win):
    print(f"y={y0:5d}  R:{shift_at(y0,0):+3d}  B:{shift_at(y0,2):+3d}")
