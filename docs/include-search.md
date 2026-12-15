# Included makefile search

`-I DIR`, `-IDIR` and `--include-dir[=]DIR` contribute ordered include search
directories. Reads try the requested name first, then existing search directories
for relative names whose initial open failed with ENOENT. Other errors stop
search. Explicit `-f` files do not use this path. Include globbing happens before
search; it does not enumerate wildcards in every search directory.

Option arguments preserve byte spelling, with leading `./` removal and tilde
expansion at their position among command-line assignments. Identical expanded
option arguments are removed before processing `-I-`. A reset discards preceding
directories and disables standard defaults; following directories remain active.
Consequently, repeating exactly the same reset option does not apply it twice.
Trailing slashes are removed for lookup and `.INCLUDE_DIRS`, but retained in
`MAKEFLAGS`. Spaces and backslashes are escaped for recursive flag decoding.

`.INCLUDE_DIRS` is a default-origin simple variable. Overriding its value does
not reconfigure search. After an ordinary include search finds a file,
`MAKEFILE_LIST` and the remake graph use an existing normalized file record
when present. A new record retains the resolved path. Diagnostics use the
requested include spelling.
Optional includes suppress missing-file errors, but not fatal parse or directory
read errors. Reader and recipe eval use the same file record selection. Serial
recipe-time observations retain the selected record along with the open result.
Each read opens the file again: no negative result or file content is cached
across effects.

In a serial build, `include config.mk` can read `inc/config.mk` through
`-Iinc` before a goal looks up `config.mk` through `VPATH` or `vpath`.
The search merges into the file record created by the read. A single-colon
prerequisite keeps that record's completed status. A [double-colon
rule](../tests/cases/include-search-merge-head/Makefile) brings its first
declaration to the record for a fresh check. If the rule updates the file,
the parent keeps its parsed value and a [recursive reader](../tests/cases/include-search-merge-recursive/Makefile)
sees the new contents. The update happens after makefile remaking.

With `-t`, the merged head inherits the read's completed state. Rechecking
a [current head](../tests/cases/include-search-touch-current/Makefile)
with a recipe can touch the resolved file without expanding the recipe.
Its new timestamp can make a dependent stale. With [`-nt`](../tests/cases/include-search-touch-simulated/Makefile)
the touch is printed and the dependent keeps its original contents.
A later double-colon declaration has its own completion state.

The configured default include directory is selected at compilation by
`RMAKE_INCLUDEDIR`, followed by `/usr/gnu/include`, `/usr/local/include` and
`/usr/include` when those directories exist. Plain Cargo builds use
`/usr/local/include` as the configured directory, as a conventional GNU install
does. The repository Rust wrapper selects `.tools/oracle/include` to match the
pinned reference installation; an explicit environment value overrides this
build setting. This is configuration data, not runtime delegation to GNU.

The slice adds 54 original required fixtures, plus CLI boundary tests. All 40
initial fixtures failed on the preceding binary. Coverage includes ordering,
resets, raw path distinctions, metadata precedence, nested and eval reads,
recursive flags, read errors, directory existence at startup, regenerated files,
and `-n/-q/-t` restarts. Expectations pin independent output and exit status;
the runner additionally compares both executions' filesystem contents and modes.
GNU Make 4.4.1 `read.c` and `main.c` were consulted as behavioral references;
no implementation code or upstream tests were copied.

A 101-sample alternating core comparison measured tiny startup at 0.610 ms
(previous rmake 0.594 ms; GNU 0.566 ms), large no-op at 27.866 ms (28.179 ms;
11.534 ms), and expansion at 4.755 ms (4.631 ms; 2.869 ms). Paired previous/current
ratios were 0.973, 1.014 and 0.972. This is a regression check, not a speedup
claim: include-path setup adds work, and GNU remains faster. Raw samples are in
the ignored `artifacts/bench/include-search-core-final-101.json`. Measurements
include process startup and warm OS caches, with no CPU pinning or confidence
intervals; the previous source is `667b16f`.

MAKEFILES preloading is covered by the [startup loading slice](startup-makefiles.md).
Remaining work includes dynamic MAKEFLAGS changes,
reconstructing the directory path after all flag/restart transitions, and the
full GNU include-error recovery surface. The current reader and restart safety
bounds remain documented in [dynamic makefiles](dynamic-makefiles.md).
