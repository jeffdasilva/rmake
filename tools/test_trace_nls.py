# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
from contextlib import redirect_stdout
from dataclasses import replace
import io
import json
from pathlib import Path
import re
import signal
import tempfile
import unittest
from unittest.mock import patch

import conformance as h
import trace_nls as gate


SELECTED_CASES = ('trace-locale-raw-generic', 'trace-locale-raw-lookalike')


class TraceNlsTests(unittest.TestCase):
    def test_native_step_uses_the_two_trace_fixtures_in_both_builds(self):
        workflow = (gate.ROOT / '.github/workflows/native-aarch64.yml').read_text()
        name = '      - name: Check localized trace output\n'
        self.assertEqual(workflow.count(name), 1)
        step = workflow.split(name, 1)[1].split('      - name:', 1)[0]
        self.assertEqual(tuple(re.findall(r'--case ([a-z-]+)', step)), SELECTED_CASES)
        self.assertIn('shell: bash', step)
        self.assertIn('for kind in debug release; do', step)
        self.assertIn('python3 tools/trace_nls.py --candidate "target/$kind/rmake"', step)
        self.assertIn('--locale-root .tools/locale-data-arm64 --stop-on-unexpected-gnu', step)
        self.assertIn('--report "artifacts/locales/aarch64-trace-$kind.json"', step)
        self.assertIn('artifacts/locales/aarch64-*.json', workflow)

    def run_mocked_gate(self, values, *, strict, expected_status=0):
        oracle = Path('/mock-gnu')
        candidate = Path('/mock-rmake')
        catalog = gate.ROOT / 'catalogs/fr/LC_MESSAGES/make.mo'
        expected = {'exit_code': expected_status, 'stdout_hex': '', 'stderr_hex': ''}
        models = [gate.Model(h.Case(Path('/fixture'), name, 'trace', 'required', (), 5,
                                    {}, expected), (), {}, {}) for name in SELECTED_CASES]
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(gate.nls, 'prepare_reference',
                         return_value=(oracle, {'profile_id': 'mock-gnu'}, catalog,
                                       {'locale': 'fr_FR.UTF-8', 'environment': {}})),
            patch.object(gate, 'models', return_value=models),
            patch.object(gate, 'prepare', return_value={}),
            patch.object(h, 'executable_identity', side_effect=lambda path: {'path': str(path)}),
            patch.object(h, 'execute', side_effect=values) as execute,
            redirect_stdout(io.StringIO()),
        ):
            report_path = Path(directory) / 'trace.json'
            args = ['--candidate', str(candidate), '--locale-root', '/mock-locale',
                    '--report', str(report_path)]
            for name in SELECTED_CASES:
                args.extend(('--case', name))
            if strict:
                args.append('--stop-on-unexpected-gnu')
            status = gate.main(args)
            report = json.loads(report_path.read_bytes())
        return status, report, [call.args[2] for call in execute.call_args_list]

    def test_opt_in_stops_on_abnormal_first_or_second_gnu_result(self):
        normal = h.Observation(b'', b'', 0, None, {})
        for abnormal in (replace(normal, returncode=2), replace(normal, returncode=-signal.SIGSEGV),
                         replace(normal, limit='timeout'), replace(normal, leftover_processes=True)):
            for values in ((abnormal,), (normal, abnormal)):
                with self.subTest(abnormal=abnormal, gnu_run=len(values)):
                    status, report, launched = self.run_mocked_gate(values, strict=True)
                    self.assertEqual(status, 1)
                    self.assertEqual(launched, [Path('/mock-gnu')] * len(values))
                    self.assertEqual(report['declared'], 4)
                    self.assertEqual(report['totals'], {'cases': 1, 'pass': 0})
                    row, = report['cases']
                    self.assertTrue(row['zero_credit'])
                    self.assertEqual(row['id'], SELECTED_CASES[0] + '-C')
                    self.assertEqual(row['observations'][-1]['returncode'], abnormal.returncode)
                    self.assertEqual(row['observations'][-1]['limit'], abnormal.limit)
                    self.assertEqual(row['observations'][-1]['leftover_processes'],
                                     abnormal.leftover_processes)

    def test_guard_uses_the_expected_status_and_applies_only_to_opted_in_gnu(self):
        normal = h.Observation(b'', b'', 0, None, {})
        positive = replace(normal, returncode=2)
        sequence = [Path('/mock-gnu'), Path('/mock-gnu'), Path('/mock-rmake')] * 4
        for strict, expected_status, values, passes in (
            (True, 2, (positive,) * 12, 4),
            (False, 0, (positive,) + (normal,) * 11, 3),
            (True, 0, (normal, normal, positive) + (normal,) * 9, 3),
        ):
            with self.subTest(strict=strict, expected_status=expected_status, passes=passes):
                status, report, launched = self.run_mocked_gate(
                    values, strict=strict, expected_status=expected_status)
                self.assertEqual(launched, sequence)
                self.assertEqual(status, int(passes != 4))
                self.assertEqual(report['totals'], {'cases': 4, 'pass': passes})
                self.assertEqual([row['id'] for row in report['cases']],
                                 [f'{name}-{lang}' for name in SELECTED_CASES for lang in ('C', 'fr')])
                self.assertTrue(all('zero_credit' not in row for row in report['cases']))


if __name__ == '__main__':
    unittest.main()
