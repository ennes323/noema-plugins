# noema

noema provides native plugins for Claude Code, Codex, and Antigravity (`agy`),
plus the `noema-core` baseline instructions. Each feature is a separate `noema-*` plugin.

This distribution is generated from an explicit public allowlist. The manager
ships as `bin/noema` and the `noema/` Python package. It requires Python 3.9 or
later and uses only the standard library.

Plugin installation uses each CLI's native plugin commands. Baseline
instructions have a separate lifecycle. Installing a plugin does not install
instructions. In Antigravity, `noema-core` is the `noema-core` plugin instead;
install it with `noema install noema-core --target antigravity`.

The distribution is released under the MIT License. See `LICENSE`.

## Instruction commands

```sh
bin/noema instructions install --target TARGETS [--mode append|replace] [--drop-block NAME] [--dry-run] [--json]
bin/noema instructions update --target TARGETS [--dry-run] [--json]
bin/noema instructions remove --target TARGETS [--dry-run] [--json]
bin/noema instructions restore BACKUP_ID [--dry-run] [--json]
```

The manager requires Python 3.9.6 or later. Native CLI executables are found
on PATH. Plugin commands are described below.

Claude uses `CLAUDE_CONFIG_DIR`, or `$HOME/.claude`. It stores the managed block
in `rules/noema-core.md`. Append preserves `CLAUDE.md`. Replace also backs up and
removes `CLAUDE.md`. Both modes preserve bytes outside the managed rules block.
An existing rules file without a managed block blocks install and update.

Codex uses `CODEX_HOME`, or `$HOME/.codex`. Append adds a block to `AGENTS.md`
without a blank line. If the file has no final LF, append inserts one; remove
leaves that LF. Replace writes only the block. `AGENTS.override.md` blocks
install and update, even when empty. Remove and restore warn and proceed.

Install never upgrades an older block; use update. An edited block blocks
install and update with a payload diff. Remove backs up and removes edited
blocks, with the diff as a warning. Remove leaves an empty Codex file in place
and deletes an empty Claude rules file. It never restores a prior backup.

`--drop-block NAME` applies only to Codex append, including `--target claude,codex`.
It removes exactly one ordered whole-line marker pair after a backup. Names
match `[A-Za-z0-9][A-Za-z0-9._-]*` and cannot be `noema`. Invalid names, Claude-only
use, and use with replace exit 2. Missing or malformed marker pairs exit 3.

Mutations hold `$HOME/.noema/lock` and write one backup per target under
`$HOME/.noema/backups/BACKUP_ID/`. Backup ids have the form
`YYYYMMDDTHHMMSSZ-xxxxxxxx`, with eight lowercase hexadecimal characters.
Each receipt records all touched paths, their exact before and after bytes'
SHA-256, existence, type, and mode, and directories created by the operation.
Receipts use states `started`, `completed`, and `failed`. A killed process can
leave `started`. Backups remain after remove. There is no automatic rollback.

Restore takes its target from the completed receipt. It checks current file
bytes and modes against the recorded after-states and validates all paths and
copies before writing. It returns the files to their before-states and removes
created directories only when empty. Restore writes a separate backup and
receipt. The configured root's parent must already exist. Symlinked target or
backup files and directories are refused.

Dry-run, no-op, and preflight refusals create nothing. A race found by the
locked re-check can leave `.noema/` and its persistent lock file; it creates no
backups or target changes. `claude,codex` preflights both targets, then applies Claude
before Codex. Failure stops the remaining work and retains completed changes.

## JSON output

`--json` returns one object on success, no-op, dry-run, refusal, invalid invocation,
and operation failure. All of these fields are always present:

| Field | Meaning |
| --- | --- |
| `schema_version` | `1`. |
| `command` | Full instruction command or a plugin command described below; null before parsing succeeds. |
| `result` | `completed`, `noop`, `dry_run`, `blocked`, `invalid`, or `failed`. |
| `exit_code` | `0`: completed/no-op/dry-run; `1`: failed/partial; `2`: invalid invocation; `3`: precondition blocked. |
| `dry_run` | Whether `--dry-run` was requested. |
| `initialized` | Whether this invocation created `~/.noema` or `~/.noema/lock`. A locked re-check that became no-op or blocked reports true only if it created either entry. |
| `paths` | Resolved `home`, `claude_root`, `claude_rules`, `claude_main`, `codex_root`, `codex_agents`, `codex_override`, `backups`, and distributed `payload` directory. |
| `targets` | Ordered per-target results; empty when initial preflight or parsing blocks the command. |
| `warnings` | Non-blocking diagnostics, including `shadowed`, `foreign_block`, `collision`, and `edited_block`. |
| `diagnostics` | Diagnostic gaps, blocking conditions, and errors; always present. |

Each target has `target`, `result`, `backup_id` (null without a backup), touched
`paths`, and `warnings`. Its result is `completed`, `failed`, or `unattempted`
when applying a mutation; `noop` for a no-op invocation; and `planned` or `noop`
for dry-run. A failure on Claude leaves Codex `unattempted`. A failure on Codex
leaves Claude `completed`.

Warnings have `code`, `message`, and optional `diff`; top-level warnings also
have `target`. Diagnostics have `state` (`unknown`, `blocking`, or `error`),
`code`, a `reason` for unknown states or a `message` for errors, and optional
`target` and `diff`. Instruction commands always report
`unknown (plugin_diagnostics_not_run)` because they do not inspect native
listings or configuration. This gap does not prevent instruction operations.

Blocking codes include `invalid_payload`, `malformed_markers`, `edited_block`,
`update_required`, `not_installed`, `shadowed`, `collision`, `invalid_drop_block`,
`symlink_unsupported`, `unsupported_parent`, `locked`, `invalid_backup_id`,
`invalid_receipt`, `invalid_backup`, and `post_state_changed`. Invocation errors
use `invalid_invocation`; filesystem failures use `operation_failed`.

## Bootstrap and plugin commands

Clone the distribution into a temporary checkout. Run setup from that checkout.

~~~sh
git clone https://github.com/ennes323/noema-plugins /tmp/noema-bootstrap
/tmp/noema-bootstrap/bin/noema setup --target claude,codex
~/.noema/src/bin/noema status
~/.noema/src/bin/noema install <ID> --target claude,codex
~~~

Replace `<ID>` with a plugin id shown as available by `noema status`.

Setup publishes and registers a local marketplace. It does not install plugins
or instructions. The manager never changes shell profiles or PATH. Keep
Python 3.9.6+, Git, and the selected native CLIs on PATH.
If CODEX_HOME is set explicitly, its directory must already exist. Pinned
Codex 0.161.0 refuses even a listing when that directory is missing. Leaving
CODEX_HOME unset lets Codex initialize its default directory in a fresh HOME.

~~~sh
noema setup --target TARGETS [--dry-run] [--json]
noema status [--target TARGETS] [--all] [--json]
noema install ID... --target TARGETS [--dry-run] [--json]
noema remove ID... --target TARGETS [--dry-run] [--json]
noema update --target TARGETS [--remove-deprecated] [--dry-run] [--json]
noema uninstall --target TARGETS [--dry-run] [--json]
~~~

`TARGETS` is a comma-separated list of `claude`, `codex`, and `antigravity`,
such as `claude,codex`. The manager runs the targets in that order. Without
`--target`, status reads each target whose native CLI is on `PATH`.
Status uses existing catalogs, cached channel data, and native listings. It never fetches or refreshes. Claude's first native
plugin listing can create its own configuration, backup and directories in a
fresh HOME. Noema permits that pinned native initialization (Claude 2.1.292).
Noema itself writes nothing during status.

Install skips an already installed user plugin. It never upgrades it or
re-enables a disabled plugin. A first install also fetches, publishes and
registers the marketplace. Remove uses native uninstall and keeps Claude plugin
data. Skills with the same name in Claude, current Codex, or legacy Codex skill
directories cause a warning. An installed plugin with the same name in another
marketplace also causes a warning.

Update fetches the default branch of https://github.com/ennes323/noema-plugins.
NOEMA_SOURCE selects a local or alternate Git channel for isolated development
and tests. It does not affect ownership. Both bare and ordinary local repos
work. A release must declare release_format 1. The manager supports only that
format. It validates both catalogs, deprecations, paths and plugin manifests
before publication. Links and special files in the archive are refused.

The registered root is the real directory ~/.noema/marketplace. Payloads live
in immutable releases/COMMIT directories. Each target's catalog points into
one complete release and is replaced atomically. Existing complete releases
are reused. An existing invalid release is refused and is not repaired.
Old releases are retained. The relative src link points at the active manager.

Update changes only installed, owned user plugins. Added catalog entries stay
uninstalled. Deprecated entries stay installed at their final version unless
--remove-deprecated is supplied. Install of a deprecated id warns and proceeds.
Deprecation metadata comes from that target's active release. Status hides
uninstalled deprecated entries unless --all is supplied.

Claude update uses marketplace update plus user-scope plugin updates. Codex
0.161.0 uses an experimental app-server handshake and plugin/list refresh.
Noema checks the installed Codex cache manifest. It never uses marketplace
upgrade for a local marketplace or plugin add as an update. Disabled state is
preserved. Claude can report a project override as its effective enabled
state. Noema reports the stored-state diagnostic gap in that case. The approved
Codex RPC selects all local marketplaces. M3b verified that this refresh also
advances an independently changed foreign cache (1.0.0 to 2.0.0). The owner
accepts this effect. Update warns once per other local marketplace with
installed plugins, including disabled plugins and current caches. Each warning
names the marketplace and says its installed caches may refresh. Git and empty
marketplaces are excluded. Dry-run and no-op can report this possible effect;
the warning does not claim that a refresh occurred. Claude-only update emits
no Codex cache warning.

Antigravity has no marketplace. Setup publishes the Antigravity catalog in the
owned root, and that catalog is its registration. Install and update run
`agy plugin install` on the plugin folder of the active release; agy copies it to
`~/.gemini/config/plugins/<ID>` and keeps a disabled plugin disabled. Remove
runs `agy plugin uninstall`. A plugin belongs to noema only when its folder holds
`.antigravity-plugin/noema.json`. Install refuses an ID that another installed
plugin already uses, because agy would replace it without notice. Skills with
the same name in `~/.agents/skills` or in a folder listed in
`~/.gemini/config/skills.json` cause a warning.

T3 Code runs Antigravity with a config folder per provider under
`~/.t3/userdata/providers/antigravity/`, and a session loads only that folder's
plugins. After an Antigravity setup, install, or update, the manager adds
`config/plugins` as a link to `~/.gemini/config/plugins` in each provider folder
that has no `plugins` entry. It leaves any other entry and warns with
`t3_link_conflict`. Status reports each link as `linked`, `missing`, or `other`.
Restart a running session to load changed plugins.

Ownership requires the noema marketplace's listed source to equal the realpath
of the owned root. A different source blocks that target. Project and local
scope installs are read-only. They can share Claude's readFromFolder after a
user update; noema does not promise payload isolation between scopes.

All selected targets are preflighted. Native mutations occur under the shared
~/.noema/lock, after a new listing. The first failure stops remaining work.
Completed changes stay. There is no rollback. After update, the manager verifies
the exact expected installed set, catalog versions and enabled states. src
switches only after every selected target succeeds. Re-run update to recover
an interrupted update.

Fetch and materialization are preparation. A refusal there exits 3 and retains
the active catalogs, src and native state. The report identifies retained
preparation. Failure after publication exits 1. Dry-run never fetches and can
only describe currently known releases. It creates nothing. Repeating a
successful command is a no-op. Update still inspects the channel. Setup
inspects the channel only for a target that has no installed noema plugin; it
keeps the catalog of a registered, healthy target that has one.

A damaged registered root blocks every plugin command except setup. If a
catalog is missing or invalid while src's release is intact, setup republishes
that release. If the root, src, or its release is missing, run setup from a
fresh bootstrap clone. Setup can repair before a native listing: it writes
only the lock, channel mirror and root first. It republishes only damaged
target catalogs before listing and preserves healthy catalogs through listing
and release preflight. It creates or replaces src only
after successful listings. A real file or directory at src is never deleted;
move it aside manually. An existing invalid immutable release also needs
manual recovery. Setup refuses to overwrite it.

Uninstall removes all selected user plugins first, then removes instructions
with M2 backups and receipts, then unregisters each selected marketplace.
A visible project or local install keeps that target registered and returns
exit 1. Any failed step keeps the root. The root, channel mirror and src are
deleted only after both tools confirm that no marketplace still registers
the root, and the Antigravity catalog is gone. A target that was not selected
can therefore keep the root.
Backups, receipts, lock, native caches, hook trust, plugin data and the T3
provider `plugins` links remain.
The report separates cache paths and byte sizes from plugin data.

## Plugin JSON extension

Plugin commands retain schema_version 1 and every field in the instruction
envelope above. These additional top-level fields are present on every plugin
outcome, including an invalid invocation of a known plugin command:

| Field | Type and meaning |
| --- | --- |
| preparation | null, or object with release (full commit or null), directory (path or null), source (channel or intact_src), and kept (whether the complete materialization remains). Channel preparation also has channel and channel_present. |
| src_result | unattempted, completed, noop, or failed. It describes only the src switch. |
| cleanup_result | unattempted, completed, retained, or failed. It describes uninstall root cleanup. Cleanup-only deletion is completed; a failure after cleanup starts is exit 1. |
| owned_ids | Object of target to ids for which this invocation obtained owned user-scope evidence. Retains removed ids for residue attribution. |
| orphans | Array of evidence-backed plugin_entry, hook_trust, or residual_cache observations. |
| residue | Array of cache and plugin_data paths with size_bytes. |

The paths object also has storage, marketplace, channel, and src. The base
paths and their meanings are unchanged. result and exit_code use the base
values. Failed includes partial completion. Preparatory writes and the
persistent lock can remain on an exit 3; active publication and native state
do not change.

Plugin target objects retain target, result, backup_id, paths and warnings.
They also have release (active commit or null), source (native listed
marketplace source or null), release_available (fetched commit different from
the active release or null), plugins, other_scopes, and items. Target result
uses completed, failed, unattempted, noop, or planned. Items stay unattempted
when an earlier step fails. A src failure can leave all target steps completed.

Status target objects also have noema_core: present when a managed noema-core
instruction block exists for that target, absent when it does not, or unknown
when the instruction file cannot be safely read or parsed. An unknown value
adds a noema_core_unknown diagnostic with that target and a reason. Status
still completes successfully.

Each plugins entry has id, state (available, installed or deprecated),
installed (boolean), version (installed version or null), catalog_version,
enabled (boolean or null), update_available (boolean), replaced_by, and
removal_command. Other-scope rows have id, marketplace, scope, version,
enabled, source, read_from_folder, project_path and native (the original row).
They are observations, never mutation targets.

Each items entry has action, id (plugin id or null), result, and message
(null unless failed). Actions are publish, register, refresh, update, install,
remove, verify, instructions, unregister, repair, and t3_link. Dry-run can also use the
command name as an action. Item result is completed, failed, unattempted,
noop, or planned. An instructions step has its target's backup_id. Per-item
success records a completed native step; verification is a separate item.

Orphan entries have target, kind, owned and reason. A plugin entry also has id
and a suggested fix. Hook trust has id and path. Residual caches have path and
size_bytes. Residue entries have target, kind, path, size_bytes and owned.
Byte sizes sum regular-file sizes without following links. owned is true only
with source and user-scope evidence from this invocation. Names or directories
alone are insufficient. Noema never deletes these observations.

Warnings have code, message and optional target, id, replaced_by, marketplace,
path or diff. Plugin warning codes are name_collision, deprecated, root_retained,
codex_foreign_cache_refresh, t3_link_conflict and the M2 codes when uninstall
removes instructions. An Antigravity target entry also has `t3_links`, a list
of `path` and `state`. A blocking `name_collision` diagnostic refuses an
Antigravity install over another plugin of the same name.
The Codex cache warning has target=codex and marketplace=<name>, with one
top-level warnings entry per eligible marketplace. Text prints each message
once. Duplicate warnings are suppressed.

Diagnostics have state, code, optional target, and reason for a diagnostic gap
or message for an error. state can be unknown, blocking, error, or
not_applicable. These codes supplement the instruction codes above:

| Code | Meaning |
| --- | --- |
| runtime_loading_unverified | Listings do not prove runtime loading; always unknown. |
| hook_trust_unknown | Effective Codex hook trust has no proven write-free inspection; unknown. |
| hook_trust_not_applicable | No observed Claude plugin hook-trust registry; not_applicable. |
| tomllib_unavailable | Codex TOML orphan diagnostics unavailable on Python below 3.11; unknown. Management still works. |
| orphan_config_unreadable | Diagnostic files or cache parents could not be safely inspected; unknown. |
| stored_enabled_unknown | Claude exposes effective overrides without the stored user boolean; unknown. |
| noema_core_unknown | Status cannot safely read or parse the target's instruction file; unknown with a reason. |
| release_not_fetched | Dry-run cannot know the next release's contents; unknown. |
| source_conflict | The noema name is registered from another source; blocking. |
| ownership_unknown | Source, scope, or installed identity is unresolved; blocking before mutation, error after publication. |
| root_damage | Registered root, catalog, active release or src is damaged; includes a case-specific repair hint. |
| listing_failed | Native JSON listing failed, was truncated, or lacked required evidence. |
| channel_failed | Git fetch, archive or ref resolution failed during preparation. |
| invalid_release | Unsupported format, invalid catalog/metadata, escaping path, missing payload, or unsafe archive. |
| unknown_plugin | Requested id is not in the active or fetched catalog. |
| not_registered | Update requires setup first. |
| operation_blocked | A filesystem operation failed before active publication. |
| operation_failed | A native step, verification, or post-publication operation failed. |

Operation/precondition codes use blocking with exit 3 before publication and
error with exit 1 after publication, where applicable. invalid_invocation
remains exit 2. locked remains exit 3. Diagnostic gaps remain present on
success and do not mean that the command failed.
