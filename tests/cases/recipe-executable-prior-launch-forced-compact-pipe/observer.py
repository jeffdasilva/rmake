# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Check forced recheck diagnostics after actual compact-pipe child launches."""
import os
from pathlib import Path
import shutil
import subprocess
import sys


def observe(make, witness, name, limit, flags, failure, recursive, stdout, stderr):
    directory = Path(name)
    directory.mkdir()
    recipe_name = 'child.mk' if recursive else 'Makefile'
    recipe = f'inner:\n\t@+./prior\n\t@-+./{failure}\n\t@+./done\n'
    (directory / recipe_name).write_text(recipe)
    if recursive:
        (directory / 'Makefile').write_text('all:\n\t@+$(MAKE) --no-print-directory -f child.mk inner\n')
    for program in ('prior', 'done'):
        shutil.copy2(witness, directory / program)
    (directory / 'denied').write_text('not executable\n')
    environment = os.environ.copy()
    for inherited in ('MAKEFLAGS', 'MFLAGS', 'GNUMAKEFLAGS', 'MAKELEVEL', 'MAKEOVERRIDES'):
        environment.pop(inherited, None)
    command = ['/usr/bin/prlimit', f'--nofile={limit}:{limit}', '--', make,
               '-rR', '--no-print-directory', '-j2', '--jobserver-style=pipe',
               *flags, 'all' if recursive else 'inner']
    result = subprocess.run(command, cwd=directory, env=environment,
                            capture_output=True, timeout=4, check=False)
    assert (result.returncode, result.stdout, result.stderr) == (0, stdout, stderr), result
    assert (directory / 'prior.marker').read_bytes() == b'ran\n'
    assert not (directory / 'prior').exists()
    assert (directory / 'completed').read_bytes() == b'ran\n'


def main(make):
    witness = Path('witness')
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-O2',
                    'witness.c', '-o', str(witness)], check=True, timeout=4)
    make = os.path.abspath(make)
    observe(make, witness, 'dry', 7, ('-n', '-Onone'), 'missing', False,
            b'./prior\n./missing\n./done\n',
            b'prior err\nmake: ./missing: No such file or directory\n'
            b'make: ./prior: No such file or directory\n'
            b'make: [Makefile:3: inner] Error 127 (ignored)\n')
    print('verified owned dry-run at seven descriptors')
    observe(make, witness, 'query', 9, ('-q', '-Otarget'), 'denied', True, b'',
            b'prior err\nmake[1]: ./denied: Permission denied\n'
            b'make[1]: ./prior: No such file or directory\n'
            b'make[1]: [child.mk:3: inner] Error 127 (ignored)\n')
    print('verified recursive query at nine descriptors')
    observe(make, witness, 'touch', 8, ('-t', '-Oline'), 'denied', False, b'',
            b'prior err\nmake: ./denied: Permission denied\n'
            b'make: ./prior: No such file or directory\n'
            b'make: [Makefile:3: inner] Error 127 (ignored)\n')
    print('verified owned touch at eight descriptors')


if __name__ == '__main__':
    main(sys.argv[1])
