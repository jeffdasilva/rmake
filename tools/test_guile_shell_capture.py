# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import guile_shell_capture as gate


class CaptureWaitTests(unittest.TestCase):
    def setUp(self):
        proc = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(gate, 'PROC', proc))
        self.parent = proc / '111'
        self.thread = self.parent / 'task/111'
        self.shell = proc / '222'
        self.pipe = 'pipe:[333]'
        self.thread.mkdir(parents=True)
        (self.parent / 'fd').mkdir()
        (self.shell / 'fd').mkdir(parents=True)
        (self.parent / 'fd/6').symlink_to(self.pipe)
        (self.parent / 'fd/8').symlink_to('pipe:[999]')
        (self.shell / 'fd/1').symlink_to(self.pipe)
        (self.shell / 'cmdline').write_bytes(b'/bin/sh\0capture.sh\0')
        (self.shell / 'stat').write_text('222 (sh) S 111 ' + '0 ' * 17 + '123\n')
        (self.thread / 'stat').write_text('111 (make) S 1\n')
        (self.thread / 'children').write_text('222\n')

    def test_reference_read_matches_the_child_stdout_pipe_on_both_architectures(self):
        for machine, call in [('x86_64', '0'), ('aarch64', '63')]:
            with self.subTest(machine=machine):
                (self.thread / 'syscall').write_text(f'{call} 0x6 0x9 0x1 0x0 0x0 0x0 0x0 0x0\n')
                witness = gate.capture_wait(111, machine=machine, reference=True, nested=False)
                self.assertEqual((witness['thread'], witness['child_start'], witness['pipe']), (111, 123, self.pipe))
                (self.thread / 'syscall').write_text(f'{call} 0x8 0x9 0x1 0x0 0x0 0x0 0x0 0x0\n')
                self.assertIsNone(gate.capture_wait(111, machine=machine, reference=True, nested=False))

    def test_poll_abi_and_timeout_are_checked(self):
        for machine, call, nfds, timeout, waiting in [
            ('x86_64', '7', '0x1', '0x14', True),
            ('x86_64', '7', '0x1', '0xffffffffffffffff', True),
            ('x86_64', '271', '0x1', '0x100000000', True),
            ('x86_64', '7', '0x1', '0x0', False),
            ('aarch64', '73', '0x1', '0x100000000', True),
            ('aarch64', '73', '0x1', '0x0', True),
            ('aarch64', '73', '0x0', '0x100000000', False),
            ('aarch64', '73', '0x0', '0x0', False),
            ('aarch64', '7', '0x1', '0x14', False),
        ]:
            with self.subTest(machine=machine, call=call, nfds=nfds, timeout=timeout):
                (self.thread / 'syscall').write_text(f'{call} 0x9 {nfds} {timeout} 0x0 0x0 0x0 0x0 0x0\n')
                self.assertEqual(gate.capture_wait(111, machine=machine, reference=False, nested=False) is not None,
                                 waiting)
        (self.thread / 'syscall').write_text('73 0x9 0x1 0x0 0x0 0x0 0x0 0x0 0x0\n')
        (self.thread / 'stat').write_text('111 (make) R 1\n')
        self.assertIsNone(gate.capture_wait(111, machine='aarch64', reference=False, nested=False))
        (self.thread / 'stat').write_text('111 (make) S 1\n')
        (self.parent / 'fd/6').unlink()
        self.assertIsNone(gate.capture_wait(111, machine='aarch64', reference=False, nested=False))

    def test_nested_gnu_wait_belongs_to_the_worker_thread_and_inner_shell(self):
        worker = self.parent / 'task/112'
        worker.mkdir()
        (worker / 'stat').write_text('112 (guile worker) S 1\n')
        (worker / 'syscall').write_text('63 0x6 0x9 0x1 0x0 0x0 0x0 0x0 0x0\n')
        (worker / 'children').write_text('222\n')
        self.assertIsNone(gate.capture_wait(111, machine='aarch64', reference=True, nested=True))
        (self.shell / 'cmdline').write_bytes(b'/bin/sh\0capture.sh\0inner\0')
        witness = gate.capture_wait(111, machine='aarch64', reference=True, nested=True)
        self.assertEqual((witness['thread'], witness['child'], witness['pipe']), (112, 222, self.pipe))


class CaptureCampaignTests(unittest.TestCase):
    def test_reference_failures_are_published_before_any_more_executions(self):
        first = gate.h.Observation(b'', b'', 0, None, {}, False)
        for status, limit, leftover, run in [(2, None, False, 1), (-11, None, False, 2),
                                             (0, 'timeout', False, 1), (0, None, True, 1)]:
            with self.subTest(status=status, limit=limit, leftover=leftover, run=run):
                fault = gate.h.Observation(b'raw\xff', b'diagnostic\xfe', status, limit, {}, leftover)
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    profile = root / 'profile.json'
                    profile.write_text('{}\n')
                    report = root / 'report.json'
                    candidate = root / 'candidate'
                    candidate.touch()
                    values = {'binary': {'path': str(root / 'reference')},
                              'environment': dict.fromkeys(gate.g.ENVIRONMENT, '')}
                    observations = [first, fault] if run == 2 else [fault]
                    with (
                        patch.object(gate.g, 'read_profile', return_value=values),
                        patch.object(gate.h, 'executable_identity', return_value={}),
                        patch.object(gate.h, 'reset_workspace'),
                        patch.object(gate.h, 'snapshot', return_value={}),
                        patch.object(gate.h, 'execute', side_effect=observations) as execute,
                        redirect_stderr(io.StringIO()) as diagnostics,
                    ):
                        status_code = gate.main(['--profile', str(profile), '--candidate', str(candidate),
                                                 '--report', str(report), '--case', 'reader-expand',
                                                 '--case', 'reader-two-workers'])
                    self.assertEqual(status_code, 1)
                    self.assertEqual(execute.call_count, run)
                    self.assertIn(f'GNU run {run} process failure retained', diagnostics.getvalue())
                    saved = json.loads(report.read_bytes())
                self.assertEqual(saved['passed'], 0)
                self.assertEqual(saved['selected_cases'], ['reader-expand', 'reader-two-workers'])
                result, = saved['results']
                last = result['runs'][-1]
                self.assertEqual(len(result['runs']), run)
                self.assertEqual(bytes.fromhex(last['stdout']), fault.stdout)
                self.assertEqual(bytes.fromhex(last['stderr']), fault.stderr)
                self.assertEqual((last['status'], last['limit'], last['leftover']), (status, limit, leftover))
