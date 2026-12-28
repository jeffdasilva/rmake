# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
import ast
import base64
import errno
from dataclasses import replace
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import conformance as h
import debug_output as d


class DebugOutputTests(unittest.TestCase):
    def setUp(self):
        self.runtime = Path('/predetermined/runtime')
        self.stdout = b"GNU Make 4.4.1\nReading makefile '@WORK@/Makefile'...\nConsidering target file 'all'.\nSuccessfully remade target file 'all'.\n"
        self.model = d.Model('unit', {'Makefile': b'all:;@:\n', 'seen': b'anchor\n'}, (), {},
                             {'exit_code': 0, 'stdout_template_hex': self.stdout.hex(), 'stderr_template_hex': ''},
                             b'anchor\nREAD\nDONE\n')
        self.case = h.Case(Path('/unused'), 'unit', 'debug.output', 'required', (), 5, {}, {})
        self.filesystem = {'work/seen': {'type':'file','mode':0o644,'content':base64.b64encode(self.model.seen).decode()}}
        self.good = h.Observation(d.render(self.stdout, self.runtime), b'', 0, None, self.filesystem)

    def assess(self, observations):
        return d.assess(self.model, self.case, self.runtime, self.filesystem, observations)

    def test_paths_are_predetermined_and_cosmetic_slots_are_rejected(self):
        self.assertEqual(d.render(b'@WORK@/child @BIN@', self.runtime), b'/predetermined/runtime/work/child /predetermined/runtime/bin/make')
        for template in (b'@VERSION@', b'@HELP@', b'@HOME@', b'@UNKNOWN@'):
            with self.assertRaisesRegex(h.HarnessError, 'unsupported debug template'): d.render(template, self.runtime)
        self.assertEqual(d.render(b'$(value @) @:', self.runtime), b'$(value @) @:')

    def test_shared_wrong_debug_header_paths_indentation_and_order_fail(self):
        self.assertTrue(self.assess([self.good]*3)['passed'])
        for stdout in (self.good.stdout.replace(b'GNU Make 4.4.1',b'rmake branded version'),
                       self.good.stdout.replace(b'/predetermined/runtime/work',b'/observed/wrong'),
                       self.good.stdout.replace(b'Considering',b' Considering'),
                       self.good.stdout.replace(b"Considering target file 'all'.\n",b''),
                       self.good.stdout+self.good.stdout,
                       self.good.stdout+b'Live child 0x123 pid 456\n'):
            result=self.assess([replace(self.good,stdout=stdout)]*3)
            self.assertFalse(result['passed']);self.assertEqual(result['candidate_differences'],[])
            self.assertTrue(all(result['expected_errors']))

    def test_candidate_header_is_not_cosmetically_normalized(self):
        candidate=replace(self.good,stdout=self.good.stdout.replace(b'GNU Make 4.4.1',b'rmake 0.1'))
        result=self.assess([self.good,self.good,candidate])
        self.assertFalse(result['passed']);self.assertIn('stdout',result['candidate_differences'])
        self.assertTrue(result['expected_errors'][2])

    def test_shared_wrong_filesystem_effects_and_modes_fail(self):
        for filesystem in ({}, {**self.filesystem,'work/extra':{'type':'file'}},
                           {'work/seen':{**self.filesystem['work/seen'],'mode':0o755}},
                           {'work/seen':{'type':'symlink','target':'elsewhere'}},
                           {'work/seen':{**self.filesystem['work/seen'],'content':base64.b64encode(b'anchor\nDONE\nREAD\n').decode()}}):
            result=self.assess([replace(self.good,filesystem=filesystem)]*3)
            self.assertFalse(result['passed']);self.assertEqual(result['filesystem_errors'],[True]*3)

    def test_repeats_status_stderr_and_process_bounds_are_strict(self):
        for bad in (replace(self.good,returncode=2),replace(self.good,stderr=b'extra'),
                    replace(self.good,limit='timeout'),replace(self.good,leftover_processes=True)):
            for index in range(3):
                observations=[self.good]*3;observations[index]=bad
                self.assertFalse(self.assess(observations)['passed'])
        self.assertTrue(self.assess([self.good]*2)['passed'])
        with self.assertRaises(h.HarnessError): self.assess([self.good])

    def test_preparation_preserves_declared_nanoseconds_and_uses_no_compiler(self):
        model=replace(self.model,files={**self.model.files,'child/source':b'raw'},mtimes_ns={'child/source':1_000_000_001},
                      updates={'generated.mk':b'ROOT := @WORK@\n'})
        with tempfile.TemporaryDirectory()as tmp,patch.object(d.h,'capture',side_effect=AssertionError('no compiler')):
            case,filesystem=d.prepare(model,Path(tmp)/'inputs',self.runtime)
            self.assertEqual((case.path/'child/source').stat().st_mtime_ns,1_000_000_001)
            self.assertEqual(base64.b64decode(filesystem['work/seen']['content']),model.seen)
            self.assertEqual(base64.b64decode(filesystem['work/generated.mk']['content']),b'ROOT := /predetermined/runtime/work\n')
            self.assertEqual(filesystem['home'],{'type':'directory','mode':0o755})
        for name in ('/absolute','../outside','a/../../outside','nul\0name',''):
            with self.assertRaises(h.HarnessError): d.safe_relative(name)
        with tempfile.TemporaryDirectory()as tmp:
            with self.assertRaisesRegex(h.HarnessError,'conflicting ordered'):
                d.prepare(replace(self.model,updates={'seen':b'contradiction'}),Path(tmp)/'inputs',self.runtime)

    def test_campaign_runs_gnu_twice_then_candidate_at_identical_reset_paths(self):
        for candidate,order in ((Path('/candidate'),['/oracle','/oracle','/candidate']),(None,['/oracle','/oracle'])):
            events=[]
            def execute(case,runtime,binary):
                self.assertEqual(runtime.name,'runtime');events.append(str(binary));return self.good
            with tempfile.TemporaryDirectory()as tmp,patch.object(d,'prepare',return_value=(self.case,self.filesystem)),patch.object(d.h,'execute',side_effect=execute),patch.object(d,'assess',return_value={'passed':True}):
                report=d.run_campaign([self.model],Path('/oracle'),candidate,Path(tmp))
            self.assertEqual(events,order);self.assertTrue(report['passed'])
            self.assertEqual(report['oracle_only'],candidate is None)

    def test_cli_rejects_failed_candidates_models_and_unknown_exact_ids(self):
        with tempfile.TemporaryDirectory()as tmp:
            report=Path(tmp)/'report.json'
            for oracle_only in (True,False):
                arguments=['--oracle','/oracle','--report',str(report),'--case','unit']+(['--oracle-only']if oracle_only else['--candidate','/candidate'])
                with patch.object(d,'models',return_value=[self.model]),patch.object(d.reference_oracle,'verify'),patch.object(d.h,'sha256_file',return_value='hash'),patch.object(d.h,'executable_identity',side_effect=lambda path,**kwargs:{'path':str(path)}),patch.object(d,'run_campaign',return_value={'passed':False,'totals':{'cases':1,'pass':0,'fail':1}}):
                    self.assertEqual(d.main(arguments),1)
                self.assertFalse(json.loads(report.read_text())['passed'])
            with patch.object(d,'models',return_value=[self.model]):
                self.assertEqual(d.main(['--oracle-only','--report',str(report),'--case','uni']),2)


    def test_explicit_version_slot_preserves_every_surrounding_debug_and_directory_byte(self):
        template=b"EARLY\nmake: *** unknown debug level specification 'z'.  Stop.\n@EXPLICIT_VERSION@make: Leaving directory '@WORK@'\nTRACE-TAIL\n"
        reference=b'GNU Make reference\n'
        model=replace(self.model,id='debug-invalid-before-version',args=('--version',),
                      expected={**self.model.expected,'stdout_template_hex':template.hex()},explicit_version_reference=reference)
        versions=[reference,reference,b'rmake candidate\n']
        observations=[replace(self.good,stdout=d.render(template,self.runtime,version))for version in versions]
        self.assertTrue(d.assess(model,self.case,self.runtime,self.filesystem,observations,versions)['passed'])
        candidate=observations[2].stdout
        for wrong in (b'rmake candidate\n'+candidate.replace(b'rmake candidate\n',b''),
                      candidate.replace(b"make: *** unknown debug level specification 'z'.  Stop.\n",b''),
                      candidate.replace(b'rmake candidate\n',b'GNU Make automatic debug header\nrmake candidate\n'),
                      candidate.replace(b'rmake candidate\n',b'')+b'rmake candidate\n'):
            result=d.assess(model,self.case,self.runtime,self.filesystem,[*observations[:2],replace(observations[2],stdout=wrong)],versions)
            self.assertFalse(result['passed']);self.assertTrue(result['expected_errors'][2])
        banner=replace(self.good,stdout=b'rmake candidate\n',filesystem=self.filesystem)
        self.assertTrue(d.valid_explicit_version(banner,self.filesystem))
        for marker in (b'Entering directory wrong\n',b'Considering target file bad\n',b'EARLY\n'):
            self.assertFalse(d.valid_explicit_version(replace(banner,stdout=banner.stdout+marker),self.filesystem))
        self.assertFalse(d.valid_explicit_version(banner,self.filesystem,reference))

    def test_explicit_version_branding_is_restricted_to_its_declared_boundary(self):
        text=(d.SOURCES/'models.toml').read_text().replace('id = "debug-invalid-before-version"','id = "wrong-boundary"')
        with tempfile.TemporaryDirectory()as tmp:
            root=Path(tmp);(root/'models.toml').write_text(text)
            with patch.object(d,'SOURCES',root):
                with self.assertRaisesRegex(h.HarnessError,'one declared boundary'):d.models()

    def test_proc_reader_handles_exit_after_open_without_hiding_other_errors(self):
        model = next(row for row in d.models() if row.id == 'debug-child-queued-parallel')
        function, = [node for node in ast.parse(model.files['worker.py']).body
                     if isinstance(node, ast.FunctionDef) and node.name == 'identity']
        namespace = {'Path': Path}
        exec(compile(ast.Module(body=[function], type_ignores=[]), 'worker.py', 'exec'), namespace)
        identity = namespace['identity']
        for error in (FileNotFoundError(errno.ENOENT, 'exited before open'),
                      ProcessLookupError(errno.ESRCH, 'exited after open')):
            with patch.object(Path, 'read_bytes', side_effect=error):
                self.assertIsNone(identity(1234))
        with patch.object(Path, 'read_bytes', side_effect=PermissionError(errno.EACCES, 'denied')):
            with self.assertRaises(PermissionError):
                identity(1234)

    def test_recursive_query_holds_child_until_both_parent_wait_lines(self):
        model = next(m for m in d.models() if m.id == 'debug-recursive-question-cwd-startup-pipe-current')
        marker = b" Recipe of 'task' is being run.\nThe prerequisites of 'all' are being made.\n"
        self.assertEqual(model.release_after, marker)
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp) / 'runtime'
            runtime.mkdir()
            case, filesystem = d.prepare(model, Path(tmp) / 'input', runtime)
            stdout = d.render(bytes.fromhex(model.expected['stdout_template_hex']), runtime)
            prefix, child = stdout.split(marker)
            self.assertTrue(child.startswith(d.GNU_HEADER))
            self.assertEqual(stdout.count(b'Using jobserver controller 3,4\n'), 2)
            work = runtime / 'work'
            work.mkdir()

            def execute(case, root, binary, *, observe):
                (work / 'started').write_bytes(b'started\n')
                observe(123, prefix + marker[:-1])
                self.assertFalse((work / 'release').exists())
                observe(123, prefix + marker)
                self.assertEqual((work / 'release').read_bytes(), b'yes\n')
                return self.good

            with patch.object(d.h, 'execute', side_effect=execute):
                d.execute_model(model, case, runtime, Path('/engine'))
            good = h.Observation(stdout, b'', 1, None, filesystem)
            self.assertTrue(d.assess(model, case, runtime, filesystem, [good] * 3)['passed'])
            early = prefix + d.GNU_HEADER + marker + child.removeprefix(d.GNU_HEADER)
            wrong = replace(good, stdout=early)
            self.assertFalse(d.assess(model, case, runtime, filesystem, [wrong] * 3)['passed'])

    def test_paired_workers_wait_for_the_parent_before_either_release(self):
        model = replace(self.model, wait_after_first_reap=True,
                        release_sequence=(('first', b'start\n'), ('last', b'next\n')))
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp)
            work = runtime / 'work'
            work.mkdir()
            proc = runtime / 'proc'
            children = proc / '123/task/123/children'
            children.parent.mkdir(parents=True)
            children.write_text('201 202')
            for name, pid in [('first', '201'), ('last', '202')]:
                (work / (name + '.started')).write_bytes(b'started\n')
                (work / (name + '.pid')).write_text(pid)
                (proc / pid).mkdir()
                (proc / pid / 'stat').write_bytes(b'0 (worker) S' + b' 1' * 19)

            def execute(case, root, binary, *, observe):
                observe(123, b'start\n')
                self.assertFalse((work / 'first.release').exists())
                observe(123, b'start\n')
                self.assertEqual((work / 'first.release').read_bytes(), b'yes\n')
                (work / 'first.done').touch()
                children.write_text('202')
                (proc / '201').rename(proc / 'reaped')
                observe(123, b'start\nnext\n')
                self.assertFalse((work / 'last.release').exists())
                observe(123, b'start\nnext\n')
                self.assertEqual((work / 'last.release').read_bytes(), b'yes\n')
                return self.good

            with patch.object(d.h, 'execute', side_effect=execute), \
                    patch.object(d, 'Path', side_effect=lambda root, *parts: proc.joinpath(*parts)), \
                    patch.object(d, 'blocking_child_wait', side_effect=[False, True, False, True]):
                d.execute_model(model, self.case, runtime, Path('/engine'))

    def test_two_barrier_release_waits_for_tail_and_both_started_workers(self):
        model = next(row for row in d.models()
                     if row.id == 'debug-implicit-group-frontier-two-barriers-pipe-all')
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp)
            work = runtime / 'work'
            work.mkdir()

            def execute(case, root, binary, *, observe):
                left = b'LEFT-t.a\nLEFT-t.b\n'
                (work / 'owner.started').write_bytes(b'')
                observe(123, left)
                self.assertFalse((work / 'owner.release').exists())
                (work / 'peer.started').write_bytes(b'started\n')
                observe(123, left)
                self.assertFalse((work / 'owner.release').exists())
                (work / 'owner.started').write_bytes(b'started\n')
                (work / 'peer.started').write_bytes(b'star')
                observe(123, left)
                self.assertFalse((work / 'owner.release').exists())
                (work / 'peer.started').write_bytes(b'unexpected\n')
                with self.assertRaisesRegex(d.h.HarnessError, 'worker was not held'):
                    observe(123, left)
                self.assertFalse((work / 'owner.release').exists())
                (work / 'peer.started').write_bytes(b'started\n')
                observe(123, left)
                self.assertEqual((work / 'owner.release').read_bytes(), b'yes\n')
                observe(123, left + b'RIGHT-a\nTAIL-a\n')
                self.assertFalse((work / 'peer.release').exists())
                (work / 'owner.done').write_bytes(b'done\n')
                observe(123, left + b'RIGHT-a\n')
                self.assertFalse((work / 'peer.release').exists())
                (work / 'seen').write_bytes(b'anchor\nowner:peer-ready\nright-a\ntail-a\n')
                observe(123, left + b'RIGHT-a\nTAIL-a\n')
                self.assertEqual((work / 'peer.release').read_bytes(), b'yes\n')
                return self.good

            with patch.object(d.h, 'execute', side_effect=execute):
                self.assertIs(d.execute_model(model, self.case, runtime, Path('/engine')), self.good)

    def test_child_wait_requires_sleep_and_a_blocking_abi_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            (proc / 'stat').write_bytes(b'42 (make) S 12\n')
            calls = (
                ('x86_64', '61 0xffffffff 0x1234 0x0', True),
                ('x86_64', '61 0xffffffff 0x1234 0x1', False),
                ('x86_64', '7 0x1234 0x2 0xffffffff', True),
                ('x86_64', '7 0x1234 0x2 0x0', False),
                ('aarch64', '260 0xffffffff 0x1234 0x0', True),
                ('aarch64', '73 0x1234 0x2 0x0', True),
                ('aarch64', '73 0x1234 0x2 0x1234', False),
            )
            for machine, call, expected in calls:
                with self.subTest(machine=machine, call=call):
                    with patch.object(d.os, 'uname', return_value=SimpleNamespace(machine=machine)):
                        (proc / 'syscall').write_text(call + ' 0x0 0x0 0x0 0x1 0x2\n')
                        self.assertEqual(d.blocking_child_wait(proc), expected)
            with patch.object(d.os, 'uname', return_value=SimpleNamespace(machine='x86_64')):
                (proc / 'stat').write_bytes(b'42 (make) R 12\n')
                (proc / 'syscall').write_text('61 0xffffffff 0x1234 0x0 0x0 0x0 0x0 0x1 0x2\n')
                self.assertFalse(d.blocking_child_wait(proc))
                (proc / 'stat').write_bytes(b'42 (make) S 12\n')
                (proc / 'syscall').unlink()
                with self.assertRaisesRegex(d.h.HarnessError, 'cannot observe held make child'):
                    d.blocking_child_wait(proc)

    def test_two_barrier_expected_file_order_and_tail_marker_remain_strict(self):
        model = next(row for row in d.models()
                     if row.id == 'debug-implicit-group-frontier-two-barriers-pipe-all')
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp) / 'runtime'
            case, filesystem = d.prepare(model, Path(tmp) / 'input', runtime)
            good = h.Observation(bytes.fromhex(model.expected['stdout_template_hex']), b'', 0, None, filesystem)
            self.assertTrue(d.assess(model, case, runtime, filesystem, [good] * 3)['passed'])
            changed = model.seen.replace(b'tail-a\npeer\n', b'peer\ntail-a\n')
            wrong_files = {**filesystem, 'work/seen': {
                **filesystem['work/seen'], 'content': base64.b64encode(changed).decode(),
                'sha256': hashlib.sha256(changed).hexdigest()}}
            for wrong in (replace(good, filesystem=wrong_files),
                          replace(good, stdout=good.stdout.replace(b'TAIL-a\n', b''))):
                self.assertFalse(d.assess(model, case, runtime, filesystem, [wrong] * 3)['passed'])

    def assert_held_product(self, model):
        product, = set(model.expected_mtimes_ns) - set(model.mtimes_ns)
        self.assertNotIn(product, model.files)
        self.assertEqual(model.expected_mtimes_ns[product], 1_600_000_020_000_000_000)
        self.assertEqual(model.updates['done'], b'done\n')
        if product.endswith('.a'):
            self.assertTrue(model.updates[product].startswith(b'!<arch>\none.o/'))
        else:
            self.assertEqual(model.updates[product], b'product\n')

    def test_parallel_gpath_workers_hold_the_archive_until_the_consumer_is_observed(self):
        models = [model for model in d.models() if model.id.startswith('debug-gpath-archive-')
                  or model.id.startswith('debug-gpath-ordinary-')]
        self.assertEqual(len(models), 10)
        for model in models:
            with self.subTest(model=model.id):
                output = bytes.fromhex(model.expected['stdout_template_hex'])
                self.assertEqual(output.count(model.release_after), 1)
                self.assert_held_product(model)

    def test_repeated_goal_workers_preserve_summary_order_and_tentative_names(self):
        prefix = 'debug-parallel-revisit-'
        models = {m.id.removeprefix(prefix): m for m in d.models() if m.id.startswith(prefix)}
        self.assertEqual(len(models), 12)
        for name, model in models.items():
            with self.subTest(model=name):
                output = bytes.fromhex(model.expected['stdout_template_hex'])
                self.assertEqual(output.count(model.release_after), 1)
                tail = output.split(model.release_after)[1]
                self.assert_held_product(model)
                if name == 'vpath-declared-repeat':
                    self.assertTrue(tail.endswith(b"Pruning file 'stage/lib.a'.\n"))
                else:
                    goal = model.args[-1].encode()
                    self.assertTrue(tail.endswith(b"make: '" + goal + b"' is up to date.\n"))
                if name.endswith('merged-repeat'):
                    self.assertIn(b"Considering target file 'stage/lib.a'.\n", tail)

    def test_static_inventory_and_retained_history_hashes(self):
        models = d.models()
        model_ids = {model.id for model in models}
        self.assertEqual(len(models), 1093)
        self.assertEqual(len(model_ids), 1093)
        self.assertIn('debug-remake-grouped-touch-continuation-skips-after-owner', model_ids)
        self.assertIn('debug-remake-grouped-touch-continuation-finishes-before-owner', model_ids)
        self.assertIn('debug-remake-grouped-dry-touch-continuation-simulates-touch', model_ids)
        self.assertIn('debug-remake-grouped-wait-reverse-required-worker-failure', model_ids)
        self.assertIn('debug-remake-grouped-wait-forward-retained-optional-failure', model_ids)
        self.assertIn('debug-remake-grouped-wait-reverse-chain-resumes-at-consumer', model_ids)
        self.assertIn('debug-remake-grouped-query-touch-interdependent-cycle-required-report', model_ids)
        self.assertIn('debug-remake-grouped-touch-interdependent-optional-failure', model_ids)
        self.assertIn('debug-remake-grouped-dry-touch-interdependent-held-success', model_ids)
        self.assertIn('debug-remake-grouped-touch-interdependent-cycle-failed-edge', model_ids)
        self.assertIn('debug-remake-grouped-touch-overlapping-required-failure-owner-first', model_ids)
        self.assertIn('debug-remake-grouped-touch-overlapping-required-failure-tail-first', model_ids)
        self.assertIn('debug-remake-grouped-dry-touch-overlapping-success-owner-first', model_ids)
        self.assertIn('debug-remake-grouped-touch-overlapping-optional-failed-prerequisite', model_ids)
        self.assertIn('debug-remake-grouped-touch-dependent-tail-prunes-owner', model_ids)
        self.assertIn('debug-remake-recipe-less-grouped-double-touch-reread', model_ids)
        self.assertTrue({
            'debug-remake-nested-optional-group-touch-completion',
            'debug-remake-nested-optional-group-touch-wait',
            'debug-remake-nested-required-group-double-dry-touch',
        }.issubset(model_ids))
        self.assertEqual({m.id for m in models if m.id.startswith('debug-remake-required-write-before-')},
                         {'debug-remake-required-write-before-optional-dispatch-stopping',
                          'debug-remake-required-write-before-optional-dispatch-blocked'})
        self.assertEqual(sum(m.id.startswith('debug-old-file-') for m in models), 10)
        self.assertEqual(sum(m.id.startswith('debug-phony-assumed-') for m in models), 13)
        self.assertEqual(sum(m.id.startswith('debug-newer-query-') for m in models), 11)
        self.assertEqual({m.id for m in models if m.id.startswith('debug-nested-source-')},
                         {'debug-nested-source-global', 'debug-nested-source-named', 'debug-nested-source-forced'})
        self.assertEqual({m.id for m in models if m.id.startswith('debug-revisited-source-')},
                         {'debug-revisited-source-current', 'debug-revisited-source-stale',
                          'debug-revisited-source-empty-stem-current',
                          'debug-revisited-source-unrelated-pattern-stale',
                          'debug-revisited-source-recipe-less-current',
                          'debug-revisited-source-recipe-less-order-only',
                          'debug-revisited-source-recipe-less-newer-input'})
        self.assertEqual({m.id for m in models if m.id.startswith('debug-reconsidered-source-')},
                         {'debug-reconsidered-source-ordinary', 'debug-reconsidered-source-question',
                          'debug-reconsidered-source-what-if-global', 'debug-reconsidered-source-what-if-named'})
        self.assertEqual({m.id for m in models if m.id.startswith('debug-inferred-source-reinspection-')},
                         {'debug-inferred-source-reinspection-current', 'debug-inferred-source-reinspection-stale',
                          'debug-inferred-source-reinspection-explicit-control'})
        shared = [m for m in models if m.id.startswith('debug-shared-goal-order-')]
        self.assertEqual(len(shared), 6)
        self.assertTrue(all(m.wait_after_first_reap for m in shared))
        self.assertEqual({tuple(n for n, _ in m.release_sequence) for m in shared},
                         {('gate', 'mid'), ('mid', 'gate')})
        self.assertEqual(sum(model.id.startswith('debug-shell-pass-') for model in models), 5)
        self.assertEqual(sum(model.id.startswith('debug-held-dispatch-') for model in models), 9)
        self.assertEqual(sum(model.id.startswith('debug-child-') for model in models),10)
        self.assertEqual(sum(model.id.startswith('debug-boundary-') for model in models),14)
        self.assertEqual(sum(model.id.startswith('debug-stem-limit-') for model in models),8)
        self.assertEqual(sum(model.id.startswith('debug-remake-cache-') for model in models),20)
        self.assertEqual(sum(model.id.startswith('debug-remake-parallel-current-double-')
                             for model in models), 11)
        self.assertEqual(sum(model.id.startswith('debug-remake-required-declared-tail-')
                             for model in models), 14)
        self.assertEqual(sum(model.id.startswith('debug-remake-declared-tail-before-synthetic-')
                             for model in models), 14)
        self.assertEqual(sum(model.id.startswith('debug-remake-held-initial-synthetic-frontier-')
                             for model in models), 1)
        self.assertEqual(sum(model.id.startswith('debug-remake-held-synthetic-reap-')
                             for model in models), 2)
        self.assertEqual(sum(model.id.startswith('debug-restart-jobserver-drain-')
                             for model in models), 5)
        self.assertEqual(sum(model.id.startswith('debug-remake-current-synthetic-refresh-')
                             for model in models), 13)
        self.assertEqual(sum(model.id.startswith('debug-remake-no-rule-after-explicit-refresh-')
                             for model in models), 13)
        self.assertEqual(sum(model.id.startswith('debug-remake-inline-optional-before-missing-rule-')
                             for model in models), 8)
        self.assertEqual(sum(model.id.startswith('debug-remake-leading-optional-before-no-rule-')
                             for model in models), 12)
        self.assertEqual(sum(model.id.startswith('debug-remake-mixed-optional-before-no-rule-')
                             for model in models), 30)
        self.assertEqual(sum(model.id.startswith('debug-remake-mixed-optional-before-no-rule-two-workers-')
                             for model in models), 6)
        self.assertEqual(sum(model.id.startswith('debug-remake-inline-final-clock-')
                             for model in models), 6)
        self.assertEqual(sum(model.id.startswith('debug-remake-trailing-optional-worker-before-no-rule-')
                             for model in models), 5)
        self.assertEqual(sum(model.id.startswith('debug-remake-reverse-optional-worker-')
                             for model in models), 7)
        self.assertEqual(sum(model.id.startswith('debug-remake-failed-optional-worker-before-no-rule-')
                             for model in models), 5)
        self.assertEqual(sum(model.id.startswith('debug-remake-changed-optional-worker-before-no-rule-')
                             for model in models), 5)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-trailing-worker-')
                             for model in models), 3)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-mixed-worker-')
                             for model in models), 5)
        self.assertEqual(sum(model.id.startswith('debug-remake-ordinary-trailing-worker-')
                             for model in models), 8)
        self.assertEqual(sum(model.id.startswith('debug-remake-failed-required-trailing-worker-')
                             for model in models), 7)
        self.assertEqual(sum(model.id.startswith('debug-remake-failed-required-mixed-worker-')
                             for model in models), 5)
        self.assertEqual(sum(model.id.startswith('debug-remake-current-leading-trailing-worker-')
                             for model in models), 8)
        self.assertEqual(sum(model.id.startswith('debug-remake-current-leading-synthetic-worker-')
                             for model in models), 7)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-failed-optional-worker-')
                             for model in models), 7)
        self.assertEqual(sum(model.id.startswith('debug-remake-declared-leading-current-worker-')
                             for model in models), 9)
        self.assertEqual(sum(model.id.startswith('debug-remake-rewritten-required-worker-')
                             for model in models), 8)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-required-worker-')
                             for model in models), 10)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-mixed-required-cache-')
                             for model in models), 8)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-failed-required-worker-')
                             for model in models), 10)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-both-failed-workers-')
                             for model in models), 9)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-required-after-optional-failure-')
                             for model in models), 9)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-required-mixed-optional-failure-')
                             for model in models), 14)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-required-mixed-stopping-')
                             for model in models), 14)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-required-changed-failed-optional-')
                             for model in models), 14)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-required-mixed-changed-failed-optional-')
                             for model in models), 18)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-failed-required-changed-optional-')
                             for model in models), 15)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-two-required-workers-')
                             for model in models), 16)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-two-required-later-failure-')
                             for model in models), 8)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-two-required-double-later-failure-')
                             for model in models), 8)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-two-required-double-first-failure-')
                             for model in models), 8)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-pair-with-third-required-')
                             for model in models), 12)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-pair-with-failed-third-required-')
                             for model in models), 10)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-pair-with-four-required-')
                             for model in models), 12)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-pair-with-five-or-six-required-')
                             for model in models), 12)
        self.assertEqual(sum(model.id.startswith('debug-remake-restored-pair-with-live-required-sources-')
                             for model in models), 6)
        self.assertEqual(sum(model.id.startswith('debug-remake-mixed-optional-before-no-rule-inline-')
                             for model in models), 5)
        self.assertEqual(sum(model.id.startswith('debug-remake-mixed-optional-before-no-rule-declared-')
                             for model in models), 5)
        self.assertEqual(sum(model.id.startswith('debug-remake-mixed-optional-before-no-rule-absent-trailing-')
                             for model in models), 5)
        self.assertEqual(sum(model.id.startswith('debug-remake-assumed-synthetic-indent-')
                             for model in models), 8)
        self.assertEqual(sum(model.id.startswith('debug-remake-required-synthetic-verdict-')
                             for model in models), 17)
        self.assertEqual(sum(model.id.startswith('debug-remake-required-synthetic-recipe-')
                             for model in models), 16)
        self.assertEqual(sum(model.id.startswith('debug-remake-required-synthetic-leading-optional-')
                             for model in models), 10)
        self.assertEqual(sum(model.id.startswith('debug-remake-required-synthetic-trailing-optional-')
                             for model in models), 7)
        self.assertEqual(sum(model.id.startswith('debug-remake-required-synthetic-trailing-recipe-')
                             for model in models), 8)
        self.assertEqual(sum(model.id.startswith('debug-remake-required-synthetic-trailing-current-optional-')
                             for model in models), 8)
        self.assertEqual(sum(model.id.startswith('debug-remake-required-synthetic-trailing-absent-optional-')
                             for model in models), 8)
        self.assertEqual(sum(model.id.startswith('debug-remake-required-synthetic-trailing-active-optional-')
                             for model in models), 10)
        self.assertEqual(sum(model.id.startswith('debug-remake-required-synthetic-trailing-inline-')
                             for model in models), 8)
        self.assertEqual(sum(model.id.startswith('debug-remake-required-synthetic-trailing-cached-')
                             for model in models), 10)
        self.assertEqual(sum(model.id.startswith('debug-remake-required-synthetic-trailing-physical-')
                             for model in models), 9)
        self.assertEqual(sum(model.id.startswith('debug-remake-cache-held-') and model.sequential_workers for model in models),8)
        explicit=[model for model in models if model.explicit_version_reference is not None]
        self.assertEqual([model.id for model in explicit],['debug-invalid-before-version'])
        for model in models:
            stdout=bytes.fromhex(model.expected['stdout_template_hex'])
            self.assertNotIn(b'@VERSION@',stdout);self.assertNotIn(b'@HELP@',stdout)
        for path in d.SOURCES.glob('*.json'):
            manifest=json.loads(path.read_bytes());packed=path.with_suffix('.json.gz').read_bytes()
            self.assertEqual(hashlib.sha256(packed).hexdigest(),manifest['sha256'])
            self.assertEqual(hashlib.sha256(gzip.decompress(packed)).hexdigest(),manifest['raw_sha256'])


if __name__=='__main__':unittest.main()
