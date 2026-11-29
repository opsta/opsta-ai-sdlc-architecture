#!/usr/bin/env python3
# Copyright 2026 Opsta (Thailand) Co., Ltd. SPDX-License-Identifier: Apache-2.0
"""Kiro hooks for opsta-ai-sdlc-architecture (Kiro CLI V3 and Kiro IDE 1.x, both read .kiro/hooks/*.json).

    covers-kiro.py record     PostToolUse command: note which diagrams' covers the agent's file edit touched (and
                              which diagram files it edited) in a per-session file. Prints nothing: neither Kiro
                              CLI V3 (3.7.0, tested) nor Kiro IDE 1.x passes PostToolUse output to the agent.
    covers-kiro.py stop       Kiro CLI V3 Stop command: when diagrams are owed, print {"decision":"block",...} so the
                              agent takes one more turn; at most once per diagram per session.
    covers-kiro.py --confirm  Kiro IDE Stop confirmCommand: {"skip":true}, or the question listing the owed diagrams
                              (once per diagram per session).
    covers-kiro.py --note     Kiro IDE action after the human chose "yes": the reminder as plain text.

A diagram is owed when this session's edits (recorded) or the uncommitted changes in the git work tree touched
its `covers`, and none of its own files was edited or changed. Only diagram ids that pass a strict allow-list and
the folder path reach any output: no other content of repository files is echoed. Silent on any problem (fail
open). The manifest parser, glob rules, marker folder and wording come from the Claude Code hook of this skill
(adapters/claude-code/covers-remind.py), which in turn uses scripts/architecture_check.py.
"""
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True  # importing the checker must not leave __pycache__ in the project
HERE = os.path.dirname(os.path.abspath(__file__))
SHARED = os.path.join(HERE, "..", "..", "claude-code", "covers-remind.py")
# Kiro file tools: paths arrive in tool_input (CLI V3) or only in the result text (IDE 1.x captures).
PATH_KEYS = ("path", "file_path", "targetFile")
RESULT_PATH = re.compile(r"^(?:Created the (.+) file\.|Replaced text in (.+)|Appended the text to the (.+) file\.)$")
CHANGED = "files changed in this session (or not committed yet) are"
READ_TOOLS = {"read", "fs_read", "read_file", "read_files", "read_code", "list_directory", "file_search", "glob",
              "grep_search", "grep", "web_fetch", "web_search", "thinking", "todo_list"}


def shared():
    spec = importlib.util.spec_from_file_location("covers_remind", os.path.abspath(SHARED))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def edited_paths(data):
    out = []
    ti = data.get("tool_input")
    if isinstance(ti, dict):
        for k in PATH_KEYS:
            if isinstance(ti.get(k), str):
                out.append(ti[k])
        for p in ti.get("paths") if isinstance(ti.get("paths"), list) else []:
            if isinstance(p, str):
                out.append(p)
        for op in ti.get("operations") if isinstance(ti.get("operations"), list) else []:
            if isinstance(op, dict) and isinstance(op.get("path"), str):
                out.append(op["path"])
    resp = data.get("tool_response")
    if not out and isinstance(resp, str):
        m = RESULT_PATH.match(resp.strip())
        if m:
            out.append(next(g for g in m.groups() if g))
    return [p for p in out if p and "\n" not in p]


def work_tree_changes(root):
    """Paths (project-relative) changed, staged or untracked in the git work tree; empty without git."""
    try:
        r = subprocess.run(["git", "-C", root, "status", "--porcelain=v1", "-z", "--untracked-files=all"],
                           capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return set()
    if r.returncode != 0:
        return set()
    parts, out, i = r.stdout.decode("utf-8", "replace").split("\0"), set(), 0
    while i < len(parts):
        e = parts[i]
        if len(e) > 3:
            out.add(e[3:])
            if e[0] in "RC":
                i += 1  # the original path of a rename or copy follows
        i += 1
    return out


class Ctx:
    def __init__(self, data):
        self.cr = shared()
        self.ac = self.cr.checker()
        if self.ac is None:
            raise RuntimeError("checker not found")
        cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else ""
        self.cwd = cwd if cwd and os.path.isdir(cwd) else os.getcwd()  # Kiro runs command hooks in the project root
        self.root, self.adir = self.cr.project(self.ac, self.cwd)
        _, self.items = self.ac.load(self.root, self.adir)
        self.sid = self.cr.SID_KEEP.sub("", str(data.get("session_id") or ""))[:128]
        self.mdir = self.cr.marker_dir()
        if not self.mdir:
            raise RuntimeError("no private marker folder")

    def ids_for(self, rels):
        """(ids whose covers match a path, ids whose own files are among the paths)."""
        touched, drawn = [], set()
        for rel in rels:
            if rel == self.adir or rel.startswith(self.adir + "/"):
                inner = rel[len(self.adir) + 1:]
                for _, e in self.items:
                    did = e.get("id")
                    if isinstance(did, str) and self.cr.ID_OK.match(did) and inner in self.ac.entry_files(e):
                        drawn.add(did)
                continue
            for did in self.cr.covering(self.ac, self.items, rel):
                if did not in touched:
                    touched.append(did)
        return touched, drawn

    def record_file(self):
        return os.path.join(self.mdir, "kiro-touched-%s" % self.sid) if self.sid else None

    def record(self, data):
        f = self.record_file()
        if not f:
            return
        rels = [r for r in (self.cr.project_rel(self.root, self.cwd, p) for p in edited_paths(data)) if r]
        touched, drawn = self.ids_for(rels)
        lines = ["t %s\n" % d for d in touched] + ["d %s\n" % d for d in sorted(drawn)]
        if not lines:
            return
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "a", encoding="ascii") as fh:
            fh.write("".join(lines))

    def recorded(self):
        f = self.record_file()
        touched, drawn = [], set()
        if not f:
            return touched, drawn
        for line in self.cr.read_record(f).splitlines():
            kind, _, did = line.partition(" ")
            if not self.cr.ID_OK.match(did):
                continue
            if kind == "t" and did not in touched:
                touched.append(did)
            elif kind == "d":
                drawn.add(did)
        return touched, drawn

    def owed(self):
        rt, rd = self.recorded()
        gt, gd = self.ids_for(sorted(work_tree_changes(self.root)))
        done = rd | gd
        return [d for d in rt + [x for x in gt if x not in rt] if d not in done]

    def first_time(self, tag, ids):
        """ids not raised yet in this session for this tag (marker files created exclusively)."""
        sid = self.sid or hashlib.sha256((self.root + "|" + ",".join(ids)).encode()).hexdigest()[:32]
        return [d for d in ids if self.cr.first_time(self.mdir, "kiro-%s-%s" % (tag, sid), d)]


def main(mode):
    raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    try:
        data = json.loads(raw) if raw.strip() else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    if mode == "record":
        if data.get("hook_event_name") != "PostToolUse" or str(data.get("tool_name")) in READ_TOOLS:
            return None
        Ctx(data).record(data)
        return None
    if mode == "stop" and data.get("hook_event_name") != "Stop":
        return None
    ctx = Ctx(data)
    owed = ctx.owed()
    if mode == "--note":
        return ctx.cr.reminder(owed, ctx.adir, CHANGED) if owed else None
    new = ctx.first_time("confirm" if mode == "--confirm" else "block", owed)
    if not new:
        return None
    ids = ", ".join(new)
    if mode == "--confirm":
        return json.dumps({"question": "Code under the covers of architecture diagram(s) %s changed and the diagrams "
                           "did not. Update them (or have them confirmed) before this work is done?" % ids,
                           "options": [{"id": "update", "label": "Yes: update or confirm the diagrams now",
                                        "run": True},
                                       {"id": "later", "label": "Not now", "run": False}]})
    return json.dumps({"decision": "block", "reason": ctx.cr.reminder(new, ctx.adir, CHANGED)})


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "stop"
    out = None
    try:
        if mode in ("record", "stop", "--confirm", "--note"):
            out = main(mode)
    except Exception:  # fail open: a reminder is never worth a broken session
        out = None
    if out:
        print(out)
    elif mode == "--confirm":
        print(json.dumps({"skip": True}))
    sys.exit(0)
