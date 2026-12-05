# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import guile_detached as gate


class WaitWitnessTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.proc = root / 'proc'
        self.worker = self.proc / '111'
        self.thread = self.worker / 'task/111'
        self.child = self.proc / '222'
        self.work = root / 'work'
        self.enterContext(patch.object(gate, 'PROC', self.proc))
        self.thread.mkdir(parents=True)
        self.child.mkdir()
        self.work.mkdir()
        (self.work / 'ready').write_bytes(b'waiting\n')
        self.row = {'gates': [{'ready': 'ready', 'release': 'release'}]}

    def test_aarch64_wait_syscall_arguments(self):
        cases = [
            ('260 0xffffffff 0x0 0x0 0x0 0x0 0x0 0x0 0x0', gate.AARCH64_GNU, 'wait4'),
            ('260 0xffffffff 0x0 0x1 0x0 0x0 0x0 0x0 0x0', gate.AARCH64_GNU, None),
            ('95 0x0 0x0 0x1 0x4 0x0 0x0 0x0 0x0', gate.AARCH64_GNU, 'waitid'),
            ('95 0x0 0x0 0x1 0x5 0x0 0x0 0x0 0x0', gate.AARCH64_GNU, None),
            ('137 0x10 0x0 0x0 0x8 0x0 0x0 0x0 0x0', gate.AARCH64_GNU, 'rt_sigtimedwait'),
            ('137 0x10 0x0 0x1 0x8 0x0 0x0 0x0 0x0', gate.AARCH64_GNU, None),
            ('73 0x10 0x3 0x0 0x0 0x0 0x0 0x0 0x0', gate.AARCH64_RMAKE, 'ppoll'),
            ('73 0x10 0x3 0x1000 0x0 0x0 0x0 0x0 0x0', gate.AARCH64_RMAKE, 'ppoll'),
            ('73 0x10 0x0 0x0 0x0 0x0 0x0 0x0 0x0', gate.AARCH64_RMAKE, None),
            ('7 0x10 0x3 0xffffffff 0x0 0x0 0x0 0x0 0x0', gate.AARCH64_RMAKE, None),
        ]
        for raw, accepted, expected in cases:
            with self.subTest(raw=raw):
                inverse = {value: name for name, value in accepted.items()}
                self.assertEqual(gate.blocking_wait(raw, inverse, allow_timed_ppoll=True), expected)

    def test_aarch64_registers_a_sleeping_leader_and_live_recipe_child(self):
        raw = '73 0x10 0x3 0x0 0x0 0x0 0x0 0x0 0x0'
        (self.worker / 'syscall').write_text(raw)
        (self.thread / 'children').write_text('222\n')
        child_stat = '222 (sh) S 111 ' + '0 ' * 17 + '123'
        (self.child / 'stat').write_text(child_stat)
        observe, witness = gate.callback_release(self.work, gate.AARCH64_RMAKE, self.row, machine='aarch64')
        (self.thread / 'stat').write_text('111 (make) R 1\n')
        observe(111, b'')
        self.assertFalse(witness['releases'])
        thread_stat = '111 (make) S 1'
        (self.thread / 'stat').write_text(thread_stat)
        (self.child / 'stat').write_text(child_stat.replace('S 111', 'Z 111'))
        observe(111, b'')
        self.assertFalse(witness['releases'])
        (self.child / 'stat').write_text(child_stat)
        observe(111, b'')
        release, = witness['releases']
        self.assertEqual(release['observed_thread_tid'], 111)
        self.assertEqual(release['raw_thread_stat'], thread_stat)
        self.assertEqual(release['recipe_child_pid'], 222)
        self.assertEqual(release['raw_recipe_child_stat'], child_stat)
        self.assertEqual(release['raw_proc_syscall'], raw)
        self.assertEqual((self.work / 'release').read_bytes(), b'go\n')

    def test_x86_keeps_legacy_release_conditions_and_fields(self):
        calls = {'poll': 7, 'ppoll': 271}
        raw_poll = '7 0x10 0x3 0x0 0x0 0x0 0x0 0x0 0x0'
        raw_ppoll = '271 0x10 0x3 0x1000 0x0 0x0 0x0 0x0 0x0'
        observe, witness = gate.callback_release(self.work, calls, self.row, machine='x86_64')
        for raw in (raw_poll, raw_ppoll):
            (self.worker / 'syscall').write_text(raw)
            observe(111, b'')
            self.assertFalse(witness['releases'])
        raw = raw_poll.replace('0x3 0x0', '0x3 0xffffffff')
        (self.worker / 'syscall').write_text(raw)
        observe(111, b'')
        self.assertEqual(witness['releases'], [{'observed_leading_pid': 111, 'syscall': 'poll',
                                               'raw_proc_syscall': raw, 'ready_hex': b'waiting\n'.hex(),
                                               'gate': self.row['gates'][0]}])


class DetachedCampaignTests(unittest.TestCase):
    def test_actual_gnu_fault_is_retained_before_any_more_runs(self):
        first = (b'', b'', 0, None, False)
        for status, limit, leftover, run in [(2, None, False, 1), (-11, None, False, 2),
                                             (0, 'timeout', False, 1), (0, None, True, 1)]:
            with self.subTest(status=status, limit=limit, leftover=leftover, run=run):
                fault = (b'raw\xff', b'diagnostic\xfe', status, limit, leftover)
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    profile = root / 'profile.json'
                    profile.write_text('{}\n')
                    report = root / 'report.json'
                    values = {'binary': {'path': str(root / 'reference')},
                              'environment': dict.fromkeys(gate.g.ENVIRONMENT, '')}
                    observations = [first, fault] if run == 2 else [fault]
                    with (
                        patch.object(gate.os, 'uname', return_value=SimpleNamespace(machine='aarch64', release='mock')),
                        patch.object(gate.g, 'read_profile', return_value=values),
                        patch.object(gate.h, 'executable_identity', return_value={}),
                        patch.object(gate.h, 'reset_workspace'),
                        patch.object(gate.h, 'snapshot', side_effect=lambda _: {'work/seen': {}}),
                        patch.object(gate.h, 'capture', side_effect=observations) as capture,
                    ):
                        code = gate.main(['--profile', str(profile), '--candidate', str(root / 'candidate'),
                                          '--report', str(report), '--case', 'scheme-child-wait',
                                          '--case', 'expand-child-wait'])
                    self.assertEqual(code, 1)
                    self.assertEqual(capture.call_count, run)
                    saved = json.loads(report.read_bytes())
                self.assertFalse(saved['passed'])
                self.assertEqual(saved['host_machine'], 'aarch64')
                result, = saved['rows']
                self.assertEqual(result['case'], 'scheme-child-wait')
                self.assertEqual(len(result['runs']), run)
                last = result['runs'][-1]
                self.assertEqual(bytes.fromhex(last['stdout_hex']), fault[0])
                self.assertEqual(bytes.fromhex(last['stderr_hex']), fault[1])
                self.assertEqual((last['returncode'], last['limit'], last['leftover_processes']), fault[2:])
