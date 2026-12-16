# Invocation-only old and what-if files

The executable implements `-o`, `--old-file`, `--assume-old`, `-W`,
`--what-if`, `--new-file` and `--assume-new`. Attached and separate short
operands and exact long spellings retain their filename bytes and ordinary
initial path preparation. Operands do not become goals or recursive flags.

An old-file declaration bypasses that ordinary file's rules, secondary
expansion and prerequisite traversal. It behaves as an existing, logically
old file even when absent on disk. A what-if declaration supplies a logical
newest timestamp: prerequisites are still visited and errors still matter,
but a later physical update cannot overtake the assumed timestamp. A phony
file's initial missing timestamp can also be overridden. Combined old/new
operands suppress its own rules and make dependents see the newest age,
regardless of operand order. Forced builds retain GNU's `$?` behavior.

With [verbose diagnostics](debug-output.md#trace-a-header-skipped-with--o),
the first visit to an ordinary `-o` prerequisite still appears in a dry run,
question or touch mode, and a parallel build. A second visit in the same
pass can prune the file even if the Makefile enabled verbose output between
the two visits.

These are invocation inputs. Initial inherited MAKEFLAGS/GNUMAKEFLAGS values
participate, whereas additions while reading, command-line `--eval`, ordinary
command-variable MAKEFLAGS bindings and recipe-time flag changes do not add
assumed files. Neither file switch is exported automatically to a recursive
make. A restart reconstructs the original invocation. It applies old-file
assumptions during makefile remaking and publishes what-if records for normal
goals afterward. The initial invocation, including an imported restart counter
of zero, applies both during remaking. Late publication updates a completed
file's logical timestamp and retains its cached update status. A cached
double-colon chain still visits its newly published input record in the
ordinary goal phase. With keep-going, a same-pass visit can see the declared
head's success and the tail's logical time. A later pass observes the tail
failure.

## Preserve a phony header's what-if age

Suppose a build regenerates `config.h` through a phony prerequisite
and compiles `main.o` only when `$?` contains a changed input.
With [`-W config.h`](../tests/cases/assumed-phony-update-changed/Makefile),
the header keeps its logical newest clock after its recipe finishes.
An existing object sees `config.h` in `$?` even when the header is also
listed in `.SECONDARY`. Giving the object the same clock with
[`-W main.o`](../tests/cases/assumed-phony-update-async/Makefile)
lets the header recipe run without triggering an otherwise current object.

A [stopping query](../tests/cases/assumed-phony-update-query-stop/Makefile)
can settle on the cached result of a phony secondary. A later recursive
line then stays unexecuted. [Keep-going](../tests/cases/assumed-phony-update-query-keep/Makefile)
allows the deferred pass to continue.

## Query a newer what-if intermediate

Suppose `main.o` depends on two secondary files, `config.h` and `audit`.
The header has a forced prerequisite and the audit recipe starts a submake.
In [`make -q -W config.h main.o`](../tests/cases/assumed-new-query-stop/Makefile),
the logical header clock is already newer than the object's. Make can
finish checking the ordinary inputs before it visits the header recipe.
If that visit answers the query, the later submake stays unstarted.
[Adding `-k`](../tests/cases/assumed-new-query-keep/Makefile) allows the
submake to run, so a query can still have visible side effects.

This check applies to a regular intermediate with a strictly newer clock.
An [order-only header](../tests/cases/assumed-new-query-order-only/Makefile)
cannot force an otherwise current object to update. A separate `-o` for
the same file keeps its own recipe suppressed.

If a dependency file lists the header twice, a serial query can report
two visits even though the recipe runs at most once. With `-k --debug=v`
the second visit reports the first verdict. A successful recursive line
can leave the physical header older than the object. The first occurrence
reports the change from its what-if time as newer, even under `-B`. The
second compares the final file time and reports older.

## Inspect an assumed-old intermediate

Consider a build where an object uses a generated header and the header
depends on a source file.

```make
.SECONDARY: obj.h
obj.o: obj.h
	$(CC) -c obj.c -o $@
obj.h: obj.c
	./generate-header obj.c > $@
```

`make -o obj.h obj.o` skips the header recipe. If `obj.o` exists, make
still checks `obj.c` against the object's timestamp. Editing `obj.c` can
therefore trigger compilation. The header keeps its logical old timestamp,
so it appears in `$<` and `$^` but can be absent from `$?`. Each object
sharing that header uses its own clock. A parallel build waits for any
running source update before deciding whether to compile.

The [raw filename fixture](../tests/cases/old-intermediate-raw-implicit/Makefile)
uses implicit rules. The [shared object fixture](../tests/cases/old-intermediate-shared-parents/Makefile)
checks that a delayed prerequisite expands only once. Other cases cover a
missing input, [question mode](../tests/cases/old-intermediate-query-stop/Makefile),
and the ordinary file and combined `-o`/`-W` controls. This comparison keeps
the existing [intermediate cleanup policy](intermediate-policy.md).

## Restarts and double-colon declarations

The restart cases cover normal goals, non-executing modes, imported counters
and ordered double-colon visits. A synthetic double-colon entry can select a
pattern rule or fall back to `.DEFAULT`. The selected recipe has its own
automatic variables and prerequisites. Its inferred children enter the
ordinary graph, and the declared rules retain their individual state. The
models cover a fresh invocation, publication after a completed remake, and
the first ordinary visit after publication. GNU compares each raw `-W`
operand to the already prepared spellings before resolving it. Thus
`-W cached -W ./cached` adds two synthetic branches, while the reverse
order adds one. Each branch performs its own implicit search and uses the
same initial comparison time. A stopping query can search multiple synthetic
branches for each ordinary goal. The first out-of-date result stops that
chain when keep-going is disabled. Four additional fixtures cover a prior
query verdict, a prior current goal, an indirect visit, and a cached chain
after a restart. During a serial stopping query for one explicitly named
source, each current synthetic branch can contribute its settled clock to the
reread decision. A query verdict stops the chain. GNU can hang when an earlier
goal has returned an out-of-date
query result and a later double-colon chain has additional unvisited inputs.
rmake bounds this traversal by stopping the chain at its out-of-date result.

The optional owned table exists only when at least one operand is present.
Its logical old/new values use checked SystemTime values outside the pinned
GNU filesystem timestamp range. No assumed value is written to the filesystem.
Normal completed updates release the new assumption; hypothetical ordinary
updates do not outrank a newest parent. Phony hypothetical completion retains
its separate missing-file semantics. Physical timestamp witnesses are required
in addition to the normal byte/type/mode filesystem comparison.

An eligible VPATH record supplies its logical age during directory search.
When an explicit source target finds a physical file whose qualified record
is only an input, the search observes its physical age. GPATH retains the
newer age when it merges that observation into the qualified record. An
old-file assumption can still suppress the merged target's recipe while
dependents use the observed physical age. Nineteen original fixtures cover
these distinctions, including selective search, query, dry-run, symlink times
and an aliased archive member.

Makefile remaking uses the active invocation assumptions. Existing double-colon
branches keep their physical times and declared rules: `-o` does not suppress
them. A what-if double-colon operand adds a trailing input-only record. Its
missing-rule error occurs in queue order, after preceding updates; a non-keep
query can stop before reaching it. This behavior is an ordinary finite GNU
compatibility requirement, with no safe-error exception credit.

Without keep-going, an old-file or active what-if entry can revisit the
blocked head of a serial optional makefile's double-colon chain. This
visit reports the retained missing-prerequisite error and stops before
ordinary goals. After a restart, what-if entries publish in the ordinary
goal phase.

For an existing serial source in regular mode, a fresh what-if entry
can settle on a physical timestamp even when no recipe runs. The
comparison uses the entry's initial assumed timestamp, so this logical
change can cause a restart. Failures can suppress that verdict while
physical timestamp changes still follow the source remake rules.
A serial source named under dry-run or query can also restart when every
declaration and the synthetic entry stay current at the same physical
timestamp. A simulated declaration can leave the entire chain logically
new, preserving the synthetic entry's assumed timestamp. Multiple assumed
entries, missing sources, parallel scheduling and other changes during
named nonexecuting modes need separate coverage. After an unrelated
optional source fails, a single assumed entry can restart a serial
invocation when a completed dry-run, question or touch update leaves
its result on the successful named source head. A physical touch under
`-qt` retains its completion result when a later optional recipe
restores the original timestamp. Under `-k`, a settled required failure
can also cause a reread through these completion results. The required
source then determines the failure status.

In a successful ordinary parallel pass, an existing named source with one
assumed entry can settle on its physical time after its order-only prerequisite
finishes. The reread decision uses the settled result after the other remake
workers drain. The held remake models cover pipe and FIFO jobservers and writes
on either side of the order-only prerequisite's completion.

A required named double-colon source under `-k -n -W` can overlap ordinary
remake workers when its single synthetic entry selects an empty implicit
recipe. The held checks cover current and simulated entries, physical
sibling changes, and a required worker failure.
In ordinary parallel mode, a synthetic recipe can also restore the source's
recorded read time with its physical refresh. The successful synthetic entry
can trigger a reread even when the recipe leaves the source unchanged.

## Qualification and limits

631 independently modeled required cases cover 405 ordinary graph/mode cells,
123 phony/delayed/double-colon/physical-time/recursive/missing-rule cells,
25 ordered double-colon and status-message controls, 23 activation/cleanup/
secondary-expansion cells, and 55 initial-phase, VPATH/GPATH, remake and repeated
operand controls. Modes include normal, query, dry-run, touch, parallel,
output synchronization, always-build and keep-going query. Inputs create explicit
historical nanosecond timestamps; the delayed control crosses one wall-clock
second. They do not infer correctness from status alone.

Each final model agrees with two bounded pinned GNU Make 4.4.1 observations.
Preceding rmake has 560 mismatches and 71 controls across this family.
Both frozen development and optimized executables match output bytes,
status, file bytes/types/modes and link relationships without leftover children
or a reached execution limit. [Raw evidence](../tests/research/assumed-files.json)
retains all inputs, arguments, environments, identities, models and observations.
41 rejected original models remain unchanged with zero credit; independently
named refinements correct their documented timestamp, phony, double-colon,
phase, VPATH and output-escape assumptions.

Five new Rust tests protect the absent-table path, byte identities, independent
old/new properties, logical timestamp range, real-update release, double-colon
records and recursive/live flag ownership. Tooling tests protect qualification,
physical witnesses, phase distinctions and discarded-model history. Standard
Makefile conformance flows discover all new cases; the frozen rmake-driven
`m5-acceptance` and exact-head development/optimized CI must pass before merge.

The ordinary corpus becomes 16,027 required / zero pending. The same 17 approved
safe-error exceptions remain separately gated. This is an implemented option
slice, not complete M3/M6 acceptance. Abbreviations and malformed usage, complete
option/resource/profile interactions, native loading, enabled Guile, remaining
CLI/debug/database/directory output, real self-exec/stdin lifecycle, locales,
integrations and general performance parity remain open in the
[M3/M6 audit](m3-m6-audit.md).

The qualified profile is Linux x86-64/glibc, C locale and disabled Guile.
Oracle profile: `92525c9784f4dd471cceb12ce66a9d367e267b638e1384cdc29962b738d16de7`.
Oracle binary SHA256: `b8806e8eb7452ed9b7ed5e18cb7e76ff9abd488c9d62a266a398d8044fade974`.
Verified source archive SHA256: `dd16fb1d67bfab79a72f5e8390735c49e3e8e70b4945a15ab1f81ddb78658fb3`.
GNU's manual and timestamp domain declarations were consulted as references.
Rust, Makefiles and tooling are original; no GNU implementation or tests were
copied or translated, and GNU is never an execution fallback.

Frozen debug SHA256: `c3983be56a41cc8e0d9c2374a5c0e051fb4c7ee708e1cf09f8428d4b2ea76c52`.
Frozen release SHA256: `8d5f31806ce4a4b59e39b16aef179d27341ffc59423109dc35b1887fd4033540`.

## Measurements

Four retained reports contain two sequential batches of 101 alternating samples
per engine/workload, with two warmups and exact output checks. Pinned GNU drives
A and frozen rmake drives B through the top-level Makefile. No unrelated local
build, test or probe campaign runs during these measurements. Baseline is the
preceding published runtime rebuilt in this same worktree; all measured inputs
already behave correctly on it. Newly accepted option cases earn no timing
credit. Host activity is uncontrolled; there are no confidence intervals,
CPU/RSS/I/O measurements or performance thresholds.

| Workload | GNU / candidate / preceding median ms A | GNU / candidate / preceding median ms B | Paired preceding/candidate A / B |
|---|---:|---:|---:|
| tiny-noop | 0.633 / 0.763 / 0.753 | 0.622 / 0.707 / 0.696 | 0.987 / 0.993 |
| large-noop | 11.059 / 30.218 / 29.806 | 11.043 / 30.051 / 29.645 | 0.987 / 0.987 |
| expansion | 2.741 / 4.921 / 4.943 | 2.865 / 5.101 / 5.109 | 1.000 / 0.998 |
| function-bodies-0 | 0.850 / 1.337 / 1.324 | 0.958 / 1.419 / 1.417 | 0.993 / 0.998 |
| function-bodies-16 | 3.622 / 7.138 / 7.152 | 3.839 / 7.490 / 7.467 | 0.995 / 0.993 |
| function-bodies-48 | 9.887 / 22.126 / 22.307 | 10.315 / 23.313 / 23.494 | 1.008 / 1.010 |

Ratios above one favor the candidate. These controls show mixed small changes,
with no general speedup or GNU performance parity claim. The option table is
absent for ordinary invocations; compatibility work still changes execution and
comparison paths. Broader workload and allocation/cache acceptance remains open.
Raw reports: [core A](benchmarks/assumed-files-core-a.json),
[core B](benchmarks/assumed-files-core-b.json),
[functions A](benchmarks/assumed-files-functions-a.json),
[functions B](benchmarks/assumed-files-functions-b.json).
