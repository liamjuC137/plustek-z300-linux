/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Plustek ePhoto Z300 driver core: USB access, replay engine, scan loop. */
#include "z300.h"
#include "z300_tables.h"

#include <libusb-1.0/libusb.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define EP_BULK_IN   0x81
#define EP_BULK_OUT  0x02
#define CTRL_TIMEOUT 2000
#define BULK_TIMEOUT 20000
#define WAIT_TIMEOUT_MS 15000

/* Genesys register access as used by the Windows driver */
#define REQ_BUFFER   0x04
#define VAL_GET_REG  0x8e
#define VAL_BUF_HDR  0x82

#define REG_STATUS   0x100   /* bits 0xc0 set while scanning = sheet end has passed the sensor */
#define REG_SENSORS  0x101   /* bit 0x08 cleared = sheet inserted in the feeder */

int z300_debug = 0;

struct z300_dev {
    libusb_context *ctx;
    libusb_device_handle *h;
};

#define DBG(...) do { if (z300_debug) fprintf(stderr, "[z300] " __VA_ARGS__); } while (0)

static void msleep(unsigned ms)
{
    struct timespec ts = { ms / 1000, (long)(ms % 1000) * 1000000L };
    nanosleep(&ts, NULL);
}

static long now_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000L + ts.tv_nsec / 1000000L;
}

const char *z300_strerror(int err)
{
    switch (err) {
    case Z300_OK: return "ok";
    case Z300_ERR_NODEV: return "Plustek ePhoto Z300 (07b3:143d) not found or not accessible";
    case Z300_ERR_USB: return "USB communication error";
    case Z300_ERR_NOPAPER: return "no sheet inserted";
    case Z300_ERR_CANCELLED: return "cancelled";
    case Z300_ERR_NOMEM: return "out of memory";
    case Z300_ERR_PARAM: return "invalid parameter";
    }
    return "unknown error";
}

static int ctrl(z300_dev *d, uint8_t bm, uint8_t br, uint16_t wv, uint16_t wi, uint8_t *buf, uint16_t len)
{
    int r = libusb_control_transfer(d->h, bm, br, wv, wi, buf, len, CTRL_TIMEOUT);
    if (r < 0) {
        DBG("ctrl %02x %02x %04x %04x len %u failed: %s\n", bm, br, wv, wi, len, libusb_error_name(r));
        return Z300_ERR_USB;
    }
    return r;
}

static int bulk(z300_dev *d, unsigned char ep, uint8_t *buf, size_t len)
{
    size_t done = 0;
    while (done < len) {
        int got = 0;
        size_t want = len - done;
        int r = libusb_bulk_transfer(d->h, ep, buf + done, (int)want, &got, BULK_TIMEOUT);
        if (r < 0 && r != LIBUSB_ERROR_TIMEOUT) {
            DBG("bulk ep%02x %zu/%zu failed: %s\n", ep, done, len, libusb_error_name(r));
            return Z300_ERR_USB;
        }
        if (r == LIBUSB_ERROR_TIMEOUT && got == 0) {
            DBG("bulk ep%02x timeout at %zu/%zu\n", ep, done, len);
            return Z300_ERR_USB;
        }
        done += (size_t)got;
    }
    return Z300_OK;
}

static int read_reg(z300_dev *d, int reg, uint8_t *val)
{
    uint8_t b[2] = { 0, 0 };
    uint16_t wv = VAL_GET_REG | (reg > 0xff ? 0x100 : 0);
    uint16_t wi = 0x22 | ((reg & 0xff) << 8);
    int r = ctrl(d, 0xc0, REQ_BUFFER, wv, wi, b, 2);
    if (r < 0)
        return r;
    if (b[1] != 0x55)
        DBG("reg %03x read: unexpected marker %02x\n", reg, b[1]);
    *val = b[0];
    return Z300_OK;
}

static int run_seq(z300_dev *d, const struct z300_op *ops, size_t n, const char *name)
{
    static uint8_t buf[65536];
    DBG("sequence %s (%zu ops)\n", name, n);
    for (size_t i = 0; i < n; i++) {
        const struct z300_op *o = &ops[i];
        if (o->delay_ms)
            msleep(o->delay_ms);
        int r = Z300_OK;
        switch (o->type) {
        case Z_COUT:
            memcpy(buf, z300_blob + o->off, o->len);
            r = ctrl(d, o->bm, o->br, o->wv, o->wi, buf, (uint16_t)o->len);
            break;
        case Z_CIN:
            r = ctrl(d, o->bm, o->br, o->wv, o->wi, buf, (uint16_t)o->len);
            break;
        case Z_WAIT: {
            long t0 = now_ms();
            for (;;) {
                r = ctrl(d, o->bm, o->br, o->wv, o->wi, buf, (uint16_t)o->len);
                if (r < 0)
                    break;
                if (r == (int)o->len && memcmp(buf, z300_blob + o->off, o->len) == 0)
                    break;
                if (now_ms() - t0 > WAIT_TIMEOUT_MS) {
                    DBG("%s op %zu: wait for %04x/%04x == %02x timed out (last %02x), continuing\n",
                        name, i, o->wv, o->wi, z300_blob[o->off], buf[0]);
                    break;
                }
                msleep(5);
            }
            break;
        }
        case Z_BOUT:
            if (o->len > sizeof(buf))
                return Z300_ERR_PARAM;
            memcpy(buf, z300_blob + o->off, o->len);
            r = bulk(d, EP_BULK_OUT, buf, o->len);
            break;
        case Z_BIN: {
            uint8_t *tmp = o->len > sizeof(buf) ? malloc(o->len) : buf;
            if (!tmp)
                return Z300_ERR_NOMEM;
            r = bulk(d, EP_BULK_IN, tmp, o->len);
            if (tmp != buf)
                free(tmp);
            break;
        }
        }
        if (r < 0) {
            fprintf(stderr, "[z300] %s: op %zu failed\n", name, i);
            return r;
        }
    }
    return Z300_OK;
}

int z300_open(z300_dev **out)
{
    const char *e = getenv("Z300_DEBUG");
    if (e && *e && *e != '0')
        z300_debug = 1;

    z300_dev *d = calloc(1, sizeof(*d));
    if (!d)
        return Z300_ERR_NOMEM;
    if (libusb_init(&d->ctx) < 0) {
        free(d);
        return Z300_ERR_USB;
    }
    d->h = libusb_open_device_with_vid_pid(d->ctx, Z300_VID, Z300_PID);
    if (!d->h) {
        libusb_exit(d->ctx);
        free(d);
        return Z300_ERR_NODEV;
    }
    libusb_set_auto_detach_kernel_driver(d->h, 1);
    libusb_set_configuration(d->h, 1);
    if (libusb_claim_interface(d->h, 0) < 0) {
        libusb_close(d->h);
        libusb_exit(d->ctx);
        free(d);
        return Z300_ERR_NODEV;
    }
    int r = z300_init_device(d);
    if (r < 0) {
        z300_close(d);
        return r;
    }
    *out = d;
    return Z300_OK;
}

void z300_close(z300_dev *d)
{
    if (!d)
        return;
    if (d->h) {
        libusb_release_interface(d->h, 0);
        libusb_close(d->h);
    }
    if (d->ctx)
        libusb_exit(d->ctx);
    free(d);
}

int z300_init_device(z300_dev *d)
{
    return run_seq(d, z300_init, Z300_INIT_LEN, "init");
}

int z300_paper_present(z300_dev *d)
{
    uint8_t v;
    int r = read_reg(d, REG_SENSORS, &v);
    if (r < 0)
        return r;
    return (v & 0x08) ? 0 : 1;
}

static int wait_for_paper(z300_dev *d, const z300_scan_opts *o)
{
    long t0 = now_ms();
    long since = -1;
    for (;;) {
        if (o->cancel && *o->cancel)
            return Z300_ERR_CANCELLED;
        int p = z300_paper_present(d);
        if (p < 0)
            return p;
        long t = now_ms();
        if (p) {
            if (since < 0)
                since = t;
            if (t - since >= 1000)   /* sheet stable for 1 s, like the Windows driver */
                return Z300_OK;
        } else {
            since = -1;
            if (o->paper_timeout_s >= 0 && t - t0 > (long)o->paper_timeout_s * 1000)
                return Z300_ERR_NOPAPER;
        }
        msleep(100);
    }
}

static int send_buf_header(z300_dev *d, uint16_t idx, uint32_t addr, uint32_t size)
{
    uint8_t h[8];
    for (int i = 0; i < 4; i++) {
        h[i] = (uint8_t)(addr >> (8 * i));
        h[4 + i] = (uint8_t)(size >> (8 * i));
    }
    int r = ctrl(d, 0x40, REQ_BUFFER, VAL_BUF_HDR, idx, h, 8);
    return r < 0 ? r : Z300_OK;
}

int z300_scan_raw(z300_dev *d, const z300_scan_opts *o, uint8_t **raw_out, size_t *raw_len, int *bpl_out)
{
    const struct z300_op *pre, *post;
    size_t npre, npost;
    int bpl, chunk_lines, tail_lines;

    if (o->dpi == 300) {
        pre = z300_pre_300; npre = Z300_PRE_300_LEN;
        post = z300_post_300; npost = Z300_POST_300_LEN;
        bpl = Z300_300_BPL; chunk_lines = Z300_300_CHUNK_LINES; tail_lines = Z300_300_TAIL_LINES;
    } else if (o->dpi == 600) {
        pre = z300_pre_600; npre = Z300_PRE_600_LEN;
        post = z300_post_600; npost = Z300_POST_600_LEN;
        bpl = Z300_600_BPL; chunk_lines = Z300_600_CHUNK_LINES; tail_lines = Z300_600_TAIL_LINES;
    } else {
        return Z300_ERR_PARAM;
    }

    if (o->progress)
        o->progress(o->progress_user, Z300_STAGE_WAITING, 0);
    int r = wait_for_paper(d, o);
    if (r < 0)
        return r;
    if (o->progress)
        o->progress(o->progress_user, Z300_STAGE_SCANNING, 0);

    r = run_seq(d, pre, npre, "pre");
    if (r < 0)
        return r;

    /* Safety limit: longest sheet the Windows driver allows is 36 in (MaxPaperLength). */
    const int max_lines = 36 * o->dpi + tail_lines;
    size_t cap = (size_t)bpl * chunk_lines * 64, len = 0;
    uint8_t *buf = malloc(cap);
    if (!buf)
        return Z300_ERR_NOMEM;

    int lines = 0, first = 1, remaining = -1;
    for (;;) {
        if (o->cancel && *o->cancel) {
            r = Z300_ERR_CANCELLED;
            break;
        }
        int n = chunk_lines;
        if (remaining >= 0 && remaining < n)
            n = remaining;
        if (n <= 0)
            break;
        size_t sz = (size_t)n * bpl;
        if (len + sz > cap) {
            size_t ncap = cap * 2;
            uint8_t *nb = realloc(buf, ncap);
            if (!nb) {
                r = Z300_ERR_NOMEM;
                break;
            }
            buf = nb;
            cap = ncap;
        }
        r = send_buf_header(d, first ? 8 : 0, 0x10000000, (uint32_t)sz);
        if (r < 0)
            break;
        r = bulk(d, EP_BULK_IN, buf + len, sz);
        if (r < 0)
            break;
        first = 0;
        len += sz;
        lines += n;
        if (o->progress)
            o->progress(o->progress_user, Z300_STAGE_SCANNING, lines);
        if (remaining >= 0)
            remaining -= n;

        uint8_t st = 0;
        r = read_reg(d, REG_STATUS, &st);
        if (r < 0)
            break;
        r = read_reg(d, REG_STATUS, &st);
        if (r < 0)
            break;
        if (remaining < 0 && (st & 0xc0) == 0xc0) {
            DBG("sheet end detected after %d lines, reading %d tail lines\n", lines, tail_lines);
            remaining = tail_lines;
        }
        if (remaining < 0 && lines >= max_lines) {
            DBG("maximum length reached\n");
            break;
        }
    }

    /* Always stop the motor / eject, even after an error or cancel. */
    if (o->progress)
        o->progress(o->progress_user, Z300_STAGE_EJECTING, lines);
    int r2 = run_seq(d, post, npost, "post");
    if (r == Z300_OK && r2 < 0)
        r = r2;
    if (r < 0) {
        free(buf);
        return r;
    }
    *raw_out = buf;
    *raw_len = len;
    *bpl_out = bpl;
    DBG("scan done: %d lines, %zu bytes\n", lines, len);
    return Z300_OK;
}

int z300_scan(z300_dev *d, const z300_scan_opts *o, z300_image *img)
{
    uint8_t *raw = NULL;
    size_t len = 0;
    int bpl = 0;
    int r = z300_scan_raw(d, o, &raw, &len, &bpl);
    if (r < 0)
        return r;
    r = z300_process(raw, len, bpl, o, img);
    free(raw);
    return r;
}

void z300_image_free(z300_image *img)
{
    if (img) {
        free(img->data);
        img->data = NULL;
    }
}
