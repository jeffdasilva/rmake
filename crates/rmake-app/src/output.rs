// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright 2026 Jeff DaSilva

//! Interpreter output focus and recipe-owned spools. Focus holds weak references;
//! buffers keep the controller alive without creating a controller/buffer cycle.
use crate::cli::DirectoryChoice;
use rmake_linux::output::{Coordination, Spool};
use std::cell::{Cell, Ref, RefCell};
use std::io::{self, Write};
use std::os::unix::ffi::OsStrExt;
use std::path::Path;
use std::rc::{Rc, Weak};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Mode {
    #[default]
    None,
    Line,
    Target,
    Recurse,
}

impl Mode {
    pub fn parse(bytes: &[u8]) -> Option<Self> {
        Some(match bytes {
            b"none" => Self::None,
            b"line" => Self::Line,
            b"target" => Self::Target,
            b"recurse" => Self::Recurse,
            _ => return None,
        })
    }
    pub fn root_buffered(self) -> bool {
        matches!(self, Self::Line | Self::Target)
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
enum ProcessTrace {
    #[default]
    NotEntered,
    Entered,
    Closed,
}

struct State {
    mode: Cell<Mode>,
    current: RefCell<Option<Weak<Buffer>>>,
    coordination: RefCell<Option<Coordination>>,
    program: RefCell<Vec<u8>>,
    directory_program: Cell<(usize, u32)>,
    interrupted_owner: RefCell<Option<Owner>>,
    directory: RefCell<Option<Vec<u8>>>,
    directory_trace: Cell<ProcessTrace>,
    directory_choice: Cell<DirectoryChoice>,
    silent: Cell<bool>,
    changed_directory: Cell<bool>,
    recursive: Cell<bool>,
    debug: Cell<crate::debug::Mask>,
    search_diagnostics: RefCell<Option<Vec<u8>>>,
    debug_signal: Cell<Option<rmake_linux::signals::DebugHandle>>,
    print_database: Cell<bool>,
    compatibility_header: Cell<bool>,
}

#[derive(Clone)]
pub struct Controller(Rc<State>);

// A search can return early, for example on an assumed or cached file.
// Never leave its diagnostics waiting for an unrelated goal.
pub struct DeferredSearchDiagnostics(Controller);

impl Drop for DeferredSearchDiagnostics {
    fn drop(&mut self) {
        self.0.finish_search_diagnostics();
    }
}

impl Controller {
    pub fn new(mode: Mode, program: &[u8]) -> Self {
        Self(Rc::new(State {
            mode: Cell::new(mode),
            current: RefCell::new(None),
            coordination: RefCell::new(None),
            program: RefCell::new(program.to_vec()),
            directory_program: Cell::new((program.len(), 0)),
            interrupted_owner: RefCell::new(None),
            directory: RefCell::new(None),
            directory_trace: Cell::new(ProcessTrace::NotEntered),
            directory_choice: Cell::new(DirectoryChoice::Automatic),
            silent: Cell::new(false),
            changed_directory: Cell::new(false),
            recursive: Cell::new(false),
            debug: Cell::new(crate::debug::Mask::NONE),
            search_diagnostics: RefCell::new(None),
            debug_signal: Cell::new(None),
            print_database: Cell::new(false),
            compatibility_header: Cell::new(false),
        }))
    }
    pub fn defer_search_diagnostics(&self) -> DeferredSearchDiagnostics {
        self.0.search_diagnostics.replace(Some(Vec::new()));
        DeferredSearchDiagnostics(self.clone())
    }
    pub fn directory_diagnostic(&self, parts: &[&[u8]]) {
        if let Some(bytes) = self.0.search_diagnostics.borrow_mut().as_mut() {
            for part in parts {
                bytes.extend_from_slice(part);
            }
        } else {
            crate::debug::raw(parts);
        }
    }
    pub fn finish_search_diagnostics(&self) {
        if let Some(bytes) = self.0.search_diagnostics.take()
            && !bytes.is_empty()
        {
            crate::debug::raw(&[&bytes]);
        }
    }
    pub fn bind_debug_signal(&self, handle: rmake_linux::signals::DebugHandle) {
        self.0.debug_signal.set(Some(handle));
    }
    pub fn activate_debug_signal(&self) -> std::io::Result<()> {
        if let Some(handle) = self.0.debug_signal.get() {
            handle.activate(self.0.debug.get().bits())?;
        }
        Ok(())
    }
    pub fn debug_mask(&self) -> crate::debug::Mask {
        self.0
            .debug_signal
            .get()
            .and_then(|handle| handle.current())
            .map_or_else(|| self.0.debug.get(), crate::debug::Mask::from_bits)
    }
    pub fn set_debug_mask(&self, mask: crate::debug::Mask) {
        self.0.debug.set(mask);
        if let Some(handle) = self.0.debug_signal.get() {
            handle.publish(mask.bits());
        }
    }
    pub fn database_requested(&self) -> bool {
        self.0.print_database.get()
    }
    pub fn set_database_requested(&self, enabled: bool) {
        self.0.print_database.set(enabled);
    }
    pub fn reset_compatibility_header(&self) {
        self.0.compatibility_header.set(false);
    }
    pub fn print_compatibility_header(&self, commented: bool) {
        if self.write_compatibility_header(commented) {
            let _ = rmake_linux::native::flush_stream(false);
        }
    }
    pub fn write_compatibility_header(&self, commented: bool) -> bool {
        if self.0.compatibility_header.replace(true) {
            return false;
        }
        crate::debug::write_compatibility_header(commented);
        true
    }
    pub fn process_lifetime(&self) -> ProcessOutput {
        ProcessOutput(self.clone())
    }
    pub fn set_imported_directory(&self, directory: Option<&[u8]>) {
        let mut stored = self.0.directory.borrow_mut();
        match directory {
            None => *stored = None,
            Some(directory) => match stored.as_mut() {
                Some(current) if current.as_slice() == directory => {}
                Some(current) => {
                    current.clear();
                    current.extend_from_slice(directory);
                }
                None => *stored = Some(directory.to_vec()),
            },
        }
    }
    pub fn set_directory_policy(&self, choice: DirectoryChoice, silent: bool) {
        self.0.directory_choice.set(choice);
        self.0.silent.set(silent);
    }
    pub fn set_changed_directory(&self, changed: bool) {
        self.0.changed_directory.set(changed);
    }
    pub fn set_recursive(&self, recursive: bool) {
        self.0.recursive.set(recursive);
    }
    fn should_report_directory(&self) -> bool {
        match self.0.directory_choice.get() {
            DirectoryChoice::On => true,
            DirectoryChoice::Off => false,
            DirectoryChoice::Automatic => {
                !self.0.silent.get() && (self.0.changed_directory.get() || self.0.recursive.get())
            }
        }
    }
    pub fn has_directory_trace(&self) -> bool {
        self.0.directory_trace.get() == ProcessTrace::Entered
    }
    pub fn import_directory_trace(&self) {
        self.0.directory_trace.set(ProcessTrace::Entered);
    }
    /// GNU-managed output and actual child launches share this lazy boundary.
    /// Line/target output brackets belong to each nonempty locked spool dump.
    pub fn start(&self) {
        if !self.mode().root_buffered()
            && self.0.directory_trace.get() == ProcessTrace::NotEntered
            && self.should_report_directory()
        {
            self.0.directory_trace.set(ProcessTrace::Entered);
            self.print_directory(true);
        }
    }
    fn print_directory(&self, entering: bool) {
        if crate::native::has_modules() {
            // Directory messages use stdout even when stderr triggered them.
            let _ = rmake_linux::native::flush_stream(false);
        }
        let program = self.0.program.borrow();
        let directory = self.0.directory.borrow();
        let prefix = if self.database_requested() {
            b"# ".as_slice()
        } else {
            b""
        };
        // Startup publishes the base boundary and depth along with the
        // display name. A translated template can reorder those arguments.
        let (base_length, depth) = self.0.directory_program.get();
        let line = crate::messages::system(rmake_core::messages::Message::Directory {
            entering,
            program: &program[..base_length],
            depth,
            path: directory.as_deref(),
        });
        plain_parts(false, &[prefix, &line]);
    }
    fn dump_frame(&self, entering: bool, active: &mut bool) {
        if entering {
            self.start();
        }
        self.spool_frame(entering, active);
    }
    fn spool_frame(&self, entering: bool, active: &mut bool) {
        if entering {
            // A retained spool still owns its frame after a live -Onone.
            // Recurse mode alone leaves that frame to the process owner.
            *active = self.mode() != Mode::Recurse
                && self.0.directory_trace.get() != ProcessTrace::Closed
                && self.should_report_directory();
        }
        if *active {
            self.print_directory(entering);
        }
    }
    fn finish_directory(&self) {
        if self.0.directory_trace.replace(ProcessTrace::Closed) == ProcessTrace::Entered {
            self.print_directory(false);
        }
        self.clear();
    }
    pub fn take_interrupted_owner(&self) -> Option<Owner> {
        self.0.interrupted_owner.borrow_mut().take()
    }
    pub fn mode(&self) -> Mode {
        self.0.mode.get()
    }
    pub fn set_mode(&self, mode: Mode) {
        self.0.mode.set(mode);
    }
    pub fn set_program(&self, program: &[u8], base_length: usize, depth: u32) {
        debug_assert!(base_length <= program.len());
        let mut stored = self.0.program.borrow_mut();
        stored.clear();
        stored.extend_from_slice(program);
        self.0.directory_program.set((base_length, depth));
    }
    fn allocate_buffer(&self, reader: bool) -> Rc<Buffer> {
        Rc::new(Buffer {
            controller: self.clone(),
            enabled: Cell::new(self.mode() != Mode::None),
            reader,
            spool: RefCell::new(None),
            failure: Cell::new(None),
            owner: RefCell::new(None),
            reaped: Cell::new(false),
        })
    }
    pub fn reader_buffer(&self) -> Option<Rc<Buffer>> {
        (self.mode() != Mode::None).then(|| self.allocate_buffer(true))
    }
    // A recipe can enable output sync through eval while its body or shell
    // configuration expands. Keep its lazy lifetime even when it starts off.
    pub fn recipe_buffer(&self) -> Rc<Buffer> {
        self.allocate_buffer(false)
    }
    pub fn select(&self, buffer: Option<&Rc<Buffer>>) {
        self.0.current.replace(buffer.map(Rc::downgrade));
    }
    pub fn clear_buffer(&self, buffer: &Rc<Buffer>) {
        if self
            .current()
            .is_some_and(|current| Rc::ptr_eq(&current, buffer))
        {
            self.select(None);
        }
    }
    fn selected(&self) -> Option<Rc<Buffer>> {
        self.0.current.borrow().as_ref().and_then(Weak::upgrade)
    }
    pub fn current(&self) -> Option<Rc<Buffer>> {
        self.selected().filter(|buffer| buffer.enabled())
    }
    pub fn write_parts(&self, error: bool, parts: &[&[u8]]) {
        if parts.iter().any(|part| !part.is_empty()) {
            self.start();
        }
        if let Some(buffer) = self.current() {
            for bytes in parts {
                buffer.write(error, bytes);
            }
        } else {
            plain_parts(error, parts);
        }
    }
    pub(crate) fn write_info_parts(&self, parts: &[&[u8]]) {
        if self.mode() == Mode::None
            && let Some(buffer) = self
                .selected()
                .filter(|buffer| buffer.reader_retry_pending())
        {
            buffer.prepare_reader_output();
        }
        self.write_parts(false, parts);
    }
    pub(crate) fn write_diagnostic_parts(&self, parts: &[&[u8]]) {
        let mode = self.mode();
        if let Some(buffer) = self.selected().filter(|buffer| {
            (mode.root_buffered() && buffer.reader && buffer.enabled())
                || (mode == Mode::None && buffer.reader_retry_pending())
        }) {
            self.start();
            if buffer.prepare_reader_output() {
                // GNU formats the suppression while the reader's diagnostic
                // is pending and writes that suppression in its place.
                self.warn_spool_unavailable();
                return;
            }
        }
        self.write_parts(true, parts);
    }
    pub(crate) fn write_option_notice(&self, message: &[u8]) {
        if crate::native::has_modules() && self.current().is_none() {
            let _ = rmake_linux::native::flush_stream(true);
        }
        self.write_parts(
            true,
            &[self.0.program.borrow().as_slice(), b": ", message, b"\n"],
        );
    }

    fn join_mutex(&self, authentication: &[u8]) -> io::Result<Option<Coordination>> {
        // A failed open retires the previous lock before fatal output is
        // drained. A bad authentication prefix is only a notice.
        Coordination::join(authentication).inspect_err(|_| self.clear())
    }

    fn select_mutex(&self, mut provider: Coordination) {
        let mut selected = self.0.coordination.borrow_mut();
        if let Some(previous) = selected.as_mut() {
            provider.preserve_named_path_from(previous);
        }
        *selected = Some(provider);
    }

    pub fn decode_mutex(&self, authentication: &[u8]) -> io::Result<()> {
        match self.join_mutex(authentication)? {
            Some(provider) => self.select_mutex(provider),
            None => {
                let message = crate::usage::invalid_sync_mutex(authentication);
                self.write_parts(
                    true,
                    &[self.0.program.borrow().as_slice(), b": ", &message, b"\n"],
                );
            }
        }
        Ok(())
    }
    pub fn setup(&self, authentication: Option<&[u8]>) -> io::Result<Option<Vec<u8>>> {
        if !self.mode().root_buffered() {
            return Ok(authentication.map(<[u8]>::to_vec));
        }
        // Active setup opens the pathname again, even if a completed
        // source already selected the same authentication.
        let provider = if let Some(auth) = authentication {
            match self.join_mutex(auth)? {
                Some(provider) => provider,
                None => {
                    self.decode_mutex(auth)?;
                    self.clear();
                    return Ok(None);
                }
            }
        } else {
            match Coordination::create() {
                Ok(provider) => provider,
                Err(error) => {
                    let Some(path) = error.creation_path else {
                        return Err(error.error);
                    };
                    // Reporting a failed named lock can itself require a
                    // reader spool. If that fails, report its diagnostic and
                    // the suppression requested by both output attempts.
                    let suppressed = self.current().is_some_and(|buffer| {
                        buffer.prepare(false);
                        !buffer.enabled()
                    });
                    if suppressed {
                        self.warn_spool_unavailable();
                    } else {
                        self.write_option_notice(&temporary_creation_message(&path, &error.error));
                    }
                    return Ok(None);
                }
            }
        };
        let auth = provider.authentication().to_vec();
        self.select_mutex(provider);
        Ok(Some(auth))
    }
    pub fn clear(&self) {
        self.0.coordination.borrow_mut().take();
    }
    pub fn warning(&self, bytes: &[u8]) {
        self.start();
        plain(
            true,
            &[self.0.program.borrow().as_slice(), b": ", bytes, b"\n"].concat(),
        );
    }
    fn warning_from_catalog(&self, key: &'static std::ffi::CStr) {
        let message =
            rmake_linux::messages::lookup_static(key).unwrap_or_else(|_| key.to_bytes().to_vec());
        self.warning(&message);
    }
    fn warn_spool_unavailable(&self) {
        self.warning_from_catalog(c"cannot open output-sync lock file, suppressing output-sync.");
    }
    fn disable(&self) {
        self.0.mode.set(Mode::None);
        self.clear();
    }
}

pub(crate) fn temporary_creation_message(path: &Path, error: &io::Error) -> Vec<u8> {
    use rmake_core::messages::Argument::Bytes;
    let path = path.as_os_str().as_bytes();
    let detail = rmake_linux::filesystem::source_error_detail(error);
    rmake_linux::messages::render_format(
        c"cannot create temporary file %s: %s",
        &[Bytes(path), Bytes(&detail)],
    )
    .unwrap_or_else(|_| {
        [
            b"cannot create temporary file ".as_slice(),
            path,
            b": ",
            &detail,
        ]
        .concat()
    })
}

/// The process owns final output across constructor errors and logical rereads.
/// Recipe spools and successive interpreters may share the controller, but only
/// this outer owner closes the process directory trace.
pub struct ProcessOutput(Controller);
impl ProcessOutput {
    pub fn finish(&self) {
        self.0.finish_directory();
    }
}
impl Drop for ProcessOutput {
    fn drop(&mut self) {
        self.finish();
    }
}

#[derive(Clone)]
pub struct Owner {
    pub target: Vec<u8>,
    pub before: Option<std::time::SystemTime>,
    pub phony: bool,
    reaped: bool,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum SpoolFailure {
    Terminal,
    ReaderTemporaryFile { retry_pending: bool },
}

pub struct Buffer {
    controller: Controller,
    enabled: Cell<bool>,
    reader: bool,
    spool: RefCell<Option<Spool>>,
    failure: Cell<Option<SpoolFailure>>,
    owner: RefCell<Option<Owner>>,
    reaped: Cell<bool>,
}

impl Buffer {
    pub fn set_owner(&self, target: &[u8], before: Option<std::time::SystemTime>, phony: bool) {
        if self.owner.borrow().is_some() {
            return;
        }
        self.owner.replace(Some(Owner {
            target: target.to_vec(),
            before,
            phony,
            reaped: self.reaped.get(),
        }));
    }
    pub fn child_reaped(&self, reaped: bool) {
        self.reaped.set(reaped);
        if let Some(owner) = self.owner.borrow_mut().as_mut() {
            owner.reaped = reaped;
        }
    }
    pub fn has_spool(&self) -> bool {
        self.spool.borrow().is_some()
    }
    pub fn enabled(&self) -> bool {
        self.enabled.get()
    }
    pub fn set_enabled(&self, enabled: bool) {
        self.enabled.set(enabled);
    }
    pub(crate) fn failed_to_buffer_reader_output(&self) -> bool {
        matches!(
            self.failure.get(),
            Some(SpoolFailure::ReaderTemporaryFile { .. })
        )
    }
    fn reader_retry_pending(&self) -> bool {
        self.failure.get()
            == Some(SpoolFailure::ReaderTemporaryFile {
                retry_pending: true,
            })
    }
    fn prepare_reader_output(&self) -> bool {
        self.prepare_spool(true, true)
    }
    fn prepare(&self, retry_reader: bool) -> bool {
        self.prepare_spool(retry_reader, false)
    }
    /// Report a temporary-file creation failure from this attempt.
    fn prepare_spool(&self, retry_reader: bool, allow_pending_retry: bool) -> bool {
        let retrying = allow_pending_retry && self.reader_retry_pending();
        if (self.failure.get().is_some() && !retrying) || self.spool.borrow().is_some() {
            return false;
        }
        if retrying {
            self.failure.set(Some(SpoolFailure::ReaderTemporaryFile {
                retry_pending: false,
            }));
        }
        match Spool::new() {
            Ok(spool) => {
                self.spool.replace(Some(spool));
                self.enabled.set(true);
                false
            }
            Err(error) => {
                let creation_failed = error.creation_path.is_some();
                if !retrying {
                    let failure = if retry_reader && creation_failed {
                        // Closing the reader spool precedes disabling the
                        // global mode, so its next write can try once more.
                        SpoolFailure::ReaderTemporaryFile {
                            retry_pending: self.controller.mode().root_buffered(),
                        }
                    } else {
                        SpoolFailure::Terminal
                    };
                    self.failure.set(Some(failure));
                }
                self.enabled.set(false);
                if let Some(path) = error.creation_path {
                    self.controller
                        .warning(&temporary_creation_message(&path, &error.error));
                }
                self.controller.warn_spool_unavailable();
                self.controller.disable();
                creation_failed
            }
        }
    }
    pub fn write(&self, error: bool, bytes: &[u8]) {
        self.prepare(self.reader && !error);
        if let Some(spool) = self.spool.borrow().as_ref() {
            let _ = spool.write(error, bytes);
        } else {
            plain(error, bytes);
        }
    }
    pub fn child_spool(&self) -> Option<Ref<'_, Spool>> {
        if !self.enabled() {
            return None;
        }
        self.prepare(self.reader && self.controller.mode().root_buffered());
        Ref::filter_map(self.spool.borrow(), Option::as_ref).ok()
    }
    // The caller temporarily held direct expansion output while the
    // interpreter was borrowed. It has no recipe lock or directory frame.
    pub fn replay_direct(&self) {
        if let Some(spool) = self.spool.borrow().as_ref() {
            let _ = spool.dump(None, &mut |_| {}, &mut report_spool_error);
        }
    }

    /// Closing inherited output before -C must not open the process
    /// trace. The first output in the selected directory can still open it.
    pub fn finish_startup(&self) {
        self.dump_with(Controller::spool_frame);
    }

    pub fn dump(&self) {
        self.dump_with(Controller::dump_frame);
    }

    fn dump_with(&self, frame: fn(&Controller, bool, &mut bool)) {
        let mut active = false;
        let mut directory = |entering| frame(&self.controller, entering, &mut active);
        let error = {
            let spool = self.spool.borrow();
            let provider = self.controller.0.coordination.borrow();
            spool.as_ref().and_then(|spool| {
                spool
                    .dump(provider.as_ref(), &mut directory, &mut report_spool_error)
                    .err()
            })
        };
        if let Some(error) = error {
            if rmake_linux::signals::pending().is_some() {
                if let Some(owner) = self.owner.borrow().as_ref().filter(|owner| owner.reaped) {
                    self.controller
                        .0
                        .interrupted_owner
                        .replace(Some(owner.clone()));
                }
                // A fatal handler abandons the interrupted dump. Replaying the
                // spool would expose output GNU never emitted on this path.
                self.spool.borrow_mut().take();
                self.enabled.set(false);
                return;
            }
            if rmake_linux::signals::pending().is_none() {
                let detail = rmake_linux::filesystem::source_error_detail(&error);
                plain(true, &[b"fcntl(): ".as_slice(), &detail, b"\n"].concat());
                self.controller.warning_from_catalog(
                    c"warning: Cannot acquire output lock, disabling output sync.",
                );
            }
            self.controller.clear();
            if let Some(spool) = self.spool.borrow().as_ref() {
                let _ = spool.dump(None, &mut directory, &mut report_spool_error);
            }
        }
    }
}

fn report_spool_error(operation: &str, error: &io::Error) {
    let detail = rmake_linux::filesystem::source_error_detail(error);
    plain(
        true,
        &[operation.as_bytes(), b": ", &detail, b"\n"].concat(),
    );
}

fn plain(error: bool, bytes: &[u8]) {
    plain_parts(error, &[bytes]);
}

fn plain_parts(error: bool, parts: &[&[u8]]) {
    if error {
        let mut stream = io::stderr().lock();
        let _ = parts.iter().try_for_each(|bytes| stream.write_all(bytes));
        let _ = stream.flush();
    } else {
        stdout_parts(parts);
    }
}

pub(crate) fn stdout_parts(parts: &[&[u8]]) {
    write_stdout_parts(parts);
    let _ = rmake_linux::native::flush_stream(false);
}

pub(crate) fn write_stdout_parts(parts: &[&[u8]]) {
    let _ = parts
        .iter()
        .try_for_each(|bytes| rmake_linux::output::write_standard(false, bytes));
}

/// Preserve output preceding a constructor failure without imposing scope-stack
/// semantics on the scheduler's global output context.
pub struct Construction {
    controller: Controller,
    buffer: Option<Rc<Buffer>>,
    armed: bool,
}
impl Construction {
    pub fn new(controller: Controller, buffer: Option<Rc<Buffer>>) -> Self {
        Self {
            controller,
            buffer,
            armed: true,
        }
    }
    pub fn disarm(&mut self) {
        self.armed = false;
    }
    pub fn replace_buffer(&mut self, buffer: Option<Rc<Buffer>>) {
        self.buffer = buffer;
    }
}
impl Drop for Construction {
    fn drop(&mut self) {
        if self.armed && rmake_linux::signals::pending().is_none() {
            self.controller.select(None);
            if let Some(buffer) = &self.buffer {
                buffer.finish_startup();
            }
        }
    }
}

#[cfg(test)]
mod directory_tests {
    use super::*;

    #[test]
    fn automatic_policy_uses_published_startup_context_and_live_silence() {
        let output = Controller::new(Mode::None, b"make");
        assert!(!output.should_report_directory());
        output.set_changed_directory(true);
        assert!(output.should_report_directory());
        output.set_directory_policy(DirectoryChoice::Automatic, true);
        assert!(!output.should_report_directory());
        output.set_directory_policy(DirectoryChoice::On, true);
        assert!(output.should_report_directory());
        output.set_changed_directory(false);
        output.set_recursive(true);
        output.set_directory_policy(DirectoryChoice::Automatic, false);
        assert!(output.should_report_directory());
        output.set_directory_policy(DirectoryChoice::Off, false);
        assert!(!output.should_report_directory());
    }

    #[test]
    fn directory_close_is_idempotent_and_finalizer_output_cannot_reopen_it() {
        let output = Controller::new(Mode::None, b"make");
        output.set_directory_policy(DirectoryChoice::On, false);
        output.start();
        assert_eq!(output.0.directory_trace.get(), ProcessTrace::Entered);
        // Leave is owed even when later policy suppresses new entries.
        output.set_directory_policy(DirectoryChoice::Off, false);
        output.process_lifetime().finish();
        assert_eq!(output.0.directory_trace.get(), ProcessTrace::Closed);
        output.set_directory_policy(DirectoryChoice::On, false);
        output.start();
        output.process_lifetime().finish();
        assert_eq!(output.0.directory_trace.get(), ProcessTrace::Closed);
    }

    #[test]
    fn closing_inherited_output_leaves_process_trace_unopened() {
        let output = Controller::new(Mode::Target, b"make");
        output.set_directory_policy(DirectoryChoice::On, false);
        for mode in [Mode::None, Mode::Recurse] {
            output.set_mode(mode);
            let mut framed = false;
            output.spool_frame(true, &mut framed);
            assert_eq!(framed, mode == Mode::None);
            output.spool_frame(false, &mut framed);
            assert_eq!(output.0.directory_trace.get(), ProcessTrace::NotEntered);
        }
        output.start();
        assert_eq!(output.0.directory_trace.get(), ProcessTrace::Entered);
        output.process_lifetime().finish();
    }

    #[test]
    fn retained_spool_frames_survive_live_none_and_observe_current_policy() {
        let output = Controller::new(Mode::Target, b"make");
        output.set_directory_policy(DirectoryChoice::On, false);
        output.set_mode(Mode::None);
        let mut framed = false;
        output.dump_frame(true, &mut framed);
        assert!(framed);
        assert_eq!(output.0.directory_trace.get(), ProcessTrace::Entered);
        output.set_directory_policy(DirectoryChoice::Off, false);
        output.dump_frame(false, &mut framed);
        output.dump_frame(true, &mut framed);
        assert!(!framed);
        output.set_directory_policy(DirectoryChoice::On, false);
        output.set_mode(Mode::Recurse);
        output.dump_frame(true, &mut framed);
        assert!(!framed);
        output.set_mode(Mode::None);
        output.process_lifetime().finish();
        output.dump_frame(true, &mut framed);
        assert!(!framed);
    }

    #[test]
    fn synchronized_frames_do_not_open_a_process_trace() {
        let output = Controller::new(Mode::Target, b"make");
        output.set_directory_policy(DirectoryChoice::On, false);
        output.start();
        assert_eq!(output.0.directory_trace.get(), ProcessTrace::NotEntered);
        let mut framed = false;
        output.dump_frame(true, &mut framed);
        assert!(framed);
        output.set_directory_policy(DirectoryChoice::Off, false);
        output.dump_frame(false, &mut framed);
        assert_eq!(output.0.directory_trace.get(), ProcessTrace::NotEntered);
        output.process_lifetime().finish();
        output.set_directory_policy(DirectoryChoice::On, false);
        output.dump_frame(true, &mut framed);
        assert!(!framed);
    }
}
