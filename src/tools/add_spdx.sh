#!/bin/bash
# Add SPDX license identifiers to source files that lack one.
cd "$(dirname "$0")/.."
for f in driver/*.c driver/*.h; do
  grep -q SPDX-License-Identifier "$f" || sed -i '1i /* SPDX-License-Identifier: GPL-2.0-or-later */' "$f"
done
for f in tools/*.py; do
  grep -q SPDX-License-Identifier "$f" && continue
  if head -1 "$f" | grep -q '^#!'; then
    sed -i '1a # SPDX-License-Identifier: GPL-2.0-or-later' "$f"
  else
    sed -i '1i # SPDX-License-Identifier: GPL-2.0-or-later' "$f"
  fi
done
for f in tools/*.sh packaging/*.sh; do
  grep -q SPDX-License-Identifier "$f" || sed -i '1a # SPDX-License-Identifier: GPL-2.0-or-later' "$f"
done
