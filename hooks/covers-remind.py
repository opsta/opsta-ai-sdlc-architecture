#!/usr/bin/env python3
# Copyright 2026 Opsta (Thailand) Co., Ltd. SPDX-License-Identifier: Apache-2.0
"""Claude Code hooks for opsta-ai-sdlc-architecture.

PostToolUse (Edit|Write|MultiEdit): when the edited file matches a `covers` glob in <project>/architecture/
diagrams.yaml (folder overridable by a line "opsta-ai-sdlc-architecture folder: <path>" in CLAUDE.md or AGENTS.md),
add one early reminder as additionalContext, at most once per diagram per session. It also records, per session,
which diagrams' covers were edited and which diagram files were edited.

Stop: agents also edit through Bash (sed, heredocs, scripts), which no PostToolUse matcher sees. So at Stop the
changed paths are the recorded ones plus `git diff --name-only HEAD` plus untracked files; a diagram whose covers
match one of them while none of its own files changed is owed, and one reminder (additionalContext) names it, at
most once per diagram per session, never when the stop already follows a hook continuation (stop_hook_active).

Only diagram ids that pass a strict allow-list and the folder path reach any message: no other content of
repository files is echoed. Markers live in a private per-user folder (mode 700). Silent on any problem (fail open).
The manifest parser and glob rules are imported from the skill's own scripts/architecture_check.py.
"""
import json
import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True  # importing the checker must not leave __pycache__ in the project
HERE = os.path.dirname(os.path.abspath(__file__))
ID_OK = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
SID_KEEP = re.compile(r"[^A-Za-z0-9._-]")
CANDIDATES = (
    os.path.join(HERE, "..", "skills", "opsta-ai-sdlc-architecture", "scripts"),  # plugin layout: hooks/
    os.path.join(HERE, "..", "..", "scripts"),                                     # inside the skill: adapters/claude-code/
)


def checker():
    for c in CANDIDATES:
        if os.path.isfile(os.path.join(c, "architecture_check.py")):
            sys.path.insert(0, os.path.abspath(c))
            import architecture_check
            return architecture_check
    return None


def marker_dir():
    uid = os.getuid()
    base = os.environ.get("XDG_RUNTIME_DIR") or os.environ.get("TMPDIR") or "/tmp"
    d = os.path.join(base, "opsta-ai-sdlc-architecture-%d" % uid)
    if os.path.islink(d):
        return None
    if not os.path.isdir(d):
        os.mkdir(d, 0o700)
    st = os.lstat(d)
    if os.path.islink(d) or st.st_uid != uid:
        return None
    os.chmod(d, 0o700)
    return d


def first_time(mdir, sid, did):
    """Create the marker exclusively; True only for the first call per session and diagram."""
    try:
        fd = os.open(os.path.join(mdir, "reminded-%s-%s" % (sid, did)),
                     os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError:
        return False
    os.close(fd)
    return True


def project(ac, cwd):
    """(root, architecture folder) of the project that contains cwd."""
    try:
        root = subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                              timeout=5).stdout.strip() or cwd
    except (OSError, subprocess.SubprocessError):
        root = cwd
    root = os.path.realpath(root)
    return root, ac.folder_override(root) or "architecture"


def project_rel(root, cwd, path):
    """path relative to the project root ('/' separated), or None when it is outside the project."""
    full = os.path.realpath(path if os.path.isabs(path) else os.path.join(cwd, path))
    rel = os.path.relpath(full, root).replace(os.sep, "/")
    if rel == ".." or rel.startswith("../"):
        return None
    return rel


def covering(ac, items, rel):
    """Allow-listed ids of the diagrams whose covers match rel."""
    hits = []
    for _, e in items:
        did, cov = e.get("id"), e.get("covers")
        if isinstance(did, str) and ID_OK.match(did) and isinstance(cov, list) \
                and ac.matches(rel, [g for g in cov if isinstance(g, str)]):
            hits.append(did)
    return hits


def reminder(ids, adir, what="the file you just edited is"):
    return ("opsta-ai-sdlc-architecture: %s under the covers of diagram(s) %s in "
            "%s/diagrams.yaml. In this same change, for each one: update the diagram to match the code, render it and "
            "look at the picture; or, if it is still accurate, show it to the human and set its confirmed date to "
            "today only after they agree. Never set confirmed on your own judgement. Follow the "
            "opsta-ai-sdlc-architecture skill." % (what, ", ".join(ids), adir))


STOP_WHAT = "files changed in this session (or not committed yet) are"
STOP_TAIL = (" Deploy config (deploy files, compose, Helm, IaC, CI deploy jobs) is what the system does now: draw "
             "what it declares. Only if you cannot update a diagram, name its id as 'left stale' in your final "
             "message, with the reason.")


def drawn_ids(ac, items, adir, rels):
    """Allow-listed ids whose own diagram files are among the project-relative paths."""
    inner = {r[len(adir) + 1:] for r in rels if r.startswith(adir + "/")}
    out = set()
    for _, e in items:
        did = e.get("id")
        if isinstance(did, str) and ID_OK.match(did) and any(f in inner for f in ac.entry_files(e)):
            out.add(did)
    return out


def work_tree_changes(root):
    """Project-relative paths that differ from HEAD (staged or not) plus untracked files; empty without git."""
    out = set()
    for args in (["diff", "--name-only", "-z", "--relative", "HEAD", "--"],
                 ["ls-files", "-z", "-o", "--exclude-standard"]):
        try:
            r = subprocess.run(["git", "-C", root] + args, capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0:
            out.update(p for p in r.stdout.decode("utf-8", "replace").split("\0") if p)
    return out


def record_file(mdir, sid):
    return os.path.join(mdir, "touched-%s" % sid)


def record(mdir, sid, touched, drawn):
    lines = ["t %s\n" % d for d in touched] + ["d %s\n" % d for d in sorted(drawn)]
    if not lines:
        return
    fd = os.open(record_file(mdir, sid), os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "a", encoding="ascii") as fh:
        fh.write("".join(lines))


def read_record(f):
    """Text of a record file: a regular file only (never a symlink, FIFO or device; the open never blocks), its
    first 1 MiB. Empty when it is missing or anything else."""
    import stat
    try:
        fd = os.open(f, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return ""
    with os.fdopen(fd, "rb") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            return ""
        return fh.read(1 << 20).decode("ascii", "replace")


def recorded(mdir, sid):
    touched, drawn = [], set()
    for line in read_record(record_file(mdir, sid)).splitlines():
        kind, _, did = line.partition(" ")
        if not ID_OK.match(did):
            continue
        if kind == "t" and did not in touched:
            touched.append(did)
        elif kind == "d":
            drawn.add(did)
    return touched, drawn


def on_edit(data, ac, cwd, sid):
    if data.get("tool_name") not in ("Edit", "Write", "MultiEdit"):
        return None
    ti = data.get("tool_input") or {}
    path = ti.get("file_path") if isinstance(ti, dict) else None
    if not isinstance(path, str) or not path:
        return None
    root, adir = project(ac, cwd)
    rel = project_rel(root, cwd, path)
    if rel is None or rel == adir:
        return None
    _, items = ac.load(root, adir)
    mdir = marker_dir()
    if not mdir:
        return None
    if rel.startswith(adir + "/"):
        record(mdir, sid, [], drawn_ids(ac, items, adir, [rel]))
        return None
    hits = covering(ac, items, rel)
    record(mdir, sid, hits, set())
    new = [d for d in hits if first_time(mdir, sid, d)]
    if not new:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": reminder(new, adir)}}


def on_stop(data, ac, cwd, sid):
    if data.get("stop_hook_active") is True:
        return None
    root, adir = project(ac, cwd)
    _, items = ac.load(root, adir)
    mdir = marker_dir()
    if not mdir:
        return None
    rt, rd = recorded(mdir, sid)
    wt = sorted(work_tree_changes(root))
    touched = list(rt)
    for rel in wt:
        if rel == adir or rel.startswith(adir + "/"):
            continue
        touched.extend(d for d in covering(ac, items, rel) if d not in touched)
    done = rd | drawn_ids(ac, items, adir, wt)
    owed = [d for d in touched if d not in done]
    new = [d for d in owed if first_time(mdir, "stop-" + sid, d)]
    if not new:
        return None
    return {"hookSpecificOutput": {"hookEventName": "Stop",
                                   "additionalContext": reminder(new, adir, STOP_WHAT) + STOP_TAIL}}


def main():
    data = json.loads(sys.stdin.read() or "{}")
    if not isinstance(data, dict):
        return
    event = data.get("hook_event_name")
    if event not in ("PostToolUse", "Stop"):
        return
    cwd = data.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    sid = SID_KEEP.sub("", str(data.get("session_id") or ""))[:128]
    if not isinstance(cwd, str) or not sid or not os.path.isdir(cwd):
        return
    ac = checker()
    if ac is None:
        return
    out = (on_edit if event == "PostToolUse" else on_stop)(data, ac, cwd, sid)
    if out:
        print(json.dumps(out))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # fail open: a reminder is never worth a broken session
        pass
    sys.exit(0)
