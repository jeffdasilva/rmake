#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Pinned, reviewed real-project GNU2/rmake builds, never a security sandbox."""
from __future__ import annotations
import argparse
import base64
from contextlib import suppress
import dataclasses
import gzip
import hashlib
import http.client
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import platform
import shlex
import shutil
import stat
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile
import zlib

import conformance as h
import integration_records
import oracle

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'tests/integration/projects.json'
SOURCE_TIME = 1600000000000000000
PATCH_FIFO = 'patch-2.8-parallel-fifo'
IDENTIFIER = re.compile(r'[a-z0-9][a-z0-9._-]*')
LUA_PROFILES = ('lua-5.4.9', 'lua-5.4.9-parallel-fifo')
GNU_SDK_FIFO = 'gnu-make-4.4.1-parallel-fifo'
GNU_SDK_PROFILES = ('gnu-make-4.4.1', GNU_SDK_FIFO)
ZLIB_SHARED = 'zlib-1.3.2-staged-shared'
ZLIB_OUT_OF_TREE = 'zlib-1.3.2-out-of-tree'
ZLIB_PROFILES = ('zlib-1.3.2', 'zlib-1.3.2-parallel-relink', ZLIB_OUT_OF_TREE, ZLIB_SHARED)
PATCH_SERIAL = 'patch-2.8'
PATCH_PROFILES = (PATCH_SERIAL, 'patch-2.8-parallel-fifo')
PATCH_STRIP = '/usr/bin/strip'
ALTERNATE_CC_PROFILES = ('xxhash-0.8.3', 'bzip2-1.0.8', 'bzip2-1.0.8-parallel-fifo',
                         *LUA_PROFILES, *ZLIB_PROFILES, *PATCH_PROFILES)
STAGED_INSTALL_ARGS = ('DESTDIR=stage', 'LDCONFIG=:', 'install')
INSTALL_ERROR = (b"mkdir: cannot create directory 'stage/usr/include': File exists\n"
                 b"cp: target 'stage/usr/include': Not a directory\n"
                 b"make: *** [Makefile:346: install] Error 1\n")

GZIP_PROFILES = ('gzip-1.14', 'gzip-1.14-parallel-fifo')
ALTERNATE_CC_PROFILES += GZIP_PROFILES + GNU_SDK_PROFILES
AUTOCONF_COMPILERS = {
    **dict.fromkeys(GZIP_PROFILES, ('rmake-gzip-cc', 'tests/Makefile')),
    **dict.fromkeys(GNU_SDK_PROFILES, ('rmake-gnu-make-cc', 'doc/Makefile')),
}


def safe_name(value):
    path = PurePosixPath(value)
    if not value or path.is_absolute() or '..' in path.parts or '\0' in value:
        raise h.HarnessError('integration path escapes its reviewed source')
    return path


def archive_for(project, cache):
    if not IDENTIFIER.fullmatch(project['id']):
        raise h.HarnessError('invalid integration project identifier')
    cache.mkdir(parents=True, exist_ok=True)
    suffix = project.get('archive_suffix', '.tar.gz')
    if suffix not in ('.tar.gz', '.tar.bz2'):
        raise h.HarnessError('unsupported integration archive suffix')
    archive = cache / (project['id'] + suffix)
    expected = project['archive_sha256']
    if archive.is_symlink():
        raise h.HarnessError('integration cache archive is a symlink')
    if archive.exists():
        if h.sha256_file(archive) != expected:
            raise h.HarnessError('cached source archive digest changed')
        return archive
    last = None
    for url in [project['source_url'], *([project['fallback_url']] if project.get('fallback_url') else [])]:
        def receive():
            with urllib.request.urlopen(url, timeout=30) as response:
                try:
                    declared_size = int(response.headers.get('Content-Length', 0))
                except ValueError:
                    declared_size = 0
                data = response.read(h.MAX_FILE_BYTES + 1)
                # A bounded read may return early on a disconnected HTTP server.
                if len(data) < declared_size <= h.MAX_FILE_BYTES:
                    raise http.client.IncompleteRead(data, declared_size - len(data))
                return data

        try:
            data = oracle.retry_download(receive)
        except oracle.DOWNLOAD_ERRORS as error:
            last = error
            continue
        if len(data) > h.MAX_FILE_BYTES or hashlib.sha256(data).hexdigest() != expected:
            raise h.HarnessError(f"downloaded source fails pinned size/digest for {project['id']}")
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=cache, prefix='.download-', delete=False) as output:
                temporary = Path(output.name)
                output.write(data)
            temporary.replace(archive)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return archive
    raise h.HarnessError(f"cannot fetch pinned source {project['id']}: {last}")


def extract(project, archive, destination):
    destination.mkdir()
    top = safe_name(project['topdir'])
    if len(top.parts) != 1:
        raise h.HarnessError('integration archive top must be one directory')
    with tarfile.open(archive, 'r:*') as source:
        members = source.getmembers()
        if len(members) > h.MAX_FILES or sum(m.size for m in members if m.isfile()) > h.MAX_FILE_BYTES:
            raise h.HarnessError('integration source exceeds fixture bounds')
        for member in members:
            name = safe_name(member.name)
            if name.parts[0] != str(top) or not (member.isfile() or member.isdir() or member.issym() or member.islnk()):
                raise h.HarnessError('unreviewed archive root/type')
        # The data filter also checks resolved symlink/hardlink destinations.
        source.extractall(destination, members=members, filter='data')
    fixture = destination / str(top)
    h.validate_fixture(fixture)
    license_file = fixture / str(safe_name(project['license_file']))
    if h.sha256_file(license_file) != project['license_sha256']:
        raise h.HarnessError('source license differs from reviewed archive')
    return fixture


def project_profiles(plan):
    sources = {project['id']: project for project in plan['projects']}
    cases = {name: (source, source) for name, source in sources.items()}
    opt_in_workflows = ('missing_output_recovery', 'clean_rebuild', 'recover_config_header')
    for profile in plan.get('profiles', ()):
        name = profile['id']
        if not IDENTIFIER.fullmatch(name) or name in cases:
            raise h.HarnessError('invalid or duplicate integration profile identifier')
        source = sources.get(profile['project'])
        if source is None:
            raise h.HarnessError('integration profile does not name a pinned source')
        fields = ('configure_mode_recovery', 'args', 'expected_build_stdout_hex', 'expected_build_stderr_hex',
                  'configure', 'target', 'watched', 'header', 'header_rebuild',
                  'smoke', 'smoke_stdout_hex', 'bytecode_smoke', 'staged_install',
                  'configuration', 'snapshot', *opt_in_workflows)
        defaults = {field: value for field, value in source.items() if field not in opt_in_workflows}
        case = {**defaults, **{field: profile[field] for field in fields if field in profile}, 'id': name}
        cases[name] = (case, source)
    return cases


def with_compiler(project, plan, compiler):
    command_args = list(project.get('args', plan['args']))
    operands = [index for index, arg in enumerate(command_args) if arg.startswith('CC=')]
    suffix = ' -std=gnu99' if project['id'] in LUA_PROFILES else ''
    expected = 'CC=/usr/bin/cc' + suffix
    if len(operands) != 1 or command_args[operands[0]] != expected:
        raise h.HarnessError(f"{project['id']} requires one {expected} assignment")
    # The configure scripts take CC as a shell command. zlib also interpolates
    # it into sed replacements for the compiler and shared-library linker.
    if project['id'] in (*ZLIB_PROFILES, *PATCH_PROFILES) and not re.fullmatch(r'[A-Za-z0-9_./+-]+', str(compiler)):
        name = 'zlib' if project['id'] in ZLIB_PROFILES else 'GNU Patch'
        raise h.HarnessError(f'{name} configure requires a compiler path containing only A-Z, a-z, 0-9, _./+-')
    # The assignment becomes a shell command after Make expands its value.
    command_args[operands[0]] = 'CC=' + shlex.quote(str(compiler)).replace('$', '$$') + suffix
    if project['id'] in AUTOCONF_COMPILERS:
        # Autoconf can add a C dialect option to CC. Keep that binding.
        del command_args[operands[0]]
    if project['id'] == GNU_SDK_FIFO:
        # Clang diagnoses the upstream streq macro in parallel translation
        # units. Keep the FIFO profile's exact empty stderr expectation.
        flags = 'CFLAGS=-O1 -g0'
        if command_args.count(flags) != 1:
            raise h.HarnessError('GNU Make FIFO requires the reviewed compiler flags')
        command_args[command_args.index(flags)] += ' -Wno-string-compare'
    return dict(project, args=command_args)


def zlib_compiler_matches(makefile, compiler, *, shared):
    # A successful configure can still have fallen back to a static build.
    if makefile.is_symlink() or not makefile.is_file():
        return False
    cc = os.fsencode(compiler)
    link = cc + (b' -shared -Wl,-soname,libz.so.1,--version-script,zlib.map' if shared else b'')
    definitions = [line for line in makefile.read_bytes().splitlines()
                   if line.startswith((b'CC=', b'LDSHARED='))]
    return definitions == [b'CC=' + cc, b'LDSHARED=' + link]


def patch_compiler_matches(source, compiler):
    expected = b'CC = ' + os.fsencode(compiler)
    source = source.resolve()
    for name in ('Makefile', 'lib/Makefile', 'src/Makefile', 'tests/Makefile'):
        makefile = source / name
        if makefile.is_symlink() or not makefile.is_file() or not makefile.resolve().is_relative_to(source):
            return False
        definitions = [line for line in makefile.read_bytes().splitlines() if line.startswith(b'CC = ')]
        if definitions != [expected]:
            return False
    return True


def raw_observation(value, *, filesystem_complete=True):
    raw = {**h.observation_json(value), 'stdout_hex': value.stdout.hex(), 'stderr_hex': value.stderr.hex()}
    if not filesystem_complete:
        raw['filesystem_complete'] = False
    return raw


def autoconf_compiler_launcher(prepare, runtime, compiler, program):
    source_bin, runtime_bin = prepare / 'bin', runtime / 'bin'
    source_bin.mkdir()
    runtime_bin.mkdir(exist_ok=True)
    launcher = source_bin / program
    trace = b''
    if program == 'rmake-gnu-make-cc':
        trace = br"""if test -n "${RMAKE_CC_TRACE-}"; then
    set -C
    printf '%s\000' "$PWD" "$@" > "$RMAKE_CC_TRACE/$$" || exit 125
fi
"""
    launcher.write_bytes(b'#!/bin/sh\n' + trace + b'exec ' + os.fsencode(shlex.quote(str(compiler))) + b' "$@"\n')
    launcher.chmod(0o700)
    alias = runtime_bin / launcher.name
    alias.unlink(missing_ok=True)
    alias.symlink_to(launcher)
    return launcher


def autoconf_compiler_binding(fixture, program, subdir_makefile):
    expected = re.compile(rb'CC = ' + re.escape(os.fsencode(program)) + rb'(?: -std=[a-z][a-z0-9]*)?')
    binding = None
    for name in ('Makefile', 'lib/Makefile', subdir_makefile):
        makefile = fixture / name
        if makefile.is_symlink() or not makefile.is_file() or not makefile.resolve().is_relative_to(fixture.resolve()):
            return None
        # gzip's test environment continues with CC='$(CC)' on the next
        # physical line. Only the enclosing assignment defines a variable.
        logical = makefile.read_bytes().replace(b'\\\n', b' ')
        definitions = [line for line in logical.splitlines()
                       if re.match(rb' *(?:(?:export|override|private) +)*CC\s*[:?+!]*=', line)]
        if len(definitions) != 1 or not expected.fullmatch(definitions[0]):
            return None
        current = definitions[0].removeprefix(b'CC = ')
        if binding is not None and current != binding:
            return None
        binding = current
    return binding.decode('ascii')


def read_compiler_calls(trace):
    # Each compiler process owns one file. Parallel recipes can finish in
    # either order, so compare the complete argument lists as a multiset.
    calls = []
    for path in trace.iterdir():
        fields = path.read_bytes().split(b'\0')
        path.unlink()
        if len(fields) < 3 or fields[-1]:
            raise h.HarnessError('incomplete GNU Make compiler trace')
        directory = Path(os.fsdecode(fields[0])).relative_to(trace.parent / 'work')
        calls.append([str(directory), *(os.fsdecode(arg) for arg in fields[1:-1])])
    return sorted(calls)


def check_make_compiler_calls(label, calls, files):
    if label not in ('fresh', 'rebuild'):
        if calls:
            raise h.HarnessError(label + ': unexpected GNU Make compiler invocation')
        return
    expected = {name.removeprefix('work/') for name in files
                if name.startswith(('work/src/', 'work/lib/')) and name.endswith('.o')}
    if 'src/version.o' not in expected or not any(name.startswith('lib/') for name in expected):
        raise h.HarnessError(label + ': missing GNU Make version or library objects')
    outputs = []
    for directory, *args in calls:
        if args.count('-o') != 1 or args[-1] == '-o':
            raise h.HarnessError(label + ': expected one compiler output')
        output = str(Path(directory) / safe_name(args[args.index('-o') + 1]))
        if output == 'make':
            if '-c' in args or not {'src/version.o', 'lib/libgnu.a'}.issubset(args):
                raise h.HarnessError(label + ': unexpected GNU Make link inputs')
        elif '-c' not in args or (output == 'src/version.o' and 'src/version.c' not in args):
            raise h.HarnessError(label + ': unexpected GNU Make object compilation')
        outputs.append(output)
    if sorted(outputs) != sorted(expected | {'make'}):
        raise h.HarnessError(label + ': selected compiler must build every GNU Make object and executable once')


def compare_ordinary_case(case, workspace, reference, candidate, *, retain_observations):
    """Compare a trusted fixture and retain the executed runs if GNU stops abnormally."""
    reference_observations = []
    expected_status = case.expected.get('exit_code', 0)
    for number in (1, 2):
        observed = h.execute(case, workspace, reference)
        reference_observations.append(observed)
        if (
            observed.returncode != expected_status
            or observed.limit is not None
            or observed.leftover_processes
        ):
            return {
                'id': case.id,
                'mismatches': [
                    f'abnormal GNU run {number} (status={observed.returncode}, '
                    f'expected_status={expected_status}, limit={observed.limit}, '
                    f'leftover_processes={observed.leftover_processes})',
                ],
                'unexpected_gnu': {'run': number},
                'observations': {
                    f'gnu-{index}': raw_observation(run)
                    for index, run in enumerate(reference_observations, start=1)
                },
            }
    first, second = reference_observations
    trial = h.execute(case, workspace, candidate)
    mismatches = (
        h.expectation_errors(case, first, root=workspace)
        + h.expectation_errors(case, second, root=workspace)
        + h.differences(first, second)
        + h.differences(first, trial)
    )
    if any(run.limit or run.leftover_processes for run in (first, second, trial)):
        mismatches.append('process limit')
    row = {'id': case.id, 'mismatches': mismatches}
    if retain_observations:
        row['observations'] = {
            'gnu-1': raw_observation(first),
            'gnu-2': raw_observation(second),
            'candidate': raw_observation(trial),
        }
    return row


def observe(command, runtime, environment, timeout=120, *, snapshot_failed_run=True,
            expected_status=0, **snapshot_limits):
    out, err, status, limit, leftovers = h.capture(command, runtime / 'work', environment, timeout)
    files = {}
    if snapshot_failed_run or (status, limit, leftovers) == (expected_status, None, False):
        files = h.snapshot({name: runtime / name for name in ('work', 'home', 'tmp')}, **snapshot_limits)
    return h.Observation(out, err, status, limit, files, leftovers)


def successful(value):
    return value.returncode == 0 and value.limit is None and not value.leftover_processes


def configuration_stdout_matches(profile, stdout):
    anchor = profile.get('stdout_anchor')
    if anchor is not None:
        marker = anchor.encode('utf-8')
        offset = stdout.find(marker)
        if not marker or offset < 0 or stdout.find(marker, offset + len(marker)) >= 0:
            return False
        stdout = stdout[offset:]
    return hashlib.sha256(stdout).hexdigest() == profile['stdout_sha256']


XXHASH_ALIASES = ('xxh32sum', 'xxh64sum', 'xxh128sum', 'xxh3sum')
XXHASH_ALIAS_STDOUT = (b'02cc5d05  empty.input\n'
                       b'ef46db3751d8e999  empty.input\n'
                       b'99aa06d3014798d86001c324468d497f  empty.input\n'
                       b'XXH3_2d06800538d394c2  empty.input\n')
XXHASH_ALIAS_ERROR = (b'ln: xxh64sum/xxhsum: cannot overwrite directory\n'
                      b'make: *** [Makefile:137: xxh64sum] Error 1\n'
                      b"make: Target 'xxhsum_and_links' not remade because of errors.\n")


def xxhash_alias_recovery(step, work, files, command, watched):
    failed_name = 'xxh64sum'
    obstruction = work / failed_name
    nested = obstruction / 'xxhsum'
    nested.mkdir(parents=True)
    marker = nested / 'keep'
    marker.write_bytes(b'owned xxHash alias obstruction\n')
    os.utime(obstruction, ns=(SOURCE_TIME, SOURCE_TIME))
    blocker = h.snapshot({'work/' + failed_name: obstruction})
    blocker_stat = obstruction.stat()
    protected = retained_file_metadata(work, watched)
    marker_before = retained_file_metadata(work, ('xxh64sum/xxhsum/keep',))
    links = {'work/' + name: {'mode': 0o777, 'type': 'symlink', 'target': 'xxhsum'} for name in XXHASH_ALIASES}
    siblings = tuple(name for name in XXHASH_ALIASES if name != failed_name)
    created_on_failure = {'work/' + name: links['work/' + name] for name in siblings}
    alias_command = [*command[:-1], 'xxhsum_and_links']
    failed = step('alias-failed', [*alias_command[:-1], '-k', alias_command[-1]], expected_status=2)
    recipes = b''.join(os.fsencode(f'ln -sf xxhsum {name}\n') for name in XXHASH_ALIASES)
    retained_obstruction = obstruction.stat()
    if (failed.stdout != recipes or failed.stderr != XXHASH_ALIAS_ERROR
            or failed.filesystem != files | blocker | created_on_failure
            or not os.path.samestat(blocker_stat, retained_obstruction)
            or retained_obstruction.st_mtime_ns != blocker_stat.st_mtime_ns
            or retained_file_metadata(work, marker_before) != marker_before
            or retained_file_metadata(work, watched) != protected):
        raise h.HarnessError('alias failure must preserve the blocker and executable while linking each sibling')
    retained = retained_file_metadata(work, siblings, allow_symlinks=True)
    marker.unlink()
    nested.rmdir()
    obstruction.rmdir()

    retried = step('alias-retry', alias_command)
    if (retried.stdout != b'ln -sf xxhsum xxh64sum\n' or retried.stderr
            or retried.filesystem != files | links
            or retained_file_metadata(work, siblings, allow_symlinks=True) != retained
            or retained_file_metadata(work, watched) != protected):
        raise h.HarnessError('alias retry must create only the missing link')
    after = retained_file_metadata(work, (*XXHASH_ALIASES, *watched), allow_symlinks=True)
    noop = step('alias-noop', alias_command)
    smoke = step('alias-smoke', ['/bin/sh', '-ec', '\n'.join(f'./{name} empty.input' for name in XXHASH_ALIASES)], 10)
    if (noop.stdout != b"make: Nothing to be done for 'xxhsum_and_links'.\n" or noop.stderr
            or not validate_smoke(smoke, XXHASH_ALIAS_STDOUT)
            or noop.filesystem != retried.filesystem or smoke.filesystem != retried.filesystem
            or retained_file_metadata(work, after, allow_symlinks=True) != after):
        raise h.HarnessError('recovered aliases must preserve their files and select the expected checksums')
    return {'obstruction_inode': blocker_stat.st_ino, 'retained_after_failure': protected | retained,
            'retained_after_recovery': after}


def validate_smoke(value, expected):
    return successful(value) and value.stdout == expected and not value.stderr


GZIP_SCRIPT_ERROR = (b"rm: cannot remove 'zgrep-t': Is a directory\n"
                     b'make: *** [Makefile:2606: zgrep] Error 1\n')
GZIP_SCRIPT_STDOUT = (b'zgrep (gzip) 1.14-rmake-script\n'
                      b'zdiff (gzip) 1.14-rmake-script\n'
                      b'tagged line\n')
GZIP_SCRIPT_SMOKE = (
    'PATH="$PWD:$PATH"; export PATH\n'
    './zgrep --version | sed -n \'1p\'\n'
    './zdiff --version | sed -n \'1p\'\n'
    'test ! -e .rmake-script-a.gz && test ! -e .rmake-script-b.gz\n'
    'printf \'%s\\n\' \'tagged line\' \'other line\' | ./gzip -c > .rmake-script-a.gz\n'
    'cp .rmake-script-a.gz .rmake-script-b.gz\n'
    './zgrep \'^tagged \' .rmake-script-a.gz\n'
    './zdiff .rmake-script-a.gz .rmake-script-b.gz\n'
    'rm .rmake-script-a.gz .rmake-script-b.gz\n'
)


def gzip_script_generation_retry(step, work, files, command, watched):
    scripts = ('zgrep', 'zdiff')
    outputs_before = retained_file_metadata(work, scripts)
    generated = {}
    edited = {}
    for name in scripts:
        template = work / (name + '.in')
        content = template.read_bytes()
        key = 'work/' + name
        original = base64.b64decode(files[key]['content'])
        if content.count(b'@VERSION@') != 1 or original.count(b'(gzip) 1.14') != 1:
            raise h.HarnessError('gzip script and template must each identify the pinned version')
        template.write_bytes(content.replace(b'@VERSION@', b'@VERSION@-rmake-script'))
        edited.update(h.snapshot({key + '.in': template}))
        replacement = original.replace(b'(gzip) 1.14', b'(gzip) 1.14-rmake-script')
        generated[key] = dict(files[key], mode=0o555, size=len(replacement),
                              sha256=hashlib.sha256(replacement).hexdigest(),
                              content=base64.b64encode(replacement).decode('ascii'))

    obstruction = work / 'zgrep-t'
    obstruction.mkdir()
    marker = obstruction / 'keep'
    marker.write_bytes(b'owned gzip script generation obstruction\n')
    protected = retained_file_metadata(work, (*watched, 'zcat', 'zcmp', 'zgrep.in', 'zdiff.in'))
    kept = retained_file_metadata(work, ('zgrep-t/keep',))
    expected_failure = files | edited | h.snapshot({'work/zgrep-t': obstruction})
    expected_failure['work/zdiff'] = generated['work/zdiff']
    del expected_failure['work/zgrep']

    driver = [*command[:-1], '-s']
    failed = step('script-generation-failed', [*driver, '-k', *scripts], expected_status=2)
    sibling = retained_file_metadata(work, ('zdiff',))
    if (failed.stdout != b'  GEN      zgrep\n  GEN      zdiff\n' or failed.stderr != GZIP_SCRIPT_ERROR
            or failed.filesystem != expected_failure
            or retained_file_metadata(work, kept) != kept or retained_file_metadata(work, protected) != protected
            or sibling['zdiff']['mtime_ns'] <= outputs_before['zdiff']['mtime_ns']):
        raise h.HarnessError('failed gzip suffix recipe must remove the stale script and generate its sibling')
    marker.unlink()
    obstruction.rmdir()

    retried = step('script-generation-retry', [*driver, *scripts])
    expected_retry = files | edited | generated
    outputs_after = retained_file_metadata(work, scripts)
    if (retried.stdout != b'  GEN      zgrep\n' or retried.stderr or retried.filesystem != expected_retry
            or outputs_after['zgrep']['mtime_ns'] <= outputs_before['zgrep']['mtime_ns']
            or outputs_after['zdiff'] != sibling['zdiff'] or retained_file_metadata(work, protected) != protected):
        raise h.HarnessError('gzip suffix recipe retry must generate only the missing script')
    noop = step('script-generation-noop', [*driver, *scripts])
    smoke = step('generated-script-smoke', ['/bin/sh', '-ec', GZIP_SCRIPT_SMOKE], 10)
    if (noop.stdout or noop.stderr or noop.filesystem != expected_retry or smoke.filesystem != expected_retry
            or not validate_smoke(smoke, GZIP_SCRIPT_STDOUT)
            or retained_file_metadata(work, outputs_after | protected) != outputs_after | protected):
        raise h.HarnessError('regenerated gzip scripts must run without changing the build tree')
    return {'initial_scripts': outputs_before, 'sibling_after_failure': sibling,
            'scripts_after_retry': outputs_after, 'retained': protected}


def freshness_errors(fresh, noop, rebuilt):
    errors = []
    if fresh != noop:
        errors.append('no-op changed watched output timestamps')
    if set(fresh) != set(rebuilt) or any(rebuilt.get(name, 0) <= stamp for name, stamp in fresh.items()):
        errors.append('header mutation did not rebuild watched outputs')
    return errors


GNU_DOC_INFO = ('doc/make.info', 'doc/make.info-1', 'doc/make.info-2', 'doc/make.info-3')
GNU_DOC_VERSION = (b'@set UPDATED 14 September 2020\n'
                   b'@set UPDATED-MONTH September 2020\n'
                   b'@set EDITION 4.4.1\n'
                   b'@set VERSION 4.4.1\n')
GNU_DOC_STAMP_ERROR = (b"cp: cannot overwrite directory 'stamp-vti/version.texi' with non-directory\n"
                       b'make: *** [Makefile:468: stamp-vti] Error 1\n')


def gnu_document_stamp_retry(step, work, files, command, watched):
    doc = work / 'doc'
    version = doc / 'version.texi'
    stamp = doc / 'stamp-vti'
    protected = ('doc/Makefile', *GNU_DOC_INFO, *watched)
    before = retained_file_metadata(work, (*protected, 'doc/version.texi', 'doc/make.texi'))
    doc_command = [*command[:-1], '-C', 'doc', 'TZ=UTC']
    target = 'version.texi'
    initial = step('docstamp-warm-query', [*doc_command, '-q', target])
    if (initial.stdout or initial.stderr or initial.filesystem != files
            or retained_file_metadata(work, before) != before):
        raise h.HarnessError('shipped documentation must start up to date')

    stamp.unlink()
    blocker = stamp / 'version.texi'
    blocker.mkdir(parents=True)
    marker = blocker / 'keep'
    marker.write_bytes(b'owned documentation stamp obstruction\n')
    os.utime(stamp, ns=(SOURCE_TIME, SOURCE_TIME))
    source_time = SOURCE_TIME + 86_400_000_000_000
    os.utime(doc / 'make.texi', ns=(source_time, source_time))
    expected_blocker = files | h.snapshot({'work/doc/stamp-vti': stamp})
    stamp_identity = stamp.stat()
    retained = retained_file_metadata(work, (*protected, 'doc/version.texi', 'doc/make.texi',
                                             'doc/stamp-vti/version.texi/keep'))
    queried = step('docstamp-stale-query', [*doc_command, '-q', target], expected_status=1)
    if (queried.stdout or queried.stderr or queried.filesystem != expected_blocker
            or retained_file_metadata(work, retained) != retained):
        raise h.HarnessError('query must detect the stale documentation stamp without writing it')

    failed = step('docstamp-failed', [*doc_command, target], expected_status=2)
    version_key = 'work/doc/version.texi'
    version_entry = dict(files[version_key], size=len(GNU_DOC_VERSION),
                         sha256=hashlib.sha256(GNU_DOC_VERSION).hexdigest(),
                         content=base64.b64encode(GNU_DOC_VERSION).decode('ascii'))
    generated = retained_file_metadata(work, ('doc/version.texi',))
    after_failure = retained_file_metadata(work, retained)
    retained['doc/version.texi'] = generated['doc/version.texi']
    after_stamp = stamp.stat()
    if (failed.stdout != b'Updating ./version.texi\n' or failed.stderr != GNU_DOC_STAMP_ERROR
            or failed.filesystem != expected_blocker | {version_key: version_entry}
            or generated['doc/version.texi']['mtime_ns'] <= before['doc/version.texi']['mtime_ns']
            or after_failure != retained or not os.path.samestat(stamp_identity, after_stamp)
            or after_stamp.st_mtime_ns != stamp_identity.st_mtime_ns):
        raise h.HarnessError('stamp failure must preserve the blocker and complete the version file only')
    marker.unlink()
    blocker.rmdir()
    stamp.rmdir()

    retry = step('docstamp-retry', [*doc_command, target])
    expected_retry = files | {version_key: version_entry, 'work/doc/stamp-vti': version_entry}
    output = retained_file_metadata(work, (*protected, 'doc/version.texi', 'doc/make.texi', 'doc/stamp-vti'))
    if (retry.stdout or retry.stderr or retry.filesystem != expected_retry
            or any(output[name] != metadata for name, metadata in retained.items()
                   if not name.startswith('doc/stamp-vti/'))
            or output['doc/stamp-vti']['mtime_ns'] < generated['doc/version.texi']['mtime_ns']):
        raise h.HarnessError('stamp retry must reuse the generated version file and copy it to the stamp')
    warm = step('docstamp-recovered-query', [*doc_command, '-q', target])
    noop = step('docstamp-noop', [*doc_command, target])
    if (any(value.stdout or value.stderr or value.filesystem != expected_retry for value in (warm, noop))
            or retained_file_metadata(work, output) != output):
        raise h.HarnessError('recovered documentation must stay unchanged through query and no-op')
    return {'initial_version': before['doc/version.texi'], 'generated_version': generated['doc/version.texi'],
            'version_after_retry': output['doc/version.texi'], 'stamp_after_retry': output['doc/stamp-vti'],
            'source_mtime_ns': source_time}


def retained_file_metadata(work, names, *, allow_symlinks=False):
    observed = {}
    for name in sorted(names):
        metadata = (work / safe_name(name)).lstat()
        if not stat.S_ISREG(metadata.st_mode) and not (allow_symlinks and stat.S_ISLNK(metadata.st_mode)):
            raise h.HarnessError('retained output must be a regular file: ' + name)
        observed[name] = {'device': metadata.st_dev, 'inode': metadata.st_ino,
                          'mtime_ns': metadata.st_mtime_ns, 'ctime_ns': metadata.st_ctime_ns}
    return observed


def clean_retained_paths(files, patterns):
    retained = set()
    for pattern in patterns:
        match = '/work/' + str(safe_name(pattern))
        selected = {name for name in files if PurePosixPath('/' + name).match(match)}
        if not selected or any(files[name]['type'] != 'file' for name in selected):
            raise h.HarnessError('clean must retain regular build files matching ' + pattern)
        retained.update(selected)
    return retained


def bzip2_release_sample_retry(step, work, files, command):
    # The upstream test writes three compressed samples followed by three
    # decompressed samples. Obstruct its fifth output without changing inputs.
    samples = {}
    for number in (1, 2, 3):
        samples[f'work/sample{number}.rb2'] = dict(files[f'work/sample{number}.bz2'], mode=0o644)
        samples[f'work/sample{number}.tst'] = dict(files[f'work/sample{number}.ref'], mode=0o644)
    partial = {name: entry for name, entry in samples.items()
               if name.endswith('.rb2') or name == 'work/sample1.tst'}
    sibling = ('bzip2recover', 'bzip2recover.o')
    if (files.keys() & samples.keys() or any('work/' + name in files for name in sibling)):
        raise h.HarnessError('bzip2 release test requires unused sample and recovery-tool outputs')
    static = retained_file_metadata(work, ('bzip2', 'libbz2.a', *(path.name for path in work.glob('*.o'))))
    words1 = (work / 'words1').read_bytes()
    words3 = (work / 'words3').read_bytes()

    blocker = work / 'sample2.tst'
    blocker.mkdir()
    marker = blocker / 'keep'
    marker.write_bytes(b'owned bzip2 sample obstruction\n')
    blocked = h.snapshot({'work/sample2.tst': blocker})
    preserved = static | retained_file_metadata(work, ('sample2.tst/keep',))
    failed = step('bzip2-samples-failed', [*command[:-1], '-k', 'test', 'bzip2recover'], expected_status=2)
    products = {f'work/{name}': failed.filesystem.get(f'work/{name}', {}) for name in sibling}
    if any(entry.get('type') != 'file' or not base64.b64decode(entry['content']).startswith(b'\x7fELF')
           for entry in products.values()) or not products['work/bzip2recover']['mode'] & 0o111:
        raise h.HarnessError('bzip2 keep-going build did not produce the independent recovery tool')
    diagnostics = failed.stderr.splitlines()
    if (failed.stdout != words1 or len(diagnostics) != 2
            or not diagnostics[0].endswith(b'sample2.tst: Is a directory')
            or diagnostics[1] != b'make: *** [Makefile:62: test] Error 2'
            or failed.filesystem != files | blocked | partial | products
            or retained_file_metadata(work, preserved) != preserved):
        raise h.HarnessError('failed bzip2 release test changed inputs or missed the four partial samples')

    build = static | retained_file_metadata(work, sibling)
    marker.unlink()
    blocker.rmdir()
    retry = step('bzip2-samples-retry', [*command[:-1], 'test', 'bzip2recover'])
    if (not validate_smoke(retry, words1 + words3)
            or retry.filesystem != files | samples | products
            or retained_file_metadata(work, build) != build):
        raise h.HarnessError('bzip2 release test retry must match all six samples without rebuilding the tools')

    outputs = build | retained_file_metadata(work, [name.removeprefix('work/') for name in samples])
    query = step('bzip2-samples-query', [*command[:-1], '-q', 'test'], expected_status=1)
    unchanged = retained_file_metadata(work, outputs)
    if query.stdout or query.stderr or query.filesystem != retry.filesystem or unchanged != outputs:
        raise h.HarnessError('bzip2 release test query must remain out of date without changing any outputs')
    return {'partial_samples': sorted(partial), 'complete_samples': sorted(samples),
            'preserved_build': build, 'query_outputs': unchanged}


def recover_missing_output(step, work, files, recovery, command, witness):
    name = str(safe_name(recovery['output']))
    output = work / name
    relink = set(recovery.get('relink', ()))
    original = files.get('work/' + name)
    if (original is None or original['type'] != 'file'
            or not output.resolve(strict=True).is_relative_to(work.resolve(strict=True))):
        raise h.HarnessError('missing-output recovery needs a regular workspace file')
    if relink:
        magic = b'!<arch>\n'
    else:
        if not original['mode'] & 0o111:
            raise h.HarnessError('missing-output recovery needs an executable')
        magic = b'\x7fELF'
    with output.open('rb') as stream:
        if stream.read(len(magic)) != magic:
            raise h.HarnessError('selected output has unexpected file magic')
    preserved = set(recovery['preserve'])
    preserved.update(str(path.relative_to(work)) for path in output.parent.glob('*.o'))
    before = retained_file_metadata(work, preserved)
    if relink:
        witness['linked_before'] = retained_file_metadata(work, relink | {name})
    output.unlink()
    witness.update(output=name, absent=not os.path.lexists(output), preserved_before=before,
                   before={key: original[key] for key in ('sha256', 'mode')})
    if not witness['absent']:
        raise h.HarnessError('selected output was not absent before recovery')
    recovered = step('recover-missing-output', command)
    replacement = recovered.filesystem.get('work/' + name, {})
    witness['after'] = {key: replacement.get(key) for key in ('sha256', 'mode')}
    after = retained_file_metadata(work, preserved)
    witness['preserved_after'] = after
    errors = []
    if recovered.filesystem != files or before != after:
        errors.append('missing-output recovery changed output bytes, modes or retained files')
    if relink:
        # A deterministic linker can reproduce identical bytes. Verify that both
        # consumers were actually updated after the archive was recreated.
        linked = retained_file_metadata(work, relink | {name})
        witness['linked_after'] = linked
        for path, metadata in linked.items():
            if (metadata['mtime_ns'] <= witness['linked_before'][path]['mtime_ns']
                    or metadata['mtime_ns'] < linked[name]['mtime_ns']):
                errors.append('missing or stale archive rebuild: ' + path)
        noop = step('recovery-noop', command)
        witness['noop'] = retained_file_metadata(work, preserved | relink | {name})
        if noop.filesystem != recovered.filesystem or witness['noop'] != (after | linked):
            errors.append('no-op modified the recovered archive build')
    return errors


ZLIB_TEST_STDOUT = (
    b'hello world\n'
    b'zlib version 1.3.2-rmake = 0x1320, compile flags = 0xa9\n'
    b'uncompress(): hello, hello!\n'
    b'gzread(): hello, hello!\n'
    b'gzgets() after gzseek:  hello!\n'
    b'inflate(): hello, hello!\n'
    b'large_inflate(): OK\n'
    b'after inflateSync(): hello, hello!\n'
    b'inflate with dictionary: hello, hello!\n'
)


def zlib_shared_alias_retry(step, work, files, command):
    alias = work / 'libz.so.1'
    library = work / 'libz.so.1.3.2'
    alias_key = 'work/libz.so.1'
    if (files.get(alias_key, {}).get('target') != library.name
            or files.get('work/libz.so', {}).get('target') != library.name):
        raise h.HarnessError('shared zlib build must start with both links to the versioned library')
    objects = [path.name for pattern in ('*.o', '*.lo') for path in work.glob(pattern)]
    staged = [name.removeprefix('work/') for name, entry in files.items()
              if name.startswith('work/stage/') and entry['type'] in ('file', 'symlink')]
    retained = retained_file_metadata(work, (*objects, *staged, 'libz.a', 'example', 'minigzip'),
                                      allow_symlinks=True)
    shared = ('libz.so.1.3.2', 'examplesh', 'minigzipsh')
    before = retained_file_metadata(work, shared)
    alias.unlink()
    alias.write_bytes(b'owned invalid zlib loader alias\n')
    malformed = files | h.snapshot({alias_key: alias})
    driver = [*command[:-1], '-j1']
    noop = step('shared-alias-noop', [*driver, 'shared'])
    if (noop.stdout or noop.stderr or noop.filesystem != malformed
            or retained_file_metadata(work, before) != before
            or retained_file_metadata(work, retained, allow_symlinks=True) != retained):
        raise h.HarnessError('the ordinary shared target must preserve the undeclared loader alias')

    failed = step('shared-test-failed', [*driver, '-k', 'testshared', 'teststatic'], expected_status=2)
    loader_error = (b'./minigzipsh: error while loading shared libraries: '
                    + os.fsencode(alias) + b': file too short\n')
    expected_failure = b'\t\t*** zlib shared test FAILED ***\n' + ZLIB_TEST_STDOUT + b'\t\t*** zlib test OK ***\n'
    if (failed.stdout != expected_failure
            or failed.stderr != loader_error * 2 + b'make: *** [Makefile:97: testshared] Error 1\n'
            or failed.filesystem != malformed or retained_file_metadata(work, before) != before
            or retained_file_metadata(work, retained, allow_symlinks=True) != retained):
        raise h.HarnessError('shared loader failure must leave the static test running and preserve the build')

    alias.unlink()
    library.unlink()
    retried = step('shared-alias-retry', [*driver, 'shared'])
    recovered = retained_file_metadata(work, shared)
    if (retried.stdout or retried.stderr != b"rmdir: failed to remove 'objs': No such file or directory\n"
            or retried.filesystem != files
            or any(recovered[name]['mtime_ns'] <= before[name]['mtime_ns'] for name in shared)
            or retained_file_metadata(work, retained, allow_symlinks=True) != retained):
        raise h.HarnessError('rebuilding the versioned library must restore its links and relink only shared clients')

    tested = step('shared-test-retry', [*driver, 'testshared'])
    final = step('shared-alias-recovered-noop', [*driver, 'shared'])
    if (tested.stdout != ZLIB_TEST_STDOUT + b'\t\t*** zlib shared test OK ***\n' or tested.stderr
            or final.stdout or final.stderr or tested.filesystem != files or final.filesystem != files
            or retained_file_metadata(work, recovered) != recovered
            or retained_file_metadata(work, retained, allow_symlinks=True) != retained):
        raise h.HarnessError('repaired shared library and clients must pass the upstream test and remain unchanged')
    return {'shared_before': before, 'shared_after': recovered, 'retained': retained}


BZIP2_PIC_SOURCES = ('blocksort.c', 'huffman.c', 'crctable.c', 'randtable.c', 'compress.c', 'decompress.c', 'bzlib.c')
BZIP2_SONAME_ERROR = (b"rm: cannot remove 'libbz2.so.1.0': Is a directory\n"
                     b'make: *** [Makefile-libbz2_so:40: all] Error 1\n')
BZIP2_SHARED_SMOKE = (
    'set -e\n'
    'LD_LIBRARY_PATH="$PWD/shared-build"; export LD_LIBRARY_PATH\n'
    'LD_TRACE_LOADED_OBJECTS=1 ./shared-build/bzip2-shared | '
    'awk \'$1 == "libbz2.so.1.0" { print $3 }\'\n'
    'test ! -e .rmake-bzip2-input && test ! -e .rmake-bzip2-static.bz2 && test ! -e .rmake-bzip2-shared.bz2\n'
    'printf \'%s\\n\' \'shared bzip2 input\' > .rmake-bzip2-input\n'
    './bzip2 -c .rmake-bzip2-input > .rmake-bzip2-static.bz2\n'
    './shared-build/bzip2-shared -c .rmake-bzip2-input > .rmake-bzip2-shared.bz2\n'
    'cmp .rmake-bzip2-static.bz2 .rmake-bzip2-shared.bz2\n'
    './shared-build/bzip2-shared -dc .rmake-bzip2-shared.bz2\n'
    'rm .rmake-bzip2-input .rmake-bzip2-static.bz2 .rmake-bzip2-shared.bz2\n'
)


def bzip2_shared_recovery(step, work, files, command, watched):
    shared = work / 'shared-build'
    shared.mkdir()
    for name in (*BZIP2_PIC_SOURCES, 'bzlib.h', 'bzlib_private.h', 'bzip2.c', 'Makefile-libbz2_so'):
        shutil.copy2(work / name, shared / name)
    prepared = files | h.snapshot({'work/shared-build': shared})
    static = retained_file_metadata(work, watched)

    link = shared / 'libbz2.so.1.0'
    link.mkdir()
    marker = link / 'keep'
    marker.write_bytes(b'owned bzip2 SONAME obstruction\n')
    link_key = 'work/shared-build/libbz2.so.1.0'
    blocker = h.snapshot({link_key: link})
    blocked = retained_file_metadata(work, ('shared-build/libbz2.so.1.0/keep',))

    driver = [*command[:-1], '-s', '-C', 'shared-build', '-f', 'Makefile-libbz2_so',
              'CFLAGS=-O1 -g0 -D_FILE_OFFSET_BITS=64 -fPIC', 'all']
    failed = step('bzip2-shared-link-failed', driver, expected_status=2)
    objects = tuple('shared-build/' + name.removesuffix('.c') + '.o' for name in BZIP2_PIC_SOURCES)
    linked = ('shared-build/libbz2.so.1.0.8', 'shared-build/bzip2-shared')
    outputs = h.snapshot({'work/' + name: work / name for name in (*objects, *linked)})
    if (failed.stdout or not failed.stderr.endswith(BZIP2_SONAME_ERROR)
            or failed.filesystem != prepared | blocker | outputs
            or any(not (work / name).read_bytes().startswith(b'\x7fELF') for name in linked)
            or retained_file_metadata(work, static | blocked) != static | blocked):
        raise h.HarnessError('bzip2 shared build must complete both ELF outputs before the blocked SONAME link fails')

    pic = retained_file_metadata(work, objects)
    before_retry = retained_file_metadata(work, linked)
    marker.unlink()
    link.rmdir()
    retried = step('bzip2-shared-link-retry', driver)
    expected = prepared | outputs | {link_key: {'mode': 0o777, 'type': 'symlink', 'target': 'libbz2.so.1.0.8'}}
    after_retry = retained_file_metadata(work, linked)
    if (retried.stdout or retried.filesystem != expected
            or any(after_retry[name]['mtime_ns'] <= before_retry[name]['mtime_ns'] for name in linked)
            or retained_file_metadata(work, static | pic) != static | pic):
        raise h.HarnessError('bzip2 shared retry must relink and restore its SONAME without recompiling the PIC objects')

    smoke = step('bzip2-shared-smoke', ['/bin/sh', '-c', BZIP2_SHARED_SMOKE], 10)
    if (not validate_smoke(smoke, os.fsencode(link) + b'\nshared bzip2 input\n')
            or smoke.filesystem != expected
            or retained_file_metadata(work, static | pic | after_retry) != static | pic | after_retry):
        raise h.HarnessError('bzip2 shared executable must load the local library and match the static compressor')
    return {'preserved_static': static, 'preserved_pic': pic, 'linked_before_retry': before_retry,
            'linked_after_retry': after_retry, 'soname': str(link.relative_to(work))}


BZIP2_RECOVERY_PROFILE = 'bzip2-1.0.8-parallel-fifo'
BZIP2_RECOVERED_SAMPLE = {
    'rec00001sample2.bz2': '55423b99bd0b3874e05e4a1f4f2cdf07d92778da4ad514fae762cac5135b1904',
    'rec00002sample2.bz2': '20d09f2e0e2b00ee04dd7245260023d1e30454462cb42c0fd82c787ff3bba66a',
}
BZIP2_RECOVERY_DIAGNOSTIC = (
    b'bzip2recover 1.0.8: extracts blocks from damaged .bz2 files.\n'
    b'./bzip2recover: searching for block boundaries ...\n'
    b'   block 1 runs from 80 to 544887\n'
    b'   block 2 runs from 544936 to 589771\n'
    b'./bzip2recover: splitting into blocks\n'
    b"   writing block 1 to \x60rec00001sample2.bz2' ...\n"
    b"   writing block 2 to \x60rec00002sample2.bz2' ...\n"
    b'./bzip2recover: finished\n'
)


def bzip2_recovery_tool_refresh(step, work, files, command):
    target = 'bzip2recover'
    products = (target, target + '.o')
    originals = ('bzip2', 'libbz2.a', 'sample2.bz2', 'sample2.ref')
    before = retained_file_metadata(work, (*originals, *(path.name for path in work.glob('*.o'))))
    target_command = [*command[:-1], target]
    built = step('bzip2-recovery-tool-build', target_command)
    added = {f'work/{name}': built.filesystem.get(f'work/{name}', {}) for name in products}
    if (any(entry.get('type') != 'file' or not base64.b64decode(entry['content']).startswith(b'\x7fELF')
            for entry in added.values()) or not added[f'work/{target}']['mode'] & 0o111
            or built.filesystem != files | added or retained_file_metadata(work, before) != before):
        raise h.HarnessError('building bzip2recover must preserve the compressor and release sample')

    witness = {}
    recovery = {'output': target, 'preserve': originals}
    errors = recover_missing_output(step, work, built.filesystem, recovery, target_command, witness)
    if errors:
        raise h.HarnessError(errors[0])
    kept = retained_file_metadata(work, (*before, *products))
    recovered = step('bzip2-recovery-tool-run', ['./bzip2recover', 'sample2.bz2'], 10)
    streams = {f'work/{name}': recovered.filesystem.get(f'work/{name}', {})
               for name in BZIP2_RECOVERED_SAMPLE}
    if (any(streams[f'work/{name}'].get('sha256') != digest
            or streams[f'work/{name}'].get('type') != 'file'
            for name, digest in BZIP2_RECOVERED_SAMPLE.items())
            or recovered.filesystem != built.filesystem | streams):
        raise h.HarnessError('bzip2recover must write exactly the two pinned release sample streams')
    decoded = step('bzip2-recovery-tool-decode', ['./bzip2', '-dc', *BZIP2_RECOVERED_SAMPLE], 10)
    if not validate_smoke(decoded, (work / 'sample2.ref').read_bytes()) or decoded.filesystem != recovered.filesystem:
        raise h.HarnessError('both recovered streams must decode to the original release sample')
    after = kept | retained_file_metadata(work, BZIP2_RECOVERED_SAMPLE)
    noop = step('bzip2-recovery-tool-noop', [*command, target])
    if (noop.filesystem != recovered.filesystem or retained_file_metadata(work, after) != after
            or {name: after[name] for name in before} != before):
        raise h.HarnessError('bzip2 recovery and the subsequent no-op must retain the build and recovered streams')
    return {'refresh': witness, 'recovered_streams': BZIP2_RECOVERED_SAMPLE, 'preserved': after}


XXHASH_IGNORE_MISSING_STDOUT = (
    b'@MAKE@ -C tests test_cli_ignore_missing\n'
    b'@MAKE@ -C .. xxhsum\n'
    b"make[2]: 'xxhsum' is up to date.\n"
    b'cp ../xxhsum .\n'
    b'/bin/bash ./cli-ignore-missing.sh\n'
    b'./Makefile: OK\n'
    b"./.test.xxh:1: Could not open or read './.test.makefile': No such file or directory.\n"
    b'1 listed file could not be read\n'
    b'Makefile: OK\n'
    b'./.test.xxh: no file was verified\n'
    b'OK\n'
)
XXHASH_IGNORE_MISSING_STDERR = (
    b'+ ./xxhsum ./Makefile\n'
    b'+ ./xxhsum --check ./.test.xxh\n'
    b'+ cp Makefile .test.makefile\n'
    b'+ ./xxhsum ./.test.makefile\n'
    b'+ rm ./.test.makefile\n'
    b'+ ./xxhsum --check ./.test.xxh\n'
    b'+ cp Makefile .test.makefile\n'
    b'+ ./xxhsum Makefile ./.test.makefile\n'
    b'+ rm ./.test.makefile\n'
    b'+ ./xxhsum --check --ignore-missing ./.test.xxh\n'
    b'+ cp Makefile .test.makefile\n'
    b'+ ./xxhsum ./.test.makefile\n'
    b'+ rm ./.test.makefile\n'
    b'+ ./xxhsum --check --ignore-missing ./.test.xxh\n'
    b'+ rm ./.test.xxh\n'
    b'+ echo OK\n'
)


def xxhash_ignore_missing(step, work, files, command):
    copied = 'work/tests/xxhsum'
    if copied in files:
        raise h.HarnessError('xxHash checksum test requires an unused CLI copy path')
    original = ('xxhsum', *(str(path.relative_to(work)) for path in work.rglob('*.o')))
    before = retained_file_metadata(work, original)
    verified = step('xxhash-ignore-missing', [*command[:-1], 'SHELL=/bin/bash', 'test-cli-ignore-missing'])
    if (verified.filesystem != files | {copied: files['work/xxhsum']}
            or retained_file_metadata(work, original) != before):
        raise h.HarnessError('xxHash checksum test must retain the build and clean up its temporary files')
    copy_metadata = retained_file_metadata(work, ('tests/xxhsum',))
    noop = step('xxhash-ignore-missing-noop', command)
    if (noop.filesystem != verified.filesystem
            or retained_file_metadata(work, (*original, 'tests/xxhsum')) != before | copy_metadata):
        raise h.HarnessError('xxHash no-op must preserve the original CLI and test copy')
    return {'cli_copy': verified.filesystem[copied]['sha256'], 'preserved_build': before, 'preserved_copy': copy_metadata}


def blocked_install(step, work, files, install_command, retained):
    # zlib installs libraries and metadata first. A file at the empty header
    # directory makes the ignored mkdir and the subsequent copy both fail.
    name = 'stage/usr/include'
    blocker = work / name
    if blocker.resolve(strict=True) != work.resolve(strict=True) / name:
        raise h.HarnessError('blocked installation requires a real staged include directory')
    blocker.rmdir()
    with blocker.open('xb') as stream:
        stream.write(b'preserve this installation blocker\n')
    before = retained | retained_file_metadata(work, [name])
    expected = files.copy()
    for header in ('zlib.h', 'zconf.h'):
        if expected.pop(f'work/{name}/{header}', None) is None:
            raise h.HarnessError('blocked installation requires the original staged headers')
    expected.update(h.snapshot({'work/' + name: blocker}))
    failed = step('failed-install', install_command, expected_status=2)
    after = retained_file_metadata(work, before)
    if failed.filesystem != expected or after != before:
        raise h.HarnessError('failed install changed the blocker, partial payload or retained files')
    blocker.unlink()
    return {'path': name, 'before': before[name], 'after': after[name]}


def staged_reinstall(step, work, files, removed, install_command, *, retry_build=None,
                     marker_name='stage/usr/lib/.integration-keep'):
    stage = work / 'stage'
    if stage.resolve(strict=True) != work.resolve(strict=True) / 'stage' or not stage.is_dir():
        raise h.HarnessError('staged uninstall requires a real disposable stage directory')
    prefix = 'work/stage/'
    installed = {name for name, entry in files.items()
                 if name.startswith(prefix) and entry['type'] != 'directory'}
    if installed != {prefix + str(safe_name(name)) for name in removed}:
        raise h.HarnessError('staged uninstall needs the exact installed payload')

    marker = work / marker_name
    with marker.open('xb') as stream:
        stream.write(b'preserve the unowned staged file\n')
    with_marker = files | h.snapshot({'work/' + marker_name: marker})
    without_payload = {name: entry for name, entry in with_marker.items() if name not in installed}
    retained = {name.removeprefix('work/') for name, entry in without_payload.items()
                if name.startswith('work/') and entry['type'] == 'file'}
    before = retained_file_metadata(work, retained)

    uninstalled = step('uninstall', [*install_command[:-1], 'uninstall'])
    if uninstalled.filesystem != without_payload or retained_file_metadata(work, retained) != before:
        raise h.HarnessError('staged uninstall changed files beyond the installed payload')
    witness = {'removed_and_restored': sorted(removed), 'physically_retained': sorted(retained)}
    if retry_build is not None:
        witness['blocker'] = blocked_install(step, work, with_marker, install_command, before)
    reinstalled = step('reinstall', install_command)
    if reinstalled.filesystem != with_marker or retained_file_metadata(work, retained) != before:
        raise h.HarnessError('staged reinstall did not reproduce the installed payload')
    if retry_build is not None:
        # 'install' always copies files. Run 'all' to check a genuine no-op.
        names = {name.removeprefix('work/') for name, entry in with_marker.items()
                 if name.startswith('work/') and entry['type'] in ('file', 'symlink')}
        recovered = retained_file_metadata(work, names, allow_symlinks=True)
        noop = step('reinstall-noop', retry_build)
        after = retained_file_metadata(work, names, allow_symlinks=True)
        if noop.filesystem != with_marker or after != recovered:
            raise h.HarnessError('no-op modified the recovered build or staged files')
        witness['reinstalled_payload'] = {name: recovered['stage/' + name] for name in sorted(removed)}
        witness['noop_payload'] = {name: after['stage/' + name] for name in sorted(removed)}
    marker.unlink()
    return witness


GZIP_STAGE_SMOKE = MANIFEST.parent / 'gzip-staged.py'
GZIP_STAGE_SMOKE_STDOUT = (b'gzip 1.14\nos-byte=255\n'
                           b'gunzip, zcat, uncompress: gzip staged integration witness\n')
GZIP_REMOVAL_TRACE = b'+ cd stage/usr/local/bin\n+ rm -f uncompress\n+ case remove-installed-links in\n'
GZIP_INSTALL_TRACE = (GZIP_REMOVAL_TRACE + b'+ cd stage/usr/local/bin\n+ rm -f uncompress\n'
                      b'+ case install-exec-hook in\n+ ln gunzip uncompress\n')
GZIP_STAGE_BIN = 'usr/local/bin'
GZIP_STAGE_MAN = 'usr/local/share/man/man1'
GZIP_COMMANDS = ('gzip', 'gunzip', 'gzexe', 'uncompress', 'zcat', 'zcmp', 'zdiff', 'zegrep',
                 'zfgrep', 'zforce', 'zgrep', 'zless', 'zmore', 'znew')
GZIP_MANPAGES = ('gunzip.1', 'gzexe.1', 'gzip.1', 'zcat.1', 'zcmp.1', 'zdiff.1',
                 'zforce.1', 'zgrep.1', 'zless.1', 'zmore.1', 'znew.1')


def gzip_stage_payload():
    return {**{f'{GZIP_STAGE_BIN}/{name}': 0o755 for name in GZIP_COMMANDS},
            **{f'{GZIP_STAGE_MAN}/{name}': 0o644 for name in GZIP_MANPAGES}}


def check_gzip_install(before, after, payload):
    stage = 'work/stage'
    staged = {name: entry for name, entry in after.items() if name == stage or name.startswith(stage + '/')}
    keys = {f'{stage}/{name}' for name in payload}
    directories = {str(parent) for name in keys for parent in PurePosixPath(name).parents
                   if parent.is_relative_to(stage)}
    if staged.keys() != keys | directories or any(staged[name]['type'] != 'directory' for name in directories):
        raise h.HarnessError('GNU gzip did not install the exact staged layout')
    if before != {name: entry for name, entry in after.items() if name not in staged}:
        raise h.HarnessError('GNU gzip install changed the build outside its stage')
    for name, mode in payload.items():
        basename = PurePosixPath(name).name
        source = 'gunzip' if basename == 'uncompress' else basename
        entry = staged[f'{stage}/{name}']
        if (entry['type'] != 'file' or entry['mode'] != mode
                or entry['sha256'] != before.get('work/' + source, {}).get('sha256')):
            raise h.HarnessError('unexpected installed GNU gzip bytes or mode: ' + name)
    hardlinks = [f'{stage}/{GZIP_STAGE_BIN}/{name}' for name in ('gunzip', 'uncompress')]
    if any(staged[name].get('hardlinks') != hardlinks for name in hardlinks):
        raise h.HarnessError('installed uncompress does not link to gunzip')


def staged_gzip_commands(step, work, files, command, smoke_command, watched):
    install = [*command[:-1], 'DESTDIR=stage', 'install']
    outputs = retained_file_metadata(work, watched)
    payload = gzip_stage_payload()
    installed = step('install', install)
    check_gzip_install(files, installed.filesystem, payload)
    smoke = step('installed-gzip-smoke', smoke_command, 10)
    if smoke.filesystem != installed.filesystem:
        raise h.HarnessError('GNU gzip smoke changed the installed tree')
    witness = staged_reinstall(step, work, installed.filesystem, payload, install,
                               marker_name=f'stage/{GZIP_STAGE_BIN}/.integration-keep')
    reinstalled_smoke = step('reinstalled-gzip-smoke', smoke_command, 10)
    if reinstalled_smoke.filesystem != installed.filesystem or retained_file_metadata(work, watched) != outputs:
        raise h.HarnessError('GNU gzip smoke changed reinstalled or retained files')
    return witness


CONSUMER_FILES = ('consumer/check.o', 'consumer/check.d', 'consumer/check')
CONSUMER_SOURCES = ('consumer/Makefile', 'consumer/check.c', 'stage/usr/include/zlib.h',
                    'stage/usr/include/zconf.h')
CONSUMER_ARCHIVE = 'stage/usr/lib/libz.a'
SHARED_CONSUMER_LIBRARY = 'stage/usr/lib/libz.so.1.3.2'
CONSUMER_INPUTS = (*CONSUMER_SOURCES, CONSUMER_ARCHIVE)
CONSUMER_FRESH = b'header=1.3.2\narchive=1.3.2\ncrc32=cbf43926\n'
CONSUMER_REBUILT = b'header=1.3.2-rmake\narchive=1.3.2-rmake\ncrc32=cbf43926\n'
SHARED_CONSUMER_FRESH = b'header=1.3.2\nshared=1.3.2\nstaged=yes\ncrc32=cbf43926\n'
SHARED_CONSUMER_RETAINED = b'header=1.3.2\nshared=1.3.2-rmake\nstaged=yes\ncrc32=cbf43926\n'
SHARED_CONSUMER_REBUILT = b'header=1.3.2-rmake\nshared=1.3.2-rmake\nstaged=yes\ncrc32=cbf43926\n'


def staged_consumer(step, work, files, command, *, previous=None, shared=False):
    """Build against installed files. Only the generated check.d declares headers."""
    library = SHARED_CONSUMER_LIBRARY if shared else CONSUMER_ARCHIVE
    input_files = (*CONSUMER_SOURCES, library) if shared else CONSUMER_INPUTS
    if any(files.get('work/' + name, {}).get('type') != 'file' for name in input_files):
        raise h.HarnessError('consumer requires regular source and staged inputs')
    if previous is None and any('work/' + name in files for name in CONSUMER_FILES):
        raise h.HarnessError('consumer requires a fresh output directory')
    inputs = retained_file_metadata(work, input_files)
    if previous is not None:
        if retained_file_metadata(work, CONSUMER_FILES) != previous['outputs']:
            raise h.HarnessError('upstream rebuild or reinstall modified the existing consumer')
        # The retained client keeps its compiled header version across reinstall.
        retained = step('consumer-retained', ['./consumer/check'], 10)
        if retained.filesystem != files:
            raise h.HarnessError('running the retained consumer changed the workspace')

    label = 'consumer-fresh' if previous is None else 'consumer-rebuild'
    built = step(label, command, 30)
    expected = files.copy()
    for name in CONSUMER_FILES:
        key = 'work/' + name
        item = built.filesystem.get(key, {})
        if item.get('type') != 'file':
            raise h.HarnessError('missing regular consumer output: ' + name)
        expected[key] = item
    if built.filesystem != expected:
        raise h.HarnessError('consumer build changed files beyond its outputs')
    dependencies = (work / 'consumer/check.d').read_bytes().replace(b'\\\n', b' ').split()
    if dependencies != [b'check.o:', b'check.c', b'../stage/usr/include/zlib.h',
                        b'../stage/usr/include/zconf.h']:
        raise h.HarnessError('consumer dependencies must name both staged headers')
    executable = work / 'consumer/check'
    if not executable.stat().st_mode & 0o111 or not executable.read_bytes().startswith(b'\x7fELF'):
        raise h.HarnessError('consumer did not produce an executable')
    outputs = retained_file_metadata(work, CONSUMER_FILES)
    hashes = {name: expected['work/' + name]['sha256']
              for name in ('consumer/check.o', 'consumer/check', library)}
    if previous is not None:
        if any(digest == previous['sha256'][name] for name, digest in hashes.items()):
            kind = 'shared library' if shared else 'archive'
            raise h.HarnessError(f'consumer rebuild did not replace the {kind}, object and executable')
        if any(metadata['mtime_ns'] <= previous['outputs'][name]['mtime_ns']
               for name, metadata in outputs.items()):
            raise h.HarnessError('consumer rebuild did not refresh its outputs')

    tested = step(label + '-run', ['./consumer/check'], 10)
    if tested.filesystem != expected:
        raise h.HarnessError('running the consumer changed the workspace')
    if previous is not None:
        noop = step('consumer-noop', command, 30)
        if noop.filesystem != expected:
            raise h.HarnessError('consumer no-op changed the workspace')
    retained_files = inputs | outputs
    if retained_file_metadata(work, retained_files) != retained_files:
        raise h.HarnessError('consumer modified retained inputs or rewrote completed outputs')
    return {'command': command, 'outputs': outputs, 'sha256': hashes}


SDK_INSTALL = ('DESTDIR=stage', 'install-binPROGRAMS', 'install-includeHEADERS')
SDK_BINARY = 'stage/usr/local/bin/make'
SDK_HEADER = 'stage/usr/local/include/gnumake.h'
SDK_OUTPUTS = ('sdk-module/sdk_probe.o', 'sdk-module/sdk_probe.d', 'sdk-module/sdk_probe.so')
SDK_BUILD_STDOUT = b'compile sdk_probe.o\nlink sdk_probe.so\n'
SDK_SMOKE_STDOUT = b'SDK=[installed-sdk:module]\nLOADED=[sdk_probe.so]\n'


def refresh_sdk_header(step, work, expected, command, build, load_args, staged, retained):
    source_name = 'src/gnumake.h'
    source = work / source_name
    guard = b'#endif  /* _GNUMAKE_H_ */\n'
    original = source.read_bytes()
    if original.count(guard) != 1:
        raise h.HarnessError('GNU Make SDK refresh requires the pinned public header guard')
    source.write_bytes(original.replace(guard, b'#define RMAKE_SDK_REFRESH_SUFFIX ":refreshed-header"\n\n' + guard))
    source_snapshot = h.snapshot({'work/' + source_name: source})
    header_key = 'work/' + SDK_HEADER
    target = dict(source_snapshot['work/' + source_name], mode=0o644)
    refreshed_tree = expected | source_snapshot | {header_key: target}
    preserve = {name: metadata for name, metadata in retained.items() if name != SDK_HEADER}
    preserve |= retained_file_metadata(work, ('make', 'src/version.o', source_name))

    installed = step('sdk-refresh-header', [*command[:-1], 'DESTDIR=stage', 'install-includeHEADERS'])
    header = retained_file_metadata(work, (SDK_HEADER,))[SDK_HEADER]
    if (installed.filesystem != refreshed_tree or retained_file_metadata(work, preserve) != preserve
            or header['mtime_ns'] <= max(retained[name]['mtime_ns'] for name in SDK_OUTPUTS)):
        raise h.HarnessError('GNU Make SDK refresh must stage the newer header without rebuilding the module')
    preserve[SDK_HEADER] = header

    query = step('sdk-refresh-query', [*build, '-q', 'sdk_probe.so'], expected_status=1)
    old_module = step('sdk-retained-load', [staged, *load_args], 30)
    if (query.filesystem != refreshed_tree or old_module.filesystem != refreshed_tree
            or retained_file_metadata(work, preserve) != preserve):
        raise h.HarnessError('GNU Make SDK refresh query or retained load changed the workspace')

    rebuilt = step('sdk-refresh-build', [*build, 'sdk_probe.so'])
    products = {name: rebuilt.filesystem.get('work/' + name, {}) for name in SDK_OUTPUTS}
    module_outputs = retained_file_metadata(work, SDK_OUTPUTS)
    if (any(entry.get('type') != 'file' for entry in products.values())
            or any(module_outputs[name]['mtime_ns'] <= retained[name]['mtime_ns'] for name in SDK_OUTPUTS)
            or products[SDK_OUTPUTS[1]] != expected['work/' + SDK_OUTPUTS[1]]
            or any(products[name]['sha256'] == expected['work/' + name]['sha256']
                   for name in (SDK_OUTPUTS[0], SDK_OUTPUTS[2]))
            or rebuilt.filesystem != refreshed_tree | {'work/' + name: entry for name, entry in products.items()}):
        raise h.HarnessError('GNU Make SDK refresh must recompile and relink against the staged dependency')
    preserve |= module_outputs
    for label, args in (
        ('sdk-refreshed-staged-load', [staged, *load_args]),
        ('sdk-refreshed-driver-load', [command[0], *load_args]),
        ('sdk-refresh-noop', build),
    ):
        checked = step(label, args, 30)
        if checked.filesystem != rebuilt.filesystem or retained_file_metadata(work, preserve) != preserve:
            raise h.HarnessError(label + ': changed the refreshed GNU Make SDK build')
    return {'header': header, 'header_sha256': target['sha256'],
            'module_sha256': products[SDK_OUTPUTS[-1]]['sha256'], 'module_outputs': module_outputs}


def staged_sdk_module(step, work, files, command, compiler, *, refresh=False):
    sdk_outputs = {f'work/{SDK_BINARY}': ('work/make', 0o755),
                   f'work/{SDK_HEADER}': ('work/src/gnumake.h', 0o644)}
    directories = {str(parent) for name in sdk_outputs for parent in PurePosixPath(name).parents
                   if parent.is_relative_to('work/stage')}
    if any(name in files for name in directories | sdk_outputs.keys()):
        raise h.HarnessError('GNU Make SDK requires a clean stage')
    if refresh:
        # Separate the independent install goals while keeping the FIFO profile.
        executable = step('sdk-install-executable', [*command[:-1], *SDK_INSTALL[:2]])
        binary = f'work/{SDK_BINARY}'
        bin_directories = {name: {'type': 'directory', 'mode': 0o755}
                           for name in directories if PurePosixPath(binary).is_relative_to(name)}
        if executable.filesystem != files | bin_directories | {binary: dict(files['work/make'], mode=0o755)}:
            raise h.HarnessError('GNU Make program install must stage only the executable')
        install = [SDK_INSTALL[0], SDK_INSTALL[2]]
    else:
        install = SDK_INSTALL
    installed = step('sdk-install', [*command[:-1], *install])
    expected = files.copy()
    for name in directories:
        item = installed.filesystem.get(name, {})
        if item.get('type') != 'directory':
            raise h.HarnessError('missing GNU Make SDK directory: ' + name)
        expected[name] = item
    for name, (source, mode) in sdk_outputs.items():
        expected[name] = dict(files[source], mode=mode)
    if installed.filesystem != expected:
        raise h.HarnessError('GNU Make SDK install changed paths outside the executable and header')

    build_args = [arg for arg in command[1:-1] if arg.startswith(('-j', '--jobserver-style=', '--output-sync='))]
    cc = 'CC=' + shlex.quote(str(compiler)).replace('$', '$$')
    build = [command[0], *build_args, '-rR', '-s', '--no-print-directory', '-C', 'sdk-module', cc]
    built = step('sdk-build', build)
    for name in SDK_OUTPUTS:
        item = built.filesystem.get('work/' + name, {})
        if item.get('type') != 'file':
            raise h.HarnessError('missing GNU Make SDK module output: ' + name)
        expected['work/' + name] = item
    if built.filesystem != expected:
        raise h.HarnessError('GNU Make SDK module build changed paths outside its three outputs')
    dependency = (work / SDK_OUTPUTS[1]).read_bytes().replace(b'\\\n', b'').split()
    header = b'../' + os.fsencode(SDK_HEADER)
    if dependency != [b'sdk_probe.o:', b'sdk_probe.c', header, header + b':']:
        raise h.HarnessError('GNU Make module dependency does not name the staged SDK header')

    load_args = [*build[1:], '-f', 'Load.mk']
    staged = str(work / SDK_BINARY)
    retained = retained_file_metadata(work, (SDK_BINARY, SDK_HEADER, *SDK_OUTPUTS))
    for label, args in (('sdk-noop', build), ('sdk-staged-load', [staged, *load_args]),
                        ('sdk-driver-load', [command[0], *load_args])):
        value = step(label, args, 30)
        if value.filesystem != expected or retained_file_metadata(work, retained) != retained:
            raise h.HarnessError(label + ': modified the GNU Make SDK, module or build tree')
    witness = {'installed_executable_sha256': expected['work/' + SDK_BINARY]['sha256'],
               'header_sha256': expected['work/' + SDK_HEADER]['sha256'],
               'module_sha256': expected['work/' + SDK_OUTPUTS[-1]]['sha256'],
               'retained_files': retained, 'load_drivers': [staged, command[0]]}
    if refresh:
        witness['refresh'] = refresh_sdk_header(step, work, expected, command, build, load_args, staged, retained)
    return witness


def xxhash_staged_sdk_retry(step, work, files, command):
    if any('work/' + name in files for name in ('libxxhash.pc', 'libxxhash.a', 'stage', 'sdk-client')):
        raise h.HarnessError('xxHash SDK install requires fresh build and stage paths')
    cli = retained_file_metadata(work, ('xxhsum', *(path.name for path in work.glob('*.o'))))
    blocker_name = 'stage/usr/lib/pkgconfig/libxxhash.pc'
    blocker = work / blocker_name
    stage = work / 'stage'
    blocker.mkdir(parents=True)
    for directory in (stage, stage / 'usr', stage / 'usr/lib', blocker.parent):
        directory.chmod(0o755)
    marker = blocker / 'keep'
    marker.write_bytes(b'owned xxHash pkg-config obstruction\n')
    marker_metadata = retained_file_metadata(work, (blocker_name + '/keep',))
    prepared = files | h.snapshot({'work/stage': stage})

    template = files['work/libxxhash.pc.in']
    metadata = base64.b64decode(template['content'])
    substitutions = {b'@PREFIX@': b'/usr', b'@EXECPREFIX@': b'${prefix}',
                     b'@INCLUDEDIR@': b'${prefix}/include',
                     b'@LIBDIR@': b'${exec_prefix}/lib', b'@VERSION@': b'0.8.3'}
    for token, value in substitutions.items():
        metadata = metadata.replace(token, value)
    pc = dict(template, mode=0o644, size=len(metadata), sha256=hashlib.sha256(metadata).hexdigest(),
              content=base64.b64encode(metadata).decode('ascii'))

    install = [*command[:-1], '-s', 'DESTDIR=stage', 'PREFIX=/usr']
    failed = step('xxhash-sdk-install-failed',
                  [*install, '-k', 'install_libxxhash.pc', 'install_libxxhash.a', 'install_libxxhash.includes'],
                  expected_status=2)
    archive = failed.filesystem.get('work/libxxhash.a', {})
    if archive.get('type') != 'file' or not base64.b64decode(archive['content']).startswith(b'!<arch>\n'):
        raise h.HarnessError('xxHash keep-going install did not build the static archive')
    payload = {'work/libxxhash.pc': pc, 'work/libxxhash.a': archive,
               'work/stage/usr/lib/libxxhash.a': dict(archive, mode=0o644),
               'work/stage/usr/include': {'type': 'directory', 'mode': 0o755}}
    for name in ('xxhash.h', 'xxh3.h'):
        payload['work/stage/usr/include/' + name] = dict(files['work/' + name], mode=0o644)
    error = (f"install: cannot overwrite directory '{blocker_name}' with non-directory\n"
             'make: *** [Makefile:642: install_libxxhash.pc] Error 1\n').encode('ascii')
    if (failed.stdout != b'creating pkgconfig\nInstalling pkgconfig\nInstalling libxxhash.a\n'
            or failed.stderr != error or failed.filesystem != prepared | payload
            or retained_file_metadata(work, cli | marker_metadata) != cli | marker_metadata):
        raise h.HarnessError('failed xxHash SDK install must stage its archive and headers and preserve existing files')

    installed = [name.removeprefix('work/') for name, entry in payload.items() if entry['type'] == 'file']
    retained = cli | retained_file_metadata(work, installed)
    marker.unlink()
    blocker.rmdir()
    expected = prepared | payload | {'work/' + blocker_name: pc}
    del expected['work/' + blocker_name + '/keep']
    retry = step('xxhash-sdk-install-retry', [*install, 'install_libxxhash.pc'])
    if (not validate_smoke(retry, b'Installing pkgconfig\n') or retry.filesystem != expected
            or retained_file_metadata(work, retained) != retained):
        raise h.HarnessError('xxHash SDK retry must install only its generated pkg-config file')

    client_dir = work / 'sdk-client'
    client_dir.mkdir()
    (client_dir / 'Makefile').write_text(
        '.PHONY: check\n'
        'check: client\n'
        '\t./client\n'
        'client: check.c ../stage/usr/include/xxhash.h ../stage/usr/lib/libxxhash.a\n'
        '\t$(CC) $(CFLAGS) $(LDFLAGS) -I../stage/usr/include check.c ../stage/usr/lib/libxxhash.a -o $@\n')
    (client_dir / 'check.c').write_text(
        '#include <stdio.h>\n'
        '#include <xxhash.h>\n'
        'int main(void) {\n'
        '    printf("%u %u\\n", XXH_VERSION_NUMBER, XXH_versionNumber());\n'
        '    return 0;\n'
        '}\n')
    expected |= h.snapshot({'work/sdk-client': client_dir})
    retained |= retained_file_metadata(work, (blocker_name, 'sdk-client/Makefile', 'sdk-client/check.c'))
    checked = step('xxhash-sdk-client', [*command[:-1], '-s', '-rR', '-C', 'sdk-client', 'check'], 30)
    executable = checked.filesystem.get('work/sdk-client/client', {})
    if (not validate_smoke(checked, b'803 803\n') or executable.get('type') != 'file'
            or not executable['mode'] & 0o111 or not base64.b64decode(executable['content']).startswith(b'\x7fELF')
            or checked.filesystem != expected | {'work/sdk-client/client': executable}
            or retained_file_metadata(work, retained) != retained):
        raise h.HarnessError('client must build and run against the installed xxHash SDK')
    return {'preserved': retained, 'installed_metadata_sha256': pc['sha256'], 'client_sha256': executable['sha256']}


XXHASH_SHARED_CLIENT = MANIFEST.parent / 'xxhash-shared-client'
XXHASH_SHARED_STDOUT = b'xxHash shared SDK 803 803 02cc5d05\n'


def xxhash_shared_sdk_retry(step, work, files, command):
    versioned = 'libxxhash.so.0.8.3'
    soname = 'libxxhash.so.0'
    linker = 'libxxhash.so'
    libdir = 'stage/usr/lib/'
    client_dir = work / 'sdk-shared-client'
    fresh = (versioned, soname, linker, *(libdir + name for name in (versioned, soname, linker)), client_dir.name)
    if any('work/' + name in files for name in fresh):
        raise h.HarnessError('xxHash shared SDK requires unused library and client paths')

    protected_names = {'xxhsum', 'libxxhash.a', 'libxxhash.pc'}
    protected_names.update(name.removeprefix('work/') for name, entry in files.items()
                           if name.startswith('work/') and entry['type'] == 'file'
                           and (name.startswith(('work/stage/', 'work/sdk-client/')) or name.endswith('.o')))
    protected = retained_file_metadata(work, protected_names)
    blocked_link = work / libdir / linker
    blocker = blocked_link / versioned
    blocker.mkdir(parents=True)
    marker = blocker / 'keep'
    marker.write_bytes(b'owned xxHash shared linker alias obstruction\n')
    obstacle = h.snapshot({'work/' + libdir + linker: blocked_link})
    marked = retained_file_metadata(work, (str(marker.relative_to(work)),))

    # Let the upstream shared target add its own -fPIC and -shared flags.
    shared_make = [arg for arg in command[:-1] if not arg.startswith(('CFLAGS=', 'LDFLAGS='))]
    install = [*shared_make, '-s', 'DESTDIR=stage', 'PREFIX=/usr', 'install_libxxhash']
    failed = step('xxhash-shared-install-failed', install, expected_status=2)
    library = failed.filesystem.get('work/' + versioned, {})
    if library.get('type') != 'file' or not base64.b64decode(library['content']).startswith(b'\x7fELF'):
        raise h.HarnessError('xxHash shared install must build the versioned ELF library')
    link = {'type': 'symlink', 'mode': 0o777, 'target': versioned}
    installed = dict(library, mode=0o755)
    partial = {'work/' + versioned: library, 'work/' + soname: link, 'work/' + linker: link,
               'work/' + libdir + versioned: installed, 'work/' + libdir + soname: link}
    error = (b'ln: stage/usr/lib/libxxhash.so/libxxhash.so.0.8.3: cannot overwrite directory\n'
             b'make: *** [Makefile:629: install_libxxhash] Error 1\n')
    if (failed.stdout != b'Installing libxxhash\n' or failed.stderr != error
            or failed.filesystem != files | obstacle | partial
            or retained_file_metadata(work, protected | marked) != protected | marked):
        raise h.HarnessError('blocked xxHash link must preserve the staged SDK and publish the versioned library and SONAME')

    built = retained_file_metadata(work, (versioned, soname, linker), allow_symlinks=True)
    marker.unlink()
    blocker.rmdir()
    blocked_link.rmdir()
    retry = step('xxhash-shared-install-retry', install)
    expected = files | partial | {'work/' + libdir + linker: link}
    if (not validate_smoke(retry, b'Installing libxxhash\n') or retry.filesystem != expected
            or retained_file_metadata(work, protected | built, allow_symlinks=True) != protected | built):
        raise h.HarnessError('xxHash shared install retry must restore the linker alias without rebuilding the library')

    client_dir.mkdir()
    for name in ('Makefile', 'check.c'):
        (client_dir / name).write_bytes((XXHASH_SHARED_CLIENT / name).read_bytes())
    expected |= h.snapshot({'work/' + client_dir.name: client_dir})
    preserved = protected | built | retained_file_metadata(
        work, (libdir + versioned, libdir + soname, libdir + linker,
               client_dir.name + '/Makefile', client_dir.name + '/check.c'), allow_symlinks=True)
    client_make = [*command[:-1], '-s', '-C', client_dir.name]
    checked = step('xxhash-shared-client', [*client_make, 'check'], 30)
    client = client_dir.name + '/client'
    executable = checked.filesystem.get('work/' + client, {})
    if (not validate_smoke(checked, XXHASH_SHARED_STDOUT) or executable.get('type') != 'file'
            or not executable['mode'] & 0o111 or checked.filesystem != expected | {'work/' + client: executable}
            or retained_file_metadata(work, preserved, allow_symlinks=True) != preserved):
        raise h.HarnessError('xxHash client must load the staged SONAME and retain the complete SDK')
    preserved |= retained_file_metadata(work, (client,))

    noop = step('xxhash-shared-noop', [*client_make, 'client'])
    if (not validate_smoke(noop, b'') or noop.filesystem != checked.filesystem
            or retained_file_metadata(work, preserved, allow_symlinks=True) != preserved):
        raise h.HarnessError('xxHash shared client no-op must retain the package, build and executable')
    return {'installed_library_sha256': installed['sha256'], 'soname': soname,
            'linker_alias': linker, 'client_sha256': executable['sha256'], 'retained': preserved}


def rebuilt_header(project, original):
    change = project.get('header_rebuild')
    if change is None:
        return original + b'\n/* rmake independent integration freshness control */\n'
    before = bytes.fromhex(change['before_hex'])
    after = bytes.fromhex(change['after_hex'])
    if not before or before == after or original.count(before) != 1:
        raise h.HarnessError('declared header rebuild needs exactly one changed source fragment')
    return original.replace(before, after, 1)


def persist_part(directory, label, value):
    record = integration_records.persist(directory, label, value)
    record['bundle_path'] = Path(record['path']).relative_to(directory.parent).as_posix()
    return record


def build_snapshot_limits(project):
    limits = project.get('snapshot', {})
    ceilings = {'max_files': 8192, 'max_total_bytes': 48 * 1024 * 1024}
    if not isinstance(limits, dict) or any(
            name not in ceilings or type(value) is not int or not 0 < value <= ceilings[name]
            for name, value in limits.items()):
        raise h.HarnessError('invalid build snapshot limits')
    return limits


PATCH_CONFIG_LOG_SITE = b'{ printf "%s\\n" "$as_me:${as_lineno-$LINENO}: creating $ac_file" >&5'
PATCH_CONFIG_LOG_ADDITION = (
    b'\n## ---------------------- ##\n'
    b'## Running config.status. ##\n'
    b'## ---------------------- ##\n'
    b'\nThis file was extended by GNU patch config.status 2.8, which was\n'
    b'generated by GNU Autoconf 2.72.  Invocation command line was\n\n'
    b'  CONFIG_FILES    = \n  CONFIG_HEADERS  = \n'
    b'  CONFIG_LINKS    = \n  CONFIG_COMMANDS = \n'
    b'  $ ./config.status config.h\n\n'
    b'on @HOST@\n\nconfig.status:@LINE@: creating config.h\n'
)


def recover_patch_header(step, project, work, fresh, edited, command):
    configuration = ('config.status', 'Makefile', 'lib/Makefile', 'src/Makefile', 'tests/Makefile')
    outputs = ('config.h', 'stamp-h1', *project['watched'])
    retained = retained_file_metadata(work, configuration)
    edited_metadata = retained_file_metadata(work, outputs)
    header = work / 'config.h'

    # Compiler-dependent configure output can shift the header logger's line.
    script = (work / 'config.status').read_bytes().split(b'\n')
    sites = [number for number, line in enumerate(script, 1) if line.strip() == PATCH_CONFIG_LOG_SITE]
    if len(sites) != 1:
        raise h.HarnessError('generated Patch config.status must contain one header log site')
    transcript = PATCH_CONFIG_LOG_ADDITION.replace(b'@HOST@', os.fsencode(platform.node()))
    transcript = transcript.replace(b'@LINE@', str(sites[0]).encode('ascii'))
    previous = edited['work/config.log']
    log = base64.b64decode(previous['content']) + transcript
    expected = fresh | {'work/config.log': dict(previous, size=len(log), sha256=hashlib.sha256(log).hexdigest(),
                                               content=base64.b64encode(log).decode('ascii'))}
    header.unlink()
    restored = step('recover-config-header', command)
    recovered_metadata = retained_file_metadata(work, outputs)
    if restored.filesystem != expected or retained_file_metadata(work, configuration) != retained:
        raise h.HarnessError('config header recovery did not reproduce the original configured build')
    if any(recovered_metadata[name]['mtime_ns'] <= edited_metadata[name]['mtime_ns'] for name in outputs):
        raise h.HarnessError('config header recovery did not regenerate the header, stamp and watched outputs')

    noop = step('config-recovery-noop', command)
    smoke = step('config-recovery-smoke', project['smoke'], 10)
    expected_smoke = bytes.fromhex(project['header_rebuild']['fresh_smoke_stdout_hex'])
    if (noop.filesystem != expected or smoke.filesystem != expected
            or not validate_smoke(smoke, expected_smoke)
            or retained_file_metadata(work, configuration) != retained
            or retained_file_metadata(work, outputs) != recovered_metadata):
        raise h.HarnessError('recovered Patch build or executable check changed on a no-op')
    return {'preserved_configuration': retained, 'edited_outputs': edited_metadata,
            'recovered_outputs': recovered_metadata, 'post_recovery_log_sha256': hashlib.sha256(log).hexdigest()}


PATCH_STRIP_ERROR = (
    b'controlled strip failure after copy\n'
    b'make[4]: *** [Makefile:1665: install-binPROGRAMS] Error 1\n'
    b'make[3]: *** [Makefile:1843: install-am] Error 2\n'
    b'make[2]: *** [Makefile:1798: install-recursive] Error 1\n'
    b'make[1]: *** [Makefile:2104: install] Error 2\n'
    b'make: *** [Makefile:2115: install-strip] Error 2\n'
)


def patch_install_strip_retry(step, project, work, baseline, noop_baseline, command):
    files = baseline.filesystem
    if 'work/stage' in files:
        raise h.HarnessError('Patch install-strip requires an unused stage')
    program = 'stage/usr/local/bin/patch'
    manual = 'stage/usr/local/share/man/man1/patch.1'
    original = dict(files['work/src/patch'], mode=0o755)
    payload = {'work/' + program: original, 'work/' + manual: dict(files['work/patch.man'], mode=0o644)}
    directories = {str(parent): {'type': 'directory', 'mode': 0o755}
                   for name in payload for parent in PurePosixPath(name).parents
                   if parent.is_relative_to('work/stage')}
    build = set(project['watched']) | {'patch.man'}
    build.update(name.removeprefix('work/') for name, entry in files.items()
                 if name.startswith('work/') and name.endswith('.o') and entry['type'] == 'file')
    source = retained_file_metadata(work, build)
    install = [*command[:-1], '-s', f'DESTDIR={work / "stage"}']
    staged = step('patch-strip-install-original', [*install, 'install'])
    if (staged.stderr or staged.filesystem != files | directories | payload
            or retained_file_metadata(work, source) != source):
        raise h.HarnessError('Patch install must stage its original executable and manual')

    marker = (work / program).with_name('keep')
    marker.write_bytes(b'unowned Patch binary directory file\n')
    wrapper = work / '.rmake-failing-strip'
    with wrapper.open('x', encoding='ascii') as script:
        script.write('#!/bin/sh\n'
                     'test "$#" -eq 1 && test -f "$1" && cmp -s -- patch "$1" || exit 3\n'
                     'printf "%s\\n" "controlled strip failure after copy" >&2\n'
                     'exit 1\n')
    wrapper.chmod(0o755)
    witnesses = (str(marker.relative_to(work)), wrapper.name)
    before = source | retained_file_metadata(work, witnesses + (program, manual))
    expected = staged.filesystem | h.snapshot({'work/' + name: work / name for name in witnesses})

    failed = step('patch-strip-failed', [*install, f'STRIP={wrapper}', 'install-strip'], expected_status=2)
    if (failed.stderr != PATCH_STRIP_ERROR or failed.filesystem != expected
            or retained_file_metadata(work, before) != before):
        raise h.HarnessError('failed Patch strip must preserve the staged package and clean up its temporary file')

    retry = step('patch-strip-retry', [*install, 'STRIP=' + PATCH_STRIP, 'install-strip'])
    product = retry.filesystem.get('work/' + program, {})
    preserved = source | {name: before[name] for name in witnesses}
    if (retry.stderr or product.get('type') != 'file' or product['mode'] != 0o755
            or product['size'] >= original['size'] or retry.filesystem != expected | {'work/' + program: product}
            or retained_file_metadata(work, preserved) != preserved):
        raise h.HarnessError('Patch install-strip retry must change only the staged executable bytes')
    after = preserved | retained_file_metadata(work, (program, manual))

    smoke = list(project['smoke'])
    smoke[-1] = ('test ! -e .rmake-strip-expected\n'
                 "trap 'rm -f -- .rmake-strip-expected' EXIT\n"
                 f'{PATCH_STRIP} -o .rmake-strip-expected src/patch\n'
                 f'cmp -s -- .rmake-strip-expected {program}\n'
                 + smoke[-1].replace('./src/patch', './' + program))
    checked = step('patch-strip-smoke', smoke, 10)
    if (not validate_smoke(checked, baseline.stdout) or checked.filesystem != retry.filesystem
            or retained_file_metadata(work, after) != after):
        raise h.HarnessError('installed Patch must match independent strip output and apply the test diff')

    noop = step('patch-strip-build-noop', command)
    if (noop.stdout != noop_baseline.stdout or noop.stderr != noop_baseline.stderr
            or noop.filesystem != retry.filesystem or retained_file_metadata(work, after) != after):
        raise h.HarnessError('Patch build no-op must preserve the source build and staged release')
    return {'original_sha256': original['sha256'], 'stripped_sha256': product['sha256'],
            'original_bytes': original['size'], 'stripped_bytes': product['size'],
            'staging_before_strip': {name: before[name] for name in (program, manual)},
            'staging_after_retry': {name: after[name] for name in (program, manual)},
            'retained_build': source}


BZIP2_STAGE_COPIES = {
    'bin/bzip2': 'bzip2', 'bin/bunzip2': 'bzip2', 'bin/bzcat': 'bzip2', 'bin/bzip2recover': 'bzip2recover',
    'bin/bzgrep': 'bzgrep', 'bin/bzmore': 'bzmore', 'bin/bzdiff': 'bzdiff',
    'include/bzlib.h': 'bzlib.h', 'lib/libbz2.a': 'libbz2.a',
    'man/man1/bzip2.1': 'bzip2.1', 'man/man1/bzgrep.1': 'bzgrep.1',
    'man/man1/bzmore.1': 'bzmore.1', 'man/man1/bzdiff.1': 'bzdiff.1',
}
BZIP2_STAGE_ALIASES = {'bzegrep': 'bzgrep', 'bzfgrep': 'bzgrep', 'bzless': 'bzmore', 'bzcmp': 'bzdiff'}
BZIP2_INSTALLED_SMOKE = (
    'test ! -e .rmake-bzip2-package-input && test ! -e .rmake-bzip2-package-input.bz2\n'
    'trap \'rm -f -- .rmake-bzip2-package-input .rmake-bzip2-package-input.bz2\' EXIT\n'
    'printf "%s\\n" "[stage] bzip2 payload" > .rmake-bzip2-package-input\n'
    './stage/bin/bzip2 -c .rmake-bzip2-package-input > .rmake-bzip2-package-input.bz2\n'
    './stage/bin/bunzip2 -c .rmake-bzip2-package-input.bz2 | cmp - .rmake-bzip2-package-input\n'
    './stage/bin/bzcat .rmake-bzip2-package-input.bz2\n'
    'FGREP="grep -F" ./stage/bin/bzfgrep -x "[stage] bzip2 payload" .rmake-bzip2-package-input.bz2\n'
    './stage/bin/bzcmp -s .rmake-bzip2-package-input.bz2 .rmake-bzip2-package-input\n'
)


def bzip2_staged_install_retry(step, work, files, command, watched):
    recovery_tool = ('bzip2recover', 'bzip2recover.o')
    if any('work/' + name in files for name in ('stage', *recovery_tool)):
        raise h.HarnessError('bzip2 install requires a fresh stage and unbuilt recovery tool')
    stage = work / 'stage'
    blocker = stage / 'man/man1/bzcmp.1'
    blocker.mkdir(parents=True)
    marker = blocker / 'keep'
    marker.write_bytes(b'owned bzip2 manual obstruction\n')
    unrelated = blocker.with_name('keep')
    unrelated.write_bytes(b'unowned bzip2 manual directory file\n')
    unrelated_name, marker_name, blocker_name = (str(path.relative_to(work)) for path in (unrelated, marker, blocker))
    preserved_names = set(watched) | {path.name for path in work.glob('*.o')} | {unrelated_name}
    retained = retained_file_metadata(work, preserved_names)
    blocked = h.snapshot({'work/' + blocker_name: blocker})
    before = retained | retained_file_metadata(work, (marker_name,))

    install = [*command[:-1], '-s', 'PREFIX=' + shlex.quote(str(stage)), 'install']
    failed = step('bzip2-stage-install-failed', install, expected_status=2)
    built = {'work/' + name: failed.filesystem.get('work/' + name, {}) for name in recovery_tool}
    if any(entry.get('type') != 'file' or not base64.b64decode(entry['content']).startswith(b'\x7fELF')
           for entry in built.values()) or not built['work/bzip2recover']['mode'] & 0o111:
        raise h.HarnessError('bzip2 install did not build the recovery tool')
    inputs = files | built
    payload = {'work/stage/' + name: dict(inputs['work/' + source], mode=0o755 if name.startswith('bin/') else 0o644)
               for name, source in BZIP2_STAGE_COPIES.items()}
    for name, source in BZIP2_STAGE_ALIASES.items():
        payload['work/stage/bin/' + name] = {'type': 'symlink', 'mode': 0o777, 'target': str(stage / 'bin' / source)}
        text = f'.so man1/{source}.1\n'.encode('ascii')
        payload[f'work/stage/man/man1/{name}.1'] = {'type': 'file', 'mode': 0o644, 'size': len(text),
                                                   'sha256': hashlib.sha256(text).hexdigest(),
                                                   'content': base64.b64encode(text).decode('ascii')}
    directories = {str(parent): {'type': 'directory', 'mode': 0o755}
                   for name in payload for parent in PurePosixPath(name).parents
                   if parent.is_relative_to('work/stage')}
    expected = inputs | directories | payload | h.snapshot({'work/' + unrelated_name: unrelated})
    diagnostic = failed.stderr.splitlines()
    if (failed.stdout or len(diagnostic) != 2
            or not diagnostic[0].endswith(os.fsencode(blocker) + b': Is a directory')
            or diagnostic[1] != b'make: *** [Makefile:109: install] Error 2'
            or failed.filesystem != expected | blocked or retained_file_metadata(work, before) != before):
        raise h.HarnessError('bzip2 staged install must reach the last manual alias and preserve earlier files')

    retained |= retained_file_metadata(work, recovery_tool)
    marker.unlink()
    blocker.rmdir()
    retried = step('bzip2-stage-install-retry', install)
    if (not validate_smoke(retried, b'') or retried.filesystem != expected
            or retained_file_metadata(work, retained) != retained):
        raise h.HarnessError('bzip2 staged install retry must complete the original package and preserve the build')

    installed = retained | retained_file_metadata(work, [name.removeprefix('work/') for name, entry in payload.items()
                                                        if entry['type'] == 'file'])
    smoke = step('bzip2-stage-installed-smoke', ['/bin/sh', '-ec', BZIP2_INSTALLED_SMOKE], 10)
    noop = step('bzip2-stage-build-noop', [*command[:-1], '-s', 'bzip2', 'bzip2recover'])
    if (not validate_smoke(smoke, b'[stage] bzip2 payload\n[stage] bzip2 payload\n')
            or not validate_smoke(noop, b'') or smoke.filesystem != expected or noop.filesystem != expected
            or retained_file_metadata(work, installed) != installed):
        raise h.HarnessError('installed bzip2 commands and build no-op must preserve the package and build')
    return {'installed': sorted(payload), 'recovered_manual': blocker_name, 'retained_build': retained}


LUA_PACKAGE_FILES = {
    'bin/lua': 'src/lua', 'bin/luac': 'src/luac',
    'include/lua.h': 'src/lua.h', 'include/luaconf.h': 'src/luaconf.h',
    'include/lualib.h': 'src/lualib.h', 'include/lauxlib.h': 'src/lauxlib.h', 'include/lua.hpp': 'src/lua.hpp',
    'lib/liblua.a': 'src/liblua.a', 'man/man1/lua.1': 'doc/lua.1', 'man/man1/luac.1': 'doc/luac.1',
}
LUA_PACKAGE_DIRS = ('work/stage/share/lua/5.4', 'work/stage/lib/lua/5.4')
LUA_PACKAGE_SOURCE = 'stage/share/lua/5.4/rmake_stage.lua'
LUA_PACKAGE_CHUNK = 'stage/share/lua/5.4/rmake_stage.luac'
LUA_PACKAGE_LOAD = [
    './stage/bin/lua', '-E', '-e',
    'package.path = "stage/share/lua/5.4/?.luac"; package.cpath = ""; '
    'local m = require("rmake_stage"); table.sort(m.values); '
    'io.write(_VERSION, "|", m.message, "|", table.concat(m.values, ","), "\\n")',
]
LUA_PACKAGE_MIXED = (b'Lua 5.4-rmake.9  Copyright (C) 1994-2026 Lua.org, PUC-Rio\n'
                     b'Lua 5.4|installed package|1,2,3\n')
LUA_PACKAGE_REFRESHED = b'Lua 5.4-rmake|installed package|1,2,3\n'


def lua_package_files(files):
    return {'work/stage/' + name: dict(files['work/' + source], mode=0o755 if name.startswith('bin/') else 0o644)
            for name, source in LUA_PACKAGE_FILES.items()}


def check_lua_archive_age(step, work, files, command):
    # The project supplies "ar rcsD" as AR. The built-in member recipe
    # expands AR and ARFLAGS separately, so give it the same operation once.
    local = [word for word in command[:-1] if not word.startswith('AR=')]
    local += ['-C', 'src', 'AR=ar', 'ARFLAGS=rcsD', '-W', 'liblua.a']
    # The upstream archive rule expands AR alone. Keep its flags in AR when
    # comparing the built-in recipe with the project's own two-object build.
    search = [*command[:-1], '-f', 'src/Makefile', 'VPATH=src', 'BASE_O=src/lapi.o src/lcode.o',
              'ARFLAGS=', '-n']
    assumed = [*search, '-W', 'liblua.a']
    # A newer object makes the archive recipe necessary after a member lookup,
    # unless -o or a prior goal already completed that archive.
    changed = [*search, 'GPATH=src', '-W', 'src/lcode.o']
    member = b'ar rcsD  src/liblua.a src/lapi.o\n'
    goals = ['liblua.a(lapi.o)', 'liblua.a']
    retained = retained_file_metadata(
        work, ('src/liblua.a', 'src/lapi.o', 'src/lcode.o', 'src/lua.o', 'src/lua', 'src/luac'))
    commands = {}
    for label, args, status, output in (
        ('lua-archive-assumed-query', [*local, '-q', 'lua'], 1, b''),
        ('lua-archive-member-plan', [*local, '-n', 'liblua.a(lapi.o)', 'lua'], 0, b'ar rcsD liblua.a lapi.o\n'),
        ('lua-archive-vpath-plan', [*assumed, *goals], 0,
         b'ar rcsD  liblua.a src/lapi.o\nar rcsD liblua.a src/lapi.o src/lcode.o\nranlib liblua.a\n'),
        ('lua-archive-gpath-plan', [*assumed, 'GPATH=src', *goals], 0, member),
        ('lua-archive-gpath-rebuild', [*changed, '-W', 'liblua.a', *goals], 0,
         member + b'ar rcsD src/liblua.a src/lapi.o src/lcode.o\nranlib src/liblua.a\n'),
        ('lua-archive-gpath-old', [*changed, '-o', 'liblua.a', *goals], 0, member),
        ('lua-archive-gpath-cached', [*changed, '-W', 'liblua.a', 'liblua.a', *goals], 0, member),
    ):
        commands[label] = args
        result = step(label, args, expected_status=status)
        if result.stdout != output or result.stderr:
            raise h.HarnessError(label + ': unexpected archive update or interpreter link')
        if result.filesystem != files or retained_file_metadata(work, retained) != retained:
            raise h.HarnessError(label + ': archive query or dry-run changed the Lua build')
    return {'commands': commands, 'retained': retained}


def stage_stock_lua(step, work, files, command):
    if 'work/stage' in files:
        raise h.HarnessError('stock Lua install requires a fresh stage')
    payload = lua_package_files(files)
    directories = set(LUA_PACKAGE_DIRS)
    directories.update(str(parent) for name in (*payload, *LUA_PACKAGE_DIRS) for parent in PurePosixPath(name).parents
                       if parent.is_relative_to('work/stage'))
    stage = payload | {name: {'type': 'directory', 'mode': 0o755} for name in directories}
    stock = step('lua-stage-stock', [*command[:-1], 'INSTALL_TOP=../stage', 'install'])
    if not validate_smoke(stock, b'') or stock.filesystem != files | stage:
        raise h.HarnessError('stock Lua install must stage exactly the SDK and interpreter package')

    module = work / LUA_PACKAGE_SOURCE
    module.write_bytes(b"return {message = 'installed package', values = {3, 1, 2}}\n")
    stage |= h.snapshot({'work/' + LUA_PACKAGE_SOURCE: module})
    paths = (*('stage/' + name for name in LUA_PACKAGE_FILES), LUA_PACKAGE_SOURCE)
    return {'files': stage, 'retained': retained_file_metadata(work, paths)}


def refresh_staged_lua(step, work, files, command, watched, stock):
    prefix = 'work/stage'
    if ({name: entry for name, entry in files.items() if name == prefix or name.startswith(prefix + '/')}
            != stock['files'] or retained_file_metadata(work, stock['retained']) != stock['retained']):
        raise h.HarnessError('rebuilt Lua must preserve the stock installed package')
    payload = lua_package_files(files)
    for name in ('work/stage/bin/lua', 'work/stage/bin/luac'):
        if payload[name]['sha256'] == stock['files'][name]['sha256']:
            raise h.HarnessError('Lua package refresh requires rebuilt interpreter and compiler bytes')
    build = set(watched) | {str(path.relative_to(work)) for path in (work / 'src').glob('*.o')}
    preserved = retained_file_metadata(work, build)
    preserved.update({LUA_PACKAGE_SOURCE: stock['retained'][LUA_PACKAGE_SOURCE]})

    install = [*command[:-1], 'INSTALL_TOP=../stage']
    compiler = step('lua-stage-install-luac', [*install, 'TO_BIN=luac', 'install'])
    lua = 'stage/bin/lua'
    luac = 'stage/bin/luac'
    mixed = files | payload | {'work/' + lua: stock['files']['work/' + lua]}
    original_lua = preserved | {lua: stock['retained'][lua]}
    if (not validate_smoke(compiler, b'') or compiler.filesystem != mixed
            or retained_file_metadata(work, original_lua) != original_lua):
        raise h.HarnessError('selective Lua compiler install must retain the stock interpreter and user module')
    mixed_products = original_lua | retained_file_metadata(work, ('stage/' + name for name in LUA_PACKAGE_FILES))

    mixed_script = (shlex.join(['./' + luac, '-s', '-o', LUA_PACKAGE_CHUNK, LUA_PACKAGE_SOURCE]) + '\n'
                    + shlex.join(['./' + luac, '-v']) + '\n' + shlex.join(LUA_PACKAGE_LOAD))
    compiled = step('lua-stage-mixed-load', ['/bin/sh', '-ec', mixed_script], 10)
    chunk_key = 'work/' + LUA_PACKAGE_CHUNK
    chunk = compiled.filesystem.get(chunk_key, {})
    if (not validate_smoke(compiled, LUA_PACKAGE_MIXED) or chunk.get('type') != 'file'
            or not base64.b64decode(chunk['content']).startswith(b'\x1bLua')
            or compiled.filesystem != mixed | {chunk_key: chunk}
            or retained_file_metadata(work, mixed_products) != mixed_products):
        raise h.HarnessError('stock installed Lua must load the refreshed installed compiler chunk')

    preserve_after_compile = preserved | retained_file_metadata(work, (luac, LUA_PACKAGE_CHUNK))
    interpreter = step('lua-stage-install-lua', [*install, 'TO_BIN=lua', 'install'])
    expected = files | payload | {chunk_key: chunk}
    if (not validate_smoke(interpreter, b'') or interpreter.filesystem != expected
            or retained_file_metadata(work, preserve_after_compile) != preserve_after_compile):
        raise h.HarnessError('selective Lua interpreter install must retain the staged compiler and its chunk')
    refreshed = preserve_after_compile | retained_file_metadata(work, ('stage/' + name for name in LUA_PACKAGE_FILES))

    smoke = step('lua-stage-refreshed-load', LUA_PACKAGE_LOAD, 10)
    noop = step('lua-stage-build-noop', command)
    if (not validate_smoke(smoke, LUA_PACKAGE_REFRESHED) or not validate_smoke(noop, b'')
            or smoke.filesystem != expected or noop.filesystem != expected
            or retained_file_metadata(work, refreshed) != refreshed):
        raise h.HarnessError('refreshed installed Lua must run the retained chunk and preserve the complete package')
    return {'stock_interpreter': stock['retained'][lua], 'refreshed_interpreter': refreshed[lua],
            'retained_compiler': refreshed[luac], 'chunk_sha256': chunk['sha256'],
            'preserved_package': refreshed}


GZIP_ALIAS_BIN = 'alias-stage/usr/local/bin'
GZIP_ALIAS_COMMANDS = ('gzip', 'gunzip', 'gzexe', 'zcat', 'zcmp', 'zdiff', 'zegrep',
                       'zfgrep', 'zforce', 'zgrep', 'zless', 'zmore', 'znew')
GZIP_ALIAS_TRACE = (
    b'+ cd alias-stage/usr/local/bin\n'
    b'+ rm -f uncompress\n'
    b'+ case remove-installed-links in\n'
    b'+ cd alias-stage/usr/local/bin\n'
    b'+ rm -f uncompress\n'
    b'+ case install-exec-hook in\n'
    b'+ ln gunzip uncompress\n'
)
GZIP_ALIAS_FALLBACK_TRACE = GZIP_ALIAS_TRACE + b'controlled gzip hard-link rejection\n+ ln -s gunzip uncompress\n'
GZIP_ALIAS_SMOKE = (
    'test ! -e .rmake-gzip-alias-frame\n'
    'trap \'rm -f -- .rmake-gzip-alias-frame\' EXIT\n'
    'PATH="$PWD/alias-stage/usr/local/bin:$PATH"; export PATH\n'
    'test "$(command -v gzip)" = "$PWD/alias-stage/usr/local/bin/gzip"\n'
    'printf "%s\\n" "installed gzip alias" | gzip -n -c > .rmake-gzip-alias-frame\n'
    'od -An -t u1 -j 9 -N 1 .rmake-gzip-alias-frame | tr -d " "\n'
    'uncompress -c -- .rmake-gzip-alias-frame\n'
)
GZIP_ALIAS_OUTPUT = b'255\ninstalled gzip alias\n'


def gzip_installed_alias_fallback(step, work, files, command, noop_baseline, watched, search_path):
    if any('work/' + path in files for path in ('alias-stage', 'alias-tools')):
        raise h.HarnessError('gzip alias install requires fresh staging and tool directories')
    program = GZIP_ALIAS_BIN + '/gunzip'
    alias = GZIP_ALIAS_BIN + '/uncompress'
    program_key, alias_key = 'work/' + program, 'work/' + alias
    commands = {GZIP_ALIAS_BIN + '/' + name: dict(files['work/' + name], mode=0o755) for name in GZIP_ALIAS_COMMANDS}
    hardlink = dict(commands[program], hardlinks=[program_key, alias_key])
    directories = {str(parent): {'type': 'directory', 'mode': 0o755}
                   for parent in PurePosixPath(program_key).parents if parent.is_relative_to('work/alias-stage')}
    expected_install = files | directories | {'work/' + path: entry for path, entry in commands.items()}
    expected_install |= {program_key: hardlink, alias_key: hardlink}
    build = set(watched) | {path.name for path in work.glob('*.o')}
    original = retained_file_metadata(work, build)

    install = [*command[:-1], '-s', 'DESTDIR=alias-stage']
    staged = step('gzip-alias-install-exec', [*install, 'install-exec'])
    if (staged.stderr != GZIP_ALIAS_TRACE or staged.filesystem != expected_install
            or retained_file_metadata(work, original) != original):
        raise h.HarnessError('gzip install-exec must stage its commands and hard-linked uncompress')

    def gunzip_links():
        receipt = (work / program).stat()
        # Adding or removing the hard link updates ctime on the retained inode.
        return (receipt.st_dev, receipt.st_ino, receipt.st_mtime_ns), receipt.st_nlink

    identity, initial_links = gunzip_links()
    tool = work / 'alias-tools/ln'
    tool.parent.mkdir()
    tool.write_text('#!/bin/sh\n'
                    'if test "$#" -eq 2 && test "$1" = gunzip && test "$2" = uncompress; then\n'
                    '    test -f gunzip && test ! -e uncompress || exit 3\n'
                    '    printf "%s\\n" "controlled gzip hard-link rejection" >&2\n'
                    '    exit 1\n'
                    'fi\n'
                    'exec /usr/bin/ln "$@"\n')
    tool.chmod(0o755)
    expected_install |= h.snapshot({'work/alias-tools': tool.parent})
    preserved = original | retained_file_metadata(work, (commands.keys() - {program}) | {'alias-tools/ln'})
    expected_fallback = expected_install | {
        program_key: commands[program],
        alias_key: {'type': 'symlink', 'mode': 0o777, 'target': 'gunzip'},
    }

    fallback = step('gzip-alias-link-fallback', [*install, f'PATH={tool.parent}:{search_path}', 'install-exec-hook'])
    if (fallback.stdout or fallback.stderr != GZIP_ALIAS_FALLBACK_TRACE or initial_links != 2
            or fallback.filesystem != expected_fallback or gunzip_links() != (identity, 1)
            or retained_file_metadata(work, preserved) != preserved):
        raise h.HarnessError('gzip hook must fall back to a symbolic link while retaining the installed gunzip')
    smoke_command = ['/bin/sh', '-ec', GZIP_ALIAS_SMOKE]
    smoke = step('gzip-alias-fallback-smoke', smoke_command, 10)
    if (not validate_smoke(smoke, GZIP_ALIAS_OUTPUT) or smoke.filesystem != expected_fallback
            or gunzip_links() != (identity, 1) or retained_file_metadata(work, preserved) != preserved):
        raise h.HarnessError('installed gzip symbolic alias must decompress with the staged program')

    restored = step('gzip-alias-link-retry', [*install, 'install-exec-hook'])
    if (restored.stdout or restored.stderr != GZIP_ALIAS_TRACE or restored.filesystem != expected_install
            or gunzip_links() != (identity, 2) or retained_file_metadata(work, preserved) != preserved):
        raise h.HarnessError('gzip hook retry must restore the hard link on the original gunzip inode')
    final = preserved | retained_file_metadata(work, (program, alias))
    smoke = step('gzip-alias-restored-smoke', smoke_command, 10)
    noop = step('gzip-alias-build-noop', command)
    if (not validate_smoke(smoke, GZIP_ALIAS_OUTPUT) or smoke.filesystem != expected_install
            or noop.stdout != noop_baseline.stdout or noop.stderr != noop_baseline.stderr
            or noop.filesystem != expected_install or retained_file_metadata(work, final) != final):
        raise h.HarnessError('restored gzip alias and build no-op must preserve the installed commands')
    return {'gunzip_device': identity[0], 'gunzip_inode': identity[1], 'gunzip_mtime_ns': identity[2],
            'link_counts': [initial_links, 1, 2], 'retained_files': final}


MINIZIP_DIRECTORY = 'contrib/minizip'
MINIZIP_OBJECTS = ('ioapi.o', 'miniunz.o', 'minizip.o', 'unzip.o', 'zip.o')
MINIZIP_PAYLOAD = b'bundled MiniZip payload\n'
MINIZIP_SMOKE = (
    'mkdir .rmake-minizip-user\n'
    'cd .rmake-minizip-user\n'
    'printf "%s\\n" "bundled MiniZip payload" > payload.txt\n'
    'touch -t 200001010000 payload.txt\n'
    '../contrib/minizip/minizip packaged payload.txt\n'
    'mv payload.txt original.txt\n'
    '../contrib/minizip/miniunz -l packaged.zip\n'
    '../contrib/minizip/miniunz packaged.zip\n'
    'cmp -s original.txt payload.txt\n'
    'printf "%s\\n" "extracted payload matches"\n'
)


def minizip_link_retry(step, work, files, command, watched):
    partial_outputs = tuple(f'{MINIZIP_DIRECTORY}/{name}' for name in (*MINIZIP_OBJECTS, 'miniunz'))
    zip_name = f'{MINIZIP_DIRECTORY}/minizip'
    if any('work/' + name in files for name in (*partial_outputs, zip_name, '.rmake-minizip-user')):
        raise h.HarnessError('MiniZip retry needs unused build outputs and a fresh archive workspace')
    blocker = work / zip_name
    blocker.mkdir()
    marker = blocker / 'keep'
    marker.write_bytes(b'owned MiniZip output obstruction\n')
    # Make must try the recipe even though a directory occupies the output name.
    os.utime(blocker, ns=(SOURCE_TIME,) * 2)
    marker_name = str(marker.relative_to(work))
    blocked = h.snapshot({'work/' + zip_name: blocker})
    build = set(watched) | {path.name for path in work.glob('*.o')}
    original = retained_file_metadata(work, build)
    before = original | retained_file_metadata(work, (marker_name,))

    make = [*command[:-1], '-C', MINIZIP_DIRECTORY]
    failed = step('minizip-link-failed', [*make, '-k', 'all'], expected_status=2)
    partial = {'work/' + name: failed.filesystem.get('work/' + name, {}) for name in partial_outputs}
    diagnostics = failed.stderr.splitlines()
    if (failed.stdout or not any(line.endswith(b': cannot open output file minizip: Is a directory')
                                 for line in diagnostics)
            or diagnostics[-2:] != [b'make: *** [Makefile:20: minizip] Error 1',
                                    b"make: Target 'all' not remade because of errors."]
            or any(entry.get('type') != 'file' or not base64.b64decode(entry['content']).startswith(b'\x7fELF')
                   for entry in partial.values())
            or not partial[f'work/{MINIZIP_DIRECTORY}/miniunz']['mode'] & 0o111
            or failed.filesystem != files | blocked | partial
            or retained_file_metadata(work, before) != before):
        raise h.HarnessError('failed MiniZip link must retain its objects, independent extractor and zlib build')

    retained = original | retained_file_metadata(work, partial_outputs)
    marker.unlink()
    blocker.rmdir()
    retry = step('minizip-link-retry', [*make, 'all'])
    zipped = retry.filesystem.get('work/' + zip_name, {})
    if (not validate_smoke(retry, b'') or zipped.get('type') != 'file' or not zipped['mode'] & 0o111
            or not base64.b64decode(zipped['content']).startswith(b'\x7fELF')
            or retry.filesystem != files | partial | {'work/' + zip_name: zipped}
            or retained_file_metadata(work, retained) != retained):
        raise h.HarnessError('MiniZip retry must link just the archiver and preserve the completed build')
    retained |= retained_file_metadata(work, (zip_name,))

    smoke = step('minizip-archive-smoke', ['/bin/sh', '-ec', MINIZIP_SMOKE], 10)
    user_dir = 'work/.rmake-minizip-user'
    archive_key = user_dir + '/packaged.zip'
    archive = smoke.filesystem.get(archive_key, {})
    payload = {'type': 'file', 'mode': 0o644, 'size': len(MINIZIP_PAYLOAD),
               'sha256': hashlib.sha256(MINIZIP_PAYLOAD).hexdigest(),
               'content': base64.b64encode(MINIZIP_PAYLOAD).decode('ascii')}
    expected = retry.filesystem | {user_dir: {'type': 'directory', 'mode': 0o755}, archive_key: archive,
                                   user_dir + '/original.txt': payload, user_dir + '/payload.txt': payload}
    if (not successful(smoke) or smoke.stderr or b'01-01-00  00:00' not in smoke.stdout
            or not smoke.stdout.endswith(b'extracted payload matches\n') or archive.get('type') != 'file'
            or smoke.filesystem != expected or retained_file_metadata(work, retained) != retained):
        raise h.HarnessError('MiniZip and MiniUnz must create, list and extract the original archive payload')
    try:
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(archive['content']))) as generated:
            entries = generated.infolist()
            if (len(entries) != 1 or entries[0].filename != 'payload.txt'
                    or entries[0].date_time != (2000, 1, 1, 0, 0, 0)
                    or entries[0].compress_type != zipfile.ZIP_DEFLATED
                    or entries[0].file_size != len(MINIZIP_PAYLOAD)
                    or generated.read(entries[0]) != MINIZIP_PAYLOAD):
                raise h.HarnessError('generated MiniZip archive differs from the independent package input')
    except zipfile.BadZipFile as error:
        raise h.HarnessError('generated MiniZip archive cannot be read') from error

    preserved = retained | retained_file_metadata(
        work, ('.rmake-minizip-user/original.txt', '.rmake-minizip-user/payload.txt', '.rmake-minizip-user/packaged.zip'))
    noop = step('minizip-build-noop', [*make, 'all'])
    if (not validate_smoke(noop, b'') or noop.filesystem != expected
            or retained_file_metadata(work, preserved) != preserved):
        raise h.HarnessError('MiniZip build no-op must preserve its tools, archive and extracted file')
    return {'archive_sha256': archive['sha256'], 'retained_build': retained, 'preserved_outputs': preserved}


def gzip_document_matches(entry, source, mtime_ns):
    if entry.get('type') != 'file':
        return False
    compressed = base64.b64decode(entry['content'])
    if (compressed[:3] != b'\x1f\x8b\x08' or compressed[9:10] != b'\xff'
            or int.from_bytes(compressed[4:8], 'little') != mtime_ns // 1_000_000_000):
        return False
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as archive:
            return archive.read(len(source) + 1) == source
    except (EOFError, OSError, zlib.error):
        return False


def gzip_compressed_document_retry(step, work, files, command, watched):
    archive_name = 'gzip.doc.gz'
    archive_key = 'work/' + archive_name
    if archive_key in files or archive_key + '-t' in files:
        raise h.HarnessError('gzip documentation restart requires an unused compressed output')
    document = work / 'gzip.doc'
    original_document = document.read_bytes()
    build = set(watched) | {path.name for path in work.glob('*.o')}
    binary_metadata = retained_file_metadata(work, build)
    make_document = [*command[:-1], archive_name]
    generated = step('gzip-doc-generate', make_document)
    initial = generated.filesystem.get(archive_key, {})
    if (not validate_smoke(generated, b'') or not gzip_document_matches(initial, original_document, document.stat().st_mtime_ns)
            or generated.filesystem != files | {archive_key: initial}
            or retained_file_metadata(work, build) != binary_metadata):
        raise h.HarnessError('gzip must compress its shipped document with the rebuilt executable')

    retained = binary_metadata | retained_file_metadata(work, (archive_name,))
    refreshed_document = original_document + b'\nGNU gzip compressed documentation refresh.\n'
    document.write_bytes(refreshed_document)
    # gzip records the input mtime from stdin. Keep that input reproducible
    # across engines and use Make's what-if option to schedule the refresh.
    stamp = SOURCE_TIME + 1_000_000_000
    os.utime(document, ns=(stamp, stamp))
    force_document = [*command[:-1], '-W', 'gzip.doc']
    refreshed_tree = generated.filesystem | h.snapshot({'work/gzip.doc': document})
    retained |= retained_file_metadata(work, ('gzip.doc',))

    blocker = work / (archive_name + '-t')
    blocker.mkdir()
    marker = blocker / 'keep'
    marker.write_bytes(b'owned gzip document obstruction\n')
    marker_name = str(marker.relative_to(work))
    before_failure = retained | retained_file_metadata(work, (marker_name,))
    blocked = refreshed_tree | h.snapshot({archive_key + '-t': blocker})
    failed = step('gzip-doc-generation-failed', [*force_document, archive_name], expected_status=2)
    diagnostics = failed.stderr.splitlines()
    if (failed.stdout or len(diagnostics) != 2 or not diagnostics[0].endswith(b'gzip.doc.gz-t: Is a directory')
            or diagnostics[1] != b'make: *** [Makefile:2604: gzip.doc.gz] Error 1'
            or failed.filesystem != blocked or retained_file_metadata(work, before_failure) != before_failure):
        raise h.HarnessError('failed gzip document generation must preserve the current compressed document and build')

    marker.unlink()
    blocker.rmdir()
    checked = step('gzip-doc-check-retry', [*force_document, 'check-local'])
    current = checked.filesystem.get(archive_key, {})
    expected = refreshed_tree | {archive_key: current}
    metadata = retained_file_metadata(work, retained)
    unchanged = {name: witness for name, witness in retained.items() if name != archive_name}
    if (not validate_smoke(checked, b'') or not gzip_document_matches(current, refreshed_document, stamp)
            or checked.filesystem != expected
            or metadata[archive_name]['mtime_ns'] <= retained[archive_name]['mtime_ns']
            or any(metadata[name] != witness for name, witness in unchanged.items())):
        raise h.HarnessError('gzip check-local retry must refresh and verify the document without rebuilding gzip')

    query = step('gzip-doc-current-query', [*command[:-1], '-q', archive_name])
    noop = step('gzip-doc-noop', make_document)
    if (not validate_smoke(query, b'') or not validate_smoke(noop, b'') or query.filesystem != expected
            or noop.filesystem != expected or retained_file_metadata(work, metadata) != metadata):
        raise h.HarnessError('recovered gzip document must be current and unchanged by query or build')
    return {'initial_sha256': initial['sha256'], 'refreshed_sha256': current['sha256'],
            'initial_archive': retained[archive_name], 'refreshed_archive': metadata[archive_name],
            'input_mtime_ns': stamp, 'retained_build': binary_metadata}


def gnu_make_renamed_package_retry(step, project, work, files, smoke_baseline, noop_baseline, command):
    prefix = 'renamed-stage'
    if 'work/' + prefix in files:
        raise h.HarnessError('renamed GNU Make package requires a fresh stage')
    program = prefix + '/usr/local/bin/gmake'
    man_directory = prefix + '/usr/local/share/man/man1'
    manual = man_directory + '/gmake.1'
    program_key, manual_key = 'work/' + program, 'work/' + manual
    stage_root = 'work/' + prefix
    bin_dirs = {str(parent): {'type': 'directory', 'mode': 0o755}
                for parent in PurePosixPath(program_key).parents if parent.is_relative_to(stage_root)}
    man_dirs = {str(parent): {'type': 'directory', 'mode': 0o755}
                for parent in PurePosixPath(manual_key).parents if parent.is_relative_to(stage_root)}
    build = set(project['watched']) | {'doc/make.1'}
    build.update(str(path.relative_to(work)) for path in (work / 'src').glob('*.o'))
    original = retained_file_metadata(work, build)
    install = [*command[:-1], '-s', 'DESTDIR=' + prefix, 'program_transform_name=s,^,g,']

    staged = step('gnu-package-install-gmake', [*install, 'install-binPROGRAMS'])
    binary_stage = files | bin_dirs | {program_key: dict(files['work/make'], mode=0o755)}
    if (staged.stderr or staged.filesystem != binary_stage or retained_file_metadata(work, original) != original):
        raise h.HarnessError('GNU Make program install must stage only the renamed executable')

    obstructing_path = work / man_directory
    obstructing_path.parent.mkdir(parents=True)
    obstructing_path.write_bytes(b'owned GNU Make manual directory obstruction\n')
    unrelated = obstructing_path.with_name('keep')
    unrelated.write_bytes(b'unowned GNU Make manual directory file\n')
    unrelated_name = str(unrelated.relative_to(work))
    retained = original | retained_file_metadata(work, (program, unrelated_name))
    blocked = retained | retained_file_metadata(work, (man_directory,))
    without_manual = binary_stage | man_dirs | h.snapshot({'work/' + unrelated_name: unrelated})
    obstructed = without_manual | h.snapshot({'work/' + man_directory: obstructing_path})
    failed = step('gnu-package-manual-blocked', [*install, 'install-man1'], expected_status=2)
    diagnostic = failed.stderr.splitlines()
    if (len(diagnostic) != 2
            or not diagnostic[0].endswith(f"cannot create directory '{man_directory}': File exists".encode('ascii'))
            or diagnostic[1] != b'make: *** [Makefile:916: install-man1] Error 1'
            or failed.filesystem != obstructed or retained_file_metadata(work, blocked) != blocked):
        raise h.HarnessError('failed manual install must preserve the renamed executable and blocked staging directory')

    obstructing_path.unlink()
    retry = step('gnu-package-manual-retry', [*install, 'install-man1'])
    expected = without_manual | {manual_key: dict(files['work/doc/make.1'], mode=0o644)}
    if (retry.stderr or retry.filesystem != expected or retained_file_metadata(work, retained) != retained):
        raise h.HarnessError('GNU Make manual retry must install the manual under the transformed name')

    removed = step('gnu-package-uninstall-manual', [*install, 'uninstall-man'])
    if (removed.stderr or removed.filesystem != without_manual
            or retained_file_metadata(work, retained) != retained):
        raise h.HarnessError('GNU Make manual uninstall must remove only the transformed manual')
    smoke_command = list(project['smoke'])
    smoke_command[-1] = smoke_command[-1].replace('./make', './' + program)
    smoke = step('gnu-package-installed-smoke', smoke_command, 10)
    if (not validate_smoke(smoke, smoke_baseline.stdout) or smoke.filesystem != without_manual
            or retained_file_metadata(work, retained) != retained):
        raise h.HarnessError('renamed installed GNU Make must run its smoke with the manual removed')

    restored = step('gnu-package-manual-reinstall', [*install, 'install-man1'])
    if (restored.stdout != retry.stdout or restored.stderr or restored.filesystem != expected
            or retained_file_metadata(work, retained) != retained):
        raise h.HarnessError('GNU Make manual reinstall must restore the same renamed package')
    final = retained | retained_file_metadata(work, (manual,))
    noop = step('gnu-package-build-noop', command)
    if (noop.stdout != noop_baseline.stdout or noop.stderr != noop_baseline.stderr or noop.filesystem != expected
            or retained_file_metadata(work, final) != final):
        raise h.HarnessError('GNU Make build no-op must preserve the renamed package and built executable')
    return {'program': program, 'manual': manual, 'program_sha256': expected[program_key]['sha256'],
            'manual_sha256': expected[manual_key]['sha256'], 'retained_files': final}


def configuration_errors(profile, value):
    errors = []
    if value.stderr or not configuration_stdout_matches(profile, value.stdout):
        errors.append('independent configuration stream bytes')
    for name, digest in profile['output_sha256'].items():
        result = value.filesystem.get('work/' + str(safe_name(name))) or {}
        if result.get('type') != 'file' or result.get('sha256') != digest:
            errors.append('independent configuration output: ' + name)
    return errors


GZIP_TEMPLATE_MARKER = b'\n# owned gzip Makefile template remake witness\n'
GZIP_CONFIG_QUERY = (b' cd . && /bin/bash ./config.status Makefile depfiles\n'
                     b'config.status: creating Makefile\n'
                     b'config.status: executing depfiles commands\n')
GZIP_TOUCH_ERROR = b'make: touch: open: version.c: Is a directory\n'


def gzip_configure_modes(step, project, work, files, command):
    makefile = work / 'Makefile'
    template = work / 'Makefile.in'
    version = work / 'version.c'
    log = work / 'config.log'
    protected = ('config.status', 'version.h', *project['watched'])
    build_files = ('version.c', *protected)
    before = retained_file_metadata(work, build_files)
    generated_makefile = makefile.read_bytes()
    log_before = log.read_bytes()
    template.write_bytes(template.read_bytes() + GZIP_TEMPLATE_MARKER)

    queried = step('configure-query', [*command[:-1], '-q', command[-1]], expected_status=1)
    changed = {name for name in (files.keys() | queried.filesystem.keys())
               if files.get(name) != queried.filesystem.get(name)}
    log_after = log.read_bytes()
    if (queried.stdout != GZIP_CONFIG_QUERY or queried.stderr
            or changed != {'work/Makefile', 'work/Makefile.in', 'work/config.log'}
            or makefile.read_bytes() != generated_makefile + GZIP_TEMPLATE_MARKER
            or not log_after.startswith(log_before)
            or log_after[len(log_before):].count(b': creating Makefile\n') != 1
            or retained_file_metadata(work, build_files) != before):
        raise h.HarnessError('query must remake only the gzip configuration')

    planned = step('configure-dry-run', [*command[:-1], '-n', command[-1]])
    if (planned.filesystem != queried.filesystem or planned.stderr
            or not planned.stdout.startswith(b'rm -f version.c\n')
            or b' -o gzip ' not in planned.stdout or retained_file_metadata(work, build_files) != before):
        raise h.HarnessError('dry-run must plan the version and executable rebuild without writing it')

    version.unlink()
    version.mkdir()
    marker = version / 'keep'
    marker.write_bytes(b'owned gzip version obstruction\n')
    timestamp = before['version.c']['mtime_ns']
    os.utime(version, ns=(timestamp, timestamp))
    identity = version.stat()
    kept = retained_file_metadata(work, ('version.c/keep', *protected))
    obstructed = queried.filesystem | h.snapshot({'work/version.c': version})
    failed = step('configure-touch-failed', [*command[:-1], '-t', command[-1]], expected_status=2)
    after = version.stat()
    if (failed.stdout or failed.stderr != GZIP_TOUCH_ERROR or failed.filesystem != obstructed
            or not os.path.samestat(identity, after) or after.st_mtime_ns != identity.st_mtime_ns
            or retained_file_metadata(work, kept) != kept):
        raise h.HarnessError('touch must report the version obstruction without changing retained files')
    marker.unlink()
    version.rmdir()

    retry = step('configure-retry', command)
    restored = retained_file_metadata(work, build_files)
    expected_out = bytes.fromhex(project['expected_build_stdout_hex'])
    if (retry.stdout != expected_out or retry.stderr or retry.filesystem != queried.filesystem
            or any(restored[name]['mtime_ns'] <= before[name]['mtime_ns'] for name in ('version.c', 'gzip'))):
        raise h.HarnessError('normal retry must recreate the version source and gzip executable')
    warm = step('configure-warm-query', [*command[:-1], '-q', command[-1]])
    smoke = step('configure-retry-smoke', project['smoke'], 10)
    if (warm.stdout != expected_out or warm.stderr or warm.filesystem != retry.filesystem
            or not validate_smoke(smoke, bytes.fromhex(project['smoke_stdout_hex']))
            or smoke.filesystem != retry.filesystem or retained_file_metadata(work, build_files) != restored):
        raise h.HarnessError('recovered gzip build must remain unchanged through query and smoke')
    return {'build_outputs_before': before, 'retained_during_failed_touch': kept, 'build_outputs_after': restored,
            'obstruction_inode': identity.st_ino, 'remade_makefile_sha256': queried.filesystem['work/Makefile']['sha256']}


def edit_configuration(work, build):
    path = work / safe_name(build['path'])
    if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(work):
        raise h.HarnessError('configuration edits require a regular file in the workspace')
    lines = path.read_bytes().splitlines(keepends=True)
    for before, after in build['replace_lines'].items():
        old = before.encode('ascii') + b'\n'
        new = after.encode('ascii') + b'\n'
        if len(old.splitlines()) != 1 or len(new.splitlines()) != 1 or old == new or lines.count(old) != 1:
            raise h.HarnessError('configuration edit needs exactly one changed source line')
        lines[lines.index(old)] = new
    updated = b''.join(lines)
    if hashlib.sha256(updated).hexdigest() != build['sha256']:
        raise h.HarnessError('edited configuration differs from the reviewed build input')
    path.write_bytes(updated)


def makeflag_word(value):
    # MAKEFLAGS has already been expanded for export.
    return ''.join('\\' + char if char in ' \t\\' else char for char in value)


def check_patch_submakes(runtime, command, children, calls, *, recover_config=False):
    goal = command[-1]
    # Automake's recursive targets differ when installing one or both payloads.
    if goal == 'install':
        expected = (
            (1, '.', 'install-recursive'), (2, 'lib', 'install'),
            (3, 'lib', 'install-recursive'), (4, 'lib', 'install-am'),
            (5, 'lib', 'install-exec-am install-data-am'),
            (2, 'src', 'install'), (3, 'src', 'install-exec-am install-data-am'),
            (2, 'tests', 'install'), (3, 'tests', 'install-exec-am install-data-am'),
            (2, '.', 'install-am'), (3, '.', 'install-exec-am install-data-am'),
        )
    elif goal == 'uninstall':
        expected = ((1, 'lib', 'uninstall'), (2, 'lib', 'uninstall-am'),
                    (1, 'src', 'uninstall'), (1, 'tests', 'uninstall'), (1, '.', 'uninstall-am'))
    elif goal in ('all', 'install-exec'):
        recursive, local = f'{goal}-recursive', f'{goal}-am'
        expected = ((1, '.', recursive), (2, 'lib', goal), (3, 'lib', recursive),
                    (4, 'lib', local), (2, 'src', goal), (2, 'tests', goal), (2, '.', local))
        if recover_config:
            expected = ((1, '.', 'stamp-h1'), *expected)
    else:
        raise h.HarnessError('unexpected GNU Patch top-level target')
    if len(calls) != len(expected):
        raise h.HarnessError('unexpected number of GNU Patch submakes')
    assignments = [makeflag_word(arg) for arg in command[1:] if '=' in arg and not arg.startswith('-')]
    for call, (level, workdir, goal) in zip(calls, expected):
        if (call['level'], call['workdir'], call['argv'], call['binary']) != (
                str(level), workdir, goal.split(), str(children[level - 1])):
            raise h.HarnessError('unexpected GNU Patch submake driver, level, directory or arguments')
        if 'error' in call:
            raise h.HarnessError('GNU Patch jobserver: ' + call['error'])
        fifo = 'fifo:' + str(runtime / 'tmp' / f"GMfifo{call['group']}")
        if (call['jobserver']['auth'] != fifo or call['jobserver'] != calls[0]['jobserver']
                or call['group'] != calls[0]['group']):
            raise h.HarnessError('GNU Patch jobserver changed during recursion')
        # Each recursive level reverses the exported Make assignments.
        ordered = reversed(assignments) if level % 2 else assignments
        short_flags = 'ks' if '-k' in command else 's'
        flags = f'{short_flags} {command[1]} -Orecurse --jobserver-auth={makeflag_word(fifo)} --no-print-directory -- '
        if call['flags'] != flags + ' '.join(ordered):
            raise h.HarnessError('unexpected GNU Patch submake flags')


def zlib_static_uninstall_retry(step, work, files, command, watched):
    if 'work/stage' in files:
        raise h.HarnessError('static zlib install requires an unused stage')
    prefix = 'stage/usr/local/'
    payload = {prefix + name: source for name, source in {
        'include/zlib.h': 'zlib.h',
        'include/zconf.h': 'zconf.h',
        'lib/libz.a': 'libz.a',
        'lib/pkgconfig/zlib.pc': 'zlib.pc',
        'share/man/man3/zlib.3': 'zlib.3',
    }.items()}
    staged = {'work/' + name: dict(files['work/' + source], mode=0o644) for name, source in payload.items()}
    directories = {str(parent): {'type': 'directory', 'mode': 0o755}
                   for name in staged for parent in PurePosixPath(name).parents
                   if parent.is_relative_to('work/stage')}
    build = set(watched) | set(payload.values()) | {path.name for path in work.glob('*.o')}
    original = retained_file_metadata(work, build)
    install = [*command[:-1], '-s', *STAGED_INSTALL_ARGS]
    uninstall = [*install[:-1], 'uninstall']
    installed = step('zlib-static-install', install)
    stage_without_payload = files | directories
    if (not validate_smoke(installed, b'') or installed.filesystem != stage_without_payload | staged
            or retained_file_metadata(work, build) != original):
        raise h.HarnessError('static zlib install must stage only the archive, headers, manual and pkg-config file')

    metadata_name = prefix + 'lib/pkgconfig/zlib.pc'
    metadata = work / metadata_name
    unrelated = metadata.with_name('keep')
    unrelated.write_bytes(b'unowned static zlib package file\n')
    unrelated_name = str(unrelated.relative_to(work))
    stage_without_payload |= h.snapshot({'work/' + unrelated_name: unrelated})
    retained = original | retained_file_metadata(work, (unrelated_name,))
    saved = metadata.with_name('.rmake-zlib.pc')
    metadata.rename(saved)
    metadata.mkdir()
    marker = metadata / 'blocker'
    marker.write_bytes(b'owned zlib uninstall obstruction\n')
    saved_name = str(saved.relative_to(work))
    before = retained | retained_file_metadata(work, (saved_name, str(marker.relative_to(work))))
    blocked = h.snapshot({'work/' + metadata_name: metadata, 'work/' + saved_name: saved})
    failed = step('zlib-static-uninstall-failed', uninstall, expected_status=2)
    error = (b"rm: cannot remove 'zlib.pc': Is a directory\n"
             b'make: *** [Makefile:353: uninstall] Error 1\n')
    if (failed.stdout or failed.stderr != error or failed.filesystem != stage_without_payload | blocked
            or retained_file_metadata(work, before) != before):
        raise h.HarnessError('blocked zlib uninstall must remove only the archive, headers and manual')

    marker.unlink()
    metadata.rmdir()
    saved.rename(metadata)
    removed = step('zlib-static-uninstall-retry', uninstall)
    if (not validate_smoke(removed, b'') or removed.filesystem != stage_without_payload
            or retained_file_metadata(work, retained) != retained):
        raise h.HarnessError('static zlib uninstall retry must remove only the remaining pkg-config file')
    reinstalled = step('zlib-static-reinstall', install)
    if (not validate_smoke(reinstalled, b'') or reinstalled.filesystem != stage_without_payload | staged
            or retained_file_metadata(work, retained) != retained):
        raise h.HarnessError('static zlib reinstall must restore the package while retaining its build and unowned file')
    return {'removed_before_failure': sorted(set(payload) - {metadata_name}), 'reinstalled': sorted(payload),
            'retained_files': retained}


def campaign(project, fixture, runtime, binaries, plan, parts, *, stop_on_unexpected_gnu=False,
             install_retry=False, zlib_consumer=False, shared_consumer=False):
    configuration = project.get('configuration')
    environment_plan = configuration['environment'] if configuration is not None else plan['environment']
    snapshot_limits = build_snapshot_limits(project)
    case = h.Case(fixture, project['id'], 'integration.real-projects', 'required', (), 120, environment_plan, {})
    row = {'id': project['id'], 'runs': [], 'input': persist_part(parts, project['id'] + '-input', h.snapshot({'work': fixture}))}
    gzip_stage = project.get('gzip_stage', False)
    compiler_trace = None
    if project.get('trace_compiler'):
        compiler_trace = runtime / (project['id'] + '-compiler')
        compiler_trace.mkdir()
        environment_plan = dict(environment_plan, RMAKE_CC_TRACE=str(compiler_trace))
        reference_calls = {}
    stop_on_unexpected_gnu = stop_on_unexpected_gnu or gzip_stage or compiler_trace is not None
    comparisons = []
    sdk_module = project.get('sdk_module', False)
    sdk_refresh = sdk_module and project['id'] == GNU_SDK_FIFO
    stop_on_unexpected_gnu = stop_on_unexpected_gnu or sdk_module
    change = project.get('header_rebuild')
    expected_steps = 5 if change is not None else 4
    gzip_modes = project.get('configure_mode_recovery')
    if gzip_modes:
        expected_steps += 6
    zlib_static_stage = project['id'] == 'zlib-1.3.2'
    if zlib_static_stage:
        expected_steps += 4
    patch_strip = project['id'] == PATCH_SERIAL
    if patch_strip:
        expected_steps += 5
    bzip2_stage = project['id'] == 'bzip2-1.0.8'
    if bzip2_stage:
        expected_steps += 4
    lua_stage_refresh = project['id'] == 'lua-5.4.9-parallel-fifo'
    if lua_stage_refresh:
        expected_steps += 6
    gzip_alias = project['id'] == 'gzip-1.14'
    if gzip_alias:
        expected_steps += 6
    minizip_recovery = project['id'] == 'zlib-1.3.2-parallel-relink'
    if minizip_recovery:
        expected_steps += 4
    gzip_doc = project['id'] == 'gzip-1.14-parallel-fifo'
    if gzip_doc:
        expected_steps += 5
    renamed_package = project['id'] == 'gnu-make-4.4.1'
    if renamed_package:
        expected_steps += 7
    lua_archive_age = project['id'] == LUA_PROFILES[0]
    if lua_archive_age:
        expected_steps += 7
    recovery = project.get('missing_output_recovery')
    if recovery is not None:
        recovery_name = str(safe_name(recovery['output']))
        if recovery_name not in project['watched'] or recovery_name in recovery['preserve']:
            raise h.HarnessError('missing-output recovery must select one watched output to remove')
        relink = set(recovery.get('relink', ()))
        if (bool(relink) != recovery_name.endswith('.a')
                or not relink.issubset(project['watched'])
                or relink.intersection([recovery_name, *recovery['preserve']])):
            raise h.HarnessError('archive recovery requires distinct watched link targets')
        expected_steps += 3 if relink else 2
    if project['id'] == ZLIB_OUT_OF_TREE:
        expected_steps += 6
    if configuration is not None:
        expected_steps += 1
        row['configuration_command'] = [str(runtime / 'bin/make'), *configuration['args']]
    gzip_scripts = project['id'] == 'gzip-1.14'
    if gzip_scripts:
        expected_steps += 4
    lua_local_sdk = project['id'] == 'lua-5.4.9'
    if lua_local_sdk:
        expected_steps += 7
    bzip2_shared = project['id'] == 'bzip2-1.0.8'
    if bzip2_shared:
        expected_steps += 3
    expected_stdout = {}
    if 'expected_build_stdout_hex' in project:
        expected_stdout.update(dict.fromkeys(
            ('fresh', 'noop', 'rebuild', 'recover-missing-output', 'recovery-noop', 'rebuild-after-clean'),
            bytes.fromhex(project['expected_build_stdout_hex'])))
    if sdk_module:
        expected_steps += 5
        expected_stdout.update({'sdk-build': SDK_BUILD_STDOUT, 'sdk-noop': b'',
                                'sdk-staged-load': SDK_SMOKE_STDOUT, 'sdk-driver-load': SDK_SMOKE_STDOUT})
    expected_stderr = {'sdk-install': b''} if sdk_module else {}
    if sdk_refresh:
        expected_steps += 8
        refreshed_stdout = SDK_SMOKE_STDOUT.replace(b':module]', b':module:refreshed-header]')
        expected_stdout.update({
            'sdk-refresh-query': b'', 'sdk-retained-load': SDK_SMOKE_STDOUT,
            'sdk-refresh-build': SDK_BUILD_STDOUT, 'sdk-refreshed-staged-load': refreshed_stdout,
            'sdk-refreshed-driver-load': refreshed_stdout, 'sdk-refresh-noop': b'',
        })
        expected_stderr.update({'sdk-install-executable': b'', 'sdk-refresh-header': b''})
    if 'expected_build_stderr_hex' in project:
        expected_stderr.update(dict.fromkeys(
            ('fresh', 'noop', 'rebuild'), bytes.fromhex(project['expected_build_stderr_hex'])))
    if gzip_stage:
        expected_steps += 5
        expected_stdout.update(dict.fromkeys(('installed-gzip-smoke', 'reinstalled-gzip-smoke'),
                                             GZIP_STAGE_SMOKE_STDOUT))
        expected_stderr.update(dict.fromkeys(('install', 'reinstall'), GZIP_INSTALL_TRACE))
        expected_stderr['uninstall'] = GZIP_REMOVAL_TRACE
        row['staged_gzip_smoke_sha256'] = h.sha256_file(GZIP_STAGE_SMOKE)
    document_stamp = project['id'] == 'gnu-make-4.4.1-parallel-fifo'
    if document_stamp:
        expected_steps += 6
    clean_rebuild = project.get('clean_rebuild')
    alias_recovery = (clean_rebuild or {}).get('cli_alias_recovery')
    if alias_recovery:
        expected_steps += 4
    xxhash_sdk = project['id'] == 'xxhash-0.8.3'
    if xxhash_sdk:
        expected_steps += 7
    if clean_rebuild is not None:
        expected_steps += 3
        stdout = ('\n'.join(clean_rebuild['stdout_lines']) + '\n').encode()
        expected_stdout['clean'] = stdout.replace(b'@MAKE@', os.fsencode(runtime / 'bin/make'))
    if project.get('recover_config_header'):
        expected_steps += 3
        expected_stdout['config-recovery-noop'] = expected_stdout['noop']
        expected_stdout['recover-config-header'] = b'config.status: creating config.h\n' + expected_stdout['fresh']
    bzip2_samples = project['id'] == BZIP2_RECOVERY_PROFILE
    if bzip2_samples:
        expected_steps += 8
        expected_stdout.update(dict.fromkeys(
            ('bzip2-recovery-tool-build', 'recover-missing-output', 'bzip2-recovery-tool-run',
             'bzip2-recovery-tool-noop'), b''))
        expected_stderr['bzip2-recovery-tool-run'] = BZIP2_RECOVERY_DIAGNOSTIC
    staged = project.get('staged_install')
    patch_stage = project['id'] == 'patch-2.8-parallel-fifo'
    if patch_stage:
        expected_steps += 4
    uninstall = None
    alias_retry = project['id'] == ZLIB_SHARED and not (install_retry or zlib_consumer)
    if alias_retry:
        expected_steps += 5
    smoke_command = project['smoke']
    fresh_smoke_command = None
    if bytecode_smoke := project.get('bytecode_smoke'):
        if change is None:
            raise h.HarnessError('Lua bytecode smoke requires a semantic rebuild')
        witness = MANIFEST.parent / safe_name(bytecode_smoke)
        fresh_smoke_command = [sys.executable, str(witness), 'fresh']
        smoke_command = [sys.executable, str(witness), 'rebuilt']
        row['bytecode_smoke_sha256'] = h.sha256_file(witness)
    if staged is not None:
        if change is None:
            raise h.HarnessError('staged installation requires a semantic rebuild')
        witness = MANIFEST.parent / safe_name(staged['witness'])
        smoke_command = [sys.executable, str(witness)]
        row['install_witness_sha256'] = h.sha256_file(witness)
        row['install_args'] = list(STAGED_INSTALL_ARGS)
        expected_steps += 2
        expected_stdout.update(dict.fromkeys(
            ('fresh-install', 'install'), bytes.fromhex(staged['stdout_hex'])))
        uninstall = staged.get('uninstall')
        if uninstall is not None:
            row['uninstall_args'] = [*STAGED_INSTALL_ARGS[:-1], 'uninstall']
            expected_steps += 3
            expected_stdout['uninstall'] = bytes.fromhex(uninstall['stdout_hex'])
            expected_stdout['reinstall'] = expected_stdout['install']
    manifest_smoke = (clean_rebuild or {}).get('manifest_smoke')
    clean_smoke_command = None
    if manifest_smoke:
        witness = MANIFEST.parent / safe_name(manifest_smoke['script'])
        smoke_command = [sys.executable, str(witness), 'generate']
        clean_smoke_command = [sys.executable, str(witness), 'verify']
        row['manifest_smoke_sha256'] = h.sha256_file(witness)
    if install_retry:
        if project['id'] != ZLIB_SHARED or uninstall is None:
            raise h.HarnessError('installation retry requires the staged shared zlib profile')
        expected_steps += 2
        expected_stdout['failed-install'] = expected_stdout['install']
        expected_stderr['failed-install'] = INSTALL_ERROR
        expected_stdout['reinstall-noop'] = b''
    if zlib_consumer:
        if project['id'] != ZLIB_SHARED or uninstall is None or install_retry:
            raise h.HarnessError('consumer requires the staged shared zlib profile')
        expected_steps += 6
        if shared_consumer:
            fresh, retained, rebuilt = SHARED_CONSUMER_FRESH, SHARED_CONSUMER_RETAINED, SHARED_CONSUMER_REBUILT
        else:
            fresh, retained, rebuilt = CONSUMER_FRESH, CONSUMER_FRESH, CONSUMER_REBUILT
        expected_stdout.update({
            'consumer-fresh': b'compile check.o\nlink check\n',
            'consumer-fresh-run': fresh,
            'consumer-retained': retained,
            'consumer-rebuild': b'compile check.o\nlink check\n',
            'consumer-rebuild-run': rebuilt,
            'consumer-noop': b'',
        })
    xxhash_missing = project['id'] == 'xxhash-0.8.3'
    if xxhash_missing:
        expected_steps += 2
        expected_stdout['xxhash-ignore-missing'] = XXHASH_IGNORE_MISSING_STDOUT.replace(
            b'@MAKE@', os.fsencode(runtime / 'bin/make'))
        expected_stdout['xxhash-ignore-missing-noop'] = b"make: 'xxhsum' is up to date.\n"
        expected_stderr['xxhash-ignore-missing'] = XXHASH_IGNORE_MISSING_STDERR
    mixed_patch = project.get('mixed_patch', False)
    drivers = [(binary, ()) for binary in binaries]
    if mixed_patch:
        gnu = binaries[0]
        drivers = [(gnu, (gnu,) * 5), (gnu, (gnu,) * 5)]
        if len(binaries) == 3:
            candidate = binaries[2]
            drivers.extend([(gnu, (candidate, gnu, candidate, gnu, candidate)),
                            (candidate, (gnu, candidate, gnu, candidate, gnu))])
        row['submake_probe_sha256'] = h.sha256_file(LUA_SUBMAKE)
    for index, (binary, children) in enumerate(drivers):
        guard_gnu = (stop_on_unexpected_gnu or install_retry or zlib_consumer or mixed_patch
                     or bzip2_samples or xxhash_missing) and index < 2
        h.reset_workspace(case, runtime, binary)
        environment = h.clean_environment(runtime, environment_plan)
        command = [str(runtime / 'bin/make'), *project.get('args', plan['args']), project['target']]
        clean_input = None
        if clean_rebuild is not None:
            clean_input = h.snapshot({name: runtime / name for name in ('work', 'home', 'tmp')},
                                     **snapshot_limits)
        install_command = [*command[:-1], *STAGED_INSTALL_ARGS] if staged is not None else None
        run = {'binary': str(binary), 'command': command, 'parts': [], 'errors': []}
        row['runs'].append(run)
        if children:
            probe = runtime / 'bin/patch-submake.py'
            probe.write_bytes(LUA_SUBMAKE.read_bytes())
            executable = shlex.quote(str(probe)).replace('$', '$$')
            command.insert(-1, f'MAKE=/usr/bin/python3 {executable} --record-workdir')
            for level, child in enumerate(children, 1):
                alias = runtime / 'bin' / str(level) / 'make'
                alias.parent.mkdir(exist_ok=True)
                alias.unlink(missing_ok=True)
                alias.symlink_to(child)
            run['submake_binaries'] = [str(child) for child in children]
            trace = runtime / 'submakes.jsonl'
        steps = []
        comparisons.append(steps)
        phase = 'setup'

        def check(errors):
            if guard_gnu and errors:
                raise h.HarnessError(errors[0])
            run['errors'].extend(errors)

        def step(label, arguments, timeout=120, *, expected_status=0):
            nonlocal phase
            phase = label
            options = snapshot_limits
            if guard_gnu:
                options = dict(options, snapshot_failed_run=False, expected_status=expected_status)
            if children:
                trace.unlink(missing_ok=True)
            value = observe(arguments, runtime, environment, timeout, **options)
            steps.append(value)
            bounded = (value.returncode, value.limit, value.leftover_processes) == (expected_status, None, False)
            raw = raw_observation(value, filesystem_complete=not guard_gnu or bounded)
            if compiler_trace is not None:
                raw['compiler_calls'] = read_compiler_calls(compiler_trace)
            if children:
                calls = [json.loads(line) for line in trace.read_bytes().splitlines()] if trace.exists() else []
                raw['submakes'] = calls
            run['parts'].append(persist_part(parts, f"{project['id']}-{index}-{label}", raw))
            if not bounded:
                raise h.HarnessError(label + ': status/process bounds')
            if compiler_trace is not None:
                calls = raw['compiler_calls']
                check_make_compiler_calls(label, calls, value.filesystem)
                if index == 0:
                    reference_calls[label] = calls
                elif reference_calls.get(label) != calls:
                    raise h.HarnessError(label + ': GNU Make compiler arguments differ across drivers')
            if children:
                if arguments[0] == command[0]:
                    check_patch_submakes(runtime, arguments, children, calls,
                                         recover_config=label == 'recover-config-header')
                elif calls:
                    raise h.HarnessError(label + ': unexpected GNU Patch submakes during executable smoke')
            stdout = expected_stdout.get(label)
            stderr = expected_stderr.get(label, b'' if stdout is not None else None)
            if ((stdout is not None and value.stdout != stdout)
                    or (stderr is not None and value.stderr != stderr)):
                check([label + ': independent stream bytes'])
            if guard_gnu and index == 1:
                if len(steps) > len(comparisons[0]):
                    raise h.HarnessError(label + ': unexpected extra GNU phase')
                differing = h.differences(comparisons[0][len(steps) - 1], value)
                if differing:
                    raise h.HarnessError(label + ': GNU repeat differs in ' + ', '.join(differing))
            return value
        try:
            if configuration is not None:
                configured = step('configuration', row['configuration_command'], 90)
                errors = configuration_errors(configuration, configured)
                if errors:
                    check(errors)
                    continue
                edit_configuration(runtime / 'work', configuration['build'])
            fresh_observation = step('fresh', command)
            fresh = {name: (runtime / 'work' / str(safe_name(name))).stat().st_mtime_ns for name in project['watched']}
            for name in project['watched']:
                data = (runtime / 'work' / name).read_bytes()
                if not data.startswith(b'!<arch>\n' if name.endswith('.a') else b'\x7fELF'):
                    raise h.HarnessError('missing archive/ELF output')
            if install_command is not None:
                stage = runtime / 'work/stage'
                if stage.is_symlink() or stage.exists():
                    raise h.HarnessError('staged installation requires an unused destination')
                step('fresh-install', install_command)
            fresh_smoke = None
            if change is not None:
                fresh_smoke = step('fresh-smoke', fresh_smoke_command or smoke_command, 10)
                if not validate_smoke(fresh_smoke, bytes.fromhex(change['fresh_smoke_stdout_hex'])):
                    check(['independent fresh executable smoke bytes'])
            noop_observation = step('noop', command)
            if (install_command is not None and fresh_smoke is not None
                    and fresh_smoke.filesystem != noop_observation.filesystem):
                check(['no-op changed the build or staged installation'])
            if children and fresh_smoke.filesystem != noop_observation.filesystem:
                check(['no-op changed the GNU Patch build'])
            if configuration is not None and fresh_observation.filesystem != noop_observation.filesystem:
                check(['no-op changed the configured build'])
            if fresh_smoke_command is not None and fresh_smoke.filesystem != noop_observation.filesystem:
                check(['no-op changed the Lua build or bytecode inputs'])
            noop = {name: (runtime / 'work' / name).stat().st_mtime_ns for name in project['watched']}
            if guard_gnu and fresh != noop:
                run['mtime_witness'] = {'fresh': fresh, 'noop': noop}
                raise h.HarnessError('no-op changed watched output timestamps')
            if zlib_consumer:
                consumer_command = [*command[:-1], '-rR', '-C', 'consumer', 'check']
                run['consumer_fresh'] = staged_consumer(
                    step, runtime / 'work', noop_observation.filesystem, consumer_command, shared=shared_consumer)
            if lua_stage_refresh:
                stock_package = stage_stock_lua(step, runtime / 'work', steps[-1].filesystem, command)
            header_name = safe_name(project['header'])
            header = runtime / 'work' / header_name
            header.write_bytes(rebuilt_header(project, header.read_bytes()))
            stamp = max(fresh.values()) + 1
            os.utime(header, ns=(stamp, stamp))
            if clean_input is not None:
                expected_header = rebuilt_header(project, (fixture / header_name).read_bytes())
                key = f'work/{header_name}'
                clean_input[key] = dict(clean_input[key], size=len(expected_header),
                                        sha256=hashlib.sha256(expected_header).hexdigest(),
                                        content=base64.b64encode(expected_header).decode('ascii'))
            rebuilt_observation = step('rebuild', command)
            rebuilt = {name: (runtime / 'work' / name).stat().st_mtime_ns for name in project['watched']}
            run['mtime_witness'] = {'fresh': fresh, 'noop': noop, 'header': stamp, 'rebuilt': rebuilt}
            check(freshness_errors(fresh, noop, rebuilt))
            if sdk_module and not sdk_refresh:
                run['sdk_module_witness'] = staged_sdk_module(
                    step, runtime / 'work', rebuilt_observation.filesystem, command, project['sdk_compiler'])
            if project['id'] == ZLIB_OUT_OF_TREE:
                run['relative_source_retry'] = zlib_relative_source_retry(
                    step, runtime / 'work', rebuilt_observation.filesystem, command, project['watched'])
            if install_command is not None:
                step('install', install_command)
            if gzip_scripts:
                run['generated_script_recovery'] = gzip_script_generation_retry(
                    step, runtime / 'work', steps[-1].filesystem, command, project['watched'])
            smoke = step('smoke', smoke_command, 10)
            if alias_recovery and validate_smoke(smoke, bytes.fromhex(project['smoke_stdout_hex'])):
                run['cli_alias_recovery'] = xxhash_alias_recovery(
                    step, runtime / 'work', smoke.filesystem, command, project['watched'])
            expected_smoke = bytes.fromhex(project['smoke_stdout_hex'])
            if manifest_smoke:
                directory = safe_name(manifest_smoke['directory'])
                artifact_files = [str(directory / safe_name(name)) for name in manifest_smoke['files']]
                artifact_root = 'work/' + str(directory)
                artifact_keys = {artifact_root, *('work/' + name for name in artifact_files)}
                artifact_entries = {key: smoke.filesystem[key] for key in artifact_keys if key in smoke.filesystem}
                if artifact_entries.keys() != artifact_keys or artifact_entries[artifact_root]['type'] != 'directory':
                    raise h.HarnessError('checksum generation did not produce its complete witness')
                clean_input.update(artifact_entries)
                manifest_before = retained_file_metadata(runtime / 'work', artifact_files)
                run['manifest_witness'] = {'before_clean': manifest_before}
            if not validate_smoke(smoke, expected_smoke):
                check(['independent executable smoke bytes'])
            elif project.get('recover_config_header'):
                run['config_header_recovery'] = recover_patch_header(
                    step, project, runtime / 'work', fresh_observation.filesystem, smoke.filesystem, command)
            elif bzip2_shared:
                run['shared_library_recovery'] = bzip2_shared_recovery(
                    step, runtime / 'work', smoke.filesystem, command, project['watched'])
            elif uninstall is not None:
                run['staged_reinstall_witness'] = staged_reinstall(
                    step, runtime / 'work', smoke.filesystem, uninstall['removed'], install_command,
                    retry_build=command if install_retry else None)
                reinstall_smoke = step('reinstall-smoke', smoke_command, 10)
                if install_retry and reinstall_smoke.filesystem != smoke.filesystem:
                    check(['reinstalled shared library smoke changed the recovered tree'])
                if not validate_smoke(reinstall_smoke, expected_smoke):
                    check(['independent reinstalled shared library smoke bytes'])
                if alias_retry:
                    run['shared_alias_retry'] = zlib_shared_alias_retry(
                        step, runtime / 'work', reinstall_smoke.filesystem, command)
                if zlib_consumer:
                    run['consumer_rebuilt'] = staged_consumer(
                        step, runtime / 'work', reinstall_smoke.filesystem, consumer_command,
                        previous=run['consumer_fresh'], shared=shared_consumer)
            if patch_stage:
                run['staged_patch_install'] = patch_staged_install(
                    step, project, runtime / 'work', steps[-1], command)
            if bzip2_samples:
                run['release_sample_recovery'] = bzip2_release_sample_retry(
                    step, runtime / 'work', smoke.filesystem, command)
                run['recovery_tool_witness'] = bzip2_recovery_tool_refresh(
                    step, runtime / 'work', steps[-1].filesystem, command)
            if recovery is not None:
                witness = {}
                run['missing_output_witness'] = witness
                check(recover_missing_output(step, runtime / 'work', smoke.filesystem,
                                             recovery, command, witness))
                recovered_smoke = step('recovered-smoke', smoke_command, 10)
                if not validate_smoke(recovered_smoke, expected_smoke):
                    check(['independent recovered executable smoke bytes'])
            if gzip_modes:
                run['configure_mode_recovery'] = gzip_configure_modes(
                    step, project, runtime / 'work', smoke.filesystem, command)
            if lua_local_sdk:
                run['lua_local_sdk_retry'] = lua_local_sdk_retry(
                    step, runtime / 'work', steps[-1].filesystem, command, project['watched'])
            if zlib_static_stage:
                run['static_uninstall_recovery'] = zlib_static_uninstall_retry(
                    step, runtime / 'work', smoke.filesystem, command, project['watched'])
            if lua_archive_age:
                run['archive_age'] = check_lua_archive_age(
                    step, runtime / 'work', steps[-1].filesystem, command)
            if clean_input is not None:
                retained = clean_retained_paths(smoke.filesystem, clean_rebuild.get('retain_build_files', ()))
                expected_clean = clean_input | {name: smoke.filesystem[name] for name in retained}
                work = runtime / 'work'
                before_clean = retained_file_metadata(work, [name.removeprefix('work/') for name in retained])
                cleaned = step('clean', [*command[:-1], 'clean'])
                absent = {name: not os.path.lexists(work / safe_name(name)) for name in project['watched']}
                witness = {'matches_edited_input': cleaned.filesystem == expected_clean,
                           'watched_outputs_absent': absent}
                run['clean_rebuild_witness'] = witness
                if retained:
                    surviving = [name.removeprefix('work/') for name in retained
                                 if cleaned.filesystem.get(name, {}).get('type') == 'file']
                    witness['retained_before'] = before_clean
                    witness['retained_after'] = retained_file_metadata(work, surviving)
                    if witness['retained_after'] != before_clean:
                        check(['clean modified retained configuration or dependency files'])
                if not witness['matches_edited_input'] or not all(absent.values()):
                    check(['clean did not restore the expected edited source tree'])
                rebuilt_clean = step('rebuild-after-clean', command)
                witness['matches_pre_clean_build'] = rebuilt_clean.filesystem == smoke.filesystem
                if not witness['matches_pre_clean_build']:
                    check(['clean rebuild changed the complete build filesystem'])
                clean_smoke = step('clean-rebuild-smoke', clean_smoke_command or smoke_command, 10)
                expected_clean_smoke = expected_smoke
                if manifest_smoke:
                    expected_clean_smoke = bytes.fromhex(manifest_smoke['verify_stdout_hex'])
                    after = retained_file_metadata(runtime / 'work', artifact_files)
                    run['manifest_witness']['after_rebuild'] = after
                    if after != manifest_before or clean_smoke.filesystem != rebuilt_clean.filesystem:
                        check(['clean and rebuild modified the checksum manifest or its inputs'])
                if not validate_smoke(clean_smoke, expected_clean_smoke):
                    check(['independent clean rebuild executable smoke bytes'])
                elif xxhash_sdk:
                    run['staged_sdk_recovery'] = xxhash_staged_sdk_retry(
                        step, runtime / 'work', clean_smoke.filesystem, command)
                    run['shared_sdk_recovery'] = xxhash_shared_sdk_retry(
                        step, runtime / 'work', steps[-1].filesystem, command)
            if gzip_stage:
                run['staged_reinstall_witness'] = staged_gzip_commands(
                    step, runtime / 'work', smoke.filesystem, command, [sys.executable, str(GZIP_STAGE_SMOKE)],
                    project['watched'])
            if document_stamp:
                run['documentation_stamp_retry'] = gnu_document_stamp_retry(
                    step, runtime / 'work', steps[-1].filesystem, command, project['watched'])
            if sdk_refresh:
                run['sdk_module_witness'] = staged_sdk_module(
                    step, runtime / 'work', steps[-1].filesystem, command, project['sdk_compiler'], refresh=True)
            if patch_strip:
                run['install_strip_recovery'] = patch_install_strip_retry(
                    step, project, runtime / 'work', smoke, noop_observation, command)
            if bzip2_stage:
                run['staged_install_recovery'] = bzip2_staged_install_retry(
                    step, runtime / 'work', steps[-1].filesystem, command, project['watched'])
            if lua_stage_refresh:
                run['staged_package_refresh'] = refresh_staged_lua(
                    step, runtime / 'work', steps[-1].filesystem, command, project['watched'], stock_package)
            if gzip_alias:
                run['installed_alias_fallback'] = gzip_installed_alias_fallback(
                    step, runtime / 'work', steps[-1].filesystem, command, noop_observation,
                    project['watched'], environment['PATH'])
            if minizip_recovery:
                run['minizip_link_recovery'] = minizip_link_retry(
                    step, runtime / 'work', steps[-1].filesystem, command, project['watched'])
            if gzip_doc:
                run['compressed_document_retry'] = gzip_compressed_document_retry(
                    step, runtime / 'work', steps[-1].filesystem, command, project['watched'])
            if renamed_package:
                run['renamed_package_recovery'] = gnu_make_renamed_package_retry(
                    step, project, runtime / 'work', steps[-1].filesystem, smoke, noop_observation, command)
            if xxhash_missing:
                run['ignore_missing_witness'] = xxhash_ignore_missing(
                    step, runtime / 'work', steps[-1].filesystem, command)
        except (h.HarnessError, OSError, ValueError) as error:
            run['errors'].append(str(error))
            if guard_gnu:
                row['unexpected_gnu'] = {'run': index + 1, 'phase': phase}
                break
    row['differences'] = []
    for index in range(1, len(comparisons)):
        pair = comparisons[index]
        differences = (['incomplete build sequence'] if len(pair) != expected_steps or len(comparisons[0]) != expected_steps
                       else [h.differences(a, b) for a, b in zip(comparisons[0], pair)])
        row['differences'].append(differences)
    row['passed'] = not any(run['errors'] for run in row['runs']) and not any(
        item for pair in row['differences'] for item in pair)
    return row


LUA_LINK_ERROR = (b'make[2]: *** [Makefile:64: lua] Error 1\n'
                  b'make[1]: *** [Makefile:126: linux-noreadline] Error 2\n'
                  b'make: *** [Makefile:55: linux] Error 2\n')
LUA_ARCHIVE_ERROR = (b'ar: liblua.a: file format not recognized\n'
                     b'make[2]: *** [Makefile:60: liblua.a] Error 1\n'
                     b'make[1]: *** [Makefile:126: linux-noreadline] Error 2\n'
                     b'make: *** [Makefile:55: linux] Error 2\n')
LUA_SUBMAKE = MANIFEST.parent / 'lua-submake.py'
LUA_TEST = b'Lua 5.4.9  Copyright (C) 1994-2026 Lua.org, PUC-Rio\n'


def check_lua_submakes(runtime, command, drivers, calls):
    expected = []
    if command[0] == str(runtime / 'bin/make'):
        expected.append([command[-1]])
        if command[-1] == 'linux':
            expected.append(['all', 'SYSCFLAGS=-DLUA_USE_LINUX', 'SYSLIBS=-Wl,-E -ldl'])
    if len(calls) != len(expected):
        raise h.HarnessError('unexpected number of Lua submakes')

    # GNU exports assignments in reverse order. The second layer reverses them again.
    assignments = [makeflag_word(arg) for arg in command[1:] if '=' in arg and not arg.startswith('-')]
    for level, (call, argv) in enumerate(zip(calls, expected), 1):
        if (call['level'] != str(level) or call['argv'] != argv
                or call['binary'] != str(drivers[level - 1].resolve())):
            raise h.HarnessError('unexpected recursive Lua driver, level or arguments')
        if 'error' in call:
            raise h.HarnessError('Lua jobserver: ' + call['error'])
        if call['jobserver'] != calls[0]['jobserver'] or call['group'] != calls[0]['group']:
            raise h.HarnessError('Lua jobserver changed during recursion')
        # The harness closes all nonstandard descriptors before starting Make.
        auth = '3,4'
        if '--jobserver-style=fifo' in command:
            auth = 'fifo:' + str(runtime / 'tmp' / f"GMfifo{call['group']}")
        assignments.reverse()
        flags = (f's {command[1]} -Orecurse --jobserver-auth={makeflag_word(auth)} --no-print-directory -- '
                 + ' '.join(assignments))
        if call['jobserver']['auth'] != auth or call['flags'] != flags:
            raise h.HarnessError('unexpected Lua submake flags')


def lua_archive_retry(step, project, work, files, command):
    outputs = ('src/liblua.a', 'src/lua', 'src/luac')
    archive = work / outputs[0]
    objects = {path.relative_to(work).as_posix() for path in archive.parent.glob('*.o')}
    if not {'src/lapi.o', 'src/lua.o', 'src/luac.o'} <= objects or not archive.read_bytes().startswith(b'!<arch>\n'):
        raise h.HarnessError('fresh Lua build must produce the archive and both programs')
    original = retained_file_metadata(work, objects | set(outputs))
    archive.unlink()
    archive.mkdir()
    marker_name = outputs[0] + '/keep'
    marker = work / marker_name
    marker.write_bytes(b'blocked Lua archive\n')
    # Make must try the archive recipe even though its target path exists.
    stale = min(original[name]['mtime_ns'] for name in objects) - 1
    os.utime(archive, ns=(stale, stale))
    obstruction = archive.stat()
    expect_blocked = files | h.snapshot({'work/' + outputs[0]: archive})
    kept = {name: original[name] for name in objects.union(outputs[1:])}
    marker_before = retained_file_metadata(work, [marker_name])

    blocked = step('failed-archive', command, status=2, err=LUA_ARCHIVE_ERROR)
    lua_output = bytes.fromhex(project['header_rebuild']['fresh_smoke_stdout_hex'])
    luac = ['/bin/sh', '-ec', "printf '%s\\n' 'return 1 + 2' | ./src/luac -p -"]
    live_lua = step('blocked-lua-smoke', project['smoke'], out=lua_output)
    live_luac = step('blocked-luac-smoke', luac)
    after = archive.stat()
    retained = retained_file_metadata(work, kept)
    if (blocked != expect_blocked or live_lua != expect_blocked or live_luac != expect_blocked
            or retained != kept or retained_file_metadata(work, marker_before) != marker_before
            or not os.path.samestat(obstruction, after) or after.st_mtime_ns != obstruction.st_mtime_ns):
        raise h.HarnessError('failed archive or executable check changed the obstruction or retained build')
    marker.unlink()
    archive.rmdir()

    retry = step('archive-retry', command)
    recovered = retained_file_metadata(work, original)
    if retry != files or any(recovered[name] != original[name] for name in objects):
        raise h.HarnessError('Lua archive retry changed the build bytes or recompiled retained objects')
    archive_time = recovered[outputs[0]]['mtime_ns']
    if any(recovered[name]['mtime_ns'] <= original[name]['mtime_ns']
           or recovered[name]['mtime_ns'] < archive_time for name in outputs):
        raise h.HarnessError('Lua archive retry did not rebuild the archive and relink both programs')
    noop = step('archive-noop', command)
    smoke = step('recovered-lua-smoke', project['smoke'], out=lua_output)
    parse = step('recovered-luac-smoke', luac)
    after_noop = retained_file_metadata(work, original)
    if noop != files or smoke != files or parse != files or after_noop != recovered:
        raise h.HarnessError('no-op or executable check changed the recovered Lua build')
    return {'initial': original, 'blocked_retained': retained, 'retry': recovered, 'noop_retained': after_noop,
            'obstruction': {'mtime_ns': obstruction.st_mtime_ns, 'inode': obstruction.st_ino,
                            'marker': marker_before}}


def link_retry_campaign(project, fixture, runtime, binaries, plan, parts, *, mixed=False):
    """Exercise recursive failures before or during linking, then retry."""
    name = project['id']
    archive_retry = project.get('archive_retry', False)
    mixed = mixed or archive_retry
    command = [str(runtime / 'bin/make'), *project['args'], project['target']]
    if mixed:
        command.insert(-1, 'MAKE=/usr/bin/python3 ../../bin/lua-submake.py')
    assignments = [i for i, arg in enumerate(command) if arg.startswith('CC=')]
    if name not in LUA_PROFILES or len(assignments) != 1:
        raise h.HarnessError('link retry requires a reviewed Lua compiler assignment')
    case = h.Case(fixture, name, 'integration.link-retry', 'required', (), 120, plan['environment'], {})
    row = {'id': name, 'runs': [], 'passed': False, 'command': command,
           'input': persist_part(parts, name + '-input', h.snapshot({'work': fixture}))}
    if archive_retry:
        row['failed_archive_command'] = command
    else:
        rejected = command.copy()
        rejected[assignments[0]] = 'CC=/usr/bin/false'
        row['failed_link_command'] = rejected
    reference = {}
    drivers = [(binary, ()) for binary in binaries]
    if mixed:
        gnu = binaries[0]
        drivers = [(gnu, (gnu, gnu)), (gnu, (gnu, gnu))]
        if len(binaries) == 3:
            candidate = binaries[2]
            drivers.extend([(gnu, (candidate, gnu)), (candidate, (gnu, candidate))])
        row['submake_probe_sha256'] = h.sha256_file(LUA_SUBMAKE)
    for index, (binary, children) in enumerate(drivers):
        h.reset_workspace(case, runtime, binary)
        environment = h.clean_environment(runtime, plan['environment'])
        work = runtime / 'work'
        run = {'binary': str(binary), 'parts': [], 'errors': []}
        row['runs'].append(run)
        phase = 'fresh'
        if mixed:
            pristine = h.snapshot({name: runtime / name for name in ('work', 'home', 'tmp')})
            run['submake_binaries'] = [str(child) for child in children]
            run['submakes'] = {}
            trace = runtime / 'submakes.jsonl'
            (runtime / 'bin/lua-submake.py').write_bytes(LUA_SUBMAKE.read_bytes())
            for level, child in enumerate(children, 1):
                alias = runtime / 'bin' / str(level) / 'make'
                alias.parent.mkdir(exist_ok=True)
                alias.unlink(missing_ok=True)
                alias.symlink_to(child)

        def step(label, args, *, status=0, out=b'', err=b''):
            nonlocal phase
            phase = label
            if mixed:
                trace.unlink(missing_ok=True)
            result = observe(args, runtime, environment)
            run['parts'].append(persist_part(parts, f'{name}-{index}-{label}', raw_observation(result)))
            if mixed:
                calls = [json.loads(line) for line in trace.read_bytes().splitlines()] if trace.exists() else []
                run['submakes'][label] = calls
                check_lua_submakes(runtime, args, children, calls)
            if (result.returncode, result.limit, result.leftover_processes) != (status, None, False):
                raise h.HarnessError(label + ': status/process bounds')
            if (result.stdout, result.stderr) != (out, err):
                raise h.HarnessError(label + ': unexpected diagnostic or output')
            if index == 0:
                reference[label] = result
            elif differences := h.differences(reference[label], result):
                raise h.HarnessError(label + ': differs from GNU in ' + ', '.join(differences))
            return result.filesystem

        try:
            files = step('fresh', command)
            lua = work / 'src/lua'
            if (files.get('work/src/lua', {}).get('type') != 'file'
                    or not lua.resolve(strict=True).is_relative_to(work.resolve(strict=True))
                    or not os.access(lua, os.X_OK) or not lua.read_bytes().startswith(b'\x7fELF')):
                raise h.HarnessError('fresh Lua build did not produce the expected executable')
            if archive_retry:
                run['archive_retry_witness'] = lua_archive_retry(step, project, work, files, command)
                continue
            retained = {str(p.relative_to(work)) for p in lua.parent.glob('*.o')}
            retained.update(('src/liblua.a', 'src/luac'))
            if not {'src/lapi.o', 'src/lua.o', 'src/luac.o'} <= retained:
                raise h.HarnessError('fresh Lua build is missing compiler objects')
            before = retained_file_metadata(work, retained)
            run['retained_before'] = before
            lua.unlink()
            expected = files.copy()
            del expected['work/src/lua']
            failure = step('failed-link', rejected, status=2, err=LUA_LINK_ERROR)
            run['retained_after_failure'] = retained_file_metadata(work, retained)
            if failure != expected or run['retained_after_failure'] != before:
                raise h.HarnessError('failed link modified the remaining build')
            retried = step('retry', command)
            after = retained_file_metadata(work, retained)
            run['retained_after_retry'] = after
            if retried != files or before != after:
                raise h.HarnessError('retry changed the original build or retained files')
            recovered = retained_file_metadata(work, retained | {'src/lua'})
            noop = step('noop', command)
            run['recovered'] = recovered
            run['noop'] = retained_file_metadata(work, retained | {'src/lua'})
            if noop != files or run['noop'] != recovered:
                raise h.HarnessError('no-op changed the recovered build')
            smoke_output = bytes.fromhex(project['header_rebuild']['fresh_smoke_stdout_hex'])
            smoke = step('smoke', project['smoke'], out=smoke_output)
            if smoke != files:
                raise h.HarnessError('executable check changed the recovered build')
            if mixed:
                if step('test', [*command[:-1], 'test'], out=LUA_TEST) != files:
                    raise h.HarnessError('upstream test changed the recovered build')
                if step('clean', [*command[:-1], 'clean']) != pristine:
                    raise h.HarnessError('Lua clean did not restore the complete source tree')
                if step('clean-rebuild', command) != files:
                    raise h.HarnessError('Lua clean rebuild did not reproduce the original build')
                run['clean_rebuilt'] = retained_file_metadata(work, recovered)
                warm = step('clean-noop', command)
                run['clean_noop'] = retained_file_metadata(work, recovered)
                if warm != files or run['clean_noop'] != run['clean_rebuilt']:
                    raise h.HarnessError('no-op modified the clean Lua rebuild')
                if step('clean-smoke', project['smoke'], out=smoke_output) != files:
                    raise h.HarnessError('executable check changed the clean Lua rebuild')
        except (h.HarnessError, OSError, ValueError) as error:
            run['errors'].append(str(error))
            if index < 2:
                row['unexpected_gnu'] = {'run': index + 1, 'phase': phase}
            return row
    row['passed'] = True
    return row


PATCH_STAGE = Path('patch stage')
PATCH_STAGE_PREFIX = PATCH_STAGE / 'usr/local'
PATCH_STAGE_BIN = PATCH_STAGE_PREFIX / 'bin'
PATCH_STAGE_MANUAL = PATCH_STAGE_PREFIX / 'share/man/man1/patch.1'


def patch_stage_streams(work):
    bin_dir = os.fsencode(work / PATCH_STAGE_BIN)
    manual = os.fsencode(work / PATCH_STAGE_MANUAL)
    manual_dir = os.fsencode(work / PATCH_STAGE_MANUAL.parent)

    def recursive(goal, library=b'', data=b''):
        return (b'Making ' + goal + b' in lib\nMaking ' + goal + b' in src\n' + library
                + b'Making ' + goal + b' in tests\n' + data)

    mkdir_bin = b" /usr/bin/mkdir -p '" + bin_dir + b"'\n"
    failed_out = recursive(b'install', mkdir_bin, (
        b" /usr/bin/mkdir -p '" + manual_dir + b"'\n"
        b" /usr/bin/install -c -m 644 'patch.man' '" + manual + b"'\n"))
    failed_err = (
        b"/usr/bin/mkdir: cannot create directory '" + bin_dir + b"': File exists\n"
        b"make[3]: *** [Makefile:1665: install-binPROGRAMS] Error 1\n"
        b"make[3]: Target 'install-exec-am' not remade because of errors.\n"
        b"make[2]: *** [Makefile:1843: install-am] Error 2\n"
        b"make[2]: Target 'install' not remade because of errors.\n"
        b"make[1]: *** [Makefile:1798: install-recursive] Error 1\n"
        b"make: *** [Makefile:2104: install] Error 2\n")
    exec_out = recursive(b'install-exec', mkdir_bin + b"  /usr/bin/install -c patch '" + bin_dir + b"'\n")
    uninstall_out = recursive(b'uninstall', b" ( cd '" + bin_dir + b"' && rm -f patch )\n",
                              b" ( cd '" + manual_dir + b"' && rm -f patch.1 )\n")
    return failed_out, failed_err, exec_out, uninstall_out


def patch_staged_install(step, project, work, baseline, command):
    guard = work / PATCH_STAGE_BIN
    guard.parent.mkdir(parents=True)
    guard.write_bytes(b'owned Patch staging obstruction\n')
    build = retained_file_metadata(work, (*project['watched'], 'patch.man'))
    blocked = retained_file_metadata(work, (str(PATCH_STAGE_BIN),))
    contents = baseline.filesystem
    manual_key = 'work/' + str(PATCH_STAGE_MANUAL)
    bin_key = 'work/' + str(PATCH_STAGE_BIN)
    patch_key = bin_key + '/patch'
    staged_dirs = {
        'work/' + str(path): {'type': 'directory', 'mode': 0o755}
        for path in PATCH_STAGE_MANUAL.parents if path.is_relative_to(PATCH_STAGE)
    }
    staged_manual = dict(contents['work/patch.man'], mode=0o644)
    failed_out, failed_err, exec_out, uninstall_out = patch_stage_streams(work)
    install = [*command[:-1], f'DESTDIR={work / PATCH_STAGE}']
    expected_failure = (contents | staged_dirs | h.snapshot({bin_key: guard})
                        | {manual_key: staged_manual})
    failed = step('patch-install-failed', [*install, '-k', 'install'], expected_status=2)
    if (failed.stdout != failed_out or failed.stderr != failed_err or failed.filesystem != expected_failure
            or retained_file_metadata(work, blocked) != blocked or retained_file_metadata(work, build) != build):
        raise h.HarnessError('failed recursive Patch install must preserve the blocker and install only the manual')
    manual = retained_file_metadata(work, (str(PATCH_STAGE_MANUAL),))

    guard.unlink()
    expected_install = contents | staged_dirs | {
        bin_key: {'type': 'directory', 'mode': 0o755},
        manual_key: staged_manual,
        patch_key: dict(contents['work/src/patch'], mode=0o755),
    }
    retried = step('patch-install-exec', [*install, 'install-exec'])
    manual_after = retained_file_metadata(work, manual)
    if (retried.stdout != exec_out or retried.stderr or retried.filesystem != expected_install
            or manual_after != manual or retained_file_metadata(work, build) != build):
        raise h.HarnessError('Patch install-exec retry must stage the executable and retain the manual')
    smoke_command = list(project['smoke'])
    smoke_command[-1] = smoke_command[-1].replace('./src/patch', shlex.quote('./' + str(PATCH_STAGE_BIN / 'patch')))
    smoke = step('patch-install-smoke', smoke_command, 10)
    if (not validate_smoke(smoke, baseline.stdout) or smoke.filesystem != retried.filesystem
            or retained_file_metadata(work, manual) != manual):
        raise h.HarnessError('staged Patch executable must apply the same patch without modifying installed files')

    removed = step('patch-uninstall', [*install, 'uninstall'])
    expected_uninstall = contents | staged_dirs | {bin_key: {'type': 'directory', 'mode': 0o755}}
    if (removed.stdout != uninstall_out or removed.stderr or removed.filesystem != expected_uninstall
            or retained_file_metadata(work, build) != build):
        raise h.HarnessError('recursive Patch uninstall must remove both staged files and preserve the build')
    return {'blocker': blocked, 'manual_before_retry': manual, 'manual_after_retry': manual_after,
            'build': build, 'installed_patch': expected_install[patch_key]['sha256']}


LUA_LOCAL_ERROR = (b"install: cannot overwrite directory '../install/lib/liblua.a' with non-directory\n"
                   b'make[1]: *** [Makefile:61: install] Error 1\n'
                   b'make: *** [Makefile:71: local] Error 2\n')
LUA_LOCAL_PLAN = (
    b' install INSTALL_TOP=../install\n'
    b'cd src && mkdir -p ../install/bin ../install/include ../install/lib ../install/man/man1 '
    b'../install/share/lua/5.4 ../install/lib/lua/5.4\n'
    b'cd src && install -p -m 0755 lua luac ../install/bin\n'
    b'cd src && install -p -m 0644 lua.h luaconf.h lualib.h lauxlib.h lua.hpp ../install/include\n'
    b'cd src && install -p -m 0644 liblua.a ../install/lib\n'
    b'cd doc && install -p -m 0644 lua.1 luac.1 ../install/man/man1\n'
)
LUA_LOCAL_CLIENT_STDOUT = b'Lua 5.4-rmake.9\n1:2:3\n'


def lua_local_sdk_retry(step, work, files, command, watched):
    sdk = work / 'lua-local-sdk'
    sdk.mkdir()
    for name in ('Makefile', 'client.c'):
        fixture = MANIFEST.parent / 'lua-local-sdk' / name
        (sdk / name).write_bytes(fixture.read_bytes())
    inputs = files | h.snapshot({'work/lua-local-sdk': sdk})
    archive = work / 'install/lib/liblua.a'
    archive.mkdir(parents=True)
    marker = archive / 'keep'
    marker.write_bytes(b'owned Lua SDK archive obstruction\n')
    obstruction = h.snapshot({'work/install': work / 'install'})
    blocker = retained_file_metadata(work, ('install/lib/liblua.a/keep',))
    original = retained_file_metadata(work, watched)

    local = [*command[:-1], f'INSTALL_TOP={work / "unselected-prefix"}']
    planned = step('lua-local-plan', [*local, '-n', 'local'])
    if (planned.stdout != os.fsencode(command[0]) + LUA_LOCAL_PLAN or planned.stderr
            or planned.filesystem != inputs | obstruction or retained_file_metadata(work, blocker) != blocker):
        raise h.HarnessError('Lua local dry-run must use the recursive destination and preserve the tree')

    installed = {
        f'work/install/bin/{name}': dict(files[f'work/src/{name}'], mode=0o755) for name in ('lua', 'luac')
    }
    installed.update(
        {f'work/install/include/{name}': dict(files[f'work/src/{name}'], mode=0o644)
         for name in ('lua.h', 'luaconf.h', 'lualib.h', 'lauxlib.h', 'lua.hpp')}
    )
    directories = {
        'work/install' + ('/' + name if name else ''): {'type': 'directory', 'mode': 0o755}
        for name in ('', 'bin', 'include', 'lib', 'lib/lua', 'lib/lua/5.4', 'man', 'man/man1',
                     'share', 'share/lua', 'share/lua/5.4')
    }
    failed = step('lua-local-failed', [*local, 'local'], expected_status=2)
    if (failed.stdout or failed.stderr != LUA_LOCAL_ERROR
            or failed.filesystem != inputs | directories | obstruction | installed
            or retained_file_metadata(work, blocker) != blocker or retained_file_metadata(work, original) != original):
        raise h.HarnessError('failed Lua local install must stop after staging its binaries and headers')
    marker.unlink()
    archive.rmdir()

    installed['work/install/lib/liblua.a'] = dict(files['work/src/liblua.a'], mode=0o644)
    for name in ('lua.1', 'luac.1'):
        installed[f'work/install/man/man1/{name}'] = dict(files[f'work/doc/{name}'], mode=0o644)
    expected_install = inputs | directories | installed
    retried = step('lua-local-retry', [*local, 'local'])
    if (retried.stdout or retried.stderr or retried.filesystem != expected_install
            or retained_file_metadata(work, original) != original):
        raise h.HarnessError('Lua local retry must stage the complete SDK without modifying the build')
    installed_metadata = retained_file_metadata(work, (name.removeprefix('work/') for name in installed))

    compile_client = step('lua-local-client-build', [*command[:-1], '-C', 'lua-local-sdk', 'client'])
    client = sdk / 'client'
    client_object = sdk / 'client.o'
    products = h.snapshot({'work/lua-local-sdk/client': client, 'work/lua-local-sdk/client.o': client_object})
    expected_client = expected_install | products
    if (compile_client.stdout or compile_client.stderr or compile_client.filesystem != expected_client
            or not client.read_bytes().startswith(b'\x7fELF')
            or retained_file_metadata(work, installed_metadata) != installed_metadata
            or retained_file_metadata(work, original) != original):
        raise h.HarnessError('downstream Lua client must build against the staged SDK')
    client_identity = retained_file_metadata(work, ('lua-local-sdk/client', 'lua-local-sdk/client.o'))

    checked = step('lua-local-smoke', [
        '/bin/sh', '-ec', './install/bin/lua -e "print(_VERSION)"\n./lua-local-sdk/client',
    ], 10)
    if (not validate_smoke(checked, b'Lua 5.4-rmake\n' + LUA_LOCAL_CLIENT_STDOUT)
            or checked.filesystem != expected_client or retained_file_metadata(work, client_identity) != client_identity):
        raise h.HarnessError('installed Lua and the downstream static client must pass their runtime checks')

    removed = step('lua-local-uninstall', [*command[:-1], 'INSTALL_TOP=../install', 'uninstall'])
    expected_uninstall = inputs | directories | products
    retained = step('lua-local-retained-client', ['./lua-local-sdk/client'], 10)
    if (removed.stdout or removed.stderr or removed.filesystem != expected_uninstall
            or not validate_smoke(retained, LUA_LOCAL_CLIENT_STDOUT) or retained.filesystem != expected_uninstall
            or retained_file_metadata(work, client_identity | original) != client_identity | original):
        raise h.HarnessError('Lua uninstall must preserve the source build and linked downstream client')
    return {'installed_archive_sha256': installed['work/install/lib/liblua.a']['sha256'],
            'linked_client_sha256': products['work/lua-local-sdk/client']['sha256'],
            'source_outputs': original, 'retained_client': client_identity}


def configuration_campaign(project, fixture, runtime, binaries, parts, *, stop_on_unexpected_gnu=False):
    profile = project['configuration']
    case = h.Case(fixture, project['id'], 'integration.real-projects', 'required', (), 90, profile['environment'], {})
    command = [str(runtime / 'bin/make'), project['target']]
    roots = {name: runtime / name for name in ('work', 'home', 'tmp')}
    row = {'id': project['id'], 'runs': [], 'differences': []}
    expected_input = expected_observation = None
    for index, binary in enumerate(binaries):
        guard_gnu = stop_on_unexpected_gnu and index < 2
        h.reset_workspace(case, runtime, binary)
        before = h.snapshot(roots)
        if expected_input is None:
            expected_input = before
            row['input'] = persist_part(parts, project['id'] + '-input', before)
        elif before != expected_input:
            raise h.HarnessError('configuration inputs changed between engines')
        environment = h.clean_environment(runtime, case.environment)
        options = {'snapshot_failed_run': False} if guard_gnu else {}
        value = observe(command, runtime, environment, case.timeout, **options)
        filesystem_complete = not guard_gnu or successful(value)
        if filesystem_complete:
            after = value.filesystem
            effects = {name: after.get(name) for name in sorted(before.keys() | after.keys())
                       if before.get(name) != after.get(name)}
            value = dataclasses.replace(value, filesystem=effects)
        errors = []
        if not successful(value):
            errors.append('configuration status/process bounds')
        if filesystem_complete:
            errors.extend(configuration_errors(profile, value))
        raw = raw_observation(value, filesystem_complete=filesystem_complete)
        part = persist_part(parts, f"{project['id']}-{index}-configuration", raw)
        row['runs'].append({'binary': str(binary), 'command': command, 'parts': [part], 'errors': errors})
        differing = []
        if expected_observation is None:
            expected_observation = value
        else:
            differing = h.differences(expected_observation, value)
            row['differences'].append([differing])
        if guard_gnu and (errors or differing):
            row['unexpected_gnu'] = {'run': index + 1, 'phase': 'configuration'}
            break
    row['passed'] = not any(run['errors'] for run in row['runs']) and not any(
        fields for pair in row['differences'] for fields in pair)
    return row


def zlib_relative_source_retry(step, work, files, command, watched):
    source = work / 'adler32.c'
    build = work / 'build'
    before = retained_file_metadata(work, [str(path.relative_to(work)) for path in build.iterdir()])
    target = command[-1]
    explicit_source = ['-W', '../adler32.c']
    query = step('relative-source-query', [*command[:-1], '-q', *explicit_source, target], expected_status=1)
    local = step('build-directory-query', [*command[:-1], '-q', '-W', 'adler32.c', target])
    plan = step('relative-source-plan', [*command[:-1], '-n', *explicit_source, target])
    expected_recipes = (b' -c -o adler32.o ../adler32.c', b'ar rcsD libz.a ', b'(ranlib libz.a || true)',
                        b' -o example ', b' -o minigzip ')
    recipes = plan.stdout.splitlines(keepends=True)
    if (any(value.stdout or value.stderr or value.filesystem != files for value in (query, local))
            or plan.stderr or plan.filesystem != files or len(recipes) != len(expected_recipes)
            or any(part not in recipe for part, recipe in zip(expected_recipes, recipes))
            or retained_file_metadata(work, before) != before):
        raise h.HarnessError('what-if must select one relative object and its archive and executable recipes')

    source_mode = stat.S_IMODE(source.stat().st_mode)
    contents = source.read_bytes()
    source.unlink()
    missing = dict(files)
    del missing['work/adler32.c']
    failed = step('relative-source-missing', command, expected_status=2)
    if (failed.stdout or failed.stderr != b"make: *** No rule to make target '../adler32.c', needed by 'adler32.o'.  Stop.\n"
            or failed.filesystem != missing or retained_file_metadata(work, before) != before):
        raise h.HarnessError('missing relative source must report the actual dependency and preserve all outputs')
    source.write_bytes(contents)
    source.chmod(source_mode)

    retried = step('relative-source-retry', command)
    after = retained_file_metadata(work, before)
    watched = set(watched)
    stale = sorted(name for name in watched if after[name]['mtime_ns'] <= before[name]['mtime_ns'])
    changed = sorted(name for name in before.keys() - watched if after[name] != before[name])
    # The archive's ranlib recipe is printed only by dry-run.
    visible_recipes = b''.join(recipes[:2] + recipes[3:])
    if retried.stdout != visible_recipes or retried.stderr or retried.filesystem != files or stale or changed:
        raise h.HarnessError(f'restored relative source must rebuild only the planned outputs: {stale=}, {changed=}')
    warm = step('relative-source-noop', command)
    if (warm.stdout != b"make: Nothing to be done for 'static'.\n" or warm.stderr
            or warm.filesystem != files
            or retained_file_metadata(work, after) != after):
        raise h.HarnessError('recovered out-of-tree build must remain unchanged through no-op')
    return {'before': before, 'after': after, 'rebuilt': sorted(watched)}


def main(argv=None, *, verify_reference=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--oracle', type=Path, default=ROOT / '.tools/oracle/bin/make')
    parser.add_argument('--oracle-profile', type=Path, default=oracle.PROFILE)
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--cache', type=Path, default=ROOT / '.tools/integration')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--bootstrap-only', action='store_true')
    parser.add_argument('--case', action='append')
    campaign_mode = parser.add_mutually_exclusive_group()
    campaign_mode.add_argument('--staged-gzip', action='store_true',
                               help='exercise the installed GNU gzip command family and uninstall/reinstall')
    campaign_mode.add_argument('--link-retry', action='store_true',
                               help='test recursive Lua link failure and retry in a separate campaign')
    campaign_mode.add_argument('--mixed-patch', action='store_true',
                               help='alternate GNU and rmake through the GNU Patch FIFO build')
    campaign_mode.add_argument('--mixed-lua', action='store_true',
                               help='alternate GNU and rmake at both Lua recursion levels through retry, test and clean')
    campaign_mode.add_argument('--gnu-sdk-module', action='store_true',
                               help='build and load a native module against the staged GNU Make SDK')
    campaign_mode.add_argument('--install-retry', action='store_true',
                               help='test a blocked zlib header installation and retry in the same stage')
    campaign_mode.add_argument('--mixed-lua-archive-retry', action='store_true',
                               help='recover a blocked Lua archive through mixed recursive FIFO builds')
    campaign_mode.add_argument('--zlib-consumer', action='store_true',
                               help='build and update a static client against the staged zlib headers and archive')
    campaign_mode.add_argument('--zlib-shared-consumer', action='store_true',
                               help='build and update a dynamically linked client against staged zlib')
    parser.add_argument('--cc', type=Path,
                        help='C compiler for explicitly selected profiles, or the downstream GNU Make SDK module')
    parser.add_argument('--stop-on-unexpected-gnu', action='store_true',
                        help='retain the first unexpected GNU phase and stop before any further project execution')
    args = parser.parse_args(argv)
    consumer_fixture = None
    if args.zlib_consumer:
        consumer_fixture = 'zlib-consumer'
    if args.zlib_shared_consumer:
        consumer_fixture = 'zlib-shared-consumer'
    if args.report is None:
        filename = 'staged-gzip.json' if args.staged_gzip else 'report.json'
        if args.link_retry:
            filename = 'retry.json'
        elif args.gnu_sdk_module:
            filename = 'gnu-sdk-module.json'
        elif args.install_retry:
            filename = 'install-retry.json'
        elif consumer_fixture:
            filename = f'{consumer_fixture}.json'
        elif args.mixed_lua:
            filename = 'mixed-lua.json'
        elif args.mixed_patch:
            filename = 'mixed-patch.json'
        args.report = ROOT / 'artifacts/integration' / filename
        if args.mixed_lua_archive_retry:
            args.report = args.report.with_name('mixed-lua-archive-retry.json')
    plan = json.loads(MANIFEST.read_text())
    if plan.get('schema_version') != 1:
        raise h.HarnessError('unknown integration manifest schema')
    cases = project_profiles(plan)
    if args.staged_gzip:
        if args.bootstrap_only or args.cc is not None:
            parser.error('--staged-gzip requires the pinned serial GNU gzip build and staged install')
        project, source = cases['gzip-1.14']
        cases = {'gzip-1.14': (dict(project, gzip_stage=True), source)}
    if args.link_retry or args.mixed_lua:
        if args.bootstrap_only or (args.mixed_lua and args.cc is not None):
            option = '--mixed-lua' if args.mixed_lua else '--link-retry'
            parser.error(f'{option} requires the pinned Lua build tools and inputs')
        cases = {name: cases[name] for name in LUA_PROFILES}
    if args.install_retry or consumer_fixture:
        if args.bootstrap_only:
            option = '--install-retry' if args.install_retry else f'--{consumer_fixture}'
            parser.error(f'{option} requires running the staged shared zlib build')
        cases = {ZLIB_SHARED: cases[ZLIB_SHARED]}
    if args.mixed_patch:
        if args.bootstrap_only or args.cc is not None:
            parser.error('--mixed-patch requires the pinned GNU Patch FIFO build tools and inputs')
        project, source = cases[PATCH_FIFO]
        cases = {PATCH_FIFO: (dict(project, mixed_patch=True), source)}
    if args.case and set(args.case) - cases.keys():
        parser.error('unknown exact project or profile')
    if args.mixed_lua_archive_retry:
        name = 'lua-5.4.9-parallel-fifo'
        if args.bootstrap_only or args.cc is not None or (args.case and set(args.case) != {name}):
            parser.error('--mixed-lua-archive-retry requires the pinned Lua FIFO build tools and inputs')
        case, source = cases[name]
        cases = {name: (dict(case, archive_retry=True), source)}
    compiler_profiles = GNU_SDK_PROFILES if args.gnu_sdk_module else ALTERNATE_CC_PROFILES
    if args.cc is not None and (
            args.bootstrap_only or not args.case or not set(args.case).issubset(compiler_profiles)):
        parser.error('--cc requires explicit --case selections from ' + ', '.join(compiler_profiles))
    if args.gnu_sdk_module:
        if args.bootstrap_only or (args.case and not set(args.case).issubset(GNU_SDK_PROFILES)):
            parser.error('--gnu-sdk-module requires a pinned GNU Make SDK profile')
        cases = {name: (dict(cases[name][0], sdk_module=True), cases[name][1]) for name in GNU_SDK_PROFILES}
    selected = [(case, source) for name, (case, source) in cases.items()
                if not args.case or name in args.case]
    sources = {source['id']: source for _, source in selected}
    compiler = Path('/usr/bin/cc')
    sdk_compiler = compiler
    try:
        if args.cc is not None:
            alternate = args.cc.resolve(strict=True)
            if not alternate.is_file() or not os.access(alternate, os.X_OK):
                raise h.HarnessError('selected C compiler is not executable')
            if args.gnu_sdk_module:
                sdk_compiler = alternate
            else:
                compiler = alternate
                selected = [(with_compiler(project, plan, compiler), source) for project, source in selected]
        if args.gnu_sdk_module:
            selected = [(dict(project, sdk_compiler=sdk_compiler), source) for project, source in selected]
        archives = {name: archive_for(source, args.cache) for name, source in sources.items()}
        if args.bootstrap_only:
            with tempfile.TemporaryDirectory(prefix='rmake-integration-source-check-') as tmp:
                for name, source in sources.items():
                    extract(source, archives[name], Path(tmp) / name)
                    print('Verified', name, source['archive_sha256'])
            return 0
        reference = args.oracle.resolve()
        if verify_reference is None:
            profile = oracle.verify(reference, args.oracle_profile)
        else:
            profile = verify_reference(reference)
        binaries = [reference, reference]
        if args.candidate:
            binaries.append(args.candidate.resolve())
        identities = [h.executable_identity(binary) for binary in binaries]
        if args.mixed_patch and args.candidate and identities[0]['sha256'] == identities[-1]['sha256']:
            raise h.HarnessError('--mixed-patch requires a candidate distinct from the GNU reference')
        compiler_identity = h.executable_identity(compiler)
        if args.gnu_sdk_module:
            sdk_compiler_identity = h.executable_identity(sdk_compiler)
        build_tools = {name: h.executable_identity(Path('/usr/bin') / name)
                       for name in ('cc', 'as', 'ar', 'ld')}
        if any(project['id'] == PATCH_SERIAL for project, _ in selected):
            build_tools['strip'] = h.executable_identity(Path(PATCH_STRIP))
        if any(project['id'] == 'gzip-1.14' for project, _ in selected):
            build_tools['ln'] = h.executable_identity(Path('/usr/bin/ln'))
    except (h.HarnessError, oracle.OracleError, OSError, ValueError) as error:
        if not args.bootstrap_only:
            # Keep the preflight error if the previous report is unwritable.
            with suppress(OSError):
                if args.report.is_file():
                    failed = {'classification': plan['classification'], 'manifest': plan,
                              'oracle_only': args.candidate is None,
                              'requested_profiles': [case['id'] for case, _ in selected],
                              'projects': [], 'passed': False, 'error': str(error)}
                    args.report.write_text(json.dumps(failed, indent=2) + '\n')
        raise
    args.report.parent.mkdir(parents=True, exist_ok=True)
    parts = Path(tempfile.mkdtemp(prefix=args.report.stem + '-raw-', dir=args.report.parent))
    report = {'classification': plan['classification'], 'manifest': plan,
              'tool_sha256': h.sha256_file(Path(__file__)), 'observer_sha256': h.sha256_file(Path(h.__file__)),
              'record_tool_sha256': h.sha256_file(Path(integration_records.__file__)),
              'reference_profile': profile['profile_id'],
              'affinity': sorted(os.sched_getaffinity(0)), 'oracle_only': args.candidate is None,
              'binaries': identities, 'compiler': compiler_identity, 'projects': []}
    if args.mixed_patch:
        report['classification'] = 'mixed recursive GNU Patch FIFO builds'
    report['host'] = {'python': sys.version, 'kernel': platform.uname()._asdict(),
                      'libc': platform.libc_ver(), 'locale': 'C'}
    if args.link_retry or args.mixed_lua:
        report['classification'] = ('mixed recursive Lua retry, test and clean rebuild' if args.mixed_lua
                                    else 'recursive Lua link failure and retry')
        report['expected_link_failure'] = {'returncode': 2, 'stdout_hex': '', 'stderr_hex': LUA_LINK_ERROR.hex()}
        report['failure_command'] = {'path': '/usr/bin/false', 'sha256': h.sha256_file(Path('/usr/bin/false'))}
    if args.mixed_lua_archive_retry:
        report['classification'] = 'mixed recursive Lua archive failure and retry'
        report['expected_archive_failure'] = {
            'returncode': 2, 'stdout_hex': '', 'stderr_hex': LUA_ARCHIVE_ERROR.hex()}
    if args.install_retry:
        report['classification'] = 'staged zlib installation failure and retry'
        report['expected_install_failure'] = {
            'returncode': 2, 'stdout_hex': cases[ZLIB_SHARED][0]['staged_install']['stdout_hex'],
            'stderr_hex': INSTALL_ERROR.hex()}
    if consumer_fixture:
        linkage = 'shared' if args.zlib_shared_consumer else 'static'
        report['classification'] = f'staged zlib {linkage} consumer and generated header dependencies'
    report['build_tools'] = build_tools
    if args.gnu_sdk_module:
        report['classification'] = 'staged GNU Make SDK and native module interoperability'
        report['sdk_module_compiler'] = sdk_compiler_identity
    shell = Path('/bin/sh').resolve()
    report['shell'] = {'path': str(shell), 'sha256': h.sha256_file(shell)}
    if args.staged_gzip:
        report['classification'] = 'GNU gzip staged commands and uninstall/reinstall'
    try:
        with tempfile.TemporaryDirectory(prefix='rmake-integration-') as tmp:
            root = Path(tmp)
            runtime = root / 'runtime'; runtime.mkdir()
            report['runtime_root'] = str(runtime)
            for project, source in selected:
                fixture = extract(source, archives[source['id']], root / (project['id'] + '-source'))
                configure_root = fixture
                if project['id'] == ZLIB_OUT_OF_TREE:
                    configure_root = fixture / 'build'
                    configure_root.mkdir()
                prepare = root / (project['id'] + '-prepare'); prepare.mkdir()
                for name in ('home', 'tmp'): (prepare / name).mkdir()
                configure_env = {**plan['environment'], 'CC': str(compiler), 'CFLAGS': '-O1 -g0'}
                if 'staged_install' in project:
                    configure_env['LDCONFIG'] = ':'
                launcher = None
                if args.cc is not None and not args.gnu_sdk_module and project['id'] in AUTOCONF_COMPILERS:
                    program, subdir_makefile = AUTOCONF_COMPILERS[project['id']]
                    launcher = autoconf_compiler_launcher(prepare, runtime, compiler, program)
                    configure_env['CC'] = launcher.name
                    if project['id'] in GNU_SDK_PROFILES:
                        project = dict(project, trace_compiler=True)
                environment = h.clean_environment(prepare, configure_env)
                if args.gnu_sdk_module:
                    module = fixture / 'sdk-module'
                    module.mkdir()
                    for name in ('Makefile', 'Load.mk', 'sdk_probe.c'):
                        source_file = MANIFEST.parent / 'gnu-sdk-module' / name
                        (module / name).write_bytes(source_file.read_bytes())
                preparation = None
                if project.get('configure'):
                    out, err, status, limit, leftovers = h.capture(project['configure'], configure_root, environment, 60)
                    prepared = {'stdout_hex': out.hex(), 'stderr_hex': err.hex(), 'status': status,
                                'limit': limit, 'leftovers': leftovers}
                    configured_cc = None
                    if launcher is not None:
                        if (status, limit, leftovers) == (0, None, False):
                            configured_cc = autoconf_compiler_binding(fixture, launcher.name, subdir_makefile)
                        prepared['compiler'] = {'launcher_sha256': h.sha256_file(launcher), 'command': configured_cc}
                    preparation = persist_part(parts, project['id'] + '-prepare', prepared)
                    error = None
                    if (status, limit, leftovers) != (0, None, False):
                        error = 'common configure preparation failed'
                    elif launcher is not None and configured_cc is None:
                        name = 'gzip' if project['id'] in GZIP_PROFILES else 'Make'
                        error = f'GNU {name} configure did not select one consistent compiler in its recursive Makefiles'
                    elif args.cc is not None and project['id'] in ZLIB_PROFILES and not zlib_compiler_matches(
                            configure_root / 'Makefile', compiler, shared='staged_install' in project):
                        error = 'zlib configure did not select the requested compiler and link command'
                    elif args.cc is not None and project['id'] in PATCH_PROFILES and not patch_compiler_matches(
                            fixture, compiler):
                        error = 'GNU Patch configure did not select the requested compiler in all recursive Makefiles'
                    elif args.gnu_sdk_module and b'CC = ' + os.fsencode(compiler) not in (
                            fixture / 'Makefile').read_bytes().splitlines():
                        error = 'GNU Make configure did not select the SDK compiler'
                    if error:
                        report['projects'].append({'id': project['id'], 'preparation': preparation,
                                                   'runs': [], 'differences': [], 'passed': False})
                        raise h.HarnessError(error)
                configuration = project.get('configuration')
                if configuration is None:
                    if consumer_fixture:
                        (fixture / 'consumer').mkdir()
                        for name in ('Makefile', 'check.c'):
                            source_file = MANIFEST.parent / consumer_fixture / name
                            (fixture / 'consumer' / name).write_bytes(source_file.read_bytes())
                    (fixture / 'empty.input').write_bytes(b'')
                    for path in fixture.rglob('*'):
                        if path.is_file() and not path.is_symlink(): os.utime(path, ns=(SOURCE_TIME, SOURCE_TIME))
                    h.validate_fixture(fixture)
                if args.link_retry or args.mixed_lua or args.mixed_lua_archive_retry:
                    row = link_retry_campaign(project, fixture, runtime, binaries, plan, parts, mixed=args.mixed_lua)
                elif configuration is not None and 'build' not in configuration:
                    row = configuration_campaign(project, fixture, runtime, binaries, parts,
                                                 stop_on_unexpected_gnu=args.stop_on_unexpected_gnu)
                else:
                    row = campaign(project, fixture, runtime, binaries, plan, parts,
                                   stop_on_unexpected_gnu=args.stop_on_unexpected_gnu,
                                   install_retry=args.install_retry, zlib_consumer=consumer_fixture is not None,
                                   shared_consumer=args.zlib_shared_consumer)
                row['preparation'] = preparation
                report['projects'].append(row)
                print(('PASS ' if row['passed'] else 'FAIL ') + project['id'], flush=True)
                args.report.write_text(json.dumps(report, indent=2) + '\n')
                if 'unexpected_gnu' in row:
                    break
        report['passed'] = all(row['passed'] for row in report['projects'])
    except (h.HarnessError, OSError, ValueError, tarfile.TarError) as error:
        report['passed'] = False
        report['error'] = str(error)
    args.report.write_text(json.dumps(report, indent=2) + '\n')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (h.HarnessError, oracle.OracleError, OSError, ValueError, tarfile.TarError) as error:
        raise SystemExit(f'integration: {error}') from None
