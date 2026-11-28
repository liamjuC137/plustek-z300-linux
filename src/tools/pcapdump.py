#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Decode a USBPcap capture of the Z300 into a readable transaction log.

Usage: pcapdump.py capture.pcap [--bulk-dir DIR]

Prints one line per logical transfer:
  t=  12.345 CTRL OUT  bmRT=40 bReq=0c wVal=0083 wIdx=0000 len=2  data=...
  t=  12.346 BULK OUT ep02 len=8 data=...
  t=  12.400 BULK IN  ep81 len=65536
Bulk-IN payloads can be dumped to files for image analysis.
"""
import struct, sys, os

def read_pcap(path):
    with open(path, 'rb') as f:
        gh = f.read(24)
        magic = struct.unpack('<I', gh[:4])[0]
        assert magic == 0xa1b2c3d4, hex(magic)
        linktype = struct.unpack('<I', gh[20:24])[0]
        assert linktype == 249, linktype  # USBPcap
        while True:
            ph = f.read(16)
            if len(ph) < 16:
                return
            ts_s, ts_us, incl, orig = struct.unpack('<IIII', ph)
            data = f.read(incl)
            if len(data) < incl:
                return
            yield ts_s + ts_us / 1e6, data, orig

def parse(data):
    hlen, irp, status, func, info, bus, dev, ep, xfer, dlen = struct.unpack('<HQIHBHHBBI', data[:27])
    p = dict(hlen=hlen, irp=irp, status=status, func=func, info=info, bus=bus, dev=dev,
             ep=ep, xfer=xfer, dlen=dlen)
    if xfer == 2 and hlen >= 28:
        p['stage'] = data[27]
    p['payload'] = data[hlen:]
    return p

def main():
    path = sys.argv[1]
    bulkdir = None
    if '--bulk-dir' in sys.argv:
        bulkdir = sys.argv[sys.argv.index('--bulk-dir') + 1]
        os.makedirs(bulkdir, exist_ok=True)
    t0 = None
    pending_ctrl = {}
    bulk_n = 0
    trunc = 0
    for ts, data, orig in read_pcap(path):
        if orig != len(data):
            trunc += 1
        p = parse(data)
        if t0 is None:
            t0 = ts
        t = ts - t0
        resp = p['info'] & 1
        if p['xfer'] == 2:  # control
            st = p.get('stage')
            if st == 0 and not resp:  # setup
                s = p['payload'][:8]
                bm, br, wv, wi, wl = struct.unpack('<BBHHH', s)
                pending_ctrl[p['irp']] = (t, bm, br, wv, wi, wl, p['payload'][8:])
            elif st == 3 or (resp and st in (1, 3)):
                c = pending_ctrl.pop(p['irp'], None)
                if c is None:
                    continue
                t1, bm, br, wv, wi, wl, odata = c
                if bm & 0x80:
                    d = p['payload']
                    print(f"t={t1:9.4f} CTRL IN   bmRT={bm:02x} bReq={br:02x} wVal={wv:04x} wIdx={wi:04x} len={wl} -> {d.hex()} st={p['status']:x}")
                else:
                    print(f"t={t1:9.4f} CTRL OUT  bmRT={bm:02x} bReq={br:02x} wVal={wv:04x} wIdx={wi:04x} len={wl} data={odata.hex()} st={p['status']:x}")
            elif st == 1 and not resp:
                # data stage OUT sent separately
                c = pending_ctrl.get(p['irp'])
                if c:
                    pending_ctrl[p['irp']] = c[:6] + (c[6] + p['payload'],)
        elif p['xfer'] == 3:  # bulk
            ep = p['ep']
            if ep & 0x80:
                if resp:
                    n = len(p['payload'])
                    print(f"t={t:9.4f} BULK IN   ep{ep:02x} len={n} dlen={p['dlen']} st={p['status']:x}")
                    if bulkdir and n:
                        with open(os.path.join(bulkdir, f"in_{bulk_n:06d}.bin"), 'wb') as f:
                            f.write(p['payload'])
                        bulk_n += 1
            else:
                if not resp:
                    d = p['payload']
                    show = d.hex() if len(d) <= 64 else d[:64].hex() + f"...(+{len(d)-64})"
                    print(f"t={t:9.4f} BULK OUT  ep{ep:02x} len={len(d)} data={show}")
        elif p['xfer'] == 1:  # interrupt
            if resp and p['payload']:
                print(f"t={t:9.4f} INTR IN   ep{p['ep']:02x} data={p['payload'].hex()}")
    print(f"# truncated packets: {trunc}", file=sys.stderr)

if __name__ == '__main__':
    main()
