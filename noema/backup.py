"""Durable per-target backups, receipts, and restore preflight."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import errno
import json
from pathlib import Path
import re
import stat
import uuid

from . import fsops, markers

BACKUP_ID = re.compile(r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$")


class Blocked(ValueError):
    def __init__(self, code, message, target=None, diff=None):
        super().__init__(message)
        self.code, self.target, self.diff = code, target, diff


class ApplyError(OSError):
    def __init__(self, message, backup_id):
        super().__init__(message)
        self.backup_id = backup_id


def info(path):
    try:
        return fsops.lstat(path)
    except FileNotFoundError:
        return None


def safe_dirs(path):
    for directory in reversed((Path(path), *Path(path).parents)):
        entry = info(directory)
        if entry is not None and not stat.S_ISDIR(entry.st_mode):
            raise Blocked("symlink_unsupported", "not a real directory: %s" % directory)


def safe_file(path):
    safe_dirs(Path(path).parent)
    entry = info(path)
    if entry is not None and not stat.S_ISREG(entry.st_mode):
        raise Blocked("symlink_unsupported", "not a regular non-symlink file: %s" % path)


def snapshot(path):
    entry = info(path)
    if entry is None:
        return None, file_state(None, None)
    kind = ("file" if stat.S_ISREG(entry.st_mode) else
            "directory" if stat.S_ISDIR(entry.st_mode) else
            "symlink" if stat.S_ISLNK(entry.st_mode) else "other")
    data = fsops.read_bytes(path) if kind == "file" else None
    return data, {"exists": True, "type": kind,
                  "sha256": markers.sha256(data) if kind == "file" else None,
                  "mode": entry.st_mode & 0o7777}


def state(path):
    return snapshot(path)[1]


def file_state(data, mode):
    return {"exists": data is not None, "type": "file" if data is not None else "absent",
            "sha256": markers.sha256(data) if data is not None else None,
            "mode": mode if data is not None else None}


@dataclass
class Mutation:
    key: str
    target: str
    path: Path
    before: dict
    data: bytes | None
    mode: int | None

    @property
    def after(self):
        return file_state(self.data, self.mode)


@dataclass
class Plan:
    target: str
    operation: str
    version: str
    mutations: list = field(default_factory=list)
    created_dirs: list = field(default_factory=list)
    remove_dirs: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    restored_from: str | None = None


def missing_dirs(paths, mutations):
    needed = set()
    for mutation in mutations:
        if mutation.data is None:
            continue
        directory = mutation.path.parent
        while info(directory) is None:
            if directory not in paths.allowed_dirs or directory == paths.home or paths.storage in directory.parents:
                raise Blocked("unsupported_parent", "create the configured root's parent first: %s" % directory)
            needed.add(directory)
            directory = directory.parent
    return sorted(needed, key=lambda p: (len(p.parts), str(p)))


def persist(path, receipt):
    fsops.atomic_write(path, (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode(), 0o600)


def apply(paths, plan):
    backups = paths.storage / "backups"
    if info(backups) is None:
        fsops.make_dir(backups, 0o700)
    backup_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:8]
    directory = backups / backup_id
    fsops.make_dir(directory, 0o700)
    fsops.make_dir(directory / "files", 0o700)
    receipt_path = directory / "receipt.json"
    receipt = {"schema_version": 1, "backup_id": backup_id,
               "timestamp": datetime.now(timezone.utc).isoformat(),
               "target": plan.target, "operation": plan.operation, "version": plan.version,
               "state": "started", "created_dirs": [str(p) for p in plan.created_dirs],
               "files": [{"key": m.key, "copy": "files/" + m.key, "target": m.target,
                          "path": str(m.path), "op": "delete" if m.data is None else "write",
                          "before": m.before, "after": m.after} for m in plan.mutations]}
    if plan.restored_from is not None:
        receipt["restored_from"] = plan.restored_from
    try:
        # A replace may publish the receipt before its directory fsync fails.
        persist(receipt_path, receipt)
        for mutation in plan.mutations:
            if state(mutation.path) != mutation.before:
                raise OSError("target changed after locked preflight: %s" % mutation.path)
            if mutation.before["exists"]:
                data = fsops.read_bytes(mutation.path)
                if markers.sha256(data) != mutation.before["sha256"]:
                    raise OSError("target changed before backup: %s" % mutation.path)
                copy = directory / "files" / mutation.key
                fsops.atomic_write(copy, data, 0o600)
                if markers.sha256(fsops.read_bytes(copy)) != mutation.before["sha256"]:
                    raise OSError("backup copy verification failed")
        for created in plan.created_dirs:
            fsops.make_dir(created, 0o777 & ~fsops.umask())
        for mutation in plan.mutations:
            safe_file(mutation.path)
            if state(mutation.path) != mutation.before:
                raise OSError("target changed before write: %s" % mutation.path)
            if mutation.data is None:
                if mutation.before["exists"]:
                    fsops.delete(mutation.path)
            else:
                fsops.atomic_write(mutation.path, mutation.data, mutation.mode)
        for directory_to_remove in sorted(plan.remove_dirs, key=lambda p: len(p.parts), reverse=True):
            safe_dirs(directory_to_remove)
            if info(directory_to_remove) is not None:
                try:
                    fsops.rmdir(directory_to_remove)
                except OSError as exc:
                    if exc.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                        raise
                else:
                    fsops.sync_dir(directory_to_remove.parent)
        for entry in receipt["files"]:
            observed = state(Path(entry["path"]))
            if observed != entry["after"]:
                raise OSError("post-operation state differs from plan")
            entry["after"] = observed
        receipt["state"] = "completed"
        persist(receipt_path, receipt)
        return backup_id
    except Exception as exc:
        receipt["state"] = "failed"
        receipt["error"] = str(exc)
        for entry in receipt["files"]:
            entry["planned_after"] = entry["after"]
            try:
                entry["after"] = state(Path(entry["path"]))
            except OSError as observation_error:
                entry["after"] = {"exists": None, "type": "unknown", "sha256": None, "mode": None}
                entry["observation_error"] = str(observation_error)
        try:
            persist(receipt_path, receipt)
        except Exception:
            pass
        raise ApplyError(str(exc), backup_id) from exc


def validate_state(value):
    if not isinstance(value, dict) or set(value) != {"exists", "type", "sha256", "mode"}:
        raise Blocked("invalid_receipt", "invalid per-path state")
    if value["exists"] is False:
        if value != file_state(None, None):
            raise Blocked("invalid_receipt", "invalid absent state")
    elif (value["exists"] is not True or value["type"] != "file"
          or not isinstance(value["sha256"], str)
          or not re.fullmatch(r"[0-9a-f]{64}", value["sha256"])
          or type(value["mode"]) is not int or not 0 <= value["mode"] <= 0o7777):
        raise Blocked("invalid_receipt", "invalid file state")


def restore_plan(paths, backup_id):
    if not BACKUP_ID.fullmatch(backup_id):
        raise Blocked("invalid_backup_id", "backup id has an invalid format")
    directory = paths.storage / "backups" / backup_id
    safe_dirs(directory / "files")
    if info(directory / "files") is None:
        raise Blocked("invalid_backup", "missing backup directory")
    receipt_path = directory / "receipt.json"
    safe_file(receipt_path)
    try:
        receipt = json.loads(fsops.read_bytes(receipt_path))
    except (OSError, ValueError) as exc:
        raise Blocked("invalid_receipt", "cannot read receipt: %s" % exc) from exc
    if (not isinstance(receipt, dict) or receipt.get("schema_version") != 1
            or receipt.get("backup_id") != backup_id or receipt.get("state") != "completed"
            or receipt.get("target") not in ("claude", "codex")
            or not isinstance(receipt.get("version"), str)
            or not re.fullmatch(markers.SEMVER, receipt["version"])):
        raise Blocked("invalid_receipt", "restore requires a completed valid receipt")
    entries, created_dirs = receipt.get("files"), receipt.get("created_dirs")
    if not isinstance(entries, list) or not entries or not isinstance(created_dirs, list):
        raise Blocked("invalid_receipt", "receipt files and created_dirs are required")
    plan = Plan(receipt["target"], "restore", receipt["version"],
                restored_from=backup_id)
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise Blocked("invalid_receipt", "invalid path entry")
        key = entry.get("key")
        if not isinstance(key, str) or key not in paths.known or key in seen:
            raise Blocked("invalid_receipt", "unknown or duplicate instruction path")
        seen.add(key)
        target, path = paths.known[key]
        if (entry.get("path") != str(path) or entry.get("target") != target
                or target != plan.target or entry.get("copy") != "files/" + key
                or entry.get("op") not in ("write", "delete")):
            raise Blocked("invalid_receipt", "foreign receipt path or copy")
        validate_state(entry.get("before"))
        validate_state(entry.get("after"))
        safe_file(path)
        if state(path) != entry["after"]:
            raise Blocked("post_state_changed", "current bytes, type, or mode differ from receipt: %s" % path)
        data = None
        if entry["before"]["exists"]:
            copy = directory / "files" / key
            safe_file(copy)
            try:
                data = fsops.read_bytes(copy)
            except OSError as exc:
                raise Blocked("invalid_backup", "missing backup copy: %s" % copy) from exc
            if markers.sha256(data) != entry["before"]["sha256"]:
                raise Blocked("invalid_backup", "backup hash differs from receipt: %s" % copy)
        plan.mutations.append(Mutation(key, target, path, entry["after"], data, entry["before"]["mode"]))
    allowed_dirs = ({paths.claude, paths.claude / "rules"} if plan.target == "claude"
                    else {paths.codex})
    for value in created_dirs:
        if (not isinstance(value, str) or Path(value) not in allowed_dirs
                or str(Path(value)) != value or Path(value) == paths.home
                or paths.storage == Path(value) or paths.storage in Path(value).parents
                or not any(Path(value) in m.path.parents for m in plan.mutations)):
            raise Blocked("invalid_receipt", "foreign created_dirs entry")
        safe_dirs(Path(value))
    if len(set(created_dirs)) != len(created_dirs):
        raise Blocked("invalid_receipt", "duplicate created_dirs entry")
    plan.remove_dirs = [Path(p) for p in created_dirs]
    plan.created_dirs = missing_dirs(paths, plan.mutations)
    if plan.target == "codex" and info(paths.codex / "AGENTS.override.md") is not None:
        plan.warnings.append({"code": "shadowed", "message": "AGENTS.override.md shadows the restored instructions"})
    return [plan]
