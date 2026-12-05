# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import guile_eventfd_pressure as gate


class EventfdPressureTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.profile = self.root / 'profile.json'
        self.reference = self.root / 'reference'
        self.candidate = self.root / 'candidate'
        self.report = self.root / 'report.json'
        for path in (self.profile, self.reference, self.candidate):
            path.touch()
        values = {'binary': {'path': str(self.reference)}, 'environment': dict.fromkeys(gate.g.ENVIRONMENT, '')}
        self.enterContext(patch.object(gate.g, 'read_profile', return_value=values))
        host = SimpleNamespace(machine='aarch64', release='mock')
        self.enterContext(patch.object(gate.os, 'uname', return_value=host))
        self.rows = json.loads((gate.FIXTURES / 'models.json').read_bytes())['models']
        proc = self.root / 'proc'
        self.leader = proc / '111'
        thread = self.leader / 'task/111'
        thread.mkdir(parents=True)
        child = proc / '222'
        child.mkdir()
        (thread / 'stat').write_text('111 (make) S 1\n')
        (thread / 'children').write_text('222\n')
        (child / 'stat').write_text('222 (recipe) S 111 ' + '0 ' * 17 + '123\n')
        self.enterContext(patch.object(gate.detached, 'PROC', proc))
        self.invocations = []

    def run_gate(self, *, fault=None):
        def capture(command, work, env, _timeout, *, observe=None):
            if command[0] == '/usr/bin/cc':
                target = Path(command[command.index('-o') + 1])
                target.write_text('mock compiled fixture\n')
                target.chmod(0o755)
                return b'', b'', 0, None, False
            binary = Path(command[0]).resolve()
            model, = (row for row in self.rows if row['files']['Makefile'] == (work / 'Makefile').read_text())
            self.invocations.append((model['id'], binary))
            if fault is not None and len(self.invocations) == fault[0]:
                Path(env['PRESSURE_OBSERVER']).write_bytes(b'partial trace\xfe\n')
                return b'raw stdout\xff\n', b'raw stderr\xfe\n', *fault[1:]
            reference = binary == self.reference
            trace = model['oracle_trace' if reference else 'candidate_trace']
            if trace:
                Path(env['PRESSURE_OBSERVER']).write_text(trace)
            if model['worker']:
                for marker in (b'waiting\n', b'recipe-executed\n'):
                    (work / 'ready').write_bytes(marker)
                    timeout = '0x0' if model['id'] == 'normal-detached' else '0x100000000'
                    raw = ('260 0xffffffff 0x0 0x0 0x0 0x0 0x0 0x0 0x0' if reference else
                           f'73 0x10 0x3 {timeout} 0x0 0x0 0x0 0x0 0x0')
                    (self.leader / 'syscall').write_text(raw)
                    observe(111, b'')
                    self.assertEqual((work / 'release').is_file(), marker == b'recipe-executed\n')
            else:
                self.assertIsNone(observe)
            for name, content in model['created'].items():
                if name != 'release':
                    (work / name).write_text(content)
            return model['stdout'].encode(), model['stderr'].encode(), model['status'], None, False

        with patch.object(gate.h, 'capture', side_effect=capture):
            return gate.main(['--profile', str(self.profile), '--candidate', str(self.candidate),
                              '--report', str(self.report)])

    def test_all_three_controls_keep_the_arm_recipe_wait_and_allocation_trace(self):
        self.assertEqual(self.run_gate(), 0)
        self.assertEqual(len(self.invocations), 9)
        report = json.loads(self.report.read_bytes())
        self.assertEqual(report['host_machine'], 'aarch64')
        self.assertEqual(len(report['compilations']), 2)
        for row in report['results']:
            self.assertTrue(row['gnu2_qualified'] and row['candidate_matches'])
            _, _, candidate = row['observations']
            self.assertEqual(bytes.fromhex(candidate['trace_hex']).decode(), row['model']['candidate_trace'])
            if row['model']['worker']:
                self.assertTrue(candidate['raw_blocking_wait'].startswith('73 '))
                release, = candidate['wait_observer']['releases']
                self.assertEqual(release['ready_hex'], b'recipe-executed\n'.hex())
                self.assertEqual(release['recipe_child_pid'], 222)
            else:
                self.assertIsNone(candidate['raw_blocking_wait'])

    def test_gnu_fault_checkpoints_streams_and_trace_before_another_run(self):
        self.assertEqual(self.run_gate(fault=(2, 2, None, False)), 1)
        self.assertEqual(len(self.invocations), 2)
        report = json.loads(self.report.read_bytes())
        row, = report['results']
        self.assertFalse(row['gnu2_qualified'])
        self.assertIsNone(row['candidate_matches'])
        first, failed = row['observations']
        self.assertEqual(first['status'], 0)
        self.assertEqual(failed['status'], 2)
        self.assertEqual(bytes.fromhex(failed['stdout_hex']), b'raw stdout\xff\n')
        self.assertEqual(bytes.fromhex(failed['stderr_hex']), b'raw stderr\xfe\n')
        self.assertEqual(bytes.fromhex(failed['trace_hex']), b'partial trace\xfe\n')
