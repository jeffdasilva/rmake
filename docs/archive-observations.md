# Archive observations and temporary file names

This M4 follow-up separates initial archive observations, implicit-rule viability,
recipe completion and continuation cleanup. Member stat precedes container stat
and header validation. A standalone member newer in whole seconds makes the
archived member absent. Implicit viability checks its archive date separately.
Rejected candidates may enter observed container names without installing rules.

A missing container leaves the member timestamp unknown; an existing container
with a missing member produces a known absent timestamp. Revisit unknown values
when the parent consumes the completed prerequisite. Preserve GNU's serial and
parallel differences, including a serial rebuild whose final `$?` is empty.
Any declared recipe, including an empty or expansion-only recipe, invalidates
archive metadata after its prerequisites finish. A rule without a recipe keeps
its earlier observation. Existing completion values remain invocation-local.

Container and member VPATH record changes happen before header scanning. A
temporary searched hash key retains its original recipe and cleanup name;
GPATH or a merge with a distinct existing record may make the name permanent.
A later original-container lookup can merge into its own temporary record
without renaming the member. Safe owned hash keys, tombstones and explicit
logical names preserve traversal order through collisions and table growth.
When there are no created intermediates, cleanup skips the file-table scan.

The scanner retries interrupted reads and seeks. Retrying an interrupted
buffered seek uses an absolute position to avoid applying a relative displacement
twice. Initial archive open retains GNU's single-attempt behavior. A header I/O
failure is invalid structure; clean EOF at a header boundary is absence.
Fatal numeric metadata errors remain fatal during touch and failed-recipe
cleanup, with the pinned continuation-owner diagnostics and exit status.
Simulated completion after a forced query/touch command retains the archive
warning even if the header date did not change. Precious-member policy applies.

Touch scans through a read descriptor before acquiring write access. Before
writing the twelve date bytes, compare the scanned and writable descriptors'
device/inode identities. A replaced pathname returns an error and leaves the
replacement untouched. This deliberately preserves safety during a race rather
than reproducing GNU's possible write to the wrong archive. The native race
regression tests the guard directly; no ordinary compatibility expectation is
relaxed for this guard.

## Evidence

- 38 original required Makefiles cover temporary/GPATH hash collisions and growth,
  empty versus absent recipes, cached observations and fatal continuation cleanup.
  Cleanup expectations use an independently written table/phase model.
- `make test-archive-times` checks **2,600** independently anchored fault cells:
  1,280 initial stat, 64 open, 896 read/seek, 56 forced touch/query continuation,
  64 visible/hidden intermediate and 240 post-recipe serial/parallel observations.
  Local, VPATH, GPATH and previously declared records retain exact streams,
  status, bytes, modes and protected files. Faults target fixed byte offsets,
  not a particular engine's read-call count. Replay with `ARCHIVE_TIME_CASE`.
- The 14-step `archive-observation-transitions` scenario changes remote/local
  archive priority, standalone timestamps, bad headers, GPATH and hidden
  secondary edges with fixed input and output timestamps.
- Native tests cover archive descriptor inheritance and replacement during touch.

Inventory after this follow-up: **4,639 curated / 4,628 required / 11 historical
pending**, **67 stateful scenarios / 317 invocations**, **390 Rust / 293 tooling
tests**. Existing pending classifications and comparison boundaries are unchanged.
The exact combined development and self-hosted gates must pass before merging.
These counts do not prove full GNU compatibility or performance parity.

## Reference study and scope

Consulted the verified GNU Make 4.4.1 archive, SHA-256
`dd16fb1d67bfab79a72f5e8390735c49e3e8e70b4945a15ab1f81ddb78658fb3`:
`src/remake.c` (`f_mtime`, update/completion), `src/ar.c` (member date/touch),
`src/arscan.c` (header I/O), `src/implicit.c` (viability), `src/file.c`,
`src/vpath.c`, `src/hash.c`, `src/hash.h`, `src/commands.c` (cleanup), and
`src/filedef.h` (unknown timestamp). The Rust, C fault helper, Makefiles, scripts
and anchors are independently written; no upstream implementation/tests were
copied or translated.

### Archive filename and database follow-up

These GNU Make 4.4.1 source references explain the behavior checked by the
independently authored archive and database probes.

| rmake change | GNU Make 4.4.1 source | Behavior investigated |
| --- | --- | --- |
| `bb0ffb77c` | `src/rule.c`, `convert_to_pattern` and `convert_suffix_rule` | An explicit grouped suffix declaration contributes a separate single-output pattern, including the archive-member pattern. |
| `5b254a1fb` and `1c3da505a` | `src/remake.c`, `f_mtime` and `notice_finished_file`, and `src/file.c`, `print_file` | An absent archive leaves the member clock unchecked in ordinary and query database output. A present archive with a missing member has a known absent clock. |
| `7ba417ad5` | `src/remake.c`, `f_mtime` | First observation of an archive member enters an unknown container name into the filename table and string cache. |
| `e69946f4a` | `src/read.c`, `parse_file_seq` | Separate archive member tokens have their leading `./` removed before assembly. A member attached to the opening parenthesis keeps its spelling. |
| `6302b52f7` | `src/remake.c`, `f_mtime`, and `src/ar.c`, `ar_member_date` | An archive member timestamp visit looks up the container before scanning. The member date scan can look up the same container again. |
| `e904b9a45` | `src/ar.c`, `ar_glob_match`, `src/read.c`, `parse_file_seq`, and `src/function.c`, `func_wildcard` and `string_glob` | Matching archive members are interned under their full names before the wildcard function emits the archive spellings. |
| `9d57b4d5f` | `src/main.c`, `main` | Default-goal selection enters the chosen filename before starting implicit rule search. |
| `a60539d59` | `src/implicit.c`, `pattern_search`, `src/dir.c`, `file_exists_p`, and `src/ar.c`, `ar_member_date` | The existence test for an undeclared implicit archive prerequisite looks up its container. A local container can enter the file table before candidate selection completes. |
| `96f3b35f1` | `src/read.c`, `parse_file_seq`, and `src/ar.c`, `ar_glob` | A successful archive-member chain leaves `.WAIT` pending. An unmatched member or ordinary filename consumes the marker. |
| `a3f2eed40` | `src/remake.c`, `complain`, `remake_file` and `f_mtime` | A fatal missing rule interrupts the active record chain before completion. An absent archive returns before setting the member's modification time. |
| Implicit archive directory state | `src/implicit.c`, `pattern_search`, and `src/dir.c`, `file_impossible_p` and `find_directory` | The impossible-name check opens or refreshes the directory before a declared archive prerequisite can bypass the membership test. |
| Serial `.WAIT` and repeated archive prerequisites | `src/remake.c`, `update_file_1` and `check_dep` | An idle barrier does not revisit the completed prefix. Every prerequisite occurrence still compares its modification time after the update check, including repeated references to a member whose container is absent. |
| Archive timestamp reads and pruning diagnostics | `src/remake.c`, `update_goal_chain`, `update_file`, `update_file_1` and `check_dep` | Repeated graph visits in the same consideration pass can emit a pruning diagnostic. A later timestamp read for a settled prerequisite does not enter the graph again. Original controls repeat real prerequisites with and without an archive and hold a child across an observed parallel wait during both goal updates and Makefile rebuilds. |
| Grouped archive prerequisite database lookup counts | `src/remake.c`, `update_file_1` and `f_mtime` | The first prerequisite pass updates inputs from the selected target and its grouped peers. The final timestamp comparison reads only the selected target’s inputs. An absent archive requires another container lookup on each such read. |
| Reused archive query verdicts | `src/remake.c`, `update_file_1`, `check_dep`, and `f_mtime` | The next prerequisite edge reads the clock before the update check and again inside the check even when the query verdict is already known. An absent container leaves the archive member clock unchecked and both reads look up the container. |
| Parallel archive inputs and keep-going queries | `src/remake.c`, `check_dep` and `update_file_1` | The dependency check rereads a completed member on a new edge during parallel traversal. A serial keep-going query also performs the edge change comparison after its question verdict. An absent archive leaves each read without a cached member time. |

The Rust changes and regression programs for this follow-up were written for
rmake. No GNU implementation or test material was copied or translated.

No persistent archive index or timestamp survives an invocation. The bounded
scanner/resource policy remains documented; arbitrary allocator behavior and
concurrent external mutation are not promised deterministic GNU parity. M4's
recursive HOME behavior and combined acceptance audit remain open at this commit;
general speed parity and persistent caching remain M8 work.
