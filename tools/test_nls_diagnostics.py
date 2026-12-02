# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import conformance as h
import nls_diagnostics as gate


class NlsDiagnosticsTests(unittest.TestCase):
    def test_opt_in_stops_before_replay_after_either_unexpected_gnu_status(self):
        row = {
            "id": "nls-unit-status",
            "args": [],
            "environment": {},
            "files": {},
            "modules": [],
            "expected": {"exit_code": 2, "stdout": "", "stderr": "expected\n", "seen": "anchor\n"},
        }
        case = h.Case(Path("/input"), row["id"], "nls", "required", (), 5, {},
                      {"exit_code": 2, "stdout_hex": "", "stderr_hex": b"expected\n".hex()})
        oracle, candidate = Path("/oracle"), Path("/candidate")
        expected = h.Observation(b"", b"expected\n", 2, None, {})
        unexpected = replace(expected, returncode=0)
        for values in ((unexpected,), (expected, unexpected)):
            with (
                self.subTest(gnu_run=len(values)),
                tempfile.TemporaryDirectory() as directory,
                patch.object(gate, "cases", return_value=({"classification": "test",
                                                        "reference_catalog_sha256": "catalog"}, [row])),
                patch.object(gate, "prepare_reference", return_value=(oracle, {"profile_id": "oracle"},
                                                                    Path("/catalog"), {"environment": {}})),
                patch.object(gate.native, "SOURCES", gate.native.SOURCES),
                patch.object(gate.native, "prepare", return_value=(case, [])),
                patch.object(h, "sha256_file", return_value="digest"),
                patch.object(h, "executable_identity", return_value={}),
                patch.object(h, "reset_workspace"),
                patch.object(h, "snapshot", return_value={"work/seen": {}}),
                patch.object(h, "execute", side_effect=values) as execute,
            ):
                report = Path(directory) / "report.json"
                with self.assertRaisesRegex(h.HarnessError, f"GNU run {len(values)} returned 0, expected 2"):
                    gate.main(["--oracle", str(oracle), "--candidate", str(candidate),
                               "--report", str(report), "--stop-on-unexpected-gnu"])
                self.assertEqual([call.args[2] for call in execute.call_args_list], [oracle] * len(values))
                retained = json.loads(report.read_bytes())["cases"][0]
                self.assertTrue(retained["zero_credit"])
                self.assertEqual([value["returncode"] for value in retained["observations"]],
                                 [value.returncode for value in values])


if __name__ == "__main__":
    unittest.main()
