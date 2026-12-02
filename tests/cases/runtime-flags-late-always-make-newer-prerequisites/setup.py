# SPDX-License-Identifier: GPL-3.0-or-later
import os
from pathlib import Path

for name, content, seconds in (
    ("older", b"older\n", 946_684_799),
    ("steady", b"already built\n", 946_684_800),
    ("newer", b"newer\n", 946_684_801),
):
    path = Path(name)
    path.write_bytes(content)
    path.chmod(0o644)
    timestamp = seconds * 1_000_000_000
    os.utime(path, ns=(timestamp, timestamp))
