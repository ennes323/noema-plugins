"""Exact whole-line marker grammar and byte-preserving splices."""
from __future__ import annotations

from dataclasses import dataclass
import difflib
import hashlib
import re

NUMBER = r"(?:0|[1-9][0-9]*)"
PRERELEASE = r"(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
SEMVER = NUMBER + r"\." + NUMBER + r"\." + NUMBER + r"(?:-" + PRERELEASE + r"(?:\." + PRERELEASE + r")*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
BEGIN = re.compile((r"<!-- noema:begin id=noema-core v=(" + SEMVER + r") sha256=([0-9a-f]{64}) -->\r?\n").encode())
END = b"<!-- noema:end -->"
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class MarkerError(ValueError):
    pass


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def lines(data):
    # bytes.splitlines also splits bare CR; only LF is a grammar terminator.
    offset = 0
    for line in data.split(b"\n")[:-1]:
        line += b"\n"
        yield offset, line
        offset += len(line)
    if offset < len(data):
        yield offset, data[offset:]


@dataclass(frozen=True)
class Block:
    start: int
    end: int
    payload: bytes
    version: str
    digest: str

    @property
    def intact(self):
        return sha256(self.payload) == self.digest


def parse(data):
    begin = None
    found = None
    for offset, line in lines(data):
        if b"<!-- noema:" not in line:
            continue
        match = BEGIN.fullmatch(line)
        if match:
            if begin is not None or found is not None:
                raise MarkerError("duplicate noema marker")
            begin = (offset, offset + len(line), match)
        elif line in (END + b"\n", END + b"\r\n"):
            if begin is None or found is not None:
                raise MarkerError("unordered noema marker")
            start, payload_start, header = begin
            found = Block(start, offset + len(line), data[payload_start:offset],
                          header[1].decode("ascii"), header[2].decode("ascii"))
            begin = None
        else:
            raise MarkerError("malformed noema marker")
    if begin is not None:
        raise MarkerError("missing noema end marker")
    return found


def validate_payload(payload, maximum):
    if not payload.endswith(b"\n"):
        raise MarkerError("payload must end with LF")
    if len(payload) > maximum:
        raise MarkerError("payload exceeds max_bytes")
    if any(b"<!-- noema:" in line or
           re.search(br"<!--\s*[A-Za-z0-9._-]+:(?:begin|end)\b", line)
           for _, line in lines(payload)):
        raise MarkerError("marker-like line in payload")


def render(payload, version):
    return ("<!-- noema:begin id=noema-core v=%s sha256=%s -->\n" %
            (version, sha256(payload))).encode("ascii") + payload + END + b"\n"


def append(data, block):
    return data + (b"\n" if data and not data.endswith(b"\n") else b"") + block


def splice(data, block, replacement):
    return data[:block.start] + replacement + data[block.end:]


def drop(data, name):
    if not NAME.fullmatch(name) or name == "noema":
        raise MarkerError("invalid drop-block name")
    prefix = b"<!-- " + name.encode("ascii") + b":"
    begin = prefix + b"begin -->"
    end = prefix + b"end -->"
    starts, ends = [], []
    for offset, line in lines(data):
        if prefix not in line:
            continue
        if line in (begin + b"\n", begin + b"\r\n"):
            starts.append(offset)
        elif line in (end + b"\n", end + b"\r\n"):
            ends.append((offset, offset + len(line)))
        else:
            raise MarkerError("malformed drop-block marker")
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0][0]:
        raise MarkerError("drop-block requires exactly one ordered pair")
    return data[:starts[0]] + data[ends[0][1]:]


def diff(actual, expected):
    return b"".join(difflib.diff_bytes(difflib.unified_diff,
                 actual.splitlines(keepends=True), expected.splitlines(keepends=True),
                 fromfile=b"on-disk payload", tofile=b"distributed payload")).decode("utf-8", "backslashreplace")
