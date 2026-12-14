# Stdout write, flush, and close errors

The fourteen original Linux cases run with a capped inherited regular
file. They compare raw streams, status, complete filesystem state, and
process containment with two GNU Make 4.4.1 executions.

The cases distinguish parent output from a child-only partial write.
Output synchronization can fail during a replay write or its subsequent
flush. Ordinary exit observes the stdout stream error and returns status
1. A failing close reports the errno as well. The help and version cases
use a zero-byte cap, so branding does not enter the comparison.

The original C extension checks that both its own write and a Makefile
info message set the shared stdout error indicator. Its exit callback
sees the live stream before close, and its ELF destructor sees the
descriptor closed. Separate stderr cases preserve normal exit status.

Two comparisons also use the verified French locale. They check both the
previous-write error label and the localized perror separator when the
actual close fails. The existing checked byte formatter handles the catalog
template without passing it to C varargs.

The dynamic musl smoke job exercises early help and version output with a
zero-byte cap. The printer keeps sending lines after a write error. This
leaves output for close and preserves its errno diagnostic. The job also
checks the child-only write,
synchronized replay, and native and host writes to the shared stream.
