#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Compare complete GNU2/rmake databases and original prerequisite role models."""
from __future__ import annotations

import argparse
import base64
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import tomllib
from typing import Any

import conformance as harness
import database_output as database
import oracle as reference

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / 'tests/database-order-roles/models.toml'
CLOCK = re.compile(rb'(?m)^# (Make data base, printed on|Finished Make data base on) ([^\n]{24})$')
FIXED_NS = 1_600_000_000_000_000_000
ABSOLUTE_PREREQUISITE = Path('source/middle')
ABSOLUTE_DIRECTORY_STATES = {
    'unopened': (b'No files, no impossibilities so far.',),
    'scanned': (b'3 files, no impossibilities.',),
}
VPATH_DIRECTORY_STATES = {
    **ABSOLUTE_DIRECTORY_STATES,
    # The search stops at the seed. Its directory contains only that file and
    # the two dot entries at the time of the scan.
    'partial': tuple(f'{count} files, no impossibilities so far.'.encode() for count in (1, 2, 3)),
}


@dataclass(frozen=True)
class Model:
    id: str
    makefile: bytes
    records: tuple[bytes, ...]
    seen: bytes | None
    flags: tuple[str, ...]
    status: int
    existing: bool
    explicit_goal: bool
    directory_identity: bool
    absolute_directory_state: str | None = None
    implicit_intermediate: str | None = None
    implicit_vpath: bool = False
    implicit_local_seed: bool = False
    implicit_link_seed: bool = False
    implicit_vpath_neighbor: bool = False
    implicit_vpath_directory: str = 'source'
    implicit_vpath_absolute: bool = False
    implicit_vpath_states: tuple[tuple[str, str], ...] = ()
    implicit_target_directory: str = ''
    stderr: bytes = b''

    @property
    def intermediate_directory(self) -> Path:
        directory = Path(self.implicit_vpath_directory) if self.implicit_vpath else Path('.')
        return directory / self.implicit_target_directory

    @property
    def implicit_neighbor_file(self) -> Path:
        if self.implicit_target_directory:
            return Path('other') / self.implicit_target_directory / 'keep'
        return Path('other/neighbor')

    def expand_workspace_path(self, value: bytes, work: Path) -> bytes:
        return value.replace(b'<workspace>', os.fsencode(work)) if self.implicit_vpath_absolute else value


def models() -> list[Model]:
    raw = tomllib.loads(MODELS.read_text())
    if raw['schema_version'] != 1:
        raise harness.HarnessError('unsupported database order-role fixture version')
    result = [Model(row['id'], row['makefile'].encode(), tuple(s.encode() for s in row['records']),
                    bytes.fromhex(row['seen_hex']) if 'seen_hex' in row else None,
                    tuple(row.get('flags', [])), row.get('status', 0), row.get('existing', False),
                    row.get('explicit_goal', True), row.get('directory_identity', False),
                    row.get('absolute_directory_state'), row.get('implicit_intermediate'),
                    row.get('implicit_vpath', False),
                    row.get('implicit_local_seed', False),
                    row.get('implicit_link_seed', False),
                    row.get('implicit_vpath_neighbor', False),
                    row.get('implicit_vpath_directory', 'source'),
                    row.get('implicit_vpath_absolute', False),
                    tuple(row.get('implicit_vpath_states', {}).items()),
                    row.get('implicit_target_directory', ''), row.get('stderr', '').encode())
              for row in raw['case']]
    ids = [model.id for model in result]
    if len(set(ids)) != len(ids) or any(not re.fullmatch(r'[a-z0-9-]+', name) for name in ids):
        raise harness.HarnessError('unsafe or duplicate order-role fixture ID')
    for model in result:
        if model.absolute_directory_state is not None and (
            not model.directory_identity or model.absolute_directory_state not in ABSOLUTE_DIRECTORY_STATES
        ):
            raise harness.HarnessError('absolute prerequisite fixture needs both directory identities and a known state')
        if (model.implicit_intermediate is not None or model.implicit_vpath) and (
            not model.directory_identity or model.absolute_directory_state is not None
            or model.implicit_intermediate not in ('missing', 'materialized')
        ):
            raise harness.HarnessError('implicit intermediate fixture needs a checked directory and a known outcome')
        if model.implicit_local_seed and not model.implicit_vpath:
            raise harness.HarnessError('the local seed model requires a VPATH directory')
        if model.implicit_link_seed and (not model.implicit_vpath or '-L' not in model.flags):
            raise harness.HarnessError('the linked seed model requires VPATH and symlink clock checking')
        if (model.implicit_vpath_neighbor or model.implicit_vpath_absolute) and not model.implicit_vpath:
            raise harness.HarnessError('additional or absolute search directories require VPATH')
        if model.implicit_vpath and not re.fullmatch(r'(?:\./)?[a-z0-9-]+(?:/[a-z0-9-]+)*',
                                                    model.implicit_vpath_directory):
            raise harness.HarnessError('implicit VPATH directory must be a relative fixture path')
        if model.implicit_target_directory and (
            not model.implicit_vpath or not re.fullmatch(r'[\w-]+', model.implicit_target_directory)
        ):
            raise harness.HarnessError('implicit target directory must name a relative VPATH fixture directory')
        if model.implicit_vpath_states:
            directories = {model.implicit_vpath_directory}
            if model.implicit_target_directory:
                directories.add(model.intermediate_directory.as_posix())
            if model.implicit_vpath_neighbor:
                directories.add('other')
            if not model.implicit_vpath or any(
                directory not in directories or state not in VPATH_DIRECTORY_STATES
                for directory, state in model.implicit_vpath_states
            ):
                raise harness.HarnessError('implicit VPATH directory state must describe a fixture directory')
    return result


def fixture(model: Model, path: Path) -> harness.Case:
    path.mkdir()
    goals = ('all',) if model.explicit_goal else ()
    if model.implicit_intermediate is not None:
        inputs = {(model.intermediate_directory / 'demo.seed').as_posix(): b'seed\n'}
        target_directory = Path(model.implicit_target_directory)
        if model.implicit_target_directory:
            inputs[(target_directory / 'keep').as_posix()] = b'neighbor\n'
        if model.implicit_local_seed:
            inputs['demo.local'] = b'local seed\n'
        if model.implicit_vpath_neighbor:
            inputs[model.implicit_neighbor_file.as_posix()] = (
                b'neighbor\n' if model.implicit_target_directory else b'other directory\n'
            )
        args = ('-rR', '--no-print-directory', '-j1', *model.flags)
        goals = ((target_directory / 'demo.out').as_posix(), 'report')
        if '--shuffle=reverse' in model.flags:
            # Keep the recipe that enables database printing after the implicit goal.
            goals = goals[::-1]
    elif model.absolute_directory_state is None:
        inputs = {name: name.encode() + b'\n' for name in ('n', 'z', 'gate', 'old')}
        args = ('-rR', '-s', '--no-print-directory', '-f', 'Makefile', *model.flags)
    else:
        inputs = {ABSOLUTE_PREREQUISITE.as_posix(): b'present\n'}
        args = ('--no-builtin-rules', '--no-builtin-variables', '--no-print-directory',
                '--jobs=1', '--print-data-base')
    inputs['Makefile'] = model.makefile
    if model.existing:
        inputs['all'] = b'existing target\n'
    for name, content in inputs.items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    if model.implicit_link_seed:
        seed = path / model.intermediate_directory / 'demo.seed'
        payload = seed.with_name('payload')
        seed.rename(payload)
        seed.symlink_to(payload.name)
    return harness.Case(path, model.id, 'database.order-only-duplicate', 'required', (*args, *goals), 15, {}, {})


def validate_stdout(
    model: Model, output: bytes, start: int, end: int, work: Path, directory: tuple[int, int] | None,
    extra_directories: tuple[tuple[bytes, int, int, tuple[bytes, ...]], ...] = (),
) -> bytes:
    clocks = list(CLOCK.finditer(output))
    if [clock[1] for clock in clocks] != [b'Make data base, printed on', b'Finished Make data base on']:
        raise harness.HarnessError('expected a complete late-selected database')
    opened, closed = (database.parse_clock(clock[2]) for clock in clocks)
    if not start <= opened <= closed <= end:
        raise harness.HarnessError('unexpected positioned ctime fields')
    for spelling, device, inode, states in extra_directories:
        name = b'# ' + spelling
        identity = name + f' (device {device}, inode {inode}): '.encode()
        head, opening, remainder = output.partition(b'\n# Directories\n')
        section, closing, tail = remainder.partition(b'\n# Implicit Rules\n')
        rows = section.split(b'\n')
        matches = [index for index, row in enumerate(rows) if row.startswith(name + b' (device ')]
        if not opening or not closing or len(matches) != 1:
            raise harness.HarnessError('prerequisite directory differs from independent stat or expected state')
        index = matches[0]
        state = rows[index][len(identity):]
        if not rows[index].startswith(identity) or state not in states:
            raise harness.HarnessError('prerequisite directory differs from independent stat or expected state')
        rows[index] = name + b' <checked directory identity>: ' + state
        output = head + opening + b'\n'.join(rows) + closing + tail
    if directory is not None:
        device, inode = directory
        identity = f'# . (device {device}, inode {inode}):'.encode()
        if output.count(identity) != 1 or output.count(b'(device ') != 1:
            raise harness.HarnessError('implicit search directory differs from independent stat')
        output = output.replace(identity, b'# . <checked directory identity>:', 1)
    elif b'(device ' in output:
        raise harness.HarnessError('unexpected physical directory identity')
    header, footer = b'\n# Files\n', b'\n# files hash-table stats:\n'
    if output.count(header) != 1 or output.count(footer) != 1 or output.index(header) > output.index(footer):
        raise harness.HarnessError('invalid file database section')
    body = output[output.index(header) + len(header):output.index(footer)]
    if model.implicit_intermediate is not None:
        prefix = Path(model.implicit_target_directory)
        targets = tuple(os.fsencode(prefix / name) + b': '
                        for name in ('demo.out', 'demo.mid', 'demo.aux', 'demo.tail'))
        records = tuple(line for line in body.splitlines()
                        if line.startswith(targets) or line == b'report:')
    else:
        records = tuple(line for line in body.splitlines() if line.startswith((b'all:', b'unused:')))
    expected = tuple(model.expand_workspace_path(record, work) for record in model.records)
    # An absolute name hashes differently in each temporary workspace. The
    # complete database comparison still checks row order within that workspace.
    matches = sorted(records) == sorted(expected) if model.implicit_vpath_absolute else records == expected
    if not matches:
        raise harness.HarnessError(f'prerequisite roles or recorded declaration order differ: {records!r}')
    if model.implicit_intermediate == 'materialized' and not model.implicit_vpath:
        _, _, child = body.partition(b'\ndemo.mid: demo.seed\n')
        row = child.partition(b'\n\n')[0]
        if b'#  Last modified 2020-09-13 12:26:42.123456789' not in row.splitlines():
            raise harness.HarnessError('cleaned local intermediate lost its recorded modification time')
    return CLOCK.sub(lambda clock: b'# ' + clock[1] + b' <checked libc ctime>', output)


def observe(model: Model, case: harness.Case, runtime: Path, executable: Path) -> tuple[dict[str, Any], bytes | None]:
    harness.reset_workspace(case, runtime, executable)
    work = runtime / 'work'
    for path in work.iterdir():
        stamp = FIXED_NS + (10_000_000_000 if path.name == 'all' else 0)
        os.utime(path, ns=(stamp, stamp))
    clocks = {}
    if model.implicit_intermediate is not None:
        clocks = {'Makefile': FIXED_NS + 123_456_789,
                  (model.intermediate_directory / 'demo.seed').as_posix(): FIXED_NS + 1_123_456_789}
        if model.implicit_target_directory:
            clocks = dict.fromkeys(clocks, FIXED_NS)
            clocks[(Path(model.implicit_target_directory) / 'keep').as_posix()] = FIXED_NS
            if model.implicit_vpath_neighbor:
                clocks[model.implicit_neighbor_file.as_posix()] = FIXED_NS
        if model.implicit_local_seed:
            clocks['demo.local'] = FIXED_NS
        if model.implicit_link_seed:
            clocks[(model.intermediate_directory / 'payload').as_posix()] = FIXED_NS + 500_000_000
        for name, stamp in clocks.items():
            os.utime(work / name, ns=(stamp, stamp), follow_symlinks=False)
    roots = {name: runtime / name for name in ('work', 'home', 'tmp')}
    expected = harness.snapshot(roots)
    effects = {'work/seen': model.expand_workspace_path(model.seen, work)} if model.seen is not None else {}
    if model.implicit_intermediate == 'materialized' and model.implicit_vpath:
        name = (model.intermediate_directory / 'demo.mid').as_posix()
        effects['work/' + name] = b'built'
        clocks[name] = FIXED_NS + 2_123_456_789
    for name, content in effects.items():
        expected[name] = {'type': 'file', 'mode': 0o644, 'size': len(content),
                          'content': base64.b64encode(content).decode(),
                          'sha256': hashlib.sha256(content).hexdigest()}
    directory_stat = work.stat() if model.directory_identity else None
    directory = (directory_stat.st_dev, directory_stat.st_ino) if directory_stat else None
    expected_directories = []
    if model.absolute_directory_state is not None:
        prerequisite = work / ABSOLUTE_PREREQUISITE
        os.utime(prerequisite, ns=(FIXED_NS, FIXED_NS))
        expected_directories.append(('absolute_directory_identity', str(prerequisite.parent),
                                     ABSOLUTE_DIRECTORY_STATES[model.absolute_directory_state]))
    elif model.implicit_vpath:
        count = 4 if model.implicit_intermediate == 'materialized' else 3
        count += int(model.implicit_link_seed)
        path = model.implicit_vpath_directory
        states = dict(model.implicit_vpath_states)
        state = states.get(path)
        root_count = 3 if model.implicit_target_directory else count
        detail = (VPATH_DIRECTORY_STATES[state] if state is not None
                  else (f'{root_count} files, no impossibilities.'.encode(),))
        if model.implicit_vpath_absolute:
            path = str(work / path)
        expected_directories.append(('vpath_directory_identity', path, detail))
        if model.implicit_target_directory:
            target = model.implicit_target_directory
            expected_directories.append(('target_directory_identity', target, VPATH_DIRECTORY_STATES['scanned']))
            searched = (Path(path) / target).as_posix()
            state = states.get(model.intermediate_directory.as_posix())
            detail = VPATH_DIRECTORY_STATES[state] if state else (f'{count} files, no impossibilities.'.encode(),)
            expected_directories.append(('searched_target_directory_identity', searched, detail))
        if model.implicit_vpath_neighbor:
            detail = VPATH_DIRECTORY_STATES[states.get('other', 'scanned')]
            expected_directories.append(('vpath_neighbor_identity', 'other', detail))
            if model.implicit_target_directory:
                searched = model.implicit_neighbor_file.parent.as_posix()
                expected_directories.append(('vpath_neighbor_target_directory_identity', searched,
                                             VPATH_DIRECTORY_STATES['scanned']))
    directory_records = [(field, path, state, (work / path).stat())
                         for field, path, state in expected_directories]
    start = database.libc_time()
    arguments = case.args
    if model.implicit_vpath_absolute:
        arguments = tuple(arg.replace('<workspace>', str(work)) for arg in arguments)
    argv = [str(runtime / 'bin/make'), *arguments]
    output, error, status, limit, leftovers = harness.capture(argv, work, harness.clean_environment(runtime), case.timeout)
    end = database.libc_time()
    filesystem = harness.snapshot(roots)
    result = {'argv': argv, 'stdout_hex': output.hex(), 'stderr_hex': error.hex(), 'status': status,
              'limit': limit, 'leftovers': leftovers, 'filesystem': filesystem, 'expected_filesystem': expected,
              'libc_time_window': [start, end]}
    stable = None
    try:
        if (status, error, limit, leftovers, filesystem) != (model.status, model.stderr, None, False, expected):
            raise harness.HarnessError('unexpected status, stderr, process bound, or recipe effect')
        if directory is not None:
            after = work.stat()
            if directory != (after.st_dev, after.st_ino):
                raise harness.HarnessError('workspace directory changed during database capture')
            result['workspace_identity'] = directory
        extra_directories = []
        for field, path, state, before in directory_records:
            after = (work / path).stat()
            if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino):
                raise harness.HarnessError('prerequisite directory changed during database capture')
            result[field] = {'path': path, 'device': before.st_dev, 'inode': before.st_ino}
            extra_directories.append((os.fsencode(path), before.st_dev, before.st_ino, state))
        if model.absolute_directory_state is not None:
            if (work / ABSOLUTE_PREREQUISITE).stat().st_mtime_ns != FIXED_NS:
                raise harness.HarnessError('absolute prerequisite clock changed during database capture')
        if clocks:
            actual_clocks = {name: (work / name).lstat().st_mtime_ns for name in clocks}
            result['file_mtime_ns'] = actual_clocks
            if actual_clocks != clocks:
                raise harness.HarnessError('implicit prerequisite or intermediate clock differs from expected')
        stable = validate_stdout(model, output, start, end, work, directory, tuple(extra_directories))
        result['positioned_stdout_sha256'] = hashlib.sha256(stable).hexdigest()
    except (harness.HarnessError, ValueError) as error:
        result['error'] = str(error)
    return result, stable


def run(selected: list[Model], engines: list[Path], *, stop_on_unexpected_gnu: bool = False) -> list[dict[str, Any]]:
    result = []
    with tempfile.TemporaryDirectory(prefix='rmake-database-order-roles-') as scratch:
        root = Path(scratch)
        runtime = root / 'runtime'
        runtime.mkdir()
        for model in selected:
            case = fixture(model, root / model.id)
            observations = []
            compared = []
            unexpected_gnu = None
            for ordinal, engine in enumerate(engines, 1):
                report, stable = observe(model, case, runtime, engine)
                observations.append(report)
                compared.append(stable if stop_on_unexpected_gnu else report.get('positioned_stdout_sha256'))
                if stop_on_unexpected_gnu and ordinal <= 2 and stable is None:
                    unexpected_gnu = ordinal
                    break
            first = compared[0]
            passed = unexpected_gnu is None and first is not None and all(item == first for item in compared)
            row = {'id': model.id, 'passed': passed, 'observations': observations}
            result.append(row)
            if unexpected_gnu is not None:
                row['unexpected_gnu'] = unexpected_gnu
                print(f"FAIL {model.id} GNU run {unexpected_gnu}: {observations[-1]['error']}", flush=True)
                break
            print(f"{'PASS' if passed else 'FAIL'} {model.id}", flush=True)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--oracle', type=Path, default=ROOT / '.tools/oracle/bin/make')
    parser.add_argument('--oracle-profile', type=Path, default=reference.PROFILE)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--candidate', type=Path)
    mode.add_argument('--oracle-only', action='store_true')
    parser.add_argument('--case', action='append', default=[])
    parser.add_argument('--report', type=Path, default=ROOT / 'artifacts/database-order-roles/result.json')
    parser.add_argument('--stop-on-unexpected-gnu', action='store_true',
                        help='compare validated stdout bytes directly and stop on the first invalid GNU observation')
    args = parser.parse_args()
    os.umask(0o022)
    try:
        all_models = models()
        if unknown := set(args.case) - {model.id for model in all_models}:
            raise harness.HarnessError(f'unknown order-role cases: {sorted(unknown)}')
        selected = [model for model in all_models if not args.case or model.id in args.case]
        oracle = args.oracle.resolve()
        profile = reference.verify(oracle, args.oracle_profile)
        identities = [harness.executable_identity(oracle, oracle=True)]
        engines = [oracle, oracle]
        if args.candidate is not None:
            candidate = args.candidate.resolve()
            identities.append(harness.executable_identity(candidate))
            engines.append(candidate)
        results = run(selected, engines, stop_on_unexpected_gnu=args.stop_on_unexpected_gnu)
        passed = all(item['passed'] for item in results)
        document = {'passed': passed, 'profile_id': profile['profile_id'], 'identities': identities,
                    'source_sha256': harness.sha256_file(Path(__file__)), 'models_sha256': harness.sha256_file(MODELS),
                    'results': results}
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(document, indent=2) + '\n')
        print(f'Database prerequisite roles: {sum(row["passed"] for row in results)}/{len(results)}')
        if any('unexpected_gnu' in row for row in results):
            return 2
        return 0 if passed else 1
    except (harness.HarnessError, reference.OracleError, OSError, ValueError, KeyError) as error:
        parser.exit(2, f'database order roles: {error}\n')


if __name__ == '__main__':
    raise SystemExit(main())
