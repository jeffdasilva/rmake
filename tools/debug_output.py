#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Original strict debug-output profiles; exact GNU headers and predetermined paths."""
from __future__ import annotations
import argparse
import base64
from dataclasses import dataclass, field, replace
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import tomllib
from typing import Any

import conformance as h
import oracle as reference_oracle

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / 'tests/debug-output'
TOKEN = re.compile(b'@[A-Z_]+@')

GNU_HEADER = (
    b'GNU Make 4.4.1\nBuilt for x86_64-pc-linux-gnu\n'
    b'Copyright (C) 1988-2023 Free Software Foundation, Inc.\n'
    b'License GPLv3+: GNU GPL version 3 or later <https://gnu.org/licenses/gpl.html>\n'
    b'This is free software: you are free to change and redistribute it.\n'
    b'There is NO WARRANTY, to the extent permitted by law.\n'
)


@dataclass(frozen=True)
class Model:
    id: str
    files: dict[str, bytes]
    args: tuple[str, ...]
    environment: dict[str, str]
    expected: dict[str, Any]
    seen: bytes
    output: str = 'separate'
    updates: dict[str, bytes] = field(default_factory=dict)
    mtimes_ns: dict[str, int] = field(default_factory=dict)
    explicit_version_reference: bytes | None = None
    release_after: bytes | None = None
    release_sequence: tuple[tuple[str, bytes], ...] = ()
    sequential_workers: bool = False
    wait_after_first_reap: bool = False
    expected_mtimes_ns: dict[str, int] = field(default_factory=dict)


def safe_relative(name: str) -> Path:
    path = Path(name)
    if not name or path.is_absolute() or '..' in path.parts or '\0' in name:
        raise h.HarnessError('debug fixture path must stay inside its input directory')
    return path


def validate_release_sequence(model: Model, stdout: bytes) -> None:
    if model.release_after is not None:
        raise h.HarnessError('choose one held-worker release format')
    names = set()
    previous_end = 0
    for name, marker in model.release_sequence:
        prefix = name + '.'
        files = {prefix + 'started': b'started\n', prefix + 'release': b'yes\n', prefix + 'done': b'done\n'}
        forbidden = files.keys() | {prefix + 'started.tmp', prefix + 'release.tmp'}
        start = stdout.find(marker, previous_end)
        if (not re.fullmatch(r'[a-z][a-z0-9-]*', name) or name in names
                or not marker.endswith(b'\n') or stdout.count(marker) != 1 or start < 0
                or forbidden & model.files.keys() or any(model.updates.get(p) != v for p, v in files.items())):
            raise h.HarnessError('invalid ordered held-worker release boundary')
        previous_end = start + len(marker)
        names.add(name)


def _model_file(filename: str) -> list[Model]:
    data = tomllib.loads((SOURCES / filename).read_text())
    if data.get('schema_version') != 1:
        raise h.HarnessError('unsupported debug model schema')
    if any(row.get('modules') for row in data['models']):
        raise h.HarnessError('static debug profiles must not compile native modules')
    result = [Model(row['id'], {name: bytes.fromhex(value) for name, value in row['files'].items()},
                    tuple(row['args']), row['environment'], row['expected'],
                    bytes.fromhex(row['expected_seen_template_hex']), row.get('output', 'separate'),
                    {name: bytes.fromhex(value) for name, value in row.get('expected_file_updates', {}).items()},
                    row.get('mtimes_ns', {}),
                    bytes.fromhex(row['oracle_explicit_version_hex']) if 'oracle_explicit_version_hex' in row else None,
                    bytes.fromhex(row['release_after_stdout_hex']) if 'release_after_stdout_hex' in row else None,
                    tuple((name, bytes.fromhex(marker)) for name, marker in row.get('release_sequence', [])),
                    row.get('sequential_workers', False), row.get('wait_after_first_reap', False),
                    row.get('expected_mtimes_ns', {}))
              for row in data['models']]
    for model in result:
        for name, stamp in model.expected_mtimes_ns.items():
            safe_relative(name)
            if type(stamp) is not int:
                raise h.HarnessError('debug fixture expects integer nanosecond timestamps')
        stdout = bytes.fromhex(model.expected['stdout_template_hex'])
        stderr = bytes.fromhex(model.expected['stderr_template_hex'])
        if model.release_after is not None and (
            not model.release_after.endswith(b'\n') or stdout.count(model.release_after) != 1
            or {'started', 'started.tmp', 'release', 'release.tmp'} & model.files.keys()
            or model.updates.get('started') != b'started\n' or model.updates.get('release') != b'yes\n'
        ):
            raise h.HarnessError('invalid held-worker release boundary')
        if not isinstance(model.sequential_workers, bool) or (
            model.sequential_workers and not model.release_sequence
        ):
            raise h.HarnessError('sequential workers require an ordered release sequence')
        if not isinstance(model.wait_after_first_reap, bool) or (
            model.wait_after_first_reap and (len(model.release_sequence) < 2 or model.sequential_workers)
        ):
            raise h.HarnessError('waiting after the first reap requires overlapping workers')
        if model.release_sequence:
            validate_release_sequence(model, stdout)
        uses_version = b'@EXPLICIT_VERSION@' in stdout
        if uses_version != (model.explicit_version_reference is not None):
            raise h.HarnessError('explicit version reference and slot must agree')
        if b'@EXPLICIT_VERSION@' in stderr or (uses_version and
                (model.id != 'debug-invalid-before-version' or '--version' not in model.args
                 or stdout.count(b'@EXPLICIT_VERSION@') != 1)):
            raise h.HarnessError('explicit version branding is restricted to its one declared boundary')
    if len({model.id for model in result}) != len(result):
        raise h.HarnessError('duplicate debug profile ID')
    return result


def models() -> list[Model]:
    result = (_model_file('models.toml') + _model_file('extension.toml')
              + _model_file('child.toml') + _model_file('vpath.toml')
              + _model_file('gpath-completion.toml')
              + _model_file('parallel-revisits.toml')
              + _model_file('dispatch.toml') + _model_file('revisit.toml')
              + _model_file('prerequisite-wait.toml') + _model_file('post-reap.toml')
              + _model_file('wait-reap.toml') + _model_file('grouped-reap.toml')
              + _model_file('implicit-group-reap.toml') + _model_file('double-group-reap.toml')
              + _model_file('double-later-group.toml') + _model_file('double-goal-prune.toml')
              + _model_file('double-cached-replay.toml') + _model_file('initial-missing.toml')
              + _model_file('ordinary-double.toml') + _model_file('ordinary-cached.toml')
              + _model_file('mixed-active-group.toml') + _model_file('parallel-stop.toml')
              + _model_file('double-keep-going.toml') + _model_file('double-own-reap.toml')
              + _model_file('double-shared-prereq-reap.toml')
              + _model_file('double-wait-reap.toml')
              + _model_file('grouped-wait-frontiers.toml')
              + _model_file('grouped-single-wait-frontiers.toml')
              + _model_file('implicit-group-wait-reap.toml')
              + _model_file('implicit-group-wait-frontiers.toml')
              + _model_file('intermediate-inspection-wait.toml')
              + _model_file('notparallel-reap.toml') + _model_file('file-write-pass.toml')
              + _model_file('shell-pass.toml')
              + _model_file('later-file-write.toml') + _model_file('goal-own-wait.toml')
              + _model_file('ordinary-grouped-peer.toml') + _model_file('shared-goal-order.toml')
              + _model_file('recursive-question.toml')
              + _model_file('held-dispatch-failure.toml')
              + _model_file('remake-cache-phase.toml') + stem_limit_models() + assumed_old_models()
              + phony_assumption_models() + newer_query_models() + nested_source_models()
              + revisited_source_models() + reconsidered_source_models()
              + inferred_source_reinspection_models())
    if len({model.id for model in result}) != len(result):
        raise h.HarnessError('duplicate debug profile ID across model files')
    return result


def nested_source_models() -> list[Model]:
    """Two missing intermediates share an existing header and its unruled source."""
    start = (GNU_HEADER + b"Reading makefiles...\nReading makefile 'Makefile'...\n"
             b"Updating makefiles....\nUpdating goal targets....\nConsidering target file 'a'.\n")
    current = (start + b"Finished prerequisites of target file 'a'.\n"
               b" Prerequisite 'middle' of target 'a' does not exist.\nNo need to remake target 'a'.\n"
               b"Considering target file 'b'.\n  Considering target file 'h'.\n"
               b"  Finished prerequisites of target file 'h'.\n"
               b"   Prerequisite 'seed' is older than target 'h'.\n  No need to remake target 'h'.\n"
               b"Finished prerequisites of target file 'b'.\n"
               b" Prerequisite 'other' of target 'b' does not exist.\nNo need to remake target 'b'.\n")
    forced = (start + b" Considering target file 'middle'.\n  File 'middle' does not exist.\n"
              b"  Considering target file 'h'.\n   Considering target file 'seed'.\n"
              b"   Finished prerequisites of target file 'seed'.\n   No need to remake target 'seed'.\n"
              b"  Finished prerequisites of target file 'h'.\n   Prerequisite 'seed' is newer than target 'h'.\n"
              b"  Must remake target 'h'.\n  Target file 'h' needs to be remade under -q.\n"
              b" Finished prerequisites of target file 'middle'.\n Giving up on target file 'middle'.\n"
              b"Finished prerequisites of target file 'a'.\nGiving up on target file 'a'.\n")
    rows = (
        ('global', b'.SECONDARY:', ('a', 'b'), 5, 0, current),
        ('named', b'.SECONDARY: middle other h seed', ('a', 'b'), 5, 0, current),
        ('forced', b'.SECONDARY:', ('-B', 'a'), 12, 1, forced),
    )
    result = []
    for suffix, policy, args, seed_time, status, stdout in rows:
        makefile = (policy + b'\na: middle ; @:\nb: other ; @:\nmiddle other: h ; @:\nh: seed ; @:\n')
        files = {'Makefile': makefile, 'seed': b'source\n', 'h': b'header\n',
                 'a': b'first\n', 'b': b'second\n', 'seen': b'anchor\n'}
        seconds = {'Makefile': 0, 'seed': seed_time, 'h': 10, 'a': 20, 'b': 15, 'seen': 0}
        clocks = {key: (1_600_000_000 + value) * 1_000_000_000 for key, value in seconds.items()}
        result.append(Model('debug-nested-source-' + suffix, files,
                            ('-rR', '--no-print-directory', '--debug=v', '-q', *args), {},
                            {'exit_code': status, 'stdout_template_hex': stdout.hex(), 'stderr_template_hex': ''},
                            files['seen'], mtimes_ns=clocks, expected_mtimes_ns=clocks))
    return result


def revisited_source_models() -> list[Model]:
    """Two consumers reach the same unruled source through different middles."""
    files = {
        'Makefile': (b'.SECONDARY:\na: mid ; @$(file >>seen,a):\n'
                     b'b: other ; @$(file >>seen,b):\nmid other: h ; @$(file >>seen,$@):\n'),
        'a': b'first\n', 'b': b'second\n', 'h': b'source\n', 'seen': b'anchor\n',
    }
    start = (
        GNU_HEADER + b"Reading makefiles...\nReading makefile 'Makefile'...\n"
        b"Updating makefiles....\nUpdating goal targets....\nConsidering target file 'a'.\n"
        b"Finished prerequisites of target file 'a'.\n Prerequisite 'mid' of target 'a' does not exist.\n"
        b"No need to remake target 'a'.\nmake: 'a' is up to date.\nConsidering target file 'b'.\n"
    )
    current = (
        b"Finished prerequisites of target file 'b'.\n Prerequisite 'other' of target 'b' does not exist.\n"
        b"No need to remake target 'b'.\nmake: 'b' is up to date.\n"
    )
    stale = (
        b" Considering target file 'other'.\n  File 'other' does not exist.\n"
        b"  Considering target file 'h'.\n  Finished prerequisites of target file 'h'.\n"
        b"  No need to remake target 'h'.\n Finished prerequisites of target file 'other'.\n"
        b" Must remake target 'other'.\n Successfully remade target file 'other'.\n"
        b"Finished prerequisites of target file 'b'.\n Prerequisite 'other' of target 'b' does not exist.\n"
        b"Must remake target 'b'.\nSuccessfully remade target file 'b'.\n"
    )
    args = ('-rR', '--no-print-directory', '--debug=v', 'a', 'b')
    result = []
    for suffix, stamp, trace, seen, rule, seed in (
        ('current', 14, current, b'anchor\n', b'', None),
        ('stale', 6, stale, b'anchor\nother\nb\n', b'', None),
        ('empty-stem-current', 14, current, b'anchor\n', b'h%: ; @$(file >>seen,unexpected):\n', None),
        ('unrelated-pattern-stale', 6, stale, b'anchor\nother\nb\n',
         b'%.out: ; @$(file >>seen,unexpected):\n', None),
        ('recipe-less-current', 14, current, b'anchor\n', b'h: seed\n', 12),
        ('recipe-less-order-only', 14, current, b'anchor\n', b'h: | seed\n', 25),
        ('recipe-less-newer-input', 14, None, b'anchor\nmid\na\nother\nb\n', b'h: seed\n', 25),
    ):
        inputs = {**files, 'Makefile': files['Makefile'] + rule}
        seconds = {'Makefile': 0, 'a': 20, 'b': stamp, 'h': 10, 'seen': 0}
        if seed is not None:
            inputs['seed'] = b'input\n'
            seconds['seed'] = seed
        clocks = {name: (1_600_000_000 + age) * 1_000_000_000 for name, age in seconds.items()}
        expected_mtimes = {
            name: clock for name, clock in clocks.items() if name != 'seen' or seen == files['seen']
        }
        model_args = args if trace is not None else tuple(arg for arg in args if arg != '--debug=v')
        stdout = (start + trace).hex() if trace is not None else ''
        result.append(Model(
            'debug-revisited-source-' + suffix, inputs, model_args, {},
            {'exit_code': 0, 'stdout_template_hex': stdout, 'stderr_template_hex': ''},
            seen, mtimes_ns=clocks, expected_mtimes_ns=expected_mtimes,
        ))
    return result


def reconsidered_source_models() -> list[Model]:
    """A newer source makes both consumers stale through a recipe-less file."""
    makefile = (
        b'.SECONDARY:\na: mid ; @$(file >>seen,a):\nb: other ; @$(file >>seen,b):\n'
        b'mid other: h ; @$(file >>seen,$@):\nh: seed\n'
    )
    files = {
        'Makefile': makefile, 'a': b'first\n', 'b': b'second\n',
        'h': b'header\n', 'seed': b'input\n', 'seen': b'anchor\n',
    }
    start = (
        GNU_HEADER + b"Reading makefiles...\nReading makefile 'Makefile'...\n"
        b"Updating makefiles....\nUpdating goal targets....\nConsidering target file 'a'.\n"
        b" Considering target file 'mid'.\n  File 'mid' does not exist.\n"
        b"  Considering target file 'h'.\n   Considering target file 'seed'.\n"
        b"   Finished prerequisites of target file 'seed'.\n   No need to remake target 'seed'.\n"
        b"  Finished prerequisites of target file 'h'.\n   Prerequisite 'seed' is newer than target 'h'.\n"
        b"  No recipe for 'h' and no prerequisites actually changed.\n  No need to remake target 'h'.\n"
        b" Finished prerequisites of target file 'mid'.\n Must remake target 'mid'.\n"
    )
    middle = (
        b"Considering target file 'b'.\n Considering target file 'other'.\n  File 'other' does not exist.\n"
        b"  Considering target file 'h'.\n  File 'h' was considered already.\n"
        b" Finished prerequisites of target file 'other'.\n Must remake target 'other'.\n"
    )
    ordinary = (
        start + b" Successfully remade target file 'mid'.\nFinished prerequisites of target file 'a'.\n"
        b" Prerequisite 'mid' of target 'a' does not exist.\nMust remake target 'a'.\n"
        b"Successfully remade target file 'a'.\n" + middle
        + b" Successfully remade target file 'other'.\nFinished prerequisites of target file 'b'.\n"
        b" Prerequisite 'other' of target 'b' does not exist.\nMust remake target 'b'.\n"
        b"Successfully remade target file 'b'.\n"
    )
    question = (
        start + b" Target file 'mid' needs to be remade under -q.\nFinished prerequisites of target file 'a'.\n"
        b"Giving up on target file 'a'.\n" + middle
        + b" Target file 'other' needs to be remade under -q.\nFinished prerequisites of target file 'b'.\n"
        b"Giving up on target file 'b'.\n"
    )
    result = []
    built = b'anchor\nmid\na\nother\nb\n'
    for suffix, mode, status, trace, seen, seed, policy in (
        ('ordinary', (), 0, ordinary, built, 25, b'.SECONDARY:'),
        ('question', ('-q',), 1, question, b'anchor\nmid\nother\n', 25, b'.SECONDARY:'),
        ('what-if-global', ('-W', 'seed'), 0, ordinary, built, 5, b'.SECONDARY:'),
        ('what-if-named', ('-W', 'seed'), 0, ordinary, built, None, b'.SECONDARY: mid other h seed'),
    ):
        args = ('-rR', '--no-print-directory', '--debug=v', *mode, 'a', 'b')
        inputs = {**files, 'Makefile': makefile.replace(b'.SECONDARY:', policy, 1)}
        seconds = {'Makefile': 0, 'a': 20, 'b': 14, 'h': 10, 'seen': 0}
        if seed is None:
            del inputs['seed']
        else:
            seconds['seed'] = seed
        clocks = {name: (1_600_000_000 + age) * 1_000_000_000 for name, age in seconds.items()}
        expected_mtimes = {name: clock for name, clock in clocks.items() if name != 'seen'}
        result.append(Model(
            'debug-reconsidered-source-' + suffix, inputs, args, {},
            {'exit_code': status, 'stdout_template_hex': trace.hex(), 'stderr_template_hex': ''},
            seen, mtimes_ns=clocks, expected_mtimes_ns=expected_mtimes,
        ))
    return result


def inferred_source_reinspection_models() -> list[Model]:
    """The second consumer compares an inferred input's dependencies with its own clock."""
    makefile = (
        b'.SECONDARY:\na: mid ; @$(file >>seen,a):\nb: other ; @$(file >>seen,b):\n'
        b'mid other: h ; @$(file >>seen,$@):\nh: seed ; @$(file >>seen,h):\n'
    )
    header = (
        GNU_HEADER + b"Reading makefiles...\nReading makefile 'Makefile'...\n"
        b"Updating makefiles....\nUpdating goal targets....\nConsidering target file 'a'.\n"
    )
    input_visit = (
        b"    Considering target file 'input'.\n    Finished prerequisites of target file 'input'.\n"
        b"    No need to remake target 'input'.\n"
    )
    shared = (
        b"Finished prerequisites of target file 'a'.\n Prerequisite 'mid' of target 'a' does not exist.\n"
        b"No need to remake target 'a'.\nmake: 'a' is up to date.\n"
        b"Considering target file 'b'.\n  Considering target file 'h'.\n"
    )
    seed_visit = b"   Considering target file 'seed'.\n"
    seed_finish = (
        b"   Finished prerequisites of target file 'seed'.\n"
        b"    Prerequisite 'input' is newer than target 'seed'.\n"
        b"   Must remake target 'seed'.\n   Successfully remade target file 'seed'.\n"
    )
    h_finish = (
        b"  Finished prerequisites of target file 'h'.\n   Prerequisite 'seed' is older than target 'h'.\n"
    )
    h_current = b"  No need to remake target 'h'.\n"
    tail = (
        b"Finished prerequisites of target file 'b'.\n Prerequisite 'other' of target 'b' does not exist.\n"
        b"No need to remake target 'b'.\n"
    )
    prune = b"    Pruning file 'input'.\n"
    current = (
        header + input_visit + shared + prune + h_finish + h_current + tail
        + b"make: 'b' is up to date.\n"
    )
    stale = (
        header + input_visit + shared + prune + seed_visit + prune + seed_finish + h_finish
        + b"  Must remake target 'h'.\n  Successfully remade target file 'h'.\n" + tail
    )
    explicit = header + shared + seed_visit + input_visit + seed_finish + h_finish + h_current + tail
    files = {'a': b'first\n', 'b': b'second\n', 'h': b'header\n', 'seed': b'source\n',
             'input': b'input\n', 'seen': b'anchor\n'}
    result = []
    for suffix, kind, input_time, seen, trace in (
        ('current', b's%', 7, b'anchor\n', current),
        ('stale', b's%', 11, b'anchor\nseed\nh\n', stale),
        ('explicit-control', b'seed', 11, b'anchor\nseed\n', explicit),
    ):
        inputs = {**files, 'Makefile': makefile + kind + b': input ; @$(file >>seen,seed):\n'}
        times = {'Makefile': 0, 'a': 20, 'b': 14, 'h': 10, 'seed': 5, 'input': input_time, 'seen': 0}
        clocks = {name: (1_600_000_000 + age) * 1_000_000_000 for name, age in times.items()}
        expected_mtimes = {
            name: clock for name, clock in clocks.items() if name != 'seen' or seen == files['seen']
        }
        result.append(Model(
            'debug-inferred-source-reinspection-' + suffix, inputs,
            ('-rR', '--no-print-directory', '--debug=v', 'a', 'b'), {},
            {'exit_code': 0, 'stdout_template_hex': trace.hex(), 'stderr_template_hex': ''},
            seen, mtimes_ns=clocks, expected_mtimes_ns=expected_mtimes,
        ))
    return result


def newer_query_models() -> list[Model]:
    """A serial query can settle a regular secondary before its next occurrence."""
    start = GNU_HEADER + b"Reading makefiles...\n"
    goals = b"Updating makefiles....\nUpdating goal targets....\n"
    force = b"  Must remake target 'FORCE'.\n  Successfully remade target file 'FORCE'.\n"
    missing = b"   File 'FORCE' does not exist.\n"
    update = (b"  Prerequisite 'FORCE' of target 'hdr' does not exist.\n"
              b" Must remake target 'hdr'.\n")
    basic = start + goals + missing + force + update
    verbose = (start + b"Reading makefile 'Makefile'...\n" + goals
               + b"Considering target file 'out'.\n Considering target file 'hdr'.\n"
               b"  Considering target file 'FORCE'.\n" + missing
               + b"  Finished prerequisites of target file 'FORCE'.\n" + force
               + b" Finished prerequisites of target file 'hdr'.\n" + update)
    # Global .SECONDARY also revisits the forced input.
    global_verbose = verbose.replace(force, force + b"  Considering target file 'FORCE'.\n"
                                     b"  File 'FORCE' was considered already.\n")
    checked = b" Considering target file 'hdr'.\n"
    needs = b" Target file 'hdr' needs to be remade under -q.\n"
    failed = checked + b" Recently tried and failed to update file 'hdr'.\n"
    success = b" Successfully remade target file 'hdr'.\n"
    already = checked + b" File 'hdr' was considered already.\n"
    finished = b"Finished prerequisites of target file 'out'.\n"
    blocked = b"Giving up on target file 'out'.\n"
    newer = b" Prerequisite 'hdr' is newer than target 'out'.\n"
    older = b" Prerequisite 'hdr' is older than target 'out'.\n"
    query = b"Must remake target 'out'.\nTarget file 'out' needs to be remade under -q.\n"
    # Under global .SECONDARY the phony input is itself an intermediate.
    # Its repeat visit compares two missing timestamps.
    current = global_verbose.replace(
        b" Must remake target 'hdr'.\n",
        b" No recipe for 'hdr' and no prerequisites actually changed.\n"
        b" No need to remake target 'hdr'.\n")
    skip = b'\t@echo header\n'
    recurse = b'\t+@:\n'
    rows = (
        ('stop', (), skip, 2, verbose + needs + finished + blocked),
        ('keep', ('-k',), skip, 2, global_verbose + needs + failed + finished + blocked),
        ('keep-forced', ('-k', '-B'), skip, 3, global_verbose + needs + failed * 2 + finished + blocked),
        ('recursive', (), recurse, 1, verbose + success + finished + newer + query),
        ('forced', ('-B',), recurse, 1, verbose + success + finished + newer + query),
        ('repeat', (), recurse, 2, verbose + success + already + finished + newer + older + query),
        ('repeat-forced', ('-k', '-B'), recurse, 2,
         global_verbose + success + already + finished + newer + older + query),
        ('basic', ('-B',), recurse, 2, basic + success + newer + query),
        ('no-recipe', (), b'', 2, verbose + success + already + finished + newer * 2 + query),
        ('no-recipe-basic', (), b'', 2, basic + success + newer * 2 + query),
        ('no-recipe-global', ('-k',), b'', 2, current + already + finished + newer * 2 + query),
    )
    result = []
    for suffix, flags, recipe, count, stdout in rows:
        secondary = b'.SECONDARY:\n' if '-k' in flags else b'.SECONDARY: hdr\n'
        makefile = (b'.PHONY: FORCE\n' + secondary + b'out:' + b' hdr' * count
                    + b'\n\t@echo build\nhdr: FORCE\n' + recipe)
        files = {'Makefile': makefile, 'hdr': b'header\n', 'out': b'object\n', 'seen': b'anchor\n'}
        clocks = {key: 1_600_000_000_000_000_000 + i * 1_000_000_000 for i, key in enumerate(files)}
        debug = '--debug=b' if suffix.endswith('basic') else '--debug=v'
        result.append(Model('debug-newer-query-' + suffix, files,
                            ('-rR', '--no-print-directory', debug, '-q', *flags, '-W', 'hdr', 'out'), {},
                            {'exit_code': 1, 'stdout_template_hex': stdout.hex(), 'stderr_template_hex': ''},
                            files['seen'], mtimes_ns=clocks, expected_mtimes_ns=clocks))
    return result


def phony_assumption_models() -> list[Model]:
    """The direct phony visit and each forced intermediate visit are distinct."""
    start = GNU_HEADER + b"Reading makefiles...\nReading makefile 'Makefile'...\n"
    goals = b"Updating makefiles....\nUpdating goal targets....\n"
    parent = b"Considering target file 'out'.\n"
    header = (b"Considering target file 'hdr'.\n Considering target file 'src'.\n"
              b" Finished prerequisites of target file 'src'.\n No need to remake target 'src'.\n"
              b"Finished prerequisites of target file 'hdr'.\n Prerequisite 'src' is older than target 'hdr'.\n"
              b"No need to remake target 'hdr'.\n")
    nested = b''.join(b' ' + line for line in header.splitlines(keepends=True))
    cached = b" Considering target file 'hdr'.\n File 'hdr' was considered already.\n"
    prune = b" Pruning file 'hdr'.\n"
    finished = b"Finished prerequisites of target file 'out'.\n"
    newer = b" Prerequisite 'hdr' is newer than target 'out'.\n"
    query = b"Must remake target 'out'.\nTarget file 'out' needs to be remade under -q.\n"
    build = b"Must remake target 'out'.\nbuild\nSuccessfully remade target file 'out'.\n"
    forced = (nested.removesuffix(b" No need to remake target 'hdr'.\n")
              + b" Making 'hdr' due to always-make flag.\n Must remake target 'hdr'.\n")
    success = b" Successfully remade target file 'hdr'.\n"
    forced_parent = parent + forced + b"header\n" + success + cached + finished
    forced_query = (parent + forced + b" Target file 'hdr' needs to be remade under -q.\n"
                    + b" Considering target file 'hdr'.\n Recently tried and failed to update file 'hdr'.\n"
                    + finished + b"Giving up on target file 'out'.\n")
    old, new = ('-o', 'hdr'), ('-W', 'hdr')
    rows = (
        ('current', ('-q', *old), 0, parent + cached + finished
         + b" Prerequisite 'hdr' is older than target 'out'.\nNo need to remake target 'out'.\n"),
        ('missing', ('-q', *old), 1, parent + b" File 'out' does not exist.\n" + cached * 2 + finished + query),
        ('both', (*old, *new), 0, parent + cached * 2 + finished + newer + build),
        ('ordinary', ('-q', *new), 1, parent + nested + finished + newer + query),
        ('real', new, 0, parent + nested + cached + finished + newer + build),
        ('repeat', ('-q', *new), 1, parent + nested + prune + cached * 2 + finished + newer * 2 + query),
        ('named', ('-q', *new, 'hdr'), 1, header + parent + prune + cached + finished + newer + query),
        ('pipe', ('-q', '-j2', '--jobserver-style=pipe', *new), 1,
         parent + nested + cached + finished + newer + query),
        ('forced', ('-B', *new), 0, forced_parent + newer + build),
        ('forced-equal', ('-B', *new, '-W', 'out'), 0, forced_parent
         + b" Prerequisite 'hdr' is older than target 'out'.\nMaking 'out' due to always-make flag.\n" + build),
        ('forced-query', ('-B', '-q', *new), 1, forced_query),
        ('forced-query-repeat', ('-B', '-q', *new), 1, forced_query),
        ('forced-pipe', ('-B', '-n', '-j2', '--jobserver-style=pipe', *new), 0,
         parent + forced + b"echo header\n" + success + cached + finished + newer
         + b"Must remake target 'out'.\necho build\nSuccessfully remade target file 'out'.\n"),
    )
    result = []
    for suffix, options, status, body in rows:
        secondary = b'' if suffix == 'ordinary' else b'.SECONDARY: hdr\n'
        inputs = b'hdr hdr' if suffix in ('repeat', 'forced-query-repeat') else b'hdr'
        makefile = b'.PHONY: hdr\n' + secondary + b'out: ' + inputs + b'\n\t@echo build\nhdr: src\n\t@echo header\n'
        files = {'Makefile': makefile, 'src': b'source\n', 'hdr': b'header\n', 'seen': b'anchor\n'}
        if suffix != 'missing':
            files['out'] = b'object\n'
        clocks = {key: 1_600_000_000_000_000_000 + i * 1_000_000_000 for i, key in enumerate(files)}
        controller = b'Using jobserver controller 3,4\n' if '-j2' in options else b''
        stdout = start + controller + goals + body
        result.append(Model('debug-phony-assumed-' + suffix, files,
                            ('-rR', '--no-print-directory', '--debug=v', *options, 'out'), {},
                            {'exit_code': status, 'stdout_template_hex': stdout.hex(), 'stderr_template_hex': ''},
                            files['seen'], mtimes_ns=clocks, expected_mtimes_ns=clocks))
    return result


def assumed_old_models() -> list[Model]:
    """Exercise a compiler-style depfile with a byte spelling TOML cannot represent."""
    raw = b'raw\xff name.h'
    name = os.fsdecode(raw)
    escaped = raw.replace(b' ', b'\\ ')
    files = {'Makefile': b'-include main.d\nmain.o: main.c\n\t@echo build\n',
             'main.d': b'main.o: main.c ' + escaped + b'\n' + escaped + b':\n',
             'main.c': b'source\n', name: b'header\n', 'main.o': b'object\n', 'seen': b'anchor\n'}
    # The real header is newer. Neither -o nor -t should change any clock.
    mtimes = {key: 1_600_000_000_000_000_000 for key in files}
    mtimes['main.o'] += 10_000_000_000
    mtimes[name] += 20_000_000_000
    reading = (GNU_HEADER + b"Reading makefiles...\nReading makefile 'Makefile'...\n"
               b"Reading makefile 'main.d' (search path) (don't care) (no ~ expansion)...\n")
    visit = (b" Considering target file '%s'.\n File '%s' was considered already.\n" % (raw, raw))
    source = (b"Considering target file 'main.o'.\n Considering target file 'main.c'.\n"
              b" Finished prerequisites of target file 'main.c'.\n No need to remake target 'main.c'.\n"
              b" Pruning file 'main.c'.\n")
    checked = (b"Finished prerequisites of target file 'main.o'.\n"
               + b" Prerequisite 'main.c' is older than target 'main.o'.\n" * 2)
    older = b" Prerequisite '%s' is older than target 'main.o'.\n" % raw
    current = b"No need to remake target 'main.o'.\n"
    summary = b"make: 'main.o' is up to date.\n"
    models = []

    def add(suffix, args, stdout, extra=b'', status=0, makefile=None):
        body = makefile if makefile is not None else files['Makefile'] + extra
        models.append(Model('debug-old-file-' + suffix, {**files, 'Makefile': body},
                            ('-rR', '--no-print-directory', *args), {},
                            {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                             'stderr_template_hex': ''}, files['seen'],
                            mtimes_ns=mtimes, expected_mtimes_ns=mtimes))

    goals = b'Updating goal targets....\n'
    start = reading + b'Updating makefiles....\n' + goals
    unchanged = source + visit + checked + older + current
    add('serial', ('--debug=v', '-o', name, 'main.o'), start + unchanged + summary)
    add('dry-run', ('--debug=v', '-n', '--assume-old=' + name, 'main.o'), start + unchanged + summary)
    add('touch', ('--debug=v', '-t', '-o' + name, 'main.o'), start + unchanged + summary)
    add('pipe', ('--debug=v', '-j2', '--jobserver-style=pipe', '-o', name, 'main.o'),
        reading + b'Using jobserver controller 3,4\nUpdating makefiles....\n' + goals + unchanged + summary)
    add('repeat', ('--debug=v', '-q', '--old-file', name, 'main.o'),
        start + source + visit + b" Pruning file '%s'.\n" % raw + checked + older * 2 + current,
        b'main.o: ' + escaped + b'\n')
    add('named', ('--debug=v', '-q', '-o', name, name),
        start + b"Considering target file '%s'.\nFile '%s' was considered already.\n" % (raw, raw))
    add('remake', ('--debug=m,v', '-q', '-o', name, 'main.o'),
        reading + b"Updating makefiles....\n Considering target file 'Makefile'.\n"
        b" Finished prerequisites of target file 'Makefile'.\n No need to remake target 'Makefile'.\n"
        b" Considering target file 'main.d'.\n  Considering target file '%s'.\n"
        b"  File '%s' was considered already.\n Finished prerequisites of target file 'main.d'.\n"
        b"  Prerequisite '%s' is older than target 'main.d'.\n"
        b" No recipe for 'main.d' and no prerequisites actually changed.\n"
        b" No need to remake target 'main.d'.\n" % (raw, raw, raw) + goals + unchanged,
        b'main.d: ' + escaped + b'\n')
    secondary = b'.SECONDARY: ' + escaped + b'\n'
    add('secondary-current', ('--debug=v', '-q', '-o', name, 'main.o'),
        start + source + checked + older + current, secondary)
    add('secondary-forced', ('--debug=v', '-q', '-W', name, '-o', name, 'main.o'),
        start + source + visit + checked + b" Prerequisite '%s' is newer than target 'main.o'.\n" % raw
        + b"Must remake target 'main.o'.\nTarget file 'main.o' needs to be remade under -q.\n",
        secondary, status=1)
    add('live', ('-q', '-o', name, 'main.o'),
        b"  Pruning file '%s'.\n Finished prerequisites of target file 'main.c'.\n"
        b"  Prerequisite '%s' is older than target 'main.c'.\n"
        b" No recipe for 'main.c' and no prerequisites actually changed.\n"
        b" No need to remake target 'main.c'.\nFinished prerequisites of target file 'main.o'.\n" % (raw, raw)
        + older + b" Prerequisite 'main.c' is older than target 'main.o'.\n" + current,
        makefile=b'.SECONDEXPANSION:\nmain.o: ' + escaped + b' main.c\n\t@echo build\n'
        b'main.c: $$(eval MAKEFLAGS += --debug=v) ' + escaped + b'\n')
    return models


def stem_limit_models() -> list[Model]:
    """Use bounded spellings and no on-disk paths near the Linux limit."""
    header = GNU_HEADER + b'Reading makefiles...\nUpdating makefiles....\nUpdating goal targets....\n'

    def directory(length: int) -> bytes:
        prefix = (b'd' * 252 + b'/') * 16
        return prefix + b'e' * (length - len(prefix) - 1) + b'/'

    below, exact, above = (directory(length - 5) for length in (4095, 4096, 4097))
    rows = (
        ('short', b'', b'%.out', b'build', True, True),
        ('short-relative', b'virtual/', b'%.out', b'build', True, True),
        ('directory-below', below, b'%.out', b'build', True, True),
        ('directory-exact', exact, b'%.out', b'build', True, True),
        ('directory-above', above, b'%.out', b'build', False, True),
        ('slash-pattern-above', b'', b'head/%.out', above + b'build', False, True),
        ('long-literal-pattern', b'', above + b'%.out', b'build', True, True),
        ('quiet-rejects-before-expansion', above, b'%.out', b'build', False, False),
    )
    models = []
    for suffix, prefix, pattern, stem, selected, trace in rows:
        target = prefix + pattern.replace(b'%', stem)
        args = ('-rR', '--no-print-directory') + (('--debug=i',) if trace else ())
        secondary = b'' if trace else b'.SECONDEXPANSION:\nSIDE = $(info unexpected-expansion)\n'
        prerequisites = b'' if trace else b' $$(SIDE)'
        makefile = secondary + pattern + b':' + prerequisites + b'\n\t@$(info selected-implicit):\n'
        if not trace:
            makefile += b'.DEFAULT:\n\t@$(info selected-default):\n'
        status = 2 if trace and not selected else 0
        stat_error = b'make: stat: %s: File name too long\n' % target if len(target) >= 4096 else b''
        stderr = (stat_error + b"make: *** No rule to make target '%s'.  Stop.\n" % target
                  if status else stat_error * 2)
        stdout = b'selected-implicit\n' if selected else b'selected-default\n'
        if trace:
            label = pattern + b':'
            trying = b"  Trying pattern rule '%s' with stem '%s'.\n" % (label, stem)
            if selected:
                search = trying + b" Found implicit rule '%s' for '%s'.\n" % (label, target)
            else:
                rejected = trying + b"  Stem too long: '%s'.\n" % (prefix + stem)
                search = rejected + b'  Trying harder.\n' + rejected
                search += b" No implicit rule found for '%s'.\n" % target
            completion = stdout + b"Successfully remade target file '%s'.\n" % target if selected else b''
            stdout = (
                header + b" File '%s' does not exist.\n" % target
                + b" Looking for an implicit rule for '%s'.\n" % target + search
                + b"Must remake target '%s'.\n" % target + completion
            )
        models.append(Model('debug-stem-limit-' + suffix,
                            {'Makefile': makefile, 'seen': b'anchor\n'},
                            (*args, os.fsdecode(target)), {},
                            {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                             'stderr_template_hex': stderr.hex()},
                            b'anchor\n'))
    return models


def render(template: bytes, runtime: Path, explicit_version: bytes | None = None) -> bytes:
    """Paths come from the declared reset root, never from child output."""
    values = {b'@WORK@': os.fsencode(runtime / 'work'), b'@BIN@': os.fsencode(runtime / 'bin' / 'make')}
    if explicit_version is not None:
        values[b'@EXPLICIT_VERSION@'] = explicit_version
    def substitute(match: re.Match[bytes]) -> bytes:
        if match[0] not in values:
            raise h.HarnessError('unsupported debug template token: ' + match[0].decode())
        return values[match[0]]
    return TOKEN.sub(substitute, template)


def prepare(model: Model, directory: Path, runtime: Path) -> tuple[h.Case, dict[str, Any]]:
    directory.mkdir(mode=0o755)
    for name, value in model.files.items():
        target = directory / safe_relative(name)
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        target.write_bytes(render(value, runtime))
        target.chmod(0o644)
    for name, stamp in model.mtimes_ns.items():
        os.utime(directory / safe_relative(name), ns=(stamp, stamp))
    h.validate_fixture(directory)
    arguments = tuple(os.fsdecode(render(os.fsencode(argument), runtime)) for argument in model.args)
    environment = {key: os.fsdecode(render(os.fsencode(value), runtime)) for key, value in model.environment.items()}
    case = h.Case(directory, model.id, 'debug.output', 'required', arguments, 5, environment, {}, model.output)
    filesystem = h.snapshot({'work': directory})
    filesystem.update({name: {'type': 'directory', 'mode': 0o755} for name in ('home', 'tmp')})
    if 'seen' in model.updates and model.updates['seen'] != model.seen:
        raise h.HarnessError('conflicting ordered seen expectation')
    for name, value in {**model.updates, 'seen': model.seen}.items():
        relative = safe_relative(name)
        content = render(value, runtime)
        for parent in relative.parents:
            if parent != Path('.'):
                filesystem['work/' + str(parent)] = {'type': 'directory', 'mode': 0o755}
        key = 'work/' + str(relative)
        filesystem[key] = {'type': 'file', 'mode': filesystem.get(key, {}).get('mode', 0o644),
                           'size': len(content), 'sha256': hashlib.sha256(content).hexdigest(),
                           'content': base64.b64encode(content).decode()}
    return case, filesystem


def evidence(observation: h.Observation) -> dict[str, Any]:
    return dict(h.observation_json(observation), stdout_hex=observation.stdout.hex(), stderr_hex=observation.stderr.hex())


def assess(model: Model, case: h.Case, runtime: Path, filesystem: dict[str, Any],
           observations: list[h.Observation], versions: list[bytes | None] | None = None) -> dict[str, Any]:
    if len(observations) not in (2, 3):
        raise h.HarnessError('debug assessment requires GNU2 and optional candidate')
    versions = versions or [None] * len(observations)
    if len(versions) != len(observations):
        raise h.HarnessError('debug version calibration count must match observations')
    expected_errors = []
    for observation, version in zip(observations, versions):
        expected = {'exit_code': model.expected['exit_code'],
                    'stdout_hex': render(bytes.fromhex(model.expected['stdout_template_hex']), runtime, version).hex(),
                    'stderr_hex': render(bytes.fromhex(model.expected['stderr_template_hex']), runtime).hex()}
        expected_errors.append(h.expectation_errors(replace(case, expected=expected), observation))
    filesystem_errors = [observation.filesystem != filesystem for observation in observations]
    repeat = h.differences(observations[0], observations[1])
    # Whole anchored stream expectations above remain mandatory for each engine.
    # Only this declared explicit --version block permits different branding.
    compared = [replace(o, stdout=b'') for o in observations] if model.explicit_version_reference is not None else observations
    candidate = h.differences(compared[0], compared[2]) if len(observations) == 3 else None
    return {'passed': not any(expected_errors) and not any(filesystem_errors) and not repeat and not candidate,
            'expected_errors': expected_errors, 'filesystem_errors': filesystem_errors,
            'oracle_repeat_differences': repeat, 'candidate_differences': candidate,
            'observations': [evidence(observation) for observation in observations]}


def valid_explicit_version(observation: h.Observation, filesystem: dict[str, Any], reference: bytes | None = None) -> bool:
    forbidden = (b'Entering directory', b'Leaving directory', b'Considering target',
                 b'Reading makefile', b'Updating goal', b'EARLY', b'unknown debug', b'DEBUG_VERSION_READER')
    return (observation.returncode == 0 and not observation.stderr and not observation.limit
            and not observation.leftover_processes and observation.filesystem == filesystem
            and observation.stdout.startswith((b'GNU Make ', b'rmake '))
            and not any(marker in observation.stdout for marker in forbidden)
            and (reference is None or observation.stdout == reference))


def calibrate_version(binary: Path, root: Path, reference: bytes | None = None) -> tuple[bytes, list[dict[str, Any]]]:
    root.mkdir(mode=0o755)
    fixture = root / 'input'
    fixture.mkdir(mode=0o755)
    (fixture / 'Makefile').write_bytes(b'$(error DEBUG_VERSION_READER)\n')
    filesystem = h.snapshot({'work': fixture})
    filesystem.update({name: {'type': 'directory', 'mode': 0o755} for name in ('home', 'tmp')})
    runtime = root / 'runtime'
    runtime.mkdir(mode=0o755)
    case = h.Case(fixture, 'debug-explicit-version', 'debug.output', 'required', ('--version',), 5, {}, {})
    observations = [h.execute(case, runtime, binary) for _ in range(2)]
    records = [evidence(observation) for observation in observations]
    if not all(valid_explicit_version(observation, filesystem, reference) for observation in observations) or h.differences(*observations):
        raise h.HarnessError('invalid isolated explicit-version calibration: ' + json.dumps(records))
    return observations[0].stdout, records


def blocking_child_wait(proc: Path) -> bool:
    # Linux ABI syscall numbers for wait4, poll and ppoll.
    numbers = {'x86_64': (61, 7, 271), 'aarch64': (260, None, 73)}.get(os.uname().machine)
    if numbers is None:
        raise h.HarnessError('observing the held child wait requires Linux x86-64 or AArch64')
    if not (proc / 'stat').read_bytes().rpartition(b') ')[2].startswith(b'S '):
        return False
    try:
        fields = (proc / 'syscall').read_text().split()
    except (PermissionError, FileNotFoundError) as error:
        if proc.is_dir():
            raise h.HarnessError(f'cannot observe held make child through {proc / "syscall"}') from error
        return False
    if len(fields) != 9:
        return False
    number = int(fields[0])
    argument = int(fields[3], 0)
    wait4, poll, ppoll = numbers
    return (
        (number == wait4 and not argument & os.WNOHANG)
        or (number == poll and argument & 0xffffffff == 0xffffffff)
        or (number == ppoll and argument == 0)
    )


def execute_model(model: Model, case: h.Case, runtime: Path, binary: Path) -> h.Observation:
    sequence = tuple((name + '.', marker) for name, marker in model.release_sequence)
    if model.release_after is not None:
        sequence = (('', model.release_after),)
    if not sequence:
        return h.execute(case, runtime, binary)
    work = runtime / 'work'
    released = 0
    worker_starts: dict[int, bytes] = {}
    released_workers: set[int] = set()

    def release(parent: int, stdout: bytes) -> None:
        nonlocal released
        if released == len(sequence):
            return
        prefix, marker = sequence[released]
        expected_started = sequence[released:released + 1] if model.sequential_workers else sequence[released:]
        if marker not in stdout:
            return
        for name, _ in expected_started:
            started = work / (name + 'started')
            if not started.is_file():
                return
            content = started.read_bytes()
            if content != b'started\n':
                # Some worker recipes create the file before writing the marker.
                if b'started\n'.startswith(content):
                    return
                raise h.HarnessError('worker was not held at the declared boundary')
        if model.sequential_workers and any(
            (work / (name + 'started')).is_file() for name, _ in sequence[released + 1:]
        ):
            raise h.HarnessError('sequential worker started before its predecessor was released')
        if released and not (work / (sequence[released - 1][0] + 'done')).is_file():
            return
        if (work / (prefix + 'done')).exists():
            raise h.HarnessError('worker was not held at the declared boundary')
        if model.wait_after_first_reap:
            proc = Path('/proc', str(parent))
            try:
                children = {int(pid) for pid in (proc / 'task' / str(parent) / 'children').read_text().split()}
                if released:
                    if (children != worker_starts.keys() - released_workers
                            or any(Path('/proc', str(pid)).is_dir() for pid in released_workers)):
                        return
                elif len(children) != len(sequence):
                    return
                # The workers can publish their start markers while the parent
                # is still dispatching them. Hold the first release as well as
                # later releases until make is waiting for a child.
                if not blocking_child_wait(proc):
                    return

                starts = {
                    pid: Path('/proc', str(pid), 'stat').read_bytes().rpartition(b') ')[2].split()[19]
                    for pid in children
                }
                if released:
                    if any(worker_starts[pid] != stamp for pid, stamp in starts.items()):
                        return
                else:
                    worker_starts.update(starts)
                if len(children) == 1:
                    worker, = children
                else:
                    worker = int((work / (prefix + 'pid')).read_text())
                    if worker not in children:
                        return
                released_workers.add(worker)
            except (FileNotFoundError, ProcessLookupError):
                return
        temporary = work / (prefix + 'release.tmp')
        temporary.write_bytes(b'yes\n')
        temporary.chmod(0o644)
        temporary.rename(work / (prefix + 'release'))
        released += 1

    return h.execute(case, runtime, binary, observe=release)


def run_campaign(selected: list[Model], oracle: Path, candidate: Path | None, root: Path) -> dict[str, Any]:
    inputs = root / 'inputs'
    inputs.mkdir()
    runtime = root / 'runtime'
    runtime.mkdir()
    references = {model.explicit_version_reference for model in selected if model.explicit_version_reference is not None}
    if len(references) > 1:
        raise h.HarnessError('conflicting explicit GNU version references')
    oracle_version, oracle_calibration = calibrate_version(oracle, root / 'oracle-version', references.pop()) if references else (None, [])
    candidate_version, candidate_calibration = calibrate_version(candidate, root / 'candidate-version') if candidate is not None and oracle_version is not None else (None, [])
    records = []
    for model in selected:
        case, filesystem = prepare(model, inputs / safe_relative(model.id), runtime)
        timestamp_paths = {name: runtime / 'work' / safe_relative(name)
                           for name in model.expected_mtimes_ns}
        observations = []
        timestamps = []
        for binary in [oracle, oracle] if candidate is None else [oracle, oracle, candidate]:
            observations.append(execute_model(model, case, runtime, binary))
            if timestamp_paths:
                timestamps.append({name: path.stat().st_mtime_ns if path.exists() else None
                                   for name, path in timestamp_paths.items()})
        judgment = assess(model, case, runtime, filesystem, observations,
                          [oracle_version, oracle_version] + ([candidate_version] if candidate is not None else []))
        if timestamp_paths:
            judgment['expected_mtimes_ns'] = model.expected_mtimes_ns
            judgment['observed_mtimes_ns'] = timestamps
            judgment['passed'] &= all(stamps == model.expected_mtimes_ns for stamps in timestamps)
        records.append({'id': model.id, 'args': list(case.args), 'environment': case.environment,
                        'expected': model.expected, 'expected_seen_template_hex': model.seen.hex(),
                        'input_files_hex': {name: value.hex() for name, value in model.files.items()},
                        'input_mtimes_ns': model.mtimes_ns, 'expected_filesystem': filesystem,
                        'release_after_stdout_hex': model.release_after.hex() if model.release_after is not None else None,
                        **({'release_sequence': [[name, marker.hex()] for name, marker in model.release_sequence]}
                           if model.release_sequence else {}),
                        **({'sequential_workers': True} if model.sequential_workers else {}),
                        **({'wait_after_first_reap': True} if model.wait_after_first_reap else {}),
                        'output': model.output, 'oracle_explicit_version_hex': model.explicit_version_reference.hex() if model.explicit_version_reference is not None else None, **judgment})
        print(('PASS ' if judgment['passed'] else 'FAIL ') + model.id, flush=True)
    return {'classification': 'Original static debug-output oracle qualification; zero ordinary-ledger or exception credit' if candidate is None else 'Original static debug-output differential profile; ordinary-ledger credit is separate',
            'oracle_only': candidate is None, 'passed': all(row['passed'] for row in records),
            'runtime_path': str(runtime), 'explicit_version_calibrations': {'oracle': oracle_calibration, 'candidate': candidate_calibration},
            'totals': {'cases': len(records), 'pass': sum(row['passed'] for row in records), 'fail': sum(not row['passed'] for row in records)},
            'records': records}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--oracle', type=Path, default=ROOT / '.tools/oracle/bin/make')
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--oracle-only', action='store_true')
    parser.add_argument('--report', type=Path, default=ROOT / 'artifacts/debug-output/campaign.json')
    parser.add_argument('--case', action='append', default=[])
    args = parser.parse_args(argv)
    if args.oracle_only == (args.candidate is not None):
        parser.error('supply either --candidate or --oracle-only')
    report: dict[str, Any] = {'passed': False}
    try:
        available = models()
        unknown = set(args.case) - {model.id for model in available}
        if unknown:
            raise h.HarnessError('unknown debug cases: ' + ', '.join(sorted(unknown)))
        selected = [model for model in available if not args.case or model.id in args.case]
        reference_oracle.verify(args.oracle)
        identities = {'oracle': h.executable_identity(args.oracle, oracle=True)}
        if args.candidate is not None:
            identities['candidate'] = h.executable_identity(args.candidate)
        with tempfile.TemporaryDirectory(prefix='rmake-debug-output-') as temporary:
            report = run_campaign(selected, Path(identities['oracle']['path']),
                                  Path(identities['candidate']['path']) if args.candidate is not None else None,
                                  Path(temporary).resolve())
        report['identities'] = identities
        report['source_hashes'] = {'driver': h.sha256_file(Path(__file__)), 'models': h.sha256_file(SOURCES / 'models.toml'), 'extension': h.sha256_file(SOURCES / 'extension.toml'), 'child': h.sha256_file(SOURCES / 'child.toml'), 'conformance': h.sha256_file(ROOT / 'tools/conformance.py')}
        status = 0 if report['passed'] else 1
    except (h.HarnessError, reference_oracle.OracleError, OSError, ValueError, KeyError) as error:
        report.update(error=str(error), passed=False)
        print('ERROR ' + str(error), flush=True)
        status = 2
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + '\n')
    print('Debug output gate:', report.get('totals', {'error': True}), flush=True)
    return status


if __name__ == '__main__':
    raise SystemExit(main())
