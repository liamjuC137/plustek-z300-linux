/* SPDX-License-Identifier: GPL-2.0-or-later */
/* SANE backend "z300" for the Plustek ePhoto Z300 sheet-fed photo scanner (07b3:143d).
 *
 * Built as libsane-z300.so.1 and loaded by SANE's dll backend (/etc/sane.d/dll.d/z300).
 * sane_start() waits for a sheet, scans it completely into memory and post-processes it,
 * so sane_get_parameters() reports the exact (auto-cropped) size afterwards.
 */
#include <sane/sane.h>
#include <sane/saneopts.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include "z300.h"

#define BACKEND_NAME z300
#define STR2(x) #x
#define STR(x) STR2(x)
#define ENTRY(name) sane_z300_##name

#define V_MAJOR 1
#define V_MINOR 0
#define V_BUILD 1

enum {
    OPT_NUM_OPTS = 0,
    OPT_MODE_GROUP,
    OPT_MODE,
    OPT_RESOLUTION,
    OPT_SOURCE,
    OPT_ENHANCE_GROUP,
    OPT_AUTOCROP,
    OPT_PAPER_TIMEOUT,
    NUM_OPTIONS
};

static SANE_String_Const mode_list[] = { SANE_VALUE_SCAN_MODE_COLOR, SANE_VALUE_SCAN_MODE_GRAY, NULL };
static SANE_String_Const source_list[] = { "Sheetfed", NULL };
static const SANE_Word res_list[] = { 2, 300, 600 };
static const SANE_Range timeout_range = { -1, 3600, 1 };

typedef struct {
    SANE_Option_Descriptor opt[NUM_OPTIONS];
    char mode[16];
    SANE_Int resolution;
    SANE_Bool autocrop;
    SANE_Int paper_timeout;

    z300_dev *dev;
    z300_image img;
    size_t pos, total;
    int scanning;
    volatile int cancel;
} z300_handle;

/* The dll backend prefixes "z300:", so frontends see "z300:usb". */
static SANE_Device sane_dev = {
    "usb", "Plustek", "ePhoto Z300", "sheetfed scanner"
};
static const SANE_Device *dev_list[2] = { NULL, NULL };

static void init_options(z300_handle *s)
{
    SANE_Option_Descriptor *o = s->opt;
    memset(o, 0, sizeof(s->opt));

    o[OPT_NUM_OPTS].name = SANE_NAME_NUM_OPTIONS;
    o[OPT_NUM_OPTS].title = SANE_TITLE_NUM_OPTIONS;
    o[OPT_NUM_OPTS].desc = SANE_DESC_NUM_OPTIONS;
    o[OPT_NUM_OPTS].type = SANE_TYPE_INT;
    o[OPT_NUM_OPTS].size = sizeof(SANE_Word);
    o[OPT_NUM_OPTS].cap = SANE_CAP_SOFT_DETECT;

    o[OPT_MODE_GROUP].name = "";
    o[OPT_MODE_GROUP].title = SANE_TITLE_SCAN_MODE;
    o[OPT_MODE_GROUP].type = SANE_TYPE_GROUP;

    o[OPT_MODE].name = SANE_NAME_SCAN_MODE;
    o[OPT_MODE].title = SANE_TITLE_SCAN_MODE;
    o[OPT_MODE].desc = SANE_DESC_SCAN_MODE;
    o[OPT_MODE].type = SANE_TYPE_STRING;
    o[OPT_MODE].size = 16;
    o[OPT_MODE].cap = SANE_CAP_SOFT_SELECT | SANE_CAP_SOFT_DETECT;
    o[OPT_MODE].constraint_type = SANE_CONSTRAINT_STRING_LIST;
    o[OPT_MODE].constraint.string_list = mode_list;

    o[OPT_RESOLUTION].name = SANE_NAME_SCAN_RESOLUTION;
    o[OPT_RESOLUTION].title = SANE_TITLE_SCAN_RESOLUTION;
    o[OPT_RESOLUTION].desc = SANE_DESC_SCAN_RESOLUTION;
    o[OPT_RESOLUTION].type = SANE_TYPE_INT;
    o[OPT_RESOLUTION].unit = SANE_UNIT_DPI;
    o[OPT_RESOLUTION].size = sizeof(SANE_Word);
    o[OPT_RESOLUTION].cap = SANE_CAP_SOFT_SELECT | SANE_CAP_SOFT_DETECT;
    o[OPT_RESOLUTION].constraint_type = SANE_CONSTRAINT_WORD_LIST;
    o[OPT_RESOLUTION].constraint.word_list = res_list;

    o[OPT_SOURCE].name = SANE_NAME_SCAN_SOURCE;
    o[OPT_SOURCE].title = SANE_TITLE_SCAN_SOURCE;
    o[OPT_SOURCE].desc = SANE_DESC_SCAN_SOURCE;
    o[OPT_SOURCE].type = SANE_TYPE_STRING;
    o[OPT_SOURCE].size = 16;
    o[OPT_SOURCE].cap = SANE_CAP_SOFT_SELECT | SANE_CAP_SOFT_DETECT;
    o[OPT_SOURCE].constraint_type = SANE_CONSTRAINT_STRING_LIST;
    o[OPT_SOURCE].constraint.string_list = source_list;

    o[OPT_ENHANCE_GROUP].name = "";
    o[OPT_ENHANCE_GROUP].title = SANE_I18N("Enhancement");
    o[OPT_ENHANCE_GROUP].type = SANE_TYPE_GROUP;

    o[OPT_AUTOCROP].name = "autocrop";
    o[OPT_AUTOCROP].title = SANE_I18N("Auto-crop");
    o[OPT_AUTOCROP].desc = SANE_I18N("Crop the image to the inserted sheet");
    o[OPT_AUTOCROP].type = SANE_TYPE_BOOL;
    o[OPT_AUTOCROP].size = sizeof(SANE_Word);
    o[OPT_AUTOCROP].cap = SANE_CAP_SOFT_SELECT | SANE_CAP_SOFT_DETECT;

    o[OPT_PAPER_TIMEOUT].name = "paper-timeout";
    o[OPT_PAPER_TIMEOUT].title = SANE_I18N("Paper wait timeout");
    o[OPT_PAPER_TIMEOUT].desc = SANE_I18N("Seconds to wait for a sheet to be inserted (-1 = forever)");
    o[OPT_PAPER_TIMEOUT].type = SANE_TYPE_INT;
    o[OPT_PAPER_TIMEOUT].unit = SANE_UNIT_NONE;
    o[OPT_PAPER_TIMEOUT].size = sizeof(SANE_Word);
    o[OPT_PAPER_TIMEOUT].cap = SANE_CAP_SOFT_SELECT | SANE_CAP_SOFT_DETECT | SANE_CAP_ADVANCED;
    o[OPT_PAPER_TIMEOUT].constraint_type = SANE_CONSTRAINT_RANGE;
    o[OPT_PAPER_TIMEOUT].constraint.range = &timeout_range;

    strcpy(s->mode, SANE_VALUE_SCAN_MODE_COLOR);
    s->resolution = 300;
    s->autocrop = SANE_TRUE;
    s->paper_timeout = 60;
}

SANE_Status ENTRY(init)(SANE_Int *version_code, SANE_Auth_Callback authorize)
{
    (void)authorize;
    if (version_code)
        *version_code = SANE_VERSION_CODE(V_MAJOR, V_MINOR, V_BUILD);
    return SANE_STATUS_GOOD;
}

void ENTRY(exit)(void) {}

SANE_Status ENTRY(get_devices)(const SANE_Device ***device_list, SANE_Bool local_only)
{
    (void)local_only;
    /* Probe: try to open the device briefly without running the init sequence would need
     * a separate path; listing it unconditionally keeps detection cheap and frontends
     * get a clear error from sane_open if it is unplugged. */
    dev_list[0] = &sane_dev;
    dev_list[1] = NULL;
    *device_list = dev_list;
    return SANE_STATUS_GOOD;
}

SANE_Status ENTRY(open)(SANE_String_Const name, SANE_Handle *h)
{
    if (name && *name && strcmp(name, sane_dev.name) != 0 && strcmp(name, "z300:usb") != 0)
        return SANE_STATUS_INVAL;
    z300_handle *s = calloc(1, sizeof(*s));
    if (!s)
        return SANE_STATUS_NO_MEM;
    init_options(s);
    int r = z300_open(&s->dev);
    if (r < 0) {
        fprintf(stderr, "[z300] open: %s\n", z300_strerror(r));
        free(s);
        return r == Z300_ERR_NODEV ? SANE_STATUS_ACCESS_DENIED : SANE_STATUS_IO_ERROR;
    }
    *h = s;
    return SANE_STATUS_GOOD;
}

void ENTRY(close)(SANE_Handle h)
{
    z300_handle *s = h;
    if (!s)
        return;
    z300_image_free(&s->img);
    z300_close(s->dev);
    free(s);
}

const SANE_Option_Descriptor *ENTRY(get_option_descriptor)(SANE_Handle h, SANE_Int n)
{
    z300_handle *s = h;
    if (n < 0 || n >= NUM_OPTIONS)
        return NULL;
    return &s->opt[n];
}

SANE_Status ENTRY(control_option)(SANE_Handle h, SANE_Int n, SANE_Action action, void *val, SANE_Int *info)
{
    z300_handle *s = h;
    if (info)
        *info = 0;
    if (n < 0 || n >= NUM_OPTIONS || s->scanning)
        return SANE_STATUS_INVAL;
    if (s->opt[n].type == SANE_TYPE_GROUP)
        return SANE_STATUS_INVAL;

    if (action == SANE_ACTION_GET_VALUE) {
        switch (n) {
        case OPT_NUM_OPTS: *(SANE_Word *)val = NUM_OPTIONS; break;
        case OPT_MODE: strcpy(val, s->mode); break;
        case OPT_RESOLUTION: *(SANE_Word *)val = s->resolution; break;
        case OPT_SOURCE: strcpy(val, source_list[0]); break;
        case OPT_AUTOCROP: *(SANE_Word *)val = s->autocrop; break;
        case OPT_PAPER_TIMEOUT: *(SANE_Word *)val = s->paper_timeout; break;
        default: return SANE_STATUS_INVAL;
        }
        return SANE_STATUS_GOOD;
    }
    if (action == SANE_ACTION_SET_VALUE) {
        switch (n) {
        case OPT_MODE:
            if (strcmp(val, SANE_VALUE_SCAN_MODE_COLOR) && strcmp(val, SANE_VALUE_SCAN_MODE_GRAY))
                return SANE_STATUS_INVAL;
            strcpy(s->mode, val);
            if (info) *info |= SANE_INFO_RELOAD_PARAMS;
            break;
        case OPT_RESOLUTION: {
            SANE_Word v = *(SANE_Word *)val;
            SANE_Word nv = v <= 450 ? 300 : 600;
            if (nv != v && info) *info |= SANE_INFO_INEXACT;
            s->resolution = nv;
            *(SANE_Word *)val = nv;
            if (info) *info |= SANE_INFO_RELOAD_PARAMS;
            break;
        }
        case OPT_SOURCE:
            if (strcmp(val, source_list[0]))
                return SANE_STATUS_INVAL;
            break;
        case OPT_AUTOCROP:
            s->autocrop = *(SANE_Word *)val ? SANE_TRUE : SANE_FALSE;
            if (info) *info |= SANE_INFO_RELOAD_PARAMS;
            break;
        case OPT_PAPER_TIMEOUT:
            s->paper_timeout = *(SANE_Word *)val;
            break;
        default:
            return SANE_STATUS_INVAL;
        }
        return SANE_STATUS_GOOD;
    }
    if (action == SANE_ACTION_SET_AUTO)
        return SANE_STATUS_INVAL;
    return SANE_STATUS_INVAL;
}

SANE_Status ENTRY(get_parameters)(SANE_Handle h, SANE_Parameters *p)
{
    z300_handle *s = h;
    int gray = strcmp(s->mode, SANE_VALUE_SCAN_MODE_GRAY) == 0;
    memset(p, 0, sizeof(*p));
    p->last_frame = SANE_TRUE;
    p->depth = 8;
    p->format = gray ? SANE_FRAME_GRAY : SANE_FRAME_RGB;
    if (s->img.data) {
        p->pixels_per_line = s->img.width;
        p->lines = s->img.height;
        p->bytes_per_line = s->img.width * s->img.channels;
    } else {
        /* estimate before the scan: full sensor width, unknown length */
        p->pixels_per_line = s->resolution == 600 ? 5100 : 2550;
        p->lines = -1;
        p->bytes_per_line = p->pixels_per_line * (gray ? 1 : 3);
    }
    return SANE_STATUS_GOOD;
}

SANE_Status ENTRY(start)(SANE_Handle h)
{
    z300_handle *s = h;
    z300_image_free(&s->img);
    s->pos = s->total = 0;
    s->cancel = 0;
    s->scanning = 1;

    z300_scan_opts o = {
        .dpi = s->resolution,
        .gray = strcmp(s->mode, SANE_VALUE_SCAN_MODE_GRAY) == 0,
        .autocrop = s->autocrop,
        .paper_timeout_s = s->paper_timeout,
        .cancel = &s->cancel,
    };
    int r = z300_scan(s->dev, &o, &s->img);
    if (r < 0) {
        s->scanning = 0;
        if (r == Z300_ERR_NOPAPER) return SANE_STATUS_NO_DOCS;
        if (r == Z300_ERR_CANCELLED) return SANE_STATUS_CANCELLED;
        if (r == Z300_ERR_NOMEM) return SANE_STATUS_NO_MEM;
        return SANE_STATUS_IO_ERROR;
    }
    s->total = (size_t)s->img.width * s->img.height * s->img.channels;
    return SANE_STATUS_GOOD;
}

SANE_Status ENTRY(read)(SANE_Handle h, SANE_Byte *buf, SANE_Int max_len, SANE_Int *len)
{
    z300_handle *s = h;
    *len = 0;
    if (!s->scanning)
        return SANE_STATUS_CANCELLED;
    if (s->pos >= s->total) {
        s->scanning = 0;
        return SANE_STATUS_EOF;
    }
    size_t n = s->total - s->pos;
    if (n > (size_t)max_len)
        n = (size_t)max_len;
    memcpy(buf, s->img.data + s->pos, n);
    s->pos += n;
    *len = (SANE_Int)n;
    return SANE_STATUS_GOOD;
}

void ENTRY(cancel)(SANE_Handle h)
{
    z300_handle *s = h;
    s->cancel = 1;
    s->scanning = 0;
}

SANE_Status ENTRY(set_io_mode)(SANE_Handle h, SANE_Bool non_blocking)
{
    (void)h;
    return non_blocking ? SANE_STATUS_UNSUPPORTED : SANE_STATUS_GOOD;
}

SANE_Status ENTRY(get_select_fd)(SANE_Handle h, SANE_Int *fd)
{
    (void)h;
    (void)fd;
    return SANE_STATUS_UNSUPPORTED;
}
