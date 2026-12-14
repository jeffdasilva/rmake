# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Exact GNU comparisons for compact pipe startup, recursion and token ownership."""
import argparse
import base64
import hashlib
import json
import os
import shutil
from pathlib import Path
import tempfile

import conformance as h
import oracle

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/resource-fd-pipe"
MODELS = FIXTURES / "models.json"


def file_record(value):
    raw = value.encode()
    return {'type': 'file', 'mode': 0o644, 'size': len(raw),
            'sha256': hashlib.sha256(raw).hexdigest(), 'content': base64.b64encode(raw).decode()}


def run(row, root, runtime, binaries, compiler, *, stop_on_unexpected_gnu=False):
    path = root / row['id']
    path.mkdir()
    for name, value in row['files'].items():
        (path / name).write_text(value)
    compilation = None
    if row.get('borrowed'):
        shutil.copyfile(FIXTURES / 'launch.py', path / 'launch.py')
        command = [compiler, '-std=c11', '-Wall', '-Wextra', '-Werror', '-O2',
                   '-o', str(path / 'wire'), str(FIXTURES / 'wire.c')]
        out, err, status, bound, left = h.capture(
            command, path, {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'}, 10)
        if status or bound or left:
            raise h.HarnessError(f'original spool witness compilation failed: {status}, {err!r}')
        compilation = {'command': command, 'stdout_hex': out.hex(), 'stderr_hex': err.hex(),
                       'binary_sha256': h.sha256_file(path / 'wire')}
    h.validate_fixture(path)
    case = h.Case(path, row['id'], 'resource.pool', 'required', tuple(row['args']), 6, {}, {})
    observations = []
    unexpected_gnu = None
    for ordinal, binary in enumerate(binaries, 1):
        h.reset_workspace(case, runtime, binary)
        roots = {name: runtime / name for name in ('work', 'home', 'tmp', 'bin')}
        expected = h.snapshot(roots)
        expected['bin/make'] = {'type': 'symlink', 'mode': 0o777, 'target': str(binary)}
        for name, value in row['created'].items():
            expected['work/' + name] = file_record(value)
        nofile = row['nofile']
        program = [str(roots['bin'] / 'make'), *case.args]
        if row.get('borrowed'):
            command = ['/usr/bin/python3', 'launch.py', str(nofile), row['borrowed'], *program]
        else:
            command = ['/usr/bin/prlimit', f'--nofile={nofile}:{nofile}', '--', *program]
        out, err, status, bound, left = h.capture(
            command, roots['work'], h.clean_environment(runtime), case.timeout,
            merged=row.get('merged', False))
        filesystem = h.snapshot(roots)
        errors = [key for key, bad in (
            ('stdout', out != row['stdout'].encode()), ('stderr', err != row['stderr'].encode()),
            ('status', status != row['status']), ('process bounds', bool(bound or left)),
            ('complete filesystem', filesystem != expected),
        ) if bad]
        observations.append({'command': command, 'stdout_hex': out.hex(), 'stderr_hex': err.hex(),
                             'status': status, 'bound': bound, 'leftovers': left,
                             'filesystem': filesystem, 'expected_filesystem': expected, 'errors': errors})
        unexpected_repeat = ordinal == 2 and observations[0] != observations[1]
        if stop_on_unexpected_gnu and ordinal <= 2 and (errors or unexpected_repeat):
            unexpected_gnu = ordinal
            break
    gnu2 = len(observations) >= 2 and observations[0] == observations[1] and not observations[0]['errors']
    record = {'model': row, 'gnu2_qualified': gnu2,
              'passed': gnu2 and all(not item['errors'] for item in observations),
              'observations': observations, 'compilation': compilation}
    if unexpected_gnu is not None:
        record['unexpected_gnu'] = unexpected_gnu
    return record


def select_models(case_ids=()):
    data = json.loads(MODELS.read_bytes())
    if data['schema_version'] != 1:
        raise h.HarnessError('unsupported original descriptor spool model schema')
    models = [row for row in data['models'] if not case_ids or row['id'] in case_ids]
    if not models or set(case_ids) - {row['id'] for row in models}:
        raise h.HarnessError('unknown or empty finite pool case selection')
    return models


def run_campaign(models, binaries, compiler, *, stop_on_unexpected_gnu=False):
    previous_umask = os.umask(0o022)
    try:
        with tempfile.TemporaryDirectory(prefix='rmake-low-fd-pools-') as temporary:
            root = Path(temporary)
            runtime = root / 'runtime'
            runtime.mkdir()
            records = []
            for row in models:
                record = run(row, root, runtime, binaries, compiler,
                             stop_on_unexpected_gnu=stop_on_unexpected_gnu)
                records.append(record)
                if 'unexpected_gnu' in record:
                    break
    finally:
        os.umask(previous_umask)
    for row in records:
        print(row['model']['id'], 'GNU2', row['gnu2_qualified'], 'match', row['passed'],
              [item['errors'] for item in row['observations']], flush=True)
    totals = {'cases': len(records), 'gnu2': sum(row['gnu2_qualified'] for row in records),
              'pass': sum(row['passed'] for row in records), 'fail': sum(not row['passed'] for row in records)}
    report = {'records': records, 'totals': totals,
              'passed': not totals['fail'], 'model_sha256': h.sha256_file(MODELS),
              'driver_sha256': h.sha256_file(Path(__file__)),
              'witness_sha256': h.sha256_file(FIXTURES / 'wire.c'),
              'launcher_sha256': h.sha256_file(FIXTURES / 'launch.py'),
              'functional_cpu_affinity': sorted(os.sched_getaffinity(0)),
              'binaries': {str(path): h.sha256_file(path) for path in binaries}}
    if 'unexpected_gnu' in records[-1]:
        record = records[-1]
        report['unexpected_gnu'] = {'case': record['model']['id'], 'run': record['unexpected_gnu']}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--oracle', type=Path, default=ROOT / '.tools/oracle/bin/make')
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--oracle-only', action='store_true')
    parser.add_argument('--report', type=Path, default=ROOT / 'artifacts/resource-fd-pipe/campaign.json')
    parser.add_argument('--case', action='append', default=[])
    parser.add_argument('--cc', default='cc')
    options = parser.parse_args()
    if options.oracle_only == (options.candidate is not None):
        parser.error('supply either --candidate or --oracle-only')
    reference = options.oracle.resolve()
    profile = oracle.verify(reference)
    binaries = [reference, reference]
    if options.candidate is not None:
        binaries.append(options.candidate.resolve())
    models = select_models(options.case)
    compiler = shutil.which(options.cc)
    if compiler is None and any(row.get('borrowed') for row in models):
        raise h.HarnessError('selected spool witnesses require a C compiler')
    report = run_campaign(models, binaries, compiler)
    report['oracle_profile'] = profile['profile_id']
    options.report.parent.mkdir(parents=True, exist_ok=True)
    with options.report.open('w') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print('Low descriptor pipe gate', report['totals'], flush=True)
    return int(not report['passed'])


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (h.HarnessError, oracle.OracleError, OSError, KeyError, ValueError) as error:
        raise SystemExit(f'low descriptor pipe gate: {error}') from error
