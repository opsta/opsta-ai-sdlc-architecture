#!/usr/bin/env python3
# Copyright 2026 Opsta (Thailand) Co., Ltd. SPDX-License-Identifier: Apache-2.0
"""Architecture folder checker for the opsta-ai-sdlc-architecture skill. Python 3.8+, standard library only.

    python3 architecture_check.py check  [--root DIR] [--dir PATH]
    python3 architecture_check.py stale  --base REF [--worktree] [--mode warn|block] [--root DIR] [--dir PATH]
    python3 architecture_check.py report [--root DIR] [--dir PATH]

--root  the project root that `covers` globs are relative to (default: git top level of the current directory,
        else the current directory).
--dir   the architecture folder, relative to the root (default: docs/architecture, the one place it lives in
        every repository). An `architecture/` folder at the root is not allowed: `check` reports it as an error
        and says how to move it.

check   structure, the human-facing documents, and every relative link in the folder's Markdown files (drafts/ and
        archive/ excepted) points at a file or folder that exists. Exit 0 when there are no errors (warnings
        allowed), 1 when there are errors.
        Human-facing documents: README.md has headings naming Brief, Actors and Glossary (or a glossary.md);
        service blueprints are required flows named flows/blueprint-<loop>.md (small: at least 1, full: at least 2),
        each a Mermaid block with `box` groups Frontstage, Backstage and Support and a status on every message
        ([built], [PR ...], [planned], [unconfirmed] or [undecided]). A message may open with a step id [J1.S3]: ids
        are well-formed and unique across flows/blueprint-*.md; when <dir>/progress/progress.yaml exists, every
        progress step id must be in a blueprint (error) and every blueprint id in progress.yaml (warning). Full profile also: README headings naming Scope and
        Quality scenarios (3-5 rows), and actors.md with the artefact table (artefact | created by | when | how
        they learn what to put in it) holding a row for every element label of the containers picture (the
        first line of each draw.io vertex value; free text and edge labels excepted). Things only a human can
        fill are warnings: a missing artefact row, a cell left empty or "?", a <placeholder> left from the template.
        Codes: every code-like id (L1, T3, W7, G7, D-123, ADR-005: 1-3 capitals, an optional dash, 1-4 digits) in
        a diagram label or in the folder's Markdown (code spans, code blocks, link targets and status labels
        excepted) needs a definition: a glossary row (README Glossary section or glossary.md), a row of a
        decisions/ table, or a table row in the same file, whose first cell names it (ranges such as "T1 to T5"
        or "D-228 - D-241" count). A code without one is a warning.
stale   PR mode. Lists diagrams whose `covers` the PR (merge-base of REF and HEAD .. HEAD) touched while none of
        the diagram's files changed in the PR and the staleness rule holds. Prints a Markdown comment body on
        stdout (empty when there is nothing to say). Exit 0 none stale, 1 some stale, 2 no usable git history.
        --worktree also counts uncommitted and untracked changes (as made now), to covers and to diagram files:
        the self-check an agent runs before it commits.
        --mode is for CI (the project's ARCH_STALE_MODE): warn exits 0 even when something is stale (the comment
        says it does not block), block exits 1 when something is stale (the comment says the merge is blocked).
        Without --mode the exit codes above apply.
report  every diagram the staleness rule calls stale, over the whole history. Same output and exit codes.

Staleness rule (one rule everywhere): a diagram is stale when the newest commit that touched its `covers` is newer
than both the newest commit that touched any of its files and the confirm time. The confirm time is the committer
time of the commit that last changed the entry's `confirmed` line (git blame), not the calendar date, so a covers
commit made after a confirm on the same day is still caught. An uncommitted `confirmed` line counts only with
--worktree. All times are committer times.

Files under <dir>/progress/ (the optional progress module) never count as a covers change and are never diagrams.

Ignore rules (per diagram, optional): a covers change counts only when the changed file is not matched by the
entry's `ignore` globs and, for a .json, .yaml or .yml file when the entry has `ignore_keys`, the parsed document
before and after the change differs outside those keys. A key path is dotted, `*` matches one key or list index
(fnmatch inside a segment), e.g. services.*.memory; a matching key is dropped before the compare, so adding or
removing an ignored key does not count either. Before = `git show <parent>:<path>` (first parent for a merge).
JSON uses the json module. YAML uses a small built-in parser for the common subset: block maps and lists, plain and
quoted one-line scalars, one-line flow [..] and {..}, block scalars (| and >), comments and several documents
(---). Anchors, aliases, tags, merge keys (<<), complex keys (?) and multi-line plain or quoted scalars are outside
it: such a file cannot be compared, so every change to it counts (`check` warns). Scalars compare as text: 80 and
"80" are equal.

diagrams.yaml subset (anything else is an error, with its line number):
- a top-level mapping with keys at column 0: `profile: small|full`, optionally `language: <tag>` (the
  documentation language, a tag such as en, th, ja or pt-BR; English when omitted) and `diagrams:` (no value
  on that line), followed by the list of diagrams;
- each list item starts with "- key: value" (at column 0 or indented by two spaces, the same for every item); the
  other keys of the item are indented two spaces more than its dash;
- full-line comments (#) and blank lines anywhere; a trailing " # comment" after a value;
- values: a double- or single-quoted string, a plain word (no ": " or " #"), true/false, a date YYYY-MM-DD,
  or a one-line flow list [a, "b", 'c'] of those scalars. Quote globs and key paths that start with "*". No block lists, nested maps, anchors or multi-line text.

Release: the CI adapters download this file from the GitHub release tag v<__version__>, pinned by sha256. Raise
__version__ whenever the file changes for a release.
"""
import argparse
import datetime
import time
import os
import re
import subprocess
import sys
import urllib.parse
import xml.etree.ElementTree as ET

__version__ = "2.1.2"

KEYS = ("id", "file", "required", "question", "readers", "covers", "ignore", "ignore_keys", "confirmed")
REQUIRED_KEYS = ("id", "file", "required", "question", "readers", "covers")   # ignore, ignore_keys, confirmed optional
KEY_PATH_RE = re.compile(r"^[^.\s]+(\.[^.\s]+)*$")
STRUCTURED = (".json", ".yaml", ".yml")
STALE_MODES = ("warn", "block")
TOP_KEYS = ("profile", "language", "diagrams")
PROFILES = ("small", "full")
DEFAULT_LANGUAGE = "en"   # documentation language when diagrams.yaml has no language: key
LANGUAGE_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
READERS = ("dev", "ops", "security", "owner", "customer")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ARCH_DIR = "docs/architecture"   # where the folder lives, in every repository
ROOT_DIR = "architecture"        # the old place at the repository root, not allowed
SAFE_PATH = re.compile(r"^[A-Za-z0-9._/-]{1,200}$")
SHORT_LIVED = ("drafts", "archive")
PROGRESS_DIR = "progress"   # the optional progress module: never a diagram, never a covers change
MARK = "<!-- opsta-ai-sdlc-architecture:stale -->"


class ManifestError(Exception):
    pass


class FileRefused(ValueError):
    """A file the checker will not read: not a regular file, or larger than its cap (limit_for)."""


FILE_MAX = 1 << 20       # text files (Markdown, YAML, JSON, CLAUDE.md): larger than 1 MiB is refused
DIAGRAM_MAX = 16 << 20   # draw.io pictures (.drawio.svg, .drawio, .svg) embed images: refused above 16 MiB
DIAGRAM_EXT = (".drawio.svg", ".drawio", ".svg")
LEGEND_FRAMES_MAX = 64   # legend frames considered per picture; keeps label extraction linear in the cell count
LINE_MAX = 4000      # Markdown lines are checked up to this many characters (bounds every per-line regex)
REFUSED = {}         # path -> reason, for files check refused to read during this run


def limit_for(path):
    """The read cap of a file: DIAGRAM_MAX for draw.io pictures, FILE_MAX for everything else."""
    return DIAGRAM_MAX if str(path).lower().endswith(DIAGRAM_EXT) else FILE_MAX


def too_large(path, limit, size=None):
    kind = "a diagram file" if limit == DIAGRAM_MAX else "a text file" if limit == FILE_MAX else "this file"
    return "is larger than %d bytes (%d MiB, the cap for %s)%s" % (
        limit, limit >> 20, kind, " (%d bytes)" % size if size is not None else "")


def read_file(path, limit=None, head=False):
    """Bytes of a regular file of at most limit bytes (default: limit_for(path)). The open never blocks (O_NONBLOCK: a FIFO or a symlink to
    a device is refused without reading). head=True returns the first limit bytes of a larger file instead of
    refusing it. Raises OSError (missing, unreadable) or FileRefused."""
    import stat
    if limit is None:
        limit = limit_for(path)
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise FileRefused("is not a regular file")
        if not head and st.st_size > limit:
            raise FileRefused(too_large(path, limit, st.st_size))
        with os.fdopen(fd, "rb") as fh:
            fd = None
            data = fh.read(limit + 1)
    finally:
        if fd is not None:
            os.close(fd)
    if len(data) > limit:
        if not head:
            raise FileRefused(too_large(path, limit))
        data = data[:limit]
    return data


def capped_lines(text):
    """text.splitlines(), each line cut to LINE_MAX characters."""
    return [l[:LINE_MAX] for l in text.splitlines()]


def strip_code_spans(line):
    """The line without inline code spans (a backtick run closed by the next run of the same length), in linear
    time: a regex with a backreference is quadratic on long unclosed runs."""
    runs, i, n = [], 0, len(line)
    while i < n:
        if line[i] == "`":
            j = i
            while j < n and line[j] == "`":
                j += 1
            runs.append((i, j - i))
            i = j
        else:
            i += 1
    if not runs:
        return line
    nxt, last = [None] * len(runs), {}
    for k in range(len(runs) - 1, -1, -1):
        nxt[k] = last.get(runs[k][1])
        last[runs[k][1]] = k
    out, pos, k = [], 0, 0
    while k < len(runs):
        m = nxt[k]
        start, size = runs[k]
        if m is not None and runs[m][0] > start + size:
            out.append(line[pos:start])
            pos = runs[m][0] + size
            k = m + 1
        else:
            k += 1
    out.append(line[pos:])
    return "".join(out)


def strip_html_comments(line):
    """The line without <!-- ... --> comments (an unclosed one is kept), in linear time."""
    out, pos = [], 0
    while True:
        a = line.find("<!--", pos)
        b = line.find("-->", a + 4) if a >= 0 else -1
        if a < 0 or b < 0:
            out.append(line[pos:])
            return "".join(out)
        out.append(line[pos:a])
        pos = b + 3


def read_text(path):
    """Text of a file the checker reads, or None when it is missing or refused (refusals land in REFUSED)."""
    try:
        data = read_file(path)
    except OSError:
        return None
    except FileRefused as e:
        REFUSED[os.path.normpath(path)] = str(e)
        return None
    return data.decode("utf-8", "replace")


def read_xml(path):
    """Root element of a draw.io file (the embedded <mxfile> of a .drawio.svg); raises ET.ParseError, OSError
    or FileRefused."""
    try:
        data = read_file(path)
    except FileRefused as e:
        REFUSED[os.path.normpath(path)] = str(e)
        raise
    root = ET.fromstring(data)
    if path.endswith(".svg"):
        root = ET.fromstring(root.get("content") or "")
    return root


# --- restricted YAML ------------------------------------------------------------------------------------------

def _strip_comment(s):
    """Drop a trailing ' # ...' that is outside quotes."""
    q = None
    for i, c in enumerate(s):
        if q:
            if c == "\\" and q == '"':
                continue
            if c == q and not (q == '"' and i and s[i - 1] == "\\"):
                q = None
        elif c in "\"'":
            q = c
        elif c == "#" and (i == 0 or s[i - 1] in " \t"):
            return s[:i].rstrip()
    return s.rstrip()


def _scalar(s, n):
    s = s.strip()
    if not s:
        raise ManifestError("line %d: empty value" % n)
    if s[0] == '"':
        if len(s) < 2 or s[-1] != '"':
            raise ManifestError("line %d: unterminated double-quoted string" % n)
        body = s[1:-1]
        if re.search(r'(?<!\\)"', body.replace("\\\\", "")):
            raise ManifestError("line %d: stray quote in string" % n)
        return re.sub(r'\\(["\\/])', r"\1", body)
    if s[0] == "'":
        if len(s) < 2 or s[-1] != "'":
            raise ManifestError("line %d: unterminated single-quoted string" % n)
        return s[1:-1].replace("''", "'")
    if s in ("true", "false"):
        return s == "true"
    if s[0] in "[]{}&*!|>%@`" or ": " in s:
        raise ManifestError("line %d: unsupported YAML value %r (see the subset in the script header)" % (n, s[:40]))
    return s


def _split_flow(body, n):
    items, cur, q = [], "", None
    for i, c in enumerate(body):
        if q:
            cur += c
            if c == q and not (q == '"' and cur[-2:-1] == "\\"):
                q = None
        elif c in "\"'":
            q = c
            cur += c
        elif c == ",":
            items.append(cur)
            cur = ""
        elif c in "[]{}":
            raise ManifestError("line %d: nested lists or maps are not supported" % n)
        else:
            cur += c
    if q:
        raise ManifestError("line %d: unterminated string in list" % n)
    if cur.strip() or items:
        items.append(cur)
    return [_scalar(x, n) for x in items]


def _value(raw, n):
    s = _strip_comment(raw).strip()
    if s.startswith("["):
        if not s.endswith("]"):
            raise ManifestError("line %d: a flow list must close on the same line" % n)
        return _split_flow(s[1:-1], n)
    return _scalar(s, n)


KEY_LINE = re.compile(r"^([A-Za-z_][\w-]*):(?:[ \t]+(.*))?$")


def parse_manifest(text):
    """Parse the restricted diagrams.yaml subset.

    Returns (top, items): top maps each top-level key other than `diagrams` to (line number, value); items is a
    list of (line number, dict), one per diagram, in file order."""
    top, items = {}, []
    seen_list = in_list = False
    indent = None
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        lead = len(line) - len(line.lstrip())
        if "\t" in line[:lead]:
            raise ManifestError("line %d: tabs are not allowed for indentation" % n)
        if lead == 0 and not line.startswith("- "):
            m = KEY_LINE.match(line)
            if not m:
                raise ManifestError("line %d: expected 'key: value' at the top level" % n)
            key, raw = m.group(1), m.group(2)
            if key in top or (key == "diagrams" and seen_list):
                raise ManifestError("line %d: duplicate key %s" % (n, key))
            has_value = raw is not None and bool(_strip_comment(raw).strip())
            if key == "diagrams":
                if has_value:
                    raise ManifestError("line %d: diagrams: takes the list on the next lines, not a value" % n)
                seen_list = in_list = True
                continue
            if not has_value:
                raise ManifestError("line %d: %s has no value (block values are not supported)" % (n, key))
            top[key] = (n, _value(raw, n))
            in_list = False
            continue
        if not in_list:
            raise ManifestError("line %d: list items belong under 'diagrams:' (the file is a mapping: "
                                "'profile: small|full', then 'diagrams:' and the list)" % n)
        body = line[lead:]
        if body.startswith("- "):
            if indent is None:
                if lead not in (0, 2):
                    raise ManifestError("line %d: list items start at column 0 or 2" % n)
                indent = lead
            elif lead != indent:
                raise ManifestError("line %d: every list item starts at the same column" % n)
            body = body[2:]
            items.append((n, {}))
        elif indent is None or lead != indent + 2:
            raise ManifestError("line %d: expected '- key: value' or a key indented two spaces past the dash" % n)
        m = KEY_LINE.match(body)
        if not m:
            raise ManifestError("line %d: expected 'key: value'" % n)
        key, raw = m.group(1), m.group(2)
        if raw is None or not _strip_comment(raw).strip():
            raise ManifestError("line %d: %s has no value (block values are not supported)" % (n, key))
        entry = items[-1][1]
        if key in entry:
            raise ManifestError("line %d: duplicate key %s" % (n, key))
        entry[key] = _value(raw, n)
    if not seen_list:
        raise ManifestError("no 'diagrams:' list (the file is a mapping: 'profile: small|full', then 'diagrams:')")
    return top, items


# --- globs ----------------------------------------------------------------------------------------------------

GLOB_MAX_LEN = 256     # check rejects longer covers / ignore globs
GLOB_MAX_STARS = 16    # ... and globs with more '*' than this


class Glob:
    """A compiled git-style glob. match() simulates the pattern as a set of states over the path, one step per
    character, so it never backtracks: time is at most len(path) x len(pattern), whatever the pattern."""
    LIT, ONE, STAR, ANY, OPT0, OPT1 = range(6)

    def __init__(self, pattern):
        while "**/**/" in pattern:
            pattern = pattern.replace("**/**/", "**/")
        self.pattern = pattern
        nodes, i = [], 0
        while i < len(pattern):
            if pattern.startswith("**/", i):        # zero or more whole segments
                nodes += [(self.OPT0, None), (self.OPT1, None)]
                i += 3
            elif pattern.startswith("/**", i) and i + 3 == len(pattern):   # trailing '/**': '/' then anything
                nodes += [(self.LIT, "/"), (self.ANY, None)]
                i += 3
            elif pattern.startswith("**", i):
                nodes.append((self.ANY, None))
                i += 2
            elif pattern[i] == "*":
                nodes.append((self.STAR, None))
                i += 1
            elif pattern[i] == "?":
                nodes.append((self.ONE, None))
                i += 1
            else:
                nodes.append((self.LIT, pattern[i]))
                i += 1
        self.nodes = nodes

    def _close(self, states):
        todo, seen = list(states), set(states)
        while todo:
            k = todo.pop()
            if k < len(self.nodes) and self.nodes[k][0] in (self.STAR, self.ANY, self.OPT0):
                nxt = k + 2 if self.nodes[k][0] == self.OPT0 else k + 1
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        return seen

    def match(self, path):
        n, states = len(self.nodes), self._close({0})
        for c in path:
            step = set()
            for k in states:
                if k == n:
                    continue
                kind, arg = self.nodes[k]
                if kind == self.LIT:
                    if c == arg:
                        step.add(k + 1)
                elif kind == self.ONE:
                    if c != "/":
                        step.add(k + 1)
                elif kind == self.STAR:
                    if c != "/":
                        step.add(k)
                elif kind == self.ANY:
                    step.add(k)
                else:   # OPT0 / OPT1: any characters up to and including a '/'
                    base = k if kind == self.OPT0 else k - 1
                    step.add(base + 1)
                    if c == "/":
                        step.add(base + 2)
            if not step:
                return False
            states = self._close(step)
        return n in states


_GLOBS = {}


def glob_re(pattern):
    """git-style glob: '*' and '?' stay inside one path segment, '**' spans segments. Returns a Glob (match())."""
    g = _GLOBS.get(pattern)
    if g is None:
        if len(_GLOBS) > 4096:
            _GLOBS.clear()
        g = _GLOBS[pattern] = Glob(pattern)
    return g


def glob_problem(g):
    """Why check refuses this glob, or None."""
    if len(g) > GLOB_MAX_LEN:
        return "is longer than %d characters" % GLOB_MAX_LEN
    if g.count("*") > GLOB_MAX_STARS:
        return "has more than %d '*'" % GLOB_MAX_STARS
    return None


def short(text, n=40):
    return text if len(text) <= n else text[:n] + "..."


def entry_glob_problem(items):
    """The first covers / ignore glob check would refuse, as 'id: glob ...', or None."""
    for _, e in items:
        for key in ("covers", "ignore"):
            v = e.get(key)
            for g in v if isinstance(v, list) else ():
                if isinstance(g, str) and glob_problem(g):
                    return "%s: %s glob %r %s (run check)" % (e.get("id"), key, short(g), glob_problem(g))
    return None


def matches(path, patterns):
    return any(glob_re(p).match(path) for p in patterns)


# --- project layout -------------------------------------------------------------------------------------------

def git(root, *args):
    try:
        r = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def default_root():
    return git(os.getcwd(), "rev-parse", "--show-toplevel") or os.getcwd()


# What the skill places in the folder (SKILL.md "Folder layout"): any one of them in a root architecture/ means the
# folder is in the old place. NUMBERED_RE covers the fixed 01-04 diagrams.
ROOT_MARKERS = ("diagrams.yaml", PROGRESS_DIR, "README.md", "actors.md", "04-threats.md", "flows", "decisions",
                "domain", "drafts", "archive")
NUMBERED_RE = re.compile(r"^0[1-4]-[A-Za-z0-9._-]+\.(drawio\.svg|drawio|svg)$")


def root_marker(root):
    """The first thing the skill places in the folder that a root-level architecture/ holds, or None."""
    base = os.path.join(root, ROOT_DIR)
    if not os.path.isdir(base):
        return None
    for name in ROOT_MARKERS:
        if os.path.lexists(os.path.join(base, name)):
            return name
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return None
    return next((n for n in names if NUMBERED_RE.match(n)), None)


def misplaced(root):
    """How to move a root-level architecture/ folder to docs/architecture/, or None when there is none.
    The one rule for every script (progress scripts too): a root architecture/ that holds diagrams.yaml, progress/
    or any other file or folder the skill places there is an error; the folder lives in docs/architecture/."""
    found = root_marker(root)
    if found is None:
        return None
    if found == "diagrams.yaml":
        return ("%s/ at the repository root is not allowed; the folder lives in %s/ in every repository. Move it: "
                "mkdir -p docs && git mv %s %s, then fix the paths in %s/diagrams.yaml and the links that pointed "
                "into %s/ (README.md, CLAUDE.md or AGENTS.md, CI files)" % (ROOT_DIR, ARCH_DIR, ROOT_DIR, ARCH_DIR,
                                                                          ARCH_DIR, ROOT_DIR))
    what = found + ("/" if os.path.isdir(os.path.join(root, ROOT_DIR, found)) else "")
    return ("%s/%s at the repository root is not allowed; the folder lives in %s/ in every repository. Move it: "
            "mkdir -p docs && git mv %s %s, then fix the paths that pointed into %s/ (README.md, CLAUDE.md or "
            "AGENTS.md, CI files, links)" % (ROOT_DIR, what, ARCH_DIR, ROOT_DIR, ARCH_DIR, ROOT_DIR))


def safe_rel(path):
    """A relative path that stays inside the project, or None."""
    if not path or not SAFE_PATH.match(path) or path.startswith("/") or ".." in path.split("/"):
        return None
    return path


def entry_files(entry):
    f = entry.get("file")
    return f if isinstance(f, list) else [f]


MANIFEST_MAX = FILE_MAX   # diagrams.yaml larger than 1 MiB is refused


def load(root, adir):
    """(top, items) of <root>/<adir>/diagrams.yaml; raises OSError or ManifestError. Reads only a regular file
    (a symlink to a device or FIFO is refused without reading) of at most MANIFEST_MAX bytes."""
    try:
        data = read_file(os.path.join(root, adir, "diagrams.yaml"), MANIFEST_MAX)
    except FileRefused as e:
        raise ManifestError("diagrams.yaml %s" % e)
    try:
        return parse_manifest(data.decode("utf-8"))
    except UnicodeDecodeError as e:
        raise ManifestError("diagrams.yaml is not UTF-8 (%s)" % e)


# --- check ----------------------------------------------------------------------------------------------------

def drawio_problems(path):
    """Uncompressed, single-page draw.io content in a .drawio.svg or .drawio file."""
    try:
        root = ET.fromstring(read_file(path))
    except FileRefused as e:
        REFUSED[os.path.normpath(path)] = str(e)   # reported once, as an error, by cmd_check
        return []
    except (ET.ParseError, OSError) as e:
        return ["not well-formed XML (%s)" % e]
    if path.endswith(".svg"):
        content = root.get("content")
        if not content:
            return ["no embedded draw.io content (the svg root has no content attribute); save it from draw.io"]
        try:
            root = ET.fromstring(content)
        except ET.ParseError as e:
            return ["embedded draw.io content is not XML (%s)" % e]
    if root.tag != "mxfile":
        return ["embedded content is not an <mxfile>"]
    pages = root.findall("diagram")
    if len(pages) != 1:
        return ["has %d pages; one file holds one page (split the other views into their own files)" % len(pages)]
    if pages[0].find("mxGraphModel") is None or (pages[0].text or "").strip():
        return ["is compressed; save it uncompressed (draw.io: File > Properties > Compressed off, or CLI -u)"]
    return []


def walk_files(root, skip):
    out = []
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in (".git", "node_modules") and os.path.join(d, x) != skip]
        rel = os.path.relpath(d, root)
        out.extend(f if rel == "." else rel.replace(os.sep, "/") + "/" + f for f in files)
    return out


LINK_INLINE = re.compile(r"!?\[(?:[^\[\]]|\[[^\[\]]*\])*\]\(\s*(<[^>\n]*>|[^()\s]+(?:\([^()\s]*\)[^()\s]*)*)"
                         r"(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?\s*\)")
LINK_REF = re.compile(r"^ {0,3}\[[^\]]+\]:\s*(<[^>]*>|\S+)")
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def md_links(text):
    """(line number, target) of every inline link, image and reference definition outside code."""
    out, fence = [], None
    for n, line in enumerate(capped_lines(text), 1):
        f = FENCE.match(line)
        if fence:
            if f and f.group(1)[0] == fence[0] and len(f.group(1)) >= len(fence):
                fence = None
            continue
        if f:
            fence = f.group(1)
            continue
        plain = strip_code_spans(line)
        for m in LINK_INLINE.finditer(plain):
            out.append((n, m.group(1)))
        m = LINK_REF.match(plain)
        if m:
            out.append((n, m.group(1)))
    return out


def link_problems(root, adir):
    """Relative links in <adir>/**/*.md (drafts/ and archive/ excepted) whose target does not exist."""
    base = os.path.join(root, adir)
    problems = []
    for rel in sorted(walk_files(base, None)):
        if not rel.endswith(".md") or rel.split("/")[0] in SHORT_LIVED:
            continue
        p = os.path.join(base, rel)
        text = read_text(p)
        if text is None:
            continue
        for n, target in md_links(text):
            t = target[1:-1] if target.startswith("<") else target
            if not t or t.startswith("#") or SCHEME.match(t) or t.startswith("//"):
                continue
            t = urllib.parse.unquote(t.split("#", 1)[0].split("?", 1)[0])
            if not t:
                continue
            full = os.path.join(root, t.lstrip("/")) if t.startswith("/") else os.path.join(os.path.dirname(p), t)
            if not os.path.exists(full):
                shown = target if len(target) <= 120 else target[:117] + "..."
                problems.append("%s/%s line %d: broken link %s (no such file or folder)" % (adir, rel, n, shown))
    return problems



# --- human-facing documents -----------------------------------------------------------------------------------

BLUEPRINT_RE = re.compile(r"^flows/blueprint-[a-z0-9][a-z0-9-]*\.md$")
BLUEPRINT_MIN = {"small": 1, "full": 2}
BOXES = ("Frontstage", "Backstage", "Support")
ARROW = re.compile(r"^\s*[^\s%:][^:]*?(-->>|->>|--\)|-\)|--x|-x|-->|->)[+-]?[^:]*:")
STATUS = re.compile(r"\[(built|planned|unconfirmed|undecided|PR(?:[ #][^\]]*)?)\]")
HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.*)$")
PLACEHOLDER = re.compile(r"<(?!/?(?:br|p|b|i|em|strong|sub|sup|kbd|code|details|summary|div|span)\b)"
                         r"([A-Za-z][^<>\n:]*)>")
UNKNOWN_CELL = ("", "?", "-", "tbd", "todo")


def prose_lines(text, keep_code=False):
    """(line number, line) outside fenced code, with inline code removed unless keep_code."""
    out, fence = [], None
    for n, line in enumerate(capped_lines(text), 1):
        f = FENCE.match(line)
        if fence:
            if f and f.group(1)[0] == fence[0] and len(f.group(1)) >= len(fence):
                fence = None
            continue
        if f:
            fence = f.group(1)
            continue
        out.append((n, line if keep_code else strip_code_spans(line)))
    return out


def heading_text(raw):
    """A heading's text without the optional closing #s (string ops: the regex form is cubic on long runs)."""
    t = raw.rstrip()
    u = t.rstrip("#")
    if u != t and (not u or u[-1] in " \t"):
        t = u.rstrip()
    return t


def headings(text):
    return [heading_text(m.group(1)) for m in (HEADING.match(l) for _, l in prose_lines(text)) if m]


def has_heading(text, word):
    return any(re.search(r"\b%s\b" % word, h, re.I) for h in headings(text))


def section_tables(text, word, keep_code=False):
    """Table body rows (lists of cells) under the first heading naming `word`, up to the next heading of the
    same or a higher level."""
    rows, inside, level = [], False, 0
    for _, line in prose_lines(text, keep_code):
        m = re.match(r"^ {0,3}(#{1,6})\s+(.*)", line)
        if m:
            if inside and len(m.group(1)) <= level:
                break
            if not inside and re.search(r"\b%s\b" % word, m.group(2), re.I):
                inside, level = True, len(m.group(1))
            continue
        if inside and line.strip().startswith("|"):
            rows.append(split_row(line))
    return [r for r in rows[1:] if not all(re.match(r"^:?-+:?$", c) for c in r if c)] if rows else []


def split_row(line):
    cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip())]
    if cells and cells[0] == "":
        cells = cells[1:]
    if cells and cells[-1] == "":
        cells = cells[:-1]
    return cells


def placeholders(text):
    return [(n, m.group(0)) for n, l in prose_lines(text) for m in PLACEHOLDER.finditer(l)]


def mermaid_blocks(text):
    blocks, cur, fence = [], None, None
    for n, line in enumerate(capped_lines(text), 1):
        f = FENCE.match(line)
        if cur is None:
            if f and line.strip()[len(f.group(1)):].strip().lower() == "mermaid":
                cur, fence = [], f.group(1)
        elif f and f.group(1)[0] == fence[0] and len(f.group(1)) >= len(fence) and not line.strip()[len(f.group(1)):]:
            blocks.append(cur)
            cur = None
        else:
            cur.append((n, line))
    return blocks


STEP_ID = re.compile(r"^J[1-9]\d{0,2}\.S[1-9]\d{0,3}$")
OPEN_LABEL = re.compile(r"^\[([^\[\]\s]{1,40})\]")
ANY_STEP_ID = re.compile(r"\[(J[1-9]\d{0,2}\.S[1-9]\d{0,3})\]")


def blueprint_step_ids(text):
    """Step ids of one blueprint: ([(line, id)], [(line, problem)]). An id opens the message text of a Mermaid
    message, e.g. `Dev->>App: [J1.S3] asks for a deploy [built]`. A bracket label that opens the message, is not a
    status and holds a digit is a malformed id; an id later in the text is misplaced."""
    ids, bad = [], []
    for block in mermaid_blocks(text):
        if not any(l.strip() == "sequenceDiagram" for _, l in block):
            continue
        for n, l in block:
            if l.strip().startswith("%%"):
                continue
            m = ARROW.match(l)
            if not m:
                continue
            msg = l[m.end():].strip()
            lab = OPEN_LABEL.match(msg)
            rest = msg
            if lab and not STATUS.fullmatch(lab.group(0)):
                tok = lab.group(1)
                if STEP_ID.match(tok):
                    ids.append((n, tok))
                    rest = msg[lab.end():]
                elif re.search(r"\d", tok):
                    bad.append((n, "malformed step id [%s] (write J<journey>.S<step>, e.g. [J1.S3])" % tok))
            for x in ANY_STEP_ID.finditer(rest):
                bad.append((n, "step id [%s] must open the message text (Actor->>Actor: [%s] ...)" % (
                    x.group(1), x.group(1))))
    return ids, bad


def progress_step_ids(base):
    """(ids, error) of <base>/progress/progress.yaml: ids is None when the file does not exist."""
    path = os.path.join(base, PROGRESS_DIR, "progress.yaml")
    if not os.path.lexists(path):
        return None, None
    try:
        doc = parse_structured(path, read_file(path, FILE_MAX))
    except FileRefused as e:
        return [], "%s" % e
    except (OSError, UnicodeDecodeError, ValueError) as e:
        return [], "cannot be read (%s); run scripts/progress_check.py" % e
    doc = doc[0] if doc else None
    out = []
    for j in (doc.get("journeys") if isinstance(doc, dict) else None) or []:
        for s in (j.get("steps") if isinstance(j, dict) else None) or []:
            if isinstance(s, dict) and isinstance(s.get("id"), str):
                out.append(s["id"])
    return out, None


def step_id_problems(base, adir):
    """(errors, warnings) for step ids across flows/blueprint-*.md, and against progress/progress.yaml."""
    errors, warnings, where = [], [], {}
    flows = os.path.join(base, "flows")
    names = sorted(f for f in os.listdir(flows) if BLUEPRINT_RE.match("flows/" + f)) if os.path.isdir(flows) else []
    for f in names:
        rel = "%s/flows/%s" % (adir, f)
        text = read_text(os.path.join(flows, f))
        if text is None:
            continue
        ids, bad = blueprint_step_ids(text)
        errors.extend("%s line %d: %s" % (rel, n, why) for n, why in bad)
        for n, sid in ids:
            if sid in where:
                errors.append("%s line %d: duplicate step id %s (also %s)" % (rel, n, sid, where[sid]))
            else:
                where[sid] = "%s line %d" % (rel, n)
    tracked, problem = progress_step_ids(base)
    prel = "%s/%s/progress.yaml" % (adir, PROGRESS_DIR)
    if problem:
        errors.append("%s %s" % (prel, problem))
    elif tracked is not None:
        for sid in sorted(set(tracked)):
            if sid not in where:
                errors.append("%s: progress step %s is in no blueprint (put [%s] at the start of its message in "
                              "flows/blueprint-<loop>.md)" % (prel, sid, sid))
        for sid in sorted(set(where) - set(tracked)):
            warnings.append("%s: step id %s is not tracked in %s (add the step, or drop the id)" % (
                where[sid], sid, prel))
    return errors, warnings


def blueprint_problems(path, rel):
    """(errors, warnings) for one service blueprint file."""
    text = read_text(path)
    if text is None:
        return [], []
    blocks = [b for b in mermaid_blocks(text) if any(l.strip() == "sequenceDiagram" for _, l in b)]
    if not blocks:
        return ["%s: a blueprint is a ```mermaid sequenceDiagram block" % rel], []
    errors, warnings = [], []
    lines = [x for b in blocks for x in b]
    for name in BOXES:
        if not any(re.match(r"^\s*box\b.*\b%s\b" % name, l, re.I) for _, l in lines):
            errors.append("%s: missing `box ... %s` group (blueprint rows: Frontstage, Backstage, Support)" % (rel, name))
    for n, l in lines:
        if l.strip().startswith("%%"):
            continue
        if ARROW.match(l) and not STATUS.search(l):
            warnings.append("%s line %d: step has no status [built], [PR ...], [planned], [unconfirmed] or [undecided]"
                            % (rel, n))
    return errors, warnings


FURNITURE_ROLES = ("legend", "title", "subtitle", "note")
LEGEND_TITLES = ("legend", "\u0e04\u0e33\u0e2d\u0e18\u0e34\u0e1a\u0e32\u0e22\u0e2a\u0e35")  # Legend / Thai "colour key"


def _style_role(style):
    m = re.search(r"(?:^|;)opstaRole=([^;]*)", style or "")
    return m.group(1).strip().lower() if m else ""


def _geometry(cell):
    g = cell.find("mxGeometry")
    try:
        return tuple(float(g.get(k, "0")) for k in ("x", "y", "width", "height")) if g is not None else None
    except ValueError:
        return None


def _inside(inner, outer):
    if not inner or not outer:
        return False
    x, y, w, h = inner
    ox, oy, ow, oh = outer
    return x >= ox and y >= oy and x + w <= ox + ow and y + h <= oy + oh


BR_TAG = re.compile(r"br\s*/?$", re.I)


def label_lines(value):
    """A draw.io label (HTML) as plain text lines: <br>, <div>, <p> (open or close) end a line, every other
    tag is removed, entities are decoded. One pass with str.find, linear in the label length: a regex such as
    <[^>]+> rescans to the end from every unclosed '<' and is quadratic."""
    import html
    s, out, pos, n = value or "", [], 0, len(value or "")
    while pos < n:
        a = s.find("<", pos)
        if a < 0:
            break
        b = s.find(">", a + 1)
        if b < 0:
            break                                  # an unclosed '<' is text, as before
        if b == a + 1:
            out.append(s[pos:b + 1])               # "<>" is text
            pos = b + 1
            continue
        out.append(s[pos:a])
        head = s[a + 1:min(b, a + 17)]
        name = head.lower().lstrip("/")
        if (b - a - 1 <= 16 and BR_TAG.match(head)) or name.startswith(("div", "p")):
            out.append("\n")
        pos = b + 1
    out.append(s[pos:])
    return [html.unescape(x) for x in "".join(out).split("\n")]


def _first_line(value):
    first = [x.strip() for x in label_lines(value) if x.strip()]
    return first[0] if first else ""


def drawio_labels(path):
    """First line of every vertex label in a draw.io picture. Page furniture is excepted: free text, edge
    labels, cells the drawing kit marks opstaRole=legend/title/subtitle/note, and a legend frame (older
    files: a frame labelled Legend or its Thai title) with every cell inside it or parented to it."""
    try:
        root = read_xml(path)
    except (ET.ParseError, OSError, FileRefused):
        return []
    edges = {c.get("id") for c in root.iter("mxCell") if c.get("edge") == "1"}
    vertices = []
    for holder in root.iter():
        if holder.tag == "mxCell":
            cell, value, cid = holder, holder.get("value"), holder.get("id")
        elif holder.tag in ("object", "UserObject"):
            cell, value, cid = holder.find("mxCell"), holder.get("label"), holder.get("id")
        else:
            continue
        if cell is None or cell.get("vertex") != "1" or cell.get("parent") in edges:
            continue
        vertices.append((cid, cell, cell.get("style") or "", _first_line(value)))
    # a legend frame: the kit's marked zone, or (older or hand-drawn files) any cell titled Legend
    legends = {}
    for cid, cell, style, first in vertices:
        if len(legends) >= LEGEND_FRAMES_MAX:
            break
        if (_style_role(style) == "legend" and "kind=zone" in style) or first.rstrip(":").lower() in LEGEND_TITLES:
            legends[cid] = _geometry(cell)
    labels, seen = [], set()
    for cid, cell, style, first in vertices:
        if "edgeLabel" in style or style.startswith("text;") or _style_role(style) in FURNITURE_ROLES:
            continue
        if cid in legends or cell.get("parent") in legends or any(
                _inside(_geometry(cell), g) for g in legends.values()):
            continue
        if first and first not in seen:
            seen.add(first)
            labels.append(first)
    return labels


def norm(s):
    s = re.sub(r"\[([^\[\]]*)\]\([^()]*\)", r"\1", s[:LINE_MAX])
    return re.sub(r"\s+", " ", s.replace("`", "").replace("*", "")).strip().lower()


def artefact_rows(text):
    """Rows of every table whose header names `created by` and `how they learn`."""
    rows, header = [], None
    for _, line in prose_lines(text, keep_code=True) + [(0, "")]:
        if line.strip().startswith("|"):
            cells = split_row(line)
            if header is None:
                header = cells
            elif not all(re.match(r"^:?-+:?$", c) for c in cells if c):
                h = " ".join(header).lower()
                if "created by" in h and "how they learn" in h:
                    rows.append(cells + [""] * (len(header) - len(cells)))
        else:
            header = None
    return rows


def human_doc_problems(base, adir, profile, ids):
    errors, warnings = [], []
    readme = read_text(os.path.join(base, "README.md"))
    if readme is None:
        if os.path.normpath(os.path.join(base, "README.md")) not in REFUSED:
            errors.append("missing %s/README.md (brief, actors, glossary, links to every diagram)" % adir)
        readme = ""
    else:
        need = ["Brief", "Actors"] + ([] if os.path.isfile(os.path.join(base, "glossary.md")) else ["Glossary"])
        if profile == "full":
            need += ["Scope", "Quality scenarios"]
        for word in need:
            if not has_heading(readme, word.split()[0] if word != "Quality scenarios" else r"Quality\s+scenarios"):
                errors.append("%s/README.md: no heading naming %s" % (adir, word))
        if profile == "full" and has_heading(readme, r"Quality\s+scenarios"):
            k = len(section_tables(readme, r"Quality\s+scenarios"))
            if not 3 <= k <= 5:
                warnings.append("%s/README.md: Quality scenarios has %d rows; write 3-5 measurable ones (a human "
                                "gives the numbers)" % (adir, k))
    if profile in BLUEPRINT_MIN:
        bps = sorted({f for e in ids.values() if e.get("required") is True for f in entry_files(e)
                      if isinstance(f, str) and BLUEPRINT_RE.match(f)})
        if len(bps) < BLUEPRINT_MIN[profile]:
            errors.append("%s profile needs at least %d service blueprint(s): required entries with a file "
                          "flows/blueprint-<loop>.md (found %d)%s" % (
                              profile, BLUEPRINT_MIN[profile], len(bps),
                              "; full: first-time setup and everyday change, rollback when there is one"
                              if profile == "full" else "; small: the everyday change loop"))
        for f in bps:
            e2, w2 = blueprint_problems(os.path.join(base, f), "%s/%s" % (adir, f))
            errors.extend(e2)
            warnings.extend(w2)
    actors = os.path.join(base, "actors.md")
    atext = read_text(actors)
    if profile == "full" and atext is None:
        errors.append("missing %s/actors.md (full profile): the artefact table artefact | created by | when | how "
                      "they learn what to put in it, one row for every box in 02-containers" % adir)
    if atext is not None:
        rows = artefact_rows(atext)
        if not rows and profile == "full":
            errors.append("%s/actors.md: no artefact table (header: artefact | created by | when | how they learn "
                          "what to put in it)" % adir)
        for r in rows:
            blank = [i for i, c in enumerate(r[1:4], 1) if norm(c) in UNKNOWN_CELL]
            if blank:
                warnings.append("%s/actors.md: %s has no answer in %d of created by / when / how they learn; ask "
                                "a human" % (adir, r[0] or "a row", len(blank)))
        if profile == "full":
            firsts = [norm(r[0]) for r in rows]
            c = ids.get("containers")
            pics = [f for f in entry_files(c) if isinstance(f, str) and (f.endswith(".drawio.svg") or
                                                                       f.endswith(".drawio"))] if c else []
            for f in pics:
                for label in drawio_labels(os.path.join(base, f)):
                    if not any(norm(label) == x or norm(label) in x for x in firsts):
                        warnings.append("%s/actors.md: no artefact row for %r (a box in %s); who creates it, when, "
                                        "and how do they learn what to put in it?" % (adir, label, f))
    for rel in ["README.md", "actors.md", "glossary.md"] + sorted(
            f for e in ids.values() for f in entry_files(e) if isinstance(f, str) and BLUEPRINT_RE.match(f)):
        t = read_text(os.path.join(base, rel))
        for n, ph in placeholders(t or ""):
            warnings.append("%s/%s line %d: template placeholder %s still to fill" % (adir, rel, n, ph))
    return errors, warnings


# --- code-like ids ----------------------------------------------------------------------------------------------

CODE = re.compile(r"(?<![A-Za-z0-9_\-/.#])([A-Z]{1,3}-?\d{1,4})(?![A-Za-z0-9_\-])")
CODE_RANGE = re.compile(r"\b([A-Z]{1,3}-?)(\d{1,4})\s*(?:-|\u2013|\.\.|to|\u0e16\u0e36\u0e07)\s*\1?(\d{1,4})\b")
# well-known technical names that look like codes; they are not project codes
KNOWN_TERMS = {"S3", "EC2", "MD5", "SHA1", "SHA256", "SHA512", "SHA-1", "SHA-256", "SHA-512", "UTF-8", "UTF8",
               "UTF-16", "AES256", "AES-256", "HTTP2", "H2", "P2P", "X509", "IPV4", "IPV6", "TLS1", "OAUTH2"}
STATUS_ANY = re.compile(r"\[(?:built|planned|unconfirmed|undecided|PR(?:[ #][^\]]*)?)\]")


def code_text(line):
    """A prose line without link targets, HTML comments and status labels (inline code is already gone)."""
    line = re.sub(r"\]\([^()]*\)", "]", line[:LINE_MAX])
    line = strip_html_comments(line)
    return STATUS_ANY.sub("", line)


def codes_in(text):
    return [m.group(1) for m in CODE.finditer(text) if m.group(1) not in KNOWN_TERMS]


def defined_in_cell(cell):
    """Codes a table's first cell names, ranges expanded (T1 to T5, D-228 - D-241, and the Thai word for 'to')."""
    cell = re.sub(r"`", "", cell)
    out = set(codes_in(cell))
    for m in CODE_RANGE.finditer(cell):
        pre, a, b = m.group(1), int(m.group(2)), int(m.group(3))
        if a < b <= a + 500:
            width = len(m.group(2)) if m.group(2).startswith("0") else 0
            out.update("%s%0*d" % (pre, width, k) for k in range(a, b + 1))
    return out


def table_firsts(text):
    """Codes named by the first cell of every table body row in a Markdown text (inline code kept)."""
    out, header = set(), False
    for _, line in prose_lines(text, keep_code=True):
        if not line.strip().startswith("|"):
            header = False
            continue
        cells = split_row(line)
        if not header:
            header = True      # the header row names columns, not codes
            continue
        if cells and not all(re.match(r"^:?-+:?$", c) for c in cells if c):
            out |= defined_in_cell(cells[0])
    return out


def drawio_texts(path):
    """Every label text (all lines, tags removed) of a draw.io picture."""
    try:
        root = read_xml(path)
    except (ET.ParseError, OSError, FileRefused):
        return []
    out = []
    for el in root.iter():
        v = el.get("value") if el.tag == "mxCell" else el.get("label") if el.tag in ("object", "UserObject") else None
        if v:
            out.append("\n".join(label_lines(v)))
    return out


def code_warnings(base, adir):
    """One warning per (file, code) for code-like ids with no definition row anywhere they may be defined."""
    files = sorted(f for f in walk_files(base, None) if f.split("/")[0] not in SHORT_LIVED + (PROGRESS_DIR,)
                   and (f.endswith(".md") or f.endswith(".drawio.svg") or f.endswith(".drawio")))
    glossary = set()
    readme = read_text(os.path.join(base, "README.md")) or ""
    for r in section_tables(readme, "Glossary", keep_code=True):
        if r:
            glossary |= defined_in_cell(r[0])
    for f in files:
        if f == "glossary.md" or (f.startswith("decisions/") and f.endswith(".md")):
            glossary |= table_firsts(read_text(os.path.join(base, f)) or "")
    warnings = []
    for f in files:
        p = os.path.join(base, f)
        if f.endswith(".md"):
            text = read_text(p) or ""
            local = table_firsts(text)
            found = [(n, c) for n, l in prose_lines(text) for c in codes_in(code_text(l))]
        else:
            local = set()
            found = [(0, c) for t in drawio_texts(p) for c in codes_in(t)]
        seen = set()
        for n, c in found:
            if c in seen or c in glossary or c in local:
                continue
            seen.add(c)
            where = "%s/%s line %d" % (adir, f, n) if n else "%s/%s (diagram label)" % (adir, f)
            warnings.append("%s: code %s has no definition; explain it in plain words and add a glossary row "
                            "(or a definition table in the file) whose first cell names it" % (where, c))
    return warnings


def cmd_check(root, adir):
    errors, warnings = [], []
    base = os.path.join(root, adir)
    REFUSED.clear()
    moved = misplaced(root)
    try:
        top, items = load(root, adir)
    except FileNotFoundError:
        print("ERROR %s" % moved if moved else "ERROR %s/diagrams.yaml not found" % adir)
        print("check: 1 errors, 0 warnings")
        return 1
    except ManifestError as e:
        print("ERROR %s/diagrams.yaml %s" % (adir, e))
        print("check: 1 errors, 0 warnings")
        return 1

    ids, today = {}, datetime.date.today().isoformat()
    if moved:
        errors.append(moved)
    for k, (n, _) in sorted(top.items()):
        if k not in TOP_KEYS:
            errors.append("diagrams.yaml line %d: unknown top-level key %s (allowed: %s)" % (n, k, ", ".join(TOP_KEYS)))
    profile = top.get("profile", (0, None))[1]
    if "profile" not in top:
        errors.append("diagrams.yaml: missing profile: small (one deployable unit; 01-system-context also shows the "
                      "containers) or full")
        profile = None
    elif profile not in PROFILES:
        errors.append("diagrams.yaml line %d: profile must be small or full" % top["profile"][0])
        profile = None
    language = DEFAULT_LANGUAGE + " (default)"
    if "language" in top:
        ln, lang = top["language"]
        if not isinstance(lang, str) or not LANGUAGE_RE.match(lang):
            errors.append("diagrams.yaml line %d: language must be a language tag such as en, th, ja or pt-BR "
                          "(got %r)" % (ln, lang))
            language = None
        else:
            language = lang
    for n, e in items:
        where = "diagrams.yaml line %d" % n
        for k in REQUIRED_KEYS:
            if k not in e:
                errors.append("%s: missing %s" % (where, k))
        for k in e:
            if k not in KEYS:
                errors.append("%s: unknown key %s (allowed: %s)" % (where, k, ", ".join(KEYS)))
        did = e.get("id")
        if not isinstance(did, str) or not ID_RE.match(did):
            errors.append("%s: id must be lowercase letters, digits and dashes" % where)
        elif did in ids:
            errors.append("%s: duplicate id %s" % (where, did))
        else:
            ids[did] = e
        if "required" in e and not isinstance(e["required"], bool):
            errors.append("%s: required must be true or false" % where)
        if "question" in e and (not isinstance(e["question"], str) or not e["question"].strip()):
            errors.append("%s: question must name what the diagram answers" % where)
        r = e.get("readers")
        if "readers" in e and (not isinstance(r, list) or not r or any(x not in READERS for x in r)):
            errors.append("%s: readers must be a non-empty list of %s" % (where, ", ".join(READERS)))
        c = e.get("confirmed")
        if "confirmed" in e:
            if not isinstance(c, str) or not DATE_RE.match(c):
                errors.append("%s: confirmed must be a date YYYY-MM-DD" % where)
            else:
                try:
                    datetime.date.fromisoformat(c)
                    if c > today:
                        errors.append("%s: confirmed %s is in the future" % (where, c))
                except ValueError:
                    errors.append("%s: confirmed %s is not a real date" % (where, c))
        files = entry_files(e) if "file" in e else []
        if not files or any(not isinstance(f, str) for f in files):
            if "file" in e:
                errors.append("%s: file must be a path or a list of paths" % where)
            files = []
        for f in files:
            if not safe_rel(f):
                errors.append("%s: file %r must be a plain path inside %s/" % (where, f, adir))
                continue
            if f.split("/")[0] == PROGRESS_DIR:
                errors.append("%s: %s is in %s/, which holds the progress module, not diagrams" % (
                    where, f, PROGRESS_DIR))
            if f.split("/")[0] in SHORT_LIVED:
                errors.append("%s: %s is in %s/, which holds short-lived diagrams; move it out to list it" % (
                    where, f, f.split("/")[0]))
            p = os.path.join(base, f)
            if not os.path.isfile(p):
                if os.path.lexists(p):
                    REFUSED[os.path.normpath(p)] = "is not a regular file"   # reported once, below
                else:
                    errors.append("%s: file %s/%s does not exist" % (where, adir, f))
            elif f.endswith(".drawio.svg") or f.endswith(".drawio"):
                errors.extend("%s/%s %s" % (adir, f, x) for x in drawio_problems(p))
        cov = e.get("covers")
        if "covers" in e:
            if not isinstance(cov, list) or not cov or any(not isinstance(x, str) or not x for x in cov):
                errors.append("%s: covers must be a non-empty list of globs" % where)
            elif any(x.startswith("/") or ".." in x.split("/") for x in cov):
                errors.append("%s: covers globs are relative to the project root, without '..'" % where)
            else:
                errors.extend("%s: covers glob %r %s" % (where, short(x), glob_problem(x))
                              for x in cov if glob_problem(x))
        ign = e.get("ignore")
        if "ignore" in e:
            if not isinstance(ign, list) or not ign or any(not isinstance(x, str) or not x for x in ign):
                errors.append("%s: ignore must be a non-empty list of globs" % where)
            elif any(x.startswith("/") or ".." in x.split("/") for x in ign):
                errors.append("%s: ignore globs are relative to the project root, without '..'" % where)
            else:
                errors.extend("%s: ignore glob %r %s" % (where, short(x), glob_problem(x))
                              for x in ign if glob_problem(x))
        keys = e.get("ignore_keys")
        if "ignore_keys" in e:
            if not isinstance(keys, list) or not keys or any(not isinstance(x, str) or not KEY_PATH_RE.match(x)
                                                           for x in keys):
                errors.append("%s: ignore_keys must be a non-empty list of dotted key paths such as "
                              "services.*.memory" % where)

    # Required set: fixed names 01-04 at the top of the folder, one flow, decisions/.
    def top(eid, stem):
        e = ids.get(eid)
        if not e:
            return None
        if e.get("required") is not True:
            errors.append("%s must have required: true" % eid)
        names = [f for f in entry_files(e) if isinstance(f, str)]
        if not any("/" not in f and f.startswith(stem + ".") for f in names):
            errors.append("%s: its file must be %s.<format> at the top of %s/ (fixed number)" % (eid, stem, adir))
        return names

    need = [("system-context", "01-system-context"), ("deployment", "03-deployment"),
            ("threat-model", "04-threat-model")] if profile else []
    if profile == "full":
        need.insert(1, ("containers", "02-containers"))
    for eid, stem in need:
        if eid not in ids:
            errors.append("missing required diagram id %s (%s profile)" % (eid, profile))
        else:
            names = top(eid, stem)
            if eid == "threat-model" and names is not None and "04-threats.md" not in names:
                errors.append("threat-model: file must list 04-threats.md next to the picture")
    if profile == "small" and "containers" in ids:
        errors.append("small profile has no containers diagram; 01-system-context shows them")
    flows = [i for i, e in ids.items() if e.get("required") is True
             and any(isinstance(f, str) and f.startswith("flows/") for f in entry_files(e))]
    if not flows:
        errors.append("missing a required flow: at least one entry with a file under flows/ and required: true")
    dec = os.path.join(base, "decisions")
    if not os.path.isdir(dec) or not any(not f.startswith(".") for f in os.listdir(dec)):
        errors.append("missing %s/decisions/ with at least one decision file" % adir)

    e2, w2 = human_doc_problems(base, adir, profile, ids)
    errors.extend(e2)
    warnings.extend(w2)
    e2, w2 = step_id_problems(base, adir)
    errors.extend(e2)
    warnings.extend(w2)

    errors.extend(link_problems(root, adir))
    warnings.extend(code_warnings(base, adir))

    # covers that match nothing yet: a warning (new projects declare paths before the code exists).
    all_files = walk_files(root, base)
    for did, e in ids.items():
        cov = e.get("covers")
        if isinstance(cov, list):
            for g in cov:
                if isinstance(g, str) and g and not any(glob_re(g).match(f) for f in all_files):
                    warnings.append("%s: covers %s matches no file yet" % (did, short(g)))
        warnings.extend(ignore_key_warnings(root, did, e, all_files))

    # files the check refused to read (not a regular file, or larger than its cap, see limit_for): an error for the README,
    # actors.md and every file diagrams.yaml lists, a warning (skipped) for any other file.
    required = {os.path.normpath(os.path.join(base, x)) for x in ("README.md", "actors.md")}
    required |= {os.path.normpath(os.path.join(base, f)) for e in ids.values() for f in entry_files(e)
                 if isinstance(f, str) and safe_rel(f)}
    for path, why in sorted(REFUSED.items()):
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        if path in required:
            errors.append("%s %s; refused, not read" % (rel, why))
        else:
            warnings.append("%s %s; skipped, not checked" % (rel, why))

    if profile:
        print("profile: %s" % profile + (" (01-system-context also shows the containers)" if profile == "small" else ""))
    if language:
        print("language: %s" % language)
    for x in errors:
        print("ERROR " + x)
    for x in warnings:
        print("WARN  " + x)
    print("check: %d errors, %d warnings" % (len(errors), len(warnings)))
    return 1 if errors else 0


# --- staleness ------------------------------------------------------------------------------------------------

def history_problem(root):
    if git(root, "rev-parse", "--is-inside-work-tree") != "true":
        return "not inside a git work tree; staleness needs the git history"
    if git(root, "rev-parse", "--is-shallow-repository") != "false":
        return "shallow clone; staleness needs the full git history (checkout with fetch-depth: 0)"
    if git(root, "rev-parse", "--verify", "-q", "HEAD") is None:
        return "no commits yet"
    return None


def last_commit(root, pathspecs, rev=None):
    """(unix time, committer date YYYY-MM-DD) of the newest commit touching the pathspecs, or None."""
    args = ["log", "-1", "--format=%ct %cs"] + ([rev] if rev else []) + ["--"] + pathspecs
    out = git(root, *args)
    if not out:
        return None
    ts, day = out.split()
    return int(ts), day


def cover_specs(e):
    return [":(glob)" + g for g in e["covers"]]


def file_specs(adir, e):
    return [":(literal)" + adir + "/" + f for f in entry_files(e)]


def work_tree_changes(root):
    """Paths (relative to root) that differ from HEAD, staged or not, plus untracked files."""
    out = set()
    for args in (("diff", "--name-only", "-z", "--relative", "HEAD", "--"), ("ls-files", "-z", "-o", "--exclude-standard")):
        try:
            r = subprocess.run(["git", "-C", root] + list(args), capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0:
            out.update(p for p in r.stdout.decode("utf-8", "replace").split("\0") if p)
    return out


def confirmed_lines(root, adir, items):
    """Line number of each item's `confirmed:` key in diagrams.yaml, in item order (None when absent)."""
    try:
        lines = read_file(os.path.join(root, adir, "diagrams.yaml"), MANIFEST_MAX).decode("utf-8").splitlines()
    except (OSError, FileRefused, UnicodeDecodeError):
        return [None] * len(items)
    starts = [n for n, _ in items] + [len(lines) + 1]
    out = []
    for k in range(len(items)):
        hit = None
        for n in range(starts[k], starts[k + 1]):
            body = lines[n - 1].strip()
            if body.startswith("- "):
                body = body[2:]
            if body.startswith("confirmed:"):
                hit = n
        out.append(hit)
    return out


def confirm_time(root, adir, line, now=None):
    """Committer time of the commit that last changed that line; `now` for an uncommitted line, else None."""
    if not line:
        return None
    out = git(root, "blame", "--porcelain", "-L", "%d,%d" % (line, line), "--", adir + "/diagrams.yaml")
    if not out:
        return now
    sha = out.split(None, 1)[0]
    if set(sha) == {"0"}:
        return now
    m = re.search(r"^committer-time (\d+)$", out, re.M)
    return int(m.group(1)) if m else None


# --- ignore rules ---------------------------------------------------------------------------------------------

class YAMLUnsupported(Exception):
    pass


def _yaml_strip(s):
    """Drop a ' #' comment outside quotes."""
    q = None
    for i, c in enumerate(s):
        if q:
            if c == q:
                q = None
        elif c in "\"'" and (i == 0 or s[i - 1] in " \t[{,:-"):
            q = c
        elif c == "#" and (i == 0 or s[i - 1] in " \t"):
            return s[:i].rstrip()
    return s.rstrip()


def _yaml_scalar(s, n):
    s = s.strip()
    if not s:
        return None
    if s[0] in "&*!" or s.startswith("<<"):
        raise YAMLUnsupported("line %d: anchors, aliases and tags are outside the subset" % n)
    if s[0] == '"':
        if len(s) < 2 or s[-1] != '"':
            raise YAMLUnsupported("line %d: multi-line double-quoted string" % n)
        return re.sub(r"\\(.)", r"\1", s[1:-1])
    if s[0] == "'":
        if len(s) < 2 or s[-1] != "'":
            raise YAMLUnsupported("line %d: multi-line single-quoted string" % n)
        return s[1:-1].replace("''", "'")
    if s in ("~", "null", "Null", "NULL"):
        return None
    return s


def _yaml_flow(s, n):
    """One-line flow collection [..] or {..} of scalars and nested flow collections."""
    pos = [0]

    def ws():
        while pos[0] < len(s) and s[pos[0]] in " \t":
            pos[0] += 1

    def atom(stop):
        ws()
        if pos[0] < len(s) and s[pos[0]] in "[{":
            return coll()
        start = pos[0]
        q = None
        while pos[0] < len(s):
            c = s[pos[0]]
            if q:
                if c == q:
                    q = None
            elif c in "\"'":
                q = c
            elif c in stop:
                break
            pos[0] += 1
        return _yaml_scalar(s[start:pos[0]], n)

    def coll():
        open_c = s[pos[0]]
        close = "]" if open_c == "[" else "}"
        pos[0] += 1
        out = [] if open_c == "[" else {}
        while True:
            ws()
            if pos[0] >= len(s):
                raise YAMLUnsupported("line %d: flow collection does not close on its line" % n)
            if s[pos[0]] == close:
                pos[0] += 1
                return out
            if open_c == "[":
                out.append(atom(",]"))
            else:
                k = atom(":,}")
                ws()
                v = None
                if pos[0] < len(s) and s[pos[0]] == ":":
                    pos[0] += 1
                    v = atom(",}")
                out[str(k)] = v
            ws()
            if pos[0] < len(s) and s[pos[0]] == ",":
                pos[0] += 1

    ws()
    v = coll()
    ws()
    if pos[0] != len(s):
        raise YAMLUnsupported("line %d: text after a flow collection" % n)
    return v


def _yaml_key(text):
    """(key, rest) when the line is 'key: value' or 'key:', else None."""
    if text[0] in "\"'":
        q = text[0]
        end = text.find(q, 1)
        if end > 0 and text[end + 1:end + 2] == ":" and (len(text) == end + 2 or text[end + 2] in " \t"):
            return text[1:end], text[end + 2:].strip()
        return None
    if text.startswith("? "):
        raise YAMLUnsupported("complex keys (?) are outside the subset")
    i = text.find(": ")
    if i < 0 and text.endswith(":"):
        i = len(text) - 1
    if i <= 0 or text[0] in "[{":
        return None
    return text[:i].rstrip(), text[i + 1:].strip()


def parse_yaml_subset(text):
    """A list of documents parsed from the YAML subset described in the header; raises YAMLUnsupported."""
    raw = text.splitlines()
    docs, cur = [], []
    for n, line in enumerate(raw, 1):
        if line.startswith("---") and (len(line) == 3 or line[3] in " \t"):
            docs.append(cur)
            cur = []
            rest = line[3:].strip()
            if rest and not rest.startswith("#"):
                raise YAMLUnsupported("line %d: content on the --- line" % n)
            continue
        if line.rstrip() == "..." or line.startswith("%"):
            continue
        cur.append((n, line))
    docs.append(cur)
    out = []
    for d in docs:
        if any(l.strip() and not l.lstrip().startswith("#") for _, l in d):
            out.append(_yaml_doc(d))
    return out


def _yaml_doc(numbered):
    lines = []   # [n, indent, text] for content lines; raw lines kept for block scalars
    raws = numbered
    for idx, (n, line) in enumerate(raws):
        body = line.lstrip(" ")
        if not body.strip() or body.startswith("#"):
            continue
        if body.startswith("\t"):
            raise YAMLUnsupported("line %d: tab indentation" % n)
        lines.append([n, len(line) - len(body), body, idx])
    pos = [0]

    def block_scalar(indent, style, raw_idx):
        parts, k = [], raw_idx + 1
        while k < len(raws):
            l = raws[k][1]
            if l.strip() and len(l) - len(l.lstrip(" ")) <= indent:
                break
            parts.append(l.rstrip())
            k += 1
        while pos[0] < len(lines) and lines[pos[0]][3] < k:
            pos[0] += 1
        cut = min([len(p) - len(p.lstrip(" ")) for p in parts if p.strip()] or [0])
        if style.startswith(">"):
            return " ".join(p.strip() for p in parts if p.strip())
        return "\n".join(p[cut:] for p in parts).strip("\n")

    def value(rest, indent, n, raw_idx):
        rest = _yaml_strip(rest)
        if not rest:
            if pos[0] < len(lines) and (lines[pos[0]][1] > indent or
                                        (lines[pos[0]][1] == indent and lines[pos[0]][2].startswith("-")
                                         and lines[pos[0]][2][1:2] in ("", " "))):
                return node(lines[pos[0]][1])
            return None
        if rest[0] in "|>":
            return block_scalar(indent, rest, raw_idx)
        if rest[0] in "[{":
            return _yaml_flow(rest, n)
        v = _yaml_scalar(rest, n)
        if pos[0] < len(lines) and lines[pos[0]][1] > indent:
            raise YAMLUnsupported("line %d: multi-line plain scalar" % lines[pos[0]][0])
        return v

    def node(indent):
        n, ind, text, raw_idx = lines[pos[0]]
        if text == "-" or text.startswith("- "):
            seq = []
            while pos[0] < len(lines) and lines[pos[0]][1] == indent and \
                    (lines[pos[0]][2] == "-" or lines[pos[0]][2].startswith("- ")):
                n, ind, text, raw_idx = lines[pos[0]]
                rest = text[1:].lstrip(" ")
                if not rest or rest.startswith("#"):
                    pos[0] += 1
                    seq.append(value("", indent, n, raw_idx))
                    continue
                col = indent + (len(text) - len(rest))
                if _yaml_key(_yaml_strip(rest)) or rest.startswith("- ") or rest == "-":
                    lines[pos[0]] = [n, col, rest, raw_idx]
                    seq.append(node(col))
                else:
                    pos[0] += 1
                    seq.append(value(rest, indent, n, raw_idx))
            return seq
        mp = {}
        while pos[0] < len(lines) and lines[pos[0]][1] == indent:
            n, ind, text, raw_idx = lines[pos[0]]
            if text.startswith("- ") or text == "-":
                break
            kv = _yaml_key(_yaml_strip(text))
            if kv is None:
                if text[0] in "[{" and not mp:
                    pos[0] += 1
                    return _yaml_flow(_yaml_strip(text), n)
                if not mp:
                    pos[0] += 1
                    v = _yaml_scalar(_yaml_strip(text), n)
                    if pos[0] < len(lines) and lines[pos[0]][1] >= indent:
                        raise YAMLUnsupported("line %d: multi-line plain scalar" % lines[pos[0]][0])
                    return v
                raise YAMLUnsupported("line %d: expected 'key: value'" % n)
            key, rest = kv
            if key.startswith("<<"):
                raise YAMLUnsupported("line %d: merge keys (<<) are outside the subset" % n)
            # the value is in the raw text after the key; re-split the uncommented line to keep '#' in quotes
            pos[0] += 1
            if key in mp:
                raise YAMLUnsupported("line %d: duplicate key %s" % (n, key))
            mp[key] = value(rest, indent, n, raw_idx)
        if pos[0] < len(lines) and lines[pos[0]][1] > indent:
            raise YAMLUnsupported("line %d: unexpected indentation" % lines[pos[0]][0])
        return mp

    if not lines:
        return None
    v = node(lines[0][1])
    if pos[0] < len(lines):
        raise YAMLUnsupported("line %d: unexpected indentation" % lines[pos[0]][0])
    return v


def parse_structured(path, data):
    """Parsed documents of a .json / .yaml / .yml file (bytes or None); raises ValueError when it cannot."""
    if data is None:
        return None
    text = data.decode("utf-8")
    try:
        if path.endswith(".json"):
            import json
            return [json.loads(text)]
        return parse_yaml_subset(text)
    except YAMLUnsupported as e:
        raise ValueError(str(e))
    except RecursionError:
        raise ValueError("nested too deeply to compare")


def _mask(node, pats):
    import fnmatch
    if not pats or not isinstance(node, (dict, list)):
        return node
    pairs = node.items() if isinstance(node, dict) else ((str(i), v) for i, v in enumerate(node))
    out = {} if isinstance(node, dict) else []
    for k, v in pairs:
        k = str(k)
        hit = [p for p in pats if fnmatch.fnmatchcase(k, p[0])]
        if any(len(p) == 1 for p in hit):
            if isinstance(out, list):
                out.append(("<ignored>",))
            continue
        v = _mask(v, [p[1:] for p in hit])
        if isinstance(out, dict):
            out[k] = v
        else:
            out.append(v)
    return out


def differs_outside(path, before, after, keys):
    """True when the change from before to after (bytes, None or TOO_LARGE) counts for these ignore_keys."""
    if before is TOO_LARGE or after is TOO_LARGE:
        print("WARN  %s: ignore_keys cannot compare it (larger than %d bytes); the change counts" % (path, FILE_MAX),
              file=sys.stderr)
        return True
    if before == after:
        return False
    if before is None or after is None:
        return True
    try:
        b, a = parse_structured(path, before), parse_structured(path, after)
        pats = [k.split(".") for k in keys]
        return [_mask(d, pats) for d in b] != [_mask(d, pats) for d in a]
    except (ValueError, UnicodeDecodeError, RecursionError) as e:
        print("WARN  %s: ignore_keys cannot compare it (%s); the change counts" % (path, short(str(e), 120)),
              file=sys.stderr)
        return True


def git_bytes(root, *args):
    try:
        r = subprocess.run(["git", "-C", root] + list(args), capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


TOO_LARGE = object()   # a blob or file larger than FILE_MAX: ignore_keys cannot compare it


def blob(root, rev, path):
    """The file at rev (bytes), None when absent, TOO_LARGE when larger than FILE_MAX."""
    size = git(root, "cat-file", "-s", "%s:./%s" % (rev, path))
    if size is None:
        return None
    if not size.isdigit() or int(size) > FILE_MAX:
        return TOO_LARGE
    return git_bytes(root, "show", "%s:./%s" % (rev, path))


def ignore_globs(e):
    v = e.get("ignore")
    return [g for g in v if isinstance(g, str) and g] if isinstance(v, list) else []


def ignore_keys(e):
    v = e.get("ignore_keys")
    return [k for k in v if isinstance(k, str) and KEY_PATH_RE.match(k)] if isinstance(v, list) else []


def counts(root, e, path, before, after):
    """Whether a change to path (relative to root) counts for entry e."""
    if matches(path, ignore_globs(e)):
        return False
    keys = ignore_keys(e)
    if keys and path.endswith(STRUCTURED):
        return differs_outside(path, before, after, keys)
    return True


EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def last_counted_commit(root, e, rev=None, adir=None):
    """(unix time, day) of the newest commit whose change under covers counts (ignore rules applied), or None.
    Files under <adir>/progress/ never count."""
    specs = cover_specs(e) + [":(exclude,glob)" + g for g in ignore_globs(e)]
    if adir:
        specs.append(":(exclude,literal)%s/%s" % (adir, PROGRESS_DIR))
    if not ignore_keys(e):
        return last_commit(root, specs, rev)
    out = git(root, "log", "--format=%H %ct %cs", *([rev] if rev else []), "--", *specs)
    for line in (out or "").splitlines():
        sha, ts, day = line.split()
        parent = git(root, "rev-parse", "--verify", "-q", sha + "^1") or EMPTY_TREE
        names = git_bytes(root, "diff", "--name-only", "-z", "--relative", parent, sha, "--", *specs) or b""
        for p in (x for x in names.decode("utf-8", "replace").split("\0") if x):
            before = blob(root, parent, p) if parent != EMPTY_TREE else None
            if counts(root, e, p, before, blob(root, sha, p)):
                return int(ts), day
    return None


def worktree_counts(root, e, path):
    if not ignore_keys(e) or not path.endswith(STRUCTURED):
        return not matches(path, ignore_globs(e))
    try:
        after = read_file(os.path.join(root, path))
    except OSError:
        after = None
    except FileRefused:
        after = TOO_LARGE
    return counts(root, e, path, blob(root, "HEAD", path), after)


def ignore_key_warnings(root, did, e, all_files):
    keys = ignore_keys(e)
    if not keys or not isinstance(e.get("covers"), list):
        return []
    globs = [g for g in e["covers"] if isinstance(g, str)]
    files = [f for f in all_files if matches(f, globs) and not matches(f, ignore_globs(e))]
    out = []
    structured = [f for f in files if f.endswith(STRUCTURED)]
    if files and not structured:
        out.append("%s: ignore_keys applies only to .json, .yaml and .yml files, and covers matches none" % did)
    for f in structured:
        try:
            parse_structured(f, read_file(os.path.join(root, f)))
        except FileRefused as x:
            out.append("%s: %s %s; ignore_keys does not read it, every change to it counts" % (did, f, x))
        except (OSError, UnicodeDecodeError) as x:
            out.append("%s: cannot read %s (%s)" % (did, f, x))
        except ValueError as x:
            out.append("%s: %s is outside the YAML/JSON subset ignore_keys can read (%s); every change to it "
                       "counts" % (did, f, x))
    return out


def stale_entries(root, adir, items, rev=None, worktree=None):
    """Entries the staleness rule calls stale. rev limits the covers commits to a range (PR mode); worktree is the
    set of uncommitted paths to count as changed now (None: commits only)."""
    out, now = [], int(time.time()) + 1
    clines = confirmed_lines(root, adir, items)
    for i, (_, e) in enumerate(items):
        if not isinstance(e.get("covers"), list) or not e.get("covers") or not isinstance(e.get("id"), str):
            continue
        cov = last_counted_commit(root, e, rev, adir)
        globs = [g for g in e["covers"] if isinstance(g, str)]
        if worktree and any(matches(p, globs) and worktree_counts(root, e, p)
                            for p in worktree if not p.startswith(adir + "/")):
            cov = (now, datetime.date.today().isoformat() + " (not committed)")
        if not cov:
            continue
        fil = last_commit(root, file_specs(adir, e))
        if worktree and any(adir + "/" + f in worktree for f in entry_files(e) if isinstance(f, str)):
            fil = (now, "")
        conf = None
        if isinstance(e.get("confirmed"), str):
            conf = confirm_time(root, adir, clines[i], now if worktree is not None else None)
        times = [x for x in (fil[0] if fil else None, conf) if x is not None]
        if not times or cov[0] > max(times):
            out.append((e, cov[1]))
    return out


DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}( \(not committed\))?$")


def safe_cell(text):
    """A glob as it may appear inside a backtick table cell of a PR comment: one line, no backticks or pipes."""
    return short(re.sub(r"[`|\x00-\x1f\x7f]", "", text), 80)


def body(title, rows, adir, extra=(), mode=None):
    lines = [MARK, "### " + title, ""]
    if rows:
        lines += ["| Diagram | Covers | Last covered change | Confirmed |", "|---|---|---|---|"]
        for e, day in rows:
            did = e.get("id") if isinstance(e.get("id"), str) and ID_RE.match(e["id"]) else "(invalid id)"
            conf = e.get("confirmed")
            conf = conf if isinstance(conf, str) and DATE_RE.match(conf) else ("(invalid)" if conf else "")
            day = day if DAY_RE.match(day or "") else "(unknown)"
            lines.append("| `%s` | %s | %s | %s |" % (
                did, ", ".join("`%s`" % safe_cell(g) for g in e["covers"] if isinstance(g, str)), day, conf))
        lines += ["", "Update each diagram in this PR (render it and look), or, if it is still accurate, have a "
                  "human check it and set its `confirmed` to today in `%s/diagrams.yaml`." % adir]
        if mode == "block":
            lines += ["", "This project blocks the merge on stale diagrams (`ARCH_STALE_MODE=block`)."]
        elif mode == "warn":
            lines += ["", "This is a warning; it does not block the merge (`ARCH_STALE_MODE=warn`)."]
    lines += list(extra)
    return "\n".join(lines) + "\n"


def cmd_stale(root, adir, base_ref, worktree=False, mode=None):
    problem = history_problem(root)
    if problem:
        print("stale: " + problem, file=sys.stderr)
        return 2
    mb = git(root, "merge-base", base_ref, "HEAD")
    if not mb:
        print("stale: cannot find the merge base of %s and HEAD (fetch the base branch)" % base_ref, file=sys.stderr)
        return 2
    try:
        _, items = load(root, adir)
    except (OSError, ManifestError) as e:
        moved = misplaced(root)
        print("stale: " + moved if moved else "stale: cannot read %s/diagrams.yaml: %s" % (adir, e), file=sys.stderr)
        return 2
    bad = entry_glob_problem(items)
    if bad:
        print("stale: " + bad, file=sys.stderr)
        return 2
    rng = mb + "..HEAD"
    changed = set((git(root, "diff", "--name-only", "--relative", rng) or "").splitlines())
    wt = work_tree_changes(root) if worktree else None
    changed |= wt or set()
    rows = []
    for e, day in stale_entries(root, adir, items, rng, wt):
        if not any(adir + "/" + f in changed for f in entry_files(e)):
            rows.append((e, day))
    extra = []
    if adir + "/diagrams.yaml" in changed:
        extra = ["", "`%s/diagrams.yaml` changed in this PR: check that no `covers`, `required` or `confirmed` "
                 "was loosened without a reason." % adir]
    if rows or extra:
        print(body("Architecture may have changed" if rows else "Architecture manifest changed", rows, adir, extra,
                   mode), end="")
    return 1 if rows and mode != "warn" else 0


def cmd_report(root, adir):
    problem = history_problem(root)
    if problem:
        print("report: " + problem, file=sys.stderr)
        return 2
    try:
        _, items = load(root, adir)
    except (OSError, ManifestError) as e:
        moved = misplaced(root)
        print("report: " + moved if moved else "report: cannot read %s/diagrams.yaml: %s" % (adir, e), file=sys.stderr)
        return 2
    bad = entry_glob_problem(items)
    if bad:
        print("report: " + bad, file=sys.stderr)
        return 2
    rows = stale_entries(root, adir, items)
    if rows:
        print(body("Stale architecture diagrams", rows, adir), end="")
    return 1 if rows else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check the docs/architecture/ folder (opsta-ai-sdlc-architecture).")
    ap.add_argument("cmd", choices=["check", "stale", "report"])
    ap.add_argument("--root")
    ap.add_argument("--dir")
    ap.add_argument("--base")
    ap.add_argument("--worktree", action="store_true", help="stale: also count uncommitted and untracked changes")
    ap.add_argument("--mode", help="stale in CI: warn (exit 0 when stale) or block (exit 1 when stale)")
    a = ap.parse_args(argv)
    try:
        return run(a)
    except Exception as e:   # a crash must not read as "stale" (1) or pass (0)
        print("%s: unexpected error: %s: %s" % (a.cmd, type(e).__name__, short(str(e), 200)), file=sys.stderr)
        return 2


def run(a):
    root = os.path.abspath(a.root or default_root())
    adir = a.dir.rstrip("/") if a.dir else ARCH_DIR
    if not safe_rel(adir):
        print("--dir must be a plain relative path inside the project", file=sys.stderr)
        return 2
    if a.cmd == "check":
        return cmd_check(root, adir)
    if a.cmd == "stale":
        if not a.base:
            print("stale needs --base <ref>", file=sys.stderr)
            return 2
        if a.mode is not None and a.mode not in STALE_MODES:
            print("--mode must be warn or block (got %r)" % a.mode, file=sys.stderr)
            return 2
        return cmd_stale(root, adir, a.base, a.worktree, a.mode)
    return cmd_report(root, adir)


if __name__ == "__main__":
    sys.exit(main())
