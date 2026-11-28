#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Show the data-read loop of each scan in a phases log: status reg 0x100 values vs bulk chunk sizes."""
import re, sys
seq = []
for line in open(sys.argv[1]):
    line = line.rstrip()
    m = re.match(r'(?:R  (1\d\d)=(\w\w)|H  idx=(\w+) addr=(\w+) size=(\d+)|W  (.*))(?:\s+x(\d+))?$', line)
    if not m:
        continue
    if m.group(1) in ('100', '102', '103', '104', '105'):
        seq.append(f"r{m.group(1)}={m.group(2)}" + (f"x{m.group(7)}" if m.group(7) else ""))
    elif m.group(3) and m.group(4) == '10000000' and int(m.group(5)) > 100000 or (m.group(3) and m.group(4) == '10000000' and m.group(3) in ('0', '8')):
        seq.append(f"[{m.group(3)}:{m.group(5)}]")
    elif m.group(6) and ('25=' in m.group(6) or '02=' in m.group(6)) and len(m.group(6)) < 40:
        seq.append(f"W({m.group(6)})")
out = ' '.join(seq)
out = re.sub(r'(r100=33x2 \[0:260100\] )+', lambda mm: f"<{mm.group(0).count('[')}x chunk@33> ", out)
out = re.sub(r'(r100=f3 \[0:260100\] )+', lambda mm: f"<{mm.group(0).count('[')}x chunk@f3> ", out)
print(out)
