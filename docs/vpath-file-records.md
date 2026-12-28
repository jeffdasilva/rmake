# Declared file records in VPATH search

Directory search can select a filename entered by a Makefile even when that file
does not exist yet. If the original name is an explicit target, a prospective
record must itself be a target; an ordinary mentioned prerequisite or scope-only
record is not sufficient. For a non-target original, those records are eligible.
An ineligible record can still be selected when its physical file exists.
An existing local file wins. Selective `vpath` entries precede global `VPATH`,
and an earlier eligible declaration wins over a later physical search result.

In an ordinary serial build, a permanent `GPATH` rename can select an
[absent declaration](../tests/cases/gpath-renamed-search-selected/Makefile).
Search then starts again under the new name before the declaration's
recipe is considered. [Several declarations](../tests/cases/gpath-renamed-search-multiple/Makefile)
can lead to an existing file. A [tentative result](../tests/cases/gpath-renamed-search-tentative/Makefile)
can supply its timestamp without another permanent rename. A reference
that has yet to be visited still shows the name from the first merge.

A search result now carries its identity independently of an optional timestamp.
Missing declared outputs are not treated as physical files with an invented date.
The engine merges into an existing searched record before rule selection, scope
activation or secondary expansion. This also happens without `GPATH`. The
searched record retains its recipe, bindings and metadata; source prerequisites
are appended and missing bindings filled. Conflicting recipes retain GNU's three
warnings. Mixed single/double-colon records fail after those warnings.

When every double-colon declaration is current, the parent and database use
the timestamp observed on the selected VPATH file. That sample still applies
if secondary expansion later retimes or removes the file or creates a local
file with the same name. A stale head that runs its recipe discards the
tentative path and can establish a local timestamp.

In a serial build a current head commits the VPATH filename for later
declarations. [Secondary expansion](../tests/cases/vpath-current-head-secondary/Makefile),
automatic variables and [touch mode](../tests/cases/vpath-current-head-touch/Makefile)
use that name. The declarations still share their initial comparison time.
If a later recipe runs, the dependent observes the selected output.
An [order-only prerequisite](../tests/cases/vpath-current-head-order/Makefile)
can run while every declaration remains current and the dependent still
uses the original sample.

When `GPATH` permanently moves a serial double-colon target to a new
name, the first declaration takes the search timestamp. Each later
declaration checks the [physical file](../tests/cases/gpath-declaration-equal/Makefile)
before visiting its own prerequisites. A previous copy can move the time
forward or backward and change both the decision to run and the contents
of [`$?`](../tests/cases/gpath-declaration-changed/Makefile).
The last declaration supplies the clock for the dependent, including
when an [earlier dry run](../tests/cases/gpath-declaration-dry-current/Makefile)
simulated a change. Existing local files and tentative searches that
rebuild locally retain their initial comparison time.

Ordinary VPATH search without an existing destination record remains tentative.
GPATH additionally retains new searched identities. Archive containers use the
same declared-record eligibility before member lookup; implicit viability still
probes the full literal archive-member prerequisite separately.

In an ordinary serial build, secondary expansion can introduce a new `scan`
after search has already selected `inputs/scan`. An earlier prerequisite
or queued goal retains its original binding. The [deferred prerequisite](../tests/cases/vpath-secondary-reentry-payload/Makefile)
can read a new local file, even one created by a
[preceding prerequisite](../tests/cases/vpath-secondary-reentry-producer/Makefile)
after expansion. When both searches still find the same file, the two
occurrences share the completed record.

If the deferred clause names [`inputs/scan` directly](../tests/cases/vpath-deferred-physical-rebuild/Makefile),
it refers to the file already visited. A matching implicit recipe and its
[expansion side effects](../tests/cases/vpath-deferred-physical-effect/Makefile)
are skipped even when a local `scan` has since appeared. A [first visit by
physical name](../tests/cases/vpath-deferred-physical-unseen/Makefile)
still performs its own implicit search.

If a rule discards a tentative path and rebuilds `scan` locally, the
physical key `inputs/scan` still identifies its completed update. A
[deferred occurrence](../tests/cases/vpath-rebuilt-physical-single/Makefile)
uses the recipe name `scan`. This can remove a [duplicate order-only
input](../tests/cases/vpath-rebuilt-physical-order-only/Makefile) and prevents
another [implicit recipe](../tests/cases/vpath-rebuilt-physical-implicit/Makefile)
from running under the discarded name.

A deferred local word such as `scan` instead searches again when its turn
arrives. A [preceding prerequisite](../tests/cases/vpath-discard-late-writer/Makefile)
can publish a file even after expansion. A new local file or an earlier
search result selects its [own implicit rule](../tests/cases/vpath-discard-rule-choice/Makefile)
in the [current parent's scope](../tests/cases/vpath-discard-implicit-input/Makefile).
Immediate references and queued goals keep the original update, including
[its failure](../tests/cases/vpath-discard-old-failure/Makefile). Both records
can display `scan`, so [both occurrences](../tests/cases/vpath-discard-physical-first/Makefile)
appear in `$+` and only one appears in `$^`. When the search finds the same
physical file again, it restores that file's timestamp at the local word.
A preceding physical occurrence has already made its freshness decision.

This applies with [built-in rules enabled](../tests/cases/secondary-builtin-search-local/Makefile)
and with a [selective search path](../tests/cases/secondary-builtin-search-selective/Makefile).
An earlier implicit search for a way to build the file does not bind a
subsequent explicit clause to that same file.

In a serial [dry run](../tests/cases/vpath-dry-reentry-local/Makefile),
expanding a printed recipe can still write a local file through `$(file …)`.
A deferred input can find that file even when a [prerequisite of the
same target](../tests/cases/vpath-dry-reentry-producer/Makefile) creates it.
The [verbose trace](../tests/cases/vpath-dry-reentry-invalidation/Makefile)
announces the target before checking the search directory again.

A serial query also resolves a newly expanded prerequisite when its turn
arrives. If VPATH merges into a previously declared destination or GPATH keeps
the searched name, a repeated lookup of the same file reuses the visited
record. The database shows one physical file record and retains both resolved
prerequisite occurrences when a rule names the file twice.
When the destination has plain double-colon declarations, the query keeps
those branches on their searched record. A parent can retain an out-of-date
verdict from a searched branch whose recipe the query skips.
If expansion creates a local file, the local and physical words can select
separate records while the double-colon branches stay with the searched file.

For a merge into an existing VPATH record, [secondary automatic variables](../tests/cases/vpath-secondary-reentry-automatics/Makefile)
still show the original spelling on an immediate prerequisite. With
[GPATH](../tests/cases/gpath-secondary-reentry-permanent/Makefile) that
prerequisite already has the permanent name. In both cases the recipe
can distinguish the old file from a new local input.

This also holds when the [permanent destination was rebuilt](../tests/cases/gpath-rebuilt-reentry-first/Makefile).
The earlier edge keeps the destination. A deferred occurrence of the
original spelling can find a new local file, including one created by a
[shell command](../tests/cases/gpath-rebuilt-reentry-repeat/Makefile).
If the search selects the same destination again, it reuses the completed
update without running the recipe twice. This includes a destination
[first found after the recipe](../tests/cases/gpath-rebuilt-reentry-post/Makefile).
Its cached result belongs to the destination. It must leave the original
name free for a [new local file](../tests/cases/gpath-rebuilt-reentry-post-local/Makefile).

An [unused prerequisite](../tests/cases/vpath-merged-head-mentioned/Makefile),
a named scope or a command-line goal can enter a searched filename before
a rule exists for it. In a serial build the merge brings only the source's
first double-colon declaration to that record. Even if [another goal
already checked the file](../tests/cases/vpath-merged-head-warm/Makefile),
the newly attached declaration gets its own update check.

The same serial search rules apply to ordinary prerequisites of an
included makefile. A [copy into a GPATH directory](../tests/cases/vpath-remake-input-clock/Makefile)
can make the include stale and trigger a restart. A [previously mentioned
destination](../tests/cases/vpath-remake-input-mentioned/Makefile) can keep
the include current. The include itself retains its read-time filename and
timestamp for the restart decision.

## Merge phase and rule metadata

Double-colon record merging combines the two heads. The destination keeps its
later branches, while the source's later branches do not transfer. Head recipes
and prerequisites follow normal record-merge precedence. Deferred head clauses
keep their own expansion order; a hidden source-tail error remains unevaluated.

Prerequisites and grouped peers prepare searched identities before the ordinary
already-considered check. A completed destination is reused. A newly visited
command-line goal reaches timestamp lookup after that check and can evaluate a
merged destination again, including while an earlier worker is running. The
existing independent worker continuations, job slots, error cleanup and token
handling cover these ordinary VPATH overlaps too. Already expanded command text
retains its earlier values, while a new invocation of the recipe sees merged
bindings without replaying pattern activation.

Parsed rule names, prerequisite words, deferred clauses and command-line goals
strip leading `./` components, including repeated leading separators. Ordinary
owned prerequisite names transfer directly when no stripping is required.
GNU's record lookup also strips that prefix, but its searched hash spelling is
retained. Thus `VPATH=./src` can select a declaration looked up as `src/foo`
without merging into that hash entry. GPATH and ordinary search then differ in
the chosen build name. These lexical behaviors are tested; no canonical-path or
symlink normalization has been added.

With [repeated separators before a basename](../tests/cases/vpath-repeated-separator-second/Makefile),
GNU checks the directory for the original basename before replacing its
first byte with a slash for the filesystem check. For example, `dir//scan`
can select `more/dir//can` only if `more/dir/scan` also passes the directory
check. An earlier directory containing only `can` loses. A [repeated
separator farther up the path](../tests/cases/vpath-repeated-separator-middle/Makefile)
leaves the basename intact.

All policy and alias data are local to a Makefile read. Metadata observations
retain the existing effect timing and restart boundaries. This slice adds no
persistent cache and does not cache filesystem timestamps across invocations.

When an existing secondary is found through `GPATH` during an intermediate
inspection, its searched name and observed age carry into later consumers.
The permanent name is available to secondary expansion when the inspection
first finds the file. A later edge can compare the saved clock directly.
A dry run uses that physical timestamp until a simulated update supplies
its logical timestamp.
A query can report a stale consumer while the secondary itself stays
current. A local file created after the inspection leaves that permanent
name in place. The first nested freshness inspection of a tentative
`VPATH` secondary compares its searched timestamp and prerequisites
before an ordinary visit chooses the file's final name and timestamp.
Serial builds and queries use the same sequence of scope decisions.
Combining `-q` and `-n` keeps the query freshness check and exit status.
A serial dry run makes the same choice for automatic variables and later
consumers without changing the file on disk. Comparing the searched clock
can defer secondary expansion until a later edge requests the recipe. If an
earlier edge already expanded the prerequisites, the recipe inherits the
later edge's scope while the expanded prerequisites keep their first values.
Later consumers use that recorded timestamp for their own comparisons.
A serial touch applies the same search before choosing which targets to
touch. With `-n`, it prints those decisions and leaves their physical clocks
unchanged.
Parallel updates can observe searched clocks while the job queue and
suspended updates are idle. In an ordinary parallel build, a consumer
settles the clock of an intermediate secondary after its deferred
recipe completes. A secondary that remains absent makes no timestamp
change for that consumer's `$?` list.

## Original coverage

The slice adds 160 required cases under `resolution.vpath-records`. The preceding
`b6af192` release passes 23 and fails 137. Cases cover missing/physical/mentioned
and scope-only destinations, original-target eligibility, priority, lexical
spellings, local precedence, implicit chains, archives, static stems, groups,
double-colon merges, automatic variables, scopes, cycles, modes and diagnostics.
The four bounded overlap cases reuse the project's original barrier helpers;
no upstream implementation or tests were copied.

Those four cases join `make test-graph-progress`: 40 oracle self-comparisons and
40 candidate comparisons per case by default, including CI. The optimized
candidate check also runs the target with 12 repetitions. The stateful
`vpath-declared-record-transitions` scenario adds twelve invocations with
independently authored stream, byte-content and exact timestamp anchors. It
checks query/build/rebuild, removal, disabling/restoring the declared record,
local-file precedence and fresh-invocation behavior.

The full corpus now has 3,602 cases: 3,590 required matches and 12 existing pending
mismatches. Stateful coverage is 57 scenarios / 198 invocations. Internal gates
include 373 Rust tests and 261 tooling tests. Both GNU and rmake drive the
supported top-level flows; the new benchmark is exposed by
`make bench-compare BENCH_SUITE=vpath-records`.

This closes the declared-record search and ordinary VPATH merge gap. M4 remains
open for shared directory-cache membership, wider entered-file and timestamp
metadata interactions, descendant-scope audits after late merges, more
Makefile-remake/lifecycle combinations and the archive format/fault matrix.
Remaining runtime and CLI/profile surfaces also block full compatibility.
Persistent graph caching remains deferred until its validation design is proved.

## Measurements

Three original workloads prepare fixed-time physical inputs before timing and
launch no children. They measure 1,000 searched records, 1,000 original/searched
pairs, and 400 implicit rules over declared searched inputs. Their streams and
status also converge on the preceding build; that convergence does not mean it
implemented record merging. Each timed invocation checks streams and status.

A local 101-sample alternating paired comparison against `b6af192` measured:

| Workload | Current rmake (ms) | Previous rmake (ms) | GNU 4.4.1 (ms) |
| --- | ---: | ---: | ---: |
| 1,000 explicit searched records | 5.185 | 4.461 | 2.601 |
| 1,000 original/searched pairs | 6.105 | 6.356 | 2.819 |
| 400 implicit rules | 3.844 | 3.448 | 2.131 |
| Startup | 0.680 | 0.670 | 0.601 |
| 10,000 ordinary no-op targets | 29.365 | 29.580 | 11.618 |
| 5,000 expansion assignments | 4.650 | 4.541 | 2.835 |

The alias-pair median is about 4% lower. Explicit-record and implicit-rule medians
are about 16% and 12% higher. Record-aware identity preparation, alias merging and
traversal of the destination rule add work omitted by the old build. Removing an
unnecessary second filename copy keeps ordinary parser allocation unchanged for
unprefixed prerequisites. Core timings are close in this run. These observations
are a measured compatibility cost, not a general performance improvement; GNU
remains faster in all six workloads. Further profiling is still needed.

Reports retain all samples, source hashes and executable identities under ignored
`artifacts/bench/vpath-records-101.json` and `vpath-records-core-101.json`.
Runs include startup, two warmups per engine and warm OS caches, with alternating
engine order. There is no CPU isolation, confidence interval, CPU/RSS/I/O profile
or performance acceptance gate. Current release SHA256:
`eaeea3a97b6b19c8d21fe5b6cf12bb078b7413bd6ea0979e8c4cc433576eb77e`. Previous release SHA256:
`fb8de3ae655bf2250f031f66ffd9703a469d6dcd048bf4d814a0716c28e41b09`.

## Reference use

GNU Make 4.4.1 `src/vpath.c` (`selective_vpath_search`), `src/file.c`
(`lookup_file`, `rehash_file`, `rename_file`), `src/remake.c` (`f_mtime`,
`update_file`, `update_file_1`), `src/read.c` (`parse_file_seq`) and `src/dir.c`
(`file_exists_p`, `dir_contents_file_exists_p`) were consulted for eligibility,
lookup spelling, record merging and traversal phases. Directory-cache integration
remains an open follow-up. Rust changes and fixture inputs are original.

A subsequent [shared-directory slice](shared-directory-search.md) connects rule
search membership to wildcard observations and covers stream/error timing and
post-command GPATH discovery. The wider metadata/profile gates remain open.
