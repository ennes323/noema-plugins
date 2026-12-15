"""Version-pinned native CLI shapes; no direct tool configuration mutations."""
from __future__ import annotations

import json
import os
from pathlib import Path
import selectors
import shutil
import subprocess
import tempfile
import time

from . import release

TIMEOUT = 120
SHUTDOWN_TIMEOUT = 5
BINARIES = {"claude": "claude", "codex": "codex", "antigravity": "agy"}
OWNER_MARKER = ".antigravity-plugin/noema.json"


class NativeError(RuntimeError):
    pass


def executable(target):
    value = shutil.which(BINARIES[target])
    if value is None:
        raise NativeError("%s is not on PATH; install the native CLI" % BINARIES[target])
    return value


def call(target, *arguments):
    try:
        result = subprocess.run([executable(target), *arguments], capture_output=True,
                                text=True, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise NativeError("%s command failed: %s" % (target, exc)) from exc
    if result.returncode:
        raise NativeError("%s %s exited %s: %s" %
                          (BINARIES[target], " ".join(arguments), result.returncode, result.stderr.strip()))
    return result.stdout


def owned_payload(path):
    """True when the installed folder holds the noema ownership marker that the export wrote."""
    if not isinstance(path, str) or not os.path.isabs(path):
        return False
    try:
        return release.json_read(Path(path) / OWNER_MARKER) == {"marketplace": "noema"}
    except (OSError, ValueError):
        return False


def antigravity_listing():
    try:
        value = json.loads(call("antigravity", "plugin", "list", "--json"))
        if not isinstance(value, list):
            raise ValueError("expected native array")
        items = []
        for row in value:
            name = row.get("name") if isinstance(row, dict) else None
            if not isinstance(name, str) or not name:
                continue
            path = row.get("path")
            if not owned_payload(path):
                # Antigravity names plugins without a marketplace. Other plugins are read only for their name.
                source = row.get("source")
                items.append({"id": name, "marketplace": source if isinstance(source, str) and source else "unknown",
                              "scope": "user", "version": row.get("version"), "enabled": row.get("enabled"),
                              "source": None, "read_from_folder": None, "project_path": None, "native": row})
                continue
            if (not release.ID.fullmatch(name) or Path(path).name != name
                    or type(row.get("enabled")) is not bool
                    or not isinstance(row.get("version"), str) or not release.VERSION.fullmatch(row["version"])):
                raise ValueError("incomplete noema plugin %s: name/path/version/enabled" % name)
            items.append({"id": name, "marketplace": "noema", "scope": "user", "version": row["version"],
                          "enabled": row["enabled"], "source": path, "read_from_folder": path,
                          "project_path": None, "native": row})
        return items
    except (ValueError, TypeError) as exc:
        raise NativeError("antigravity listing failed or incomplete: %s; inspect agy plugin list --json" % exc) from exc


def listing(target, marketplace=False):
    if target == "antigravity":
        if marketplace:
            raise NativeError("Antigravity has no marketplace listing")
        return antigravity_listing()
    args = ("plugin", "marketplace", "list", "--json") if marketplace else ("plugin", "list", "--json")
    try:
        value = json.loads(call(target, *args))
        if target == "codex":
            key = "marketplaces" if marketplace else "installed"
            if (not isinstance(value, dict) or not isinstance(value.get(key), list)
                    or value.get("marketplaceLoadErrors") or value.get("errors")):
                raise ValueError("missing list or marketplace load errors")
            if not marketplace and not isinstance(value.get("available"), list):
                raise ValueError("incomplete installed/available listing")
            value = value[key]
        if not isinstance(value, list):
            raise ValueError("expected native array")
        items, seen = [], set()
        for row in value:
            if not isinstance(row, dict):
                raise ValueError("listing row is not an object")
            if marketplace:
                name = row.get("name")
                if not isinstance(name, str) or not name:
                    raise ValueError("missing marketplace identity")
                if target == "claude":
                    kind = row.get("source")
                    source = row.get("path") if kind == "directory" else row.get("repo") if kind == "github" else row.get("url")
                else:
                    raw = row.get("marketplaceSource")
                    kind, source = (raw.get("sourceType"), raw.get("source")) if isinstance(raw, dict) else (None, None)
                if name != "noema":
                    # Other marketplaces are read only for their name and the source that they state.
                    items.append({"name": name, "kind": kind, "source": source})
                    continue
                if name in seen or (target == "codex" and (kind is None or not isinstance(row.get("root"), str))):
                    raise ValueError("duplicate noema marketplace or missing source/root")
                kinds = ("directory", "git", "github") if target == "claude" else ("local", "git")
                if not isinstance(source, str) or not source or kind not in kinds:
                    raise ValueError("cannot establish marketplace source")
                if kind in ("directory", "local") and not os.path.isabs(source):
                    raise ValueError("local marketplace source is not absolute")
                items.append({"name": name, "kind": kind, "source": source})
                seen.add(name)
            else:
                identity = row.get("id" if target == "claude" else "pluginId")
                if not isinstance(identity, str) or "@" not in identity:
                    raise ValueError("missing installed identity")
                name, market = identity.rsplit("@", 1)
                scope = row.get("scope") if target == "claude" else "user"
                if market != "noema":
                    # Rows of other marketplaces are read only for their identity.
                    # Claude also lists built-in and account-synced plugins. They have no
                    # install path or no install scope, and no marketplace owns them.
                    if target == "claude" and (scope not in ("user", "project", "local")
                                               or not isinstance(row.get("installPath"), str)):
                        continue
                    # Codex also lists remote connector plugins. They have no local payload.
                    if target == "codex" and not (isinstance(row.get("source"), dict) and row["source"].get("source") == "local"):
                        continue
                    items.append({"id": name, "marketplace": market, "scope": scope,
                                  "version": row.get("version"), "enabled": row.get("enabled"),
                                  "source": None, "read_from_folder": row.get("readFromFolder"),
                                  "project_path": row.get("projectPath"), "native": row})
                    continue
                if (not release.ID.fullmatch(name) or not release.ID.fullmatch(market)
                        or scope not in ("user", "project", "local")
                        or type(row.get("enabled")) is not bool
                        or not isinstance(row.get("version"), str) or not release.VERSION.fullmatch(row["version"])):
                    raise ValueError("incomplete installed identity/scope/version/enabled state")
                key = (identity, scope, row.get("projectPath"))
                if key in seen:
                    raise ValueError("duplicate installed entry")
                seen.add(key)
                if target == "codex":
                    raw = row.get("marketplaceSource")
                    payload = row.get("source")
                    if (row.get("installed") is not True or row.get("name") != name or row.get("marketplaceName") != market
                            or not isinstance(raw, dict) or not isinstance(raw.get("source"), str)
                            or not isinstance(raw.get("sourceType"), str)
                            or not isinstance(payload, dict) or not isinstance(payload.get("path"), str)):
                        raise ValueError("incomplete installed ownership evidence")
                else:
                    raw = None
                    if not isinstance(row.get("installPath"), str):
                        raise ValueError("missing installed location")
                items.append({"id": name, "marketplace": market, "scope": scope,
                              "version": row["version"], "enabled": row["enabled"],
                              "source": raw, "read_from_folder": row.get("readFromFolder"),
                              "project_path": row.get("projectPath"), "native": row})
        return items
    except (ValueError, TypeError, KeyError) as exc:
        raise NativeError("%s listing failed or incomplete: %s; inspect %s %s" %
                          (target, exc, target, " ".join(args))) from exc


def add_marketplace(target, root):
    call(target, "plugin", "marketplace", "add", str(root))


def remove_marketplace(target):
    call(target, "plugin", "marketplace", "remove", "noema")


def install(target, name, payload=None):
    if target == "antigravity":
        # agy copies the release payload; installing again replaces the copy and keeps its enabled state.
        call(target, "plugin", "install", str(payload))
        return
    call(target, "plugin", "install" if target == "claude" else "add", name + "@noema",
         *(("--scope", "user") if target == "claude" else ()))


def remove(target, name):
    if target == "antigravity":
        call(target, "plugin", "uninstall", name)
        return
    call(target, "plugin", "uninstall" if target == "claude" else "remove", name + "@noema",
         *(("--scope", "user", "--keep-data") if target == "claude" else ()))


def update_plugin(target, name):
    if target != "claude":
        raise NativeError("per-plugin update is supported only on Claude")
    call(target, "plugin", "update", name + "@noema", "--scope", "user")


def refresh(target):
    if target == "claude":
        call(target, "plugin", "marketplace", "update", "noema")
    else:
        refresh_codex()


def refresh_codex():
    """Only initialize, initialized and G12 P5 plugin/list; bounded shutdown."""
    with tempfile.TemporaryFile() as errors:
        try:
            process = subprocess.Popen([executable("codex"), "app-server", "--listen", "stdio://"],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors)
        except OSError as exc:
            raise NativeError("could not start Codex app-server: %s" % exc) from exc
        selector = selectors.DefaultSelector()
        selector.register(process.stdout, selectors.EVENT_READ)
        pending = b""
        failure = None

        def send(message):
            process.stdin.write((json.dumps(message) + "\n").encode())
            process.stdin.flush()

        def response(request_id):
            nonlocal pending
            deadline = time.monotonic() + TIMEOUT
            while True:
                while b"\n" in pending:
                    line, pending = pending.split(b"\n", 1)
                    value = json.loads(line)
                    if not isinstance(value, dict):
                        raise NativeError("invalid app-server response")
                    if value.get("id") == request_id:
                        if "error" in value or not isinstance(value.get("result"), dict):
                            raise NativeError("app-server RPC failed: %s" % value)
                        return value["result"]
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    raise NativeError("Codex app-server response timed out")
                chunk = os.read(process.stdout.fileno(), 65536)
                if not chunk:
                    raise NativeError("Codex app-server closed before responding")
                pending += chunk
                if len(pending) > 1048576:
                    raise NativeError("Codex app-server response exceeds size limit")

        try:
            send({"id": 1, "method": "initialize", "params": {
                "clientInfo": {"name": "noema", "version": "0.1.0"},
                "capabilities": {"experimentalApi": True}}})
            response(1)
            send({"method": "initialized"})
            send({"id": 2, "method": "plugin/list", "params": {
                "marketplaceKinds": ["local"], "forceRefetch": False}})
            result = response(2)
            if (not isinstance(result.get("marketplaces"), list)
                    or not isinstance(result.get("marketplaceLoadErrors"), list) or result["marketplaceLoadErrors"]):
                raise NativeError("Codex plugin/list failed or incomplete")
        except (OSError, ValueError, NativeError) as exc:
            failure = NativeError(str(exc))
        finally:
            selector.close()
            try:
                process.stdin.close()
            except (OSError, ValueError) as exc:
                if failure is None:
                    failure = NativeError(str(exc))
            try:
                try:
                    process.wait(timeout=SHUTDOWN_TIMEOUT)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    try:
                        process.wait(timeout=SHUTDOWN_TIMEOUT)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=SHUTDOWN_TIMEOUT)
                    if failure is None:
                        failure = NativeError("Codex app-server did not shut down after stdin closed")
            except (OSError, subprocess.TimeoutExpired) as exc:
                if failure is None:
                    failure = NativeError(str(exc))
            finally:
                try:
                    process.stdout.close()
                except (OSError, ValueError) as exc:
                    if failure is None:
                        failure = NativeError(str(exc))
        if failure:
            raise failure
        if process.returncode:
            errors.seek(0)
            raise NativeError("Codex app-server exited %s: %s" %
                              (process.returncode, errors.read().decode(errors="replace")))


def cached_version(paths, name, version):
    path = paths.codex / "plugins/cache/noema" / name / version / MANIFEST
    try:
        manifest = release.json_read(path)
        if manifest.get("name") != name or not isinstance(manifest.get("version"), str):
            raise ValueError("invalid cached manifest")
        return manifest["version"]
    except (OSError, ValueError) as exc:
        raise NativeError("cannot verify installed Codex cache manifest %s: %s" % (path, exc)) from exc


MANIFEST = ".codex-plugin/plugin.json"
