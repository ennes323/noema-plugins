"""Plan from native evidence, then reconcile the selected set under the M2 lock."""
from __future__ import annotations

import copy
from argparse import Namespace
import os
from pathlib import Path
import shutil

from . import backup, fsops, instructions, markers, native, orphans, release
from .backup import Blocked


class IncompleteUninstall(native.NativeError):
    """Retained state prevents completion even without an earlier mutation."""


TARGETS = ("claude", "codex", "antigravity")


def targets(args):
    return args.target


def owned_market(paths, row):
    # The listed source must be the owned root as an absolute path; a
    # relative path would resolve against the CWD.
    return (row["kind"] in ("directory", "local") and os.path.isabs(row["source"])
            and os.path.realpath(row["source"]) == str(release.root(paths).resolve()))


def observe(paths, selected, states, allow_damage=False):
    observations = {}
    for target in selected:
        try:
            if target == "antigravity":
                # Antigravity has no marketplace. The published catalog in the owned root registers the release.
                catalog = release.root(paths) / release.CATALOGS[target]
                registration = ({"name": "noema", "kind": "local", "source": str(release.root(paths))}
                                if backup.info(catalog) is not None else None)
                markets = [registration] if registration else []
            else:
                markets = native.listing(target, marketplace=True)
                registration = next((m for m in markets if m["name"] == "noema"), None)
            if registration and not owned_market(paths, registration):
                raise Blocked("source_conflict", "noema marketplace has a different source; inspect or rename it manually", target)
            if registration and states[target]["damage"] and not allow_damage:
                damage = states[target]["damage"]
                raise Blocked("root_damage", damage["message"] + "; " + damage["fix"], target)
            installed = native.listing(target)
            owned, other = {}, []
            for row in installed:
                if row["marketplace"] != "noema":
                    continue
                # An Antigravity plugin is a copy with its own ownership marker; it does not need the registration.
                if registration is None and target != "antigravity":
                    other.append(row)
                    continue
                if target == "codex":
                    raw = row["source"]
                    if (raw["sourceType"] != "local" or not os.path.isabs(raw["source"])
                            or os.path.realpath(raw["source"]) != str(release.root(paths).resolve())):
                        raise Blocked("ownership_unknown", "installed source disagrees with its marketplace", target)
                if row["scope"] != "user":
                    other.append(row)
                else:
                    owned[row["id"]] = row
            observations[target] = {"marketplaces": markets, "registration": registration,
                                    "installed": installed, "owned": owned, "other_scopes": other}
        except native.NativeError as exc:
            # Codex validates catalogs even in marketplace list, so a damaged
            # registration may be reported only in its native load-error text.
            # Require the exact marketplace name AND owned root from that error;
            # on-disk damage alone is not ownership evidence.
            damage = states[target]["damage"]
            owned_error = tuple("- `noema` at %s:" % path.resolve() for path in
                                (release.root(paths), release.root(paths) / release.CATALOGS[target]))
            if (target == "codex" and damage and not allow_damage
                    and any(line.startswith(owned_error) for line in str(exc).splitlines())):
                raise Blocked("root_damage", str(exc) + "; " + damage["fix"], target) from exc
            raise Blocked("listing_failed", str(exc) + "; run the native JSON listing and resolve its error", target) from exc
    return observations


def item(action, name=None):
    return {"action": action, "id": name, "result": "unattempted", "message": None}


def entry(target, state, observation=None):
    return {"target": target, "result": "unattempted", "backup_id": None, "paths": [], "warnings": [],
            "release": state["release"], "source": observation["registration"]["source"] if observation and observation["registration"] else None,
            "items": [], "plugins": [], "other_scopes": observation["other_scopes"] if observation else [],
            "release_available": None}


def annotate(paths, args, states, observations, result):
    result["targets"] = []
    for target in targets(args):
        observation, state = observations[target], states[target]
        row = entry(target, state, observation)
        if target == "antigravity":
            row["t3_links"] = t3_links(paths)
        if args.command == "status" and target == "antigravity":
            row["noema_core"] = "present" if "noema-core" in observation["owned"] else "absent"
        elif args.command == "status":
            key = "claude-rules" if target == "claude" else "codex-agents"
            path = paths.known[key][1]
            try:
                backup.safe_file(path)
                data, _ = backup.snapshot(path)
                block = markers.parse(data or b"")
            except (Blocked, OSError, markers.MarkerError) as exc:
                row["noema_core"] = "unknown"
                result["diagnostics"].append({"state": "unknown", "code": "noema_core_unknown", "target": target,
                                              "reason": "cannot inspect noema-core instructions at %s: %s" % (path, exc)})
            else:
                row["noema_core"] = "present" if block is not None else "absent"
        owned = observation["owned"]
        result["owned_ids"][target] = sorted(set(owned) | set(result["owned_ids"].get(target, [])))
        for name in sorted(set(state["plugins"]) | set(owned)):
            installed = owned.get(name)
            available = state["plugins"].get(name)
            deprecated = state["deprecations"].get(name)
            if deprecated and not installed and not args.all and args.command == "status":
                continue
            row["plugins"].append({"id": name, "state": "deprecated" if deprecated else "installed" if installed else "available",
                                   "installed": bool(installed), "version": installed["version"] if installed else None,
                                   "catalog_version": available["version"] if available else None,
                                   "enabled": installed["enabled"] if installed else None,
                                   "update_available": bool(installed and available and installed["version"] != available["version"]),
                                   "replaced_by": deprecated.get("replaced_by") if deprecated else None,
                                   "removal_command": "noema remove %s --target %s" % (name, target) if deprecated and installed else None})
        fetched = release.fetched(paths)
        row["release_available"] = fetched if fetched and fetched != state["release"] else None
        result["targets"].append(row)
        for plugin in observation["installed"]:
            if plugin["native"].get("noteDetails"):
                result["diagnostics"].append({"state": "unknown", "code": "stored_enabled_unknown", "target": target,
                                              "reason": "Claude lists effective project overrides; stored user enabled state is not exposed"})


def skill_directories(paths, target):
    if target != "antigravity":
        return (paths.claude / "skills", paths.home / ".agents/skills", paths.codex / "skills")
    directories = [paths.home / ".agents/skills"]
    try:
        entries = release.json_read(paths.home / ".gemini/config/skills.json").get("entries", [])
    except (OSError, ValueError):
        entries = []
    for entry in entries if isinstance(entries, list) else ():
        if isinstance(entry, dict) and isinstance(entry.get("path"), str) and os.path.isabs(entry["path"]):
            directories.append(Path(entry["path"]))
    return directories


def collisions(paths, target, names, state, observation):
    warnings = []
    for name in names:
        skill_names = {name}
        if name in state["plugins"]:
            skills = Path(state["plugins"][name]["path"]) / "skills"
            if skills.is_dir():
                skill_names.update(p.name for p in skills.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())
        for directory in skill_directories(paths, target):
            for skill in sorted(skill_names):
                if (directory / skill).exists():
                    warnings.append({"code": "name_collision", "target": target, "id": name,
                                     "message": "skill name exists at %s" % (directory / skill)})
        for installed in observation["installed"]:
            if installed["id"] == name and installed["marketplace"] != "noema":
                warnings.append({"code": "name_collision", "target": target, "id": name,
                                 "message": "same plugin name is installed from " + installed["marketplace"]})
    return warnings


def instruction_plans(paths, selected):
    selected = tuple(t for t in selected if t in instructions.TARGETS)
    if not selected:
        return {}
    args = Namespace(operation="remove", target=selected, mode="append", drop_block=None)
    return {plan.target: plan for plan in instructions.plan(paths, args)}


def preflight(paths, args, states, observations, result):
    for target in targets(args):
        observed, state = observations[target], states[target]
        if args.command == "update" and not observed["registration"]:
            raise Blocked("not_registered", "run noema setup before update", target)
        if args.command in ("install", "remove"):
            for name in args.ids:
                if not release.ID.fullmatch(name):
                    raise Blocked("unknown_plugin", "invalid plugin id: " + name, target)
                if args.command == "install" and observed["registration"] and name not in state["plugins"]:
                    raise Blocked("unknown_plugin", "id is absent from the active catalog: " + name, target)
                if name in observed["owned"] and name not in state["plugins"]:
                    raise Blocked("ownership_unknown", "installed id is absent from the catalog: " + name, target)
                if name in state["deprecations"] and args.command == "install":
                    result["warnings"].append({"code": "deprecated", "target": target, "id": name,
                                               "replaced_by": state["deprecations"][name]["replaced_by"],
                                               "message": "deprecated plugin; replaced_by=%s" % state["deprecations"][name]["replaced_by"]})
            if args.command == "install":
                if target == "antigravity":
                    taken = sorted(r["id"] for r in observed["installed"] if r["marketplace"] != "noema" and r["id"] in args.ids)
                    if taken:
                        raise Blocked("name_collision", "agy would replace the plugin of the same name from another source: "
                                      + ", ".join(taken), target)
                result["warnings"].extend(collisions(paths, target, args.ids, state, observed))
        if args.command == "update" and any(name not in state["plugins"] for name in observed["owned"]):
            raise Blocked("ownership_unknown", "installed owned plugin is missing from the active catalog", target)
        if args.command == "update" and target == "codex":
            installed_markets = {p["marketplace"] for p in observed["installed"]}
            for market in observed["marketplaces"]:
                if market["name"] != "noema" and market["kind"] == "local" and market["name"] in installed_markets:
                    result["warnings"].append({"code": "codex_foreign_cache_refresh", "target": "codex",
                                               "marketplace": market["name"],
                                               "message": "%s: installed caches may refresh" % market["name"]})
        if args.command != "status" and any(p["scope"] == "user" for p in observed["other_scopes"]):
            raise Blocked("ownership_unknown", "noema plugin has no registered marketplace; recover it manually", target)
    return instruction_plans(paths, targets(args)) if args.command == "uninstall" else {}


def needs_work(paths, args, observations, plans):
    if args.command in ("setup", "update"):
        return True
    for target in targets(args):
        observation = observations[target]
        if args.command == "install" and (not observation["registration"] or any(n not in observation["owned"] for n in args.ids)):
            return True
        if args.command == "remove" and any(n in observation["owned"] for n in args.ids):
            return True
        if args.command == "uninstall" and (observation["registration"] or observation["owned"]
                                            or (target in plans and plans[target].mutations)):
            return True
    return args.command == "uninstall" and (release.root(paths).exists() or (paths.storage / "src").is_symlink() or (paths.storage / "channel.git").exists())


def diagnostics(paths, observations, result):
    for target, observation in observations.items():
        orphans.report(paths, target, observation["marketplaces"], observation["installed"],
                       bool(observation["registration"]) or bool(result["owned_ids"].get(target)), result)


def t3_links(paths, write=False):
    """T3 Code runs agy with its own config folder per provider, which loads only its own plugins folder.
    Link each one to the agy plugins folder so that T3 sessions load the installed plugins."""
    providers = paths.home / ".t3/userdata/providers/antigravity"
    plugins = paths.home / ".gemini/config/plugins"
    rows = []
    if providers.is_symlink() or not providers.is_dir():
        return rows
    for provider in sorted(providers.iterdir()):
        config = provider / "config"
        if provider.is_symlink() or config.is_symlink() or not config.is_dir():
            continue
        link = config / "plugins"
        if link.is_symlink() and os.readlink(link) == str(plugins):
            state = "linked"
        elif link.is_symlink() or link.exists():
            state = "other"
        elif write:
            os.symlink(str(plugins), link)
            fsops.sync_dir(config)
            state = "created"
        else:
            state = "missing"
        rows.append({"path": str(link), "state": state})
    return rows


def link_t3(paths, result):
    rows = t3_links(paths, write=True)
    for link in rows:
        if link["state"] == "other":
            result["warnings"].append({"code": "t3_link_conflict", "target": "antigravity", "path": link["path"],
                                       "message": "T3 sessions may not load noema plugins: %s is not a link to "
                                       "~/.gemini/config/plugins; the manager leaves it unchanged" % link["path"]})
    return any(link["state"] == "created" for link in rows)


def current_report(paths, args, states, observations, result):
    saved = {row["target"]: row for row in result["targets"]}
    annotate(paths, args, states, observations, result)
    for row in result["targets"]:
        previous = saved[row["target"]]
        for name in ("items", "result", "backup_id", "paths", "warnings"):
            row[name] = previous[name]


def verify(paths, target, expected, removed, state):
    observed = observe(paths, (target,), {target: state}, allow_damage=True)[target]
    if set(observed["owned"]) != set(expected) or set(removed) & set(observed["owned"]):
        raise native.NativeError("verification failed: installed set changed; expected %s, observed %s" %
                                (sorted(expected), sorted(observed["owned"])))
    for name, before in expected.items():
        row = observed["owned"][name]
        version = state["plugins"][name]["version"]
        if row["version"] != version or row["enabled"] != before["enabled"]:
            raise native.NativeError("verification failed for %s: version/enabled differs" % name)
        if target == "codex" and native.cached_version(paths, name, version) != version:
            raise native.NativeError("verification failed for %s: cache version differs" % name)
    return observed


class Progress:
    def __init__(self):
        self.changed = False
        self.current = None
        self.repairs = {}

    def run(self, row, action, name, operation, mutation=True):
        self.current = row
        record = next((i for i in row["items"] if i["action"] == action and i["id"] == name and i["result"] == "unattempted"), None)
        if record is None:
            record = item(action, name)
            row["items"].append(record)
        try:
            if mutation:
                self.changed = True
            value = operation()
            record["result"] = "noop" if value is False else "completed"
            return value
        except (OSError, ValueError, RuntimeError) as exc:
            record.update(result="failed", message=str(exc))
            raise


def prepare(paths, result, from_src=False):
    if from_src:
        prepared = release.src_release(paths)
        result["preparation"] = {"release": prepared["directory"].name, "directory": str(prepared["directory"]), "source": "intact_src", "kept": True}
        return prepared
    result["preparation"] = {"release": None, "directory": None, "source": "channel", "kept": False,
                              "channel": str(paths.storage / "channel.git"), "channel_present": False}
    try:
        commit = release.fetch(paths)
    finally:
        result["preparation"]["channel_present"] = (paths.storage / "channel.git").is_dir()
    result["preparation"].update(release=commit, directory=str(release.root(paths) / "releases" / commit))
    prepared = release.materialize(paths, commit)
    result["preparation"]["kept"] = True
    return prepared


def publish_step(paths, prepared, row, progress):
    path = release.root(paths) / release.CATALOGS[row["target"]]
    before = path.read_bytes() if path.is_file() and not path.is_symlink() else None
    try:
        changed = progress.run(row, "publish", None, lambda: release.publish(paths, prepared, row["target"]), mutation=False)
        progress.changed = progress.changed or changed
    except Exception:
        after = path.read_bytes() if path.is_file() and not path.is_symlink() else None
        progress.changed = progress.changed or before != after
        if before != after:
            row["release"] = prepared["directory"].name
        raise
    row["release"] = prepared["directory"].name


def preserved_targets(args, states, observations, repairs):
    if args.command != "setup":
        return set()
    return {target for target, observed in observations.items()
            if observed["registration"] and observed["owned"]
            and states[target]["release"] is not None and target not in repairs}


def apply_release(paths, args, states, observations, result, progress, prepared):
    preserved = preserved_targets(args, states, observations, progress.repairs)
    active_targets = [target for target in observations if target not in preserved]
    if prepared is None and any(args.command in ("setup", "update") or not observations[target]["registration"]
                                for target in active_targets):
        prepared = prepare(paths, result)
    if prepared:
        for target in active_targets:
            missing = set(observations[target]["owned"]) - set(prepared["plugins"][target])
            if missing:
                raise Blocked("invalid_release", "release omits installed owned plugins: " + ", ".join(sorted(missing)), target)
    if args.command == "install":
        for target in targets(args):
            if observations[target]["registration"] is None:
                missing = set(args.ids) - set(prepared["plugins"][target])
                if missing:
                    raise Blocked("unknown_plugin", "ids absent from fetched release: " + ", ".join(sorted(missing)), target)
    # Plan every item on every target before mutation so unattempted work remains visible.
    for row in result["targets"]:
        target = row["target"]
        expected = observations[target]["owned"]
        unregistered = observations[target]["registration"] is None
        # Antigravity has no marketplace. The published catalog is the registration, so it has no register step.
        register = unregistered and target != "antigravity"
        if args.command == "update":
            row["items"] = [item("publish")] + ([item("refresh")] if target != "antigravity" else [])
            if target in ("claude", "antigravity"):
                row["items"].extend(item("update", name) for name in sorted(expected))
            row["items"].extend(item("remove", name) for name in sorted(expected)
                                if args.remove_deprecated and name in prepared["deprecations"][target])
            row["items"].append(item("verify"))
        elif args.command == "install":
            row["items"] = (([item("publish")] if unregistered else []) + ([item("register")] if register else [])
                            + [item("install", n) for n in args.ids] + [item("verify")])
        else:
            row["items"] = [item("publish")] + ([item("register")] if register else []) + [item("verify")]
        if target in progress.repairs:
            row["items"].insert(0, progress.repairs[target])
        if target in preserved:
            row["result"] = "noop"
            for step in row["items"]:
                step["result"] = "noop"
    for row in result["targets"]:
        target = row["target"]
        if target in preserved:
            continue
        progress.current = row
        observation, state = observations[target], states[target]
        expected = copy.deepcopy(observation["owned"])
        register = observation["registration"] is None
        publishing = args.command in ("setup", "update") or register
        if publishing:
            new_state = {"release": prepared["directory"].name, "plugins": prepared["plugins"][target],
                         "deprecations": prepared["deprecations"][target], "damage": None}
            if any(name not in new_state["plugins"] for name in expected):
                raise Blocked("invalid_release", "release omits an installed owned plugin", target)
            noop = args.command == "update" and state["release"] == new_state["release"]
            if noop:
                try:
                    for name, plugin in expected.items():
                        version = new_state["plugins"][name]["version"]
                        if plugin["version"] != version or (args.remove_deprecated and name in new_state["deprecations"]):
                            noop = False
                        if target == "codex" and native.cached_version(paths, name, version) != version:
                            noop = False
                except (native.NativeError, Blocked):
                    noop = False
            if noop:
                row["result"] = "noop"
                for step in row["items"]:
                    step["result"] = "noop"
                continue
            publish_step(paths, prepared, row, progress)
            states[target] = state = new_state
        if register and target != "antigravity":
            progress.run(row, "register", None, lambda: native.add_marketplace(target, release.root(paths)))
        if args.command == "update":
            if target != "antigravity":
                progress.run(row, "refresh", None, lambda: native.refresh(target))
            if target == "claude":
                for name in sorted(expected):
                    progress.run(row, "update", name, lambda n=name: native.update_plugin(target, n))
            elif target == "antigravity":
                for name in sorted(expected):
                    progress.run(row, "update", name,
                                 lambda n=name: native.install(target, n, state["plugins"][n]["path"]))
            removed = []
            if args.remove_deprecated:
                for name in sorted(set(expected) & set(state["deprecations"])):
                    progress.run(row, "remove", name, lambda n=name: native.remove(target, n))
                    removed.append(name)
                    del expected[name]
            observations[target] = progress.run(row, "verify", None, lambda: verify(paths, target, expected, removed, state), mutation=False)
        elif args.command == "install":
            for name in args.ids:
                if name in expected:
                    next(i for i in row["items"] if i["id"] == name)["result"] = "noop"
                    continue
                if name in state["deprecations"] and not any(w.get("code") == "deprecated" and w.get("id") == name and w.get("target") == target for w in result["warnings"]):
                    result["warnings"].append({"code": "deprecated", "target": target, "id": name,
                                               "replaced_by": state["deprecations"][name]["replaced_by"], "message": "installing a deprecated plugin"})
                result["warnings"].extend(collisions(paths, target, (name,), state, observation))
                progress.run(row, "install", name, lambda n=name: native.install(target, n, state["plugins"][n]["path"]))
                expected[name] = {"enabled": True}
            verify_state = copy.deepcopy(state)
            for name, original in observation["owned"].items():
                verify_state["plugins"][name]["version"] = original["version"]
            observations[target] = progress.run(row, "verify", None, lambda: verify(paths, target, expected, [], verify_state), mutation=False)
        else:
            def confirm_registration():
                observed = observe(paths, (target,), {target: state}, allow_damage=True)[target]
                if not observed["registration"]:
                    raise native.NativeError("marketplace registration was not confirmed")
                return observed
            observations[target] = progress.run(row, "verify", None, confirm_registration, mutation=False)
        row["result"] = "completed" if any(i["result"] == "completed" and i["action"] != "verify" for i in row["items"]) else "noop"
    if prepared:
        progress.current = None
        try:
            changed = release.switch(paths, prepared["directory"].name)
        except Exception:
            result["src_result"] = "failed"
            raise
        result["src_result"] = "completed" if changed else "noop"
        progress.changed = progress.changed or changed
    elif args.command == "setup":
        result["src_result"] = "noop"


def apply_remove(paths, args, states, observations, result, progress):
    for row in result["targets"]:
        row["items"] = [item("remove", n) for n in args.ids] + [item("verify")]
    for row in result["targets"]:
        target = row["target"]
        expected = copy.deepcopy(observations[target]["owned"])
        for name in args.ids:
            if name not in expected:
                next(i for i in row["items"] if i["id"] == name)["result"] = "noop"
            else:
                progress.run(row, "remove", name, lambda n=name: native.remove(target, n))
                del expected[name]
        def confirm_removed():
            observed = observe(paths, (target,), states)[target]
            if set(observed["owned"]) != set(expected):
                raise native.NativeError("remove verification failed: installed set differs")
            return observed
        observed = progress.run(row, "verify", None, confirm_removed, mutation=False)
        observations[target] = observed
        row["result"] = "completed" if any(i["action"] == "remove" and i["result"] == "completed" for i in row["items"]) else "noop"


def apply_uninstall(paths, args, states, observations, result, progress, plans):
    for row in result["targets"]:
        row["items"] = [item("remove", n) for n in sorted(observations[row["target"]]["owned"])] + [item("instructions"), item("verify"), item("unregister")]
    for row in result["targets"]:
        target = row["target"]
        for name in sorted(observations[target]["owned"]):
            progress.run(row, "remove", name, lambda n=name: native.remove(target, n))
    for row in result["targets"]:
        target, plan = row["target"], plans.get(row["target"])
        if plan is None:
            # Antigravity has no instruction file; noema-core is one of its plugins.
            next(i for i in row["items"] if i["action"] == "instructions")["result"] = "noop"
            continue
        result["warnings"].extend(dict(w, target=target) for w in plan.warnings)
        if plan.mutations:
            row["backup_id"] = progress.run(row, "instructions", None, lambda: backup.apply(paths, plan))
        else:
            next(i for i in row["items"] if i["action"] == "instructions")["result"] = "noop"
    for row in result["targets"]:
        target = row["target"]
        def confirm_empty():
            observed = observe(paths, (target,), states)[target]
            if observed["owned"]:
                raise native.NativeError("uninstall verification failed: owned plugins remain")
            return observed
        observed = progress.run(row, "verify", None, confirm_empty, mutation=False)
        if observed["other_scopes"]:
            row["other_scopes"] = observed["other_scopes"]
            result["cleanup_result"] = "retained"
            def refuse():
                raise IncompleteUninstall("other-scope installs retain this registration and root")
            progress.run(row, "unregister", None, refuse, mutation=False)
        if observed["registration"] and target == "antigravity":
            progress.run(row, "unregister", None, lambda: release.unpublish(paths, target))
        elif observed["registration"]:
            progress.run(row, "unregister", None, lambda: native.remove_marketplace(target))
        else:
            next(i for i in row["items"] if i["action"] == "unregister")["result"] = "noop"
        observations[target] = observe(paths, (target,), states, allow_damage=True)[target]
        if observations[target]["registration"]:
            raise native.NativeError("marketplace remains registered")
        row["result"] = "completed"
    progress.current = None
    if backup.info(release.root(paths) / release.CATALOGS["antigravity"]) is not None:
        result["warnings"].append({"code": "root_retained", "target": "antigravity",
                                   "message": "the Antigravity catalog still registers the owned root"})
        result["cleanup_result"] = "retained"
        return
    for target in ("claude", "codex"):
        try:
            markets = native.listing(target, marketplace=True)
        except native.NativeError as exc:
            result["warnings"].append({"code": "root_retained", "target": target,
                                       "message": "marketplace listing unavailable: %s" % exc})
            result["cleanup_result"] = "retained"
            raise IncompleteUninstall(str(exc)) from exc
        if any(owned_market(paths, m) for m in markets):
            result["warnings"].append({"code": "root_retained", "target": target, "message": "another target still registers the owned root"})
            result["cleanup_result"] = "retained"
            return
    try:
        for path in (paths.storage / "src", release.root(paths), paths.storage / "channel.git"):
            if path.is_symlink() and path.name == "src":
                fsops.unlink(path)
                progress.changed = True
                fsops.sync_dir(path.parent)
            elif path.exists():
                backup.safe_dirs(path)
                # Recursive removal may change the tree before raising.
                progress.changed = True
                shutil.rmtree(path)
                fsops.sync_dir(path.parent)
    except (OSError, ValueError, RuntimeError):
        result["cleanup_result"] = "failed"
        raise
    result["cleanup_result"] = "completed"


def execute(paths, args, result):
    selected = targets(args)
    result.update(preparation=None, src_result="unattempted", cleanup_result="unattempted", orphans=[], residue=[], owned_ids={})
    result["diagnostics"] = [{"state": "unknown", "code": "runtime_loading_unverified",
                               "reason": "management listings do not verify loading in model sessions"}]
    if "codex" in selected:
        try:
            import tomllib
        except ImportError:
            result["diagnostics"].append({"state": "unknown", "code": "tomllib_unavailable", "target": "codex",
                                          "reason": "Python below 3.11 cannot inspect Codex config.toml orphans"})
    backup.safe_dirs(paths.storage)
    backup.safe_file(paths.storage / "lock")
    states = release.inspect(paths, selected)
    repair_artifacts = any(backup.info(path) is not None for path in
                           (release.root(paths), paths.storage / "channel.git", paths.storage / "src"))
    repair = args.command == "setup" and repair_artifacts and any(s["damage"] for s in states.values())
    src = paths.storage / "src"
    if (repair or args.command == "uninstall") and backup.info(src) is not None and not src.is_symlink():
        raise Blocked("root_damage", "src is a real directory/file; move it aside manually; setup refuses to delete it")
    observations, plans = {}, {}
    progress = Progress()
    if not repair:
        try:
            observations = observe(paths, selected, states)
        except Blocked as exc:
            # A manually registered root can be gone along with all local artifacts.
            # The marketplace listing supplies ownership before repair is selected.
            if args.command == "setup" and exc.code == "root_damage":
                repair = True
            else:
                raise
    if not repair:
        annotate(paths, args, states, observations, result)
        plans = preflight(paths, args, states, observations, result)
        if args.command == "status":
            diagnostics(paths, observations, result)
            result["result"] = "completed"
            for row in result["targets"]:
                row["result"] = "completed"
            return 0
        if not needs_work(paths, args, observations, plans):
            diagnostics(paths, observations, result)
            result["result"] = "noop"
            for row in result["targets"]:
                row["result"] = "noop"
            return 0
    else:
        result["targets"] = [entry(t, states[t]) for t in selected]
    if args.dry_run:
        preserved = set() if repair else preserved_targets(args, states, observations, ())
        for row in result["targets"]:
            row["result"] = "noop" if row["target"] in preserved else "planned"
            row["items"] = [dict(item("repair" if repair else args.command), result=row["result"])]
        if len(preserved) == len(result["targets"]):
            result["result"] = "noop"
        else:
            result["result"] = "dry_run"
            result["diagnostics"].append({"state": "unknown", "code": "release_not_fetched", "reason": "dry-run uses existing data only; new release contents are not known"})
        diagnostics(paths, observations, result)
        return 0
    if backup.info(paths.storage) is None:
        fsops.make_dir(paths.storage, 0o700)
        result["initialized"] = True
    try:
        with fsops.lock(paths.storage / "lock") as created:
            result["initialized"] = result["initialized"] or created
            prepared = None
            if repair:
                states = release.inspect(paths, selected)
                try:
                    intact = release.src_release(paths)
                except (ValueError, OSError, Blocked):
                    intact = None
                # A release from before Antigravity support has no Antigravity catalog to republish.
                prepared = prepare(paths, result, from_src=bool(intact) and all(
                    intact["catalogs"][t] is not None for t in selected))
                for row in result["targets"]:
                    # inspect retains the release when only src is damaged.
                    # A healthy target catalog must survive repair preflight.
                    if states[row["target"]]["release"] is not None:
                        continue
                    publish_step(paths, prepared, row, progress)
                    progress.repairs[row["target"]] = dict(row["items"][-1], action="repair")
                states = release.inspect(paths, selected)
                observations = observe(paths, selected, states, allow_damage=True)
            else:
                states = release.inspect(paths, selected)
                observations = observe(paths, selected, states)
            annotate(paths, args, states, observations, result)
            plans = preflight(paths, args, states, observations, result)
            if not needs_work(paths, args, observations, plans):
                result["result"] = "noop"
                for row in result["targets"]:
                    row["result"] = "noop"
                diagnostics(paths, observations, result)
                return 0
            if args.command in ("setup", "update", "install"):
                apply_release(paths, args, states, observations, result, progress, prepared)
                row = next((r for r in result["targets"] if r["target"] == "antigravity"), None)
                if row is not None:
                    created = progress.run(row, "t3_link", None, lambda: link_t3(paths, result), mutation=False)
                    progress.changed = progress.changed or created
            elif args.command == "remove":
                apply_remove(paths, args, states, observations, result, progress)
            else:
                apply_uninstall(paths, args, states, observations, result, progress, plans)
                if result["cleanup_result"] == "completed":
                    states = release.inspect(paths, selected)
            current_report(paths, args, states, observations, result)
            diagnostics(paths, observations, result)
            result["result"] = "completed" if progress.changed else "noop"
            return 0
    except BlockingIOError as exc:
        raise Blocked("locked", "another noema mutation holds the lock") from exc
    except (OSError, ValueError, RuntimeError) as exc:
        if not progress.changed and not isinstance(exc, IncompleteUninstall):
            if isinstance(exc, Blocked):
                raise
            raise Blocked("operation_blocked", str(exc)) from exc
        row = next((r for r in result["targets"] if r["target"] == getattr(exc, "target", None)), progress.current)
        if row:
            row["result"] = "failed"
            row["backup_id"] = getattr(exc, "backup_id", row["backup_id"])
        result["diagnostics"].append({"state": "error", "code": getattr(exc, "code", "operation_failed"),
                                      "target": row["target"] if row else None, "message": str(exc)})
        result["result"] = "failed"
        states = release.inspect(paths, selected)
        for t in list(observations):
            try:
                observations[t] = observe(paths, (t,), states, allow_damage=True)[t]
            except (Blocked, native.NativeError):
                pass
        if set(observations) == set(selected):
            current_report(paths, args, states, observations, result)
        diagnostics(paths, observations, result)
        return 1
