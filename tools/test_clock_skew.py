# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Candidate-free tests for guarded clock comparisons."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch

import clock_skew as clock


SYMLINK_CASES = (
    'symlink-target-link-before-epoch',
    'symlink-target-referent-before-epoch',
)


class ClockSkewTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        raw = tomllib.loads((clock.FIXTURE / 'models.toml').read_text())['cases']
        self.models = [next(model for model in raw if model['id'] == name) for name in SYMLINK_CASES]
        self.identities = {'oracle': {'path': '/unused/gnu'}, 'candidate': {'path': '/unused/rmake'}}
        compiler = patch.object(clock.subprocess, 'run')
        compiler.start()
        self.addCleanup(compiler.stop)

    def capture(self):
        return self.models[0]['output'].encode(), b'', 0, None, False

    def compare(self, results, *, guarded=True):
        with patch.object(clock.harness, 'capture', side_effect=results) as capture, redirect_stdout(io.StringIO()):
            report = clock.check(self.models, self.identities, self.root / 'artifacts',
                                 stop_on_unexpected_gnu=guarded)
        return report, capture.call_count

    def test_guarded_triplets_record_distinct_link_and_referent_clocks_before_each_run(self):
        report, launches = self.compare([self.capture()] * 6)
        self.assertEqual(launches, 6)
        self.assertEqual((report['passed'], report['failed']), (2, 0))
        for case, pre_epoch in zip(report['cases'], ('all', 'referent')):
            self.assertEqual(list(case['observations']), ['gnu-1', 'gnu-2', 'candidate'])
            for run in case['observations'].values():
                self.assertTrue(run['capture_started'])
                self.assertEqual(run['input_mtime_ns'], run['expected_mtime_ns'])
                self.assertEqual(run['final_input_mtime_ns'], run['expected_mtime_ns'])
                self.assertEqual(set(run['input_mtime_ns']), {'Makefile', 'referent', 'input', 'all'})
                self.assertEqual(run['input_mtime_ns'][pre_epoch], -1500000000)
                self.assertEqual(bytes.fromhex(run['stdout_hex']), self.capture()[0])
                self.assertEqual(run['filesystem']['work/all']['target'], 'referent')
                self.assertEqual(run['filesystem'], run['expected_filesystem'])

    def test_clock_drift_stops_before_capture(self):
        reset = clock.harness.reset_workspace

        def drift(case, root, executable):
            reset(case, root, executable)
            bad_time = clock.EPOCH_NS - 7
            os.utime(root / 'work/input', ns=(bad_time, bad_time))

        with patch.object(clock.harness, 'reset_workspace', side_effect=drift):
            report, launches = self.compare([])
        self.assertEqual(launches, 0)
        [case] = report['cases']
        self.assertEqual(case['observation_error'], 'gnu-1')
        run = case['observations']['gnu-1']
        self.assertFalse(run['capture_started'])
        self.assertEqual(run['expected_mtime_ns']['input'], clock.EPOCH_NS)
        self.assertEqual(run['input_mtime_ns']['input'], clock.EPOCH_NS - 7)

    def test_stops_after_first_unexpected_reference_result(self):
        out, err, status, limit, leftovers = self.capture()
        failures = (
            (b'wrong\x80', err, status, limit, leftovers),
            (out, b'unexpected stderr', status, limit, leftovers),
            (out, err, -11, limit, leftovers),
            (out, err, status, 'timeout', leftovers),
            (out, err, status, limit, True),
        )
        for number in (1, 2):
            for failure in failures:
                with self.subTest(number=number, failure=failure):
                    report, launches = self.compare([self.capture()] * (number - 1) + [failure])
                    self.assertEqual(launches, number)
                    [case] = report['cases']
                    self.assertEqual(case['unexpected_gnu'], {'run': number})
                    self.assertEqual(len(case['observations']), number)
                    raw = case['observations'][f'gnu-{number}']
                    self.assertEqual((bytes.fromhex(raw['stdout_hex']), bytes.fromhex(raw['stderr_hex']),
                                      raw['returncode'], raw['limit'], raw['leftover_processes']), failure)

    def test_filesystem_effect_stops_before_the_next_engine(self):
        def alter_files(argv, work, environment, timeout, *, merged):
            self.assertEqual(work.name, 'work')
            (work / 'seen').write_bytes(b'extra')
            return self.capture()

        for number in (1, 2):
            with (
                self.subTest(number=number),
                patch.object(clock.harness, 'capture') as capture,
                redirect_stdout(io.StringIO()),
            ):
                capture.side_effect = lambda *args, **kwargs: (
                    alter_files(*args, **kwargs) if capture.call_count == number else self.capture()
                )
                report = clock.check(self.models, self.identities, self.root / 'artifacts', stop_on_unexpected_gnu=True)
                [case] = report['cases']
                self.assertEqual(capture.call_count, number)
                self.assertEqual(case['unexpected_gnu'], {'run': number})
                label = f'gnu-{number}'
                self.assertIn(f'{label}: filesystem changed in a model with no recipe effects', case['errors'])
                self.assertNotIn('work/seen', case['observations'][label]['expected_filesystem'])
                self.assertIn('work/seen', case['observations'][label]['filesystem'])
                if number == 2:
                    self.assertIn('gnu-2: filesystem', case['errors'])

    def test_default_mode_keeps_one_reference_and_original_report(self):
        report, launches = self.compare([self.capture()] * 4, guarded=False)
        self.assertEqual(launches, 4)
        self.assertEqual(report['cases'], [{'case': name, 'errors': []} for name in SYMLINK_CASES])

    def test_rebuilt_target_checks_both_physical_clocks_in_each_mode(self):
        models = tomllib.loads((clock.FIXTURE / 'models.toml').read_text())['cases']
        [model] = [row for row in models if row['id'] == 'regular-target-rebuilt-before-epoch']
        self.models = [model]
        for guarded, unchanged_run, expected_launches in (
            (False, None, 2), (True, None, 3),
            (False, 2, 2), (True, 1, 1),
        ):
            with (
                self.subTest(guarded=guarded, unchanged_run=unchanged_run),
                patch.object(clock.harness, 'capture') as capture,
                redirect_stdout(io.StringIO()),
            ):
                def rebuild(argv, work, environment, timeout, *, merged):
                    if capture.call_count != unchanged_run:
                        clock.stamp(work / 'all', model['final_mtimes']['all'])
                    return self.capture()

                capture.side_effect = rebuild
                report = clock.check(self.models, self.identities, self.root / 'artifacts',
                                     stop_on_unexpected_gnu=guarded)
                self.assertEqual(capture.call_count, expected_launches)
                [case] = report['cases']
                self.assertEqual(bool(case['errors']), unchanged_run is not None)
                if guarded:
                    first = case['observations']['gnu-1']
                    self.assertEqual(first['input_mtime_ns']['all'], -1500000000)
                    self.assertEqual(first['expected_final_mtime_ns']['all'], -2750000000)
                    self.assertEqual(first['final_input_mtime_ns']['all'],
                                     -1500000000 if unchanged_run else -2750000000)
                    if unchanged_run:
                        self.assertEqual(case['unexpected_gnu'], {'run': 1})

    def test_link_or_referent_mtime_change_is_detected_without_a_content_change(self):
        for name in ('all', 'referent'):
            def change_time(argv, work, environment, timeout, *, merged):
                clock.stamp(work / name, 0)
                return self.capture()

            with (
                self.subTest(name=name),
                patch.object(clock.harness, 'capture', side_effect=change_time) as capture,
                redirect_stdout(io.StringIO()),
            ):
                report = clock.check(self.models, self.identities, self.root / 'artifacts', stop_on_unexpected_gnu=True)
                [case] = report['cases']
                self.assertEqual(capture.call_count, 1)
                self.assertEqual(case['unexpected_gnu'], {'run': 1})
                self.assertIn('gnu-1: input timestamps changed in a model with no recipe effects', case['errors'])
                run = case['observations']['gnu-1']
                self.assertEqual(run['filesystem'], run['expected_filesystem'])
                self.assertEqual(run['final_input_mtime_ns'][name], clock.EPOCH_NS)
                self.assertNotEqual(run['input_mtime_ns'][name], clock.EPOCH_NS)

    def test_keeps_completed_observations_if_a_later_fixture_cannot_be_prepared(self):
        materialize = clock.materialize

        def fail_second(model, directory, preload):
            if model['id'] == SYMLINK_CASES[1]:
                raise OSError('fixture preparation failed')
            return materialize(model, directory, preload)

        with patch.object(clock, 'materialize', side_effect=fail_second):
            report, launches = self.compare([self.capture()] * 3)
        self.assertEqual(launches, 3)
        passed, failed = report['cases']
        self.assertEqual(list(passed['observations']), ['gnu-1', 'gnu-2', 'candidate'])
        self.assertEqual(failed['observation_error'], 'fixture')
        self.assertEqual(failed['observations'], {})

    def test_cli_writes_stopped_observations_before_returning_guard_status(self):
        destination = self.root / 'guarded.json'
        bad = (b'unexpected', b'', -11, None, False)
        with (
            patch.object(clock.harness, 'capture', return_value=bad) as capture,
            patch.object(clock.harness, 'executable_identity', side_effect=[
                self.identities['oracle'], self.identities['candidate']
            ]),
            patch.object(clock.oracle, 'verify', return_value={'profile_id': 'test'}),
            redirect_stdout(io.StringIO()),
        ):
            status = clock.main(['--candidate', '/unused/rmake', '--stop-on-unexpected-gnu',
                                 '--case', SYMLINK_CASES[0], '--case', SYMLINK_CASES[1],
                                 '--report', str(destination)])
        self.assertEqual(status, 2)
        self.assertEqual(capture.call_count, 1)
        [case] = json.loads(destination.read_text())['cases']
        self.assertEqual(case['case'], SYMLINK_CASES[0])
        self.assertEqual(case['observations']['gnu-1']['returncode'], -11)
        with patch.object(clock.oracle, 'verify') as verify, redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            clock.main(['--candidate', '/unused/rmake', '--stop-on-unexpected-gnu'])
        verify.assert_not_called()
