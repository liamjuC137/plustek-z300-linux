/* SPDX-License-Identifier: GPL-2.0-or-later */
/* z300-scan: command line scanning for the Plustek ePhoto Z300.
 *
 *   z300-scan [-r 300|600] [-g] [-n] [-t seconds] [-c count] [--raw FILE] [-o FILE.pnm]
 *
 * Waits for a sheet in the feeder, scans it and writes a PNM (P6 colour / P5 gray).
 * With -c N it scans N sheets (FILE gets -1, -2 ... suffixes).
 */
#include "z300.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <signal.h>

static volatile int cancel_flag = 0;
static void on_sigint(int s) { (void)s; cancel_flag = 1; }

static int write_pnm(const char *path, const z300_image *img)
{
    FILE *f = strcmp(path, "-") ? fopen(path, "wb") : stdout;
    if (!f) {
        perror(path);
        return -1;
    }
    fprintf(f, "P%c\n# Plustek ePhoto Z300, %d dpi\n%d %d\n255\n",
            img->channels == 3 ? '6' : '5', img->dpi, img->width, img->height);
    fwrite(img->data, 1, (size_t)img->width * img->height * img->channels, f);
    if (f != stdout)
        fclose(f);
    return 0;
}

static void usage(void)
{
    fprintf(stderr,
        "usage: z300-scan [options]\n"
        "  -r DPI       resolution: 300 (default) or 600\n"
        "  -g           grayscale\n"
        "  -n           no auto-crop (keep the full sensor frame)\n"
        "  -t SEC       seconds to wait for a sheet (default 60, -1 = forever)\n"
        "  -c N         scan N sheets one after another\n"
        "  -o FILE      output .pnm (default scan.pnm, '-' = stdout)\n"
        "  --raw FILE   also save unprocessed sensor data\n"
        "  -d           debug output\n");
}

int main(int argc, char **argv)
{
    z300_scan_opts o = { .dpi = 300, .gray = 0, .autocrop = 1, .paper_timeout_s = 60, .cancel = &cancel_flag };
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
        else if (!strcmp(argv[i], "-d")) z300_debug = 1;
        else { usage(); return 2; }
    }
    if (o.dpi != 300 && o.dpi != 600) {
        usage();
        return 2;
    }
    signal(SIGINT, on_sigint);

    z300_dev *dev;
    int r = z300_open(&dev);
    if (r < 0) {
        fprintf(stderr, "z300-scan: %s\n", z300_strerror(r));
        return 1;
    }
    for (int n = 1; n <= count; n++) {
        fprintf(stderr, "Blatt %d: bitte Foto/Dokument oben einlegen ...\n", n);
        uint8_t *raw = NULL;
        size_t len = 0;
        int bpl = 0;
        r = z300_scan_raw(dev, &o, &raw, &len, &bpl);
        if (r < 0) {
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
            fprintf(stderr, "z300-scan: %s\n", z300_strerror(r));
            break;
        }
        char path[4096];
        if (count > 1 && strcmp(out, "-")) {
            const char *dot = strrchr(out, '.');
            int base = dot ? (int)(dot - out) : (int)strlen(out);
            snprintf(path, sizeof(path), "%.*s-%d%s", base, out, n, dot ? dot : "");
        } else {
            snprintf(path, sizeof(path), "%s", out);
        }
        write_pnm(path, &img);
        fprintf(stderr, "gespeichert: %s (%dx%d, %d dpi)\n", path, img.width, img.height, img.dpi);
        z300_image_free(&img);
    }
    z300_close(dev);
    return r < 0 ? 1 : 0;
}
