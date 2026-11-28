#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Read-only probe: try Genesys GL84x/GL124 register read protocols on the Z300."""
import usb.core, usb.util, sys

dev = usb.core.find(idVendor=0x07b3, idProduct=0x143d)
if dev is None:
    sys.exit("scanner not found")
try:
    if dev.is_kernel_driver_active(0):
        dev.detach_kernel_driver(0)
except Exception:
    pass
dev.set_configuration()

def try_(name, fn):
    try:
        print(f"{name}: {fn()}")
    except Exception as e:
        print(f"{name}: ERR {e}")

# Strings
for i in (10, 11, 12):
    try_(f"string {i}", lambda i=i: usb.util.get_string(dev, i))

# Protocol A: GL84x USB2 (gl847/gl845/gl846/gl124) -> wValue=0x8e, wIndex=0x22+(reg<<8), 2 bytes, buf[1]==0x55
def read_new(reg):
    b = dev.ctrl_transfer(0xC0, 0x0C, 0x8E, 0x22 + (reg << 8), 2, timeout=1000)
    return bytes(b).hex()
for r in (0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x40, 0x41, 0x6c, 0x6d):
    try_(f"A reg 0x{r:02x}", lambda r=r: read_new(r))

# Protocol B: older genesys (gl841/gl843): set addr (0x40,0x0c,0x83,0,[reg]) then read (0xc0,0x0c,0x84,0,1)
def read_old(reg):
    dev.ctrl_transfer(0x40, 0x0C, 0x83, 0x00, bytes([reg]), timeout=1000)
    return bytes(dev.ctrl_transfer(0xC0, 0x0C, 0x84, 0x00, 1, timeout=1000)).hex()
for r in (0x00, 0x01, 0x40, 0x41):
    try_(f"B reg 0x{r:02x}", lambda r=r: read_old(r))
