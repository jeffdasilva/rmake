# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import guile_detached_parallel as gate
from guile_detached_parallel import wait_kind


class ParallelWaitWitnessTests(unittest.TestCase):
    def test_wait4_rejects_nonblocking_option(self):
        prefix = '61 0xffffffff 0x0 '
        suffix = ' 0x0 0x0 0x0 0x0 0x0'
        self.assertEqual(wait_kind(prefix + '0x0' + suffix, 'fifo', [3], True), 'wait4')
        self.assertIsNone(wait_kind(prefix + '0x1' + suffix, 'fifo', [3], True))

    def test_poll_rejects_zero_timeout_and_unrelated_syscalls(self):
        prefix = '7 0x1 0x4 '
        suffix = ' 0x0 0x0 0x0 0x0 0x0'
        self.assertEqual(wait_kind(prefix + '0xffffffff' + suffix, 'pipe', [3], False), 'poll')
        self.assertIsNone(wait_kind(prefix + '0x0' + suffix, 'pipe', [3], False))
        self.assertIsNone(wait_kind('7 0x1 0x0 0xffffffff' + suffix, 'pipe', [3], False))
        self.assertIsNone(wait_kind('running', 'pipe', [3], False))

    def test_token_read_requires_actual_live_reader(self):
        arguments = ' 0x1 0x1 0x0 0x0 0x0 0x0 0x0'
        self.assertEqual(wait_kind('0 0x3' + arguments, 'pipe', [3], True), 'pipe-token-read')
        self.assertIsNone(wait_kind('0 0x4' + arguments, 'pipe', [3], True))

    def test_aarch64_accepts_only_blocking_child_waits_and_owned_poll(self):
        cases = [
            ('260 0xffffffff 0x0 0x0 0x0 0x0 0x0', True, 'wait4'),
            ('260 0xffffffff 0x0 0x1 0x0 0x0 0x0', True, None),
            ('95 0x0 0x0 0x1 0x4 0x0 0x0', True, 'waitid'),
            ('95 0x0 0x0 0x1 0x5 0x0 0x0', True, None),
            ('137 0x10 0x0 0x0 0x8 0x0 0x0', True, None),
            ('73 0x10 0x4 0x0 0x0 0x0 0x0', False, 'ppoll'),
            ('73 0x10 0x4 0x100000 0x0 0x0 0x0', False, 'ppoll'),
            ('73 0x10 0x1 0x0 0x0 0x0 0x0', False, None),
            ('73 0x0 0x4 0x0 0x0 0x0 0x0', False, None),
            ('7 0x10 0x4 0xffffffff 0x0 0x0 0x0', False, None),
        ]
        for raw, oracle, wanted in cases:
            with self.subTest(raw=raw):
                self.assertEqual(wait_kind(raw + ' 0x0 0x0', 'pipe', [3], oracle, machine='aarch64'), wanted)

    def test_release_requires_sleeping_leader_both_workers_and_transport(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            proc = root / 'proc'
            leader = proc / '111'
            thread = leader / 'task/111'
            thread.mkdir(parents=True)
            work = root / 'work'
            work.mkdir()
            (work / 'transport.auth').write_bytes(b'--jobserver-auth=5,6\n')
            (work / 'alpha.ready').write_bytes(b'alpha\n')
            (work / 'beta.ready').write_bytes(b'beta\n')
            raw = '73 0x10 0x4 0x0 0x0 0x0 0x0 0x0 0x0'
            (leader / 'syscall').write_text(raw)
            for pid, role in ((222, 'alpha'), (223, 'beta')):
                child = proc / str(pid)
                child.mkdir()
                (child / 'cmdline').write_bytes(f'/usr/bin/python3\0worker.py\0{role}\0'.encode())
                (child / 'stat').write_text(f'{pid} (python3) S 111 111 ' + '0 ' * 16 + '123\n')
                (child / 'exe').symlink_to(gate.PYTHON)
            pair = {'read_fds': [5], 'write_fd': 6, 'linked_pipe': 'pipe:[42]'}
            with patch.object(gate, 'PROC', proc), patch.object(gate, 'transport', return_value=None) as auth:
                observe, witness = gate.watcher(root, {'style': 'pipe', 'wait': 'drain'}, False, machine='aarch64')
                (thread / 'stat').write_text('111 (make) R 1\n')
                (thread / 'children').write_text('222 223\n')
                observe(111, b'')
                self.assertIsNone(witness['released'])
                (thread / 'stat').write_text('111 (make) S 1\n')
                (thread / 'children').write_text('222\n')
                auth.return_value = pair
                observe(111, b'')
                self.assertIsNone(witness['released'])
                (thread / 'children').write_text('222 223\n')
                auth.return_value = None
                observe(111, b'')
                self.assertIsNone(witness['released'])
                auth.return_value = pair
                observe(111, b'')
            released = witness['released']
            self.assertEqual(released['leading_thread_tid'], 111)
            self.assertEqual(released['raw_leading_thread_stat'], '111 (make) S 1')
            self.assertEqual(released['wait'], raw)
            self.assertEqual(released['wait_kind'], 'ppoll')
            self.assertEqual(released['transport'], pair)
            self.assertEqual({name: child['pid'] for name, child in released['live_workers'].items()},
                             {'alpha': 222, 'beta': 223})
            self.assertEqual((work / 'callback.release').read_bytes(), b'go\n')

    def test_linux_transport_verifies_real_pipe_directions_and_fifo(self):
        with tempfile.TemporaryDirectory() as temporary:
            runtime = Path(temporary)
            (runtime / 'tmp').mkdir()
            proc = Path('/proc/self')
            pid = os.getpid()
            reader, writer = os.pipe()
            try:
                auth = f'--jobserver-auth={reader},{writer}\n'.encode()
                result = gate.transport(proc, runtime, 'pipe', auth, pid)
                self.assertEqual(result['read_fds'], [reader])
                self.assertEqual(result['write_fd'], writer)
                self.assertIsNone(gate.transport(proc, runtime, 'pipe',
                                                 f'--jobserver-auth={writer},{reader}\n'.encode(), pid))
            finally:
                os.close(reader)
                os.close(writer)
            fifo = runtime / 'tmp' / f'GMfifo{pid}'
            os.mkfifo(fifo)
            descriptor = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
            try:
                result = gate.transport(proc, runtime, 'fifo', f'--jobserver-auth=fifo:{fifo}\n'.encode(), pid)
                self.assertEqual(result, {'read_fds': [descriptor], 'fifo_inode': fifo.stat().st_ino,
                                          'fifo_path': str(fifo)})
            finally:
                os.close(descriptor)


class ParallelCampaignTests(unittest.TestCase):
    def test_aarch64_rejects_cases_outside_selected_drains_before_execution(self):
        for case in ('pipe-reserve-evaluate', 'fifo-drain-chain'):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                host = SimpleNamespace(machine='aarch64', release='mock')
                with (
                    patch.object(gate.os, 'uname', return_value=host),
                    patch.object(gate.g, 'read_profile', return_value={'binary': {'path': 'unused'}}),
                    patch.object(gate.h, 'capture') as capture,
                    redirect_stderr(io.StringIO()),
                ):
                    with self.assertRaises(SystemExit) as exit_context:
                        gate.main(['--profile', str(root / 'profile.json'), '--report', str(root / 'report.json'),
                                   '--case', case])
                    self.assertEqual(exit_context.exception.code, 2)
                    capture.assert_not_called()

    def test_actual_gnu_fault_checkpoints_before_another_replay(self):
        for status, limit, leftover, number in [(2, None, False, 1), (-11, None, False, 2),
                                                (0, 'timeout', False, 1), (0, None, True, 1)]:
            with self.subTest(status=status, limit=limit, leftover=leftover, number=number):
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    profile = root / 'profile.json'
                    profile.touch()
                    report = root / 'report.json'
                    values = {'binary': {'path': str(root / 'reference')},
                              'environment': dict.fromkeys(gate.g.ENVIRONMENT, '')}
                    fault = (b'raw stdout\xff\n', b'raw stderr\xfe\n', status, limit, leftover)
                    runs = [fault] if number == 1 else [(b'', b'', 0, None, False), fault]
                    host = SimpleNamespace(machine='aarch64', release='mock')
                    with (
                        patch.object(gate.os, 'uname', return_value=host),
                        patch.object(gate.g, 'read_profile', return_value=values),
                        patch.object(gate.h, 'executable_identity', return_value={}) as identity,
                        patch.object(gate.h, 'reset_workspace'),
                        patch.object(gate.h, 'snapshot', side_effect=lambda _: {'work/seen': {}}),
                        patch.object(gate.h, 'capture', side_effect=runs) as capture,
                        redirect_stdout(io.StringIO()),
                    ):
                        result = gate.main(['--profile', str(profile), '--candidate', str(root / 'candidate'),
                                            '--report', str(report), '--case', 'pipe-drain-expand',
                                            '--case', 'fifo-drain-expand'])
                    self.assertEqual(result, 1)
                    self.assertEqual(capture.call_count, number)
                    self.assertEqual(identity.call_count, 1)
                    self.assertEqual(identity.call_args.args, (root / 'candidate',))
                    saved = json.loads(report.read_bytes())
                self.assertFalse(saved['passed'])
                self.assertEqual(saved['engines'][0], values['binary'])
                case, = saved['cases']
                self.assertEqual(case['id'], 'pipe-drain-expand')
                self.assertFalse(case['passed'])
                failed = case['runs'][-1]
                self.assertEqual(bytes.fromhex(failed['stdout_hex']), fault[0])
                self.assertEqual(bytes.fromhex(failed['stderr_hex']), fault[1])
                self.assertEqual((failed['returncode'], failed['limit'], failed['leftover_processes']), fault[2:])


if __name__ == '__main__':
    unittest.main()
