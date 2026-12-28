# Pipe jobservers under descriptor pressure

These original fixtures cover real top-level and recursive pipe jobs at
descriptor limits 4 through 8, with limit-12 controls. A separate process
creates an inherited pipe and retains the original open file descriptions.
The child witness checks both descriptor numbers, their physical pipe identity,
their read/write status flags, and privacy in ordinary recipes. One case
forces a real makefile restart before launching a recursive child.

The live recipe cases hold both workers behind file barriers while the
controller measures the queued bytes. It then releases the workers in
order. With a single `+` or `Q` seed the live queue is empty and ordinary
completion returns `+`, including after a recipe error.

The two-byte `QZ` cases distinguish a spent byte from an idle one. A
recursive recipe uses the second slot while `Z` remains queued. The final
queue must be `Z+`. At descriptor limit 6 the second worker still has its
original stdin. At limits 7 and 8 the makefile restarts once before the
recursive build and the second worker gets a pipe. Both profiles check
exit 0 and exit 7, including the two levels of failure diagnostics.
With limit 6 the include cannot be opened, so the early failure must
leave `QZ` intact. Fatal signal recovery has separate
[ownership checks](../../docs/runtime-signals.md).

When private setup descriptors exhaust an inherited table, the owned pipe
can schedule and seed tokens with its two original wire endpoints. Its ordered
launch keeps a live parent wake pipe private. The
`jobserver-owned-inherited-compact-*` conformance fixtures exercise the
fallback with ordinary and recursive recipes.

An owned normal pipe can launch an inherited-stdio recipe through the
same ordered backend when the standard spawn reports descriptor exhaustion.
The retry uses the published wire numbers for recursive recipes. The
`jobserver-owned-normal-launch-pressure-*` fixtures check this boundary.

Run `tools/resource_fd_pipe.py --candidate PATH --report PATH`, or use
`--oracle-only`. The focused case is `borrowed-wire-fd6`. Exact streams,
status, fixture filesystem and containment are checked against two verified
GNU runs.

The dynamic musl smoke job exercises an owned pipe at descriptor limit 7,
recursive makes at limits 7 and 8, and a borrowed pipe after self-exec at
limit 8. The compact scheduler uses the two advertised descriptors. An
identity dup2 action preserves their numbers in recursive children and
clears their child close-on-exec flags. The borrowed fixture verifies the
shared pipe identity, ordinary recipe descriptor privacy, and return of the
original token.
