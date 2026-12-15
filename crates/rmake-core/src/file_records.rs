// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright 2026 Jeff DaSilva

//! Observable GNU file-record traversal order and lookup identity.
//! Rule contents and explicit/intermediate flags live separately from this index.
//! The fingerprint is the Jenkins three-lane string permutation used by the
//! pinned Linux oracle. Numeric vectors are observations, not upstream tests.

use std::collections::HashMap;
use std::num::NonZeroUsize;

const INLINE_FILENAME_BYTES: usize = 15;

/// Identity of a live file record within one file table. Rehashing an entry
/// preserves this value even when its lookup spelling changes.
#[derive(Clone, Copy, Debug, Eq, Hash, PartialEq)]
pub struct FileRecordId(NonZeroUsize);

#[derive(Clone, Copy)]
pub struct FileRecordEntry<'a> {
    pub id: FileRecordId,
    pub lookup_name: &'a [u8],
    pub logical_name: &'a [u8],
}

#[derive(Clone)]
enum FileSlot {
    Unused,
    Deleted,
    Short {
        id: FileRecordId,
        length: u8,
        bytes: [u8; INLINE_FILENAME_BYTES],
    },
    Long {
        id: FileRecordId,
        name: Box<[u8]>,
    },
}

impl FileSlot {
    fn new(name: &[u8], id: FileRecordId) -> Self {
        if name.len() > INLINE_FILENAME_BYTES {
            return Self::Long {
                id,
                name: name.into(),
            };
        }
        let mut bytes = [0; INLINE_FILENAME_BYTES];
        bytes[..name.len()].copy_from_slice(name);
        Self::Short {
            id,
            length: name.len() as u8,
            bytes,
        }
    }

    fn name(&self) -> Option<&[u8]> {
        match self {
            Self::Unused | Self::Deleted => None,
            Self::Short { length, bytes, .. } => Some(&bytes[..usize::from(*length)]),
            Self::Long { name, .. } => Some(name),
        }
    }

    fn id(&self) -> Option<FileRecordId> {
        match self {
            Self::Unused | Self::Deleted => None,
            Self::Short { id, .. } | Self::Long { id, .. } => Some(*id),
        }
    }
}

#[derive(Clone)]
struct FileLookupSnapshot {
    next_id: NonZeroUsize,
    changed: HashMap<Vec<u8>, Option<FileRecordId>>,
}

impl FileLookupSnapshot {
    fn remember(&mut self, name: &[u8], owner: Option<FileRecordId>) {
        self.changed
            .entry(name.to_vec())
            .or_insert(owner.filter(|id| id.0 < self.next_id));
    }
}

#[derive(Clone)]
pub struct FileRecords {
    database_history: Option<crate::database::History>,
    // Keeping tombstones preserves collision chains on renaming.
    slots: Vec<FileSlot>,
    next_id: NonZeroUsize,
    lookup_snapshot: Option<FileLookupSnapshot>,
    live: usize,
    empty: usize,
    rehashed_names: HashMap<Vec<u8>, Vec<u8>>,
}

impl Default for FileRecords {
    fn default() -> Self {
        Self {
            database_history: None,
            slots: vec![FileSlot::Unused; 1024],
            next_id: NonZeroUsize::MIN,
            lookup_snapshot: None,
            live: 0,
            empty: 1024,
            rehashed_names: HashMap::new(),
        }
    }
}

impl FileRecords {
    pub(crate) fn enable_database_history(&mut self, history: crate::database::History) {
        self.database_history = Some(history);
    }

    fn position(&self, name: &[u8]) -> (usize, bool) {
        self.position_hashed(name, fingerprint(name))
    }

    fn position_hashed(&self, name: &[u8], fingerprint: u32) -> (usize, bool) {
        let mask = self.slots.len() - 1;
        let mut position = fingerprint as usize & mask;
        let mut deleted = None;
        loop {
            match &self.slots[position] {
                FileSlot::Unused => return (deleted.unwrap_or(position), false),
                FileSlot::Deleted => {
                    deleted.get_or_insert(position);
                }
                slot if slot.name() == Some(name) => return (position, true),
                _ => {}
            }
            position = (position + 1) & mask;
        }
    }

    pub fn contains(&self, name: &[u8]) -> bool {
        !name.is_empty() && self.position(name).1
    }

    /// Resolve an exact lookup key without following a logical spelling.
    pub fn id(&self, lookup: &[u8]) -> Option<FileRecordId> {
        if lookup.is_empty() {
            return None;
        }
        let (position, found) = self.position(lookup);
        found.then(|| self.slots[position].id()).flatten()
    }

    /// Remember lookup owners at the start of a queue without probing its
    /// names. Only keys that change during a subsequent move need records.
    pub fn begin_lookup_snapshot(&mut self) {
        self.lookup_snapshot = Some(FileLookupSnapshot {
            next_id: self.next_id,
            changed: HashMap::new(),
        });
    }

    /// Return the snapshot owner of a moved key, if that key was occupied.
    pub fn moved_lookup_id_at_snapshot(&self, name: &[u8]) -> Option<FileRecordId> {
        self.lookup_snapshot
            .as_ref()?
            .changed
            .get(name)
            .copied()
            .flatten()
    }

    /// GNU prerequisite binding observes the existing file first and enters
    /// a new record only when absent. A found builtin retains its origin.
    pub fn enter_prerequisite(&mut self, name: &[u8]) {
        if name.is_empty() {
            return;
        }
        let fingerprint = fingerprint(name);
        if let Some(history) = &self.database_history {
            history.record_file_lookup_hashed(name, fingerprint);
        }
        let (position, found) = self.position_hashed(name, fingerprint);
        if !found {
            if let Some(history) = &self.database_history {
                history.record_file_enter_hashed(name, fingerprint);
            }
            self.insert_at(name, position, None);
        }
    }

    /// Install a declarative default without turning an existing explicit
    /// user's record back into a builtin. Ordinary enters clear that origin.
    pub fn insert_builtin(&mut self, name: &[u8]) {
        let explicit = self.contains(name)
            && self
                .database_history
                .as_ref()
                .is_some_and(|history| !history.is_builtin_file(name));
        self.insert(name);
        if !explicit && let Some(history) = &self.database_history {
            history.mark_file_builtin(name);
        }
    }

    pub fn insert(&mut self, name: &[u8]) {
        self.insert_with_id(name, None);
    }

    fn insert_with_id(&mut self, name: &[u8], id: Option<FileRecordId>) {
        if name.is_empty() {
            return;
        }
        let fingerprint = fingerprint(name);
        if let Some(history) = &self.database_history {
            history.record_file_enter_hashed(name, fingerprint);
        }
        let (position, found) = self.position_hashed(name, fingerprint);
        if !found {
            if id.is_some()
                && let Some(snapshot) = &mut self.lookup_snapshot
            {
                // A moved owner can be older than the snapshot, but its
                // destination was vacant before this first move into it.
                snapshot.remember(name, None);
            }
            self.insert_at(name, position, id);
        }
    }

    fn insert_at(&mut self, name: &[u8], position: usize, id: Option<FileRecordId>) {
        let id = id.unwrap_or_else(|| {
            let id = self.next_id;
            self.next_id = id.checked_add(1).expect("file record identity overflow");
            FileRecordId(id)
        });
        if matches!(self.slots[position], FileSlot::Unused) {
            self.empty -= 1;
        }
        self.slots[position] = FileSlot::new(name, id);
        self.live += 1;
        if self.empty < self.slots.len() / 16 {
            let size = if self.live >= self.slots.len() * 15 / 16 {
                self.slots.len() * 2
            } else {
                self.slots.len()
            };
            let previous = std::mem::replace(&mut self.slots, vec![FileSlot::Unused; size]);
            self.empty = size;
            self.live = 0;
            // Existing owned keys can move without allocating new names.
            // This is physical placement only: the logical history already
            // recorded its own growth at the original insertion boundary.
            for slot in previous {
                let Some(name) = slot.name() else {
                    continue;
                };
                let (position, found) = self.position(name);
                debug_assert!(!found);
                self.slots[position] = slot;
                self.empty -= 1;
                self.live += 1;
            }
        }
    }

    /// Lookup spelling and recipe/cleanup spelling differ for tentative VPATH.
    pub fn logical_name(&self, key: &[u8]) -> Option<&[u8]> {
        self.rehashed_names.get(key).map(Vec::as_slice)
    }

    fn current_key(&self, name: &[u8]) -> Vec<u8> {
        if self.contains(name) {
            return name.to_vec();
        }
        self.rehashed_names
            .iter()
            .find(|(_, original)| original.as_slice() == name)
            .map_or_else(|| name.to_vec(), |(key, _)| key.clone())
    }

    fn move_key(&mut self, from: &[u8], to: &[u8]) {
        let (position, found) = self.position(from);
        let mut id = None;
        if found {
            if let Some(history) = &self.database_history {
                history.record_file_remove(from);
            }
            id = self.slots[position].id();
            if let Some(snapshot) = &mut self.lookup_snapshot {
                snapshot.remember(from, id);
            }
            self.slots[position] = FileSlot::Deleted;
            self.live -= 1;
        }
        // A merge keeps the existing destination slot and its identity.
        self.insert_with_id(to, id);
    }

    pub fn rehash(&mut self, from: &[u8], to: &[u8]) {
        if from == to || from.is_empty() || to.is_empty() {
            return;
        }
        let key = self.current_key(from);
        if key == to || self.contains(to) {
            return;
        }
        let original = self
            .rehashed_names
            .remove(&key)
            .unwrap_or_else(|| from.to_vec());
        self.move_key(&key, to);
        self.rehashed_names.insert(to.to_vec(), original);
    }

    /// Adopt the spelling of an existing tentative key. The old name
    /// may already belong to a different, newly entered file record.
    pub fn adopt_rehashed_name(&mut self, key: &[u8]) {
        self.rehashed_names.remove(key);
    }

    pub fn rename(&mut self, from: &[u8], to: &[u8]) {
        if from == to || from.is_empty() || to.is_empty() {
            return;
        }
        let key = self.current_key(from);
        if key == to {
            self.rehashed_names.remove(to);
            return;
        }
        let destination = self.contains(to);
        self.rehashed_names.remove(&key);
        self.move_key(&key, to);
        if !destination {
            self.rehashed_names.remove(to);
        }
    }

    pub fn slots_len(&self) -> usize {
        self.slots.len()
    }

    pub fn name_in_slot(&self, index: usize) -> Option<&[u8]> {
        self.slots.get(index).and_then(FileSlot::name)
    }

    pub fn entries(&self) -> impl Iterator<Item = FileRecordEntry<'_>> {
        self.slots.iter().filter_map(|slot| {
            let lookup_name = slot.name()?;
            Some(FileRecordEntry {
                id: slot.id().expect("live file slot"),
                lookup_name,
                logical_name: self.logical_name(lookup_name).unwrap_or(lookup_name),
            })
        })
    }

    pub fn names(&self) -> impl Iterator<Item = &[u8]> {
        self.entries().map(|entry| entry.logical_name)
    }
}

/// Slot traversal for a freshly populated filename table. The borrowed input
/// is insertion order; the returned indices never copy or modify its names.
/// Directory globbing uses this order before a stable locale collation, where
/// distinct byte names can compare equal. No table or string storage escapes.
pub fn traversal_order(names: &[&[u8]], initial: usize) -> Option<Vec<usize>> {
    if initial < 16 || !initial.is_power_of_two() {
        return None;
    }
    fn insert(slots: &mut [usize], names: &[&[u8]], item: usize) -> bool {
        let mask = slots.len() - 1;
        let mut position = fingerprint(names[item]) as usize & mask;
        loop {
            if slots[position] == usize::MAX {
                slots[position] = item;
                return true;
            }
            if names[slots[position]] == names[item] {
                slots[position] = item;
                return false;
            }
            position = (position + 1) & mask;
        }
    }
    let mut slots = vec![usize::MAX; initial];
    let mut live = 0;
    for item in 0..names.len() {
        live += usize::from(insert(&mut slots, names, item));
        if live > slots.len() * 15 / 16 {
            let size = slots.len().checked_mul(2)?;
            let old = std::mem::replace(&mut slots, vec![usize::MAX; size]);
            for item in old.into_iter().filter(|item| *item != usize::MAX) {
                insert(&mut slots, names, item);
            }
        }
    }
    slots.retain(|item| *item != usize::MAX);
    Some(slots)
}

pub(crate) fn fingerprint(name: &[u8]) -> u32 {
    let mut lanes = [0xdead_beef_u32; 3];
    let mut blocks = name.chunks_exact(12);
    for block in &mut blocks {
        for (lane, word) in lanes.iter_mut().zip(block.chunks_exact(4)) {
            let word = u32::from_le_bytes(word.try_into().expect("four-byte word"));
            *lane = lane.wrapping_add(word);
        }
        for (step, angle) in [4, 6, 8, 16, 19, 4].into_iter().enumerate() {
            let target = step % 3;
            let previous = (target + 2) % 3;
            let next = (target + 1) % 3;
            lanes[target] =
                lanes[target].wrapping_sub(lanes[previous]) ^ lanes[previous].rotate_left(angle);
            lanes[previous] = lanes[previous].wrapping_add(lanes[next]);
        }
    }
    for (lane, tail) in lanes.iter_mut().zip(blocks.remainder().chunks(4)) {
        let word = match *tail {
            [a] => [a, 0, 0, 0],
            [a, b] => [a, b, 0, 0],
            [a, b, c] => [a, b, c, 0],
            [a, b, c, d] => [a, b, c, d],
            _ => unreachable!("each chunk has one to four bytes"),
        };
        *lane = lane.wrapping_add(u32::from_le_bytes(word));
    }
    for (step, angle) in [14, 11, 25, 16, 4, 14, 24].into_iter().enumerate() {
        let target = (step + 2) % 3;
        let previous = (target + 2) % 3;
        lanes[target] =
            (lanes[target] ^ lanes[previous]).wrapping_sub(lanes[previous].rotate_left(angle));
    }
    lanes[2].wrapping_add((name.len() & !3) as u32)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn filename_storage_keeps_raw_bytes_across_the_inline_boundary() {
        let short = b"12345678901234\xff";
        let long = b"12345678901234\xffX";
        let mut records = FileRecords::default();
        records.insert(short);
        records.insert(long);
        let short_slot = records.position(short).0;
        let long_slot = records.position(long).0;
        assert_eq!(records.name_in_slot(short_slot), Some(short.as_slice()));
        assert_eq!(records.name_in_slot(long_slot), Some(long.as_slice()));

        let cloned = records.clone();
        records.rename(long, short);
        assert!(!records.contains(long));
        assert_eq!(records.name_in_slot(short_slot), Some(short.as_slice()));
        assert_eq!(cloned.name_in_slot(long_slot), Some(long.as_slice()));

        records.rename(short, long);
        assert!(!records.contains(short));
        assert!(records.contains(long));
        assert_eq!(records.names().collect::<Vec<_>>(), [long.as_slice()]);
    }

    #[test]
    fn filename_moves_and_merges_retire_the_actual_logical_key() {
        let history = crate::database::History::default();
        let mut records = FileRecords::default();
        records.enable_database_history(history.clone());
        records.insert(b"alpha");
        records.rehash(b"alpha", b"beta");
        assert_eq!(history.file_stats().filled, 1);
        assert_eq!(history.file_stats().lookups, 3); // enter, remove, enter
        assert_eq!(records.names().collect::<Vec<_>>(), [b"alpha"]);
        records.insert(b"gamma");
        records.rename(b"alpha", b"gamma");
        assert_eq!(records.names().collect::<Vec<_>>(), [b"gamma"]);
        assert_eq!(history.file_stats().filled, records.names().count());
        assert_eq!(history.file_stats().lookups, 6);
    }

    #[test]
    fn directory_traversal_preserves_raw_equal_collation_keys_across_growth() {
        let mut names: Vec<Vec<u8>> = [
            b".".as_slice(),
            b"..",
            b"Makefile",
            b"fZ",
            b"fa",
            b"fE",
            b"f\xc3\x89",
            b"f\x80",
            b"f\xff",
            b"f\xc3",
            b"f\xc3(",
        ]
        .into_iter()
        .map(<[u8]>::to_vec)
        .collect();
        // These distinct raw names have the same fr_FR.UTF-8 collation key.
        // Original GNU2 fixtures pin their observable order before/after each
        // directory-table growth, independently of the Rust map layout.
        for (padding, expected) in [
            (0, [b"f\xff".as_slice(), b"f\x80", b"f\xc3"]),
            (120, [b"f\x80".as_slice(), b"f\xff", b"f\xc3"]),
            (240, [b"f\x80".as_slice(), b"f\xc3", b"f\xff"]),
            (500, [b"f\x80".as_slice(), b"f\xc3", b"f\xff"]),
        ] {
            while names.len() < 11 + padding {
                names.push(format!("pad{:04}", names.len() - 11).into_bytes());
            }
            let borrowed: Vec<_> = names.iter().map(Vec::as_slice).collect();
            let order = traversal_order(&borrowed, 128).unwrap();
            let ties: Vec<_> = order
                .into_iter()
                .map(|index| borrowed[index])
                .filter(|name| expected.contains(name))
                .collect();
            assert_eq!(ties, expected, "padding={padding}");
        }
    }

    #[test]
    fn borrowed_filename_traversal_replaces_duplicate_identity_and_rejects_bad_capacity() {
        let names = [b"same".as_slice(), b"other", b"same"];
        let order = traversal_order(&names, 16).unwrap();
        assert_eq!(order.len(), 2);
        assert!(order.contains(&2));
        assert!(!order.contains(&0));
        for initial in [0, 8, 17] {
            assert!(traversal_order(&names, initial).is_none());
        }
    }

    #[test]
    fn observed_numeric_fingerprints_cover_word_and_triple_boundaries() {
        for (name, expected) in [
            (b"".as_slice(), 834184464),
            (b"a", 2103777456),
            (b"ab", 4187565006),
            (b"abc", 3127986206),
            (b"abcd", 798409325),
            (b"abcde", 3847514956),
            (b"abcdefghijkl", 2594690271),
            (b"abcdefghijklm", 3179244857),
            (b"Makefile", 1863004401),
            (b".DEFAULT", 2081839685),
            (b".SUFFIXES", 3058110371),
            (b"a.mid", 1083198314),
            (b"b.mid", 1787702097),
        ] {
            assert_eq!(fingerprint(name), expected, "{name:?}");
        }
    }

    #[test]
    fn tentative_keys_keep_recipe_names_until_a_permanent_rename() {
        let mut records = FileRecords::default();
        records.insert(b"input");
        records.insert(b"other");
        records.rehash(b"input", b"d/input");
        assert!(!records.contains(b"input"));
        assert!(records.contains(b"d/input"));
        assert_eq!(records.logical_name(b"d/input"), Some(b"input".as_slice()));
        assert!(records.names().any(|name| name == b"input"));
        let snapshot = records.clone();
        records.rename(b"input", b"d/input");
        assert_eq!(records.logical_name(b"d/input"), None);
        assert!(records.names().any(|name| name == b"d/input"));
        assert_eq!(snapshot.logical_name(b"d/input"), Some(b"input".as_slice()));
        records.rehash(b"other", b"d/other");
        records.rename(b"other", b"d/input");
        assert!(!records.contains(b"d/other"));
        assert_eq!(records.names().count(), 1);
        assert_eq!(records.logical_name(b"d/input"), None);
    }

    #[test]
    fn adopting_a_searched_key_preserves_the_new_owner_of_the_old_name() {
        let history = crate::database::History::default();
        let mut records = FileRecords::default();
        records.enable_database_history(history.clone());
        records.insert(b"input");
        let original = records.id(b"input").unwrap();
        records.rehash(b"input", b"src/input");
        records.enter_prerequisite(b"input");
        let fresh = records.id(b"input").unwrap();
        assert_ne!(original, fresh);
        let stats = history.file_stats();
        records.adopt_rehashed_name(b"src/input");
        assert_eq!(records.logical_name(b"src/input"), None);
        assert_eq!(records.id(b"src/input"), Some(original));
        assert_eq!(records.id(b"input"), Some(fresh));
        assert_eq!(history.file_stats(), stats);
    }

    #[test]
    fn tentative_archive_lookup_and_recreated_raw_name_have_distinct_owners() {
        let history = crate::database::History::default();
        let mut records = FileRecords::default();
        records.enable_database_history(history.clone());
        records.insert(b"bundle");
        let original = records.id(b"bundle").unwrap();
        records.rehash(b"bundle", b"src/bundle");
        assert_eq!(records.id(b"bundle"), None);
        assert_eq!(records.id(b"src/bundle"), Some(original));

        records.enter_prerequisite(b"bundle");
        let recreated = records.id(b"bundle").unwrap();
        assert_ne!(recreated, original);
        let entries: HashMap<_, _> = records
            .entries()
            .filter(|entry| entry.logical_name == b"bundle")
            .map(|entry| (entry.lookup_name, entry.id))
            .collect();
        assert_eq!(
            entries,
            HashMap::from([
                (b"bundle".as_slice(), recreated),
                (b"src/bundle".as_slice(), original),
            ])
        );
        assert_eq!(history.file_stats().filled, 2);

        // Moving the existing searched key leaves the fresh raw owner alone.
        records.rehash(b"src/bundle", b"other/long/directory/bundle");
        assert_eq!(records.id(b"src/bundle"), None);
        assert_eq!(records.id(b"bundle"), Some(recreated));
        assert_eq!(records.id(b"other/long/directory/bundle"), Some(original));
        assert_eq!(
            records.logical_name(b"other/long/directory/bundle"),
            Some(b"bundle".as_slice())
        );

        records.rename(b"other/long/directory/bundle", b"bundle");
        assert_eq!(records.id(b"bundle"), Some(recreated));
        assert_eq!(records.id(b"other/long/directory/bundle"), None);
        assert_eq!(history.file_stats().filled, 1);
    }

    #[test]
    fn lookup_snapshot_distinguishes_initially_vacant_keys_and_late_inserts() {
        let mut records = FileRecords::default();
        records.insert(b"original");
        let original = records.id(b"original").unwrap();
        records.begin_lookup_snapshot();

        records.rehash(b"original", b"vacant");
        records.rehash(b"vacant", b"searched");
        assert_eq!(
            records.moved_lookup_id_at_snapshot(b"original"),
            Some(original)
        );
        assert_eq!(records.moved_lookup_id_at_snapshot(b"vacant"), None);
        assert_eq!(records.id(b"searched"), Some(original));

        records.insert(b"late");
        let late = records.id(b"late").unwrap();
        assert_ne!(late, original);
        records.rehash(b"late", b"searched-late");
        assert_eq!(records.moved_lookup_id_at_snapshot(b"late"), None);
        assert_eq!(records.id(b"searched-late"), Some(late));
    }

    #[test]
    fn lookup_snapshot_keeps_an_existing_merge_destination_owner() {
        let mut records = FileRecords::default();
        records.insert(b"source");
        records.insert(b"destination");
        let source = records.id(b"source").unwrap();
        let destination = records.id(b"destination").unwrap();
        records.begin_lookup_snapshot();

        records.rename(b"source", b"destination");
        assert_eq!(records.moved_lookup_id_at_snapshot(b"source"), Some(source));
        assert_eq!(records.id(b"destination"), Some(destination));

        records.rehash(b"destination", b"searched");
        assert_eq!(
            records.moved_lookup_id_at_snapshot(b"destination"),
            Some(destination)
        );
        assert_eq!(records.id(b"searched"), Some(destination));
    }

    #[test]
    fn lookup_snapshot_keeps_the_first_owner_across_recreated_raw_moves() {
        let mut records = FileRecords::default();
        records.insert(b"bundle");
        let original = records.id(b"bundle").unwrap();
        records.begin_lookup_snapshot();

        records.rehash(b"bundle", b"first/bundle");
        records.enter_prerequisite(b"bundle");
        let recreated = records.id(b"bundle").unwrap();
        assert_ne!(original, recreated);
        records.rehash(b"bundle", b"second/bundle");
        records.rehash(b"first/bundle", b"third/bundle");

        assert_eq!(
            records.moved_lookup_id_at_snapshot(b"bundle"),
            Some(original)
        );
        assert_eq!(records.moved_lookup_id_at_snapshot(b"first/bundle"), None);
        assert_eq!(records.id(b"second/bundle"), Some(recreated));
        assert_eq!(records.id(b"third/bundle"), Some(original));
    }

    #[test]
    fn collision_tombstones_merges_and_growth_preserve_every_name() {
        let mut records = FileRecords::default();
        let colliding: Vec<_> = (0..10000)
            .map(|n| format!("original-{n}"))
            .filter(|n| fingerprint(n.as_bytes()) & 1023 == 0)
            .take(4)
            .collect();
        assert_eq!(colliding.len(), 4);
        for name in &colliding {
            records.insert(name.as_bytes());
        }
        records.rename(colliding[0].as_bytes(), colliding[2].as_bytes());
        assert!(!records.contains(colliding[0].as_bytes()));
        assert!(records.contains(colliding[1].as_bytes()));
        records.insert(colliding[0].as_bytes());
        assert_eq!(
            records.names().take(4).collect::<Vec<_>>(),
            vec![
                colliding[0].as_bytes(),
                colliding[1].as_bytes(),
                colliding[2].as_bytes(),
                colliding[3].as_bytes()
            ]
        );
        let stable = records.id(colliding[1].as_bytes()).unwrap();
        for n in 0..4000 {
            records.insert(format!("raw-{n}-\u{ff}").as_bytes());
        }
        assert_eq!(records.names().count(), 4004);
        assert_eq!(records.id(colliding[1].as_bytes()), Some(stable));
        for n in 0..4000 {
            assert!(records.contains(format!("raw-{n}-\u{ff}").as_bytes()));
        }
        let clone = records.clone();
        records.rename(colliding[1].as_bytes(), b"replacement");
        assert!(clone.contains(colliding[1].as_bytes()));
        assert!(!records.contains(colliding[1].as_bytes()));
        assert!(records.contains(b"replacement"));
        assert_eq!(records.id(b"replacement"), Some(stable));
    }
}
