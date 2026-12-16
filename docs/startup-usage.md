# Startup syntax errors and usage

The startup decoder reports a malformed argument when it reaches the argument,
then continues with that source's later flags and definitions. A syntax error
ends startup after the source completes, before later sources, deferred eval,
or the Makefile reader. Immediate definitions can still perform effects. GNU
Getopt errors identify explicit argv by its original bytes; Make-generated
operand errors use the Make program name. A separate already-supported fatal
debug or output-sync validation does not print usage.

Empty `-C` and `-f` operands are rejected before filename preparation. A path
that exhausts its `./` components uses the same canonical fallback as the
filename helper, without indexing the original buffer past its bounds. An
explicitly empty `-j` operand is distinct from bare `-j`.
An unescaped trailing space or tab in inherited startup flags can supply an
empty operand. A required option reports the corresponding localized
empty-argument diagnostic within that argument source.
An attached value with an empty long option name, such as `--=value`, is
rejected as an argument to the option named `--`. A bare `--` ends option
decoding. Getopt diagnostics and usage write directly to stderr. An
unrecognized option alone does not start directory reporting under `-w`,
including when the inherited output mode is `recurse`.

Each inherited source applies its validated output mode before checking the
mutex and expanding the next source. A line or target mode can therefore
suppress process directory reports during `MAKEFLAGS` expansion. The reader
spool opens only after both inherited sources have completed. A bad job
count in `MAKEFLAGS` still prints its diagnostic before usage.

With inherited `-Oline` or `-Otarget`, explicit argument effects and Make's
option diagnostics share that spool. For example, `MAKEFLAGS=-Otarget make -j0`
prints usage before the job count diagnostic. A subsequent debug or mode
validation failure joins the same spool. The final validated mode controls
directory reporting for a failed mutex open. A failed `-C` shares any active
reader spool with earlier output, using the published startup directory.

When explicit `-Onone` or `-Orecurse` closes an inherited spool, draining it
does not itself start a process directory report. With `-w`, none mode still
frames the spool and recurse mode leaves it unframed. A later diagnostic
can start a process report in the selected directory.

A startup exit after `-p` and `--version` uses the database's commented
version header. The header appears once across the requested version output
and the database dump, including when an invalid debug selection stops startup.
When a startup syntax error writes usage to a pipe shared by stdout and stderr,
the usage text precedes the buffered version header and database dump.

`make test-startup-usage` checks 99 original cases in C and French, including
ordered effects, startup source boundaries, raw argument bytes, zero and empty
job counts, directory normalization and full stderr. An empty shuffle operand
prints the full usage output. Later explicit assignments can still run in the
same argument source. An inherited error stops startup before explicit arguments. The version control only
permits the expected cosmetic stdout banner from a separate version invocation.
A rejected debug or output-sync mode and a failed mutex open preserve a
version request and the effects from the completed source. An invalid
inherited selection stops before the next source expands. A failed expansion
preserves version requests from previously decoded sources. The test
runs GNU Make 4.4.1 twice under the same invocation path as rmake and compares
all owned filesystem changes. Use `STARTUP_USAGE_CASE=empty-directory-then-assignment`
for a focused run.

The 4.4.1 release's `src/main.c` (`print_usage`, `decode_switches`, and
`decode_env_switches`) was inspected for argument and publication order. The
GNU usage message keys and option wording are declarative compatibility data,
observed from the verified executable and matched to the attributed release
catalogs. The implementation and test fixtures are original and never execute
GNU at runtime. Localized Make messages use the active catalog and checked
formatting. Localized libc getopt catalogs beyond the tested host remain an
independent profile requirement.

`make test-runtime-option-values` separately compares 35 exact cases for
empty string and invalid job count notices, ordered immediate and passive
assignments, contextual HOME includes, raw style names, and actual pool
creation. Live value errors preserve the earlier selection and continue,
while the same argv errors print usage. An unknown jobserver style is
reported only when make attempts to create a pool. Numeric job operands use
the observed unsigned 32-bit bound, including leading blank handling.

## Host libc option diagnostics

The glibc GNU Make 4.4.1 reference delegates lexical option diagnostics to
`getopt_long`. Those lines use the active message locale and the
`libc` domain. GNU Make's usage text and value diagnostics still use the
Make catalog. The startup decoder supplies the exact original invocation
name, or an empty name for an inherited option source. Long-option
templates receive the option prefix and operand as separate arguments.
Malformed argv bytes are retained.

rmake uses public `dgettext` for those specific templates and applies the
existing checked byte formatter. glibc provides the libc catalog and
native locale and domain bindings take effect at publication. The
compatibility Make catalog continues to use its own binding.

The pinned dynamic musl reference builds GNU Make's bundled Getopt. In the C
locale it prints short option letters without quotes, uses `illegal option`
when `POSIXLY_CORRECT` is present, and prints the full ambiguous long option
without a list of possibilities. The musl profile compares these diagnostics,
including an inherited error with an empty invocation name.
For a missing operand, bundled Getopt preserves the abbreviated option
spelling. The glibc diagnostic uses the canonical name.

`make test-startup-usage` includes ten comparisons with an original native
constructor and a test-owned libc catalog. The cases cover C, French
`LC_MESSAGES` on a private UTF-8 locale, inherited option sources, raw
option bytes, and reordered catalog fields. They check the complete
usage transcript, both output streams, status and file effects. The
optimized acceptance flow runs the same comparisons. Each run verifies
its locally bootstrapped GNU executable against that build's profile and
records the original observation's executable separately. The catalog,
locale data, fixture and complete expected usage remain fixed.

Independent verification used the French `libc.mo` from Ubuntu Noble
`language-pack-fr-base` version `1:24.04+20240419`. The archive's signed
`InRelease` authenticates the package index and the downloaded package.
The checked catalog SHA-256 is
`716d8d95928401c9eed84ffcbbde676c0dac79af97582e0a710d05a925bf93fe`.
[Ubuntu package and catalog listing](https://packages.ubuntu.com/noble/all/language-pack-fr-base/filelist)
