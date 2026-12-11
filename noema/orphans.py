"""Read-only orphan evidence and residue sizes. Never infer installation from caches."""
from __future__ import annotations

import os
from pathlib import Path

from . import backup, fsops, release
from .backup import Blocked


def size(path):
    total = 0
    if not path.exists() or path.is_symlink():
        return 0
    if path.is_file():
        return path.stat().st_size
    for directory, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [d for d in dirs if not (Path(directory) / d).is_symlink()]
        for name in files:
            file = Path(directory) / name
            if not file.is_symlink() and file.is_file():
                total += file.stat().st_size
    return total


def report(paths, target, marketplaces, installed, owned, result):
    if target == "antigravity":
        # agy keeps no cache or configuration entries apart from the installed copy.
        return
    # Only noema identities can be orphans: entries of other marketplaces belong to the harness or the user.
    missing = "noema" not in {row["name"] for row in marketplaces}
    identities = {row["id"] + "@" + row["marketplace"] for row in installed}
    items = []
    for row in installed:
        if row["marketplace"] == "noema" and missing:
            items.append({"kind": "plugin_entry", "id": row["id"] + "@" + row["marketplace"],
                          "owned": False, "reason": "marketplace missing; source/scope ownership is unresolved",
                          "fix": "%s plugin %s %s@%s" % (target, "uninstall" if target == "claude" else "remove", row["id"], row["marketplace"])})
    try:
        if target == "codex":
            try:
                import tomllib
            except ImportError:
                result["diagnostics"].append({"state": "unknown", "code": "tomllib_unavailable", "target": target,
                                              "reason": "Python below 3.11 cannot inspect Codex config.toml orphans"})
            else:
                config = paths.codex / "config.toml"
                if config.exists():
                    backup.safe_file(config)
                    value = tomllib.loads(fsops.read_bytes(config).decode())
                    for identity in value.get("plugins", {}):
                        if identity.endswith("@noema") and missing and identity not in identities:
                            items.append({"kind": "plugin_entry", "id": identity, "owned": False,
                                          "reason": "configured marketplace missing; ownership unresolved",
                                          "fix": "codex plugin remove " + identity})
                    for key in value.get("hooks", {}).get("state", {}):
                        identity = key.split(":", 1)[0]
                        if identity.endswith("@noema") and identity not in identities:
                            items.append({"kind": "hook_trust", "id": identity, "path": str(config),
                                          "owned": False, "reason": "plugin absent; retained trust is report-only"})
            result["diagnostics"].append({"state": "unknown", "code": "hook_trust_unknown", "target": target,
                                          "reason": "effective hook trust has no proven write-free inspection"})
        else:
            result["diagnostics"].append({"state": "not_applicable", "code": "hook_trust_not_applicable", "target": target,
                                          "reason": "Claude has no observed plugin hook trust registry"})
            configured = set()
            for path, key in ((paths.claude / "plugins/installed_plugins.json", "plugins"),
                              (paths.claude / "settings.json", "enabledPlugins")):
                if path.exists():
                    configured.update(release.json_read(path).get(key, {}))
            for identity in sorted(configured - identities):
                if identity.endswith("@noema") and missing:
                    items.append({"kind": "plugin_entry", "id": identity, "owned": False,
                                  "reason": "native configuration refers to a missing marketplace",
                                  "fix": "claude plugin uninstall " + identity + " --scope user --keep-data"})
    except (OSError, ValueError, Blocked) as exc:
        result["diagnostics"].append({"state": "unknown", "code": "orphan_config_unreadable", "target": target,
                                      "reason": str(exc)})
    cache = (paths.claude if target == "claude" else paths.codex) / "plugins/cache/noema"
    residues = []
    known_user_ids = set(result.get("owned_ids", {}).get(target, []))
    try:
        backup.safe_dirs(cache)
    except Blocked as exc:
        result["diagnostics"].append({"state": "unknown", "code": "orphan_config_unreadable", "target": target, "reason": str(exc)})
        return
    if cache.is_dir() and not cache.is_symlink():
        residues.append({"kind": "cache", "path": str(cache), "size_bytes": size(cache), "owned": owned and bool(known_user_ids)})
        for directory in sorted(cache.iterdir()):
            if directory.is_dir() and not directory.is_symlink():
                installed_here = any(row["marketplace"] == "noema" and row["id"] == directory.name for row in installed)
                markers = [p for p in directory.rglob(".orphaned_at") if p.is_file() and not p.is_symlink()]
                if not installed_here and (markers or target == "codex"):
                    items.append({"kind": "residual_cache", "path": str(directory), "size_bytes": size(directory),
                                  "owned": owned and directory.name in known_user_ids,
                                  "reason": "native orphan marker" if markers else "plugin absent in successful listing"})
    if target == "claude":
        data = paths.claude / "plugins/data"
        if data.is_dir() and not data.is_symlink():
            names = {row["id"] for row in installed if row["marketplace"] == "noema" and row["scope"] == "user"}
            names.update(result.get("owned_ids", {}).get(target, []))
            for name in sorted(names):
                directory = data / (name + "-noema")
                if directory.is_dir() and not directory.is_symlink():
                    residues.append({"kind": "plugin_data", "path": str(directory), "size_bytes": size(directory), "owned": owned})
    result["orphans"].extend(dict(item, target=target) for item in items)
    result["residue"].extend(dict(item, target=target) for item in residues)
