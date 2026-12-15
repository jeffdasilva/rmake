# Runtime include metadata and current RHS state

Special MAKEFLAGS assignments now evaluate .INCLUDE_DIRS append effects with the
complete database. A new resolved include search remains owned until metadata
finishes. Nested resets can publish their own search while the outer metadata
continues; the outer completion then publishes its original search. No mutable
RefCell borrow crosses an evaluation effect. An error or cancellation drops an
unfinished publication. Each include still opens its input afresh.

MAKEFLAGS and MFLAGS canonicalization follows metadata construction. Finalization
selects the current option state after nested effects rather than restoring an
older snapshot. A passive post-read GNUMAKEFLAGS decode accumulates include
operands without reconstructing search; a subsequent actual MAKEFLAGS reset
activates those operands. These are distinct GNU phases.

Immediate RHS effects can also change the binding being assigned. Append now
uses its current value while retaining the originally selected append flavor;
final priority is checked after RHS evaluation, so a newly installed stronger
binding survives. The removed-binding append fallback is unchanged. This does
not establish complete safety or compatibility for arbitrary destructive nested
redefinitions.

A shared typed database definition entry preserves source identity independently
of evaluation location and chooses RHS timing through the assignment engine.
Literal RHS values avoid setting up a database evaluator, while still invoking
special setters. Shell assignments and values containing dollars retain full
database evaluation. No effect or filesystem observation is cached or skipped.

## Late opens of phony files

When a recipe successfully includes an existing ordinary `.PHONY` file, its
next serial visit samples the file's physical timestamp. A current file can
skip its recipe. A stale file can run its recipe and still pass the sampled
timestamp to a normal dependent. A file removed after the include is missing
when visited. Startup includes retain their ordinary phony behavior.

With general `VPATH` or a selective `vpath`, an ordinary serial visit uses
the local source clock while that source exists. After a successful late open,
a subsequent removal lets the normal search find a physical replacement. The
replacement spelling and clock belong to the searched file record. An include
that never opened leaves the ordinary missing phony state.

A `GPATH` directory that does not match the replacement still allows an
existing local source to supply its clock. When a successful late-opened
source disappears and its replacement matches `GPATH`, the permanent name
carries the pending clock observation. The direct goal summary and dependent
recipe report that name.

Opening a phony source before its recipe is scheduled also restores its clock
during parallel goal execution. A successful required include can establish
it while unrelated recipe children are running. The maintained cases verify
the dependent's freshness and the permanent `GPATH` name through files
written by the recipe children.
A real parallel recipe keeps the clock from that first visit through its
last command. A failed include during the job still clears the observation
before the dependent compares its prerequisites.

An include can also open the phony source while its own recipe child is
running. The clock is sampled after the opening recipe finishes expanding and
before its child starts. Expansion can change the local timestamp or expose a
search-path replacement. Once observed, the local time survives a later touch
or removal by a child. The dependent compares the retained time when the phony
recipe completes. A missing local timestamp or search result also survives a
later child recreating the local file. A second successful include can reset a
missing observation and expose the recreated file.
If an include fails after opening the held source earlier, the reader marks
the source missing and clears its sampled clock and search result. Another
successful include can sample a fresh clock before the held recipe finishes.

Secondary expansion can open a source before Make visits the resulting
prerequisites. A successful read lets that visit check a phony file's physical
timestamp. A failed optional read records a missing file even when a later
expansion creates it. Another successful read clears that missing state.
The order applies to explicit, static pattern and implicit rules during a
makefile remake and to parallel goals.
[Generated source](../tests/cases/include-remake-secondary-phony-current/Makefile) ·
[Repeated reads](../tests/cases/include-remake-secondary-last-open/Makefile) ·
[Parallel goal](../tests/cases/include-late-secondary-last-miss/Makefile)

Dry-run, touch and query use the same source timestamps to decide which
targets need updating. A query returns zero for a current dependent and one
for an older dependent. Read effects also apply when Make expands a command
for display or prepares the shell or exports for a forced command.
[Current query](../tests/cases/include-late-mode-query-current/Makefile) ·
[Stale query](../tests/cases/include-late-mode-query-stale/Makefile) ·
[Dry-run directory search](../tests/cases/include-late-mode-dry-search/Makefile)

A recipe that remakes a makefile also records successful phony includes.
During a parallel remake, a phony prerequisite can be held in its own recipe
while a sibling reads the file. Its dependent uses the sampled clock and
search result before the makefile update completes.
Includes evaluated while expanding exported values, `SHELL`, or `.SHELLFLAGS`
also reopen the clock during a remake. A read before the first visit can keep
the current phony prerequisite and its dependent from rebuilding.
If the remake phase settles in the same process, later goals use the
reopened clock, including a local source or a permanent `GPATH` replacement.
When a generated makefile triggers a restart, the new process reads its
sources and establishes their clocks again.

During dry-run, query, or touch, directory search still permits parallel
remakes of distinct unqualified makefiles that were left unnamed on the
command line. The unnamed makefile recipes run with ordinary update flags.
After a changed source triggers a restart, the requested mode is restored for
the ordinary goals. An unchanged source leaves the current process in place.

Without directory search, a relative include such as `cfg/gen.mk` can also
run its prerequisites in parallel. This applies to required and optional
includes, even when the ordinary goal shares their directory. Naming the
include itself as a goal keeps the requested mode for that visit. An explicit
`.WAIT` still orders the prerequisites.
[Required query](../tests/cases/include-remake-directory-required-query/Makefile) ·
[Optional dry run](../tests/cases/include-remake-directory-optional-dry/Makefile) ·
[Named source](../tests/cases/include-remake-directory-named/Makefile)

The original fixtures cover the current, removed and stale cases. GNU Make
4.4.1 `src/read.c` (`eval_makefile`), `src/file.c` (`snap_deps`) and
`src/remake.c` (`update_file_1` and `notice_finished_file`) were consulted for
when the missing timestamp is reset and when the sampled timestamp is retained.

## Original coverage and limits

155 required original cases comprise 138 include/effect/phase controls, three
finite failure controls, twelve current-RHS value/priority controls and two
output-checked scaling controls. Include coverage crosses reader, eval and recipe
sites, direct and prepared startup, serial, pipe-jobserver and synchronized modes.
It includes old search during evaluation, nested publication, weak simple versus
recursive metadata bindings, flag-normalization ordering and passive/active late
include switches. Both frozen builds match independent models and two pinned GNU
observations for every final fixture. The preceding build fails 102 cases and
passes 53 controls. The ordinary corpus becomes 10,865 required / zero pending;
17 approved safe-error exceptions remain separately gated with zero conformance
credit.

Three core tests protect old-search visibility, failure disposal and
nested publication with current inner flags. New staged interruption coverage
adds 42 cells over seven signals and three buffering modes, including shell
capture inside metadata eval. Three repetitions pass under both builds and the
GNU self-test; candidates reap owned capture children and execute no forbidden
later effect. All preceding 378 interruption programs and arguments retain their
exact fingerprint; the full inventory is now 420.

The initial nested-metadata model omitted the plain inner directory appended by
the nested construction. Two GNU observations and source review corrected that
incomplete model; [historical evidence](../tests/research/runtime-include-phases.json) retains the original expected bytes and observations.
The initial scaling input appended bare s after complex option words, where it is
ignored. The refined input uses explicit -s to exercise silent activation while
retaining the independent expected output. No output model was rewritten to fit
candidate behavior, and neither incomplete model earned conformance credit.

The passive late-include fix reduced the original nineteen startup metadata
research cells to twelve finite mismatches. The
[constructor metadata follow-up](constructor-metadata.md) later qualified
all nineteen as required fixtures. Real exec, directory/debug/database output,
old/new-file assumptions, shuffle, native/Guile, locales, broader profiles
and integration/performance gates remain in the [audit](m3-m6-audit.md).
Development resource limits are not general compatibility exceptions.

GNU Make 4.4.1 main.c reset/post-read phases, read.c include construction and
variable.c definition behavior were consulted from the verified archive, SHA256
`dd16fb1d67bfab79a72f5e8390735c49e3e8e70b4945a15ab1f81ddb78658fb3`.
GNU source is copyright Free Software Foundation, Inc., GPL-3.0-or-later. Rust,
models and tooling are original; no upstream implementation or tests were copied
or translated. No unsafe Rust or GNU execution fallback is added.

## Frozen validation and performance

Formatting, warnings-denied lint, 460 Rust and 426 tooling tests pass. The preceding 10,863
ordinary cases pass the development comparison; both final environment-priority
controls also pass against two GNU observations under each build. Full frozen rmake-driven
development/optimized acceptance and exact-head CI are required before merge;
the PR records their final results.

Debug SHA256:
`e6397d337972dee32c2f9bb0679420e5aa46cecae47f9072319f9bbef4c5aed5`.
Release SHA256:
`71d0560f49f629629c643c973327fe79b97d9dff6b3d1e543e96d5d6fe93a904`.

The literal-RHS fast path was added after a first timing run showed extra cost in
repeated resets. Its eligibility is syntactic and conservative: shell and dollar
values keep the evaluator; all special setters still run. The new scaling suite
requires every metadata info effect, including the initial construction, and the
expected silent activation. Missing effects or ignored switch spelling cannot
pass the model.

Reproduce through `make bench-compare BENCH_SUITE=runtime-includes
BENCH_CANDIDATE=/path/to/current BENCH_BASELINE=/path/to/preceding
BENCH_REPEAT=101` on one line. Timings include process startup, use alternating
engine order and exact output checks, and are not isolated or statistically
qualified. No general speedup or GNU parity follows from these observations.

Six sequential reports contain 101 alternating samples per engine and workload,
with exact output checks and no independent local builds, tests or probes during
timing. Host activity was not controlled. GNU and rmake both drove the Makefile
benchmark flow. Several medians are higher than preceding rmake, including about
7 percent on repeated include resets. Current-binding priority probes and full
database metadata evaluation add real work. This remains performance work to
improve, not evidence of general parity.

| Workload | GNU ms | Current ms | Preceding rmake ms |
| --- | ---: | ---: | ---: |
| tiny-noop | 0.714 | 0.893 | 0.892 |
| large-noop | 11.637 | 30.637 | 30.377 |
| expansion | 3.036 | 5.665 | 5.327 |
| startup-arguments-0 | 0.695 | 0.813 | 0.803 |
| startup-arguments-1000 | 2.309 | 2.262 | 2.184 |
| startup-arguments-5000 | 27.604 | 9.186 | 8.883 |
| eval-arguments-0 | 0.650 | 0.770 | 0.759 |
| eval-arguments-1000 | 3.055 | 2.010 | 1.924 |
| startup-effects-0 | 0.651 | 0.766 | 0.762 |
| startup-effects-1000 | 2.535 | 3.197 | 2.964 |
| initial-flags-0 | 0.663 | 0.818 | 0.807 |
| initial-flags-1000 | 2.626 | 3.060 | 2.879 |
| runtime-includes-0 | 0.696 | 0.825 | 0.822 |
| runtime-includes-1000 | 3.067 | 8.278 | 7.716 |

Raw reports: [core](benchmarks/runtime-includes-core.json), [startup-arguments](benchmarks/runtime-includes-startup-arguments.json), [eval-arguments](benchmarks/runtime-includes-eval-arguments.json), [startup-effects](benchmarks/runtime-includes-startup-effects.json), [initial-flags](benchmarks/runtime-includes-initial-flags.json), [runtime-includes](benchmarks/runtime-includes-runtime-includes.json).

[Startup metadata recursion and diagnostic frames](startup-metadata-recursion.md)
subsequently closed the recorded shell-depth gap and added source-aware startup
error coverage.
