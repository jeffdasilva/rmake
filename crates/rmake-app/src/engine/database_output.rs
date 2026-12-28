// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright 2026 Jeff DaSilva

//! Database diagnostics consume retained state, never repeat interpreter effects.
use super::*;
use rmake_core::database::{
    self, AutomaticVariables, DatabaseView, DirectoryState, DirectoryView, FileStatus, FileTime,
    FileView, HashStats,
};
use rmake_core::file_records::FileRecordEntry;
use rmake_core::variables::Variable;

const PRESENTATION: database::Presentation<'static> = database::Presentation::localized(
    &rmake_linux::database_numeric::Formatting,
    rmake_linux::messages::lookup_static,
);

struct FileSnapshot<'a> {
    view: FileView<'a>,
    timestamp: Option<Vec<u8>>,
    also_make: Vec<&'a [u8]>,
    automatic: Option<Vec<(&'a [u8], &'a Variable)>>,
    automatic_stats: HashStats,
}

struct ExpandedPrerequisiteRecord {
    dependencies: Option<Vec<Dependency>>,
    explicit_stem_prepared: bool,
}

/// A recipe can request `-p` after prerequisite expansion. Preserve the
/// visited record so printing never expands the rule or repeats effects.
#[derive(Default)]
pub(super) struct ExpandedPrerequisites {
    targets: HashMap<Vec<u8>, ExpandedPrerequisiteRecord>,
    branches: HashMap<Vec<u8>, HashMap<usize, ExpandedPrerequisiteRecord>>,
}

impl ExpandedPrerequisites {
    pub(super) fn dependencies_mut(
        &mut self,
        target: &[u8],
        branch: Option<usize>,
    ) -> Option<&mut Vec<Dependency>> {
        let record = if let Some(ordinal) = branch {
            self.branches.get_mut(target)?.get_mut(&ordinal)
        } else {
            self.targets.get_mut(target)
        }?;
        record.dependencies.as_mut()
    }

    fn get(&self, target: &[u8], branch: Option<usize>) -> Option<&ExpandedPrerequisiteRecord> {
        if let Some(ordinal) = branch {
            self.branches.get(target)?.get(&ordinal)
        } else {
            self.targets.get(target)
        }
    }
}

impl database::FileNames for Engine {
    fn resolve<'a>(&'a self, name: &'a [u8]) -> &'a [u8] {
        self.resolved_name_ref(name)
    }

    fn prerequisite<'a>(&'a self, parent: &[u8], name: &'a [u8]) -> &'a [u8] {
        // A tentative VPATH merge leaves the old record's name intact.
        // Only a visited edge follows the merge. A permanent GPATH rename
        // instead changes the name visible through every reference.
        if let Some(destination) = self.aliases.merge_destination(name)
            && self.file_traversals.visit(parent).is_none()
            && !self.file_traversals.has_outcome(parent)
        {
            // This edge still points to the original record. Its GPATH
            // name was set by the first merge, before any later search.
            if self.gpath_match(name, destination) {
                destination
            } else {
                name
            }
        } else {
            self.resolved_name_ref(name)
        }
    }
}

impl Engine {
    pub(super) fn retain_expanded_prerequisites(
        &mut self,
        target: &[u8],
        branch: Option<usize>,
        dependencies: Option<&[Dependency]>,
        explicit_stem_prepared: bool,
    ) {
        if dependencies.is_none() && !explicit_stem_prepared {
            return;
        }
        let captured = self
            .database_expanded_prerequisites
            .get_or_insert_with(Box::default);
        let record = ExpandedPrerequisiteRecord {
            dependencies: dependencies.map(<[Dependency]>::to_vec),
            explicit_stem_prepared,
        };
        if let Some(ordinal) = branch {
            captured
                .branches
                .entry(target.to_vec())
                .or_default()
                .insert(ordinal, record);
        } else {
            captured.targets.insert(target.to_vec(), record);
        }
    }

    pub(super) fn expanded_prerequisites_mut(
        &mut self,
        target: &[u8],
        branch: Option<usize>,
    ) -> Option<&mut Vec<Dependency>> {
        self.database_expanded_prerequisites
            .as_mut()?
            .dependencies_mut(target, branch)
    }

    pub(super) fn database_stem_prepared(&self, target: &[u8], branch: Option<usize>) -> bool {
        self.database_expanded_prerequisites
            .as_ref()
            .and_then(|captured| captured.get(target, branch))
            .is_some_and(|record| record.explicit_stem_prepared)
    }

    pub(super) fn record_explicit_stem_lookup(&mut self) {
        if let Some(history) = self.database.database_history() {
            history.intern(b".SUFFIXES");
        }
        self.database.file_records.insert(b".SUFFIXES");
    }

    /// Acquiring the post-read special-file policy is one semantic lookup
    /// phase, independent of later cached flag tests during graph traversal.
    pub(super) fn record_database_file_policy(&mut self, last_lookup: Option<&[u8]>) {
        self.database_file_policy_prepared = true;
        if let Some(history) = self.database.database_history() {
            for name in [
                b".PRECIOUS".as_slice(),
                b".LOW_RESOLUTION_TIME",
                b".PHONY",
                b".NOTINTERMEDIATE",
                b".INTERMEDIATE",
                b".SECONDARY",
                b".EXPORT_ALL_VARIABLES",
                b".IGNORE",
                b".SILENT",
                b".NOTPARALLEL",
            ] {
                history.record_file_lookup(name);
                if Some(name) == last_lookup {
                    break;
                }
            }
        }
    }

    pub(super) fn print_database(&self) {
        if !self.output.database_requested() || self.database_dumped.replace(true) {
            return;
        }
        self.output.print_compatibility_header(true);
        if crate::native::has_modules() {
            let _ = rmake_linux::native::flush_stream(false);
        }
        let mut output = rmake_linux::output::Stdout::default();
        let result = self.write_database(&mut output);
        if let Err(error) = result
            && !output.failed()
        {
            self.stderr(&[b"write error: ".as_slice(), os_error(&error).as_bytes()].concat());
        }
    }

    fn recreated_visited_goal_source(&self, entry: FileRecordEntry<'_>, canonical: &[u8]) -> bool {
        if self.merged_goal_reports.is_empty() || entry.lookup_name == canonical {
            return false;
        }
        // The queue still names the retired source. The file table can now
        // hold a different owner at the same spelling.
        self.database.file_records.moved_lookup_id_at_snapshot(entry.lookup_name)
            .is_some_and(|queued| {
                queued != entry.id
                    && matches!(self.merged_goal_reports.get(&queued),
                                Some(MergedGoalReport::CompletedVisitedSource(name)) if name == canonical)
            })
    }

    fn write_database(&self, output: &mut impl Write) -> io::Result<()> {
        let history = self
            .database
            .database_history()
            .expect("startup database history");
        let moved_original_names: HashSet<_> = self
            .moved_archives
            .values()
            .map(|owner| owner.original.as_slice())
            .collect();
        let archive_reads = self.archive_reads.borrow();
        let permanent_archive_original_names: HashSet<_> = archive_reads
            .iter()
            .flat_map(|reads| reads.permanent_containers.values().map(Vec::as_slice))
            .collect();
        let mut snapshots = Vec::new();
        for entry in self.database.file_records.entries() {
            let moved = self.moved_archives.get(&entry.id);
            let name = if moved.is_some() {
                entry.lookup_name
            } else {
                entry.logical_name
            };
            if self.options.no_rules && history.is_builtin_file(name) {
                continue;
            }
            let head = self.database.rules.get(name);
            if let Some(branches) = head.and_then(|rule| rule.double_colon.as_ref()) {
                for (ordinal, rule) in branches.iter().enumerate() {
                    snapshots.push(self.database_file(name, Some(rule), Some(ordinal))?);
                }
            } else {
                let mut snapshot = self.database_file(name, head, None)?;
                if snapshot.view.updated
                    && matches!(
                        self.merged_goal_reports.get(&entry.id),
                        Some(MergedGoalReport::UnattemptedDestination)
                    )
                {
                    // Rehash copied the completed source's updated flag and
                    // locals, leaving the destination's result and stem intact.
                    snapshot.view.stem = None;
                    snapshot.view.status = FileStatus::Unattempted;
                }
                if let Some(owner) = moved {
                    snapshot.view.name = entry.logical_name;
                    snapshot.view.command_line = owner.command_goal;
                    if let Some(variables) = snapshot.view.local_scope {
                        snapshot.automatic =
                            Some(variables.database_file_definitions_with_scope(
                                snapshot.view.target_variables,
                            ));
                    }
                } else {
                    let canonical = self.aliases.resolve(name);
                    if permanent_archive_original_names.contains(name)
                        || self.recreated_visited_goal_source(entry, canonical)
                        || self.database.is_recreated_file_head_name(name, canonical)
                    {
                        snapshot.view.command_line = false;
                        snapshot.view.preserve_name = true;
                    } else if moved_original_names.contains(name) {
                        snapshot.view.command_line = false;
                    }
                }
                snapshots.push(snapshot);
            }
        }
        let files: Vec<_> = snapshots
            .iter()
            .map(|snapshot| {
                let mut view = snapshot.view;
                view.also_make = &snapshot.also_make;
                if let Some(timestamp) = snapshot.timestamp.as_deref() {
                    view.time = FileTime::Formatted(timestamp);
                }
                if let Some(definitions) = snapshot.automatic.as_deref() {
                    view.local_variables = Some(definitions);
                    view.automatic_variables = Some(AutomaticVariables {
                        definitions,
                        stats: snapshot.automatic_stats,
                    });
                }
                view
            })
            .collect();
        let filesystem = self.filesystem.borrow();
        let observations: HashMap<_, _> = filesystem
            .database_directories()
            .map(|directory| (directory.name, directory))
            .collect();
        let directory_names = history.directory_names();
        let directories: Vec<_> = directory_names
            .iter()
            .filter_map(|name| {
                let observation = observations.get(name.as_slice())?;
                Some(DirectoryView {
                    name,
                    state: match (observation.identity, observation.contents) {
                        (None, _) => DirectoryState::Missing,
                        (Some((device, inode)), Some(contents)) if contents.opened => {
                            DirectoryState::Enumerated {
                                device: device as i64,
                                inode: inode as i64,
                                files: contents.files,
                                impossible: contents.impossible,
                                complete: !contents.stream_open,
                            }
                        }
                        (Some((device, inode)), _) => DirectoryState::Unopened {
                            device: device as i64,
                            inode: inode as i64,
                        },
                    },
                })
            })
            .collect();
        let general_vpath: Vec<_> = self.vpath_dirs.iter().map(Vec::as_slice).collect();
        PRESENTATION.open(output, &rmake_linux::clock::current_ctime()?)?;
        history.with_string_cache(|string_cache| {
            PRESENTATION.contents(
                output,
                DatabaseView {
                    database: &self.database,
                    variable_stats: history.variable_stats(),
                    directories: &directories,
                    files: &files,
                    file_stats: history.file_stats(),
                    general_vpath: &general_vpath,
                    string_cache,
                },
                Some(self),
            )
        })?;
        PRESENTATION.close(output, &rmake_linux::clock::current_ctime()?)?;
        output.flush()
    }

    fn database_file<'a>(
        &'a self,
        name: &'a [u8],
        rule: Option<&'a Rule>,
        branch: Option<usize>,
    ) -> io::Result<FileSnapshot<'a>> {
        let is_head = branch.is_none_or(|ordinal| ordinal == 0);
        let branch_key = branch.map(|ordinal| (name.to_vec(), ordinal));
        let detached_head = is_head && self.database.has_detached_file_head(name);
        let variables = if detached_head {
            // The canonical hash entry owns a different table from the head
            // selected by eager declarations.
            None
        } else if let Some(key) = &branch_key {
            self.database_branch_contexts.get(key)
        } else {
            self.database_contexts.get(name)
        }
        .or_else(|| {
            if is_head && !detached_head {
                self.target_contexts.get(name)
            } else {
                None
            }
        });
        let mut view = FileView::unchecked(name, rule);
        if branch.is_none()
            && rule.is_some_and(|rule| rule.default_recipe)
            && rmake_core::filenames::archive_parts(name).is_none()
            && !self.aliases.contains_source_or_destination(name)
        {
            // Borrowing .DEFAULT's commands does not declare this file.
            view.is_target = false;
        }
        if let Some(captured) = &self.database_expanded_prerequisites {
            view.expanded_prerequisites = captured
                .get(name, branch)
                .and_then(|record| record.dependencies.as_deref());
        }
        let secondary_snapshot = rule.is_some_and(|rule| rule.secondary.is_some())
            && self.database_expanded_prerequisites.is_some();
        if view.expanded_prerequisites.is_none()
            && !secondary_snapshot
            && let Some(leaves) = &self.prebound_leaves
            && !leaves.unvisited.is_empty()
            && self.file_traversals.visit(name).is_none()
            && !self.file_traversals.has_outcome(name)
        {
            view.expanded_prerequisites = leaves
                .unvisited
                .get(name)
                .and_then(|branches| branches.get(&branch))
                .map(Vec::as_slice);
        }
        view.double_colon |= branch.is_some();
        // A selected implicit group establishes each peer as a target,
        // even when a query stops before its recipe can run.
        view.phony = self.database_file_policy_prepared && self.special(b".PHONY", name, false);
        view.is_target |= view.phony || self.inferred_peer_flags.contains_key(name);
        view.precious =
            self.database_file_policy_prepared && self.special_for_rule(b".PRECIOUS", name);
        view.command_line = is_head
            && self.options.goals.iter().any(|goal| {
                let original = self
                    .prebound_leaves
                    .as_ref()
                    .and_then(|leaves| leaves.original.get(goal))
                    .map_or(goal.as_slice(), |binding| binding.name.as_slice());
                // A discarded VPATH spelling and a newly entered file
                // can display the same name. Only the old file was queued.
                if self.discarded_recipe_owner(goal).is_some() {
                    original == name
                } else {
                    self.resolved_name_ref(original) == self.resolved_name_ref(name)
                }
            });
        view.dont_care = self
            .database_fatal_optional_visits
            .borrow()
            .iter()
            .any(|owner| owner == name);
        view.builtin = self
            .database
            .database_history()
            .is_some_and(|history| history.is_builtin_file(name));
        view.implicit_tried = self.database_implicit.contains(name)
            || branch_key
                .as_ref()
                .is_some_and(|key| self.database_branch_implicit.contains(key));
        view.stem = rule
            .and_then(|rule| rule.stem.as_deref())
            .or_else(|| variables.and_then(VariableStore::local_automatic_stem));
        let no_intermediates = self.intermediate_policy.no_intermediates;
        let named_intermediate = self.special(b".INTERMEDIATE", name, false);
        let named_secondary = self.special(b".SECONDARY", name, false);
        let selected_intermediate = self.intermediates.contains(name);
        let visit = self.file_traversals.visit(name);
        let initial_presence = visit.and_then(|visit| visit.existing_intermediate);
        let inspected_intermediate =
            branch.is_none() && visit.is_some_and(|visit| visit.searched_as_intermediate);
        let existing_intermediate = initial_presence == Some(true);
        let existing_inferred_leaf =
            existing_intermediate && rule.is_none() && !named_intermediate && !named_secondary;
        let rule_not_intermediate = self.special_for_rule(b".NOTINTERMEDIATE", name)
            || (no_intermediates
                && selected_intermediate
                && branch.is_none()
                && rule.is_some_and(|rule| rule.implicit_pattern.is_some()));
        // Attachment can give a named intermediate the global marker as well.
        view.intermediate = inspected_intermediate
            || (selected_intermediate
                && !existing_inferred_leaf
                && (!rule_not_intermediate || named_intermediate || named_secondary))
            || (!detached_head
                && named_intermediate
                && if branch.is_none() {
                    !existing_intermediate
                } else {
                    // A declared double-colon chain shares its first physical
                    // observation. Finding an existing file clears the mark.
                    !self.remaking
                        && !self.parallel_graph()
                        && !MakefileModes::from_options(&self.options).active()
                        && self.database.has_plain_double_colon_rules(name)
                        && rule.is_some_and(|rule| {
                            rule.implicit_pattern.is_none() && !rule.default_recipe
                        })
                        && !self.aliases.contains_source_or_destination(name)
                        && self.assumed_time(name).is_none()
                        && rmake_core::filenames::archive_parts(name).is_none()
                        && self
                            .double_colon_before
                            .get(name)
                            .is_none_or(Option::is_none)
                });
        // Empty special targets apply to the heads present during the read.
        // Built-in suffix rules enter the file table in a separate phase.
        let read_time_head = is_head
            && (no_intermediates || self.intermediate_policy.all_secondary)
            && if view.builtin {
                name == b".SUFFIXES"
                    || rmake_core::parser::words(rmake_core::parser::DEFAULT_SUFFIXES)
                        .any(|suffix| suffix == name)
            } else {
                name == b".DEFAULT" || self.intermediate_policy.read_time_file(name)
            };
        view.not_intermediate = rule_not_intermediate
            || (no_intermediates && read_time_head && !named_secondary && !named_intermediate);
        view.secondary = named_secondary
            || (!no_intermediates
                && !rule_not_intermediate
                && match &branch_key {
                    Some(key) => self.database_branch_secondary.contains(key),
                    None => self.database_secondary.contains(name),
                });
        let mut also_make = Vec::new();
        if let Some(rule) = rule
            && let Some(group) = rule.group.as_deref()
        {
            also_make.extend(
                group
                    .targets
                    .iter()
                    .rev()
                    .filter(|peer| {
                        rule.implicit_pattern.is_none()
                            || self.resolved_name_ref(peer) != self.resolved_name_ref(name)
                    })
                    .map(Vec::as_slice),
            );
        }
        if is_head {
            view.target_variables = self.database.target_scopes.get(name);
        }
        let outcome = if let Some(key) = &branch_key {
            self.database_branch_outcomes.get(key)
        } else {
            self.file_traversals.outcome(name)
        };
        if inspected_intermediate && outcome.is_none() {
            // Timestamp inspection alone does not confer secondary status.
            view.secondary = named_secondary;
        }
        if let Some(leaf) = outcome.and_then(|outcome| outcome.database_assumed_old_vpath_leaf) {
            view.implicit_tried |= matches!(leaf, AssumedOldVpathLeaf::Unruled);
            view.secondary |= !no_intermediates;
        }
        let observed = self.path_observations.get(name);
        let times = self.database_times.borrow();
        // Sequential branches keep separate update results, then share the
        // final file timestamp once the last declared branch has completed.
        let shared_time = branch
            .and_then(|_| self.database.rules.get(name))
            .and_then(|head| head.double_colon.as_ref())
            .filter(|branches| branches.len() > 1)
            .filter(|branches| {
                self.database_branch_outcomes
                    .contains_key(&(name.to_vec(), branches.len() - 1))
            })
            .and_then(|_| self.file_traversals.outcome(name));
        let timestamp_outcome = if detached_head {
            self.file_traversals.outcome(name).or(outcome)
        } else {
            shared_time.or(outcome)
        };
        let peer_time =
            branch.and_then(|ordinal| self.database_group_peer_times.get(name)?.get(ordinal));
        // Publication sets the assumed age before the first visit, while
        // existing observations own the record's clock after a visit.
        let published_age = if let Some(assumptions) = &self.assumptions
            && branch.is_none()
            && !detached_head
            && timestamp_outcome.is_none()
            && observed.is_none()
            && !times.contains_key(name)
        {
            assumptions.published_age(name)
        } else {
            None
        };
        let (database_result, cached) = if let Some(GroupPeerTime::Observed(time)) = peer_time {
            (DatabaseResult::ObservedGroup, *time)
        } else {
            let result = timestamp_outcome
                .map_or(DatabaseResult::Outcome, |outcome| outcome.database_result);
            let retained = || times.get(name).copied().flatten();
            let outcome_time = || timestamp_outcome.and_then(|outcome| outcome.time);
            let cached = match result {
                _ if detached_head => outcome_time().or_else(retained),
                DatabaseResult::ObservedGroup if branch.is_some() => outcome_time(),
                DatabaseResult::ObservedGroup | DatabaseResult::ObservedDoubleColon => retained(),
                _ => outcome_time()
                    .or_else(|| {
                        observed
                            .and_then(|observation| observation.as_ref())
                            .and_then(|(_, time)| *time)
                    })
                    .or_else(retained)
                    .or(published_age),
            };
            (result, cached)
        };
        // An absent archive leaves its member's timestamp unchecked. A
        // stopping missing rule or a query that skipped the recipe keeps it.
        let archive_unchecked = cached.is_none()
            && timestamp_outcome.is_some_and(|outcome| {
                let retains_observation = database_result == DatabaseResult::MissingRuleStop
                    || (database_result == DatabaseResult::Outcome
                        && outcome.completion == CompletionTime::AssumeNew
                        && outcome.question_outdated
                        && !outcome.ran);
                (database_result == DatabaseResult::Outcome
                    && outcome.completion == CompletionTime::ArchiveUnknown)
                    || (retains_observation
                        && self
                            .archive_reads
                            .borrow()
                            .as_ref()
                            .is_some_and(|reads| reads.unchecked_member_times.contains(name)))
            });
        // Invocation-only ages live outside the filesystem timestamp range.
        // Print their logical GNU representation without passing those wide
        // sentinels through libc calendar conversion.
        let unchecked = archive_unchecked
            || matches!(peer_time, Some(GroupPeerTime::Unchecked))
            || (!matches!(
                database_result,
                DatabaseResult::ObservedGroup
                    | DatabaseResult::ObservedDoubleColon
                    | DatabaseResult::SimulatedRecipeCompletion
            ) && self.database_unchecked_times.borrow().contains(name));
        let timestamp = if unchecked {
            None
        } else if self
            .assumptions
            .as_ref()
            .is_some_and(|files| files.is_old_time(cached))
        {
            view.time = FileTime::Old;
            None
        } else if database_result.has_simulated_time()
            || self
                .assumptions
                .as_ref()
                .is_some_and(|files| files.is_new_time(cached))
        {
            Some(rmake_linux::clock::file_time(
                SystemTime::UNIX_EPOCH + Duration::new((1u64 << 34) - 1, 107_374_182),
            )?)
        } else {
            cached.map(rmake_linux::clock::file_time).transpose()?
        };
        // A reader failure can dump the database before a makefile remake
        // installs the source-open observation in the graph.
        let missing_source =
            self.makefile_names.is_empty() && self.database.makefile_open_missing(name);
        if !unchecked
            && !matches!(view.time, FileTime::Old)
            && (outcome.is_some()
                || observed.is_some()
                || times.contains_key(name)
                || view.phony
                || missing_source)
        {
            view.time = FileTime::Missing;
        }
        let globally_intermediate = self.intermediate_policy.all_secondary
            && (read_time_head || view.command_line || (is_head && name == b".SUFFIXES"))
            // Pattern flags attach after the global secondary policy has
            // already marked the read-time file. Both can remain visible.
            && !self.special(b".NOTINTERMEDIATE", name, false);
        // An unvisited record or a query that observed no file retains
        // its intermediate marker.
        // In grouped rules the reported time can stay unchecked after
        // a recipe changes the file, so use the update outcome as well.
        let intermediate_unvisited = outcome.is_none()
            && (matches!(view.time, FileTime::Unchecked)
                || (timestamp.is_none() && matches!(view.time, FileTime::Missing)));
        // An assumed-old completion has no physical observation that could
        // clear the intermediate bit set by the secondary declaration.
        let secondary_assumed_old = matches!(view.time, FileTime::Old);
        // A secondary file absent at its first observation keeps the
        // intermediate marker, even when its recipe creates it later.
        let secondary_missing = if branch.is_some() {
            self.double_colon_before
                .get(name)
                .is_some_and(Option::is_none)
        } else {
            initial_presence == Some(false)
                || outcome.is_some_and(|result| result.database_unobserved_group_peer)
        };
        if (named_secondary || globally_intermediate)
            && (intermediate_unvisited
                || secondary_assumed_old
                || secondary_missing
                || (self.options.question
                    && timestamp.is_none()
                    && matches!(view.time, FileTime::Missing)
                    && outcome.is_none_or(|outcome| !outcome.ran)))
        {
            view.intermediate = true;
        }
        if let Some(outcome) = outcome {
            if outcome.database_result == DatabaseResult::MergedVisitedFile {
                // The destination's own stem is separate from imported $*.
                view.stem = None;
            }
            let waiting_on_failed_recipe =
                outcome.database_result == DatabaseResult::InterruptedByParallelRecipeFailure;
            view.updated = !matches!(
                outcome.database_result,
                DatabaseResult::UnfinishedUpdate
                    | DatabaseResult::MissingRuleStop
                    | DatabaseResult::UnfinishedRecipeExpansion
                    | DatabaseResult::UnfinishedHeldRecipeInclude
            ) && !waiting_on_failed_recipe;
            view.status = if waiting_on_failed_recipe {
                FileStatus::DependenciesRunning
            } else if !view.updated {
                FileStatus::Unattempted
            } else if detached_head
                || outcome.database_result == DatabaseResult::MergedUnvisitedFile
            {
                // Rehash copies the updated flag onto the unvisited physical
                // destination and leaves its update result untouched.
                if outcome.database_result == DatabaseResult::MergedUnvisitedFile {
                    // Its file stem is separate from the source's recipe locals.
                    view.stem = None;
                }
                FileStatus::Unattempted
            } else if outcome.failed {
                FileStatus::Failed
            } else if outcome.question_outdated {
                FileStatus::Question
            } else {
                FileStatus::Success
            };
        } else if self.parallel_jobs.contains_key(name) {
            view.status = FileStatus::Running;
        } else if self.pending_rules.contains_key(name)
            || self.pending_double_colon.contains_key(name)
            || self.database_waiting_group_peers.contains(name)
        {
            view.status = FileStatus::DependenciesRunning;
        } else if !unchecked && published_age.is_some() && self.ignores_file_rules(name) {
            // A what-if assumption can replace the age, while the old-file
            // assumption still marks the record successfully updated.
            view.updated = true;
            view.status = FileStatus::Success;
        }
        let automatic = variables
            .map(|variables| {
                // A later branch or goal can change the head's named table.
                // Grouped recipes still have a separate head for each member.
                if branch.is_none()
                    || (is_head
                        && self.ordinary_include_open_times
                        && !self.aliases.contains_source_or_destination(name)
                        && rmake_core::filenames::archive_parts(name).is_none())
                {
                    variables.database_file_definitions_with_scope(view.target_variables)
                } else {
                    variables.database_file_definitions()
                }
            })
            .or_else(|| {
                view.target_variables
                    .map(|scope| scope.database_definitions().collect())
            });
        view.local_scope = variables;
        let automatic_stats = variables
            .and_then(VariableStore::database_stats)
            .or_else(|| view.target_variables.and_then(TargetScope::database_stats))
            .unwrap_or_default();
        Ok(FileSnapshot {
            view,
            timestamp,
            also_make,
            automatic,
            automatic_stats,
        })
    }
}

pub(super) fn print_startup(host: &startup_exit::Host) {
    if !host.output.database_requested() || host.database_dumped.replace(true) {
        return;
    }
    host.output.print_compatibility_header(true);
    let Some(history) = host.database.database_history() else {
        return;
    };
    let mut output = rmake_linux::output::Stdout::default();
    let result = (|| {
        PRESENTATION.open(&mut output, &rmake_linux::clock::current_ctime()?)?;
        let files: Vec<_> = host
            .database
            .file_records
            .entries()
            .map(|entry| {
                let name = entry.logical_name;
                let mut view = FileView::unchecked(name, host.database.rules.get(name));
                view.command_line = host.command_goals.contains(&entry.id);
                if host.database.makefile_open_missing(name) {
                    view.time = FileTime::Missing;
                }
                view
            })
            .collect();
        history.with_string_cache(|string_cache| {
            PRESENTATION.contents(
                &mut output,
                DatabaseView {
                    database: &host.database,
                    variable_stats: history.variable_stats(),
                    directories: &[],
                    files: &files,
                    file_stats: history.file_stats(),
                    general_vpath: &[],
                    string_cache,
                },
                None,
            )
        })?;
        PRESENTATION.close(&mut output, &rmake_linux::clock::current_ctime()?)?;
        output.flush()
    })();
    if let Err(error) = result
        && !output.failed()
    {
        host.output.write_parts(
            true,
            &[
                &host.program,
                b": write error: ",
                os_error(&error).as_bytes(),
                b"\n",
            ],
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::engine::ImplicitSearchEntry;

    fn engine() -> Engine {
        let launch = Engine::invocation(
            [OsString::from("-rR")],
            b"rmake",
            OsStr::new("rmake"),
            None,
            None,
        )
        .unwrap();
        Engine::from_invocation(launch, b"rmake".to_vec(), OsStr::new("rmake")).unwrap()
    }

    #[test]
    fn accepted_intermediate_search_is_retained_before_its_recipe_runs() {
        for (rules, children) in [
            ("%.out: marker.in ;\n", &[][..]),
            ("%.out: %.mid ;\n%.mid: marker.in ;\n", &["marker.mid"][..]),
            (
                "%.out: %.tmp ;\n%.tmp: %.mid ;\n%.mid: marker.in ;\n",
                &["marker.mid", "marker.tmp"][..],
            ),
        ] {
            let mut engine = engine();
            let source = format!("marker.in: ;\n{rules}");
            engine
                .database
                .read(source.as_bytes(), b"Makefile")
                .unwrap();
            let plan = engine
                .plan_implicit_update(b"marker.out", 0, ImplicitSearchEntry::GraphRoot)
                .unwrap()
                .unwrap();
            for (index, name) in children.iter().enumerate() {
                assert_eq!(
                    engine.database_implicit.contains(name.as_bytes()),
                    index + 1 < children.len(),
                    "{rules}: {name}",
                );
            }
            engine.install_implicit_plan(plan, ImplicitPlacement::Root);
            for name in std::iter::once("marker.out").chain(children.iter().copied()) {
                let snapshot = engine
                    .database_file(
                        name.as_bytes(),
                        engine.database.rules.get(name.as_bytes()),
                        None,
                    )
                    .unwrap();
                assert!(snapshot.view.implicit_tried, "{rules}: {name}");
                assert!(!snapshot.view.updated);
                assert!(engine.file_traversals.outcome(name.as_bytes()).is_none());
            }
            assert!(!engine.database_implicit.contains(b"marker.in".as_slice()));
        }
    }

    #[test]
    fn rejected_parent_does_not_retain_a_successful_speculative_child_search() {
        let mut engine = engine();
        engine
            .database
            .read(
                b"marker.in: ;\n\
                  %.out: %.mid %.absent ;\n%.mid: marker.in ;\n\
                  %.out: %.tmp ;\n%.tmp: marker.in ;\n",
                b"Makefile",
            )
            .unwrap();
        assert!(engine.resolve_implicit_at(b"marker.out", 0, false));
        assert!(engine.database_implicit.contains(b"marker.tmp".as_slice()));
        assert!(!engine.database_implicit.contains(b"marker.mid".as_slice()));
        assert!(!engine.database.rules.contains_key(b"marker.mid".as_slice()));
    }

    #[test]
    fn rejected_ancestor_keeps_the_children_of_an_accepted_intermediate() {
        let mut engine = engine();
        engine
            .database
            .read(
                b"marker.in: ;\n\
                  %.out: %.tmp %.absent ;\n%.tmp: %.mid ;\n%.mid: marker.in ;\n",
                b"Makefile",
            )
            .unwrap();
        assert!(
            engine
                .plan_implicit_update(b"marker.out", 0, ImplicitSearchEntry::GraphRoot)
                .unwrap()
                .is_none()
        );
        let descendant = b"marker.mid".as_slice();
        assert!(engine.database_implicit.contains(descendant));
        assert!(engine.record_is_target(descendant));
        assert!(engine.file_traversals.outcome(descendant).is_none());
        assert!(!engine.record_is_target(b"marker.tmp"));
        assert!(!engine.record_is_target(b"marker.out"));
    }

    #[test]
    fn detached_implicit_root_keeps_its_branch_marker_separate_from_children() {
        let mut engine = engine();
        engine
            .database
            .read(
                b"marker.in: ;\nmarker.out::\n\
                  %.out: %.mid ;\n%.mid: marker.in ;\n",
                b"Makefile",
            )
            .unwrap();
        let plan = engine
            .plan_implicit_update(b"marker.out", 0, ImplicitSearchEntry::DoubleColon(Some(0)))
            .unwrap()
            .unwrap();
        assert!(
            engine
                .install_implicit_plan(plan, ImplicitPlacement::DoubleColonRoot)
                .is_some()
        );
        assert!(engine.database_implicit.contains(b"marker.mid".as_slice()));
        assert!(!engine.database_implicit.contains(b"marker.out".as_slice()));
    }

    #[test]
    fn file_diagnostics_use_retained_times_and_do_not_change_logical_history() {
        let engine = engine();
        let name = b"/rmake-database-unit/never-created";
        let time = SystemTime::UNIX_EPOCH + Duration::new(1_600_000_000, 123_456_789);
        engine
            .database_times
            .borrow_mut()
            .insert(name.to_vec(), Some(time));
        let history = engine.database.database_history().unwrap();
        let before = (
            history.variable_stats(),
            history.file_stats(),
            engine.filesystem.borrow().generation(),
        );
        let snapshot = engine.database_file(name, None, None).unwrap();
        assert!(snapshot.timestamp.unwrap().ends_with(b".123456789"));
        assert!(!snapshot.view.updated);
        let after = (
            history.variable_stats(),
            history.file_stats(),
            engine.filesystem.borrow().generation(),
        );
        assert_eq!(before, after);
    }

    #[test]
    fn logical_assumed_ages_never_enter_wide_libc_calendar_conversion() {
        let mut engine = engine();
        engine.options.old_files = vec!["old".into()];
        engine.options.new_files = vec!["new".into()];
        engine.assumptions = assumptions::Files::from_options(&engine.options).unwrap();
        for name in [b"old".as_slice(), b"new"] {
            engine
                .database_times
                .borrow_mut()
                .insert(name.to_vec(), engine.assumed_time(name));
        }
        let old = engine.database_file(b"old", None, None).unwrap();
        assert!(matches!(old.view.time, FileTime::Old));
        assert!(old.timestamp.is_none());
        let new = engine.database_file(b"new", None, None).unwrap();
        assert!(new.timestamp.unwrap().ends_with(b".107374182"));
    }

    #[test]
    fn double_colon_views_borrow_their_own_completed_local_values() {
        let mut engine = engine();
        let mut head = engine.database.variables.with_target_scopes(&[]);
        head.define_literal(b"@", b"first", Origin::Automatic)
            .unwrap();
        head.define_literal(b"*", b"first-stem", Origin::Automatic)
            .unwrap();
        let mut branch = head.fresh_double_colon_scope(1);
        branch
            .define_literal(b"@", b"second", Origin::Automatic)
            .unwrap();
        branch
            .define_literal(b"*", b"second-stem", Origin::Automatic)
            .unwrap();
        engine.retain_database_context(b"target", Some(0), &head);
        engine.retain_database_context(b"target", Some(1), &branch);
        for (ordinal, expected, stem) in [
            (0, b"first".as_slice(), b"first-stem".as_slice()),
            (1, b"second", b"second-stem"),
        ] {
            let snapshot = engine
                .database_file(b"target", None, Some(ordinal))
                .unwrap();
            assert!(snapshot.view.double_colon);
            assert_eq!(snapshot.view.stem, Some(stem));
            assert_eq!(
                snapshot
                    .automatic
                    .unwrap()
                    .iter()
                    .find(|(name, _)| *name == b"@")
                    .unwrap()
                    .1
                    .raw_value(),
                expected
            );
        }
    }

    #[test]
    fn failed_branch_views_keep_separate_results_and_unqueried_command_time() {
        let mut engine = engine();
        engine.database_branch_outcomes.insert(
            (b"target".to_vec(), 0),
            Outcome {
                ran: true,
                failed: true,
                ..Outcome::default()
            },
        );
        engine.database_branch_outcomes.insert(
            (b"target".to_vec(), 1),
            Outcome {
                ran: true,
                ..Outcome::default()
            },
        );
        engine
            .database_times
            .borrow_mut()
            .insert(b"target".to_vec(), None);
        engine
            .database_unchecked_times
            .borrow_mut()
            .insert(b"target".to_vec());
        for ordinal in 0..2 {
            let snapshot = engine
                .database_file(b"target", None, Some(ordinal))
                .unwrap();
            assert!(snapshot.view.updated);
            assert!(matches!(snapshot.view.time, FileTime::Unchecked));
            assert!(matches!(
                (ordinal, snapshot.view.status),
                (0, FileStatus::Failed) | (1, FileStatus::Success)
            ));
        }
        assert!(
            engine
                .database_unchecked_times
                .borrow()
                .contains(b"target".as_slice())
        );
    }

    #[test]
    fn declaration_only_target_scope_retains_its_actual_table_statistics() {
        let mut engine = engine();
        engine
            .database
            .read(b"all: private DB_SCOPE = retained\nall:;\n", b"scope.mk")
            .unwrap();
        let snapshot = engine
            .database_file(b"all", engine.database.rules.get(b"all".as_slice()), None)
            .unwrap();
        assert!(
            snapshot
                .automatic
                .unwrap()
                .iter()
                .any(|(name, _)| *name == b"DB_SCOPE")
        );
        assert_eq!(snapshot.automatic_stats.filled, 1);
        assert!(!snapshot.view.updated);
    }

    #[test]
    fn canonical_flags_print_the_named_assignment_without_changing_runtime_state() {
        for (declaration, printed) in [
            ("a.out: MAKEFLAGS += -k", "a.out: MAKEFLAGS += "),
            ("a.out: MAKEFLAGS = -k", "a.out: MAKEFLAGS = "),
            ("a.out: MAKEFLAGS := -k", "a.out: MAKEFLAGS = "),
            ("%.out: MAKEFLAGS += -k", "a.out: MAKEFLAGS = "),
        ] {
            let mut engine = engine();
            let source = format!(
                ".SECONDEXPANSION:\n{declaration}\na.in: ;\n\
                 %.out: $$(eval MAKEFLAGS += -p) %.in ;\n"
            );
            engine
                .database
                .read(source.as_bytes(), b"Makefile")
                .unwrap();
            assert!(engine.resolve_implicit_at(b"a.out", 0, false));
            let variables = engine.target_variables(b"a.out").unwrap();
            let before = variables.get(b"MAKEFLAGS").unwrap().clone();
            let statistics = variables.database_stats();
            assert_eq!(
                before.is_outer_append(),
                declaration == "a.out: MAKEFLAGS += -k"
            );
            let snapshot = engine
                .database_file(
                    b"a.out",
                    engine.database.rules.get(b"a.out".as_slice()),
                    None,
                )
                .unwrap();
            let mut view = snapshot.view;
            view.local_variables = snapshot.automatic.as_deref();
            let mut output = Vec::new();
            database::FilePrinter::new(&mut output).write(view).unwrap();
            let expected = [printed.as_bytes(), before.raw_value(), b"\n"].concat();
            assert!(output.windows(expected.len()).any(|part| part == expected));
            assert_eq!(variables.get(b"MAKEFLAGS"), Some(&before));
            assert_eq!(variables.database_stats(), statistics);
        }
    }

    #[test]
    fn implicit_secondary_flags_remain_in_the_owning_file_scope() {
        for (rules, owner) in [
            (
                b"%.out: $$(eval MAKEFLAGS += -p) %.in ;\n".as_slice(),
                b"a.out".as_slice(),
            ),
            (
                b"%.out: $$(eval MAKEFLAGS += -p) %.absent ;\n%.out: %.in ;\n",
                b"a.out",
            ),
            (
                b"%.out: %.mid ;\n%.mid: $$(eval MAKEFLAGS += -p) %.in ;\n",
                b"a.mid",
            ),
        ] {
            let mut engine = engine();
            // Keep the expected flag spelling independent of the parent's overrides.
            let mut source = b"MAKEOVERRIDES :=\n.SECONDEXPANSION:\na.in: ;\nother: ;\n".to_vec();
            source.extend_from_slice(rules);
            engine.database.read(&source, b"Makefile").unwrap();
            assert!(engine.resolve_implicit_at(b"a.out", 0, false));
            let variables = engine.target_variables(owner).unwrap();
            let definitions = variables.database_file_definitions();
            assert!(engine.options.print_database);
            for (name, origin, expected) in [
                (
                    b"MFLAGS".as_slice(),
                    Origin::Environment,
                    b"-prR".as_slice(),
                ),
                (b"MAKEFLAGS".as_slice(), Origin::File, b"prR".as_slice()),
            ] {
                let (_, value) = definitions
                    .iter()
                    .find(|(key, _)| *key == name)
                    .expect("the deferred expansion owns the normalized flag binding");
                assert_eq!(value.origin(), origin);
                assert_eq!(value.raw_value(), expected);
            }
            assert!(variables.database_lookup(b"@").is_none());
            let unrelated = engine.target_variables(b"other").unwrap();
            assert!(unrelated.database_file_definitions().is_empty());
            if owner != b"a.out" {
                let parent = engine.target_variables(b"a.out").unwrap();
                assert!(parent.database_file_definitions().is_empty());
            }
        }
    }

    #[test]
    fn postread_export_tracking_does_not_add_variable_lookups() {
        // The include switch selects the incremental option decoder.
        for prefix in ["-s", "-I."] {
            let decode = |payload: &str| {
                let mut engine = engine();
                let variables = &mut engine.database.variables;
                variables
                    .define_literal(b"DB_POST_KEEP", b"protected", Origin::File)
                    .unwrap();
                variables
                    .define_literal(
                        b"GNUMAKEFLAGS",
                        format!("{prefix}{payload}").as_bytes(),
                        Origin::Override,
                    )
                    .unwrap();
                let before = variables.database_stats().unwrap().lookups;
                engine.read_runtime_flags(0, false).unwrap();
                let lookups = engine.database.variables.database_stats().unwrap().lookups - before;
                (engine, lookups)
            };
            let (_, baseline) = decode("");
            let (engine, lookups) =
                decode(" -- DB_POST_X=first DB_POST_X=last DB_POST_KEEP=weaker");
            assert_eq!(lookups - baseline, 3);
            assert_eq!(
                engine
                    .database
                    .variables
                    .get(b"DB_POST_X")
                    .unwrap()
                    .raw_value(),
                b"last"
            );
            assert_eq!(
                engine
                    .database
                    .variables
                    .get(b"DB_POST_KEEP")
                    .unwrap()
                    .raw_value(),
                b"protected"
            );
            assert!(engine.inherited_exports.contains(b"DB_POST_X".as_slice()));
            assert!(
                !engine
                    .inherited_exports
                    .contains(b"DB_POST_KEEP".as_slice())
            );
        }
    }

    #[test]
    fn publishing_flags_keeps_recursive_payloads_raw_and_preserves_remake_debug_mask() {
        let mut engine = engine();
        engine
            .database
            .variables
            .define(
                b"MAKEOVERRIDES",
                b"$(error publication-expanded-user-code)",
                Assignment::Recursive,
                Origin::File,
            )
            .unwrap();
        engine.options.debug_mask = crate::debug::Mask::BASIC;
        engine.output.set_debug_mask(crate::debug::Mask::NONE);
        engine.publish_phase_makeflags(false).unwrap();
        assert_eq!(engine.output.debug_mask(), crate::debug::Mask::NONE);
        assert!(
            engine
                .database
                .variables
                .get(b"MAKEFLAGS")
                .unwrap()
                .raw_value()
                .ends_with(b" -- $(MAKEOVERRIDES)")
        );
    }

    #[test]
    fn optional_file_marker_belongs_to_the_captured_update_visit() {
        let mut engine = engine();
        let source = b"optional-source";
        let leaf = b"optional-active";
        let settled = b"optional-settled";
        engine.database.makefiles.push(Makefile {
            name: source.to_vec(),
            optional: true,
            missing: true,
            location: None,
            interrupted_source_spelling: None,
            read_error: None,
        });
        assert!(
            !engine
                .database_file(source, None, None)
                .unwrap()
                .view
                .dont_care
        );
        engine
            .database
            .read(
                b".PHONY: optional-source optional-active optional-settled\n\
                  optional-source: optional-settled optional-active\n\
                  optional-settled: ;\noptional-active: ; @$(error active optional leaf)\n",
                b"Makefile",
            )
            .unwrap();
        engine.output.set_database_requested(true);
        engine.remaking = true;
        let outcome = engine.with_makefile_remake(
            Some(MakefileRemake {
                optional: true,
                retain_failure: true,
                use_declared_synthetic_head: false,
                use_declared_tail_head: false,
                trace_initial_synthetic: false,
                stopped: None,
                open_error: None,
            }),
            |engine| engine.build(source, None, 0),
        );
        assert!(outcome.fatal);
        assert!(engine.database_optional_visits.is_empty());
        assert!(
            engine
                .database_file(source, None, None)
                .unwrap()
                .view
                .dont_care
        );
        assert!(
            engine
                .database_file(leaf, None, None)
                .unwrap()
                .view
                .dont_care
        );
        assert!(
            !engine
                .database_file(settled, None, None)
                .unwrap()
                .view
                .dont_care
        );
    }
}
