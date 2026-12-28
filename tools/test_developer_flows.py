# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva

from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import developer_flows
import rust


X86 = "x86_64-unknown-linux-gnu"
ARM = "aarch64-unknown-linux-gnu"
HELP_OUTPUT = (b"rmake - GNU Make compatibility development\n\nAvailable targets:\n"
               b"  doctor fixture\n  check / ci fixture\n")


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
        directory.mkdir(parents=True, exist_ok=True)
        for name in ("cargo", "rustc"):
            executable = directory / name
            executable.write_text(f"{name} input for {host}\n")
            executable.chmod(0o755)
        return directory

    def subject(self, host, *, profile_path=None):
        work = self.root / host
        work.mkdir()
        profile = {"profile_id": "test-profile", "binary": {"sha256": "test-digest"}}
        with mock.patch.object(rust, "rustup_host", return_value=host):
            return developer_flows.Subject(work, self.binary, profile, self.binary, profile_path=profile_path)

    def test_subject_copies_the_selected_reference_profile(self):
        self.installed_tools(X86)
        selected = self.root / "native-profile.json"
        selected.write_bytes(b'{"profile_id":"dynamic-musl"}\n')
        subject = self.subject(X86, profile_path=selected)
        self.assertEqual((subject.profile / "profile.json").read_bytes(), selected.read_bytes())
        self.assertEqual(self.profile.read_bytes(), b"{}\n")

    def test_cold_bootstrap_preserves_paths_outside_the_logged_build_directory(self):
        self.installed_tools(X86)
        subject = self.subject(X86)
        tools = subject.work / '.tools'
        source = os.fsencode(tools / '.oracle-build-abcd1234')
        unrelated = os.fsencode(tools / '.oracle-build-keepthis')
        context = b'\x00/source/' + unrelated
        original = source + context
        log = tools / 'oracle-build.log'
        log.write_bytes(b'$ ' + source + b'/source/make-4.4.1/configure --prefix=/tmp/oracle\n')

        def without_linker_note(argv, work, environment, timeout):
            self.assertEqual(argv[:4], ['/usr/bin/objcopy', '--remove-section',
                                       '.note.gnu.build-id', str(self.binary)])
            self.assertEqual(work, subject.work)
            Path(argv[4]).write_bytes(original)
            return b'', b'', 0, None, False

        expected = os.fsencode(tools / '.oracle-build-XXXXXXXX') + context
        with mock.patch.object(developer_flows.h, 'capture', side_effect=without_linker_note):
            self.assertEqual(subject.cold_bootstrap_binary(self.binary, log), sha256(expected).hexdigest())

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

        def run(binary, *args, target, expected_status=0):
            self.assertEqual((binary, args, target), (self.binary, ("clean",), subject.explicit_target))
            if manifest.read_bytes().count(b'resolver = "3"\n') == 2:
                self.assertEqual(expected_status, 2)
                return developer_flows.CLEAN_LINE, diagnostic, 2, None, False
            self.assertEqual(expected_status, 0)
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

    def mocked_campaign(self, selected, observe):
        self.installed_tools(X86)
        candidate, report = self.root / "candidate", self.root / "report.json"
        candidate.write_bytes(b"candidate input")
        candidate.chmod(0o700)
        profile = {"profile_id": "test-profile", "binary": {"sha256": "test-digest"}}
        args = ["developer_flows.py", "--oracle", str(self.binary), "--candidate", str(candidate),
                "--report", str(report)]
        launches = []

        def execute(engine, work, env, argv):
            launches.append((engine.resolve(), argv))
            return observe(work, env, argv)

        with (mock.patch.object(sys, "argv", args),
              mock.patch.object(developer_flows, "CASE_IDS", selected),
              mock.patch.object(developer_flows.oracle, "verify", return_value=profile),
              mock.patch.object(rust, "rustup_host", return_value=X86),
              mock.patch.object(developer_flows, "execute", side_effect=execute),
              redirect_stdout(io.StringIO())):
            status = developer_flows.main()
        return status, json.loads(report.read_bytes()), launches

    def test_preflight_failure_replaces_a_stale_report_before_running_any_case(self):
        report = self.root / "summary.json"
        for candidate in (self.root / "absent", self.root, self.binary):
            args = ["--oracle", str(self.binary), "--candidate", str(candidate),
                    "--report", str(report), "--case", "help", "--case", "help"]
            with self.subTest(candidate=candidate), mock.patch.object(developer_flows, "Subject") as subject:
                for previous in (False, True):
                    if previous:
                        report.write_text('{"cases": 1, "passed": 1, "results": [{"pass": true}]}\n')
                    with self.assertRaisesRegex(developer_flows.h.HarnessError, "candidate executable"):
                        developer_flows.main(args, verify_reference=lambda _: {})
                    subject.assert_not_called()
                    self.assertEqual(report.exists(), previous)
                failure = json.loads(report.read_bytes())
                self.assertEqual(failure["requested_cases"], ["help"])
                self.assertEqual((failure["cases"], failure["passed"], failure["results"]), (0, 0, []))
                self.assertIn("candidate executable", failure["error"])
                self.assertNotIn("candidate_sha256", failure)
                report.unlink()

    def test_unrelated_or_linked_outputs_are_preserved_on_failed_setup(self):
        other = self.root / "other"
        other.write_text('{"passed": 1, "cases": 1}\n')
        report = self.root / "linked"
        report.symlink_to(other)
        for path in (report, self.binary):
            args = ["--oracle", str(self.binary), "--candidate", str(self.root / "missing"),
                    "--report", str(path)]
            before = path.read_bytes()
            with self.subTest(path=path), self.assertRaisesRegex(developer_flows.h.HarnessError,
                                                               "candidate executable"):
                developer_flows.main(args, verify_reference=lambda _: {})
            self.assertEqual(path.read_bytes(), before)
        self.assertTrue(report.is_symlink())

    def test_changed_makefile_invalidates_the_report(self):
        report = self.root / "report.json"
        report.write_text('{"cases": 1, "passed": 1}\n')
        makefile = developer_flows.ROOT / "Makefile"
        # The checkout starts with a symlink. Replace only that link with a
        # disposable copy so the original repository file stays untouched.
        content = makefile.read_bytes()
        makefile.unlink()
        makefile.write_bytes(content)

        def edit(work, env, argv):
            makefile.write_bytes(content + b"\n# new revision\n")
            return HELP_OUTPUT, b"", 0, None, False

        with self.assertRaisesRegex(developer_flows.h.HarnessError, "Makefile changed"):
            self.mocked_campaign(("help",), edit)
        failure = json.loads(report.read_bytes())
        self.assertEqual((failure["passed"], failure["results"]), (0, []))
        self.assertIn("Makefile changed", failure["error"])
        self.assertNotIn("makefile_sha256", failure)

    def test_replacement_candidate_cannot_claim_the_original_build_results(self):
        candidate = self.root / "candidate"
        report = self.root / "report.json"
        report.write_text('{"cases": 1, "passed": 1}\n')
        calls = 0

        def replace(work, env, argv):
            nonlocal calls
            calls += 1
            if calls == 3:
                candidate.write_bytes(b"unmeasured replacement")
            return HELP_OUTPUT, b"", 0, None, False

        with self.assertRaisesRegex(developer_flows.h.HarnessError, "candidate changed"):
            self.mocked_campaign(("help",), replace)
        self.assertEqual(calls, 3)
        failure = json.loads(report.read_bytes())
        self.assertEqual((failure["passed"], failure["results"]), (0, []))
        self.assertIn("candidate changed", failure["error"])
        self.assertNotIn("candidate_sha256", failure)

    def include_build(self, fault=None, style="pipe"):
        calls = 0

        def build(work, env, args):
            nonlocal calls
            phase = calls % 3
            calls += 1
            prefix = "/opt/SDK one/include" if phase == 0 else "/opt/SDK two/include"
            self.assertEqual(args, ["-j2", f"--jobserver-style={style}", f"RMAKE_INCLUDEDIR={prefix}", "build"])
            program = Path(env["CARGO_TARGET_DIR"]) / "debug/rmake"
            if phase == 0:
                self.assertFalse(program.parent.parent.exists())
                program.parent.mkdir(parents=True)
            if phase != 2 and not (fault == "stale" and phase == 1):
                data = prefix.encode()
                if fault == "digest" and calls > 6:
                    data += b"!"
                program.write_bytes(data)
                program.chmod(0o755)
            if phase == 2 and fault == "touch":
                os.utime(program, ns=(0, 0))
            header = f"   Compiling rmake v0.0.0 ({work})\n" if phase != 2 or fault == "rebuild" else ""
            err = header + f"    Finished `dev` profile [unoptimized + debuginfo] target(s) in 0.{calls}s\n"
            return developer_flows.DEV_BUILD_LINE, err.encode(), 0, None, False

        def smoke(command, _work, env, timeout):
            self.assertEqual(command[1:], ["--print-includedir"])
            self.assertNotIn("RMAKE_INCLUDEDIR", env)
            self.assertEqual(timeout, 5)
            if calls == 2 and fault == "abort":
                return b"partial", b"", 1, None, False
            prefix = Path(command[0]).read_bytes().removesuffix(b"!")
            if calls == 2 and fault == "wrong-prefix":
                prefix = b"/opt/SDK one/include"
            return prefix + b"\n", b"", 0, None, False

        return build, smoke

    def locked_build(self, fault=None):
        regular, smoke = self.include_build(style="fifo")

        def build(work, env, args):
            lock = work / "Cargo.lock"
            if b'version = "0.0.1"' not in lock.read_bytes():
                return regular(work, env, args)
            self.assertEqual(args, ["-j2", "--jobserver-style=fifo", "RMAKE_INCLUDEDIR=/opt/SDK two/include", "build"])
            target = Path(env["CARGO_TARGET_DIR"])
            if fault == "rewrite":
                lock.write_bytes(b"rewritten")
            elif fault == "extra":
                (target / "partial").touch()
            elif fault == "timestamp":
                os.utime(target / "debug/rmake", ns=(0, 0))
            line = (work / "Makefile").read_text().splitlines().index("\t+$(CARGO) build --workspace --locked") + 1
            err = (f"error: the lock file {lock} needs to be updated but --locked was passed to prevent this\n"
                   "If you want to try to generate the lock file without accessing the network, "
                   "remove the --locked flag and use --offline instead.\n"
                   f"make: *** [Makefile:{line}: build] Error 101\n")
            return developer_flows.DEV_BUILD_LINE, err.encode(), 0 if fault == "success" else 2, None, False

        return build, smoke

    def test_locked_build_retries_with_the_restored_input_and_preserves_the_old_product(self):
        build, smoke = self.locked_build()
        with mock.patch.object(developer_flows.h, "capture", side_effect=smoke):
            status, report, launches = self.mocked_campaign((developer_flows.LOCK_RETRY,), build)
        self.assertEqual((status, report["passed"], len(launches)), (0, 1, 12))
        row, = report["results"]
        for stage in ("initial_runs", "rejected_runs", "changed_runs", "runs"):
            self.assertEqual([r["status"] for r in row[stage]], [2 if stage == "rejected_runs" else 0] * 3)
        for phases in row["file_witnesses"].values():
            initial, rejected, retried, warm = (phases[k] for k in ("initial", "rejected", "changed", "unchanged"))
            self.assertEqual(initial["executable"], rejected["executable"])
            self.assertEqual(initial["smoke"], rejected["smoke"])
            self.assertNotEqual(initial["executable"]["sha256"], retried["executable"]["sha256"])
            self.assertEqual(retried["executable"], warm["executable"])
            self.assertIn(b"--locked was passed", bytes.fromhex(rejected["stderr_hex"]))

    def test_stale_lock_rejection_preserves_inputs_and_build_tree(self):
        self.installed_tools(X86)
        subject = self.subject(X86)
        lock = subject.work / "Cargo.lock"
        before = lock.read_bytes(), lock.stat().st_mtime_ns
        for fault, error in (("rewrite", "stale lock or other protected"), ("extra", "changed the Cargo target"),
                             ("timestamp", "modified the executable"), ("success", "stale lock rejection")):
            build, smoke = self.locked_build(fault)
            with (self.subTest(fault=fault), mock.patch.object(developer_flows.h, "capture", side_effect=smoke),
                  mock.patch.object(developer_flows, "execute", side_effect=lambda _, *args: build(*args))):
                with self.assertRaisesRegex(developer_flows.h.HarnessError, error):
                    subject.observe(developer_flows.LOCK_RETRY, self.binary)
                self.assertEqual((lock.read_bytes(), lock.stat().st_mtime_ns), before)
                self.assertFalse(subject.explicit_target.exists())

    def test_selfhost_runs_each_mixed_role_and_jobserver_with_a_distinct_report(self):
        recipes = (developer_flows.ROOT / "Makefile").read_text().split("test-selfhost: build\n", 1)[1]
        commands = [line.split()[-3:] for line in recipes.splitlines() if "DEVELOPER_FLOW_CASE=build-mixed-" in line]
        expected = {f"build-mixed-{role}-{style}-retry": (role, style)
                    for role in ("parent", "child") for style in ("pipe", "fifo")}
        self.assertEqual(developer_flows.MIXED_RETRIES, expected)
        self.assertCountEqual(commands, [
            [f"DEVELOPER_FLOW_CASE={case}",
             f"DEVELOPER_FLOW_REPORT=artifacts/developer-flows/selfhost-mixed-{role}-{style}.json",
             "test-developer-flows"] for case, (role, style) in expected.items()])

    def test_mixed_build_requires_shared_jobserver_and_command_line_handoff(self):
        self.installed_tools(X86)
        subject = self.subject(X86)
        child = self.root / "candidate"
        prefix = "/opt/SDK two/include"
        fifo = subject.tmp / "GMfifo123"

        def check(style="pipe", *, parent_changes=None, child_changes=None):
            auth = f"fifo:{fifo}" if style == "fifo" else "3,4"
            header = f" -j2 -Orecurse --jobserver-auth={auth} --no-print-directory -- "
            include = r"RMAKE_INCLUDEDIR=/opt/SDK\ two/include"
            make = "MAKE=../submake/make"
            common = {"auth": auth, "device": 1, "inode": 1234}
            parent = {**common, "pid": 123, "engine": str(self.binary), "includedir": None,
                      "flags": f"{header}{include} {make}", **(parent_changes or {})}
            nested = {**common, "pid": 456, "engine": str(child), "includedir": prefix,
                      "flags": f"{header}{make} {include}", **(child_changes or {})}
            for level, data in enumerate((parent, nested), 1):
                (subject.root / f"mixed-wire-{level}.json").write_text(json.dumps(data))
            result = subject.check_mixed_wire(self.binary, child, style, prefix)
            self.assertEqual(result, {"parent": parent, "child": nested})

        check()
        check("fifo")
        error = developer_flows.h.HarnessError
        for field, changed, message in (("engine", str(self.binary), "wrong make executable"),
                                        ("includedir", None, "include directory"),
                                        ("flags", " -j2", "override order"),
                                        ("pid", 123, "same process"),
                                        ("auth", "5,6", "share its jobserver"),
                                        ("device", 2, "share its jobserver"),
                                        ("inode", 1235, "share its jobserver")):
            with self.subTest(field=field), self.assertRaisesRegex(error, message):
                check(child_changes={field: changed})
        with self.assertRaisesRegex(error, "include directory"):
            check(parent_changes={"includedir": prefix})
        with self.assertRaisesRegex(error, "FIFO"):
            check("fifo", parent_changes={"pid": 124})
        os.mkfifo(fifo)
        with self.assertRaisesRegex(error, "FIFO"):
            check("fifo")

    def test_mixed_probe_requires_live_read_and_write_ends_of_one_pipe(self):
        work = self.root / "work"
        work.mkdir()
        witness = self.root / "mixed-wire-1.json"

        def probe(first, second):
            flags = f" -j2 --jobserver-auth={first},{second}"
            return subprocess.run([sys.executable, developer_flows.FIXTURE / "mixed-wire.py"],
                                  cwd=work, capture_output=True, pass_fds=(first, second), timeout=5,
                                  env={"MAKELEVEL": "1", "MAKEFLAGS": flags}, check=False)

        reader, writer = os.pipe()
        unrelated, other = os.pipe()
        for fd in (reader, writer, unrelated, other):
            self.addCleanup(os.close, fd)
        for pair in ((writer, reader), (reader, other), (unrelated, writer)):
            with self.subTest(pair=pair):
                result = probe(*pair)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"invalid jobserver pipe endpoints", result.stderr)
                self.assertFalse(witness.exists())
        result = probe(reader, writer)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads(witness.read_bytes())
        self.assertEqual(record["inode"], os.fstat(reader).st_ino)
        self.assertEqual(record["device"], os.fstat(reader).st_dev)
        self.assertEqual(record["pid"], os.getpid())

    def compile_retry(self, fault=None):
        regular, smoke = self.include_build()
        rejections = 0

        def build(work, env, args):
            nonlocal rejections
            self.assertEqual(args[:3], ["-j2", "--jobserver-style=pipe", "--output-sync=recurse"])
            source = work / "src/main.rs"
            target = Path(env["CARGO_TARGET_DIR"])
            cached = target / "debug/.fingerprint/rmake-test/output-bin-rmake"
            invalid = b'compile_error!("developer flow build failure");'
            if not source.read_bytes().startswith(invalid + b"\n"):
                if fault != "stale":
                    cached.unlink(missing_ok=True)
                return regular(work, env, args[:2] + args[3:])
            rejections += 1
            self.assertEqual(args[3:], ["RMAKE_INCLUDEDIR=/opt/SDK two/include", "build"])
            if fault == "source":
                source.write_bytes(b"replaced")
            elif fault == "timestamp":
                os.utime(target / "debug/rmake", ns=(0, 0))
            if fault != "missing":
                cached.parent.mkdir(parents=True)
                data = b'{"message":"developer flow build failure","spans":[{"file_name":"src/main.rs"}]}\n'
                if fault == "different" and rejections == 3:
                    data += b"\n"
                cached.write_bytes(data if fault != "wrong" else b"unrelated")
            line = (work / "Makefile").read_text().splitlines().index("\t+$(CARGO) build --workspace --locked") + 1
            err = (f"   Compiling rmake v0.0.0 ({work})\n"
                   "error: developer flow build failure\n --> src/main.rs:1:1\n  |\n"
                   '1 | compile_error!("developer flow build failure");\n'
                   "  | ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n\n"
                   'error: could not compile `rmake` (bin "rmake") due to 1 previous error\n'
                   f"make: *** [Makefile:{line}: build] Error 101\n")
            return developer_flows.DEV_BUILD_LINE, err.encode(), 2, None, fault == "child"

        return build, smoke

    def test_compiler_retry_preserves_the_program_and_compares_the_cached_diagnostic(self):
        for fault in (None, "different"):
            build, smoke = self.compile_retry(fault)
            with self.subTest(fault=fault), mock.patch.object(developer_flows.h, "capture", side_effect=smoke):
                status, report, launches = self.mocked_campaign((developer_flows.COMPILE_RETRY,), build)
                self.assertEqual((status, report["passed"]), (1, 0) if fault else (0, 1))
                self.assertEqual(len(launches), 12)
                row, = report["results"]
                self.assertEqual([r["status"] for r in row["rejected_runs"]], [2, 2, 2])
                for stages in row["file_witnesses"].values():
                    first, failed, retry, warm = (stages[key] for key in ("initial", "rejected", "changed", "unchanged"))
                    self.assertEqual(first["executable"], failed["executable"])
                    self.assertEqual(first["smoke"], failed["smoke"])
                    self.assertNotEqual(first["executable"]["sha256"], retry["executable"]["sha256"])
                    self.assertEqual(retry["executable"], warm["executable"])
                    self.assertRegex(failed["diagnostic_sha256"], r"^[0-9a-f]{64}$")
                    self.assertTrue(all(item["diagnostic_sha256"] is None for item in (first, retry, warm)))

    def test_compiler_retry_rejects_changed_inputs_products_and_missing_or_stale_diagnostics(self):
        self.installed_tools(X86)
        subject = self.subject(X86)
        source = subject.work / "src/main.rs"
        before = source.read_bytes(), developer_flows.file_identity(source.stat())
        for fault, message in (("source", "changed the invalid source"), ("timestamp", "modified the executable"),
                               ("missing", "missing compiler diagnostic"), ("wrong", "cached diagnostic"),
                               ("stale", "left a cached compiler diagnostic"), ("child", "compiler rejection")):
            build, smoke = self.compile_retry(fault)
            with (self.subTest(fault=fault), mock.patch.object(developer_flows.h, "capture", side_effect=smoke),
                  mock.patch.object(developer_flows, "execute", side_effect=lambda _, *args: build(*args))):
                with self.assertRaisesRegex(developer_flows.h.HarnessError, message):
                    subject.observe(developer_flows.COMPILE_RETRY, self.binary)
                self.assertEqual((source.read_bytes(), developer_flows.file_identity(source.stat())), before)
                self.assertFalse(subject.explicit_target.exists())

    def test_release_rejection_requires_the_warm_development_goal(self):
        self.installed_tools(X86)
        subject = self.subject(X86)
        source = subject.work / 'src/release_only.rs'
        original = b'// private release input\n'
        source.write_bytes(original)
        identity = developer_flows.file_identity(source.stat())
        commands = developer_flows.DEV_BUILD_LINE + developer_flows.BUILD_LINE
        with mock.patch.object(subject, 'run', return_value=(commands, b'release error\n', 2, None, False)) as run:
            with self.assertRaisesRegex(developer_flows.h.HarnessError, 'warm development build'):
                subject.reject_compile_error(self.binary, ['-j1'], profile='release')
        run.assert_called_once_with(self.binary, '-j1', 'build', 'release',
                                    target=subject.explicit_target, expected_status=2)
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(developer_flows.file_identity(source.stat()), identity)

    def test_leftover_child_after_gnu_compiler_failure_stops_the_retry(self):
        build, smoke = self.compile_retry("child")
        with mock.patch.object(developer_flows.h, "capture", side_effect=smoke):
            status, report, launches = self.mocked_campaign((developer_flows.COMPILE_RETRY, "doctor"), build)
        self.assertEqual((status, report["cases"], report["passed"], len(launches)), (1, 1, 0, 2))
        unexpected = report["unexpected_gnu"]
        self.assertEqual((unexpected["case"], unexpected["engine"]), (developer_flows.COMPILE_RETRY, "gnu-first"))
        initial, smoke, failed = unexpected["observations"]
        self.assertEqual([item["status"] for item in (initial, smoke, failed)], [0, 0, 2])
        self.assertEqual(failed["expected_status"], 2)
        self.assertTrue(failed["leftover_processes"])
        self.assertIn(b"developer flow build failure", bytes.fromhex(failed["stderr_hex"]))

    def test_incremental_build_checks_every_phase_and_reports_raw_cargo_times(self):
        for fault in (None, "digest"):
            with self.subTest(fault=fault):
                build, smoke = self.include_build(fault)
                with mock.patch.object(developer_flows.h, "capture", side_effect=smoke) as capture:
                    status, report, launches = self.mocked_campaign((developer_flows.INCLUDE_BUILD,), build)
                self.assertEqual((len(launches), capture.call_count), (9, 9))
                self.assertEqual((status, report["passed"]), (0, 1) if not fault else (1, 0))
                row, = report["results"]
                if fault:
                    self.assertIn("executable hashes differ", row["errors"][0])
                engines = ["gnu-first", "gnu-second", "candidate"]
                for key in ("initial_runs", "changed_runs", "runs"):
                    self.assertEqual([item["engine"] for item in row[key]], engines)
                    errors = {bytes.fromhex(item["stderr_hex"]) for item in row[key]}
                    self.assertEqual(len(errors), 1)
                    self.assertIn(b"<cargo-elapsed>", errors.pop())
                for index, engine in enumerate(engines):
                    stages = row["file_witnesses"][engine]
                    first, changed, warm = (stages[phase] for phase in ("initial", "changed", "unchanged"))
                    self.assertNotEqual(first["executable"]["sha256"], changed["executable"]["sha256"])
                    self.assertEqual(changed["executable"], warm["executable"])
                    self.assertEqual(bytes.fromhex(warm["smoke"]["stdout_hex"]), b"/opt/SDK two/include\n")
                    self.assertTrue(bytes.fromhex(warm["stderr_hex"]).endswith(f"0.{index * 3 + 3}s\n".encode()))

    def test_incremental_build_rejects_stale_or_rebuilt_outputs_and_cleans_its_target(self):
        self.installed_tools(X86)
        subject = self.subject(X86)
        for fault, diagnostic in (("stale", "kept the old executable"), ("wrong-prefix", "compiled include directory"),
                                  ("rebuild", "unchanged Cargo compilation"), ("touch", "modified the executable")):
            build, smoke = self.include_build(fault)
            with (self.subTest(fault=fault), mock.patch.object(developer_flows.h, "capture", side_effect=smoke),
                  mock.patch.object(developer_flows, "execute", side_effect=lambda _, *args: build(*args))):
                with self.assertRaisesRegex(developer_flows.h.HarnessError, diagnostic):
                    subject.observe(developer_flows.INCLUDE_BUILD, self.binary)
                self.assertFalse(subject.explicit_target.exists())

    def test_incremental_build_stops_on_an_unexpected_gnu_product_status(self):
        build, smoke = self.include_build("abort")
        with mock.patch.object(developer_flows.h, "capture", side_effect=smoke):
            status, report, launches = self.mocked_campaign((developer_flows.INCLUDE_BUILD, "help"), build)
        self.assertEqual((status, len(launches)), (1, 2))
        observations = report["unexpected_gnu"]["observations"]
        self.assertEqual([item["status"] for item in observations], [0, 0, 0, 1])
        self.assertEqual(observations[-1]["argv"][1:], ["--print-includedir"])
        self.assertEqual(observations[-1]["stdout_hex"], b"partial".hex())

    def profile_build(self, fault=None):
        calls = 0

        def build(work, env, args):
            nonlocal calls
            phase = calls % 3
            calls += 1
            goals = (["build", "release"], ["release"], ["build"])[phase]
            libdir = "/opt/SDK two/lib" if phase == 1 else "/opt/SDK one/lib"
            self.assertEqual(args, ["-j1", f"RMAKE_LIBDIR={libdir}", *goals])
            target = Path(env["CARGO_TARGET_DIR"])
            if phase == 0:
                self.assertFalse(target.exists())
            out, err = b"", b""
            for goal in goals:
                dev = goal == "build"
                program = target / ("debug" if dev else "release") / "rmake"
                out += developer_flows.DEV_BUILD_LINE if dev else developer_flows.BUILD_LINE
                if phase != 2:
                    err += f"   Compiling rmake v0.0.0 ({work})\n".encode()
                    program.parent.mkdir(exist_ok=True, parents=True)
                    program.write_bytes(libdir.encode())
                    program.chmod(0o755)
                label = "`dev` profile [unoptimized + debuginfo]" if dev else "`release` profile [optimized]"
                err += f"    Finished {label} target(s) in 0.{calls}s\n".encode()
            if phase == 0 and fault == "extra":
                err += b"unexpected Cargo output\n"
            if phase == 1 and fault == "debug-changed":
                os.utime(target / "debug/rmake", ns=(0, 0))
            if phase == 2 and fault == "release-changed":
                os.utime(target / "release/rmake", ns=(0, 0))
            return out, err, 0, None, False

        def smoke(command, _work, env, timeout):
            self.assertEqual((command[1:], timeout), (["--print-profile"], 5))
            self.assertNotIn("RMAKE_LIBDIR", env)
            program = Path(command[0])
            debug = program.parent.name == "debug"
            path = program.read_text()
            if not debug and fault == "wrong-profile":
                debug = True
            if calls == 2 and not debug and fault == "old-libdir":
                path = "/opt/SDK one/lib"
            return f"debug_assertions={str(debug).lower()} libdir={path}\n".encode(), b"", 0, None, False

        return build, smoke

    def test_both_products_are_checked_after_every_build_invocation(self):
        build, smoke = self.profile_build()
        with mock.patch.object(developer_flows.h, "capture", side_effect=smoke) as sample:
            status, report, launches = self.mocked_campaign((developer_flows.PROFILE_BUILD,), build)
        self.assertEqual((status, len(launches), sample.call_count), (0, 9, 18))
        row, = report["results"]
        for key, count in (("initial_runs", 2), ("changed_runs", 1), ("runs", 1)):
            self.assertEqual(len(row[key]), 3)
            for record in row[key]:
                self.assertEqual(bytes.fromhex(record["stderr_hex"]).count(b"<cargo-elapsed>"), count)
        for phases in row["file_witnesses"].values():
            first, changed, warm = (phases[name]["products"] for name in ("initial", "changed", "unchanged"))
            self.assertEqual(first["debug"], changed["debug"])
            self.assertNotEqual(first["release"]["executable"]["sha256"], changed["release"]["executable"]["sha256"])
            self.assertEqual(changed, warm)

    def test_profile_isolation_rejects_changed_siblings_and_incorrect_products(self):
        self.installed_tools(X86)
        subject = self.subject(X86)
        for fault, message in (("extra", "unexpected Cargo output"), ("wrong-profile", "compiled release configuration"),
                               ("old-libdir", "compiled release configuration"),
                               ("debug-changed", "modified the executable for debug"),
                               ("release-changed", "modified the executable for release")):
            build, smoke = self.profile_build(fault)
            with (self.subTest(fault=fault), mock.patch.object(developer_flows.h, "capture", side_effect=smoke),
                  mock.patch.object(developer_flows, "execute", side_effect=lambda _, *args: build(*args))):
                with self.assertRaisesRegex(developer_flows.h.HarnessError, message):
                    subject.observe(developer_flows.PROFILE_BUILD, self.binary)
                self.assertFalse(subject.explicit_target.exists())

    def test_first_gnu_unexpected_process_stops_campaign(self):
        for status, limit, children in ((-9, "timeout", False), (2, None, False), (0, None, True)):
            with self.subTest(status=status, limit=limit, children=children):
                raw = (b"partial\x80\n", b"diagnostic\xff\n", status, limit, children)
                observe = mock.Mock(return_value=raw)
                result, report, launches = self.mocked_campaign(("help", "doctor"), observe)
                self.assertEqual(launches, [(self.binary, ["help"])])
                self.assertEqual(result, 1)
                self.assertEqual((report["cases"], report["passed"]), (1, 0))
                self.assertEqual(report["results"][0]["runs"], [])
                unexpected = report["unexpected_gnu"]
                self.assertEqual((unexpected["case"], unexpected["engine"]), ("help", "gnu-first"))
                observation, = unexpected["observations"]
                self.assertEqual(observation.pop("argv")[1:], ["--no-print-directory", "help"])
                self.assertEqual(observation, {
                    "expected_status": 0, "stdout_hex": raw[0].hex(), "stderr_hex": raw[1].hex(),
                    "status": status, "limit": limit, "leftover_processes": children,
                })

    def test_setup_abort_writes_empty_partial_report(self):
        abort = developer_flows.h.HarnessError("cannot reap mocked process")
        observe = mock.Mock(side_effect=abort)
        status, report, launches = self.mocked_campaign(("clean-ordinary",), observe)
        self.assertEqual(launches, [(self.binary, ["-j2", "--jobserver-style=pipe", "build"])])
        self.assertEqual(status, 1)
        self.assertEqual((report["cases"], report["passed"], report["results"]), (0, 0, []))
        unexpected = report["unexpected_gnu"]
        self.assertEqual((unexpected["case"], unexpected["engine"]), (None, "gnu-setup"))
        observation, = unexpected["observations"]
        self.assertEqual(observation.pop("argv")[1:], ["--no-print-directory", *launches[0][1]])
        self.assertEqual(observation, {"expected_status": 0, "capture_error": str(abort)})

    def test_gnu_second_abort_keeps_completed_cases_and_first_observation(self):
        doctor_calls = 0

        def observe(work, _env, args):
            nonlocal doctor_calls
            if args == ["help"]:
                return HELP_OUTPUT, b"", 0, None, False
            self.assertEqual(args, ["doctor"])
            doctor_calls += 1
            if doctor_calls == 2:
                return b"doctor partial\n", b"", -15, None, False
            oracle = work / ".tools/oracle/bin/make"
            return (b"python3 tools/rust.py cargo --version\ncargo 1.90.0 (abc 2025-09-01)\n"
                    + (f'python3 tools/oracle.py verify --binary "{oracle}"\n'
                       f"Verified GNU Make 4.4.1: {oracle}\n"
                       f"Profile test-profile; binary SHA256 test-digest\n").encode(), b"", 0, None, False)

        status, report, launches = self.mocked_campaign(("help", "doctor", "warm-bootstrap-oracle"), observe)
        self.assertEqual([args for _, args in launches], [["help"]] * 3 + [["doctor"]] * 2)
        self.assertEqual([binary.name for binary, _ in launches], ["reference", "reference", "candidate",
                                                                   "reference", "reference"])
        self.assertEqual((status, report["cases"], report["passed"]), (1, 2, 1))
        help_row, doctor_row = report["results"]
        self.assertEqual((help_row["id"], help_row["pass"], len(help_row["runs"])), ("help", True, 3))
        self.assertEqual((doctor_row["id"], doctor_row["pass"]), ("doctor", False))
        self.assertEqual([run["engine"] for run in doctor_row["runs"]], ["gnu-first"])
        unexpected = report["unexpected_gnu"]
        self.assertEqual((unexpected["case"], unexpected["engine"]), ("doctor", "gnu-second"))
        self.assertEqual([run["status"] for run in unexpected["observations"]], [-15])

    def test_clean_status_two_remains_an_intentional_observation(self):
        retry = developer_flows.CLEAN_RETRY
        for abort_retry in (False, True):
            with self.subTest(abort_retry=abort_retry):
                def observe(work, env, args):
                    target = Path(env["CARGO_TARGET_DIR"])
                    if args[-1] == "build":
                        executable = target / "debug/rmake"
                        executable.parent.mkdir(parents=True)
                        executable.write_bytes(b"\x7fELF fixture")
                        return b"python3 tools/rust.py cargo build --workspace --locked\n", b"", 0, None, False
                    self.assertEqual(args, ["clean"])
                    manifest = work / "Cargo.toml"
                    if manifest.read_bytes().count(b'resolver = "3"\n') == 2:
                        line = (work / "Makefile").read_bytes().splitlines().index(b"\t+$(CARGO) clean") + 1
                        diagnostic = (b'error: duplicate key\n --> Cargo.toml:5:1\n  |\n'
                                      b'5 | resolver = "3"\n  | ^^^^^^^^\n  |\n'
                                      + f"make: *** [Makefile:{line}: clean] Error 101\n".encode())
                        return developer_flows.CLEAN_LINE, diagnostic, 2, None, False
                    if abort_retry:
                        return b"retry partial\n", b"", -15, None, False
                    shutil.rmtree(target)
                    return developer_flows.CLEAN_LINE, b"     Removed 1 file, 1B total\n", 0, None, False

                status, report, launches = self.mocked_campaign((retry,), observe)
                self.assertEqual([args[-1] for _, args in launches], ["build"] + ["clean"] * (2 if abort_retry else 6))
                row, = report["results"]
                if abort_retry:
                    self.assertEqual(status, 1)
                    unexpected = report["unexpected_gnu"]
                    self.assertEqual((unexpected["case"], unexpected["engine"]), (retry, "gnu-first"))
                    self.assertEqual([(run["expected_status"], run["status"]) for run in unexpected["observations"]],
                                     [(2, 2), (0, -15)])
                    self.assertEqual(row["invalid_manifest_runs"], [])
                    self.assertEqual(row["runs"], [])
                    continue
                self.assertEqual((status, report["cases"], report["passed"]), (0, 1, 1))
                self.assertEqual(set(report), {"passed", "cases", "oracle_profile", "candidate_sha256",
                                               "makefile_sha256", "results"})
                self.assertEqual([run["status"] for run in row["invalid_manifest_runs"]], [2, 2, 2])
                self.assertEqual([run["status"] for run in row["runs"]], [0, 0, 0])
                self.assertEqual(set(row["file_witnesses"]), {"gnu-first", "gnu-second", "candidate"})

    def test_modeled_and_candidate_mismatches_do_not_stop_comparison(self):
        success = (HELP_OUTPUT, b"", 0, None, False)
        observe = mock.Mock(side_effect=[(b"wrong help", b"", 0, None, False), success,
                                         (b"candidate partial", b"", -9, "timeout", False)])
        status, report, launches = self.mocked_campaign(("help",), observe)
        self.assertEqual([binary.name for binary, _ in launches], ["reference", "reference", "candidate"])
        self.assertEqual(status, 1)
        self.assertNotIn("unexpected_gnu", report)
        row, = report["results"]
        self.assertEqual([run["engine"] for run in row["runs"]], ["gnu-second"])
        self.assertEqual(len(row["errors"]), 2)
        self.assertTrue(row["errors"][0].startswith("gnu-first: help entry points:"))
        self.assertTrue(row["errors"][1].startswith("candidate: help model:"))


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
