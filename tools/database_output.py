#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Strict original GNU database-output profiles; -p remains an open feature.

The full reference transcript is checked, including logical hash/cache
statistics. A separate, sealed input plan prepares configured paths and cache
fields from independently captured host inputs. Only declared wall-clock and
physical identity fields use relational checks. No case output supplies inputs
to its own expectation.
"""
from __future__ import annotations

import argparse
import base64
from collections.abc import Iterable
import ctypes
from dataclasses import dataclass, replace
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import time
import tomllib
from typing import Any

import conformance as h
import database_expected as portable
import oracle as reference_oracle
import remake_parallel as held_remake

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / 'tests/database-output'
EXPECTED_INPUTS = SOURCES / 'expected-inputs.json'
JSON_SUITES = {'phases': 'phases.json', 'search': 'search-spelling.json', 'library': 'library-search.json'}
STARTUP_VERSION_CASES = frozenset({
    'database-phase-startup-version-single-header',
    'database-phase-startup-version-invalid-debug-single-header',
})
SHORT_FRACTION_CASE = 'database-phase-cached-file-time-short-fraction'
STARTUP_DATABASE_CASES = STARTUP_VERSION_CASES | {SHORT_FRACTION_CASE}
AARCH64_HOST = 'aarch64-unknown-linux-gnu'
MUSL_HOST = 'x86_64-pc-linux-musl'
X86_VERSION_BANNER = b'# GNU Make 4.4.1\n# Built for x86_64-pc-linux-gnu\n'
AARCH64_VERSION_BANNER = b'# GNU Make 4.4.1\n# Built for ' + AARCH64_HOST.encode('ascii') + b'\n'
MUSL_VERSION_BANNER = b'# GNU Make 4.4.1\n# Built for ' + MUSL_HOST.encode('ascii') + b'\n'
TOKEN = re.compile(rb'@[A-Z_0-9]+@')
# GNU uses libc time(NULL), whose Linux vdso/coarse domain can lag the
# high-resolution realtime clock across a second boundary. Sample that exact
# domain independently; never compensate with a widened tolerance.
LIBC = ctypes.CDLL('libc.so.6', use_errno=True)
LIBC.time.argtypes = [ctypes.c_void_p]
LIBC.time.restype = ctypes.c_long

CTIME = re.compile(rb'(Mon|Tue|Wed|Thu|Fri|Sat|Sun) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) ([ 0-9][0-9]) ([0-9]{2}:[0-9]{2}:[0-9]{2}) ([0-9]{4})')


@dataclass(frozen=True)
class Model:
    id: str
    files: dict[str, bytes]
    args: tuple[str, ...]
    environment: dict[str, str]
    fixed_mtime_ns: int
    expected_status: int
    seen: bytes
    stdout: bytes
    stderr: bytes
    directories: tuple[str, ...]
    required: tuple[bytes, ...]
    forbidden: tuple[bytes, ...]
    sections: tuple[bytes, ...]
    user_variable_count: int | None = None
    dump_count: int = 1
    compile_shared: tuple[tuple[str, str], ...] = ()
    extra_files: tuple[tuple[str, bytes], ...] = ()
    removed_files: tuple[str, ...] = ()
    fixed_input_mtimes: bool = False
    hold_left_worker: bool = False
    worker_release_seen: bytes | None = None
    merged_output: bool = False


@dataclass(frozen=True)
class WorkerRelease:
    parent: int
    child: int
    started_at: int
    wchan: str
    poll_syscall: int | None
    stderr: bytes
    seen: bytes | None

    def evidence(self) -> dict[str, Any]:
        witness = {'parent': self.parent, 'child': self.child, 'started_at': self.started_at,
                   'wchan': self.wchan, 'poll_syscall': self.poll_syscall, 'stderr_hex': self.stderr.hex()}
        if self.seen is not None:
            witness['seen_hex'] = self.seen.hex()
        return witness


@dataclass(frozen=True)
class Execution:
    observation: h.Observation
    interval: tuple[float, float]
    # These values are captured from predetermined model paths before and after
    # the child runs, independently of all stdout bytes.
    directories_before: dict[str, dict[str, int]]
    directories_after: dict[str, dict[str, int]]
    libc_time_interval: tuple[int, int] | None = None
    expected_inputs: portable.PublicInputs | None = None
    input_mtimes: tuple[dict[str, int | None], dict[str, int | None]] | None = None
    worker_release: WorkerRelease | None = None
    clock_error: str | None = None


def expected_preparation(profile: dict[str, Any], root: Path, *,
                         compiler: Path | None = None) -> portable.Preparation:
    return portable.Preparation.load(profile, EXPECTED_INPUTS, root / 'database-input-witness', compiler=compiler)


def expected_source_hashes() -> dict[str, str]:
    return {name: h.sha256_file(path) for name, path in {
        'expected_input_plans': EXPECTED_INPUTS, 'expected_input_replay': Path(portable.__file__),
        'public_input_witness': ROOT / 'tools/fixtures/database_inputs.c'}.items()}


def verify_startup_profile(profile: dict[str, Any], selected: list[Model], host: str) -> dict[str, Any]:
    ids = {model.id for model in selected}
    if len(selected) != len(ids) or ids not in (STARTUP_VERSION_CASES, STARTUP_DATABASE_CASES):
        raise h.HarnessError('native startup database check requires the two single-header cases and optional fixed-clock case')
    architecture, libc = {AARCH64_HOST: ('aarch64', 'glibc'), MUSL_HOST: ('x86_64', 'musl')}[host]
    observed = profile['observed']
    runtime = observed['runtime']
    variables = observed['variables']
    if (runtime['system'], runtime['architecture'], runtime['libc'][0], variables['MAKE_HOST']) != (
        'Linux', architecture, libc, host
    ) or observed['version_output'].splitlines()[:2] != ['GNU Make 4.4.1', 'Built for ' + host]:
        raise h.HarnessError(f'verified reference does not match the pinned {host} startup profile')
    features = b'\n.FEATURES := ' + variables['.FEATURES'].encode('ascii') + b'\n'
    if any(features not in model.stdout for model in selected):
        raise h.HarnessError('verified reference features differ from the authored startup database')
    return {'profile_id': profile['profile_id'], 'architecture': runtime['architecture'],
            'libc': runtime['libc'], 'make_host': variables['MAKE_HOST']}


def prepare_expected_model(model: Model, execution: Execution, *, startup_host: str | None = None) -> Model:
    if execution.expected_inputs is None:
        if startup_host is not None:
            raise h.HarnessError('native startup database check requires sealed input preparation')
        # Literal-only mode is retained for archived observer controls and unit
        # tests. All three current executable drivers provide preparation.
        return model
    stdout = portable.render_model(model.stdout, model.dump_count, execution.expected_inputs)
    if startup_host is not None:
        if model.id not in STARTUP_DATABASE_CASES or not stdout.startswith(X86_VERSION_BANNER):
            raise h.HarnessError('unexpected authored startup database version banner')
        # Specialize only the declared host fields after verifying the sealed template.
        banner = {AARCH64_HOST: AARCH64_VERSION_BANNER, MUSL_HOST: MUSL_VERSION_BANNER}[startup_host]
        stdout = banner + stdout[len(X86_VERSION_BANNER):]
        if model.id == SHORT_FRACTION_CASE:
            original = b'\nMAKE_HOST := x86_64-pc-linux-gnu\n'
            if stdout.count(original) != 1:
                raise h.HarnessError('fixed-clock database model lacks a unique authored MAKE_HOST field')
            stdout = stdout.replace(original, b'\nMAKE_HOST := ' + startup_host.encode('ascii') + b'\n', 1)
    return replace(model, stdout=stdout)


def libc_time() -> int:
    value = int(LIBC.time(None))
    if value == -1:
        raise h.HarnessError('libc time(NULL) sampling failed')
    return value


def safe_relative(name: str, *, dot: bool = False) -> Path:
    value = Path(name)
    if not name or value.is_absolute() or '..' in value.parts or '\0' in name or (value == Path('.') and not dot):
        raise h.HarnessError('database fixture path must stay inside its declared root')
    return value


def models(suite: str = 'core') -> list[Model]:
    if suite == 'all':
        return [model for name in ('core', *JSON_SUITES) for model in models(name)]
    if suite == 'core':
        data = tomllib.loads((SOURCES / 'models.toml').read_text())
    elif suite in JSON_SUITES:
        data = json.loads((SOURCES / JSON_SUITES[suite]).read_text())
    else:
        raise h.HarnessError('unknown database suite')
    if data.get('schema_version') != 1:
        raise h.HarnessError('unsupported database model schema')
    result = []
    for row in data['models']:
        model = Model(row['id'], {name: bytes.fromhex(value) for name, value in row['files'].items()},
                      tuple(row['args']), row['environment'], row['fixed_mtime_ns'], row['expected_status'],
                      bytes.fromhex(row['expected_seen_hex']), bytes.fromhex(row['stdout_template_hex']),
                      bytes.fromhex(row['stderr_hex']), tuple(row['directory_slots']),
                      tuple(bytes.fromhex(value) for value in row['required_fragments_hex']),
                      tuple(bytes.fromhex(value) for value in row['forbidden_fragments_hex']),
                      tuple(bytes.fromhex(value) for value in row['expected_sections_hex']),
                      row.get('user_variable_count'), row.get('dump_count', 1),
                      tuple(tuple(pair) for pair in row.get('compile_shared', [])),
                      tuple((name, bytes.fromhex(value)) for name, value in row.get('expected_additions_hex', {}).items()),
                      tuple(row.get('expected_removals', [])), row.get('fixed_input_mtimes', False),
                      row.get('hold_left_worker', False),
                      bytes.fromhex(row['worker_release_seen_hex']) if 'worker_release_seen_hex' in row else None,
                      row.get('merged_output', False))
        if not isinstance(model.hold_left_worker, bool):
            raise h.HarnessError('invalid held database worker selection')
        if not isinstance(model.merged_output, bool):
            raise h.HarnessError('invalid merged database output selection')
        if model.worker_release_seen is not None and (not model.hold_left_worker or 'seen' not in model.files):
            raise h.HarnessError('pre-release file witness requires the held worker and an input witness file')
        if model.hold_left_worker:
            if 'worker.py' in model.files or (not model.stderr and model.worker_release_seen is None):
                raise h.HarnessError('held database worker requires an observation and the shared worker')
            worker = (held_remake.SOURCES / 'worker.py').read_bytes()
            model = replace(model, files={**model.files, 'worker.py': worker})
        safe_relative(model.id)
        for name in model.files:
            safe_relative(name)
        for name in model.directories:
            safe_relative(name, dot=True)
        if not 1 <= model.dump_count <= 4:
            raise h.HarnessError('invalid declared database dump count')
        for source, output in model.compile_shared:
            safe_relative(source); safe_relative(output)
            if source not in model.files or output in model.files:
                raise h.HarnessError('compiled fixture source/output conflict')
        for name, _ in model.extra_files:
            safe_relative(name)
        if len(set(model.directories)) != len(model.directories):
            raise h.HarnessError('database directory slots must name unique predetermined paths')
        # Validate every template token even when selecting a different case.
        compile_template(model, Path('/declared/reset/workspace'))
        result.append(model)
    if len({model.id for model in result}) != len(result):
        raise h.HarnessError('duplicate database profile ID')
    return result


def render_paths(value: bytes, runtime: Path) -> bytes:
    # The absolute reset root is chosen before running any child.
    return value.replace(b'@RUNTIME@', os.fsencode(runtime))


def clock_fields(model: Model) -> tuple[str, ...]:
    if b'@CTIME_OPEN@' in model.stdout or b'@CTIME_CLOSE@' in model.stdout:
        if model.dump_count != 1:
            raise h.HarnessError('legacy clock slots declare one dump only')
        return ('CTIME_OPEN', 'CTIME_CLOSE')
    return tuple(f'CTIME_{kind}_{index}' for index in range(model.dump_count) for kind in ('OPEN', 'CLOSE'))


def compile_template(model: Model, runtime: Path) -> re.Pattern[bytes]:
    pieces = [b'\\A']
    last = 0
    counts: dict[bytes, int] = {}
    clocks = {f'@{name}@'.encode() for name in clock_fields(model)}
    for match in TOKEN.finditer(model.stdout):
        token = match[0]
        counts[token] = counts.get(token, 0) + 1
        pieces.append(re.escape(model.stdout[last:match.start()]))
        if token == b'@RUNTIME@':
            pieces.append(re.escape(os.fsencode(runtime)))
        elif token in clocks:
            if counts[token] != 1:
                raise h.HarnessError('database clock slot repeated')
            pieces.append(b'(?P<' + token[1:-1] + b'>[^\\n]{24})')
        else:
            found = re.fullmatch(rb'@(DEVICE|INODE)_([0-9]+)@', token)
            if found is None or int(found[2]) >= len(model.directories):
                raise h.HarnessError('unknown database template token: ' + repr(token))
            if counts[token] == 1:
                pieces.append(b'(?P<' + token[1:-1] + b'>[0-9]{1,20})')
            else:
                pieces.append(b'(?P=' + token[1:-1] + b')')
        last = match.end()
    pieces.append(re.escape(model.stdout[last:]))
    pieces.append(b'\\Z')
    if any(counts.get(token) != 1 for token in clocks):
        raise h.HarnessError('database clock slots must occur exactly once at declared positions')
    for index in range(len(model.directories)):
        for kind in ('DEVICE', 'INODE'):
            count = counts.get(f'@{kind}_{index}@'.encode(), 0)
            if not 1 <= count <= model.dump_count:
                raise h.HarnessError('physical database slot count differs from declared dumps')
    return re.compile(b''.join(pieces))


def parse_clock(value: bytes) -> float:
    if CTIME.fullmatch(value) is None:
        raise ValueError('ctime must use the exact C-locale protocol')
    parsed = datetime.datetime.strptime(value.decode('ascii'), '%a %b %d %H:%M:%S %Y').replace(tzinfo=datetime.timezone.utc)
    exact = (parsed.strftime('%a %b ') + f'{parsed.day:2} ' + parsed.strftime('%H:%M:%S %Y')).encode('ascii')
    if exact != value:
        raise ValueError('ctime weekday, padding, or calendar value is inconsistent')
    return parsed.timestamp()


def stream_errors(model: Model, runtime: Path, execution: Execution) -> list[str]:
    return prepared_stream_errors(prepare_expected_model(model, execution), runtime, execution)


def prepared_stream_errors(model: Model, runtime: Path, execution: Execution) -> list[str]:
    observation = execution.observation
    match = compile_template(model, runtime).fullmatch(observation.stdout)
    errors = []
    if match is None:
        errors.append('full stdout protocol (including exact independently prepared configuration/cache fields)')
    else:
        clocks = []
        for field in clock_fields(model):
            try:
                stamp = parse_clock(match[field])
                if execution.libc_time_interval is None:
                    errors.append(field + ' lacks independently captured libc time(NULL) samples')
                elif not execution.libc_time_interval[0] <= stamp <= execution.libc_time_interval[1]:
                    errors.append(field + ' outside independently captured libc time(NULL) interval')
                clocks.append(stamp)
            except (ValueError, UnicodeError, OverflowError):
                errors.append(field + ' is not an exact C-locale ctime')
        if clocks != sorted(clocks):
            errors.append('database closing clock precedes opening clock')
        for index, name in enumerate(model.directories):
            before = execution.directories_before.get(name)
            after = execution.directories_after.get(name)
            if before is None or after is None or before != after or not stat.S_ISDIR(before['mode']):
                errors.append('declared physical directory changed or is absent: ' + name)
                continue
            if int(match[f'DEVICE_{index}']) != before['device'] or int(match[f'INODE_{index}']) != before['inode']:
                errors.append('physical directory identity differs from independent stat: ' + name)
    if observation.stderr != model.stderr:
        errors.append('exact stderr protocol')
    if observation.returncode != model.expected_status:
        errors.append('exit status')
    if observation.limit is not None:
        errors.append('execution bound: ' + observation.limit)
    if observation.leftover_processes:
        errors.append('child cleanup')
    if model.hold_left_worker and (
        execution.worker_release is None or execution.worker_release.stderr != model.stderr
    ):
        errors.append('required diagnostic before held worker release')
    if model.worker_release_seen is not None and (
        execution.worker_release is None or execution.worker_release.seen != model.worker_release_seen
    ):
        errors.append('required file effect before held worker release')
    if model.fixed_input_mtimes:
        expected = dict.fromkeys(model.files, model.fixed_mtime_ns)
        if execution.input_mtimes != (expected, expected):
            errors.append('fixed input file mtimes')
    # These pre-observation assertions are retained in addition to the exact
    # full transcript; they do not substitute for any literal protocol bytes.
    for required in model.required:
        if render_paths(required, runtime) not in observation.stdout:
            errors.append('original required model assertion: ' + repr(required))
    for forbidden in model.forbidden:
        if render_paths(forbidden, runtime) in observation.stdout:
            errors.append('original forbidden model assertion: ' + repr(forbidden))
    previous = -1
    for section in model.sections:
        found = observation.stdout.find(section, previous + 1)
        if found < 0:
            errors.append('original section order assertion: ' + repr(section))
        else:
            previous = found
    if model.user_variable_count is not None and len(re.findall(rb'(?m)^DBV_[0-9]{4} := value-[0-9]+$', observation.stdout)) != model.user_variable_count:
        errors.append('original user-variable population assertion')
    return errors


def prepare(model: Model, directory: Path, runtime: Path, compilations: list[dict[str, Any]] | None = None) -> tuple[h.Case, dict[str, Any]]:
    directory.mkdir(mode=0o755)
    for name, content in model.files.items():
        target = directory / safe_relative(name)
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        target.write_bytes(render_paths(content, runtime))
        target.chmod(0o644)
        os.utime(target, ns=(model.fixed_mtime_ns, model.fixed_mtime_ns))
    for source, output in model.compile_shared:
        compiler = shutil.which('cc')
        if compiler is None:
            raise h.HarnessError('trusted original native fixture requires cc')
        target = directory / safe_relative(output)
        target.parent.mkdir(parents=True, exist_ok=True)
        command = [compiler, '-std=c11', '-Wall', '-Wextra', '-Werror', '-g0', '-O2', '-fPIC', '-shared',
                   str(directory / source), '-o', str(target)]
        with tempfile.TemporaryDirectory(prefix='rmake-database-compiler-') as temporary:
            compile_root = Path(temporary)
            (compile_root / 'home').mkdir()
            (compile_root / 'tmp').mkdir()
            out, err, status, limit, leftover = h.capture(command, compile_root, h.clean_environment(compile_root), 30)
        if status != 0 or limit is not None or leftover:
            raise h.HarnessError('original database native fixture failed compilation: ' + repr(err))
        target.chmod(0o644)
        os.utime(target, ns=(model.fixed_mtime_ns, model.fixed_mtime_ns))
        if compilations is not None:
            compilations.append({'command': command, 'source': source, 'output': output,
                                 'source_sha256': h.sha256_file(directory / source),
                                 'output_sha256': h.sha256_file(target),
                                 'stdout_hex': out.hex(), 'stderr_hex': err.hex()})
    h.validate_fixture(directory)
    case = h.Case(directory, model.id, 'database.output', 'required', model.args, 8, model.environment, {},
                  'merged' if model.merged_output else 'separate')
    filesystem = h.snapshot({'work': directory})
    filesystem.update({name: {'type': 'directory', 'mode': 0o755} for name in ('home', 'tmp')})
    if model.seen or 'work/seen' in filesystem:
        filesystem['work/seen'] = {'type': 'file', 'mode': 0o644, 'size': len(model.seen),
                                  'sha256': hashlib.sha256(model.seen).hexdigest(), 'content': base64.b64encode(model.seen).decode()}
    for name in model.removed_files:
        safe_relative(name)
        key = 'work/' + name
        if key not in filesystem or filesystem[key]['type'] != 'file':
            raise h.HarnessError('expected removal must name one declared regular input file')
        del filesystem[key]
    for name, content in model.extra_files:
        content = render_paths(content, runtime)
        filesystem['work/' + name] = {'type': 'file', 'mode': 0o644, 'size': len(content),
                                      'sha256': hashlib.sha256(content).hexdigest(),
                                      'content': base64.b64encode(content).decode()}
    return case, filesystem


def directory_metadata(model: Model, runtime: Path) -> dict[str, dict[str, int]]:
    result = {}
    for name in model.directories:
        # Neither path selection nor identity values use stdout.
        metadata = (runtime / 'work' / safe_relative(name, dot=True)).stat()
        result[name] = {'device': metadata.st_dev, 'inode': metadata.st_ino, 'mode': metadata.st_mode}
    return result


def input_mtimes(model: Model, runtime: Path) -> dict[str, int | None]:
    times = {}
    for name in model.files:
        try:
            times[name] = (runtime / 'work' / name).lstat().st_mtime_ns
        except FileNotFoundError:
            times[name] = None
    return times


class HeldDatabaseWorker:
    def __init__(self, work: Path, *, observe_seen: bool, expected_stderr: bytes):
        self.work = work
        self.observe_seen = observe_seen
        self.expected_stderr = expected_stderr
        self.stderr = b''
        self.previous = None
        self.release: WorkerRelease | None = None

    def observe_streams(self, _stdout: bytes, stderr: bytes) -> None:
        self.stderr = stderr

    def observe(self, parent: int, stdout: bytes) -> None:
        if self.release is not None:
            return
        # The process can enter its wait before the capture loop sees stderr.
        if self.stderr != self.expected_stderr and self.expected_stderr.startswith(self.stderr):
            return
        proc = Path('/proc', str(parent))
        try:
            channel = (proc / 'wchan').read_text().strip()
            syscall, blocked = (
                (None, True) if channel in held_remake.WAIT_CHANNELS
                else held_remake.poll_wait(proc, channel)
            )
            if not blocked:
                return
            workers = held_remake.active_workers(parent, proc, ('left',))
            if set(workers) != {'left'} or (self.work / 'left.started').read_bytes() != b'started\n':
                return
            child, start = workers['left']
            if (proc / 'task' / str(parent) / 'children').read_bytes().split() != [str(child).encode()]:
                return
            seen = (self.work / 'seen').read_bytes() if self.observe_seen else None
        except (FileNotFoundError, ProcessLookupError):
            return
        signature = (child, start, channel, syscall, stdout, self.stderr, seen)
        if signature != self.previous:
            self.previous = signature
            return
        marker = self.work / 'left.release'
        if marker.exists() or (self.work / 'left.done').exists():
            raise h.HarnessError('held database worker escaped its release barrier')
        pending = marker.with_suffix('.release.tmp')
        pending.write_bytes(b'yes\n')
        pending.chmod(0o644)
        pending.rename(marker)
        self.release = WorkerRelease(parent, child, start, channel, syscall, self.stderr, seen)


def execute(model: Model, case: h.Case, runtime: Path, executable: Path, *,
            expected: portable.Preparation | None = None, clock_witness: portable.PublicWitness | None = None) -> Execution:
    h.reset_workspace(case, runtime, executable)
    before = directory_metadata(model, runtime)
    mtimes_before = input_mtimes(model, runtime) if model.fixed_input_mtimes else None
    plan = expected.plan(model.id, model.stdout, model.dump_count) if expected is not None else None
    public_before = expected.capture(runtime / "work", plan) if expected is not None and plan is not None else {}
    clock = clock_witness.seconds if clock_witness is not None else libc_time
    started = time.time()
    libc_started = clock()
    observer = (HeldDatabaseWorker(runtime / 'work', observe_seen=model.worker_release_seen is not None,
                                   expected_stderr=model.stderr)
                if model.hold_left_worker else None)
    stdout, stderr, status, limit, leftovers = h.capture(
        [str(runtime / 'bin' / 'make'), *case.args], runtime / 'work', h.clean_environment(runtime, case.environment),
        case.timeout, merged=case.output == 'merged', observe=observer.observe if observer else None,
        observe_streams=observer.observe_streams if observer else None)
    clock_error = None
    try:
        clock_interval = (libc_started, clock())
    except (h.HarnessError, OSError) as error:
        if clock_witness is None:
            raise
        # Keep the already-observed process and effects for the guarded report.
        clock_interval, clock_error = None, str(error)
    ended = time.time()
    after = directory_metadata(model, runtime)
    public_after = expected.capture(runtime / "work", plan) if expected is not None and plan is not None else {}
    public = (portable.PublicInputs(expected.config, public_before, public_after, expected.witness, plan)
              if expected is not None and plan is not None else None)
    filesystem = h.snapshot({name: runtime / name for name in ('work', 'home', 'tmp')})
    mtimes = (mtimes_before, input_mtimes(model, runtime)) if mtimes_before is not None else None
    return Execution(h.Observation(stdout, stderr, status, limit, filesystem, leftovers), (started, ended),
                     before, after, clock_interval, public, mtimes,
                     observer.release if observer else None, clock_error)


def evidence(execution: Execution) -> dict[str, Any]:
    observation = execution.observation
    return dict(h.observation_json(observation), stdout_hex=observation.stdout.hex(), stderr_hex=observation.stderr.hex(),
                execution_interval=list(execution.interval), directories_before=execution.directories_before,
                directories_after=execution.directories_after, libc_time_interval=list(execution.libc_time_interval) if execution.libc_time_interval is not None else None,
                **({'libc_time_error': execution.clock_error} if execution.clock_error is not None else {}),
                **({'fixed_input_mtimes_ns': execution.input_mtimes} if execution.input_mtimes is not None else {}),
                **({'held_worker_release': execution.worker_release.evidence()}
                   if execution.worker_release is not None else {}))


def assess(model: Model, runtime: Path, filesystem: dict[str, Any], executions: Iterable[Execution], *,
           startup_host: str | None = None) -> dict[str, Any]:
    expected_errors = []
    filesystem_errors = []
    observations = []
    stable = []
    unexpected_gnu = None
    for execution in executions:
        record = evidence(execution)
        if execution.expected_inputs is not None:
            record['independent_expected_inputs'] = execution.expected_inputs.evidence()
        observations.append(record)
        try:
            prepared = prepare_expected_model(model, execution, startup_host=startup_host)
            if execution.expected_inputs is not None:
                record['prepared_stdout_template_hex'] = prepared.stdout.hex()
            errors = prepared_stream_errors(prepared, runtime, execution)
        except (h.HarnessError, ValueError, KeyError) as error:
            errors = ['independent expected input preparation: ' + str(error)]
        expected_errors.append(errors)
        filesystem_errors.append(execution.observation.filesystem != filesystem)
        stable.append(replace(execution.observation, stdout=model.stdout))
        if startup_host is not None and len(observations) <= 2 and (errors or filesystem_errors[-1]):
            unexpected_gnu = len(observations)
            break
    if unexpected_gnu is None and len(observations) not in (2, 3):
        raise h.HarnessError('database assessment requires GNU2 and optional candidate')
    # Every engine must first match the whole anchored protocol and independent
    # physical/time relations. The remaining fields compare without exemptions.
    repeat = h.differences(stable[0], stable[1]) if len(stable) >= 2 else None
    candidate = h.differences(stable[0], stable[2]) if len(stable) == 3 else None
    if repeat is not None and (expected_errors[0] or expected_errors[1]):
        repeat.append('independent-literal-or-relational-model')
    if candidate is not None and (expected_errors[0] or expected_errors[2]):
        candidate.append('independent-literal-or-relational-model')
    return {'passed': not any(expected_errors) and not any(filesystem_errors) and not repeat and not candidate,
            'expected_errors': expected_errors, 'filesystem_errors': filesystem_errors,
            'oracle_repeat_differences': repeat, 'candidate_differences': candidate,
            'observations': observations,
            **({'unexpected_gnu': unexpected_gnu} if unexpected_gnu is not None else {})}


def run_campaign(selected: list[Model], oracle: Path, candidate: Path | None, root: Path, *,
                 expected: portable.Preparation | None = None,
                 aarch64_startup_profile: dict[str, Any] | None = None,
                 musl_startup_profile: dict[str, Any] | None = None) -> dict[str, Any]:
    if aarch64_startup_profile is not None and musl_startup_profile is not None:
        raise h.HarnessError('select one native startup database profile')
    startup_host = None
    native_report = {}
    execution_options = {}
    host = 'x86-64'
    if aarch64_startup_profile is not None:
        startup_host = AARCH64_HOST
        native_report['aarch64_startup_profile'] = verify_startup_profile(aarch64_startup_profile, selected, startup_host)
        host = 'AArch64 glibc startup single-header selection'
    if musl_startup_profile is not None:
        startup_host = MUSL_HOST
        native_report['musl_startup_profile'] = verify_startup_profile(musl_startup_profile, selected, startup_host)
        host = 'x86-64 dynamic musl startup single-header selection'
    if startup_host is not None and expected is None:
        raise h.HarnessError('native startup database check requires sealed input preparation')
    if startup_host == MUSL_HOST:
        execution_options['clock_witness'] = expected.witness
    inputs = root / 'inputs'
    inputs.mkdir()
    runtime = root / 'runtime'
    runtime.mkdir()
    records = []
    engines = [oracle, oracle] if candidate is None else [oracle, oracle, candidate]
    for model in selected:
        compilations: list[dict[str, Any]] = []
        case, filesystem = (prepare(model, inputs / safe_relative(model.id), runtime, compilations)
                            if model.compile_shared else prepare(model, inputs / safe_relative(model.id), runtime))
        executions = (execute(model, case, runtime, binary, expected=expected, **execution_options) for binary in engines)
        judgment = (assess(model, runtime, filesystem, executions, startup_host=startup_host)
                    if startup_host is not None else assess(model, runtime, filesystem, list(executions)))
        records.append({'id': model.id, 'args': list(case.args), 'environment': case.environment,
                        'expected_status': model.expected_status, 'stdout_template_hex': model.stdout.hex(),
                        'stderr_hex': model.stderr.hex(), 'expected_seen_hex': model.seen.hex(),
                        'directory_slots': list(model.directories), 'input_files_hex': {name: value.hex() for name, value in model.files.items()},
                        'fixed_mtime_ns': model.fixed_mtime_ns, 'expected_filesystem': filesystem,
                        'declared_dump_count': model.dump_count, 'compilations': compilations, **judgment})
        print(('PASS ' if judgment['passed'] else 'FAIL ') + model.id, flush=True)
        if 'unexpected_gnu' in judgment:
            break
    return {'classification': 'Original database protocol qualification; no candidate or ordinary-ledger credit' if candidate is None else 'Original database differential protocol; incomplete feature remains unsupported until all selected models pass',
            'oracle_only': candidate is None, 'passed': all(row['passed'] for row in records), 'runtime_path': str(runtime),
            'functional_cpu_affinity': {'driver': sorted(os.sched_getaffinity(0)), 'child_policy': 'Inherited from driver; h.capture does not change affinity. This is functional containment, not elapsed performance evidence.'},
            'limitations': [f'Pinned C locale, UTC, Linux/{host} GNU4.4.1 configuration; no broad nondeterminism exemptions',
                            'Physical directory identities checked against declared paths before and after each execution',
                            'Only database opening/closing ctime varies within independently sampled libc time(NULL) bounds; high-resolution realtime retained separately and no widened tolerance applied',
                            'Full transcript snapshots are derived from retained GNU2 observations; original independent assertions are also mandatory'],
            'totals': {'cases': len(records), 'pass': sum(row['passed'] for row in records), 'fail': sum(not row['passed'] for row in records)}, 'records': records,
            **native_report}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--oracle', type=Path, default=ROOT / '.tools/oracle/bin/make')
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--oracle-only', action='store_true')
    parser.add_argument('--report', type=Path, default=ROOT / 'artifacts/database-output/campaign.json')
    parser.add_argument('--case', action='append', default=[])
    parser.add_argument('--suite', choices=('core', *JSON_SUITES, 'all'), default='core')
    parser.add_argument('--aarch64-startup-version', action='store_true',
                        help='check startup single-header cases and an optional fixed-clock case on verified AArch64 glibc')
    args = parser.parse_args(argv)
    if args.oracle_only == (args.candidate is not None):
        parser.error('supply either --candidate or --oracle-only')
    report: dict[str, Any] = {'passed': False}
    try:
        available = models(args.suite)
        if args.aarch64_startup_version and not args.case:
            args.case = sorted(STARTUP_VERSION_CASES)
        unknown = set(args.case) - {model.id for model in available}
        if unknown:
            raise h.HarnessError('unknown database cases: ' + ', '.join(sorted(unknown)))
        selected = [model for model in available if not args.case or model.id in args.case]
        profile = reference_oracle.verify(args.oracle)
        identities = {'oracle': h.executable_identity(args.oracle, oracle=True)}
        if args.candidate is not None:
            identities['candidate'] = h.executable_identity(args.candidate)
        with tempfile.TemporaryDirectory(prefix='rmake-database-output-') as temporary:
            root = Path(temporary).resolve()
            report = run_campaign(selected, Path(identities['oracle']['path']),
                                  Path(identities['candidate']['path']) if args.candidate is not None else None, root,
                                  expected=expected_preparation(profile, root),
                                  aarch64_startup_profile=profile if args.aarch64_startup_version else None)
        report['identities'] = identities
        report['source_hashes'] = {name: h.sha256_file(path) for name, path in {
            'driver': Path(__file__), 'models': SOURCES / 'models.toml', 'phases': SOURCES / 'phases.json',
            'search': SOURCES / 'search-spelling.json', 'library': SOURCES / 'library-search.json',
            'conformance': ROOT / 'tools/conformance.py', 'held_remake': Path(held_remake.__file__),
            'held_worker': held_remake.SOURCES / 'worker.py'}.items()}
        report['source_hashes'].update(expected_source_hashes())
        status = (2 if any('unexpected_gnu' in row for row in report.get('records', ()))
                  else 0 if report['passed'] else 1)
    except (h.HarnessError, reference_oracle.OracleError, OSError, ValueError, KeyError) as error:
        report.update(error=str(error), passed=False)
        print('ERROR ' + str(error), flush=True)
        status = 2
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + '\n')
    print('Database output gate:', report.get('totals', {'error': True}), flush=True)
    return status


if __name__ == '__main__':
    raise SystemExit(main())
