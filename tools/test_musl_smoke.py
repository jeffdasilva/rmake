# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from dataclasses import replace
import hashlib
import io
from itertools import product
import json
import os
from pathlib import Path
import signal
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import call, patch

import database_expected
import musl_smoke as smoke


class MuslDownloadTests(unittest.TestCase):
    url = 'https://example.invalid/source/revision'
    filename = 'libucontext-revision.tar.gz'

    def test_terminal_http_error_names_the_pinned_input(self):
        failure = urllib.error.HTTPError(self.url, 500, 'Internal Server Error', {}, None)
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch.object(smoke.urllib.request, 'build_opener') as build_opener,
            patch.object(smoke.oracle.time, 'sleep') as sleep,
        ):
            destination = Path(temporary) / self.filename
            opener = build_opener.return_value
            opener.open.side_effect = failure
            with self.assertRaises(smoke.oracle.OracleError) as raised:
                smoke.fetch(destination, self.url, '0' * 64, 8)
            self.assertFalse(destination.exists())
        self.assertEqual(str(raised.exception),
                         f'pinned download failed for {self.filename} ({self.url}): {failure}')
        self.assertIs(raised.exception.__cause__, failure)
        self.assertEqual(opener.open.call_args_list, [call(self.url, timeout=30)] * 3)
        self.assertEqual(sleep.call_args_list, [call(1), call(2)])

    def test_first_retry_can_publish_a_verified_download(self):
        body = b'archive'
        digest = hashlib.sha256(body).hexdigest()
        failure = urllib.error.HTTPError(self.url, 500, 'Internal Server Error', {}, None)
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch.object(smoke.urllib.request, 'build_opener') as build_opener,
            patch.object(smoke.oracle.time, 'sleep') as sleep,
        ):
            destination = Path(temporary) / self.filename
            opener = build_opener.return_value
            response = opener.open.return_value
            response.__enter__.return_value.read.return_value = body
            opener.open.side_effect = (failure, response)
            smoke.fetch(destination, self.url, digest, len(body))
            self.assertEqual(destination.read_bytes(), body)
        self.assertEqual(opener.open.call_args_list, [call(self.url, timeout=30)] * 2)
        sleep.assert_called_once_with(1)
        response.__enter__.return_value.read.assert_called_once_with(len(body) + 1)

    def test_digest_and_size_failures_stay_terminal(self):
        body = b'archive'
        for limit, digest in ((len(body), '0' * 64), (len(body) - 1, hashlib.sha256(body).hexdigest())):
            with (
                self.subTest(limit=limit),
                tempfile.TemporaryDirectory() as temporary,
                patch.object(smoke.urllib.request, 'build_opener') as build_opener,
                patch.object(smoke.oracle.time, 'sleep') as sleep,
            ):
                destination = Path(temporary) / self.filename
                opener = build_opener.return_value
                response = opener.open.return_value.__enter__.return_value
                response.read.return_value = body
                with self.assertRaisesRegex(smoke.oracle.OracleError, 'pinned download size/digest mismatch'):
                    smoke.fetch(destination, self.url, digest, limit)
                self.assertFalse(destination.exists())
                opener.open.assert_called_once_with(self.url, timeout=30)
                response.read.assert_called_once_with(limit + 1)
                sleep.assert_not_called()


class MuslOrdinaryCasesTests(unittest.TestCase):
    def test_ordinary_matrix_selects_exact_raw_roster(self):
        self.assertEqual(smoke.LANGUAGE_RESTART_CASES, (
            'implicit-secondary-include-restart',
            'cli-assignment-restart-effect',
        ))
        self.assertEqual(smoke.RUNTIME_FLAG_CASES, (
            'runtime-flags-sync-mutex-blank-backslash-operand-quoting',
            'runtime-flags-sync-mutex-nonblank-operand-quoting',
            'runtime-flags-empty-ignore-publication',
        ))
        self.assertEqual(smoke.LATE_PHONY_INCLUDE_CASES, (
            'include-late-phony-current-file',
            'include-late-phony-lost-file',
            'include-late-phony-stale-prerequisite',
        ))
        self.assertEqual(smoke.PRELOAD_HOME_CASES, (
            'preload-source-home-eval',
            'preload-source-home-eval-include',
            'preload-source-home-eval-include-restart',
        ))
        self.assertEqual(smoke.TRACE_DIAGNOSTIC_CASES, (
            'trace-raw-normal',
            'trace-raw-sync',
            'trace-existing-newer-duplicates-normal',
        ))
        self.assertEqual(smoke.MUSL_ORDINARY_CASES, (
            'wildcard-mixed-posix-class', 'wildcard-escaped-leading-dot',
            'wildcard-unclosed-compound-class',
            'archive-member-byte-width', 'archive-mixed-posix-class',
            'musl-nls-undefined-variable-c', 'musl-nls-undefined-variable-french',
        ))
        self.assertEqual(smoke.DEFAULT_LINK_CASES, (
            'startup-default-dangling-priority', 'startup-default-linked-priority',
        ))
        self.assertEqual(smoke.EVALUATION_SCOPE_CASES, (
            'secondary-conditional-implicit',
            'secondary-conditional-parallel-static-pattern',
            'secondary-conditional-physical-include',
            'command-replay-authored-parallel-recipe-global-lexical',
            'command-replay-authored-recipe-simple-reference-data',
            'command-replay-authored-recipe-target-literal-flags-shadow',
            'command-replay-authored-recipe-target-override-alias',
        ))
        self.assertEqual(len(smoke.ORDINARY_CASES), 51)
        self.assertEqual(len(set(smoke.ORDINARY_CASES)), 51)
        self.assertEqual(smoke.ORDINARY_CASES[-23:], (
            *smoke.LANGUAGE_RESTART_CASES, *smoke.RUNTIME_FLAG_CASES,
            *smoke.LATE_PHONY_INCLUDE_CASES, *smoke.PRELOAD_HOME_CASES, *smoke.TRACE_DIAGNOSTIC_CASES,
            *smoke.DEFAULT_LINK_CASES, *smoke.EVALUATION_SCOPE_CASES,
        ))
        self.assertEqual(smoke.RAW_ORDINARY_CASES, (
            *smoke.LIVE_EXPORT_CASES, *smoke.MUSL_ORDINARY_CASES,
            *smoke.LANGUAGE_RESTART_CASES, *smoke.RUNTIME_FLAG_CASES,
            *smoke.LATE_PHONY_INCLUDE_CASES, *smoke.PRELOAD_HOME_CASES, *smoke.TRACE_DIAGNOSTIC_CASES,
            *smoke.DEFAULT_LINK_CASES, *smoke.EVALUATION_SCOPE_CASES,
        ))

    def test_only_selected_cases_retain_ordered_raw_observations(self):
        scoped, held = smoke.LIVE_EXPORT_CASES
        case_names = (
            scoped, 'wildcard-class', held, *smoke.MUSL_ORDINARY_CASES,
            *smoke.LANGUAGE_RESTART_CASES, *smoke.RUNTIME_FLAG_CASES,
            *smoke.LATE_PHONY_INCLUDE_CASES, *smoke.PRELOAD_HOME_CASES, *smoke.TRACE_DIAGNOSTIC_CASES,
            *smoke.DEFAULT_LINK_CASES, *smoke.EVALUATION_SCOPE_CASES,
        )
        first = smoke.conformance.Observation(
            b'first\x00\xff', b'', 0, None,
            {'work/journal': {'type': 'file', 'mode': 0o644, 'content': 'Qwo='}})
        second = replace(first, stdout=b'second\x80')
        trial = replace(first, stderr=b'candidate\xff', returncode=2, limit='timeout',
                        leftover_processes=True, filesystem={})
        observations = dict.fromkeys(case_names, (first, second, trial))
        observations['startup-default-dangling-priority'] = (
            replace(first, returncode=2), replace(second, returncode=2), replace(trial, returncode=0),
        )
        ordered = [sample for name in case_names for sample in observations[name]]
        native_report = {'passed': True}
        fenv_report = {'passed': True, 'records': [{}]}
        mask_report = {'passed': True, 'records': [{}]}
        spool_report = {'passed': True, 'records': [{}]}
        pipe_pressure_report = {'passed': True, 'records': [{}]}
        fifo_pressure_report = {'passed': True, 'records': [{}]}
        overlap_report = {'passed': True, 'results': [{}]}
        discovery_models = list(smoke.debug_traversal.default_makefile_models())
        discovery_rows = [{'id': model.id, 'pass': True, 'observations': []} for model in discovery_models]
        framing = {'passed': True, 'records': [{}]}
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(smoke, 'ORDINARY_CASES', case_names),
            patch.object(smoke.conformance, 'execute', side_effect=ordered) as execute,
            patch.object(smoke, 'startup_usage_cases', return_value={'passed': True, 'results': [{'pass': True}]}),
            patch.object(smoke.debug_traversal, 'run_models', return_value=discovery_rows) as discover,
            patch.object(smoke.directory_reporting, 'run_campaign', return_value=framing) as directory,
            patch.object(smoke, 'utf8_wildcard_case', return_value={'passed': True}),
            patch.object(smoke, 'parser_diagnostic_cases', return_value={'passed': True}),
            patch.object(smoke.native_modules, 'run_campaign', return_value=native_report) as native,
            patch.object(smoke.native_fenv, 'run_campaign', return_value=fenv_report) as fenv,
            patch.object(smoke.signal_mask, 'run_campaign', return_value=mask_report) as mask,
            patch.object(smoke.resource_fd_spool, 'run_campaign', return_value=spool_report) as spool,
            patch.object(smoke.resource_fd_pipe, 'run_campaign', return_value=pipe_pressure_report) as pressure,
            patch.object(smoke.resource_fd_fifo, 'run_campaign', return_value=fifo_pressure_report) as fifo,
            patch.object(smoke.resource_fd_parallel, 'run_campaign', return_value=overlap_report) as overlap,
            patch.object(smoke.process_restarts, 'run', return_value={'passed': True}),
            patch.object(smoke.restart_pipe, 'run', return_value={'passed': True}),
            redirect_stdout(io.StringIO()),
        ):
            root = Path(folder)
            reference, candidate = root / 'make', root / 'rmake'
            report = smoke.cases(root, reference, candidate, root / 'cc')
        discover.assert_called_once()
        models, *arguments = discover.call_args.args
        self.assertEqual(list(models), discovery_models)
        self.assertEqual([model.status for model in discovery_models], [0, 0, 2, 0])
        self.assertEqual(arguments, [reference, candidate, root / 'default-makefile-discovery', None])
        self.assertEqual(discover.call_args.kwargs, {'stop_on_unexpected_gnu': True})
        self.assertEqual(report['default_makefile_discovery'], {'passed': True, 'results': discovery_rows})
        directory.assert_called_once()
        directory_models, *arguments = directory.call_args.args
        self.assertEqual([(model.id, model.output) for model in directory_models], [
            ('directory-explicit-w', 'separate'), ('directory-automatic-C', 'separate'),
            ('directory-sync-target-stderr-only', 'merged'),
        ])
        self.assertTrue(all(model.expected['exit_code'] == 0 and not model.modules for model in directory_models))
        self.assertEqual(arguments, [reference, candidate, None, root / 'directory-framing'])
        self.assertEqual(directory.call_args.kwargs, {'stop_on_unexpected_gnu': True})
        self.assertIs(report['directory_framing'], framing)
        native.assert_called_once_with(smoke.native_smoke_models(), reference, candidate, str(root / 'cc'),
                                       root / 'native', guarded_gnu_model_ids=(
                                           'native-raw-byte-result', 'native-fatal-scope-success',
                                           'native-fatal-scope-recipe-foreach',
                                           'native-remade-include-reruns-setup',
                                           'native-remade-module-reloads-callbacks',
                                           'native-registration-internal-dot-read',
                                           'native-registration-body-highbyte-read',
                                           'native-source-include-null-19',
                                           'native-source-include-empty-19',
                                           'native-allocation-free', 'native-null-return',
                                           'native-nul-result', 'native-expand-reentrant-native',
                                           'native-target-read-direct-active',
                                           'native-target-read-direct-retained',
                                           'native-target-read-environment-retained',
                                           'native-target-read-environment-builtin-control',
                                           'native-recipe-shell-eval-include',
                                           'native-recipe-shellflags-expand',
                                           'native-recipe-shellflags-lexical-shadow',
                                           'native-finalizer-shell-query-current',
                                           'native-finalizer-shell-query-unload',
                                           'native-finalizer-shell-query-restart',
                                       ))
        self.assertIs(report['native'], native_report)
        fenv.assert_called_once()
        fenv_models, *fenv_arguments = fenv.call_args.args
        self.assertEqual([model.id for model in fenv_models], [
            'native-fenv-query-default', 'native-fenv-constructor-setup', 'native-fenv-saved-eval',
            'native-fenv-nested-exceptions', 'native-fenv-finalizer',
        ])
        self.assertEqual(fenv_arguments, [reference, candidate, str(root / 'cc'), root / 'native-fenv'])
        self.assertIs(report['native_fenv'], fenv_report)
        mask.assert_called_once()
        mask_models, mask_binaries, mask_compiler = mask.call_args.args
        self.assertEqual([model['id'] for model in mask_models], [
            'eager-to-read-signal-mask', 'native-live-block-and-child-reset',
            'self-exec-live-signal-mask', 'clear-launch-native-mask-control',
        ])
        self.assertEqual(mask_binaries, [reference, reference, candidate])
        self.assertEqual(mask_compiler, str(root / 'cc'))
        self.assertIs(report['native_signal_mask'], mask_report)
        spool.assert_called_once()
        spool_models, spool_binaries, spool_compiler = spool.call_args.args
        self.assertEqual([(model['id'], model['nofile'], model['status']) for model in spool_models], [
            ('musl-spool-fd8-separate-identity', 8, 0),
            ('musl-spool-fd7-shared-identity', 7, 0),
            ('musl-spool-fd7-separate-launch-exhausted', 7, 2),
            ('musl-spool-fd6-shared-launch-exhausted', 6, 2),
        ])
        self.assertEqual(spool_binaries, [reference, reference, candidate])
        self.assertEqual(spool_compiler, str(root / 'cc'))
        self.assertEqual(spool.call_args.kwargs, {'stop_on_unexpected_gnu': True})
        self.assertIs(report['resource_fd_spool'], spool_report)
        pressure.assert_called_once()
        pressure_models, pressure_binaries, pressure_compiler = pressure.call_args.args
        self.assertEqual([model['id'] for model in pressure_models], [
            'created-pipe-7', 'recursive-pipe-7', 'recursive-pipe-8', 'borrowed-wire-fd8-self-exec',
        ])
        self.assertEqual(pressure_binaries, [reference, reference, candidate])
        self.assertEqual(pressure_compiler, str(root / 'cc'))
        self.assertEqual(pressure.call_args.kwargs, {'stop_on_unexpected_gnu': True})
        self.assertIs(report['resource_fd_pipe'], pipe_pressure_report)
        fifo.assert_called_once()
        fifo_models, fifo_binaries, fifo_compiler = fifo.call_args.args
        self.assertEqual([(model['id'], model['limit'], model['status']) for model in fifo_models], [
            ('musl-owned-fifo-command-6-launch-exhausted', 6, 2),
            ('owned-fifo-command-7', 7, 0),
            ('musl-owned-fifo-recursive-wire-7', 7, 0),
            ('musl-borrowed-fifo-6-launch-exhausted', 6, 2),
            ('musl-borrowed-fifo-live-capacity-8', 8, 0),
            ('musl-owned-fifo-inherited-user-descriptor-8', 8, 0),
        ])
        self.assertEqual(fifo_binaries, [reference, reference, candidate])
        self.assertEqual(fifo_compiler, str(root / 'cc'))
        self.assertEqual(fifo.call_args.kwargs, {
            'additional_sources': (smoke.resource_fd_fifo.MUSL_OVERRIDES,), 'stop_on_unexpected_gnu': True,
        })
        self.assertIs(report['resource_fd_fifo'], fifo_pressure_report)
        overlap.assert_called_once()
        overlap_models, overlap_binaries, overlap_compiler = overlap.call_args.args
        self.assertEqual([model['id'] for model in overlap_models], [
            'pipe-8-workers-6', 'pipe-8-workers-8', 'pipe-8-workers-10', 'fifo-8-workers-10',
            'pipe-64-workers-10', 'fifo-64-workers-10',
        ])
        self.assertEqual(overlap_binaries, [reference, reference, candidate])
        self.assertEqual(overlap_compiler, str(root / 'cc'))
        self.assertEqual(overlap.call_args.kwargs, {'stop_on_unexpected_gnu': True})
        self.assertIs(report['resource_fd_parallel'], overlap_report)
        self.assertEqual([(call.args[0].id, call.args[2]) for call in execute.call_args_list],
                         [(name, binary) for name in case_names for binary in (reference, reference, candidate)])
        archive = [call.args[0] for call in execute.call_args_list if call.args[0].id == 'archive-member-byte-width']
        self.assertEqual([case.environment for case in archive], [{'LC_ALL': 'C.UTF-8'}] * 3)
        rows = {row['id']: row for row in json.loads(json.dumps(report))['ordinary']}
        self.assertEqual(set(rows.pop('wildcard-class')), {'id', 'mismatches'})
        self.assertEqual(set(rows), set(smoke.RAW_ORDINARY_CASES))
        for name, locale in (('musl-nls-undefined-variable-c', 'C'),
                             ('musl-nls-undefined-variable-french', 'fr_FR.UTF-8')):
            expected_environment = {'GNUMAKEFLAGS': '', 'LC_ALL': locale}
            cases = [call.args[0] for call in execute.call_args_list if call.args[0].id == name]
            self.assertEqual([case.environment for case in cases], [expected_environment] * 3)
            self.assertEqual(rows[name]['environment'], expected_environment)
        for row in rows.values():
            with self.subTest(name=row['id']):
                self.assertIn('returncode', row['mismatches'])
                self.assertIn('filesystem', row['mismatches'])
                records = row['observations']
                self.assertEqual(tuple(records), ('gnu-1', 'gnu-2', 'candidate'))
                for record, observed in zip(records.values(), observations[row['id']]):
                    self.assertEqual(record, {'stdout_hex': observed.stdout.hex(), 'stderr_hex': observed.stderr.hex(),
                                              'returncode': observed.returncode, 'limit': observed.limit,
                                              'leftover_processes': observed.leftover_processes,
                                              'filesystem': observed.filesystem})

    def test_trace_cases_keep_exact_c_locale_models(self):
        for name in smoke.TRACE_DIAGNOSTIC_CASES:
            case = smoke.conformance.load_case(smoke.oracle.ROOT / 'tests/cases' / name)
            environment = smoke.conformance.clean_environment(Path('/workspace'), case.environment)
            self.assertEqual(environment['LC_ALL'], 'C')
            self.assertIn('--trace', case.args)
            self.assertEqual(case.expected['exit_code'], 0)
            self.assertEqual(case.expected['stderr_hex'], '')
            reason = bytes.fromhex(case.expected['stdout_hex']).splitlines()[0]
            makefile = (case.path / 'Makefile').read_bytes()
            if name == 'trace-existing-newer-duplicates-normal':
                self.assertIn(b'out: newer newer older;', makefile)
                self.assertEqual(reason, b"Makefile:4: update target 'out' due to: newer")
            else:
                self.assertEqual('-Otarget' in case.args, name == 'trace-raw-sync')
                self.assertIn(b'raw\xff:;', makefile)
                self.assertEqual(reason, b"Makefile:4: update target 'raw\xff' due to: target does not exist")

    def test_abnormal_reference_retains_executed_runs_and_stops_the_ordinary_suite(self):
        first = smoke.conformance.Observation(b'first\n', b'', 0, None, {})
        files = {'work/journal': {'type': 'file', 'mode': 0o644, 'content': 'Qwo='}}
        for name, number in product((*smoke.RAW_ORDINARY_CASES, 'wildcard-class'), (1, 2)):
            expected_status = 2 if name == 'startup-default-dangling-priority' else 0
            wrong_status = 0 if expected_status == 2 else 2
            for status, limit, leftovers in (
                (-signal.SIGSEGV, None, False),
                (wrong_status, None, False),
                (expected_status, 'timeout', False),
                (expected_status, None, True),
            ):
                failure = smoke.conformance.Observation(
                    b'partial stdout\x00\xff', b'partial stderr\x80', status, limit, files, leftovers)
                runs = (replace(first, returncode=expected_status), failure) if number == 2 else (failure,)
                with (
                    self.subTest(name=name, number=number, status=status, limit=limit, leftovers=leftovers),
                    tempfile.TemporaryDirectory() as folder,
                    patch.object(smoke, 'ORDINARY_CASES', (name, 'wildcard-negated-class')),
                    patch.object(smoke.conformance, 'execute', side_effect=runs) as execute,
                    patch.object(smoke, 'utf8_wildcard_case') as wildcard,
                    redirect_stdout(io.StringIO()),
                ):
                    root = Path(folder)
                    reference = root / 'make'
                    report = smoke.cases(root, reference, root / 'rmake', root / 'cc')
                    self.assertEqual([(call.args[0].id, *call.args[1:]) for call in execute.call_args_list],
                                     [(name, root / 'ordinary', reference)] * number)
                    wildcard.assert_not_called()
                    self.assertFalse(report['passed'])
                    self.assertEqual(report['unexpected_gnu'], {'case': name, 'run': number})
                    [row] = report['ordinary']
                    self.assertEqual(row['unexpected_gnu'], {'run': number})
                    self.assertIn(f'abnormal GNU run {number}', row['mismatches'][0])
                    records = row['observations']
                    self.assertEqual(tuple(records), tuple(f'gnu-{i}' for i in range(1, number + 1)))
                    if number == 2:
                        self.assertEqual(records['gnu-1']['stdout_hex'], b'first\n'.hex())
                    self.assertEqual(records[f'gnu-{number}'], {
                        'stdout_hex': failure.stdout.hex(),
                        'stderr_hex': failure.stderr.hex(),
                        'returncode': status,
                        'limit': limit,
                        'leftover_processes': leftovers,
                        'filesystem': files,
                    })

    def test_an_expected_nonzero_exit_still_runs_both_references_and_candidate(self):
        case = smoke.conformance.load_case(smoke.oracle.ROOT / 'tests/cases/wildcard-class')
        case = replace(case, expected={'exit_code': 2})
        intended = smoke.conformance.Observation(b'', b'expected error', 2, None, {})
        with patch.object(smoke.conformance, 'execute', return_value=intended) as execute:
            row = smoke.integration.compare_ordinary_case(
                case, Path('workspace'), Path('make'), Path('rmake'), retain_observations=True)

        self.assertEqual([call.args[2] for call in execute.call_args_list],
                         list(map(Path, ('make', 'make', 'rmake'))))
        self.assertEqual(row['mismatches'], [])
        self.assertNotIn('unexpected_gnu', row)


class MuslStartupUsageTests(unittest.TestCase):
    def test_c_locale_usage_preserves_complete_records_for_the_verified_pair(self):
        names = (
            'unknown-raw-long', 'empty-directory-then-assignment', 'literal-option-looking-goal',
            'missing-short', 'missing-abbreviated-long', 'missing-abbreviated-long-after-assignment',
            'unknown-short', 'invalid-then-assignment',
            'failed-gnu-source-stops-following-sources', 'unknown-short-posixly-correct',
            'ambiguous-long', 'ambiguous-long-attached-value',
        )
        usage = smoke.startup_usage
        selected = {(model.args, model.gnumakeflags, model.posixly_correct): model
                    for model in smoke.startup_usage_models()}
        calls = []

        def capture(argv, cwd, env, _timeout):
            model = selected[tuple(argv[3:]), env['GNUMAKEFLAGS'], env.get('POSIXLY_CORRECT')]
            self.assertEqual(argv[1:3], ['-rR', '--no-print-directory'])
            self.assertEqual((env['LC_ALL'], env['LANG']), ('C', 'C'))
            invocation = Path(argv[0])
            calls.append((model.id, invocation.readlink()))
            if model.seen:
                (cwd / 'seen').write_bytes(model.seen)
            stdout = b'opened\ngoal|' + model.goal + b'\n' if model.goal else b''
            stderr = model.errors.replace(b'{argv}', os.fsencode(invocation))
            if model.usage:
                stderr += (usage.USAGE + b'full help\n\nThis program built for ' + smoke.MAKE_HOST.encode()
                           + b'\nReport bugs to <bug-make@gnu.org>\n')
            return stdout, stderr, model.status, None, False

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(smoke.conformance, 'capture', side_effect=capture),
            redirect_stdout(io.StringIO()),
        ):
            root = Path(folder)
            reference, candidate = root / 'gnu', root / 'rmake'
            report = smoke.startup_usage_cases(root / 'usage', reference, candidate)
            self.assertFalse((root / 'usage/reset').exists())

        self.assertEqual(calls, [(name, engine) for name in names for engine in (reference, reference, candidate)])
        self.assertTrue(report['passed'])
        self.assertEqual(tuple(row['id'] for row in report['results']), names)
        first_runs = {row['id']: row['observations'][0] for row in report['results']}
        unknown, assignment, terminator = [first_runs[name] for name in names[:3]]
        self.assertIn(b"unrecognized option '--\xff'\n", bytes.fromhex(unknown['stderr_hex']))
        self.assertEqual(assignment['files']['work/seen']['content'], 'Y2xpLWVmZmVjdAo=')
        self.assertEqual(terminator['stdout_hex'], b'opened\ngoal|-z\n'.hex())
        self.assertEqual([unknown['status'], assignment['status'], terminator['status']], [2, 2, 0])
        expected_errors = {
            'missing-short': b': option requires an argument -- f',
            'missing-abbreviated-long': b": option '--include-d' requires an argument",
            'missing-abbreviated-long-after-assignment': b": option '--makef' requires an argument",
            'unknown-short': b': invalid option -- z',
            'invalid-then-assignment': b': invalid option -- z',
            'failed-gnu-source-stops-following-sources': b': invalid option -- z',
            'unknown-short-posixly-correct': b': illegal option -- z',
            'ambiguous-long': b": option '--w' is ambiguous",
            'ambiguous-long-attached-value': b": option '--w=value' is ambiguous",
        }
        for name, expected in expected_errors.items():
            self.assertTrue(bytes.fromhex(first_runs[name]['stderr_hex']).splitlines()[0].endswith(expected))
            self.assertEqual(first_runs[name]['status'], 2)
        inherited = first_runs['failed-gnu-source-stops-following-sources']
        self.assertEqual(bytes.fromhex(inherited['stderr_hex']).splitlines()[0], b': invalid option -- z')
        self.assertNotIn('work/seen', inherited['files'])
        self.assertEqual(first_runs['invalid-then-assignment']['files']['work/seen']['content'], 'Y2xpLWVmZmVjdAo=')
        self.assertEqual(first_runs['missing-abbreviated-long-after-assignment']['files']['work/seen']['content'],
                         'Y2xpLWVmZmVjdAo=')
        baseline = {model.id: model for model in usage.models()}
        self.assertEqual(baseline['missing-short'].errors, b"{argv}: option requires an argument -- 'f'\n")
        self.assertEqual(baseline['missing-abbreviated-long'].errors,
                         b"{argv}: option '--include-dir' requires an argument\n")
        self.assertIn(b'; possibilities:', baseline['ambiguous-long'].errors)
        for row in report['results']:
            first, second, candidate_run = row['observations']
            self.assertEqual(first, second)
            self.assertEqual(first, candidate_run)
            self.assertEqual(set(first['files']) - {'work/seen'}, {'work', 'work/Makefile', 'home', 'tmp'})

    def test_default_usage_runner_preserves_unguarded_comparison(self):
        usage = smoke.startup_usage
        model = usage.Model('mock', status=0)
        observation = {'status': 0, 'limit': None, 'leftover_processes': False, 'model_errors': []}
        failure = dict(observation, status=-9, limit='timeout', model_errors=[2])
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(usage, 'observe', side_effect=(failure, observation, observation)) as observe,
            redirect_stdout(io.StringIO()),
        ):
            rows = usage.run_models([model], Path('gnu'), Path('rmake'), Path(folder), None, b'host')
        self.assertEqual(rows, [{'id': 'mock', 'pass': False, 'observations': [failure, observation, observation]}])
        self.assertEqual([call.args[5] for call in observe.call_args_list],
                         ['gnu-first', 'gnu-second', 'candidate'])


class MuslNativeModelsTests(unittest.TestCase):
    def test_native_models_preserve_authored_inputs_and_musl_reload_lifetimes(self):
        previous = (
            'native-setup-result-negative-one',
            'native-setup-result-negative-one-optional-explicit-and-repeat',
        )
        pruned = tuple('native-pruned-remake-reload-' + name
                       for name in ('phony', 'double-colon', 'admitted-control', 'mixed'))
        query = {
            'native-finalizer-shell-query-current': (0, b'read-\n'),
            'native-finalizer-shell-query-unload': (1, b'read-\nremake\n'),
            'native-finalizer-shell-query-restart': (1, b'read-\nread-1\ngoal\n'),
        }
        models = smoke.native_smoke_models()
        self.assertEqual([model.id for model in models], [
            *previous, *pruned, 'native-raw-byte-result',
            'native-fatal-scope-success', 'native-fatal-scope-recipe-foreach',
            'native-remade-include-reruns-setup', 'native-remade-module-reloads-callbacks',
            'native-registration-internal-dot-read', 'native-registration-body-highbyte-read',
            'native-source-include-null-19', 'native-source-include-empty-19',
            'native-allocation-free', 'native-null-return',
            'native-nul-result', 'native-expand-reentrant-native',
            'native-target-read-direct-active', 'native-target-read-direct-retained',
            'native-target-read-environment-retained', 'native-target-read-environment-builtin-control',
            'native-recipe-shell-eval-include', 'native-recipe-shellflags-expand',
            'native-recipe-shellflags-lexical-shadow',
            *query,
        ])
        selected = {model.id: model for model in models}
        shared = {model.id: model for model in smoke.native_modules.models()}
        raw = selected['native-raw-byte-result']
        success = selected['native-fatal-scope-success']
        failure = selected['native-fatal-scope-recipe-foreach']
        self.assertIn(b'raw\xff,tail', raw.files['Makefile'])
        self.assertEqual(bytes.fromhex(raw.expected['stdout_hex']),
                         b'RESULT=[argc=2[raw\xff][tail]]\nLOADED=[probe_api.so]\n')
        self.assertEqual(success.expected['exit_code'], 0)
        self.assertEqual(failure.expected['exit_code'], 2)
        self.assertEqual(success.seen, b'anchor\nbody\nscope=[||file|global||]\n')
        self.assertEqual(failure.seen, b'anchor\nscope=[all|dep|automatic|local||]\n')
        raw_registration = selected['native-registration-body-highbyte-read']
        self.assertEqual(os.fsencode(raw_registration.environment['PROBE_REG_NAME']), b'native\xff')
        self.assertEqual(raw_registration.expected['exit_code'], 2)
        self.assertEqual(bytes.fromhex(raw_registration.expected['stderr_hex']),
                         b'Makefile:1: *** Invalid function name: native\xff.  Stop.\n')
        for kind, prefix in (('null', b'make'), ('empty', b':19')):
            model = selected[f'native-source-include-{kind}-19']
            self.assertEqual(model.expected['exit_code'], 0)
            self.assertEqual(bytes.fromhex(model.expected['stderr_hex']),
                             b'child.mk:2: child-warn\n' + prefix + b': restored-warn\n')
        for model in models:
            with self.subTest(model=model.id):
                original = shared[model.id]
                if model.id in query:
                    status, phases = query[model.id]
                    self.assertIn(model.id, smoke.NATIVE_GUARDED_CASES)
                    self.assertEqual(model.expected, {'exit_code': status, 'stdout_hex': '', 'stderr_hex': ''})
                    self.assertEqual(model.seen, b'anchor\n' + phases + b'stdout-before=[closed]\nspawned\n'
                                     b'result=[captured|13|override]\nstdout-after=[closed]\n')
                    self.assertEqual(model, replace(original, expected=model.expected, seen=model.seen))
                    continue
                if model.id not in pruned:
                    self.assertEqual(model, original)
                    continue
                self.assertNotEqual(model.seen, original.seen)
                self.assertEqual(model, replace(original, seen=model.seen))
                before_goal, finalizers = model.seen.split(b'goal\n')
                self.assertEqual(before_goal.count(b':open\n'), len(model.modules))
                self.assertEqual(before_goal.count(b':setup\n'),
                                 len(model.modules) + model.id.endswith(('admitted-control', 'mixed')))
                self.assertNotIn(b':close\n', before_goal)
                self.assertEqual(finalizers, b'a:close\nb:close\n' if model.id.endswith('mixed') else b'a:close\n')


class MuslReferenceProvenanceTests(unittest.TestCase):
    def test_profile_binds_the_configure_command_prefix_and_compiler_wrapper(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = smoke.oracle.load_config()
            source = root / 'gnu-source' / config['archive']['root']
            (source / 'src').mkdir(parents=True)
            (source / 'src/gnumake.h').write_bytes(b'fixture header')
            compiler = root / 'cc'
            compiler.write_bytes(b'fixture compiler wrapper')
            loader = root / 'sysroot/libc.so'
            prefix = root / 'oracle'
            reference = prefix / 'bin/make'
            candidate = root / 'rmake'
            candidate.write_bytes(b'fixture candidate')
            private_include = prefix / 'include'
            include_paths = [os.fsencode(private_include), b'/usr/local/include', b'/usr/include']
            variables = {'MAKE_HOST': smoke.MAKE_HOST, '.INCLUDE_DIRS': b' '.join(include_paths).decode()}
            version = 'GNU Make 4.4.1\nBuilt for ' + smoke.MAKE_HOST
            observed = {'variables': variables, 'version_output': version, 'runtime': {'libc': ['musl', smoke.MUSL_VERSION]}}

            def run_build(argv, *, cwd, env, check):
                self.assertTrue(check)
                self.assertEqual(env['CC'], str(compiler))
                self.assertEqual(env['CFLAGS'], config['cflags'])
                if argv[0] == str(source / 'configure'):
                    (cwd / 'src').mkdir()
                    (cwd / 'src/config.h').write_text('#define USE_POSIX_SPAWN 1\n/* #undef ENABLE_NLS */\n')
                else:
                    self.assertEqual(argv, ['/usr/bin/make', '-j2'])
                    (cwd / 'make').write_bytes(b'fixture reference')
                    (cwd / 'make').chmod(0o700)

            report_path = root / 'report.json'
            with (
                patch.object(smoke, 'build_sysroot', return_value=(loader, compiler, {})),
                patch.object(smoke, 'build_ucontext', return_value=(root / 'ucontext', {})),
                patch.object(smoke, 'build_candidate', return_value=candidate),
                patch.object(smoke, 'observe_runtime', return_value=observed['runtime']),
                patch.object(smoke, 'cases', return_value={'passed': True}),
                patch.object(smoke, 'startup_database_cases', return_value={'passed': True, 'records': [{}]}),
                patch.object(smoke.oracle, 'load_config', return_value=config),
                patch.object(smoke.oracle, 'download_archive', return_value=root / 'archive'),
                patch.object(smoke.oracle, 'safe_extract', return_value=source),
                patch.object(smoke.oracle, 'observe', return_value=observed),
                patch.object(smoke.oracle, 'probe_variables', return_value=variables),
                patch.object(smoke.oracle, 'version_output', return_value=version),
                patch.object(smoke.oracle, 'checked_run', return_value='tool identity'),
                patch.object(smoke.subprocess, 'run', side_effect=run_build) as commands,
            ):
                self.assertTrue(smoke.run(root, report_path, 'revision'))
                self.assertEqual(commands.call_count, 2)
                effective = [*config['configure_args'], f'--prefix={prefix}']
                self.assertEqual(commands.call_args_list[0].args[0], [str(source / 'configure'), *effective])
                profile = json.loads(report_path.read_bytes())['reference']
                profile_path = prefix / 'profile.json'
                self.assertEqual(smoke.oracle.verify(reference, profile_path, config), profile)
                build = profile['build']
                self.assertEqual(build['configure_program'], str(source / 'configure'))
                self.assertEqual(build['configure_args'], effective)
                self.assertEqual(build['prefix'], str(prefix))
                self.assertEqual(build['compiler_wrapper'], {'path': str(compiler),
                                                            'sha256': hashlib.sha256(compiler.read_bytes()).hexdigest()})
                self.assertEqual(build['cflags'], config['cflags'])

                def directory_stats(path):
                    if path not in include_paths:
                        raise FileNotFoundError(path)
                    return os.stat_result((0o40755,) + (0,) * 9)

                with patch.object(database_expected.os, 'stat', side_effect=directory_stats):
                    inputs = database_expected.configuration(profile)
                self.assertEqual(inputs.default_paths, tuple(include_paths))
                self.assertEqual(inputs.profile_id, profile['profile_id'])

                legacy_build = {key: build[key] for key in ('sources', 'rust_version', 'rust_unwind_sha256',
                                                            'compiler', 'linker')}
                legacy = smoke.oracle.create_profile(reference, config, legacy_build)
                legacy_path = root / 'legacy.json'
                legacy_path.write_text(json.dumps(legacy))
                self.assertEqual(smoke.oracle.verify(reference, legacy_path, config), legacy)

                build['compiler_wrapper']['sha256'] = '0' * 64
                profile_path.write_text(json.dumps(profile))
                with self.assertRaisesRegex(smoke.oracle.OracleError, 'oracle profile integrity mismatch'):
                    smoke.oracle.verify(reference, profile_path, config)


class MuslStartupDatabaseTests(unittest.TestCase):
    def test_opt_in_short_fraction_uses_the_same_sealed_musl_campaign(self):
        database = smoke.database_output
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reference, candidate, compiler, loader = (root / name for name in ('make', 'rmake', 'cc', 'ld-musl'))
            compiler.write_bytes(b'mocked private compiler')
            digest = hashlib.sha256(compiler.read_bytes()).hexdigest()
            runtime = {'interpreter': str(loader)}
            profile = {'build': {'compiler_wrapper': {'path': str(compiler), 'sha256': digest}},
                       'observed': {'runtime': runtime}}
            with (patch.object(smoke, 'observe_runtime', return_value=runtime),
                  patch.object(database, 'expected_preparation') as prepare,
                  patch.object(database, 'run_campaign', side_effect=lambda *args, **kwargs: {}) as campaign):
                prepare.return_value.witness.compilation = {'compiler_sha256': digest}
                expected_ids = [database.STARTUP_VERSION_CASES, database.STARTUP_DATABASE_CASES]
                for include_short_fraction, ids in zip((False, True), expected_ids, strict=True):
                    smoke.startup_database_cases(root, reference, candidate, compiler, loader, profile,
                                                 include_short_fraction=include_short_fraction)
                    selected, *inputs = campaign.call_args.args
                    self.assertEqual({model.id for model in selected}, ids)
                    self.assertEqual(inputs, [reference, candidate, root])
                    self.assertEqual(campaign.call_args.kwargs, {'expected': prepare.return_value,
                                                                 'musl_startup_profile': profile})

    def test_private_witness_drives_exact_musl_output_and_guarded_raw_reports(self):
        database = smoke.database_output
        models = [model for model in database.models('phases') if model.id in database.STARTUP_VERSION_CASES]
        feature_line = next(line for line in models[0].stdout.splitlines() if line.startswith(b'.FEATURES := '))
        for failure in (None, 'signal', 'clock', 'clock witness'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                reference, candidate, compiler, loader = (root / name for name in ('make', 'rmake', 'cc', 'libc.so'))
                compiler.write_bytes(b'private compiler')
                profile_id = 'verified-musl-profile'
                runtime = {'system': 'Linux', 'architecture': 'x86_64', 'libc': ['musl', smoke.MUSL_VERSION],
                           'interpreter': str(loader)}
                profile = {'profile_id': profile_id,
                           'build': {'compiler_wrapper': {'path': str(compiler),
                                                          'sha256': hashlib.sha256(compiler.read_bytes()).hexdigest()}},
                           'observed': {'runtime': runtime, 'version_output': 'GNU Make 4.4.1\nBuilt for ' + smoke.MAKE_HOST,
                                        'variables': {'MAKE_HOST': smoke.MAKE_HOST,
                                                      '.FEATURES': feature_line.removeprefix(b'.FEATURES := ').decode()}}}
                config = database_expected.BuildConfiguration(profile_id, (), b'', (), ())
                invocations = []
                clock_samples = []
                numeric_samples = {
                    ('numeric', '1', '8192', 'nearest', 'rounded'): b'0\n',
                    ('numeric', '0', '2', 'nearest', 'rounded'): b'0\n',
                    ('numeric', '1', '2', 'nearest', 'truncated'): b'50\n',
                }

                def witness(argv):
                    if argv == ['seconds']:
                        clock_samples.append(len(invocations))
                        if failure == 'clock witness' and len(clock_samples) == 2:
                            raise smoke.conformance.HarnessError('sample unavailable')
                        return b'1600000000\n' if len(clock_samples) % 2 else b'1600000001\n'
                    return numeric_samples[tuple(argv)]

                def capture(argv, cwd, environment, timeout, **_observers):
                    self.assertEqual(environment['LC_ALL'], 'C')
                    if argv[0] == str(compiler):
                        self.assertEqual(timeout, 30)
                        self.assertIn('-frounding-math', argv)
                        Path(argv[-1]).write_bytes(b'musl-linked witness')
                        return b'', b'', 0, None, False
                    self.assertEqual(timeout, 8)
                    model = next(model for model in models if tuple(argv[1:]) == model.args)
                    invocations.append((model.id, Path(argv[0]).readlink()))
                    self.assertEqual((cwd / 'Makefile').stat().st_mtime_ns, model.fixed_mtime_ns)
                    if failure == 'signal' and len(invocations) == 2:
                        return b'partial\xff', b'fault\n', -signal.SIGTERM, None, False
                    stdout = database.MUSL_VERSION_BANNER + model.stdout[len(database.X86_VERSION_BANNER):]
                    stdout = database.render_paths(stdout, cwd.parent)
                    stdout = stdout.replace(b'@CTIME_OPEN@', b'Sun Sep 13 12:26:40 2020')
                    closing = b'42' if failure == 'clock' else b'41'
                    stdout = stdout.replace(b'@CTIME_CLOSE@', b'Sun Sep 13 12:26:' + closing + b' 2020')
                    return stdout, model.stderr, model.expected_status, None, False

                with (
                    patch.object(database_expected, 'configuration', return_value=config),
                    patch.object(database_expected.PublicWitness, 'run', side_effect=witness) as commands,
                    patch.object(smoke, 'observe_runtime', return_value=runtime) as observe_runtime,
                    patch.object(database, 'libc_time', side_effect=AssertionError('host clock used')),
                    patch.object(smoke.conformance, 'capture', side_effect=capture),
                    redirect_stdout(io.StringIO()),
                ):
                    report = smoke.startup_database_cases(root / 'database', reference, candidate, compiler, loader, profile)

                witness_path = root / 'database/database-input-witness/database-input-witness'
                observe_runtime.assert_called_once_with(witness_path, loader=loader, libraries=())
                self.assertEqual(report['witness_runtime'], runtime)
                self.assertEqual(report['musl_startup_profile']['profile_id'], profile_id)
                self.assertEqual(report['passed'], failure is None)
                self.assertCountEqual([tuple(item.args[0]) for item in commands.call_args_list
                                       if item.args[0][0] == 'numeric'], numeric_samples.keys())
                if failure is None:
                    self.assertEqual(invocations, [(model.id, executable) for model in models
                                                   for executable in (reference, reference, candidate)])
                    self.assertEqual([row['expected_status'] for row in report['records']], [0, 2])
                    self.assertEqual(clock_samples, [count for i in range(6) for count in (i, i + 1)])
                    for row in report['records']:
                        for item in row['observations']:
                            self.assertEqual(item['libc_time_interval'], [1600000000, 1600000001])
                            self.assertEqual(item['fixed_input_mtimes_ns'], ({'Makefile': row['fixed_mtime_ns']},) * 2)
                            self.assertEqual(item['filesystem'], row['expected_filesystem'])
                else:
                    row, = report['records']
                    failing_run = 2 if failure == 'signal' else 1
                    self.assertEqual(invocations, [(models[0].id, reference)] * failing_run)
                    self.assertEqual(row['unexpected_gnu'], failing_run)
                    self.assertEqual(len(row['observations']), failing_run)
                    raw = row['observations'][-1]
                    if failure == 'signal':
                        self.assertEqual((raw['stdout_hex'], raw['stderr_hex'], raw['returncode']),
                                         (b'partial\xff'.hex(), b'fault\n'.hex(), -signal.SIGTERM))
                    elif failure == 'clock':
                        self.assertIn('CTIME_CLOSE outside independently captured libc time(NULL) interval',
                                      row['expected_errors'][-1])
                    else:
                        self.assertEqual(raw['libc_time_error'], 'sample unavailable')
                        self.assertIsNone(raw['libc_time_interval'])
                    self.assertEqual(raw['filesystem'], row['expected_filesystem'])


class MuslProjectReportsTests(unittest.TestCase):
    startup_database_pass = {'passed': True, 'records': [{}]}

    @contextmanager
    def mock_runtime(self, root):
        (root / 'oracle').mkdir()
        reference = root / 'oracle/bin/make'
        candidate = root / 'target/release/rmake'
        variables = {'MAKE_HOST': smoke.MAKE_HOST, '.INCLUDE_DIRS': ''}
        profile = {'observed': {'variables': variables}, 'profile_id': 'mock-musl',
                   'binary': {'sha256': 'rmake-digest'},
                   'build': {'compiler_wrapper': {'path': str(root / 'cc'), 'sha256': 'rmake-digest'}}}
        with (
            patch.object(smoke, 'build_sysroot', return_value=(root / 'loader', root / 'cc', {})),
            patch.object(smoke, 'build_ucontext', return_value=(root / 'context', {})),
            patch.object(smoke, 'build_reference', return_value=reference),
            patch.object(smoke, 'build_candidate', return_value=candidate),
            patch.object(smoke, 'observe_runtime', return_value={}) as observe,
            patch.object(smoke, 'cases', side_effect=lambda *_: {'passed': True}),
            patch.object(smoke, 'startup_database_cases', return_value=self.startup_database_pass),
            patch.object(smoke.oracle, 'clean_environment', return_value={}),
            patch.object(smoke.oracle, 'load_config', return_value={}),
            patch.object(smoke.oracle, 'checked_run', return_value='tool'),
            patch.object(smoke.oracle, 'create_profile', return_value=profile),
            patch.object(smoke.oracle, 'verify', return_value=profile) as verify,
            patch.object(smoke.oracle, 'probe_variables', return_value=variables),
            patch.object(smoke.oracle, 'sha256_file', return_value='rmake-digest'),
        ):
            yield reference, candidate, verify, observe

    def test_ordinary_reference_failure_writes_summary_before_any_project(self):
        cases = smoke.cases
        completed = 'wildcard-class'
        failed = smoke.PRELOAD_HOME_CASES[0]
        manifest = smoke.conformance.load_case(smoke.oracle.ROOT / 'tests/cases' / completed)
        success = smoke.conformance.Observation(
            bytes.fromhex(manifest.expected['stdout_hex']), b'', 0, None, {})
        failure = smoke.conformance.Observation(b'partial\0\xff', b'', -9, 'timeout', {})
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            summary = root / 'profile.json'
            project = root / 'xxhash.json'
            with (
                self.mock_runtime(root) as (reference, candidate, verify, observe),
                patch.object(smoke, 'build_candidate', return_value=candidate) as build,
                patch.object(smoke, 'cases', wraps=cases),
                patch.object(smoke, 'ORDINARY_CASES', (completed, failed)),
                patch.object(smoke.conformance, 'execute',
                             side_effect=(success, success, success, failure)) as execute,
                patch.object(smoke, 'project_case') as project_case,
                redirect_stdout(io.StringIO()),
            ):
                self.assertFalse(smoke.run(root, summary, 'revision', xxhash_report=project))
                project_case.assert_not_called()
                self.assertEqual([call.args[2] for call in execute.call_args_list],
                                 [reference, reference, candidate, reference])
                self.assertEqual([call.args for call in verify.call_args_list], [(reference,)])
                observe.assert_called_once()
            self.assertFalse(project.exists())
            report = json.loads(summary.read_bytes())
            self.assertEqual(report['candidate']['revision'], 'revision')
            catalog_directory = Path(report['candidate']['catalog_directory'])
            self.assertEqual(build.call_args.args[-1]['RMAKE_LOCALEDIR'], str(catalog_directory))
            self.assertEqual(catalog_directory.parent, root)
            self.assertEqual(list(catalog_directory.iterdir()), [])
            observations = report['cases']
            self.assertFalse(observations['passed'])
            self.assertEqual(observations['unexpected_gnu'], {'case': failed, 'run': 1})
            complete_row, failed_row = observations['ordinary']
            self.assertEqual(complete_row, {'id': completed, 'mismatches': []})
            self.assertEqual(failed_row['observations']['gnu-1']['stdout_hex'], failure.stdout.hex())

    def test_startup_usage_reference_failure_preserves_raw_summary_and_stops(self):
        cases = smoke.cases
        usage = smoke.startup_usage
        first_id = smoke.STARTUP_USAGE_CASES[0]
        for failing_run, (status, limit, leftovers) in product((1, 2), (
            (-signal.SIGSEGV, None, False), (2, 'timeout', False), (2, None, True), (0, None, False),
        )):
            with self.subTest(failing_run=failing_run, status=status, limit=limit, leftovers=leftovers):
                good = (b'', b'expected usage', 2, None, False)
                bad = (b'prefix\0\xff', b'error\x80', status, limit, leftovers)
                captured = iter((good, bad) if failing_run == 2 else (bad,))

                def capture(_argv, cwd, _env, _timeout):
                    result = next(captured)
                    if result is bad:
                        (cwd / 'partial').write_bytes(b'first write\n')
                    return result

                with tempfile.TemporaryDirectory() as folder:
                    root = Path(folder)
                    summary = root / 'profile.json'
                    project = root / 'xxhash.json'
                    with (
                        self.mock_runtime(root) as (reference, _, verify, runtime_identity),
                        patch.object(smoke, 'cases', wraps=cases),
                        patch.object(smoke, 'ORDINARY_CASES', ()),
                        patch.object(usage.h, 'capture', side_effect=capture) as execute,
                        patch.object(smoke, 'utf8_wildcard_case') as wildcard,
                        patch.object(smoke, 'project_case') as project_case,
                        redirect_stdout(io.StringIO()),
                    ):
                        self.assertFalse(smoke.run(root, summary, 'revision', xxhash_report=project))
                        self.assertEqual(execute.call_count, failing_run)
                        invoked = [tuple(call.args[0][3:]) for call in execute.call_args_list]
                        self.assertEqual(invoked, [(b'--\xff',)] * failing_run)
                        self.assertEqual((root / 'startup-usage/make').readlink(), reference)
                        wildcard.assert_not_called()
                        project_case.assert_not_called()
                        self.assertEqual([call.args for call in verify.call_args_list], [(reference,)])
                        runtime_identity.assert_called_once()

                    self.assertFalse(project.exists())
                    self.assertFalse((root / 'startup-usage/reset').exists())
                    observations = json.loads(summary.read_bytes())['cases']
                    self.assertFalse(observations['passed'])
                    self.assertEqual(observations['unexpected_gnu'], {'case': first_id, 'run': failing_run})
                    report = observations['startup_usage']
                    self.assertFalse(report['passed'])
                    [row] = report['results']
                    self.assertEqual(row['id'], first_id)
                    self.assertEqual(row['unexpected_gnu'], {'run': failing_run})
                    self.assertEqual(len(row['observations']), failing_run)
                    if failing_run == 2:
                        self.assertEqual(row['observations'][0]['stderr_hex'], good[1].hex())
                    failure = row['observations'][-1]
                    self.assertEqual((failure['stdout_hex'], failure['stderr_hex'], failure['status'],
                                      failure['limit'], failure['leftover_processes']),
                                     (bad[0].hex(), bad[1].hex(), status, limit, leftovers))
                    self.assertEqual(failure['files']['work/partial']['content'], 'Zmlyc3Qgd3JpdGUK')

    def test_default_makefile_discovery_keeps_partial_gnu_evidence_and_stops(self):
        cases = smoke.cases
        clean_environment = smoke.oracle.clean_environment
        first = next(smoke.debug_traversal.default_makefile_models())
        usage = {'passed': True, 'results': [{'pass': True}]}
        for failing_run in (1, 2):
            with self.subTest(failing_run=failing_run), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                report_path = root / 'profile.json'
                project_path = root / 'xxhash.json'
                calls = []

                def capture(argv, cwd, environment, timeout):
                    calls.append(Path(argv[0]).readlink())
                    self.assertEqual(argv[1:], ['-rR', '--no-print-directory', *first.args])
                    self.assertEqual(environment['LC_ALL'], 'C')
                    self.assertEqual(timeout, 12)
                    (cwd / 'seen').write_bytes(first.created[b'seen'])
                    if len(calls) == failing_run:
                        return b'partial\xff', b'fault', -signal.SIGTERM, None, False
                    return b''.join(first.markers), b'', 0, None, False

                with (
                    self.mock_runtime(root) as (reference, _, verify, _),
                    patch.object(smoke, 'cases', wraps=cases),
                    patch.object(smoke.oracle, 'clean_environment', wraps=clean_environment),
                    patch.object(smoke, 'ORDINARY_CASES', ()),
                    patch.object(smoke, 'startup_usage_cases', return_value=usage),
                    patch.object(smoke.conformance, 'capture', side_effect=capture),
                    patch.object(smoke, 'utf8_wildcard_case') as wildcard,
                    patch.object(smoke, 'project_case') as project,
                    redirect_stdout(io.StringIO()),
                ):
                    self.assertFalse(smoke.run(root, report_path, 'revision', xxhash_report=project_path))
                    self.assertEqual(calls, [reference] * failing_run)
                    wildcard.assert_not_called()
                    project.assert_not_called()
                    verify.assert_called_once()
                    self.assertEqual(verify.call_args.args, (reference,))

                reports = json.loads(report_path.read_bytes())['cases']
                self.assertEqual(reports['startup_usage'], usage)
                self.assertEqual(reports['unexpected_gnu'], {'case': first.id, 'run': failing_run})
                self.assertFalse(reports['default_makefile_discovery']['passed'])
                row, = reports['default_makefile_discovery']['results']
                self.assertEqual(len(row['observations']), failing_run)
                failure = row['observations'][-1]
                self.assertEqual((failure['stdout_hex'], failure['stderr_hex'], failure['status']),
                                 (b'partial\xff'.hex(), b'fault'.hex(), -signal.SIGTERM))
                self.assertEqual(failure['filesystem']['work/seen']['size'], len(first.created[b'seen']))
                self.assertFalse((root / 'default-makefile-discovery/reset').exists())

    def test_directory_framing_reference_failure_prevents_later_native_runs(self):
        cases = smoke.cases
        failure = {'passed': False, 'records': [
            {'id': 'directory-explicit-w', 'unexpected_gnu': 1, 'observations': [
                {'stdout_hex': 'ff', 'returncode': -signal.SIGTERM},
            ]},
        ]}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            summary = root / 'profile.json'
            with (
                self.mock_runtime(root) as (_, _, verify, _),
                patch.object(smoke, 'cases', wraps=cases),
                patch.object(smoke, 'ORDINARY_CASES', ()),
                patch.object(smoke, 'startup_usage_cases', return_value={'passed': True, 'results': [{}]}),
                patch.object(smoke.debug_traversal, 'run_models', return_value=[{'pass': True}]),
                patch.object(smoke.directory_reporting, 'run_campaign', return_value=failure),
                patch.object(smoke, 'utf8_wildcard_case') as wildcard,
                patch.object(smoke, 'startup_database_cases') as database,
                patch.object(smoke, 'project_case') as project,
            ):
                self.assertFalse(smoke.run(root, summary, 'revision', xxhash_report=root / 'xxhash.json'))
                wildcard.assert_not_called()
                database.assert_not_called()
                project.assert_not_called()
                self.assertEqual(verify.call_count, 1)
            report = json.loads(summary.read_bytes())['cases']
            self.assertEqual(report['directory_framing'], failure)
            self.assertEqual(report['unexpected_gnu'], {'case': 'directory-explicit-w', 'run': 1})

    def test_startup_database_reference_failure_prevents_project_launch(self):
        failure = {'passed': False, 'records': [
            {'id': smoke.database_output.SHORT_FRACTION_CASE, 'unexpected_gnu': 2},
        ]}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            summary = root / 'profile.json'
            project = root / 'xxhash.json'
            with (
                self.mock_runtime(root) as (reference, candidate, verify, _),
                patch.object(smoke, 'startup_database_cases', return_value=failure) as database,
                patch.object(smoke, 'project_case') as project_case,
            ):
                self.assertFalse(smoke.run(root, summary, 'revision', xxhash_report=project,
                                           startup_database_short_fraction=True))
                project_case.assert_not_called()
                self.assertEqual(verify.call_count, 1)
                database.assert_called_once_with(root / 'startup-database', reference, candidate,
                                                 root / 'cc', root / 'loader', verify.return_value,
                                                 include_short_fraction=True)
            report = json.loads(summary.read_bytes())['cases']
            self.assertEqual(report['startup_database'], failure)
            self.assertEqual(report['unexpected_gnu'], {'case': failure['records'][0]['id'], 'run': 2})
            self.assertFalse(project.exists())

    def test_native_stdio_seals_the_pair_and_retains_first_gnu_failure(self):
        unexpected = {'case': 'recipe-private', 'engine': 'gnu-first'}
        for healthy in (True, False):
            with self.subTest(healthy=healthy), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                summary = root / 'profile.json'
                with (
                    self.mock_runtime(root) as (reference, candidate, verify, _),
                    patch.object(smoke.native_spawn_stdio, 'run_campaign') as spawn,
                    patch.object(smoke.native_restart_stdio, 'run_campaign') as restart,
                    patch.object(smoke.stdout_file_size, 'run_campaign') as capped_stdout,
                    patch.object(smoke, 'project_case', return_value=True) as project,
                    patch.object(smoke.resource_file_size, 'run_campaign') as file_size,
                ):
                    profile = verify.return_value
                    evidence = {'passed': True, 'oracle_profile': profile['profile_id'],
                                'binaries': {engine: {'sha256': 'rmake-digest'}
                                             for engine in ('gnu-first', 'gnu-second', 'candidate')}}
                    partial = {**evidence, 'passed': False, 'unexpected_gnu': unexpected,
                               'cases': [{'id': unexpected['case'], 'observations': [
                                   {'engine': 'gnu-first', 'returncode': -9, 'stdout_hex': 'ff'}]}]}
                    file_size.return_value = evidence
                    spawn.return_value = evidence if healthy else partial
                    restart.return_value = evidence
                    capped_stdout.return_value = evidence
                    self.assertEqual(smoke.run(root, summary, 'revision', native_stdio=True,
                                               xxhash_report=root/'xxhash.json'), healthy)
                    args, options = spawn.call_args
                    self.assertEqual(args, (reference, candidate, str(root/'cc'), profile))
                    self.assertEqual(options['case_ids'], (
                        'recipe-private', 'recipe-public-merged', 'shell-stderr-full', 'assignment-private-full',
                    ))
                    self.assertTrue(options['stop_on_unexpected_gnu'])
                    self.assertEqual(options['observe_musl_child'].keywords,
                                     {'loader': root/'loader', 'libraries': ()})
                    results = json.loads(summary.read_text())['cases']
                    report = results['native_stdio']
                    self.assertTrue(report['identity_verified'])
                    self.assertEqual(file_size.call_count, int(healthy))
                    if healthy:
                        models, binaries, observed_profile = file_size.call_args.args
                        self.assertEqual([model['id'] for model in models], [
                            'stdin-1024-limit-0', 'musl-stdin-1024-limit-128', 'musl-stdin-1025-limit-128',
                            'stdin-4097-limit-4097', 'file-function-append-close',
                        ])
                        self.assertEqual(binaries, [reference, reference, candidate])
                        self.assertEqual(observed_profile, profile)
                        self.assertEqual(file_size.call_args.kwargs, {
                            'additional_sources': (smoke.resource_file_size.MUSL_OVERRIDES,),
                            'stop_on_unexpected_gnu': True,
                        })
                        self.assertEqual(results['resource_file_size'], evidence)
                        restart.assert_called_once_with(
                            *args, case_ids=(
                                'private-stdin', 'public',
                                'two-restarts-load-read-named', 'two-restarts-load-read-stdin',
                                'two-restarts-load-cli-named', 'two-restarts-load-cli-stdin',
                            ), stop_on_unexpected_gnu=True, finalize_unloaded_module=False)
                        capped_stdout.assert_called_once()
                        models, binaries, compiler, observed_profile = capped_stdout.call_args.args
                        self.assertEqual([model['id'] for model in models], [
                            'child-only-stdout', 'synchronized-newline-write-stdout',
                            'help-stdout-close-failure', 'version-stdout-close-failure',
                            'native-libc-stdout-ferror', 'native-host-stdout-ferror',
                        ])
                        self.assertEqual(binaries, [reference, reference, candidate])
                        self.assertEqual(compiler, str(root/'cc'))
                        self.assertEqual(observed_profile, profile)
                        self.assertEqual(capped_stdout.call_args.kwargs, {'stop_on_unexpected_gnu': True})
                        project.assert_called_once()
                        self.assertEqual(report['restart'], evidence)
                        self.assertEqual(report['capped_stdout'], evidence)
                    else:
                        restart.assert_not_called()
                        capped_stdout.assert_not_called()
                        project.assert_not_called()
                        self.assertEqual(report['spawn'], partial)
                        self.assertEqual(results['unexpected_gnu'], unexpected)
                        self.assertEqual(verify.call_count, 1)

    def test_requested_projects_share_verified_pair_and_contribute_to_acceptance(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            xxhash, lua, fifo, gzip, zstd, bzip2, summary = (
                root / name for name in (
                    'xxhash.json', 'lua.json', 'lua-fifo.json', 'gzip-fifo.json', 'zstd-pipe.json', 'bzip2.json',
                    'profile.json'))
            with (
                self.mock_runtime(root) as (reference, candidate, verify, observe),
                patch.object(smoke.integration, 'main', side_effect=(0, 1, 0, 0, 0, 0, 0)) as integration,
            ):
                self.assertFalse(smoke.run(root, summary, 'revision', xxhash_report=xxhash, lua_report=lua,
                                           lua_fifo_report=fifo, gzip_fifo_report=gzip, zstd_pipe_report=zstd,
                                           bzip2_report=bzip2))
                for call, (name, destination) in zip(integration.call_args_list, (
                    ('xxhash-0.8.3', xxhash), ('lua-5.4.9', lua),
                    ('lua-5.4.9-parallel-fifo', fifo), ('gzip-1.14-parallel-fifo', gzip),
                    ('zstd-1.5.7-pipe-fallback', zstd), ('bzip2-1.0.8', bzip2),
                ), strict=True):
                    arguments = [
                        '--case', name, '--oracle', str(reference), '--candidate', str(candidate),
                        '--cache', str(root / 'integration-cache'), '--report', str(destination),
                    ]
                    if destination in (fifo, gzip, zstd, bzip2):
                        arguments.append('--stop-on-unexpected-gnu')
                    self.assertEqual(call.args[0], arguments)
                    self.assertIs(call.kwargs['verify_reference'].func, verify)
                    self.assertIs(call.kwargs['verify_reference'],
                                  integration.call_args_list[0].kwargs['verify_reference'])
                self.assertEqual(verify.call_count, 2)
                self.assertEqual(observe.call_count, 2)
                self.assertEqual(json.loads(summary.read_text())['cases'], {
                    'passed': False,
                    'startup_database': self.startup_database_pass,
                    'xxhash': {'report': str(xxhash), 'passed': True},
                    'lua': {'report': str(lua), 'passed': False},
                    'lua_fifo': {'report': str(fifo), 'passed': True},
                    'gzip_fifo': {'report': str(gzip), 'passed': True},
                    'zstd_pipe': {'report': str(zstd), 'passed': True},
                    'bzip2': {'report': str(bzip2), 'passed': True},
                })

                self.assertTrue(smoke.run(root, summary, 'revision', xxhash_report=xxhash))
                self.assertEqual(json.loads(summary.read_text())['cases'], {
                    'passed': True,
                    'startup_database': self.startup_database_pass,
                    'xxhash': {'report': str(xxhash), 'passed': True},
                })
                self.assertEqual(integration.call_count, 7)
                self.assertEqual(verify.call_count, 4)
                self.assertEqual(observe.call_count, 4)

    def test_guarded_zlib_consumer_uses_verified_pair_and_stops_later_projects(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            summary = root / 'profile.json'
            staged = root / 'zlib-staged-shared.json'
            consumer = root / 'zlib-consumer.json'
            gzip = root / 'gzip-fifo.json'
            with (
                self.mock_runtime(root) as (reference, candidate, verify, _),
                patch.object(smoke.integration, 'main', side_effect=(0, 1)) as integration,
            ):
                self.assertFalse(smoke.run(root, summary, 'revision', zlib_staged_shared_report=staged,
                                           zlib_consumer_report=consumer, gzip_fifo_report=gzip))
                staged_call, consumer_call = integration.call_args_list
                arguments = [
                    '--case', 'zlib-1.3.2-staged-shared', '--oracle', str(reference),
                    '--candidate', str(candidate), '--cache', str(root / 'integration-cache'),
                ]
                self.assertEqual(staged_call.args[0],
                                 [*arguments, '--report', str(staged), '--stop-on-unexpected-gnu'])
                self.assertEqual(consumer_call.args[0],
                                 [*arguments, '--report', str(consumer), '--stop-on-unexpected-gnu',
                                  '--zlib-consumer'])
                self.assertIs(consumer_call.kwargs['verify_reference'], staged_call.kwargs['verify_reference'])
                self.assertIs(consumer_call.kwargs['verify_reference'].func, verify)

            observed = json.loads(summary.read_text())['cases']
            self.assertEqual(observed['zlib_staged_shared'], {'report': str(staged), 'passed': True})
            self.assertEqual(observed['zlib_consumer'], {'report': str(consumer), 'passed': False})
            self.assertNotIn('gzip_fifo', observed)

    def test_guarded_failure_retains_first_or_second_gnu_result_without_more_probes(self):
        integration = smoke.integration
        guarded_profiles = {
            'lua_fifo': 'lua-5.4.9-parallel-fifo',
            'gzip_fifo': 'gzip-1.14-parallel-fifo',
            'zstd_pipe': 'zstd-1.5.7-pipe-fallback',
            'bzip2': 'bzip2-1.0.8',
            'sed': 'sed-4.10',
            'gnu_make_fifo': smoke.GNU_MAKE_FIFO_CASE,
            'gnu_patch_fifo': 'patch-2.8-parallel-fifo',
        }
        profiles = integration.project_profiles(json.loads(integration.MANIFEST.read_bytes()))
        invoke_integration = integration.main
        failure = b'partial \x00\xff', b'bounded exit\n', -9, 'timeout', False

        for (key, profile_id), failing_run in product(guarded_profiles.items(), (1, 2)):
            with self.subTest(profile=profile_id, failing_run=failing_run), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                lua, fifo, gzip, zstd, bzip2, sed, gnu_make, gnu_patch, summary = (
                    root / name for name in ('lua.json', 'lua-fifo.json', 'gzip-fifo.json', 'zstd-pipe.json',
                                             'bzip2.json', 'sed.json', 'gnu-make-fifo.json', 'gnu-patch-fifo.json',
                                             'profile.json'))
                destinations = dict(zip(guarded_profiles, (fifo, gzip, zstd, bzip2, sed, gnu_make, gnu_patch),
                                        strict=True))
                reference_archive = root / 'downloads/make-4.4.1.tar.gz'
                reference_archive.parent.mkdir()
                reference_archive.write_bytes(b'pinned archive placeholder')
                project, _ = profiles[profile_id]
                semantic_change = project.get('header_rebuild')
                patch_recovery = project.get('recover_config_header')
                configuration = ('config.status', 'Makefile', 'lib/Makefile', 'src/Makefile', 'tests/Makefile')
                phases = ('fresh', 'noop', 'rebuild', 'smoke')
                if patch_recovery:
                    phases = (*phases, 'recover-config-header', 'config-recovery-noop', 'config-recovery-smoke')
                if semantic_change is not None:
                    phases = ('fresh', 'fresh-smoke', *phases[1:])
                clean = project.get('clean_rebuild')
                retained = tuple(pattern.replace('*', 'fixture')
                                 for pattern in (clean or {}).get('retain_build_files', ()))
                if clean:
                    phases = (*phases, 'clean', 'rebuild-after-clean', 'clean-rebuild-smoke')
                lua_package = profile_id == 'lua-5.4.9-parallel-fifo'
                lua_install_phases = ('lua-stage-stock', 'lua-stage-install-luac', 'lua-stage-install-lua')
                if lua_package:
                    rebuild = phases.index('rebuild')
                    phases = (*phases[:rebuild], 'lua-stage-stock', *phases[rebuild:],
                              'lua-stage-install-luac', 'lua-stage-mixed-load', 'lua-stage-install-lua',
                              'lua-stage-refreshed-load', 'lua-stage-build-noop')
                gzip_doc = profile_id == 'gzip-1.14-parallel-fifo'
                doc_retry_phases = ('gzip-doc-generate', 'gzip-doc-generation-failed', 'gzip-doc-check-retry',
                                    'gzip-doc-current-query', 'gzip-doc-noop')
                prepare = ('configure',) if 'configure' in project else ()
                mode_recovery = project.get('configure_mode_recovery')
                if mode_recovery:
                    phases += ('configure-query', 'configure-dry-run', 'configure-touch-failed', 'configure-retry',
                               'configure-warm-query', 'configure-retry-smoke')
                if gzip_doc:
                    phases += doc_retry_phases
                prior_run = phases if failing_run == 2 else ()
                patch_stage = profile_id == 'patch-2.8-parallel-fifo'
                stage_phases = ('patch-install-failed', 'patch-install-exec', 'patch-install-smoke', 'patch-uninstall')
                if patch_stage and failing_run == 2:
                    prior_run += stage_phases
                document_stamp = profile_id == smoke.GNU_MAKE_FIFO_CASE
                doc_phases = ('docstamp-warm-query', 'docstamp-stale-query', 'docstamp-failed',
                              'docstamp-retry', 'docstamp-recovered-query', 'docstamp-noop')
                if document_stamp and failing_run == 2:
                    prior_run += doc_phases
                shared_bzip2 = profile_id == 'bzip2-1.0.8'
                shared_phases = ('bzip2-shared-link-failed', 'bzip2-shared-link-retry', 'bzip2-shared-smoke')
                if shared_bzip2 and failing_run == 2:
                    prior_run += shared_phases
                bzip2_package = profile_id == 'bzip2-1.0.8'
                package_phases = ('bzip2-stage-install-failed', 'bzip2-stage-install-retry',
                                  'bzip2-stage-installed-smoke', 'bzip2-stage-build-noop')
                if bzip2_package and failing_run == 2:
                    prior_run += package_phases
                scheduled = (*prepare, *prior_run, 'failure')
                pending = iter(scheduled)

                def extract(source, archive, destination):
                    fixture = destination / source['topdir']
                    if patch_recovery:
                        for name in (*configuration, 'stamp-h1', 'config.log'):
                            path = fixture / name
                            path.parent.mkdir(parents=True, exist_ok=True)
                            contents = b'configured input\n'
                            if name == 'config.status':
                                contents = b'#!/bin/sh\n\n' + integration.PATCH_CONFIG_LOG_SITE + b'\n'
                            path.write_bytes(contents)
                    header = fixture / project['header']
                    header.parent.mkdir(parents=True, exist_ok=True)
                    header.write_bytes(bytes.fromhex(semantic_change['before_hex']) if semantic_change else b'/* source */\n')
                    for name in retained:
                        path = fixture / name
                        if path != header and path.name != '.dirstamp':
                            path.parent.mkdir(parents=True, exist_ok=True)
                            path.write_bytes(b'configured input\n')
                    if document_stamp:
                        (fixture / 'doc').mkdir(exist_ok=True)
                        for name in ('doc/Makefile', 'doc/make.texi', 'doc/version.texi', 'doc/stamp-vti',
                                     *integration.GNU_DOC_INFO):
                            (fixture / name).write_bytes(b'original documentation\n')
                    if shared_bzip2:
                        for name in (*integration.BZIP2_PIC_SOURCES, 'bzlib.h', 'bzlib_private.h', 'bzip2.c',
                                     'Makefile-libbz2_so'):
                            path = fixture / name
                            if path != header:
                                path.write_bytes(b'pinned shared build input\n')
                    if bzip2_package:
                        for name in set(integration.BZIP2_STAGE_COPIES.values()) - {'bzip2', 'bzip2recover', 'libbz2.a'}:
                            (fixture / name).write_bytes(b'pinned bzip2 package input\n')
                    if lua_package:
                        for name in set(integration.LUA_PACKAGE_FILES.values()) - set(project['watched']) - {project['header']}:
                            path = fixture / name
                            path.parent.mkdir(parents=True, exist_ok=True)
                            path.write_bytes(b'pinned Lua package input\n')
                    if gzip_doc:
                        (fixture / 'gzip.doc').write_bytes(b'pinned rendered gzip documentation\n')
                    return fixture

                def capture(_command, cwd, _environment, _timeout):
                    phase = next(pending)
                    if mode_recovery:
                        if phase == 'configure':
                            for name in ('Makefile', 'Makefile.in', 'config.status', 'config.log', 'version.c', 'version.h'):
                                (cwd / name).write_bytes(b'configured input\n')
                        if phase == 'configure-query':
                            (cwd / 'Makefile').write_bytes(b'configured input\n' + integration.GZIP_TEMPLATE_MARKER)
                            (cwd / 'config.log').write_bytes(b'configured input\nconfig.status: creating Makefile\n')
                            return integration.GZIP_CONFIG_QUERY, b'', 1, None, False
                        if phase == 'configure-dry-run':
                            return b'rm -f version.c\ncc -o gzip zip.o\n', b'', 0, None, False
                        if phase == 'configure-touch-failed':
                            self.assertTrue((cwd / 'version.c').is_dir())
                            self.assertEqual((cwd / 'version.c/keep').read_bytes(), b'owned gzip version obstruction\n')
                            return b'', integration.GZIP_TOUCH_ERROR, 2, None, False
                        if phase == 'configure-retry':
                            (cwd / 'version.c').write_bytes(b'configured input\n')
                            os.utime(cwd / 'gzip', ns=(integration.SOURCE_TIME + 5,) * 2)
                        if phase in ('configure-retry', 'configure-warm-query', 'configure-retry-smoke'):
                            field = 'smoke_stdout_hex' if phase == 'configure-retry-smoke' else 'expected_build_stdout_hex'
                            return bytes.fromhex(project[field]), b'', 0, None, False
                    if phase == 'failure':
                        return failure
                    if document_stamp and phase in doc_phases:
                        if phase == 'docstamp-stale-query':
                            return b'', b'', 1, None, False
                        if phase == 'docstamp-failed':
                            self.assertTrue((cwd / 'doc/stamp-vti/version.texi/keep').is_file())
                            (cwd / 'doc/version.texi').write_bytes(integration.GNU_DOC_VERSION)
                            return b'Updating ./version.texi\n', integration.GNU_DOC_STAMP_ERROR, 2, None, False
                        if phase == 'docstamp-retry':
                            self.assertFalse((cwd / 'doc/stamp-vti').exists())
                            (cwd / 'doc/stamp-vti').write_bytes(integration.GNU_DOC_VERSION)
                        return b'', b'', 0, None, False
                    if phase == 'clean':
                        for name in project['watched']:
                            (cwd / name).unlink()
                    if phase == 'fresh':
                        for name in retained:
                            path = cwd / name
                            if path.name == '.dirstamp' or path.suffix == '.Po':
                                path.parent.mkdir(parents=True, exist_ok=True)
                                path.write_bytes(b'generated dependency state\n')
                    build_clocks = {'fresh': 1, 'rebuild': 3, 'rebuild-after-clean': 5}
                    if phase in build_clocks:
                        stamp = integration.SOURCE_TIME + build_clocks[phase]
                        for name in project['watched']:
                            path = cwd / name
                            path.parent.mkdir(parents=True, exist_ok=True)
                            content = b'!<arch>\n' if path.suffix == '.a' else b'\x7fELF'
                            if lua_package and name in ('src/lua', 'src/luac'):
                                content += phase.encode('ascii')
                            path.write_bytes(content)
                            os.utime(path, ns=(stamp, stamp))
                    if phase == 'recover-config-header':
                        header = cwd / project['header']
                        self.assertFalse(header.exists())
                        header.write_bytes(bytes.fromhex(semantic_change['before_hex']))
                        with (cwd / 'config.log').open('ab') as stream:
                            transcript = integration.PATCH_CONFIG_LOG_ADDITION.replace(
                                b'@HOST@', os.fsencode(os.uname().nodename))
                            stream.write(transcript.replace(b'@LINE@', b'3'))
                        stamp = integration.SOURCE_TIME + 5
                        for name in (project['header'], 'stamp-h1', *project['watched']):
                            os.utime(cwd / name, ns=(stamp, stamp))
                        stdout = b'config.status: creating config.h\n' + bytes.fromhex(project['expected_build_stdout_hex'])
                        return stdout, b'', 0, None, False
                    if phase == 'config-recovery-noop':
                        return bytes.fromhex(project['expected_build_stdout_hex']), b'', 0, None, False
                    if phase == 'config-recovery-smoke':
                        return bytes.fromhex(semantic_change['fresh_smoke_stdout_hex']), b'', 0, None, False
                    if shared_bzip2 and phase in shared_phases:
                        shared = cwd / 'shared-build'
                        link = shared / 'libbz2.so.1.0'
                        binaries = (shared / 'libbz2.so.1.0.8', shared / 'bzip2-shared')
                        if phase == 'bzip2-shared-link-failed':
                            self.assertTrue((link / 'keep').is_file())
                            for name in integration.BZIP2_PIC_SOURCES:
                                (shared / name).with_suffix('.o').write_bytes(b'\x7fELF')
                            for binary in binaries:
                                binary.write_bytes(b'\x7fELF')
                                os.utime(binary, ns=(integration.SOURCE_TIME + 5,) * 2)
                            return b'', integration.BZIP2_SONAME_ERROR, 2, None, False
                        if phase == 'bzip2-shared-link-retry':
                            self.assertFalse(link.exists())
                            for binary in binaries:
                                binary.write_bytes(b'\x7fELF')
                                os.utime(binary, ns=(integration.SOURCE_TIME + 6,) * 2)
                            link.symlink_to(binaries[0].name)
                            return b'', b'', 0, None, False
                        return os.fsencode(link) + b'\nshared bzip2 input\n', b'', 0, None, False
                    if bzip2_package and phase in package_phases:
                        stage = cwd / 'stage'
                        obstruction = stage / 'man/man1/bzcmp.1'
                        if phase == 'bzip2-stage-install-failed':
                            self.assertTrue((obstruction / 'keep').is_file())
                            for name in ('bzip2recover', 'bzip2recover.o'):
                                (cwd / name).write_bytes(b'\x7fELF')
                            (cwd / 'bzip2recover').chmod(0o755)
                            for name, source in integration.BZIP2_STAGE_COPIES.items():
                                target = stage / name
                                target.parent.mkdir(parents=True, exist_ok=True)
                                target.write_bytes((cwd / source).read_bytes())
                                target.chmod(0o755 if name.startswith('bin/') else 0o644)
                            for name, source in integration.BZIP2_STAGE_ALIASES.items():
                                (stage / 'bin' / name).symlink_to(stage / 'bin' / source)
                                if name != 'bzcmp':
                                    (stage / f'man/man1/{name}.1').write_bytes(f'.so man1/{source}.1\n'.encode('ascii'))
                            stderr = (b'/bin/sh: 1: cannot create ' + os.fsencode(obstruction)
                                      + b': Is a directory\nmake: *** [Makefile:109: install] Error 2\n')
                            return b'', stderr, 2, None, False
                        if phase == 'bzip2-stage-install-retry':
                            self.assertFalse(obstruction.exists())
                            obstruction.write_bytes(b'.so man1/bzdiff.1\n')
                        if phase == 'bzip2-stage-installed-smoke':
                            return b'[stage] bzip2 payload\n[stage] bzip2 payload\n', b'', 0, None, False
                        return b'', b'', 0, None, False
                    if lua_package and phase in lua_install_phases:
                        stage = cwd / 'stage'
                        for name, source in integration.LUA_PACKAGE_FILES.items():
                            if (phase, name) in (('lua-stage-install-luac', 'bin/lua'), ('lua-stage-install-lua', 'bin/luac')):
                                continue
                            path = stage / name
                            path.parent.mkdir(parents=True, exist_ok=True)
                            path.write_bytes((cwd / source).read_bytes())
                            path.chmod(0o755 if name.startswith('bin/') else 0o644)
                        for name in integration.LUA_PACKAGE_DIRS:
                            (cwd / name.removeprefix('work/')).mkdir(parents=True, exist_ok=True)
                        return b'', b'', 0, None, False
                    if lua_package and phase == 'lua-stage-mixed-load':
                        (cwd / integration.LUA_PACKAGE_CHUNK).write_bytes(b'\x1bLua mock chunk')
                        return integration.LUA_PACKAGE_MIXED, b'', 0, None, False
                    if lua_package and phase == 'lua-stage-refreshed-load':
                        return integration.LUA_PACKAGE_REFRESHED, b'', 0, None, False
                    if gzip_doc and phase in doc_retry_phases:
                        if phase in ('gzip-doc-generate', 'gzip-doc-check-retry'):
                            doc = cwd / 'gzip.doc'
                            mtime = doc.stat().st_mtime_ns // 1_000_000_000
                            data = bytearray(integration.gzip.compress(doc.read_bytes(), mtime=mtime))
                            data[9] = 255
                            output = cwd / 'gzip.doc.gz'
                            output.write_bytes(data)
                            stamp = integration.SOURCE_TIME + (2 if phase == 'gzip-doc-generate' else 3) * 1_000_000_000
                            os.utime(output, ns=(stamp, stamp))
                        if phase == 'gzip-doc-generation-failed':
                            self.assertTrue((cwd / 'gzip.doc.gz-t/keep').is_file())
                            stderr = (b'/bin/bash: line 1: gzip.doc.gz-t: Is a directory\n'
                                      b'make: *** [Makefile:2604: gzip.doc.gz] Error 1\n')
                            return b'', stderr, 2, None, False
                        return b'', b'', 0, None, False
                    build_phases = ('fresh', 'noop', 'rebuild')
                    expected = dict.fromkeys((*build_phases, 'rebuild-after-clean'),
                                             project.get('expected_build_stdout_hex', ''))
                    expected['smoke'] = project['smoke_stdout_hex']
                    if semantic_change is not None:
                        expected['fresh-smoke'] = semantic_change['fresh_smoke_stdout_hex']
                    if clean:
                        transcript = ('\n'.join(clean['stdout_lines']) + '\n').encode()
                        expected['clean'] = transcript.replace(b'@MAKE@', os.fsencode(_command[0])).hex()
                        expected['clean-rebuild-smoke'] = project['smoke_stdout_hex']
                    if patch_stage and phase == 'configure':
                        (cwd / 'patch.man').write_bytes(b'patch manual\\n')
                    if patch_stage and phase in stage_phases:
                        failed_out, failed_err, exec_out, uninstall_out = integration.patch_stage_streams(cwd)
                        manual = cwd / integration.PATCH_STAGE_MANUAL
                        bin_dir = cwd / integration.PATCH_STAGE_BIN
                        installed = bin_dir / 'patch'
                        if phase == 'patch-install-failed':
                            self.assertTrue(bin_dir.is_file())
                            manual.parent.mkdir(parents=True)
                            manual.write_bytes((cwd / 'patch.man').read_bytes())
                            manual.chmod(0o644)
                            return failed_out, failed_err, 2, None, False
                        if phase == 'patch-install-exec':
                            self.assertFalse(bin_dir.exists())
                            bin_dir.mkdir()
                            installed.write_bytes((cwd / 'src/patch').read_bytes())
                            installed.chmod(0o755)
                            return exec_out, b'', 0, None, False
                        if phase == 'patch-install-smoke':
                            self.assertTrue(installed.exists())
                            expected = (semantic_change['fresh_smoke_stdout_hex']
                                        if project.get('recover_config_header') else project['smoke_stdout_hex'])
                            return bytes.fromhex(expected), b'', 0, None, False
                        installed.unlink()
                        manual.unlink()
                        return uninstall_out, b'', 0, None, False
                    stderr = project.get('expected_build_stderr_hex', '') if phase in build_phases else ''
                    return bytes.fromhex(expected.get(phase, '')), bytes.fromhex(stderr), 0, None, False

                def run_project(arguments, *, verify_reference):
                    if arguments[1] != profile_id:
                        return 0
                    if profile_id == smoke.GNU_MAKE_FIFO_CASE:
                        archive = Path(arguments[arguments.index('--cache') + 1]) / 'gnu-make-4.4.1.tar.gz'
                        self.assertTrue(archive.samefile(reference_archive))
                    return invoke_integration(arguments, verify_reference=verify_reference)

                with (
                    self.mock_runtime(root) as (reference, _, verify, observe),
                    patch.object(integration, 'main', side_effect=run_project) as run_project,
                    patch.object(integration, 'archive_for', return_value=root / 'unused-archive'),
                    patch.object(integration, 'extract', side_effect=extract),
                    patch.object(integration.h, 'executable_identity', return_value={}),
                    patch.object(integration.h, 'capture', side_effect=capture) as execute,
                    redirect_stdout(io.StringIO()),
                ):
                    self.assertFalse(smoke.run(root, summary, 'revision', lua_report=lua,
                                               lua_fifo_report=fifo, gzip_fifo_report=gzip, zstd_pipe_report=zstd,
                                               bzip2_report=bzip2, sed_report=sed, gnu_make_fifo_report=gnu_make,
                                               gnu_patch_fifo_report=gnu_patch))

                scheduled_projects = ['lua-5.4.9', *guarded_profiles.values()]
                scheduled_projects = scheduled_projects[:scheduled_projects.index(profile_id) + 1]
                self.assertEqual([call.args[0][1] for call in run_project.call_args_list], scheduled_projects)
                self.assertEqual(execute.call_count, len(scheduled))
                self.assertEqual([call.args for call in verify.call_args_list], [(reference,), (reference,)])
                observe.assert_called_once()
                results = json.loads(summary.read_bytes())['cases']
                self.assertFalse(results[key]['passed'])
                for later_key, later_profile in guarded_profiles.items():
                    if later_profile not in scheduled_projects:
                        self.assertNotIn(later_key, results)
                        self.assertFalse(destinations[later_key].exists())
                destination = destinations[key]
                partial = json.loads(destination.read_bytes())
                self.assertFalse(Path(partial['runtime_root']).parent.exists())
                [row] = partial['projects']
                self.assertEqual(row['unexpected_gnu'], {'run': failing_run, 'phase': 'fresh'})
                if patch_recovery and failing_run == 2:
                    witness = row['runs'][0]['config_header_recovery']
                    self.assertEqual(set(witness['preserved_configuration']), set(configuration))
                    self.assertEqual(set(witness['recovered_outputs']), {project['header'], 'stamp-h1', *project['watched']})
                    for name, identity in witness['recovered_outputs'].items():
                        self.assertGreater(identity['mtime_ns'], witness['edited_outputs'][name]['mtime_ns'])
                if prepare:
                    raw = integration.integration_records.restore(row['preparation'], base=destination.parent)
                    self.assertEqual(json.loads(raw), {'stdout_hex': '', 'stderr_hex': '', 'status': 0,
                                                       'limit': None, 'leftovers': False})
                else:
                    self.assertIsNone(row['preparation'])
                self.assertEqual([len(run['parts']) for run in row['runs']], [len(prior_run)] * (failing_run - 1) + [1])
                if clean and failing_run == 2:
                    witness = row['runs'][0]['clean_rebuild_witness']
                    self.assertTrue(witness['matches_edited_input'])
                    self.assertTrue(witness['matches_pre_clean_build'])
                    self.assertEqual(set(witness['retained_before']), set(retained))
                    self.assertEqual(witness['retained_before'], witness['retained_after'])
                [part] = row['runs'][-1]['parts']
                observed = json.loads(integration.integration_records.restore(part, base=destination.parent))
                self.assertEqual(observed, {'stdout_hex': failure[0].hex(), 'stderr_hex': failure[1].hex(),
                                            'returncode': -9, 'limit': 'timeout', 'leftover_processes': False,
                                            'filesystem': {}, 'filesystem_complete': False})
                if mode_recovery and failing_run == 2:
                    completed = row['runs'][0]['configure_mode_recovery']
                    self.assertTrue(completed['obstruction_inode'])
                    self.assertIn('version.c/keep', completed['retained_during_failed_touch'])
                    for phase, status in (('configure-query', 1), ('configure-touch-failed', 2)):
                        raw = integration.integration_records.restore(row['runs'][0]['parts'][phases.index(phase)],
                                                                      base=destination.parent)
                        observation = json.loads(raw)
                        self.assertEqual(observation['returncode'], status)
                        self.assertTrue(observation.get('filesystem_complete', True))
                    for name in ('version.c', 'gzip'):
                        self.assertGreater(completed['build_outputs_after'][name]['mtime_ns'],
                                           completed['build_outputs_before'][name]['mtime_ns'])

    def test_developer_flows_use_the_private_profile_and_keep_the_result(self):
        for status in (0, 1):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                summary = root / 'profile.json'
                report = root / 'developer-flows.json'
                with self.mock_runtime(root) as (reference, candidate, verify, observe):
                    def compare(arguments, *, profile_path, verify_reference):
                        self.assertEqual(arguments, (
                            '--oracle', str(reference), '--candidate', str(candidate),
                            '--report', str(report), '--case', 'catalog-install-destination-retry',
                            '--case', 'clean-invalid-manifest-retry',
                        ))
                        self.assertEqual(profile_path, root / 'oracle/profile.json')
                        self.assertEqual(verify_reference(reference)['profile_id'], 'mock-musl')
                        self.assertEqual(json.loads(profile_path.read_bytes())['profile_id'], 'mock-musl')
                        return status

                    with patch.object(smoke.developer_flows, 'main', side_effect=compare) as main:
                        self.assertEqual(smoke.run(root, summary, 'revision', developer_flows_report=report), status == 0)
                    main.assert_called_once()
                    self.assertEqual(verify.call_count, 3 if status == 0 else 2)
                    self.assertEqual(observe.call_count, 2 if status == 0 else 1)
                observations = json.loads(summary.read_bytes())['cases']
                self.assertEqual(observations['passed'], status == 0)
                self.assertEqual(observations['developer_flows'], {'report': str(report), 'passed': status == 0})

    def test_busybox_executable_uses_the_guarded_project_runner(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            summary = root / 'profile.json'
            busybox = root / 'busybox.json'
            later = root / 'developer-flows.json'
            with (
                self.mock_runtime(root) as (reference, candidate, verify, observe),
                patch.object(smoke, 'project_case', return_value=False) as compare,
                patch.object(smoke.developer_flows, 'main') as developer_flows,
            ):
                self.assertFalse(smoke.run(root, summary, 'revision', busybox_report=busybox,
                                           developer_flows_report=later))
                self.assertEqual(compare.call_args.args[:5],
                                 ('busybox-1.37.0-executable', root, reference, candidate, busybox))
                self.assertTrue(compare.call_args.kwargs['stop_on_unexpected_gnu'])
                developer_flows.assert_not_called()
                verify.assert_called_once()
                self.assertEqual(verify.call_args.args, (reference,))
                self.assertEqual(verify.call_args.kwargs['profile_path'], root / 'oracle/profile.json')
                observe.assert_called_once()
            observations = json.loads(summary.read_bytes())['cases']
            self.assertEqual(observations['busybox'], {'report': str(busybox), 'passed': False})
            self.assertNotIn('developer_flows', observations)


    def test_mixed_lua_uses_verified_pair_and_guards_later_developer_flows(self):
        for status in (0, 1):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                summary, report, flows = (root / name for name in ('profile.json', 'lua-mixed.json', 'flows.json'))
                with (
                    self.mock_runtime(root) as (reference, candidate, verify, observe),
                    patch.object(smoke.integration, 'main', return_value=status) as mixed,
                    patch.object(smoke.developer_flows, 'main', return_value=0) as developer_flows,
                ):
                    self.assertEqual(smoke.run(root, summary, 'revision', lua_mixed_report=report,
                                               developer_flows_report=flows), status == 0)
                    arguments = ('--mixed-lua', '--oracle', str(reference), '--candidate', str(candidate),
                                 '--cache', str(root / 'integration-cache'), '--report', str(report))
                    self.assertEqual(mixed.call_args.args, (arguments,))
                    verifier = mixed.call_args.kwargs['verify_reference']
                    self.assertIs(verifier.func, verify)
                    self.assertEqual(verifier.keywords['profile_path'], root / 'oracle/profile.json')
                    if status == 0:
                        developer_flows.assert_called_once()
                        self.assertIs(developer_flows.call_args.kwargs['verify_reference'], verifier)
                    else:
                        developer_flows.assert_not_called()
                    self.assertEqual(observe.call_count, 2 if status == 0 else 1)

                observations = json.loads(summary.read_bytes())['cases']
                self.assertEqual(observations['lua_mixed'], {'report': str(report), 'passed': status == 0})
                self.assertEqual(observations['passed'], status == 0)
                self.assertEqual('developer_flows' in observations, status == 0)

    def test_cli_routes_mixed_lua_to_an_independent_report(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            summary = root / 'profile.json'
            mixed = root / 'lua-mixed.json'
            argv = ['musl_smoke.py', '--report', str(summary), '--lua-mixed-report']
            with (
                patch.object(smoke.platform, 'system', return_value='Linux'),
                patch.object(smoke.platform, 'machine', return_value='x86_64'),
                patch.object(smoke, 'run', return_value=True) as run,
            ):
                with patch.object(sys, 'argv', [*argv, str(mixed)]):
                    self.assertEqual(smoke.main(), 0)
                self.assertEqual(run.call_args.kwargs['lua_mixed_report'], mixed)
                with (
                    patch.object(sys, 'argv', [*argv, str(mixed), '--lua-report', str(mixed)]),
                    redirect_stderr(io.StringIO()) as stderr,
                    self.assertRaises(SystemExit) as error,
                ):
                    smoke.main()
                self.assertEqual(error.exception.code, 2)
                self.assertIn('--lua-mixed-report must differ', stderr.getvalue())
                run.assert_called_once()

    def test_cli_routes_project_profiles_to_distinct_reports(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            summary = root / 'profile.json'
            xxhash = root / 'xxhash.json'
            lua = root / 'lua.json'
            fifo = root / 'lua-fifo.json'
            zlib = root / 'zlib-staged-shared.json'
            consumer = root / 'zlib-consumer.json'
            gzip = root / 'gzip-fifo.json'
            zstd = root / 'zstd-pipe.json'
            bzip2 = root / 'bzip2.json'
            sed = root / 'sed.json'
            flows = root / 'developer-flows.json'
            busybox = root / 'busybox.json'
            gnu_make = root / 'gnu-make-fifo.json'
            gnu_patch = root / 'gnu-patch-fifo.json'
            argv = ['musl_smoke.py', '--report', str(summary), '--xxhash-report', str(xxhash)]
            expected = {'xxhash_report': xxhash, 'lua_report': lua, 'lua_fifo_report': None,
                        'zlib_staged_shared_report': None, 'zlib_consumer_report': None,
                        'gzip_fifo_report': None, 'zstd_pipe_report': None, 'bzip2_report': None,
                        'sed_report': None, 'developer_flows_report': None, 'busybox_report': None,
                        'gnu_make_fifo_report': None, 'gnu_patch_fifo_report': None,
                        'startup_database_short_fraction': False, 'native_stdio': False,
                        'lua_mixed_report': None}
            with (
                patch.object(smoke.platform, 'system', return_value='Linux'),
                patch.object(smoke.platform, 'machine', return_value='x86_64'),
                patch.object(smoke, 'run', return_value=True) as run,
            ):
                with patch.object(sys, 'argv', [*argv, '--lua-report', str(lua)]):
                    self.assertEqual(smoke.main(), 0)
                self.assertEqual(run.call_args.kwargs, expected)
                lua_and_fifo = [*argv, '--lua-report', str(lua), '--lua-fifo-report', str(fifo)]
                with patch.object(sys, 'argv', lua_and_fifo):
                    self.assertEqual(smoke.main(), 0)
                expected['lua_fifo_report'] = fifo
                self.assertEqual(run.call_args.kwargs, expected)
                with_zlib = [*lua_and_fifo, '--zlib-staged-shared-report', str(zlib)]
                with patch.object(sys, 'argv', with_zlib):
                    self.assertEqual(smoke.main(), 0)
                expected['zlib_staged_shared_report'] = zlib
                self.assertEqual(run.call_args.kwargs, expected)
                with_consumer = [*with_zlib, '--zlib-consumer-report', str(consumer)]
                with patch.object(sys, 'argv', with_consumer):
                    self.assertEqual(smoke.main(), 0)
                expected['zlib_consumer_report'] = consumer
                self.assertEqual(run.call_args.kwargs, expected)
                with_gzip = [*with_consumer, '--gzip-fifo-report', str(gzip)]
                with patch.object(sys, 'argv', with_gzip):
                    self.assertEqual(smoke.main(), 0)
                expected['gzip_fifo_report'] = gzip
                self.assertEqual(run.call_args.kwargs, expected)
                with_zstd = [*with_gzip, '--zstd-pipe-report', str(zstd)]
                with patch.object(sys, 'argv', with_zstd):
                    self.assertEqual(smoke.main(), 0)
                expected['zstd_pipe_report'] = zstd
                self.assertEqual(run.call_args.kwargs, expected)
                with_bzip2 = [*with_zstd, '--bzip2-report', str(bzip2)]
                with patch.object(sys, 'argv', with_bzip2):
                    self.assertEqual(smoke.main(), 0)
                expected['bzip2_report'] = bzip2
                self.assertEqual(run.call_args.kwargs, expected)
                with_sed = [*with_bzip2, '--sed-report', str(sed)]
                with patch.object(sys, 'argv', with_sed):
                    self.assertEqual(smoke.main(), 0)
                expected['sed_report'] = sed
                self.assertEqual(run.call_args.kwargs, expected)
                with_flows = [*with_sed, '--developer-flows-report', str(flows)]
                with patch.object(sys, 'argv', with_flows):
                    self.assertEqual(smoke.main(), 0)
                expected['developer_flows_report'] = flows
                self.assertEqual(run.call_args.kwargs, expected)
                with patch.object(sys, 'argv', [*with_flows, '--startup-database-short-fraction']):
                    self.assertEqual(smoke.main(), 0)
                self.assertEqual(run.call_args.kwargs, expected | {'startup_database_short_fraction': True})
                with patch.object(sys, 'argv', [*with_flows, '--busybox-report', str(busybox)]):
                    self.assertEqual(smoke.main(), 0)
                self.assertEqual(run.call_args.kwargs, expected | {'busybox_report': busybox})
                with patch.object(sys, 'argv', [*with_flows, '--native-stdio']):
                    self.assertEqual(smoke.main(), 0)
                self.assertEqual(run.call_args.kwargs, expected | {'native_stdio': True})
                with_gnu_make = [*with_flows, '--gnu-make-fifo-report', str(gnu_make)]
                with patch.object(sys, 'argv', with_gnu_make):
                    self.assertEqual(smoke.main(), 0)
                self.assertEqual(run.call_args.kwargs, expected | {'gnu_make_fifo_report': gnu_make})
                with patch.object(sys, 'argv', [*with_gnu_make, '--gnu-patch-fifo-report', str(gnu_patch)]):
                    self.assertEqual(smoke.main(), 0)
                self.assertEqual(run.call_args.kwargs,
                                 expected | {'gnu_make_fifo_report': gnu_make, 'gnu_patch_fifo_report': gnu_patch})

                for conflict in (summary, xxhash):
                    with patch.object(sys, 'argv', [*argv, '--lua-report', str(conflict)]), \
                         redirect_stderr(io.StringIO()) as stderr, \
                         self.assertRaises(SystemExit) as error:
                        smoke.main()
                    self.assertEqual(error.exception.code, 2)
                    self.assertIn('--lua-report must differ', stderr.getvalue())
                for conflict in (summary, xxhash, lua):
                    with patch.object(sys, 'argv', [*argv, '--lua-report', str(lua), '--lua-fifo-report', str(conflict)]), \
                         redirect_stderr(io.StringIO()) as stderr, \
                         self.assertRaises(SystemExit) as error:
                        smoke.main()
                    self.assertEqual(error.exception.code, 2)
                    self.assertIn('--lua-fifo-report must differ', stderr.getvalue())
                with patch.object(sys, 'argv', [*lua_and_fifo, '--zlib-staged-shared-report', str(summary)]), \
                     redirect_stderr(io.StringIO()) as stderr, \
                     self.assertRaises(SystemExit) as error:
                    smoke.main()
                self.assertEqual(error.exception.code, 2)
                self.assertIn('--zlib-staged-shared-report must differ', stderr.getvalue())
                with patch.object(sys, 'argv', [*with_zlib, '--zlib-consumer-report', str(zlib)]), \
                     redirect_stderr(io.StringIO()) as stderr, \
                     self.assertRaises(SystemExit) as error:
                    smoke.main()
                self.assertEqual(error.exception.code, 2)
                self.assertIn('--zlib-consumer-report must differ', stderr.getvalue())
                for conflict in (summary, xxhash, lua, fifo):
                    with patch.object(sys, 'argv', [*lua_and_fifo, '--gzip-fifo-report', str(conflict)]), \
                         redirect_stderr(io.StringIO()) as stderr, \
                         self.assertRaises(SystemExit) as error:
                        smoke.main()
                    self.assertEqual(error.exception.code, 2)
                    self.assertIn('--gzip-fifo-report must differ', stderr.getvalue())
                for conflict in (summary, xxhash, lua, fifo, gzip):
                    with patch.object(sys, 'argv', [*with_gzip, '--zstd-pipe-report', str(conflict)]), \
                         redirect_stderr(io.StringIO()) as stderr, \
                         self.assertRaises(SystemExit) as error:
                        smoke.main()
                    self.assertEqual(error.exception.code, 2)
                    self.assertIn('--zstd-pipe-report must differ', stderr.getvalue())
                for conflict in (summary, xxhash, lua, fifo, gzip, zstd):
                    with patch.object(sys, 'argv', [*with_zstd, '--bzip2-report', str(conflict)]), \
                         redirect_stderr(io.StringIO()) as stderr, \
                         self.assertRaises(SystemExit) as error:
                        smoke.main()
                    self.assertEqual(error.exception.code, 2)
                    self.assertIn('--bzip2-report must differ', stderr.getvalue())
                for conflict in (summary, xxhash, lua, fifo, gzip, zstd, bzip2):
                    with patch.object(sys, 'argv', [*with_bzip2, '--sed-report', str(conflict)]), \
                         redirect_stderr(io.StringIO()) as stderr, \
                         self.assertRaises(SystemExit) as error:
                        smoke.main()
                    self.assertEqual(error.exception.code, 2)
                    self.assertIn('--sed-report must differ', stderr.getvalue())
                for conflict in (summary, xxhash, lua, fifo, gzip, zstd, bzip2, sed):
                    with patch.object(sys, 'argv', [*with_sed, '--developer-flows-report', str(conflict)]), \
                         redirect_stderr(io.StringIO()) as stderr, \
                         self.assertRaises(SystemExit) as error:
                        smoke.main()
                    self.assertEqual(error.exception.code, 2)
                    self.assertIn('--developer-flows-report must differ', stderr.getvalue())
                for conflict in (summary, xxhash, lua, fifo, gzip, zstd, bzip2, sed, flows):
                    with patch.object(sys, 'argv', [*with_flows, '--busybox-report', str(conflict)]), \
                         redirect_stderr(io.StringIO()) as stderr, \
                         self.assertRaises(SystemExit) as error:
                        smoke.main()
                    self.assertEqual(error.exception.code, 2)
                    self.assertIn('--busybox-report must differ', stderr.getvalue())
                for conflict in (summary, flows, sed):
                    with patch.object(sys, 'argv', [*with_flows, '--gnu-make-fifo-report', str(conflict)]), \
                         redirect_stderr(io.StringIO()) as stderr, \
                         self.assertRaises(SystemExit) as error:
                        smoke.main()
                    self.assertEqual(error.exception.code, 2)
                    self.assertIn('--gnu-make-fifo-report must differ', stderr.getvalue())
                with patch.object(sys, 'argv', [*with_gnu_make, '--gnu-patch-fifo-report', str(gnu_make)]), \
                     redirect_stderr(io.StringIO()) as stderr, \
                     self.assertRaises(SystemExit) as error:
                    smoke.main()
                self.assertEqual(error.exception.code, 2)
                self.assertIn('--gnu-patch-fifo-report must differ', stderr.getvalue())
                self.assertEqual(run.call_count, 14)


class NativeStdioTests(unittest.TestCase):
    @staticmethod
    def compile_probe(arguments, **_kwargs):
        Path(arguments[-1]).write_bytes(b'compiled fixture')

    def test_spawn_uses_exact_merge_order_only_for_the_verified_musl_child(self):
        spawn = smoke.native_spawn_stdio
        runtime = {'libc': ['musl', smoke.MUSL_VERSION], 'interpreter': '/pinned/libc.so',
                   'libraries': {'/pinned/libc.so': 'loader-digest'}}
        profile = {'profile_id': 'native-stdio', 'observed': {'runtime': runtime}}
        glibc_stdout = b'old-out:old-err:child-err\nchild-out\n'
        musl_stdout = b'old-out:old-err:child-out\nchild-err\n'
        args = (Path('/verified/gnu'), Path('/verified/rmake'), '/verified/cc', profile)
        selection = ('recipe-public-merged',)

        def observe(case, root, _executable):
            filesystem = spawn.h.snapshot({name: root / name for name in ('work', 'home', 'tmp')})
            filesystem['work/seen'] = spawn.file_entry(b'anchor\narmed-public\nchild-public\n')
            return spawn.h.Observation(stdout, b'', 0, None, filesystem)

        with (
            patch.object(spawn.subprocess, 'run', side_effect=self.compile_probe),
            patch.object(spawn.h, 'executable_identity'),
            patch.object(spawn.h, 'execute', side_effect=observe) as execute,
            redirect_stdout(io.StringIO()),
        ):
            for observer, stdout in ((None, glibc_stdout), (lambda _: runtime, musl_stdout)):
                report = spawn.run_campaign(*args, case_ids=selection, observe_musl_child=observer)
                self.assertTrue(report['passed'])
                self.assertEqual([row['id'] for row in report['cases']], list(selection))
                self.assertEqual(report['cases'][0]['expected']['stdout_hex'], stdout.hex())
            execute.reset_mock()
            stdout = glibc_stdout
            report = spawn.run_campaign(*args, case_ids=selection, stop_on_unexpected_gnu=True,
                                        observe_musl_child=lambda _: runtime)
            self.assertFalse(report['passed'])
            self.assertEqual(report['unexpected_gnu'], {'case': selection[0], 'engine': 'gnu-first'})
            self.assertEqual(report['cases'][0]['observations'][0]['stdout_hex'], glibc_stdout.hex())
            execute.assert_called_once()
            execute.reset_mock()
            with self.assertRaisesRegex(spawn.h.HarnessError, 'verified musl runtime'):
                spawn.run_campaign(*args, case_ids=selection, observe_musl_child=lambda _: {
                    **runtime, 'libraries': {'/pinned/libc.so': 'different-digest'}})
            execute.assert_not_called()

    def test_restart_retains_the_unexpected_reference_and_stops_selected_models(self):
        restart = smoke.native_restart_stdio
        with (
            patch.object(restart.subprocess, 'run', side_effect=self.compile_probe) as compile_probe,
            patch.object(restart.h, 'executable_identity'),
            patch.object(restart.h, 'capture', return_value=(b'partial\xff', b'', -9, 'timeout', False)) as capture,
            redirect_stdout(io.StringIO()),
        ):
            report = restart.run_campaign(Path('/verified/gnu'), Path('/verified/rmake'), '/verified/cc',
                                          {'profile_id': 'native-stdio'}, case_ids=('private-stdin', 'public'),
                                          stop_on_unexpected_gnu=True)
            compile_probe.assert_called_once()
            capture.assert_called_once()
            self.assertFalse(report['passed'])
            self.assertEqual(report['unexpected_gnu'], {'case': 'private-stdin', 'engine': 'gnu-first'})
            [failed] = report['cases']
            [raw] = failed['observations']
            self.assertEqual((raw['stdout_hex'], raw['returncode'], raw['limit']), ('7061727469616cff', -9, 'timeout'))
            self.assertNotIn('two_restart_fixture_hashes', report)

    def test_two_restarts_keep_the_provenance_and_only_defer_the_old_finalizer(self):
        restart = smoke.native_restart_stdio
        fixture = Path('/unused')
        for ordinary, musl in zip(restart.two_restart_models(fixture),
                                  restart.two_restart_models(fixture, finalize_unloaded_module=False),
                                  strict=True):
            with self.subTest(case=ordinary.case.id):
                self.assertEqual(ordinary.updates['seen'].count(b'dtor-old\n'), 1)
                retained = ordinary.updates['seen'].replace(b'dtor-old\n', b'')
                self.assertTrue(retained.endswith(b'dtor-new\n'))
                self.assertEqual(musl, replace(ordinary, updates={**ordinary.updates, 'seen': retained}))


if __name__ == '__main__':
    unittest.main()
