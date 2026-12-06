#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Run hosted development gates using one frozen Cargo executable."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

from candidate_identity import directory, publish, snapshot


REPORTS = (
    ('catalog-coverage', 'development.json'),
    ('catalog-coverage', 'selfhost.json'),
    ('developer-flows', 'development.json'),
    ('developer-flows', 'selfhost-clean-retry.json'),
)


def identity(candidate):
    return snapshot(candidate) | {'mode': stat.S_IMODE(candidate.stat().st_mode)}


def report_identities(artifacts, expected):
    identities = {}
    for group, name in REPORTS:
        evidence = identities[f'{group}/{name}'] = {}
        try:
            with directory(group, parent=artifacts) as reports:
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                descriptor = os.open(name, flags, dir_fd=reports)
                with os.fdopen(descriptor, 'rb') as stream:
                    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                        raise ValueError('report is not a regular file')
                    raw = stream.read()
            evidence['report_sha256'] = hashlib.sha256(raw).hexdigest()
            report = json.loads(raw)
            observed = report.get('candidate_sha256') if isinstance(report, dict) else None
            if not isinstance(observed, str) or not re.fullmatch(r'[0-9a-f]{64}', observed):
                raise ValueError('missing or invalid candidate SHA-256')
            evidence['candidate_sha256'] = observed
            if observed != expected:
                raise ValueError('candidate SHA-256 differs from the frozen executable')
        except (OSError, ValueError, RecursionError) as error:
            evidence['error'] = str(error)
    return identities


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
                if status == 0:
                    final['report_identities'] = report_identities(artifacts, initial['sha256'])
                publish(reports, 'after-development-gates', final)
    exit_status = 128 - status if status < 0 else status
    if not final['matches_initial']:
        print('Frozen development candidate changed during the gates', file=sys.stderr)
        return exit_status or 1
    for name, report in final.get('report_identities', {}).items():
        if 'error' in report:
            print(f"Development candidate report artifacts/{name}: {report['error']}", file=sys.stderr)
            exit_status = 1
    return exit_status


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (KeyError, OSError, RuntimeError, ValueError) as error:
        raise SystemExit(f'development candidate: {error}') from error
