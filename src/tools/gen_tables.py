#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate z300_tables.h (replay sequences) from the Windows-driver USB captures.

Usage: gen_tables.py OUT.h CAP300.pcap SCAN300_IDX CAP600.pcap SCAN600_IDX

Segments extracted:
  init          app start -> first idle poll (from the 300 dpi capture)
  pre_<res>     after paper detected -> just before the first image-data header
  post_<res>    after the last image chunk -> back to idle polling
Runs of register reads whose value changes are turned into WAIT ops (poll until final value).
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ops import load_ops, is_reg_read, reg_of, is_data_header

POLL_REGS = (0x032, 0x101, 0x033)
MIN_POLL_RUN = 6


def is_poll(o):
    return is_reg_read(o) and reg_of(o) in POLL_REGS


def poll_run_end_before(ops, idx):
    """Scan backwards from idx; return index just after the last run of >= MIN_POLL_RUN polls."""
    run = 0
    i = idx - 1
    while i >= 0:
        if is_poll(ops[i]):
            run += 1
            if run >= MIN_POLL_RUN:
                j = i + run
                # j is first index after the run
                return j
        else:
            run = 0
        i -= 1
    return 0


def first_poll_run_after(ops, idx):
    run = 0
    for i in range(idx, len(ops)):
        if is_poll(ops[i]):
            run += 1
            if run >= MIN_POLL_RUN:
                return i - run + 1
        else:
            run = 0
    return len(ops)


def segments(ops):
    s0 = next((i for i, o in enumerate(ops) if o['type'] == 'cin' and o['wv'] == 0x8a and o['wi'] == 0x26fe), 0)
    init_end = first_poll_run_after(ops, s0)
    scans = []
    for i, o in enumerate(ops):
        if is_data_header(o) and o['wi'] == 8:
            pre_start = poll_run_end_before(ops, i)
            # walk data section
            j = i
            last_bin = i
            while j < len(ops):
                q = ops[j]
                if q['type'] == 'bin':
                    last_bin = j
                elif q['type'] == 'cout' and not is_data_header(q):
                    break
                j += 1
            post_end = first_poll_run_after(ops, last_bin + 1)
            scans.append(dict(pre=(pre_start, i), data=(i, last_bin + 1), post=(last_bin + 1, post_end)))
    return (s0, init_end), scans


def data_params(ops, rng):
    a, b = rng
    sizes = []
    flag_seen_at = None
    for i in range(a, b):
        o = ops[i]
        if is_data_header(o):
            sizes.append(int.from_bytes(o['data'][4:], 'little'))
        elif is_reg_read(o, 0x100) and flag_seen_at is None and (o['data'][0] & 0xc0) == 0xc0 and sizes:
            flag_seen_at = len(sizes)
    chunk = sizes[0]
    tail = sizes[flag_seen_at:] if flag_seen_at is not None else []
    return dict(chunk=chunk, n_before=flag_seen_at, tail_full=sum(1 for s in tail if s == chunk),
                tail_partial=[s for s in tail if s != chunk])


def collapse(ops, rng):
    """Return list of emitted ops (dicts) with WAIT collapsing and delays."""
    a, b = rng
    out = []
    i = a
    prev_t = None
    while i < b:
        o = ops[i]
        if o['type'] == 'cin':
            j = i
            while j < b and ops[j]['type'] == 'cin':
                j += 1
            run = ops[i:j]
            keys = {}
            order = []
            for q in run:
                if q['wv'] == 0x8a:          # flash/GPIO data reads: keep every one
                    order.append(('raw', q))
                    continue
                k = (q['br'], q['wv'], q['wi'], q['wl'])
                if k not in keys:
                    keys[k] = [q]
                    order.append(('key', k))
                else:
                    keys[k].append(q)
            had_wait = False
            for kind, v in order:
                if kind == 'raw':
                    out.append(dict(op='CIN', o=v, delay=0))
                    continue
                lst = keys[v]
                vals = {q['data'] for q in lst}
                first = lst[0]
                if len(vals) > 1 and first['wv'] in (0x8e, 0x18e) and first['br'] == 0x04:
                    out.append(dict(op='WAIT', o=lst[-1], delay=0))
                    had_wait = True
                else:
                    out.append(dict(op='CIN', o=first, delay=0))
            # A long run of unchanged polls means the Windows driver was waiting for time to pass
            # (e.g. paper eject); keep that time as delay before the next op. After a WAIT the
            # condition itself provides the timing.
            prev_t = run[-1]['t'] if had_wait else run[0]['t']
            i = j
            continue
        delay = 0
        if prev_t is not None:
            gap = o['t'] - prev_t
            if gap > 0.005:
                delay = int(min(gap, 15.0) * 1000)
        if o['type'] == 'cout':
            out.append(dict(op='COUT', o=o, delay=delay))
        elif o['type'] == 'bout':
            out.append(dict(op='BOUT', o=o, delay=delay))
        elif o['type'] == 'bin':
            out.append(dict(op='BIN', o=o, delay=delay))
        prev_t = o['t']
        i += 1
    return out


class Emitter:
    def __init__(self):
        self.blob = bytearray()
        self.parts = []

    def add_blob(self, b):
        off = len(self.blob)
        self.blob += b
        return off

    def seq(self, name, items):
        rows = []
        for it in items:
            o, op = it['o'], it['op']
            if op in ('COUT',):
                off = self.add_blob(o['data'])
                rows.append(f"  {{Z_COUT, 0x{o['bm']:02x}, 0x{o['br']:02x}, 0x{o['wv']:04x}, 0x{o['wi']:04x}, {len(o['data'])}, {off}, {it['delay']}}}")
            elif op in ('CIN', 'WAIT'):
                off = self.add_blob(o['data'])  # expected response (used by WAIT)
                kind = 'Z_WAIT' if op == 'WAIT' else 'Z_CIN'
                rows.append(f"  {{{kind}, 0x{o['bm']:02x}, 0x{o['br']:02x}, 0x{o['wv']:04x}, 0x{o['wi']:04x}, {o['wl']}, {off}, {it['delay']}}}")
            elif op == 'BOUT':
                off = self.add_blob(o['data'])
                rows.append(f"  {{Z_BOUT, 0, 0, 0, 0, {len(o['data'])}, {off}, {it['delay']}}}")
            elif op == 'BIN':
                rows.append(f"  {{Z_BIN, 0, 0, 0, 0, {len(o['data'])}, 0, {it['delay']}}}")
        self.parts.append(f"static const struct z300_op {name}[] = {{\n" + ",\n".join(rows) + "\n};\n"
                          f"#define {name.upper()}_LEN (sizeof({name}) / sizeof({name}[0]))\n")

    def write(self, path, params):
        with open(path, 'w') as f:
            f.write("/* SPDX-License-Identifier: GPL-2.0-or-later */\n")
            f.write("/* Generated by src/tools/gen_tables.py from USB captures of the Plustek\n"
                    " * Windows driver (ePhoto Z300, 07b3:143d). Do not edit by hand. */\n")
            f.write("#ifndef Z300_TABLES_H\n#define Z300_TABLES_H\n#include \"z300_ops.h\"\n\n")
            f.write(params)
            f.write(f"\nstatic const unsigned char z300_blob[{len(self.blob)}] = {{\n")
            for k in range(0, len(self.blob), 24):
                f.write("  " + ",".join(f"0x{x:02x}" for x in self.blob[k:k + 24]) + ",\n")
            f.write("};\n\n")
            for p in self.parts:
                f.write(p + "\n")
            f.write("#endif\n")


def main():
    out, cap300, i300, cap600, i600 = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4], int(sys.argv[5])
    em = Emitter()
    params = ""
    ops300 = load_ops(cap300)
    (s0, s1), scans300 = segments(ops300)
    print(f"300: init ops {s0}..{s1}, scans: {len(scans300)}")
    em.seq("z300_init", collapse(ops300, (s0, s1)))
    for res, ops, scans, idx in ((300, ops300, scans300, i300), (600, None, None, i600)):
        if ops is None:
            ops = load_ops(cap600)
            _, scans = segments(ops)
            print(f"600: scans: {len(scans)}")
        sc = scans[idx]
        dp = data_params(ops, sc['data'])
        print(res, dp, "pre", sc['pre'][1] - sc['pre'][0], "post", sc['post'][1] - sc['post'][0])
        em.seq(f"z300_pre_{res}", collapse(ops, sc['pre']))
        em.seq(f"z300_post_{res}", collapse(ops, sc['post']))
        bpl = dp['chunk'] // 34
        partial_lines = (dp['tail_partial'][0] // bpl) if dp['tail_partial'] else 0
        params += (f"#define Z300_{res}_BPL {bpl}\n"
                   f"#define Z300_{res}_CHUNK_LINES 34\n"
                   f"#define Z300_{res}_TAIL_LINES {dp['tail_full'] * 34 + partial_lines}\n")
    em.write(out, params)
    print("blob bytes", len(em.blob))


if __name__ == '__main__':
    main()
