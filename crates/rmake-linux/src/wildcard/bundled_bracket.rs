// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright 2026 Jeff DaSilva

//! Selected filename patterns from GNU Make's bundled matcher on x86-64 musl.
use crate::posix;
use std::ffi::{CStr, CString};

pub(super) enum Matcher {
    Host(posix::Matcher),
    Never,
    LeadingClose {
        closing: posix::Matcher,
        members: Option<posix::Matcher>,
    },
    PosixClassAfterLiterals {
        class: posix::Matcher,
        literals: Vec<u8>,
        position: usize,
    },
}

impl Matcher {
    pub(super) fn new(pattern: &[u8]) -> Option<Self> {
        // musl's FNM_PERIOD check looks at the first pattern byte. Expose
        // the dot here when the pattern explicitly matches it by escaping it.
        let pattern = if pattern.starts_with(b"\\.") {
            &pattern[1..]
        } else {
            pattern
        };
        let host = || posix::Matcher::new(pattern).map(Self::Host);
        let never = || (!pattern.contains(&0)).then_some(Self::Never);
        let Some(open) = first_unquoted_bracket(pattern) else {
            return host();
        };
        let class = &pattern[open + 1..];
        // Preserve the native matcher for compound patterns and escapes
        // outside the reviewed bracket forms.
        if class.iter().any(|&byte| matches!(byte, b'[' | b'\\')) {
            if let Some(matcher) = posix_class_after_literals(pattern, open, class) {
                return Some(matcher);
            }
            if let Some(adjusted) = quoted_hyphen_pattern(pattern, open) {
                return posix::Matcher::new(&adjusted).map(Self::Host);
            }
            if has_unclosed_class_after_plain_class(class) {
                return never();
            }
            return host();
        }
        if let Some(caret) = class.strip_prefix(b"^")
            && let Some(close) = caret.iter().position(|&byte| byte == b']')
            && caret[..close].iter().all(u8::is_ascii_alphanumeric)
            && std::env::var_os("POSIXLY_CORRECT").is_some()
        {
            // GNU treats caret as a literal member when this variable is
            // present. Use a non-leading caret with the native matcher.
            let prefix = &pattern[..open];
            let suffix = &caret[close + 1..];
            let adjusted = if close == 0 {
                [prefix, b"^", suffix].concat()
            } else {
                [prefix, b"[", &caret[..close], b"^]", suffix].concat()
            };
            return posix::Matcher::new(&adjusted).map(Self::Host);
        }
        let negated = class.starts_with(b"!")
            || (class.starts_with(b"^") && std::env::var_os("POSIXLY_CORRECT").is_none());
        let members_start = open + 1 + usize::from(negated);
        let class = &pattern[members_start..];
        if let [first, b'-', last, b']', suffix @ ..] = class
            && first.is_ascii_alphanumeric()
            && last.is_ascii_alphanumeric()
            && first > last
        {
            // The bundled matcher tests the first endpoint as a literal
            // member. A descending interval adds no other members.
            let adjusted = [&pattern[..members_start], &[*first, b']'], suffix].concat();
            return posix::Matcher::new(&adjusted).map(Self::Host);
        }
        let Some(tail) = class.strip_prefix(b"]") else {
            return if class.contains(&b']') {
                host()
            } else {
                never()
            };
        };
        let close = tail.iter().position(|&byte| byte == b']');
        if negated {
            return if close.is_some() { host() } else { never() };
        }
        if close.is_some_and(|end| !tail[..end].iter().all(u8::is_ascii_alphanumeric)) {
            return host();
        }

        // The initial ']' matches itself and ends the class immediately. A
        // different input byte can match a later simple member, in which case
        // the later ']' ends the class and selects a different suffix.
        let closing = posix::Matcher::new(&[&pattern[..open], b"\\]", tail].concat())?;
        let members = if close.is_some_and(|end| end != 0) {
            Some(posix::Matcher::new(&[&pattern[..=open], tail].concat())?)
        } else {
            None
        };
        Some(Self::LeadingClose { closing, members })
    }

    pub(super) fn matches(&self, name: &CStr) -> bool {
        match self {
            Self::Host(matcher) => matcher.matches(name),
            Self::Never => false,
            Self::LeadingClose { closing, members } => {
                closing.matches(name)
                    || members
                        .as_ref()
                        .is_some_and(|matcher| matcher.matches(name))
            }
            Self::PosixClassAfterLiterals {
                class,
                literals,
                position,
            } => {
                name.to_bytes()
                    .get(*position)
                    .is_some_and(|byte| !literals.contains(byte))
                    && class.matches(name)
            }
        }
    }

    pub(super) fn matches_bytes(&self, name: &[u8]) -> bool {
        match self {
            Self::Host(matcher) => matcher.matches_bytes(name),
            Self::Never => false,
            _ => CString::new(name).is_ok_and(|name| self.matches(&name)),
        }
    }
}

fn first_unquoted_bracket(pattern: &[u8]) -> Option<usize> {
    let mut index = 0;
    while let Some(&byte) = pattern.get(index) {
        if byte == b'[' {
            return Some(index);
        }
        index += if byte == b'\\' { 2 } else { 1 };
    }
    None
}

fn has_unclosed_class_after_plain_class(mut class: &[u8]) -> bool {
    while let Some(close) = class.iter().position(|&byte| byte == b']') {
        if close == 0 || !class[..close].iter().all(u8::is_ascii_alphanumeric) {
            return false;
        }
        let suffix = &class[close + 1..];
        let Some(open) = first_unquoted_bracket(suffix) else {
            return false;
        };
        class = &suffix[open + 1..];
    }
    // GNU rejects an unclosed class after literal-member classes. Musl
    // instead matches the opening bracket as a literal.
    class
        .iter()
        .all(|&byte| byte.is_ascii_alphanumeric() || matches!(byte, b'*' | b'?'))
}

fn posix_class_after_literals(pattern: &[u8], open: usize, members: &[u8]) -> Option<Matcher> {
    let start = members.iter().position(|&byte| byte == b'[')?;
    let (literals, class) = members.split_at(start);
    if literals.is_empty() || !literals.iter().all(u8::is_ascii_alphanumeric) {
        return None;
    }
    let rest = class.strip_prefix(b"[:")?;
    let end = rest.iter().position(|&byte| byte == b':')?;
    let (class_name, closing) = rest.split_at(end);
    let suffix = closing.strip_prefix(b":]]")?;
    if class_name.is_empty()
        || !class_name.iter().all(|byte| (b'a'..b'z').contains(byte))
        || suffix.contains(&b':')
        || pattern[..open]
            .iter()
            .chain(suffix)
            .any(|byte| matches!(byte, b'*' | b'?' | b'[' | b'\\'))
    {
        return None;
    }
    // When a literal matches first, the bundled matcher cannot skip the
    // following POSIX class's closing delimiter. Keep the class match and
    // exclude the earlier literals at this fixed position.
    let class_pattern = [&pattern[..=open], class].concat();
    Some(Matcher::PosixClassAfterLiterals {
        class: posix::Matcher::new(&class_pattern)?,
        literals: literals.to_vec(),
        position: open,
    })
}

fn quoted_hyphen_pattern(pattern: &[u8], open: usize) -> Option<Vec<u8>> {
    let start = open + 1;
    let start = start + usize::from(pattern[start..].starts_with(b"!"));
    let class = &pattern[start..];
    let close = class.iter().position(|&byte| byte == b']')?;
    let (members, suffix) = class.split_at(close);
    let quote = members.iter().position(|&byte| byte == b'\\')?;
    let [b'\\', b'-', right @ ..] = &members[quote..] else {
        return None;
    };
    let left = &members[..quote];
    if !left.iter().chain(right).all(u8::is_ascii_alphanumeric)
        || suffix.iter().any(|&byte| matches!(byte, b'[' | b'\\'))
    {
        return None;
    }

    // The bundled matcher treats the quoted hyphen as a member. Put it
    // last so the native matcher also reads it as a literal hyphen.
    Some([&pattern[..start], left, right, b"-", suffix].concat())
}

#[cfg(test)]
mod tests {
    use super::Matcher;

    #[test]
    fn descending_range_retains_only_the_opening_endpoint() {
        let letters = Matcher::new(b"[x-a]").unwrap();
        assert!(letters.matches(c"x"));
        assert!(!letters.matches(c"a"));
        assert!(!letters.matches(c"b"));

        let digits = Matcher::new(b"[!9-0]").unwrap();
        assert!(!digits.matches(c"9"));
        assert!(digits.matches(c"0"));
        assert!(digits.matches(c"7"));
    }
}
