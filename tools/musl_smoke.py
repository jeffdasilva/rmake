#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Recreate and exercise the selected x86-64 dynamic musl profile on Ubuntu."""

from __future__ import annotations

import argparse
from dataclasses import replace
import functools
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import tempfile
import urllib.request

import conformance
import database_output
import debug_traversal
import developer_flows
import directory_reporting
import integration
import native_fenv
import native_modules
import native_restart_stdio
import native_spawn_stdio
import nls_diagnostics
import oracle
import process_restarts
import resource_fd_fifo
import resource_fd_parallel
import resource_fd_pipe
import resource_fd_spool
import resource_file_size
import restart_pipe
import rust
import signal_mask
import startup_usage
import stdout_file_size

TARGET = 'x86_64-unknown-linux-musl'
MAKE_HOST = 'x86_64-pc-linux-musl'
MUSL_VERSION = '1.2.4-2'
SNAPSHOT = 'https://snapshot.ubuntu.com/ubuntu/20250401T000000Z/pool/universe/m/musl'
# Noble signed archive metadata, both amd64 packages from the release pocket.
MUSL_PACKAGES = {
    'musl': (415772, '9f0883c20b4b746e05e947bafd99cb933f5494ffaaa6fcd360cbe1fbcf264883'),
    'musl-dev': (615590, '4b451ecb6a0f8469883058cf22a807f3bd9cc16d115cc08b7efc35fe8eb44db2'),
}
UCONTEXT_COMMIT = '49e671dd52ff6791295d8161ad3b6da7dc5f6f9d'
UCONTEXT_SHA256 = 'c84f57298ed4bce278c31ed8e5c0b3da6f9bd8bc45c9dfb08656fe797bdc2c47'
UNWIND_SHA256 = '9adff5e5a4add5249918c9c759a5905f98d966b78abc943ce01efdc1a33533c4'
LIVE_EXPORT_CASES = (
    'export-order-later-eval-enable-scoped',
    'export-order-later-eval-unreserved-global',
)
LANGUAGE_RESTART_CASES = (
    'implicit-secondary-include-restart',
    'cli-assignment-restart-effect',
)
RUNTIME_FLAG_CASES = (
    'runtime-flags-sync-mutex-blank-backslash-operand-quoting',
    'runtime-flags-sync-mutex-nonblank-operand-quoting',
    'runtime-flags-empty-ignore-publication',
)
LATE_PHONY_INCLUDE_CASES = (
    'include-late-phony-current-file',
    'include-late-phony-lost-file',
    'include-late-phony-stale-prerequisite',
)
PRELOAD_HOME_CASES = (
    'preload-source-home-eval',
    'preload-source-home-eval-include',
    'preload-source-home-eval-include-restart',
)
TRACE_DIAGNOSTIC_CASES = (
    'trace-raw-normal',
    'trace-raw-sync',
    'trace-existing-newer-duplicates-normal',
)
DEFAULT_LINK_CASES = (
    'startup-default-dangling-priority',
    'startup-default-linked-priority',
)
EVALUATION_SCOPE_CASES = (
    'secondary-conditional-implicit',
    'secondary-conditional-parallel-static-pattern',
    'secondary-conditional-physical-include',
    'command-replay-authored-parallel-recipe-global-lexical',
    'command-replay-authored-recipe-simple-reference-data',
    'command-replay-authored-recipe-target-literal-flags-shadow',
    'command-replay-authored-recipe-target-override-alias',
)
DIRECTORY_FRAMING_CASES = {
    'directory-explicit-w', 'directory-automatic-C', 'directory-sync-target-stderr-only',
}
NATIVE_SPAWN_STDIO_CASES = (
    'recipe-private', 'recipe-public-merged', 'shell-stderr-full', 'assignment-private-full',
)
NATIVE_RESTART_STDIO_CASES = ('private-stdin', 'public')
NATIVE_CAPPED_STDOUT_CASES = {
    'child-only-stdout',
    'synchronized-newline-write-stdout',
    'help-stdout-close-failure',
    'version-stdout-close-failure',
    'native-libc-stdout-ferror',
    'native-host-stdout-ferror',
}
NATIVE_FENV_CASES = {
    'native-fenv-query-default',
    'native-fenv-constructor-setup',
    'native-fenv-saved-eval',
    'native-fenv-nested-exceptions',
    'native-fenv-finalizer',
}
NATIVE_SIGNAL_MASK_CASES = {
    'eager-to-read-signal-mask',
    'native-live-block-and-child-reset',
    'self-exec-live-signal-mask',
    'clear-launch-native-mask-control',
}
RESOURCE_FD_PIPE_CASES = {
    'created-pipe-7',
    'recursive-pipe-7',
    'recursive-pipe-8',
    'borrowed-wire-fd8-self-exec',
}
GNU_MAKE_FIFO_CASE = 'gnu-make-4.4.1-parallel-fifo'
MUSL_ARCHIVE_UTF8_CASE = 'archive-member-byte-width'
NLS_DISABLED_WARNING_FIXTURE = 'musl-nls-undefined-variable'
NLS_DISABLED_WARNING_LOCALES = {
    'musl-nls-undefined-variable-c': 'C',
    'musl-nls-undefined-variable-french': 'fr_FR.UTF-8',
}
MUSL_ORDINARY_CASES = (
    'wildcard-mixed-posix-class',
    'wildcard-escaped-leading-dot',
    'wildcard-unclosed-compound-class',
    MUSL_ARCHIVE_UTF8_CASE,
    'archive-mixed-posix-class',
    *NLS_DISABLED_WARNING_LOCALES,
)
RAW_ORDINARY_CASES = (
    *LIVE_EXPORT_CASES, *MUSL_ORDINARY_CASES, *LANGUAGE_RESTART_CASES,
    *RUNTIME_FLAG_CASES, *LATE_PHONY_INCLUDE_CASES,
    *PRELOAD_HOME_CASES, *TRACE_DIAGNOSTIC_CASES, *DEFAULT_LINK_CASES,
    *EVALUATION_SCOPE_CASES,
)
ORDINARY_CASES = (
    'diagnostic-raw-target-override-and-user-warning',
    'include-serial-forced-named-dry-cleaner-clock-retimed-present',
    'shell-status-lexical-foreach-retains-status',
    'scope-export-private-parent-restores-global-child',
    'scope-pattern-inherited-export-policy-cached-after-child-launch',
    'scoped-private-conditional-direct-eval',
    'scoped-private-conditional-unexport-control',
    'export-order-effects-line',
    'export-order-set3-reversefalse-body-shell',
    *LIVE_EXPORT_CASES,
    'wildcard-class', 'wildcard-invalid-class',
    'wildcard-negated-class', 'wildcard-posix-alpha', 'wildcard-posix-space',
    'wildcard-quoted-hyphen-class',
    'wildcard-quoted-name-literal',
    'wildcard-simple-brackets-posix-empty', 'wildcard-simple-brackets-posix-set',
    'wildcard-simple-brackets-posix-unset',
    *MUSL_ORDINARY_CASES,
    *LANGUAGE_RESTART_CASES,
    *RUNTIME_FLAG_CASES,
    *LATE_PHONY_INCLUDE_CASES,
    *PRELOAD_HOME_CASES,
    *TRACE_DIAGNOSTIC_CASES,
    *DEFAULT_LINK_CASES,
    *EVALUATION_SCOPE_CASES,
)
NATIVE_CASES = {'native-setup-result-negative-one',
                'native-setup-result-negative-one-optional-explicit-and-repeat'}
# The pinned musl loader defers finalization after dlclose until process exit.
MUSL_FINALIZER_QUERY_PHASES = {
    'native-finalizer-shell-query-current': b'read-\n',
    'native-finalizer-shell-query-unload': b'read-\nremake\n',
    'native-finalizer-shell-query-restart': b'read-\nread-1\ngoal\n',
}
NATIVE_GUARDED_CASES = (
    'native-raw-byte-result',
    'native-fatal-scope-success',
    'native-fatal-scope-recipe-foreach',
    'native-remade-include-reruns-setup',
    'native-remade-module-reloads-callbacks',
    'native-registration-internal-dot-read',
    'native-registration-body-highbyte-read',
    'native-source-include-null-19',
    'native-source-include-empty-19',
    'native-allocation-free',
    'native-null-return',
    'native-nul-result',
    'native-expand-reentrant-native',
    'native-target-read-direct-active',
    'native-target-read-direct-retained',
    'native-target-read-environment-retained',
    'native-target-read-environment-builtin-control',
    'native-recipe-shell-eval-include',
    'native-recipe-shellflags-expand',
    'native-recipe-shellflags-lexical-shadow',
    *MUSL_FINALIZER_QUERY_PHASES,
)
# The pinned musl loader keeps images mapped after dlclose. A reload can
# repeat setup, while constructors and finalizers run once per mapped image.
MUSL_PRUNED_RELOAD_SEEN = dict.fromkeys(
    ('native-pruned-remake-reload-phony', 'native-pruned-remake-reload-double-colon'),
    b'anchor\na:open\na:setup\nreader\nmodule-remake\ngoal\na:close\n',
) | {
    'native-pruned-remake-reload-admitted-control': (
        b'anchor\na:open\na:setup\nreader\nmodule-remake\na:setup\ngoal\na:close\n'),
    'native-pruned-remake-reload-mixed': (
        b'anchor\nb:open\nb:setup\na:open\na:setup\nreader\n'
        b'module-remake:a\nmodule-remake:b\nb:setup\ngoal\na:close\nb:close\n'),
}
PARSER_DIAGNOSTIC_CASES = (
    'nls-mixed-pattern-c-eval-normal',
    'nls-mixed-pattern-c-file-static',
    'nls-deprecated-mixed-rule-c-eval-one',
    'nls-deprecated-mixed-rule-c-file-two',
    'nls-missing-inline-rule-c-eval-missing',
    'nls-missing-inline-rule-c-file-only-semicolon',
)
STARTUP_USAGE_CASES = (
    'unknown-raw-long',
    'empty-directory-then-assignment',
    'literal-option-looking-goal',
)
RESTART_CASES = {'process-restart-tempdir', 'process-restart-replaced-image'}
SCOPE = ('x86-64 Linux using a private musl 1.2.4 dynamic loader, Guile and NLS disabled, '
         'C locale by default and the Ubuntu host /bin/sh')


def fetch(path: Path, url: str, sha256: str, size_limit: int) -> None:
    opener = urllib.request.build_opener(oracle.HTTPSRedirectsOnly())

    def attempt():
        with opener.open(url, timeout=30) as response:
            return response.read(size_limit + 1)

    try:
        data = oracle.retry_download(attempt)
    except oracle.DOWNLOAD_ERRORS as error:
        raise oracle.OracleError(f'pinned download failed for {path.name} ({url}): {error}') from error
    if len(data) > size_limit or hashlib.sha256(data).hexdigest() != sha256:
        raise oracle.OracleError(f'pinned download size/digest mismatch: {url}')
    path.write_bytes(data)


def executable(path: Path, text: str) -> Path:
    path.write_text(text, encoding='utf-8')
    path.chmod(0o700)
    return path


def build_sysroot(root, env):
    sysroot = root / 'sysroot'
    sources = {}
    for package, (size, digest) in MUSL_PACKAGES.items():
        name = f'{package}_{MUSL_VERSION}_amd64.deb'
        url = f'{SNAPSHOT}/{name}'
        fetch(root / name, url, digest, size)
        subprocess.run(['/usr/bin/dpkg-deb', '-x', root / name, sysroot], env=env, check=True)
        sources[package] = {'url': url, 'sha256': digest}
    loader = sysroot / 'lib/x86_64-linux-musl/libc.so'
    spec = (sysroot / 'usr/lib/x86_64-linux-musl/musl-gcc.specs').read_text()
    spec = (spec.replace('/usr/include/x86_64-linux-musl', str(sysroot / 'usr/include/x86_64-linux-musl'))
            .replace('/usr/lib/x86_64-linux-musl', str(sysroot / 'usr/lib/x86_64-linux-musl'))
            .replace('/lib/ld-musl-x86_64.so.1', str(loader)))
    specs = root / 'musl-gcc.specs'
    specs.write_text(spec, encoding='utf-8')
    compiler = executable(root / 'cc',
                          f'#!/bin/sh\nexec /usr/bin/gcc -specs {shlex.quote(str(specs))} '
                          f'-L{shlex.quote(str(loader.parent))} "$@"\n')
    return loader, compiler, sources


def build_ucontext(root, compiler, loader, env):
    name = f'libucontext-{UCONTEXT_COMMIT}'
    url = f'https://codeload.github.com/kaniini/libucontext/tar.gz/{UCONTEXT_COMMIT}'
    archive = root / f'{name}.tar.gz'
    fetch(archive, url, UCONTEXT_SHA256, 1024 * 1024)
    library_dir = oracle.safe_extract(archive, root / 'ucontext-source', name)
    subprocess.run(['/usr/bin/make', '-j2', 'ARCH=x86_64', 'BUILD_POSIX=yes', 'EXPORT_UNPREFIXED=yes',
                    f'CC={compiler}', 'CFLAGS=-O2 -g0 -Wall', f'LDFLAGS=-Wl,-rpath,{loader.parent}'],
                   cwd=library_dir, env=env, check=True)
    (library_dir / 'libucontext_posix.so.1').symlink_to('libucontext_posix.so')
    return library_dir, {'url': url, 'sha256': UCONTEXT_SHA256, 'commit': UCONTEXT_COMMIT}


def build_reference(root, config, compiler, loader, env, *, build_record=None):
    archive = oracle.download_archive(config, root / 'downloads')
    source = oracle.safe_extract(archive, root / 'gnu-source', config['archive']['root'])
    build = root / 'gnu-build'
    prefix = root / 'oracle'
    build.mkdir()
    build_env = {**env, 'CC': str(compiler), 'CFLAGS': config['cflags'],
                 'LDFLAGS': f'-Wl,-rpath,{loader.parent}'}
    configure = [str(source / 'configure'), *config['configure_args'], f'--prefix={prefix}']
    if build_record is not None:
        build_record.update(configure_program=configure[0], configure_args=configure[1:],
                            prefix=str(prefix), cflags=build_env['CFLAGS'],
                            compiler_wrapper={'path': build_env['CC'], 'sha256': oracle.sha256_file(compiler)})
    subprocess.run(configure, cwd=build, env=build_env, check=True)
    config_header = (build / 'src/config.h').read_text()
    if '#define USE_POSIX_SPAWN 1\n' not in config_header or '/* #undef ENABLE_NLS */' not in config_header:
        raise oracle.OracleError('unexpected GNU POSIX spawn or NLS configuration')
    subprocess.run(['/usr/bin/make', '-j2'], cwd=build, env=build_env, check=True)
    (prefix / 'bin').mkdir(parents=True)
    (prefix / 'include').mkdir()
    reference = prefix / 'bin/make'
    shutil.copy2(build / 'make', reference)
    shutil.copy2(source / 'src/gnumake.h', prefix / 'include/gnumake.h')
    return reference


def build_candidate(root, compiler, loader, ucontext, reference, env):
    rust_root = rust.local_tool_root(rust.X86_64_HOST)
    rust_bin = rust_root / 'cargo/bin'
    cargo_env = {**env, 'CARGO_HOME': str(rust_root / 'cargo'), 'RUSTUP_HOME': str(rust_root / 'rustup'),
                 'RUSTUP_TOOLCHAIN': rust.TOOLCHAIN, 'PATH': f'{rust_bin}:{env["PATH"]}'}
    subprocess.run([rust_bin / 'rustup', 'target', 'add', '--toolchain', rust.TOOLCHAIN, TARGET],
                   env=cargo_env, check=True)
    sysroot = Path(oracle.checked_run([str(rust_bin / 'rustc'), '--print', 'sysroot'],
                                     cwd=oracle.ROOT, env=cargo_env).strip())
    unwind = sysroot / f'lib/rustlib/{TARGET}/lib/self-contained/libunwind.a'
    oracle.verify_archive(unwind, UNWIND_SHA256)
    linker = executable(root / 'rust-linker',
                        f'#!/bin/sh\nexec {shlex.quote(str(compiler))} -L{shlex.quote(str(root))} "$@"\n')
    # Rust supplies a musl-built static unwinder. Use this linker input in place
    # of the host GCC's glibc-dependent libgcc_s when Rust links dynamically.
    (root / 'libunwind.a').symlink_to(unwind)
    (root / 'libgcc_s.so').write_text(f"INPUT({root / 'libunwind.a'})\n", encoding='utf-8')
    flags = ['-C', 'target-feature=-crt-static', '-C', f'link-arg=-Wl,-rpath,{loader.parent}',
             '-C', f'link-arg=-Wl,-rpath,{ucontext}']
    build_env = {**cargo_env, 'CARGO_TARGET_DIR': str(root / 'target'), 'CARGO_INCREMENTAL': '0',
                 'CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER': str(linker),
                 'CC_x86_64_unknown_linux_musl': str(compiler), 'RMAKE_UCONTEXT_LIBDIR': str(ucontext),
                 'RMAKE_INCLUDEDIR': str(reference.parent.parent / 'include'),
                 'CARGO_ENCODED_RUSTFLAGS': '\x1f'.join(flags)}
    subprocess.run([rust_bin / 'cargo', 'build', '--locked', '-j2', '--release', '--target', TARGET, '-p', 'rmake'],
                   cwd=oracle.ROOT, env=build_env, check=True)
    return root / f'target/{TARGET}/release/rmake'


def observe_runtime(binary, *, loader, libraries):
    env = oracle.clean_environment()
    elf = oracle.checked_run(['/usr/bin/readelf', '-l', '-d', str(binary)], cwd=loader.parent, env=env)
    if f'[Requesting program interpreter: {loader}]' not in elf:
        raise oracle.OracleError(f'unexpected ELF interpreter for {binary}')
    listing = oracle.checked_run([str(loader), '--list', str(binary)], cwd=loader.parent, env=env)
    paths = {Path(name) for name in re.findall(r'(?:^\s*|=>\s+)(/\S+)\s+\(', listing, re.M)}
    if paths != {loader, *libraries} or 'not found' in listing:
        raise oracle.OracleError(f'unexpected musl runtime dependencies: {listing.strip()}')
    shell = Path('/bin/sh')
    return {
        'system': platform.system(), 'architecture': platform.machine(), 'kernel': platform.release(),
        'os_release_sha256': oracle.sha256_file(Path('/etc/os-release')),
        'libc': ['musl', MUSL_VERSION],
        'interpreter': str(loader), 'needed': re.findall(r'\(NEEDED\).*?\[([^\]]+)\]', elf),
        'libraries': {str(path): oracle.sha256_file(path) for path in sorted(paths)},
        'shell': {'path': str(shell), 'resolved_path': str(shell.resolve()), 'sha256': oracle.sha256_file(shell)},
        'observation_environment': env,
    }


def utf8_wildcard_case(root, reference, candidate):
    case = conformance.load_case(oracle.ROOT / 'tests/musl/wildcard-utf8-byte-width')
    case = replace(case, environment={**case.environment, 'LC_ALL': 'C.UTF-8'})
    root.mkdir()
    first, second = (conformance.execute(case, root, reference) for _ in range(2))
    mismatches = (
        conformance.expectation_errors(case, first, root=root)
        + conformance.expectation_errors(case, second, root=root)
        + conformance.differences(first, second)
    )
    gnu2_qualified = not mismatches
    observations = {'gnu-1': first, 'gnu-2': second}
    if gnu2_qualified:
        trial = conformance.execute(case, root, candidate)
        observations['candidate'] = trial
        mismatches.extend(conformance.differences(first, trial))
    print('FAIL' if mismatches else 'PASS', case.id, ', '.join(mismatches), flush=True)
    return {
        'id': case.id, 'environment': case.environment, 'expected': case.expected,
        'gnu2_qualified': gnu2_qualified, 'passed': not mismatches, 'mismatches': mismatches,
        'observations': {
            name: {**conformance.observation_json(value), 'stdout_hex': value.stdout.hex(),
                   'stderr_hex': value.stderr.hex()}
            for name, value in observations.items()
        },
    }


def parser_diagnostic_cases(root, reference, candidate, compiler):
    _, rows = nls_diagnostics.cases(PARSER_DIAGNOSTIC_CASES)
    if any(row['modules'] or row['environment'].get('LC_ALL') != 'C'
           or row['environment'].get('LANG') != 'C' for row in rows):
        raise oracle.OracleError('musl parser diagnostics require C locale models without modules')
    models = [nls_diagnostics.prepare(row, {}) for row in rows]
    root.mkdir()
    report = native_modules.run_campaign(models, reference, candidate, str(compiler), root)
    report['classification'] = 'Selected C locale parser diagnostics with exact GNU comparisons'
    return report


def startup_usage_models():
    models = {model.id: model for model in startup_usage.models()}
    unknown_short = b'{argv}: invalid option -- z\n'
    return [
        *(models[name] for name in STARTUP_USAGE_CASES),
        replace(models['missing-short'], errors=b'{argv}: option requires an argument -- f\n'),
        replace(models['missing-abbreviated-long'], errors=b"{argv}: option '--include-d' requires an argument\n"),
        replace(models['missing-abbreviated-long'], id='missing-abbreviated-long-after-assignment',
                args=(startup_usage.CLI, b'--makef'), errors=b"{argv}: option '--makef' requires an argument\n",
                seen=b'cli-effect\n'),
        replace(models['unknown-short'], errors=unknown_short),
        replace(models['invalid-then-assignment'], errors=unknown_short),
        replace(models['failed-gnu-source-stops-following-sources'], errors=b': invalid option -- z\n'),
        replace(models['unknown-short'], id='unknown-short-posixly-correct',
                errors=b'{argv}: illegal option -- z\n', posixly_correct=b''),
        replace(models['ambiguous-long'], errors=b"{argv}: option '--w' is ambiguous\n"),
        replace(models['ambiguous-long'], id='ambiguous-long-attached-value', args=(b'--w=value',),
                errors=b"{argv}: option '--w=value' is ambiguous\n"),
    ]


def startup_usage_cases(root, reference, candidate):
    selected = startup_usage_models()
    if any(model.french for model in selected):
        raise oracle.OracleError('musl startup usage requires the selected C locale models')
    root.mkdir()
    rows = startup_usage.run_models(selected, reference, candidate, root, None, MAKE_HOST.encode('ascii'),
                                    stop_on_unexpected_gnu=True)
    return {'passed': all(row['pass'] for row in rows), 'results': rows}


def startup_database_cases(root, reference, candidate, compiler, loader, profile, *, include_short_fraction=False):
    wrapper = profile['build']['compiler_wrapper']
    if wrapper != {'path': str(compiler), 'sha256': oracle.sha256_file(compiler)}:
        raise oracle.OracleError('startup database compiler wrapper differs from the verified GNU build')
    runtime = profile['observed']['runtime']
    if runtime['interpreter'] != str(loader):
        raise oracle.OracleError('startup database loader differs from the verified GNU runtime')
    case_ids = database_output.STARTUP_DATABASE_CASES if include_short_fraction else database_output.STARTUP_VERSION_CASES
    selected = [model for model in database_output.models('phases') if model.id in case_ids]
    expected = database_output.expected_preparation(profile, root, compiler=compiler)
    witness = expected.witness
    if witness.compilation['compiler_sha256'] != wrapper['sha256']:
        raise oracle.OracleError('startup database compiler wrapper changed during witness compilation')
    witness_runtime = observe_runtime(witness.binary, loader=loader, libraries=())
    if witness_runtime != runtime:
        raise oracle.OracleError('startup database witness does not share the verified GNU runtime')
    report = database_output.run_campaign(selected, reference, candidate, root,
                                          expected=expected, musl_startup_profile=profile)
    report['witness_runtime'] = witness_runtime
    report['source_hashes'] = {
        **database_output.expected_source_hashes(),
        'driver': oracle.sha256_file(Path(database_output.__file__)),
        'phases': oracle.sha256_file(database_output.SOURCES / 'phases.json'),
    }
    return report


def directory_framing_cases(root, reference, candidate):
    selected = [model for model in directory_reporting.models() if model.id in DIRECTORY_FRAMING_CASES]
    if {model.id for model in selected} != DIRECTORY_FRAMING_CASES or any(model.modules for model in selected):
        raise oracle.OracleError('a selected ordinary directory framing case is unavailable')
    root.mkdir()
    report = directory_reporting.run_campaign(selected, reference, candidate, None, root, stop_on_unexpected_gnu=True)
    report['source_hashes'] = {
        'driver': oracle.sha256_file(Path(directory_reporting.__file__)),
        'models': oracle.sha256_file(directory_reporting.SOURCES / 'models.toml'),
    }
    return report


def native_smoke_models():
    selected = {*NATIVE_CASES, *MUSL_PRUNED_RELOAD_SEEN, *NATIVE_GUARDED_CASES}
    models = {model.id: model for model in native_modules.models() if model.id in selected}
    if models.keys() != selected:
        raise oracle.OracleError('a selected musl smoke model is unavailable')
    ordinary = [model for model in models.values() if model.id in NATIVE_CASES]
    pruned = [replace(models[name], seen=seen) for name, seen in MUSL_PRUNED_RELOAD_SEEN.items()]
    capture = (b'stdout-before=[closed]\nspawned\nresult=[captured|13|override]\n'
               b'stdout-after=[closed]\n')
    for name, phases in MUSL_FINALIZER_QUERY_PHASES.items():
        model = models[name]
        models[name] = replace(model, expected={**model.expected, 'stderr_hex': ''},
                               seen=b'anchor\n' + phases + capture)
    guarded = [models[name] for name in NATIVE_GUARDED_CASES]
    return [*ordinary, *pruned, *guarded]


def cases(root, reference, candidate, compiler):
    ordinary = []
    workspace = root / 'ordinary'
    workspace.mkdir()
    for name in ORDINARY_CASES:
        directory = 'musl' if name in MUSL_ORDINARY_CASES else 'cases'
        warning_locale = NLS_DISABLED_WARNING_LOCALES.get(name)
        fixture = NLS_DISABLED_WARNING_FIXTURE if warning_locale is not None else name
        case = conformance.load_case(oracle.ROOT / 'tests' / directory / fixture)
        if name == MUSL_ARCHIVE_UTF8_CASE:
            case = replace(case, environment={**case.environment, 'LC_ALL': 'C.UTF-8'})
        elif warning_locale is not None:
            case = replace(case, id=name, environment={**case.environment, 'LC_ALL': warning_locale})
        row = integration.compare_ordinary_case(
            case, workspace, reference, candidate, retain_observations=name in RAW_ORDINARY_CASES)
        if warning_locale is not None:
            row['environment'] = case.environment
        ordinary.append(row)
        mismatches = row['mismatches']
        print('FAIL' if mismatches else 'PASS', name, ', '.join(mismatches), flush=True)
        if 'unexpected_gnu' in row:
            return {'passed': False, 'ordinary': ordinary,
                    'unexpected_gnu': {'case': name, **row['unexpected_gnu']}}

    usage = startup_usage_cases(root / 'startup-usage', reference, candidate)
    last_usage = usage['results'][-1]
    if 'unexpected_gnu' in last_usage:
        return {'passed': False, 'ordinary': ordinary, 'startup_usage': usage,
                'unexpected_gnu': {'case': last_usage['id'], **last_usage['unexpected_gnu']}}

    discovery_root = root / 'default-makefile-discovery'
    discovery_root.mkdir()
    discovery_rows = debug_traversal.run_models(
        debug_traversal.default_makefile_models(), reference, candidate, discovery_root, None,
        stop_on_unexpected_gnu=True)
    discovery = {'passed': all(row['pass'] for row in discovery_rows), 'results': discovery_rows}
    last_discovery = discovery_rows[-1]
    if 'unexpected_gnu' in last_discovery:
        return {'passed': False, 'ordinary': ordinary, 'startup_usage': usage,
                'default_makefile_discovery': discovery,
                'unexpected_gnu': {'case': last_discovery['id'], **last_discovery['unexpected_gnu']}}

    framing = directory_framing_cases(root / 'directory-framing', reference, candidate)
    last_framing = framing['records'][-1]
    if 'unexpected_gnu' in last_framing:
        return {'passed': False, 'ordinary': ordinary, 'startup_usage': usage,
                'default_makefile_discovery': discovery, 'directory_framing': framing,
                'unexpected_gnu': {'case': last_framing['id'], 'run': last_framing['unexpected_gnu']}}

    utf8_wildcard = utf8_wildcard_case(root / 'utf8-wildcard', reference, candidate)
    parser_diagnostics = parser_diagnostic_cases(root / 'parser-diagnostics', reference, candidate, compiler)

    native = native_smoke_models()
    restarts = [model for model in process_restarts.models() if model['id'] in RESTART_CASES]
    if {model['id'] for model in restarts} != RESTART_CASES:
        raise oracle.OracleError('a selected musl smoke model is unavailable')
    native_root = root / 'native'
    native_root.mkdir()
    native_report = native_modules.run_campaign(
        native, reference, candidate, str(compiler), native_root,
        guarded_gnu_model_ids=NATIVE_GUARDED_CASES,
    )
    fenv_models = [model for model in native_fenv.models() if model.id in NATIVE_FENV_CASES]
    if {model.id for model in fenv_models} != NATIVE_FENV_CASES:
        raise oracle.OracleError('a selected musl floating-point model is unavailable')
    fenv_root = root / 'native-fenv'
    fenv_root.mkdir()
    fenv_report = native_fenv.run_campaign(fenv_models, reference, candidate, str(compiler), fenv_root)
    mask_models = signal_mask.select_models(NATIVE_SIGNAL_MASK_CASES)
    mask_report = signal_mask.run_campaign(mask_models, [reference, reference, candidate], str(compiler))
    restart_root = root / 'restart'
    restart_root.mkdir()
    restart_report = process_restarts.run(restarts, reference, candidate, None, restart_root)
    pipe = restart_pipe.read_model(restart_pipe.MODEL)
    if pipe.id != 'restart-inherited-pipe-success':
        raise oracle.OracleError(f'unexpected inherited pipe smoke model: {pipe.id}')
    host_path = os.environ.get('PATH')
    try:
        # The pipe fixture resolves cc before launching its clean observations.
        os.environ['PATH'] = f'{root}:/usr/bin:/bin'
        pipe_report = restart_pipe.run(pipe, [reference, reference, candidate])
    finally:
        if host_path is None:
            os.environ.pop('PATH', None)
        else:
            os.environ['PATH'] = host_path
    passed = (all(not case['mismatches'] for case in ordinary) and utf8_wildcard['passed']
              and usage['passed'] and discovery['passed'] and framing['passed']
              and parser_diagnostics['passed'] and native_report['passed']
              and fenv_report['passed'] and mask_report['passed'] and restart_report['passed']
              and pipe_report['passed'])
    spool_report = resource_fd_spool.run_campaign(resource_fd_spool.select_models(musl=True),
                                                 [reference, reference, candidate], str(compiler),
                                                 stop_on_unexpected_gnu=True)
    report = {'passed': passed and spool_report['passed'], 'ordinary': ordinary, 'utf8_wildcard': utf8_wildcard,
              'startup_usage': usage, 'default_makefile_discovery': discovery, 'directory_framing': framing,
              'parser_diagnostics': parser_diagnostics,
              'native': native_report, 'native_fenv': fenv_report, 'native_signal_mask': mask_report,
              'process_restarts': restart_report, 'restart_pipe': pipe_report, 'resource_fd_spool': spool_report}
    if 'unexpected_gnu' in spool_report:
        report['unexpected_gnu'] = spool_report['unexpected_gnu']
        return report
    pipe_pressure_report = resource_fd_pipe.run_campaign(resource_fd_pipe.select_models(RESOURCE_FD_PIPE_CASES),
                                                        [reference, reference, candidate], str(compiler),
                                                        stop_on_unexpected_gnu=True)
    report['resource_fd_pipe'] = pipe_pressure_report
    report['passed'] = report['passed'] and pipe_pressure_report['passed']
    if 'unexpected_gnu' in pipe_pressure_report:
        report['unexpected_gnu'] = pipe_pressure_report['unexpected_gnu']
        return report
    fifo_pressure_report = resource_fd_fifo.run_campaign(
        resource_fd_fifo.select_models(musl=True), [reference, reference, candidate], str(compiler),
        additional_sources=(resource_fd_fifo.MUSL_OVERRIDES,), stop_on_unexpected_gnu=True)
    report['resource_fd_fifo'] = fifo_pressure_report
    report['passed'] = report['passed'] and fifo_pressure_report['passed']
    if 'unexpected_gnu' in fifo_pressure_report:
        report['unexpected_gnu'] = fifo_pressure_report['unexpected_gnu']
        return report
    overlap_report = resource_fd_parallel.run_campaign(
        resource_fd_parallel.select_models(), [reference, reference, candidate], str(compiler),
        stop_on_unexpected_gnu=True)
    report['resource_fd_parallel'] = overlap_report
    report['passed'] = report['passed'] and overlap_report['passed']
    if 'unexpected_gnu' in overlap_report:
        report['unexpected_gnu'] = overlap_report['unexpected_gnu']
    return report


def native_stdio_cases(reference, candidate, compiler, profile, candidate_digest, reference_runtime):
    wrapper = {'path': str(compiler), 'sha256': oracle.sha256_file(compiler)}
    if wrapper != profile['build']['compiler_wrapper']:
        raise oracle.OracleError('native stdio compiler differs from the verified musl reference compiler')
    pair = {'gnu-first': profile['binary']['sha256'], 'gnu-second': profile['binary']['sha256'],
            'candidate': candidate_digest}
    if oracle.sha256_file(reference) != pair['gnu-first'] or oracle.sha256_file(candidate) != candidate_digest:
        raise oracle.OracleError('native stdio executables differ from the verified musl pair')

    def bound_to_profile(campaign):
        return (campaign['oracle_profile'] == profile['profile_id']
                and {name: binary['sha256'] for name, binary in campaign['binaries'].items()} == pair)

    spawn = native_spawn_stdio.run_campaign(
        reference, candidate, str(compiler), profile, case_ids=NATIVE_SPAWN_STDIO_CASES,
        stop_on_unexpected_gnu=True, observe_musl_child=reference_runtime)
    results = {'compiler_wrapper': wrapper, 'binary_sha256': pair, 'spawn': spawn}
    campaigns = [spawn]
    if spawn['passed'] and bound_to_profile(spawn):
        restart_cases = (
            *NATIVE_RESTART_STDIO_CASES,
            'two-restarts-load-read-named', 'two-restarts-load-read-stdin',
            'two-restarts-load-cli-named', 'two-restarts-load-cli-stdin',
        )
        restart = native_restart_stdio.run_campaign(
            reference, candidate, str(compiler), profile, case_ids=restart_cases,
            stop_on_unexpected_gnu=True, finalize_unloaded_module=False)
        results['restart'] = restart
        campaigns.append(restart)
    if campaigns[-1]['passed'] and bound_to_profile(campaigns[-1]):
        capped_stdout = stdout_file_size.run_campaign(
            stdout_file_size.select_models(NATIVE_CAPPED_STDOUT_CASES),
            [reference, reference, candidate], str(compiler), profile, stop_on_unexpected_gnu=True)
        results['capped_stdout'] = capped_stdout
        campaigns.append(capped_stdout)
    for campaign in campaigns:
        if 'unexpected_gnu' in campaign:
            results['unexpected_gnu'] = campaign['unexpected_gnu']
    results['identity_verified'] = (
        oracle.sha256_file(reference) == pair['gnu-first'] and oracle.sha256_file(candidate) == candidate_digest
        and oracle.sha256_file(compiler) == wrapper['sha256'] and all(map(bound_to_profile, campaigns))
    )
    results['passed'] = results['identity_verified'] and all(campaign['passed'] for campaign in campaigns)
    return results


def project_case(case, root, reference, candidate, report, verify_reference, *,
                 stop_on_unexpected_gnu=False, zlib_consumer=False):
    cache = root / 'integration-cache'
    if case == GNU_MAKE_FIFO_CASE:
        # The integration driver verifies the same pinned archive under its project cache name.
        cache.mkdir(exist_ok=True)
        try:
            os.link(root / 'downloads/make-4.4.1.tar.gz', cache / 'gnu-make-4.4.1.tar.gz')
        except FileExistsError:
            pass
    arguments = ['--case', case, '--oracle', str(reference), '--candidate', str(candidate),
                 '--cache', str(cache), '--report', str(report)]
    if stop_on_unexpected_gnu:
        arguments.append('--stop-on-unexpected-gnu')
    if zlib_consumer:
        arguments.append('--zlib-consumer')
    return integration.main(arguments, verify_reference=verify_reference) == 0


def run(root, report, revision, *, xxhash_report=None, lua_report=None, lua_fifo_report=None,
        zlib_staged_shared_report=None, zlib_consumer_report=None,
        gzip_fifo_report=None, zstd_pipe_report=None, bzip2_report=None, sed_report=None,
        developer_flows_report=None, busybox_report=None, gnu_make_fifo_report=None,
        gnu_patch_fifo_report=None, startup_database_short_fraction=False, native_stdio=False,
        lua_mixed_report=None):
    env = oracle.clean_environment()
    loader, compiler, sources = build_sysroot(root, env)
    ucontext, sources['libucontext'] = build_ucontext(root, compiler, loader, env)
    config = oracle.load_config()
    config['profile_scope'] = SCOPE
    reference_build = {}
    reference = build_reference(root, config, compiler, loader, env, build_record=reference_build)
    # The pinned reference was built without application message catalogs.
    catalog_directory = tempfile.mkdtemp(prefix='candidate-localedir-', dir=root)
    candidate = build_candidate(root, compiler, loader, ucontext, reference,
                                {**env, 'RMAKE_LOCALEDIR': catalog_directory})
    reference_runtime = functools.partial(observe_runtime, loader=loader, libraries=())
    libraries = tuple(ucontext / name for name in ('libucontext_posix.so.1', 'libucontext.so.1'))
    observed = observe_runtime(candidate, loader=loader, libraries=libraries)
    build = {**reference_build, 'sources': sources, 'rust_version': rust.TOOLCHAIN, 'rust_unwind_sha256': UNWIND_SHA256,
             'compiler': oracle.checked_run(['/usr/bin/gcc', '--version'], cwd=root, env=env).splitlines()[0],
             'linker': oracle.checked_run(['/usr/bin/ld', '--version'], cwd=root, env=env).splitlines()[0]}
    profile = oracle.create_profile(reference, config, build, runtime_observer=reference_runtime)
    profile_path = root / 'oracle/profile.json'
    profile_path.write_text(json.dumps(profile, indent=2) + '\n', encoding='utf-8')
    verify_reference = functools.partial(oracle.verify, profile_path=profile_path, config=config,
                                         runtime_observer=reference_runtime)
    verify_reference(reference)
    for name, variables in (('reference', profile['observed']['variables']),
                            ('candidate', oracle.probe_variables(candidate))):
        if variables['MAKE_HOST'] != MAKE_HOST or variables['.INCLUDE_DIRS'] != profile['observed']['variables']['.INCLUDE_DIRS']:
            raise oracle.OracleError(f'unexpected {name} host metadata or include directory')
    digest = oracle.sha256_file(candidate)
    observations = cases(root, reference, candidate, compiler)
    if 'unexpected_gnu' not in observations:
        database = startup_database_cases(root / 'startup-database', reference, candidate, compiler, loader, profile,
                                          include_short_fraction=startup_database_short_fraction)
        observations['startup_database'] = database
        observations['passed'] = observations['passed'] and database['passed']
        last_database = database['records'][-1]
        if 'unexpected_gnu' in last_database:
            observations['unexpected_gnu'] = {'case': last_database['id'], 'run': last_database['unexpected_gnu']}
    if native_stdio and 'unexpected_gnu' not in observations:
        stdio = native_stdio_cases(reference, candidate, compiler, profile, digest, reference_runtime)
        observations['native_stdio'] = stdio
        observations['passed'] = observations['passed'] and stdio['passed']
        if 'unexpected_gnu' in stdio:
            observations['unexpected_gnu'] = stdio['unexpected_gnu']
        if stdio['passed']:
            file_size = resource_file_size.run_campaign(
                resource_file_size.select_models(musl=True), [reference, reference, candidate], profile,
                additional_sources=(resource_file_size.MUSL_OVERRIDES,), stop_on_unexpected_gnu=True)
            observations['resource_file_size'] = file_size
            observations['passed'] = observations['passed'] and file_size['passed']
            if 'unexpected_gnu' in file_size:
                observations['unexpected_gnu'] = file_size['unexpected_gnu']
    for name, case, destination, guarded in (
        ('xxhash', 'xxhash-0.8.3', xxhash_report, False),
        ('lua', 'lua-5.4.9', lua_report, False),
        ('lua_fifo', 'lua-5.4.9-parallel-fifo', lua_fifo_report, True),
        ('zlib_staged_shared', integration.ZLIB_SHARED, zlib_staged_shared_report, True),
        ('zlib_consumer', integration.ZLIB_SHARED, zlib_consumer_report, True),
        ('gzip_fifo', 'gzip-1.14-parallel-fifo', gzip_fifo_report, True),
        ('zstd_pipe', 'zstd-1.5.7-pipe-fallback', zstd_pipe_report, True),
        ('bzip2', 'bzip2-1.0.8', bzip2_report, True),
        ('sed', 'sed-4.10', sed_report, True),
        ('busybox', 'busybox-1.37.0-executable', busybox_report, True),
        ('gnu_make_fifo', GNU_MAKE_FIFO_CASE, gnu_make_fifo_report, True),
        ('gnu_patch_fifo', 'patch-2.8-parallel-fifo', gnu_patch_fifo_report, True),
    ):
        if 'unexpected_gnu' in observations:
            break
        if destination is None:
            continue
        project = {'report': str(destination), 'passed': False}
        try:
            project['passed'] = project_case(case, root, reference, candidate, destination, verify_reference,
                                             stop_on_unexpected_gnu=guarded, zlib_consumer=name == 'zlib_consumer')
        except (OSError, conformance.HarnessError) as error:
            project['error'] = str(error)
            print('FAIL', case, error, flush=True)
        observations[name] = project
        observations['passed'] = observations['passed'] and project['passed']
        # A guarded project may have stopped on an unexpected GNU result.
        if guarded and not project['passed']:
            break
    else:
        optional_passed = True
        if lua_mixed_report is not None:
            mixed = {'report': str(lua_mixed_report), 'passed': False}
            arguments = ('--mixed-lua', '--oracle', str(reference), '--candidate', str(candidate),
                         '--cache', str(root / 'integration-cache'), '--report', str(lua_mixed_report))
            try:
                mixed['passed'] = integration.main(arguments, verify_reference=verify_reference) == 0
            except (OSError, conformance.HarnessError, oracle.OracleError) as error:
                mixed['error'] = str(error)
                print('FAIL mixed Lua', error, flush=True)
            optional_passed = mixed['passed']
            observations['lua_mixed'] = mixed
            observations['passed'] = observations['passed'] and optional_passed
        if optional_passed and developer_flows_report is not None:
            flow = {'report': str(developer_flows_report), 'passed': False}
            arguments = ('--oracle', str(reference), '--candidate', str(candidate),
                         '--report', str(developer_flows_report),
                         '--case', developer_flows.CATALOG_DESTINATION_RETRY,
                         '--case', developer_flows.CLEAN_RETRY)
            try:
                flow['passed'] = developer_flows.main(
                    arguments, profile_path=profile_path, verify_reference=verify_reference) == 0
            except (OSError, conformance.HarnessError, oracle.OracleError) as error:
                flow['error'] = str(error)
                print('FAIL developer flows', error, flush=True)
            optional_passed = flow['passed']
            observations['developer_flows'] = flow
            observations['passed'] = observations['passed'] and optional_passed
        if optional_passed:
            verify_reference(reference)
            if oracle.sha256_file(candidate) != digest or observe_runtime(candidate, loader=loader, libraries=libraries) != observed:
                raise oracle.OracleError('musl candidate or runtime changed during observation')
    report.parent.mkdir(parents=True, exist_ok=True)
    result = {'reference': profile,
              'candidate': {'revision': revision, 'sha256': digest, 'runtime': observed,
                            'catalog_directory': catalog_directory},
              'cases': observations}
    report.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    return observations['passed']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, required=True)
    host_tools = 'using the host compiler and recipe shell'
    report_options = {
        '--xxhash-report': f'also compare pinned xxHash {host_tools}',
        '--lua-report': f'also compare pinned Lua pipe {host_tools}',
        '--lua-fifo-report': f'also compare pinned parallel Lua FIFO {host_tools}',
        '--zlib-staged-shared-report': f'also compare pinned staged shared zlib {host_tools}',
        '--zlib-consumer-report': f'also compare a client built against installed zlib {host_tools}',
        '--gzip-fifo-report': f'also compare pinned parallel gzip FIFO {host_tools}',
        '--zstd-pipe-report': f'also compare pinned Zstandard pipe fallback {host_tools}',
        '--bzip2-report': f'also compare pinned serial bzip2 {host_tools}',
        '--sed-report': f'also compare pinned serial GNU sed {host_tools}',
        '--developer-flows-report': 'also compare catalog install and Cargo clean recovery',
        '--busybox-report': f'also compare the pinned BusyBox executable profile {host_tools}',
        '--gnu-make-fifo-report': f'also compare the pinned GNU Make parallel FIFO profile {host_tools}',
        '--gnu-patch-fifo-report': f'also compare the pinned GNU Patch parallel FIFO profile {host_tools}',
        '--lua-mixed-report': f'also compare mixed recursive Lua pipe and FIFO builds {host_tools}',
    }
    for option, description in report_options.items():
        parser.add_argument(option, type=Path, help=description)
    parser.add_argument('--startup-database-short-fraction', action='store_true',
                        help='include the fixed-clock short-fraction case in the startup database comparison')
    parser.add_argument('--native-stdio', action='store_true',
                        help='include the selected native spawn and restart standard-stream cases')
    parser.add_argument('--revision', default=os.environ.get('GITHUB_SHA'))
    args = parser.parse_args()
    report = args.report.resolve()
    conflict_with = {
        '--xxhash-report': '--report',
        '--lua-report': '--report and --xxhash-report',
        '--lua-fifo-report': '--report, --xxhash-report and --lua-report',
    }
    used_reports = {report}
    report_arguments = {}
    for option in report_options:
        name = option.removeprefix('--').replace('-', '_')
        path = getattr(args, name)
        if path is not None:
            path = path.resolve()
            if path in used_reports:
                parser.error(f'{option} must differ from {conflict_with.get(option, "the other report paths")}')
            used_reports.add(path)
        report_arguments[name] = path
    if (platform.system(), platform.machine()) != ('Linux', 'x86_64'):
        parser.error('the musl smoke profile requires x86-64 Linux')
    try:
        with tempfile.TemporaryDirectory(prefix='rmake-musl-') as directory:
            root = Path(directory).resolve()
            # The GCC specs and linker arguments embed this exact directory.
            if not re.fullmatch(r'/[a-zA-Z0-9_./-]+', str(root)):
                raise oracle.OracleError('the musl work directory must have a simple absolute path')
            passed = run(root, report, args.revision,
                         startup_database_short_fraction=args.startup_database_short_fraction,
                         native_stdio=args.native_stdio, **report_arguments)
            return 0 if passed else 1
    except (OSError, subprocess.CalledProcessError, oracle.OracleError, conformance.HarnessError) as error:
        parser.exit(1, f'musl smoke: {error}\n')


if __name__ == '__main__':
    raise SystemExit(main())
