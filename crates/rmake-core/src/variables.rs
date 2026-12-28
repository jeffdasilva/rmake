// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright 2026 Jeff DaSilva

//! Byte-preserving variables and expansion with explicit effect receivers.
//!
//! `define` receives an already-expanded variable name and an RHS whose assignment
//! syntax whitespace has been removed by the reader. Expansion never interprets
//! UTF-8. Output and filesystem effects use explicit callbacks; core evaluation
//! performs no operating-system calls. An unknown variable still expands to empty.

use std::collections::{BTreeMap, HashSet};
use std::fmt;
use std::sync::atomic::{AtomicBool, AtomicU8, Ordering};
use std::sync::{Arc, OnceLock};

use crate::database::TableHistory;
use crate::diagnostic::{
    Diagnostic, EnvironmentValue, ExpansionContext, FilesystemEffect, FilesystemError, Location,
    Output, ShellRequest,
};
use crate::messages::{Message, WordIndexOperand, WordIndexProblem};

mod direct;
mod linear;
mod machine;
mod text;

const MAX_DEPTH: usize = 128;
const DIRECT_DEPTH: usize = 96;
const DIRECT_MACHINES: usize = 8;
pub const MAX_OUTPUT: usize = 16 * 1024 * 1024;

/// The private binding and reference used to serialize command-line evals in MAKEFLAGS.
pub const EVAL_FLAGS_NAME: &[u8] = b"-*-eval-flags-*-";
pub const EVAL_FLAGS_REFERENCE: &[u8] = b" $(-*-eval-flags-*-)";

#[cfg(test)]
mod shell_effect_tests {
    use super::*;
    use crate::diagnostic::ShellResult;

    #[test]
    fn cancellation_after_output_prevents_the_next_effect() {
        use std::sync::atomic::{AtomicBool, Ordering};
        let flag = AtomicBool::new(false);
        let mut emitted = 0;
        let mut receiver = |_: Output<'_>| {
            emitted += 1;
            flag.store(true, Ordering::Relaxed);
        };
        let mut filesystem = |_: FilesystemEffect<'_>| -> Result<Vec<u8>, FilesystemError> {
            panic!("effect after cancellation")
        };
        let error = VariableStore::new()
            .expand_mut_with(
                b"$(info before)$(file >forbidden)",
                ExpansionContext::new(None, &mut receiver)
                    .with_cancellation(&flag)
                    .with_filesystem(&mut filesystem),
            )
            .unwrap_err();
        assert_eq!(error, ExpandError::Cancelled);
        assert_eq!(emitted, 1);
    }

    #[test]
    fn shell_status_is_an_override_binding_visible_before_the_expansion_finishes() {
        let mut variables = VariableStore::new();
        let mut emit = |_: Output<'_>| {};
        let run = |_: ShellRequest<'_>| {
            Ok(ShellResult {
                stdout: b"first\r\nsecond\n\n".to_vec(),
                status: Some(7),
            })
        };
        assert_eq!(
            variables
                .expand_mut_with(
                    b"$(shell command):$(.SHELLSTATUS):$(origin .SHELLSTATUS)",
                    ExpansionContext::new(None, &mut emit).with_shell(&run)
                )
                .unwrap(),
            b"first second:7:override"
        );
        assert_eq!(
            variables
                .expand(b"$(.SHELLSTATUS):$(flavor .SHELLSTATUS)")
                .unwrap(),
            b"7:simple"
        );
    }

    #[test]
    fn empty_shell_command_does_not_launch_or_replace_previous_status() {
        let mut variables = VariableStore::new();
        variables
            .define_literal(b".SHELLSTATUS", b"9", Origin::Override)
            .unwrap();
        let mut emit = |_: Output<'_>| {};
        let run = |_: ShellRequest<'_>| -> Result<ShellResult, ExpandError> {
            panic!("empty command launched")
        };
        assert_eq!(
            variables
                .expand_mut_with(
                    b"$(shell ):$(.SHELLSTATUS)",
                    ExpansionContext::new(None, &mut emit).with_shell(&run)
                )
                .unwrap(),
            b":9"
        );
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Assignment {
    Recursive,
    Simple,
    ImmediateRecursive,
    Append,
    Conditional,
    Shell,
}

/// The set used by the pre-definition lookup for an assignment.
pub(crate) enum DefinitionLookup<'a> {
    Visible(Option<&'a VariableStore>),
    /// The append's visible lookup missed an inherited private global.
    HiddenGlobalAppend(&'a VariableStore),
    /// The visible append base was found before reaching any file or global table.
    LexicalAppend,
    Target,
}

#[derive(Clone, Copy)]
pub(crate) enum ConditionalFlagBinding {
    Ordinary,
    Global,
    Current,
    Outer(usize),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Origin {
    Default,
    Environment,
    File,
    EnvironmentOverride,
    CommandLine,
    Override,
    Automatic,
}

impl Origin {
    fn name(self) -> &'static [u8] {
        match self {
            Self::Default => b"default",
            Self::Environment => b"environment",
            Self::File => b"file",
            Self::EnvironmentOverride => b"environment override",
            Self::CommandLine => b"command line",
            Self::Override => b"override",
            Self::Automatic => b"automatic",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Flavor {
    Recursive,
    Simple,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Variable {
    value: Vec<u8>,
    flavor: Flavor,
    origin: Origin,
    definition: Option<Arc<Location>>,
    scope: ScopeMetadata,
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
struct ScopeMetadata {
    private: BindingFlag,
    special_makeflags: BindingFlag,
    flags_from_declaration: bool,
    export: ExportPolicy,
    export_default_reset: bool,
    export_if_set: bool,
    append_outer: bool,
    variable_names: bool,
}

impl ScopeMetadata {
    fn apply_assignment_qualifiers(&self, private: bool, export: Option<bool>) {
        if private {
            self.private.set(true);
        }
        if export.is_some() {
            self.export.set(export);
        }
    }

    fn set_target_qualifiers(&self, private: bool, export: Option<bool>) {
        self.private.set(private);
        if export.is_some() {
            self.export.set(export);
        }
    }
}

/// Shared file layers see metadata changes on their existing binding.
/// Creating a separate binding still copies the current flag by value.
#[derive(Debug, Default)]
struct BindingFlag(AtomicBool);

impl BindingFlag {
    fn get(&self) -> bool {
        self.0.load(Ordering::Relaxed)
    }

    fn set(&self, value: bool) {
        self.0.store(value, Ordering::Relaxed);
    }
}

impl Clone for BindingFlag {
    fn clone(&self) -> Self {
        Self(AtomicBool::new(self.get()))
    }
}

impl PartialEq for BindingFlag {
    fn eq(&self, other: &Self) -> bool {
        self.get() == other.get()
    }
}

impl Eq for BindingFlag {}

/// Environment preparation remembers inherited policy on the selected binding.
/// Shared scope layers observe that metadata; real binding copies take a value
/// snapshot rather than sharing mutable state with the original definition.
#[derive(Debug, Default)]
struct ExportPolicy(AtomicU8);

impl ExportPolicy {
    fn get(&self) -> Option<bool> {
        match self.0.load(Ordering::Relaxed) {
            1 => Some(true),
            2 => Some(false),
            _ => None,
        }
    }

    fn encoded(value: Option<bool>) -> u8 {
        match value {
            None => 0,
            Some(true) => 1,
            Some(false) => 2,
        }
    }

    fn set(&self, value: Option<bool>) {
        self.0.store(Self::encoded(value), Ordering::Relaxed);
    }

    fn resolve(&self, value: Option<bool>) -> Option<bool> {
        let _ = self.0.compare_exchange(
            0,
            Self::encoded(value),
            Ordering::Relaxed,
            Ordering::Relaxed,
        );
        self.get()
    }
}

impl Clone for ExportPolicy {
    fn clone(&self) -> Self {
        Self(AtomicU8::new(Self::encoded(self.get())))
    }
}

impl PartialEq for ExportPolicy {
    fn eq(&self, other: &Self) -> bool {
        self.get() == other.get()
    }
}

impl Eq for ExportPolicy {}

impl Variable {
    /// Stored append metadata for diagnostics; this never resolves outer layers.
    pub fn is_outer_append(&self) -> bool {
        self.scope.append_outer
    }

    pub fn raw_value(&self) -> &[u8] {
        &self.value
    }

    pub fn flavor(&self) -> Flavor {
        self.flavor
    }

    pub fn origin(&self) -> Origin {
        self.origin
    }

    pub fn definition(&self) -> Option<&Location> {
        self.definition.as_deref()
    }

    pub fn is_private(&self) -> bool {
        self.scope.private.get()
    }

    pub fn export_policy(&self) -> Option<bool> {
        self.scope.export.get().or_else(|| {
            self.scope
                .export_if_set
                .then_some(self.origin != Origin::Default)
        })
    }

    /// A runtime alias reset global policy to GNU's default. The original
    /// inherited-environment name alone must no longer force this binding out.
    pub fn export_default_reset(&self) -> bool {
        self.scope.export_default_reset
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum FileArgumentError {
    MissingName,
    ExtraValue,
    InvalidOperation(Vec<u8>),
}

impl FileArgumentError {
    fn message(&self) -> crate::messages::Message<'_> {
        use crate::messages::Message;
        match self {
            Self::MissingName => Message::MissingFileName,
            Self::ExtraValue => Message::ExtraFileArgument,
            Self::InvalidOperation(operation) => Message::InvalidFileOperation(operation),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ExpandError {
    /// System text is frozen before a foreign callback can restore ambient state.
    RenderedSystem {
        error: Box<ExpandError>,
        diagnostic: Diagnostic,
    },
    System(crate::messages::OwnedMessage),
    Cancelled,
    Safety(crate::safety::SafetyError),
    Located {
        location: Arc<Location>,
        error: Box<ExpandError>,
    },
    Unsupported(Vec<u8>),
    FileError(Vec<u8>),
    FileArgument(FileArgumentError),
    UnlocatedError(Vec<u8>),
    UserError(Vec<u8>),
    /// A user error inside a recursive binding keeps the first entered binding
    /// context. An explicit absent location must survive diagnostic unwinding.
    ContextualUserError {
        message: Vec<u8>,
        location: Option<Arc<Location>>,
    },
    UnterminatedReference,
    UnterminatedFunction {
        function: Vec<u8>,
        close: u8,
    },
    RecursiveVariable(Vec<u8>),
    EmptyVariableName,
    InvalidArguments {
        function: Vec<u8>,
        message: &'static str,
    },
    InvalidInteger {
        second: bool,
        value: Vec<u8>,
        empty: bool,
    },
    InsufficientArguments {
        function: Vec<u8>,
        count: usize,
    },
    WordIndexZero,
    WordlistIndexBounds(crate::messages::OwnedMessage),
    WordIndexError(Vec<u8>),
    ExpansionLimit,
}

impl ExpandError {
    pub fn is_rendered(&self) -> bool {
        match self {
            Self::RenderedSystem { .. } => true,
            Self::Located { error, .. } => error.is_rendered(),
            _ => false,
        }
    }
    pub fn preserve_frozen(self, diagnostic: Diagnostic) -> Self {
        if diagnostic.frozen_stop().is_some() {
            Self::RenderedSystem {
                error: Box::new(self),
                diagnostic,
            }
        } else {
            self
        }
    }
    pub fn system(message: crate::messages::Message<'_>) -> Self {
        Self::System(message.owned())
    }
    pub fn system_message(&self) -> Option<crate::messages::MessageRef<'_>> {
        use crate::messages::{Message, MessageRef};
        let message = match self {
            Self::Located { error, .. } => return error.system_message(),
            Self::System(message) | Self::WordlistIndexBounds(message) => {
                return Some(MessageRef::Owned(message));
            }
            Self::FileArgument(error) => error.message(),
            Self::UnterminatedReference => Message::UnterminatedReference,
            Self::RecursiveVariable(name) => Message::RecursiveVariable(name),
            Self::EmptyVariableName => Message::EmptyVariableName,
            Self::WordIndexZero => Message::WordIndexZero,
            Self::InsufficientArguments { function, count } => Message::InsufficientArguments {
                count: *count,
                function,
            },
            Self::UnterminatedFunction { function, close } => Message::UnterminatedFunction {
                name: function,
                close: *close,
            },
            Self::InvalidInteger {
                second,
                value,
                empty,
            } => Message::InvalidIntcmp {
                second: *second,
                empty: *empty,
                value,
            },
            _ => return None,
        };
        Some(MessageRef::Borrowed(message))
    }
    pub fn is_unlocated(&self) -> bool {
        match self {
            Self::RenderedSystem { error, .. } => error.is_unlocated(),
            Self::System(message) => message.id.is_unlocated(),
            _ => matches!(self, Self::UnlocatedError(_)),
        }
    }
    pub fn location(&self) -> Option<&Location> {
        match self {
            Self::RenderedSystem { error, .. } => error.location(),
            Self::Located { location, .. } => Some(location),
            Self::ContextualUserError { location, .. } => location.as_deref(),
            _ => None,
        }
    }

    /// The error function uses the active parse/recipe/export context, while
    /// expansion diagnostics such as intcmp retain the innermost definition.
    /// Without a caller, user errors retain their first binding context (even
    /// an unlocated CLI/environment binding); validation errors use the innermost definition.
    pub fn diagnostic_location<'a>(
        &'a self,
        context: Option<&'a Location>,
    ) -> Option<&'a Location> {
        if self.is_unlocated() {
            return None;
        }
        if self.is_user_error() {
            context.or(self.location())
        } else {
            self.location().or(context)
        }
    }

    /// Identify a user error through location and rendered diagnostic wrappers.
    pub fn is_user_error(&self) -> bool {
        match self {
            Self::UserError(_) | Self::ContextualUserError { .. } => true,
            Self::Located { error, .. } | Self::RenderedSystem { error, .. } => {
                error.is_user_error()
            }
            _ => false,
        }
    }

    /// Identify built-in arity, word index bounds, and intcmp numeric errors.
    pub fn is_builtin_arity_or_numeric_error(&self) -> bool {
        match self {
            Self::WordIndexZero | Self::WordlistIndexBounds(_) | Self::InvalidInteger { .. } => {
                true
            }
            Self::InsufficientArguments { function, .. } => arity(function).is_some(),
            Self::Located { error, .. } | Self::RenderedSystem { error, .. } => {
                error.is_builtin_arity_or_numeric_error()
            }
            _ => false,
        }
    }

    fn uses_eval_argument_location(&self) -> bool {
        use crate::messages::MessageId;
        match self {
            Self::FileArgument(_)
            | Self::UnterminatedReference
            | Self::WordIndexZero
            | Self::WordlistIndexBounds(_)
            | Self::InvalidInteger { .. } => true,
            Self::InsufficientArguments { function, .. }
            | Self::UnterminatedFunction { function, .. } => arity(function).is_some(),
            Self::System(message) => matches!(
                message.id,
                MessageId::WordFirstInvalid
                    | MessageId::WordFirstEmpty
                    | MessageId::WordFirstOutOfRange
                    | MessageId::WordlistFirstInvalid
                    | MessageId::WordlistFirstEmpty
                    | MessageId::WordlistFirstOutOfRange
                    | MessageId::WordlistSecondInvalid
                    | MessageId::WordlistSecondEmpty
                    | MessageId::WordlistSecondOutOfRange
            ),
            _ => false,
        }
    }

    fn at(self, location: Option<&Arc<Location>>) -> Self {
        if let Self::RenderedSystem { error, diagnostic } = self {
            return Self::RenderedSystem {
                error: Box::new(error.at(location)),
                diagnostic,
            };
        }
        if self.is_unlocated() || matches!(self, Self::ContextualUserError { .. }) {
            return self;
        }
        match location {
            Some(location) if self.location().is_none() => Self::Located {
                location: Arc::clone(location),
                error: Box::new(self),
            },
            _ => self,
        }
    }

    pub fn diagnostic(&self) -> Diagnostic {
        match self {
            Self::RenderedSystem { diagnostic, .. } => diagnostic.clone(),
            Self::Located { error, .. } => error.diagnostic(),
            Self::System(message) | Self::WordlistIndexBounds(message) => {
                Diagnostic::system_owned(message.clone())
            }
            Self::UnlocatedError(message) => Diagnostic::Unlocated(message.clone()),
            Self::FileArgument(error) => Diagnostic::system(error.message()),
            Self::FileError(message)
            | Self::WordIndexError(message)
            | Self::UserError(message)
            | Self::ContextualUserError { message, .. } => message.clone().into(),
            Self::UnterminatedFunction { function, close } => {
                Diagnostic::system(crate::messages::Message::UnterminatedFunction {
                    name: function,
                    close: *close,
                })
            }
            Self::RecursiveVariable(name) => {
                Diagnostic::system(crate::messages::Message::RecursiveVariable(name))
            }
            Self::UnterminatedReference => {
                Diagnostic::system(crate::messages::Message::UnterminatedReference)
            }
            Self::EmptyVariableName => {
                Diagnostic::system(crate::messages::Message::EmptyVariableName)
            }
            Self::WordIndexZero => Diagnostic::system(crate::messages::Message::WordIndexZero),
            Self::InvalidInteger {
                second,
                value,
                empty,
            } => Diagnostic::system(crate::messages::Message::InvalidIntcmp {
                second: *second,
                empty: *empty,
                value,
            }),
            Self::InsufficientArguments { function, count } => {
                Diagnostic::system(crate::messages::Message::InsufficientArguments {
                    count: *count,
                    function,
                })
            }
            _ => self.to_string().into(),
        }
    }
}

impl fmt::Display for ExpandError {
    fn fmt(&self, output: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Located { error, .. } => error.fmt(output),
            Self::RenderedSystem { diagnostic, .. } => diagnostic.fmt(output),
            Self::System(message) | Self::WordlistIndexBounds(message) => {
                output.write_str(&String::from_utf8_lossy(&message.english()))
            }
            Self::FileArgument(error) => Diagnostic::system(error.message()).fmt(output),
            Self::FileError(message)
            | Self::UnlocatedError(message)
            | Self::WordIndexError(message)
            | Self::UserError(message)
            | Self::ContextualUserError { message, .. } => {
                output.write_str(&String::from_utf8_lossy(message))
            }
            Self::Unsupported(name) => write!(
                output,
                "unsupported expansion feature '{}'",
                String::from_utf8_lossy(name)
            ),
            Self::UnterminatedReference => output.write_str("unterminated variable reference"),
            Self::UnterminatedFunction { function, close } => write!(
                output,
                "unterminated call to function '{}': missing '{}'",
                String::from_utf8_lossy(function),
                *close as char
            ),
            Self::RecursiveVariable(name) => write!(
                output,
                "Recursive variable '{}' references itself (eventually)",
                String::from_utf8_lossy(name)
            ),
            Self::EmptyVariableName => output.write_str("empty variable name"),
            Self::InvalidArguments { function, message } => write!(
                output,
                "invalid arguments to '{}': {message}",
                String::from_utf8_lossy(function)
            ),
            Self::Cancelled => output.write_str("interrupted"),
            Self::Safety(error) => output.write_str(error.message()),
            Self::ExpansionLimit => output.write_str("variable expansion resource limit exceeded"),
            Self::WordIndexZero => output.write_str(
                crate::messages::MessageId::WordIndexZero
                    .msgid()
                    .to_str()
                    .expect("English message is UTF-8"),
            ),
            Self::InvalidInteger { .. } | Self::InsufficientArguments { .. } => {
                write!(output, "{}", self.diagnostic())
            }
        }
    }
}

impl std::error::Error for ExpandError {}

#[derive(Clone, Debug, Default)]
struct NamesState {
    generation: u64,
    value: Vec<u8>,
}
#[derive(Debug, Default)]
struct NamesCache(std::sync::Mutex<NamesState>);
impl Clone for NamesCache {
    fn clone(&self) -> Self {
        Self(std::sync::Mutex::new(
            self.0
                .lock()
                .unwrap_or_else(|error| error.into_inner())
                .clone(),
        ))
    }
}

#[derive(Clone, Debug)]
struct ShellStatusOrder {
    owner: Arc<[u8]>,
    declaration_position: usize,
}

/// A named shell assignment can reach a retained ancestor through any of
/// its descendants. Keep the owning table alive while its identity is a key.
#[derive(Clone)]
pub(crate) struct NamedShellStatus {
    revision: u64,
    owner: TableHistory,
    value: Variable,
    order: Option<Arc<ShellStatusOrder>>,
}

impl NamedShellStatus {
    pub(crate) fn capture(read: &VariableStore, revision: u64) -> Option<Self> {
        Some(Self {
            revision,
            owner: read.variables.database_history.clone()?,
            value: read.local_shell_status()?.clone(),
            order: read.variables.shell_status_order.clone(),
        })
    }

    pub(crate) fn identity(&self) -> usize {
        self.owner.identity()
    }

    fn apply(&self, bindings: &mut Arc<Bindings>) {
        let bindings = Arc::make_mut(bindings);
        bindings.insert(b".SHELLSTATUS", self.value.clone());
        bindings.shell_status_order.clone_from(&self.order);
    }
}

#[derive(Clone, Debug)]
struct Bindings {
    database_history: Option<crate::database::TableHistory>,
    values: std::collections::HashMap<Arc<[u8]>, Variable>,
    order: crate::variable_order::NameOrder,
    reserved_exports: Vec<Vec<u8>>,
    shell_status_order: Option<Arc<ShellStatusOrder>>,
    merged_file_bindings: bool,
    generation: u64,
    names_cache: OnceLock<Arc<NamesCache>>,
}
impl Default for Bindings {
    fn default() -> Self {
        Self::new(1024)
    }
}
impl Bindings {
    fn new(size: usize) -> Self {
        Self {
            database_history: None,
            values: std::collections::HashMap::new(),
            order: crate::variable_order::NameOrder::deferred(size, size < 1024),
            reserved_exports: Vec::new(),
            shell_status_order: None,
            merged_file_bindings: false,
            generation: 0,
            names_cache: OnceLock::new(),
        }
    }
    fn insert(&mut self, name: &[u8], variable: Variable) {
        if let Some(history) = &self.database_history {
            history.enter_after_lookup(name);
        }
        match self.values.entry(name.into()) {
            std::collections::hash_map::Entry::Occupied(mut entry) => {
                if entry.get().scope.variable_names
                    && let Some(cache) = self.names_cache.get_mut()
                {
                    Arc::make_mut(cache)
                        .0
                        .lock()
                        .unwrap_or_else(|error| error.into_inner())
                        .value = variable.value.clone();
                }
                entry.insert(variable);
            }
            std::collections::hash_map::Entry::Vacant(entry) => {
                if let Some(cache) = self.names_cache.get_mut() {
                    Arc::make_mut(cache);
                }
                self.generation += 1;
                self.order.insert_owned(entry.key().clone());
                entry.insert(variable);
            }
        }
    }
    fn remove(&mut self, name: &[u8]) -> Option<Variable> {
        if let Some(history) = &self.database_history {
            history.remove_after_lookup(name);
        }
        self.remove_stored(name)
    }
    fn remove_stored(&mut self, name: &[u8]) -> Option<Variable> {
        let value = self.values.remove(name);
        if value.is_some() {
            if let Some(cache) = self.names_cache.get_mut() {
                Arc::make_mut(cache);
            }
            self.generation += 1;
        }
        self.order.remove(name);
        value
    }
    fn transfer_command_value(bindings: &mut Arc<Self>, name: &[u8], value: Variable) -> bool {
        let Some(old) = bindings.get(name) else {
            return false;
        };
        if old.origin == Origin::Override
            || (old.value == value.value
                && old.origin == value.origin
                && old.flavor == value.flavor
                && !old.scope.append_outer)
        {
            return false;
        }
        // The destination retains its definition location and binding policy.
        let target = Arc::make_mut(bindings).get_mut(name).unwrap();
        target.value = value.value;
        target.origin = value.origin;
        target.flavor = value.flavor;
        target.scope.append_outer = false;
        true
    }

    fn cached_variable_names(&self) -> Option<Vec<u8>> {
        self.names_cache.get().map(|cache| {
            cache
                .0
                .lock()
                .unwrap_or_else(|error| error.into_inner())
                .value
                .clone()
        })
    }
    fn get_mut(&mut self, name: &[u8]) -> Option<&mut Variable> {
        self.values.get_mut(name)
    }
}
impl std::ops::Deref for Bindings {
    type Target = std::collections::HashMap<Arc<[u8]>, Variable>;
    fn deref(&self) -> &Self::Target {
        &self.values
    }
}

#[derive(Clone, Debug)]
enum StartingDirectory {
    Unconfigured,
    Pending,
    Selected(Arc<[u8]>),
}

/// The starting value for an already-expanded metadata append.
pub(crate) enum LiteralAppendBase<'a> {
    StoredGlobal,
    Visible(Option<&'a Variable>),
}

#[derive(Clone, Debug)]
pub struct VariableStore {
    variables: Arc<Bindings>,
    layers: VariableLayers,
    working_directory: StartingDirectory,
    original_shell: Option<Arc<[u8]>>,
    one_shell: bool,
    environment_override: bool,
    scoped: bool,
    file_locals: bool,
    double_colon_ordinal: usize,
    target_scope_revision: u64,
}

impl Default for VariableStore {
    fn default() -> Self {
        Self {
            variables: empty_bindings(1024),
            layers: VariableLayers::default(),
            working_directory: StartingDirectory::Unconfigured,
            original_shell: None,
            one_shell: false,
            environment_override: false,
            scoped: false,
            file_locals: false,
            double_colon_ordinal: 0,
            target_scope_revision: 0,
        }
    }
}

fn empty_bindings(size: usize) -> Arc<Bindings> {
    static GLOBAL: OnceLock<Arc<Bindings>> = OnceLock::new();
    static FILE: OnceLock<Arc<Bindings>> = OnceLock::new();
    static PATTERN: OnceLock<Arc<Bindings>> = OnceLock::new();
    let slot = match size {
        1024 => &GLOBAL,
        32 => &FILE,
        16 => &PATTERN,
        _ => unreachable!("scope size"),
    };
    slot.get_or_init(|| Arc::new(Bindings::new(size))).clone()
}

pub(crate) struct ReadAncestor<'a> {
    pub name: &'a [u8],
    pub variables: Option<&'a VariableStore>,
    pub declarations: Option<&'a TargetScope>,
}

#[derive(Clone, Debug)]
struct VariableLayer {
    file_locals: bool,
    variables: Arc<Bindings>,
    target: Option<Arc<[u8]>>,
    inherited: bool,
    global: bool,
    pattern: bool,
}

/// One name selected while assembling a child environment. A scoped refresh
/// replaces binding tables in place, preserving the selected layer index.
#[derive(Clone, Copy)]
pub struct EnvironmentBinding<'a> {
    name: &'a [u8],
    layer: usize,
}

/// Snapshots share the ordered layers until a binding or visibility changes.
/// The unscoped store needs no layer allocation.
#[derive(Clone, Debug, Default)]
struct VariableLayers(Option<Arc<Vec<VariableLayer>>>);

impl VariableLayers {
    fn new(layers: Vec<VariableLayer>) -> Self {
        Self((!layers.is_empty()).then(|| Arc::new(layers)))
    }

    fn make_mut(&mut self) -> &mut Vec<VariableLayer> {
        Arc::make_mut(self.0.get_or_insert_with(|| Arc::new(Vec::new())))
    }
}

impl std::ops::Deref for VariableLayers {
    type Target = [VariableLayer];

    fn deref(&self) -> &Self::Target {
        self.0.as_deref().map_or(&[], Vec::as_slice)
    }
}

/// Bindings attached to a target or pattern, independent of build rules.
/// Clones share immutable definitions; modifying a declaration uses copy on write.
#[derive(Clone, Debug)]
pub struct TargetScope {
    variables: Arc<Bindings>,
    pattern: bool,
    target: Option<Arc<[u8]>>,
    pub(crate) declaration_revision: u64,
}

impl Default for TargetScope {
    fn default() -> Self {
        Self {
            variables: empty_bindings(32),
            pattern: false,
            target: None,
            declaration_revision: 0,
        }
    }
}

/// One pattern declaration, prepared while reading and applied in specificity
/// and declaration order when a matching target is first considered.
#[derive(Clone, Debug)]
pub struct PatternVariable {
    name: Vec<u8>,
    value: Vec<u8>,
    assignment: Assignment,
    database_flavor: Flavor,
    origin: Origin,
    private: bool,
    export: Option<bool>,
    definition: Option<Arc<Location>>,
}

impl VariableStore {
    pub fn new() -> Self {
        Self::default()
    }

    pub(crate) fn enable_database_history(&mut self, history: crate::database::TableHistory) {
        Arc::make_mut(&mut self.variables).database_history = Some(history);
    }

    /// A real Make metadata lookup, recorded across the selected visible
    /// scopes. Plain `get` remains neutral for storage/diagnostic inspection.
    pub fn database_lookup(&self, name: &[u8]) -> Option<&Variable> {
        self.database_lookup_from(name).map(|(_, value)| value)
    }

    /// The post-definition target-priority check reads the caller's table.
    pub(crate) fn target_command_value(
        &self,
        name: &[u8],
    ) -> Result<Option<Variable>, ExpandError> {
        let selected = self.database_lookup(name);
        if selected.is_some_and(|variable| variable.scope.variable_names) {
            self.variable_names(true)?;
        }
        Ok(selected
            .filter(|variable| {
                matches!(
                    variable.origin,
                    Origin::CommandLine | Origin::EnvironmentOverride
                )
            })
            .cloned())
    }

    pub(crate) fn transfer_local_command_value(&mut self, name: &[u8], value: Variable) {
        Bindings::transfer_command_value(&mut self.variables, name, value);
    }

    pub fn database_stats(&self) -> Option<crate::database::HashStats> {
        self.variables
            .database_history
            .as_ref()
            .map(crate::database::TableHistory::stats)
    }

    fn database_definition_lookup(&self, name: &[u8]) {
        if let Some(history) = &self.variables.database_history {
            history.lookup(name);
        }
    }

    /// Prepare a logical lookup for an effect-free plan without publishing
    /// counters. The caller commits only if it selects the complete plan.
    fn plan_database_lookup(
        &self,
        name: &[u8],
        batch: &mut crate::database::LookupBatch,
    ) -> Option<()> {
        if self.variables.database_history.is_none()
            && self
                .layers
                .iter()
                .all(|layer| layer.variables.database_history.is_none())
        {
            return Some(());
        }
        let mut previous: Option<&crate::database::TableHistory> = None;
        for (index, values) in std::iter::once(&self.variables)
            .chain(self.layers.iter().map(|layer| &layer.variables))
            .enumerate()
        {
            if let Some(history) = &values.database_history {
                if previous.is_none_or(|old| !old.same_table(history)) {
                    batch.add(history, name, 1)?;
                }
                previous = Some(history);
            } else {
                previous = None;
            }
            let inherited = index != 0 && self.layers[index - 1].inherited;
            if values
                .values
                .get(name)
                .is_some_and(|value| !inherited || !value.scope.private.get())
            {
                break;
            }
        }
        Some(())
    }

    /// Count a logical Make lookup across the actual visible scope chain,
    /// including failed/private inherited matches. Internal Rust map probes are
    /// deliberately not observed here.
    pub fn record_database_lookup(&self, name: &[u8]) {
        self.database_lookup_from(name);
    }

    pub(crate) fn record_export_list_lookup(
        &self,
        name: &[u8],
        globals: &Self,
    ) -> Result<bool, ExpandError> {
        let selected = self.database_lookup(name);
        if selected.is_some_and(|variable| variable.scope.variable_names) {
            // An earlier name on the list may have created a global after
            // the caller's scope was captured.
            globals.variable_names(true)?;
        }
        Ok(selected.is_some())
    }

    fn database_lookup_from(&self, name: &[u8]) -> Option<(usize, &Variable)> {
        self.database_lookup_chain(name, 0, None)
    }

    fn database_append_outer(&self, name: &[u8], layer: usize) -> Option<(usize, &Variable)> {
        // Runtime locals and declarations can share a logical table. Continue
        // the append lookup without counting that table again at the boundary.
        self.database_lookup_chain(name, layer + 1, self.history_for_layer(layer))
    }

    fn database_lookup_chain<'a>(
        &'a self,
        name: &[u8],
        start: usize,
        mut previous: Option<&'a TableHistory>,
    ) -> Option<(usize, &'a Variable)> {
        for (index, variables) in std::iter::once(&self.variables)
            .chain(self.layers.iter().map(|layer| &layer.variables))
            .enumerate()
            .skip(start)
        {
            let inherited = index != 0 && self.layers[index - 1].inherited;
            if let Some(history) = &variables.database_history {
                if previous.is_none_or(|old| !old.same_table(history)) {
                    history.lookup(name);
                }
                previous = Some(history);
            } else {
                previous = None;
            }
            if let Some(value) = variables.values.get(name)
                && (!inherited || !value.scope.private.get())
            {
                return Some((index, value));
            }
        }
        None
    }

    fn registered_function_name(&self, name: &[u8]) {
        let globals = if self.scoped {
            self.layers
                .iter()
                .find(|layer| layer.global)
                .map(|layer| &layer.variables)
        } else {
            Some(&self.variables)
        };
        if let Some(history) = globals.and_then(|globals| globals.database_history.as_ref()) {
            history.registered_function_name(name);
        }
    }

    /// Invocation data, independent of the visible SHELL binding and eval.
    pub(crate) fn enable_oneshell(&mut self) {
        self.one_shell = true;
    }

    pub fn oneshell_enabled(&self) -> bool {
        self.one_shell
    }

    pub fn set_original_shell(&mut self, value: &[u8]) {
        self.original_shell = Some(value.into());
    }
    /// The Linux startup shell is installed after command-line effects. Imported
    /// or empty selected values become the default interpreter at file origin;
    /// their flavor, source identity and explicit export policy survive.
    pub fn initialize_shell_default(&mut self, default: &[u8]) -> Result<(), ExpandError> {
        if default.len() > MAX_OUTPUT {
            return Err(ExpandError::ExpansionLimit);
        }
        self.define_literal(b"SHELL", default, Origin::Default)?;
        let variable = Arc::make_mut(&mut self.variables)
            .get_mut(b"SHELL")
            .expect("shell initialized");
        if variable.value.is_empty()
            || matches!(
                variable.origin,
                Origin::Environment | Origin::EnvironmentOverride
            )
        {
            variable.value = default.to_vec();
            variable.origin = Origin::File;
        }
        Ok(())
    }

    pub fn original_shell(&self) -> Option<&[u8]> {
        self.original_shell.as_deref()
    }

    pub fn enable_variable_names(&mut self) -> Result<(), ExpandError> {
        self.define_literal(b".VARIABLES", b"", Origin::Default)?;
        let bindings = Arc::make_mut(&mut self.variables);
        bindings
            .get_mut(b".VARIABLES")
            .expect("builtin binding")
            .scope
            .variable_names = true;
        bindings.names_cache = OnceLock::new();
        Ok(())
    }

    fn variable_names(&self, refresh: bool) -> Result<Vec<u8>, ExpandError> {
        let bindings = if self.scoped {
            self.layers
                .iter()
                .find(|layer| layer.global)
                .map_or(&self.variables, |layer| &layer.variables)
        } else {
            &self.variables
        };
        let cache = bindings.names_cache.get_or_init(Arc::default);
        let mut state = cache.0.lock().unwrap_or_else(|error| error.into_inner());
        if refresh && state.generation != bindings.generation {
            let mut value = Vec::new();
            for name in bindings
                .order
                .names()
                .filter(|name| bindings.values.contains_key(*name))
            {
                if !value.is_empty() {
                    push(&mut value, b" ")?;
                }
                push(&mut value, name)?;
            }
            state.value = value;
            state.generation = bindings.generation;
        }
        Ok(state.value.clone())
    }

    pub(crate) fn conditional_value_nonempty(
        &self,
        variable: &Variable,
    ) -> Result<bool, ExpandError> {
        if variable.scope.variable_names {
            return Ok(!self.variable_names(true)?.is_empty());
        }
        Ok(!variable.raw_value().is_empty())
    }

    /// GNU normalizes flags in the current file set. An explicit binding in
    /// that file retains its priority; global and inherited sets stay outside
    /// this comparison. Preserve metadata when materializing that local value.
    pub(crate) fn define_runtime_metadata(
        &mut self,
        name: &[u8],
        value: &[u8],
        origin: Origin,
    ) -> Result<(), ExpandError> {
        let mark_makeflags = name == b"MAKEFLAGS";
        if self.file_locals
            && !self.variables.contains_key(name)
            && let Some((layer, old)) = self
                .layers
                .iter()
                .filter(|layer| !layer.global && !layer.inherited && !layer.pattern)
                .find_map(|layer| layer.variables.get(name).map(|old| (layer, old)))
        {
            if old.origin > origin {
                // The logical file table already owns this declaration even
                // though its value lives in a separate immutable Rust layer.
                // Priority rejection follows the attempted definition query.
                self.database_definition_lookup(name);
                if mark_makeflags {
                    old.scope.special_makeflags.set(true);
                }
                return Ok(());
            }
            let mut old = old.clone();
            if mark_makeflags {
                old.scope.flags_from_declaration = layer.target.is_some();
            }
            Arc::make_mut(&mut self.variables).insert(name, old);
        }
        self.define(name, value, Assignment::Recursive, origin)?;
        if mark_makeflags {
            let declared_append = self.variables.get(name).and_then(|binding| {
                self.declaration_for_flags(0, name, binding)
                    .map(|declared| declared.scope.append_outer)
            });
            if let Some(append) = declared_append {
                Arc::make_mut(&mut self.variables)
                    .get_mut(name)
                    .expect("runtime flag binding")
                    .scope
                    .append_outer = append;
            }
            self.variables
                .get(name)
                .expect("runtime flag binding")
                .scope
                .special_makeflags
                .set(true);
        }
        Ok(())
    }

    pub(crate) fn has_special_makeflags(&self, layer: usize) -> bool {
        self.bindings_at_layer(layer)
            .and_then(|set| set.get(b"MAKEFLAGS".as_slice()))
            .is_some_and(|binding| binding.scope.special_makeflags.get())
    }

    pub(crate) fn conditional_flag_binding(
        &self,
        canonical_flags_published: bool,
    ) -> ConditionalFlagBinding {
        let Some((layer, variable)) = self.lookup_from(b"MAKEFLAGS", 0) else {
            return if canonical_flags_published {
                ConditionalFlagBinding::Ordinary
            } else {
                ConditionalFlagBinding::Global
            };
        };
        if self.global_layer(layer)
            && (!canonical_flags_published || variable.scope.special_makeflags.get())
        {
            return ConditionalFlagBinding::Global;
        }
        if !variable.scope.special_makeflags.get() {
            return ConditionalFlagBinding::Ordinary;
        }
        let outer = layer > 0 && {
            let scope = &self.layers[layer - 1];
            scope.inherited || scope.file_locals
        };
        if outer {
            ConditionalFlagBinding::Outer(layer)
        } else {
            ConditionalFlagBinding::Current
        }
    }

    pub(crate) fn with_named_definition_table(
        &mut self,
        named_target: Option<&[u8]>,
        define: impl FnOnce(&mut Self) -> Result<(), ExpandError>,
    ) -> Result<(), ExpandError> {
        let Some(layer) = self.current_file_declarations(named_target) else {
            return define(self);
        };
        // Named declarations publish into the file's shared table. Its
        // inheritors can refresh it without replacing their automatic locals.
        let mut declarations = Self {
            variables: Arc::clone(&layer.variables),
            environment_override: self.environment_override,
            ..Self::default()
        };
        let result = define(&mut declarations);
        self.layers.make_mut()[0].variables = declarations.variables;
        result
    }

    pub(crate) fn qualify_global_target_flags(&mut self, private: bool, export: Option<bool>) {
        self.qualify_local_target_binding(b"MAKEFLAGS", private, export);
    }

    pub(crate) fn qualify_local_target_binding(
        &mut self,
        name: &[u8],
        private: bool,
        export: Option<bool>,
    ) {
        if let Some(binding) = Arc::make_mut(&mut self.variables).get_mut(name) {
            binding.scope.set_target_qualifiers(private, export);
        }
    }

    pub(crate) fn qualify_binding_at(
        &self,
        layer: usize,
        name: &[u8],
        private: bool,
        export: Option<bool>,
    ) {
        if let Some(binding) = self.bindings_at_layer(layer).and_then(|set| set.get(name)) {
            self.qualify_selected_binding(layer, name, binding, private, export);
        }
    }

    pub(crate) fn qualify_named_flags(
        &self,
        owner: ConditionalFlagBinding,
        private: bool,
        export: Option<bool>,
    ) {
        let name = b"MAKEFLAGS".as_slice();
        let selected = match owner {
            ConditionalFlagBinding::Current => self.lookup_from(name, 0),
            ConditionalFlagBinding::Outer(layer) => self
                .bindings_at_layer(layer)
                .and_then(|set| set.get(name))
                .map(|binding| (layer, binding)),
            _ => None,
        };
        if let Some((layer, binding)) = selected {
            binding.scope.set_target_qualifiers(private, export);
            if let Some(declared) = self.declaration_for_flags(layer, name, binding) {
                declared.scope.set_target_qualifiers(private, export);
            }
        }
    }

    fn qualify_selected_binding(
        &self,
        layer: usize,
        name: &[u8],
        binding: &Variable,
        private: bool,
        export: Option<bool>,
    ) {
        binding.scope.apply_assignment_qualifiers(private, export);
        if let Some(declared) = self.declaration_for_flags(layer, name, binding) {
            declared.scope.apply_assignment_qualifiers(private, export);
        }
    }

    fn declaration_for_flags(
        &self,
        layer: usize,
        name: &[u8],
        binding: &Variable,
    ) -> Option<&Variable> {
        self.declaration_layer_for_flags(layer, name, binding)
            .map(|(_, binding)| binding)
    }

    fn declaration_layer_for_flags(
        &self,
        layer: usize,
        name: &[u8],
        binding: &Variable,
    ) -> Option<(usize, &Variable)> {
        // A canonical flag value may replace a declaration in the same
        // logical file table. Hiding it must hide the stored declaration too.
        if !binding.scope.flags_from_declaration {
            return None;
        }
        self.layers
            .iter()
            .enumerate()
            .skip(layer)
            .take_while(|(_, scope)| !scope.file_locals)
            .find(|(_, scope)| scope.target.is_some())
            .and_then(|(index, scope)| scope.variables.get(name).map(|value| (index + 1, value)))
    }

    /// A canonical flag binding replaces its declaration in one logical file
    /// table. Continue an append outside that table, skipping its old storage.
    fn outer_append_start(&self, layer: usize, name: &[u8], binding: &Variable) -> Option<usize> {
        if !binding.scope.append_outer {
            return None;
        }
        self.declaration_layer_for_flags(layer, name, binding)
            .map_or(Some(layer), |(declaration, binding)| {
                binding.scope.append_outer.then_some(declaration)
            })
    }

    /// Only this file's automatic stem is part of its database entry.
    /// A prerequisite can initialize a branch before it has any automatic values.
    pub fn local_automatic_stem(&self) -> Option<&[u8]> {
        self.variables
            .get(b"*".as_slice())
            .filter(|binding| binding.origin() == Origin::Automatic)
            .map(Variable::raw_value)
    }

    /// Read the shell status owned by this table rather than an ancestor.
    pub fn local_shell_status(&self) -> Option<&Variable> {
        self.variables.get(b".SHELLSTATUS".as_slice())
    }

    /// Copy a shell completion without evaluating it or recording a new
    /// variable definition in the file's logical table history.
    pub fn retain_local_shell_status(&mut self, status: &Variable) {
        if self.local_shell_status() != Some(status) {
            Arc::make_mut(&mut self.variables).insert(b".SHELLSTATUS", status.clone());
        }
    }

    /// Retain per-file state that the recipe and prerequisites can inherit.
    /// A secondary expansion's automatic variables stay in its read context.
    pub fn retain_runtime_metadata(&mut self, expanded: &Self, retain_shell_status: bool) {
        for name in [b"MAKEFLAGS".as_slice(), b"MFLAGS"] {
            if let Some(value) = expanded.variables.get(name) {
                Arc::make_mut(&mut self.variables).insert(name, value.clone());
            }
        }
        if retain_shell_status && let Some(status) = expanded.local_shell_status() {
            self.retain_local_shell_status(status);
            if self.variables.shell_status_order.is_none()
                && let Some(order) = &expanded.variables.shell_status_order
            {
                Arc::make_mut(&mut self.variables).shell_status_order = Some(Arc::clone(order));
            }
        }
    }

    pub(crate) fn define_shell_status(&mut self, status: &[u8]) -> Result<(), ExpandError> {
        let first = self.local_shell_status().is_none();
        // A target read can inherit an automatic .SHELLSTATUS from a
        // suspended call or loop. Only this table can block its shell write.
        self.define_local_literal(b".SHELLSTATUS", status, Origin::Override)?;
        if first
            && self.local_shell_status().is_some()
            && self.file_locals
            && self.double_colon_ordinal == 0
            && let Some(layer) = self.layers.first()
            && let Some(owner) = &layer.target
            && let Some(declaration_position) = layer.variables.order.recorded_len()
        {
            // The declaration and runtime locals share one logical file table.
            // Keep the shell insertion ahead of declarations added by later eval.
            Arc::make_mut(&mut self.variables).shell_status_order =
                Some(Arc::new(ShellStatusOrder {
                    owner: Arc::clone(owner),
                    declaration_position,
                }));
        }
        Ok(())
    }

    pub(crate) fn merged_file_scope_name(&self) -> Option<&[u8]> {
        self.layers
            .first()
            .filter(|layer| {
                self.file_locals && !layer.inherited && layer.variables.merged_file_bindings
            })?
            .target
            .as_deref()
    }

    /// Preserve the occupied named slot when this file already declared status.
    pub(crate) fn declared_file_status_name(&self) -> Option<&[u8]> {
        if !self.file_locals
            || self.double_colon_ordinal != 0
            || self.local_shell_status().is_some()
        {
            return None;
        }
        self.layers
            .first()
            .filter(|layer| {
                !layer.inherited && layer.variables.contains_key(b".SHELLSTATUS".as_slice())
            })?
            .target
            .as_deref()
    }

    pub(crate) fn adopt_merged_file_bindings(&mut self, scope: &TargetScope) {
        let mut local = Bindings::new(32);
        local.database_history = scope.variables.database_history.clone();
        self.variables = Arc::new(local);
        self.layers.make_mut()[0].variables = Arc::clone(&scope.variables);
    }

    /// GNU's legacy switch variable excludes command overrides and retains
    /// recursive make-dollar quoting. File/CLI definitions keep their priority.
    pub fn update_mflags(
        &mut self,
        flags: &[u8],
        environment_override: bool,
    ) -> Result<(), ExpandError> {
        let (value, origin) = mflags_metadata(flags, environment_override);
        self.define_runtime_metadata(b"MFLAGS", &value, origin)
    }

    /// Preserve startup table occupancy independently of metadata surfaces that
    /// are not implemented yet. Reservations never define or advertise a value.
    pub fn reserve_environment_layout(&mut self, names: &[&[u8]], exported: bool) {
        let bindings = Arc::make_mut(&mut self.variables);
        for name in names {
            bindings.order.insert(name);
            if exported && !bindings.reserved_exports.iter().any(|old| old == name) {
                bindings.reserved_exports.push(name.to_vec());
            }
        }
    }

    pub(crate) fn apply_scoped_assignment_qualifiers(
        &self,
        name: &[u8],
        private: bool,
        export: Option<bool>,
    ) -> bool {
        let Some((index, variable)) = self.lookup_from(name, 0) else {
            return false;
        };
        if self.global_layer(index) {
            return false;
        }
        self.qualify_selected_binding(index, name, variable, private, export);
        true
    }

    pub(crate) fn activated_pattern_binding_scope(
        &self,
        name: &[u8],
    ) -> Option<(usize, TargetScope)> {
        let (index, _) = self.lookup_from(name, 0)?;
        let layer = self.layers.get(index.checked_sub(1)?)?;
        if !layer.pattern {
            return None;
        }
        let identity = layer.variables.database_history.as_ref()?.identity();
        Some((
            identity,
            TargetScope {
                variables: Arc::clone(&layer.variables),
                pattern: true,
                target: None,
                declaration_revision: 0,
            },
        ))
    }

    pub(crate) fn inherited_target_binding(&self, name: &[u8]) -> Option<(&[u8], &Variable)> {
        let (index, binding) = self.lookup_from(name, 0)?;
        let layer = self.layers.get(index.checked_sub(1)?)?;
        if !layer.inherited || layer.pattern || layer.file_locals || layer.global {
            return None;
        }
        Some((layer.target.as_deref()?, binding))
    }

    pub(crate) fn qualify_ancestor_or_pattern(
        &self,
        name: &[u8],
        private: bool,
        export: Option<bool>,
    ) -> bool {
        let Some((index, variable)) = self.lookup_from(name, 0) else {
            return false;
        };
        if index == 0 {
            return false;
        }
        let layer = &self.layers[index - 1];
        if layer.global || !(layer.inherited || layer.pattern) {
            return false;
        }
        variable.scope.set_target_qualifiers(private, export);
        true
    }

    /// GNU has not selected a base for relative abspath words during initial
    /// flag and argument expansion. Absolute words remain lexical operations.
    pub fn set_startup_directory_pending(&mut self) {
        self.working_directory = StartingDirectory::Pending;
    }

    /// Set GNU's logical starting directory, independently of CURDIR and later
    /// filesystem renames. This performs no filesystem access.
    pub fn set_working_directory(&mut self, directory: &[u8]) {
        self.working_directory = StartingDirectory::Selected(Arc::from(directory));
    }

    pub fn get(&self, name: &[u8]) -> Option<&Variable> {
        self.lookup_from(name, 0).map(|(_, value)| value)
    }

    pub(crate) fn has_local_binding(&self, name: &[u8]) -> bool {
        self.local_binding(name).is_some()
    }

    pub(crate) fn local_binding(&self, name: &[u8]) -> Option<&Variable> {
        self.lookup_from(name, 0)
            .filter(|(layer, _)| !self.global_layer(*layer))
            .map(|(_, variable)| variable)
    }

    pub fn remove(&mut self, name: &[u8]) -> Option<Variable> {
        Arc::make_mut(&mut self.variables).remove(name)
    }

    /// Unlike internal removal, an undefine directive observes origin priority
    /// and promotes an environment binding when -e makes it prevail.
    pub fn undefine(&mut self, name: &[u8], origin: Origin) -> bool {
        if !self.prepare_undefine(name, origin) {
            return false;
        }
        self.remove(name).is_some()
    }

    /// Probe the definition table before deciding whether the binding can be removed.
    pub(crate) fn prepare_undefine(&mut self, name: &[u8], origin: Origin) -> bool {
        self.database_definition_lookup(name);
        self.promote_environment(name, origin);
        self.get(name)
            .is_none_or(|variable| variable.origin <= origin)
            && self.variables.contains_key(name)
    }

    /// The root binding table in observable slot order, without evaluating any
    /// value, promoting origins, or mixing active lexical/target layers.
    pub fn database_definitions(&self) -> impl Iterator<Item = (&[u8], &Variable)> {
        self.variables
            .order
            .names()
            .filter_map(|name| self.variables.get(name).map(|value| (name, value)))
    }

    /// Finished file-local bindings in their actual logical table order.
    /// Automatic storage and an explicit declaration can be separate immutable
    /// Rust maps while sharing one GNU file table. Pattern and parent scopes
    /// remain distinct and are never flattened into this diagnostic view.
    pub fn database_file_definitions(&self) -> Vec<(&[u8], &Variable)> {
        self.database_file_definitions_with_scope(None)
    }

    pub fn database_file_definitions_with_scope<'a>(
        &'a self,
        scope: Option<&'a TargetScope>,
    ) -> Vec<(&'a [u8], &'a Variable)> {
        let Some(history) = &self.variables.database_history else {
            return self.database_definitions().collect();
        };
        let shares_history = |bindings: &Bindings| {
            bindings
                .database_history
                .as_ref()
                .is_some_and(|other| history.same_table(other))
        };
        let scope = scope.filter(|scope| shares_history(&scope.variables));
        history.ordered_items(|name| {
            std::iter::once(&self.variables)
                .chain(self.layers.iter().filter_map(|layer| {
                    if layer.inherited || layer.global || layer.pattern {
                        return None;
                    }
                    // A live declaration can adopt this table after the
                    // retained declaration layer was captured.
                    if let Some(scope) = scope.filter(|scope| layer.target == scope.target) {
                        return Some(&scope.variables);
                    }
                    shares_history(&layer.variables).then_some(&layer.variables)
                }))
                .find_map(|values| {
                    values
                        .values
                        .get_key_value(name)
                        .map(|(key, variable)| (key.as_ref(), variable))
                })
        })
    }

    /// Canonical runtime flags keep their declaration's printed assignment
    /// operator. This lookup never restores an outer append during expansion.
    pub fn database_outer_append(&self, name: &[u8], variable: &Variable) -> bool {
        if variable.scope.flags_from_declaration {
            let layer = std::iter::once(&self.variables)
                .chain(self.layers.iter().map(|layer| &layer.variables))
                .position(|values| {
                    values
                        .get(name)
                        .is_some_and(|selected| std::ptr::eq(selected, variable))
                });
            if let Some(declared) =
                layer.and_then(|layer| self.declaration_for_flags(layer, name, variable))
            {
                return declared.scope.append_outer;
            }
        }
        variable.scope.append_outer
    }

    /// The already-materialized backing value of the special root metadata
    /// binding. Reading a diagnostic must not refresh its membership generation
    /// or initialize a cache that no Make expansion has observed yet.
    pub(crate) fn database_cached_value(&self, variable: &Variable) -> Option<Vec<u8>> {
        if !variable.scope.variable_names {
            return None;
        }
        self.variables.cached_variable_names()
    }

    /// Visible definitions in physical storage order. Make's observable name,
    /// environment and database orders use their separate logical traversals.
    pub fn definitions(&self) -> impl Iterator<Item = (&[u8], &Variable)> {
        std::iter::once((0, &self.variables))
            .chain(
                self.layers
                    .iter()
                    .enumerate()
                    .map(|(index, layer)| (index + 1, &layer.variables)),
            )
            .flat_map(move |(index, variables)| {
                variables.iter().filter_map(move |(name, value)| {
                    self.lookup_from(name, 0)
                        .is_some_and(|(selected, _)| selected == index)
                        .then_some((name.as_ref(), value))
                })
            })
    }

    fn lookup_from(&self, name: &[u8], start: usize) -> Option<(usize, &Variable)> {
        self.lookup_from_visible(name, start, true)
    }

    fn lookup_from_visible(
        &self,
        name: &[u8],
        start: usize,
        local_private: bool,
    ) -> Option<(usize, &Variable)> {
        if start == 0
            && let Some(value) = self.variables.get(name)
            && (local_private || !value.scope.private.get())
        {
            return Some((0, value));
        }
        self.layers
            .iter()
            .enumerate()
            .skip(start.saturating_sub(1))
            .find_map(|(index, layer)| {
                let value = layer.variables.get(name)?;
                ((local_private && !layer.inherited) || !value.scope.private.get())
                    .then_some((index + 1, value))
            })
    }

    fn bindings_at_layer(&self, layer: usize) -> Option<&Bindings> {
        if layer == 0 {
            Some(&self.variables)
        } else {
            self.layers
                .get(layer - 1)
                .map(|layer| layer.variables.as_ref())
        }
    }

    fn history_for_layer(&self, layer: usize) -> Option<&TableHistory> {
        self.bindings_at_layer(layer)?.database_history.as_ref()
    }

    fn layer_for_binding_table(
        &self,
        name: &[u8],
        table: &TableHistory,
        previous_layer: usize,
    ) -> Option<usize> {
        let matches = |values: &Bindings| {
            values
                .database_history
                .as_ref()
                .is_some_and(|history| history.same_table(table))
                && values.get(name).is_some()
        };
        if self.bindings_at_layer(previous_layer).is_some_and(matches) {
            return Some(previous_layer);
        }
        std::iter::once(&self.variables)
            .chain(self.layers.iter().map(|layer| &layer.variables))
            .map(Arc::as_ref)
            .position(matches)
    }

    /// GNU promotes imported environment origins on a conflicting global
    /// assignment, not when importing the environment or reading a variable.
    pub fn set_environment_override(&mut self, enabled: bool) {
        self.environment_override = enabled;
    }

    fn promote_environment(&mut self, name: &[u8], origin: Origin) {
        if self.environment_override
            && origin != Origin::Environment
            && self
                .variables
                .get(name)
                .is_some_and(|variable| variable.origin == Origin::Environment)
        {
            Arc::make_mut(&mut self.variables)
                .get_mut(name)
                .unwrap()
                .origin = Origin::EnvironmentOverride;
        }
    }

    /// Qualifiers can change metadata without replacing a binding's value.
    pub fn set_private(&mut self, name: &[u8], private: bool) {
        if let Some(variable) = Arc::make_mut(&mut self.variables).get_mut(name) {
            variable.scope.private.set(private);
        }
    }

    /// Keep explicit global directives coherent with metadata aliased by a
    /// suppressed target conditional assignment.
    pub fn set_export_policy(&mut self, name: &[u8], export: Option<bool>) {
        if let Some(variable) = Arc::make_mut(&mut self.variables).get_mut(name) {
            variable.scope.export.set(export);
            variable.scope.export_default_reset = export.is_none();
            if export.is_none() {
                variable.scope.export_if_set = false;
            }
        }
    }

    /// Startup policy for MAKEFILES: export once assigned, unless a later
    /// explicit policy changes it. Undefine destroys this binding's policy.
    pub fn set_export_if_set(&mut self, name: &[u8]) {
        if let Some(variable) = Arc::make_mut(&mut self.variables).get_mut(name) {
            variable.scope.export.set(None);
            variable.scope.export_if_set = true;
        }
    }

    /// Enter a target with its matching scopes in low-to-high precedence order.
    /// Ancestor layers stay separate: a private child definition can expose an
    /// earlier ancestor again when entering the grandchild.
    pub fn with_target_scopes(&self, scopes: &[&TargetScope]) -> Self {
        let mut layers = Vec::with_capacity(scopes.len() + self.layers.len() + 1);
        for scope in scopes.iter().rev() {
            // An explicit owner can receive its first declaration during eval.
            // Keep its slot without allocating an empty binding table.
            if scope.target.is_some() || !scope.variables.is_empty() {
                layers.push(VariableLayer {
                    file_locals: false,
                    variables: Arc::clone(&scope.variables),
                    target: scope.target.clone(),
                    inherited: false,
                    global: false,
                    pattern: scope.pattern,
                });
            }
        }
        self.push_inherited_layers(&mut layers);
        let mut local_variables = if self.file_locals
            && self.variables.is_empty()
            && self.variables.database_history.is_none()
        {
            Arc::clone(&self.variables)
        } else {
            empty_bindings(32)
        };
        if self.variables.database_history.is_some() && local_variables.database_history.is_none() {
            let explicit = scopes
                .last()
                .filter(|scope| !scope.pattern)
                .and_then(|scope| scope.variables.database_history.clone());
            Arc::make_mut(&mut local_variables).database_history =
                Some(explicit.unwrap_or_else(|| {
                    crate::database::TableHistory::new(crate::database::HashKind::Variable, 32)
                }));
        }
        Self {
            // Empty local maps can share storage. Definitions use Arc::make_mut
            // so writes in one target still leave parents and siblings intact.
            variables: local_variables,
            layers: VariableLayers::new(layers),
            working_directory: self.working_directory.clone(),
            original_shell: self.original_shell.clone(),
            one_shell: self.one_shell,
            environment_override: false,
            scoped: true,
            file_locals: true,
            double_colon_ordinal: 0,
            target_scope_revision: self.target_scope_revision,
        }
    }

    /// Enter a later double-colon branch. Its automatic locals are independent,
    /// while the first branch remains a visible sibling scope, not an ancestor.
    pub fn fresh_double_colon_scope(&self, ordinal: usize) -> Self {
        debug_assert!(ordinal > 0);
        let mut variables = empty_bindings(32);
        if self.variables.database_history.is_some() {
            Arc::make_mut(&mut variables).database_history = Some(
                crate::database::TableHistory::new(crate::database::HashKind::Variable, 32),
            );
        }
        let mut layers = Vec::with_capacity(self.layers.len() + 1);
        layers.push(VariableLayer {
            file_locals: self.file_locals,
            variables: Arc::clone(&self.variables),
            target: None,
            inherited: false,
            global: false,
            pattern: false,
        });
        layers.extend(self.layers.iter().cloned());
        Self {
            variables,
            layers: VariableLayers::new(layers),
            working_directory: self.working_directory.clone(),
            original_shell: self.original_shell.clone(),
            one_shell: self.one_shell,
            environment_override: self.environment_override,
            scoped: true,
            file_locals: true,
            double_colon_ordinal: ordinal,
            target_scope_revision: self.target_scope_revision,
        }
    }

    /// Refresh inherited references to the same logical double-colon head table.
    pub fn refresh_double_colon_head_locals(&mut self, head: &Self) {
        let Some(history) = head.variables.database_history.as_ref() else {
            return;
        };
        if let Some(index) = self.layers.iter().position(|layer| {
            layer.file_locals
                && !Arc::ptr_eq(&layer.variables, &head.variables)
                && layer
                    .variables
                    .database_history
                    .as_ref()
                    .is_some_and(|table| table.same_table(history))
        }) {
            self.layers.make_mut()[index].variables = Arc::clone(&head.variables);
        }
    }

    /// A file rename can merge explicit bindings after its pattern scope was
    /// activated. Replace only that explicit layer, without replaying effects.
    pub fn refresh_target_scope(&mut self, scope: &TargetScope) {
        if let Some(index) = self
            .layers
            .iter()
            .position(|layer| !layer.inherited && layer.target.is_some())
        {
            let layer = &self.layers[index];
            if !Arc::ptr_eq(&layer.variables, &scope.variables) || layer.target != scope.target {
                let layer = &mut self.layers.make_mut()[index];
                layer.variables = Arc::clone(&scope.variables);
                layer.target.clone_from(&scope.target);
            }
        } else if !scope.variables.is_empty() {
            self.layers.make_mut().insert(
                0,
                VariableLayer {
                    file_locals: false,
                    variables: Arc::clone(&scope.variables),
                    target: scope.target.clone(),
                    inherited: false,
                    global: false,
                    pattern: false,
                },
            );
        }
    }

    /// Keep a retained file table under a new name. The automatic values
    /// were captured with the original spelling and stay with the table.
    pub fn rename_retained_file_scope(
        &mut self,
        from: &[u8],
        to: &[u8],
        scope: Option<&TargetScope>,
    ) {
        let Some(previous) = self
            .current_file_declarations(Some(from))
            .and_then(|layer| layer.target.as_ref())
        else {
            return;
        };
        let owner = scope
            .and_then(|scope| scope.target.clone())
            .unwrap_or_else(|| Arc::from(to));
        if self
            .variables
            .shell_status_order
            .as_ref()
            .is_some_and(|status| Arc::ptr_eq(&status.owner, previous))
        {
            let status = Arc::make_mut(&mut self.variables)
                .shell_status_order
                .as_mut()
                .expect("recorded status order");
            Arc::make_mut(status).owner = Arc::clone(&owner);
        }
        let declarations = &mut self.layers.make_mut()[0];
        declarations.target = Some(owner);
        if let Some(scope) = scope {
            declarations.variables = Arc::clone(&scope.variables);
        }
    }

    /// A target declared inside a global call or loop sees those lexical
    /// bindings behind its own table, before the permanent global table.
    pub(crate) fn add_declaration_lexical(&mut self, lexical: &DeclarationLexical) {
        let mut layers = lexical
            .0
            .iter()
            .rev()
            .filter(|bindings| !bindings.is_empty())
            .map(|bindings| VariableLayer {
                file_locals: false,
                variables: Arc::clone(bindings),
                target: None,
                inherited: true,
                global: false,
                pattern: false,
            })
            .peekable();
        if layers.peek().is_some() {
            self.layers.make_mut().splice(0..0, layers);
        }
    }

    /// Rebase a saved traversal context after an activation changed global
    /// metadata. Explicit scope snapshots remain independent of global changes.
    pub fn refresh_globals(&mut self, globals: &VariableStore) {
        self.one_shell |= globals.one_shell;
        if !self.scoped {
            if !Arc::ptr_eq(&self.variables, &globals.variables) {
                self.variables = Arc::clone(&globals.variables);
            }
            return;
        }
        // The root is the only layer that represents the global table.
        if let Some(index) = self.layers.iter().position(|layer| layer.global) {
            if !Arc::ptr_eq(&self.layers[index].variables, &globals.variables) {
                self.layers.make_mut()[index].variables = Arc::clone(&globals.variables);
            }
        } else if !globals.variables.is_empty() {
            self.layers.make_mut().push(VariableLayer {
                file_locals: false,
                variables: Arc::clone(&globals.variables),
                target: None,
                inherited: true,
                global: true,
                pattern: false,
            });
        }
    }

    /// Rebase only declared target layers after an eval changes their source
    /// tables. Pattern activation and automatic values stay owned by the file.
    pub(crate) fn refresh_declared_scopes<'a>(
        &mut self,
        revision: u64,
        scope: impl Fn(&[u8], Option<usize>) -> Option<&'a TargetScope>,
        pattern_scope: impl Fn(usize) -> Option<&'a TargetScope>,
        statuses: &std::collections::HashMap<usize, NamedShellStatus>,
    ) {
        if self.target_scope_revision == revision {
            return;
        }
        // Refresh only older copies of the same file table. A subsequent
        // local shell or an unrelated declaration must not replay this write.
        let changed_status = |bindings: &Bindings| {
            if statuses.is_empty() {
                return None;
            }
            let owner = bindings.database_history.as_ref()?;
            let status = statuses.get(&owner.identity())?;
            (status.revision > self.target_scope_revision
                && bindings.get(b".SHELLSTATUS".as_slice()) != Some(&status.value))
            .then_some(status)
        };
        if self.file_locals
            && let Some(status) = changed_status(&self.variables)
        {
            status.apply(&mut self.variables);
        }
        for index in 0..self.layers.len() {
            let layer = &self.layers[index];
            if layer.file_locals {
                if let Some(status) = changed_status(&layer.variables) {
                    status.apply(&mut self.layers.make_mut()[index].variables);
                }
                continue;
            }
            let identity = || {
                layer
                    .variables
                    .database_history
                    .as_ref()
                    .map(TableHistory::identity)
            };
            let replacement = if let Some(name) = layer.target.as_deref() {
                scope(name, identity())
            } else if layer.pattern {
                identity().and_then(&pattern_scope)
            } else {
                None
            };
            if let Some(scope) = replacement
                && !Arc::ptr_eq(&layer.variables, &scope.variables)
            {
                self.layers.make_mut()[index].variables = Arc::clone(&scope.variables);
            }
        }
        self.target_scope_revision = revision;
    }

    fn append_declarations(&self, layer: usize) -> Option<&Bindings> {
        if layer == 0 {
            // Before a file is selected, an eager read uses its declaration
            // table directly. A selected file keeps runtime locals here.
            return (self.scoped && !self.file_locals).then_some(&self.variables);
        }
        let layer = self.layers.get(layer - 1)?;
        // An activated pattern table can also receive a replacement from
        // a named conditional while an outer append body is expanding.
        (layer.target.is_some() || layer.pattern).then_some(&layer.variables)
    }

    // A pending append keeps its original place in the chain. An outer
    // body may have replaced the declaration in that exact table.
    fn refreshed_append_binding(
        &self,
        name: &[u8],
        layer: usize,
        revision: u64,
    ) -> Option<&Variable> {
        if self.target_scope_revision == revision {
            return None;
        }
        self.append_declarations(layer)?.get(name)
    }

    /// Refresh an initialized file's ancestors while preserving its locals
    /// and already activated pattern bindings.
    pub fn replace_parent_scope(&mut self, parent: &Self) {
        let mut layers: Vec<_> = self
            .layers
            .iter()
            .take_while(|layer| !layer.inherited)
            .cloned()
            .collect();
        parent.push_inherited_layers(&mut layers);
        self.layers = VariableLayers::new(layers);
    }

    fn push_inherited_layers(&self, layers: &mut Vec<VariableLayer>) {
        self.push_inherited_bindings(layers);
        layers.extend(self.layers.iter().cloned().map(|mut layer| {
            layer.inherited = true;
            layer
        }));
    }

    fn push_inherited_bindings(&self, layers: &mut Vec<VariableLayer>) {
        if !self.variables.is_empty() || self.variables.database_history.is_some() {
            layers.push(VariableLayer {
                file_locals: self.file_locals,
                variables: Arc::clone(&self.variables),
                target: None,
                inherited: true,
                global: !self.scoped,
                pattern: false,
            });
        }
    }

    pub(crate) fn is_file_read_context(&self, target: &[u8]) -> bool {
        self.current_file_declarations(Some(target)).is_some()
    }

    pub(crate) fn is_file_read_parent(
        &self,
        parent: crate::diagnostic::ScopeParent<&[u8]>,
    ) -> bool {
        let ordinal = parent.branch.unwrap_or(0);
        if ordinal == 0 {
            return self.is_file_read_context(parent.target);
        }
        // A later branch's first layer holds the head's locals. Its explicit
        // declarations follow that layer, with the same file name.
        self.double_colon_ordinal == ordinal
            && self.layers.get(1).is_some_and(|layer| {
                !layer.inherited && layer.target.as_deref() == Some(parent.target)
            })
    }

    /// A completed file keeps its locals and activated patterns. Only the
    /// inherited chain is assembled from the files now reached through it.
    pub(crate) fn replace_file_read_ancestors<'a>(
        &mut self,
        ancestors: impl IntoIterator<Item = ReadAncestor<'a>>,
        globals: &Self,
    ) {
        let mut layers: Vec<_> = self
            .layers
            .iter()
            .take_while(|layer| !layer.inherited)
            .cloned()
            .collect();
        for ReadAncestor {
            name,
            variables,
            declarations,
        } in ancestors
        {
            if let Some(variables) = variables {
                variables.push_inherited_bindings(&mut layers);
                layers.extend(
                    variables
                        .layers
                        .iter()
                        .take_while(|layer| !layer.inherited)
                        .map(|layer| {
                            let mut layer = layer.clone();
                            layer.inherited = true;
                            if layer.target.as_deref() == Some(name)
                                && let Some(scope) = declarations
                            {
                                layer.variables = Arc::clone(&scope.variables);
                            }
                            layer
                        }),
                );
            } else {
                layers.push(VariableLayer {
                    file_locals: false,
                    variables: declarations
                        .map_or_else(|| empty_bindings(32), |scope| Arc::clone(&scope.variables)),
                    target: Some(Arc::from(name)),
                    inherited: true,
                    global: false,
                    pattern: false,
                });
            }
        }
        globals.push_inherited_bindings(&mut layers);
        self.layers = VariableLayers::new(layers);
    }

    fn current_file_declarations(&self, target: Option<&[u8]>) -> Option<&VariableLayer> {
        let target = target?;
        self.layers.first().filter(|layer| {
            self.file_locals && !layer.inherited && layer.target.as_deref() == Some(target)
        })
    }

    fn undeclared_own_file_history(&self, target: &[u8]) -> Option<&crate::database::TableHistory> {
        let declarations = self.current_file_declarations(Some(target))?;
        if self.double_colon_ordinal != 0
            || !declarations.variables.is_empty()
            || declarations.variables.database_history.is_some()
        {
            return None;
        }
        self.variables.database_history.as_ref()
    }

    /// Read an eager declaration in the already active file context while
    /// keeping the explicit binding table separate from automatic locals.
    pub(crate) fn active_target_read(&self, target: &[u8], declaration: &Self) -> Option<Self> {
        self.current_file_declarations(Some(target))?;
        let mut read = self.clone();
        read.replace_target_read_declarations(declaration);
        Some(read)
    }

    pub(crate) fn is_later_double_colon_branch(&self) -> bool {
        self.double_colon_ordinal != 0
    }

    pub(crate) fn file_locals_identity(&self) -> Option<usize> {
        if !self.file_locals {
            return None;
        }
        self.variables
            .database_history
            .as_ref()
            .map(TableHistory::identity)
    }

    pub(crate) fn file_read_table_identity(&self) -> Option<usize> {
        self.layers
            .first()
            .filter(|layer| self.file_locals && !layer.inherited)?
            .variables
            .database_history
            .as_ref()
            .map(TableHistory::identity)
    }

    pub(crate) fn active_detached_target_read(&self, declaration: &Self) -> Option<Self> {
        let identity = declaration.variables.database_history.as_ref()?.identity();
        if self.file_read_table_identity() != Some(identity) {
            return None;
        }
        let mut read = self.clone();
        read.replace_target_read_declarations(declaration);
        Some(read)
    }

    pub(crate) fn local_binding_slot(&self, name: &[u8]) -> Option<(&Arc<[u8]>, &Variable)> {
        self.variables.values.get_key_value(name)
    }

    pub(crate) fn replace_target_read_declarations(&mut self, declaration: &Self) {
        if !Arc::ptr_eq(&self.layers[0].variables, &declaration.variables) {
            self.layers.make_mut()[0].variables = Arc::clone(&declaration.variables);
        }
    }

    pub(crate) fn retain_target_read_declarations(&mut self, read: &Self) {
        self.variables = Arc::clone(&read.layers[0].variables);
    }

    pub(crate) fn same_file_locals(&self, other: &Self) -> bool {
        Arc::ptr_eq(&self.variables, &other.variables)
    }

    /// The search and execution views share one table. An explicit declaration
    /// already owns its named slots. Otherwise the temporary search table wins.
    pub fn share_search_history(&mut self, read: &mut Self) {
        if let Some(layer) = self.layers.first()
            && layer.target.is_some()
            && let Some(history) = &layer.variables.database_history
        {
            if let Some(search) = read.variables.database_history.as_ref() {
                if search.same_table(history) {
                    return;
                }
                // The selected intermediate merges its temporary search slots
                // into the declared file table in the source table's order.
                for name in search.ordered_items(|name| Some(name.to_vec())) {
                    if !history.enter(&name) && layer.variables.contains_key(name.as_slice()) {
                        // A declaration already owns this slot. Discard only
                        // the temporary value so it cannot hide the declaration.
                        Arc::make_mut(&mut read.variables).remove_stored(&name);
                    }
                }
            }
            Arc::make_mut(&mut read.variables).database_history = Some(history.clone());
        } else {
            Arc::make_mut(&mut self.variables).database_history =
                read.variables.database_history.clone();
        }
    }

    /// Preserve only this file's local table when its ancestor scopes change.
    pub fn retain_file_locals(&mut self, read: Self) {
        self.variables = read.variables;
    }

    pub(crate) fn file_scope_history(
        &self,
        target: &[u8],
    ) -> Option<crate::database::TableHistory> {
        let index = self
            .layers
            .iter()
            .position(|layer| layer.target.as_deref() == Some(target))?;
        let locals = if index == 0 {
            &self.variables
        } else {
            let layer = &self.layers[index - 1];
            if !layer.file_locals {
                return None;
            }
            &layer.variables
        };
        locals.database_history.clone()
    }

    /// Environment binding selection treats pattern layers as inherited even
    /// on the matching target. References inside a selected value still expand
    /// in the complete target context; use expand_environment_variable_with.
    pub fn for_environment(&self) -> Self {
        let mut environment = self.clone();
        for index in 0..environment.layers.len() {
            let layer = &environment.layers[index];
            if layer.pattern && !layer.inherited {
                environment.layers.make_mut()[index].inherited = true;
            }
        }
        environment
    }

    /// Select a name in the environment view before expanding any exports.
    pub fn select_environment_binding<'a>(&self, name: &'a [u8]) -> Option<EnvironmentBinding<'a>> {
        self.lookup_from(name, 0)
            .map(|(layer, _)| EnvironmentBinding { name, layer })
    }

    /// Fetch the live binding from the selected layer after a scoped refresh.
    pub fn environment_binding(&self, selection: EnvironmentBinding<'_>) -> Option<&Variable> {
        self.bindings_at_layer(selection.layer)?.get(selection.name)
    }

    fn global_layer(&self, layer: usize) -> bool {
        if layer == 0 {
            !self.scoped
        } else {
            self.layers[layer - 1].global
        }
    }

    /// Environment construction has its own ordered table. Non-global scopes
    /// reserve a name even when it is not exported, while globals only reserve
    /// eligible exports. Keep this independent from lookup and .VARIABLES order.
    pub fn environment_order(
        &self,
        exported: impl FnMut(&[u8], &Variable) -> bool,
    ) -> Vec<Vec<u8>> {
        self.environment_order_with_lexical(&[], exported)
    }

    fn environment_order_with_lexical(
        &self,
        lexical: &[LocalFrame],
        mut exported: impl FnMut(&[u8], &Variable) -> bool,
    ) -> Vec<Vec<u8>> {
        use crate::variable_order::NameOrder;
        let mut sources = vec![(&*self.variables, !self.scoped, self.file_locals, false)];
        sources.extend(self.layers.iter().map(|layer| {
            (
                &*layer.variables,
                layer.global,
                layer.file_locals,
                layer.pattern,
            )
        }));
        let mut table = NameOrder::new(1024, false);
        let local_private = lexical.is_empty();
        for (index, frame) in lexical.iter().enumerate().rev() {
            frame.for_each_environment_name(|name| {
                if table.contains(name) {
                    return;
                }
                let Some(variable) = frame.environment_binding(name, index + 1 == lexical.len())
                else {
                    return;
                };
                if variable.export_policy().is_none() {
                    // Resolve outer policy before expanding any environment value.
                    let policy = lexical[..index]
                        .iter()
                        .rev()
                        .filter_map(|scope| scope.environment_binding(name, false))
                        .find_map(Variable::export_policy)
                        .or_else(|| {
                            self.export_policy_for(name, false, || {
                                variable.origin != Origin::Default
                            })
                        });
                    variable.scope.export.resolve(policy);
                }
                table.insert(name);
            });
        }
        let mut index = 0;
        while index < sources.len() {
            let (bindings, global, locals, _) = sources[index];
            let paired = locals
                && sources
                    .get(index + 1)
                    .is_some_and(|(explicit, global, locals, pattern)| {
                        !explicit.is_empty() && !global && !locals && !pattern
                    });
            let merged = paired.then(|| {
                let declarations = &sources[index + 1].0.order;
                if let Some(status) = &bindings.shell_status_order
                    && bindings.contains_key(b".SHELLSTATUS".as_slice())
                    && self.layers[index]
                        .target
                        .as_ref()
                        .is_some_and(|target| Arc::ptr_eq(target, &status.owner))
                    && let Some(order) = declarations.merge_at_first_insert(
                        &bindings.order,
                        status.declaration_position,
                        b".SHELLSTATUS",
                    )
                {
                    return order;
                }
                let mut order = declarations.clone();
                bindings.order.replay_into(&mut order);
                order
            });
            let order = merged.as_ref().unwrap_or(&bindings.order);
            for name in order.names() {
                if global
                    && bindings
                        .reserved_exports
                        .iter()
                        .any(|reserved| reserved == name)
                    && self.lookup_from_visible(name, 0, local_private).is_none()
                {
                    table.insert(name);
                    continue;
                }
                let Some((selected, variable)) = self.lookup_from_visible(name, 0, local_private)
                else {
                    continue;
                };
                if (selected == index || (paired && selected == index + 1))
                    && (!global
                        || ((local_private || !table.contains(name)) && exported(name, variable)))
                {
                    table.insert(name);
                }
            }
            index += 1 + usize::from(paired);
        }
        table.names().map(<[u8]>::to_vec).collect()
    }

    /// An unspecified local policy inherits the closest visible explicit one,
    /// even when a different binding supplies the variable's value.
    pub fn export_policy(&self, name: &[u8]) -> Option<bool> {
        self.export_policy_for(name, true, || {
            self.get(name)
                .is_some_and(|selected| selected.origin != Origin::Default)
        })
    }

    fn export_policy_for(
        &self,
        name: &[u8],
        local_private: bool,
        if_set: impl Fn() -> bool,
    ) -> Option<bool> {
        self.export_policy_from(name, 0, local_private, if_set)
    }

    fn export_policy_from(
        &self,
        name: &[u8],
        mut start: usize,
        local_private: bool,
        if_set: impl Fn() -> bool,
    ) -> Option<bool> {
        while let Some((index, value)) = self.lookup_from_visible(name, start, local_private) {
            if let Some(policy) = value
                .scope
                .export
                .get()
                .or_else(|| value.scope.export_if_set.then(&if_set))
            {
                return Some(policy);
            }
            start = index + 1;
        }
        None
    }

    /// Resolve inherited policy during actual child-environment preparation.
    /// GNU remembers the answer on that binding, even if an outer declaration's
    /// metadata changes when another target initializes later.
    pub fn resolve_export_policy(&self, name: &[u8]) -> Option<bool> {
        self.resolve_export_policy_visible(name, true)
    }

    fn resolve_export_policy_visible(&self, name: &[u8], local_private: bool) -> Option<bool> {
        let (layer, variable) = self.lookup_from_visible(name, 0, local_private)?;
        self.resolve_selected_export_policy(name, layer, variable, local_private)
    }

    fn resolve_selected_export_policy(
        &self,
        name: &[u8],
        layer: usize,
        variable: &Variable,
        local_private: bool,
    ) -> Option<bool> {
        let if_set = || variable.origin != Origin::Default;
        let policy = variable
            .scope
            .export
            .get()
            .or_else(|| variable.scope.export_if_set.then(if_set))
            .or_else(|| self.export_policy_from(name, layer + 1, local_private, if_set));
        if variable.scope.export_if_set && variable.scope.export.get().is_none() {
            policy
        } else {
            variable.scope.export.resolve(policy)
        }
    }

    /// Define an already-expanded name. Conditional assignment skips an existing
    /// definition, but immediate RHS evaluation precedes origin precedence checks.
    /// This pure convenience form rejects output; runtime callers use define_with.
    pub fn define(
        &mut self,
        name: &[u8],
        value: &[u8],
        assignment: Assignment,
        origin: Origin,
    ) -> Result<(), ExpandError> {
        self.define_with(
            name,
            value,
            assignment,
            origin,
            None,
            ExpansionContext::pure(),
        )
    }

    /// Define a file binding, keeping its source separate from the caller's
    /// immediate evaluation context (notably a multiline define's endef).
    pub fn define_at(
        &mut self,
        name: &[u8],
        value: &[u8],
        assignment: Assignment,
        origin: Origin,
        location: &Location,
    ) -> Result<(), ExpandError> {
        self.define_with(
            name,
            value,
            assignment,
            origin,
            Some(location),
            ExpansionContext::pure(),
        )
    }

    /// Define with explicit definition provenance and immediate evaluation effects.
    pub fn define_with(
        &mut self,
        name: &[u8],
        value: &[u8],
        assignment: Assignment,
        origin: Origin,
        definition: Option<&Location>,
        context: ExpansionContext<'_>,
    ) -> Result<(), ExpandError> {
        self.define_with_using(
            name,
            value,
            assignment,
            origin,
            definition,
            context,
            None,
            DefinitionLookup::Visible(None),
            |store, bytes, shell, context| {
                if shell {
                    store.shell_with(bytes, context)
                } else {
                    store.expand_mut_with(bytes, context)
                }
            },
        )
    }

    /// Appending to GNU's special global flag variable discards its encoded
    /// command-variable suffix; canonicalization reconstructs that suffix.
    pub(crate) fn strip_makeflags_assignments(&mut self, origin: Origin) {
        if let Some(variable) = self.variables.get(b"MAKEFLAGS".as_slice()) {
            let priority = if self.environment_override && variable.origin == Origin::Environment {
                Origin::EnvironmentOverride
            } else {
                variable.origin
            };
            if priority > origin {
                return;
            }
            if let Some(boundary) = variable.value.windows(4).position(|part| part == b" -- ") {
                Arc::make_mut(&mut self.variables)
                    .get_mut(b"MAKEFLAGS".as_slice())
                    .expect("existing binding")
                    .value
                    .truncate(boundary);
            }
        }
    }

    /// Select a visible per-file or declaration append base independently of
    /// the global destination's origin. Its command suffix is rebuilt later.
    pub(crate) fn scoped_append(
        &self,
        name: &[u8],
        strip_flags: bool,
        during_target_read: bool,
    ) -> Option<(usize, Variable)> {
        let (index, value) = self.lookup_from(name, 0)?;
        if (!self.file_locals && !during_target_read) || self.global_layer(index) {
            return None;
        }
        Some((index, Self::scoped_append_snapshot(value, strip_flags)))
    }

    pub(crate) fn scoped_append_at(
        &self,
        layer: usize,
        name: &[u8],
        strip_flags: bool,
    ) -> Option<Variable> {
        let value = self.bindings_at_layer(layer)?.get(name)?;
        Some(Self::scoped_append_snapshot(value, strip_flags))
    }

    pub(crate) fn scoped_append_snapshot(value: &Variable, strip_flags: bool) -> Variable {
        let mut value = value.clone();
        if strip_flags
            && let Some(boundary) = value.value.windows(4).position(|part| part == b" -- ")
        {
            value.value.truncate(boundary);
        }
        value
    }

    #[allow(clippy::too_many_arguments)]
    pub(crate) fn define_with_using(
        &mut self,
        name: &[u8],
        value: &[u8],
        assignment: Assignment,
        origin: Origin,
        definition: Option<&Location>,
        mut context: ExpansionContext<'_>,
        append_base: Option<&std::cell::RefCell<Variable>>,
        lookup: DefinitionLookup<'_>,
        mut expand: impl FnMut(
            &mut VariableStore,
            &[u8],
            bool,
            ExpansionContext<'_>,
        ) -> Result<Vec<u8>, ExpandError>,
    ) -> Result<(), ExpandError> {
        if name.is_empty() {
            return Err(ExpandError::EmptyVariableName);
        }
        let (lookup_scope, use_stored_append_base) = match lookup {
            DefinitionLookup::Visible(scope) => (scope, true),
            DefinitionLookup::HiddenGlobalAppend(scope) => (Some(scope), false),
            DefinitionLookup::LexicalAppend => (None, false),
            DefinitionLookup::Target => (None, true),
        };
        if assignment == Assignment::Append && matches!(lookup, DefinitionLookup::Target) {
            // The previous definition of a target append is selected in its
            // own table. Inheritance is resolved only when the value is read.
            self.database_definition_lookup(name);
        } else if matches!(assignment, Assignment::Append | Assignment::Conditional)
            && !matches!(lookup, DefinitionLookup::LexicalAppend)
        {
            lookup_scope.unwrap_or(self).record_database_lookup(name);
        }
        if matches!(assignment, Assignment::Append | Assignment::Conditional)
            && self
                .variables
                .get(name)
                .is_some_and(|variable| variable.scope.variable_names)
        {
            let value = self.variable_names(true)?;
            Arc::make_mut(&mut self.variables)
                .get_mut(name)
                .expect("special binding")
                .value = value;
        }
        if assignment == Assignment::Conditional && lookup_scope.unwrap_or(self).get(name).is_some()
        {
            return Ok(());
        }
        // An empty append does not reach GNU's definition replacement path, so
        // it neither changes the value nor promotes an environment origin.
        if assignment == Assignment::Append
            && value.is_empty()
            && (append_base.is_some()
                || lookup_scope.map_or_else(
                    || self.variables.contains_key(name),
                    |scope| scope.get(name).is_some(),
                ))
        {
            return Ok(());
        }
        let promote_environment = self.environment_override
            && self
                .variables
                .get(name)
                .is_some_and(|old| old.origin == Origin::Environment)
            && origin != Origin::Environment;
        // Immediate RHS expansion can change the destination. A scoped append
        // keeps its selected simple base even when that destination changes.
        let check_origin_after_expansion = matches!(
            assignment,
            Assignment::Simple | Assignment::Shell | Assignment::ImmediateRecursive
        ) || (assignment == Assignment::Append
            && append_base.is_some_and(|base| base.borrow().flavor == Flavor::Simple));
        if let Some(old) = self.variables.get(name) {
            let old_origin = if promote_environment {
                Origin::EnvironmentOverride
            } else {
                old.origin
            };
            if old_origin > origin && !check_origin_after_expansion {
                // Evaluate the suffix of a losing unscoped append only when
                // the selected base is simple.
                let simple_append = assignment == Assignment::Append
                    && append_base.is_none()
                    && use_stored_append_base
                    && old.flavor == Flavor::Simple;
                if simple_append {
                    let expanded = expand(self, value, false, context.reborrow())?;
                    if self.file_locals && old_origin == Origin::Automatic && expanded.is_empty() {
                        // An empty suffix finishes after lookup and expansion.
                        return Ok(());
                    }
                }
                self.database_definition_lookup(name);
                if promote_environment {
                    Arc::make_mut(&mut self.variables)
                        .get_mut(name)
                        .unwrap()
                        .origin = Origin::EnvironmentOverride;
                }
                return Ok(());
            }
        }
        let mut variable = match assignment {
            Assignment::Shell => Variable {
                value: expand(self, value, true, context.reborrow())?,
                flavor: Flavor::Recursive,
                origin,
                definition: None,
                scope: ScopeMetadata::default(),
            },
            Assignment::Simple => Variable {
                value: expand(
                    self,
                    value,
                    assignment == Assignment::Shell,
                    context.reborrow(),
                )?,
                flavor: Flavor::Simple,
                origin,
                definition: None,
                scope: ScopeMetadata::default(),
            },
            Assignment::ImmediateRecursive => {
                let expanded = expand(
                    self,
                    value,
                    assignment == Assignment::Shell,
                    context.reborrow(),
                )?;
                let mut escaped = Vec::new();
                for byte in expanded {
                    push(&mut escaped, &[byte])?;
                    if byte == b'$' {
                        push(&mut escaped, b"$")?;
                    }
                }
                Variable {
                    value: escaped,
                    flavor: Flavor::Recursive,
                    origin,
                    definition: None,
                    scope: ScopeMetadata::default(),
                }
            }
            Assignment::Append => {
                let stored_base = if use_stored_append_base {
                    self.variables.get(name)
                } else {
                    None
                };
                if let Some(old) = append_base
                    .map(|base| base.borrow().clone())
                    .or_else(|| stored_base.cloned())
                {
                    let extra = match old.flavor {
                        Flavor::Recursive => value.to_vec(),
                        Flavor::Simple => expand(
                            self,
                            value,
                            assignment == Assignment::Shell,
                            context.reborrow(),
                        )?,
                    };
                    // Empty appends do not replace the binding, its origin,
                    // or its definition location, even with override.
                    if extra.is_empty() {
                        return Ok(());
                    }
                    // Immediate RHS effects can replace this binding. Append
                    // to its current value, retaining the originally selected
                    // append flavor. The removed-binding fallback is unchanged.
                    let mut combined = append_base.map_or_else(
                        || {
                            self.variables
                                .get(name)
                                .map_or_else(|| old.value.clone(), |current| current.value.clone())
                        },
                        |base| base.borrow().value.clone(),
                    );
                    if !combined.is_empty() && !extra.is_empty() {
                        push(&mut combined, b" ")?;
                    }
                    push(&mut combined, &extra)?;
                    Variable {
                        value: combined,
                        flavor: old.flavor,
                        origin,
                        definition: None,
                        scope: ScopeMetadata::default(),
                    }
                } else {
                    Variable {
                        value: value.to_vec(),
                        flavor: Flavor::Recursive,
                        origin,
                        definition: None,
                        scope: ScopeMetadata::default(),
                    }
                }
            }
            Assignment::Recursive | Assignment::Conditional => Variable {
                value: value.to_vec(),
                flavor: Flavor::Recursive,
                origin,
                definition: None,
                scope: ScopeMetadata::default(),
            },
        };
        if variable.value.len() > MAX_OUTPUT {
            return Err(ExpandError::ExpansionLimit);
        }
        self.database_definition_lookup(name);
        // RHS evaluation can install a stronger binding or change -e. GNU's
        // final definition still applies current priority after those effects.
        self.promote_environment(name, origin);
        let current = self.variables.get(name);
        if current.is_some_and(|current| current.origin > origin) {
            return Ok(());
        }
        variable.definition = definition.cloned().map(Arc::new);
        variable.scope = current.map_or_else(ScopeMetadata::default, |old| old.scope.clone());
        if assignment != Assignment::Append {
            variable.scope.append_outer = false;
        }
        Arc::make_mut(&mut self.variables).insert(name, variable);
        Ok(())
    }

    /// Install an already-expanded simple value, retaining literal dollar bytes.
    /// Use this for automatic variables and invocation metadata, not recursive
    /// environment-variable imports (which use `Assignment::Recursive`).
    pub fn define_literal(
        &mut self,
        name: &[u8],
        value: &[u8],
        origin: Origin,
    ) -> Result<(), ExpandError> {
        self.define_literal_with_priority(name, value, origin, true)
    }

    /// Define in the current table and check precedence within that table.
    pub(crate) fn define_local_literal(
        &mut self,
        name: &[u8],
        value: &[u8],
        origin: Origin,
    ) -> Result<(), ExpandError> {
        self.define_literal_with_priority(name, value, origin, false)
    }

    fn define_literal_with_priority(
        &mut self,
        name: &[u8],
        value: &[u8],
        origin: Origin,
        inherited_priority: bool,
    ) -> Result<(), ExpandError> {
        if name.is_empty() {
            return Err(ExpandError::EmptyVariableName);
        }
        self.database_definition_lookup(name);
        self.promote_environment(name, origin);
        let current = if inherited_priority {
            self.get(name)
        } else {
            self.variables.get(name)
        };
        if current.is_some_and(|old| old.origin > origin) {
            return Ok(());
        }
        if value.len() > MAX_OUTPUT {
            return Err(ExpandError::ExpansionLimit);
        }
        let scope = self
            .variables
            .get(name)
            .map_or_else(ScopeMetadata::default, |old| old.scope.clone());
        Arc::make_mut(&mut self.variables).insert(
            name,
            Variable {
                value: value.to_vec(),
                flavor: Flavor::Simple,
                origin,
                definition: None,
                scope,
            },
        );
        Ok(())
    }

    /// Append already-expanded metadata bytes, keeping the previous flavor.
    /// An absent binding is created as recursive, as with ordinary append.
    /// Unlike ordinary +=, a simple binding must not evaluate these bytes again.
    pub fn append_literal_at(
        &mut self,
        name: &[u8],
        value: &[u8],
        origin: Origin,
        location: &Location,
    ) -> Result<(), ExpandError> {
        self.append_literal_from_at(name, value, origin, location, None)
    }

    pub(crate) fn append_literal_from_at(
        &mut self,
        name: &[u8],
        value: &[u8],
        origin: Origin,
        location: &Location,
        current: Option<&Variable>,
    ) -> Result<(), ExpandError> {
        if name.is_empty() {
            return Err(ExpandError::EmptyVariableName);
        }
        self.record_database_lookup(name);
        let base = current.map_or(LiteralAppendBase::StoredGlobal, |binding| {
            LiteralAppendBase::Visible(Some(binding))
        });
        self.append_literal_after_lookup_at(name, value, origin, location, base)
    }

    pub(crate) fn append_literal_after_lookup_at(
        &mut self,
        name: &[u8],
        value: &[u8],
        origin: Origin,
        location: &Location,
        base: LiteralAppendBase<'_>,
    ) -> Result<(), ExpandError> {
        if name.is_empty() {
            return Err(ExpandError::EmptyVariableName);
        }
        self.promote_environment(name, origin);
        if self.get(name).is_some_and(|old| old.origin > origin) {
            if !value.is_empty() {
                // An append rejected by origin still probes the definition slot.
                self.database_definition_lookup(name);
            }
            return Ok(());
        }
        let current = match base {
            LiteralAppendBase::StoredGlobal => self.get(name),
            LiteralAppendBase::Visible(binding) => binding,
        };
        let (mut combined, flavor) = current.map_or_else(
            || (Vec::new(), Flavor::Recursive),
            |old| (old.value.clone(), old.flavor),
        );
        if !combined.is_empty() {
            push(&mut combined, b" ")?;
        }
        push(&mut combined, value)?;
        let scope = self
            .variables
            .get(name)
            .map_or_else(ScopeMetadata::default, |old| old.scope.clone());
        self.database_definition_lookup(name);
        Arc::make_mut(&mut self.variables).insert(
            name,
            Variable {
                value: combined,
                flavor,
                origin,
                definition: Some(Arc::new(location.clone())),
                scope,
            },
        );
        Ok(())
    }

    /// Evaluate in a pure/test context, rejecting output functions.
    /// Runtime callers must use `expand_with` to preserve observable emissions.
    pub fn expand(&self, input: &[u8]) -> Result<Vec<u8>, ExpandError> {
        self.expand_with(input, ExpansionContext::pure())
    }

    pub fn expand_with(
        &self,
        input: &[u8],
        context: ExpansionContext<'_>,
    ) -> Result<Vec<u8>, ExpandError> {
        self.expansion(context).expand(input)
    }

    pub fn expand_mut_with(
        &mut self,
        input: &[u8],
        context: ExpansionContext<'_>,
    ) -> Result<Vec<u8>, ExpandError> {
        Expansion {
            store: StoreAccess::Write(self),
            bindings: Vec::new(),
            active: Vec::new(),
            inherited_active: None,
            depth: 0,
            logical_depth: 0,
            machine_nesting: 0,
            context,
            binding_context: None,
        }
        .expand(input)
    }

    pub fn shell_with(
        &mut self,
        input: &[u8],
        context: ExpansionContext<'_>,
    ) -> Result<Vec<u8>, ExpandError> {
        let mut expansion = Expansion {
            store: StoreAccess::Write(self),
            bindings: Vec::new(),
            active: Vec::new(),
            inherited_active: None,
            depth: 0,
            logical_depth: 0,
            machine_nesting: 0,
            context,
            binding_context: None,
        };
        expansion.shell_assignment(input)
    }

    /// Invocation phases have an unlocated outer expansion, as when GNU
    /// decodes MAKEFLAGS. User output/errors retain that outer context while
    /// nested validation errors still carry their binding provenance.
    pub fn expand_at_invocation_with(
        &mut self,
        input: &[u8],
        context: ExpansionContext<'_>,
    ) -> Result<Vec<u8>, ExpandError> {
        let mut expansion = Expansion {
            store: StoreAccess::Write(self),
            bindings: Vec::new(),
            active: Vec::new(),
            inherited_active: None,
            depth: 0,
            logical_depth: 0,
            machine_nesting: 0,
            context,
            binding_context: None,
        };
        expansion.binding_context = Some(None);
        expansion.expand(input)
    }

    /// Pure/test convenience wrapper that rejects output functions.
    pub fn expand_variable(&self, name: &[u8]) -> Result<Vec<u8>, ExpandError> {
        self.expand_variable_with(name, ExpansionContext::pure())
    }

    /// Expand a named binding with provenance, without encoding arbitrary name
    /// bytes as a variable-reference expression.
    pub fn expand_variable_with(
        &self,
        name: &[u8],
        context: ExpansionContext<'_>,
    ) -> Result<Vec<u8>, ExpandError> {
        self.expansion(context).variable(name)
    }

    pub fn expand_environment_variable_with(
        &self,
        name: &[u8],
        context: ExpansionContext<'_>,
    ) -> Result<Vec<u8>, ExpandError> {
        let environment = self.for_environment();
        let Some((layer, variable)) = environment.lookup_from(name, 0) else {
            return Ok(Vec::new());
        };
        let mut expansion = self.expansion(context);
        if variable.flavor == Flavor::Recursive
            && self.outer_append_start(layer, name, variable).is_some()
        {
            // GNU constructs an inherited append by searching the entire file
            // context again. Environment selection may have skipped a private
            // pattern binding that this second, ordinary lookup can see.
            let Some((first_layer, first)) = self.database_lookup_from(name) else {
                return Ok(Vec::new());
            };
            expansion.active.push((name.to_vec(), Some(layer)));
            expansion.binding_context = Some(variable.definition.clone());
            expansion.expand_layer(name, first, Some(first_layer), true, None)
        } else {
            expansion.selected_environment_variable(name, variable, layer)
        }
    }

    pub fn expand_environment_variable_mut_with(
        &mut self,
        name: &[u8],
        context: ExpansionContext<'_>,
    ) -> Result<Vec<u8>, ExpandError> {
        let environment = self.for_environment();
        let Some((layer, variable)) = environment.lookup_from(name, 0) else {
            return Ok(Vec::new());
        };
        let mut expansion = Expansion {
            store: StoreAccess::Write(self),
            bindings: Vec::new(),
            active: Vec::new(),
            inherited_active: None,
            depth: 0,
            logical_depth: 0,
            machine_nesting: 0,
            context,
            binding_context: None,
        };
        if variable.flavor == Flavor::Recursive
            && expansion
                .store
                .outer_append_start(layer, name, variable)
                .is_some()
        {
            // GNU constructs an inherited append by searching the entire file
            // context again. Environment selection may have skipped a private
            // pattern binding that this second, ordinary lookup can see.
            let Some((first_layer, first)) = expansion.store.database_lookup_from(name) else {
                return Ok(Vec::new());
            };
            let first = first.clone();
            expansion.active.push((name.to_vec(), Some(layer)));
            expansion.binding_context = Some(variable.definition.clone());
            expansion.expand_layer(name, &first, Some(first_layer), true, None)
        } else {
            expansion.selected_environment_variable(name, variable, layer)
        }
    }

    fn expansion<'a, 'b>(&'a self, context: ExpansionContext<'b>) -> Expansion<'a, 'b> {
        Expansion {
            store: StoreAccess::Read(self),
            bindings: Vec::new(),
            active: Vec::new(),
            inherited_active: None,
            depth: 0,
            logical_depth: 0,
            machine_nesting: 0,
            context,
            binding_context: None,
        }
    }
}

impl PatternVariable {
    #[allow(clippy::too_many_arguments)]
    pub fn prepare_with(
        globals: &VariableStore,
        name: &[u8],
        value: &[u8],
        assignment: Assignment,
        origin: Origin,
        private: bool,
        export: Option<bool>,
        definition: Option<&Location>,
        context: ExpansionContext<'_>,
    ) -> Result<Self, ExpandError> {
        if name.is_empty() {
            return Err(ExpandError::EmptyVariableName);
        }
        let value = if assignment == Assignment::Simple {
            globals.expand_with(value, context)?
        } else {
            value.to_vec()
        };
        Self::prepare_read_value(
            Some(globals),
            name,
            value,
            assignment,
            origin,
            private,
            export,
            definition,
        )
    }

    /// Retain the RHS prepared by the active reader, then check the
    /// caller's origin before storing its metadata. A selected lexical
    /// binding needs no lookup in the caller's file or global tables.
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn prepare_read_value(
        caller: Option<&VariableStore>,
        name: &[u8],
        mut value: Vec<u8>,
        assignment: Assignment,
        mut origin: Origin,
        private: bool,
        export: Option<bool>,
        definition: Option<&Location>,
    ) -> Result<Self, ExpandError> {
        if name.is_empty() {
            return Err(ExpandError::EmptyVariableName);
        }
        let mut database_flavor = Flavor::Simple;
        if origin != Origin::Override
            && let Some(caller) = caller
            && let Some(command) = caller.target_command_value(name)?
        {
            value = command.value;
            origin = command.origin;
            database_flavor = command.flavor;
        }
        Ok(Self {
            name: name.to_vec(),
            value,
            assignment,
            database_flavor,
            origin,
            private,
            export,
            definition: definition.cloned().map(Arc::new),
        })
    }

    pub(crate) fn needs_database_expansion(&self, scope: &TargetScope) -> bool {
        match self.assignment {
            Assignment::Shell => true,
            Assignment::ImmediateRecursive => self.value.contains(&b'$'),
            Assignment::Append => {
                scope
                    .get(&self.name)
                    .is_some_and(|binding| binding.flavor() == Flavor::Simple)
                    && self.value.contains(&b'$')
            }
            _ => false,
        }
    }

    pub fn name(&self) -> &[u8] {
        &self.name
    }

    pub fn database_view(&self) -> crate::database::PatternVariableView<'_> {
        crate::database::PatternVariableView {
            name: &self.name,
            value: &self.value,
            assignment: self.assignment,
            flavor: self.database_flavor,
            origin: self.origin,
            private: self.private,
            export: self.export,
            definition: self.definition.as_deref(),
        }
    }
}

#[derive(Clone)]
pub(crate) struct ImportedFileBinding {
    pub source: Arc<[u8]>,
    pub destination: Arc<[u8]>,
}

impl TargetScope {
    pub(crate) fn for_target(name: &[u8]) -> Self {
        Self {
            target: Some(Arc::from(name)),
            ..Self::default()
        }
    }

    pub(crate) fn rename(&mut self, name: &[u8]) {
        self.target = Some(Arc::from(name));
    }

    pub(crate) fn owns_file_status_binding(&self, variables: &VariableStore) -> bool {
        let Some(owner) = &self.variables.database_history else {
            return false;
        };
        variables
            .current_file_declarations(self.target.as_deref())
            .and_then(|layer| layer.variables.database_history.as_ref())
            .is_some_and(|declaration| declaration.same_table(owner))
            && (self.variables.merged_file_bindings
                || (self.variables.contains_key(b".SHELLSTATUS".as_slice())
                    && variables
                        .variables
                        .database_history
                        .as_ref()
                        .is_some_and(|runtime| runtime.same_table(owner))))
    }

    fn complete_file_bindings(&self, runtime: Option<&VariableStore>) -> Option<Bindings> {
        let owner = self.variables.database_history.as_ref()?;
        let mut complete = self.variables.as_ref().clone();
        if let Some(runtime) = runtime {
            let declared = runtime.current_file_declarations(self.target.as_deref())?;
            if runtime.double_colon_ordinal != 0
                || !declared
                    .variables
                    .database_history
                    .as_ref()
                    .is_some_and(|table| table.same_table(owner))
                || !runtime
                    .variables
                    .database_history
                    .as_ref()
                    .is_some_and(|table| table.same_table(owner))
                || runtime
                    .variables
                    .values
                    .keys()
                    .any(|name| complete.values.contains_key(name))
            {
                return None;
            }
            complete.values.extend(
                runtime
                    .variables
                    .values
                    .iter()
                    .map(|(name, value)| (Arc::clone(name), value.clone())),
            );
        }
        Self::file_bindings_in_table_order(complete)
    }

    fn file_bindings_in_table_order(mut complete: Bindings) -> Option<Bindings> {
        complete.order = complete.database_history.as_ref()?.variable_name_order()?;
        if complete.order.names().count() != complete.values.len()
            || complete
                .order
                .names()
                .any(|name| !complete.values.contains_key(name))
        {
            return None;
        }
        complete.names_cache = OnceLock::new();
        complete.shell_status_order = None;
        Some(complete)
    }

    pub(crate) fn disjoint_head_import(
        &self,
        from: &[u8],
        source: Option<&Self>,
        runtime: &VariableStore,
    ) -> Option<(Self, VariableStore, Self, Vec<ImportedFileBinding>)> {
        let mut source = match source {
            Some(scope) => scope.clone(),
            None => {
                let history = runtime.undeclared_own_file_history(from)?;
                let mut scope = Self::for_target(from);
                scope.set_file_history(history.clone());
                scope
            }
        };
        let mut runtime = runtime.clone();
        if runtime.file_read_table_identity().is_none() {
            runtime.refresh_target_scope(&source);
        }
        let incoming = source.complete_file_bindings(Some(&runtime))?;
        let existing = self.complete_file_bindings(None)?;
        let incoming_history = incoming.database_history.as_ref()?;
        let existing_history = existing.database_history.as_ref()?;
        if incoming_history.same_table(existing_history)
            || incoming
                .values
                .keys()
                .any(|name| existing.values.contains_key(name))
        {
            return None;
        }
        let merged = self.merge_file_bindings(existing, incoming.clone())?;
        let imports = incoming
            .order
            .names()
            .map(|name| {
                let (source, _) = incoming.values.get_key_value(name).expect("source slot");
                let (destination, _) = merged
                    .variables
                    .values
                    .get_key_value(name)
                    .expect("imported slot");
                ImportedFileBinding {
                    source: Arc::clone(source),
                    destination: Arc::clone(destination),
                }
            })
            .collect();
        source.retain_read_bindings(&runtime);
        Some((source, runtime, merged, imports))
    }

    pub(crate) fn table_identity(&self) -> Option<usize> {
        self.variables
            .database_history
            .as_ref()
            .map(TableHistory::identity)
    }

    pub(crate) fn binding_slot(&self, name: &[u8]) -> Option<(&Arc<[u8]>, &Variable)> {
        self.variables.values.get_key_value(name)
    }

    pub(crate) fn refresh_imported_slot(&mut self, slot: &Arc<[u8]>, value: &Variable) {
        if let Some((key, _)) = self.binding_slot(slot)
            && Arc::ptr_eq(slot, key)
        {
            Arc::make_mut(&mut self.variables)
                .values
                .get_mut(slot.as_ref())
                .expect("existing imported binding")
                .clone_from(value);
        }
    }

    pub(crate) fn merge_completed_file_bindings(
        &self,
        destination: Option<&VariableStore>,
        from: &[u8],
        source: Option<&TargetScope>,
        source_runtime: &VariableStore,
    ) -> Option<Self> {
        let source = Self::incoming_file_bindings(from, source, source_runtime)?;
        let complete = self.complete_file_bindings(destination)?;
        self.merge_file_bindings(complete, source)
    }

    /// A visited destination that had no table inherits the source's slots
    /// and history. Its surrounding scope is supplied separately by the visit.
    pub(crate) fn adopt_completed_file_bindings(
        target: &[u8],
        from: &[u8],
        source: Option<&Self>,
        runtime: &VariableStore,
    ) -> Option<Self> {
        let mut bindings = Self::incoming_file_bindings(from, source, runtime)?;
        bindings.merged_file_bindings = true;
        let mut scope = source.cloned().unwrap_or_default();
        scope.rename(target);
        scope.variables = Arc::new(bindings);
        Some(scope)
    }

    pub(crate) fn merge_completed_undeclared_file_bindings(
        target: &[u8],
        destination: &VariableStore,
        destination_base: &VariableStore,
        from: &[u8],
        source: Option<&TargetScope>,
        source_runtime: &VariableStore,
    ) -> Option<Self> {
        // A file with no named declarations still owns a runtime table.
        // Both retained destination contexts must point to that same table.
        let owner = destination.undeclared_own_file_history(target)?;
        if !destination_base
            .undeclared_own_file_history(target)?
            .same_table(owner)
        {
            return None;
        }
        let complete = Self::file_bindings_in_table_order(destination.variables.as_ref().clone())?;
        let source = Self::incoming_file_bindings(from, source, source_runtime)?;
        Self::for_target(target).merge_file_bindings(complete, source)
    }

    fn incoming_file_bindings(
        from: &[u8],
        source: Option<&TargetScope>,
        runtime: &VariableStore,
    ) -> Option<Bindings> {
        if let Some(scope) = source {
            scope.complete_file_bindings(Some(runtime))
        } else {
            runtime.undeclared_own_file_history(from)?;
            Self::file_bindings_in_table_order(runtime.variables.as_ref().clone())
        }
    }

    fn merge_file_bindings(&self, mut complete: Bindings, source: Bindings) -> Option<Self> {
        let owner = complete.database_history.clone()?;
        if source
            .database_history
            .as_ref()
            .is_some_and(|table| table.same_table(&owner))
        {
            return None;
        }
        for name in source.order.names() {
            owner.lookup(name);
            if !complete.values.contains_key(name) {
                complete.insert(
                    name,
                    source.values.get(name).expect("recorded binding").clone(),
                );
            }
        }
        complete.merged_file_bindings = true;
        Some(Self {
            variables: Arc::new(complete),
            ..self.clone()
        })
    }

    pub(crate) fn set_file_history(&mut self, history: crate::database::TableHistory) {
        Arc::make_mut(&mut self.variables).database_history = Some(history);
    }

    pub fn database_definitions(&self) -> impl Iterator<Item = (&[u8], &Variable)> {
        self.variables
            .order
            .names()
            .filter_map(|name| self.variables.get(name).map(|value| (name, value)))
    }

    /// Lookup within this declaration's own table, without inherited globals.
    pub fn database_lookup(&self, name: &[u8]) -> Option<&Variable> {
        if let Some(history) = &self.variables.database_history {
            history.lookup(name);
        }
        self.get(name)
    }

    pub fn database_stats(&self) -> Option<crate::database::HashStats> {
        self.variables
            .database_history
            .as_ref()
            .map(crate::database::TableHistory::stats)
    }

    /// File-record merging retains bindings already present on the destination.
    pub fn merge_missing(&mut self, other: &Self) {
        let variables = Arc::make_mut(&mut self.variables);
        for name in other.variables.order.names() {
            if !variables.contains_key(name) {
                variables.insert(name, other.variables.get(name).unwrap().clone());
            }
        }
    }

    /// Names stored in this scope's own binding table.
    pub fn binding_names(&self) -> impl Iterator<Item = Arc<[u8]>> + '_ {
        self.variables.values.keys().cloned()
    }

    /// Keep the bindings this scope contributes when its variable set is merged
    /// into a file that already owns some of the names.
    pub fn retain_unmerged_bindings(&mut self, entered: &mut HashSet<Arc<[u8]>>) {
        let overlapping: Vec<_> = self
            .variables
            .values
            .keys()
            .filter(|name| !entered.insert(Arc::clone(name)))
            .cloned()
            .collect();
        if !overlapping.is_empty() {
            let variables = Arc::make_mut(&mut self.variables);
            for name in overlapping {
                variables.remove_stored(&name);
            }
        }
    }

    /// The declaration table with the current global definitions underneath.
    /// An active file can supply a richer view during eager expansion.
    pub fn context(&self, globals: &VariableStore) -> VariableStore {
        let mut context = globals.with_target_scopes(&[]);
        context.variables = Arc::clone(&self.variables);
        if globals.variables.database_history.is_some()
            && context.variables.database_history.is_none()
        {
            let size = if self.pattern { 16 } else { 32 };
            context.enable_database_history(crate::database::TableHistory::new(
                crate::database::HashKind::Variable,
                size,
            ));
        }
        context.file_locals = false;
        context
    }

    pub fn get(&self, name: &[u8]) -> Option<&Variable> {
        self.variables.get(name)
    }

    /// Apply a prepared pattern declaration to this target's single accumulated
    /// pattern layer. Return true when a suppressed conditional changed global
    /// metadata, allowing the owner to reconcile its export-name indexes.
    pub fn apply_pattern_with(
        &mut self,
        globals: &mut VariableStore,
        prepared: &PatternVariable,
        context: ExpansionContext<'_>,
    ) -> Result<bool, ExpandError> {
        self.apply_pattern_with_using(
            globals,
            prepared,
            context,
            |_, scope, bytes, shell, context| {
                if shell {
                    scope.shell_with(bytes, context)
                } else {
                    scope.expand_mut_with(bytes, context)
                }
            },
        )
    }

    pub(crate) fn apply_pattern_with_using(
        &mut self,
        globals: &mut VariableStore,
        prepared: &PatternVariable,
        context: ExpansionContext<'_>,
        mut expand: impl FnMut(
            &mut VariableStore,
            &mut VariableStore,
            &[u8],
            bool,
            ExpansionContext<'_>,
        ) -> Result<Vec<u8>, ExpandError>,
    ) -> Result<bool, ExpandError> {
        if !self.pattern && self.variables.is_empty() {
            self.variables = empty_bindings(16);
        }
        self.pattern = true;
        let mut scope = self.context(globals);
        // Pattern initialization shares the global lookup boundary. A private
        // global is visible here even though recipes cannot inherit its value.
        if let Some(index) = scope
            .layers
            .iter()
            .position(|layer| layer.global && layer.inherited)
        {
            scope.layers.make_mut()[index].inherited = false;
        }
        let name = prepared.name.as_slice();
        let aliases_global = prepared.assignment == Assignment::Conditional
            && !self.variables.contains_key(name)
            && globals.get(name).is_some();
        if prepared.assignment == Assignment::Simple {
            scope.database_definition_lookup(name);
            // This value was expanded when read. Install literal bytes without
            // evaluating them again or comparing against outer-scope origins.
            if scope
                .variables
                .get(name)
                .is_none_or(|old| old.origin <= prepared.origin)
            {
                let metadata = scope
                    .variables
                    .get(name)
                    .map_or_else(ScopeMetadata::default, |old| old.scope.clone());
                Arc::make_mut(&mut scope.variables).insert(
                    name,
                    Variable {
                        value: prepared.value.clone(),
                        flavor: Flavor::Simple,
                        origin: prepared.origin,
                        definition: prepared.definition.clone(),
                        scope: metadata,
                    },
                );
            }
        } else {
            let conditional_exists =
                prepared.assignment == Assignment::Conditional && scope.get(name).is_some();
            let append_outer =
                prepared.assignment == Assignment::Append && !self.variables.contains_key(name);
            scope.define_with_using(
                name,
                &prepared.value,
                prepared.assignment,
                prepared.origin,
                prepared.definition.as_deref(),
                context,
                None,
                DefinitionLookup::Target,
                |scope, bytes, shell, context| expand(globals, scope, bytes, shell, context),
            )?;
            if !conditional_exists
                && let Some(variable) = Arc::make_mut(&mut scope.variables).get_mut(name)
            {
                variable.scope.append_outer = prepared.assignment == Assignment::Append
                    && (variable.scope.append_outer || append_outer);
            }
        }
        let variable = if aliases_global {
            Arc::make_mut(&mut globals.variables).get_mut(name)
        } else {
            Arc::make_mut(&mut scope.variables).get_mut(name)
        };
        if let Some(variable) = variable {
            variable.scope.private.set(prepared.private);
            variable.scope.export.set(prepared.export);
            variable.scope.export_default_reset = aliases_global && prepared.export.is_none();
        }
        self.variables = scope.variables;
        Ok(aliases_global)
    }

    /// Apply an explicit target declaration. Origin precedence applies inside
    /// this scope; global override values do not outrank a target definition.
    #[allow(clippy::too_many_arguments)]
    pub fn define_with(
        &mut self,
        globals: &mut VariableStore,
        name: &[u8],
        value: &[u8],
        assignment: Assignment,
        origin: Origin,
        private: bool,
        export: Option<bool>,
        definition: Option<&Location>,
        context: ExpansionContext<'_>,
    ) -> Result<(), ExpandError> {
        let lookup_origin = self.define_before_origin_lookup(
            globals,
            name,
            value,
            assignment,
            origin,
            private,
            export,
            definition,
            context,
            true,
            |_, store, bytes, shell, context| {
                if shell {
                    store.shell_with(bytes, context)
                } else {
                    store.expand_mut_with(bytes, context)
                }
            },
        )?;
        if lookup_origin && let Some(value) = globals.target_command_value(name)? {
            self.adopt_target_command_value(name, value);
        }
        Ok(())
    }

    #[allow(clippy::too_many_arguments)]
    pub(crate) fn define_before_origin_lookup(
        &mut self,
        globals: &mut VariableStore,
        name: &[u8],
        value: &[u8],
        assignment: Assignment,
        origin: Origin,
        private: bool,
        export: Option<bool>,
        definition: Option<&Location>,
        context: ExpansionContext<'_>,
        global_caller: bool,
        mut expand: impl FnMut(
            &mut VariableStore,
            &mut VariableStore,
            &[u8],
            bool,
            ExpansionContext<'_>,
        ) -> Result<Vec<u8>, ExpandError>,
    ) -> Result<bool, ExpandError> {
        if name.is_empty() {
            return Err(ExpandError::EmptyVariableName);
        }
        let mut scope = self.context(globals);
        if assignment == Assignment::Conditional
            && scope
                .get(name)
                .is_some_and(|variable| variable.scope.variable_names)
        {
            globals.variable_names(true)?;
        }
        if assignment == Assignment::Conditional
            && let Some(selected) = scope.get(name)
        {
            let origin = selected.origin;
            if global_caller {
                scope.record_database_lookup(name);
                self.variables = scope.variables;
            }
            // GNU's suppressed conditional returns the existing binding itself.
            // Qualifiers can consequently mutate even global binding metadata.
            let variable = if self.variables.contains_key(name) {
                Arc::make_mut(&mut self.variables).get_mut(name)
            } else {
                Arc::make_mut(&mut globals.variables).get_mut(name)
            };
            if let Some(variable) = variable {
                variable.scope.set_target_qualifiers(private, export);
            }
            if global_caller && origin != Origin::Override {
                globals.record_database_lookup(name);
            }
            return Ok(false);
        }
        let append_outer = assignment == Assignment::Append && !self.variables.contains_key(name);
        scope.define_with_using(
            name,
            value,
            assignment,
            origin,
            definition,
            context,
            None,
            DefinitionLookup::Target,
            |store, bytes, shell, context| expand(globals, store, bytes, shell, context),
        )?;
        let variable = Arc::make_mut(&mut scope.variables).get_mut(name).unwrap();
        variable.scope.append_outer =
            assignment == Assignment::Append && (variable.scope.append_outer || append_outer);
        variable.scope.set_target_qualifiers(private, export);
        let lookup_origin = variable.origin != Origin::Override;
        self.variables = scope.variables;
        Ok(lookup_origin)
    }

    pub(crate) fn adopt_target_command_value(&mut self, name: &[u8], value: Variable) -> bool {
        let Some(old) = self.variables.get(name) else {
            return false;
        };
        if value.origin <= old.origin {
            return false;
        }
        self.transfer_target_command_value(name, value)
    }

    pub(crate) fn transfer_target_command_value(&mut self, name: &[u8], value: Variable) -> bool {
        Bindings::transfer_command_value(&mut self.variables, name, value)
    }

    pub(crate) fn retain_read_bindings(&mut self, scope: &VariableStore) {
        let bindings = scope
            .current_file_declarations(self.target.as_deref())
            .map_or(&scope.variables, |layer| &layer.variables);
        self.variables = Arc::clone(bindings);
    }

    pub(crate) fn refresh_read_bindings(&self, scope: &mut VariableStore) {
        if let Some(layer) = scope.current_file_declarations(self.target.as_deref()) {
            if !Arc::ptr_eq(&layer.variables, &self.variables) {
                scope.layers.make_mut()[0].variables = Arc::clone(&self.variables);
            }
        } else {
            scope.variables = Arc::clone(&self.variables);
        }
    }
}

#[derive(Clone)]
struct LocalBinding {
    variable: Variable,
    position: usize,
}

#[derive(Clone)]
pub(crate) struct LocalFrame {
    values: BTreeMap<Vec<u8>, LocalBinding>,
    call_arguments: Option<usize>,
    call_owner: Option<InheritedActiveBinding>,
}

impl LocalFrame {
    fn new(call_arguments: Option<usize>) -> Self {
        Self {
            values: BTreeMap::new(),
            call_arguments,
            call_owner: None,
        }
    }

    pub(crate) fn contains_key(&self, name: &[u8]) -> bool {
        self.values.contains_key(name)
    }

    pub(crate) fn get(&self, name: &[u8]) -> Option<&Variable> {
        self.values.get(name).map(|binding| &binding.variable)
    }

    pub(crate) fn define_default(&mut self, name: &[u8], value: &[u8]) {
        let existing = self.get(name);
        if existing.is_some_and(|binding| binding.origin > Origin::Default) {
            return;
        }
        let mut binding = local(value.to_vec());
        binding.origin = Origin::Default;
        if let Some(existing) = existing {
            binding.scope = existing.scope.clone();
        }
        self.insert(name.to_vec(), binding);
    }

    pub(crate) fn has_special_makeflags(&self) -> bool {
        self.get(b"MAKEFLAGS")
            .is_some_and(|binding| binding.scope.special_makeflags.get())
    }

    pub(crate) fn update_mflags(
        &mut self,
        flags: &[u8],
        environment_override: bool,
    ) -> Result<(), ExpandError> {
        let (value, origin) = mflags_metadata(flags, environment_override);
        self.define_runtime_metadata(b"MFLAGS", value, origin, environment_override)
    }

    pub(crate) fn define_runtime_metadata(
        &mut self,
        name: &[u8],
        value: Vec<u8>,
        origin: Origin,
        environment_override: bool,
    ) -> Result<(), ExpandError> {
        let special_makeflags = name == b"MAKEFLAGS";
        let mut scope = ScopeMetadata::default();
        if let Some(binding) = self.get_mut(name) {
            let old_origin = if environment_override && binding.origin == Origin::Environment {
                Origin::EnvironmentOverride
            } else {
                binding.origin
            };
            if old_origin > origin {
                binding.origin = old_origin;
                if special_makeflags {
                    binding.scope.special_makeflags.set(true);
                }
                return Ok(());
            }
            scope = binding.scope.clone();
        }
        if value.len() > MAX_OUTPUT {
            return Err(ExpandError::ExpansionLimit);
        }
        if special_makeflags {
            scope.special_makeflags.set(true);
        }
        self.insert(
            name.to_vec(),
            Variable {
                value,
                flavor: Flavor::Recursive,
                origin,
                definition: None,
                scope,
            },
        );
        Ok(())
    }

    fn environment_binding(&self, name: &[u8], local: bool) -> Option<&Variable> {
        self.get(name)
            .filter(|variable| local || !variable.is_private())
    }

    pub(crate) fn set_export_policy(&self, name: &[u8], export: bool) -> bool {
        self.apply_assignment_qualifiers(name, false, Some(export))
    }

    pub(crate) fn apply_assignment_qualifiers(
        &self,
        name: &[u8],
        private: bool,
        export: Option<bool>,
    ) -> bool {
        let Some(variable) = self.get(name) else {
            return false;
        };
        variable.scope.apply_assignment_qualifiers(private, export);
        true
    }

    fn get_mut(&mut self, name: &[u8]) -> Option<&mut Variable> {
        self.values
            .get_mut(name)
            .map(|binding| &mut binding.variable)
    }

    fn insert(&mut self, name: Vec<u8>, variable: Variable) {
        let position = self.values.len();
        match self.values.entry(name) {
            std::collections::btree_map::Entry::Occupied(mut entry) => {
                entry.get_mut().variable = variable;
            }
            std::collections::btree_map::Entry::Vacant(entry) => {
                entry.insert(LocalBinding { variable, position });
            }
        }
    }

    fn is_empty(&self) -> bool {
        self.values.is_empty()
    }

    fn iter(&self) -> impl Iterator<Item = (&Vec<u8>, &Variable)> {
        self.values
            .iter()
            .map(|(name, binding)| (name, &binding.variable))
    }

    fn for_each_in_definition_order(&self, mut visit: impl FnMut(&[u8], &Variable)) {
        if self.values.len() <= 1 {
            for (name, variable) in self.iter() {
                visit(name, variable);
            }
            return;
        }
        let mut bindings: Vec<_> = self.values.iter().collect();
        bindings.sort_unstable_by_key(|(_, binding)| binding.position);
        for (name, binding) in bindings {
            visit(name, &binding.variable);
        }
    }

    fn for_each_environment_name(&self, mut visit: impl FnMut(&[u8])) {
        if self.values.len() <= 1 {
            for name in self.values.keys() {
                visit(name);
            }
            return;
        }
        // Recreate this small table's slot order only for a shell consumer.
        let mut order = crate::variable_order::NameOrder::new(16, false);
        self.for_each_in_definition_order(|name, _| order.insert(name));
        for name in order.names() {
            visit(name);
        }
    }
}

fn mflags_metadata(flags: &[u8], environment_override: bool) -> (Vec<u8>, Origin) {
    let value = if let Some(complex) = flags.strip_prefix(b" ") {
        complex.to_vec()
    } else if flags.is_empty() {
        Vec::new()
    } else {
        [b"-".as_slice(), flags].concat()
    };
    let origin = if environment_override {
        Origin::EnvironmentOverride
    } else {
        Origin::Environment
    };
    (value, origin)
}

/// A suspended reader's lexical layers, shared by its nested target reads.
#[derive(Clone, Default)]
pub(crate) struct DeclarationLexical(Vec<Arc<Bindings>>);

impl DeclarationLexical {
    pub(crate) fn capture(frames: &[LocalFrame]) -> Self {
        Self(
            frames
                .iter()
                .map(|frame| {
                    if frame.is_empty() {
                        return empty_bindings(16);
                    }
                    let mut bindings = Bindings::new(16);
                    frame.for_each_in_definition_order(|name, variable| {
                        bindings.insert(name, variable.clone());
                    });
                    Arc::new(bindings)
                })
                .collect(),
        )
    }

    pub(crate) fn qualify_target_binding(
        &self,
        name: &[u8],
        private: bool,
        export: Option<bool>,
    ) -> bool {
        let binding = self
            .0
            .iter()
            .rev()
            .find_map(|frame| frame.get(name).filter(|binding| !binding.is_private()));
        let Some(binding) = binding else {
            return false;
        };
        binding.scope.apply_assignment_qualifiers(private, export);
        true
    }

    pub(crate) fn restore_binding_qualifiers(&self, frames: &[LocalFrame]) {
        debug_assert_eq!(self.0.len(), frames.len());
        // The reader keeps its live values and frame order. A target read
        // can update export policy and privacy on these inherited bindings.
        for (bindings, frame) in self.0.iter().zip(frames) {
            for (name, variable) in frame.iter() {
                let captured = bindings
                    .get(name.as_slice())
                    .expect("captured lexical binding");
                variable.scope.private.set(captured.is_private());
                variable.scope.export.set(captured.scope.export.get());
            }
        }
    }
}

enum StoreAccess<'a> {
    Read(&'a VariableStore),
    Write(&'a mut VariableStore),
    Database(&'a mut crate::parser::Database),
    Scoped {
        database: &'a mut crate::parser::Database,
        variables: &'a mut VariableStore,
    },
}

impl std::ops::Deref for StoreAccess<'_> {
    type Target = VariableStore;
    fn deref(&self) -> &Self::Target {
        match self {
            Self::Read(store) => store,
            Self::Write(store) => store,
            Self::Database(db) => &db.variables,
            Self::Scoped { variables, .. } => variables,
        }
    }
}

impl StoreAccess<'_> {
    fn database_mut(&mut self) -> Option<&mut crate::parser::Database> {
        match self {
            Self::Database(database) | Self::Scoped { database, .. } => Some(database),
            _ => None,
        }
    }

    fn begin_filename_session(&mut self, needed: bool) -> bool {
        match self {
            Self::Database(db) | Self::Scoped { database: db, .. } => {
                db.begin_filename_session(needed)
            }
            _ => false,
        }
    }

    fn end_filename_session(&mut self, active: bool) {
        match self {
            Self::Database(db) | Self::Scoped { database: db, .. } => {
                db.end_filename_session(active)
            }
            _ => {}
        }
    }

    fn write_filename(&mut self, name: &[u8], offset: usize) -> Vec<u8> {
        match self {
            Self::Database(db) | Self::Scoped { database: db, .. } => {
                db.write_filename(name, offset)
            }
            _ => name.to_vec(),
        }
    }

    fn filename_suffix(&self, fallback: &[u8]) -> Vec<u8> {
        match self {
            Self::Database(db) | Self::Scoped { database: db, .. } => db.filename_suffix(fallback),
            _ => fallback.get(1..).unwrap_or_default().to_vec(),
        }
    }

    fn writable(&mut self) -> Option<&mut VariableStore> {
        match self {
            Self::Read(_) => None,
            Self::Write(store) => Some(store),
            Self::Database(db) => Some(&mut db.variables),
            Self::Scoped { variables, .. } => Some(variables),
        }
    }
}

pub(crate) fn expand_scoped_database<const NAMED: bool>(
    db: &mut crate::parser::Database,
    variables: &mut VariableStore,
    input: &[u8],
    context: ExpansionContext<'_>,
) -> Result<Vec<u8>, ExpandError> {
    let mut expansion = scoped_database_expansion(db, variables, context);
    let result = if NAMED {
        expansion.variable(input)
    } else {
        expansion.expand(input)
    };
    expansion.finish_database_expansion(result)
}

pub(crate) fn shell_scoped_database(
    db: &mut crate::parser::Database,
    variables: &mut VariableStore,
    input: &[u8],
    context: ExpansionContext<'_>,
) -> Result<Vec<u8>, ExpandError> {
    let mut expansion = scoped_database_expansion(db, variables, context);
    let result = expansion.shell_assignment(input);
    expansion.finish_database_expansion(result)
}

fn scoped_database_expansion<'a, 'b>(
    db: &'a mut crate::parser::Database,
    variables: &'a mut VariableStore,
    context: ExpansionContext<'b>,
) -> Expansion<'a, 'b> {
    let inherited_active = db.evaluation_active.clone();
    let bindings = std::mem::take(&mut db.evaluation_bindings);
    Expansion {
        store: StoreAccess::Scoped {
            database: db,
            variables,
        },
        bindings,
        active: Vec::new(),
        inherited_active,
        depth: 0,
        logical_depth: 0,
        machine_nesting: 0,
        context,
        binding_context: None,
    }
}

pub(crate) fn expand_environment_database(
    db: &mut crate::parser::Database,
    variables: &mut VariableStore,
    selection: EnvironmentBinding<'_>,
    context: ExpansionContext<'_>,
) -> Result<Vec<u8>, ExpandError> {
    let snapshot = variables.clone();
    let Some(variable) = snapshot.environment_binding(selection) else {
        return Ok(Vec::new());
    };
    let mut expansion = scoped_database_expansion(db, variables, context);
    expansion.context.preparing_recipe_environment = true;
    let result = expansion.environment_variable(selection.name, variable, selection.layer);
    expansion.finish_database_expansion(result)
}

pub(crate) fn expand_database<const NAMED: bool>(
    db: &mut crate::parser::Database,
    input: &[u8],
    context: ExpansionContext<'_>,
    invocation: bool,
) -> Result<Vec<u8>, ExpandError> {
    let inherited_active = db.evaluation_active.clone();
    let bindings = std::mem::take(&mut db.evaluation_bindings);
    let mut expansion = Expansion {
        store: StoreAccess::Database(db),
        bindings,
        active: Vec::new(),
        inherited_active,
        depth: 0,
        logical_depth: 0,
        machine_nesting: 0,
        context,
        binding_context: invocation.then_some(None),
    };
    let result = if NAMED {
        expansion.variable(input)
    } else {
        expansion.expand(input)
    };
    expansion.finish_database_expansion(result)
}

pub(crate) fn shell_database(
    db: &mut crate::parser::Database,
    input: &[u8],
    context: ExpansionContext<'_>,
) -> Result<Vec<u8>, ExpandError> {
    let inherited_active = db.evaluation_active.clone();
    let bindings = std::mem::take(&mut db.evaluation_bindings);
    let mut scope = db.evaluation_scope.take();
    if let Some(scope) = &mut scope {
        db.refresh_scoped_variables(scope);
    }
    let result = {
        let store = if let Some(variables) = &mut scope {
            StoreAccess::Scoped {
                database: &mut *db,
                variables,
            }
        } else {
            StoreAccess::Database(&mut *db)
        };
        let mut expansion = Expansion {
            store,
            bindings,
            active: Vec::new(),
            inherited_active,
            depth: 0,
            logical_depth: 0,
            machine_nesting: 0,
            context,
            binding_context: None,
        };
        let result = expansion.shell_assignment(input);
        expansion.finish_database_expansion(result)
    };
    db.evaluation_scope = scope;
    result
}

enum LiteralChain {
    Value(Vec<u8>),
    Missing {
        name: Vec<u8>,
        definition: Option<Arc<Location>>,
    },
    Error(ExpandError),
}

#[derive(Clone)]
struct InheritedActiveBinding {
    key: (Vec<u8>, Option<usize>),
    table: Option<TableHistory>,
}

#[derive(Clone)]
pub(crate) struct ActiveContext {
    keys: Vec<InheritedActiveBinding>,
    parent: Option<Arc<ActiveContext>>,
    count: usize,
    call_slots: usize,
}

struct Expansion<'a, 'b> {
    store: StoreAccess<'a>,
    bindings: Vec<LocalFrame>,
    active: Vec<(Vec<u8>, Option<usize>)>,
    inherited_active: Option<Arc<ActiveContext>>,
    depth: usize,
    logical_depth: usize,
    machine_nesting: usize,
    context: ExpansionContext<'b>,
    // Outer None means no binding entered; Some(None) means an unlocated one.
    binding_context: Option<Option<Arc<Location>>>,
}

impl Expansion<'_, '_> {
    fn expand_binding(
        &mut self,
        variable: &Variable,
        inherited: Option<&Arc<Location>>,
    ) -> Result<Vec<u8>, ExpandError> {
        let entered = self.binding_context.is_none();
        if entered {
            self.binding_context = Some(variable.definition.clone());
        }
        let nearest = variable.definition.as_ref().or(inherited);
        let result = self.expand_at(&variable.value, nearest);
        if entered {
            self.binding_context = None;
        }
        result.map_err(|error| error.at(variable.definition.as_ref()))
    }

    fn lexical_binding(&self, name: &[u8]) -> Option<&Variable> {
        self.bindings.iter().rev().find_map(|scope| scope.get(name))
    }

    fn lexical_environment_binding(&self, name: &[u8]) -> Option<&Variable> {
        self.bindings
            .iter()
            .rev()
            .enumerate()
            .find_map(|(index, frame)| frame.environment_binding(name, index == 0))
    }

    fn lookup(&self, name: &[u8]) -> Option<&Variable> {
        self.lexical_binding(name)
            .or_else(|| self.store.database_lookup(name))
    }

    fn inherited_active_bindings(&self) -> impl Iterator<Item = &InheritedActiveBinding> {
        std::iter::successors(self.inherited_active.as_deref(), |node| {
            node.parent.as_deref()
        })
        .flat_map(|node| node.keys.iter())
    }

    fn active_call_bindings(&self) -> impl Iterator<Item = &InheritedActiveBinding> {
        self.bindings
            .iter()
            .filter_map(|frame| frame.call_owner.as_ref())
    }

    fn active_binding_key<'a>(
        &'a self,
        binding: &'a InheritedActiveBinding,
    ) -> Option<(&'a [u8], Option<usize>)> {
        let (name, layer) = &binding.key;
        let layer = if let (Some(layer), Some(table)) = (*layer, &binding.table) {
            // A destination reader can give the caller's table a
            // different layer or omit it from its scope entirely.
            Some(self.store.layer_for_binding_table(name, table, layer)?)
        } else {
            *layer
        };
        Some((name, layer))
    }

    fn active_keys(&self) -> impl Iterator<Item = (&[u8], Option<usize>)> {
        self.active
            .iter()
            .map(|(name, layer)| (name.as_slice(), *layer))
            .chain(
                self.inherited_active_bindings()
                    .filter_map(|binding| self.active_binding_key(binding)),
            )
            .chain(
                self.context
                    .preparing_shell_environment
                    .then_some(())
                    .into_iter()
                    .flat_map(|()| self.active_call_bindings())
                    .filter_map(|binding| self.active_binding_key(binding)),
            )
    }
    fn regular_active_count(&self) -> usize {
        self.active.len() + self.inherited_active.as_ref().map_or(0, |node| node.count)
    }

    fn active_count(&self) -> usize {
        self.regular_active_count()
            + if self.context.preparing_shell_environment {
                self.active_call_bindings().count()
            } else {
                0
            }
    }
    fn inherited_call_slots(&self) -> usize {
        self.inherited_active
            .as_ref()
            .map_or(0, |active| active.call_slots)
    }

    fn active_call_slots(&self) -> usize {
        // A named target read can suspend the caller's lexical frames.
        // Its nested calls still mask the same positional slots.
        self.bindings
            .iter()
            .rev()
            .find_map(|frame| frame.call_arguments)
            .unwrap_or_else(|| self.inherited_call_slots())
    }

    fn snapshot_active(&self) -> Option<Arc<ActiveContext>> {
        let call_slots = self.active_call_slots();
        if self.active.is_empty() && call_slots == self.inherited_call_slots() {
            self.inherited_active.clone()
        } else {
            Some(Arc::new(ActiveContext {
                keys: self
                    .active
                    .iter()
                    .map(|key| InheritedActiveBinding {
                        key: key.clone(),
                        table: key
                            .1
                            .and_then(|layer| self.store.history_for_layer(layer))
                            .cloned(),
                    })
                    .collect(),
                parent: self.inherited_active.clone(),
                count: self.regular_active_count(),
                call_slots,
            }))
        }
    }

    fn expand(&mut self, input: &[u8]) -> Result<Vec<u8>, ExpandError> {
        self.expand_at(input, None)
    }

    fn expand_at(
        &mut self,
        input: &[u8],
        nearest: Option<&Arc<Location>>,
    ) -> Result<Vec<u8>, ExpandError> {
        if self.context.is_cancelled() {
            return Err(ExpandError::Cancelled);
        }
        // GNU consumes a C string at each expansion boundary. A NUL returned
        // by a file read does not skip later effects in this same expansion;
        // truncate only after evaluating all remaining source text.
        let input = if input.contains(&0) {
            &input[..input
                .iter()
                .position(|byte| *byte == 0)
                .expect("contains NUL")]
        } else {
            input
        };
        if self.depth >= MAX_DEPTH || input.len() > MAX_OUTPUT {
            return Err(ExpandError::ExpansionLimit);
        }
        self.depth += 1;
        let prior_logical = self.logical_depth;
        self.logical_depth += 1;
        let result = if input.windows(2).any(|pair| matches!(pair, b"$(" | b"${")) {
            if self.depth < DIRECT_DEPTH
                && self.machine_nesting < DIRECT_MACHINES
                && direct::references_only(input)
            {
                self.expand_inner(input, nearest)
            } else if let Some(result) = self.direct_expression(input, nearest) {
                result
            } else {
                self.expand_machine(input, nearest)
            }
        } else {
            self.expand_inner(input, nearest)
        }
        .map(|mut result| {
            if let Some(nul) = result.iter().position(|byte| *byte == 0) {
                result.truncate(nul);
            }
            result
        });
        self.logical_depth = prior_logical;
        self.depth -= 1;
        if self.context.is_cancelled() {
            Err(ExpandError::Cancelled)
        } else {
            result.map_err(|error| self.context.freeze_error(error))
        }
    }

    fn locate_expansion_error(
        &self,
        error: ExpandError,
        nearest: Option<&Arc<Location>>,
    ) -> ExpandError {
        let location = nearest.or_else(|| {
            self.context
                .eval_argument_location
                .as_ref()
                .filter(|_| error.uses_eval_argument_location())
        });
        error.at(location)
    }

    fn expand_inner(
        &mut self,
        input: &[u8],
        nearest: Option<&Arc<Location>>,
    ) -> Result<Vec<u8>, ExpandError> {
        debug_assert!(direct::references_only(input));
        let mut result = Vec::new();
        let mut cursor = 0;
        while cursor < input.len() {
            if input[cursor] != b'$' {
                let end = input[cursor..]
                    .iter()
                    .position(|byte| *byte == b'$')
                    .map_or(input.len(), |offset| cursor + offset);
                push(&mut result, &input[cursor..end])?;
                cursor = end;
                continue;
            }
            if cursor + 1 == input.len() {
                push(&mut result, b"$")?;
                cursor += 1;
                continue;
            }
            match input[cursor + 1] {
                b'$' => {
                    push(&mut result, b"$")?;
                    cursor += 2;
                }
                b'(' | b'{' => {
                    let (end, next, _) = expansion_reference_span(input, cursor + 1)?;
                    let value = self.reference_variable(&input[cursor + 2..end], nearest)?;
                    push(&mut result, &value)?;
                    cursor = next;
                }
                _ => {
                    let expanded =
                        self.reference_variable(&input[cursor + 1..cursor + 2], nearest)?;
                    push(&mut result, &expanded)?;
                    cursor += 2;
                }
            }
        }
        Ok(result)
    }

    fn warn_missing(&mut self, name: &[u8]) -> Result<(), ExpandError> {
        warn_missing(&mut self.context, &self.binding_context, name)
    }

    fn reference_variable(
        &mut self,
        name: &[u8],
        nearest: Option<&Arc<Location>>,
    ) -> Result<Vec<u8>, ExpandError> {
        self.variable_with_warning::<true>(name, nearest)
    }

    fn variable(&mut self, name: &[u8]) -> Result<Vec<u8>, ExpandError> {
        self.variable_with_warning::<false>(name, None)
    }

    fn variable_with_warning<const WARN: bool>(
        &mut self,
        name: &[u8],
        nearest: Option<&Arc<Location>>,
    ) -> Result<Vec<u8>, ExpandError> {
        let (variable, layer) = if let Some(variable) = self.lexical_binding(name) {
            (variable, None)
        } else if let Some((layer, variable)) = self.store.database_lookup_from(name) {
            (variable, Some(layer))
        } else {
            if WARN && self.context.warns_undefined() {
                self.warn_missing(name)?;
            }
            return Ok(Vec::new());
        };
        if variable.scope.variable_names {
            let value = self.store.variable_names(true)?;
            if variable.flavor == Flavor::Simple {
                return Ok(value);
            }
            let mut dynamic = variable.clone();
            dynamic.scope.variable_names = false;
            dynamic.value = value;
            return self.selected_variable(name, &dynamic, layer, nearest);
        }
        if variable.flavor == Flavor::Simple {
            // Simple values need neither definition context nor a temporary
            // owned binding. Copy their bytes once, directly from the store.
            return Ok(variable.value.clone());
        }
        let variable = variable.clone();
        self.selected_variable(name, &variable, layer, nearest)
    }

    /// Resolve only a complete chain with no interpreter effects. A complex
    /// body, append layer or dynamic binding leaves the full evaluator in charge.
    fn literal_chain<'c>(
        &'c self,
        name: &'c [u8],
        variable: &'c Variable,
        layer: Option<usize>,
    ) -> Option<LiteralChain> {
        let (result, lookups) = self.literal_chain_deferred(name, variable, layer)?;
        lookups.commit();
        Some(result)
    }

    fn literal_chain_deferred<'c>(
        &'c self,
        name: &'c [u8],
        variable: &'c Variable,
        layer: Option<usize>,
    ) -> Option<(LiteralChain, crate::database::LookupBatch)> {
        let mut lookups = crate::database::LookupBatch::default();
        let result = self.literal_chain_planned(name, variable, layer, &mut lookups)?;
        Some((result, lookups))
    }

    fn literal_chain_planned<'c>(
        &'c self,
        mut name: &'c [u8],
        mut variable: &'c Variable,
        mut layer: Option<usize>,
        lookups: &mut crate::database::LookupBatch,
    ) -> Option<LiteralChain> {
        let mut seen: std::collections::HashSet<_> = self.active_keys().collect();
        let mut nearest_definition: Option<Arc<Location>> = None;
        loop {
            if self.context.is_cancelled() {
                return Some(LiteralChain::Error(
                    ExpandError::Cancelled
                        .at(variable.definition.as_ref().or(nearest_definition.as_ref())),
                ));
            }
            if variable.scope.variable_names
                || variable.scope.append_outer
                || variable.value.len() > MAX_OUTPUT
            {
                return None;
            }
            let value = c_string_prefix(&variable.value);
            if variable.flavor == Flavor::Simple {
                return Some(LiteralChain::Value(value.to_vec()));
            }
            if !seen.insert((name, layer)) {
                if self.context.preparing_shell_environment {
                    return None;
                }
                return Some(LiteralChain::Error(
                    ExpandError::RecursiveVariable(name.to_vec())
                        .at(variable.definition.as_ref().or(nearest_definition.as_ref())),
                ));
            }
            if let Some(definition) = &variable.definition {
                nearest_definition = Some(definition.clone());
            }
            let Some(next) = literal_alias(value) else {
                return (!value.contains(&b'$')).then(|| LiteralChain::Value(value.to_vec()));
            };
            if let Some(binding) = self.lexical_binding(next) {
                variable = binding;
                layer = None;
            } else {
                self.store.plan_database_lookup(next, lookups)?;
                if let Some((next_layer, binding)) = self.store.lookup_from(next, 0) {
                    variable = binding;
                    layer = Some(next_layer);
                } else {
                    return Some(LiteralChain::Missing {
                        name: next.to_vec(),
                        definition: nearest_definition,
                    });
                }
            }
            name = next;
        }
    }

    fn selected_environment_variable(
        &mut self,
        name: &[u8],
        variable: &Variable,
        layer: usize,
    ) -> Result<Vec<u8>, ExpandError> {
        if !variable.scope.variable_names {
            return self.selected_variable(name, variable, Some(layer), None);
        }
        // Environment selection uses the stored value without a special lookup.
        let value = self
            .store
            .bindings_at_layer(layer)
            .and_then(Bindings::cached_variable_names)
            .unwrap_or_else(|| variable.value.clone());
        if variable.flavor == Flavor::Simple {
            return Ok(value);
        }
        let mut stored = variable.clone();
        stored.scope.variable_names = false;
        stored.value = value;
        self.selected_variable(name, &stored, Some(layer), None)
    }

    fn selected_variable(
        &mut self,
        name: &[u8],
        variable: &Variable,
        layer: Option<usize>,
        nearest: Option<&Arc<Location>>,
    ) -> Result<Vec<u8>, ExpandError> {
        if variable.scope.variable_names {
            let value = self.store.variable_names(true)?;
            if variable.flavor == Flavor::Simple {
                return Ok(value);
            }
            let mut dynamic = variable.clone();
            dynamic.scope.variable_names = false;
            dynamic.value = value;
            return self.selected_variable(name, &dynamic, layer, nearest);
        }
        if variable.flavor == Flavor::Simple {
            // Already-expanded values need no temporary definition context.
            return Ok(variable.value.clone());
        }
        if literal_alias(&variable.value).is_some()
            && let Some(chain) = self.literal_chain(name, variable, layer)
        {
            return match chain {
                LiteralChain::Value(value) => Ok(value),
                LiteralChain::Error(error) => Err(error),
                LiteralChain::Missing { name, definition } => {
                    let entered = self.binding_context.is_none();
                    if entered {
                        self.binding_context = Some(variable.definition.clone());
                    }
                    let result = if self.context.warns_undefined() {
                        self.warn_missing(&name)
                    } else {
                        Ok(())
                    };
                    if entered {
                        self.binding_context = None;
                    }
                    result
                        .map(|()| Vec::new())
                        .map_err(|error| error.at(definition.as_ref()))
                }
            };
        }
        if variable.value.contains(&b'$')
            && let Some(result) = self.expand_linear(name, variable, layer, nearest)
        {
            return result;
        }
        if variable.value.contains(&b'$')
            && let Some(result) = self.expand_text_program(name, variable, layer)
        {
            return result;
        }
        if self
            .active_keys()
            .any(|(active, active_layer)| active == name && active_layer == layer)
        {
            return self.recursive_binding(name, variable);
        }
        self.active.push((name.to_vec(), layer));
        let result = self.expand_layer(name, variable, layer, false, nearest);
        self.active.pop();
        result
    }

    fn recursive_binding(
        &mut self,
        name: &[u8],
        variable: &Variable,
    ) -> Result<Vec<u8>, ExpandError> {
        if self.context.preparing_shell_environment {
            self.context
                .recursive_shell_export(variable.definition.as_deref(), name);
            Ok(self.context.original_environment(name))
        } else {
            Err(ExpandError::RecursiveVariable(name.to_vec()).at(variable.definition.as_ref()))
        }
    }

    fn expand_layer(
        &mut self,
        name: &[u8],
        variable: &Variable,
        layer: Option<usize>,
        append_started: bool,
        nearest: Option<&Arc<Location>>,
    ) -> Result<Vec<u8>, ExpandError> {
        if variable.scope.variable_names {
            // Outer metadata uses its stored snapshot, without a second lookup.
            let mut dynamic = variable.clone();
            dynamic.scope.variable_names = false;
            dynamic.value = self.store.variable_names(false)?;
            return self.expand_layer(name, &dynamic, layer, append_started, nearest);
        }
        let mut value = Vec::new();
        let mut selected =
            layer.and_then(|layer| self.store.outer_append_start(layer, name, variable));
        if selected.is_none() {
            self.append_layer_body(&mut value, variable, nearest)?;
            return Ok(value);
        }
        if !append_started {
            self.store.record_database_lookup(name);
        }
        // Select the append chain before any body effects. Keep its values
        // owned, but resume pending target parts from any newly published
        // table after an outer part evaluates a target declaration.
        let revision = self.store.target_scope_revision;
        let mut outers = Vec::new();
        let mut extra = 0usize;
        while let Some(index) = selected {
            if self.context.is_cancelled() {
                return Err(ExpandError::Cancelled);
            }
            let Some((outer_layer, outer)) = self.store.database_append_outer(name, index) else {
                break;
            };
            let mut outer = outer.clone();
            if outer.scope.variable_names {
                outer.scope.variable_names = false;
                outer.value = self.store.variable_names(false)?;
            }
            if outers.len() >= MAX_DEPTH - 1 {
                extra = extra.saturating_add(
                    outer.value.capacity() + 2 * std::mem::size_of::<Variable>() + 256,
                );
                if extra > MAX_OUTPUT {
                    return Err(ExpandError::ExpansionLimit);
                }
            }
            selected = self.store.outer_append_start(outer_layer, name, &outer);
            outers.push((outer_layer, outer));
        }
        let bodies = outers
            .iter()
            .rev()
            .map(|(layer, body)| (Some(*layer), body))
            .chain(std::iter::once((layer, variable)));
        for (index, (owner, body)) in bodies.enumerate() {
            if index != 0 && !value.is_empty() {
                push(&mut value, b" ")?;
            }
            let current = owner
                .and_then(|layer| self.store.refreshed_append_binding(name, layer, revision))
                .cloned();
            self.append_layer_body(&mut value, current.as_ref().unwrap_or(body), nearest)?;
        }
        Ok(value)
    }

    fn append_layer_body(
        &mut self,
        value: &mut Vec<u8>,
        variable: &Variable,
        nearest: Option<&Arc<Location>>,
    ) -> Result<(), ExpandError> {
        if variable.flavor == Flavor::Simple {
            push(value, &variable.value)
        } else {
            push(value, &self.expand_binding(variable, nearest)?)
        }
    }

    fn filesystem(
        &mut self,
        name: &[u8],
        effect: FilesystemEffect<'_>,
    ) -> Result<Vec<u8>, ExpandError> {
        match self.context.perform_filesystem(effect) {
            None => Err(ExpandError::Unsupported(name.to_vec())),
            Some(Err(FilesystemError::Unlocated(message))) => {
                Err(ExpandError::UnlocatedError(message))
            }
            Some(Err(FilesystemError::Caller(message))) => Err(ExpandError::ContextualUserError {
                message,
                location: self.context.location.cloned().map(Arc::new),
            }),
            Some(Ok(bytes)) if bytes.len() > MAX_OUTPUT => Err(ExpandError::ExpansionLimit),
            Some(Ok(bytes)) => Ok(bytes),
        }
    }

    fn environment_variable(
        &mut self,
        name: &[u8],
        variable: &Variable,
        layer: usize,
    ) -> Result<Vec<u8>, ExpandError> {
        let tracked = self.store.global_layer(layer)
            && variable.flavor == Flavor::Recursive
            && variable.value.contains(&b'$')
            && self.store.database_mut().is_some();
        if tracked {
            self.store
                .database_mut()
                .unwrap()
                .exporting
                .push(name.to_vec());
        }
        let result = if variable.flavor == Flavor::Recursive
            && self
                .store
                .outer_append_start(layer, name, variable)
                .is_some()
        {
            let Some((first_layer, first)) = self.store.database_lookup_from(name) else {
                if tracked {
                    self.store.database_mut().unwrap().exporting.pop();
                }
                return Ok(Vec::new());
            };
            let first = first.clone();
            self.active.push((name.to_vec(), Some(layer)));
            let prior = self.binding_context.replace(variable.definition.clone());
            let result = self.expand_layer(name, &first, Some(first_layer), true, None);
            self.binding_context = prior;
            self.active.pop();
            result
        } else {
            self.selected_environment_variable(name, variable, layer)
        };
        if tracked {
            self.store.database_mut().unwrap().exporting.pop();
        }
        result
    }

    fn shell_assignment(&mut self, input: &[u8]) -> Result<Vec<u8>, ExpandError> {
        if !self.context.has_shell() {
            return Err(ExpandError::Unsupported(b"!=".to_vec()));
        }
        let command = self.expand(input)?;
        self.shell(&command, false)
    }

    fn shell_export_expanding(&self, name: &[u8], layer: Option<usize>) -> bool {
        let Some(layer) = layer else {
            return self
                .active_keys()
                .any(|(active, layer)| active == name && layer.is_none());
        };
        let table = self.store.history_for_layer(layer);
        self.active.iter().any(|(active, active_layer)| {
            active == name
                && active_layer.is_some_and(|active_layer| {
                    active_layer == layer
                        || self
                            .store
                            .history_for_layer(active_layer)
                            .zip(table)
                            .is_some_and(|(active, selected)| active.same_table(selected))
                })
        }) || self.active_call_bindings().any(|active| {
            active.key.0 == name && self.active_binding_key(active) == Some((name, Some(layer)))
        }) || self.inherited_active_bindings().any(|active| {
            // A nested reader can give the same logical table a different
            // layer number. Keep the conservative fallback for stores whose
            // callers did not enable table history.
            active.key.0 == name
                && active.key.1.is_some()
                && active
                    .table
                    .as_ref()
                    .zip(table)
                    .is_none_or(|(active, selected)| active.same_table(selected))
        })
    }

    fn shell_export_default(name: &[u8], origin: Origin, export_all: bool) -> bool {
        name.first()
            .is_some_and(|byte| byte.is_ascii_alphabetic() || *byte == b'_')
            && name
                .iter()
                .all(|byte| byte.is_ascii_alphanumeric() || *byte == b'_')
            && (matches!(
                origin,
                Origin::Environment | Origin::EnvironmentOverride | Origin::CommandLine
            ) || (export_all && !matches!(origin, Origin::Default | Origin::Automatic)))
    }

    fn shell_environment(&mut self) -> Result<Vec<(Vec<u8>, EnvironmentValue)>, ExpandError> {
        let export_all_enabled = |store: &StoreAccess<'_>| match store {
            StoreAccess::Database(db) | StoreAccess::Scoped { database: db, .. } => {
                db.export_all_for_shell()
            }
            _ => false,
        };
        let initial_export_all = export_all_enabled(&self.store);
        let snapshot = self.store.for_environment();
        // Only the innermost environment scope exposes private bindings.
        let local_private = self.bindings.is_empty();
        let names = snapshot.environment_order_with_lexical(&self.bindings, |name, variable| {
            snapshot
                .resolve_export_policy_visible(name, local_private)
                .unwrap_or_else(|| {
                    Self::shell_export_default(name, variable.origin, initial_export_all)
                })
        });
        let selected: Vec<_> = names
            .into_iter()
            .filter_map(|name| {
                if self.lexical_environment_binding(&name).is_some() {
                    Some((name, None))
                } else {
                    snapshot.lookup_from_visible(&name, 0, local_private).map(
                        |(layer, variable)| {
                            // Resolve inherited policy before any export can run effects.
                            snapshot.resolve_selected_export_policy(
                                &name,
                                layer,
                                variable,
                                local_private,
                            );
                            (name, Some(layer))
                        },
                    )
                }
            })
            .collect();
        let mut environment = Vec::new();
        for (name, layer) in selected {
            // An earlier export expansion can change the default export policy.
            let export_all = export_all_enabled(&self.store);
            let current;
            let binding = if let Some(layer) = layer {
                current = self.store.for_environment();
                current
                    .bindings_at_layer(layer)
                    .and_then(|table| table.get(name.as_slice()))
            } else {
                self.lexical_environment_binding(&name)
            };
            let Some(variable) = binding else {
                environment.push((name, EnvironmentValue::Remove));
                continue;
            };
            let export = variable
                .export_policy()
                .unwrap_or_else(|| Self::shell_export_default(&name, variable.origin, export_all));
            if !export {
                environment.push((name, EnvironmentValue::Remove));
                continue;
            }
            // MAKEFLAGS keeps its expansion semantics when inherited.
            let imported_raw = name != b"MAKEFLAGS"
                && matches!(
                    variable.origin,
                    Origin::Environment | Origin::EnvironmentOverride
                );
            // The original environment is used only when expanding the
            // selected recursive binding would re-enter that same binding.
            if !imported_raw
                && variable.flavor == Flavor::Recursive
                && self.shell_export_expanding(&name, layer)
            {
                let definition = variable.definition.clone();
                self.context
                    .recursive_shell_export(definition.as_deref(), &name);
                environment.push((name, EnvironmentValue::Original));
                continue;
            }
            let origin = variable.origin;
            let value = match layer {
                _ if imported_raw => variable.value.clone(),
                Some(layer) => self.environment_variable(&name, &variable.clone(), layer)?,
                None if variable.flavor == Flavor::Recursive => {
                    self.selected_variable(&name, &variable.clone(), None, None)?
                }
                None => variable.value.clone(),
            };
            environment.push((name, EnvironmentValue::Set { value, origin }));
        }
        Ok(environment)
    }

    fn shell(&mut self, command: &[u8], trim_newlines: bool) -> Result<Vec<u8>, ExpandError> {
        if matches!(self.store, StoreAccess::Read(_)) {
            return Err(ExpandError::Unsupported(b"shell".to_vec()));
        }
        let warnings = self.context.replace_undefined_warnings(false);
        let configuration = (|| {
            let shell = self.variable(b"SHELL")?;
            let posix = matches!(&self.store,
                StoreAccess::Database(db) | StoreAccess::Scoped { database: db, .. } if db.posix);
            let flags = match self.lookup(b".SHELLFLAGS") {
                // POSIX mode can outlive the scope where its defaults were installed.
                Some(variable) if posix && variable.origin == Origin::Default => b"-ec".to_vec(),
                Some(variable) => {
                    let raw = variable.value.clone();
                    self.expand(&raw)?
                }
                None => Vec::new(),
            };
            let ifs = if self.lookup(b"IFS").is_some() {
                Some(self.variable(b"IFS")?)
            } else {
                None
            };
            Ok::<_, ExpandError>((shell, flags, ifs))
        })();
        self.context.replace_undefined_warnings(warnings);
        let (shell, flags, ifs) = configuration?;
        let blank = command.iter().all(|byte| matches!(byte, b' ' | b'\t'));
        if blank
            || (shell_continuation_has_no_words(command)
                && shell == b"/bin/sh"
                && matches!(flags.as_slice(), b"-c" | b"-ec")
                && ifs.as_ref().is_none_or(|value| {
                    value
                        .iter()
                        .all(|byte| matches!(byte, b' ' | b'\t' | b'\n'))
                }))
        {
            if self.context.is_cancelled() {
                return Err(ExpandError::UnlocatedError(b"interrupted".to_vec()));
            }
            return Ok(Vec::new());
        }
        // Configuration selects this call before recursive exports can run eval.
        let one_shell = self.store.one_shell;
        let prior = std::mem::replace(&mut self.context.preparing_shell_environment, true);
        let environment = self.shell_environment();
        self.context.preparing_shell_environment = prior;
        let environment = environment?;
        let original_shell = self.store.original_shell.clone();
        if self.context.is_cancelled() {
            return Err(ExpandError::UnlocatedError(b"interrupted".to_vec()));
        }
        let receiver = self
            .context
            .shell_receiver()
            .ok_or_else(|| ExpandError::Unsupported(b"shell".to_vec()))?;
        let reading_location = self.context.location;
        let result = {
            let mut service_workers = self.context.native_runtime().map(|runtime| {
                let host = &mut *self;
                move || runtime.service_waiting_workers(host)
            });
            receiver(ShellRequest {
                command,
                shell: &shell,
                flags: &flags,
                ifs: ifs.as_deref(),
                environment: &environment,
                original_shell: original_shell.as_deref(),
                reading_location,
                one_shell,
                service_workers: service_workers
                    .as_mut()
                    .map(|service| service as &mut crate::diagnostic::ShellWorkers<'_>),
            })?
        };
        if let Some(status) = result.status {
            let status = status.to_string();
            if let Some(frame) = self.bindings.last_mut() {
                // A completion writes only to the active scope. Its automatic
                // bindings retain precedence over the override origin.
                let name = b".SHELLSTATUS".as_slice();
                if let Some(previous) = frame.get_mut(name) {
                    if previous.origin <= Origin::Override {
                        previous.value = status.into_bytes();
                    }
                } else {
                    let mut variable = local(status.into_bytes());
                    variable.origin = Origin::Override;
                    frame.insert(name.to_vec(), variable);
                }
            } else if let StoreAccess::Scoped {
                database,
                variables,
            } = &mut self.store
            {
                database.define_file_shell_status(variables, status.as_bytes())?;
            } else {
                self.store
                    .writable()
                    .expect("mutable shell host")
                    .define_shell_status(status.as_bytes())?;
            }
        }
        if result.stdout.len() > MAX_OUTPUT {
            return Err(ExpandError::ExpansionLimit);
        }
        let mut output = Vec::new();
        let mut index = 0;
        while index < result.stdout.len() {
            let byte = result.stdout[index];
            if byte == 0 {
                break;
            }
            if byte == b'\r' && result.stdout.get(index + 1) == Some(&b'\n') {
                index += 1;
            }
            output.push(if result.stdout[index] == b'\n' {
                b' '
            } else {
                byte
            });
            index += 1;
        }
        // An assignment drops one trailing newline. The shell function drops all of them.
        let mut end = result
            .stdout
            .iter()
            .position(|byte| *byte == 0)
            .unwrap_or(result.stdout.len());
        let mut folded = 0;
        while end > 0 && result.stdout[end - 1] == b'\n' {
            folded += 1;
            end -= 1;
            if end > 0 && result.stdout[end - 1] == b'\r' {
                end -= 1;
            }
            if !trim_newlines {
                break;
            }
        }
        output.truncate(output.len().saturating_sub(folded));
        Ok(output)
    }

    fn finish_database_expansion(
        mut self,
        result: Result<Vec<u8>, ExpandError>,
    ) -> Result<Vec<u8>, ExpandError> {
        self.store
            .database_mut()
            .expect("database expansion")
            .evaluation_bindings = self.bindings;
        result
    }

    fn retain_native_fatal_expansion(&mut self) {
        if !self.context.needs_fatal_expansion_context() {
            return;
        }
        // Make finalizers see the scope at the error, while normal evaluator
        // unwinding still restores its active variable and lexical frames.
        let active = self.snapshot_active();
        let (database, scope) = match &mut self.store {
            StoreAccess::Database(database) => (database, None),
            StoreAccess::Scoped {
                database,
                variables,
            } => (database, Some((**variables).clone())),
            _ => return,
        };
        if database.native_fatal_context.is_none() {
            database.native_fatal_context = Some(Box::new(crate::parser::NativeFatalContext {
                location: self.context.location.cloned(),
                scope,
                bindings: self.bindings.clone(),
                active,
            }));
        }
    }

    fn evaluate_buffer_at(
        &mut self,
        first: &[u8],
        location: Option<&Location>,
        expanding_location: Option<&Arc<Location>>,
    ) -> Result<Vec<u8>, ExpandError> {
        let active = self.snapshot_active();
        let mut context = self.context.reborrow();
        if let Some(location) = expanding_location {
            context.eval_argument_location = Some(Arc::clone(location));
        }
        let result = match &mut self.store {
            StoreAccess::Database(db) => {
                db.evaluate_in(first, location, None, &mut self.bindings, active, context)
            }
            StoreAccess::Scoped {
                database,
                variables,
            } => {
                let result = database.evaluate_in(
                    first,
                    location,
                    Some(*variables),
                    &mut self.bindings,
                    active,
                    context,
                );
                database.refresh_scoped_variables(variables);
                result
            }
            _ => return Err(ExpandError::Unsupported(b"eval".to_vec())),
        };
        result.map_err(evaluation_error)?;
        Ok(Vec::new())
    }

    fn expand_native(&mut self, input: &[u8]) -> Result<Vec<u8>, ExpandError> {
        let Some(stack) = self.context.evaluation_stack else {
            return self.expand(input);
        };
        let mut result = None;
        let ran = stack.run(&mut || {
            // The adapter bounds/reserves this original Rust host stack before
            // reentry. Keep logical depth, scopes and active keys intact.
            let physical_depth = std::mem::replace(&mut self.depth, 0);
            result = Some(self.expand(input));
            self.depth = physical_depth;
            Ok(())
        });
        match ran {
            Some(Ok(())) => result.unwrap_or_else(|| {
                Err(ExpandError::FileError(
                    b"rmake: native expansion stack storage limit exceeded".to_vec(),
                ))
            }),
            Some(Err(error)) => Err(evaluation_error(error)),
            None => Err(ExpandError::FileError(
                b"rmake: native expansion stack storage limit exceeded".to_vec(),
            )),
        }
    }

    fn native_function(&self, name: &[u8]) -> Option<std::rc::Rc<crate::native::NativeFunction>> {
        self.context.lookup_native_function(name)
    }

    fn reference_span(
        &self,
        input: &[u8],
        opening: usize,
    ) -> Result<(usize, usize, bool), ExpandError> {
        expansion_reference_span_with(input, opening, |name| {
            arity(name).is_some() || self.native_function(name).is_some()
        })
    }

    fn invoke_native(
        &mut self,
        function: &crate::native::NativeFunction,
        name: &[u8],
        args: &[Vec<u8>],
    ) -> Result<Vec<u8>, ExpandError> {
        if self.context.is_cancelled() {
            return Err(ExpandError::Cancelled);
        }
        if args.len() < usize::from(function.minimum) {
            self.retain_native_fatal_expansion();
            return Err(ExpandError::InsufficientArguments {
                function: name.to_vec(),
                count: args.len(),
            });
        }
        if self.context.has_filesystem() {
            self.filesystem(name, FilesystemEffect::InvalidateDirectoryCache)?;
        }
        let mut value = function.callback.invoke(name, args, self)?;
        if let Some(end) = value.iter().position(|&byte| byte == 0) {
            value.truncate(end);
        }
        if value.len() > MAX_OUTPUT {
            return Err(ExpandError::ExpansionLimit);
        }
        Ok(value)
    }

    fn eager_function(
        &mut self,
        name: &[u8],
        args: &[Vec<u8>],
        nearest: Option<&Arc<Location>>,
    ) -> Result<Vec<u8>, ExpandError> {
        if name == b"eval" {
            // An implicit prerequisite has no reader location of its own.
            // Its evaluated buffer starts at the outermost binding, even
            // when a nested variable contains the actual eval expression.
            let binding = if self.context.location.is_none()
                && self
                    .context
                    .target_reads
                    .as_deref()
                    .is_some_and(|reads| reads.is_secondary_expansion())
            {
                self.binding_context.clone().flatten()
            } else {
                None
            };
            self.evaluate_buffer_at(
                args.first().map(Vec::as_slice).unwrap_or_default(),
                self.context.location.or(binding.as_deref()),
                nearest,
            )
        } else {
            self.eager_builtin(name, args)
        }
    }

    fn too_few_builtin_arguments(&mut self, function: &[u8], count: usize) -> ExpandError {
        self.retain_native_fatal_expansion();
        ExpandError::InsufficientArguments {
            function: function.to_vec(),
            count,
        }
    }

    fn eager_builtin(&mut self, name: &[u8], args: &[Vec<u8>]) -> Result<Vec<u8>, ExpandError> {
        if let Some((minimum, _)) = arity(name)
            && args.len() < minimum
        {
            return Err(self.too_few_builtin_arguments(name, args.len()));
        }
        let first = args.first().map(Vec::as_slice).unwrap_or_default();
        match name {
            b"shell" => self.shell(first, true),

            b"wildcard" => {
                let session = self.store.begin_filename_session(first.contains(&b'~'));
                let result = (|| {
                    let mut output = Vec::new();
                    use crate::filenames::{FilenameEvent, FilenameMode, sequence_events};
                    for event in sequence_events(first, true, FilenameMode::Literal) {
                        let FilenameEvent::Name {
                            name: mut pattern,
                            emit,
                            offset,
                        } = event
                        else {
                            continue;
                        };
                        if session {
                            pattern = self.store.write_filename(&pattern, offset);
                        }
                        if !emit {
                            continue;
                        }
                        if pattern.starts_with(b"~") {
                            let expanded = if pattern.len() == 1 || pattern[1] == b'/' {
                                let warnings = self.context.replace_undefined_warnings(false);
                                let home = self.variable(b"HOME");
                                self.context.replace_undefined_warnings(warnings);
                                let home = home?;
                                let suffix = self.store.filename_suffix(&pattern);
                                if home.is_empty() {
                                    let mut expanded =
                                        self.filesystem(name, FilesystemEffect::Tilde(b"~"))?;
                                    if !expanded.is_empty() {
                                        push(&mut expanded, &suffix)?;
                                    }
                                    expanded
                                } else {
                                    let mut expanded = home;
                                    push(&mut expanded, &suffix)?;
                                    expanded
                                }
                            } else {
                                self.filesystem(name, FilesystemEffect::Tilde(&pattern))?
                            };
                            if !expanded.is_empty() {
                                pattern = expanded;
                            }
                        }
                        if let Some((_, member)) = crate::filenames::archive_parts(&pattern)
                            && member.starts_with(b"(")
                            && member.ends_with(b")")
                        {
                            return Err(ExpandError::system(
                                crate::messages::Message::UnsupportedArchiveSymbol(&pattern),
                            ));
                        }
                        let matches =
                            self.filesystem(name, FilesystemEffect::Wildcard(&pattern))?;
                        if !matches.is_empty() {
                            if !output.is_empty() {
                                push(&mut output, b" ")?;
                            }
                            push(&mut output, &matches)?;
                        }
                    }
                    Ok(output)
                })();
                self.store.end_filename_session(session);
                result
            }
            b"file" => {
                let (offset, read, append) = match first {
                    [b'>', b'>', ..] => (2, false, true),
                    [b'>', ..] => (1, false, false),
                    [b'<', ..] => (1, true, false),
                    _ => {
                        return Err(ExpandError::FileArgument(
                            FileArgumentError::InvalidOperation(first.to_vec()),
                        ));
                    }
                };
                let path = words(&first[offset..])
                    .next()
                    .ok_or(ExpandError::FileArgument(FileArgumentError::MissingName))?;
                if read {
                    if args.len() > 1 {
                        return Err(ExpandError::FileArgument(FileArgumentError::ExtraValue));
                    }
                    self.filesystem(name, FilesystemEffect::ReadFile(path))
                } else {
                    self.filesystem(
                        name,
                        FilesystemEffect::WriteFile {
                            path,
                            text: args.get(1).map(Vec::as_slice),
                            append,
                        },
                    )?;
                    Ok(Vec::new())
                }
            }
            b"realpath" => {
                let mut result = Vec::new();
                for path in words(first) {
                    let canonical = self.filesystem(name, FilesystemEffect::Realpath(path))?;
                    if !canonical.is_empty() {
                        if !result.is_empty() {
                            push(&mut result, b" ")?;
                        }
                        push(&mut result, &canonical)?;
                    }
                }
                Ok(result)
            }
            b"error" => args.first().map_or_else(
                || Ok(Vec::new()),
                |message| {
                    self.retain_native_fatal_expansion();
                    Err(match &self.binding_context {
                        Some(location) => ExpandError::ContextualUserError {
                            message: message.clone(),
                            location: location.clone(),
                        },
                        None => ExpandError::UserError(message.clone()),
                    })
                },
            ),
            b"info" | b"warning" => {
                if let Some(message) = args.first() {
                    let output = if name == b"info" {
                        Output::Info(message)
                    } else {
                        Output::Warning {
                            location: self.context.location.or(self
                                .binding_context
                                .as_ref()
                                .and_then(|location| location.as_deref())),
                            message,
                        }
                    };
                    if !self.context.emit(output) {
                        return Err(ExpandError::Unsupported(name.to_vec()));
                    }
                }
                Ok(Vec::new())
            }
            b"strip" => join_words(words(first)),
            b"subst" => substitute(first, &args[1], &args[2]),
            b"patsubst" => pattern_substitute(first, &args[1], &args[2]),
            b"findstring" => {
                let found = match first {
                    [] => true,
                    [byte] if args[1].len() >= 64 => args[1].contains(byte),
                    _ => args[1].windows(first.len()).any(|word| word == first),
                };
                Ok(if found { first.to_vec() } else { Vec::new() })
            }
            b"filter" | b"filter-out" => {
                let patterns: Vec<_> = words(first).map(Pattern::new).collect();
                join_words(words(&args[1]).filter(|word| {
                    patterns
                        .iter()
                        .any(|pattern| pattern.matches(word).is_some())
                        == (name == b"filter")
                }))
            }
            b"sort" => {
                let mut list: Vec<_> = words(first).collect();
                // The pinned Linux GNU 4.4.1 profile compares the first byte
                // as a signed char, then the remaining string as unsigned
                // bytes. This observable ordering is not ordinary byte sort.
                list.sort_unstable_by(|left, right| {
                    (left[0] as i8)
                        .cmp(&(right[0] as i8))
                        .then_with(|| left.cmp(right))
                });
                list.dedup();
                join_words(list)
            }
            b"words" => Ok(words(first).count().to_string().into_bytes()),
            b"word" => {
                let index = word_index(first, WordIndexOperand::WordFirst)?;
                if index <= 0 {
                    self.retain_native_fatal_expansion();
                    return Err(ExpandError::WordIndexZero);
                }
                Ok(words(&args[1])
                    .nth(usize::try_from(index).unwrap_or(usize::MAX) - 1)
                    .unwrap_or_default()
                    .to_vec())
            }
            b"wordlist" => {
                let start = word_index(first, WordIndexOperand::WordlistFirst)?;
                if start < 1 {
                    return Err(ExpandError::WordlistIndexBounds(
                        Message::InvalidWordIndex {
                            operand: WordIndexOperand::WordlistFirst,
                            problem: WordIndexProblem::Invalid(start.to_string().as_bytes()),
                        }
                        .owned(),
                    ));
                }
                let end = word_index(&args[1], WordIndexOperand::WordlistSecond)?;
                if end < 0 {
                    return Err(ExpandError::WordlistIndexBounds(
                        Message::InvalidWordIndex {
                            operand: WordIndexOperand::WordlistSecond,
                            problem: WordIndexProblem::Invalid(end.to_string().as_bytes()),
                        }
                        .owned(),
                    ));
                }
                if end < start {
                    return Ok(Vec::new());
                }
                let start = usize::try_from(start).unwrap_or(usize::MAX);
                let end = usize::try_from(end).unwrap_or(usize::MAX);
                // Unlike most word functions, wordlist retains the whitespace
                // between selected words from the expanded input.
                let mut spans = word_spans(&args[2]);
                let Some((start_byte, first_end)) = spans.nth(start - 1) else {
                    return Ok(Vec::new());
                };
                let end_byte = spans
                    .take(end - start)
                    .last()
                    .map_or(first_end, |(_, end)| end);
                Ok(args[2][start_byte..end_byte].to_vec())
            }
            b"firstword" => Ok(words(first).next().unwrap_or_default().to_vec()),
            b"lastword" => Ok(words(first).last().unwrap_or_default().to_vec()),
            b"dir" | b"notdir" | b"suffix" | b"basename" => {
                let mut output = Vec::new();
                let mut count = 0;
                for word in words(first) {
                    let slash = word.iter().rposition(|byte| *byte == b'/');
                    let filename_start = slash.map_or(0, |position| position + 1);
                    let dot = word[filename_start..]
                        .iter()
                        .rposition(|byte| *byte == b'.')
                        .map(|position| position + filename_start);
                    let item: &[u8] = match name {
                        b"dir" => slash.map_or(b"./".as_slice(), |position| &word[..position + 1]),
                        b"notdir" => &word[filename_start..],
                        b"suffix" => {
                            let Some(position) = dot else { continue };
                            &word[position..]
                        }
                        _ => &word[..dot.unwrap_or(word.len())],
                    };
                    if count != 0 {
                        push(&mut output, b" ")?;
                    }
                    push(&mut output, item)?;
                    count += 1;
                }
                Ok(output)
            }
            b"addprefix" | b"addsuffix" => {
                let mut output = Vec::new();
                for (index, word) in words(&args[1]).enumerate() {
                    if index != 0 {
                        push(&mut output, b" ")?;
                    }
                    if name == b"addprefix" {
                        push(&mut output, first)?;
                    }
                    push(&mut output, word)?;
                    if name == b"addsuffix" {
                        push(&mut output, first)?;
                    }
                }
                Ok(output)
            }
            b"join" => {
                let mut right = words(&args[1]);
                let mut output = Vec::new();
                for left_word in words(first) {
                    if !output.is_empty() {
                        push(&mut output, b" ")?;
                    }
                    push(&mut output, left_word)?;
                    push(&mut output, right.next().unwrap_or_default())?;
                }
                for right_word in right {
                    if !output.is_empty() {
                        push(&mut output, b" ")?;
                    }
                    push(&mut output, right_word)?;
                }
                Ok(output)
            }
            b"origin" | b"flavor" | b"value" => {
                let variable = self.lookup(first);
                let special = variable.is_some_and(|variable| variable.scope.variable_names);
                let dynamic = if special {
                    Some(self.store.variable_names(true)?)
                } else {
                    None
                };
                match name {
                    b"origin" => Ok(variable
                        .map_or(b"undefined".as_slice(), |value| value.origin.name())
                        .to_vec()),
                    b"flavor" => Ok(match variable.map(|value| value.flavor) {
                        None => b"undefined".to_vec(),
                        Some(Flavor::Recursive) => b"recursive".to_vec(),
                        Some(Flavor::Simple) => b"simple".to_vec(),
                    }),
                    _ => Ok(dynamic.unwrap_or_else(|| {
                        variable.map_or_else(Vec::new, |value| value.value.clone())
                    })),
                }
            }
            b"abspath" => {
                let directory = match &self.store.working_directory {
                    StartingDirectory::Unconfigured => {
                        return Err(ExpandError::Unsupported(
                            b"abspath without invocation directory".to_vec(),
                        ));
                    }
                    StartingDirectory::Pending => None,
                    StartingDirectory::Selected(directory) => Some(directory.as_ref()),
                };
                let paths =
                    words(first).filter(|path| directory.is_some() || path.starts_with(b"/"));
                let mut output = Vec::new();
                let mut parts = Vec::new();
                let mut normalized = Vec::new();
                for path in paths {
                    let Some(path) =
                        absolute_path(directory.unwrap_or(b"/"), path, &mut parts, &mut normalized)
                    else {
                        continue;
                    };
                    if !output.is_empty() {
                        push(&mut output, b" ")?;
                    }
                    push(&mut output, path)?;
                }
                Ok(output)
            }
            _ => Err(ExpandError::Unsupported(name.to_vec())),
        }
    }
}

fn local(value: Vec<u8>) -> Variable {
    Variable {
        value,
        flavor: Flavor::Simple,
        origin: Origin::Automatic,
        definition: None,
        scope: ScopeMetadata::default(),
    }
}

impl crate::native::NativeHost for Expansion<'_, '_> {
    fn guile_callback(&mut self, callback: crate::native::GuileCallback<'_>) {
        self.context.guile_callback(callback);
    }

    fn registered_function_name(&mut self, name: &[u8]) {
        self.store.registered_function_name(name);
    }
    fn expand(&mut self, input: &[u8]) -> Result<Vec<u8>, ExpandError> {
        self.expand_native(input)
    }

    fn evaluate(&mut self, input: &[u8], location: Option<&Location>) -> Result<(), ExpandError> {
        let location = location.or(self.context.location);
        self.evaluate_buffer_at(input, location, None).map(|_| ())
    }

    fn emit(&mut self, event: Output<'_>) -> bool {
        self.context.emit(event)
    }
}

pub(crate) fn evaluation_error(error: crate::parser::ParseError) -> ExpandError {
    let diagnostic = error.message;
    let original = if diagnostic.is_unlocated() {
        ExpandError::UnlocatedError(diagnostic.as_bytes().to_vec())
    } else if error.unlocated {
        ExpandError::FileError(diagnostic.as_bytes().to_vec())
    } else {
        ExpandError::Located {
            location: Arc::new(error.location),
            error: Box::new(ExpandError::FileError(diagnostic.as_bytes().to_vec())),
        }
    };
    original.preserve_frozen(diagnostic)
}

struct Decimal<'a> {
    negative: bool,
    digits: &'a [u8],
}

impl<'a> Decimal<'a> {
    fn parse(original: &'a [u8], second: bool) -> Result<Self, ExpandError> {
        // GNU's numeric whitespace also includes VT, unlike Rust's ASCII
        // whitespace predicate. Keep this local to the numeric grammar.
        let start = original
            .iter()
            .position(|byte| !gnu_whitespace(byte))
            .unwrap_or(original.len());
        let end = original
            .iter()
            .rposition(|byte| !gnu_whitespace(byte))
            .map_or(start, |index| index + 1);
        let value = &original[start..end];
        let (negative, digits) = match value.first() {
            Some(b'-') => (true, &value[1..]),
            Some(b'+') => (false, &value[1..]),
            _ => (false, value),
        };
        if digits.is_empty() || !digits.iter().all(u8::is_ascii_digit) {
            return Err(ExpandError::InvalidInteger {
                second,
                value: original.to_vec(),
                empty: value.is_empty(),
            });
        }
        let nonzero = digits.iter().position(|byte| *byte != b'0');
        Ok(match nonzero {
            Some(start) => Self {
                negative,
                digits: &digits[start..],
            },
            None => Self {
                negative: false,
                digits: b"0",
            },
        })
    }

    fn compare(&self, other: &Self) -> std::cmp::Ordering {
        // Pinned GNU Make 4.4.1 compares magnitudes in the same direction for
        // two negative operands: -19 compares greater than -7. Preserve this
        // observed quirk rather than applying mathematical signed ordering.
        other
            .negative
            .cmp(&self.negative)
            .then_with(|| self.digits.len().cmp(&other.digits.len()))
            .then_with(|| self.digits.cmp(other.digits))
    }
}

fn c_string_prefix(value: &[u8]) -> &[u8] {
    &value[..value
        .iter()
        .position(|byte| *byte == 0)
        .unwrap_or(value.len())]
}

/// These names cannot be functions, computed names or substitution references.
fn literal_alias(value: &[u8]) -> Option<&[u8]> {
    let name = match c_string_prefix(value) {
        [b'$', b'(', name @ .., b')'] | [b'$', b'{', name @ .., b'}'] => name,
        [b'$', name] => std::slice::from_ref(name),
        _ => return None,
    };
    (!name.is_empty()
        && name
            .iter()
            .all(|byte| byte.is_ascii_alphanumeric() || *byte == b'_'))
    .then_some(name)
}

fn push(output: &mut Vec<u8>, value: &[u8]) -> Result<(), ExpandError> {
    if output.len().saturating_add(value.len()) > MAX_OUTPUT {
        return Err(ExpandError::ExpansionLimit);
    }
    output.extend_from_slice(value);
    Ok(())
}

/// The default fast lexer consumes an unquoted continuation or final
/// backslash without adding an argument. A bare newline is still meaningful.
fn shell_continuation_has_no_words(mut command: &[u8]) -> bool {
    while let Some((byte, rest)) = command.split_first() {
        match byte {
            b' ' | b'\t' => command = rest,
            b'\\' if rest.is_empty() => return true,
            b'\\' if rest.first() == Some(&b'\n') => command = &rest[1..],
            _ => return false,
        }
    }
    true
}

fn gnu_whitespace(byte: &u8) -> bool {
    byte.is_ascii_whitespace() || *byte == 0x0b
}

fn trim_function_start(mut value: &[u8]) -> &[u8] {
    while value.first().is_some_and(gnu_whitespace) {
        value = &value[1..];
    }
    value
}

fn trim_start(mut value: &[u8]) -> &[u8] {
    while value.first().is_some_and(gnu_whitespace) {
        value = &value[1..];
    }
    value
}

fn trim(value: &[u8]) -> &[u8] {
    let mut value = trim_start(value);
    while value.last().is_some_and(gnu_whitespace) {
        value = &value[..value.len() - 1];
    }
    value
}

fn words(value: &[u8]) -> impl Iterator<Item = &[u8]> {
    value.split(gnu_whitespace).filter(|word| !word.is_empty())
}

fn word_spans(value: &[u8]) -> impl Iterator<Item = (usize, usize)> {
    let mut position = 0;
    std::iter::from_fn(move || {
        while position < value.len() && gnu_whitespace(&value[position]) {
            position += 1;
        }
        if position == value.len() {
            return None;
        }
        let start = position;
        while position < value.len() && !gnu_whitespace(&value[position]) {
            position += 1;
        }
        Some((start, position))
    })
}

fn join_words<'a>(values: impl IntoIterator<Item = &'a [u8]>) -> Result<Vec<u8>, ExpandError> {
    let mut output = Vec::new();
    for (index, word) in values.into_iter().enumerate() {
        if index != 0 {
            push(&mut output, b" ")?;
        }
        push(&mut output, word)?;
    }
    Ok(output)
}

// Expansion distinguishes a function invocation from a simple variable name.
// Reader/argument scans keep their separate structural balancing rules.
pub(crate) fn expansion_reference_span(
    input: &[u8],
    opening: usize,
) -> Result<(usize, usize, bool), ExpandError> {
    expansion_reference_span_with(input, opening, |name| arity(name).is_some())
}

fn expansion_reference_span_with(
    input: &[u8],
    opening: usize,
    mut is_function: impl FnMut(&[u8]) -> bool,
) -> Result<(usize, usize, bool), ExpandError> {
    let body = &input[opening + 1..];
    let close = if input[opening] == b'(' { b')' } else { b'}' };
    let first = body.iter().position(|byte| *byte == close);
    let prefix = &body[..first.unwrap_or(body.len())];
    // End of input can terminate a function name in an incomplete reference.
    // A closing delimiter still makes a bare name a variable reference.
    let name_end = prefix
        .iter()
        .position(gnu_whitespace)
        .or_else(|| first.is_none().then_some(prefix.len()));
    if let Some(end) = name_end
        && is_function(&prefix[..end])
    {
        let end = reference_end(input, opening).map_err(|_| ExpandError::UnterminatedFunction {
            function: prefix[..end].to_vec(),
            close,
        })?;
        return Ok((end, end + 1, false));
    }
    let first = first.ok_or(ExpandError::UnterminatedReference)?;
    let first = opening + 1 + first;
    if !prefix.contains(&b'$') {
        return Ok((first, first + 1, false));
    }
    match reference_end(input, opening) {
        Ok(end) => Ok((end, end + 1, false)),
        // GNU's unmatched nested-name fallback looks up the unexpanded prefix
        // and consumes the rest of this expansion buffer.
        Err(_) => Ok((first, input.len(), true)),
    }
}

pub(crate) fn reference_end(input: &[u8], opening: usize) -> Result<usize, ExpandError> {
    let open = input[opening];
    let close = if open == b'(' { b')' } else { b'}' };
    let mut depth = 1;
    for (offset, byte) in input[opening + 1..].iter().enumerate() {
        if *byte == open {
            depth += 1;
        }
        if *byte == close {
            depth -= 1;
            if depth == 0 {
                return Ok(opening + offset + 1);
            }
        }
    }
    Err(ExpandError::UnterminatedReference)
}

pub(crate) fn arity(name: &[u8]) -> Option<(usize, Option<usize>)> {
    match name {
        b"subst" | b"patsubst" | b"wordlist" | b"foreach" | b"let" => Some((3, Some(3))),
        b"findstring" | b"filter" | b"filter-out" | b"word" | b"addprefix" | b"addsuffix"
        | b"join" => Some((2, Some(2))),
        b"if" => Some((2, Some(3))),
        b"intcmp" => Some((2, Some(5))),
        b"strip" | b"sort" | b"words" | b"firstword" | b"lastword" | b"dir" | b"notdir"
        | b"suffix" | b"basename" | b"origin" | b"flavor" | b"value" | b"abspath" | b"wildcard"
        | b"shell" | b"eval" | b"error" | b"info" | b"warning" | b"realpath" => Some((0, Some(1))),
        b"or" | b"and" | b"call" => Some((1, None)),
        b"file" => Some((1, Some(2))),
        _ => None,
    }
}

fn split_arg_ranges(
    input: &[u8],
    delimiter: u8,
    maximum: Option<usize>,
) -> Vec<std::ops::Range<usize>> {
    let close = if delimiter == b'(' { b')' } else { b'}' };
    let mut result = Vec::new();
    let mut start = 0;
    let mut nesting = 0;
    // Argument boundaries count the outer call's delimiter kind. Each selected
    // argument is expanded later, including any references of the other kind.
    for (position, &byte) in input.iter().enumerate() {
        if byte == delimiter {
            nesting += 1;
        }
        if byte == close && nesting > 0 {
            nesting -= 1;
        }
        if byte == b',' && nesting == 0 && maximum.is_none_or(|max| result.len() + 1 < max) {
            result.push(start..position);
            start = position + 1;
        }
    }
    result.push(start..input.len());
    result
}

fn word_index(value: &[u8], operand: WordIndexOperand) -> Result<i64, ExpandError> {
    let trimmed = trim(value);
    if trimmed.is_empty() {
        return Err(ExpandError::system(Message::InvalidWordIndex {
            operand,
            problem: WordIndexProblem::Empty,
        }));
    }
    let (negative, digits) = match trimmed[0] {
        b'-' => (true, &trimmed[1..]),
        b'+' => (false, &trimmed[1..]),
        _ => (false, trimmed),
    };
    let limit = if negative {
        1u64 << 63
    } else {
        i64::MAX as u64
    };
    let mut magnitude = 0u64;
    let mut count = 0;
    for digit in digits.iter().take_while(|byte| byte.is_ascii_digit()) {
        let digit = u64::from(*digit - b'0');
        if magnitude > (limit - digit) / 10 {
            // Numeric-prefix overflow wins even when nonnumeric suffixes follow.
            return Err(ExpandError::system(Message::InvalidWordIndex {
                operand,
                problem: WordIndexProblem::OutOfRange(value),
            }));
        }
        magnitude = magnitude * 10 + digit;
        count += 1;
    }
    if count == 0 || count != digits.len() {
        return Err(ExpandError::system(Message::InvalidWordIndex {
            operand,
            problem: WordIndexProblem::Invalid(value),
        }));
    }
    Ok(if negative && magnitude == 1u64 << 63 {
        i64::MIN
    } else if negative {
        -(magnitude as i64)
    } else {
        magnitude as i64
    })
}

fn substitute(from: &[u8], to: &[u8], text: &[u8]) -> Result<Vec<u8>, ExpandError> {
    let mut output = Vec::new();
    if text.len() >= 64
        && let ([from], [to]) = (from, to)
    {
        push(&mut output, text)?;
        for byte in &mut output {
            if byte == from {
                *byte = *to;
            }
        }
        return Ok(output);
    }
    if from.is_empty() {
        push(&mut output, text)?;
        push(&mut output, to)?;
        return Ok(output);
    }
    let mut position = 0;
    while position < text.len() {
        if text[position..].starts_with(from) {
            push(&mut output, to)?;
            position += from.len();
        } else {
            push(&mut output, &text[position..position + 1])?;
            position += 1;
        }
    }
    Ok(output)
}

#[derive(Clone, Debug, PartialEq, Eq, Hash)]
pub struct Pattern {
    bytes: Vec<u8>,
    wildcard: Option<usize>,
}

impl Pattern {
    pub(crate) fn for_rule_target(input: &[u8]) -> Self {
        let first = input.iter().position(|byte| matches!(byte, b'%' | b'\\'));
        if first.is_none_or(|position| input[position] == b'%') {
            // Quoting after the selected wildcard leaves the bytes intact.
            Self {
                bytes: input.to_vec(),
                wildcard: first,
            }
        } else {
            Self::new(input)
        }
    }

    pub fn new(input: &[u8]) -> Self {
        let mut bytes = Vec::new();
        let mut wildcard = None;
        let mut position = 0;
        while position < input.len() {
            if input[position] == b'\\' {
                let start = position;
                while input.get(position) == Some(&b'\\') {
                    position += 1;
                }
                let count = position - start;
                if input.get(position) == Some(&b'%') && wildcard.is_none() {
                    bytes.extend(std::iter::repeat_n(b'\\', count / 2));
                    if count % 2 == 0 {
                        wildcard = Some(bytes.len());
                    }
                    bytes.push(b'%');
                    position += 1;
                } else {
                    bytes.extend(std::iter::repeat_n(b'\\', count));
                }
                continue;
            }
            if input[position] == b'%' && wildcard.is_none() {
                wildcard = Some(bytes.len());
            }
            bytes.push(input[position]);
            position += 1;
        }
        Self { bytes, wildcard }
    }

    pub fn has_wildcard(&self) -> bool {
        self.wildcard.is_some()
    }

    pub(crate) fn fixed_len(&self) -> usize {
        self.bytes.len() - usize::from(self.wildcard.is_some())
    }

    pub fn literal_bytes(&self) -> &[u8] {
        &self.bytes
    }

    pub(crate) fn trailing_literal(&self) -> &[u8] {
        self.wildcard
            .map_or(&[], |position| &self.bytes[position + 1..])
    }

    pub(crate) fn matches<'a>(&self, word: &'a [u8]) -> Option<&'a [u8]> {
        match self.wildcard {
            None => (word == self.bytes).then_some(&word[word.len()..]),
            Some(position) => {
                let prefix = &self.bytes[..position];
                let suffix = &self.bytes[position + 1..];
                if word.len() >= prefix.len() + suffix.len()
                    && word.starts_with(prefix)
                    && word.ends_with(suffix)
                {
                    Some(&word[prefix.len()..word.len() - suffix.len()])
                } else {
                    None
                }
            }
        }
    }

    pub fn replace(&self, stem: &[u8]) -> Result<Vec<u8>, ExpandError> {
        if let Some(position) = self.wildcard {
            let mut output = self.bytes[..position].to_vec();
            push(&mut output, stem)?;
            push(&mut output, &self.bytes[position + 1..])?;
            Ok(output)
        } else {
            Ok(self.bytes.clone())
        }
    }
}

fn pattern_substitute(from: &[u8], to: &[u8], text: &[u8]) -> Result<Vec<u8>, ExpandError> {
    let pattern = Pattern::new(from);
    let replacement = Pattern::new(to);
    let mut output = Vec::new();
    if pattern.bytes.is_empty() {
        push(&mut output, text)?;
        if text.last().is_none_or(gnu_whitespace) {
            push(&mut output, &replacement.bytes)?;
        }
        return Ok(output);
    }
    if pattern.wildcard.is_none() {
        let mut previous = 0;
        for (start, end) in word_spans(text) {
            push(&mut output, &text[previous..start])?;
            push(
                &mut output,
                if pattern.matches(&text[start..end]).is_some() {
                    &replacement.bytes
                } else {
                    &text[start..end]
                },
            )?;
            previous = end;
        }
        push(&mut output, &text[previous..])?;
    } else {
        let mut first = true;
        for word in words(text) {
            let stem = pattern.matches(word);
            // An explicitly empty replacement removes its matched word.
            // A '%' replacement with an empty stem still contributes a word
            // position, which preserves the separator around that empty value.
            if stem.is_some() && replacement.bytes.is_empty() {
                continue;
            }
            if !first {
                push(&mut output, b" ")?;
            }
            first = false;
            match (stem, replacement.wildcard) {
                (Some(stem), Some(position)) => {
                    push(&mut output, &replacement.bytes[..position])?;
                    push(&mut output, stem)?;
                    push(&mut output, &replacement.bytes[position + 1..])?;
                }
                (Some(_), None) => push(&mut output, &replacement.bytes)?,
                (None, _) => push(&mut output, word)?,
            }
        }
    }
    Ok(output)
}

fn absolute_path<'path, 'output>(
    directory: &'path [u8],
    path: &'path [u8],
    parts: &mut Vec<&'path [u8]>,
    result: &'output mut Vec<u8>,
) -> Option<&'output [u8]> {
    const LINUX_PATH_LIMIT: usize = 4096;
    parts.clear();
    if path.len() >= LINUX_PATH_LIMIT {
        return None;
    }
    let base = if path.starts_with(b"/") {
        b"".as_slice()
    } else {
        directory
    };
    let mut length = 1;
    for part in base
        .split(|byte| *byte == b'/')
        .chain(path.split(|byte| *byte == b'/'))
    {
        match part {
            b"" | b"." => {}
            b".." => {
                if let Some(previous) = parts.pop() {
                    length -= previous.len() + usize::from(!parts.is_empty());
                }
            }
            _ => {
                length += part.len() + usize::from(!parts.is_empty());
                if length >= LINUX_PATH_LIMIT {
                    return None;
                }
                parts.push(part);
            }
        }
    }
    result.clear();
    result.reserve(length);
    result.push(b'/');
    for (index, part) in parts.iter().enumerate() {
        if index != 0 {
            result.push(b'/');
        }
        result.extend_from_slice(part);
    }
    Some(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn absolute_path(directory: &[u8], path: &[u8]) -> Option<Vec<u8>> {
        let mut parts = Vec::new();
        let mut result = Vec::new();
        super::absolute_path(directory, path, &mut parts, &mut result)?;
        Some(result)
    }

    fn define(store: &mut VariableStore, name: &[u8], value: &[u8], assignment: Assignment) {
        store.define(name, value, assignment, Origin::File).unwrap();
    }

    fn expand(input: &[u8]) -> Vec<u8> {
        VariableStore::new().expand(input).unwrap()
    }

    fn source(line: usize) -> Location {
        Location {
            file: b"source.mk".as_slice().into(),
            line,
        }
    }

    #[test]
    fn nested_variable_and_call_errors_keep_the_innermost_definition() {
        let mut store = VariableStore::new();
        store
            .define_at(
                b"INNER",
                b"$(intcmp bad,0)",
                Assignment::Recursive,
                Origin::File,
                &source(2),
            )
            .unwrap();
        store
            .define_at(
                b"OUTER",
                b"$(call INNER)",
                Assignment::Recursive,
                Origin::File,
                &source(7),
            )
            .unwrap();
        for input in [b"$(OUTER)".as_slice(), b"$(call OUTER)"] {
            assert_eq!(
                store.expand(input).unwrap_err().location(),
                Some(&source(2))
            );
        }
        store
            .define_at(
                b"INNER",
                b"ok",
                Assignment::Recursive,
                Origin::File,
                &source(3),
            )
            .unwrap();
        store
            .define_at(
                b"OUTER",
                b"$(call INNER)$(intcmp bad,0)",
                Assignment::Recursive,
                Origin::File,
                &source(8),
            )
            .unwrap();
        assert_eq!(
            store.expand(b"$(OUTER)").unwrap_err().location(),
            Some(&source(8))
        );
    }

    #[test]
    fn bindings_without_sources_inherit_the_surrounding_expansion_context() {
        let mut store = VariableStore::new();
        store
            .define(
                b"CLI",
                b"$(intcmp bad,0)",
                Assignment::Recursive,
                Origin::CommandLine,
            )
            .unwrap();
        assert_eq!(store.expand_variable(b"CLI").unwrap_err().location(), None);
        store
            .define_at(
                b"OUTER",
                b"$(CLI)",
                Assignment::Recursive,
                Origin::File,
                &source(4),
            )
            .unwrap();
        assert_eq!(
            store.expand_variable(b"OUTER").unwrap_err().location(),
            Some(&source(4))
        );
        store
            .define_literal(b"OUTER", b"literal", Origin::Automatic)
            .unwrap();
        assert_eq!(store.get(b"OUTER").unwrap().definition(), None);
    }

    #[test]
    fn definition_metadata_changes_only_when_the_binding_changes() {
        let mut store = VariableStore::new();
        store
            .define_at(
                b"V",
                b"$(intcmp bad,0)",
                Assignment::Recursive,
                Origin::File,
                &source(1),
            )
            .unwrap();
        let cloned = store.clone();
        assert!(Arc::ptr_eq(
            store.get(b"V").unwrap().definition.as_ref().unwrap(),
            cloned.get(b"V").unwrap().definition.as_ref().unwrap()
        ));
        store
            .define_at(b"V", b"", Assignment::Append, Origin::Override, &source(2))
            .unwrap();
        assert_eq!(store.get(b"V").unwrap().origin(), Origin::File);
        store
            .define_at(
                b"V",
                b"ignored",
                Assignment::Conditional,
                Origin::File,
                &source(3),
            )
            .unwrap();
        assert_eq!(store.get(b"V").unwrap().definition(), Some(&source(1)));
        store
            .define_at(
                b"V",
                b"$(EMPTY)",
                Assignment::Append,
                Origin::File,
                &source(4),
            )
            .unwrap();
        assert_eq!(
            store.expand_variable(b"V").unwrap_err().location(),
            Some(&source(4))
        );
        store
            .define_at(b"S", b"text", Assignment::Simple, Origin::File, &source(5))
            .unwrap();
        store
            .define_at(
                b"S",
                b"$(EMPTY)",
                Assignment::Append,
                Origin::Override,
                &source(6),
            )
            .unwrap();
        assert_eq!(store.get(b"S").unwrap().origin(), Origin::File);
        assert_eq!(store.get(b"S").unwrap().definition(), Some(&source(5)));
    }

    #[test]
    fn call_argument_errors_precede_the_callee_definition_context() {
        let mut store = VariableStore::new();
        store
            .define_at(
                b"CHECK",
                b"$(intcmp $(1),0)",
                Assignment::Recursive,
                Origin::File,
                &source(2),
            )
            .unwrap();
        assert_eq!(
            store
                .expand(b"$(call CHECK,$(intcmp bad,0))")
                .unwrap_err()
                .location(),
            None
        );
        assert_eq!(
            store.expand(b"$(call CHECK,bad)").unwrap_err().location(),
            Some(&source(2))
        );
    }

    #[test]
    fn cycle_diagnostic_uses_reentered_binding_source_and_raw_name_bytes() {
        let mut store = VariableStore::new();
        store
            .define_at(
                b"\xff",
                b"$(OTHER)",
                Assignment::Recursive,
                Origin::File,
                &source(2),
            )
            .unwrap();
        store
            .define_at(
                b"OTHER",
                b"$(\xff)",
                Assignment::Recursive,
                Origin::File,
                &source(3),
            )
            .unwrap();
        let error = store.expand_variable(b"\xff").unwrap_err();
        assert_eq!(error.location(), Some(&source(2)));
        assert_eq!(
            error.diagnostic().as_bytes(),
            b"Recursive variable '\xff' references itself (eventually)"
        );
        assert_eq!(
            store.expand_variable(b"OTHER").unwrap_err().location(),
            Some(&source(3))
        );
    }

    #[test]
    fn intcmp_defaults_normalize_numbers_and_distinguish_empty_branches() {
        for (input, expected) in [
            (b"$(intcmp +0003,003)".as_slice(), b"3".as_slice()),
            (b"$(intcmp -0003,-003)", b"-3"),
            (b"$(intcmp -000,+0)", b"0"),
            (b"$(intcmp 1,2)", b""),
            (b"$(intcmp 3,3,)", b""),
            (b"$(intcmp 1,2, L ,E,G)", b" L "),
            (b"$(intcmp 2,2,L,E,G)", b"E"),
            (b"$(intcmp 3,2,L,E)", b"E"),
            (b"$(intcmp 3,2,L,E,)", b""),
            (b"$(intcmp 3,2,L)", b""),
            (b"$(intcmp 3,2,L,E,G,extra)", b"G,extra"),
        ] {
            assert_eq!(expand(input), expected, "{input:?}");
        }
    }

    #[test]
    fn intcmp_preserves_gnu_441_negative_magnitude_ordering() {
        for (input, expected) in [
            (b"$(intcmp -19,-7,L,E,G)".as_slice(), b"G".as_slice()),
            (b"$(intcmp -7,-19,L,E,G)", b"L"),
            (b"$(intcmp -9,-8,L,E,G)", b"G"),
            (b"$(intcmp -1,0,L,E,G)", b"L"),
            (b"$(intcmp -0,-1,L,E,G)", b"G"),
            (b"$(intcmp -0001,-1,L,E,G)", b"E"),
        ] {
            assert_eq!(expand(input), expected, "{input:?}");
        }
    }

    #[test]
    fn intcmp_accepts_numbers_beyond_machine_integer_limits() {
        let digits = vec![b'9'; 10_000];
        let expression = [b"$(intcmp +000".as_slice(), &digits, b",", &digits, b")"].concat();
        assert_eq!(expand(&expression), digits);
        let expression = [b"$(intcmp ".as_slice(), &digits, b",1", &digits, b",L,E,G)"].concat();
        assert_eq!(expand(&expression), b"L");
    }

    #[test]
    fn intcmp_numeric_whitespace_includes_vertical_tabs_but_not_non_ascii() {
        let mut store = VariableStore::new();
        for byte in [b' ', b'\t', b'\n', b'\r', 0x0b, 0x0c] {
            store
                .define_literal(b"N", &[byte, b'+', b'0', b'7', byte], Origin::File)
                .unwrap();
            assert_eq!(store.expand(b"$(intcmp $(N),7)").unwrap(), b"7");
        }
        for value in [b"\xff ".as_slice(), b" + ", b"1 2", b"0x10", b"\xc2\xa01"] {
            store.define_literal(b"N", value, Origin::File).unwrap();
            let error = store.expand(b"$(intcmp 1,$(N))").unwrap_err();
            assert_eq!(
                error.diagnostic().as_bytes(),
                [
                    b"non-numeric second argument to 'intcmp' function: '".as_slice(),
                    value,
                    b"'"
                ]
                .concat()
            );
        }
        let error = store.expand(b"$(intcmp \x0b\x0c,0)").unwrap_err();
        assert_eq!(
            error.diagnostic().as_bytes(),
            b"non-numeric first argument to 'intcmp' function: empty value"
        );
    }

    #[test]
    fn intcmp_expands_both_operands_before_validation_and_only_selected_branch() {
        let store = VariableStore::new();
        assert_eq!(
            store.expand(b"$(intcmp bad,$(shell unused),L,E,G)"),
            Err(ExpandError::Unsupported(b"shell".to_vec()))
        );
        assert_eq!(
            store
                .expand(b"$(intcmp 1,1,$(shell unused),equal,$(shell unused))")
                .unwrap(),
            b"equal"
        );
        assert_eq!(
            store.expand(b"$(intcmp 1,2,$(shell selected),E,G)"),
            Err(ExpandError::Unsupported(b"shell".to_vec()))
        );
        let error = store
            .expand(b"$(intcmp lhs,rhs,$(shell unused))")
            .unwrap_err();
        assert_eq!(
            error.diagnostic().as_bytes(),
            b"non-numeric first argument to 'intcmp' function: 'lhs'"
        );
    }

    #[test]
    fn call_intcmp_is_eager_then_reexpands_operands_and_selected_branch() {
        let mut store = VariableStore::new();
        define(&mut store, b"N", b"3", Assignment::Recursive);
        define(&mut store, b"VALUE", b"selected", Assignment::Recursive);
        define(&mut store, b"intcmp", b"shadow", Assignment::Recursive);
        assert_eq!(store.expand(b"$(intcmp)").unwrap(), b"shadow");
        assert_eq!(
            store
                .expand(b"$(call intcmp,$$(N),3,$$(shell unused),$$(VALUE),$$(shell unused),extra)")
                .unwrap(),
            b"selected"
        );
        assert_eq!(
            store.expand(b"$(call intcmp,1,1,L,E,G,$(shell extra))"),
            Err(ExpandError::Unsupported(b"shell".to_vec()))
        );
        assert_eq!(
            store.expand(b"$(call intcmp,1,1,$(shell unselected),E,G)"),
            Err(ExpandError::Unsupported(b"shell".to_vec()))
        );
    }

    #[test]
    fn intcmp_arity_errors_include_the_actual_count_before_direct_expansion() {
        let store = VariableStore::new();
        for (input, count) in [
            (b"$(intcmp )".as_slice(), 1),
            (b"$(intcmp $(shell unused))", 1),
            (b"$(call intcmp)", 0),
            (b"$(call intcmp,1)", 1),
        ] {
            assert_eq!(
                store.expand(input),
                Err(ExpandError::InsufficientArguments {
                    function: b"intcmp".to_vec(),
                    count
                })
            );
        }
        assert_eq!(
            store.expand(b"$(call intcmp,$(shell first))"),
            Err(ExpandError::Unsupported(b"shell".to_vec()))
        );
    }

    #[test]
    fn function_names_use_gnu_whitespace_and_call_uses_the_first_word() {
        let mut store = VariableStore::new();
        define(&mut store, b"user", b"short", Assignment::Recursive);
        define(&mut store, b"user name", b"long", Assignment::Recursive);
        for input in [
            b"$(intcmp\x0b1,2,L,E,G)".as_slice(),
            b"$(call\x0bintcmp,1,2,L,E,G)",
            b"$(call \x0bintcmp\x0bignored,1,2,L,E,G)",
            b"$(call intcmp ignored,1,2,L,E,G)",
        ] {
            assert_eq!(store.expand(input).unwrap(), b"L", "{input:?}");
        }
        assert_eq!(store.expand(b"$(call user name)").unwrap(), b"short");
        assert_eq!(store.expand(b"$(call user\x0bname)").unwrap(), b"short");
        define(&mut store, b"user", b"[$(0)]/$(1)", Assignment::Recursive);
        store
            .define_literal(b"NAME", b" \x0buser ignored", Origin::File)
            .unwrap();
        assert_eq!(
            store.expand(b"$(call $(NAME),a)").unwrap(),
            b"[ \x0buser]/a"
        );
    }

    #[test]
    fn incomplete_function_names_at_end_of_input() {
        let mut store = VariableStore::new();
        store
            .define_literal(b"word", b"value", Origin::File)
            .unwrap();
        for (input, close) in [(b"$(word".as_slice(), b')'), (b"${word", b'}')] {
            assert_eq!(
                store.expand(input),
                Err(ExpandError::UnterminatedFunction {
                    function: b"word".to_vec(),
                    close,
                })
            );
        }
        assert_eq!(store.expand(b"$(word) ${word}").unwrap(), b"value value");
        assert_eq!(
            store.expand(b"$(word_UNKNOWN"),
            Err(ExpandError::UnterminatedReference)
        );
    }

    #[test]
    fn parsed_zero_word_index_has_gnu_diagnostic() {
        for input in [b"$(word 0,x)".as_slice(), b"$(word +00,x)"] {
            let error = VariableStore::new().expand(input).unwrap_err();
            assert_eq!(error, ExpandError::WordIndexZero);
            assert_eq!(
                error.diagnostic().as_bytes(),
                b"first argument to 'word' function must be greater than 0"
            );
        }
        assert_eq!(
            VariableStore::new().expand(b"$(word -1,x)"),
            Err(ExpandError::WordIndexZero)
        );
    }

    #[test]
    fn preserves_non_utf8_and_literal_dollars() {
        let mut store = VariableStore::new();
        define(&mut store, b"\xff", b"\xfe", Assignment::Recursive);
        assert_eq!(
            store.expand(b"\x80$\xff/$${literal}/tail$").unwrap(),
            b"\x80\xfe/${literal}/tail$"
        );
    }

    #[test]
    fn single_character_braces_and_unknown_variables() {
        let mut store = VariableStore::new();
        define(&mut store, b"X", b"yes", Assignment::Recursive);
        assert_eq!(
            store.expand(b"$X:${X}:$(X):$Y:$(missing)").unwrap(),
            b"yes:yes:yes::"
        );
    }

    #[test]
    fn nested_names_expand_before_lookup() {
        let mut store = VariableStore::new();
        define(&mut store, b"KIND", b"blue", Assignment::Recursive);
        define(&mut store, b"blue_COUNT", b"seven", Assignment::Recursive);
        assert_eq!(store.expand(b"$($(KIND)_COUNT)").unwrap(), b"seven");
    }

    #[test]
    fn names_with_spaces_are_not_implicitly_trimmed_or_function_calls() {
        let mut store = VariableStore::new();
        define(&mut store, b"odd name", b"literal", Assignment::Recursive);
        define(&mut store, b"strip", b"variable", Assignment::Recursive);
        assert_eq!(
            store
                .expand(b"$(odd name):$(strip):$( strip):$(strip )")
                .unwrap(),
            b"literal:variable::"
        );
    }

    #[test]
    fn simple_values_do_not_expand_again() {
        let mut store = VariableStore::new();
        define(&mut store, b"X", b"$$(missing)", Assignment::Simple);
        assert_eq!(store.expand(b"$(X)").unwrap(), b"$(missing)");
    }

    #[test]
    fn immediate_and_recursive_assignment_observe_different_times() {
        let mut store = VariableStore::new();
        define(&mut store, b"BASE", b"before", Assignment::Recursive);
        define(&mut store, b"SIMPLE", b"$(BASE)", Assignment::Simple);
        define(&mut store, b"LATE", b"$(BASE)", Assignment::Recursive);
        define(&mut store, b"BASE", b"after", Assignment::Recursive);
        assert_eq!(store.expand(b"$(SIMPLE):$(LATE)").unwrap(), b"before:after");
    }

    #[test]
    fn immediate_recursive_escapes_results_but_appends_lazily() {
        let mut store = VariableStore::new();
        define(
            &mut store,
            b"X",
            b"$$(LATE)",
            Assignment::ImmediateRecursive,
        );
        define(&mut store, b"LATE", b"first", Assignment::Recursive);
        define(&mut store, b"X", b"$(LATE)", Assignment::Append);
        define(&mut store, b"LATE", b"last", Assignment::Recursive);
        assert_eq!(
            store.expand(b"$(X):$(flavor X)").unwrap(),
            b"$(LATE) last:recursive"
        );
    }

    #[test]
    fn append_respects_existing_flavor_and_empty_values() {
        let mut store = VariableStore::new();
        define(&mut store, b"BASE", b"first", Assignment::Recursive);
        define(&mut store, b"R", b"start", Assignment::Recursive);
        define(&mut store, b"S", b"start", Assignment::Simple);
        define(&mut store, b"R", b"$(BASE)", Assignment::Append);
        define(&mut store, b"S", b"$(BASE)", Assignment::Append);
        define(&mut store, b"U", b"$(BASE)", Assignment::Append);
        define(&mut store, b"BASE", b"last", Assignment::Recursive);
        define(&mut store, b"R", b"", Assignment::Append);
        assert_eq!(
            store.expand(b"$(R):$(S):$(U)").unwrap(),
            b"start last:start first:last"
        );
        define(&mut store, b"E", b"", Assignment::Recursive);
        define(&mut store, b"E", b"next", Assignment::Append);
        assert_eq!(store.expand(b"$(E)").unwrap(), b"next");
    }

    #[test]
    fn conditional_distinguishes_defined_empty_from_undefined() {
        let mut store = VariableStore::new();
        define(&mut store, b"EMPTY", b"", Assignment::Recursive);
        define(
            &mut store,
            b"EMPTY",
            b"$(shell forbidden)",
            Assignment::Conditional,
        );
        define(&mut store, b"NEW", b"fallback", Assignment::Conditional);
        assert_eq!(store.expand(b"[$(EMPTY)]:$(NEW)").unwrap(), b"[]:fallback");
    }

    #[test]
    fn precedence_preserves_origin_and_skips_deferred_rhs_evaluation() {
        let mut store = VariableStore::new();
        store
            .define(b"X", b"command", Assignment::Recursive, Origin::CommandLine)
            .unwrap();
        store
            .define(
                b"X",
                b"$(shell forbidden)",
                Assignment::Recursive,
                Origin::File,
            )
            .unwrap();
        assert_eq!(
            store.expand(b"$(X):$(origin X)").unwrap(),
            b"command:command line"
        );
        store
            .define(b"X", b"forced", Assignment::Recursive, Origin::Override)
            .unwrap();
        assert_eq!(
            store.expand(b"$(X):$(origin X)").unwrap(),
            b"forced:override"
        );
    }

    #[test]
    fn losing_immediate_assignments_still_expand_rhs_without_replacing_value() {
        // Oracle: BROKEN=$(BROKEN); X:=$(BROKEN) (or :::=) fails even with
        // X=chosen on the command line, or a preceding override definition.
        for origin in [Origin::CommandLine, Origin::Override] {
            for assignment in [Assignment::Simple, Assignment::ImmediateRecursive] {
                let mut store = VariableStore::new();
                define(&mut store, b"BROKEN", b"$(BROKEN)", Assignment::Recursive);
                store
                    .define(b"X", b"chosen", Assignment::Recursive, origin)
                    .unwrap();
                assert_eq!(
                    store.define(b"X", b"$(BROKEN)", assignment, Origin::File),
                    Err(ExpandError::RecursiveVariable(b"BROKEN".to_vec()))
                );
                assert_eq!(store.get(b"X").unwrap().raw_value(), b"chosen");
                assert_eq!(store.get(b"X").unwrap().origin(), origin);
                assert_eq!(
                    store.define(b"X", b"$(unterminated", assignment, Origin::File),
                    Err(ExpandError::UnterminatedReference)
                );
                store
                    .define(b"X", b"$(subst x,y,x)", assignment, Origin::File)
                    .unwrap();
                assert_eq!(store.expand(b"$(X)").unwrap(), b"chosen");
            }
        }
    }

    #[test]
    fn losing_append_evaluates_only_when_existing_binding_is_simple() {
        // Oracle: X+=$(BROKEN) fails with command-line X:=chosen, but stays
        // unevaluated with X=chosen. Existing flavor controls append timing.
        for (existing, evaluates) in [
            (Assignment::Simple, true),
            (Assignment::Recursive, false),
            (Assignment::ImmediateRecursive, false),
        ] {
            let mut store = VariableStore::new();
            define(&mut store, b"BROKEN", b"$(BROKEN)", Assignment::Recursive);
            store
                .define(b"X", b"chosen", existing, Origin::CommandLine)
                .unwrap();
            let result = store.define(b"X", b"$(BROKEN)", Assignment::Append, Origin::File);
            if evaluates {
                assert_eq!(
                    result,
                    Err(ExpandError::RecursiveVariable(b"BROKEN".to_vec()))
                );
            } else {
                result.unwrap();
            }
            assert_eq!(store.expand(b"$(X)").unwrap(), b"chosen");
            assert_eq!(store.get(b"X").unwrap().origin(), Origin::CommandLine);
        }
    }

    #[test]
    fn conditional_assignment_skips_rhs_for_any_existing_flavor_or_origin() {
        for origin in [Origin::File, Origin::CommandLine, Origin::Override] {
            for existing in [Assignment::Simple, Assignment::Recursive] {
                let mut store = VariableStore::new();
                define(&mut store, b"BROKEN", b"$(BROKEN)", Assignment::Recursive);
                store.define(b"X", b"", existing, origin).unwrap();
                store
                    .define(
                        b"X",
                        b"$(BROKEN)",
                        Assignment::Conditional,
                        Origin::Override,
                    )
                    .unwrap();
                assert_eq!(store.expand(b"$(X)").unwrap(), b"");
                assert_eq!(store.get(b"X").unwrap().origin(), origin);
            }
        }
    }

    #[test]
    fn environment_precedence_and_remove() {
        let mut store = VariableStore::new();
        store
            .define(b"X", b"env", Assignment::Recursive, Origin::Environment)
            .unwrap();
        define(&mut store, b"X", b"file", Assignment::Recursive);
        assert_eq!(store.expand(b"$(X)").unwrap(), b"file");
        store
            .define(
                b"X",
                b"env-override",
                Assignment::Recursive,
                Origin::EnvironmentOverride,
            )
            .unwrap();
        define(&mut store, b"X", b"ignored", Assignment::Recursive);
        assert_eq!(
            store.expand(b"$(X):$(origin X)").unwrap(),
            b"env-override:environment override"
        );
        assert_eq!(store.definitions().count(), 1);
        assert!(store.remove(b"X").is_some());
        assert_eq!(store.expand(b"$(origin X)").unwrap(), b"undefined");
    }

    #[test]
    fn recursion_and_unterminated_references_are_errors() {
        let mut store = VariableStore::new();
        define(&mut store, b"A", b"$(B)", Assignment::Recursive);
        define(&mut store, b"B", b"$(A)", Assignment::Recursive);
        assert_eq!(
            store.expand(b"$(A)"),
            Err(ExpandError::RecursiveVariable(b"A".to_vec()))
        );
        assert_eq!(
            store.expand(b"${missing"),
            Err(ExpandError::UnterminatedReference)
        );
    }

    #[test]
    fn failed_definition_leaves_prior_value_intact() {
        let mut store = VariableStore::new();
        define(&mut store, b"X", b"before", Assignment::Simple);
        assert!(
            store
                .define(b"X", b"$(shell command)", Assignment::Simple, Origin::File)
                .is_err()
        );
        assert_eq!(store.expand(b"$(X)").unwrap(), b"before");
    }

    #[test]
    fn pure_string_and_list_functions() {
        let cases: &[(&[u8], &[u8])] = &[
            (b"$(strip  a\t b   c  )", b"a b c"),
            (b"$(subst a,b,aa,aa)", b"bb,bb"),
            (b"$(subst ,x,abc)", b"abcx"),
            (b"$(subst a, b,a)", b" b"),
            (b"$(findstring ab,zabc)", b"ab"),
            (b"$(findstring missing,word)", b""),
            (b"$(filter a% a,a ab ba a)", b"a ab a"),
            (b"$(filter-out %.c,one.c two.h three.c)", b"two.h"),
            (b"$(sort z a z b a)", b"a b z"),
            (b"$(words   a b c )", b"3"),
            (b"$(word +2,a b c)", b"b"),
            (b"$(word 9,a b)", b""),
            (b"$(wordlist 2,3,a  b\tc d)", b"b\tc"),
            (b"$(wordlist 3,1,a b c)", b""),
            (b"$(wordlist 1,0,a)", b""),
            (b"$(firstword  a b )", b"a"),
            (b"$(lastword  a b )", b"b"),
            (b"$(join a b,1 2 3)", b"a1 b2 3"),
            (b"$(addprefix src/,a.c b.c)", b"src/a.c src/b.c"),
            (b"$(addsuffix .o,a b)", b"a.o b.o"),
        ];
        for (input, expected) in cases {
            assert_eq!(
                expand(input),
                *expected,
                "{}",
                String::from_utf8_lossy(input)
            );
        }
    }

    #[test]
    fn pure_functions_do_not_decode_utf8() {
        assert_eq!(expand(b"$(sort \xff \x80 a \xff)"), b"\x80 \xff a");
        assert_eq!(expand(b"$(subst \xff,z,\x80\xff)"), b"\x80z");
    }

    #[test]
    fn sort_uses_signed_first_byte_but_unsigned_remaining_bytes() {
        assert_eq!(expand(b"$(sort a\xff aA a\x80)"), b"aA a\x80 a\xff");
        assert_eq!(expand(b"$(sort \xffa \x80b a)"), b"\x80b \xffa a");
        assert_eq!(
            expand(b"$(sort \xff\xff \xffa \xff\x80)"),
            b"\xffa \xff\x80 \xff\xff"
        );
    }

    #[test]
    fn empty_patsubst_pattern_appends_unquoted_replacement() {
        assert_eq!(expand(b"$(patsubst ,x, a )"), b" a x");
        assert_eq!(expand(br"$(patsubst ,a\%b, a )"), b" a a%b");
        assert_eq!(expand(br"$(patsubst ,a\\%b, a )"), br" a a\%b");
        assert_eq!(expand(b"$(patsubst ,%, a )"), b" a %");
        assert_eq!(expand(b"$(patsubst ,x,)"), b"x");
        assert_eq!(expand(b"$(patsubst ,x,a)"), b"a");
        assert_eq!(expand(b"$(patsubst ,x, a)"), b" a");
        assert_eq!(expand(b"$(patsubst ,x,a )"), b"a x");
        assert_eq!(expand(b"$(patsubst ,x,  )"), b"  x");
    }

    #[test]
    fn fixed_arity_last_argument_retains_commas() {
        assert_eq!(expand(b"$(subst a,b,(a,a))"), b"(b,b)");
        assert_eq!(expand(b"$(word 2,a b,c)"), b"b,c");
        assert_eq!(expand(b"$(subst {,x,{)"), b"x");
    }

    #[test]
    fn nested_function_arguments_are_not_split_at_inner_commas() {
        assert_eq!(expand(b"$(subst a,z,$(subst b,a,bb))"), b"zz");
        assert_eq!(expand(b"$(subst a,z,${subst b,a,bb})"), b"zz");
    }

    #[test]
    fn invalid_arity_and_indices_are_errors() {
        for input in [
            b"$(subst a,b)".as_slice(),
            b"$(word x,a)",
            b"$(wordlist 0,1,a)",
            b"$(word -1,a)",
        ] {
            assert!(VariableStore::new().expand(input).is_err());
        }
    }

    #[test]
    fn word_indices_accept_signed_decimal_zero_and_i64_limits_exactly() {
        for (expression, expected) in [
            (b"$(word +0002,a b c)".as_slice(), b"b".as_slice()),
            (b"$(word \x0b+2\r\n,a b c)", b"b"),
            (b"$(word 9223372036854775807,a b c)", b""),
            (b"$(wordlist 1,+9223372036854775807,a\tb c)", b"a\tb c"),
            (
                b"$(wordlist 9223372036854775807,9223372036854775807,a b)",
                b"",
            ),
            (b"$(wordlist 1,-0000,a b)", b""),
            (b"$(wordlist +0002,0003,a b c d)", b"b c"),
        ] {
            assert_eq!(expand(expression), expected);
        }
        let zeros = vec![b'0'; 100];
        let expression = [b"$(word ".as_slice(), &zeros, b"2,a b c)"].concat();
        assert_eq!(expand(&expression), b"b");
    }

    #[test]
    fn word_index_errors_distinguish_domain_syntax_and_numeric_prefix_overflow() {
        for (expression, expected) in [
            (b"$(word -0001,a b)".as_slice(), b"first argument to 'word' function must be greater than 0".as_slice()),
            (b"$(word -9223372036854775808,a b)", b"first argument to 'word' function must be greater than 0"),
            (b"$(wordlist -0001,2,a b)", b"invalid first argument to 'wordlist' function: '-1'"),
            (b"$(wordlist -0,bad,a b)", b"invalid first argument to 'wordlist' function: '0'"),
            (b"$(wordlist 1,-0002,a b)", b"invalid second argument to 'wordlist' function: '-2'"),
            (b"$(wordlist 1,-9223372036854775808,a b)", b"invalid second argument to 'wordlist' function: '-9223372036854775808'"),
            (b"$(word 9223372036854775808x,a b)", b"invalid first argument to 'word' function: '9223372036854775808x' out of range"),
            (b"$(word x9223372036854775808,a b)", b"invalid first argument to 'word' function: 'x9223372036854775808'"),
            (b"$(wordlist 1,-9223372036854775809x,a b)", b"invalid second argument to 'wordlist' function: '-9223372036854775809x' out of range"),
            (b"$(wordlist 1,18446744073709551615,a b)", b"invalid second argument to 'wordlist' function: '18446744073709551615' out of range"),
            (b"$(word ,a b)", b"invalid first argument to 'word' function: empty value"),
            (b"$(wordlist 1,\x0b\r\n,a b)", b"invalid second argument to 'wordlist' function: empty value"),
        ] {
            let error = VariableStore::new().expand(expression).unwrap_err();
            assert_eq!(error.diagnostic().as_bytes(), expected);
        }
    }

    #[test]
    fn fatal_configuration_classifies_builtin_arity_and_numeric_errors() {
        let store = VariableStore::new();
        for (expression, classified) in [
            (b"$(word 0,x)".as_slice(), true),
            (b"$(wordlist 0,1,x)", true),
            (b"$(wordlist 1,-1,x)", true),
            (b"$(wordlist text,1,x)", false),
            (b"$(wordlist 1,9223372036854775808,x)", false),
            (b"$(join one)", true),
            (b"$(intcmp x,1)", true),
        ] {
            let error = store.expand(expression).unwrap_err();
            assert_eq!(error.is_builtin_arity_or_numeric_error(), classified);
        }
        let native_arity = ExpandError::InsufficientArguments {
            function: b"native-func".to_vec(),
            count: 1,
        };
        assert!(!native_arity.is_builtin_arity_or_numeric_error());
        assert!(!ExpandError::Cancelled.is_builtin_arity_or_numeric_error());
    }

    #[test]
    fn word_index_diagnostics_keep_untrimmed_non_utf8_bytes() {
        let mut store = VariableStore::new();
        store
            .define_literal(b"N", b" \t\xffbad\xa0\x0b ", Origin::File)
            .unwrap();
        let error = store.expand(b"$(word $(N),a b)").unwrap_err();
        assert_eq!(
            error.diagnostic().as_bytes(),
            b"invalid first argument to 'word' function: ' \t\xffbad\xa0\x0b '"
        );
        store
            .define_literal(b"N", b" \t9223372036854775808x\x0b ", Origin::File)
            .unwrap();
        let error = store.expand(b"$(wordlist 1,$(N),a b)").unwrap_err();
        assert_eq!(error.diagnostic().as_bytes(), b"invalid second argument to 'wordlist' function: ' \t9223372036854775808x\x0b ' out of range");
    }

    #[test]
    fn word_functions_expand_provided_arguments_before_arity_or_numeric_validation() {
        let store = VariableStore::new();
        for (expression, messages, diagnostic) in [
            (
                b"$(word $(info first))".as_slice(),
                vec![b"first".as_slice()],
                b"insufficient number of arguments (1) to function 'word'".as_slice(),
            ),
            (
                b"$(wordlist $(info first),$(info second))",
                vec![b"first".as_slice(), b"second".as_slice()],
                b"insufficient number of arguments (2) to function 'wordlist'",
            ),
            (
                b"$(wordlist 0,$(info second)bad,$(info text))",
                vec![b"second".as_slice(), b"text".as_slice()],
                b"invalid first argument to 'wordlist' function: '0'",
            ),
            (
                b"$(wordlist 1,$(info second)bad,$(info text))",
                vec![b"second".as_slice(), b"text".as_slice()],
                b"invalid second argument to 'wordlist' function: 'bad'",
            ),
        ] {
            let mut outputs = Vec::new();
            let error = store
                .expand_with(
                    expression,
                    ExpansionContext::new(None, &mut |output| {
                        if let Output::Info(message) = output {
                            outputs.push(message.to_vec());
                        }
                    }),
                )
                .unwrap_err();
            assert_eq!(outputs, messages);
            assert_eq!(error.diagnostic().as_bytes(), diagnostic);
        }
        assert_eq!(
            store.expand(b"$(word $(error before-arity))"),
            Err(ExpandError::UserError(b"before-arity".to_vec()))
        );
        assert_eq!(
            store.expand(b"$(wordlist 0,bad,$(error before-validation))"),
            Err(ExpandError::UserError(b"before-validation".to_vec()))
        );
    }

    #[test]
    fn word_index_errors_keep_the_recursive_binding_definition() {
        let mut store = VariableStore::new();
        let definition = source(2);
        let caller = source(9);
        store
            .define_at(
                b"F",
                b"$(word \xff,a b)",
                Assignment::Recursive,
                Origin::File,
                &definition,
            )
            .unwrap();
        let error = store
            .expand_with(b"$(F)", ExpansionContext::new(Some(&caller), &mut |_| {}))
            .unwrap_err();
        assert_eq!(error.diagnostic_location(Some(&caller)), Some(&definition));
        assert_eq!(
            error.diagnostic().as_bytes(),
            b"invalid first argument to 'word' function: '\xff'"
        );
    }

    #[test]
    fn word_functions_share_c_whitespace_without_splitting_other_bytes() {
        for separator in b" \t\n\r\x0b\x0c" {
            let list = [
                b"b.c".as_slice(),
                &[*separator],
                b"a.h",
                &[*separator],
                b"b.c",
            ]
            .concat();
            for (function, expected) in [
                (b"strip".as_slice(), b"b.c a.h b.c".as_slice()),
                (b"sort", b"a.h b.c"),
                (b"words", b"3"),
                (b"firstword", b"b.c"),
                (b"lastword", b"b.c"),
                (b"suffix", b".c .h .c"),
                (b"basename", b"b a b"),
                (b"notdir", b"b.c a.h b.c"),
                (b"dir", b"./ ./ ./"),
            ] {
                let expression = [b"$(".as_slice(), function, b" ", &list, b")"].concat();
                assert_eq!(expand(&expression), expected, "{function:?}, {separator}");
            }
        }
        assert_eq!(expand(b"$(words a\x1cb\x85c\xa0d)"), b"1");
        assert_eq!(expand(b"$(strip a\x1cb\x85c\xa0d)"), b"a\x1cb\x85c\xa0d");
        assert_eq!(expand(b"$(word \x0b2\x0b,a\x0bb\x0bc)"), b"b");
        assert_eq!(expand(b"$(join a\x0bb,c\x0bd)"), b"ac bd");
        assert_eq!(expand(b"$(filter a\x0bb,a\x0bc\x0bb)"), b"a b");
        assert_eq!(expand(b"$(filter-out a\x0bb,a\x0bc\x0bb)"), b"c");
        assert_eq!(expand(b"$(addprefix p,a\x0bb)"), b"pa pb");
        assert_eq!(expand(b"$(addsuffix s,a\x0bb)"), b"as bs");
    }

    #[test]
    fn word_selection_preserves_interior_bytes_and_string_functions_stay_literal() {
        assert_eq!(expand(b"$(wordlist 2,3,a\x0bb\r\nc\x0cd)"), b"b\r\nc");
        assert_eq!(expand(b"$(patsubst a,z,\x0ba\r\nb\x0c)"), b"\x0bz\r\nb\x0c");
        assert_eq!(expand(b"$(patsubst %,z%,\x0ba\r\nb\x0c)"), b"za zb");
        assert_eq!(expand(b"$(patsubst ,z,a\x0b)"), b"a\x0bz");
        assert_eq!(expand(b"$(subst a,z,\x0ba\r\nb\x0c)"), b"\x0bz\r\nb\x0c");
        assert_eq!(expand(b"$(findstring a\x0bb,x a\x0bb y)"), b"a\x0bb");
        let mut store = VariableStore::new();
        store.set_working_directory(b"/project");
        define(&mut store, b"a", b"value", Assignment::Recursive);
        assert_eq!(
            store.expand(b"$(abspath a\x0bb)").unwrap(),
            b"/project/a /project/b"
        );
        assert_eq!(
            store
                .expand(b"$(origin a\x0b):$(flavor a\x0b):$(value a\x0b)")
                .unwrap(),
            b"undefined:undefined:"
        );
    }

    #[test]
    fn lazy_conditions_trim_source_whitespace_but_retain_expanded_whitespace() {
        let mut store = VariableStore::new();
        define(&mut store, b"W", b" \t\x0b\r\n\x0c ", Assignment::Simple);
        for (expression, expected) in [
            (
                b"$(if \x0b$(MISSING)\x0b,yes,no)".as_slice(),
                b"no".as_slice(),
            ),
            (b"$(if $(W),yes,no)", b"yes"),
            (b"$(or \x0b, \tselected\x0b ,$(shell never))", b"selected"),
            (b"$(and yes,\x0b,$(shell never))", b""),
            (b"$(and yes, \tselected\x0b )", b"selected"),
            (b"$(or $(W),$(shell never))", b" \t\x0b\r\n\x0c "),
            (b"$(and yes,$(W))", b" \t\x0b\r\n\x0c "),
            (b"$(call or,$(W),fallback)", b"fallback"),
        ] {
            assert_eq!(store.expand(expression).unwrap(), expected);
        }
    }

    #[test]
    fn foreach_binds_the_first_expanded_name_token_and_restores_it() {
        let mut store = VariableStore::new();
        define(&mut store, b"x", b"outer", Assignment::Recursive);
        define(
            &mut store,
            b"NAME",
            b"\x0bx \tignored\x0c",
            Assignment::Simple,
        );
        assert_eq!(
            store
                .expand(b"$(foreach $(NAME),a\x0bb,[$(x):$(origin x):$(flavor x)])|$(x)")
                .unwrap(),
            b"[a:automatic:simple] [b:automatic:simple]|outer"
        );
    }

    #[test]
    fn let_retains_the_exact_last_remainder_and_handles_missing_values_safely() {
        assert_eq!(
            expand(b"$(let a\x0bb,\tfirst\x0bsecond\r\nthird\x0c,[$(a)][$(b)])"),
            b"[first][second\r\nthird\x0c]"
        );
        assert_eq!(
            expand(b"$(let a,\x0bfirst\tsecond \r,[$(a)])"),
            b"[first\tsecond \r]"
        );
        assert_eq!(expand(b"$(let ,ignored,body)"), b"body");
        assert_eq!(expand(b"$(let a b c,,[$(a)][$(b)][$(c)])"), b"[][][]");
        // The approved exception returns an error before evaluating the body.
        assert_eq!(
            VariableStore::new().expand(b"$(let a b, \t\x0b,[$(a)][$(b)])"),
            Err(ExpandError::Safety(crate::safety::SafetyError::EmptyLet))
        );
    }

    #[test]
    fn empty_let_safety_error_preserves_eager_names_values_and_skips_body() {
        let mut store = VariableStore::new();
        let mut messages = Vec::new();
        let mut output = |event: Output<'_>| {
            if let Output::Info(bytes) = event {
                messages.push(bytes.to_vec());
            }
        };
        let result = store.expand_mut_with(
            b"$(let $(info names)a b,$(info values)  ,$(info body)BAD)",
            ExpansionContext::new(None, &mut output),
        );
        assert_eq!(
            result,
            Err(ExpandError::Safety(crate::safety::SafetyError::EmptyLet))
        );
        assert_eq!(messages, [b"names".to_vec(), b"values".to_vec()]);
        assert_eq!(store.expand(b"$(let a,,OK)").unwrap(), b"OK");
    }

    #[test]
    fn undefined_warning_policy_is_live_within_one_expansion() {
        let enabled = std::cell::Cell::new(false);
        let mut events = Vec::new();
        let mut output = |event: Output<'_>| match event {
            Output::Info(message) => {
                events.push(message.to_vec());
                enabled.set(true);
            }
            Output::Warning { message, .. } => events.push(message.to_vec()),
            Output::SystemWarning { message, .. } => events.push(message.english()),
        };
        let store = VariableStore::new();
        assert_eq!(
            store
                .expand_with(
                    b"$(FIRST)$(info switch)$(SECOND)",
                    ExpansionContext::with_receiver(
                        None,
                        &mut crate::diagnostic::WarningOutput::new(&mut output, &enabled)
                    )
                )
                .unwrap(),
            b""
        );
        assert_eq!(
            events,
            [
                b"switch".to_vec(),
                b"warning: undefined variable 'SECOND'".to_vec()
            ]
        );
    }

    #[test]
    fn pure_expansion_remains_quiet_without_a_warning_receiver() {
        let store = VariableStore::new();
        assert_eq!(store.expand(b"$(MISSING)").unwrap(), b"");
        assert_eq!(
            store
                .expand_variable_with(b"MISSING", ExpansionContext::pure())
                .unwrap(),
            b""
        );
    }

    #[test]
    fn call_masks_outer_call_parameters_without_masking_numeric_let_or_foreach_names() {
        let mut store = VariableStore::new();
        define(&mut store, b"BODY", b"$(1)/$(2)", Assignment::Recursive);
        define(
            &mut store,
            b"OUTER",
            b"$(let 2,inner,$(call BODY,$(1)))",
            Assignment::Recursive,
        );
        assert_eq!(
            store.expand(b"$(let 2,outer,$(call BODY,x))").unwrap(),
            b"x/outer"
        );
        assert_eq!(
            store.expand(b"$(foreach 2,a b,$(call BODY,x))").unwrap(),
            b"x/a x/b"
        );
        assert_eq!(store.expand(b"$(call OUTER,x,y)").unwrap(), b"x/");
    }

    #[test]
    fn pattern_replacement_and_literal_replacement_have_distinct_whitespace() {
        assert_eq!(
            expand(b"$(patsubst %.c,%.o,  a.c\tb.c  c.h  )"),
            b"a.o b.o c.h"
        );
        assert_eq!(expand(b"$(patsubst a,b,  a\tb  )"), b"  b\tb  ");
        assert_eq!(expand(b"$(patsubst %.c,,a.c other b.c)"), b"other");
    }

    #[test]
    fn percent_replacement_with_empty_stem_keeps_word_positions() {
        assert_eq!(expand(b"$(patsubst a%,%,a other a)"), b" other ");
        assert_eq!(expand(b"$(patsubst a%,,a other a)"), b"other");
        assert_eq!(expand(b"$(patsubst a%,%,a a)"), b" ");
        assert_eq!(expand(b"$(patsubst a%,,a a)"), b"");
    }

    #[test]
    fn percent_escaping_and_suffix_references() {
        assert_eq!(expand(br"$(patsubst a\%b,ok,a%b aXXb)"), b"ok aXXb");
        assert_eq!(expand(br"$(filter a\%b a%,a%b abc z)"), b"a%b abc");
        let mut store = VariableStore::new();
        define(&mut store, b"X", b" a.c  b.c x.h ", Assignment::Recursive);
        assert_eq!(store.expand(b"$(X:.c=.o)").unwrap(), b"a.o b.o x.h");
        assert_eq!(
            store.expand(b"$(X:%.c=obj/%.o)").unwrap(),
            b"obj/a.o obj/b.o x.h"
        );
    }

    #[test]
    fn filename_functions_keep_their_distinct_empty_word_behavior() {
        assert_eq!(expand(b"$(dir src/a.c b.c nested/)"), b"src/ ./ nested/");
        assert_eq!(expand(b"$(notdir a/ b.c c/)"), b" b.c ");
        assert_eq!(
            expand(b"$(basename a/.profile dir.with.dot/foo file. a..b)"),
            b"a/ dir.with.dot/foo file a."
        );
        assert_eq!(
            expand(b"$(suffix a/.profile dir.with.dot/foo file. a..b)"),
            b".profile . .b"
        );
    }

    #[test]
    fn abspath_uses_selected_directory_not_curdir_variable() {
        let mut store = VariableStore::new();
        store.set_working_directory(b"/work/project");
        define(&mut store, b"CURDIR", b"/pretend", Assignment::Recursive);
        assert_eq!(
            store
                .expand(b"$(abspath ./a ../b /x/../y ../../../../z)")
                .unwrap(),
            b"/work/project/a /work/b /y /z"
        );
    }

    #[test]
    fn startup_abspath_retains_absolute_words_until_relative_base_is_selected() {
        let mut store = VariableStore::new();
        store.set_startup_directory_pending();
        assert_eq!(
            store.expand(b"$(abspath child /a/../b ./next /c)").unwrap(),
            b"/b /c"
        );
        store.set_working_directory(b"/work");
        assert_eq!(
            store.expand(b"$(abspath child /a/../b)").unwrap(),
            b"/work/child /b"
        );
    }

    #[test]
    fn abspath_linux_bound_counts_bytes_before_lexical_reduction() {
        assert_eq!(absolute_path(b"/", &vec![b'/'; 4095]), Some(b"/".to_vec()));
        assert_eq!(absolute_path(b"/", &vec![b'/'; 4096]), None);
        let mut unicode = b"/".to_vec();
        unicode.extend_from_slice(&[0xc3, 0xa9].repeat(2047));
        assert_eq!(absolute_path(b"/", &unicode), Some(unicode.clone()));
        unicode.push(b'x');
        assert_eq!(absolute_path(b"/", &unicode), None);
    }

    #[test]
    fn abspath_selected_base_bounds_each_component_before_later_parent_reduction() {
        let base = b"/work/project";
        let mut relative = vec![b'x'; 4095 - base.len() - 1];
        assert_eq!(absolute_path(base, &relative).unwrap().len(), 4095);
        relative.extend_from_slice(b"/..");
        assert_eq!(absolute_path(base, &relative), Some(base.to_vec()));
        relative.insert(0, b'x');
        assert!(relative.len() < 4096);
        assert_eq!(absolute_path(base, &relative), None);
    }

    #[test]
    fn abspath_omitted_words_preserve_join_spacing() {
        let mut store = VariableStore::new();
        store.set_working_directory(b"/work");
        let rejected = vec![b'/'; 4096];
        let expression = [b"$(abspath /first ".as_slice(), &rejected, b" /last)"].concat();
        assert_eq!(store.expand(&expression).unwrap(), b"/first /last");
        let expression = [b"$(abspath ".as_slice(), &rejected, b" ", &rejected, b")"].concat();
        assert_eq!(store.expand(&expression).unwrap(), b"");
    }

    #[test]
    fn unconfigured_abspath_context_remains_distinct_from_initial_startup() {
        let mut store = VariableStore::new();
        assert!(matches!(
            store.expand(b"$(abspath /a)"),
            Err(ExpandError::Unsupported(_))
        ));
        store.set_startup_directory_pending();
        assert_eq!(store.expand(b"$(abspath /a)").unwrap(), b"/a");
    }

    #[test]
    fn metadata_functions_do_not_expand_values_or_trim_names() {
        let mut store = VariableStore::new();
        define(&mut store, b"X", b"$(shell never)", Assignment::Recursive);
        assert_eq!(
            store
                .expand(b"$(value X):$(flavor X):$(origin X):$(origin X )")
                .unwrap(),
            b"$(shell never):recursive:file:undefined"
        );
    }

    #[test]
    fn lazy_boolean_functions_skip_unsupported_effects() {
        assert_eq!(expand(b"$(if yes,good,$(shell never))"), b"good");
        assert_eq!(expand(b"$(if ,$(error never),good)"), b"good");
        assert_eq!(expand(b"$(or ,first,$(shell never))"), b"first");
        assert_eq!(expand(b"$(and ,$(shell never))"), b"");
        assert_eq!(expand(b"$(and first,second,third)"), b"third");
    }

    #[test]
    fn foreach_bindings_are_simple_automatic_and_restored() {
        let mut store = VariableStore::new();
        define(&mut store, b"x", b"outer", Assignment::Recursive);
        assert_eq!(
            store
                .expand(b"$(foreach x,a b,$(x):$(origin x):$(flavor x))|$(x)")
                .unwrap(),
            b"a:automatic:simple b:automatic:simple|outer"
        );
        assert_eq!(store.expand(b"$(foreach x,,$(shell never))").unwrap(), b"");
    }

    #[test]
    fn foreach_retains_separators_for_empty_body_results() {
        assert_eq!(expand(b"[$(foreach x,a b c,)]"), b"[  ]");
    }

    #[test]
    fn nested_calls_mask_missing_parameters_and_restore_outer_scope() {
        let mut store = VariableStore::new();
        define(&mut store, b"f", b"$(1):$(2)", Assignment::Recursive);
        define(
            &mut store,
            b"g",
            b"$(call f,inner)|$(1):$(2)",
            Assignment::Recursive,
        );
        assert_eq!(
            store.expand(b"$(call g,outer,second)").unwrap(),
            b"inner:|outer:second"
        );
    }

    #[test]
    fn call_arguments_expand_once_and_builtin_names_take_precedence() {
        let mut store = VariableStore::new();
        define(&mut store, b"f", b"$(1)", Assignment::Recursive);
        define(&mut store, b"D", b"$$hi", Assignment::Recursive);
        define(&mut store, b"sort", b"shadowed", Assignment::Recursive);
        assert_eq!(
            store
                .expand(b"$(call f,$(D)):$(call strip,$(D)):$(call sort,z a)")
                .unwrap(),
            b"$hi:$hi:a z"
        );
    }

    #[test]
    fn call_expands_arguments_even_when_function_does_not_use_them() {
        let mut store = VariableStore::new();
        define(&mut store, b"f", b"constant", Assignment::Recursive);
        assert!(matches!(
            store.expand(b"$(call f,$(shell forbidden))"),
            Err(ExpandError::Unsupported(_))
        ));
    }

    #[test]
    fn literal_reference_chains_use_heap_storage_and_preserve_cycles() {
        let mut store = VariableStore::new();
        for index in 0..5000 {
            define(
                &mut store,
                format!("R{index}").as_bytes(),
                format!("$(R{})", index + 1).as_bytes(),
                Assignment::Recursive,
            );
        }
        define(&mut store, b"R5000", b"end", Assignment::Simple);
        assert_eq!(store.expand(b"$(R0):after").unwrap(), b"end:after");
        define(&mut store, b"R5000", b"$(R0)", Assignment::Recursive);
        assert_eq!(
            store.expand(b"$(R0)"),
            Err(ExpandError::RecursiveVariable(b"R0".to_vec()))
        );
    }

    #[test]
    fn literal_alias_boundaries_truncate_nuls_without_expanding_simple_dollars() {
        let mut store = VariableStore::new();
        define(&mut store, b"A", b"${B}", Assignment::Recursive);
        store
            .define_literal(b"B", b"$data\0$(error forbidden)", Origin::File)
            .unwrap();
        assert_eq!(store.expand(b"$(A):after").unwrap(), b"$data:after");
        define(
            &mut store,
            b"A",
            b"$(B)\0$(error forbidden)",
            Assignment::Recursive,
        );
        assert_eq!(store.expand(b"$(A):after").unwrap(), b"$data:after");
    }

    #[test]
    fn literal_chain_warnings_restore_first_binding_and_caller_context() {
        let mut store = VariableStore::new();
        store
            .define(b"A", b"$(B)", Assignment::Recursive, Origin::CommandLine)
            .unwrap();
        let binding = source(19);
        store
            .define_at(
                b"B",
                b"$(MISSING)",
                Assignment::Recursive,
                Origin::File,
                &binding,
            )
            .unwrap();
        let caller = source(27);
        for context in [None, Some(&caller)] {
            let mut captured = Vec::new();
            let enabled = std::cell::Cell::new(true);
            {
                let mut emit = |event: Output<'_>| capture_output(event, &mut captured);
                let mut output = crate::diagnostic::WarningOutput::new(&mut emit, &enabled);
                store
                    .expand_with(
                        b"$(A)$(B)",
                        ExpansionContext::with_receiver(context, &mut output),
                    )
                    .unwrap();
            }
            let locations: Vec<_> = captured
                .into_iter()
                .map(|(_, location, _)| location)
                .collect();
            assert_eq!(
                locations,
                vec![context.cloned(), context.cloned().or(Some(binding.clone()))]
            );
        }
    }

    #[test]
    fn recursive_calls_are_bounded_but_not_confused_with_variable_cycles() {
        let mut store = VariableStore::new();
        define(
            &mut store,
            b"walk",
            b"$(if $(1),$(firstword $(1)) $(call walk,$(wordlist 2,99,$(1))))",
            Assignment::Recursive,
        );
        assert_eq!(store.expand(b"$(call walk,a b c)").unwrap(), b"a b c ");
        define(&mut store, b"loop", b"$(call loop)", Assignment::Recursive);
        assert_eq!(
            store.expand(b"$(call loop)"),
            Err(ExpandError::ExpansionLimit)
        );
    }

    #[test]
    fn expansion_limit_preserves_effect_order_and_terminal_dollar() {
        let mut store = VariableStore::new();
        store
            .define_literal(b"BIG", &vec![b'x'; MAX_OUTPUT - 1], Origin::File)
            .unwrap();
        let mut messages = Vec::new();
        let mut output = |event: Output<'_>| {
            if let Output::Info(message) = event {
                messages.push(message.to_vec());
            }
        };
        let result = store
            .expand_with(
                b"$(info before)$(BIG)q$(info boundary)",
                ExpansionContext::new(None, &mut output),
            )
            .unwrap();
        assert_eq!(result.len(), MAX_OUTPUT);
        assert_eq!(result.last(), Some(&b'q'));
        assert_eq!(messages, [b"before".to_vec(), b"boundary".to_vec()]);
        messages.clear();
        assert_eq!(
            store.expand_with(
                b"$(info before)$(BIG)qr$(info forbidden)",
                ExpansionContext::new(None, &mut |event| {
                    if let Output::Info(message) = event {
                        messages.push(message.to_vec());
                    }
                }),
            ),
            Err(ExpandError::ExpansionLimit)
        );
        assert_eq!(messages, [b"before".to_vec()]);
        let result = store.expand(b"$(BIG)$").unwrap();
        assert_eq!(result.len(), MAX_OUTPUT);
        assert_eq!(result.last(), Some(&b'$'));
    }

    #[test]
    fn let_distributes_words_and_restores_scope() {
        let mut store = VariableStore::new();
        define(&mut store, b"a", b"outer", Assignment::Recursive);
        assert_eq!(
            store
                .expand(b"$(let a b,one two three,$(a):$(b):$(flavor b))|$(a)")
                .unwrap(),
            b"one:two three:simple|outer"
        );
    }

    #[test]
    fn error_distinguishes_empty_invocation_from_variable_and_zero_argument_call() {
        let mut store = VariableStore::new();
        define(&mut store, b"error", b"variable", Assignment::Recursive);
        assert_eq!(store.expand(b"$(error)").unwrap(), b"variable");
        assert_eq!(store.expand(b"$(call error)").unwrap(), b"");
        for input in [b"$(error )".as_slice(), b"$(call error,)"] {
            assert_eq!(store.expand(input), Err(ExpandError::UserError(Vec::new())));
        }
    }

    #[test]
    fn error_message_preserves_bytes_commas_whitespace_and_literal_call_dollars() {
        let store = VariableStore::new();
        for (input, message) in [
            (
                b"$(error   raw\xff,bytes  )".as_slice(),
                b"raw\xff,bytes  ".as_slice(),
            ),
            (b"$(call error, $$(VALUE) ,ignored)", b" $(VALUE) "),
            (b"$(error line\nnext)", b"line\nnext"),
        ] {
            let error = store.expand(input).unwrap_err();
            assert_eq!(error.diagnostic().as_bytes(), message);
        }
    }

    #[test]
    fn error_obeys_lazy_branches_and_eager_call_arguments() {
        let store = VariableStore::new();
        assert_eq!(
            store
                .expand(
                    b"$(if ,$(error unused),ok):$(or yes,$(error unused)):$(and ,$(error unused))"
                )
                .unwrap(),
            b"ok:yes:"
        );
        assert_eq!(
            store.expand(b"$(call error,outer,$(error inner))"),
            Err(ExpandError::UserError(b"inner".to_vec()))
        );
        assert_eq!(
            store.expand(b"$(call if,,ok,$(error eager))"),
            Err(ExpandError::UserError(b"eager".to_vec()))
        );
        assert_eq!(
            store.expand(b"$(error $(word 0,anything))"),
            Err(ExpandError::WordIndexZero)
        );
    }

    #[test]
    fn user_errors_prefer_active_context_without_changing_numeric_error_provenance() {
        let mut store = VariableStore::new();
        let definition = source(2);
        let caller = source(8);
        store
            .define_at(
                b"FAIL",
                b"$(error fatal)",
                Assignment::Recursive,
                Origin::File,
                &definition,
            )
            .unwrap();
        for input in [b"$(FAIL)".as_slice(), b"$(call FAIL)"] {
            let error = store.expand(input).unwrap_err();
            assert_eq!(error.diagnostic_location(Some(&caller)), Some(&caller));
            assert_eq!(error.diagnostic_location(None), Some(&definition));
        }
        store
            .define_at(
                b"FAIL",
                b"$(error $(intcmp bad,0))",
                Assignment::Recursive,
                Origin::File,
                &definition,
            )
            .unwrap();
        let error = store.expand(b"$(FAIL)").unwrap_err();
        assert_eq!(error.diagnostic_location(Some(&caller)), Some(&definition));
    }

    fn capture_output(output: Output<'_>, captured: &mut Vec<(bool, Option<Location>, Vec<u8>)>) {
        match output {
            Output::Info(message) => captured.push((false, None, message.to_vec())),
            Output::Warning { location, message } => {
                captured.push((true, location.cloned(), message.to_vec()))
            }
            Output::SystemWarning { location, message } => {
                captured.push((true, location.cloned(), message.english()))
            }
        }
    }

    #[test]
    fn output_is_synchronous_and_retained_before_later_fatal_expansion() {
        let store = VariableStore::default();
        let mut captured = Vec::new();
        let result = store.expand_with(
            b"$(info first$(warning nested))$(call info,second,$(info extra))$(error fatal)$(info absent)",
            ExpansionContext::new(None, &mut |output| capture_output(output, &mut captured)),
        );
        assert_eq!(result, Err(ExpandError::UserError(b"fatal".to_vec())));
        assert_eq!(
            captured,
            vec![
                (true, None, b"nested".to_vec()),
                (false, None, b"first".to_vec()),
                (false, None, b"extra".to_vec()),
                (false, None, b"second".to_vec())
            ]
        );
    }

    #[test]
    fn output_arity_literal_bytes_and_lazy_branches_match_control_functions() {
        let mut store = VariableStore::default();
        define(&mut store, b"info", b"named", Assignment::Recursive);
        let mut captured = Vec::new();
        let result = store.expand_with(
            b"$(info)|$(call info)$(call warning)$(call info,)$(warning )$(info a,b,\xff)$(call warning,$$(error literal))$(if yes,ok,$(info absent))",
            ExpansionContext::new(None, &mut |output| capture_output(output, &mut captured)),
        ).unwrap();
        assert_eq!(result, b"named|ok");
        assert_eq!(
            captured,
            vec![
                (false, None, Vec::new()),
                (true, None, Vec::new()),
                (false, None, b"a,b,\xff".to_vec()),
                (true, None, b"$(error literal)".to_vec())
            ]
        );
    }

    #[test]
    fn warnings_use_caller_or_first_binding_context_and_restore_nested_context() {
        let mut store = VariableStore::default();
        let outer = Location {
            file: b"outer".as_slice().into(),
            line: 2,
        };
        let inner = Location {
            file: b"inner\xff".as_slice().into(),
            line: 4,
        };
        let caller = Location {
            file: b"recipe".as_slice().into(),
            line: 9,
        };
        store
            .define_at(
                b"OUTER",
                b"$(warning before)$(call INNER)$(warning after)",
                Assignment::Recursive,
                Origin::File,
                &outer,
            )
            .unwrap();
        store
            .define_at(
                b"INNER",
                b"$(warning inner)",
                Assignment::Recursive,
                Origin::File,
                &inner,
            )
            .unwrap();
        for (context, expected) in [
            (None, vec![outer; 3]),
            (Some(&caller), vec![caller.clone(); 3]),
        ] {
            let mut captured = Vec::new();
            store
                .expand_variable_with(
                    b"OUTER",
                    ExpansionContext::new(context, &mut |output| {
                        capture_output(output, &mut captured)
                    }),
                )
                .unwrap();
            assert_eq!(
                captured
                    .into_iter()
                    .map(|(_, location, _)| location.unwrap())
                    .collect::<Vec<_>>(),
                expected
            );
        }
    }

    #[test]
    fn first_unlocated_binding_locks_warning_and_user_error_but_not_validation_location() {
        let mut store = VariableStore::default();
        let inner = source(1);
        store
            .define(
                b"OUTER",
                b"$(INNER)",
                Assignment::Recursive,
                Origin::CommandLine,
            )
            .unwrap();
        for (body, validation) in [
            (b"$(warning first)$(error fatal)".as_slice(), false),
            (b"$(warning first)$(intcmp bad,0)", true),
        ] {
            store
                .define_at(b"INNER", body, Assignment::Recursive, Origin::File, &inner)
                .unwrap();
            let mut captured = Vec::new();
            let error = store
                .expand_with(
                    b"$(call OUTER)",
                    ExpansionContext::new(None, &mut |output| {
                        capture_output(output, &mut captured)
                    }),
                )
                .unwrap_err();
            assert_eq!(captured, vec![(true, None, b"first".to_vec())]);
            assert_eq!(
                error.diagnostic_location(None),
                if validation { Some(&inner) } else { None }
            );
        }
        store
            .define_at(
                b"INNER",
                b"$(warning separate)",
                Assignment::Recursive,
                Origin::File,
                &inner,
            )
            .unwrap();
        let mut captured = Vec::new();
        store
            .expand_with(
                b"$(OUTER)$(INNER)",
                ExpansionContext::new(None, &mut |output| capture_output(output, &mut captured)),
            )
            .unwrap();
        assert_eq!(
            captured,
            vec![
                (true, None, b"separate".to_vec()),
                (true, Some(inner), b"separate".to_vec())
            ]
        );
    }

    #[test]
    fn literal_updates_retain_binding_metadata_until_undefine() {
        let mut store = VariableStore::new();
        define(&mut store, b"X", b"old", Assignment::Recursive);
        store.set_private(b"X", true);
        store.set_export_policy(b"X", Some(true));
        store
            .define_literal(b"X", b"$(untouched)", Origin::File)
            .unwrap();
        store
            .append_literal_at(b"X", b"$tail", Origin::File, &source(1))
            .unwrap();
        let variable = store.get(b"X").unwrap();
        assert_eq!(variable.raw_value(), b"$(untouched) $tail");
        assert_eq!(variable.flavor(), Flavor::Simple);
        assert!(variable.is_private());
        assert_eq!(variable.export_policy(), Some(true));
        assert!(store.undefine(b"X", Origin::File));
        store
            .define_literal(b"X", b"replacement", Origin::File)
            .unwrap();
        let variable = store.get(b"X").unwrap();
        assert!(!variable.is_private());
        assert_eq!(variable.export_policy(), None);
    }

    #[test]
    fn literal_metadata_append_keeps_flavor_and_bytes_without_running_rhs() {
        let mut store = VariableStore::default();
        for assignment in [Assignment::Recursive, Assignment::Simple] {
            store.remove(b"LIST");
            let raw = if assignment == Assignment::Simple {
                b"$$(warning untouched)old".as_slice()
            } else {
                b"$(warning untouched)old"
            };
            store
                .define(b"LIST", raw, assignment, Origin::File)
                .unwrap();
            let flavor = store.get(b"LIST").unwrap().flavor();
            store
                .append_literal_at(b"LIST", b"$(literal)\xff", Origin::File, &source(1))
                .unwrap();
            let variable = store.get(b"LIST").unwrap();
            assert_eq!(
                variable.raw_value(),
                b"$(warning untouched)old $(literal)\xff"
            );
            assert_eq!(variable.flavor(), flavor);
            assert_eq!(variable.definition(), Some(&source(1)));
        }
        store
            .define_literal(b"LIST", b"cli", Origin::CommandLine)
            .unwrap();
        store
            .append_literal_at(b"LIST", b"ignored", Origin::File, &source(9))
            .unwrap();
        assert_eq!(store.get(b"LIST").unwrap().raw_value(), b"cli");
        assert_eq!(store.get(b"LIST").unwrap().definition(), None);
    }

    #[test]
    fn pure_wrappers_reject_observable_output_but_skip_unselected_branches() {
        let mut store = VariableStore::default();
        assert_eq!(
            store.expand(b"$(info x)"),
            Err(ExpandError::Unsupported(b"info".to_vec()))
        );
        assert_eq!(
            store.expand(b"$(if yes,ok,$(warning skipped))").unwrap(),
            b"ok"
        );
        assert_eq!(store.expand(b"$(call warning)").unwrap(), b"");
        assert_eq!(
            store.define(b"X", b"$(warning x)", Assignment::Simple, Origin::File),
            Err(ExpandError::Unsupported(b"warning".to_vec()))
        );
    }

    #[test]
    fn filesystem_effects_preserve_raw_paths_and_distinguish_omitted_text() {
        let store = VariableStore::new();
        let mut operations = Vec::new();
        let mut handler = |effect: FilesystemEffect<'_>| match effect {
            FilesystemEffect::WriteFile { path, text, append } => {
                operations.push((path.to_vec(), text.map(Vec::from), append));
                Ok(Vec::new())
            }
            _ => panic!("unexpected filesystem operation"),
        };
        let result = store
            .expand_with(
                b"$(file >a\xff ignored)$(file >>b,)$(file >c,$$(literal),tail)",
                ExpansionContext::pure().with_filesystem(&mut handler),
            )
            .unwrap();
        assert!(result.is_empty());
        assert_eq!(
            operations,
            [
                (b"a\xff".to_vec(), None, false),
                (b"b".to_vec(), Some(Vec::new()), true),
                (b"c".to_vec(), Some(b"$(literal),tail".to_vec()), false),
            ]
        );
    }

    #[test]
    fn filesystem_tokens_include_vertical_tab_separators() {
        let store = VariableStore::new();
        let mut paths = Vec::new();
        let mut handler = |effect: FilesystemEffect<'_>| {
            match effect {
                FilesystemEffect::ReadFile(path) => paths.push(path.to_vec()),
                FilesystemEffect::WriteFile { path, .. } => paths.push(path.to_vec()),
                FilesystemEffect::Realpath(path) => paths.push(path.to_vec()),
                FilesystemEffect::Wildcard(_)
                | FilesystemEffect::ArchiveGlob(_)
                | FilesystemEffect::ArchiveGlobWithFirstFallback { .. }
                | FilesystemEffect::RuleGlob(_)
                | FilesystemEffect::IncludeGlob(_)
                | FilesystemEffect::Tilde(_)
                | FilesystemEffect::InvalidateDirectoryCache
                | FilesystemEffect::DirectoryName(_) => {
                    panic!("unexpected filesystem operation")
                }
            }
            Ok(Vec::new())
        };
        let result = store
            .expand_with(
                b"$(file <\x0bin\x0bignored)$(file >\x0bout\x0bignored,text)$(realpath a\x0bb)",
                ExpansionContext::pure().with_filesystem(&mut handler),
            )
            .unwrap();
        assert!(result.is_empty());
        assert_eq!(
            paths,
            [
                b"in".to_vec(),
                b"out".to_vec(),
                b"a".to_vec(),
                b"b".to_vec()
            ]
        );
    }

    #[test]
    fn filesystem_validation_runs_after_all_argument_effects() {
        let store = VariableStore::new();
        assert_eq!(
            store.expand(b"$(call file)"),
            Err(ExpandError::InsufficientArguments {
                function: b"file".to_vec(),
                count: 0,
            })
        );
        for (input, expected) in [
            (
                b"$(file >,$(info rhs))".as_slice(),
                b"file: missing filename".as_slice(),
            ),
            (
                b"$(file invalid,$(info rhs))".as_slice(),
                b"file: invalid file operation: invalid".as_slice(),
            ),
            (
                b"$(file <in,$(info rhs))".as_slice(),
                b"file: too many arguments".as_slice(),
            ),
        ] {
            let mut outputs = Vec::new();
            let mut calls = 0;
            let mut handler = |_effect: FilesystemEffect<'_>| {
                calls += 1;
                Ok(Vec::new())
            };
            let error = store
                .expand_with(
                    input,
                    ExpansionContext::new(None, &mut |output| {
                        if let Output::Info(message) = output {
                            outputs.push(message.to_vec());
                        }
                    })
                    .with_filesystem(&mut handler),
                )
                .unwrap_err();
            assert_eq!(error.diagnostic().as_bytes(), expected);
            assert_eq!(outputs, [b"rhs".to_vec()]);
            assert_eq!(calls, 0);
        }
    }

    #[test]
    fn filesystem_io_errors_use_active_context_while_usage_uses_binding_source() {
        let mut store = VariableStore::new();
        store
            .define_at(
                b"F",
                b"$(file >missing/out,x)",
                Assignment::Recursive,
                Origin::File,
                &source(1),
            )
            .unwrap();
        for active in [None, Some(source(4))] {
            let mut handler = |_effect: FilesystemEffect<'_>| {
                Err(b"open: missing/out: No such file or directory"
                    .to_vec()
                    .into())
            };
            let error = store
                .expand_with(
                    b"$(F)",
                    ExpansionContext::new(active.as_ref(), &mut |_| {})
                        .with_filesystem(&mut handler),
                )
                .unwrap_err();
            assert_eq!(error.diagnostic_location(active.as_ref()), active.as_ref());
        }
        store
            .define_at(
                b"F",
                b"$(file >,x)",
                Assignment::Recursive,
                Origin::File,
                &source(1),
            )
            .unwrap();
        let active = source(4);
        let error = store
            .expand_with(b"$(F)", ExpansionContext::new(Some(&active), &mut |_| {}))
            .unwrap_err();
        assert_eq!(error.diagnostic_location(Some(&active)), Some(&source(1)));
    }

    #[test]
    fn realpath_joins_successes_preserves_duplicates_and_accepts_empty_call() {
        let store = VariableStore::new();
        assert_eq!(
            store.expand(b"$(call realpath)|$(realpath )").unwrap(),
            b"|"
        );
        let mut paths = Vec::new();
        let mut handler = |effect: FilesystemEffect<'_>| {
            let FilesystemEffect::Realpath(path) = effect else {
                panic!("wrong operation")
            };
            paths.push(path.to_vec());
            Ok(if path == b"missing" {
                Vec::new()
            } else {
                [b"/root/".as_slice(), path].concat()
            })
        };
        assert_eq!(
            store
                .expand_with(
                    b"$(realpath a missing a\xff a)",
                    ExpansionContext::pure().with_filesystem(&mut handler)
                )
                .unwrap(),
            b"/root/a /root/a\xff /root/a"
        );
        assert_eq!(
            paths,
            [
                b"a".to_vec(),
                b"missing".to_vec(),
                b"a\xff".to_vec(),
                b"a".to_vec()
            ]
        );
        assert!(
            matches!(store.expand(b"$(file >out,text)"), Err(ExpandError::Unsupported(name)) if name == b"file")
        );
    }

    #[test]
    fn file_reads_retain_nul_until_each_expansion_consumer_finishes() {
        let mut store = VariableStore::new();
        store
            .define(
                b"F",
                b"before$(file <data)after",
                Assignment::Recursive,
                Origin::File,
            )
            .unwrap();
        let mut handler = |effect: FilesystemEffect<'_>| {
            assert!(matches!(effect, FilesystemEffect::ReadFile(b"data")));
            Ok(b"a\0b".to_vec())
        };
        let mut messages = Vec::new();
        assert_eq!(
            store
                .expand_with(
                    b"$(info before$(file <data)$(info suffix)after)",
                    ExpansionContext::new(None, &mut |output| {
                        if let Output::Info(message) = output {
                            messages.push(message.to_vec());
                        }
                    })
                    .with_filesystem(&mut handler)
                )
                .unwrap(),
            b""
        );
        assert_eq!(messages, [b"suffix".to_vec(), b"beforea".to_vec()]);
        for (input, expected) in [
            (b"$(F):tail".as_slice(), b"beforea:tail".as_slice()),
            (
                b"$(subst a,z,before$(file <data)after):tail".as_slice(),
                b"beforez:tail".as_slice(),
            ),
            (
                b"$(if yes,$(file <data)after)outside".as_slice(),
                b"aoutside".as_slice(),
            ),
        ] {
            assert_eq!(
                store
                    .expand_with(
                        input,
                        ExpansionContext::pure().with_filesystem(&mut handler)
                    )
                    .unwrap(),
                expected
            );
        }
        assert_eq!(
            store.expand(b"left\0$(error must-not-expand)").unwrap(),
            b"left"
        );
    }

    #[test]
    fn simple_parentheses_and_unmatched_nested_names_keep_distinct_boundaries() {
        let mut store = VariableStore::new();
        store
            .define(b"name (value", b"FIRST", Assignment::Simple, Origin::File)
            .unwrap();
        store
            .define(b"$(missing", b"RAW", Assignment::Simple, Origin::File)
            .unwrap();
        assert_eq!(store.expand(b"$(name (value))tail").unwrap(), b"FIRST)tail");
        assert_eq!(store.expand(b"$($(missing)tail").unwrap(), b"RAW");
        assert_eq!(store.expand(b"$(subst x,(x),x)tail").unwrap(), b"(x)tail");
    }

    #[test]
    fn disabled_guile_names_follow_ordinary_variable_lookup_and_call_bindings() {
        let mut store = VariableStore::new();
        store
            .define(
                b"guile",
                b"[$(0)|$(1)|$(2)]",
                Assignment::Recursive,
                Origin::File,
            )
            .unwrap();
        store
            .define(b"guile form", b"variable", Assignment::Simple, Origin::File)
            .unwrap();
        assert_eq!(store.expand(b"$(guile form)").unwrap(), b"variable");
        assert_eq!(store.expand(b"$(guile missing)").unwrap(), b"");
        assert_eq!(
            store.expand(b"$(call guile,one,two)").unwrap(),
            b"[guile|one|two]"
        );
        assert_eq!(store.expand(b"$(guile)").unwrap(), b"[||]");
    }

    #[test]
    fn unimplemented_effects_are_explicitly_unsupported() {
        for name in ["shell", "eval", "wildcard", "realpath"] {
            let input = format!("$({name} value)");
            assert_eq!(
                VariableStore::new().expand(input.as_bytes()),
                Err(ExpandError::Unsupported(name.as_bytes().to_vec()))
            );
        }
        assert!(matches!(
            VariableStore::new().define(b"X", b"command", Assignment::Shell, Origin::File),
            Err(ExpandError::Unsupported(_))
        ));
    }

    #[test]
    fn foreach_trims_the_expanded_binding_name() {
        assert_eq!(
            expand(b"$(foreach x ,a b,[$(x)]-[$(x )])"),
            b"[a]-[] [b]-[]"
        );
    }

    #[test]
    fn call_to_lazy_builtin_still_expands_its_body() {
        assert_eq!(expand(b"$(call foreach,x,a b,$$(x))"), b"a b");
        assert_eq!(expand(b"$(call let,x,a b,$$(x))"), b"a b");
    }

    #[test]
    fn literal_values_preserve_dollars_without_rhs_evaluation() {
        let mut store = VariableStore::new();
        store
            .define_literal(b"@", b"output$X", Origin::Automatic)
            .unwrap();
        assert_eq!(
            store.expand(b"$@ $(flavor @) $(origin @)").unwrap(),
            b"output$X simple automatic"
        );
        store
            .define_literal(b"@", b"ignored", Origin::File)
            .unwrap();
        assert_eq!(store.expand(b"$@").unwrap(), b"output$X");
    }

    fn scoped_define(
        scope: &mut TargetScope,
        globals: &mut VariableStore,
        name: &[u8],
        value: &[u8],
        assignment: Assignment,
    ) {
        scope
            .define_with(
                globals,
                name,
                value,
                assignment,
                Origin::File,
                false,
                None,
                Some(&source(4)),
                ExpansionContext::pure(),
            )
            .unwrap();
    }

    fn append_stress_context(depth: usize, body: impl Fn(usize) -> Vec<u8>) -> VariableStore {
        let mut globals = VariableStore::new();
        define(&mut globals, b"V", b"base", Assignment::Recursive);
        for index in 0..192 {
            define(
                &mut globals,
                format!("R{index}").as_bytes(),
                format!("$(if yes,[$(R{})])", index + 1).as_bytes(),
                Assignment::Recursive,
            );
        }
        define(&mut globals, b"R192", b"$(V)", Assignment::Recursive);
        let mut scopes = Vec::new();
        for index in 0..depth {
            let mut scope = TargetScope::default();
            scoped_define(
                &mut scope,
                &mut globals,
                b"V",
                &body(index),
                Assignment::Append,
            );
            scopes.push(scope);
        }
        globals.with_target_scopes(&scopes.iter().collect::<Vec<_>>())
    }

    #[test]
    fn thousands_of_append_layers_preserve_body_and_effect_order() {
        let store =
            append_stress_context(2048, |i| format!("$(file >>seen,e{i})e{i}").into_bytes());
        for (input, wrapped) in [(b"$(V)".as_slice(), false), (b"$(R0)", true)] {
            let mut events = Vec::new();
            let mut filesystem =
                |effect: FilesystemEffect<'_>| -> Result<Vec<u8>, FilesystemError> {
                    if let FilesystemEffect::WriteFile {
                        text: Some(text), ..
                    } = effect
                    {
                        events.push(text.to_vec());
                    } else {
                        panic!("unexpected effect");
                    }
                    Ok(Vec::new())
                };
            let value = store
                .expand_with(
                    input,
                    ExpansionContext::pure().with_filesystem(&mut filesystem),
                )
                .unwrap();
            let mut expected = b"base".to_vec();
            for i in 0..2048 {
                expected.extend_from_slice(format!(" e{i}").as_bytes());
            }
            if wrapped {
                expected = [vec![b'['; 192], expected, vec![b']'; 192]].concat();
            }
            assert_eq!(value, expected);
            assert_eq!(
                events,
                (0..2048)
                    .map(|i| format!("e{i}").into_bytes())
                    .collect::<Vec<_>>()
            );
        }
    }

    #[test]
    fn cancellation_during_append_bodies_restores_active_state() {
        use std::sync::atomic::{AtomicBool, Ordering};
        let store = append_stress_context(512, |_| b"$(file >>seen,E)x".to_vec());
        for input in [b"$(V)".as_slice(), b"$(R0)"] {
            let cancelled = AtomicBool::new(false);
            let mut writes = 0;
            let mut filesystem = |_: FilesystemEffect<'_>| -> Result<Vec<u8>, FilesystemError> {
                writes += 1;
                if writes == 20 {
                    cancelled.store(true, Ordering::Relaxed);
                }
                Ok(Vec::new())
            };
            let context = ExpansionContext::pure()
                .with_filesystem(&mut filesystem)
                .with_cancellation(&cancelled);
            let mut expansion = store.expansion(context);
            assert!(matches!(
                expansion.expand(input),
                Err(ExpandError::Cancelled)
            ));
            assert!(expansion.active.is_empty());
            assert!(expansion.bindings.is_empty());
            assert!(expansion.binding_context.is_none());
            cancelled.store(false, Ordering::Relaxed);
            assert_eq!(expansion.expand(b"after").unwrap(), b"after");
            drop(expansion);
            assert_eq!(writes, 20);
        }
    }

    #[test]
    fn additional_append_storage_rejects_before_the_outer_body_effect() {
        let mut store = append_stress_context(260, |_| vec![b'x'; 128 * 1024]);
        let global = Arc::make_mut(&mut store.layers.make_mut().last_mut().unwrap().variables)
            .get_mut(b"V".as_slice())
            .unwrap();
        global.value = b"$(file >>seen,E)base".to_vec();
        for input in [b"$(V)".as_slice(), b"$(R0)"] {
            let mut writes = 0;
            let mut filesystem = |_: FilesystemEffect<'_>| -> Result<Vec<u8>, FilesystemError> {
                writes += 1;
                Ok(Vec::new())
            };
            let error = store
                .expand_with(
                    input,
                    ExpansionContext::pure().with_filesystem(&mut filesystem),
                )
                .unwrap_err();
            assert_eq!(
                error.diagnostic().as_bytes(),
                ExpandError::ExpansionLimit.diagnostic().as_bytes()
            );
            assert_eq!(writes, 0);
        }
    }

    #[test]
    fn append_separator_overflow_prevents_the_next_body_effect() {
        let mut store = append_stress_context(1, |_| b"$(file >>seen,E)x".to_vec());
        let global = Arc::make_mut(&mut store.layers.make_mut().last_mut().unwrap().variables)
            .get_mut(b"V".as_slice())
            .unwrap();
        global.flavor = Flavor::Simple;
        global.value = vec![b'x'; MAX_OUTPUT];
        for input in [b"$(V)".as_slice(), b"$(R0)"] {
            let mut writes = 0;
            let mut filesystem = |_: FilesystemEffect<'_>| -> Result<Vec<u8>, FilesystemError> {
                writes += 1;
                Ok(Vec::new())
            };
            let error = store
                .expand_with(
                    input,
                    ExpansionContext::pure().with_filesystem(&mut filesystem),
                )
                .unwrap_err();
            assert_eq!(
                error.diagnostic().as_bytes(),
                ExpandError::ExpansionLimit.diagnostic().as_bytes()
            );
            assert_eq!(writes, 0);
        }
    }

    #[test]
    fn intermediate_search_only_fills_vacant_declaration_slots() {
        let mut globals = VariableStore::new();
        globals.enable_database_history(crate::database::TableHistory::new(
            crate::database::HashKind::Variable,
            1024,
        ));
        let mut target = TargetScope::for_target(b"item.mid");
        scoped_define(
            &mut target,
            &mut globals,
            b"@",
            b"named",
            Assignment::Simple,
        );
        scoped_define(
            &mut target,
            &mut globals,
            b".SHELLSTATUS",
            b"31",
            Assignment::Simple,
        );
        let mut search = globals.with_target_scopes(&[]);
        search
            .define_literal(b"@", b"item.mid", Origin::Automatic)
            .unwrap();
        search
            .define_literal(b"*", b"item", Origin::Automatic)
            .unwrap();
        search.define_shell_status(b"7").unwrap();

        let mut file = globals.with_target_scopes(&[&target]);
        file.share_search_history(&mut search);
        file.retain_file_locals(search);
        assert_eq!(
            file.expand(b"$@|$*|$(.SHELLSTATUS)").unwrap(),
            b"named|item|31"
        );
        assert_eq!(file.database_stats().unwrap().filled, 3);
        assert_eq!(target.database_stats().unwrap().filled, 3);
    }

    #[test]
    fn target_context_layers_share_globals_and_isolate_automatic_mutations() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"X", b"global", Assignment::Recursive);
        let first = globals.with_target_scopes(&[]);
        let mut second = first.with_target_scopes(&[]);
        assert!(Arc::ptr_eq(&globals.variables, &second.layers[0].variables));
        assert_eq!(second.layers.len(), 1);
        second
            .define_literal(b"@", b"target", Origin::Automatic)
            .unwrap();
        assert!(globals.get(b"@").is_none());
        assert!(first.get(b"@").is_none());
        assert_eq!(second.expand(b"$@:$(X)").unwrap(), b"target:global");
        assert_eq!(second.definitions().count(), 2);
    }

    #[test]
    fn empty_declaration_lexical_keeps_shared_layers() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"X", b"global", Assignment::Recursive);
        let mut context = globals.with_target_scopes(&[]);
        let snapshot = context.clone();
        for lexical in [
            DeclarationLexical::default(),
            DeclarationLexical::capture(&[LocalFrame::new(None)]),
        ] {
            context.add_declaration_lexical(&lexical);
            assert!(Arc::ptr_eq(
                context.layers.0.as_ref().unwrap(),
                snapshot.layers.0.as_ref().unwrap(),
            ));
        }
    }

    #[test]
    fn target_immediate_values_use_local_parse_context_and_keep_literal_dollars() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"K", b"global", Assignment::Recursive);
        let mut scope = TargetScope::default();
        scoped_define(
            &mut scope,
            &mut globals,
            b"K",
            b"local",
            Assignment::Recursive,
        );
        scoped_define(
            &mut scope,
            &mut globals,
            b"X",
            b"$(K)-$$K",
            Assignment::Simple,
        );
        scoped_define(
            &mut scope,
            &mut globals,
            b"K",
            b"later",
            Assignment::Recursive,
        );
        let context = globals.with_target_scopes(&[&scope]);
        assert_eq!(context.expand(b"$(X)|$(K)").unwrap(), b"local-$K|later");
        assert_eq!(globals.expand(b"$(K)|$(X)").unwrap(), b"global|");
    }

    #[test]
    fn scope_selection_precedes_origin_and_private_child_exposes_ancestor_again() {
        let mut globals = VariableStore::new();
        globals
            .define(b"X", b"global", Assignment::Recursive, Origin::Override)
            .unwrap();
        let mut parent = TargetScope::default();
        parent
            .define_with(
                &mut globals,
                b"X",
                b"parent",
                Assignment::Recursive,
                Origin::Override,
                false,
                None,
                None,
                ExpansionContext::pure(),
            )
            .unwrap();
        let mut child = TargetScope::default();
        child
            .define_with(
                &mut globals,
                b"X",
                b"child",
                Assignment::Recursive,
                Origin::File,
                true,
                None,
                None,
                ExpansionContext::pure(),
            )
            .unwrap();
        let parent_context = globals.with_target_scopes(&[&parent]);
        let child_context = parent_context.with_target_scopes(&[&child]);
        assert_eq!(
            child_context.expand(b"$(X) $(origin X)").unwrap(),
            b"child file"
        );
        let grandchild = child_context.with_target_scopes(&[]);
        assert_eq!(
            grandchild.expand(b"$(X) $(origin X)").unwrap(),
            b"parent override"
        );
        assert_eq!(
            grandchild
                .definitions()
                .filter(|(name, _)| *name == b"X")
                .count(),
            1
        );
    }

    #[test]
    fn inherited_append_keeps_each_suffix_and_expands_outer_in_current_context() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"K", b"old", Assignment::Recursive);
        define(&mut globals, b"X", b"base-$(K)", Assignment::Recursive);
        let mut parent = TargetScope::default();
        scoped_define(
            &mut parent,
            &mut globals,
            b"X",
            b"parent-$(K)",
            Assignment::Append,
        );
        let mut child = TargetScope::default();
        scoped_define(
            &mut child,
            &mut globals,
            b"X",
            b"child-$(K)",
            Assignment::Append,
        );
        scoped_define(
            &mut child,
            &mut globals,
            b"K",
            b"child",
            Assignment::Recursive,
        );
        let context = globals
            .with_target_scopes(&[&parent])
            .with_target_scopes(&[&child]);
        assert_eq!(
            context.expand(b"$(X)|$(value X)|$(flavor X)").unwrap(),
            b"base-child parent-child child-child|child-$(K)|recursive"
        );
    }

    #[test]
    fn first_target_append_is_recursive_even_over_global_simple_and_preserves_empty_suffix() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"K", b"old", Assignment::Recursive);
        define(&mut globals, b"X", b"base-$(K)", Assignment::Simple);
        let mut parent = TargetScope::default();
        scoped_define(&mut parent, &mut globals, b"X", b"", Assignment::Append);
        let mut child = TargetScope::default();
        scoped_define(
            &mut child,
            &mut globals,
            b"X",
            b"tail-$(K)",
            Assignment::Append,
        );
        define(&mut globals, b"K", b"new", Assignment::Recursive);
        let context = globals
            .with_target_scopes(&[&parent])
            .with_target_scopes(&[&child]);
        assert_eq!(
            context.expand(b"$(X)|$(value X)|$(flavor X)").unwrap(),
            b"base-old  tail-new|tail-$(K)|recursive"
        );
    }

    #[test]
    fn replacing_local_append_discards_its_outer_value() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"X", b"global", Assignment::Recursive);
        let mut scope = TargetScope::default();
        scoped_define(
            &mut scope,
            &mut globals,
            b"X",
            b"append",
            Assignment::Append,
        );
        scoped_define(
            &mut scope,
            &mut globals,
            b"X",
            b"replacement",
            Assignment::Recursive,
        );
        assert_eq!(
            globals
                .with_target_scopes(&[&scope])
                .expand(b"$(X)")
                .unwrap(),
            b"replacement"
        );
    }

    #[test]
    fn losing_target_assignment_resets_append_metadata_except_for_conditional() {
        for assignment in [
            Assignment::Recursive,
            Assignment::Simple,
            Assignment::Conditional,
        ] {
            let mut globals = VariableStore::new();
            define(&mut globals, b"X", b"global", Assignment::Recursive);
            let mut scope = TargetScope::default();
            scope
                .define_with(
                    &mut globals,
                    b"X",
                    b"suffix",
                    Assignment::Append,
                    Origin::Override,
                    false,
                    None,
                    None,
                    ExpansionContext::pure(),
                )
                .unwrap();
            scoped_define(&mut scope, &mut globals, b"X", b"ignored", assignment);
            let expected = if assignment == Assignment::Conditional {
                b"global suffix|suffix".as_slice()
            } else {
                b"suffix|suffix".as_slice()
            };
            assert_eq!(
                globals
                    .with_target_scopes(&[&scope])
                    .expand(b"$(X)|$(value X)")
                    .unwrap(),
                expected
            );
        }
    }

    #[test]
    fn call_and_function_local_bindings_work_with_target_appends() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"X", b"global-$(1)", Assignment::Recursive);
        let mut scope = TargetScope::default();
        scoped_define(
            &mut scope,
            &mut globals,
            b"X",
            b"local-$(1)",
            Assignment::Append,
        );
        let context = globals.with_target_scopes(&[&scope]);
        assert_eq!(
            context
                .expand(b"$(call X,arg)|$(foreach X,a b,$(X))")
                .unwrap(),
            b"global-arg local-arg|a b"
        );
    }

    #[test]
    fn target_append_detects_recursive_reference_and_preserves_provenance() {
        let mut globals = VariableStore::new();
        globals
            .define_at(
                b"X",
                b"$(X)",
                Assignment::Recursive,
                Origin::File,
                &source(2),
            )
            .unwrap();
        let mut scope = TargetScope::default();
        scoped_define(
            &mut scope,
            &mut globals,
            b"X",
            b"suffix",
            Assignment::Append,
        );
        let error = globals
            .with_target_scopes(&[&scope])
            .expand(b"$(X)")
            .unwrap_err();
        assert!(
            error
                .diagnostic()
                .to_string()
                .contains("Recursive variable 'X'")
        );
        assert_eq!(error.location(), Some(&source(4)));
    }

    #[test]
    fn target_command_line_snapshot_is_distinct_from_suppressed_conditional() {
        let mut globals = VariableStore::new();
        globals
            .define(b"X", b"cli", Assignment::Simple, Origin::CommandLine)
            .unwrap();
        let mut normal = TargetScope::default();
        scoped_define(
            &mut normal,
            &mut globals,
            b"X",
            b"ignored",
            Assignment::Recursive,
        );
        let mut conditional = TargetScope::default();
        scoped_define(
            &mut conditional,
            &mut globals,
            b"X",
            b"ignored",
            Assignment::Conditional,
        );
        globals
            .define(b"X", b"later", Assignment::Recursive, Origin::Override)
            .unwrap();
        assert_eq!(
            globals
                .with_target_scopes(&[&normal])
                .expand(b"$(X) $(origin X) $(flavor X)")
                .unwrap(),
            b"cli command line simple"
        );
        assert_eq!(
            globals
                .with_target_scopes(&[&conditional])
                .expand(b"$(X)")
                .unwrap(),
            b"later"
        );
        assert!(conditional.get(b"X").is_none());
    }

    #[test]
    fn target_first_append_does_not_evaluate_losing_suffix_for_simple_cli_binding() {
        let mut globals = VariableStore::new();
        globals
            .define(b"X", b"cli", Assignment::Simple, Origin::CommandLine)
            .unwrap();
        let mut scope = TargetScope::default();
        scoped_define(
            &mut scope,
            &mut globals,
            b"X",
            b"$(error unused)",
            Assignment::Append,
        );
        assert_eq!(
            globals
                .with_target_scopes(&[&scope])
                .expand(b"$(X)")
                .unwrap(),
            b"cli"
        );
    }

    #[test]
    fn suppressed_target_conditional_can_mark_global_private_without_copying_it() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"X", b"global", Assignment::Recursive);
        let mut scope = TargetScope::default();
        scope
            .define_with(
                &mut globals,
                b"X",
                b"ignored",
                Assignment::Conditional,
                Origin::File,
                true,
                None,
                None,
                ExpansionContext::pure(),
            )
            .unwrap();
        assert!(scope.get(b"X").is_none());
        assert!(globals.get(b"X").unwrap().is_private());
        assert_eq!(globals.expand(b"$(X)").unwrap(), b"global");
        assert_eq!(
            globals
                .with_target_scopes(&[&scope])
                .expand(b"$(X)")
                .unwrap(),
            b""
        );
        define(&mut globals, b"X", b"later", Assignment::Recursive);
        assert!(globals.get(b"X").unwrap().is_private());
        scoped_define(
            &mut scope,
            &mut globals,
            b"X",
            b"created",
            Assignment::Conditional,
        );
        assert_eq!(
            globals
                .with_target_scopes(&[&scope])
                .expand(b"$(X)")
                .unwrap(),
            b"created"
        );
    }

    #[test]
    fn unqualified_losing_target_assignment_resets_privacy_but_keeps_export_policy() {
        let mut globals = VariableStore::new();
        let mut scope = TargetScope::default();
        scope
            .define_with(
                &mut globals,
                b"X",
                b"first",
                Assignment::Recursive,
                Origin::Override,
                true,
                Some(false),
                None,
                ExpansionContext::pure(),
            )
            .unwrap();
        scoped_define(
            &mut scope,
            &mut globals,
            b"X",
            b"ignored",
            Assignment::Conditional,
        );
        let child = globals
            .with_target_scopes(&[&scope])
            .with_target_scopes(&[]);
        assert_eq!(child.expand(b"$(X)").unwrap(), b"first");
        assert_eq!(child.export_policy(b"X"), Some(false));
    }

    #[test]
    fn scoped_export_policies_inherit_independently_from_selected_values() {
        let mut globals = VariableStore::new();
        let mut parent = TargetScope::default();
        parent
            .define_with(
                &mut globals,
                b"X",
                b"parent",
                Assignment::Recursive,
                Origin::File,
                false,
                Some(false),
                None,
                ExpansionContext::pure(),
            )
            .unwrap();
        let mut child = TargetScope::default();
        scoped_define(
            &mut child,
            &mut globals,
            b"X",
            b"child",
            Assignment::Recursive,
        );
        let context = globals
            .with_target_scopes(&[&parent])
            .with_target_scopes(&[&child]);
        assert_eq!(context.expand(b"$(X)").unwrap(), b"child");
        assert_eq!(context.export_policy(b"X"), Some(false));
        child
            .define_with(
                &mut globals,
                b"X",
                b"private",
                Assignment::Recursive,
                Origin::File,
                true,
                Some(true),
                None,
                ExpansionContext::pure(),
            )
            .unwrap();
        let context = globals
            .with_target_scopes(&[&parent])
            .with_target_scopes(&[&child]);
        assert_eq!(context.export_policy(b"X"), Some(true));
        assert_eq!(
            context.with_target_scopes(&[]).export_policy(b"X"),
            Some(false)
        );
    }

    #[test]
    fn environment_override_promotes_only_on_global_collision_after_rhs_evaluation() {
        let mut globals = VariableStore::new();
        globals.set_environment_override(true);
        globals
            .define(b"X", b"env", Assignment::Recursive, Origin::Environment)
            .unwrap();
        let mut early = TargetScope::default();
        scoped_define(
            &mut early,
            &mut globals,
            b"X",
            b"local",
            Assignment::Recursive,
        );
        define(&mut globals, b"X", b"unused", Assignment::Conditional);
        assert_eq!(globals.get(b"X").unwrap().origin(), Origin::Environment);
        let mut outputs = Vec::new();
        globals
            .define_with(
                b"X",
                b"$(info $(origin X))ignored",
                Assignment::Simple,
                Origin::File,
                None,
                ExpansionContext::new(None, &mut |output| {
                    if let Output::Info(bytes) = output {
                        outputs.push(bytes.to_vec());
                    }
                }),
            )
            .unwrap();
        assert_eq!(outputs, vec![b"environment".to_vec()]);
        assert_eq!(
            globals.get(b"X").unwrap().origin(),
            Origin::EnvironmentOverride
        );
        let mut late = TargetScope::default();
        scoped_define(
            &mut late,
            &mut globals,
            b"X",
            b"ignored",
            Assignment::Recursive,
        );
        assert_eq!(
            globals
                .with_target_scopes(&[&early])
                .expand(b"$(X) $(origin X)")
                .unwrap(),
            b"local file"
        );
        assert_eq!(
            globals
                .with_target_scopes(&[&late])
                .expand(b"$(X) $(origin X)")
                .unwrap(),
            b"env environment override"
        );
    }

    #[test]
    fn literal_initialization_and_metadata_append_promote_environment_collisions() {
        for origin in [Origin::Default, Origin::File] {
            let mut globals = VariableStore::new();
            globals.set_environment_override(true);
            globals
                .define(b"X", b"env$Y", Assignment::Recursive, Origin::Environment)
                .unwrap();
            globals.define_literal(b"X", b"default", origin).unwrap();
            let variable = globals.get(b"X").unwrap();
            assert_eq!(variable.raw_value(), b"env$Y");
            assert_eq!(variable.origin(), Origin::EnvironmentOverride);
            assert_eq!(variable.flavor(), Flavor::Recursive);
        }
        let mut globals = VariableStore::new();
        globals.set_environment_override(true);
        globals
            .define(b"X", b"env$Y", Assignment::Recursive, Origin::Environment)
            .unwrap();
        globals
            .append_literal_at(b"X", b"file", Origin::File, &source(1))
            .unwrap();
        assert_eq!(globals.get(b"X").unwrap().raw_value(), b"env$Y");
        assert_eq!(
            globals.get(b"X").unwrap().origin(),
            Origin::EnvironmentOverride
        );
        assert_eq!(globals.get(b"X").unwrap().definition(), None);
    }

    #[test]
    fn environment_origin_survives_empty_append_but_undefine_promotes_it() {
        let mut globals = VariableStore::new();
        globals.set_environment_override(true);
        globals
            .define(b"X", b"env", Assignment::Recursive, Origin::Environment)
            .unwrap();
        define(&mut globals, b"X", b"", Assignment::Append);
        assert_eq!(globals.get(b"X").unwrap().origin(), Origin::Environment);
        assert!(!globals.undefine(b"X", Origin::File));
        assert_eq!(
            globals.get(b"X").unwrap().origin(),
            Origin::EnvironmentOverride
        );
        assert_eq!(globals.get(b"X").unwrap().raw_value(), b"env");
        assert!(globals.undefine(b"X", Origin::Override));
        assert!(globals.get(b"X").is_none());
    }

    #[test]
    fn global_export_directive_replaces_policy_aliased_by_target_conditional() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"X", b"global", Assignment::Recursive);
        let mut scope = TargetScope::default();
        scope
            .define_with(
                &mut globals,
                b"X",
                b"ignored",
                Assignment::Conditional,
                Origin::File,
                false,
                Some(true),
                None,
                ExpansionContext::pure(),
            )
            .unwrap();
        assert_eq!(globals.export_policy(b"X"), Some(true));
        globals.set_export_policy(b"X", Some(false));
        assert_eq!(
            globals.with_target_scopes(&[&scope]).export_policy(b"X"),
            Some(false)
        );
    }

    fn prepare_pattern(
        globals: &VariableStore,
        name: &[u8],
        value: &[u8],
        assignment: Assignment,
    ) -> PatternVariable {
        PatternVariable::prepare_with(
            globals,
            name,
            value,
            assignment,
            Origin::File,
            false,
            None,
            Some(&source(5)),
            ExpansionContext::pure(),
        )
        .unwrap()
    }

    fn apply_pattern(
        scope: &mut TargetScope,
        globals: &mut VariableStore,
        variable: &PatternVariable,
    ) {
        scope
            .apply_pattern_with(globals, variable, ExpansionContext::pure())
            .unwrap();
    }

    #[test]
    fn pattern_simple_prepares_immediately_but_immediate_recursive_waits_for_activation() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"K", b"early", Assignment::Recursive);
        let simple = prepare_pattern(&globals, b"S", b"$(K)-$$X", Assignment::Simple);
        let deferred = prepare_pattern(&globals, b"D", b"$(K)-$$X", Assignment::ImmediateRecursive);
        define(&mut globals, b"K", b"late", Assignment::Recursive);
        let mut scope = TargetScope::default();
        apply_pattern(&mut scope, &mut globals, &simple);
        apply_pattern(&mut scope, &mut globals, &deferred);
        assert_eq!(
            globals
                .with_target_scopes(&[&scope])
                .expand(b"$(S)|$(D)|$(value D)")
                .unwrap(),
            b"early-$X|late-$X|late-$$X"
        );
    }

    #[test]
    fn pattern_append_uses_accumulated_pattern_values_and_final_globals() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"K", b"early", Assignment::Recursive);
        let simple = prepare_pattern(&globals, b"X", b"base-$(K)", Assignment::Simple);
        let local = prepare_pattern(&globals, b"N", b"pattern", Assignment::Recursive);
        let append = prepare_pattern(&globals, b"X", b"tail-$(K)-$(N)-$@", Assignment::Append);
        define(&mut globals, b"K", b"late", Assignment::Recursive);
        let mut scope = TargetScope::default();
        for declaration in [&simple, &local, &append] {
            apply_pattern(&mut scope, &mut globals, declaration);
        }
        let mut exact = TargetScope::default();
        scoped_define(
            &mut exact,
            &mut globals,
            b"K",
            b"exact",
            Assignment::Recursive,
        );
        let mut context = globals.with_target_scopes(&[&scope, &exact]);
        context
            .define_literal(b"@", b"target", Origin::Automatic)
            .unwrap();
        assert_eq!(
            context.expand(b"$(X)|$(flavor X)").unwrap(),
            b"base-early tail-late-pattern-|simple"
        );
    }

    #[test]
    fn pattern_conditionals_use_activation_globals_and_alias_metadata() {
        let mut globals = VariableStore::new();
        let mut prepared = prepare_pattern(&globals, b"X", b"pattern", Assignment::Conditional);
        prepared.private = true;
        define(&mut globals, b"X", b"late", Assignment::Recursive);
        globals.set_export_policy(b"X", Some(true));
        let mut parent = globals.with_target_scopes(&[]);
        let mut scope = TargetScope::default();
        assert!(
            scope
                .apply_pattern_with(&mut globals, &prepared, ExpansionContext::pure())
                .unwrap()
        );
        assert!(scope.get(b"X").is_none());
        assert!(globals.get(b"X").unwrap().is_private());
        assert_eq!(globals.export_policy(b"X"), None);
        parent.refresh_globals(&globals);
        assert_eq!(parent.expand(b"$(X)").unwrap(), b"");
        prepared.private = false;
        assert!(
            scope
                .apply_pattern_with(&mut globals, &prepared, ExpansionContext::pure())
                .unwrap()
        );
        parent.refresh_globals(&globals);
        assert_eq!(parent.expand(b"$(X)").unwrap(), b"late");
    }

    #[test]
    fn pattern_global_alias_marks_default_export_reset_and_explicit_policy_clears_it() {
        let mut globals = VariableStore::new();
        globals
            .define(b"X", b"env", Assignment::Recursive, Origin::Environment)
            .unwrap();
        define(&mut globals, b"X", b"file", Assignment::Recursive);
        assert!(!globals.get(b"X").unwrap().export_default_reset());
        let mut prepared = prepare_pattern(&globals, b"X", b"unused", Assignment::Conditional);
        let mut scope = TargetScope::default();
        assert!(
            scope
                .apply_pattern_with(&mut globals, &prepared, ExpansionContext::pure())
                .unwrap()
        );
        assert!(globals.get(b"X").unwrap().export_default_reset());
        assert_eq!(globals.export_policy(b"X"), None);
        for policy in [true, false] {
            prepared.export = Some(policy);
            assert!(
                scope
                    .apply_pattern_with(&mut globals, &prepared, ExpansionContext::pure())
                    .unwrap()
            );
            assert!(!globals.get(b"X").unwrap().export_default_reset());
            assert_eq!(globals.export_policy(b"X"), Some(policy));
        }
        globals.set_export_policy(b"X", None);
        assert!(globals.get(b"X").unwrap().export_default_reset());
        globals.set_export_policy(b"X", Some(true));
        assert!(!globals.get(b"X").unwrap().export_default_reset());
    }

    #[test]
    fn local_pattern_policy_reset_does_not_mark_global_export_reset() {
        let mut globals = VariableStore::new();
        globals
            .define(b"X", b"env", Assignment::Recursive, Origin::Environment)
            .unwrap();
        let prepared = prepare_pattern(&globals, b"X", b"pattern", Assignment::Recursive);
        let mut scope = TargetScope::default();
        apply_pattern(&mut scope, &mut globals, &prepared);
        assert!(!globals.get(b"X").unwrap().export_default_reset());
        assert!(!scope.get(b"X").unwrap().export_default_reset());
    }

    #[test]
    fn pattern_conditional_can_create_after_global_definition_removed() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"X", b"old", Assignment::Recursive);
        let prepared = prepare_pattern(&globals, b"X", b"pattern", Assignment::Conditional);
        globals.remove(b"X");
        let mut scope = TargetScope::default();
        apply_pattern(&mut scope, &mut globals, &prepared);
        assert_eq!(
            globals
                .with_target_scopes(&[&scope])
                .expand(b"$(X)")
                .unwrap(),
            b"pattern"
        );
    }

    #[test]
    fn pattern_cli_snapshot_keeps_original_operator_instead_of_cli_flavor() {
        for (assignment, expected) in [
            (Assignment::Recursive, b"cli-new|recursive".as_slice()),
            (Assignment::Simple, b"cli-$(K)|simple".as_slice()),
            (
                Assignment::ImmediateRecursive,
                b"cli-new|recursive".as_slice(),
            ),
            (Assignment::Conditional, b"later|recursive".as_slice()),
            (Assignment::Append, b"later cli-new|recursive".as_slice()),
        ] {
            let mut globals = VariableStore::new();
            globals
                .define(
                    b"X",
                    b"cli-$(K)",
                    Assignment::Recursive,
                    Origin::CommandLine,
                )
                .unwrap();
            let prepared = prepare_pattern(&globals, b"X", b"pattern", assignment);
            globals
                .define(b"X", b"later", Assignment::Recursive, Origin::Override)
                .unwrap();
            define(&mut globals, b"K", b"new", Assignment::Recursive);
            let mut scope = TargetScope::default();
            apply_pattern(&mut scope, &mut globals, &prepared);
            assert_eq!(
                globals
                    .with_target_scopes(&[&scope])
                    .expand(b"$(X)|$(flavor X)")
                    .unwrap(),
                expected
            );
        }
    }

    #[test]
    fn inherited_append_chain_honors_retained_marker_on_simple_pattern_binding() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"X", b"global", Assignment::Recursive);
        let first = prepare_pattern(&globals, b"X", b"first", Assignment::Append);
        let simple = prepare_pattern(&globals, b"X", b"simple-$$X", Assignment::Simple);
        let mut parent = TargetScope::default();
        apply_pattern(&mut parent, &mut globals, &first);
        let mut child = TargetScope::default();
        apply_pattern(&mut child, &mut globals, &first);
        apply_pattern(&mut child, &mut globals, &simple);
        let inherited = globals.with_target_scopes(&[&parent]);
        assert_eq!(
            inherited
                .with_target_scopes(&[&child])
                .expand(b"$(X)|$(flavor X)")
                .unwrap(),
            b"simple-$X|simple"
        );
        let mut exact = TargetScope::default();
        scoped_define(&mut exact, &mut globals, b"X", b"exact", Assignment::Append);
        assert_eq!(
            inherited
                .with_target_scopes(&[&child, &exact])
                .expand(b"$(X)|$(value X)")
                .unwrap(),
            b"global first simple-$X exact|exact"
        );
    }

    #[test]
    fn environment_append_restart_preserves_simple_pattern_inherited_prefixes() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"X", b"global", Assignment::Recursive);
        let first = prepare_pattern(&globals, b"X", b"first", Assignment::Append);
        let mut simple = prepare_pattern(&globals, b"X", b"simple", Assignment::Simple);
        simple.private = true;
        let mut parent = TargetScope::default();
        apply_pattern(&mut parent, &mut globals, &first);
        let mut child = TargetScope::default();
        apply_pattern(&mut child, &mut globals, &first);
        apply_pattern(&mut child, &mut globals, &simple);
        let context = globals
            .with_target_scopes(&[&parent])
            .with_target_scopes(&[&child]);
        assert_eq!(context.expand(b"$(X)").unwrap(), b"simple");
        assert_eq!(
            context
                .expand_environment_variable_with(b"X", ExpansionContext::pure())
                .unwrap(),
            b"global first simple"
        );
    }

    #[test]
    fn pattern_global_override_does_not_block_new_local_simple_definition() {
        let mut globals = VariableStore::new();
        globals
            .define(b"X", b"global", Assignment::Recursive, Origin::Override)
            .unwrap();
        let prepared = prepare_pattern(&globals, b"X", b"pattern-$$X", Assignment::Simple);
        let mut scope = TargetScope::default();
        apply_pattern(&mut scope, &mut globals, &prepared);
        assert_eq!(
            globals
                .with_target_scopes(&[&scope])
                .expand(b"$(X)|$(origin X)")
                .unwrap(),
            b"pattern-$X|file"
        );
    }

    #[test]
    fn pattern_declarations_accumulate_in_one_scope_and_reset_unspecified_export() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"X", b"global", Assignment::Recursive);
        let mut first = prepare_pattern(&globals, b"X", b"one", Assignment::Append);
        first.export = Some(true);
        let mut second = prepare_pattern(&globals, b"X", b"two", Assignment::Append);
        second.private = true;
        let mut scope = TargetScope::default();
        apply_pattern(&mut scope, &mut globals, &first);
        apply_pattern(&mut scope, &mut globals, &second);
        let context = globals.with_target_scopes(&[&scope]);
        assert_eq!(
            context.expand(b"$(X)|$(value X)").unwrap(),
            b"global one two|one two"
        );
        assert_eq!(scope.get(b"X").unwrap().export_policy(), None);
        assert_eq!(
            context.with_target_scopes(&[]).expand(b"$(X)").unwrap(),
            b"global"
        );
    }

    #[test]
    fn private_pattern_environment_selects_outer_value_and_expands_in_full_context() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"X", b"global-$(Z)", Assignment::Recursive);
        define(&mut globals, b"Y", b"$(X)", Assignment::Recursive);
        define(&mut globals, b"Z", b"globalz", Assignment::Recursive);
        let mut pattern_x = prepare_pattern(&globals, b"X", b"pattern", Assignment::Recursive);
        pattern_x.private = true;
        pattern_x.export = Some(true);
        let pattern_z = prepare_pattern(&globals, b"Z", b"targetz", Assignment::Recursive);
        let mut scope = TargetScope::default();
        apply_pattern(&mut scope, &mut globals, &pattern_x);
        apply_pattern(&mut scope, &mut globals, &pattern_z);
        let context = globals.with_target_scopes(&[&scope]);
        assert_eq!(context.expand(b"$(X)|$(Y)").unwrap(), b"pattern|pattern");
        assert_eq!(
            context.for_environment().get(b"X").unwrap().raw_value(),
            b"global-$(Z)"
        );
        assert_eq!(
            context
                .expand_environment_variable_with(b"X", ExpansionContext::pure())
                .unwrap(),
            b"global-targetz"
        );
        assert_eq!(
            context
                .expand_environment_variable_with(b"Y", ExpansionContext::pure())
                .unwrap(),
            b"pattern"
        );
    }

    #[test]
    fn exported_inherited_append_restarts_lookup_with_private_pattern_visible() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"X", b"global", Assignment::Recursive);
        let mut ancestor = TargetScope::default();
        scoped_define(
            &mut ancestor,
            &mut globals,
            b"X",
            b"ancestor",
            Assignment::Append,
        );
        let mut prepared = prepare_pattern(&globals, b"X", b"pattern", Assignment::Recursive);
        prepared.private = true;
        let mut pattern = TargetScope::default();
        apply_pattern(&mut pattern, &mut globals, &prepared);
        let context = globals
            .with_target_scopes(&[&ancestor])
            .with_target_scopes(&[&pattern]);
        assert_eq!(
            context.for_environment().get(b"X").unwrap().raw_value(),
            b"ancestor"
        );
        assert_eq!(
            context
                .expand_environment_variable_with(b"X", ExpansionContext::pure())
                .unwrap(),
            b"pattern"
        );
    }

    #[test]
    fn environment_policy_resolution_persists_on_shared_binding_but_not_value_copies() {
        for policy in [true, false] {
            let mut globals = VariableStore::new();
            define(&mut globals, b"X", b"global", Assignment::Recursive);
            globals.set_export_policy(b"X", Some(policy));
            let mut parent = TargetScope::default();
            scoped_define(
                &mut parent,
                &mut globals,
                b"X",
                b"parent",
                Assignment::Recursive,
            );
            let copied_binding = parent.get(b"X").unwrap().clone();
            let mut context = globals.with_target_scopes(&[&parent]);
            assert_eq!(parent.get(b"X").unwrap().export_policy(), None);
            assert_eq!(
                context.for_environment().resolve_export_policy(b"X"),
                Some(policy)
            );
            assert_eq!(parent.get(b"X").unwrap().export_policy(), Some(policy));
            assert_eq!(copied_binding.export_policy(), None);
            globals.set_private(b"X", true);
            context.refresh_globals(&globals);
            assert_eq!(
                context.for_environment().resolve_export_policy(b"X"),
                Some(policy)
            );
        }
    }

    #[test]
    fn environment_self_named_reference_can_resolve_distinct_private_pattern_binding() {
        let mut globals = VariableStore::new();
        define(&mut globals, b"X", b"outer-$(X)", Assignment::Recursive);
        let mut pattern = prepare_pattern(&globals, b"X", b"inner", Assignment::Recursive);
        pattern.private = true;
        let mut scope = TargetScope::default();
        apply_pattern(&mut scope, &mut globals, &pattern);
        let context = globals.with_target_scopes(&[&scope]);
        assert_eq!(
            context
                .expand_environment_variable_with(b"X", ExpansionContext::pure())
                .unwrap(),
            b"outer-inner"
        );
    }

    #[test]
    fn rebase_global_layer_preserves_explicit_scope_snapshots_and_empty_root_identity() {
        let mut globals = VariableStore::new();
        let mut scope = TargetScope::default();
        scoped_define(
            &mut scope,
            &mut globals,
            b"X",
            b"local",
            Assignment::Recursive,
        );
        let mut context = globals.with_target_scopes(&[&scope]);
        define(&mut globals, b"X", b"global", Assignment::Recursive);
        define(&mut globals, b"Y", b"new", Assignment::Recursive);
        context.refresh_globals(&globals);
        assert_eq!(context.expand(b"$(X)|$(Y)").unwrap(), b"local|new");
        globals.set_private(b"Y", true);
        context.refresh_globals(&globals);
        assert_eq!(context.expand(b"$(X)|$(Y)").unwrap(), b"local|");
    }

    #[test]
    fn clones_are_independent_and_expose_raw_metadata() {
        let mut store = VariableStore::new();
        define(&mut store, b"X", b"original", Assignment::Simple);
        let mut copied = store.clone();
        define(&mut copied, b"X", b"changed", Assignment::Recursive);
        assert_eq!(store.get(b"X").unwrap().raw_value(), b"original");
        assert_eq!(store.get(b"X").unwrap().flavor(), Flavor::Simple);
        assert_eq!(store.get(b"X").unwrap().origin(), Origin::File);
    }
}

#[cfg(test)]
mod environment_order_tests {
    use super::*;

    #[test]
    fn runtime_export_directive_changes_the_selected_scope_only() {
        let mut globals = VariableStore::new();
        globals
            .define_literal(b"C", b"global", Origin::File)
            .unwrap();
        globals.set_export_policy(b"C", Some(true));
        let mut target = TargetScope::default();
        target
            .define_with(
                &mut globals,
                b"C",
                b"local",
                Assignment::Recursive,
                Origin::File,
                false,
                Some(true),
                None,
                ExpansionContext::pure(),
            )
            .unwrap();
        let current = globals.with_target_scopes(&[&target]);
        assert!(current.apply_scoped_assignment_qualifiers(b"C", false, Some(false)));
        assert_eq!(current.resolve_export_policy(b"C"), Some(false));
        assert_eq!(globals.resolve_export_policy(b"C"), Some(true));
        assert!(!globals.apply_scoped_assignment_qualifiers(b"C", false, Some(false)));
        assert_eq!(globals.resolve_export_policy(b"C"), Some(true));
    }

    #[test]
    fn layout_reservations_do_not_define_or_resurrect_metadata() {
        let mut store = VariableStore::new();
        store.reserve_environment_layout(&[b"MFLAGS"], true);
        assert!(store.get(b"MFLAGS").is_none());
        assert_eq!(store.definitions().count(), 0);
        assert_eq!(store.environment_order(|_, _| false), [b"MFLAGS".to_vec()]);
        store.remove(b"MFLAGS");
        assert!(store.environment_order(|_, _| false).is_empty());
        store
            .define_literal(b"MFLAGS", b"user", Origin::File)
            .unwrap();
        store.set_export_policy(b"MFLAGS", Some(false));
        assert!(store.environment_order(|_, _| false).is_empty());
        assert_eq!(store.get(b"MFLAGS").unwrap().raw_value(), b"user");
    }
}

#[cfg(test)]
mod variable_names_tests {
    use super::*;

    #[test]
    fn membership_cache_isolated_across_copy_on_write_snapshots() {
        let mut original = VariableStore::new();
        original.enable_variable_names().unwrap();
        original.define_literal(b"A", b"one", Origin::File).unwrap();
        let before = original.expand(b"$(.VARIABLES)").unwrap();
        let mut changed = original.clone();
        changed.define_literal(b"B", b"two", Origin::File).unwrap();
        assert_eq!(original.expand(b"$(.VARIABLES)").unwrap(), before);
        let members = changed.expand(b"$(.VARIABLES)").unwrap();
        assert!(words(&members).any(|word| word == b"B"));
        changed
            .define(
                b".VARIABLES",
                b"custom",
                Assignment::Recursive,
                Origin::File,
            )
            .unwrap();
        assert_eq!(changed.expand(b"$(.VARIABLES)").unwrap(), b"custom");
        assert_eq!(original.expand(b"$(.VARIABLES)").unwrap(), before);
    }

    #[test]
    fn recursive_metadata_effects_repeat_until_membership_invalidates_raw_value() {
        let mut variables = VariableStore::new();
        variables.enable_variable_names().unwrap();
        variables.expand(b"$(.VARIABLES)").unwrap();
        variables
            .define(
                b".VARIABLES",
                b"$(info effect)value",
                Assignment::Recursive,
                Origin::File,
            )
            .unwrap();
        let mut emitted = Vec::new();
        let mut output = |event: Output<'_>| {
            if let Output::Info(bytes) = event {
                emitted.push(bytes.to_vec());
            }
        };
        for _ in 0..2 {
            assert_eq!(
                variables
                    .expand_mut_with(b"$(.VARIABLES)", ExpansionContext::new(None, &mut output))
                    .unwrap(),
                b"value"
            );
        }
        assert_eq!(emitted, [b"effect".to_vec(), b"effect".to_vec()]);
        variables.define_literal(b"NEW", b"", Origin::File).unwrap();
        assert!(words(&variables.expand(b"$(.VARIABLES)").unwrap()).any(|word| word == b"NEW"));
    }

    #[test]
    fn automatic_scope_names_are_excluded_from_global_metadata() {
        let mut globals = VariableStore::new();
        globals.enable_variable_names().unwrap();
        globals
            .define_literal(b"GLOBAL", b"", Origin::File)
            .unwrap();
        let mut scoped = globals.with_target_scopes(&[]);
        scoped
            .define_literal(b"LOCAL", b"", Origin::Automatic)
            .unwrap();
        let names = scoped.expand(b"$(.VARIABLES)").unwrap();
        assert!(words(&names).any(|word| word == b"GLOBAL"));
        assert!(!words(&names).any(|word| word == b"LOCAL"));
    }
}

#[cfg(test)]
mod runtime_metadata_scope_tests {
    use super::*;

    #[test]
    fn flag_presentation_and_expansion_follow_the_same_logical_declaration() {
        let mut globals = VariableStore::new();
        globals
            .define(b"MAKEFLAGS", b"outer", Assignment::Recursive, Origin::File)
            .unwrap();
        let mut target = TargetScope::for_target(b"all");
        target
            .define_with(
                &mut globals,
                b"MAKEFLAGS",
                b"tail",
                Assignment::Append,
                Origin::File,
                false,
                None,
                None,
                ExpansionContext::pure(),
            )
            .unwrap();
        let mut context = globals.with_target_scopes(&[&target]);
        for canonical in [b"normalized".as_slice(), b"normalized again"] {
            context
                .define_runtime_metadata(b"MAKEFLAGS", canonical, Origin::File)
                .unwrap();
            let binding = context.get(b"MAKEFLAGS").unwrap();
            assert!(context.database_outer_append(b"MAKEFLAGS", binding));
            assert!(binding.is_outer_append());
            assert_eq!(
                context.expand(b"$(MAKEFLAGS)").unwrap(),
                [b"outer ", canonical].concat()
            );
        }
        target
            .define_with(
                &mut globals,
                b"MAKEFLAGS",
                b"replacement",
                Assignment::Simple,
                Origin::File,
                false,
                None,
                None,
                ExpansionContext::pure(),
            )
            .unwrap();
        context.refresh_target_scope(&target);
        let binding = context.get(b"MAKEFLAGS").unwrap();
        assert!(!context.database_outer_append(b"MAKEFLAGS", binding));
        assert_eq!(binding.raw_value(), b"normalized again");
        assert_eq!(
            context.expand(b"$(MAKEFLAGS)").unwrap(),
            b"normalized again"
        );
    }

    #[test]
    fn inherited_flag_declarations_do_not_supply_a_childs_local_assignment_operator() {
        let mut globals = VariableStore::new();
        let mut target = TargetScope::for_target(b"parent");
        target
            .define_with(
                &mut globals,
                b"MAKEFLAGS",
                b"tail",
                Assignment::Append,
                Origin::File,
                false,
                None,
                None,
                ExpansionContext::pure(),
            )
            .unwrap();
        let parent = globals.with_target_scopes(&[&target]);
        let mut child = parent.with_target_scopes(&[]);
        child
            .define_runtime_metadata(b"MAKEFLAGS", b"normalized", Origin::File)
            .unwrap();
        let binding = child.get(b"MAKEFLAGS").unwrap();
        assert!(!child.database_outer_append(b"MAKEFLAGS", binding));
        assert!(target.get(b"MAKEFLAGS").unwrap().is_outer_append());
    }

    #[test]
    fn rejected_weak_metadata_definition_still_queries_its_file_table() {
        for (name, retained_origin, attempted_origin) in [
            (b"MFLAGS".as_slice(), Origin::File, Origin::Environment),
            (b"MAKEFLAGS".as_slice(), Origin::Override, Origin::File),
        ] {
            let mut globals = VariableStore::new();
            globals.enable_database_history(crate::database::TableHistory::new(
                crate::database::HashKind::Variable,
                1024,
            ));
            let mut target = TargetScope::default();
            target
                .define_with(
                    &mut globals,
                    name,
                    b"retained",
                    Assignment::Recursive,
                    retained_origin,
                    false,
                    None,
                    None,
                    ExpansionContext::pure(),
                )
                .unwrap();
            let mut context = globals.with_target_scopes(&[&target]);
            let before_file = context.database_stats().unwrap();
            let before_global = globals.database_stats().unwrap();
            context
                .define_runtime_metadata(name, b"discarded", attempted_origin)
                .unwrap();
            let retained = context.get(name).unwrap();
            assert_eq!(retained.raw_value(), b"retained");
            assert_eq!(retained.origin(), retained_origin);
            let after_file = context.database_stats().unwrap();
            assert_eq!(after_file.lookups, before_file.lookups + 1);
            assert_eq!(after_file.filled, before_file.filled);
            assert_eq!(globals.database_stats().unwrap(), before_global);
        }
    }

    #[test]
    fn explicit_file_and_automatic_storage_share_one_history_without_flattening_patterns() {
        let mut globals = VariableStore::new();
        globals.enable_database_history(crate::database::TableHistory::new(
            crate::database::HashKind::Variable,
            1024,
        ));
        globals
            .define_literal(b"GLOBAL", b"root", Origin::File)
            .unwrap();
        let mut target = TargetScope::default();
        target
            .define_with(
                &mut globals,
                b"DB_TARGET",
                b"scope",
                Assignment::Recursive,
                Origin::File,
                false,
                None,
                None,
                ExpansionContext::pure(),
            )
            .unwrap();
        let mut pattern = TargetScope {
            pattern: true,
            ..TargetScope::default()
        };
        pattern
            .define_with(
                &mut globals,
                b"PATTERN",
                b"pattern",
                Assignment::Recursive,
                Origin::File,
                false,
                None,
                None,
                ExpansionContext::pure(),
            )
            .unwrap();
        let mut context = globals.with_target_scopes(&[&pattern, &target]);
        context
            .define_literal(b"@", b"all", Origin::Automatic)
            .unwrap();
        assert_eq!(context.database_stats().unwrap().filled, 2);
        assert_eq!(target.database_stats().unwrap().filled, 2);
        let before_file = context.database_stats().unwrap();
        let before_pattern = pattern.database_stats().unwrap();
        let before_global = globals.database_stats().unwrap();
        assert_eq!(
            context
                .expand(b"$(DB_TARGET)|$@|$(PATTERN)|$(GLOBAL)")
                .unwrap(),
            b"scope|all|pattern|root"
        );
        assert_eq!(
            context.database_stats().unwrap().lookups - before_file.lookups,
            4
        );
        assert_eq!(
            pattern.database_stats().unwrap().lookups - before_pattern.lookups,
            2
        );
        assert_eq!(
            globals.database_stats().unwrap().lookups - before_global.lookups,
            1
        );
        let before_view = context.database_stats();
        let definitions = context.database_file_definitions();
        assert_eq!(definitions.len(), 2);
        assert!(
            definitions
                .iter()
                .any(|(name, value)| *name == b"DB_TARGET" && value.raw_value() == b"scope")
        );
        assert!(
            definitions
                .iter()
                .any(|(name, value)| *name == b"@" && value.raw_value() == b"all")
        );
        assert_eq!(context.database_stats(), before_view);
    }

    #[test]
    fn double_colon_branch_locals_are_independent_and_head_is_not_an_ancestor() {
        let mut globals = VariableStore::new();
        globals.enable_database_history(crate::database::TableHistory::new(
            crate::database::HashKind::Variable,
            1024,
        ));
        globals
            .define_literal(b"GLOBAL", b"root", Origin::File)
            .unwrap();
        let mut head = globals.with_target_scopes(&[]);
        head.define_literal(b"@", b"first", Origin::Automatic)
            .unwrap();
        head.define_literal(b"PRIVATE", b"visible", Origin::File)
            .unwrap();
        head.set_private(b"PRIVATE", true);
        let mut branch = head.fresh_double_colon_scope(1);
        branch
            .define_literal(b"@", b"second", Origin::Automatic)
            .unwrap();
        assert_eq!(
            branch.expand(b"$@|$(PRIVATE)|$(GLOBAL)").unwrap(),
            b"second|visible|root"
        );
        assert_eq!(head.expand(b"$@").unwrap(), b"first");
        assert_eq!(head.database_stats().unwrap().filled, 2);
        assert_eq!(branch.database_stats().unwrap().filled, 1);
        assert!(branch.with_target_scopes(&[]).get(b"PRIVATE").is_none());
    }

    #[test]
    fn retained_metadata_does_not_leak_secondary_automatic_variables() {
        let globals = VariableStore::new();
        let mut base = globals.with_target_scopes(&[]);
        let mut secondary = base.clone();
        secondary.update_mflags(b"k", false).unwrap();
        secondary
            .define_literal(b"MAKEFLAGS", b"k", Origin::Environment)
            .unwrap();
        secondary
            .define_literal(b"@", b"parent", Origin::Automatic)
            .unwrap();
        secondary
            .define_literal(b".SHELLSTATUS", b"7", Origin::Override)
            .unwrap();
        base.retain_runtime_metadata(&secondary, true);
        assert_eq!(
            base.expand(b"$(MAKEFLAGS)|$(MFLAGS)|$(.SHELLSTATUS)|$@")
                .unwrap(),
            b"k|-k|7|"
        );
        assert!(globals.get(b"MAKEFLAGS").is_none());
        assert!(base.get(b"@").is_none());
        assert_eq!(secondary.expand(b"$@").unwrap(), b"parent");
    }

    #[test]
    fn normalization_preserves_this_files_value_and_shadows_ancestors() {
        let mut globals = VariableStore::new();
        globals
            .define_literal(b"MFLAGS", b"global", Origin::Override)
            .unwrap();
        let mut target = TargetScope::default();
        target
            .define_with(
                &mut globals,
                b"MFLAGS",
                b"target",
                Assignment::Recursive,
                Origin::File,
                false,
                None,
                None,
                ExpansionContext::pure(),
            )
            .unwrap();
        let mut parent = globals.with_target_scopes(&[&target]);
        parent.update_mflags(b"s", false).unwrap();
        assert_eq!(
            parent.expand(b"$(origin MFLAGS)|$(MFLAGS)").unwrap(),
            b"file|target"
        );
        let mut child = parent.with_target_scopes(&[]);
        child.update_mflags(b"k", false).unwrap();
        assert_eq!(
            child.expand(b"$(origin MFLAGS)|$(MFLAGS)").unwrap(),
            b"environment|-k"
        );
        assert_eq!(
            parent.expand(b"$(origin MFLAGS)|$(MFLAGS)").unwrap(),
            b"file|target"
        );
        assert_eq!(
            globals.expand(b"$(origin MFLAGS)|$(MFLAGS)").unwrap(),
            b"override|global"
        );
    }
}

fn warn_missing(
    context: &mut ExpansionContext<'_>,
    binding_context: &Option<Option<Arc<Location>>>,
    name: &[u8],
) -> Result<(), ExpandError> {
    if matches!(
        name,
        b"MAKECMDGOALS"
            | b"MAKE_RESTARTS"
            | b"MAKE_TERMOUT"
            | b"MAKE_TERMERR"
            | b"MAKEOVERRIDES"
            | b".DEFAULT"
            | b"-*-command-variables-*-"
            | EVAL_FLAGS_NAME
            | b"VPATH"
            | b"GPATH"
    ) {
        return Ok(());
    }
    if !context.emit(Output::SystemWarning {
        location: context.location.or(binding_context
            .as_ref()
            .and_then(|location| location.as_deref())),
        message: crate::messages::WarningMessage::UndefinedVariable(name),
    }) {
        return Err(ExpandError::Unsupported(
            b"--warn-undefined-variables".to_vec(),
        ));
    }
    Ok(())
}
