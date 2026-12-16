# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Mixed Lua recursion and its independent jobserver and lifecycle checks."""
from contextlib import ExitStack
import io
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

import conformance as h
import integration as i
import integration_records


class MixedLuaTests(unittest.TestCase):
    def test_probe_requires_live_endpoints_and_never_consumes_a_token(self):
        inspect = runpy.run_path(str(i.LUA_SUBMAKE))['inspect_jobserver']
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as opened:
            root = Path(tmp)
            read, write = os.pipe()
            other_read, other_write = os.pipe()
            for fd in (read, write, other_read, other_write):
                opened.callback(os.close, fd)
            os.set_blocking(read, False)
            os.write(write, b'+')
            pipe = inspect(root, f'--jobserver-auth={read},{write}')
            self.assertEqual(pipe['access'], [os.O_RDONLY, os.O_WRONLY])
            self.assertEqual(pipe['inode'], os.fstat(read).st_ino)
            self.assertEqual(os.read(read, 1), b'+')
            for pair in ((read, other_write), (write, read), (read, read)):
                with self.assertRaisesRegex(ValueError, 'pipe endpoints'):
                    inspect(root, '--jobserver-auth=%d,%d' % pair)

            root = root / "Lua's #build\twith\\slash"
            (root / 'tmp').mkdir(parents=True)
            fifo = root / 'tmp' / f'GMfifo{os.getpgrp()}'
            os.mkfifo(fifo, 0o600)
            auth = f'fifo:{fifo}'
            quoted = auth.replace('\\', '\\\\').replace(' ', r'\ ').replace('\t', '\\\t')
            flags = f'--jobserver-auth={quoted}'
            self.assertEqual(inspect(root, flags)['inode'], fifo.stat().st_ino)
            with self.assertRaisesRegex(ValueError, 'FIFO owner'):
                inspect(root, flags + '0')
            driver = root / 'bin/1/make'
            command = [str(root / 'bin/make'), '-j4', '--jobserver-style=fifo', 'CC=cc', 'test']
            exported = f's -j4 -Orecurse {flags} --no-print-directory -- CC=cc'
            call = {'binary': str(driver.resolve()), 'level': '1', 'argv': ['test'],
                    'group': os.getpgrp(), 'flags': exported, 'jobserver': inspect(root, exported)}
            self.assertEqual(call['jobserver']['auth'], auth)
            i.check_lua_submakes(root, command, [driver], [call])
            with self.assertRaisesRegex(h.HarnessError, 'submake flags'):
                i.check_lua_submakes(root, command, [driver], [dict(call, flags=exported.replace(quoted, auth))])
            fifo.chmod(0o644)
            with self.assertRaisesRegex(ValueError, 'private jobserver FIFO'):
                inspect(root, flags)
            fifo.unlink()
            fifo.touch(mode=0o600)
            with self.assertRaisesRegex(ValueError, 'private jobserver FIFO'):
                inspect(root, flags)

    def test_mixed_lua_is_an_opt_in_pinned_campaign(self):
        for extra in (['--case', 'zlib-1.3.2'], ['--bootstrap-only'], ['--cc', '/usr/bin/cc'],
                      ['--link-retry'], ['--install-retry']):
            with self.subTest(extra=extra), patch.object(i, 'archive_for') as archive, \
                    patch('sys.stderr', new_callable=io.StringIO), self.assertRaises(SystemExit):
                i.main(['--mixed-lua', *extra])
            archive.assert_not_called()

    def test_mixed_lua_checks_each_handoff_and_the_clean_rebuild(self):
        plan = json.loads(i.MANIFEST.read_text())
        project, _ = i.project_profiles(plan)['lua-5.4.9']
        phases = ('fresh', 'failed-link', 'retry', 'noop', 'smoke',
                  'test', 'clean', 'clean-rebuild', 'clean-noop', 'clean-smoke')
        products = ('lapi.o', 'lua.o', 'luac.o', 'liblua.a', 'luac', 'lua')
        for fault, driver, stop in (
            (None, 0, None), ('missing', 0, 'fresh'), ('level', 0, 'fresh'),
            ('binary', 2, 'fresh'), ('flags', 0, 'fresh'), ('pool', 1, 'fresh'),
            ('version', 0, 'test'), ('leftover', 0, 'clean'), ('changed', 0, 'clean-rebuild'),
            ('touch', 3, 'clean-noop'), ('smoke', 0, 'clean-smoke'),
        ):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                fixture, runtime = root / 'fixture', root / 'runtime'
                (fixture / 'src').mkdir(parents=True)
                (fixture / 'src/lua.c').write_bytes(b'source')
                runtime.mkdir()
                gnu, candidate = root / 'gnu', root / 'candidate'
                engines = [(gnu, gnu, gnu)] * 2 + [(gnu, candidate, gnu), (candidate, gnu, candidate)]
                launches = []

                def capture(command, work, _environment, _timeout):
                    index, slot = divmod(len(launches), len(phases))
                    phase = phases[slot]
                    launches.append(phase)
                    problem = fault if index == driver else None
                    src = work / 'src'
                    if phase.endswith('smoke'):
                        self.assertEqual(command, project['smoke'])
                        out = b'wrong' if problem == 'smoke' and phase == 'clean-smoke' else b'Lua 5.4|1,2,3\n'
                        return out, b'', 0, None, False
                    parent, child, leaf = engines[index]
                    self.assertEqual(Path(command[0]).resolve(), parent)
                    self.assertEqual((runtime / 'bin/1/make').resolve(), child)
                    self.assertEqual((runtime / 'bin/2/make').resolve(), leaf)
                    self.assertEqual(command[-2], 'MAKE=/usr/bin/python3 ../../bin/lua-submake.py')
                    self.assertEqual(command[-1], phase if phase in ('test', 'clean') else 'linux')
                    self.write_calls(runtime, command, child, leaf, problem)
                    if phase in ('fresh', 'clean-rebuild'):
                        for name in products:
                            (src / name).write_bytes(b'\x7fELF' + name.encode())
                        if problem == 'changed' and phase == 'clean-rebuild':
                            (src / 'lapi.o').write_bytes(b'changed')
                    if phase == 'failed-link':
                        self.assertIn('CC=/usr/bin/false', command)
                        return b'', i.LUA_LINK_ERROR, 2, None, False
                    if phase == 'retry':
                        (src / 'lua').write_bytes(b'\x7fELFlua')
                    if phase in ('fresh', 'retry', 'clean-rebuild'):
                        (src / 'lua').chmod(0o755)
                    if phase == 'test':
                        return (b'wrong' if problem == 'version' else i.LUA_TEST), b'', 0, None, False
                    if phase == 'clean':
                        for name in products:
                            (src / name).unlink()
                        if problem == 'leftover':
                            (src / 'extra.o').touch()
                    if phase == 'clean-noop' and problem == 'touch':
                        os.utime(src / 'lua', (100, 100))
                    return b'', b'', 0, None, False

                with patch.object(h, 'capture', side_effect=capture):
                    row = i.link_retry_campaign(project, fixture, runtime, [gnu, gnu, candidate],
                                                plan, root, mixed=True)
                self.assertEqual(row['passed'], stop is None)
                if stop:
                    self.assertEqual(launches, list(phases) * driver + list(phases[:phases.index(stop) + 1]))
                    self.assertEqual(row.get('unexpected_gnu'),
                                     {'run': driver + 1, 'phase': stop} if driver < 2 else None)
                    self.assertTrue(row['runs'][-1]['errors'])
                else:
                    self.assertEqual(launches, list(phases) * 4)
                    for run in row['runs']:
                        self.assertEqual(run['clean_rebuilt'], run['clean_noop'])
                        self.assertEqual(sum(map(len, run['submakes'].values())), 14)
                last = row['runs'][-1]
                self.assertIn(launches[-1], last['submakes'])
                self.assertIn('filesystem', json.loads(integration_records.restore(last['parts'][-1])))

    @staticmethod
    def write_calls(runtime, command, child, leaf, problem):
        assignments = [word.replace(' ', r'\ ') for word in command[-6:-1]]
        prefix = 's -j2 -Orecurse --jobserver-auth=3,4 --no-print-directory -- '
        first = {'binary': str(child), 'level': '1', 'group': 100, 'argv': [command[-1]],
                 'jobserver': {'auth': '3,4', 'device': 1, 'inode': 123},
                 'flags': prefix + ' '.join(reversed(assignments))}
        calls = [first]
        if command[-1] == 'linux':
            second = dict(first, level='2', binary=str(leaf), flags=prefix + ' '.join(assignments),
                          argv=['all', 'SYSCFLAGS=-DLUA_USE_LINUX', 'SYSLIBS=-Wl,-E -ldl'])
            if problem == 'level':
                second['level'] = '1'
            if problem == 'binary':
                second['binary'] = str(child)
            if problem == 'flags':
                second['flags'] = first['flags']
            if problem == 'pool':
                second['jobserver'] = dict(first['jobserver'], inode=124)
            if problem != 'missing':
                calls.append(second)
        (runtime / 'submakes.jsonl').write_text(''.join(json.dumps(call) + '\n' for call in calls))


if __name__ == '__main__':
    unittest.main()
