#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Extract the raw image stream of scan N from a USBPcap capture and try layouts.

Usage: extract_image.py capture.pcap scan_index bytes_per_line outdir
Writes raw.bin plus PNG previews for several channel layouts.
"""
import sys, os, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcapdump import read_pcap, parse
import numpy as np
from PIL import Image

path, scan_idx, bpl, outdir = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
os.makedirs(outdir, exist_ok=True)

# Scans are separated by bulk header idx=8 (first chunk of a scan).
scans = []
cur = None
pending_hdr = {}
for ts, data, orig in read_pcap(path):
    p = parse(data)
    resp = p['info'] & 1
    if p['xfer'] == 2 and p.get('stage') == 0 and not resp:
        s = p['payload'][:8]
        bm, br, wv, wi, wl = struct.unpack('<BBHHH', s)
        if bm == 0x40 and wv == 0x82 and wi == 8:
            cur = bytearray()
            scans.append(cur)
    elif p['xfer'] == 3 and (p['ep'] & 0x80) and resp and cur is not None:
        cur += p['payload']  # chunks arrive as 260096 + 4 bytes; keep both
print("scans:", [len(s) for s in scans])
raw = bytes(scans[scan_idx])
open(os.path.join(outdir, 'raw.bin'), 'wb').write(raw)
lines = len(raw) // bpl
a = np.frombuffer(raw[:lines * bpl], dtype=np.uint8).reshape(lines, bpl)
w = bpl // 3
step = max(1, lines // 1500)
# Layout A: pixel-interleaved RGB
Image.fromarray(a.reshape(lines, w, 3)[::step, ::2]).save(os.path.join(outdir, 'A_interleaved.png'))
# Layout B: planar per line (RRR..GGG..BBB)
b = a.reshape(lines, 3, w).transpose(0, 2, 1)
Image.fromarray(np.ascontiguousarray(b[::step, ::2])).save(os.path.join(outdir, 'B_planar.png'))
# Grey view of raw rows
Image.fromarray(a[::step, ::3]).save(os.path.join(outdir, 'C_gray_raw.png'))
print("lines", lines, "width", w)
