# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Mock launches for the guarded descriptor spool runner."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import resource_fd_spool as spool


CASES = ('spool-separate-roomy', 'spool-fd6-separate-identity', 'spool-fd5-shared-identity')


class ResourceFdSpoolTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        self.gnu, self.candidate = root / 'gnu', root / 'rmake'
        self.gnu.write_bytes(b'mock GNU')
        self.candidate.write_bytes(b'mock rmake')
        self.report = root / 'report.json'
        models = json.loads(spool.MODELS.read_bytes())['models']
        self.models = {model['nofile']: model for model in models if model['id'] in CASES}
        self.args = ['--oracle', str(self.gnu), '--candidate', str(self.candidate),
                     '--report', str(self.report)]
        for case in CASES:
            self.args.extend(('--case', case))

    def compare(self, fail_at=None, *, override=None, extra_file=False, snapshot_error=False, guarded=True):
        launches = []

        def capture(command, cwd, env, timeout, *, merged=False):
            if command[0] == '/mock/cc':
                Path(command[command.index('-o') + 1]).write_bytes(b'mock identity witness')
                return b'', b'', 0, None, False
            self.assertEqual(command[0], '/usr/bin/prlimit')
            nofile = int(command[1].split('=')[1].split(':')[0])
            model = self.models[nofile]
            self.assertEqual(command[1], f'--nofile={nofile}:{nofile}')
            self.assertEqual(command[4:], model['args'])
            self.assertEqual(merged, model['merged'])
            self.assertEqual(timeout, 6)
            launches.append((model['id'], Path(command[3]).readlink()))
            (cwd / 'goal').touch()
            if len(launches) == fail_at:
                if extra_file:
                    (cwd / 'unexpected').touch()
                if override is not None:
                    return override
            return model['stdout'].encode(), model['stderr'].encode(), 0, None, False

        snapshot = spool.h.snapshot

        def snapshot_with_error(roots):
            if snapshot_error and len(launches) == fail_at:
                raise spool.h.HarnessError('filesystem observation exceeded entry limit')
            return snapshot(roots)

        args = self.args + (['--stop-on-unexpected-gnu'] if guarded else [])
        with (patch.object(spool.oracle, 'verify', return_value={'profile_id': 'mock-native'}),
              patch.object(spool.shutil, 'which', return_value='/mock/cc'),
              patch.object(spool.h, 'capture', side_effect=capture),
              patch.object(spool.h, 'snapshot', side_effect=snapshot_with_error),
              redirect_stdout(io.StringIO())):
            status = spool.main(args)
        return status, json.loads(self.report.read_bytes()), launches

    def test_guarded_roster_qualifies_complete_observations(self):
        status, report, launches = self.compare()
        self.assertEqual(status, 0)
        self.assertEqual(report['totals'], {'cases': 3, 'gnu2': 3, 'pass': 3, 'fail': 0})
        self.assertEqual(launches, [(case, engine) for case in CASES
                                    for engine in (self.gnu, self.gnu, self.candidate)])
        self.assertEqual([record['compilation'] is not None for record in report['records']], [False, True, True])

    def test_unexpected_gnu_stops_before_next_launch_and_retains_raw(self):
        failures = ((-11, None, False), (127, None, False), (0, 'timeout', False), (0, None, True))
        for ordinal in (1, 2):
            for fault in failures:
                with self.subTest(ordinal=ordinal, fault=fault):
                    observed = (b'raw\x80', b'err\x81', *fault)
                    status, report, launches = self.compare(ordinal, override=observed)
                    self.assertEqual((status, len(launches), report['passed']), (2, ordinal, False))
                    [record] = report['records']
                    self.assertEqual(record['unexpected_gnu'], ordinal)
                    self.assertFalse(record['gnu2_qualified'])
                    self.assertEqual(len(record['observations']), ordinal)
                    raw = record['observations'][-1]
                    self.assertEqual((raw['stdout_hex'], raw['stderr_hex']), ('72617780', '65727281'))
                    self.assertEqual((raw['status'], raw['bound'], raw['leftovers']), fault)
                    self.assertEqual(raw['filesystem'], raw['expected_filesystem'])

    def test_unexpected_reference_filesystem_stops_with_streams(self):
        for kwargs in ({'extra_file': True}, {'snapshot_error': True}):
            with self.subTest(kwargs=kwargs):
                status, report, launches = self.compare(1, **kwargs)
                self.assertEqual((status, len(launches)), (2, 1))
                [record] = report['records']
                [raw] = record['observations']
                self.assertEqual(bytes.fromhex(raw['stdout_hex']), b'recipe\n')
                if kwargs == {'extra_file': True}:
                    self.assertIn('work/unexpected', raw['filesystem'])
                else:
                    self.assertEqual(raw['observation_error'], 'filesystem observation exceeded entry limit')

    def test_candidate_and_unguarded_mismatches_still_compare_later_cases(self):
        for ordinal, guarded in ((3, True), (1, False)):
            with self.subTest(ordinal=ordinal, guarded=guarded):
                status, report, launches = self.compare(ordinal, override=(b'wrong', b'', 0, None, False),
                                                        guarded=guarded)
                self.assertEqual((status, len(launches), report['totals']['fail']), (1, 9, 1))
                self.assertNotIn('unexpected_gnu', report['records'][0])


if __name__ == '__main__':
    unittest.main()
