# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Compare strict capped-write observations without output-derived identities."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

import conformance as h
import oracle

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests/resource-file-size'
MODELS = FIXTURES / 'models.json'
MUSL_OVERRIDES = FIXTURES / 'musl-overrides.json'
LOCALIZED = FIXTURES / 'localized.json'


def file_record(value, mode=0o644):
    raw = value.encode()
    return {'type': 'file', 'mode': mode, 'size': len(raw),
            'sha256': hashlib.sha256(raw).hexdigest(), 'content': base64.b64encode(raw).decode()}


def localized_models(models, root):
    import locale_data

    data = json.loads(LOCALIZED.read_bytes())
    if data['models_sha256'] != h.sha256_file(MODELS):
        raise h.HarnessError('localized file-size inputs differ from their pinned models')
    declared = {model['id']: model for model in models}
    profile = locale_data.provision(root)
    selected = []
    for row in data['rows']:
        original = declared[row['source']]
        if original['mode'] not in ('stdin', 'normal'):
            raise h.HarnessError('localized file-size models keep SIGXFSZ ignored')
        language = row['language']
        locale = 'C' if language == 'C' else profile['locale']
        model = {**original, 'id': original['id'] + '-' + language.lower(), 'stderr': row['stderr']}
        model['environment'] = {**profile['environment'], 'LC_ALL': locale, 'LANG': locale,
                                'LANGUAGE': '' if language == 'C' else language}
        selected.append(model)
    return selected, profile


def execute(model, inputs, runtime, binaries, *, stop_on_unexpected_gnu=False):
    fixture = inputs / model['id']
    fixture.mkdir()
    for name, contents in model['files'].items():
        (fixture / name).write_text(contents)
    shutil.copyfile(FIXTURES / 'launch.py', fixture / 'launch.py')
    h.validate_fixture(fixture)
    case = h.Case(fixture, model['id'], 'resource.file-size', 'required', tuple(model['args']), 5, {}, {})
    observations = []
    unexpected_gnu = None
    for ordinal, binary in enumerate(binaries, 1):
        h.reset_workspace(case, runtime, binary)
        roots = {name: runtime / name for name in ('work', 'home', 'tmp', 'bin')}
        expected = h.snapshot(roots)
        command = ['/usr/bin/python3', 'launch.py', model['mode'], str(model['limit']),
                   str(roots['bin'] / 'make'), *case.args]
        environment = h.clean_environment(runtime, model.get('environment', {}))
        out, err, status, bound, left = h.capture(command, roots['work'], environment, case.timeout)
        filesystem = h.snapshot(roots)
        observer = roots['work'] / 'observer'
        raw = observer.read_bytes() if observer.is_file() else b''
        source = re.match(rb'^create (Gm[A-Za-z0-9]{6})\n', raw)
        expected_error = model['stderr'].replace('@TMP@', str(roots['tmp']))
        observes_stdin = model['mode'].startswith('stdin')
        witness_valid = not observes_stdin or source is not None
        if source is not None and observes_stdin:
            name = source.group(1).decode('ascii')
            expected['work/observer'] = file_record(model['observer'].replace('@SOURCE@', name))
            expected_error = expected_error.replace('@SOURCE@', name)
            if model['source_remains']:
                expected['tmp/' + name] = file_record(model['source_contents'], mode=0o600)
        for name, contents in model['created'].items():
            expected['work/' + name] = file_record(contents)
        expected_error = expected_error.encode()
        raw_errno = None
        if b'@OS_DETAIL@' in expected_error:
            from nls_diagnostics import OS_WITNESS

            detail, witness_err, code, limit, leftover = h.capture(
                [sys.executable, '-c', OS_WITNESS, 'EFBIG'], roots['work'], environment, 5,
            )
            if (code or witness_err or limit or leftover or not detail or b'\n' in detail
                    or expected_error.count(b'@OS_DETAIL@') != 1):
                raise h.HarnessError('could not witness public libc EFBIG text')
            raw_errno = detail.hex()
            expected_error = expected_error.replace(b'@OS_DETAIL@', detail)
        errors = [name for name, different in (
            ('stdout', out != model['stdout'].encode()), ('stderr', err != expected_error),
            ('status', status != model['status']), ('bounds', bool(bound or left)),
            ('source lifecycle witness', not witness_valid), ('complete filesystem', filesystem != expected),
        ) if different]
        observations.append({'command': command, 'stdout_hex': out.hex(), 'stderr_hex': err.hex(),
                             'status': status, 'bound': bound, 'leftovers': left, 'filesystem': filesystem,
                             'expected_filesystem': expected, 'expected_stderr_hex': expected_error.hex(),
                             'observer_hex': raw.hex(), 'errors': errors,
                             **({'raw_errno_detail_hex': raw_errno} if raw_errno is not None else {})})
        unexpected_repeat = ordinal == 2 and not observes_stdin and observations[0] != observations[1]
        if stop_on_unexpected_gnu and ordinal <= 2 and (errors or unexpected_repeat):
            unexpected_gnu = 'gnu-first' if ordinal == 1 else 'gnu-second'
            break
    if model['mode'].startswith('stdin'):
        # Each run independently matches the sole kernel CREATE identity,
        # ordered lifecycle, raw streams and complete post-run filesystem.
        repeated = all(not item['errors'] for item in observations[:2])
    else:
        repeated = len(observations) >= 2 and observations[0] == observations[1]
    qualified = len(observations) >= 2 and repeated and not observations[0]['errors']
    result = {'model': model, 'observations': observations, 'gnu2_qualified': qualified,
              'passed': qualified and all(not item['errors'] for item in observations[2:])}
    if unexpected_gnu:
        result['unexpected_gnu'] = unexpected_gnu
    return result


def select_models(*, musl=False):
    data = json.loads(MODELS.read_bytes())
    if not musl:
        return data['models']
    overrides = json.loads(MUSL_OVERRIDES.read_bytes())
    if overrides['schema_version'] != 1:
        raise h.HarnessError('unsupported musl file-size model schema')
    base = {model['id']: model for model in data['models']}
    return [base[variant['base']] | {key: value for key, value in variant.items() if key != 'base'}
            for variant in overrides['overrides']]


def run_campaign(models, binaries, profile, *, locale_profile=None, additional_sources=(),
                 stop_on_unexpected_gnu=False):
    previous = os.umask(0o022)
    try:
        with tempfile.TemporaryDirectory(prefix='rmake-file-size-') as temp:
            root = Path(temp)
            inputs, runtime = root / 'inputs', root / 'runtime'
            inputs.mkdir()
            runtime.mkdir()
            rows = []
            for model in models:
                row = execute(model, inputs, runtime, binaries, stop_on_unexpected_gnu=stop_on_unexpected_gnu)
                rows.append(row)
                if 'unexpected_gnu' in row:
                    break
    finally:
        os.umask(previous)
    sources = (Path(__file__).resolve(), MODELS, FIXTURES / 'launch.py', *additional_sources)
    if locale_profile is not None:
        sources += (LOCALIZED,)
    identities = {role: {'path': str(binary), 'sha256': h.sha256_file(binary)}
                  for role, binary in zip(('gnu-first', 'gnu-second', 'candidate'), binaries)}
    report = {'oracle_profile': profile['profile_id'], 'oracle_sha256': identities['gnu-first']['sha256'],
              'candidate_sha256': identities.get('candidate', {}).get('sha256'), 'binaries': identities,
              'functional_cpu_affinity': sorted(os.sched_getaffinity(0)),
              'source_hashes': {str(path.relative_to(ROOT)): h.sha256_file(path) for path in sources},
              'results': rows, 'passed': all(row['passed'] for row in rows)}
    if locale_profile is not None:
        report['locale_profile'] = locale_profile
    if 'unexpected_gnu' in rows[-1]:
        last = rows[-1]
        report['unexpected_gnu'] = {'case': last['model']['id'], 'engine': last['unexpected_gnu']}
    for row in rows:
        print(row['model']['id'], row['gnu2_qualified'], row['passed'],
              [item['errors'] for item in row['observations']], flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--oracle', type=Path, default=oracle.PREFIX / 'bin/make')
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--oracle-only', action='store_true')
    parser.add_argument('--case', action='append', default=[])
    parser.add_argument('--localized', action='store_true')
    parser.add_argument('--locale-root', type=Path, default=ROOT / '.tools/locale-data')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    if args.oracle_only == (args.candidate is not None):
        parser.error('supply either --candidate or --oracle-only')
    reference = args.oracle.resolve(strict=True)
    candidate = args.candidate.resolve(strict=True) if args.candidate is not None else None
    binaries = [reference, reference]
    if candidate is not None:
        binaries.append(candidate)
    profile = oracle.verify(reference)
    models = select_models()
    locale_profile = None
    if args.localized:
        models, locale_profile = localized_models(models, args.locale_root)
    if args.case:
        if unknown := set(args.case) - {row['id'] for row in models}:
            parser.error(f'unknown case: {", ".join(sorted(unknown))}')
        models = [row for row in models if row['id'] in args.case]
    report = run_campaign(models, binaries, profile, locale_profile=locale_profile)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open('w') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    return int(not report['passed'])


if __name__ == '__main__':
    raise SystemExit(main())
