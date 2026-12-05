# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import guile_frontend as gate


class HomeCampaignTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        profile_path = self.root / 'profile.json'
        reference = self.root / 'reference'
        candidate = self.root / 'candidate'
        profile_path.write_text('{}\n')
        profile = {'binary': {'path': str(reference)}, 'environment': dict.fromkeys(gate.ENVIRONMENT, '')}
        self.models = {row['id']: row for row in json.loads((gate.DATA / 'home.json').read_bytes())['rows']}
        self.args = ['--profile', str(profile_path), '--candidate', str(candidate), '--suite', 'home']
        self.enterContext(patch.object(gate, 'read_profile', return_value=profile))
        self.enterContext(patch.object(gate, 'prepare', return_value=({}, [], True)))
        self.enterContext(patch.object(gate.h, 'executable_identity', return_value={}))
        self.enterContext(patch.object(gate.h, 'reset_workspace'))
        self.enterContext(patch.object(gate.h, 'snapshot', side_effect=lambda _: {'work/seen': {}}))

    def observe(self, case, _runtime, _binary):
        expected = self.models[case.id]['expected']
        return gate.h.Observation(expected['stdout'].encode(), expected['stderr'].encode(),
                                  expected['status'], None,
                                  {'work/seen': gate.file_fact(expected['seen'].encode())})

    def test_expected_home_fatal_runs_to_completion_with_guard_enabled(self):
        report = self.root / 'pass.json'
        with patch.object(gate.h, 'execute', side_effect=self.observe) as execute:
            self.assertEqual(gate.main([*self.args, '--report', str(report), '--stop-on-unexpected-gnu']), 0)
        self.assertEqual(execute.call_count, 9)
        retained = json.loads(report.read_bytes())
        self.assertTrue(retained['passed'])
        self.assertEqual(retained['totals'], {'cases': 3, 'pass': 3})
        fatal = retained['records'][-1]
        self.assertEqual(fatal['id'], 'home-phase-empty-fatal')
        self.assertEqual([row['returncode'] for row in fatal['observations']], [2, 2, 2])

    def test_unexpected_gnu_status_is_retained_before_another_replay(self):
        report = self.root / 'unexpected.json'
        fault = gate.h.Observation(b'output\xff', b'error\xfe', 2, None, {'work/seen': {}})
        with patch.object(gate.h, 'execute', return_value=fault) as execute:
            with self.assertRaisesRegex(gate.h.HarnessError, 'GNU run 1 returned 2, expected 0; stop without replay'):
                gate.main([*self.args, '--report', str(report), '--stop-on-unexpected-gnu'])
        execute.assert_called_once()
        self.assert_fault_record(report, fault)

    def test_signal_still_stops_without_the_opt_in(self):
        report = self.root / 'signal.json'
        fault = gate.h.Observation(b'output\xff', b'error\xfe', -11, None, {'work/seen': {}})
        with patch.object(gate.h, 'execute', return_value=fault) as execute:
            with self.assertRaisesRegex(gate.h.HarnessError, 'new bound/signal retained; stop without replay'):
                gate.main([*self.args, '--report', str(report)])
        execute.assert_called_once()
        self.assert_fault_record(report, fault)

    def assert_fault_record(self, report, fault):
        retained = json.loads(report.read_bytes())
        self.assertFalse(retained['passed'])
        record, = retained['records']
        self.assertTrue(record['zero_credit'])
        observation, = record['observations']
        self.assertEqual(observation['stdout_hex'], fault.stdout.hex())
        self.assertEqual(observation['stderr_hex'], fault.stderr.hex())
        self.assertEqual(observation['returncode'], fault.returncode)
        self.assertEqual(observation['filesystem'], fault.filesystem)
