# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
# Release the first recipe during the gate visit. Wait until the shell
# has exited, including the interval before make collects its status.
set -eu
: >gatef
n=0
while [ "$n" -lt 300 ]; do
    if [ -s running ]; then
        read -r pid <running
        if [ ! -d "/proc/$pid" ] || grep -q '^State:.*Z' "/proc/$pid/status" 2>/dev/null; then
            rm running
            exit 0
        fi
    fi
    n=$((n + 1))
    sleep 0.01
done
exit 1
