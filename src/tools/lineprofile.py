#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Per-line channel means in a column band, to spot periodic per-line gain changes."""
import sys
import numpy as np
raw, bpl, x0, x1, y0, y1 = sys.argv[1], int(sys.argv[2]), *map(int, sys.argv[3:7])
d = np.fromfile(raw, dtype=np.uint8)
lines = len(d) // bpl
a = d[:lines * bpl].reshape(lines, bpl // 3, 3).astype(np.float32)
m = a[y0:y1, x0:x1].mean(axis=1)
for i, (r, g, b) in enumerate(m):
    print(f"{y0+i:5d} {r:6.1f} {g:6.1f} {b:6.1f}")
