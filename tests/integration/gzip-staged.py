# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
# Run the installed gzip commands with no host gzip on PATH.
import os
from pathlib import Path
import subprocess

env = dict(os.environ, PATH=str(Path('stage/usr/local/bin').resolve(strict=True)))
payload = b'gzip staged integration witness\n'


def run(*args, data=None):
    result = subprocess.run(args, input=data, env=env, capture_output=True, check=True)
    if result.stderr:
        raise SystemExit(result.stderr.decode('ascii', errors='backslashreplace'))
    return result.stdout


version = run('gzip', '--version').splitlines()[0]
if version != b'gzip 1.14':
    raise SystemExit('unexpected installed gzip version')
frame = run('gzip', '-n', '-c', data=payload)
if frame[:3] != b'\x1f\x8b\x08' or frame[9:10] != b'\xff':
    raise SystemExit('gzip did not emit the rebuilt OS byte')
for args in (('gunzip', '-c'), ('zcat',), ('uncompress', '-c')):
    if run(*args, data=frame) != payload:
        raise SystemExit(args[0] + ' did not recover the staged payload')
print('gzip 1.14')
print('os-byte=255')
print('gunzip, zcat, uncompress: gzip staged integration witness')
