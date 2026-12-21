# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Observe a recursive Make invocation, then execute the selected engine."""
import fcntl
import json
import os
from pathlib import Path
import shlex
import stat
import sys


def inspect_jobserver(runtime, flags):
    # The harness starts the outer Make in a new session with standard streams
    # only. Neither inspection path opens the FIFO or reads a job token.
    # Exported MAKEFLAGS escapes blanks and backslashes. Quotes and hash
    # characters in the temporary directory are ordinary filename bytes.
    words = shlex.shlex(flags, posix=True)
    words.whitespace = ' \t'
    words.whitespace_split = True
    words.quotes = words.commenters = ''
    auth, = [arg.split('=', 1)[1] for arg in words if arg.startswith('--jobserver-auth=')]
    if auth.startswith('fifo:'):
        fifo = runtime / 'tmp' / f'GMfifo{os.getpgrp()}'
        if auth != f'fifo:{fifo}':
            raise ValueError('unexpected FIFO owner or temporary directory')
        info = fifo.lstat()
        detail = {'mode': stat.S_IMODE(info.st_mode)}
        if not stat.S_ISFIFO(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600:
            raise ValueError('expected a private jobserver FIFO')
    else:
        read, write = map(int, auth.split(','))
        info, other = os.fstat(read), os.fstat(write)
        access = [fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE for fd in (read, write)]
        detail = {'access': access, 'write_device': other.st_dev, 'write_inode': other.st_ino}
        if (not stat.S_ISFIFO(info.st_mode) or not os.path.samestat(info, other)
                or access != [os.O_RDONLY, os.O_WRONLY]):
            raise ValueError('jobserver pipe endpoints do not agree')
    return {'auth': auth, 'device': info.st_dev, 'inode': info.st_ino, **detail}


def main():
    runtime = Path(os.path.abspath(__file__)).parents[1]
    args = sys.argv[1:]
    record_workdir = args[:1] == ['--record-workdir']
    if record_workdir:
        args = args[1:]
    level = os.environ['MAKELEVEL']
    if level not in (('1', '2', '3', '4', '5') if record_workdir else ('1', '2')):
        raise SystemExit('unexpected submake level')
    binary = runtime / 'bin' / level / 'make'
    flags = os.environ['MAKEFLAGS']
    call = {'level': level, 'flags': flags, 'argv': args, 'binary': str(binary.resolve(strict=True)),
            'group': os.getpgrp()}
    if record_workdir:
        call['workdir'] = Path.cwd().relative_to(runtime / 'work').as_posix()
    try:
        call['jobserver'] = inspect_jobserver(runtime, flags)
    except (OSError, ValueError) as error:
        call['error'] = str(error)
    with (runtime / 'submakes.jsonl').open('a') as trace:
        print(json.dumps(call), file=trace)
    os.execv(binary, [str(binary), *args])


if __name__ == '__main__':
    main()
