# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
# Keep the archive visible until the later goal releases the worker.
set -eu
: >gatef
n=0
while [ "$n" -lt 300 ]; do
    if test -f published; then exit 0; fi
    n=$((n + 1))
    sleep 0.01
done
exit 1
