# SPDX-License-Identifier: GPL-3.0-or-later
import os
from pathlib import Path
import sys

base = 1680300000000000000
mode = sys.argv[1]
peer = Path("peer.mk")
backing = Path("backing.mk")
assert peer.is_symlink() and peer.readlink() == backing


def set_clock(path, offset, *, follow_symlinks=True):
    wanted = base + offset
    os.utime(path, ns=(wanted, wanted), follow_symlinks=follow_symlinks)
    actual = path.stat(follow_symlinks=follow_symlinks).st_mtime_ns
    assert actual == wanted


if mode == "init":
    for name in ("owner.mk", "third.mk", "backing.mk"):
        set_clock(Path(name), 0)
    set_clock(peer, int(sys.argv[2]), follow_symlinks=False)
elif mode == "advance-link":
    set_clock(peer, 1, follow_symlinks=False)
elif mode == "advance-backing":
    set_clock(backing, 1)
else:
    assert mode == "show"

state = f"link={peer.lstat().st_mtime_ns}\nbacking={backing.stat().st_mtime_ns}\n"
Path("clock-state").write_text(state)
if mode == "show":
    print(state, end="")
