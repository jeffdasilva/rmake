# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import remake_parallel


class UnchangedGroupTests(unittest.TestCase):
    def test_source_timestamp_check_rejects_one_nanosecond_change(self):
        models = [remake_parallel.grouped_unchanged_peer_models(b'', {}, implicit=implicit)[0].model
                  for implicit in (False, True)]
        models += [remake_parallel.grouped_double_unchanged_peer_models(b'', {})[0].model]
        for model in models:
            with self.subTest(model=model.id), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                (root / 'check-times.py').write_bytes(model.files['check-times.py'])
                sources = [name for name in model.files if name.endswith('.gen')]
                for name in sources:
                    (root / name).write_bytes(model.files[name])
                    os.utime(root / name, ns=(remake_parallel.INPUT_TIME,) * 2)
                command = [sys.executable, 'check-times.py']
                good = subprocess.run(command, cwd=root, capture_output=True, timeout=5)
                self.assertEqual((good.returncode, good.stdout, good.stderr), (0, b'', b''))
                peer = next(name for name in sources if name.endswith('peer.gen'))
                os.utime(root / peer, ns=(remake_parallel.INPUT_TIME + 1,) * 2)
                bad = subprocess.run(command, cwd=root, capture_output=True, timeout=5)
                self.assertNotEqual(bad.returncode, 0)
                self.assertIn(b'AssertionError', bad.stderr)


class LateIncludeChainTests(unittest.TestCase):
    def test_consumer_effects_are_visible_before_the_early_release(self):
        held = remake_parallel.late_include_chain_models(b'', {})
        self.assertEqual(len(held), 8)
        self.assertTrue(all(h.overlap and '--jobserver-style=pipe' in h.model.args for h in held))
        early = [h for h in held if h.release_order == ('right', 'left')]
        self.assertEqual(len(early), 2)
        for case in early:
            self.assertIn(b'right\nhead-', case.before_second)
            self.assertTrue(case.model.seen.startswith(case.before_second + b'left\n'))
        self.assertEqual(sum(b'read-1\n' in h.model.seen for h in held), 3)


class PollWaitTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.proc = Path(directory.name)
        architecture = patch.object(remake_parallel, "X86_64", True)
        architecture.start()
        self.addCleanup(architecture.stop)

    def sample(self, number, timeout):
        (self.proc / "syscall").write_text(
            f"{number} 0x10 0x2 {timeout} 0x0 0x0 0x0 0x100 0x200\n"
        )
        return remake_parallel.poll_wait(self.proc)

    def test_blocking_poll_timeout_uses_the_signed_int_width(self):
        self.assertEqual(self.sample(7, "0xffffffff"), (7, True))
        self.assertEqual(self.sample(7, "0x5"), (7, True))
        self.assertEqual(self.sample(7, "0x100000000"), (7, False))

    def test_indefinite_ppoll_and_other_syscalls(self):
        self.assertEqual(self.sample(271, "0x0"), (271, True))
        self.assertEqual(self.sample(271, "0x20"), (271, False))
        self.assertEqual(self.sample(0, "0xffffffff"), (0, False))

    def pselect(self, channel, *, state="S", nfds="0x8", descriptors="0x20", timeout="0x70"):
        (self.proc / "syscall").write_text(
            f"270 {nfds} {descriptors} 0x0 0x0 {timeout} 0x90 0x100 0x200\n"
        )
        (self.proc / "stat").write_bytes(f"42 (make child)) {state} 12 12\n".encode())
        return remake_parallel.poll_wait(self.proc, channel)

    def test_pselect_requires_a_verified_sleep(self):
        channel = "poll_schedule_timeout.constprop.0"
        self.assertEqual(self.pselect(channel), (270, True))
        self.assertEqual(self.pselect("poll_schedule_timeout"), (270, True))
        self.assertEqual(self.pselect("0"), (270, False))
        self.assertEqual(self.pselect(channel, state="R"), (270, False))
        self.assertEqual(self.pselect(channel, state="D"), (270, False))

    def test_pselect_requires_descriptors_and_accepts_both_timeouts(self):
        channel = "poll_schedule_timeout.constprop.0"
        self.assertEqual(self.pselect(channel, nfds="0x0"), (270, False))
        self.assertEqual(self.pselect(channel, descriptors="0x0"), (270, False))
        self.assertEqual(self.pselect(channel, timeout="0x0"), (270, True))
        (self.proc / "stat").write_bytes(b"malformed\n")
        self.assertEqual(remake_parallel.poll_wait(self.proc, channel), (270, False))

    def test_exited_running_or_unavailable_process(self):
        self.assertEqual(remake_parallel.poll_wait(self.proc), (None, False))
        for value in ("running\n", "-1 0x100 0x200\n", "7 0 2 invalid 0 0 0 0 0\n"):
            (self.proc / "syscall").write_text(value)
            self.assertEqual(remake_parallel.poll_wait(self.proc), (None, False))

    def test_unqualified_architecture_does_not_use_x86_numbers(self):
        self.sample(7, "0xffffffff")
        with patch.object(remake_parallel, "X86_64", False):
            self.assertEqual(remake_parallel.poll_wait(self.proc), (None, False))



class NamedParentWaitTests(unittest.TestCase):
    def test_named_writer_must_be_the_only_direct_child(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            proc, work = root / 'proc', root / 'work'
            task = proc / 'task' / '42'
            task.mkdir(parents=True)
            work.mkdir()
            (proc / 'wchan').write_text('do_wait')
            (work / 'left.done').write_bytes(b'done\n')
            (work / 'seen').write_bytes(b'left\n')
            children = task / 'children'
            children.write_bytes(b'43')
            with patch.object(remake_parallel, 'active_workers', return_value={'named': (43, 100)}):
                def sample():
                    return remake_parallel.named_parent_wait_witness(42, proc, work, ('named',), b'')

                self.assertEqual(sample()['workers'], {'named': (43, 100)})
                children.write_bytes(b'43 44')
                self.assertIsNone(sample())
                children.write_bytes(b'43')
                (work / 'right.started').touch()
                self.assertIsNone(sample())


class BuiltinNamedQueryScheduleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.held, = [model for model in remake_parallel.models(include_load=True)
                      if model.model.id == remake_parallel.BUILTIN_NAMED_QUERY]

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.runtime = self.root / 'runtime'
        self.runtime.mkdir()
        model = self.held.model
        _, baseline_files = remake_parallel.debug.prepare(model, self.root / 'baseline', self.runtime)
        continued_model = replace(
            model, seen=b'anchor\nread-\ntail-expanded\nleft\nright\nordinary---\n',
            updates={**model.updates, 'right.started': b'started\n',
                     'right.release': b'yes\n', 'right.done': b'done\n'})
        _, continued_files = remake_parallel.debug.prepare(continued_model, self.root / 'continued', self.runtime)
        self.suppressed = remake_parallel.h.Observation(b'', b'', 1, None, baseline_files)
        self.continued = remake_parallel.h.Observation(
            b'', b"make: *** Deleting file 'right.gen'\n", 1, None, continued_files)
        self.left = {'name': 'left', 'parent': 50, 'workers': {'left': (51, 100)},
                     'wchan': 'poll_schedule_timeout.constprop.0', 'poll_syscall': 270,
                     'seen_hex': b'anchor\nread-\ntail-expanded\n'.hex(), 'stdout_hex': '',
                     'load_hex': b'0 0 0 99/100 1\n'.hex(), 'load_trace_hex': b'proc\n'.hex()}
        self.right = {**self.left, 'name': 'right', 'workers': {'right': (52, 110)},
                      'wchan': 'do_wait', 'poll_syscall': None,
                      'seen_hex': b'anchor\nread-\ntail-expanded\nleft\n'.hex()}

    def assess(self, observations, releases, held=None):
        held = held or self.held
        with tempfile.TemporaryDirectory(dir=self.root) as directory:
            case, filesystem = remake_parallel.debug.prepare(
                held.model, Path(directory) / 'case', self.runtime)
            return remake_parallel.assess_held_model(
                held, case, self.runtime, filesystem, observations, releases)

    def test_both_schedules_keep_raw_diffs_and_compare_matching_paths(self):
        record, errors = self.assess(
            [self.suppressed, self.continued, self.continued],
            ([self.left], [self.left, self.right], [self.left, self.right]))
        self.assertTrue(record['passed'])
        self.assertEqual(errors, [[], [], []])
        self.assertEqual(record['oracle_repeat_differences'], ['stderr', 'filesystem'])
        self.assertEqual(record['candidate_differences'], ['stderr', 'filesystem'])
        self.assertEqual(record['schedule_comparisons'], [
            {'observations': [1, 2], 'same_schedule': False, 'differences': ['stderr', 'filesystem']},
            {'observations': [1, 3], 'same_schedule': False, 'differences': ['stderr', 'filesystem']},
            {'observations': [2, 3], 'same_schedule': True, 'differences': []},
        ])
        self.assertEqual(record['observations'][1]['filesystem'], self.continued.filesystem)

    def test_rejects_incomplete_or_mixed_outcome(self):
        filesystem = self.continued.filesystem
        for changed in (
            replace(self.continued, stderr=b''),
            replace(self.continued, filesystem=self.suppressed.filesystem),
            replace(self.continued, filesystem={k: v for k, v in filesystem.items() if k != 'work/right.done'}),
            replace(self.continued, filesystem={**filesystem, 'work/right.gen': filesystem['work/left.gen']}),
            replace(self.continued, returncode=-11),
            replace(self.continued, limit='wall'),
            replace(self.continued, leftover_processes=True),
        ):
            with self.subTest(changed=remake_parallel.h.differences(changed, self.continued)):
                record, errors = self.assess(
                    [self.suppressed, changed], ([self.left], [self.left, self.right]))
                self.assertFalse(record['passed'])
                self.assertEqual(errors, [[], []])
        record, _ = self.assess([self.suppressed, self.continued], ([self.left], [self.left]))
        self.assertFalse(record['passed'])
        for sequence in ([self.right, self.left], [self.left, self.right, self.right]):
            record, errors = self.assess([self.suppressed, self.continued], ([self.left], sequence))
            self.assertFalse(record['passed'])
            self.assertEqual(errors, [[], ['held release sequence']])

    def test_rejects_changed_release_evidence(self):
        for index, edits in (
            (0, {'load_hex': b'0 0 0 0/100 1\n'.hex()}),
            (1, {'load_trace_hex': ''}),
            (1, {'parent': 60}),
            (1, {'workers': {'right': (51, 100)}}),
            (1, {'workers': {'right': (52, 99)}}),
            (1, {'workers': {'left': (51, 100), 'right': (52, 110)}}),
            (1, {'seen_hex': self.left['seen_hex']}),
            (1, {'stdout_hex': b'unexpected\n'.hex()}),
            (1, {'wchan': '0', 'poll_syscall': None}),
        ):
            with self.subTest(index=index, edits=edits):
                releases = deepcopy([self.left, self.right])
                releases[index].update(edits)
                record, errors = self.assess([self.suppressed, self.continued], ([self.left], releases))
                self.assertFalse(record['passed'])
                self.assertEqual(errors[0], [])
                self.assertTrue(errors[1])

    def test_unrelated_fixture_keeps_strict_single_schedule(self):
        held = replace(self.held, model=replace(self.held.model, id='other-held-query'))
        record, errors = self.assess(
            [self.suppressed, self.continued], ([self.left], [self.left, self.right]), held)
        self.assertFalse(record['passed'])
        self.assertNotIn('schedules', record)
        self.assertEqual(errors, [[], ['held release sequence']])
