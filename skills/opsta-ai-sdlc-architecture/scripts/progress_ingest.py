#!/usr/bin/env python3
# Copyright 2026 Opsta (Thailand) Co., Ltd. SPDX-License-Identifier: Apache-2.0
"""Turn acceptance results into run evidence in progress.yaml (progress module). Python 3.8+, stdlib only, no AI.

    python3 progress_ingest.py --results PATH [PATH ...] --url RUN_URL [--date YYYY-MM-DD]
                               [--scenarios DIR] [--write] [--root DIR] [--dir PATH]

Reads standard acceptance results, never runs tests itself:
  JUnit XML (*.xml)      each <testcase> names its scenario by, in this order: a <property name="scenario"
                         value="AS-..."/>, an @AS-... tag anywhere in its name, or a name that starts with AS-...
                         Result: <failure> or <error> = fail, <skipped> = not run, otherwise pass.
  cucumber JSON (*.json) each scenario element names its scenario by its first @AS-... tag (or the feature's).
                         Result: a failed, undefined, pending or ambiguous step = fail, all steps passed = pass,
                         otherwise not run.
A directory is searched for *.xml and *.json files. A result counts for scenario AS-<id> only when it comes from
that scenario's own .feature file: the cucumber feature's uri, or the JUnit testcase's (or its testsuite's) file
attribute, ends with the file's name, or the JUnit classname has the file's stem as one of its dotted parts. A test
that only names @AS-<id> (a unit test in the same report) is ignored with a warning. Results of one scenario id are
combined: fail if any fails; if none fails but one was skipped, the scenario did not fully run and nothing is
recorded for it.

The steps a scenario proves come from the @J<n>.S<n> tags of its .feature file in <dir>/progress/scenarios/ (or
--scenarios: the folder as it was at the commit the run tested), never from the results. For each step the
scenario tags, one evidence entry is appended to that step in progress.yaml:

    - type: acceptance-scenario
      url: "<RUN_URL>"
      date: <YYYY-MM-DD>
      result: pass | fail
      scenario: AS-...
      scenario_sha256: <sha256 of the .feature file's bytes>

The edit is textual and minimal: nothing else in the file changes, entries go at the end of the step's evidence
list, steps are visited in file order and scenarios in id order, and an entry with the same url and scenario
already on the step is not added twice. Results without a scenario id, scenario ids with no .feature file and
tagged steps missing from progress.yaml are skipped with a warning (stderr).

Prints a unified diff (stdout); --write changes progress.yaml in place instead. Exit 0 done (with or without
changes), 1 refused input (a results file that is too large, malformed, carries a DTD or entity, or a
progress.yaml this tool cannot edit; nothing is written), 2 unexpected error.
"""
import argparse
import datetime
import difflib
import json
import os
import re
import sys
import tempfile
import xml.parsers.expat

sys.dont_write_bytecode = True   # importing a sibling script must not leave __pycache__ in a clone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import architecture_check as ac  # noqa: E402
import progress_check as pc  # noqa: E402

RESULTS_MAX = 16 << 20        # one results file larger than 16 MiB is refused
RESULT_FILES_MAX = 1000       # files read from the --results paths
XML_DEPTH_MAX = 64
XML_ELEMENTS_MAX = 500000
JSON_DEPTH_MAX = 64
AS_TAG = re.compile(r"(?<![A-Za-z0-9_-])@(AS-[A-Za-z0-9][A-Za-z0-9-]{0,62})(?![A-Za-z0-9-])")
AS_LEAD = re.compile(r"^(AS-[A-Za-z0-9][A-Za-z0-9-]{0,62})(?![A-Za-z0-9-])")
FAIL_STATUS = ("failed", "undefined", "pending", "ambiguous")
KIND = "acceptance-scenario"


class Refused(Exception):
    """Input this tool will not use."""


# --- reading results ------------------------------------------------------------------------------------------

def _read(path):
    try:
        return ac.read_file(path, RESULTS_MAX)
    except ac.FileRefused as e:
        raise Refused("%s %s" % (path, e))
    except OSError as e:
        raise Refused("%s cannot be read (%s)" % (path, e.strerror or e))


class _Node:
    __slots__ = ("tag", "attrs", "children")

    def __init__(self, tag, attrs):
        self.tag, self.attrs, self.children = tag, attrs, []


def parse_xml(data, where):
    """A small element tree from expat with no DTD at all: a DOCTYPE, an entity declaration or an external
    entity reference is refused (no entity expansion, no network or file access), and depth and element count
    are capped. Character data is not kept (JUnit results need only names, attributes and child elements)."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in data[:4]:
        raise Refused("%s: UTF-16/32 XML is not read; write the results as UTF-8" % where)
    p = xml.parsers.expat.ParserCreate()
    stack, count, root = [], [0], []

    def refuse(*_a):
        raise Refused("%s: a DTD or entity declaration is not allowed in a results file" % where)

    def start(tag, attrs):
        count[0] += 1
        if count[0] > XML_ELEMENTS_MAX:
            raise Refused("%s: more than %d elements" % (where, XML_ELEMENTS_MAX))
        if len(stack) >= XML_DEPTH_MAX:
            raise Refused("%s: nested deeper than %d elements" % (where, XML_DEPTH_MAX))
        n = _Node(tag, attrs)
        if stack:
            stack[-1].children.append(n)
        else:
            root.append(n)
        stack.append(n)

    def end(_tag):
        stack.pop()

    p.StartDoctypeDeclHandler = refuse
    p.EntityDeclHandler = refuse
    p.UnparsedEntityDeclHandler = refuse
    p.ExternalEntityRefHandler = refuse
    p.SetParamEntityParsing(xml.parsers.expat.XML_PARAM_ENTITY_PARSING_NEVER)
    p.StartElementHandler = start
    p.EndElementHandler = end
    try:
        p.Parse(data, True)
    except xml.parsers.expat.ExpatError as e:
        raise Refused("%s: not well-formed XML (%s)" % (where, e))
    if not root:
        raise Refused("%s: no XML element" % where)
    return root[0]


def junit_results(data, where):
    """[(scenario id or None, 'pass'|'fail'|'skip', label, origins)] from JUnit XML. origins: where the testcase
    says it comes from (its file and classname attributes, and the file of each enclosing testsuite)."""
    out = []
    todo = [(parse_xml(data, where), ())]
    while todo:
        node, suite_files = todo.pop()
        if node.tag != "testcase":
            more = suite_files + ((node.attrs["file"],) if node.tag == "testsuite" and node.attrs.get("file") else ())
            todo.extend((c, more) for c in reversed(node.children))
            continue
        tc = node
        origins = tuple(v for v in (tc.attrs.get("file"), tc.attrs.get("classname")) if v) + suite_files
        name = tc.attrs.get("name", "")
        sid = None
        for props in (c for c in tc.children if c.tag == "properties"):
            for prop in (c for c in props.children if c.tag == "property"):
                if prop.attrs.get("name") == "scenario" and sid is None:
                    v = prop.attrs.get("value", "").strip().lstrip("@")
                    sid = v if pc.SCENARIO_ID.match(v) else None
        if sid is None:
            m = AS_TAG.search(name) or AS_LEAD.match(name)
            sid = m.group(1) if m else None
        kids = {c.tag for c in tc.children}
        result = "fail" if kids & {"failure", "error"} else "skip" if "skipped" in kids else "pass"
        out.append((sid, result, ac.short(name, 80) or "(unnamed testcase)", origins))
    return out


def _depth_ok(node, limit):
    todo = [(node, 1)]
    while todo:
        n, d = todo.pop()
        if d > limit:
            return False
        if isinstance(n, dict):
            todo.extend((v, d + 1) for v in n.values())
        elif isinstance(n, list):
            todo.extend((v, d + 1) for v in n)
    return True


def _tags(node):
    tags = node.get("tags") if isinstance(node, dict) else None
    return [t.get("name", "") for t in tags if isinstance(t, dict) and isinstance(t.get("name"), str)] \
        if isinstance(tags, list) else []


def cucumber_results(data, where):
    """[(scenario id or None, 'pass'|'fail'|'skip', label, origins)] from cucumber JSON; origins: the feature's uri."""
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as e:
        raise Refused("%s: not cucumber JSON (%s)" % (where, ac.short(str(e), 80)))
    if not _depth_ok(doc, JSON_DEPTH_MAX):
        raise Refused("%s: nested deeper than %d levels" % (where, JSON_DEPTH_MAX))
    if not isinstance(doc, list):
        raise Refused("%s: cucumber JSON is a list of features" % where)
    out = []
    for feature in doc:
        if not isinstance(feature, dict):
            continue
        ftags = _tags(feature)
        uri = (feature.get("uri"),) if isinstance(feature.get("uri"), str) and feature.get("uri") else ()
        for el in feature.get("elements") or []:
            if not isinstance(el, dict) or el.get("type") == "background":
                continue
            sid = next((t[1:] for t in _tags(el) + ftags if t.startswith("@AS-") and pc.SCENARIO_ID.match(t[1:])),
                       None)
            states = []
            for st in el.get("steps") or []:
                r = st.get("result") if isinstance(st, dict) else None
                states.append(r.get("status") if isinstance(r, dict) else None)
            if any(s in FAIL_STATUS for s in states):
                result = "fail"
            elif states and all(s == "passed" for s in states):
                result = "pass"
            else:
                result = "skip"
            name = el.get("name") if isinstance(el.get("name"), str) else ""
            out.append((sid, result, ac.short(name, 80) or "(unnamed scenario)", uri))
    return out


def result_files(paths):
    files = []
    for p in paths:
        if os.path.isdir(p):
            for d, dirs, names in os.walk(p):
                dirs[:] = sorted(x for x in dirs if not x.startswith("."))
                files.extend(os.path.join(d, n) for n in sorted(names) if n.endswith((".xml", ".json")))
        else:
            files.append(p)
    if len(files) > RESULT_FILES_MAX:
        raise Refused("more than %d results files" % RESULT_FILES_MAX)
    return files


def from_feature(origins, feature):
    """True when one of a result's origins names the .feature file (its path relative to the architecture folder):
    a path ending in its file name (cucumber uri, JUnit file), or a JUnit classname with the file's stem as one of
    its dotted or slashed parts. A unit test that only mentions @AS-<id> in its name does not come from it."""
    name = feature.replace("\\", "/").rsplit("/", 1)[-1]
    stem = name[:-len(".feature")] if name.endswith(".feature") else name
    for o in origins:
        o = o.replace("\\", "/")
        if o == name or o.endswith("/" + name) or stem in re.split(r"[./:]", o):
            return True
    return False


def read_results(paths, warnings, scen=None):
    """{scenario id: 'pass'|'fail'} combined over every results file. A result counts for AS-<id> only when it
    comes from that scenario's own .feature file (scen: load_scenarios(); without it, no origin check). Per
    scenario: fail when any result fails; nothing when any result was skipped (the scenario did not fully run);
    else pass."""
    seen = {}
    for f in result_files(paths):
        data = _read(f)
        rows = junit_results(data, f) if f.endswith(".xml") else cucumber_results(data, f)
        for sid, result, label, origins in rows:
            if sid is None:
                warnings.append("%s: %s has no @AS- scenario id; ignored" % (f, label))
            elif scen is not None and sid in scen and not from_feature(origins, scen[sid]["file"]):
                warnings.append("%s: %s names %s but does not come from %s (no cucumber uri, JUnit file or "
                                "classname names it); ignored" % (f, label, sid, scen[sid]["file"].rsplit("/", 1)[-1]))
            else:
                seen.setdefault(sid, set()).add(result)
                if result == "skip":
                    warnings.append("%s: %s (%s) did not run" % (f, label, sid))
    combined = {}
    for sid, results in seen.items():
        if "fail" in results:
            combined[sid] = "fail"
        elif "skip" in results:
            warnings.append("%s: some of its results were skipped, so it did not fully run; nothing recorded" % sid)
        else:
            combined[sid] = "pass"
    return combined


# --- editing progress.yaml ------------------------------------------------------------------------------------

STEP_LINE = re.compile(r"^(\s*)-\s+id:\s*[\"']?(J[1-9]\d{0,2}\.S[1-9]\d{0,3})[\"']?\s*(#.*)?$")


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _blank(line):
    s = line.strip()
    return not s or s.startswith("#")


def step_blocks(lines):
    """{step id: (start, end, item indent)}: the lines of each step mapping in the journeys list."""
    blocks = {}
    for i, line in enumerate(lines):
        m = STEP_LINE.match(line)
        if not m:
            continue
        ind = len(m.group(1))
        end = i + 1
        while end < len(lines) and (_blank(lines[end]) or _indent(lines[end]) > ind):
            end += 1
        while end > i + 1 and _blank(lines[end - 1]):
            end -= 1
        blocks[m.group(2)] = (i, end, ind)
    return blocks


def entry_lines(e, dash_indent):
    keys = ("type", "url", "date", "result", "scenario", "scenario_sha256")
    out = []
    for n, k in enumerate(keys):
        v = '"%s"' % e[k] if k == "url" else e[k]
        out.append("%s%s: %s" % (" " * dash_indent + "- " if n == 0 else " " * (dash_indent + 2), k, v))
    return out


def insert(lines, block, entries):
    """lines with entries appended to the evidence list of the step block (start, end, item indent)."""
    start, end, ind = block
    key_ind = ind + 2
    ev = None
    for i in range(start, end):
        line = lines[i]
        if i == start:
            continue
        if _indent(line) == key_ind and re.match(r"^\s*evidence:", line):
            ev = i
            break
    if ev is None:
        new = [" " * key_ind + "evidence:"]
        for e in entries:
            new += entry_lines(e, key_ind + 2)
        return lines[:end] + new + lines[end:]
    rest = ac._yaml_strip(lines[ev].split(":", 1)[1]).strip()
    if rest == "[]":
        new = [" " * key_ind + "evidence:"]
        for e in entries:
            new += entry_lines(e, key_ind + 2)
        return lines[:ev] + new + lines[ev + 1:]
    if rest:
        raise Refused("progress.yaml: the evidence of the step at line %d is a one-line list; write it as a "
                      "block list (- type: ...) so entries can be appended" % (start + 1))
    last, dash = ev, None
    j = ev + 1
    while j < end:
        line = lines[j]
        if _blank(line):
            j += 1
            continue
        if _indent(line) > key_ind or (_indent(line) == key_ind and line.lstrip().startswith("- ")):
            if line.lstrip().startswith("- ") and dash is None:
                dash = _indent(line)
            last = j
            j += 1
            continue
        break
    new = []
    for e in entries:
        new += entry_lines(e, key_ind + 2 if dash is None else dash)
    return lines[:last + 1] + new + lines[last + 1:]


def plan(doc, scen, results, url, date, warnings):
    """[(step id, [entries])] in file order of the steps."""
    steps, order = {}, []
    for j in doc.get("journeys") or [] if isinstance(doc, dict) else []:
        for s in (j.get("steps") or []) if isinstance(j, dict) else []:
            if isinstance(s, dict) and isinstance(s.get("id"), str):
                steps[s["id"]] = s
                order.append(s["id"])
    want = {}
    for sc in sorted(results):
        if sc not in scen:
            warnings.append("results name %s, which has no .feature file; ignored" % sc)
            continue
        for sid in sorted(scen[sc]["steps"]):
            if sid not in steps:
                warnings.append("%s tags @%s, which is not a step in progress.yaml; skipped" % (sc, sid))
                continue
            have = steps[sid].get("evidence")
            have = have if isinstance(have, list) else []
            if any(isinstance(x, dict) and x.get("type") == KIND and x.get("url") == url and
                   x.get("scenario") == sc for x in have):
                continue
            want.setdefault(sid, []).append({"type": KIND, "url": url, "date": date, "result": results[sc],
                                             "scenario": sc, "scenario_sha256": scen[sc]["sha256"]})
    return [(sid, want[sid]) for sid in order if sid in want]


def ingest(path, scen, results, url, date, warnings):
    """(old text, new text) of progress.yaml."""
    try:
        data = ac.read_file(path, ac.FILE_MAX)
        text = data.decode("utf-8")
        doc = ac.parse_structured(path, data)[0]
    except ac.FileRefused as e:
        raise Refused("%s %s" % (path, e))
    except (OSError, UnicodeDecodeError, ValueError, IndexError) as e:
        raise Refused("%s cannot be read: %s" % (path, e))
    work = plan(doc, scen, results, url, date, warnings)
    if not work:
        return text, text
    lines = text.split("\n")
    added = 0
    for sid, entries in reversed(work):          # bottom-up keeps earlier line numbers valid
        block = step_blocks(lines).get(sid)
        if block is None:
            raise Refused("progress.yaml: cannot find the line '- id: %s'" % sid)
        lines = insert(lines, block, entries)
        added += len(entries)
    new = "\n".join(lines)
    after = ac.parse_structured(path, new.encode("utf-8"))[0]
    count = sum(len(s.get("evidence") or []) for j in after.get("journeys") or [] for s in j.get("steps") or [])
    before = sum(len(s.get("evidence") or []) if isinstance(s.get("evidence"), list) else 0
                 for j in doc.get("journeys") or [] for s in j.get("steps") or [])
    if count != before + added:
        raise Refused("progress.yaml: the edit did not parse back as expected; nothing written")
    return text, new


def write_atomic(path, text):
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(prefix=".progress.", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.chmod(tmp, os.stat(path).st_mode & 0o777)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def main(argv=None):
    ap = argparse.ArgumentParser(description="Append acceptance-scenario evidence from JUnit XML / cucumber JSON "
                                             "results to progress.yaml.")
    ap.add_argument("--results", nargs="+", required=True, help="results files or folders")
    ap.add_argument("--url", default=os.environ.get("PROGRESS_RUN_URL"),
                    help="the run's URL (or PROGRESS_RUN_URL); local:YYYY-MM-DD marks a run that is not CI")
    ap.add_argument("--date", help="the run's date YYYY-MM-DD (default: today, UTC)")
    ap.add_argument("--scenarios", help="the .feature folder as run (default <dir>/progress/scenarios)")
    ap.add_argument("--write", action="store_true", help="change progress.yaml in place instead of printing a diff")
    ap.add_argument("--root")
    ap.add_argument("--dir")
    a = ap.parse_args(argv)
    try:
        where = pc.resolve(a)
        if where is None:
            print("--dir must be a plain relative path inside the project", file=sys.stderr)
            return 2
        moved = pc.misplaced(where[0])
        if moved:
            print("progress ingest: %s" % moved, file=sys.stderr)
            return 2
        _, adir, base = where
        if not a.url or not (pc.URL.match(a.url) or pc.LOCAL_RUN.match(a.url)):
            print("--url (or PROGRESS_RUN_URL) must be the run's http(s) URL, or local:YYYY-MM-DD for a run on a "
                  "workstation (it does not count for works)", file=sys.stderr)
            return 1
        today = datetime.datetime.now(datetime.timezone.utc).date()
        day = pc._date(a.date) if a.date else today
        if day is None or day > today:
            print("--date must be an ISO date YYYY-MM-DD, not in the future", file=sys.stderr)
            return 1
        warnings = []
        folder = a.scenarios or os.path.join(base, ac.PROGRESS_DIR, "scenarios")
        scen, errors, w = pc.load_scenarios(folder, a.scenarios or "%s/%s/scenarios" % (adir, ac.PROGRESS_DIR))
        warnings += w
        if errors:
            for x in errors:
                print("ERROR " + x, file=sys.stderr)
            return 1
        results = read_results(a.results, warnings, scen)
        path = os.path.join(base, ac.PROGRESS_DIR, "progress.yaml")
        old, new = ingest(path, scen, results, a.url, day.isoformat(), warnings)
        for x in warnings:
            print("WARN  " + x, file=sys.stderr)
        rel = "%s/%s/progress.yaml" % (adir, ac.PROGRESS_DIR)
        if a.write:
            if new != old:
                write_atomic(path, new)
            print("%s: %s" % (rel, "evidence added" if new != old else "no new evidence"), file=sys.stderr)
        else:
            sys.stdout.writelines(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                                       "a/" + rel, "b/" + rel))
        return 0
    except Refused as e:
        print("ERROR %s" % e, file=sys.stderr)
        return 1
    except Exception as e:   # a crash must not read as done (0) or refused input (1)
        print("progress_ingest: unexpected error: %s: %s" % (type(e).__name__, ac.short(str(e), 200)),
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
