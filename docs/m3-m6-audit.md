# M3/M6 compatibility work still open

M3 and M6 remain open. M3 covers dynamic Makefile behavior, including evaluation,
scopes, effects and restarts. M6 covers the remaining command-line, diagnostic,
extension, locale and integration behavior needed for GNU Make compatibility.
The [implementation plan](implementation-plan.md) defines their exit criteria.

M4 rule resolution and M5 Linux execution have passed their acceptance gates on
the pinned development profile. Complete compatibility still requires the areas
below to work together across the required profiles. A zero-pending curated
corpus establishes results for its recorded cases. The wider inventory remains
incomplete.

## Startup and option handling

**What remains**

Complete malformed option decoding, nested flag evaluation and the ordering of
startup, reader and live option effects. Qualify constructor metadata, option
activation, diagnostic policy and resource lifetime together. Extend coverage of
ambiguous options, missing operands, contextual `HOME` values and failures during
output synchronization. Earlier completed effects must survive later failures.

The [option inventory](m3-option-inventory.md) tracks individual surfaces,
including trace, directory reports, eval, file assumptions, shuffle and undefined
variable warnings. Startup safety conflicts retain the explicit exception policy
at the end of this audit.

**Evidence**

- [Startup usage and synchronized diagnostics](startup-usage.md) covers
  direct Getopt messages, inherited output modes across flag sources and
  the order of usage, assignments and fatal option diagnostics. The
  [directory profiles](../tests/directory-reporting/README.md) also check
  failed directory changes and the transition out of synchronized startup.
- [Flag assignment evaluation](flag-payloads.md),
  [inherited path switches and reference boundaries](profile-inputs.md),
  [missing option operands](live-option-arity.md),
  [long-option prefixes](long-option-prefixes.md) and
  [invalid-option continuation](live-invalid-options.md).
- [Live warning policy](live-warning-phases.md),
  [post-read warning policy](passive-warning-phases.md) and
  [sequential source completion](passive-source-order.md). These records retain
  the order of definitions, warnings and `MAKEFLAGS` expansion.
  The database records one lookup per post-read flag source with warnings enabled.
  An unchanged `MAKEFLAGS` replay also records its encoded command-line eval
  reference when present.
  When the reader changes canonical `MAKEFLAGS`, post-read command replay
  consumes the already expanded public command-variable suffix. Its
  `MAKEOVERRIDES` effects run once during this decode regardless of the alias's
  origin, including overrides and command-line definitions.
  A changed canonical POSIX suffix that directly names the automatic
  command-line snapshot replays that expanded snapshot. When the reader
  republishes canonical `MAKEFLAGS` without its public override suffix,
  post-read replay has no override words. A later `MAKEOVERRIDES` definition
  can supply the suffix on the next publication. A literal `override MAKEFLAGS`
  in the Makefile supplies its own replay operands, so post-read replay skips
  the separate `MAKEOVERRIDES` lookup. A directly authored recursive
  `override MAKEFLAGS` supplies its complete expanded value during the read
  and again afterward. The rule covers dynamic option prefixes, public and
  hidden references with either delimiter, and computed variable names.
  An option-only source supplies an empty operand list. An escaped braced
  reference in a simple assignment stays literal until its operand is expanded.
  A lexical frame containing other names keeps the global flag source active.
  A lexical `MAKEFLAGS` binding supplies the reader's flag value while that
  binding is active. An eager named target assignment decodes the selected
  source when its right-hand side authors a global override or evaluates a
  conditional that retains canonical flags.
  A target-local source supplies its own operands, while a physical include
  can author the override through the same target context. Explicit secondary
  expansion likewise decodes from the active scope. An included source can
  author a global override, and a target-local `MAKEFLAGS` supplies its own
  operands while it is visible. An anonymous eval in implicit secondary
  expansion also decodes its authored global override. A later expansion
  failure reports the assignments that already took effect.
  A suppressed conditional in secondary expansion can retain the canonical
  global source. Its public or hidden suffix replays at the attempted
  assignment's origin without evaluating the conditional's right-hand side.
  An unscoped Makefile reader also replays the selected canonical source.
  The read can still consume its public suffix after POSIX mode activates.
  When a generated source restarts the reader, the conditional runs during
  the new read and a recursive child receives the resulting operands as
  command assignments.
  Undefining global `MAKEFLAGS` removes its live setter. Post-read decoding
  consumes the recreated ordinary binding's own value, including an explicit
  `MAKEOVERRIDES` reference. Later canonical publication can include the alias
  again, and the recreated binding's export policy controls child expansion.
  A lexical frame also lets a file-authored global `MAKEFLAGS` survive local
  normalization. Live and post-read decoding consume the selected source's
  complete operands, and only a written alias expands during those phases.
  Canonical publication supplies the suffix for later recursive export.
  Ordinary serial recipe evaluation also decodes a directly authored global
  flag source through unrelated lexical frames. This also applies when the
  recipe opens a physical include that authors the source. The override
  assignments stay visible in the caller and in later goals. A simple
  override in the same recipe scope preserves an escaped parenthesized
  `MAKEOVERRIDES` reference in its operand until that operand is expanded.
  With two job slots, a recipe also decodes a global override through an
  unrelated lexical frame. The operands keep override origin in the caller
  and in the next goal. When a target-local `MAKEFLAGS` is visible, a
  recipe decodes that source's own operands. Its literal assignment or
  recursive override reference stays active while the global source is hidden.
  During a generated include remake, the recipe decodes its authored global
  or target-local operands. A recursive child of the remake recipe receives
  its flag operands as command assignments. The restarted parent replays the
  original command line. When a remake recipe or a restarted goal evaluates a
  conditional that retains global `MAKEFLAGS`, its public or POSIX hidden
  suffix replays at the attempted assignment's origin before recursive export.
  Dry-run, question, and touch modes still replay the suffix when evaluating
  a recursive recipe. A target-local or lexical binding keeps its flag behavior.
  Shell configuration and recipe export preparation also replay the retained
  suffix. A later conditional can select canonical flags published in the
  current file table, an inherited parent table, or an active lexical frame.
  Export preparation for `$(shell ...)` and `!=` also replays the selected
  canonical suffix. The replayed values are visible while expanding the export
  and in the Makefile evaluation that resumes after the shell exits.
  Canonical flags with the automatic command-line eval reference use the same
  replay path. The encoded eval arguments remain flag data. The original
  command-line source is read again in the next process image after a restart.
  The startup preload list uses one expansion of `MAKEFILES` after command-line
  eval. An absent binding can warn at that point, while a defined empty binding
  leaves the preload list empty.
  Startup failure dumps mark the file records already selected by command-line
  goals, including when a command assignment supersedes `MAKECMDGOALS`.
  An exact duplicate temporary stdin operand leaves ownership with the
  earlier source record.
  Repeated assumed-old operands check prepared names before expanding HOME
  or recording another filename lookup.
  The initial file-table publication records each retained old operand and
  then each active new operand, even when the name shares an age record.
  After a restart, the delayed file-table publication records all retained
  new operands in order. Shared names keep one logical age record.
  The database prints the published what-if timestamp for an unvisited
  ordinary file record, including a dump before a generated source restart.
  An unvisited assumed-old record also shows its published successful
  update. An active what-if operand for the same file replaces its age.
  A reader failure before publication preserves the unchecked file state.
  Startup include options cache each accepted operand after filename preparation.
  Search construction records each existing directory in scan order and preserves
  its cache event even when a later `-I-` clears it from the search list.
  An accepted startup `-C` operand also enters the cache during decoding,
  before later goals or assignment effects and before the actual directory change.
  Live `MAKEFLAGS` and post-read flag decoders cache each accepted include
  operand at its argument boundary, preserving the events completed before a
  later assignment or terminal option error.
  Active include search rebuilds cache each successful directory scan before
  any later reset or HOME failure. Passive decoding leaves the search intact.
- [Output validation and mutex failures](output-validation-order.md) and the
  [startup output-lock gate](../tests/startup-output-mutex/README.md). Completed
  definitions and output remain observable when later validation or opening fails.
  Live assignments and post-read sources apply directory policy in argument
  order. An option notice or shell assignment still sees the earlier active
  output mode. A completed source selects its validated mode before checking
  the output lock and expanding the next post-read source.
  Inherited regular output files use append mode. The startup output gate
  checks the original flags on pipes and devices and the flags of recipe spools.
- [Initial inherited expansion](initial-flag-expansion.md),
  [ordered CLI startup](ordered-cli-startup.md),
  [literal startup](literal-startup.md) and
  [constructor metadata](constructor-metadata.md).
- [CLI assignment effects](cli-assignment-effects.md),
  [command-line eval](command-line-eval.md),
  [startup replay](startup-replay.md),
  [switch origins](switch-origins.md) and
  [runtime flag inspection](runtime-flag-inspection.md).

## Evaluation, scopes and source reading

**What remains**

Extend parser and effect coverage across target, pattern, lexical and automatic
variable scopes. Qualify deep evaluation together with includes, native callbacks,
Guile stack and garbage-collection behavior, and stack, heap and output limits.
Broaden adapter coverage beyond the selected x86-64 and AArch64 glibc
checks. Internal resource guards receive ordinary compatibility review and no
safety-exception credit by default.

Special metadata, POSIX mode, late built-in changes and child environment
selection need broader option, extension and profile combinations. The current
source and evaluation tests preserve source mutation, ordered effects, raw bytes,
NUL boundaries, rebinding and cancellation.

**Evidence**

- Static-pattern fields use filename parsing without expanding tildes or
  globs. A spaced archive group contributes one pattern per member. Each
  filename token loses leading `./` components before archive grouping. The
  reader records each spelling before checking the number
  of patterns and records any spelling produced by percent unquoting before
  checking for a wildcard. The database checks cover direct reading and nested
  `eval`, including the cache statistics retained after either check fails.
- Archive target declarations, target-specific assignments and prerequisites
  remove leading `./` from separate member tokens before joining them to the
  archive name. A member spelling attached to the opening parenthesis keeps
  its dots. Prerequisites produced by implicit secondary expansion and
  extra prerequisites follow the same archive token and glob rules. Inside
  an archive prerequisite group, a bare `.WAIT` sets a barrier, while
  `./.WAIT` names a member. Successful member wildcard matches leave a pending
  barrier for the next unmatched archive pattern or ordinary prerequisite in
  that list. A marker left at the end of the list is discarded.
  The wildcard function preserves the original filename spelling. A fatal
  missing-member rule leaves the member and its interrupted prerequisite
  chain unupdated. When the archive is absent, the member's own modification
  time remains unchecked.
- [Target scopes](target-scopes.md), [pattern scopes](pattern-scopes.md) and
  [conditional delimiters](conditional-whitespace.md). The target gate includes
  recipe-time `eval` in the active file scope, nested declarations and shell status.
  A named append to an existing file-local automatic in an ordinary ungrouped
  rule evaluates its simple suffix before origin precedence preserves the
  automatic value. This also applies to explicit single-colon groups when
  the named peer has its own automatic binding, including after a searched
  [input was renamed](../tests/cases/searched-group-automatic-include/Makefile). The
  database models check suffix effects and lookup counts. An ordinary simple
  or recursive override of a retained automatic also checks the caller's origin
  after the automatic binding survives the assignment. A first named or
  pattern append checks the binding's own table before storing its deferred
  suffix. Expanding an inherited append in a recipe or environment starts
  a fresh lookup and records the logical tables visited as it finds each part.
  A suppressed named conditional read from global scope retains the file's
  variable table and records the caller lookup if the selected origin permits it.
  An ordinary active recipe eval probes the named file's visible variable
  chain before applying qualifiers. It publishes updated privacy before the
  caller's origin lookup, including when the caller inherits that named file.
  A lexical binding can stop the caller lookup.
  During secondary expansion, an unrelated lexical binding leaves the active
  file's inherited privacy in effect when `eval` reads `ifdef`. A matching
  lexical binding, a local file binding and a public variable remain visible.
  This holds for conditionals in physical includes and nested evaluation,
  and for parallel static patterns, grouped peers and double-colon and
  implicit rules.
  [Secondary expansion conditional](../tests/cases/secondary-retained-scope-lexical-ifdef-private-global/Makefile) ·
  [Nested physical include](../tests/cases/secondary-conditional-physical-include/Makefile)
  During ordinary goal recipes, conditionals select the active file scope
  through parallel execution and later double-colon branches. Includes and
  nested eval keep this selection in grouped and archive member recipes.
  Physical includes from implicit and parallel makefile-remake recipes see
  the selected file's own bindings and respect inherited privacy. Lexical
  eval in a double-colon remake recipe keeps that branch's file scope.
  [Grouped recipe include](../tests/cases/recipe-conditional-grouped-include/Makefile) ·
  [Later double-colon branch](../tests/cases/recipe-conditional-later-double-colon/Makefile) ·
  [Implicit remake include](../tests/cases/recipe-conditional-remake-implicit-include/Makefile)
  Conditionals also keep the active file scope when the recipe expands
  shell configuration. Inherited privacy holds through eval in both
  `SHELL` and `.SHELLFLAGS`, including a physical include.
  [Shell configuration fixture](../tests/cases/recipe-shell-conditional-include/Makefile)
  An append evaluated in a file scope defers its suffix when an inherited
  private global is hidden. A visible simple binding expands its suffix
  immediately. The same lookup applies in named target reads, secondary
  expansion, recipe preparation and makefile remakes, including physical
  includes and computed variable names.
  [Computed append effects](../tests/cases/recipe-lexical-computed-hidden-append/Makefile)
  A computed `?=` for an ordinary named target can see the enclosing lexical
  binding while reading. The selected binding suppresses the right-hand
  effects and leaves the file's own variable table empty for that name.
  [Named conditional](../tests/cases/target-computed-conditional-global-lexical/Makefile)
  A nested eager read keeps the enclosing reader's lexical bindings available
  to named conditionals reached through eval or an include. Successive
  private assignments can expose the next captured binding. A frame created
  inside the named read stays local to that expansion.
  [Nested conditional](../tests/cases/named-eager-conditional-outer-lexical/Makefile) ·
  [Stacked lexical bindings](../tests/cases/named-eager-conditional-outer-lexical-qualifiers/Makefile)
  A command-line or environment-override binding in a separate caller can
  replace the selected ordinary named file binding in place. The destination
  keeps its definition location and export policy.
  When the named conditional selects the global binding, the same
  transfer updates that global slot for subsequent readers.
  A retained inherited binding can transfer into its owning named
  declaration. Later descendants and named reads see that owner's update.
  A plain double-colon head prints its current named declaration after a
  later branch changes it. Each branch retains its own automatic bindings.
  A named edit can also select a head's existing shell status or automatic
  binding. The fixtures check a [declared status](../tests/cases/double-head-binding-declared/Makefile),
  a [losing append in an include](../tests/cases/double-head-binding-automatic-include/Makefile)
  and a [generated makefile](../tests/cases/double-head-binding-remake/Makefile)
  that records the updated head and the later branch's own shell result.
  Implicit search can update a [declared shell status](../tests/cases/implicit-named-binding-declared/Makefile)
  before the rule is installed. A [child include](../tests/cases/implicit-named-binding-include/Makefile)
  can then append to a grouped member's retained result. A [makefile restart](../tests/cases/implicit-named-binding-remake/Makefile)
  preserves the effect of an automatic append made during search.
  When a temporary intermediate becomes a file, declarations made
  [before or during search](../tests/cases/intermediate-slot-during/Makefile)
  keep their occupied slots. A [generated include](../tests/cases/intermediate-slot-remake/Makefile)
  can observe both a preserved declaration and a new search binding
  before the intermediate's first visit.
  A selected activated pattern slot can also receive a command value.
  An inherited lookup updates the first visible pattern table it selects.
  Cached reads share the replacement through that table's identity.
  The database prints a pattern declaration with the flavor adopted from a
  command-line or environment-override binding. Activation uses the original
  assignment operator.
  A recipe or shell environment keeps the binding selected for each name
  during assembly. Later export expansion sees changes to that binding and
  reads its dependencies in the live scope.
  Recipe and shell environments copy inherited export policy during assembly.
  Changes to the selected binding itself are visible at emission.
  When an exported value runs a conditional, the lookup retains the selected
  file's scope through lexical eval and physical includes. A matching lexical
  binding stays visible. Recursive children receive values produced by the
  ordered export effects after their recipe text expands.
  Shell functions reserve names under the initial export policy and recheck
  the live export-all setting before emitting each selected binding.
  [Target-local binding](../tests/cases/shell-export-later-scoped-binding/Makefile) ·
  [Unreserved global binding](../tests/cases/shell-export-unreserved-global-binding/Makefile) ·
  [Recursive child export](../tests/cases/export-conditional-recursive-environment/Makefile)
  Standalone export and unexport lists record the visible-scope lookup for
  each name before updating its policy or creating an empty global binding.
  A list lookup refreshes the global .VARIABLES cache when that special
  binding is visible. A selected shadow keeps its ordinary value.
  Recipe and shell child environments use the current stored .VARIABLES
  bytes. A recursive assignment expands those bytes in the child environment
  context. An ordinary lookup can refresh the stored bytes as names change.
  An inactive pattern override preserves the stored global `.VARIABLES` value
  for the reader and recipe environments.
  An explicit single-colon group with an activated pattern binding can also
  receive a stronger caller command-line value during conditional eval.
  After a `GPATH` rename or `VPATH` merge this applies to named,
  inherited and activated pattern bindings. Equal values can still
  [change origin and export behavior](../tests/cases/searched-group-origin-same/Makefile).
  An undefine probes the global definition table before checking origin.
  User-defined calls record the initial body lookup and the lookup in the
  argument frame when a literal callee has a body. An empty callee still
  evaluates its arguments before returning an empty result.
- A local named-scope and export matrix at `eb21cb7c8` matched both pinned
  GNU Make 4.4.1 runs in all 172 cases in each build. The cases cover
  conditional assignments, appends and export policy changes through lexical
  eval and physical includes. They check recipe, shell and recursive child
  environments, including selected POSIX, grouped, double-colon, static pattern
  and implicit rule cases.
- File-origin pattern declarations use the active caller for the origin check
  during recipe expansion, shell configuration, export preparation, and
  secondary expansion. An eager named assignment uses its destination scope.
  A target-local override or matching lexical `let` binding can mask the
  global command-line value. A runtime include keeps that
  scope for declarations in the file and for `eval` calls inside it.
  The global controls verify precedence when that
  binding is visible. The declaration keeps its assignment's expansion phase.
  The conditional comparison checks the raw declaration, origin, lookup history
  and absence of RHS effects when assignment is suppressed. Local debug and
  release builds passed 114, 120, 122 and 126 maintained pattern-scope cases as
  this coverage grew. For the 12 nested cases, both builds matched the
  streams, status and filesystem of two pinned GNU Make 4.4.1 observations.
  The cases include a lexical binding at depth three.
  [Recursive assignment](https://github.com/jeffdasilva/rmake/pull/1080) ·
  [Direct operators and conditional comparison](https://github.com/jeffdasilva/rmake/pull/1081) ·
  [Direct lexical selection](https://github.com/jeffdasilva/rmake/pull/1082) ·
  [Nested evaluation](https://github.com/jeffdasilva/rmake/pull/1084) ·
  [Depth-three fixture](../tests/cases/pattern-nested-recursive-3-lexical-shadow/Makefile)
- The signed AArch64 glibc job for PR #1208 at `068dadbd1` retained 18
  observations across three cases in debug and release. In the two recursive
  cases, an unrelated lexical binding and an empty lexical `MAKEOVERRIDES`
  binding each let the parent display `Y=from-nested` with an empty flag
  payload. The child received `X=cli` from its environment and left `Y`
  undefined. A reader line expanding to one vertical tab preserved the order
  of the reader and goal output. Both GNU Make 4.4.1 runs and rmake matched
  the streams, status 0 and complete filesystem within each build.
  [Native AArch64 lexical flags and reader whitespace](https://github.com/jeffdasilva/rmake/actions/runs/47527547935/job/145697346135)
- The signed AArch64 glibc job for PR #1214 at `b0cf41218` retained 24
  observations across four cases in debug and release. The shell received
  the active lexical `MAKEFLAGS` payload. The prerequisite cases exercised
  direct and wildcard grouped `.WAIT` filenames and a hidden physical
  `.WAIT` file. Both GNU runs and rmake matched the streams, status and
  filesystem in each build.
  [Native AArch64 shell exports and physical prerequisites](https://github.com/jeffdasilva/rmake/actions/runs/47531581665/job/145709745122)
- The signed AArch64 glibc job for PR #1228 matched both GNU runs in debug
  and release for three physical reader cases. All 18 observations retained
  the exact streams, status and unchanged fixtures. Two cases check pattern
  assignment precedence, and one checks that an `ifdef` in nested eval honors
  recipe privacy while reading an include.
  [Native AArch64 reader scope job](https://github.com/jeffdasilva/rmake/actions/runs/47598147824/job/145919917672)
- The signed AArch64 glibc job for PR #1243 retained 30 matching
  observations in debug and release. The five cases cover lexical and named
  POSIX defaults, retained file `CFLAGS`, eager export and conditional
  privacy, and append effects on visible and inherited private bindings.
  Both GNU observations and each rmake build matched the complete streams,
  status and filesystem.
  [Native AArch64 scope job](https://github.com/jeffdasilva/rmake/actions/runs/47601135807/job/145929365206)
- The signed AArch64 glibc job for PR #1251 retained 12 matching POSIX
  shell observations in debug and release. A recipe's expanded ignore
  prefix kept shell errexit active. Shell captures observed sticky POSIX
  mode after a lexical scope ended and respected explicit target flags.
  [Native AArch64 POSIX shell job](https://github.com/jeffdasilva/rmake/actions/runs/47604586280/job/145940195652)
- The signed AArch64 glibc job for PR #1278 at `fb47a964f` and the signed
  x86-64 dynamic musl job for PR #1286 at `64c852663` matched two GNU Make
  4.4.1 runs on seven shared cases. Three secondary-expansion cases cover
  implicit rules, parallel static patterns and physical includes. Four
  recipe cases cover parallel global replay, escaped simple operands,
  target-local literal shadowing and a target-local override alias.
  AArch64 retained 42 matching observations across debug and release.
  The musl release job retained 21. Each comparison preserves both
  streams, status 0 and the complete unchanged fixture filesystem.
  [Native AArch64 evaluation scope job](https://github.com/jeffdasilva/rmake/actions/runs/49236569500/job/151472754640) ·
  [Dynamic musl evaluation scope job](https://github.com/jeffdasilva/rmake/actions/runs/49240031856/job/151484070761)
- [Variable metadata](variable-metadata.md), [POSIX mode](posix-mode.md),
  [late built-in disabling](late-builtins.md) and
  [byte-preserving child environments](environment-vectors.md).
- [Literal reference chains](literal-chains.md),
  [text and reference frames](text-frames.md),
  [linear evaluator continuations](linear-continuations.md),
  [general expression continuations](heap-continuations.md) and
  [inherited appends](deep-appends.md). These records cover the progression from
  simple chains to full effects, nested scopes and shared binding history.
- [Live source streams and parser continuations](live-sources.md) retain open-file
  identity, read/error/EOF behavior, source locations and owned cleanup.
  An accepted include appends its filename to the raw value of the visible
  MAKEFILE_LIST binding and writes the result globally. It preserves the
  selected flavor and starts a recursive value when no binding is visible.
  A rejected append still counts its lookup of the global definition.
  The optional-file database marker belongs to the active remake visit.
  A serial fatal dump retains the marker from the interrupted visit.
  A scoped include during a serial goal records a failed open as a missing timestamp.
  An optional include in an ordinary recipe body also records its failed open
  when the file has no completed visit and the parallel job queue is idle or
  holds one separate ordinary recipe.
  Required includes in the same recipe-body phase retain the failed open
  while the parallel job queue is idle or holds one separate ordinary recipe.
  A parse failure in a required source just opened by that idle recipe
  leaves its parent file unupdated and retains the included source location.
  The same result is visible when the recipe expansion enables `-p` before
  opening the malformed source.
  With one launched phony sibling, a required source parse failure also leaves
  the expanding target and its waiting ordinary single-colon ancestors unupdated.
  In a serial build, waiting ordinary single-colon ancestors retain this
  update state when recipe, shell, or export expansion fails before the
  affected command runs. This includes required reader parse failures,
  user errors, and built-in arity diagnostics. This also applies when serial
  shell or export preparation fails after an optimized no-op, before the
  first child launches.
  A nonrecursive prefix-only recipe line between the optimized no-op and
  export preparation retains this update state.
  Optional includes from target-specific shell configuration also retain
  their missing timestamps while the parallel job queue is idle or holds
  one separate ordinary recipe.
  The ordinary recipe's exported bindings record the same observation
  while preparing a child environment with an idle queue or one separate
  ordinary recipe running.
  Idle target-specific shell configuration and child export preparation also
  retain the failed open of a required include.
  An accepted reopen, including a required read from those idle preparation
  sites, clears that timestamp while preserving the update verdict.
  A newly opened required source that fails parsing during idle command
  preparation leaves the target unupdated before any recipe command starts.
  Fatal recipe expansion in an idle explicit single-colon group leaves the
  selected member and its unvisited peers unupdated. The selected member
  retains its observed timestamp.
  For a missing target with two plain double-colon declarations, the interrupted
  branch remains unupdated. On a stop in the second branch, the earlier
  successful row keeps its own clock phase, including unchecked time after an
  optimized recipe.
  Startup preloads intern each list operand and the selected read name at their
  respective reader boundaries. The file table probes the normalized name
  before entering the selected spelling when the probe misses.
  When default makefile discovery misses, the reader interns all three
  optional remake candidate names as it enters their file records.
  With no selected goal, the diagnostic reads the raw MAKEFILE_LIST
  binding after default-goal expansion.
  Default-goal selection checks the complete name against existing file
  records before splitting it into words. That includes named and included
  Makefile sources, including an optional source that is absent.
  A missing-rule stop interrupts the active file update in both serial
  and parallel ordinary builds. An [interrupted prerequisite chain](../crates/rmake/tests/build.rs)
  can include a grouped parent, a double-colon branch or a missing
  intermediate being inspected. The dump leaves those records unupdated.
  A completed hidden input keeps its own result. With keep-going, a
  settled failure still appears as a failed update.
  A direct serial remake of a missing required include also retains the
  uncompleted file record when no rule can rebuild it and keep-going is off.
  When a declared required include depends on an unbuildable prerequisite,
  the dump also leaves that prerequisite and its waiting single-colon
  ancestors unupdated. A source that opened successfully keeps its physical
  timestamp in the dump.
  Parallel makefile remakes with a pipe jobserver retain the same interrupted
  update state when no worker is active or one existing optional source is
  running a separate recipe.
  A launched child retains its completed failure while its waiting ordinary
  ancestors remain unupdated when traversal stops.
  An ordinary serial keep-going prerequisite consumer samples the failed
  child’s local timestamp while retaining its failed update.
  A retained VPATH alias samples its existing canonical physical file.
  When no VPATH search group applies to the resolved spelling, the first
  prerequisite observation records a missing timestamp on the same failed
  file record.
  Borrowing a .DEFAULT recipe preserves the file’s target classification.
  Named `.INTERMEDIATE` policy is visible on ordinary file rows before
  a visit and when the file is an explicit goal. Ordinary serial double-colon
  branches retain that marker when unvisited or when their first visit finds
  no file.
  A serial parent that rebuilds a deferred named intermediate consumes its
  settled timestamp before cleanup. Completed plain double-colon branches
  report the shared final timestamp or checked absence on both records.
  The post-read file policy marks .PHONY prerequisites as targets before
  visits begin, including when a later setup diagnostic stops traversal.
  This publication also enables the .PRECIOUS marker for file and pattern
  records. A conflict in intermediate policy retains completed named file
  markers and the lookup history through the conflicting directive.
- [Eval allocation investigation](eval-allocation-profiles.md) retains experiments
  rejected after elapsed-time regressions and the selected runtime controls.

## Paths, includes and restarts

**What remains**

Qualify malformed and nested include-directory changes, runtime `HOME` and tilde
handling, source identity, duplicate operands and diagnostic ordering together.
Broader path and profile acceptance includes byte limits and pure-library calls
whose directory context has not been configured.

Process-image replacement is implemented. Remaining restart work combines startup
assignment replay, winning command variables, directory namespaces, inherited
state, native standard streams, failure/resource limits and enabled Guile.
Named sources must retain the selected operand while startup effects replay.

The serial command-override restart cases record the original command-line
snapshot at both process entries. The remake and goal witnesses distinguish
the omitted public suffix from explicit republication and the POSIX hidden
snapshot. Separate one-child cases check the exported flag bytes and the
child's command-line values and origins.
Inherited command-line eval cases also check effects in both processes and
literal delimiter bytes in the child's received flags.

**Evidence**

- [Startup include search](startup-include-search.md),
  [runtime `HOME` operands](runtime-home-includes.md) and
  [second-stage include search](secondary-include-search.md).
- [Runtime include metadata](runtime-includes.md),
  [startup metadata recursion](startup-metadata-recursion.md),
  [include operand history](include-operands.md) and
  [interrupted include metadata reads](include-stat-interruptions.md).
  A parallel remake preserves the sampled clock and permanent search path
  when a sibling opens a phony prerequisite whose own recipe is still running.
  Exports and shell preparation also acquire these observations. Each reread
  publishes its result in order, and real recipe completion preserves a clock
  acquired before the phony target's first visit. Distinct unnamed makefile
  remakes under directory search preserve the requested mode for ordinary goals.
  During secondary expansion, the last include read determines whether a
  prerequisite starts with a missing timestamp or checks the physical file.
  The [implicit remake](../tests/cases/include-remake-secondary-phony-stale-parent/Makefile)
  skips a current phony source, rebuilds the older dependent and restarts once.
  Dry-run, touch and query also retain late reads, including when a
  [forced child export](../tests/cases/include-late-mode-query-export/Makefile)
  opens the source before a parallel query checks a current dependent.
- [Early absolute-path selection](early-abspath.md) and
  [Linux absolute-path bounds](abspath-bounds.md).
- [Imported restart state](restart-state.md),
  [directory trace lifetime](imported-directory-trace.md) and
  [restart directories and recursive identity](restart-directories.md).
- [Named Makefiles and stdin](stdin-sources.md),
  [process-image replacement](../tests/process-restarts/README.md),
  [raw restart environments](../tests/restart-environment/README.md),
  [inherited pipe restarts](../tests/restart-pipe/README.md) and
  [native standard-stream restarts](../tests/native-restart-stdio/README.md).
  An inherited closed stdin stays closed across reader, recipe, and restart
  execs. An explicitly selected child input can occupy that descriptor.
- The signed AArch64 glibc job for PR #1245 retained 18 matching
  observations in both builds. Two cases check the bytes and read order of
  a `GNUmakefile` written by a startup preload, including a cached miss and
  an explicit include before default selection. One case checks the lifetime
  of lexical POSIX defaults through two nested startup includes.
  [Native AArch64 startup source job](https://github.com/jeffdasilva/rmake/actions/runs/47602149678/job/145932580940)
- The signed AArch64 glibc job for PR #1255 matched both GNU runs in debug
  and release on the computed lexical append and default symlink repair
  cases. All 12 observations retain the exact streams and files. The
  restart case reads the repaired source as `GNUmakefile` after one
  restart and keeps the symlink pointing to the generated file.
  [Native AArch64 source job](https://github.com/jeffdasilva/rmake/actions/runs/47606428682/job/145945957204)
- The hosted AArch64 glibc debug and release builds matched both GNU
  observations when a target-local `.EXTRA_PREREQS` became active after a
  generated include restarted the process. All six observations retained the
  exact automatic-variable output and the generated include bytes.
  [AArch64 target-local prerequisite restart run](https://github.com/jeffdasilva/rmake/actions/runs/46872950186/job/143431625014)
- The hosted AArch64 glibc debug and release builds matched both GNU
  observations when a vertical tab separated two `MAKEFILES` preloads.
  All six raw observations retain the read order before and after restart,
  the exact output and exit status, and the complete filesystem. The
  generated `gen.mk` contains `GEN := ready` followed by a newline.
  [Native AArch64 vertical-tab preload run](https://github.com/jeffdasilva/rmake/actions/runs/46875206606/job/143439455414)
- The hosted AArch64 glibc job for PR #1106 matched both GNU observations
  in debug and release on two startup preloads. One `HOME` expansion
  assigned a variable through `eval`. The other read an include found through
  `-I`. All 12 new observations matched the expected read order, diagnostics,
  exit status and complete filesystem. The job retained another 12
  observations from the existing restart controls.
  [Native AArch64 preload run](https://github.com/jeffdasilva/rmake/actions/runs/46918668078/job/143593672915)
- The AArch64 glibc debug and release builds and the x86-64 dynamic musl
  release build matched both GNU observations when a generated include
  forced a process restart after a `MAKEFILES` preload. All nine observations
  retained the three `HOME` expansions, the include search through `-I`,
  the original preload warning location, and `gen.mk` containing
  `GEN := ready` followed by a newline.
  [AArch64 glibc job](https://github.com/jeffdasilva/rmake/actions/runs/47496676763/job/145601258839) ·
  [Dynamic musl job](https://github.com/jeffdasilva/rmake/actions/runs/47496676694/job/145601258773)
- An x86-64 glibc comparison with early `-p` also matched both GNU
  observations in both builds for the two `HOME` preload fixtures. The full
  database retained the preload read order and the searched include's
  variable origin after independently checking clocks and directory identity.

## Rules and target state

When an implicit rule is accepted, its inferred child rules become available to
later searches. They remain available if an enclosing candidate fails. If the
enclosing candidate succeeds, its own earlier selection can replace a nested
selection for a shared child. Direct repeats can still expand more than once.
The ownership fixtures check selection, visible expansion effects and hidden
prerequisites against GNU Make.

When two searches select the same intermediate, the selected rule supplies the
pattern scope. A pattern binding that another accepted selection already merged
can fall back to a named, inherited or global value. A named assignment during
search refreshes the pattern table used by later merges for that target. The
latest search's runtime metadata is still available to the recipe.

Named-target `MAKEFLAGS +=` assignments preserve their current outer global
value through live option changes, recipe expansion and recursive export.

Top-level serial implicit search outside makefile remaking records the current
directory for a fixed, immediately resolved basename with an explicit
declaration in a nonterminal candidate when dry-run or question mode is active
alone at both search entry and the observation, with no path search configured.
Enabling dry-run in a rejected secondary expansion preserves the directory
observation of the search already in progress.

**What remains**

Extend combined rule, resource and profile tests around implicit search, aliases,
cycle freshness, automatic variables, file assumptions and traversal order.
Broader shuffle coverage includes malformed usage and interactions with trace,
search and live options. Keep declaration order and actual filesystem observations
in the expected behavior.

Wider combinations of pattern scope, runtime metadata and rule selection
still need qualification, including combined late registration, unusual
search spellings and blocked visits. The
[makefile remake work](#parallel-modes-makefile-remakes-and-jobserver-paths)
covers mixed required and optional failure policies.

**Evidence**

- [Shared-child first selection](../tests/cases/shared-owner-diamond/Makefile)
  and the [accepted descendant after rejection](../tests/cases/implicit-accepted-descendant-rejected-ancestor/Makefile)
  fixtures exercise shared ownership during search. See GNU Make's
  [implicit rule search algorithm](https://www.gnu.org/software/make/manual/html_node/Implicit-Rule-Search.html)
  and [secondary expansion](https://www.gnu.org/software/make/manual/html_node/Secondary-Expansion.html).
- [Repeated intermediate pattern scope](../tests/cases/implicit-pattern-owner-forward/Makefile)
  checks which bindings and shell status reach the recipe. A
  [named assignment during search](../tests/cases/implicit-pattern-owner-named-refresh/Makefile)
  checks that a later candidate still sees the refreshed pattern table.
- [Named-target flag appends](../tests/cases/makeflags-logical-append-implicit-add-0-0/Makefile)
  check live changes and recursive export. The [target-scope guide](target-scopes.md)
  describes variable inheritance.
- Secondary expansion and the explicit recipe fallback for `$*` choose the
  first matching `.SUFFIXES` entry that leaves a nonempty stem. The overlap
  fixture and shorter-suffix control both print `stem=[item]` during secondary
  expansion. Both local builds matched pinned GNU Make 4.4.1 across the 75
  selected secondary-expansion and recipe cases and passed 604 admitted strict
  database comparisons each.
  [Suffix-stem fix](https://github.com/jeffdasilva/rmake/pull/1085) ·
  [Overlap fixture](../tests/cases/secondary-explicit-stem-full-name-suffix-overlap/Makefile) ·
  [Shorter-suffix control](../tests/cases/secondary-explicit-stem-full-name-suffix-short-control/Makefile)
- [Implicit prerequisite spelling](implicit-prerequisite-spelling.md) covers
  directory and read phases, byte/backslash cases and negative rule selection.
- An explicit grouped recipe refreshes its owner locally along with the
  other outputs. Creating a file in a `GPATH` directory during that recipe
  leaves the owner spelling unchanged in the parent's automatic variables.
  An ordinary recipe or implicit group can still find the new file there.
  [Generated source](../tests/cases/gpath-group-owner-restart/Makefile) ·
  [Implicit group](../tests/cases/gpath-group-owner-implicit/Makefile)
- When a VPATH search merges with an existing file record, `-p` shows
  the searched name on visited prerequisite edges and the original spelling
  on untouched siblings. A permanent GPATH move or a search into a vacant
  record changes the name visible through every edge.
  [Order-only sibling](../tests/cases/vpath-unvisited-prerequisite-sibling/Makefile) ·
  [Permanent merge](../tests/cases/vpath-unvisited-prerequisite-permanent/Makefile)
  At `ff8b1cd25`, the prerequisite lines matched GNU Make in 384 additional
  sibling cases, but ten full reports differed. Repeating the comparison
  after separating the old binding from the deferred lookup matched all
  384 reports in both builds. A [file copy](../tests/cases/vpath-secondary-reentry-payload/Makefile)
  checks which input each recipe actually reads. The
  [unchanged search](../tests/cases/vpath-secondary-reentry-report/Makefile)
  checks that the reintroduced name leaves no extra file record.
- Late GPATH cases cover queued summaries for raw and canonical operands,
  named and unnamed visited destinations with prerequisite ancestry, and a
  separate row for a recreated raw spelling. Unvisited canonical rows preserve
  their own status and stem. The models cover runtime bindings imported into a
  predeclared canonical table and eager declarations
  after vacant and mention-only renames. Archive cases cover absent containers
  and permanent moves into vacant or pre-entered destinations.
  [Goal fixtures](../tests/cases/gpath-late-merge-visited-destination-status/) ·
  [Database models](../tests/database-output/search-spelling.json)
- With `-p`, the tested ordinary serial ungrouped single-colon recipes for
  non-archive files retain expansion effects, including `.SHELLSTATUS`. The
  database reports an unattempted file when line expansion fails before dispatch.
  The tested unignored serial launch errors record the first cleanup-policy
  lookup in the file table and invalidate the displayed nonphony timestamp
  when a direct executable or the configured recipe shell fails to start.
  This covers fully forced recipes under `-n`, `-q`, and `-t`. In those modes,
  the database retains the simulated timestamp of a nonphony file when its mixed
  forced and ordinary recipe reaches an unignored launch failure or nonzero
  child exit. The same timestamp is recorded when serial `-q` stops at an
  ordinary line after a real child or an ignored executable launch failure.
  This leaves the existing target cleanup rules in effect.
  Ordinary serial recipes report the last launched executable's failed
  recheck after a later missing-executable, permission, or non-directory
  launch error. This also covers ignored launch failures and prior
  executables that lose owner execute permission or become empty.
  Recursive output synchronization publishes the prior-executable diagnostic
  before pending recipe output, with the failed launch and recipe error
  remaining in their original order inside that output. When a launched
  recipe child exits 127, serial and parallel recipes check the selected
  path before printing the recipe error. A parallel recipe continuation
  also retains the latest launch across a no-child line and ignored
  launch failures. Target, line and recursive sync keep their respective
  output dump boundaries around the recheck. A launch rejected with `E2BIG` or
  `ENAMETOOLONG` also rechecks the prior executable in direct and target-sync
  output. A local symlink loop triggers the recheck in ordinary serial output.
  In a serial dry run or query, a forced direct command that fails to find
  its executable also triggers the recheck. This covers ignored failures and
  recursive output synchronization. The forced direct lookup recheck also
  applies with an owned two-slot pipe jobserver and no other scheduled recipe.
  Target synchronization keeps the forced recipe's direct output order.
  Forced direct launches in dry-run, query and touch modes also recheck the
  prior executable after `ENOTDIR`, symlink, pathname or argument limit errors.
  Combined modes retain the ordering in pipe and FIFO recursion, and the next
  forced recipe line runs after an ignored launch failure.
  [Combined query fixture](../tests/cases/recipe-executable-prior-launch-forced-lookup-borrowed-fifo-combined-query/case.toml) ·
  [Touch fixture](../tests/cases/recipe-executable-prior-launch-forced-touch-borrowed-fifo-dry/case.toml)
  Compact pipe jobservers retain the same diagnostic when the previous
  executable ran. The checks cover owned dry-run and touch paths and a
  recursive query at seven to nine descriptors.
  [Descriptor-limit fixture](../tests/cases/recipe-executable-prior-launch-forced-compact-pipe/case.toml)
  Cleanup after a real child error follows the recipe's cleanup policy.
  Ordinary archive-member recipes also recheck the prior executable, including
  implicit and double-colon rules. Recipes that remake included makefiles
  preserve the same diagnostic in direct and synchronized output. This includes
  a literal archive-shaped include and an ignored failure that resumes the goals.
  Ordinary explicit and implicit groups, double-colon branches and grouped
  source remakes preserve the prior diagnostic at the same output boundary.
  A selected grouped peer retains its own target name in the recipe error.
  Forced direct recipes in dry-run and query modes also report the recheck
  after missing executable and permission failures. Archive and grouped targets
  preserve the diagnostic's position in direct, line, target and recursive
  output. The comparison covers serial builds and owned pipe and FIFO jobservers
  with two or three slots. All four output modes also preserve the diagnostic
  order while another recipe is held. Recursive children using borrowed pipe
  and FIFO jobservers retain the prior executable diagnostic in forced
  recipes. Compact pipe jobservers still need qualification for this interaction.
  [Database phase models](../tests/database-output/phases.json)
- The signed AArch64 glibc 2.39 job for PR #1210 at `690aeb030` retained 12
  observations for two fixed serial `-L` cases in debug and release. In one
  case the link had an mtime of `-1500000000` ns. In the other the referent
  had that mtime. Both GNU Make 4.4.1 runs and rmake matched the ordered
  range, future-time and clock-skew diagnostics in the merged stream,
  status 0 and the complete filesystem within each build. The exact input
  clocks matched their authored nanosecond values before capture and after exit.
  [Native AArch64 symlink clocks across the epoch](https://github.com/jeffdasilva/rmake/actions/runs/47528720079/job/145700929521)
- The signed AArch64 glibc job for PR #1216 at `4fd15cecb` retained 18
  observations across the two symlink cases and a serial regular-file
  rebuild in debug and release. The regular target's mtime changed from
  `-1500000000` to `-2750000000` ns. Both GNU runs and rmake emitted the
  second range warning after the recipe, preserved the target bytes and
  kept the Makefile's mtime. The two symlink cases retained their authored
  link and referent timestamps.
  [Native AArch64 rebuilt target clock](https://github.com/jeffdasilva/rmake/actions/runs/47533418324/job/145715463984)
- [Old and what-if file records](assumed-files.md) cover logical ages, physical
  timestamp witnesses, recursion, VPATH and Makefile remakes.
- [Shuffle traversal](shuffle.md) covers ordinary, grouped and double-colon rules,
  implicit `.WAIT`, targeted `.NOTPARALLEL`, scopes and recursive jobservers.
- [Forced recipe modes](forced-touch.md) cover parallel execution and resumed
  double-colon work after a later goal enables keep-going. Further grouped and
  live-option combinations remain open.

## Parallel modes, makefile remakes, and jobserver paths

**What remains**

For plain relative paths, parallel remakes can update independent includes
in a subdirectory even when the requested goal is in the same directory.
The [held workers](../tests/remake-parallel/README.md) check overlap for
required and optional sources under dry-run, question and touch modes.
An optional grouped include can also build its prerequisites in parallel
under these modes. The [grouped query case](../tests/cases/include-remake-grouped-query-wait-restart/Makefile)
checks that a wait barrier orders the recipes and a changed include still
triggers a reread before the query returns.

Repeated reads with matching include policies share a single-colon recipe
and its prerequisites. When an earlier include has already started the
recipe, the restart check compares the final file with its timestamp before
the recipe began. The [restored grouped owner](../tests/cases/include-remake-running-source-group-restore/Makefile)
and [repeated ordinary source](../tests/cases/include-remake-running-source-plain-repeat/Makefile)
check both restart outcomes during an active write.

A parallel remake can start a grouped recipe through a prerequisite of an
earlier required include. When a later read names the other member on the
command line, its touch mode applies as the running recipe finishes. The
[nested optional query and touch case](../tests/cases/include-remake-nested-optional-group-touch-query-wait/Makefile)
checks a real child beyond a `.WAIT` barrier, the completed recipe's owner,
and the timestamps seen after rereading. The
[required grouped double-colon case](../tests/cases/include-remake-nested-required-group-double-dry-touch/Makefile)
checks the same completion order with dry-run and touch. Without a recipe on
the earlier include, the [optional query case](../tests/cases/include-remake-nested-optional-group-touch-query-no-reread/Makefile)
stays in the original pass. The [verbose models](../tests/debug-output/remake-cache-phase.toml)
check the member visits across a running `.WAIT` prerequisite and a reaped
grouped double-colon branch. A loaded unruled include can fall
[before](../tests/cases/include-remake-group-touch-inert-read-before/Makefile)
or [after](../tests/cases/include-remake-group-touch-inert-read-after/Makefile)
the named read. A subsequent unruled read clears the mode before the peer
finishes. An [additional unread grouped member](../tests/cases/include-remake-group-touch-unread-double-peer/Makefile)
can share the same prerequisites. With a recipe-less earlier include
under pure touch, the named grouped double-colon member keeps its physical
file observation when the owner finishes with a logical touch clock. Its
completed grouped update can trigger a reread when the peer is
[rewritten at its original timestamp](../tests/cases/include-remake-recipe-less-grouped-double-touch-peer-current-clock/Makefile)
or [removed](../tests/cases/include-remake-recipe-less-grouped-double-touch-required-removed/Makefile).
The [question and touch control](../tests/cases/include-remake-recipe-less-grouped-double-query-touch-third-peer/Makefile)
stays in the original pass after the grouped recipe changes the named
file. A [trailing include with a recipe](../tests/cases/include-remake-grouped-touch-dependent-tail-current-clock/Makefile)
can wait on the grouped owner through a normal or order-only prerequisite.
Its other prerequisites are local files or phony leaves that run no recipe.
Once that pass succeeds, pure touch uses the grouped member's completed
read even at its original timestamp. If the trailing recipe fails, the
[failing pass](../tests/cases/include-remake-grouped-query-touch-dependent-tail-kept-failure/Makefile)
compares the peer timestamp sampled at reap with the timestamp from before
the remakes. A later restoration preserves that comparison. The
[unchanged sample control](../tests/cases/include-remake-grouped-touch-dependent-tail-failure-current-clock/Makefile)
also checks a failed optional tail that retimes its own file.
Trailing includes with ordinary explicit prerequisite graphs can share
the remake queue with the grouped owner. An
[independent prerequisite](../tests/cases/include-remake-grouped-touch-overlapping-prerequisite/Makefile)
can run while the owner is held, and the trailing recipe waits for both.
[Two trailing sources](../tests/cases/include-remake-grouped-touch-overlapping-trailing-sources/Makefile)
can also enter the queue together after their common owner finishes.
A recipe-less phony prerequisite can be declared by `.PHONY` alone.
The held debug models exercise both completion orders for a failed required
include under keep-going. When the optional named peer completes first,
it ends the pass at its original clock. A required worker reaped under the
retained mode then supplies a logical completion clock, even if its recipe
leaves every makefile timestamp fixed. A stopped optional include waits for
its already-running grouped prerequisite before reporting its own failure.
Ordinary trailing sources can also depend on one another through normal
or order-only prerequisites. The [reverse-order chain](../tests/cases/include-remake-grouped-touch-interdependent-reverse-same-clock/Makefile)
reads three files before updating them in dependency order at their
original clocks. The [kept failure](../tests/cases/include-remake-grouped-query-touch-interdependent-kept-failure/Makefile)
reports the intermediary that depended on the failed optional read and
rereads using the grouped peer's earlier sample. Held traces cover an
optional failure while the owner is still running and a successful
dependent read after both workers finish. A cycle control preserves the
single dropped edge and the prerequisite visits before a stopped failure.
A required read first reached through an optional source reports its
cached failure with the original prerequisite's consumer when revisited.
The same trailing-source graph preserves verbose visits across `.WAIT`
barriers. The resumed prerequisite uses the depth of the consumer that
reaches it. When a [required include opens the barrier](../tests/cases/include-remake-grouped-query-touch-wait-required-suffix-failure/Makefile)
and starts a later optional source's recipe, GNU reports the recipe failure.
If the optional recipe had already started independently, the required
consumer reports the retained prerequisite failure. Held cases cover both
orders and a reverse-read chain with multiple barriers.
The [multi-command include](../tests/cases/include-remake-grouped-touch-overlapping-recipe-continuation/Makefile)
continues through the worker queue in touch and dry-run/touch passes.
A blocking reap waits for a completed recipe when an exited child starts
another command. If the optional named member finishes first, its retained
mode can skip the remaining commands. Held tests cover both completion
orders and the simulated touch under dry-run.
Question-mode passes retain their existing scheduling. GNU can remove an
unchanged loaded include when query stops a continuation after a real
child. That continuation behavior and inferred prerequisites remain open.

Extend coverage of expanded source identities and combinations of load limits,
grouped remakes, build modes and debug output. Tests now cover
serial and parallel explicit grouped rules that restart after leaving a read peer
unchanged or missing. The serial tests include an empty recipe. Implicit grouped
single-colon rules have serial and held parallel cases. Grouped double-colon
cases now cover read peers, real restarts, settled serial branch failures and
the number of repeated verbose visits. Serial tests now also cover a failed
grouped recipe whose read peer gets a newer timestamp, including a later recipe
that restores the timestamp. A required peer with a single grouped declaration
also retains the result of a failed optional makefile recipe seen earlier,
including when `-k` is absent. More cases remain for duplicate peers, mixed
failure policies, and parallel scheduling and tracing.

An unavailable prerequisite during a parallel remake now emits the failure
event under basic debugging for optional sources and for required remakes with
`-k`. The [remake debug fixtures](../tests/debug-output/remake-cache-phase.toml)
cover missing leaves, order-only inputs, shared prerequisites and cache visits.
The held abort fixture also checks that a required failure still drains the
running worker without announcing another prerequisite wait.

Cached prerequisite failures already reported by a required remake now retain
their reporting state through an optional visit, as checked by the
[shared-failure regression](../tests/cases/optional-cached-failure-required-two/Makefile).
An optional include that revisits a [named stale source](../tests/cases/named-cached-query-required/Makefile)
also preserves its earlier query verdict. A blocked optional goal can replay
the [last prerequisite edge](../tests/cases/named-cached-query-last-edge/Makefile)
even when the queried leaf itself has no deferred diagnostic.
A required duplicate now reports the [first missing read](../tests/cases/named-query-revisit-required-missing/Makefile)
before ordinary goals expand. Verbose visits cover [repeated optional reads](../tests/cases/named-query-revisit-repeat/Makefile)
and a [later goal prerequisite](../tests/cases/named-query-revisit-goal-pipe/Makefile)
with a pipe jobserver.
Serial remakes now preserve the completed timestamp of a [named touch goal](../tests/cases/named-touch-prerequisite/Makefile)
updated as an earlier prerequisite. The controls cover an implicit recipe,
a single double-colon branch and a [logical age on the prerequisite](../tests/cases/named-touch-new-seed/Makefile).
Retained missing-rule messages now follow the latest actual prerequisite edge,
including a [later ordinary-goal visit](../tests/cases/retained-failure-parent-later-new-parent/Makefile),
while variable inheritance keeps its first owner. An explicit visit to a
settled optional double-colon makefile now repeats its retained diagnostic for
each declared branch. The [verbose replay fixture](../tests/cases/optional-double-colon-goal-replay-repeated-verbose/Makefile)
checks the order of those diagnostics and the cached branch reports.
Current parallel double-colon sources have consideration and same-pass pruning
coverage for repeated includes and earlier prerequisite visits. The held
synthetic cases check consideration before implicit search, cached declaration
checks after reap and the owned jobserver drain message before restart. Wider
combinations with load limits, diagnostic masks and `-W` remain open.
[Structured remake models](../tests/debug-output/remake-cache-phase.toml)

Local jobserver acceptance also needs broader combinations of transports,
recursive builds, restarts, loaded modules and resource pressure. Preserve the
actual token, child and descriptor relationships in those tests.

**Evidence**

The [held remake gate](../tests/remake-parallel/README.md) uses controlled real
workers for bounded and unbounded parallel builds. It covers required and
optional includes, named primary Makefiles, file prerequisites, repeated sources,
grouped recipes, stopped workers, keep-going and both FIFO and pipe transports.
Load and release observations qualify child admission and exact trace boundaries.

Dry-run, question and touch profiles check effects and restart verdicts, including
combined question/touch. Named includes and primary sources exercise multiple
read positions, ordinary and order-only prerequisites, implicit rules, recursive
recipes and workers already started by earlier includes. Held shuffle controls
separate ordinary goal order from remake order.

For ordinary explicit grouped targets under `-q` without `-k`, a query verdict
ends the current member's dependency scan. Later members still begin their own
scans. A forced recipe can stop the whole query. The
[grouped query fixtures](../tests/cases/grouped-query-expands-and-runs-first-peer-edge/Makefile)
check expansion effects, forced recipes and missing prerequisites. The
[double-colon fixtures](../tests/cases/double-grouped-query-expands-and-runs-peer/Makefile)
cover the same member scan and its later branch verdict. The
[parallel models](../tests/debug-output/grouped-single-wait-frontiers.toml)
also cover live workers, `.WAIT` boundaries and cached debug events. Combined
query modes and later queued goals still need broader validation.

A retained query verdict suppresses the ordinary success summary after a
single-colon goal or prerequisite is found out of date. Double-colon goals can
still report a current head when a later branch supplies the query verdict. The
[named query fixtures](../tests/cases/named-remake-query-summary-double-head-control/Makefile)
check the summary and exit status together.

For an ordinary serial double-colon goal, the first declaration determines
the success message even after another goal or a makefile remake visited
the file. A [later recipe](../tests/cases/rule-double-cached-summary-active/Makefile)
can run during the remake without changing that choice. The
[restart case](../tests/cases/rule-double-cached-summary-restart/Makefile)
checks the same message after a generated include causes a reread.

[Serial remake diagnostics](debug-output.md) cover double-colon failure recovery,
returned failures and cached visits to required and optional declarations.
Existing includes changed or removed by a successful grouped recipe are reread
when their timestamps change. An already loaded source keeps its earlier file
observation when an earlier serial recipe removes it. If the later source's
own recipe refreshes its timestamp, the successful serial restart comparison
uses that earlier observation. The removal and recreation cases cover
required and optional sources, empty and single double-colon recipes, and
recreation at the original timestamp. Successful ungrouped declarations
that leave an existing source share its final physical timestamp. A later
declaration can restore the original timestamp after an earlier write.
The loaded-source comparison also covers a serial explicit declaration
that inherits an ungrouped pattern recipe. A source already rebuilt as
an earlier prerequisite contributes its settled timestamp when later
visited as a source, including after an intervening recipe retimes it.
The [cached prerequisite fixture](../tests/cases/include-serial-cached-source-transitive-restore/)
and the [inherited recipe fixture](../tests/cases/include-serial-implicit-source-restore/)
exercise those boundaries.
Dry-run, query and touch preserve this comparison when the sources are
unnamed and a serial remake updates another include as a prerequisite.
The [grouped owner](../tests/cases/include-cached-mode-group-restore/Makefile)
retains its completion time after a later recipe restores the original
timestamp. An [order-only implicit update](../tests/cases/include-cached-mode-implicit-query/Makefile)
also triggers a reread before a query of a current goal returns zero.

For a failed serial remake under keep-going, a settled real refresh also
uses the earlier timestamp when the declared head succeeded or the failed
source is required. The [failed inherited recipe fixtures](../tests/cases/include-serial-failed-implicit-source-required-retime/)
cover the initial required visit and the replay of an optional failure as
required. A blocked declaration preserves the earlier observation
when no branch refreshes it. A serial required single-colon source's settled
failure pass also publishes the renewed timestamp in the database. A missing
file remains marked missing, including in a dump before another source's
successful remake triggers restart. Multi-declaration remakes that leave the source
absent need separate qualification. Existing current-source cases cover
unruled, explicit and order-only forms. The
[late timestamp restoration test](../tests/cases/include-failed-group-clock-late-restored-required-owner-first/)
checks that a required read peer can still trigger a restart based on the time
observed when the failed grouped recipe finished.

An earlier failed prerequisite visit retains the settled time of ordinary,
implicit grouped, and explicit grouped owners. A directly visited explicit
group owner also retains its completion sample. A directly visited implicit
owner uses the final physical comparison. The
[restored explicit owner fixture](../tests/cases/include-serial-failed-direct-explicit-group-owner-restore/)
checks the restart after a later source restores the old timestamp.
The same completion sample applies to read peers after an actual explicit
group recipe fails under dry-run or question mode. The [forced query fixture](../tests/cases/include-serial-named-failed-explicit-peer-query-forced-owner/)
checks this after a later source restores the peer's original timestamp.
An unrelated source failure can also trigger a reread using the successful
explicit peer's sampled physical change, or the logical update of a required
named source simulated under `-k -n`. The [forced peer fixture](../tests/cases/include-serial-successful-forced-explicit-peer-combined-optional-after/)
and [held required-failure models](../tools/remake_parallel.py) cover the
error pass, including a second failure after a restart.

A terminal current named include can also supply dry-run mode when the
remake pass reaps one earlier required worker. The held cases cover a
completed command, an ordinary continuation printed under `-n`, and rereads
with unchanged physical timestamps.
A forced continuation retains that mode through its own child completion.
The held observer checks the command line while the second child is live and
the source clock after it exits.

Under parallel keep-going, the held models cover trailing optional reads that
find a missing source, run a worker or inline command, or reuse a cached
completion. A cached optional refresh can trigger a reread after a synthetic
worker restores the original timestamp.
Other models preserve the successful read head through a failed declared tail
and a later assumed branch. After a successful explicit refresh, a current
synthetic declaration can propagate the logical clock. A delayed missing
synthetic rule retains its diagnostic while the successful read head allows
independent goals to proceed after a passive optional visit or a verified
inline optional refresh while the explicit worker is live. The actual failures
remain visible to ordinary dependents. The held earlier-only cases cover an
absent optional source and a declared optional with a missing prerequisite.
An earlier failure can also coexist with a trailing read of an unruled source
or a current declared source that settles at its original timestamp before the
required worker is reaped. The declared cases check that the recipe stays
unexpanded. An unruled trailing source can also settle through a direct
missing-rule visit. That failure remains available to ordinary dependents
while an independent goal can still proceed.
The trailing declaration can also run inline while the required worker is
active when its completion and final physical timestamp both match the
original timestamp.
The selected two-worker cases retain the optional child's successful completion
while the required child is still pending and both files keep their timestamps.
This also covers the three-source layout with a single trailing optional worker
and an explicit required refresh before the later missing synthetic rule.
The required synthetic failure can also settle before the optional worker
finishes. Both worker orders preserve the optional failure for ordinary
dependents when the worker exits unsuccessfully and both timestamps stay fixed.
When the optional worker leaves a new timestamp that stays current, a
successful remake can reread the source, and an unsuccessful remake preserves
the ordinary dependency error without causing a reread.
For the qualified inline refresh without a relevant time assumption, a trailing
file changed and then restored by the required worker uses its final timestamp
for the restart decision and ordinary goal visits.
A successful sole trailing worker can also leave a reread pending if the
required worker later restores the optional timestamp. In the selected mixed
layout with an earlier optional failure, ordinary dependents instead see the
restored final timestamp. Both layouts also cover a real failure from the final
declared required recipe under keep-going. The recipe diagnostic and cached
dependency failures remain available. Other failure shapes and completion
orders still need qualification.
The ordinary reread also covers an earlier unruled optional source or a direct
explicit declaration that stayed current. The held declaration includes a
recipe effect that would reveal any expansion. The corresponding assumed
refresh retains the tagged missing-rule
failure for dependents and can reread after the required worker restores the
optional file's timestamp.
When the trailing worker fails and its timestamp is restored, its cached
failure remains available to ordinary dependents. The required synthetic
failure still reports its missing rule and independent goals can proceed.
A successful declared required worker can supply a new physical clock to
the source decision before the sole tagged synthetic branch fails. The
held cases cover both reaping orders and a genuine required-worker failure.
A successfully reaped required worker can leave a reread pending when a
trailing optional worker later restores the required file’s timestamp.
The held cases retain the tagged missing-rule diagnostic and check the
final physical clock used by ordinary goals.
With an earlier blocked or absent optional read under keep-going, a
restored required timestamp can govern ordinary prerequisite freshness
and the set of newer prerequisites in the original pass.
A genuine declared required failure can also expose a rewritten clock
before restoration. The held reread cases retain the actual recipe
failure and any matching assumed branch diagnostic in order.
When both actual workers fail, the same observed restoration can produce
a reread in current and sole layouts. Ordinary dependents still see the
appropriate cached failures when the original pass proceeds. A failed
optional worker can also restore the successful required worker’s clock
and leave a reread pending in current and sole layouts. When a blocked or
absent earlier read keeps the original pass, ordinary freshness can use
the restored required clock while dependents still receive the optional
file’s recorded failure.
[Held remake campaign](../tools/remake_parallel.py) ·
[Structured remake models](../tests/debug-output/remake-cache-phase.toml)

The [composed validation from PR #374](https://github.com/jeffdasilva/rmake/pull/374)
and [grouped double-colon database models](../tools/database_grouped_double_output.py)
record secondary prerequisites, stems, branch ownership, physical timestamps,
query paths and repeated grouped owners.

In a grouped double-colon chain, a named assignment reads the head of the
named member in both serial and [parallel builds](../tests/cases/parallel-double-head-sibling/Makefile).
During makefile remakes, this also covers a named read from a
[physical include](../tests/cases/remake-double-head-include/Makefile)
or a [child export](../tests/cases/remake-double-head-environment/Makefile).
Each prerequisite inherits the branch that drives its recipe. A [later branch](../tests/cases/grouped-double-head-prepared-write/Makefile)
can therefore pick up a change to the head made during its own prerequisite
visit. The database shows the updated declaration alongside each branch's
own automatic values. Recipe expansion and both forms of secondary expansion
use the same definition order for automatic variables, preserving lookup
counts when those names collide with target-specific variables.
[Target scopes](target-scopes.md) · [Database tests](../crates/rmake/tests/build.rs)

Startup jobserver tests distinguish malformed authentication from closed
descriptors and unavailable FIFOs. Authentication added while reading remains
in recursive metadata and preserves an adopted pipe.

## Diagnostics and locales

**What remains**

Complete debug, trace, directory and database behavior across asynchronous work,
implicit search, default Makefile discovery, recursive builds, restarts and live
option changes. Qualify deterministic ordering and statistics, and use specific
relationship validators for inherently variable process or time fields.

The database now records accepted implicit rules before a recipe enables
`-p`, including earlier goals that selected a rule. A small case such as
`%.out: ; @$(eval MAKEFLAGS += -p):` can check this behavior. Other late-print
cases still differ. A serial two-rule implicit chain with one immediate
stem-derived prerequisite per rule retains the attached child's lookup
history in the startup and late-print cases. A serial parent rule with one
stem-derived child and multiple literal inputs also preserves the child's
search and attachment history. The mixed prerequisites can include order-only
inputs in both startup and late-print modes. The lookup history also survives a
parallel build with a separate running recipe and no directory search. An implicit
group records its ordinary inferred child's history with one stem-derived
input, including when other normal or order-only inputs accompany that child.
Ordinary global `VPATH` and selective `vpath` searches preserve that lookup
history, including when the input is found locally or no selective search
applies. Two-slot builds retain those counts for grouped and ungrouped rules
while a separate recipe is waiting.
Serial local rules with several stem-derived children also retain attachment
and lookup history when literal prerequisites are present, including tested
order-only inputs. For a local implicit child, the lookup history follows
the resolved prerequisite list, including empty lists and words supplied by
secondary expansion. An existing file-table entry can come from a variable
declaration or an earlier prerequisite. The enclosing rule records each
nested edge once. With startup or late `-p`, eight additional full database
comparisons matched both pinned GNU runs in debug and release, and ten prior
matches were preserved. The first observation of a local ruleless input
also preserves the visit-order distinction in its intermediate marker.
[Mixed implicit prerequisites](https://github.com/jeffdasilva/rmake/pull/1356)

A local grouped intermediate records the resolved inputs once, including
order-only prerequisites and nested children. Its peer records account for
the selected stem and patterns. If a later input rejects the parent rule,
the database can still show those peers as targets and a previously named
child as intermediate. A [subsequent peer goal](../crates/rmake/tests/build.rs)
can run its recipe after the fallback parent finishes.

The peer retains the policy selected by its own pattern, including
`.PRECIOUS` and `.NOTINTERMEDIATE`. An implicit group can update a named
secondary peer before its first independent visit. The database keeps
the peer's initial intermediate marker in that case. On a missing
read-time file, a later pattern's `.NOTINTERMEDIATE` marker can coexist
with the earlier global `.SECONDARY` marker.

A serial local implicit parent observes the completed intermediate's
timestamp before cleanup, including grouped rules and rules with multiple
inputs. A query records the selected group and revisits deferred
intermediates when their parent is stale. This lets a grouped peer
[expand its own prerequisites](../tests/cases/intermediate-query-peer/Makefile)
even after an input answers the query. Unless [keep-going](../tests/cases/intermediate-query-keep/Makefile)
is in effect, the first such input ends inspection of that member.
The second pass still reaches a later intermediate, skipping
[ordinary siblings and barriers](../tests/cases/intermediate-query-tail-gap/Makefile).
A missing input on that intermediate can turn an earlier query verdict
into a [hard error](../tests/cases/intermediate-query-tail-required/Makefile).
With a verdict already pending, the pass stops at the first settled
intermediate. The [build checks](../crates/rmake/tests/build.rs) cover
current parents, existing intermediates, query status and peer markers.

With `-qk`, a missing prerequisite can leave independent deferred work
for a stale parent. The later intermediate can run a
[recursive line](../tests/cases/intermediate-query-error-recursive/Makefile)
or report [another missing input](../tests/cases/intermediate-query-error-diagnostics/Makefile).
Without keep-going, the first failed deferred update ends the pass.
This preserves [exit status 2](../tests/cases/intermediate-query-error-status/Makefile)
when a later recursive line would have returned 1. A fatal expansion
stops the pass in either mode.

With two jobs, a stale parent can start its named intermediate while
[another prerequisite is running](../tests/cases/intermediate-parallel-overlap/Makefile).
The running job's initial timestamp matters for normal inputs. An
order-only input cannot force that update. If the named file has no rule,
the stop can include the [waiting notice](../tests/cases/intermediate-parallel-dispatch/Makefile).
A suspended query holds its provisional answer until its prerequisites
settle. The [deferred update pass](../tests/cases/intermediate-parallel-barrier/Makefile)
also respects a `.WAIT` barrier in declaration order when the earlier
inspection did not start a job. A
[completed assumed-old input](../tests/cases/intermediate-parallel-assumed/Makefile)
does not delay work on its side of the barrier. With `-k`, a
[failed worker](../tests/cases/intermediate-parallel-keep/Makefile) still
allows independent named intermediates to run after the barrier.
A [resumed inspection](../tests/cases/intermediate-parallel-inspection/Makefile)
keeps its declaration position when deciding which query input runs first.

For a local serial build, a consumer tests each prerequisite's age when it
visits that prerequisite. A later order-only peer can rebuild the same file
through an implicit group. The earlier rebuild decision still stands, while
`$?` and verbose reporting can see the updated timestamp. A newly created
file can also appear in `$?` when the recipe gives it an older timestamp.
The [serial visit tests](../crates/rmake/tests/build.rs) cover these cases
and the verbose visits to a shared source that becomes an intermediate.

With ordinary serial `VPATH` or selective `vpath`, mixed implicit rules
retain their children's lookup history and completed recipe timestamps.
When two siblings share a searched input, the first visit checks its physical
timestamp before treating it as a missing intermediate. This lets a stale
sibling rebuild. If a later implicit rule enters the original name again,
a search that reaches the same file merges the new entry and observes the
current timestamp. The [regression cases](../crates/rmake/tests/build.rs)
cover a second search directory, a declared input and startup or late `-p`.
If an intervening recipe creates a local file or an earlier search result,
the next matching implicit rule can select it. Completed rules still name
the input they used. This applies to ordinary ungrouped rules with repeated
inputs, normal and order-only prerequisites, and inputs previously consumed
by different rules. A rejected candidate leaves the prior bindings intact.
An explicit prerequisite stays bound to its original file, including when
the rule is waiting on another prerequisite. Grouped recipes and queued
double-colon branches keep their declared inputs too. A literal input on an
implicit rule makes a recursively inferred child explicit. For an existing
input, a later rule can still mark the file intermediate.
Later implicit rules can search again for a literal filename or a stem-derived
name, including a plain relative directory restored from the target.
An output directory in `GPATH` leaves a tentative input eligible for
another lookup. If the input itself moved permanently, a later implicit
rule can reuse its original spelling. Only an accepted search releases
that spelling. Prior prerequisites keep the file they selected, including
repeated occurrences on an active parent. Alias chains and detached
command-line goals keep their existing identities.
The [search tests](../crates/rmake/tests/build.rs) check recorded names,
recipe arguments and rebuild decisions with and without database printing.
In a serial build, the selected owner of a grouped pattern rule searches
once for the whole group. A child can select a new file without changing
the parent's earlier occurrences. When the parent resumes, `$<`, `$^` and
`$+` still refer to the files it selected, including repeated inputs.
An accepted implicit rule can search again for a name produced by
secondary expansion. A rejected candidate leaves the earlier binding
alone. An explicit rule can also contribute an input during secondary
expansion. Keep those occurrences on the file they selected, including
ones on an active grouped owner. If `GPATH` made that name permanent, a
new deferred occurrence can reuse the original spelling.

On an explicit rule, secondary expansion enters a new tentative name
before directory search chooses its file. A sibling that runs before
the first visit can create the local file or an earlier `VPATH` match.
A later sibling cannot change that choice. Immediate occurrences that
already selected a file retain it even when both inputs use the same
spelling. If both searches select the original file, the records merge.

An unvisited inferred intermediate and its input keep their lookup history
when `-W` has already entered either name with an invocation-only logical age.
Serial `--shuffle=reverse` with one `-W` operand also retains this history
when ordinary directory search supplies a physically present stem input.
A two-rule chain of single stem inputs retains its history for an absent
`-W` leaf when each rule is the sole candidate for its target.
When an inferred parent consumes a completed local intermediate in reverse
order, the database retains its recipe timestamp even when its leaf has a
published `-W` age. An assumption on the intermediate keeps its logical age.
Later consumers use the settled intermediate's first observed clock for
`$?`. The assumed-new leaf can still make a later target stale. This also
covers plain local parallel builds with built-in rules disabled. Reverse
implicit search refreshes the directory name when the rule reuses a known
target, leaving its entries unread until a later lookup needs them.
With keep-going, a failed later recipe publishes the local output clock
when its parent resumes. In the parallel cases, this sample can record a
missing file before another prerequisite recreates it. During a parallel
stop and drain, the ordinary parent remains pending while the failed child
and any companion are reaped.
The stop path also retains the separate states of completed, waiting and
unvisited double-colon branches. A direct parallel goal waiting for a shared
intermediate rechecks the assumed input after the intermediate completes.
The goal still uses the intermediate's recorded timestamp for `$?`.

When a parallel goal starts the first recipe of a double-colon rule,
another command-line occurrence can reach that name during the same
scan. The first goal keeps credit for commands in the remaining
declarations. A later consumer of an explicitly named prerequisite can
use the completed first branch. A stem-only lookup with no previous prerequisite mention
can instead re-enter the chain. The [parallel build tests](../crates/rmake/tests/build.rs)
hold the first recipe until a separate goal releases it, then compare
recipe order and the summaries for repeated goals. A requested file
can still undergo intermediate inspection and remains protected from
cleanup.

A [worker held between goal visits](../tests/cases/rule-double-held-failure/Makefile)
can finish just before the repeated goal resumes the chain. The repeat
still reports the first declaration, including when it starts a
[generated prerequisite](../tests/cases/rule-double-held-generated/Makefile)
or a [failing archive recipe](../tests/cases/rule-double-held-permanent/Makefile).
The [Linux helper](../tests/cases/rule-double-held-failure/wait-head.sh)
checks for the worker's exit before the next visit. A failed first
declaration still [suppresses the summary](../tests/cases/rule-double-held-failed-head/Makefile).

A repeated goal can find the first archive recipe complete before the
original goal resumes the remaining declarations. A permanent search
then supplies the next recipe's `$@` and the name in both diagnostics for
a [missing input](../tests/cases/rule-double-held-permanent-missing/Makefile).
If the [worker is still running](../tests/cases/rule-double-held-permanent-running/Makefile)
or the [repeat comes earlier](../tests/cases/rule-double-held-permanent-earlier/Makefile),
the next recipe expands the original target name.

A repeat can also find the completed file under a name already mentioned
as an [ordinary](../tests/cases/rule-double-held-input-record/Makefile) or
[order-only](../tests/cases/rule-double-held-input-order/Makefile) prerequisite.
If that input has not been visited, it takes over without running the later
declarations. A [VPATH search](../tests/cases/rule-double-held-input-vpath-record/Makefile)
can therefore skip a missing prerequisite as well. A destination with
[its own single-colon rule](../tests/cases/rule-double-held-input-explicit/Makefile)
still reports the conflicting rename.

After the input takes over, the repeated goal reports the archive before
an earlier client resumes its [link command](../tests/cases/rule-double-merged-report-link/Makefile)
or [reports a current file](../tests/cases/rule-double-merged-report-vpath/Makefile).
This also applies if the [client started the archive recipe](../tests/cases/rule-double-merged-report-client/Makefile).
A [member reported earlier](../tests/cases/rule-double-merged-report-member/Makefile)
keeps its original position.

A consumer can also reach that completed recipe before the original goal
resumes the chain. It can [use an unvisited input](../tests/cases/rule-double-held-consumer-record/Makefile)
or [stay current](../tests/cases/rule-double-held-consumer-vpath/Makefile)
without starting a later declaration. A new [permanent name](../tests/cases/rule-double-held-consumer-permanent/Makefile)
applies to the next declaration even when the consumer visits first.
A [conflicting rule](../tests/cases/rule-double-held-consumer-explicit/Makefile)
still stops the rename.

If the repeat reports a merged input, each further request in the same
pass also reports before the waiting [link command](../tests/cases/rule-double-input-repeats-link/Makefile)
or [current client](../tests/cases/rule-double-input-repeats-vpath/Makefile).
This includes a [client that started the recipe](../tests/cases/rule-double-input-repeats-owner/Makefile).
If the consumer performed the merge, [its earlier summary](../tests/cases/rule-double-input-repeats-current/Makefile)
keeps its position.

When the shared intermediate is already visible while its recipe runs,
the waiting goal rechecks the physical input as well. An input newer than
the goal can force a rebuild even if the recipe left the intermediate at
the same time as the goal. A grouped goal checks the other outputs in
reverse declaration order until it finds a missing file. The oldest
observed output sets the comparison time. When the group stays current,
each peer keeps its own timestamp and earlier wait in the database.
The [parallel build tests](../crates/rmake/tests/build.rs) cover older,
equal and newer inputs, missing peers and a following order-only prerequisite.
The same comparison applies to one shared intermediate among plain literal
inputs. Repeated prerequisites retain their original order for `$+`.
If a later prerequisite reaps the worker during the first scan, the grouped
goal compares the peer when it resumes. An unread peer has no effect on
the provisional comparison.

Several `-W` operands can name the shared input, the owner, one of the
peers or an unrelated file. Each comparison uses the assumption for that
file. Even a logically newest owner can have an older or missing peer.
After a successful ordinary group recipe, a later consumer observes the
peer's physical timestamp. The [group tests](../crates/rmake/tests/build.rs)
cover serial and parallel execution with explicit and implicit rules.

When a shared intermediate is initially missing, the parent drops the
provisional stale verdict once the completed intermediate and its existing
input are current against the effective target clock. Both builds matched both
GNU runs completely in 17 repaired held cases. Ten more matched status,
stderr, filesystem effects and stdout outside the existing directory
summaries. All 102 held controls preserved prior results.
[Completed intermediate timestamps](https://github.com/jeffdasilva/rmake/pull/1354)

Ordinary and grouped implicit goals yield to the command-line goal scan
when a pending normal prerequisite finishes during the current scan on the
assumed-new input path. The earlier goal can then dispatch first. In a
parallel local build with built-in rules disabled, a successful goal that
finishes during the failure drain keeps its timestamp unchecked. An earlier
goal visit or a later consumer under `-k` can still observe the timestamp.
Both builds matched the full database, wait advisory, status and filesystem
effects in 190 controlled cases. Unheld completion order can vary.
[Grouped launch order](https://github.com/jeffdasilva/rmake/pull/1357)

In an ordinary serial build, the database retains the completed local
intermediate's timestamp after cleanup. This includes an implicit group whose
directory search found the intermediate's input through `VPATH` or `vpath`.
When each rule in a two-step search has one immediate input, either input
can be a literal or a stem substitution. Installing the child records its
input lookup even when a prior declaration or visit already entered the
file. An existing ruleless file named by `.NOTINTERMEDIATE` keeps that
designation without acquiring a secondary marker.
A file named by `.SECONDARY` keeps its intermediate marker if it was
absent at the first observation. A local implicit parent can then record
the completed file's timestamp even though that marker remains set.
In ordinary serial and parallel builds, a failed implicit group leaves its
waiting parent unupdated when traversal stops. With keep-going, an ordinary
parent records the failure and observes the recipe owner's timestamp. Keep the
original goal order when reporting a discrepancy, since earlier goals can
contribute to the lookup counters. The database cases also cover ordinary
touch timestamps and when a later prerequisite observes a forced recipe's
physical timestamp after an earlier failure.

GNU Make 4.4.1 can remove a preexisting local input named by `-o`. Startup
publishes a successful old-file record in `src/main.c`. The implicit
candidate scan in `src/implicit.c` can mark a non-explicit prerequisite
intermediate before checking whether the candidate applies. Cleanup in
`src/file.c` uses that intermediate flag and the successful update status.
Two GNU runs in disposable fixtures removed `sample.in` after rejecting a
candidate that mentioned it, including when the winning rule used only
`sample.ok` and when no rule succeeded. Named `.PRECIOUS`, `.SECONDARY` and
`.NOTINTERMEDIATE` entries, as well as an explicit prerequisite mention,
protect the local input. The searched
`lib/sample.in` copy survived. For a visited intermediate, `check_dep` in
`src/remake.c` can still search for an implicit recipe for the old file. The
disposable controls also observed secondary expansion and updates of
prerequisites discovered by that search. rmake preserves the preexisting
input. Cases with different filesystem effects remain outside the exact
compatibility coverage.

The native AArch64 glibc gate covers three C and C.UTF-8 locale cases and the
startup debug-option and directory-error diagnostics in C and a pinned French
locale. It runs the startup usage and getopt models on both build profiles
using the same locale data. It also checks selected filesystem and build
diagnostics in C, French, German and Japanese on both builds, including raw
paths and warning order. The hosted job for PR #1062 matched two GNU Make
4.4.1 runs on 48 selected localized build diagnostics in each default build.
The reports cover blocked goals in C and French, repeated suffix warnings
in C and German, and case matching in a private Turkish locale generated
from signed Ubuntu inputs. Under Turkish `LC_CTYPE`, uppercase `I` in
`--debug=I,n` and uppercase `IDENTITY` in `--shuffle=IDENTITY` each returned
status 2. Lowercase operands in Turkish and uppercase operands under
`LC_CTYPE=C` succeeded.
[Native AArch64 diagnostics run](https://github.com/jeffdasilva/rmake/actions/runs/46861484359/job/143391638934)

The hosted job for PR #1071 compares two raw trace fixtures in C and
French on both AArch64 builds. All 24 retained observations matched,
including raw filename bytes, fixed timestamps and the file written by
the recipe. The French trace text is localized and the child output that
resembles a trace line keeps its original bytes.
[Native AArch64 trace run](https://github.com/jeffdasilva/rmake/actions/runs/46868069426/job/143414611216)

The signed dynamic musl job for PR #1233 matched both GNU runs across nine
C-locale trace observations. Direct and target-synchronized output retained
the raw `FF` target byte. The changed-prerequisite case reported the newer
input once, with matching streams, status and complete filesystem.
[Dynamic musl trace job](https://github.com/jeffdasilva/rmake/actions/runs/47598923231/job/145922383933)

The AArch64 debug and release builds matched both GNU observations for two
localized recipe-signal diagnostics. All 12 raw observations retain the
French signal name in ISO-8859-1 and the adjacent diagnostic text in its
original encoding. The serial case reports the recipe failure. The parallel
pipe case reports the ignored signal and exits successfully.
[Native AArch64 recipe-signal job](https://github.com/jeffdasilva/rmake/actions/runs/47501575812/job/145616574088)

The AArch64 glibc debug and release builds matched both GNU observations
for seven directory-reporting cases. All 42 raw observations preserved
recursion depth, French line and target buffering, a live message-locale
change, and a private message domain with reordered placeholders.
[Native AArch64 directory framing job](https://github.com/jeffdasilva/rmake/actions/runs/47497679030/job/145604378066)

The signed x86-64 dynamic musl job for PR #1249 matched both GNU runs on the
C-locale directory frame cases for explicit `-w`, automatic `-C`, and
target-synchronized stderr. In the target-synchronized case, the payload
written to stderr appears between the directory lines on merged stdout.
All nine observations retained both streams and the complete filesystem.
[Dynamic musl directory framing job](https://github.com/jeffdasilva/rmake/actions/runs/47603692548/job/145937414097)

The x86-64 dynamic musl release build matched both GNU observations for
12 C-locale startup cases. The 36 raw observations include bundled Getopt
wording for short options and `POSIXLY_CORRECT`, the raw ambiguous token
and abbreviated missing operand, and assignments completed before an
option error. The successful end-marker control builds the goal `-z`.
[Native dynamic musl startup job](https://github.com/jeffdasilva/rmake/actions/runs/47498499901/job/145606954917)

The dynamic musl release matched both GNU observations for escaped leading
dots in wildcard patterns, including the ordinary wildcard and escaped
literal controls. A separate native report matched the mixed POSIX class
patterns in archive members and explicit rule prerequisites. Each job
retained all three raw observations with exact streams and filesystem.
[Dynamic musl escaped-dot job](https://github.com/jeffdasilva/rmake/actions/runs/47501846452/job/145617437319) ·
[Dynamic musl archive-class job](https://github.com/jeffdasilva/rmake/actions/runs/47502234736/job/145618604723)

The next dynamic musl wildcard report matched both GNU runs when a plain
character class is followed by an unclosed bracket. The three observations
also preserve the escaped and balanced controls and all nine filesystem entries.
[Dynamic musl compound wildcard job](https://github.com/jeffdasilva/rmake/actions/runs/47502906094/job/145620702262)

The hosted dynamic musl profile passed 39 ordinary cases and nine native
cases. Its private empty application-catalog directory matched the pinned
GNU reference's warning text in C and French. The native finalizer records
cover a clean recipe and an ordinary lexical recipe failure with status 2.
All 12 selected observations retain exact streams, scope markers and files.
[Dynamic musl warnings and finalizers job](https://github.com/jeffdasilva/rmake/actions/runs/47504046587/job/145624220257)

The signed dynamic musl job for PR #1148 also matched both GNU runs on the
undefined-variable warnings in `C` and `fr_FR.UTF-8`. Each of the six retained
observations emitted the C warning text with an empty private application
catalog directory.
[Dynamic musl warning job](https://github.com/jeffdasilva/rmake/actions/runs/47505517452/job/145628785374)

The native gate also exercises localized parser diagnostics, adopted
stdin cleanup, and temporary-file write errors on both builds.
Localized built-in arity reports preserve each evaluated argument effect before
the error and retain the original function name, argument count and location.
Adopted stdin cleanup reports the localized action and errno with the raw
source path, including reader failure and early help.
The localized file-size checks verify the stdin write failure before reader
startup, using the recorded temporary name, retained bytes, and file mode.
Recipe cleanup uses the localized unlink report when an owned changed
target cannot be removed. The NLS checks cover raw paths and retain the
recipe diagnostic, deletion announcement, and filesystem outcome in order.
Built-in recipe failures report the translated location label for numeric
exit and signal statuses, including ignored errors and parallel output.
Physical touch opens ordinary targets for reading and writing. The locale
checks retain the target's contents and timestamp after a denied open.
[Archive checks](nls-diagnostics.md#archive-members) cover localized touch
failures and malformed header fields during reading, secondary expansion,
goal lookup, recipe expansion and recursive make. They check raw archive
and member names and retain the live libc bytes on denied updates.
Interrupted intermediate cleanup localizes deletion and unlink failures while
preserving raw filename and system error bytes.
Diagnostic prefixes use the raw final component of `argv[0]`, with `make`
as the fallback for an empty invocation argument.
Native setup-name inference classifies basename bytes under the active C
locale, including letters in a single-byte locale.
A restart that cannot return to the original directory emits the localized
system warning and fatal message in order. It reports a failed unlink of
the owned stdin source before the jobserver token report and finalizers.
If the executable disappears during a remake, the
[localized restart checks](nls-diagnostics.md#directory-output) verify the
original invocation path and live libc error bytes after returning from `-C`.
They cover relative and absolute invocations with UTF-8 and Latin-1 errors.
The dynamic musl gate checks C.UTF-8 wildcard byte widths, a C raw-target
diagnostic beside a user warning, and ordinary inherited, private, and
pattern export scopes. It also checks recipe child environment assembly when
bare export enables a later target-local binding and an initially unselected
global stays absent. Both Make implementations use the same host Python
observer for the child environment and file effects. The hosted run for PR #1035
retained all six raw observations across these two cases.
[Dynamic musl export run](https://github.com/jeffdasilva/rmake/actions/runs/46842985391/job/143328035898)

The hosted job for PR #1067 passed 24 ordinary dynamic musl cases. Its
raw records cover named output mutex paths containing control bytes and
publication of the global ignore flag from an empty `.IGNORE` declaration
after reading the Makefile.
[Dynamic musl runtime flag run](https://github.com/jeffdasilva/rmake/actions/runs/46865070560/job/143404172695)

The hosted job for PR #1071 passed 26 ordinary dynamic musl cases.
The two generated-include cases retain secondary-expansion effects and
one command-line journal write per process image before and after the
restart. The six raw observations match the expected streams and files.
[Dynamic musl language restart run](https://github.com/jeffdasilva/rmake/actions/runs/46868069624/job/143414613161)

The hosted dynamic musl job for PR #1094 passed 29 ordinary cases and
retained raw observations for 10. The current, removed and stale late
phony include cases contributed nine observations. Both GNU runs and the
optimized build matched the expected streams, exit status and filesystem
effects. The snapshots retain paths, modes and bytes. Clock behavior is
checked through the recipe and file effects under fixture-set timestamps.
[Dynamic musl late phony include run](https://github.com/jeffdasilva/rmake/actions/runs/46896219228/job/143513213137)

The hosted dynamic musl job for PR #1106 passed 31 ordinary cases and retained
raw observations for 12. The two `HOME` preload cases contributed six matching
observations of both streams, exit status and the complete filesystem.
[Dynamic musl preload run](https://github.com/jeffdasilva/rmake/actions/runs/46918668164/job/143593675873)

The signed x86-64 dynamic musl job for PR #1239 retained the exact GNU
reference configure arguments and flags, private installation prefix, and
compiler wrapper digest. Verification reconstructed the wrapper from the
signed source and private loader path, and checked the reported include
directories against that installation.
[Dynamic musl reference provenance job](https://github.com/jeffdasilva/rmake/actions/runs/47600291896/job/145926700275)

Broader diagnostic producers, native and Guile callbacks, cache history,
resource failures and musl NLS remain open. See the
[native AArch64](../.github/workflows/native-aarch64.yml) and
[dynamic musl](../.github/workflows/native-musl.yml) workflows.

**Evidence**

- [Database output](database-output.md) records execution history, search aliases,
  table/string events and native numeric formatting.
- The `c6d1f6dc3` x86-64 glibc release matched both pinned GNU observations in
  four C-locale `--debug=v,m` cases. When all three default names exist,
  `GNUmakefile` wins. When just `makefile` and `Makefile` exist,
  `makefile` wins. With all
  defaults missing, optional remaking precedes the expected status 2
  when no goal was requested. With a `MAKEFILES` preload and a goal,
  optional remaking precedes the successful recipe. Streams and filesystem
  effects match in all twelve observations. The release SHA-256 is
  `5ec855b2eae062bd155088e3a58cdc91083c1fa0b9cfd109d840095812e7a07d`
  and the raw receipt SHA-256 is
  `5e270d50538fccbb33c533a70611360b78fd88d700d5ded13203056d06bfb8e2`.
  In GNU 4.4.1, the reader selects the first matching directory entry
  before opening it, so a dangling default does not trigger a lower-name retry.
- The signed AArch64 glibc job for PR #1224 matched both GNU runs in debug
  and release for those four default Makefile discovery cases. All 24
  observations retain the full streams, exit statuses and files. The chosen
  sources were `GNUmakefile`, `makefile`, no source and the `boot.mk` preload.
  [Native AArch64 discovery job](https://github.com/jeffdasilva/rmake/actions/runs/47597328131/job/145917271711)
- The signed x86-64 dynamic musl job for PR #1237 matched both GNU runs on
  the same four discovery cases. All 12 observations retained the expected
  chosen sources, streams, statuses and complete filesystem.
  [Dynamic musl discovery job](https://github.com/jeffdasilva/rmake/actions/runs/47599817272/job/145925209757)
- The signed AArch64 glibc job for PR #1244 retained 12 matching observations
  for default Makefile links in debug and release. A dangling `GNUmakefile`
  produced the source diagnostics and status 2. A resolving link kept the
  logical name `GNUmakefile` in `MAKEFILE_LIST` and selected its recipe.
  Both complete filesystem snapshots retained the original relative links.
  [Native AArch64 default Makefile link job](https://github.com/jeffdasilva/rmake/actions/runs/47601670146/job/145931056233)
- The signed x86-64 dynamic musl job for PR #1244 matched both GNU runs on
  the two relative-link cases. All six observations retained the same link
  targets, selected source name, raw streams, statuses and complete files.
  [Dynamic musl default Makefile link job](https://github.com/jeffdasilva/rmake/actions/runs/47601670052/job/145931055758)
- The signed AArch64 glibc job for PR #1229 matched both GNU runs in debug
  and release for the single commented version header on successful and
  failed startup database requests. All 12 observations preserved the
  complete filesystem and exact diagnostics. Verification checked all 24
  opening and closing clock fields against independently sampled bounds.
  [Native AArch64 startup database job](https://github.com/jeffdasilva/rmake/actions/runs/47598263067/job/145920299694)
- The signed x86-64 dynamic musl job for PR #1241 matched both GNU runs in
  the successful and failed startup database cases. The six observations
  retained the executable names, complete streams and filesystem, including
  the exact nanosecond timestamp of the fixed fixture file. The private
  musl clock witness independently bounded all 12 opening and closing
  database clock fields.
  [Dynamic musl startup database job](https://github.com/jeffdasilva/rmake/actions/runs/47600757846/job/145928186198)
- The signed native jobs for PR #1252 retained 27 matching database
  observations across AArch64 glibc debug and release and x86-64 dynamic
  musl release. The fixed case printed `.12345` for the physical inputs
  at `1600000000123450000` ns. The original startup header cases also
  matched, and independent libc samples bounded all 54 dump clocks.
  [Native AArch64 fixed clock job](https://github.com/jeffdasilva/rmake/actions/runs/47605236283/job/145942226959) ·
  [Dynamic musl fixed clock job](https://github.com/jeffdasilva/rmake/actions/runs/47605236259/job/145942226775)
- The hosted AArch64 glibc job for PR #1077 checked a late database dump
  that records the inferred prerequisites `alpha` and `atom` in that order.
  Both builds matched both GNU observations on exit status, stderr and the
  complete filesystem. After independently validating and replacing the
  opening and closing `ctime` fields, all 5,224 comparison bytes matched
  within each build.
  [Native AArch64 late database run](https://github.com/jeffdasilva/rmake/actions/runs/46874814005/job/143438099969)
- PR #1106 retained 30 observations for five late database cases across hosted
  AArch64 debug and release builds. Twenty-four cover absent and materialized
  intermediates with VPATH and local lookup. Within each build, both GNU runs
  and rmake matched the complete database streams after validation of the
  positioned clock and directory identity fields. Exit status, stderr,
  recorded file times and the complete filesystem also matched the models.
  [Native AArch64 intermediate history run](https://github.com/jeffdasilva/rmake/actions/runs/46918668078/job/143593672915)
- PR #1139 retained 60 native AArch64 database observations for ten cases in
  both builds. The complete streams matched within each build after checking
  the positioned clock and directory fields. The materialized VPATH
  intermediate retained its nanosecond clock, and ordered records preserved
  ordinary and order-only prerequisite roles.
  [Native AArch64 order-only history](https://github.com/jeffdasilva/rmake/actions/runs/47503476238/job/145622456645)
- PR #1151 matched 96 database observations across 16 native AArch64 cases
  in debug and release. Twelve cover regular and linked VPATH inputs under
  `-L`, including the clocks of the symlink, its payload and the
  materialized intermediate.
  [Native AArch64 VPATH symlink clocks](https://github.com/jeffdasilva/rmake/actions/runs/47506618244/job/145632234481)
- PR #1153 matched 108 database observations across 18 native AArch64 cases
  in debug and release. Twelve cover unrelated `-W` and `-o` operands. The
  database reports their assigned ages while the operands remain absent
  from the filesystem.
  [Native AArch64 unrelated assumed ages](https://github.com/jeffdasilva/rmake/actions/runs/47507049964/job/145633635836)
- PR #1156 matched 126 database observations across 21 native AArch64 cases
  in debug and release. Twelve cover an assumed-old VPATH seed with missing
  and materialized intermediates, and six cover the assumed-new control.
  The assumed-old seed retains its implicit-search and secondary flags and
  its physical timestamp.
  [Native AArch64 searched assumed ages](https://github.com/jeffdasilva/rmake/actions/runs/47507937034/job/145636395931)
- The signed AArch64 job for PR #1159 at `defbd02ab` matched 150
  database observations across 25 cases in debug and release. The 24
  focused observations cover two identity-shuffle cases and two ordinary
  VPATH cases with the seed in the first or second search directory.
  Both GNU runs and rmake matched the complete database, prerequisite
  roles, exit status, stderr, fixed file clocks and filesystem effects.
  [Native AArch64 identity shuffle and multiple VPATH roots](https://github.com/jeffdasilva/rmake/actions/runs/47509022630/job/145639758124)
- The signed AArch64 job for the repaired PR #1164 at `87f4f49b4`
  matched 180 database observations across 30 cases in debug and release.
  Twelve cover absolute VPATH at startup and an assumed-old seed found
  in the second root. Eighteen cover the inherited trailing-slash,
  nested and dot-prefixed relative spellings. In each hosted workspace,
  the complete database matched both GNU runs in row order after
  independent verification of the opening and closing clocks and the
  directory identities. The raw results also match the expected exit
  status, stderr, file timestamps and filesystem effects.
  [Native AArch64 relative and absolute VPATH](https://github.com/jeffdasilva/rmake/actions/runs/47511114748/job/145646359539)
- Eight local randomized workspaces exercised all four absolute VPATH
  cases with the debug build, for 32 case comparisons and 96 observations.
  Three cases displayed their prerequisite rows in two orders across
  workspaces. Each complete database matched both GNU observations in
  the order printed within its own workspace.
- The signed AArch64 job for PR #1169 at `470c6a08e` matched 210
  database observations across 35 cases in debug and release. Twelve
  cover reverse shuffle with an absent intermediate and with a
  materialized order-only intermediate. The materialized case ran the
  order-only recipe before the normal prerequisite recipe and retained
  `demo.aux | demo.mid` in the database, along with the fixed nanosecond
  timestamp of `source/demo.mid`. Both GNU runs and rmake matched the
  complete database, recipe trace, exit status, stderr, directory
  identities and filesystem effects within each build.
  [Native AArch64 reverse-shuffle VPATH history](https://github.com/jeffdasilva/rmake/actions/runs/47511705732/job/145648247888)
- The signed AArch64 job for PR #1171 at `8b04af338` matched 222
  database observations across 37 cases in debug and release. Twelve cover two
  directory-qualified implicit chains. Inherited prefix selection preserved
  `build/demo` as the stem, while an explicit prefix selected `demo`. Both
  GNU runs and rmake matched the ordered file and prerequisite rows, recipe
  effects, four directory identities and fixed file timestamps.
  [Native AArch64 directory-qualified VPATH](https://github.com/jeffdasilva/rmake/actions/runs/47512158443/job/145649708204)
- The signed AArch64 job for PR #1175 at `95f0b941e` matched 240
  database observations across 40 cases in debug and release. Eighteen
  cover inherited normal siblings, explicit mixed siblings with order-only
  prerequisites, and the explicit late singleton control. The complete
  database rows, recipe order, directory identities and fixed file clocks
  matched in both builds, alongside the authored filesystem effects.
  [Native AArch64 directory-qualified sibling history](https://github.com/jeffdasilva/rmake/actions/runs/47513516112/job/145653881718)
- The signed AArch64 job for PR #1189 at `ed685c9c6` passed 49 database
  cases in each build. Six focused observations checked the fixed-seed
  sibling case, including declaration order, recipe effects and independent
  file clocks. Six implicit `.WAIT` observations matched the full debug
  stream. The pattern-rule label retained the barrier, and the prerequisite
  messages named the literal file.
  [Native AArch64 fixed-seed and implicit wait diagnostics](https://github.com/jeffdasilva/rmake/actions/runs/47518530514/job/145669412955)
- The signed AArch64 job for PR #1195 at `34c252fd2` passed 50
  database cases in each build. In six focused observations, seed `12345`
  resolved all three siblings through the second VPATH root. Both GNU runs
  and rmake matched the complete database, automatic variables, recipe
  order and input clocks. The database recorded all three directory rows
  and 94 string-cache lookups with a 73% hit rate.
  [Native AArch64 fixed-seed search across two VPATH roots](https://github.com/jeffdasilva/rmake/actions/runs/47521189064/job/145677701691)
- The pinned x86-64 glibc release at `8226b586e` matched both GNU runs for
  two additional seeds in the one-root sibling case. Seed `256` ran
  `tail`, `mid`, then `aux`. Seed `257` kept the declaration order.
  The complete database rows, automatic variables, recipe effects and file
  clocks matched in both cases.
  [Compared revision](https://github.com/jeffdasilva/rmake/commit/8226b586ef1f25e23073758a1ad6509bfbc1aca0)
- [Structured debug output](debug-output.md),
  [implicit traversal](../tests/debug-traversal/README.md),
  [verbose decisions](../tests/debug-verbose/README.md) and the
  [child-reap regression](../tests/debug-reap-race/README.md). These include
  `.DEFAULT` selection, grouped freshness, question mode and cached visits after
  a child is reaped. The [old-file comparisons](debug-output.md#trace-a-header-skipped-with--o)
  check verbose visits to a non-UTF-8 dependency in an included compiler
  dependency file, including a parallel build and live flag changes.
  [Assumed-old intermediates](assumed-files.md#inspect-an-assumed-old-intermediate)
  have separate checks for stale objects, resumed source updates and query
  status. The [phony input cases](../tests/debug-output/README.md) also
  check direct and repeated visits under `-o` and `-W`, including a
  secondary named as a goal. [Forced phony updates](assumed-files.md#preserve-a-phony-headers-what-if-age)
  cover `-B -W` age reports, changed input lists, equal what-if clocks
  and recursive lines after a query verdict. [Queries about newer
  intermediates](assumed-files.md#query-a-newer-what-if-intermediate)
  check when a regular `-W` input stops a later submake, including
  keep-going and `.WAIT` controls. Serial debug cases also check the
  cached query verdict and separate timestamp comparisons for repeated
  inputs after a recursive command. Preexisting intermediate cleanup
  remains open.
- [Actual-child JOBS output](job-debug.md) validates live identity, ordering and
  token relationships. Broader scope, transport and lifecycle combinations remain
  part of the open work above.
- [Trace output](trace.md), [undefined-variable warnings](undefined-warnings.md)
  and [directory reporting](directory-reporting.md).
- [Startup locale selection](startup-locale.md),
  [wildcard collation](locale-collation.md),
  [localized diagnostics](nls-diagnostics.md),
  [release catalog coverage](../tests/catalog-coverage/README.md) and
  [startup usage output](startup-usage.md).

## Linux resources and output ownership

**What remains**

Extend descriptor, file-size and process-resource testing across directory and
stdio profiles, fatal parent exits and shared-token recovery. Parent fatal token
loss remains open. Broader reader-output combinations must preserve output that
was already emitted before a temporary-file failure and any later retry.

FIFO and named output mutex publication preserve relative path bytes. Current
output tests cover recursive directory changes, selected temporary-file failures,
and line/target synchronization. Further combinations remain required.

**Evidence**

- The signed x86-64 development job for PR #1235 retained two GNU
  shutdown timeouts during the cancellation self-test. Both failing
  observations were the second GNU samples in file-write `SIGXFSZ` cases.
  The first samples exited by the expected signal. The controller now
  records the host core policy because Linux pipe collectors can run
  during fatal-signal shutdown.
  [Hosted development job](https://github.com/jeffdasilva/rmake/actions/runs/47599248935/job/145923409487) ·
  [Cancellation controller](runtime-cancellation.md)
- The optimized regression job for PR #1235 reached its 90-minute job limit
  after the GNU graph-progress self-test passed all 720 observations. The
  release comparison had run for 29 seconds when GitHub canceled it. That
  comparison took 76 and 85 seconds in two successful earlier jobs. The
  optimized job now has 120 minutes for the same gates and per-case limits.
  [Canceled optimized job](https://github.com/jeffdasilva/rmake/actions/runs/47599248935/job/145923409445) ·
  [Successful comparison on #1228](https://github.com/jeffdasilva/rmake/actions/runs/47598147491/job/145919916982)
- The signed AArch64 glibc job for PR #1253 used a piped host collector
  with the one-byte child limit. All 12 GNU and rmake observations
  returned the expected `SIGXFSZ` wait status with no execution bound,
  survivors or unexpected file effects. The reports retain the exact
  stream bytes in each buffering mode and the expected FIFO type and mode.
  [Native AArch64 file-write interruption job](https://github.com/jeffdasilva/rmake/actions/runs/47605713112/job/145943708804)
- The signed AArch64 job for PR #1255 again matched 12 cancellation
  observations. The artifact contains six cancellation reports, one
  for each build and buffering mode. Restricting the upload to those
  reports removed the duplicate executable copies.
  [Native AArch64 report-only upload](https://github.com/jeffdasilva/rmake/actions/runs/47606428682/job/145945957204)
- A failed reader temporary spool retains one retry for the next built-in
  output. Direct reader info already emitted stays in order. A warning or
  fatal diagnostic pending during another creation failure is replaced by
  the suppression message. Fatal status and the separate post-read replay
  remain observable.
  [Reader spool fixture](../tests/cases/output-sync-reader-spool-retry/case.toml)
- [Output spool pressure](../tests/resource-fd-spool/README.md),
  [compact pipe pressure](../tests/resource-fd-pipe/README.md),
  [FIFO pressure and protected-directory failures](../tests/resource-fd-fifo/README.md)
  and [overlapping recipe descriptors](../tests/resource-fd-parallel/README.md).
- The signed AArch64 glibc job for PR #1223 matched both GNU runs in debug
  and release for the roomy, split and shared output spool cases. All 18
  observations retained the exact streams and files. The descriptor witness
  distinguished separate regular files at six descriptors and a shared
  regular file at five, where stdout and stderr writes stayed in order.
  [Native AArch64 output spool job](https://github.com/jeffdasilva/rmake/actions/runs/47597048178/job/145916372109)
- The signed dynamic musl job for PR #1340 matched both GNU runs on four
  spool cases and four compact pipe cases. The spool cases covered split
  descriptors at limit 8, a shared descriptor at limit 7, and launch
  failure one descriptor below each boundary. The pipe cases covered an
  owned pipe at limit 7, recursion at limits 7 and 8, and return of the
  borrowed token after self-exec at limit 8. The job retained all 24
  status, stream, process-bound and fixture observations.
  [Dynamic musl spool and pipe job](https://github.com/jeffdasilva/rmake/actions/runs/49282656310/job/151629195177) ·
  [Signed checkout](https://github.com/jeffdasilva/rmake/commit/67e91d4c10be58808a7e72c646efe81b6ccefac7)
- [Jobserver token release](../tests/jobserver-release/README.md) includes a
  held implicit recipe while the parent reports a shell configuration error.
  The word and wordlist index, built-in arity, and intcmp number cases
  record the paid slot through the fatal wait and the returned byte after the
  worker ends on a borrowed pipe or FIFO. Index errors in the recipe body
  check the before-reservation boundary.
- [Private wake slots](../tests/jobserver-wake-slots/README.md) and
  [owned/borrowed pipe flags](../tests/jobserver-read-flags/README.md).
- [Stdin file-size limits](../tests/resource-file-size/README.md) and
  [stdout file-size limits](../tests/stdout-file-size/README.md).
- The signed dynamic musl job for PR #1341 matched both GNU runs across
  six capped-stdout cases. With a zero-byte cap, help and version exited
  with status 1 and the `File too large` diagnostic detail. The child-only
  write kept status 0, synchronized replay kept the exact stream bytes,
  and the native witness saw the shared stdout error before close and
  the closed descriptor at finalization. The job retained all 18 raw
  status, stream, process-bound and fixture observations.
  [Dynamic musl capped-stdout job](https://github.com/jeffdasilva/rmake/actions/runs/49283986139/job/151633736728) ·
  [Signed checkout](https://github.com/jeffdasilva/rmake/commit/f96903c4e373abb5bd743c17224ee55579cba4ab)
- The signed dynamic musl job for PR #1348 matched both GNU runs across
  five stdin file-size cases and six FIFO descriptor-pressure cases. With a
  128-byte cap, 1,024 input bytes were published, the goal ran, and the
  temporary source was deleted. With 1,025 input bytes, `fwrite` failed
  and the unpublished mode-0600 source retained exactly 128 bytes. The FIFO
  cases checked owned launch at limits six and seven, recursive FIFO
  identity, the borrowed token after failed and successful launches, and
  preservation of an inherited user descriptor. All 33 new observations
  matched the exact streams, status, process bounds and fixture files. The
  same checkout retained 42 matching spool, pipe and capped-stdout controls.
  [Dynamic musl stdin and FIFO job](https://github.com/jeffdasilva/rmake/actions/runs/49293615050/job/151667144303) ·
  [Signed checkout](https://github.com/jeffdasilva/rmake/commit/a80e16fb746321669ffed1feca613a32d108d83c)
- The signed x86-64 dynamic musl job for PR #1352 matched both GNU runs
  across six overlapping-recipe models. Ten workers overlapped at the
  eight-descriptor limit under both pipe and FIFO jobservers. All 18
  authenticated observations retained the expected ready and done records,
  streams, status, final files and process cleanup.
  [Dynamic musl recipe overlap job](https://github.com/jeffdasilva/rmake/actions/runs/49297252315/job/151679831540) ·
  [Signed checkout](https://github.com/jeffdasilva/rmake/commit/3cd168380f082d32819af908cffca8efe30c5300)

## Native modules and Guile

**What remains**

Extend native setup, callbacks, shutdown, source restarts and standard-stream
handling across startup phases, profiles and resource failures. Preserve
registration, allocator and callback ownership through those combinations.
When a remake pass returns a query verdict, unloaded modules stay closed.
The [native lifecycle gate](native-modules.md#remaking-and-finalization)
checks ordinary, query, dry-run and touch goals after source remakes. Its
serial, FIFO and pipe cases distinguish a query on the ordinary goal from
the remake verdict. After a successful unchanged remake, modules with
admitted read records reload in read order. A failed optional recipe or a
missing optional rule leaves them closed. Terminal load diagnostics in the
reader keep their original error text and give existing finalizers the
selected file and active lexical scope. A fatal zero or negative index in the
word function keeps the diagnostic definition location and gives finalizers
the active caller’s location and scope. Built-in arity failures preserve
the same distinction after eager and call arguments have expanded, or
before a direct lazy call expands any argument. A registered native
function’s minimum-arity error also retains the caller, preserving its
existing eager, raw, or call argument behavior.
GNU Make remains an external test reference and cannot serve as a runtime
implementation fallback.

The hosted AArch64 glibc job for PR #1006 matched two GNU runs for eight selected
marker-only lifecycle models in each build. The hosted x86-64 dynamic musl job
for PR #1009 matched four marker-only reload models and two setup controls in
the optimized build.
[AArch64 glibc run](https://github.com/jeffdasilva/rmake/actions/runs/46014378962/job/140557643523) ·
[Dynamic musl run](https://github.com/jeffdasilva/rmake/actions/runs/46017304171/job/140567601576)

The hosted dynamic musl build also matched both GNU observations when a
native callback returned byte `FF` in the C locale. The retained observations
include the callback output, `.LOADED`, and the ordered marker file.
[Dynamic musl raw callback run](https://github.com/jeffdasilva/rmake/actions/runs/46872949841/job/143431624549)

The dynamic musl lane also compares two native child launch cases and two
restart cases using modules and a child built with the reference's pinned
musl compiler. The private stream stays private. The public restart
flushes its pending standard streams before exec. In the merged child
case, the pinned musl child writes its first stdout line before stderr.
The report retains the executable and compiler identities and all four
cases' exact streams and filesystem effects. The local pinned musl pair
matched both GNU observations on all four cases. The signed job for PR
#1261 retained all 12 matching hosted observations, including the generated
include and the ordered read and goal markers.
[Dynamic musl native stdio job](https://github.com/jeffdasilva/rmake/actions/runs/47609888338/job/145956901390)

The signed dynamic musl job for PR #1307 passed four native launch cases and
two restart cases. It retained six matching GNU/GNU/rmake observations for
native stderr redirected to `/dev/full` during `$(shell ...)` and a private
failing stream during `!=`. The observations cover the child effects, stderr
restoration marker, exact streams, status and complete filesystems.
[Dynamic musl capture job](https://github.com/jeffdasilva/rmake/actions/runs/49250391489/job/151518697965) ·
[Signed checkout](https://github.com/jeffdasilva/rmake/commit/1c883d8d3607121d84dcd0a3dac30c0824791e01)

The signed x86-64 dynamic musl job for PR #1148 passed 39 ordinary cases and
19 native cases. It retained raw observations for 20 ordinary cases. The
36 independently checked native observations cover 12 cases for finalizer
scope, include and module remake, callback registration, null and empty
source returns, allocation and return values, and reentrant expansion. The
module-remake case recorded the replacement module and its reloaded callbacks.
The fatal recipe scope and high-byte registration cases returned the expected
status 2. The other ten selected native cases returned status 0.
[Dynamic musl module job](https://github.com/jeffdasilva/rmake/actions/runs/47505517452/job/145628785374) ·
[Signed merge revision](https://github.com/jeffdasilva/rmake/commit/6ea26060bc936d451a0eb5c3c28a726c7876cc18)

The signed x86-64 dynamic musl job for PR #1220 matched both GNU runs for
four callback scope cases. All 12 observations retained the selected parent,
automatic target, child environment, ordered marker and complete filesystem.
The environment control retained the same child value without a callback return
marker.
[Dynamic musl callback scope job](https://github.com/jeffdasilva/rmake/actions/runs/47596688403/job/145915216053)

The signed AArch64 glibc job for PR #1293 retained 18 matching observations
across three shell configuration cases in debug and release. The cases cover
a native callback reading a physical include during `SHELL` selection and
native expansion and lexical shadowing during `.SHELLFLAGS` selection. Both
GNU runs and rmake matched status, streams, ordered callback markers and
complete filesystems.
[AArch64 shell configuration job](https://github.com/jeffdasilva/rmake/actions/runs/49242896012/job/151493503019) ·
[Signed checkout](https://github.com/jeffdasilva/rmake/commit/bff98b7342187bcaf27f6d12cd2e8a2c5b41b97f)

The signed x86-64 dynamic musl job for PR #1301 matched both GNU runs for the
same three models in the release build. All nine observations retained status
0, exact streams, ordered callback markers and complete filesystems. The
shared module was built with the pinned musl compiler.
[Dynamic musl shell configuration job](https://github.com/jeffdasilva/rmake/actions/runs/49247477817/job/151508910667) ·
[Signed checkout](https://github.com/jeffdasilva/rmake/commit/6792ef22702eb8b96193642546d7703a675966a9)

The signed AArch64 glibc job for PR #1303 retained 18 matching observations
across three finalizer query cases in debug and release. Querying a current
module returned status 0 and ran one finalizer with stdout closed. Querying a
stale module returned status 1 after unloading it with stdout open. The
include rebuild and restart also returned status 1, with a second read and one
finalizer with stdout closed. Both status-1 cases preserved recipe expansion
markers and suppressed the recipe bodies.
[AArch64 finalizer query job](https://github.com/jeffdasilva/rmake/actions/runs/49248347011/job/151511852336) ·
[Signed checkout](https://github.com/jeffdasilva/rmake/commit/c86b0e963213a403ecbf69b2a6d797d346aeccd6)

The signed dynamic musl job for PR #1331 retained nine matching finalizer
query observations. Query statuses were 0, 1 and 1. The status-1 cases
retained the remake and restart markers and suppressed the recipe bodies.
In each case the finalizer captured the child's output and status 13 while
the parent's stdout descriptor stayed closed.

The same signed job retained 15 matching observations for five native
floating-point cases. The musl-compiled module checked default rounding,
constructor and setup changes, nested evaluation and restoration, sticky
exception flags through nested expansion, and rounding state at finalization.
Both GNU runs and rmake matched exact streams, status, markers and files.
[Dynamic musl finalizer and floating-point job](https://github.com/jeffdasilva/rmake/actions/runs/49271374111/job/151590210703) ·
[Signed checkout](https://github.com/jeffdasilva/rmake/commit/c688015314a1561af464d78acddb3618cd72fae9)

The signed dynamic musl job for PR #1334 retained 24 matching observations
across four two-restart cases and four signal-mask cases. The restart cases
checked named and standard-input source continuations after read-time and
command-line module loads. The signal-mask cases checked native and child
observations across eager expansion, live mask changes, self-exec and explicit
child mask reset. Both GNU runs and rmake matched exact streams, status and
complete fixture filesystems for all eight cases.
[Dynamic musl restart and signal-mask job](https://github.com/jeffdasilva/rmake/actions/runs/49275268342/job/151603660070) ·
[Signed checkout](https://github.com/jeffdasilva/rmake/commit/915d036bf79fd968c3daaf8a7c80a81e49c37794)

The optional Guile application needs broader asynchronous entry points, value
conversions, error backtraces and resource acceptance. The reference-variable
fatal-wait behavior remains open. The independent Guile component safety gate
continues to be required alongside application comparisons.

The signed Guile application jobs for PR #1315 matched both GNU runs on four
encoding cases. The x86-64 job retained 24 observations in debug and release,
and the AArch64 job retained 12 release observations. The cases cover Unicode
result conversion in `C` and `C.UTF-8`, a non-ASCII round trip through `gmk-eval`
and `gmk-expand`, and recovery after a result contains a NUL byte.
[Guile encoding fixtures](../tests/guile-frontend/valid-text.json) ·
[x86-64 Guile application job](https://github.com/jeffdasilva/rmake/actions/runs/49255489181/job/151535941731) ·
[AArch64 Guile application job](https://github.com/jeffdasilva/rmake/actions/runs/49255489164/job/151535941543) ·
[Signed checkout](https://github.com/jeffdasilva/rmake/commit/a1a116f5c699a3e0eb390b4b280da0df77a6dea3)

The separate Guile component safety job for PR #1315 passed on the same
signed checkout. Its provenance records match all 17 pinned SDK packages
and the separate Guile-enabled GNU reference build.
[Guile component safety job](https://github.com/jeffdasilva/rmake/actions/runs/49255489181/job/151535941304)

The signed Guile application jobs for PR #1324 matched both GNU runs on
two literal backtrace models and three nested port models. The AArch64
release job retained 15 verified observations. The x86-64 debug and release
job retained 30. The backtrace cases check the one-frame and three-frame
diagnostics and toggling backtrace output within one process. The port
cases check nested output and error capture, recovery after a Scheme
exception, and restoration of the enclosing ports. The separate component
safety job on the same checkout verified all 17 pinned SDK packages and
its Guile-enabled GNU reference.
[AArch64 application job](https://github.com/jeffdasilva/rmake/actions/runs/49264246170/job/151565737551) ·
[x86-64 application job](https://github.com/jeffdasilva/rmake/actions/runs/49264246144/job/151565738006) ·
[Component safety job](https://github.com/jeffdasilva/rmake/actions/runs/49264246144/job/151565737691) ·
[Signed checkout](https://github.com/jeffdasilva/rmake/commit/a1030786c72e39b2299cf55d0833a825d329b1d6)

Both signed x86-64 glibc Guile jobs for PR #1235 completed cold provisioning
of the 17 pinned SDK packages with four workers. The component job verified
the separate Guile-enabled GNU reference and the Rust dispatcher. The
application job retained all 14 expected debug and release comparison reports.
[Guile component job](https://github.com/jeffdasilva/rmake/actions/runs/47599248935/job/145923409580) ·
[Guile application job](https://github.com/jeffdasilva/rmake/actions/runs/47599248935/job/145923409401)

**Evidence**

- [Native modules](native-modules.md),
  [native startup and exit ownership](native-startup-exits.md) and
  [load reader preparation](load-reader.md). These cover the GNU ABI,
  `.LOADED`, source context, signed setup results, loader diagnostics, remaking
  and process finalization.
- [Guile application comparisons](guile-frontend.md) cover Scheme conversion,
  mutable pairs, live procedure bindings, callbacks and signal handling.
- [Detached serial waits](../tests/guile-detached/README.md),
  [serial descriptor pressure](../tests/guile-eventfd-pressure/README.md),
  [detached parallel waits](../tests/guile-parallel-detached/README.md) and
  [parallel descriptor pressure](../tests/guile-parallel-pressure/README.md).

The [native AArch64 glibc workflow](../.github/workflows/native-aarch64.yml)
covers host metadata, jobservers, native standard streams, developer flows,
deep evaluation and five optimized file and archive ownership cases. The
[dynamic musl workflow](../.github/workflows/native-musl.yml) covers selected
optimized x86-64 cases, including native module setup, process restart and an
inherited jobserver pipe.

The [AArch64 GNU reference workflow](../.github/workflows/guile-aarch64-reference.yml)
checks the pinned GNU Make 4.4.1 Guile feature and a Scheme scalar result. The
native AArch64 glibc job for PR #1037 used that SDK and reference to pass 23
application cases in the Guile-enabled optimized build and four native ABI
marker checks. The application cases include five live converter cases and five
public `gmk-var` shape and module binding cases. Three acyclic pair models
cover direct results, nested expansion and dotted-pair evaluation.
[AArch64 diagnostics and Guile run](https://github.com/jeffdasilva/rmake/actions/runs/46843839955/job/143330972740)

At `6b77d3a7`, the x86-64 glibc Guile-enabled debug and release builds
matched both GNU observations for 55 ordinary scalar, callback and pair
models. The hosted optimized AArch64 glibc build matched both GNU
observations for all 14 scalar predicate models in its separate report.
All 42 observations matched on raw streams, status and filesystem. The
ordered skip trace covered the live `not`, `unspecified?` and `null?`
bindings, and the truth control covered live `eq?` alongside a real `#t`.
[Compared revision](https://github.com/jeffdasilva/rmake/commit/6b77d3a7f86dd7dcd3b90eab4b8c415aa04e3ef8) ·
[Native AArch64 scalar predicate run](https://github.com/jeffdasilva/rmake/actions/runs/46884824005/job/143473096198)

At `e9a09a1c`, both x86-64 glibc Guile-enabled builds matched the GNU
reference across 59 ordinary conversion models. The hosted optimized
AArch64 build matched both GNU observations for the four `cons` models
in its separate result report. All 12 observations
checked the live binding in scalar `gmk-expand` input and acyclic list
output, with exact streams, exit status and filesystem.
[Compared revision](https://github.com/jeffdasilva/rmake/commit/e9a09a1c72d0c10337672c71d20a3c3593637846) ·
[Native AArch64 result conversion run](https://github.com/jeffdasilva/rmake/actions/runs/46888689545/job/143486576822)

At `e8d675dc`, the local x86-64 glibc Guile-enabled debug and release builds
each matched both GNU observations across 76 selected models. The hosted
optimized AArch64 glibc build passed 44 application models across 132
observations. The nine new observations covered default true-value conversion,
an authored same-byte copy, and string identity in the live joiner. Their
streams, exit status and filesystem matched exactly. All four native ABI
controls passed.
[Compared revision](https://github.com/jeffdasilva/rmake/commit/e8d675dcff39b93d5b5392944b92b796bd6724c1) ·
[Native AArch64 Guile run](https://github.com/jeffdasilva/rmake/actions/runs/46900318359/job/143527787812)

The Guile-enabled AArch64 release build matched both GNU runs for the three
serial child-wait cases. The nine raw observations include 12 gated recipe
releases with a sleeping main thread and live owned recipe child. The
reference waited in `wait4` and rmake waited in `ppoll`.
[Native AArch64 serial Guile waits](https://github.com/jeffdasilva/rmake/actions/runs/47502016933/job/145617941465)

The AArch64 eventfd pressure report matched both GNU observations across the
three ordinary and descriptor-pressure cases. Its nine raw observations
include six causal recipe releases. Both pressure cases captured the
candidate's `EMFILE` fallback, using the independently checked 64-descriptor
fixture and complete workspace records.
[Native AArch64 eventfd pressure](https://github.com/jeffdasilva/rmake/actions/runs/47502615571/job/145619791912)

The native AArch64 Guile release matched both GNU observations for the pipe
and FIFO parallel recipe-drain cases. Each of the six releases retained two
live owned recipe children and verified jobserver transport. GNU waited in
`wait4` and rmake waited in `ppoll`.
[Native AArch64 parallel Guile drains](https://github.com/jeffdasilva/rmake/actions/runs/47504703597/job/145626241228)

The full application and component gates use the x86-64 glibc SDK.

## Integration and performance

**What remains**

Expand the project, compiler and developer-environment matrix. Qualify complete
self-hosted workflows with both development and optimized builds, including
bootstrap and cleanup failures. General performance parity, persistent-cache
correctness and complete workload/profile coverage remain open. New rmake plugin
interfaces retain their separate compatibility and correctness requirements.

**Evidence**

The [pinned project corpus](project-integration.md) defines 21 profiles across
ten projects, including serial builds and recursive builds with shared
jobservers. Build profiles compare exact outputs across fresh builds,
no-ops and incremental rebuilds, with independent executable checks.
The [runner](../tools/integration.py) accepts `--cc` for explicitly selected
profiles across xxHash, zlib, bzip2, Lua, GNU Patch, GNU gzip and GNU Make.
With an explicit compiler, both GNU Make profiles compare its arguments
for every object and link during the fresh build and version rebuild. The
FIFO build disables the upstream string comparison warning in this mode.
In the separate SDK campaign, `--cc`
selects the downstream module compiler alone. For zlib, the runner verifies
that the generated Makefile uses the selected compiler for the shared-library
link as well.
The Lua link retry checks also accept an alternate compiler when the caller
selects the pipe or FIFO profile explicitly.

At `ff8b1cd25`, the default debug and release builds each matched two GNU
Make 4.4.1 runs across all 20 profiles and both Lua link retries. Verification
restored and hash-checked 750 records. All 684 process observations agreed
on status, output and filesystem contents within each comparison, including
the 12 expected link failures. No process exceeded a limit or left children
running.
[Compared revision](https://github.com/jeffdasilva/rmake/pull/1430)

Both default builds matched two GNU runs with GCC 13.3 and Clang 19.1.1.
At `a381cd0e4`, verification restored 192 records for xxHash and the serial
and FIFO bzip2 profiles, including 180 process observations. At `5b1ce2468`,
the Lua pipe and FIFO profiles contributed 152 records, including 144
process observations.
[xxHash and bzip2](https://github.com/jeffdasilva/rmake/pull/1413) ·
[Recursive Lua](https://github.com/jeffdasilva/rmake/pull/1420)

At `8f75a838b`, all 19 profiles in that revision matched two GNU runs in
each default build. The comparison restored and hash-checked 640 raw
records, including the Zstandard pipe fallback with an innermost `-j1` build.
[Exact project comparison](https://github.com/jeffdasilva/rmake/pull/1007)

The [parallel static zlib profile](project-integration.md#xxhash-and-zlib)
adds a missing-archive check. Both programs must relink against the restored
library while every object file keeps its identity and timestamps. The next
build checks that all those products stay current.

The [Lua pipe build](project-integration.md#lua) checks that reading an archive
member replaces the container's assumed-new age before deciding whether to
relink the recovered interpreter. The local archive fixtures also check a
[prior visit](../tests/cases/archive-assumed-clock-cached/Makefile),
[old recipe suppression](../tests/cases/archive-assumed-clock-old/Makefile)
and a [skipped member](../tests/cases/archive-assumed-clock-skipped-member/Makefile).
Lua also checks that a [tentative archive search](../tests/cases/archive-assumed-clock-vpath-rebuild/Makefile)
still plans a local rebuild, with a [permanent search](../tests/cases/archive-assumed-clock-gpath-member/Makefile)
as a control. With a newer object under `GPATH`, the archive recipe runs
for an [unvisited archive](../tests/cases/archive-assumed-clock-gpath-pending/Makefile).
It stays suppressed after [a prior goal](../tests/cases/archive-assumed-clock-gpath-cached-query/Makefile)
or [an old-file option](../tests/cases/archive-assumed-clock-gpath-old/Makefile).
Verbose output [prunes the renamed archive](../tests/cases/archive-assumed-clock-gpath-prune-client/Makefile)
after a prior visit in the same pass. A [merge into another record](../tests/cases/archive-assumed-clock-gpath-prune-merged/Makefile)
keeps that record's own visit history. When a recipe creates the archive
in a search directory, a later member lookup must preserve the
[repeated goal summary](../tests/cases/archive-order-recipe-gpath-fresh/Makefile).
A [declared destination](../tests/cases/archive-order-recipe-gpath-declared/Makefile)
keeps its own result.

The [parallel archive cases](../tests/debug-output/gpath-completion.toml)
hold a real worker until make reaches a specific diagnostic. They check
when a later client sees the permanent archive name and which goal
reports first. A failed sibling checks the final job drain. Separate
ordinary file cases put the client before and after a repeated goal.
The [parallel goal revisits](../tests/debug-output/parallel-revisits.toml)
check the same order without a search path. When the worker creates an
archive under a tentative VPATH, a client can see the archive before a
repeated goal reports the original name. The tests distinguish a fresh
lookup, a destination already named as a prerequisite and a declared
target. An unrelated GPATH leaves the lookup tentative.

For an explicit double-colon archive goal, the first declaration
determines the summary even if a [later recipe writes the archive](../tests/cases/archive-order-double-gpath-trace/Makefile).
A [tentative merge](../tests/cases/archive-order-double-vpath-tail/Makefile)
keeps the source spelling. A [permanent merge](../tests/cases/archive-order-double-gpath-head/Makefile)
uses the searched name. Under keep-going, a [failed later recipe](../tests/cases/rule-double-parallel-tail-after-write/Makefile)
can leave a successful first declaration to report while the invocation
still fails.

A [later client](../tests/cases/archive-order-client-gpath-relink/Makefile)
can relink against that successful archive under keep-going. The
[reverse goal order](../tests/cases/archive-order-client-parent-first/Makefile)
checks that a client which starts the declarations sees their combined
failure. A failing recipe can also [remove the archive](../tests/cases/archive-order-client-removed/Makefile)
or [change its timestamp](../tests/cases/archive-order-client-replaced/Makefile)
before the client checks it.

When the first recipe creates a fresh GPATH hit in a parallel build,
the [direct goal](../tests/cases/archive-order-rename-goal/Makefile)
expands the next recipe with the original `$@` and reports its failure
with the searched name. A [client that starts the update](../tests/cases/archive-order-rename-parent/Makefile)
uses the permanent name for both. That name survives a [move to a second
directory](../tests/cases/archive-order-rename-moved/Makefile) during the
next recipe.

If a different rule names the output as a prerequisite before a
[client starts the archive update](../tests/cases/archive-order-merged-gpath/Makefile),
the first recipe can merge into that unvisited input record. The client
then links against the archive without [building the next declaration’s
input](../tests/cases/archive-order-merged-generated/Makefile). A
[tentative merge](../tests/cases/archive-order-merged-vpath/Makefile)
keeps the original goal name. A [direct archive goal](../tests/cases/archive-order-merged-direct/Makefile)
still starts the next recipe. Failures on that direct path, grouped
archive declarations and verbose visits still need separate qualification.

The [recursive Lua retry check](project-integration.md#recursive-link-failure-and-retry)
compares a failed link over the pipe and FIFO jobservers. It requires the
three recursive diagnostic lines, the missing executable and unchanged
build inputs. The retry must reproduce the original executable and then
pass a no-op and a version and sorting check.

The signed AArch64 glibc job for PR #1321 and the signed x86-64 dynamic musl
job for PR #1326 each matched both GNU runs for all ten stages of the shared
zlib profile. Verification restored 32 records per job, including the common
configuration and input, and matched all 30 observed status, stream and
filesystem results per job. Both jobs recorded the eight staged entries
removed and restored, kept the unrelated staged file and its metadata, and
passed the versioned compression checks with the host-built shared library.
[AArch64 staged zlib job](https://github.com/jeffdasilva/rmake/actions/runs/49260890812/job/151554293629) ·
[AArch64 signed checkout](https://github.com/jeffdasilva/rmake/commit/62852f9bd9e29036a9900c545b87ce831b3c31f5) ·
[Dynamic musl staged zlib job](https://github.com/jeffdasilva/rmake/actions/runs/49265626462/job/151570482168) ·
[Dynamic musl signed checkout](https://github.com/jeffdasilva/rmake/commit/b165fc04f0d8e5c69ddcae55ad03a4e206f036ef)

At `6b77d3a7`, the default debug and release builds each matched two
GNU Make 4.4.1 runs across all 19 project profiles using the pinned x86-64 glibc
reference. Verification restored and hash-checked all 640 raw parts from the
compact bundle. The Zstandard pipe profile emitted the exact inner `-j1`
fallback warning during the fresh, no-op and header-rebuild phases. Its smoke
tests had empty stderr.
[Compared PR #1086 revision](https://github.com/jeffdasilva/rmake/commit/6b77d3a7f86dd7dcd3b90eab4b8c415aa04e3ef8)

The signed AArch64 glibc job for PR #1219 qualified the serial bzip2 1.0.8
profile. The optimized build matched both GNU runs in the fresh build, no-op,
incremental rebuild and compression round-trip. Verification restored and
hash-checked all 13 records. The no-op preserved the filesystem and watched
clocks. After the authored `bzlib.c` edit, all three watched output clocks
advanced.
[Native AArch64 bzip2 integration job](https://github.com/jeffdasilva/rmake/actions/runs/47596526312/job/145914690454)

The signed x86-64 dynamic musl job for PR #1232 qualified the same serial
bzip2 profile with the optimized build. The complete streams and filesystem
matched across both GNU runs and rmake in all four phases. Verification
restored all 13 records, checked no-op and rebuild clocks, and independently
decompressed the retained round-trip output.
[Dynamic musl bzip2 integration job](https://github.com/jeffdasilva/rmake/actions/runs/47598781862/job/145921933379)

The signed native jobs for PR #1246 matched both GNU runs on serial GNU sed
4.10. Each lane retained 17 verified raw records. The no-op preserved the
filesystem and all three watched clocks. The version edit rebuilt
`sed/version.o`, `sed/libver.a`, and `sed/sed`. Both executables performed
the expected substitutions and reported their respective versions.
[Native AArch64 GNU sed job](https://github.com/jeffdasilva/rmake/actions/runs/47602425470/job/145933437983) ·
[Dynamic musl GNU sed job](https://github.com/jeffdasilva/rmake/actions/runs/47602425528/job/145933438113)

The signed AArch64 glibc and x86-64 dynamic musl jobs for PRs #1257 and
#1256 matched both GNU runs on BusyBox 1.37.0. Each report retains 16
verified records. The configuration enables BusyBox, `printf`, and usage
output. The no-op preserved both watched clocks. The header change rebuilt
`busybox` and `coreutils/printf.o`, and the rebuilt executable printed the
expected payload.
[AArch64 BusyBox job](https://github.com/jeffdasilva/rmake/actions/runs/47607293339/job/145948704453) ·
[Dynamic musl BusyBox job](https://github.com/jeffdasilva/rmake/actions/runs/47606861516/job/145947344158)

The same signed AArch64 job matched both GNU runs on the GNU Make 4.4.1
parallel FIFO profile. Its 17 records retain recursive FIFO arguments,
the unchanged no-op timestamps, and a header edit that rebuilt
`src/version.o` and `make`. The new executable reports `4.4.1-rmake` and
successfully reads rules from standard input.
[Native AArch64 GNU Make FIFO job](https://github.com/jeffdasilva/rmake/actions/runs/47607293339/job/145948704453)

The x86-64 dynamic musl lane runs this same GNU Make FIFO profile. The local
pinned musl pair and the signed job for PR #1262 matched both GNU runs.
The hosted report retained 17 verified records. The host compiler built a
glibc-linked child for the fresh and rebuilt smoke checks. Both smoke checks
matched the reported version and the output from reading rules on standard input.
[Dynamic musl GNU Make FIFO job](https://github.com/jeffdasilva/rmake/actions/runs/47610606156/job/145959167999)

Both GNU Patch profiles accept an explicitly selected compiler. The runner
checks the selected `CC` in the top-level, library, source and test Makefiles
generated by configure before starting either Make engine.

The signed dynamic musl job for PR #1328 matched both GNU runs for the GNU
Patch 2.8 FIFO profile. The 17 restored records include the shared
configuration and input and all 15 full build and executable observations.
The comparison matched the recursive `lib`, `src`, and `tests`
announcements, kept the no-op files and timestamps, rebuilt `src/version.o`
and `src/patch` after the version edit, and applied a unified diff with both
versions of the host-built executable.
[Dynamic musl GNU Patch FIFO job](https://github.com/jeffdasilva/rmake/actions/runs/49268143581/job/151579146313) ·
[Signed checkout](https://github.com/jeffdasilva/rmake/commit/d1596e5a20a7d5e5f15a5e9e40b1276f7e0d1eba)

The hosted development job for PR #1076 retained 58 reports from its signed
merge checkout. The verified archive held both complete and selected case
rosters, including the full 19-project report, separate xxHash and Lua self-host
reports, and both full and selected source-stream reports. Verification restored
and hash-checked 364 raw parts across the three project reports. Both routes used
the same pinned GNU reference. The development reports recorded candidate SHA-256
`e1da6b69f0ce4650366ee5ce349cd1b39e9b7fb73f12334fdbed1aeeabf127cb`.
The self-host reports recorded candidate SHA-256
`7607e36206deefb9b162a49b9abe6c7592534fea6626212d17e7049f58ef552f`.
The cause of the candidate digest difference remains unestablished.
[Development job](https://github.com/jeffdasilva/rmake/actions/runs/46874147409/job/143435801205) ·
[Signed merge revision](https://github.com/jeffdasilva/rmake/commit/c73caad191927bbe7c8db2fa83ad29fa5cc18cc7)

The hosted optimized job for PR #1076 recorded one release candidate SHA-256
(`2cedc6bc287fb1123258a4a95d6e4ffe06ee1a97153c5d89cf6f774fc838842c`)
across the full 19-profile project report and the separate xxHash and Lua
self-host reports. Verification restored and hash-checked all 364 project
records. The archived developer-flow reports cover all 21 flows and the three
selected self-host flows `clean-parallel-pipe`, `catalog-install-staged` and
`doctor`. They retain 87 phase records with streams, statuses and process
bounds, with Cargo elapsed time normalized. Benchmark reports are represented
by hashes. The developer-flow archive does not contain raw filesystem or
timestamp snapshots.
[Optimized job](https://github.com/jeffdasilva/rmake/actions/runs/46874147409/job/143435800704)

The hosted development job for PR #1093 recorded the same `target/debug/rmake`
SHA-256 in the full catalog report, before self-hosting, and immediately before
the selected self-host catalog build. The digest was
`3ccddb980dd6a01890b863d77319a6a8d42917c3daba5a677cad90d3fcffdd96`, and the two
opening snapshots shared inode `6042402`. Immediately after the build, the same
resolved path had SHA-256
`e4fb30a713169fa22e0fae90bf30d8ffd2aab091fa43670387accf25b7feb278` and inode
`6040930`. The selected catalog report recorded that digest. The log between
catalog runs shows `cargo build --workspace --locked` and its `Finished dev`
line at `0.01s`. The replacement is established for this run. The writer and the
cause of the earlier #1076 digest difference remain open.
[Development job](https://github.com/jeffdasilva/rmake/actions/runs/46895727386/job/143511465782) ·
[Signed merge revision](https://github.com/jeffdasilva/rmake/commit/aaeb202d9607ab407c377acbefc89d8aa1f1b39c)

Later opt-in CI runs can also retain separate `*-cargo-debug-deps.json`
receipts for the default debug executable and a bounded set of regular Cargo
output names. Matching device and inode values show that sampled paths share a
file. A later executable that matches a dependency entry observed before Cargo
ran supports relinking to an existing artifact. The writer and the sequence of
operations require separate evidence.

Both hosted builds for PR #1095 passed all 21 developer flows. Each retained
54 successful and 24 expected status-2 phase observations. Two retry flows
contributed 18 filesystem witness groups per build. These witnesses cover
metadata and relative clocks. Three selected self-host flow reports kept
their existing schema.
[Development job](https://github.com/jeffdasilva/rmake/actions/runs/46897757735/job/143518691776) ·
[Optimized job](https://github.com/jeffdasilva/rmake/actions/runs/46897757735/job/143518691891)

The signed dynamic musl job for PR #1248 matched both GNU runs on each
catalog and Cargo recovery phase. All 12 observations retained the
expected status 2 on rejection and status 0 on retry. The six filesystem
witness sets record the restored manifest, completed catalog installation,
removed selected target tree, and preserved unrelated files.
[Dynamic musl developer recovery job](https://github.com/jeffdasilva/rmake/actions/runs/47603254574/job/145936056281)

The same candidate digests and sizes observed in #1093 recurred in the #1095
development job. Both opening snapshots recorded inode `4800398`. After the
catalog build, the same path and device had inode `4799228`. These snapshots
confirm another replacement during the build. Its writer remains undetermined.
[Development job](https://github.com/jeffdasilva/rmake/actions/runs/46897757735/job/143518691776)

The hosted development job for PR #1102 retained all three Cargo metadata
reports. During the `0.04s` catalog build, `target/debug/rmake` switched from
inode `4797195` to `4796889` on device `2049`. Both inodes already had regular
output names under `target/debug/deps`. The first file lost one link and the
second gained one. Each kept its size and modification time, and the new
executable shared the inode of `rmake-3a4a2cbc2c370cf7` afterward.
[Development job](https://github.com/jeffdasilva/rmake/actions/runs/46913658536/job/143575614735)

These observations support relinking an existing build output in #1102. The
pinned Cargo source links root outputs from `deps` during both fresh and
compiled builds. The exact writer and attribution of the earlier #1076,
#1093 and #1095 observations remain open.
[Cargo 1.90 output linking](https://github.com/rust-lang/cargo/blob/840b83a10fb0e039a83f4d70ad032892c287570a/src/cargo/core/compiler/mod.rs#L542) ·
[Cargo 1.90 link and copy implementation](https://github.com/rust-lang/cargo/blob/840b83a10fb0e039a83f4d70ad032892c287570a/crates/cargo-util/src/paths.rs#L560)

The hosted development job for PR #1113 identified the writer of a separate
debug executable replacement. Cargo logged the link from
`target/debug/deps/rmake-3a4a2cbc2c370cf7` to `target/debug/rmake` during
the selected catalog build. The executable moved from inode `5521354` to
`5519730`. The earlier artifact lost one link and the artifact selected by
Cargo gained one. The two dependency entries retained their original sizes
and modification times. This identifies the writer and selected artifact
for the observed #1113 build.
[Hosted Cargo trace](https://github.com/jeffdasilva/rmake/actions/runs/47497201400/job/145602864500)

The hosted development job for PR #1127 used the frozen executable at
`/home/runner/work/_temp/rmake-development.5FmP2M/rmake`. The five identity
records, including both sides of the self-host catalog build, agree on
device `64512`, inode `5060033`, and SHA-256
`2e7f4f032efb0159084c6dcdae69535bd7bf340af0e045a93c5a485ed65946ad`.
The opening and final records show mode `0555`, and the gates exited with
status 0. Seven development and self-host catalog, developer-flow and
process-limit reports recorded that digest. The separate release self-host
process-limit control recorded SHA-256
`f6d369080cd212246d85b1587cbb922054ef107d6597514f4321cb479b93aec8`.
The cause of the #1076 digest difference and the writers in #1093, #1095
and #1102 remain open.
[Frozen development job](https://github.com/jeffdasilva/rmake/actions/runs/47501326389/job/145616746833) ·
[Signed merge revision](https://github.com/jeffdasilva/rmake/commit/3759e0ad86a3fd9f7dfb48aca85806aed98698d8)

The hosted AArch64 glibc and x86-64 dynamic musl gates check these phases and
the checksum for pinned xxHash 0.8.3. AArch64 glibc also runs both pinned Lua
profiles, covering pipe and FIFO jobservers and recovery of a removed executable
in the pipe profile. Its staged shared zlib profile checks the version rebuild,
uninstall, reinstall and compression round trip through the installed library.
The x86-64 job runs the Lua pipe profile using its verified dynamic musl GNU
Make and rmake executables.
[Native AArch64 staged zlib run](https://github.com/jeffdasilva/rmake/actions/runs/46831552396/job/143289605183) ·
[Native musl Lua run](https://github.com/jeffdasilva/rmake/actions/runs/46007027825/job/140532647293)

The hosted x86-64 dynamic musl job for PR #1077 also ran Lua 5.4.9 with
four FIFO job slots and recursive output synchronization. GNU Make and rmake
used the pinned musl loader, and Ubuntu's host compiler produced glibc-linked
Lua executables. The no-op preserved the fresh build's files and watched
timestamps. A header change rebuilt the watched outputs and changed the Lua
version in the executable check. Verification restored and hash-checked 16 raw
records for the FIFO profile and 60 across xxHash and both Lua profiles.
[Hosted dynamic musl Lua FIFO run](https://github.com/jeffdasilva/rmake/actions/runs/46874814009/job/143438100054)

The dynamic musl job also exercises mixed GNU Make and rmake recursion
on both Lua jobservers. It retains the actual engine handoffs through
the link rejection and retry, upstream test, clean and rebuild phases.

The hosted AArch64 release build also runs GNU gzip 1.14 under a two-slot
FIFO jobserver. The 17 restored records cover recursive builds, a no-op
with unchanged files and timestamps, and a header-driven rebuild. The
rebuilt native executable changes its gzip OS byte from `3` to `255` while
producing the same decompressed payload.
[Native AArch64 FIFO gzip run](https://github.com/jeffdasilva/rmake/actions/runs/46865070522/job/143404172447)

The hosted x86-64 dynamic musl job matched both GNU observations on the
same gzip FIFO profile. GNU Make and rmake used the pinned musl loader,
and the host compiler produced glibc-linked gzip executables. Verification
restored all 77 retained records across the four project reports. The 17
gzip records include the no-op timestamp and header-rebuild witnesses.
[Native dynamic musl FIFO gzip run](https://github.com/jeffdasilva/rmake/actions/runs/46887782265/job/143483397167)

The hosted AArch64 glibc release build at `94210fae` matched both pinned
GNU Make 4.4.1 runs on the Zstandard 1.5.7 pipe-fallback profile. Verification
restored and hash-checked all 16 records from its separate report. Each run
emitted the exact inner `-j1` fallback warning during the fresh, no-op and
header-rebuild phases. Both smoke checks had empty stderr. The no-op preserved
files and watched timestamps, and the header rebuild changed the native
executable's reported version from `1.5.7` to `1.5.8` with the same decompressed
payload.
[Native AArch64 Zstandard pipe-fallback run](https://github.com/jeffdasilva/rmake/actions/runs/46891268031/job/143495708176)

The x86-64 dynamic musl job matched both GNU observations on the same
Zstandard pipe-fallback profile. GNU Make and rmake used the pinned musl
loader, and the host compiler produced glibc-linked Zstandard executables.
Verification restored all 16 records and checked the exact fallback warning,
the unchanged no-op filesystem and timestamps, and both compression round
trips before and after the header rebuild.
[Native dynamic musl Zstandard pipe-fallback job](https://github.com/jeffdasilva/rmake/actions/runs/47497002747/job/145602241596)

The [developer-flow gate](../tests/developer-flows/README.md) compares the
[top-level workflows](../tools/developer_flows.py) under GNU Make and rmake.
`make test-selfhost` selects 14 of them, including all nine Cargo build flows
and a cold bootstrap retry after rejecting a corrupt cached GNU source archive.
Other cases cover warm oracle bootstrap, catalog installation, cleanup modes,
benchmark failures and positive untimed reports.

The incremental build flow changes the packager's `RMAKE_INCLUDEDIR`
setting through the top-level Makefile. It checks the compiled path, a real
rebuild, and a repeated build that preserves the executable. A second flow
builds both development and release executables in one Cargo target tree.
It changes `RMAKE_LIBDIR` for the release product alone and runs both
executables after each make invocation to check profile isolation.
The third flow checks that a stale `Cargo.lock` leaves the existing
executable intact, then restores the lock file and verifies the rebuild
and subsequent no-op under a FIFO jobserver. A fourth flow runs the compiler
on a source with a deliberate error under a pipe jobserver. It verifies
that the previous executable still runs and that restoring the source and
retrying clears the cached error and publishes the changed executable.
The release-only compile retry checks both live profile outputs after a
successful development goal and failed release compile. Restoring the module
and retrying the release goal changes only the release executable.

Four recursive builds repeat the stale lock recovery with rmake as parent
or child of GNU Make under pipe and FIFO jobservers. Both levels must share
the same live jobserver and preserve the command-line overrides. The gate
checks both error locations, the rebuilt path with spaces, the warm no-op
and FIFO cleanup against two runs with GNU Make at both levels.

At `ff8b1cd25`, all 24 developer workflows matched two GNU runs in both
default builds. Each build covered 36 phases, with three observations per
phase. All 216 records agreed within each comparison on exit status and
output streams, with no resource limit exceeded or child process left running.
[Compared revision](https://github.com/jeffdasilva/rmake/pull/1430)

At `6b77d3a7`, all 21 maintained developer flows matched two GNU runs in
each default build. Verification checked 156 phase records, including the
failure-and-retry cases and positive untimed benchmarks, and restored 21
distinct filesystem snapshots from 1,824 retained references. The records
also preserve the timestamps used to check retries and cleanup.
[Compared developer-flow revision](https://github.com/jeffdasilva/rmake/commit/6b77d3a7f86dd7dcd3b90eab4b8c415aa04e3ef8)

Performance evidence includes [startup retention](startup-retention.md),
[automatic variable snapshots](automatic-snapshots.md) and
[JOBS measurements](benchmarks/job-debug.md). Historical measurements for
[combined include/goal work](https://github.com/jeffdasilva/rmake/pull/374),
[intermediate goal checks](https://github.com/jeffdasilva/rmake/pull/384) and
[implicit suffix filtering](https://github.com/jeffdasilva/rmake/pull/391)
retain their inputs, correctness checks and comparison limits. Their measured
improvements apply to those workloads. General speed parity requires broader
evidence.

[Large explicit goal lists](implicit-search-performance.md#large-command-line-goal-lists)
measure indexed membership during implicit traversal. The 8,192-goal
workload improved from 2,496 ms to 368 ms on the measured host. Its
GNU Make median was 136 ms.

## Approved safety exceptions

The owner-approved [safe-error policy](safety-exceptions.md) covers **34 recorded
inputs across S001–S006**. These include documented crashes and hangs, plus the
explicitly approved fifteen normal-exit S004 inputs from the unstable nested
short-option class. The two stalled double-colon query inputs remain within S006.
The [exception manifest](../tests/safety/manifest.json) and
[normal-exit approval](../tests/safety/nested-short-normal-approval.json) define
the exact scope.

The separate candidate-only gate runs 134 cells twice, for 268 observations,
and earns **zero exact-conformance credit**. The ordinary corpus retains the
eighteen nested-short boundary controls and successful CLI eval/restart cases.
The finite S006 keep-going variant also remains in ordinary conformance.
Other ordinary discrepancies and resource guards require compatibility work or
an explicit new decision. They do not inherit these exceptions.

## Completion criteria

Continue with language and metadata correctness, complete option and presentation
behavior, native/profile integration and broader combined acceptance. For each
change, retain the original expectations and observations, run the affected gates,
and validate the full required suite on the proposed commit.

M3 completion requires scope, effect and restart interactions to match without
suppressing required evaluation. M6 completion requires all required profiles to
cover the remaining language and execution surfaces, with curated and integration
suites passing under the strict [compatibility contract](compatibility.md).
The recorded open work above remains part of those criteria even when every
currently selected fixture passes.
