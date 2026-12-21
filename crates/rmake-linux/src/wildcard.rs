// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright 2026 Jeff DaSilva

//! Invocation-scoped directory observations and byte-preserving filename globbing.

use std::borrow::Borrow;
use std::collections::{HashMap, HashSet};
use std::ffi::{CString, OsStr};
use std::fs;
use std::hash::{Hash, Hasher};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::MetadataExt;

use crate::filesystem::retry_interrupted;
use crate::{directory, posix};
use rmake_core::diagnostic::FilesystemError;
use rmake_core::variables::MAX_OUTPUT;

#[cfg(all(target_arch = "x86_64", target_env = "musl"))]
mod bundled_bracket;
#[cfg(all(target_arch = "x86_64", target_env = "musl"))]
use bundled_bracket::Matcher as FilenameMatcher;
#[cfg(not(all(target_arch = "x86_64", target_env = "musl")))]
use posix::Matcher as FilenameMatcher;

const LIMIT: &[u8] = b"variable expansion resource limit exceeded";
// The qualified musl oracle uses GNU Make's bundled glob. Its literal probes
// keep quoting bytes; the glibc oracle uses GNU glob from the host libc.
const BUNDLED_GLOB: bool = cfg!(all(target_arch = "x86_64", target_env = "musl"));

#[derive(Clone)]
struct Entry {
    name: CString,
    directory: Option<bool>,
    order: u32,
}

#[derive(Clone, Copy)]
struct EntryState {
    directory: Option<bool>,
    order: u32,
}

// Borrow raw filename bytes without another string allocation or hashing the
// C terminator. The stored CString also serves fnmatch directly.
#[derive(Eq, PartialEq)]
struct Name(CString);

impl Borrow<[u8]> for Name {
    fn borrow(&self) -> &[u8] {
        self.0.as_bytes()
    }
}

impl Hash for Name {
    fn hash<H: Hasher>(&self, state: &mut H) {
        self.0.as_bytes().hash(state);
    }
}

#[derive(Default)]
struct Contents {
    generation: Option<u64>,
    opened: bool,
    stream: Option<directory::Stream>,
    pending: HashMap<Name, EntryState>,
    // A refreshed directory drops its failed names. Physical aliases
    // share these entries just as they share membership.
    impossible: HashSet<Vec<u8>>,
    sorted: Option<Vec<Entry>>,
    collation_rank: Option<Box<[usize]>>,
    next_order: u32,
    bytes: usize,
}

#[derive(Clone, Copy)]
struct PathEntry {
    contents: Option<usize>,
    generation: u64,
}

/// Cached facts for diagnostics; requesting them performs no filesystem work.
/// These observations are not in GNU directory-table traversal order. A host
/// must apply its retained logical order.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct DirectoryObservation<'a> {
    pub name: &'a [u8],
    pub path_generation: u64,
    pub identity: Option<(u64, u64)>,
    pub contents: Option<DirectoryContents>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct DirectoryContents {
    pub generation: Option<u64>,
    pub opened: bool,
    pub stream_open: bool,
    pub files: usize,
    pub impossible: usize,
}

pub(crate) type InvalidationObserver<O> = fn(&O, &[u8], Option<u64>, u64);

pub struct Wildcard<O = ()> {
    // Stable indices share contents across inode aliases without copying names
    // or sharing a mutable libc stream between Rust owners.
    directories: HashMap<(u64, u64), usize>,
    paths: HashMap<Vec<u8>, PathEntry>,
    contents: Vec<Contents>,
    has_impossible: bool,
    // Bare names dominate rejected-rule searches. Reuse the directory
    // index for this generation without hashing "." for each candidate.
    current_failures: Option<usize>,
    // A missing parent has no physical directory to own a negative entry.
    unmapped_impossible: HashSet<Vec<u8>>,
    open_streams: usize,
    bytes: usize,
    generation: u64,
    database_history: Option<rmake_core::database::History>,
    invalidation_observer: Option<(O, InvalidationObserver<O>)>,
}

pub fn magic(pattern: &[u8]) -> bool {
    let mut escaped = false;
    let mut bracket = false;
    for &byte in pattern {
        if escaped {
            escaped = false;
            continue;
        }
        match byte {
            b'\\' => escaped = true,
            b'*' | b'?' => return true,
            b'[' => bracket = true,
            b']' if bracket => return true,
            _ => (),
        }
    }
    false
}

fn scanned(text: &[u8], escapes: bool) -> bool {
    if BUNDLED_GLOB {
        return magic(text);
    }
    let mut quoted = false;
    for &byte in text {
        if quoted {
            quoted = false;
            continue;
        }
        if byte == b'\\' {
            if escapes {
                return true;
            }
            quoted = true;
        } else if matches!(byte, b'*' | b'?' | b'[') {
            return true;
        }
    }
    false
}

fn join(directory: &[u8], name: &[u8]) -> Vec<u8> {
    let mut path = directory.to_vec();
    if directory != b"/" {
        path.push(b'/');
    }
    path.extend_from_slice(name);
    path
}

fn trailing_escape(pattern: &[u8]) -> bool {
    pattern.iter().rev().take_while(|&&b| b == b'\\').count() % 2 == 1
}

fn unquote_separator(directory: &[u8]) -> &[u8] {
    if !BUNDLED_GLOB && trailing_escape(directory) {
        &directory[..directory.len() - 1]
    } else {
        directory
    }
}

fn unquote(pattern: &[u8]) -> Vec<u8> {
    let mut output = Vec::new();
    let mut pos = 0;
    while pos < pattern.len() {
        if pattern[pos] == b'\\' {
            pos += 1;
            if pos == pattern.len() {
                break;
            }
        }
        output.push(pattern[pos]);
        pos += 1;
    }
    output
}

fn exists(path: &[u8], directory: bool) -> bool {
    if directory {
        fs::metadata(OsStr::from_bytes(path)).is_ok_and(|m| m.is_dir())
    } else {
        match fs::symlink_metadata(OsStr::from_bytes(path)) {
            Ok(_) => true,
            Err(error) => error.raw_os_error() == Some(75),
        }
    }
}

fn literal_exists(path: &[u8]) -> bool {
    if BUNDLED_GLOB {
        fs::metadata(OsStr::from_bytes(path)).is_ok()
    } else {
        exists(path, false)
    }
}

fn literal(pattern: &[u8]) -> Option<Result<Vec<u8>, Vec<u8>>> {
    if !pattern.is_empty() && !pattern.ends_with(b"/") && !scanned(pattern, true) {
        let name = if pattern.starts_with(b"//") && !pattern[2..].contains(&b'/') {
            &pattern[1..]
        } else {
            pattern
        };
        let local;
        let lookup = if name.contains(&b'/') {
            name
        } else {
            local = join(b".", name);
            &local
        };
        if !literal_exists(lookup) {
            return Some(Ok(Vec::new()));
        }
        if name.len().saturating_add(32) > MAX_OUTPUT {
            return Some(Err(LIMIT.to_vec()));
        }
        return Some(Ok(name.to_vec()));
    }
    None
}

impl Default for Wildcard {
    fn default() -> Self {
        Self::new(None)
    }
}

impl<O> Wildcard<O> {
    pub(crate) fn new(invalidation_observer: Option<(O, InvalidationObserver<O>)>) -> Self {
        Self {
            directories: HashMap::new(),
            paths: HashMap::new(),
            contents: Vec::new(),
            has_impossible: false,
            current_failures: None,
            unmapped_impossible: HashSet::new(),
            open_streams: 0,
            bytes: 0,
            generation: 0,
            database_history: None,
            invalidation_observer,
        }
    }

    pub fn rule(&mut self, pattern: &[u8]) -> Result<Vec<u8>, FilesystemError> {
        if rmake_core::filenames::archive_parts(pattern).is_some() {
            return self.archive_rule(pattern);
        }
        self.filename_glob(pattern)
    }

    pub(crate) fn filename_glob(&mut self, pattern: &[u8]) -> Result<Vec<u8>, FilesystemError> {
        let mut names = self.query(pattern, false, false, 0)?;
        if names.is_empty() {
            names.push(pattern.to_vec());
        }
        let mut output = Vec::new();
        for name in names {
            if output.len().saturating_add(name.len()).saturating_add(1) > MAX_OUTPUT {
                return Err(LIMIT.to_vec().into());
            }
            output.extend_from_slice(&name);
            output.push(0);
        }
        Ok(output)
    }

    /// Rule declarations keep complete archive-member names, unlike GNU's
    /// non-interned wildcard function. NUL delimiters preserve filename bytes.
    pub fn archive_rule(&mut self, pattern: &[u8]) -> Result<Vec<u8>, FilesystemError> {
        self.archive_rule_with_first_fallback(pattern, None)
    }

    pub(crate) fn archive_rule_with_first_fallback(
        &mut self,
        pattern: &[u8],
        first_fallback: Option<&std::cell::Cell<Option<usize>>>,
    ) -> Result<Vec<u8>, FilesystemError> {
        let Some((path, member)) = rmake_core::filenames::archive_parts(pattern) else {
            if let Some(first_fallback) = first_fallback {
                first_fallback.set(Some(0));
            }
            return Ok(pattern.to_vec());
        };
        let mut paths = if path.iter().any(|b| matches!(b, b'*' | b'?' | b'[')) {
            self.query(path, false, false, 0)?
        } else {
            vec![path.to_vec()]
        };
        if paths.is_empty() {
            paths.push(path.to_vec());
        }
        let mut output = Vec::new();
        let mut result_count = 0;
        for path in paths {
            let mut names = Vec::new();
            let mut bytes = 0usize;
            if magic(member)
                && let Ok(mut file) = posix::open_archive(&path)
            {
                let matcher = FilenameMatcher::new(member);
                #[cfg(all(target_arch = "x86_64", target_env = "musl"))]
                let _match_locale = crate::locale::ByteMatchLocale::select();
                crate::archive::scan(&mut file, &path, |entry| {
                    if matcher
                        .as_ref()
                        .is_some_and(|matcher| matcher.matches_bytes(entry.name))
                    {
                        bytes = bytes.saturating_add(path.len() + entry.name.len() + 3);
                        if bytes > MAX_OUTPUT {
                            return Err(LIMIT.to_vec().into());
                        }
                        names.push(entry.name.to_vec());
                    }
                    Ok(None::<()>)
                })?;
            }
            if names.is_empty() {
                if let Some(first_fallback) = first_fallback
                    && first_fallback.get().is_none()
                {
                    first_fallback.set(Some(result_count));
                }
                names.push(member.to_vec());
            } else {
                names.sort_unstable();
            }
            result_count += names.len();
            for member in names {
                if output
                    .len()
                    .saturating_add(path.len())
                    .saturating_add(member.len())
                    .saturating_add(3)
                    > MAX_OUTPUT
                {
                    return Err(LIMIT.to_vec().into());
                }
                output.extend_from_slice(&path);
                output.push(b'(');
                output.extend_from_slice(&member);
                output.extend_from_slice(b")\0");
            }
        }
        Ok(output)
    }

    pub fn invalidate(&mut self) {
        self.has_impossible = false;
        self.current_failures = None;
        self.unmapped_impossible.clear();
        self.generation = self.generation.wrapping_add(1);
        // GNU refreshes a stale directory on its next access, retaining other
        // open streams in the meantime. Only counter wrap needs a full reset.
        if self.generation == 0 {
            self.directories.clear();
            self.paths.clear();
            self.contents.clear();
            self.open_streams = 0;
            self.bytes = 0;
        }
    }

    pub fn set_database_history(&mut self, history: rmake_core::database::History) {
        self.database_history = Some(history);
    }

    pub fn generation(&self) -> u64 {
        self.generation
    }

    /// Borrow cached directory facts exactly as retained, including stale
    /// generations and physical aliases. Do not refresh, open/drain a stream,
    /// or sort entries.
    pub fn database_directories(&self) -> impl Iterator<Item = DirectoryObservation<'_>> {
        self.paths.iter().map(|(name, path)| {
            let identity = path.contents.and_then(|index| {
                self.directories
                    .iter()
                    .find_map(|(identity, old)| (*old == index).then_some(*identity))
            });
            let contents = path
                .contents
                .and_then(|index| self.contents.get(index))
                .map(|contents| DirectoryContents {
                    generation: contents.generation,
                    opened: contents.opened,
                    stream_open: contents.stream.is_some(),
                    impossible: contents.impossible.len(),
                    files: contents
                        .sorted
                        .as_ref()
                        .map_or(contents.pending.len(), Vec::len),
                });
            DirectoryObservation {
                name,
                path_generation: path.generation,
                identity,
                contents,
            }
        })
    }

    fn charge(&mut self, bytes: usize) -> Result<(), FilesystemError> {
        self.bytes = self.bytes.saturating_add(bytes);
        if self.bytes > MAX_OUTPUT * 8 {
            Err(LIMIT.to_vec().into())
        } else {
            Ok(())
        }
    }

    fn close_stream(&mut self, index: usize) {
        if self.contents[index].stream.take().is_some() {
            self.open_streams -= 1;
        }
    }

    fn clear_contents(&mut self, index: usize) {
        self.close_stream(index);
        self.bytes = self.bytes.saturating_sub(self.contents[index].bytes);
        self.contents[index] = Contents::default();
    }

    fn observe_invalidation(&self, path: &[u8], observed: Option<u64>) {
        if let Some((context, observer)) = &self.invalidation_observer {
            observer(context, path, observed, self.generation);
        }
    }

    fn directory(&mut self, path: &[u8]) -> Result<Option<usize>, FilesystemError> {
        let key_path = if path.is_empty() {
            b".".as_slice()
        } else {
            path
        };
        if let Some(history) = &self.database_history {
            history.record_directory(key_path);
        }
        if let Some(previous) = self.paths.get(key_path).copied() {
            if let Some(index) = previous.contents {
                let observed = self.contents[index].generation;
                if observed == Some(self.generation) {
                    return Ok(Some(index));
                }
                self.observe_invalidation(key_path, observed);
                self.clear_contents(index);
            } else if previous.generation == self.generation {
                return Ok(None);
            } else {
                self.observe_invalidation(key_path, Some(previous.generation));
            }
        } else {
            self.charge(key_path.len() + 64)?;
            if let Some(history) = &self.database_history {
                history.intern(key_path);
            }
        }
        let metadata = retry_interrupted(|| fs::metadata(OsStr::from_bytes(key_path)));
        let Ok(metadata) = metadata else {
            self.paths.insert(
                key_path.to_vec(),
                PathEntry {
                    contents: None,
                    generation: self.generation,
                },
            );
            return Ok(None);
        };
        let key = (metadata.dev(), metadata.ino());
        let index = if let Some(index) = self.directories.get(&key) {
            *index
        } else {
            self.charge(128)?;
            let index = self.contents.len();
            self.contents.push(Contents::default());
            self.directories.insert(key, index);
            index
        };
        self.paths.insert(
            key_path.to_vec(),
            PathEntry {
                contents: Some(index),
                generation: self.generation,
            },
        );
        if self.contents[index].generation != Some(self.generation) {
            self.clear_contents(index);
            let stream = directory::Stream::open(key_path).ok();
            let opened = stream.is_some();
            self.contents[index].generation = Some(self.generation);
            self.contents[index].opened = opened;
            self.contents[index].stream = stream;
            if opened {
                self.open_streams += 1;
                // GNU drains the newly opened tenth stream, keeping at most
                // nine partially read directories between queries.
                if self.open_streams == 10
                    && let Err(error) = self.read_directory(index, key_path, None)
                {
                    // Budget errors can occur before EOF. Release this newly
                    // opened stream just as for read failures, even on abort.
                    self.close_stream(index);
                    return Err(error);
                }
            }
        }
        Ok(Some(index))
    }

    fn next_entry(&mut self, index: usize, path: &[u8]) -> Result<Option<Entry>, FilesystemError> {
        let Some(stream) = &mut self.contents[index].stream else {
            return Ok(None);
        };
        match stream.next_entry() {
            Ok(Some(entry)) => {
                if let Some(history) = &self.database_history {
                    history.intern(entry.name.as_bytes());
                }
                let order = self.contents[index].next_order;
                self.contents[index].next_order = order
                    .checked_add(1)
                    .ok_or_else(|| FilesystemError::from(LIMIT.to_vec()))?;
                Ok(Some(Entry {
                    name: entry.name,
                    directory: entry.directory,
                    order,
                }))
            }
            Ok(None) => {
                self.close_stream(index);
                Ok(None)
            }
            Err(error) => {
                self.close_stream(index);
                let message = error.to_string();
                let suffix = error
                    .raw_os_error()
                    .map(|code| format!(" (os error {code})"))
                    .unwrap_or_default();
                let message = message.strip_suffix(&suffix).unwrap_or(&message);
                Err(FilesystemError::Unlocated(
                    [b"readdir ".as_slice(), path, b": ", message.as_bytes()].concat(),
                ))
            }
        }
    }

    fn read_all(&mut self, index: usize, path: &[u8]) -> Result<(), FilesystemError> {
        if self.contents[index].sorted.is_some() {
            return Ok(());
        }
        let mut entries: Vec<_> = std::mem::take(&mut self.contents[index].pending)
            .into_iter()
            .map(|(name, state)| Entry {
                name: name.0,
                directory: state.directory,
                order: state.order,
            })
            .collect();
        // A full glob needs no incremental hash index. Append directly and
        // sort once, retaining the latest type if a mutating stream repeats a
        // name. Partial lookups keep their hash table until a glob needs it.
        while let Some(entry) = self.next_entry(index, path)? {
            let bytes = entry.name.as_bytes().len() + 48;
            self.charge(bytes)?;
            self.contents[index].bytes += bytes;
            entries.push(entry);
        }
        entries.sort_by(|left, right| left.name.as_bytes().cmp(right.name.as_bytes()));
        let mut discarded = 0;
        entries.dedup_by(|later, earlier| {
            if later.name == earlier.name {
                earlier.directory = later.directory;
                discarded += later.name.as_bytes().len() + 48;
                true
            } else {
                false
            }
        });
        self.bytes = self.bytes.saturating_sub(discarded);
        self.contents[index].bytes = self.contents[index].bytes.saturating_sub(discarded);
        self.contents[index].sorted = Some(entries);
        Ok(())
    }

    fn read_directory(
        &mut self,
        index: usize,
        path: &[u8],
        filename: Option<&[u8]>,
    ) -> Result<bool, FilesystemError> {
        let Some(filename) = filename else {
            self.read_all(index, path)?;
            return Ok(false);
        };
        if filename.is_empty() {
            return Ok(self.contents[index].opened);
        }
        if let Some(entries) = &self.contents[index].sorted {
            return Ok(entries
                .binary_search_by(|entry| entry.name.as_bytes().cmp(filename))
                .is_ok());
        }
        if self.contents[index].pending.contains_key(filename) {
            return Ok(true);
        }
        while let Some(entry) = self.next_entry(index, path)? {
            let matches = filename == entry.name.as_bytes();
            if !self.contents[index]
                .pending
                .contains_key(entry.name.as_bytes())
            {
                let bytes = entry.name.as_bytes().len() + 48;
                self.charge(bytes)?;
                self.contents[index].bytes += bytes;
            }
            self.contents[index]
                .pending
                .entry(Name(entry.name))
                .and_modify(|known| known.directory = entry.directory)
                .or_insert(EntryState {
                    directory: entry.directory,
                    order: entry.order,
                });
            if matches {
                return Ok(true);
            }
        }
        // A negative membership probe leaves the completed hash table ready
        // for later probes; sorting is needed only if a wildcard consumes it.
        Ok(false)
    }

    /// Retain the directory-name observation used by VPATH construction.
    /// Missing/unopenable directories still have a named cache record; this
    /// operation does not drain the directory or test any member filename.
    pub fn directory_name(&mut self, path: &[u8]) -> Result<Vec<u8>, FilesystemError> {
        self.directory(path)?;
        Ok(if path.is_empty() {
            b".".to_vec()
        } else {
            path.to_vec()
        })
    }

    fn split_member(path: &[u8]) -> (&[u8], &[u8]) {
        match path.iter().rposition(|byte| *byte == b'/') {
            None => (b".".as_slice(), path),
            Some(0) => (b"/".as_slice(), &path[1..]),
            Some(slash) => (&path[..slash], &path[slash + 1..]),
        }
    }

    // A child invalidates search hits immediately. The previous entries
    // remain visible in -p until the physical directory is refreshed.
    pub(crate) fn is_impossible(&self, path: &[u8]) -> bool {
        if !self.has_impossible {
            return false;
        }
        let (parent, name) = Self::split_member(path);
        if parent == b"."
            && let Some(index) = self.current_failures
        {
            return self.contents[index].impossible.contains(name);
        }
        if let Some(index) = self.paths.get(parent).and_then(|entry| entry.contents) {
            let contents = &self.contents[index];
            return contents.generation == Some(self.generation)
                && contents.impossible.contains(name);
        }
        self.unmapped_impossible.contains(path)
    }

    pub(crate) fn has_impossible(&self) -> bool {
        self.has_impossible
    }

    // Attaching the failed search must not reopen a directory or advance its stream.
    pub(crate) fn record_impossible(&mut self, path: &[u8]) {
        let (parent, name) = Self::split_member(path);
        self.has_impossible = true;
        if let Some(index) = self.paths.get(parent).and_then(|entry| entry.contents) {
            if parent == b"." && self.contents[index].generation == Some(self.generation) {
                self.current_failures = Some(index);
            }
            self.contents[index].impossible.insert(name.to_vec());
        } else {
            self.unmapped_impossible.insert(path.to_vec());
        }
    }

    /// Literal directory membership for rule search, distinct from glob's
    /// fresh literal lstat. Archive interpretation belongs to the caller.
    pub fn file_exists(&mut self, path: &[u8]) -> Result<bool, FilesystemError> {
        let (parent, filename) = Self::split_member(path);
        let Some(index) = self.directory(parent)? else {
            return Ok(false);
        };
        self.read_directory(index, parent, Some(filename))
    }

    fn entries(
        &mut self,
        path: &[u8],
        collated: bool,
    ) -> Result<(&[Entry], Option<&[usize]>), FilesystemError> {
        let Some(index) = self.directory(path)? else {
            return Ok((&[], None));
        };
        if self.contents[index].sorted.is_none() {
            self.read_all(index, path)?;
        }
        if collated && self.contents[index].collation_rank.is_none() {
            let entries = self.contents[index].sorted.as_deref().unwrap_or_default();
            let mut insertion: Vec<_> = (0..entries.len()).collect();
            insertion.sort_unstable_by_key(|index| entries[*index].order);
            let names: Vec<_> = insertion
                .iter()
                .map(|index| entries[*index].name.as_bytes())
                .collect();
            let order = rmake_core::file_records::traversal_order(&names, 128)
                .expect("fixed directory table capacity");
            let mut rank = vec![0; entries.len()].into_boxed_slice();
            for (position, index) in order.into_iter().enumerate() {
                rank[insertion[index]] = position;
            }
            let bytes = rank.len() * std::mem::size_of::<usize>();
            self.charge(bytes)?;
            self.contents[index].bytes += bytes;
            self.contents[index].collation_rank = Some(rank);
        }
        let contents = &self.contents[index];
        Ok((
            contents.sorted.as_deref().unwrap_or_default(),
            contents.collation_rank.as_deref(),
        ))
    }

    fn paths(&mut self, pattern: &[u8]) -> Result<Vec<Vec<u8>>, FilesystemError> {
        if let Some(result) = literal(pattern) {
            return result
                .map(|path| {
                    if path.is_empty() {
                        Vec::new()
                    } else {
                        vec![path]
                    }
                })
                .map_err(Into::into);
        }
        self.query(pattern, false, false, 0)
    }

    fn query(
        &mut self,
        text: &[u8],
        directories_only: bool,
        mark: bool,
        depth: usize,
    ) -> Result<Vec<Vec<u8>>, FilesystemError> {
        if depth > 512 {
            return Err(LIMIT.to_vec().into());
        }
        if text.is_empty() {
            return Ok(Vec::new());
        }
        let slash = text.iter().rposition(|&b| b == b'/');
        // A directory suffix is a query for its parent with directory marking.
        // Its spelling follows the Linux glob boundary, including repeated '/'.
        if text.ends_with(b"/") && slash.is_some_and(|pos| pos > 1) {
            let parent = unquote_separator(&text[..text.len() - 1]);
            return self.query(parent, true, true, depth + 1);
        }
        let (parent, leaf, prefix) = match slash {
            None => (b".".as_slice(), text, false),
            Some(pos) if pos == 0 || (!BUNDLED_GLOB && pos == 1 && text[0] == b'\\') => {
                (b"/".as_slice(), &text[pos + 1..], true)
            }
            Some(pos) => (&text[..pos], &text[pos + 1..], true),
        };
        let parents = if scanned(parent, false) {
            self.query(unquote_separator(parent), true, false, depth + 1)?
        } else if BUNDLED_GLOB {
            vec![parent.to_vec()]
        } else {
            vec![unquote(parent)]
        };
        let mut result = Vec::new();
        let mut bytes = 0usize;
        let collation = crate::locale::Collation::current();
        let mut rank_base = 0usize;
        for parent in parents {
            let mut emit = |name: &[u8], rank: usize| -> Result<(), FilesystemError> {
                let mut path = if prefix {
                    join(&parent, name)
                } else {
                    name.to_vec()
                };
                if mark && exists(&path, true) {
                    path.push(b'/');
                }
                bytes = bytes.saturating_add(path.len() + 32);
                if bytes > MAX_OUTPUT {
                    return Err(LIMIT.to_vec().into());
                }
                if !collation.is_bytewise() {
                    let rank = rank_base
                        .checked_add(rank)
                        .ok_or_else(|| FilesystemError::from(LIMIT.to_vec()))?;
                    path.reserve(1 + size_of::<usize>());
                    path.push(0);
                    path.extend_from_slice(&rank.to_ne_bytes());
                }
                result.push(path);
                Ok(())
            };
            if scanned(leaf, true) {
                // An unmatched final escape cannot match in the bundled
                // matcher, but glob still opens and reads this directory.
                let rejected_escape = BUNDLED_GLOB && trailing_escape(leaf);
                let Some(matcher) = FilenameMatcher::new(leaf) else {
                    continue;
                };
                let (entries, rank) = self.entries(&parent, !collation.is_bytewise())?;
                #[cfg(all(target_arch = "x86_64", target_env = "musl"))]
                let _match_locale = crate::locale::ByteMatchLocale::select();
                for (index, entry) in entries.iter().enumerate() {
                    if !rejected_escape
                        && matcher.matches(&entry.name)
                        && (!directories_only
                            || entry.directory.unwrap_or_else(|| {
                                BUNDLED_GLOB || exists(&join(&parent, entry.name.as_bytes()), true)
                            }))
                    {
                        emit(
                            entry.name.as_bytes(),
                            rank.map_or(index, |rank| rank[index]),
                        )?;
                    }
                }
                rank_base = rank_base
                    .checked_add(entries.len())
                    .ok_or_else(|| FilesystemError::from(LIMIT.to_vec()))?;
            } else if literal_exists(&join(&parent, leaf)) {
                emit(leaf, 0)?;
                rank_base = rank_base
                    .checked_add(1)
                    .ok_or_else(|| FilesystemError::from(LIMIT.to_vec()))?;
            }
        }
        collation.sort(&mut result);
        Ok(result)
    }

    pub fn expand(&mut self, pattern: &[u8]) -> Result<Vec<u8>, FilesystemError> {
        let (path, member) = rmake_core::filenames::archive_parts(pattern)
            .map_or((pattern, None), |(path, member)| (path, Some(member)));
        if member.is_none()
            && let Some(result) = literal(path)
        {
            return result.map_err(Into::into);
        }
        let mut paths = if member.is_some() {
            self.paths(path)?
        } else {
            self.query(path, false, false, 0)?
        };
        if member.is_none() && paths.len() == 1 {
            return Ok(paths.pop().unwrap());
        }
        let mut output = Vec::new();
        for matched in paths {
            let repeats = if let Some(member) = member {
                if magic(member) {
                    archive_matches(&matched, member, self.database_history.as_ref())?
                } else {
                    0
                }
            } else {
                0
            };
            if repeats > 0 {
                // GNU 4.4.1's non-interned filename sequence exposes the original
                // archive pattern once for each matching member, with no member.
                for _ in 0..repeats {
                    append(&mut output, path)?;
                }
            } else {
                let mut name = matched;
                if let Some(member) = member {
                    name.push(b'(');
                    name.extend_from_slice(member);
                    name.push(b')');
                }
                append(&mut output, &name)?;
            }
        }
        Ok(output)
    }
}

fn append(output: &mut Vec<u8>, value: &[u8]) -> Result<(), Vec<u8>> {
    if output.len().saturating_add(value.len()).saturating_add(1) > MAX_OUTPUT {
        return Err(LIMIT.to_vec());
    }
    if !output.is_empty() {
        output.push(b' ');
    }
    output.extend_from_slice(value);
    Ok(())
}

fn archive_matches(
    path: &[u8],
    pattern: &[u8],
    history: Option<&rmake_core::database::History>,
) -> Result<usize, FilesystemError> {
    let Ok(mut file) = posix::open_archive(path) else {
        return Ok(0);
    };
    let matcher = FilenameMatcher::new(pattern);
    let mut count = 0;
    #[cfg(all(target_arch = "x86_64", target_env = "musl"))]
    let _match_locale = crate::locale::ByteMatchLocale::select();
    crate::archive::scan(&mut file, path, |member| {
        if matcher
            .as_ref()
            .is_some_and(|matcher| matcher.matches_bytes(member.name))
        {
            count += 1;
            if count > MAX_OUTPUT / (path.len() + 1) {
                return Err(LIMIT.to_vec().into());
            }
            if let Some(history) = history {
                // The archive scan interns the complete member before the
                // wildcard expression emits the archive spelling.
                let name = [path, b"(", member.name, b")"].concat();
                history.intern(&name);
            }
        }
        Ok(None::<()>)
    })?;
    Ok(count)
}

#[cfg(test)]
mod stream_budget_tests {
    use super::*;

    #[test]
    fn repeated_directory_entry_updates_type_without_moving_its_insertion() {
        let root = std::env::temp_dir().join(format!(
            "rmake-dir-order-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir(&root).unwrap();
        fs::create_dir(root.join("entry")).unwrap();
        struct Remove(std::path::PathBuf);
        impl Drop for Remove {
            fn drop(&mut self) {
                let _ = fs::remove_dir_all(&self.0);
            }
        }
        let _remove = Remove(root.clone());
        let path = root.as_os_str().as_bytes();
        for partial in [false, true] {
            let mut cache = Wildcard::default();
            let index = cache.directory(path).unwrap().unwrap();
            // A prior observation may recur while a directory stream changes.
            // Reuse the actual stream to exercise both accumulation paths.
            cache.contents[index].pending.insert(
                Name(CString::new("entry").unwrap()),
                EntryState {
                    directory: Some(false),
                    order: 7,
                },
            );
            cache.contents[index].next_order = 8;
            if partial {
                assert!(!cache.read_directory(index, path, Some(b"missing")).unwrap());
            }
            let (entries, _) = cache.entries(path, false).unwrap();
            let entry = entries
                .iter()
                .find(|entry| entry.name.as_bytes() == b"entry")
                .unwrap();
            assert_eq!(entry.directory, Some(true));
            assert_eq!(entry.order, 7);
        }
    }

    #[test]
    fn allocation_failure_while_draining_tenth_stream_releases_it() {
        let root = std::env::temp_dir().join(format!(
            "rmake-dir-budget-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir(&root).unwrap();
        struct Remove(std::path::PathBuf);
        impl Drop for Remove {
            fn drop(&mut self) {
                let _ = fs::remove_dir_all(&self.0);
            }
        }
        let remove = Remove(root);
        let mut cache = Wildcard::default();
        for index in 0..10 {
            let directory = remove.0.join(index.to_string());
            fs::create_dir(&directory).unwrap();
            fs::write(directory.join("input"), b"original").unwrap();
            if index < 9 {
                assert!(
                    cache
                        .file_exists(directory.join("input").as_os_str().as_bytes())
                        .unwrap()
                );
            }
        }
        let last = remove.0.join("9");
        // Inject a budget failure after opening the tenth directory, at its
        // first entry allocation. This must not retain a tenth live stream.
        cache.bytes = MAX_OUTPUT * 8 - (last.as_os_str().as_bytes().len() + 64 + 128);
        assert!(
            cache
                .file_exists(last.join("input").as_os_str().as_bytes())
                .is_err()
        );
        assert_eq!(cache.open_streams, 9);
        assert!(cache.contents.last().unwrap().stream.is_none());
    }
}

#[cfg(test)]
mod database_view_tests {
    use super::*;

    #[test]
    fn failed_searches_follow_physical_directory_refresh() {
        let mut cache = Wildcard::default();
        cache.directory_name(b".").unwrap();
        cache.directory_name(b"./.").unwrap();
        cache.record_impossible(b"unbuildable");
        cache.record_impossible(b"././unbuildable");
        assert!(cache.is_impossible(b"unbuildable"));
        assert!(cache.is_impossible(b"././unbuildable"));
        assert!(!cache.is_impossible(b"other"));
        cache.invalidate();
        assert!(!cache.is_impossible(b"unbuildable"));
        assert!(cache.database_directories().all(|view| {
            let contents = view.contents.unwrap();
            contents.impossible == 1 && contents.files == 0 && contents.stream_open
        }));
        cache.directory_name(b"./.").unwrap();
        cache.record_impossible(b"././replacement");
        assert!(cache.is_impossible(b"replacement"));
        assert!(!cache.is_impossible(b"unbuildable"));
    }

    #[test]
    fn failed_search_without_a_parent_record_is_spelling_local() {
        let mut cache = Wildcard::default();
        cache.record_impossible(b"absent/item");
        assert!(cache.is_impossible(b"absent/item"));
        assert!(!cache.is_impossible(b"other/item"));
        assert_eq!(cache.database_directories().count(), 0);
        cache.invalidate();
        assert!(!cache.is_impossible(b"absent/item"));
    }

    #[test]
    fn diagnostic_view_borrows_failed_stat_failed_open_aliases_and_stale_contents() {
        let mut cache = Wildcard {
            generation: 9,
            ..Wildcard::default()
        };
        let mut populated = Contents {
            generation: Some(7),
            opened: true,
            ..Contents::default()
        };
        for (order, name) in [b".".as_slice(), b"..", b"input"].into_iter().enumerate() {
            populated.pending.insert(
                Name(CString::new(name).unwrap()),
                EntryState {
                    directory: None,
                    order: order as u32,
                },
            );
        }
        populated.next_order = 3;
        cache.contents = vec![
            populated,
            Contents {
                generation: Some(8),
                ..Contents::default()
            },
        ];
        cache.directories.insert((42, 99), 0);
        cache.directories.insert((42, 100), 1);
        for (name, contents, generation) in [
            (b".".as_slice(), Some(0), 7),
            (b"alias", Some(0), 7),
            (b"unopened", Some(1), 8),
            (b"missing", None, 9),
        ] {
            cache.paths.insert(
                name.to_vec(),
                PathEntry {
                    contents,
                    generation,
                },
            );
        }
        let views = cache
            .database_directories()
            .map(|view| (view.name, view))
            .collect::<HashMap<_, _>>();
        let first = views[b".".as_slice()];
        assert_eq!(first.identity, Some((42, 99)));
        assert_eq!(first.path_generation, 7);
        assert_eq!(
            first.contents,
            Some(DirectoryContents {
                generation: Some(7),
                opened: true,
                stream_open: false,
                files: 3,
                impossible: 0,
            })
        );
        assert_eq!(views[b"alias".as_slice()].contents, first.contents);
        assert_eq!(views[b"alias".as_slice()].identity, first.identity);
        assert!(!views[b"unopened".as_slice()].contents.unwrap().opened);
        assert_eq!(views[b"missing".as_slice()].identity, None);
        assert_eq!(views[b"missing".as_slice()].contents, None);
        assert_eq!(cache.generation, 9);
        assert_eq!(cache.contents[0].pending.len(), 3);
        assert!(cache.contents[0].sorted.is_none());
        assert_eq!(cache.open_streams, 0);
    }

    #[test]
    fn diagnostic_view_counts_finished_sorted_entries_without_allocating_a_new_index() {
        let mut cache = Wildcard::default();
        cache.contents.push(Contents {
            generation: Some(0),
            opened: true,
            sorted: Some(vec![
                Entry {
                    name: CString::new("a").unwrap(),
                    directory: None,
                    order: 0,
                },
                Entry {
                    name: CString::new("b").unwrap(),
                    directory: None,
                    order: 1,
                },
            ]),
            next_order: 2,
            ..Contents::default()
        });
        cache.directories.insert((1, 2), 0);
        cache.paths.insert(
            b"cached".to_vec(),
            PathEntry {
                contents: Some(0),
                generation: 0,
            },
        );
        assert_eq!(
            cache
                .database_directories()
                .next()
                .unwrap()
                .contents
                .unwrap()
                .files,
            2
        );
        assert!(cache.contents[0].pending.is_empty());
        assert_eq!(cache.contents[0].sorted.as_ref().unwrap().len(), 2);
    }
    #[test]
    fn directory_name_retains_open_state_without_enumerating_members() {
        let root = std::env::temp_dir().join(format!(
            "rmake-dir-name-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir(&root).unwrap();
        fs::write(root.join("member"), b"present").unwrap();
        let mut cache = Wildcard::default();
        let name = root.as_os_str().as_bytes();
        assert_eq!(cache.directory_name(name).unwrap(), name);
        let retained = cache.database_directories().next().unwrap();
        assert!(retained.contents.unwrap().opened);
        assert!(retained.contents.unwrap().stream_open);
        assert_eq!(retained.contents.unwrap().files, 0);
        assert!(
            cache
                .file_exists(root.join("member").as_os_str().as_bytes())
                .unwrap()
        );
        drop(cache);
        fs::remove_dir_all(root).unwrap();
    }
}
