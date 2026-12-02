# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import io
import json
from pathlib import Path
import signal
import sys
import tempfile
import unittest
from unittest.mock import patch

import musl_smoke as smoke


class MuslOrdinaryCasesTests(unittest.TestCase):
    def test_ordinary_matrix_selects_exact_language_restart_and_runtime_flag_cases(self):
        self.assertEqual(smoke.LANGUAGE_RESTART_CASES, (
            'implicit-secondary-include-restart',
            'cli-assignment-restart-effect',
        ))
        self.assertEqual(smoke.RUNTIME_FLAG_CASES, (
            'runtime-flags-sync-mutex-blank-backslash-operand-quoting',
            'runtime-flags-sync-mutex-nonblank-operand-quoting',
            'runtime-flags-empty-ignore-publication',
        ))
        self.assertEqual(len(smoke.ORDINARY_CASES), 26)
        self.assertEqual(len(set(smoke.ORDINARY_CASES)), 26)
        self.assertEqual(smoke.ORDINARY_CASES[-5:], (*smoke.LANGUAGE_RESTART_CASES, *smoke.RUNTIME_FLAG_CASES))
        self.assertEqual(smoke.RAW_ORDINARY_CASES,
                         (*smoke.LIVE_EXPORT_CASES, *smoke.LANGUAGE_RESTART_CASES, *smoke.RUNTIME_FLAG_CASES))

    def test_only_selected_cases_retain_ordered_raw_observations(self):
        scoped, held = smoke.LIVE_EXPORT_CASES
        case_names = (scoped, 'wildcard-class', held, *smoke.LANGUAGE_RESTART_CASES, *smoke.RUNTIME_FLAG_CASES)
        first = smoke.conformance.Observation(
            b'first\x00\xff', b'', 0, None,
            {'work/journal': {'type': 'file', 'mode': 0o644, 'content': 'Qwo='}})
        second = replace(first, stdout=b'second\x80')
        trial = replace(first, stderr=b'candidate\xff', returncode=2, limit='timeout',
                        leftover_processes=True, filesystem={})
        native_report = {'passed': True}
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(smoke, 'ORDINARY_CASES', case_names),
            patch.object(smoke.conformance, 'execute', side_effect=(first, second, trial) * len(case_names)) as execute,
            patch.object(smoke, 'utf8_wildcard_case', return_value={'passed': True}),
            patch.object(smoke, 'parser_diagnostic_cases', return_value={'passed': True}),
            patch.object(smoke.native_modules, 'run_campaign', return_value=native_report) as native,
            patch.object(smoke.process_restarts, 'run', return_value={'passed': True}),
            patch.object(smoke.restart_pipe, 'run', return_value={'passed': True}),
            redirect_stdout(io.StringIO()),
        ):
            root = Path(folder)
            reference, candidate = root / 'make', root / 'rmake'
            report = smoke.cases(root, reference, candidate, root / 'cc')
        native.assert_called_once_with(smoke.native_smoke_models(), reference, candidate, str(root / 'cc'),
                                       root / 'native', guarded_gnu_model_ids=('native-raw-byte-result',))
        self.assertIs(report['native'], native_report)
        self.assertEqual([(call.args[0].id, call.args[2]) for call in execute.call_args_list],
                         [(name, binary) for name in case_names for binary in (reference, reference, candidate)])
        rows = {row['id']: row for row in json.loads(json.dumps(report))['ordinary']}
        self.assertEqual(set(rows.pop('wildcard-class')), {'id', 'mismatches'})
        self.assertEqual(set(rows), set(smoke.RAW_ORDINARY_CASES))
        for row in rows.values():
            with self.subTest(name=row['id']):
                self.assertIn('returncode', row['mismatches'])
                self.assertIn('filesystem', row['mismatches'])
                records = row['observations']
                self.assertEqual(tuple(records), ('gnu-1', 'gnu-2', 'candidate'))
                for record, observed in zip(records.values(), (first, second, trial)):
                    self.assertEqual(record, {'stdout_hex': observed.stdout.hex(), 'stderr_hex': observed.stderr.hex(),
                                              'returncode': observed.returncode, 'limit': observed.limit,
                                              'leftover_processes': observed.leftover_processes,
                                              'filesystem': observed.filesystem})

    def test_selected_cases_do_not_repeat_an_abnormal_first_reference(self):
        for name in smoke.RAW_ORDINARY_CASES:
            for status, limit, leftovers in (
                (-signal.SIGSEGV, None, False),
                (2, None, False),
                (0, 'timeout', False),
                (0, None, True),
            ):
                with self.subTest(name=name, status=status, limit=limit, leftovers=leftovers):
                    observation = smoke.conformance.Observation(
                        b'', b'', status, limit, {}, leftovers)
                    with (
                        tempfile.TemporaryDirectory() as folder,
                        patch.object(smoke, 'ORDINARY_CASES', (name, 'wildcard-class')),
                        patch.object(smoke.conformance, 'execute', return_value=observation) as execute,
                    ):
                        root = Path(folder)
                        reference = root / 'oracle/bin/make'
                        with self.assertRaisesRegex(smoke.oracle.OracleError, 'abnormal first GNU run'):
                            smoke.cases(root, reference, root / 'rmake', root / 'cc')
                        execute.assert_called_once()
                        case, workspace, binary = execute.call_args.args
                        self.assertEqual((case.id, workspace, binary), (name, root / 'ordinary', reference))

    def test_selected_cases_do_not_continue_after_an_abnormal_second_reference(self):
        first = smoke.conformance.Observation(b'', b'', 0, None, {})
        for name in smoke.RAW_ORDINARY_CASES:
            for second in (
                replace(first, returncode=-signal.SIGSEGV),
                replace(first, returncode=2),
                replace(first, limit='timeout'),
                replace(first, leftover_processes=True),
            ):
                with (
                    self.subTest(name=name, status=second.returncode, limit=second.limit,
                                 leftovers=second.leftover_processes),
                    tempfile.TemporaryDirectory() as folder,
                    patch.object(smoke, 'ORDINARY_CASES', (name, 'wildcard-class')),
                    patch.object(smoke.conformance, 'execute', side_effect=(first, second)) as execute,
                ):
                    root = Path(folder)
                    reference = root / 'make'
                    with self.assertRaisesRegex(smoke.oracle.OracleError, f'{name}: abnormal second GNU run'):
                        smoke.cases(root, reference, root / 'rmake', root / 'cc')
                    self.assertEqual([(call.args[0].id, *call.args[1:]) for call in execute.call_args_list],
                                     [(name, root / 'ordinary', reference)] * 2)


class MuslNativeModelsTests(unittest.TestCase):
    def test_pruned_reload_models_have_separate_musl_lifetimes(self):
        previous = (
            'native-setup-result-negative-one',
            'native-setup-result-negative-one-optional-explicit-and-repeat',
        )
        pruned = ('phony', 'double-colon', 'admitted-control', 'mixed')
        models = smoke.native_smoke_models()
        self.assertEqual([model.id for model in models], [
            *previous, *('native-pruned-remake-reload-' + name for name in pruned), 'native-raw-byte-result',
        ])
        shared = {model.id: model for model in smoke.native_modules.models()}
        self.assertEqual(models[-1], shared['native-raw-byte-result'])
        self.assertIn(b'raw\xff,tail', models[-1].files['Makefile'])
        self.assertEqual(bytes.fromhex(models[-1].expected['stdout_hex']),
                         b'RESULT=[argc=2[raw\xff][tail]]\nLOADED=[probe_api.so]\n')
        for model in models[:-1]:
            with self.subTest(model=model.id):
                original = shared[model.id]
                if model.id in previous:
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


class MuslProjectReportsTests(unittest.TestCase):
    def test_requested_projects_share_verified_pair_and_contribute_to_acceptance(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'oracle').mkdir()
            reference = root / 'oracle/bin/make'
            candidate = root / 'target/release/rmake'
            reports = root / 'reports'
            xxhash = reports / 'xxhash.json'
            lua = reports / 'lua.json'
            summary = reports / 'profile.json'
            variables = {'MAKE_HOST': smoke.MAKE_HOST, '.INCLUDE_DIRS': ''}
            profile = {'observed': {'variables': variables}}

            with (
                patch.object(smoke, 'build_sysroot', return_value=(root / 'loader', root / 'cc', {})),
                patch.object(smoke, 'build_ucontext', return_value=(root / 'context', {})),
                patch.object(smoke, 'build_reference', return_value=reference),
                patch.object(smoke, 'build_candidate', return_value=candidate),
                patch.object(smoke, 'observe_runtime', return_value={}),
                patch.object(smoke, 'cases', side_effect=lambda *_: {'passed': True}),
                patch.object(smoke.oracle, 'clean_environment', return_value={}),
                patch.object(smoke.oracle, 'load_config', return_value={}),
                patch.object(smoke.oracle, 'checked_run', return_value='tool'),
                patch.object(smoke.oracle, 'create_profile', return_value=profile),
                patch.object(smoke.oracle, 'verify') as verify,
                patch.object(smoke.oracle, 'probe_variables', return_value=variables),
                patch.object(smoke.oracle, 'sha256_file', return_value='rmake-digest'),
                patch.object(smoke.integration, 'main', side_effect=(0, 1, 0)) as integration,
            ):
                self.assertFalse(smoke.run(root, summary, 'revision', xxhash_report=xxhash,
                                           lua_report=lua))
                first_case, second_case = integration.call_args_list
                for call, name, destination in (
                    (first_case, 'xxhash-0.8.3', xxhash),
                    (second_case, 'lua-5.4.9', lua),
                ):
                    self.assertEqual(call.args[0], [
                        '--case', name, '--oracle', str(reference), '--candidate', str(candidate),
                        '--cache', str(root / 'integration-cache'), '--report', str(destination),
                    ])
                    self.assertIs(call.kwargs['verify_reference'].func, verify)
                self.assertIs(first_case.kwargs['verify_reference'],
                              second_case.kwargs['verify_reference'])
                self.assertEqual(json.loads(summary.read_text())['cases'], {
                    'passed': False,
                    'xxhash': {'report': str(xxhash), 'passed': True},
                    'lua': {'report': str(lua), 'passed': False},
                })

                self.assertTrue(smoke.run(root, summary, 'revision', xxhash_report=xxhash))
                self.assertEqual(json.loads(summary.read_text())['cases'], {
                    'passed': True,
                    'xxhash': {'report': str(xxhash), 'passed': True},
                })
                self.assertEqual(integration.call_count, 3)

    def test_cli_routes_lua_to_a_distinct_report(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            summary = root / 'profile.json'
            xxhash = root / 'xxhash.json'
            lua = root / 'lua.json'
            argv = ['musl_smoke.py', '--report', str(summary), '--xxhash-report', str(xxhash)]
            with (
                patch.object(smoke.platform, 'system', return_value='Linux'),
                patch.object(smoke.platform, 'machine', return_value='x86_64'),
                patch.object(smoke, 'run', return_value=True) as run,
            ):
                with patch.object(sys, 'argv', [*argv, '--lua-report', str(lua)]):
                    self.assertEqual(smoke.main(), 0)
                self.assertEqual(run.call_args.kwargs, {'xxhash_report': xxhash, 'lua_report': lua})

                for conflict in (summary, xxhash):
                    with patch.object(sys, 'argv', [*argv, '--lua-report', str(conflict)]), \
                         redirect_stderr(io.StringIO()) as stderr, \
                         self.assertRaises(SystemExit) as error:
                        smoke.main()
                    self.assertEqual(error.exception.code, 2)
                    self.assertIn('--lua-report must differ', stderr.getvalue())
                self.assertEqual(run.call_count, 1)


if __name__ == '__main__':
    unittest.main()
