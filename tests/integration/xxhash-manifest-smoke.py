# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Generate and check an xxHash checksum manifest with the built CLI."""

import os
from pathlib import Path
import subprocess
import sys

DIRECTORY = Path('checksum-witness')
SPACED = DIRECTORY / 'two words'
ESCAPED = DIRECTORY / 'back\\slash'
MANIFEST = DIRECTORY / 'checksums'
SUMS = b'02cc5d05  checksum-witness/two words\n\\32d153ff  checksum-witness/back\\\\slash\n'
CHECKED = b'checksum-witness/two words: OK\n\\checksum-witness/back\\\\slash: OK\n'
REJECTED = (b'checksum-witness/two words: OK\n\\checksum-witness/back\\\\slash: FAILED\n'
            b'1 computed checksum did NOT match\n')


def run(*args, status=0):
    result = subprocess.run(['./xxhsum', *args], capture_output=True)
    if result.returncode != status or result.stderr:
        raise SystemExit(f'xxhsum {args!r}: status {result.returncode}, stderr {result.stderr!r}')
    return result.stdout


def check():
    if MANIFEST.read_bytes() != SUMS:
        raise SystemExit('the checksum manifest contains unexpected bytes')
    output = run('-c', MANIFEST)
    if output != CHECKED:
        raise SystemExit(f'unexpected checksum verification: {output!r}')
    return output


def generate():
    DIRECTORY.mkdir()
    SPACED.write_bytes(b'')
    ESCAPED.write_bytes(b'abc')
    MANIFEST.write_bytes(run('-H0', SPACED, ESCAPED))
    initial = check()
    before = ESCAPED.stat()
    try:
        ESCAPED.write_bytes(b'ordinary changed contents\n')
        rejected = run('-c', MANIFEST, status=1)
        if rejected != REJECTED:
            raise SystemExit(f'unexpected checksum rejection: {rejected!r}')
    finally:
        ESCAPED.write_bytes(b'abc')
        os.utime(ESCAPED, ns=(before.st_atime_ns, before.st_mtime_ns))
    return initial + rejected + check()


if __name__ == '__main__':
    _, mode = sys.argv
    operations = {'generate': generate, 'verify': check}
    sys.stdout.buffer.write(run('-H0', 'empty.input') + operations[mode]())
