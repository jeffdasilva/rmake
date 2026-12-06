#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
"""Exact deterministic GNU2 implicit search and intermediate debug output."""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import subprocess
import tempfile

import conformance as h
import locale_data
import nls_diagnostics
import oracle

INPUT_TIME = 1600000000000000000
COPY = b'\n\t@cp $< $@\n'
SOURCE = b'source\n'
SIMPLE = b'%.out: %.src' + COPY
CHAIN = b'%.out: %.mid' + COPY + b'%.mid: %.src' + COPY
CLEANUP = b'Removing intermediate files...\n'


@dataclass(frozen=True)
class Model:
    id: str
    makefile: bytes | None
    args: tuple[bytes, ...] = (b'--debug=i', b'a.out')
    files: dict[bytes, bytes] = field(default_factory=dict)
    created: dict[bytes, bytes] = field(default_factory=dict)
    markers: tuple[bytes, ...] = ()
    absent: tuple[bytes, ...] = ()
    status: int = 0
    archive_seed: bool = False
    newer_inputs: tuple[bytes, ...] = ()
    environment: dict[str, str] = field(default_factory=dict)
    stderr: bytes | None = None


def default_makefile_models():
    args = (b'-j1', b'--debug=v,m')
    names = (b'GNUmakefile', b'makefile', b'Makefile')
    recipe = b'all: ; @$(file >seen,selected=$(MAKEFILE_LIST)):\n'
    reading = b'Reading makefiles...\n'
    updating = b'Updating makefiles....\n'
    goals = b'Updating goal targets....\n'
    completed = b"Successfully remade target file 'all'.\n"
    missing = b''.join(
        b" Considering target file '%s'.\n  File '%s' does not exist.\n"
        b" Finished prerequisites of target file '%s'.\n Must remake target '%s'.\n"
        b" Failed to remake target file '%s'.\n" % ((name,) * 5)
        for name in names
    )
    for ident, candidates in (
        ('default-makefile-three-names', names),
        ('default-makefile-lowercase', names[1:]),
    ):
        winner = candidates[0]
        yield Model(ident, recipe, args=args, files=dict.fromkeys(candidates[:-1], recipe),
                    created={b'seen': b'selected=' + winner + b'\n'}, stderr=b'',
                    markers=(reading + b"Reading makefile '%s'...\n" % winner + updating,
                             b" No need to remake target '%s'.\n" % winner + goals, completed),
                    absent=tuple(b"Reading makefile '%s'" % name for name in names if name != winner))
    yield Model('default-makefile-missing', None, args=args, status=2,
                stderr=b'make: *** No targets specified and no makefile found.  Stop.\n',
                markers=(reading + updating + missing,), absent=(b'Reading makefile ', goals))
    yield Model('default-makefile-preload-goal', None, args=(*args, b'all'),
                files={b'boot.mk': recipe}, created={b'seen': b'selected=boot.mk\n'},
                environment={'MAKEFILES': 'boot.mk'}, stderr=b'',
                markers=(reading + b"Reading makefile 'boot.mk' (no default goal) (search path) (don't care)...\n"
                         + updating, b" No need to remake target 'boot.mk'.\n" + missing + goals, completed),
                absent=tuple(b"Reading makefile '%s'" % name for name in names))


def eval_bom_models():
    bom = b'\xef\xbb\xbf'
    execute = b'$(eval $(file <body.txt))\n'
    rule = b'all: ; @:\n'
    first = b'$(info eval-first)\n'
    second = b'$(info eval-second)\n'
    file_bom = b"Skipping UTF-8 BOM in makefile 'Makefile'\n"
    buffer_bom = b'Skipping UTF-8 BOM in makefile buffer\n'
    absent = (b'Skipping UTF-8 BOM', b'On saute les BOM UTF-8')
    debug = (b'--debug=b', b'all')
    body = bom + first + bom + second
    yield Model('eval-bom-named', execute + rule, args=debug, files={b'body.txt': body},
                markers=(file_bom + b'eval-first\n' + file_bom + b'eval-second\n',))
    yield Model('eval-bom-anonymous', rule, args=(b'--debug=b', b'--eval', body, b'all'),
                markers=(buffer_bom + b'eval-first\n' + buffer_bom + b'eval-second\n',))
    yield Model('eval-bom-ignored-define', execute + rule, args=debug,
                files={b'body.txt': b'ifeq (a,b)\ndefine HIDDEN\n' + bom + first
                       + bom + b'endef\nendif\n' + second},
                markers=(file_bom * 2 + b'eval-second\n',), absent=(b'eval-first\n',))
    yield Model('eval-bom-active-define-control', execute + rule, args=debug,
                files={b'body.txt': b'define VALUE\n' + bom + b'value\nendef\n'
                       b'$(info kept=[$(value VALUE)])\n'},
                markers=(b'kept=[' + bom + b'value]\n',), absent=absent)
    yield Model('eval-bom-later-caller-control', b'# padding\n' + execute + rule, args=debug,
                files={b'body.txt': bom + b'VALUE = retained\n'
                       b'$(info kept=[$(VALUE)/$(' + bom + b'VALUE)])\n'},
                markers=(b'kept=[/retained]\n',), absent=absent)
    yield Model('eval-bom-included-source', b'include source.mk\n' + rule, args=debug,
                files={b'source.mk': execute, b'body.txt': body},
                markers=(file_bom.replace(b'Makefile', b'source.mk') + b'eval-first\n',))
    yield Model('eval-bom-final-empty-line', execute + rule, args=debug,
                files={b'body.txt': first + bom},
                markers=(b'eval-first\n' + file_bom,))
    yield Model('eval-bom-quiet-control', execute + rule, args=(b'all',), files={b'body.txt': body},
                markers=(b'eval-first\neval-second\n',), absent=absent)


def models():
    yield Model('simple-implicit', SIMPLE, files={b'a.src': SOURCE}, created={b'a.out': SOURCE},
                markers=(b"Trying implicit prerequisite 'a.src'.", b"Found 'a.src'."))
    yield Model('chain', CHAIN, files={b'a.src': SOURCE}, created={b'a.out': SOURCE},
                markers=(b"Not found 'a.mid'.", b'Trying harder.', b"Looking for a rule with intermediate file 'a.mid'.",
                         b"Avoiding implicit rule recursion for rule '%.out: %.mid'.", CLEANUP, b'rm a.mid\n'))
    yield Model('chain-secondary', b'.SECONDEXPANSION:\nS = mid\n%.out: %.$$(S)' + COPY + b'%.mid: %.src' + COPY,
                files={b'a.src': SOURCE}, created={b'a.out': SOURCE},
                markers=(b"Trying pattern rule '%.out: %.$(S)' with stem 'a'.", CLEANUP))
    yield Model('missing-root', SIMPLE, markers=(b"Not found 'a.src'.", b'Trying harder.',
                b"No implicit rule found for 'a.src'.", b"Rejecting rule '%.out: %.src' due to impossible prerequisite 'a.src'."), status=2)
    yield Model('pattern-order', b'%.out: %.missing' + COPY + b'a.%: a.src' + COPY,
                files={b'a.src': SOURCE}, created={b'a.out': SOURCE},
                markers=(b"Not found 'a.missing'.", b"Trying rule prerequisite 'a.src'.", b"Found 'a.src'."))
    yield Model('fallback-after-subchain', b'%.out: %.mid' + COPY + b'%.mid: %.missing' + COPY + b'a.%: a.src' + COPY,
                files={b'a.src': SOURCE}, created={b'a.out': SOURCE}, markers=(b"Not found 'a.mid'.", b"Trying rule prerequisite 'a.src'."))
    yield Model('implicit-with-vpath', b'vpath %.src src\n' + SIMPLE, files={b'src/a.src': SOURCE}, created={b'a.out': SOURCE},
                markers=(b"Found prerequisite 'a.src' as VPATH 'src/a.src'.",))
    yield Model('implicit-directory', SIMPLE, args=(b'--debug=i', b'obj/a.out'),
                files={b'obj/a.src': SOURCE}, created={b'obj/a.out': SOURCE},
                markers=(b"Trying pattern rule '%.out: %.src' with stem 'a'.", b"Found 'obj/a.src'."))
    yield Model('explicit-and-implicit', b'a.out: explicit\n' + SIMPLE,
                files={b'a.src': SOURCE, b'explicit': b'dependency\n'}, created={b'a.out': SOURCE},
                markers=(b"Found 'a.src'.", b"Found implicit rule '%.out: %.src' for 'a.out'."))
    yield Model('cycle-implicit', b'%.out: %.mid' + COPY + b'%.mid: %.out' + COPY,
                markers=(b"does not qualify as ought to exist.", b"Searching for a compatibility rule for 'a.mid'.",
                         b"Using compatibility rule '%.mid: %.out' due to 'a.out'."), status=2)
    yield Model('found-gnumakefile', b'all: ; @false\n', args=(b'--debug=v',),
                files={b'GNUmakefile': b'all: ; @true\n'}, markers=(b"Reading makefile 'GNUmakefile'...",),
                absent=(b"Reading makefile 'Makefile'",))
    yield Model('found-lower-makefile', b'all: ; @true\n', args=(b'--debug=v',),
                markers=(b"Reading makefile 'Makefile'...",))
    yield Model('no-makefile', None, args=(b'--debug=v',), markers=(b'Updating makefiles....',),
                absent=(b'Updating goal targets....',), status=2)
    yield Model('explicit-missing-read', None, args=(b'--debug=m', b'-f', b'first.mk', b'-f', b'second.mk'),
                files={b'second.mk': b'all: ; @true\n'}, markers=(b'Updating makefiles....',), status=2)
    yield Model('generated-include', b"include generated.mk\nall: ; @printf 'restart=%s\\n' '$(MAKE_RESTARTS)'\ngenerated.mk: ; @printf '\\n' > $@\n",
                args=(b'--debug=m',), created={b'generated.mk': b'\n'}, markers=(b'Re-executing[1]:', b'restart=1\n'))
    yield Model('vpath-subchain', b'vpath %.src inputs\n' + CHAIN, files={b'inputs/a.src': SOURCE}, created={b'a.out': SOURCE},
                markers=(b"Found prerequisite 'a.src' as VPATH 'inputs/a.src'.", CLEANUP))
    yield Model('explicit-source-ought', b'a.src:\n' + SIMPLE, files={b'a.src': SOURCE}, created={b'a.out': SOURCE},
                markers=(b"'a.src' ought to exist.",), absent=(b"Found 'a.src'.",))
    yield Model('terminal-missing', b'%.out:: %.src' + COPY, markers=(b"Not found 'a.src'.", b'Trying harder.'),
                absent=(b"Looking for a rule with intermediate file 'a.src'.",), status=2)
    yield Model('order-only-local', b'%.out: | %.src\n\t@cp $| $@\n', files={b'a.src': SOURCE}, created={b'a.out': SOURCE},
                markers=(b"Trying pattern rule '%.out: | %.src'", b"Found 'a.src'."))
    yield Model('cached-impossible', b'%.out: %.src missing-one' + COPY + b'%.out: %.src missing-two' + COPY,
                markers=(b"Rejecting rule '%.out: %.src missing-two' due to impossible implicit prerequisite 'a.src'.",), status=2)
    yield Model('raw-byte-stem', SIMPLE, args=(b'--debug=i', b'\xff.out'), files={b'\xff.src': SOURCE},
                created={b'\xff.out': SOURCE}, markers=(b"with stem '\xff'.", b"Found '\xff.src'."))
    yield Model('kept-intermediate', b'.SECONDARY: a.mid\n' + CHAIN, files={b'a.src': SOURCE},
                created={b'a.out': SOURCE, b'a.mid': SOURCE}, absent=(CLEANUP,))
    yield Model('quiet-intermediate', CHAIN, args=(b'-s', b'--debug=i', b'a.out'), files={b'a.src': SOURCE},
                created={b'a.out': SOURCE}, markers=(CLEANUP,), absent=(b'rm a.mid\n',))
    yield Model('quiet-multiple-intermediates',
                b'%.out: %.last' + COPY + b'%.last: %.mid' + COPY + b'%.mid: %.src' + COPY,
                args=(b'-s', b'--debug=i', b'a.out'), files={b'a.src': SOURCE},
                created={b'a.out': SOURCE}, markers=(CLEANUP,), absent=(b'rm a.mid', b'rm a.last'))
    yield Model('slash-pattern', b'obj/%.out: obj/%.src' + COPY, args=(b'--debug=i', b'obj/a.out'),
                files={b'obj/a.src': SOURCE}, created={b'obj/a.out': SOURCE},
                markers=(b"Trying pattern rule 'obj/%.out: obj/%.src' with stem 'a'.",))

    yield Model('archive-member-pattern-rejected', b'(%): %.obj' + COPY,
                args=(b'--debug=i', b'lib.a(a.o)'), files={b'a.obj': SOURCE}, status=2,
                markers=(b"Looking for archive-member implicit rule for 'lib.a(a.o)'.",
                         b"Trying pattern rule '(%): %.obj' with stem 'a.o'.",
                         b"No implicit rule found for '(a.o)'.",
                         b"No archive-member implicit rule found for 'lib.a(a.o)'."))
    yield Model('archive-member-pattern-found', b'(%): %.obj\n\t@cp $< marker\n',
                args=(b'--debug=i', b'lib.a(a.o)'), files={b'a.o.obj': SOURCE}, created={b'marker': SOURCE},
                markers=(b"Found implicit rule '(%): %.obj' for '(a.o)'.",))
    yield Model('archive-member-no-rule', b'all: ; @true\n', args=(b'--debug=i', b'lib.a(a.o)'), status=2,
                markers=(b"No implicit rule found for 'lib.a(a.o)'.",
                         b"No implicit rule found for '(a.o)'."))
    yield Model('archive-member-zero-date', b'all: ; @true\n', args=(b'--debug=i', b'lib.a(a.o)'),
                files={b'a.o': SOURCE}, archive_seed=True, status=2,
                markers=(b"No archive-member implicit rule found for 'lib.a(a.o)'.",))
    for goal in (b'a.one', b'a.two'):
        yield Model('grouped-pattern-' + goal[2:].decode(),
                    b"%.one %.two: %.src\n\t@cp $< '$*.one'; cp $< '$*.two'\n",
                    args=(b'--debug=i', goal), files={b'a.src': SOURCE}, created={b'a.one': SOURCE, b'a.two': SOURCE},
                    markers=(b"Trying pattern rule '%.one %.two: %.src' with stem 'a'.",
                             b"Found implicit rule '%.one %.two: %.src' for '" + goal + b"'."))
    yield Model('literal-directory-prereq', b'%.out: fixed' + COPY, args=(b'--debug=i', b'sub/a.out'),
                files={b'fixed': SOURCE, b'sub/.keep': b''}, created={b'sub/a.out': SOURCE},
                markers=(b"Trying rule prerequisite 'fixed'.",), absent=(b"Trying implicit prerequisite 'fixed'.",))
    yield Model('explicit-dot-prereq', b'%.out: ./a.src' + COPY, files={b'a.src': SOURCE},
                created={b'a.out': SOURCE})
    yield Model('implicit-wait-marker-and-literal-prerequisites',
                b'all: x.out\nx.out: ./.WAIT\n'
                b'%.out: %.in .WAIT sub/.WAIT ; @$(file >seen,$<|$^|$+|$|):\nsub/.WAIT:\n',
                args=(b'-s', b'-j1', b'--debug=i', b'all'),
                files={b'x.in': SOURCE, b'.WAIT': b'root literal\n', b'sub/.WAIT': b'nested literal\n'},
                created={b'seen': b'x.in|x.in sub/.WAIT .WAIT|x.in sub/.WAIT .WAIT|\n'},
                markers=(b"Trying pattern rule '%.out: %.in .WAIT sub/.WAIT' with stem 'x'.",
                         b"Trying rule prerequisite 'sub/.WAIT'.", b"'sub/.WAIT' ought to exist."),
                absent=(b"Trying rule prerequisite '.WAIT'.", b"'.WAIT' ought to exist."))
    yield Model('static-pattern-dot-prefixed-wait-prerequisite',
                b'Makefile: ;\nall: a%: ./.WAIT ; @$(file >seen,$<|$^|$+|$?|$||$*):\n',
                args=(b'-s', b'-j1', b'--debug=v', b'all'),
                files={b'all': b'current target\n', b'.WAIT': b'fixed input\n'},
                newer_inputs=(b'.WAIT',), created={b'seen': b'.WAIT|.WAIT|.WAIT|.WAIT||ll\n'},
                markers=(b" Prerequisite '.WAIT' is newer than target 'all'.",
                         b"Successfully remade target file 'all'."))

    yield Model('secondary-literal', b'.SECONDEXPANSION:\nS = a.src\n%.out: $$(S)' + COPY,
                files={b'a.src': SOURCE}, created={b'a.out': SOURCE})

    yield Model('verbose-source-flags',
                b'include definitions.mk\n-include optional.mk\nall: ; @:\n',
                args=(b'--debug=v', b'all'), files={b'definitions.mk': b'', b'optional.mk': b''},
                markers=(b"Reading makefile 'definitions.mk' (search path) (no ~ expansion)...",
                         b"Reading makefile 'optional.mk' (search path) (don't care) (no ~ expansion)..."))
    yield Model('verbose-source-bom', b'\xef\xbb\xbfall: ; @:\n',
                args=(b'--debug=v', b'all'), markers=(b"Skipping UTF-8 BOM in makefile 'Makefile'",))
    yield from eval_bom_models()
    yield Model('verbose-no-update', b'all: source\n\t@cp $< $@\n',
                args=(b'--debug=v', b'all'), files={b'source': SOURCE, b'all': SOURCE},
                markers=(b"No need to remake target 'all'.",))

    yield Model('verbose-order-only', b'all: | order\n\t@:\n',
                args=(b'--debug=v', b'all'), files={b'order': SOURCE, b'all': SOURCE},
                newer_inputs=(b'order',),
                markers=(b"Prerequisite 'order' is order-only for target 'all'.",))
    yield Model('basic-newer-prerequisite', b'all: source\n\t@:\n',
                args=(b'--debug=b', b'all'), files={b'source': SOURCE, b'all': SOURCE},
                newer_inputs=(b'source',),
                markers=(b"Prerequisite 'source' is newer than target 'all'.",))
    yield Model('basic-phony-prerequisite', b'.PHONY: child\nall: child\n\t@:\n',
                args=(b'--debug=b', b'all'), files={b'all': SOURCE},
                markers=(b"Prerequisite 'child' of target 'all' does not exist.",))


def french_markers(model):
    """Positive independent assertions for mixed translation and fallback."""
    file_bom = 'On saute les BOM UTF-8 du makefile «\u00a0Makefile\u00a0»\n'
    buffer_bom = 'On saute les BOM UTF-8 du tampon makefile\n'
    selected = {
        'eval-bom-named': (file_bom + 'eval-first\n' + file_bom + 'eval-second\n',),
        'eval-bom-anonymous': (buffer_bom + 'eval-first\n' + buffer_bom + 'eval-second\n',),
        'eval-bom-ignored-define': (file_bom * 2 + 'eval-second\n',),
        'eval-bom-active-define-control': ('kept=[\ufeffvalue]\n',),
        'eval-bom-later-caller-control': ('kept=[/retained]\n',),
        'eval-bom-included-source': (file_bom.replace('Makefile', 'source.mk') + 'eval-first\n',),
        'eval-bom-final-empty-line': ('eval-first\n' + file_bom,),
        'eval-bom-quiet-control': ('eval-first\neval-second\n',),
        'chain': ("Recherche d'une règle contenant le fichier intermédaire «\u00a0a.mid\u00a0».",
                  'Suppression des fichiers intermédiaires...', "Found 'a.src'.", 'rm a.mid\n'),
        'archive-member-no-rule': ("Recherche d'une règle implicite de membre d'archive pour «\u00a0lib.a(a.o)\u00a0».",
                                   "No archive-member implicit rule found for 'lib.a(a.o)'."),
        'raw-byte-stem': ("Le fichier «\u00a0", "Found '"),
        'verbose-source-flags': ("Lecture du makefile «\u00a0optional.mk\u00a0»",
                                 ' (chemin de recherche) (peu importe) (pas de remplacement du ~)...'),
        'verbose-source-bom': ('On saute les BOM UTF-8 du makefile',),
        'verbose-no-update': ('Inutile de refabriquer la cible «\u00a0all\u00a0».',),
    }
    return tuple(marker.encode() for marker in selected.get(model.id, ()))


def observe(model, executable, invoke, reset, locale):
    reset.mkdir()
    work, home, temporary = (reset / name for name in ('work', 'home', 'tmp'))
    for directory in (work, home, temporary):
        directory.mkdir()
    inputs = dict(model.files)
    if model.makefile is not None:
        inputs[b'Makefile'] = model.makefile
    for name, data in inputs.items():
        path = work / os.fsdecode(name)
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
        timestamp = INPUT_TIME + (2_000_000_000 if name in model.newer_inputs else 0)
        os.utime(path, ns=(timestamp, timestamp))
    if model.archive_seed:
        subprocess.run(['/usr/bin/ar', 'rcsD', 'lib.a', 'a.o'], cwd=work, check=True, capture_output=True)
        archive = work / 'lib.a'
        os.utime(archive, ns=(INPUT_TIME, INPUT_TIME))
        inputs[b'lib.a'] = archive.read_bytes()
    invoke.unlink(missing_ok=True)
    invoke.symlink_to(executable)
    environment = oracle.clean_environment(home) | {'TMPDIR': str(temporary)} | model.environment
    if locale is not None:
        environment.update(locale['environment'], LC_ALL=locale['locale'])
    out, err, status, limit, children = h.capture([str(invoke), '-rR', '--no-print-directory', *model.args],
                                                  work, environment, 12)
    files = h.snapshot({'work': work, 'home': home, 'tmp': temporary})
    actual_files = {os.fsencode(path.relative_to(work)): path.read_bytes()
                    for path in work.rglob('*') if path.is_file()}
    if locale is None:
        present, absent = model.markers, model.absent
    else:
        present = french_markers(model)
        if out.startswith(b'GNU Make 4.4.1\n'):
            present += (b'Construit pour x86_64-pc-linux-gnu\n',)
        absent = tuple(marker for marker in model.absent if not marker.startswith(b'Removing intermediate'))
    tests = [('status or containment', (status, limit, children) == (model.status, None, False)),
             ('expected file effects', actual_files == inputs | model.created),
             ('selected positive marker', all(marker in out for marker in present)),
             ('selected absent marker', all(marker not in out for marker in absent)),
             ('expected stderr', model.stderr is None or err == model.stderr)]
    return {'stdout_hex': out.hex(), 'stderr_hex': err.hex(), 'status': status, 'limit': limit,
            'leftover_processes': children, 'filesystem': files,
            'errors': [name for name, success in tests if not success]}


def run_models(selected, reference, candidate, root, locale, *, stop_on_unexpected_gnu=False):
    rows = []
    reset = root / 'reset'
    for model in selected:
        observations = []
        row = {'id': model.id, 'pass': False, 'observations': observations}
        rows.append(row)
        for index, executable in enumerate((reference, reference, candidate)):
            try:
                observation = observe(model, executable.absolute(), root / 'make', reset, locale)
            finally:
                h.remove_tree(reset)
            observations.append(observation)
            if (stop_on_unexpected_gnu and index < 2
                    and (observation['errors'] or observation != observations[0])):
                row['unexpected_gnu'] = {'run': index + 1}
                break
        row['pass'] = len(observations) == 3 and not observations[0]['errors'] and all(
            observation == observations[0] for observation in observations[1:])
        print('PASS' if row['pass'] else 'FAIL', model.id, [item['errors'] for item in observations], flush=True)
        if 'unexpected_gnu' in row:
            break
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--oracle', type=Path, default=oracle.PREFIX / 'bin/make')
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--case', action='append', default=[])
    parser.add_argument('--stop-on-unexpected-gnu', action='store_true',
                        help='retain a failed GNU observation and stop before another execution')
    parser.add_argument('--locale-root', type=Path,
                        help='run in the verified private French locale instead of C')
    args = parser.parse_args()
    selected = list(models())
    if args.case:
        available = {model.id: model for model in (*selected, *default_makefile_models())}
        unknown = set(args.case) - available.keys()
        if unknown:
            parser.error(f'unknown debug traversal case: {", ".join(sorted(unknown))}')
        selected = [model for model in available.values() if model.id in args.case]
    if args.locale_root is None:
        profile, locale = oracle.verify(args.oracle), None
    else:
        identity = json.loads((nls_diagnostics.DATA / 'models.json').read_bytes())['reference_catalog_sha256']
        _, profile, _, locale = nls_diagnostics.prepare_reference(args.oracle, identity, args.locale_root)
    previous_umask = os.umask(0o022)
    try:
        with tempfile.TemporaryDirectory(prefix='rmake-debug-traversal-') as directory:
            rows = run_models(selected, args.oracle, args.candidate, Path(directory), locale,
                              stop_on_unexpected_gnu=args.stop_on_unexpected_gnu)
    finally:
        os.umask(previous_umask)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    passed = sum(row['pass'] for row in rows)
    args.report.write_text(json.dumps({'cases': len(rows), 'passed': passed, 'results': rows,
                                      'oracle_profile': profile['profile_id'], 'locale_profile': locale,
                                      'candidate_sha256': h.sha256_file(args.candidate)}, indent=2) + '\n')
    print(f'Debug traversal gate: {passed}/{len(rows)}', flush=True)
    if any('unexpected_gnu' in row for row in rows):
        return 2
    return int(passed != len(rows))


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (h.HarnessError, oracle.OracleError, locale_data.ProfileError, OSError) as error:
        raise SystemExit(f'debug traversal gate: {error}') from error
