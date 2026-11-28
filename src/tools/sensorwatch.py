#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Print sensor/status registers of the Z300 twice a second (no init, read-only)."""
import time, sys
import usb.core
dev = usb.core.find(idVendor=0x07b3, idProduct=0x143d)
if dev is None:
    sys.exit("not found")
dev.set_configuration()
def reg(r):
    wv = 0x8e | (0x100 if r > 0xff else 0)
    b = dev.ctrl_transfer(0xC0, 0x04, wv, 0x22 | ((r & 0xff) << 8), 2, timeout=1000)
    return b[0]
dur = float(sys.argv[1]) if len(sys.argv) > 1 else 30
t0 = time.time()
last = None
while time.time() - t0 < dur:
    v = (reg(0x100), reg(0x101), reg(0x032), reg(0x033), reg(0x006))
    if v != last:
        print(f"{time.time()-t0:6.1f}s  100={v[0]:02x} 101={v[1]:02x} 032={v[2]:02x} 033={v[3]:02x} 006={v[4]:02x}", flush=True)
        last = v
    time.sleep(0.2)
