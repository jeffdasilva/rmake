# Prerequisite roles in the database

GNU Make can change duplicate prerequisite roles when it prepares an active
recipe. The position of the first normal occurrence matters. The database
must show the actual branch's retained roles. An unprepared rule keeps its
original declarations. Automatic-variable effects still use their proper
values at the time they were prepared.

`make test-database-order-roles` runs nine original cases against GNU Make
4.4.1 twice and the selected rmake binary. It checks the entire database
transcript with two independently bounded clock fields, literal prerequisite
lines, status, stderr, automatic-variable witnesses, and the full filesystem.
Both build modes pass all nine cases; the preceding build passed three. The
cases include inactive targets, reverse occurrence order, late eval,
double-colon branch scope, question, dry-run, and touch modes.

Sixteen additional cases compare secondary prerequisite expansion in the
database. The active rule prints the realized names and its retained
`.WAIT` and order-only partitions. An unvisited target or double-colon
branch still prints its deferred text. Controls cover multiple deferred
clauses, late `-p`, reverse shuffle, question, dry-run and touch.

Eight further cases keep a `.WAIT` attached to the following prerequisite
when duplicate-role preparation moves that occurrence into the normal
partition. A bare marker in a simple immediate prerequisite list adds no
filename string-cache entry. The cases compare the complete database,
automatic-variable bytes, and filesystem for active and up-to-date rules,
double-colon branches, secondary expansion, reverse shuffle, late `-p`,
and question mode with hidden extra prerequisites.

Nine static-pattern cases record the declaration pattern and per-target
stems when the rule is read. A prepared static stem, including an empty
stem, bypasses the recipe's suffix fallback. The cases cover unvisited
targets, shared and substituted prerequisites, secondary file effects,
question mode with hidden prerequisites, and a late request for the full
database.

Eight implicit secondary expansion cases check target-local `MAKEFLAGS` and
`MFLAGS` after a deferred prerequisite requests `-p`. They cover accepted
candidates and rejected candidates followed by a usable rule, with startup
printing, late printing, question mode and dry-run controls. Each compares the
complete database and checks that the parent target's local table is unchanged.

Two serial cases check an absolute prerequisite after a reader creates a file.
They verify both directory identities from independent stat results and
distinguish an unopened directory from one scanned by `wildcard`. Every
engine uses the same reset private path, so comparison retains absolute
spellings, row order, and cache counters.

Two serial cases select the database after a recipe uses a deferred implicit
child with a VPATH prerequisite. They check the searched directory and file
clocks, the logical prerequisite spelling passed to the parent recipe, and
the complete database both when the intermediate is absent and when its
recipe creates it under VPATH.
An interior `.WAIT` between two inferred normal or order-only prerequisites
appears in the database declaration and leaves the automatic variables unchanged.

Four cases use two ordinary VPATH directories and place the seed in either
the first or the second directory. Startup printing covers an absent
intermediate, and recipe-selected printing covers a materialized intermediate.
Both directory identities, search counts, and the materialized file clock are
checked before the complete database comparison.

Nine cases use nested, dot-prefixed, and trailing-slash VPATH directories.
They check startup and recipe-selected printing, as well as assumed-old
searched seeds. The fixtures retain the lookup spelling, the reported
directory identity, and the underlying file timestamps.

Four cases expand an absolute VPATH directory from `CURDIR`. They verify
its original spelling in prerequisites and recipe output for lone and mixed
search paths, including an assumed-old seed found in the second directory.

Five cases combine selective `vpath` with implicit rules. They check suffix
matches, a catchall pattern and an unmatched directive alongside general VPATH.
The database preserves unopened and partial directory scans, including the
assumed-old seed whose local intermediate remains absent.

Three late-printing cases use reverse shuffle with a single VPATH directory.
They compare recipe order, normal and order-only automatic variables, and
the complete database. The materialized intermediate retains its precise
timestamp under reverse traversal.
Two more reverse cases check lookup history with two global VPATH directories
and a selective suffix rule. They retain the distinction between traversal
order and the declaration order in automatic variables.
The fixed numeric seed case checks that distinction when a shuffled
order-only prerequisite runs before the normal prerequisite.

Four cases cover a directory-qualified target and its inferred intermediate
under a single VPATH directory. Startup and late printing exercise both
inherited and explicit pattern prefixes and check the physical directories.
Two late-printing cases check directory-qualified siblings. The inherited
prefix case has two normal prerequisites, and the explicit prefix case
uses one normal and one order-only prerequisite. Both verify recipe order,
automatic variables, and the complete database.
Eight singleton cases check startup and late printing through nested,
absolute, multiple, and selective search paths. They also check each
searched directory's identity and scan state.

Four cases find a declared VPATH seed under `-o` or `-W`. The database
marks it secondary, records the deferred lookup and preserves the seed's
physical timestamp with absent and materialized intermediates. The declared
recipe stays unrun in every case.

Three cases check a UTF-8 directory prefix in inherited and explicit
patterns. The fixtures check the original prerequisite and recipe bytes,
the joined directory identities, and ordinary and order-only roles.

Local counterparts cover the absent child and the retained physical timestamp
when its recipe creates it in the working directory.
