// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright 2026 Jeff DaSilva

//! Permanent filename identities, separate from tentative VPATH spellings.

use std::collections::HashMap;

#[derive(Clone, Copy)]
pub enum AliasKind {
    Rename,
    Merge,
    DetachedHead,
}

#[derive(Default)]
pub struct Aliases {
    names: HashMap<Vec<u8>, (Vec<u8>, AliasKind)>,
}

impl Aliases {
    pub fn is_empty(&self) -> bool {
        self.names.is_empty()
    }

    pub fn resolve<'a>(&'a self, mut name: &'a [u8]) -> &'a [u8] {
        while let Some((next, _)) = self.names.get(name) {
            name = next;
        }
        name
    }

    pub fn contains(&self, name: &[u8]) -> bool {
        self.names.contains_key(name)
    }

    pub fn contains_source_or_destination(&self, name: &[u8]) -> bool {
        self.contains(name)
            || self
                .names
                .values()
                .any(|(destination, _)| destination.as_slice() == name)
    }

    /// A standalone move can release its old key without redirecting an
    /// alias chain or changing the status of a detached command-line goal.
    pub fn leaf_destination(&self, name: &[u8]) -> Option<&[u8]> {
        let (destination, AliasKind::Rename | AliasKind::Merge) = self.names.get(name)? else {
            return None;
        };
        (!self.contains(destination) && !self.names.values().any(|(other, _)| other == name))
            .then_some(destination)
    }

    pub fn detach_leaf(&mut self, name: &[u8]) -> Option<Vec<u8>> {
        self.leaf_destination(name)?;
        self.names.remove(name).map(|(destination, _)| destination)
    }

    pub fn merged(&self, name: &[u8]) -> bool {
        self.merge_destination(name).is_some()
    }

    /// Return the destination of the first merge, before later searches.
    pub fn merge_destination(&self, name: &[u8]) -> Option<&[u8]> {
        let (destination, AliasKind::Merge | AliasKind::DetachedHead) = self.names.get(name)?
        else {
            return None;
        };
        Some(destination)
    }

    /// The original head retains its completed goal status after a merge.
    pub fn retains_goal_status(&self, name: &[u8]) -> bool {
        self.names
            .get(name)
            .is_some_and(|(_, kind)| matches!(kind, AliasKind::DetachedHead))
    }

    pub fn insert(&mut self, from: &[u8], to: &[u8], kind: AliasKind) {
        let to = self.resolve(to);
        if from != to {
            let to = to.to_vec();
            self.names.insert(from.to_vec(), (to, kind));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::{AliasKind, Aliases};

    #[test]
    fn releasing_one_spelling_keeps_other_aliases_and_detached_goals() {
        for kind in [AliasKind::Rename, AliasKind::Merge] {
            let mut aliases = Aliases::default();
            aliases.insert(b"x", b"src/x", kind);
            aliases.insert(b"goal", b"src/x", AliasKind::DetachedHead);
            assert_eq!(aliases.detach_leaf(b"goal"), None);
            assert_eq!(aliases.detach_leaf(b"x"), Some(b"src/x".to_vec()));
            assert_eq!(aliases.resolve(b"x"), b"x");
            assert_eq!(aliases.resolve(b"goal"), b"src/x");
            assert!(aliases.retains_goal_status(b"goal"));
        }
    }

    #[test]
    fn neither_end_of_an_alias_chain_can_be_released_independently() {
        let mut aliases = Aliases::default();
        aliases.insert(b"x", b"one/x", AliasKind::Rename);
        aliases.insert(b"one/x", b"two/x", AliasKind::Merge);
        assert_eq!(aliases.detach_leaf(b"x"), None);
        assert_eq!(aliases.detach_leaf(b"one/x"), None);
        assert_eq!(aliases.resolve(b"x"), b"two/x");
        assert!(aliases.merged(b"one/x"));
    }
}
