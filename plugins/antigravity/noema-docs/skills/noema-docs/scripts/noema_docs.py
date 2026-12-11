#!/usr/bin/env python3
"""In-memory noema-docs reader and CLI (Python 3.9)."""
import argparse
from collections import defaultdict, deque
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


OPEN = '<!-- noema-docs:catalog -->'
CLOSE = '<!-- /noema-docs:catalog -->'
FORM = 'noema-docs/3'
LEGACY_FORMS = {None, 'noema-docs/1', 'noema-docs/2'}
SLUG = r'[a-z0-9]+(?:-[a-z0-9]+)*'
FEATURE = SLUG + '/' + SLUG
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


def items(value):
    """Split field entries on commas outside backticks."""
    return [item.strip() for item in re.split(r',(?=(?:[^`]*`[^`]*`)*[^`]*$)', value.removesuffix('.'))]


def field_at(token):
    field = re.match(r'^(Form|Summary|Uses|Code|Tests|Test seam|Non-goals):(?=[ \t]|$)', token.prose)
    if field:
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
        return self.domain or 'l1'

    @property
    def modern(self):
        return self.form == FORM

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


def parse_document(path, content, layer, domain):
    tokens = markdown_lines(content)
    title, sections, located = '', [], defaultdict(list)
    for number, token in enumerate(tokens, 1):
        level, name = atx_heading(token)
        if level == 1 and not title:
            title = name
        elif level == 2:
            sections.append((name, number))
        field, value = field_at(token)
        if field:
            located[field].append((number, value))

    form_line, form = next(iter(located['Form']), (1, None))
    doc = Document(path, content, layer, domain, title, tokens, sections,
                   defaultdict(list), '', form, form_line)
    doc.fields['Form'] = located['Form']
    if doc.modern:
        purpose = 'Purpose and scope' if layer == 'L1' else 'Purpose and boundary'
        sections_fields = {purpose: {'Summary', 'Non-goals'}}
        if layer == 'L2':
            sections_fields[purpose].add('Code')
        if layer == 'L3':
            sections_fields['Code and verification'] = {'Code', 'Tests', 'Test seam'}
            sections_fields['Relations'] = {'Uses'}
        for section, fields in sections_fields.items():
            for number, token in doc.body(section):
                field, value = field_at(token)
                if field in fields:
                    doc.fields[field].append((number, value))
    else:
        # Legacy routes can be declared anywhere, including inside old obligation blocks.
        for field in ('Summary', 'Code', 'Uses', 'Tests', 'Test seam'):
            doc.fields[field] = located[field]
    doc.summary = doc.value('Summary')
    return doc


def valid_feature(name):
    return re.fullmatch(FEATURE, name) and name.split('/')[1] != 'index'


def scan_path(path):
    return '__pycache__' not in Path(path).parts and Path(path).suffix not in {'.pyc', '.pyo'}


class Index:
    def __init__(self, root, config):
        self.root = Path(root).resolve()
        config_path = self.root / (config or '.noema-docs.json')
        cfg = json.loads(read(config_path))
        if not isinstance(cfg, dict) or set(cfg) - {'l1', 'domains', 'code'}:
            raise Unavailable('invalid config keys')
        for key in ('l1', 'domains'):
            if not isinstance(cfg.get(key), str) or not cfg[key].strip():
                raise Unavailable('invalid config ' + key)
        code = cfg.get('code', [])
        if not isinstance(code, list) or any(not isinstance(v, str) or not v.strip() for v in code):
            raise Unavailable('invalid config code')
        self.l1 = self.relative(cfg['l1'])
        self.domains = self.relative(cfg['domains'])
        self.code_dirs = [Path(self.relative(folder)) for folder in code]

        self.docs, self.by_id = {}, {}
        self.not_indexed = []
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

    def lookup(self, target):
        if target == 'l1':
            return self.docs[self.l1]
        return self.by_id.get(target) or self.docs.get(Path(os.path.normpath(target)).as_posix())

    def children(self, doc):
        layer = 'L2' if doc.layer == 'L1' else 'L3'
        return (child for child in self.docs.values()
                if child.layer == layer and (doc.layer == 'L1' or doc.domain == child.domain))

    def parent(self, name):
        doc = self.docs[self.l1] if name == 'l1' else self.by_id.get(name)
        if doc is None or doc.layer == 'L3':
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
    heading = 'Domain' if doc.layer == 'L1' else 'Feature'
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


def write_catalog(index, doc):
    start, end = marker_bounds(doc)
    lines = doc.content.splitlines(keepends=True)
    newline = '\r\n' if lines[start].endswith('\r\n') else '\n'
    middle = catalog_region(index, doc).splitlines()[1:-1]
    content = ''.join(lines[:start + 1]) + ''.join(line + newline for line in middle) + ''.join(lines[end:])
    if content == doc.content:
        return
    file = inside(index.root, doc.path)
    mode = stat.S_IMODE(file.stat().st_mode)
    with NamedTemporaryFile(dir=file.parent, prefix='.noema-docs-', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(content.encode('utf-8'))
            stream.close()
            temporary.chmod(mode)
            temporary.replace(file)
        finally:
            temporary.unlink(missing_ok=True)


def changed_paths(index, base):
    if not base or base.startswith('-'):
        raise Unavailable('BASE must be a revision, not a git option')
    commands = [['diff', '--name-only', '-z', '--no-renames', base, '--']]
    if '..' not in base:
        commands.append(['ls-files', '-z', '--others', '--exclude-standard'])
    paths = set()
    for command in commands:
        result = subprocess.run(['git', '-C', str(index.root), *command], capture_output=True)
        if result.returncode:
            raise Unavailable('git changed-path query failed: ' + os.fsdecode(result.stderr).strip())
        paths.update(os.fsdecode(path) for path in result.stdout.split(b'\0') if path)
    return paths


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


def print_section(doc, name, label):
    print(label)
    lines = [token.text.rstrip() for _, token in doc.body(name) if token.text.strip()]
    for line in lines or ['-']:
        print('  ' + line)


def print_feature(doc, *, impact_card=False):
    print_section(doc, 'Surface', 'Surface:' if impact_card else 'surface')
    print_section(doc, 'Invariants', 'Invariants:' if impact_card else 'invariants')
    if impact_card:
        print('Tests: ' + (doc.value('Tests') or '-'))
        print('Test seam: ' + (doc.value('Test seam') or '-'))


def show(index, target):
    doc = index.lookup(target)
    if doc is None:
        print('not found: ' + target, file=sys.stderr)
        return 1
    print(header(doc))
    form = 'legacy' if doc.form in LEGACY_FORMS else doc.form or '-'
    print(f'layer {doc.layer}  domain {doc.domain or "-"}  form {form}')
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
    return 0


def list_target(index, target):
    def row(doc, indent=''):
        print(f'{indent}{doc.id}  {doc.path}  {doc.summary or "-"}')

    if target is not None:
        doc = index.lookup(target)
        if doc is None:
            print('not found: ' + target, file=sys.stderr)
            return 1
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
    not_indexed = sorted(path for path in index.not_indexed
                         if target is None or Path(path).is_relative_to(Path(index.domains) / domains[0]))
    if not_indexed:
        print('not indexed: ' + ', '.join(not_indexed))
    return 0


def impact(index, targets, base, depth):
    changed = base is not None
    paths = sorted(changed_paths(index, base)) if changed else targets
    features, domains, specs = set(), set(), set()
    for target in paths:
        doc = index.lookup(target) if not changed else index.docs.get(target)
        path = index.relative(doc.path if doc else target)
        if not scan_path(path):
            continue
        spec = index.spec_id(path)
        if changed and spec:
            specs.add(path)
        if doc:
            owners = [doc.id] if doc.layer == 'L3' else []
            domain_owners = [doc.id] if doc.layer == 'L2' else []
        else:
            owners, domain_owners = index.owners(path)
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
    for ident in sorted(features):
        doc = index.by_id[ident]
        print(f'owner {ident} ({doc.path})')
        print_feature(doc, impact_card=True)
    for ident in sorted(domains):
        doc = index.by_id[ident]
        print(f'domain-owner {ident} ({doc.path}) [no L3 feature]')
        print_section(doc, 'Invariants', 'Invariants:')
    chains, cut = walk(index, features, depth)
    for ident in sorted(chains.keys() - features):
        print(f'affected {ident} ({index.by_id[ident].path})  chain: ' + ' -> '.join(chains[ident]))
    if cut:
        print(f'more at depth {depth + 1}: {len(cut)} features')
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
    if (len(doc.fields['Form']) != 1 or not doc.sections or doc.sections[0][0] != purpose
            or doc.form_line not in {n for n, _ in purpose_body}):
        add(doc.form_line, 1, 'Form must appear once under the first H2', 'move the field to the purpose section')
    summaries = doc.fields['Summary']
    if len(summaries) != 1 or not doc.summary:
        add(purpose_start, 1, 'expected one non-empty Summary under the first H2', 'write a one-sentence summary')
    if purpose in seen and not any(token.prose.strip() and not field_at(token)[0]
                                   and not re.match(r'^ {0,3}#', token.prose)
                                   for _, token in purpose_body):
        add(purpose_start, 1, 'empty ' + purpose, 'describe the purpose and boundary')
    if doc.layer in ('L1', 'L3') and not has_nongoals(doc, purpose_body):
        add(purpose_start, 1, 'missing or empty Non-goals', 'state what is outside the scope')

    for name, number in doc.sections:
        if name in {'Surface', 'Invariants', 'Terms'} and not any(
                token.text.strip() for _, token in doc.body(name)):
            add(number, 1, 'empty ' + name, 'describe the section or write `None.`')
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
        if doc.modern or opens or closes:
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
    if doc.modern:
        name = 'Domains' if doc.layer == 'L1' else 'Features'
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


def lint_scope(index, args, changed):
    if changed is None:
        if not args.docs:
            return set(index.docs), set()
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
        features, domains = index.owners(path)
        scope.update(index.by_id[owner].path for owner in features)
        if domains and index.in_code(path):
            scope.update(index.by_id[owner].path for owner in domains)
    return scope, parent_catalogs


def lint(index, args):
    changed = None
    if args.changed is not None:
        changed = changed_paths(index, args.changed)
    elif args.changed_paths is not None:
        changed = read(inside(index.root, args.changed_paths)).splitlines()
    if changed is not None:
        changed = {index.relative(path) for path in changed if path and scan_path(path)}
    scope, parent_catalogs = lint_scope(index, args, changed)
    findings = []
    anchors = {}

    for path, doc in sorted(index.docs.items()):
        def add(n, rule, message, fix):
            findings.append((path, n, rule, message, fix))

        if path in scope:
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
        if doc.layer in ('L1', 'L2') and (path in scope or path in parent_catalogs):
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
                        content = index.docs[file].content if file in index.docs else read(resolved)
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
    docs = [index.docs[path] for path in scope | parent_catalogs if path in index.docs]
    modern = sum(doc.modern for doc in docs)
    legacy = sum(doc.form in LEGACY_FORMS for doc in docs)
    suffix = '; not indexed: ' + ', '.join(sorted(index.not_indexed)) if index.not_indexed else ''
    print(f'checked {len(docs)} documents ({modern} noema-docs/3, {legacy} legacy: form not checked); '
          f'{len(findings)} findings{suffix}')
    return int(args.strict and bool(findings))


def new_document(index, args):
    if not valid_feature(args.name):
        raise Unavailable('new expects domain/name with valid slugs and name other than index')
    domain, name = args.name.split('/')
    parent = index.by_id.get(domain)
    if parent is None or parent.layer != 'L2':
        raise Unavailable('missing domain index: ' + domain)
    marker_bounds(parent)
    if any(not value.strip() or len(value.splitlines()) != 1 or '\r' in value or '\n' in value
           for value in (args.title, args.summary)):
        raise Unavailable('title and summary must be non-empty and on one line')
    path = (Path(parent.path).parent / (name + '.md')).as_posix()
    file = inside(index.root, path)
    if file.exists():
        raise Unavailable('target already exists: ' + path)
    replacements = {'# ': args.title, 'Summary: ': args.summary}
    lines = read(TEMPLATES / 'l3.md').splitlines(keepends=True)
    for i, line in enumerate(lines):
        for prefix, value in replacements.items():
            if line.startswith(prefix):
                lines[i] = prefix + value + '\n'
    content = ''.join(lines)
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
    commands.add_parser('template').add_argument('layer', choices=('L1', 'L2', 'L3'))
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
            if bool(args.targets) == (args.changed is not None):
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
