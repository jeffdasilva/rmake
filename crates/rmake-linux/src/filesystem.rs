// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright 2026 Jeff DaSilva

//! Byte-preserving filesystem effects, with GNU-compatible stdio boundaries.

use std::ffi::{CStr, OsStr};
use std::fs;
use std::io;
use std::os::unix::ffi::{OsStrExt, OsStringExt};

use rmake_core::diagnostic::{FilesystemEffect, FilesystemError};
use rmake_core::messages::Argument;
use rmake_core::variables::MAX_OUTPUT;

use crate::stdio::Stream;
use crate::{
    posix,
    wildcard::{InvalidationObserver, Wildcard},
};

/// Path buffer size on the Linux process ABI, including the terminating NUL.
pub const PATH_MAX: usize = 4096;

type MissingReadObserver<O> = fn(&O, &[u8], &io::Error);

pub struct Runtime<O = ()> {
    wildcard: Wildcard<O>,
    file_writes: u64,
    missing_read: Option<(O, MissingReadObserver<O>)>,
}

impl Default for Runtime {
    fn default() -> Self {
        Self {
            wildcard: Wildcard::default(),
            file_writes: 0,
            missing_read: None,
        }
    }
}

impl<O: Clone> Runtime<O> {
    /// Observe read failures and stale directory lookups during the operation.
    pub fn with_observers(
        context: O,
        missing_read: MissingReadObserver<O>,
        directory_invalidation: InvalidationObserver<O>,
    ) -> Self {
        Self {
            wildcard: Wildcard::new(Some((context.clone(), directory_invalidation))),
            file_writes: 0,
            missing_read: Some((context, missing_read)),
        }
    }
}

impl<O> Runtime<O> {
    pub fn set_database_history(&mut self, history: rmake_core::database::History) {
        self.wildcard.set_database_history(history);
    }

    /// The same boundary expires both directory data and failed rule searches.
    pub fn generation(&self) -> u64 {
        self.wildcard.generation()
    }

    /// Successful make-function write opens, including writes without text.
    pub fn file_writes(&self) -> u64 {
        self.file_writes
    }

    /// Existing directory cache facts only; no new stat, stream read or lookup.
    /// The engine supplies GNU logical traversal.
    pub fn database_directories(
        &self,
    ) -> impl Iterator<Item = crate::wildcard::DirectoryObservation<'_>> {
        self.wildcard.database_directories()
    }

    pub fn has_impossible(&self) -> bool {
        self.wildcard.has_impossible()
    }

    /// Test a current negative entry, including other spellings of the same directory.
    pub fn is_impossible(&self, path: &[u8]) -> bool {
        self.wildcard.is_impossible(path)
    }

    /// Retain a failed rule search in the observed directory for database output.
    pub fn record_impossible(&mut self, path: &[u8]) {
        self.wildcard.record_impossible(path);
    }

    /// Rule searches share directory membership with wildcard queries. This
    /// does not perform a fresh stat or interpret archive-member syntax.
    pub fn file_exists(&mut self, path: &[u8]) -> Result<bool, FilesystemError> {
        self.wildcard.file_exists(path)
    }

    pub fn execute(&mut self, effect: FilesystemEffect<'_>) -> Result<Vec<u8>, FilesystemError> {
        let missing_read = self.missing_read.as_ref();
        execute_with(
            effect,
            &mut self.wildcard,
            &mut self.file_writes,
            |path, error| {
                if let Some((context, observer)) = missing_read {
                    observer(context, path, error);
                }
            },
        )
    }

    /// Completed make children invalidate directory observations, including
    /// failed commands. Reads and skipped commands retain the observations.
    pub fn child_completed(&mut self) {
        self.wildcard.invalidate();
    }
}

/// One-shot adapter for callers without an invocation runtime. The engine owns
/// a Runtime across evaluations; reads and realpath observations remain fresh.
pub fn execute(effect: FilesystemEffect<'_>) -> Result<Vec<u8>, Vec<u8>> {
    Runtime::default()
        .execute(effect)
        .map_err(FilesystemError::into_message)
}

fn execute_with<O>(
    effect: FilesystemEffect<'_>,
    wildcard: &mut Wildcard<O>,
    file_writes: &mut u64,
    missing_read: impl FnOnce(&[u8], &io::Error),
) -> Result<Vec<u8>, FilesystemError> {
    match effect {
        FilesystemEffect::Wildcard(pattern) => wildcard.expand(pattern),
        FilesystemEffect::ArchiveGlob(pattern) => wildcard.archive_rule(pattern),
        FilesystemEffect::ArchiveGlobWithFirstFallback {
            pattern,
            first_fallback,
        } => wildcard.archive_rule_with_first_fallback(pattern, Some(first_fallback)),
        FilesystemEffect::RuleGlob(pattern) => wildcard.rule(pattern),
        FilesystemEffect::IncludeGlob(pattern) => wildcard.filename_glob(pattern),
        FilesystemEffect::Tilde(name) => {
            let slash = name.iter().position(|&b| b == b'/').unwrap_or(name.len());
            let home = if slash == 1 {
                std::env::var_os("HOME")
                    .filter(|home| !home.is_empty())
                    .map(OsStringExt::into_vec)
                    .or_else(|| posix::home(None))
            } else {
                posix::home(Some(&name[1..slash]))
            };
            Ok(home.map_or_else(Vec::new, |mut home| {
                home.extend_from_slice(&name[slash..]);
                home
            }))
        }
        FilesystemEffect::DirectoryName(path) => wildcard.directory_name(path),
        FilesystemEffect::InvalidateDirectoryCache => {
            wildcard.invalidate();
            Ok(Vec::new())
        }
        FilesystemEffect::Realpath(path) => {
            // GNU's Linux profile uses PATH_MAX-sized input/output buffers and
            // verifies the resolved path still exists. Failures omit this word.
            if path.len() >= PATH_MAX {
                return Ok(Vec::new());
            }
            let Ok(path) = retry_interrupted(|| fs::canonicalize(OsStr::from_bytes(path))) else {
                return Ok(Vec::new());
            };
            if path.as_os_str().as_bytes().len() >= PATH_MAX
                || retry_interrupted(|| fs::metadata(&path)).is_err()
            {
                return Ok(Vec::new());
            }
            Ok(path.into_os_string().into_vec())
        }
        FilesystemEffect::ReadFile(path) => read(path, missing_read).map_err(Into::into),
        FilesystemEffect::WriteFile { path, text, append } => {
            let mut stream = Stream::open(path, if append { c"a" } else { c"w" })
                .map_err(|error| diagnostic(c"open: %s: %s", path, &error))?;
            wildcard.invalidate();
            *file_writes = file_writes.wrapping_add(1);
            if let Some(text) = text {
                stream
                    .write_text(text, !text.ends_with(b"\n"))
                    .map_err(|error| diagnostic(c"write: %s: %s", path, &error))?;
            }
            stream
                .close()
                .map_err(|error| diagnostic(c"close: %s: %s", path, &error))?;
            Ok(Vec::new())
        }
    }
}

pub(crate) fn retry_interrupted<T>(mut operation: impl FnMut() -> io::Result<T>) -> io::Result<T> {
    loop {
        match operation() {
            Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
            result => return result,
        }
    }
}

fn read(path: &[u8], missing_read: impl FnOnce(&[u8], &io::Error)) -> Result<Vec<u8>, Vec<u8>> {
    let mut stream = match Stream::open(path, c"r") {
        Ok(stream) => stream,
        Err(error) if error.kind() == io::ErrorKind::NotFound => {
            missing_read(path, &error);
            return Ok(Vec::new());
        }
        Err(error) => return Err(diagnostic(c"open: %s: %s", path, &error)),
    };
    let mut output = Vec::new();
    let mut buffer = [0; 1024];
    loop {
        let count = stream
            .read(&mut buffer)
            .map_err(|error| diagnostic(c"read: %s: %s", path, &error))?;
        if count == 0 {
            break;
        }
        // Allow the removable CR/LF before applying the interpreter's existing
        // output bound. This also bounds memory for streams without an EOF.
        if output.len().saturating_add(count) > MAX_OUTPUT + 2 {
            return Err(b"variable expansion resource limit exceeded".to_vec());
        }
        output.extend_from_slice(&buffer[..count]);
    }
    stream
        .close()
        .map_err(|error| diagnostic(c"close: %s: %s", path, &error))?;
    if output.ends_with(b"\n") {
        output.pop();
        if output.ends_with(b"\r") {
            output.pop();
        }
    }
    if output.len() > MAX_OUTPUT {
        return Err(b"variable expansion resource limit exceeded".to_vec());
    }
    Ok(output)
}

/// Preserve libc's localized bytes for a real errno at the reporting boundary.
pub fn source_error_detail(error: &io::Error) -> Vec<u8> {
    if let Some(detail) = error.raw_os_error().and_then(posix::strerror) {
        return detail;
    }
    let text = error.to_string();
    let suffix = error
        .raw_os_error()
        .map(|code| format!(" (os error {code})"))
        .unwrap_or_default();
    text.strip_suffix(&suffix)
        .unwrap_or(&text)
        .as_bytes()
        .to_vec()
}

fn diagnostic(key: &'static CStr, path: &[u8], error: &io::Error) -> Vec<u8> {
    let detail = source_error_detail(error);
    crate::messages::render_format(key, &[Argument::Bytes(path), Argument::Bytes(&detail)])
        .unwrap_or_else(|error| {
            format!("invalid localized system message format: {error:?}").into_bytes()
        })
}

/// Open now and retain the source descriptor through interpretation. The
/// interpreter requests each C-string fragment at its actual read boundary.
pub fn open_source(path: &[u8]) -> io::Result<rmake_core::reader::Input> {
    let mut stream = Stream::open(path, c"r")?;
    stream.prevent_inheritance()?;
    Ok(rmake_core::reader::Input::Stream(Box::new(SourceFile {
        stream,
        scratch: Vec::new(),
        scratch_clean: false,
        error: None,
    })))
}
struct SourceFile {
    stream: Stream,
    scratch: Vec<u8>,
    scratch_clean: bool,
    error: Option<io::Error>,
}
impl rmake_core::reader::Source for SourceFile {
    fn fragment(&mut self, count: usize) -> Option<Vec<u8>> {
        let (value, error) =
            self.stream
                .source_fragment(count, &mut self.scratch, &mut self.scratch_clean);
        if error.is_some() {
            self.error = error;
        }
        value
    }
    fn finish(&mut self) {
        self.stream.finish_source();
    }
    fn retained_bytes(&self) -> usize {
        self.scratch.capacity()
    }
    fn error(&self) -> Option<Vec<u8>> {
        self.error.as_ref().map(source_error_detail)
    }
}

/// Whole-source reads retain the interpreter's existing source representation,
/// while honoring cancellation during fopen/fread instead of retrying forever.
pub fn read_source(path: &[u8]) -> std::io::Result<Vec<u8>> {
    let mut stream = Stream::open(path, c"r")?;
    let mut bytes = Vec::new();
    let mut block = [0; 16384];
    loop {
        let count = stream.read(&mut block)?;
        if count == 0 {
            break;
        }
        bytes.extend_from_slice(&block[..count]);
    }
    stream.close()?;
    Ok(bytes)
}

#[cfg(test)]
mod source_tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};
    static NEXT: AtomicUsize = AtomicUsize::new(0);
    fn path() -> std::path::PathBuf {
        std::env::temp_dir().join(format!(
            "rmake-live-source-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ))
    }
    #[test]
    fn source_observes_a_tail_appended_after_its_first_line() {
        use std::io::Write;
        let path = path();
        fs::write(&path, b"first\nsecond\n").unwrap();
        let rmake_core::reader::Input::Stream(mut source) =
            open_source(path.as_os_str().as_bytes()).unwrap()
        else {
            panic!("stream expected")
        };
        assert_eq!(source.fragment(200), Some(b"first\n".to_vec()));
        fs::OpenOptions::new()
            .append(true)
            .open(&path)
            .unwrap()
            .write_all(b"tail\n")
            .unwrap();
        assert_eq!(source.fragment(200), Some(b"second\n".to_vec()));
        assert_eq!(source.fragment(200), Some(b"tail\n".to_vec()));
        assert_eq!(source.fragment(200), None);
        assert_eq!(source.error(), None);
        drop(source);
        fs::remove_file(path).unwrap();
    }
    #[test]
    fn retained_large_buffer_keeps_short_and_hidden_nul_boundaries() {
        let path = path();
        let long = vec![b'x'; 100_000];
        let bytes = [b"small\n".as_slice(), &long, b"\nvisible\0hidden\nlast\n"].concat();
        fs::write(&path, bytes).unwrap();
        let rmake_core::reader::Input::Stream(mut source) =
            open_source(path.as_os_str().as_bytes()).unwrap()
        else {
            panic!("stream expected")
        };
        assert_eq!(source.fragment(200), Some(b"small\n".to_vec()));
        assert_eq!(
            source.fragment(200_000),
            Some([long, b"\n".to_vec()].concat())
        );
        assert_eq!(source.fragment(200_000), Some(b"visible".to_vec()));
        assert_eq!(source.fragment(200_000), Some(b"last\n".to_vec()));
        assert_eq!(source.fragment(200_000), None);
        assert_eq!(source.error(), None);
        drop(source);
        fs::remove_file(path).unwrap();
    }
    #[test]
    fn source_descriptor_is_not_inherited_by_a_child() {
        let path = path();
        fs::write(&path, b"source\n").unwrap();
        let input = open_source(path.as_os_str().as_bytes()).unwrap();
        let result = std::process::Command::new("/bin/sh")
            .args([
                "-c",
                "for f in /proc/$$/fd/*; do readlink \"$f\" || :; done",
            ])
            .output()
            .unwrap();
        assert!(result.status.success());
        assert!(
            !result
                .stdout
                .windows(path.as_os_str().as_bytes().len())
                .any(|p| p == path.as_os_str().as_bytes())
        );
        drop(input);
        fs::remove_file(path).unwrap();
    }
}
