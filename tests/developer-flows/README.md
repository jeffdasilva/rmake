# Developer entry points

`make test-developer-flows` runs the actual top-level Makefile and scripts
with GNU Make 4.4.1 twice and with rmake. Both engines are invoked under
one `make` basename; executable naming is otherwise observable in diagnostics.
The gate copies the Makefile and its scripts into an owned disposable fixture.
It uses the pinned compiler as an input and a private offline Cargo cache.
An unexpected GNU exit status, process limit or retained child stops the
campaign. The report retains completed comparisons and the observations
captured before the stop, including any earlier phase of the current case.

The candidate must be an executable file. The gate hashes the candidate and
the top-level Makefile before and after the campaign. If either digest
changes, the gate rejects the run. If setup or identity checks fail, an
existing regular report at the requested path records the error, requested
cases and zero completed comparisons. The failure handler leaves symlinks
alone and does not create a report when none exists.

The read-only flows compare the top-level help and verify that doctor invokes
the pinned Cargo and oracle in order without changing the worktree.
The catalog flows validate the owned files and install all 63 package assets
through a staging path containing a space. The gate checks the full installed
layout, bytes, modes and link topology and verifies the source tree is preserved.
A validation retry alters a private copy of `fr.po`, checks that the installer
rejects it before creating the stage, then restores its bytes and modification
time and repeats the install in the same workspace.
A destination retry checks the exact partial package left by a regular file
blocking a locale directory. It removes the obstruction, retries in the same
staging tree, and verifies the complete package and the pre-existing files.

The `build-includedir-change` flow builds the Rust fixture three times in
the same private Cargo target directory with two jobs and a pipe jobserver.
The top-level `build` target receives `RMAKE_INCLUDEDIR=/opt/SDK one/include`
and then `RMAKE_INCLUDEDIR=/opt/SDK two/include` twice. These are literal
packaging settings. The test writes nothing to either prefix.

The fixture uses the same compile-time variable as rmake. After each build,
the gate runs its executable with `--print-includedir` in an environment
without the setting. Changing the prefix must recompile the fixture, change
the executable digest and print the new path. Repeating the command must
skip compilation and preserve the digest, mode, device, inode and nanosecond
modification time. Each driver starts from an empty target directory and
removes it after the three phases. The default target directory stays absent.

The report stores the initial, changed and repeated build results in
`initial_runs`, `changed_runs` and `runs`. The comparison masks only Cargo's
elapsed field. The per-engine `file_witnesses` retain the original Cargo
stderr, make arguments, executable identity and smoke test results for
each phase. Run the flow with
`make test-developer-flows DEVELOPER_FLOW_CASE=build-includedir-change`.
The self-hosted run writes `artifacts/developer-flows/selfhost-build.json`.

The `build-profile-isolation` flow runs three serial invocations with the
same private Cargo target directory. Each invocation runs both executables
to check their compiled library paths and debug assertions.

| Goals | Command-line setting | Expected compilation |
| --- | --- | --- |
| `build release` | `RMAKE_LIBDIR=/opt/SDK one/lib` | Development followed by release |
| `release` | `RMAKE_LIBDIR=/opt/SDK two/lib` | Only release |
| `build` | `RMAKE_LIBDIR=/opt/SDK one/lib` | Neither profile |

The development executable keeps the first path throughout. The release
executable changes on the second invocation and retains the second path
on the third. Every product outside the requested rebuild must keep its
digest, mode, device, inode and timestamp. The `products` field in each
phase's file witness holds both executable identities and smoke results.
Select the flow with `DEVELOPER_FLOW_CASE=build-profile-isolation`. The
self-hosted report is `artifacts/developer-flows/selfhost-profiles.json`.

The `build-stale-lock-retry` flow runs `build` with two FIFO job slots.
After the initial build it changes the include path and makes the private
`Cargo.lock` stale. The gate checks Cargo's exact `--locked` diagnostic,
Make's exit status and the contents of the Cargo target directory. The
original executable must still print its original include path. The flow
restores the lock file and its timestamp, retries the changed build and
verifies that a final warm build leaves the new executable untouched.
The report records `initial_runs`, `rejected_runs`, `changed_runs` and
`runs` alongside the file identities and smoke tests for all four phases.
Select it with `DEVELOPER_FLOW_CASE=build-stale-lock-retry`. The self-hosted
report is `artifacts/developer-flows/selfhost-lock-retry.json`.

Four mixed builds repeat the stale lock recovery through a recursive Make
invocation with two jobs and `--output-sync=recurse`. In both controls GNU
Make runs at both levels. The candidate takes one role in the third run.

| Candidate role | Pipe jobserver | FIFO jobserver |
| --- | --- | --- |
| Parent | `build-mixed-parent-pipe-retry` | `build-mixed-parent-fifo-retry` |
| Child | `build-mixed-child-pipe-retry` | `build-mixed-child-fifo-retry` |

The parent unexports `RMAKE_INCLUDEDIR`. The child must recover the path
with spaces as a command-line variable from `MAKEFLAGS`, then run the
repository's `build` recipe. On rejection the child reports Cargo's error
101 and the parent reports its child's error 2. Each phase records both
live Make executables from Linux `/proc`, the full flags and the jobserver
device and inode under `jobserver` in the file witness. A recursive probe
checks pipe descriptor access modes without reading any tokens. Both levels
must see the same jobserver. The FIFO must disappear when the parent exits.

For example, run `make test-developer-flows DEVELOPER_FLOW_CASE=build-mixed-child-pipe-retry`.
The self-hosted reports use `artifacts/developer-flows/selfhost-mixed-<role>-<style>.json`.

The `build-compile-error-retry` flow uses two pipe job slots and recursive
output synchronization. After a successful build, the gate changes the
include path and inserts a `compile_error!` in its private `src/main.rs`.
It checks the exact compiler and Make diagnostics, captures the digest of
Cargo's cached error and runs the original executable again. Cargo can
update its incremental files during compilation. The original executable
must keep its identity, contents, mode, timestamp and compiled include path.

The gate restores the source bytes and modification time, then retries in
the same target directory. The retry must remove the cached diagnostic and
produce an executable with the new include path. A final warm build must
leave that product untouched. The report stores `diagnostic_sha256` in
each phase's file witness. Only the rejected phase has a non-null digest.
Select it with `DEVELOPER_FLOW_CASE=build-compile-error-retry`. The self-hosted
report is `artifacts/developer-flows/selfhost-compile-retry.json`.

The `release-compile-error-retry` flow starts with both Cargo profiles
built into the same private target directory. An error in a release-only
Rust module makes `build release` fail after the warm development build
finishes. Both existing executables must keep their bytes, modes, identities
and timestamps, and both must still run. Only the release build may cache
the diagnostic. The reports retain both dependency-file digests and confirm
that the module belongs only to the release profile.

After restoring the module and its timestamp, the gate changes the compiled
library prefix and retries the release goal. The release executable must
change, the cached diagnostic must disappear, and a warm retry must preserve
both outputs. Select the flow with
`DEVELOPER_FLOW_CASE=release-compile-error-retry`. The self-hosted report is
`artifacts/developer-flows/selfhost-release-compile-retry.json`.

The fixture runs warm oracle bootstrap and retries it after a real advisory
lock conflict in the same disposable workspace. It compares both transcripts
and checks that the installed oracle and lock file are preserved. The integrity
retry checks that warm bootstrap rejects a private executable with the wrong
digest before running it, then succeeds after the verified bytes are restored.
The gate also runs six real Cargo clean modes (including parallel pipe jobserver
and `-n`, `-q`, `-t` guards) and a manifest validation retry. Cargo rejects a
duplicate workspace resolver without changing either target tree. The fixture
restores the manifest bytes and modification time, then retries in the same
workspace and checks that only the selected compiled target is removed.

The `cold-bootstrap-oracle-archive-retry` flow starts without an installed
oracle and rejects a corrupt copy of the GNU source archive in its private
cache. It checks that the rejected run leaves the archive, lock, and absent
install intact. The retry uses a verified archive to build and install GNU
Make in the same fixture. The gate compares every installed file. It verifies
each generated profile and compares the GNU executable after accounting for the
ELF build-ID note and the temporary source directory embedded by the compiler.
The report retains each profile and original executable digest and transcript.
Select the flow with
`DEVELOPER_FLOW_CASE=cold-bootstrap-oracle-archive-retry`. The self-hosted
report is `artifacts/developer-flows/selfhost-cold-oracle-retry.json`.

The report retains three filesystem observations per engine for the catalog
destination retry and the invalid-manifest clean retry. The entries include
relative paths, modes, file digests, and the clock and identity comparisons
used to verify the installed package, protected files, and selected target
removal. File contents are omitted.

The native x86-64 dynamic musl job runs both recovery cases with its signed
GNU reference profile and retains the report with the other native artifacts.

Select the combined packaging and cleanup flow with
`make test-developer-flows DEVELOPER_FLOW_CASE=catalog-install-clean-keep-going`.
It starts with real compiled products in the explicit and default Cargo
target trees. With a blocked catalog directory, `catalog-install clean`
returns status 2 and preserves both trees. Repeating with `-k` returns
status 2 and removes only the explicitly selected tree. After clearing the
blocker, the same goals finish the package and report that cleanup removed
zero files. All phases reuse the staging tree and preserve its unrelated
file. The report retains each invocation and the stage and target witnesses.

The three benchmark preconditions require the real oracle and release
prerequisites, exact failures, and no result file. The positioned Cargo
completion time is the only variable transcript field. No latency is collected
by this gate.

This gate needs a provisioned pinned Rust toolchain and verified GNU oracle.
The cold bootstrap retry reuses the verified source cache when available.
Use `DEVELOPER_FLOW_CASE=clean-parallel-pipe` for one case.
