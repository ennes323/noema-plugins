"""Immutable release preparation and atomic, per-target publication."""
from __future__ import annotations

import copy
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import uuid

from . import backup, fsops
from .backup import Blocked

CATALOGS = {"claude": ".claude-plugin/marketplace.json",
            "codex": ".agents/plugins/marketplace.json",
            "antigravity": ".antigravity-plugin/marketplace.json"}
MANIFESTS = {"claude": ".claude-plugin/plugin.json", "codex": ".codex-plugin/plugin.json",
             "antigravity": ".antigravity-plugin/plugin.json"}
# Releases before Antigravity support have no Antigravity catalog.
OPTIONAL_CATALOGS = ("antigravity",)
DEPRECATION_TARGETS = ("claude", "codex")
COMMIT = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.+-]+)?$")
DEFAULT_SOURCE = "https://github.com/ennes323/noema-plugins"


def root(paths):
    return paths.storage / "marketplace"


def json_read(path):
    backup.safe_file(path)
    value = json.loads(fsops.read_bytes(path))
    if not isinstance(value, dict):
        raise ValueError("expected JSON object: %s" % path)
    return value


def mkdir(path):
    backup.safe_dirs(path)
    if backup.info(path) is None:
        mkdir(path.parent)
        fsops.make_dir(path, 0o700)


def git(paths, *args):
    # Ignore inherited Git config, credentials, hooks and worktree variables.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT="0")
    command = ["git", "-c", "core.hooksPath=" + os.devnull,
               "-c", "credential.helper=",
               "--git-dir=" + str(paths.storage / "channel.git"), *args]
    source = os.environ.get("NOEMA_SOURCE", DEFAULT_SOURCE)
    if args and args[0] == "fetch" and (os.path.exists(source) or source.startswith("file://")):
        command[1:1] = ["-c", "protocol.file.allow=always"]
    try:
        completed = subprocess.run(command, env=env, capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Blocked("channel_failed", "release channel command failed: %s" % exc) from exc
    if completed.returncode:
        raise Blocked("channel_failed", completed.stderr.decode(errors="replace").strip())
    return completed.stdout


def fetched(paths):
    ref = paths.storage / "channel.git/refs/noema/channel"
    if not ref.exists():
        return None
    try:
        backup.safe_file(ref)
        value = fsops.read_bytes(ref).decode().strip()
        return value if COMMIT.fullmatch(value) else None
    except (OSError, UnicodeError, Blocked):
        return None


def fetch(paths):
    mirror = paths.storage / "channel.git"
    backup.safe_dirs(mirror)
    if not mirror.exists():
        git(paths, "init", "--bare")
    git(paths, "fetch", "--no-tags", "--no-write-fetch-head", "--no-auto-gc",
        os.environ.get("NOEMA_SOURCE", DEFAULT_SOURCE), "+HEAD:refs/noema/channel")
    commit = git(paths, "rev-parse", "refs/noema/channel^{commit}").decode().strip()
    if not COMMIT.fullmatch(commit):
        raise Blocked("invalid_release", "channel did not resolve to a full commit id")
    return commit


def relative(value):
    if (not isinstance(value, str) or not value.startswith("./") or "\\" in value
            or any(ord(c) < 32 for c in value)
            or any(p in ("", ".", "..") for p in value[2:].split("/"))):
        raise ValueError("invalid or escaping catalog path: %r" % value)
    return value[2:]


def source(entry, target):
    value = entry.get("source")
    if target == "codex":
        if not isinstance(value, dict) or value.get("source") != "local":
            raise ValueError("Codex catalog source must be local")
        value = value.get("path")
    return relative(value)


def read_catalog(base, target, published=False):
    catalog = json_read(base / CATALOGS[target])
    if catalog.get("name") != "noema" or not isinstance(catalog.get("plugins"), list):
        raise ValueError("invalid %s catalog" % target)
    plugins, commits = {}, set()
    for item in catalog["plugins"]:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not ID.fullmatch(item["name"]):
            raise ValueError("invalid plugin identity")
        name = item["name"]
        if name in plugins:
            raise ValueError("duplicate plugin: %s" % name)
        namepath = source(item, target)
        if published:
            parts = namepath.split("/")
            if len(parts) < 5 or parts[0] != "releases" or not COMMIT.fullmatch(parts[1]):
                raise ValueError("published catalog must point into one immutable release")
            commits.add(parts[1])
            pluginpath = "/".join(parts[2:])
        else:
            pluginpath = namepath
        if not pluginpath.startswith("plugins/%s/" % target):
            raise ValueError("catalog entry must start with ./plugins/%s/" % target)
        payload = base / namepath
        backup.safe_dirs(payload)
        manifest = json_read(payload / MANIFESTS[target])
        version = manifest.get("version")
        if manifest.get("name") != name or not isinstance(version, str) or not VERSION.fullmatch(version):
            raise ValueError("invalid plugin manifest: %s" % name)
        plugins[name] = {"id": name, "version": version, "path": str(payload), "entry": item}
    if len(commits) > 1:
        raise ValueError("catalog entries point into different releases")
    return catalog, plugins, next(iter(commits), None)


def validate(directory):
    def unlistable(exc):
        raise ValueError("release directory cannot be listed: %s" %
                         Path(exc.filename).relative_to(directory)) from exc

    try:
        backup.safe_dirs(directory)
        if not directory.is_dir():
            raise ValueError("release directory missing")
        for parent, dirs, files in os.walk(directory, onerror=unlistable, followlinks=False):
            for name in dirs + files:
                mode = os.lstat(Path(parent) / name).st_mode
                if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                    raise ValueError("release contains a link or special file")
        manifest = json_read(directory / "noema/manifest.json")
        if type(manifest.get("release_format")) is not int or manifest["release_format"] != 1:
            raise ValueError("unsupported release_format; supported: 1")
        catalogs, plugins = {}, {}
        for target in CATALOGS:
            if target in OPTIONAL_CATALOGS and not (directory / CATALOGS[target]).exists():
                catalogs[target], plugins[target] = None, {}
                continue
            catalogs[target], plugins[target], _ = read_catalog(directory, target)
        deprecated = {target: {} for target in DEPRECATION_TARGETS}
        if (directory / "deprecations.json").exists():
            deprecated = json_read(directory / "deprecations.json")
            if set(deprecated) != set(DEPRECATION_TARGETS):
                raise ValueError("deprecations requires claude and codex objects")
            for target, entries in deprecated.items():
                if not isinstance(entries, dict):
                    raise ValueError("invalid deprecations")
                for name, value in entries.items():
                    if (name not in plugins[target] or not isinstance(value, dict)
                            or set(value) != {"replaced_by"} or (value["replaced_by"] is not None
                            and (not isinstance(value["replaced_by"], str) or not ID.fullmatch(value["replaced_by"])))):
                        raise ValueError("invalid deprecated entry: %s" % name)
        deprecated = dict(deprecated, **{t: {} for t in CATALOGS if t not in deprecated})
        return {"directory": directory, "catalogs": catalogs, "plugins": plugins, "deprecations": deprecated}
    except (OSError, ValueError, Blocked) as exc:
        raise Blocked("invalid_release", "invalid release %s: %s" % (directory, exc)) from exc


def materialize(paths, commit):
    if not COMMIT.fullmatch(commit):
        raise Blocked("invalid_release", "invalid release id")
    releases = root(paths) / "releases"
    mkdir(releases)
    destination = releases / commit
    if backup.info(destination) is not None:
        return validate(destination)
    temporary = Path(tempfile.mkdtemp(prefix=".prepare-", dir=releases))
    try:
        archive = git(paths, "archive", "--format=tar", commit)
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tree:
            members = tree.getmembers()
            for member in members:
                parts = PurePosixPath(member.name).parts
                if (not parts or member.name.startswith("/") or ".." in parts
                        or "\\" in member.name or not (member.isfile() or member.isdir())):
                    raise Blocked("invalid_release", "unsafe archive member: %s" % member.name)
            # All members were checked before extraction; only files/dirs are allowed.
            for member in members:
                path = temporary / member.name
                if member.isdir():
                    path.mkdir(parents=True, exist_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with tree.extractfile(member) as src, path.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
                    path.chmod(member.mode & 0o7777)
        validate(temporary)
        os.rename(temporary, destination)
        fsops.sync_dir(releases)
        return validate(destination)
    except (tarfile.TarError, OSError, ValueError) as exc:
        raise Blocked("invalid_release", str(exc)) from exc
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)


def publish(paths, prepared, target):
    # Recheck payload existence before constructing or publishing the catalog.
    checked = validate(prepared["directory"])
    commit = prepared["directory"].name
    if checked["catalogs"][target] is None:
        raise Blocked("invalid_release", "release %s has no %s catalog" % (commit, target), target)
    catalog = copy.deepcopy(checked["catalogs"][target])
    for item in catalog["plugins"]:
        path = "./releases/%s/%s" % (commit, source(item, target))
        if target != "codex":
            item["source"] = path
        else:
            item["source"]["path"] = path
    path = root(paths) / CATALOGS[target]
    backup.safe_file(path)
    data = (json.dumps(catalog, indent=2, ensure_ascii=True) + "\n").encode()
    if path.exists() and fsops.read_bytes(path) == data:
        return False
    mkdir(path.parent)
    fsops.atomic_write(path, data, 0o644)
    return True


def unpublish(paths, target):
    path = root(paths) / CATALOGS[target]
    backup.safe_file(path)
    if backup.info(path) is None:
        return False
    fsops.unlink(path)
    fsops.sync_dir(path.parent)
    return True


def switch(paths, commit):
    path = paths.storage / "src"
    if backup.info(path) is not None and not path.is_symlink():
        raise Blocked("root_damage", "src is a real directory or file; setup will not delete it")
    link = "marketplace/releases/" + commit
    before = os.readlink(path) if path.is_symlink() else None
    if before == link:
        return False
    temporary = paths.storage / (".src-%s.tmp" % uuid.uuid4().hex)
    try:
        os.symlink(link, temporary)
        fsops.replace(temporary, path)
        fsops.sync_dir(paths.storage)
    except OSError:
        # Keep the prior activation pointer if replacement completed but sync failed.
        # Native work and published catalogs remain; this is not a release rollback.
        if path.is_symlink() and os.readlink(path) == link:
            if before is None:
                fsops.unlink(path)
            else:
                if temporary.is_symlink():
                    temporary.unlink()
                os.symlink(before, temporary)
                fsops.replace(temporary, path)
            fsops.sync_dir(paths.storage)
        raise
    finally:
        if temporary.is_symlink():
            temporary.unlink()
    return True


def src_release(paths):
    src = paths.storage / "src"
    if not src.is_symlink():
        raise ValueError("src is missing or is a real directory/file")
    link = os.readlink(src)
    if not link.startswith("marketplace/releases/") or not COMMIT.fullmatch(link.split("/")[-1]) or len(link.split("/")) != 3:
        raise ValueError("src must be a relative link to an owned release")
    return validate(root(paths) / "releases" / link.split("/")[-1])


def inspect(paths, targets):
    """Read-only damage detection; registration decides whether absence blocks."""
    states = {}
    try:
        active_src = src_release(paths)
        src_error = None
    except (ValueError, Blocked, OSError) as exc:
        active_src, src_error = None, str(exc)
    for target in targets:
        state = {"release": None, "plugins": {}, "deprecations": {}, "damage": None}
        try:
            catalog, plugins, commit = read_catalog(root(paths), target, published=True)
            if commit is None:
                # Empty catalogs have no entry paths. Match the complete catalog
                # to an intact release; independent publication can leave src newer.
                prepared = active_src if active_src and catalog == active_src["catalogs"][target] else None
                if prepared is None:
                    for directory in sorted((root(paths) / "releases").iterdir()):
                        if not COMMIT.fullmatch(directory.name):
                            continue
                        try:
                            candidate = validate(directory)
                        except Blocked:
                            continue
                        if catalog == candidate["catalogs"][target]:
                            prepared = candidate
                            break
                if prepared is None:
                    raise ValueError("empty catalog has no matching intact release")
                commit = prepared["directory"].name
            else:
                prepared = validate(root(paths) / "releases" / commit)
            if prepared["catalogs"][target] is None:
                raise ValueError("release %s has no %s catalog" % (commit, target))
            expected = copy.deepcopy(prepared["catalogs"][target])
            for entry in expected["plugins"]:
                path = "./releases/%s/%s" % (commit, source(entry, target))
                if target != "codex":
                    entry["source"] = path
                else:
                    entry["source"]["path"] = path
            if catalog != expected:
                raise ValueError("active catalog differs from its immutable release")
            state.update(release=commit, plugins=plugins, deprecations=prepared["deprecations"][target])
            if src_error:
                raise ValueError(src_error)
        except (OSError, ValueError, Blocked) as exc:
            fix = ("run noema setup to republish the catalog from the intact src release" if active_src
                   else "use a fresh bootstrap clone and run noema setup to fetch and restore the root and src")
            if backup.info(paths.storage / "src") is not None and not (paths.storage / "src").is_symlink():
                fix = "move the real src directory/file aside manually; setup refuses to delete it"
            state["damage"] = {"message": str(exc), "fix": fix}
        states[target] = state
    return states
