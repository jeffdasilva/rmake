# Parallel makefile remakes

These original profiles hold real recipe children until the harness observes
the make process waiting. Each release records the live children, their parent
PID and start times, and the file effects already visible. Both named workers
must be held at the first release in a parallel profile. The second release
must observe the same right worker. The serial controls require one live
worker at each release. On Linux x86-64, the observer also recognizes a
blocking poll syscall when a kernel exposes a different wait-channel symbol.
The immediate launch profiles hold one worker while
another recipe fails to start.

The success profiles compare independent required and optional include
remakes, serial `-j1`, and global `.NOTPARALLEL`. Both generated makefiles must
be loaded after one restart. The failure profiles hold two prerequisites of one
included makefile and compare the exact diagnostics, output, and order of
ordinary goal effects. Separate mixed-root profiles distinguish the child’s
error policy from the traversal’s current source-open diagnostic and cover
declaration order and a successful restart after an optional failure. The
immediate launch profiles cover ignored errors, optional prerequisite ordering,
an explicit wait barrier, and required failure draining. Shared failure profiles
hold the prerequisite first launched by an optional remake and check the
required frame's diagnostic after its completion. Separate, implicit grouped,
explicit grouped, and grouped double-colon targets all exercise this path.
Each parallel profile runs with the pipe and FIFO jobserver.

The eight late include profiles use a pipe jobserver and two real workers.
The right worker gates a prerequisite behind `.WAIT`. Releasing it first
checks the declaration and configuration writes while the left worker is
still held. Releasing it last also covers a real copy command. The cases
distinguish a missed include, a successful reopen and a physical file
lookup across ordinary and grouped double-colon declarations.

Sixteen unchanged grouped-source profiles authenticate two overlapping remake
children with two or three job slots. Both recipes succeed without changing
their source files. A read grouped peer causes one restart; a group with only
its recipe owner read does not. Required and optional reads run under both
jobserver transports, and the final recipe independently checks that all three
source timestamps retain their exact initial nanoseconds.

Sixteen separate implicit grouped profiles use a shared nonempty stem for the
read owner and peer. They require the same authenticated overlap, one restart
for a later read peer, and unchanged timestamp checks. Their identifiers begin
with `implicit-grouped-unchanged`; explicit and implicit coverage stay separate.

Thirty-two grouped double-colon profiles exercise independent branch completion.
Half hold the grouped recipe itself; half hold a shared prerequisite before
both peers select a recipe. Each checks the same read-peer restart versus
owner-only control, exact unchanged source timestamps, and authenticated
two-worker overlap. These separate identifiers begin with
`double-grouped-unchanged`.

Run the standalone gate after bootstrapping the pinned GNU Make oracle.

```sh
python3 tools/remake_parallel.py --self-test
python3 tools/remake_parallel.py --candidate target/debug/rmake --report /tmp/remake-parallel.json
```

The self-test requires two exact GNU observations and independent models for
the exit status, streams, filesystem, and release witnesses. The candidate
must match those requirements as well. To share the pinned oracle with a
sparse source checkout, pass its executable with `--oracle` and its profile
with `--oracle-profile`.

Run `make test-remake-parallel` or `make test-remake-parallel-release`
to use the developer gates. Set `REMAKE_PARALLEL_CASE` to select one profile.
The merged debug baseline `d1171e8f1` passes the four serial controls and
fails all twenty-six parallel profiles. The observer releases a single held
child when the engine waits serially so those mismatches can be diagnosed
without timing out.

The serial remake path remains for broader debug combinations and makefile
debug with load limits. With `-n`, `-q`, or `-t`, grouped optional
sources use the serial path with a load limit. Double-colon optional
sources also use the serial path. A load-limited optional source with
prerequisites uses that path when another read source has a rule. A makefile named as a goal uses the
requested mode for its visit.

## Duplicate reads

The standalone duplicate-read suite requires independent recipe overlap even
when two include directives name the same file. It tests which read occurrence
selects the source error, whether an optional failure becomes visible at a
later required visit, and whether a successful remake leaves both read
occurrences visible after restart. Both jobserver transports are covered.

~~~sh
python3 tools/remake_parallel.py --duplicate-reads --self-test
python3 tools/remake_parallel.py --duplicate-reads --candidate target/debug/rmake
~~~

Twenty-six verbose profiles check the repeated read's cached visits, including
required failure replay and the considered state after an early optional pass.
Both jobserver transports are covered.

The selector runs 26 duplicate-read profiles separately. The developer gates
run all 4,386 profiles. Leading `./` spellings share one target record and
still appear twice in `MAKEFILE_LIST`. A spelling with an internal `../`
retains a separate target record even when it refers to the same physical file.

The prototype at `0dc03fcaf` serialized the workers in all 20 initial
duplicate-read cases and matched the final ordinary observations in ten.
The overlap checks detected all twenty.

## Load limits

The development and release gates include 146 held load profiles in addition
to the debug variants.
For a standalone run, add `--include-load` to compile the tracked shim
with `cc` in the harness temporary directory. Use `--load-shim PATH` to
reuse a compatible shim, such as the one built by `make test-load`.

The load cases distinguish a recipe that has already reserved a job slot
from one still unvisited in a stopped graph. They observe high-load
deferral, a low-load overlap control, and a controlled load drop during
token wait. A stopped optional remake retains its queued sibling while
a required failure cancels the queue. The optional-stop ordinary goal
records its secondary expansion before the queued sibling releases.
Named include goals use both high and low load in dry-run, question, and
touch modes. The held workers distinguish deferred dispatch, the named
recipe's carried mode, and restarts before the second include starts.
The 64 cases cover both pipe and FIFO transports.

The high-load stock-primary dry runs hold a second worker when the queue
depends on an immediate child exit. The optional named midpoint is held in
the first make process image, and the unnamed predecessor of two trailing
named goals is held after restart. Both jobserver transports compare the
live worker identity, stdout and load trace at release, and final file state.
Without a load option, trailing named dry runs hold both the stock primary
and its earlier unnamed include, then release one while the parent waits.
Both completion orders check the two exact release prefixes and the primary
file mode with two, three, and four job slots.

Ordinary goal profiles check file effects, successful and failed exits,
ignored failures, and the summary for work dispatched outside a goal
visit. A low-load control starts both children during their visits.

## Remake debug traces

The 1,016 debug profiles check the entire debug trace and the exact trace prefix
visible at each worker release. They cover basic remake debugging with both
jobserver transports and combined remake and verbose debugging.
The 303 authenticated FIFO traces check the controller path against the
observed make PID and retain the raw trace before comparing the remaining
bytes. The FIFO coverage includes named primary, direct, normal remake and
duplicate-read profiles.

~~~sh
python3 tools/remake_parallel.py --remake-debug --self-test
python3 tools/remake_parallel.py --remake-debug --candidate target/debug/rmake
~~~

The forced stale primary profiles hold a third worker under `-n`, `-q`, and
`-t`. The observer releases the primary after its pending trace, then releases
the earlier includes after the trace records primary and left completion.
Each release checks that the other workers are still held.

Sixty further verbose profiles cover dry-run, question and touch with no
makefile named as a goal and no multi-line remake recipe. Twenty-four
underlying cases compare the file effects of a single-line recipe that
writes a file or completes a shell command before the first child wait.

Eighteen verbose profiles cover required include files also named as goals,
with a local prerequisite and a single ordinary recipe. Each read position
is checked under dry-run, question and touch with both transports.

The standard developer gates include these profiles. The selector runs
the debug profiles that do not require the load shim. Add `--include-load`
to include 314 basic and 426 verbose makefile traces with controlled load
and held workers. Thirty-six basic and thirty-six verbose traces cover named
includes under load. Four verbose profiles hold the named recipe until both
active roots emit their pending traces.
Thirty-six more verbose traces cover optional named includes at high, low
and falling load under dry-run, question and touch on both transports.
Directory-qualified named reads exercise the same traces with both required
and optional includes.
Explicit named reads exercise the same load and build modes with GNU Make's
built-in rules enabled.
The expected executable path comes from the test workspace when a restart
precedes a worker release. Eighteen of the verbose traces cover dry-run, question,
and touch for direct includes under high, low, and falling load on both
transports. These cases use unique read sources and explicit leaf
recipes. Another 36 traces check stopped and keep-going optional include
remakes with a carried recipe or a later command under controlled load.
FIFO cases verify the live controller path.
The required keep-going traces and selected named dry-run traces wait for
the authored reconsideration trace before releasing the right worker.
The dynamic-load verbose cases release the tail after its pending trace and
the right worker after the tail's cached visit on both transports.
The named primary traces cover existing prerequisites, built-in prerequisite
recipes, and a forced primary recipe while an earlier include is running.
Pipe profiles also check verbose reconsideration after a recipe with several
commands, the cached ordinary goal trace, and cache invalidation during a
post-remake implicit search with built-in rules enabled.

## Dry-run, question, and touch

Forty-eight grouped primary profiles cover dry-run and question with a
current, stale, or missing peer in both declaration orders and both jobserver
transports. They compare the second dry-run recipe emission after restart and
the early question outcome, including a peer also named as an ordinary goal.
A further forty-eight profiles verify the secondary expansion of both group
members, with target and restart identities visible to each expansion.
Twenty-four question-mode profiles cover a grouped peer read as an optional
or required include. A stale or missing peer still executes its own recipe
under normal remake rules, and the earlier query verdict prevents restart.

Ninety-six grouped optional profiles add an existing normal or order-only
prerequisite to success and failure cases under dry-run, question and touch.
They cover optional and required peer reads, two visitation orders, both
jobserver transports, and a restart after an optional group fails.

Sixty grouped prerequisite profiles hold two recipe children during
an optional include remake. The workers can run together, including through
a shared prerequisite. An explicit `.WAIT` separates them. The checks cover
a required read peer, reversed read order, unchanged files and a requested
peer that was never read. They verify the normal and order-only prerequisite
lists, the restart decision and the mode applied to the ordinary goal.
Twelve cases repeat an owner or peer with a leading `./`. The two reads
share the prerequisite work and one grouped recipe.

Sixty named primary profiles check explicit `.WAIT` barriers with local
files and with earlier required includes. Both jobserver transports cover
dry-run, question and touch, including the order of effects and the contents
of automatic prerequisite variables around the barrier. Another sixty profiles
add a separate deferred clause and compare its effect before the barrier and
after a restart.

Sixty-six required named include profiles record secondary expansion before
and after a restart. They cover first, middle and final include visits,
ordinary and forced recipes, repeated reads, and both jobserver transports.

One hundred and two optional named include profiles record deferred prerequisite
effects and restart order, including repeated reads and the mode of a child
reaped after a duplicate touch. Six more write a file during an earlier
include's recipe expansion and check that this progress keeps the next pass
from blocking before starting another worker. Twenty-four further profiles
distinguish successful and nonzero shell completions from empty shell and
eval-only expansions under the same optional remake conditions. Saturated
forced optional question and touch profiles control the named child's reap
before the right worker can finish.

Thirty-two comparisons combine question and touch in both option orders.
A named optional touch can end its remake pass while question mode still
controls the restart verdict and suppresses the ordinary up-to-date summary.
Earlier optional and required failures exercise the aggregate status boundary.

Sixteen shuffle controls verify that reverse order and seed 1 reorder the
ordinary goal reports while preserving the held remake order. They cover
named includes, grouped primary makefiles and explicit wait barriers.

The named primary makefile profiles hold both include workers under `-n`,
`-q`, and `-t`. They cover default discovery and `-f ./Makefile`, two or
three job slots, and both jobserver transports. A current source, a source
made stale by an existing prerequisite, and an unruled source exercise the
summary, restart, and ordinary-goal effects independently.
The explicit source cases also cover existing order-only prerequisites,
forced shell recipes, and recursive Make recipes on the first source.
Later named primary sources contend with two earlier include workers. The
two- and three-slot cases distinguish the mode active during their reaps,
including simulated continuations, question results, touch output, physical
writes and restarts. A line-synchronized control checks the held stdout bytes.
Forced named include profiles cover three read positions for required and
optional sources. A forced command exiting one under `-q` drains the earlier
workers and ends the remake pass without expanding the ordinary goal.
Primary makefile cases with built-ins enabled hold both workers while a C
prerequisite or user pattern rule is simulated or touched. They also cover
an existing primary with no applicable rule and one found by implicit search.
Named includes with an existing file prerequisite cover forced and simulated
recipes. An optional named include between two workers can finish a dry-run
or touch pass before the second worker starts. The held cases verify both
the completed worker's mode and the subsequent restart.
For the high-load directory dry-run cases, the optional writer starts after
the left worker finishes. The harness checks the writer's process identity and
waits for the parent to block with that writer as its sole child before
releasing it. At the second release, the right worker must have started after
the first restart, with exact stdout and file effects at both releases.
The named primary can also depend on an earlier direct include already
being remade. The held profiles check both prerequisite choices, source
spellings with and without `./`, and the modes applied to each completion.
Required named include duplicates share the same remake record under all
three modes, including a forced recipe after two earlier workers start.
Optional named duplicates preserve that shared record and the mode used by
earlier workers after the optional source settles. The two-slot forced
question profiles check both child completion orders. A right-first completion
runs the remaining right recipe and loads both includes after restart.
A named-first completion skips that remaining recipe and deletes the
incomplete right include. Earlier question results suppress the pass
transition in both ordinary and keep-going controls. Saturated dry-run
profiles also check both orders, with and without secondary expansion
and repeated reads. A right-first completion runs the right recipe tail
and a named-first completion prints it. Eight touch profiles hold the forced
named recipe until the final right recipe process is reaped. They check that
the right tail runs without an additional touch, including repeated reads
and secondary expansion on both jobserver transports.
Named primary secondary expansion records the automatic target and restart
counter exactly once per visit, including while earlier workers are held.

Default goals and simple explicit goals can run required makefile remakes
in parallel under `-n`, `-q`, and `-t`. The explicit controls cover leading
`./` in goal spelling and a named prerequisite of a required makefile.
Thirty-six subdirectory-goal profiles check that both include workers
overlap under dry-run, question, and touch. They cover required and optional
sources, both jobserver transports, and leading `./` normalization on the
goal and read makefiles. Twelve profiles put both generated sources beside
the ordinary goal in `cfg/`. Each source must be loaded after one restart.
Directory search and relative aliases such as `../` still restrict parallel
remakes with subdirectory goals.
The held profiles require both children to overlap and the ordinary mode
to take effect after a successful restart. The
required-failure profiles check that the sibling finishes its second command
in normal execution mode for both stopping and keep-going failures.

The optional-source controls cover rule-free present and missing includes,
reader-time and worker writes, and an absent default source created before
a required remake triggers a restart. Admission requires disabled built-ins,
an empty implicit rule inventory, and unique simple read identities without
search or assumed ages. Only a real remake triggers a new reader pass for
these controls.

The direct optional-source cases cover independent explicit recipes with no
prerequisites. They compare successful restarts with two optional sources or a
mixed required and optional pair. They also verify that a failed optional
recipe leaves the other root's running recipe and its remaining command in
the remake phase, with and without `-k`. The 48 profiles run with and without built-in rules. Each checks both
worker releases, the exact output and status, and the resulting files.

The named-source profiles compare `-n`, `-q`, and `-t` when an included
makefile is also a command-line goal. Only the unnamed worker runs. The
cases check the second dry-run print after a restart, the retained query
result that prevents a restart, optional query diagnostics with and without
keep-going, and the new input created by touch mode.

The optional prerequisite cases hold a sibling worker across a stopping
failure. Under ordinary dry-run, question, or touch mode, they compare
the point where the first goal resumes, the diagnostic while draining,
and how the remaining command is handled. The keep-going controls finish
the sibling in the remake phase. The 48 profiles cover both transports and
include line, target, and recursive output synchronization.

The 42 parallel named-source profiles place the named include before,
between, and after two held workers. Both two-slot and three-slot runs
check the named source mode, worker releases, recipe tail, and restart.
The keep-going cases preserve the earlier query verdict while reporting
a later worker failure.

Two additional query cases use an ordinary recipe expansion without a file
write. They require the unfinished-jobs diagnostic while the last optional
remake worker is still held.

Basic remake debugging also covers direct named and unnamed sources under
dry-run, question, and touch. The 26 profiles check both release prefixes
and the complete trace, including optional failures with built-ins and a
named query followed by a keep-going failure.

The 36 build-mode load cases hold workers under both jobserver transports.
At high load, a stopped optional remake leaves its prepared sibling queued
until dry-run, question, or touch takes effect. Keep-going launches that
worker during the remake. Low-load controls compare an already running
sibling. A goal with only secondary-expansion effects checks its own
question result after the queued optional worker is considered. The same 36
cases compare basic remake traces, including a blocking reap that follows
the remaining commands of a load-delayed sibling recipe.

Eighteen direct-include profiles also check each build mode at high and low
load and through a controlled load drop while waiting for a job token. The
same eighteen makefiles run with basic remake debugging to compare the
complete trace and its worker release prefixes.

The 48 grouped optional profiles verify direct grouped recipes with
dry-run, question, and touch. They cover missing and present peers,
required peers, both read orders, and optional failures followed by a
restart from the independent required include.
