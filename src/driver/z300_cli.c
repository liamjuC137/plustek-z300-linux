/* SPDX-License-Identifier: GPL-2.0-or-later */
/* z300-scan: command line scanning for the Plustek ePhoto Z300.
 *
 *   z300-scan [-r 300|600] [-g] [-n] [-t seconds] [-c count] [--raw FILE] [-o FILE.pnm] [--progress]
 *
 * Waits for a sheet in the feeder, scans it and writes a PNM (P6 colour / P5 gray).
 * With -c N it scans N sheets (FILE gets -1, -2 ... suffixes); -c 0 = until Ctrl+C.
 *
 * --progress prints one machine-readable line per event on stdout (used by z300-photo):
 *   READY | WAITING | SCANNING <lines> | EJECTING | SAVED <file> <w> <h> | NOPAPER | ERROR <text>
 */
#include "z300.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <signal.h>

static volatile int cancel_flag = 0;
static int progress_mode = 0;

static void on_signal(int s) { (void)s; cancel_flag = 1; }

static void emit(const char *fmt, const char *a, int b, int c)
{
    if (!progress_mode)
        return;
    printf(fmt, a, b, c);
    putchar('\n');
    fflush(stdout);
}

static void on_progress(void *user, int stage, int lines)
{
    (void)user;
    static int last_lines = -1000;
    if (!progress_mode)
        return;
    switch (stage) {
    case Z300_STAGE_WAITING:
        last_lines = -1000;
        puts("WAITING");
        break;
    case Z300_STAGE_SCANNING:
        if (lines - last_lines < 136 && lines != 0)   /* throttle: every ~4 chunks */
            return;
        last_lines = lines;
        printf("SCANNING %d\n", lines);
        break;
    case Z300_STAGE_EJECTING:
        puts("EJECTING");
        break;
    }
    fflush(stdout);
}

static int write_pnm(const char *path, const z300_image *img)
{
    FILE *f = strcmp(path, "-") ? fopen(path, "wb") : stdout;
    if (!f) {
        perror(path);
        return -1;
    }
    fprintf(f, "P%c\n# Plustek ePhoto Z300, %d dpi\n%d %d\n255\n",
            img->channels == 3 ? '6' : '5', img->dpi, img->width, img->height);
    size_t n = (size_t)img->width * img->height * img->channels;
    int ok = fwrite(img->data, 1, n, f) == n;
    if (f != stdout)
        ok = (fclose(f) == 0) && ok;
    return ok ? 0 : -1;
}

static void usage(void)
{
    fprintf(stderr,
        "usage: z300-scan [options]\n"
        "  -r DPI       resolution: 300 (default) or 600\n"
        "  -g           grayscale\n"
        "  -n           no auto-crop (keep the full sensor frame)\n"
        "  -t SEC       seconds to wait for a sheet (default 60, -1 = forever)\n"
        "  -c N         scan N sheets one after another (0 = until Ctrl+C)\n"
        "  -o FILE      output .pnm (default scan.pnm, '-' = stdout)\n"
        "  --raw FILE   also save unprocessed sensor data\n"
        "  --progress   machine-readable progress on stdout\n"
        "  -d           debug output\n");
}

int main(int argc, char **argv)
{
    z300_scan_opts o = { .dpi = 300, .gray = 0, .autocrop = 1, .paper_timeout_s = 60,
                         .cancel = &cancel_flag, .progress = on_progress };
    const char *out = "scan.pnm", *rawpath = NULL;
    int count = 1;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "-r") && i + 1 < argc) o.dpi = atoi(argv[++i]);
        else if (!strcmp(argv[i], "-g")) o.gray = 1;
        else if (!strcmp(argv[i], "-n")) o.autocrop = 0;
        else if (!strcmp(argv[i], "-t") && i + 1 < argc) o.paper_timeout_s = atoi(argv[++i]);
        else if (!strcmp(argv[i], "-c") && i + 1 < argc) count = atoi(argv[++i]);
        else if (!strcmp(argv[i], "-o") && i + 1 < argc) out = argv[++i];
        else if (!strcmp(argv[i], "--raw") && i + 1 < argc) rawpath = argv[++i];
        else if (!strcmp(argv[i], "--progress")) progress_mode = 1;
        else if (!strcmp(argv[i], "-d")) z300_debug = 1;
        else { usage(); return 2; }
    }
    if ((o.dpi != 300 && o.dpi != 600) || count < 0) {
        usage();
        return 2;
    }
    if (progress_mode && !strcmp(out, "-")) {
        fprintf(stderr, "z300-scan: --progress needs -o FILE\n");
        return 2;
    }
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = on_signal;
    sigaction(SIGINT, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);

    z300_dev *dev;
    int r = z300_open(&dev);
    if (r < 0) {
        emit("ERROR %s", z300_strerror(r), 0, 0);
        fprintf(stderr, "z300-scan: %s\n", z300_strerror(r));
        return 1;
    }
    emit("READY", "", 0, 0);
    int multi = count != 1;
    for (int n = 1; count == 0 || n <= count; n++) {
        if (!progress_mode)
            fprintf(stderr, "Blatt %d: bitte Foto/Dokument oben einlegen ...\n", n);
        uint8_t *raw = NULL;
        size_t len = 0;
        int bpl = 0;
        r = z300_scan_raw(dev, &o, &raw, &len, &bpl);
        if (r == Z300_ERR_CANCELLED) {
            r = Z300_OK;            /* user stop is a normal end */
            break;
        }
        if (r == Z300_ERR_NOPAPER) {
            emit("NOPAPER", "", 0, 0);
            if (!progress_mode)
                fprintf(stderr, "z300-scan: %s\n", z300_strerror(r));
            break;
        }
        if (r < 0) {
            emit("ERROR %s", z300_strerror(r), 0, 0);
            fprintf(stderr, "z300-scan: %s\n", z300_strerror(r));
            break;
        }
        if (rawpath) {
            FILE *f = fopen(rawpath, "wb");
            if (f) {
                fwrite(raw, 1, len, f);
                fclose(f);
                fprintf(stderr, "raw: %s (%d bytes/line)\n", rawpath, bpl);
            }
        }
        z300_image img;
        r = z300_process(raw, len, bpl, &o, &img);
        free(raw);
        if (r < 0) {
            emit("ERROR %s", z300_strerror(r), 0, 0);
            fprintf(stderr, "z300-scan: %s\n", z300_strerror(r));
            break;
        }
        char path[4096];
        if (multi && strcmp(out, "-")) {
            const char *dot = strrchr(out, '.');
            int base = dot ? (int)(dot - out) : (int)strlen(out);
            snprintf(path, sizeof(path), "%.*s-%d%s", base, out, n, dot ? dot : "");
        } else {
            snprintf(path, sizeof(path), "%s", out);
        }
        if (write_pnm(path, &img) < 0) {
            emit("ERROR %s", "could not write output file", 0, 0);
            z300_image_free(&img);
            r = Z300_ERR_PARAM;
            break;
        }
        if (progress_mode) {
            printf("SAVED %s %d %d\n", path, img.width, img.height);
            fflush(stdout);
        } else {
            fprintf(stderr, "gespeichert: %s (%dx%d, %d dpi)\n", path, img.width, img.height, img.dpi);
        }
        z300_image_free(&img);
        if (cancel_flag)
            break;
    }
    z300_close(dev);
    return r < 0 ? 1 : 0;
}
