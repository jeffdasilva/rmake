# Dynamic makefiles

Required `include`, optional `-include` / `sinclude`, ordered nested reads,
expanded names, escaped spaces, and wildcard matches use an explicit runtime
reader. Core parsing still performs no operating system I/O. Included files
share the current database, but have independent conditional and recipe state.
`MAKEFILE_LIST` is updated immediately before each successful read.

After all files are read, the engine updates makefiles as build goals. Missing
required include diagnostics are deferred until a remake fails; successful
regeneration has no missing-file warning. A changed mtime causes a new database
to be read from the startup bindings, with `MAKE_RESTARTS` incremented. The
restart clears graph traversal and target context observations. Stdin is saved
for reuse rather than consumed twice. Phony makefiles are excluded from the
remake loop. Ordinary makefile remakes mask invocation dry-run, query, and
touch modes. An expansion during a remake can enable touch through
`MAKEFLAGS`. A physical touch restarts an ordinary update when the source
mtime changes. An up-to-date source or simulated touch leaves the mtime
unchanged.

In a serial build, an earlier include can run a [real prerequisite recipe](../tests/cases/named-touch-prerequisite/Makefile)
for a source also named as a `-t` goal. Its own visit compares the timestamp
at recipe completion with the timestamp at the original read. A later
[restoration of the old timestamp](../tests/cases/named-touch-restored/Makefile)
does not undo that change. A recipe that [preserves the timestamp](../tests/cases/named-touch-preserved/Makefile)
does not trigger a reread, even if another recipe then retimes the file.

When a stale include is also a `-q` goal, a later optional include can
visit it again as a prerequisite. A [required first visit](../tests/cases/named-cached-query-required/Makefile)
keeps the query silent on replay. An [optional first visit](../tests/cases/named-cached-query-optional/Makefile)
can defer a missing-rule diagnostic until a required visit. The message
names the [latest prerequisite edge](../tests/cases/named-cached-query-two-replays/Makefile)
even when a blocked parent replays it after the child’s own diagnostic.
The inherited variable scope still follows the original parent.
A [required duplicate](../tests/cases/named-query-revisit-required/Makefile)
can expose the deferred query before ordinary goals expand. For a missing
file, the [open error](../tests/cases/named-query-revisit-required-missing/Makefile)
still points to the first read. Verbose output distinguishes the first
cached query report from a [later prune](../tests/cases/named-query-revisit-goal/Makefile)
in the same pass.

A recipe can also enable dry-run mode while updating an include. When a
later read of the same file returns to ordinary mode, it can see the
simulated update and trigger a restart. This applies to a
[repeated include](../tests/cases/include-revisit-mode-duplicate/Makefile)
and to an include previously checked as a
[prerequisite](../tests/cases/include-revisit-mode-driver/Makefile).
An explicit grouped dry run checks the owner's physical timestamp again.
A [read peer](../tests/cases/include-revisit-mode-peer/Makefile) can still
trigger a restart. A query that stops before the group runs leaves the
peer free to run its recipe on its own visit. A successful peer update
replaces the earlier optional query verdict.

A forced or recursive command can still write a file under a live dry run
or query. If the command completes in that mode, a
[single visit](../tests/cases/include-live-write-dry/Makefile) keeps the
definitions from the original read. A [later visit](../tests/cases/include-live-write-restore/Makefile)
can instead trigger a restart based on the timestamp at completion, even
if another recipe restored the old timestamp in the meantime.

An earlier recipe may change a second include before its own recipe runs.
In a serial build, a [grouped owner](../tests/cases/include-serial-owner-clock-group/Makefile)
compares the final timestamp with the one observed before either recipe.
Restoring that timestamp keeps the original definitions. A separately
[read peer](../tests/cases/include-serial-owner-clock-peer/Makefile) can
still cause a restart. A declared source that inherits a pattern recipe
also keeps its original timestamp when the ordinary goals use dry-run,
query or touch mode.

In a parallel build, an early recipe expansion can write a later include
before its worker starts. With ordinary visits and a single declaration
per source, the timestamp from before the remake pass governs both
[prerequisite freshness](../tests/cases/include-parallel-owner-clock-freshness/Makefile)
and the [restart decision](../tests/cases/include-parallel-owner-clock-write/Makefile).
The new definitions reach recursive goals only after the parent reloads.

An include opened while preparing a remake command does not join the
current list of makefiles to update. Its first open can still affect a
later prerequisite. If an [optional read](../tests/cases/include-remake-open-recipe/Makefile)
finds no file, a write alone leaves the prerequisite due for an update.
A [successful reopen](../tests/cases/include-remake-open-reopen/Makefile)
clears that observation. The same rule applies when the read occurs while
selecting the shell or expanding a variable for the child environment.

An unvisited member of an explicit group also retains an earlier missing
read. A [different member](../tests/cases/include-group-open-peer/Makefile)
can then run the recipe because its peer was missing. This also applies
to a [single double-colon declaration](../tests/cases/include-group-open-double/Makefile)
and to late reads during ordinary goals.

For separate serial double-colon declarations, an unsuccessful include
read records a missing file on the first declaration. Later declarations
can see a file created since that read. This applies when a [named
configuration](../tests/cases/include-double-open-named/Makefile) consumes
the file as a prerequisite. If a later declaration discovers the file
without running a recipe, a [missing startup include](../tests/cases/include-double-open-passive/Makefile)
can still cause a restart. A successful reopen clears the missing observation.

For serial grouped double-colon rules, make counts each file's declarations
separately. The [first group for one file](../tests/cases/include-group-chain-later/Makefile)
can be a later declaration for an included peer. It then checks the peer's
physical timestamp. When the [group is also the peer's first declaration](../tests/cases/include-group-chain-peer/Makefile),
it retains the missing read. An [ordinary filesystem check](../tests/cases/include-group-chain-physical/Makefile)
supplies all declarations with the same initial timestamp. After the
head runs, later declarations keep that original time. If the head
remains current, a [later grouped recipe](../tests/cases/include-group-chain-middle/Makefile)
can supply the next declaration with the refreshed time.

A forced ordinary recipe can open an include during a serial dry run
or touch pass. A [forced grouped recipe](../tests/cases/include-group-mode-dry-forced/Makefile)
can then copy the new file even with `-n`. Under `-t`, a [second group](../tests/cases/include-group-mode-touch-peer/Makefile)
can observe a peer before its own visit and prevent an extra touch.
A [separate declaration](../tests/cases/include-group-mode-touch-mixed/Makefile)
leaves the missing peer observation in place.

A makefile named on a serial `-n` command line can have a prerequisite
that the reader missed. A [later current declaration](../tests/cases/include-dry-parent-head/Makefile)
can discover its real timestamp, and a [simulated group recipe](../tests/cases/include-dry-parent-group/Makefile)
also checks the files on disk. This can keep the named makefile current
and skip even a forced recipe. A [later ordinary recipe](../tests/cases/include-dry-parent-active/Makefile)
that would run can still make the prerequisite count as newer.

A source queued at startup can first run as a prerequisite of a named
makefile. On a later normal visit, a [simulated ordinary update](../tests/cases/include-queued-source-double/Makefile)
or a [completed group peer](../tests/cases/include-queued-source-group-peer/Makefile)
can trigger a restart. A simulated explicit group checks the owner's
physical time, so an [unchanged owner](../tests/cases/include-queued-source-unchanged/Makefile)
can stay loaded. A current group can also establish the initial time
for a [later real recipe](../tests/cases/include-queued-source-same/Makefile)
that preserves it.

Safety limits bound include nesting and restarts. There is no persistent cache.
Search directories (`-I`) are covered by the [include search slice](include-search.md).
Startup [MAKEFILES preloading](startup-makefiles.md) is also implemented.
Remaining double-colon remake exceptions and the
complete GNU error recovery rules remain follow-up compatibility work. These
limits and remaining features are not claims of complete include compatibility.

Validation adds 25 original differential fixtures and promotes seven existing
include/remake/error fixtures. Cases cover nested lists and conditionals,
optional parse errors, duplicate reads, escaped names, sorted glob matches,
missing files with empty rules, multi-pass generation, command-line binding
preservation, mode flags, default goals, and phony restart avoidance.
GNU Make 4.4.1 `main.c` and `remake.c` were consulted for remake staging and
deferred errors; no upstream implementation or test text was incorporated.

Include glob expansion keeps each matched pathname intact, including spaces
and tabs, in glob order. Include operands use literal filename rules for
parentheses instead of grouping archive members. Ten original required
cases cover multiple matches, nested `eval`, and a matched include enabling
secondary expansion. Archive-looking names during makefile remake have a
separate acceptance boundary after the reader has opened the literal path.

A literal archive-shaped Makefile name can be read successfully, then be
missing as an archive member during remake. Required files take the normal
remake failure path; optional files and existing members retain their usual
behavior. Seven original required cases preserve the earlier read effects
and distinguish required, optional, repeated, and explicit `-f` paths.
