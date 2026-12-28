# Test real-project builds

The integration suite compares GNU Make 4.4.1 and rmake on **21 pinned profiles
across ten projects**. Each profile uses the project's own Makefiles and
checks a specific build configuration. The
[manifest](../tests/integration/projects.json) is the authority for source
identities, arguments, watched files and expected executable output.

## Run a profile

From the repository root, prepare the sources and select an exact profile ID.

```sh
make bootstrap
make test-integration INTEGRATION_CASE=xxhash-0.8.3
```

Run `make bootstrap-integration` to verify cached source archives and download
any missing ones. It rejects a cached archive whose digest differs from the
pin. The test target builds the development candidate and verifies the GNU
reference before running the selected profile.

Run `make test-integration` without a selector for all profiles. Use `CANDIDATE`
and `ORACLE` to select other executable paths. The full optimized gate runs
through `make test-m4-release`, which is also included by `test-m5-release`.
The normal `test`, `check` and `ci` flows include integration checks. Selected
self-host flows run the xxHash and Lua cases through rmake's top-level Makefile.

For a focused reference-only check, use the runner without `--candidate`.

```sh
python3 tools/integration.py --case lua-5.4.9 \
  --report artifacts/integration/lua-oracle.json
```

This runs the reference twice and checks the independent expectations. To compare
an existing candidate, add `--candidate PATH`. The runner accepts repeated
`--case` options and rejects unknown IDs. A reference-only pass validates the
selected observations without qualifying a candidate.

When using a provisioned reference from another checkout, pass its executable
with `--oracle PATH` and its verified profile with `--oracle-profile PATH`.
Without the profile option, the runner uses the current checkout's profile.

To compare an alternate C compiler, select any combination of xxHash, zlib,
bzip2, Lua, GNU Patch, GNU gzip and GNU Make profiles. Supply the compiler
executable and name each profile explicitly.

```sh
python3 tools/integration.py --case xxhash-0.8.3 --cc /usr/bin/clang-19 \
  --case zlib-1.3.2 --case zlib-1.3.2-parallel-relink --case zlib-1.3.2-staged-shared \
  --case bzip2-1.0.8 --case bzip2-1.0.8-parallel-fifo \
  --case lua-5.4.9 --case lua-5.4.9-parallel-fifo \
  --candidate target/release/rmake --stop-on-unexpected-gnu \
  --report artifacts/integration/alternate-compiler.json
```

GNU gzip and GNU Make use the compiler selected by `configure`. For the other
profiles the runner replaces the compiler in the single `CC` operand.
Lua keeps its `-std=gnu99` flag through the recursive build under
both pipe and FIFO jobservers. The `--link-retry` campaign also accepts
an alternate compiler with explicit Lua profile selections. The `--mixed-lua`
campaign uses the pinned compiler. The report records the identity of the
chosen compiler and host tools and retains the original manifest.
Each comparison uses the same compiler for both GNU runs and
rmake. The xxHash profile retains its recursive clean and checksum checks.
Both bzip2 builds must pass the source rebuild and compression round trip,
including the four-slot FIFO build with target output synchronization.

For zlib, the runner also passes the selected compiler to `configure`. It
checks the generated `CC` and `LDSHARED` commands before starting either
Make engine. This covers the separate shared-library link and catches a
fallback to a static build. The upstream script splits the compiler path
into shell words and inserts it into a sed expression. For zlib, use a
resolved path containing only ASCII letters, digits and `_./+-`. Other
paths are rejected before the runner downloads a source or runs a compiler.

If an executable identity check fails, the runner replaces any existing
summary at the requested report path with a failed result. This happens
before it creates a raw record directory or starts a project build.

## Choose a profile

Parallel rows specify the jobserver transport and output synchronization mode.
All profiles use the C locale and the manifest's environment inputs. The
manifest also sets the default compiler. See [Run a profile](#run-a-profile)
for the profiles that accept `--cc`.

| Exact profile ID | Target and execution | Main behavior |
| --- | --- | --- |
| `xxhash-0.8.3` | `xxhsum`, serial | Object/executable rebuild and known empty-input hash. |
| `zlib-1.3.2` | `static`, serial | Static library and executable rebuild with compression round trip. |
| `zlib-1.3.2-parallel-relink` | `static`, three FIFO slots, target synchronization | Recover a missing archive and relink both consumers without recompiling objects. |
| `zlib-1.3.2-out-of-tree` | `static`, serial, separate build directory | Resolve relative prerequisites through `-C` and recover from missing source. |
| `zlib-1.3.2-staged-shared` | `all`, two pipe slots, target synchronization | Static/PIC builds, staged installation, uninstall and reinstall with shared-library checks. |
| `lua-5.4.9` | `linux`, two pipe slots, recursive synchronization | Recursive build, version-header rebuild and executable results. |
| `lua-5.4.9-parallel-fifo` | `linux`, four FIFO slots, recursive synchronization | The Lua build and rebuild through a shared FIFO jobserver. |
| `gzip-1.14` | `all`, serial | Recursive build and a header change observable in compressed data. |
| `gzip-1.14-parallel-fifo` | `all`, two FIFO slots, recursive synchronization | Parallel gzip build with exact recursive announcements. |
| `patch-2.8` | `all`, serial | Recursive build, version change and unified-diff application. |
| `patch-2.8-parallel-fifo` | `all`, four FIFO slots, recursive synchronization | Parallel Patch build and the same executable checks. |
| `gnu-make-4.4.1` | `all`, serial | Build GNU Make, change its version header and execute original stdin rules. |
| `gnu-make-4.4.1-parallel-fifo` | `all`, two FIFO slots, recursive synchronization | Parallel GNU Make build with exact recursive announcements. |
| `zstd-1.5.7` | `zstd-release`, serial | Recursive CLI build, no-op copy behavior and version-header rebuild. |
| `zstd-1.5.7-pipe-fallback` | `zstd-release`, four pipe slots, recursive synchronization | Indirect recursion falls back to a one-job compile with an exact warning. |
| `busybox-1.37.0` | `defconfig` | Configuration-only comparison with independent output digests. |
| `busybox-1.37.0-executable` | `allnoconfig`, then `busybox`, serial | Minimal executable configuration, build, no-op, rebuild and printf result. |
| `bzip2-1.0.8` | `bzip2`, serial | Static library and executable rebuild after editing a C source, then a compression round trip. |
| `bzip2-1.0.8-parallel-fifo` | `bzip2`, four FIFO slots, target synchronization | The same build and file checks with parallel recipes. |
| `sed-4.10` | `all`, serial | Recursive build, generated version rebuild, and text transformation. |
| `sed-4.10-parallel-fifo` | `all`, four FIFO slots, recursive synchronization | The same build and exact recursive announcements with parallel recipes. |

### xxHash and zlib

[xxHash v0.8.3](https://github.com/Cyan4973/xxHash/releases/tag/v0.8.3) is pinned
to commit `e626a72bc2321cd320e953a0ccf1584cad60f363`. Its profile watches
`xxhash.o` and `xxhsum` and checks the known empty-input XXH32 value.
After the header rebuild, the executable generates a checksum manifest for
filenames containing spaces and a backslash. It verifies the manifest, rejects
one changed file, and verifies it again after the original bytes are restored.
The upstream `clean` target runs three recursive cleanup commands. The edited
input and checksum files must survive while the watched build outputs disappear.
The rebuilt executable verifies the same manifest, and the report checks that
the manifest and both inputs kept their identities. The set of compiler
objects can vary with the host architecture.

Before cleanup, the xxHash profile also runs the upstream `xxhsum_and_links` target
with keep-going. A private directory obstructs the `xxh64sum` recipe while the
other aliases succeed. Removing the obstruction and retrying must create only
the missing link. All four aliases must select their own checksum algorithm
and preserve the executable and existing links.

After its clean rebuild, the xxHash profile also stages the upstream static
SDK in a disposable `DESTDIR`. A directory blocks installation of `libxxhash.pc`.
Keep-going must still stage the archive and public headers. Once the blocker is
removed, retrying only the pkg-config install target must preserve the generated
metadata, the built CLI, and the other staged files. A native client then
reports the versions from both the installed header and the staged archive.

The same xxHash profile exercises upstream `install_libxxhash`. A directory
blocks the unversioned linker alias after the versioned shared object and SONAME
link are installed. A targeted retry publishes the linker alias while retaining
the built library and the staged static SDK. A downstream client links with
`-lxxhash` and verifies that the loader selected the staged SONAME. It checks
the header and library versions and the known empty-input checksum. A no-op
must preserve the client and the complete SDK.

The upstream `test-cli-ignore-missing` target verifies ordinary checksums, a
manifest with both present and missing files, and a manifest with no files
available to verify. The recursive recipes use a byte-identical copy of the
rebuilt CLI and remove their temporary files. A subsequent `xxhsum` no-op
preserves the original build and the test copy.

The serial [zlib 1.3.2](https://zlib.net/) profile watches `adler32.o`, `libz.a`
and `minigzip`, then checks a compression/decompression round trip. Both serial
profiles append an original comment to their watched header to trigger a rebuild.

The serial zlib profile also stages the static archive, headers, manual, and
pkg-config file in a disposable `DESTDIR`. A directory blocks the final
`zlib.pc` removal. The upstream uninstall must remove the other four files
before reporting the obstruction. Removing the blocker and restoring the
original pkg-config file lets a second uninstall finish in the same stage.
Reinstall must reproduce the full package while preserving the build and
an unrelated staged file.

The parallel static zlib profile builds position-independent objects with
`-O0 -g0 -fPIC`. After the header rebuild and compression check, the runner
removes only `libz.a` from the disposable build. The next `static` invocation
must recreate the archive and update both `example` and `minigzip`. Their
timestamps must advance and be at least as recent as the restored archive.
The full tree must regain its original contents and modes. All object files
must keep their device, inode and timestamps. Another build must leave these
files, the archive and both programs untouched. The recovered program then
repeats the compression round trip.

The parallel static profile also builds the bundled MiniZip tools from their
upstream Makefile. A directory blocks the `minizip` link while keep-going
completes `miniunz` and the object files. Retry must link the missing tool while
preserving the completed tools and zlib build. The tools then create, list,
and extract a ZIP with a fixed input timestamp. The runner independently
checks the archive entry and payload, and a build no-op preserves the tools,
archive, and extracted file.

The out-of-tree zlib profile configures in `build/` and leaves the sources
in its parent directory. A what-if query selects `../adler32.c` from that
build directory. The command fails when the source is removed, while retaining
the build. Restoring it must run the planned object, archive and executable
recipes and pass the compression check again.

The shared zlib profile prepares a common `--shared --prefix=/usr` configuration.
It watches `adler32.lo`, `libz.a`, `libz.so.1.3.2` and `minigzipsh`. All installs
use the upstream target with `DESTDIR=stage LDCONFIG=:` inside the disposable
workspace. The [original witness](../tests/integration/zlib-staged-shared.py)
checks staged files, modes, relative symlinks and pkg-config metadata, then loads
the staged shared object for a binary compression round trip. Changing the
version header must rebuild the outputs and change the staged library's reported
version. The upstream `uninstall` removes the eight installed entries from that
same stage while keeping its directories, an unrelated staged file and the
build outputs. A reinstall must restore the staged payload and pass the shared
library round trip again. Retained regular files must keep their identity and
timestamps through both steps.

The native AArch64 glibc and x86-64 dynamic musl jobs run the staged shared
zlib profile with their optimized Make engines and retain the raw comparison
records. The host C compiler builds the staged library.

### Build a client with the staged zlib shared library

Run `make test-integration-zlib-shared-consumer` to build and run a
C client against the installed headers and shared library. The client uses
explicit paths into the stage for headers and linking. Its runtime search
path is relative to the executable. The client checks that the loaded
zlib symbol resolves to the staged library before reporting its version.

After the upstream version edit and reinstall, the original executable
must keep its inode, bytes and timestamp. It must report the original
compiled header version and the updated shared library version, while
still resolving the library in the stage. The compiler-generated header
dependencies then trigger recompilation and relinking. The rebuilt client
reports the new version for both. The final no-op preserves the client
outputs and installed inputs.

The report defaults to `artifacts/integration/zlib-shared-consumer-development.json`.
Use `INTEGRATION_ZLIB_SHARED_CONSUMER_REPORT` to select another path.

### Staged installation failure and retry

Run `make test-integration-install-retry` for a separate check of
`zlib-1.3.2-staged-shared`. The target writes
`artifacts/integration/install-retry-development.json`. Use
`INTEGRATION_INSTALL_RETRY_REPORT` to change the path. This check is opt-in.
For a direct run, use `python3 tools/integration.py --install-retry` and
add `--candidate PATH` to compare rmake. To try a different compiler, also
pass `--case zlib-1.3.2-staged-shared --cc PATH`.

After uninstall, the runner replaces the empty `stage/usr/include` directory
with an ordinary file. The next install copies six entries before reaching
the headers. The upstream recipe ignores the failed `mkdir`, then stops at
the failed `cp`. The gate requires Make status 2, the normal library install
output and the exact C-locale diagnostics from GNU coreutils and Make. It
compares the full partial installation, including the untouched blocking
file and the unrelated file under `stage/usr/lib`. An unexpected GNU result
stops the comparison before another phase or engine runs.

Removing only the blocker must let the same install restore all eight
entries. A subsequent `all` must preserve the bytes, modes, identities and
timestamps of the recovered files and links. The final smoke check loads the
staged shared object and verifies its changed version and compression round
trip. The report includes the failed install's full filesystem, the blocker's
metadata and the staged payload's metadata before and after the no-op.

The default shared profile also runs zlib's upstream static and shared tests
after staged reinstall. A truncated `libz.so.1` entry remains in place on an
ordinary build. With keep-going enabled, the shared test reports the loader
failure and the static test succeeds. Rebuilding the versioned library must
restore both library links and both shared executables. The recovered shared
test must pass with the static build and staged files preserved.

### Build a client with the installed zlib archive

Run `make test-integration-zlib-consumer` for an additional check of
`zlib-1.3.2-staged-shared`. Its report defaults to
`artifacts/integration/zlib-consumer-development.json`. Override
`INTEGRATION_ZLIB_CONSUMER_REPORT` to retain another run. To use a different
compiler, run the integration tool with `--zlib-consumer`,
`--case zlib-1.3.2-staged-shared` and `--cc PATH`.

The x86-64 dynamic musl job also runs this campaign and retains a separate
report. The Make engines use the verified musl profile, and the host C
compiler builds the staged library and client.

The [client Makefile](../tests/integration/zlib-consumer/Makefile) runs in
its own directory with the project's compiler and two-slot pipe jobserver.
It links the installed `libz.a` by path. The compiler generates `check.d`,
which must name both staged headers. That file supplies the only header
prerequisites. The [client](../tests/integration/zlib-consumer/check.c)
prints both versions and the CRC-32 of `123456789`, which must be `cbf43926`.

After the upstream version edit and reinstall, the old client must still
report `1.3.2` for both versions. Building it again must recompile the object
and relink the program, which must now report `1.3.2-rmake` twice. The runner
checks that the installed archive, object and executable changed, then
requires a silent no-op with identical workspace contents and unchanged
input and output metadata. This separate campaign stops on the first
unexpected GNU observation.

The native AArch64 glibc job runs the client campaign with both the
development and optimized Make engines and retains a separate report for each
build. The host C compiler builds the staged library and client.

### bzip2

The parallel FIFO profile also runs the release Makefile's six sample
comparisons. A directory at `sample2.tst` blocks the fifth sample. The
keep-going build must retain the first four sample outputs and finish the
independent `bzip2recover` executable. Removing the blocker must let the
same build tree reproduce all six release samples byte-for-byte while
preserving the compressor, static library, and recovery tool. A subsequent
query must report the repeatable test recipe out of date and preserve the
outputs.

The [bzip2 1.0.8 release](https://www.sourceware.org/bzip2/downloads.html)
builds with its original Makefile. Both profiles watch `bzlib.o`, `libbz2.a`,
and `bzip2`. An edit to `bzlib.c` must rebuild all three, and a separate
smoke command compresses and decompresses known text. The source archive was
verified against the publisher key `EC3CFE88F6CA0788774F5C1D1AA44BE649DE760A`.

The serial bzip2 profile also builds the upstream shared library in a separate
directory of PIC objects. Blocking the SONAME link must fail after both ELF
outputs have been produced. The retry must relink both outputs and create the
SONAME link while preserving the PIC objects and original static build. The
shared executable must load the local library and produce the same compressed
bytes as the static executable.

The serial bzip2 profile also runs upstream `make install` with a private
absolute `PREFIX`. A directory blocks the last generated manual alias,
`bzcmp.1`, after the executables, shell aliases, archive, headers, and earlier
manuals have been installed. The retry must complete the same staged package.
The installed compression tools and shell aliases then check a round trip,
a literal search, and a comparison. A build no-op preserves the package,
the original binaries and objects, and an unrelated staged file.

The parallel FIFO profile also builds the upstream `bzip2recover` target, removes
the executable and relinks it from the retained object. The restored command
extracts the two compressed streams from the unmodified release `sample2.bz2`.
The compressor decodes both streams in order and checks their combined bytes
against `sample2.ref`. A subsequent no-op preserves the build and recovered
streams.

### Lua

Both [Lua 5.4.9](https://www.lua.org/ftp/) profiles build through the original
recursive Linux target. They watch `src/lapi.o`, the deterministic static library,
and the `lua` and `luac` executables. A single version fragment in `src/lua.h`
changes before the rebuild. Fresh and rebuilt Lua executables must sort an
independent input and print the expected result with their respective versions.
Silent mode provides stable output while preserving every observed byte.
The pipe profile also removes the rebuilt `src/lua` in the disposable build
tree and reruns the upstream `linux` target. It checks that the executable is
recreated with the same bytes and mode and passes the same smoke test.

In the recovered `src` tree, `-q -W liblua.a lua` must report that the
interpreter needs a relink. A dry run with `liblua.a(lapi.o)` before `lua`
reads the archive's physical timestamp. The deterministic member date is
zero, so the plan must contain exactly `ar rcsD liblua.a lapi.o`. The
recovered interpreter already follows the archive and must stay current.

Two more dry runs use `-f src/Makefile` from the project root with
`-W liblua.a` and a two-object `BASE_O`. With `VPATH=src`, reading the
member finds the library in `src` but leaves the local library missing.
The plan must include the member command, the project's archive recipe
and `ranlib`. Adding `GPATH=src` keeps the searched name and plans only
the member update to `src/liblua.a`.

Three further `GPATH` runs mark `src/lcode.o` newer. With `-W liblua.a`,
visiting the member first must now plan the archive recipe and `ranlib`
for `src/liblua.a` too. An earlier goal for `liblua.a` or `-o liblua.a`
keeps that file complete. Only the member command remains in those two
plans. The gate records all seven commands and checks that the recovered
interpreter is untouched.
The library, companion `luac` executable and existing object files must retain
their identity and timestamps.

The FIFO smoke also uses the two built `luac` executables to compile the
same original script into stripped bytecode. Their chunks must be identical.
The rebuilt Lua runs the stock chunk, and a retained stock interpreter runs
the rebuilt chunk. Each load checks the sorted values and the version of
the interpreter that ran it.

The native AArch64 glibc job runs both Lua profiles with the optimized rmake
build and uploads the reports for the pipe and FIFO comparisons.

The default pipe profile also checks the upstream `make local` workflow.
A recursive dry-run must use the inner `INSTALL_TOP` and leave the tree
unchanged. A directory blocking `liblua.a` fails the install after the
binaries and headers are staged. The retry completes the staged SDK and
builds a separate C client against its installed headers and static archive.
The client and the staged Lua must run, and the statically linked client
must still run after `make uninstall` removes the staged files.

The FIFO profile stages the stock Lua package using upstream `make install`.
After the version rebuild, `install TO_BIN=luac` updates the staged compiler
while preserving the stock interpreter and a user module. The refreshed
compiler generates a chunk that the stock interpreter must still load.
`install TO_BIN=lua` then updates the interpreter while preserving the
compiler and generated chunk. The new interpreter loads the same user module
from the staged path, and a build no-op preserves the package.

### Mixed recursive Lua archive failure and retry

Run `make test-integration-mixed-lua-archive-retry` for a separate FIFO
failure in the Lua build. A directory blocks `liblua.a`, so the real
archiver fails at the inner Make. Both existing executables must run with
the archive blocked, and all objects must keep their bytes and identity.
After the directory is removed, the archive and both executables must be
recreated with their original bytes. The report checks their newer clocks,
an unchanged no-op, both executable smokes, and the recursive handoffs in
each direction.

### Recursive link failure and retry

Run `make test-integration-retry` to exercise a failed link under both Lua
jobservers. This separate check also runs in `test`, `check` and the optimized
gate. It writes `artifacts/integration/retry-development.json` or
`artifacts/integration/retry-optimized.json`. To select one profile, run
`python3 tools/integration.py --link-retry --case lua-5.4.9 --candidate target/debug/rmake`.

To check both retry profiles with a different compiler, name both explicitly.

```sh
python3 tools/integration.py --link-retry --cc /usr/bin/clang-19 \
  --case lua-5.4.9 --case lua-5.4.9-parallel-fifo \
  --candidate target/release/rmake --report artifacts/integration/lua-clang-retry.json
```

After a successful build, the runner removes only `src/lua` in its disposable
workspace and repeats the recursive build with `CC=/usr/bin/false`. The link
must fail with status 2, empty stdout and the exact three diagnostics from
the nested makes. The executable must remain absent. The retry uses the
compiler selected for the initial build and must restore the complete build.
All objects, the library and `luac` must keep their identities and
timestamps through both attempts. A no-op and a sorting and version check follow.
Each phase records the full filesystem and process result. An unexpected GNU
result stops the comparison before another engine runs.

### Mixed recursive Lua builds

Run `make test-integration-mixed-lua` to alternate Make engines inside the
upstream Lua build. The target writes
`artifacts/integration/mixed-lua-development.json`. Override
`INTEGRATION_MIXED_LUA_REPORT` to select another report. To exercise just the
FIFO profile with an existing optimized candidate, run

```sh
python3 tools/integration.py --mixed-lua --case lua-5.4.9-parallel-fifo \
  --candidate target/release/rmake --report artifacts/integration/mixed-lua-fifo.json
```

The x86-64 dynamic musl job runs this campaign with its verified GNU Make
and rmake executables. The Lua programs use the host C compiler, and the
recursive probe uses the host Python interpreter. The job retains the
mixed comparison separately from the ordinary Lua reports.

Both the two-slot pipe profile and four-slot FIFO profile run by default
in this separate campaign. The runner compares two all-GNU runs, a GNU
parent calling rmake and then GNU, and an rmake parent calling GNU and
then rmake. Omitting `--candidate` runs only the two all-GNU controls.
The same pinned compiler and the original upstream Makefiles are used
throughout.

The `MAKE` command-line assignment selects a
[probe](../tests/integration/lua-submake.py) in the disposable workspace.
At each recursive call it records the selected executable, `MAKELEVEL`,
arguments, `MAKEFLAGS` and live jobserver identity, then executes the
selected engine in place. The gate checks assignment order, job count,
recursive output synchronization and the same jobserver across both levels.
It checks the access modes of descriptors 3 and 4 for the pipe. For the
FIFO it checks the owning process group's path, file type and mode 0600.
The report retains the actual paths, device and inode numbers under
`submakes` for each phase. The probe never reads a token.

Each run performs the link failure, retry, no-op and smoke checks above.
It then invokes Lua's own `test` and `clean` targets. The first must report
the pinned version. The second must restore the complete pre-build tree.
A fresh recursive build must reproduce the original files and modes.
Another no-op must preserve the object files, archive and both executables,
including their identities and timestamps. The rebuilt interpreter must
pass the version and sorting check again. An unexpected GNU observation
stops the campaign before another engine starts.

The native AArch64 glibc job runs both jobserver profiles with the development
and optimized Make engines using a temporary directory with spaces in its
name. Its reports capture the FIFO path and its escaped spelling in
`MAKEFLAGS` at both recursive levels.

### GNU gzip, Patch and Make

[GNU gzip 1.14](https://lists.gnu.org/archive/html/info-gnu/2025-04/msg00007.html)
uses a common configure preparation with dependency tracking. The profiles build
through `lib` and the top-level executable targets and watch `zip.o` and `gzip`.
Both GNU gzip profiles accept `--cc` with an explicit case selection. A private
compiler launcher lets configure use the selected executable even if its path
has spaces. The build uses the generated compiler binding, including any C
dialect option selected by configure. The report records that binding and
requires it to agree in the root, library, and tests Makefiles.

The `tailor.h` change replaces the compressed frame's Linux OS byte `3` with
`255`. Executable checks verify both values and a nonempty round trip. The
parallel profile also requires the exact upstream recursive announcements.
After the versioned executable check, the FIFO build edits the root Makefile
template. A query must regenerate the Makefile and report stale ordinary goals.
The dry-run must plan the version source and executable rebuild without writing
either. A directory then blocks the version source, and touch mode must report
the failure while preserving the build. A normal retry must recreate the
version source and relink gzip. The following query and executable check must
leave the recovered build unchanged.

Run `make test-integration-staged-gzip` to install the rebuilt serial profile
in a disposable `DESTDIR=stage`. The gate checks all 25 installed files
against their built inputs, including the `gunzip` and `uncompress` hardlink
and the executable and manual modes. It runs `gzip`, `gunzip`, `zcat` and
`uncompress` with only the staged directory on `PATH` and checks the rebuilt
frame and recovered payload. Uninstall must preserve the build and an
unrelated staged file. Reinstall must reproduce the package and pass the
installed command checks again. The pinned upstream install hook requires a
staging path without spaces.

The serial gzip profile also rebuilds `zgrep` and `zdiff` through the upstream
`.in` suffix rule. A blocked `zgrep-t` makes the recipe remove the stale
script and fail while keep-going regenerates `zdiff`. Retry must create only
`zgrep`. Both generated scripts must report the updated version and run
against compressed input with the existing gzip executable.

The serial gzip profile also runs the upstream `install-exec` and
`install-exec-hook` targets in a disposable stage. A private link command
rejects the hard-link attempt for `uncompress`, so the hook must fall back to
a relative symbolic link to the installed `gunzip`. Running the original hook
again with the host link command must restore the hard link to the same
`gunzip` inode. Both forms must decompress a frame produced by the staged
rebuilt `gzip`, and a build no-op must preserve the installed commands.

The gzip FIFO profile also refreshes the compressed manual using the upstream
`gzip.doc.gz` rule. A blocked temporary destination must preserve the previous
archive after the rendered document changes. The test fixes the input mtime
and uses `-W gzip.doc` to schedule compression. The upstream `check-local`
target then regenerates the archive and runs gzip’s documentation and
compression comparisons. The runner independently decompresses the new archive
and checks its contents and timestamp. A query and no-op build preserve the compressed document and
the gzip build.

[GNU Patch 2.8](https://lists.gnu.org/archive/html/info-gnu/2025-03/msg00014.html)
configures once per profile and builds through `lib`, `src` and `tests`. It watches
`src/version.o` and `src/patch`. A version definition in `config.h` changes before
the rebuild. Both resulting executables must report the expected version and
apply a unified diff to produce the expected file. The parallel profile retains
exact directory announcements. After the version edit and executable check, it
removes the generated `config.h`. The next build must recreate the header
through `config.status`, rebuild the original Patch executable and preserve
the configured Makefiles. The report checks the exact appended configure log,
the regenerated file clocks, and the unchanged final no-op and executable
check. The x86-64 dynamic musl job runs this FIFO
profile with musl GNU Make and rmake and retains the full comparison report.
The project executable uses the host compiler, and recipes use the host shell.

The serial GNU Patch profile also exercises the upstream `install-strip`
release target. A controlled strip failure after the executable is copied to
its temporary destination must preserve the working staged package and clean
up the temporary copy. Retrying with the host strip tool must produce the
same executable bytes as an independent strip of the built program. The
staged executable then applies the original smoke-test patch, and a normal
build no-op preserves the source build and stage.

Both GNU Patch profiles accept an explicitly selected compiler. The runner
passes the compiler to `configure` and checks the generated `CC` setting in
the top-level, library, source and test Makefiles before starting either
Make engine. The compiler path uses the same character set as zlib.

```sh
python3 tools/integration.py --cc /usr/bin/clang-19 \
  --case patch-2.8 --case patch-2.8-parallel-fifo \
  --candidate target/release/rmake --stop-on-unexpected-gnu \
  --report artifacts/integration/patch-clang.json
```

The Patch FIFO build also installs into an absolute `DESTDIR` containing a
space. A file blocks the staged `bin` directory, so recursive `make -k install`
must report the error and still install the manual. An `install-exec` retry
must stage the executable and retain the manual's identity. The staged
executable applies the same patch before `uninstall` removes both staged files.

The GNU Make profiles use the same release archive as the pinned reference,
with their own dependency-tracking configuration and Guile/NLS disabled.
The FIFO profile checks upstream `clean` followed by a rebuild in the same
configured tree. Cleanup must remove the build products while preserving
the edited configuration, dependency files and directory stamps. The rebuilt
executable must reproduce the previous bytes and pass the smoke check again.
They watch `src/version.o` and `make`. Changing `PACKAGE_VERSION` in `src/config.h`
must rebuild both outputs. The fresh and rebuilt executables report their
respective versions and execute a small original Makefile from stdin. Here the
built GNU executable is an integration output checked by the suite. The parallel
profile also compares the `lib`, `po` and `doc` announcements.

To compile GNU Make itself with another compiler, select either or both
ordinary profiles.

```sh
python3 tools/integration.py --cc /usr/bin/clang-19 \
  --case gnu-make-4.4.1 --case gnu-make-4.4.1-parallel-fifo \
  --candidate target/release/rmake --stop-on-unexpected-gnu \
  --report artifacts/integration/make-clang.json
```

A private launcher preserves paths with spaces. The top-level, library and
documentation Makefiles must agree on the launcher and any C dialect option
selected by `configure`. The serial build retains all compiler warnings.
With an explicit compiler, the FIFO build adds `-Wno-string-compare` to
`CFLAGS` because Clang diagnoses the upstream `streq` macro in parallel
compilations. The FIFO comparison requires empty stderr.

For each phase, `compiler_calls` in the raw record contains the working
directory relative to the build root and every argument to the launcher.
The runner sorts the calls to allow parallel completion in either order.
Both the fresh build and the version rebuild must compile every object under
`src` and `lib` exactly once and link `make` with `src/version.o` and
`lib/libgnu.a`. The other phases must issue no compiler calls. Each driver's
calls must match the first GNU run, including repeated arguments.

Run `make test-integration-gnu-sdk-module` to check a downstream native module
against the pinned GNU Make SDK. After the version rebuild, the upstream
install targets stage just `make` and `gnumake.h`. The module build must
generate a dependency on that staged header, and a repeated build must
preserve the module and its inputs. The staged GNU Make and the selected
driver both load the same module and check its callback result and
`.LOADED` entry. The SDK stays in the disposable stage.

The SDK campaign runs the serial and FIFO GNU Make profiles. The FIFO profile
also updates the public header in its source tree and stages it through
upstream `install-includeHEADERS`. A query must recognize the changed header
and the retained module must still report its original result. The next build
must recompile and relink using the generated dependency on the staged header.
The staged GNU Make and the selected driver must both report the new header
value, and a final no-op must preserve the refreshed files. With
`--gnu-sdk-module`, the `--cc` option selects the module compiler alone.
The SDK build keeps `/usr/bin/cc`. For example, pass `--gnu-sdk-module
--case gnu-make-4.4.1-parallel-fifo --cc /path/to/cc` to `tools/integration.py`.

The native AArch64 glibc job runs the ordinary GNU Make FIFO integration
profile with the optimized rmake build and retains the comparison report.

In the GNU Make FIFO profile, the upstream documentation recipe also updates
`version.texi` from a controlled source date. A directory blocks the final
`stamp-vti` copy. The failed recipe must leave the generated version file and
remove its temporary files. Retry must create the stamp without rewriting the
version file. Subsequent query and build invocations must preserve both files
and the shipped Info manual.

Run `make test-integration-mixed-patch` to alternate GNU Make and rmake at
each recursion depth of the pinned GNU Patch FIFO build. Two repeat GNU runs
establish the reference before the mixed runs start with each engine in turn.
The report retains the seven handoffs from each fresh build, no-op, and
version rebuild. Each handoff must use the selected binary, directory,
target, and exported flags, and share the original private FIFO. The
campaign compares the full build streams and filesystem and verifies the
watched timestamps and both executable checks.

The serial profile also installs the executable as `gmake` using upstream
`program_transform_name`. A file in place of the manual directory makes
`install-man1` fail while preserving the executable. The retry installs
`gmake.1`, and `uninstall-man` must remove only that page. The installed
`gmake` runs the version and rule checks with the page absent. Reinstalling
the manual and running a build no-op preserve the staged executable and
the original build.

### GNU sed

[GNU sed 4.10](https://lists.gnu.org/archive/html/info-gnu/2026-04/msg00009.html)
uses the upstream `all` target after configuration. Both profiles watch
`sed/version.o`, `sed/libver.a`, and `sed/sed`. The no-op preserves all three
timestamps. Changing `PACKAGE_VERSION` in the configured Makefile must
regenerate the version source and rebuild the outputs. The fresh and rebuilt
executables must report their expected versions and perform the same
substitutions on an independent input. Both profiles check the build's exact
recursive announcements. The source archive matches the published SHA-256 and
the signature from key `155D3FC500C834486D1EEA677FD9FCCB000BEEEE`.

The native AArch64 glibc and x86-64 dynamic musl jobs run the serial profile
with the optimized rmake build and retain the comparison report and raw records.
Both profiles build sed with the host C compiler and recipe shell.

### Zstandard and BusyBox

[Zstandard 1.5.7](https://github.com/facebook/zstd/releases/tag/v1.5.7) builds its
CLI through the recursive `zstd-release` target. Its hash-based copy check must
preserve the published binary's timestamp on a no-op. Changing the version in
`lib/zstd.h` must rebuild `programs/zstd` and change its reported version. Both
versions compress and decompress the same independent input.

The pipe fallback profile starts with four job slots and recursive output
synchronization. The programs Makefile expands its inner make command through
a variable, so the innermost make receives no pipe jobserver and compiles with
one job. Fresh, no-op and header-rebuild phases require the exact jobserver
unavailable warning on stderr. Both executable checks require empty stderr.

The BusyBox configuration profile compares the original `defconfig` target.
Independent digests cover the anchored configuration stream, `.config` and
`.kernelrelease`. The executable profile instead runs `allnoconfig` under each
engine, verifies the configuration and enables only `BUSYBOX`, `PRINTF` and
`SHOW_USAGE`. It checks the complete no-op snapshot, a rebuild after changing
`include/platform.h`, newer `busybox` and `coreutils/printf.o` timestamps, and
exact output from `./busybox printf`.

The native AArch64 glibc and x86-64 dynamic musl jobs run the executable
profile with the optimized Make engines and the host C compiler and shell.
They retain the configuration, rebuild clocks and executable check alongside
the raw streams and filesystem.

## Understand the comparisons

Each selected profile runs GNU Make twice, then the candidate, at the same reset
path. Source extraction is fresh for each profile. A configure step, when needed,
runs once and becomes common frozen input, including its complete log.

Executable profiles compare a fresh build, a no-op, a header-triggered rebuild
and an executable check. Profiles with a semantic header change also check the
fresh executable. The staged zlib profile installs after each build and checks
uninstall and reinstall after the header rebuild.
BusyBox `defconfig` compares configuration only, retaining the common input and
all filesystem changes.

Each phase compares raw stdout/stderr, status, process limits, cleanup and
filesystem bytes, types, modes and link relationships. Executable profiles also
require real ELF/archive outputs and exact executable results. Every invocation
must succeed within its bounds and leave no background processes. A matching failure
or incomplete sequence cannot pass.

Watched output timestamps must remain unchanged on the no-op and become strictly
newer after the header change. These are relationships within each run. Absolute
wall-clock timestamps are not compared across engines. Date, PID, path, compiler,
recipe and filesystem output remain intact. The manifest selects explicit
compiler, archive and linker inputs for reproducibility.

The runner executes reviewed upstream code with the user's permissions. Process
and output limits do not create a filesystem or network security sandbox.
Installs are staged inside the workspace. The BusyBox executable profile permits
8,192 snapshot entries and 48 MiB of total file data. Shared per-file, source and
subprocess limits continue to apply.

## Read reports and retained evidence

`make test-integration` writes its summary to
`artifacts/integration/development.json`. The optimized acceptance gate writes
`artifacts/integration/optimized.json`. Direct invocations can select another
path with `--report`. Raw observations are stored beside the report in a unique
`*-raw-*` directory.

Check the overall `passed` field, each project's `passed`, per-run `errors` and
paired `differences`. An archive or GNU reference verification failure replaces
an existing summary with the requested profiles and rejection reason. Earlier
raw bundles keep their own paths. A common configure failure puts the project
and its raw preparation record in the current summary.

A prepared comparison also records the manifest, executable identities,
compiler/binutils/shell identities, host profile, runtime path and harness hashes.
The report and raw parts retain the common input, preparation logs, each phase's
streams and filesystem observations, and timestamp witnesses. Preserve the report and
its associated raw directory together when reporting a difference. To restore
a part from a moved or downloaded report, call
`integration_records.restore(part, base=report_path.parent)`. The part's
`bundle_path` locates the record within that directory layout.

[Record storage](../tools/integration_records.py) deduplicates full file bytes by
digest and reconstructs each original JSON record with integrity checks.
Comparisons use complete observations before storage. Repeated campaigns do not
increase the number of qualified profiles.

The immutable [history](../tests/integration/history/index.json) retains the
original plan, source discovery, prototype, development and optimized runs, and
harness sources. The [qualification index](../tests/integration/qualification/index.json)
adds the final original Makefile-driven campaigns. The
[Lua qualification](../tests/integration/lua-qualification.json) and
[semantic rebuild records](../tests/integration/lua-semantic-rebuild.json) retain
that follow-up's full observations. Earlier records remain unchanged, including
the failed archive-decoder experiment and its correction. Failed research earns
no compatibility credit.

## Source provenance and scope

The manifest pins archive URLs, SHA-256 values, extracted license digests and
source identities. Cached archives are verified before reuse. Acquisition retries
transient DNS, connection and selected HTTP failures up to three times per URL.
A configured fallback can handle a permanent HTTP failure. Size or integrity
failures stop without publishing an archive. Warm source verification preserves
the existing cache.

The BusyBox archive uses the [publisher's release](https://busybox.net/downloads/busybox-1.37.0.tar.bz2)
and [SHA-256](https://busybox.net/downloads/busybox-1.37.0.tar.bz2.sha256).
GNU Patch's source verification recorded archive SHA-256
`308a4983ff324521b9b21310bfc2398ca861798f02307c79eb99bb0e0d2bf980`
and detached-signature verification against signer
`259B3792B3D6D319212CC4DCD5BF9FEB0313653A`. The
[release announcement](https://lists.gnu.org/archive/html/info-gnu/2025-03/msg00014.html),
[archive and signature](https://ftp.gnu.org/gnu/patch/) and
[GNU release keyring](https://ftp.gnu.org/gnu/gnu-keyring.gpg) retain the source
references. The normal runner verifies the pinned archive and license digests.

Upstream projects and retained source observations keep their own licenses and
notices under the [provenance policy](licensing.md). Integration profiles are
counted separately from ordinary curated Makefiles. Broader compiler, project,
jobserver and output combinations remain part of
[M6 acceptance](m3-m6-audit.md#integration-and-performance). These functional
checks provide compatibility evidence for their selected Linux toolchains.
Performance requires separate measurements. The harness caches verified source
archives only. Persistent engine caching and its correctness criteria remain
[M8 work](implementation-plan.md#milestones-and-exit-criteria).
