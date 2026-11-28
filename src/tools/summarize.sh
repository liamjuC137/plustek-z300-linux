#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Summarize a decoded capture log: transfer type counts and the log with polling lines collapsed.
f="$1"
echo "== counts"
awk '{print $3, $4, $6, $7}' "$f" | sort | uniq -c | sort -rn | head -30
echo "== collapsed log"
grep -v -E 'wVal=008e wIdx=3222|wVal=018e wIdx=0122' "$f" | awk '
  /BULK IN/ { n++; bytes += substr($6,5); next }
  { if (n) { printf("    ... %d BULK IN, %d bytes\n", n, bytes); n=0; bytes=0 } print }
  END { if (n) printf("    ... %d BULK IN, %d bytes\n", n, bytes) }'
