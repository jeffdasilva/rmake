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
DEBUG_EXECUTABLE = Path('target/debug/rmake')
DEPS_EXECUTABLE = re.compile(r'rmake-[0-9a-f]{16}')
MAX_DEPS_SCANNED = 4096
MAX_DEPS_RECORDED = 64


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


def link_identity(metadata):
    return {**file_identity(metadata), 'link_count': metadata.st_nlink}


def cargo_debug_deps(root, candidate):
    if candidate is None:
        raise ValueError('candidate identity unavailable')
    with directory(root / 'target') as target, directory('debug', parent=target) as debug:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        descriptor = os.open('rmake', flags, dir_fd=debug)
        try:
            before = os.fstat(descriptor)
            if (not stat.S_ISREG(before.st_mode)
                    or any(candidate[key] != value for key, value in file_identity(before).items())):
                raise ValueError('candidate changed before Cargo deps observation')
            with directory('deps', parent=debug) as deps:
                deps_before = file_identity(os.fstat(deps))
                records = []
                with os.scandir(deps) as entries:
                    for count, entry in enumerate(entries, start=1):
                        if count > MAX_DEPS_SCANNED:
                            raise ValueError('Cargo deps directory scan limit reached')
                        if not DEPS_EXECUTABLE.fullmatch(entry.name):
                            continue
                        metadata = entry.stat(follow_symlinks=False)
                        if not stat.S_ISREG(metadata.st_mode):
                            continue
                        if len(records) == MAX_DEPS_RECORDED:
                            raise ValueError('Cargo deps executable record limit reached')
                        records.append({'name': entry.name, **link_identity(metadata)})
                if deps_before != file_identity(os.stat('deps', dir_fd=debug, follow_symlinks=False)):
                    raise ValueError('Cargo deps directory changed during observation')
            identity = link_identity(before)
            if (identity != link_identity(os.fstat(descriptor))
                    or identity != link_identity(os.stat('rmake', dir_fd=debug, follow_symlinks=False))):
                raise ValueError('candidate changed during Cargo deps observation')
            named_debug = os.stat('debug', dir_fd=target, follow_symlinks=False)
            if (not os.path.samestat(os.fstat(debug), named_debug)
                    or not os.path.samestat(os.fstat(target), (root / 'target').lstat())):
                raise ValueError('Cargo target directory changed during observation')
        finally:
            os.close(descriptor)
    return {'candidate': {'sha256': candidate['sha256'], **identity},
            'entries': sorted(records, key=lambda entry: entry['name'])}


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
        header = {'schema_version': 1, 'point': point, 'run_id': run,
                  'run_attempt': attempt, 'source_commit': checkout}
        evidence = header.copy()
        path = root / candidate
        try:
            evidence['candidate'] = snapshot(path)
        except (OSError, RuntimeError, ValueError) as error:
            evidence['error'] = str(error)
        with directory(root / 'artifacts', create=True) as artifacts:
            with directory('candidate-identity', parent=artifacts, create=True) as reports:
                publish(reports, point, evidence)
                if path.absolute() == (root / DEBUG_EXECUTABLE).absolute():
                    try:
                        companion = cargo_debug_deps(root, evidence.get('candidate'))
                    except (OSError, RuntimeError, ValueError) as error:
                        companion = {'unavailable': str(error)}
                    publish(reports, f'{point}-cargo-debug-deps', header | companion)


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
