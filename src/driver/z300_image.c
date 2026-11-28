/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Image processing for raw Z300 sensor data.
 *
 * Raw format (measured from the Windows-driver captures):
 *   - 8-bit RGB, pixel interleaved, bpl/3 pixels per line (2550 @300 dpi, 5100 @600 dpi)
 *   - mirrored horizontally
 *   - colour channels captured on different lines: R leads G, B trails G (CIS colour offset)
 *   - black (no sheet) before and after the sheet
 */
#include "z300.h"
#include <stdlib.h>
#include <string.h>

/* Line offsets of R and B relative to G. Override with env Z300_SHIFT_R / Z300_SHIFT_B. */
static void channel_shift(int dpi, int *sr, int *sb)
{
    *sr = dpi == 600 ? 12 : 6;
    *sb = dpi == 600 ? -12 : -6;
    const char *e;
    if ((e = getenv("Z300_SHIFT_R")))
        *sr = atoi(e);
    if ((e = getenv("Z300_SHIFT_B")))
        *sb = atoi(e);
}

static int clampi(int v, int lo, int hi) { return v < lo ? lo : v > hi ? hi : v; }

int z300_process(const uint8_t *raw, size_t raw_len, int bpl, const z300_scan_opts *o, z300_image *img)
{
    int w = bpl / 3;
    int h = (int)(raw_len / (size_t)bpl);
    if (w <= 0 || h <= 0)
        return Z300_ERR_PARAM;

    int sr, sb;
    channel_shift(o->dpi, &sr, &sb);

    /* 1. align channels + mirror into a full RGB image */
    uint8_t *rgb = malloc((size_t)w * h * 3);
    if (!rgb)
        return Z300_ERR_NOMEM;
    for (int y = 0; y < h; y++) {
        const uint8_t *lr = raw + (size_t)clampi(y + sr, 0, h - 1) * bpl;
        const uint8_t *lg = raw + (size_t)y * bpl;
        const uint8_t *lb = raw + (size_t)clampi(y + sb, 0, h - 1) * bpl;
        uint8_t *dst = rgb + (size_t)y * w * 3;
        for (int x = 0; x < w; x++) {
            int sx = (w - 1 - x) * 3;
            dst[x * 3 + 0] = lr[sx + 0];
            dst[x * 3 + 1] = lg[sx + 1];
            dst[x * 3 + 2] = lb[sx + 2];
        }
    }

    /* 2. crop to the sheet: bounding box of non-black content */
    int x0 = 0, x1 = w - 1, y0 = 0, y1 = h - 1;
    if (o->autocrop) {
        const int thr = 48;                     /* black background is ~0..25 */
        int *colcnt = calloc((size_t)w, sizeof(int));
        int *rowcnt = calloc((size_t)h, sizeof(int));
        if (colcnt && rowcnt) {
            for (int y = 0; y < h; y++) {
                const uint8_t *p = rgb + (size_t)y * w * 3;
                for (int x = 0; x < w; x++) {
                    int m = p[x * 3];
                    if (p[x * 3 + 1] > m) m = p[x * 3 + 1];
                    if (p[x * 3 + 2] > m) m = p[x * 3 + 2];
                    if (m > thr) {
                        rowcnt[y]++;
                        colcnt[x]++;
                    }
                }
            }
            int rmin = w / 50, cmin = h / 50;   /* >2% of the line must be bright */
            while (y0 < h - 1 && rowcnt[y0] < rmin) y0++;
            while (y1 > y0 && rowcnt[y1] < rmin) y1--;
            while (x0 < w - 1 && colcnt[x0] < cmin) x0++;
            while (x1 > x0 && colcnt[x1] < cmin) x1--;
            /* skip the first/last 2 lines of the sheet edge (shadow) */
            if (y1 - y0 > 10) { y0 += 2; y1 -= 2; }
            if (x1 - x0 > 10) { x0 += 2; x1 -= 2; }
            if (y1 - y0 < 16 || x1 - x0 < 16) {  /* nothing found: keep full frame */
                x0 = 0; x1 = w - 1; y0 = 0; y1 = h - 1;
            }
        }
        free(colcnt);
        free(rowcnt);
    }

    int cw = x1 - x0 + 1, ch = y1 - y0 + 1;
    int nc = o->gray ? 1 : 3;
    uint8_t *out = malloc((size_t)cw * ch * nc);
    if (!out) {
        free(rgb);
        return Z300_ERR_NOMEM;
    }
    for (int y = 0; y < ch; y++) {
        const uint8_t *src = rgb + ((size_t)(y + y0) * w + x0) * 3;
        uint8_t *dst = out + (size_t)y * cw * nc;
        if (nc == 3) {
            memcpy(dst, src, (size_t)cw * 3);
        } else {
            for (int x = 0; x < cw; x++)
                dst[x] = (uint8_t)((src[x * 3] * 77 + src[x * 3 + 1] * 150 + src[x * 3 + 2] * 29) >> 8);
        }
    }
    free(rgb);
    img->width = cw;
    img->height = ch;
    img->channels = nc;
    img->dpi = o->dpi;
    img->data = out;
    return Z300_OK;
}
