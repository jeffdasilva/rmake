#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Exercise real top-level bootstrap, build, packaging, clean and benchmark flows."""
from __future__ import annotations

import argparse
from contextlib import suppress
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import conformance as h
import oracle
import rust

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests/developer-flows'
BOOTSTRAP_LINE = b'python3 tools/oracle.py bootstrap\n'
BOOTSTRAP_RETRY = 'warm-bootstrap-oracle-lock-retry'
BOOTSTRAP_ARCHIVE_RETRY = 'cold-bootstrap-oracle-archive-retry'
ORACLE_INTEGRITY_RETRY = 'warm-bootstrap-oracle-integrity-retry'
CATALOG_RETRY = 'catalog-install-validation-retry'
CATALOG_DESTINATION_RETRY = 'catalog-install-destination-retry'
CATALOG_CLEAN_KEEP_GOING = 'catalog-install-clean-keep-going'
CATALOG_PACKAGE_DIR = 'usr/share/rmake/locale'
CLEAN_RETRY = 'clean-invalid-manifest-retry'
INCLUDE_BUILD = 'build-includedir-change'
PROFILE_BUILD = 'build-profile-isolation'
LOCK_RETRY = 'build-stale-lock-retry'
COMPILE_RETRY = 'build-compile-error-retry'
RELEASE_COMPILE_RETRY = 'release-compile-error-retry'
MIXED_RETRIES = {
    f'build-mixed-{role}-{style}-retry': (role, style)
    for role in ('parent', 'child') for style in ('pipe', 'fifo')
}
BUILD_RETRIES = (LOCK_RETRY, COMPILE_RETRY, RELEASE_COMPILE_RETRY, *MIXED_RETRIES)
COMPILER_ERRORS = {
    'debug': ('src/main.rs', b'developer flow build failure'),
    'release': ('src/release_only.rs', b'developer flow release failure'),
}
BUILD_CASES = (INCLUDE_BUILD, PROFILE_BUILD, *BUILD_RETRIES)
BUILD_PHASES = ('initial', 'changed', 'unchanged')
BUILD_PREFIXES = {'initial': '/opt/SDK one/include', 'changed': '/opt/SDK two/include',
                  'unchanged': '/opt/SDK two/include'}
FILE_WITNESS_CASES = {BOOTSTRAP_ARCHIVE_RETRY, CATALOG_DESTINATION_RETRY, CLEAN_RETRY, *BUILD_CASES}
FAILED_PHASE_REPORTS = {
    BOOTSTRAP_RETRY: 'contended_runs', ORACLE_INTEGRITY_RETRY: 'rejected_runs',
    BOOTSTRAP_ARCHIVE_RETRY: 'rejected_runs',
    CATALOG_RETRY: 'rejected_runs', CATALOG_DESTINATION_RETRY: 'rejected_runs',
    CLEAN_RETRY: 'invalid_manifest_runs',
}
DEV_BUILD_LINE = b'python3 tools/rust.py cargo build --workspace --locked\n'
BUILD_LINE = b'python3 tools/rust.py cargo build --workspace --release --locked\n'
CLEAN_LINE = b'python3 tools/rust.py cargo clean\n'
FINISHED = re.compile(rb'(?m)^    Finished `release` profile \[optimized\] target\(s\) in ([0-9]+(?:\.[0-9]+)?s)\n')
DEV_FINISHED = re.compile(
    rb'(?m)^    Finished `dev` profile \[unoptimized \+ debuginfo\] target\(s\) in ([0-9]+(?:\.[0-9]+)?s)\n')
CLEANED = re.compile(rb'     Removed [1-9][0-9]* files?, [0-9.]+[A-Za-z]+ total\n')
CLEAN_CASES = {
    'clean-ordinary': ((), False, False),
    'clean-parallel-pipe': (('-j2', '--jobserver-style=pipe'), False, False),
    'clean-dry-run': (('-n',), True, False),
    'clean-question': (('-q',), True, False),
    'clean-touch': (('-t',), True, False),
    'clean-default-directory': ((), False, True),
    CLEAN_RETRY: ((), False, False),
}
VALIDATION_CASES = {'bench-validation': 'oracle', 'bench-compare-validation': 'comparison'}
CATALOG_CASES = ('catalog-check', 'catalog-install-staged', CATALOG_RETRY, CATALOG_DESTINATION_RETRY,
                 CATALOG_CLEAN_KEEP_GOING)
READ_ONLY_CASES = ('help', 'doctor')
CASE_IDS = ('warm-bootstrap-oracle', BOOTSTRAP_RETRY, ORACLE_INTEGRITY_RETRY, BOOTSTRAP_ARCHIVE_RETRY,
            *READ_ONLY_CASES,
            *CATALOG_CASES, *BUILD_CASES, *CLEAN_CASES,
            'bench-invalid-repeat', 'bench-invalid-suite', 'bench-compare-missing-executable',
            *VALIDATION_CASES)


def build_phases(case):
    return ('initial', 'rejected', 'changed', 'unchanged') if case in BUILD_RETRIES else BUILD_PHASES


def require(value, description):
    if not value:
        raise h.HarnessError(description)


def execute(executable, work, env, args):
    return h.capture([str(executable), '--no-print-directory', *args], work, env, 40)


def cargo_stderr(stderr, pattern):
    hits = list(pattern.finditer(stderr))
    require(len(hits) == 1, 'expected a single Cargo completion field')
    start, stop = hits[0].span(1)
    return stderr[:start] + b'<cargo-elapsed>' + stderr[stop:]


def digest_tree(root):
    if not root.exists():
        return None
    return h.snapshot({'tree': root})


def tree_witness(snapshot):
    if snapshot is None:
        return None
    return {path: {key: value for key, value in entry.items() if key != 'content'}
            for path, entry in snapshot.items()}


def file_identity(metadata):
    return {'device': metadata.st_dev, 'inode': metadata.st_ino, 'mtime_ns': metadata.st_mtime_ns}


def catalog_package_layout(sources, pending_languages=()):
    parents = ('tree', 'tree/usr', 'tree/usr/share', 'tree/usr/share/rmake')
    expected = {name: {'type': 'directory', 'mode': 0o755} for name in parents}
    prefix = f'tree/{CATALOG_PACKAGE_DIR}'
    for name, item in sources.items():
        relative = name.removeprefix('tree')
        if relative == '/README.md' or relative[1:].partition('/')[0] in pending_languages:
            continue
        mode = 0o755 if item['type'] == 'directory' else 0o644
        expected[prefix + relative] = {**item, 'mode': mode}
    return expected


def process_record(result):
    out, err, status, limit, children = result
    return {'stdout_hex': out.hex(), 'stderr_hex': err.hex(), 'status': status,
            'limit': limit, 'leftover_processes': children}


def run_records(runs):
    return [{'engine': name, **process_record(result)} for name, result in runs]


class UnexpectedGnuProcess(Exception):
    """An observed GNU process did not complete with the expected bounds and status."""


class Subject:
    def __init__(self, root, binary, profile, candidate, *, profile_path=None):
        self.root = root
        self.candidate = candidate
        self.reference = binary
        self.mixed_inputs = ()
        self.benchmark_reports = {}
        self.bootstrap_source = None
        self.bootstrap_payload = None
        # Main starts a fresh list for each GNU sample and leaves this unset for candidates.
        self.gnu_observations = None
        self.work = root / 'work'
        self.home = root / 'home'
        self.tmp = root / 'tmp'
        for directory in (self.work, self.home, self.tmp):
            directory.mkdir()
        self.environment = oracle.clean_environment(self.home) | {
            'TMPDIR': str(self.tmp), 'CARGO_NET_OFFLINE': 'true',
            'CARGO_TERM_COLOR': 'never', 'CARGO_TERM_PROGRESS_WHEN': 'never',
        }
        for name in ('Cargo.toml', 'Cargo.lock', 'src/main.rs'):
            target = self.work / name
            target.parent.mkdir(exist_ok=True)
            shutil.copy2(FIXTURE / name, target)
        for name in ('Makefile', 'tools/rust.py', 'tools/oracle.py', 'tools/benchmark.py',
                     'tools/conformance.py', 'oracle/manifest.json'):
            target = self.work / name
            target.parent.mkdir(exist_ok=True)
            shutil.copy2(ROOT / name, target)
        tools = self.work / '.tools'
        oracle_root = tools / 'oracle'
        (oracle_root / 'bin').mkdir(parents=True)
        shutil.copy2(binary, oracle_root / 'bin/make')
        shutil.copy2(oracle.PROFILE if profile_path is None else profile_path, oracle_root / 'profile.json')
        self.verified = (
            f"Verified GNU Make 4.4.1: {oracle_root / 'bin/make'}\n"
            f"Profile {profile['profile_id']}; binary SHA256 {profile['binary']['sha256']}\n"
        ).encode()
        # The pinned installed compiler is an input. Cargo cache and target
        # paths remain private to this subject; neither clean nor bootstrap
        # is allowed to write to the real checkout.
        host = rust.rustup_host()
        require(host is not None, 'local Rust bootstrap supports x86_64 and AArch64 Linux')
        toolchain = (rust.local_tool_root(host) / 'rustup' / 'toolchains' /
                     f'{rust.TOOLCHAIN}-{host}' / 'bin')
        cargo_bin = rust.local_tool_root(host, tools=tools) / 'cargo' / 'bin'
        cargo_bin.mkdir(parents=True)
        for name in ('cargo', 'rustc'):
            executable = toolchain / name
            require(os.access(executable, os.X_OK), 'run make bootstrap-rust first')
            (cargo_bin / name).symlink_to(executable)
        self.target = self.work / 'target'
        self.explicit_target = root / 'selected-cargo-target'
        self.seed = root / 'clean-seed'
        self.release = root / 'benchmark-target'
        self.neighbor = root / 'unrelated-target'
        self.neighbor.mkdir()
        (self.neighbor / 'keep').write_bytes(b'unrelated target bytes\n')
        (self.home / '.profile').write_bytes(b'# preserve private home\n')
        self.profile = oracle_root
        invocation = root / 'invocation'
        invocation.mkdir()
        self.engine = invocation / 'make'

    def run(self, binary, *args, target=None, expected_status=0):
        env = self.environment.copy()
        if target is not None:
            require(target.is_relative_to(self.root), 'refusing a target outside the subject')
            env['CARGO_TARGET_DIR'] = str(target)
        self.engine.unlink(missing_ok=True)
        self.engine.symlink_to(binary)
        return self.command([str(self.engine), '--no-print-directory', *args], expected_status,
                            lambda: execute(self.engine, self.work, env, list(args)))

    def command(self, argv, expected_status, invoke):
        if self.gnu_observations is None:
            return invoke()
        observation = {'argv': argv, 'expected_status': expected_status}
        try:
            result = invoke()
        except (h.HarnessError, subprocess.TimeoutExpired) as error:
            self.gnu_observations.append(observation | {'capture_error': str(error)})
            raise UnexpectedGnuProcess(f'GNU process capture failed: {error}') from error
        self.gnu_observations.append(observation | process_record(result))
        _, _, status, limit, children = result
        if (status, limit, children) != (expected_status, None, False):
            raise UnexpectedGnuProcess(f'expected GNU status {expected_status}, got {status}, '
                                       f'limit={limit!r}, leftover processes={children}')
        return result

    def protected(self):
        files = ('Makefile', 'Cargo.toml', 'Cargo.lock', 'tools/rust.py',
                 'tools/oracle.py', 'tools/benchmark.py', 'tools/conformance.py',
                 'oracle/manifest.json')
        return {
            'files': {name: h.sha256_file(self.work / name) for name in files},
            'profile': digest_tree(self.profile), 'source': digest_tree(self.work / 'src'),
            'neighbor': digest_tree(self.neighbor), 'home': digest_tree(self.home),
            'temporary': digest_tree(self.tmp),
            'mixed_inputs': {name: h.sha256_file(self.root / name) for name in self.mixed_inputs},
        }

    def build_inputs(self, oracle_binary, selected):
        if set(selected).intersection(MIXED_RETRIES):
            self.mixed_inputs = ('mixed-build.mk', 'mixed-wire.py')
            for name in self.mixed_inputs:
                shutil.copy2(FIXTURE / name, self.root / name)
            (self.root / 'submake').mkdir()
        if BOOTSTRAP_ARCHIVE_RETRY in selected:
            config = oracle.load_config()
            cache = ROOT / '.tools/downloads'
            name = f"make-{config['version']}.tar.gz"
            source = cache if (cache / name).is_file() else self.root / 'bootstrap-input'
            self.bootstrap_source = oracle.download_archive(config, source)
        if set(selected).intersection(CATALOG_CASES):
            shutil.copy2(ROOT / 'tools/catalogs.py', self.work / 'tools/catalogs.py')
            shutil.copytree(ROOT / 'catalogs', self.work / 'catalogs', symlinks=True)
        if set(selected) & CLEAN_CASES.keys() or CATALOG_CLEAN_KEEP_GOING in selected:
            out, err, status, limit, children = self.run(
                oracle_binary, '-j2', '--jobserver-style=pipe', 'build', target=self.seed)
            require((status, limit, children) == (0, None, False), f'Cargo clean seed: {err!r}')
            require(b'cargo build --workspace --locked' in out, 'Cargo build prerequisite did not run')
            require((self.seed / 'debug/rmake').read_bytes()[:4] == b'\x7fELF',
                    'Cargo did not build a real executable')
        if set(selected) & {'bench-compare-missing-executable', 'bench-compare-validation'}:
            out, err, status, limit, children = self.run(oracle_binary, 'release', target=self.release)
            require((status, limit, children) == (0, None, False), f'Cargo benchmark seed: {err!r}')
            require(BUILD_LINE in out, 'Cargo release prerequisite did not run')
            require((self.release / 'release/rmake').read_bytes()[:4] == b'\x7fELF',
                    'Cargo did not build a real release executable')

    def validate_benchmark(self, case, binary):
        kind = VALIDATION_CASES[case]
        compare = kind == 'comparison'
        target = 'bench-compare' if compare else 'bench'
        report = self.work / 'artifacts' / 'bench' / f'validation-{kind}.json'
        require(not report.parent.exists(), 'benchmark must start without a report')
        result = self.run(binary, 'BENCH_VALIDATE=1', f'BENCH_CANDIDATE={self.candidate}',
                          target, target=self.release)
        out, err, status, limit, children = result
        require((status, limit, children) == (0, None, False),
                f'benchmark validation exit: {out!r} {err!r}')
        require(b'python3 tools/oracle.py verify ' in out and self.verified in out
                and b'python3 tools/benchmark.py ' in out and b'--validate-only\n' in out
                and (BUILD_LINE in out) == compare, 'benchmark validation prerequisites differ')
        require(report.is_file() and list(report.parent.iterdir()) == [report],
                'benchmark validation did not produce exactly one separate report')
        data = report.read_bytes()
        decoded = json.loads(data)
        names = ('tiny-noop', 'large-noop', 'expansion')
        engines = ['oracle', 'oracle'] + (['candidate'] if compare else [])
        require(decoded['mode'] == 'validation' and decoded['suite'] == 'core'
                and [entry['name'] for entry in decoded['workloads']] == list(names),
                'benchmark report lacks the untimed core workload inventory')
        for entry in decoded['workloads']:
            require(entry['engine_order'] == engines and entry['status'] == 0
                    and 'measurements' not in entry, 'benchmark workload was timed or not qualified')
            require(all(re.fullmatch(r'[0-9a-f]{64}', entry[f'{field}_sha256'])
                        for field in ('source', 'stdout', 'stderr', 'filesystem')),
                    'benchmark workload report omitted a checked result')
        for name in names:
            require(f'{name}: validated\n'.encode() in out, 'benchmark case did not run')
        current = h.sha256_file(report)
        prior = self.benchmark_reports.setdefault(case, current)
        require(current == prior, 'benchmark report differs across Make drivers')
        report.unlink()
        report.parent.rmdir()
        report.parent.parent.rmdir()
        require(FINISHED.fullmatch(err) if compare else not err,
                f'benchmark validation stderr: {err!r}')
        return out, cargo_stderr(err, FINISHED) if compare else err, status, limit, children

    def observe_read_only(self, case, binary):
        original = digest_tree(self.work)
        result = self.run(binary, case)
        out, err, status, limit, children = result
        require((err, status, limit, children) == (b'', 0, None, False),
                f'{case} model: {result!r}')
        if case == 'help':
            header = b'rmake - GNU Make compatibility development\n\nAvailable targets:\n'
            require(out.startswith(header) and b'\n  doctor ' in out
                    and b'\n  check / ci ' in out, f'help entry points: {out!r}')
        else:
            cargo_command = b'python3 tools/rust.py cargo --version\n'
            oracle_command = b'python3 tools/oracle.py verify --binary "' + os.fsencode(self.profile / 'bin/make') + b'"\n'
            prefix, suffix = cargo_command, oracle_command + self.verified
            require(out.startswith(prefix) and out.endswith(suffix), f'doctor commands: {out!r}')
            cargo = out[len(prefix):-len(suffix)]
            version = re.escape(rust.TOOLCHAIN.encode())
            require(re.fullmatch(rb'cargo ' + version + rb' \([0-9a-f]+ [0-9-]+\)\n', cargo),
                    f'doctor pinned Cargo version: {cargo!r}')
        require(digest_tree(self.work) == original, f'{case} changed its worktree')
        return result

    def run_catalog_install(self, binary, stage, *, target=None, keep_going=False, expected_status=0):
        destination = stage / CATALOG_PACKAGE_DIR
        stdout = b'python3 tools/catalogs.py --install "' + os.fsencode(destination) + b'"\n'
        flags = ('-k',) if keep_going else ()
        goals = ('catalog-install',) if target is None else ('catalog-install', 'clean')
        result = self.run(binary, *flags, f'DESTDIR={stage}', 'PREFIX=/usr', *goals,
                          target=target, expected_status=expected_status)
        return result, stdout

    def catalog_install_failure(self, diagnostic):
        recipe = b'\t$(PYTHON) tools/catalogs.py --install "$(DESTDIR)$(CATALOG_INSTALL_DIR)"'
        line = (self.work / 'Makefile').read_bytes().splitlines().index(recipe) + 1
        return diagnostic + f'make: *** [Makefile:{line}: catalog-install] Error 1\n'.encode()

    def observe_catalogs(self, case, binary):
        sources = self.work / 'catalogs'
        original = digest_tree(sources)
        script = self.work / 'tools/catalogs.py'
        original_script = h.sha256_file(script)
        stage = self.root / 'package stage'
        require(not stage.exists(), 'catalog stage must start absent')
        if case == 'catalog-check':
            result = self.run(binary, 'catalog-check')
            stdout = b'python3 tools/catalogs.py\nVerified 62 owned catalog and notice files.\n'
            require(result == (stdout, b'', 0, None, False), f'catalog check: {result!r}')
            require(not stage.exists(), 'catalog check created package output')
        else:
            try:
                result, stdout = self.run_catalog_install(binary, stage)
                require(result == (stdout, b'', 0, None, False), f'catalog install: {result!r}')
                expected = catalog_package_layout(original)
                require(sum(item['type'] == 'file' for item in expected.values()) == 63,
                        'catalog package input inventory changed')
                require(digest_tree(stage) == expected, 'catalog package bytes or layout differ')
            finally:
                if stage.is_dir():
                    shutil.rmtree(stage)
        require(digest_tree(sources) == original and h.sha256_file(script) == original_script,
                'catalog flow changed source assets')
        return result

    def observe_catalog_install_retry(self, binary, protected):
        sources = self.work / 'catalogs'
        asset = sources / 'fr.po'
        clock = asset.stat()
        stage = self.root / 'package stage'
        require(not os.path.lexists(stage), 'catalog stage must start absent')
        original = digest_tree(sources)
        original_bytes = asset.read_bytes()
        script = self.work / 'tools/catalogs.py'
        script_hash = h.sha256_file(script)
        diagnostic = self.catalog_install_failure(b'catalogs: catalog asset hash differs: fr.po\n')
        try:
            asset.write_bytes(original_bytes + b'\n# disposable catalog validation control\n')
            invalid_mtime = asset.stat().st_mtime_ns
            invalid = digest_tree(sources)
            rejected, stdout = self.run_catalog_install(binary, stage, expected_status=2)
            require(rejected == (stdout, diagnostic, 2, None, False),
                    f'catalog validation failure: {rejected!r}')
            require(not os.path.lexists(stage), 'rejected catalog install created package output')
            require(digest_tree(sources) == invalid and asset.stat().st_mtime_ns == invalid_mtime
                    and h.sha256_file(script) == script_hash
                    and self.protected() == protected, 'rejected catalog install changed protected inputs')
        finally:
            asset.write_bytes(original_bytes)
            os.utime(asset, ns=(clock.st_atime_ns, clock.st_mtime_ns))
            h.remove_tree(stage)
        require(digest_tree(sources) == original, 'catalog validation control was not restored')
        retried = self.observe_catalogs('catalog-install-staged', binary)
        require(asset.stat().st_mtime_ns == clock.st_mtime_ns,
                'catalog retry changed the restored asset modification time')
        return rejected, retried

    def observe_catalog_destination_retry(self, binary, protected, file_witness):
        sources = self.work / 'catalogs'
        script = self.work / 'tools/catalogs.py'
        original = digest_tree(sources)
        script_hash = h.sha256_file(script)
        stage = self.root / 'package stage'
        destination = stage / CATALOG_PACKAGE_DIR
        obstruction = destination / 'fr'
        anchors = (stage / 'packaging-notes', destination / 'local-stage-note')
        languages = (sources / 'languages.txt').read_text(encoding='ascii').splitlines()
        pending = languages[languages.index(obstruction.name):]
        # Sources and notices are installed before compiled locales.
        partial = catalog_package_layout(original, pending)
        complete = catalog_package_layout(original)
        require(sum(item['type'] == 'file' for item in complete.values()) == 63,
                'catalog package input inventory changed')
        require(not os.path.lexists(stage), 'catalog stage must start absent')

        def anchor_metadata():
            return {path.relative_to(stage).as_posix(): file_identity(path.stat()) for path in anchors}

        try:
            destination.mkdir(parents=True)
            for anchor in anchors:
                anchor.write_bytes(b'preserve staged package notes\n')
            for name in ('COPYING', 'de/LC_MESSAGES/make.mo', 'ja/LC_MESSAGES/make.mo'):
                installed = destination / name
                installed.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(sources / name, installed)
            obstruction.write_bytes(b'owned regular directory obstruction\n')
            original_obstruction = obstruction.stat()
            original_anchors = anchor_metadata()
            before = digest_tree(stage)
            blocked = os.fspath(obstruction / 'LC_MESSAGES')
            diagnostic = self.catalog_install_failure(
                f'catalogs: [Errno {errno.ENOTDIR}] Not a directory: {blocked!r}\n'.encode())
            rejected, stdout = self.run_catalog_install(binary, stage, expected_status=2)
            require(rejected == (stdout, diagnostic, 2, None, False),
                    f'catalog destination failure: {rejected!r}')
            rejected_stage = digest_tree(stage)
            require(rejected_stage == (before | partial), 'partial catalog stage differs')
            remaining = obstruction.stat()
            require(os.path.samestat(original_obstruction, remaining)
                    and remaining.st_mtime_ns == original_obstruction.st_mtime_ns
                    and (rejected_anchors := anchor_metadata()) == original_anchors,
                    'rejected catalog install replaced an obstruction or staged anchor')
            require(digest_tree(sources) == original and h.sha256_file(script) == script_hash
                    and self.protected() == protected, 'rejected catalog install changed protected inputs')

            obstruction.unlink()
            retried, stdout = self.run_catalog_install(binary, stage)
            require(retried == (stdout, b'', 0, None, False), f'catalog install retry: {retried!r}')
            retried_stage = digest_tree(stage)
            require(retried_stage == (before | complete)
                    and (retried_anchors := anchor_metadata()) == original_anchors, 'catalog retry changed staged files')
            require(digest_tree(sources) == original and h.sha256_file(script) == script_hash,
                    'catalog retry changed source assets')
            if file_witness is not None:
                file_witness.update(
                    before={'stage': tree_witness(before), 'anchors': original_anchors,
                            'obstruction': file_identity(original_obstruction)},
                    rejected={'stage': tree_witness(rejected_stage), 'anchors': rejected_anchors,
                              'obstruction': file_identity(remaining)},
                    retried={'stage': tree_witness(retried_stage), 'anchors': retried_anchors},
                )
        finally:
            h.remove_tree(stage)
        return rejected, retried

    def observe_catalog_clean_keep_going(self, binary, file_witness):
        sources = self.work / 'catalogs'
        script = self.work / 'tools/catalogs.py'
        original = digest_tree(sources)
        script_hash = h.sha256_file(script)
        stage = self.root / 'package stage'
        destination = stage / CATALOG_PACKAGE_DIR
        obstruction = destination / 'fr'
        anchor = destination / '.integration-keep'
        selected, unselected = self.explicit_target, self.target
        require(not any(os.path.lexists(path) for path in (stage, selected, unselected)),
                'catalog and clean transaction paths must start absent')

        def target_witness(target):
            tree = digest_tree(target)
            if tree is None:
                return None
            executable = tree.get('tree/debug/rmake', {})
            identity = file_identity((target / 'debug/rmake').stat()) if executable.get('type') == 'file' else None
            return {'path': target.relative_to(self.root).as_posix(),
                    'tree': tree_witness(tree), 'executable': identity}

        def phase(stage_snapshot):
            files = stage_snapshot or {}
            anchors = {}
            for name, path in (('anchor', anchor), ('obstruction', obstruction)):
                entry = files.get('tree/' + path.relative_to(stage).as_posix(), {})
                anchors[name] = file_identity(path.stat()) if entry.get('type') == 'file' else None
            return {'stage': tree_witness(stage_snapshot), **anchors,
                    'selected_target': target_witness(selected), 'unselected_target': target_witness(unselected)}

        languages = (sources / 'languages.txt').read_text(encoding='ascii').splitlines()
        pending = languages[languages.index(obstruction.name):]
        partial = catalog_package_layout(original, pending)
        complete = catalog_package_layout(original)
        require(sum(item['type'] == 'file' for item in complete.values()) == 63,
                'catalog package input inventory changed')
        blocked = os.fspath(obstruction / 'LC_MESSAGES')
        diagnostic = self.catalog_install_failure(
            f'catalogs: [Errno {errno.ENOTDIR}] Not a directory: {blocked!r}\n'.encode())
        try:
            shutil.copytree(self.seed, selected, symlinks=True)
            shutil.copytree(self.seed, unselected, symlinks=True)
            destination.mkdir(parents=True)
            obstruction.write_bytes(b'owned regular directory obstruction\n')
            anchor.write_bytes(b'preserve staged package notes\n')
            stage_before = digest_tree(stage)
            before = phase(stage_before)

            rejected, stdout = self.run_catalog_install(binary, stage, target=selected, expected_status=2)
            require(rejected == (stdout, diagnostic, 2, None, False),
                    f'catalog and clean must stop at the failed install: {rejected!r}')
            partial_stage = stage_before | partial
            rejected_stage = digest_tree(stage)
            rejected_files = phase(rejected_stage)
            require(rejected_stage == partial_stage and rejected_files == before | {'stage': tree_witness(partial_stage)},
                    'failed catalog install changed the active Cargo trees or the stage anchors')

            continued, stdout = self.run_catalog_install(
                binary, stage, target=selected, keep_going=True, expected_status=2)
            out, err, status, limit, children = continued
            require((out, status, limit, children) == (stdout + CLEAN_LINE, 2, None, False)
                    and err.startswith(diagnostic) and CLEANED.fullmatch(err[len(diagnostic):]),
                    f'keep-going must clean after the failed catalog install: {continued!r}')
            continued_stage = digest_tree(stage)
            continued_files = phase(continued_stage)
            require(not os.path.lexists(selected) and continued_stage == partial_stage
                    and continued_files == rejected_files | {'selected_target': None},
                    'keep-going failed to remove only the selected Cargo tree')

            obstruction.unlink()
            retried, stdout = self.run_catalog_install(binary, stage, target=selected)
            require(retried == (stdout + CLEAN_LINE, b'     Removed 0 files\n', 0, None, False),
                    f'catalog and clean retry did not install and clean successfully: {retried!r}')
            retried_stage = digest_tree(stage)
            retried_files = phase(retried_stage)
            require(not os.path.lexists(selected) and retried_stage == stage_before | complete
                    and retried_files == continued_files | {'stage': tree_witness(retried_stage), 'obstruction': None},
                    'catalog and clean retry changed the unselected target or failed to complete the stage')
            require(digest_tree(sources) == original and h.sha256_file(script) == script_hash,
                    'catalog and clean changed source assets')
            if file_witness is not None:
                file_witness.update(before=before, rejected=rejected_files | {'make_flags': []},
                                    continued=continued_files | {'make_flags': ['-k']},
                                    retried=retried_files | {'make_flags': []})
        finally:
            for path in (stage, selected, unselected):
                h.remove_tree(path)
        return rejected, continued, retried

    def observe_warm_bootstrap(self, binary):
        result = self.run(binary, 'bootstrap-oracle')
        want = BOOTSTRAP_LINE + self.verified
        require(result == (want, b'', 0, None, False), f'warm bootstrap model: {result!r}')
        require((self.work / '.tools/oracle.lock').is_file(), 'oracle did not take its lock')
        require(not (self.work / '.tools/downloads').exists(), 'warm oracle attempted a download')
        return result

    def rejected_bootstrap(self, diagnostic):
        recipe = b'\t$(PYTHON) tools/oracle.py bootstrap'
        line = (self.work / 'Makefile').read_bytes().splitlines().index(recipe) + 1
        failure = f'make: *** [Makefile:{line}: bootstrap-oracle] Error 2\n'.encode()
        return BOOTSTRAP_LINE, diagnostic + failure, 2, None, False

    def observe_bootstrap_lock_retry(self, binary, protected):
        tools = self.work / '.tools'
        lock_path = tools / 'oracle.lock'
        expected = self.rejected_bootstrap(b'oracle: another oracle bootstrap is already running\n')
        with lock_path.open('ab') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            owner = os.fstat(lock.fileno())
            before = digest_tree(tools)
            blocked = self.run(binary, 'bootstrap-oracle', expected_status=2)
            require(blocked == expected,
                    f'contended bootstrap model: {blocked!r}')
            require(os.path.samestat(owner, lock_path.lstat()) and digest_tree(tools) == before,
                    'contended bootstrap changed the lock or installed tools')
            require(self.protected() == protected, 'contended bootstrap changed protected inputs')
            with lock_path.open('ab') as contender:
                try:
                    fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    pass
                else:
                    raise h.HarnessError('bootstrap contention did not preserve the held lock')
        retried = self.observe_warm_bootstrap(binary)
        require(os.path.samestat(owner, lock_path.lstat()) and digest_tree(tools) == before,
                'bootstrap retry changed the lock or installed tools')
        return blocked, retried

    def observe_oracle_integrity_retry(self, binary, protected):
        installed = self.profile / 'bin/make'
        marker = installed.with_suffix('.invoked')
        tools = self.work / '.tools'
        lock_path = tools / 'oracle.lock'
        with lock_path.open('ab'):
            pass
        original_lock = lock_path.stat()
        original = installed.stat()
        authentic = installed.read_bytes()
        verified_sha = h.sha256_file(installed)
        before = digest_tree(tools)
        require(not marker.exists(), 'oracle execution marker was already present')
        try:
            installed.write_bytes(b'#!/bin/sh\nprintf "unexpected\\n" > "$0.invoked"\nexit 91\n')
            wrong_sha = h.sha256_file(installed)
            require(verified_sha != wrong_sha, 'replacement has the verified digest')
            invalid_tools = digest_tree(tools)
            invalid_protected = {**protected, 'profile': digest_tree(self.profile)}
            expected = self.rejected_bootstrap(
                f'oracle: oracle binary SHA256 mismatch: expected {verified_sha}, '
                f'got {wrong_sha}; executable was not run\n'.encode())
            rejected = self.run(binary, 'bootstrap-oracle', expected_status=2)
            require(rejected == expected, f'bootstrap integrity failure: {rejected!r}')
            require(not marker.exists() and os.path.samestat(original, installed.stat())
                    and os.path.samestat(original_lock, lock_path.stat())
                    and digest_tree(tools) == invalid_tools and self.protected() == invalid_protected,
                    'rejected bootstrap executed the replacement or changed its workspace')
        finally:
            installed.write_bytes(authentic)
            os.utime(installed, ns=(original.st_atime_ns, original.st_mtime_ns))
        require(digest_tree(tools) == before and self.protected() == protected,
                'oracle integrity control was not restored')
        retried = self.observe_warm_bootstrap(binary)
        require(os.path.samestat(original, installed.stat())
                and installed.stat().st_mtime_ns == original.st_mtime_ns
                and os.path.samestat(original_lock, lock_path.stat()) and digest_tree(tools) == before,
                'bootstrap retry changed the restored install or lock')
        return rejected, retried

    def cold_bootstrap_binary(self, binary, log):
        prefix = os.fsencode(log.parent / '.oracle-build-')
        with log.open('rb') as stream:
            source = re.match(rb'\$ (' + re.escape(prefix) + rb'([a-z0-9_]+))/source/', stream.readline())
        require(source is not None, 'cold bootstrap log lacks the configure source directory')
        with tempfile.TemporaryDirectory(prefix='oracle-compare-', dir=self.root) as directory:
            product = Path(directory) / 'make'
            result = h.capture(
                ['/usr/bin/objcopy', '--remove-section', '.note.gnu.build-id', str(binary), str(product)],
                self.work, self.environment, 5,
            )
            require(result == (b'', b'', 0, None, False), f'cold bootstrap binary comparison: {result!r}')
            # The compiler can embed the absolute source directory in diagnostics.
            placeholder = prefix + b'X' * len(source[2])
            return hashlib.sha256(product.read_bytes().replace(source[1], placeholder)).hexdigest()

    def observe_bootstrap_archive_retry(self, binary, file_witness):
        tools = self.work / '.tools'
        downloads, log = tools / 'downloads', tools / 'oracle-build.log'
        backup = self.root / 'warm-oracle'
        require(self.bootstrap_source is not None, 'cold bootstrap source was not prepared')
        require(all(not os.path.lexists(path) for path in (downloads, log, backup)),
                'cold bootstrap paths must start absent')

        archive = downloads / self.bootstrap_source.name
        expected_hash = h.sha256_file(self.bootstrap_source)
        lock = tools / 'oracle.lock'
        with lock.open('ab'):
            pass
        lock_identity = file_identity(lock.stat())
        self.profile.rename(backup)
        try:
            downloads.mkdir()
            archive.write_bytes(b'corrupted private GNU Make source archive\n')
            corrupted_hash = h.sha256_file(archive)
            corrupt_archive = file_identity(archive.stat()) | {'sha256': corrupted_hash}
            initial_tools = digest_tree(tools)
            rejection = self.rejected_bootstrap(
                f'oracle: archive SHA256 mismatch for {archive}: expected {expected_hash}, '
                f'got {corrupted_hash}; archive was not executed\n'.encode())
            rejected = self.run(binary, 'bootstrap-oracle', expected_status=2)
            require(rejected == rejection, f'cold bootstrap rejected archive: {rejected!r}')
            rejected_archive = file_identity(archive.stat()) | {'sha256': h.sha256_file(archive)}
            require(rejected_archive == corrupt_archive and digest_tree(tools) == initial_tools
                    and file_identity(lock.stat()) == lock_identity,
                    'rejected archive changed the cache, lock or install state')

            shutil.copyfile(self.bootstrap_source, archive)
            restored = file_identity(archive.stat()) | {'sha256': h.sha256_file(archive)}
            require(restored['sha256'] == expected_hash, 'cold bootstrap archive was not restored')
            retried = self.run(binary, 'bootstrap-oracle')
            installed = self.profile / 'bin/make'
            profile = oracle.verify(installed, self.profile / 'profile.json')
            identity = profile['profile_id']
            binary_hash = profile['binary']['sha256']
            require(profile['build']['build_log_sha256'] == h.sha256_file(log),
                    'cold bootstrap build log does not match the installed profile')
            canonical_hash = self.cold_bootstrap_binary(installed, log)
            payload = tree_witness(digest_tree(self.profile))
            require(payload['tree/bin/make']['sha256'] == binary_hash,
                    'cold bootstrap executable changed during verification')
            comparable = {name: entry for name, entry in payload.items() if name != 'tree/profile.json'}
            comparable['tree/bin/make'] = {**payload['tree/bin/make'], 'sha256': canonical_hash}
            if self.bootstrap_payload is None:
                self.bootstrap_payload = comparable
            different = sorted(name for name in comparable.keys() | self.bootstrap_payload.keys()
                               if comparable.get(name) != self.bootstrap_payload.get(name))
            require(not different, f'cold bootstrap installed different files across drivers: {different}')
            require((file_identity(archive.stat()) | {'sha256': h.sha256_file(archive)}) == restored
                    and file_identity(lock.stat()) == lock_identity and not list(tools.glob('.oracle-build-*')),
                    'cold bootstrap changed the restored archive or lock, or left temporary build files')
            out, err, status, limit, children = retried
            stdout = BOOTSTRAP_LINE + (
                f'Verified GNU Make 4.4.1: {installed}\n'
                f'Profile {identity}; binary SHA256 {binary_hash}\n'
            ).encode()
            jobs = min(4, os.cpu_count() or 1)
            stderr = f'Building GNU Make 4.4.1 with {jobs} jobs; log: {log}\n'.encode()
            require(retried == (stdout, stderr, 0, None, False), f'cold bootstrap retry: {retried!r}')
            if file_witness is not None:
                file_witness.update(
                    before={'archive': corrupt_archive, 'lock': lock_identity},
                    rejected={'archive': rejected_archive, 'observation': process_record(rejected)},
                    retried={'archive': restored, 'observation': process_record(retried),
                             'profile': profile, 'installed': payload, 'canonical_binary_sha256': canonical_hash},
                )
            # Bind the original IDs above and compare their stable counterparts.
            reported_ids = f'Profile {identity}; binary SHA256 {binary_hash}'.encode()
            compared_ids = f'Profile <verified-cold-profile>; binary SHA256 {canonical_hash}'.encode()
            out = out.replace(reported_ids, compared_ids, 1)
            return rejected, (out, err, status, limit, children)
        finally:
            h.remove_tree(self.profile)
            backup.rename(self.profile)
            h.remove_tree(downloads)
            log.unlink(missing_ok=True)

    def build_command(self, binary, phase, args, goals):
        out, err, status, limit, children = self.run(binary, *args, *goals, target=self.explicit_target)
        commands = b''.join(DEV_BUILD_LINE if goal == 'build' else BUILD_LINE for goal in goals)
        require((out, status, limit, children) == (commands, 0, None, False),
                f'{phase} build command: {out!r} {err!r}')
        compiling = b'   Compiling rmake v0.0.0 (' + os.fsencode(self.work) + b')\n'
        header = b'' if phase == 'unchanged' else compiling
        # The paired build is serial. Require each compilation and completion
        # in goal order, masking only that completion's elapsed field.
        cursor = 0
        normalized = err
        for goal in goals:
            pattern = DEV_FINISHED if goal == 'build' else FINISHED
            match = pattern.match(err, cursor + len(header))
            require(err.startswith(header, cursor) and match, f'{phase} Cargo compilation: {err!r}')
            cursor = match.end()
            normalized = cargo_stderr(normalized, pattern)
        require(cursor == len(err), f'{phase} unexpected Cargo output: {err[cursor:]!r}')
        return (out, normalized, status, limit, children), err

    def check_product(self, phase, profile, previous, changed, option, expected):
        program = self.explicit_target / profile / 'rmake'
        require(program.is_file() and not program.is_symlink() and os.access(program, os.X_OK)
                and program.resolve().is_relative_to(self.root.resolve()),
                f'{phase} build did not produce the selected {profile} executable')
        info = program.stat()
        output = file_identity(info) | {'mode': info.st_mode, 'sha256': h.sha256_file(program)}
        if changed:
            require(output['sha256'] != previous['sha256'], 'changed prefix kept the old executable')
        elif previous is not None:
            require(output == previous, f'{phase} build modified the executable for {profile}')
        # Smoke-test the embedded setting in a clean environment outside make.
        command = [str(program), option]
        smoke = self.command(command, 0, lambda: h.capture(command, self.work, self.environment, 5))
        kind = 'include directory' if option == '--print-includedir' else f'{profile} configuration'
        require(smoke == (expected.encode() + b'\n', b'', 0, None, False),
                f'{phase} compiled {kind}: {smoke!r}')
        return {'executable': output, 'smoke': process_record(smoke)}

    def check_mixed_wire(self, parent, child, style, prefix):
        records = []
        for level, engine in enumerate((parent, child), 1):
            path = self.root / f'mixed-wire-{level}.json'
            require(path.is_file() and not path.is_symlink(), f'missing jobserver witness at level {level}')
            try:
                record = json.loads(path.read_bytes())
            except (ValueError, RecursionError) as error:
                raise h.HarnessError(f'invalid jobserver witness at level {level}') from error
            path.unlink()
            require(isinstance(record, dict) and 'includedir' in record
                    and all(isinstance(record.get(k), str) for k in ('engine', 'auth', 'flags'))
                    and all(type(record.get(k)) is int for k in ('pid', 'device', 'inode')),
                    f'incomplete jobserver witness at level {level}')
            require(record['engine'] == str(engine.resolve()),
                    f'wrong make executable at level {level}: {record["engine"]}')
            require(record['includedir'] == (None if level == 1 else prefix),
                    f'unexpected include directory at level {level}')
            records.append(record)
        outer, inner = records
        require(outer['pid'] != inner['pid'], 'both Make levels named the same process')
        auth = outer['auth']
        if style == 'fifo':
            fifo = self.tmp / f"GMfifo{outer['pid']}"
            escaped = ''.join('\\' + c if c in ' \t\\' else c for c in str(fifo))
            require(auth == 'fifo:' + escaped and not os.path.lexists(fifo),
                    'expected the top-level jobserver FIFO and its removal')
        else:
            require(re.fullmatch(r'[0-9]+,[0-9]+', auth), 'expected a numbered jobserver pipe')
        require(all(outer[k] == inner[k] for k in ('auth', 'device', 'inode')),
                'recursive build did not share its jobserver')
        header = f' -j2 -Orecurse --jobserver-auth={auth} --no-print-directory -- '
        settings = ['RMAKE_INCLUDEDIR=' + prefix.replace(' ', r'\ '), 'MAKE=../submake/make']
        require(outer['flags'] == header + ' '.join(settings)
                and inner['flags'] == header + ' '.join(reversed(settings)),
                'mixed build flags or override order changed')
        return {'parent': outer, 'child': inner}

    def reject_stale_lock(self, binary, args, *, mixed=False):
        lock = self.work / 'Cargo.lock'
        original, info = lock.read_bytes(), lock.stat()
        version = b'version = "0.0.0"'
        require(original.count(version) == 1, 'expected one development fixture package')
        stale = original.replace(version, b'version = "0.0.1"')
        recipe = b'\t+$(CARGO) build --workspace --locked'
        line = (self.work / 'Makefile').read_bytes().splitlines().index(recipe) + 1
        owner = 'make[1]' if mixed else 'make'
        diagnostic = (b'error: the lock file ' + os.fsencode(lock)
                      + b' needs to be updated but --locked was passed to prevent this\n'
                        b'If you want to try to generate the lock file without accessing the network, '
                        b'remove the --locked flag and use --offline instead.\n'
                      + f'{owner}: *** [Makefile:{line}: build] Error 101\n'.encode())
        if mixed:
            driver = (self.root / 'mixed-build.mk').read_bytes().splitlines()
            line = driver.index(b'\t+@$(MAKE) -f Makefile -f ../mixed-build.mk build') + 1
            diagnostic += f'make: *** [../mixed-build.mk:{line}: build] Error 2\n'.encode()
        built = digest_tree(self.explicit_target)
        try:
            lock.write_bytes(stale)
            stale_identity = file_identity(lock.stat())
            protected = self.protected()
            result = self.run(binary, *args, 'build', target=self.explicit_target, expected_status=2)
            require(result == (DEV_BUILD_LINE, diagnostic, 2, None, False),
                    f'stale lock rejection: {result!r}')
            require(self.protected() == protected and file_identity(lock.stat()) == stale_identity,
                    'rejected build changed the stale lock or other protected inputs')
            require(digest_tree(self.explicit_target) == built, 'rejected build changed the Cargo target')
        finally:
            lock.write_bytes(original)
            os.utime(lock, ns=(info.st_atime_ns, info.st_mtime_ns))
        require(file_identity(lock.stat()) == file_identity(info), 'lockfile identity changed during retry')
        return result, diagnostic

    def reject_compile_error(self, binary, args, *, profile='debug'):
        source_name, message = COMPILER_ERRORS[profile]
        source = self.work / source_name
        original, info = source.read_bytes(), source.stat()
        invalid = b'compile_error!("' + message + b'")'
        recipe = b'\t+$(CARGO) build --workspace '
        if profile == 'release':
            goals = ('build', 'release')
            recipe += b'--release '
            commands = DEV_BUILD_LINE + BUILD_LINE
        else:
            goals = ('build',)
            commands = DEV_BUILD_LINE
        line = (self.work / 'Makefile').read_bytes().splitlines().index(recipe + b'--locked') + 1
        diagnostic = (b'   Compiling rmake v0.0.0 (' + os.fsencode(self.work) + b')\n'
                      b'error: ' + message + b'\n --> ' + source_name.encode() + b':1:1\n  |\n1 | '
                      + invalid + b';\n  | ' + b'^' * len(invalid) + b'\n\n'
                      b'error: could not compile `rmake` (bin "rmake") due to 1 previous error\n'
                      + f'make: *** [Makefile:{line}: {goals[-1]}] Error 101\n'.encode())
        try:
            source.write_bytes(invalid + b';\n' + original)
            identity = file_identity(source.stat())
            protected = self.protected()
            result = self.run(binary, *args, *goals, target=self.explicit_target, expected_status=2)
            out, err, status, limit, children = result
            warm = b''
            if profile == 'release':
                completion = DEV_FINISHED.match(err)
                require(completion is not None, f'release rejection did not follow a warm development build: {err!r}')
                warm = completion.group()
            require(result == (commands, warm + diagnostic, 2, None, False),
                    f'compiler rejection: {result!r}')
            require(self.protected() == protected and file_identity(source.stat()) == identity,
                    'rejected build changed the invalid source or other protected inputs')
        finally:
            source.write_bytes(original)
            os.utime(source, ns=(info.st_atime_ns, info.st_mtime_ns))
        require(file_identity(source.stat()) == file_identity(info), 'source identity changed during retry')
        compared = cargo_stderr(err, DEV_FINISHED) if profile == 'release' else err
        return (out, compared, status, limit, children), err

    def compiler_diagnostic_digest(self, phase, *, profile='debug'):
        # Cargo may update incremental work files on failure. Check the pinned
        # compiler's saved error and require its removal on a successful retry.
        diagnostics = list((self.explicit_target / profile / '.fingerprint').glob('rmake-*/output-bin-rmake'))
        if phase != 'rejected':
            require(not diagnostics, f'{phase} {profile} build left a cached compiler diagnostic')
            return None
        require(len(diagnostics) == 1 and diagnostics[0].is_file() and not diagnostics[0].is_symlink(),
                'missing compiler diagnostic after rejection')
        data = diagnostics[0].read_bytes()
        source_name, message = COMPILER_ERRORS[profile]
        require(b'"message":"' + message + b'"' in data
                and b'"file_name":"' + source_name.encode() + b'"' in data,
                'cached diagnostic did not describe the rejected source')
        return hashlib.sha256(data).hexdigest()

    def observe_release_compile_retry(self, binary, file_witness):
        source = self.work / 'src/main.rs'
        module = self.work / COMPILER_ERRORS['release'][0]
        require(not os.path.lexists(module), 'release-only build input must start absent')
        original, info = source.read_bytes(), source.stat()
        try:
            source.write_bytes(original + b'\n#[cfg(not(debug_assertions))]\nmod release_only;\n')
            module.write_bytes(b'// Release-only input for the developer flow.\n')
            return self.observe_build(RELEASE_COMPILE_RETRY, binary, self.protected(), file_witness)
        finally:
            module.unlink(missing_ok=True)
            source.write_bytes(original)
            os.utime(source, ns=(info.st_atime_ns, info.st_mtime_ns))

    def observe_build(self, case, binary, protected, file_witness):
        target = self.explicit_target
        require(not os.path.lexists(target) and not os.path.lexists(self.target),
                'incremental build must start without a target directory')
        samples = []
        previous = {}
        release_only = case == RELEASE_COMPILE_RETRY
        paired = case == PROFILE_BUILD or release_only
        mixed = case in MIXED_RETRIES
        if mixed:
            role, style = MIXED_RETRIES[case]
            binary, child = (binary, self.reference) if role == 'parent' else (self.reference, binary)
            submake = self.root / 'submake/make'
            submake.symlink_to(child)
        else:
            style = 'fifo' if case == LOCK_RETRY else 'pipe'
        try:
            for phase in build_phases(case):
                if not paired:
                    prefix = BUILD_PREFIXES['changed' if phase == 'rejected' else phase]
                    args = ['-j2', f'--jobserver-style={style}']
                    if mixed:
                        args.extend(['--output-sync=recurse', 'MAKE=../submake/make', '-f', '../mixed-build.mk'])
                    elif case == COMPILE_RETRY:
                        args.append('--output-sync=recurse')
                    args.append(f'RMAKE_INCLUDEDIR={prefix}')
                    goals = ['build']
                    option = '--print-includedir'
                    # A rejected rebuild must leave the initial executable usable.
                    expected = {'debug': BUILD_PREFIXES['initial'] if phase == 'rejected' else prefix}
                else:
                    original, updated = '/opt/SDK one/lib', '/opt/SDK two/lib'
                    prefix = updated if phase == 'changed' or (release_only and phase == 'unchanged') else original
                    args = ['-j1', f'RMAKE_LIBDIR={prefix}']
                    goals = {'initial': ['build', 'release'], 'rejected': ['build', 'release'],
                             'changed': ['release'], 'unchanged': ['release' if release_only else 'build']}[phase]
                    option = '--print-profile'
                    release = original if phase in ('initial', 'rejected') else updated
                    expected = {'debug': f'debug_assertions=true libdir={original}',
                                'release': f'debug_assertions=false libdir={release}'}

                if phase == 'rejected':
                    if release_only:
                        process, err = self.reject_compile_error(binary, args, profile='release')
                    elif case == COMPILE_RETRY:
                        process, err = self.reject_compile_error(binary, args)
                    else:
                        process, err = self.reject_stale_lock(binary, args, mixed=mixed)
                else:
                    process, err = self.build_command(binary, phase, args, goals)
                if mixed:
                    wire = self.check_mixed_wire(binary, child, style, prefix)
                products = {}
                for profile, message in expected.items():
                    changed = phase == 'changed' and profile == ('release' if paired else 'debug')
                    products[profile] = self.check_product(phase, profile, previous.get(profile),
                                                           changed, option, message)
                    previous[profile] = products[profile]['executable']
                require(not os.path.lexists(self.target) and self.protected() == protected,
                        f'{phase} build changed protected inputs or the default target directory')
                # Compare content hashes across drivers, but compare inode and
                # timestamp only between stages of the same build.
                hashes = {key: info['sha256'] for key, info in previous.items()}
                if mixed and style == 'pipe':
                    # Descriptor numbers, unlike live pipe inodes, must also
                    # agree across the GNU and mixed executions.
                    hashes['pipe_auth'] = wire['parent']['auth']
                if release_only:
                    products['release']['diagnostic_sha256'] = self.compiler_diagnostic_digest(phase, profile='release')
                    hashes['compiler_diagnostic'] = products['release']['diagnostic_sha256']
                    self.compiler_diagnostic_digest('unchanged')
                    module = os.fsencode(self.work / COMPILER_ERRORS['release'][0])
                    for profile, product in products.items():
                        dependencies = (target / profile / 'rmake.d').read_bytes()
                        require((module in dependencies) == (profile == 'release'),
                                f'{phase} {profile} build has incorrect release-only dependencies')
                        product['depfile_sha256'] = hashlib.sha256(dependencies).hexdigest()
                elif case == COMPILE_RETRY:
                    digest = self.compiler_diagnostic_digest(phase)
                    products['debug']['diagnostic_sha256'] = digest
                    hashes['compiler_diagnostic'] = digest
                if file_witness is not None:
                    witness = {'products': products} if paired else products['debug']
                    file_witness[phase] = {'args': args + goals, 'stderr_hex': err.hex(), **witness}
                    if mixed:
                        file_witness[phase]['jobserver'] = wire
                samples.append((process, hashes))
        finally:
            if mixed:
                submake.unlink()
                for level in (1, 2):
                    (self.root / f'mixed-wire-{level}.json').unlink(missing_ok=True)
            if target.exists():
                shutil.rmtree(target)
        require(not os.path.lexists(target), 'incremental build left its private Cargo target')
        return samples

    def observe_clean_manifest_rejection(self, binary, target, other, file_witness):
        manifest = self.work / 'Cargo.toml'
        clock = manifest.stat()
        original = manifest.read_bytes()
        setting = b'resolver = "3"\n'
        require(original.count(setting) == 1, 'clean fixture must have one workspace resolver')
        invalid = original.replace(setting, setting * 2, 1)
        recipe_line = (self.work / 'Makefile').read_bytes().splitlines().index(b'\t+$(CARGO) clean') + 1
        diagnostic = (b'error: duplicate key\n --> Cargo.toml:5:1\n  |\n'
                      b'5 | resolver = "3"\n  | ^^^^^^^^\n  |\n'
                      + f'make: *** [Makefile:{recipe_line}: clean] Error 101\n'.encode())
        selected_before, other_before = digest_tree(target), digest_tree(other)
        outputs = {'selected_executable': target / 'debug/rmake', 'unselected_marker': other / 'keep'}
        output_stats = {name: path.stat() for name, path in outputs.items()}
        try:
            manifest.write_bytes(invalid)
            invalid_stat = manifest.stat()
            protected = self.protected()
            rejected = self.run(binary, 'clean', target=target, expected_status=2)
            require(rejected == (CLEAN_LINE, diagnostic, 2, None, False),
                    f'clean manifest rejection: {rejected!r}')
            require((selected_rejected := digest_tree(target)) == selected_before
                    and (other_rejected := digest_tree(other)) == other_before,
                    'rejected clean changed a Cargo target')
            rejected_stats = {}
            for name, path in outputs.items():
                before, after = output_stats[name], path.stat()
                require(os.path.samestat(before, after) and before.st_mtime_ns == after.st_mtime_ns,
                        f'rejected clean replaced or updated {path.name}')
                rejected_stats[name] = after
            rejected_stat = manifest.stat()
            require(rejected_stat.st_mtime_ns == invalid_stat.st_mtime_ns
                    and (rejected_protected := self.protected()) == protected,
                    'rejected clean changed protected inputs')
        finally:
            manifest.write_bytes(original)
            os.utime(manifest, ns=(clock.st_atime_ns, clock.st_mtime_ns))
        restored = manifest.read_bytes()
        require(restored == original and (restored_stat := manifest.stat()).st_mtime_ns == clock.st_mtime_ns,
                'clean manifest was not restored before retry')
        if file_witness is not None:
            file_witness.update(
                before={
                    'original_manifest': {**file_identity(clock), 'sha256': hashlib.sha256(original).hexdigest()},
                    'manifest': {**file_identity(invalid_stat), 'sha256': protected['files']['Cargo.toml']},
                    'selected_target': tree_witness(selected_before),
                    'unselected_target': tree_witness(other_before),
                    'outputs': {name: file_identity(state) for name, state in output_stats.items()},
                },
                rejected={
                    'manifest': {**file_identity(rejected_stat), 'sha256': rejected_protected['files']['Cargo.toml']},
                    'selected_target': tree_witness(selected_rejected),
                    'unselected_target': tree_witness(other_rejected),
                    'outputs': {name: file_identity(state) for name, state in rejected_stats.items()},
                },
                retried={'manifest_before_retry': {
                    **file_identity(restored_stat), 'sha256': hashlib.sha256(restored).hexdigest(),
                }},
            )
        return rejected

    def observe(self, case, binary, *, file_witness=None):
        before = self.protected()
        if case == 'warm-bootstrap-oracle':
            result = self.observe_warm_bootstrap(binary)
        elif case == BOOTSTRAP_RETRY:
            result = self.observe_bootstrap_lock_retry(binary, before)
        elif case == ORACLE_INTEGRITY_RETRY:
            result = self.observe_oracle_integrity_retry(binary, before)
        elif case == BOOTSTRAP_ARCHIVE_RETRY:
            result = self.observe_bootstrap_archive_retry(binary, file_witness)
        elif case in READ_ONLY_CASES:
            result = self.observe_read_only(case, binary)
        elif case == CATALOG_RETRY:
            result = self.observe_catalog_install_retry(binary, before)
        elif case == CATALOG_DESTINATION_RETRY:
            result = self.observe_catalog_destination_retry(binary, before, file_witness)
        elif case == CATALOG_CLEAN_KEEP_GOING:
            result = self.observe_catalog_clean_keep_going(binary, file_witness)
        elif case in CATALOG_CASES:
            result = self.observe_catalogs(case, binary)
        elif case == RELEASE_COMPILE_RETRY:
            result = self.observe_release_compile_retry(binary, file_witness)
        elif case in BUILD_CASES:
            result = self.observe_build(case, binary, before, file_witness)
        elif case in CLEAN_CASES:
            flags, preserved, default = CLEAN_CASES[case]
            target = self.target if default else self.explicit_target
            other = self.explicit_target if default else self.target
            require(not target.exists() and not other.exists(), 'clean paths must start absent')
            other.mkdir()
            (other / 'keep').write_bytes(b'preserve the unselected Cargo target\n')
            other_before = digest_tree(other)
            shutil.copytree(self.seed, target, symlinks=True)
            target_before = digest_tree(target)
            try:
                rejected = (self.observe_clean_manifest_rejection(binary, target, other, file_witness)
                            if case == CLEAN_RETRY else None)
                result = self.run(binary, *flags, 'clean', target=None if default else target)
                out, err, status, limit, children = result
                require((out, status, limit, children) == (CLEAN_LINE, 0, None, False),
                        f'clean model: {result!r}')
                require(err == b'' if preserved else CLEANED.fullmatch(err), f'clean stderr: {err!r}')
                target_after = digest_tree(target)
                require(target_after == (target_before if preserved else None),
                        'clean target contents did not match selected mode')
                other_after = digest_tree(other)
                require(other_after == other_before, 'clean touched the unselected Cargo target')
                if rejected is not None:
                    require(not os.path.lexists(target), 'clean retry left the selected target path')
                    if file_witness is not None:
                        file_witness['retried'].update(
                            selected_target=tree_witness(target_after), unselected_target=tree_witness(other_after),
                        )
                    result = rejected, result
            finally:
                if other.exists():
                    shutil.rmtree(other)
                if target.exists():
                    shutil.rmtree(target)
        elif case in VALIDATION_CASES:
            result = self.validate_benchmark(case, binary)
        else:
            missing = self.root / 'absent-candidate'
            compare = case == 'bench-compare-missing-executable'
            if compare:
                args = (f'BENCH_CANDIDATE={missing}', 'BENCH_REPEAT=3', 'bench-compare')
                diagnostic = b'executable not found or not executable: ' + os.fsencode(missing)
            elif case == 'bench-invalid-repeat':
                args = ('BENCH_REPEAT=2', 'bench')
                diagnostic = b'--repeat must be between 3 and 1000'
            else:
                args = ('BENCH_SUITE=unselected-suite', 'bench')
                diagnostic = b"invalid choice: 'unselected-suite'"
            release_path = self.release / 'release/rmake'
            release_sha = h.sha256_file(release_path) if compare else None
            out, err, status, limit, children = self.run(binary, *args, target=self.release, expected_status=2)
            require((status, limit, children) == (2, None, False) and err.count(diagnostic) == 1,
                    f'benchmark precondition model: {out!r} {err!r}')
            require(b'python3 tools/oracle.py verify ' in out and self.verified in out and
                    b'python3 tools/benchmark.py ' in out and (BUILD_LINE in out) == compare,
                    'benchmark flow skipped or added a real prerequisite')
            require(not (self.work / 'artifacts/bench').exists() and not missing.exists(),
                    'benchmark precondition produced an unexpected result file')
            if compare:
                require(h.sha256_file(release_path) == release_sha, 'warm release executable changed')
                err = cargo_stderr(err, FINISHED)
            result = (out, err, status, limit, children)
        require(self.protected() == before, 'developer flow changed protected inputs')
        return result


def main(argv=None, *, profile_path=None, verify_reference=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--oracle', type=Path, default=oracle.PREFIX / 'bin/make')
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--case', choices=CASE_IDS, action='append')
    args = parser.parse_args(argv)
    default_cases = tuple(case for case in CASE_IDS if case != CATALOG_CLEAN_KEEP_GOING)
    selected = tuple(dict.fromkeys(args.case)) if args.case else default_cases
    try:
        return run_campaign(args, selected, profile_path, verify_reference)
    except (h.HarnessError, oracle.OracleError, OSError) as error:
        # A failed setup or identity check must not leave an earlier success
        # at this path. Preserve the original exception if publication fails.
        with suppress(OSError, ValueError, RecursionError):
            if args.report.is_file() and not args.report.is_symlink():
                prior = json.loads(args.report.read_bytes())
                if isinstance(prior, dict) and {'passed', 'cases'} <= prior.keys():
                    failed = {'passed': 0, 'cases': 0, 'results': [], 'requested_cases': selected,
                              'error': str(error)}
                    args.report.write_text(json.dumps(failed, indent=2) + '\n')
        raise


def run_campaign(args, selected, profile_path, verify_reference):
    binary = args.oracle.absolute()
    candidate = args.candidate.absolute()
    profile = (oracle.verify if verify_reference is None else verify_reference)(binary)
    require(candidate.is_file() and os.access(candidate, os.X_OK), 'candidate executable is unavailable')
    candidate_sha256 = h.sha256_file(candidate)
    makefile_sha256 = h.sha256_file(ROOT / 'Makefile')
    results = []
    unexpected_gnu = None
    previous_umask = os.umask(0o022)
    try:
        with tempfile.TemporaryDirectory(prefix='rmake-developer-flows-') as directory:
            subject = Subject(Path(directory), binary, profile, candidate, profile_path=profile_path)
            subject.gnu_observations = []
            try:
                subject.build_inputs(binary, selected)
            except UnexpectedGnuProcess as error:
                unexpected_gnu = {'case': None, 'engine': 'gnu-setup', 'error': str(error),
                                  'observations': subject.gnu_observations}
                print('FAIL GNU setup', error, flush=True)
            for case in selected:
                if unexpected_gnu is not None:
                    break
                runs, errors, file_witnesses = [], [], {}
                for name, executable in (('gnu-first', binary), ('gnu-second', binary), ('candidate', candidate)):
                    subject.gnu_observations = None if name == 'candidate' else []
                    try:
                        if case in FILE_WITNESS_CASES or case == CATALOG_CLEAN_KEEP_GOING:
                            file_witness = {}
                            output = subject.observe(case, executable, file_witness=file_witness)
                            if case in BUILD_CASES:
                                require(file_witness.keys() == set(build_phases(case)),
                                        'developer build file witness is incomplete')
                            elif case == CATALOG_CLEAN_KEEP_GOING:
                                require(file_witness.keys() == {'before', 'rejected', 'continued', 'retried'},
                                        'catalog and clean transaction file witness is incomplete')
                            else:
                                require(file_witness.keys() == {'before', 'rejected', 'retried'},
                                        'developer retry file witness is incomplete')
                            file_witnesses[name] = file_witness
                        else:
                            output = subject.observe(case, executable)
                        runs.append((name, output))
                    except UnexpectedGnuProcess as error:
                        unexpected_gnu = {'case': case, 'engine': name, 'error': str(error),
                                          'observations': subject.gnu_observations}
                        errors.append(f'{name}: {error}')
                        break
                    except h.HarnessError as error:
                        errors.append(f'{name}: {error}')
                qualified = len(runs) == 3 and all(output == runs[0][1] for _, output in runs)
                if case in BUILD_CASES and len(runs) == 3 and not qualified:
                    errors.append('build transcripts, cached diagnostics, jobserver or executable hashes differ across drivers')
                row = {'id': case, 'pass': qualified, 'errors': errors}
                if case in subject.benchmark_reports:
                    row['benchmark_report_sha256'] = subject.benchmark_reports[case]
                if case in BUILD_CASES:
                    for index, phase in enumerate(build_phases(case)):
                        key = 'runs' if phase == 'unchanged' else phase + '_runs'
                        row[key] = run_records((name, phases[index][0]) for name, phases in runs)
                elif case == CATALOG_CLEAN_KEEP_GOING:
                    for index, key in enumerate(('rejected_runs', 'continued_runs', 'runs')):
                        row[key] = run_records((name, phases[index]) for name, phases in runs)
                elif (failure := FAILED_PHASE_REPORTS.get(case)) is not None:
                    row[failure] = run_records((name, blocked) for name, (blocked, _) in runs)
                    row['runs'] = run_records((name, retried) for name, (_, retried) in runs)
                else:
                    row['runs'] = run_records(runs)
                if file_witnesses:
                    row['file_witnesses'] = file_witnesses
                results.append(row)
                print('PASS' if qualified else 'FAIL', case, errors, flush=True)
    finally:
        os.umask(previous_umask)
    require(candidate_sha256 == h.sha256_file(candidate), 'candidate changed during developer flows')
    require(makefile_sha256 == h.sha256_file(ROOT / 'Makefile'), 'Makefile changed during developer flows')
    args.report.parent.mkdir(parents=True, exist_ok=True)
    passed = sum(row['pass'] for row in results)
    report = {'passed': passed, 'cases': len(results), 'oracle_profile': profile['profile_id'],
              'candidate_sha256': candidate_sha256, 'makefile_sha256': makefile_sha256, 'results': results}
    if unexpected_gnu is not None:
        report['unexpected_gnu'] = unexpected_gnu
    args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(f'Developer flow gate: {passed}/{len(results)}', flush=True)
    return int(unexpected_gnu is not None or passed != len(results))


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (h.HarnessError, oracle.OracleError, OSError) as error:
        raise SystemExit(f'developer flow gate: {error}') from error
