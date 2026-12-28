// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright 2026 Jeff DaSilva

use std::ffi::{OsStr, OsString};
use std::fs::{self, File, FileTimes};
use std::os::unix::ffi::OsStringExt;
use std::os::unix::fs::{MetadataExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::process::{Command, Output};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, SystemTime};

static NEXT: AtomicU64 = AtomicU64::new(0);

struct Project(PathBuf);

impl Project {
    fn new(makefile: &[u8]) -> Self {
        let path = std::env::temp_dir().join(format!(
            "rmake-test-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        fs::write(path.join("Makefile"), makefile).unwrap();
        Self(path)
    }

    fn run(&self, args: &[&OsStr]) -> Output {
        self.command().args(args).output().unwrap()
    }

    fn command(&self) -> Command {
        let mut command = self.command_with_builtins();
        command.arg("-rR");
        command
    }

    fn command_with_builtins(&self) -> Command {
        let mut command = Command::new(env!("CARGO_BIN_EXE_rmake"));
        command
            .current_dir(&self.0)
            .env_clear()
            .env("PATH", "/usr/bin:/bin")
            .env("LC_ALL", "C")
            .env("HOME", &self.0)
            .arg("--no-print-directory");
        command
    }

    fn file(&self, name: &str, bytes: &[u8], seconds: u64, nanos: u32) {
        let path = self.0.join(name);
        fs::write(&path, bytes).unwrap();
        File::open(&path)
            .unwrap()
            .set_times(
                FileTimes::new()
                    .set_modified(SystemTime::UNIX_EPOCH + Duration::new(seconds, nanos)),
            )
            .unwrap();
    }
}

impl Drop for Project {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}

fn executable_fixture(path: &Path, contents: &str, mode: u32) {
    // A concurrent fork can inherit a writer until exec, even with
    // close-on-exec set. Keep the writable descriptor out of the test
    // process so another test's child cannot cause ETXTBSY here.
    let status = Command::new("/bin/sh")
        .args(["-c", r#"printf %s "$1" > "$2""#, "write-fixture", contents])
        .arg(path)
        .status()
        .unwrap();
    assert!(status.success(), "{status}");
    fs::set_permissions(path, fs::Permissions::from_mode(mode)).unwrap();
}

#[test]
fn database_distinguishes_absent_archives_from_their_missing_members() {
    for (present, expected) in [
        (false, "#  Modification time never checked."),
        (true, "#  File does not exist."),
    ] {
        for parallel in [false, true] {
            for late in [false, true] {
                let enable_database = if late { "$(eval MAKEFLAGS += -p)" } else { "" };
                let makefile = format!(
                    "all: lib.a(item.o) ; @:\nlib.a(item.o): ; @{enable_database}printf '%s\\n' '$@($%)' > seen\n"
                );
                let project = Project::new(makefile.as_bytes());
                let archive = project.0.join("lib.a");
                if present {
                    fs::write(&archive, b"!<arch>\n").unwrap();
                }
                let mut command = project.command();
                if parallel {
                    command.args(["-j2", "--jobserver-style=pipe"]);
                }
                if !late {
                    command.arg("-p");
                }
                let output = command.output().unwrap();
                assert!(output.status.success(), "{:?}", output.stderr);
                assert!(output.stderr.is_empty(), "{:?}", output.stderr);
                let stdout = String::from_utf8(output.stdout).unwrap();
                let (_, record) = stdout.split_once("\nlib.a(item.o):\n").unwrap();
                let (record, _) = record.split_once("\n\n").unwrap();
                assert!(record.lines().any(|line| line == expected), "{record}");
                assert!(record.contains("#  Successfully updated."), "{record}");
                assert_eq!(
                    fs::read(project.0.join("seen")).unwrap(),
                    b"lib.a(item.o)\n"
                );
                if present {
                    assert_eq!(fs::read(archive).unwrap(), b"!<arch>\n");
                } else {
                    assert!(!archive.exists());
                }
            }
        }
    }
}

#[test]
fn database_keeps_static_pattern_names_after_reader_failure() {
    let missing = "missing target pattern";
    let literal = "target pattern contains no '%'";
    let multiple = "multiple target patterns";
    let cases = [
        ("", missing, (0, 0, 0)),
        ("all", literal, (0, 0, 1)),
        ("././nopercent", literal, (1, 10, 1)),
        (r"escaped\%", literal, (2, 19, 2)),
        ("./first first", multiple, (1, 6, 2)),
        (r"escaped\% a%", multiple, (2, 13, 2)),
        ("lib(%.o aux.o)", multiple, (2, 20, 2)),
        ("lib( ././%.o .//other)", multiple, (2, 20, 2)),
        ("lib( name.o )", literal, (1, 12, 1)),
        ("lib( ./// )", literal, (1, 8, 1)),
        ("lib(a .///)", literal, (1, 7, 1)),
    ];
    for nested in [false, true] {
        let mut baseline = None;
        for (pattern, message, expected_change) in cases {
            let declaration = format!("all: {pattern}: $(file >>seen,prerequisites)\n");
            let reader = if nested {
                "$(eval $(eval $(file <patterns.mk)))\n"
            } else {
                &declaration
            };
            let source = format!("$(file >>seen,read)\n{reader}$(file >>seen,after)\n");
            let project = Project::new(source.as_bytes());
            if nested {
                project.file("patterns.mk", declaration.as_bytes(), 1_600_000_000, 0);
            }
            let result = project.command().args(["-j1", "-p"]).output().unwrap();
            assert_eq!(result.status.code(), Some(2));
            assert_eq!(
                result.stderr,
                format!("Makefile:2: *** {message}.  Stop.\n").as_bytes()
            );
            assert_eq!(
                fs::read(project.0.join("seen")).unwrap(),
                b"read\nprerequisites\n"
            );

            let stdout = String::from_utf8(result.stdout).unwrap();
            let [strings, storage, lookups] =
                [" strings = ", " storage = ", " lookups = "].map(|field| {
                    stdout
                        .split_once(field)
                        .unwrap()
                        .1
                        .split_ascii_whitespace()
                        .next()
                        .unwrap()
                        .parse::<usize>()
                        .unwrap()
                });
            // The configured include prefix contributes a platform-specific
            // number of bytes. GNU's deltas from the empty pattern are fixed.
            let (base_strings, base_storage, base_lookups) =
                *baseline.get_or_insert((strings, storage, lookups));
            assert_eq!(
                (
                    strings - base_strings,
                    storage - base_storage,
                    lookups - base_lookups
                ),
                expected_change,
                "{nested}: {pattern}"
            );
        }
    }
}

#[test]
fn static_pattern_accepts_an_archive_group_with_one_member() {
    for pattern in ["lib.a(%.o)", "lib.a( %.o )", "./lib.a( .//%.o )"] {
        let source = format!("lib.a(alpha.o): {pattern}: ; @$(file >>seen,$@($%):$*):\n");
        let project = Project::new(source.as_bytes());
        let result = project.command().output().unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        assert_eq!(
            fs::read(project.0.join("seen")).unwrap(),
            b"lib.a(alpha.o):alpha\n"
        );
        assert!(!project.0.join("lib.a").exists());
    }
}

#[test]
fn archive_rule_members_use_their_own_filename_tokens() {
    let rules = b".DEFAULT_GOAL := all\n\
                  .SECONDEXPANSION:\n\
                  MEMBERS = ./lib.a( ./first.o .WAIT ./.WAIT .//second.o)\n\
                  all: $$(MEMBERS) | lib.a( .//end.o ) ; @$(file >>seen,all:$^:$|):\n\
                  ./lib.a( ./first.o ./.WAIT .//second.o .//end.o ): LOCAL = parsed\n\
                  ./lib.a( ./first.o ./.WAIT .//second.o .//end.o ): ; @$(file >>seen,$@($%):$(LOCAL)):\n";
    for eval in [false, true] {
        let project = if eval {
            let project = Project::new(b"$(eval $(file <rules.mk))\n");
            project.file("rules.mk", rules, 1_600_000_000, 0);
            project
        } else {
            Project::new(rules)
        };
        let output = project.command().arg("-j1").output().unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stdout.is_empty(), "{:?}", output.stdout);
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        assert_eq!(
            fs::read(project.0.join("seen")).unwrap(),
            b"lib.a(first.o):parsed\nlib.a(.WAIT):parsed\nlib.a(second.o):parsed\n\
              lib.a(end.o):parsed\nall:first.o .WAIT second.o:end.o\n"
        );
        assert!(!project.0.join("lib.a").exists());
    }
}

#[test]
fn archive_rule_members_keep_dot_spelling_attached_to_the_archive() {
    let project = Project::new(
        b"all: lib.a(./first.o .//second.o) ; @$(file >>seen,all:$^:$|):\n\
          lib.a(./first.o) lib.a(second.o): ; @$(file >>seen,$@($%)):\n",
    );
    let output = project.command().arg("-j1").output().unwrap();
    assert!(output.status.success(), "{:?}", output.stderr);
    assert!(output.stdout.is_empty(), "{:?}", output.stdout);
    assert!(output.stderr.is_empty(), "{:?}", output.stderr);
    assert_eq!(
        fs::read(project.0.join("seen")).unwrap(),
        b"lib.a(./first.o)\nlib.a(second.o)\nall:./first.o second.o:\n"
    );
}

const FIXED_TWO_MEMBER_ARCHIVE: &str = concat!(
    "!<arch>\n",
    "first.o/        1600000000  0     0     100644  14        `\n",
    "first payload\n",
    "second.o/       1600000000  0     0     100644  15        `\n",
    "second payload\n\n",
);

#[test]
fn archive_glob_wait_leaves_matching_members_runnable() {
    let project = Project::new(
        b".PHONY: all tail lib.a(first.o) lib.a(second.o)\n\
          all: lib.a( f*.o .WAIT s*.o ) tail\n\
          lib.a(first.o):\n\
          \t@i=0; while [ ! -e second.started ] && [ \"$$i\" -lt 150 ]; do \
          i=$$((i+1)); sleep 0.01; done; test -e second.started && printf first > first.done\n\
          lib.a(second.o):\n\
          \t@printf second > second.started\n\
          tail:\n\
          \t@test -e first.done && test -e second.started && printf tail > tail.done\n",
    );
    project.file(
        "lib.a",
        FIXED_TWO_MEMBER_ARCHIVE.as_bytes(),
        1_600_000_000,
        0,
    );
    let output = project
        .command()
        .args(["-j2", "--jobserver-style=pipe", "-Otarget"])
        .output()
        .unwrap();
    assert!(output.status.success(), "{:?}", output.stderr);
    assert!(output.stdout.is_empty(), "{:?}", output.stdout);
    assert!(output.stderr.is_empty(), "{:?}", output.stderr);
    for (name, contents) in [
        ("first.done", b"first".as_slice()),
        ("second.started", b"second".as_slice()),
        ("tail.done", b"tail".as_slice()),
    ] {
        assert_eq!(fs::read(project.0.join(name)).unwrap(), contents);
    }
}

#[test]
fn archive_timestamp_reads_preserve_real_pruning_diagnostics() {
    for (prerequisites, prunes, effects) in [
        (
            "lib.a(first.o) lib.a(second.o)",
            0,
            b"lib.a(first.o)\nlib.a(second.o)\nparent:first.o second.o\n".as_slice(),
        ),
        (
            "lib.a(first.o) lib.a(first.o)",
            1,
            b"lib.a(first.o)\nparent:first.o\n".as_slice(),
        ),
    ] {
        let source = format!(
            "all: {prerequisites} ; @$(file >>seen,parent:$^):\n\
             lib.a(first.o) lib.a(second.o): ; @$(file >>seen,$@($%)):\n"
        );
        let project = Project::new(source.as_bytes());
        for database in [false, true] {
            let mut command = project.command();
            command.args(["-j1", "--debug=a"]);
            if database {
                command.arg("-p");
            }
            let output = command.output().unwrap();
            assert!(output.status.success(), "{:?}", output.stderr);
            assert!(output.stderr.is_empty(), "{:?}", output.stderr);
            let stdout = String::from_utf8(output.stdout).unwrap();
            let emitted: Vec<_> = stdout
                .lines()
                .map(str::trim_start)
                .filter(|line| line.starts_with("Pruning file 'lib.a("))
                .collect();
            assert_eq!(
                emitted,
                vec!["Pruning file 'lib.a(first.o)'."; prunes],
                "{stdout}"
            );
            assert_eq!(fs::read(project.0.join("seen")).unwrap(), effects);
            assert!(!project.0.join("lib.a").exists());
            fs::remove_file(project.0.join("seen")).unwrap();
        }
    }
}

#[test]
fn archive_timestamp_reads_preserve_pruning_during_makefile_rebuild() {
    for (prerequisites, prune_count) in [
        ("lib.a(first.o)", 0),
        ("lib.a(first.o) .WAIT lib.a(first.o)", 1),
    ] {
        let source = format!(
            "include rebuilt.mk\n\
             ifeq ($(MAKE_RESTARTS),)\n\
             rebuilt.mk: {prerequisites} ; @$(file >rebuilt.mk,recorded = 1)$(file >>seen,include):\n\
             lib.a(first.o): ; @$(file >>seen,$@($%)):\n\
             endif\n\
             all: ; @$(file >>seen,root):\n"
        );
        let project = Project::new(source.as_bytes());
        let output = project
            .command()
            .args(["-j1", "--debug=a"])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert_eq!(
            stdout
                .lines()
                .filter(|line| line.trim_start() == "Pruning file 'lib.a(first.o)'.")
                .count(),
            prune_count,
            "{stdout}"
        );
        assert_eq!(
            fs::read(project.0.join("rebuilt.mk")).unwrap(),
            b"recorded = 1\n"
        );
        assert_eq!(
            fs::read(project.0.join("seen")).unwrap(),
            b"lib.a(first.o)\ninclude\nroot\n"
        );
        assert!(!project.0.join("lib.a").exists());
    }
}

#[test]
fn database_compares_grouped_archive_inputs_for_the_recipe_owner() {
    for (goal, lookups, owner_inputs) in [("all", 43, "first.o"), ("peer", 47, "first.o second.o")]
    {
        let project = Project::new(
            b"all peer &: lib.a(first.o) ; @$(file >>seen,owner:$@:$^):\n\
              peer: lib.a(second.o)\n\
              lib.a(first.o) lib.a(second.o): ; @$(file >>seen,$@($%)):\n",
        );
        project.file("seen", b"anchor\n", 1_600_000_000, 0);
        let output = project
            .command()
            .args(["-j1", "-p", goal])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        let stdout = String::from_utf8(output.stdout).unwrap();
        let (_, stats) = stdout.split_once("# files hash-table stats:\n").unwrap();
        assert_eq!(
            stats.lines().next().unwrap(),
            format!("# Load=8/1024=1%, Rehash=0, Collisions=0/{lookups}=0%"),
            "{goal}"
        );
        assert_eq!(
            fs::read(project.0.join("seen")).unwrap(),
            format!("anchor\nlib.a(first.o)\nlib.a(second.o)\nowner:{goal}:{owner_inputs}\n")
                .as_bytes()
        );
        assert!(!project.0.join("lib.a").exists());
    }
}

#[test]
fn database_observes_a_cached_archive_query_on_each_prerequisite_edge() {
    for (goals, present, lookups) in [
        (["all"].as_slice(), false, 32),
        (["all"].as_slice(), true, 27),
        (["all", "peer"].as_slice(), false, 39),
        (["all", "peer"].as_slice(), true, 28),
    ] {
        let project = Project::new(
            b"all peer &: lib.a(first.o) lib.a(second.o) ; @$(file >>seen,owner:$@:$^):\n\
              lib.a(first.o) lib.a(second.o): ; @$(file >>seen,$@($%)):\n",
        );
        project.file("seen", b"anchor\n", 1_600_000_000, 0);
        if present {
            project.file("lib.a", b"!<arch>\n", 1_600_000_000, 0);
        }
        let output = project
            .command()
            .args(["-j1", "-p", "-q"])
            .args(goals)
            .output()
            .unwrap();
        assert_eq!(output.status.code(), Some(1), "{:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        let stdout = String::from_utf8(output.stdout).unwrap();
        let (_, stats) = stdout.split_once("# files hash-table stats:\n").unwrap();
        assert_eq!(
            stats.lines().next().unwrap(),
            format!("# Load=8/1024=1%, Rehash=0, Collisions=0/{lookups}=0%"),
            "goals={goals:?}, archive present={present}"
        );
        assert_eq!(
            fs::read(project.0.join("seen")).unwrap(),
            b"anchor\nlib.a(first.o)\n"
        );
        assert_eq!(project.0.join("lib.a").exists(), present);
    }
}

#[test]
fn database_compares_grouped_archive_inputs_in_parallel_and_keep_going_query() {
    for (args, present, status, lookups) in [
        (["-j", "-p"].as_slice(), false, 0, 49),
        (["-j", "-p"].as_slice(), true, 0, 35),
        (["-j1", "-p", "-k", "-q"].as_slice(), false, 1, 46),
        (["-j1", "-p", "-k", "-q"].as_slice(), true, 1, 30),
    ] {
        let project = Project::new(
            b"all peer &: lib.a(first.o) lib.a(second.o) ; @$(file >>seen,owner:$@:$^):\n\
              lib.a(first.o) lib.a(second.o): ; @$(file >>seen,$@($%)):\n",
        );
        project.file("seen", b"anchor\n", 1_600_000_000, 0);
        if present {
            project.file("lib.a", b"!<arch>\n", 1_600_000_000, 0);
        }
        let output = project.command().args(args).arg("all").output().unwrap();
        assert_eq!(output.status.code(), Some(status), "{:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        let stdout = String::from_utf8(output.stdout).unwrap();
        let (_, stats) = stdout.split_once("# files hash-table stats:\n").unwrap();
        assert_eq!(
            stats.lines().next().unwrap(),
            format!("# Load=8/1024=1%, Rehash=0, Collisions=0/{lookups}=0%"),
            "{args:?}, archive present={present}"
        );
        let expected = if status == 0 {
            b"anchor\nlib.a(first.o)\nlib.a(second.o)\nowner:all:first.o second.o\n".as_slice()
        } else {
            b"anchor\nlib.a(first.o)\nlib.a(second.o)\n".as_slice()
        };
        assert_eq!(fs::read(project.0.join("seen")).unwrap(), expected);
        assert_eq!(project.0.join("lib.a").exists(), present);
    }
}

#[test]
fn database_observes_each_archive_prerequisite_without_revisiting_an_idle_wait() {
    let two_members =
        b"prior\nlib.a(first.o)\nlib.a(second.o)\ntail()\nparent:first.o second.o tail\n";
    let repeated_member = b"prior\nlib.a(first.o)\ntail()\nparent:first.o tail\n";
    for (prerequisites, lookups, expected) in [
        (
            "lib.a(first.o) lib.a(second.o) .WAIT tail",
            40,
            two_members.as_slice(),
        ),
        (
            "lib.a(first.o) tail lib.a(first.o)",
            37,
            repeated_member.as_slice(),
        ),
        (
            "lib.a(first.o) .WAIT tail lib.a(first.o)",
            37,
            repeated_member.as_slice(),
        ),
    ] {
        let source = format!(
            "all: {prerequisites} ; @$(file >>seen,parent:$^):\n\
             lib.a(first.o) lib.a(second.o) tail: ; @$(file >>seen,$@($%)):\n"
        );
        let project = Project::new(source.as_bytes());
        project.file("seen", b"prior\n", 1_600_000_000, 0);
        let output = project.command().args(["-j1", "-p"]).output().unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        let stdout = String::from_utf8(output.stdout).unwrap();
        let (_, stats) = stdout.split_once("# files hash-table stats:\n").unwrap();
        assert_eq!(
            stats.lines().next().unwrap(),
            format!("# Load=8/1024=1%, Rehash=0, Collisions=0/{lookups}=0%"),
            "{prerequisites}"
        );
        assert_eq!(fs::read(project.0.join("seen")).unwrap(), expected);
        assert!(!project.0.join("lib.a").exists());
    }
}

#[test]
fn database_places_archive_glob_wait_before_first_fallback() {
    let prereqs = "lib.a(first.o) .WAIT banks*.a(s*.o) plain";
    let first_only = FIXED_TWO_MEMBER_ARCHIVE.split_once("second.o/").unwrap().0;
    for secondary in [false, true] {
        let rule = if secondary {
            format!(
                ".DEFAULT_GOAL := all.out\n\
                 .SECONDEXPANSION:\n\
                 MEMBERS = {prereqs}\n\
                 %.out: $$(MEMBERS) ; @:\n"
            )
        } else {
            format!("all: {prereqs} ; @:\n")
        };
        let source = format!("{rule}banks1.a(s*.o): ; @$(file >>seen,fallback):\n");
        let project = Project::new(source.as_bytes());
        for (path, archive) in [
            ("lib.a", FIXED_TWO_MEMBER_ARCHIVE),
            ("banks0.a", FIXED_TWO_MEMBER_ARCHIVE),
            ("banks1.a", first_only),
        ] {
            project.file(path, archive.as_bytes(), 1_600_000_000, 0);
        }
        project.file("plain", b"present\n", 1_600_000_000, 0);
        let output = project.command().args(["-j1", "-p"]).output().unwrap();
        assert!(
            output.status.success(),
            "secondary={secondary}: {:?}",
            output.stderr
        );
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        let stdout = String::from_utf8(output.stdout).unwrap();
        let target = if secondary { "all.out" } else { "all" };
        assert!(
            stdout.contains(&format!(
                "\n{target}: lib.a(first.o) banks0.a(second.o) .WAIT banks1.a(s*.o) plain\n"
            )),
            "{stdout}"
        );
        assert_eq!(fs::read(project.0.join("seen")).unwrap(), b"fallback\n");
    }
}

#[test]
fn database_observes_archive_container_before_reading_each_member() {
    for declared in [false, true] {
        let source = format!(
            "all: lib.a(first.o) lib.a(second.o) ; @$(file >>seen,$^):\n{}",
            if declared { "lib.a:\n" } else { "" }
        );
        let project = Project::new(source.as_bytes());
        project.file(
            "lib.a",
            FIXED_TWO_MEMBER_ARCHIVE.as_bytes(),
            1_600_000_000,
            0,
        );
        let output = project.command().args(["-j1", "-p"]).output().unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        let output = String::from_utf8(output.stdout).unwrap();
        let (_, files) = output.split_once("# files hash-table stats:\n").unwrap();
        assert_eq!(
            files.lines().next().unwrap(),
            "# Load=7/1024=1%, Rehash=0, Collisions=0/26=0%",
            "container declared: {declared}"
        );
        assert_eq!(
            fs::read(project.0.join("seen")).unwrap(),
            b"first.o second.o\n"
        );
        assert_eq!(
            fs::read(project.0.join("lib.a")).unwrap(),
            FIXED_TWO_MEMBER_ARCHIVE.as_bytes()
        );
    }
}

#[test]
fn database_records_the_first_archive_lookup_during_implicit_search() {
    let project = Project::new(
        b".DEFAULT_GOAL := result.out\n\
          %.out: lib.a(first.o) lib.a(second.o) ; @$(file >>seen,$@:$^):\n",
    );
    project.file(
        "lib.a",
        FIXED_TWO_MEMBER_ARCHIVE.as_bytes(),
        1_600_000_000,
        0,
    );
    let output = project.command().args(["-j1", "-p"]).output().unwrap();
    assert!(output.status.success(), "{:?}", output.stderr);
    assert!(output.stderr.is_empty(), "{:?}", output.stderr);
    let stdout = String::from_utf8(output.stdout).unwrap();
    assert!(stdout.contains("\nresult.out: lib.a(first.o) lib.a(second.o)\n"));
    assert!(
        stdout.contains(
            "\n# files hash-table stats:\n# Load=7/1024=1%, Rehash=0, Collisions=0/30=0%\n"
        )
    );
    assert!(stdout.contains("\n# strcache performance: lookups = 22 / hit rate = 36%\n"));
    assert_eq!(
        fs::read(project.0.join("seen")).unwrap(),
        b"result.out:first.o second.o\n"
    );
    assert_eq!(
        fs::read(project.0.join("lib.a")).unwrap(),
        FIXED_TWO_MEMBER_ARCHIVE.as_bytes()
    );
}

#[test]
fn implicit_archive_prerequisites_refresh_directory_without_reading_entries() {
    for mode in ["-p", "-pn"] {
        let project = Project::new(
            b"$(file >>seen,start)\n\
              .DEFAULT_GOAL := all.out\n\
              %.out: lib.a(%-first.o) ; @$(file >>seen,goal):\n\
              lib.a(all-first.o): ; @$(file >>seen,member):\n\
              $(file >>seen,end)\n",
        );
        project.file("seen", b"prior\n", 1_600_000_000, 0);
        let output = project.command().args(["-j1", mode]).output().unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        let stdout = String::from_utf8(output.stdout).unwrap();
        let directory = stdout
            .lines()
            .find(|line| line.starts_with("# . (device "))
            .unwrap();
        assert!(
            directory.ends_with(": No files, no impossibilities so far."),
            "{mode}: {directory}"
        );
        assert!(stdout.contains("\n# No files, no impossibilities in 1 directories.\n"));
        assert_eq!(
            fs::read(project.0.join("seen")).unwrap(),
            b"prior\nstart\nend\nmember\ngoal\n"
        );
        assert!(!project.0.join("lib.a").exists());
    }
}

#[test]
fn database_caches_full_names_from_archive_wildcard_matches() {
    let cases = [
        ("lib.a( miss*.o )", (0, 0, 0), "lib.a(miss*.o)"),
        ("lib.a( f*.o s*.o )", (0, 0, 2), "lib.a lib.a"),
        ("./lib.a( f*.o s*.o )", (2, 35, 2), "./lib.a ./lib.a"),
    ];
    let mut baseline = None;
    for (pattern, change, expanded) in cases {
        let source = format!(
            "$(file >>seen,$(wildcard {pattern}))\n\
             all: lib.a(first.o) lib.a(second.o) ; @$(file >>seen,$^):\n"
        );
        let project = Project::new(source.as_bytes());
        project.file(
            "lib.a",
            FIXED_TWO_MEMBER_ARCHIVE.as_bytes(),
            1_600_000_000,
            0,
        );
        let output = project.command().args(["-j1", "-p"]).output().unwrap();
        assert!(output.status.success(), "{pattern}: {:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{pattern}: {:?}", output.stderr);
        assert_eq!(
            fs::read(project.0.join("seen")).unwrap(),
            format!("{expanded}\nfirst.o second.o\n").as_bytes()
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        let [strings, storage, lookups] =
            [" strings = ", " storage = ", " lookups = "].map(|field| {
                stdout
                    .split_once(field)
                    .unwrap()
                    .1
                    .split_ascii_whitespace()
                    .next()
                    .unwrap()
                    .parse::<usize>()
                    .unwrap()
            });
        let (base_strings, base_storage, base_lookups) =
            *baseline.get_or_insert((strings, storage, lookups));
        assert_eq!(
            (
                strings - base_strings,
                storage - base_storage,
                lookups - base_lookups
            ),
            change,
            "{pattern}"
        );
    }
}

#[test]
fn archive_member_globs_expand_in_deferred_and_extra_prerequisites() {
    let prelude = "$(file >>seen,wild:$(wildcard lib.a( ./f*.o .//s*.o )))\n";
    let cases = [
        (
            ".DEFAULT_GOAL := all.out\n\
             .SECONDEXPANSION:\n\
             MEMBERS = lib.a( ./f*.o .WAIT .//s*.o )\n\
             %.out: $$(MEMBERS) ; @$(file >>seen,$^:$|):\n",
            b"wild:lib.a(./f*.o) lib.a(.//s*.o)\nfirst.o second.o:\n".as_slice(),
        ),
        (
            "all: .EXTRA_PREREQS = lib.a( ./f*.o .WAIT .//s*.o ) .WAIT plain\n\
             all: ; @$(file >>seen,$^:$|):\n",
            b"wild:lib.a(./f*.o) lib.a(.//s*.o)\n:\n".as_slice(),
        ),
    ];
    for (rule, expected) in cases {
        let source = format!("{prelude}{rule}");
        let project = Project::new(source.as_bytes());
        project.file(
            "lib.a",
            FIXED_TWO_MEMBER_ARCHIVE.as_bytes(),
            1_600_000_000,
            0,
        );
        project.file("plain", b"present\n", 1_600_000_000, 0);
        let output = project.command().arg("-j1").output().unwrap();
        assert!(output.status.success(), "{rule}: {:?}", output.stderr);
        assert!(output.stdout.is_empty(), "{rule}: {:?}", output.stdout);
        assert!(output.stderr.is_empty(), "{rule}: {:?}", output.stderr);
        assert_eq!(fs::read(project.0.join("seen")).unwrap(), expected);
        assert_eq!(
            fs::read(project.0.join("lib.a")).unwrap(),
            FIXED_TWO_MEMBER_ARCHIVE.as_bytes()
        );
    }
}

#[test]
fn database_clocks_follow_timezone_changed_by_a_loaded_module() {
    let project = Project::new(b"load ./clock_shift.so\ntarget:\nsource:\n");
    fs::write(
        project.0.join("clock_shift.c"),
        br#"#define _POSIX_C_SOURCE 200809L
#include <stdlib.h>
#include <time.h>
int plugin_is_GPL_compatible;
int clock_shift_gmk_setup(const void *location) {
    (void)location;
    tzset();
    return setenv("TZ", "RMT-3", 1) == 0;
}
"#,
    )
    .unwrap();
    let compile = Command::new("cc")
        .current_dir(&project.0)
        .args([
            "-std=c11",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-fPIC",
            "-shared",
            "clock_shift.c",
            "-o",
            "clock_shift.so",
        ])
        .output()
        .unwrap();
    assert!(
        compile.status.success(),
        "{}",
        String::from_utf8_lossy(&compile.stderr)
    );
    project.file("target", b"", 1_600_000_002, 123_450_000);
    let source = File::create(project.0.join("source")).unwrap();
    let early_mtime = SystemTime::UNIX_EPOCH - Duration::from_secs(1);
    source
        .set_times(FileTimes::new().set_modified(early_mtime))
        .unwrap();

    let before = rmake_linux::clock::current_seconds().unwrap();
    let output = project
        .command()
        .env("TZ", "UTC0")
        .args(["-qp", "target", "source"])
        .output()
        .unwrap();
    let after = rmake_linux::clock::current_seconds().unwrap();
    assert!(output.status.success(), "{:?}", output.status);
    let stderr = String::from_utf8(output.stderr).unwrap();
    assert_eq!(
        stderr.lines().next(),
        Some("rmake: source: Timestamp out of range; substituting 2514-05-30 04:53:03.999999999")
    );
    assert_eq!(source.metadata().unwrap().modified().unwrap(), early_mtime);

    let stdout = String::from_utf8(output.stdout).unwrap();
    assert!(stdout.contains("#  Last modified 2020-09-13 15:26:42.12345\n"));
    for prefix in [
        "# Make data base, printed on ",
        "# Finished Make data base on ",
    ] {
        let printed = stdout
            .lines()
            .find_map(|line| line.strip_prefix(prefix))
            .unwrap();
        let parsed = Command::new("/usr/bin/date")
            .env_clear()
            .env("LC_ALL", "C")
            .env("TZ", "RMT-3")
            .args(["--date", printed, "+%s"])
            .output()
            .unwrap();
        assert!(parsed.status.success(), "{printed}");
        let seconds = String::from_utf8(parsed.stdout)
            .unwrap()
            .trim()
            .parse()
            .unwrap();
        assert!((before..=after).contains(&seconds), "{printed}");
    }
}

#[test]
fn rebuild_then_noop_preserves_artifact_timestamp() {
    let project = Project::new(b"output: input\n\t@cat input > output\n");
    project.file("input", b"new", 2000, 0);
    project.file("output", b"old", 1000, 0);
    let first = project.run(&[]);
    assert!(first.status.success(), "{:?}", first.stderr);
    assert!(first.stdout.is_empty());
    assert_eq!(fs::read(project.0.join("output")).unwrap(), b"new");
    let before = fs::metadata(project.0.join("output"))
        .unwrap()
        .modified()
        .unwrap();
    let second = project.run(&[]);
    assert!(second.status.success());
    assert_eq!(second.stdout, b"rmake: 'output' is up to date.\n");
    assert_eq!(
        fs::metadata(project.0.join("output"))
            .unwrap()
            .modified()
            .unwrap(),
        before
    );
}

#[test]
fn equal_nanoseconds_are_current_and_one_nanosecond_newer_rebuilds() {
    let project = Project::new(b"output: input\n\t@printf rebuilt > output\n");
    project.file("input", b"", 1000, 100);
    project.file("output", b"equal", 1000, 100);
    assert!(project.run(&[]).status.success());
    assert_eq!(fs::read(project.0.join("output")).unwrap(), b"equal");
    project.file("input", b"", 1000, 101);
    assert!(project.run(&[]).status.success());
    assert_eq!(fs::read(project.0.join("output")).unwrap(), b"rebuilt");
}

#[test]
fn verbose_reconsiders_shared_implicit_inputs_only_during_the_owner_update() {
    let revisit = "  Considering target file 'x.src'.\n  File 'x.src' was considered already.\n";
    let seed = "  Considering target file 'seed'.\n  Finished prerequisites of target file 'seed'.\n  No need to remake target 'seed'.\n";
    for (rules, current, expected) in [
        ("%.a %.b &: %.src", true, String::new()),
        ("%.a %.b &: %.src", false, revisit.to_owned()),
        ("%.a: %.src ; @:\n%.b: %.src seed", true, seed.to_owned()),
        (
            "%.a: %.src ; @:\n%.b: %.src seed",
            false,
            format!("{seed}{revisit}"),
        ),
        (
            "%.a: %.src ; @:\n%.b: %.src | %.src",
            false,
            revisit.repeat(2),
        ),
        (
            "%.a: %.src ; @:\n%.b: x.src",
            false,
            "  Pruning file 'x.src'.\n".to_owned(),
        ),
    ] {
        let makefile = format!("all: x.a x.b ; @:\n{rules} ; @printf a > x.a; printf b > x.b\n");
        let project = Project::new(makefile.as_bytes());
        project.file("x.src", b"source", 30, 0);
        project.file("seed", b"seed", 10, 0);
        project.file("x.a", b"current", 40, 0);
        project.file("x.b", b"original", if current { 40 } else { 20 }, 0);
        let output = project
            .command()
            .args(["--debug=v", "all"])
            .output()
            .unwrap();
        assert!(output.status.success(), "{output:?}");
        assert!(output.stderr.is_empty(), "{output:?}");
        let stdout = String::from_utf8(output.stdout).unwrap();
        let (_, after) = stdout
            .split_once(" Considering target file 'x.b'.\n")
            .unwrap();
        let (visits, _) = after
            .split_once(" Finished prerequisites of target file 'x.b'.\n")
            .unwrap();
        assert_eq!(visits, expected, "{makefile}\n{stdout}");
        assert_eq!(fs::read(project.0.join("x.src")).unwrap(), b"source");
        assert_eq!(
            fs::read(project.0.join("x.b")).unwrap(),
            if current { &b"original"[..] } else { b"b" }
        );
    }
}

#[test]
fn serial_consumer_keeps_the_age_seen_before_an_implicit_peer_rebuilt_its_input() {
    for (parent, rewritten, dependencies, expected) in [
        (5, 6, "x.a | x.b", "original"),
        (5, 6, "x.a | x.b x.a", "original"),
        (5, 6, "x.a x.b", "built x.a x.b"),
        (2, 2, "x.a | x.b", "built "),
        (2, 6, "x.a | x.b", "built x.a"),
    ] {
        let makefile = format!(
            "all: {dependencies} ; @printf 'built %s' '$?' > all\n\
             %.a %.b &: %.src ; @printf refreshed > x.a; printf peer > x.b; touch -d @{rewritten} x.a x.b\n"
        );
        let project = Project::new(makefile.as_bytes());
        project.file("all", b"original", parent, 0);
        project.file("x.a", b"first", 4, 0);
        project.file("x.src", b"source", 3, 0);
        let output = project.command().arg("all").output().unwrap();
        assert!(output.status.success(), "{output:?}");
        assert!(output.stderr.is_empty(), "{output:?}");
        assert_eq!(fs::read(project.0.join("x.a")).unwrap(), b"refreshed");
        assert_eq!(fs::read(project.0.join("x.b")).unwrap(), b"peer");
        assert_eq!(
            fs::read_to_string(project.0.join("all")).unwrap(),
            expected,
            "{makefile}"
        );
    }
}

#[test]
fn a_serial_prerequisite_changed_during_its_own_visit_belongs_in_question_mark() {
    for (rule, existing, expected) in [
        ("x.a: x.src", None, "x.a stamp"),
        ("%.a: %.src", Some(2), "x.a stamp"),
        ("x.a x.b &: x.src", Some(2), "x.a stamp"),
        ("%.a %.b &: %.src", None, "x.a stamp"),
        ("%.a %.b &: %.src", Some(3), "stamp"),
    ] {
        let makefile = format!(
            "first later: x.a stamp ; @printf '%s' '$?' > $@\n\
             {rule} ; @printf updated > x.a; printf peer > x.b; touch -d @3 x.a x.b\n"
        );
        let project = Project::new(makefile.as_bytes());
        project.file("first", b"", 5, 0);
        project.file("later", b"", 5, 0);
        project.file("stamp", b"", 7, 0);
        project.file("x.src", b"", 4, 0);
        if let Some(before) = existing {
            project.file("x.a", b"initial", before, 0);
        }
        let output = project.command().args(["first", "later"]).output().unwrap();
        assert!(output.status.success(), "{output:?}");
        assert!(output.stderr.is_empty(), "{output:?}");
        assert_eq!(fs::read(project.0.join("x.a")).unwrap(), b"updated");
        assert_eq!(
            fs::read_to_string(project.0.join("first")).unwrap(),
            expected,
            "{makefile}"
        );
        assert_eq!(fs::read(project.0.join("later")).unwrap(), b"stamp");
    }
}

#[test]
fn recursive_prerequisite_changes_count_on_the_first_serial_visit_in_simulation_modes() {
    for mode in ["-n", "-t"] {
        for (before, expected) in [
            (None, "step stamp"),
            (Some(2), "step stamp"),
            (Some(3), "stamp"),
        ] {
            let project = Project::new(
                b"first later: step stamp ; +@printf '%s' '$?' > $@\n\
                  step: seed ; @$(MAKE) -f Child.mk update\n",
            );
            project.file(
                "Child.mk",
                b"update: ; +@printf changed > step; touch -d @3 step\n",
                1,
                0,
            );
            if let Some(time) = before {
                project.file("step", b"original", time, 0);
            }
            project.file("seed", b"", 4, 0);
            project.file("first", b"", 5, 0);
            project.file("later", b"", 5, 0);
            project.file("stamp", b"", 6, 0);
            let output = project
                .command()
                .args([mode, "first", "later"])
                .output()
                .unwrap();
            assert!(
                output.status.success() && output.stderr.is_empty(),
                "{output:?}"
            );
            assert_eq!(fs::read(project.0.join("step")).unwrap(), b"changed");
            assert_eq!(
                fs::read_to_string(project.0.join("first")).unwrap(),
                expected,
                "{mode} {before:?}"
            );
            assert_eq!(fs::read(project.0.join("later")).unwrap(), b"stamp");
        }
    }
}

#[test]
fn serial_pattern_rules_keep_the_change_seen_by_the_recipe_owner() {
    for (parent, input, changed) in [
        ("x.out: x.o stamp", "x.o: %.o: %.src", true),
        ("x.out: %.out: %.o stamp", "%.o: %.src", true),
        ("%.out: %.o stamp", "x.o: x.src", true),
        ("%.out %.bin &: %.o stamp", "x.o: %.o: %.src", true),
        ("x.out x.bin &: x.o stamp", "x.o: %.o: %.src", false),
    ] {
        let makefile = format!(
            "{parent} ; @printf '%s' '$?' > x.out; printf peer > x.bin\n\
             {input} ; @printf changed > x.o; touch -d @3 x.o\n"
        );
        let project = Project::new(makefile.as_bytes());
        project.file("x.o", b"initial", 2, 0);
        project.file("x.src", b"", 4, 0);
        project.file("x.out", b"", 5, 0);
        project.file("x.bin", b"", 5, 0);
        project.file("stamp", b"", 7, 0);
        let output = project
            .command()
            .args(["--trace", "x.out"])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        let expected = if changed { "x.o stamp" } else { "stamp" };
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(
            stdout.contains(&format!("update target 'x.out' due to: {expected}\n")),
            "{makefile}\n{stdout}"
        );
        assert_eq!(fs::read(project.0.join("x.o")).unwrap(), b"changed");
        assert_eq!(
            fs::read_to_string(project.0.join("x.out")).unwrap(),
            expected,
            "{makefile}"
        );
    }
}

#[test]
fn serial_trace_uses_the_updated_prerequisite_name_and_observed_age() {
    for (search, input, output, flags) in [
        ("VPATH = src\n", "src/x.o", "x.o", &[][..]),
        ("VPATH = src\nGPATH = src\n", "src/x.o", "src/x.o", &[]),
        ("vpath %.c src\n", "x.o", "x.o", &[]),
        ("", "x.o", "x.o", &["-L"][..]),
        ("", "x.o", "x.o", &["-W", "stamp"][..]),
        ("", "x.o", "x.o", &["--shuffle=reverse"][..]),
    ] {
        let makefile = format!(
            "{search}app: x.o stamp ; @printf '%s|%s' '$?' '$<' > app\n\
             x.o: seed ; @printf updated > $@; touch -d @3 $@\n"
        );
        let project = Project::new(makefile.as_bytes());
        fs::create_dir(project.0.join("src")).unwrap();
        project.file(input, b"original", 2, 0);
        project.file("seed", b"", 4, 0);
        project.file("app", b"", 5, 0);
        project.file("stamp", b"", 7, 0);
        let result = project
            .command()
            .args(flags)
            .args(["--trace", "app"])
            .output()
            .unwrap();
        assert!(
            result.status.success() && result.stderr.is_empty(),
            "{result:?}"
        );
        let stdout = String::from_utf8(result.stdout).unwrap();
        assert!(
            stdout.contains(&format!("update target 'app' due to: {output} stamp\n")),
            "{makefile}\n{stdout}"
        );
        assert_eq!(fs::read(project.0.join(output)).unwrap(), b"updated");
        assert_eq!(
            fs::read_to_string(project.0.join("app")).unwrap(),
            format!("{output} stamp|{output}")
        );
        if output != input {
            assert_eq!(fs::read(project.0.join(input)).unwrap(), b"original");
        }
    }
}

#[test]
fn serial_trace_uses_the_first_declaration_when_visits_are_shuffled() {
    for (option, changed) in [(None, "x.o stamp"), (Some("--shuffle=reverse"), "stamp")] {
        let project = Project::new(
            b"app: x.o stamp x.o ; @printf '%s|%s|%s' '$?' '$^' '$+' > app\n\
              x.o: seed ; @printf updated > x.o; touch -d @3 x.o\n",
        );
        project.file("x.o", b"original", 2, 0);
        project.file("seed", b"", 4, 0);
        project.file("app", b"", 5, 0);
        project.file("stamp", b"", 7, 0);
        let result = project
            .command()
            .args(option)
            .args(["--trace", "app"])
            .output()
            .unwrap();
        assert!(
            result.status.success() && result.stderr.is_empty(),
            "{result:?}"
        );
        let stdout = String::from_utf8(result.stdout).unwrap();
        assert!(
            stdout.contains(&format!("update target 'app' due to: {changed}\n")),
            "{stdout}"
        );
        assert_eq!(
            fs::read_to_string(project.0.join("app")).unwrap(),
            format!("{changed}|x.o stamp|x.o stamp x.o")
        );
    }
}

#[test]
fn serial_prerequisite_changes_follow_the_selected_link_timestamp() {
    for (flags, link_time, changed) in [
        (&[][..], 3, true),
        (&["-L"][..], 1, true),
        (&["-L"][..], 3, false),
    ] {
        let project = Project::new(
            b"app: object stamp ; @printf '%s' '$?' > app\n\
              object: seed ; @printf changed > object; touch -d @3 object\n",
        );
        project.file("body", b"old", 2, 0);
        std::os::unix::fs::symlink("body", project.0.join("object")).unwrap();
        assert!(
            Command::new("touch")
                .current_dir(&project.0)
                .args(["-h", "-d", &format!("@{link_time}"), "object"])
                .status()
                .unwrap()
                .success()
        );
        project.file("seed", b"", 4, 0);
        project.file("app", b"", 5, 0);
        project.file("stamp", b"", 7, 0);
        let result = project.command().args(flags).arg("app").output().unwrap();
        assert!(
            result.status.success() && result.stderr.is_empty(),
            "{result:?}"
        );
        assert_eq!(fs::read(project.0.join("body")).unwrap(), b"changed");
        assert!(project.0.join("object").is_symlink());
        let expected = if changed { "object stamp" } else { "stamp" };
        assert_eq!(fs::read_to_string(project.0.join("app")).unwrap(), expected);
    }
}

#[test]
fn serial_change_follows_an_order_only_prerequisite_promoted_by_a_duplicate() {
    for (also, original, shuffle, expected) in [
        ("x.o", "x.o", None, "stamp x.o|stamp x.o|stamp x.o|"),
        (
            "x.o",
            "x.o",
            Some("--shuffle=reverse"),
            "stamp|stamp x.o|stamp x.o|",
        ),
        (
            "src/x.o",
            "src/x.o",
            None,
            "stamp src/x.o|stamp src/x.o|stamp src/x.o|",
        ),
        ("", "x.o", None, "stamp|stamp|stamp|x.o"),
    ] {
        let makefile = format!(
            "VPATH = src\n\
             app: {also}\n\
             app: stamp | x.o ; @printf '%s|%s|%s|%s' '$?' '$^' '$+' '$|' > app\n\
             x.o: seed ; @printf changed > $@; touch -d @3 $@\n"
        );
        let project = Project::new(makefile.as_bytes());
        fs::create_dir(project.0.join("src")).unwrap();
        project.file(original, b"old", 2, 0);
        project.file("seed", b"", 4, 0);
        project.file("app", b"", 5, 0);
        project.file("stamp", b"", 7, 0);
        let result = project
            .command()
            .args(shuffle)
            .args(["--trace", "app"])
            .output()
            .unwrap();
        assert!(
            result.status.success() && result.stderr.is_empty(),
            "{result:?}"
        );
        let stdout = String::from_utf8(result.stdout).unwrap();
        let changed = expected.split('|').next().unwrap();
        assert!(
            stdout.contains(&format!("update target 'app' due to: {changed}\n")),
            "{stdout}"
        );
        assert_eq!(fs::read(project.0.join(original)).unwrap(), b"changed");
        assert_eq!(fs::read_to_string(project.0.join("app")).unwrap(), expected);
    }
}

#[test]
fn deferred_input_change_belongs_to_the_first_serial_update() {
    for (deps, shuffle, expected) in [
        ("x.o stamp", None, "x.o stamp"),
        ("x.o x.o stamp", None, "x.o stamp"),
        ("x.o stamp x.o", Some("--shuffle=reverse"), "stamp"),
        ("stamp | x.o", None, "stamp"),
    ] {
        let makefile = format!(
            ".SECONDARY: x.o\n\
             all: app .WAIT later\napp: {deps} ; @printf '%s' '$?' > app\n\
             later: x.o stamp ; @printf '%s' '$?' > later\n\
             x.o: seed ; @printf changed > x.o; touch -d @3 x.o\n"
        );
        let project = Project::new(makefile.as_bytes());
        project.file("seed", b"", 4, 0);
        project.file("app", b"", 5, 0);
        project.file("later", b"", 5, 0);
        project.file("stamp", b"", 7, 0);
        let result = project
            .command()
            .args(shuffle)
            .args(["--trace", "all"])
            .output()
            .unwrap();
        assert!(
            result.status.success() && result.stderr.is_empty(),
            "{result:?}"
        );
        let stdout = String::from_utf8(result.stdout).unwrap();
        assert!(
            stdout.contains(&format!("update target 'app' due to: {expected}\n")),
            "{stdout}"
        );
        assert_eq!(fs::read(project.0.join("x.o")).unwrap(), b"changed");
        assert_eq!(fs::read_to_string(project.0.join("app")).unwrap(), expected);
        assert_eq!(fs::read(project.0.join("later")).unwrap(), b"stamp");
    }
}

#[test]
fn global_secondary_includes_static_pattern_inputs_at_read_time() {
    for seed in [4, 8] {
        let project = Project::new(
            b".SECONDARY:\n\
              x.out: %.out: %.o ; @printf '%s' '$?' > $@\n\
              %.o: %.src ; @printf built > $@; touch -d @3 $@\n",
        );
        project.file("x.src", b"source", seed, 0);
        project.file("x.out", b"current", 5, 0);
        let output = project
            .command()
            .args(["--trace", "x.out"])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        if seed < 5 {
            assert!(stdout.contains("'x.out' is up to date."), "{stdout}");
            assert!(!project.0.join("x.o").exists());
            assert_eq!(fs::read(project.0.join("x.out")).unwrap(), b"current");
        } else {
            assert!(
                stdout.contains("update target 'x.out' due to: x.o\n"),
                "{stdout}"
            );
            assert_eq!(fs::read(project.0.join("x.o")).unwrap(), b"built");
            assert_eq!(fs::read(project.0.join("x.out")).unwrap(), b"x.o");
        }
    }
}

#[test]
fn unvisited_prerequisite_keeps_the_first_permanent_search_name() {
    let project = Project::new(
        b"VPATH := inputs\nGPATH := inputs\ninputs/scan:\n\
          inputs/inputs/scan: ; @echo rebuilt\nall: scan ; @echo got=$<\nlater: scan\n",
    );
    fs::create_dir_all(project.0.join("inputs/inputs/inputs")).unwrap();
    project.file("inputs/inputs/inputs/scan", b"present", 2, 0);
    let result = project.command().args(["-p", "all"]).output().unwrap();
    assert!(
        result.status.success() && result.stderr.is_empty(),
        "{result:?}"
    );
    let stdout = String::from_utf8(result.stdout).unwrap();
    assert!(
        stdout.starts_with("got=inputs/inputs/inputs/scan\n"),
        "{stdout}"
    );
    assert!(
        stdout.contains("\nall: inputs/inputs/inputs/scan\n"),
        "{stdout}"
    );
    assert!(stdout.contains("\nlater: inputs/scan\n"), "{stdout}");
}

#[test]
fn a_late_vpath_merge_marks_the_unvisited_destination_without_a_recipe_result() {
    let project = Project::new(
        b"VPATH := inputs\nspare: inputs/scan\nscan: ; @$(file >inputs/scan,created):\nall: scan\n",
    );
    fs::create_dir(project.0.join("inputs")).unwrap();
    let result = project.command().args(["-p", "all"]).output().unwrap();
    assert!(
        result.status.success() && result.stderr.is_empty(),
        "{result:?}"
    );
    let stdout = String::from_utf8(result.stdout).unwrap();
    let record = stdout
        .split_once("\ninputs/scan:\n")
        .unwrap()
        .1
        .split("\n\n")
        .next()
        .unwrap();
    assert!(record.contains("#  File has been updated."), "{record}");
    assert!(!record.contains("#  Successfully updated."), "{record}");
    assert!(
        !record.contains("Implicit/static pattern stem:"),
        "{record}"
    );
    assert!(stdout.contains("\nall: inputs/scan\n"), "{stdout}");
}

#[test]
fn missing_searched_prerequisite_keeps_its_original_database_name() {
    let project = Project::new(b"VPATH := inputs\ninputs/dir/scan: ; @:\nall: dir//scan\n");
    fs::create_dir(project.0.join("inputs")).unwrap();
    let result = project.command().args(["-p", "all"]).output().unwrap();
    assert_eq!(result.status.code(), Some(2));
    assert!(
        String::from_utf8_lossy(&result.stderr)
            .contains("No rule to make target 'dir//scan', needed by 'all'")
    );
    let stdout = String::from_utf8(result.stdout).unwrap();
    assert!(stdout.contains("\ndir//scan:\n"), "{stdout}");
    assert!(stdout.contains("\nall: dir//scan\n"), "{stdout}");
    assert!(!stdout.contains("\ninputs/dir//can:\n"), "{stdout}");
}

#[test]
fn database_promotes_duplicates_after_directory_search() {
    for (kind, declarations) in [
        ("explicit", "app: x.o\napp: stamp | .WAIT x.o"),
        (
            "expanded",
            ".SECONDEXPANSION:\nobj = x.o\napp: $$(obj)\napp: stamp | .WAIT x.o",
        ),
        ("direct", "app: src/x.o\napp: stamp | .WAIT x.o"),
    ] {
        let source = format!(
            "VPATH = src\nGPATH = src\n\
             {declarations} ; @printf '%s|%s|%s' '$^' '$+' '$|' > app\n"
        );
        let project = Project::new(source.as_bytes());
        fs::create_dir(project.0.join("src")).unwrap();
        project.file("src/x.o", b"input", 2, 0);
        project.file("stamp", b"", 7, 0);
        let result = project.command().args(["-p", "app"]).output().unwrap();
        assert!(
            result.status.success() && result.stderr.is_empty(),
            "{result:?}"
        );
        let stdout = String::from_utf8(result.stdout).unwrap();
        assert!(
            stdout.contains("\napp: stamp .WAIT src/x.o src/x.o\n"),
            "{kind}: {stdout}"
        );
        assert_eq!(
            fs::read(project.0.join("app")).unwrap(),
            b"stamp src/x.o|stamp src/x.o|"
        );
    }
}

#[test]
fn a_repeated_secondary_input_keeps_the_change_on_its_updating_occurrence() {
    for (shuffle, changed, first, second) in [
        (None, "x.o", "newer", "older"),
        (Some("--shuffle=reverse"), "", "older", "newer"),
    ] {
        let project = Project::new(
            b".SECONDARY: x.o\n\
              app: x.o x.o ; @printf '%s|%s' '$?' '$+' > app\n\
              x.o: seed ; @printf changed > x.o; touch -d @3 x.o\n",
        );
        project.file("seed", b"", 8, 0);
        project.file("app", b"current", 5, 0);
        let output = project
            .command()
            .args(shuffle)
            .args(["--debug=v", "--trace", "app"])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(
            stdout.contains("File 'x.o' was considered already."),
            "{stdout}"
        );
        assert!(stdout.contains(&format!(
            " Prerequisite 'x.o' is {first} than target 'app'.\n Prerequisite 'x.o' is {second} than target 'app'.\n"
        )), "{stdout}");
        assert_eq!(fs::read(project.0.join("x.o")).unwrap(), b"changed");
        assert_eq!(
            fs::read_to_string(project.0.join("app")).unwrap(),
            format!("{changed}|x.o x.o")
        );
    }
}

#[test]
fn a_requested_secondary_input_still_waits_for_its_parent_freshness_check() {
    for (seed, expected) in [(4, "original"), (8, "x.o")] {
        let project = Project::new(
            b".SECONDARY: x.o\n\
              app: x.o ; @printf '%s' '$?' > app\n\
              x.o: seed ; @printf updated > x.o; touch -d @3 x.o\n",
        );
        project.file("seed", b"", seed, 0);
        project.file("app", b"original", 5, 0);
        let result = project
            .command()
            .args(["--trace", "app", "x.o"])
            .output()
            .unwrap();
        assert!(
            result.status.success() && result.stderr.is_empty(),
            "{result:?}"
        );
        let stdout = String::from_utf8(result.stdout).unwrap();
        if seed < 5 {
            assert!(
                stdout
                    .lines()
                    .next()
                    .is_some_and(|line| line.ends_with("'app' is up to date.")),
                "{stdout}"
            );
        } else {
            assert!(
                stdout.contains("update target 'app' due to: x.o\n"),
                "{stdout}"
            );
        }
        assert_eq!(fs::read_to_string(project.0.join("app")).unwrap(), expected);
        assert_eq!(fs::read(project.0.join("x.o")).unwrap(), b"updated");
    }
}

#[test]
fn a_completed_secondary_input_can_make_another_parent_stale_without_changing_again() {
    for (first, search, existing, seed, expected) in [
        ("x.o", "", false, 8, "|x.o"),
        ("x.o", "", false, 4, "original"),
        ("x.o", "", true, 8, "original"),
        ("first", "VPATH = src\n", false, 8, "|x.o"),
    ] {
        let makefile = format!(
            "{search}.SECONDARY: x.o\n\
             app: x.o ; @printf '%s|%s' '$?' '$^' > app\n\
             first: x.o ; @printf ready > first\n\
             x.o: seed ; @printf updated > x.o; touch -d @3 x.o\n"
        );
        let project = Project::new(makefile.as_bytes());
        fs::create_dir(project.0.join("src")).unwrap();
        let input = if search.is_empty() {
            "seed"
        } else {
            "src/seed"
        };
        project.file(input, b"", seed, 0);
        project.file("app", b"original", 5, 0);
        if existing {
            project.file("x.o", b"old", 2, 0);
        }
        let result = project
            .command()
            .args(["--debug=v", "--trace", first, "app"])
            .output()
            .unwrap();
        assert!(
            result.status.success() && result.stderr.is_empty(),
            "{result:?}"
        );
        let stdout = String::from_utf8(result.stdout).unwrap();
        assert_eq!(
            stdout.matches("printf updated > x.o").count(),
            1,
            "{stdout}"
        );
        assert_eq!(
            stdout.contains("update target 'app' due to: unknown reasons"),
            expected == "|x.o",
            "{stdout}"
        );
        assert_eq!(fs::read_to_string(project.0.join("app")).unwrap(), expected);
        assert_eq!(fs::read(project.0.join("x.o")).unwrap(), b"updated");
    }
}

#[test]
fn a_secondary_input_keeps_the_name_selected_by_directory_search() {
    for search in ["VPATH = src", "vpath % src", "VPATH = src\nGPATH = src"] {
        let makefile = format!(
            "{search}\n.SECONDARY: x.o\n\
             app: x.o ; @printf '%s|%s' '$?' '$^' > app\n\
             first: x.o ; @printf ready > first\n\
             x.o: seed ; @printf '%s' '$<' > x.o; touch -d @3 x.o\n"
        );
        let project = Project::new(makefile.as_bytes());
        fs::create_dir(project.0.join("src")).unwrap();
        project.file("src/seed", b"source", 8, 0);
        project.file("app", b"original", 5, 0);
        let result = project
            .command()
            .args(["--debug=v", "--trace", "first", "app"])
            .output()
            .unwrap();
        assert!(
            result.status.success() && result.stderr.is_empty(),
            "{result:?}"
        );
        let stdout = String::from_utf8(result.stdout).unwrap();
        assert!(
            stdout.contains("Considering target file 'seed'."),
            "{stdout}"
        );
        assert_eq!(
            stdout.matches("Pruning file 'src/seed'.").count(),
            2,
            "{stdout}"
        );
        assert_eq!(fs::read(project.0.join("x.o")).unwrap(), b"src/seed");
        assert_eq!(fs::read(project.0.join("app")).unwrap(), b"|x.o");
    }
}

#[test]
fn verbose_output_reports_a_materialized_hidden_secondary_input() {
    let project = Project::new(
        b"app: .EXTRA_PREREQS = x.o\n\
          .SECONDARY: x.o\n\
          app: stamp ; @printf '%s|%s|%s|%s' '$?' '$^' '$+' '$<' > app\n\
          x.o: seed ; @printf changed > x.o; touch -d @3 x.o\n",
    );
    project.file("seed", b"", 4, 0);
    project.file("app", b"original", 5, 0);
    project.file("stamp", b"", 7, 0);
    let output = project
        .command()
        .args(["--debug=v", "--trace", "app"])
        .output()
        .unwrap();
    assert!(
        output.status.success() && output.stderr.is_empty(),
        "{output:?}"
    );
    let stdout = String::from_utf8(output.stdout).unwrap();
    assert!(
        stdout.contains(" Prerequisite 'x.o' is newer than target 'app'.\n"),
        "{stdout}"
    );
    assert!(
        stdout.contains("update target 'app' due to: stamp\n"),
        "{stdout}"
    );
    assert_eq!(fs::read(project.0.join("x.o")).unwrap(), b"changed");
    assert_eq!(
        fs::read(project.0.join("app")).unwrap(),
        b"stamp|stamp|stamp|stamp"
    );
}

#[test]
fn forced_secondary_diagnostics_distinguish_inspection_from_materialization() {
    for (first, seed, built, reason, change) in [
        ("app", 4, 3, true, "newer"),
        ("app", 4, 9, true, "newer"),
        ("app", 8, 3, false, "newer"),
        ("x.o", 4, 3, true, "older"),
        ("x.o", 8, 3, false, "older"),
    ] {
        let makefile = format!(
            ".SECONDARY: x.o\n\
             app: x.o ; @printf '%s' '$?' > app\n\
             x.o: seed ; @printf fresh > x.o; touch -d @{built} x.o\n"
        );
        let project = Project::new(makefile.as_bytes());
        project.file("seed", b"input", seed, 0);
        project.file("app", b"original", 5, 0);
        let next = if first == "app" { "x.o" } else { "app" };
        let output = project
            .command()
            .args(["-B", "--debug=v", first, next])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert_eq!(
            stdout.contains("Making 'app' due to always-make flag."),
            reason,
            "{stdout}"
        );
        assert!(
            stdout.contains(&format!(
                "Prerequisite 'x.o' is {change} than target 'app'."
            )),
            "{stdout}"
        );
        assert_eq!(fs::read(project.0.join("app")).unwrap(), b"x.o");
        assert_eq!(fs::read(project.0.join("x.o")).unwrap(), b"fresh");
    }
}

#[test]
fn library_search_announces_the_goal_before_expanding_patterns() {
    let project = Project::new(
        b"VPATH = src\n\
          .LIBPATTERNS = $(info searching=$(shell printf yes)) pick%.txt\n\
          first: seed ; @printf staged > first\n\
          app: -lone ; @printf '%s' '$<' > app\n",
    );
    fs::create_dir(project.0.join("src")).unwrap();
    project.file("src/seed", b"seed", 1, 0);
    project.file("src/pickone.txt", b"found", 2, 0);
    let output = project
        .command()
        .args(["--debug=v", "--", "first", "-lone", "app"])
        .output()
        .unwrap();
    assert!(
        output.status.success() && output.stderr.is_empty(),
        "{output:?}"
    );
    let stdout = String::from_utf8(output.stdout).unwrap();
    assert!(
        stdout.contains(
            "Considering target file '-lone'.\n\
         Directory src cache invalidated (count 1 != command 2)\n\
         searching=yes\n\
         Directory src cache invalidated (count 2 != command 3)\n"
        ),
        "{stdout}"
    );
    assert_eq!(stdout.matches("searching=yes").count(), 1, "{stdout}");
    assert!(
        stdout.contains("Pruning file 'src/pickone.txt'."),
        "{stdout}"
    );
    assert_eq!(fs::read(project.0.join("app")).unwrap(), b"src/pickone.txt");
}

#[test]
fn library_goal_uses_the_age_of_the_winning_search() {
    for (option, path, marker_time, expected) in [
        ("-o", "src/pickone.txt", 1, "src/pickone.txt|marker"),
        ("-W", "src/pickone.txt", 3, "initial"),
        ("-o", "pickone.txt", 1, "initial"),
        ("-W", "pickone.txt", 3, "pickone.txt|marker"),
    ] {
        let project = Project::new(
            b"VPATH = src\n\
              .LIBPATTERNS = pick%.txt\n\
              -lone: marker ; @printf '%s|%s' '$@' '$?' > '$@'\n",
        );
        fs::create_dir(project.0.join("src")).unwrap();
        project.file(path, b"initial", 2, 0);
        project.file("marker", b"input", marker_time, 0);
        let output = project
            .command()
            .args([option, path, "--", "-lone", "-lone"])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stdout.is_empty() && output.stderr.is_empty(),
            "{option} {path}: {output:?}"
        );
        assert_eq!(
            fs::read(project.0.join(path)).unwrap(),
            expected.as_bytes(),
            "{option} {path}"
        );
        assert!(!project.0.join("-lone").exists());
    }
}

#[test]
fn library_goal_distinguishes_an_old_request_from_an_old_destination() {
    for (old, expected) in [
        ("-lone", "File '-lone' was considered already.\n"),
        (
            "src/pickone.txt",
            "searching\nFinished prerequisites of target file 'src/pickone.txt'.\nNo need to remake target 'src/pickone.txt'.\n",
        ),
    ] {
        let project = Project::new(b"VPATH = src\n.LIBPATTERNS = $(info searching) pick%.txt\n");
        fs::create_dir(project.0.join("src")).unwrap();
        project.file("src/pickone.txt", b"library", 2, 0);
        let output = project
            .command()
            .args(["--debug=v", "-o", old, "--", "-lone"])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(
            stdout.contains(&format!("Considering target file '-lone'.\n{expected}")),
            "{stdout}"
        );
        assert_eq!(
            stdout.contains("Nothing to be done"),
            old == "-lone",
            "{stdout}"
        );
        assert_eq!(stdout.contains("searching"), old != "-lone", "{stdout}");
    }
}

#[test]
fn old_file_reports_a_cached_visit_before_pruning_repeated_edges() {
    for goal_first in [false, true] {
        let project = Project::new(
            b"VPATH = src\n\
              app: leaf leaf ; @printf '%s' '$+' > app\n\
              src/leaf: seed ; @printf rebuilt > $@\n",
        );
        fs::create_dir(project.0.join("src")).unwrap();
        project.file("src/leaf", b"original", 1, 0);
        project.file("seed", b"newer", 2, 0);
        let mut command = project.command();
        command.args(["--debug=v", "-o", "src/leaf"]);
        if goal_first {
            command.arg("src/leaf");
        }
        let output = command.arg("app").output().unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        let indent = if goal_first { "" } else { " " };
        let cached = format!(
            "\n{indent}Considering target file 'src/leaf'.\n{indent}File 'src/leaf' was considered already.\n"
        );
        let (_, after) = stdout
            .split_once(&cached)
            .unwrap_or_else(|| panic!("{stdout}"));
        assert_eq!(
            after.matches(" Pruning file 'src/leaf'.").count(),
            if goal_first { 2 } else { 1 },
            "{stdout}"
        );
        assert_eq!(fs::read(project.0.join("src/leaf")).unwrap(), b"original");
        assert_eq!(
            fs::read(project.0.join("app")).unwrap(),
            b"src/leaf src/leaf"
        );
    }
}

#[test]
fn old_file_reached_by_a_fresh_vpath_goal_still_visits_its_inputs() {
    for (flags, marker_time, expected) in [
        (&["-o", "src/leaf"][..], 1, "src/leaf|marker"),
        (&["-W", "src/leaf"][..], 3, "original"),
        (&[][..], 3, "src/leaf|marker"),
    ] {
        let project = Project::new(
            b"VPATH = src\n\
              src/leaf: marker ; @printf '%s|%s' '$@' '$?' > '$@'\n",
        );
        fs::create_dir(project.0.join("src")).unwrap();
        project.file("src/leaf", b"original", 2, 0);
        project.file("marker", b"input", marker_time, 0);
        let output = project
            .command()
            .arg("--debug=v")
            .args(flags)
            .args(["leaf", "leaf"])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(
            stdout.contains("Considering target file 'leaf'.\n Considering target file 'marker'."),
            "{stdout}"
        );
        assert!(
            stdout.ends_with(
                "Considering target file 'src/leaf'.\nFile 'src/leaf' was considered already.\n"
            ),
            "{stdout}"
        );
        assert!(!stdout.contains("is up to date"), "{stdout}");
        assert_eq!(
            fs::read(project.0.join("src/leaf")).unwrap(),
            expected.as_bytes()
        );
        assert!(!project.0.join("leaf").exists());
    }
}

#[test]
fn old_file_rebuilt_during_intermediate_inspection_supplies_its_real_clock() {
    for (clock, expected) in [(3, "current"), (7, "middle")] {
        let project = Project::new(
            format!(
                "VPATH = src\n\
                 .SECONDARY: middle\n\
                 app: middle ; @printf '%s' '$<' > $@\n\
                 middle: leaf ; @printf '%s' '$<' > $@\n\
                 src/leaf: seed ; @printf built > $@; touch -d @{clock} $@\n"
            )
            .as_bytes(),
        );
        fs::create_dir(project.0.join("src")).unwrap();
        project.file("seed", b"input", 2, 0);
        project.file("src/leaf", b"original", 3, 0);
        project.file("app", b"current", 6, 0);
        let output = project
            .command()
            .args(["-o", "src/leaf", "app"])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        assert_eq!(fs::read(project.0.join("src/leaf")).unwrap(), b"built");
        assert_eq!(
            fs::read(project.0.join("app")).unwrap(),
            expected.as_bytes()
        );
        assert_eq!(project.0.join("middle").exists(), clock > 6);
    }
}

#[test]
fn phony_search_destinations_keep_only_the_tentative_clock() {
    for permanent in [false, true] {
        for recipe in [false, true] {
            let path = if permanent { "GPATH = src\n" } else { "" };
            let action = if recipe {
                " ; @printf rebuilt > $@"
            } else {
                ""
            };
            let project = Project::new(
                format!("VPATH = src\n{path}.PHONY: src/leaf\nsrc/leaf: seed{action}\n").as_bytes(),
            );
            fs::create_dir(project.0.join("src")).unwrap();
            project.file("src/leaf", b"original", 3, 0);
            project.file("seed", b"earlier", 2, 0);
            let output = project
                .command()
                .args(["--debug=v", "leaf"])
                .output()
                .unwrap();
            assert!(
                output.status.success() && output.stderr.is_empty(),
                "{output:?}"
            );
            let trace = String::from_utf8(output.stdout).unwrap();
            assert_eq!(
                trace.contains("File 'src/leaf' does not exist."),
                permanent,
                "{trace}"
            );
            assert_eq!(
                trace.contains("Prerequisite 'seed' is older than target 'src/leaf'."),
                !permanent,
                "{trace}"
            );
            assert_eq!(
                trace.contains("No recipe for 'src/leaf' and no prerequisites actually changed."),
                !permanent && !recipe,
                "{trace}"
            );
            let bytes: &[u8] = if permanent && recipe {
                b"rebuilt"
            } else {
                b"original"
            };
            assert_eq!(fs::read(project.0.join("src/leaf")).unwrap(), bytes);
            assert!(!project.0.join("leaf").exists());
        }
    }
}

#[test]
fn assumed_new_phony_goal_compares_inputs_before_skipping_its_recipe() {
    let project = Project::new(b".PHONY: app\napp: seed ; @printf built > app\n");
    project.file("seed", b"data", 2, 0);
    let output = project
        .command()
        .args(["--debug=v", "-W", "app", "app"])
        .output()
        .unwrap();
    assert!(
        output.status.success() && output.stderr.is_empty(),
        "{output:?}"
    );
    let stdout = String::from_utf8(output.stdout).unwrap();
    assert!(
        stdout.contains(
            "Prerequisite 'seed' is older than target 'app'.\nNo need to remake target 'app'."
        ),
        "{stdout}"
    );
    assert!(!project.0.join("app").exists());
}

#[test]
fn a_later_consumer_can_bind_an_unbuilt_inferred_intermediate() {
    let cases = [
        (
            "left",
            20,
            8,
            &["first", "second"][..],
            "rmake: 'first' is up to date.\n",
            "leaf RIGHT\nright\nsecond\n",
        ),
        (
            "left",
            20,
            20,
            &["first", "second", "leaf"][..],
            "rmake: 'first' is up to date.\nrmake: 'second' is up to date.\n",
            "leaf RIGHT\n",
        ),
        (
            "left right",
            8,
            20,
            &["first", "second"][..],
            "rmake: 'second' is up to date.\n",
            "leaf LEFT\nleft\nright\nfirst\n",
        ),
    ];
    for (first_list, first_time, second_time, goals, stdout, seen) in cases {
        let source = format!(
            ".SECONDARY: left right leaf\nleft: SCOPE = LEFT\nright: SCOPE = RIGHT\n\
             first: {first_list} ; @$(file >>events,$@):\nsecond: right ; @$(file >>events,$@):\n\
             left right: leaf ; @$(file >>events,$@):\nl%: seed ; @$(file >>events,$@ $(SCOPE)):\n"
        );
        let project = Project::new(source.as_bytes());
        for (name, clock) in [
            ("first", first_time),
            ("second", second_time),
            ("leaf", 5),
            ("seed", 10),
        ] {
            project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
        }
        let result = project.command().args(goals).output().unwrap();
        assert_eq!(result.status.code(), Some(0), "{result:?}");
        assert!(result.stderr.is_empty(), "{result:?}");
        assert_eq!(result.stdout, stdout.as_bytes());
        assert_eq!(fs::read(project.0.join("events")).unwrap(), seen.as_bytes());
    }
}

#[test]
fn secondary_expansion_and_rebuild_use_their_respective_parent_scopes() {
    for (marked, first_deps, head, (first, second), current_goal, events) in [
        (
            "left right leaf",
            "left",
            "leaf",
            (20, 8),
            "first",
            "leaf=leaf RIGHT LEFT LEFT\n",
        ),
        (
            "left right leaf",
            "left right",
            "leaf",
            (20, 8),
            "second",
            "leaf=leaf RIGHT LEFT LEFT\n",
        ),
        (
            "left right leaf",
            "left",
            "l%",
            (20, 8),
            "first",
            "leaf=leaf RIGHT LEFT LEFT\nmid=right RIGHT leaf leaf\nconsumer=second SECOND right \n",
        ),
        (
            "",
            "left leaf",
            "l%",
            (8, 20),
            "second",
            "leaf=leaf LEFT LEFT LEFT\nmid=left LEFT leaf leaf\nconsumer=first FIRST left leaf \n",
        ),
    ] {
        let makefile = format!(
            ".SECONDARY: {marked}\n.SECONDEXPANSION:\n\
             scope = GLOBAL\nfirst: scope = FIRST\nsecond: scope = SECOND\n\
             left: scope = LEFT\nright: scope = RIGHT\n\
             first: {first_deps} ; @$(file >>events,consumer=$@ $(scope) $^ $?):\n\
             second: right ; @$(file >>events,consumer=$@ $(scope) $^ $?):\n\
             left right: leaf ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
             {head}: $$(info expanding $$@-$$(scope)) $$(scope) ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n"
        );
        let project = Project::new(makefile.as_bytes());
        for (name, clock) in [
            ("first", first),
            ("second", second),
            ("leaf", 5),
            ("LEFT", 10),
            ("RIGHT", 10),
            ("FIRST", 10),
            ("SECOND", 10),
            ("GLOBAL", 10),
        ] {
            project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
        }
        let result = project
            .command()
            .args(["first", "second"])
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(0), "{result:?}");
        assert!(result.stderr.is_empty(), "{result:?}");
        assert_eq!(
            result.stdout,
            format!("expanding leaf-LEFT\nrmake: '{current_goal}' is up to date.\n").as_bytes()
        );
        assert_eq!(
            fs::read(project.0.join("events")).unwrap(),
            events.as_bytes()
        );
    }
}

#[test]
fn a_later_goal_uses_the_last_scope_of_an_unbuilt_inferred_secondary() {
    let makefile = b".SECONDARY: x y leaf\n.SECONDEXPANSION:\nscope = GLOBAL\n\
        out: scope = OUT\nx: scope = X\ny: scope = Y\n\
        out: x y ; @$(file >>events,out $^ $?):\n\
        x y: leaf ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
        l%: seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n";
    for (args, out, status, stdout, events) in [
        (
            &["out", "leaf"][..],
            20,
            0,
            "rmake: 'out' is up to date.\n",
            "leaf=leaf Y seed seed\n",
        ),
        (
            &["-q", "out", "leaf"][..],
            20,
            1,
            "",
            "leaf=leaf Y seed seed\n",
        ),
        (
            &["leaf", "out"][..],
            20,
            0,
            "rmake: 'out' is up to date.\n",
            "leaf=leaf GLOBAL seed seed\n",
        ),
        (
            &["out", "leaf"][..],
            8,
            0,
            "rmake: 'leaf' is up to date.\n",
            "leaf=leaf X seed seed\nmid=x X leaf leaf\nmid=y Y leaf leaf\nout x y \n",
        ),
    ] {
        let project = Project::new(makefile);
        for (name, clock) in [("out", out), ("leaf", 5), ("seed", 10)] {
            project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
        }
        let result = project.command().args(args).output().unwrap();
        assert_eq!(result.status.code(), Some(status), "{result:?}");
        assert!(result.stderr.is_empty(), "{result:?}");
        assert_eq!(result.stdout, stdout.as_bytes());
        assert_eq!(
            fs::read(project.0.join("events")).unwrap(),
            events.as_bytes()
        );
    }
}

#[test]
fn a_searched_secondary_supplies_its_clock_to_later_consumers() {
    let rules = ".SECONDARY: x y leaf\n\
        out: x y ; @$(file >>events,out):\nother: y ; @$(file >>events,other):\n\
        x y: leaf ; @$(file >>events,mid=$@ $^ $?):\nleaf: seed ; @$(file >>events,leaf=$@):\n\
        writer: ; @$(file >leaf,local):\n";
    let cases = [
        (
            &["-q", "out", "other"][..],
            12,
            1,
            "",
            Some("mid=y src/leaf src/leaf\n"),
            false,
        ),
        (&["-q", "out", "other"][..], 21, 0, "", None, false),
        (
            &["-j2", "-q", "--jobserver-style=pipe", "out", "other"][..],
            12,
            1,
            "",
            Some("mid=y src/leaf src/leaf\n"),
            false,
        ),
        (&["-j2", "-q", "out", "other"][..], 21, 0, "", None, false),
        (
            &["out", "writer", "other"][..],
            12,
            0,
            "rmake: 'out' is up to date.\n",
            Some("mid=y src/leaf src/leaf\nother\n"),
            true,
        ),
    ];
    for paths in ["VPATH = src\n", "VPATH = src\nGPATH = src\n"] {
        let source = format!("{paths}{rules}");
        for (args, other_time, status, stdout, events, writer) in cases {
            let project = Project::new(source.as_bytes());
            fs::create_dir(project.0.join("src")).unwrap();
            for (name, clock) in [
                ("out", 20),
                ("other", other_time),
                ("src/leaf", 15),
                ("seed", 10),
            ] {
                project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
            }
            let result = project.command().args(args).output().unwrap();
            assert_eq!(result.status.code(), Some(status), "{result:?}");
            assert!(result.stderr.is_empty(), "{result:?}");
            assert_eq!(result.stdout, stdout.as_bytes());
            let seen = project.0.join("events");
            if let Some(events) = events {
                assert_eq!(fs::read(&seen).unwrap(), events.as_bytes());
            } else {
                assert!(!seen.exists());
            }
            assert_eq!(fs::read(project.0.join("src/leaf")).unwrap(), b"src/leaf");
            let local = project.0.join("leaf");
            if writer {
                assert_eq!(fs::read(&local).unwrap(), b"local\n");
            } else {
                assert!(!local.exists());
            }
        }
    }
}

#[test]
fn a_gpath_secondary_expands_under_its_permanent_name() {
    let makefile = b"VPATH = src\nGPATH = src\n.SECONDARY: x y leaf\n.SECONDEXPANSION:\n\
        scope = GLOBAL\nout: scope = OUT\nother: scope = OTHER\nx: scope = X\ny: scope = Y\n\
        out: x y ; @$(file >>events,out $^ $?):\n\
        other: y ; @$(file >>events,other $^ $?):\n\
        x y: leaf ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
        leaf: $$(info pass $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n";
    for (args, status, stdout, events) in [
        (
            &["out", "other"][..],
            0,
            "pass src/leaf-X\n",
            "leaf=src/leaf X seed seed\nmid=x X src/leaf src/leaf\nmid=y Y src/leaf src/leaf\nout x y \nother y \n",
        ),
        (
            &["-q", "out", "other"][..],
            1,
            "pass src/leaf-X\n",
            "leaf=src/leaf X seed seed\n",
        ),
        (
            &["-q", "leaf", "out"][..],
            1,
            "pass src/leaf-GLOBAL\n",
            "leaf=src/leaf GLOBAL seed seed\n",
        ),
    ] {
        let project = Project::new(makefile);
        fs::create_dir(project.0.join("src")).unwrap();
        for (name, clock) in [("out", 20), ("other", 12), ("src/leaf", 25), ("seed", 30)] {
            project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
        }
        let result = project.command().args(args).output().unwrap();
        assert_eq!(result.status.code(), Some(status), "{result:?}");
        assert!(result.stderr.is_empty(), "{result:?}");
        assert_eq!(result.stdout, stdout.as_bytes());
        assert_eq!(
            fs::read(project.0.join("events")).unwrap(),
            events.as_bytes()
        );
    }
}

#[test]
fn gpath_secondaries_preserve_their_clocks_and_named_goal_scope() {
    let makefile = b"VPATH = src\nGPATH = src\n.SECONDARY: x y leaf\n.SECONDEXPANSION:\n\
        scope = GLOBAL\nx: scope = X\ny: scope = Y\n\
        out: x y ; @$(file >>events,out $^ $?):\n\
        other: y ; @$(file >>events,other $^ $?):\n\
        x y: leaf ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
        leaf: seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n";
    for (args, leaf, status, stdout, events) in [
        (
            &["-n", "out", "other"][..],
            15,
            0,
            "rmake: 'out' is up to date.\n:\n:\n",
            "mid=y Y src/leaf src/leaf\nother y y\n",
        ),
        (
            &["-n", "leaf", "out"][..],
            5,
            0,
            ":\n:\n:\n:\n",
            "leaf=src/leaf GLOBAL seed seed\nmid=x X src/leaf src/leaf\nmid=y Y src/leaf src/leaf\nout x y x y\n",
        ),
        (
            &["out", "leaf"][..],
            5,
            0,
            "rmake: 'out' is up to date.\n",
            "leaf=src/leaf Y seed seed\n",
        ),
        (
            &["-q", "out", "leaf"][..],
            5,
            1,
            "",
            "leaf=src/leaf Y seed seed\n",
        ),
        (
            &["-n", "out", "leaf"][..],
            5,
            0,
            "rmake: 'out' is up to date.\n:\n",
            "leaf=src/leaf Y seed seed\n",
        ),
        (
            &["out", "src/leaf"][..],
            5,
            0,
            "rmake: 'out' is up to date.\n",
            "leaf=src/leaf GLOBAL seed seed\n",
        ),
        (
            &["out", "leaf", "src/leaf"][..],
            5,
            0,
            "rmake: 'out' is up to date.\nrmake: 'src/leaf' is up to date.\n",
            "leaf=src/leaf GLOBAL seed seed\n",
        ),
    ] {
        let project = Project::new(makefile);
        fs::create_dir(project.0.join("src")).unwrap();
        for (name, clock) in [("out", 20), ("other", 12), ("src/leaf", leaf), ("seed", 10)] {
            project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
        }
        let leaf = project.0.join("src/leaf");
        let clock = fs::metadata(&leaf).unwrap().modified().unwrap();
        let result = project.command().args(args).output().unwrap();
        assert_eq!(result.status.code(), Some(status), "{result:?}");
        assert!(result.stderr.is_empty(), "{result:?}");
        assert_eq!(result.stdout, stdout.as_bytes());
        assert_eq!(
            fs::read(project.0.join("events")).unwrap(),
            events.as_bytes()
        );
        assert_eq!(fs::read(&leaf).unwrap(), b"src/leaf");
        assert_eq!(fs::metadata(&leaf).unwrap().modified().unwrap(), clock);
    }
}

#[test]
fn nested_vpath_secondary_is_inspected_before_its_first_ordinary_visit() {
    for (prerequisites, stdout, events) in [
        (
            "x",
            "rmake: 'out' is up to date.\n",
            "leaf=leaf seed seed\nmid=y leaf leaf\nother y \n",
        ),
        (
            "x y",
            "",
            "leaf=leaf seed seed\nmid=x leaf leaf\nmid=y leaf leaf\nout x y \nother y \n",
        ),
    ] {
        let makefile = format!(
            "VPATH = src\n.SECONDARY: x y leaf\n\
             out: {prerequisites} ; @$(file >>events,out $^ $?):\n\
             other: y ; @$(file >>events,other $^ $?):\n\
             x y: leaf ; @$(file >>events,mid=$@ $^ $?):\n\
             leaf: seed ; @$(file >>events,leaf=$@ $^ $?):\n"
        );
        let project = Project::new(makefile.as_bytes());
        fs::create_dir(project.0.join("src")).unwrap();
        for (name, clock) in [("out", 20), ("other", 12), ("src/leaf", 15), ("seed", 17)] {
            project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
        }
        let result = project.command().args(["out", "other"]).output().unwrap();
        assert_eq!(result.status.code(), Some(0), "{result:?}");
        assert!(result.stderr.is_empty(), "{result:?}");
        assert_eq!(result.stdout, stdout.as_bytes());
        assert_eq!(
            fs::read(project.0.join("events")).unwrap(),
            events.as_bytes()
        );
        assert_eq!(fs::read(project.0.join("src/leaf")).unwrap(), b"src/leaf");
        assert!(!project.0.join("leaf").exists());
    }
}

#[test]
fn dry_run_inspects_a_tentative_vpath_secondary_before_updating_consumers() {
    for (leaf_time, stdout, events) in [
        (
            5,
            ":\n:\n:\n:\n:\n",
            "leaf=leaf seed seed\nmid=x leaf leaf\nmid=y leaf leaf\nout x y x y\nother y y\n",
        ),
        (
            15,
            "rmake: 'out' is up to date.\n:\n:\n",
            "mid=y src/leaf src/leaf\nother y y\n",
        ),
    ] {
        for options in ["-n", "-kn", "-nj1"] {
            let project = Project::new(
                b"VPATH = src\n.SECONDARY: x y leaf\n\
                   out: x y ; @$(file >>events,out $^ $?):\n\
                   other: y ; @$(file >>events,other $^ $?):\n\
                   x y: leaf ; @$(file >>events,mid=$@ $^ $?):\n\
                   leaf: seed ; @$(file >>events,leaf=$@ $^ $?):\n",
            );
            fs::create_dir(project.0.join("src")).unwrap();
            for (name, clock) in [
                ("out", 20),
                ("other", 12),
                ("seed", 10),
                ("src/leaf", leaf_time),
            ] {
                project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
            }
            let searched_leaf = project.0.join("src/leaf");
            let observed = fs::metadata(&searched_leaf).unwrap().modified().unwrap();

            let result = project
                .command()
                .args([options, "out", "other"])
                .output()
                .unwrap();
            assert_eq!(result.status.code(), Some(0), "{result:?}");
            assert!(result.stderr.is_empty(), "{result:?}");
            assert_eq!(result.stdout, stdout.as_bytes());
            assert_eq!(
                fs::read(project.0.join("events")).unwrap(),
                events.as_bytes()
            );
            assert_eq!(
                fs::metadata(searched_leaf).unwrap().modified().unwrap(),
                observed
            );
            assert!(!project.0.join("leaf").exists());
        }
    }
}

#[test]
fn serial_vpath_secondary_prerequisites_and_recipes_bind_at_their_own_visits() {
    for (options, status, commands, events) in [
        (
            &[][..],
            0,
            "",
            "leaf=leaf Y seed seed\nmid=x X leaf leaf\nmid=y Y leaf leaf\nout x y \n",
        ),
        (&["-q"][..], 1, "", "leaf=leaf Y seed seed\n"),
        (&["-qn"][..], 1, "", "leaf=leaf Y seed seed\n"),
        (&["-nq"][..], 1, "", "leaf=leaf Y seed seed\n"),
        (
            &["-n"][..],
            0,
            ":\n:\n:\n:\n",
            "leaf=leaf Y seed seed\nmid=x X leaf leaf\nmid=y Y leaf leaf\nout x y x y\n",
        ),
    ] {
        for (leaf_time, seed_time, expansion_scope) in [(5, 10, "X"), (25, 30, "Y")] {
            let project = Project::new(
            b"VPATH = src\n.SECONDARY: x y leaf\n.SECONDEXPANSION:\n\
               x: scope = X\n\
               y: scope = Y\n\
               out: x y ; @$(file >>events,out $^ $?):\n\
               x y: leaf ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
               leaf: $$(info expansion $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n",
        );
            fs::create_dir(project.0.join("src")).unwrap();
            for (name, clock) in [("out", 20), ("seed", seed_time), ("src/leaf", leaf_time)] {
                project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
            }

            let result = project.command().args(options).arg("out").output().unwrap();
            assert_eq!(result.status.code(), Some(status), "{result:?}");
            assert!(result.stderr.is_empty(), "{result:?}");
            assert_eq!(
                result.stdout,
                format!("expansion leaf-{expansion_scope}\n{commands}").as_bytes()
            );
            assert_eq!(
                fs::read(project.0.join("events")).unwrap(),
                events.as_bytes()
            );
        }
    }
}

#[test]
fn combining_query_and_dry_run_preserves_a_later_gpath_consumer() {
    for flags in ["-q", "-nq", "-qn"] {
        let project = Project::new(
            b"VPATH = src\nGPATH = src\n.SECONDARY: x y leaf\n\
               out: x y ; @$(file >>events,out $^ $?):\n\
               other: y ; @$(file >>events,other $^ $?):\n\
               x y: leaf ; @$(file >>events,mid=$@ $^ $?):\n\
               leaf: seed ; @$(file >>events,leaf=$@ $^ $?):\n",
        );
        fs::create_dir(project.0.join("src")).unwrap();
        for (name, clock) in [("out", 20), ("other", 12), ("seed", 10), ("src/leaf", 15)] {
            project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
        }
        let leaf = project.0.join("src/leaf");
        let clock = fs::metadata(&leaf).unwrap().modified().unwrap();
        let outcome = project
            .command()
            .args([flags, "out", "other"])
            .output()
            .unwrap();

        assert_eq!(outcome.status.code(), Some(1), "{outcome:?}");
        assert!(outcome.stdout.is_empty(), "{outcome:?}");
        assert!(outcome.stderr.is_empty(), "{outcome:?}");
        assert_eq!(
            fs::read(project.0.join("events")).unwrap(),
            b"mid=y src/leaf src/leaf\n"
        );
        assert_eq!(fs::metadata(leaf).unwrap().modified().unwrap(), clock);
        assert!(!project.0.join("leaf").exists());
    }
}

#[test]
fn serial_touch_uses_searched_secondary_clocks_before_choosing_targets() {
    for (route, input_clock, goals, stdout, created, touched) in [
        (
            "",
            5,
            &["out"][..],
            "touch leaf\ntouch x\ntouch y\ntouch out\n",
            &["leaf", "x", "y"][..],
            "out",
        ),
        (
            "GPATH = src\n",
            15,
            &["out", "other"][..],
            "touch y\ntouch other\n",
            &["y"][..],
            "other",
        ),
    ] {
        for (flags, physical) in [("-qt", true), ("-qnt", false)] {
            let source = format!(
                "VPATH = src\n{route}.SECONDARY: x y leaf\n\
                 out: x y ; @$(file >>events,out $^ $?):\n\
                 other: y ; @$(file >>events,other $^ $?):\n\
                 x y: leaf ; @$(file >>events,mid=$@ $^ $?):\n\
                 leaf: seed ; @$(file >>events,leaf=$@ $^ $?):\n"
            );
            let project = Project::new(source.as_bytes());
            fs::create_dir(project.0.join("src")).unwrap();
            for (name, clock) in [
                ("out", 20),
                ("other", 12),
                ("seed", 10),
                ("src/leaf", input_clock),
            ] {
                project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
            }
            let time = |name| {
                fs::metadata(project.0.join(name))
                    .unwrap()
                    .modified()
                    .unwrap()
            };
            let source_clock = time("src/leaf");
            let output_clock = time(touched);

            let result = project.command().arg(flags).args(goals).output().unwrap();
            assert_eq!(result.status.code(), Some(0), "{result:?}");
            assert!(result.stderr.is_empty(), "{result:?}");
            assert_eq!(result.stdout, stdout.as_bytes());
            assert!(!project.0.join("events").exists());
            assert_eq!(time("src/leaf"), source_clock);
            assert_eq!(time(touched) > output_clock, physical);
            for target in created {
                assert_eq!(project.0.join(target).exists(), physical);
            }
        }
    }
}

#[test]
fn serial_touch_defers_a_named_intermediate_until_its_goal() {
    for mark in [
        ".SECONDARY: x y leaf",
        ".SECONDARY:",
        ".INTERMEDIATE: x y leaf",
    ] {
        for (flags, stdout, physical) in [
            ("-t", "rmake: 'out' is up to date.\ntouch leaf\n", true),
            ("-qt", "touch leaf\n", true),
            ("-nt", "rmake: 'out' is up to date.\ntouch leaf\n", false),
        ] {
            let source = format!(
                "{mark}\n\
                 out: x y ; @$(file >>events,out):\n\
                 x y: leaf ; @$(file >>events,$@):\n\
                 leaf: seed ; @$(file >>events,leaf):\n"
            );
            let project = Project::new(source.as_bytes());
            project.file("out", b"out", 1_600_000_020, 0);
            project.file("seed", b"seed", 1_600_000_010, 0);
            let out = project.0.join("out");
            let original_clock = fs::metadata(&out).unwrap().modified().unwrap();

            let result = project
                .command()
                .args([flags, "out", "leaf"])
                .output()
                .unwrap();
            assert_eq!(result.status.code(), Some(0), "{result:?}");
            assert!(result.stderr.is_empty(), "{result:?}");
            assert_eq!(result.stdout, stdout.as_bytes());
            assert_eq!(
                fs::metadata(out).unwrap().modified().unwrap(),
                original_clock
            );
            assert_eq!(project.0.join("leaf").exists(), physical);
            for path in ["x", "y", "events"] {
                assert!(!project.0.join(path).exists());
            }
        }
    }
}

#[test]
fn a_later_named_secondary_uses_the_last_inspected_recipe_scope() {
    for secondary in [".SECONDARY: x y leaf", ".SECONDARY:"] {
        let source = format!(
            "{secondary}\n.SECONDEXPANSION:\n\
             x: scope = X\n\
             y: scope = Y\n\
             out: x y ; @$(file >>events,out $^ $?):\n\
             x y: leaf ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
             leaf: $$(info expansion $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n"
        );
        for (options, status, stdout) in [
            (
                &[][..],
                0,
                "expansion leaf-X\nrmake: 'out' is up to date.\n",
            ),
            (
                &["-n"][..],
                0,
                "expansion leaf-X\nrmake: 'out' is up to date.\n:\n",
            ),
            (&["-q"][..], 1, "expansion leaf-X\n"),
            (&["-nq"][..], 1, "expansion leaf-X\n"),
            (
                &["-j2", "--jobserver-style=pipe", "-q"][..],
                1,
                "expansion leaf-X\n",
            ),
            (
                &["-j3", "--jobserver-style=fifo", "-nq"][..],
                1,
                "expansion leaf-X\n",
            ),
        ] {
            let project = Project::new(source.as_bytes());
            project.file("out", b"out", 1_600_000_020, 0);
            project.file("seed", b"seed", 1_600_000_010, 0);

            let result = project
                .command()
                .args(options)
                .args(["out", "leaf"])
                .output()
                .unwrap();
            assert_eq!(result.status.code(), Some(status), "{result:?}");
            assert!(result.stderr.is_empty(), "{result:?}");
            assert_eq!(result.stdout, stdout.as_bytes());
            assert_eq!(
                fs::read(project.0.join("events")).unwrap(),
                b"leaf=leaf Y seed seed\n"
            );
            assert!(!project.0.join("x").exists());
            assert!(!project.0.join("y").exists());
        }
    }
}

#[test]
fn parallel_updates_use_tentative_vpath_scope_while_workers_are_idle() {
    for (jobs, style) in [
        ("-j2", "--jobserver-style=pipe"),
        ("-j3", "--jobserver-style=fifo"),
    ] {
        for (options, status, events) in [
            (
                &[][..],
                0,
                "leaf=leaf Y seed seed\nmid=x X leaf leaf\nmid=y Y leaf leaf\nout x y \n",
            ),
            (&["-q"][..], 1, "leaf=leaf Y seed seed\n"),
            (&["-nq"][..], 1, "leaf=leaf Y seed seed\n"),
        ] {
            for (leaf_time, seed_time, expansion_scope) in [(5, 10, "X"), (25, 30, "Y")] {
                let project = Project::new(
                    b"VPATH = src\n.SECONDARY: x y leaf\n.SECONDEXPANSION:\n\
                       x: scope = X\n\
                       y: scope = Y\n\
                       out: x y ; @$(file >>events,out $^ $?):\n\
                       x y: leaf ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
                       leaf: $$(info expansion $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n",
                );
                fs::create_dir(project.0.join("src")).unwrap();
                for (name, clock) in [("out", 20), ("seed", seed_time), ("src/leaf", leaf_time)] {
                    project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
                }
                let old = fs::metadata(project.0.join("src/leaf"))
                    .unwrap()
                    .modified()
                    .unwrap();

                let result = project
                    .command()
                    .args([jobs, style])
                    .args(options)
                    .arg("out")
                    .output()
                    .unwrap();
                assert_eq!(result.status.code(), Some(status), "{result:?}");
                assert!(result.stderr.is_empty(), "{result:?}");
                assert_eq!(
                    result.stdout,
                    format!("expansion leaf-{expansion_scope}\n").as_bytes()
                );
                assert_eq!(
                    fs::read(project.0.join("events")).unwrap(),
                    events.as_bytes()
                );
                assert_eq!(
                    fs::metadata(project.0.join("src/leaf"))
                        .unwrap()
                        .modified()
                        .unwrap(),
                    old
                );
                assert!(!project.0.join("leaf").exists());
            }
        }
    }
}

#[test]
fn explicit_vpath_secondaries_keep_their_scope_with_builtin_rules_enabled() {
    for search in ["VPATH = src", "vpath %.o src", "vpath leaf.o src"] {
        for (options, status, events) in [
            (
                &[][..],
                0,
                "leaf=leaf.o Y seed seed\nmid=x X leaf.o leaf.o\nmid=y Y leaf.o leaf.o\nout x y \n",
            ),
            (
                &["-j2", "--jobserver-style=pipe"][..],
                0,
                "leaf=leaf.o Y seed seed\nmid=x X leaf.o leaf.o\nmid=y Y leaf.o leaf.o\nout x y \n",
            ),
            (
                &["-j3", "--jobserver-style=fifo", "-q"][..],
                1,
                "leaf=leaf.o Y seed seed\n",
            ),
        ] {
            let source = format!(
                "{search}\n.SECONDARY: x y leaf.o\n.SECONDEXPANSION:\n\
                   x: scope = X\n\
                   y: scope = Y\n\
                   out: x y ; @$(file >>events,out $^ $?):\n\
                   x y: leaf.o ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
                   leaf.o: $$(info expanded $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n",
            );
            let project = Project::new(source.as_bytes());
            fs::create_dir(project.0.join("src")).unwrap();
            for (name, clock) in [("out", 20), ("seed", 10), ("src/leaf.o", 5)] {
                project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
            }

            let result = project
                .command_with_builtins()
                .args(options)
                .arg("out")
                .output()
                .unwrap();
            assert_eq!(result.status.code(), Some(status), "{result:?}");
            assert!(result.stderr.is_empty(), "{result:?}");
            assert_eq!(result.stdout, b"expanded leaf.o-X\n");
            assert_eq!(
                fs::read(project.0.join("events")).unwrap(),
                events.as_bytes()
            );
            assert!(!project.0.join("leaf.o").exists());
        }
    }
}

#[test]
fn idle_parallel_vpath_inspection_uses_a_named_secondary_as_a_prerequisite_first() {
    for (jobserver, flags) in [
        ("--jobserver-style=pipe", &["-rR"][..]),
        ("--jobserver-style=fifo", &[][..]),
    ] {
        for (goals, scope, stdout) in [
            (
                ["out", "leaf.o"],
                "Y",
                "expand leaf.o-Y\nrmake: 'leaf.o' is up to date.\n",
            ),
            (["leaf.o", "out"], "GLOBAL", "expand leaf.o-GLOBAL\n"),
        ] {
            let project = Project::new(
                b"VPATH = src\n.SECONDARY: x y leaf.o\n.SECONDEXPANSION:\n\
                   scope := GLOBAL\n\
                   x: scope = X\n\
                   y: scope = Y\n\
                   out: x y ; @$(file >>events,out $^ $?):\n\
                   x y: leaf.o ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
                   leaf.o: $$(info expand $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n",
            );
            fs::create_dir(project.0.join("src")).unwrap();
            for (name, clock) in [("out", 20), ("seed", 30), ("src/leaf.o", 25)] {
                project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
            }

            let result = project
                .command_with_builtins()
                .args(flags)
                .args(["-j2", jobserver])
                .args(goals)
                .output()
                .unwrap();
            assert!(result.status.success(), "{result:?}");
            assert!(result.stderr.is_empty(), "{result:?}");
            assert_eq!(result.stdout, stdout.as_bytes());
            assert_eq!(
                fs::read(project.0.join("events")).unwrap(),
                format!("leaf=leaf.o {scope} seed seed\nmid=x X leaf.o leaf.o\nmid=y Y leaf.o leaf.o\nout x y \n").as_bytes()
            );
            assert!(!project.0.join("leaf.o").exists());
        }
    }
}

#[test]
fn explicit_gpath_secondaries_keep_search_names_with_builtin_rules_enabled() {
    for search in ["VPATH = src", "vpath %.o src", "vpath leaf.o src"] {
        for (options, status, stdout, events) in [
            (
                &[][..],
                0,
                "expand src/leaf.o-X\nrmake: 'out' is up to date.\n",
                "mid=y Y src/leaf.o src/leaf.o\nother y \n",
            ),
            (
                &["-j2", "-q", "--jobserver-style=pipe"][..],
                1,
                "expand src/leaf.o-X\n",
                "mid=y Y src/leaf.o src/leaf.o\n",
            ),
        ] {
            let source = format!(
                "{search}\nGPATH = src\n.SECONDARY: x y leaf.o\n.SECONDEXPANSION:\n\
                   x: scope = X\n\
                   y: scope = Y\n\
                   out: x y ; @$(file >>events,out $^ $?):\n\
                   other: y ; @$(file >>events,other $^ $?):\n\
                   x y: leaf.o ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
                   leaf.o: $$(info expand $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n",
            );
            let project = Project::new(source.as_bytes());
            fs::create_dir(project.0.join("src")).unwrap();
            for (name, clock) in [("out", 20), ("other", 12), ("seed", 10), ("src/leaf.o", 15)] {
                project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
            }

            let result = project
                .command_with_builtins()
                .args(options)
                .args(["out", "other"])
                .output()
                .unwrap();
            assert_eq!(result.status.code(), Some(status), "{result:?}");
            assert!(result.stderr.is_empty(), "{result:?}");
            assert_eq!(result.stdout, stdout.as_bytes());
            assert_eq!(
                fs::read(project.0.join("events")).unwrap(),
                events.as_bytes()
            );
            assert_eq!(
                fs::metadata(project.0.join("src/leaf.o"))
                    .unwrap()
                    .modified()
                    .unwrap(),
                SystemTime::UNIX_EPOCH + Duration::from_secs(1_600_000_015)
            );
            assert!(!project.0.join("leaf.o").exists());
        }
    }
}

#[test]
fn a_later_named_local_secondary_keeps_prerequisite_scope_with_builtins() {
    for (args, status, stdout, touch) in [
        (
            &[][..],
            0,
            "expand leaf.o-X\nrmake: 'out' is up to date.\n",
            false,
        ),
        (
            &["-n"][..],
            0,
            "expand leaf.o-X\nrmake: 'out' is up to date.\n:\n",
            false,
        ),
        (
            &["-q", "-j2", "--jobserver-style=fifo"][..],
            1,
            "expand leaf.o-X\n",
            false,
        ),
        (
            &["-t"][..],
            0,
            "expand leaf.o-X\nrmake: 'out' is up to date.\ntouch leaf.o\n",
            true,
        ),
    ] {
        let project = Project::new(
            b".SECONDARY: x y leaf.o\n.SECONDEXPANSION:\n\
               x: scope = X\n\
               y: scope = Y\n\
               out: x y ; @$(file >>events,out $^ $?):\n\
               x y: leaf.o ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
               leaf.o: $$(info expand $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n",
        );
        project.file("out", b"out", 1_600_000_020, 0);
        project.file("seed", b"seed", 1_600_000_010, 0);

        let result = project
            .command_with_builtins()
            .args(args)
            .args(["out", "leaf.o"])
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(status), "{result:?}");
        assert!(result.stderr.is_empty(), "{result:?}");
        assert_eq!(result.stdout, stdout.as_bytes());
        assert_eq!(project.0.join("leaf.o").exists(), touch);
        if touch {
            assert!(!project.0.join("events").exists());
        } else {
            assert_eq!(
                fs::read(project.0.join("events")).unwrap(),
                b"leaf=leaf.o Y seed seed\n"
            );
        }
    }
}

#[test]
fn a_named_gpath_secondary_inherits_the_later_inspection_scope_with_builtins() {
    for (options, status, stdout) in [
        (&[][..], 0, "rmake: 'out' is up to date.\n"),
        (&["-n"][..], 0, "rmake: 'out' is up to date.\n:\n"),
        (&["-q"][..], 1, ""),
    ] {
        let project = Project::new(
            b"VPATH = src\nGPATH = src\n.SECONDARY: x y leaf.o\n\
               x: scope = X\n\
               y: scope = Y\n\
               out: x y ; @$(file >>events,out $^ $?):\n\
               x y: leaf.o ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
               leaf.o: seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n",
        );
        fs::create_dir(project.0.join("src")).unwrap();
        for (name, clock) in [("out", 20), ("seed", 10), ("src/leaf.o", 5)] {
            project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
        }

        let result = project
            .command_with_builtins()
            .args(options)
            .args(["out", "leaf.o"])
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(status), "{result:?}");
        assert!(result.stderr.is_empty(), "{result:?}");
        assert_eq!(result.stdout, stdout.as_bytes());
        assert_eq!(
            fs::read(project.0.join("events")).unwrap(),
            b"leaf=src/leaf.o Y seed seed\n"
        );
        assert!(!project.0.join("leaf.o").exists());
    }
}

#[test]
fn idle_parallel_gpath_clock_reaches_a_later_goal_with_builtins() {
    for jobserver in ["--jobserver-style=pipe", "--jobserver-style=fifo"] {
        let project = Project::new(
            b"VPATH = src\nGPATH = src\n.SECONDARY: x y leaf.o\n.SECONDEXPANSION:\n\
               x: scope = X\n\
               y: scope = Y\n\
               out: x y ; @$(file >>events,out $^ $?):\n\
               other: y ; @$(file >>events,other $^ $?):\n\
               x y: leaf.o ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
               leaf.o: $$(info expand $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n",
        );
        fs::create_dir(project.0.join("src")).unwrap();
        for (name, clock) in [("out", 20), ("other", 12), ("seed", 10), ("src/leaf.o", 15)] {
            project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
        }

        let result = project
            .command_with_builtins()
            .args(["-j2", jobserver, "out", "other"])
            .output()
            .unwrap();
        assert!(result.status.success(), "{result:?}");
        assert!(result.stderr.is_empty(), "{result:?}");
        assert_eq!(
            result.stdout,
            b"expand src/leaf.o-X\nrmake: 'out' is up to date.\n"
        );
        assert_eq!(
            fs::read(project.0.join("events")).unwrap(),
            b"mid=y Y src/leaf.o src/leaf.o\nother y \n"
        );
    }
}

#[test]
fn a_named_gpath_secondary_rebinds_its_recipe_after_secondary_expansion() {
    for flags in [&[][..], &["-rR"][..]] {
        for (mode, leaf_time, seed_time, status, stdout, events) in [
            (
                &[][..],
                5,
                10,
                0,
                "expand src/leaf.o-X\nrmake: 'out' is up to date.\n",
                "leaf=src/leaf.o Y seed seed\n",
            ),
            (
                &[][..],
                25,
                30,
                0,
                "expand src/leaf.o-X\nrmake: 'src/leaf.o' is up to date.\n",
                "leaf=src/leaf.o X seed seed\nmid=x X src/leaf.o src/leaf.o\nmid=y Y src/leaf.o src/leaf.o\nout x y \n",
            ),
            (
                &["-j2", "--jobserver-style=pipe"][..],
                5,
                10,
                0,
                "expand src/leaf.o-X\nrmake: 'out' is up to date.\n",
                "leaf=src/leaf.o Y seed seed\n",
            ),
            (
                &["-j3", "--jobserver-style=fifo"][..],
                25,
                30,
                0,
                "expand src/leaf.o-X\nrmake: 'src/leaf.o' is up to date.\n",
                "leaf=src/leaf.o X seed seed\nmid=x X src/leaf.o src/leaf.o\nmid=y Y src/leaf.o src/leaf.o\nout x y \n",
            ),
            (
                &["-n"][..],
                5,
                10,
                0,
                "expand src/leaf.o-X\nrmake: 'out' is up to date.\n:\n",
                "leaf=src/leaf.o Y seed seed\n",
            ),
            (
                &["-q"][..],
                5,
                10,
                1,
                "expand src/leaf.o-X\n",
                "leaf=src/leaf.o Y seed seed\n",
            ),
            (
                &["-q"][..],
                25,
                30,
                1,
                "expand src/leaf.o-X\n",
                "leaf=src/leaf.o X seed seed\n",
            ),
            (
                &["-j2", "--jobserver-style=pipe", "-q"][..],
                5,
                10,
                1,
                "expand src/leaf.o-X\n",
                "leaf=src/leaf.o Y seed seed\n",
            ),
            (
                &["-j3", "--jobserver-style=fifo", "-nq"][..],
                5,
                10,
                1,
                "expand src/leaf.o-X\n",
                "leaf=src/leaf.o Y seed seed\n",
            ),
            (
                &["-j3", "--jobserver-style=fifo", "-nq"][..],
                25,
                30,
                1,
                "expand src/leaf.o-X\n",
                "leaf=src/leaf.o X seed seed\n",
            ),
            (
                &["-n"][..],
                25,
                30,
                0,
                "expand src/leaf.o-X\n:\n:\n:\n:\nrmake: 'src/leaf.o' is up to date.\n",
                "leaf=src/leaf.o X seed seed\nmid=x X src/leaf.o src/leaf.o\nmid=y Y src/leaf.o src/leaf.o\nout x y x y\n",
            ),
        ] {
            let project = Project::new(
                b"VPATH = src\nGPATH = src\n.SECONDARY: x y leaf.o\n.SECONDEXPANSION:\n\
                   x: scope = X\n\
                   y: scope = Y\n\
                   out: x y ; @$(file >>events,out $^ $?):\n\
                   x y: leaf.o ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
                   leaf.o: $$(info expand $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n",
            );
            fs::create_dir(project.0.join("src")).unwrap();
            for (name, clock) in [("out", 20), ("seed", seed_time), ("src/leaf.o", leaf_time)] {
                project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
            }

            let result = project
                .command_with_builtins()
                .args(flags)
                .args(mode)
                .args(["out", "leaf.o"])
                .output()
                .unwrap();
            assert_eq!(result.status.code(), Some(status), "{result:?}");
            assert!(result.stderr.is_empty(), "{result:?}");
            assert_eq!(result.stdout, stdout.as_bytes());
            assert_eq!(
                fs::read(project.0.join("events")).unwrap(),
                events.as_bytes()
            );
            assert!(!project.0.join("leaf.o").exists());
        }
    }
}

#[test]
fn a_named_gpath_destination_uses_its_own_scope_until_a_consumer_builds_it() {
    for (args, leaf, seed, status, stdout, events) in [
        (
            &[][..],
            5,
            10,
            0,
            "expand tree/src/leaf.o-GLOBAL\nrmake: 'out' is up to date.\n",
            "leaf=tree/src/leaf.o GLOBAL seed seed\n",
        ),
        (
            &["-j2", "--jobserver-style=pipe"][..],
            5,
            30,
            0,
            "expand tree/src/leaf.o-GLOBAL\nrmake: 'tree/src/leaf.o' is up to date.\n",
            "leaf=tree/src/leaf.o X seed seed\nmid=x X tree/src/leaf.o tree/src/leaf.o\nmid=y Y tree/src/leaf.o tree/src/leaf.o\nout x y \n",
        ),
        (
            &["-rR", "-j2", "--jobserver-style=fifo", "-q"][..],
            25,
            30,
            1,
            "expand tree/src/leaf.o-X\n",
            "leaf=tree/src/leaf.o X seed seed\n",
        ),
    ] {
        let project = Project::new(
            b"GPATH = tree/src tree/alt\nvpath %.o tree/alt tree/src\n\
              .SECONDARY: x y leaf.o\n.SECONDEXPANSION:\nscope := GLOBAL\n\
              x: scope = X\ny: scope = Y\n\
              out: x y ; @$(file >>events,out $^ $?):\n\
              x y: leaf.o ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
              leaf.o: $$(info expand $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n",
        );
        for directory in ["tree/src", "tree/alt"] {
            fs::create_dir_all(project.0.join(directory)).unwrap();
        }
        for (name, clock) in [("out", 20), ("seed", seed), ("tree/src/leaf.o", leaf)] {
            project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
        }
        let result = project
            .command_with_builtins()
            .args(args)
            .args(["out", "tree/src/leaf.o"])
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(status), "{result:?}");
        assert!(result.stderr.is_empty(), "{result:?}");
        assert_eq!(result.stdout, stdout.as_bytes());
        assert_eq!(
            fs::read(project.0.join("events")).unwrap(),
            events.as_bytes()
        );
        assert!(!project.0.join("leaf.o").exists());
    }
}

#[test]
fn a_named_secondary_uses_the_observed_file_even_with_an_unrelated_gpath() {
    let cases = [
        (
            &["-j2", "out", "leaf"][..],
            &["src/leaf"][..],
            0,
            "expand leaf-X\nrmake: 'leaf' is up to date.\n",
            "leaf=leaf Y seed seed\nmid=x X leaf leaf\nmid=y Y leaf leaf\nout x y \n",
        ),
        (
            &["-j2", "out", "leaf"][..],
            &["src/leaf", "leaf"][..],
            0,
            "expand leaf-X\nrmake: 'leaf' is up to date.\n",
            "leaf=leaf Y seed seed\n",
        ),
        (
            &["-rR", "-j1", "leaf", "out"][..],
            &["src/leaf"][..],
            0,
            "expand leaf-GLOBAL\n",
            "leaf=leaf GLOBAL seed seed\nmid=x X leaf leaf\nmid=y Y leaf leaf\nout x y \n",
        ),
        (
            &["-j2", "out", "src/leaf"][..],
            &["src/leaf"][..],
            0,
            "expand src/leaf-GLOBAL\nrmake: 'out' is up to date.\n",
            "leaf=src/leaf GLOBAL seed seed\n",
        ),
        (
            &["-j2", "-q", "out", "src/leaf"][..],
            &["src/leaf"][..],
            1,
            "expand src/leaf-GLOBAL\n",
            "leaf=src/leaf GLOBAL seed seed\n",
        ),
        (
            &["-j2", "out", "leaf"][..],
            &[][..],
            0,
            "expand leaf-X\nrmake: 'out' is up to date.\n",
            "leaf=leaf Y seed seed\n",
        ),
        (
            &["-rR", "-j1", "leaf", "out"][..],
            &[][..],
            0,
            "expand leaf-GLOBAL\nrmake: 'out' is up to date.\n",
            "leaf=leaf GLOBAL seed seed\n",
        ),
    ];
    for search in ["VPATH = alt src", "vpath % src\nGPATH = alt"] {
        let makefile = format!(
            "{search}\n.SECONDARY: x y leaf\n.SECONDEXPANSION:\nscope := GLOBAL\n\
             x: scope = X\ny: scope = Y\n\
             out: x y ; @$(file >>events,out $^ $?):\n\
             x y: leaf ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
             leaf: $$(info expand $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n"
        );
        for (goals, files, code, stdout, events) in cases {
            let project = Project::new(makefile.as_bytes());
            for dir in ["src", "alt"] {
                fs::create_dir(project.0.join(dir)).unwrap();
            }
            project.file("out", b"previous", 1_600_000_020, 0);
            project.file("seed", b"input", 1_600_000_010, 0);
            for name in files {
                project.file(name, b"original", 1_600_000_005, 0);
            }
            let result = project
                .command_with_builtins()
                .arg("--jobserver-style=pipe")
                .args(goals)
                .output()
                .unwrap();
            let context = format!("{search} {goals:?} {files:?} {result:?}");
            assert_eq!(result.status.code(), Some(code), "{context}");
            assert!(result.stderr.is_empty(), "{context}");
            assert_eq!(result.stdout, stdout.as_bytes(), "{context}");
            assert_eq!(
                fs::read(project.0.join("events")).unwrap(),
                events.as_bytes(),
                "{context}"
            );
            for name in ["leaf", "src/leaf"] {
                let path = project.0.join(name);
                if files.contains(&name) {
                    assert_eq!(fs::read(path).unwrap(), b"original", "{context}");
                } else {
                    assert!(!path.exists(), "{context}");
                }
            }
        }
    }
}

#[test]
fn a_second_consumer_visits_the_named_search_destination_after_inspection() {
    for (args, seed, status, stdout, events) in [
        (
            "-j2 -n out src/leaf.o",
            10,
            0,
            "expand src/leaf.o-GLOBAL\nrmake: 'out' is up to date.\n:\n",
            "leaf=src/leaf.o GLOBAL seed seed\n",
        ),
        (
            "out other src/leaf.o",
            10,
            0,
            "expand src/leaf.o-GLOBAL\nrmake: 'out' is up to date.\nrmake: 'src/leaf.o' is up to date.\n",
            "leaf=src/leaf.o Y seed seed\n",
        ),
        (
            "-j2 -n out other src/leaf.o",
            10,
            0,
            "expand src/leaf.o-GLOBAL\nrmake: 'out' is up to date.\n:\n:\n:\nrmake: 'src/leaf.o' is up to date.\n",
            "leaf=src/leaf.o Y seed seed\nmid=y Y src/leaf.o src/leaf.o\nother y y\n",
        ),
        (
            "-rR -j2 -q out other src/leaf.o",
            10,
            1,
            "expand src/leaf.o-GLOBAL\n",
            "leaf=src/leaf.o Y seed seed\n",
        ),
        (
            "-j2 out other src/leaf.o",
            30,
            0,
            "expand src/leaf.o-GLOBAL\nrmake: 'other' is up to date.\nrmake: 'src/leaf.o' is up to date.\n",
            "leaf=src/leaf.o X seed seed\nmid=x X src/leaf.o src/leaf.o\nmid=y Y src/leaf.o src/leaf.o\nout x y \n",
        ),
    ] {
        let project = Project::new(
            b"GPATH = src alt\nvpath %.o alt src\n.SECONDARY: x y leaf.o\n\
              .SECONDEXPANSION:\nscope := GLOBAL\nx: scope = X\ny: scope = Y\n\
              out: x y ; @$(file >>events,out $^ $?):\n\
              other: y ; @$(file >>events,other $^ $?):\n\
              x y: leaf.o ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
              leaf.o: $$(info expand $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n",
        );
        for dir in ["alt", "src"] {
            fs::create_dir(project.0.join(dir)).unwrap();
        }
        for (name, clock) in [
            ("out", 20),
            ("other", 12),
            ("seed", seed),
            ("src/leaf.o", 5),
        ] {
            project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
        }
        let result = project
            .command_with_builtins()
            .arg("--jobserver-style=pipe")
            .args(args.split_ascii_whitespace())
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(status), "{args}: {result:?}");
        assert!(result.stderr.is_empty(), "{args}: {result:?}");
        assert_eq!(result.stdout, stdout.as_bytes(), "{args}");
        assert_eq!(
            fs::read(project.0.join("events")).unwrap(),
            events.as_bytes(),
            "{args}"
        );
        for name in ["leaf.o", "x", "y"] {
            assert!(!project.0.join(name).exists(), "{args}: {name}");
        }
    }
}

#[test]
fn a_named_secondary_uses_the_scope_of_the_consumer_that_needs_it() {
    for (search, args, leaf, seed, status, stdout, events) in [
        (
            "GPATH = src\nvpath %.o alt src",
            "-j2 out other z leaf.o",
            Some(5),
            10,
            0,
            "expand src/leaf.o-X local\nrmake: 'out' is up to date.\nrmake: 'other' is up to date.\nrmake: 'src/leaf.o' is up to date.\n",
            "leaf=src/leaf.o Z local seed seed\nmid=z Z src/leaf.o src/leaf.o\n",
        ),
        (
            "GPATH = src\nvpath %.o alt src",
            "-j2 -q other out leaf.o",
            Some(15),
            10,
            1,
            "expand src/leaf.o-Y local\n",
            "mid=y Y src/leaf.o src/leaf.o\n",
        ),
        (
            "VPATH = src",
            "-j2 -q other out leaf.o",
            Some(15),
            10,
            1,
            "expand leaf.o-Z local\n",
            "mid=y Y src/leaf.o src/leaf.o\n",
        ),
        (
            "VPATH = src\nGPATH = src",
            "-j2 -q leaf.o out",
            None,
            10,
            1,
            "expand leaf.o-GLOBAL local\n",
            "leaf=leaf.o GLOBAL local seed seed\n",
        ),
        (
            "GPATH = src\nvpath %.o alt src",
            "-j2 other z out",
            Some(5),
            10,
            0,
            "expand src/leaf.o-Y local\nrmake: 'other' is up to date.\nrmake: 'out' is up to date.\n",
            "leaf=src/leaf.o Z local seed seed\nmid=z Z src/leaf.o src/leaf.o\n",
        ),
        (
            "GPATH = src\nvpath %.o alt src",
            "-j2 other out y leaf.o",
            Some(15),
            30,
            0,
            "expand src/leaf.o-Y local\nrmake: 'y' is up to date.\nrmake: 'src/leaf.o' is up to date.\n",
            "leaf=src/leaf.o Y local seed seed\nmid=y Y src/leaf.o src/leaf.o\nmid=z Z src/leaf.o src/leaf.o\nother y z \nmid=x X src/leaf.o src/leaf.o\nout x y \n",
        ),
        (
            "VPATH = src",
            "-j2 -q y out other leaf.o",
            Some(15),
            10,
            1,
            "expand leaf.o-Y local\n",
            "mid=y Y src/leaf.o src/leaf.o\n",
        ),
        (
            "",
            "-j2 other z out",
            Some(5),
            10,
            0,
            "expand leaf.o-Y local\nrmake: 'out' is up to date.\n",
            "leaf=leaf.o Z local seed seed\nmid=z Z leaf.o leaf.o\n",
        ),
        (
            "",
            "-j2 -q other z out",
            Some(5),
            10,
            1,
            "expand leaf.o-Y local\n",
            "leaf=leaf.o Z local seed seed\n",
        ),
        (
            "",
            "-j2 -q other out leaf.o",
            Some(15),
            10,
            1,
            "expand leaf.o-Z local\n",
            "mid=y Y leaf.o leaf.o\n",
        ),
        (
            "",
            "-j2 out other z leaf.o",
            None,
            10,
            0,
            "expand leaf.o-X local\nrmake: 'out' is up to date.\nrmake: 'other' is up to date.\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Z local seed seed\nmid=z Z leaf.o leaf.o\n",
        ),
        (
            "",
            "-j2 other z out",
            None,
            10,
            0,
            "expand leaf.o-Y local\nrmake: 'other' is up to date.\nrmake: 'out' is up to date.\n",
            "leaf=leaf.o Z local seed seed\nmid=z Z leaf.o leaf.o\n",
        ),
        (
            "",
            "-q leaf.o out",
            None,
            10,
            1,
            "expand leaf.o-GLOBAL local\n",
            "leaf=leaf.o GLOBAL local seed seed\n",
        ),
        (
            "",
            "-j2 -W seed out other leaf.o",
            Some(5),
            10,
            0,
            "expand leaf.o-X local\nrmake: 'other' is up to date.\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Y local seed seed\nmid=x X leaf.o leaf.o\nmid=y Y leaf.o leaf.o\nout x y \n",
        ),
        (
            "",
            "-j2 -W unrelated other z out",
            Some(5),
            10,
            0,
            "expand leaf.o-Y local\nrmake: 'out' is up to date.\n",
            "leaf=leaf.o Z local seed seed\nmid=z Z leaf.o leaf.o\n",
        ),
        (
            "",
            "-q -B out other leaf.o",
            Some(5),
            10,
            1,
            "expand leaf.o-X local\n",
            "leaf=leaf.o Y local seed seed\n",
        ),
        (
            "",
            "-j2 -o y other z out",
            Some(15),
            30,
            0,
            "expand leaf.o-Z local\nrmake: 'z' is up to date.\nrmake: 'out' is up to date.\n",
            "leaf=leaf.o Z local seed seed\nmid=z Z leaf.o leaf.o\nother y z \n",
        ),
        (
            "",
            "-j2 -o y out other",
            Some(5),
            10,
            0,
            "expand leaf.o-X local\nrmake: 'other' is up to date.\n",
            "leaf=leaf.o Y local seed seed\n",
        ),
        (
            "",
            "-j2 -n -W y out other leaf.o",
            None,
            10,
            0,
            "expand leaf.o-X local\n:\n:\n:\n:\n:\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o X local seed seed\nmid=x X leaf.o leaf.o\nout x y x y\nmid=z Z leaf.o leaf.o\nother y z y z\n",
        ),
        (
            "",
            "-j2 -W y other z out",
            Some(5),
            10,
            0,
            "expand leaf.o-Z local\nrmake: 'z' is up to date.\n",
            "leaf=leaf.o Y local seed seed\nmid=z Z leaf.o leaf.o\nother y z y\nmid=x X leaf.o leaf.o\nout x y y\n",
        ),
        (
            "",
            "-j2 -o leaf.o other out y leaf.o",
            Some(5),
            10,
            0,
            "expand leaf.o-Y local\nrmake: 'other' is up to date.\nrmake: 'out' is up to date.\nrmake: 'leaf.o' is up to date.\n",
            "mid=y Y leaf.o leaf.o\n",
        ),
        (
            "",
            "-j2 -q -W leaf.o other out y leaf.o",
            Some(5),
            10,
            1,
            "expand leaf.o-Y local\n",
            "mid=y Y leaf.o leaf.o\nmid=x X leaf.o leaf.o\n",
        ),
    ] {
        let source = format!(
            "{search}\n.SECONDARY: x y z leaf.o\n.SECONDEXPANSION:\n\
             scope := GLOBAL\nx: scope = X\ny: scope = Y\nz: scope = Z\n\
             leaf.o: scope += local\n\
             out: x .WAIT y ; @$(file >>events,out $^ $?):\n\
             other: y .WAIT z ; @$(file >>events,other $^ $?):\n\
             x y z: leaf.o ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
             leaf.o: $$(info expand $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n"
        );
        let project = Project::new(source.as_bytes());
        for dir in ["alt", "src"] {
            fs::create_dir(project.0.join(dir)).unwrap();
        }
        for (name, clock) in [("out", 20), ("other", 12), ("seed", seed)] {
            project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
        }
        let path = if search.is_empty() {
            "leaf.o"
        } else {
            "src/leaf.o"
        };
        if let Some(clock) = leaf {
            project.file(path, b"source", 1_600_000_000 + clock, 0);
        }
        let result = project
            .command_with_builtins()
            .arg("--jobserver-style=pipe")
            .args(args.split_ascii_whitespace())
            .output()
            .unwrap();
        let context = format!("{args} with {search}, leaf {leaf:?}, seed {seed}");
        assert_eq!(result.status.code(), Some(status), "{context}: {result:?}");
        assert!(result.stderr.is_empty(), "{context}: {result:?}");
        assert_eq!(result.stdout, stdout.as_bytes(), "{context}");
        assert_eq!(
            fs::read(project.0.join("events")).unwrap(),
            events.as_bytes(),
            "{context}"
        );
        for name in ["leaf.o", "src/leaf.o", "x", "y", "z"] {
            assert_eq!(
                project.0.join(name).exists(),
                name == path && leaf.is_some(),
                "{context}: {name}"
            );
        }
    }
}

const INFERRED_SECONDARY_CLIENTS: &[u8] = br#".SECONDARY: x y z leaf.o
.SECONDEXPANSION:
scope := GLOBAL
x: scope = X
y: scope = Y
z: scope = Z

out: x .WAIT y ; @$(file >>events,out $^ $?):
other: y .WAIT z ; @$(file >>events,other $^ $?):
x y z: leaf.o ; @$(file >>events,mid=$@ $(scope) $^ $?):
%.o: $$(info expand $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):
"#;

#[test]
fn inferred_secondaries_use_the_updating_parent_without_repeating_expansion() {
    // The same existing leaf can be inspected under x and updated under
    // y or z. Visiting y as a goal first also changes the next age check.
    for (args, has_y, seed, leaf, status, stdout, events) in [
        (
            "-j2 out other z leaf.o",
            false,
            10,
            Some(5),
            0,
            "expand leaf.o-X\nrmake: 'out' is up to date.\nrmake: 'other' is up to date.\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Z seed seed\nmid=z Z leaf.o leaf.o\n",
        ),
        (
            "-j2 -kq out other leaf.o",
            false,
            10,
            Some(5),
            1,
            "expand leaf.o-X\n",
            "leaf=leaf.o Z seed seed\n",
        ),
        (
            "-j2 out other z leaf.o",
            true,
            30,
            Some(15),
            0,
            "expand leaf.o-X\nrmake: 'z' is up to date.\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Y seed seed\nmid=y Y leaf.o leaf.o\nmid=x X leaf.o leaf.o\nout x y \nmid=z Z leaf.o leaf.o\nother y z y\n",
        ),
        (
            "-j2 y out other leaf.o",
            false,
            30,
            Some(15),
            0,
            "expand leaf.o-Y\nrmake: 'out' is up to date.\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Y seed seed\nmid=y Y leaf.o leaf.o\nmid=z Z leaf.o leaf.o\nother y z \n",
        ),
        (
            "-j1 other z out",
            false,
            30,
            Some(15),
            0,
            "expand leaf.o-Y\nrmake: 'z' is up to date.\n",
            "leaf=leaf.o Y seed seed\nmid=y Y leaf.o leaf.o\nmid=z Z leaf.o leaf.o\nother y z \nmid=x X leaf.o leaf.o\nout x y \n",
        ),
        (
            "-j2 -n other z out",
            false,
            10,
            Some(5),
            0,
            "expand leaf.o-Y\nrmake: 'other' is up to date.\n:\n:\n:\n:\n:\n",
            "leaf=leaf.o Z seed seed\nmid=z Z leaf.o leaf.o\nmid=x X leaf.o leaf.o\nmid=y Y leaf.o leaf.o\nout x y x y\n",
        ),
        // -W may apply to the selected input, another goal, or an
        // unrelated name. A completed leaf keeps its own timestamp.
        (
            "-j2 -W seed y out other leaf.o",
            false,
            10,
            Some(5),
            0,
            "expand leaf.o-Y\nrmake: 'out' is up to date.\nrmake: 'other' is up to date.\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Y seed seed\nmid=y Y leaf.o leaf.o\n",
        ),
        (
            "-j1 -W unrelated out other leaf.o",
            true,
            10,
            Some(5),
            0,
            "expand leaf.o-X\nrmake: 'out' is up to date.\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Z seed seed\nmid=z Z leaf.o leaf.o\nother y z y\n",
        ),
        (
            "-j2 -kq -W unrelated out other leaf.o",
            true,
            10,
            Some(5),
            1,
            "expand leaf.o-X\n",
            "leaf=leaf.o Z seed seed\n",
        ),
        (
            "-j2 -W seed -W other out other leaf.o",
            true,
            10,
            Some(5),
            0,
            "expand leaf.o-X\nrmake: 'other' is up to date.\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Y seed seed\nmid=y Y leaf.o \nmid=x X leaf.o leaf.o\nout x y \n",
        ),
        (
            "-W seed -j2 out other leaf.o",
            true,
            10,
            None,
            0,
            "expand leaf.o-X\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Y seed seed\nmid=y Y leaf.o \nmid=x X leaf.o leaf.o\nout x y \nmid=z Z leaf.o leaf.o\nother y z y\n",
        ),
        // -B forces the update, but the first inspection still does
        // not choose the recipe scope of a later updating parent.
        (
            "-j2 -B out other leaf.o",
            true,
            10,
            Some(5),
            0,
            "expand leaf.o-X\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Y seed seed\nmid=y Y leaf.o leaf.o\nmid=x X leaf.o leaf.o\nout x y x y\nmid=z Z leaf.o leaf.o\nother y z y z\n",
        ),
        (
            "-j1 -B out other leaf.o",
            true,
            10,
            Some(15),
            0,
            "expand leaf.o-X\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Y seed seed\nmid=y Y leaf.o leaf.o\nmid=x X leaf.o leaf.o\nout x y x y\nmid=z Z leaf.o leaf.o\nother y z y z\n",
        ),
        (
            "-B -j2 -n out other leaf.o",
            true,
            10,
            None,
            0,
            "expand leaf.o-X\n:\n:\n:\n:\n:\n:\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Y seed seed\nmid=y Y leaf.o leaf.o\nmid=x X leaf.o leaf.o\nout x y x y\nmid=z Z leaf.o leaf.o\nother y z y z\n",
        ),
        (
            "-B -j2 -kq out other leaf.o",
            true,
            10,
            None,
            1,
            "expand leaf.o-X\n",
            "leaf=leaf.o Y seed seed\n",
        ),
        // A missing leaf can stay absent after a successful recipe.
        // Its inputs still participate in later freshness checks.
        (
            "-j2 out other leaf.o",
            false,
            10,
            None,
            0,
            "expand leaf.o-X\nrmake: 'out' is up to date.\nrmake: 'other' is up to date.\n",
            "leaf=leaf.o Z seed seed\n",
        ),
        (
            "-j2 out other",
            false,
            16,
            None,
            0,
            "expand leaf.o-X\nrmake: 'out' is up to date.\n",
            "leaf=leaf.o Y seed seed\nmid=y Y leaf.o leaf.o\nmid=z Z leaf.o leaf.o\nother y z \n",
        ),
        (
            "-j1 other out leaf.o",
            true,
            10,
            None,
            0,
            "expand leaf.o-Y\nrmake: 'out' is up to date.\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Z seed seed\nmid=z Z leaf.o leaf.o\nother y z y\n",
        ),
        (
            "-j2 out other leaf.o",
            true,
            30,
            None,
            0,
            "expand leaf.o-X\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Y seed seed\nmid=y Y leaf.o \nmid=x X leaf.o leaf.o\nout x y \nmid=z Z leaf.o leaf.o\nother y z y\n",
        ),
        (
            "-j2 -n other z out",
            false,
            10,
            None,
            0,
            "expand leaf.o-Y\nrmake: 'other' is up to date.\n:\n:\n:\n:\n:\n",
            "leaf=leaf.o Z seed seed\nmid=z Z leaf.o leaf.o\nmid=x X leaf.o leaf.o\nmid=y Y leaf.o leaf.o\nout x y x y\n",
        ),
        (
            "-j2 -kq out other leaf.o",
            false,
            10,
            None,
            1,
            "expand leaf.o-X\n",
            "leaf=leaf.o Z seed seed\n",
        ),
        (
            "-j2 leaf.o out other",
            false,
            10,
            None,
            0,
            "expand leaf.o-GLOBAL\nrmake: 'out' is up to date.\nrmake: 'other' is up to date.\n",
            "leaf=leaf.o GLOBAL seed seed\n",
        ),
    ] {
        let project = Project::new(INFERRED_SECONDARY_CLIENTS);
        for (name, age) in [("out", 20), ("other", 12), ("seed", seed)] {
            project.file(name, name.as_bytes(), 1_600_000_000 + age, 0);
        }
        if let Some(age) = leaf {
            project.file("leaf.o", b"leaf.o", 1_600_000_000 + age, 0);
        }
        if has_y {
            project.file("y", b"y", 1_600_000_014, 0);
        }
        let result = project
            .command()
            .arg("--jobserver-style=pipe")
            .args(args.split_ascii_whitespace())
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(status), "{args}: {result:?}");
        assert!(result.stderr.is_empty(), "{args}: {result:?}");
        assert_eq!(result.stdout, stdout.as_bytes(), "{args} {seed} {has_y}");
        assert_eq!(
            fs::read(project.0.join("events")).unwrap(),
            events.as_bytes(),
            "{args} {seed} {has_y}"
        );
        let path = project.0.join("leaf.o");
        if leaf.is_some() {
            assert_eq!(fs::read(path).unwrap(), b"leaf.o");
        } else {
            assert!(!path.exists(), "{args} {seed} {has_y}");
        }
        assert_eq!(project.0.join("y").exists(), has_y);
        assert!(!project.0.join("x").exists());
        assert!(!project.0.join("z").exists());
    }
}

#[test]
fn requested_inferred_intermediate_keeps_its_file_and_uses_the_updating_scope() {
    let source = std::str::from_utf8(INFERRED_SECONDARY_CLIENTS)
        .unwrap()
        .replace(".SECONDARY:", ".INTERMEDIATE:");
    for (flags, present, has_y, status, stdout, events) in [
        // The first inspection expands the rule under x. With -W on
        // its input, y supplies the recipe scope and still compares
        // the untouched leaf's own timestamp.
        (
            "-j2 -W seed",
            true,
            true,
            0,
            "expand leaf.o-X\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Y seed seed\nmid=y Y leaf.o \nmid=x X leaf.o leaf.o\nout x y \nmid=z Z leaf.o leaf.o\nother y z y\n",
        ),
        (
            "-j2 -kq -W seed",
            true,
            true,
            1,
            "expand leaf.o-X\n",
            "leaf=leaf.o Y seed seed\n",
        ),
        (
            "-j2 -kq -W unrelated",
            true,
            true,
            1,
            "expand leaf.o-X\n",
            "leaf=leaf.o Z seed seed\n",
        ),
        // An assumption on the file itself, or an old parent, still
        // affects which recipe is needed.
        (
            "-j2 -kq -W leaf.o",
            true,
            true,
            1,
            "expand leaf.o-X\n",
            "mid=y Y leaf.o leaf.o\nmid=x X leaf.o leaf.o\nmid=z Z leaf.o leaf.o\n",
        ),
        (
            "-j2 -kq -o y -W seed",
            true,
            true,
            1,
            "expand leaf.o-X\n",
            "leaf=leaf.o X seed seed\n",
        ),
        (
            "-j2",
            false,
            false,
            0,
            "expand leaf.o-X\nrmake: 'out' is up to date.\nrmake: 'other' is up to date.\n",
            "leaf=leaf.o Z seed seed\n",
        ),
        (
            "-j1",
            true,
            false,
            0,
            "expand leaf.o-X\nrmake: 'out' is up to date.\nrmake: 'other' is up to date.\n",
            "leaf=leaf.o Z seed seed\n",
        ),
        (
            "-j2 -n",
            true,
            false,
            0,
            "expand leaf.o-X\nrmake: 'out' is up to date.\nrmake: 'other' is up to date.\n:\n",
            "leaf=leaf.o Z seed seed\n",
        ),
        (
            "-j2 -kq",
            false,
            false,
            1,
            "expand leaf.o-X\n",
            "leaf=leaf.o Z seed seed\n",
        ),
        (
            "-j2 -B",
            true,
            true,
            0,
            "expand leaf.o-X\nrmake: 'leaf.o' is up to date.\n",
            "leaf=leaf.o Y seed seed\nmid=y Y leaf.o leaf.o\nmid=x X leaf.o leaf.o\nout x y x y\nmid=z Z leaf.o leaf.o\nother y z y z\n",
        ),
        (
            "-j2 -o seed",
            true,
            true,
            0,
            "expand leaf.o-X\nrmake: 'out' is up to date.\nrmake: 'leaf.o' is up to date.\n",
            "mid=z Z leaf.o leaf.o\nother y z y\n",
        ),
    ] {
        let project = Project::new(source.as_bytes());
        for (name, age) in [("out", 20), ("other", 12), ("seed", 10)] {
            project.file(name, name.as_bytes(), 1_600_000_000 + age, 0);
        }
        if present {
            project.file("leaf.o", b"original", 1_600_000_005, 0);
        }
        if has_y {
            project.file("y", b"y", 1_600_000_014, 0);
        }
        let result = project
            .command()
            .arg("--jobserver-style=pipe")
            .args(flags.split_ascii_whitespace())
            .args(["out", "other", "leaf.o"])
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(status), "{flags}: {result:?}");
        assert!(result.stderr.is_empty(), "{flags}: {result:?}");
        assert_eq!(result.stdout, stdout.as_bytes(), "{flags}");
        assert_eq!(
            fs::read(project.0.join("events")).unwrap(),
            events.as_bytes(),
            "{flags}"
        );
        let leaf = project.0.join("leaf.o");
        if present {
            assert_eq!(fs::read(leaf).unwrap(), b"original");
        } else {
            assert!(!leaf.exists(), "{flags}");
        }
        assert_eq!(project.0.join("y").exists(), has_y);
        assert!(!project.0.join("x").exists());
        assert!(!project.0.join("z").exists());
    }
}

#[test]
fn requested_secondary_without_a_recipe_compares_inputs_before_running_consumers() {
    let (clients, _) = std::str::from_utf8(INFERRED_SECONDARY_CLIENTS)
        .unwrap()
        .split_once("\n%.o:")
        .unwrap();
    const CURRENT: &str = "rmake: 'out' is up to date.\nrmake: 'other' is up to date.\nrmake: Nothing to be done for 'leaf.o'.\n";
    for (args, inputs, seed, stdout, events) in [
        ("-j1", "seed", 10, CURRENT, None),
        ("-j2", "seed", 10, CURRENT, None),
        ("-j2 -W unrelated", "seed", 10, CURRENT, None),
        ("-j2 -t", "seed", 10, CURRENT, None),
        ("-j2 -n", "| seed", 30, CURRENT, None),
        ("-j2 -kq", "seed", 10, "", None),
        ("-j2 -kq", "", 30, "", None),
        (
            "-j2",
            "$$(info expanded $$(scope)) seed",
            15,
            "expanded X\nrmake: 'out' is up to date.\nrmake: Nothing to be done for 'leaf.o'.\n",
            Some("mid=y Y leaf.o leaf.o\nmid=z Z leaf.o leaf.o\nother y z \n"),
        ),
        (
            "-j2",
            "seed",
            30,
            "rmake: Nothing to be done for 'leaf.o'.\n",
            Some(
                "mid=x X leaf.o leaf.o\nmid=y Y leaf.o leaf.o\nout x y \nmid=z Z leaf.o leaf.o\nother y z \n",
            ),
        ),
    ] {
        let source = format!("{clients}\nleaf.o: {inputs}\n");
        let project = Project::new(source.as_bytes());
        for (name, age) in [("out", 20), ("other", 12), ("seed", seed)] {
            project.file(name, name.as_bytes(), 1_600_000_000 + age, 0);
        }
        let result = project
            .command()
            .arg("--jobserver-style=pipe")
            .args(args.split_ascii_whitespace())
            .args(["out", "other", "leaf.o"])
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(0), "{args} {inputs}: {result:?}");
        assert!(result.stderr.is_empty(), "{args} {inputs}: {result:?}");
        assert_eq!(result.stdout, stdout.as_bytes(), "{args} {inputs} {seed}");
        let log = project.0.join("events");
        if let Some(events) = events {
            assert_eq!(fs::read(log).unwrap(), events.as_bytes(), "{args} {seed}");
        } else {
            assert!(!log.exists(), "{args} {inputs} {seed}");
        }
        for path in ["leaf.o", "x", "y", "z"] {
            assert!(!project.0.join(path).exists(), "{args} {inputs} {path}");
        }
    }
}

#[test]
fn unrelated_assumed_clock_does_not_repeat_a_failed_secondary_search() {
    let project = Project::new(INFERRED_SECONDARY_CLIENTS);
    project.file("out", b"out", 1_600_000_020, 0);
    project.file("other", b"other", 1_600_000_012, 0);
    let result = project
        .command()
        .args([
            "--jobserver-style=pipe",
            "-j2",
            "-W",
            "unrelated",
            "y",
            "out",
            "other",
            "leaf.o",
        ])
        .output()
        .unwrap();
    assert_eq!(result.status.code(), Some(2));
    assert_eq!(result.stdout, b"expand leaf.o-Y\nexpand leaf.o-Y\n");
    assert_eq!(
        result.stderr,
        b"rmake: *** No rule to make target 'leaf.o', needed by 'y'.  Stop.\n"
    );
    assert!(!project.0.join("events").exists());
    assert!(!project.0.join("leaf.o").exists());
}

#[test]
fn missing_secondary_without_an_applicable_pattern_keeps_its_diagnostic_parent() {
    let source = std::str::from_utf8(INFERRED_SECONDARY_CLIENTS).unwrap();
    let (base, _) = source.split_once("%.o:").unwrap();
    for suffix in ["", "%.other: seed ; @:\n"] {
        let project = Project::new(format!("{base}{suffix}").as_bytes());
        for (name, age) in [("out", 20), ("other", 12), ("seed", 10)] {
            project.file(name, name.as_bytes(), 1_600_000_000 + age, 0);
        }
        let result = project
            .command()
            .args([
                "--jobserver-style=pipe",
                "-j2",
                "-kq",
                "out",
                "leaf.o",
                "other",
            ])
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty(), "{result:?}");
        assert_eq!(
            result.stderr,
            b"rmake: *** No rule to make target 'leaf.o', needed by 'y'.\n"
        );
        assert!(!project.0.join("events").exists());
        assert!(!project.0.join("leaf.o").exists());
    }
}

#[test]
fn explicit_intermediates_inherit_the_updating_scope_and_keep_requested_files() {
    let source = br#".INTERMEDIATE: x y z leaf.o
.SECONDEXPANSION:
scope := GLOBAL
x: scope = X
y: scope = Y
z: scope = Z

out: x .WAIT y ; @$(file >>events,out $^ $?):
other: y .WAIT z ; @$(file >>events,other $^ $?):
x y z: leaf.o ; @$(file >>events,mid=$@ $(scope) $^ $?)$(file >$@,middle):
leaf.o: $$(info expand $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?)$(file >$@,leaf):
"#;
    for (args, status, stdout, events, keep_z) in [
        (
            "-j2 other z out",
            0,
            "expand leaf.o-Y\nrmake: 'z' is up to date.\nrm y x\n",
            "leaf=leaf.o Z seed seed\nmid=y Y leaf.o leaf.o\nmid=z Z leaf.o leaf.o\nother y z y z\nmid=x X leaf.o leaf.o\nout x y x y\n",
            true,
        ),
        (
            "-j2 -W y other z out",
            0,
            "expand leaf.o-Z\nrmake: 'z' is up to date.\nrm x\n",
            "leaf=leaf.o Y seed seed\nmid=z Z leaf.o leaf.o\nother y z y z\nmid=x X leaf.o leaf.o\nout x y x y\n",
            true,
        ),
        (
            "-j2 -q other z out",
            1,
            "expand leaf.o-Y\n",
            "leaf=leaf.o Z seed seed\n",
            false,
        ),
        (
            "-j2 out other",
            0,
            "expand leaf.o-X\nrm y z x\n",
            "leaf=leaf.o Y seed seed\nmid=x X leaf.o leaf.o\nmid=y Y leaf.o leaf.o\nout x y x y\nmid=z Z leaf.o leaf.o\nother y z y z\n",
            false,
        ),
    ] {
        let project = Project::new(source);
        for (name, clock) in [("out", 20), ("other", 12), ("seed", 10), ("leaf.o", 5)] {
            project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
        }
        let result = project
            .command_with_builtins()
            .arg("--jobserver-style=pipe")
            .args(args.split_ascii_whitespace())
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(status), "{args}: {result:?}");
        assert!(result.stderr.is_empty(), "{args}: {result:?}");
        assert_eq!(result.stdout, stdout.as_bytes(), "{args}");
        assert_eq!(
            fs::read(project.0.join("events")).unwrap(),
            events.as_bytes(),
            "{args}"
        );
        assert_eq!(
            fs::read(project.0.join("leaf.o")).unwrap(),
            b"leaf\n",
            "{args}"
        );
        for name in ["x", "y"] {
            assert!(!project.0.join(name).exists(), "{args}: {name}");
        }
        assert_eq!(project.0.join("z").exists(), keep_z, "{args}");
        if keep_z {
            assert_eq!(
                fs::read(project.0.join("z")).unwrap(),
                b"middle\n",
                "{args}"
            );
        }
    }
}

#[test]
fn touching_a_local_secondary_updates_its_clock_for_the_next_consumer() {
    for (rule, expected) in [
        (
            "leaf.o",
            "expand leaf.o-Y\ntouch leaf.o\ntouch y\ntouch z\ntouch other\nrmake: 'z' is up to date.\ntouch x\ntouch out\n",
        ),
        (
            "%.o",
            "expand leaf.o-Y\nrmake: 'other' is up to date.\ntouch leaf.o\ntouch z\ntouch x\ntouch y\ntouch out\n",
        ),
    ] {
        let source = format!(
            ".SECONDARY: x y z leaf.o\n.SECONDEXPANSION:\n\
             x: scope = X\ny: scope = Y\nz: scope = Z\n\
             out: x .WAIT y ; @:\nother: y .WAIT z ; @:\n\
             x y z: leaf.o ; @:\n\
             {rule}: $$(info expand $$@-$$(scope)) seed ; @:\n"
        );
        let project = Project::new(source.as_bytes());
        for (name, clock) in [("out", 20), ("other", 12), ("seed", 10), ("leaf.o", 5)] {
            project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
        }
        let result = project
            .command_with_builtins()
            .args([
                "--jobserver-style=pipe",
                "-rR",
                "-j2",
                "-t",
                "other",
                "z",
                "out",
            ])
            .output()
            .unwrap();
        assert!(result.status.success(), "{rule}: {result:?}");
        assert!(result.stderr.is_empty(), "{rule}: {result:?}");
        assert_eq!(result.stdout, expected.as_bytes(), "{rule}");
        for name in ["x", "y", "z"] {
            assert!(project.0.join(name).is_file(), "{rule}: {name}");
        }
    }
}

#[test]
fn touch_uses_the_winning_path_before_selecting_the_secondary_scope() {
    for (goal, leaf, stdout, touched) in [
        (
            "leaf.o",
            5,
            "expand src/leaf.o-X\nrmake: 'out' is up to date.\ntouch src/leaf.o\n",
            false,
        ),
        (
            "src/leaf.o",
            25,
            "expand src/leaf.o-X\ntouch x\ntouch y\ntouch out\nrmake: 'src/leaf.o' is up to date.\n",
            true,
        ),
    ] {
        let project = Project::new(
            b"GPATH = src alt\nvpath %.o alt src\n.SECONDARY: x y leaf.o\n\
              .SECONDEXPANSION:\nscope := GLOBAL\nx: scope = X\ny: scope = Y\n\
              out: x y ; @false\nx y: leaf.o ; @false\n\
              leaf.o: $$(info expand $$@-$$(scope)) seed ; @false\n",
        );
        for dir in ["alt", "src"] {
            fs::create_dir(project.0.join(dir)).unwrap();
        }
        for (name, clock) in [("out", 20), ("seed", 10), ("src/leaf.o", leaf)] {
            project.file(name, b"prior", 1_600_000_000 + clock, 0);
        }
        let result = project
            .command_with_builtins()
            .args(["-t", "out", goal])
            .output()
            .unwrap();
        assert!(result.status.success(), "{goal}: {result:?}");
        assert!(result.stderr.is_empty(), "{goal}: {result:?}");
        assert_eq!(result.stdout, stdout.as_bytes(), "{goal}");
        for name in ["x", "y"] {
            assert_eq!(project.0.join(name).exists(), touched, "{goal}: {name}");
        }
        for (name, clock, expected) in [("out", 20, touched), ("src/leaf.o", leaf, !touched)] {
            let path = project.0.join(name);
            assert_eq!(fs::read(&path).unwrap(), b"prior");
            assert_eq!(
                fs::metadata(path).unwrap().mtime() > (1_600_000_000 + clock) as i64,
                expected
            );
        }
        assert!(!project.0.join("leaf.o").exists());
    }
}

#[test]
fn an_explicit_secondary_uses_the_first_matching_selective_vpath_directory() {
    for search in ["vpath %.o alt src", "vpath %.o alt\nvpath %.o src"] {
        for (first_exists, stdout, events) in [
            (
                false,
                "expand leaf.o-X\n",
                "leaf=leaf.o Y seed seed\nmid=x X leaf.o leaf.o\nmid=y Y leaf.o leaf.o\nout x y \nother y \n",
            ),
            (
                true,
                "expand leaf.o-Y\n",
                "mid=x X alt/leaf.o alt/leaf.o\nmid=y Y alt/leaf.o alt/leaf.o\nout x y \nother y \n",
            ),
        ] {
            let source = format!(
                "{search}\n.SECONDARY: x y leaf.o\n.SECONDEXPANSION:\n\
                 x: scope = X\n\
                 y: scope = Y\n\
                 out: x y ; @$(file >>events,out $^ $?):\n\
                 other: y ; @$(file >>events,other $^ $?):\n\
                 x y: leaf.o ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
                 leaf.o: $$(info expand $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n"
            );
            let project = Project::new(source.as_bytes());
            fs::create_dir(project.0.join("src")).unwrap();
            fs::create_dir(project.0.join("alt")).unwrap();
            for (name, clock) in [("out", 20), ("other", 12), ("seed", 10), ("src/leaf.o", 5)] {
                project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
            }
            if first_exists {
                project.file("alt/leaf.o", b"alt", 1_600_000_026, 0);
            }

            let result = project
                .command_with_builtins()
                .args(["out", "other"])
                .output()
                .unwrap();
            assert!(result.status.success(), "{result:?}");
            assert!(result.stderr.is_empty(), "{result:?}");
            assert_eq!(result.stdout, stdout.as_bytes());
            assert_eq!(
                fs::read(project.0.join("events")).unwrap(),
                events.as_bytes()
            );
            assert!(!project.0.join("leaf.o").exists());
        }
    }
}

#[test]
fn an_explicit_secondary_retains_the_selected_ordered_search_path() {
    let fallback = (
        15,
        None,
        "expand src/leaf.o-X\nrmake: 'out' is up to date.\n",
        "mid=y Y src/leaf.o src/leaf.o\nother y \n",
    );
    let first_match = (
        5,
        Some(26),
        "expand alt/leaf.o-X\n",
        "mid=x X alt/leaf.o alt/leaf.o\nmid=y Y alt/leaf.o alt/leaf.o\nout x y \nother y \n",
    );
    for search in ["vpath %.o alt src", "vpath %.o alt\nvpath %.o src"] {
        for (retained, (source_clock, alternate_clock, stdout, events)) in [
            ("src", fallback),
            ("alt", first_match),
            ("src alt", first_match),
            ("alt src", fallback),
        ] {
            let source = format!(
                "{search}\nGPATH = {retained}\n.SECONDARY: x y leaf.o\n.SECONDEXPANSION:\n\
                 x: scope = X\n\
                 y: scope = Y\n\
                 out: x y ; @$(file >>events,out $^ $?):\n\
                 other: y ; @$(file >>events,other $^ $?):\n\
                 x y: leaf.o ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
                 leaf.o: $$(info expand $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n"
            );
            let project = Project::new(source.as_bytes());
            fs::create_dir(project.0.join("src")).unwrap();
            fs::create_dir(project.0.join("alt")).unwrap();
            for (name, clock) in [
                ("out", 20),
                ("other", 12),
                ("seed", 10),
                ("src/leaf.o", source_clock),
            ] {
                project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
            }
            if let Some(clock) = alternate_clock {
                project.file("alt/leaf.o", b"alt", 1_600_000_000 + clock, 0);
            }

            let result = project
                .command_with_builtins()
                .args(["out", "other"])
                .output()
                .unwrap();
            assert!(result.status.success(), "{result:?}");
            assert!(result.stderr.is_empty(), "{result:?}");
            assert_eq!(result.stdout, stdout.as_bytes());
            assert_eq!(
                fs::read(project.0.join("events")).unwrap(),
                events.as_bytes()
            );
            assert!(!project.0.join("leaf.o").exists());
        }
    }
}

#[test]
fn an_explicit_secondary_searches_selective_routes_before_global_fallback() {
    let fallback = (
        &[("fallback/leaf.o", 15)][..],
        "expand leaf.o-X\nrmake: 'out' is up to date.\n",
        "mid=y Y fallback/leaf.o fallback/leaf.o\nother y \n",
    );
    let first_match = (
        &[
            ("src/leaf.o", 5),
            ("alt/leaf.o", 26),
            ("fallback/leaf.o", 38),
        ][..],
        "expand leaf.o-Y\n",
        "mid=x X alt/leaf.o alt/leaf.o\nmid=y Y alt/leaf.o alt/leaf.o\nout x y \nother y \n",
    );
    let retained_selective = (
        &[("src/leaf.o", 15), ("fallback/leaf.o", 38)][..],
        "expand src/leaf.o-X\nrmake: 'out' is up to date.\n",
        "mid=y Y src/leaf.o src/leaf.o\nother y \n",
    );
    let retained_fallback = (
        fallback.0,
        "expand fallback/leaf.o-X\nrmake: 'out' is up to date.\n",
        "mid=y Y fallback/leaf.o fallback/leaf.o\nother y \n",
    );
    let retained_first = (
        first_match.0,
        "expand alt/leaf.o-X\n",
        "mid=x X alt/leaf.o alt/leaf.o\nmid=y Y alt/leaf.o alt/leaf.o\nout x y \nother y \n",
    );
    let nested_selective = (
        &[("tree/src/leaf.o", 5), ("tree/alt/leaf.o", 26)][..],
        "expand leaf.o-Y\n",
        "mid=x X tree/alt/leaf.o tree/alt/leaf.o\nmid=y Y tree/alt/leaf.o tree/alt/leaf.o\nout x y \nother y \n",
    );
    let nested_global_retained = (
        &[("tree/src/leaf.o", 15)][..],
        "expand tree/src/leaf.o-X\nrmake: 'out' is up to date.\n",
        "mid=y Y tree/src/leaf.o tree/src/leaf.o\nother y \n",
    );
    for (search, (files, stdout, events)) in [
        ("vpath %.o alt src\nVPATH = fallback", first_match),
        ("vpath %.o alt src\nVPATH = fallback", fallback),
        ("vpath %.unused alt src\nVPATH = fallback", fallback),
        ("vpath leaf.unused alt src\nVPATH = fallback", fallback),
        ("VPATH = alt src fallback", first_match),
        (
            "vpath %.unused other\nVPATH = alt src fallback",
            first_match,
        ),
        ("VPATH = spare alt fallback", fallback),
        ("vpath %.o tree/alt tree/src", nested_selective),
        (
            "VPATH = tree/alt tree/src\nGPATH = tree/src tree/alt",
            nested_global_retained,
        ),
        ("VPATH = alt src fallback\nGPATH = src", retained_selective),
        (
            "vpath %.unused other\nVPATH = alt src fallback\nGPATH = src alt",
            retained_first,
        ),
        (
            "vpath %.o alt src\nVPATH = fallback\nGPATH = src",
            retained_selective,
        ),
        (
            "vpath %.o alt src\nVPATH = fallback\nGPATH = fallback",
            retained_fallback,
        ),
        (
            "vpath %.o alt src\nVPATH = fallback\nGPATH = src fallback",
            retained_fallback,
        ),
    ] {
        let source = format!(
            "{search}\n.SECONDARY: x y leaf.o\n.SECONDEXPANSION:\n\
              x: scope = X\n\
              y: scope = Y\n\
              out: x y ; @$(file >>events,out $^ $?):\n\
              other: y ; @$(file >>events,other $^ $?):\n\
              x y: leaf.o ; @$(file >>events,mid=$@ $(scope) $^ $?):\n\
              leaf.o: $$(info expand $$@-$$(scope)) seed ; @$(file >>events,leaf=$@ $(scope) $^ $?):\n"
        );
        let project = Project::new(source.as_bytes());
        for directory in ["src", "alt", "fallback", "tree/alt", "tree/src"] {
            fs::create_dir_all(project.0.join(directory)).unwrap();
        }
        for (name, clock) in [("out", 20), ("other", 12), ("seed", 10)]
            .into_iter()
            .chain(files.iter().copied())
        {
            project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
        }

        let result = project
            .command_with_builtins()
            .args(["out", "other"])
            .output()
            .unwrap();
        assert!(result.status.success(), "{result:?}");
        assert!(result.stderr.is_empty(), "{result:?}");
        assert_eq!(result.stdout, stdout.as_bytes());
        assert_eq!(
            fs::read(project.0.join("events")).unwrap(),
            events.as_bytes()
        );
        assert!(!project.0.join("leaf.o").exists());
    }
}

#[test]
fn a_completed_named_secondary_keeps_its_expansion_on_a_later_check() {
    for (command, seed_time, rebuilt) in [
        (":", 10, false),
        (":", 30, true),
        ("printf saved >leaf", 10, true),
    ] {
        let source = format!(
            ".SECONDARY: x y leaf\n.SECONDEXPANSION:\n\
             out: x y ; @$(file >>events,out):\n\
             x y: leaf ; @$(file >>events,$@):\n\
             leaf: $$(info expanded-$$@) seed ; @$(file >>events,leaf){command}\n"
        );
        let project = Project::new(source.as_bytes());
        project.file("out", b"out", 1_600_000_020, 0);
        project.file("seed", b"seed", 1_600_000_000 + seed_time, 0);

        let result = project.command().args(["leaf", "out"]).output().unwrap();
        assert_eq!(result.status.code(), Some(0), "{result:?}");
        assert!(result.stderr.is_empty(), "{result:?}");
        if rebuilt {
            assert_eq!(result.stdout, b"expanded-leaf\n");
            assert_eq!(
                fs::read(project.0.join("events")).unwrap(),
                b"leaf\nx\ny\nout\n"
            );
        } else {
            assert_eq!(
                result.stdout,
                b"expanded-leaf\nrmake: 'out' is up to date.\n"
            );
            assert_eq!(fs::read(project.0.join("events")).unwrap(), b"leaf\n");
        }
    }
}

#[test]
fn parallel_searched_secondaries_settle_before_their_consumers() {
    for (route, first_clock, leaf, first_goal) in [
        ("VPATH = src\n", 20, "leaf", None),
        ("VPATH = src\nGPATH = src\n", 16, "src/leaf", None),
        ("VPATH = src\nGPATH = src\n", 16, "src/leaf", Some("leaf")),
    ] {
        let makefile = format!(
            "{route}.SECONDARY: x y leaf\n\
             out: x y ; @$(file >>events,out $^ $?):\n\
             other: y ; @$(file >>events,other $^ $?):\n\
             x y: leaf ; @$(file >>events,mid=$@ $^ $?):\n\
             leaf: seed ; @$(file >>events,leaf=$@ $^ $?):\n"
        );
        let expected = format!(
            "leaf={leaf} seed seed\nmid=x {leaf} {leaf}\nmid=y {leaf} {leaf}\nout x y \nother y \n"
        );
        for args in [
            ["-j2", "--jobserver-style=pipe"],
            ["-j3", "--jobserver-style=fifo"],
        ] {
            let project = Project::new(makefile.as_bytes());
            fs::create_dir(project.0.join("src")).unwrap();
            for (name, clock) in [
                ("out", first_clock),
                ("other", 12),
                ("src/leaf", 15),
                ("seed", 17),
            ] {
                project.file(name, name.as_bytes(), 1_600_000_000 + clock, 0);
            }
            let result = project
                .command()
                .args(args)
                .args(first_goal)
                .args(["out", "other"])
                .output()
                .unwrap();
            assert_eq!(result.status.code(), Some(0), "{result:?}");
            assert!(
                result.stdout.is_empty() && result.stderr.is_empty(),
                "{result:?}"
            );
            assert_eq!(
                fs::read(project.0.join("events")).unwrap(),
                expected.as_bytes()
            );
            assert_eq!(fs::read(project.0.join("src/leaf")).unwrap(), b"src/leaf");
            assert!(!project.0.join("leaf").exists());
        }
    }
}

#[test]
fn repeated_intermediate_inputs_prune_the_original_record_during_inspection() {
    for (search, name) in [
        ("VPATH = src", "leaf"),
        ("VPATH = src\nGPATH = src", "src/leaf"),
    ] {
        let project = Project::new(
            format!(
                "{search}\n\
                 .SECONDARY: middle\n\
                 app: middle ; @:\n\
                 middle: leaf leaf ; @printf '%s' '$+' > middle\n"
            )
            .as_bytes(),
        );
        fs::create_dir(project.0.join("src")).unwrap();
        project.file("src/leaf", b"source", 2, 0);
        let output = project
            .command()
            .args(["--debug=v", "-o", "src/leaf", "app"])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        let (inspection, build) = stdout
            .split_once(" Considering target file 'middle'.")
            .unwrap_or_else(|| panic!("{stdout}"));
        assert!(
            inspection.ends_with(&format!("  Pruning file '{name}'.\n")),
            "{stdout}"
        );
        assert!(
            build.contains(
                "  File 'src/leaf' was considered already.\n  Pruning file 'src/leaf'.\n"
            ),
            "{stdout}"
        );
        assert_eq!(
            fs::read(project.0.join("middle")).unwrap(),
            b"src/leaf src/leaf"
        );
    }
}

#[test]
fn directory_invalidation_follows_goal_consideration_but_precedes_a_normal_input() {
    for search in ["VPATH = src", "vpath % src", "VPATH = src\nGPATH = src"] {
        let makefile = format!(
            "{search}\n\
             first: seed ; @printf '%s' '$<' > first\n\
             second: ; @printf done > second\n\
             .PHONY: final\n\
             final: leaf ; @printf '%s' '$<' > log\n"
        );
        let project = Project::new(makefile.as_bytes());
        fs::create_dir(project.0.join("src")).unwrap();
        project.file("src/seed", b"seed", 1, 0);
        project.file("src/leaf", b"leaf", 2, 0);
        let output = project
            .command()
            .args(["--debug=v", "first", "second", "final"])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(stdout.contains(
            "Considering target file 'second'.\nDirectory src cache invalidated (count 1 != command 2)\n File 'second' does not exist."
        ), "{stdout}");
        let leaf = if search.contains("GPATH") {
            "src/leaf"
        } else {
            "leaf"
        };
        assert!(stdout.contains(&format!(
            "Directory src cache invalidated (count 2 != command 3)\n Considering target file '{leaf}'."
        )), "{stdout}");
        assert_eq!(fs::read(project.0.join("first")).unwrap(), b"src/seed");
        assert_eq!(fs::read(project.0.join("log")).unwrap(), b"src/leaf");
    }
}

#[test]
fn completed_secondary_without_an_output_uses_its_inputs_for_freshness() {
    for (first, seed, stamp, output, expected) in [
        ("x.o", 4, 1, "", "original"),
        ("x.o", 8, 1, "", "|x.o stamp"),
        ("x.o", 4, 7, "", "stamp|x.o stamp"),
        ("app", 8, 1, "", "|x.o stamp"),
        ("app", 8, 1, "; touch -d @3 src/x.o", "x.o|x.o stamp"),
    ] {
        let makefile = format!(
            "VPATH = src\n.SECONDARY: x.o\n\
             app: x.o stamp ; @printf '%s|%s' '$?' '$^' > app\n\
             x.o: seed ; @printf updated >> log{output}\n"
        );
        let project = Project::new(makefile.as_bytes());
        fs::create_dir(project.0.join("src")).unwrap();
        project.file("src/seed", b"", seed, 0);
        project.file("stamp", b"", stamp, 0);
        project.file("app", b"original", 5, 0);
        let next = if first == "app" { "x.o" } else { "app" };
        let result = project
            .command()
            .args(["--debug=v", "--trace", first, next])
            .output()
            .unwrap();
        assert!(
            result.status.success() && result.stderr.is_empty(),
            "{result:?}"
        );
        let stdout = String::from_utf8(result.stdout).unwrap();
        assert_eq!(
            stdout.contains("Prerequisite 'x.o' of target 'app' does not exist."),
            output.is_empty(),
            "{stdout}"
        );
        assert_eq!(fs::read_to_string(project.0.join("app")).unwrap(), expected);
        assert_eq!(fs::read(project.0.join("log")).unwrap(), b"updated");
        assert!(!project.0.join("x.o").exists());
        assert_eq!(project.0.join("src/x.o").exists(), !output.is_empty());
    }
}

#[test]
fn discovered_recipe_outputs_keep_their_change_and_completed_search_visit() {
    for (policy, search, first, expected, pruned) in [
        ("", "", "app", "x.o stamp|x.o stamp", "x.o"),
        (
            "",
            "GPATH = src",
            "app",
            "src/x.o stamp|src/x.o stamp",
            "src/x.o",
        ),
        (
            ".SECONDARY: x.o",
            "GPATH = src",
            "x.o",
            "|src/x.o stamp",
            "src/seed",
        ),
    ] {
        let makefile = format!(
            "VPATH = src\n{search}\n{policy}\n\
             app: x.o stamp ; @printf '%s|%s' '$?' '$^' > app\n\
             x.o: seed ; @printf '%s' '$<' > src/x.o; touch -d @3 src/x.o\n"
        );
        let project = Project::new(makefile.as_bytes());
        fs::create_dir(project.0.join("src")).unwrap();
        project.file("src/seed", b"", 8, 0);
        project.file("app", b"original", 5, 0);
        project.file("stamp", b"", if policy.is_empty() { 7 } else { 1 }, 0);
        let next = if first == "app" { "x.o" } else { "app" };
        let result = project
            .command()
            .args(["--debug=v", "--trace", first, next])
            .output()
            .unwrap();
        assert!(
            result.status.success() && result.stderr.is_empty(),
            "{result:?}"
        );
        let stdout = String::from_utf8(result.stdout).unwrap();
        assert!(
            stdout.contains(&format!("Pruning file '{pruned}'.")),
            "{stdout}"
        );
        assert_eq!(fs::read_to_string(project.0.join("app")).unwrap(), expected);
        assert_eq!(fs::read(project.0.join("src/x.o")).unwrap(), b"src/seed");
        assert!(!project.0.join("x.o").exists());
    }
}

#[test]
fn phony_secondary_inputs_force_a_rebuild_without_a_second_change() {
    for (secondary, stamp, expected) in [
        (".SECONDARY: prepare", 1, "|prepare stamp"),
        (".SECONDARY: prepare", 7, "stamp|prepare stamp"),
        ("", 1, "prepare|prepare stamp"),
        ("", 7, "prepare stamp|prepare stamp"),
    ] {
        let makefile = format!(
            ".PHONY: prepare\n{secondary}\n\
             app: prepare stamp ; @printf '%s|%s' '$?' '$^' > app\n\
             prepare: ; @printf once >> log\n"
        );
        let project = Project::new(makefile.as_bytes());
        project.file("app", b"original", 5, 0);
        project.file("stamp", b"", stamp, 0);
        let output = project
            .command()
            .args(["--debug=v", "--trace", "app"])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert_eq!(
            stdout.contains("File 'prepare' was considered already."),
            !secondary.is_empty(),
            "{stdout}"
        );
        assert_eq!(fs::read_to_string(project.0.join("app")).unwrap(), expected);
        assert_eq!(fs::read(project.0.join("log")).unwrap(), b"once");
    }
}

#[test]
fn built_in_rules_preserve_completed_implicit_input_visits_and_freshness() {
    let project = Project::new(
        b"all: x.a | x.b ; @printf rebuilt > all\n\
          %.a %.b &: %.src ; @printf peer > x.b; touch -d @6 x.a x.b\n",
    );
    project.file("x.src", b"source", 3, 0);
    project.file("x.a", b"first", 4, 0);
    project.file("all", b"current", 5, 0);
    let output = Command::new(env!("CARGO_BIN_EXE_rmake"))
        .current_dir(&project.0)
        .env_clear()
        .env("PATH", "/usr/bin:/bin")
        .env("LC_ALL", "C")
        .env("HOME", &project.0)
        .args(["--debug=v", "all"])
        .output()
        .unwrap();
    assert!(output.status.success(), "{output:?}");
    assert!(output.stderr.is_empty(), "{output:?}");
    let stdout = String::from_utf8(output.stdout).unwrap();
    assert_eq!(
        stdout
            .matches("File 'x.src' was considered already.")
            .count(),
        1,
        "{stdout}"
    );
    assert!(!stdout.contains("Pruning file 'x.src'."), "{stdout}");
    assert_eq!(fs::read(project.0.join("x.b")).unwrap(), b"peer");
    assert_eq!(fs::read(project.0.join("all")).unwrap(), b"current");
}

#[test]
fn verbose_group_owner_reports_the_input_age_from_its_last_scan() {
    for (targets, age) in [("all other &", "older"), ("all other", "newer")] {
        let makefile = format!(
            "{targets}: input stamp ; @printf all > all; printf peer > other\n\
             input: source ; @printf updated > input; touch -d @3 input\n"
        );
        let project = Project::new(makefile.as_bytes());
        project.file("input", b"original", 2, 0);
        project.file("source", b"", 4, 0);
        project.file("all", b"", 5, 0);
        project.file("other", b"", 5, 0);
        project.file("stamp", b"", 7, 0);
        let output = project
            .command()
            .args(["--debug=v", "all"])
            .output()
            .unwrap();
        assert!(output.status.success(), "{output:?}");
        assert!(output.stderr.is_empty(), "{output:?}");
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(
            stdout.contains(&format!(
                " Prerequisite 'input' is {age} than target 'all'.\n"
            )),
            "{stdout}"
        );
        assert_eq!(fs::read(project.0.join("input")).unwrap(), b"updated");
    }
}

#[test]
fn declared_stem_input_refreshes_the_directory_before_implicit_search_accepts_it() {
    let project = Project::new(
        b"all: marker x.b ; @:\n\
          marker: ; @echo first\n\
          x.src: ;\n\
          %.b: %.src ; @echo next $<\n",
    );
    project.file("x.src", b"source", 3, 0);
    let output = project
        .command()
        .args(["--debug=v,i", "-p", "all"])
        .output()
        .unwrap();
    assert!(output.status.success(), "{output:?}");
    assert!(output.stderr.is_empty(), "{output:?}");
    let stdout = String::from_utf8(output.stdout).unwrap();
    assert!(stdout.contains(
        "Directory . cache invalidated (count 1 != command 2)\n   Trying implicit prerequisite 'x.src'.\n   'x.src' ought to exist.\n"
    ), "{stdout}");
    assert!(
        stdout.contains("# No files, no impossibilities in 1 directories.\n"),
        "{stdout}"
    );
    assert!(stdout.contains("next x.src\n"), "{stdout}");
}

#[test]
fn verbose_parallel_recipes_revisit_goals_after_the_last_line() {
    for target in ["all", "middle"] {
        let mut makefile = if target == "all" {
            String::new()
        } else {
            "all: middle ; @:\n".to_owned()
        };
        makefile.push_str(&format!(
            "{target}:\n\t@/bin/true\n\t@$(MAKE) -C src -f Build.mk compile\n\t@printf outer > result\n"
        ));
        let project = Project::new(makefile.as_bytes());
        fs::create_dir(project.0.join("src")).unwrap();
        fs::write(
            project.0.join("src/Build.mk"),
            b"compile:\n\t@/bin/true\n\t@printf compiled > object\n",
        )
        .unwrap();
        let output = project
            .command()
            .args(["-j2", "--jobserver-style=pipe", "--debug=v", "all"])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(!stdout.contains("Still updating file"), "{stdout}");
        for name in [target, "compile"] {
            assert_eq!(
                stdout
                    .matches(&format!("Considering target file '{name}'."))
                    .count(),
                2,
                "{stdout}"
            );
            assert!(
                stdout.contains(&format!("File '{name}' was considered already.")),
                "{stdout}"
            );
        }
        assert_eq!(fs::read(project.0.join("result")).unwrap(), b"outer");
        assert_eq!(fs::read(project.0.join("src/object")).unwrap(), b"compiled");
    }
}

#[test]
fn verbose_parallel_forced_commands_revisit_the_goal_after_the_recipe_finishes() {
    for mode in ["-n", "-t"] {
        let project = Project::new(
            b"all: step stamp ; +@printf '%s' '$?' > all\n\
              step: seed\n\
              \t+@printf forced > step; touch -d @3 step\n\
              \t@printf skipped > skipped\n\
              \t@$(MAKE) -f Child.mk update\n",
        );
        project.file("Child.mk", b"update: ; +@printf child > result\n", 1, 0);
        project.file("step", b"initial", 2, 0);
        project.file("seed", b"", 4, 0);
        project.file("all", b"", 5, 0);
        project.file("stamp", b"", 6, 0);
        let output = project
            .command()
            .args(["-j2", "--jobserver-style=pipe", mode, "--debug=v", "all"])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(!stdout.contains("Still updating file"), "{stdout}");
        assert_eq!(
            stdout.matches("Considering target file 'step'.").count(),
            2,
            "{stdout}"
        );
        assert_eq!(fs::read(project.0.join("step")).unwrap(), b"forced");
        assert_eq!(fs::read(project.0.join("result")).unwrap(), b"child");
        assert_eq!(fs::read(project.0.join("all")).unwrap(), b"step stamp");
        assert!(!project.0.join("skipped").exists());
    }
}

#[test]
fn order_only_prerequisite_does_not_invalidate_existing_target() {
    let project = Project::new(b"output: | directory\n\t@printf wrong > output\n");
    project.file("output", b"retained", 1000, 0);
    project.file("directory", b"", 2000, 0);
    assert!(project.run(&[]).status.success());
    assert_eq!(fs::read(project.0.join("output")).unwrap(), b"retained");
}

#[test]
fn recipe_less_database_goal_distinguishes_freshness_from_an_update() {
    // A newer input alone leaves the existing recipe-less target current.
    // Compare it with unchanged clocks, actual edits, and absent or explicit recipes.
    let cases = [
        ("target: source\n", 1, Some(0), None, "-p", true),
        ("target: source\n", 1, Some(0), None, "-qp", true),
        ("target: source\n", 1, Some(0), None, "-np", true),
        ("target: source\n", 1, Some(0), None, "-tp", true),
        ("target: source\n", 0, Some(1), None, "-Bp", true),
        ("target: source\n", 1, Some(0), None, "-Bp", false),
        ("target: source\n", 0, Some(0), None, "-p", true),
        ("target: source\n", 1, None, None, "-p", false),
        ("target: source ;\n", 1, Some(0), None, "-p", false),
        (
            ".NOTINTERMEDIATE: target\ntarget: source\n",
            1,
            Some(0),
            None,
            "-p",
            false,
        ),
        ("target: source\n", 1, Some(0), Some(1), "-p", true),
        ("target: source\n", 1, Some(0), Some(3), "-p", false),
    ];
    let base = 1_600_000_000;
    let secondary = "#  File is secondary (prerequisite of .SECONDARY).";
    for (rule, source, target, rebuild, mode, expect_secondary) in cases {
        let recipe = rebuild.map_or_else(String::new, |seconds| {
            format!(
                "source: trigger ; @printf refreshed > source; touch -d @{} source\n",
                base + seconds
            )
        });
        let project = Project::new(format!("{rule}{recipe}").as_bytes());
        project.file("source", b"", base + source, 0);
        if let Some(seconds) = target {
            project.file("target", b"unchanged", base + seconds, 0);
        }
        if rebuild.is_some() {
            project.file("trigger", b"", base + 2, 0);
        }
        let output = project.command().args([mode, "target"]).output().unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        let stdout = String::from_utf8(output.stdout).unwrap();
        let (notice, _) = stdout.split_once("# GNU Make").unwrap();
        let expect_notice = if mode == "-qp" || rebuild.is_some() {
            ""
        } else if rule.contains(';') {
            "rmake: 'target' is up to date.\n"
        } else {
            "rmake: Nothing to be done for 'target'.\n"
        };
        assert_eq!(notice, expect_notice);
        let (_, files) = stdout.split_once("\n# Files\n").unwrap();
        let (_, record) = files.split_once("\ntarget: source\n").unwrap();
        let (metadata, _) = record.split_once("\n\n").unwrap();
        assert_eq!(
            metadata.lines().any(|line| line == secondary),
            expect_secondary,
            "{rule} source={source} target={target:?} rebuild={rebuild:?}: {metadata}"
        );
        let source_path = project.0.join("source");
        let source_content = if rebuild.is_some() {
            b"refreshed".as_slice()
        } else {
            b""
        };
        assert_eq!(fs::read(&source_path).unwrap(), source_content);
        assert_eq!(
            fs::metadata(source_path).unwrap().mtime(),
            (base + rebuild.unwrap_or(source)) as i64
        );
        let target_path = project.0.join("target");
        if let Some(seconds) = target {
            assert_eq!(fs::read(&target_path).unwrap(), b"unchanged");
            assert_eq!(
                fs::metadata(target_path).unwrap().mtime(),
                (base + seconds) as i64
            );
        } else {
            assert!(!target_path.exists());
        }
    }
}

#[test]
fn recipe_less_database_goal_uses_effective_symlink_time() {
    let base = 1_600_000_000;
    let secondary = "#  File is secondary (prerequisite of .SECONDARY).";
    for (payload_after, expect_secondary) in [(2, true), (5, false)] {
        let project = Project::new(
            format!(
                "target: source\nsource: trigger ; @touch -d @{} payload\n",
                base + payload_after
            )
            .as_bytes(),
        );
        project.file("target", b"retained", base, 0);
        project.file("payload", b"payload", base + 1, 0);
        project.file("trigger", b"", base + 4, 0);
        let link = project.0.join("source");
        std::os::unix::fs::symlink("payload", &link).unwrap();
        let set_link_time = Command::new("touch")
            .current_dir(&project.0)
            .args(["-h", "-d", "@1600000003", "source"])
            .output()
            .unwrap();
        assert!(set_link_time.status.success(), "{:?}", set_link_time.stderr);

        let output = project.command().args(["-Lp", "target"]).output().unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        let stdout = String::from_utf8(output.stdout).unwrap();
        let (_, files) = stdout.split_once("\n# Files\n").unwrap();
        let (_, record) = files.split_once("\ntarget: source\n").unwrap();
        let (metadata, _) = record.split_once("\n\n").unwrap();
        assert_eq!(
            metadata.lines().any(|line| line == secondary),
            expect_secondary
        );
        assert_eq!(fs::read_link(&link).unwrap(), PathBuf::from("payload"));
        assert_eq!(
            fs::symlink_metadata(&link).unwrap().mtime(),
            (base + 3) as i64
        );
        assert_eq!(
            fs::metadata(link).unwrap().mtime(),
            (base + payload_after) as i64
        );
        assert_eq!(fs::read(project.0.join("target")).unwrap(), b"retained");
        assert_eq!(
            fs::metadata(project.0.join("target")).unwrap().mtime(),
            base as i64
        );
    }
}

#[test]
fn recipe_less_database_goal_observes_hidden_prerequisite_changes() {
    let base = 1_600_000_000;
    let secondary = "#  File is secondary (prerequisite of .SECONDARY).";
    for (update, after, expect_secondary) in [
        ("touch -d @1600000002 hidden", Some(2), true),
        ("touch -d @1600000005 hidden", Some(5), false),
        ("rm hidden", None, false),
    ] {
        let project = Project::new(
            format!(
                "target: .EXTRA_PREREQS := hidden\ntarget: source\nhidden: trigger ; @{update}\n"
            )
            .as_bytes(),
        );
        project.file("target", b"retained", base, 0);
        project.file("source", b"", base + 1, 0);
        project.file("hidden", b"hidden input", base + 2, 0);
        project.file("trigger", b"", base + 4, 0);

        let output = project.command().args(["-p", "target"]).output().unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        let stdout = String::from_utf8(output.stdout).unwrap();
        let (_, files) = stdout.split_once("\n# Files\n").unwrap();
        let (_, record) = files.split_once("\ntarget: source hidden\n").unwrap();
        let (metadata, _) = record.split_once("\n\n").unwrap();
        assert_eq!(
            metadata.lines().any(|line| line == secondary),
            expect_secondary,
            "{update}: {metadata}"
        );
        let hidden = project.0.join("hidden");
        if let Some(seconds) = after {
            assert_eq!(
                fs::metadata(hidden).unwrap().mtime(),
                (base + seconds) as i64
            );
        } else {
            assert!(!hidden.exists());
        }
        assert_eq!(fs::read(project.0.join("target")).unwrap(), b"retained");
    }
}

#[test]
fn database_records_the_named_grouped_include_touch_before_restart() {
    const OLD: u64 = 1_600_000_000;
    const NEW_CLOCK: &str = "#  Last modified 2514-05-30 01:53:03.107374182";
    for jobs in ["-j1", "-j"] {
        for named in [false, true] {
            let project = Project::new(
                b".DEFAULT_GOAL := all\n\
                  include generated.mk\n\
                  ifeq ($(MAKE_RESTARTS),)\n\
                  generated.mk peer &: input ; @$(file >generated.mk,mark := rebuilt)$(file >effects,$@):\n\
                  endif\n\
                  .PHONY: all\n\
                  all: ; @:\n",
            );
            project.file("generated.mk", b"mark := original\n", OLD, 0);
            project.file("peer", b"peer bytes\0\n", OLD, 0);
            project.file("input", b"input\n", OLD + 100, 0);
            let include = project.0.join("generated.mk");
            let peer = project.0.join("peer");
            let initial_include = fs::metadata(&include).unwrap();
            let initial_peer = fs::metadata(&peer).unwrap();
            let goal = if named { "generated.mk" } else { "all" };
            let output = project
                .command()
                .env("TZ", "UTC0")
                .args([jobs, "-p", "-t", goal])
                .output()
                .unwrap();
            assert!(
                output.status.success(),
                "{jobs} {goal}: {:?}",
                output.stderr
            );
            assert!(
                output.stderr.is_empty(),
                "{jobs} {goal}: {:?}",
                output.stderr
            );
            let stdout = String::from_utf8(output.stdout).unwrap();
            let clocks: Vec<_> = stdout
                .split("\n# Files\n")
                .skip(1)
                .filter_map(|dump| {
                    dump.lines()
                        .skip_while(|line| !line.starts_with("generated.mk:"))
                        .take_while(|line| !line.is_empty())
                        .find(|line| line.starts_with("#  Last modified "))
                })
                .collect();
            let [before_restart, after_restart] = clocks.as_slice() else {
                panic!("{jobs} {goal}: expected an include clock in each dump: {clocks:?}");
            };
            assert_eq!(*before_restart == NEW_CLOCK, named, "{jobs} {goal}");
            assert_ne!(*after_restart, NEW_CLOCK, "{jobs} {goal}");
            assert_eq!(fs::read(&peer).unwrap(), b"peer bytes\0\n");
            let settled_peer = fs::metadata(&peer).unwrap();
            assert_eq!(settled_peer.ino(), initial_peer.ino());
            assert_eq!(settled_peer.mtime(), initial_peer.mtime());
            assert_eq!(settled_peer.mode(), initial_peer.mode());
            let settled_include = fs::metadata(&include).unwrap();
            assert!(settled_include.mtime() > initial_include.mtime());
            if named {
                assert!(stdout.lines().any(|line| line == "touch generated.mk"));
                assert!(!project.0.join("effects").exists());
                assert_eq!(fs::read(&include).unwrap(), b"mark := original\n");
                assert_eq!(settled_include.ino(), initial_include.ino());
                assert_eq!(settled_include.mode(), initial_include.mode());
            } else {
                assert_eq!(fs::read(&include).unwrap(), b"mark := rebuilt\n");
                assert_eq!(
                    fs::read(project.0.join("effects")).unwrap(),
                    b"generated.mk\n"
                );
            }
        }
    }
}

#[test]
fn database_records_touches_of_two_named_grouped_includes() {
    const OLD: u64 = 1_600_000_000;
    const NEW_CLOCK: &str = "#  Last modified 2514-05-30 01:53:03.107374182";
    let includes = [
        ("generated.mk", b"a := original\n"),
        ("peer.mk", b"b := original\n"),
    ];
    for jobs in ["-j1", "-j"] {
        let project = Project::new(
            b".DEFAULT_GOAL := all\n\
              include generated.mk peer.mk\n\
              ifeq ($(MAKE_RESTARTS),)\n\
              generated.mk peer.mk &: input ; @$(file >effects,$@):\n\
              endif\n\
              all: ; @:\n",
        );
        project.file("input", b"input\n", OLD + 100, 0);
        let initial = includes.map(|(name, bytes)| {
            project.file(name, bytes, OLD, 0);
            fs::metadata(project.0.join(name)).unwrap()
        });
        let output = project
            .command()
            .env("TZ", "UTC0")
            .args([jobs, "-p", "-t", "generated.mk", "peer.mk"])
            .output()
            .unwrap();
        assert!(output.status.success(), "{jobs}: {:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{jobs}: {:?}", output.stderr);
        let stdout = String::from_utf8(output.stdout).unwrap();
        let dumps: Vec<_> = stdout.split("\n# Files\n").skip(1).collect();
        let [before_restart, after_restart] = dumps.as_slice() else {
            panic!("{jobs}: expected two database dumps");
        };
        for ((name, bytes), metadata) in includes.into_iter().zip(initial) {
            assert!(stdout.lines().any(|line| line == format!("touch {name}")));
            let header = format!("{name}:");
            for (dump, logical) in [(*before_restart, true), (*after_restart, false)] {
                let clock = dump
                    .lines()
                    .skip_while(|line| !line.starts_with(&header))
                    .take_while(|line| !line.is_empty())
                    .find(|line| line.starts_with("#  Last modified "))
                    .unwrap();
                assert_eq!(clock == NEW_CLOCK, logical, "{jobs} {name}");
            }
            let path = project.0.join(name);
            assert_eq!(fs::read(&path).unwrap(), bytes);
            let settled = fs::metadata(path).unwrap();
            assert_eq!(settled.ino(), metadata.ino());
            assert_eq!(settled.mode(), metadata.mode());
            assert!(settled.mtime() > metadata.mtime());
        }
        assert!(!project.0.join("effects").exists());
    }
}

#[test]
fn database_records_inferred_children_of_grouped_targets() {
    for (inputs, statistics) in [
        ("%.mid", "# Load=10/1024=1%, Rehash=0, Collisions=0/37=0%"),
        (
            "%.mid lit | order",
            "# Load=12/1024=1%, Rehash=0, Collisions=0/43=0%",
        ),
    ] {
        let makefile = format!(
            ".PHONY: all done\nall: sample.out .WAIT done\n\
                done: ; @$(eval MAKEFLAGS += -p):\n\
                %.out %.peer &: {inputs} ; @touch -d @1700000002 $*.out $*.peer\n\
                %.mid: %.in ; @touch -d @1700000001 $@\n",
        );
        for jobs in ["-j1", "-j2"] {
            let project = Project::new(makefile.as_bytes());
            for name in ["sample.in", "lit", "order"] {
                project.file(name, b"fixture\n", 1_700_000_000, 0);
            }

            let result = project
                .command()
                .env("TZ", "UTC0")
                .args([jobs, "all"])
                .output()
                .unwrap();
            assert!(result.status.success(), "{:?}", result.stderr);
            assert!(result.stderr.is_empty(), "{:?}", result.stderr);
            let stdout = String::from_utf8(result.stdout).unwrap();
            assert!(
                stdout.contains(&format!("# files hash-table stats:\n{statistics}")),
                "{inputs} {jobs}: {stdout}"
            );
            let intermediate = stdout
                .split("\n\n")
                .find(|record| record.starts_with("sample.mid: sample.in\n"))
                .expect("inferred intermediate file record");
            assert!(
                intermediate.contains("#  Last modified 2023-11-14 22:13:21\n"),
                "{inputs} {jobs}: {intermediate}"
            );
            assert!(project.0.join("sample.out").is_file());
            assert!(project.0.join("sample.peer").is_file());
            assert!(!project.0.join("sample.mid").exists());
        }
    }
}

#[test]
fn database_records_inferred_children_of_groups_during_directory_search() {
    for (search, inputs, statistics) in [
        (
            "VPATH := lib",
            "%.mid",
            "# Load=10/1024=1%, Rehash=0, Collisions=0/51=0%",
        ),
        (
            "vpath %.in lib",
            "%.mid lit | order",
            "# Load=12/1024=1%, Rehash=0, Collisions=0/49=0%",
        ),
    ] {
        let makefile = format!(
            "{search}\n.PHONY: all done\nall: sample.out .WAIT done\n\
                done: ; @$(eval MAKEFLAGS += -p):\n\
                %.out %.peer &: {inputs} ; @touch -d @1700000002 $*.out $*.peer\n\
                %.mid: %.in ; @touch -d @1700000001 $@\n",
        );
        let project = Project::new(makefile.as_bytes());
        fs::create_dir(project.0.join("lib")).unwrap();
        for name in ["lib/sample.in", "lit", "order"] {
            project.file(name, b"fixture\n", 1_700_000_000, 0);
        }
        let result = project
            .command()
            .env("TZ", "UTC0")
            .args(["-j1", "all"])
            .output()
            .unwrap();
        assert!(result.status.success(), "{search}: {:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{search}: {:?}", result.stderr);
        let stdout = String::from_utf8(result.stdout).unwrap();
        assert!(
            stdout.contains(&format!("# files hash-table stats:\n{statistics}")),
            "{search}: {stdout}"
        );
        let intermediate = stdout
            .split("\n\n")
            .find(|record| record.starts_with("sample.mid: lib/sample.in\n"))
            .expect("inferred intermediate file record");
        assert!(
            intermediate.contains("#  Last modified 2023-11-14 22:13:21\n"),
            "{search}: {intermediate}"
        );
        assert!(project.0.join("sample.out").is_file());
        assert!(project.0.join("sample.peer").is_file());
        assert!(!project.0.join("sample.mid").exists());
    }
}

#[test]
fn database_records_consumers_of_failed_implicit_groups() {
    for (jobs, recipe, owner_time) in [
        ("-j1", "false", "#  File does not exist."),
        ("-j2", "false", "#  File does not exist."),
        (
            "-j2",
            "touch -d @1700000003 $@; false",
            "#  Last modified 2023-11-14 22:13:23",
        ),
    ] {
        let makefile = format!(
            ".PHONY: all done\nall: sample.out .WAIT done\n\
                done: ; @:\n\
                %.out %.peer &: %.mid ; @{recipe}\n\
                %.mid: %.in ; @touch -d @1700000001 $@\n",
        );
        for keep_going in [false, true] {
            let project = Project::new(makefile.as_bytes());
            project.file("sample.in", b"input\n", 1_700_000_000, 0);

            let mut command = project.command();
            command
                .env("TZ", "UTC0")
                .args([jobs, "--jobserver-style=pipe", "-p", "all"]);
            if keep_going {
                command.arg("-k");
            }
            let result = command.output().unwrap();
            assert_eq!(result.status.code(), Some(2));
            let stdout = String::from_utf8(result.stdout).unwrap();
            let record = |target: &str| {
                stdout
                    .split("\n\n")
                    .find(|record| record.starts_with(target))
                    .expect("database file record")
            };
            let parent = record("all: ");
            let owner = record("sample.out: ");
            assert!(
                record("sample.peer:\n").contains("#  Failed to be updated."),
                "{stdout}"
            );
            if keep_going {
                assert!(parent.contains("#  Failed to be updated."), "{parent}");
                assert!(owner.contains(owner_time), "{owner}");
            } else {
                assert!(parent.contains("#  File has not been updated."), "{parent}");
                assert_eq!(
                    parent.contains("#  Dependencies recipe running (THIS IS A BUG)."),
                    jobs == "-j2",
                    "{parent}"
                );
                assert!(
                    owner.contains("#  Modification time never checked."),
                    "{owner}"
                );
            }
            assert!(!project.0.join("sample.mid").exists());
        }
    }
}

#[test]
fn database_records_implicit_child_lookups_with_a_running_peer() {
    let project = Project::new(
        br#".PHONY: all hold done
all: hold sample.out .WAIT done
done: ; @$(eval MAKEFLAGS += -p):
hold:
	@printf ready > gate-ready; i=0; while test ! -f gate-release; do i=$$((i+1)); test "$$i" -lt 200 || exit 1; sleep 0.01; done
%.out: %.mid lit | order
	@i=0; while test ! -f gate-ready; do i=$$((i+1)); test "$$i" -lt 200 || exit 1; sleep 0.01; done; printf release > gate-release
%.mid: %.in ; @:
"#,
    );
    for name in ["sample.in", "lit", "order"] {
        project.file(name, b"fixture\n", 1_700_000_000, 0);
    }

    let result = project.run(&[OsStr::new("-j2"), OsStr::new("all")]);
    assert!(result.status.success(), "{:?}", result.stderr);
    assert!(result.stderr.is_empty(), "{:?}", result.stderr);
    let stdout = String::from_utf8(result.stdout).unwrap();
    assert!(
        stdout
            .contains("# files hash-table stats:\n# Load=12/1024=1%, Rehash=0, Collisions=0/46=0%"),
        "{stdout}"
    );
    assert_eq!(fs::read(project.0.join("gate-ready")).unwrap(), b"ready");
    assert_eq!(
        fs::read(project.0.join("gate-release")).unwrap(),
        b"release"
    );
}

#[test]
fn database_records_parallel_inferred_child_lookups_during_directory_search() {
    for (search, goals, rule, statistics) in [
        (
            "VPATH := lib",
            "hold sample.out",
            "%.out %.peer &: %.mid",
            "# Load=11/1024=1%, Rehash=0, Collisions=0/56=0%",
        ),
        (
            "vpath %.in lib",
            "sample.out hold",
            "%.out: %.mid lit | order",
            "# Load=12/1024=1%, Rehash=0, Collisions=0/52=0%",
        ),
    ] {
        let makefile = format!(
            r#"{search}
.PHONY: all hold done
all: {goals} .WAIT done
done: ; @$(eval MAKEFLAGS += -p):
hold:
	@printf ready > gate-ready; i=0; while test ! -f gate-release; do i=$$((i+1)); test "$$i" -lt 200 || exit 1; sleep 0.01; done
{rule}
	@i=0; while test ! -f gate-ready; do i=$$((i+1)); test "$$i" -lt 200 || exit 1; sleep 0.01; done; touch -d @1700000002 $*.out $*.peer; printf release > gate-release
%.mid: %.in ; @touch -d @1700000001 $@
"#,
        );
        let project = Project::new(makefile.as_bytes());
        fs::create_dir(project.0.join("lib")).unwrap();
        for name in ["lib/sample.in", "lit", "order"] {
            project.file(name, b"fixture\n", 1_700_000_000, 0);
        }
        let result = project.run(&[OsStr::new("-j2"), OsStr::new("all")]);
        assert!(result.status.success(), "{search}: {:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{search}: {:?}", result.stderr);
        let stdout = String::from_utf8(result.stdout).unwrap();
        assert!(
            stdout.contains(&format!("# files hash-table stats:\n{statistics}")),
            "{search}: {stdout}"
        );
        assert_eq!(fs::read(project.0.join("gate-ready")).unwrap(), b"ready");
        assert_eq!(
            fs::read(project.0.join("gate-release")).unwrap(),
            b"release"
        );
    }
}

#[test]
fn database_records_assumed_new_children_during_reverse_shuffle() {
    for (search, leaf, rule, statistics) in [
        (
            "VPATH := lib",
            Some("lib/sample.in"),
            "%.out %.peer &: %.mid",
            [(10, 48), (10, 49)],
        ),
        (
            "vpath %.in lib",
            Some("sample.in"),
            "%.out: %.mid lit | order",
            [(11, 42), (11, 41)],
        ),
        (
            "VPATH := lib",
            None,
            "%.out %.peer &: %.mid",
            [(10, 52), (9, 45)],
        ),
        ("vpath %.in lib", None, "%.out: %.mid", [(9, 42), (8, 37)]),
    ] {
        let makefile = format!(
            "{search}\n.PHONY: all done\nall: sample.out .WAIT done\n\
                done: ; @$(eval MAKEFLAGS += -p):\n\
                {rule} ; @touch -d @1700000002 $*.out $*.peer\n\
                %.mid: %.in ; @touch -d @1700000001 $@\n",
        );
        for (assumed, (table_load, lookups)) in
            ["sample.in", "sample.mid"].into_iter().zip(statistics)
        {
            for print_at_startup in [false, true] {
                let project = Project::new(makefile.as_bytes());
                fs::create_dir(project.0.join("lib")).unwrap();
                for name in leaf.into_iter().chain(["lit", "order"]) {
                    project.file(name, b"fixture\n", 1_700_000_000, 0);
                }
                let mut command = project.command();
                command.env("TZ", "UTC0");
                command.args(["-j1", "--shuffle=reverse", "-W", assumed]);
                if print_at_startup {
                    command.arg("-p");
                }
                let result = command.arg("all").output().unwrap();
                assert!(result.status.success(), "{assumed}: {:?}", result.stderr);
                assert!(result.stderr.is_empty(), "{assumed}: {:?}", result.stderr);
                let stdout = String::from_utf8(result.stdout).unwrap();
                let stats = format!(
                    "# files hash-table stats:\n# Load={table_load}/1024=1%, Rehash=0, Collisions=0/{lookups}=0%"
                );
                assert!(stdout.contains(&stats), "{search}, {assumed}: {stdout}");
                let middle_clock = stdout
                    .lines()
                    .skip_while(|line| !line.starts_with("sample.mid:"))
                    .take_while(|line| !line.is_empty())
                    .find(|line| line.starts_with("#  Last modified "));
                let expected_clock = match assumed {
                    "sample.in" => "#  Last modified 2023-11-14 22:13:21",
                    _ => "#  Last modified 2514-05-30 01:53:03.107374182",
                };
                assert_eq!(middle_clock, Some(expected_clock), "{search}, {assumed}");
                if let Some(leaf) = leaf {
                    assert_eq!(fs::read(project.0.join(leaf)).unwrap(), b"fixture\n");
                } else {
                    assert!(!project.0.join("sample.in").exists());
                    assert!(!project.0.join("lib/sample.in").exists());
                }
                assert_eq!(
                    fs::metadata(project.0.join("sample.out")).unwrap().mtime(),
                    1_700_000_002
                );
            }
        }
    }
}

#[test]
fn reverse_shuffle_keeps_the_first_consumer_timestamp_for_a_shared_intermediate() {
    let makefile = b"VPATH := lib\n.PRECIOUS: %.mid\n.PHONY: all done\n\
        all: sample.out .WAIT sample.final .WAIT done\n\
        done: ; @$(eval MAKEFLAGS += -p):\n\
        %.out %.peer &: %.mid ; @touch -d @1700000002 $*.out $*.peer; touch -d @1700000003 $<\n\
        %.mid: %.in ; @touch -d @1700000001 $@\n\
        %.final: %.mid ; @printf '%s|%s\\n' '$?' '$^' > $@; touch -d @1700000004 $@\n";
    for physical_input in [false, true] {
        for final_time in [1_700_000_001, 1_700_000_005] {
            let project = Project::new(makefile);
            fs::create_dir(project.0.join("lib")).unwrap();
            if physical_input {
                project.file("lib/sample.in", b"input\n", 1_700_000_000, 0);
            }
            project.file("sample.final", b"previous\n", final_time, 0);
            let output = project
                .command()
                .env("TZ", "UTC0")
                .args(["-j1", "--shuffle=reverse", "-W", "sample.in", "all"])
                .output()
                .unwrap();
            assert!(output.status.success(), "{:?}", output.stderr);
            assert!(output.stderr.is_empty(), "{:?}", output.stderr);
            assert_eq!(
                fs::read(project.0.join("sample.final")).unwrap(),
                b"|sample.mid\n"
            );
            assert_eq!(
                fs::metadata(project.0.join("sample.mid")).unwrap().mtime(),
                1_700_000_003
            );
            let stdout = String::from_utf8(output.stdout).unwrap();
            let middle_clock = stdout
                .lines()
                .skip_while(|line| !line.starts_with("sample.mid:"))
                .take_while(|line| !line.is_empty())
                .find(|line| line.starts_with("#  Last modified "));
            assert_eq!(middle_clock, Some("#  Last modified 2023-11-14 22:13:21"));
            assert!(
                stdout.lines().any(|line| line.starts_with("# . (device ")
                    && line.ends_with(": No files, no impossibilities so far.")),
                "{stdout}"
            );
        }
    }
}

#[test]
fn parallel_consumer_checks_the_assumed_new_input_of_a_settled_local_intermediate() {
    let makefile = b".PRECIOUS: %.mid\n.PHONY: all\n\
        all: sample.out .WAIT sample.final\n\
        %.out %.peer &: %.mid ; @touch -d @1700000002 $*.out $*.peer; touch -d @1700000003 $<\n\
        %.mid: %.in ; @touch -d @1700000001 $@\n\
        %.final: %.mid ; @printf '%s|%s\\n' '$?' '$^' > $@; touch -d @1700000004 $@\n";
    for shuffle in ["none", "reverse", "49"] {
        for physical_input in [false, true] {
            let project = Project::new(makefile);
            if physical_input {
                project.file("sample.in", b"input\n", 1_700_000_000, 0);
            }
            project.file("sample.final", b"previous\n", 1_700_000_005, 0);
            let output = project
                .command()
                .env("TZ", "UTC0")
                .args(["-j2", "--jobserver-style=pipe", "-p", "-W", "sample.in"])
                .arg(format!("--shuffle={shuffle}"))
                .arg("all")
                .output()
                .unwrap();
            assert!(output.status.success(), "{:?}", output.stderr);
            assert!(output.stderr.is_empty(), "{:?}", output.stderr);
            assert_eq!(
                fs::read(project.0.join("sample.final")).unwrap(),
                b"|sample.mid\n"
            );
            assert_eq!(
                fs::metadata(project.0.join("sample.mid")).unwrap().mtime(),
                1_700_000_003
            );
            let stdout = String::from_utf8(output.stdout).unwrap();
            let middle_clock = stdout
                .lines()
                .skip_while(|line| !line.starts_with("sample.mid:"))
                .take_while(|line| !line.is_empty())
                .find(|line| line.starts_with("#  Last modified "));
            assert_eq!(middle_clock, Some("#  Last modified 2023-11-14 22:13:21"));
        }
    }
}

#[test]
fn parallel_direct_goal_rechecks_the_input_of_an_intermediate_it_waited_for() {
    let makefile = b".PRECIOUS: %.mid\n.SECONDEXPANSION:\n.PHONY: before-scan release\n\
        before-scan: $$(shell /bin/sh scan-control)\n\
        release: ; @test -f scan.ready; touch -d @1700000000 middle.release\n\
        %.out: %.mid ; @touch -d @1700000002 $@\n\
        %.mid: %.in ; @touch -d @1700000001 $@; i=0; while test ! -f middle.release; do i=$$((i+1)); test \"$$i\" -lt 250 || exit 1; sleep 0.01; done\n\
        %.final: %.mid ; @printf '%s|%s\\n' '$?' '$^' > $@; touch -d @1700000004 $@\n";
    let gate = b"i=0; while test ! -f sample.mid; do i=$((i+1)); test \"$i\" -lt 250 || exit 1; sleep 0.01; done\n\
        touch -d @1700000000 scan.ready\n";
    for assumed_new in [false, true] {
        let project = Project::new(makefile);
        project.file("scan-control", gate, 1_700_000_000, 0);
        project.file("sample.in", b"input\n", 1_700_000_000, 0);
        project.file("sample.final", b"previous\n", 1_700_000_005, 0);
        let mut command = project.command();
        command.args(["-j2", "--jobserver-style=pipe", "-p"]);
        if assumed_new {
            command.args(["-W", "sample.in"]);
        }
        let output = command
            .args(["sample.out", "before-scan", "sample.final", "release"])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(project.0.join("scan.ready").exists());
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(
            stdout.lines().any(|line| line.starts_with("# . (device ")
                && line.ends_with(": No files, no impossibilities so far.")),
            "{stdout}"
        );
        let target = project.0.join("sample.final");
        let (contents, mtime): (&[u8], i64) = if assumed_new {
            (b"|sample.mid\n", 1_700_000_004)
        } else {
            (b"previous\n", 1_700_000_005)
        };
        assert_eq!(fs::read(&target).unwrap(), contents);
        assert_eq!(fs::metadata(target).unwrap().mtime(), mtime);
    }
}

#[test]
fn parallel_direct_goal_checks_input_age_after_order_only_prerequisites() {
    let makefile = br#".PRECIOUS: %.mid
.SECONDEXPANSION:
.PHONY: before-scan release
before-scan: $$(shell /bin/sh before-scan.sh)
release: $$(shell test -f scan.ready && touch -d @1700000000 middle.release)
%.out: %.mid ; @touch -d @1700000002 $@
%.mid: %.in ; @touch -d @1700000001 $@; i=0; while test ! -f middle.release; do i=$$((i+1)); test "$$i" -lt 250 || exit 1; sleep 0.01; done
%.final: %.mid | release ; @printf '%s|%s|%s\n' '$?' '$^' '$|' > $@; touch -d @1700000004 $@
"#;
    let before_scan = br#"i=0
while test ! -f sample.mid; do
    i=$((i+1))
    test "$i" -lt 250 || exit 1
    sleep 0.01
done
touch -d @1700000000 scan.ready
"#;
    for (assumed_new, input_time) in [
        (false, 1_700_000_000),
        (false, 1_700_000_001),
        (false, 1_700_000_003),
        (true, 1_700_000_000),
    ] {
        let project = Project::new(makefile);
        project.file("before-scan.sh", before_scan, 1_700_000_000, 0);
        project.file("sample.in", b"input\n", input_time, 0);
        project.file("sample.final", b"previous\n", 1_700_000_001, 0);
        let mut command = project.command();
        command.args(["-j2", "--jobserver-style=pipe"]);
        if assumed_new {
            command.args(["-W", "sample.in"]);
        }
        let output = command
            .args(["sample.out", "before-scan", "sample.final"])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        assert!(project.0.join("middle.release").exists());
        let target = project.0.join("sample.final");
        let (contents, mtime): (&[u8], i64) = if assumed_new || input_time > 1_700_000_001 {
            (b"|sample.mid|release\n", 1_700_000_004)
        } else {
            (b"previous\n", 1_700_000_001)
        };
        assert_eq!(fs::read(&target).unwrap(), contents);
        assert_eq!(fs::metadata(target).unwrap().mtime(), mtime);
    }
}

#[test]
fn parallel_grouped_direct_goal_compares_the_peer_after_waiting_for_a_shared_input() {
    let makefile = br#".PRECIOUS: %.mid
.SECONDEXPANSION:
.PHONY: before-scan release
before-scan: $$(shell /bin/sh before-scan.sh)
release: $$(shell test -f scan.ready && touch -d @1700000000 middle.release)
%.out: %.mid ; @touch -d @1700000002 $@
%.mid: %.in ; @touch -d @1700000001 $@; i=0; while test ! -f middle.release; do i=$$((i+1)); test "$$i" -lt 250 || exit 1; sleep 0.01; done
%.final %.twin &: %.mid | release ; @printf '%s|%s|%s\n' '$?' '$^' '$|' > $@; touch -d @1700000004 $@ $*.twin
"#;
    let before_scan = br#"i=0
while test ! -f sample.mid; do
    i=$((i+1))
    test "$i" -lt 250 || exit 1
    sleep 0.01
done
touch -d @1700000000 scan.ready
"#;
    for (assumptions, input_time) in [
        (&[][..], 1_700_000_000),
        (&[], 1_700_000_003),
        (&["sample.in"], 1_700_000_000),
        (&["other"], 1_700_000_000),
        (&["other"], 1_700_000_003),
        (&["other", "sample.in"], 1_700_000_000),
        (&["sample.in", "sample.final"], 1_700_000_000),
        (&["sample.twin", "sample.in"], 1_700_000_000),
    ] {
        let assumed_new = assumptions.contains(&"sample.in");
        for (peer_time, expected) in [
            (None, b"sample.mid|sample.mid|release\n".as_slice()),
            (Some(1_700_000_000), b"sample.mid|sample.mid|release\n"),
            (Some(1_700_000_001), b"|sample.mid|release\n"),
            (Some(1_700_000_005), b"|sample.mid|release\n"),
        ] {
            let project = Project::new(makefile);
            project.file("before-scan.sh", before_scan, 1_700_000_000, 0);
            project.file("sample.in", b"input\n", input_time, 0);
            project.file("sample.final", b"previous\n", 1_700_000_001, 0);
            if let Some(time) = peer_time {
                project.file("sample.twin", b"peer\n", time, 0);
            }
            let mut command = project.command();
            command.args(["-j2", "--jobserver-style=pipe", "-p"]);
            for name in assumptions {
                command.args(["-W", name]);
            }
            let output = command
                .args(["sample.out", "before-scan", "sample.final"])
                .output()
                .unwrap();
            assert!(output.status.success(), "{:?}", output.stderr);
            assert!(output.stderr.is_empty(), "{:?}", output.stderr);
            assert!(project.0.join("middle.release").exists());
            if !assumed_new && input_time <= 1_700_000_001 && peer_time >= Some(1_700_000_001) {
                assert_eq!(
                    fs::read(project.0.join("sample.final")).unwrap(),
                    b"previous\n"
                );
                assert_eq!(
                    fs::metadata(project.0.join("sample.twin")).unwrap().mtime(),
                    peer_time.unwrap() as i64
                );
                let stdout = String::from_utf8(output.stdout).unwrap();
                let (_, entry) = stdout.split_once("\nsample.twin:\n").unwrap();
                let (entry, _) = entry.split_once("\n\n").unwrap();
                assert!(
                    entry.contains("#  Dependencies recipe running (THIS IS A BUG)."),
                    "{entry}"
                );
                continue;
            }
            // A newest peer does not lower the owner's comparison time.
            let expected = if assumptions.contains(&"sample.twin") {
                b"|sample.mid|release\n".as_slice()
            } else {
                expected
            };
            assert_eq!(fs::read(project.0.join("sample.final")).unwrap(), expected);
            for name in ["sample.final", "sample.twin"] {
                assert_eq!(
                    fs::metadata(project.0.join(name)).unwrap().mtime(),
                    1_700_000_004
                );
            }
        }
    }
}

#[test]
fn a_completed_group_replaces_the_assumed_age_of_its_peer() {
    const BASE: u64 = 1_700_000_000;
    for rule in [
        "sample.final sample.twin &: sample.in",
        "%.final %.twin &: %.in",
        "%.final %.twin: %.in",
    ] {
        for jobs in ["-j1", "-j2"] {
            let makefile = format!(
                ".PHONY: all\nall: sample.final .WAIT last\n\
                 {rule} ; @touch -d @1700000002 sample.final sample.twin\n\
                 last: sample.twin ; @printf '%s' '$?' > $@\n"
            );
            let project = Project::new(makefile.as_bytes());
            project.file("sample.in", b"input", BASE, 0);
            project.file("last", b"current", BASE + 4, 0);
            let output = project
                .command()
                .args([jobs, "--jobserver-style=pipe", "-W", "sample.twin", "all"])
                .output()
                .unwrap();
            assert!(output.status.success(), "{:?}", output.stderr);
            assert!(output.stderr.is_empty(), "{:?}", output.stderr);
            for name in ["sample.final", "sample.twin"] {
                assert_eq!(
                    fs::metadata(project.0.join(name)).unwrap().mtime(),
                    (BASE + 2) as i64
                );
            }
            assert_eq!(fs::read(project.0.join("last")).unwrap(), b"current");
        }
    }
}

#[cfg(target_os = "linux")]
fn install_middle_worker_barrier(project: &Project) {
    let before_scan = br#"i=0
while test ! -s middle.pid; do
    i=$((i+1))
    test "$i" -lt 250 || exit 1
    sleep 0.01
done
test -f sample.mid && touch -d @1700000000 scan.ready
"#;
    let release = br#"test -f scan.ready || exit 1
pid=$(cat middle.pid)
case "$pid" in ''|*[!0-9]*) exit 1;; esac
touch -d @1700000000 middle.release || exit 1
# Leave the worker ready to reap at the next prerequisite visit.
i=0
while test -r "/proc/$pid/stat"; do
    record=$(cat "/proc/$pid/stat" 2>/dev/null) || break
    state=${record##*) }
    case "$state" in Z*|X*|x*) break;; esac
    i=$((i+1))
    test "$i" -lt 250 || exit 1
    sleep 0.01
done
touch -d @1700000000 worker.exited
"#;
    project.file("before-scan.sh", before_scan, 1_700_000_000, 0);
    project.file("release.sh", release, 1_700_000_000, 0);
}

#[cfg(target_os = "linux")]
const SHARED_BRANCH: &str = r#"%.out: %.mid ; @$(info parent):
sample.mid:: seed ; @$(info child)touch -d @1700000001 $@; printf '%s\n' "$$$$" > middle.pid.tmp; mv middle.pid.tmp middle.pid; i=0; while test ! -f middle.release; do i=$$((i+1)); test "$$i" -lt 250 || exit 1; sleep 0.01; done; :
seed gate: ; @:
between: ; @$(shell /bin/sh before-scan.sh && /bin/sh release.sh)$(info between):
"#;

#[cfg(target_os = "linux")]
const SECOND_BRANCH: &str = "sample.mid:: gate ; @$(info branch2):\n";

#[cfg(target_os = "linux")]
#[test]
fn shared_recipe_goals_report_in_the_pass_that_observes_completion() {
    for mode in [None, Some("-n"), Some("-t")] {
        for goals in [["all", "step"], ["step", "all"]] {
            let project = Project::new(
                b"all: step ; +@printf built > all\n\
                  step: ; +@sh worker\n",
            );
            // Both command-line goals have been visited before the worker
            // can finish. The parent then starts its own recipe.
            project.file(
                "worker",
                br#"printf ready > ready
i=0
while test ! -f release; do
  i=$((i + 1))
  test "$i" -lt 500 || exit 1
  sleep 0.01
done
printf done > step
"#,
                1,
                0,
            );
            let child = project
                .command()
                .args(["-j2", "--jobserver-style=pipe", "--debug=v"])
                .args(mode)
                .args(goals)
                .stdout(std::process::Stdio::piped())
                .stderr(std::process::Stdio::piped())
                .spawn()
                .unwrap();
            let stat = format!("/proc/{}/stat", child.id());
            let waiting = (0..250).any(|_| {
                if project.0.join("ready").exists()
                    && fs::read_to_string(&stat).is_ok_and(|line| {
                        line.rsplit_once(") ")
                            .is_some_and(|(_, state)| state.starts_with("S "))
                    })
                {
                    return true;
                }
                std::thread::sleep(Duration::from_millis(10));
                false
            });
            fs::write(project.0.join("release"), b"go").unwrap();
            let output = child.wait_with_output().unwrap();
            assert!(
                waiting,
                "parent never waited for the shared recipe: {output:?}"
            );
            assert!(
                output.status.success() && output.stderr.is_empty(),
                "{output:?}"
            );
            let stdout = String::from_utf8(output.stdout).unwrap();
            let expected = if goals[0] == "all" {
                "Recipe of 'all' is being run.\nPruning file 'step'.\nrmake: 'step' is up to date.\nConsidering target file 'all'.\n"
            } else {
                "File 'step' was considered already.\nConsidering target file 'all'.\n File 'all' does not exist.\n Pruning file 'step'.\n"
            };
            assert!(stdout.contains(expected), "{mode:?} {goals:?}\n{stdout}");
            assert_eq!(fs::read(project.0.join("step")).unwrap(), b"done");
            assert_eq!(fs::read(project.0.join("all")).unwrap(), b"built");
        }
    }
}

#[cfg(target_os = "linux")]
#[test]
fn shared_goal_already_reaped_during_shell_expansion_reports_immediately() {
    for mode in ["--output-sync=none", "--output-sync=target"] {
        let project = Project::new(SHARED_BRANCH.as_bytes());
        install_middle_worker_barrier(&project);
        let output = project
            .command()
            .args([
                "-j2",
                "--jobserver-style=pipe",
                mode,
                "sample.out",
                "between",
                "sample.mid",
            ])
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        assert!(project.0.join("worker.exited").is_file());
        assert_eq!(
            String::from_utf8(output.stdout).unwrap(),
            "child\nbetween\nrmake: 'sample.mid' is up to date.\nparent\n",
            "{mode}"
        );
    }
}

#[cfg(target_os = "linux")]
#[test]
fn parallel_goal_scan_leaves_the_next_branch_with_its_first_consumer() {
    let makefile = format!("{SHARED_BRANCH}{SECOND_BRANCH}leaf: sample.mid ; @$(info leaf):\n");
    // The middle job has exited by the time the initial scan reaches
    // the third goal. The first goal still owns the rest of the chain.
    for (goals, expected) in [
        (
            ["sample.out", "between", "sample.mid", "sample.out"],
            "child\nbetween\nbranch2\nparent\nrmake: 'sample.mid' is up to date.\nrmake: 'sample.out' is up to date.\n",
        ),
        (
            ["sample.out", "between", "leaf", "sample.mid"],
            "child\nbetween\nleaf\nbranch2\nparent\nrmake: 'sample.mid' is up to date.\n",
        ),
        (
            ["sample.mid", "between", "sample.mid", "sample.out"],
            "child\nbetween\nparent\nbranch2\nrmake: 'sample.mid' is up to date.\n",
        ),
    ] {
        let project = Project::new(makefile.as_bytes());
        install_middle_worker_barrier(&project);
        let output = project
            .command()
            .args(["-j2", "--jobserver-style=pipe"])
            .args(goals)
            .output()
            .unwrap();
        assert!(output.status.success(), "{goals:?}: {output:?}");
        assert!(output.stderr.is_empty(), "{goals:?}: {output:?}");
        assert_eq!(
            String::from_utf8(output.stdout).unwrap(),
            expected,
            "{goals:?}"
        );
        assert!(project.0.join("worker.exited").is_file());
        assert!(project.0.join("sample.mid").is_file());
    }
}

#[cfg(target_os = "linux")]
#[test]
fn verbose_implicit_reentry_visits_the_branch_at_prerequisite_depth() {
    let project = Project::new(format!("{SHARED_BRANCH}{SECOND_BRANCH}").as_bytes());
    install_middle_worker_barrier(&project);
    let output = project
        .command()
        .args([
            "-j2",
            "--jobserver-style=pipe",
            "--debug=v",
            "sample.mid",
            "between",
            "sample.mid",
            "sample.out",
        ])
        .output()
        .unwrap();
    assert!(
        output.status.success() && output.stderr.is_empty(),
        "{output:?}"
    );
    assert!(project.0.join("worker.exited").is_file());
    let stdout = String::from_utf8(output.stdout).unwrap();
    let visit = concat!(
        "Directory . cache invalidated (count 1 != command 3)\n",
        " Considering target file 'sample.mid'.\n",
        " File 'sample.mid' was considered already.\n",
        " Considering target file 'sample.mid'.\n",
        "  File 'sample.mid' does not exist.\n",
        "  Considering target file 'gate'.\n",
    );
    assert!(stdout.contains(visit), "{stdout}");
    assert!(
        stdout.ends_with(concat!(
            "parent\nSuccessfully remade target file 'sample.out'.\n",
            "Considering target file 'sample.mid'.\nFile 'sample.mid' was considered already.\n",
            "Considering target file 'sample.mid'.\nFile 'sample.mid' was considered already.\n",
            "Pruning file 'sample.mid'.\nPruning file 'sample.mid'.\nPruning file 'sample.mid'.\n",
            "rmake: 'sample.mid' is up to date.\n",
        )),
        "{stdout}"
    );
}

#[cfg(target_os = "linux")]
#[test]
fn synchronized_recipes_publish_a_worker_that_finished_during_shell_expansion() {
    let wait = br#"set -eu
i=0
while test ! -s worker.pid; do
    i=$((i+1))
    test "$i" -lt 250
    sleep 0.01
done
pid=$(cat worker.pid)
touch release
# The worker may already be a zombie while make captures this shell.
i=0
while test -r "/proc/$pid/stat"; do
    record=$(cat "/proc/$pid/stat" 2>/dev/null) || break
    state=${record##*) }
    case "$state" in Z*|X*|x*) break;; esac
    i=$((i+1))
    test "$i" -lt 250
    sleep 0.01
done
cat worker
"#;
    for (jobs, mode, next, expected) in [
        (
            "-j2",
            "target",
            "next: ; @$(info before)$(info read=$(shell sh wait))$(info after):",
            "worker\nbefore\nread=ready\nafter\n",
        ),
        (
            "-j",
            "line",
            "next: $$(shell sh wait) ; @$(info after):\nready: ; @:",
            "worker\nafter\n",
        ),
        (
            "-j2",
            "recurse",
            "next: ; @$(info before)$(info read=$(shell sh wait))$(info after):",
            "worker\nbefore\nread=ready\nafter\n",
        ),
        (
            "-j2",
            "target",
            "\t@:\nnext: ; @$(info before)$(info read=$(shell sh wait))$(info after):",
            "worker\nread=ready\nafter\nbefore\n",
        ),
        (
            "-j",
            "line",
            "next: $$(info before)$$(info read=$$(shell sh wait))$$(info after) ; @$(info recipe):",
            "before\nworker\nread=ready\nafter\nrecipe\n",
        ),
    ] {
        let makefile = format!(
            r#".SECONDEXPANSION:
worker:
	@$(info worker)printf '%s\n' "$$$$" > pid.tmp; mv pid.tmp worker.pid; i=0; while test ! -f release; do i=$$((i+1)); test "$$i" -lt 250 || exit 1; sleep 0.01; done; printf ready > $@
{next}
"#
        );
        let project = Project::new(makefile.as_bytes());
        project.file("wait", wait, 1_600_000_000, 0);
        let result = project
            .command()
            .args([
                jobs,
                "--jobserver-style=pipe",
                &format!("--output-sync={mode}"),
                "worker",
                "next",
            ])
            .output()
            .unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        assert_eq!(result.stdout, expected.as_bytes(), "{mode}");
        assert_eq!(fs::read(project.0.join("worker")).unwrap(), b"ready");
        assert!(project.0.join("release").is_file());
    }
}

#[cfg(target_os = "linux")]
#[test]
fn parallel_direct_goals_keep_dispatch_order_when_an_input_settles_in_the_same_pass() {
    let makefile = br#".PRECIOUS: %.mid
.SECONDEXPANSION:
.PHONY: before-scan release
before-scan: $$(shell /bin/sh before-scan.sh)
release: $$(shell /bin/sh release.sh)
%.out: %.mid ; @touch -d @1700000002 $@
%.mid: %.in ; @touch -d @1700000001 $@; printf '%s\n' "$$$$" > middle.pid.tmp; mv middle.pid.tmp middle.pid; i=0; while test ! -f middle.release; do i=$$((i+1)); test "$$i" -lt 250 || exit 1; sleep 0.01; done; :
%.final %.twin &: %.mid | release after-release ; @printf '%s|%s|%s\n' '$?' '$^' '$|' > $@; touch -d @1700000004 $@ $*.twin
"#;
    let ordinary = String::from_utf8_lossy(makefile)
        .replace("%.final %.twin &:", "%.final:")
        .replace("$@ $*.twin", "$@");
    for (grouped, peer_time, expected) in [
        (
            false,
            None,
            b"|sample.mid|release after-release\n".as_slice(),
        ),
        (
            true,
            None,
            b"sample.mid|sample.mid|release after-release\n".as_slice(),
        ),
        (
            true,
            Some(1_700_000_005),
            b"|sample.mid|release after-release\n",
        ),
    ] {
        let project = Project::new(if grouped {
            makefile
        } else {
            ordinary.as_bytes()
        });
        install_middle_worker_barrier(&project);
        project.file("sample.in", b"input\n", 1_700_000_000, 0);
        project.file("sample.final", b"previous\n", 1_700_000_001, 0);
        project.file("after-release", b"", 1_700_000_000, 0);
        if let Some(time) = peer_time {
            project.file("sample.twin", b"peer\n", time, 0);
        }
        let output = project
            .command()
            .args([
                "-j2",
                "--jobserver-style=pipe",
                "--debug=j",
                "-W",
                "sample.in",
                "sample.out",
                "before-scan",
                "sample.final",
            ])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        let stdout = String::from_utf8(output.stdout).unwrap();
        let dispatched: Vec<_> = stdout
            .lines()
            .filter(|line| line.starts_with("Putting child "))
            .filter_map(|line| {
                let (_, target) = line.split_once(" (")?;
                let (target, _) = target.split_once(") PID ")?;
                matches!(target, "sample.out" | "sample.final").then_some(target)
            })
            .collect();
        assert_eq!(dispatched, ["sample.out", "sample.final"]);
        assert!(project.0.join("worker.exited").exists());
        assert_eq!(fs::read(project.0.join("sample.final")).unwrap(), expected);
        for name in ["sample.final", "sample.twin"] {
            if name == "sample.twin" && !grouped {
                assert!(!project.0.join(name).exists());
                continue;
            }
            assert_eq!(
                fs::metadata(project.0.join(name)).unwrap().mtime(),
                1_700_000_004
            );
        }
    }
}

#[test]
fn parallel_goal_finishing_after_failure_keeps_its_timestamp_unchecked() {
    // Let the successful recipe finish only after make reported the failure.
    // A dependent under -k can still consume the timestamp on its own visit.
    let makefile = br#"good:
	@touch ready; i=0; until grep -q 'Error 7' errors; do i=$$((i+1)); test "$$i" -lt 250 || exit 1; sleep 0.01; done; touch -d @1700000002 $@
fail:
	@i=0; until test -f ready; do i=$$((i+1)); test "$$i" -lt 250 || exit 1; sleep 0.01; done; exit 7
consume: good ; @touch $@
"#;
    for (keep, consume) in [(false, false), (true, false), (true, true)] {
        let project = Project::new(makefile);
        let errors = project.0.join("errors");
        let mut command = project.command();
        command.env("TZ", "UTC").args(["-j2", "-p"]);
        if keep {
            command.arg("-k");
        }
        command.args(["good", "fail"]);
        if consume {
            command.arg("consume");
        }
        let output = command
            .stderr(File::create(&errors).unwrap())
            .output()
            .unwrap();
        let stderr = fs::read_to_string(errors).unwrap();
        assert_eq!(output.status.code(), Some(2), "{stderr}");
        assert!(stderr.contains("fail] Error 7"), "{stderr}");
        assert_eq!(
            stderr.contains("Waiting for unfinished jobs"),
            !keep,
            "{stderr}"
        );
        assert_eq!(
            fs::metadata(project.0.join("good")).unwrap().mtime(),
            1_700_000_002
        );
        assert_eq!(project.0.join("consume").exists(), consume);
        let stdout = String::from_utf8(output.stdout).unwrap();
        let (_, entry) = stdout.split_once("\ngood:\n").unwrap();
        let (entry, _) = entry.split_once("\n\n").unwrap();
        let expected = if consume {
            "#  Last modified 2023-11-14 22:13:22"
        } else {
            "#  Modification time never checked."
        };
        assert!(entry.contains(expected), "{entry}");
    }
}

#[test]
fn stopped_parent_does_not_consume_a_drained_prerequisites_timestamp() {
    // Wait for the actual diagnostic so the worker cannot finish before the
    // missing sibling stops this scan. A recursive line also runs under -q.
    for (worker, flag, checked) in [
        ("active:", "", false),
        ("active:", "-q", false),
        ("active:", "-k", true),
        ("active other &:", "", true),
    ] {
        let makefile = format!(
            r#"all: active missing ; @touch wrong
{worker}
	+@i=0; until grep -q 'No rule' errors; do i=$$((i+1)); test "$$i" -lt 250 || exit 1; sleep 0.01; done; touch -d @1700000002 active
"#
        );
        let project = Project::new(makefile.as_bytes());
        let errors = project.0.join("errors");
        let mut command = project.command();
        command.env("TZ", "UTC").args(["-j2", "-p"]);
        if !flag.is_empty() {
            command.arg(flag);
        }
        let output = command
            .arg("all")
            .stderr(File::create(&errors).unwrap())
            .output()
            .unwrap();
        let stderr = fs::read_to_string(errors).unwrap();
        assert_eq!(output.status.code(), Some(2), "{stderr}");
        assert!(
            stderr.contains("No rule to make target 'missing'"),
            "{stderr}"
        );
        assert!(!project.0.join("wrong").exists());
        assert_eq!(
            fs::metadata(project.0.join("active")).unwrap().mtime(),
            1_700_000_002
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        let (_, entry) = stdout.split_once("\nactive:\n").unwrap();
        let (entry, _) = entry.split_once("\n\n").unwrap();
        assert!(entry.contains("#  Successfully updated."), "{entry}");
        let expected = if checked {
            "#  Last modified 2023-11-14 22:13:22"
        } else {
            "#  Modification time never checked."
        };
        assert!(entry.contains(expected), "{worker} {flag}: {entry}");
    }
}

#[test]
fn parallel_direct_goal_keeps_literal_and_repeated_inputs_around_a_shared_intermediate() {
    const BASE: u64 = 1_700_000_000;
    let before_scan = br#"i=0
while test ! -f middle.ready; do
    i=$((i+1))
    test "$i" -lt 250 || exit 1
    sleep 0.01
done
touch -d @1700000000 scan.ready
"#;
    for (inputs, expected) in [
        ("lit %.mid lit", "lit sample.mid|lit sample.mid lit"),
        ("%.mid %.mid", "sample.mid|sample.mid sample.mid"),
        ("%.mid lit", "sample.mid lit|sample.mid lit"),
    ] {
        for (visible, leaf_age) in [(true, 3), (false, 0)] {
            let write = "touch -d @1700000001 $@";
            let (start, finish) = if visible { (write, ":") } else { (":", write) };
            let makefile = format!(
                r#".PRECIOUS: %.mid
.SECONDEXPANSION:
.PHONY: before-scan release
before-scan: $$(shell /bin/sh before-scan.sh)
release: $$(shell test -f scan.ready && touch -d @1700000000 middle.release)
%.out: %.mid ; @touch -d @1700000002 $@
%.mid: %.in ; @{start}; touch middle.ready; i=0; while test ! -f middle.release; do i=$$((i+1)); test "$$i" -lt 250 || exit 1; sleep 0.01; done; {finish}
%.final %.twin &: {inputs} | release order ; @printf '%s|%s|%s|%s\n' '$^' '$+' '$|' '$?' > $@; touch -d @1700000004 $@ $*.twin
"#,
            );
            let project = Project::new(makefile.as_bytes());
            project.file("before-scan.sh", before_scan, BASE, 0);
            project.file("sample.in", b"input\n", BASE + leaf_age, 0);
            for name in ["sample.final", "sample.twin"] {
                project.file(name, b"previous\n", BASE + 1, 0);
            }
            for name in ["lit", "order"] {
                project.file(name, b"", BASE, 0);
            }
            let output = project
                .command()
                .args([
                    "-j2",
                    "--jobserver-style=pipe",
                    "sample.out",
                    "before-scan",
                    "sample.final",
                ])
                .output()
                .unwrap();
            assert!(output.status.success(), "{:?}", output.stderr);
            assert!(output.stderr.is_empty(), "{:?}", output.stderr);
            assert!(project.0.join("middle.release").exists());
            let contents = if leaf_age == 3 {
                format!("{expected}|release order|\n")
            } else {
                "previous\n".to_string()
            };
            assert_eq!(
                fs::read_to_string(project.0.join("sample.final")).unwrap(),
                contents
            );
            assert_eq!(
                fs::metadata(project.0.join("sample.twin")).unwrap().mtime(),
                (BASE + if leaf_age == 3 { 4 } else { 1 }) as i64
            );
        }
    }
}

#[test]
fn parallel_direct_goals_wait_for_the_final_clock_of_a_missing_intermediate() {
    const BASE: u64 = 1_700_000_000;
    let before_scan = br#"i=0
while test ! -f middle.ready; do
    i=$((i+1))
    test "$i" -lt 250 || exit 1
    sleep 0.01
done
test ! -e sample.mid && touch -d @1700000000 scan.ready
"#;
    for (leaf_age, middle_age, peer_ages, rebuilt) in [
        (0, 1, &[][..], false),
        (3, 1, &[], true),
        (0, 3, &[], true),
        (0, 1, &[Some(1)], false),
        (0, 1, &[Some(0)], true),
        (0, 1, &[None], true),
        (0, 1, &[Some(1), Some(5)], false),
        (0, 1, &[Some(0), Some(5)], true),
        (0, 1, &[Some(5), None], true),
        (0, 1, &[Some(5), Some(1), Some(5)], false),
        (0, 1, &[Some(5), Some(0), Some(5)], true),
        (0, 1, &[None, Some(5), None], true),
    ] {
        let suffixes = &["twin", "third", "fourth"][..peer_ages.len()];
        let mut rule = "%.final".to_string();
        let mut peers = String::new();
        for suffix in suffixes {
            rule.push_str(&format!(" %.{suffix}"));
            peers.push_str(&format!(" $*.{suffix}"));
        }
        rule.push_str(if suffixes.is_empty() { ":" } else { " &:" });
        let middle_time = BASE + middle_age;
        let makefile = format!(
            r#".PRECIOUS: %.mid
.SECONDEXPANSION:
.PHONY: before-scan release
before-scan: $$(shell /bin/sh before-scan.sh)
release: $$(shell test -f scan.ready && touch -d @1700000000 middle.release)
%.out: %.mid ; @touch -d @1700000002 $@
%.mid: %.in ; @touch -d @1700000000 middle.ready; i=0; while test ! -f middle.release; do i=$$((i+1)); test "$$i" -lt 250 || exit 1; sleep 0.01; done; touch -d @{middle_time} $@
{rule} %.mid | release ; @touch -d @1700000004 $@{peers}
"#,
        );
        let project = Project::new(makefile.as_bytes());
        project.file("before-scan.sh", before_scan, BASE, 0);
        project.file("sample.in", b"input\n", BASE + leaf_age, 0);
        project.file("sample.final", b"previous\n", BASE + 1, 0);
        for (suffix, age) in suffixes.iter().zip(peer_ages) {
            if let Some(age) = age {
                project.file(&format!("sample.{suffix}"), b"peer\n", BASE + age, 0);
            }
        }
        let output = project
            .command()
            .env("TZ", "UTC")
            .args([
                "-j2",
                "--jobserver-style=pipe",
                "-p",
                "sample.out",
                "before-scan",
                "sample.final",
            ])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        assert!(project.0.join("middle.release").exists());
        let expected = (BASE + if rebuilt { 4 } else { 1 }) as i64;
        assert_eq!(
            fs::metadata(project.0.join("sample.final"))
                .unwrap()
                .mtime(),
            expected
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        for (suffix, &age) in suffixes.iter().zip(peer_ages) {
            let name = format!("sample.{suffix}");
            let expected_age = if rebuilt { 4 } else { age.unwrap() };
            assert_eq!(
                fs::metadata(project.0.join(&name)).unwrap().mtime(),
                (BASE + expected_age) as i64
            );
            if !rebuilt {
                let (_, peer) = stdout.split_once(&format!("\n{name}:")).unwrap();
                let (peer, _) = peer.split_once("\n\n").unwrap();
                assert!(
                    peer.contains("#  Dependencies recipe running (THIS IS A BUG)."),
                    "{peer}"
                );
                let seconds = 20 + expected_age;
                assert!(
                    peer.contains(&format!("#  Last modified 2023-11-14 22:13:{seconds}")),
                    "{peer}"
                );
            }
        }
    }
}

#[test]
fn parallel_direct_goal_opens_the_directory_for_a_completed_inferred_prerequisite() {
    let makefile = b".SECONDEXPANSION:\n.PHONY: before-scan\n\
        before-scan: $$(shell touch -d @1700000000 scan.ready)\n\
        %.out: %.mid ; @touch unexpected\n\
        %.final: %.mid ; @touch unexpected\n\
        %.mid: %.in ; @touch unexpected\n";
    let project = Project::new(makefile);
    for (name, time) in [
        ("sample.in", 1_700_000_000),
        ("sample.mid", 1_700_000_001),
        ("sample.out", 1_700_000_002),
        ("sample.final", 1_700_000_005),
    ] {
        project.file(name, b"existing\n", time, 0);
    }
    let output = project
        .command()
        .args([
            "-j2",
            "--jobserver-style=pipe",
            "-p",
            "sample.out",
            "before-scan",
            "sample.final",
        ])
        .output()
        .unwrap();
    assert!(output.status.success(), "{:?}", output.stderr);
    assert!(project.0.join("scan.ready").exists());
    assert!(!project.0.join("unexpected").exists());
    let stdout = String::from_utf8(output.stdout).unwrap();
    assert!(
        stdout.lines().any(|line| line.starts_with("# . (device ")
            && line.ends_with(": No files, no impossibilities so far.")),
        "{stdout}"
    );
}

#[test]
fn parallel_direct_goal_opens_the_directory_for_a_declared_prerequisite() {
    let makefile = b".SECONDEXPANSION:\n.PHONY: before-scan\n\
        before-scan: $$(shell touch -d @1700000000 scan.ready)\n\
        sample.mid: sample.in ; @touch unexpected\n\
        %.final: %.mid ; @touch unexpected\n";
    let project = Project::new(makefile);
    project.file("sample.in", b"input\n", 1_700_000_000, 0);
    project.file("sample.mid", b"intermediate\n", 1_700_000_001, 0);
    project.file("sample.final", b"existing\n", 1_700_000_005, 0);
    let output = project
        .command()
        .args([
            "-j2",
            "--jobserver-style=pipe",
            "-p",
            "before-scan",
            "sample.final",
        ])
        .output()
        .unwrap();
    assert!(output.status.success(), "{:?}", output.stderr);
    assert!(project.0.join("scan.ready").exists());
    assert!(!project.0.join("unexpected").exists());
    let stdout = String::from_utf8(output.stdout).unwrap();
    assert!(
        stdout.lines().any(|line| line.starts_with("# . (device ")
            && line.ends_with(": No files, no impossibilities so far.")),
        "{stdout}"
    );
}

#[test]
fn parallel_declared_prerequisite_observes_the_directory_before_name_search() {
    let makefile = b".SECONDEXPANSION:\n.PHONY: before-scan\n\
        before-scan: $$(shell touch -d @1700000000 scan.ready)\n\
        sample.mid: sample.in ; @touch unexpected\n\
        %.final: %.mid ; @printf '%s\\n' '$<' > $@; touch -d @1700000004 $@\n";
    for retain_search_path in [false, true] {
        let mut source = b"VPATH := lib\n".to_vec();
        if retain_search_path {
            source.extend_from_slice(b"GPATH := lib\n");
        }
        source.extend_from_slice(makefile);
        let project = Project::new(&source);
        fs::create_dir(project.0.join("lib")).unwrap();
        project.file("lib/sample.in", b"input\n", 1_700_000_000, 0);
        project.file("lib/sample.mid", b"existing\n", 1_700_000_001, 0);
        let output = project
            .command()
            .args([
                "-j2",
                "--jobserver-style=pipe",
                "-p",
                "before-scan",
                "sample.final",
            ])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(project.0.join("scan.ready").exists());
        assert!(!project.0.join("sample.mid").exists());
        assert!(!project.0.join("unexpected").exists());
        assert_eq!(
            fs::read(project.0.join("sample.final")).unwrap(),
            b"lib/sample.mid\n"
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(
            stdout.lines().any(|line| line.starts_with("# . (device ")
                && line.ends_with(": No files, no impossibilities so far.")),
            "{stdout}"
        );
    }
}

#[test]
fn parallel_stop_retains_the_waiting_parent_and_unread_implicit_search_directory() {
    let makefile = b".PRECIOUS: %.mid\n.PHONY: all outer done\n\
        outer: all\n\
        all: sample.out .WAIT sample.final .WAIT done\n\
        done: ; @touch unexpected\n\
        %.out %.peer &: %.mid ; @touch -d @1700000002 $*.out $*.peer; touch -d @1700000003 $<\n\
        %.mid: %.in ; @touch -d @1700000001 $@\n\
        %.final: %.mid ; @printf '%s|%s\\n' '$?' '$^' > $@; touch -d @1700000004 $@; false\n";
    for physical_input in [false, true] {
        let project = Project::new(makefile);
        if physical_input {
            project.file("sample.in", b"input\n", 1_700_000_000, 0);
        }
        project.file("sample.final", b"previous\n", 1_700_000_005, 0);
        let output = project
            .command()
            .env("TZ", "UTC0")
            .args([
                "-j2",
                "--jobserver-style=pipe",
                "-p",
                "-W",
                "sample.in",
                "outer",
            ])
            .output()
            .unwrap();
        assert_eq!(output.status.code(), Some(2));
        assert_eq!(
            String::from_utf8(output.stderr).unwrap(),
            "rmake: *** [Makefile:8: sample.final] Error 1\n"
        );
        assert_eq!(
            fs::read(project.0.join("sample.final")).unwrap(),
            b"|sample.mid\n"
        );
        assert_eq!(
            fs::metadata(project.0.join("sample.final"))
                .unwrap()
                .mtime(),
            1_700_000_004
        );
        assert!(!project.0.join("unexpected").exists());
        let stdout = String::from_utf8(output.stdout).unwrap();
        for target in ["all:", "outer:"] {
            let block: Vec<_> = stdout
                .lines()
                .skip_while(|line| !line.starts_with(target))
                .take_while(|line| !line.is_empty())
                .collect();
            assert!(
                block.contains(&"#  File has not been updated."),
                "{block:?}"
            );
            assert!(
                block.contains(&"#  Dependencies recipe running (THIS IS A BUG)."),
                "{block:?}"
            );
        }
        assert!(
            stdout.lines().any(|line| line.starts_with("# . (device ")
                && line.ends_with(": No files, no impossibilities so far.")),
            "{stdout}"
        );
    }
}

#[test]
fn keep_going_observes_the_local_output_of_a_failed_shared_intermediate_consumer() {
    let makefile = b"VPATH := lib\n.PRECIOUS: %.mid\n.PHONY: all\n\
        all: sample.out .WAIT sample.final\n\
        %.out %.peer &: %.mid ; @touch -d @1700000002 $*.out $*.peer; touch -d @1700000003 $<\n\
        %.mid: %.in ; @touch -d @1700000001 $@\n\
        %.final: %.mid ; @touch -d @1700000004 $@; false\n";
    for keep_going in [false, true] {
        let project = Project::new(makefile);
        fs::create_dir(project.0.join("lib")).unwrap();
        project.file("lib/sample.in", b"input\n", 1_700_000_000, 0);
        project.file("sample.final", b"previous\n", 1_700_000_005, 0);
        let mut command = project.command();
        command
            .env("TZ", "UTC0")
            .args(["-j1", "-p", "--shuffle=reverse", "-W", "sample.in"]);
        if keep_going {
            command.arg("-k");
        }
        let output = command.arg("all").output().unwrap();
        assert_eq!(output.status.code(), Some(2), "{:?}", output.stderr);
        assert_eq!(
            fs::metadata(project.0.join("sample.final"))
                .unwrap()
                .mtime(),
            1_700_000_004,
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        let failed_clock = stdout
            .lines()
            .skip_while(|line| !line.starts_with("sample.final:"))
            .take_while(|line| !line.is_empty())
            .find(|line| {
                line.starts_with("#  Last modified ")
                    || *line == "#  Modification time never checked."
            });
        let expected_clock = if keep_going {
            "#  Last modified 2023-11-14 22:13:24"
        } else {
            "#  Modification time never checked."
        };
        assert_eq!(failed_clock, Some(expected_clock), "{stdout}");
    }
}

#[test]
fn parallel_stop_keeps_only_the_active_double_colon_branch_waiting() {
    let makefile = b".PRECIOUS: %.mid\n.PHONY: all outer wrapper tail\n\
        outer: wrapper\n\
        wrapper:: ; @touch -d @1700000000 wrapper\n\
        wrapper:: all ; @touch unexpected\n\
        wrapper:: tail\n\
        tail: ; @touch unexpected\n\
        all: sample.out .WAIT sample.final\n\
        %.out %.peer &: %.mid ; @touch -d @1700000002 $*.out $*.peer; touch -d @1700000003 $<\n\
        %.mid: %.in ; @touch -d @1700000001 $@\n\
        %.final: %.mid ; @touch -d @1700000004 $@; false\n";
    let project = Project::new(makefile);
    project.file("sample.final", b"previous\n", 1_700_000_005, 0);
    let output = project
        .command()
        .env("TZ", "UTC0")
        .args([
            "-j2",
            "--jobserver-style=pipe",
            "-p",
            "-W",
            "sample.in",
            "outer",
        ])
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(2), "{:?}", output.stderr);
    assert_eq!(
        fs::metadata(project.0.join("wrapper")).unwrap().mtime(),
        1_700_000_000
    );
    assert!(!project.0.join("unexpected").exists());
    let stdout = String::from_utf8(output.stdout).unwrap();
    let blocks: Vec<_> = stdout
        .split("\n\n")
        .filter(|block| block.starts_with("wrapper::"))
        .collect();
    let [completed, waiting, dormant] = blocks.as_slice() else {
        panic!("expected three wrapper branches, got {blocks:?}");
    };
    let waiting_status = "#  Dependencies recipe running (THIS IS A BUG).";
    assert!(
        completed.contains("#  Successfully updated."),
        "{completed}"
    );
    assert!(
        waiting.contains("#  File has not been updated."),
        "{waiting}"
    );
    assert!(waiting.contains(waiting_status), "{waiting}");
    assert!(
        dormant.contains("#  File has not been updated."),
        "{dormant}"
    );
    assert!(!dormant.contains(waiting_status), "{dormant}");
    let outer = stdout
        .split("\n\n")
        .find(|block| block.starts_with("outer:"));
    assert!(
        outer.is_some_and(|block| block.contains(waiting_status)),
        "{outer:?}"
    );
}

#[test]
fn parallel_keep_going_observes_the_failed_consumer_before_the_next_prerequisite() {
    let makefile = b".PRECIOUS: %.mid\n.PHONY: all done\n\
        all: sample.out .WAIT sample.final .WAIT done\n\
        done: ; @touch -d @1700000006 sample.final\n\
        %.out %.peer &: %.mid ; @touch -d @1700000002 $*.out $*.peer; touch -d @1700000003 $<\n\
        %.mid: %.in ; @touch -d @1700000001 $@\n\
        %.final: %.mid ; @touch -d @1700000004 $@; false\n";
    for delete_on_error in [false, true] {
        let mut source = makefile.to_vec();
        if delete_on_error {
            source.extend_from_slice(b".DELETE_ON_ERROR:\n");
        }
        let project = Project::new(&source);
        project.file("sample.final", b"previous\n", 1_700_000_005, 0);
        let output = project
            .command()
            .env("TZ", "UTC0")
            .args([
                "-j2",
                "--jobserver-style=pipe",
                "-kp",
                "-W",
                "sample.in",
                "all",
            ])
            .output()
            .unwrap();
        assert_eq!(output.status.code(), Some(2), "{:?}", output.stderr);
        assert_eq!(
            fs::metadata(project.0.join("sample.final"))
                .unwrap()
                .mtime(),
            1_700_000_006
        );
        let stdout = String::from_utf8(output.stdout).unwrap();
        let block: Vec<_> = stdout
            .lines()
            .skip_while(|line| !line.starts_with("sample.final:"))
            .take_while(|line| !line.is_empty())
            .collect();
        let expected = if delete_on_error {
            "#  File does not exist."
        } else {
            "#  Last modified 2023-11-14 22:13:24"
        };
        assert!(block.contains(&expected), "{block:?}");
        assert!(block.contains(&"#  Failed to be updated."), "{block:?}");
    }
}

#[test]
fn database_records_an_unvisited_assumed_new_implicit_input() {
    for (search, input, assumed_new, rule, statistics) in [
        (
            "VPATH := lib",
            "lib/sample.in",
            "sample.in",
            "%.out %.peer &: %.mid",
            "# Load=10/1024=1%, Rehash=0, Collisions=0/48=0%",
        ),
        (
            "",
            "sample.in",
            "sample.in",
            "%.out: %.mid lit | order",
            "# Load=11/1024=1%, Rehash=0, Collisions=0/42=0%",
        ),
        (
            "VPATH := lib",
            "lib/sample.in",
            "sample.mid",
            "%.out %.peer &: %.mid",
            "# Load=10/1024=1%, Rehash=0, Collisions=0/49=0%",
        ),
        (
            "",
            "sample.in",
            "sample.mid",
            "%.out: %.mid lit | order",
            "# Load=11/1024=1%, Rehash=0, Collisions=0/41=0%",
        ),
    ] {
        let makefile = format!(
            "{search}\n.PHONY: all done\nall: sample.out .WAIT done\n\
                done: ; @$(eval MAKEFLAGS += -p):\n\
                {rule} ; @touch -d @1700000002 $*.out $*.peer\n\
                %.mid: %.in ; @touch -d @1700000001 $@\n",
        );
        let project = Project::new(makefile.as_bytes());
        fs::create_dir(project.0.join("lib")).unwrap();
        for name in [input, "lit", "order"] {
            project.file(name, b"fixture\n", 1_700_000_000, 0);
        }
        let result = project.run(&[
            OsStr::new("-j2"),
            OsStr::new("-W"),
            OsStr::new(assumed_new),
            OsStr::new("all"),
        ]);
        assert!(result.status.success(), "{search}: {:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{search}: {:?}", result.stderr);
        let stdout = String::from_utf8(result.stdout).unwrap();
        assert!(
            stdout.contains(&format!("# files hash-table stats:\n{statistics}")),
            "{search}: {stdout}"
        );
        assert!(project.0.join("sample.out").is_file());
        assert!(project.0.join(input).is_file());
    }
}

#[test]
fn database_records_an_unvisited_assumed_old_local_implicit_input() {
    for (mention, pattern, recipe, statistics) in [
        (
            "unused: sample.in",
            "%.out: %.mid",
            "touch -d @1700000003 $@",
            "# Load=10/1024=1%, Rehash=0, Collisions=0/37=0%",
        ),
        (
            "",
            "%.out %.peer &: %.mid",
            "touch -d @1700000003 $*.out $*.peer",
            "# Load=10/1024=1%, Rehash=0, Collisions=0/36=0%",
        ),
    ] {
        let makefile = format!(
            "{mention}\n.PHONY: all done\nall: sample.out\n\
                done: ; @$(eval MAKEFLAGS += -p):\n\
                {pattern} ; @{recipe}\n\
                %.mid: %.in ; @touch -d @1700000001 $@\n",
        );
        let project = Project::new(makefile.as_bytes());
        project.file("sample.in", b"existing input\n", 1_700_000_000, 0);

        let result = project
            .command()
            .args(["-p", "-o", "sample.in", "all"])
            .output()
            .unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        let stdout = String::from_utf8(result.stdout).unwrap();
        assert!(
            stdout.contains(&format!("# files hash-table stats:\n{statistics}")),
            "{stdout}"
        );
        assert_eq!(
            fs::read(project.0.join("sample.in")).unwrap(),
            b"existing input\n"
        );
        assert!(!project.0.join("sample.mid").exists());
    }
}

#[test]
fn database_records_a_stem_child_with_multiple_literal_prerequisites() {
    // Keep GNU Make's measured file-table lookup counts for each input
    // order, including the order-only prerequisite.
    for (prerequisites, lookups) in [("%.mid lit | order", 41), ("lit %.mid | order", 42)] {
        for print_at_startup in [false, true] {
            let source = format!(
                ".PHONY: all done\nall: sample.out .WAIT done\n\
                 done: ; @$(eval MAKEFLAGS += -p):\n\
                 %.out: {prerequisites} ; @:\n%.mid: %.in ; @:\n"
            );
            let project = Project::new(source.as_bytes());
            for name in ["sample.in", "lit", "order"] {
                project.file(name, b"", 1_700_000_000, 0);
            }

            let mut command = project.command();
            command.arg("-j1");
            if print_at_startup {
                command.arg("-p");
            }
            let result = command.arg("all").output().unwrap();
            assert!(result.status.success(), "{:?}", result.stderr);
            assert!(result.stderr.is_empty(), "{:?}", result.stderr);
            let stdout = String::from_utf8(result.stdout).unwrap();
            let expected = format!(
                "# files hash-table stats:\n# Load=11/1024=1%, Rehash=0, Collisions=0/{lookups}=0%"
            );
            assert!(stdout.contains(&expected), "{prerequisites:?}: {stdout}");
        }
    }
}

#[test]
fn database_records_multiple_stem_children_with_literal_prerequisites() {
    // Both invocation forms retain GNU Make's file and string lookup history.
    for (print_at_startup, string_lookups) in [(false, 44), (true, 41)] {
        let enable_print = if print_at_startup {
            ""
        } else {
            "$(eval MAKEFLAGS += -p)"
        };
        let source = format!(
            "%.final: literal %.mid %.aux | gate\n\
             \t@{enable_print}touch -d @1600000043.500 $@\n\
             %.mid: %.in\n\
             \t@touch -d @1600000040.125 $@\n\
             %.aux: %.in\n\
             \t@touch -d @1600000041.250 $@\n"
        );
        let project = Project::new(source.as_bytes());
        project.file("Makefile", source.as_bytes(), 1_600_000_000, 0);
        for name in ["x.in", "literal", "gate"] {
            project.file(name, b"", 1_600_000_000, 0);
        }

        let mut command = project.command();
        command.arg("-s");
        if print_at_startup {
            command.arg("-p");
        }
        let result = command.arg("x.final").output().unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        let stdout = String::from_utf8(result.stdout).unwrap();
        assert!(
            stdout.contains(
                "# files hash-table stats:\n# Load=9/1024=1%, Rehash=0, Collisions=0/40=0%"
            ),
            "{stdout}"
        );
        assert!(
            stdout.contains(&format!(
                "# strcache performance: lookups = {string_lookups} /"
            )),
            "{stdout}"
        );
        assert!(project.0.join("x.final").exists());
        assert!(!project.0.join("x.mid").exists());
        assert!(!project.0.join("x.aux").exists());
    }
}

#[test]
fn database_clears_an_inferred_leaf_marker_before_its_first_search() {
    let makefile = b"%.final: literal %.mid %.aux | gate\n\
                     \t@$(eval MAKEFLAGS += -p)touch -d @1600000043.500 $@\n\
                     %.mid: %.in ; @touch -d @1600000040.125 $@\n\
                     %.aux: %.in ; @touch -d @1600000041.250 $@\n";
    for (existing, missing, marker) in [("x.mid", "x.aux", false), ("x.aux", "x.mid", true)] {
        let project = Project::new(makefile);
        for name in ["x.in", "literal", "gate"] {
            project.file(name, b"input\n", 1_600_000_000, 0);
        }
        project.file(existing, b"preexisting\n", 1_600_000_001, 0);

        let result = project.command().args(["-s", "x.final"]).output().unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        let stdout = String::from_utf8(result.stdout).unwrap();
        let leaf = stdout
            .split_once("\nx.in:\n")
            .and_then(|(_, tail)| tail.split("\n\n").next())
            .expect("shared input file record");
        assert_eq!(
            leaf.contains("#  File is an intermediate prerequisite."),
            marker,
            "{existing}: {leaf}"
        );
        assert_eq!(fs::read(project.0.join("x.in")).unwrap(), b"input\n");
        assert_eq!(
            fs::read(project.0.join(existing)).unwrap(),
            b"preexisting\n"
        );
        assert!(project.0.join("x.final").is_file());
        assert!(!project.0.join(missing).exists());
    }
}

#[test]
fn database_retains_searched_stem_children_among_literal_prerequisites() {
    // Measured on GNU Make 4.4.1. A declaration at the searched spelling
    // already owns a file-table entry, but the child still looks up its input.
    // Enumerate source first. A selective search can otherwise stop at x.in
    // before reading either or both dot entries, depending on readdir order.
    for (route, declaration, files, strings) in [
        ("VPATH := source", "", 56, 48),
        ("VPATH := source", "source/x.in:\n", 57, 50),
        ("vpath %.in source", "", 44, 48),
        ("vpath %.in source", "source/x.in:\n", 45, 50),
    ] {
        for startup in [false, true] {
            let enable = if startup {
                ""
            } else {
                "$(eval MAKEFLAGS += -p)"
            };
            let source = format!(
                "files := $(wildcard source/*)\n{route}\n%.final: %.mid literal | %.aux\n\
                 \t@{enable}touch -d @1600000043.500 $@\n\
                 %.mid: %.in ; @touch -d @1600000040.125 $@\n\
                 %.aux: %.in ; @touch -d @1600000041.250 $@\n{declaration}"
            );
            let project = Project::new(source.as_bytes());
            fs::create_dir(project.0.join("source")).unwrap();
            project.file("source/x.in", b"input\n", 1_600_000_000, 0);
            project.file("literal", b"", 1_600_000_000, 0);

            let mut command = project.command();
            command.env("TZ", "UTC").arg("-s");
            if startup {
                command.arg("-p");
            }
            let result = command.arg("x.final").output().unwrap();
            assert!(result.status.success(), "{:?}", result.stderr);
            assert!(result.stderr.is_empty(), "{:?}", result.stderr);
            let stdout = String::from_utf8(result.stdout).unwrap();
            let file_stats = stdout.split_once("# files hash-table stats:\n").unwrap().1;
            assert!(
                file_stats
                    .lines()
                    .next()
                    .unwrap()
                    .contains(&format!("/{files}=")),
                "{stdout}"
            );
            let lookups = if startup { strings - 3 } else { strings };
            assert!(
                stdout.contains(&format!("# strcache performance: lookups = {lookups} /")),
                "{stdout}"
            );
            for (name, time) in [("x.mid", "12:27:20.125"), ("x.aux", "12:27:21.25")] {
                let record = stdout
                    .split_once(&format!("\n{name}: "))
                    .unwrap()
                    .1
                    .split("\n\n")
                    .next()
                    .unwrap();
                assert!(
                    record.contains(&format!("#  Last modified 2020-09-13 {time}\n")),
                    "{record}"
                );
                assert!(!project.0.join(name).exists());
            }
            assert!(project.0.join("x.final").is_file());
            assert_eq!(fs::read(project.0.join("source/x.in")).unwrap(), b"input\n");
        }
    }
}

#[test]
fn first_sibling_observes_a_searched_input_before_inspecting_it_as_missing() {
    for route in ["VPATH := source", "vpath %.in source"] {
        let source = format!(
            "{route}\n%.final: %.mid literal | %.aux\n\
             \t@$(eval MAKEFLAGS += -p)touch $@\n\
             %.mid: %.in ; @printf '%s\\n' '$<' > $@\n\
             %.aux: %.in ; @touch $@\n"
        );
        let project = Project::new(source.as_bytes());
        fs::create_dir(project.0.join("source")).unwrap();
        project.file("source/x.in", b"input\n", 1_600_000_000, 0);
        project.file("literal", b"", 1_600_000_000, 0);
        project.file("x.mid", b"stale\n", 1_599_999_999, 0);
        let result = project.command().args(["-s", "x.final"]).output().unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        assert_eq!(fs::read(project.0.join("x.mid")).unwrap(), b"source/x.in\n");
        assert!(!project.0.join("x.aux").exists());
        let stdout = String::from_utf8(result.stdout).unwrap();
        let input = stdout
            .split_once("\nsource/x.in:\n")
            .unwrap()
            .1
            .split("\n\n")
            .next()
            .unwrap();
        assert!(
            !input.contains("#  File is an intermediate prerequisite."),
            "{input}"
        );
    }
}

#[test]
fn implicit_rules_reenter_a_searched_leaf_before_reusing_its_timestamp() {
    // Read all directory entries before comparing exact string-cache counts.
    for (route, files, strings) in [
        ("VPATH := source", 47, 51),
        ("vpath %.in source", 41, 48),
        ("vpath %.in other:source", 45, 56),
    ] {
        for refresh in [false, true] {
            let update = if refresh {
                "touch -d @1600000002 $<; "
            } else {
                ""
            };
            let source = format!(
                "files := $(wildcard source/*)\n{route}\nall: x.a x.b\n\t@$(eval MAKEFLAGS += -p):\n\
                 %.a: %.in\n\t@{update}printf \"%s\\n\" \"$<\" > $@; touch -d @1600000003 $@\n\
                 %.b: %.in\n\t@printf \"%s\\n\" \"$<\" > $@; touch -d @1600000004 $@\n"
            );
            let project = Project::new(source.as_bytes());
            fs::create_dir(project.0.join("source")).unwrap();
            if route.contains("other:") {
                fs::create_dir(project.0.join("other")).unwrap();
            }
            project.file("source/x.in", b"source", 1_600_000_000, 0);
            project.file("x.b", b"existing\n", 1_600_000_001, 0);

            let result = project.command().args(["-s", "all"]).output().unwrap();
            assert!(result.status.success(), "{:?}", result.stderr);
            assert!(result.stderr.is_empty(), "{:?}", result.stderr);
            let stdout = String::from_utf8(result.stdout).unwrap();
            assert_eq!(fs::read(project.0.join("x.a")).unwrap(), b"source/x.in\n");
            let expected: &[u8] = if refresh {
                b"source/x.in\n"
            } else {
                b"existing\n"
            };
            assert_eq!(fs::read(project.0.join("x.b")).unwrap(), expected);
            assert_eq!(stdout.matches("\nsource/x.in:\n").count(), 1, "{stdout}");
            assert!(!stdout.contains("\nx.in:\n"));
            assert!(
                stdout.contains(&format!(
                    "# files hash-table stats:\n# Load=7/1024=1%, Rehash=0, Collisions=0/{files}=0%"
                )),
                "{stdout}"
            );
            assert!(
                stdout.contains(&format!("# strcache performance: lookups = {strings} /")),
                "{stdout}"
            );
        }
    }
}

#[test]
fn later_implicit_edges_keep_distinct_vpath_inputs_when_search_order_changes() {
    for route in ["VPATH := alt:source", "vpath %.in alt:source"] {
        let source = format!(
            "{route}\nall: x.a x.b x.c x.d\n\t@$(eval MAKEFLAGS += -p):\n\
             %.a: %.in ; @printf '%s' '$<' > $@\n\
             %.b: %.in ; @printf '%s' '$<' > $@; printf earlier > alt/x.in\n\
             %.c: %.in ; @printf '%s' '$<' > $@; printf local > x.in\n\
             %.d: %.in ; @printf '%s' '$<' > $@\n"
        );
        let project = Project::new(source.as_bytes());
        fs::create_dir(project.0.join("source")).unwrap();
        fs::create_dir(project.0.join("alt")).unwrap();
        project.file("source/x.in", b"original", 1_600_000_000, 0);
        let result = project.command().args(["-s", "all"]).output().unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        let stdout = String::from_utf8(result.stdout).unwrap();
        for (target, input) in [
            ("x.a", "source/x.in"),
            ("x.b", "source/x.in"),
            ("x.c", "alt/x.in"),
            ("x.d", "x.in"),
        ] {
            assert_eq!(fs::read(project.0.join(target)).unwrap(), input.as_bytes());
            assert!(
                stdout.contains(&format!("\n{target}: {input}\n")),
                "{stdout}"
            );
        }
        for (leaf, content) in [
            ("source/x.in", "original"),
            ("alt/x.in", "earlier"),
            ("x.in", "local"),
        ] {
            assert_eq!(fs::read(project.0.join(leaf)).unwrap(), content.as_bytes());
            assert_eq!(
                stdout.matches(&format!("\n{leaf}:\n")).count(),
                1,
                "{stdout}"
            );
        }
    }
}

#[test]
fn reentered_implicit_rules_bind_each_normal_and_order_only_input() {
    let source = b"VPATH := alt:source\n\
                   all: x.a x.b x.c ; @$(eval MAKEFLAGS += -p):\n\
                   %.a: %.in %.in | %.aux\n\
                   \t@printf earlier > alt/x.in; printf '%s' '$<|$^|$+|$|' > $@\n\
                   %.b: %.aux %.in %.in | %.gate\n\
                   \t@printf local > x.in; printf '%s' '$<|$^|$+|$|' > $@\n\
                   %.c: %.aux | %.in %.in %.gate\n\
                   \t@printf '%s' '$<|$^|$+|$|' > $@\n";
    let project = Project::new(source);
    fs::create_dir(project.0.join("source")).unwrap();
    fs::create_dir(project.0.join("alt")).unwrap();
    for name in ["source/x.in", "source/x.aux", "source/x.gate"] {
        project.file(name, b"original", 1_600_000_000, 0);
    }
    let result = project.command().args(["-s", "all"]).output().unwrap();
    assert!(result.status.success(), "{:?}", result.stderr);
    assert!(result.stderr.is_empty(), "{:?}", result.stderr);
    let stdout = String::from_utf8(result.stdout).unwrap();
    for (target, prerequisites, automatic) in [
        (
            "x.a",
            "source/x.in source/x.in | source/x.aux",
            "source/x.in|source/x.in|source/x.in source/x.in|source/x.aux",
        ),
        (
            "x.b",
            "source/x.aux alt/x.in alt/x.in | source/x.gate",
            "source/x.aux|source/x.aux alt/x.in|source/x.aux alt/x.in alt/x.in|source/x.gate",
        ),
        (
            "x.c",
            "source/x.aux | x.in x.in source/x.gate",
            "source/x.aux|source/x.aux|source/x.aux|x.in source/x.gate",
        ),
    ] {
        assert_eq!(
            fs::read(project.0.join(target)).unwrap(),
            automatic.as_bytes()
        );
        assert!(
            stdout.contains(&format!("\n{target}: {prerequisites}\n")),
            "{stdout}"
        );
    }
}

#[test]
fn accepted_implicit_rule_collects_bindings_from_different_previous_owners() {
    let project = Project::new(
        b"VPATH := source\n\
          all: x.a x.b x.c ; @$(eval MAKEFLAGS += -p):\n\
          %.a: %.in %.aux ; @printf local > x.in; printf '%s' '$^' > $@\n\
          %.b: %.in %.absent ; @printf unused > $@\n\
          %.b: %.gate ; @printf '%s' '$<' > $@\n\
          %.c: %.in %.aux | %.gate ; @printf '%s' '$^|$|' > $@\n",
    );
    fs::create_dir(project.0.join("source")).unwrap();
    for name in ["source/x.in", "source/x.aux", "source/x.gate"] {
        project.file(name, b"original", 1_600_000_000, 0);
    }
    let result = project.command().args(["-s", "all"]).output().unwrap();
    assert!(result.status.success(), "{:?}", result.stderr);
    assert!(result.stderr.is_empty(), "{:?}", result.stderr);
    let stdout = String::from_utf8(result.stdout).unwrap();
    for (name, automatic) in [
        ("x.a", "source/x.in source/x.aux"),
        ("x.b", "source/x.gate"),
        ("x.c", "x.in source/x.aux|source/x.gate"),
    ] {
        assert_eq!(
            fs::read(project.0.join(name)).unwrap(),
            automatic.as_bytes()
        );
        let prerequisites = automatic.replace('|', " | ");
        assert!(
            stdout.contains(&format!("\n{name}: {prerequisites}\n")),
            "{stdout}"
        );
    }
}

#[test]
fn declared_prerequisites_follow_the_record_bound_before_a_later_implicit_search() {
    for route in [
        "VPATH := alt:source",
        "vpath %.in alt:source\nvpath %.aux source",
    ] {
        let source = format!(
            "{route}\n\
             all: x.in x.a x.b x.c x.d x.e x.in | x.aux\n\
             \t@$(eval MAKEFLAGS += -p)printf '%s' '$+|$|' > $@\n\
             x.a: x.in ; @printf earlier > alt/x.in; printf '%s' '$<' > $@\n\
             %.b: %.in %.aux ; @printf local > x.aux; printf '%s' '$^' > $@\n\
             x.c: x.aux ; @printf '%s' '$<' > $@\n\
             %.d: %.aux %.in ; @printf '%s' '$^' > $@\n\
             x.e: x.in x.aux ; @printf '%s' '$^' > $@\n\
             unused: x.in | x.aux\n"
        );
        let project = Project::new(source.as_bytes());
        for dir in ["alt", "source"] {
            fs::create_dir(project.0.join(dir)).unwrap();
        }
        for name in ["source/x.in", "source/x.aux"] {
            project.file(name, b"original", 1_600_000_000, 0);
        }
        let result = project.command().args(["-s", "all"]).output().unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        let stdout = String::from_utf8(result.stdout).unwrap();
        for (target, inputs) in [
            ("x.a", "source/x.in"),
            ("x.b", "alt/x.in source/x.aux"),
            ("x.c", "source/x.aux"),
            ("x.d", "x.aux alt/x.in"),
            ("x.e", "source/x.in source/x.aux"),
            (
                "all",
                "source/x.in x.a x.b x.c x.d x.e source/x.in|source/x.aux",
            ),
        ] {
            assert_eq!(fs::read(project.0.join(target)).unwrap(), inputs.as_bytes());
            let names = inputs.replace('|', " | ");
            assert!(
                stdout.contains(&format!("\n{target}: {names}\n")),
                "{stdout}"
            );
        }
        assert!(
            stdout.contains("\nunused: source/x.in | source/x.aux\n"),
            "{stdout}"
        );
    }
}

#[test]
fn implicit_rules_search_literal_inputs_when_the_rule_is_selected() {
    let project = Project::new(
        b"vpath %.in alt:source\n\
          all: x.a x.b x.c x.d\n\
          x.a: x.in ; @printf earlier > alt/x.in; printf '%s' '$<' > $@\n\
          %.b: x.in ; @printf local > x.in; printf '%s' '$<' > $@\n\
          %.c: x.in x.in ; @printf '%s' '$+' > $@\n\
          x.d: x.in ; @printf unexpected > $@\n",
    );
    fs::create_dir(project.0.join("source")).unwrap();
    fs::create_dir(project.0.join("alt")).unwrap();
    project.file("source/x.in", b"original", 1_600_000_000, 0);
    for target in ["x.b", "x.c", "x.d"] {
        project.file(target, b"existing", 1_600_000_001, 0);
    }
    let result = project.command().args(["-s", "all"]).output().unwrap();
    assert!(result.status.success(), "{:?}", result.stderr);
    assert!(result.stdout.is_empty(), "{:?}", result.stdout);
    assert!(result.stderr.is_empty(), "{:?}", result.stderr);
    for (target, contents) in [
        ("x.a", "source/x.in"),
        ("x.b", "alt/x.in"),
        ("x.c", "x.in x.in"),
        ("x.d", "existing"),
    ] {
        assert_eq!(
            fs::read(project.0.join(target)).unwrap(),
            contents.as_bytes()
        );
    }
}

#[test]
fn prebound_inputs_survive_copied_group_recipes_and_queued_double_colon_branches() {
    let project = Project::new(
        b"VPATH := source\n\
          all:: x.in group x.c x.in\n\
          \t@$(eval MAKEFLAGS += -p)printf '%s' '$+' > head\n\
          all:: x.in\n\
          a%: %.seed ; @printf '%s' '$+' > tail\n\
          group peer &: x.in x.a x.b x.in\n\
          \t@printf '%s' '$+' > group; touch peer\n\
          x.a peer.a &: x.in ; @printf new > x.in; printf '%s' '$<' > x.a; touch peer.a\n\
          %.b: %.in ; @printf '%s' '$<' > $@\n\
          x.c:: x.in ; @printf '%s' '$<' > first\n\
          x.c:: x.in x.in ; @printf '%s' '$+' > second\n",
    );
    fs::create_dir(project.0.join("source")).unwrap();
    project.file("ll.seed", b"seed", 1_600_000_000, 0);
    project.file("source/x.in", b"original", 1_600_000_000, 0);
    let result = project.command().args(["-s", "all"]).output().unwrap();
    assert!(result.status.success(), "{:?}", result.stderr);
    assert!(result.stderr.is_empty(), "{:?}", result.stderr);
    let stdout = String::from_utf8(result.stdout).unwrap();
    for (file, inputs) in [
        ("head", "source/x.in group x.c source/x.in"),
        ("tail", "ll.seed source/x.in"),
        ("group", "source/x.in x.a x.b source/x.in"),
        ("x.a", "source/x.in"),
        ("x.b", "x.in"),
        ("first", "source/x.in"),
        ("second", "source/x.in source/x.in"),
    ] {
        assert_eq!(fs::read(project.0.join(file)).unwrap(), inputs.as_bytes());
    }
    for declaration in [
        "all:: ll.seed source/x.in",
        "peer: source/x.in x.a x.b source/x.in",
        "x.b: x.in",
        "x.c:: source/x.in source/x.in",
    ] {
        assert!(stdout.contains(&format!("\n{declaration}\n")), "{stdout}");
    }
}

#[test]
fn a_literal_implicit_input_only_marks_an_inferred_child_explicit() {
    for (first, later, intermediate) in [
        ("%.a: x.in", "%.b: %.in", true),
        ("%.a: %.in", "%.b: x.in", false),
        ("x.a: x.in", "%.b: %.in", false),
    ] {
        let source = format!(
            "all: x.a x.b ; @$(eval MAKEFLAGS += -p):\n\
             {first} ; @printf '%s' '$<' > $@\n\
             {later} ; @printf '%s' '$<' > $@\n"
        );
        let project = Project::new(source.as_bytes());
        project.file("x.in", b"original", 1_600_000_000, 0);
        let result = project.command().args(["-s", "all"]).output().unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        for target in ["x.a", "x.b"] {
            assert_eq!(fs::read(project.0.join(target)).unwrap(), b"x.in");
        }
        assert_eq!(fs::read(project.0.join("x.in")).unwrap(), b"original");
        let stdout = String::from_utf8(result.stdout).unwrap();
        let (_, leaf) = stdout.split_once("\nx.in:\n").unwrap();
        let (leaf, _) = leaf.split_once("\n\n").unwrap();
        assert_eq!(
            leaf.contains("#  File is an intermediate prerequisite."),
            intermediate,
            "{leaf}"
        );
    }
}

#[test]
fn later_implicit_rules_recheck_inputs_in_restored_target_directories() {
    for (change, selected) in [
        (":", None),
        ("touch -d @1600000002 $<", Some("source/d/sub/x.in")),
        (
            "touch -d @1600000002 alt/d/sub/x.in",
            Some("alt/d/sub/x.in"),
        ),
        ("touch -d @1600000002 d/sub/x.in", Some("d/sub/x.in")),
    ] {
        let source = format!(
            "vpath %.in alt:source\n\
             all: d/sub/x.a d/sub/x.b\n\
             %.a: %.in ; @{change}; printf '%s' '$<' > $@\n\
             d/sub/%.b: d/sub/%.in ; @printf '%s' '$<|$?' > $@\n"
        );
        let project = Project::new(source.as_bytes());
        for dir in ["d/sub", "alt/d/sub", "source/d/sub"] {
            fs::create_dir_all(project.0.join(dir)).unwrap();
        }
        project.file("source/d/sub/x.in", b"input", 1_600_000_000, 0);
        project.file("d/sub/x.b", b"current", 1_600_000_001, 0);
        let result = project
            .command()
            .args(["-s", "-p", "all"])
            .output()
            .unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        let stdout = String::from_utf8(result.stdout).unwrap();
        let expected =
            selected.map_or_else(|| "current".to_owned(), |input| format!("{input}|{input}"));
        assert_eq!(
            fs::read(project.0.join("d/sub/x.a")).unwrap(),
            b"source/d/sub/x.in"
        );
        assert_eq!(
            fs::read(project.0.join("d/sub/x.b")).unwrap(),
            expected.as_bytes()
        );
        let selected = selected.unwrap_or("source/d/sub/x.in");
        assert!(
            stdout.contains("\nd/sub/x.a: source/d/sub/x.in\n"),
            "{stdout}"
        );
        assert!(
            stdout.contains(&format!("\nd/sub/x.b: {selected}\n")),
            "{stdout}"
        );
        assert_eq!(
            stdout.matches("\nsource/d/sub/x.in:\n").count(),
            1,
            "{stdout}"
        );
    }
}

#[test]
fn database_observes_a_nested_implicit_child_with_literal_or_declared_inputs() {
    for (route, child, leaf, later, files, strings) in [
        ("VPATH := source", "%.mid", "x.in", "%.last: %.in", 61, 59),
        ("vpath %.in source", "%.mid", "%.in", "x.last: x.in", 41, 44),
        ("VPATH := source", "x.mid", "%.in", "%.last: %.in", 61, 59),
        ("vpath %.in source", "x.mid", "x.in", "x.last: x.in", 41, 44),
        ("vpath %.in source", "%.mid", "%.in", "%.last: %.in", 47, 53),
    ] {
        // Read the entire search directory so readdir order cannot
        // change the number of string-cache lookups.
        let source = format!(
            "files := $(wildcard source/*)\n{route}\nall: x.out x.last ; @$(eval MAKEFLAGS += -p):\n\
             %.out: {child} ; @cat $< > $@\n\
             %.mid: {leaf} ; @printf \"%s\" \"$<\" > $@; touch -d @1600000002.125 $@\n\
             {later} ; @printf \"%s\" \"$<\" > $@\n"
        );
        let project = Project::new(source.as_bytes());
        fs::create_dir(project.0.join("source")).unwrap();
        project.file("source/x.in", b"original", 1_600_000_000, 0);
        let result = project
            .command()
            .env("TZ", "UTC")
            .args(["-s", "all"])
            .output()
            .unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        let stdout = String::from_utf8(result.stdout).unwrap();
        let (_, record) = stdout.split_once("\nx.mid: source/x.in\n").unwrap();
        let (record, _) = record.split_once("\n\n").unwrap();
        assert!(
            record.contains("#  Last modified 2020-09-13 12:26:42.125\n"),
            "{record}"
        );
        assert!(
            stdout.contains(&format!(
                "# files hash-table stats:\n# Load=8/1024=1%, Rehash=0, Collisions=0/{files}=0%"
            )),
            "{stdout}"
        );
        assert!(
            stdout.contains(&format!("# strcache performance: lookups = {strings} /")),
            "{stdout}"
        );
        for target in ["x.out", "x.last"] {
            assert_eq!(fs::read(project.0.join(target)).unwrap(), b"source/x.in");
        }
        assert_eq!(project.0.join("x.mid").exists(), child == "x.mid");
        assert_eq!(
            fs::read(project.0.join("source/x.in")).unwrap(),
            b"original"
        );
    }
}

#[test]
fn database_preserves_not_intermediate_on_an_existing_input_without_a_rule() {
    for (name, protected) in [("x.in", true), ("other", false), ("%.in", false)] {
        let source = format!(".NOTINTERMEDIATE: {name}\nall: x.in ; @$(eval MAKEFLAGS += -p):\n");
        let project = Project::new(source.as_bytes());
        project.file("x.in", b"original", 1_600_000_000, 0);
        let result = project.command().args(["-s", "all"]).output().unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        let stdout = String::from_utf8(result.stdout).unwrap();
        let (_, input) = stdout.split_once("\nx.in:\n").unwrap();
        let (input, _) = input.split_once("\n\n").unwrap();
        assert_eq!(
            input.contains("#  File is a prerequisite of .NOTINTERMEDIATE."),
            protected,
            "{input}"
        );
        assert_eq!(
            input.contains("#  File is secondary (prerequisite of .SECONDARY)."),
            !protected,
            "{input}"
        );
        assert_eq!(fs::read(project.0.join("x.in")).unwrap(), b"original");
    }
}

#[test]
fn a_permanent_output_directory_does_not_freeze_an_implicit_input() {
    for (change, selected) in [
        (":", None),
        ("touch -d @1600000002 $<", Some("source/x.in")),
        ("touch -d @1600000002 alt/x.in", Some("alt/x.in")),
        ("touch -d @1600000002 x.in", Some("x.in")),
    ] {
        let source = format!(
            "VPATH := out:alt:source\nGPATH := out:alt\n\
             all: x.a x.b ; @printf '%s' '$^' > $@\n\
             out/%.a: %.in ; @{change}; printf '%s' '$@|$<' > $@\n\
             out/%.b: %.in ; @printf '%s' '$@|$<|$?' > $@\n"
        );
        let project = Project::new(source.as_bytes());
        for directory in ["source", "alt", "out"] {
            fs::create_dir(project.0.join(directory)).unwrap();
        }
        project.file("out/x.a", b"old", 1_599_999_999, 0);
        project.file("source/x.in", b"original", 1_600_000_000, 0);
        project.file("out/x.b", b"current", 1_600_000_001, 0);
        let result = project.command().args(["-s", "all"]).output().unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        assert_eq!(fs::read(project.0.join("all")).unwrap(), b"out/x.a out/x.b");
        assert_eq!(
            fs::read(project.0.join("out/x.a")).unwrap(),
            b"out/x.a|source/x.in"
        );
        let expected = selected.map_or_else(
            || "current".to_owned(),
            |name| format!("out/x.b|{name}|{name}"),
        );
        assert_eq!(
            fs::read(project.0.join("out/x.b")).unwrap(),
            expected.as_bytes()
        );
        assert!(!project.0.join("x.a").exists());
        assert!(!project.0.join("x.b").exists());
        assert_eq!(
            fs::read(project.0.join("source/x.in")).unwrap(),
            b"original"
        );
    }
}

#[test]
fn a_later_implicit_search_can_reuse_an_input_name_moved_to_gpath() {
    // A second lookup of the same GPATH file keeps its completed update.
    // A different winner gets its own timestamp and must not change the
    // earlier rule or the two occurrences in the active parent.
    for (change, selected) in [
        (":", None),
        ("touch -d @1600000002 $<", None),
        ("touch -d @1600000002 x.in", Some("x.in")),
        ("touch -d @1600000002 alt/x.in", Some("alt/x.in")),
    ] {
        let source = format!(
            "VPATH := alt:source\nGPATH := source\n\
             all: x.in x.a x.b x.in ; @$(eval MAKEFLAGS += -p)printf '%s' '$+' > $@\n\
             %.a: %.in ; @{change}; printf '%s' '$<' > $@\n\
             %.b: %.in ; @printf '%s' '$<|$?' > $@\n"
        );
        let project = Project::new(source.as_bytes());
        for directory in ["source", "alt"] {
            fs::create_dir(project.0.join(directory)).unwrap();
        }
        project.file("source/x.in", b"original", 1_600_000_000, 0);
        project.file("x.b", b"current", 1_600_000_001, 0);
        let result = project.command().args(["-s", "all"]).output().unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        assert_eq!(
            fs::read(project.0.join("all")).unwrap(),
            b"source/x.in x.a x.b source/x.in"
        );
        assert_eq!(fs::read(project.0.join("x.a")).unwrap(), b"source/x.in");
        let expected =
            selected.map_or_else(|| "current".to_owned(), |name| format!("{name}|{name}"));
        assert_eq!(
            fs::read(project.0.join("x.b")).unwrap(),
            expected.as_bytes()
        );
        assert_eq!(
            fs::read(project.0.join("source/x.in")).unwrap(),
            b"original"
        );
        let stdout = String::from_utf8(result.stdout).unwrap();
        let input = selected.unwrap_or("source/x.in");
        assert!(stdout.contains("\nx.a: source/x.in\n"), "{stdout}");
        assert!(stdout.contains(&format!("\nx.b: {input}\n")), "{stdout}");
        assert_eq!(stdout.matches("\nsource/x.in:\n").count(), 1, "{stdout}");
    }
}

#[test]
fn grouped_implicit_rules_recheck_inputs_without_rebinding_the_first_group() {
    for (gpath, change, selected) in [
        ("", ":", None),
        ("", "touch -d @1600000002 x.in", Some("x.in")),
        ("source", "touch -d @1600000002 alt/x.in", Some("alt/x.in")),
        ("source", "touch -d @1600000002 $<", None),
    ] {
        let source = format!(
            "vpath %.in alt:source\nGPATH := {gpath}\n\
             all: x.pa x.a x.b x.pb ; @$(eval MAKEFLAGS += -p):\n\
             %.a %.pa &: %.in ; @{change}; printf '%s' '$@|$<' > $@; cp $@ x.a\n\
             %.b %.pb &: %.in %.absent ; @printf unused > $@\n\
             %.b %.pb &: %.in ; @printf '%s' '$@|$<|$?' > $@; cp $@ x.pb\n"
        );
        let project = Project::new(source.as_bytes());
        for dir in ["source", "alt"] {
            fs::create_dir(project.0.join(dir)).unwrap();
        }
        project.file("source/x.in", b"input", 1_600_000_000, 0);
        for peer in ["x.b", "x.pb"] {
            project.file(peer, b"current", 1_600_000_001, 0);
        }
        let result = project.command().args(["-s", "all"]).output().unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        for peer in ["x.a", "x.pa"] {
            assert_eq!(fs::read(project.0.join(peer)).unwrap(), b"x.pa|source/x.in");
        }
        let expected =
            selected.map_or_else(|| "current".to_owned(), |name| format!("x.b|{name}|{name}"));
        for peer in ["x.b", "x.pb"] {
            assert_eq!(fs::read(project.0.join(peer)).unwrap(), expected.as_bytes());
        }
        let stdout = String::from_utf8(result.stdout).unwrap();
        let input = selected.unwrap_or("source/x.in");
        assert!(stdout.contains("\nx.pa: source/x.in\n"), "{stdout}");
        assert!(stdout.contains(&format!("\nx.b: {input}\n")), "{stdout}");
        assert_eq!(fs::read(project.0.join("source/x.in")).unwrap(), b"input");
    }
}

#[test]
fn active_implicit_recipe_keeps_its_inputs_when_a_child_changes_search_order() {
    for (gpath, ordered, winner) in [
        ("", false, "x.in"),
        ("source", false, "alt/x.in"),
        ("alt", true, "alt/x.in"),
        ("source", true, "x.in"),
    ] {
        let inputs = if ordered {
            "%.a %.b | %.in"
        } else {
            "%.in %.a %.b %.in"
        };
        let source = format!(
            "VPATH := alt:source\nGPATH := {gpath}\n\
             all: x.peer ; @$(eval MAKEFLAGS += -p):\n\
             x.a:\nx.b:\n\
             %.bundle %.peer &: {inputs} ; @printf '%s' '$<|$^|$+|$|' > $@; cp $@ x.bundle\n\
             %.a: %.in ; @printf new > {winner}; printf '%s' '$<' > $@\n\
             %.b: %.in ; @printf '%s' '$<' > $@\n"
        );
        let project = Project::new(source.as_bytes());
        for dir in ["source", "alt"] {
            fs::create_dir(project.0.join(dir)).unwrap();
        }
        project.file("source/x.in", b"input", 1_600_000_000, 0);
        let result = project.command().args(["-s", "all"]).output().unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        assert_eq!(fs::read(project.0.join("x.a")).unwrap(), b"source/x.in");
        assert_eq!(fs::read(project.0.join("x.b")).unwrap(), winner.as_bytes());
        let expected = if ordered {
            "x.a|x.a x.b|x.a x.b|source/x.in"
        } else {
            "source/x.in|source/x.in x.a x.b|source/x.in x.a x.b source/x.in|"
        };
        for peer in ["x.peer", "x.bundle"] {
            assert_eq!(fs::read(project.0.join(peer)).unwrap(), expected.as_bytes());
        }
        assert_eq!(fs::read(project.0.join("source/x.in")).unwrap(), b"input");
        assert_eq!(fs::read(project.0.join(winner)).unwrap(), b"new");
        let stdout = String::from_utf8(result.stdout).unwrap();
        let original = inputs.replace('%', "x").replace("x.in", "source/x.in");
        assert!(
            stdout.contains(&format!("\nx.peer: {original}\n")),
            "{stdout}"
        );
        assert!(stdout.contains(&format!("\nx.b: {winner}\n")), "{stdout}");
    }
}

#[test]
fn discarded_search_age_is_observed_at_the_deferred_local_word() {
    for (words, expected) in [
        ("inputs/scan scan", "next=scan scan"),
        ("scan inputs/scan", "rmake: 'next' is up to date."),
        ("inputs/scan | scan", "next=scan"),
        ("scan | inputs/scan", "rmake: 'next' is up to date."),
    ] {
        let source = format!(
            "VPATH = inputs\n.SECONDEXPANSION:\nLATE = {words}\n\
             scan: seed ; @echo rebuilt=$@\nfirst: scan ; @:\n\
             next: $$(LATE) ; @echo next=$+\n"
        );
        let project = Project::new(source.as_bytes());
        fs::create_dir(project.0.join("inputs")).unwrap();
        project.file("inputs/scan", b"old", 1_600_000_000, 0);
        project.file("next", b"current", 1_600_000_005, 0);
        project.file("seed", b"seed", 1_600_000_010, 0);
        let result = project
            .command()
            .args(["-j1", "first", "next"])
            .output()
            .unwrap();
        assert!(result.status.success(), "{words}: {result:?}");
        assert_eq!(
            result.stdout,
            format!("rebuilt=scan\n{expected}\n").as_bytes(),
            "{words}"
        );
        assert!(result.stderr.is_empty(), "{words}: {result:?}");
        assert!(!project.0.join("scan").exists());
    }
}

#[test]
fn discarded_recipe_and_fresh_implicit_update_keep_distinct_database_records() {
    let project = Project::new(
        br#"VPATH := inputs
.SECONDEXPANSION:
%can: $$(X) ; @:
.PHONY: FIRST NEXT
DEFER := scan | inputs/scan
first: X = FIRST
next: X = NEXT
first: scan ; @$(file >scan,new):
next: $$(DEFER) ; @:
"#,
    );
    fs::create_dir(project.0.join("inputs")).unwrap();
    project.file("inputs/scan", b"old", 1_600_000_000, 0);
    let result = project
        .command()
        .args(["-j1", "-p", "first", "next", "scan"])
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    assert!(result.stderr.is_empty(), "{result:?}");
    let output = String::from_utf8(result.stdout).unwrap();
    assert!(output.contains("\nnext: scan scan\n"), "{output}");
    for (input, queued) in [("FIRST", true), ("NEXT", false)] {
        let heading = format!("\nscan: {input}\n");
        let (_, rest) = output
            .split_once(&heading)
            .unwrap_or_else(|| panic!("{output}"));
        let record = rest.split("\n\n").next().unwrap();
        assert_eq!(
            record.contains("#  Command line target."),
            queued,
            "{record}"
        );
        assert!(record.contains(&format!("# < := {input}\n")), "{record}");
    }
}

#[test]
fn secondary_implicit_inputs_recheck_the_search_path_after_an_earlier_goal() {
    for (gpath, change, winner) in [
        ("", ":", None),
        ("", "touch -d @1600000002 x.in", Some("x.in")),
        ("source", "touch -d @1600000002 alt/x.in", Some("alt/x.in")),
        ("source", "touch -d @1600000002 $<", None),
    ] {
        let source = format!(
            "vpath %.in alt:source\nGPATH := {gpath}\n.SECONDEXPANSION:\nNEED = x.in\n\
             %.a: $$*.in ; @{change}; printf '%s' '$<' > $@\n\
             %.b %.pb &: $$*.in $$*.absent ; @printf unused > $@\n\
             %.b %.pb &: $$(info pick $$@ [$$*])$$*.in $$(NEED) | x.gate\n\
             \t@printf '%s' '$@|$<|$^|$+|$?|$|' > $@; cp $@ x.b\n"
        );
        let project = Project::new(source.as_bytes());
        for dir in ["source", "alt"] {
            fs::create_dir(project.0.join(dir)).unwrap();
        }
        project.file("source/x.in", b"source", 1_600_000_000, 0);
        project.file("x.gate", b"ready", 1_600_000_000, 0);
        for peer in ["x.b", "x.pb"] {
            project.file(peer, b"current", 1_600_000_001, 0);
        }
        let result = project
            .command()
            .args(["-s", "x.a", "x.pb"])
            .output()
            .unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        assert_eq!(result.stdout, b"pick x.pb [x]\n");
        assert_eq!(fs::read(project.0.join("x.a")).unwrap(), b"source/x.in");
        assert_eq!(fs::read(project.0.join("source/x.in")).unwrap(), b"source");
        let expected = winner.map_or_else(
            || "current".to_owned(),
            |name| format!("x.pb|{name}|{name}|{name} {name}|{name}|x.gate"),
        );
        for peer in ["x.b", "x.pb"] {
            assert_eq!(fs::read(project.0.join(peer)).unwrap(), expected.as_bytes());
        }
    }
}

#[test]
fn expanded_explicit_inputs_keep_their_bindings_while_a_later_rule_searches_again() {
    for (gpath, winner) in [
        ("", "x.in"),
        ("", "alt/x.in"),
        ("source", "x.in"),
        ("source", "alt/x.in"),
    ] {
        let source = format!(
            "VPATH := alt:source\nGPATH := {gpath}\n.SECONDEXPANSION:\nNEED = x.in\n\
             all: $$(NEED) x.a x.b $$(NEED) ; @$(eval MAKEFLAGS += -p)printf '%s' '$+' > $@\n\
             x.a: $$(NEED) ; @printf new > {winner}; printf '%s' '$<' > $@\n\
             %.b: $$*.in ; @printf '%s' '$<' > $@\n"
        );
        let project = Project::new(source.as_bytes());
        for dir in ["source", "alt"] {
            fs::create_dir(project.0.join(dir)).unwrap();
        }
        project.file("source/x.in", b"input", 1_600_000_000, 0);
        let result = project.command().args(["-s", "all"]).output().unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        assert_eq!(fs::read(project.0.join("source/x.in")).unwrap(), b"input");
        assert_eq!(fs::read(project.0.join(winner)).unwrap(), b"new");
        assert_eq!(fs::read(project.0.join("x.a")).unwrap(), b"source/x.in");
        assert_eq!(fs::read(project.0.join("x.b")).unwrap(), winner.as_bytes());
        let inputs = "source/x.in x.a x.b source/x.in";
        assert_eq!(fs::read(project.0.join("all")).unwrap(), inputs.as_bytes());
        let stdout = String::from_utf8(result.stdout).unwrap();
        assert!(stdout.contains(&format!("\nall: {inputs}\n")), "{stdout}");
        assert!(stdout.contains("\nx.a: source/x.in\n"), "{stdout}");
        assert!(stdout.contains(&format!("\nx.b: {winner}\n")), "{stdout}");
    }
}

#[test]
fn explicit_secondary_search_observes_the_new_key_when_its_turn_arrives() {
    for (inputs, created, unique, repeated) in [
        (
            "stage $$(NEED)",
            "x.in",
            "stage x.in source/x.in",
            "stage x.in source/x.in",
        ),
        (
            "stage $$(NEED)",
            "alt/x.in",
            "stage alt/x.in source/x.in",
            "stage alt/x.in source/x.in",
        ),
        (
            "$$(NEED) stage",
            "x.in",
            "source/x.in stage",
            "source/x.in stage source/x.in",
        ),
    ] {
        let source = format!(
            "VPATH := alt:source\n.SECONDEXPANSION:\nNEED = x.in\n\
             x.a: x.in ; @printf '%s' '$<' > $@\n\
             stage: ; @printf new > {created}; printf prepared > $@\n\
             x.b: x.in\n\
             x.b: $$(info before $$@ [$$<]){inputs} ; @printf '%s' '$^|$+' > $@\n"
        );
        let project = Project::new(source.as_bytes());
        for dir in ["source", "alt"] {
            fs::create_dir(project.0.join(dir)).unwrap();
        }
        project.file("source/x.in", b"input", 1_600_000_000, 0);
        let result = project
            .command()
            .args(["-s", "x.a", "x.b"])
            .output()
            .unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        assert_eq!(result.stdout, b"before x.b [source/x.in]\n");
        assert_eq!(fs::read(project.0.join("source/x.in")).unwrap(), b"input");
        assert_eq!(fs::read(project.0.join(created)).unwrap(), b"new");
        assert_eq!(fs::read(project.0.join("x.a")).unwrap(), b"source/x.in");
        assert_eq!(
            fs::read(project.0.join("x.b")).unwrap(),
            format!("{unique}|{repeated}").as_bytes()
        );
    }
}

#[test]
fn failed_required_makefile_refresh_publishes_the_observed_clock() {
    let cases = [
        (
            "include",
            &["-k"][..],
            false,
            false,
            "false",
            2,
            &["File does not exist."][..],
        ),
        (
            "include",
            &[],
            false,
            true,
            "$(eval MAKEFLAGS += --keep-going)false",
            2,
            &["File does not exist.", "File does not exist."],
        ),
        (
            "include",
            &["-k", "-q"],
            false,
            false,
            "printf 'LOADED := yes\\n' >failed.mk; touch -d @1600000002 failed.mk; false",
            1,
            &[
                "Last modified 2020-09-13 12:26:42",
                "Last modified 2020-09-13 12:26:42",
            ],
        ),
        (
            "include",
            &["-k"],
            true,
            false,
            "false",
            2,
            &["Last modified 2020-09-13 12:26:40"],
        ),
        (
            "include",
            &[],
            false,
            false,
            "false",
            2,
            &["Modification time never checked."],
        ),
        (
            "-include",
            &["-k"],
            false,
            false,
            "false",
            0,
            &["Modification time never checked."],
        ),
    ];
    for (include, args, present, sibling, recipe, status, clocks) in cases {
        let other_source = if sibling {
            "include generated.mk\n\
             generated.mk: ; @printf 'READY := yes\\n' >$@; touch -d @1600000002 $@\n"
        } else {
            ""
        };
        let source = format!(
            ".DEFAULT_GOAL := all\n{include} failed.mk\n{other_source}\
             ifeq ($(MAKE_RESTARTS),)\nfailed.mk: seed\nendif\n\
             failed.mk: ; @{recipe}\nall: ; @:\n"
        );
        let project = Project::new(source.as_bytes());
        project.file("Makefile", source.as_bytes(), 1_600_000_000, 0);
        project.file("seed", b"new prerequisite\n", 1_600_000_001, 0);
        if present {
            project.file("failed.mk", b"LOADED := earlier\n", 1_600_000_000, 0);
        }
        let result = project
            .command()
            .env("TZ", "UTC")
            .args(["-j1", "-p"])
            .args(args)
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(status), "{:?}", result.stderr);

        let stdout = String::from_utf8(result.stdout).unwrap();
        let failed: Vec<_> = stdout
            .split("\n\n")
            .filter(|section| section.lines().any(|line| line.starts_with("failed.mk:")))
            .collect();
        assert_eq!(failed.len(), clocks.len(), "{stdout}");
        for (record, clock) in failed.iter().zip(clocks) {
            assert!(
                record
                    .lines()
                    .any(|line| line.strip_prefix("#  ") == Some(*clock)),
                "{record}"
            );
        }
    }
}

#[test]
fn queried_secondary_inputs_rejoin_the_previously_visited_search_record() {
    let cases = [
        (
            "VPATH := inputs",
            "spare: inputs/scan",
            "scan",
            "$$(KEY)",
            "inputs/scan",
            8,
            36,
        ),
        (
            "VPATH := inputs\nGPATH := inputs",
            "inputs/scan:",
            "scan",
            "| $$(KEY)",
            "| inputs/scan",
            7,
            34,
        ),
        (
            "vpath scan inputs",
            "inputs/scan: VALUE := configured",
            "first",
            "inputs/scan $$(KEY)",
            "inputs/scan inputs/scan",
            7,
            35,
        ),
        (
            "vpath scan inputs\nGPATH := inputs",
            "inputs/scan:",
            "first",
            "$$(KEY) inputs/scan",
            "inputs/scan inputs/scan",
            7,
            34,
        ),
        (
            "VPATH := inputs",
            "inputs/scan:",
            "first",
            "scan\nleft: $$(KEY)",
            "inputs/scan inputs/scan",
            7,
            39,
        ),
        (
            "VPATH := inputs\nGPATH := inputs",
            "spare: inputs/scan",
            "scan",
            "scan $$(KEY)",
            "inputs/scan inputs/scan",
            8,
            37,
        ),
    ];
    for (route, destination, goal, words, prerequisites, files, lookups) in cases {
        let source = format!(
            "{route}\n{destination}\n.SECONDEXPANSION:\nKEY := scan\nfirst: scan\n\
             left: {words} ; @printf ran >made\n"
        );
        let project = Project::new(source.as_bytes());
        fs::create_dir(project.0.join("inputs")).unwrap();
        project.file("inputs/scan", b"searched", 1_234_567_890, 0);
        let result = project
            .command()
            .args(["-j1", "-p", "-q", goal, "left"])
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(1));
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        assert!(!project.0.join("made").exists());
        assert!(!project.0.join("scan").exists());

        let stdout = String::from_utf8(result.stdout).unwrap();
        assert!(
            stdout.contains(&format!("\nleft: {prerequisites}\n")),
            "{stdout}"
        );
        assert_eq!(stdout.matches("\ninputs/scan:\n").count(), 1, "{stdout}");
        assert!(
            stdout.contains(&format!(
                "\n# files hash-table stats:\n# Load={files}/1024=1%, Rehash=0, Collisions=0/{lookups}=0%\n"
            )),
            "{stdout}"
        );
    }
}

#[test]
fn queried_secondary_inputs_reuse_searched_double_colon_branches() {
    let cases = [
        (
            "VPATH := inputs",
            "inputs/scan::",
            "-q scan next",
            "$$(KEY)",
            "inputs/scan",
            1,
            (8, 36),
            None,
        ),
        (
            "VPATH := inputs\nGPATH := inputs",
            "inputs/scan::\ninputs/scan::",
            "-q scan next",
            "| $$(KEY)",
            "| inputs/scan",
            2,
            (8, 38),
            None,
        ),
        (
            "vpath scan inputs",
            "inputs/scan:: seed ; @printf rebuilt >made\ninputs/scan::",
            "-q --debug=v first next",
            "inputs/scan $$(KEY)",
            "inputs/scan inputs/scan",
            2,
            (9, 40),
            None,
        ),
        (
            "vpath scan inputs\nGPATH := inputs",
            "inputs/scan: STATE := mapped\ninputs/scan:: seed\ninputs/scan::",
            "-q inputs/scan first next",
            "$$(KEY) inputs/scan",
            "inputs/scan inputs/scan",
            2,
            (9, 42),
            None,
        ),
        (
            "VPATH := inputs\nGPATH := inputs",
            "inputs/scan:: force ; @printf rebuilt >made\ninputs/scan::\n.PHONY: force",
            "-q first next",
            "$$(KEY)",
            "inputs/scan",
            2,
            (10, 46),
            None,
        ),
        (
            "vpath scan inputs\nGPATH := inputs",
            "inputs/scan: STATE := mapped\ninputs/scan:: seed\ninputs/scan::",
            "-q first next",
            "$$(file >scan,local)$$(shell touch -d @1234567891 scan)$$(KEY) inputs/scan",
            "scan inputs/scan",
            2,
            (10, 38),
            Some(b"local\n".as_slice()),
        ),
    ];
    for (route, declaration, args, words, inputs, branches, (files, lookups), local) in cases {
        let source = format!(
            "{route}\n{declaration}\n.SECONDEXPANSION:\nKEY := scan\nfirst: scan\n\
             next: {words} ; @printf made >made\nlater: $$(KEY)\n"
        );
        let project = Project::new(source.as_bytes());
        fs::create_dir(project.0.join("inputs")).unwrap();
        project.file("inputs/scan", b"searched", 1_234_567_890, 0);
        project.file("seed", b"prerequisite", 1_234_567_890, 0);
        let result = project
            .command()
            .args(["-j1", "-p"])
            .args(args.split_ascii_whitespace())
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(1));
        assert!(result.stderr.is_empty(), "{:?}", result.stderr);
        assert!(!project.0.join("made").exists());
        let local_path = project.0.join("scan");
        if let Some(contents) = local {
            assert_eq!(fs::read(local_path).unwrap(), contents);
        } else {
            assert!(!local_path.exists());
        }

        let stdout = String::from_utf8(result.stdout).unwrap();
        assert!(stdout.contains(&format!("\nnext: {inputs}\n")), "{stdout}");
        assert_eq!(
            stdout.matches("\ninputs/scan::").count(),
            branches,
            "{stdout}"
        );
        assert!(!stdout.contains("\ninputs/scan:\n"), "{stdout}");
        assert!(
            stdout.contains(&format!(
                "\n# files hash-table stats:\n# Load={files}/1024=1%, Rehash=0, Collisions=0/{lookups}=0%\n"
            )),
            "{stdout}"
        );
    }
}

#[test]
fn database_records_global_not_intermediate_at_the_read_and_implicit_phases() {
    let project = Project::new(
        b".NOTINTERMEDIATE:\n.SECONDEXPANSION:\n.SECONDARY: keep\n\
          LATE := deferred\nall: $$(LATE) inferred.out\n\
          %.out: %.mid ; @printf out > $@\n\
          %.mid: %.in ; @printf mid > $@\n",
    );
    project.file("all", b"all", 1_600_000_000, 0);
    project.file("deferred", b"deferred", 1_600_000_001, 0);
    project.file("inferred.in", b"input", 1_600_000_001, 0);

    let output = project.command().args(["-p", "all"]).output().unwrap();
    assert!(output.status.success(), "{:?}", output.stderr);
    assert!(output.stderr.is_empty(), "{:?}", output.stderr);
    let stdout = String::from_utf8(output.stdout).unwrap();
    let (_, files) = stdout.split_once("\n# Files\n").unwrap();
    let record = |rule| {
        let needle = format!("\n{rule}\n");
        let (_, record) = files.split_once(needle.as_str()).unwrap();
        record.split_once("\n\n").unwrap().0
    };
    let not_intermediate = "#  File is a prerequisite of .NOTINTERMEDIATE.";
    let secondary = "#  File is secondary (prerequisite of .SECONDARY).";
    let intermediate = "#  File is an intermediate prerequisite.";
    for rule in ["all: deferred inferred.out", "inferred.mid: inferred.in"] {
        let metadata = record(rule);
        assert!(metadata.contains(not_intermediate), "{metadata}");
        assert!(!metadata.contains(intermediate), "{metadata}");
        assert!(!metadata.contains(secondary), "{metadata}");
    }
    let deferred = record("deferred:");
    assert!(!deferred.contains(not_intermediate), "{deferred}");
    assert!(!deferred.contains(secondary), "{deferred}");
    let keep = record("keep:");
    assert!(keep.contains(secondary), "{keep}");
    assert!(!keep.contains(not_intermediate), "{keep}");
    assert_eq!(fs::read(project.0.join("inferred.mid")).unwrap(), b"mid");
    assert_eq!(fs::read(project.0.join("inferred.out")).unwrap(), b"out");
}

#[test]
fn database_reports_named_intermediates_attached_by_global_policy() {
    for (declaration, secondary) in [(".INTERMEDIATE", false), (".SECONDARY", true)] {
        let project = Project::new(
            format!(
                ".NOTINTERMEDIATE:\n{declaration}: target.mid\n\
                 %.out: %.mid ; @printf out > $@; touch -d @1600000006 $@\n\
                 %.mid: %.in ; @printf mid > $@; touch -d @1600000005 $@\n"
            )
            .as_bytes(),
        );
        project.file("target.in", b"input", 1_600_000_001, 0);

        let output = project
            .command()
            .env("TZ", "UTC")
            .args(["-p", "target.out"])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty(), "{:?}", output.stderr);
        let stdout = String::from_utf8(output.stdout).unwrap();
        let (_, files) = stdout.split_once("\n# Files\n").unwrap();
        let (_, record) = files.split_once("\ntarget.mid: target.in\n").unwrap();
        let (metadata, _) = record.split_once("\n\n").unwrap();
        assert!(metadata.contains("#  File is an intermediate prerequisite."));
        assert!(metadata.contains("#  File is a prerequisite of .NOTINTERMEDIATE."));
        assert_eq!(
            metadata.contains("#  File is secondary (prerequisite of .SECONDARY)."),
            secondary
        );
        assert!(metadata.contains("#  Last modified 2020-09-13 12:26:45"));
        assert!(stdout.contains("# strcache performance: lookups = 29 /"));
        assert_eq!(fs::read(project.0.join("target.mid")).unwrap(), b"mid");
        assert_eq!(fs::read(project.0.join("target.out")).unwrap(), b"out");
    }
}

#[test]
fn dry_run_and_inherited_dry_run_do_not_write() {
    let project = Project::new(b"all:\n\t@printf touched > forbidden\n");
    for output in [
        project.run(&[OsStr::new("-n")]),
        project.command().env("MAKEFLAGS", "n").output().unwrap(),
    ] {
        assert!(output.status.success(), "{:?}", output.stderr);
        assert_eq!(output.stdout, b"printf touched > forbidden\n");
        assert!(!project.0.join("forbidden").exists());
    }
}

#[test]
fn question_mode_stops_before_a_later_forced_command() {
    let project =
        Project::new(b"all:\n\t@printf normal > forbidden\n\t+@printf forced > forbidden\n");
    let output = project.run(&[OsStr::new("-q")]);
    assert_eq!(output.status.code(), Some(1));
    assert!(output.stdout.is_empty());
    assert!(!project.0.join("forbidden").exists());
}

#[test]
fn automatic_target_and_command_assignment_preserve_non_utf8_bytes() {
    let project = Project::new(b"\xff:\n\t@printf '%s|%s\\n' '$@' '$(VALUE)'\n");
    let target = OsString::from_vec(b"\xff".to_vec());
    let variable = OsString::from_vec(b"VALUE=\xfe".to_vec());
    let output = project.run(&[&target, &variable]);
    assert!(output.status.success(), "{:?}", output.stderr);
    assert_eq!(output.stdout, b"\xff|\xfe\n");
}

#[test]
fn delete_on_error_removes_changed_output_but_preserves_precious() {
    for precious in [false, true] {
        let makefile = format!(
            ".DELETE_ON_ERROR:\n{}output:\n\t@printf partial > output\n\t@exit 7\n",
            if precious { ".PRECIOUS: output\n" } else { "" }
        );
        let project = Project::new(makefile.as_bytes());
        let output = project.run(&[OsStr::new("output")]);
        assert_eq!(output.status.code(), Some(2));
        assert_eq!(project.0.join("output").exists(), precious);
    }
}

#[test]
fn fatal_expansion_stops_prerequisites_and_goals_even_when_keeping_or_ignoring_errors() {
    for function in [b"$(error fatal)".as_slice(), b"$(intcmp bad,0)"] {
        let source = [
            b".DELETE_ON_ERROR:\n.PHONY: all before bad after goal\nall: before bad after\nbefore:\n\t@printf retained > before\nbad:\n\t-@".as_slice(),
            function,
            b"\nafter:\n\t@touch forbidden\ngoal:\n\t@touch forbidden\n",
        ].concat();
        let project = Project::new(&source);
        project.file("bad", b"preserved", 1000, 123);
        let before = fs::metadata(project.0.join("bad"))
            .unwrap()
            .modified()
            .unwrap();
        let output = project.run(&[OsStr::new("-ki"), OsStr::new("all"), OsStr::new("goal")]);
        assert_eq!(output.status.code(), Some(2));
        assert!(output.stdout.is_empty());
        assert!(output.stderr.starts_with(b"Makefile:7: *** "));
        assert_eq!(
            output.stderr.iter().filter(|byte| **byte == b'\n').count(),
            1
        );
        assert_eq!(fs::read(project.0.join("before")).unwrap(), b"retained");
        assert_eq!(fs::read(project.0.join("bad")).unwrap(), b"preserved");
        assert_eq!(
            fs::metadata(project.0.join("bad"))
                .unwrap()
                .modified()
                .unwrap(),
            before
        );
        assert!(!project.0.join("forbidden").exists());
    }
}

#[test]
fn error_function_recipe_context_differs_from_export_binding_context() {
    for (source, line) in [
        (
            b"FAIL = $(error raw\xff)\nall:\n\t@$(call FAIL)\n".as_slice(),
            3,
        ),
        (
            b"FAIL = $(error raw\xff)\nexport SENT = $(FAIL)\nall:\n\t@touch forbidden\n",
            2,
        ),
    ] {
        let project = Project::new(source);
        let output = project.run(&[]);
        assert_eq!(output.status.code(), Some(2));
        assert!(output.stdout.is_empty());
        assert_eq!(
            output.stderr,
            [
                format!("Makefile:{line}: *** ").as_bytes(),
                b"raw\xff.  Stop.\n"
            ]
            .concat()
        );
        assert!(!project.0.join("forbidden").exists());
    }
}

#[test]
fn environment_exports_are_raw_but_references_to_them_still_expand() {
    let project = Project::new(b"unexport VALUE\nexport VALUE\nall:\n\t@printf '%s' \"$$VALUE\"\n");
    let output = project
        .command()
        .env("VALUE", "$(error fatal)")
        .output()
        .unwrap();
    assert!(output.status.success());
    assert!(output.stderr.is_empty());
    assert_eq!(output.stdout, b"$(error fatal)");
    let project = Project::new(b"export ALIAS = $(VALUE)\nall:\n\t@touch forbidden\n");
    let output = project
        .command()
        .env("VALUE", "$(error fatal)")
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(2));
    assert_eq!(output.stderr, b"Makefile:1: *** fatal.  Stop.\n");
    assert!(!project.0.join("forbidden").exists());
}

#[test]
fn automatic_export_names_do_not_expand_ineligible_values_before_they_are_used() {
    for name in [b"FAIL-NAME".as_slice(), b"1X", b"\xff"] {
        for policy in [b"".as_slice(), b"export ", b"inherited"] {
            let mut source = Vec::new();
            if policy == b"export " {
                source.extend_from_slice(&[policy, name, b"\n"].concat());
            }
            source.extend_from_slice(b"all: anchor\n\t@$(");
            source.extend_from_slice(name);
            source.extend_from_slice(b")\nanchor:\n\t@printf anchor > anchor\n");
            let project = Project::new(&source);
            let mut command = project.command();
            command.arg(OsString::from_vec([name, b"=$(error fatal)"].concat()));
            if policy == b"inherited" {
                command.env(OsString::from_vec(name.to_vec()), "old");
            }
            let output = command.output().unwrap();
            assert_eq!(output.status.code(), Some(2));
            assert_eq!(project.0.join("anchor").exists(), policy.is_empty());
            assert_eq!(
                output.stderr,
                if policy.is_empty() {
                    b"Makefile:2: *** fatal.  Stop.\n".as_slice()
                } else {
                    b"rmake: *** fatal.  Stop.\n".as_slice()
                }
            );
        }
    }
    let project = Project::new(b"export\n1X = $(error unused)\nall:\n\t@printf anchor\n");
    let output = project.run(&[]);
    assert!(output.status.success());
    assert_eq!(output.stdout, b"anchor");
    assert!(output.stderr.is_empty());
}

#[test]
fn empty_shell_and_flags_execute_a_literal_recipe_filename() {
    let project =
        Project::new(b"SHELL :=\n.SHELLFLAGS :=\nall:\n\t@./tool words;touch forbidden\n");
    let helper = project.0.join("tool words;touch forbidden");
    executable_fixture(&helper, "#!/bin/sh\nprintf 'literal:%s' \"$#\"\n", 0o755);
    let output = project.run(&[]);
    assert!(output.status.success(), "{:?}", output.stderr);
    assert!(output.stderr.is_empty());
    assert_eq!(output.stdout, b"literal:0");
    assert!(!project.0.join("forbidden").exists());
}

#[test]
fn empty_shell_colon_noop_skips_exports_but_oneshell_keeps_empty_program() {
    let project =
        Project::new(b"SHELL :=\n.SHELLFLAGS :=\nexport BAD = $(error unused)\nall:\n\t@:\n");
    let output = project.run(&[]);
    assert!(output.status.success(), "{:?}", output.stderr);
    assert!(output.stdout.is_empty());
    assert!(output.stderr.is_empty());
    let project =
        Project::new(b".ONESHELL:\nundefine SHELL\nall:\n\t@printf first\n\t@printf second\n");
    let output = project.run(&[]);
    assert_eq!(output.status.code(), Some(2));
    assert!(output.stdout.is_empty());
    assert_eq!(
        output.stderr,
        b"rmake: : Permission denied\nrmake: *** [Makefile:4: all] Error 127\n"
    );
    let output = project.run(&[OsStr::new("-n")]);
    assert!(output.status.success());
    assert!(output.stderr.is_empty());
    assert_eq!(output.stdout, b"printf first\n@printf second\n");
}

#[test]
fn empty_shell_assignment_words_do_not_evaluate_values_as_commands() {
    for (body, assignment) in [
        (b"A=B".as_slice(), true),
        (b"A=B;touch forbidden", true),
        (b"A=`touch forbidden`", true),
        (b"1=B", false),
        (b"./A=B", false),
        (b"A\\=B", false),
    ] {
        for export in [false, true] {
            let source = [
                b"SHELL :=\n.SHELLFLAGS :=\nexport PATH := .:/usr/bin:/bin\n".as_slice(),
                if export {
                    b"export BAD = $(error export-block)\n"
                } else {
                    b""
                },
                b"all:\n\t@",
                body,
                b"\n",
            ]
            .concat();
            let project = Project::new(&source);
            let name = body.strip_prefix(b"./").unwrap_or(body);
            let helper = project.0.join(OsString::from_vec(name.to_vec()));
            executable_fixture(&helper, "#!/bin/sh\nprintf literal\n", 0o755);
            let output = project.run(&[]);
            assert_eq!(output.status.code(), Some(if export { 2 } else { 0 }));
            assert_eq!(
                output.stdout,
                if assignment || export {
                    b"".as_slice()
                } else {
                    b"literal"
                }
            );
            assert_eq!(
                output.stderr,
                if export {
                    b"Makefile:4: *** export-block.  Stop.\n".as_slice()
                } else {
                    b""
                }
            );
            assert!(!project.0.join("forbidden").exists());
        }
    }
    let project = Project::new(b"SHELL :=\n.SHELLFLAGS :=\nall:\n\t@./missing=name\n");
    let output = project.run(&[]);
    assert_eq!(output.status.code(), Some(2));
    assert_eq!(
        output.stderr,
        b"/bin/sh: 1: ./missing=name: not found\nrmake: *** [Makefile:4: all] Error 127\n"
    );
}

#[test]
fn makelevel_startup_normalizes_imports_and_preserves_cli_flavor() {
    let source = b"SNAP := $(value MAKELEVEL)|$(origin MAKELEVEL)|$(flavor MAKELEVEL)\nall:\n\t@printf '%s|%s\\n' '$(SNAP)' \"$$MAKELEVEL\"\n";
    for (environment, assignment, expected) in [
        (None, None, b"0|environment|simple|1\n".as_slice()),
        (Some("007"), None, b"7|environment|simple|8\n"),
        (Some(" -1"), None, b"4294967295|environment|simple|0\n"),
        (None, Some("MAKELEVEL?=5"), b"5|command line|recursive|6\n"),
        (None, Some("MAKELEVEL+=2"), b"2|command line|recursive|3\n"),
        (
            None,
            Some("MAKELEVEL=$(intcmp 3,3)"),
            b"$(intcmp 3,3)|command line|recursive|1\n",
        ),
        (
            None,
            Some("MAKELEVEL:=$(intcmp 3,3)"),
            b"3|command line|simple|4\n",
        ),
    ] {
        let project = Project::new(source);
        let mut command = project.command();
        if let Some(value) = environment {
            command.env("MAKELEVEL", value);
        }
        if let Some(value) = assignment {
            command.arg(value);
        }
        let output = command.output().unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert_eq!(output.stdout, expected);
        assert!(output.stderr.is_empty());
    }
}

#[test]
fn makelevel_child_depth_ignores_file_override_and_unexport_but_keeps_export_effects() {
    let source = b"override MAKELEVEL = 19\nunexport MAKELEVEL\nall:\n\t@printf '%s|%s\\n' '$(MAKELEVEL)' \"$$MAKELEVEL\"\n";
    let project = Project::new(source);
    let output = project.command().env("MAKELEVEL", "7").output().unwrap();
    assert!(output.status.success());
    assert_eq!(output.stdout, b"19|8\n");
    assert!(output.stderr.is_empty());
    for imported in [false, true] {
        let project =
            Project::new(b"MAKELEVEL = $(error exported)\nall:\n\t@printf '%s' \"$$MAKELEVEL\"\n");
        let mut command = project.command();
        if imported {
            command.env("MAKELEVEL", "7");
        }
        let output = command.output().unwrap();
        if imported {
            assert_eq!(output.status.code(), Some(2));
            assert!(output.stdout.is_empty());
            assert_eq!(output.stderr, b"Makefile:1: *** exported.  Stop.\n");
        } else {
            assert!(output.status.success());
            assert_eq!(output.stdout, b"1");
            assert!(output.stderr.is_empty());
        }
    }
}

#[test]
fn makelevel_runtime_prefix_uses_snapshot_but_cli_immediate_errors_are_unprefixed() {
    let project = Project::new(b"override MAKELEVEL = 99\nall:\n\t@false\n");
    let output = project.command().env("MAKELEVEL", "7").output().unwrap();
    assert_eq!(output.status.code(), Some(2));
    assert_eq!(output.stderr, b"rmake[7]: *** [Makefile:3: all] Error 1\n");
    let output = project
        .command()
        .env("MAKELEVEL", "7")
        .args(["MAKELEVEL=9", "X:=$(error cli)"])
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(2));
    assert_eq!(output.stderr, b"rmake: *** cli.  Stop.\n");
    let project = Project::new(b"all: ;\n");
    let output = project.command().env("MAKELEVEL", "7").output().unwrap();
    assert!(output.status.success());
    assert_eq!(output.stdout, b"rmake[7]: 'all' is up to date.\n");
}

#[test]
fn enoexec_fallback_preserves_the_path_entry_that_was_actually_executable() {
    let project = Project::new(b"export PATH := first:second:/usr/bin:/bin\nall:\n\t@plain\n");
    for (directory, contents, mode) in [
        ("first", "printf first", 0o601),
        ("second", "printf second", 0o755),
    ] {
        fs::create_dir(project.0.join(directory)).unwrap();
        let path = project.0.join(directory).join("plain");
        executable_fixture(&path, contents, mode);
    }
    let result = project.run(&[]);
    assert!(result.status.success(), "{:?}", result.stderr);
    // Root can execute when any execute bit is set. An ordinary owner cannot
    // use the 'other execute' bit in place of its missing owner-execute bit.
    let root = fs::metadata("/proc/self").unwrap().uid() == 0;
    assert_eq!(
        result.stdout,
        if root {
            b"first".as_slice()
        } else {
            b"second".as_slice()
        }
    );
}

#[test]
fn output_functions_survive_fatal_recipe_expansion_without_launching_any_recipe() {
    let project = Project::new(b"all:\n\t@touch forbidden\n\t@$(info retained\xff)$(warning before)$(error stop)\nlater:\n\t@touch later\n");
    let output = project.run(&[OsStr::new("-ki"), OsStr::new("all"), OsStr::new("later")]);
    assert_eq!(output.status.code(), Some(2));
    assert_eq!(output.stdout, b"retained\xff\n");
    assert_eq!(
        output.stderr,
        b"Makefile:3: before\nMakefile:3: *** stop.  Stop.\n"
    );
    assert!(!project.0.join("forbidden").exists());
    assert!(!project.0.join("later").exists());
}

#[test]
fn runtime_output_uses_body_config_export_order_and_distinct_locations() {
    let project = Project::new(b"F = $(warning exported)\nexport SENT = $(F)\nSHELL = $(info shell)/bin/sh\n.SHELLFLAGS = $(info flags)-c\nIFS = $(info ifs) \nall:\n\t@$(info body)printf child\n");
    let output = project.run(&[]);
    assert!(output.status.success(), "{:?}", output.stderr);
    assert_eq!(output.stdout, b"body\nshell\nflags\nifs\nchild");
    assert_eq!(output.stderr, b"Makefile:2: exported\n");
    let output = project.run(&[OsStr::new("-q")]);
    assert_eq!(output.status.code(), Some(1));
    assert_eq!(output.stdout, b"body\nshell\nflags\nifs\n");
    assert!(output.stderr.is_empty());
}

#[test]
fn implicit_intermediate_keeps_declared_slots_and_search_status() {
    for (declaration, value) in [("item.mid: X := named\n", "named"), ("", "pattern")] {
        for (before, input, stored, status, named_stats, pattern_stats) in [
            (
                "$(WRITE)",
                "",
                "seen",
                "19",
                ("5/34=15%", 35, 38),
                ("2/37=5%", 34, 36),
            ),
            (
                "",
                "$(WRITE)",
                "seen",
                "19",
                ("5/36=14%", 35, 38),
                ("2/39=5%", 34, 36),
            ),
            ("", "", "", "5", ("4/29=14%", 34, 37), ("2/32=6%", 33, 35)),
        ] {
            let source = format!(
                ".SECONDEXPANSION:\n\
                 %.mid: X := pattern\n\
                 {declaration}%.out: before %.mid ; @:\n\
                 %.mid: %.in $$(shell exit 5) ; @$(info recipe=[$@|$(X)|$(G)|$(.SHELLSTATUS)]):\n\
                 WRITE = $(eval item.mid: G := $$(shell exit 19)seen)\n\
                 before: ; @{before}:\n\
                 item.in: ; @{input}:\n"
            );
            let project = Project::new(source.as_bytes());
            let output = project
                .command()
                .args(["-p", "-j1", "item.out"])
                .output()
                .unwrap();
            assert!(output.status.success(), "{:?}", output.stderr);
            assert!(output.stderr.is_empty());
            let stdout = String::from_utf8(output.stdout).unwrap();
            assert!(stdout.starts_with(&format!("recipe=[item.mid|{value}|{stored}|{status}]\n")));
            let entries: Vec<_> = stdout
                .lines()
                .filter(|line| line.starts_with("item.mid: "))
                .collect();
            let mut expected = Vec::new();
            if !declaration.is_empty() {
                expected.push(declaration.trim_end());
            }
            let shell = format!("item.mid: .SHELLSTATUS := {status}");
            expected.push(&shell);
            if !stored.is_empty() {
                expected.push("item.mid: G := seen");
            }
            expected.push("item.mid: item.in");
            assert_eq!(entries, expected);
            let (_, file) = stdout.split_once("\nitem.mid: item.in\n").unwrap();
            let (file, _) = file.split_once("\n\n").unwrap();
            let (collisions, files, strings) = if declaration.is_empty() {
                pattern_stats
            } else {
                named_stats
            };
            assert!(file.contains(&format!("Collisions={collisions}")), "{file}");
            assert!(
                stdout.contains(&format!(
                    "# files hash-table stats:\n# Load=8/1024=1%, Rehash=0, Collisions=0/{files}=0%"
                )),
                "{stdout}"
            );
            assert!(
                stdout.contains(&format!("# strcache performance: lookups = {strings} /")),
                "{stdout}"
            );
        }
    }
}

#[test]
fn database_binds_a_resolved_child_input_to_an_existing_intermediate_key() {
    for (declaration, input, leaf, files, strings) in [
        ("thing.mid: VAR := named", "%.in", "thing.in:", 29, 30),
        ("spare: thing.mid", "$$(IN)", "thing.in:", 30, 30),
        (
            ".INTERMEDIATE: thing.mid",
            "%.in $$(EMPTY)",
            "thing.in other.in &:",
            31,
            32,
        ),
        ("thing.mid:", "$$(IN)", "thing.in:", 25, 28),
    ] {
        let source = format!(
            ".SECONDEXPANSION:\nIN := thing.in\n{declaration}\n{leaf} ; @:\n\
             %.out: %.mid ; @:\n\
             %.mid: {input} ; @:\n"
        );
        let project = Project::new(source.as_bytes());
        let output = project
            .command()
            .args(["-p", "-j1", "thing.out"])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty());
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(stdout.contains("\nthing.mid: thing.in\n"), "{stdout}");
        let (_, stats) = stdout.split_once("# files hash-table stats:\n").unwrap();
        assert!(
            stats
                .lines()
                .next()
                .unwrap()
                .ends_with(&format!("Collisions=0/{files}=0%")),
            "{stats}"
        );
        assert!(
            stats.contains(&format!("# strcache performance: lookups = {strings} /")),
            "{stats}"
        );
    }
}

#[test]
fn local_implicit_history_binds_each_resolved_child_input_once() {
    for (parent, child, nested, history, strings, inputs) in [
        ("%.mid", "", false, "1/30", 34, "|"),
        ("%.mid", "%.aa", false, "1/33", 38, "bundle.aa|"),
        (
            "%.mid",
            "%.aa %.bb",
            false,
            "1/36",
            42,
            "bundle.aa bundle.bb|",
        ),
        (
            "%.mid",
            "%.aa $$(EMPTY) | %.bb %.cc",
            false,
            "1/39",
            43,
            "bundle.aa|bundle.bb bundle.cc",
        ),
        (
            "%.mid $$(EMPTY)",
            "%.aa %.bb %.aa",
            false,
            "1/38",
            44,
            "bundle.aa bundle.bb bundle.aa|",
        ),
        (
            "$$(MID)",
            "%.aa %.bb",
            true,
            "3/42",
            45,
            "bundle.aa bundle.bb|",
        ),
        (
            "gate %.mid",
            "%.aa %.bb",
            true,
            "3/46",
            51,
            "bundle.aa bundle.bb|",
        ),
    ] {
        let input = if nested { "%.aa: %.src" } else { "bundle.aa:" };
        let source = format!(
            ".SECONDEXPANSION:\nMID := bundle.mid\nbundle.mid: LABEL := saved\n\
             {input} ; @:\n%.out: {parent} ; @:\n\
             %.mid: {child} ; @$(info seen=[$(LABEL)|$+|$|]):\n\
             gate bundle.bb bundle.cc bundle.src: ; @:\n"
        );
        let project = Project::new(source.as_bytes());
        let output = project
            .command()
            .args(["-p", "-j1", "bundle.out"])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty());
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(
            stdout.starts_with(&format!("seen=[saved|{inputs}]\n")),
            "{stdout}"
        );
        let (_, stats) = stdout.split_once("# files hash-table stats:\n").unwrap();
        assert!(
            stats
                .lines()
                .next()
                .unwrap()
                .contains(&format!("Collisions={history}=")),
            "{stats}"
        );
        assert!(
            stats.contains(&format!("# strcache performance: lookups = {strings} /")),
            "{stats}"
        );
    }
}

#[test]
fn grouped_implicit_children_record_each_local_input_and_peer_once() {
    for (parent, nested, child, late, history, strings) in [
        ("%.mid", "", "%.mid %.peer:", false, "3/36", 38),
        (
            "%.next",
            "%.next: %.mid ; @:\n",
            "%.mid %.peer &:",
            false,
            "3/43",
            44,
        ),
        (
            "gate %.mid",
            "",
            "%.mid %.peer %.extra &:",
            true,
            "3/42",
            48,
        ),
    ] {
        let enable = if late { "$(eval MAKEFLAGS += -p)" } else { "" };
        let source = format!(
            ".SECONDEXPANSION:\nbundle.mid: LABEL := kept\n\
             %.out: {parent} ; @{enable}:\n\
             {nested}{child} %.src $$(EMPTY) | %.stamp ; @$(info seen=[$@|$(LABEL)|$+|$|]):\n\
             gate bundle.src bundle.stamp: ; @:\n"
        );
        let project = Project::new(source.as_bytes());
        let mut command = project.command();
        if !late {
            command.arg("-p");
        }
        let output = command.args(["-j1", "bundle.out"]).output().unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty());
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(stdout.starts_with("seen=[bundle.mid|kept|bundle.src|bundle.stamp]\n"));
        let (_, stats) = stdout.split_once("# files hash-table stats:\n").unwrap();
        assert!(
            stats
                .lines()
                .next()
                .unwrap()
                .contains(&format!("Collisions={history}=")),
            "{stats}"
        );
        assert!(
            stats.contains(&format!("# strcache performance: lookups = {strings} /")),
            "{stats}"
        );
    }
}

#[test]
fn a_rejected_parent_keeps_grouped_child_records_without_running_the_recipe() {
    let project = Project::new(
        b".SECONDEXPANSION:\nbundle.mid: LABEL := kept\n\
          %.out: %.mid %.missing ; @:\n\
          %.out: %.alt ; @$(info fallback):\n%.alt: %.src ; @:\n\
          %.mid %.peer &: %.src $$(EMPTY) | %.stamp ; @$(info seen=[$@|$(LABEL)|$+|$|]):\n\
          gate bundle.src bundle.stamp: ; @:\n\
          all: bundle.out .WAIT bundle.peer ; @:\n",
    );
    for (goal, prefix) in [
        ("bundle.out", "fallback\n# GNU Make"),
        (
            "all",
            "fallback\nseen=[bundle.peer||bundle.src|bundle.stamp]\n# GNU Make",
        ),
    ] {
        let output = project
            .command()
            .args(["-p", "-j1", goal])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty());
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(stdout.starts_with(prefix), "{stdout}");
        assert!(stdout.contains("\nbundle.peer:"), "{stdout}");
        assert!(!stdout.contains("# Not a target:\nbundle.peer:"));
        let (_, mid) = stdout.split_once("\nbundle.mid:\n").unwrap();
        assert!(
            mid.split("\n\n")
                .next()
                .unwrap()
                .contains("#  File is an intermediate prerequisite."),
            "{mid}"
        );
    }
}

#[test]
fn implicit_group_policy_survives_a_rejected_parent() {
    for (policy, marker) in [
        (
            ".PRECIOUS: %.peer",
            "#  Precious file (prerequisite of .PRECIOUS).",
        ),
        (
            ".NOTINTERMEDIATE: %.peer",
            "#  File is a prerequisite of .NOTINTERMEDIATE.",
        ),
        (".SECONDARY:", "#  Implicit rule search has not been done."),
    ] {
        let source = format!(
            "{policy}\n%.out: %.mid %.absent ; @:\n%.out: %.alt ; @$(info fallback):\n\
             %.mid %.peer &: %.in ; @$(info child):\n%.alt: %.in ; @:\n\
             topic.in: ; @:\nall: topic.out ; @:\n"
        );
        let project = Project::new(source.as_bytes());
        let output = project
            .command()
            .args(["-p", "-j2", "all"])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(stdout.starts_with("fallback\n# GNU Make"), "{stdout}");
        let (_, peer) = stdout.split_once("\ntopic.peer:\n").unwrap();
        let peer = peer.split_once("\n\n").unwrap().0;
        assert!(peer.contains(marker), "{policy}: {peer}");
        assert!(peer.contains("#  File has not been updated."), "{peer}");
    }
}

#[test]
fn named_secondary_peer_keeps_its_initial_marker_when_the_implicit_owner_runs() {
    let project = Project::new(
        b".SECONDARY: topic.peer\n\
          %.mid %.peer &: %.in ; @touch -d @1600000130 topic.mid topic.peer\n\
          topic.in: ; @:\n",
    );
    let output = project
        .command()
        .args(["-p", "topic.mid"])
        .output()
        .unwrap();
    assert!(output.status.success(), "{:?}", output.stderr);
    let stdout = String::from_utf8(output.stdout).unwrap();
    let (_, peer) = stdout.split_once("\ntopic.peer:\n").unwrap();
    let peer = peer.split_once("\n\n").unwrap().0;
    assert!(
        peer.contains("#  File is an intermediate prerequisite."),
        "{peer}"
    );
    assert!(
        peer.contains("#  File is secondary (prerequisite of .SECONDARY)."),
        "{peer}"
    );
    assert!(project.0.join("topic.peer").exists());
}

#[test]
fn a_pattern_policy_can_follow_the_global_secondary_marker() {
    for exists in [false, true] {
        let project = Project::new(
            b".NOTINTERMEDIATE: %.mid\n.SECONDARY:\n%.mid: %.in ; @:\n\
              topic.in: ; @:\nall: topic.mid ; @:\n",
        );
        if exists {
            project.file("topic.mid", b"prior", 1_600_000_000, 0);
        }
        let output = project.command().args(["-p", "all"]).output().unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        let stdout = String::from_utf8(output.stdout).unwrap();
        let (_, mid) = stdout.split_once("\ntopic.mid: topic.in\n").unwrap();
        let mid = mid.split_once("\n\n").unwrap().0;
        let marker = "#  File is an intermediate prerequisite.";
        assert!(
            mid.contains("#  File is a prerequisite of .NOTINTERMEDIATE."),
            "{mid}"
        );
        assert_eq!(mid.contains(marker), !exists, "{mid}");
        assert!(!mid.contains("#  File is secondary"), "{mid}");
        let (_, input) = stdout.split_once("\ntopic.in:\n").unwrap();
        assert!(
            input.split_once("\n\n").unwrap().0.contains(marker),
            "{input}"
        );
    }
}

#[test]
fn implicit_parents_observe_grouped_and_multi_input_intermediate_timestamps() {
    for (rule, inputs, outputs) in [
        ("%.mid %.peer &: %.in", "topic.in", "topic.mid topic.peer"),
        ("%.mid: %.in %.ext", "topic.in topic.ext", "topic.mid"),
    ] {
        let source = format!(
            "%.out: %.mid ; @:\n\
             {rule} ; @touch -d @1600000130 {outputs}\n\
             topic.in topic.ext: ; @:\n"
        );
        let project = Project::new(source.as_bytes());
        let output = project
            .command()
            .env("TZ", "UTC")
            .args(["-p", "-j1", "topic.out"])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty());
        let stdout = String::from_utf8(output.stdout).unwrap();
        let (_, mid) = stdout
            .split_once(&format!("\ntopic.mid: {inputs}\n"))
            .unwrap();
        let mid = mid.split_once("\n\n").unwrap().0;
        assert!(
            mid.contains("#  File is an intermediate prerequisite."),
            "{mid}"
        );
        assert!(
            mid.contains("#  Last modified 2020-09-13 12:28:50\n"),
            "{mid}"
        );
    }
}

#[test]
fn a_query_records_the_missing_intermediate_and_its_inferred_peer() {
    let project = Project::new(
        b".SECONDARY: topic.mid\n\
          %.mid %.peer &: %.in extra ; @$(file >>effects,middle):\n\
          topic.in extra: ; @$(file >>effects,$@):\n\
          all: topic.mid ; @$(file >>effects,all):\n",
    );
    let output = project.command().args(["-qp", "all"]).output().unwrap();
    assert_eq!(output.status.code(), Some(1), "{:?}", output.stderr);
    assert!(output.stderr.is_empty());
    assert_eq!(fs::read(project.0.join("effects")).unwrap(), b"topic.in\n");
    let stdout = String::from_utf8(output.stdout).unwrap();
    let (_, mid) = stdout.split_once("\ntopic.mid: topic.in extra\n").unwrap();
    let mid = mid.split_once("\n\n").unwrap().0;
    assert!(
        mid.contains("#  File has been updated.\n#  Needs to be updated (-q is set)."),
        "{mid}"
    );
    assert!(stdout.contains("\n\ntopic.peer:\n"));
}

#[test]
fn a_query_checks_skipped_intermediates_only_for_a_stale_parent() {
    let source = b".SECONDARY: middle later\n\
                   trigger ordinary middle later: ; @$(file >>effects,$@):\n\
                   all: | trigger ordinary .WAIT middle later ; @:\n";
    for (existing, expected) in [
        (None, b"trigger\nmiddle\n".as_slice()),
        (Some("all"), b"trigger\n"),
        (Some("middle"), b"trigger\n"),
    ] {
        let project = Project::new(source);
        if let Some(name) = existing {
            project.file(name, b"prior", 1_600_000_010, 0);
        }
        let output = project.command().args(["-q", "all"]).output().unwrap();
        assert_eq!(output.status.code(), Some(1), "{:?}", output.stderr);
        assert!(output.stderr.is_empty());
        assert_eq!(fs::read(project.0.join("effects")).unwrap(), expected);
        if let Some(name) = existing {
            assert_eq!(fs::read(project.0.join(name)).unwrap(), b"prior");
        }
    }
}

#[test]
fn a_failed_query_input_controls_later_expansion_and_recursive_execution() {
    for marker in [".SECONDARY:", ".SECONDARY: bad later"] {
        let source = format!(
            "{marker}\n\
             bad: absent ; @:\n\
             later: ; +@$(file >>effects,expanded=$@)echo ran=$@ >>effects\n\
             all: bad later ; @:\n"
        );
        for keep_going in [false, true] {
            let project = Project::new(source.as_bytes());
            project.file("effects", b"prior\n", 1_600_000_010, 0);
            let mode = if keep_going { "-kq" } else { "-q" };
            let output = project.command().args([mode, "all"]).output().unwrap();
            assert_eq!(output.status.code(), Some(2), "{:?}", output.stderr);
            assert!(output.stdout.is_empty());
            let expected = if keep_going {
                b"prior\nexpanded=later\nran=later\n".as_slice()
            } else {
                b"prior\n"
            };
            assert_eq!(
                fs::read(project.0.join("effects")).unwrap(),
                expected,
                "{marker} {mode}"
            );
        }
    }
}

#[test]
fn missing_rule_stops_leave_the_interrupted_query_chain_unfinished() {
    let project = Project::new(
        b".SECONDARY: middle\n\
          all peer &: middle ; @:\n\
          middle: absent ; @:\n",
    );
    for jobs in ["-j1", "-j2"] {
        for mode in ["-q", "-kq"] {
            let output = project
                .command()
                .args(["-p", "--jobserver-style=pipe", jobs, mode, "all"])
                .output()
                .unwrap();
            assert_eq!(output.status.code(), Some(2), "{:?}", output.stderr);
            let stdout = String::from_utf8(output.stdout).unwrap();
            let status = if mode == "-q" {
                "#  File has not been updated."
            } else {
                "#  File has been updated.\n#  Failed to be updated."
            };
            for header in ["all: middle", "middle: absent", "absent:"] {
                let (_, record) = stdout.split_once(&format!("\n{header}\n")).unwrap();
                let record = record.split_once("\n\n").unwrap().0;
                assert!(record.contains(status), "{jobs} {mode} {header}\n{record}");
            }
        }
    }
}

#[test]
fn archive_missing_rule_stops_leave_interrupted_records_unfinished() {
    for archive_present in [false, true] {
        let project = Project::new(
            b"all: middle ; @$(file >>seen,all):\n\
              middle: lib.a(./miss.o .//second.o ) ; @$(file >>seen,middle):\n\
              lib.a(second.o): ; @:\n",
        );
        if archive_present {
            project.file("lib.a", b"!<arch>\n", 1_600_000_000, 0);
        }
        for mode in ["-p", "-pn", "-pq", "-pk"] {
            if mode == "-pk" && !archive_present {
                continue;
            }
            let output = project.command().args(["-j1", mode]).output().unwrap();
            assert_eq!(output.status.code(), Some(2), "{:?}", output.stderr);
            let stderr = String::from_utf8(output.stderr).unwrap();
            assert!(
                stderr.contains("No rule to make target 'lib.a(./miss.o)', needed by 'middle'"),
                "{stderr}"
            );
            let stdout = String::from_utf8(output.stdout).unwrap();
            let status = if mode == "-pk" {
                "#  File has been updated.\n#  Failed to be updated."
            } else {
                "#  File has not been updated."
            };
            for header in [
                "lib.a(./miss.o):",
                "middle: lib.a(./miss.o) lib.a(second.o)",
                "all: middle",
            ] {
                let (_, record) = stdout.split_once(&format!("\n{header}\n")).unwrap();
                let (record, _) = record.split_once("\n\n").unwrap();
                assert!(record.contains(status), "{mode} {header}\n{record}");
                let timestamp = if header == "lib.a(./miss.o):" && !archive_present {
                    "#  Modification time never checked."
                } else {
                    "#  File does not exist."
                };
                assert!(record.contains(timestamp), "{mode} {header}\n{record}");
            }
            assert!(!project.0.join("seen").exists());
        }
    }
}

#[test]
fn missing_rule_stop_preserves_completed_hidden_input_records() {
    let project = Project::new(
        b"absent: .EXTRA_PREREQS = existing\n\
          all: absent ; @:\n",
    );
    project.file("existing", b"prior", 1_600_000_010, 0);
    let output = project.command().args(["-p", "all"]).output().unwrap();
    assert_eq!(output.status.code(), Some(2), "{:?}", output.stderr);
    let stdout = String::from_utf8(output.stdout).unwrap();
    let (_, existing) = stdout.split_once("\nexisting:\n").unwrap();
    let existing = existing.split_once("\n\n").unwrap().0;
    assert!(existing.contains("#  Successfully updated."), "{existing}");
    for header in ["all: absent", "absent: existing"] {
        let (_, record) = stdout.split_once(&format!("\n{header}\n")).unwrap();
        let record = record.split_once("\n\n").unwrap().0;
        assert!(
            record.contains("#  File has not been updated."),
            "{header}\n{record}"
        );
    }
}

#[test]
fn running_normal_and_order_only_inputs_differ_for_an_existing_parent() {
    for (deps, code, message) in [
        ("middle active", 1, "concurrent\n"),
        ("middle | active", 0, "separate\n"),
    ] {
        let source = format!(
            ".SECONDARY: middle\n\
             all: {deps} ; @:\n\
             middle: ; @$(file >ready,go):\n\
             active: ; +@n=0; while test ! -f ready && test $$n -lt 30; do \
             sleep .01; n=$$((n+1)); done; \
             if test -f ready; then echo concurrent; else echo separate; fi\n"
        );
        let project = Project::new(source.as_bytes());
        project.file("all", b"prior", 1_600_000_010, 0);
        let output = project
            .command()
            .args(["-j2", "-q", "all"])
            .output()
            .unwrap();
        assert_eq!(output.status.code(), Some(code), "{:?}", output.stderr);
        assert_eq!(output.stdout, message.as_bytes());
        assert_eq!(project.0.join("ready").exists(), code == 1);
        assert_eq!(fs::read(project.0.join("all")).unwrap(), b"prior");
    }
}

#[test]
fn secondary_markers_follow_the_initial_file_observation() {
    for policy in [".SECONDARY: item.mid", ".SECONDARY:"] {
        for rule in ["item.mid:", "item.mid::", "%.mid:", "item.mid peer.mid &:"] {
            for exists in [false, true] {
                let source =
                    format!("{policy}\n{rule} seed ; @touch -d @1600000110 $@\nseed: ; @:\n");
                let project = Project::new(source.as_bytes());
                if exists {
                    project.file("item.mid", b"prior", 1_600_000_010, 0);
                }
                let output = project.command().args(["-p", "item.mid"]).output().unwrap();
                assert!(output.status.success(), "{:?}", output.stderr);
                assert!(output.stderr.is_empty());
                let stdout = String::from_utf8(output.stdout).unwrap();
                let separator = if rule.ends_with("::") { "::" } else { ":" };
                let (_, file) = stdout
                    .split_once(&format!("\nitem.mid{separator} seed\n"))
                    .unwrap();
                let (file, _) = file.split_once("\n\n").unwrap();
                assert_eq!(
                    file.contains("#  File is an intermediate prerequisite."),
                    !exists,
                    "{policy} {rule}: {file}"
                );
                if policy == ".SECONDARY: item.mid" {
                    assert!(
                        file.contains("#  File is secondary (prerequisite of .SECONDARY)."),
                        "{file}"
                    );
                } else if !exists {
                    let (_, suffixes) = stdout.split_once("\n.SUFFIXES:\n").unwrap();
                    assert!(
                        suffixes
                            .split_once("\n\n")
                            .unwrap()
                            .0
                            .contains("#  File is an intermediate prerequisite."),
                        "{suffixes}"
                    );
                }
                assert_eq!(
                    fs::read(project.0.join("item.mid")).unwrap(),
                    if exists { b"prior".as_slice() } else { b"" }
                );
            }
        }
    }
}

#[test]
fn an_implicit_parent_observes_a_newly_created_secondary_file() {
    for policy in [
        ".SECONDARY: item.mid",
        ".SECONDARY:",
        ".INTERMEDIATE: item.mid",
    ] {
        for rule in ["item.mid:", "item.mid::", "%.mid:", "item.mid peer.mid &:"] {
            let source = format!(
                "{policy}\n%.out: %.mid ; @:\n{rule} seed ; @touch -d @1600000110 $@\nseed: ; @:\n"
            );
            let project = Project::new(source.as_bytes());
            let output = project
                .command()
                .env("TZ", "UTC")
                .args(["-p", "item.out"])
                .output()
                .unwrap();
            assert!(output.status.success(), "{:?}", output.stderr);
            assert!(output.stderr.is_empty());
            let stdout = String::from_utf8(output.stdout).unwrap();
            let separator = if rule.ends_with("::") { "::" } else { ":" };
            let (_, file) = stdout
                .split_once(&format!("\nitem.mid{separator} seed\n"))
                .unwrap();
            let (file, _) = file.split_once("\n\n").unwrap();
            assert!(
                file.contains("#  Last modified 2020-09-13 12:28:30\n"),
                "{policy} {rule}: {file}"
            );
            if policy.starts_with(".SECONDARY") {
                assert!(project.0.join("item.mid").exists());
            }
        }
    }
}

#[test]
fn a_double_colon_input_keeps_existing_directory_entries_and_requested_files() {
    let rule = b"%.out: %.mid ; @:\nitem.mid:: seed ; @:\nseed: ; @:\n";
    let project = Project::new(rule);
    let input = project.0.join("item.mid");
    std::os::unix::fs::symlink("missing", &input).unwrap();
    let output = project.command().arg("item.out").output().unwrap();
    assert!(output.status.success(), "{:?}", output.stderr);
    assert!(output.stdout.is_empty());
    assert_eq!(fs::read_link(&input).unwrap(), PathBuf::from("missing"));

    for (policy, requested) in [
        ("", true),
        (".NOTINTERMEDIATE:", false),
        (".SECONDARY:", false),
    ] {
        let source = format!(
            "{policy}\n%.out: %.mid ; @:\nitem.mid:: seed ; @$(file >$@,data):\nseed: ; @:\n"
        );
        let project = Project::new(source.as_bytes());
        let mut command = project.command();
        command.arg("item.out");
        if requested {
            command.arg("item.mid");
        }
        let output = command.output().unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert_eq!(fs::read(project.0.join("item.mid")).unwrap(), b"data\n");
    }
}

#[test]
fn an_implicit_parent_consumes_the_new_double_colon_intermediate_clock() {
    let project = Project::new(
        b"%.out: %.mid ; @:\nitem.mid:: seed ; @touch -d @1600000110 $@\nseed: ; @:\n",
    );
    let output = project
        .command()
        .env("TZ", "UTC")
        .args(["-p", "item.out"])
        .output()
        .unwrap();
    assert!(output.status.success(), "{:?}", output.stderr);
    assert!(output.stderr.is_empty());
    let stdout = String::from_utf8(output.stdout).unwrap();
    let (_, file) = stdout.split_once("\nitem.mid:: seed\n").unwrap();
    let (file, _) = file.split_once("\n\n").unwrap();
    assert!(
        file.contains("#  File is an intermediate prerequisite."),
        "{file}"
    );
    assert!(
        file.contains("#  Last modified 2020-09-13 12:28:30\n"),
        "{file}"
    );
    assert!(!project.0.join("item.mid").exists());
}

#[test]
fn a_secondary_group_peer_keeps_the_marker_until_observed_present() {
    for policy in [".SECONDARY: peer.mid", ".SECONDARY:"] {
        for (owner, peer) in [(false, false), (false, true), (true, false), (true, true)] {
            let source = format!(
                "{policy}\nitem.mid peer.mid &: seed ; @touch -d @1600000130 item.mid peer.mid\nseed: ; @:\n"
            );
            let project = Project::new(source.as_bytes());
            for (name, exists) in [("item.mid", owner), ("peer.mid", peer)] {
                if exists {
                    project.file(name, b"prior", 1_600_000_010, 0);
                }
            }
            let output = project.command().args(["-p", "item.mid"]).output().unwrap();
            assert!(output.status.success(), "{:?}", output.stderr);
            assert!(output.stderr.is_empty());
            let stdout = String::from_utf8(output.stdout).unwrap();
            let (_, file) = stdout.split_once("\npeer.mid: seed\n").unwrap();
            let (file, _) = file.split_once("\n\n").unwrap();
            // The missing owner short-circuits the initial peer checks.
            assert_eq!(
                file.contains("#  File is an intermediate prerequisite."),
                !(owner && peer),
                "{policy} {owner} {peer}: {file}"
            );
            assert_eq!(
                fs::read(project.0.join("peer.mid")).unwrap(),
                if peer { b"prior".as_slice() } else { b"" }
            );
        }
    }
}

#[test]
fn an_explicit_parent_observes_the_deferred_secondary_owner_clock() {
    for policy in [".SECONDARY: item.mid peer.mid", ".SECONDARY:"] {
        for current in [true, false] {
            let source = format!(
                "{policy}\nitem.mid peer.mid &: seed ; @touch -d @1600000130 item.mid peer.mid\n\
                 all: item.mid peer.mid item.mid ; @:\n"
            );
            let project = Project::new(source.as_bytes());
            project.file("seed", b"source", 1_600_000_000, 0);
            if current {
                for name in ["item.mid", "peer.mid"] {
                    project.file(name, b"prior", 1_600_000_010, 0);
                }
            }
            let result = project
                .command()
                .env("TZ", "UTC")
                .args(["-p", "-s", "all"])
                .output()
                .unwrap();
            assert!(result.status.success(), "{:?}", result.stderr);
            assert!(result.stderr.is_empty());
            let stdout = String::from_utf8(result.stdout).unwrap();
            let time = if current { "12:26:50" } else { "12:28:50" };
            for name in ["item.mid", "peer.mid"] {
                let (_, file) = stdout.split_once(&format!("\n{name}: seed\n")).unwrap();
                let (file, _) = file.split_once("\n\n").unwrap();
                assert!(
                    file.contains(&format!("#  Last modified 2020-09-13 {time}\n")),
                    "{policy} {name}: {file}"
                );
                assert_eq!(
                    file.contains("#  File is an intermediate prerequisite."),
                    !current,
                    "{file}"
                );
                assert_eq!(
                    fs::read(project.0.join(name)).unwrap(),
                    if current { b"prior".as_slice() } else { b"" }
                );
            }
        }
    }
}

#[test]
fn an_explicit_parent_observes_a_new_intermediate_before_cleanup() {
    for rule in ["item.mid::", "%.mid:"] {
        let source = format!(
            ".INTERMEDIATE: item.mid\nall: item.mid ; @:\n{rule} seed ; @touch -d @1600000130 $@\n"
        );
        let project = Project::new(source.as_bytes());
        project.file("seed", b"source", 1_600_000_000, 0);
        let result = project
            .command()
            .env("TZ", "UTC")
            .args(["-p", "-s", "all"])
            .output()
            .unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty());
        let stdout = String::from_utf8(result.stdout).unwrap();
        let separator = if rule.ends_with("::") { "::" } else { ":" };
        let (_, file) = stdout
            .split_once(&format!("\nitem.mid{separator} seed\n"))
            .unwrap();
        let (file, _) = file.split_once("\n\n").unwrap();
        assert!(
            file.contains("#  Last modified 2020-09-13 12:28:50\n"),
            "{file}"
        );
        assert!(!project.0.join("item.mid").exists());
    }
}

#[test]
fn later_double_colon_branch_keeps_lookups_from_its_prerequisites() {
    for (head, rule) in [("item::", "item::"), ("item peer &::", "item peer &::")] {
        for (recipe, stats, has_stem) in [
            (
                "@$(info owner=[$@|$<|$(X)|$(.SHELLSTATUS)]):",
                "Load=8/32=25%, Rehash=0, Collisions=1/33=3%",
                true,
            ),
            ("", "Load=0/32=0%, Rehash=0, Collisions=0/18=0%", false),
        ] {
            let input = format!(
                "X := root\nitem: X := owner\npeer: X := secondary\n\
                 {head} first ; @$(info owner=[$@|$<|$(X)|$(.SHELLSTATUS)]):\n\
                 {rule} a b c ; {recipe}\n\
                 first a b c: ; @$(info child=[$@|$(X)|$(V)|$(.SHELLSTATUS)]):\n"
            );
            let project = Project::new(input.as_bytes());
            let output = project
                .command()
                .args(["-p", "-j1", "item"])
                .output()
                .unwrap();
            assert!(output.status.success(), "{:?}", output.stderr);
            assert!(output.stderr.is_empty());
            let stdout = String::from_utf8(output.stdout).unwrap();
            assert!(stdout.starts_with("child=[first|owner||]\nowner=[item|first|owner|]\nchild=[a|owner||]\nchild=[b|owner||]\nchild=[c|owner||]\n"));
            let (_, branch) = stdout.split_once("\nitem:: a b c\n").unwrap();
            let (branch, _) = branch.split_once("\n\n").unwrap();
            assert!(branch.contains(stats), "{branch}");
            assert_eq!(
                branch.contains("Implicit/static pattern stem:"),
                has_stem,
                "{branch}"
            );
        }
    }
}

#[test]
fn makefile_list_appends_raw_metadata_and_preserves_recursive_flavor() {
    let project = Project::new(b"MAKEFILE_LIST = $(warning untouched)old\n");
    fs::write(
        project.0.join("second.mk"),
        b"$(info [$(value MAKEFILE_LIST)]:[$(flavor MAKEFILE_LIST)])\nall:;@true\n",
    )
    .unwrap();
    let output = project.run(&[
        OsStr::new("-f"),
        OsStr::new("Makefile"),
        OsStr::new("-f"),
        OsStr::new("second.mk"),
    ]);
    assert!(output.status.success(), "{:?}", output.stderr);
    assert_eq!(
        output.stdout,
        b"[$(warning untouched)old second.mk]:[recursive]\n"
    );
    assert!(output.stderr.is_empty());
    let project =
        Project::new(b"$(info [$(value MAKEFILE_LIST)]:[$(flavor MAKEFILE_LIST)])\nall:;@true\n");
    let output = project
        .command()
        .env("MAKEFILE_LIST", "$(warning imported)old")
        .output()
        .unwrap();
    assert!(output.status.success(), "{:?}", output.stderr);
    assert_eq!(output.stdout, b"[Makefile]:[simple]\n");
    assert!(output.stderr.is_empty());
}

#[test]
fn grouped_double_colon_dump_reads_the_current_head_declaration() {
    for (first, second) in [
        ("item peer &::", "item peer &::"),
        ("item peer &::", "item::"),
        ("item::", "item peer &::"),
    ] {
        let input = format!(
            "item: X := initial\npeer: X := sibling\n\
             {first} first ; @$(info first=[$(X)]):\n\
             {second} second edit ; @$(info second=[$(X)]):\n\
             first second: ; @:\n\
             edit: ; @$(eval item: X := new-$$@):\n"
        );
        let project = Project::new(input.as_bytes());
        let output = project
            .command()
            .args(["-p", "-j1", "item"])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty());
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(stdout.starts_with("first=[initial]\nsecond=[new-item]\n"));
        let (_, files) = stdout.split_once("\n# Files\n").unwrap();
        let declarations: Vec<_> = files
            .lines()
            .filter(|line| line.starts_with("item: X "))
            .collect();
        assert_eq!(declarations, ["item: X := new-item"]);
        assert!(files.contains("\npeer: X := sibling\n"));
        for prerequisite in ["first", "second"] {
            let (_, branch) = files
                .split_once(&format!("\nitem:: {prerequisite}"))
                .unwrap();
            let (branch, _) = branch.split_once("\n\n").unwrap();
            assert!(
                branch.contains(&format!("\n# < := {prerequisite}\n")),
                "{branch}"
            );
        }
    }
}

#[test]
fn command_line_assignment_whitespace_preserves_literal_names_and_rhs_tail() {
    let project = Project::new(b"$(info [$(value X)]:[$(value Y\x0b)]:[$(value Y)])\nall:;@true\n");
    let output = project.run(&[
        OsStr::new("\x0bX:=\x0bvalue\x0b"),
        OsStr::new("Y\x0b=literal"),
    ]);
    assert!(output.status.success(), "{:?}", output.stderr);
    assert_eq!(output.stdout, b"[value\x0b]:[literal]:[]\n");
    assert!(output.stderr.is_empty());
}

#[test]
fn raw_blank_cli_assignment_is_a_goal_but_short_reference_can_name_a_blank() {
    let project = Project::new(b"$(info value=[$(XY)])\nall:;@true\n");
    let invalid = project.run(&[OsStr::new("X Y=value")]);
    assert_eq!(invalid.status.code(), Some(2));
    assert_eq!(invalid.stdout, b"value=[]\n");
    assert_eq!(
        invalid.stderr,
        b"rmake: *** No rule to make target 'X Y=value'.  Stop.\n"
    );
    let valid = project.run(&[OsStr::new("X$ Y=value")]);
    assert!(valid.status.success(), "{:?}", valid.stderr);
    assert_eq!(valid.stdout, b"value=[value]\n");
    assert!(valid.stderr.is_empty());
}

#[test]
fn consumed_shell_operator_and_literal_backslash_delimiter_do_not_execute_rhs() {
    let project = Project::new(b"X$!=touch forbidden\nY\\=right=tail\n$(info [$(value X)]:[$(flavor X)]:[$(value Y\\)])\nall:;@true\n");
    let output = project.run(&[]);
    assert!(output.status.success(), "{:?}", output.stderr);
    assert_eq!(
        output.stdout,
        b"[touch forbidden]:[recursive]:[right=tail]\n"
    );
    assert!(output.stderr.is_empty());
    assert!(!project.0.join("forbidden").exists());
    let hash = project.run(&[OsStr::new("X#Y=value")]);
    assert_eq!(hash.status.code(), Some(2));
    assert_eq!(
        hash.stderr,
        b"rmake: *** No rule to make target 'X#Y=value'.  Stop.\n"
    );
}

#[test]
fn export_list_missing_binding_reaches_child_empty_and_unexport_remains_unset() {
    for (directive, presence) in [(b"export".as_slice(), b"x".as_slice()), (b"unexport", b"")] {
        let source = [directive, b" X\nX ?= $(error must-not-evaluate)\n$(info [$(value X)]:[$(flavor X)]:[$(origin X)])\nall:;@printf '[%s]:[%s]\\n' \"$$X\" \"$${X+x}\"\n"].concat();
        let project = Project::new(&source);
        let output = project.run(&[]);
        assert!(output.status.success(), "{:?}", output.stderr);
        assert_eq!(
            output.stdout,
            [b"[]:[simple]:[file]\n[]:[".as_slice(), presence, b"]\n"].concat()
        );
        assert!(output.stderr.is_empty());
    }
}

#[test]
fn expanded_empty_export_lists_leave_child_export_all_policy_unchanged() {
    for initial in [false, true] {
        for directive in [b"export".as_slice(), b"unexport"] {
            let source = [
                b"X = value\n".as_slice(),
                if initial { b"export\n" } else { b"" },
                directive,
                b" $(info evaluated)$(EMPTY)\nall:;@printf '[%s]:[%s]\\n' \"$$X\" \"$${X+x}\"\n",
            ]
            .concat();
            let project = Project::new(&source);
            let output = project.run(&[]);
            assert!(output.status.success(), "{:?}", output.stderr);
            assert_eq!(
                output.stdout,
                if initial {
                    b"evaluated\n[value]:[x]\n".as_slice()
                } else {
                    b"evaluated\n[]:[]\n"
                }
            );
            assert!(output.stderr.is_empty());
        }
    }
}

#[test]
fn automatic_variable_collisions_follow_file_definition_order() {
    // CHECK and the automatic names contend for slots in the same small
    // table. With 23 prior entries, inserting the automatics also grows it.
    let crowded = (0..23)
        .map(|i| format!("x.out: V{i} := assigned\n"))
        .collect::<String>();
    let collision = "x.out: CHECK := assigned\n";
    for (declarations, rule, expected_stem, names, stats) in [
        (
            "",
            "x.out: seed seed",
            "",
            "@*<+%^?|",
            "Rehash=0, Collisions=2/25=8%",
        ),
        (
            collision,
            "x.out: seed seed",
            "",
            "@|*<+%^?",
            "Rehash=0, Collisions=13/27=48%",
        ),
        (
            collision,
            "x.out: seed seed $$(LATE)",
            "",
            "@|*<+%^?",
            "Rehash=0, Collisions=21/36=58%",
        ),
        (
            collision,
            "%.out: seed seed $$(LATE)",
            "x",
            "@|*<+%^?",
            "Rehash=0, Collisions=21/37=57%",
        ),
        (
            crowded.as_str(),
            "x.out: seed seed",
            "",
            "*%^@|<+?",
            "Rehash=1, Collisions=99/81=122%",
        ),
    ] {
        let secondary = if rule.contains("$$") {
            ".SECONDEXPANSION:\n"
        } else {
            ""
        };
        let input = format!(
            "{secondary}{declarations}{rule} | stamp\n\t@$(info values=[$@|$<|$*|$%|$+|$^|$?|$|]):\nseed stamp: ; @:\n"
        );
        let project = Project::new(input.as_bytes());
        let output = project
            .command()
            .args(["-p", "-j1", "x.out"])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty());
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(stdout.starts_with(&format!(
            "values=[x.out|seed|{expected_stem}||seed seed|seed|seed|stamp]\n"
        )));
        let (_, file) = stdout.split_once("\nx.out: seed").unwrap();
        let (file, _) = file.split_once("\n\n").unwrap();
        let automatic: String = file
            .split("# automatic\n# ")
            .skip(1)
            .map(|line| line.chars().next().unwrap())
            .collect();
        assert_eq!(automatic, names, "{file}");
        assert!(file.contains(stats), "{file}");
    }
}

#[test]
fn conditional_pattern_database_uses_the_active_recipe_caller() {
    for (local_override, expected_declaration) in [
        (
            "setup: override VALUE := caller-shadow\n",
            "# makefile (from 'Makefile', line 6)\n# VALUE := $$(file >>seen,body)deferred\n",
        ),
        (
            "",
            "# command line (from 'Makefile', line 5)\n# VALUE = command\n",
        ),
    ] {
        let source = format!(
            ".PHONY: all setup result.item\nall: setup result.item\n\n{local_override}\
             setup:\n\t$(eval %.item: VALUE ?= $$(file >>seen,body)deferred)$(info before-goal=[$(file <seen)])@:\n\n\
             result.item:\n\t$(info value=[$(VALUE)] origin=$(origin VALUE) flavor=$(flavor VALUE))$(info after-goal=[$(file <seen)])@:\n"
        );
        let project = Project::new(source.as_bytes());
        let output = project
            .command()
            .args(["-p", "all", "VALUE=command"])
            .output()
            .unwrap();
        assert!(output.status.success(), "{:?}", output.stderr);
        assert!(output.stderr.is_empty());
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(stdout.starts_with(
            "before-goal=[]\nvalue=[command] origin=command line flavor=recursive\nafter-goal=[]\n"
        ));
        let (_, pattern_values) = stdout
            .split_once("\n# Pattern-specific Variable Values\n")
            .unwrap();
        let (pattern_values, _) = pattern_values.split_once("\n# Directories\n").unwrap();
        let (_, declaration) = pattern_values.split_once("\n%.item :\n").unwrap();
        assert!(
            declaration.starts_with(expected_declaration),
            "{declaration}"
        );
        assert!(!project.0.join("seen").exists());
    }
}
