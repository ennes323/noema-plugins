#!/usr/bin/env python3
"""Validate one noema-plan/1 plan and its optional supervision record without modifying files."""

import argparse
import json
import ntpath
from pathlib import PurePosixPath
import re
import sys


RUN_STATES = ("running", "waiting", "finished", "failed", "cancelled")
DECISION_STATES = ("pending", "accepted", "rejected", "withdrawn")
NOTE_KINDS = ("owner-decision", "finding", "head-work", "gap", "other")


class PlanObject(dict):
    """Keep repeated keys visible while retaining last-value lookup behavior."""
    def __init__(self, pairs):
        super().__init__()
        self.duplicate_keys = []
        for key, value in pairs:
            if key in self:
                self.duplicate_keys.append(key)
            self[key] = value


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def positive_integer(value):
    return type(value) is int and value >= 1


def same_json_value(left, right):
    """Compare JSON values without equating booleans with integers."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return (left.keys() == right.keys()
                and all(same_json_value(value, right[key])
                        for key, value in left.items()))
    if isinstance(left, list):
        return (len(left) == len(right)
                and all(same_json_value(a, b) for a, b in zip(left, right)))
    return left == right


def escaped(message):
    """Keep diagnostics printable on strict ASCII streams and on one line."""
    return (message.encode("ascii", "backslashreplace").decode("ascii")
            .replace("\r", "\\r").replace("\n", "\\n"))


def overlap(left, right):
    """Literal repository paths include their descendants, not name prefixes."""
    left = PurePosixPath(left.replace("\\", "/").casefold())
    right = PurePosixPath(right.replace("\\", "/").casefold())
    return left == right or left in right.parents or right in left.parents


def reachability(edges):
    result = {}
    for start in edges:
        seen = set()
        pending = list(edges[start])
        while pending:
            node = pending.pop()
            if node not in seen:
                seen.add(node)
                pending.extend(edges.get(node, ()))
        result[start] = seen
    return result


class Checker:
    def __init__(self):
        self.violations = []

    def add(self, category, message):
        self.violations.append("{}: {}".format(category, escaped(message)))

    def repeated(self, value, location):
        for key in dict.fromkeys(getattr(value, "duplicate_keys", ())):
            self.add("Form", "{} repeats key {!r}".format(location, key))

    def record(self, value, fields, location, optional=()):
        if not isinstance(value, dict):
            self.add("Form", "{} must be an object".format(location))
            return {}
        self.repeated(value, location)
        for field in fields:
            if field not in value:
                self.add("Form", "{}.{} is required".format(location, field))
        for field in value:
            if field not in fields and field not in optional:
                self.add("Form", "{} has unknown field {!r}".format(location, field))
        return value

    def choice(self, record, key, choices, location):
        if record.get(key) not in choices:
            self.add("Form", "{}.{} must be one of {}".format(location, key, ", ".join(choices)))

    def string(self, record, key, location, allow_empty=False):
        value = record.get(key)
        if not isinstance(value, str) or (not allow_empty and not nonempty(value)):
            self.add("Form", "{}.{} must be {}string".format(
                location, key, "a " if allow_empty else "a nonempty "))

    def array(self, record, key, location):
        value = record.get(key)
        if not isinstance(value, list):
            self.add("Form", "{}.{} must be an array".format(location, key))
            return []
        return value

    def strings(self, record, key, location):
        values = self.array(record, key, location)
        for index, value in enumerate(values):
            if not nonempty(value):
                self.add("Form", "{}.{}[{}] must be a nonempty string".format(
                    location, key, index))
        return [value for value in values if nonempty(value)]

    def paths(self, record, key, location):
        values = self.strings(record, key, location)
        valid = []
        for value in values:
            if (PurePosixPath(value).is_absolute() or ntpath.isabs(value)
                    or ".." in value.replace("\\", "/").split("/")
                    or any(char in value for char in "*?[]")):
                self.add("Paths", "{}.{} contains unsafe path {!r}".format(
                    location, key, value))
            else:
                valid.append(value)
        return valid

    def unique(self, ident, seen, category, location):
        if nonempty(ident):
            if ident in seen:
                self.add(category, "{} repeats ID {!r}".format(location, ident))
            seen.add(ident)

    def profile(self, value, location):
        previous = len(self.violations)
        fields = ("name", "route", "provider", "model", "settings", "note")
        profile = self.record(value, fields, location)
        if not isinstance(value, dict):
            return False
        self.repeated(profile.get("settings"), location + ".settings")
        if "name" in profile:
            name = profile["name"]
            if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", name):
                self.add("Form", "{}.name must match [a-z0-9][a-z0-9-]{{0,31}}".format(location))
        route = profile.get("route")
        if "route" in profile and route not in ("claude-native", "codex-native", "t3"):
            self.add("Form", "{}.route must be claude-native, codex-native, or t3".format(location))
        for field in ("provider", "model", "note"):
            if field in profile:
                self.string(profile, field, location, allow_empty=field != "model")
        provider = profile.get("provider")
        if isinstance(provider, str):
            if route == "t3" and not nonempty(provider):
                self.add("Form", "{}.provider must be nonempty for t3".format(location))
            elif route in ("claude-native", "codex-native") and provider != "":
                self.add("Form", "{}.provider must be empty for native routes".format(location))
        if "settings" in profile:
            settings = profile["settings"]
            if not isinstance(settings, dict):
                self.add("Form", "{}.settings must be an object".format(location))
            else:
                for key, item in settings.items():
                    if not nonempty(key):
                        self.add("Form", "{}.settings key {!r} must be a nonempty string".format(location, key))
                    if type(item) not in (str, bool, int):
                        self.add("Form", "{}.settings[{!r}] must be a string, boolean, or integer".format(location, key))
        return len(self.violations) == previous

    def check(self, plan, active=None):
        plan = self.record(plan, (
            "schema", "task_id", "objective", "base_commit", "revision", "limits",
            "checkpoints", "units", "merge_order"), "plan")
        if plan.get("schema") != "noema-plan/1":
            self.add("Form", "plan.schema must be 'noema-plan/1'")
        for field in ("task_id", "objective", "base_commit"):
            self.string(plan, field, "plan")
        if not positive_integer(plan.get("revision")):
            self.add("Form", "plan.revision must be an integer of at least 1")
        limits = self.record(plan.get("limits"), (), "plan.limits", optional=("max_active",))
        maximum = limits.get("max_active")
        if "max_active" in limits and not positive_integer(maximum):
            self.add("Limits", "plan.limits.max_active must be a positive integer")
            maximum = None

        units = []
        missing_profile = object()
        unit_ids = set()
        raw_units = self.array(plan, "units", "plan")
        if not raw_units:
            self.add("Form", "plan.units must be nonempty")
        for index, raw in enumerate(raw_units):
            location = "unit[{}]".format(index)
            if isinstance(raw, dict):
                location += " ({!r})".format(raw.get("id"))
            unit = self.record(raw, (
                "id", "role", "objective", "lifecycle", "agent_id", "depends_on",
                "inputs", "outputs", "read_paths", "write_paths", "protected_paths",
                "resources", "acceptance", "verification", "assignment"), location,
                optional=("profile",))
            for field in ("id", "role", "objective", "agent_id"):
                self.string(unit, field, location)
            ident = unit.get("id")
            self.unique(ident, unit_ids, "Identity", location)
            profile_valid = ("profile" not in unit
                             or self.profile(unit["profile"], location + ".profile"))
            lifecycle = unit.get("lifecycle")
            if lifecycle not in ("persistent", "one-shot", "fresh-required"):
                self.add("Form", "{}.lifecycle must be persistent, one-shot, or fresh-required".format(location))
            self.string(unit, "assignment", location, allow_empty=True)
            dependencies = self.strings(unit, "depends_on", location)
            paths = {key: self.paths(unit, key, location) for key in (
                "read_paths", "write_paths", "protected_paths")}
            resources = self.strings(unit, "resources", location)
            inputs = []
            for n, raw_input in enumerate(self.array(unit, "inputs", location)):
                label = "{}.inputs[{}]".format(location, n)
                item = self.record(raw_input, ("kind", "source", "revision", "contract"), label)
                for key in ("source", "contract"):
                    self.string(item, key, label)
                kind = item.get("kind")
                if kind == "path":
                    self.string(item, "revision", label)
                    self.paths({"source": [item.get("source")]}, "source", label)
                elif kind == "unit":
                    if item.get("revision") != "":
                        self.add("Form", "{}.revision must be empty for a unit input".format(label))
                else:
                    self.add("Form", "{}.kind must be path or unit".format(label))
                if kind in ("path", "unit") and nonempty(item.get("source")):
                    inputs.append(item)
            for n, raw_output in enumerate(self.array(unit, "outputs", location)):
                label = "{}.outputs[{}]".format(location, n)
                item = self.record(raw_output, ("name", "contract"), label)
                for key in ("name", "contract"):
                    self.string(item, key, label)
            acceptance = self.array(unit, "acceptance", location)
            if not any(isinstance(item, dict) and nonempty(item.get("criterion"))
                       for item in acceptance):
                self.add("Acceptance", "{} has no acceptance criterion".format(location))
            acceptance_ids = set()
            for n, raw_acceptance in enumerate(acceptance):
                label = "{}.acceptance[{}]".format(location, n)
                item = self.record(raw_acceptance, ("id", "criterion"), label)
                for key in ("id", "criterion"):
                    self.string(item, key, label)
                self.unique(item.get("id"), acceptance_ids, "Form", label)
            verification_ids = set()
            for n, raw_verification in enumerate(self.array(unit, "verification", location)):
                label = "{}.verification[{}]".format(location, n)
                item = self.record(raw_verification, (
                    "id", "acceptance_ids", "method", "expected_evidence"), label)
                for key in ("id", "method", "expected_evidence"):
                    self.string(item, key, label)
                self.unique(item.get("id"), verification_ids, "Form", label)
                for reference in self.strings(item, "acceptance_ids", label):
                    if reference not in acceptance_ids:
                        self.add("Acceptance", "{} names unknown acceptance ID {!r}".format(label, reference))
            if nonempty(ident):
                units.append(dict(id=ident, agent=unit.get("agent_id"), lifecycle=lifecycle,
                                  profile=unit.get("profile", missing_profile),
                                  profile_valid=profile_valid,
                                  dependencies=dependencies, inputs=inputs,
                                  resources=resources, **paths))

        dependencies = {unit["id"]: set(unit["dependencies"]) & unit_ids for unit in units}
        for unit in units:
            for dependency in unit["dependencies"]:
                if dependency not in unit_ids:
                    self.add("Dependencies", "unit {!r} names unknown dependency {!r}".format(unit["id"], dependency))
        ancestors = reachability(dependencies)
        cyclic = sorted(ident for ident in ancestors if ident in ancestors[ident])
        if cyclic:
            self.add("Dependencies", "dependency cycle involves {}".format(", ".join(map(repr, cyclic))))

        def ordered(left, right):
            return left in ancestors.get(right, ()) or right in ancestors.get(left, ())

        merge_order = self.strings(plan, "merge_order", "plan")
        positions = {}
        for index, ident in enumerate(merge_order):
            if ident in positions:
                self.add("Merge order", "merge_order repeats unit {!r}".format(ident))
            positions[ident] = index
            if ident not in unit_ids:
                self.add("Merge order", "merge_order names unknown unit {!r}".format(ident))
        for unit in units:
            ident = unit["id"]
            if unit["write_paths"] and ident not in positions:
                self.add("Merge order", "merge_order omits writing unit {!r}".format(ident))
            for dependency in sorted(ancestors[ident]):
                if (ident in positions and dependency in positions
                        and positions[dependency] >= positions[ident]):
                    self.add("Merge order", "unit {!r} must precede dependent unit {!r}".format(dependency, ident))

        for unit in units:
            for item in unit["inputs"]:
                if item["kind"] == "unit" and item["source"] not in ancestors[unit["id"]]:
                    self.add("Pinned inputs", "unit {!r} pins producer {!r} without a transitive dependency".format(unit["id"], item["source"]))

        active_set = set(active or ())
        for index, left in enumerate(units):
            for right in units[index + 1:]:
                a, b = left["id"], right["id"]
                is_ordered = ordered(a, b)
                both_active = a in active_set and b in active_set
                conflicts = []
                for first in left["write_paths"]:
                    for second in right["write_paths"]:
                        if overlap(first, second):
                            conflicts.append(("Writes", "write paths {!r} and {!r} overlap".format(first, second)))
                for consumer, writer in ((left, right), (right, left)):
                    for item in consumer["inputs"]:
                        if item["kind"] == "path":
                            for path in writer["write_paths"]:
                                if overlap(item["source"], path):
                                    conflicts.append(("Pinned inputs", "consumer {!r} input {!r} overlaps writer {!r} path {!r}".format(
                                        consumer["id"], item["source"], writer["id"], path)))
                for resource in sorted(set(left["resources"]) & set(right["resources"])):
                    conflicts.append(("Resources", "share exclusive resource {!r}".format(resource)))
                for category, detail in conflicts:
                    message = "units {!r} and {!r}: {}".format(a, b, detail)
                    if not is_ordered:
                        self.add(category, message)
                    if both_active:
                        self.add("Active set", "{} conflict: {}".format(category, message))
                if nonempty(left["agent"]) and left["agent"] == right["agent"]:
                    message = "units {!r} and {!r} share agent ID {!r}".format(a, b, left["agent"])
                    if (left["profile_valid"] and right["profile_valid"]
                            and not same_json_value(left["profile"], right["profile"])):
                        self.add("Lifecycle", message + " with different profile values")
                    if left["lifecycle"] != right["lifecycle"]:
                        self.add("Lifecycle", message + " with different lifecycles")
                    if (left["lifecycle"] in ("one-shot", "fresh-required")
                            or right["lifecycle"] in ("one-shot", "fresh-required")):
                        self.add("Lifecycle", message + " with a lifecycle that requires a distinct agent")
                    if left["lifecycle"] == right["lifecycle"] == "persistent" and not is_ordered:
                        self.add("Lifecycle", message + " without dependency order")
                    if both_active:
                        self.add("Active set", message)
                if both_active and is_ordered:
                    self.add("Active set", "units {!r} and {!r} are transitively dependent".format(a, b))

        checkpoint_ids = set()
        checkpoint_edges = []
        combined = {ident: set(values) for ident, values in dependencies.items()}
        for index, raw in enumerate(self.array(plan, "checkpoints", "plan")):
            label = "checkpoint[{}]".format(index)
            checkpoint = self.record(raw, (
                "id", "after_units", "before_units", "report", "approval_required"), label)
            self.string(checkpoint, "id", label)
            self.unique(checkpoint.get("id"), checkpoint_ids, "Identity", label)
            label += " ({!r})".format(checkpoint.get("id"))
            self.string(checkpoint, "report", label, allow_empty=True)
            if type(checkpoint.get("approval_required")) is not bool:
                self.add("Form", "{}.approval_required must be a boolean".format(label))
            sides = {}
            for key in ("after_units", "before_units"):
                sides[key] = self.strings(checkpoint, key, label)
                for ident in sides[key]:
                    if ident not in unit_ids:
                        self.add("Checkpoints", "{}.{} names unknown unit {!r}".format(label, key, ident))
            for before in sides["before_units"]:
                if before in combined:
                    for after in set(sides["after_units"]) & unit_ids:
                        combined[before].add(after)
                        checkpoint_edges.append((after, before, label))
        closure = reachability(combined)
        cyclic_units = set()
        cyclic_checkpoints = set()
        for after, before, label in checkpoint_edges:
            if before in closure[after]:
                cyclic_checkpoints.add(label)
                cyclic_units.update(ident for ident in closure[before]
                                    if before in closure[ident])
        if cyclic_checkpoints:
            self.add("Checkpoints", "combined dependency/checkpoint order has a cycle involving {} (checkpoints: {})".format(
                ", ".join(map(repr, sorted(cyclic_units))), ", ".join(sorted(cyclic_checkpoints))))
        if active is not None:
            for ident in sorted(active_set - unit_ids):
                self.add("Active set", "unknown unit {!r}".format(ident))
            if maximum is not None and len(active_set) > maximum:
                self.add("Active set", "units {} total {}, exceeding max_active {}".format(
                    ", ".join(map(repr, sorted(active_set))), len(active_set), maximum))
        return self.violations

    def check_supervision(self, value, plan):
        """Compare recorded runs, decisions, and checkpoints with the plan that declares them."""
        plan = plan if isinstance(plan, dict) else {}
        log = self.record(value, ("schema", "task_id", "runs", "checkpoints", "notes"), "supervision")
        if log.get("schema") != "noema-supervision/1":
            self.add("Form", "supervision.schema must be 'noema-supervision/1'")
        if log.get("task_id") != plan.get("task_id"):
            self.add("Supervision", "record names task {!r}, plan declares {!r}".format(
                log.get("task_id"), plan.get("task_id")))

        def declared(key):
            items = plan.get(key)
            return {item["id"]: item for item in (items if isinstance(items, list) else ())
                    if isinstance(item, dict) and nonempty(item.get("id"))}

        units = declared("units")
        issued = set()
        for index, raw in enumerate(self.array(log, "runs", "supervision")):
            label = "run[{}]".format(index)
            if isinstance(raw, dict):
                label += " ({!r})".format(raw.get("unit_id"))
            run = self.record(raw, (
                "unit_id", "agent_id", "plan_revision", "assignment_revision",
                "handles", "state", "result", "decision"), label)
            for field in ("unit_id", "agent_id"):
                self.string(run, field, label)
            self.string(run, "result", label, allow_empty=True)
            for field in ("plan_revision", "assignment_revision"):
                if not positive_integer(run.get(field)):
                    self.add("Form", "{}.{} must be an integer of at least 1".format(label, field))
            state = run.get("state")
            self.choice(run, "state", RUN_STATES, label)
            handles = run.get("handles")
            if not isinstance(handles, dict):
                self.add("Form", "{}.handles must be an object".format(label))
            else:
                self.repeated(handles, label + ".handles")
                for key in handles:
                    self.string(handles, key, label + ".handles")
                if not handles and state in ("running", "waiting"):
                    self.add("Supervision", "{} is {} without a handle".format(label, state))
            if state == "finished" and run.get("result") == "":
                self.add("Supervision", "{} is finished without a result".format(label))

            unit_id = run.get("unit_id")
            verdict = run.get("decision")
            verdict = verdict.get("state") if isinstance(verdict, dict) else None
            # A plan may omit a unit whose run was abandoned, or finished before a replan.
            closed = verdict != "accepted" and (
                state in ("failed", "cancelled")
                or state == "finished" and run.get("plan_revision") != plan.get("revision"))
            if nonempty(unit_id):
                if unit_id not in units and not closed:
                    self.add("Supervision", "{} names a unit that the plan does not declare".format(label))
                issue = (unit_id, run.get("assignment_revision"))
                if positive_integer(issue[1]):
                    if issue in issued:
                        self.add("Supervision", "{} repeats assignment revision {}".format(label, issue[1]))
                    issued.add(issue)
            if (positive_integer(run.get("plan_revision")) and positive_integer(plan.get("revision"))
                    and run["plan_revision"] > plan["revision"]):
                self.add("Supervision", "{} used plan revision {}, later than plan revision {}".format(
                    label, run["plan_revision"], plan["revision"]))

            label += ".decision"
            decision = self.record(run.get("decision"), (
                "state", "artifact_revision", "criteria", "gaps"), label)
            self.choice(decision, "state", DECISION_STATES, label)
            for field in ("artifact_revision", "gaps"):
                self.string(decision, field, label, allow_empty=True)
            judged = self.strings(decision, "criteria", label)
            if decision.get("state") == "accepted":
                if state != "finished":
                    self.add("Supervision", "{} accepts a run that is not finished".format(label))
                if decision.get("artifact_revision") == "":
                    self.add("Supervision", "{} accepts a result without an artifact revision".format(label))
                if unit_id in units:
                    acceptance = units[unit_id].get("acceptance")
                    criteria = {item["id"] for item in (acceptance if isinstance(acceptance, list) else ())
                                if isinstance(item, dict) and nonempty(item.get("id"))}
                    for ident in sorted(criteria - set(judged)):
                        self.add("Supervision", "{} accepts a result without judging criterion {!r}".format(label, ident))
                    for ident in sorted(set(judged) - criteria):
                        self.add("Supervision", "{} names unknown criterion {!r}".format(label, ident))

        checkpoints = declared("checkpoints")
        reached = set()
        for index, raw in enumerate(self.array(log, "checkpoints", "supervision")):
            label = "supervision.checkpoints[{}]".format(index)
            item = self.record(raw, ("id", "report_delivered", "approval"), label)
            self.string(item, "id", label)
            self.unique(item.get("id"), reached, "Supervision", label)
            if nonempty(item.get("id")) and item["id"] not in checkpoints:
                self.add("Supervision", "{} names undeclared ID {!r}".format(label, item["id"]))
            if type(item.get("report_delivered")) is not bool:
                self.add("Form", "{}.report_delivered must be a boolean".format(label))
            self.string(item, "approval", label, allow_empty=True)
        for index, raw in enumerate(self.array(log, "notes", "supervision")):
            label = "supervision.notes[{}]".format(index)
            item = self.record(raw, ("kind", "text"), label)
            self.choice(item, "kind", NOTE_KINDS, label)
            self.string(item, "text", label)
        return self.violations


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", help="JSON plan to read")
    parser.add_argument("--active", nargs="+", metavar="unit-id", help="units proposed to run together")
    parser.add_argument("--supervision", metavar="file", help="noema-supervision/1 record to compare with the plan")
    args = parser.parse_args(argv)
    try:
        with open(args.plan, encoding="utf-8") as stream:
            plan = json.load(stream, object_pairs_hook=PlanObject)
    except (OSError, ValueError, RecursionError) as error:
        print(escaped("Form: cannot read plan {!r}: {!r}".format(args.plan, error)))
        return 1
    violations = Checker().check(plan, args.active)
    if args.supervision is not None:
        try:
            with open(args.supervision, encoding="utf-8") as stream:
                record = json.load(stream, object_pairs_hook=PlanObject)
        except (OSError, ValueError, RecursionError) as error:
            violations.append(escaped("Form: cannot read supervision {!r}: {!r}".format(args.supervision, error)))
        else:
            violations += Checker().check_supervision(record, plan)
    for violation in violations:
        print(violation)
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
