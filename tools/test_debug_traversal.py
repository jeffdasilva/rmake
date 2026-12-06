# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import debug_traversal as debug


class DebugTraversalTests(unittest.TestCase):
    def test_guard_retains_the_first_unexpected_gnu_observation(self):
        models = list(debug.default_makefile_models())
        passed = {'status': 0, 'stdout_hex': 'ff', 'errors': []}
        bad = {'status': -9, 'limit': 'timeout', 'errors': ['status or containment']}
        for previous, failure in (([], bad), ([passed], bad), ([passed], {**passed, 'stdout_hex': '80'})):
            with (
                self.subTest(previous=previous, failure=failure),
                tempfile.TemporaryDirectory() as folder,
                patch.object(debug, 'observe', side_effect=[*previous, failure]) as observe,
                redirect_stdout(io.StringIO()),
            ):
                rows = debug.run_models(models, Path('/gnu'), Path('/candidate'), Path(folder), None,
                                        stop_on_unexpected_gnu=True)
                self.assertEqual(rows, [{'id': models[0].id, 'pass': False,
                                         'observations': [*previous, failure],
                                         'unexpected_gnu': {'run': len(previous) + 1}}])
                self.assertEqual([call.args[1] for call in observe.call_args_list],
                                 [Path('/gnu')] * (len(previous) + 1))

    def test_multi_case_cli_accepts_authored_status_two_and_saves_a_failed_repeat(self):
        missing = {'status': 2, 'errors': []}
        preload = {'status': 0, 'stdout_hex': '01', 'errors': []}
        different = {**preload, 'stdout_hex': '02'}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            report = root / 'report.json'
            candidate = root / 'candidate'
            candidate.touch()
            arguments = ['debug_traversal', '--candidate', str(candidate), '--report', str(report),
                         '--case', 'default-makefile-missing', '--case', 'default-makefile-preload-goal',
                         '--stop-on-unexpected-gnu']
            with (
                patch.object(debug.oracle, 'verify', return_value={'profile_id': 'pinned'}),
                patch.object(debug, 'observe', side_effect=[missing] * 3 + [preload, different]) as observe,
                patch.object(debug.os, 'umask', return_value=0o022),
                patch('sys.argv', arguments),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(debug.main(), 2)
            results = json.loads(report.read_text())['results']
            self.assertEqual([row['id'] for row in results], ['default-makefile-missing', 'default-makefile-preload-goal'])
            self.assertTrue(results[0]['pass'])
            self.assertEqual(results[0]['observations'], [missing] * 3)
            self.assertEqual(results[1]['observations'], [preload, different])
            self.assertEqual(results[1]['unexpected_gnu'], {'run': 2})
            self.assertEqual([call.args[1] == candidate for call in observe.call_args_list],
                             [False, False, True, False, False])


if __name__ == '__main__':
    unittest.main()
