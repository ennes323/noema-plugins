"""Native plugin management and the M2 instruction lifecycle."""
from __future__ import annotations

import argparse
import json
import shutil
import sys

from . import instructions, markers, native, plugins
from .backup import Blocked
from .paths import Paths


class InvalidInvocation(ValueError):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise InvalidInvocation(message)


def target_list(choices):
    def parse(value):
        names = value.split(",")
        unknown = [name for name in names if name not in choices]
        if unknown:
            raise argparse.ArgumentTypeError("unknown target %r; use a comma-separated list of %s"
                                             % (unknown[0], ", ".join(choices)))
        return tuple(name for name in choices if name in names)
    return parse


def parser():
    root = Parser(prog="noema", description="Manage noema releases, native plugins and instructions")
    commands = root.add_subparsers(dest="command", required=True)
    for name in ("setup", "status", "install", "remove", "update", "uninstall"):
        operation = commands.add_parser(name)
        if name in ("install", "remove"):
            operation.add_argument("ids", nargs="+")
        operation.add_argument("--target", type=target_list(plugins.TARGETS), required=name != "status",
                               metavar="claude,codex,antigravity")
        operation.add_argument("--dry-run", action="store_true")
        operation.add_argument("--json", action="store_true")
        if name == "status":
            operation.add_argument("--all", action="store_true")
        if name == "update":
            operation.add_argument("--remove-deprecated", action="store_true")
    command = commands.add_parser("instructions")
    operations = command.add_subparsers(dest="operation", required=True)
    for name in ("install", "update", "remove", "restore"):
        operation = operations.add_parser(name)
        if name == "restore":
            operation.add_argument("backup_id")
        else:
            operation.add_argument("--target", type=target_list(instructions.TARGETS), required=True,
                                   metavar="claude,codex")
        if name == "install":
            operation.add_argument("--mode", choices=("append", "replace"), default="append")
            operation.add_argument("--drop-block")
        operation.add_argument("--dry-run", action="store_true")
        operation.add_argument("--json", action="store_true")
    root.set_defaults(mode="append", drop_block=None, target=None, all=False, remove_deprecated=False, ids=[])
    return root


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    json_output = "--json" in argv
    paths = Paths.current()
    result = {"schema_version": 1, "command": None, "result": "invalid", "exit_code": 2,
              "dry_run": "--dry-run" in argv, "initialized": False, "paths": paths.report(),
              "targets": [], "warnings": [], "diagnostics": [
                  {"state": "unknown", "code": "plugin_diagnostics_not_run",
                   "reason": "instruction commands do not inspect native plugin listings or configuration"}]}
    plugin_command = bool(argv and argv[0] in ("setup", "status", "install", "remove", "update", "uninstall"))
    if plugin_command:
        result.update(preparation=None, src_result="unattempted", cleanup_result="unattempted", orphans=[], residue=[], owned_ids={})
        result["paths"].update(storage=str(paths.storage), marketplace=str(paths.storage / "marketplace"),
                               channel=str(paths.storage / "channel.git"), src=str(paths.storage / "src"))
        result["diagnostics"] = [{"state": "unknown", "code": "runtime_loading_unverified",
                                   "reason": "management listings do not verify loading in model sessions"}]
    try:
        args = parser().parse_args(argv)
        result["command"] = "instructions " + args.operation if args.command == "instructions" else args.command
        if args.drop_block is not None and (args.drop_block == "noema" or not markers.NAME.fullmatch(args.drop_block)):
            raise InvalidInvocation("--drop-block requires a valid name other than noema")
        if args.drop_block is not None and ("codex" not in args.target or args.mode != "append"):
            raise InvalidInvocation("--drop-block applies to Codex append (a --target list with codex)")
        if args.command == "status" and args.target is None:
            # Without a list, status reads the targets whose native CLI is installed.
            args.target = tuple(t for t in plugins.TARGETS if shutil.which(native.BINARIES[t])) or plugins.TARGETS
        if args.command == "instructions":
            code = instructions.execute(paths, args, result)
        else:
            args.ids = list(dict.fromkeys(args.ids))
            code = plugins.execute(paths, args, result)
    except InvalidInvocation as exc:
        code = 2
        result["result"] = "invalid"
        result["diagnostics"].append({"state": "error", "code": "invalid_invocation", "message": str(exc)})
    except Blocked as exc:
        code = 3
        result["result"] = "blocked"
        diagnostic = {"state": "blocking", "code": exc.code, "target": exc.target, "message": str(exc)}
        if exc.diff is not None:
            diagnostic["diff"] = exc.diff
        result["diagnostics"].append(diagnostic)
        for entry in result["targets"]:
            entry["result"] = "unattempted"
    except OSError as exc:
        code = 1
        result["result"] = "failed"
        result["diagnostics"].append({"state": "error", "code": "operation_failed", "message": str(exc)})
    result["exit_code"] = code
    if plugin_command:
        for key in ("warnings", "diagnostics"):
            unique = {json.dumps(row, sort_keys=True): row for row in result[key]}
            result[key] = list(unique.values())
    if json_output:
        print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    else:
        print("%s: %s" % (result["command"] or "noema", result["result"]))
        for target in result["targets"]:
            print("%s: %s%s" % (target["target"], target["result"],
                                " (backup %s)" % target["backup_id"] if target["backup_id"] else ""))
            for plugin in target.get("plugins", []):
                details = []
                if plugin.get("version") is not None:
                    details.append("installed version: %s" % plugin["version"])
                if plugin.get("catalog_version") is not None:
                    details.append("catalog version: %s" % plugin["catalog_version"])
                if plugin.get("update_available"):
                    details.append("update available")
                if plugin.get("replaced_by") is not None:
                    details.append("replaced_by: %s" % plugin["replaced_by"])
                if plugin.get("removal_command") is not None:
                    details.append("removal command: %s" % plugin["removal_command"])
                print("  %s: %s%s%s" % (plugin["id"], plugin["state"],
                      " (disabled)" if plugin["enabled"] is False else "",
                      "; " + "; ".join(details) if details else ""))
            for scope in target.get("other_scopes", []):
                detail = "other scope %s: %s@%s" % (scope["scope"], scope.get("id"), scope.get("marketplace"))
                if scope.get("project_path") is not None:
                    detail += "; project path: %s" % scope["project_path"]
                print("  %s" % detail)
            if result["result"] == "failed":
                for item in target.get("items", []):
                    if item.get("result") in ("completed", "failed", "unattempted"):
                        name = item["action"] if item.get("id") is None else "%s %s" % (item["action"], item["id"])
                        print("  %s %s: %s" % (target["target"], name, item["result"]))
        for label, items in (("orphan", result.get("orphans", [])), ("residue", result.get("residue", []))):
            for item in items:
                detail = "%s %s" % (label, item.get("kind", "item"))
                if item.get("target") is not None:
                    detail += " (%s)" % item["target"]
                fields = ["%s" % item[key] for key in ("id", "path") if item.get(key) is not None]
                if item.get("size_bytes") is not None:
                    fields.append("%d bytes" % item["size_bytes"])
                if item.get("fix") is not None:
                    fields.append("fix: %s" % item["fix"])
                print("  %s: %s" % (detail, "; ".join(fields)))
        warnings = list(result["warnings"])
        for target in result["targets"]:
            warnings.extend(target.get("warnings", []))
        for item in warnings + [d for d in result["diagnostics"] if d["state"] in ("blocking", "error")]:
            message = "%s: %s" % (item["code"], item.get("message", ""))
            if item.get("marketplace") is not None:
                message += " (marketplace: %s)" % item["marketplace"]
            print(message)
            if item.get("diff"):
                print(item["diff"], end="" if item["diff"].endswith("\n") else "\n")
    return code
