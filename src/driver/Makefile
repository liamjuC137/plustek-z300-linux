# Plustek ePhoto Z300 driver for Linux (SANE backend + CLI)
CC      ?= gcc
CFLAGS  ?= -O2 -g -Wall -Wextra
CFLAGS  += -fPIC -std=gnu11
LIBS     = -lusb-1.0
MULTIARCH := $(shell dpkg-architecture -qDEB_HOST_MULTIARCH 2>/dev/null || gcc -print-multiarch)

CORE = z300.c z300_image.c
HDRS = z300.h z300_ops.h z300_tables.h

all: z300-scan libsane-z300.so.1

z300-scan: z300_cli.c $(CORE) $(HDRS)
	$(CC) $(CFLAGS) -o $@ z300_cli.c $(CORE) $(LIBS)

libsane-z300.so.1: sane_z300.c $(CORE) $(HDRS)
	$(CC) $(CFLAGS) -shared -Wl,-soname,libsane-z300.so.1 -o $@ sane_z300.c $(CORE) $(LIBS)

clean:
	rm -f z300-scan libsane-z300.so.1

.PHONY: all clean
