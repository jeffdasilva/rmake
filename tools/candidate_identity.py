# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Record the executable on disk around the hosted self-host build."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys


POINTS = ('before-selfhost', 'before-catalog-build', 'after-catalog-build')


@contextmanager
def directory(path, *, parent=None, create=False):
    if create:
        try:
            os.mkdir(path, dir_fd=parent)
        except FileExistsError:
            pass
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


def file_identity(metadata):
    return {
        'device': metadata.st_dev,
        'inode': metadata.st_ino,
        'size': metadata.st_size,
        'mtime_ns': metadata.st_mtime_ns,
        'ctime_ns': metadata.st_ctime_ns,
    }


def snapshot(candidate):
    path = candidate.absolute()
    resolved = path.resolve(strict=True)
    descriptor = os.open(resolved, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, 'rb') as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError('candidate is not a regular file')
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        identity = file_identity(os.fstat(stream.fileno()))
        if (identity != file_identity(before) or resolved != path.resolve(strict=True)
                or identity != file_identity(path.stat())):
            raise ValueError('candidate changed during observation')
    return {'path': str(path), 'resolved_path': str(resolved), 'sha256': digest, **identity}


def publish(parent, point, evidence):
    filename = f'{point}.json'
    temporary = f'.{filename}.{os.getpid()}.tmp'
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    descriptor = os.open(temporary, flags, mode=0o644, dir_fd=parent)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            json.dump(evidence, stream, indent=2)
            stream.write('\n')
        # Publish the complete record without replacing an existing entry.
        os.link(temporary, filename, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
    finally:
        os.unlink(temporary, dir_fd=parent)


def record(root, point, candidate, environment):
    run = environment.get('GITHUB_RUN_ID', '')
    attempt = environment.get('GITHUB_RUN_ATTEMPT', '')
    checkout = environment.get('GITHUB_SHA', '')
    if not (re.fullmatch(r'[0-9]+', run) and re.fullmatch(r'[0-9]+', attempt)
            and re.fullmatch(r'[0-9a-f]{40}', checkout)):
        raise ValueError('missing GitHub Actions run or checkout identity')
    marker = f'ci-candidate-identity-{run}-{attempt}'
    with directory(root / '.tools') as tools, directory(marker, parent=tools):
        evidence = {'schema_version': 1, 'point': point, 'run_id': run,
                    'run_attempt': attempt, 'source_commit': checkout}
        try:
            evidence['candidate'] = snapshot(root / candidate)
        except (OSError, RuntimeError, ValueError) as error:
            evidence['error'] = str(error)
        with directory(root / 'artifacts', create=True) as artifacts:
            with directory('candidate-identity', parent=artifacts, create=True) as reports:
                publish(reports, point, evidence)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('point', choices=POINTS)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args(argv)
    try:
        record(Path.cwd(), args.point, args.candidate, os.environ)
    except (OSError, ValueError) as error:
        print(f'candidate identity {args.point}: {error}', file=sys.stderr)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
