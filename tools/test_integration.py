# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
import gzip
import hashlib
import io
import json
import os
import shutil
import socket
import sys
from pathlib import Path
import tarfile
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

import conformance as h
import integration as i
import integration_records as records


def reply(payload, content_length=None):
    response = io.BytesIO(payload)
    response.headers = {} if content_length is None else {'Content-Length': str(content_length)}
    return response


class IntegrationTests(unittest.TestCase):
    def test_sources_and_build_plans_are_pinned_and_have_independent_smokes(self):
        data = json.loads(i.MANIFEST.read_text())
        self.assertEqual(data['schema_version'], 1)
        self.assertEqual({p['id'] for p in data['projects']},
                         {'xxhash-0.8.3', 'zlib-1.3.2', 'lua-5.4.9', 'gzip-1.14', 'patch-2.8',
                          'gnu-make-4.4.1', 'zstd-1.5.7', 'busybox-1.37.0', 'bzip2-1.0.8', 'sed-4.10'})
        make = next(p for p in data['projects'] if p['id'] == 'gnu-make-4.4.1')
        archive = i.oracle.load_config()['archive']
        self.assertEqual((make['source_url'], make['archive_sha256'], make['topdir']),
                         (archive['url'], archive['sha256'], archive['root']))
        for project in data['projects']:
            self.assertRegex(project['archive_sha256'], r'^[0-9a-f]{64}$')
            self.assertRegex(project['license_sha256'], r'^[0-9a-f]{64}$')
            self.assertTrue(project['source_url'].startswith('https://'))
            if 'configuration' in project:
                config = project['configuration']
                self.assertEqual(project['target'], 'defconfig')
                self.assertRegex(config['stdout_sha256'], r'^[0-9a-f]{64}$')
                self.assertEqual(set(config['output_sha256']), {'.config', '.kernelrelease'})
                for name, digest in config['output_sha256'].items():
                    i.safe_name(name)
                    self.assertRegex(digest, r'^[0-9a-f]{64}$')
            else:
                self.assertTrue(bytes.fromhex(project['smoke_stdout_hex']))
                for name in [project['header'], *project['watched']]: i.safe_name(name)

    def test_patch_submakes_reject_wrong_driver_directory_arguments_and_fifo(self):
        runtime = Path('/tmp/fixture/runtime')
        gnu = Path('/reference/make')
        candidate = Path('/candidate/rmake')
        children = (candidate, gnu, candidate, gnu)
        command = [str(runtime / 'bin/make'), '-j4', 'CC=/usr/bin/cc', 'V=1', 'all']
        auth = f'fifo:{runtime}/tmp/GMfifo42'
        flags = f's -j4 -Orecurse --jobserver-auth={auth} --no-print-directory -- '
        fifo = {'auth': auth, 'device': 17, 'inode': 7, 'mode': 0o600}
        calls = [
            {'level': level, 'workdir': directory, 'argv': [goal], 'binary': str(binary),
             'group': 42, 'jobserver': fifo,
             'flags': flags + ('V=1 CC=/usr/bin/cc' if level in ('1', '3') else 'CC=/usr/bin/cc V=1')}
            for level, directory, goal, binary in (
                ('1', '.', 'all-recursive', candidate), ('2', 'lib', 'all', gnu),
                ('3', 'lib', 'all-recursive', candidate), ('4', 'lib', 'all-am', gnu),
                ('2', 'src', 'all', gnu), ('2', 'tests', 'all', gnu), ('2', '.', 'all-am', gnu))
        ]
        i.check_patch_submakes(runtime, command, children, calls)
        with self.assertRaisesRegex(h.HarnessError, 'number'):
            i.check_patch_submakes(runtime, command, children, calls[:-1])
        for field, value, error in (
                ('workdir', 'src', 'directory'), ('argv', ['clean'], 'arguments'),
                ('binary', str(candidate), 'driver'), ('jobserver', dict(fifo, inode=8), 'jobserver'),
                ('flags', '-j4', 'flags')):
            with self.subTest(field=field), self.assertRaisesRegex(h.HarnessError, error):
                modified = [*calls[:3], dict(calls[3], **{field: value}), *calls[4:]]
                i.check_patch_submakes(runtime, command, children, modified)

    def test_configuration_anchor_checks_the_suffix_without_changing_raw_output(self):
        suffix = b'* Busybox Configuration\noption enabled\n'
        profile = {'stdout_anchor': '* Busybox Configuration\n',
                   'stdout_sha256': hashlib.sha256(suffix).hexdigest()}
        for before in (b'gen-a\ngen-b\n', b'gen-b\ngen-a\n'):
            self.assertTrue(i.configuration_stdout_matches(profile, before + suffix))
        self.assertFalse(i.configuration_stdout_matches(profile, suffix + b'changed\n'))
        self.assertFalse(i.configuration_stdout_matches(profile, suffix * 2))
        self.assertFalse(i.configuration_stdout_matches(profile, b'no marker\n'))
        self.assertTrue(i.configuration_stdout_matches(
            {'stdout_sha256': hashlib.sha256(suffix).hexdigest()}, suffix))

    def test_gzip_staging_rejects_a_missing_or_copied_uncompress(self):
        payload = i.gzip_stage_payload()
        before = {f'work/{Path(name).name}': {'sha256': 'source'} for name in payload if not name.endswith('/uncompress')}
        staged = {f'work/stage/{name}': {'type': 'file', 'mode': mode, 'sha256': 'source'}
                  for name, mode in payload.items()}
        hardlinks = [f'work/stage/{i.GZIP_STAGE_BIN}/{name}' for name in ('gunzip', 'uncompress')]
        for name in hardlinks:
            staged[name]['hardlinks'] = hardlinks
        directories = {str(parent): {'type': 'directory'} for name in staged for parent in Path(name).parents
                       if parent.is_relative_to('work/stage')}
        complete = before | staged | directories
        i.check_gzip_install(before, complete, payload)
        with self.assertRaisesRegex(h.HarnessError, 'exact staged layout'):
            i.check_gzip_install(before, {k: v for k, v in complete.items() if k != hardlinks[1]}, payload)
        with self.assertRaisesRegex(h.HarnessError, 'does not link'):
            unlinked = {**complete, hardlinks[1]: dict(complete[hardlinks[1]], hardlinks=[])}
            i.check_gzip_install(before, unlinked, payload)

    def test_parallel_gzip_profile_reuses_only_the_reviewed_source(self):
        plan = json.loads(i.MANIFEST.read_text())
        cases = i.project_profiles(plan)
        gzip, source = cases['gzip-1.14']
        parallel, pinned = cases['gzip-1.14-parallel-fifo']
        self.assertIs(gzip, source)
        self.assertIs(pinned, source)
        self.assertEqual(parallel['archive_sha256'], source['archive_sha256'])
        self.assertEqual(parallel['header_rebuild'], source['header_rebuild'])
        self.assertEqual(parallel['args'][:3], [
            '-j2', '--jobserver-style=fifo', '--output-sync=recurse'])
        self.assertEqual(bytes.fromhex(parallel['expected_build_stdout_hex']),
                         b'Making all in lib\nMaking all in .\n')
        bad = dict(plan['profiles'][0], project='unknown')
        with self.assertRaisesRegex(h.HarnessError, 'pinned source'):
            i.project_profiles(dict(plan, profiles=[bad]))
        for name in ('../outside', 'gzip-1.14'):
            bad = dict(plan['profiles'][0], id=name)
            with self.assertRaisesRegex(h.HarnessError, 'profile identifier'):
                i.project_profiles(dict(plan, profiles=[bad]))

    def test_sed_profiles_check_generated_version_and_fifo_build(self):
        cases = i.project_profiles(json.loads(i.MANIFEST.read_text()))
        serial, source = cases['sed-4.10']
        parallel, pinned = cases['sed-4.10-parallel-fifo']
        self.assertIs(serial, source)
        self.assertIs(pinned, source)
        self.assertEqual(serial['header'], 'Makefile')
        self.assertEqual(parallel['args'][:3],
                         ['-j4', '--jobserver-style=fifo', '--output-sync=recurse'])
        self.assertEqual(parallel['watched'], ['sed/version.o', 'sed/libver.a', 'sed/sed'])
        self.assertEqual(parallel['expected_build_stdout_hex'], serial['expected_build_stdout_hex'])
        self.assertNotEqual(serial['smoke_stdout_hex'],
                            serial['header_rebuild']['fresh_smoke_stdout_hex'])

    def test_zstd_pipe_fallback_pins_the_nested_warning_and_reuses_serial_inputs(self):
        cases = i.project_profiles(json.loads(i.MANIFEST.read_text()))
        serial, source = cases['zstd-1.5.7']
        fallback, pinned = cases['zstd-1.5.7-pipe-fallback']
        self.assertIs(serial, source)
        self.assertIs(pinned, source)
        warning = b"make[2]: warning: jobserver unavailable: using -j1.  Add '+' to parent make rule.\n"
        self.assertEqual(fallback, dict(
            serial, id='zstd-1.5.7-pipe-fallback', expected_build_stderr_hex=warning.hex(),
            args=['-j4', '--jobserver-style=pipe', '--output-sync=recurse', *serial['args'][1:]]))
        self.assertNotIn('expected_build_stderr_hex', serial)

    def test_build_stderr_checks_only_build_phases_and_preserves_existing_stream_checks(self):
        plan = json.loads(i.MANIFEST.read_text())
        fallback, _ = i.project_profiles(plan)['zstd-1.5.7-pipe-fallback']
        warning = bytes.fromhex(fallback['expected_build_stderr_hex'])
        change = fallback['header_rebuild']
        phases = ('fresh', 'fresh-smoke', 'noop', 'rebuild', 'smoke')

        def errors(project, stdout_by_phase, stderr_by_phase):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                fixture, runtime, parts = (root / name for name in ('fixture', 'runtime', 'parts'))
                for directory in (fixture, runtime, parts, fixture / 'lib', fixture / 'programs'):
                    directory.mkdir()
                (fixture / project['header']).write_bytes(bytes.fromhex(change['before_hex']))
                observations = iter(zip(phases, stdout_by_phase, stderr_by_phase, strict=True))

                def observe(_command, runtime, _environment, _timeout):
                    phase, stdout, stderr = next(observations)
                    if phase in ('fresh', 'rebuild'):
                        binary = runtime / 'work' / project['watched'][0]
                        binary.write_bytes(b'\x7fELF')
                        stamp = 10 if phase == 'fresh' else 20
                        os.utime(binary, ns=(stamp, stamp))
                    return h.Observation(stdout, stderr, 0, None, {})

                with patch.object(i, 'observe', side_effect=observe) as captured:
                    result = i.campaign(project, fixture, runtime, [root / 'make'], plan, parts)
                self.assertEqual(captured.call_count, len(phases))
                return result['runs'][0]['errors']

        fresh_smoke = bytes.fromhex(change['fresh_smoke_stdout_hex'])
        smoke = bytes.fromhex(fallback['smoke_stdout_hex'])
        varying_stdout = (b'fresh\n', fresh_smoke, b'noop\n', b'rebuild\n', smoke)
        exact_stderr = (warning, b'', warning, warning, b'')
        self.assertEqual(errors(fallback, varying_stdout, exact_stderr), [])
        self.assertEqual(errors(fallback, varying_stdout, (b'', warning, warning + b'!', b'!', warning)), [
            'fresh: independent stream bytes', 'independent fresh executable smoke bytes',
            'noop: independent stream bytes', 'rebuild: independent stream bytes',
            'independent executable smoke bytes',
        ])

        exact_stdout = (b'build\n', fresh_smoke, b'build\n', b'build\n', smoke)
        both = dict(fallback, expected_build_stdout_hex=b'build\n'.hex())
        self.assertEqual(errors(both, exact_stdout, exact_stderr), [])
        self.assertEqual(errors(both, varying_stdout, exact_stderr), [
            f'{phase}: independent stream bytes' for phase in ('fresh', 'noop', 'rebuild')])
        legacy = {key: value for key, value in both.items() if key != 'expected_build_stderr_hex'}
        self.assertEqual(errors(legacy, exact_stdout, (b'', b'', warning, b'', b'')),
                         ['noop: independent stream bytes'])

    def test_guarded_project_stops_before_next_phase_engine_or_project_and_retains_raw(self):
        plan = json.loads(i.MANIFEST.read_text())
        project, source = i.project_profiles(plan)['gzip-1.14-parallel-fifo']
        # Use the gzip build inputs to exercise the shared guarded phases.
        project = dict(project, id='guarded-gzip', configure_mode_recovery=False)
        phases = ('fresh', 'fresh-smoke', 'noop', 'rebuild', 'smoke')
        build_output = bytes.fromhex(project['expected_build_stdout_hex'])
        stdout = dict.fromkeys(phases, build_output)
        stdout['fresh-smoke'] = bytes.fromhex(project['header_rebuild']['fresh_smoke_stdout_hex'])
        stdout['smoke'] = bytes.fromhex(project['smoke_stdout_hex'])
        failures = (
            (1, 'fresh', (b'partial\xff', b'signal\n', -15, None, False)),
            (2, 'noop', (b'partial\n', b'', -9, 'wall', True)),
            (1, 'fresh-smoke', (b'wrong OS byte\n', b'', 0, None, False)),
        )
        for number, phase, failure in failures:
            with self.subTest(gnu_run=number, phase=phase), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                oracle, candidate = root / 'oracle', root / 'candidate'
                report = root / 'report.json'
                scheduled = list(phases) * (number - 1) + list(phases[:phases.index(phase) + 1])
                captured = iter(enumerate(scheduled))
                cases = {project['id']: (project, source), 'later': (dict(project, id='later'), source)}

                def extract(_source, _archive, destination):
                    destination.mkdir()
                    (destination / project['header']).write_bytes(
                        bytes.fromhex(project['header_rebuild']['before_hex']))
                    return destination

                def capture(command, cwd, _environment, _timeout):
                    if command == project['configure']:
                        return b'configured\n', b'', 0, None, False
                    self.assertEqual((cwd.parent / 'bin' / 'make').resolve(), oracle)
                    slot, observed_phase = next(captured)
                    if observed_phase in ('fresh', 'rebuild'):
                        stamp = 10 if observed_phase == 'fresh' else 20
                        for name in project['watched']:
                            output = cwd / name
                            output.write_bytes(b'\x7fELF' + observed_phase.encode())
                            os.utime(output, ns=(stamp, stamp))
                    if slot == len(scheduled) - 1:
                        return failure
                    return stdout[observed_phase], b'', 0, None, False

                with (
                    patch.object(i, 'project_profiles', return_value=cases),
                    patch.object(i, 'archive_for', return_value=root / 'source.tar.gz'),
                    patch.object(i, 'extract', side_effect=extract) as extracted,
                    patch.object(h, 'executable_identity', return_value={}),
                    patch.object(h, 'capture', side_effect=capture) as executed,
                ):
                    status = i.main(['--oracle', str(oracle), '--candidate', str(candidate),
                                     '--report', str(report), '--stop-on-unexpected-gnu'],
                                    verify_reference=lambda _path: {'profile_id': 'test'})

                self.assertEqual(status, 1)
                self.assertEqual(executed.call_count, 1 + len(scheduled))
                extracted.assert_called_once()
                retained = json.loads(report.read_bytes())
                self.assertFalse(retained['passed'])
                self.assertFalse(Path(retained['runtime_root']).exists())
                [row] = retained['projects']
                self.assertEqual(row['unexpected_gnu'], {'run': number, 'phase': phase})
                self.assertEqual([len(run['parts']) for run in row['runs']],
                                 [len(phases)] * (number - 1) + [phases.index(phase) + 1])
                part = row['runs'][-1]['parts'][-1]
                raw = json.loads(records.restore(part, base=report.parent))
                self.assertEqual((raw['stdout_hex'], raw['stderr_hex'], raw['returncode'], raw['limit'],
                                  raw['leftover_processes']), (failure[0].hex(), failure[1].hex(), *failure[2:]))
                self.assertEqual(raw.get('filesystem_complete', True), failure[2] == 0)

    def test_failed_configure_is_indexed_and_restores_from_a_relocated_bundle(self):
        plan = json.loads(i.MANIFEST.read_text())
        project, _ = i.project_profiles(plan)['gzip-1.14']
        failure = (b'configure output\xff\n', b'compiler unavailable\n', 2, None, False)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original = root / 'original'
            report = original / 'report.json'
            fixture = root / 'fixture'
            fixture.mkdir()
            with (
                patch.object(i, 'archive_for', return_value=root / 'source.tar.gz'),
                patch.object(i, 'extract', return_value=fixture) as extract,
                patch.object(h, 'executable_identity', return_value={}),
                patch.object(h, 'capture', return_value=failure) as capture,
                patch.object(i, 'campaign') as campaign,
            ):
                status = i.main(['--case', project['id'], '--case', 'gzip-1.14-parallel-fifo',
                                 '--oracle', str(root / 'oracle'), '--candidate', str(root / 'candidate'),
                                 '--report', str(report)],
                                verify_reference=lambda _path: {'profile_id': 'test'})

            self.assertEqual(status, 1)
            capture.assert_called_once()
            self.assertEqual(capture.call_args.args[:2], (project['configure'], fixture))
            extract.assert_called_once()
            campaign.assert_not_called()

            archive = shutil.make_archive(str(root / 'bundle'), 'zip', original)
            shutil.rmtree(original)
            relocated = root / 'download'
            shutil.unpack_archive(archive, relocated)
            result = json.loads((relocated / report.name).read_bytes())
            self.assertFalse(result['passed'])
            self.assertEqual(result['error'], 'common configure preparation failed')
            self.assertFalse(Path(result['runtime_root']).parent.exists())
            self.assertEqual(len(result['projects']), 1)
            [row] = result['projects']
            part = row['preparation']
            self.assertEqual(row, {'id': project['id'], 'preparation': part,
                                   'runs': [], 'differences': [], 'passed': False})
            self.assertFalse(Path(part['path']).exists())
            self.assertEqual(json.loads(records.restore(part, base=relocated)), {
                'stdout_hex': failure[0].hex(), 'stderr_hex': failure[1].hex(),
                'status': 2, 'limit': None, 'leftovers': False,
            })

    def test_configuration_stop_is_opt_in(self):
        project, _source = i.project_profiles(json.loads(i.MANIFEST.read_text()))['busybox-1.37.0']
        failure = (b'partial\n', b'configure error\n', 2, None, False)
        for guarded, runs in ((False, 3), (True, 1)):
            with self.subTest(guarded=guarded), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                fixture, runtime, parts = (root / name for name in ('fixture', 'runtime', 'parts'))
                for directory in (fixture, runtime, parts):
                    directory.mkdir()
                oracle, candidate = root / 'oracle', root / 'candidate'
                with patch.object(h, 'capture', return_value=failure) as capture:
                    row = i.configuration_campaign(project, fixture, runtime, [oracle, oracle, candidate], parts,
                                                   stop_on_unexpected_gnu=guarded)
                self.assertEqual(capture.call_count, runs)
                self.assertFalse(row['passed'])
                self.assertEqual(row.get('unexpected_gnu'),
                                 {'run': 1, 'phase': 'configuration'} if guarded else None)
                part = row['runs'][0]['parts'][0]
                raw = json.loads(records.restore(part, base=root))
                self.assertEqual(raw['returncode'], failure[2])
                self.assertEqual(raw.get('filesystem_complete', True), not guarded)

    def test_link_retry_checks_each_phase_and_preserves_failure_evidence(self):
        plan = json.loads(i.MANIFEST.read_text())
        project, _ = i.project_profiles(plan)['lua-5.4.9']
        phases = ('fresh', 'failed-link', 'retry', 'noop', 'smoke')
        smoke = bytes.fromhex(project['header_rebuild']['fresh_smoke_stdout_hex'])
        for fault, expected_phase in (
            ('none', None), ('succeeded', 'failed-link'), ('wrong-error', 'failed-link'),
            ('leftover', 'failed-link'), ('timeout', 'failed-link'), ('stale', 'failed-link'),
            ('object', 'failed-link'), ('bad-retry', 'retry'), ('freshened', 'noop'),
            ('bad-smoke', 'smoke'), ('different-input', 'fresh'), ('candidate-only', 'failed-link'),
        ):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                fixture, runtime = root / 'fixture', root / 'runtime'
                fixture.mkdir()
                runtime.mkdir()
                runs = []

                def capture(command, work, _environment, _timeout):
                    engine, slot = divmod(len(runs), len(phases))
                    phase = phases[slot]
                    runs.append(phase)
                    problem = fault if engine == 1 else 'none'
                    if fault == 'candidate-only' and engine == 2:
                        problem = 'wrong-error'
                    src = work / 'src'
                    lua = src / 'lua'
                    self.assertEqual('CC=/usr/bin/false' in command, phase == 'failed-link')
                    if phase == 'fresh':
                        src.mkdir()
                        for name in ('lua.o', 'luac.o', 'lapi.o', 'extra.o', 'luac', 'liblua.a'):
                            (src / name).write_bytes(b'input')
                        if problem == 'different-input':
                            (src / 'extra.o').write_bytes(b'other')
                    if phase in ('fresh', 'retry'):
                        self.assertFalse(lua.exists())
                        lua.write_bytes(b'\x7fELF' + (b'wrong' if phase == 'retry' and problem == 'bad-retry' else b'lua'))
                        lua.chmod(0o755)
                    if phase == 'failed-link':
                        self.assertFalse(lua.exists())
                        if problem == 'stale':
                            lua.write_bytes(b'partial')
                        if problem == 'object':
                            os.utime(src / 'extra.o', (100, 100))
                        return (b'', b'other' if problem == 'wrong-error' else i.LUA_LINK_ERROR,
                                0 if problem == 'succeeded' else 2,
                                'wall' if problem == 'timeout' else None, problem == 'leftover')
                    if phase == 'noop' and problem == 'freshened':
                        os.utime(lua, (200, 200))
                    if phase == 'smoke':
                        self.assertEqual(command, project['smoke'])
                        return b'wrong' if problem == 'bad-smoke' else smoke, b'', 0, None, False
                    return b'', b'', 0, None, False

                with patch.object(h, 'capture', side_effect=capture):
                    result = i.link_retry_campaign(project, fixture, runtime,
                                                   [root / 'gnu', root / 'gnu', root / 'candidate'], plan, root)
                self.assertEqual(result['passed'], expected_phase is None)
                if fault == 'candidate-only':
                    self.assertNotIn('unexpected_gnu', result)
                    self.assertEqual(runs, list(phases) * 2 + ['fresh', 'failed-link'])
                    self.assertTrue(result['runs'][-1]['errors'])
                elif expected_phase:
                    self.assertEqual(result['unexpected_gnu'], {'run': 2, 'phase': expected_phase})
                    self.assertEqual(runs, list(phases) + list(phases[:phases.index(expected_phase) + 1]))
                else:
                    self.assertEqual(runs, list(phases) * 3)
                    for run in result['runs']:
                        self.assertEqual(run['retained_before'], run['retained_after_failure'])
                        self.assertEqual(run['retained_before'], run['retained_after_retry'])
                        self.assertEqual(run['recovered'], run['noop'])
                self.assertEqual(sum(len(r['parts']) for r in result['runs']), len(runs))
                for run in result['runs']:
                    for part in run['parts']:
                        self.assertIn('filesystem', json.loads(records.restore(part)))

    def test_link_retry_limits_compiler_overrides_to_explicit_lua_profiles(self):
        for extra in (
            ['--case', 'xxhash-0.8.3'],
            ['--bootstrap-only'],
            ['--cc', '/usr/bin/cc'],
            ['--cc', '/usr/bin/cc', '--case', 'lua-5.4.9', '--case', 'xxhash-0.8.3'],
        ):
            with self.subTest(extra=extra), patch.object(i, 'archive_for') as archive, \
                    patch('sys.stderr', new_callable=io.StringIO), self.assertRaises(SystemExit):
                i.main(['--link-retry', *extra])
            archive.assert_not_called()

    def test_link_retry_routes_the_explicit_compiler_to_both_lua_profiles(self):
        plan = json.loads(i.MANIFEST.read_text())
        profiles = i.project_profiles(plan)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            compiler = root / 'compiler $tool'
            compiler.touch(mode=0o755)
            report = root / 'report.json'

            def extract(_source, _archive, destination):
                destination.mkdir(parents=True)
                return destination

            with (
                patch.object(i, 'archive_for', return_value=root / 'source.tar.gz') as archive,
                patch.object(i, 'extract', side_effect=extract),
                patch.object(i, 'link_retry_campaign',
                             side_effect=lambda p, *a, **kw: {'id': p['id'], 'passed': True}) as retry,
                patch.object(h, 'executable_identity', side_effect=lambda path: {'path': str(path)}),
            ):
                selection = [arg for name in i.LUA_PROFILES for arg in ('--case', name)]
                status = i.main(['--link-retry', *selection, '--cc', str(compiler), '--report', str(report)],
                                verify_reference=lambda _path: {'profile_id': 'test'})

            self.assertEqual(status, 0)
            archive.assert_called_once_with(profiles[i.LUA_PROFILES[0]][1], i.ROOT / '.tools/integration')
            for name, call in zip(i.LUA_PROFILES, retry.call_args_list, strict=True):
                project = profiles[name][0]
                command = [f"CC='{root}/compiler $$tool' -std=gnu99" if arg.startswith('CC=') else arg
                           for arg in project['args']]
                self.assertEqual(call.args[0], dict(project, args=command))
                self.assertFalse(call.kwargs['mixed'])
            saved = json.loads(report.read_text())
            self.assertEqual(saved['compiler'], {'path': str(compiler)})
            self.assertEqual([row['id'] for row in saved['projects']], list(i.LUA_PROFILES))

    def test_lua_member_plan_checks_the_query_and_preserves_the_recovered_files(self):
        command = ['make', '-j2', '--jobserver-style=pipe', 'AR=ar rcsD', 'linux']
        local = [*command[:-2], '-C', 'src', 'AR=ar', 'ARFLAGS=rcsD', '-W', 'liblua.a']
        search = [*command[:-1], '-f', 'src/Makefile', 'VPATH=src', 'BASE_O=src/lapi.o src/lcode.o',
                  'ARFLAGS=', '-n', '-W', 'liblua.a']
        changed = [*search[:-2], 'GPATH=src', '-W', 'src/lcode.o']
        member = b'ar rcsD  src/liblua.a src/lapi.o\n'
        rebuild = b'ar rcsD src/liblua.a src/lapi.o src/lcode.o\nranlib src/liblua.a\n'
        goals = ['liblua.a(lapi.o)', 'liblua.a']
        expected = {
            'lua-archive-assumed-query': ([*local, '-q', 'lua'], 1, b''),
            'lua-archive-member-plan': ([*local, '-n', 'liblua.a(lapi.o)', 'lua'], 0, b'ar rcsD liblua.a lapi.o\n'),
            'lua-archive-vpath-plan': ([*search, *goals], 0,
                                       b'ar rcsD  liblua.a src/lapi.o\n'
                                       b'ar rcsD liblua.a src/lapi.o src/lcode.o\nranlib liblua.a\n'),
            'lua-archive-gpath-plan': ([*search, 'GPATH=src', *goals], 0, member),
            'lua-archive-gpath-rebuild': ([*changed, '-W', 'liblua.a', *goals], 0, member + rebuild),
            'lua-archive-gpath-old': ([*changed, '-o', 'liblua.a', *goals], 0, member),
            'lua-archive-gpath-cached': ([*changed, '-W', 'liblua.a', 'liblua.a', *goals], 0, member),
        }
        for fault in (None, 'relink', 'touch', 'extra', 'missing-rebuild', 'wrong-path',
                      'skip-stale', 'rebuild-old', 'rebuild-cached'):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                (work / 'src').mkdir()
                for name in ('lua', 'luac', 'lua.o', 'lapi.o', 'lcode.o', 'liblua.a'):
                    (work / 'src' / name).touch()
                original = h.snapshot({'work': work})
                calls = []

                def step(label, args, *, expected_status):
                    calls.append(label)
                    arguments, status, output = expected[label]
                    self.assertEqual((args, expected_status), (arguments, status))
                    if label == 'lua-archive-member-plan':
                        if fault == 'relink':
                            output += b'cc -o lua lua.o liblua.a\n'
                        if fault == 'touch':
                            os.utime(work / 'src/liblua.a', ns=(0, 0))
                        if fault == 'extra':
                            (work / 'extra').touch()
                    if fault == 'missing-rebuild' and label == 'lua-archive-vpath-plan':
                        output = b'ar rcsD  liblua.a src/lapi.o\n'
                    if fault == 'wrong-path' and label == 'lua-archive-gpath-plan':
                        output = output.replace(b'src/liblua.a', b'liblua.a')
                    if fault == 'skip-stale' and label == 'lua-archive-gpath-rebuild':
                        output = member
                    if (fault, label) in (('rebuild-old', 'lua-archive-gpath-old'),
                                         ('rebuild-cached', 'lua-archive-gpath-cached')):
                        output += rebuild
                    return h.Observation(output, b'', expected_status, None, h.snapshot({'work': work}))

                if fault:
                    with self.assertRaisesRegex(h.HarnessError, 'lua-archive-'):
                        i.check_lua_archive_age(step, work, original, command)
                else:
                    witness = i.check_lua_archive_age(step, work, original, command)
                    self.assertEqual(witness['commands'], {name: run[0] for name, run in expected.items()})
                    self.assertEqual(len(witness['retained']), 6)
                    self.assertEqual(calls, list(expected))

    def test_missing_output_recovery_selects_only_the_reviewed_profiles(self):
        cases = i.project_profiles(json.loads(i.MANIFEST.read_text()))
        enabled = {name: profile['missing_output_recovery']
                   for name, (profile, _) in cases.items() if 'missing_output_recovery' in profile}
        self.assertEqual(enabled, {
            'lua-5.4.9': {
                'output': 'src/lua',
                'preserve': ['src/lua.o', 'src/lapi.o', 'src/luac.o', 'src/liblua.a', 'src/luac'],
            },
            'zlib-1.3.2-parallel-relink': {
                'output': 'libz.a', 'relink': ['example', 'minigzip'],
                'preserve': ['adler32.o', 'example.o', 'minigzip.o'],
            },
        })
        parallel, source = cases['zlib-1.3.2-parallel-relink']
        self.assertIs(source, cases['zlib-1.3.2'][0])
        self.assertEqual(parallel['configure'], ['/bin/sh', './configure', '--static'])
        self.assertEqual(parallel['args'][:3], ['-j3', '--jobserver-style=fifo', '--output-sync=target'])
        self.assertEqual(parallel['expected_build_stdout_hex'], '')
        self.assertEqual(parallel['expected_build_stderr_hex'], '')

    def test_only_fifo_gnu_patch_recovers_the_generated_configuration_header(self):
        plan = json.loads(i.MANIFEST.read_text())
        cases = i.project_profiles(plan)
        self.assertEqual([name for name, (project, _) in cases.items() if project.get('recover_config_header')],
                         ['patch-2.8-parallel-fifo'])
        fifo, serial = cases['patch-2.8-parallel-fifo']
        self.assertIs(serial, cases['patch-2.8'][0])
        self.assertEqual(fifo['header'], 'config.h')
        self.assertEqual(fifo['watched'], ['src/version.o', 'src/patch'])

    def test_archive_recovery_requires_relinked_consumers_and_unmodified_objects(self):
        action = {'output': 'libx.a', 'relink': ['left', 'right'], 'preserve': ['one.o']}
        for fault in ('none', 'unchanged', 'older', 'object', 'content', 'noop'):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                archive = work / 'libx.a'
                archive.write_bytes(b'!<arch>\n')
                for name in ('left', 'right', 'one.o', 'other.o'):
                    (work / name).write_bytes(b'\x7fELF')
                for path in work.iterdir():
                    os.utime(path, (100, 100))
                files = h.snapshot({'work': work})

                phases = []

                def recover(label, command):
                    phases.append(label)
                    self.assertEqual(command, ['make', 'static'])
                    if label == 'recovery-noop':
                        if fault == 'noop':
                            os.utime(work / 'left', (300, 300))
                        return h.Observation(b'', b'', 0, None, h.snapshot({'work': work}))
                    self.assertFalse(archive.exists())
                    archive.write_bytes(b'!<arch>\n')
                    os.utime(archive, (200, 200))
                    os.utime(work / 'left', (210, 210))
                    if fault != 'unchanged':
                        stamp = 150 if fault == 'older' else 210
                        os.utime(work / 'right', (stamp, stamp))
                    if fault == 'object':
                        os.utime(work / 'other.o', (250, 250))
                    if fault == 'content':
                        archive.write_bytes(b'!<arch>\nchanged')
                        os.utime(archive, (200, 200))
                    return h.Observation(b'', b'', 0, None, h.snapshot({'work': work}))

                witness = {}
                errors = i.recover_missing_output(recover, work, files, action, ['make', 'static'], witness)
                self.assertEqual(phases, ['recover-missing-output', 'recovery-noop'])
                self.assertTrue(witness['absent'])
                self.assertEqual(set(witness['preserved_before']), {'one.o', 'other.o'})
                if fault in ('unchanged', 'older'):
                    self.assertEqual(errors, ['missing or stale archive rebuild: right'])
                elif fault == 'noop':
                    self.assertEqual(errors, ['no-op modified the recovered archive build'])
                elif fault != 'none':
                    self.assertEqual(errors, ['missing-output recovery changed output bytes, modes or retained files'])
                else:
                    self.assertEqual(errors, [])
                    self.assertEqual(witness['before'], witness['after'])

    def test_clean_rebuild_runs_for_only_the_reviewed_profiles(self):
        cases = i.project_profiles(json.loads(i.MANIFEST.read_text()))
        enabled = {name: profile['clean_rebuild']
                   for name, (profile, _) in cases.items() if 'clean_rebuild' in profile}
        self.assertEqual(set(enabled), {'xxhash-0.8.3', 'gnu-make-4.4.1-parallel-fifo'})
        self.assertEqual(enabled['xxhash-0.8.3']['stdout_lines'][-1], 'cleaning completed')
        self.assertIn('@MAKE@ -C tests/collisions clean', enabled['xxhash-0.8.3']['stdout_lines'])
        gnu = enabled['gnu-make-4.4.1-parallel-fifo']
        self.assertEqual(gnu['stdout_lines'], ['Making clean in lib', 'Making clean in po', 'Making clean in doc'])
        self.assertIn('src/.deps/*.Po', gnu['retain_build_files'])

    def test_clean_retention_matches_anchored_regular_files(self):
        files = {'work/src/.deps/first.Po': {'type': 'file'},
                 'work/src/.deps/.dirstamp': {'type': 'file'},
                 'work/src/other/second.Po': {'type': 'file'},
                 'work/sub/work/src/.deps/third.Po': {'type': 'file'},
                 'work/src/.deps/link': {'type': 'symlink'}}
        self.assertEqual(i.clean_retained_paths(files, ['src/.deps/*.Po', 'src/.deps/.dirstamp']),
                         {'work/src/.deps/first.Po', 'work/src/.deps/.dirstamp'})
        for pattern in ('src/.deps/missing', 'src/.deps/link', '../outside'):
            with self.subTest(pattern=pattern), self.assertRaises(h.HarnessError):
                i.clean_retained_paths(files, [pattern])

    def test_shared_zlib_profile_uses_the_pinned_archive_and_safe_install(self):
        plan = json.loads(i.MANIFEST.read_text())
        cases = i.project_profiles(plan)
        zlib, source = cases['zlib-1.3.2']
        shared, pinned = cases['zlib-1.3.2-staged-shared']
        self.assertIs(zlib, source)
        self.assertIs(pinned, source)
        self.assertEqual(zlib['configure'][-1], '--static')
        self.assertEqual(shared['configure'][-2:], ['--shared', '--prefix=/usr'])
        self.assertEqual(i.STAGED_INSTALL_ARGS, ('DESTDIR=stage', 'LDCONFIG=:', 'install'))
        self.assertEqual(shared['archive_sha256'], source['archive_sha256'])
        self.assertEqual(shared['license_sha256'], source['license_sha256'])
        self.assertIn('libz.so.1.3.2', shared['watched'])
        witness = i.MANIFEST.parent / i.safe_name(shared['staged_install']['witness'])
        self.assertTrue(witness.is_file())
        self.assertNotEqual(shared['smoke_stdout_hex'],
                            shared['header_rebuild']['fresh_smoke_stdout_hex'])

    def test_install_retry_checks_partial_payload_and_recovers_before_the_final_smoke(self):
        plan = json.loads(i.MANIFEST.read_text())
        shared, _ = i.project_profiles(plan)[i.ZLIB_SHARED]
        staged = shared['staged_install']
        removed = staged['uninstall']['removed']
        change = shared['header_rebuild']
        phases = ('fresh', 'fresh-install', 'fresh-smoke', 'noop', 'rebuild', 'install', 'smoke',
                  'uninstall', 'failed-install', 'reinstall', 'reinstall-noop', 'reinstall-smoke')
        install_out = bytes.fromhex(staged['stdout_hex'])
        install_error = (b"mkdir: cannot create directory 'stage/usr/include': File exists\n"
                         b"cp: target 'stage/usr/include': Not a directory\n"
                         b"make: *** [Makefile:346: install] Error 1\n")
        for fault, engine, expected_phase in (
            ('none', 0, None), ('success', 0, 'failed-install'), ('wrong-output', 0, 'failed-install'),
            ('wrong-error', 1, 'failed-install'), ('child', 0, 'failed-install'), ('limit', 0, 'failed-install'),
            ('partial', 0, 'failed-install'), ('blocker', 0, 'failed-install'), ('marker', 0, 'failed-install'),
            ('object', 0, 'failed-install'), ('mode', 0, 'reinstall'), ('link', 0, 'reinstall-noop'),
            ('touched', 2, 'reinstall-noop'), ('smoke', 0, 'reinstall-smoke'),
        ):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                fixture, runtime = root / 'fixture', root / 'runtime'
                fixture.mkdir()
                runtime.mkdir()
                (fixture / 'zlib.h').write_bytes(bytes.fromhex(change['before_hex']))
                launches = []

                def capture(command, work, _environment, _timeout):
                    driver, slot = divmod(len(launches), len(phases))
                    phase = phases[slot]
                    launches.append(phase)
                    problem = fault if driver == engine else None
                    stage = work / 'stage'
                    include = stage / 'usr/include'
                    library = stage / 'usr/lib/libz.so.1.3.2'
                    if phase.endswith('smoke'):
                        self.assertEqual(Path(command[1]).name, staged['witness'])
                        self.assertFalse((library.parent / '.integration-keep').exists())
                        output = bytes.fromhex(change['fresh_smoke_stdout_hex'] if phase == 'fresh-smoke'
                                               else shared['smoke_stdout_hex'])
                        if phase == 'reinstall-smoke' and problem == 'smoke':
                            output = b'wrong version'
                        return output, b'', 0, None, False
                    self.assertEqual(command[1:1 + len(shared['args'])], shared['args'])
                    if phase in ('fresh', 'rebuild'):
                        for name in shared['watched']:
                            target = work / name
                            target.write_bytes(b'!<arch>\n' if name.endswith('.a') else b'\x7fELF')
                            stamp = 10 if phase == 'fresh' else 20
                            os.utime(target, ns=(stamp, stamp))
                    if phase == 'uninstall':
                        self.assertEqual(command[-3:], [*i.STAGED_INSTALL_ARGS[:-1], 'uninstall'])
                        for name in removed:
                            (stage / name).unlink()
                    elif phase.endswith('install'):
                        self.assertEqual(command[-3:], list(i.STAGED_INSTALL_ARGS))
                        self.assertEqual(include.is_file(), phase == 'failed-install')
                        if phase == 'reinstall':
                            self.assertFalse(include.exists())
                        for name in removed:
                            if include.is_file() and name.startswith('usr/include/'):
                                continue
                            output = stage / name
                            output.parent.mkdir(parents=True, exist_ok=True)
                            output.unlink(missing_ok=True)
                            if name in ('usr/lib/libz.so', 'usr/lib/libz.so.1'):
                                output.symlink_to(library.name)
                            else:
                                output.write_bytes(name.encode())
                        if phase == 'failed-install':
                            if problem == 'partial':
                                library.unlink()
                            for key, path in [('blocker', include), ('marker', library.parent / '.integration-keep'),
                                              ('object', work / 'adler32.lo')]:
                                if problem == key:
                                    os.utime(path, ns=(77, 77))
                            return (b'' if problem == 'wrong-output' else install_out,
                                    b'wrong' if problem == 'wrong-error' else install_error,
                                    0 if problem == 'success' else 2, 'wall' if problem == 'limit' else None,
                                    problem == 'child')
                        if phase == 'reinstall' and problem == 'mode':
                            library.chmod(0o700)
                        return install_out, b'', 0, None, False
                    else:
                        self.assertEqual(command[-1], 'all')
                        if phase == 'reinstall-noop' and problem in ('link', 'touched'):
                            path = library.parent / 'libz.so' if problem == 'link' else library
                            os.utime(path, ns=(88, 88), follow_symlinks=False)
                    return b'', b'', 0, None, False

                with patch.object(h, 'capture', side_effect=capture):
                    row = i.campaign(shared, fixture, runtime, [root / 'gnu', root / 'gnu', root / 'candidate'],
                                     plan, root, install_retry=True)
                self.assertEqual(row['passed'], expected_phase is None)
                if expected_phase:
                    self.assertEqual(launches, list(phases) * engine + list(phases[:phases.index(expected_phase) + 1]))
                    self.assertEqual(row.get('unexpected_gnu'),
                                     {'run': engine + 1, 'phase': expected_phase} if engine < 2 else None)
                else:
                    self.assertEqual(launches, list(phases) * 3)
                    for run in row['runs']:
                        witness = run['staged_reinstall_witness']
                        self.assertEqual(witness['blocker']['before'], witness['blocker']['after'])
                        self.assertEqual(set(witness['noop_payload']), set(removed))
                        self.assertEqual(witness['reinstalled_payload'], witness['noop_payload'])
                self.assertEqual(sum(len(run['parts']) for run in row['runs']), len(launches))
                raw = json.loads(records.restore(row['runs'][-1]['parts'][phases.index('failed-install')]))
                self.assertEqual(raw['returncode'], 0 if fault == 'success' else 2)
                if fault in ('success', 'child', 'limit'):
                    self.assertFalse(raw['filesystem_complete'])
                elif fault == 'none':
                    self.assertEqual(bytes.fromhex(raw['stderr_hex']), install_error)
                    self.assertEqual(raw['filesystem']['work/stage/usr/include']['type'], 'file')
                    self.assertIn('work/stage/usr/lib/libz.so', raw['filesystem'])
                    self.assertNotIn('work/stage/usr/include/zlib.h', raw['filesystem'])

    def test_install_retry_never_replaces_a_directory_beyond_the_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / 'work'
            (work / 'stage').mkdir(parents=True)
            outside = Path(tmp) / 'outside'
            (outside / 'include').mkdir(parents=True)
            (work / 'stage/usr').symlink_to(outside)
            with self.assertRaisesRegex(h.HarnessError, 'real staged include directory'):
                i.blocked_install(self.fail, work, {}, [], {})
            self.assertTrue((outside / 'include').is_dir())
            self.assertEqual(list((outside / 'include').iterdir()), [])

    def test_install_retry_only_accepts_the_staged_shared_profile(self):
        for extra in (['--case', 'zlib-1.3.2'], ['--bootstrap-only'], ['--link-retry']):
            with self.subTest(extra=extra), patch.object(i, 'archive_for') as archive, \
                    patch('sys.stderr', new_callable=io.StringIO), self.assertRaises(SystemExit):
                i.main(['--install-retry', *extra])
            archive.assert_not_called()

    def test_consumer_checks_dependency_origins_rebuild_and_physical_noop(self):
        for fault, message in (
                ('none', None), ('fallback', 'both staged headers'), ('extra', 'beyond its outputs'),
                ('stale', 'replace the archive'), ('rewrite', 'rewrote completed outputs'),
                ('replaced', 'modified the existing consumer')):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp) / 'work'
                for name in i.CONSUMER_INPUTS:
                    path = work / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b'initial')
                command = ['make', '-rR', '-C', 'consumer', 'check']
                calls = []

                def snapshot():
                    return h.snapshot({'work': work})

                def step(label, arguments, timeout):
                    calls.append(label)
                    if label in ('consumer-fresh', 'consumer-rebuild'):
                        self.assertEqual(arguments, command)
                        incremental = label == 'consumer-rebuild'
                        deps = (b'check.o: check.c ../stage/usr/include/zlib.h ' + b'\\\n'
                                + b' ../stage/usr/include/zconf.h\n')
                        if fault == 'fallback':
                            deps = deps.replace(b'../stage/usr', b'/usr')
                        for name in i.CONSUMER_FILES:
                            file = work / name
                            payload = b'\x7fELF' + label.encode()
                            if fault == 'stale' and name.endswith('.o'):
                                payload = b'\x7fELFold'
                            file.write_bytes(deps if name.endswith('.d') else payload)
                            file.chmod(0o755 if name.endswith('/check') else 0o644)
                            stamp = i.SOURCE_TIME + int(incremental) * 1_000_000_000
                            os.utime(file, ns=(stamp, stamp))
                        if fault == 'extra':
                            (work / 'extra').touch()
                    elif label == 'consumer-noop':
                        self.assertEqual(arguments, command)
                        if fault == 'rewrite':
                            (work / 'consumer/check.o').touch()
                    else:
                        self.assertEqual(arguments, ['./consumer/check'])
                    return h.Observation(b'', b'', 0, None, snapshot(), False)

                def campaign():
                    fresh = i.staged_consumer(step, work, snapshot(), command)
                    (work / 'stage/usr/lib/libz.a').write_bytes(b'changed archive')
                    if fault == 'replaced':
                        (work / 'consumer/check').touch()
                    return i.staged_consumer(step, work, snapshot(), command, previous=fresh)

                if message is not None:
                    with self.assertRaisesRegex(h.HarnessError, message):
                        campaign()
                else:
                    witness = campaign()
                    self.assertEqual(calls, ['consumer-fresh', 'consumer-fresh-run', 'consumer-retained',
                                             'consumer-rebuild', 'consumer-rebuild-run', 'consumer-noop'])
                    self.assertEqual(set(witness['outputs']), set(i.CONSUMER_FILES))

    def test_zlib_consumer_selects_only_the_full_staged_build(self):
        for extra in (['--case', 'zlib-1.3.2'], ['--bootstrap-only'], ['--install-retry'],
                      ['--link-retry'], ['--mixed-lua'], ['--cc', '/usr/bin/cc']):
            with self.subTest(extra=extra), patch.object(i, 'archive_for') as archive, \
                    patch('sys.stderr', new_callable=io.StringIO), self.assertRaises(SystemExit):
                i.main(['--zlib-consumer', *extra])
            archive.assert_not_called()

    def test_shared_zlib_consumer_routes_the_reviewed_fixture_and_is_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = root / 'fixture'
            fixture.mkdir()
            report = root / 'report.json'
            original = i.MANIFEST.parent / 'zlib-shared-consumer'
            with (
                patch.object(i, 'archive_for', return_value=root / 'source.tar.gz') as archive,
                patch.object(i, 'extract', return_value=fixture),
                patch.object(h, 'capture', return_value=(b'', b'', 0, None, False)),
                patch.object(h, 'executable_identity', side_effect=lambda path: {'path': str(path)}),
                patch.object(i, 'campaign', return_value={'id': i.ZLIB_SHARED, 'passed': True}) as campaign,
            ):
                self.assertEqual(i.main(['--zlib-shared-consumer', '--report', str(report)],
                                        verify_reference=lambda _path: {'profile_id': 'test'}), 0)
            archive.assert_called_once()
            self.assertEqual(campaign.call_args.args[0]['id'], i.ZLIB_SHARED)
            self.assertTrue(campaign.call_args.kwargs['zlib_consumer'])
            self.assertTrue(campaign.call_args.kwargs['shared_consumer'])
            for name in ('Makefile', 'check.c'):
                self.assertEqual((fixture / 'consumer' / name).read_bytes(), (original / name).read_bytes())
            self.assertEqual(json.loads(report.read_bytes())['classification'],
                             'staged zlib shared consumer and generated header dependencies')

        for extra in (['--zlib-consumer'], ['--case', 'zlib-1.3.2'], ['--bootstrap-only']):
            with (
                self.subTest(extra=extra),
                patch.object(i, 'archive_for') as archive,
                patch('sys.stderr', new_callable=io.StringIO),
                self.assertRaises(SystemExit),
            ):
                i.main(['--zlib-shared-consumer', *extra])
            archive.assert_not_called()

    def test_busybox_build_reuses_the_config_source_and_pins_the_reviewed_edits(self):
        cases = i.project_profiles(json.loads(i.MANIFEST.read_text()))
        config, source = cases['busybox-1.37.0']
        build, pinned = cases['busybox-1.37.0-executable']
        self.assertIs(config, source)
        self.assertIs(pinned, source)
        self.assertEqual(config['target'], 'defconfig')
        self.assertEqual(build['configuration']['args'][-1], 'allnoconfig')
        self.assertEqual(build['target'], 'busybox')
        self.assertEqual(build['smoke'], ['./busybox', 'printf', '%s\\n', 'rmake-busybox'])
        self.assertEqual(bytes.fromhex(build['smoke_stdout_hex']), b'rmake-busybox\n')
        self.assertEqual(set(build['configuration']['build']['replace_lines'].values()),
                         {'CONFIG_BUSYBOX=y', 'CONFIG_PRINTF=y', 'CONFIG_SHOW_USAGE=y'})
        self.assertEqual(i.build_snapshot_limits(config), {})
        self.assertEqual(i.build_snapshot_limits(build),
                         {'max_files': 8192, 'max_total_bytes': 48 * 1024 * 1024})
        for limits in ({'max_files': 8193}, {'max_total_bytes': True}, {'max_files': -1},
                       {'timeout': 180}, []):
            with self.subTest(limits=limits), self.assertRaisesRegex(h.HarnessError, 'snapshot limits'):
                i.build_snapshot_limits({'snapshot': limits})

    def test_configuration_edits_require_unique_lines_and_a_pinned_result(self):
        old = b'# CONFIG_APP is not set\nother=value\n'
        new = b'CONFIG_APP=y\nother=value\n'
        plan = {'path': '.config', 'replace_lines': {'# CONFIG_APP is not set': 'CONFIG_APP=y'},
                'sha256': hashlib.sha256(new).hexdigest()}
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            config = work / '.config'
            config.write_bytes(old)
            i.edit_configuration(work, plan)
            self.assertEqual(config.read_bytes(), new)
            for initial, expected in ((old * 2, 'exactly one'), (new, 'exactly one'),
                                      (old.replace(b'other=value', b'other=different'), 'reviewed build input')):
                config.write_bytes(initial)
                with self.assertRaisesRegex(h.HarnessError, expected):
                    i.edit_configuration(work, plan)
                self.assertEqual(config.read_bytes(), initial)
            outside = work / 'real'
            config.rename(outside)
            config.symlink_to(outside)
            with self.assertRaisesRegex(h.HarnessError, 'regular file'):
                i.edit_configuration(work, plan)

    def test_archive_cache_does_not_accept_changed_or_symlinked_sources(self):
        source = b'pinned bytes'
        project = {'id': 'unit', 'archive_sha256': hashlib.sha256(source).hexdigest()}
        with tempfile.TemporaryDirectory() as tmp, patch.object(i.urllib.request, 'urlopen') as network:
            root = Path(tmp)
            archive = root / 'unit.tar.gz'; archive.write_bytes(source)
            self.assertEqual(i.archive_for(project, root), archive)
            archive.write_bytes(b'changed')
            with self.assertRaisesRegex(h.HarnessError, 'digest'): i.archive_for(project, root)
            archive.unlink(); archive.symlink_to(root / 'missing')
            with self.assertRaisesRegex(h.HarnessError, 'symlink'): i.archive_for(project, root)
            network.assert_not_called()
        with self.assertRaisesRegex(h.HarnessError, 'identifier'):
            i.archive_for({'id': '../escape'}, Path('/not-written'))

    def test_rejected_cached_archive_replaces_an_existing_success_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / 'cache'
            cache.mkdir()
            archive = cache / 'xxhash-0.8.3.tar.gz'
            archive.write_bytes(b'not the pinned archive')
            report = root / 'report.json'
            previous_raw = root / 'report-raw-previous'
            previous_raw.mkdir()
            part = i.persist_part(previous_raw, 'output', {'status': 0})
            previous = {'id': 'xxhash-0.8.3', 'passed': True, 'input': part}
            report.write_text(json.dumps({'passed': True, 'projects': [previous]}))
            before = archive.stat()
            with (
                patch.object(i.urllib.request, 'urlopen') as network,
                patch.object(i.oracle, 'verify') as verify,
                patch.object(h, 'capture') as execute,
            ):
                with self.assertRaisesRegex(h.HarnessError, 'cached source archive digest changed'):
                    i.main(['--case', 'xxhash-0.8.3', '--cache', str(cache), '--report', str(report)])
            network.assert_not_called()
            verify.assert_not_called()
            execute.assert_not_called()
            result = json.loads(report.read_bytes())
            self.assertFalse(result['passed'])
            self.assertEqual(result['error'], 'cached source archive digest changed')
            self.assertEqual(result['requested_profiles'], ['xxhash-0.8.3'])
            self.assertEqual(result['projects'], [])
            self.assertEqual(json.loads(records.restore(part, base=root)), {'status': 0})
            self.assertEqual(set(root.iterdir()), {cache, report, previous_raw})
            self.assertEqual(list(cache.iterdir()), [archive])
            self.assertEqual(archive.read_bytes(), b'not the pinned archive')
            self.assertEqual((archive.stat().st_ino, archive.stat().st_mtime_ns), (before.st_ino, before.st_mtime_ns))

    def test_rejected_executable_identity_invalidates_only_an_existing_summary(self):
        for option, message in (('--candidate', 'executable not found or not executable'),
                                ('--cc', 'unable to obtain executable identity')):
            with self.subTest(option=option), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                executable = root / 'tool'
                if option == '--cc':
                    executable.write_bytes(b'#!/bin/sh\n[ "$1" != --version ] || exit 7\n')
                    executable.chmod(0o755)
                report = root / 'report.json'
                args = ['--case', 'lua-5.4.9', '--oracle', sys.executable,
                        option, str(executable), '--report', str(report)]
                # Only the source and oracle checks are stubbed. Run the real
                # identity probes before any extraction or project execution.
                with patch.object(i, 'archive_for'), patch.object(i, 'extract') as extract:
                    for previous in (False, True):
                        if previous:
                            report.write_text('{"passed": true}\n')
                        before = set(root.iterdir())
                        with self.assertRaisesRegex(h.HarnessError, message) as error:
                            i.main(args, verify_reference=lambda _: {'profile_id': 'test'})
                        extract.assert_not_called()
                        self.assertEqual(set(root.iterdir()), before)
                saved = json.loads(report.read_bytes())
                self.assertFalse(saved['passed'])
                self.assertEqual(saved['error'], str(error.exception))
                self.assertEqual(saved['requested_profiles'], ['lua-5.4.9'])
                self.assertEqual(saved['projects'], [])
                self.assertEqual(saved['oracle_only'], option == '--cc')

    def test_bootstrap_cli_reports_directory_blocking_cached_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / 'cache'
            archive = cache / 'zlib-1.3.2.tar.gz'
            archive.mkdir(parents=True)
            report = root / 'report.json'
            sentinel = b'{"previous": true}\n'
            report.write_bytes(sentinel)
            previous = report.stat()
            argv = [sys.executable, '-B', i.__file__, '--bootstrap-only',
                    '--case', 'zlib-1.3.2', '--cache', str(cache), '--report', str(report)]

            stdout, stderr, status, limit, leftovers = h.capture(argv, root, h.clean_environment(root), 5)
            self.assertEqual((stdout, status, limit, leftovers), (b'', 1, None, False))
            self.assertRegex(stderr, rb"\Aintegration: [^\n]*Is a directory[^\n]*zlib-1\.3\.2\.tar\.gz[^\n]*\n\Z")
            self.assertEqual(list(cache.iterdir()), [archive])
            self.assertEqual(list(archive.iterdir()), [])
            self.assertEqual(report.read_bytes(), sentinel)
            self.assertEqual((report.stat().st_ino, report.stat().st_mtime_ns), (previous.st_ino, previous.st_mtime_ns))
            self.assertEqual(set(root.iterdir()), {cache, report})

    def test_missing_primary_moves_to_fallback_and_retries_transient_dns(self):
        source = b'verified source'
        primary = 'https://example.invalid/primary'
        fallback = 'https://example.invalid/fallback'
        project = {'id': 'unit', 'archive_sha256': hashlib.sha256(source).hexdigest(),
                   'source_url': primary, 'fallback_url': fallback}
        with tempfile.TemporaryDirectory() as tmp, patch.object(i.urllib.request, 'urlopen') as network, \
                patch.object(i.oracle.time, 'sleep') as sleep:
            network.side_effect = [urllib.error.HTTPError(primary, 404, 'not found', {}, None),
                                   urllib.error.URLError(socket.gaierror(socket.EAI_AGAIN, 'temporary DNS')),
                                   reply(source)]
            cache = Path(tmp)
            result = i.archive_for(project, cache)
            self.assertEqual(result.read_bytes(), source)
            self.assertEqual(list(cache.iterdir()), [result])
            self.assertEqual([call.args[0] for call in network.call_args_list], [primary, fallback, fallback])
            sleep.assert_called_once_with(1)

    def test_truncated_response_retries_before_publishing_verified_bytes(self):
        source = b'verified source'
        primary = 'https://example.invalid/primary'
        project = {'id': 'unit', 'archive_sha256': hashlib.sha256(source).hexdigest(),
                   'source_url': primary}
        with tempfile.TemporaryDirectory() as tmp, patch.object(i.urllib.request, 'urlopen') as network, \
                patch.object(i.oracle.time, 'sleep') as sleep:
            network.side_effect = [reply(source[:-3], len(source)), reply(source, len(source))]
            cache = Path(tmp)
            result = i.archive_for(project, cache)
            self.assertEqual(result.read_bytes(), source)
            self.assertEqual(list(cache.iterdir()), [result])
            self.assertEqual([call.args[0] for call in network.call_args_list], [primary, primary])
            sleep.assert_called_once_with(1)

    def test_bad_integrity_does_not_try_the_fallback(self):
        project = {'id': 'unit', 'archive_sha256': hashlib.sha256(b'expected').hexdigest(),
                   'source_url': 'https://example.invalid/primary', 'fallback_url': 'https://example.invalid/fallback'}
        with tempfile.TemporaryDirectory() as tmp, patch.object(i.urllib.request, 'urlopen') as network:
            network.side_effect = [reply(b'incorrect', 9), reply(b'expected', 8)]
            with self.assertRaisesRegex(h.HarnessError, 'pinned size/digest'):
                i.archive_for(project, Path(tmp))
            network.assert_called_once()
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_archive_rejects_path_escape_special_files_and_escaping_links(self):
        for kind in ('path', 'special', 'link'):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp); archive = root / 'input.tar.gz'
                with tarfile.open(archive, 'w:gz') as output:
                    item = tarfile.TarInfo('../outside' if kind == 'path' else 'unit/item')
                    if kind == 'special': item.type = tarfile.FIFOTYPE
                    if kind == 'link': item.type = tarfile.SYMTYPE; item.linkname = '../../outside'
                    output.addfile(item, io.BytesIO(b''))
                with self.assertRaises((h.HarnessError, tarfile.TarError)):
                    i.extract({'topdir': 'unit'}, archive, root / 'extract')
                self.assertFalse((root / 'outside').exists())

    def test_smoke_requires_exact_bytes_status_and_process_bounds(self):
        expected = b'independent\n'
        good = h.Observation(expected, b'', 0, None, {})
        self.assertTrue(i.validate_smoke(good, expected))
        from dataclasses import replace
        for bad in (replace(good, stdout=b'wrong'), replace(good, stderr=b'warning'),
                    replace(good, returncode=2), replace(good, limit='timeout'),
                    replace(good, leftover_processes=True)):
            self.assertFalse(i.validate_smoke(bad, expected))

    def test_xxhash_manifest_runs_only_in_the_default_clean_rebuild_profile(self):
        plan = json.loads(i.MANIFEST.read_text())
        cases = i.project_profiles(plan)
        profiles = {name: project for name, (project, _) in cases.items()
                    if project.get('clean_rebuild', {}).get('manifest_smoke')}
        self.assertEqual(set(profiles), {'xxhash-0.8.3'})
        xxhash = profiles['xxhash-0.8.3']
        witness = xxhash['clean_rebuild']['manifest_smoke']
        self.assertTrue((i.MANIFEST.parent / i.safe_name(witness['script'])).is_file())
        self.assertIn(b'1 computed checksum did NOT match\n', bytes.fromhex(xxhash['smoke_stdout_hex']))
        self.assertNotIn(b'FAILED', bytes.fromhex(witness['verify_stdout_hex']))

    def test_noop_and_rebuild_freshness_are_independent_requirements(self):
        self.assertEqual(i.freshness_errors({'a': 10}, {'a': 10}, {'a': 11}), [])
        for noop, rebuilt in (({'a': 11}, {'a': 12}), ({'a': 10}, {'a': 10}), ({'a': 10}, {})):
            self.assertTrue(i.freshness_errors({'a': 10}, noop, rebuilt))

    def test_semantic_rebuild_requires_the_one_original_source_fragment(self):
        projects = {p['id']: p for p in json.loads(i.MANIFEST.read_text())['projects']}
        for name in ('lua-5.4.9', 'gzip-1.14', 'patch-2.8'):
            with self.subTest(project=name):
                project = projects[name]
                change = project['header_rebuild']
                old = bytes.fromhex(change['before_hex'])
                new = bytes.fromhex(change['after_hex'])
                self.assertNotEqual(bytes.fromhex(change['fresh_smoke_stdout_hex']),
                                    bytes.fromhex(project['smoke_stdout_hex']))
                self.assertEqual(i.rebuilt_header(project, b'prefix\n' + old + b'suffix'),
                                 b'prefix\n' + new + b'suffix')
                for content in (b'wrong upstream header', old + old, new):
                    with self.assertRaisesRegex(h.HarnessError, 'exactly one changed source fragment'):
                        i.rebuilt_header(project, content)

    def test_partial_raw_observation_is_preserved_with_checksums(self):
        with tempfile.TemporaryDirectory() as tmp:
            record = i.persist_part(Path(tmp), 'failure', {'stdout_hex': '00', 'status': 2})
            packed = Path(record['path']).read_bytes(); raw = records.restore(record)
            self.assertEqual(hashlib.sha256(packed).hexdigest(), record['sha256'])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), record['raw_sha256'])
            self.assertEqual(len(raw), record['raw_bytes'])
            self.assertEqual(json.loads(raw), {'stdout_hex': '00', 'status': 2})

    def test_lossless_shared_file_bytes_and_changed_blobs_are_detected(self):
        import base64
        data = b'\x00\xfforiginal bytes\n'
        value = {'filesystem': {'work/output': {'type': 'file', 'mode': 493,
                 'content': base64.b64encode(data).decode(), 'size': len(data),
                 'sha256': hashlib.sha256(data).hexdigest()}}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = i.persist_part(root, 'first', value)
            second = i.persist_part(root, 'second', value)
            self.assertEqual(len(list((root / 'blobs').iterdir())), 1)
            self.assertEqual(json.loads(records.restore(first)), value)
            self.assertEqual(records.restore(first), records.restore(second))
            blob = next((root / 'blobs').iterdir())
            blob.write_bytes(gzip.compress(b'changed', mtime=0))
            with self.assertRaisesRegex(h.HarnessError, 'blob digest'):
                records.restore(first)
            with self.assertRaisesRegex(h.HarnessError, 'blob changed'):
                i.persist_part(root, 'third', value)

    def test_report_part_restores_after_copying_the_bundle(self):
        import base64
        data = b'\x00\xffportable file\n'
        value = {'filesystem': {'work/output': {'type': 'file', 'mode': 493,
                 'content': base64.b64encode(data).decode(), 'size': len(data),
                 'sha256': hashlib.sha256(data).hexdigest()}}}
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'original'
            parts = source / 'report-raw-test'
            parts.mkdir(parents=True)
            record = i.persist_part(parts, 'fresh', value)
            self.assertEqual(Path(record['path']), parts / 'fresh.json.gz')
            self.assertEqual(record['bundle_path'], 'report-raw-test/fresh.json.gz')
            self.assertEqual(json.loads(records.restore(record)), value)
            report = source / 'report.json'
            report.write_text(json.dumps({'part': record}))

            relocated = Path(tmp) / 'download'
            shutil.copytree(source, relocated)
            shutil.rmtree(source)
            part = json.loads((relocated / report.name).read_text())['part']
            self.assertEqual(json.loads(records.restore(part, base=relocated)), value)
            legacy = {**part, 'path': part['bundle_path']}
            del legacy['bundle_path']
            self.assertEqual(json.loads(records.restore(legacy, base=relocated)), value)
            with self.assertRaisesRegex(h.HarnessError, 'escapes its bundle'):
                records.restore({**part, 'bundle_path': '../outside.json.gz'}, base=relocated)

    def test_archive_metadata_encoding_is_not_mistaken_for_a_file_blob(self):
        value = {'encoding': records.ENCODING, 'sha256': 'record digest', 'raw_bytes': 15}
        with tempfile.TemporaryDirectory() as tmp:
            record = i.persist_part(Path(tmp), 'metadata', value)
            self.assertEqual(json.loads(records.restore(record)), value)

    def test_unknown_project_never_downloads_or_runs_a_process(self):
        with patch.object(i.urllib.request, 'urlopen') as network, patch.object(h, 'capture') as execute:
            with self.assertRaises(SystemExit) as error: i.main(['--case', 'unreviewed'])
            self.assertEqual(error.exception.code, 2)
            network.assert_not_called(); execute.assert_not_called()

    def test_explicit_cc_changes_only_the_reviewed_xxhash_operand_and_report(self):
        plan = json.loads(i.MANIFEST.read_text())
        original, source = i.project_profiles(plan)['xxhash-0.8.3']
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            compiler = root / 'compiler $tool'
            compiler.write_bytes(b'test compiler')
            compiler.chmod(0o755)
            alias = root / 'compiler-alias'
            alias.symlink_to(compiler)
            fixture = root / 'fixture'
            fixture.mkdir()
            report = root / 'report.json'
            with (
                patch.object(i, 'archive_for', return_value=root / 'source.tar.gz') as archive,
                patch.object(i, 'extract', return_value=fixture),
                patch.object(i, 'campaign', return_value={'id': original['id'], 'passed': True}) as run,
                patch.object(h, 'executable_identity', side_effect=lambda path: {'path': str(path)}),
            ):
                status = i.main(['--case', original['id'], '--cc', str(alias), '--report', str(report)],
                                verify_reference=lambda _path: {'profile_id': 'test'})

            self.assertEqual(status, 0)
            archive.assert_called_once_with(source, i.ROOT / '.tools/integration')
            reviewed_args = original.get('args', plan['args'])
            expected_args = [f"CC='{compiler.parent}/compiler $$tool'" if arg.startswith('CC=') else arg
                             for arg in reviewed_args]
            self.assertEqual(run.call_args.args[0], dict(original, args=expected_args))
            saved = json.loads(report.read_bytes())
            self.assertEqual(saved['manifest'], plan)
            self.assertEqual(saved['compiler'], {'path': str(compiler)})
            self.assertEqual(saved['build_tools']['cc'], {'path': '/usr/bin/cc'})

    def test_autoconf_keeps_only_the_verified_configured_compiler_assignment(self):
        plan = json.loads(i.MANIFEST.read_text())
        cases = i.project_profiles(plan)
        for name in (*i.GZIP_PROFILES, *i.GNU_SDK_PROFILES):
            with self.subTest(profile=name), tempfile.TemporaryDirectory() as directory:
                program, subdir = i.AUTOCONF_COMPILERS[name]
                project, _ = cases[name]
                configured = i.with_compiler(project, plan, Path('/compiler path/cc'))
                expected = [arg for arg in project['args'] if not arg.startswith('CC=')]
                if name == i.GNU_SDK_FIFO:
                    expected[expected.index('CFLAGS=-O1 -g0')] += ' -Wno-string-compare'
                self.assertEqual(configured['args'], expected)
                self.assertIn('CC=/usr/bin/cc', project['args'])
                root = Path(directory)
                for path in ('Makefile', 'lib/Makefile', subdir):
                    makefile = root / path
                    makefile.parent.mkdir(parents=True, exist_ok=True)
                    makefile.write_text(f'CC = {program} -std=gnu23\n'
                                        "TESTS_ENVIRONMENT = \\\n  CC='$(CC)'\n")
                self.assertEqual(i.autoconf_compiler_binding(root, program, subdir), program + ' -std=gnu23')
                for assignment in ('CC = cc\n', f'CC = {program}\n',
                                   f'CC = {program} -std=gnu23\noverride CC := cc\n',
                                   f'CC = {program} -std=gnu23\nCC = cc\n'):
                    with self.subTest(assignment=assignment):
                        (root / 'lib/Makefile').write_text(assignment)
                        self.assertIsNone(i.autoconf_compiler_binding(root, program, subdir))

    def test_gnu_make_compiler_launcher_preserves_paths_and_argument_boundaries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prepare, runtime = root / 'prepare', root / 'runtime'
            compiler = root / "compiler ' $1"
            compiler.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            compiler.chmod(0o700)
            trace = runtime / 'trace'
            work = runtime / 'work/lib'
            for path in (prepare, trace, work):
                path.mkdir(parents=True)
            program, _ = i.AUTOCONF_COMPILERS[i.GNU_SDK_FIFO]
            launcher = i.autoconf_compiler_launcher(prepare, runtime, compiler, program)
            self.assertEqual((runtime / 'bin' / program).resolve(), launcher)
            args = ['-c', 'two words.c', '-o', 'out $1.o']
            for environment in ({}, {'RMAKE_CC_TRACE': str(trace)}):
                result = h.capture([str(launcher), *args], work, h.clean_environment(runtime, environment), 5)
                self.assertEqual(result, (('\n'.join(args) + '\n').encode(), b'', 0, None, False))
                self.assertEqual(i.read_compiler_calls(trace), [['lib', *args]] if environment else [])
                self.assertFalse(list(trace.iterdir()))

    def test_gnu_make_compiler_must_cover_all_objects_and_the_link_only_when_building(self):
        files = dict.fromkeys(('work/src/version.o', 'work/lib/other.o', 'work/make'))
        version = ['.', '-o', 'src/version.o', '-c', 'src/version.c']
        library = ['lib', '-c', '-o', 'other.o', 'other.c']
        link = ['.', '-o', 'make', 'src/version.o', 'lib/libgnu.a']
        calls = [version, library, link]
        for phase in ('fresh', 'rebuild'):
            i.check_make_compiler_calls(phase, calls, files)
            for invalid in (calls[1:], calls[:-1], calls + [link], [version, link],
                            [version, library, link[:-1]], [version[:-1], library, link]):
                with self.subTest(phase=phase, invalid=invalid), self.assertRaises(h.HarnessError):
                    i.check_make_compiler_calls(phase, invalid, files)
        for phase in ('noop', 'smoke', 'docstamp-stale-query'):
            i.check_make_compiler_calls(phase, [], files)
            with self.assertRaises(h.HarnessError):
                i.check_make_compiler_calls(phase, calls, files)

    def test_gnu_make_build_and_sdk_module_select_their_compilers_separately(self):
        for mode in ('build', 'fallback', 'sdk'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                compiler = root / 'clang with spaces'
                compiler.touch(mode=0o700)
                fixture = root / 'fixture'
                fixture.mkdir()
                report = root / 'report.json'
                sdk = mode == 'sdk'

                def configure(cmd, cwd, env, timeout):
                    self.assertEqual(env['CC'], '/usr/bin/cc' if sdk else 'rmake-gnu-make-cc')
                    for name in ('Makefile', 'lib/Makefile', 'doc/Makefile'):
                        path = cwd / name
                        path.parent.mkdir(exist_ok=True)
                        cc = '/usr/bin/cc' if mode == 'fallback' and name == 'doc/Makefile' else env['CC']
                        path.write_text(f'CC = {cc}\n')
                    return b'configured\n', b'', 0, None, False

                with (
                    patch.object(i, 'archive_for', return_value=root / 'source.tar.gz'),
                    patch.object(i, 'extract', return_value=fixture),
                    patch.object(h, 'capture', side_effect=configure),
                    patch.object(h, 'executable_identity', side_effect=lambda path: {'path': str(path)}),
                    patch.object(i, 'campaign', return_value={'id': i.GNU_SDK_FIFO, 'passed': True}) as campaign,
                ):
                    options = ['--gnu-sdk-module'] if sdk else []
                    status = i.main([*options, '--case', i.GNU_SDK_FIFO, '--cc', str(compiler), '--report', str(report)],
                                    verify_reference=lambda _path: {'profile_id': 'test'})
                saved = json.loads(report.read_bytes())
                self.assertEqual(saved['compiler']['path'], '/usr/bin/cc' if sdk else str(compiler))
                if mode == 'fallback':
                    self.assertEqual(status, 1)
                    self.assertIn('GNU Make configure', saved['error'])
                    campaign.assert_not_called()
                else:
                    self.assertEqual(status, 0)
                    build = campaign.call_args.args[0]
                    if sdk:
                        self.assertEqual(saved['sdk_module_compiler']['path'], str(compiler))
                        self.assertEqual(build['sdk_compiler'], compiler)
                        self.assertIn('CC=/usr/bin/cc', build['args'])
                        self.assertNotIn('trace_compiler', build)
                    else:
                        self.assertTrue(build['trace_compiler'])
                        self.assertFalse(any(arg.startswith('CC=') for arg in build['args']))

    def test_compiler_override_keeps_each_build_mode_and_reuses_the_pinned_archive(self):
        plan = json.loads(i.MANIFEST.read_text())
        cases = i.project_profiles(plan)
        names = ['xxhash-0.8.3', 'lua-5.4.9', 'bzip2-1.0.8',
                 'lua-5.4.9-parallel-fifo', 'bzip2-1.0.8-parallel-fifo']
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            compiler = root / 'compiler'
            compiler.touch(mode=0o755)
            report = root / 'report.json'

            def extract(source, _archive, destination):
                destination.mkdir(parents=True)
                return destination

            with (
                patch.object(i, 'archive_for', return_value=root / 'source.tar.gz') as archive,
                patch.object(i, 'extract', side_effect=extract),
                patch.object(i, 'campaign', side_effect=lambda p, *a, **kw: {'id': p['id'], 'passed': True}) as run,
                patch.object(h, 'executable_identity', side_effect=lambda path: {'path': str(path)}),
            ):
                options = [arg for name in names for arg in ('--case', name)]
                status = i.main([*options, '--cc', str(compiler), '--report', str(report)],
                                verify_reference=lambda _path: {'profile_id': 'test'})
            self.assertEqual(status, 0)
            self.assertEqual([call.args[0]['id'] for call in archive.call_args_list], names[:3])
            self.assertEqual(len(run.call_args_list), len(names))
            for name, call in zip(names, run.call_args_list, strict=True):
                original = cases[name][0]
                args = [arg.replace('CC=/usr/bin/cc', f'CC={compiler}')
                        for arg in original.get('args', plan['args'])]
                self.assertEqual(call.args[0], dict(original, args=args))
            saved = json.loads(report.read_bytes())
            self.assertEqual(saved['manifest'], plan)
            self.assertEqual(saved['compiler'], {'path': str(compiler)})
            self.assertEqual([project['id'] for project in saved['projects']], names)

    def test_zlib_configure_and_make_arguments_use_the_same_compiler(self):
        plan = json.loads(i.MANIFEST.read_text())
        cases = i.project_profiles(plan)
        names = list(i.ZLIB_PROFILES)
        options = [arg for name in names for arg in ('--case', name)]
        for alternate in (True, False):
            with self.subTest(alternate=alternate), tempfile.TemporaryDirectory(dir='/tmp') as tmp:
                root = Path(tmp)
                compiler = root / 'my-cc+1' if alternate else Path('/usr/bin/cc')
                if alternate:
                    compiler.touch(mode=0o755)
                report = root / 'report.json'

                def extract(_source, _archive, destination):
                    destination.mkdir()
                    return destination

                def configure(command, cwd, env, _timeout):
                    self.assertEqual(env['CC'], str(compiler))
                    self.assertEqual(env['CFLAGS'], '-O1 -g0')
                    shared = '--shared' in command
                    self.assertEqual(env.get('LDCONFIG'), ':' if shared else None)
                    flags = ' -shared -Wl,-soname,libz.so.1,--version-script,zlib.map' if shared else ''
                    (cwd / 'Makefile').write_text(f'CC={compiler}\nLDSHARED={compiler}{flags}\n')
                    return b'configured\n', b'', 0, None, False

                with (
                    patch.object(i, 'archive_for', return_value=root / 'source.tar.gz') as archive,
                    patch.object(i, 'extract', side_effect=extract),
                    patch.object(h, 'capture', side_effect=configure) as prepare,
                    patch.object(i, 'campaign', side_effect=lambda p, *a, **kw: {'id': p['id'], 'passed': True}) as run,
                    patch.object(h, 'executable_identity', side_effect=lambda path: {'path': str(path)}),
                ):
                    extra = ['--cc', str(compiler)] if alternate else []
                    status = i.main([*options, *extra, '--report', str(report)],
                                    verify_reference=lambda _path: {'profile_id': 'test'})

                self.assertEqual(status, 0)
                archive.assert_called_once_with(cases[names[0]][1], i.ROOT / '.tools/integration')
                for name, setup, call in zip(names, prepare.call_args_list, run.call_args_list, strict=True):
                    self.assertFalse(call.kwargs['install_retry'])
                    self.assertFalse(call.kwargs['zlib_consumer'])
                    original = cases[name][0]
                    self.assertEqual(setup.args[0], original['configure'])
                    if name == i.ZLIB_OUT_OF_TREE:
                        self.assertEqual(setup.args[1].name, 'build')
                        self.assertEqual(setup.args[1].parent, call.args[1])
                        self.assertEqual(original['args'][:2], ['-C', 'build'])
                    args = [arg.replace('CC=/usr/bin/cc', f'CC={compiler}')
                            for arg in original.get('args', plan['args'])]
                    self.assertEqual(call.args[0], dict(original, args=args) if alternate else original)
                saved = json.loads(report.read_bytes())
                self.assertEqual(saved['compiler'], {'path': str(compiler)})
                self.assertEqual(saved['manifest'], plan)

    def test_patch_configure_rejects_compiler_fallback_before_any_make_run(self):
        for fallback in (None, 'src/Makefile'):
            with self.subTest(fallback=fallback), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                compiler = root / 'clang'
                compiler.touch(mode=0o755)
                fixture = root / 'fixture'
                fixture.mkdir()
                report = root / 'report.json'

                def configure(_command, cwd, env, _timeout):
                    self.assertEqual(env['CC'], str(compiler))
                    self.assertEqual(env['CFLAGS'], '-O1 -g0')
                    for name in ('Makefile', 'lib/Makefile', 'src/Makefile', 'tests/Makefile'):
                        makefile = cwd / name
                        makefile.parent.mkdir(exist_ok=True)
                        selected = '/usr/bin/cc' if name == fallback else compiler
                        makefile.write_text(f'CC = {selected}\n')
                    return b'configured\n', b'', 0, None, False

                with (
                    patch.object(i, 'archive_for', return_value=root / 'source.tar.gz'),
                    patch.object(i, 'extract', return_value=fixture),
                    patch.object(h, 'capture', side_effect=configure),
                    patch.object(h, 'executable_identity', side_effect=lambda path: {'path': str(path)}),
                    patch.object(i, 'campaign', return_value={'id': i.PATCH_PROFILES[1], 'passed': True}) as campaign,
                ):
                    status = i.main(['--case', i.PATCH_PROFILES[1], '--cc', str(compiler), '--report', str(report)],
                                    verify_reference=lambda _path: {'profile_id': 'test'})

                saved = json.loads(report.read_bytes())
                self.assertEqual(saved['compiler'], {'path': str(compiler)})
                if fallback:
                    self.assertEqual(status, 1)
                    campaign.assert_not_called()
                    self.assertIn('GNU Patch configure did not select the requested compiler', saved['error'])
                    self.assertEqual(saved['projects'][0]['runs'], [])
                else:
                    self.assertEqual(status, 0)
                    campaign.assert_called_once()
                    self.assertIn(f'CC={compiler}', campaign.call_args.args[0]['args'])

    def test_zlib_compiler_rejects_unrepresentable_resolved_path_before_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report = root / 'report.json'
            for token in (' ', '$', '#', '&', '*', ';', '\\', '\n'):
                with self.subTest(token=token):
                    compiler = root / f'unsafe{token}cc'
                    compiler.touch(mode=0o755)
                    alias = root / 'cc'
                    alias.symlink_to(compiler)
                    report.write_text('{"passed":true}')
                    with patch.object(i, 'archive_for') as archive, patch.object(h, 'capture') as execute:
                        with self.assertRaisesRegex(h.HarnessError, 'zlib configure requires'):
                            i.main(['--cc', str(alias), '--case', 'xxhash-0.8.3', '--case', 'zlib-1.3.2',
                                    '--report', str(report)])
                    archive.assert_not_called()
                    execute.assert_not_called()
                    self.assertFalse(json.loads(report.read_bytes())['passed'])
                    alias.unlink()

    def test_zlib_shared_compiler_rejects_a_static_fallback_or_different_link_driver(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            root = Path(tmp)
            compiler = root / 'cc'
            compiler.touch(mode=0o755)
            report = root / 'report.json'
            fixture = root / 'fixture'
            fixture.mkdir()
            for link in (str(compiler), '/usr/bin/cc -shared -Wl,-soname,libz.so.1,--version-script,zlib.map'):
                with self.subTest(link=link):
                    (fixture / 'Makefile').write_text(f'CC={compiler}\nLDSHARED={link}\n')
                    with (
                        patch.object(i, 'archive_for'),
                        patch.object(i, 'extract', return_value=fixture),
                        patch.object(h, 'executable_identity', return_value={}),
                        patch.object(h, 'capture', return_value=(b'configured\n', b'', 0, None, False)),
                        patch.object(i, 'campaign') as run,
                    ):
                        status = i.main(['--cc', str(compiler), '--case', 'zlib-1.3.2-staged-shared',
                                         '--report', str(report)], verify_reference=lambda _path: {'profile_id': 'test'})
                    self.assertEqual(status, 1)
                    run.assert_not_called()
                    saved = json.loads(report.read_bytes())
                    self.assertIn('compiler and link command', saved['error'])
                    [row] = saved['projects']
                    self.assertFalse(row['passed'])
                    self.assertEqual(row['runs'], [])
                    preparation = json.loads(records.restore(row['preparation'], base=root))
                    self.assertEqual(bytes.fromhex(preparation['stdout_hex']), b'configured\n')

    def test_compiler_override_rejects_missing_duplicate_or_flagged_assignments(self):
        for args in ([], ['CC=/usr/bin/cc'] * 2, ['CC=/usr/bin/cc -std=gnu99']):
            with self.subTest(args=args), self.assertRaises(h.HarnessError):
                i.with_compiler({'id': 'bzip2-1.0.8', 'args': args}, {'args': ['CC=/usr/bin/cc']}, Path('/bin/cc'))

    def test_default_lua_fifo_smoke_exchanges_stock_and_rebuilt_bytecode(self):
        plan = json.loads(i.MANIFEST.read_text())
        cases = i.project_profiles(plan)
        profiles = {name: project for name, (project, _) in cases.items() if project.get('bytecode_smoke')}
        self.assertEqual(set(profiles), {'lua-5.4.9-parallel-fifo'})
        fifo = profiles['lua-5.4.9-parallel-fifo']
        script = i.MANIFEST.parent / i.safe_name(fifo['bytecode_smoke'])
        self.assertTrue(script.is_file())
        self.assertEqual(bytes.fromhex(fifo['smoke_stdout_hex']), b'Lua 5.4-rmake|1,2,3\nLua 5.4|1,2,3\n')

    def test_lua_compiler_preserves_the_language_flag_outside_the_quoted_path(self):
        plan = json.loads(i.MANIFEST.read_text())
        for name in ('lua-5.4.9', 'lua-5.4.9-parallel-fifo'):
            args = ['CC=/usr/bin/cc -std=gnu99']
            selected = i.with_compiler({'id': name, 'args': args}, plan, Path('/bin/test $cc'))
            self.assertEqual(selected['args'], ["CC='/bin/test $$cc' -std=gnu99"])
            self.assertEqual(args, ['CC=/usr/bin/cc -std=gnu99'])
            for changed in (['CC=/usr/bin/cc'], ['CC=/usr/bin/cc -std=c11'], args * 2):
                with self.subTest(name=name, args=changed), self.assertRaises(h.HarnessError):
                    i.with_compiler({'id': name, 'args': changed}, plan, Path('/bin/cc'))

    def test_explicit_cc_rejects_unqualified_selections_before_archive_or_execution(self):
        for selection in ([], ['--case', 'sed-4.10'], ['--case', 'xxhash-0.8.3', '--bootstrap-only'],
                          ['--case', 'zlib-1.3.2', '--case', 'busybox-1.37.0']):
            with self.subTest(selection=selection):
                with patch.object(i, 'archive_for') as archive, patch.object(h, 'executable_identity') as execute:
                    with self.assertRaises(SystemExit) as error:
                        i.main(['--cc', '/unavailable/compiler', *selection])
                    self.assertEqual(error.exception.code, 2)
                    archive.assert_not_called()
                    execute.assert_not_called()

    def test_explicit_oracle_profile_is_used_for_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            binary = root / 'reference make'
            profile = root / 'reference profile.json'
            report = root / 'report.json'
            with (patch.object(i, 'archive_for'),
                  patch.object(i.oracle, 'verify',
                               side_effect=i.oracle.OracleError('reference rejected')) as verify):
                with self.assertRaisesRegex(i.oracle.OracleError, 'reference rejected'):
                    i.main(['--case', 'xxhash-0.8.3', '--oracle', str(binary),
                            '--oracle-profile', str(profile), '--report', str(report)])
                verify.assert_called_once_with(binary, profile)
                self.assertFalse(report.exists())

                report.write_text('{"passed": true}\n')
                with self.assertRaisesRegex(i.oracle.OracleError, 'reference rejected'):
                    i.main(['--case', 'xxhash-0.8.3', '--oracle', str(binary),
                            '--oracle-profile', str(profile), '--report', str(report)])
            self.assertEqual([call.args for call in verify.call_args_list], [(binary, profile)] * 2)
            result = json.loads(report.read_bytes())
            self.assertFalse(result['passed'])
            self.assertEqual(result['error'], 'reference rejected')
            self.assertEqual(result['requested_profiles'], ['xxhash-0.8.3'])
            self.assertEqual(result['projects'], [])
            self.assertEqual(set(root.iterdir()), {report})


if __name__ == '__main__': unittest.main()
