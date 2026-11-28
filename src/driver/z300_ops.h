/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Replay operation format shared by the generated tables and the driver core. */
#ifndef Z300_OPS_H
#define Z300_OPS_H
#include <stdint.h>

enum z300_op_type {
    Z_COUT = 1,   /* control OUT: bm/br/wv/wi + len bytes from blob */
    Z_CIN,        /* control IN: read len bytes, result ignored */
    Z_WAIT,       /* control IN repeated until response == blob[off..off+len) (with timeout) */
    Z_BOUT,       /* bulk OUT len bytes from blob */
    Z_BIN         /* bulk IN len bytes, discarded */
};

struct z300_op {
    uint8_t  type;
    uint8_t  bm;
    uint8_t  br;
    uint16_t wv;
    uint16_t wi;
    uint32_t len;
    uint32_t off;
    uint32_t delay_ms;   /* sleep before executing this op */
};

#endif
