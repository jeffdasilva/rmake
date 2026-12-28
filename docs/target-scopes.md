# Set variables for specific targets

Use a target-specific variable to give a build goal its own settings. For
example, a `debug` target can pass debug compiler flags to its prerequisites.
The variable applies to the target and its prerequisites. Use `private` to
keep the value in the target's own recipe. See the GNU Make references for
[target-specific variables](https://www.gnu.org/software/make/manual/html_node/Target_002dspecific.html)
and [suppressing inheritance](https://www.gnu.org/software/make/manual/html_node/Suppressing-Inheritance.html).

## Try debug and release flags

In an empty directory, save this example as `Makefile`. Start each recipe line
with a tab.

```makefile
CFLAGS := -O2

.PHONY: debug release flags
debug: CFLAGS := -O0 -g
debug release: flags
	@printf '%s sees %s\n' '$@' '$(CFLAGS)'

flags:
	@printf 'compiler flags: %s\n' '$(CFLAGS)'
```

1. Run `rmake debug release`. The shared prerequisite `flags` uses the debug
   value because `debug` reaches it first. The `release` recipe uses the global
   value. Each invocation builds `flags` once.

   ```text
   compiler flags: -O0 -g
   debug sees -O0 -g
   release sees -O2
   ```

2. Run `rmake release debug`. Now `flags` prints `-O2` because `release`
   reaches it first.
3. Change the debug assignment to `debug: private CFLAGS := -O0 -g`, then run
   `rmake debug`. The debug recipe still uses `-O0 -g`. The `flags` recipe
   prints the global `-O2`.

From the rmake checkout, use `make test-scopes` to compare generated
dependency graphs with the pinned GNU Make executable. Use
`make test-pattern-scopes` when the variable is set on a pattern like
`%.o`. See the [pattern-specific variable guide](pattern-scopes.md) and the
[testing guide](testing.md).

## How rmake looks up target variables

Keep target bindings separate from the explicit-rule table. A declaration such as `name: X = value` neither supplies a build rule nor chooses the default goal. Alone it produces `No targets`; requesting the missing `name` still produces `No rule to make target`. A scope entry must not make that target buildable.

The implementation uses byte-keyed binding layers rather than a flattened map.
Target bindings store their raw value, flavor, origin, source location,
privacy/export policy, and an explicit “append outer definition” marker.
Immutable maps are shared with `Arc`; recipe automatic variables use a small
overlay without copying the global map. The interfaces distinguish:

- `TargetScope`: local byte-keyed bindings, stored by target name separately from `Database.rules`.
- A parse context: that target's existing local bindings over the current global bindings.
- An execution context: current target bindings over inherited ancestor layers over globals, plus the recipe's automatic variables.
- Lookup that can start below a particular binding when expanding an inherited append, while retaining the full current context for references inside its text.

Origin precedence applies within a binding layer. Scope selection is a separate operation: a child's ordinary assignment can shadow an inherited `override` assignment or a global `override` assignment. Reusing a flat map's “lower origin cannot replace higher origin” check across layers gives the wrong result.

On descent, skip private bindings from ancestors; do not delete their names from the entire context. A private child `X=child` can expose the earlier parent's `X=parent` to a grandchild. Keep completed-target memoization: a shared prerequisite executes once with the first parent's context, including when command-line goal order chooses that parent.

A later consumer can supply the scope for an inferred secondary that
earlier freshness checks left unbuilt. Once the recipe's variables have
been bound, subsequent visits reuse that scope. A consumer with two stale
intermediate prerequisites still follows their declaration order and uses the
first parent's scope for a shared inferred recipe. When the consumer stays
current and a later command goal requests the unbuilt file directly, the
goal can inherit the scope of the final inspection. A permanent `GPATH`
rename carries that parent into a later goal using the original spelling.
An explicit operand for the permanent file supplies its own scope.

For a local secondary selected by a pattern rule, the first inspection
can expand the inputs under one parent while a later update uses another
parent's variables. For example, an up-to-date goal can inspect `leaf.o`
through `x`. A later request for `z` can build that same `leaf.o` under
`z` without repeating the expansion. Forcing an update with `-B` still
uses the variables of the updating parent. If the existing file was first
visited for its own update, subsequent consumers compare its settled
clock. A simulated update under `-n` supplies the assumed-new clock.
With `-W seed`, the assumed age belongs to `seed`. Once a recipe has
updated an existing local secondary, later consumers compare the
secondary's own clock even when its recipe leaves the file unchanged.

A missing secondary can also be inspected before a command-line goal
builds it. If the selected recipe succeeds without creating the file,
later consumers still compare its inputs against their own clocks.
In particular, the absent file alone does not make it a newer input
in `$?`. A failed pattern search leaves the missing-rule diagnostic
with the parent that actually needs the file.

A requested local secondary without a recipe can also supply a
freshness check through its prerequisites. With no implicit or default
recipe available, a missing secondary alone does not force a consumer
to run. A normal prerequisite newer than one consumer can still make
that consumer stale while an order-only prerequisite cannot.

When a local pattern builds an explicitly requested `.INTERMEDIATE`
file, an earlier consumer can still inspect its inputs. The parent
that needs the recipe supplies its variables. With `-W seed`, later
consumers compare the requested file's own clock after its recipe
runs. Requesting the file as a goal protects it from intermediate
cleanup.

A directory search can also merge the logical name into an existing
command-line file record without a matching `GPATH` entry. That destination
uses its own scope until a consumer builds it. In a search that keeps the
logical name, only the winning directory matters. An unrelated `GPATH`
entry has no effect, and a local file still shadows the search. If the
file is missing everywhere, a later consumer can check the original inputs
without repeating the named goal's secondary expansion.

For example, suppose `out` depends on missing secondary files `x` and `y`,
both of which depend on `leaf.o`. A search finds the command-line goal
`src/leaf.o`. When `out` is current its inspection can expand the leaf's
inputs in the goal's own scope. If another goal then checks `y`, the visit
can run the leaf's recipe in the scope of `y`. A dry run can still expand
the recipe and perform `file` effects. Touch mode uses the selected name
and applies timestamps only to the files that need an update.

When two goals inspect a shared missing secondary, a later goal can name
one of the intermediates directly. For example, let `out` inspect `x` and
`y`, and let `other` inspect `y` and `z`. If both goals stay current, a
request for `z` can run the searched leaf's recipe in the scope of `z`
even when the leaf expanded its prerequisites under `x`. Under `-q`, a
previous query about `y` leaves the file absent. That absence alone does
not make an otherwise current consumer expand its remaining recipes.

A secondary expansion can prepare prerequisites under one parent before
another consumer triggers the recipe. The recipe can inherit the later
parent's scope while using the saved prerequisites, file-local bindings,
and activated pattern declarations.

The same distinction applies to local files under `-j`. For example, let
`other` depend on `y .WAIT z` and give both intermediates a shared local
`leaf.o`. If `other` stays current, a separate request for `z` can run
the leaf recipe with the variables of `z` after it expanded inputs with
those of `y`. A query can expand the recipe without advancing the file's
clock. A successful touch counts as an update for subsequent consumers.

An assumed timestamp affects the freshness check separately from variable
inheritance. With `-W y`, the first pass can see that `y` is newer without
visiting its recipe or expanding its inputs. Another parent can therefore
expand a shared input first. A dry run can simulate an update without
creating the input, which still cannot be newer than the assumed-new `y`.
With `-o y`, a sibling's earlier observation of an existing shared input
survives the visit through `y`.

An explicit local `.INTERMEDIATE` can inherit its recipe scope from a
different parent than the one that expanded its inputs. Its cleanup still
depends on how the file was used. If a recipe creates `x`, `y` and `z`,
naming `z` as a goal protects it when make removes the other newly created
intermediates. A preexisting local input can supply its original clock
even when a later visit refreshes the file.

Cleanup of assumed-old intermediates remains open. With `.INTERMEDIATE: y`
and `-o y`, GNU Make 4.4.1 can remove an existing `y` even when the
requested goal does not use it. rmake currently retains that file.
A dry run can also omit the corresponding `rm` line.

## Assignment timing and stored values

| Form | Observed behavior |
| --- | --- |
| `target: X := RHS` or `::=` | Expand immediately using prior bindings on that target and current globals. Inherited parent values are unavailable while parsing. Preserve resulting dollar bytes literally. |
| Multiple targets with `:=` | Evaluate separately for each target; their earlier local values can differ. |
| Computed variable name | Expand in the target's parse context too. A previously assigned local name selector overrides its global counterpart. |
| `target: X = RHS` | Store recursive text; references, including automatic variables, use the context of the recipe where the value is expanded. |
| `target: X ?= RHS` | Decide while parsing. An existing local or global definition, even empty, suppresses creation. A future inherited parent value does not. |
| First local `X += RHS` | Store a recursive append layer even if global `X` is simple. Resolve the outer value later; `value X` exposes only the local suffix and `flavor X` is recursive. |
| `+=` with an existing local binding | Respect that local flavor. A simple local binding expands the suffix immediately; a recursive one defers it. Multiple inherited append layers retain their separate raw suffixes. |

These assignments make `X` expand to `base-old tail-new` in the target.
The first assignment to `X` expands immediately. The target-specific append
retains its own text and expands it when read.

```makefile
K = old
X := base-$(K)
target: X += tail-$(K)
K = new
```

In the target, `$(value X)` returns `tail-$(K)` and `$(flavor X)` returns
`recursive`. If the outer value is recursive too, its references can also
read the target's variables.

An inherited append selects its chain of definitions before expanding the
outer body. If that body uses `eval` to replace a pending target-specific
suffix, the same expansion uses the new text and flavor. This also applies
to `call` and to eager assignments before the target has been visited.
A newly added definition on another layer does not join the current chain.

The same rule applies to a pending pattern append. A named conditional
can replace that activated binding with a command value while the outer
body expands. The replacement supplies the suffix immediately, so the
old suffix's effects do not run. An inner append already selected on a
different layer still contributes its own text.

An empty inherited append can leave a trailing space. An ordinary
global or local append of empty text leaves the spacing unchanged.

In an assignment such as `target: X = a;b`, the semicolon is part of the
value. Ordinary prerequisites expand while the Makefile is read, before
the target's variable scope takes effect. In this example the prerequisite is
named `global`, and its recipe can inherit `X=local`.

```makefile
X = global
target: X = local
target: $(X)
```

## Command-line precedence and qualifiers

Non-override target assignments are replaced by the current command-line binding when applicable, preserving its flavor and origin. That creates a local snapshot: a later global `override X=later` does not change it. A suppressed target `?=` creates no local binding, so it observes later changes to the global definition instead.

The caller supplies the value, origin, and flavor. The destination keeps its
definition location and export and private qualifiers, and clears append state.
A declaration made by recipe-time `eval` can use a caller target's command
value while keeping a different export policy on the declared target.

### Assignments made during `eval`

An immediate assignment to the currently active file uses its existing pattern,
ancestor, and automatic bindings for computed names and immediate values. Its
explicit definitions stay in their declaration table across nested `eval`,
and a shell completion updates the active file's `.SHELLSTATUS`. Reading an
unselected file still uses its declarations and the reader's global context.
Thirteen original fixtures cover the active and unselected cases.

Eager declarations can also revisit a previously selected ordinary file. They
read its retained automatic and pattern bindings and refresh its declaration and
global layers. A visited target without a recipe reads the existing parent chain
without activating new pattern variables. A shell completion updates the
destination's retained locals. Twelve fixtures cover these cases and an
unvisited control. When a later parent encounters a completed file, subsequent
eager reads follow the resulting chain of live ancestors. The selected recipe
keeps its original context, and the completed file retains its automatic and
pattern locals. The engine records only edges that have selected a different
parent. Fourteen fixtures cover direct and inherited changes, a return to the
first parent, parent locals, aliases, and a dropped cycle.

Nested eager declarations can re-enter a suspended caller through a visited or
unvisited destination. The caller's live locals remain available for the nested
read, and shell writes return to the same caller. Four fixtures cover reads,
writeback, and multi-file nesting.

When a nested `eval` assigns to an automatic variable on an active or
completed ordinary target, the destination's existing binding determines
when to expand the right-hand side. For example, `owner: @ += $(info $@)`
prints the owner's name even if the caller has no `$@` and the automatic
value wins. A skipped `?=` still leaves its right-hand side untouched.
After the assignment, the caller can supply a command-line or
environment-override value unless a lexical binding masks it or the
destination holds an override. A later assignment uses that same file
binding, including its updated flavor and origin.

A [completed member](../tests/cases/searched-group-automatic-include/Makefile)
of an explicit single-colon group retains its own automatic bindings
after directory search. An included append expands its suffix with the
member's automatic variables even when an earlier input was renamed.

A `call` inside an eager assignment can run while the caller's lexical
bindings are suspended. The inner call still masks omitted arguments up to
the outer call's highest position with empty automatic variables. Names
beyond that position follow the usual target lookup. A call that finishes
before `eval` reads its result leaves no mask behind.

A target-specific `?=` read during evaluation uses the file's active or
retained variable context. An existing inherited or activated pattern
binding suppresses the right-hand side. That binding receives the privacy
flag and any explicit export policy, so later reads of its owner see the
same qualifiers. Reading a declaration on an unvisited file preserves the
initial lookup and leaves its pattern variables unactivated.

A prerequisite can hold a command-line or environment-override value of
its own while it inherits the destination's scope. If its recipe evaluates
a named `?=`, the existing destination binding can receive that value.
Later prerequisites and the owner see the change, subject to privacy.
The binding can belong to a grouped target, a double-colon head or an
ancestor. A lexical binding in the caller masks the command value, and
an override at the destination keeps precedence.

A searched prerequisite can rename a file or merge two records. An
explicit group's selected binding still receives the caller's command
value. Even when the text and flavor [already match](../tests/cases/searched-group-origin-same/Makefile),
the new origin can change what the recipe exports. A generated makefile
can retain that observation after the restart restores the initial
command or environment value.

When an immediate target assignment expands a nested `eval`, the file
named by that immediate assignment supplies the caller's binding. This
also works before the file has been visited and after it has completed.
A `let` inside the immediate value can mask the file's binding. A `let`
outside the assignment leaves that binding visible. A later double-colon
recipe can also supply its own command value to a named `?=`.

An `eval` inside a deferred pattern assignment reads the same retained target
values as `eval` inside an ordinary secondary expansion word. This includes
an already visited ancestor's automatic variables and shell status when the
child is still a temporary implicit intermediate. When the search selects
that intermediate, its temporary variable names enter the file's existing
table in search-table order. An occupied slot keeps its value, origin and
flavor. For example, a [declared automatic name](../tests/cases/intermediate-slot-automatic/Makefile)
can remain visible alongside the temporary stem until recipe expansion
computes fresh automatic values. A [private status](../tests/cases/intermediate-slot-private/Makefile)
can reveal an ancestor's result to the child. A pattern binding occupies a
separate table and leaves the file's own slot free.

An implicit parent also retains its search-time automatic variables for reads
through `eval`. A rejected rule's search variables can remain visible when the
selected rule has no secondary expansion. Recipe expansion computes its own
automatic variables from the selected rule.

An [append during implicit search](../tests/cases/implicit-named-binding-search/Makefile)
can select a live automatic binding before the rule has been installed.
A higher-priority automatic value survives the append, but its simple
flavor makes the suffix expand immediately. A grouped pattern recipe
shares the commands while each member keeps its own bindings. An
[inactive peer](../tests/cases/implicit-named-binding-peer/Makefile) can
therefore receive an ordinary recursive declaration for the same name.
A named conditional can also transfer the caller's command value to
the [activated pattern binding](../tests/cases/implicit-named-binding-pattern/Makefile).

When a double-colon branch needs an implicit recipe, its deferred search
words see the explicit prerequisites already available on that branch.
A named read still selects the head. During search, a normal prerequisite
repeated as order-only appears once in `$+`. Both occurrences are normal
by the time the selected recipe computes `$+` again.

### Environment and shell status

Recursive exports expanded for a recipe child use the same retained file
contexts as recipe text and shell capture. This applies to builtin `eval`
and to a native function that calls `gmk_eval`. The selected file keeps the
result of a shell run inside an eager declaration. Eight native-module
cases compare direct, environment, and shell-capture behavior.

An eager target assignment inside a global `let` or `foreach` can run a
shell while the enclosing frame binds `.SHELLSTATUS`. The target records
the result in its own table. The reader keeps its automatic binding, and
an automatic binding in the active frame still takes precedence.

Members of an explicit `&:` group share a recipe but keep separate variable
tables. A shell completion updates the member's existing `.SHELLSTATUS`
declaration if it has one. A later `eval` can append to that result or
replace it with an override. An append with lower priority still expands
its suffix against the member's simple status. A peer that ran a shell
only during secondary expansion keeps its own result. A peer with no
result of its own still follows the usual lookup rules for `?=`.
Assignments to automatic variables also use the named member's binding
when one exists.

A named assignment can run a shell in an ancestor's table. The caller,
later siblings, and the ancestor's recipe see the new status through their
existing scope chains. An intervening local status still shadows that
ancestor. A later shell in the ancestor supersedes the earlier write,
even if another declaration causes a scope refresh.

Explicit single-colon secondary expansion retains the file's automatic
variables for later eager declarations. The recipe and prerequisites
inherit the file's shell status, while recipes compute their own automatic
values. Both builtin `eval` and native `gmk_eval` can read a previously
expanded destination and return to the still-active caller.

Implicit rule search retains shell status on the actual target as each
deferred word expands. Recursive search, subsequent candidates, archive
fallback, explicit secondary clauses, and recipes can read that status.
An intermediate keeps its own status and pattern scope across retries.
The selected plan publishes them to the intermediate's file context when
it installs the rule. An earlier sibling can then reopen the selected
intermediate and read the search target and stem, even before its first
visit. A nested prerequisite can still read those search values until the
recipe computes its own automatic variables. A candidate with no deferred
words can leave a rejected candidate's stem visible during that interval.

### Double-colon rules and shared prerequisites

In ordinary double-colon rules, secondary expansion and the recipe share
the branch's file-local table. Each later branch starts with the head as
its lookup parent. A shell completion in a later branch stays local to
that branch, so another branch can still read the head's status. The
head's secondary status is visible even when its recipe is empty or
already up to date.

If the head already declared `.SHELLSTATUS`, its shell result replaces
the value in that slot. A [named override](../tests/cases/double-head-binding-child-write/Makefile)
from a later prerequisite can update it again. A lower-priority `+=`
still expands its suffix when the selected binding is simple. For an
[automatic variable](../tests/cases/double-head-binding-automatic/Makefile),
that suffix sees the head's prerequisite lists even if the later branch
has its own lists. A suppressed `?=` skips its value entirely.

A prerequisite first reached by an ordinary double-colon branch inherits
that branch's variable scope. This applies to order-only prerequisites and
to the variable setup used during implicit search and intermediate
inspection. A shared prerequisite's first branch supplies its recipe
scope.

An eager declaration that reopens a shared prerequisite follows the latest
branch that visited it. The file keeps its own automatic values and shell
locals. A read uses the later branch's live table when that branch is the
current or suspended caller. A named declaration on the double-colon
target itself still selects its head.

In both serial and parallel builds, the same rule applies to chains with
grouped recipes. Each peer expands its own prerequisites. Those prerequisites
inherit the branch of the member that drives the recipe, including its shell
status. A named assignment can update the head after a later branch has
prepared its prerequisites. The later branch sees the updated head where
it has no local binding of its own.

The same lookup applies while remaking an included makefile or one of
its prerequisites. A later branch can use an eager assignment to capture
the head's automatic variables and shell result in the generated file.
The [restarted reader](../tests/cases/remake-double-head-recipe/Makefile)
then sees those values. A later branch with its own
[shell result](../tests/cases/remake-double-head-write/Makefile) keeps it
when a prerequisite updates the head.

### Imported variables and privacy

With `-e`, GNU initially reports an untouched imported variable's origin as `environment`. A conflicting **global** assignment promotes it to `environment override`. An ordinary target assignment can win before that promotion; a preceding global collision makes the environment win. A collision after the target assignment does not retroactively replace the local value. Importing every environment variable with override origin at startup cannot reproduce these distinctions.

A later unqualified target assignment resets an earlier local `private` flag, even if `?=` or origin precedence prevents changing the value. Export/unexport policies likewise need explicit binding metadata rather than global export-name sets.

If `X` already has a global value, `parent: private X ?= ignored` can mark
that existing global binding private without creating a separate binding
for `parent`. Recipes then stop seeing `X`, and a later ordinary global
assignment keeps it private. The focused fixtures cover the
[conditional declaration](../tests/cases/scope-private-conditional-global-alias/)
and [later assignment](../tests/cases/scope-private-global-alias-survives-reassignment/).

## Assignments that lose to higher precedence

The current variable store now evaluates `:=` and `:::=` right-hand sides before discarding a lower-origin assignment. A losing `+=` also evaluates its suffix if the existing same-scope binding is simple. Recursive assignments/appends remain deferred, and `?=` still skips its RHS when any definition exists.

An original reproducer is:

```make
BROKEN = $(BROKEN)
X := $(BROKEN)
all: ; @printf '<%s>\n' '$(X)'
```

Running the oracle with `X=chosen` still reports recursive expansion. Replacing `:=` with `:::=` does too. With `+=`, command-line `X:=chosen` errors while `X=chosen` prints `<chosen>`. With `?=` or `=`, both retain the command-line value without expanding the discarded recursive text. Focused Rust tests cover these errors, preservation of the prior binding, and conditional laziness. A first target append is independently recursive, so a global command-line simple binding does not make that suffix immediate.

Required fixtures now cover inheritance, privacy, shared prerequisites, local
simple/recursive timing, literal dollars, automatic-variable context, append
layers, conditional assignments, CLI/environment precedence, metadata aliasing,
multiple-target/computed-name evaluation, variable-only declarations and exports.
`make test-scopes` also combines these operations across seeded dependency graphs.

A losing nonappend target assignment (`=`, `:=`, `::=`, `:::=`) clears an earlier
inherited-append marker even when its origin cannot replace the value. Losing
`?=` and `+=` preserve that marker. Unqualified assignments reset privacy in both
cases. Immediate RHS evaluation still precedes the metadata change.

A conditional `MAKEFLAGS` declaration for two plain named targets can
stop while reading the second target. The first target completes the canonical
flag reset. GNU reports a malformed target-specific definition when the
expanded flags reach the original assignment name.

An evaluated append in a later double-colon branch uses that branch's
visible bindings. A hidden private global cannot supply a simple append
base. Its [suffix](../tests/cases/branch-private-append-recipe/Makefile)
runs when the new recursive value is read. A visible simple global or
lexical binding still causes immediate expansion.

This lookup also applies after a `VPATH` search merges two file records
or `GPATH` renames a target. When a [generated makefile](../tests/cases/searched-append-owner/Makefile)
records the expanded suffix, the next reader sees the saved value.
The private global defined only during the first pass is gone.

Hidden private global bindings do not supply export/unexport policy to an
independent local binding. Explicit local policy and export-all mode still apply.
An unspecified child policy can inherit an ancestor policy even when a child
binding supplies the value. These distinctions are observable in real child
environments, not only through make variable expansion.

## Pattern variables and assignments while reading

The pattern fixtures establish a separate activation model. Preserve each
declaration in order instead of merging matching patterns into static target
maps. Computed names and simple RHS values use global context while reading;
conditional assignment and appending resolve when the target is activated.
Patterns with shorter stems are more specific; equal-specificity definitions
retain declaration order. A deferred append to a simple pattern binding expands
its suffix in the target activation context while retaining simple flavor.
This behavior is implemented separately from the explicit target scope API.

An immediate target-specific assignment expands against the target's own
bindings and the reader's applicable lexical context. A nested `eval` or
`include` can change those bindings, and later references in the same right
hand side observe the new values. Recipe variables belonging to a different
target stay isolated. Eleven required cases cover these boundaries, including
simple append, immediate recursive escaping, and command-line precedence.

Computed target variable names expand in the same reader context before
conditional selection or right hand side expansion. Name effects happen once
for each target, and survive an empty-name error without evaluating the RHS.
Ten further required fixtures cover these boundaries and the unchanged
literal-name rules.

Target-specific `!=` assignments expand the shell command in the same
reader context. Nested `eval` and `include` effects complete before launch,
and an empty command leaves an existing target-local `.SHELLSTATUS` alone.
Nine required cases check effects, status ownership, lexical scope, and
the recursive result. The ordinary lexical shell status cases remain gated.
