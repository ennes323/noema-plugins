#!/usr/bin/env python3
"""In-memory noema-docs reader and CLI (Python 3.9)."""
import argparse
from collections import Counter, defaultdict, deque
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
import fnmatch
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile
from typing import Optional
from urllib.parse import unquote, urlsplit
try:
    import fcntl
except ImportError:
    fcntl = None


OPEN = '<!-- noema-docs:catalog -->'
CLOSE = '<!-- /noema-docs:catalog -->'
FORM = 'noema-docs/3'
LEGACY_FORMS = {None, 'noema-docs/1', 'noema-docs/2'}
WORK_STATUSES = {'planned', 'active', 'blocked', 'done'}
SLUG = r'[a-z0-9]+(?:-[a-z0-9]+)*'
FEATURE = SLUG + '/' + SLUG
PLAN_ID = r'plan:' + SLUG
WORK_STANDALONE_ID = r'work:' + SLUG
WORK_MILESTONE_ID = r'work:' + SLUG + '/' + SLUG
CARD_LIMIT = 2  # More owners than this make impact output too long to read.
INHERITED_LIMIT = 4000  # Characters of one parent's Invariants that show repeats.
TEMPLATES = Path(__file__).resolve().parent.parent / 'templates'


class MarkdownLine:
    def __init__(self, text, prose, fenced=False, catalog_marker=None):
        self.text, self.prose, self.fenced = text, prose, fenced
        self.catalog_marker = catalog_marker


def markdown_lines(text):
    """Mask code/comments while retaining physical positions (local grammar)."""
    physical_lines = text.splitlines(keepends=True)
    block_start = re.compile(r"^ {0,3}(?:#{1,6}(?:[ \t]|$)|>|[-+*][ \t]+|[0-9]{1,9}[.)][ \t]+|(?:\*[ \t]*){3,}$|(?:_[ \t]*){3,}$|[-=]+[ \t]*$)")
    limits, boundaries, limit, offset = [], [], len(text), len(text)
    for physical in reversed(physical_lines):
        offset -= len(physical)
        line = physical.rstrip("\r\n")
        marker = re.match(r"^ *(`{3,}|~{3,})(.*)$", line)
        boundary = not line.strip() or bool(block_start.match(line)) or bool(marker and (marker[1][0] == "~" or "`" not in marker[2]))
        heading = re.match(r"^ {0,3}#{1,6}(?:[ \t]|$)", line)
        limits.append(offset + len(physical) if heading else limit)
        boundaries.append(boundary)
        if boundary:
            limit = offset
    limits.reverse()
    boundaries.reverse()
    result, comment, fence, ticks, offset = [], False, None, 0, 0
    for index, physical in enumerate(physical_lines):
        line = physical.rstrip("\r\n")
        marker = re.match(r"^ *(`{3,}|~{3,})(.*)$", line)
        if boundaries[index] and not comment:
            ticks = 0
        if fence is not None:
            result.append(MarkdownLine(line, " " * len(line), True))
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
        elif not comment and not ticks and marker and (marker[1][0] == "~" or "`" not in marker[2]):
            fence = marker[1]
            result.append(MarkdownLine(line, " " * len(line), True))
        elif comment and line in (OPEN, CLOSE):
            # A catalog marker quoted inside a comment cannot delimit a region.
            result.append(MarkdownLine(" " * len(line), " " * len(line)))
        else:
            catalog_marker = line if not comment and not ticks and line in (OPEN, CLOSE) else None
            content, prose, i = [], [], 0
            while i < len(line):
                if comment:
                    end = line.find("-->", i)
                    end = len(line) if end < 0 else end + 3
                    content.append(" " * (end - i))
                    prose.append(" " * (end - i))
                    comment = not line[i:end].endswith("-->")
                    i = end
                elif line[i] == "`":
                    end = i + 1
                    while end < len(line) and line[end] == "`":
                        end += 1
                    size = end - i
                    if ticks == size:
                        ticks = 0
                        literal = True
                    elif not ticks and re.search(r"(?<!`)`{" + str(size) + r"}(?!`)", text[offset + end:limits[index]]):
                        ticks = size
                        literal = True
                    else:
                        literal = bool(ticks)
                    content.append(line[i:end])
                    prose.append(" " * size if literal else line[i:end])
                    i = end
                elif not ticks and line.startswith("<!--", i):
                    comment = True
                else:
                    size = 2 if not ticks and line[i] == "\\" and i + 1 < len(line) else 1
                    content.append(line[i:i + size])
                    prose.append(" " * size if ticks else line[i:i + size])
                    i += size
            result.append(MarkdownLine("".join(content), "".join(prose), catalog_marker=catalog_marker))
        offset += len(physical)
    return result


def atx_heading(token):
    marker = re.match(r'^ {0,3}(#{1,6})(?:[ \t]+|$)', token.prose)
    if marker:
        name = re.sub(r'[ \t]+#+[ \t]*$', '', token.text[marker.end(1):]).strip()
        return len(marker[1]), name
    return None, ''


def heading_anchor(heading, counts):
    heading = re.sub(r"\s+#+\s*$", "", heading)
    slug = re.sub(r"[^\w\- ]", "", re.sub(r"<[^>]*>", "", heading).lower()).replace(" ", "-")
    index = counts.get(slug, 0)
    counts[slug] = index + 1
    return slug + ("-" + str(index) if index else "")


def markdown_anchors(content):
    anchors, counts = set(), {}
    for token in markdown_lines(content):
        if token.fenced:
            continue
        anchors.update(re.findall(r'''<[a-zA-Z][^>]*\bid=['"]([^'"]+)''', token.prose))
        _, heading = atx_heading(token)
        if heading:
            anchors.add(heading_anchor(heading, counts))
    return frozenset(anchors)


def markdown_links(text):
    """Yield located inline links, masking code and comments."""
    for number, token in enumerate(markdown_lines(text), 1):
        line = token.prose
        if re.match(r"^ {0,3}\[[^\]]+\]:", line):
            continue
        # Balance parentheses in inline destinations, including paths with ().
        for match in re.finditer(r"!?\[([^\]\n]+)\]\(", line):
            start, end, depth, angle = match.end(), match.end(), 1, False
            while end < len(line) and depth:
                char = line[end]
                if char == "\\":
                    end += 2
                    continue
                if char == "<":
                    angle = True
                elif char == ">":
                    angle = False
                elif not angle and char == "(":
                    depth += 1
                elif not angle and char == ")":
                    depth -= 1
                end += 1
            if depth:
                continue
            value = line[start:end - 1].strip()
            target = re.match(r"<([^>]+)>|([^\s]+)", value)
            if target:
                yield {"label": match[1], "target": target[1] or target[2], "line": number}

def match(pattern: str, path: str) -> bool:
    """Match case-sensitive path segments. ** can span zero or more segments."""
    if pattern.startswith(':(glob)'):
        pattern = pattern[7:]
    parts = pattern.split('/')
    paths = path.split('/')

    @lru_cache(maxsize=None)
    def walk(i, j):
        if i == len(parts):
            return j == len(paths)
        if parts[i] == '**':
            return any(walk(i + 1, k) for k in range(j, len(paths) + 1))
        return j < len(paths) and fnmatch.fnmatchcase(paths[j], parts[i]) and walk(i + 1, j + 1)
    return walk(0, 0)


class Unavailable(Exception):
    pass


def read(path):
    return path.read_bytes().decode('utf-8')


def inside(root, value):
    path = Path(value)
    if path.is_absolute():
        raise Unavailable('path must be relative to root: ' + str(value))
    try:
        resolved = (root / path).resolve()
    except RuntimeError as exc:
        raise Unavailable(str(exc)) from exc
    if not resolved.is_relative_to(root):
        raise Unavailable('path escapes root: ' + str(value))
    return resolved


def route_pattern(item):
    if re.fullmatch(r'`[^`]+`', item):
        return item[1:-1]
    return None


def is_glob(pattern):
    return any(ch in pattern for ch in '*?[')


def normalize_route_pattern(root, pattern):
    raw = pattern.removeprefix(':(glob)')
    if not raw or '\0' in raw:
        raise Unavailable('invalid route pattern: ' + pattern)
    inside(root, raw)
    normalized = Path(os.path.normpath(raw)).as_posix()
    if normalized in ('', '.') or normalized == '..' or normalized.startswith('../'):
        raise Unavailable('invalid route pattern: ' + pattern)
    inside(root, normalized)
    return normalized


def items(value):
    """Split field entries on commas outside backticks."""
    return [item.strip() for item in re.split(r',(?=(?:[^`]*`[^`]*`)*[^`]*$)', value.removesuffix('.'))]


SPEC_FIELDS = frozenset({'Form', 'Summary', 'Uses', 'Code', 'Tests', 'Test seam', 'Non-goals'})
WORK_FIELDS = frozenset({'Form', 'Summary', 'Non-goals', 'Status', 'Depends on', 'Affects', 'Paths'})


def field_at(token, allowed=None):
    field = re.match(
        r'^(Form|Summary|Uses|Code|Tests|Test seam|Non-goals|Status|Depends on|Affects|Paths):(?=[ \t]|$)',
        token.prose,
    )
    if field and (allowed is None or field[1] in allowed):
        return field[1], token.text[field.end():].strip()
    return None, None


@dataclass
class Document:
    path: str
    content: str
    layer: str
    domain: Optional[str]
    h1_title: str
    tokens: list
    sections: list
    fields: dict
    summary: str
    form: Optional[str]
    form_line: int

    @property
    def title(self):
        return self.h1_title or Path(self.path).stem

    @property
    def id(self):
        if self.layer == 'L3':
            return self.domain + '/' + Path(self.path).stem
        if self.layer == 'PLAN':
            return 'plan:' + self.domain
        if self.layer == 'WORK':
            stem = Path(self.path).stem
            return 'work:' + (self.domain + '/' + stem if self.domain else stem)
        return self.domain or 'l1'

    @property
    def is_work_layer(self):
        return self.layer in ('PLAN', 'WORK')

    @property
    def modern(self):
        return self.form == FORM

    @property
    def status(self):
        return self.value('Status')

    @property
    def is_open(self):
        return self.status != 'done'

    def body(self, name):
        for i, (section, line) in enumerate(self.sections):
            if section == name:
                end = self.sections[i + 1][1] - 1 if i + 1 < len(self.sections) else len(self.tokens)
                return list(enumerate(self.tokens[line:end], line + 1))
        return []

    def value(self, name):
        return next((value for _, value in self.fields[name]), '')

    @property
    def uses(self):
        return {entry for _, value in self.fields['Uses'] for entry in items(value)
                if valid_feature(entry)}

    @property
    def affects(self):
        result = set()
        for _, value in self.fields['Affects']:
            if value in {'none', 'none.'}:
                continue
            for entry in items(value):
                if valid_spec_target(entry):
                    result.add(entry)
        return result

    @property
    def depends_on(self):
        result = set()
        for _, value in self.fields['Depends on']:
            if value in {'none', 'none.'}:
                continue
            for entry in items(value):
                if valid_work_id(entry):
                    result.add(entry)
        return result


def parse_document(path, content, layer, domain):
    tokens = markdown_lines(content)
    allowed = WORK_FIELDS if layer in ('PLAN', 'WORK') else SPEC_FIELDS
    title, sections, located = '', [], defaultdict(list)
    for number, token in enumerate(tokens, 1):
        level, name = atx_heading(token)
        if level == 1 and not title:
            title = name
        elif level == 2:
            sections.append((name, number))
        field, value = field_at(token, allowed)
        if field:
            located[field].append((number, value))

    form_line, form = next(iter(located['Form']), (1, None))
    doc = Document(path, content, layer, domain, title, tokens, sections,
                   defaultdict(list), '', form, form_line)
    doc.fields['Form'] = located['Form']
    if doc.modern or doc.is_work_layer:
        if layer == 'PLAN':
            sections_fields = {'Goal and status': {'Summary', 'Non-goals'}}
        elif layer == 'WORK':
            sections_fields = {
                'Goal and status': {'Status', 'Summary', 'Depends on', 'Non-goals'},
                'Planned impact': {'Affects', 'Paths'},
            }
        else:
            purpose = 'Purpose and scope' if layer == 'L1' else 'Purpose and boundary'
            sections_fields = {purpose: {'Summary', 'Non-goals'}}
            if layer == 'L2':
                sections_fields[purpose].add('Code')
            if layer == 'L3':
                sections_fields['Code and verification'] = {'Code', 'Tests', 'Test seam'}
                sections_fields['Relations'] = {'Uses'}
        for section, fields in sections_fields.items():
            for number, token in doc.body(section):
                field, value = field_at(token, fields)
                if field:
                    doc.fields[field].append((number, value))
    else:
        # Legacy routes can be declared anywhere, including inside old obligation blocks.
        for field in ('Summary', 'Code', 'Uses', 'Tests', 'Test seam'):
            doc.fields[field] = located[field]
    doc.summary = doc.value('Summary')
    return doc


def valid_feature(name):
    return re.fullmatch(FEATURE, name) and name.split('/')[1] != 'index'


def valid_plan_id(name):
    return bool(re.fullmatch(PLAN_ID, name))


def valid_work_id(name):
    if re.fullmatch(WORK_STANDALONE_ID, name):
        return name.split(':', 1)[1] != 'index'
    if re.fullmatch(WORK_MILESTONE_ID, name):
        return name.split('/', 1)[1] != 'index'
    return False


def valid_spec_target(name):
    return name == 'l1' or bool(re.fullmatch(SLUG, name)) or bool(valid_feature(name))


def is_case_insensitive_fs(existing_path):
    name = existing_path.name
    swapped = name.swapcase()
    if swapped == name:
        return False
    alt = existing_path.parent / swapped
    try:
        return alt.exists() and os.path.samefile(existing_path, alt)
    except OSError:
        return False


def paths_overlap(root, a_rel, b_rel, *, case_insensitive=False):
    a_p, b_p = Path(a_rel), Path(b_rel)
    if a_p == b_p or a_p.is_relative_to(b_p) or b_p.is_relative_to(a_p):
        return True
    a_res, b_res = inside(root, a_rel), inside(root, b_rel)
    if a_res == b_res or a_res.is_relative_to(b_res) or b_res.is_relative_to(a_res):
        return True
    for first, second in ((a_res, b_res), (b_res, a_res)):
        if not second.exists():
            continue
        cur = first
        while True:
            if cur.exists():
                try:
                    if os.path.samefile(cur, second):
                        return True
                except OSError:
                    pass
            if cur == root or cur.parent == cur:
                break
            cur = cur.parent
    if case_insensitive:
        ca = Path(str(a_res).lower())
        cb = Path(str(b_res).lower())
        return ca == cb or ca.is_relative_to(cb) or cb.is_relative_to(ca)
    return False


def scan_path(path):
    return '__pycache__' not in Path(path).parts and Path(path).suffix not in {'.pyc', '.pyo'}


class Index:
    def __init__(self, root, config):
        self.root = Path(root).resolve()
        config_path = self.root / (config or '.noema-docs.json')
        cfg = json.loads(read(config_path))
        if not isinstance(cfg, dict) or set(cfg) - {'l1', 'domains', 'code', 'work'}:
            raise Unavailable('invalid config keys')
        for key in ('l1', 'domains'):
            if not isinstance(cfg.get(key), str) or not cfg[key].strip():
                raise Unavailable('invalid config ' + key)
        code = cfg.get('code', [])
        if not isinstance(code, list) or any(not isinstance(v, str) or not v.strip() for v in code):
            raise Unavailable('invalid config code')
        if 'work' in cfg:
            if not isinstance(cfg['work'], str) or not cfg['work'].strip():
                raise Unavailable('invalid config work')
            self.work = self.relative(cfg['work'])
        else:
            self.work = None
        self.l1 = self.relative(cfg['l1'])
        self.domains = self.relative(cfg['domains'])
        self.code_dirs = [Path(self.relative(folder)) for folder in code]

        self.work_real_rel = None
        if self.work is not None:
            case_ci = is_case_insensitive_fs(inside(self.root, self.l1)) or is_case_insensitive_fs(inside(self.root, self.domains))
            others = [self.domains, self.l1, *(folder.as_posix() for folder in self.code_dirs)]
            for other in others:
                if paths_overlap(self.root, self.work, other, case_insensitive=case_ci):
                    raise Unavailable('work path overlaps configured spec or code path: ' + self.work)
            self.work_real_rel = inside(self.root, self.work).relative_to(self.root).as_posix()

        self.docs, self.by_id = {}, {}
        self.work_docs, self.work_by_id = {}, {}
        self.not_indexed, self.work_not_indexed = [], []
        self._files = None
        self.add(self.l1, 'L1', None)
        domains = self.root / self.domains
        if not domains.is_dir():
            raise Unavailable('missing domains directory')
        for folder in sorted(domains.iterdir()):
            if not folder.is_dir() or folder.name.startswith('.') or folder.name == '__pycache__':
                continue
            inside(self.root, folder.relative_to(self.root))
            if not re.fullmatch(SLUG, folder.name):
                raise Unavailable('invalid domain name: ' + folder.name)
            if not (folder / 'index.md').is_file():
                raise Unavailable('missing domain index: ' + folder.name)
            self.add((folder / 'index.md').relative_to(self.root).as_posix(), 'L2', folder.name)
            for file in sorted(folder.glob('*.md')):
                if file.name != 'index.md' and file.is_file():
                    rel = file.relative_to(self.root).as_posix()
                    if re.fullmatch(SLUG, file.stem):
                        self.add(rel, 'L3', folder.name)
                    elif scan_path(file):
                        self.not_indexed.append(rel)
            self.not_indexed.extend(p.relative_to(self.root).as_posix() for p in folder.rglob('*.md')
                                    if p.parent != folder and p.is_file() and scan_path(p))

        if self.work is not None:
            work_res = inside(self.root, self.work)
            work_dir = self.root / self.work
            if work_dir.exists():
                if not work_dir.is_dir():
                    raise Unavailable('work path is not a directory: ' + self.work)
                for file in sorted(work_dir.glob('*.md')):
                    if file.is_file():
                        resolved_file = inside(self.root, file.relative_to(self.root))
                        if not resolved_file.is_relative_to(work_res):
                            raise Unavailable('work file escapes work directory: ' + file.name)
                        rel = file.relative_to(self.root).as_posix()
                        if file.stem != 'index' and re.fullmatch(SLUG, file.stem):
                            self.add_work(rel, 'WORK', None)
                        elif scan_path(file):
                            self.work_not_indexed.append(rel)
                for folder in sorted(work_dir.iterdir()):
                    if not folder.is_dir() or folder.name.startswith('.') or folder.name == '__pycache__':
                        continue
                    folder_rel = folder.relative_to(self.root).as_posix()
                    resolved_folder = inside(self.root, folder_rel)
                    if not resolved_folder.is_relative_to(work_res):
                        raise Unavailable('plan directory escapes work directory: ' + folder.name)
                    if not any(not p.name.startswith('.') and p.name != '__pycache__' for p in folder.iterdir()):
                        continue
                    if not re.fullmatch(SLUG, folder.name):
                        raise Unavailable('invalid plan name: ' + folder.name)
                    index_file = folder / 'index.md'
                    if not index_file.is_file():
                        raise Unavailable('missing plan index: ' + folder.name)
                    resolved_index = inside(self.root, index_file.relative_to(self.root))
                    if not resolved_index.is_relative_to(work_res):
                        raise Unavailable('work file escapes work directory: ' + folder.name + '/index.md')
                    self.add_work(index_file.relative_to(self.root).as_posix(), 'PLAN', folder.name)
                    for file in sorted(folder.glob('*.md')):
                        if file.name != 'index.md' and file.is_file():
                            resolved_file = inside(self.root, file.relative_to(self.root))
                            if not resolved_file.is_relative_to(work_res):
                                raise Unavailable('work file escapes work directory: ' + file.name)
                            rel = file.relative_to(self.root).as_posix()
                            if re.fullmatch(SLUG, file.stem):
                                self.add_work(rel, 'WORK', folder.name)
                            elif scan_path(file):
                                self.work_not_indexed.append(rel)
                    self.work_not_indexed.extend(
                        p.relative_to(self.root).as_posix() for p in folder.rglob('*.md')
                        if p.parent != folder and p.is_file() and scan_path(p)
                    )

        self.reverse, self.routes = defaultdict(set), defaultdict(list)
        for doc in self.docs.values():
            if doc.layer == 'L3':
                for target in doc.uses:
                    self.reverse[target].add(doc.id)
            if doc.layer in ('L2', 'L3'):
                for field in ('Code', 'Tests') if doc.layer == 'L3' else ('Code',):
                    for _, value in doc.fields[field]:
                        for entry in items(value):
                            pattern = route_pattern(entry)
                            if pattern:
                                self.routes[(doc.layer, field)].append((pattern, doc.id))

        self.work_reverse, self.work_affects_reverse = defaultdict(set), defaultdict(set)
        for doc in self.work_docs.values():
            if doc.layer == 'WORK':
                for target in doc.depends_on:
                    self.work_reverse[target].add(doc.id)
                for target in doc.affects:
                    self.work_affects_reverse[target].add(doc.id)

    def relative(self, path):
        inside(self.root, path)
        normalized = Path(os.path.normpath(path)).as_posix()
        if normalized != path:
            inside(self.root, normalized)
        return normalized

    def add(self, path, layer, domain):
        doc = parse_document(path, read(inside(self.root, path)), layer, domain)
        self.docs[path] = doc
        if layer != 'L1':
            self.by_id[doc.id] = doc

    def add_work(self, path, layer, plan):
        doc = parse_document(path, read(inside(self.root, path)), layer, plan)
        self.work_docs[path] = doc
        self.work_by_id[doc.id] = doc

    def all_docs(self):
        combined = dict(self.docs)
        combined.update(self.work_docs)
        return combined

    def lookup(self, target):
        if target == 'l1':
            return self.docs[self.l1]
        norm = Path(os.path.normpath(target)).as_posix()
        return (self.by_id.get(target)
                or self.work_by_id.get(target)
                or self.docs.get(norm)
                or self.work_docs.get(norm))

    def children(self, doc):
        if doc.layer == 'PLAN':
            return (child for child in self.work_docs.values()
                    if child.layer == 'WORK' and child.domain == doc.domain)
        layer = 'L2' if doc.layer == 'L1' else 'L3'
        return (child for child in self.docs.values()
                if child.layer == layer and (doc.layer == 'L1' or doc.domain == child.domain))

    def parent(self, name):
        if name == 'l1':
            return self.docs[self.l1]
        doc = self.by_id.get(name) or self.work_by_id.get(name)
        if doc is None or doc.layer in ('L3', 'WORK'):
            raise Unavailable('unknown parent: ' + name)
        return doc

    def spec_id(self, path):
        """Identify a spec path even when Git reports it as deleted."""
        if path == self.l1:
            return 'l1'
        file = Path(path)
        if not file.is_relative_to(self.domains):
            return None
        parts = file.relative_to(self.domains).parts
        if len(parts) != 2 or not re.fullmatch(SLUG, parts[0]) or file.suffix != '.md':
            return None
        if file.stem == 'index':
            return parts[0]
        return parts[0] + '/' + file.stem if re.fullmatch(SLUG, file.stem) else None

    def work_id(self, path):
        """Identify a plan or work path even when Git reports it as deleted."""
        if self.work is None:
            return None
        file = Path(path)
        roots = [self.work]
        if self.work_real_rel and self.work_real_rel != self.work:
            roots.append(self.work_real_rel)
        parts = None
        for root_prefix in roots:
            if file.is_relative_to(root_prefix):
                parts = file.relative_to(root_prefix).parts
                break
        if parts is None or file.suffix != '.md':
            return None
        if len(parts) == 1:
            return 'work:' + file.stem if file.stem != 'index' and re.fullmatch(SLUG, file.stem) else None
        if len(parts) == 2 and re.fullmatch(SLUG, parts[0]):
            if file.stem == 'index':
                return 'plan:' + parts[0]
            return 'work:' + parts[0] + '/' + file.stem if re.fullmatch(SLUG, file.stem) else None
        return None

    def plan_status(self, plan_doc):
        kids = list(self.children(plan_doc))
        if not kids:
            return 'empty'
        statuses = {kid.status for kid in kids}
        if 'blocked' in statuses:
            return 'blocked'
        if 'active' in statuses:
            return 'active'
        if statuses == {'done'}:
            return 'done'
        if statuses == {'planned'}:
            return 'planned'
        if 'done' in statuses:
            return 'active'
        return 'invalid'

    def work_patterns(self, doc):
        patterns = []
        for _, value in doc.fields['Paths']:
            if value in {'none', 'none.'}:
                continue
            for entry in items(value):
                pattern = route_pattern(entry)
                if not pattern:
                    continue
                try:
                    patterns.append(normalize_route_pattern(self.root, pattern))
                except (Unavailable, ValueError):
                    pass
        return patterns

    def in_code(self, path):
        return any(Path(path).is_relative_to(folder) for folder in self.code_dirs)

    def owners(self, path, *, include_tests=True):
        features = {ident for pattern, ident in self.routes['L3', 'Code'] if match(pattern, path)}
        if include_tests:
            features.update(ident for pattern, ident in self.routes['L3', 'Tests'] if match(pattern, path))
        if features:
            return sorted(features), []
        return [], sorted({ident for pattern, ident in self.routes['L2', 'Code'] if match(pattern, path)})

    def files(self):
        if self._files is None:
            self._files = []
            for folder, dirs, names in os.walk(self.root):
                dirs[:] = [name for name in dirs if name not in {'.git', '__pycache__'}]
                for name in names:
                    file = Path(folder) / name
                    if name != '.git' and scan_path(file) and file.is_file():
                        if file.resolve().is_relative_to(self.root):
                            self._files.append(file.relative_to(self.root).as_posix())
        return self._files


def catalog_region(index, doc):
    heading = {'L1': 'Domain', 'L2': 'Feature', 'PLAN': 'Milestone'}[doc.layer]
    lines = [OPEN, '| ' + heading + ' | Summary |', '| --- | --- |']
    rows = []
    for child in index.children(doc):
        link = os.path.relpath(child.path, str(Path(doc.path).parent)).replace(os.sep, '/')
        title, summary = [v.replace('|', r'\|') for v in (child.title, child.summary or '-')]
        rows.append((link, '| [' + title + '](' + link + ') | ' + summary + ' |'))
    lines.extend(row for _, row in sorted(rows))
    return '\n'.join(lines + [CLOSE])


def catalog_markers(doc):
    return ([i for i, token in enumerate(doc.tokens) if token.catalog_marker == OPEN],
            [i for i, token in enumerate(doc.tokens) if token.catalog_marker == CLOSE])


def marker_bounds(doc):
    opens, closes = catalog_markers(doc)
    if len(opens) != 1 or len(closes) != 1 or opens[0] >= closes[0]:
        raise Unavailable('catalog needs exactly one ordered marker pair: ' + doc.path)
    return opens[0], closes[0]


def catalog_matches(index, doc):
    start, end = marker_bounds(doc)
    return '\n'.join(doc.content.splitlines()[start:end + 1]) == catalog_region(index, doc)


@contextmanager
def lock_directory(directory):
    if fcntl is None:
        yield
        return
    flags = os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0)
    fd = os.open(str(directory), flags)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def file_stamp(file):
    info = file.stat()
    return info.st_ino, info.st_mtime_ns, info.st_size


def write_catalog(index, doc):
    file = inside(index.root, doc.path)
    middle = catalog_region(index, doc).splitlines()[1:-1]
    with lock_directory(file.parent):
        for _ in range(3):
            before = file_stamp(file)
            latest_content = read(file)
            latest_doc = parse_document(doc.path, latest_content, doc.layer, doc.domain)
            start, end = marker_bounds(latest_doc)
            lines = latest_content.splitlines(keepends=True)
            newline = '\r\n' if lines[start].endswith('\r\n') else '\n'
            content = ''.join(lines[:start + 1]) + ''.join(line + newline for line in middle) + ''.join(lines[end:])
            if content == latest_content:
                return
            mode = stat.S_IMODE(file.stat().st_mode)
            with NamedTemporaryFile(dir=file.parent, prefix='.noema-docs-', delete=False) as stream:
                temporary = Path(stream.name)
                try:
                    stream.write(content.encode('utf-8'))
                    stream.close()
                    temporary.chmod(mode)
                    if file_stamp(file) != before or read(file) != latest_content:
                        continue
                    temporary.replace(file)
                    return
                finally:
                    temporary.unlink(missing_ok=True)
        raise Unavailable('catalog target changed concurrently: ' + doc.path)


def changed_paths(index, base):
    if not base or base.startswith('-'):
        raise Unavailable('BASE must be a revision, not a git option')

    def git(*command):
        return subprocess.run(['git', '-C', str(index.root), *command], capture_output=True)

    single = '..' not in base
    if single:
        # Later commits on BASE are not changes of this branch.
        fork = git('merge-base', base, 'HEAD')
        if not fork.returncode:
            base = os.fsdecode(fork.stdout).strip()
    commands = [['diff', '--name-only', '-z', '--no-renames', base, '--']]
    if single:
        commands.append(['ls-files', '-z', '--others', '--exclude-standard'])
    paths = set()
    for command in commands:
        result = git(*command)
        if result.returncode:
            raise Unavailable('git changed-path query failed: ' + os.fsdecode(result.stderr).strip())
        paths.update(os.fsdecode(path) for path in result.stdout.split(b'\0') if path)
    return paths


def print_no_changes(source):
    print(f'no changed paths in {source}: nothing was compared')


def walk(index, seeds, depth):
    chains = {seed: [seed] for seed in sorted(seeds)}
    queue, cut = deque(chains), set()
    while queue:
        source = queue.popleft()
        chain = chains[source]
        for user in sorted(index.reverse[source] - chains.keys()):
            if depth is not None and len(chain) > depth:
                cut.add(user)
            else:
                chains[user] = chain + [user]
                queue.append(user)
    return chains, cut - chains.keys()


def header(doc):
    return f'{doc.id}  {doc.path}  {doc.title} — {doc.summary or "-"}'


def print_lines(label, lines):
    print(label)
    for line in lines or ['-']:
        print('  ' + line)


def section_lines(doc, name):
    return [token.text.rstrip() for _, token in doc.body(name) if token.text.strip()]


def print_section(doc, name, label):
    print_lines(label, section_lines(doc, name))


def nongoals_lines(doc):
    """Return the inline value and the lines or bullets that continue it."""
    lines = []
    for start, value in doc.fields['Non-goals']:
        if value:
            lines.append(value)
        gap = False
        for token in doc.tokens[start:]:
            if not token.text.strip():
                gap = True
                continue
            item = re.match(r'^(?:- \S| {2,}\S|\t)', token.text)
            if atx_heading(token)[0] or field_at(token)[0] or (gap and not item):
                break
            lines.append(token.text.rstrip())
    return lines


def print_inherited(index, doc):
    """Print the Invariants of each parent, or the command that prints a long one."""
    parents = [index.docs[index.l1]]
    if doc.layer == 'L3':
        parents.insert(0, index.by_id[doc.domain])
    for parent in parents:
        lines = section_lines(parent, 'Invariants')
        if lines in ([], ['None.']):
            continue
        label = f'inherited invariants from {parent.id} ({parent.path})'
        size = sum(len(line) + 1 for line in lines)
        if size > INHERITED_LIMIT:
            print(f'{label}: {size} characters -> run `show {parent.id}`')
        else:
            print_lines(label, lines)


def print_feature(doc, *, impact_card=False):
    print_section(doc, 'Surface', 'Surface:' if impact_card else 'surface')
    print_section(doc, 'Invariants', 'Invariants:' if impact_card else 'invariants')
    if impact_card:
        print('Tests: ' + (doc.value('Tests') or '-'))
        print('Test seam: ' + (doc.value('Test seam') or '-'))


def print_work_body(doc, name, label, skip_fields=()):
    print(label)
    lines = [token.text.rstrip() for _, token in doc.body(name)
             if token.text.strip() and field_at(token)[0] not in skip_fields]
    for line in lines or ['-']:
        print('  ' + line)


def show(index, target):
    doc = index.lookup(target)
    if doc is None:
        print('not found: ' + target, file=sys.stderr)
        return 1
    print(header(doc))
    if doc.layer == 'PLAN':
        kids = sorted(index.children(doc), key=lambda d: d.id)
        open_kids = [k for k in kids if k.is_open]
        affects = sorted({a for k in open_kids for a in k.affects})
        print(f'layer PLAN  status {index.plan_status(doc)}  form {doc.form or "-"}')
        print('affects ' + (', '.join(affects) or 'none'))
        print(f'milestones {len(kids)} ({len(open_kids)} open, {len(kids) - len(open_kids)} done)')
        for kid in kids:
            deps = '  depends: ' + ', '.join(sorted(kid.depends_on)) if kid.depends_on else ''
            print(f'  {kid.id}  [{kid.status or "-"}]{deps}  {kid.summary or "-"}')
        return 0
    if doc.layer == 'WORK':
        print(f'layer WORK  plan {doc.domain or "-"}  status {doc.status or "-"}  form {doc.form or "-"}')
        print('depends on ' + (', '.join(sorted(doc.depends_on)) or 'none'))
        print('blocks ' + (', '.join(sorted(index.work_reverse[doc.id])) or '-'))
        print('affects ' + (', '.join(sorted(doc.affects)) or 'none'))
        print('paths ' + (doc.value('Paths') or 'none'))
        print_work_body(doc, 'Planned impact', 'contract changes', skip_fields=('Affects', 'Paths'))
        print_section(doc, 'Handoff', 'handoff')
        return 0
    form = 'legacy' if doc.form in LEGACY_FORMS else doc.form or '-'
    print(f'layer {doc.layer}  domain {doc.domain or "-"}  form {form}')
    nongoals = nongoals_lines(doc)
    if nongoals or doc.layer != 'L2':
        print_lines('non-goals', nongoals)
    if doc.layer == 'L3':
        print_feature(doc)
        print('uses ' + (', '.join(sorted(doc.uses)) or 'none'))
        print('used by ' + (', '.join(sorted(index.reverse[doc.id])) or '-'))
        print('code ' + (', '.join(value for _, value in doc.fields['Code']) or '-'))
        print('tests ' + (doc.value('Tests') or '-'))
        print('test seam ' + (doc.value('Test seam') or '-'))
    else:
        print_section(doc, 'Invariants', 'invariants')
        if doc.layer == 'L2':
            print('code ' + (', '.join(value for _, value in doc.fields['Code']) or '-'))
        children = 'domains' if doc.layer == 'L1' else 'features'
        print(f'{children} {sum(1 for _ in index.children(doc))}')
    if doc.layer != 'L1':
        print_inherited(index, doc)
    return 0


def list_work(index, plan_doc=None):
    if index.work is None:
        raise Unavailable('work directory is not configured')

    def work_row(doc, indent=''):
        deps = '  depends: ' + ', '.join(sorted(doc.depends_on)) if doc.depends_on else ''
        print(f'{indent}{doc.id}  {doc.path}  [{doc.status or "-"}]{deps}  {doc.summary or "-"}')

    plans = [plan_doc] if plan_doc is not None else sorted(
        (d for d in index.work_docs.values() if d.layer == 'PLAN'), key=lambda d: d.id)
    standalone = [] if plan_doc is not None else sorted(
        (d for d in index.work_docs.values() if d.layer == 'WORK' and d.domain is None), key=lambda d: d.id)
    work_count, open_count = 0, 0
    for plan in plans:
        print(f'{plan.id}  {plan.path}  [{index.plan_status(plan)}]  {plan.summary or "-"}')
        for kid in sorted(index.children(plan), key=lambda d: d.id):
            work_row(kid, '  ')
            work_count += 1
            open_count += int(kid.is_open)
    if standalone:
        print('standalone:')
        for item in standalone:
            work_row(item, '  ')
            work_count += 1
            open_count += int(item.is_open)
    print(f'{len(plans)} plans, {work_count} works ({open_count} open)')
    not_indexed = sorted(path for path in index.work_not_indexed
                         if plan_doc is None or Path(path).is_relative_to(Path(index.work) / plan_doc.domain))
    if not_indexed:
        print('not indexed: ' + ', '.join(not_indexed))
    return 0


def list_target(index, target):
    def row(doc, indent=''):
        print(f'{indent}{doc.id}  {doc.path}  {doc.summary or "-"}')

    if target == 'work:':
        return list_work(index)
    if target is not None:
        doc = index.lookup(target)
        if doc is None:
            print('not found: ' + target, file=sys.stderr)
            return 1
        if doc.layer == 'PLAN':
            return list_work(index, doc)
        if doc.layer == 'WORK':
            print(header(doc))
            print(f'Status: {doc.status or "-"}')
            print('Depends on: ' + (', '.join(sorted(doc.depends_on)) or 'none'))
            print('Affects: ' + (', '.join(sorted(doc.affects)) or 'none'))
            print('Paths: ' + (doc.value('Paths') or 'none'))
            return 0
        if doc.layer == 'L3':
            print(header(doc))
            print_section(doc, 'Surface', 'Surface:')
            print_section(doc, 'Invariants', 'Invariants:')
            return 0
        if doc.layer == 'L2':
            domains = [doc.id]
        else:
            target = None
    if target is None:
        row(index.docs[index.l1])
        domains = sorted({doc.domain for doc in index.docs.values() if doc.domain})
    count, features = int(target is None), 0
    for domain in domains:
        print(domain + ':')
        for doc in sorted(index.docs.values(), key=lambda d: d.id):
            if doc.domain == domain:
                row(doc, '  ')
                count += 1
                features += doc.layer == 'L3'
    print(f'{count} documents ({features} features)')
    if target is None and index.work is not None:
        plans = sum(1 for d in index.work_docs.values() if d.layer == 'PLAN')
        works = [d for d in index.work_docs.values() if d.layer == 'WORK']
        open_works = sum(1 for d in works if d.is_open)
        print(f'work: {plans} plans, {len(works)} works ({open_works} open)')
    not_indexed = sorted(path for path in index.not_indexed
                         if target is None or Path(path).is_relative_to(Path(index.domains) / domains[0]))
    if not_indexed:
        print('not indexed: ' + ', '.join(not_indexed))
    return 0


def print_impact_cards(index, features, domains, shared, depth):
    """Print owners, then dependents. A shared domain has a changed file with only an L2 route."""
    full = len(features) + len(domains) <= CARD_LIMIT
    for ident in sorted(features):
        doc = index.by_id[ident]
        print(f'owner {ident} ({doc.path})')
        if full:
            print_feature(doc, impact_card=True)
    for ident in sorted(domains):
        doc = index.by_id[ident]
        print(f'domain-owner {ident} ({doc.path}) [no L3 feature]')
        if full:
            print_section(doc, 'Invariants', 'Invariants:')
    if not full:
        print(f'contracts omitted for {len(features) + len(domains)} owners: run `show <id>` for each owner')
    # Any feature of the domain can use a shared file, so each one starts a reverse walk.
    members = {child.id: domain for domain in shared for child in index.children(index.by_id[domain])}
    chains, cut = walk(index, features, depth)
    shared_chains, shared_cut = walk(index, members, depth)
    for ident, chain in shared_chains.items():
        chains.setdefault(ident, [members[chain[0]], *chain])
    cut = (cut | shared_cut) - chains.keys()
    for ident in sorted(chains.keys() - features):
        print(f'affected {ident} ({index.by_id[ident].path})  chain: ' + ' -> '.join(chains[ident]))
    if cut:
        print(f'more at depth {depth + 1}: {len(cut)} features')


def print_related_work(index, features, domains, hit_l1, concrete_paths, exclude_ids=()):
    if index.work is None:
        return
    spec_hits = set(features) | set(domains) | ({'l1'} if hit_l1 else set())
    for doc in sorted(index.work_docs.values(), key=lambda d: d.id):
        if doc.layer != 'WORK' or not doc.is_open or doc.id in exclude_ids:
            continue
        reasons = sorted(doc.affects & spec_hits)
        patterns = index.work_patterns(doc)
        matched_paths = sorted({p for p in concrete_paths if any(match(pat, p) for pat in patterns)})
        reasons.extend(f'`{p}`' for p in matched_paths)
        if reasons:
            print(f'related work {doc.id} ({doc.path})  status {doc.status}  matched: {", ".join(reasons)}')


def route_planned_path(index, path):
    spec_doc = index.docs.get(path)
    if spec_doc is not None:
        if spec_doc.layer == 'L3':
            return [spec_doc.id], [], False
        if spec_doc.layer == 'L2':
            return [], [spec_doc.id], False
        return [], [], True
    owners, domain_owners = index.owners(path)
    return owners, domain_owners, False


def work_items_for_impact(index, doc, *, include_done=False):
    if doc.layer == 'WORK':
        return [doc]
    kids = sorted(index.children(doc), key=lambda d: d.id)
    if include_done:
        return kids
    return [k for k in kids if k.is_open]


def impact_work_changed(index, work_doc, base, depth):
    work_items = work_items_for_impact(index, work_doc, include_done=True)
    declared_affects = set()
    declared_patterns = []
    for item in work_items:
        declared_affects.update(item.affects)
        for pat in index.work_patterns(item):
            if pat not in declared_patterns:
                declared_patterns.append(pat)

    paths = sorted(changed_paths(index, base))
    if not paths:
        print_no_changes(base)
    features, domains, shared, specs, changed_work = set(), set(), set(), set(), set()
    actual_non_work = []
    actual_specs, actual_owners = set(), set()
    matched_items, undeclared = set(), set()

    for target in paths:
        doc = index.docs.get(target) or index.work_docs.get(target)
        path = index.relative(doc.path if doc else target)
        if not scan_path(path):
            continue
        wid = index.work_id(path)
        if wid:
            changed_work.add(path)
            continue
        actual_non_work.append(path)
        spec = index.spec_id(path)
        if spec:
            specs.add(path)
            actual_specs.add(spec)
        if doc:
            owners = [doc.id] if doc.layer == 'L3' else []
            domain_owners = [doc.id] if doc.layer == 'L2' else []
        else:
            owners, domain_owners = index.owners(path)
            shared.update(domain_owners)
        features.update(owners)
        domains.update(domain_owners)
        actual_owners.update(owners)
        actual_owners.update(domain_owners)
        if owners or domain_owners:
            labels = owners or [f'{owner} [domain route only; no L3 feature]' for owner in domain_owners]
            print(f'route {path} -> {", ".join(labels)}')
        elif not spec and index.in_code(path) and inside(index.root, path).is_file():
            print('unrouted: ' + path)
        elif doc and doc.layer == 'L1':
            print(f'route {path} -> l1')

        path_matched_pats = [pat for pat in declared_patterns if match(pat, path)]
        if path_matched_pats:
            matched_items.update(f'`{pat}`' for pat in path_matched_pats)
            if spec and spec in declared_affects:
                matched_items.add(spec)
            for owner in owners + domain_owners:
                if owner in declared_affects:
                    matched_items.add(owner)
        else:
            if spec:
                if spec in declared_affects:
                    matched_items.add(spec)
                else:
                    undeclared.add(spec)
            elif owners or domain_owners:
                for owner in owners or domain_owners:
                    if owner in declared_affects:
                        matched_items.add(owner)
                    else:
                        undeclared.add(owner)
            elif index.in_code(path):
                undeclared.add(f'`{path}`')

    if specs:
        print('changed specs: ' + ', '.join(sorted(specs)))
    if changed_work:
        print('changed work: ' + ', '.join(sorted(changed_work)))
    print_impact_cards(index, features, domains, shared, depth)

    untouched = set()
    touched_specs = actual_specs | actual_owners
    for target in declared_affects:
        if target not in touched_specs:
            untouched.add(target)
    for pat in declared_patterns:
        if not any(match(pat, p) for p in actual_non_work):
            untouched.add(f'`{pat}`')

    print(f'declared vs actual ({work_doc.id} against {base}):')
    print('  matched: ' + (', '.join(sorted(matched_items)) or 'none'))
    print('  undeclared: ' + (', '.join(sorted(undeclared)) or 'none'))
    print('  untouched: ' + (', '.join(sorted(untouched)) or 'none'))
    return 0


def is_absent(index, target):
    """An ID that names no document, file, or route is a typing error, not a planned file."""
    if index.lookup(target) is not None:
        return False
    if target.startswith(('plan:', 'work:')):
        return True
    return (valid_spec_target(target) and not (index.root / target).exists()
            and not any(index.owners(target)))


def impact(index, targets, base, depth):
    if targets and base is not None:
        doc = index.lookup(targets[0])
        if doc is None:
            if targets[0].startswith(('plan:', 'work:')):
                print('not found: ' + targets[0], file=sys.stderr)
                return 1
            raise Unavailable('choose targets or --changed BASE')
        if not doc.is_work_layer:
            raise Unavailable('choose targets or --changed BASE')
        return impact_work_changed(index, doc, base, depth)

    changed = base is not None
    absent = [] if changed else [target for target in targets if is_absent(index, target)]
    if absent:
        for target in absent:
            print('not found: ' + target, file=sys.stderr)
        return 1
    paths = sorted(changed_paths(index, base)) if changed else targets
    if changed and not paths:
        print_no_changes(base)
    features, domains, shared, specs, changed_work = set(), set(), set(), set(), set()
    concrete_paths, explicit_work = [], set()
    hit_l1 = False

    def route_group(label, files):
        """Print one route line for the files of a folder or glob."""
        nonlocal hit_l1
        group_features, group_domains, group_l1, unrouted = set(), set(), False, []
        for file in files:
            owners, domain_owners, is_l1 = route_planned_path(index, file)
            group_features.update(owners)
            group_domains.update(domain_owners)
            if file not in index.docs:
                shared.update(domain_owners)
            group_l1 = group_l1 or is_l1
            if not owners and not domain_owners and not is_l1:
                unrouted.append(file)
            concrete_paths.append(file)
        features.update(group_features)
        domains.update(group_domains)
        hit_l1 = hit_l1 or group_l1
        labels = sorted(group_features) + [
            f'{owner} [domain route only; no L3 feature]' for owner in sorted(group_domains)]
        if group_l1:
            labels.append('l1')
        if labels:
            print(f'route {label} -> {", ".join(labels)}')
        code_unrouted = [file for file in unrouted if index.in_code(file)]
        for file in code_unrouted:
            print('unrouted: ' + file)
        if unrouted and not labels and not code_unrouted:
            print('unrouted: ' + label)

    for target in paths:
        doc = index.lookup(target) if not changed else (index.docs.get(target) or index.work_docs.get(target))
        if doc and doc.is_work_layer and not changed:
            items_to_walk = work_items_for_impact(index, doc)
            if not items_to_walk:
                print('no open milestones: ' + doc.id)
                continue
            for item in items_to_walk:
                explicit_work.add(item.id)
                print(f'work {item.id} ({item.path})  status {item.status or "-"}')
                for aff in sorted(item.affects):
                    if aff == 'l1':
                        hit_l1 = True
                        print(f'affects l1 ({index.l1})')
                    elif aff in index.by_id:
                        target_doc = index.by_id[aff]
                        if target_doc.layer == 'L3':
                            features.add(aff)
                            print(f'affects {aff}')
                        else:
                            domains.add(aff)
                            print(f'affects {aff} [domain]')
                    else:
                        print(f'affects unknown: {aff}')
                for pat in index.work_patterns(item):
                    if is_glob(pat):
                        matched_files = sorted(p for p in index.files() if match(pat, p))
                        if not matched_files:
                            print('no match yet: ' + pat)
                            continue
                        route_group(pat, matched_files)
                    else:
                        concrete_paths.append(pat)
                        owners, domain_owners, is_l1 = route_planned_path(index, pat)
                        features.update(owners)
                        domains.update(domain_owners)
                        if pat not in index.docs:
                            shared.update(domain_owners)
                        hit_l1 = hit_l1 or is_l1
                        if owners or domain_owners:
                            labels = owners or [
                                f'{owner} [domain route only; no L3 feature]' for owner in domain_owners]
                            print(f'route {pat} -> {", ".join(labels)}')
                        elif is_l1:
                            print(f'route {pat} -> l1')
                        elif inside(index.root, pat).is_file():
                            print('unrouted: ' + pat)
                        else:
                            print('no match yet: ' + pat)
            continue
        path = index.relative(doc.path if doc else target)
        if not scan_path(path):
            continue
        if not changed and (index.root / path).is_dir():
            files = sorted(file for file in index.files() if Path(file).is_relative_to(path))
            if files:
                route_group(path + '/', files)
            else:
                print('no files in: ' + path + '/')
            continue
        wid = index.work_id(path)
        if changed and wid:
            changed_work.add(path)
            continue
        concrete_paths.append(path)
        spec = index.spec_id(path)
        if changed and spec:
            specs.add(path)
        if doc:
            owners = [doc.id] if doc.layer == 'L3' else []
            domain_owners = [doc.id] if doc.layer == 'L2' else []
            if doc.layer == 'L1':
                hit_l1 = True
        else:
            owners, domain_owners = index.owners(path)
            shared.update(domain_owners)
        features.update(owners)
        domains.update(domain_owners)
        if owners or domain_owners:
            labels = owners or [f'{owner} [domain route only; no L3 feature]' for owner in domain_owners]
            print(f'route {path} -> {", ".join(labels)}')
        elif not changed or (not spec and index.in_code(path) and inside(index.root, path).is_file()):
            if doc and doc.layer == 'L1':
                print(f'route {path} -> l1')
                continue
            print('unrouted: ' + path)
    if specs:
        print('changed specs: ' + ', '.join(sorted(specs)))
    if changed_work:
        print('changed work: ' + ', '.join(sorted(changed_work)))
    print_impact_cards(index, features, domains, shared, depth)
    print_related_work(index, features, domains, hit_l1, concrete_paths, exclude_ids=explicit_work)
    return 0


def link_destination(doc, target):
    url = urlsplit(target)
    if url.scheme or url.netloc:
        return None
    path = unquote(url.path)
    path = os.path.normpath(str(Path(doc.path).parent / path)) if path else doc.path
    return path.replace(os.sep, '/'), unquote(url.fragment)


def body_content(doc, section):
    return [(n, token) for n, token in doc.body(section) if token.fenced or token.text.strip()]


def has_nongoals(doc, purpose_body):
    if doc.value('Non-goals'):
        return True
    lines = {n for n, _ in doc.fields['Non-goals']}
    after = False
    for n, token in purpose_body:
        if n in lines:
            after = True
        elif after and token.text.strip():
            return bool(re.match(r'^- \S', token.prose))
    return False


def lint_form(doc, add):
    if not doc.h1_title:
        add(1, 1, 'missing H1 title', 'add an H1 title')

    expected = [line[3:] for line in read(TEMPLATES / (doc.layer.lower() + '.md')).splitlines()
                if line.startswith('## ')]
    seen, last = set(), -1
    for name, number in doc.sections:
        if name not in expected or name in seen or expected.index(name) < last:
            add(number, 1, 'unexpected, repeated, or out-of-order H2: ' + name, 'follow the layer template')
        if name in expected:
            last = max(last, expected.index(name))
        seen.add(name)
    for name in expected:
        if name not in seen:
            add(1, 1, 'missing H2: ' + name, 'add the section from the layer template')

    purpose = expected[0]
    purpose_body = doc.body(purpose)
    purpose_start = purpose_body[0][0] - 1 if purpose_body else 1
    if doc.is_work_layer and not doc.fields['Form']:
        add(purpose_start, 1, 'missing Form', 'write `Form: noema-docs/3` under the first H2')
    elif (len(doc.fields['Form']) != 1 or not doc.sections or doc.sections[0][0] != purpose
          or doc.form_line not in {n for n, _ in purpose_body}):
        add(doc.form_line, 1, 'Form must appear once under the first H2', 'move the field to the purpose section')
    summaries = doc.fields['Summary']
    if len(summaries) != 1 or not doc.summary:
        add(purpose_start, 1, 'expected one non-empty Summary under the first H2', 'write a one-sentence summary')
    allowed = WORK_FIELDS if doc.is_work_layer else SPEC_FIELDS
    if purpose in seen and not any(token.prose.strip() and not field_at(token, allowed)[0]
                                   and not re.match(r'^ {0,3}#', token.prose)
                                   for _, token in purpose_body):
        add(purpose_start, 1, 'empty ' + purpose, 'describe the purpose and boundary')
    if doc.layer in ('L1', 'L3', 'PLAN', 'WORK') and not has_nongoals(doc, purpose_body):
        add(purpose_start, 1, 'missing or empty Non-goals', 'state what is outside the scope')

    if doc.layer == 'WORK':
        handoff_lines = {n for n, _ in doc.body('Handoff')}
        statuses = doc.fields['Status']
        if len(statuses) != 1 or statuses[0][1] not in WORK_STATUSES:
            line = statuses[0][0] if statuses else purpose_start
            add(line, 1, 'invalid or missing Status',
                'write `Status: planned`, `active`, `blocked`, or `done` under the first H2')
        for n, token in enumerate(doc.tokens, 1):
            if n in handoff_lines:
                continue
            field, value = field_at(token, WORK_FIELDS)
            if field == 'Status' and (n, value) not in statuses:
                add(n, 1, 'misplaced Status field', 'move the field to Goal and status')

    for name, number in doc.sections:
        if name in {'Surface', 'Invariants', 'Terms', 'Planned impact'} and not any(
                token.text.strip() for _, token in doc.body(name)):
            add(number, 1, 'empty ' + name, 'describe the section or write `None.`')
        if name == 'Handoff' and doc.layer == 'WORK' and doc.status in {'active', 'blocked'} and not any(
                token.text.strip() for _, token in doc.body(name)):
            add(number, 1, 'empty Handoff', 'record next steps or open questions for active or blocked work')
    terms = [token.text.rstrip() for _, token in body_content(doc, 'Terms')]
    if terms and terms != ['None.']:
        table = (len(terms) >= 2 and all(line.startswith('|') for line in terms)
                 and re.fullmatch(r'\|(?:\s*:?-+:?\s*\|)+', terms[1]))
        bullets = terms[0].startswith('- ') and all(
            line.startswith(('- ', '  ', '\t')) for line in terms)
        if not (table or bullets):
            add(next(n for name, n in doc.sections if name == 'Terms'), 1,
                'invalid Terms', 'use `None.`, a table, or a bullet list')
    for n, token in enumerate(doc.tokens, 1):
        if '<fill:' in token.prose:
            add(n, 8, 'unfilled marker', 'replace the marker with project text')


def lint_items(doc, add):
    surface = body_content(doc, 'Surface') if doc.layer == 'L3' else []
    if [token.text.rstrip() for _, token in surface] != ['None.']:
        for n, token in surface:
            if not re.fullmatch(r'- `[^`\s](?:[^`]*[^`\s])?` — \S.*', token.text.rstrip()):
                add(n, 2, 'invalid Surface entry', 'use a backticked name, an em dash, and an outcome, or `None.`')

    invariants = body_content(doc, 'Invariants')
    if [token.text.rstrip() for _, token in invariants] == ['None.']:
        return
    bullets = []
    for n, token in invariants:
        if re.match(r'^- \S', token.text):
            bullets.append([])
        elif (not bullets or token.fenced or not re.match(r'^(?: {2,}|\t)', token.text)
              or re.match(r'^\s*(?:#{1,6}|[-+*]|[0-9]+[.)])(?:\s|$)', token.text)):
            add(n, 2, 'invalid Invariants entry', 'use a top-level bullet or `None.`')
            continue
        bullets[-1].append((n, token))
    for bullet in bullets:
        if not any(token.text[m.end():].strip() for _, token in bullet
                   for m in re.finditer(r'(?<![\w-])Why:(?=[ \t]|$)', token.prose)):
            add(bullet[0][0], 2, 'invariant is missing a Why: reason', 'state the harm if the invariant breaks')


def lint_catalog(index, doc, add):
    try:
        start, end = marker_bounds(doc)
    except Unavailable:
        opens, closes = catalog_markers(doc)
        if doc.modern or doc.is_work_layer or opens or closes:
            add(min(opens + closes, default=0) + 1,
                3, 'missing or ambiguous catalog region', 'add one ordered marker pair')
        else:
            linked = set()
            for link in markdown_links(doc.content):
                try:
                    dest = link_destination(doc, link['target'])
                except ValueError:
                    continue  # R5 reports malformed destinations.
                if dest:
                    linked.add(dest[0])
            for child in index.children(doc):
                if child.path not in linked:
                    add(1, 3, 'missing child link: ' + child.path, 'add a link to the child')
        return
    if doc.modern or doc.is_work_layer:
        name = {'L1': 'Domains', 'L2': 'Features', 'PLAN': 'Milestones'}[doc.layer]
        lines = {n for n, _ in doc.body(name)}
        if start + 1 not in lines or end + 1 not in lines:
            add(start + 1, 3, 'catalog is outside ' + name, 'move the marker region into the catalog section')
    if not catalog_matches(index, doc):
        add(start + 1, 3, 'catalog differs', 'run `catalog --write`')


def lint_relations(index, doc, add):
    if doc.modern:
        relations = body_content(doc, 'Relations')
        if len(doc.fields['Uses']) != 1:
            add(relations[0][0] if relations else 1, 4, 'expected one Uses: line', 'write feature IDs or `Uses: none.`')
        for n, token in relations:
            if field_at(token)[0] != 'Uses':
                add(n, 4, 'unexpected line in Relations', 'keep only the `Uses:` line')
        for n, token in enumerate(doc.tokens, 1):
            field, value = field_at(token)
            if field == 'Uses' and (n, value) not in doc.fields['Uses']:
                add(n, 4, 'misplaced Uses field', 'move the field to Relations')
    for n, value in doc.fields['Uses']:
        if value in {'none', 'none.'}:
            continue
        for entry in items(value):
            if not valid_feature(entry):
                if doc.modern:
                    add(n, 4, 'malformed Uses entry: ' + (entry or '(empty)'), 'write a domain/feature ID')
                continue
            if entry == doc.id or entry not in index.by_id:
                message = 'Uses names this feature: ' if entry == doc.id else 'Uses target unknown: '
                add(n, 4, message + entry, 'point to another live feature or remove the entry')


def lint_routes(index, doc, add):
    if doc.modern and doc.layer in ('L2', 'L3'):
        required = ('Code',) if doc.layer == 'L2' else ('Code', 'Tests', 'Test seam')
        for field in required:
            entries = doc.fields[field]
            if len(entries) != 1 or not entries[0][1]:
                add(entries[0][0] if entries else 1, 6, 'expected one non-empty ' + field + ': line',
                    'complete the fields in the layer template')
        for n, token in enumerate(doc.tokens, 1):
            field, value = field_at(token)
            if field in required and (n, value) not in doc.fields[field]:
                add(n, 6, 'misplaced ' + field + ' field', 'move the field to its template section')
        if doc.layer == 'L3':
            for n, token in body_content(doc, 'Code and verification'):
                if field_at(token)[0] not in required:
                    add(n, 6, 'unexpected line in Code and verification', 'keep only the three required fields')

    for field, literals in (('Code', {'none (planned)', 'unknown'}), ('Tests', {'none'})):
        for n, value in doc.fields[field]:
            entries = items(value)
            if value.removesuffix('.') in literals or (not doc.modern and '<fill:' in doc.tokens[n - 1].prose):
                continue
            for entry in entries:
                pattern = route_pattern(entry)
                valid = False
                if pattern:
                    try:
                        inside(index.root, pattern.removeprefix(':(glob)'))
                        valid = any(match(pattern, path) for path in index.files())
                    except (Unavailable, ValueError):
                        pass
                if not valid:
                    add(n, 6, 'invalid or unmatched ' + field + ' item: ' + (entry or '(empty)'),
                        'use a root-relative path or glob that matches a file, or a documented field value')


def work_cycles(index):
    graph = {
        doc.id: [dep for dep in doc.depends_on if dep != doc.id and dep in index.work_by_id]
        for doc in index.work_by_id.values() if doc.layer == 'WORK'
    }
    in_cycle = set()
    for start in graph:
        seen, queue = set(), deque(graph[start])
        while queue:
            node = queue.popleft()
            if node == start:
                in_cycle.add(start)
                break
            if node in seen:
                continue
            seen.add(node)
            queue.extend(graph.get(node, ()))
    return in_cycle


def lint_work_relations(index, doc, add, cycles):
    handoff_lines = {n for n, _ in doc.body('Handoff')}
    impact_body = body_content(doc, 'Planned impact')
    affects_entries = doc.fields['Affects']
    if len(affects_entries) != 1 or not affects_entries[0][1]:
        add(affects_entries[0][0] if affects_entries else (impact_body[0][0] if impact_body else 1),
            4, 'expected one Affects: line', 'write spec IDs or `Affects: none.`')
    for n, token in enumerate(doc.tokens, 1):
        if n in handoff_lines:
            continue
        field, value = field_at(token, WORK_FIELDS)
        if field == 'Affects' and (n, value) not in affects_entries:
            add(n, 4, 'misplaced Affects field', 'move the field to Planned impact')
    for n, value in affects_entries:
        if not value or value in {'none', 'none.'}:
            continue
        for entry in items(value):
            if not valid_spec_target(entry):
                add(n, 4, 'malformed Affects entry: ' + (entry or '(empty)'),
                    'write `l1`, a domain, or a domain/feature ID')
            elif doc.is_open and entry != 'l1' and entry not in index.by_id:
                add(n, 4, 'Affects target unknown: ' + entry, 'point to a live spec target or remove the entry')

    goal_body = body_content(doc, 'Goal and status')
    depends_entries = doc.fields['Depends on']
    if len(depends_entries) != 1 or not depends_entries[0][1]:
        add(depends_entries[0][0] if depends_entries else (goal_body[0][0] if goal_body else 1),
            4, 'expected one Depends on: line', 'write work IDs or `Depends on: none.`')
    for n, token in enumerate(doc.tokens, 1):
        if n in handoff_lines:
            continue
        field, value = field_at(token, WORK_FIELDS)
        if field == 'Depends on' and (n, value) not in depends_entries:
            add(n, 4, 'misplaced Depends on field', 'move the field to Goal and status')
    for n, value in depends_entries:
        if not value or value in {'none', 'none.'}:
            continue
        for entry in items(value):
            if not valid_work_id(entry):
                add(n, 4, 'malformed Depends on entry: ' + (entry or '(empty)'),
                    'write a `work:<item>` or `work:<plan>/<item>` ID')
            elif entry == doc.id:
                add(n, 4, 'Depends on names this work: ' + entry, 'remove the self-dependency')
            elif doc.is_open and entry not in index.work_by_id:
                add(n, 4, 'Depends on target unknown: ' + entry, 'point to a live work item or remove the entry')
    if doc.id in cycles:
        line = depends_entries[0][0] if depends_entries else 1
        add(line, 4, 'Depends on cycle includes: ' + doc.id, 'break the dependency cycle')


def lint_work_paths(index, doc, add):
    handoff_lines = {n for n, _ in doc.body('Handoff')}
    impact_body = body_content(doc, 'Planned impact')
    entries = doc.fields['Paths']
    if len(entries) != 1 or not entries[0][1]:
        add(entries[0][0] if entries else (impact_body[0][0] if impact_body else 1),
            6, 'expected one non-empty Paths: line', 'write backticked paths/globs or `Paths: none.`')
    for n, token in enumerate(doc.tokens, 1):
        if n in handoff_lines:
            continue
        field, value = field_at(token, WORK_FIELDS)
        if field == 'Paths' and (n, value) not in entries:
            add(n, 6, 'misplaced Paths field', 'move the field to Planned impact')
    for n, value in entries:
        if not value or value in {'none', 'none.'}:
            continue
        for entry in items(value):
            pattern = route_pattern(entry)
            if not pattern or pattern.endswith('/'):
                add(n, 6, 'invalid Paths item: ' + (entry or '(empty)'),
                    'use a backticked root-relative file path or glob (for a directory, use `dir/**`), or `Paths: none.`')
                continue
            try:
                normalized = normalize_route_pattern(index.root, pattern)
            except (Unavailable, ValueError):
                add(n, 6, 'invalid Paths item: ' + entry,
                    'use a backticked root-relative file path or glob, or `Paths: none.`')
                continue
            if not is_glob(normalized) and inside(index.root, normalized).is_dir():
                add(n, 6, 'Paths item names a directory: ' + entry,
                    f'use a glob such as `{normalized}/**`')


def lint_scope(index, args, changed):
    all_docs = index.all_docs()
    if changed is None:
        if not args.docs:
            return set(all_docs), set()
        docs = set()
        for target in args.docs:
            doc = index.lookup(target)
            if doc is None:
                raise Unavailable('unknown scope document: ' + target)
            docs.add(doc.path)
        return docs, set()

    scope, parent_catalogs = set(), set()
    for path in changed:
        ident = index.spec_id(path)
        if ident:
            scope.add(path)
            if '/' in ident:
                domain = ident.split('/')[0]
                parent_catalogs.add((Path(index.domains) / domain / 'index.md').as_posix())
                if ident not in index.by_id:
                    scope.update(index.by_id[user].path for user in index.reverse[ident])
            elif ident != 'l1':
                parent_catalogs.add(index.l1)
            for wid in index.work_affects_reverse[ident]:
                wdoc = index.work_by_id[wid]
                if wdoc.is_open:
                    scope.add(wdoc.path)
        wid = index.work_id(path)
        if wid:
            scope.add(path)
            if wid.startswith('work:') and '/' in wid:
                plan = wid.split(':', 1)[1].split('/', 1)[0]
                parent_catalogs.add((Path(index.work) / plan / 'index.md').as_posix())
            if wid not in index.work_by_id:
                for dep_id in index.work_reverse[wid]:
                    wdoc = index.work_by_id[dep_id]
                    if wdoc.is_open:
                        scope.add(wdoc.path)
        features, domains = index.owners(path)
        scope.update(index.by_id[owner].path for owner in features)
        if domains and index.in_code(path):
            scope.update(index.by_id[owner].path for owner in domains)
    return scope, parent_catalogs


def stale_candidates(index, changed):
    """Count the changed code files of each feature whose own spec did not change."""
    result = Counter()
    for path in changed:
        for ident in index.owners(path, include_tests=False)[0]:
            if index.by_id[ident].path not in changed:
                result[ident] += 1
    return result


def lint(index, args):
    changed = None
    if args.changed is not None:
        changed = changed_paths(index, args.changed)
    elif args.changed_paths is not None:
        changed = read(inside(index.root, args.changed_paths)).splitlines()
    if changed is not None:
        changed = {index.relative(path) for path in changed if path and scan_path(path)}
    scope, parent_catalogs = lint_scope(index, args, changed)
    all_docs = index.all_docs()
    cycles = work_cycles(index) if index.work_docs else set()
    findings = []
    anchors = {}

    for path, doc in sorted(all_docs.items()):
        def add(n, rule, message, fix):
            findings.append((path, n, rule, message, fix))

        if path in scope:
            if doc.is_work_layer:
                lint_form(doc, add)
                for n, form in doc.fields['Form']:
                    if form != FORM:
                        add(n, 1, 'unknown form: ' + (form or '(empty)'),
                            'write `Form: noema-docs/3`, or update the installed noema-docs plugin if this document uses a newer form')
                if doc.layer == 'WORK':
                    lint_work_relations(index, doc, add, cycles)
                    lint_work_paths(index, doc, add)
            else:
                if doc.modern:
                    lint_form(doc, add)
                    lint_items(doc, add)
                for n, form in doc.fields['Form']:
                    if form != FORM and form not in LEGACY_FORMS:
                        add(n, 1, 'unknown form: ' + (form or '(empty)'),
                            'write `Form: noema-docs/3`, or update the installed noema-docs plugin if this document uses a newer form')
                if doc.layer == 'L3':
                    lint_relations(index, doc, add)
                lint_routes(index, doc, add)
        if doc.layer in ('L1', 'L2', 'PLAN') and (path in scope or path in parent_catalogs):
            lint_catalog(index, doc, add)

        for link in markdown_links(doc.content):
            target = link['target']
            try:
                dest = link_destination(doc, target)
            except ValueError:
                if path in scope:
                    add(link['line'], 5, 'bad link: ' + target, 'fix the path or anchor')
                continue
            if dest is None:
                continue
            file, anchor = dest
            if path not in scope and file not in scope:
                continue
            try:
                resolved = inside(index.root, file)
                bad = not (resolved.is_file() or (resolved.is_dir() and not anchor))
                if anchor and not bad:
                    if file not in anchors:
                        content = all_docs[file].content if file in all_docs else read(resolved)
                        anchors[file] = markdown_anchors(content) if '\0' not in content else set()
                    bad = anchor not in anchors[file]
            except (Unavailable, OSError, ValueError):
                bad = True
            if bad:
                add(link['line'], 5, 'bad link: ' + target, 'fix the path or anchor')

    domain_only, routed_domains = 0, set()
    for path in changed or ():
        if not index.in_code(path) or not inside(index.root, path).is_file():
            continue
        features, domains = index.owners(path, include_tests=False)
        if not features and domains:
            domain_only += 1
            routed_domains.update(domains)
        elif not features:
            findings.append((path, 1, 7, 'unrouted changed code',
                             'add the path to the owning feature or domain `Code:` line'))
    for path, line, rule, message, fix in sorted(findings):
        print(f'{path}:{line}: R{rule} {message} -> {fix}')
    if domain_only:
        print(f'domain-only changed code (no L3 feature): {domain_only} files ({", ".join(sorted(routed_domains))})')
    candidates = stale_candidates(index, changed or ())
    if candidates:
        print(f'code changed, spec unchanged: {len(candidates)} features (compare each spec with its code)')
        for ident, count in sorted(candidates.items()):
            print(f'  {ident} ({index.by_id[ident].path})  changed code files: {count}')
    if changed is not None and not changed:
        print_no_changes(args.changed if args.changed is not None else args.changed_paths)
    docs = [all_docs[path] for path in scope | parent_catalogs if path in all_docs]
    modern = sum(doc.modern for doc in docs)
    legacy = sum(not doc.is_work_layer and doc.form in LEGACY_FORMS for doc in docs)
    not_indexed = sorted(index.not_indexed + index.work_not_indexed)
    suffix = '; not indexed: ' + ', '.join(not_indexed) if not_indexed else ''
    print(f'checked {len(docs)} documents ({modern} noema-docs/3, {legacy} legacy: form not checked); '
          f'{len(findings)} findings{suffix}')
    return int(args.strict and bool(findings))


def render_template(template_name, title, summary):
    replacements = {'# ': title, 'Summary: ': summary}
    lines = read(TEMPLATES / template_name).splitlines(keepends=True)
    for i, line in enumerate(lines):
        for prefix, value in replacements.items():
            if line.startswith(prefix):
                lines[i] = prefix + value + '\n'
    return ''.join(lines)


def ensure_dirs(target_dir):
    missing = []
    current = target_dir
    while not current.exists():
        missing.append(current)
        current = current.parent
    created = []
    try:
        for folder in reversed(missing):
            folder.mkdir()
            created.append(folder)
    except OSError:
        cleanup_dirs(reversed(created))
        raise
    return list(reversed(created))


def cleanup_dirs(dirs):
    for folder in dirs:
        try:
            folder.rmdir()
        except OSError:
            break


def new_document(index, args):
    if any(not value.strip() or len(value.splitlines()) != 1 or '\r' in value or '\n' in value
           for value in (args.title, args.summary)):
        raise Unavailable('title and summary must be non-empty and on one line')

    if args.name.startswith('plan:'):
        if index.work is None:
            raise Unavailable('work directory is not configured')
        if not valid_plan_id(args.name):
            raise Unavailable('new expects plan:<slug> with a valid slug')
        plan = args.name.split(':', 1)[1]
        work_res = inside(index.root, index.work)
        plan_dir = inside(index.root, (Path(index.work) / plan).as_posix())
        path = (Path(index.work) / plan / 'index.md').as_posix()
        file = inside(index.root, path)
        if not plan_dir.is_relative_to(work_res) or not file.is_relative_to(work_res):
            raise Unavailable('target escapes work directory: ' + path)
        if file.exists():
            raise Unavailable('target already exists: ' + path)
        if plan_dir.exists() and not plan_dir.is_dir():
            raise Unavailable('target already exists: ' + (Path(index.work) / plan).as_posix())
        content = render_template('plan.md', args.title, args.summary)
        created_dirs = ensure_dirs(plan_dir)
        try:
            stream = file.open('xb')
        except OSError:
            cleanup_dirs(created_dirs)
            raise
        try:
            with stream:
                stream.write(content.encode('utf-8'))
            index.add_work(path, 'PLAN', plan)
        except (OSError, Unavailable):
            file.unlink(missing_ok=True)
            cleanup_dirs(created_dirs)
            raise
        print(path)
        return 0

    if args.name.startswith('work:'):
        if index.work is None:
            raise Unavailable('work directory is not configured')
        if not valid_work_id(args.name):
            raise Unavailable('new expects work:<item> or work:<plan>/<item> with valid slugs and item other than index')
        rest = args.name.split(':', 1)[1]
        work_res = inside(index.root, index.work)
        content = render_template('work.md', args.title, args.summary)
        if '/' in rest:
            plan, item = rest.split('/', 1)
            parent = index.work_by_id.get('plan:' + plan)
            if parent is None:
                raise Unavailable('missing plan index: ' + plan)
            marker_bounds(parent)
            path = (Path(parent.path).parent / (item + '.md')).as_posix()
            file = inside(index.root, path)
            if not file.is_relative_to(work_res):
                raise Unavailable('target escapes work directory: ' + path)
            if file.exists():
                raise Unavailable('target already exists: ' + path)
            stream = file.open('xb')
            try:
                with stream:
                    stream.write(content.encode('utf-8'))
                index.add_work(path, 'WORK', plan)
                write_catalog(index, parent)
            except (OSError, Unavailable):
                file.unlink(missing_ok=True)
                raise
            print(path)
            print(parent.path)
            return 0
        work_dir = inside(index.root, index.work)
        path = (Path(index.work) / (rest + '.md')).as_posix()
        file = inside(index.root, path)
        if not file.is_relative_to(work_res):
            raise Unavailable('target escapes work directory: ' + path)
        if file.exists():
            raise Unavailable('target already exists: ' + path)
        created_dirs = ensure_dirs(work_dir)
        try:
            stream = file.open('xb')
        except OSError:
            cleanup_dirs(created_dirs)
            raise
        try:
            with stream:
                stream.write(content.encode('utf-8'))
            index.add_work(path, 'WORK', None)
        except (OSError, Unavailable):
            file.unlink(missing_ok=True)
            cleanup_dirs(created_dirs)
            raise
        print(path)
        return 0

    if not valid_feature(args.name):
        raise Unavailable('new expects domain/name, plan:<plan>, work:<item>, or work:<plan>/<item> with valid slugs')
    domain, name = args.name.split('/')
    parent = index.by_id.get(domain)
    if parent is None or parent.layer != 'L2':
        raise Unavailable('missing domain index: ' + domain)
    marker_bounds(parent)
    path = (Path(parent.path).parent / (name + '.md')).as_posix()
    file = inside(index.root, path)
    if file.exists():
        raise Unavailable('target already exists: ' + path)
    content = render_template('l3.md', args.title, args.summary)
    stream = file.open('xb')
    try:
        with stream:
            stream.write(content.encode('utf-8'))
        index.add(path, 'L3', domain)
        write_catalog(index, parent)
    except (OSError, Unavailable):
        file.unlink()
        raise
    print(path)
    print(parent.path)
    return 0


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Unavailable(message)


def main(argv=None):
    parser = Parser(description=__doc__)
    parser.add_argument('--root', default='.')
    parser.add_argument('--config')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('list').add_argument('target', nargs='?')
    commands.add_parser('show').add_argument('target')
    command = commands.add_parser('impact')
    command.add_argument('targets', nargs='*')
    command.add_argument('--changed')
    command.add_argument('--depth', default='1')
    command = commands.add_parser('lint')
    command.add_argument('docs', nargs='*')
    scope = command.add_mutually_exclusive_group()
    scope.add_argument('--all', action='store_true')
    scope.add_argument('--changed')
    scope.add_argument('--changed-paths')
    command.add_argument('--strict', action='store_true')
    commands.add_parser('template').add_argument('layer', choices=('L1', 'L2', 'L3', 'PLAN', 'WORK'))
    command = commands.add_parser('new')
    command.add_argument('name')
    command.add_argument('--title', required=True)
    command.add_argument('--summary', required=True)
    command = commands.add_parser('catalog')
    command.add_argument('parent')
    command.add_argument('--write', action='store_true')
    try:
        args = parser.parse_args(argv)
        if args.command == 'template':
            print(read(TEMPLATES / (args.layer.lower() + '.md')), end='')
            return 0
        if args.command == 'lint' and args.docs and (args.all or args.changed is not None or args.changed_paths is not None):
            raise Unavailable('choose one lint scope')
        depth = None
        if args.command == 'impact':
            if not args.targets and args.changed is None:
                raise Unavailable('choose targets or --changed BASE')
            if args.targets and args.changed is not None and len(args.targets) != 1:
                raise Unavailable('choose targets or --changed BASE')
            if args.depth != 'all':
                if not re.fullmatch(r'[0-9]+', args.depth):
                    raise Unavailable('depth must be a nonnegative integer or all')
                depth = int(args.depth)
        index = Index(args.root, args.config)
        if args.command == 'list':
            return list_target(index, args.target)
        if args.command == 'show':
            return show(index, args.target)
        if args.command == 'impact':
            return impact(index, args.targets, args.changed, depth)
        if args.command == 'lint':
            return lint(index, args)
        if args.command == 'new':
            return new_document(index, args)
        doc = index.parent(args.parent)
        if args.write:
            write_catalog(index, doc)
            print(doc.path)
        else:
            print(catalog_region(index, doc))
            try:
                same = catalog_matches(index, doc)
            except Unavailable:
                same = False
            print('same' if same else 'differs')
        return 0
    except (Unavailable, OSError, ValueError) as exc:
        print('unavailable: ' + ' '.join(str(exc).splitlines()), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
