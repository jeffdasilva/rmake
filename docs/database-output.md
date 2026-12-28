# Database output and logical execution history

Use `-p` to print the rules, variables, and file records known to the build.
Add `-q` to ask whether a goal is current while printing the database.

```sh
rmake -pq target
```

The dump can include timestamps, cached decisions, and counts of operations
during the build. See the
[GNU Make option summary](https://www.gnu.org/software/make/manual/html_node/Options-Summary.html)
for the behavior of printing and question mode.

## Check a database result

From the repository root, run the full database comparison or replay a
specific record-role case.

```sh
make test-database-output
make test-database-order-roles DATABASE_ORDER_ROLE_CASE=question-prerequisite-stops-parent
```

The case checks that a prerequisite's question result stops the parent without
giving the parent an incidental secondary marker. Other cases compare
explicitly named `.SECONDARY` records with missing or unchecked timestamps and
records with known files. An empty `.SECONDARY:` has its own cases for read-time
file heads and `.NOTINTERMEDIATE` precedence. The gate also checks prerequisite
roles, order, streams, and file effects. The development reports are under
`artifacts/database-output` and `artifacts/database-order-roles`.

## What the dump contains

When `-t` touches an explicitly named included makefile in a grouped
rule, the dump before restart shows its logical newest timestamp. The
restarted reader reports the physical timestamp. GNU Make 4.4.1 uses
`src/remake.c` functions `update_goal_chain` and `notice_finished_file` to
distinguish a named touch from automatically remade includes and preserve
the selected file's logical time until the reader restarts.
When every loaded member of a group is named, each file touched in the
remake pass publishes its own logical clock in the first dump.

When the post-read flag decoder applies assignments from `GNUMAKEFLAGS` or
`MAKEFLAGS`, each assignment records its normal variable-table operations.
Tracking the resulting environment exports adds no extra lookup. The same
rule applies when an include option requires incremental decoding.

The database starts explicit file printing with the recipe prefix active when
the database is emitted. Each file can then publish a transition to its own
stored prefix. Implicit rule commands use the active prefix throughout their
section. Fifteen original cases cover assignments, includes, eval, empty
recipes, and grouped and terminal implicit rules.

The implicit-rule section prints only the rules that survive replacement,
in their resulting order. Rules compare the unquoted target spelling and
ordered prerequisite names. A wait marker, an order-only separator or a
different recipe does not distinguish two otherwise identical rules.
A multi-output declaration replaces only the earliest matching single-output
rule. Distinct-output groups keep their original priority. The printed
total and terminal count use the same surviving rules as implicit search.
When adding a built-in or converting a suffix recipe, a surviving single
output with the same target and prerequisite names blocks insertion. A group
can coexist with that conversion. A wait marker separates inputs without
adding filename or file-table lookups during implicit search.

A suffix recipe declared with `&:` keeps its peer list on the explicit
declaration. The converted pattern has one output. Using that pattern
leaves the original suffix target available for an explicit build.

When the first archive-member visit enters its container in the file table,
the string cache records the container spelling. Later visits reuse that record.

After a successful archive-member recipe, the database leaves the member's
timestamp unchecked if the archive still does not exist. A question verdict
that skips the recipe keeps the unchecked timestamp. If the archive exists
and has no matching member, the database reports the member missing.

GNU Make 4.4.1's `-p` output exposes execution history as well as final values.
Recording starts during invocation. The renderer uses retained variables,
rules, file records, directory observations, scope identity, update outcomes,
timestamps and cache statistics. Late `MAKEFLAGS` selection can use events
captured before the request.

For a required makefile with no remake rule, GNU Make 4.4.1's `complain`
path in `src/remake.c` can stop before recording the update. The dump retains
the unsuccessful implicit search and says the file has not been updated.
Keep-going and actual recipe failures have separate controls that record the
failed update.

The first combined database/locale checkpoint passed 640 Rust and 727 tooling
checks with strict Clippy. Frozen development and optimized builds both pass
41 complete database profiles, six native rounding/registration profiles,
18 floating-environment controls, 74 collation profiles and 183 startup-locale
profiles. These are finite functional results. Full selected-head local/CI
acceptance and final total-cost measurements remain merge requirements; they do
not establish complete M3/M6 or general performance parity.

## Replay a database comparison

Run the commands from the repository root. The comparison uses the pinned GNU
Make 4.4.1 build. Use `make bootstrap-oracle` if the oracle is missing, then
verify it before reproducing a case.

```sh
make oracle-verify
make test-database-output DATABASE_CASE=database-pattern-used
```

Choose the gate that covers the difference you observed.

| Difference | Target and case selector |
| --- | --- |
| Complete dump, including startup and builtin records | `test-database-output` with `DATABASE_CASE` |
| Normal and order-only prerequisites, implicit stems, and late print selection | `test-database-order-roles` with `DATABASE_ORDER_ROLE_CASE` |
| Names and metadata after VPATH or GPATH search | `test-database-search` with `DATABASE_SEARCH_CASE` |
| Per-branch metadata for declared double-colon rules | `test-database-branch-metadata` with `DATABASE_BRANCH_CASE` |
| Explicit grouped double-colon successes and failures | `test-database-grouped-double` runs both suites |

Replay the same case against both build profiles. The order-role target writes
the same report path on each run, so copy the first report before selecting the
release candidate.

```sh
case_id=implicit-substituted-prerequisite-lookup
make test-database-order-roles DATABASE_ORDER_ROLE_CASE="$case_id"
cp artifacts/database-order-roles/development.json artifacts/database-order-roles/debug.json

make release
make test-database-order-roles DATABASE_ORDER_ROLE_CASE="$case_id" \
  CANDIDATE="$PWD/target/release/rmake"
cp artifacts/database-order-roles/development.json artifacts/database-order-roles/release.json
```

If you use a custom Cargo target directory, pass the actual release binary
path as `CANDIDATE`. The report keeps the two GNU observations before the
candidate observation. For an order-role failure, the following command
extracts their original stdout streams for inspection.

```sh
python3 - <<'PY'
import json
from pathlib import Path

reports = Path("artifacts/database-order-roles")
case = json.loads((reports / "debug.json").read_text())["results"][0]
for name, observation in zip(("gnu-first", "gnu-second", "rmake"), case["observations"], strict=True):
    (reports / f"{name}.stdout").write_bytes(bytes.fromhex(observation["stdout_hex"]))
PY
```

Check both reference observations before investigating the candidate. A raw
diff can include the actual opening and closing times and directory identity.
Use the driver's positioned checks to distinguish those fields from literal
output differences. Compare the observed status, stderr, and filesystem before
tracing the first differing deterministic line. For a lookup-counter difference,
trace the operation that should enter or look up the record. For late `-p`,
record whether the request happened during parsing, prerequisite expansion, or
recipe expansion.

A two-input implicit rule can infer its stem-derived prerequisite before
checking an existing literal prerequisite. The accepted child's preparation
and later attachment both contribute to the database. The order-role tests
check the complete dump with `-p` at startup and from a recipe, plus a
control where the first prerequisite already has a declared rule. GNU Make
4.4.1 `src/implicit.c` (`pattern_search`) was consulted for the distinct
child search and attachment operations.

Order-only inputs retain the same lookup history when an implicit rule
attaches an inferred child. The comparisons cover rules with two inputs,
single-input chains, and both absent and materialized intermediates found
through ordinary VPATH. The database preserves the prerequisite roles,
lookup totals, and the physical clock of the materialized intermediate.

An existing ungrouped target without a recipe can stay current when a normal
prerequisite is newer and keeps the same timestamp throughout its visit. The
serial database records that target as secondary, including with `-n` or `-t`.
A prerequisite recipe that rewrites the file and restores its timestamp has
the same result in an ordinary run. A changed prerequisite timestamp or
`.NOTINTERMEDIATE` can suppress the marker.
With `-B`, the database records an existing recipe-less target as secondary
when its normal prerequisites do not require an update to that target.
With `-L`, the current-target decision uses the effective timestamp of each
prerequisite after considering both the link chain and the referent. A referent
can change while a newer link keeps the effective timestamp unchanged.
Inputs from `.EXTRA_PREREQS` participate according to their normal or order-only
role. Automatic variables omit them.
An empty `.NOTINTERMEDIATE:` records the global policy on the file heads known
at read time and on intermediate files attached by implicit search. Named
`.INTERMEDIATE` and `.SECONDARY` declarations take precedence at read time.
An implicit chain can attach a named intermediate. Its database entry carries
both policy markers and the timestamp observed by the parent after the build.

The ordinary VPATH models also exercise symlink-clock selection and assumed
times on unrelated command-line names. The retained database keeps the
expected lookup totals and materialized intermediate timestamps.

Identity shuffle preserves prerequisite order while retaining the selected
shuffle mode in the database. The comparisons cover startup and late
database selection for local and VPATH implicit inputs.

## Recording and rendering

`crates/rmake-core/src/database.rs` contains the pure borrowed renderer and
independent logical table histories. GNU-observable slot order, counted probes,
collisions, tombstones, rehashing and string storage remain separate from Rust's
physical collections. Target-local and automatic layers share the actual GNU
scope-table identity; pattern scopes and double-colon branches retain their own
values and outcomes. The printer reads an already observed `.VARIABLES` cache
without initializing or refreshing it.

If a named `?=` in a recipe selects a global command-line value, the
destination lookup and the caller's origin check both count, even when
they reach the same binding. A lexical name in the caller can stop the
second lookup. No new target value is needed when both scopes already
see the command value.

The engine supplies retained file aliases, selected rules, automatic bindings,
update state and timestamps. Directory views borrow existing stat/open/stream,
physical identity, cached generation and entry-count state. A diagnostic cannot
reopen a directory, rerun an implicit search or reconstruct a finished target
scope. Opening and closing clocks are sampled at the actual emission points.
Early/fatal, successful, native-finalizer and restart ownership remains explicit.
Cached physical file times keep leading fractional zeros and omit trailing
zeros. The fixed-mtime database case checks that `123450000` nanoseconds
prints as `.12345` while the actual input timestamps remain unchanged.
When a native module changes `TZ`, the database clocks and cached file times
use the process's current timezone. A timestamp-range warning emitted before
the database opens also formats its replacement time in that timezone.
The AArch64 glibc and x86-64 dynamic musl jobs also run this case with their
authenticated reference profiles and independent clock and filesystem checks.

The [search follow-up](database-search.md) adds eight VPATH/GPATH profiles to the
original 33. It records argv preparation once, actual file removal/entry,
selected filename caching and supplied string-buffer extents. A borrowed name
resolver prints retained aliases without mutating declarations. The first
integrated renderer had target-name shadowing; existing unit expectations caught
it and remain unchanged. Earlier failures and corrected source are separate
immutable evidence.

Linux percentage formatting uses public libc on the current OS thread, retaining
locale decimal formatting and floating-point rounding. Native function
registration records accepted names at the actual publication boundary, after
validation. Six independently modeled profiles caught the earlier missing
registration-cache bytes and nondefault-rounding differences.

## Default-path cost

Early recording is required even when `-p` is selected late. Accepted pure plans
therefore accumulate logical read deltas against immutable scope-layout
snapshots; rejected plans publish nothing. Completed prefixes publish before an
effect or diagnostic. Restored fast paths preserve multiplicity and avoid
replaying effects.

Logical tables use compact slot offsets and a key arena with bounded dead-key
reclamation. Scope lookup locates the physical binding and records its logical
read in one pass. Retained file timestamps update in place. Physical variable
bindings use standard randomized `HashMap`, while names, exports and database
output retain their separate GNU traversals. The storage experiment reduced
expansion/large-argv time but increased requested allocation bytes. Inline-only
and combined alternatives were rejected. All slower samples and allocation
traces remain in the
[storage screen](../tests/database-output/performance-storage-collation-screen.json).
The [selected total-cost measurements](benchmarks/database-history.md) retain
the default-path regressions, the owned key move, and the two rejected sharing
experiments. They provide a baseline for reducing the large no-op cost.

## Evidence boundaries

Every selected database transcript compares all literal sections, values,
origins, declaration order, recipes, filenames and logical statistics. Each
[portable expectation](database-portability.md) uses verified build configuration
and independently observed raw directory entry order to compute exact cache
fields. Anchored libc `time(NULL)` and independently statted directory device/
inode slots retain their positioned checks. Clock bounds use the same libc domain,
without widening tolerance. Each observation retains exact streams, status,
full work/home/tmp state, ordered effects and process bounds against two GNU
runs. The independent eight search plans predate observation; full literal
transcripts were transparently derived and GNU2-qualified afterward.

The [original inventory](../tests/database-output/README.md),
[phase inventory](../tests/database-output/PHASES.md), and
[search inventory](../tests/database-output/SEARCH.md) index immutable predictions,
observer/model errors, preceding mismatches, instrumentation trust checks and
source/binary/helper identities. GNU implementation/header/test source remains
external. Earlier counts and measurements describe their archived checkpoints.
The HashMap-only ordinary screen passed 27,766/27,766 before later search changes;
the final combined runtime still requires its own full acceptance.

Broader database/native/Guile interactions, asynchronous lifecycle, non-C numeric
locales, descriptor/resource faults, help/version database boundaries and wider
real projects remain open. No new safety exception is introduced.

The generic lifecycle gate adds a fixed whole-second timestamp, four live
restart environment witnesses, and one failed-exec lifecycle. It checks that
regular stderr, exit 127 and finalizer absence agree with the reference. Owned
stdin and the advertised private descriptor observer have separate profiles
when the stdin runtime is enabled.

[Prerequisite role observations](../tests/database-order-roles/README.md)
require the active recipe to record GNU’s ordered duplicate-role promotion
after `$<` and `$+` are prepared. Untouched rules keep their original roles.

`make test-database-dry-run-time` checks the synthetic GNU timestamp for a
successful direct, nonphony recipe simulated by pure `-n`, including an explicit
empty recipe and flags enabled at two later phases. The renderer uses this
logical timestamp without changing dependency freshness or physical file times.
The ten cases also check physical timestamps, outputs, and preserved controls.
Grouped, double-colon and mixed execution-mode timestamps remain separate.

Double-colon records retain their own update-time flags and target-variable
views. The first branch owns command-line target identity and explicit
assignments; a later recipe can inherit values through a separate local table
while the first recipe remains inactive. Nine original full-transcript cases
cover attribution, inactive branches, and original physical file effects.

Pure dry-run simulation also retains branch-local synthetic times, while
mixed forced and simulated executions can publish their observed physical
time. Six further original GNU2 comparisons cover this distinction. Explicit
and implicit grouped rule records have separate remaining requirements.

Grouped database cases separate the owner, peer records and the one logical
rule declaration. Explicit groups retain each peer's observed filesystem
mtime and GNU's reported peer order. Implicit multi-output rules also retain
owner simulation timestamps and the peer's independently observed directory
identity. The fixtures compare full output and separately check physical
filesystem times and effects. Explicit grouped double-colon is tracked
separately.

Explicit grouped double-colon records also track peer completion independently
of the rule owner. The selected failure and cancellation models cover recipe
exit, actual signal, `.DELETE_ON_ERROR`, and aliases. The database keeps the
declared peer spelling and reports its observed physical timestamp after
cleanup; an interrupted ordinary run does not publish a misleading dump.

The local archive timestamp models count the lookup of the container before
entering a new file record, followed by the lookup made when reading each
member date. An implicit rule's archive viability check also looks up the
container before entering a newly found archive. A missing container leaves
its member timestamp unchecked.
The prerequisite models also check the lookup after a question verdict and
the final prerequisite age read after an ordinary recipe leaves the archive
absent.

When the wildcard function finds archive members, the scan interns each
complete member name, including any leading dot-directory spelling. The
function then returns the archive spelling for each match. Unmatched member
patterns add no names to this cache.

An explicit default-goal value that resolves to one name enters the file
table when its original spelling has no record. The database then shows
an implicit rule's selected goal as well as its prerequisites.
