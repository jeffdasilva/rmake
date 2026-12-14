// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright 2026 Jeff DaSilva

//! Runtime switch interpretation and jobserver configuration after reading.
//! Switch values remain distinct from the pool's execution capacity.
use super::*;
use rmake_core::diagnostic::MakeflagsDecodeError;
use rmake_core::variables::{EVAL_FLAGS_NAME, EVAL_FLAGS_REFERENCE};

const PUBLIC_COMMAND_OVERRIDES_REFERENCE: &[u8] = b" -- $(MAKEOVERRIDES)";

pub(super) struct State {
    options: std::rc::Rc<RefCell<Options>>,
    dirty: Cell<bool>,
    remaking: Cell<bool>,
    pub(super) silent_from_rule: Cell<bool>,
    pub(super) warn_undefined: Cell<bool>,
    output: crate::output::Controller,
    includes: std::rc::Rc<RefCell<IncludeSearch>>,
}

pub(super) struct Receiver<'a>(&'a State);

impl rmake_core::diagnostic::MakeflagsReceiver for Receiver<'_> {
    fn decode(
        &mut self,
        request: rmake_core::diagnostic::MakeflagsRequest<'_>,
    ) -> Result<rmake_core::diagnostic::MakeflagsResult, Vec<u8>> {
        self.0
            .assigned(request)
            .map_err(MakeflagsDecodeError::into_bytes)
    }

    fn decode_with_error_kind(
        &mut self,
        request: rmake_core::diagnostic::MakeflagsRequest<'_>,
    ) -> Result<rmake_core::diagnostic::MakeflagsResult, MakeflagsDecodeError> {
        self.0.assigned(request)
    }

    fn begin(
        &mut self,
        request: rmake_core::diagnostic::MakeflagsRequest<'_>,
        passive: bool,
    ) -> Result<Option<Box<dyn rmake_core::diagnostic::FlagDecoder>>, Vec<u8>> {
        self.0.begin_flag_decoder(request, passive)
    }
    fn sync_decoded_flags(&mut self) {
        let options = self.0.options.borrow();
        self.0.warn_undefined.set(options.warn_undefined);
        self.0.output.set_debug_mask(options.debug_mask);
        self.0
            .output
            .set_directory_policy(options.directory_choice, options.silent);
        self.0.output.set_database_requested(options.print_database);
        self.0.dirty.set(true);
    }

    fn complete_live_flags(&mut self) -> Result<(), Vec<u8>> {
        // Completed live decoding restores silence from the option state.
        self.0.silent_from_rule.set(false);
        let Some(authentication) = self.0.options.borrow().sync_mutex.clone() else {
            return Ok(());
        };
        self.0
            .output
            .decode_mutex(&authentication)
            .map_err(|error| crate::usage::sync_mutex_open(&authentication, &error))
    }

    fn report_flag_notice(&mut self, notice: rmake_core::diagnostic::FlagNotice) {
        use rmake_core::diagnostic::FlagNotice;
        let message = match notice {
            FlagNotice::EmptyOption(name) => crate::usage::empty(name),
            FlagNotice::InvalidJobs => crate::usage::jobs(),
        };
        self.0.output.write_option_notice(&message);
    }

    fn set_warning_policy(&mut self, enabled: bool) {
        self.0.publish_warning_policy(enabled);
    }
}

impl State {
    pub(super) fn receiver(&self) -> Receiver<'_> {
        Receiver(self)
    }
    pub(super) fn new(
        options: &Options,
        output: crate::output::Controller,
        includes: std::rc::Rc<RefCell<IncludeSearch>>,
    ) -> Self {
        Self {
            options: std::rc::Rc::new(RefCell::new(options.clone())),
            dirty: Cell::new(false),
            remaking: Cell::new(false),
            silent_from_rule: Cell::new(false),
            warn_undefined: Cell::new(options.warn_undefined),
            output,
            includes,
        }
    }
    pub(super) fn refresh(&self, options: &Options) {
        self.output
            .set_directory_policy(options.directory_choice, options.silent);
        self.output.set_database_requested(options.print_database);
        // This is a passive policy snapshot. A signal-only effective debug
        // level is not a serialized request and must survive this copy.
        self.warn_undefined.set(options.warn_undefined);
        self.options.replace(options.clone());
        self.dirty.set(false);
    }
    pub(super) fn publish_stdin(&self, options: &Options, index: usize) {
        // Publication changes an invocation input, not the live switch policy.
        // A later --eval/MAKEFLAGS reset must retain the copied source path.
        let mut retained = self.options.borrow_mut();
        retained.files[index].clone_from(&options.files[index]);
        retained.temp_stdin_file = options.temp_stdin_file;
    }

    pub(super) fn set_makefile_modes(&self, modes: MakefileModes) {
        // Live decoding starts from the mode of this visit. In particular,
        // an unrelated assignment must not restore masked startup modes.
        modes.apply(&mut self.options.borrow_mut());
    }

    fn publish_warning_policy(&self, enabled: bool) {
        self.options.borrow_mut().warn_undefined = enabled;
        self.warn_undefined.set(enabled);
        self.dirty.set(true);
    }

    /// A temporary warning change participates in live decoding. Publish
    /// options only if the expansion itself changed them.
    pub(super) fn replace_scoped_warning_policy(&self, enabled: bool) -> bool {
        let previous = self.warn_undefined.replace(enabled);
        if previous != enabled {
            self.options.borrow_mut().warn_undefined = enabled;
        }
        previous
    }

    pub(super) fn take(&self) -> Option<Options> {
        if !self.dirty.get() {
            return None;
        }
        self.dirty.set(false);
        Some(self.options.borrow().clone())
    }
    fn begin_flag_decoder(
        &self,
        request: rmake_core::diagnostic::MakeflagsRequest<'_>,
        passive: bool,
    ) -> Result<Option<Box<dyn rmake_core::diagnostic::FlagDecoder>>, Vec<u8>> {
        let prepared = {
            let mut options = self.options.borrow_mut();
            options.debug_mask = self.output.debug_mask();
            options
                .owned_flag_decoder(request.value)
                .map_err(String::into_bytes)?
        };
        let Some(mut decoder) = prepared else {
            return Ok(None);
        };
        let mut options = self.options.borrow_mut();
        let invocation = InvocationInputs::take(&mut options);
        let initial = std::mem::take(&mut decoder.options);
        *options = initial;
        drop(options);
        self.dirty.set(true);
        Ok(Some(Box::new(OwnedFlagDecoder {
            decoder,
            options: self.options.clone(),
            includes: self.includes.clone(),
            output: self.output.clone(),
            invocation: Some(invocation),
            active: false,
            pending: None,
            origin: request.origin,
            passive,
            file_jobs: None,
            remaking: self.remaking.get(),
        })))
    }

    pub(super) fn assigned(
        &self,
        request: rmake_core::diagnostic::MakeflagsRequest<'_>,
    ) -> Result<rmake_core::diagnostic::MakeflagsResult, MakeflagsDecodeError> {
        let mut current = self.options.borrow_mut();
        current.debug_mask = self.output.debug_mask();
        let (mut updated, _, warning_positions) = current
            .assigned_flags_with_positions(&[request.value.to_vec()], request.origin)
            .map_err(MakeflagsDecodeError::Other)?;
        let notices = std::mem::take(&mut updated.flag_notices);
        let assignments: Vec<_> = std::mem::take(&mut updated.assignments)
            .into_iter()
            .zip(std::mem::take(&mut updated.assignment_context))
            .map(|(argument, (position, environment_override))| {
                rmake_core::diagnostic::FlagAssignment {
                    argument,
                    environment_override,
                    position,
                }
            })
            .collect();
        updated.reset_jobserver = current.reset_jobserver;
        let mode = updated
            .output_sync
            .as_deref()
            .map_or(Some(crate::output::Mode::None), crate::output::Mode::parse);
        if mode.is_none() && assignments.is_empty() && notices.is_empty() {
            // This source completed flag decoding before mode validation.
            // With no replay, publish its warning switch before returning.
            if !warning_positions.is_empty() && current.warn_undefined != updated.warn_undefined {
                drop(current);
                self.publish_warning_policy(updated.warn_undefined);
            }
            return Err(MakeflagsDecodeError::InvalidOutputSync(
                crate::usage::output_sync_mode(updated.output_sync.as_deref().unwrap_or_default()),
            ));
        }
        // GNU validates output synchronization after payload definitions. The
        // core refreshes this receiver when they finish, so an invalid pending
        // selection must not skip their effects or construct a new search yet.
        let effectful_search = updated
            .include_directories
            .iter()
            .any(|name| name.as_os_str().as_bytes().starts_with(b"~"));
        if let Some(mode) = mode {
            self.output.set_mode(mode);
        }
        let result = rmake_core::diagnostic::MakeflagsResult {
            eval_reference: !updated.evals.is_empty(),
            // Finalization selects current flags after nested metadata effects.
            // Avoid allocating a string that this owned callback replaces.
            value: Vec::new(),
            origin: origin(updated.environment_override),
            environment_override: updated.environment_override,
            include_dirs: Vec::new(),
            prepare_includes: mode.map(|_| {
                Box::new(SearchPreparation::new(
                    self.options.clone(),
                    self.includes.clone(),
                    self.remaking.get(),
                    effectful_search,
                )) as Box<dyn rmake_core::diagnostic::IncludePreparation>
            }),
            publish_includes: None,
            assignments,
            warning_positions,
            notices,
            warning_entry: current.warn_undefined,
            next_argument: updated.flag_word_count,
        };
        drop(current);
        self.output.set_debug_mask(updated.debug_mask);
        self.warn_undefined.set(updated.warn_undefined);
        self.output
            .set_directory_policy(updated.directory_choice, updated.silent);
        self.output.set_database_requested(updated.print_database);
        // These invocation inputs survive a live reset unchanged. Move them
        // only after fallible decoding and search preparation have succeeded.
        // No evaluator callback runs while this exclusive borrow is held.
        let mut previous = self.options.borrow_mut();
        updated.files = std::mem::take(&mut previous.files);
        updated.temp_stdin_file = previous.temp_stdin_file;
        updated.directories = std::mem::take(&mut previous.directories);
        updated.goals = std::mem::take(&mut previous.goals);
        updated.assignments = std::mem::take(&mut previous.assignments);
        updated.assignment_context = std::mem::take(&mut previous.assignment_context);
        updated.assignment_warnings = std::mem::take(&mut previous.assignment_warnings);
        *previous = updated;
        self.dirty.set(true);
        Ok(result)
    }
}

/// Invocation operands live outside the suspended stream and are restored once.
#[derive(Default)]
struct InvocationInputs {
    temp_stdin_file: Option<usize>,
    files: Vec<std::path::PathBuf>,
    directories: Vec<std::path::PathBuf>,
    old_files: Vec<std::path::PathBuf>,
    new_files: Vec<std::path::PathBuf>,
    goals: Vec<Vec<u8>>,
    assignments: Vec<Vec<u8>>,
    assignment_context: Vec<(usize, bool)>,
    assignment_warnings: Vec<bool>,
}
impl InvocationInputs {
    fn take(options: &mut Options) -> Self {
        Self {
            temp_stdin_file: options.temp_stdin_file,
            files: std::mem::take(&mut options.files),
            directories: std::mem::take(&mut options.directories),
            old_files: std::mem::take(&mut options.old_files),
            new_files: std::mem::take(&mut options.new_files),
            goals: std::mem::take(&mut options.goals),
            assignments: std::mem::take(&mut options.assignments),
            assignment_context: std::mem::take(&mut options.assignment_context),
            assignment_warnings: std::mem::take(&mut options.assignment_warnings),
        }
    }
    fn restore(self, options: &mut Options) {
        options.files = self.files;
        options.temp_stdin_file = self.temp_stdin_file;
        options.directories = self.directories;
        options.old_files = self.old_files;
        options.new_files = self.new_files;
        options.goals = self.goals;
        options.assignments = self.assignments;
        options.assignment_context = self.assignment_context;
        options.assignment_warnings = self.assignment_warnings;
    }
}

/// The stored operand list remains live during callbacks. Each step owns its
/// name; no RefCell borrow or pointer into the list survives an interpreter call.
struct SearchPreparation {
    options: std::rc::Rc<RefCell<Options>>,
    includes: std::rc::Rc<RefCell<IncludeSearch>>,
    remaking: bool,
    effectful: bool,
    cursor: usize,
    reset: bool,
    builder: crate::makefiles::IncludeSearchBuilder,
}

impl SearchPreparation {
    fn new(
        options: std::rc::Rc<RefCell<Options>>,
        includes: std::rc::Rc<RefCell<IncludeSearch>>,
        remaking: bool,
        effectful: bool,
    ) -> Self {
        Self {
            options,
            includes,
            remaking,
            effectful,
            cursor: 0,
            reset: false,
            builder: Default::default(),
        }
    }
}

impl rmake_core::diagnostic::IncludePreparation for SearchPreparation {
    fn record_directory_history(&mut self, history: &rmake_core::database::History) -> bool {
        self.builder = crate::makefiles::IncludeSearchBuilder::with_history(Some(history));
        true
    }

    fn next(&mut self) -> Option<Vec<u8>> {
        if !self.effectful {
            return None;
        }
        let value = self
            .options
            .borrow()
            .include_directories
            .get(self.cursor)?
            .as_os_str()
            .as_bytes()
            .to_vec();
        self.cursor += 1;
        self.reset = value == b"-";
        Some(value)
    }
    fn directory(&mut self, value: Vec<u8>) {
        if self.reset {
            self.builder.push(b"-");
        } else {
            self.builder.push_resolved(&value);
        }
    }
    fn finish(mut self: Box<Self>) -> rmake_core::diagnostic::PreparedIncludes {
        if !self.effectful {
            // Literal operands do not need to pass through the evaluator.
            for value in &self.options.borrow().include_directories {
                self.builder.push(value.as_os_str().as_bytes());
            }
        }
        let search = self.builder.finish();
        let directories = search.directories().map(<[u8]>::to_vec).collect();
        let options = self.options;
        let includes = self.includes;
        let remaking = self.remaking;
        rmake_core::diagnostic::PreparedIncludes {
            directories,
            publish: Box::new(move || {
                includes.replace(search);
                let options = options.borrow();
                rmake_core::diagnostic::MakeflagsMetadata {
                    eval_reference: !options.evals.is_empty(),
                    value: options.recursive_flags_for_phase(true, remaking),
                    origin: origin(options.environment_override),
                    environment_override: options.environment_override,
                }
            }),
        }
    }
}

struct OwnedFlagDecoder {
    decoder: crate::cli::Decoder,
    options: std::rc::Rc<RefCell<Options>>,
    includes: std::rc::Rc<RefCell<IncludeSearch>>,
    output: crate::output::Controller,
    invocation: Option<InvocationInputs>,
    active: bool,
    pending: Option<crate::cli::Argument>,
    origin: Origin,
    passive: bool,
    file_jobs: Option<usize>,
    remaking: bool,
}

impl rmake_core::diagnostic::FlagDecoder for OwnedFlagDecoder {
    fn terminal(&self) -> usize {
        self.decoder.terminal()
    }
    fn requested_jobs(&self) -> Option<usize> {
        self.file_jobs
            .filter(|_| self.options.borrow().command_jobs.is_none())
    }
    fn next(&mut self, cursor: usize) -> Result<Option<rmake_core::diagnostic::FlagStep>, Vec<u8>> {
        use crate::cli::Argument;
        use rmake_core::diagnostic::{FlagAction, FlagStep};
        self.active = true;
        self.decoder.options = std::mem::take(&mut *self.options.borrow_mut());
        let options = &mut self.decoder.options;
        let silent = (options.silent, options.silent_origin.take());
        let keep = (options.keep_going, options.keep_going_origin.take());
        let directory = (options.directory_choice, options.directory_origin.take());
        self.decoder.cursor = cursor.saturating_sub(1);
        let mut next = self
            .decoder
            .advance::<false>()
            .map_err(String::into_bytes)?;
        let options = &mut self.decoder.options;
        if options.silent_origin.is_some()
            && (self.origin == Origin::CommandLine || silent.1.is_none_or(|old| self.origin >= old))
        {
            options.silent_origin = Some(self.origin);
        } else {
            options.silent = silent.0;
            options.silent_origin = silent.1;
        }
        if options.keep_going_origin.is_some()
            && (self.origin == Origin::CommandLine || keep.1.is_none_or(|old| self.origin >= old))
        {
            options.keep_going_origin = Some(self.origin);
        } else {
            options.keep_going = keep.0;
            options.keep_going_origin = keep.1;
        }
        if options.directory_origin.is_some()
            && (self.origin == Origin::CommandLine
                || directory.1.is_none_or(|old| self.origin >= old))
        {
            options.directory_origin = Some(self.origin);
        } else {
            options.directory_choice = directory.0;
            options.directory_origin = directory.1;
        }
        if self.decoder.jobs_changed {
            self.file_jobs = options.jobs;
        }
        let notice = next
            .as_ref()
            .and_then(|step| step.usage.iter().find_map(crate::cli::UsageIssue::notice));
        let action = match next.as_mut().and_then(|step| step.argument.take()) {
            Some(Argument::Definition(index)) => {
                FlagAction::Definition(options.assignments[index].clone())
            }
            Some(argument @ Argument::Include(_)) => {
                let path = options
                    .include_directories
                    .pop()
                    .expect("just decoded operand");
                options.include_assignment_positions.pop();
                if options
                    .include_directories
                    .iter()
                    .any(|stored| stored.as_os_str().as_bytes() == path.as_os_str().as_bytes())
                {
                    FlagAction::Policy
                } else {
                    self.pending = Some(argument);
                    FlagAction::Filename(path.into_os_string().into_vec())
                }
            }
            // GNU ignores invocation-only switches in runtime sources. Their
            // operands must not expand HOME, change directories or open files.
            _ => FlagAction::Policy,
        };
        let environment_override = options.environment_override;
        let following_definition =
            matches!(&action, FlagAction::Definition(_)) && self.decoder.following_definition();
        *self.options.borrow_mut() = std::mem::take(&mut self.decoder.options);
        self.active = false;
        Ok(next.map(|step| FlagStep {
            position: step.position,
            environment_override,
            following_definition,
            action,
            notice,
        }))
    }
    fn filename(&mut self, value: Vec<u8>) -> Result<(), Vec<u8>> {
        let mut options = self.options.borrow_mut();
        match self.pending.take().expect("suspended filename") {
            crate::cli::Argument::Include(_) => {
                options
                    .include_directories
                    .push(std::ffi::OsString::from_vec(value).into());
                let count = options.assignments.len();
                options.include_assignment_positions.push(count);
            }
            _ => unreachable!(),
        }
        Ok(())
    }
    fn finish(mut self: Box<Self>) -> Result<rmake_core::diagnostic::MakeflagsResult, Vec<u8>> {
        let terminal = self.decoder.terminal();
        let options = self.options.clone();
        let includes = self.includes.clone();
        let output = self.output.clone();
        let passive = self.passive;
        let remaking = self.remaking;
        let invocation = self.invocation.take().expect("owned invocation");
        let mut current = options.borrow_mut();
        invocation.restore(&mut current);
        current.flag_word_count = terminal;
        if passive && let Some(jobs) = current.command_jobs {
            current.jobs = Some(jobs);
        }
        current.debug_mask = output.debug_mask();
        current.decode_debug()?;
        let mode = current
            .output_sync
            .as_deref()
            .map_or(Some(crate::output::Mode::None), crate::output::Mode::parse)
            .ok_or_else(|| {
                crate::usage::output_sync_mode(current.output_sync.as_deref().unwrap_or_default())
            })?;
        let mut result = rmake_core::diagnostic::MakeflagsResult {
            eval_reference: !current.evals.is_empty(),
            value: current.recursive_flags_for_phase(true, remaking),
            origin: origin(current.environment_override),
            environment_override: current.environment_override,
            include_dirs: Vec::new(),
            prepare_includes: None,
            publish_includes: None,
            assignments: Vec::new(),
            warning_positions: Vec::new(),
            notices: Vec::new(),
            warning_entry: current.warn_undefined,
            next_argument: current.flag_word_count,
        };
        if !passive {
            output.set_mode(mode);
            let effectful_search = current
                .include_directories
                .iter()
                .any(|name| name.as_os_str().as_bytes().starts_with(b"~"));
            result.prepare_includes = Some(Box::new(SearchPreparation::new(
                options.clone(),
                includes,
                remaking,
                effectful_search,
            )));
        }
        Ok(result)
    }
}

impl Drop for OwnedFlagDecoder {
    fn drop(&mut self) {
        // Restore invocation ownership on errors and cancellation as well as
        // success. Previously completed option/variable effects remain live.
        if self.active {
            *self.options.borrow_mut() = std::mem::take(&mut self.decoder.options);
        }
        if let Some(invocation) = self.invocation.take() {
            invocation.restore(&mut self.options.borrow_mut());
        }
    }
}

fn nonempty_flag_source(value: &[u8]) -> bool {
    value
        .iter()
        .any(|byte| !matches!(byte, b' ' | b'\t'..=b'\r'))
}

pub(super) fn origin(environment_override: bool) -> Origin {
    if environment_override {
        Origin::EnvironmentOverride
    } else {
        Origin::File
    }
}

impl Engine {
    pub(super) fn setup_jobserver(&mut self, create: bool) -> Result<(), Diagnostic> {
        if create {
            if let Some(options) = self.flag_state.take() {
                self.options = options;
            }
            if let Some(jobs) = self.options.command_jobs {
                self.options.jobs = Some(jobs);
            }
        }
        if create && self.options.jobserver_auth.is_some() {
            // Startup alone validates the transport. The post-read value is
            // published to children, and enables unbounded work if no pool
            // was adopted at startup.
            self.unbounded_auth_jobs = self.jobserver.is_none();
            self.options.inherited_jobs = false;
            return Ok(());
        }
        if self.options.reset_jobserver
            && self
                .initial_plan
                .as_ref()
                .is_none_or(|plan| plan.startup_restarts == 0)
        {
            let jobs = self
                .options
                .jobs
                .filter(|jobs| *jobs != usize::MAX)
                .unwrap_or(0);
            let message = rmake_linux::messages::render_format(
                c"warning: -j%d forced in submake: resetting jobserver mode.",
                &[rmake_core::messages::Argument::Signed(jobs as i64)],
            )
            .unwrap_or_else(|_| {
                format!("warning: -j{jobs} forced in submake: resetting jobserver mode.")
                    .into_bytes()
            });
            emit_output(
                &self.output,
                &self.program,
                Output::Warning {
                    location: None,
                    message: &message,
                },
            );
        }
        self.jobserver = if let Some(auth) = &self.options.jobserver_auth {
            use rmake_core::messages::Argument;
            use rmake_linux::{filesystem, jobserver::JoinError, messages};
            match Jobserver::join(auth) {
                Ok(server) => Some(server),
                Err(error) => {
                    let detail = match error {
                        JoinError::Malformed => Some(
                            messages::render_format(
                                c"invalid --jobserver-auth string '%s'",
                                &[Argument::Bytes(auth)],
                            )
                            .unwrap_or_else(|_| {
                                [b"invalid --jobserver-auth string '".as_slice(), auth, b"'"]
                                    .concat()
                            }),
                        ),
                        JoinError::Unavailable(error) => auth.strip_prefix(b"fifo:").map(|path| {
                            let detail = filesystem::source_error_detail(&error);
                            messages::render_format(
                                c"cannot open jobserver %s: %s",
                                &[Argument::Bytes(path), Argument::Bytes(&detail)],
                            )
                            .unwrap_or_else(|_| {
                                [b"cannot open jobserver ".as_slice(), path, b": ", &detail]
                                    .concat()
                            })
                        }),
                    };
                    if let Some(message) = &detail {
                        emit_output(
                            &self.output,
                            &self.program,
                            Output::Warning {
                                location: None,
                                message,
                            },
                        );
                    }
                    let key =
                        c"warning: jobserver unavailable: using -j1.  Add '+' to parent make rule.";
                    let message =
                        messages::lookup_static(key).unwrap_or_else(|_| key.to_bytes().to_vec());
                    emit_output(
                        &self.output,
                        &self.program,
                        Output::Warning {
                            location: None,
                            message: &message,
                        },
                    );
                    self.options.jobs = Some(1);
                    self.options.jobserver_auth = None;
                    None
                }
            }
        } else if let Some(jobs) = self
            .options
            .jobs
            .filter(|jobs| create && *jobs > 1 && *jobs != usize::MAX)
        {
            let style = self.options.jobserver_style.as_deref();
            let pipe = match style {
                Some(b"pipe") => true,
                None | Some(b"fifo") => false,
                Some(style) => return Err(Diagnostic::from(crate::usage::jobserver_style(style))),
            };
            let server = match Jobserver::create(jobs, pipe) {
                Err(rmake_linux::jobserver::CreationError {
                    fifo_creation_path: Some(path),
                    error,
                    ..
                }) => {
                    let detail = rmake_linux::filesystem::source_error_detail(&error);
                    let message = crate::messages::system(Message::OsError {
                        action: b"jobserver mkfifo: ",
                        path: &path,
                        detail: &detail,
                    });
                    emit_output(
                        &self.output,
                        &self.program,
                        Output::Warning {
                            location: None,
                            message: &message,
                        },
                    );
                    if let Some(style) = style {
                        return Err(Diagnostic::from(crate::usage::jobserver_style(style)));
                    }
                    Jobserver::create(jobs, true)
                }
                result => result,
            };
            Some(server.map_err(|error| {
                use rmake_core::messages::Argument;
                use rmake_linux::{filesystem, messages};
                let key = match error.operation {
                    "creating jobs pipe" => c"creating jobs pipe",
                    "init jobserver pipe" => c"init jobserver pipe",
                    _ => {
                        return Diagnostic::from(format!(
                            "{}: {}",
                            error.operation,
                            os_error(&error.error)
                        ));
                    }
                };
                let label =
                    messages::lookup_static(key).unwrap_or_else(|_| key.to_bytes().to_vec());
                let detail = filesystem::source_error_detail(&error.error);
                let body = messages::render_format(
                    c"%s%s: %s",
                    &[
                        Argument::Bytes(&label),
                        Argument::Bytes(b""),
                        Argument::Bytes(&detail),
                    ],
                )
                .unwrap_or_else(|_| [&label, b": ".as_slice(), &detail].concat());
                Diagnostic::frozen(body, crate::messages::stop(), false)
            })?)
        } else {
            None
        };
        if let Some(server) = &self.jobserver {
            self.options.jobserver_auth = Some(server.auth().to_vec());
        }
        self.options.inherited_jobs = false;
        self.options.reset_jobserver = false;
        Ok(())
    }

    pub(super) fn publish_phase_makeflags(&mut self, remaking: bool) -> Result<(), ExpandError> {
        self.flag_state.remaking.set(remaking);
        self.database.variables.update_mflags(
            &self.options.recursive_flags_for_phase(true, remaking),
            self.options.environment_override,
        )?;
        let mut flags = self.options.makeflags_for_phase(remaking);
        if self
            .database
            .variables
            .database_lookup(self.database.command_overrides_name())
            .is_some_and(|variable| !variable.raw_value().is_empty())
        {
            flags.extend_from_slice(self.database.command_overrides_reference());
        }
        self.database
            .define_canonical_makeflags(&flags, origin(self.options.environment_override))?;
        self.initial_flags = flags;
        let active_debug = self.output.debug_mask();
        self.flag_state.refresh(&self.options);
        // Remake traversal owns the temporary active mask while stored flags
        // retain the complete request history for subsequent decoding.
        self.output.set_debug_mask(active_debug);
        Ok(())
    }

    pub(super) fn set_makefile_modes(&mut self, modes: MakefileModes) {
        modes.apply(&mut self.options);
        self.flag_state.set_makefile_modes(modes);
    }

    pub(super) fn read_runtime_flags(
        &mut self,
        restarts: u32,
        published_load_limit: bool,
    ) -> Result<Option<Vec<u8>>, ()> {
        if let Some(options) = self.flag_state.take() {
            self.options = options;
        }
        let mut changed = false;
        let mut file_jobs = None;
        let mut command_overrides = None;
        for name in [b"GNUMAKEFLAGS".as_slice(), b"MAKEFLAGS".as_slice()] {
            let warn_missing =
                self.flag_state.warn_undefined.get() && self.database.variables.get(name).is_none();
            if warn_missing {
                let expression = [b"$(".as_slice(), name, b")"].concat();
                if let Err(error) = self.expand_global(&expression, None) {
                    self.expansion_error(None, &error);
                    return Err(());
                }
            }
            let initial = if name == b"GNUMAKEFLAGS" {
                &self.initial_gnu_flags
            } else {
                &self.initial_flags
            };
            // Selecting the unchanged-value shortcut is an implementation
            // probe. The selected shortcut or real expansion below owns the
            // one semantic reference. A missing-source warning expansion
            // above has already recorded its reference.
            let binding = self.database.variables.get(name);
            let has_binding = binding.is_some();
            let removed_special_binding =
                name == b"MAKEFLAGS" && !self.database.has_global_makeflags_setter();
            // After undefine, post-read decoding owns only the current source.
            // A fresh ordinary definition may refer to MAKEOVERRIDES itself.
            if removed_special_binding {
                command_overrides = Some(Vec::new());
            }
            let unchanged = binding
                .is_none_or(|value| !removed_special_binding && value.raw_value() == *initial);
            let authored_binding = binding.filter(|binding| {
                !unchanged
                    && name == b"MAKEFLAGS"
                    && self.command_replay
                    && binding.origin() == Origin::Override
                    && binding
                        .definition()
                        .is_some_and(|location| !location.file.is_null())
            });
            let literal_override = authored_binding.is_some_and(|binding| {
                let raw = binding.raw_value();
                // A simple definition already evaluated its RHS.
                !raw.contains(&b'$')
                    || (binding.flavor() == Flavor::Simple
                        && !Database::has_command_overrides_reference(raw))
            });
            let authored_override = !unchanged
                && name == b"MAKEFLAGS"
                && self.database.has_authored_makeflags_override();
            let reopen_unchanged = unchanged
                && self.options.sync_mutex.is_some()
                && binding.is_some_and(|value| nonempty_flag_source(value.raw_value()));
            let unchanged_makeflags =
                (unchanged && name == b"MAKEFLAGS" && has_binding).then(|| {
                    self.initial_flags
                        .strip_suffix(PUBLIC_COMMAND_OVERRIDES_REFERENCE)
                        .or_else(|| {
                            self.initial_flags
                                .strip_suffix(b" -- $(-*-command-variables-*-)")
                        })
                        .unwrap_or(&self.initial_flags)
                });
            if unchanged && !warn_missing {
                self.database.variables.database_lookup(name);
                if unchanged_makeflags.is_some_and(|flags| flags.ends_with(EVAL_FLAGS_REFERENCE))
                    && binding.is_some_and(|variable| variable.flavor() == Flavor::Recursive)
                {
                    // The canonical source contains the encoded command-line evals.
                    self.database.variables.database_lookup(EVAL_FLAGS_NAME);
                }
            }
            let value = if let Some(prefix) = unchanged_makeflags {
                let prefix = changed.then(|| prefix.to_vec());
                // The retained public suffix still expands during flag replay
                // even when the option prefix does not need another decode.
                if self.command_replay
                    && binding.is_some_and(|binding| {
                        binding.flavor() == Flavor::Recursive
                            && binding
                                .raw_value()
                                .ends_with(PUBLIC_COMMAND_OVERRIDES_REFERENCE)
                    })
                {
                    let overrides = self
                        .expand_global_using(
                            b"$(MAKEOVERRIDES)",
                            None,
                            Database::expand_at_invocation_with,
                        )
                        .map_err(|error| self.expansion_error(None, &error))?;
                    command_overrides = Some(overrides);
                }
                prefix
            } else if !unchanged {
                let reference = self.database.command_overrides_reference();
                let public_overrides = reference == PUBLIC_COMMAND_OVERRIDES_REFERENCE;
                let canonical = binding
                    .filter(|binding| {
                        name == b"MAKEFLAGS"
                            && self.command_replay
                            && !removed_special_binding
                            && binding.definition().is_none()
                            && binding.flavor() == Flavor::Recursive
                    })
                    .and_then(|binding| {
                        let raw = binding.raw_value();
                        let (prefix, written_reference) =
                            if let Some(prefix) = raw.strip_suffix(reference) {
                                (prefix, Some(reference))
                            } else if !public_overrides
                                && binding.origin() == origin(self.options.environment_override)
                                && let Some(prefix) =
                                    raw.strip_suffix(PUBLIC_COMMAND_OVERRIDES_REFERENCE)
                            {
                                // A later .POSIX directive selects the next publication.
                                // The canonical value already present can still be public.
                                (prefix, Some(PUBLIC_COMMAND_OVERRIDES_REFERENCE))
                            } else {
                                (raw, None)
                            };
                        let (literal, eval_bytes) =
                            if let Some(literal) = prefix.strip_suffix(EVAL_FLAGS_REFERENCE) {
                                let evals = self.database.variables.get(EVAL_FLAGS_NAME).filter(
                                    |evals| {
                                        evals.origin() == Origin::Automatic
                                            && evals.flavor() == Flavor::Simple
                                            && evals.definition().is_none()
                                    },
                                )?;
                                (literal, 1 + evals.raw_value().len())
                            } else {
                                (prefix, 0)
                            };
                        (!literal.contains(&b'$')
                            && !prefix.windows(4).any(|part| part == b" -- ")
                            && prefix == self.options.makeflags_for_phase(false))
                        .then_some((literal.len() + eval_bytes, written_reference))
                    });
                // The reader can republish flags without the startup
                // override reference. In that case there are no words to replay.
                let omitted_overrides = canonical.is_some_and(|(_, reference)| reference.is_none())
                    && public_overrides
                    && self.initial_flags.ends_with(reference)
                    && binding.is_some_and(|binding| {
                        binding.origin() == origin(self.options.environment_override)
                    });
                let written_suffix = canonical
                    .and_then(|(extent, reference)| reference.map(|reference| (extent, reference)));
                let reuse_suffix = written_suffix.is_some_and(|(_, reference)| {
                    if reference == PUBLIC_COMMAND_OVERRIDES_REFERENCE {
                        crate::command_variables::has_default_snapshot(&self.database.variables)
                            || self.database.variables.get(b"MAKEOVERRIDES").is_some_and(
                                |overrides| {
                                    overrides.origin() == Origin::File
                                        && overrides.definition().is_some()
                                        && overrides.flavor() == Flavor::Recursive
                                        && !overrides.raw_value().is_empty()
                                },
                            )
                    } else {
                        // The published POSIX suffix refers to the snapshot directly.
                        crate::command_variables::has_automatic_snapshot(&self.database.variables)
                    }
                });
                let expression = [b"$(".as_slice(), name, b")"].concat();
                match self.expand_global(&expression, None) {
                    Ok(mut value) => {
                        if omitted_overrides {
                            command_overrides = Some(Vec::new());
                        }
                        let encoded = !authored_override
                            && name == b"MAKEFLAGS"
                            && !removed_special_binding
                            && self.database.variables.get(name).is_some_and(|variable| {
                                Database::has_command_overrides_reference(variable.raw_value())
                            });
                        if encoded {
                            // An encoded eval can end in an escaped space and
                            // "--". Use the verified prefix extent before
                            // looking for the actual override separator.
                            let boundary = if let Some((end, _)) = written_suffix {
                                value
                                    .get(end..)
                                    .is_some_and(|suffix| suffix.starts_with(b" -- "))
                                    .then_some(end)
                            } else {
                                value.windows(4).position(|part| part == b" -- ")
                            };
                            if let Some(boundary) = boundary {
                                if reuse_suffix {
                                    command_overrides = Some(value.split_off(boundary + 4));
                                }
                                value.truncate(boundary);
                            }
                        }
                        Some(value)
                    }
                    Err(error) => {
                        self.expansion_error(None, &error);
                        return Err(());
                    }
                }
            } else {
                None
            };
            if let Some(value) = value {
                changed = true;
                // Finish this owned source before expanding the next one.
                // Nested effects therefore see and publish current state.
                if let Some(jobs) = self.apply_runtime_flag_source(value)? {
                    file_jobs = Some(jobs);
                }
                if literal_override || authored_override {
                    // The decoder consumed the complete authored source,
                    // including any command assignments it supplied.
                    command_overrides = Some(Vec::new());
                }
            } else {
                // GNU rereads the actual published load spelling after reading.
                // Its rounded representation can differ from the live value.
                if name == b"MAKEFLAGS" && published_load_limit && has_binding {
                    self.options
                        .replay_published_load_limit(&self.initial_flags);
                }
                if reopen_unchanged {
                    // A nonempty unchanged source still reopens its output lock.
                    self.complete_passive_mutex()?;
                }
            }
            if name == b"GNUMAKEFLAGS"
                && let Err(error) =
                    self.database
                        .variables
                        .define_literal(name, b"", Origin::Override)
            {
                self.expansion_error(None, &error);
                return Err(());
            }
        }
        // The unchanged flag shortcut still replays line/target buffering
        // after reader output failed to create its temporary spool file.
        let retry_reader = !changed
            && self
                .reader_output
                .as_ref()
                .is_some_and(|buffer| buffer.failed_to_buffer_reader_output());
        if !changed && !retry_reader {
            return Ok(command_overrides);
        }
        if let Some(jobs) = file_jobs.filter(|jobs| Some(*jobs) != self.flag_entry_jobs)
            && self.options.jobserver_auth.is_some()
        {
            if restarts == 0 {
                let jobs = if jobs == usize::MAX { 0 } else { jobs };
                let message = rmake_linux::messages::render_format(
                    c"warning: -j%d forced in makefile: resetting jobserver mode.",
                    &[rmake_core::messages::Argument::Signed(jobs as i64)],
                )
                .unwrap_or_else(|_| {
                    format!("warning: -j{jobs} forced in makefile: resetting jobserver mode.")
                        .into_bytes()
                });
                self.stderr(&message);
            }
            let serial = jobs == 1;
            let replace_server = jobs > 1
                && jobs != usize::MAX
                && matches!(
                    self.options.jobserver_style.as_deref(),
                    None | Some(b"pipe" | b"fifo")
                );
            if let Some(server) = self.jobserver.take()
                && (serial || replace_server)
            {
                server.retire_inherited_pipe(serial);
            }
            self.options.jobserver_auth = None;
        }
        let mode = self
            .options
            .output_sync
            .as_deref()
            .map_or(Some(crate::output::Mode::None), crate::output::Mode::parse);
        let Some(mode) = mode else {
            self.fatal(
                None,
                &crate::usage::output_sync_mode(
                    self.options.output_sync.as_deref().unwrap_or_default(),
                ),
            );
            return Err(());
        };
        // Passive decoding selects policy; the enclosing post-read phase
        // publishes MFLAGS and MAKEFLAGS together after jobserver setup.
        // Passive operands accumulate without rebuilding include search.
        // Live MAKEFLAGS resets retain their separate publication boundary.
        self.output.set_mode(mode);
        if !mode.root_buffered() {
            self.output.select(None);
            if let Some(buffer) = self.reader_output.take() {
                buffer.dump();
            }
        } else if self.reader_output.is_none() || retry_reader {
            self.reader_output = self.output.reader_buffer();
            self.output.select(self.reader_output.as_ref());
        }
        Ok(command_overrides)
    }

    fn complete_passive_mutex(&self) -> Result<(), ()> {
        if let Some(authentication) = &self.options.sync_mutex {
            self.output.decode_mutex(authentication).map_err(|error| {
                self.fatal(None, &crate::usage::sync_mutex_open(authentication, &error));
            })?;
        }
        Ok(())
    }

    fn apply_runtime_flag_source(&mut self, value: Vec<u8>) -> Result<Option<usize>, ()> {
        let has_input = nonempty_flag_source(&value);
        // Source expansion can itself change policy; capture its completed state.
        self.options.debug_mask = self.output.debug_mask();
        let warning_entry = self.flag_state.warn_undefined.get();
        if Options::may_need_owned_flag_decoder(&value) {
            self.flag_state.refresh(&self.options);
            let decoder = match self.flag_state.begin_flag_decoder(
                rmake_core::diagnostic::MakeflagsRequest {
                    value: &value,
                    origin: Origin::Environment,
                },
                true,
            ) {
                Ok(decoder) => decoder,
                Err(error) => {
                    self.fatal(None, &error);
                    return Err(());
                }
            };
            if let Some(decoder) = decoder {
                let driven = runtime_context(
                    None,
                    &mut RuntimeOutput::new(
                        &self.output,
                        &self.program,
                        &self.flag_state.warn_undefined,
                    ),
                )
                .with_makeflags(&mut self.flag_state.receiver())
                .with_filesystem(&mut |effect| self.filesystem.borrow_mut().execute(effect))
                .with_shell(&|request| {
                    crate::shell::run(
                        request,
                        &self.program,
                        self.makelevel,
                        &self.output,
                        self.jobserver.as_ref(),
                        || self.filesystem.borrow_mut().child_completed(),
                    )
                })
                .drive_flag_decoder(
                    &mut self.database,
                    decoder,
                    Origin::Environment,
                );
                let rmake_core::diagnostic::DecodedFlags { names, jobs, .. } = match driven {
                    Ok(value) => value,
                    Err(error) => {
                        self.expansion_error(None, &error);
                        return Err(());
                    }
                };
                for name in names {
                    if self
                        .database
                        .variables
                        .database_lookup(&name)
                        .is_some_and(|v| {
                            matches!(
                                v.origin(),
                                Origin::Environment | Origin::EnvironmentOverride
                            )
                        })
                    {
                        self.inherited_exports.insert(name);
                    }
                }
                if let Some(options) = self.flag_state.take() {
                    self.options = options;
                }
                self.database
                    .variables
                    .set_environment_override(self.options.environment_override);
                if has_input {
                    self.complete_passive_mutex()?;
                }
                return Ok(jobs);
            }
        }
        let (mut updated, file_jobs, warning_positions) = match self
            .options
            .file_flags_with_positions(std::slice::from_ref(&value))
        {
            Ok(updated) => updated,
            Err(message) => {
                self.fatal(None, &message);
                return Err(());
            }
        };
        // A flag-only stream has no payload effects to interleave. Keep that
        // path unchanged instead of cloning and replaying an inert policy.
        if !updated.assignments.is_empty() || !updated.flag_notices.is_empty() {
            let notices = std::mem::take(&mut updated.flag_notices);
            let assignments = std::mem::take(&mut updated.assignments);
            self.output.set_debug_mask(updated.debug_mask);
            self.flag_state.refresh(&updated);
            let assignments = assignments
                .into_iter()
                .zip(std::mem::take(&mut updated.assignment_context))
                .map(|(argument, (position, environment_override))| {
                    rmake_core::diagnostic::FlagAssignment {
                        argument,
                        position,
                        environment_override,
                    }
                })
                .collect::<Vec<_>>();
            let names = runtime_context(
                None,
                &mut RuntimeOutput::new(
                    &self.output,
                    &self.program,
                    &self.flag_state.warn_undefined,
                ),
            )
            .with_makeflags(&mut self.flag_state.receiver())
            .with_filesystem(&mut |effect| self.filesystem.borrow_mut().execute(effect))
            .with_shell(&|request| {
                crate::shell::run(
                    request,
                    &self.program,
                    self.makelevel,
                    &self.output,
                    self.jobserver.as_ref(),
                    || self.filesystem.borrow_mut().child_completed(),
                )
            })
            .apply_flag_steps(
                &mut self.database,
                &assignments,
                Origin::Environment,
                updated.flag_word_count,
                rmake_core::diagnostic::FlagReplay {
                    warning_positions: &warning_positions,
                    warning_entry,
                    notices: &notices,
                },
            );
            match names {
                Ok(names) => {
                    for name in names {
                        if self
                            .database
                            .variables
                            .database_lookup(&name)
                            .is_some_and(|variable| {
                                matches!(
                                    variable.origin(),
                                    Origin::Environment | Origin::EnvironmentOverride
                                )
                            })
                        {
                            self.inherited_exports.insert(name);
                        }
                    }
                }
                Err(error) => {
                    self.expansion_error(None, &error);
                    return Err(());
                }
            }
            if let Some(options) = self.flag_state.take() {
                updated = options;
            }
        }
        // Each source validates its final selection before the next source is
        // expanded. A later MAKEFLAGS value cannot rescue invalid GNU flags or
        // observe their post-source clearing after GNU has already stopped.
        if let Some(value) = updated.output_sync.as_deref()
            && crate::output::Mode::parse(value).is_none()
        {
            if !warning_positions.is_empty()
                && self.flag_state.warn_undefined.get() != updated.warn_undefined
            {
                self.flag_state
                    .publish_warning_policy(updated.warn_undefined);
            }
            self.fatal(None, &crate::usage::output_sync_mode(value));
            return Err(());
        }
        updated.files = std::mem::take(&mut self.options.files);
        updated.temp_stdin_file = self.options.temp_stdin_file;
        updated.directories = std::mem::take(&mut self.options.directories);
        updated.goals = std::mem::take(&mut self.options.goals);
        updated.assignments = std::mem::take(&mut self.options.assignments);
        updated.assignment_context = std::mem::take(&mut self.options.assignment_context);
        updated.assignment_warnings = std::mem::take(&mut self.options.assignment_warnings);
        updated.reset_jobserver = self.options.reset_jobserver;
        self.options = updated;
        self.database
            .variables
            .set_environment_override(self.options.environment_override);
        // This completed source has actually decoded switches; unlike passive
        // snapshots, it publishes its selected debug requests.
        self.output.set_debug_mask(self.options.debug_mask);
        // The following source may re-enter the live receiver or take its state.
        self.flag_state.refresh(&self.options);
        if has_input {
            self.complete_passive_mutex()?;
        }
        Ok(file_jobs)
    }
}

#[cfg(test)]
mod remake_mode_tests {
    use super::*;
    use rmake_core::diagnostic::{FlagAction, MakeflagsRequest};

    fn state(options: &Options) -> State {
        State::new(
            options,
            crate::output::Controller::new(crate::output::Mode::None, b"make"),
            Rc::new(RefCell::new(IncludeSearch::default())),
        )
    }

    fn publish_direct_search(result: rmake_core::diagnostic::MakeflagsResult) -> Vec<u8> {
        let mut search = result.prepare_includes.unwrap();
        assert!(search.next().is_none());
        (search.finish().publish)().value
    }

    #[test]
    fn live_flags_start_from_visit_modes_and_preserve_explicit_changes() {
        let original = Options {
            question: true,
            touch: true,
            files: vec!["main.mk".into()],
            goals: vec![b"requested".to_vec()],
            ..Options::default()
        };
        let state = state(&original);
        state.remaking.set(true);
        state.set_makefile_modes(MakefileModes::default());
        assert!(state.take().is_none());
        let result = state
            .assigned(MakeflagsRequest {
                value: b"--no-print-directory",
                origin: Origin::File,
            })
            .unwrap();
        assert_eq!(publish_direct_search(result), b" --no-print-directory");
        let current = state.take().unwrap();
        assert!(!current.question && !current.touch && !current.dry_run);
        assert_eq!(current.files, original.files);
        assert_eq!(current.goals, original.goals);

        let result = state
            .assigned(MakeflagsRequest {
                value: b"-nqt",
                origin: Origin::File,
            })
            .unwrap();
        assert_eq!(publish_direct_search(result), b" --no-print-directory");
        let current = state.take().unwrap();
        assert!(current.question && current.touch && current.dry_run);
        assert!(original.question && original.touch && !original.dry_run);

        state.set_makefile_modes(MakefileModes::from_options(&original));
        state.remaking.set(false);
        let result = state
            .assigned(MakeflagsRequest {
                value: b"--no-print-directory",
                origin: Origin::File,
            })
            .unwrap();
        assert_eq!(publish_direct_search(result), b"qt --no-print-directory");
    }

    #[test]
    fn delayed_search_publication_keeps_phase_and_nested_mode_changes() {
        let state = state(&Options::default());
        state.remaking.set(true);
        let mut result = state
            .assigned(MakeflagsRequest {
                value: b"-I~/inc -q",
                origin: Origin::File,
            })
            .unwrap();
        let mut search = result.prepare_includes.take().unwrap();
        assert_eq!(search.next().unwrap(), b"~/inc");
        // HOME expansion can change flags while the outer search is suspended.
        state
            .assigned(MakeflagsRequest {
                value: b"-t",
                origin: Origin::File,
            })
            .unwrap();
        search.directory(b"resolved/inc".to_vec());
        assert!(search.next().is_none());
        let metadata = (search.finish().publish)();
        assert_eq!(metadata.value, b" -I~/inc");
        let current = state.take().unwrap();
        assert!(current.question && current.touch);
    }

    #[test]
    fn owned_include_decoder_publishes_phase_flags_and_restores_operands() {
        let original = Options {
            touch: true,
            files: vec!["main.mk".into()],
            goals: vec![b"requested".to_vec()],
            ..Options::default()
        };
        let state = state(&original);
        state.remaking.set(true);
        state.set_makefile_modes(MakefileModes::default());
        let mut decoder = state
            .begin_flag_decoder(
                MakeflagsRequest {
                    value: b"-I~/inc -q",
                    origin: Origin::File,
                },
                false,
            )
            .unwrap()
            .unwrap();
        let mut cursor = 1;
        while let Some(step) = decoder.next(cursor).unwrap() {
            cursor = step.position + 1;
            if let FlagAction::Filename(name) = step.action {
                assert_eq!(name, b"~/inc");
                decoder.filename(b"resolved/inc".to_vec()).unwrap();
            }
        }
        let result = decoder.finish().unwrap();
        assert_eq!(result.value, b" -Iresolved/inc");
        assert_eq!(publish_direct_search(result), b" -Iresolved/inc");
        let current = state.take().unwrap();
        assert!(current.question && !current.touch);
        assert_eq!(current.files, original.files);
        assert_eq!(current.goals, original.goals);
    }
}

#[cfg(test)]
mod decoder_ownership_tests {
    use super::*;
    use rmake_core::diagnostic::{FlagAction, MakeflagsRequest};

    #[test]
    fn suspended_and_failed_decoders_restore_invocation_and_keep_completed_effects() {
        for fail in [false, true] {
            let original = Options {
                files: vec!["main.mk".into()],
                directories: vec!["working".into()],
                old_files: vec!["old".into()],
                new_files: vec!["new".into()],
                goals: vec![b"requested".to_vec()],
                assignments: vec![b"X=one".to_vec()],
                assignment_context: vec![(1, false)],
                assignment_warnings: vec![false],
                ..Options::default()
            };
            let state = State::new(
                &original,
                crate::output::Controller::new(crate::output::Mode::None, b"make"),
                std::rc::Rc::new(RefCell::new(IncludeSearch::default())),
            );
            let mut decoder = state
                .begin_flag_decoder(
                    MakeflagsRequest {
                        value: b"-I~/inc -f -jbad --output-sync=unknown",
                        origin: Origin::File,
                    },
                    false,
                )
                .unwrap()
                .unwrap();
            assert!(matches!(
                decoder.next(1).unwrap().unwrap().action,
                FlagAction::Filename(_)
            ));
            if fail {
                decoder.filename(b"hdir/inc".to_vec()).unwrap();
                // A nested reset can move the observable cursor into what was
                // previously a consumed filename operand.
                assert!(matches!(
                    decoder.next(3).unwrap().unwrap().notice,
                    Some(rmake_core::diagnostic::FlagNotice::InvalidJobs)
                ));
                assert!(decoder.next(4).unwrap().is_some());
                assert!(decoder.next(5).unwrap().is_none());
                assert!(decoder.finish().is_err());
            } else {
                drop(decoder);
            }
            let restored = state.take().unwrap();
            assert_eq!(restored.files, original.files);
            assert_eq!(restored.directories, original.directories);
            assert_eq!(restored.old_files, original.old_files);
            assert_eq!(restored.new_files, original.new_files);
            assert_eq!(restored.goals, original.goals);
            assert_eq!(restored.assignments, original.assignments);
            assert_eq!(restored.assignment_context, original.assignment_context);
            assert_eq!(restored.assignment_warnings, original.assignment_warnings);
            assert_eq!(
                restored.include_directories,
                if fail {
                    vec![std::path::PathBuf::from("hdir/inc")]
                } else {
                    vec![]
                }
            );
        }
    }
}

#[cfg(test)]
mod raw_include_history_tests {
    use super::*;
    use rmake_core::diagnostic::{FlagAction, MakeflagsRequest};

    #[test]
    fn a_distinct_raw_trailing_slash_operand_is_not_discarded_before_expansion() {
        let options = Options {
            include_directories: vec!["same/inc".into()],
            include_assignment_positions: vec![0],
            ..Options::default()
        };
        let state = State::new(
            &options,
            crate::output::Controller::new(crate::output::Mode::None, b"make"),
            std::rc::Rc::new(RefCell::new(IncludeSearch::default())),
        );
        let mut decoder = state
            .begin_flag_decoder(
                MakeflagsRequest {
                    value: b"-Isame/inc/ -I~/inc",
                    origin: Origin::File,
                },
                false,
            )
            .unwrap()
            .unwrap();
        let step = decoder.next(1).unwrap().unwrap();
        assert!(matches!(step.action, FlagAction::Filename(ref name) if name == b"same/inc/"));
        decoder.filename(b"same/inc/".to_vec()).unwrap();
        drop(decoder);
        let selected = state.take().unwrap();
        assert_eq!(selected.include_directories.len(), 2);
        assert_eq!(
            selected.include_directories[0].as_os_str().as_bytes(),
            b"same/inc"
        );
        assert_eq!(
            selected.include_directories[1].as_os_str().as_bytes(),
            b"same/inc/"
        );
    }
}
