#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Estimate per-channel line offsets in a raw interleaved RGB scan and render a corrected preview.
Usage: align.py raw.bin bytes_per_line out.png
"""
import sys
import numpy as np
from PIL import Image

raw, bpl, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
d = np.fromfile(raw, dtype=np.uint8)
lines = len(d) // bpl
a = d[:lines * bpl].reshape(lines, bpl // 3, 3).astype(np.float32)
# vertical gradient profiles averaged across width -> 1D signals per channel
prof = [np.diff(a[:, :, c].mean(axis=1)) for c in range(3)]
def best_shift(x, y, maxs=80):
    best = (None, -1e18)
    for s in range(-maxs, maxs + 1):
        if s >= 0:
            v = np.dot(x[s:], y[:len(y) - s])
        else:
            v = np.dot(x[:s], y[-s:])
        if v > best[1]:
            best = (s, v)
    return best[0]
sr = best_shift(prof[0], prof[1])
sb = best_shift(prof[2], prof[1])
print("shift R vs G:", sr, " shift B vs G:", sb)
# also try 2D: per-column-block correlation for robustness
img = a.copy()
def shifted(ch, s):
    o = np.empty_like(ch)
    if s > 0:
        o[:-s] = ch[s:]; o[-s:] = ch[-1]
    elif s < 0:
        o[-s:] = ch[:s]; o[:-s] = ch[0]
    else:
        o = ch
    return o
img[:, :, 0] = shifted(a[:, :, 0], sr)
img[:, :, 2] = shifted(a[:, :, 2], sb)
img = img[:, ::-1]  # horizontal mirror
step = max(1, lines // 1500)
Image.fromarray(np.clip(img[::step, ::2], 0, 255).astype(np.uint8)).save(out)
