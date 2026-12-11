"""Read-only planning followed by locked, durable per-target application."""
from __future__ import annotations

import json
import re

from . import backup, fsops, markers
from .backup import Blocked, Mutation, Plan


def payload(paths):
    manifest_path = paths.payload / "manifest.json"
    backup.safe_file(manifest_path)
    try:
        manifest = json.loads(fsops.read_bytes(manifest_path))
        if (manifest["id"] != "noema-core" or manifest["kind"] != "instructions"
                or manifest["payload"] != "noema-core.md"
                or type(manifest["max_bytes"]) is not int or manifest["max_bytes"] < 0
                or not isinstance(manifest["version"], str)
                or not re.fullmatch(markers.SEMVER, manifest["version"])):
            raise ValueError("invalid payload manifest")
        file = paths.payload / "noema-core.md"
        backup.safe_file(file)
        data = fsops.read_bytes(file)
        markers.validate_payload(data, manifest["max_bytes"])
        return data, manifest["version"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise Blocked("invalid_payload", str(exc)) from exc


def add_mutation(plan, paths, key, data, snapshot):
    target, path = paths.known[key]
    before = snapshot[1]
    mode = before["mode"] if before["exists"] else (0o666 & ~fsops.umask())
    if before != backup.file_state(data, mode):
        plan.mutations.append(Mutation(key, target, path, before, data, mode if data is not None else None))


def target_plan(paths, target, operation, mode, drop_block, data, version):
    plan = Plan(target, operation, version)
    key = "claude-rules" if target == "claude" else "codex-agents"
    path = paths.known[key][1]
    backup.safe_file(path)
    if target == "codex" and backup.info(paths.codex / "AGENTS.override.md") is not None:
        if operation in ("install", "update"):
            raise Blocked("shadowed", "AGENTS.override.md exists; remove it before installing or updating", target)
        plan.warnings.append({"code": "shadowed", "message": "AGENTS.override.md shadows the instructions"})
    snapshot = backup.snapshot(path)
    original, before = snapshot
    original = original if original is not None else b""
    try:
        block = markers.parse(original)
    except markers.MarkerError as exc:
        raise Blocked("malformed_markers", str(exc), target) from exc
    if target == "claude" and before["exists"] and block is None:
        if operation == "remove":
            plan.warnings.append({"code": "collision", "message": "unmanaged noema-core.md was left in place"})
            return plan
        raise Blocked("collision", "unmanaged rules/noema-core.md exists", target)
    expected = markers.render(data, version)
    if block is not None and block.payload != data and not block.intact:
        difference = markers.diff(block.payload, data)
        if operation != "remove":
            raise Blocked("edited_block", "managed payload was edited; review the diff", target, difference)
        plan.warnings.append({"code": "edited_block", "message": "removing an edited block after backup", "diff": difference})
    if operation == "install":
        if block is not None and (block.version != version or block.payload != data or not block.intact):
            raise Blocked("update_required", "installed block differs; run noema instructions update", target)
        result = original
        if drop_block is not None and target == "codex":
            try:
                result = markers.drop(result, drop_block)
                block = markers.parse(result)
            except markers.MarkerError as exc:
                raise Blocked("invalid_drop_block", str(exc), target) from exc
        if target == "codex" and mode == "replace":
            result = expected
        elif block is None:
            result = markers.append(result, expected)
        if target == "codex" and mode == "append" and re.search(br"<!--\s*(?!noema:)[A-Za-z0-9._-]+:begin\b", result):
            plan.warnings.append({"code": "foreign_block", "message": "another harness block is present; use --drop-block NAME to remove it explicitly"})
        add_mutation(plan, paths, key, result, snapshot)
        if target == "claude" and mode == "replace":
            main_path = paths.known["claude-main"][1]
            backup.safe_file(main_path)
            main_snapshot = backup.snapshot(main_path)
            # A Claude replace covers both files even when rules are unchanged.
            if main_snapshot[1]["exists"]:
                if not any(m.key == key for m in plan.mutations):
                    plan.mutations.append(Mutation(key, target, path, before, original, before["mode"]))
                add_mutation(plan, paths, "claude-main", None, main_snapshot)
            elif plan.mutations:
                plan.mutations.append(Mutation("claude-main", target, main_path,
                                               main_snapshot[1], None, None))
    elif operation == "update":
        if block is None:
            raise Blocked("not_installed", "noema-core is absent; run noema instructions install", target)
        if block.version != version or block.payload != data or not block.intact:
            add_mutation(plan, paths, key, markers.splice(original, block, expected), snapshot)
    elif operation == "remove" and block is not None:
        result = markers.splice(original, block, b"")
        add_mutation(plan, paths, key, None if target == "claude" and not result else result, snapshot)
    plan.created_dirs = backup.missing_dirs(paths, plan.mutations)
    return plan


def plan(paths, args):
    # Storage links must be rejected during the write-free preflight too.
    backup.safe_dirs(paths.storage / "backups")
    backup.safe_file(paths.storage / "lock")
    if args.operation == "restore":
        return backup.restore_plan(paths, args.backup_id)
    data, version = payload(paths)
    targets = ("claude", "codex") if args.target == "both" else (args.target,)
    plans, errors = [], []
    for target in targets:
        try:
            plans.append(target_plan(paths, target, args.operation, args.mode,
                                     args.drop_block, data, version))
        except Blocked as exc:
            if exc.target is None:
                exc.target = target
            errors.append(exc)
    if errors:
        raise errors[0]
    return plans


def execute(paths, args, result):
    plans = plan(paths, args)
    result["targets"] = [{"target": p.target, "result": "unattempted", "backup_id": None,
                          "paths": [str(m.path) for m in p.mutations], "warnings": p.warnings}
                         for p in plans]
    result["warnings"] = [dict(w, target=p.target) for p in plans for w in p.warnings]
    if not any(p.mutations for p in plans):
        result["result"] = "noop"
        for entry in result["targets"]:
            entry["result"] = "noop"
        return 0
    if args.dry_run:
        result["result"] = "dry_run"
        for entry, p in zip(result["targets"], plans):
            entry["result"] = "planned" if p.mutations else "noop"
        return 0
    if backup.info(paths.storage) is None:
        try:
            fsops.make_dir(paths.storage, 0o700)
            result["initialized"] = True
        except FileExistsError:
            # Another first-time mutation may have initialized the directory.
            backup.safe_dirs(paths.storage)
    backup.safe_dirs(paths.storage)
    backup.safe_file(paths.storage / "lock")
    try:
        with fsops.lock(paths.storage / "lock") as created_lock:
            result["initialized"] = result["initialized"] or bool(created_lock)
            plans = plan(paths, args)
            result["warnings"] = [dict(w, target=p.target) for p in plans for w in p.warnings]
            result["targets"] = [{"target": p.target, "result": "unattempted", "backup_id": None,
                                  "paths": [str(m.path) for m in p.mutations], "warnings": p.warnings}
                                 for p in plans]
            if not any(p.mutations for p in plans):
                result["result"] = "noop"
                for entry in result["targets"]:
                    entry["result"] = "noop"
                return 0
            for entry, p in zip(result["targets"], plans):
                try:
                    if p.mutations:
                        entry["backup_id"] = backup.apply(paths, p)
                    entry["result"] = "completed"
                except OSError as exc:
                    entry["result"] = "failed"
                    entry["backup_id"] = getattr(exc, "backup_id", None)
                    result["diagnostics"].append({"state": "error", "code": "operation_failed", "target": p.target, "message": str(exc)})
                    result["result"] = "failed"
                    return 1
            result["result"] = "completed"
            return 0
    except OSError as exc:
        result["initialized"] = result["initialized"] or getattr(exc, "lock_created", False)
        if isinstance(exc, BlockingIOError):
            raise Blocked("locked", "another instruction mutation holds the lock") from exc
        raise
