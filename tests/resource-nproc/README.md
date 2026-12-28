# Process-limit launch errors

These eighteen original Linux cases apply a hard and soft `RLIMIT_NPROC`
of zero to a disposable make process. Before exec, the launcher must
observe a real fork failure with `EAGAIN`. The gate requires an
unprivileged Linux account subject to the process limit and fails if
that witness is unavailable.

The cases compare exact streams, status, complete filesystem state, and
process containment with two GNU Make 4.4.1 executions. They cover
recipes, shell expansion and assignment, output synchronization,
recursive setup, and lookup errors for missing, nonexecutable, and
directory candidates. A later executable candidate retains the actual
resource error.

Two cases also set both `RLIMIT_NOFILE` limits in the disposable child.
The reader case uses eight descriptors and alternates `$(shell)` with
`!=` assignments. The recipe case uses seven descriptors during expansion.
In each case, two launch attempts fail with `EAGAIN`. The retained capture
descriptors then leave no room for the next two capture pipes, which fail
with `EMFILE` at their source locations. The last `.SHELLSTATUS` remains
127 and the intended commands create no files.
