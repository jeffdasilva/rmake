# Assignments in changed make flags

This M3 follow-up interprets assignments embedded in changed `MAKEFLAGS` and
`GNUMAKEFLAGS` values. It closes the previous explicit assignment rejection;
it does not close all M3/M6 gaps.

## Evaluation and origins

Reader assignments to `MAKEFLAGS` decode immediately. Their payload definitions
inherit the triggering assignment origin, including `override`; later ordinary
file definitions can replace file-origin payload values. Existing command-line
values retain their precedence. `GNUMAKEFLAGS` payloads decode after reading,
with environment origin and the then-applicable environment override policy.
The policy at each assignment's argument position matters: `X=value -e` differs
from `-e X=value` when an imported X already exists.

An empty append or an ordinary assignment blocked by `-e` can leave the
canonical `MAKEFLAGS` binding in place. Its setter still decodes the
selected command assignments at file origin. This includes the public
`MAKEOVERRIDES` suffix and the command-line snapshot used in POSIX mode.
The change is visible in the same expansion, in later goals and when
preparing a recursive child.

A named target's conditional can retain the global canonical MAKEFLAGS binding
during a read. The selected suffix then replays at the named declaration's
origin. An ordinary target-local MAKEFLAGS binding supplies its own recursive
flags. The startup replay fixtures check both the recursive child of a
generated include's remake and the child launched after restart, including
when POSIX mode switches recursive export to the hidden command-line snapshot.

A file assignment in a recipe or secondary expansion can also write an
explicit reference to the command assignments. The decoder consumes that
reference in the selected scope, including inside an eager target assignment
evaluated by a running recipe.

An override evaluated while expanding an exported variable, `SHELL` or
`.SHELLFLAGS` uses the selected file's flag source. A later setter can
read canonical flags published by an earlier setter in that file or in
the same `call` or `let` frame. It decodes the selected suffix again
at the new assignment's origin. The public alias can change between
a shell capture and the recipe launch. In POSIX mode the canonical
suffix still refers to the original command assignments.

[Ordered warning events](live-warning-phases.md) now share that cursor and retain
active diagnostic locations. Eager RHS effects still run before selecting which
value survives stronger priority; conditional definitions retain their skips.
[Contextual runtime `HOME` for include operands](runtime-home-includes.md) is
qualified for the covered reader, eval, recipe and post-read cases.

[Sequential passive sources](passive-source-order.md) now finish GNU payload
definitions before expanding MAKEFLAGS and clear the GNU source afterward.
Broader malformed-value ordering, nested flag resets and complete
decoder/lifecycle acceptance remain open.

The host returns owned assignment tokens and their option positions/policies.
The ordinary database evaluator expands their names and evaluates recursive,
simple, immediate-recursive, append, conditional and shell forms. Definitions
have invocation provenance, and comments/semicolons inside a token remain data.
Nested `eval`, output, shell, filesystem and cancellation effects use the same
receivers as ordinary evaluation. Later definitions see earlier effects.

Expanded payloads do not consume make-dollar quoting a second time. The lexer
skips C whitespace at the beginning, then separates only spaces and tabs;
embedded CR, LF, VT and FF retain their observed byte behavior. Startup encoded
flags and canonical option storage retain their separate dollar-quoting layer.
The existing startup CLI override snapshot is not reconstructed from file-added
payload definitions.

An owned cursor retains reproducible nested-decoder argument position effects.
Empty nested flag values leave that cursor alone, matching GNU's early return.
Depth and replay budgets bound self-repeating definitions without dangling
argument storage or unbounded interpreter recursion. Reborrowed evaluation
contexts share the cursor only within that option interpretation.

## Coverage and safety conflicts

Add 454 required original Makefiles under `variables.flag-payloads`, including
all seven assignment forms across six interpretation phases and seven origin
profiles, plus raw bytes, effects, exports, restarts and recursive inheritance.
Each case has two GNU observations and an exact candidate comparison before
recording independent stdout/stderr/status anchors. Filesystem effects also
remain under the normal differential comparator. The curated inventory becomes
6,421 total / 6,420 required / one upstream-signal pending. The unit inventory
is 427 Rust and 332 tooling tests.

Six additional observations remain in
[the decoder research record](../tests/research/gnu-441-flag-decoder.json), with
original inputs, two raw oracle runs and bounded candidate outcomes. Five GNU
inputs timed out. One finite nested decode unexpectedly interpreted later word
bytes as options; an original bounded `getopt_long` interposer confirmed those
calls. Global getopt state retaining stack-local argument storage is a
source-informed explanation, rather than a passing equivalence claim. The
research is not run by normal CI or counted as passing conformance. These remain
explicit observations under the compatibility contract. The five recorded hangs
now have [approved S004 errors](safety-exceptions.md), gated separately with no
conformance credit. On 2026-11-02 the owner explicitly extended the separately validated S004 policy
to fifteen recorded normal-exit state hazards, including the finite nested-decode
input. [The approved boundary](nested-short-options-proposal.md) retains eighteen
ordinary exact-match controls and does not waive other normal GNU behavior.

Recursive inheritance fixtures pass `--no-print-directory` explicitly to isolate
binding behavior. A separate directory-reporting comparison at `8a6b85db7`
matched both GNU Make 4.4.1 runs in all eight ordinary recursive cases in the
development and optimized builds. The cases exercised children in the same
directory or launched with `-C`, each under default reporting, `-w`, `-s`, and
`--no-print-directory`.
[Compared revision](https://github.com/jeffdasilva/rmake/commit/8a6b85db77049611b1629292648feb73ce5fe5ef) ·
[Directory reporting](directory-reporting.md)

The startup cases cover inherited file and directory switches in `MAKEFLAGS`
and `GNUMAKEFLAGS`, including the tested source ordering with explicit
arguments. Broader option combinations remain open.
[Startup flag paths](profile-inputs.md) · [M3/M6 gap audit](m3-m6-audit.md)

## Reference provenance

Reference study used `src/main.c` (`handle_non_switch_argument`,
`decode_switches`, `decode_env_switches`, `reset_makeflags`, startup override
snapshot construction) and `src/variable.c` (`do_variable_definition`,
`set_special_var`) from the verified GNU Make 4.4.1 archive, SHA256
`dd16fb1d67bfab79a72f5e8390735c49e3e8e70b4945a15ab1f81ddb78658fb3`.
The upstream source is copyright 1988–2023 Free Software Foundation, Inc.,
GPL-3.0-or-later. Rust code, probes, interposer and fixtures are independently
authored; no upstream implementation or tests were copied or translated.

`make m5-acceptance` remains the full sequential development/optimized gate.
Exact-head CI must pass before merging. Benchmark results are observations on
the local profile, not a claim of general speed parity.

With 101 alternating samples per engine and no concurrent local builds/tests,
median milliseconds were:

| Workload | GNU | Current | Preceding main |
| --- | ---: | ---: | ---: |
| Tiny no-op | 0.682 | 0.810 | 0.800 |
| 10,000-target no-op | 11.927 | 35.852 | 36.293 |
| 5,000 expansions | 3.141 | 5.300 | 5.277 |
| Parallel branches, depth 1 | 87.165 | 88.422 | 88.109 |
| Parallel branches, depth 4 | 87.547 | 89.102 | 88.872 |

These unisolated observations remain close to preceding main; GNU is faster on
all five workloads. No confidence interval or general parity claim follows.
Raw reports: `artifacts/bench/flag-payload-final-{core,parallel}.json`.
Candidate SHA256:
`7505a44f569c60ab3da2408ee93e4c2ce58074ed91b0971df4873a84d20f647b`;
preceding-main SHA256:
`76d053048b62cb607881c99589188db73c2feec41fcb3e748775f83f8fbdfda0`.

## Conditional scoped bindings

A suppressed `MAKEFLAGS ?=` runs the live flag setter when the selected
binding carries the special flag metadata. Ordinary target and pattern
declarations can supply the selected value without replaying its switches.
Canonical flag publication marks the current file's binding, including a
stronger declaration that retains its value. Later conditionals on that
binding continue to replay its switches. Original tests check direct eval,
includes and secondary expansion, with ordered flag reads and shell exports.

When replay publishes a current file's canonical flags, a conditional's
`private`, `export` and `unexport` modifiers still apply to the binding
selected before replay. Tests distinguish the current recipe's canonical
value from the original global or ancestor binding, and check the shell
and recipe environments of that file and its siblings.

An explicit target's suppressed `MAKEFLAGS ?=` can select the special global
binding. The setter then publishes canonical flags in the named file table
before applying the declaration's modifiers to the global binding. The named
file and its inheritors keep their canonical flags even when the global value
becomes private. Export eligibility follows the canonical binding's origin,
including environment override. Read-time and runtime fixtures cover names,
includes, active children, retained parents and later siblings.

Canonical root publication also marks the global binding. Removing it
drops that mark, so a freshly recreated ordinary binding waits for the next
canonical publication. Original controls cover this distinction before
and after a named conditional.
