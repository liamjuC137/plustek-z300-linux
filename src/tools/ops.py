#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Turn a USBPcap capture into a list of host-level USB operations with full payloads."""
import struct
from pcapdump import read_pcap, parse


def load_ops(path):
    """Return list of dicts:
       {'t', 'type': 'cin'|'cout'|'bout'|'bin', 'bm','br','wv','wi','wl', 'data' (bytes) }
       For 'cin' data is the response, for 'bin' data is the received payload (merged per URB)."""
    ops = []
    pend = {}
    t0 = None
    for ts, raw, orig in read_pcap(path):
        p = parse(raw)
        if t0 is None:
            t0 = ts
        t = ts - t0
        resp = p['info'] & 1
        if p['xfer'] == 2:
            st = p.get('stage')
            if st == 0 and not resp:
                bm, br, wv, wi, wl = struct.unpack('<BBHHH', p['payload'][:8])
                pend[p['irp']] = dict(t=t, bm=bm, br=br, wv=wv, wi=wi, wl=wl, out=p['payload'][8:])
            elif st == 1 and not resp and p['irp'] in pend:
                pend[p['irp']]['out'] += p['payload']
            elif resp and st in (1, 3) and p['irp'] in pend:
                c = pend.pop(p['irp'])
                if c['bm'] == 0x80 and c['br'] == 0x06:   # GET_DESCRIPTOR (OS)
                    continue
                if c['bm'] == 0x00 and c['br'] == 0x09:   # SET_CONFIGURATION
                    continue
                if c['bm'] & 0x80:
                    ops.append(dict(t=c['t'], type='cin', bm=c['bm'], br=c['br'], wv=c['wv'], wi=c['wi'],
                                    wl=c['wl'], data=bytes(p['payload'])))
                else:
                    ops.append(dict(t=c['t'], type='cout', bm=c['bm'], br=c['br'], wv=c['wv'], wi=c['wi'],
                                    wl=c['wl'], data=bytes(c['out'])))
        elif p['xfer'] == 3:
            if p['ep'] & 0x80:
                if resp:
                    # one host request arrives as 2 URBs (e.g. 260096 + 4): merge consecutive bulk-ins
                    if ops and ops[-1]['type'] == 'bin':
                        ops[-1]['data'] += p['payload']
                    else:
                        ops.append(dict(t=t, type='bin', data=bytes(p['payload'])))
            else:
                if not resp:
                    ops.append(dict(t=t, type='bout', data=bytes(p['payload'])))
    return ops


def is_reg_read(o, reg=None):
    if o['type'] != 'cin' or o['br'] != 0x04 or o['wv'] not in (0x8e, 0x18e):
        return False
    r = (o['wi'] >> 8) | (0x100 if o['wv'] == 0x18e else 0)
    return reg is None or r == reg


def reg_of(o):
    return (o['wi'] >> 8) | (0x100 if o['wv'] == 0x18e else 0)


def is_data_header(o):
    if o['type'] != 'cout' or o['wv'] != 0x82 or len(o['data']) != 8:
        return False
    addr = int.from_bytes(o['data'][:4], 'little')
    return addr == 0x10000000 and o['wi'] in (0, 8) and int.from_bytes(o['data'][4:], 'little') > 4096
