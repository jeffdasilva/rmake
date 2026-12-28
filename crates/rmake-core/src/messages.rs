// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright 2026 Jeff DaSilva
//! Typed system-message declarations and checked, byte-preserving formatting.
//! These identifiers are compatibility data; user and foreign text is separate.

use std::ffi::CStr;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MessageId {
    Stop,
    MissingSeparator,
    MissingSeparatorTabs,
    MissingSeparatorConditional,
    MissingRuleBeforeRecipe,
    UnterminatedFunction,
    IntcmpFirst,
    IntcmpSecond,
    IntcmpFirstEmpty,
    IntcmpSecondEmpty,
    UndefinedVariable,
    NoRule,
    NoRuleNeeded,
    TargetNotRemade,
    RecipeError,
    BuiltinRecipe,
    DeleteTarget,
    DeleteIntermediate,
    DeletePeer,
    RetainArchiveMember,
    RetainPeerArchiveMember,
    WaitForJobs,
    Ignored,
    NoTargets,
    NoMakefile,
    MultipleDefaultGoals,
    DuplicateStdinMakefile,
    OrphanRecipe,
    InvalidConditional,
    ExtraneousConditional,
    DuplicateElse,
    MissingEndif,
    EmptyVariableName,
    MalformedTargetAssignment,
    MissingEndef,
    UnterminatedReference,
    RecursiveVariable,
    OverrideRecipe,
    IgnoreOldRecipe,
    OverrideGroupMembership,
    MixedRuleColons,
    RepeatedRuleTarget,
    WaitPrerequisites,
    WaitCommands,
    EnterDirectory,
    LeaveDirectory,
    EnterUnknownDirectory,
    LeaveUnknownDirectory,
    EnterDirectoryAtDepth,
    LeaveDirectoryAtDepth,
    EnterUnknownDirectoryAtDepth,
    LeaveUnknownDirectoryAtDepth,
    OsError,
    SourceError,
    TemporaryDirectoryOsError,
    TemporaryDirectoryNotDirectory,
    DefaultTemporaryDirectory,
    LoadLimitUnsupported,
    LoadLimitErrorPrefix,
    FailedMakefileRemake,
    NothingToBeDone,
    UpToDate,
    LowResolutionTime,
    TimestampOutOfRange,
    FutureFileTime,
    ClockSkew,
    IntermediatePolicyConflict,
    IntermediateTargetConflict,
    SecondaryTargetConflict,
    CircularDependency,
    PatternPeerNotUpdated,
    SuffixRulePrerequisites,
    InvalidLibraryPattern,
    AliasedRecipeSource,
    AliasedRecipeImplicit,
    AliasedRecipeSameFile,
    AliasedRecipeIgnored,
    RenameSingleToDoubleColon,
    RenameDoubleToSingleColon,
    MissingTargetPattern,
    MultipleTargetPatterns,
    TargetPatternWithoutPercent,
    MixedImplicitStaticPatterns,
    MixedImplicitNormalRules,
    DeprecatedMixedRuleSyntax,
    DirectiveTail,
    DefineTail,
    EndefTail,
    NulReaderWarning,
    MissingFileName,
    ExtraFileArgument,
    InvalidFileOperation,
    LoadFailed,
    EmptyLoadSymbol,
    NativeGlobalSymbolFailure,
    MissingNativeLicense,
    NativeSymbolFailure,
    EmptyNativeFunction,
    InvalidNativeFunction,
    LongNativeFunction,
    NativeMinimumArguments,
    NativeMaximumArguments,
    UnsupportedArchiveSymbol,
    InvalidArchiveField,
    TouchMissingArchive,
    TouchInvalidArchive,
    TouchMissingMember,
    WordIndexZero,
    WordFirstInvalid,
    WordFirstEmpty,
    WordFirstOutOfRange,
    WordlistFirstInvalid,
    WordlistFirstEmpty,
    WordlistFirstOutOfRange,
    WordlistSecondInvalid,
    WordlistSecondEmpty,
    WordlistSecondOutOfRange,
    PrerequisitesInRecipe,
    StaticTargetMismatch,
    GroupRecipeRequired,
    InsufficientArguments,
    StdinTemporaryWrite,
    RestartOriginalDirectory,
    StdinTemporaryStorage,
}

impl MessageId {
    pub const ALL: [Self; 124] = [
        Self::Stop,
        Self::MissingSeparator,
        Self::MissingSeparatorTabs,
        Self::MissingSeparatorConditional,
        Self::MissingRuleBeforeRecipe,
        Self::UnterminatedFunction,
        Self::IntcmpFirst,
        Self::IntcmpSecond,
        Self::IntcmpFirstEmpty,
        Self::IntcmpSecondEmpty,
        Self::UndefinedVariable,
        Self::NoRule,
        Self::NoRuleNeeded,
        Self::TargetNotRemade,
        Self::RecipeError,
        Self::BuiltinRecipe,
        Self::DeleteTarget,
        Self::DeleteIntermediate,
        Self::DeletePeer,
        Self::RetainArchiveMember,
        Self::RetainPeerArchiveMember,
        Self::WaitForJobs,
        Self::Ignored,
        Self::NoTargets,
        Self::NoMakefile,
        Self::MultipleDefaultGoals,
        Self::DuplicateStdinMakefile,
        Self::OrphanRecipe,
        Self::InvalidConditional,
        Self::ExtraneousConditional,
        Self::DuplicateElse,
        Self::MissingEndif,
        Self::EmptyVariableName,
        Self::MalformedTargetAssignment,
        Self::MissingEndef,
        Self::UnterminatedReference,
        Self::RecursiveVariable,
        Self::OverrideRecipe,
        Self::IgnoreOldRecipe,
        Self::OverrideGroupMembership,
        Self::MixedRuleColons,
        Self::RepeatedRuleTarget,
        Self::WaitPrerequisites,
        Self::WaitCommands,
        Self::EnterDirectory,
        Self::LeaveDirectory,
        Self::EnterUnknownDirectory,
        Self::LeaveUnknownDirectory,
        Self::EnterDirectoryAtDepth,
        Self::LeaveDirectoryAtDepth,
        Self::EnterUnknownDirectoryAtDepth,
        Self::LeaveUnknownDirectoryAtDepth,
        Self::OsError,
        Self::SourceError,
        Self::TemporaryDirectoryOsError,
        Self::TemporaryDirectoryNotDirectory,
        Self::DefaultTemporaryDirectory,
        Self::LoadLimitUnsupported,
        Self::LoadLimitErrorPrefix,
        Self::FailedMakefileRemake,
        Self::NothingToBeDone,
        Self::UpToDate,
        Self::LowResolutionTime,
        Self::TimestampOutOfRange,
        Self::FutureFileTime,
        Self::ClockSkew,
        Self::IntermediatePolicyConflict,
        Self::IntermediateTargetConflict,
        Self::SecondaryTargetConflict,
        Self::CircularDependency,
        Self::PatternPeerNotUpdated,
        Self::SuffixRulePrerequisites,
        Self::InvalidLibraryPattern,
        Self::AliasedRecipeSource,
        Self::AliasedRecipeImplicit,
        Self::AliasedRecipeSameFile,
        Self::AliasedRecipeIgnored,
        Self::RenameSingleToDoubleColon,
        Self::RenameDoubleToSingleColon,
        Self::MissingTargetPattern,
        Self::MultipleTargetPatterns,
        Self::TargetPatternWithoutPercent,
        Self::MixedImplicitStaticPatterns,
        Self::MixedImplicitNormalRules,
        Self::DeprecatedMixedRuleSyntax,
        Self::DirectiveTail,
        Self::DefineTail,
        Self::EndefTail,
        Self::NulReaderWarning,
        Self::MissingFileName,
        Self::ExtraFileArgument,
        Self::InvalidFileOperation,
        Self::LoadFailed,
        Self::EmptyLoadSymbol,
        Self::NativeGlobalSymbolFailure,
        Self::MissingNativeLicense,
        Self::NativeSymbolFailure,
        Self::EmptyNativeFunction,
        Self::InvalidNativeFunction,
        Self::LongNativeFunction,
        Self::NativeMinimumArguments,
        Self::NativeMaximumArguments,
        Self::UnsupportedArchiveSymbol,
        Self::InvalidArchiveField,
        Self::TouchMissingArchive,
        Self::TouchInvalidArchive,
        Self::TouchMissingMember,
        Self::WordIndexZero,
        Self::WordFirstInvalid,
        Self::WordFirstEmpty,
        Self::WordFirstOutOfRange,
        Self::WordlistFirstInvalid,
        Self::WordlistFirstEmpty,
        Self::WordlistFirstOutOfRange,
        Self::WordlistSecondInvalid,
        Self::WordlistSecondEmpty,
        Self::WordlistSecondOutOfRange,
        Self::PrerequisitesInRecipe,
        Self::StaticTargetMismatch,
        Self::GroupRecipeRequired,
        Self::InsufficientArguments,
        Self::StdinTemporaryWrite,
        Self::RestartOriginalDirectory,
        Self::StdinTemporaryStorage,
    ];

    pub(crate) fn is_unlocated(self) -> bool {
        matches!(
            self,
            Self::UnsupportedArchiveSymbol | Self::InvalidArchiveField
        )
    }
    pub fn sample(self) -> Message<'static> {
        match self {
            Self::Stop => Message::Stop,
            Self::MissingSeparator | Self::MissingSeparatorTabs => Message::MissingSeparator {
                tabs: self == Self::MissingSeparatorTabs,
            },
            Self::MissingSeparatorConditional => Message::MissingSeparatorConditional,
            Self::MissingRuleBeforeRecipe => Message::MissingRuleBeforeRecipe,
            Self::UnterminatedFunction => Message::UnterminatedFunction {
                name: b"function",
                close: b')',
            },
            Self::IntcmpFirst
            | Self::IntcmpSecond
            | Self::IntcmpFirstEmpty
            | Self::IntcmpSecondEmpty => Message::InvalidIntcmp {
                second: matches!(self, Self::IntcmpSecond | Self::IntcmpSecondEmpty),
                empty: matches!(self, Self::IntcmpFirstEmpty | Self::IntcmpSecondEmpty),
                value: b"bad",
            },
            Self::UndefinedVariable => Message::UndefinedVariable(b"variable"),
            Self::NoRule | Self::NoRuleNeeded => Message::NoRule {
                prefix: b"",
                target: b"target",
                parent: (self == Self::NoRuleNeeded).then_some(b"parent".as_slice()),
                suffix: b"",
            },
            Self::TargetNotRemade => Message::TargetNotRemade(b"target"),
            Self::RecipeError => Message::RecipeError {
                prefix: b"*** ",
                source: b"source:1",
                target: b"target",
                code: 7,
                ignored: b"",
                suffix: b"",
            },
            Self::BuiltinRecipe => Message::BuiltinRecipe,
            Self::DeleteIntermediate => Message::DeleteIntermediate(b"target"),
            Self::DeleteTarget
            | Self::DeletePeer
            | Self::RetainArchiveMember
            | Self::RetainPeerArchiveMember => Message::RecipeCleanup {
                target: b"target",
                owner: matches!(self, Self::DeletePeer | Self::RetainPeerArchiveMember)
                    .then_some(b"owner"),
                archive: matches!(
                    self,
                    Self::RetainArchiveMember | Self::RetainPeerArchiveMember
                ),
            },
            Self::WaitForJobs => Message::WaitForJobs,
            Self::Ignored => Message::Ignored,
            Self::NoTargets | Self::NoMakefile => Message::NoTargets {
                makefile_found: self == Self::NoTargets,
            },
            Self::MultipleDefaultGoals => Message::MultipleDefaultGoals,
            Self::DuplicateStdinMakefile => Message::DuplicateStdinMakefile,
            Self::OrphanRecipe => Message::OrphanRecipe,
            Self::InvalidConditional => Message::InvalidConditional,
            Self::ExtraneousConditional => Message::ExtraneousConditional(b"endif"),
            Self::DuplicateElse => Message::DuplicateElse,
            Self::MissingEndif => Message::MissingEndif,
            Self::EmptyVariableName => Message::EmptyVariableName,
            Self::MalformedTargetAssignment => Message::MalformedTargetAssignment,
            Self::MissingEndef => Message::MissingEndef,
            Self::UnterminatedReference => Message::UnterminatedReference,
            Self::RecursiveVariable => Message::RecursiveVariable(b"variable"),
            Self::OverrideRecipe | Self::IgnoreOldRecipe => Message::DuplicateRecipe {
                ignoring_previous: self == Self::IgnoreOldRecipe,
                target: b"target",
            },
            Self::OverrideGroupMembership => Message::OverrideGroupMembership(b"target"),
            Self::MixedRuleColons => Message::MixedRuleColons(b"target"),
            Self::RepeatedRuleTarget => Message::RepeatedRuleTarget(b"target"),
            Self::WaitPrerequisites => Message::WaitPrerequisites,
            Self::WaitCommands => Message::WaitCommands,
            Self::EnterDirectory
            | Self::LeaveDirectory
            | Self::EnterUnknownDirectory
            | Self::LeaveUnknownDirectory
            | Self::EnterDirectoryAtDepth
            | Self::LeaveDirectoryAtDepth
            | Self::EnterUnknownDirectoryAtDepth
            | Self::LeaveUnknownDirectoryAtDepth => Message::Directory {
                entering: matches!(
                    self,
                    Self::EnterDirectory
                        | Self::EnterUnknownDirectory
                        | Self::EnterDirectoryAtDepth
                        | Self::EnterUnknownDirectoryAtDepth
                ),
                program: b"make",
                depth: if matches!(
                    self,
                    Self::EnterDirectoryAtDepth
                        | Self::LeaveDirectoryAtDepth
                        | Self::EnterUnknownDirectoryAtDepth
                        | Self::LeaveUnknownDirectoryAtDepth
                ) {
                    2
                } else {
                    0
                },
                path: matches!(
                    self,
                    Self::EnterDirectory
                        | Self::LeaveDirectory
                        | Self::EnterDirectoryAtDepth
                        | Self::LeaveDirectoryAtDepth
                )
                .then_some(b"/directory".as_slice()),
            },
            Self::OsError => Message::OsError {
                action: b"getcwd",
                path: b"",
                detail: b"File not found",
            },
            Self::SourceError => Message::SourceError {
                path: b"Makefile",
                detail: b"I/O error",
            },
            Self::TemporaryDirectoryOsError => Message::TemporaryDirectoryOsError {
                name: b"TMPDIR",
                path: b"scratch",
                detail: b"I/O error",
            },
            Self::TemporaryDirectoryNotDirectory => Message::TemporaryDirectoryNotDirectory {
                name: b"TMPDIR",
                path: b"scratch",
            },
            Self::DefaultTemporaryDirectory => Message::DefaultTemporaryDirectory(b"/tmp"),
            Self::LoadLimitUnsupported => Message::LoadLimitUnsupported,
            Self::LoadLimitErrorPrefix => Message::LoadLimitErrorPrefix,
            Self::FailedMakefileRemake => Message::FailedMakefileRemake(b"Makefile"),
            Self::NothingToBeDone => Message::NothingToBeDone(b"target"),
            Self::UpToDate => Message::UpToDate(b"target"),
            Self::LowResolutionTime => Message::LowResolutionTime(b"target"),
            Self::TimestampOutOfRange => Message::TimestampOutOfRange {
                name: b"target",
                replacement: b"2514-05-30 01:53:03.999999999",
            },
            Self::FutureFileTime => Message::FutureFileTime {
                name: b"target",
                seconds: b"1.5",
            },
            Self::ClockSkew => Message::ClockSkew,
            Self::IntermediatePolicyConflict => Message::IntermediatePolicyConflict,
            Self::IntermediateTargetConflict | Self::SecondaryTargetConflict => {
                Message::IntermediateTargetConflict {
                    target: b"target",
                    secondary: self == Self::SecondaryTargetConflict,
                }
            }
            Self::CircularDependency => Message::CircularDependency {
                target: b"target",
                prerequisite: b"input",
            },
            Self::PatternPeerNotUpdated => Message::PatternPeerNotUpdated(b"peer"),
            Self::SuffixRulePrerequisites => Message::SuffixRulePrerequisites,
            Self::InvalidLibraryPattern => Message::InvalidLibraryPattern(b"plain"),
            Self::AliasedRecipeSource => Message::AliasedRecipeSource {
                path: b"file",
                source_file: b"Makefile",
                line: 7,
            },
            Self::AliasedRecipeImplicit => Message::AliasedRecipeImplicit(b"file"),
            Self::AliasedRecipeSameFile => Message::AliasedRecipeSameFile {
                from: b"file",
                to: b"src/file",
            },
            Self::AliasedRecipeIgnored => Message::AliasedRecipeIgnored {
                from: b"file",
                to: b"src/file",
            },
            Self::RenameSingleToDoubleColon => Message::RenameSingleToDoubleColon {
                from: b"file",
                to: b"src/file",
            },
            Self::RenameDoubleToSingleColon => Message::RenameDoubleToSingleColon {
                from: b"file",
                to: b"src/file",
            },
            Self::MissingTargetPattern => Message::MissingTargetPattern,
            Self::MultipleTargetPatterns => Message::MultipleTargetPatterns,
            Self::TargetPatternWithoutPercent => Message::TargetPatternWithoutPercent,
            Self::MixedImplicitStaticPatterns => Message::MixedImplicitStaticPatterns,
            Self::MixedImplicitNormalRules => Message::MixedImplicitNormalRules,
            Self::DeprecatedMixedRuleSyntax => Message::DeprecatedMixedRuleSyntax,
            Self::DirectiveTail => Message::DirectiveTail(b"ifeq"),
            Self::DefineTail => Message::DefineTail,
            Self::EndefTail => Message::EndefTail,
            Self::NulReaderWarning => Message::NulReaderWarning,
            Self::MissingFileName => Message::MissingFileName,
            Self::ExtraFileArgument => Message::ExtraFileArgument,
            Self::InvalidFileOperation => Message::InvalidFileOperation(b"invalid"),
            Self::LoadFailed => Message::LoadFailed(b"library.so"),
            Self::EmptyLoadSymbol => Message::EmptyLoadSymbol(b"library.so()"),
            Self::NativeGlobalSymbolFailure => Message::NativeGlobalSymbolFailure(b"loader error"),
            Self::MissingNativeLicense => Message::MissingNativeLicense(b"library.so"),
            Self::NativeSymbolFailure => Message::NativeSymbolFailure {
                symbol: b"setup",
                object: b"library.so",
                detail: b"loader error",
            },
            Self::EmptyNativeFunction => Message::EmptyNativeFunction,
            Self::InvalidNativeFunction => Message::InvalidNativeFunction(b"name"),
            Self::LongNativeFunction => Message::LongNativeFunction(b"name"),
            Self::NativeMinimumArguments => Message::NativeArgumentCount {
                minimum: true,
                count: 256,
                name: b"function",
            },
            Self::NativeMaximumArguments => Message::NativeArgumentCount {
                minimum: false,
                count: 256,
                name: b"function",
            },
            Self::UnsupportedArchiveSymbol => Message::UnsupportedArchiveSymbol(b"lib.a((symbol))"),
            Self::InvalidArchiveField => Message::InvalidArchiveField {
                field: b"mode",
                archive: b"lib.a",
                member: b"file.o",
            },
            Self::TouchMissingArchive => Message::TouchMissingArchive(b"lib.a"),
            Self::TouchInvalidArchive => Message::TouchInvalidArchive(b"lib.a"),
            Self::TouchMissingMember => Message::TouchMissingMember {
                member: b"file.o",
                archive: b"lib.a",
            },
            Self::WordIndexZero => Message::WordIndexZero,
            Self::WordFirstInvalid => Message::InvalidWordIndex {
                operand: WordIndexOperand::WordFirst,
                problem: WordIndexProblem::Invalid(b"value"),
            },
            Self::WordFirstEmpty => Message::InvalidWordIndex {
                operand: WordIndexOperand::WordFirst,
                problem: WordIndexProblem::Empty,
            },
            Self::WordFirstOutOfRange => Message::InvalidWordIndex {
                operand: WordIndexOperand::WordFirst,
                problem: WordIndexProblem::OutOfRange(b"9223372036854775808"),
            },
            Self::WordlistFirstInvalid => Message::InvalidWordIndex {
                operand: WordIndexOperand::WordlistFirst,
                problem: WordIndexProblem::Invalid(b"value"),
            },
            Self::WordlistFirstEmpty => Message::InvalidWordIndex {
                operand: WordIndexOperand::WordlistFirst,
                problem: WordIndexProblem::Empty,
            },
            Self::WordlistFirstOutOfRange => Message::InvalidWordIndex {
                operand: WordIndexOperand::WordlistFirst,
                problem: WordIndexProblem::OutOfRange(b"9223372036854775808"),
            },
            Self::WordlistSecondInvalid => Message::InvalidWordIndex {
                operand: WordIndexOperand::WordlistSecond,
                problem: WordIndexProblem::Invalid(b"value"),
            },
            Self::WordlistSecondEmpty => Message::InvalidWordIndex {
                operand: WordIndexOperand::WordlistSecond,
                problem: WordIndexProblem::Empty,
            },
            Self::WordlistSecondOutOfRange => Message::InvalidWordIndex {
                operand: WordIndexOperand::WordlistSecond,
                problem: WordIndexProblem::OutOfRange(b"9223372036854775808"),
            },
            Self::PrerequisitesInRecipe => Message::PrerequisitesInRecipe,
            Self::StaticTargetMismatch => Message::StaticTargetMismatch(b"odd"),
            Self::GroupRecipeRequired => Message::GroupRecipeRequired,
            Self::InsufficientArguments => Message::InsufficientArguments {
                count: 1,
                function: b"word",
            },
            Self::StdinTemporaryWrite => Message::StdinTemporaryWrite {
                path: b"Gm123456",
                detail: b"File too large",
            },
            Self::RestartOriginalDirectory => Message::RestartOriginalDirectory,
            Self::StdinTemporaryStorage => Message::StdinTemporaryStorage,
        }
    }
    pub fn msgid(self) -> &'static CStr {
        match self {
            Self::Stop => c".  Stop.\n",
            Self::MissingSeparator => c"missing separator",
            Self::MissingSeparatorTabs => {
                c"missing separator (did you mean TAB instead of 8 spaces?)"
            }
            Self::MissingSeparatorConditional => {
                c"missing separator (ifeq/ifneq must be followed by whitespace)"
            }
            Self::MissingRuleBeforeRecipe => c"missing rule before recipe",
            Self::UnterminatedFunction => c"unterminated call to function '%s': missing '%c'",
            Self::IntcmpFirst => c"non-numeric first argument to 'intcmp' function: '%s'",
            Self::IntcmpSecond => c"non-numeric second argument to 'intcmp' function: '%s'",
            Self::IntcmpFirstEmpty => {
                c"non-numeric first argument to 'intcmp' function: empty value"
            }
            Self::IntcmpSecondEmpty => {
                c"non-numeric second argument to 'intcmp' function: empty value"
            }
            Self::UndefinedVariable => c"warning: undefined variable '%.*s'",
            Self::NoRule => c"%sNo rule to make target '%s'%s",
            Self::NoRuleNeeded => c"%sNo rule to make target '%s', needed by '%s'%s",
            Self::TargetNotRemade => c"Target '%s' not remade because of errors.",
            Self::RecipeError => c"%s[%s: %s] Error %d%s%s",
            Self::BuiltinRecipe => c"<builtin>",
            Self::DeleteTarget => c"*** Deleting file '%s'",
            Self::DeleteIntermediate => c"*** Deleting intermediate file '%s'",
            Self::DeletePeer => c"*** [%s] Deleting file '%s'",
            Self::RetainArchiveMember => c"*** Archive member '%s' may be bogus; not deleted",
            Self::RetainPeerArchiveMember => {
                c"*** [%s] Archive member '%s' may be bogus; not deleted"
            }
            Self::WaitForJobs => c"*** Waiting for unfinished jobs....",
            Self::Ignored => c" (ignored)",
            Self::NoTargets => c"No targets",
            Self::NoMakefile => c"No targets specified and no makefile found",
            Self::MultipleDefaultGoals => c".DEFAULT_GOAL contains more than one target",
            Self::DuplicateStdinMakefile => c"Makefile from standard input specified twice",
            Self::OrphanRecipe => c"recipe commences before first target",
            Self::InvalidConditional => c"invalid syntax in conditional",
            Self::ExtraneousConditional => c"extraneous '%s'",
            Self::DuplicateElse => c"only one 'else' per conditional",
            Self::MissingEndif => c"missing 'endif'",
            Self::EmptyVariableName => c"empty variable name",
            Self::MalformedTargetAssignment => c"Malformed target-specific variable definition",
            Self::MissingEndef => c"missing 'endef', unterminated 'define'",
            Self::UnterminatedReference => c"unterminated variable reference",
            Self::RecursiveVariable => c"Recursive variable '%s' references itself (eventually)",
            Self::OverrideRecipe => c"warning: overriding recipe for target '%s'",
            Self::IgnoreOldRecipe => c"warning: ignoring old recipe for target '%s'",
            Self::OverrideGroupMembership => {
                c"warning: overriding group membership for target '%s'"
            }
            Self::MixedRuleColons => c"target file '%s' has both : and :: entries",
            Self::RepeatedRuleTarget => c"target '%s' given more than once in the same rule",
            Self::WaitPrerequisites => c".WAIT should not have prerequisites",
            Self::WaitCommands => c".WAIT should not have commands",
            Self::EnterDirectory => c"%s: Entering directory '%s'\n",
            Self::LeaveDirectory => c"%s: Leaving directory '%s'\n",
            Self::EnterUnknownDirectory => c"%s: Entering an unknown directory\n",
            Self::LeaveUnknownDirectory => c"%s: Leaving an unknown directory\n",
            Self::EnterDirectoryAtDepth => c"%s[%u]: Entering directory '%s'\n",
            Self::LeaveDirectoryAtDepth => c"%s[%u]: Leaving directory '%s'\n",
            Self::EnterUnknownDirectoryAtDepth => c"%s[%u]: Entering an unknown directory\n",
            Self::LeaveUnknownDirectoryAtDepth => c"%s[%u]: Leaving an unknown directory\n",
            Self::OsError => c"%s%s: %s",
            Self::SourceError => c"%s: %s",
            Self::TemporaryDirectoryOsError => c"%s value %s: %s",
            Self::TemporaryDirectoryNotDirectory => c"%s value %s: not a directory",
            Self::DefaultTemporaryDirectory => c"using default temporary directory '%s'",
            Self::LoadLimitUnsupported => c"cannot enforce load limits on this operating system",
            Self::LoadLimitErrorPrefix => c"cannot enforce load limit: ",
            Self::FailedMakefileRemake => c"Failed to remake makefile '%s'.",
            Self::NothingToBeDone => c"Nothing to be done for '%s'.",
            Self::UpToDate => c"'%s' is up to date.",
            Self::LowResolutionTime => {
                c"*** Warning: .LOW_RESOLUTION_TIME file '%s' has a high resolution time stamp"
            }
            Self::TimestampOutOfRange => c"%s: Timestamp out of range; substituting %s",
            Self::FutureFileTime => c"Warning: File '%s' has modification time %s s in the future",
            Self::ClockSkew => c"warning:  Clock skew detected.  Your build may be incomplete.",
            Self::IntermediatePolicyConflict => {
                c".NOTINTERMEDIATE and .SECONDARY are mutually exclusive"
            }
            Self::IntermediateTargetConflict => {
                c"%s cannot be both .NOTINTERMEDIATE and .INTERMEDIATE"
            }
            Self::SecondaryTargetConflict => c"%s cannot be both .NOTINTERMEDIATE and .SECONDARY",
            Self::CircularDependency => c"Circular %s <- %s dependency dropped.",
            Self::PatternPeerNotUpdated => {
                c"warning: pattern recipe did not update peer target '%s'."
            }
            Self::SuffixRulePrerequisites => {
                c"warning: ignoring prerequisites on suffix rule definition"
            }
            Self::InvalidLibraryPattern => c".LIBPATTERNS element '%s' is not a pattern",
            Self::AliasedRecipeSource => c"Recipe was specified for file '%s' at %s:%lu,",
            Self::AliasedRecipeImplicit => {
                c"Recipe for file '%s' was found by implicit rule search,"
            }
            Self::AliasedRecipeSameFile => c"but '%s' is now considered the same file as '%s'.",
            Self::AliasedRecipeIgnored => {
                c"Recipe for '%s' will be ignored in favor of the one for '%s'."
            }
            Self::RenameSingleToDoubleColon => {
                c"can't rename single-colon '%s' to double-colon '%s'"
            }
            Self::RenameDoubleToSingleColon => {
                c"can't rename double-colon '%s' to single-colon '%s'"
            }
            Self::MissingTargetPattern => c"missing target pattern",
            Self::MultipleTargetPatterns => c"multiple target patterns",
            Self::TargetPatternWithoutPercent => c"target pattern contains no '%%'",
            Self::MixedImplicitStaticPatterns => c"mixed implicit and static pattern rules",
            Self::MixedImplicitNormalRules => c"mixed implicit and normal rules",
            Self::DeprecatedMixedRuleSyntax => {
                c"*** mixed implicit and normal rules: deprecated syntax"
            }
            Self::DirectiveTail => c"extraneous text after '%s' directive",
            Self::DefineTail => c"extraneous text after 'define' directive",
            Self::EndefTail => c"extraneous text after 'endef' directive",
            Self::NulReaderWarning => c"warning: NUL character seen; rest of line ignored",
            Self::MissingFileName => c"file: missing filename",
            Self::ExtraFileArgument => c"file: too many arguments",
            Self::InvalidFileOperation => c"file: invalid file operation: %s",
            Self::LoadFailed => c"%s: failed to load",
            Self::EmptyLoadSymbol => c"Empty symbol name for load: %s",
            Self::NativeGlobalSymbolFailure => c"Failed to open global symbol table: %s",
            Self::MissingNativeLicense => c"Loaded object %s is not declared to be GPL compatible",
            Self::NativeSymbolFailure => c"Failed to load symbol %s from %s: %s",
            Self::EmptyNativeFunction => c"Empty function name",
            Self::InvalidNativeFunction => c"Invalid function name: %s",
            Self::LongNativeFunction => c"Function name too long: %s",
            Self::NativeMinimumArguments => c"Invalid minimum argument count (%u) for function %s",
            Self::NativeMaximumArguments => c"Invalid maximum argument count (%u) for function %s",
            Self::UnsupportedArchiveSymbol => c"attempt to use unsupported feature: '%s'",
            Self::InvalidArchiveField => c"Invalid %s for archive %s member %s",
            Self::TouchMissingArchive => c"touch: Archive '%s' does not exist",
            Self::TouchInvalidArchive => c"touch: '%s' is not a valid archive",
            Self::TouchMissingMember => c"touch: Member '%s' does not exist in '%s'",
            Self::WordIndexZero => c"first argument to 'word' function must be greater than 0",
            Self::WordFirstInvalid => c"invalid first argument to 'word' function: '%s'",
            Self::WordFirstEmpty => c"invalid first argument to 'word' function: empty value",
            Self::WordFirstOutOfRange => {
                c"invalid first argument to 'word' function: '%s' out of range"
            }
            Self::WordlistFirstInvalid => c"invalid first argument to 'wordlist' function: '%s'",
            Self::WordlistFirstEmpty => {
                c"invalid first argument to 'wordlist' function: empty value"
            }
            Self::WordlistFirstOutOfRange => {
                c"invalid first argument to 'wordlist' function: '%s' out of range"
            }
            Self::WordlistSecondInvalid => c"invalid second argument to 'wordlist' function: '%s'",
            Self::WordlistSecondEmpty => {
                c"invalid second argument to 'wordlist' function: empty value"
            }
            Self::WordlistSecondOutOfRange => {
                c"invalid second argument to 'wordlist' function: '%s' out of range"
            }
            Self::PrerequisitesInRecipe => c"prerequisites cannot be defined in recipes",
            Self::StaticTargetMismatch => c"target '%s' doesn't match the target pattern",
            Self::GroupRecipeRequired => c"grouped targets must provide a recipe",
            Self::InsufficientArguments => {
                c"insufficient number of arguments (%u) to function '%s'"
            }
            Self::StdinTemporaryWrite => c"fwrite: temporary file %s: %s",
            Self::RestartOriginalDirectory => c"Couldn't change back to original directory",
            Self::StdinTemporaryStorage => c"cannot store makefile from stdin to a temporary file",
        }
    }
}

#[derive(Clone, Copy, Debug)]
pub enum Argument<'a> {
    Bytes(&'a [u8]),
    Signed(i64),
    Unsigned(u64),
    Character(u8),
    FixedDecimal { bytes: &'a [u8], digits: u8 },
    Pointer(usize),
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum OwnedArgument {
    Bytes(Vec<u8>),
    Signed(i64),
    Unsigned(u64),
    Character(u8),
    FixedDecimal { bytes: Vec<u8>, digits: u8 },
    Pointer(usize),
}
impl OwnedArgument {
    fn borrowed(&self) -> Argument<'_> {
        match self {
            Self::Bytes(bytes) => Argument::Bytes(bytes),
            Self::Signed(value) => Argument::Signed(*value),
            Self::Unsigned(value) => Argument::Unsigned(*value),
            Self::Character(value) => Argument::Character(*value),
            Self::FixedDecimal { bytes, digits } => Argument::FixedDecimal {
                bytes,
                digits: *digits,
            },
            Self::Pointer(value) => Argument::Pointer(*value),
        }
    }
}
impl From<Argument<'_>> for OwnedArgument {
    fn from(value: Argument<'_>) -> Self {
        match value {
            Argument::Bytes(bytes) => Self::Bytes(bytes.to_vec()),
            Argument::Signed(value) => Self::Signed(value),
            Argument::Unsigned(value) => Self::Unsigned(value),
            Argument::Character(value) => Self::Character(value),
            Argument::FixedDecimal { bytes, digits } => Self::FixedDecimal {
                bytes: bytes.to_vec(),
                digits,
            },
            Argument::Pointer(value) => Self::Pointer(value),
        }
    }
}

/// Borrowed typed system data, valid only for its synchronous output call.
#[derive(Clone, Copy, Debug)]
pub enum Message<'a> {
    Stop,
    MissingSeparator {
        tabs: bool,
    },
    MissingSeparatorConditional,
    MissingRuleBeforeRecipe,
    UnterminatedFunction {
        name: &'a [u8],
        close: u8,
    },
    InvalidIntcmp {
        second: bool,
        empty: bool,
        value: &'a [u8],
    },
    UndefinedVariable(&'a [u8]),
    NoRule {
        prefix: &'a [u8],
        target: &'a [u8],
        parent: Option<&'a [u8]>,
        suffix: &'a [u8],
    },
    TargetNotRemade(&'a [u8]),
    RecipeError {
        prefix: &'a [u8],
        source: &'a [u8],
        target: &'a [u8],
        code: i32,
        ignored: &'a [u8],
        suffix: &'a [u8],
    },
    BuiltinRecipe,
    DeleteIntermediate(&'a [u8]),
    RecipeCleanup {
        target: &'a [u8],
        owner: Option<&'a [u8]>,
        archive: bool,
    },
    WaitForJobs,
    Ignored,
    NoTargets {
        makefile_found: bool,
    },
    MultipleDefaultGoals,
    DuplicateStdinMakefile,
    OrphanRecipe,
    InvalidConditional,
    ExtraneousConditional(&'a [u8]),
    DuplicateElse,
    MissingEndif,
    EmptyVariableName,
    MalformedTargetAssignment,
    MissingEndef,
    UnterminatedReference,
    RecursiveVariable(&'a [u8]),
    DuplicateRecipe {
        ignoring_previous: bool,
        target: &'a [u8],
    },
    OverrideGroupMembership(&'a [u8]),
    MixedRuleColons(&'a [u8]),
    RepeatedRuleTarget(&'a [u8]),
    WaitPrerequisites,
    WaitCommands,
    Directory {
        entering: bool,
        program: &'a [u8],
        depth: u32,
        path: Option<&'a [u8]>,
    },
    OsError {
        action: &'a [u8],
        path: &'a [u8],
        detail: &'a [u8],
    },
    SourceError {
        path: &'a [u8],
        detail: &'a [u8],
    },
    TemporaryDirectoryOsError {
        name: &'a [u8],
        path: &'a [u8],
        detail: &'a [u8],
    },
    TemporaryDirectoryNotDirectory {
        name: &'a [u8],
        path: &'a [u8],
    },
    DefaultTemporaryDirectory(&'a [u8]),
    LoadLimitUnsupported,
    LoadLimitErrorPrefix,
    FailedMakefileRemake(&'a [u8]),
    NothingToBeDone(&'a [u8]),
    UpToDate(&'a [u8]),
    LowResolutionTime(&'a [u8]),
    TimestampOutOfRange {
        name: &'a [u8],
        replacement: &'a [u8],
    },
    FutureFileTime {
        name: &'a [u8],
        seconds: &'a [u8],
    },
    ClockSkew,
    IntermediatePolicyConflict,
    IntermediateTargetConflict {
        target: &'a [u8],
        secondary: bool,
    },
    CircularDependency {
        target: &'a [u8],
        prerequisite: &'a [u8],
    },
    PatternPeerNotUpdated(&'a [u8]),
    SuffixRulePrerequisites,
    MissingTargetPattern,
    MultipleTargetPatterns,
    TargetPatternWithoutPercent,
    MixedImplicitStaticPatterns,
    MixedImplicitNormalRules,
    DeprecatedMixedRuleSyntax,
    InvalidLibraryPattern(&'a [u8]),
    AliasedRecipeSource {
        path: &'a [u8],
        source_file: &'a [u8],
        line: usize,
    },
    AliasedRecipeImplicit(&'a [u8]),
    AliasedRecipeSameFile {
        from: &'a [u8],
        to: &'a [u8],
    },
    AliasedRecipeIgnored {
        from: &'a [u8],
        to: &'a [u8],
    },
    RenameSingleToDoubleColon {
        from: &'a [u8],
        to: &'a [u8],
    },
    RenameDoubleToSingleColon {
        from: &'a [u8],
        to: &'a [u8],
    },
    DirectiveTail(&'a [u8]),
    DefineTail,
    EndefTail,
    NulReaderWarning,
    MissingFileName,
    ExtraFileArgument,
    InvalidFileOperation(&'a [u8]),
    LoadFailed(&'a [u8]),
    EmptyLoadSymbol(&'a [u8]),
    NativeGlobalSymbolFailure(&'a [u8]),
    MissingNativeLicense(&'a [u8]),
    NativeSymbolFailure {
        symbol: &'a [u8],
        object: &'a [u8],
        detail: &'a [u8],
    },
    EmptyNativeFunction,
    InvalidNativeFunction(&'a [u8]),
    LongNativeFunction(&'a [u8]),
    NativeArgumentCount {
        minimum: bool,
        count: u32,
        name: &'a [u8],
    },
    UnsupportedArchiveSymbol(&'a [u8]),
    InvalidArchiveField {
        field: &'a [u8],
        archive: &'a [u8],
        member: &'a [u8],
    },
    TouchMissingArchive(&'a [u8]),
    TouchInvalidArchive(&'a [u8]),
    TouchMissingMember {
        member: &'a [u8],
        archive: &'a [u8],
    },
    WordIndexZero,
    InvalidWordIndex {
        operand: WordIndexOperand,
        problem: WordIndexProblem<'a>,
    },
    PrerequisitesInRecipe,
    StaticTargetMismatch(&'a [u8]),
    GroupRecipeRequired,
    InsufficientArguments {
        count: usize,
        function: &'a [u8],
    },
    StdinTemporaryWrite {
        path: &'a [u8],
        detail: &'a [u8],
    },
    RestartOriginalDirectory,
    StdinTemporaryStorage,
}

#[derive(Clone, Copy, Debug)]
pub enum WordIndexOperand {
    WordFirst,
    WordlistFirst,
    WordlistSecond,
}

#[derive(Clone, Copy, Debug)]
pub enum WordIndexProblem<'a> {
    Invalid(&'a [u8]),
    Empty,
    OutOfRange(&'a [u8]),
}

impl<'a> Message<'a> {
    pub fn id(self) -> MessageId {
        match self {
            Self::Stop => MessageId::Stop,
            Self::MissingSeparator { tabs: false } => MessageId::MissingSeparator,
            Self::MissingSeparator { tabs: true } => MessageId::MissingSeparatorTabs,
            Self::MissingSeparatorConditional => MessageId::MissingSeparatorConditional,
            Self::MissingRuleBeforeRecipe => MessageId::MissingRuleBeforeRecipe,
            Self::UnterminatedFunction { .. } => MessageId::UnterminatedFunction,
            Self::InvalidIntcmp {
                second: false,
                empty: false,
                ..
            } => MessageId::IntcmpFirst,
            Self::InvalidIntcmp {
                second: true,
                empty: false,
                ..
            } => MessageId::IntcmpSecond,
            Self::InvalidIntcmp {
                second: false,
                empty: true,
                ..
            } => MessageId::IntcmpFirstEmpty,
            Self::InvalidIntcmp {
                second: true,
                empty: true,
                ..
            } => MessageId::IntcmpSecondEmpty,
            Self::UndefinedVariable(_) => MessageId::UndefinedVariable,
            Self::NoRule { parent: None, .. } => MessageId::NoRule,
            Self::NoRule {
                parent: Some(_), ..
            } => MessageId::NoRuleNeeded,
            Self::TargetNotRemade(_) => MessageId::TargetNotRemade,
            Self::RecipeError { .. } => MessageId::RecipeError,
            Self::BuiltinRecipe => MessageId::BuiltinRecipe,
            Self::DeleteIntermediate(_) => MessageId::DeleteIntermediate,
            Self::RecipeCleanup { owner, archive, .. } => match (owner.is_some(), archive) {
                (false, false) => MessageId::DeleteTarget,
                (true, false) => MessageId::DeletePeer,
                (false, true) => MessageId::RetainArchiveMember,
                (true, true) => MessageId::RetainPeerArchiveMember,
            },
            Self::WaitForJobs => MessageId::WaitForJobs,
            Self::Ignored => MessageId::Ignored,
            Self::NoTargets {
                makefile_found: true,
            } => MessageId::NoTargets,
            Self::NoTargets {
                makefile_found: false,
            } => MessageId::NoMakefile,
            Self::MultipleDefaultGoals => MessageId::MultipleDefaultGoals,
            Self::DuplicateStdinMakefile => MessageId::DuplicateStdinMakefile,
            Self::OrphanRecipe => MessageId::OrphanRecipe,
            Self::InvalidConditional => MessageId::InvalidConditional,
            Self::ExtraneousConditional(_) => MessageId::ExtraneousConditional,
            Self::DuplicateElse => MessageId::DuplicateElse,
            Self::MissingEndif => MessageId::MissingEndif,
            Self::EmptyVariableName => MessageId::EmptyVariableName,
            Self::MalformedTargetAssignment => MessageId::MalformedTargetAssignment,
            Self::MissingEndef => MessageId::MissingEndef,
            Self::UnterminatedReference => MessageId::UnterminatedReference,
            Self::RecursiveVariable(_) => MessageId::RecursiveVariable,
            Self::DuplicateRecipe {
                ignoring_previous: false,
                ..
            } => MessageId::OverrideRecipe,
            Self::DuplicateRecipe {
                ignoring_previous: true,
                ..
            } => MessageId::IgnoreOldRecipe,
            Self::OverrideGroupMembership(_) => MessageId::OverrideGroupMembership,
            Self::MixedRuleColons(_) => MessageId::MixedRuleColons,
            Self::RepeatedRuleTarget(_) => MessageId::RepeatedRuleTarget,
            Self::WaitPrerequisites => MessageId::WaitPrerequisites,
            Self::WaitCommands => MessageId::WaitCommands,
            Self::Directory {
                entering,
                depth,
                path,
                ..
            } => match (entering, depth != 0, path.is_some()) {
                (true, false, true) => MessageId::EnterDirectory,
                (false, false, true) => MessageId::LeaveDirectory,
                (true, false, false) => MessageId::EnterUnknownDirectory,
                (false, false, false) => MessageId::LeaveUnknownDirectory,
                (true, true, true) => MessageId::EnterDirectoryAtDepth,
                (false, true, true) => MessageId::LeaveDirectoryAtDepth,
                (true, true, false) => MessageId::EnterUnknownDirectoryAtDepth,
                (false, true, false) => MessageId::LeaveUnknownDirectoryAtDepth,
            },
            Self::OsError { .. } => MessageId::OsError,
            Self::SourceError { .. } => MessageId::SourceError,
            Self::TemporaryDirectoryOsError { .. } => MessageId::TemporaryDirectoryOsError,
            Self::TemporaryDirectoryNotDirectory { .. } => {
                MessageId::TemporaryDirectoryNotDirectory
            }
            Self::DefaultTemporaryDirectory(_) => MessageId::DefaultTemporaryDirectory,
            Self::LoadLimitUnsupported => MessageId::LoadLimitUnsupported,
            Self::LoadLimitErrorPrefix => MessageId::LoadLimitErrorPrefix,
            Self::FailedMakefileRemake(_) => MessageId::FailedMakefileRemake,
            Self::NothingToBeDone(_) => MessageId::NothingToBeDone,
            Self::UpToDate(_) => MessageId::UpToDate,
            Self::LowResolutionTime(_) => MessageId::LowResolutionTime,
            Self::TimestampOutOfRange { .. } => MessageId::TimestampOutOfRange,
            Self::FutureFileTime { .. } => MessageId::FutureFileTime,
            Self::ClockSkew => MessageId::ClockSkew,
            Self::IntermediatePolicyConflict => MessageId::IntermediatePolicyConflict,
            Self::IntermediateTargetConflict { secondary, .. } => {
                if secondary {
                    MessageId::SecondaryTargetConflict
                } else {
                    MessageId::IntermediateTargetConflict
                }
            }
            Self::CircularDependency { .. } => MessageId::CircularDependency,
            Self::PatternPeerNotUpdated(_) => MessageId::PatternPeerNotUpdated,
            Self::SuffixRulePrerequisites => MessageId::SuffixRulePrerequisites,
            Self::InvalidLibraryPattern(_) => MessageId::InvalidLibraryPattern,
            Self::AliasedRecipeSource { .. } => MessageId::AliasedRecipeSource,
            Self::AliasedRecipeImplicit(_) => MessageId::AliasedRecipeImplicit,
            Self::AliasedRecipeSameFile { .. } => MessageId::AliasedRecipeSameFile,
            Self::AliasedRecipeIgnored { .. } => MessageId::AliasedRecipeIgnored,
            Self::RenameSingleToDoubleColon { .. } => MessageId::RenameSingleToDoubleColon,
            Self::RenameDoubleToSingleColon { .. } => MessageId::RenameDoubleToSingleColon,
            Self::MissingTargetPattern => MessageId::MissingTargetPattern,
            Self::MultipleTargetPatterns => MessageId::MultipleTargetPatterns,
            Self::TargetPatternWithoutPercent => MessageId::TargetPatternWithoutPercent,
            Self::MixedImplicitStaticPatterns => MessageId::MixedImplicitStaticPatterns,
            Self::MixedImplicitNormalRules => MessageId::MixedImplicitNormalRules,
            Self::DeprecatedMixedRuleSyntax => MessageId::DeprecatedMixedRuleSyntax,
            Self::DirectiveTail(_) => MessageId::DirectiveTail,
            Self::DefineTail => MessageId::DefineTail,
            Self::EndefTail => MessageId::EndefTail,
            Self::NulReaderWarning => MessageId::NulReaderWarning,
            Self::MissingFileName => MessageId::MissingFileName,
            Self::ExtraFileArgument => MessageId::ExtraFileArgument,
            Self::InvalidFileOperation(_) => MessageId::InvalidFileOperation,
            Self::LoadFailed(_) => MessageId::LoadFailed,
            Self::EmptyLoadSymbol(_) => MessageId::EmptyLoadSymbol,
            Self::NativeGlobalSymbolFailure(_) => MessageId::NativeGlobalSymbolFailure,
            Self::MissingNativeLicense(_) => MessageId::MissingNativeLicense,
            Self::NativeSymbolFailure { .. } => MessageId::NativeSymbolFailure,
            Self::EmptyNativeFunction => MessageId::EmptyNativeFunction,
            Self::InvalidNativeFunction(_) => MessageId::InvalidNativeFunction,
            Self::LongNativeFunction(_) => MessageId::LongNativeFunction,
            Self::NativeArgumentCount { minimum: true, .. } => MessageId::NativeMinimumArguments,
            Self::NativeArgumentCount { minimum: false, .. } => MessageId::NativeMaximumArguments,
            Self::UnsupportedArchiveSymbol(_) => MessageId::UnsupportedArchiveSymbol,
            Self::InvalidArchiveField { .. } => MessageId::InvalidArchiveField,
            Self::TouchMissingArchive(_) => MessageId::TouchMissingArchive,
            Self::TouchInvalidArchive(_) => MessageId::TouchInvalidArchive,
            Self::TouchMissingMember { .. } => MessageId::TouchMissingMember,
            Self::WordIndexZero => MessageId::WordIndexZero,
            Self::PrerequisitesInRecipe => MessageId::PrerequisitesInRecipe,
            Self::StaticTargetMismatch(_) => MessageId::StaticTargetMismatch,
            Self::GroupRecipeRequired => MessageId::GroupRecipeRequired,
            Self::InsufficientArguments { .. } => MessageId::InsufficientArguments,
            Self::StdinTemporaryWrite { .. } => MessageId::StdinTemporaryWrite,
            Self::RestartOriginalDirectory => MessageId::RestartOriginalDirectory,
            Self::StdinTemporaryStorage => MessageId::StdinTemporaryStorage,
            Self::InvalidWordIndex { operand, problem } => match (operand, problem) {
                (WordIndexOperand::WordFirst, WordIndexProblem::Invalid(_)) => {
                    MessageId::WordFirstInvalid
                }
                (WordIndexOperand::WordFirst, WordIndexProblem::Empty) => MessageId::WordFirstEmpty,
                (WordIndexOperand::WordFirst, WordIndexProblem::OutOfRange(_)) => {
                    MessageId::WordFirstOutOfRange
                }
                (WordIndexOperand::WordlistFirst, WordIndexProblem::Invalid(_)) => {
                    MessageId::WordlistFirstInvalid
                }
                (WordIndexOperand::WordlistFirst, WordIndexProblem::Empty) => {
                    MessageId::WordlistFirstEmpty
                }
                (WordIndexOperand::WordlistFirst, WordIndexProblem::OutOfRange(_)) => {
                    MessageId::WordlistFirstOutOfRange
                }
                (WordIndexOperand::WordlistSecond, WordIndexProblem::Invalid(_)) => {
                    MessageId::WordlistSecondInvalid
                }
                (WordIndexOperand::WordlistSecond, WordIndexProblem::Empty) => {
                    MessageId::WordlistSecondEmpty
                }
                (WordIndexOperand::WordlistSecond, WordIndexProblem::OutOfRange(_)) => {
                    MessageId::WordlistSecondOutOfRange
                }
            },
        }
    }
    fn arguments(self) -> ([Argument<'a>; 6], usize) {
        let mut values = [Argument::Unsigned(0); 6];
        let mut count = 0;
        let mut push = |value| {
            values[count] = value;
            count += 1;
        };
        match self {
            Self::Stop
            | Self::MissingSeparator { .. }
            | Self::MissingSeparatorConditional
            | Self::MissingRuleBeforeRecipe
            | Self::BuiltinRecipe
            | Self::Ignored
            | Self::NoTargets { .. }
            | Self::MultipleDefaultGoals
            | Self::DuplicateStdinMakefile
            | Self::OrphanRecipe
            | Self::InvalidConditional
            | Self::DuplicateElse
            | Self::MissingEndif
            | Self::EmptyVariableName
            | Self::MalformedTargetAssignment
            | Self::MissingEndef
            | Self::UnterminatedReference
            | Self::LoadLimitUnsupported
            | Self::LoadLimitErrorPrefix
            | Self::WaitForJobs
            | Self::WaitPrerequisites
            | Self::WaitCommands
            | Self::ClockSkew
            | Self::IntermediatePolicyConflict
            | Self::SuffixRulePrerequisites
            | Self::MissingTargetPattern
            | Self::MultipleTargetPatterns
            | Self::TargetPatternWithoutPercent
            | Self::MixedImplicitStaticPatterns
            | Self::MixedImplicitNormalRules
            | Self::DeprecatedMixedRuleSyntax
            | Self::DefineTail
            | Self::EndefTail
            | Self::NulReaderWarning
            | Self::MissingFileName
            | Self::ExtraFileArgument
            | Self::EmptyNativeFunction
            | Self::WordIndexZero
            | Self::PrerequisitesInRecipe
            | Self::GroupRecipeRequired
            | Self::RestartOriginalDirectory
            | Self::StdinTemporaryStorage => {}
            Self::RecursiveVariable(name)
            | Self::DuplicateRecipe { target: name, .. }
            | Self::OverrideGroupMembership(name)
            | Self::MixedRuleColons(name)
            | Self::RepeatedRuleTarget(name)
            | Self::IntermediateTargetConflict { target: name, .. }
            | Self::NothingToBeDone(name)
            | Self::UpToDate(name)
            | Self::LowResolutionTime(name)
            | Self::PatternPeerNotUpdated(name)
            | Self::InvalidLibraryPattern(name)
            | Self::AliasedRecipeImplicit(name)
            | Self::DefaultTemporaryDirectory(name)
            | Self::DirectiveTail(name)
            | Self::ExtraneousConditional(name)
            | Self::InvalidFileOperation(name)
            | Self::FailedMakefileRemake(name)
            | Self::LoadFailed(name)
            | Self::EmptyLoadSymbol(name)
            | Self::NativeGlobalSymbolFailure(name)
            | Self::MissingNativeLicense(name)
            | Self::InvalidNativeFunction(name)
            | Self::LongNativeFunction(name)
            | Self::UnsupportedArchiveSymbol(name)
            | Self::TouchMissingArchive(name)
            | Self::TouchInvalidArchive(name)
            | Self::StaticTargetMismatch(name) => {
                push(Argument::Bytes(name));
            }
            Self::InvalidArchiveField {
                field,
                archive,
                member,
            } => {
                push(Argument::Bytes(field));
                push(Argument::Bytes(archive));
                push(Argument::Bytes(member));
            }
            Self::TouchMissingMember { member, archive } => {
                push(Argument::Bytes(member));
                push(Argument::Bytes(archive));
            }
            Self::NativeSymbolFailure {
                symbol,
                object,
                detail,
            } => {
                push(Argument::Bytes(symbol));
                push(Argument::Bytes(object));
                push(Argument::Bytes(detail));
            }
            Self::NativeArgumentCount { count, name, .. } => {
                push(Argument::Unsigned(u64::from(count)));
                push(Argument::Bytes(name));
            }
            Self::InsufficientArguments { count, function } => {
                push(Argument::Unsigned(count as u64));
                push(Argument::Bytes(function));
            }
            Self::FutureFileTime { name, seconds } => {
                push(Argument::Bytes(name));
                push(Argument::Bytes(seconds));
            }
            Self::TimestampOutOfRange { name, replacement } => {
                push(Argument::Bytes(name));
                push(Argument::Bytes(replacement));
            }
            Self::CircularDependency {
                target,
                prerequisite,
            } => {
                push(Argument::Bytes(target));
                push(Argument::Bytes(prerequisite));
            }
            Self::Directory {
                program,
                depth,
                path,
                ..
            } => {
                push(Argument::Bytes(program));
                if depth != 0 {
                    push(Argument::Unsigned(u64::from(depth)));
                }
                if let Some(path) = path {
                    push(Argument::Bytes(path));
                }
            }
            Self::OsError {
                action,
                path,
                detail,
            } => {
                push(Argument::Bytes(action));
                push(Argument::Bytes(path));
                push(Argument::Bytes(detail));
            }
            Self::AliasedRecipeSource {
                path,
                source_file,
                line,
            } => {
                push(Argument::Bytes(path));
                push(Argument::Bytes(source_file));
                push(Argument::Unsigned(line as u64));
            }
            Self::AliasedRecipeSameFile { from, to }
            | Self::AliasedRecipeIgnored { from, to }
            | Self::RenameSingleToDoubleColon { from, to }
            | Self::RenameDoubleToSingleColon { from, to } => {
                push(Argument::Bytes(from));
                push(Argument::Bytes(to));
            }
            Self::SourceError { path, detail } | Self::StdinTemporaryWrite { path, detail } => {
                push(Argument::Bytes(path));
                push(Argument::Bytes(detail));
            }
            Self::TemporaryDirectoryOsError { name, path, detail } => {
                push(Argument::Bytes(name));
                push(Argument::Bytes(path));
                push(Argument::Bytes(detail));
            }
            Self::TemporaryDirectoryNotDirectory { name, path } => {
                push(Argument::Bytes(name));
                push(Argument::Bytes(path));
            }
            Self::UnterminatedFunction { name, close } => {
                push(Argument::Bytes(name));
                push(Argument::Character(close));
            }
            Self::InvalidIntcmp { empty: true, .. } => {}
            Self::InvalidIntcmp { value, .. } => push(Argument::Bytes(value)),
            Self::InvalidWordIndex { problem, .. } => match problem {
                WordIndexProblem::Invalid(value) | WordIndexProblem::OutOfRange(value) => {
                    push(Argument::Bytes(value));
                }
                WordIndexProblem::Empty => {}
            },
            Self::UndefinedVariable(name) => {
                push(Argument::Unsigned(name.len() as u64));
                push(Argument::Bytes(name));
            }
            Self::NoRule {
                prefix,
                target,
                parent,
                suffix,
            } => {
                push(Argument::Bytes(prefix));
                push(Argument::Bytes(target));
                if let Some(parent) = parent {
                    push(Argument::Bytes(parent));
                }
                push(Argument::Bytes(suffix));
            }
            Self::TargetNotRemade(target) | Self::DeleteIntermediate(target) => {
                push(Argument::Bytes(target));
            }
            Self::RecipeCleanup { target, owner, .. } => {
                if let Some(owner) = owner {
                    push(Argument::Bytes(owner));
                }
                push(Argument::Bytes(target));
            }
            Self::RecipeError {
                prefix,
                source,
                target,
                code,
                ignored,
                suffix,
            } => {
                push(Argument::Bytes(prefix));
                push(Argument::Bytes(source));
                push(Argument::Bytes(target));
                push(Argument::Signed(i64::from(code)));
                push(Argument::Bytes(ignored));
                push(Argument::Bytes(suffix));
            }
        }
        (values, count)
    }

    pub fn render(self, template: &[u8]) -> Result<Vec<u8>, FormatError> {
        let (values, count) = self.arguments();
        checked_format(template, &values[..count])
    }
    pub fn english(self) -> Vec<u8> {
        self.render(self.id().msgid().to_bytes())
            .expect("typed English declaration has a valid schema")
    }
    pub fn owned(self) -> OwnedMessage {
        let (values, count) = self.arguments();
        OwnedMessage {
            id: self.id(),
            arguments: values[..count]
                .iter()
                .copied()
                .map(OwnedArgument::from)
                .collect(),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct OwnedMessage {
    pub id: MessageId,
    arguments: Vec<OwnedArgument>,
}
impl OwnedMessage {
    pub fn render(&self, template: &[u8]) -> Result<Vec<u8>, FormatError> {
        let mut values = [Argument::Unsigned(0); 6];
        for (index, value) in self.arguments.iter().enumerate() {
            *values.get_mut(index).ok_or(FormatError::MissingArgument)? = value.borrowed();
        }
        checked_format(template, &values[..self.arguments.len()])
    }
    pub fn english(&self) -> Vec<u8> {
        self.render(self.id.msgid().to_bytes())
            .expect("owned English declaration has a valid schema")
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FormatError {
    CatalogLookup,
    InvalidSpecifier,
    InvalidPosition,
    MissingArgument,
    ArgumentType,
    MixedPositions,
}

/// A deliberately checked subset of printf compatibility data. No translated
/// bytes or arguments ever reach C varargs, and arbitrary user bytes stay raw.
pub fn checked_format(template: &[u8], arguments: &[Argument<'_>]) -> Result<Vec<u8>, FormatError> {
    let mut output = Vec::with_capacity(template.len());
    let mut cursor = 0;
    let mut next = 0;
    let mut positioned = None;
    fn position(bytes: &[u8], cursor: &mut usize) -> Result<Option<usize>, FormatError> {
        let start = *cursor;
        let mut number = 0usize;
        while let Some(digit) = bytes.get(*cursor).filter(|byte| byte.is_ascii_digit()) {
            number = number
                .checked_mul(10)
                .and_then(|n| n.checked_add(usize::from(*digit - b'0')))
                .ok_or(FormatError::InvalidPosition)?;
            *cursor += 1;
        }
        if *cursor > start && bytes.get(*cursor) == Some(&b'$') {
            *cursor += 1;
            return number
                .checked_sub(1)
                .map(Some)
                .ok_or(FormatError::InvalidPosition);
        }
        *cursor = start;
        Ok(None)
    }
    fn take<'a>(
        arguments: &[Argument<'a>],
        next: &mut usize,
        positioned: &mut Option<bool>,
        position: Option<usize>,
    ) -> Result<Argument<'a>, FormatError> {
        let explicit = position.is_some();
        if positioned.is_some_and(|previous| previous != explicit) {
            return Err(FormatError::MixedPositions);
        }
        *positioned = Some(explicit);
        let index = position.unwrap_or_else(|| {
            let value = *next;
            *next += 1;
            value
        });
        let value = *arguments.get(index).ok_or(FormatError::MissingArgument)?;
        Ok(value)
    }
    while let Some(byte) = template.get(cursor) {
        if *byte != b'%' {
            output.push(*byte);
            cursor += 1;
            continue;
        }
        cursor += 1;
        if template.get(cursor) == Some(&b'%') {
            output.push(b'%');
            cursor += 1;
            continue;
        }
        let value_position = position(template, &mut cursor)?;
        let mut precision = None;
        let mut digits = None;
        if template.get(cursor) == Some(&b'.') {
            cursor += 1;
            match template.get(cursor).copied() {
                Some(b'*') => {
                    cursor += 1;
                    let precision_position = position(template, &mut cursor)?;
                    let Argument::Unsigned(value) =
                        take(arguments, &mut next, &mut positioned, precision_position)?
                    else {
                        return Err(FormatError::ArgumentType);
                    };
                    precision =
                        Some(usize::try_from(value).map_err(|_| FormatError::InvalidSpecifier)?);
                }
                Some(digit @ (b'0' | b'1')) => {
                    digits = Some(digit - b'0');
                    cursor += 1;
                }
                _ => return Err(FormatError::InvalidSpecifier),
            }
        }
        let integer_length = matches!(template.get(cursor), Some(b'h' | b'l'));
        if integer_length {
            cursor += 1;
        }
        let specifier = *template.get(cursor).ok_or(FormatError::InvalidSpecifier)?;
        if integer_length && !matches!(specifier, b'd' | b'u') {
            return Err(FormatError::InvalidSpecifier);
        }
        cursor += 1;
        let value = take(arguments, &mut next, &mut positioned, value_position)?;
        match (specifier, value) {
            (b's', Argument::Bytes(bytes)) if digits.is_none() => {
                let length = bytes
                    .iter()
                    .position(|byte| *byte == 0)
                    .unwrap_or(bytes.len());
                let length = precision.map_or(length, |limit| limit.min(length));
                output.extend_from_slice(&bytes[..length]);
            }
            (b'd', Argument::Signed(value)) if precision.is_none() && digits.is_none() => {
                output.extend_from_slice(value.to_string().as_bytes())
            }
            (b'u', Argument::Unsigned(value)) if precision.is_none() && digits.is_none() => {
                output.extend_from_slice(value.to_string().as_bytes())
            }
            (b'c', Argument::Character(value)) if precision.is_none() && digits.is_none() => {
                output.push(value)
            }
            (
                b'f',
                Argument::FixedDecimal {
                    bytes,
                    digits: actual,
                },
            ) if precision.is_none() && digits == Some(actual) => output.extend_from_slice(bytes),
            (b'p', Argument::Pointer(address)) if precision.is_none() && digits.is_none() => {
                if address == 0 {
                    output.extend_from_slice(b"(nil)");
                } else {
                    output.extend_from_slice(format!("{address:#x}").as_bytes());
                }
            }
            (b's' | b'd' | b'u' | b'c' | b'f' | b'p', _) => return Err(FormatError::ArgumentType),
            _ => return Err(FormatError::InvalidSpecifier),
        }
    }
    Ok(output)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn translated_positions_precision_and_raw_bytes_are_checked() {
        assert_eq!(
            checked_format(
                b"%2$s/%1$s/%%",
                &[Argument::Bytes(b"a\xff"), Argument::Bytes(b"b")]
            )
            .unwrap(),
            b"b/a\xff/%"
        );
        assert_eq!(
            checked_format(
                b"%2$.*1$s",
                &[Argument::Unsigned(2), Argument::Bytes(b"a\xffc")]
            )
            .unwrap(),
            b"a\xff"
        );
        assert_eq!(
            checked_format(b"%s", &[Argument::Bytes(b"a\0tail")]).unwrap(),
            b"a"
        );
        assert_eq!(
            checked_format(
                b"%1$s/%1$s",
                &[Argument::Bytes(b"a"), Argument::Bytes(b"unused")]
            )
            .unwrap(),
            b"a/a"
        );
        assert_eq!(
            checked_format(b"fixed", &[Argument::Bytes(b"unused")]).unwrap(),
            b"fixed"
        );
    }
    #[test]
    fn database_numeric_arguments_keep_native_decimal_bytes_and_type_checks() {
        let percent = Argument::FixedDecimal {
            bytes: b"3,5",
            digits: 1,
        };
        let args = [Argument::Signed(-5), Argument::Unsigned(8), percent];
        assert_eq!(
            checked_format(b"%3$.1f%% (%1$ld / %2$hu)", &args).unwrap(),
            b"3,5% (-5 / 8)"
        );
        assert_eq!(
            checked_format(b"%3$.0f", &args),
            Err(FormatError::ArgumentType)
        );
        assert_eq!(
            checked_format(b"%1$ls", &args),
            Err(FormatError::InvalidSpecifier)
        );
        assert_eq!(
            checked_format(b"%3$s", &args),
            Err(FormatError::ArgumentType)
        );
    }
    #[test]
    fn job_identity_addresses_use_checked_glibc_pointer_text() {
        let address = Argument::Pointer(0x10ab);
        assert_eq!(
            checked_format(b"%2$s: %1$p", &[address, Argument::Bytes(b"job\xff")]).unwrap(),
            b"job\xff: 0x10ab"
        );
        assert_eq!(
            checked_format(b"%p", &[Argument::Pointer(0)]).unwrap(),
            b"(nil)"
        );
        assert_eq!(
            checked_format(b"%p", &[Argument::Unsigned(1)]),
            Err(FormatError::ArgumentType)
        );
        assert_eq!(
            checked_format(b"%s", &[address]),
            Err(FormatError::ArgumentType)
        );
    }

    #[test]
    fn malformed_catalog_schemas_never_reach_varargs() {
        for (template, args, error) in [
            (
                b"%n".as_slice(),
                vec![Argument::Bytes(b"x")],
                FormatError::InvalidSpecifier,
            ),
            (
                b"%s %s",
                vec![Argument::Bytes(b"x")],
                FormatError::MissingArgument,
            ),
            (
                b"%d",
                vec![Argument::Bytes(b"x")],
                FormatError::ArgumentType,
            ),
            (
                b"%0$s",
                vec![Argument::Bytes(b"x")],
                FormatError::InvalidPosition,
            ),
            (
                b"%1$s/%s",
                vec![Argument::Bytes(b"x")],
                FormatError::MixedPositions,
            ),
        ] {
            assert_eq!(checked_format(template, &args), Err(error));
        }
    }
}

/// Either borrowed live data or an owned diagnostic, without another context field.
#[derive(Clone, Copy, Debug)]
pub enum MessageRef<'a> {
    Borrowed(Message<'a>),
    Owned(&'a OwnedMessage),
}
impl MessageRef<'_> {
    pub fn id(self) -> MessageId {
        match self {
            Self::Borrowed(value) => value.id(),
            Self::Owned(value) => value.id,
        }
    }
    pub fn render(self, template: &[u8]) -> Result<Vec<u8>, FormatError> {
        match self {
            Self::Borrowed(value) => value.render(template),
            Self::Owned(value) => value.render(template),
        }
    }

    /// Render the active catalog's message, including GNU's separately
    /// translated labels and templates for numeric operands.
    pub fn render_localized(
        self,
        lookup: impl Fn(&'static CStr) -> Result<Vec<u8>, FormatError>,
    ) -> Result<Vec<u8>, FormatError> {
        let id = self.id();
        let label = match id {
            MessageId::IntcmpFirst | MessageId::IntcmpFirstEmpty => {
                c"non-numeric first argument to 'intcmp' function"
            }
            MessageId::IntcmpSecond | MessageId::IntcmpSecondEmpty => {
                c"non-numeric second argument to 'intcmp' function"
            }
            MessageId::WordFirstInvalid
            | MessageId::WordFirstEmpty
            | MessageId::WordFirstOutOfRange => c"invalid first argument to 'word' function",
            MessageId::WordlistFirstInvalid
            | MessageId::WordlistFirstEmpty
            | MessageId::WordlistFirstOutOfRange => {
                c"invalid first argument to 'wordlist' function"
            }
            MessageId::WordlistSecondInvalid
            | MessageId::WordlistSecondEmpty
            | MessageId::WordlistSecondOutOfRange => {
                c"invalid second argument to 'wordlist' function"
            }
            _ => return self.render(&lookup(id.msgid())?),
        };
        let label = lookup(label)?;
        let label = Argument::Bytes(&label);
        if matches!(
            id,
            MessageId::IntcmpFirstEmpty
                | MessageId::IntcmpSecondEmpty
                | MessageId::WordFirstEmpty
                | MessageId::WordlistFirstEmpty
                | MessageId::WordlistSecondEmpty
        ) {
            return checked_format(&lookup(c"%s: empty value")?, &[label]);
        }
        let value = self.render(b"%s")?;
        let arguments = [label, Argument::Bytes(&value)];
        match id {
            MessageId::WordFirstOutOfRange
            | MessageId::WordlistFirstOutOfRange
            | MessageId::WordlistSecondOutOfRange => {
                checked_format(&lookup(c"%s: '%s' out of range")?, &arguments)
            }
            _ => checked_format(b"%s: '%s'", &arguments),
        }
    }
}

#[cfg(test)]
mod boundary_tests {
    use super::*;
    use crate::diagnostic::{ExpansionContext, Location, Output, OutputReceiver};
    use crate::variables::{Assignment, Origin, VariableStore};
    struct Receiver {
        later: bool,
        formatted: usize,
        warnings: Vec<Vec<u8>>,
    }
    impl OutputReceiver for Receiver {
        fn emit(&mut self, event: Output<'_>) {
            match event {
                Output::Warning { message, .. } => self.warnings.push(message.to_vec()),
                Output::Info(_) => {}
                Output::SystemWarning { .. } => panic!("context must freeze system warnings"),
            }
        }
        fn warns_undefined(&self) -> bool {
            true
        }
        fn format_system_message(
            &mut self,
            message: MessageRef<'_>,
        ) -> Option<Result<Vec<u8>, Vec<u8>>> {
            self.formatted += 1;
            let template = match message.id() {
                MessageId::IntcmpFirst => {
                    if self.later {
                        b"LATER:%s".as_slice()
                    } else {
                        b"FIRST:%s"
                    }
                }
                MessageId::UndefinedVariable => b"FIRST:%2$s",
                MessageId::MissingSeparator => b"FIRST:separator",
                MessageId::Stop => {
                    if self.later {
                        b"LATER:stop"
                    } else {
                        b"FIRST:stop"
                    }
                }
                _ => panic!("unexpected system message"),
            };
            Some(message.render(template).map_err(|_| b"schema".to_vec()))
        }
    }
    #[test]
    fn fatal_text_freezes_before_receiver_state_changes_and_keeps_definition_location() {
        let definition = Location {
            file: b"definition.mk".as_slice().into(),
            line: 7,
        };
        let caller = Location {
            file: b"caller.mk".as_slice().into(),
            line: 11,
        };
        let mut store = VariableStore::new();
        store
            .define_at(
                b"FAIL",
                b"$(intcmp bad,0)",
                Assignment::Recursive,
                Origin::File,
                &definition,
            )
            .unwrap();
        let mut receiver = Receiver {
            later: false,
            formatted: 0,
            warnings: vec![],
        };
        let error = store
            .expand_with(
                b"$(FAIL)",
                ExpansionContext::with_receiver(Some(&caller), &mut receiver),
            )
            .unwrap_err();
        receiver.later = true;
        assert_eq!(error.diagnostic().as_bytes(), b"FIRST:bad");
        assert_eq!(error.diagnostic_location(Some(&caller)), Some(&definition));
        assert_eq!(
            error.diagnostic().frozen_stop(),
            Some(b"FIRST:stop".as_slice())
        );
        assert_eq!(receiver.formatted, 2);
    }
    #[test]
    fn warnings_freeze_synchronously_and_user_text_bypasses_catalogs() {
        let store = VariableStore::new();
        let mut receiver = Receiver {
            later: false,
            formatted: 0,
            warnings: vec![],
        };
        store
            .expand_with(
                b"$(MISSING)$(warning missing separator)",
                ExpansionContext::with_receiver(None, &mut receiver),
            )
            .unwrap();
        receiver.later = true;
        assert_eq!(
            receiver.warnings,
            [b"FIRST:MISSING".to_vec(), b"missing separator".to_vec()]
        );
        assert_eq!(receiver.formatted, 1);
        let mut database = crate::parser::Database::default();
        receiver.later = false;
        let error = database
            .read_with(
                b"not a rule\n",
                b"Makefile",
                ExpansionContext::with_receiver(None, &mut receiver),
            )
            .unwrap_err();
        receiver.later = true;
        assert_eq!(error.message.as_bytes(), b"FIRST:separator");
        assert_eq!(error.message.frozen_stop(), Some(b"FIRST:stop".as_slice()));
    }
}

#[cfg(test)]
mod user_error_boundary {
    use super::*;
    use crate::diagnostic::{ExpansionContext, Output, OutputReceiver};
    use crate::variables::VariableStore;
    struct Receiver;
    impl OutputReceiver for Receiver {
        fn emit(&mut self, _: Output<'_>) {
            panic!("unexpected output")
        }
        fn format_system_message(
            &mut self,
            message: MessageRef<'_>,
        ) -> Option<Result<Vec<u8>, Vec<u8>>> {
            assert_eq!(message.id(), MessageId::Stop);
            Some(Ok(b" private-stop\n".to_vec()))
        }
    }
    #[test]
    fn raw_user_fatal_keeps_bytes_and_its_frozen_terminator_through_eval_transport() {
        let mut database = crate::parser::Database::default();
        let error = database
            .read_with(
                b"VALUE := $(error raw\xff)\n",
                b"Makefile",
                ExpansionContext::with_receiver(None, &mut Receiver),
            )
            .unwrap_err();
        assert_eq!(error.message.as_bytes(), b"raw\xff");
        let moved = crate::variables::evaluation_error(error);
        assert_eq!(moved.diagnostic().as_bytes(), b"raw\xff");
        assert_eq!(
            moved.diagnostic().frozen_stop(),
            Some(b" private-stop\n".as_slice())
        );
        let store = VariableStore::new();
        let direct = store
            .expand_with(
                b"$(error text)",
                ExpansionContext::with_receiver(None, &mut Receiver),
            )
            .unwrap_err();
        assert_eq!(direct.diagnostic().as_bytes(), b"text");
    }

    #[test]
    fn raw_file_error_keeps_text_that_matches_a_system_message() {
        let raw = b"file: missing filename";
        let error = crate::variables::ExpandError::FileError(raw.to_vec());
        let diagnostic = ExpansionContext::with_receiver(None, &mut Receiver)
            .freeze_error(error)
            .diagnostic();
        assert_eq!(diagnostic.as_bytes(), raw);
        assert_eq!(
            diagnostic.frozen_stop(),
            Some(b" private-stop\n".as_slice())
        );
    }
}

/// Warning events carry only their own small typed payload, so ordinary info
/// output keeps the pre-NLS event size. Larger fatal/job data stays off that path.
#[derive(Clone, Copy, Debug)]
pub enum WarningMessage<'a> {
    UndefinedVariable(&'a [u8]),
    SuffixRulePrerequisites,
}
impl<'a> WarningMessage<'a> {
    pub fn message(self) -> Message<'a> {
        match self {
            Self::UndefinedVariable(name) => Message::UndefinedVariable(name),
            Self::SuffixRulePrerequisites => Message::SuffixRulePrerequisites,
        }
    }
    pub fn english(self) -> Vec<u8> {
        self.message().english()
    }
}

#[cfg(test)]
mod layout_tests {
    #[test]
    fn typed_warnings_do_not_enlarge_ordinary_output_events() {
        assert!(
            std::mem::size_of::<crate::diagnostic::Output<'_>>()
                <= 4 * std::mem::size_of::<usize>()
        );
    }
}
