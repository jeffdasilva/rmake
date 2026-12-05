#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Run hosted development gates using one frozen Cargo executable."""
import argparse
import os
from pathlib import Path
import stat
import subprocess
import sys

from candidate_identity import directory, publish, snapshot


def identity(candidate):
    return snapshot(candidate) | {'mode': stat.S_IMODE(candidate.stat().st_mode)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    candidate = parser.parse_args(argv).candidate.absolute()
    initial = identity(candidate)
    if initial['mode'] != 0o555:
        raise ValueError('frozen development candidate must have mode 0555')
    header = {'schema_version': 1, 'source_commit': os.environ['GITHUB_SHA'],
              'run_id': os.environ['GITHUB_RUN_ID'], 'run_attempt': os.environ['GITHUB_RUN_ATTEMPT']}
    status = None
    with directory(Path('artifacts'), create=True) as artifacts:
        with directory('candidate-identity', parent=artifacts, create=True) as reports:
            publish(reports, 'before-development-gates', header | {
                'point': 'before-development-gates', 'candidate': initial,
            })
            try:
                status = subprocess.run(['make', 'ci', 'test-resource-nproc', 'test-resource-nproc-selfhost',
                                         f'CANDIDATE={candidate}'], check=False).returncode
            finally:
                final = header | {'point': 'after-development-gates', 'make_status': status,
                                  'matches_initial': False}
                try:
                    final['candidate'] = identity(candidate)
                    final['matches_initial'] = final['candidate'] == initial
                except (OSError, RuntimeError, ValueError) as error:
                    final['error'] = str(error)
                publish(reports, 'after-development-gates', final)
    exit_status = 128 - status if status < 0 else status
    if not final['matches_initial']:
        print('Frozen development candidate changed during the gates', file=sys.stderr)
        return exit_status or 1
    return exit_status


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (KeyError, OSError, RuntimeError, ValueError) as error:
        raise SystemExit(f'development candidate: {error}') from error
