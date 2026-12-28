#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Strict GNU2 comparison of the bounded owned-catalog NLS profiles."""
import argparse
import base64
import gzip
import hashlib
import json
import os
from dataclasses import replace
from pathlib import Path
import signal
import stat
import sys
import tempfile

import catalogs
import conformance as h
import locale_data
import native_modules as native
import oracle as reference

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests/nls"
LOAD_NUMERIC_LOCALE = "ps_AF.ISIRI-3342"
DEBUG_TURKISH_LOCALE = "tr_TR.UTF-8"
LOADER_WITNESS = """
import ctypes
import locale
import os
import sys
locale.setlocale(locale.LC_ALL, "")
library = ctypes.CDLL(None)
library.dlopen.argtypes = [ctypes.c_char_p, ctypes.c_int]
library.dlopen.restype = ctypes.c_void_p
library.dlsym.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
library.dlsym.restype = ctypes.c_void_p
library.dlerror.argtypes = []
library.dlerror.restype = ctypes.c_char_p
flags = os.RTLD_LAZY | os.RTLD_GLOBAL
kind = sys.argv[1]
if kind == "open":
    assert not library.dlopen(b"absent_nls.so", flags)
else:
    assert kind == "symbol"
    handle = library.dlopen(b"./loader_probe.so", flags)
    assert handle
    assert not library.dlsym(handle, b"nls_missing_setup")
message = library.dlerror()
assert message
os.write(1, message)
"""


OS_WITNESS = """
import ctypes
import errno
import locale
import os
import signal
import sys
locale.setlocale(locale.LC_ALL, "")
is_signal = sys.argv[2:] == ["signal"]
function = getattr(ctypes.CDLL(None), "strsignal" if is_signal else "strerror")
function.argtypes = [ctypes.c_int]
function.restype = ctypes.c_char_p
os.write(1, function(getattr(signal if is_signal else errno, sys.argv[1])))
"""

NUMERIC_WITNESS = """
import ctypes
import locale
import os
locale.setlocale(locale.LC_ALL, "")
radix = ctypes.CDLL(None).nl_langinfo
radix.argtypes = [ctypes.c_int]
radix.restype = ctypes.c_char_p
os.write(1, radix(locale.RADIXCHAR))
"""

DEBUG_CTYPE_WITNESS = """
import ctypes
import locale
import os
locale.setlocale(locale.LC_ALL, "")
lower = ctypes.CDLL(None).tolower
lower.argtypes = [ctypes.c_int]
lower.restype = ctypes.c_int
os.write(1, b"\\n".join((
    locale.setlocale(locale.LC_CTYPE).encode(),
    locale.setlocale(locale.LC_MESSAGES).encode(),
    bytes(lower(byte) for byte in b"IiNn"),
)))
"""


def os_detail_witness(case, runtime, fact, kind):
    name, locale = fact
    supported = {"SIGTERM"} if kind == "signal" else {
        "ENOENT", "ENOTDIR", "EISDIR", "ENOSPC", "ENOLCK", "ELOOP", "ENAMETOOLONG", "EACCES",
    }
    assert name in supported
    assert locale in {"C", "fr_FR.UTF-8", "C.UTF-8"}
    variables = {**case.environment, "LC_ALL": locale, "LANG": locale}
    variables.pop("LD_PRELOAD", None)
    environment = h.clean_environment(runtime, variables)
    out, err, status, limit, leftovers = h.capture(
        [sys.executable, "-c", OS_WITNESS, name, kind], runtime / "work", environment, 5,
    )
    if status or err or limit or leftovers or not out or b"\n" in out:
        raise h.HarnessError("could not witness public libc diagnostic text")
    expected = dict(case.expected)
    stream = "stdout_hex" if case.output == "merged" else "stderr_hex"
    text = bytes.fromhex(expected[stream])
    marker = b"@SIGNAL_DETAIL@" if kind == "signal" else b"@OS_DETAIL@"
    if text.count(marker) != 1:
        raise h.HarnessError(f"expected one exact independent {kind} slot")
    expected[stream] = text.replace(marker, out).hex()
    return replace(case, expected=expected), out


def cases(selection):
    data = json.loads((DATA / "models.json").read_bytes())
    structure = json.loads((DATA / "structure.json").read_bytes())
    producers = json.loads((DATA / "producers.json").read_bytes())
    loader = json.loads((DATA / "loader.json").read_bytes())
    include = json.loads((DATA / "include.json").read_bytes())
    remake = json.loads((DATA / "remake.json").read_bytes())
    repeat = json.loads((DATA / "repeat.json").read_bytes())
    replay = json.loads((DATA / "optional-replay.json").read_bytes())
    low_resolution = json.loads((DATA / "low-resolution.json").read_bytes())
    touch_open = json.loads((DATA / "touch-open.json").read_bytes())
    cleanup = json.loads((DATA / "cleanup.json").read_bytes())
    wait_notice = json.loads((DATA / "wait-notice.json").read_bytes())
    intermediate = json.loads((DATA / "intermediate-policy.json").read_bytes())
    file_io = json.loads((DATA / "file-io.json").read_bytes())
    output_lock = json.loads((DATA / "output-lock.json").read_bytes())
    debug_options = json.loads((DATA / "debug-options.json").read_bytes())
    suites = (data, structure, producers, loader, include, remake, repeat, replay, low_resolution,
              touch_open, cleanup, wait_notice, intermediate, file_io, output_lock, debug_options)
    if tuple(len(suite["rows"]) for suite in suites) != (30, 67, 335, 24, 20, 14, 13, 18, 16, 15, 26, 13, 18, 12, 13, 10):
        raise h.HarnessError("unexpected NLS model inventory")
    shuffle_option = json.loads((DATA / "shuffle-option.json").read_bytes())
    if len(shuffle_option["rows"]) != 14 or shuffle_option["fixture_sha256"]:
        raise h.HarnessError("unexpected shuffle option models")
    intcmp = json.loads((DATA / "intcmp.json").read_bytes())
    if len(intcmp["rows"]) != 25 or intcmp["fixture_sha256"]:
        raise h.HarnessError("unexpected intcmp models")
    archive = json.loads((DATA / "archive.json").read_bytes())
    if len(archive["rows"]) != 16 or archive["fixture_sha256"]:
        raise h.HarnessError("unexpected archive diagnostic models")
    suites += (shuffle_option, intcmp, archive)
    rows = [row for suite in suites for row in suite["rows"]]
    if len({row["id"] for row in rows}) != len(rows):
        raise h.HarnessError("duplicate NLS model ID")
    if any(suite["reference_catalog_sha256"] != data["reference_catalog_sha256"]
           for suite in suites[1:]):
        raise h.HarnessError("NLS catalog identity differs across suites")
    unknown = set(selection) - {row["id"] for row in rows}
    if unknown:
        raise h.HarnessError("unknown exact NLS IDs: " + ", ".join(sorted(unknown)))
    fixtures = {**data["fixture_sha256"]}
    new_fixtures = producers["fixture_sha256"]
    if (set(fixtures) != {"nls_probe.c", "nls_control.c"}
            or set(new_fixtures) != {"nls_control.c", "producer_native.c", "signal_locale.c"}):
        raise h.HarnessError("unexpected owned NLS source inventory")
    if new_fixtures["nls_control.c"] != fixtures["nls_control.c"]:
        raise h.HarnessError("shared NLS fixture identity differs")
    fixtures["producer_native.c"] = new_fixtures["producer_native.c"]
    fixtures["signal_locale.c"] = new_fixtures["signal_locale.c"]
    loader_fixtures = loader["fixture_sha256"]
    if (set(loader_fixtures) != {"nls_control.c", "loader_probe.c", "lookup_fault.c"}
            or loader_fixtures["nls_control.c"] != fixtures["nls_control.c"]):
        raise h.HarnessError("loader fixture inventory or shared source identity differs")
    fixtures.update(loader_fixtures)
    include_fixtures = include["fixture_sha256"]
    if set(include_fixtures) != {"nls_control.c", "include_errno.c"} or include_fixtures["nls_control.c"] != fixtures["nls_control.c"]:
        raise h.HarnessError("include fixture inventory or shared source identity differs")
    fixtures["include_errno.c"] = include_fixtures["include_errno.c"]
    if remake["fixture_sha256"] != {"nls_control.c": fixtures["nls_control.c"]}:
        raise h.HarnessError("remake fixture inventory or shared source identity differs")
    lock_fixtures = output_lock["fixture_sha256"]
    if set(lock_fixtures) != {"lock_errno.c"}:
        raise h.HarnessError("output lock fixture inventory differs")
    fixtures.update(lock_fixtures)
    cleanup_fixtures = cleanup["fixture_sha256"]
    if (set(cleanup_fixtures) != {"recipe_unlink_errno.c", "nls_control.c"}
            or cleanup_fixtures["nls_control.c"] != fixtures["nls_control.c"]):
        raise h.HarnessError("cleanup fixture inventory differs")
    fixtures.update(cleanup_fixtures)
    if any(suite["fixture_sha256"] for suite in (repeat, replay, low_resolution, touch_open,
                                                wait_notice, intermediate, file_io, debug_options)):
        raise h.HarnessError("unexpected source fixtures for later diagnostic cases")
    for name, expected in fixtures.items():
        if h.sha256_file(DATA / name) != expected:
            raise h.HarnessError("NLS fixture source hash differs: " + name)
    if any(module["source"] not in fixtures for row in rows for module in row["modules"]):
        raise h.HarnessError("NLS model refers to unpinned source")
    return data, [row for row in rows if not selection or row["id"] in selection]


def prepare(row, environment):
    expected = row["expected"]
    modules = tuple(native.Module(module["source"], module["filename"], tuple(module["defines"])) for module in row["modules"])
    if "args_hex" in row:
        if "args" in row:
            raise h.HarnessError("args and args_hex are mutually exclusive: " + row["id"])
        args = h.decode_hex_arguments(row["args_hex"], row["id"])
    else:
        args = row["args"]
    def expected_bytes(name):
        literal, hex_bytes = expected.get(name), expected.get(name + "_hex")
        if (literal is None) == (hex_bytes is None):
            raise h.HarnessError("expected exactly one NLS byte representation: " + name)
        return literal.encode() if literal is not None else bytes.fromhex(hex_bytes)
    return native.Model(row["id"], {name: bytes.fromhex(value) for name, value in row["files"].items()},
                        {"exit_code": expected["exit_code"], "stdout_hex": expected_bytes("stdout").hex(),
                         "stderr_hex": expected_bytes("stderr").hex()}, expected_bytes("seen"), modules,
                        tuple(args), {**row["environment"], **environment},
                        symlinks=row.get("symlinks", {}), mtimes_ns=row.get("mtimes_ns", {}),
                        output=row.get("output", "separate"))


def observe_touch_access(case, runtime, executable, access):
    h.reset_workspace(case, runtime, executable)
    target = runtime / "work/target"
    initial = target.stat()
    argv = [str(runtime / "bin/make"), *case.args]
    if os.geteuid() == 0:
        argv[:0] = ["/usr/bin/setpriv", "--bounding-set=-dac_override,-dac_read_search"]
    target.chmod(access["mode"])
    try:
        out, err, status, limit, leftovers = h.capture(
            argv, runtime / "work", h.clean_environment(runtime, case.environment), case.timeout)
        final = target.stat()
    finally:
        # The common byte snapshot must be able to read the target after the probe.
        target.chmod(stat.S_IMODE(initial.st_mode))
    files = h.snapshot({name: runtime / name for name in ("work", "home", "tmp")})
    exact_time = final.st_mtime_ns
    original_time = initial.st_mtime_ns
    mode = stat.S_IMODE(final.st_mode)
    mtime_matches = exact_time > original_time if access["updates_mtime"] else exact_time == original_time
    evidence = {"touch_mode": mode, "original_touch_mtime_ns": original_time,
                "observed_touch_mtime_ns": exact_time,
                "touch_access_matches": mode == access["mode"] and mtime_matches}
    return h.Observation(out, err, status, limit, files, leftovers), evidence


def interrupt_intermediate(case, runtime, executable, name, retains_directory):
    work = runtime / "work"
    marker = work / "ready"
    target = work / native.safe_relative(name)
    generated = work / "saved" if retains_directory else target
    delivered = False

    def observe(pid, _stdout):
        nonlocal delivered
        if delivered or not marker.is_file() or marker.read_bytes() != b"ready\n":
            return
        if ((retains_directory and not target.is_dir())
                or not generated.is_file() or generated.read_bytes() != b"generated\n"):
            raise h.HarnessError("interrupted fixture did not create its intermediate")
        descriptor = os.pidfd_open(pid)
        try:
            signal.pidfd_send_signal(descriptor, signal.SIGTERM)
            delivered = True
        finally:
            os.close(descriptor)

    value = h.execute(case, runtime, executable, observe=observe)
    if not delivered:
        raise h.HarnessError("interrupted fixture did not reach controlled signal delivery")
    return value


def loader_witness(case, runtime, kind):
    if kind not in ("open", "symbol"):
        raise h.HarnessError("unknown raw loader witness")
    environment = dict(case.environment)
    environment.pop("LD_PRELOAD", None)
    out, err, status, limit, leftovers = h.capture(
        [sys.executable, "-c", LOADER_WITNESS, kind], runtime / "work",
        h.clean_environment(runtime, environment), 5,
    )
    if status or err or limit or leftovers or not out or b"\n" in out:
        raise h.HarnessError("could not witness the raw loader error")
    expected = dict(case.expected)
    text = bytes.fromhex(expected["stderr_hex"])
    if text.count(b"@LOADER_DETAIL@") != 1:
        raise h.HarnessError("loader model must declare exactly one detail argument")
    expected["stderr_hex"] = text.replace(b"@LOADER_DETAIL@", out).hex()
    return replace(case, expected=expected), out


def prepare_reference(oracle, catalog_sha256, locale_root):
    catalogs.verify(ROOT / "catalogs")
    oracle = oracle.resolve()
    oracle_profile = reference.verify(oracle)
    prefixes = [arg.removeprefix("--prefix=") for arg in oracle_profile.get("build", {}).get("configure_args", []) if arg.startswith("--prefix=")]
    if len(prefixes) != 1 or not Path(prefixes[0]).is_absolute():
        raise h.HarnessError("reference profile must identify its configured catalog prefix")
    catalog = Path(prefixes[0]) / "share/locale/fr/LC_MESSAGES/make.mo"
    if h.sha256_file(catalog) != catalog_sha256:
        raise h.HarnessError("reference French message catalog identity differs")
    profile = locale_data.provision(locale_root.resolve())
    return oracle, oracle_profile, catalog, profile


def release_on_wait_notice(runtime):
    notices = (
        b"make: *** Waiting for unfinished jobs....\n",
        "make: *** Attente des tâches non terminées....\n".encode(),
    )
    release = runtime / "work/release"

    def observe(_stdout, stderr):
        # Either notice frees the worker. The exact bytes are checked separately.
        if not release.exists() and any(notice in stderr for notice in notices):
            if (runtime / "work/held").read_bytes() != b"ready\n":
                raise h.HarnessError("wait diagnostic did not hold a live sibling")
            release.write_bytes(b"yes\n")

    return observe


def prepare_latin1_ctype(profile, root):
    # Provisioning has already verified the package and the full input tree.
    prefix = Path(profile["environment"]["LOCPATH"]).parent / "prefix/usr"
    i18n = prefix / "share/i18n"
    charmap = root / "ISO-8859-1"
    charmap.write_bytes(gzip.decompress((i18n / "charmaps/ISO-8859-1.gz").read_bytes()))
    locales = root / "latin1-locales"
    locales.mkdir()
    result = locale_data.run(
        [str(prefix / "bin/localedef"), "--no-archive", "-i", str(i18n / "locales/fr_FR"),
         "-f", str(charmap), str(locales / "fr_FR.ISO-8859-1")],
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": str(root), "I18NPATH": str(i18n)},
        umask=0o022,
    )
    if result.stdout or result.stderr:
        raise h.HarnessError("localedef emitted an unexpected Latin-1 diagnostic")
    return {"LOCPATH": str(locales)}


def prepare_load_numeric_locale(profile, root):
    # The signed package profile has already verified the complete input tree.
    prefix = Path(profile["environment"]["LOCPATH"]).parent / "prefix/usr"
    i18n = prefix / "share/i18n"
    definition = i18n / "locales/ps_AF"
    charmap = root / "ISIRI-3342"
    charmap.write_bytes(gzip.decompress((i18n / "charmaps/ISIRI-3342.gz").read_bytes()))
    source_hash = h.sha256_file(definition)
    charmap_hash = h.sha256_file(charmap)
    if (source_hash != "2aef0524b8df3f2030722087c09a44a4c122e850506d92e880455f9a1f537d3b"
            or charmap_hash != "629a77aaef08bcfd748df04aa3860a783535e2a275476975ad46ec5506256a1d"):
        raise h.HarnessError("numeric locale definition or charmap differs")
    locales = root / "load-numeric-locales"
    locales.mkdir()
    # Some other ps_AF categories use characters outside this charmap.
    generated = locale_data.run(
        [str(prefix / "bin/localedef"), "-c", "--no-archive", "-i", str(definition),
         "-f", str(charmap), str(locales / LOAD_NUMERIC_LOCALE)],
        cwd=root, env={**reference.clean_environment(root), "I18NPATH": str(i18n)},
        umask=0o022, timeout=30,
    )
    category = locales / LOAD_NUMERIC_LOCALE / "LC_NUMERIC"
    category_hash = h.sha256_file(category)
    if generated.stdout or category_hash != "0a148f62473f989aabebfa3ad8e515c1eb6bf08614886347e9c3257fe297755f":
        raise h.HarnessError("private LC_NUMERIC bytes differ")
    environment = {"LOCPATH": str(locales), "LC_ALL": "", "LANG": "C", "LC_NUMERIC": LOAD_NUMERIC_LOCALE}
    observed = locale_data.run([sys.executable, "-B", "-c", NUMERIC_WITNESS], cwd=root,
                               env={**reference.clean_environment(root), **environment}, timeout=10)
    if observed.stdout != b"\xae" or observed.stderr:
        raise h.HarnessError("private LC_NUMERIC does not publish the expected decimal byte")
    return environment, {"source_sha256": source_hash, "charmap_sha256": charmap_hash,
                         "category_sha256": category_hash, "radix_hex": observed.stdout.hex(),
                         "localedef_stderr_hex": generated.stderr.hex()}


def prepare_debug_turkish_locale(profile, root):
    # Use the locale definition and generator from the verified package tree.
    prefix = Path(profile["environment"]["LOCPATH"]).parent / "prefix/usr"
    i18n = prefix / "share/i18n"
    definition = i18n / "locales/tr_TR"
    charmap = root / "UTF-8"
    charmap.write_bytes(gzip.decompress((i18n / "charmaps/UTF-8.gz").read_bytes()))
    source_hash = h.sha256_file(definition)
    charmap_hash = h.sha256_file(charmap)
    if (source_hash != "7bdc5a2d8b59fb88981decec907c7adb23252e89b5ccc72a79622a9b52d2f53a"
            or charmap_hash != "80ca20f5ba81376a4d30c719fc5f56717bc4d613a3442b15ecbfc527a0cdde0b"):
        raise h.HarnessError("debug locale definition or charmap differs")
    locales = root / "debug-turkish-locales"
    locales.mkdir()
    generated = locale_data.run(
        [str(prefix / "bin/localedef"), "--no-archive", "-i", str(definition),
         "-f", str(charmap), str(locales / DEBUG_TURKISH_LOCALE)],
        cwd=root, env={**reference.clean_environment(root), "I18NPATH": str(i18n)},
        umask=0o022, timeout=30,
    )
    category_hash = h.sha256_file(locales / DEBUG_TURKISH_LOCALE / "LC_CTYPE")
    if (generated.stdout or generated.stderr
            or category_hash != "152971ab68c678b80bf151bb08f31a8f9bda6d3382cda0624122c7d2aafa0191"):
        raise h.HarnessError("private debug LC_CTYPE bytes differ")
    environment = {"LOCPATH": str(locales)}
    witnesses = {}
    for ctype, expected in ((DEBUG_TURKISH_LOCALE, b"Iinn"), ("C", b"iinn")):
        observed = locale_data.run(
            [sys.executable, "-B", "-c", DEBUG_CTYPE_WITNESS], cwd=root,
            env={**reference.clean_environment(root), **environment, "LC_ALL": "", "LC_CTYPE": ctype,
                 "LC_MESSAGES": "C", "PYTHONCOERCECLOCALE": "0", "PYTHONUTF8": "0"},
            timeout=10,
        )
        if observed.stdout != ctype.encode() + b"\nC\n" + expected or observed.stderr:
            raise h.HarnessError("private debug LC_CTYPE does not publish the expected libc lowercase bytes")
        witnesses[ctype] = observed.stdout.rsplit(b"\n", 1)[1].hex()
    return environment, {"source_sha256": source_hash, "charmap_sha256": charmap_hash,
                         "category_sha256": category_hash, "lowercase_IiNn_hex": witnesses}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--oracle", type=Path, default=ROOT / ".tools/oracle/bin/make")
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--locale-root", type=Path, default=ROOT / ".tools/locale-data")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--case", action="append", default=[])
    parser.add_argument("--stop-on-unexpected-gnu", action="store_true",
                        help="stop before another execution if either GNU run returns an unexpected status")
    args = parser.parse_args(argv)
    data, rows = cases(args.case)
    oracle, oracle_profile, catalog, profile = prepare_reference(
        args.oracle, data["reference_catalog_sha256"], args.locale_root,
    )
    native.SOURCES = DATA
    report = {"classification": data["classification"], "models_sha256": h.sha256_file(DATA / "models.json"),
              "structure_sha256": h.sha256_file(DATA / "structure.json"),
              "producer_sha256": h.sha256_file(DATA / "producers.json"),
              "loader_sha256": h.sha256_file(DATA / "loader.json"),
              "include_sha256": h.sha256_file(DATA / "include.json"),
              "remake_sha256": h.sha256_file(DATA / "remake.json"),
              "repeat_sha256": h.sha256_file(DATA / "repeat.json"),
              "optional_replay_sha256": h.sha256_file(DATA / "optional-replay.json"),
              "low_resolution_sha256": h.sha256_file(DATA / "low-resolution.json"),
              "archive_sha256": h.sha256_file(DATA / "archive.json"),
              "touch_open_sha256": h.sha256_file(DATA / "touch-open.json"),
              "cleanup_sha256": h.sha256_file(DATA / "cleanup.json"),
              "wait_notice_sha256": h.sha256_file(DATA / "wait-notice.json"),
              "intermediate_policy_sha256": h.sha256_file(DATA / "intermediate-policy.json"),
              "file_io_sha256": h.sha256_file(DATA / "file-io.json"),
              "output_lock_sha256": h.sha256_file(DATA / "output-lock.json"),
              "debug_options_sha256": h.sha256_file(DATA / "debug-options.json"),
              "tool_sha256": h.sha256_file(Path(__file__)), "locale_profile": profile,
              "oracle": h.executable_identity(oracle, oracle=True), "oracle_profile_id": oracle_profile["profile_id"], "candidate": h.executable_identity(args.candidate) if args.candidate else None,
              "reference_catalog": {"path": str(catalog), "sha256": h.sha256_file(catalog)},
              "owned_catalog_manifest_sha256": h.sha256_file(ROOT / "catalogs/provenance.json"),
              "shuffle_option_sha256": h.sha256_file(DATA / "shuffle-option.json"),
              "intcmp_sha256": h.sha256_file(DATA / "intcmp.json"),
              "functional_cpu_affinity": sorted(os.sched_getaffinity(0)), "cases": [], "passed": False}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    def publish():
        args.report.write_text(json.dumps(report, indent=2) + "\n")
    with tempfile.TemporaryDirectory(prefix="rmake-nls-") as temporary:
        root = Path(temporary)
        latin1 = prepare_latin1_ctype(profile, root) if any(row.get("latin1_ctype") for row in rows) else None
        if latin1 is not None:
            report["latin1_ctype_tree_sha256"] = locale_data.tree_digest(Path(latin1["LOCPATH"]))
        load_numeric = None
        if any(row.get("load_numeric_locale") for row in rows):
            load_numeric, report["load_numeric_locale"] = prepare_load_numeric_locale(profile, root)
        debug_turkish = None
        if any(row.get("debug_turkish_locale") for row in rows):
            debug_turkish, report["debug_turkish_locale"] = prepare_debug_turkish_locale(profile, root)
        reset = root / "runtime"
        reset.mkdir()
        for row in rows:
            environment = latin1 if row.get("latin1_ctype") else profile["environment"]
            if row.get("load_numeric_locale"):
                environment = load_numeric
            elif row.get("debug_turkish_locale"):
                environment = debug_turkish
            model = prepare(row, environment)
            record = {"id": model.id, "model": row, "observations": [], "passed": False}
            report["cases"].append(record)
            try:
                case, compilation = native.prepare(model, root / row["id"], "/usr/bin/cc")
            except h.HarnessError as error:
                record["preparation_error"] = str(error)
                publish()
                raise
            h.reset_workspace(case, reset, oracle)
            if (kind := row.get("loader_fact")) is not None:
                case, detail = loader_witness(case, reset, kind)
                record["raw_loader_detail_hex"] = detail.hex()
            if (fact := row.get("errno_fact")) is not None:
                case, detail = os_detail_witness(case, reset, fact, "errno")
                record["raw_errno_detail_hex"] = detail.hex()
            if (fact := row.get("signal_fact")) is not None:
                case, detail = os_detail_witness(case, reset, fact, "signal")
                record["raw_signal_detail_hex"] = detail.hex()
            expected_files = h.snapshot({name: reset / name for name in ("work", "home", "tmp")})
            expected_files["work/seen"].update(content=base64.b64encode(model.seen).decode(), size=len(model.seen),
                                               sha256=hashlib.sha256(model.seen).hexdigest())
            for name, contents in row.get("updates", {}).items():
                path = "work/" + str(native.safe_relative(name))
                value = bytes.fromhex(contents)
                expected_files[path] = dict(
                    expected_files.get(path, {"type": "file", "mode": 0o644}),
                    content=base64.b64encode(value).decode(), size=len(value),
                    sha256=hashlib.sha256(value).hexdigest(),
                )
            for name in row.get("created_directories", []):
                path = "work/" + str(native.safe_relative(name))
                if path in expected_files:
                    raise h.HarnessError("expected a newly created directory")
                expected_files[path] = {"type": "directory", "mode": 0o755}
            for name in row.get("directory_replacements", []):
                path = "work/" + str(native.safe_relative(name))
                if expected_files.get(path, {}).get("type") != "file":
                    raise h.HarnessError("expected a regular file replaced by a directory")
                expected_files[path] = {"type": "directory", "mode": 0o755}
            record.update(compilation=compilation, expected_filesystem=expected_files, environment=case.environment)
            expected_mtimes = row.get("expected_mtimes_ns", {})
            timestamp_paths = {name: reset / "work" / native.safe_relative(name) for name in expected_mtimes}
            observed = []
            observer = release_on_wait_notice(reset) if row.get("held_wait") else None
            help_control = None
            if row.get("owned_stdin_help_control"):
                control_args = tuple(arg for arg in case.args if not arg.startswith("--temp-stdin="))
                if (case.output != "separate" or control_args[-1:] != ("--help",)
                        or len(case.args) != len(control_args) + 1):
                    raise h.HarnessError("stdin cleanup help control requires exactly one adopted source")
                help_control = replace(case, args=control_args)
            for index, executable in enumerate([oracle, oracle, *([args.candidate] if args.candidate else [])]):
                expected_case = case
                control_record = {}
                if help_control is not None:
                    # Each engine retains its complete branded help text.
                    help_output = h.execute(help_control, reset, executable)
                    if (not help_output.stdout or help_output.stderr or help_output.returncode != 0
                            or help_output.limit or help_output.leftover_processes
                            or help_output.filesystem != expected_files):
                        raise h.HarnessError("isolated help output did not satisfy its control")
                    control_record["control_help_stdout_hex"] = help_output.stdout.hex()
                    expected_case = replace(case, expected={**case.expected, "stdout_hex": help_output.stdout.hex()})
                touch_record = {}
                intermediate = row.get("interrupt_intermediate")
                if intermediate is not None:
                    retains_directory = intermediate in row.get("created_directories", [])
                    value = interrupt_intermediate(case, reset, executable, intermediate, retains_directory)
                elif (access := row.get("touch_access")) is not None:
                    value, touch_record = observe_touch_access(case, reset, executable, access)
                else:
                    value = h.execute(case, reset, executable, observe_streams=observer, argv0=row.get("argv0"))
                differences = h.differences(observed[0], value) if observed else []
                if help_control is not None and index == 2:
                    differences = [field for field in differences if field != "stdout"]
                observed.append(value)
                timestamps = {name: path.stat().st_mtime_ns if path.exists() else None
                              for name, path in timestamp_paths.items()}
                record["observations"].append(dict(h.observation_json(value), stdout_hex=value.stdout.hex(), stderr_hex=value.stderr.hex(),
                                                   observed_mtimes_ns=timestamps, timestamps_match=timestamps == expected_mtimes,
                                                   errors=h.expectation_errors(expected_case, value), filesystem_matches=value.filesystem == expected_files,
                                                   differences=differences, **control_record, **touch_record))
                controlled_signal = intermediate is not None and value.returncode == -signal.SIGTERM
                expected_status = expected_case.expected["exit_code"]
                unexpected_gnu_status = args.stop_on_unexpected_gnu and index < 2 and value.returncode != expected_status
                if (value.limit or value.leftover_processes
                        or (value.returncode < 0 and not controlled_signal) or unexpected_gnu_status):
                    record["zero_credit"] = True
                    publish()
                    if unexpected_gnu_status:
                        raise h.HarnessError(
                            f"{model.id}: GNU run {index + 1} returned {value.returncode}, "
                            f"expected {expected_status}; stop without replay")
                    raise h.HarnessError("new NLS bound/signal retained; stop without replay")
            record["passed"] = all(not item["errors"] and item["filesystem_matches"] and item["timestamps_match"]
                                   and item.get("touch_access_matches", True) and not item["differences"]
                                   for item in record["observations"])
            print(("PASS " if record["passed"] else "FAIL ") + row["id"], flush=True)
            publish()
    report["passed"] = all(record["passed"] for record in report["cases"])
    report["totals"] = {"cases": len(report["cases"]), "pass": sum(record["passed"] for record in report["cases"])}
    publish()
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, h.HarnessError, locale_data.ProfileError, reference.OracleError) as error:
        raise SystemExit(str(error)) from error
