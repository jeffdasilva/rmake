# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Test the hosted development postflight using a mocked Make invocation."""
from contextlib import chdir, redirect_stderr
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import ci_development


REPORT_PATHS = (
    'catalog-coverage/development.json',
    'catalog-coverage/selfhost.json',
    'developer-flows/development.json',
    'developer-flows/selfhost-clean-retry.json',
)
CANDIDATE = b'frozen candidate bytes\n'
CANDIDATE_SHA256 = hashlib.sha256(CANDIDATE).hexdigest()
REPORT_BYTES = json.dumps({'candidate_sha256': CANDIDATE_SHA256}).encode() + b'\n'
ENVIRONMENT = {'GITHUB_SHA': 'a' * 40, 'GITHUB_RUN_ID': '123', 'GITHUB_RUN_ATTEMPT': '2'}


class CiDevelopmentTests(unittest.TestCase):
    def run_gate(self, reports, *, make_status=0):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            candidate = root / 'rmake'
            candidate.write_bytes(CANDIDATE)
            candidate.chmod(0o555)
            artifacts = root / 'artifacts'

            def make(command, *, check):
                for name, contents in reports.items():
                    path = artifacts / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(contents)
                return subprocess.CompletedProcess(command, make_status)

            with (chdir(root), patch.dict(os.environ, ENVIRONMENT),
                  patch.object(ci_development.subprocess, 'run', side_effect=make) as run,
                  redirect_stderr(io.StringIO()) as errors):
                status = ci_development.main([str(candidate)])
            run.assert_called_once_with(['make', 'ci', 'test-resource-nproc', 'test-resource-nproc-selfhost',
                                         f'CANDIDATE={candidate}'], check=False)

            evidence = artifacts / 'candidate-identity'
            before = json.loads((evidence / 'before-development-gates.json').read_bytes())
            after = json.loads((evidence / 'after-development-gates.json').read_bytes())
            self.assertEqual(before['candidate'], after['candidate'])
            self.assertEqual(after['candidate']['sha256'], CANDIDATE_SHA256)
            self.assertEqual(after['candidate']['mode'], 0o555)
            self.assertTrue(after['matches_initial'])
            self.assertEqual(after['make_status'], make_status)
            self.assertEqual(candidate.read_bytes(), CANDIDATE)
            for name, contents in reports.items():
                self.assertEqual((artifacts / name).read_bytes(), contents)
            return status, after, errors.getvalue()

    def test_matching_reports_bind_all_four_digests(self):
        status, after, diagnostic = self.run_gate(dict.fromkeys(REPORT_PATHS, REPORT_BYTES))
        expected = {'candidate_sha256': CANDIDATE_SHA256, 'report_sha256': hashlib.sha256(REPORT_BYTES).hexdigest()}
        self.assertEqual(status, 0)
        self.assertEqual(diagnostic, '')
        self.assertEqual(after['report_identities'], dict.fromkeys(REPORT_PATHS, expected))

    def test_successful_make_with_missing_or_malformed_report_fails(self):
        name = REPORT_PATHS[-1]
        for contents in (None, b'{\n', b'{}\n'):
            with self.subTest(contents=contents):
                reports = dict.fromkeys(REPORT_PATHS[:-1], REPORT_BYTES)
                if contents is not None:
                    reports[name] = contents
                status, after, diagnostic = self.run_gate(reports)
                self.assertEqual(status, 1)
                self.assertIn('error', after['report_identities'][name])
                self.assertIn(f'artifacts/{name}', diagnostic)

    def test_successful_make_with_conflicting_digest_fails_for_each_report(self):
        wrong_digest = 'b' * 64
        wrong_report = json.dumps({'candidate_sha256': wrong_digest}).encode()
        for name in REPORT_PATHS:
            with self.subTest(name=name):
                reports = dict.fromkeys(REPORT_PATHS, REPORT_BYTES)
                reports[name] = wrong_report
                status, after, diagnostic = self.run_gate(reports)
                self.assertEqual(status, 1)
                observed = after['report_identities'][name]
                self.assertEqual(observed['candidate_sha256'], wrong_digest)
                self.assertEqual(observed['report_sha256'], hashlib.sha256(wrong_report).hexdigest())
                self.assertIn('differs from the frozen executable', observed['error'])
                self.assertIn(f'artifacts/{name}', diagnostic)

    def test_failed_make_preserves_status_and_partial_report(self):
        for make_status, status_expected in ((2, 2), (-15, 143)):
            with self.subTest(make_status=make_status):
                status, after, diagnostic = self.run_gate({REPORT_PATHS[0]: b'partial\n'}, make_status=make_status)
                self.assertEqual(status, status_expected)
                self.assertNotIn('report_identities', after)
                self.assertEqual(diagnostic, '')


if __name__ == '__main__':
    unittest.main()
