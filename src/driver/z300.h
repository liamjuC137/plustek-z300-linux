/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Plustek ePhoto Z300 (USB 07b3:143d, Genesys GL84x-family ASIC) - userspace driver core.
 *
 * The scanner protocol was reconstructed from USB captures of the vendor's Windows driver.
 * Scanner setup (registers, motor/gamma/shading tables) is replayed from those captures;
 * image transfer, end-of-page detection and image processing are implemented here.
 */
#ifndef Z300_H
#define Z300_H
#include <stddef.h>
#include <stdint.h>

#define Z300_VID 0x07b3
#define Z300_PID 0x143d

typedef struct z300_dev z300_dev;

typedef struct {
    int width, height;      /* pixels */
    int channels;           /* 3 = RGB, 1 = gray */
    int dpi;
    uint8_t *data;          /* width*height*channels bytes, row-major */
} z300_image;

enum {
    Z300_STAGE_WAITING = 1, /* waiting for a sheet in the feeder */
    Z300_STAGE_SCANNING,    /* sheet is being fed; lines = lines read so far */
    Z300_STAGE_EJECTING     /* image complete, motor stopping / sheet ejecting */
};

typedef struct {
    int dpi;                /* 300 or 600 */
    int gray;               /* 1 = convert to 8-bit gray */
    int autocrop;           /* 1 = crop to the sheet (removes black feed margins) */
    int paper_timeout_s;    /* how long to wait for a sheet to be inserted */
    const volatile int *cancel; /* optional: set to non-zero to abort */
    void (*progress)(void *user, int stage, int lines); /* optional progress callback */
    void *progress_user;
} z300_scan_opts;

enum {
    Z300_OK = 0,
    Z300_ERR_NODEV = -1,
    Z300_ERR_USB = -2,
    Z300_ERR_NOPAPER = -3,
    Z300_ERR_CANCELLED = -4,
    Z300_ERR_NOMEM = -5,
    Z300_ERR_PARAM = -6
};

/* Set to non-zero (or env Z300_DEBUG=1) for protocol tracing on stderr. */
extern int z300_debug;

int  z300_open(z300_dev **out);
void z300_close(z300_dev *dev);
/* Bring the ASIC into the idle state the Windows driver leaves it in (done by z300_open). */
int  z300_init_device(z300_dev *dev);
/* 1 if a sheet is in the feeder slot, 0 if not, <0 on error. */
int  z300_paper_present(z300_dev *dev);
/* Wait for a sheet, feed it through and return the processed image. */
int  z300_scan(z300_dev *dev, const z300_scan_opts *opts, z300_image *img);
/* Like z300_scan but returns the unprocessed sensor data (for debugging). */
int  z300_scan_raw(z300_dev *dev, const z300_scan_opts *opts, uint8_t **raw, size_t *raw_len, int *bpl);
void z300_image_free(z300_image *img);
const char *z300_strerror(int err);

/* Image processing (z300_image.c) */
int  z300_process(const uint8_t *raw, size_t raw_len, int bpl, const z300_scan_opts *opts, z300_image *img);

#endif
