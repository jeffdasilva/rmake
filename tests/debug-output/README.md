# Original deterministic debug-output profiles

Use these tests to compare GNU Make 4.4.1 and rmake diagnostics with the same
Makefile, process arguments, and starting files. Most cases compare text and
file effects. Held-worker cases also check the output visible before a real
recipe process can finish.

## Run or replay the gate

From the repository root, run the full debug gate or select one case.

```sh
make test-debug-output
make test-debug-output DEBUG_CASE=debug-remake-cache-include-current-existing-ordinary
```

The normal target writes `artifacts/debug-output/development.json`. To test an
existing optimized binary or select several cases, use the runner directly.

```sh
python3 tools/debug_output.py --candidate target/release/rmake \
  --case debug-bare-basic \
  --case debug-remake-cache-include-current-existing-ordinary \
  --report artifacts/debug-output/focused-release.json
```

Use `--oracle PATH` to select a verified reference, or `--oracle-only` to check
the expected models against GNU Make without evaluating rmake. See the
[testing guide](../../docs/testing.md) for reference setup and how to interpret
a replay.

## Read a case result

Each case runs GNU Make twice in the same reset workspace, followed by rmake.
The checks include stdout and stderr bytes, exit status, the complete expected
filesystem, and ordered effects in `seen`. Inputs specify timestamps when
timing affects a rebuild. A process bound, an unexpected file, or an uncollected
child fails the case.

The fixture knows the workspace and invocation paths before either engine runs.
`@WORK@` and `@BIN@` insert those paths into the expected streams.
GNU versions printed when debug starts must match exactly. The one explicit
`--version` case compares each engine's banner at its declared position, then
checks all other bytes and the surrounding effects.

## Find a case

| Case group | What it checks |
| --- | --- |
| Original and extension cases | Debug levels, option reset and serialization, trace, startup and live flags, source annotations, and output order. |
| Child and goal waits | Real workers held at declared boundaries, `.WAIT` and targeted `.NOTPARALLEL`, and the exact trace after a child can finish. |
| [Old-file cases](../../tools/debug_output.py) | The `debug-old-file-` cases use an escaped compiler-style dependency file and a non-UTF-8 header name. They check `-o` and its aliases, repeated visits, parallelism, makefile remakes, changes to `MAKEFLAGS`, and `.SECONDARY` with and without `-W`. All input clocks must stay fixed. |
| [Newer secondary queries](../../tools/debug_output.py) | The `debug-newer-query-` cases check a regular `-W` header under a serial query. A stopped query, keep-going and recursive commands distinguish a repeated visit from a repeated execution. Basic and verbose output check the first change and the final file time separately. A header without a recipe distinguishes a normal phony prerequisite from one marked intermediate by global `.SECONDARY`. |
| [Phony inputs](../../tools/debug_output.py) | The `debug-phony-assumed-` cases check `-o` and `-W` on a phony input with and without `.SECONDARY`, including a repeated input, a named goal and a parallel query. Forced updates check equal what-if clocks and the cached verdict on a second query visit. They compare each visit, recipe output, status and file clock. |
| [Nested sources](../../tools/debug_output.py) | The `debug-nested-source-` cases check which inputs get a visible visit when two missing intermediates share a header. They cover global and named `.SECONDARY` and a forced query with a newer source. |
| [Revisited sources](../../tools/debug_output.py) | The `debug-revisited-source-` cases compare two consumers of a shared unruled source. They assert a silent reinspection when the second consumer stays current and the visit order and recipe effects when it is stale. |
| [Parallel archive creation](gpath-completion.toml) | The `debug-gpath-archive-` cases hold the recipe until a dependent, repeated goal or failed sibling reaches its expected message. They check the searched name, archive bytes, timestamps and output order. The `debug-gpath-ordinary-` cases put a repeated goal on either side of a client to check the same ordering for an ordinary file. |
| [Parallel goal revisits](parallel-revisits.toml) | The `debug-parallel-revisit-` cases check repeated local goals and client ordering. Held archive recipes distinguish a tentative VPATH lookup from a declared destination, including selective search and an unrelated GPATH. |
| [Shared goal order](shared-goal-order.toml) | A prerequisite requested as a later goal reports completion while a sibling still runs. Both worker completion orders use a verified child wait. |
| [Shell expansion cases](shell-pass.toml) | A goal visit after a shell command finishes during recipe expansion, secondary expansion or a late include. Startup and skipped branches serve as controls. |
| [Recursive question cases](recursive-question.toml) | Forced exit status one, nested and double-colon parents, keep-going and current children, and directory messages around a sub-make include. |
| [Remake cache cases](remake-cache-phase.toml) | Required and optional reads, restarts, named goals and cached results. Eight cases hold workers across Makefile and ordinary phases. Four more check verbose output enabled in the middle of ordinary traversal. |

These fixtures use ordinary Makefiles and shell recipes. The
[JOBS comparisons](../../docs/job-debug.md) use live process relationships to
check diagnostics that include process IDs or addresses. The
[compatibility audit](../../docs/m3-m6-audit.md) tracks remaining combinations.

In the [recursive query](recursive-question.toml) with `-j2 -w`, the
parent and child share stdout. A target-specific `.SHELLFLAGS` script
waits for the driver to observe both parent wait messages before it runs
the original `$(MAKE) -C sub out` line. The command echo, the child banner
and both pipe jobserver announcements still have to match byte for byte.

## Historical reports

The early campaigns and their negative controls are retained with their source
and executable identities. The first 40 models pass the pinned GNU reference
twice. The early rmake binary passed one. A later revision added 14 reader and
option boundaries, then added child-lifecycle cases. A historical observer fix
treated `ESRCH` like `ENOENT` when an observed child exited, and retained a
control for other read errors.

| Evidence manifest | Contents |
| --- | --- |
| [history.json](history.json) | Original 40 models, raw and refined observations, and earlier wording and order hypotheses. |
| [extension-history.json](extension-history.json) | The 14 added input and option cases, raw observations, and earlier binary results. |
| [qualification-v2.json](qualification-v2.json) | Full 54-case debug comparison, native and directory checks, and preceding-binary results. |
| [qualification-children.json](qualification-children.json) | Both 64-case child-lifecycle runs and the two failures on the preceding debug binary. |
| [child-history.json](child-history.json) | Original child models, first predictions, corrected traces, and explicit worker completion boundaries. |
| [performance-v2.json](performance-v2.json) | Elapsed and allocation reports, helper sources, and workload inputs for the earlier debug version. |
| [performance-children.json](performance-children.json) | Paired timing and allocation reports for the child-lifecycle change, including regressions. |

Historical measurement notes preserve the workloads, compared revisions and
observed regressions. Read the [earlier debug measurements](../../docs/benchmarks/debug-output.md)
and [child-lifecycle measurements](../../docs/benchmarks/debug-children.md) with
their linked reports. The [JOBS measurements](../../docs/benchmarks/job-debug.md)
and [raw performance archive](../job-debug/performance.json) cover the separately
held process and token comparisons.
