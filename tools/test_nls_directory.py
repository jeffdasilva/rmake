# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import conformance as h
import nls_directory as gate


class DirectoryCampaignTests(unittest.TestCase):
    def test_failed_restart_preserves_launch_spelling_and_live_errno_bytes(self):
        _, rows = gate.load_rows([])
        cases = {row["id"]: row for row in rows if row["launch"] in gate.RESTART_LAUNCHES}
        self.assertEqual(len(cases), 4)
        for launch, path in (("relative", b"@WORK@/entry/./make"), ("absolute", b"@WORK@/entry/make")):
            for encoding in ("latin1", "utf8"):
                with self.subTest(launch=launch, encoding=encoding):
                    row = cases[f"nls-directory-restart-exec-{launch}-{encoding}"]
                    self.assertEqual(row["launch"], "restart-" + launch)
                    self.assertEqual(row["expected"]["exit_code"], 127)
                    detail = "fixture-FR-échec\n".encode(encoding)
                    stderr = bytes.fromhex(row["expected"]["stderr_template_hex"])
                    self.assertTrue(stderr.endswith(b": " + path + b": " + detail))
                    seen = bytes.fromhex(row["expected"]["seen_template_hex"])
                    self.assertEqual(seen, b"original=" + detail + b"unrelated=fixture-FR-parent\n")

    def test_unexpected_gnu_status_is_retained_before_stopping(self):
        oracle = Path("reference")
        catalog = Path(__file__)
        profile = {"profile_id": "mock"}
        locale = {"environment": {}}
        fault = h.Observation(b"", b"diagnostic bytes \xff\n", 2, None, {})
        with tempfile.TemporaryDirectory() as temporary:
            report = Path(temporary) / "report.json"
            with (
                patch.object(gate.nls, "prepare_reference", return_value=(oracle, profile, catalog, locale)),
                patch.object(gate.h, "executable_identity", return_value={}),
                patch.object(gate.directory, "SOURCES"),
                patch.object(gate.directory, "prepare", return_value=(None, [], {})),
                patch.object(gate, "observe", return_value=fault) as observe,
            ):
                with self.assertRaisesRegex(h.HarnessError, "GNU returned 2, expected 0; stop without replay"):
                    gate.main(["--case", "nls-directory-c-depth-zero", "--candidate", "candidate",
                               "--stop-on-unexpected-gnu", "--report", str(report)])
                observe.assert_called_once()
            retained = json.loads(report.read_bytes())
        self.assertFalse(retained["passed"])
        self.assertEqual(retained["records"][0]["observations"], [gate.directory.evidence(fault)])


class FifoCreationPidTests(unittest.TestCase):
    def test_only_the_recorded_pid_is_replaced(self):
        row = {"launch": "fifo-create-collision", "environment": {"MAKE_TMPDIR": "relative///"}}
        witness = {"type": "file", "mode": 0o644, "content": base64.b64encode(b"123\n").decode()}
        retained = {"type": "file", "mode": 0o644, "content": base64.b64encode(b"preserve").decode()}
        actual = h.Observation(
            b"stdout 123\n",
            b"make: jobserver mkfifo: relative////GMfifo123 : error123\n"
            b"make: jobserver mkfifo: relative////GMfifo1234 : untouched\n"
            b"make: another message relative////GMfifo123 : untouched\n",
            0, None,
            {
                gate.FIFO_PID_RECORD: witness,
                "work/shifted/relative/GMfifo123": retained,
                "work/shifted/relative/GMfifo124": retained,
            },
        )
        value, sample = gate.observe_fifo_create(actual, row)
        self.assertEqual(sample, {"pid": 123})
        self.assertEqual(value.stdout, actual.stdout)
        self.assertEqual(
            value.stderr,
            b"make: jobserver mkfifo: relative////GMfifo@FIFO_PID@ : error123\n"
            b"make: jobserver mkfifo: relative////GMfifo1234 : untouched\n"
            b"make: another message relative////GMfifo123 : untouched\n",
        )
        self.assertEqual(value.filesystem, {
            "work/shifted/relative/GMfifo@FIFO_PID@": retained,
            "work/shifted/relative/GMfifo124": retained,
        })

    def test_invalid_pid_witness_cannot_supply_a_substitution(self):
        row = {"launch": "fifo-create", "environment": {"MAKE_TMPDIR": "relative///"}}
        for content in (b"0\n", b"019\n", b"19\n20\n"):
            with self.subTest(content=content):
                entry = {"type": "file", "mode": 0o644, "content": base64.b64encode(content).decode()}
                actual = h.Observation(b"", b"", 0, None, {gate.FIFO_PID_RECORD: entry})
                with self.assertRaisesRegex(h.HarnessError, "invalid FIFO creation PID"):
                    gate.observe_fifo_create(actual, row)
