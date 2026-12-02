# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
from contextlib import redirect_stderr
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import candidate_identity as identity


ENVIRONMENT = {
    'GITHUB_RUN_ID': '123',
    'GITHUB_RUN_ATTEMPT': '2',
    'GITHUB_SHA': 'a' * 40,
}
MARKER = '.tools/ci-candidate-identity-123-2'
REPORTS = 'artifacts/candidate-identity'


class CandidateIdentityTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(directory)
        (self.root / MARKER).mkdir(parents=True)
        self.candidate = self.root / 'rmake'
        self.candidate.write_bytes(b'original\n')
        self.reports = self.root / REPORTS

    def record(self, point):
        identity.record(self.root, point, self.candidate, ENVIRONMENT)
        return json.loads((self.reports / (point + '.json')).read_text())

    def test_observes_replacement_between_two_points(self):
        first = self.record('before-catalog-build')
        alternate = self.root / 'rebuilt'
        alternate.write_bytes(b'replacement\n')
        alternate.replace(self.candidate)
        second = self.record('after-catalog-build')
        self.assertEqual(first['source_commit'], ENVIRONMENT['GITHUB_SHA'])
        self.assertEqual((first['run_id'], first['run_attempt']), ('123', '2'))
        self.assertEqual(first['candidate']['path'], str(self.candidate))
        self.assertEqual(first['candidate']['resolved_path'], str(self.candidate.resolve()))
        self.assertEqual(first['candidate']['sha256'], hashlib.sha256(b'original\n').hexdigest())
        self.assertEqual(second['candidate']['sha256'], hashlib.sha256(b'replacement\n').hexdigest())
        self.assertNotEqual(first['candidate']['inode'], second['candidate']['inode'])
        self.assertEqual(second['candidate']['size'], self.candidate.stat().st_size)
        self.assertEqual(sorted(path.name for path in self.reports.iterdir()),
                         ['after-catalog-build.json', 'before-catalog-build.json'])

    def test_path_replacement_during_read_is_observation_error(self):
        alternate = self.root / 'rebuilt'
        alternate.write_bytes(b'replacement\n')
        file_digest = hashlib.file_digest

        def replace_while_reading(stream, algorithm):
            alternate.replace(self.candidate)
            return file_digest(stream, algorithm)

        with mock.patch.object(identity.hashlib, 'file_digest', replace_while_reading):
            result = self.record('before-selfhost')
        self.assertIn('candidate changed during observation', result['error'])
        self.assertNotIn('candidate', result)

    def test_missing_candidate_produces_an_error_record(self):
        self.candidate.unlink()
        record = self.record('before-selfhost')
        self.assertIn('error', record)
        self.assertNotIn('candidate', record)

    def test_requires_exact_nonsymlink_attempt_marker(self):
        marker = self.root / MARKER
        with self.assertRaises(FileNotFoundError):
            identity.record(self.root, 'before-selfhost', self.candidate,
                            {**ENVIRONMENT, 'GITHUB_RUN_ATTEMPT': '3'})
        marker.rmdir()
        outside = self.root / 'outside'
        outside.mkdir()
        marker.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(OSError):
            self.record('before-selfhost')
        self.assertFalse(self.reports.exists())

    def test_refuses_symlink_tools_root(self):
        tools = self.root / '.tools'
        alternate = self.root / 'outside'
        tools.rename(alternate)
        tools.symlink_to(alternate, target_is_directory=True)
        with self.assertRaises(OSError):
            self.record('before-selfhost')
        self.assertFalse(self.reports.exists())

    def test_refuses_symlink_artifact_roots(self):
        outside = self.root / 'outside'
        outside.mkdir()
        artifacts = self.root / 'artifacts'
        artifacts.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(OSError):
            self.record('before-selfhost')
        artifacts.unlink()
        artifacts.mkdir()
        self.reports.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(OSError):
            self.record('before-selfhost')
        self.assertEqual(list(outside.iterdir()), [])

    def test_existing_report_symlink_is_preserved_without_temporary(self):
        self.reports.mkdir(parents=True)
        report = self.reports / 'before-selfhost.json'
        report.symlink_to(self.candidate)
        with self.assertRaises(FileExistsError):
            self.record('before-selfhost')
        self.assertTrue(report.is_symlink())
        self.assertEqual(self.candidate.read_bytes(), b'original\n')
        self.assertEqual(list(self.reports.iterdir()), [report])

    def test_cli_reports_collection_failure_without_failing_gate(self):
        with mock.patch.object(identity, 'record', side_effect=PermissionError('report blocked')):
            with redirect_stderr(io.StringIO()) as stderr:
                self.assertEqual(identity.main(['before-selfhost', str(self.candidate)]), 0)
        self.assertIn('candidate identity before-selfhost: report blocked', stderr.getvalue())

    def default_debug(self):
        self.candidate = self.root / identity.DEBUG_EXECUTABLE
        self.candidate.parent.mkdir(parents=True)
        self.candidate.write_bytes(b"default debug executable\n")
        return self.candidate.parent / 'deps'

    def companion(self, point):
        return json.loads((self.reports / f'{point}-cargo-debug-deps.json').read_text())

    def test_debug_deps_records_current_link_and_already_present_replacement(self):
        deps = self.default_debug()
        deps.mkdir()
        current = deps / 'rmake-1111111111111111'
        cached = deps / 'rmake-2222222222222222'
        os.link(self.candidate, current)
        cached.write_bytes(b"previously built executable\n")
        (deps / 'rmake-3333333333333333').symlink_to(current)
        (deps / (current.name + '.d')).write_bytes(b'dep-info\n')

        with mock.patch.object(identity.hashlib, 'file_digest', wraps=identity.hashlib.file_digest) as digest:
            original = self.record('before-catalog-build')
            before = self.companion('before-catalog-build')
            staged = self.candidate.with_suffix('.staged')
            os.link(cached, staged)
            staged.replace(self.candidate)
            replacement = self.record('after-catalog-build')
            after = self.companion('after-catalog-build')
            self.assertEqual(digest.call_count, 2)

        header = {'schema_version', 'point', 'run_id', 'run_attempt', 'source_commit'}
        for core, companion in ((original, before), (replacement, after)):
            self.assertEqual(set(core), header | {'candidate'})
            self.assertEqual({key: core[key] for key in header}, {key: companion[key] for key in header})
            self.assertEqual(set(core['candidate']),
                             {'path', 'resolved_path', 'sha256', 'device', 'inode', 'size', 'mtime_ns', 'ctime_ns'})
            self.assertEqual(companion['candidate']['sha256'], core['candidate']['sha256'])
        self.assertEqual([item['name'] for item in before['entries']], [current.name, cached.name])
        self.assertEqual([item['name'] for item in after['entries']], [current.name, cached.name])
        self.assertEqual([item['link_count'] for item in before['entries']], [2, 1])
        self.assertEqual([item['link_count'] for item in after['entries']], [1, 2])
        self.assertEqual(before['candidate']['link_count'], 2)
        self.assertEqual(after['candidate']['link_count'], 2)
        fields = ('device', 'inode', 'size', 'mtime_ns')
        for field in fields:
            self.assertEqual(before['candidate'][field], before['entries'][0][field])
            self.assertEqual(after['candidate'][field], before['entries'][1][field])
            self.assertEqual(after['candidate'][field], after['entries'][1][field])
        self.assertNotEqual(before['candidate']['inode'], after['candidate']['inode'])

    def test_missing_and_symlinked_debug_deps_leave_core_record(self):
        deps = self.default_debug()
        self.assertIn('candidate', self.record('before-selfhost'))
        self.assertIn('unavailable', self.companion('before-selfhost'))
        outside = self.root / 'outside'
        outside.mkdir()
        (outside / 'rmake-1111111111111111').write_bytes(b"outside executable\n")
        deps.symlink_to(outside, target_is_directory=True)
        self.assertIn('candidate', self.record('before-catalog-build'))
        self.assertIn('unavailable', self.companion('before-catalog-build'))
        self.assertEqual((outside / 'rmake-1111111111111111').read_bytes(), b"outside executable\n")

    def test_debug_deps_scan_and_record_limits_are_optional(self):
        deps = self.default_debug()
        deps.mkdir()
        for name in ('rmake-1111111111111111', 'rmake-2222222222222222'):
            (deps / name).touch()
        for point, limit, reason in (
                ('before-selfhost', 'MAX_DEPS_SCANNED', 'directory scan limit'),
                ('before-catalog-build', 'MAX_DEPS_RECORDED', 'executable record limit')):
            with self.subTest(limit=limit), mock.patch.object(identity, limit, 1):
                self.assertIn('candidate', self.record(point))
                companion = self.companion(point)
                self.assertIn(reason, companion['unavailable'])
                self.assertNotIn('entries', companion)

    def test_debug_deps_cannot_bind_to_replaced_candidate(self):
        deps = self.default_debug()
        deps.mkdir()
        replacement = self.candidate.with_suffix('.replacement')
        replacement.write_bytes(b"replacement during metadata scan\n")

        def replace_while_scanning(descriptor):
            replacement.replace(self.candidate)
            return scan(descriptor)

        scan = os.scandir
        with mock.patch.object(identity.os, 'scandir', side_effect=replace_while_scanning):
            original = self.record('before-selfhost')
        self.assertIn('candidate', original)
        self.assertIn('candidate changed during Cargo deps observation', self.companion('before-selfhost')['unavailable'])
        self.assertEqual(original['candidate']['sha256'], hashlib.sha256(b"default debug executable\n").hexdigest())

    def test_debug_deps_is_skipped_without_opt_in_marker(self):
        self.default_debug()
        (self.root / MARKER).rmdir()
        with mock.patch.object(identity, 'cargo_debug_deps') as scan:
            with self.assertRaises(FileNotFoundError):
                self.record('before-selfhost')
            scan.assert_not_called()
        self.assertFalse(self.reports.exists())

    def test_missing_debug_candidate_leaves_both_evidence_errors(self):
        self.default_debug()
        self.candidate.unlink()
        self.assertIn('error', self.record('before-selfhost'))
        self.assertEqual(self.companion('before-selfhost')['unavailable'], 'candidate identity unavailable')

    def test_debug_deps_report_cannot_replace_existing_symlink(self):
        self.default_debug().mkdir()
        self.reports.mkdir(parents=True)
        companion = self.reports / 'before-selfhost-cargo-debug-deps.json'
        companion.symlink_to(self.candidate)
        with mock.patch.object(identity.Path, 'cwd', return_value=self.root), \
                mock.patch.dict(identity.os.environ, ENVIRONMENT), redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(identity.main(['before-selfhost', str(self.candidate)]), 0)
        self.assertIn('before-selfhost-cargo-debug-deps.json', stderr.getvalue())
        self.assertTrue(companion.is_symlink())
        self.assertEqual(self.candidate.read_bytes(), b"default debug executable\n")
        self.assertIn('candidate', json.loads((self.reports / 'before-selfhost.json').read_text()))


if __name__ == '__main__':
    unittest.main()
