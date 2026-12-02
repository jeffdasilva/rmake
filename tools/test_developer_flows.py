# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import developer_flows
import rust


X86 = "x86_64-unknown-linux-gnu"
ARM = "aarch64-unknown-linux-gnu"


class DeveloperFlowToolchainTests(unittest.TestCase):
    def setUp(self):
        temporary = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temporary)
        checkout = self.root / "checkout"
        checkout.mkdir()
        for name in ("Makefile", "tools", "oracle"):
            (checkout / name).symlink_to(developer_flows.ROOT / name)
        self.tools = checkout / ".tools"
        self.binary = self.root / "reference"
        self.binary.write_bytes(b"reference input")
        self.profile = self.root / "profile.json"
        self.profile.write_text("{}\n")
        self.enterContext(mock.patch.object(developer_flows, "ROOT", checkout))
        self.enterContext(mock.patch.object(rust, "TOOLS", self.tools))
        self.enterContext(mock.patch.object(developer_flows.oracle, "PROFILE", self.profile))

    def installed_tools(self, host):
        destination = self.tools if host == X86 else self.tools / host
        directory = destination / "rustup" / "toolchains" / f"{rust.TOOLCHAIN}-{host}" / "bin"
        directory.mkdir(parents=True)
        for name in ("cargo", "rustc"):
            executable = directory / name
            executable.write_text(f"{name} input for {host}\n")
            executable.chmod(0o755)
        return directory

    def subject(self, host):
        work = self.root / host
        work.mkdir()
        profile = {"profile_id": "test-profile", "binary": {"sha256": "test-digest"}}
        with mock.patch.object(rust, "rustup_host", return_value=host):
            return developer_flows.Subject(work, self.binary, profile, self.binary)

    def test_fixture_cargo_owner_matches_native_bootstrap_layout(self):
        installed = {host: self.installed_tools(host) for host in (X86, ARM)}
        for host in (X86, ARM):
            with self.subTest(host=host):
                subject = self.subject(host)
                tools = subject.work / ".tools"
                expected_root = tools if host == X86 else tools / ARM
                cargo_bin = expected_root / "cargo" / "bin"
                for name in ("cargo", "rustc"):
                    executable = cargo_bin / name
                    self.assertTrue(executable.is_symlink())
                    self.assertEqual(executable.resolve(), installed[host] / name)
                if host == ARM:
                    self.assertFalse((tools / "cargo").exists())
                with (mock.patch.object(rust, "TOOLS", tools),
                      mock.patch.object(rust, "rustup_host", return_value=host),
                      mock.patch.dict(os.environ, subject.environment, clear=True),
                      mock.patch.object(rust.subprocess, "check_output",
                                        side_effect=[f"cargo {rust.TOOLCHAIN}", f"rustc {rust.TOOLCHAIN}"]) as check,
                      mock.patch.object(rust.os, "execvpe") as execute):
                    rust.cargo(["--version"])
                self.assertEqual(
                    [call.args[0] for call in check.call_args_list],
                    [[str(cargo_bin / name), "--version"] for name in ("cargo", "rustc")],
                )
                executable, argv, environment = execute.call_args.args
                self.assertEqual(executable, str(cargo_bin / "cargo"))
                self.assertEqual(argv, [executable, "--version"])
                self.assertEqual(environment["CARGO_HOME"], str(expected_root / "cargo"))
                self.assertEqual(environment["RUSTUP_HOME"], str(expected_root / "rustup"))
                self.assertEqual(environment["RUSTC"], str(cargo_bin / "rustc"))

                protected = subject.protected()
                digest = developer_flows.h.sha256_file
                for name in ("Cargo.toml", "Cargo.lock"):
                    self.assertEqual(protected["files"][name], digest(developer_flows.FIXTURE / name))
                self.assertEqual(protected["source"]["tree/main.rs"]["sha256"],
                                 digest(developer_flows.FIXTURE / "src/main.rs"))

    def test_arm_fixture_requires_its_own_installed_compiler(self):
        legacy = self.installed_tools(X86)
        with self.assertRaisesRegex(developer_flows.h.HarnessError, "run make bootstrap-rust first"):
            self.subject(ARM)
        self.assertEqual((legacy / "cargo").read_text(), f"cargo input for {X86}\n")
        self.assertEqual((legacy / "rustc").read_text(), f"rustc input for {X86}\n")

    def test_clean_retry_records_checked_layouts_and_clock_operands(self):
        self.installed_tools(X86)
        subject = self.subject(X86)
        selected = subject.seed / "debug/rmake"
        selected.parent.mkdir(parents=True)
        selected.write_bytes(b"compiled fixture")
        manifest = subject.work / "Cargo.toml"
        recipe = (subject.work / "Makefile").read_bytes().splitlines().index(b"\t+$(CARGO) clean") + 1
        diagnostic = (b'error: duplicate key\n --> Cargo.toml:5:1\n  |\n'
                      b'5 | resolver = "3"\n  | ^^^^^^^^\n  |\n'
                      + f"make: *** [Makefile:{recipe}: clean] Error 101\n".encode())

        def run(binary, *args, target):
            self.assertEqual((binary, args, target), (self.binary, ("clean",), subject.explicit_target))
            if manifest.read_bytes().count(b'resolver = "3"\n') == 2:
                return developer_flows.CLEAN_LINE, diagnostic, 2, None, False
            shutil.rmtree(target)
            return developer_flows.CLEAN_LINE, b"     Removed 1 file, 1B total\n", 0, None, False

        original = developer_flows.file_identity(manifest.stat()) | {"sha256": developer_flows.h.sha256_file(manifest)}
        witness = {}
        with mock.patch.object(subject, "run", side_effect=run) as execute:
            with mock.patch.object(developer_flows, "digest_tree", wraps=developer_flows.digest_tree) as sample:
                reference = subject.observe(developer_flows.CLEAN_RETRY, self.binary)
                samples = sample.call_count
                sample.reset_mock()
                self.assertEqual(subject.observe(developer_flows.CLEAN_RETRY, self.binary, file_witness=witness), reference)
                self.assertEqual(sample.call_count, samples)
            self.assertEqual(execute.call_count, 4)
        before, rejected, retried = (witness[phase] for phase in ("before", "rejected", "retried"))
        self.assertEqual(before.pop("original_manifest"), original)
        self.assertEqual(before, rejected)
        self.assertNotEqual(rejected["manifest"]["sha256"], original["sha256"])
        self.assertEqual(retried["manifest_before_retry"], original)
        self.assertIsNone(retried["selected_target"])
        self.assertEqual(retried["unselected_target"], rejected["unselected_target"])
        binary = rejected["selected_target"]["tree/debug/rmake"]
        self.assertEqual(binary["sha256"], developer_flows.h.sha256_file(selected))
        self.assertNotIn("content", binary)


class DeveloperFlowWitnessReportTests(unittest.TestCase):
    def test_tree_projection_keeps_topology_and_omits_contents(self):
        file = {"type": "file", "mode": 0o644, "size": 4, "sha256": "fixture-digest",
                "hardlinks": ["tree/a", "tree/b"]}
        link = {"type": "symlink", "mode": 0o777, "target": "a"}
        sample = file | {"content": "dGVzdA=="}
        snapshot = {"tree/a": sample, "tree/b": sample, "tree/link": link}
        layout = developer_flows.tree_witness(snapshot)
        self.assertEqual(layout["tree/a"], file)
        self.assertEqual(layout["tree/a"], layout["tree/b"])
        self.assertEqual(layout["tree/link"], link)
        self.assertIn("content", snapshot["tree/a"])
        self.assertIsNone(developer_flows.tree_witness(None))

    def test_retry_witnesses_bind_to_engines_without_affecting_output_equality(self):
        catalog = developer_flows.CATALOG_DESTINATION_RETRY
        clean = developer_flows.CLEAN_RETRY
        position = {catalog: 0, clean: 0}

        def observe(case, binary, *, file_witness=None):
            success = b"done", b"", 0, None, False
            if case == "help":
                self.assertIsNone(file_witness)
                return success
            position[case] += 1
            file_witness.update(before={"mtime_ns": position[case]}, rejected={"type": "file"})
            if case == catalog and binary == candidate:
                return (b"", b"blocked", 2, None, False), success
            file_witness["retried"] = {"type": "directory"}
            return (b"", b"blocked", 2, None, False), success

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            candidate, report = root / "candidate", root / "report.json"
            candidate.touch(mode=0o700)
            args = ["developer_flows.py", "--oracle", str(root / "oracle"), "--candidate", str(candidate),
                    "--report", str(report)]
            subject = mock.Mock(benchmark_reports={})
            subject.observe.side_effect = observe
            with (mock.patch.object(sys, "argv", args),
                  mock.patch.object(developer_flows, "CASE_IDS", (catalog, clean, "help")),
                  mock.patch.object(developer_flows, "Subject", return_value=subject),
                  mock.patch.object(developer_flows.oracle, "verify", return_value={"profile_id": "test"}),
                  redirect_stdout(io.StringIO())):
                self.assertEqual(developer_flows.main(), 1)
            data = json.loads(report.read_bytes())
        catalog_row, clean_row, help_row = data["results"]
        self.assertEqual(data["passed"], 2)
        self.assertEqual(set(help_row), {"id", "pass", "errors", "runs"})
        for row, rejected_key, engines in (
            (catalog_row, "rejected_runs", ("gnu-first", "gnu-second")),
            (clean_row, "invalid_manifest_runs", ("gnu-first", "gnu-second", "candidate")),
        ):
            with self.subTest(case=row["id"]):
                self.assertEqual(tuple(row["file_witnesses"]), engines)
                self.assertEqual(tuple(record["engine"] for record in row[rejected_key]), engines)
                self.assertEqual(tuple(record["engine"] for record in row["runs"]), engines)
                for index, engine in enumerate(engines, 1):
                    self.assertEqual(row["file_witnesses"][engine], {
                        "before": {"mtime_ns": index}, "rejected": {"type": "file"},
                        "retried": {"type": "directory"},
                    })
        self.assertTrue(clean_row["pass"])
        self.assertFalse(catalog_row["pass"])
        self.assertEqual(catalog_row["errors"], ["candidate: developer retry file witness is incomplete"])


if __name__ == "__main__":
    unittest.main()
