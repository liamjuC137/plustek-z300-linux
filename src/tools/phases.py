#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Turn a pcapdump.py log into a compact Genesys-level event list.

W  rr=vv ...        register writes (0x83 pairs)
R  rrr=vv           register read (0x8e, 0x018e => reg+0x100)
X8a/8b/8c ...       other vendor requests (raw)
H  addr=.. size=..  bulk header (0x82), followed by BULK OUT/IN
OUT n / IN n        bulk data
Consecutive identical lines are collapsed with a repeat count.
"""
import re, sys

lines_out = []
def emit(s):
    if lines_out and lines_out[-1][0] == s:
        lines_out[-1][1] += 1
    else:
        lines_out.append([s, 1])

pat = re.compile(r't=\s*([\d.]+) (\w+) (\w+)\s+(.*)')
for line in open(sys.argv[1]):
    m = pat.match(line)
    if not m:
        continue
    t, kind, d, rest = m.groups()
    t = float(t)
    if kind == 'CTRL':
        f = dict(re.findall(r'(\w+)=([0-9a-f]*)', rest))
        req, wv, wi = int(f['bReq'], 16), int(f['wVal'], 16), int(f['wIdx'], 16)
        if d == 'OUT':
            data = bytes.fromhex(f.get('data', ''))
            if wv == 0x83 and req == 0x04:
                pairs = ' '.join(f"{data[i]:02x}={data[i+1]:02x}" for i in range(0, len(data) - 1, 2))
                emit(f"W  {pairs}")
            elif wv == 0x82:
                addr = int.from_bytes(data[0:4], 'little')
                size = int.from_bytes(data[4:8], 'little')
                emit(f"H  idx={wi:x} addr={addr:08x} size={size}")
            else:
                emit(f"X  OUT req={req:02x} val={wv:04x} idx={wi:04x} data={data.hex()}")
        else:
            resp = rest.split('-> ')[1].split()[0] if '-> ' in rest else ''
            if wv in (0x8e, 0x18e) and req == 0x04:
                reg = (wi >> 8) | (0x100 if wv == 0x18e else 0)
                emit(f"R  {reg:03x}={resp[:2]}")
            elif wv == 0x8e and req == 0x0c and wi == 0x20:
                continue  # ack poll, always 55
            elif wv in (0x100, 0x200, 0x30c) or req in (0x06,):
                continue
            else:
                emit(f"X  IN  req={req:02x} val={wv:04x} idx={wi:04x} -> {resp[:40]}")
    elif kind == 'BULK':
        n = re.search(r'len=(\d+)', rest).group(1)
        emit(f"{d} {n}" + (" " + rest.split('data=')[1][:24] if d == 'OUT' else ''))
    elif kind == 'INTR':
        emit(f"INT {rest}")

for s, n in lines_out:
    print(s if n == 1 else f"{s}   x{n}")
