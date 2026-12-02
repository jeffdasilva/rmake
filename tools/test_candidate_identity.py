# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
from contextlib import redirect_stderr
import hashlib
import io
import json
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


if __name__ == '__main__':
    unittest.main()
