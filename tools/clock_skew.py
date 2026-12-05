#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Compare exact clock-skew diagnostics on trusted fixed-time Makefiles."""

import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile
import tomllib

import conformance as harness
import oracle

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests/clock-skew'
EPOCH_NS = 1_600_000_000_000_000_000
OLD = -5_000_000_000


def stamp(path, offset):
    time = EPOCH_NS + offset
    os.utime(path, ns=(time, time), follow_symlinks=False)


def input_path(root, name):
    path = Path(name)
    if path.is_absolute() or not path.parts or '..' in path.parts:
        raise harness.HarnessError(f'invalid clock fixture input path: {name}')
    return root / path


def materialize(model, directory, preload):
    directory.mkdir()
    main = directory / 'Makefile'
    main.write_text(model['makefile'], encoding='utf-8')
    stamp(main, model.get('main_time', OLD))
    for name, spec in model.get('inputs', {}).items():
        offset, content = (spec, b'') if isinstance(spec, int) else (spec[0], bytes.fromhex(spec[1]))
        path = input_path(directory, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        stamp(path, offset)
    for name, (referent, offset) in model.get('symlinks', {}).items():
        path = input_path(directory, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(referent)
        stamp(path, offset)
    harness.validate_fixture(directory)
    for name, offset in model.get('directory_times', {}).items():
        path = input_path(directory, name)
        if path.is_symlink() or not path.is_dir():
            raise harness.HarnessError(f'clock fixture directory does not exist: {name}')
        stamp(path, offset)
    environment = {'LD_PRELOAD': str(preload), 'RMAKE_TEST_CLOCK': model.get('clock', 'fixed')}
    if 'clock_reads' in model:
        environment['RMAKE_TEST_CLOCK_TRACE'] = '1'
    return harness.Case(
        directory, model['id'], 'filesystem.clock-skew', 'required',
        ('-rR', '--no-print-directory', *model.get('args', ())), 10, environment,
        {'exit_code': model['exit_code'], 'stdout': model['output'], 'stderr': ''}, 'merged',
    )


def read_input_mtimes(work, names, times):
    for name in names:
        try:
            times[name] = input_path(work, name).lstat().st_mtime_ns
        except FileNotFoundError:
            times[name] = None


def observe(model, case, workspace, executable, *, record=None):
    harness.reset_workspace(case, workspace, executable)
    work = workspace / 'work'
    roots = {name: workspace / name for name in ('work', 'home', 'tmp')}
    for name, (_, offset) in model.get('symlinks', {}).items():
        stamp(work / name, offset)
    if record is not None:
        offsets = {'Makefile': model.get('main_time', OLD)}
        offsets.update((name, spec if isinstance(spec, int) else spec[0])
                       for name, spec in model.get('inputs', {}).items())
        offsets.update((name, offset) for name, (_, offset) in model.get('symlinks', {}).items())
        offsets.update(model.get('directory_times', {}))
        expected = {name: EPOCH_NS + offset for name, offset in offsets.items()}
        actual = {}
        record.update(expected_mtime_ns=expected, input_mtime_ns=actual)
        final_offsets = model.get('final_mtimes', {})
        if final_offsets:
            if final_offsets.keys() - expected.keys():
                raise harness.HarnessError('final timestamps refer to undeclared inputs')
            record['expected_final_mtime_ns'] = {
                **expected, **{name: EPOCH_NS + offset for name, offset in final_offsets.items()}
            }
        read_input_mtimes(work, expected, actual)
        if actual != expected:
            wrong = [name for name in expected if actual[name] != expected[name]]
            raise harness.HarnessError(f'prepared input timestamps differ from model: {wrong}')
        if model.get('unchanged_filesystem'):
            record['expected_filesystem'] = harness.snapshot(roots)
        record['capture_started'] = True
    out, err, status, limit, leftovers = harness.capture(
        [str(workspace / 'bin' / 'make'), *case.args], work,
        harness.clean_environment(workspace, case.environment), case.timeout, merged=True,
    )
    if record is not None:
        record.update(stdout_hex=out.hex(), stderr_hex=err.hex(), returncode=status,
                      limit=limit, leftover_processes=leftovers)
    files = harness.snapshot(roots)
    if record is not None:
        record['filesystem'] = files
        if 'expected_filesystem' in record or 'expected_final_mtime_ns' in record:
            final = record['final_input_mtime_ns'] = {}
            read_input_mtimes(work, record['expected_mtime_ns'], final)
    return harness.Observation(out, err, status, limit, files, leftovers)


def clock_read_errors(model, observation):
    if 'clock_reads' in model:
        expected = b'realtime\n' * model['clock_reads']
        recorded = observation.filesystem.get('work/clock-events', {}).get('content', '')
        if base64.b64decode(recorded) != expected:
            return ['oracle disagrees with expected clock read count']
    return []


def final_clock_errors(record):
    if record is None or 'expected_final_mtime_ns' not in record:
        return []
    final = record['final_input_mtime_ns']
    wrong = [
        name for name, stamp in record['expected_final_mtime_ns'].items()
        if final[name] != stamp
    ]
    return [f'final input timestamps differ from model: {wrong}'] if wrong else []


def compare_guarded(model, fixture, workspace, preload, identities):
    row = {'case': model['id'], 'errors': [], 'observations': {}}
    try:
        case = materialize(model, fixture, preload)
    except (harness.HarnessError, OSError, ValueError) as error:
        row['errors'] = [f'fixture: {error}']
        row['observation_error'] = 'fixture'
        return row
    row.update(argv=case.args, timeout_seconds=case.timeout)
    reference = None
    for label, role in (('gnu-1', 'oracle'), ('gnu-2', 'oracle'), ('candidate', 'candidate')):
        record = row['observations'][label] = {'capture_started': False}
        try:
            observed = observe(model, case, workspace, Path(identities[role]['path']), record=record)
        except (harness.HarnessError, OSError, ValueError, subprocess.SubprocessError) as error:
            row['errors'] = [f'{label}: {error}']
            row['observation_error'] = label
            break
        errors = final_clock_errors(record)
        if 'expected_filesystem' in record:
            if observed.filesystem != record['expected_filesystem']:
                errors.append('filesystem changed in a model with no recipe effects')
            if ('expected_final_mtime_ns' not in record
                    and record['final_input_mtime_ns'] != record['expected_mtime_ns']):
                errors.append('input timestamps changed in a model with no recipe effects')
        if role == 'oracle':
            errors += harness.expectation_errors(case, observed) + clock_read_errors(model, observed)
            if reference is not None:
                errors += harness.differences(reference, observed)
            if errors:
                row['errors'] = [f'{label}: {error}' for error in errors]
                row['unexpected_gnu'] = {'run': 1 if reference is None else 2}
                break
        else:
            row['errors'] = harness.differences(reference, observed) + errors
        if reference is None:
            reference = observed
    return row


def check(models, identities, artifacts, *, stop_on_unexpected_gnu=False):
    rows = []
    with tempfile.TemporaryDirectory(prefix='rmake-clock-skew-') as temporary:
        root = Path(temporary)
        preload = root / 'clock.so'
        subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC', '-o', str(preload),
                        str(FIXTURE / 'clock.c'), '-ldl'], check=True)
        workspace = root / 'execution'
        workspace.mkdir()
        for model in models:
            fixture = root / model['id']
            if stop_on_unexpected_gnu:
                row = compare_guarded(model, fixture, workspace, preload, identities)
            else:
                case = materialize(model, fixture, preload)
                reference_clocks = {} if 'final_mtimes' in model else None
                candidate_clocks = {} if 'final_mtimes' in model else None
                reference = observe(model, case, workspace, Path(identities['oracle']['path']),
                                    record=reference_clocks)
                candidate = observe(model, case, workspace, Path(identities['candidate']['path']),
                                    record=candidate_clocks)
                errors = harness.expectation_errors(case, reference)
                errors += harness.differences(reference, candidate) + clock_read_errors(model, reference)
                errors += final_clock_errors(reference_clocks) + final_clock_errors(candidate_clocks)
                row = {'case': case.id, 'errors': errors}
                if errors:
                    artifact = harness.save_artifact(artifacts, case, workspace, identities,
                                                     reference, candidate, errors, 'FAIL')
                    row['artifact'] = str(artifact)
            rows.append(row)
            print(f'{"FAIL" if row["errors"] else "PASS"} {row["case"]}'
                  + (': ' + ', '.join(row['errors']) if row['errors'] else ''), flush=True)
            if 'unexpected_gnu' in row or 'observation_error' in row:
                break
    failed = sum(bool(row['errors']) for row in rows)
    print(f'Clock skew: pass={len(rows) - failed}, fail={failed}', flush=True)
    return {'identities': identities, 'passed': len(rows) - failed, 'failed': failed, 'cases': rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--self-test', action='store_true')
    mode.add_argument('--candidate', type=Path)
    parser.add_argument('--oracle', type=Path, default=ROOT / '.tools/oracle/bin/make')
    parser.add_argument('--case', action='append', default=[])
    parser.add_argument('--artifacts', type=Path, default=ROOT / 'artifacts/clock-skew')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--stop-on-unexpected-gnu', action='store_true',
                        help='verify prepared timestamps, compare two GNU observations and stop on the first failure')
    args = parser.parse_args(argv)
    try:
        if args.stop_on_unexpected_gnu and (args.self_test or not args.case):
            raise harness.HarnessError('guarded clock comparison needs --candidate and explicit --case selections')
        available = tomllib.loads((FIXTURE / 'models.toml').read_text())['cases']
        if set(args.case) - {model['id'] for model in available}:
            raise harness.HarnessError('unknown clock-skew case')
        models = [model for model in available if not args.case or model['id'] in args.case]
        if args.stop_on_unexpected_gnu:
            profile = oracle.verify(args.oracle.resolve())
            reference = harness.executable_identity(args.oracle, oracle=True)
            reference['profile'] = profile
        else:
            reference = harness.executable_identity(args.oracle, oracle=True)
            reference['profile'] = oracle.verify(Path(reference['path']))
        candidate = reference if args.self_test else harness.executable_identity(args.candidate)
        report = check(models, {'oracle': reference, 'candidate': candidate}, args.artifacts,
                       stop_on_unexpected_gnu=args.stop_on_unexpected_gnu)
        report_path = args.report
        if args.stop_on_unexpected_gnu and report_path is None:
            report_path = args.artifacts / 'result.json'
        if report_path:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(report, indent=2) + '\n')
        if any('unexpected_gnu' in row or 'observation_error' in row for row in report['cases']):
            return 2
        return int(report['failed'] != 0)
    except (harness.HarnessError, oracle.OracleError, OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, f'Clock skew: {error}\n')


if __name__ == '__main__':
    raise SystemExit(main())
