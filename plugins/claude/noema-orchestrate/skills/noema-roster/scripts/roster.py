#!/usr/bin/env python3
"""Read and change owner-declared noema-roster/1 agent profiles."""

import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time


LOCK_TIMEOUT = 10
PROFILE_FIELDS = ("name", "route", "provider", "model", "settings", "note")
CHANGE_FIELDS = ("route", "provider", "model", "note")
HEAD_MARKERS = (("claude", ".claude-plugin"), ("codex", ".codex-plugin"),
                ("antigravity", ".antigravity-plugin"))


class UsageError(Exception):
    """An invocation error that precedes all filesystem access."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def parse_args(argv):
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--head")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("list", "show", "add", "set", "remove"):
        sub = commands.add_parser(command, allow_abbrev=False)
        sub.add_argument("--head", dest="command_head", metavar="HEAD")
        if command != "list":
            sub.add_argument("name")
        if command in ("list", "show"):
            sub.add_argument("--json", action="store_true")
        if command in ("add", "set"):
            sub.add_argument("--route", required=command == "add")
            sub.add_argument("--model", required=command == "add")
            sub.add_argument("--provider")
            sub.add_argument("--note")
            for option in ("--setting", "--setting-bool", "--setting-int"):
                sub.add_argument(option, action="append", default=[])
            if command == "set":
                sub.add_argument("--unset", action="append", default=[])
    args = parser.parse_args(argv)
    if args.command_head is not None:
        if args.head is not None:
            raise UsageError("--head occurs twice")
        args.head = args.command_head
    if args.head is not None and not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", args.head):
        raise UsageError("invalid head {!r}: expected [a-z0-9][a-z0-9-]{{0,31}}".format(args.head))
    args.settings = {}
    args.unset = getattr(args, "unset", [])
    seen = set()
    for option in ("setting", "setting_bool", "setting_int", "unset"):
        for argument in getattr(args, option, []):
            if option == "unset":
                key, value = argument, None
            else:
                if "=" not in argument:
                    raise UsageError("setting {!r} requires '='".format(argument))
                key, value = argument.split("=", 1)
                if option == "setting_bool":
                    if value not in ("true", "false"):
                        raise UsageError("invalid boolean {!r}".format(value))
                    value = value == "true"
                elif option == "setting_int":
                    if not re.fullmatch(r"-?(0|[1-9][0-9]*)", value):
                        raise UsageError("invalid integer {!r}".format(value))
                    try:
                        value = int(value)
                    except ValueError:
                        raise UsageError("invalid integer {!r}".format(value)) from None
            if key in seen:
                raise UsageError("setting key {!r} occurs twice".format(key))
            seen.add(key)
            if option != "unset":
                args.settings[key] = value
    if (args.command == "set"
            and all(getattr(args, field) is None for field in CHANGE_FIELDS)
            and not args.settings and not args.unset):
        raise UsageError("set requires a change option")
    return args


def detect_head(script_path=None):
    resolved = Path(__file__ if script_path is None else script_path).resolve()
    if len(resolved.parents) < 4:
        return None
    root = resolved.parents[3]
    found = [head for head, marker in HEAD_MARKERS if (root / marker).is_dir()]
    return found[0] if len(found) == 1 else None


def roster_paths(directory, head):
    default = directory / "roster.json"
    effective = None if head == "default" else (head if head is not None else detect_head())
    if effective is None:
        return default, default
    scoped = directory / "heads" / effective / "roster.json"
    try:
        os.lstat(scoped)
    except OSError as error:
        if isinstance(error, FileNotFoundError):
            return default, scoped
        raise
    if scoped.is_symlink():
        # A missing link target is an error, even though a missing roster is valid.
        scoped.stat()
    return scoped, scoped


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def validate_name(name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", name):
        raise ValueError("invalid name {!r}: expected [a-z0-9][a-z0-9-]{{0,31}}".format(name))


def exact_fields(value, fields, location):
    if not isinstance(value, dict):
        raise ValueError("{} must be an object".format(location))
    for field in fields:
        if field not in value:
            raise ValueError("{}.{} is required".format(location, field))
    for field in value:
        if field not in fields:
            raise ValueError("{} has unknown field {!r}".format(location, field))


def validate_profile(profile):
    exact_fields(profile, PROFILE_FIELDS, "profile")
    validate_name(profile["name"])
    route = profile["route"]
    if route not in ("claude-native", "codex-native", "t3"):
        raise ValueError("invalid route {!r}".format(route))
    provider = profile["provider"]
    if not isinstance(provider, str):
        raise ValueError("provider must be a string")
    if route == "t3" and not nonempty(provider):
        raise ValueError("provider must be nonempty for t3")
    if route != "t3" and provider != "":
        raise ValueError("provider must be empty for native routes")
    if not nonempty(profile["model"]):
        raise ValueError("model must be a nonempty string")
    if not isinstance(profile["note"], str):
        raise ValueError("note must be a string")
    settings = profile["settings"]
    if not isinstance(settings, dict):
        raise ValueError("settings must be an object")
    for key, value in settings.items():
        if not nonempty(key):
            raise ValueError("setting key {!r} must be nonempty".format(key))
        if type(value) not in (str, bool, int):
            raise ValueError("setting {!r} must be a string, boolean, or integer".format(key))


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key {!r}".format(key))
        result[key] = value
    return result


def read_roster(path):
    try:
        with path.open(encoding="utf-8") as stream:
            roster = json.load(stream, object_pairs_hook=unique_keys)
    except FileNotFoundError:
        return {"schema": "noema-roster/1", "profiles": []}
    exact_fields(roster, ("schema", "profiles"), "roster")
    if roster["schema"] != "noema-roster/1":
        raise ValueError("schema must be noema-roster/1")
    if not isinstance(roster["profiles"], list):
        raise ValueError("profiles must be an array")
    seen = set()
    for profile in roster["profiles"]:
        validate_profile(profile)
        name = profile["name"]
        if name in seen:
            raise ValueError("duplicate profile name {!r}".format(name))
        seen.add(name)
    roster["profiles"].sort(key=lambda profile: profile["name"])
    return roster


@contextmanager
def write_lock(directory: Path):
    for path in (directory.parent, directory):
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            if not path.is_dir():
                raise
        else:
            os.chmod(path, 0o700)
    lock_path = str(directory / "roster.lock")
    try:
        descriptor = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
    except FileExistsError:
        descriptor = os.open(lock_path, os.O_RDWR)
        created_lock = False
    else:
        created_lock = True
    try:
        if created_lock:
            os.fchmod(descriptor, 0o600)
        deadline = time.monotonic() + LOCK_TIMEOUT
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ValueError("roster busy") from None
                time.sleep(min(0.05, remaining))
        yield
    finally:
        # Closing releases the flock and preserves the lock file and its inode.
        os.close(descriptor)


def publish(path, roster):
    if path.parent.parent.name == "heads":
        for folder in (path.parent.parent, path.parent):
            try:
                folder.mkdir(mode=0o700)
            except FileExistsError:
                if not folder.is_dir():
                    raise
            else:
                os.chmod(folder, 0o700)
    roster["profiles"].sort(key=lambda profile: profile["name"])
    stream = tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=str(path.parent),
            prefix=".roster-", delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(roster, stream, ensure_ascii=True, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def show_profile(profile):
    # One profile per line keeps arbitrary notes and setting strings readable.
    print(json.dumps(profile, ensure_ascii=True))


def change_roster(args, path):
    roster = read_roster(path)
    validate_name(args.name)
    write_path = getattr(args, "write_path", path)
    profiles = roster["profiles"]
    current = next((item for item in profiles if item["name"] == args.name), None)
    if args.command == "add":
        if current is not None:
            raise ValueError("profile {!r} already exists".format(args.name))
        result = {
            "name": args.name, "route": args.route,
            "provider": args.provider if args.provider is not None else "",
            "model": args.model, "settings": args.settings,
            "note": args.note if args.note is not None else "",
        }
        validate_profile(result)
        profiles.append(result)
    else:
        if current is None:
            raise ValueError("unknown profile {!r}".format(args.name))
        if args.command == "set":
            result = dict(current, settings=dict(current["settings"]))
            for field in CHANGE_FIELDS:
                value = getattr(args, field)
                if value is not None:
                    result[field] = value
            for key in args.unset:
                if not nonempty(key):
                    raise ValueError("setting key {!r} must be nonempty".format(key))
                if key not in result["settings"]:
                    raise ValueError("setting {!r} is absent".format(key))
                del result["settings"][key]
            result["settings"].update(args.settings)
            validate_profile(result)
        if args.command == "remove":
            profiles.remove(current)
        elif write_path == path:
            # JSON equality distinguishes True from 1 and False from 0.
            if json.dumps(result, sort_keys=True) == json.dumps(current, sort_keys=True):
                show_profile(result)
                return
            profiles[profiles.index(current)] = result
        else:
            profiles[profiles.index(current)] = result
    publish(write_path, roster)
    if args.command == "remove":
        print("removed {}".format(args.name))
    else:
        show_profile(result)


def main(argv=None) -> int:
    try:
        args = parse_args(argv)
    except UsageError as error:
        report_error(error)
        return 2
    except SystemExit:
        return 2
    try:
        home = Path(os.path.realpath(os.environ.get("HOME", str(Path.home()))))
        directory = home / ".noema" / "orchestrate"
        changing = args.command in ("add", "set", "remove")
        if not changing:
            path, _ = roster_paths(directory, args.head)
        if changing:
            with write_lock(directory):
                path, args.write_path = roster_paths(directory, args.head)
                change_roster(args, path)
        else:
            roster = read_roster(path)
            if args.command == "show":
                validate_name(args.name)
                result = next((item for item in roster["profiles"]
                               if item["name"] == args.name), None)
                if result is None:
                    raise ValueError("unknown profile {!r}".format(args.name))
                show_profile(result)
            elif args.json:
                print(json.dumps(roster, ensure_ascii=True))
            else:
                for profile in roster["profiles"]:
                    show_profile(profile)
        return 0
    except (OSError, ValueError, RecursionError) as error:
        report_error(error)
        return 1


def report_error(error):
    message = str(error) or type(error).__name__
    message = message.encode("ascii", "backslashreplace").decode("ascii")
    print(message.replace("\r", "\\r").replace("\n", "\\n"), file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
