# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Observe the live Make process and its jobserver without taking any tokens."""
import fcntl
import json
import os
from pathlib import Path
import re
import stat

level = os.environ['MAKELEVEL']
flags = os.environ['MAKEFLAGS']
auth, = re.findall(r'(?:^| )--jobserver-auth=((?:\\.|[^\s\\])+)', flags)
if auth.startswith('fifo:'):
    endpoint = os.lstat(re.sub(r'\\(.)', r'\1', auth[5:]))
else:
    reader, writer = map(int, auth.split(','))
    endpoint = os.fstat(reader)
    other = os.fstat(writer)
    if (not os.path.samestat(endpoint, other)
            or fcntl.fcntl(reader, fcntl.F_GETFL) & os.O_ACCMODE != os.O_RDONLY
            or fcntl.fcntl(writer, fcntl.F_GETFL) & os.O_ACCMODE != os.O_WRONLY):
        raise SystemExit('invalid jobserver pipe endpoints')
if level not in ('1', '2') or not stat.S_ISFIFO(endpoint.st_mode):
    raise SystemExit('unexpected recursion level or jobserver type')
with Path('../mixed-wire-' + level + '.json').open('x') as stream:
    json.dump({'flags': flags, 'auth': auth, 'includedir': os.environ.get('RMAKE_INCLUDEDIR'),
               'engine': os.readlink(f'/proc/{os.getppid()}/exe'), 'pid': os.getppid(),
               'device': endpoint.st_dev, 'inode': endpoint.st_ino}, stream)
