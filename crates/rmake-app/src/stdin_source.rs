// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright 2026 Jeff DaSilva

//! CLI source ownership and restart argument construction contain no replay.
use crate::cli::FileArgument;
use crate::output::Controller;
use rmake_core::messages::Message;
use std::ffi::OsString;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::path::Path;

pub(crate) fn initialize(output: &Controller, program: &[u8]) {
    use rmake_linux::temporary::Warning;
    let temporary = rmake_linux::temporary::initialize();
    for warning in temporary.warnings() {
        let body = match warning {
            Warning::Environment {
                name,
                value,
                error: Some(error),
            } => {
                let detail = rmake_linux::filesystem::source_error_detail(error);
                crate::messages::system(Message::TemporaryDirectoryOsError {
                    name,
                    path: value.as_bytes(),
                    detail: &detail,
                })
            }
            Warning::Environment {
                name,
                value,
                error: None,
            } => crate::messages::system(Message::TemporaryDirectoryNotDirectory {
                name,
                path: value.as_bytes(),
            }),
            Warning::Default => crate::messages::system(Message::DefaultTemporaryDirectory(
                temporary.directory().as_os_str().as_bytes(),
            )),
        };
        output.write_parts(true, &[program, b": ", &body, b"\n"]);
    }
}

pub(crate) fn unlink(
    source: Option<&rmake_linux::stdin_source::Source>,
    output: &Controller,
    program: &[u8],
) {
    if let Some(source) = source
        && let Err(error) = source.unlink()
    {
        let key = c"unlink (temporary file): ";
        let action =
            rmake_linux::messages::lookup_static(key).unwrap_or_else(|_| key.to_bytes().to_vec());
        let detail = rmake_linux::filesystem::source_error_detail(&error);
        let body = crate::messages::system(Message::OsError {
            action: &action,
            path: source.path().as_os_str().as_bytes(),
            detail: &detail,
        });
        output.write_parts(true, &[program, b": ", &body, b"\n"]);
    }
}

/// Match original argument text to the selected sources in read order.
/// An abbreviation can leave a source to be consumed by a later option.
pub(crate) fn restart_source_arguments<'a>(
    original: &[OsString],
    mut sources: impl Iterator<Item = (&'a Path, bool)>,
) -> Option<Vec<OsString>> {
    let mut remaining = original.iter().enumerate();
    let mut operands = Vec::new();
    let mut stdin = None;
    while let Some((argument, raw)) = remaining.next() {
        let bytes = raw.as_bytes();
        let (prefix, separate) = if let Some(long) = bytes.strip_prefix(b"--") {
            if matches!(long, b"file" | b"makefile") {
                (0, true)
            } else if long.starts_with(b"file=") || long.starts_with(b"makefile=") {
                (0, false)
            } else {
                continue;
            }
        } else if bytes.starts_with(b"-") {
            let Some(prefix) = bytes.iter().position(|&byte| byte == b'f') else {
                continue;
            };
            (prefix, prefix + 1 == bytes.len())
        } else if bytes.is_empty() {
            return None;
        } else {
            continue;
        };
        let (name, is_stdin) = sources.next()?;
        let consumed = if separate {
            remaining.next()?;
            2
        } else {
            1
        };
        let span = FileArgument {
            argument,
            consumed,
            prefix,
        };
        if is_stdin {
            stdin = Some((span, name));
        } else {
            operands.push((span, name));
        }
    }
    Some(restart_arguments(original, operands, stdin))
}

pub(crate) fn restart_arguments<'a>(
    original: &[OsString],
    named: impl IntoIterator<Item = (FileArgument, &'a Path)>,
    stdin: Option<(FileArgument, &'a Path)>,
) -> Vec<OsString> {
    let mut files: Vec<_> = named
        .into_iter()
        .map(|(span, path)| (span, path, false))
        .chain(stdin.map(|(span, path)| (span, path, true)))
        .collect();
    files.sort_unstable_by_key(|(span, _, _)| span.argument);

    let mut result = Vec::with_capacity(original.len() + 1);
    let mut next = 0;
    for (span, path, stdin) in files {
        result.extend_from_slice(&original[next..span.argument]);
        let option = original[span.argument].as_bytes();
        let prefix = if stdin {
            if span.prefix > 1 {
                result.push(OsString::from_vec(option[..span.prefix].to_vec()));
            }
            b"--temp-stdin=".as_slice()
        } else if span.prefix == 0 {
            b"-f"
        } else if span.consumed == 1 {
            &option[..=span.prefix]
        } else {
            result.push(original[span.argument].clone());
            b""
        };
        let replacement = [prefix, path.as_os_str().as_bytes()].concat();
        result.push(OsString::from_vec(replacement));
        next = span.argument + span.consumed;
    }
    result.extend_from_slice(&original[next..]);
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn argument_spans_preserve_clusters_raw_paths_and_surrounding_inputs() {
        for (arguments, index, consumed, prefix, expected) in [
            (
                vec!["A=one", "-f-", "goal"],
                1,
                1,
                1,
                vec!["A=one", "--temp-stdin=raw-$name", "goal"],
            ),
            (
                vec!["-ksf", "-", "goal"],
                0,
                2,
                3,
                vec!["-ks", "--temp-stdin=raw-$name", "goal"],
            ),
            (
                vec!["--file=-", "-fother"],
                0,
                1,
                0,
                vec!["--temp-stdin=raw-$name", "-fother"],
            ),
        ] {
            let arguments: Vec<_> = arguments.into_iter().map(OsString::from).collect();
            let rewritten = restart_arguments(
                &arguments,
                [],
                Some((
                    FileArgument {
                        argument: index,
                        consumed,
                        prefix,
                    },
                    Path::new("raw-$name"),
                )),
            );
            assert_eq!(
                rewritten,
                expected.into_iter().map(OsString::from).collect::<Vec<_>>()
            );
        }
    }

    #[test]
    fn named_operands_and_stdin_share_original_argv_coordinates() {
        let input = [
            "--makefile",
            "~/first",
            "-sf-",
            "A=x",
            "-kf",
            "~/last",
            "goal",
        ];
        let original: Vec<_> = input.into_iter().map(OsString::from).collect();
        let first = FileArgument {
            argument: 0,
            consumed: 2,
            prefix: 0,
        };
        let stdin = FileArgument {
            argument: 2,
            consumed: 1,
            prefix: 2,
        };
        let last = FileArgument {
            argument: 4,
            consumed: 2,
            prefix: 2,
        };
        let selected = [
            (first, Path::new("retained/first")),
            (last, Path::new("retained/last")),
        ];
        let expected = [
            "-fretained/first",
            "-s",
            "--temp-stdin=tmp",
            "A=x",
            "-kf",
            "retained/last",
            "goal",
        ];
        assert_eq!(
            restart_arguments(&original, selected, Some((stdin, Path::new("tmp")))),
            expected.into_iter().map(OsString::from).collect::<Vec<_>>()
        );
    }
}
