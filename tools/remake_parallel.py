#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Controlled tests for makefile remake overlap, restart, and failure drain."""
from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from itertools import combinations
import json
import os
from pathlib import Path
import sys
import tempfile
import tomllib

import debug_output as debug
from debug_output import h, reference_oracle
from job_debug import proc_identity
from job_debug_load import compile_fixture
from load_limits import SOURCE as LOAD_SHIM_SOURCE


SOURCES = debug.ROOT / 'tests/remake-parallel'
ANCHOR = b'anchor\n'
BEFORE_FIRST = ANCHOR + b'read-\n'
BEFORE_SECOND = BEFORE_FIRST + b'left\n'
INPUT_TIME = 1_000_000_000_000_000_000
WORKERS = ('left', 'right')
WORKER_MARKERS = (('started', b'started\n'), ('release', b'yes\n'), ('done', b'done\n'))
BUILTIN_NAMED_QUERY = 'explicit-builtin-load-optional-parallel-named-mode-middle-q-pipe-2-slots-high'
PRIMARY_BARRIERS = (
    b" Considering target file 'Makefile'.\n Still updating file 'Makefile'.\n",
    b" Considering target file 'Makefile'.\n File 'Makefile' was considered already.\n",
    b" Considering target file 'right.gen'.\n Still updating file 'right.gen'.\n",
)
WAIT_CHANNELS = {'core_sys_select', 'do_wait', '__x64_sys_poll'}
X86_64 = os.uname().machine == 'x86_64'

MISSING = b'Makefile:2: generated.gen: No such file or directory\n'
LEFT_ERROR = b'make: *** [Makefile:7: left] Error 3\n'
RIGHT_ERROR = b'make: *** [Makefile:8: right] Error 4\n'
WAITING = b'make: *** Waiting for unfinished jobs....\n'
REMAKE_ERROR = b"Makefile:2: Failed to remake makefile 'generated.gen'.\n"


LOAD_HIGH = b'0 0 0 99/100 1\n'
LOAD_LOW = b'0 0 0 0/100 1\n'
NAMED_LOAD_BARRIER = (b" Still updating file 'named.gen'.\n"
                      b" Considering target file 'right.gen'.\n"
                      b" Still updating file 'right.gen'.\n")
NAMED_LOAD_RIGHT_BARRIER = (b" File 'named.gen' was considered already.\n"
                            b" Considering target file 'right.gen'.\n"
                            b" Still updating file 'right.gen'.\n")


@dataclass(frozen=True)
class LoadProfile:
    mode: str
    at_release: bytes
    trace: bytes
    second_trace: bytes | None = None


@dataclass(frozen=True)
class HeldModel:
    model: debug.Model
    overlap: bool
    before_second: bytes | None
    before_first: bytes = BEFORE_FIRST
    before_second_stdout: bytes | None = None
    load: LoadProfile | None = None
    before_first_stdout: bytes = b''
    release_order: tuple[str, str] = WORKERS
    before_primary: bytes | None = None
    before_primary_stdout: bytes = b''
    fifo_controller: bool = False
    second_stdout_barrier: bytes | None = None
    tail_stdout_barrier: bytes | None = None
    named_recipe: bytes | None = None
    named_parent_wait: bool = False
    stock_primary: bool = False
    stock_primary_mode: int | None = None
    stock_second_worker: str | None = None


def assumed_current_source_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    results = []
    same_clock = b'clock-1000000000 1000000000\n'
    changed_clock = b'clock-1000000001 1000000000\n'
    for context, transport in (
        ('current', 'pipe'), ('current', 'fifo'), ('unassumed', 'pipe'),
        ('optional-failure', 'fifo'), ('physical', 'pipe'),
    ):
        assumed = context != 'unassumed'
        worker_mode = {'optional-failure': 'fail', 'physical': 'include'}.get(context, 'quiet')
        source = (
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            '$(file >>seen,clock-$(shell stat -c %Y left.gen b.mk))\n'
            '-include left.gen b.mk\n'
            'ifeq ($(MAKE_RESTARTS),)\n'
            f'left.gen: left.seed ; @python3 worker.py left {worker_mode}\n'
            'right: ; @python3 worker.py right quiet\n'
            'else\n'
            'left.gen: ;\n'
            'right: ;\n'
            'endif\n'
            'b.mk:: | right stable ; @false\n'
            '.SECONDEXPANSION:\n'
            '%.mk: b.seed $$(file >>seen,search-$$(or $$(MAKE_RESTARTS),0)) ;\n'
        )
        files = {'Makefile': source.encode(), 'seen': ANCHOR, 'worker.py': worker,
                 'left.gen': b'# loaded\n', 'b.mk': b'# loaded\n', 'left.seed': b'new\n',
                 'b.seed': b'old\n', 'stable': b'current\n'}
        mtimes = dict.fromkeys(files, INPUT_TIME)
        mtimes.update({'left.seed': INPUT_TIME + 2_000_000_000,
                       'b.seed': INPUT_TIME - 1_000_000_000})
        before_first = BEFORE_FIRST + same_clock
        before_second = before_first + b'right\n' + (b'search-0\n' if assumed else b'')
        seen = before_second + b'left\n'
        updates = markers.copy()
        if context in ('current', 'physical'):
            seen += b'read-1\n' + (changed_clock if context == 'physical' else same_clock) + b'search-1\n'
        if context == 'physical':
            updates['left.gen'] = b'LEFT := loaded\n'
        args = ('-rR', '--no-print-directory', '-j2', '-k', f'--jobserver-style={transport}')
        if assumed:
            args += ('-W', 'b.mk')
        stdout = (b'left\n' if context == 'optional-failure' else b'') + b"make: 'b.mk' is up to date.\n"
        expected = {'exit_code': 0, 'stdout_template_hex': stdout.hex(), 'stderr_template_hex': ''}
        model = debug.Model(f'assumed-source-clock-{context}-{transport}', files, (*args, 'b.mk'),
                            {'GNUMAKEFLAGS': ''}, expected, seen, updates=updates, mtimes_ns=mtimes)
        results.append(HeldModel(model, True, before_second, before_first=before_first,
                                 before_second_stdout=b'', release_order=('right', 'left')))
    return results


def assumed_source_write_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    results = []
    before_first = BEFORE_FIRST + b'clock-1000000000\nloaded-\n'
    marker = b'settled-b\n'
    for context, transport, worker_mode, clock in (
        ('late-write', 'pipe', 'write-assumed-source', b'1000000002'),
        ('late-write', 'fifo', 'write-assumed-source', b'1000000002'),
        ('late-restore', 'pipe', 'restore-assumed-source', b'1000000000'),
        ('early-write', 'pipe', 'write-assumed-source', b'1000000002'),
        ('early-write', 'fifo', 'write-assumed-source', b'1000000002'),
        ('early-unassumed', 'pipe', 'write-assumed-source', b'1000000002'),
    ):
        source = (
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            '$(file >>seen,clock-$(shell stat -c %Y b.mk))\n'
            '-include left.gen b.mk marker.gen\n'
            '$(file >>seen,loaded-$(AFTER))\n'
            'ifeq ($(MAKE_RESTARTS),)\n'
            f'left.gen: left.seed ; @python3 worker.py left {worker_mode}\n'
            'right: ; @python3 worker.py right quiet\n'
            'marker.gen: marker.seed | b.mk ; @$(file >>seen,settled-b)printf "settled-b\\n"\n'
            'else\n'
            'left.gen: ;\n'
            'right: ;\n'
            'marker.gen: ;\n'
            'endif\n'
            'b.mk:: | right stable ; @false\n'
            '.SECONDEXPANSION:\n'
            '%.mk: b.seed $$(file >>seen,search-$$(or $$(MAKE_RESTARTS),0)) ;\n'
        )
        files = {'Makefile': source.encode(), 'seen': ANCHOR, 'worker.py': worker,
                 'left.gen': b'# loaded\n', 'b.mk': b'# loaded\n', 'left.seed': b'new\n',
                 'b.seed': b'old\n', 'stable': b'current\n',
                 'marker.gen': b'# marker\n', 'marker.seed': b'# marker\n'}
        mtimes = dict.fromkeys(files, INPUT_TIME)
        mtimes.update({'left.seed': INPUT_TIME + 2_000_000_000, 'b.seed': INPUT_TIME - 1_000_000_000,
                       'marker.seed': INPUT_TIME + 2_000_000_000})
        assumed = context != 'early-unassumed'
        if context.startswith('early-'):
            order = ('left', 'right')
            before_second = before_first + b'left\n'
            before_second_stdout = b''
            seen = before_second + b'right\n' + (b'search-0\n' if assumed else b'') + marker
        else:
            order = ('right', 'left')
            before_second = before_first + b'right\nsearch-0\n' + marker
            before_second_stdout = marker
            seen = before_second + b'left\n'
        if assumed:
            seen += b'read-1\nclock-' + clock + b'\nloaded-settled\nsearch-1\n'
        stdout = marker + b"make: 'b.mk' is up to date.\n"
        updates = {**markers, 'b.mk': b'AFTER := settled\n'}
        args = ('-rR', '--no-print-directory', '-j2', '-k', f'--jobserver-style={transport}')
        if assumed:
            args += ('-W', 'b.mk')
        expected = {'exit_code': 0, 'stdout_template_hex': stdout.hex(), 'stderr_template_hex': ''}
        model = debug.Model(f'assumed-source-clock-{context}-{transport}', files, (*args, 'b.mk'),
                            {'GNUMAKEFLAGS': ''}, expected, seen, updates=updates, mtimes_ns=mtimes)
        results.append(HeldModel(model, True, before_second, before_first=before_first,
                                 before_second_stdout=before_second_stdout,
                                 second_stdout_barrier=before_second_stdout or None,
                                 release_order=order))
    return results


def models(*, duplicate_reads: bool = False, include_load: bool = False) -> list[HeldModel]:
    worker = (SOURCES / 'worker.py').read_bytes()
    markers = {f'{name}.{suffix}': content for name in WORKERS for suffix, content in WORKER_MARKERS}
    if duplicate_reads:
        return duplicate_models(worker, markers)
    results = []
    for transport in ('pipe', 'fifo'):
        for mode in ('required-success', 'optional-success', 'serial-success',
                     'global-serial-success', 'optional-sibling-failure', 'optional-keep',
                     'required-sibling-failure', 'required-keep'):
            optional = mode.startswith('optional')
            success = mode.endswith('success')
            keep = mode.endswith('keep')
            serial = mode in ('serial-success', 'global-serial-success')
            directive = '-include' if optional else 'include'
            source = '.NOTPARALLEL:\n' if mode == 'global-serial-success' else ''
            source += '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            updates = markers.copy()
            before_second = BEFORE_SECOND
            if success:
                source += (
                    f'{directive} left.gen right.gen\n'
                    '.PHONY: all\n'
                    'all: ; @$(file >>seen,goal-$(LEFT)-$(RIGHT)):\n'
                    'left.gen: ; @python3 worker.py left include\n'
                    'right.gen: ; @python3 worker.py right include\n'
                )
                updates.update({'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'})
                seen = BEFORE_SECOND + b'right\nread-1\ngoal-loaded-loaded\n'
                stdout = stderr = b''
                status = 0
            else:
                source += (
                    f'{directive} generated.gen\n'
                    '.PHONY: all\n'
                    'all: ; @$(file >>seen,goal):\n'
                    'generated.gen: joined ; @$(error failed dependencies must prevent this recipe)\n'
                    'joined: left right ; @$(error failed dependencies must prevent this recipe)\n'
                    'left: ; @python3 worker.py left fail\n'
                    'right: ; @python3 worker.py right fail\n'
                )
                stdout = b'left\nright\n'
                if optional:
                    status, stderr = 0, b''
                    if keep:
                        seen = BEFORE_SECOND + b'right\ngoal\n'
                    else:
                        before_second += b'goal\n'
                        seen = before_second + b'right\n'
                else:
                    status = 2
                    stderr = MISSING + LEFT_ERROR
                    stderr += RIGHT_ERROR + REMAKE_ERROR if keep else WAITING + RIGHT_ERROR
                    seen = BEFORE_SECOND + b'right\n'
            files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR}
            jobs = '-j1' if mode == 'serial-success' else '-j2'
            args = ('-rR', '--no-print-directory', jobs, f'--jobserver-style={transport}')
            args += ('-k', 'all') if keep else ('all',)
            expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                        'stderr_template_hex': stderr.hex()}
            model = debug.Model(f'{mode}-{transport}', files, args, {'GNUMAKEFLAGS': ''}, expected,
                                seen, updates=updates, mtimes_ns=dict.fromkeys(files, INPUT_TIME))
            results.append(HeldModel(model, not serial, before_second))
    results += mixed_models(worker, markers)
    results += immediate_launch_models(worker, markers)
    results += shared_failure_models(worker, markers)
    results += duplicate_models(worker, markers)
    results += settled_mode_models(worker, markers)
    results += subdirectory_goal_models(worker, markers)
    results += inert_optional_mode_models(worker, markers)
    results += direct_optional_mode_models(worker, markers)
    for suffix, prerequisite in (('', ''), ('-normal-prerequisite', 'primer'),
                                 ('-order-only-prerequisite', '| primer')):
        results += grouped_optional_mode_models(worker, markers, suffix, prerequisite)
    results += grouped_prerequisite_mode_models(worker, markers)
    results += named_source_mode_models(worker, markers)
    results += assumed_current_source_models(worker, markers)
    results += assumed_source_write_models(worker, markers)
    results += named_double_colon_dry_run_models(worker, markers)
    results += failed_required_named_dry_models(worker, markers)
    results += assumed_named_dry_run_models(worker, markers)
    results += assumed_named_double_colon_dry_models(worker, markers)
    results += optional_assumed_dry_handoff_models(worker, markers)
    results += optional_assumed_dry_handoff_models(worker, markers, terminal=True)
    results += assumed_unnamed_dry_source_models(worker, markers)
    results += terminal_named_dry_clock_models(worker, markers)
    results += terminal_optional_named_dry_models(worker, markers)
    results += terminal_unrelated_assumption_dry_models(worker, markers)
    results += terminal_named_dry_tail_models(worker, markers)
    results += terminal_named_dry_failed_models(worker, markers)
    results += terminal_named_dry_forced_models(worker, markers)
    results += parallel_named_mode_models(worker, markers)
    results += primary_named_mode_models(worker, markers)
    results += primary_named_group_models(worker, markers)
    results += grouped_read_peer_question_models(worker, markers)
    results += grouped_unchanged_peer_models(worker, markers)
    results += grouped_unchanged_peer_models(worker, markers, implicit=True)
    results += grouped_double_unchanged_peer_models(worker, markers)
    results += late_include_chain_models(worker, markers)
    results += later_primary_named_mode_models(worker, markers)
    results += forced_named_include_models(worker, markers)
    results += primary_named_implicit_models(worker, markers)
    results += named_include_file_prerequisite_models(worker, markers)
    results += named_include_file_prerequisite_models(worker, markers, optional_effect='secondary')
    results += named_include_file_prerequisite_models(worker, markers, optional_effect='left-file')
    results += combined_touch_question_models(results)
    results += primary_shared_include_models(worker, markers)
    results += primary_named_wait_models(worker, markers)
    results += carried_optional_mode_models(worker, markers)
    results += shuffled_remake_models(results)
    if include_load:
        direct_load = load_models(worker, markers)
        results += direct_load
        results += load_direct_build_mode_models(direct_load)
        results += load_goal_summary_models(worker, markers)
        results += load_build_mode_models(results, markers)
        results += named_load_models(results)
    return results


def mixed_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    left_error = b'make: *** [Makefile:6: left.gen] Error 3\n'
    right_error = b'make: *** [Makefile:7: right.gen] Error 4\n'
    right_open_error = b'Makefile:3: right.gen: No such file or directory\n'
    left_open_error = b'Makefile:3: left.gen: No such file or directory\n'
    left_remake_error = b"Makefile:2: Failed to remake makefile 'left.gen'.\n"
    cases = (
        ('optional-first-failure', '-include left.gen\ninclude right.gen\n',
         right_open_error + right_error),
        ('required-first-failure', 'include left.gen\n-include right.gen\n',
         left_error + WAITING),
        ('optional-first-restart', '-include left.gen\ninclude right.gen\n', b''),
        ('required-pair', 'include left.gen\ninclude right.gen\n',
         right_open_error + left_error + WAITING + right_error),
        ('required-pair-reversed', 'include right.gen\ninclude left.gen\n',
         left_open_error + left_error + WAITING + right_error),
        ('optional-declaration-first', '-include right.gen\ninclude left.gen\n',
         left_open_error + left_error + WAITING),
        ('required-optional-keep', 'include left.gen\n-include right.gen\n',
         left_error + left_remake_error),
    )
    results = []
    for transport in ('pipe', 'fifo'):
        for name, directives, stderr in cases:
            restart = name.endswith('restart')
            source = (
                '$(file >>seen,read-$(MAKE_RESTARTS))\n'
                + directives +
                '.PHONY: all\n'
                'all: ; @$(file >>seen,goal-$(RIGHT)):\n'
            )
            if restart:
                source += 'ifeq ($(MAKE_RESTARTS),)\n'
            source += 'left.gen: ; @python3 worker.py left fail\n'
            updates = markers.copy()
            if restart:
                source += 'right.gen: ; @python3 worker.py right include\nendif\n'
                updates['right.gen'] = b'RIGHT := loaded\n'
                seen = BEFORE_SECOND + b'right\nread-1\ngoal-loaded\n'
                stdout, status = b'left\n', 0
            else:
                source += 'right.gen: ; @python3 worker.py right fail\n'
                seen = BEFORE_SECOND + b'right\n'
                stdout, status = b'left\nright\n', 2
            files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR}
            args = ('-rR', '--no-print-directory', '-j2', f'--jobserver-style={transport}')
            args += ('-k', 'all') if name.endswith('keep') else ('all',)
            expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                        'stderr_template_hex': stderr.hex()}
            model = debug.Model(f'mixed-{name}-{transport}', files, args, {'GNUMAKEFLAGS': ''},
                                expected, seen, updates=updates, mtimes_ns=dict.fromkeys(files, INPUT_TIME))
            results.append(HeldModel(model, True, BEFORE_SECOND))
    return results


def immediate_launch_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = ('$(file >>seen,read-$(MAKE_RESTARTS))\n'
              '.PHONY: all\n'
              'all: ; @$(file >>seen,goal):\n')
    spawn_error = b'make: ./missing-program: No such file or directory\n'
    failure = 'missing: ; @./missing-program\n'
    cases = (
        ('ignored-required', (
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            'include left.gen\ninclude right.gen\n'
            '.PHONY: all\nall: ; @$(file >>seen,goal):\n'
            'ifeq ($(MAKE_RESTARTS),)\n'
            'left.gen: ; @python3 worker.py left include\n'
            'right.gen:\n\t-@./missing-program\n'
            '\t@printf "RIGHT := loaded\\n" > "$@"\nendif\n'
        ), 0, b'', spawn_error
            + b'Makefile:3: right.gen: No such file or directory\n'
            + b'make: [Makefile:9: right.gen] Error 127 (ignored)\n',
         BEFORE_FIRST, BEFORE_SECOND + b'read-1\ngoal\n',
         {'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'}),
        ('optional-continues', header + (
            '-include generated.gen\n'
            'generated.gen: left missing third ; @$(error failed dependencies must prevent this recipe)\n'
            'left: ; @python3 worker.py left fail\n'
            'third: ; @$(file >>seen,third):\n'
        ) + failure, 0, b'left\n', spawn_error, BEFORE_FIRST + b'third\n',
         BEFORE_FIRST + b'third\nleft\ngoal\n', {}),
        ('optional-no-rule', header + (
            '-include generated.gen\n'
            'generated.gen: left missing third ; @$(error failed dependencies must prevent this recipe)\n'
            'left: ; @python3 worker.py left success\n'
            'third: ; @$(file >>seen,third):\n'
        ), 0, b'', b'', BEFORE_FIRST, BEFORE_SECOND + b'goal\n', {}),
        ('optional-wait', header + (
            '-include generated.gen\n'
            'generated.gen: left missing .WAIT third ; @$(error failed dependencies must prevent this recipe)\n'
            'left: ; @python3 worker.py left success\n'
            'third: ; @$(file >>seen,third):\n'
        ) + failure, 0, b'', spawn_error, BEFORE_FIRST, BEFORE_SECOND + b'goal\n', {}),
        ('required-drains', (
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            '-include left.gen\ninclude right.gen\n'
            '.PHONY: all\nall: ; @$(file >>seen,goal):\n'
            'left.gen: ; @python3 worker.py left include\n'
            'right.gen: ; @./missing-program\n'
        ), 2, b'', spawn_error + b'Makefile:3: right.gen: No such file or directory\n'
            + b'make: *** [Makefile:7: right.gen] Error 127\n' + WAITING,
         BEFORE_FIRST, BEFORE_SECOND, {'left.gen': b'LEFT := loaded\n'}),
    )
    left_markers = {name: data for name, data in markers.items() if name.startswith('left.')}
    results = []
    for transport in ('pipe', 'fifo'):
        for name, source, status, stdout, stderr, before_first, seen, updates in cases:
            files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR}
            args = ('-rR', '--no-print-directory', '-j2', f'--jobserver-style={transport}', 'all')
            expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                        'stderr_template_hex': stderr.hex()}
            model = debug.Model(f'immediate-{name}-{transport}', files, args, {'GNUMAKEFLAGS': ''},
                                expected, seen, updates={**left_markers, **updates},
                                mtimes_ns=dict.fromkeys(files, INPUT_TIME))
            results.append(HeldModel(model, False, None, before_first))
    return results


def shared_failure_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = (
        '$(file >>seen,read-$(MAKE_RESTARTS))\n'
        '-include unit.part\ninclude unit.index\n'
        '.PHONY: all\nall: ; @$(file >>seen,goal):\n'
    )
    forbidden = ' shared ; @$(error failed dependencies must prevent this recipe)\n'
    shared = 'shared: ; @python3 worker.py left fail\n'
    open_error = b'Makefile:3: unit.index: No such file or directory\n'
    needed = b"make: *** No rule to make target 'shared', needed by 'unit.index'."
    separate = 'unit.part:' + forbidden + 'unit.index:' + forbidden
    cases = (
        ('implicit', header + '%.part %.index:' + forbidden + shared, (), open_error + needed + b'  Stop.\n'),
        ('explicit', header + 'unit.part unit.index &:' + forbidden + shared, (), open_error + needed + b'  Stop.\n'),
        ('double-colon', header + 'unit.part unit.index &::' + forbidden + shared, (), open_error + needed + b'  Stop.\n'),
        ('separate', header + separate + shared, (), open_error + needed + b'  Stop.\n'),
        ('keep-going', header + separate + shared, ('-k',), open_error + needed
         + b"\nMakefile:3: Failed to remake makefile 'unit.index'.\n"),
        ('required-owner', header.replace('-include unit.part\ninclude unit.index\n',
                                          'include unit.part\n-include unit.index\n')
         + separate + shared, ('-k',), b'make: *** [Makefile:8: shared] Error 3\n'
         + b"Makefile:2: Failed to remake makefile 'unit.part'.\n"),
    )
    left_markers = {name: data for name, data in markers.items() if name.startswith('left.')}
    results = []
    for transport in ('pipe', 'fifo'):
        for name, source, flags, stderr in cases:
            files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR}
            args = ('-rR', '--no-print-directory', '-j2', f'--jobserver-style={transport}', *flags, 'all')
            expected = {'exit_code': 2, 'stdout_template_hex': b'left\n'.hex(),
                        'stderr_template_hex': stderr.hex()}
            model = debug.Model(f'shared-failure-{name}-{transport}', files, args, {'GNUMAKEFLAGS': ''},
                                expected, BEFORE_SECOND, updates=left_markers,
                                mtimes_ns=dict.fromkeys(files, INPUT_TIME))
            results.append(HeldModel(model, False, None))
    return results


def duplicate_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    required = 'include left.gen\n'
    optional = '-include left.gen\n'
    right = 'include right.gen\n'
    first_error = b'Makefile:2: left.gen: No such file or directory\n'
    second_error = b'Makefile:3: left.gen: No such file or directory\n'
    left_error = b'make: *** [Makefile:7: left.gen] Error 3\n'
    missing = b"make: *** No rule to make target 'left.gen'."
    nested_missing = b"make: *** No rule to make target 'left-step', needed by 'left.gen'."
    cases = (
        ('success-required', required + required + right, b''),
        ('success-optional-required', optional + required + right, b''),
        ('success-optional-only', optional + optional + right, b''),
        ('fail-optional-required', optional + required + right,
         first_error + missing + b'  Stop.\n' + WAITING),
        ('fail-optional-required-keep', optional + required + right,
         first_error + missing + b"\nMakefile:3: Failed to remake makefile 'left.gen'.\n"),
        ('fail-optional-required-with-right-first', right + optional + required,
         second_error + missing + b'  Stop.\n' + WAITING),
        ('fail-required-optional-with-right-first', right + required + optional,
         left_error + WAITING),
        ('fail-required-required-with-right-first', right + required + required,
         second_error + left_error + WAITING),
        ('fail-optional-required-nested', optional + required + right,
         first_error + nested_missing + b'  Stop.\n' + WAITING),
        ('fail-optional-only', optional + optional + right, b''),
    )
    results = []
    for transport in ('pipe', 'fifo'):
        for name, directives, stderr in cases:
            success = name.startswith('success-')
            source = (
                '$(file >>seen,read-$(MAKE_RESTARTS))\n'
                + directives +
                '.PHONY: all force\n'
                'all: ; @$(file >>seen,goal-$(words $(filter left.gen,$(MAKEFILE_LIST)))-$(LEFT)-$(RIGHT)):\n'
            )
            inputs = {'worker.py': worker, 'seen': ANCHOR}
            updates = markers.copy()
            if success:
                source += (
                    'left.gen: ; @python3 worker.py left include\n'
                    'right.gen: ; @python3 worker.py right include\n'
                )
                updates.update({'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'})
                seen = BEFORE_SECOND + b'right\nread-1\ngoal-2-loaded-loaded\n'
                stdout, status = b'', 0
            else:
                if name.endswith('-nested'):
                    source += (
                        'left.gen: left-step ; @$(error failed prerequisite escaped)\n'
                        'left-step: ; @python3 worker.py left fail\n'
                    )
                else:
                    source += 'left.gen: ; @python3 worker.py left fail\n'
                source += 'right.gen: force ; @python3 worker.py right hold\n'
                inputs['right.gen'] = b'RIGHT := loaded\n'
                seen = BEFORE_SECOND + b'right\n'
                status = 2 if stderr else 0
                if not status:
                    seen += b'goal-0--loaded\n'
                stdout = b'left\n'
            inputs['Makefile'] = source.encode()
            args = ('-rR', '--no-print-directory', '-j2', f'--jobserver-style={transport}')
            args += ('-k', 'all') if name.endswith('-keep') else ('all',)
            expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                        'stderr_template_hex': stderr.hex()}
            model = debug.Model(f'duplicate-{name}-{transport}', inputs, args, {'GNUMAKEFLAGS': ''},
                                expected, seen, updates=updates, mtimes_ns=dict.fromkeys(inputs, INPUT_TIME))
            results.append(HeldModel(model, True, BEFORE_SECOND))
    return results + alias_models(worker, markers)


def alias_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    create_left = 'left.gen: ; @python3 worker.py left include\n'
    cases = (
        ('normalized-success', 'include ./left.gen\ninclude ././left.gen\ninclude right.gen\n',
         create_left + 'right.gen: ; @python3 worker.py right include\n', {},
         {'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'},
         b'read-1\nlist-Makefile left.gen left.gen right.gen\n', b''),
        ('normalized-optional-required-fail', '-include ./left.gen\ninclude left.gen\ninclude right.gen\n',
         'left.gen: ; @python3 worker.py left fail\nright.gen: force ; @python3 worker.py right hold\n',
         {'right.gen': b'# existing right\n'}, {}, b'',
         b'Makefile:2: left.gen: No such file or directory\n'
         b"make: *** No rule to make target 'left.gen'.  Stop.\n" + WAITING),
        ('dot-dot-distinct-records', 'include left.gen\ninclude aliases/../left.gen\n',
         create_left + 'aliases/../left.gen: ; @python3 worker.py right hold\n',
         {'aliases/anchor': b'parent remains reachable\n'}, {'left.gen': b'LEFT := loaded\n'},
         b'read-1\nlist-Makefile left.gen aliases/../left.gen\n', b''),
    )
    results = []
    for transport in ('pipe', 'fifo'):
        for name, includes, recipes, seeds, generated, after_remake, stderr in cases:
            source = (
                '$(file >>seen,read-$(MAKE_RESTARTS))\n'
                + includes
                + '.PHONY: all force\n'
                'all: ; @$(file >>seen,list-$(MAKEFILE_LIST)):\n'
                + recipes
            )
            files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR, **seeds}
            args = ('-rR', '--no-print-directory', '-j2', f'--jobserver-style={transport}', 'all')
            expected = {
                'exit_code': 2 if stderr else 0,
                'stdout_template_hex': b'left\n'.hex() if stderr else '',
                'stderr_template_hex': stderr.hex(),
            }
            model = debug.Model(
                f'duplicate-{name}-{transport}', files, args, {'GNUMAKEFLAGS': ''}, expected,
                BEFORE_SECOND + b'right\n' + after_remake,
                updates={**markers, **generated}, mtimes_ns=dict.fromkeys(files, INPUT_TIME),
            )
            results.append(HeldModel(model, True, BEFORE_SECOND))
    return results


def settled_mode_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = '.DEFAULT_GOAL := all\n$(file >>seen,read-$(MAKE_RESTARTS))\n'
    ordinary = ('all: result\n'
                'result: ; @$(file >>seen,expanded-$(LEFT)-$(RIGHT))printf "ordinary\\n" > "$@"\n')
    independent = (
        'include left.gen right.gen\n'
        'left.gen: ; @python3 worker.py left include\n'
        'right.gen: ; @python3 worker.py right include\n'
    )
    named_prerequisite = (
        'include left.gen right.gen\n'
        'ifeq ($(MAKE_RESTARTS),)\n'
        'left.gen: named ; @:\n'
        'endif\n'
        'named: ; @python3 worker.py left include\n'
        'right.gen: ; @python3 worker.py right include\n'
    )
    required_failure = (
        'include generated.gen\n'
        'generated.gen: left right ; @$(error required failure must prevent this recipe)\n'
        'left: ; @python3 worker.py left fail\n'
        'right:\n'
        '\t@python3 worker.py right success\n'
        '\t@printf "right-tail\\n" >> seen\n'
    )
    required_error = (b'Makefile:3: generated.gen: No such file or directory\n'
                      b'make: *** [Makefile:5: left] Error 3\n')
    remake_error = b"Makefile:3: Failed to remake makefile 'generated.gen'.\n"
    loaded = {'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'}
    restarted = BEFORE_SECOND + b'right\nread-1\n'
    loaded_effects = restarted + b'expanded-loaded-loaded\n'
    modes = (
        ('n', 0, b'printf "ordinary\\n" > "result"\n', loaded_effects, {}),
        ('q', 1, b'', loaded_effects, {}),
        ('t', 0, b'touch result\n', restarted, {'result': b''}),
    )
    named_stdout = {'n': b'python3 worker.py left include\n', 'q': b'', 't': b'touch named\n'}
    results = []
    for transport in ('pipe', 'fifo'):
        for mode, status, stdout, seen, updates in modes:
            cases = (
                ('success', independent, (), status, stdout, b'', seen, {**loaded, **updates}),
                ('explicit-goal', independent, ('./all',), status, stdout, b'', seen,
                 {**loaded, **updates}),
                ('named-prerequisite', named_prerequisite, ('named', 'all'), status,
                 named_stdout[mode] + stdout, b'', seen,
                 {**loaded, **updates, **({'named': b''} if mode == 't' else {})}),
                ('required-stop', required_failure, (), 2, b'left\n', required_error + WAITING,
                 BEFORE_SECOND + b'right\nright-tail\n', {}),
                ('required-keep', required_failure, ('-k',), 2, b'left\n', required_error + remake_error,
                 BEFORE_SECOND + b'right\nright-tail\n', {}),
            )
            for name, source, flags, exit_code, out, err, effects, extra_files in cases:
                files = {'Makefile': (header + source + ordinary).encode(),
                         'worker.py': worker, 'seen': ANCHOR}
                args = ('-rR', '--no-print-directory', '-j2', f'--jobserver-style={transport}',
                        '-' + mode, *flags)
                expected = {'exit_code': exit_code, 'stdout_template_hex': out.hex(),
                            'stderr_template_hex': err.hex()}
                model = debug.Model(f'settled-mode-{name}-{mode}-{transport}', files, args,
                                    {'GNUMAKEFLAGS': ''}, expected, effects,
                                    updates={**markers, **extra_files},
                                    mtimes_ns=dict.fromkeys(files, INPUT_TIME))
                results.append(HeldModel(model, True, BEFORE_SECOND,
                                         before_second_stdout=b'left\n' if name.startswith('required-') else b''))
    return results


def subdirectory_goal_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    loaded = {'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'}
    restarted = BEFORE_SECOND + b'right\nread-1\n'
    results = []
    for transport in ('pipe', 'fifo'):
        for directive, role in (('include', 'required'), ('-include', 'optional')):
            for label, goal, operand, sources, prefix in (
                ('plain', 'build/result', 'build/result', 'left.gen right.gen', ''),
                ('normalized', 'obj/deep/result', './obj/deep/result', './left.gen ././right.gen', ''),
                ('qualified', 'cfg/result', './cfg/result', './cfg/left.gen cfg/right.gen', 'cfg/'),
            ):
                action = 'include-directory' if prefix else 'include'
                generated = {prefix + name: data for name, data in loaded.items()}
                source = (
                    '$(file >>seen,read-$(MAKE_RESTARTS))\n'
                    f'{directive} {sources}\n'
                    f'{prefix}left.gen: ; @python3 worker.py left {action}\n'
                    f'{prefix}right.gen: ; @python3 worker.py right {action}\n'
                    f'{goal}: ; @$(file >>seen,expanded-$(LEFT)-$(RIGHT))'
                    'printf "ordinary\\n" > "$@"\n'
                )
                parent = goal.rsplit('/', 1)[0]
                files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR,
                         f'{parent}/anchor': b'keep directory\n'}
                expanded = restarted + b'expanded-loaded-loaded\n'
                for mode, status, stdout, seen, updates in (
                    ('n', 0, f'printf "ordinary\\n" > "{goal}"\n'.encode(), expanded, {}),
                    ('q', 1, b'', expanded, {}),
                    ('t', 0, f'touch {goal}\n'.encode(), restarted, {goal: b''}),
                ):
                    args = ('-rR', '--no-print-directory', '-j2', f'--jobserver-style={transport}',
                            f'-{mode}', operand)
                    expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                                'stderr_template_hex': ''}
                    model = debug.Model(
                        f'subdirectory-goal-{role}-{label}-{mode}-{transport}', files, args,
                        {'GNUMAKEFLAGS': ''}, expected, seen, updates={**markers, **generated, **updates},
                        mtimes_ns=dict.fromkeys(files, INPUT_TIME),
                    )
                    results.append(HeldModel(model, True, BEFORE_SECOND, before_second_stdout=b''))
    return results


def inert_optional_mode_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = '$(file >>seen,read-$(MAKE_RESTARTS))\n'
    ordinary = ('all: result\n'
                'result: ; @$(file >>seen,ordinary-$(OPTIONAL))printf "ordinary\\n" > "$@"\n')
    optional = '-include optional.gen\n'
    independent = (
        'include left.gen right.gen\n'
        'left.gen: ; @python3 worker.py left include\n'
        'right.gen: ; @python3 worker.py right include\n'
    )
    controlled = (
        'include left.gen right.gen gate.gen\n{directive}'
        'ifeq ($(MAKE_RESTARTS),)\n'
        'left.gen: primer ; @python3 worker.py left {action}\n'
        'right.gen: primer ; @python3 worker.py right success\n'
        'gate.gen: primer ; @$(file >>seen,gate-expanded):\n'
        'endif\n'
    )
    generated = {'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'}
    old_optional = {'optional.gen': b'OPTIONAL := old\n'}
    new_optional = {'optional.gen': b'OPTIONAL := new\n'}
    required = {'left.gen': b'# left current\n', 'right.gen': b'# right current\n',
                'gate.gen': b'# gate current\n', 'primer': b'primer\n'}
    changed = {'left.gen': b'# changed\n'}
    expanded_gate = BEFORE_FIRST + b'gate-expanded\n'
    cases = (
        ('present', 'Makefile', optional + independent, old_optional, generated,
         BEFORE_FIRST, True, b'old'),
        ('missing', 'Makefile', optional + independent, {}, generated,
         BEFORE_FIRST, True, b''),
        ('worker-write', 'Makefile', controlled.format(directive=optional, action='write-optional'),
         required, new_optional, expanded_gate, False, b''),
        ('parse-write-after-read', 'Makefile',
         controlled.format(directive=optional + '$(file >optional.gen,OPTIONAL := new)\n', action='success'),
         {**required, **old_optional}, new_optional, expanded_gate, False, b'old'),
        ('worker-write-restart', 'Makefile',
         controlled.format(directive=optional, action='write-optional-restart'),
         required, {**changed, **new_optional}, expanded_gate, True, b'new'),
        ('fallback-write-restart', 'preload.mk',
         controlled.format(directive='', action='write-fallback-restart'),
         required, {**changed, 'Makefile': b'OPTIONAL := new\n'}, expanded_gate, True, b'new'),
    )
    modes = (
        ('n', 0, b'printf "ordinary\\n" > "result"\n', {}),
        ('q', 1, b'', {}),
        ('t', 0, b'touch result\n', {'result': b''}),
    )
    results = []
    for transport in ('pipe', 'fifo'):
        for name, reader, source, initial, updates, checkpoint, restart, value in cases:
            files = {reader: (header + source + ordinary).encode(), 'worker.py': worker,
                     'seen': ANCHOR, **initial}
            times = dict.fromkeys(files, INPUT_TIME)
            if 'primer' in files:
                times['primer'] += 2_000_000_000
            environment = {'GNUMAKEFLAGS': ''}
            if reader == 'preload.mk':
                environment['MAKEFILES'] = reader
            before_second = checkpoint + b'left\n'
            seen = before_second + b'right\n'
            if restart:
                seen += b'read-1\n'
            for mode, status, stdout, ordinary_updates in modes:
                args = ('-rR', '--no-print-directory', '-j2', f'--jobserver-style={transport}',
                        '-' + mode, 'all')
                expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                            'stderr_template_hex': ''}
                effects = seen if mode == 't' else seen + b'ordinary-' + value + b'\n'
                model = debug.Model(f'inert-optional-mode-{name}-{mode}-{transport}', files, args,
                                    environment, expected, effects,
                                    updates={**markers, **updates, **ordinary_updates}, mtimes_ns=times)
                results.append(HeldModel(model, True, before_second, checkpoint, before_second_stdout=b''))
    return results


def direct_optional_mode_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = '.DEFAULT_GOAL := all\n$(file >>seen,read-$(MAKE_RESTARTS))\n'
    ordinary = ('all: result\n'
                'result: ; @$(file >>seen,ordinary-$(LEFT)-$(RIGHT))printf "ordinary\\n" > "$@"\n')
    includes = '-include left.gen right.gen\n'
    success = (
        'left.gen: ; @python3 worker.py left include\n'
        'right.gen: ; @python3 worker.py right include\n'
    )
    failed = (
        'left.gen: ; @python3 worker.py left fail\n'
        'right.gen:\n'
        '\t@python3 worker.py right success\n'
        '\t@$(file >>seen,right-tail-expanded)printf "right-tail\\n" >> seen\n'
    )
    expanded = BEFORE_FIRST + b'right-tail-expanded\n'
    restarted = BEFORE_SECOND + b'right\nread-1\n'
    generated = {'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'}
    modes = (
        ('n', 0, b'printf "ordinary\\n" > "result"\n', {}),
        ('q', 1, b'', {}),
        ('t', 0, b'touch result\n', {'result': b''}),
    )
    cases = (
        ('success', includes + success, (), BEFORE_FIRST, restarted, b'', b'loaded-loaded', generated),
        ('mixed-success', '-include left.gen\ninclude right.gen\n' + success, (),
         BEFORE_FIRST, restarted, b'', b'loaded-loaded', generated),
        ('failed', includes + failed, (), expanded,
         expanded + b'left\nright\nright-tail\n', b'left\n', b'-', {}),
        ('failed-keep', includes + failed, ('-k',), expanded,
         expanded + b'left\nright\nright-tail\n', b'left\n', b'-', {}),
    )
    results = []
    for transport in ('pipe', 'fifo'):
        for name, source, flags, before_first, seen, prefix, value, updates in cases:
            files = {'Makefile': (header + source + ordinary).encode(), 'worker.py': worker,
                     'seen': ANCHOR}
            for mode, status, stdout, ordinary_updates in modes:
                for builtins in (False, True):
                    flags_for_builtins = () if builtins else ('-rR',)
                    ident = f'direct-optional-mode-{name}-{mode}-{transport}'
                    if builtins:
                        ident += '-builtins'
                    args = (*flags_for_builtins, '--no-print-directory', '-j2', f'--jobserver-style={transport}',
                            '-' + mode, *flags, 'all')
                    expected = {'exit_code': status, 'stdout_template_hex': (prefix + stdout).hex(),
                                'stderr_template_hex': ''}
                    effects = seen if mode == 't' else seen + b'ordinary-' + value + b'\n'
                    model = debug.Model(ident, files, args,
                                        {'GNUMAKEFLAGS': ''}, expected, effects,
                                        updates={**markers, **updates, **ordinary_updates},
                                        mtimes_ns=dict.fromkeys(files, INPUT_TIME))
                    held = HeldModel(model, True, before_first + b'left\n', before_first,
                                     before_second_stdout=prefix)
                    results.append(held)
                    if not builtins and name.endswith('success'):
                        for label, function, marker in (
                            ('file', b'$(file >>seen,right-effect)', b'right-effect\n'),
                            ('shell', b'$(shell true)', b''),
                        ):
                            makefile = files['Makefile'].replace(
                                b'right.gen: ; @python3',
                                b'right.gen: ; @' + function + b'python3', 1)
                            first = before_first + marker
                            variant = replace(model, id=f'{ident}-{label}-effect',
                                              files={**files, 'Makefile': makefile},
                                              seen=effects.replace(before_first, first, 1))
                            results.append(replace(held, model=variant, before_first=first,
                                                   before_second=first + b'left\n'))
    return results


def grouped_optional_mode_models(worker: bytes, markers: dict[str, bytes],
                                 suffix: str, prerequisite: str) -> list[HeldModel]:
    header = '.DEFAULT_GOAL := all\n$(file >>seen,read-$(MAKE_RESTARTS))\n'
    ordinary = ('all: result\n'
                'result: ; @$(file >>seen,ordinary-$(LEFT)-$(RIGHT)-$(PEER))'
                'printf "ordinary\\n" > "$@"\n')
    optional = '-include left.gen peer.gen\ninclude right.gen\n'
    required_peer = '-include left.gen\ninclude peer.gen right.gen\n'
    cases = (
        ('optional-peers', optional, False, False, False, b''),
        ('required-peer', required_peer, False, False, False, b''),
        ('right-first', 'include right.gen\n-include left.gen peer.gen\n',
         False, False, False, b''),
        ('optional-existing-peer', optional, False, True, False, b''),
        ('required-existing-peer', required_peer, False, True, False, b''),
        ('optional-failure', optional, True, False, False, b''),
        ('optional-failure-keep', optional, True, False, True, b''),
        ('required-peer-failure-keep', required_peer, True, False, True,
         b"Makefile:5: Failed to remake makefile 'peer.gen'.\n"),
    )
    modes = (
        ('n', 0, b'printf "ordinary\\n" > "result"\n', {}),
        ('q', 1, b'', {}),
        ('t', 0, b'touch result\n', {'result': b''}),
    )
    loaded = {'left.gen': b'LEFT := loaded\n', 'peer.gen': b'PEER := loaded\n',
              'right.gen': b'RIGHT := loaded\n'}
    restarted = BEFORE_SECOND + b'right\nread-1\n'
    results = []
    for transport in ('pipe', 'fifo'):
        for name, reads, failed, present, keep, stderr in cases:
            if failed:
                reads = 'ifeq ($(MAKE_RESTARTS),)\n' + reads + 'else\ninclude right.gen\nendif\n'
                recipe = f'left.gen peer.gen &: {prerequisite} ; @python3 worker.py left fail\n'
                prefix = b'left\n'
                value = b'--loaded-'
                updates = {'right.gen': loaded['right.gen']}
            else:
                recipe = (f'left.gen peer.gen &: {prerequisite} ; @python3 worker.py left include\n'
                          '\t@printf "PEER := loaded\\n" > peer.gen\n')
                prefix = b''
                value = b'-loaded-loaded-loaded'
                updates = loaded
            source = header + reads + recipe + 'right.gen: ; @python3 worker.py right include\n' + ordinary
            files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR}
            if present:
                files['peer.gen'] = b'PEER := initial\n'
            if prerequisite:
                files['primer'] = b'primer\n'
            times = dict.fromkeys(files, INPUT_TIME)
            if prerequisite:
                times['primer'] += 500_000_000
            for mode, status, stdout, ordinary_updates in modes:
                flags = ('-k',) if keep else ()
                args = ('-rR', '--no-print-directory', '-j2', f'--jobserver-style={transport}',
                        '-' + mode, *flags, 'all')
                expected = {'exit_code': status, 'stdout_template_hex': (prefix + stdout).hex(),
                            'stderr_template_hex': stderr.hex()}
                seen = restarted if mode == 't' else restarted + b'ordinary' + value + b'\n'
                ident = f'grouped-optional-mode-{name}-{mode}-{transport}{suffix}'
                model = debug.Model(ident, files, args, {'GNUMAKEFLAGS': ''}, expected, seen,
                                    updates={**markers, **updates, **ordinary_updates},
                                    mtimes_ns=times)
                results.append(HeldModel(model, True, BEFORE_SECOND, before_second_stdout=prefix))
    return results


def grouped_prerequisite_mode_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    both = '-include owner.gen peer.gen\n'
    owner = '-include owner.gen\n'
    mixed = '-include owner.gen\ninclude peer.gen\n'
    reverse = '-include peer.gen owner.gen\n'
    old = {'owner.gen': b'OWNER := old\n', 'peer.gen': b'PEER := old\n'}
    new = {'owner.gen': b'OWNER := new\n', 'peer.gen': b'PEER := new\n'}
    # The first release observes both prerequisites, except at an explicit barrier.
    # A retained read peer triggers a restart even when the recipe rewrites neither file.
    shapes = (
        ('optional', both, 'left right', 'left right', '', True, True),
        ('repeat-peer', '-include owner.gen peer.gen ./peer.gen\n', 'left | right', 'left', 'right', True, True),
        ('repeat-owner', '-include owner.gen ./owner.gen peer.gen\n', 'left right', 'left right', '', False, True),
        ('mixed', mixed, 'left | right', 'left', 'right', True, True),
        ('reversed', reverse, 'left right', 'left right', '', False, True),
        ('owner-only', owner, 'left | right', 'left', 'right', False, False),
        ('order-only', both, '| left right', '', 'left right', False, False),
        ('peer-goal', owner, 'left right', 'left right', '', True, True),
        ('barrier', owner, 'left .WAIT right', 'left right', '', True, True),
        ('nested', both, 'prepare', 'prepare', '', True, True),
    )
    results = []
    for label, reads, deps, normal, order, write, restart in shapes:
        goal = 'peer.gen' if label == 'peer-goal' else 'result'
        group = ('printf "OWNER := new\\n" > owner.gen; printf "PEER := new\\n" > peer.gen'
                 if write else ':')
        nested = 'prepare: left right\n' if label == 'nested' else ''
        source = (
            '$(file >>seen,read-$(MAKE_RESTARTS))\n' + reads
            + 'ifeq ($(MAKE_RESTARTS),)\n'
            + f'owner.gen peer.gen &: {deps}\n'
            + f'\t@$(file >>seen,group=[$^]|[$|]){group}\n'
            + nested
            + '.PHONY: left right\n'
            + 'left: ; @python3 worker.py left success\n'
            + 'right: ; @python3 worker.py right success\n'
            + 'endif\n'
            + 'result: ; @$(file >>seen,ordinary-$(OWNER)-$(PEER))printf "ordinary\\n" > "$@"\n'
        )
        files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR}
        if not write:
            files.update(old)
        settled = BEFORE_SECOND + b'right\n'
        if label != 'order-only':
            settled += f'group=[{normal}]|[{order}]\n'.encode()
        if restart:
            settled += b'read-1\n'
        value = b'new' if write else b'old'
        peer = b'' if reads == owner else value
        for transport in ('pipe', 'fifo'):
            for mode in 'nqt':
                args = ('-rR', '--no-print-directory', '-j2', f'--jobserver-style={transport}',
                        '-' + mode, goal)
                updates = {**markers, **(new if write else {})}
                seen = settled
                status = 0
                if goal == 'peer.gen':
                    stdout = b'' if mode == 'q' else b"make: Nothing to be done for 'peer.gen'.\n"
                elif mode == 't':
                    stdout = b'touch result\n'
                    updates['result'] = b''
                else:
                    seen += b'ordinary-' + value + b'-' + peer + b'\n'
                    status = int(mode == 'q')
                    stdout = b'' if mode == 'q' else b'printf "ordinary\\n" > "result"\n'
                expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                            'stderr_template_hex': ''}
                model = debug.Model(
                    f'grouped-prerequisite-mode-{label}-{mode}-{transport}', files, args,
                    {'GNUMAKEFLAGS': ''}, expected, seen, updates=updates,
                    mtimes_ns=dict.fromkeys(files, INPUT_TIME),
                )
                results.append(HeldModel(model, label != 'barrier', BEFORE_SECOND,
                                         before_second_stdout=b''))
    return results


def named_source_mode_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = '.DEFAULT_GOAL := all\n$(file >>seen,read-$(MAKE_RESTARTS))\n'
    rules = (
        'left.gen: ; @python3 worker.py left include\n'
        'right.gen: ; @python3 worker.py right include\n'
        'all: result\n'
        'result: ; @$(file >>seen,ordinary-$(LEFT)-$(RIGHT))printf "ordinary\\n" > "$@"\n'
    )
    right = {name: content for name, content in markers.items() if name.startswith('right.')}
    right['right.gen'] = b'RIGHT := loaded\n'
    read = BEFORE_FIRST + b'right\n'
    restarted = read + b'read-1\n'
    dry_command = b'python3 worker.py left include\n'
    touch_command = b'touch left.gen\n'
    current = b"make: 'left.gen' is up to date.\n"
    ordinary = b'printf "ordinary\\n" > "result"\n'
    missing = b"make: *** No rule to make target 'left.gen'."
    modes = (
        ('dry', '-n', False, 0, dry_command, dry_command + current + ordinary, b'',
         restarted + b'ordinary--loaded\n', {}),
        ('query', '-q', False, 1, b'', b'', b'', read + b'ordinary--\n', {}),
        ('touch', '-t', False, 0, touch_command, current + b'touch result\n', b'',
         restarted, {'left.gen': b'', 'result': b''}),
    )
    results = []
    for transport in ('pipe', 'fifo'):
        for directive in ('include', '-include'):
            cases = modes if directive == 'include' else (modes[0], modes[2],
                ('query', '-q', False, 2, b'', b'', missing + b'  Stop.\n', read, {}),
                ('query-keep', '-q', True, 1, b'', b'', missing + b'\n',
                 read + b'ordinary--\n', {}))
            files = {'Makefile': (header + directive + ' left.gen right.gen\n' + rules).encode(),
                     'worker.py': worker, 'seen': ANCHOR}
            policy = 'required' if directive == 'include' else 'optional'
            for name, flag, keep, status, prefix, suffix, stderr, seen, updates in cases:
                args = ('-rR', '--no-print-directory', '-j2', f'--jobserver-style={transport}', flag)
                if keep:
                    args += ('-k',)
                expected = {'exit_code': status, 'stdout_template_hex': (prefix + suffix).hex(),
                            'stderr_template_hex': stderr.hex()}
                model = debug.Model(f'named-source-mode-{policy}-{name}-{transport}', files,
                                    (*args, './left.gen', 'all'), {'GNUMAKEFLAGS': ''}, expected,
                                    seen, updates={**right, **updates},
                                    mtimes_ns=dict.fromkeys(files, INPUT_TIME))
                results.append(HeldModel(model, False, None, before_first_stdout=prefix,
                                         release_order=('right', 'left')))
    return results


def named_double_colon_dry_run_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    results = []
    command = b"printf 'named\\n'\n"
    summary = b"make: 'named.gen' is up to date.\n"
    clock = b'clock-1000000000 1000000000\n'
    read = BEFORE_FIRST + clock
    expanded = read + b'named-0\n'
    left_markers = {name: value for name, value in markers.items() if name.startswith('left.')}
    for context, transport, slots, separator, rewrite in (
        ('held', 'pipe', 2, '::', False),
        ('physical-tail', 'fifo', 2, '::', True),
        ('single-colon', 'fifo', 2, ':', True),
        ('serial', 'pipe', 1, '::', False),
    ):
        include_tail = ' tail.inc' if rewrite else ''
        action = 'include' if rewrite else 'quiet'
        source = (
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            '$(file >>seen,clock-$(shell stat -c %Y left.gen named.gen))\n'
            f'include left.gen named.gen{include_tail}\n'
            'ifeq ($(MAKE_RESTARTS),)\n'
            f'left.gen: left.seed ; @python3 worker.py left {action}\n'
            'else\n'
            'left.gen: ;\n'
            'endif\n'
            f'named.gen{separator} named.seed ; '
            "@$(file >>seen,named-$(or $(MAKE_RESTARTS),0))printf 'named\\n'\n"
            'tail.inc: ;\n'
        )
        files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR,
                 'left.gen': b'# already read\n', 'named.gen': b'# already read\n',
                 'left.seed': b'new\n', 'named.seed': b'new\n'}
        updates = left_markers.copy()
        if rewrite:
            files['tail.inc'] = b'# unchanged\n'
            updates['left.gen'] = b'LEFT := loaded\n'
        times = dict.fromkeys(files, INPUT_TIME)
        times.update(dict.fromkeys(('left.seed', 'named.seed'), INPUT_TIME + 2_000_000_000))
        parallel = slots > 1
        seen = expanded + b'left\n' if parallel else read + b'left\nnamed-0\n'
        if rewrite:
            seen += b'read-1\nclock-1000000001 1000000000\nnamed-1\n'
        stdout = command * (2 if rewrite else 1) + summary
        expected = {'exit_code': 0, 'stdout_template_hex': stdout.hex(), 'stderr_template_hex': ''}
        args = ('-rR', '--no-print-directory', f'-j{slots}', '-k', f'--jobserver-style={transport}',
                '-n', 'named.gen')
        model = debug.Model(f'named-double-colon-dry-run-{context}-{transport}', files, args,
                            {'GNUMAKEFLAGS': ''}, expected, seen, updates=updates, mtimes_ns=times)
        results.append(HeldModel(model, False, None, before_first=expanded if parallel else read,
                                 before_first_stdout=command if parallel else b''))
    return results


def failed_required_named_dry_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    command = b"printf 'named\\n' >> named.worked\n"
    summary = b"make: 'named.gen' is up to date.\n"
    error = b'make: *** [Makefile:5: left.gen] Error 3\n'
    report = b"Makefile:3: Failed to remake makefile 'left.gen'.\n"
    clock = b'clock-1000000000 1000000000\n'
    read = BEFORE_FIRST + clock
    expanded = read + b'named-0\n'
    left_markers = {name: value for name, value in markers.items() if name.startswith('left.')}
    results = []
    for context, transport, slots, separator, flag, restarts in (
        ('single', 'pipe', 2, ':', '-n', 1),
        ('double', 'fifo', 2, '::', '-n', 1),
        ('empty', 'pipe', 1, ':', '-n', 1),
        ('twice', 'pipe', 1, ':', '-n', 2),
        ('current', 'fifo', 2, ':', '-n', 0),
        ('sibling-success', 'pipe', 2, ':', '-n', 0),
        ('stop', 'pipe', 2, ':', '-n', 0),
        ('query', 'fifo', 2, ':', '-q', 0),
    ):
        if context == 'empty':
            recipe = ''
        else:
            recipe = "@$(file >>seen,named-$(or $(MAKE_RESTARTS),0))printf 'named\\n' >> named.worked"
        recheck = 'else ifeq ($(MAKE_RESTARTS),1)\nleft.gen: left.seed ; @false\n' if restarts == 2 else ''
        fail = context != 'sibling-success'
        action = 'fail' if fail else 'quiet'
        source = (
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            '$(file >>seen,clock-$(shell stat -c %Y left.gen named.gen))\n'
            'include left.gen named.gen tail.inc\n'
            'ifeq ($(MAKE_RESTARTS),)\n'
            f'left.gen: left.seed ; @python3 worker.py left {action}\n'
            f'{recheck}'
            'else\n'
            'left.gen: ;\n'
            'endif\n'
            f'named.gen{separator} named.seed ; {recipe}\n'
            'tail.inc: ;\n'
        )
        files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR,
                 'left.gen': b'# already read\n', 'named.gen': b'# already read\n',
                 'left.seed': b'new\n', 'named.seed': b'new\n', 'tail.inc': b'# unchanged\n'}
        times = dict.fromkeys(files, INPUT_TIME)
        times.update(dict.fromkeys(('left.seed', 'named.seed'), INPUT_TIME + 2_000_000_000))
        current = context == 'current'
        if current:
            times['named.seed'] = INPUT_TIME - 1_000_000_000
        keep_going = context != 'stop'
        query = flag == '-q'
        expands = bool(recipe) and not current
        expands_under_hold = expands and slots > 1
        before_first = expanded if expands_under_hold else read
        first_command = command if expands and not query else b''
        stdout = b'left\n' if fail else b''
        stdout = first_command + stdout if expands_under_hold else stdout + first_command
        stderr = error if fail else b''
        if fail and keep_going and not query:
            stderr += report
        if restarts == 2:
            stderr += b'make: *** [Makefile:7: left.gen] Error 1\n' + report
        seen = before_first + b'left\n'
        if expands and not expands_under_hold:
            seen += b'named-0\n'
        for restart in range(1, restarts + 1):
            seen += f'read-{restart}\n'.encode() + clock
            if expands:
                seen += f'named-{restart}\n'.encode()
            stdout += first_command
        status = 1 if query else 2 if fail and not restarts else 0
        if status == 0:
            stdout += summary
        expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                    'stderr_template_hex': stderr.hex()}
        args = ('-rR', '--no-print-directory', f'-j{slots}', '-k' if keep_going else '-S',
                f'--jobserver-style={transport}', flag, 'named.gen')
        model = debug.Model(f'failed-required-named-dry-{context}-{transport}', files, args,
                            {'GNUMAKEFLAGS': ''}, expected, seen, updates=left_markers, mtimes_ns=times)
        results.append(HeldModel(model, False, None, before_first=before_first,
                                 before_first_stdout=first_command if expands_under_hold else b''))
    return results


def assumed_named_dry_run_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    results = []
    summary = b"make: 'b.mk' is up to date.\n"
    before_first = BEFORE_FIRST + b'clock-1000000000 1000000000 1000000000\n'
    before_second = before_first + b'left\n'
    for context, transport, assumed, dry, slots, rewrite in (
        ('held', 'pipe', True, True, 2, False),
        ('physical', 'fifo', True, True, 2, True),
        ('unassumed', 'pipe', False, True, 2, False),
        ('ordinary', 'fifo', True, False, 2, False),
        ('serial', 'pipe', True, True, 1, False),
    ):
        action = 'include' if rewrite else 'quiet'
        sources = 'b.mk left.gen right.gen' if rewrite else 'left.gen b.mk right.gen'
        source = (
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            '$(file >>seen,clock-$(shell stat -c %Y left.gen b.mk right.gen))\n'
            f'include {sources}\n'
            'ifeq ($(MAKE_RESTARTS),)\n'
            'left.gen: left.seed ; @python3 worker.py left quiet\n'
            f'right.gen: right.seed ; @python3 worker.py right {action}\n'
            'else\n'
            'left.gen right.gen: ;\n'
            'endif\n'
            'b.mk: ; @$(file >>seen,named-ran)printf "named\\n"\n'
        )
        files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR,
                 'left.gen': b'# already read\n', 'b.mk': b'# already read\n',
                 'right.gen': b'# already read\n', 'left.seed': b'new\n', 'right.seed': b'new\n'}
        times = dict.fromkeys(files, INPUT_TIME)
        times.update(dict.fromkeys(('left.seed', 'right.seed'), INPUT_TIME + 2_000_000_000))
        updates = markers.copy()
        seen = before_second + b'right\n'
        if rewrite:
            updates['right.gen'] = b'RIGHT := loaded\n'
            seen += b'read-1\nclock-1000000000 1000000000 1000000001\n'
        args = ('-rR', '--no-print-directory', f'-j{slots}', '-k', f'--jobserver-style={transport}')
        if dry:
            args += ('-n',)
        if assumed:
            args += ('-W', 'b.mk')
        expected = {'exit_code': 0, 'stdout_template_hex': summary.hex(), 'stderr_template_hex': ''}
        model = debug.Model(f'assumed-named-dry-run-{context}-{transport}', files, (*args, 'b.mk'),
                            {'GNUMAKEFLAGS': ''}, expected, seen, updates=updates, mtimes_ns=times)
        results.append(HeldModel(model, slots > 1, before_second, before_first,
                                 before_second_stdout=b''))
    return results


def terminal_named_dry_clock_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    summary = b"make: 'b.mk' is up to date.\n"
    original_clock = b'clock-1000000000 1000000000\n'
    read = BEFORE_FIRST + original_clock
    left_markers = {name: value for name, value in markers.items() if name.startswith('left.')}
    results = []
    for context, transport, sources, slots, rewrite in (
        ('terminal', 'pipe', 'left.gen b.mk', 2, False),
        ('physical', 'fifo', 'left.gen b.mk', 2, True),
        ('expanded-empty', 'fifo', 'left.gen b.mk', 2, False),
        ('named-first', 'pipe', 'b.mk left.gen', 2, False),
        ('ordinary-tail', 'fifo', 'left.gen b.mk tail.inc', 2, False),
        ('serial', 'pipe', 'left.gen b.mk', 1, False),
    ):
        empty_tail = context == 'expanded-empty'
        continuation = '\t@$(file >>seen,tail-expanded)\n' if empty_tail else ''
        action = 'include' if rewrite else 'quiet'
        source = (
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            '$(file >>seen,clock-$(shell stat -c %Y left.gen b.mk))\n'
            f'include {sources}\n'
            'ifeq ($(MAKE_RESTARTS),)\n'
            f'left.gen: left.seed\n\t@python3 worker.py left {action}\n'
            f'{continuation}'
            'else\n'
            'left.gen: ;\n'
            'endif\n'
            'b.mk: ; @$(file >>seen,named-ran)printf "named\\n"\n'
            'tail.inc: ;\n'
        )
        files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR,
                 'left.gen': b'# already read\n', 'b.mk': b'# already read\n',
                 'left.seed': b'new\n', 'tail.inc': b'# unchanged\n'}
        times = dict.fromkeys(files, INPUT_TIME)
        times['left.seed'] += 2_000_000_000
        before_first = read + (b'tail-expanded\n' if empty_tail else b'')
        seen = before_first + b'left\n'
        updates = left_markers.copy()
        if rewrite:
            updates['left.gen'] = b'LEFT := loaded\n'
            seen += b'read-1\nclock-1000000001 1000000000\n'
        elif context == 'terminal':
            seen += b'read-1\n' + original_clock
        args = ('-rR', '--no-print-directory', '-n', f'-j{slots}',
                f'--jobserver-style={transport}', 'b.mk')
        expected = {'exit_code': 0, 'stdout_template_hex': summary.hex(), 'stderr_template_hex': ''}
        model = debug.Model(f'terminal-named-dry-clock-{context}-{transport}', files, args,
                            {'GNUMAKEFLAGS': ''}, expected, seen, updates=updates, mtimes_ns=times)
        results.append(HeldModel(model, False, None, before_first=before_first))
    return results


def terminal_unrelated_assumption_dry_models(
        worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    summary = b"make: 'tail.inc' is up to date.\n"
    clock = b'clock-1000000000 1000000000\n'
    refreshed_clock = b'clock-1000000001 1000000000\n'
    error = b'make: *** [Makefile:6: left.gen] Error 3\n'
    report = b"Makefile:3: Failed to remake makefile 'left.gen'.\n"
    left_markers = {name: value for name, value in markers.items() if name.startswith('left.')}
    results = []
    for context, transport in (
        ('clock', 'pipe'),
        ('continue', 'fifo'),
        ('simulate-write', 'pipe'),
        ('physical', 'fifo'),
        ('failed-keep', 'pipe'),
        ('failed-stop', 'fifo'),
        ('expanded-empty', 'pipe'),
        ('later-ordinary', 'fifo'),
        ('named-first', 'pipe'),
        ('prerequisite-physical', 'fifo'),
        ('no-assumption', 'pipe'),
    ):
        rewrite = context in ('physical', 'prerequisite-physical')
        fails = context.startswith('failed')
        stopping = context == 'failed-stop'
        expanded_empty = context == 'expanded-empty'
        sources = {
            'named-first': 'tail.inc left.gen',
            'later-ordinary': 'left.gen tail.inc other.inc',
        }.get(context, 'left.gen tail.inc')
        action = 'fail' if fails else 'include' if rewrite else 'quiet'
        tail = {
            'continue': b'printf "tail-ran\\n" >> seen',
            'simulate-write': b'touch -d @1000000001 left.gen',
            'expanded-empty': b'$(file >>seen,tail-expanded)',
        }.get(context, b'')
        continuation = f'\t@{tail.decode()}\n' if tail else ''
        source = (
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            '$(file >>seen,clock-$(shell stat -c %Y left.gen tail.inc))\n'
            f'include {sources}\n'
            'ifeq ($(MAKE_RESTARTS),)\n'
            'left.gen: left.seed\n'
            f'\t@python3 worker.py left {action}\n'
            f'{continuation}'
            'else\n'
            'left.gen: ;\n'
            'endif\n'
            'tail.inc other.inc: ;\n'
        )
        files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR,
                 'left.gen': b'# already read\n', 'left.seed': b'prerequisite\n',
                 'tail.inc': b'# named source\n', 'other.inc': b'# ordinary source\n'}
        times = dict.fromkeys(files, INPUT_TIME)
        times['left.seed'] += 2_000_000_000
        before_first = BEFORE_FIRST + clock
        if expanded_empty:
            before_first += b'tail-expanded\n'
        seen = before_first + b'left\n'
        updates = left_markers.copy()
        restart = context not in ('failed-stop', 'expanded-empty', 'later-ordinary', 'named-first')
        if restart:
            seen += b'read-1\n' + (refreshed_clock if rewrite else clock)
        if rewrite:
            updates['left.gen'] = b'LEFT := loaded\n'
        stdout = b'left\n' if fails else b''
        if tail and not expanded_empty:
            stdout += tail + b'\n'
        if not stopping:
            stdout += summary
        stderr = error + (b'' if stopping else report) if fails else b''
        args = ('-rR', '--no-print-directory', '-n', '-j2', '-S' if stopping else '-k',
                f'--jobserver-style={transport}')
        if context != 'no-assumption':
            args += ('-W', 'left.seed' if context == 'prerequisite-physical' else 'unused')
        expected = {'exit_code': 2 if stopping else 0, 'stdout_template_hex': stdout.hex(),
                    'stderr_template_hex': stderr.hex()}
        model = debug.Model(f'terminal-unrelated-assumption-dry-{context}-{transport}', files,
                            (*args, 'tail.inc'), {'GNUMAKEFLAGS': ''}, expected, seen,
                            updates=updates, mtimes_ns=times)
        results.append(HeldModel(model, False, None, before_first=before_first))
    return results


def terminal_optional_named_dry_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    clock = b'clock-1000000000 1000000000\n'
    new_clock = b'clock-1000000001 1000000000\n'
    summary = b"make: 'b.mk' is up to date.\n"
    error = b'make: *** [Makefile:7: left.gen] Error 3\n'
    report = b"Makefile:3: Failed to remake makefile 'left.gen'.\n"
    left_markers = {name: value for name, value in markers.items() if name.startswith('left.')}
    ordinary_tail = b'printf "tail-ran\\n" >> seen'
    physical_tail = b'touch -d @1000000001 left.gen'
    results = []
    for context, transport in (
        ('clock', 'pipe'),
        ('continuation', 'fifo'),
        ('simulated-write', 'pipe'),
        ('physical-head', 'fifo'),
        ('stop', 'fifo'),
        ('failed-keep', 'pipe'),
        ('failed-stop', 'fifo'),
        ('named-first', 'pipe'),
        ('later-ordinary', 'fifo'),
        ('required-current', 'pipe'),
        ('serial', 'fifo'),
    ):
        required = context == 'required-current'
        stopping = context in ('stop', 'failed-stop')
        fails = context.startswith('failed')
        rewrite = context == 'physical-head'
        directive = 'include' if required else '-include'
        reads = f'include left.gen\n{directive} b.mk\n'
        if context == 'named-first':
            reads = '-include b.mk\ninclude left.gen\n'
        elif context == 'later-ordinary':
            reads += 'include tail.inc\n'
        action = 'fail' if fails else 'include' if rewrite else 'quiet'
        tail = {'continuation': ordinary_tail, 'simulated-write': physical_tail}.get(context, b'')
        continuation = f'\t@{tail.decode()}\n' if tail else ''
        source = (
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            '$(file >>seen,clock-$(shell stat -c %Y left.gen b.mk))\n'
            f'{reads}'
            'ifeq ($(MAKE_RESTARTS),)\n'
            'left.gen: left.seed\n'
            f'\t@python3 worker.py left {action}\n'
            f'{continuation}'
            'else\n'
            'left.gen: ;\n'
            'endif\n'
            'b.mk tail.inc: ;\n'
        )
        files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR,
                 'left.gen': b'# already read\n', 'left.seed': b'prerequisite\n',
                 'b.mk': b'# existing current source\n', 'tail.inc': b'# ordinary source\n'}
        times = dict.fromkeys(files, INPUT_TIME)
        times['left.seed'] += 2_000_000_000
        before_first = BEFORE_FIRST + clock
        seen = before_first + b'left\n'
        updates = left_markers.copy()
        restart = context not in ('failed-stop', 'named-first', 'later-ordinary', 'serial')
        if restart:
            seen += b'read-1\n' + (new_clock if rewrite else clock)
        if rewrite:
            updates['left.gen'] = b'LEFT := loaded\n'
        stdout = b'left\n' if fails else b''
        if tail:
            stdout += tail + b'\n'
        if context != 'failed-stop':
            stdout += summary
        stderr = error + (b'' if stopping else report) if fails else b''
        args = ('-rR', '--no-print-directory', '-n', '-j1' if context == 'serial' else '-j2',
                '-S' if stopping else '-k', f'--jobserver-style={transport}', 'b.mk')
        expected = {'exit_code': 2 if context == 'failed-stop' else 0,
                    'stdout_template_hex': stdout.hex(), 'stderr_template_hex': stderr.hex()}
        model = debug.Model(f'terminal-optional-named-dry-{context}-{transport}', files, args,
                            {'GNUMAKEFLAGS': ''}, expected, seen, updates=updates, mtimes_ns=times)
        results.append(HeldModel(model, False, None, before_first=before_first))
    return results


def terminal_named_dry_tail_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    summary = b"make: 'b.mk' is up to date.\n"
    original_clock = b'clock-1000000000 1000000000\n'
    new_clock = b'clock-1000000001 1000000000\n'
    before_first = BEFORE_FIRST + original_clock
    left_markers = {name: value for name, value in markers.items() if name.startswith('left.')}
    print_tail = b'printf "left-tail\\n" >> seen'
    touch_tail = b'touch -d @1000000001 left.gen'
    results = []
    for context, transport, command, terminal, synced in (
        ('terminal', 'pipe', print_tail, True, False),
        ('physical', 'fifo', touch_tail, True, False),
        ('sync', 'pipe', print_tail, True, True),
        ('ordinary-tail', 'fifo', print_tail, False, False),
        ('ordinary-physical', 'pipe', touch_tail, False, False),
        ('stop', 'pipe', print_tail, True, False),
    ):
        stopping = context == 'stop'
        sources = 'left.gen b.mk' if terminal else 'left.gen b.mk tail.inc'
        action = 'fail' if stopping else 'quiet'
        source = (
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            '$(file >>seen,clock-$(shell stat -c %Y left.gen b.mk))\n'
            f'include {sources}\n'
            'ifeq ($(MAKE_RESTARTS),)\n'
            f'left.gen: left.seed\n\t@python3 worker.py left {action}\n'
            f'\t@{command.decode()}\n'
            'else\n'
            'left.gen: ;\n'
            'endif\n'
            'b.mk: ; @$(file >>seen,named-ran)printf "named\\n"\n'
            'tail.inc: ;\n'
        )
        files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR,
                 'left.gen': b'# already read\n', 'b.mk': b'# already read\n',
                 'left.seed': b'new\n', 'tail.inc': b'# unchanged\n'}
        times = dict.fromkeys(files, INPUT_TIME)
        times['left.seed'] += 2_000_000_000
        seen = before_first + b'left\n'
        stdout = summary
        stderr = b''
        if stopping:
            stdout = b'left\n'
            stderr = b'make: *** [Makefile:6: left.gen] Error 3\n'
        elif terminal:
            seen += b'read-1\n' + original_clock
            stdout = command + b'\n' + summary
        elif command == touch_tail:
            seen += b'read-1\n' + new_clock
        else:
            seen += b'left-tail\n'
        args = ('-rR', '--no-print-directory', '-n', '-j2', '-S' if stopping else '-k',
                f'--jobserver-style={transport}')
        if synced:
            args += ('-Otarget',)
        expected = {'exit_code': 2 if stopping else 0, 'stdout_template_hex': stdout.hex(),
                    'stderr_template_hex': stderr.hex()}
        model = debug.Model(f'terminal-named-dry-tail-{context}-{transport}', files, (*args, 'b.mk'),
                            {'GNUMAKEFLAGS': ''}, expected, seen, updates=left_markers, mtimes_ns=times)
        results.append(HeldModel(model, False, None, before_first=before_first))
    return results


def terminal_named_dry_failed_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    summary = b"make: 'b.mk' is up to date.\n"
    error = b'make: *** [Makefile:6: left.gen] Error 3\n'
    report = b"Makefile:3: Failed to remake makefile 'left.gen'.\n"
    original_clock = b'clock-1000000000 1000000000\n'
    new_clock = b'clock-1000000001 1000000000\n'
    read = BEFORE_FIRST + original_clock
    left_markers = {name: value for name, value in markers.items() if name.startswith('left.')}
    results = []
    for context, transport, tail, restart in (
        ('terminal', 'pipe', '', True),
        ('ordinary-continuation', 'fifo', '\t@printf "tail-ran\\n" >> seen\n', True),
        ('physical', 'fifo', '', True),
        ('stop', 'pipe', '', False),
        ('ordinary-after', 'fifo', '', False),
        ('expanded-empty', 'pipe', '\t@$(file >>seen,tail-expanded)\n', False),
    ):
        stopping = context == 'stop'
        rewrite = context == 'physical'
        action = 'include-fail' if rewrite else 'fail'
        sources = 'left.gen b.mk tail.inc' if context == 'ordinary-after' else 'left.gen b.mk'
        source = (
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            '$(file >>seen,clock-$(shell stat -c %Y left.gen b.mk))\n'
            f'include {sources}\n'
            'ifeq ($(MAKE_RESTARTS),)\n'
            f'left.gen: left.seed\n\t@python3 worker.py left {action}\n'
            f'{tail}'
            'else\n'
            'left.gen: ;\n'
            'endif\n'
            'b.mk: ; @$(file >>seen,named-ran)printf "named\\n"\n'
            'tail.inc: ;\n'
        )
        files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR,
                 'left.gen': b'# already read\n', 'b.mk': b'# already read\n',
                 'left.seed': b'new\n', 'tail.inc': b'# unchanged\n'}
        times = dict.fromkeys(files, INPUT_TIME)
        times['left.seed'] += 2_000_000_000
        before_first = read + (b'tail-expanded\n' if context == 'expanded-empty' else b'')
        seen = before_first + b'left\n'
        stdout = b'left\n'
        if restart:
            seen += b'read-1\n' + (new_clock if rewrite else original_clock)
            stdout += summary
        updates = left_markers.copy()
        if rewrite:
            updates['left.gen'] = b'LEFT := loaded\n'
        stderr = error if stopping else error + report
        args = ('-rR', '--no-print-directory', '-n', '-j2', '-S' if stopping else '-k',
                f'--jobserver-style={transport}', 'b.mk')
        expected = {'exit_code': 0 if restart else 2, 'stdout_template_hex': stdout.hex(),
                    'stderr_template_hex': stderr.hex()}
        model = debug.Model(f'terminal-named-dry-failed-{context}-{transport}', files, args,
                            {'GNUMAKEFLAGS': ''}, expected, seen, updates=updates, mtimes_ns=times)
        results.append(HeldModel(model, False, None, before_first=before_first))
    return results


def assumed_named_double_colon_dry_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    summary = b"make: 'b.mk' is up to date.\n"
    original_clock = b'clock-1000000000 1000000000 1000000000\n'
    before_first = BEFORE_FIRST + original_clock
    before_second = before_first + b'left\n'
    results = []
    for context, transport, stale, optional, dry, slots in (
        ('current', 'pipe', False, False, True, 2),
        ('stale', 'fifo', True, False, True, 2),
        ('physical', 'pipe', True, False, True, 2),
        ('stale-failed', 'fifo', True, False, True, 2),
        ('current-failed', 'pipe', False, False, True, 2),
        ('optional-current', 'fifo', False, True, True, 2),
        ('ordinary-current', 'pipe', False, False, False, 2),
        ('serial-current', 'pipe', False, False, True, 1),
    ):
        fails = context.endswith('failed')
        physical = context == 'physical'
        action = 'fail' if fails else 'include' if physical else 'quiet'
        directive = '-include' if optional else 'include'
        source = (
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            '$(file >>seen,clock-$(shell stat -c %Y left.gen b.mk right.gen))\n'
            f'{directive} left.gen b.mk right.gen\n'
            'ifeq ($(MAKE_RESTARTS),)\n'
            'left.gen: left.seed ; @python3 worker.py left quiet\n'
            f'right.gen: right.seed ; @python3 worker.py right {action}\n'
            'else\n'
            'left.gen right.gen: ;\n'
            'endif\n'
            'b.mk:: | stable ; @false\n'
            '%.mk: b.seed ;\n'
        )
        files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR,
                 'left.gen': b'# already read\n', 'b.mk': b'# already read\n',
                 'right.gen': b'# already read\n', 'left.seed': b'new\n', 'right.seed': b'new\n',
                 'b.seed': b'prerequisite\n', 'stable': b'present\n'}
        times = dict.fromkeys(files, INPUT_TIME)
        times.update(dict.fromkeys(('left.seed', 'right.seed'), INPUT_TIME + 2_000_000_000))
        times['b.seed'] += 2_000_000_000 if stale else -2_000_000_000
        restart = physical or optional or not dry or (stale if fails else not stale)
        status = 2 if fails and not restart else 0
        stdout = (b'right\n' if fails else b'') + (summary if status == 0 else b'')
        stderr = (b"make: *** [Makefile:6: right.gen] Error 4\n"
                  b"Makefile:3: Failed to remake makefile 'right.gen'.\n") if fails else b''
        seen = before_second + b'right\n'
        updates = markers.copy()
        if physical:
            updates['right.gen'] = b'RIGHT := loaded\n'
        if restart:
            clock = b'clock-1000000000 1000000000 1000000001\n' if physical else original_clock
            seen += b'read-1\n' + clock
        args = ('-rR', '--no-print-directory', f'-j{slots}', '-k', f'--jobserver-style={transport}')
        if dry:
            args += ('-n',)
        expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(), 'stderr_template_hex': stderr.hex()}
        model = debug.Model(f'assumed-named-double-dry-{context}-{transport}', files,
                            (*args, '-W', 'b.mk', 'b.mk'), {'GNUMAKEFLAGS': ''}, expected, seen,
                            updates=updates, mtimes_ns=times)
        results.append(HeldModel(model, slots > 1 and not optional, before_second, before_first,
                                 before_second_stdout=b''))
    return results


def terminal_named_dry_forced_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    summary = b"make: 'b.mk' is up to date.\n"
    error = b'make: *** [Makefile:8: left.gen] Error 4\n'
    report = b"Makefile:4: Failed to remake makefile 'left.gen'.\n"
    original_clock = b'clock-1000000000 1000000000\n'
    new_clock = b'clock-1000000001 1000000000\n'
    before_first = BEFORE_FIRST + original_clock
    before_second = before_first + b'left\n'
    results = []
    for context, transport, prefix, handoff, slots in (
        ('terminal', 'pipe', '+', True, 2),
        ('expanded', 'fifo', '$(FORCE)', True, 2),
        ('physical', 'fifo', '+', True, 2),
        ('failed-keep', 'pipe', '+', True, 2),
        ('failed-stop', 'fifo', '+', True, 2),
        ('ordinary', 'pipe', '+', False, 2),
        ('serial', 'fifo', '+', False, 1),
        ('forced-first-later-ordinary', 'pipe', '+', False, 2),
    ):
        stopping = context == 'failed-stop'
        fails = context.startswith('failed')
        physical = context == 'physical'
        first_forced = context == 'forced-first-later-ordinary'
        sources = 'left.gen b.mk tail.inc' if first_forced else 'left.gen b.mk'
        first_prefix = '+@' if first_forced else '@'
        action = 'include' if physical else 'quiet'
        tail = f'python3 worker.py right {"fail" if fails else "quiet"}'
        source = (
            'FORCE := +\n'
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            '$(file >>seen,clock-$(shell stat -c %Y left.gen b.mk))\n'
            f'include {sources}\n'
            'ifeq ($(MAKE_RESTARTS),)\n'
            f'left.gen: left.seed\n\t{first_prefix}python3 worker.py left {action}\n'
            f'\t@{prefix}{tail}\n'
            'else\n'
            'left.gen: ;\n'
            'endif\n'
            'b.mk: ; @$(file >>seen,named-ran)printf "named\\n"\n'
            'tail.inc: ;\n'
        )
        files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR,
                 'left.gen': b'# already read\n', 'b.mk': b'# already read\n',
                 'left.seed': b'new\n', 'tail.inc': b'# unchanged\n'}
        times = dict.fromkeys(files, INPUT_TIME)
        times['left.seed'] += 2_000_000_000
        seen = before_second + b'right\n'
        if handoff and not stopping:
            seen += b'read-1\n' + (new_clock if physical else original_clock)
        updates = markers.copy()
        if physical:
            updates['left.gen'] = b'LEFT := loaded\n'
        prefix_stdout = (tail + '\n').encode() if handoff else b''
        stdout = prefix_stdout + (b'right\n' if fails else b'') + (b'' if stopping else summary)
        stderr = error + (b'' if stopping else report) if fails else b''
        args = ('-rR', '--no-print-directory', f'-j{slots}', '-S' if stopping else '-k',
                f'--jobserver-style={transport}')
        if context != 'ordinary':
            args += ('-n',)
        if context == 'expanded':
            args += ('-Otarget',)
        expected = {'exit_code': 2 if stopping else 0, 'stdout_template_hex': stdout.hex(),
                    'stderr_template_hex': stderr.hex()}
        model = debug.Model(f'terminal-named-dry-forced-{context}-{transport}', files, (*args, 'b.mk'),
                            {'GNUMAKEFLAGS': ''}, expected, seen, updates=updates, mtimes_ns=times)
        results.append(HeldModel(model, False, before_second, before_first,
                                 before_second_stdout=prefix_stdout))
    return results


def optional_assumed_dry_handoff_models(
        worker: bytes, markers: dict[str, bytes], *, terminal: bool = False) -> list[HeldModel]:
    summary = b"make: 'b.mk' is up to date.\n"
    line = 7 if terminal else 8
    error = f'make: *** [Makefile:{line}: left.gen] Error 3\n'.encode()
    report = b"Makefile:3: Failed to remake makefile 'left.gen'.\n"
    clock = b'clock-1000000000 1000000000\n'
    refreshed = b'clock-1000000001 1000000000\n'
    before_first = BEFORE_FIRST + clock
    left_markers = {name: value for name, value in markers.items() if name.startswith('left.')}
    physical_tail = b'touch -d @1000000001 left.gen'
    marked_tail = b'printf "tail-ran\\n" >> seen'
    results = []
    cases = (
        ('stale', 'pipe', 'quiet', marked_tail, True),
        ('physical-head', 'fifo', 'include', b'' if terminal else marked_tail, True),
        ('physical-tail', 'pipe', 'quiet', physical_tail, True),
        ('current', 'fifo', 'quiet', marked_tail, False),
        ('required', 'pipe', 'quiet', physical_tail, False),
        ('worker-later', 'fifo', 'quiet', physical_tail, False),
        ('serial', 'pipe', 'quiet', physical_tail, False),
        ('stop', 'fifo', 'quiet', marked_tail, True),
        ('failed-keep', 'pipe', 'fail', marked_tail, True),
        ('failed-stop', 'fifo', 'fail', marked_tail, True),
    )
    if terminal:
        cases = (('clock', 'pipe', 'quiet', b'', True), *cases)
    for context, transport, head, tail, handoff in cases:
        required = context == 'required'
        stopping = context in ('stop', 'failed-stop')
        fails = head == 'fail'
        restart = context != 'failed-stop'
        reads = ('include b.mk\n' if required else '-include b.mk\n')
        if context == 'worker-later':
            reads += 'include left.gen\n'
        else:
            reads = 'include left.gen\n' + reads
        if not terminal:
            reads += 'include tail.inc\n'
        continuation = f'\t@{tail.decode()}\n' if tail else ''
        source = (
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            '$(file >>seen,clock-$(shell stat -c %Y left.gen b.mk))\n'
            f'{reads}'
            'ifeq ($(MAKE_RESTARTS),)\n'
            f'left.gen: left.seed\n\t@python3 worker.py left {head}\n'
            f'{continuation}'
            'else\n'
            'left.gen: ;\n'
            'endif\n'
            'b.mk:: | stable ; @false\n'
            '%.mk: b.seed ;\n'
            'tail.inc: ;\n'
        )
        files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR,
                 'left.gen': b'# already read\n', 'b.mk': b'# already read\n',
                 'left.seed': b'new\n', 'b.seed': b'prerequisite\n', 'stable': b'present\n',
                 'tail.inc': b'# existing ordinary source\n'}
        times = dict.fromkeys(files, INPUT_TIME)
        times['left.seed'] += 2_000_000_000
        times['b.seed'] += -2_000_000_000 if context == 'current' else 2_000_000_000
        seen = before_first + b'left\n'
        stdout = b''
        if fails:
            stdout = b'left\n'
        elif handoff and tail:
            stdout = tail + b'\n'
        elif tail == marked_tail:
            seen += b'tail-ran\n'
        updates = left_markers.copy()
        if head == 'include':
            updates['left.gen'] = b'LEFT := loaded\n'
        if restart:
            changed = head == 'include' or (tail == physical_tail and not handoff)
            seen += b'read-1\n' + (refreshed if changed else clock)
            stdout += summary
        stderr = error + (b'' if stopping else report) if fails else b''
        args = ('-rR', '--no-print-directory', '-n', '-j1' if context == 'serial' else '-j2',
                '-S' if stopping else '-k', f'--jobserver-style={transport}', '-W', 'b.mk', 'b.mk')
        expected = {'exit_code': 0 if restart else 2, 'stdout_template_hex': stdout.hex(),
                    'stderr_template_hex': stderr.hex()}
        prefix = 'terminal-' if terminal else ''
        model = debug.Model(f'{prefix}optional-assumed-dry-handoff-{context}-{transport}', files, args,
                            {'GNUMAKEFLAGS': ''}, expected, seen, updates=updates, mtimes_ns=times)
        results.append(HeldModel(model, False, None, before_first=before_first))
    return results


def assumed_unnamed_dry_source_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    same_clock = b'clock-1000000000 1000000000\n'
    new_clock = b'clock-1000000000 1000000001\n'
    results = []
    for context, transport in (
        ('current', 'pipe'),
        ('stale-empty', 'fifo'),
        ('stale-effect', 'pipe'),
        ('stop', 'fifo'),
        ('physical', 'pipe'),
        ('unassumed', 'fifo'),
        ('serial', 'pipe'),
        ('required-failure', 'fifo'),
        ('query-physical', 'fifo'),
        ('touch-unassumed', 'pipe'),
    ):
        physical = context in ('physical', 'query-physical')
        assumed = context not in ('unassumed', 'touch-unassumed')
        fails = context == 'required-failure'
        overlap = context != 'serial'
        mode = {'query-physical': '-q', 'touch-unassumed': '-t'}.get(context, '-n')
        stale = context in ('stale-empty', 'stale-effect') or physical
        source_ran = context == 'stale-effect' or physical
        recipe = ' @printf "source\\n" >> seen' if source_ran else ''
        if physical:
            recipe += ' && touch -d @1000000001 b.mk'
        left_action = 'fail' if fails else 'quiet'
        source = (
            'stage := $(or $(MAKE_RESTARTS),0)\n'
            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
            '$(file >>seen,clock-$(shell stat -c %Y left.gen b.mk))\n'
            'include left.gen b.mk right.gen\n'
            'ifeq ($(MAKE_RESTARTS),)\n'
            f'left.gen: left.seed ; @python3 worker.py left {left_action}\n'
            'right.gen: right.seed ; @python3 worker.py right quiet\n'
            'else\n'
            'left.gen right.gen: ;\n'
            'endif\n'
            'b.mk:: | stable ; @false\n'
            f'%.mk: b.seed ;{recipe}\n'
            'all: ; @printf "goal-%s\\n" "$(stage)" > all\n'
        )
        files = {'Makefile': source.encode(), 'worker.py': worker, 'seen': ANCHOR,
                 'left.gen': b'# already read\n', 'right.gen': b'# already read\n',
                 'b.mk': b'# already read\n', 'left.seed': b'new\n',
                 'right.seed': b'new\n', 'b.seed': b'prerequisite\n', 'stable': b'present\n'}
        times = dict.fromkeys(files, INPUT_TIME)
        times.update(dict.fromkeys(('left.seed', 'right.seed'), INPUT_TIME + 2_000_000_000))
        times['b.seed'] += 2_000_000_000 if stale else -2_000_000_000
        before_first = BEFORE_FIRST + same_clock
        if source_ran:
            before_first += b'source\n'
        before_second = before_first + b'left\n'
        seen = before_second + b'right\n'
        restart = assumed and not fails
        if restart:
            seen += b'read-1\n' + (new_clock if physical else same_clock)
        updates = markers.copy()
        if fails:
            stdout = b'left\n'
            stderr = (b'make: *** [Makefile:6: left.gen] Error 3\n'
                      b"Makefile:4: Failed to remake makefile 'left.gen'.\n")
        elif mode == '-q':
            stdout = stderr = b''
        elif mode == '-t':
            stdout, stderr = b'touch all\n', b''
            updates['all'] = b''
        else:
            stdout = f'printf "goal-%s\\n" "{int(restart)}" > all\n'.encode()
            stderr = b''
        args = ('-rR', '--no-print-directory', mode, '-j1' if context == 'serial' else '-j2',
                '-S' if context == 'stop' else '-k', f'--jobserver-style={transport}')
        if assumed:
            args += ('-W', 'b.mk')
        expected = {'exit_code': 2 if fails else int(mode == '-q'),
                    'stdout_template_hex': stdout.hex(), 'stderr_template_hex': stderr.hex()}
        model = debug.Model(f'assumed-unnamed-dry-source-{context}-{transport}', files, (*args, 'all'),
                            {'GNUMAKEFLAGS': ''}, expected, seen, updates=updates, mtimes_ns=times)
        results.append(HeldModel(model, overlap, before_second, before_first,
                                 before_second_stdout=b'left\n' if fails else b''))
    return results


def parallel_named_mode_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = '.DEFAULT_GOAL := all\n$(file >>seen,read-$(MAKE_RESTARTS))\n'
    rules = (
        'named.gen: ; @printf "VALUE := rebuilt\\n" > named.gen\n'
        'left.gen: ; @python3 worker.py left include\n'
        'right.gen:\n'
        '\t@python3 worker.py right include\n'
        '\t@$(file >>seen,tail-expanded)printf "tail\\n" >> seen\n'
        'all: ; @$(file >>seen,ordinary-$(LEFT)-$(RIGHT)-$(VALUE))printf "ordinary\\n"\n'
    )
    first = BEFORE_FIRST + b'tail-expanded\n'
    second = first + b'left\n'
    completed = second + b'right\ntail\n'
    generated = {'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'}
    dry_command = b'printf "VALUE := rebuilt\\n" > named.gen\n'
    current = b"make: 'named.gen' is up to date.\n"
    modes = (
        ('n', 0, dry_command, dry_command + current + b'printf "ordinary\\n"\n',
         completed + b'read-1\nordinary-loaded-loaded-\n', {}),
        ('q', 1, b'', b'', completed + b'ordinary---\n', {}),
        ('t', 0, b'touch named.gen\n', current + b'touch all\n',
         completed + b'read-1\n', {'named.gen': b'', 'all': b''}),
    )
    orders = (
        ('first', 'named.gen left.gen right.gen'),
        ('middle', 'left.gen named.gen right.gen'),
        ('last', 'left.gen right.gen named.gen'),
    )
    results = []
    for transport in ('pipe', 'fifo'):
        for name, sources in orders:
            files = {'Makefile': (header + f'include {sources}\n' + rules).encode(),
                     'worker.py': worker, 'seen': ANCHOR}
            for slots in (2, 3):
                for mode, status, prefix, suffix, seen, updates in modes:
                    args = ('-rR', '--no-print-directory', f'-j{slots}', f'--jobserver-style={transport}',
                            '-' + mode, './named.gen', 'all')
                    expected = {'exit_code': status, 'stdout_template_hex': (prefix + suffix).hex(),
                                'stderr_template_hex': ''}
                    ident = f'parallel-named-mode-{name}-{mode}-{transport}-{slots}-slots'
                    model = debug.Model(ident, files, args, {'GNUMAKEFLAGS': ''}, expected, seen,
                                        updates={**markers, **generated, **updates},
                                        mtimes_ns=dict.fromkeys(files, INPUT_TIME))
                    first_stdout = b'' if name == 'last' and mode == 'n' and slots == 2 else prefix
                    results.append(HeldModel(model, True, second, first,
                                             before_second_stdout=prefix, before_first_stdout=first_stdout))

            failed = dict(files, Makefile=files['Makefile'].replace(b'worker.py left include',
                                                                   b'worker.py left fail'))
            args = ('-rR', '--no-print-directory', '-j3', f'--jobserver-style={transport}',
                    '-q', '-k', './named.gen', 'all')
            stderr = (b'Makefile:3: right.gen: No such file or directory\n'
                      b'make: *** [Makefile:5: left.gen] Error 3\n')
            expected = {'exit_code': 1, 'stdout_template_hex': b'left\n'.hex(),
                        'stderr_template_hex': stderr.hex()}
            model = debug.Model(f'parallel-named-mode-{name}-query-keep-failure-{transport}', failed,
                                args, {'GNUMAKEFLAGS': ''}, expected, completed + b'ordinary---\n',
                                updates={**markers, 'right.gen': generated['right.gen']},
                                mtimes_ns=dict.fromkeys(failed, INPUT_TIME))
            results.append(HeldModel(model, True, second, first, before_second_stdout=b'left\n'))
    return results


def primary_named_mode_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    source = (
        '.DEFAULT_GOAL := all\n$(file >>seen,read-$(MAKE_RESTARTS))\n'
        'include left.gen right.gen\n'
        'left.gen: ; @python3 worker.py left include\n'
        'right.gen:\n'
        '\t@python3 worker.py right include\n'
        '\t@$(file >>seen,tail-expanded)printf "tail\\n" >> seen\n'
        'all: result\n'
        'result: ; @$(file >>seen,ordinary-$(LEFT)-$(RIGHT))printf "ordinary\\n" > "$@"\n'
    )
    first = BEFORE_FIRST + b'tail-expanded\n'
    second = first + b'left\n'
    completed = second + b'right\ntail\n'
    restarted = completed + b'read-1\n'
    loaded = restarted + b'ordinary-loaded-loaded\n'
    generated = {'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'}
    current = b"make: 'Makefile' is up to date.\n"
    unruled = b"make: Nothing to be done for 'Makefile'.\n"
    append = b'printf "# remade\\n" >> "Makefile"\n'
    append_recipe = b'printf "# remade\\n" >> "$@"\n'
    child_args = b' --no-print-directory -f child.mk append\n'
    ordinary = b'printf "ordinary\\n" > "result"\n'
    results = []
    for transport in ('pipe', 'fifo'):
        for discovery, slots in (('explicit', 3), ('explicit', 2), ('default', 3)):
            recipes = [('plain', 'primer', b'@' + append_recipe)]
            if discovery == 'explicit':
                recipes += [('order-only', '| primer', b'@' + append_recipe),
                            ('forced', 'primer', b'+@' + append_recipe),
                            ('recursive', 'primer', b'@$(MAKE)' + child_args)]
            variants = [(style, prerequisites, recipe, age)
                        for style, prerequisites, recipe in recipes for age in ('current', 'stale')]
            if (discovery, slots) == ('explicit', 3):
                variants.append(('plain', '', b'', 'unruled'))
            for style, prerequisites, recipe, age in variants:
                ruled = bool(recipe)
                stale = age == 'stale'
                active = stale and style != 'order-only'
                forced = style in ('forced', 'recursive')
                makefile = source.encode()
                if ruled:
                    makefile += f'Makefile: {prerequisites} ; '.encode() + recipe
                files = {'Makefile': makefile, 'worker.py': worker, 'seen': ANCHOR}
                if ruled:
                    files['primer'] = b'primer\n'
                if style == 'recursive':
                    files['child.mk'] = b'append: ; +@' + append
                times = dict.fromkeys(files, INPUT_TIME)
                if ruled:
                    times['primer'] += 2_000_000_000 if stale else -2_000_000_000
                summary = current if ruled else unruled
                dry_prefix = (b'make' + child_args if style == 'recursive' else append) if active else b''
                simulated = active and not forced
                touch_prefix = b'touch Makefile\n' if simulated else b''
                changes = {'Makefile': makefile + b'# remade\n'} if active and forced else {}
                cases = (
                    ('n', 0, dry_prefix, (dry_prefix if simulated else b'') + summary + ordinary, loaded, {}),
                    ('q', 1, b'', b'', completed + b'ordinary--\n' if simulated else loaded, {}),
                    ('t', 0, touch_prefix, summary + b'touch result\n', restarted, {'result': b''}),
                )
                for mode, status, prefix, suffix, seen, updates in cases:
                    args = ('-rR', '--no-print-directory', f'-j{slots}', f'--jobserver-style={transport}',
                            '-' + mode)
                    if discovery == 'explicit':
                        args += ('-f', './Makefile')
                    if style == 'recursive':
                        args += ('MAKE=make',)
                    args += ('./Makefile', 'all')
                    expected = {'exit_code': status, 'stdout_template_hex': (prefix + suffix).hex(),
                                'stderr_template_hex': ''}
                    ident = f'primary-named-mode-{discovery}-{age}-{mode}-{transport}-{slots}-slots'
                    if style != 'plain':
                        ident += f'-{style}'
                    model = debug.Model(ident, files, args, {'GNUMAKEFLAGS': ''}, expected, seen,
                                        updates={**markers, **generated, **changes, **updates}, mtimes_ns=times)
                    held = HeldModel(model, True, second, first,
                                     before_second_stdout=prefix, before_first_stdout=prefix)
                    results.append(held)
                    if discovery == 'explicit' and slots == 3 and ruled and style == 'plain':
                        results.append(named_secondary_variant(held, BEFORE_FIRST))
    return results


def named_secondary_variant(held: HeldModel, expansion_point: bytes,
                            target: bytes = b'Makefile', *,
                            effect: tuple[str, bytes] | None = None) -> HeldModel:
    model = held.model
    source = model.files['Makefile']
    original = target + b': primer ; '
    if original not in source:
        original = target + b': ; '
    assert original in source
    suffix, expression = effect or ('secondary', b'$$(file >>seen,secondary-$$@-$$(MAKE_RESTARTS))')
    secondary = (b'.SECONDEXPANSION:\nINPUT := primer\n'
                 + target + b': ' + expression + b' $$(INPUT) ; ')
    marker = b'secondary-' + target + b'-'

    def record_expansion(seen: bytes) -> bytes:
        if effect is not None:
            return seen
        seen = seen.replace(expansion_point, expansion_point + marker + b'\n', 1)
        return seen.replace(b'read-1\n', b'read-1\n' + marker + b'1\n', 1)

    files = {**model.files, 'Makefile': source.replace(original, secondary, 1)}
    times = model.mtimes_ns
    if 'primer' not in files:
        files['primer'] = b'base input\n'
        times = {**times, 'primer': INPUT_TIME}
    updates = model.updates.copy()
    if 'Makefile' in updates:
        updates['Makefile'] = updates['Makefile'].replace(original, secondary, 1)
    model = replace(model, id=f'{model.id}-{suffix}', files=files, seen=record_expansion(model.seen),
                    updates=updates, mtimes_ns=times)
    assert held.before_second is not None
    return replace(held, model=model, before_first=record_expansion(held.before_first),
                   before_second=record_expansion(held.before_second))


def primary_named_group_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = (
        b'.DEFAULT_GOAL := all\n$(file >>seen,read-$(MAKE_RESTARTS))\n'
        b'include left.gen right.gen\n'
    )
    command = b'printf "# remade\\n" >> Makefile; printf "peer\\n" > peer.out\n'
    rules = (
        b'left.gen: ; @python3 worker.py left include\n'
        b'right.gen:\n'
        b'\t@python3 worker.py right include\n'
        b'\t@$(file >>seen,tail-expanded)printf "tail\\n" >> seen\n'
        b'all: result\n'
        b'result: ; @$(file >>seen,ordinary-$(LEFT)-$(RIGHT))printf "ordinary\\n" > "$@"\n'
    )
    first = BEFORE_FIRST + b'tail-expanded\n'
    second = first + b'left\n'
    completed = second + b'right\ntail\n'
    loaded = completed + b'read-1\nordinary-loaded-loaded\n'
    generated = {**markers, 'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'}
    ordinary = b'printf "ordinary\\n" > "result"\n'
    def record_expansions(seen: bytes) -> bytes:
        first_read = BEFORE_FIRST + b'secondary-Makefile-\nsecondary-peer.out-\n'
        reread = b'read-1\nsecondary-Makefile-1\nsecondary-peer.out-1\n'
        return seen.replace(BEFORE_FIRST, first_read, 1).replace(b'read-1\n', reread, 1)

    results = []
    for order, targets in (('primary-first', b'Makefile peer.out'),
                           ('peer-first', b'peer.out Makefile')):
        source = header + targets + b' &: primer ; @' + command + rules
        secondary_source = (
            b'.SECONDEXPANSION:\nINPUT := primer\n' + source.replace(
                b' &: primer ;',
                b' &: $$(file >>seen,secondary-$$@-$$(MAKE_RESTARTS)) $$(INPUT) ;', 1)
        )
        for age, peer_exists, stale in (('current', True, False), ('stale', True, True),
                                        ('missing-peer', False, False)):
            files = {'Makefile': source, 'worker.py': worker, 'seen': ANCHOR,
                     'primer': b'primer\n'}
            if peer_exists:
                files['peer.out'] = b'peer\n'
            times = dict.fromkeys(files, INPUT_TIME)
            times['primer'] += 2_000_000_000 if stale else -2_000_000_000
            outdated = stale or not peer_exists
            for named_peer in (False, True):
                goals = ('./Makefile', 'peer.out', 'all') if named_peer else ('./Makefile', 'all')
                summary = b"make: 'Makefile' is up to date.\n"
                if named_peer:
                    summary += b"make: 'peer.out' is up to date.\n"
                dry_prefix = command if outdated else b''
                cases = (
                    ('n', 0, dry_prefix, dry_prefix * 2 + summary + ordinary, loaded),
                    ('q', 1, b'', b'', completed + b'ordinary--\n' if outdated else loaded),
                )
                for mode, status, prefix, stdout, seen in cases:
                    for transport in ('pipe', 'fifo'):
                        args = ('-rR', '--no-print-directory', '-j3',
                                f'--jobserver-style={transport}', '-' + mode, '-f', './Makefile',
                                *goals)
                        ident = f'primary-named-group-{order}-{age}-{mode}-{transport}'
                        if named_peer:
                            ident += '-peer-goal'
                        expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                                    'stderr_template_hex': ''}
                        model = debug.Model(ident, files, args, {'GNUMAKEFLAGS': ''}, expected,
                                            seen, updates=generated, mtimes_ns=times)
                        held = HeldModel(model, True, second, first,
                                         before_second_stdout=prefix, before_first_stdout=prefix)
                        results.append(held)
                        secondary = replace(model, id=ident + '-secondary',
                                            files={**files, 'Makefile': secondary_source},
                                            seen=record_expansions(seen))
                        results.append(replace(held, model=secondary,
                                               before_first=record_expansions(first),
                                               before_second=record_expansions(second)))
    return results


def grouped_unchanged_peer_models(worker: bytes, markers: dict[str, bytes], *,
                                 implicit: bool = False) -> list[HeldModel]:
    """Authenticate overlap while neither successful recipe changes a source."""
    owner = 'unit.left.gen' if implicit else 'left.gen'
    peer = 'unit.peer.gen' if implicit else 'peer.gen'
    targets = '%.left.gen %.peer.gen' if implicit else f'{owner} {peer}'
    family = 'implicit-grouped-unchanged' if implicit else 'grouped-unchanged'
    results = []
    for jobs in ('-j2', '-j3'):
        for transport in ('pipe', 'fifo'):
            for policy, directive in (('required', 'include'), ('optional', '-include')):
                for read_peer in (False, True):
                    peer_read = f' {peer}' if read_peer else ''
                    source = (
                        '.DEFAULT_GOAL := all\n'
                        '$(file >>seen,read-$(MAKE_RESTARTS))\n'
                        f'{directive} {owner}{peer_read}\ninclude right.gen\n'
                        'ifeq ($(MAKE_RESTARTS),)\n.PHONY: force\n'
                        f'{targets} &: force ; @python3 worker.py left unchanged\n'
                        'right.gen: force ; @python3 worker.py right unchanged\n'
                        'endif\n'
                        'all: ; @$(file >>seen,goal-$(MAKE_RESTARTS))python3 check-times.py\n'
                    ).encode()
                    check = (
                        'import os\n'
                        f'for name in ("{owner}", "{peer}", "right.gen"):\n'
                        f'    assert os.stat(name).st_mtime_ns == {INPUT_TIME}\n'
                    ).encode()
                    files = {'Makefile': source, 'worker.py': worker, 'seen': ANCHOR,
                             'check-times.py': check,
                             **dict.fromkeys((owner, peer, 'right.gen'), b'# unchanged\n')}
                    seen = BEFORE_SECOND + b'right\n'
                    seen += b'read-1\ngoal-1\n' if read_peer else b'goal-\n'
                    scope = 'read-peer' if read_peer else 'owner-only'
                    ident = f'{family}-{policy}-{scope}-{jobs[1:]}-{transport}'
                    expected = {'exit_code': 0, 'stdout_template_hex': '', 'stderr_template_hex': ''}
                    model = debug.Model(
                        ident, files,
                        ('-rR', '--no-print-directory', jobs, f'--jobserver-style={transport}', 'all'),
                        {'GNUMAKEFLAGS': ''}, expected, seen, updates=markers.copy(),
                        mtimes_ns=dict.fromkeys(files, INPUT_TIME))
                    results.append(HeldModel(model, True, BEFORE_SECOND))
    return results


def grouped_double_unchanged_peer_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    """Hold both direct group recipes and their shared prerequisite completions."""
    results = []
    for jobs in ('-j2', '-j3'):
        for transport in ('pipe', 'fifo'):
            for policy, directive in (('required', 'include'), ('optional', '-include')):
                for read_peer in (False, True):
                    for shared in (False, True):
                        peer_read = ' peer.gen' if read_peer else ''
                        group = (
                            'left.gen peer.gen &:: prep ; @$(file >>seen,group):\n'
                            'prep: force ; @python3 worker.py left unchanged\n'
                        ) if shared else (
                            'left.gen peer.gen &:: force ; @python3 worker.py left unchanged\n'
                        )
                        source = (
                            '.DEFAULT_GOAL := all\n'
                            '$(file >>seen,read-$(MAKE_RESTARTS))\n'
                            f'{directive} left.gen{peer_read}\ninclude right.gen\n'
                            'ifeq ($(MAKE_RESTARTS),)\n.PHONY: force\n' + group +
                            'right.gen: force ; @python3 worker.py right unchanged\n'
                            'endif\n'
                            'all: ; @$(file >>seen,goal-$(MAKE_RESTARTS))python3 check-times.py\n'
                        ).encode()
                        check = (
                            'import os\n'
                            'for name in ("left.gen", "peer.gen", "right.gen"):\n'
                            f'    assert os.stat(name).st_mtime_ns == {INPUT_TIME}\n'
                        ).encode()
                        files = {'Makefile': source, 'worker.py': worker, 'seen': ANCHOR,
                                 'check-times.py': check,
                                 **dict.fromkeys(('left.gen', 'peer.gen', 'right.gen'), b'# unchanged\n')}
                        second = BEFORE_SECOND + (b'group\n' if shared else b'')
                        seen = second + b'right\n'
                        seen += b'read-1\ngoal-1\n' if read_peer else b'goal-\n'
                        scope = 'read-peer' if read_peer else 'owner-only'
                        path = 'shared-prerequisite' if shared else 'direct'
                        ident = f'double-grouped-unchanged-{policy}-{scope}-{path}-{jobs[1:]}-{transport}'
                        expected = {'exit_code': 0, 'stdout_template_hex': '', 'stderr_template_hex': ''}
                        model = debug.Model(
                            ident, files,
                            ('-rR', '--no-print-directory', jobs, f'--jobserver-style={transport}', 'all'),
                            {'GNUMAKEFLAGS': ''}, expected, seen, updates=markers.copy(),
                            mtimes_ns=dict.fromkeys(files, INPUT_TIME))
                        results.append(HeldModel(model, True, second))
    return results


def late_include_chain_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    """Read a prerequisite during expansion, then visit it after a real worker wait."""
    probe = '$(eval -include hint.mk)$(shell cp -p seed hint.mk)'
    left = 'python3 worker.py left unchanged\n'
    recipe = f'driver.mk: force ; @{probe}{left}'
    secondary = f'PROBE = {probe}\n.SECONDEXPANSION:\ndriver.mk: $$(PROBE) force ; @{left}'
    reopen = f'driver.mk: force ; @{probe}$(eval include hint.mk){left}'
    physical = f'driver.mk: force ; @{left}'
    goal = physical + f'discover: ; @{probe}:\n'
    ordinary = 'hint.mk::'
    grouped = 'hint.mk peer.mk &::'
    head = ' input ; @$(file >>seen,head-$@-$?)'
    command = head + 'cp -p fresh hint.mk\n'
    write = head + '$(file >hint.mk,HINT := refreshed):\n'
    tail = ' input ; @$(file >>seen,tail-$@-$?):\n'
    refreshed = b'HINT := refreshed\n'
    seed = b'HINT := seed\n'
    changed = b'head-hint.mk-input\nconfig-hint.mk\n'
    stable = b'goal--blue--Makefile driver.mk config.mk\n'
    restarted = b'read-1\ngoal-1-green-refreshed-Makefile driver.mk config.mk hint.mk\n'
    reopened = b'goal--blue-seed-Makefile driver.mk config.mk hint.mk\n'
    peer = b'head-peer.mk-input\n'
    results = []

    def add(label: str, driver: str, rules: str, prerequisite: str, effects: bytes,
            finish: bytes, hint: bytes, *, right_first: bool = False,
            named: bool = False, ordinary_goal: bool = False) -> None:
        # A right-first release lets the consumer run while left is held.
        # Use expansion-only recipes there so no third worker can race the wait.
        config_input = '' if ordinary_goal else ' .WAIT ' + prerequisite
        goal_input = ' discover .WAIT ' + prerequisite if ordinary_goal else ''
        source = (
            '$(file >>seen,read-$(MAKE_RESTARTS))\ninclude driver.mk config.mk\n'
            'ifeq ($(MAKE_RESTARTS),)\n.PHONY: force\n' + driver +
            'gate: force ; @python3 worker.py right unchanged\n' + rules +
            f'config.mk: gate{config_input} ; @$(file >>seen,config-$?)$(file >config.mk,MODE := green):\n'
            'else\ninclude hint.mk\nendif\n'
            f'result:{goal_input} ; @$(file >>seen,goal-$(MAKE_RESTARTS)-$(MODE)-$(HINT)-$(MAKEFILE_LIST)):\n'
        ).encode()
        files = {'Makefile': source, 'worker.py': worker, 'seen': ANCHOR,
                 'driver.mk': b'DRIVER := yes\n', 'config.mk': b'MODE := blue\n', 'peer.mk': b'PEER := ready\n',
                 'gate': b'current\n', 'input': b'older\n', 'seed': seed, 'fresh': refreshed}
        times = dict.fromkeys(files, INPUT_TIME)
        for path, offset in (('gate', -4), ('input', -3), ('seed', -2), ('fresh', 1)):
            times[path] += offset * 1_000_000_000
        updates = {**markers, 'hint.mk': hint}
        if finish == restarted:
            updates['config.mk'] = b'MODE := green\n'
        order = ('right', 'left') if right_first else WORKERS
        second = BEFORE_FIRST + b'right\n' + effects if right_first else BEFORE_SECOND
        seen = second + (b'left\n' if right_first else b'right\n' + effects) + finish
        goals = ('config.mk', 'result') if named else ('result',)
        stdout = b"make: Nothing to be done for 'config.mk'.\n" if named else b''
        expected = {'exit_code': 0, 'stdout_template_hex': stdout.hex(), 'stderr_template_hex': ''}
        model = debug.Model(
            f'late-include-chain-{label}-pipe', files,
            ('-rR', '--no-print-directory', '-j2', '--jobserver-style=pipe', *goals),
            {'GNUMAKEFLAGS': ''}, expected, seen, updates=updates, mtimes_ns=times)
        results.append(HeldModel(model, True, second, before_second_stdout=b'', release_order=order))

    add('ordinary', recipe, ordinary + command + ordinary + tail, 'hint.mk',
        changed, restarted, refreshed)
    add('grouped', recipe, grouped + write + grouped + tail, 'hint.mk',
        changed, restarted, refreshed, right_first=True)
    add('secondary-named', secondary, grouped + command + grouped + tail, 'hint.mk',
        changed, restarted, refreshed, named=True)
    add('peer', recipe, grouped + write + grouped + tail, 'peer.mk',
        peer, stable, refreshed, right_first=True)
    add('later-peer', recipe, ordinary + command + grouped + tail, 'peer.mk',
        b'', stable, seed)
    add('reopen', reopen, grouped + command + grouped + tail, 'hint.mk',
        b'', reopened, seed)
    add('physical', physical, grouped + write + grouped + tail, 'peer.mk',
        peer + b'tail-peer.mk-input\n', stable, refreshed)
    add('goal', goal, ordinary + command + ordinary + tail, 'hint.mk',
        b'head-hint.mk-input\n', stable, refreshed, ordinary_goal=True)
    return results


def grouped_read_peer_question_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = b'.DEFAULT_GOAL := all\n$(file >>seen,read-$(MAKE_RESTARTS))\n'
    workers = b'include left.gen right.gen\n'
    rules = (
        b'Makefile peer.gen &: primer ; @printf "# remade\\n" >> Makefile; '
        b'printf "PEER := loaded\\n" > peer.gen\n'
        b'left.gen: ; @python3 worker.py left include\n'
        b'right.gen:\n'
        b'\t@python3 worker.py right include\n'
        b'\t@$(file >>seen,tail-expanded)printf "tail\\n" >> seen\n'
        b'all: result\n'
        b'result: ; @$(file >>seen,ordinary-$(LEFT)-$(RIGHT)-$(PEER))printf "ordinary\\n" > "$@"\n'
    )
    first = BEFORE_FIRST + b'tail-expanded\n'
    second = first + b'left\n'
    completed = second + b'right\ntail\n'
    generated = {**markers, 'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'}
    results = []
    for policy, directive in (('required', b'include '), ('optional', b'-include ')):
        peer_read = directive + b'peer.gen\n'
        for order, reads in (('first', peer_read + workers), ('last', workers + peer_read)):
            source = header + reads + rules
            for age in ('current', 'stale', 'missing'):
                files = {'Makefile': source, 'worker.py': worker, 'seen': ANCHOR,
                         'primer': b'primer\n'}
                if age != 'missing':
                    files['peer.gen'] = b'PEER := initial\n'
                times = dict.fromkeys(files, INPUT_TIME)
                times['primer'] += 2_000_000_000 if age == 'stale' else -2_000_000_000
                updates = generated
                if age == 'current':
                    seen = completed + b'read-1\nordinary-loaded-loaded-initial\n'
                else:
                    value = b'initial' if age == 'stale' else b''
                    seen = completed + b'ordinary---' + value + b'\n'
                    updates = {**generated, 'Makefile': source + b'# remade\n',
                               'peer.gen': b'PEER := loaded\n'}
                for transport in ('pipe', 'fifo'):
                    args = ('-rR', '--no-print-directory', '-j3', f'--jobserver-style={transport}',
                            '-q', '-f', './Makefile', './Makefile', 'all')
                    ident = f'grouped-read-peer-{policy}-{order}-{age}-q-{transport}'
                    expected = {'exit_code': 1, 'stdout_template_hex': '', 'stderr_template_hex': ''}
                    model = debug.Model(ident, files, args, {'GNUMAKEFLAGS': ''}, expected, seen,
                                        updates=updates, mtimes_ns=times)
                    results.append(HeldModel(model, True, second, first))
    return results


def later_primary_named_mode_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = b'.DEFAULT_GOAL := all\n$(file >>seen,read-$(MAKE_RESTARTS))\n'
    rules = (
        b'left.gen: ; @python3 worker.py left include\n'
        b'right.gen:\n'
        b'\t@python3 worker.py right include\n'
        b'\t@$(file >>seen,tail-expanded)printf "tail\\n" >> seen\n'
        b'all: result\n'
        b'result: ; @$(file >>seen,ordinary-$(LEFT)-$(RIGHT))printf "ordinary\\n" > "$@"\n'
    )
    first = BEFORE_FIRST + b'tail-expanded\n'
    second = first + b'left\n'
    workers_done = second + b'right\n'
    current = b"make: 'Makefile' is up to date.\n"
    ordinary = b'printf "ordinary\\n" > "result"\n'
    recurse = b'make --no-print-directory -f child.mk append\n'
    append = b'printf "# remade\\n" >> "Makefile"\n'
    recipes = (
        ('forced', b'+@printf "# remade\\n" >> "$@"\n', append, {}),
        ('recursive', b'@$(MAKE) --no-print-directory -f child.mk append\n', recurse,
         {'child.mk': b'append: ; @printf "child\\n" > child.txt\n'}),
    )
    results = []
    for transport in ('pipe', 'fifo'):
        for slots, sync in ((2, False), (3, False), (3, True)):
            for style, recipe, command, child_files in recipes:
                if sync and style == 'recursive':
                    continue
                makefile = header + b'Makefile: primer ; ' + recipe + rules
                files = {'Makefile': makefile, 'earlier.mk': b'include left.gen right.gen\n',
                         'worker.py': worker, 'seen': ANCHOR, 'primer': b'primer\n', **child_files}
                for stale in (False, True):
                    times = dict.fromkeys(files, INPUT_TIME)
                    times['primer'] += 2_000_000_000 if stale else -2_000_000_000
                    saturated = stale and slots == 2
                    complete = workers_done if saturated else workers_done + b'tail\n'
                    restarted = complete + b'read-1\n'
                    loaded = restarted + b'ordinary-loaded-loaded\n'
                    changes = {}
                    if stale:
                        changes = ({'Makefile': makefile + b'# remade\n'} if style == 'forced'
                                   else {'child.txt': b'child\n'})
                    for mode in 'nqt':
                        stdout = stderr = first_stdout = second_stdout = b''
                        updates = {**markers, **changes, 'left.gen': b'LEFT := loaded\n'}
                        if mode != 'q' or not saturated:
                            updates['right.gen'] = b'RIGHT := loaded\n'
                        seen = loaded
                        if mode == 'n':
                            if stale:
                                first_stdout = b'' if saturated else command
                                second_stdout = stdout = command
                                if saturated:
                                    stdout += b'printf "tail\\n" >> seen\n'
                                if style == 'recursive':
                                    stdout += command
                            stdout += current + ordinary
                        elif mode == 'q' and saturated:
                            seen = workers_done + b'ordinary--\n'
                            stderr = b"make: *** Deleting file 'right.gen'\n"
                        elif mode == 't':
                            seen = restarted
                            if stale:
                                second_stdout = stdout = b'touch left.gen\n'
                            if saturated:
                                stdout += b'touch right.gen\ntouch right.gen\n'
                            stdout += current + b'touch result\n'
                            updates['result'] = b''
                        args = ('-rR', '--no-print-directory', f'-j{slots}', f'--jobserver-style={transport}')
                        if sync:
                            args += ('-Oline',)
                        args += ('-' + mode, '-f', 'earlier.mk', '-f', './Makefile')
                        if style == 'recursive':
                            args += ('MAKE=make',)
                        args += ('./Makefile', 'all')
                        age = 'stale' if stale else 'current'
                        ident = f'later-primary-named-mode-{style}-{age}-{mode}-{transport}-{slots}-slots'
                        if sync:
                            ident += '-sync'
                        expected = {'exit_code': int(mode == 'q'), 'stdout_template_hex': stdout.hex(),
                                    'stderr_template_hex': stderr.hex()}
                        model = debug.Model(ident, files, args, {'GNUMAKEFLAGS': ''}, expected, seen,
                                            updates=updates, mtimes_ns=times)
                        held = HeldModel(model, True, second, first,
                                         before_second_stdout=second_stdout, before_first_stdout=first_stdout)
                        results.append(held)
                        if slots == 3 and not sync and style == 'forced':
                            results.append(named_secondary_variant(held, first))
    return results


def forced_named_include_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = '.DEFAULT_GOAL := all\n$(file >>seen,read-$(MAKE_RESTARTS))\n'
    rules = (
        'named.gen: ; +@printf "NAMED := loaded\\n" > "$@"\n'
        'left.gen: ; @python3 worker.py left include\n'
        'right.gen:\n'
        '\t@python3 worker.py right include\n'
        '\t@$(file >>seen,tail-expanded)printf "tail\\n" >> seen\n'
        'all: result\n'
        'result: ; @$(file >>seen,ordinary-$(LEFT)-$(RIGHT)-$(NAMED))printf "ordinary\\n" > "$@"\n'
    )
    first = BEFORE_FIRST + b'tail-expanded\n'
    second = first + b'left\n'
    completed = second + b'right\n'
    command = b'printf "NAMED := loaded\\n" > "named.gen"\n'
    summary = b"make: 'named.gen' is up to date.\n"
    deletion = b"make: *** Deleting file 'right.gen'\n"
    left_touch = b'touch left.gen\n'
    both = {**markers, 'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'}
    results = []
    for transport in ('pipe', 'fifo'):
        for slots in (2, 3):
            base = ('-rR', '--no-print-directory', f'-j{slots}', f'--jobserver-style={transport}')
            for directive in ('include', '-include'):
                policy = 'required' if directive == 'include' else 'optional'
                for position, order in (
                    ('first', 'named.gen left.gen right.gen'),
                    ('middle', 'left.gen named.gen right.gen'),
                    ('last', 'left.gen right.gen named.gen'),
                ):
                    source = (header + f'{directive} {order}\n' + rules).encode()
                    files = {'Makefile': source, 'worker.py': worker, 'seen': ANCHOR}
                    times = dict.fromkeys(files, INPUT_TIME)
                    saturated = position == 'last' and slots == 2
                    seen = completed + (b'' if saturated else b'tail\n') + b'read-1\n'
                    loaded = seen + b'ordinary-loaded-loaded-loaded\n'
                    written = {**both, 'named.gen': b'NAMED := loaded\n'}
                    dry = command
                    if saturated:
                        dry += b'printf "tail\\n" >> seen\n'
                    dry += summary + b'printf "ordinary\\n" > "result"\n'
                    touch_prefix = left_touch if position == 'last' or policy == 'optional' else b''
                    touch = touch_prefix
                    if saturated:
                        touch += b'touch right.gen\ntouch right.gen\n'
                    touch += summary + b'touch result\n'
                    query_updates = written.copy()
                    if saturated:
                        del query_updates['right.gen']
                    cases = (
                        ('n', 0, dry, b'', loaded, written, b'' if saturated else command, command),
                        ('q', 1, b'', deletion if saturated else b'',
                         completed + b'ordinary---\n' if saturated else loaded, query_updates, b'', b''),
                        ('t', 0, touch, b'', seen, {**written, 'result': b''}, b'', touch_prefix),
                    )
                    for mode, status, stdout, stderr, effects, updates, first_out, second_out in cases:
                        ident = f'forced-named-include-{policy}-{position}-{mode}-{transport}-{slots}-slots'
                        args = (*base, '-' + mode, './named.gen', 'all')
                        expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                                    'stderr_template_hex': stderr.hex()}
                        model = debug.Model(ident, files, args, {'GNUMAKEFLAGS': ''}, expected, effects,
                                            updates=updates, mtimes_ns=times)
                        held = HeldModel(model, True, second, first,
                                         before_second_stdout=second_out, before_first_stdout=first_out)
                        ordered_completion = policy == 'optional' and saturated
                        expansion_point = first if position == 'last' else BEFORE_FIRST
                        direct = order_named_completion(held) if ordered_completion else held
                        results.append(direct)
                        if slots == 2:
                            results.append(named_secondary_variant(direct, expansion_point, b'named.gen'))
                        if ordered_completion and mode in ('n', 't'):
                            results.extend(right_first_named_models(held, expansion_point, mode))
                        if slots == 3:
                            source_with_primer = source.replace(b'named.gen: ;', b'named.gen: primer ;')
                            with_primer = {**files, 'Makefile': source_with_primer, 'primer': b'base input\n'}
                            prerequisite = replace(model, id=ident + '-prerequisite', files=with_primer,
                                                   mtimes_ns={**times, 'primer': INPUT_TIME})
                            with_prerequisite = replace(held, model=prerequisite)
                            results.append(with_prerequisite)
                            results.append(named_secondary_variant(
                                with_prerequisite, expansion_point, b'named.gen'))
                        if position == 'last':
                            duplicate_source = source.replace(f'{directive} {order}\n'.encode(),
                                                              f'{directive} {order} ./named.gen\n'.encode(), 1)
                            duplicate = replace(model, id=ident + '-duplicate',
                                                files={**files, 'Makefile': duplicate_source})
                            repeated = replace(held, model=duplicate)
                            if ordered_completion and mode in ('n', 't'):
                                results.extend(right_first_named_models(repeated, expansion_point, mode))
                            if ordered_completion:
                                repeated = order_named_completion(repeated)
                            if policy == 'optional' and mode == 'q' and saturated:
                                right_first = replace(
                                    duplicate, id=duplicate.id + '-right-first',
                                    expected={**duplicate.expected, 'stderr_template_hex': ''},
                                    seen=completed + b'tail\nread-1\nordinary-loaded-loaded-loaded\n',
                                    updates=written,
                                )
                                right_first = order_named_completion(
                                    replace(held, model=right_first), after='right')
                                results.append(right_first)
                                for keep_going in (False, True):
                                    results.append(earlier_named_question(
                                        right_first, duplicate, keep_going=keep_going))
                            results.append(repeated)
                            results.append(named_secondary_variant(repeated, expansion_point, b'named.gen'))

            failed_source = (header + 'include left.gen right.gen named.gen\n' + rules).encode()
            failed_source = failed_source.replace(b'+@printf "NAMED := loaded\\n" > "$@"', b'+@false')
            files = {'Makefile': failed_source, 'worker.py': worker, 'seen': ANCHOR}
            expected = {'exit_code': 1, 'stdout_template_hex': '',
                        'stderr_template_hex': (WAITING + deletion).hex()}
            model = debug.Model(f'forced-named-include-question-stop-{transport}-{slots}-slots', files,
                                (*base, '-q', './named.gen', 'all'), {'GNUMAKEFLAGS': ''}, expected,
                                completed, updates={**markers, 'left.gen': b'LEFT := loaded\n'},
                                mtimes_ns=dict.fromkeys(files, INPUT_TIME))
            results.append(HeldModel(model, True, second, first, before_second_stdout=b''))
    return results


def order_named_completion(held: HeldModel, *, after: str | None = None) -> HeldModel:
    model = held.model
    named_recipe = b'+@printf "NAMED := loaded\\n" > "$@"'
    named_command = b'+@python3 named_reap.py'
    makefile = model.files['Makefile']
    worker = model.files['worker.py']
    if after == 'tail':
        named_command += b' after-right-tail'
        tail = b'printf "tail\\n" >> seen'
        assert makefile.count(tail) == 1
        makefile = makefile.replace(tail, b'python3 named_reap.py write-right-tail')
    elif after == 'right':
        named_command += b' after-right'
        anchor = b'name, mode = sys.argv[1:]'
        assert worker.count(anchor) == 1
        worker = worker.replace(anchor, anchor + b"\nif name == 'right':\n"
                                b"    from named_reap import record_process\n"
                                b"    record_process('right.pid')")
    else:
        anchor = b"if release.read_bytes() != b'yes\\n':\n    raise SystemExit(96)\n"
        assert worker.count(anchor) == 1
        worker = worker.replace(anchor, anchor + b"\nif name == 'right':\n"
                                b"    from named_reap import wait_for_reap\n"
                                b"    wait_for_reap('named.pid')\n")
    assert makefile.count(named_recipe) == 1
    files = {**model.files, 'Makefile': makefile.replace(named_recipe, named_command),
             'worker.py': worker, 'named_reap.py': (SOURCES / 'named_reap.py').read_bytes()}
    echoed_recipe = named_recipe.removeprefix(b'+@').replace(b'$@', b'named.gen') + b'\n'
    echoed_command = named_command.removeprefix(b'+@') + b'\n'
    stdout = bytes.fromhex(model.expected['stdout_template_hex'])
    expected = {**model.expected,
                'stdout_template_hex': stdout.replace(echoed_recipe, echoed_command).hex()}
    model = replace(model, files=files, mtimes_ns={**model.mtimes_ns, 'named_reap.py': INPUT_TIME},
                    environment={**model.environment, 'PYTHONDONTWRITEBYTECODE': '1'},
                    expected=expected)
    assert held.before_second_stdout is not None
    return replace(held, model=model,
                   before_first_stdout=held.before_first_stdout.replace(echoed_recipe, echoed_command),
                   before_second_stdout=held.before_second_stdout.replace(echoed_recipe, echoed_command))


def right_first_named_models(held: HeldModel, expansion_point: bytes,
                             mode: str) -> tuple[HeldModel, HeldModel]:
    model = held.model
    tail = b'printf "tail\\n" >> seen\n' if mode == 'n' else b'touch right.gen\n' * 2
    stdout = bytes.fromhex(model.expected['stdout_template_hex'])
    assert stdout.count(tail) == model.seen.count(b'right\n') == 1
    expected = {**model.expected, 'stdout_template_hex': stdout.replace(tail, b'').hex()}
    model = replace(model, id=model.id + '-right-first', expected=expected,
                    seen=model.seen.replace(b'right\n', b'right\ntail\n'))
    ordered = order_named_completion(replace(held, model=model), after='right' if mode == 'n' else 'tail')
    return ordered, named_secondary_variant(ordered, expansion_point, b'named.gen')


def earlier_named_question(held: HeldModel, original: debug.Model, *, keep_going: bool) -> HeldModel:
    model = held.model
    source = model.files['Makefile']
    read = b'$(file >>seen,read-$(MAKE_RESTARTS))\n'
    prior = b'-include prior.gen\nprior.gen: ; @printf "prior\\n" > "$@"\n'
    assert source.count(read) == 1
    flags = ('-k',) if keep_going else ()
    args = (*model.args[:-2], *flags, './prior.gen', *model.args[-2:])
    stderr = bytes.fromhex(original.expected['stderr_template_hex'])
    stderr += b"make: *** No rule to make target 'prior.gen'."
    stderr += b'\n' if keep_going else b'  Stop.\n'
    expected = {**model.expected, 'exit_code': 1 if keep_going else 2,
                'stderr_template_hex': stderr.hex()}
    suffix = '-keep-earlier-question' if keep_going else '-earlier-question'
    seen = original.seen if keep_going else original.seen.removesuffix(b'ordinary---\n')
    model = replace(model, id=model.id + suffix, args=args, expected=expected, seen=seen,
                    files={**model.files, 'Makefile': source.replace(read, read + prior)},
                    updates=original.updates)
    return replace(held, model=model)


def primary_named_implicit_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = (
        b'.DEFAULT_GOAL := all\n$(file >>seen,read-$(MAKE_RESTARTS))\n'
        b'include left.gen right.gen\n'
    )
    rules = (
        b'left.gen: ; @python3 worker.py left include\n'
        b'right.gen:\n'
        b'\t@python3 worker.py right include\n'
        b'\t@$(file >>seen,tail-expanded)printf "tail\\n" >> seen\n'
        b'all: result\n'
        b'result: ; @$(file >>seen,ordinary-$(LEFT)-$(RIGHT))printf "ordinary\\n" > "$@"\n'
    )
    primary = b'Makefile: primer ; @printf "# remade\\n" >> "$@"\n'
    first = BEFORE_FIRST + b'tail-expanded\n'
    second = first + b'left\n'
    completed = second + b'right\ntail\n'
    restarted = completed + b'read-1\n'
    loaded = restarted + b'ordinary-loaded-loaded\n'
    current = b"make: 'Makefile' is up to date.\n"
    no_rule = b"make: Nothing to be done for 'Makefile'.\n"
    ordinary = b'printf "ordinary\\n" > "result"\n'
    append = b'printf "# remade\\n" >> "Makefile"\n'
    touch = b'touch Makefile\n'
    primer = {'primer': b'primer\n'}
    cases = (
        ('leaf', primary, primer, append, touch, (False, True)),
        ('builtin-prerequisite', primary, {**primer, 'primer.c': b'int main(void) { return 0; }\n'},
         b'cc     primer.c   -o primer\n' + append, b'touch primer\n' + touch, (False, True)),
        ('pattern-prerequisite', b'%mer: %mer.source ; @cp "$<" "$@"\n' + primary,
         {**primer, 'primer.source': b'rebuilt\n'}, b'cp "primer.source" "primer"\n' + append,
         b'touch primer\n' + touch, (False, True)),
        ('unruled', b'', {}, b'', b'', (False,)),
        ('implicit-primary', b'%akefile: %.template ; @cp "$<" "$@"\n',
         {'M.template': b'# newer template\n'}, b'cp "M.template" "Makefile"\n', touch, (False,)),
    )
    generated = {**markers, 'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'}
    results = []
    for transport in ('pipe', 'fifo'):
        for name, primary_rule, extra, dry_command, touch_command, ages in cases:
            files = {'Makefile': header + primary_rule + rules, 'worker.py': worker, 'seen': ANCHOR,
                     **extra}
            summary = no_rule if name == 'unruled' else current
            for stale_primer in ages:
                times = dict.fromkeys(files, INPUT_TIME)
                if 'primer' in files:
                    times['primer'] += 2_000_000_000 if stale_primer else -2_000_000_000
                implicit_inputs = extra.keys() - {'primer'}
                for filename in implicit_inputs:
                    times[filename] += 3_000_000_000
                stale = stale_primer or bool(implicit_inputs)
                dry_prefix = dry_command if stale else b''
                touch_prefix = touch_command if stale else b''
                modes = (
                    ('n', 0, dry_prefix, dry_prefix + summary + ordinary, loaded, {}),
                    ('q', 1, b'', b'', completed + b'ordinary--\n' if stale else loaded, {}),
                    ('t', 0, touch_prefix, summary + b'touch result\n', restarted, {'result': b''}),
                )
                for mode, status, prefix, suffix, seen, updates in modes:
                    args = ('--no-print-directory', '-j3', f'--jobserver-style={transport}',
                            '-' + mode, '-f', './Makefile', './Makefile', 'all')
                    age = 'newer-primer' if stale_primer else 'older-or-absent-primer'
                    ident = f'primary-named-implicit-{name}-{age}-{mode}-{transport}'
                    expected = {'exit_code': status, 'stdout_template_hex': (prefix + suffix).hex(),
                                'stderr_template_hex': ''}
                    model = debug.Model(ident, files, args, {'GNUMAKEFLAGS': ''}, expected, seen,
                                        updates={**generated, **updates}, mtimes_ns=times)
                    results.append(HeldModel(model, True, second, first,
                                             before_second_stdout=prefix, before_first_stdout=prefix))
    return results


def named_include_file_prerequisite_models(worker: bytes, markers: dict[str, bytes], *,
                                           optional_effect: str | None = None) -> list[HeldModel]:
    header = '.DEFAULT_GOAL := all\n$(file >>seen,read-$(MAKE_RESTARTS))\n'
    rules = (
        'named.gen: primer ; @printf "NAMED := loaded\\n" > "$@"\n'
        'left.gen: ; @python3 worker.py left include\n'
        'right.gen:\n'
        '\t@python3 worker.py right include\n'
        '\t@$(file >>seen,tail-expanded)printf "tail\\n" >> seen\n'
        'all: result\n'
        'result: ; @$(file >>seen,ordinary-$(LEFT)-$(RIGHT)-$(NAMED))printf "ordinary\\n" > "$@"\n'
    )
    command = b'printf "NAMED := loaded\\n" > "named.gen"\n'
    summary = b"make: 'named.gen' is up to date.\n"
    ordinary = b'printf "ordinary\\n" > "result"\n'
    touch_named = b'touch named.gen\n'
    missing = b"make: *** No rule to make target 'named.gen'.  Stop.\n"
    generated = {**markers, 'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'}
    results = []
    for transport in ('pipe', 'fifo'):
        for directive in ('include', '-include'):
            optional = directive == '-include'
            if optional_effect is not None and not optional:
                continue
            policy = 'optional' if optional else 'required'
            for position, order in (
                ('first', 'named.gen left.gen right.gen'),
                ('middle', 'left.gen named.gen right.gen'),
                ('last', 'left.gen right.gen named.gen'),
            ):
                if optional_effect == 'left-file' and position != 'middle':
                    continue
                source = (header + f'{directive} {order}\n' + rules).encode()
                before_tail = BEFORE_FIRST
                if optional_effect == 'left-file':
                    source = source.replace(b'left.gen: ; @python3',
                                            b'left.gen: ; @$(file >>seen,left-file)python3', 1)
                    before_tail += b'left-file\n'
                files = {'Makefile': source, 'worker.py': worker, 'seen': ANCHOR, 'primer': b'base input\n'}
                for mode in 'nqt':
                    split_pass = (optional and position == 'middle' and mode != 'q'
                                  and optional_effect is None)
                    first = before_tail if split_pass else before_tail + b'tail-expanded\n'
                    second = first + (b'left\ntail-expanded\n' if split_pass else b'left\n')
                    completed = second + b'right\ntail\n'
                    stderr = first_out = second_out = b''
                    status = 0
                    updates = generated
                    if mode == 'n':
                        first_out = second_out = command
                        stdout = command + command + summary + ordinary
                        seen = completed + b'read-1\nordinary-loaded-loaded-\n'
                    elif mode == 'q':
                        status = 2 if optional else 1
                        stderr = missing if optional else b''
                        stdout = b''
                        seen = completed if optional else completed + b'ordinary---\n'
                    else:
                        first_out = touch_named
                        second_out = touch_named + (b'touch left.gen\n' if split_pass else b'')
                        stdout = second_out + summary + b'touch result\n'
                        seen = completed + b'read-1\n'
                        updates = {**generated, 'named.gen': b'', 'result': b''}
                    args = ('-rR', '--no-print-directory', '-j3', f'--jobserver-style={transport}',
                            '-' + mode, './named.gen', 'all')
                    ident = f'named-include-file-prerequisite-{policy}-{position}-{mode}-{transport}'
                    if optional_effect == 'left-file':
                        ident += '-earlier-file-write'
                    expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                                'stderr_template_hex': stderr.hex()}
                    model = debug.Model(ident, files, args, {'GNUMAKEFLAGS': ''}, expected, seen,
                                        updates=updates, mtimes_ns=dict.fromkeys(files, INPUT_TIME))
                    held = HeldModel(model, not split_pass, second, first,
                                     before_second_stdout=second_out, before_first_stdout=first_out)
                    expansion_point = first if position == 'last' else BEFORE_FIRST
                    if optional_effect != 'secondary':
                        results.append(held)
                    if not optional or optional_effect == 'secondary':
                        results.append(named_secondary_variant(held, expansion_point, b'named.gen'))
                    if optional and position == 'middle':
                        if optional_effect == 'secondary':
                            effects = (('secondary-shell-success', b'$$(shell true)'),
                                       ('secondary-shell-nonzero', b'$$(shell false)'))
                        elif optional_effect is None:
                            effects = (('secondary-shell-empty', b'$$(shell )'),
                                       ('secondary-eval', b'$$(eval EXTRA = value)'))
                        else:
                            effects = ()
                        for effect in effects:
                            results.append(named_secondary_variant(
                                held, expansion_point, b'named.gen', effect=effect))
                    if optional_effect == 'left-file':
                        continue
                    duplicate_source = source.replace(f'{directive} {order}\n'.encode(),
                                                      f'{directive} {order} ./named.gen\n'.encode(), 1)
                    duplicate_source = duplicate_source.replace(b'named.gen: primer ;', b'named.gen: ;')
                    duplicate_files = {'Makefile': duplicate_source, 'worker.py': worker, 'seen': ANCHOR}
                    touches_earlier = optional and position == 'last' and mode == 't'
                    duplicate_second = second_out + b'touch left.gen\n' if touches_earlier else second_out
                    duplicate_expected = expected
                    if touches_earlier:
                        duplicate_stdout = duplicate_second + stdout[len(second_out):]
                        duplicate_expected = {**expected, 'stdout_template_hex': duplicate_stdout.hex()}
                    for slots in (2, 3):
                        duplicate_args = (*args[:2], f'-j{slots}', *args[3:])
                        duplicate_ident = f'duplicate-named-include-{position}-{mode}-{transport}-{slots}-slots'
                        if optional:
                            duplicate_ident += '-optional'
                        duplicate = replace(model, args=duplicate_args, files=duplicate_files,
                                            id=duplicate_ident, expected=duplicate_expected,
                                            mtimes_ns=dict.fromkeys(duplicate_files, INPUT_TIME))
                        waits_for_slot = mode == 'n' and position == 'last' and slots == 2
                        repeated = HeldModel(duplicate, not split_pass, second, first,
                                             before_second_stdout=duplicate_second,
                                             before_first_stdout=b'' if waits_for_slot else first_out)
                        if optional_effect == 'secondary':
                            repeated = named_secondary_variant(repeated, expansion_point, b'named.gen')
                        results.append(repeated)
    return results


def combined_touch_question_models(held_models: list[HeldModel]) -> list[HeldModel]:
    by_id = {held.model.id: held for held in held_models}
    summary = b"make: 'named.gen' is up to date.\n"
    touch_named = b'touch named.gen\n'
    prior_error = (
        b"Makefile:3: prior.gen: No such file or directory\n"
        b"make: *** No rule to make target 'missing-prerequisite', needed by 'prior.gen'.\n"
        b"Makefile:3: Failed to remake makefile 'prior.gen'.\n"
    )
    first = BEFORE_FIRST + b'tail-expanded\n'
    second = first + b'left\n'
    restarted = second + b'right\ntail\nread-1\n'
    results = []
    for policy in ('required', 'optional'):
        for position in ('first', 'middle', 'last'):
            for transport in ('pipe', 'fifo'):
                name = f'named-include-file-prerequisite-{policy}-{position}-t-{transport}'
                held = by_id[name]
                model = held.model
                base = tuple(arg for arg in model.args if arg != '-t')
                stdout = bytes.fromhex(model.expected['stdout_template_hex']).replace(summary, b'')
                for order, modes in (('qt', ('-q', '-t')), ('tq', ('-t', '-q'))):
                    ident = f'{name}-combined-{order}'
                    args = (*base[:-1], *modes, base[-1])
                    variant = replace(model, id=ident, args=args,
                                      expected={**model.expected, 'stdout_template_hex': stdout.hex()})
                    results.append(replace(held, model=variant))
                    if policy != 'optional' or position != 'middle':
                        continue
                    for earlier, directive in (('optional', b'-include'), ('required', b'include')):
                        required = earlier == 'required'
                        line = b'-include left.gen named.gen right.gen\n'
                        makefile = model.files['Makefile'].replace(
                            line, directive + b' prior.gen\n' + line, 1)
                        makefile += b'prior.gen: missing-prerequisite\n'
                        before = (*args[:-1], '-k', args[-1]) if required else args
                        updates = model.updates.copy()
                        if required:
                            del updates['result']
                        expected = {
                            'exit_code': 2 if required else 0,
                            'stdout_template_hex': (touch_named + (b'' if required else b'touch result\n')).hex(),
                            'stderr_template_hex': (prior_error * 2 if required else b'').hex(),
                        }
                        prior = replace(variant, id=f'{ident}-prior-{earlier}', args=before,
                                        files={**model.files, 'Makefile': makefile},
                                        expected=expected, seen=restarted, updates=updates)
                        results.append(HeldModel(prior, True, second, first,
                                                 before_first_stdout=touch_named,
                                                 before_second_stdout=touch_named))
    return results


def primary_shared_include_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = b'.DEFAULT_GOAL := all\n$(file >>seen,read-$(MAKE_RESTARTS))\n'
    rules = (
        b'left.gen: ; @python3 worker.py left include\n'
        b'right.gen:\n'
        b'\t@python3 worker.py right include\n'
        b'\t@$(file >>seen,tail-expanded)printf "tail\\n" >> seen\n'
        b'all: result\n'
        b'result: ; @$(file >>seen,ordinary-$(LEFT)-$(RIGHT))printf "ordinary\\n" > "$@"\n'
    )
    first = BEFORE_FIRST + b'tail-expanded\n'
    second = first + b'left\n'
    completed = second + b'right\n'
    restarted = completed + b'read-1\n'
    loaded = restarted + b'ordinary-loaded-loaded\n'
    append = b'printf "# remade\\n" >> "Makefile"\n'
    tail = b'printf "tail\\n" >> seen\n'
    current = b"make: 'Makefile' is up to date.\n"
    ordinary = b'printf "ordinary\\n" > "result"\n'
    deletion = b"make: *** Deleting file 'right.gen'\n"
    left_touch = b'touch left.gen\n'
    right_touch = b'touch right.gen\ntouch right.gen\n'
    primary_touch = b'touch Makefile\n'
    left = {**markers, 'left.gen': b'LEFT := loaded\n'}
    both = {**left, 'right.gen': b'RIGHT := loaded\n'}
    results = []
    for transport in ('pipe', 'fifo'):
        for slots, dotted in ((2, False), (3, False), (3, True)):
            include = b'include ./left.gen ./right.gen\n' if dotted else b'include left.gen right.gen\n'
            for dependency in WORKERS:
                on_left = dependency == 'left'
                primary = f'Makefile: {dependency}.gen ; @printf "# remade\\n" >> "$@"\n'.encode()
                files = {'Makefile': header + primary + rules, 'earlier.mk': include,
                         'worker.py': worker, 'seen': ANCHOR}
                dry = append + tail if on_left else tail + append
                touched = left_touch + (primary_touch + right_touch if on_left else right_touch + primary_touch)
                cases = (
                    ('n', 0, dry + append + current + ordinary, b'', loaded, both, append if on_left else b''),
                    ('q', 1, b'', deletion, completed + b'ordinary--\n', left, b''),
                    ('t', 0, touched + current + b'touch result\n', b'', restarted,
                     {**both, 'result': b''}, left_touch + (primary_touch if on_left else b'')),
                )
                for mode, status, stdout, stderr, seen, updates, second_out in cases:
                    args = ('-rR', '--no-print-directory', f'-j{slots}', f'--jobserver-style={transport}',
                            '-' + mode, '-f', 'earlier.mk', '-f', './Makefile', './Makefile', 'all')
                    spelling = 'dot' if dotted else 'plain'
                    ident = f'primary-shared-include-{dependency}-{mode}-{transport}-{slots}-slots-{spelling}'
                    expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                                'stderr_template_hex': stderr.hex()}
                    model = debug.Model(ident, files, args, {'GNUMAKEFLAGS': ''}, expected, seen,
                                        updates=updates, mtimes_ns=dict.fromkeys(files, INPUT_TIME))
                    results.append(HeldModel(model, True, second, first, before_second_stdout=second_out))
    return results


def primary_named_wait_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = b'.DEFAULT_GOAL := all\n$(file >>seen,read-$(MAKE_RESTARTS))\n'
    include = b'include left.gen right.gen\n'
    rules = (
        b'left.gen: ; @python3 worker.py left include\n'
        b'right.gen:\n'
        b'\t@python3 worker.py right include\n'
        b'\t@$(file >>seen,tail-expanded)printf "tail\\n" >> seen\n'
        b'all: result\n'
        b'result: ; @$(file >>seen,ordinary-$(LEFT)-$(RIGHT))printf "ordinary\\n" > "$@"\n'
    )
    recipe = b' ; @printf "# remade %s/%s\\n" "$^" "$|" >> "$@"\n'
    command = b'printf "# remade %s/%s\\n" '
    current = b"make: 'Makefile' is up to date.\n"
    ordinary = b'printf "ordinary\\n" > "result"\n'
    tail = b'printf "tail\\n" >> seen\n'
    touch_primary = b'touch Makefile\n'
    touch_result = current + b'touch result\n'
    touch_left = b'touch left.gen\n'
    touch_right = b'touch right.gen\ntouch right.gen\n'
    deletion = b"make: *** Deleting file 'right.gen'\n"
    first = BEFORE_FIRST + b'tail-expanded\n'
    second = first + b'left\n'
    generated_left = {**markers, 'left.gen': b'LEFT := loaded\n'}
    generated_both = {**generated_left, 'right.gen': b'RIGHT := loaded\n'}
    shapes = (
        ('local-normal', b'older .WAIT primer', False, b'older primer', False),
        ('local-order-only', b'| older .WAIT primer', False, b'', False),
        ('local-later', b'older .WAIT primer', True, b'older primer', False),
        ('shared-left-right', b'left.gen .WAIT right.gen', True, b'left.gen right.gen', True),
        ('shared-right-left', b'right.gen .WAIT left.gen', True, b'right.gen left.gen', True),
        ('shared-left-file', b'left.gen .WAIT primer', True, b'left.gen primer', True),
        ('shared-file-right', b'older .WAIT right.gen', True, b'older right.gen', True),
    )
    def record_secondary(seen: bytes, point: bytes) -> bytes:
        return seen.replace(point, point + b'secondary-Makefile-\n', 1).replace(
            b'read-1\n', b'read-1\nsecondary-Makefile-1\n', 1)

    results = []
    for name, prerequisites, later, normal, shared in shapes:
        source = header + (b'' if later else include) + b'Makefile: ' + prerequisites + recipe + rules
        deferred_clause = (b'.SECONDEXPANSION:\n'
                           b'Makefile: $$(file >>seen,secondary-$$@-$$(MAKE_RESTARTS))\n')
        secondary_source = source.replace(b'Makefile: ', deferred_clause + b'Makefile: ', 1)
        expansion_point = first if later else BEFORE_FIRST
        files = {'Makefile': source, 'worker.py': worker, 'seen': ANCHOR,
                 'older': b'older\n', 'primer': b'primer\n'}
        if later:
            files['earlier.mk'] = include
        append = command + b'"' + normal + b'" "" >> "Makefile"\n'
        completed = second + (b'right\n' if shared else b'right\ntail\n')
        restarted = completed + b'read-1\n'
        loaded = restarted + b'ordinary-loaded-loaded\n'
        for newer in ((False,) if shared else (False, True)):
            times = dict.fromkeys(files, INPUT_TIME)
            times['older'] -= 2_000_000_000
            times['primer'] += 500_000_000 if newer else -1_000_000_000
            stale = newer and bool(normal)
            if shared:
                early = name == 'shared-left-file'
                dry = (append + tail if early else tail + append) + append
                touched = touch_left + (touch_primary + touch_right if early else touch_right + touch_primary)
                cases = (
                    ('n', 0, b'', append if early else b'', dry + current + ordinary,
                     b'', loaded, generated_both),
                    ('q', 1, b'', b'', b'', deletion, completed + b'ordinary--\n', generated_left),
                    ('t', 0, b'', touch_left + (touch_primary if early else b''),
                     touched + touch_result, b'', restarted, {**generated_both, 'result': b''}),
                )
            else:
                dry = append if stale else b''
                touched = touch_primary if stale else b''
                cases = (
                    ('n', 0, dry, dry, dry * 2 + current + ordinary, b'', loaded, generated_both),
                    ('q', 1, b'', b'', b'', b'',
                     completed + b'ordinary--\n' if stale else loaded, generated_both),
                    ('t', 0, touched, touched, touched + touch_result,
                     b'', restarted, {**generated_both, 'result': b''}),
                )
            for mode, status, first_out, second_out, stdout, stderr, seen, updates in cases:
                for transport in ('pipe', 'fifo'):
                    args = ('-rR', '--no-print-directory', '-j3', f'--jobserver-style={transport}', '-' + mode)
                    if later:
                        args += ('-f', 'earlier.mk')
                    args += ('-f', './Makefile', './Makefile', 'all')
                    age = 'newer' if newer else 'older'
                    ident = f'primary-named-wait-{name}-{mode}-{transport}-{age}'
                    expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                                'stderr_template_hex': stderr.hex()}
                    model = debug.Model(ident, files, args, {'GNUMAKEFLAGS': ''}, expected, seen,
                                        updates=updates, mtimes_ns=times)
                    held = HeldModel(model, True, second, first,
                                     before_second_stdout=second_out, before_first_stdout=first_out)
                    results.append(held)
                    secondary = replace(model, id=ident + '-secondary',
                                        files={**files, 'Makefile': secondary_source},
                                        seen=record_secondary(seen, expansion_point))
                    results.append(replace(held, model=secondary,
                                           before_first=record_secondary(first, expansion_point),
                                           before_second=record_secondary(second, expansion_point)))
    return results


def carried_optional_mode_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = (
        '.DEFAULT_GOAL := all\n'
        '$(file >>seen,read-$(MAKE_RESTARTS))\n'
        '-include generated.gen\n'
        'generated.gen: left right ; @$(error failed dependencies must prevent this recipe)\n'
        'left: ; @python3 worker.py left fail\n'
        'right: ; @python3 worker.py right success\n'
    )
    tail = '\t@$(file >>seen,right-tail-expanded)printf "right-tail\\n" >> seen\n'
    ordinary = ('all: result\n'
                'result: ; @$(file >>seen,ordinary)printf "ordinary\\n" > "$@"\n')
    dry = b'printf "ordinary\\n" > "result"\n'
    modes = (('n', 0, dry), ('q', 1, b''), ('t', 0, b'touch result\n'))
    profiles = (
        ('stop-tail', False, True, ('', 'target', 'line', 'recurse')),
        ('keep-tail', True, True, ('', 'target')),
        ('stop-single', False, False, ('',)),
        ('keep-single', True, False, ('',)),
    )
    results = []
    for transport in ('pipe', 'fifo'):
        for name, keep, has_tail, output_modes in profiles:
            files = {'Makefile': (header + (tail if has_tail else '') + ordinary).encode(),
                     'worker.py': worker, 'seen': ANCHOR}
            first = BEFORE_FIRST + (b'right-tail-expanded\n' if has_tail else b'')
            for mode, status, ordinary_stdout in modes:
                second = first + b'left\n'
                stdout = b'left\n' + ordinary_stdout
                before_second_stdout = b'left\n' if keep else stdout
                stderr = WAITING if mode == 'q' and not keep else b''
                updates = markers.copy()
                if keep:
                    seen = second + b'right\n'
                    if has_tail:
                        seen += b'right-tail\n'
                    if mode != 't':
                        seen += b'ordinary\n'
                else:
                    if mode != 't':
                        second += b'ordinary\n'
                    seen = second + b'right\n'
                    if mode == 'n' and has_tail:
                        stdout += b'printf "right-tail\\n" >> seen\n'
                    if mode == 't':
                        updates['right'] = b''
                        stdout += b'touch right\n' * (2 if has_tail else 1)
                if mode == 't':
                    updates['result'] = b''
                for sync in output_modes:
                    args = ('-rR', '--no-print-directory', '-j2', f'--jobserver-style={transport}',
                            '-' + mode)
                    if keep:
                        args += ('-k',)
                    if sync:
                        args += ('-O' + sync,)
                    expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                                'stderr_template_hex': stderr.hex()}
                    ident = f'carried-optional-mode-{name}-{mode}-{transport}-{sync or "none"}'
                    model = debug.Model(ident, files, (*args, 'all'), {'GNUMAKEFLAGS': ''},
                                        expected, seen, updates=updates,
                                        mtimes_ns=dict.fromkeys(files, INPUT_TIME))
                    results.append(HeldModel(model, True, second, first,
                                             before_second_stdout=before_second_stdout))
                    if name == 'stop-tail' and mode == 'q' and not sync:
                        # Expansion output identifies the final query visit
                        # without advancing the file-effect cursor.
                        info = b'ordinary-query-visited\n'
                        info_files = {**files, 'Makefile': files['Makefile'].replace(
                            b'$(file >>seen,ordinary)', b'$(info ordinary-query-visited)')}
                        info_model = replace(
                            model, id=f'{ident}-without-file-write', files=info_files,
                            expected={**expected, 'stdout_template_hex': (stdout + info).hex()},
                            seen=seen.replace(b'ordinary\n', b''))
                        results.append(HeldModel(
                            info_model, True, second.removesuffix(b'ordinary\n'), first,
                            before_second_stdout=before_second_stdout + info))
    return results


def load_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    header = '$(file >>seen,read-$(MAKE_RESTARTS))\n'
    ordinary = ('.PHONY: all\n'
                'all: ; @$(file >>seen,ordinary-$(LEFT)-$(RIGHT)-$(TAIL)):\n')
    ordinary_expansion = '.PHONY: all\n.SECONDEXPANSION:\nall: $$(file >>seen,ordinary---)\n'
    left = 'left.gen: ; @$(file >>seen,expanded-left)python3 worker.py left include\n'
    right = 'right.gen: ; @$(file >>seen,expanded-right)python3 worker.py right include\n'
    independent = 'include left.gen right.gen\n' + left + right + ordinary
    dynamic = ('include left.gen right.gen tail.gen\n' + left + right
               + 'tail.gen: ; @$(file >>seen,expanded-tail)printf "TAIL := loaded\\n" > "$@"\n'
               + ordinary)
    blocked = (
        'generated.gen: left right ; @$(error failed prerequisites must block this recipe)\n'
        'left: ; @$(file >>seen,expanded-left)python3 worker.py left fail\n'
        'right: ; @$(file >>seen,expanded-right)python3 worker.py right success\n'
    )
    expanded = BEFORE_FIRST + b'expanded-left\nexpanded-right\n'
    after_left = expanded + b'left\n'
    dynamic_expanded = expanded + b'expanded-tail\n'
    expanded_goal = b'ordinary---\n'
    right_effect = b'right\n'
    loaded = {'left.gen': b'LEFT := loaded\n', 'right.gen': b'RIGHT := loaded\n'}
    restarted = right_effect + b'read-1\nordinary-loaded-loaded-\n'
    ordinary_summary = b"make: Nothing to be done for 'all'.\n"
    required_error = MISSING + b'make: *** [Makefile:4: left] Error 3\n'
    left_markers = {name: data for name, data in markers.items() if name.startswith('left.')}
    high = LoadProfile('normal', LOAD_HIGH, b'proc\n')
    low = LoadProfile('normal', LOAD_LOW, b'proc\n')
    drop = LoadProfile('drop-on-token-wait', LOAD_LOW, b'proc\ntoken-wait\n')
    cases = (
        ('queued-success', independent, (), False, LOAD_HIGH, high,
         expanded, after_left, after_left + restarted, 0, b'', b'', {**markers, **loaded}),
        ('low-success', independent, (), True, LOAD_LOW, low,
         expanded, after_left, after_left + restarted, 0, b'', b'', {**markers, **loaded}),
        ('dynamic-token-wait', dynamic, (), True, LOAD_HIGH, drop,
         dynamic_expanded, dynamic_expanded + b'left\n',
         dynamic_expanded + b'left\nright\nread-1\nordinary-loaded-loaded-loaded\n',
         0, b'', b'', {**markers, **loaded, 'tail.gen': b'TAIL := loaded\n', 'load.input': LOAD_LOW}),
        ('optional-stop', '-include generated.gen\n' + blocked + ordinary_expansion, (),
         False, LOAD_HIGH, high, expanded, after_left + expanded_goal,
         after_left + expanded_goal + right_effect, 0, b'left\n' + ordinary_summary, b'', markers),
        ('optional-keep', '-include generated.gen\n' + blocked + ordinary_expansion, ('-k',),
         False, LOAD_HIGH, high, expanded, after_left,
         after_left + right_effect + expanded_goal, 0, b'left\n' + ordinary_summary, b'', markers),
        ('required-stop', 'include generated.gen\n' + blocked + ordinary_expansion, (),
         False, LOAD_HIGH, high, expanded, None, after_left, 2, b'left\n', required_error, left_markers),
    )
    results = []
    for transport in ('pipe', 'fifo'):
        for (name, source, flags, overlap, initial_load, load, before_first,
             before_second, seen, status, stdout, stderr, updates) in cases:
            files = {'Makefile': (header + source).encode(), 'worker.py': worker,
                     'seen': ANCHOR, 'load.input': initial_load}
            args = ('-rR', '--no-print-directory', '-j2', '-l2',
                    f'--jobserver-style={transport}', *flags, 'all')
            expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                        'stderr_template_hex': stderr.hex()}
            model = debug.Model(f'load-{name}-{transport}', files, args, {'GNUMAKEFLAGS': ''},
                                expected, seen, updates=updates,
                                mtimes_ns=dict.fromkeys(files, INPUT_TIME))
            results.append(HeldModel(model, overlap, before_second, before_first,
                                     before_second_stdout=stdout if name == 'optional-stop' else None,
                                     load=load))
    return results


def load_direct_build_mode_models(available: list[HeldModel]) -> list[HeldModel]:
    modes = (
        ('n', 0, b':\n'),
        ('q', 1, b''),
        ('t', 0, b"make: Nothing to be done for 'all'.\n"),
    )
    results = []
    for held in available:
        model = held.model
        if not model.id.startswith(('load-queued-success-', 'load-low-success-',
                                    'load-dynamic-token-wait-')):
            continue
        for mode, status, stdout in modes:
            seen = model.seen
            if mode == 't':
                seen = seen[:seen.rindex(b'ordinary-')]
            expected = {**model.expected, 'exit_code': status, 'stdout_template_hex': stdout.hex()}
            args = (*model.args[:-1], f'-{mode}', model.args[-1])
            active_mode = replace(model, id=f'{model.id}-{mode}', args=args,
                                  expected=expected, seen=seen)
            results.append(replace(held, model=active_mode, before_second_stdout=b''))
    return results


def named_load_models(available: list[HeldModel]) -> list[HeldModel]:
    dry_named = b'printf "VALUE := rebuilt\\n" > named.gen\n'
    dry_right = b'python3 worker.py right include\n'
    dry_tail = b'printf "tail\\n" >> seen\n'
    rebuilt = b'right\ntail\nread-1\nordinary-loaded-loaded-rebuilt\n'
    results = []
    for held in available:
        base = held.model
        named_source = base.id.startswith('named-source-mode-')
        parallel_named = base.id.startswith('parallel-named-mode-') and base.id.endswith('-2-slots')
        if not (named_source or parallel_named):
            continue
        if parallel_named:
            position, mode, _, _, _ = base.id.removeprefix('parallel-named-mode-').split('-')
        for tag, load_bytes in (('high', LOAD_HIGH), ('low', LOAD_LOW)):
            files = {**base.files, 'load.input': load_bytes}
            model = replace(base, id=f'load-{base.id}-{tag}', files=files,
                            args=(*base.args[:2], '-l2', *base.args[2:]),
                            mtimes_ns=dict.fromkeys(files, INPUT_TIME))
            load = LoadProfile('normal', load_bytes, b'proc\n')
            if named_source:
                # Its only live worker does not need a load sample.
                results.append(replace(held, model=model, load=replace(load, trace=b'')))
                continue

            high = tag == 'high'
            stdout = bytes.fromhex(base.expected['stdout_template_hex'])
            seen, updates = base.seen, base.updates
            first_stdout = held.before_first_stdout
            before_second, second_stdout = held.before_second, held.before_second_stdout
            if high and position == 'middle' and mode in ('n', 'q'):
                # The named recipe executes with the queued ordinary remake
                # visit and is already current when the requested mode resumes.
                seen = before_second + rebuilt
                updates = {**updates, 'named.gen': b'VALUE := rebuilt\n'}
                stdout = stdout.removeprefix(dry_named * 2)
                first_stdout = second_stdout = b''
            elif high and position == 'last':
                if mode == 'n':
                    # The right worker starts only after a restart. Its tail
                    # and the named recipe are simulated again on that pass.
                    second_stdout = dry_right + dry_tail + dry_named
                    before_second += b'read-1\ntail-expanded\n'
                    seen = before_second + b'right\nread-2\nordinary-loaded-loaded-\n'
                    stdout = second_stdout + dry_tail + stdout
                    load = replace(load, second_trace=b'proc\nproc\n')
                elif mode == 'q':
                    # The query verdict retires the queued right recipe.
                    seen = before_second + b'ordinary---\n'
                    updates = {name: value for name, value in updates.items()
                               if not name.startswith('right.')}
                    before_second = second_stdout = None
            expected = {**model.expected, 'stdout_template_hex': stdout.hex()}
            model = replace(model, expected=expected, seen=seen, updates=updates)
            required = replace(held, model=model, load=load, overlap=not high,
                               before_first_stdout=first_stdout, before_second=before_second,
                               before_second_stdout=second_stdout)
            optional = optional_named_load_model(required, position, mode, high)
            directory_optional = direct_optional = optional
            if high and position == 'middle' and mode in ('n', 'q'):
                directory_optional = replace(
                    optional, model=named_load_witness(optional.model),
                    named_recipe=b'named.gen', named_parent_wait=True,
                )
                if mode == 'q':
                    direct_optional = directory_optional
            results.extend((required, direct_optional, directory_named_load_model(required),
                            directory_named_load_model(directory_optional),
                            builtin_load_model(required, explicit=True),
                            builtin_load_model(optional, explicit=True), builtin_load_model(required),
                            builtin_load_model(optional)))
            results.append(skipped_required_named_load_model(held, required, high))
    results.extend(stock_primary_load_models())
    return results


def skipped_required_named_load_model(base: HeldModel, required: HeldModel, high: bool) -> HeldModel:
    model = required.model
    files = {**model.files, 'Makefile': model.files['Makefile'] + b'.PHONY: named.gen\n'}
    updates = {name: value for name, value in base.model.updates.items()
               if name.startswith(('left.', 'right.'))}
    missing = b'Makefile:3: named.gen: No such file or directory\n'
    expected = {'exit_code': 2, 'stdout_template_hex': '', 'stderr_template_hex': missing.hex()}
    model = replace(model, id=model.id.replace('load-parallel-', 'load-phony-parallel-', 1),
                    files=files, expected=expected, seen=base.before_second + b'right\ntail\n',
                    updates=updates)
    load = LoadProfile('normal', LOAD_HIGH if high else LOAD_LOW, b'proc\n')
    return HeldModel(model, not high, base.before_second, base.before_first,
                     before_second_stdout=b'', load=load)


def stock_primary_load_models() -> list[HeldModel]:
    source = (b'include child.mk\nall: ; @printf \'%s\\n\' "$(PRIMARY) $(CHILD)"\n'
              b'child.mk: ; @printf \'%s\\n\' \'CHILD := loaded\' > $@\n')
    start = b'cat Makefile.sh >Makefile \n'
    mode_change = b'chmod a+x Makefile\n'
    dry_child = b'printf \'%s\\n\' \'CHILD := loaded\' > child.mk\n'
    dry_goal = b'printf \'%s\\n\' "suffix "\n'
    up_to_date = b"make: 'child.mk' is up to date.\n"
    touch_child = b'touch child.mk\n'
    worker = (SOURCES / 'stock-primary-cat.py').read_bytes()
    results = []
    for transport in ('pipe', 'fifo'):
        for tag, load_input in (('high', LOAD_HIGH), ('low', LOAD_LOW)):
            for optional, mode in ((False, 'n'), (False, 'q'), (False, 't'),
                                   (True, 'n'), (True, 'q'), (True, 't')):
                include_source = source.replace(b'include child.mk', b'-include child.mk') if optional else source
                replacement = include_source + b'PRIMARY := suffix\n'
                files = {'Makefile': include_source, 'Makefile.sh': replacement,
                         'stock-primary-cat.py': worker, 'load.input': load_input, 'seen': ANCHOR}
                times = {**dict.fromkeys(files, INPUT_TIME), 'Makefile.sh': INPUT_TIME + 1_000_000_000}
                updates = {'primary.started': b'ready\n', 'primary.release': b'yes\n',
                           'primary.done': b'done\n'}
                release_stdout, load_trace, stderr = start, b'proc\n', b''
                if mode == 'n':
                    updates['Makefile'] = replacement
                    if tag == 'low':
                        release_stdout += dry_child
                        stdout = release_stdout + mode_change + dry_child + up_to_date + dry_goal
                    else:
                        stdout = start + mode_change + dry_child * 2 + up_to_date + dry_goal
                elif mode == 'q':
                    stdout = start
                    stderr = b"make: *** Deleting file 'Makefile'\n"
                    if optional:
                        stderr += b"make: *** No rule to make target 'child.mk'.  Stop.\n"
                else:
                    updates.update({'Makefile': replacement, 'child.mk': b'', 'all': b''})
                    release_stdout += touch_child
                    load_trace = b''
                    stdout = release_stdout + b'touch Makefile\n' * 2 + up_to_date + b'touch all\n'
                status = 1 + int(optional) if mode == 'q' else 0
                expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                            'stderr_template_hex': stderr.hex()}
                args = ('--no-print-directory', '-j2', '-l2', f'--jobserver-style={transport}',
                        f'-{mode}', 'child.mk', 'all')
                name = 'load-stock-primary-optional-recipe' if optional else 'load-stock-primary-recipe'
                model = debug.Model(f'{name}-{mode}-{transport}-{tag}', files,
                                    args, {'GNUMAKEFLAGS': ''}, expected, ANCHOR,
                                    updates=updates, mtimes_ns=times)
                held = HeldModel(model, False, None, before_first_stdout=release_stdout,
                                 load=LoadProfile('normal', load_input, load_trace),
                                 stock_primary=True)
                results.extend((held, stock_primary_two_named_model(held, optional)))
                if mode == 't':
                    for named_first in (True, False):
                        touch = stock_primary_mixed_touch_model(held, optional, named_first)
                        results.append(touch)
                        results.extend(stock_primary_combined_touch_model(touch, modes)
                                       for modes in ('nt', 'qt', 'nqt'))
                else:
                    results.append(stock_primary_mixed_model(held, optional))
                    if mode == 'q':
                        for count, positions in (
                            (1, ('first', 'middle', 'last')),
                            (2, ('first', 'first-reversed', 'alternating',
                                 'last', 'last-adjacent', 'last-adjacent-reversed')),
                        ):
                            for position in positions:
                                query = stock_primary_three_query_model(held, optional, position, count)
                                ends_unnamed = position in ('first', 'first-reversed', 'middle')
                                # A held primary alone cannot order all later
                                # required jobs in these high-load queries.
                                if not (optional and ends_unnamed and held.load.at_release == LOAD_HIGH):
                                    results.append(query)
                                    results.append(replace(query, model=stock_primary_three_modes(query.model, 'nq')))
                                if position == 'first':
                                    results.extend(stock_primary_three_prefix_model(query, optional, count, modes)
                                                   for modes in ('n', 't', 'nt', 'qt', 'nqt'))
                                elif position in ('middle', 'alternating') or (position == 'last' and count == 2):
                                    results.append(stock_primary_three_interleaved_dry_run(query, optional, position))
                                    if position == 'middle':
                                        if optional:
                                            results.extend(stock_primary_three_optional_middle_touch(query, modes)
                                                           for modes in ('t', 'nt', 'qt', 'nqt'))
                                        else:
                                            results.extend(stock_primary_three_prefix_model(query, False, count, modes)
                                                           for modes in ('t', 'nt', 'qt'))
                                elif position.startswith('last-adjacent'):
                                    if not optional:
                                        dry = stock_primary_three_interleaved_dry_run(query, False, position)
                                        args = tuple('-j4' if arg == '-j3' else arg for arg in dry.model.args)
                                        results.append(replace(dry, model=replace(
                                            dry.model, id=f'{dry.model.id}-four-slots', args=args)))
                                        if query.load.at_release == LOAD_HIGH:
                                            results.extend(stock_primary_no_load_dry_overlap(dry, slots, first)
                                                           for slots in (2, 3, 4)
                                                           for first in ('primary', 'leaf'))
                                        else:
                                            for slots in (3, 4):
                                                args = tuple(f'-j{slots}' if arg == '-j3' else arg
                                                             for arg in dry.model.args if arg != '-l2')
                                                model = replace(
                                                    dry.model, args=args,
                                                    id=dry.model.id.replace('-low', f'-no-load-{slots}-slots'))
                                                results.append(replace(dry, model=model,
                                                                       load=replace(dry.load, trace=b'')))
                                    results.extend(stock_primary_three_final_touch_profiles(
                                        query, optional,
                                        extend_named=optional or position == 'last-adjacent'))
                                    if optional and position == 'last-adjacent-reversed':
                                        middle = stock_primary_insert_optional_middle(query)
                                        results.extend(stock_primary_three_final_touch_profiles(
                                            middle, True, extend_named=False,
                                            job_cases=(('-j2', '2-slots'), ('-j4', '4-slots'))))
                                    if optional:
                                        both = stock_primary_two_optional_touches(query)
                                        results.extend(stock_primary_three_final_touch_profiles(
                                            both, True, extend_named=False,
                                            job_cases=(('-j2', '2-slots'), ('-j4', '4-slots'))))
    results.extend(stock_primary_three_named_two_optional_cases(results))
    results.extend(stock_primary_two_optional_before_required_cases(results))
    return results


def stock_primary_two_named_model(held: HeldModel, optional: bool) -> HeldModel:
    model = held.model
    start = b'cat Makefile.sh >Makefile \n'
    chmod = b'chmod a+x Makefile\n'
    child = b'printf \'%s\\n\' \'CHILD := loaded\' > child.mk\n'
    extra = b'printf \'%s\\n\' \'EXTRA := loaded\' > extra.mk\n'
    extra_rule = b'extra.mk: ; @' + extra.removesuffix(b' > extra.mk\n') + b' > $@\n'
    files = dict(model.files)
    for name in ('Makefile', 'Makefile.sh'):
        text = files[name].replace(b'include child.mk\n',
                                   b'include child.mk\ninclude extra.mk\n')
        files[name] = text.replace(b'$(CHILD)', b'$(CHILD) $(EXTRA)') + extra_rule
    updates = dict(model.updates)
    if 'Makefile' in updates:
        updates['Makefile'] = files['Makefile.sh']
    up_to_date = b"make: 'child.mk' is up to date.\nmake: 'extra.mk' is up to date.\n"
    release = start
    stdout = start
    if '-n' in model.args:
        dry_goal = b'printf \'%s\\n\' "suffix  "\n'
        # An immediate optional result ends the first pass before extra.mk.
        if held.load.at_release == LOAD_LOW:
            release += child
            if not optional:
                release += extra
        stdout = release + chmod
        if held.load.at_release == LOAD_HIGH:
            stdout += child + extra
        elif optional:
            stdout += extra
        stdout += child + extra + up_to_date + dry_goal
    elif '-t' in model.args:
        release += b'touch child.mk\n'
        if not optional:
            release += b'touch extra.mk\n'
        stdout = release + b'touch Makefile\n' * 2
        if optional:
            stdout += b'touch extra.mk\n'
        stdout += up_to_date + b'touch all\n'
        updates['extra.mk'] = b''
    model = replace(model, id=model.id.replace('-recipe-', '-two-named-'), files=files,
                    args=(*model.args[:-1], 'extra.mk', model.args[-1]), updates=updates,
                    expected={**model.expected, 'stdout_template_hex': stdout.hex()})
    return replace(held, model=model, before_first_stdout=release)


def stock_primary_mixed_model(held: HeldModel, optional: bool) -> HeldModel:
    two_named = stock_primary_two_named_model(held, optional)
    model = two_named.model
    start = b'cat Makefile.sh >Makefile \n'
    chmod = b'chmod a+x Makefile\n'
    release = start
    updates = dict(held.model.updates)
    high = held.load.at_release == LOAD_HIGH
    status, stderr = 0, b''
    stdout = start + chmod
    if '-q' in model.args:
        status = 2 if optional and not high else 1
        if status == 2:
            stderr = b"make: *** No rule to make target 'child.mk'.  Stop.\n"
    elif high:
        if optional:
            stdout += b'printf \'%s\\n\' \'EXTRA := loaded\' > extra.mk\n'
    else:
        child = b'printf \'%s\\n\' \'CHILD := loaded\' > child.mk\n'
        release += child
        stdout = release + chmod + child
    if '-n' in model.args:
        value = b'loaded loaded' if high else b' loaded'
        stdout += b"make: 'child.mk' is up to date.\n" + b'printf \'%s\\n\' "suffix ' + value + b'"\n'
    updates['Makefile'] = model.files['Makefile.sh']
    if high:
        updates['child.mk'] = b'CHILD := loaded\n'
    if '-n' in model.args or not (high and optional):
        updates['extra.mk'] = b'EXTRA := loaded\n'
    expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                'stderr_template_hex': stderr.hex()}
    mode = 0o644 if optional and not high and '-n' in model.args else 0o755
    model = replace(model, id=model.id.replace('-two-named-', '-mixed-'),
                    args=held.model.args, updates=updates, expected=expected)
    return replace(held, model=model, before_first_stdout=release, stock_primary_mode=mode)


def stock_primary_mixed_touch_model(held: HeldModel, optional: bool, named_first: bool) -> HeldModel:
    model = stock_primary_two_named_model(held, optional).model
    files = dict(model.files)
    if not named_first:
        child = b'-include child.mk\n' if optional else b'include child.mk\n'
        extra = b'include extra.mk\n'
        for name in ('Makefile', 'Makefile.sh'):
            files[name] = files[name].replace(child + extra, extra + child)
    high = held.load.at_release == LOAD_HIGH
    release = held.before_first_stdout
    if not named_first and not high:
        release += b'touch extra.mk\n'
    primary_touched = (optional and named_first) or (high and not named_first)
    primary = b'touch Makefile\n' * 2 if primary_touched else b'chmod a+x Makefile\n'
    stdout = release + primary + b"make: 'child.mk' is up to date.\ntouch all\n"
    updates = {**model.updates, 'Makefile': files['Makefile.sh'], 'extra.mk': b'EXTRA := loaded\n'}
    position = 'first' if named_first else 'last'
    model = replace(model, id=model.id.replace('-two-named-', f'-mixed-{position}-'),
                    files=files, args=held.model.args, updates=updates,
                    expected={**model.expected, 'stdout_template_hex': stdout.hex()})
    load = replace(held.load, trace=b'' if optional and named_first else b'proc\n')
    return replace(held, model=model, before_first_stdout=release, load=load,
                   stock_primary_mode=0o644 if primary_touched else 0o755)


def stock_primary_three_query_model(held: HeldModel, optional: bool,
                                    position: str, named_count: int) -> HeldModel:
    model = stock_primary_two_named_model(held, optional).model
    files = dict(model.files)
    names = ('child', 'extra', 'leaf')
    named_goals = names[:named_count]
    positions = {
        'first': (0, 1, 2),
        'first-reversed': (1, 0, 2),
        'middle': (1, 0, 2),
        'alternating': (0, 2, 1),
        'last': (1, 2, 0),
        'last-adjacent': (2, 0, 1),
        'last-adjacent-reversed': (2, 1, 0),
    }
    order = tuple(names[index] for index in positions[position])
    includes = {name: f'include {name}.mk\n'.encode() for name in names}
    if optional:
        includes['child'] = b'-' + includes['child']
    reads = b''.join(includes[name] for name in order)
    old_reads = includes['child'] + includes['extra']
    for name in ('Makefile', 'Makefile.sh'):
        text = files[name].replace(old_reads, reads).replace(b'$(EXTRA)', b'$(EXTRA) $(LEAF)')
        files[name] = text + b"leaf.mk: ; @printf '%s\\n' 'LEAF := loaded' > $@\n"
    high = held.load.at_release == LOAD_HIGH
    primary_removed = high and order[-1] in named_goals
    updates = dict(held.model.updates)
    stdout = held.before_first_stdout
    stderr = b''
    if primary_removed:
        stderr = b"make: *** Deleting file 'Makefile'\n"
    else:
        updates['Makefile'] = files['Makefile.sh']
        stdout += b'chmod a+x Makefile\n'
        if high:
            written = ('child',) if optional and order[1] == 'child' else order
        else:
            written = tuple(name for name in order if name not in named_goals)
        updates.update({f'{name}.mk': f'{name.upper()} := loaded\n'.encode() for name in written})
    missing = optional and (primary_removed or not high)
    if missing:
        stderr += b"make: *** No rule to make target 'child.mk'.  Stop.\n"
    required_goals = tuple(f'{name}.mk' for name in order if name in named_goals)
    args = tuple('-j3' if arg == '-j2' else arg for arg in model.args[:-3])
    args = (*args, *required_goals, model.args[-1])
    expected = {'exit_code': 1 + int(missing), 'stdout_template_hex': stdout.hex(),
                'stderr_template_hex': stderr.hex()}
    name = model.id.replace('-two-named-', f'-three-mixed-{position}-{named_count}-')
    model = replace(model, id=name, files=files, args=args, updates=updates, expected=expected)
    return replace(held, model=model, stock_primary_mode=None if primary_removed else 0o755)


def stock_primary_three_modes(model: debug.Model, modes: str) -> debug.Model:
    index = model.args.index('-q')
    args = (*model.args[:index], *(f'-{mode}' for mode in modes), *model.args[index + 1:])
    name = model.id.replace('-q-', f'-{modes}-', 1)
    return replace(model, id=name, args=args)


def stock_primary_three_interleaved_dry_run(held: HeldModel, optional: bool,
                                           position: str) -> HeldModel:
    model = stock_primary_three_modes(held.model, 'n')
    start = model.args.index('-n') + 1
    goals = model.args[start:-1]
    sources = ('child.mk', 'extra.mk', 'leaf.mk')
    assignments = {name: f'{name[:-3].upper()} := loaded'.encode() for name in sources}
    recipes = {name: b"printf '%s\\n' '" + value + b"' > " + name.encode() + b'\n'
               for name, value in assignments.items()}
    commands = b''.join(recipes[name] for name in goals)
    release = held.before_first_stdout
    chmod = b'chmod a+x Makefile\n'
    high = held.load.at_release == LOAD_HIGH
    files = dict(model.files)
    second_worker = None
    second_stdout = None
    load = held.load
    primary_mode = 0o755
    if high and position == 'middle':
        written = sources
        stdout = release + chmod
        if optional:
            second_worker = 'child'
            second_stdout = stdout
            load = replace(load, second_trace=load.trace)
            stdout += recipes['leaf.mk'] + recipes['extra.mk']
    elif high:
        written = ('leaf.mk',)
        primary_mode = 0o644
        if position.startswith('last-adjacent'):
            queued = b''.join(recipes[name] for name in reversed(goals))
            second_worker = 'leaf'
            second_stdout = release + chmod + queued + b'./stock-primary-cat.py --leaf\n'
            load = replace(load, second_trace=load.trace * 2)
            stdout = second_stdout + queued + commands
        else:
            stdout = release + chmod + recipes['leaf.mk'] + commands * 3
    else:
        first_optional = optional and position == 'alternating'
        release += recipes[goals[0]] if first_optional else commands
        stdout = release + chmod
        if first_optional:
            primary_mode = 0o644
            stdout += recipes[goals[1]]
        stdout += commands
        written = tuple(name for name in sources if name not in goals)
    stdout += b''.join(f"make: '{name}' is up to date.\n".encode() for name in goals)
    values = b' '.join(b'loaded' if name in written else b'' for name in sources)
    stdout += b"printf '%s\\n' \"suffix " + values + b'\"\n'
    updates = {name: data for name, data in model.updates.items() if name not in sources}
    if second_worker is not None:
        target = f'{second_worker}.mk'
        rule_prefix = target.encode() + b': ; @'
        old_rule = recipes[target].replace(b'> ' + target.encode() + b'\n', b'> $@\n')
        recipe = f'./stock-primary-cat.py --{second_worker}\n'.encode()
        for name in ('Makefile', 'Makefile.sh'):
            files[name] = files[name].replace(rule_prefix + old_rule, rule_prefix + recipe)
        updates.update({f'{second_worker}.started': b'ready\n', f'{second_worker}.release': b'yes\n',
                        f'{second_worker}.done': b'done\n'})
    updates['Makefile'] = files['Makefile.sh']
    updates.update({name: assignments[name] + b'\n' for name in written})
    expected = {'exit_code': 0, 'stdout_template_hex': stdout.hex(), 'stderr_template_hex': ''}
    model = replace(model, files=files, expected=expected, updates=updates)
    return replace(held, model=model, before_first_stdout=release, stock_primary_mode=primary_mode,
                   before_second_stdout=second_stdout, load=load, stock_second_worker=second_worker)


def stock_primary_no_load_dry_overlap(held: HeldModel, slots: int, first: str) -> HeldModel:
    model = held.model
    args = tuple(f'-j{slots}' if arg == '-j3' else arg for arg in model.args if arg != '-l2')
    goals = args[-3:-1]
    named = b''.join(f"printf '%s\\n' '{goal[:-3].upper()} := loaded' > {goal}\n".encode()
                     for goal in goals)
    start = held.before_first_stdout
    chmod = b'chmod a+x Makefile\n'
    before_first = start if slots == 2 else start + named
    before_second = start + named
    if first == 'primary':
        before_second = start + (chmod + named if slots == 2 else named + chmod)
    stdout = start + (chmod + named if slots == 2 and first == 'primary' else named + chmod)
    stdout += named + b''.join(f"make: '{goal}' is up to date.\n".encode() for goal in goals)
    stdout += b'printf \'%s\\n\' "suffix   loaded"\n'
    expected = {**model.expected, 'stdout_template_hex': stdout.hex()}
    label = f'-no-load-{slots}-slots-{first}-first'
    model = replace(model, id=model.id.replace('-high', label), args=args, expected=expected)
    order = ('primary', 'leaf') if first == 'primary' else ('leaf', 'primary')
    return replace(held, model=model, overlap=True, release_order=order,
                   before_first_stdout=before_first, before_second_stdout=before_second,
                   stock_primary_mode=0o644 if first == 'primary' else 0o755,
                   load=replace(held.load, trace=b'', second_trace=b''))


def stock_primary_three_final_touch(held: HeldModel, modes: str) -> HeldModel:
    model = stock_primary_three_modes(held.model, modes)
    goals = model.args[-3:-1]
    named_touches = b''.join(f'touch {goal}\n'.encode() for goal in goals)
    high = held.load.at_release == LOAD_HIGH
    dry_run = 'n' in modes
    question = 'q' in modes
    removed = high and question
    release = held.before_first_stdout + named_touches
    if not high:
        release += b'touch leaf.mk\n'
    stdout = release
    stderr = b''
    updates = {name: data for name, data in model.updates.items() if name.startswith('primary.')}
    updates['leaf.mk'] = b'LEAF := loaded\n'
    primary_mode = None
    if removed:
        stderr = b"make: *** Deleting file 'Makefile'\n"
    else:
        primary_mode = 0o644 if high else 0o755
        stdout += b'touch Makefile\n' * 2 if high else b'chmod a+x Makefile\n'
        updates['Makefile'] = model.files['Makefile.sh']
        if dry_run:
            stdout += named_touches
    if not question:
        stdout += b''.join(f"make: '{goal}' is up to date.\n".encode() for goal in goals)
    stdout += b'touch all\n'
    if not dry_run:
        updates.update(dict.fromkeys((*goals, 'all'), b''))
    expected = {'exit_code': 0, 'stdout_template_hex': stdout.hex(),
                'stderr_template_hex': stderr.hex()}
    model = replace(model, expected=expected, updates=updates)
    return replace(held, model=model, before_first_stdout=release, stock_primary_mode=primary_mode)


def stock_primary_three_optional_final_touch(held: HeldModel, modes: str) -> HeldModel:
    model = stock_primary_three_modes(held.model, modes)
    goals = model.args[model.args.index('-t') + 1:-1]
    touches = tuple(f'touch {goal}\n'.encode() for goal in goals)
    read_lines = set(model.files['Makefile'].splitlines())
    optional_end = next(index for index, goal in enumerate(goals, 1)
                        if f'-include {goal}'.encode() in read_lines)
    through_optional = b''.join(touches[:optional_end])
    after_optional = b''.join(touches[optional_end:])
    has_followers = bool(after_optional)
    leaf_touch = b'touch leaf.mk\n'
    high = held.load.at_release == LOAD_HIGH
    interrupts_pass = has_followers and high
    dry_run = 'n' in modes
    question = 'q' in modes
    removed = question and (high or has_followers)
    release = held.before_first_stdout + through_optional
    if not high:
        release += leaf_touch + after_optional
    stdout = release
    stderr = b''
    updates = {name: data for name, data in model.updates.items() if name.startswith('primary.')}
    if not interrupts_pass or not question:
        updates['leaf.mk'] = b'' if interrupts_pass and not dry_run else b'LEAF := loaded\n'
    primary_mode = None
    if removed:
        stderr = b"make: *** Deleting file 'Makefile'\n"
        if interrupts_pass:
            stdout += after_optional
    else:
        touched_primary = high or has_followers
        primary_mode = 0o644 if touched_primary else 0o755
        stdout += b'touch Makefile\n' * 2 if touched_primary else b'chmod a+x Makefile\n'
        updates['Makefile'] = model.files['Makefile.sh']
        if interrupts_pass:
            stdout += after_optional + leaf_touch * 2
            if dry_run:
                stdout += through_optional + leaf_touch + after_optional
        if dry_run:
            stdout += through_optional + after_optional
    if not question:
        stdout += b''.join(f"make: '{goal}' is up to date.\n".encode() for goal in goals)
    stdout += b'touch all\n'
    if not dry_run:
        updates.update(dict.fromkeys((*goals, 'all'), b''))
    expected = {'exit_code': 0, 'stdout_template_hex': stdout.hex(),
                'stderr_template_hex': stderr.hex()}
    model = replace(model, expected=expected, updates=updates)
    return replace(held, model=model, before_first_stdout=release, stock_primary_mode=primary_mode)


def stock_primary_three_final_touch_profiles(
    held: HeldModel,
    optional: bool,
    *,
    extend_named: bool,
    job_cases: tuple[tuple[str, str], ...] = (
        ('-j2', '2-slots'), ('-j3', '3-slots'), ('-j4', '4-slots'), ('-j', 'unbounded'),
    ),
) -> Iterator[HeldModel]:
    make_profile = (stock_primary_three_optional_final_touch if optional
                    else stock_primary_three_final_touch)
    extra_counts = (3,) if optional else (3, 8)
    for modes in ('t', 'qt', 'nt', 'nqt'):
        base = make_profile(held, modes)
        for jobs, label in job_cases:
            args = tuple(jobs if arg == '-j3' else arg for arg in base.model.args)
            model = replace(base.model, id=f'{base.model.id}-{label}', args=args)
            profiles = [replace(base, model=model)]
            if held.load.at_release == LOAD_LOW:
                args = tuple(arg for arg in model.args if arg != '-l2')
                model = replace(model, id=model.id.replace('-low-', '-no-load-'), args=args)
                profiles.append(replace(base, model=model, load=replace(base.load, trace=b'')))
            for profile in profiles:
                yield profile
                if extend_named and jobs in ('-j2', '-j4'):
                    for count in extra_counts:
                        yield stock_primary_add_named_touch_sources(profile, count)


def stock_primary_add_named_touch_sources(held: HeldModel, named_count: int) -> HeldModel:
    model = held.model
    added = ['tail' if index == 1 else f'tail{index}' for index in range(1, named_count - 1)]
    sources = [f'{name}.mk' for name in added]
    includes = b''.join(f'include {source}\n'.encode() for source in sources)
    references = b''.join(f' $({name.upper()})'.encode() for name in added)
    rules = b''.join(f"{name}.mk: ; @printf '%s\\n' '{name.upper()} := loaded' > $@\n".encode()
                     for name in added)
    files = dict(model.files)
    for name in ('Makefile', 'Makefile.sh'):
        body = files[name]
        files[name] = (body.replace(b'include extra.mk\n', b'include extra.mk\n' + includes)
                       .replace(b'$(LEAF)', b'$(LEAF)' + references) + rules)
    updates = dict(model.updates)
    if 'Makefile' in updates:
        updates['Makefile'] = files['Makefile.sh']
    if 'extra.mk' in updates:
        updates.update(dict.fromkeys(sources, updates['extra.mk']))
    last_touch = b'touch extra.mk\n'
    last_summary = b"make: 'extra.mk' is up to date.\n"
    touches = b''.join(f'touch {source}\n'.encode() for source in sources)
    summaries = b''.join(f"make: '{source}' is up to date.\n".encode() for source in sources)
    stdout = (bytes.fromhex(model.expected['stdout_template_hex'])
              .replace(last_touch, last_touch + touches)
              .replace(last_summary, last_summary + summaries))
    expected = {**model.expected, 'stdout_template_hex': stdout.hex()}
    insert_after = model.args.index('extra.mk') + 1
    args = (*model.args[:insert_after], *sources, *model.args[insert_after:])
    model = replace(model, id=f'{model.id}-{named_count}-named', args=args,
                    files=files, expected=expected, updates=updates)
    return replace(held, model=model,
                   before_first_stdout=held.before_first_stdout.replace(last_touch, last_touch + touches))


def stock_primary_insert_optional_middle(held: HeldModel) -> HeldModel:
    extended = stock_primary_add_named_touch_sources(held, 3)
    model = extended.model
    files = dict(model.files)
    before = b'include tail.mk\n-include child.mk\n'
    after = b'-include child.mk\ninclude tail.mk\n'
    for name in ('Makefile', 'Makefile.sh'):
        assert files[name].count(before) == 1
        files[name] = files[name].replace(before, after)
    index = model.args.index('tail.mk')
    assert model.args[index + 1] == 'child.mk'
    args = (*model.args[:index], 'child.mk', 'tail.mk', *model.args[index + 2:])
    identifier = model.id.replace('last-adjacent-reversed', 'last-adjacent-optional-middle')
    return replace(held, model=replace(model, id=identifier, files=files, args=args))


def stock_primary_two_optional_touches(held: HeldModel) -> HeldModel:
    model = held.model
    files = dict(model.files)
    for name in ('Makefile', 'Makefile.sh'):
        assert files[name].count(b'include extra.mk\n') == 1
        files[name] = files[name].replace(b'include extra.mk\n', b'-include extra.mk\n')
    identifier = model.id.replace('stock-primary-optional-', 'stock-primary-both-optional-')
    return replace(held, model=replace(model, id=identifier, files=files))


def stock_primary_three_named_two_optional_cases(held_models: list[HeldModel]) -> Iterator[HeldModel]:
    by_id = {held.model.id: held for held in held_models}
    base_id = 'load-stock-primary-both-optional-three-mixed-last-adjacent-reversed-2-'
    samples = (('t-pipe-high-2-slots', False), ('qt-fifo-high-4-slots', True),
               ('t-pipe-low-4-slots', True), ('qt-fifo-no-load-2-slots', False),
               ('t-pipe-no-load-2-slots', False), ('t-fifo-no-load-4-slots', True),
               ('qt-pipe-no-load-4-slots', True))
    for sample, required_first in samples:
        held = stock_primary_add_named_touch_sources(by_id[base_id + sample], 3)
        model = held.model
        files = dict(model.files)
        args = model.args
        identifier = model.id
        if required_first:
            previous = b'-include extra.mk\ninclude tail.mk\n-include child.mk\n'
            reordered = b'include tail.mk\n-include extra.mk\n-include child.mk\n'
            for name in ('Makefile', 'Makefile.sh'):
                assert files[name].count(previous) == 1
                files[name] = files[name].replace(previous, reordered)
            index = args.index('extra.mk')
            args = (*args[:index], 'tail.mk', 'extra.mk', *args[index + 2:])
            identifier = identifier.replace('-last-adjacent-reversed-', '-last-adjacent-required-first-')
        goals = args[-4:-1]
        touches = tuple(f'touch {goal}\n'.encode() for goal in goals)
        boundary = 2 if required_first else 1
        through_optional = touches[:boundary]
        queued = touches[boundary:]
        high = held.load.at_release == LOAD_HIGH
        question = '-q' in args
        release = b'cat Makefile.sh >Makefile \n' + b''.join(through_optional)
        updates = {name: content for name, content in model.updates.items() if name.startswith('primary.')}
        updates.update(dict.fromkeys((*goals, 'all'), b''))
        if not high:
            release += b'touch leaf.mk\n' + b''.join(queued)
            updates['leaf.mk'] = b'LEAF := loaded\n'
        stdout = release
        if question:
            if high:
                stdout += b''.join(queued)
            stderr = b"make: *** Deleting file 'Makefile'\n"
        else:
            stdout += b'touch Makefile\n' * 2
            if high:
                stdout += b''.join(queued) + b'touch leaf.mk\n' * 2
                updates['leaf.mk'] = b''
            stdout += b''.join(f"make: '{goal}' is up to date.\n".encode() for goal in goals)
            updates['Makefile'] = files['Makefile.sh']
            stderr = b''
        expected = {'exit_code': 0, 'stdout_template_hex': (stdout + b'touch all\n').hex(),
                    'stderr_template_hex': stderr.hex()}
        model = replace(model, id=identifier, files=files, args=args, expected=expected, updates=updates)
        yield replace(held, model=model, before_first_stdout=release,
                      stock_primary_mode=None if question else 0o644)


def stock_primary_two_optional_before_required_cases(held_models: list[HeldModel]) -> Iterator[HeldModel]:
    by_id = {held.model.id: held for held in held_models}
    base_id = 'load-stock-primary-both-optional-three-mixed-last-adjacent-2-'
    samples = (('t-pipe-high-2-slots', None), ('nt-fifo-high-4-slots', None),
               ('qt-fifo-high-2-slots', None), ('nqt-pipe-no-load-4-slots', None),
               ('nt-pipe-no-load-4-slots', '-j'), ('nt-fifo-no-load-4-slots', '-j3'))
    leaf_touch = b'touch leaf.mk\n'
    optional_touch = b'touch extra.mk\n'
    required_touch = b'touch tail.mk\n'
    for sample, jobs in samples:
        held = stock_primary_add_named_touch_sources(by_id[base_id + sample], 3)
        model = held.model
        if jobs is not None:
            args = tuple(jobs if arg == '-j4' else arg for arg in model.args)
            slot_label = 'unbounded' if jobs == '-j' else '3-slots'
            model = replace(model, args=args, id=model.id.replace('-4-slots-', f'-{slot_label}-'))
        goals = model.args[-4:-1]
        high = held.load.at_release == LOAD_HIGH
        dry_run = '-n' in model.args
        question = '-q' in model.args
        release = b'cat Makefile.sh >Makefile \ntouch child.mk\n'
        if not high:
            release += leaf_touch + optional_touch
        queued_optional = optional_touch if high else b''
        updates = {name: content for name, content in model.updates.items() if name.startswith('primary.')}
        if not dry_run:
            updates.update(dict.fromkeys((*goals, 'all'), b''))
        if question:
            stdout = release + queued_optional + required_touch
            if not high:
                updates['leaf.mk'] = b'LEAF := loaded\n'
            stderr = b"make: *** Deleting file 'Makefile'\n"
        else:
            stdout = release + b'touch Makefile\n' * 2 + queued_optional
            if high:
                stdout += leaf_touch * 2
            stdout += required_touch
            if dry_run:
                if high:
                    stdout += b'touch child.mk\n' + leaf_touch + optional_touch + required_touch
                stdout += b'touch child.mk\n' + optional_touch + required_touch
            stdout += b''.join(f"make: '{goal}' is up to date.\n".encode() for goal in goals)
            updates['leaf.mk'] = b'' if high and not dry_run else b'LEAF := loaded\n'
            updates['Makefile'] = model.files['Makefile.sh']
            stderr = b''
        expected = {'exit_code': 0, 'stdout_template_hex': (stdout + b'touch all\n').hex(),
                    'stderr_template_hex': stderr.hex()}
        model = replace(model, expected=expected, updates=updates)
        yield replace(held, model=model, before_first_stdout=release,
                      stock_primary_mode=None if question else 0o644)


def stock_primary_three_prefix_model(held: HeldModel, optional: bool, named_count: int,
                                     modes: str) -> HeldModel:
    model = stock_primary_three_modes(held.model, modes)
    high = held.load.at_release == LOAD_HIGH
    dry_run = 'n' in modes
    question = 'q' in modes
    names = ('child.mk', 'extra.mk')[:named_count]
    release = held.before_first_stdout
    chmod = b'chmod a+x Makefile\n'
    summaries = b''.join(f"make: '{name}' is up to date.\n".encode() for name in names)
    updates = {**model.updates, 'Makefile': model.files['Makefile.sh']}
    if modes == 'n':
        printed = [f"printf '%s\\n' '{name[:-3].upper()} := loaded' > {name}\n".encode()
                   for name in names]
        if not high:
            release += printed[0] if optional else b''.join(printed)
            for name in names:
                updates.pop(name, None)
        stdout = release + chmod
        if not high:
            if optional:
                stdout += b''.join(printed[1:])
            stdout += b''.join(printed)
        value = 'loaded loaded loaded' if high else ' ' * named_count + ' '.join(['loaded'] * (3 - named_count))
        stdout += summaries + f'printf \'%s\\n\' "suffix {value}"\n'.encode()
        primary_mode = 0o644 if optional and not high else 0o755
        stderr = b''
        load = held.load
    else:
        touched = [f'touch {name}\n'.encode() for name in names]
        release += touched[0] if optional else b''.join(touched)
        load = replace(held.load, trace=b'' if optional else b'proc\n')
        if optional and question:
            updates.pop('Makefile')
            primary_mode = None
            stderr = b"make: *** Deleting file 'Makefile'\n"
            stdout = release + b''.join(touched[1:])
        else:
            primary_mode = 0o644 if optional else 0o755
            stdout = release + (b'touch Makefile\n' * 2 if optional else chmod)
            if optional:
                stdout += b''.join(touched[1:])
            if dry_run:
                stdout += b''.join(touched)
            stderr = b''
        if not question:
            stdout += summaries
        stdout += b'touch all\n'
        for name in names:
            if dry_run:
                updates.pop(name, None)
            else:
                updates[name] = b''
        if not dry_run:
            updates['all'] = b''
    expected = {'exit_code': 0, 'stdout_template_hex': stdout.hex(),
                'stderr_template_hex': stderr.hex()}
    model = replace(model, expected=expected, updates=updates)
    return replace(held, model=model, before_first_stdout=release, load=load,
                   stock_primary_mode=primary_mode)


def stock_primary_three_optional_middle_touch(held: HeldModel, modes: str) -> HeldModel:
    model = stock_primary_three_modes(held.model, modes)
    high = held.load.at_release == LOAD_HIGH
    dry_run = 'n' in modes
    question = 'q' in modes
    release = held.before_first_stdout + b'touch child.mk\n'
    if not high:
        release += b'touch extra.mk\n'
    stdout, stderr = release, b''
    updates = {**model.updates, 'extra.mk': b'EXTRA := loaded\n', 'leaf.mk': b'LEAF := loaded\n'}
    primary_mode = 0o644 if high else 0o755
    primary_removed = high and question
    if primary_removed:
        primary_mode = None
        updates.pop('Makefile')
        stderr = b"make: *** Deleting file 'Makefile'\n"
    else:
        stdout += b'touch Makefile\n' * 2 if high else b'chmod a+x Makefile\n'
    if dry_run:
        updates.pop('child.mk', None)
        if not primary_removed:
            stdout += b'touch child.mk\n'
    else:
        updates.update({'child.mk': b'', 'all': b''})
    if not question:
        stdout += b"make: 'child.mk' is up to date.\n"
    stdout += b'touch all\n'
    expected = {'exit_code': 0, 'stdout_template_hex': stdout.hex(),
                'stderr_template_hex': stderr.hex()}
    model = replace(model, expected=expected, updates=updates)
    return replace(held, model=model, before_first_stdout=release, stock_primary_mode=primary_mode)


def stock_primary_combined_touch_model(held: HeldModel, modes: str) -> HeldModel:
    model = held.model
    dry_run = 'n' in modes
    question = 'q' in modes
    updates = dict(model.updates)
    release = held.before_first_stdout
    primary_mode = held.stock_primary_mode
    stderr = b''
    stdout = release
    if question and primary_mode == 0o644:
        updates.pop('Makefile')
        primary_mode = None
        stderr = b"make: *** Deleting file 'Makefile'\n"
    else:
        stdout += b'touch Makefile\n' * 2 if primary_mode == 0o644 else b'chmod a+x Makefile\n'
        if dry_run:
            stdout += b'touch child.mk\n'
    if not question:
        stdout += b"make: 'child.mk' is up to date.\n"
    stdout += b'touch all\n'
    if dry_run:
        updates.pop('all')
        updates.pop('child.mk')
    index = model.args.index('-t')
    args = (*model.args[:index], *(f'-{mode}' for mode in modes), *model.args[index + 1:])
    expected = {**model.expected, 'stdout_template_hex': stdout.hex(), 'stderr_template_hex': stderr.hex()}
    return replace(held, model=replace(model, id=f'{model.id}-combined-{modes}', args=args,
                                       expected=expected, updates=updates),
                   stock_primary_mode=primary_mode)


def optional_named_load_model(held: HeldModel, position: str, mode: str, high: bool) -> HeldModel:
    model = held.model
    lines = model.files['Makefile'].splitlines(keepends=True)
    for index, line in enumerate(lines):
        if line.startswith(b'include '):
            names = line.removeprefix(b'include ').split()
            lines[index] = b''.join((b'-include ' if name == b'named.gen' else b'include ')
                                    + name + b'\n' for name in names)
            break
    files = {**model.files, 'Makefile': b''.join(lines)}
    stdout = bytes.fromhex(model.expected['stdout_template_hex'])
    seen, updates, expected = model.seen, model.updates, model.expected
    if mode == 'q' and (position != 'middle' or not high):
        seen = seen.removesuffix(b'ordinary---\n')
        missing = b"make: *** No rule to make target 'named.gen'.  Stop.\n"
        expected = {**expected, 'exit_code': 2, 'stderr_template_hex': missing.hex()}
    if position == 'middle':
        if mode == 'n' and high:
            # The optional write ends the first pass before the simulated
            # right recipe can be run in ordinary mode on the next read.
            prefix = b'python3 worker.py right include\nprintf "tail\\n" >> seen\n'
            before_second = held.before_second + b'read-1\ntail-expanded\n'
            seen = before_second + b'right\ntail\nread-2\nordinary-loaded-loaded-rebuilt\n'
            stdout = prefix + stdout
            held = replace(held, before_second=before_second, before_second_stdout=prefix)
        elif mode == 'q' and high:
            # The queued right recipe returns a question verdict without
            # spawning, so only the already written optional source remains.
            seen = held.before_second + b'ordinary---\n'
            updates = {name: value for name, value in updates.items()
                       if not name.startswith('right.')}
            held = replace(held, before_second=None, before_second_stdout=None)
        elif mode in ('n', 't'):
            # An immediately simulated named recipe ends the pass before
            # the right recipe expands. It starts after the left has exited.
            second = BEFORE_FIRST + b'left\ntail-expanded\n'
            seen = seen.replace(held.before_second, second, 1)
            held = replace(held, overlap=False, before_first=BEFORE_FIRST, before_second=second)
            if mode == 't':
                prefix = held.before_first_stdout + b'touch left.gen\n'
                stdout = prefix + stdout.removeprefix(held.before_first_stdout)
                held = replace(held, before_second_stdout=prefix, load=replace(held.load, trace=b''))
    expected = {**expected, 'stdout_template_hex': stdout.hex()}
    model = replace(model, id=model.id.replace('load-parallel-', 'load-optional-parallel-', 1),
                    files=files, expected=expected, seen=seen, updates=updates)
    return replace(held, model=model)


def load_build_mode_models(available: list[HeldModel], markers: dict[str, bytes]) -> list[HeldModel]:
    left_markers = {name: data for name, data in markers.items() if name.startswith('left.')}
    dry_worker = b'python3 worker.py right success\n'
    touch_worker = b'touch right\ntouch right\n'
    high = LoadProfile('normal', LOAD_HIGH, b'proc\n')
    low = LoadProfile('normal', LOAD_LOW, b'proc\n')
    results = []
    for held in available:
        model = held.model
        if model.id.startswith('carried-optional-mode-') and model.id.endswith('-none'):
            shape, tail, mode, transport, _ = model.id.removeprefix('carried-optional-mode-').split('-')
            files = {**model.files, 'load.input': LOAD_HIGH}
            args = ('-l2', *model.args)
            ident = f'load-carried-mode-{shape}-{tail}-{mode}-{transport}'
            if shape == 'keep':
                queued = replace(model, id=ident + '-high', files=files, args=args,
                                 mtimes_ns=dict.fromkeys(files, INPUT_TIME))
                results.append(replace(held, model=queued, overlap=False, load=high))
                continue

            before = held.before_first + b'left\n'
            stdout = b'left\n'
            if mode == 'n':
                stdout += dry_worker
                if tail == 'tail':
                    stdout += b'printf "right-tail\\n" >> seen\n'
                stdout += b'printf "ordinary\\n" > "result"\n'
            if mode == 't':
                stdout += touch_worker + b'touch result\n'
            updates = {**left_markers, **({'right': b'', 'result': b''} if mode == 't' else {})}
            expected = {**model.expected, 'stdout_template_hex': stdout.hex(), 'stderr_template_hex': ''}
            queued = replace(model, id=ident + '-high', files=files, args=args, updates=updates,
                             expected=expected, seen=before if mode == 't' else before + b'ordinary\n',
                             mtimes_ns=dict.fromkeys(files, INPUT_TIME))
            results.append(HeldModel(queued, False, None, held.before_first, load=high))
            if tail == 'tail':
                files = {**model.files, 'load.input': LOAD_LOW}
                overlapping = replace(model, id=ident + '-low', files=files, args=args,
                                      mtimes_ns=dict.fromkeys(files, INPUT_TIME))
                results.append(replace(held, model=overlapping, load=low))
        elif model.id.startswith('load-optional-stop-'):
            # A goal with only secondary-expansion effects does not inherit
            # the queued optional recipe's question result.
            summary = b"make: Nothing to be done for 'all'.\n"
            modes = (('n', dry_worker + summary), ('q', b''), ('t', touch_worker + summary))
            for mode, stdout in modes:
                expected = {**model.expected, 'stdout_template_hex': (b'left\n' + stdout).hex()}
                ident = model.id.replace('load-optional-stop-', 'load-optional-build-mode-') + '-' + mode
                queued = replace(model, id=ident, args=('-' + mode, *model.args), expected=expected,
                                 updates={**left_markers, **({'right': b''} if mode == 't' else {})},
                                 seen=held.before_second)
                results.append(HeldModel(queued, False, None, held.before_first, load=high))
    return results


def load_goal_summary_models(worker: bytes, markers: dict[str, bytes]) -> list[HeldModel]:
    left = ('$(file >>seen,read-$(MAKE_RESTARTS))\n'
            'left: ; @$(file >>seen,expanded-left)python3 worker.py left success\n')
    right = '{target}: ; @{ignore}$(file >>seen,expanded-right)python3 worker.py right {action}\n'
    phony = '.PHONY: all\n'
    ordinary = right.format(target='all', ignore='', action='success') + phony
    build_file = right.format(target='right.gen', ignore='', action='include')
    ignored = right.format(target='all', ignore='-', action='fail') + phony
    failing = right.format(target='all', ignore='', action='fail') + phony
    nothing = b"make: Nothing to be done for 'all'.\n"
    current = b"make: 'right.gen' is up to date.\n"
    ignored_error = b'make: [Makefile:3: all] Error 4 (ignored)\n'
    recipe_error = b'make: *** [Makefile:3: all] Error 4\n'
    generated = {'right.gen': b'RIGHT := loaded\n'}
    cases = (
        ('deferred-phony', ordinary, 'all', False, (), 0, nothing, b'', {}),
        ('deferred-file', build_file, 'right.gen', False, (), 0, current, b'', generated),
        ('deferred-prerequisite', build_file + 'all: right.gen\n', 'all', False,
         (), 0, nothing, b'', generated),
        ('deferred-ignored', ignored, 'all', False, (), 0, b'right\n' + nothing, ignored_error, {}),
        ('deferred-failed', failing, 'all', False, (), 2, b'right\n', recipe_error, {}),
        ('deferred-failed-keep', failing, 'all', False, ('-k',), 2, b'right\n', recipe_error, {}),
        ('immediate-phony', ordinary, 'all', True, (), 0, b'', b'', {}),
        ('immediate-ignored', ignored, 'all', True, (), 0, b'right\n', ignored_error, {}),
    )
    expanded = BEFORE_FIRST + b'expanded-left\nexpanded-right\n'
    before_second = expanded + b'left\n'
    results = []
    for transport in ('pipe', 'fifo'):
        for name, source, goal, overlap, flags, status, stdout, stderr, updates in cases:
            load = LOAD_LOW if overlap else LOAD_HIGH
            files = {'Makefile': (left + source).encode(), 'worker.py': worker,
                     'seen': ANCHOR, 'load.input': load}
            args = ('-rR', '--no-print-directory', '-j2', '-l2',
                    f'--jobserver-style={transport}', *flags, 'left', goal)
            expected = {'exit_code': status, 'stdout_template_hex': stdout.hex(),
                        'stderr_template_hex': stderr.hex()}
            model = debug.Model(f'load-goal-{name}-{transport}', files, args, {'GNUMAKEFLAGS': ''},
                                expected, before_second + b'right\n', updates={**markers, **updates},
                                mtimes_ns=dict.fromkeys(files, INPUT_TIME))
            results.append(HeldModel(model, overlap, before_second, expanded, before_second_stdout=b'',
                                     load=LoadProfile('normal', load, b'proc\n')))
    return results


def held_primary_debug_model(held: HeldModel) -> HeldModel:
    model = held.model
    command = b'+@printf "# remade\\n" >> "$@"'
    makefile = model.files['Makefile']
    if makefile.count(command) != 1 or held.before_second is None:
        raise h.HarnessError('invalid named primary debug fixture')
    makefile = makefile.replace(command, b'+@python3 worker.py primary append-primary')
    files = {**model.files, 'Makefile': makefile}
    updates = {**model.updates, 'Makefile': makefile + b'# remade\n',
               'primary.started': b'started\n', 'primary.release': b'yes\n',
               'primary.done': b'done\n'}
    prefix = held.before_first
    first = prefix + b'primary\n'
    model = replace(model, id=model.id.replace('forced-stale', 'held-forced-stale'),
                    files=files, updates=updates, seen=model.seen.replace(prefix, first, 1))
    return replace(held, model=model, before_primary=prefix, before_first=first,
                   before_second=held.before_second.replace(prefix, first, 1))


def shuffled_remake_models(held_models: list[HeldModel]) -> list[HeldModel]:
    by_id = {held.model.id: held for held in held_models}
    chosen = (
        'named-include-file-prerequisite-required-first-n-pipe',
        'named-include-file-prerequisite-required-last-q-fifo',
        'named-include-file-prerequisite-optional-middle-n-pipe',
        'named-include-file-prerequisite-optional-middle-t-fifo',
        'primary-named-group-primary-first-stale-n-fifo',
        'primary-named-group-primary-first-missing-peer-q-pipe',
        'primary-named-wait-shared-left-right-n-pipe-older',
        'primary-named-wait-shared-left-right-t-fifo-older',
    )
    results = []
    for name in chosen:
        held = by_id[name]
        model = held.model
        lines = bytes.fromhex(model.expected['stdout_template_hex']).splitlines(keepends=True)
        # For these seeds the two ordinary goal reports reverse. The remake
        # output before those reports and both held release boundaries agree.
        if lines:
            lines[-2:] = reversed(lines[-2:])
        expected = {**model.expected, 'stdout_template_hex': b''.join(lines).hex()}
        for shuffle in ('reverse', '1'):
            variant = replace(model, id=f'{name}-shuffle-{shuffle}',
                              args=(*model.args, f'--shuffle={shuffle}'), expected=expected)
            results.append(replace(held, model=variant))
    return results


def hold_debug_tail(model: debug.Model) -> debug.Model:
    source = model.files['Makefile']
    command = b'printf "TAIL := loaded\\n" > "$@"'
    if source.count(command) != 1:
        raise h.HarnessError('tail release requires one tail recipe')
    files = {**model.files, 'Makefile': source.replace(command, b'python3 tail-witness.py'),
             'tail-witness.py': (SOURCES / 'tail-witness.py').read_bytes()}
    return replace(model, files=files, updates={**model.updates, 'tail.release': b'yes\n'},
                   mtimes_ns={**model.mtimes_ns, 'tail-witness.py': model.mtimes_ns['Makefile']})


def named_load_witness(model: debug.Model) -> debug.Model:
    original = b'named.gen: ; @printf "VALUE := rebuilt\\n" > named.gen'
    source = model.files['Makefile']
    if original not in source:
        raise h.HarnessError('invalid named load recipe witness')
    files = {**model.files, 'Makefile': source.replace(
        original, b'named.gen: ; @python3 worker.py named named-value')}
    updates = {**model.updates, 'named.started': b'started\n',
               'named.release': b'yes\n', 'named.done': b'done\n'}
    return replace(model, files=files, updates=updates)


def directory_named_load_model(held: HeldModel) -> HeldModel:
    model = held.model
    leaf, path = b'named.gen', b'cfg/named.gen'
    files = {**model.files, 'cfg/.keep': b''}
    files['Makefile'] = files['Makefile'].replace(leaf, path)
    if held.named_recipe is not None:
        files['worker.py'] = files['worker.py'].replace(leaf, path)
    updates = {name.replace(leaf.decode(), path.decode()): content for name, content in model.updates.items()}
    expected = {**model.expected}
    for stream in ('stdout_template_hex', 'stderr_template_hex'):
        expected[stream] = bytes.fromhex(expected[stream]).replace(leaf, path).hex()
    args = tuple(arg.replace(leaf.decode(), path.decode()) for arg in model.args)
    model = replace(model, id='directory-' + model.id, files=files, args=args, updates=updates,
                    expected=expected, mtimes_ns={**model.mtimes_ns, 'cfg/.keep': INPUT_TIME})
    return replace(held, model=model,
                   before_first_stdout=held.before_first_stdout.replace(leaf, path),
                   before_second_stdout=(held.before_second_stdout.replace(leaf, path)
                                         if held.before_second_stdout is not None else None),
                   second_stdout_barrier=(held.second_stdout_barrier.replace(leaf, path)
                                          if held.second_stdout_barrier is not None else None),
                   named_recipe=path if held.named_recipe is not None else None)


def builtin_load_model(held: HeldModel, *, explicit: bool = False) -> HeldModel:
    model = held.model
    files = model.files
    if explicit:
        files = {**files, 'Makefile': files['Makefile'] + b'Makefile: ;\n'}
    primary_visit = b" Considering target file 'Makefile'.\n"
    stock_visit = primary_visit + b'Directory . cache invalidated (count 1 != command 2)\n'

    def builtin_stdout(stdout: bytes) -> bytes:
        stdout = stdout.replace(b' -rR ', b' ')
        return stdout if explicit else stdout.replace(primary_visit, stock_visit)

    expected = {**model.expected}
    stdout = bytes.fromhex(expected['stdout_template_hex'])
    expected['stdout_template_hex'] = builtin_stdout(stdout).hex()
    prefix = 'explicit-builtin-' if explicit else 'builtin-'
    model = replace(model, id=prefix + model.id, files=files, expected=expected,
                    args=tuple(arg for arg in model.args if arg != '-rR'))
    second = held.before_second_stdout
    return replace(held, model=model,
                   before_first_stdout=builtin_stdout(held.before_first_stdout),
                   before_second_stdout=builtin_stdout(second) if second is not None else None)


def hold_stock_primary_child(held: HeldModel) -> HeldModel:
    if (not held.stock_primary or held.load is None or held.overlap
            or held.stock_second_worker is not None or '-n' not in held.model.args):
        raise h.HarnessError('invalid held stock primary child fixture')
    model = held.model
    files = dict(model.files)
    old = b"child.mk: ; @printf '%s\\n' 'CHILD := loaded' > $@\n"
    recipe = b'child.mk: ; @./stock-primary-cat.py --child\n'
    for name in ('Makefile', 'Makefile.sh'):
        if files[name].count(old) != 1:
            raise h.HarnessError('invalid stock primary child recipe')
        files[name] = files[name].replace(old, recipe)
    updates = {**model.updates, 'Makefile': files['Makefile.sh'], 'child.started': b'ready\n',
               'child.release': b'yes\n', 'child.done': b'done\n'}
    return replace(held, model=replace(model, files=files, updates=updates),
                   stock_second_worker='child', load=replace(held.load, second_trace=held.load.trace))


def remake_debug_models(held_models: list[HeldModel]) -> list[HeldModel]:
    data = tomllib.loads((SOURCES / 'debug-models.toml').read_text())
    if data.get('schema_version') != 1:
        raise h.HarnessError('unsupported remake debug model schema')
    by_id = {held.model.id: held for held in held_models}
    for mode in 'nqt':
        base = f'later-primary-named-mode-forced-stale-{mode}-pipe-3-slots'
        held = held_primary_debug_model(by_id[base])
        by_id[held.model.id] = held
    selected = []
    seen = set()
    has_load_profiles = any(held.load is not None for held in held_models)
    for row in data['profiles']:
        name, flag = row['case'], row['flag']
        fifo = row.get('fifo', False)
        trace_transports = row.get('second_trace_transports', [])
        tail_barrier = row.get('tail_stdout_barrier')
        second_barrier = row.get('second_stdout_barrier')
        hold_named = row.get('hold_named', False)
        hold_stock_child = row.get('hold_stock_child', False)
        requires_load = row.get('requires_load', False)
        if requires_load is True and not has_load_profiles:
            continue
        held = by_id.get(name)
        named_count = row.get('named_count')
        if named_count is not None:
            required_tail = (named_count in (3, 8)
                             and name.startswith('load-stock-primary-three-mixed-last-adjacent-2-'))
            optional_endpoint = named_count == 4 and name.startswith((
                'load-stock-primary-optional-three-mixed-last-adjacent-2-',
                'load-stock-primary-optional-three-mixed-last-adjacent-reversed-2-',
            ))
            if (held is None or not isinstance(named_count, int) or not (required_tail or optional_endpoint)
                    or name.endswith('-named') or '-t' not in held.model.args):
                raise h.HarnessError('invalid longer stock primary remake debug model')
            held = stock_primary_add_named_touch_sources(held, named_count)
            name = held.model.id
        if (held is None or (name, flag) in seen or not isinstance(requires_load, bool)
                or (held.load is not None) != requires_load
                or flag not in ('b,m', 'm', 'm,v') or not isinstance(fifo, bool)
                or not isinstance(hold_named, bool)
                or not isinstance(hold_stock_child, bool)
                or (hold_named and (flag != 'm,v' or not requires_load or trace_transports))
                or (fifo and flag != 'm,v')
                or not isinstance(trace_transports, list)
                or any(transport not in ('pipe', 'fifo') for transport in trace_transports)
                or len(trace_transports) != len(set(trace_transports))
                or ('fifo' in trace_transports and not fifo)
                or (trace_transports and flag != 'm,v')
                or (trace_transports and second_barrier is not None)
                or (tail_barrier is not None and
                    (not requires_load or set(trace_transports) != {'pipe', 'fifo'}))
                or (flag == 'm,v' and '--jobserver-style=pipe' not in held.model.args)):
            raise h.HarnessError('invalid remake debug model')
        seen.add((name, flag))
        if hold_stock_child:
            held = hold_stock_primary_child(held)
        stdout = row['stdout'].replace('@SPACE@', ' ').encode()
        prefixes = row['release_prefixes']
        primary = held.before_primary is not None
        has_second_release = held.before_second is not None or held.stock_second_worker is not None
        count = 1 + int(has_second_release) + int(primary)
        if (len(prefixes) != count or prefixes != sorted(prefixes)
                or not 0 < prefixes[0] <= prefixes[-1] <= len(stdout)):
            raise h.HarnessError('invalid remake debug release prefixes')
        if primary and any(not stdout[:end].endswith(barrier)
                           for end, barrier in zip(prefixes, PRIMARY_BARRIERS, strict=True)):
            raise h.HarnessError('invalid named primary debug release barrier')
        first = prefixes[int(primary)]
        second = prefixes[-1] if has_second_release else None
        second_trace = stdout[first:second] if second is not None else b''
        if trace_transports and (not second_trace or b'@BIN@' in second_trace
                                 or b'Using jobserver controller ' in second_trace):
            raise h.HarnessError('invalid second release trace barrier')
        if tail_barrier is not None:
            if (not isinstance(tail_barrier, str) or not tail_barrier
                    or tail_barrier.encode() not in second_trace):
                raise h.HarnessError('invalid tail release trace barrier')
            tail_barrier = tail_barrier.encode()
        args = (*held.model.args[:-1], f'--debug={flag}', held.model.args[-1])
        model = replace(held.model, id=f'remake-debug-{name}-{flag.replace(",", "")}', args=args,
                        expected={**held.model.expected, 'stdout_template_hex': stdout.hex()})
        if tail_barrier is not None:
            model = hold_debug_tail(model)
        if hold_named:
            if primary or held.release_order != WORKERS:
                raise h.HarnessError('invalid named load recipe witness')
            if second is not None and second_barrier is None:
                second_barrier = NAMED_LOAD_RIGHT_BARRIER.decode()
            if held.named_recipe is None:
                model = named_load_witness(model)
            # The verbose trace has its own release point.
            held = replace(held, named_recipe=b'named.gen', named_parent_wait=False)
        if second_barrier is not None:
            if (not isinstance(second_barrier, str) or not second_barrier or second is None
                    or not stdout[:second].endswith(second_barrier.encode())):
                raise h.HarnessError('invalid second release trace barrier')
            held = replace(held, second_stdout_barrier=second_barrier.encode())
        selected.append(replace(held, model=model, before_first_stdout=stdout[:first],
                                before_second_stdout=stdout[:second] if second is not None else None,
                                before_primary_stdout=stdout[:prefixes[0]] if primary else b'',
                                second_stdout_barrier=(second_trace if 'pipe' in trace_transports
                                                       else held.second_stdout_barrier),
                                tail_stdout_barrier=tail_barrier))
        if fifo:
            # Keep the same expected trace around the separately verified live path.
            if '-pipe' not in name or b'Using jobserver controller 3,4\n' not in stdout[:first]:
                raise h.HarnessError('FIFO debug model requires a pipe controller trace')
            fifo_stdout = stdout.replace(b'--jobserver-style=pipe', b'--jobserver-style=fifo')
            fifo_args = tuple('--jobserver-style=fifo' if arg == '--jobserver-style=pipe' else arg
                              for arg in args)
            fifo_model = replace(model, id=model.id.replace('-pipe', '-fifo'), args=fifo_args,
                                 expected={**model.expected, 'stdout_template_hex': fifo_stdout.hex()})
            selected.append(replace(held, model=fifo_model, fifo_controller=True,
                                    before_first_stdout=fifo_stdout[:first],
                                    before_second_stdout=fifo_stdout[:second] if second is not None else None,
                                    before_primary_stdout=fifo_stdout[:prefixes[0]] if primary else b'',
                                    second_stdout_barrier=(second_trace if 'fifo' in trace_transports
                                                           else held.second_stdout_barrier),
                                    tail_stdout_barrier=tail_barrier))
    variants = []
    for held in selected:
        if held.model.id.startswith(('remake-debug-load-parallel-named-mode-',
                                     'remake-debug-load-optional-parallel-named-mode-')):
            variants.extend((directory_named_load_model(held), builtin_load_model(held, explicit=True),
                             builtin_load_model(held)))
    return selected + variants


def active_workers(parent: int, proc: Path,
                   allowed: tuple[str, ...] = WORKERS) -> dict[str, tuple[int, int]]:
    workers = {}
    for token in (proc / 'task' / str(parent) / 'children').read_bytes().split():
        pid = int(token)
        try:
            command = Path('/proc', str(pid), 'cmdline').read_bytes().split(b'\0')
            if len(command) != 5 or command[:2] != [b'python3', b'worker.py']:
                continue
            name = command[2].decode('ascii')
            owner, started_at = proc_identity(pid)
        except (FileNotFoundError, ProcessLookupError):
            continue
        if name not in allowed or name in workers or owner != parent or started_at <= 0:
            raise h.HarnessError('invalid held remake worker identity')
        workers[name] = (pid, started_at)
    return workers


def poll_wait(proc: Path, channel: str = '') -> tuple[int | None, bool]:
    if not X86_64:
        return None, False
    try:
        fields = (proc / 'syscall').read_text().split()
        if len(fields) != 9:
            return None, False
        number = int(fields[0])
        argument = int(fields[3], 0)
        # Linux x86-64 poll takes a signed millisecond timeout. ppoll takes
        # a pointer to a timespec, with NULL denoting an indefinite wait.
        blocking = ((number == 7 and argument & 0xffffffff != 0)
                    or (number == 271 and argument == 0))
        if number == 270 and channel.split('.', 1)[0] == 'poll_schedule_timeout':
            # GNU first waits with a timeout while load-delayed work exists.
            # Once it starts that work, its next descriptor wait can be
            # indefinite. The sleeping task and poll channel qualify both.
            state = (proc / 'stat').read_bytes().rpartition(b') ')[2]
            blocking = (state.startswith(b'S ') and int(fields[1], 0) > 0
                        and any(int(value, 0) for value in fields[2:5]))
        return number, blocking
    except (OSError, ValueError):
        return None, False


def named_parent_wait_witness(parent: int, proc: Path, work: Path,
                              allowed: tuple[str, ...], stdout: bytes) -> dict | None:
    channel = (proc / 'wchan').read_text().strip()
    number, blocked = (None, True) if channel in WAIT_CHANNELS else poll_wait(proc, channel)
    if not blocked:
        return None
    workers = active_workers(parent, proc, allowed)
    if set(workers) != {'named'}:
        return None
    children = (proc / 'task' / str(parent) / 'children').read_bytes().split()
    if children != [str(workers['named'][0]).encode()]:
        return None
    if (work / 'right.started').exists() or (work / 'left.done').read_bytes() != b'done\n':
        return None
    return {'parent': parent, 'workers': workers, 'wchan': channel, 'poll_syscall': number,
            'seen_hex': (work / 'seen').read_bytes().hex(), 'stdout_hex': stdout.hex()}


def execute(case: h.Case, runtime: Path, binary: Path,
            wait_samples: set[tuple[str, int | None]] | None = None, *,
            load: LoadProfile | None = None, load_shim: Path | None = None,
            wait_stdout: Callable[[Path, bytes], bytes] | None = None,
            release_order: tuple[str, str] = WORKERS, hold_primary: bool = False,
            second_stdout_barrier: bytes | None = None,
            tail_stdout_barrier: bytes | None = None, named_recipe: bytes | None = None,
            named_parent_wait: bool = False):
    if sorted(release_order) != list(WORKERS):
        raise h.HarnessError('held release order must name both workers')
    order = ('primary', *release_order) if hold_primary else release_order
    named_barrier = NAMED_LOAD_BARRIER.replace(b'named.gen', named_recipe) if named_recipe is not None else None
    allowed = (*order, 'named') if named_barrier is not None else order
    work = runtime / 'work'
    trace = runtime / 'load.trace'
    if load is not None:
        if load_shim is None:
            raise h.HarnessError('load profiles require a preload shim')
        trace.unlink(missing_ok=True)
        case = replace(case, environment={**case.environment, 'LD_PRELOAD': str(load_shim),
                                          'RMAKE_TEST_LOAD': load.mode, 'RMAKE_LOAD_TRACE': str(trace),
                                          'RMAKE_LOAD_AVERAGE': '100'})
    releases = []
    released = set()
    previous = None

    def observe(parent: int, stdout: bytes) -> None:
        nonlocal previous
        phase = len(releases)
        if phase == len(order):
            return
        if hold_primary and not stdout.endswith(PRIMARY_BARRIERS[phase]):
            return
        if (phase == len(order) - 1 and tail_stdout_barrier is not None
                and tail_stdout_barrier in stdout):
            marker = work / 'tail.release'
            if not marker.exists():
                marker.write_bytes(b'yes\n')
        proc = Path('/proc', str(parent))
        try:
            if named_barrier is not None and phase == 1 and not (work / 'named.release').exists():
                witness = None
                if named_parent_wait:
                    # The quiet fixture has no verbose anchor. Wait until the
                    # parent is blocked on the named child alone.
                    witness = named_parent_wait_witness(parent, proc, work, allowed, stdout)
                    if witness is None or witness != previous:
                        previous = witness
                        return
                elif named_barrier not in stdout or 'named' not in active_workers(parent, proc, allowed):
                    # Verbose cases wait for debug output from both roots.
                    return
                if (work / 'named.started').read_bytes() != b'started\n':
                    raise h.HarnessError('unexpected held named recipe marker')
                temporary = work / 'named.release.tmp'
                temporary.write_bytes(b'yes\n')
                temporary.chmod(0o644)
                temporary.rename(work / 'named.release')
                if witness is not None:
                    releases[0]['named_wait_witness'] = witness
                return
            if (second_stdout_barrier is not None and phase == len(order) - 1
                    and not stdout.endswith(second_stdout_barrier)):
                return
            channel = (proc / 'wchan').read_text().strip()
            number, blocked = (None, True) if channel in WAIT_CHANNELS else poll_wait(proc, channel)
            if wait_samples is not None:
                wait_samples.add((channel, number))
            if not blocked:
                return
            workers = active_workers(parent, proc, allowed)
            if 'named' in workers:
                return
            if not workers or released.intersection(workers):
                return
            if hold_primary and (set(workers) != set(order[phase:])
                                 or any((work / f'{name}.done').read_bytes() != b'done\n'
                                        for name in order[:phase])):
                return
            for name in workers:
                if (work / f'{name}.started').read_bytes() != b'started\n':
                    raise h.HarnessError('unexpected held remake worker marker')
                if (work / f'{name}.done').exists() or (work / f'{name}.release').exists():
                    raise h.HarnessError('remake worker escaped its release barrier')
            seen = (work / 'seen').read_bytes()
            load_bytes = (work / 'load.input').read_bytes() if load is not None else b''
            load_trace = trace.read_bytes() if load is not None and trace.exists() else b''
        except (FileNotFoundError, ProcessLookupError):
            return
        if (load is not None and load.mode == 'drop-on-token-wait' and not released
                and load_trace and b'expanded-tail\n' in seen and 'right' not in workers):
            return
        # Let a serial baseline progress when it demonstrably waits on only one
        # child. The oracle and candidate still have to match the expected set.
        signature = (sorted(workers.items()), channel, number, seen, stdout, load_bytes, load_trace)
        if signature != previous:
            previous = signature
            return
        release_stdout = wait_stdout(proc, stdout) if wait_stdout is not None else stdout
        name = next(name for name in order if name in workers)
        temporary = work / f'{name}.release.tmp'
        temporary.write_bytes(b'yes\n')
        temporary.chmod(0o644)
        temporary.rename(work / f'{name}.release')
        releases.append({'name': name, 'parent': parent, 'workers': workers,
                         'wchan': channel, 'poll_syscall': number,
                         'seen_hex': seen.hex(), 'stdout_hex': release_stdout.hex()})
        if wait_stdout is not None:
            releases[-1]['stdout_raw_hex'] = stdout.hex()
        if load is not None:
            releases[-1].update(load_hex=load_bytes.hex(), load_trace_hex=load_trace.hex())
        released.add(name)

    return h.execute(case, runtime, binary, observe=observe), releases


def execute_stock_primary(case: h.Case, runtime: Path, binary: Path, held: HeldModel,
                          load_shim: Path) -> tuple[h.Observation, list[dict]]:
    h.reset_workspace(case, runtime, binary)
    work = runtime / 'work'
    script = work / 'stock-primary-cat.py'
    script.chmod(0o755)
    wrapper = runtime / 'bin' / 'cat'
    wrapper.unlink(missing_ok=True)
    wrapper.symlink_to(script)
    trace = runtime / 'load.trace'
    trace.unlink(missing_ok=True)
    environment = h.clean_environment(runtime, {
        **case.environment, 'LD_PRELOAD': str(load_shim), 'RMAKE_TEST_LOAD': 'normal',
        'RMAKE_LOAD_TRACE': str(trace), 'RMAKE_LOAD_AVERAGE': '100',
    })
    releases = []
    order = held.release_order if held.overlap else ('primary',)
    if not held.overlap and held.stock_second_worker is not None:
        order += (held.stock_second_worker,)
    before_first = debug.render(held.before_first_stdout, runtime)
    before_second = (debug.render(held.before_second_stdout, runtime)
                     if held.before_second_stdout is not None else None)
    previous = None

    def stock_worker(name: str, parent: int, children: list[int]) -> dict | None:
        for child in children:
            child_proc = Path('/proc', str(child))
            command = child_proc.joinpath('cmdline').read_bytes().split(b'\0')
            if name == 'primary':
                if command != [b'/bin/sh', b'-c', b'cat Makefile.sh >Makefile ', b'']:
                    continue
                owner, started = proc_identity(child)
                if owner != parent or started <= 0:
                    raise h.HarnessError('invalid stock primary shell identity')
                grandchildren = child_proc.joinpath('task', str(child), 'children').read_bytes().split()
                if len(grandchildren) != 1:
                    continue
                pid = int(grandchildren[0])
                command = Path('/proc', str(pid), 'cmdline').read_bytes().split(b'\0')
                if command != [b'/usr/bin/python3', os.fsencode(wrapper), b'Makefile.sh', b'']:
                    continue
                expected_parent = child
                identity = {'shell': child}
            else:
                if command != [b'/usr/bin/python3', b'./stock-primary-cat.py', f'--{name}'.encode(), b'']:
                    continue
                pid = child
                expected_parent = parent
                identity = {}
            if (work / f'{name}.started').read_bytes() != b'ready\n':
                return None
            owner, started = proc_identity(pid)
            if (owner != expected_parent or started <= 0 or os.getpgid(pid) != os.getpgid(parent)
                    or (work / f'{name}.done').exists() or (work / f'{name}.release').exists()):
                raise h.HarnessError(f'invalid stock primary {name} identity')
            return {**identity, 'pid': pid, 'started': started}
        return None

    def observe(parent: int, stdout: bytes) -> None:
        nonlocal previous
        phase = len(releases)
        if phase == len(order):
            return
        proc = Path('/proc', str(parent))
        try:
            channel = (proc / 'wchan').read_text().strip()
            if channel not in WAIT_CHANNELS and not poll_wait(proc, channel)[1]:
                return
            children = [int(pid) for pid in (proc / 'task' / str(parent) / 'children').read_bytes().split()]
            if any((work / f'{name}.done').read_bytes() != b'done\n' for name in order[:phase]):
                return
            name = order[phase]
            needs = order[phase:] if held.overlap else (name,)
            if (held.overlap or phase) and len(children) != len(needs):
                return
            workers = {worker: stock_worker(worker, parent, children) for worker in needs}
            if any(identity is None for identity in workers.values()):
                return
            expected = before_second if phase else before_first
            assert expected is not None
            if held.fifo_controller and not phase:
                path = runtime / 'tmp' / f'GMfifo{parent}'
                expected = expected.replace(b'Using jobserver controller 3,4\n',
                                            b'Using jobserver controller fifo:' + os.fsencode(path) + b'\n')
            if len(stdout) < len(expected) and expected.startswith(stdout):
                # Drain stdout already written before the child reached its wait.
                return
            signature = (workers, stdout)
            if held.overlap and signature != previous:
                previous = signature
                return
            load_trace = trace.read_bytes() if trace.exists() else b''
            release = work / f'{name}.release'
            temporary = release.with_suffix('.release.tmp')
            temporary.write_bytes(b'yes\n')
            temporary.chmod(0o644)
            temporary.rename(release)
            record = {'name': name, 'parent': parent, **workers[name], 'stdout_hex': stdout.hex(),
                      'load_trace_hex': load_trace.hex(),
                      'load_hex': (work / 'load.input').read_bytes().hex(), 'wchan': channel}
            if held.overlap:
                record['workers'] = workers
            releases.append(record)
        except (FileNotFoundError, ProcessLookupError):
            return

    try:
        out, err, status, limit, leftovers = h.capture(
            [str(runtime / 'bin' / 'make'), *case.args], work, environment, case.timeout,
            observe=observe)
    finally:
        wrapper.unlink(missing_ok=True)
    filesystem = h.snapshot({name: runtime / name for name in ('work', 'home', 'tmp')})
    return h.Observation(out, err, status, limit, filesystem, leftovers), releases


def bind_fifo_controller(observation: h.Observation, releases: list[dict], runtime: Path):
    if not releases:
        return observation, releases, ['missing live FIFO controller identity']
    prefix = b'Using jobserver controller '
    path = runtime / 'tmp' / f"GMfifo{releases[0]['parent']}"
    controller = prefix + b'fifo:' + os.fsencode(path) + b'\n'
    errors = []

    def bind(stdout: bytes, phase: str) -> bytes:
        lines = [line for line in stdout.splitlines(keepends=True) if line.startswith(prefix)]
        if not lines or any(line != controller for line in lines):
            errors.append(f'{phase} FIFO controller identity')
            return stdout
        return stdout.replace(controller, prefix + b'3,4\n')

    stdout = bind(observation.stdout, 'final')
    prefixes = [dict(release, stdout_hex=bind(bytes.fromhex(release['stdout_hex']),
                                             release['name']).hex()) for release in releases]
    return replace(observation, stdout=stdout), prefixes, errors


def release_errors(held: HeldModel, releases: list[dict], runtime: Path) -> list[str]:
    if held.stock_primary:
        second_worker = held.stock_second_worker
        expected = ['primary', second_worker] if second_worker is not None else ['primary']
        if held.overlap:
            expected = list(held.release_order)
        if [release['name'] for release in releases] != expected:
            return ['live stock primary release']
        if held.overlap and any(set(release['workers']) != set(expected[i:])
                                for i, release in enumerate(releases)):
            return ['live overlapping stock primary workers']
        release = releases[0]
        errors = []
        if release['stdout_hex'] != debug.render(held.before_first_stdout, runtime).hex():
            errors.append('stock primary release stdout')
        if (release['load_hex'] != held.load.at_release.hex()
                or release['load_trace_hex'] != held.load.trace.hex()):
            errors.append('stock primary release load observation')
        if len(expected) == 2:
            second = releases[1]
            assert held.before_second_stdout is not None and held.load.second_trace is not None
            if second['stdout_hex'] != debug.render(held.before_second_stdout, runtime).hex():
                errors.append(f"stock primary {second['name']} release stdout")
            if (second['load_hex'] != held.load.at_release.hex()
                    or second['load_trace_hex'] != held.load.second_trace.hex()):
                errors.append(f"stock primary {second['name']} release load observation")
        return errors
    order = list(held.release_order[:1] if held.before_second is None else held.release_order)
    wanted = ['primary', *order] if held.before_primary is not None else order
    if [release['name'] for release in releases] != wanted:
        return ['held release sequence']
    errors = []
    if held.before_primary is not None:
        primary, *releases = releases
        first = releases[0]
        if set(primary['workers']) != {'primary', *WORKERS}:
            errors.append('active workers at primary release')
        if primary['parent'] != first['parent'] or any(
            primary['workers'].get(name) != first['workers'].get(name) for name in WORKERS
        ):
            errors.append('worker identities after primary release')
        if primary['seen_hex'] != held.before_primary.hex():
            errors.append('file effects at primary release')
        if primary['stdout_hex'] != debug.render(held.before_primary_stdout, runtime).hex():
            errors.append('stdout at primary release')
    if held.load is not None and any(
        release.get('load_hex') != held.load.at_release.hex()
        or release.get('load_trace_hex') != (
            held.load.second_trace if index == 1 and held.load.second_trace is not None
            else held.load.trace
        ).hex()
        for index, release in enumerate(releases)
    ):
        errors.append('load observation at release')
    first = releases[0]
    expected_first = list(WORKERS) if held.overlap else order[:1]
    if sorted(first['workers']) != expected_first:
        errors.append('active workers at first release')
    if first['seen_hex'] != held.before_first.hex():
        errors.append('file effects at first release')
    if first['stdout_hex'] != debug.render(held.before_first_stdout, runtime).hex():
        errors.append('stdout at first release')
    if held.named_parent_wait:
        witness = first.get('named_wait_witness')
        expected_seen = held.before_first + b'left\n'
        if (witness is None or witness['parent'] != first['parent']
                or set(witness['workers']) != {'named'}
                or witness['seen_hex'] != expected_seen.hex()
                or witness['stdout_hex'] != first['stdout_hex']):
            errors.append('named parent wait before restart')
    if held.before_second is None:
        return errors
    second = releases[1]
    survivor = order[1]
    if list(second['workers']) != [survivor]:
        errors.append('active workers at second release')
    if first['parent'] != second['parent']:
        errors.append('parent identity at release')
    if (held.overlap and survivor in first['workers']
            and first['workers'][survivor] != second['workers'].get(survivor)):
        errors.append('surviving worker identity across releases')
    if second['seen_hex'] != held.before_second.hex():
        errors.append('file effects at second release')
    stdout_before_second = held.before_second_stdout
    if stdout_before_second is None:
        stdout_before_second = order[0].encode() + b'\n' if held.model.expected['stdout_template_hex'] else b''
    if second['stdout_hex'] != debug.render(stdout_before_second, runtime).hex():
        errors.append('stdout at second release')
    return errors


def named_query_worker_errors(releases: list[dict]) -> list[str]:
    identities = []
    for release in releases:
        identity = release['workers'][release['name']]
        if (not isinstance(identity, (tuple, list)) or len(identity) != 2
                or any(type(value) is not int or value <= 0 for value in identity)
                or type(release['parent']) is not int or release['parent'] <= 0
                or identity[0] == release['parent']):
            return ['held query worker identity']
        channel = release.get('wchan')
        syscall = release.get('poll_syscall')
        if not isinstance(channel, str) or not (
            channel in WAIT_CHANNELS or syscall in (7, 271)
            or (syscall == 270 and channel.split('.', 1)[0] == 'poll_schedule_timeout')
        ):
            return ['held query parent wait']
        identities.append(tuple(identity))
    if len(identities) == 2 and (identities[0] == identities[1] or identities[1][1] < identities[0][1]):
        return ['held query worker order']
    return []


def assess_held_model(held: HeldModel, case: h.Case, runtime: Path, filesystem: dict,
                      observations: list[h.Observation],
                      releases: tuple[list[dict], ...]) -> tuple[dict, list[list[str]]]:
    model = held.model
    record = debug.assess(model, case, runtime, filesystem, observations)
    if model.id != BUILTIN_NAMED_QUERY:
        return record, [release_errors(held, release, runtime) for release in releases]

    # The queued right recipe either sees -q before it starts or after its
    # first command writes right.gen. In the latter case GNU removes right.gen
    # when -q suppresses the remaining command. Both schedules keep load high.
    right_ran = [[release['name'] for release in sequence] == list(WORKERS) for sequence in releases]
    alternative = held
    if any(right_ran):
        before_second = held.before_first + b'left\n'
        if held.before_second is not None or model.seen != before_second + b'ordinary---\n':
            raise h.HarnessError('invalid optional named query fixture baseline')
        alternate_model = replace(
            model, seen=before_second + b'right\nordinary---\n',
            updates={**model.updates, **{f'right.{suffix}': value for suffix, value in WORKER_MARKERS}},
            expected={**model.expected, 'stderr_template_hex': b"make: *** Deleting file 'right.gen'\n".hex()},
        )
        alternative = replace(held, model=alternate_model, before_second=before_second, before_second_stdout=b'')
        _, alternate_filesystem = debug.prepare(
            alternate_model, case.path.with_name(case.path.name + '-right-ran'), runtime)
        alternate = debug.assess(alternate_model, case, runtime, alternate_filesystem, observations)
        for index, ran in enumerate(right_ran):
            if ran:
                for field in ('expected_errors', 'filesystem_errors'):
                    record[field][index] = alternate[field][index]

    errors = []
    for ran, sequence in zip(right_ran, releases, strict=True):
        release_check = release_errors(alternative if ran else held, sequence, runtime)
        errors.append(release_check or named_query_worker_errors(sequence))
    comparisons = [
        {'observations': [first + 1, second + 1], 'same_schedule': right_ran[first] == right_ran[second],
         'differences': h.differences(observations[first], observations[second])}
        for first, second in combinations(range(len(observations)), 2)
    ]
    record.update(
        schedules=['right-command-then-query' if ran else 'right-suppressed' for ran in right_ran],
        schedule_comparisons=comparisons,
        passed=not any(record['expected_errors']) and not any(record['filesystem_errors']) and not any(errors)
        and not any(pair['differences'] for pair in comparisons if pair['same_schedule']),
    )
    return record, errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--oracle', type=Path, default=reference_oracle.PREFIX / 'bin' / 'make')
    parser.add_argument('--oracle-profile', type=Path, default=reference_oracle.PROFILE)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--self-test', action='store_true')
    mode.add_argument('--candidate', type=Path)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--duplicate-reads', action='store_true')
    selection.add_argument('--remake-debug', action='store_true',
                           help='select only the remake-phase debug profiles')
    parser.add_argument('--case', action='append', default=[])
    load_options = parser.add_mutually_exclusive_group()
    load_options.add_argument('--include-load', action='store_true',
                              help='add load profiles and compile their tracked preload shim')
    load_options.add_argument('--load-shim', type=Path,
                              help='add load profiles using an existing preload shim')
    reports = parser.add_mutually_exclusive_group()
    reports.add_argument('--report', type=Path)
    reports.add_argument('--report-dir', type=Path)
    args = parser.parse_args()
    try:
        profile = reference_oracle.verify(args.oracle, args.oracle_profile)
        load_shim = args.load_shim.resolve(strict=True) if args.load_shim is not None else None
        if load_shim is not None and not load_shim.is_file():
            raise h.HarnessError('load shim must be a file')
        available = models(duplicate_reads=args.duplicate_reads,
                           include_load=args.include_load or load_shim is not None)
        if not args.duplicate_reads:
            debug_profiles = remake_debug_models(available)
            available = debug_profiles if args.remake_debug else available + debug_profiles
        unknown = set(args.case) - {held.model.id for held in available}
        if unknown:
            raise h.HarnessError('unknown remake cases: ' + ', '.join(sorted(unknown)))
        selected = [held for held in available if not args.case or held.model.id in args.case]
        executables = [args.oracle, args.oracle]
        if args.candidate is not None:
            executables.append(args.candidate)
        records = []
        load_build = None
        with tempfile.TemporaryDirectory(prefix='rmake-remake-parallel-') as scratch:
            root = Path(scratch)
            runtime = root / 'runtime'
            runtime.mkdir(mode=0o755)
            if load_shim is None and any(held.load is not None for held in selected):
                load_shim, load_build = compile_fixture(LOAD_SHIM_SOURCE, root)
            for held in selected:
                model = held.model
                case, filesystem = debug.prepare(model, root / model.id, runtime)
                samples = [set() for _ in executables]
                if held.stock_primary:
                    assert load_shim is not None
                    filesystem['work/stock-primary-cat.py']['mode'] = 0o755
                    if held.stock_primary_mode is not None:
                        filesystem['work/Makefile']['mode'] = held.stock_primary_mode
                    elif '-q' in case.args:
                        filesystem.pop('work/Makefile')
                    observations, releases = zip(*(
                        execute_stock_primary(case, runtime, binary, held, load_shim)
                        for binary in executables
                    ))
                else:
                    observations, releases = zip(*(
                        execute(case, runtime, binary, waits, load=held.load, load_shim=load_shim,
                                release_order=held.release_order, hold_primary=held.before_primary is not None,
                                second_stdout_barrier=held.second_stdout_barrier,
                                tail_stdout_barrier=held.tail_stdout_barrier, named_recipe=held.named_recipe,
                                named_parent_wait=held.named_parent_wait)
                        for binary, waits in zip(executables, samples, strict=True)
                    ))
                raw_observations, raw_releases = observations, releases
                fifo_errors = [[] for _ in executables]
                if held.fifo_controller:
                    observations, releases, fifo_errors = zip(*(
                        bind_fifo_controller(observed, release, runtime)
                        for observed, release in zip(observations, releases, strict=True)
                    ))
                record, errors = assess_held_model(held, case, runtime, filesystem, list(observations), releases)
                errors = [error + identity_errors for error, identity_errors in zip(errors, fifo_errors, strict=True)]
                if held.fifo_controller:
                    record.update(raw_stdout_hex=[observed.stdout.hex() for observed in raw_observations],
                                  raw_releases=raw_releases)
                wait_samples = [sorted(waits, key=lambda pair: (pair[0], pair[1] or -1))
                                for waits in samples]
                record.update(id=model.id, releases=releases, release_errors=errors,
                              wait_samples=wait_samples,
                              passed=record['passed'] and not any(errors))
                records.append(record)
                if record['passed']:
                    print('PASS', model.id, flush=True)
                else:
                    print('FAIL', model.id,
                          {key: record[key] for key in (
                              'expected_errors', 'filesystem_errors', 'oracle_repeat_differences',
                              'candidate_differences', 'release_errors', 'wait_samples')}, flush=True)
        total = len(records)
        passed = sum(record['passed'] for record in records)
        report = {'oracle_profile': profile['profile_id'],
                  'executables': [h.executable_identity(binary) for binary in executables],
                  'totals': {'cases': total, 'pass': passed, 'fail': total - passed},
                  'cases': records}
        if load_build is not None:
            report['load_shim_build'] = load_build
        report_path = args.report
        if args.report_dir is not None:
            args.report_dir.mkdir(parents=True, exist_ok=True)
            report_path = Path(tempfile.mkdtemp(prefix='run-', dir=args.report_dir)) / 'report.json'
        if report_path is not None:
            with report_path.open('x', encoding='utf-8') as output:
                json.dump(report, output, indent=2)
                output.write('\n')
            print(f'Report: {report_path}')
        print(f'Parallel makefile remakes: {passed}/{total} passed')
        return int(passed != total)
    except (h.HarnessError, reference_oracle.OracleError, OSError) as error:
        print(f'remake-parallel: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
