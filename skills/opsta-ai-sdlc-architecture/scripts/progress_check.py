#!/usr/bin/env python3
# Copyright 2026 Opsta (Thailand) Co., Ltd. SPDX-License-Identifier: Apache-2.0
"""Progress module checker (schema progress/v1) for the opsta-ai-sdlc-architecture skill. Python 3.8+, stdlib only.

    python3 progress_check.py [--root DIR] [--dir PATH] [--today YYYY-MM-DD] [--strict] [--allow-local]
                              [--verify-runs --platform github|gitlab --repo OWNER/NAME
                               (--acceptance-workflow-path .github/workflows/F.yml | --acceptance-job NAME)]
                              [--base REF --pr-author LOGIN --pr-branch BRANCH [--head-repo OWNER/NAME]]
    python3 progress_check.py --selftest

Reads <dir>/progress/progress.yaml and <dir>/progress/scenarios/*.feature (--root and --dir as in
architecture_check.py), computes each blueprint step's stage from its evidence and prints a short report.
Exit 0 ok, 1 schema errors (or a PR that writes run evidence, with --base), 2 with --strict when a computed stage
differs from the claimed one, 2 on an unexpected error.

The stage in the file is a claim; the stage that counts is computed:
  in-use       works, and an owner-confirm whose `by` is the step owner, dated on or after the first run of the
               unbroken series of passing runs that makes the step works (an earlier confirm, for example the one
               that made a setup step built, does not carry over), and at most confirm_freshness_days (default
               180) old.
  works        for each scenario whose .feature tags this step (@J1.S3) and has runs on it, its NEWEST run
               (acceptance-scenario or ci-run) decides; older runs never show through it. That run must have
               scenario_sha256 equal to the sha256 of the .feature file now, not be local (url local:YYYY-MM-DD, a
               run on someone's machine; counts only with --allow-local), be confirmed by the platform API with
               --verify-runs, and have result: pass. A newest run that failed, is unconfirmed (deleted on the
               platform, API error), local or of another version of the .feature withholds works (fail closed);
               on the same day a failure sorts after a pass. At least one scenario's newest run must be such a pass
               dated at most freshness_days (14; may only be lowered) before --today. A run without a scenario id
               never counts.
               With --verify-runs each run is checked against the platform API (GitHub: a run of the acceptance
               workflow file in this repository, no tag named like the default branch; GitLab: the acceptance job,
               not a tag job; both: the result the evidence says, on the default branch, started on the evidence
               date +-1 day), its commit must be on the first-parent history of the default branch in the local
               clone, and the .feature file at that commit must have the recorded scenario_sha256 (nothing is
               fetched). Without it the report says runs were not verified.
  built        a PR with merged: true, or an owner-confirm by the step owner (setup outside code). A PR counts only
               when it implements the step as defined; one without reviewed_by (the human who checked that the PR
               implements the step) is reported as unreviewed and the step shows "built (unreviewed)", but it still
               counts for built.
  not-started  otherwise.
hill ({side: uphill|downhill}, draft: true while the AI drafted it) is required until the step works.

--base REF (CI, pull requests), for every PR: removing or rewriting a run entry (ci-run, acceptance-scenario)
compared with REF is an error (the run history is append-only); raising or removing freshness_days or
confirm_freshness_days is an error; changing a step's owner to someone whose owner-confirm is already on the step
is an error. Run evidence the PR adds is an error unless the PR is the ingest bot's: --pr-author equals --bot-login
(PROGRESS_BOT_LOGIN: a GitHub App's <app-slug>[bot] or the GitLab bot user; no default, so without it every such
PR fails), --pr-branch equals --bot-branch (PROGRESS_BOT_BRANCH, default progress-bot), --head-repo (when given)
equals --repo, REF..HEAD has no merge commit, and every commit in it that changes progress.yaml has the bot login
as git author and committer name. Git names are plain text: the real control is the platform letting only the bot
push the bot branch.

The YAML reader and the file reader are architecture_check.py's (bounded reads of regular files only).
"""
import argparse
import collections
import datetime
import hashlib
import os
import json
import re
import subprocess
import sys
import tempfile
import urllib.parse

sys.dont_write_bytecode = True   # importing a sibling script must not leave __pycache__ in a clone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import architecture_check as ac  # noqa: E402

SCHEMA = "progress/v1"
STAGES = ("not-started", "built", "works", "in-use")
TRL = {"not-started": "1-3", "built": "4-5", "works": "6-7", "in-use": "8-9"}
HILLS = ("uphill", "downhill")
RUNS = ("ci-run", "acceptance-scenario")
EVIDENCE_KEYS = {
    "pr": ("type", "url", "date", "merged", "reviewed_by"),
    "ci-run": ("type", "url", "date", "result", "scenario", "scenario_sha256"),
    "acceptance-scenario": ("type", "url", "date", "result", "scenario", "scenario_sha256"),
    "owner-confirm": ("type", "by", "date", "url"),
}
TOP_KEYS = ("schema", "product", "freshness_days", "confirm_freshness_days", "owners", "journeys")
OWNER_LOGIN_KEYS = ("github", "gitlab")   # owners: person -> {github: login, gitlab: login}
JOURNEY_KEYS = ("id", "title", "chapters", "steps", "drawio")
STEP_KEYS = ("id", "title", "blueprint", "chapter", "owner", "stage", "hill", "note", "evidence")
JOURNEY_ID = re.compile(r"^J[1-9]\d{0,2}$")
SCENARIO_ID = re.compile(r"^AS-[A-Za-z0-9][A-Za-z0-9-]{0,62}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
URL = re.compile(r"^https?://[^\s<>\"'`|]{1,500}$")
LOCAL_RUN = re.compile(r"^local:\d{4}-\d{2}-\d{2}$")   # a run on a workstation, not CI: url local:<date>
LOGIN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
# a login nobody can hold: a template word, or characters GitHub logins never have (_ and .)
PLACEHOLDER_LOGIN = re.compile(r"(?i)(^|[._-])(placeholder|example|changeme|your|login|todo|tbd|xxx)([._-]|$)")
PR_NUMBER = re.compile(r"/(?:pull|pulls|pr|merge_requests|pull-requests)/(\d{1,9})(?:[/?#]|$)")
DEFAULT_FRESHNESS = 14            # freshness_days may lower it, never raise it
DEFAULT_CONFIRM_FRESHNESS = 180   # confirm_freshness_days likewise
SCENARIO_FILES_MAX = 500

Result = collections.namedtuple("Result", "doc scenarios rows errors warnings freshness runs_verified")
Result.__new__.__defaults__ = (False,)


# --- scenarios: acceptance tests as data, owned by a human ----------------------------------------------------

def load_scenarios(folder, rel):
    """({scenario id: {"file", "sha256", "steps"}}, errors, warnings) for <folder>/*.feature. The first @AS-<id>
    tag names the scenario; @J<n>.S<n> tags name the steps it proves; sha256 is over the file's bytes."""
    scen, errors, warnings = {}, [], []
    if not os.path.isdir(folder):
        return scen, errors, warnings
    names = sorted(f for f in os.listdir(folder) if f.endswith(".feature"))
    if len(names) > SCENARIO_FILES_MAX:
        warnings.append("%s: more than %d .feature files; only the first %d are read" % (
            rel, SCENARIO_FILES_MAX, SCENARIO_FILES_MAX))
        names = names[:SCENARIO_FILES_MAX]
    for name in names:
        where = "%s/%s" % (rel, name)
        try:
            data = ac.read_file(os.path.join(folder, name), ac.FILE_MAX)
        except ac.FileRefused as e:
            warnings.append("%s %s; skipped, no run can name it" % (where, e))
            continue
        except OSError as e:
            warnings.append("%s cannot be read (%s); skipped" % (where, e.strerror or e))
            continue
        sid, steps = None, set()
        for line in ac.capped_lines(data.decode("utf-8", "replace")):
            s = line.strip()
            if not s.startswith("@"):
                continue
            for tag in s.split():
                if tag.startswith("@AS-") and sid is None and SCENARIO_ID.match(tag[1:]):
                    sid = tag[1:]
                elif ac.STEP_ID.match(tag[1:]):
                    steps.add(tag[1:])
        if not sid:
            warnings.append("%s has no @AS-<id> tag; no run can name it" % where)
        elif sid in scen:
            errors.append("%s: duplicate scenario id %s (also %s)" % (where, sid, os.path.basename(scen[sid]["file"])))
        else:
            scen[sid] = {"file": where, "sha256": hashlib.sha256(data).hexdigest(), "steps": steps,
                         "abs": os.path.join(folder, name)}
    return scen, errors, warnings


# --- rules ----------------------------------------------------------------------------------------------------

def _date(v):
    if not isinstance(v, str) or not ac.DATE_RE.match(v):
        return None
    try:
        return datetime.date.fromisoformat(v)
    except ValueError:
        return None


def _bool(v):
    return {"true": True, "false": False, True: True, False: False}.get(v) if isinstance(v, (str, bool)) else None


def _text(v):
    return v.strip() if isinstance(v, str) else ""


class Blueprints:
    """Step ids per blueprint file, read once."""

    def __init__(self, base):
        self.base, self.cache = base, {}

    def ids(self, rel):
        if rel not in self.cache:
            text = ac.read_text(os.path.join(self.base, rel))
            self.cache[rel] = None if text is None else {i for _, i in ac.blueprint_step_ids(text)[0]}
        return self.cache[rel]


def check_hill(hill):
    """(side, draft, problem)."""
    if hill is None:
        return None, False, None
    bad = "hill must be {side: uphill|downhill} with an optional draft: true"
    if not isinstance(hill, dict) or set(hill) - {"side", "draft"} or hill.get("side") not in HILLS:
        return None, False, bad
    draft = _bool(hill.get("draft", "false"))
    if draft is None:
        return None, False, bad
    return hill["side"], draft, None


def owner_problems(owners):
    """Errors in the optional owners: block, which maps each step owner to their forge logins (the owner-confirm
    verifier in CI reads it: an approval counts only from that login)."""
    if owners is None:
        return []
    bad = "progress.yaml: owners maps each owner to {github: <login>, gitlab: <login>}"
    if not isinstance(owners, dict):
        return [bad]
    out = []
    for who, v in owners.items():
        if not isinstance(v, dict) or not v or set(v) - set(OWNER_LOGIN_KEYS):
            out.append("%s (%s)" % (bad, who))
            continue
        for k, login in v.items():
            if not isinstance(login, str) or not LOGIN.match(login):
                out.append("progress.yaml: owners.%s.%s must be a login (letters, digits, . _ -), got %r" % (
                    who, k, login))
    return out


def owner_login(doc, owner, forge="github"):
    """The forge login of a step owner from the owners: block, or None."""
    owners = doc.get("owners") if isinstance(doc, dict) else None
    v = owners.get(owner) if isinstance(owners, dict) else None
    login = v.get(forge) if isinstance(v, dict) else None
    return login if isinstance(login, str) and LOGIN.match(login) else None


def evaluate(doc, scen, blueprints, today, freshness=None, allow_local=False, verifier=None):
    """(rows, errors, freshness, step ids): one row per step with the claimed and the computed stage and the reasons."""
    errors, rows, seen = [], [], set()
    if not isinstance(doc, dict):
        return rows, ["progress.yaml: the file is a mapping: schema, product, freshness_days, journeys"], \
            DEFAULT_FRESHNESS, set()
    for k in doc:
        if k not in TOP_KEYS:
            errors.append("progress.yaml: unknown top-level key %s (allowed: %s)" % (k, ", ".join(TOP_KEYS)))
    if doc.get("schema") != SCHEMA:
        errors.append("progress.yaml: schema must be %s, got %r" % (SCHEMA, doc.get("schema")))
    fresh = freshness or DEFAULT_FRESHNESS
    if freshness is None and "freshness_days" in doc:
        v = doc["freshness_days"]
        if isinstance(v, str) and v.isdigit() and 1 <= int(v) <= DEFAULT_FRESHNESS:
            fresh = int(v)
        else:
            errors.append("progress.yaml: freshness_days may only lower the default: a whole number of days, 1-%d "
                          "(got %r)" % (DEFAULT_FRESHNESS, v))
    confirm_fresh = DEFAULT_CONFIRM_FRESHNESS
    if "confirm_freshness_days" in doc:
        v = doc["confirm_freshness_days"]
        if isinstance(v, str) and v.isdigit() and 1 <= int(v) <= DEFAULT_CONFIRM_FRESHNESS:
            confirm_fresh = int(v)
        else:
            errors.append("progress.yaml: confirm_freshness_days may only lower the default: a whole number of days, "
                          "1-%d (got %r)" % (DEFAULT_CONFIRM_FRESHNESS, v))
    errors.extend(owner_problems(doc.get("owners")))
    journeys = doc.get("journeys")
    if not isinstance(journeys, list):
        errors.append("progress.yaml: journeys must be a list")
        journeys = []
    jseen = set()
    for jn, j in enumerate(journeys):
        if not isinstance(j, dict):
            errors.append("journeys[%d]: must be a mapping with id, title, steps" % jn)
            continue
        jid = j.get("id")
        if not isinstance(jid, str) or not JOURNEY_ID.match(jid):
            errors.append("journeys[%d]: journey id must look like J<n> (got %r)" % (jn, jid))
            jid = "?"
        elif jid in jseen:
            errors.append("journeys[%d]: duplicate journey id %s" % (jn, jid))
        jseen.add(jid)
        for k in j:
            if k not in JOURNEY_KEYS:
                errors.append("journey %s: unknown key %s (allowed: %s)" % (jid, k, ", ".join(JOURNEY_KEYS)))
        if "drawio" in j and drawio_path(j) is None:
            errors.append("journey %s: drawio must be a plain path inside the architecture folder to a .drawio.svg "
                          "or .drawio reading copy, outside %s/ (got %r)" % (jid, ac.PROGRESS_DIR, j.get("drawio")))
        chapters = {}
        for c in j.get("chapters") or []:
            if isinstance(c, dict) and isinstance(c.get("id"), str):
                chapters[c["id"]] = _text(c.get("title"))
            else:
                errors.append("journey %s: each chapter is a mapping with id and title" % jid)
        steps = j.get("steps")
        if not isinstance(steps, list):
            errors.append("journey %s: steps must be a list" % jid)
            steps = []
        for s in steps:
            row, e = evaluate_step(s, jid, j, chapters, scen, blueprints, today, fresh, seen, allow_local,
                                   verifier, confirm_fresh)
            errors.extend("%s: %s" % (row["id"], m) for m in e)
            rows.append(row)
    known = {r["id"] for r in rows}
    return rows, errors, fresh, known


def drawio_path(j):
    """The journey's draw.io reading copy (drawio:), when it is a safe path to one; else None."""
    v = j.get("drawio")
    if not isinstance(v, str) or not ac.safe_rel(v) or v.split("/")[0] == ac.PROGRESS_DIR:
        return None
    return v if v.endswith((".drawio.svg", ".drawio")) else None


def evaluate_step(s, jid, j, chapters, scen, blueprints, today, fresh, seen, allow_local=False, verifier=None,
                  confirm_fresh=DEFAULT_CONFIRM_FRESHNESS):
    e = []
    if not isinstance(s, dict):
        s = {}
        e.append("each step is a mapping")
    sid = s.get("id") if isinstance(s.get("id"), str) else "?"
    if not (ac.STEP_ID.match(sid) and sid.split(".")[0] == jid):
        e.append("id must look like %s.S<n>" % jid)
    if sid in seen:
        e.append("duplicate id")
    seen.add(sid)
    for k in s:
        if k not in STEP_KEYS:
            e.append("unknown key %s (allowed: %s)" % (k, ", ".join(STEP_KEYS)))
    if not _text(s.get("title")):
        e.append("title missing")
    owner = _text(s.get("owner"))
    if not owner:
        e.append("owner missing")
    declared = s.get("stage")
    if declared not in STAGES:
        e.append("stage must be one of %s" % ", ".join(STAGES))
    if s.get("chapter") is not None and s.get("chapter") not in chapters:
        e.append("chapter %r is not a chapter of %s" % (s.get("chapter"), jid))
    bp = s.get("blueprint")
    if not isinstance(bp, str) or not ac.safe_rel(bp) or not ac.BLUEPRINT_RE.match(bp):
        e.append("blueprint must name a flows/blueprint-<loop>.md file in the architecture folder")
    else:
        ids = blueprints.ids(bp)
        if ids is None:
            e.append("blueprint %s does not exist or cannot be read" % bp)
        elif sid not in ids:
            e.append("blueprint %s does not carry [%s] at the start of a message" % (bp, sid))
    side, draft, hill_problem = check_hill(s.get("hill"))
    if hill_problem:
        e.append(hill_problem)

    reasons, prs, confirms, runs = [], [], [], []
    ev = s.get("evidence")
    if ev is None:
        ev = []
    if not isinstance(ev, list):
        e.append("evidence must be a list")
        ev = []
    for k, x in enumerate(ev):
        t = x.get("type") if isinstance(x, dict) else None
        if t not in EVIDENCE_KEYS:
            e.append("evidence[%d] type must be one of %s" % (k, ", ".join(EVIDENCE_KEYS)))
            continue
        extra = sorted(set(x) - set(EVIDENCE_KEYS[t]))
        if extra:
            e.append("evidence[%d] (%s) has unknown key %s" % (k, t, ", ".join(extra)))
            continue
        d = _date(x.get("date"))
        url = x.get("url") if isinstance(x.get("url"), str) else ""
        local = t in RUNS and bool(LOCAL_RUN.match(url))
        if not (URL.match(url) or local) or not d:
            e.append("evidence[%d] (%s) needs an http(s) url (a run may instead say local:YYYY-MM-DD) and an "
                     "ISO date YYYY-MM-DD" % (k, t))
            continue
        if d > today:
            e.append("evidence[%d] (%s) dated in the future (%s)" % (k, t, d))
            continue
        if t == "pr":
            merged = _bool(x.get("merged"))
            if merged is None:
                e.append("evidence[%d] (pr) needs merged: true or false" % k)
            elif merged:
                if "reviewed_by" in x and not _text(x.get("reviewed_by")):
                    e.append("evidence[%d] (pr) reviewed_by must name the person who checked it" % k)
                    continue
                prs.append((x, d))
            else:
                reasons.append("PR %s is not merged: does not count" % x["url"])
        elif t == "owner-confirm":
            by = _text(x.get("by"))
            if not by:
                e.append("evidence[%d] (owner-confirm) needs by: <step owner>" % k)
            elif by == owner:
                confirms.append((x, d))
            else:
                reasons.append("owner-confirm by %s is not by the step owner %s: does not count" % (by, owner))
        else:
            if x.get("result") not in ("pass", "fail"):
                e.append("evidence[%d] (%s) result must be pass or fail" % (k, t))
                continue
            sha = x.get("scenario_sha256")
            if sha is not None and (not isinstance(sha, str) or not SHA256.match(sha)):
                e.append("evidence[%d] (%s) scenario_sha256 must be 64 lowercase hex digits" % (k, t))
                continue
            runs.append((x, d, local))

    considered = {}   # scenario id -> its runs on this step (pass or fail, any age, any hash)
    for x, d, local in runs:
        what, sc = "%s %s" % (x["type"], d), x.get("scenario")
        if not sc:
            reasons.append("%s has no scenario id: does not count" % what)
        elif sc not in scen:
            reasons.append("%s names %s, which has no .feature file: does not count" % (what, sc))
        elif sid not in scen[sc]["steps"]:
            reasons.append("%s names %s, which does not tag @%s: does not count" % (what, sc, sid))
        else:
            considered.setdefault(sc, []).append((x, d, local))
    checked = {}

    def problem(x, d, local):
        """None when this run is usable evidence (the current scenario, CI or --allow-local, confirmed by the
        platform API when runs are verified), else why not."""
        key = id(x)
        if key not in checked:
            sc = scen[x["scenario"]]
            if not x.get("scenario_sha256"):
                why = "it has no scenario_sha256"
            elif x["scenario_sha256"] != sc["sha256"]:
                why = "its scenario_sha256 does not match %s now (the scenario changed since the run; re-run it)" % (
                    sc["file"])
            elif local and not allow_local:
                why = "it is a local run (%s), not CI (--allow-local counts it)" % x["url"]
            elif verifier is not None and local:
                why = "it is a local run, which the platform API cannot confirm"
            elif verifier is not None:
                why = verifier.check(x, d, (sc.get("abs"), x["scenario_sha256"]))
                why = why and "it is not confirmed by the platform API: %s" % why
            else:
                why = None
            checked[key] = why
        return checked[key]

    # The NEWEST run of each scenario decides that scenario; older runs never show through a newer one. A newest
    # run that failed, cannot be confirmed (deleted on the platform, API error), is local, or ran another version of
    # the .feature withholds works. On the same day a failure sorts after a pass (the failure is the newer one).
    good, blocked = [], False
    for sc in sorted(considered):
        cands = sorted(considered[sc], key=lambda c: (c[1], c[0].get("result") != "pass"))
        x, d, local = cands[-1]
        what = "%s %s (%s) of %s" % (x["type"], d, x["url"], sc)
        why = problem(x, d, local)
        if why:
            blocked = True
            reasons.append("the newest run %s does not count: %s; it withholds works and older runs of %s do not "
                           "show through it" % (what, why, sc))
        elif x.get("result") != "pass":
            blocked = True
            reasons.append("the newest run %s result is %r, not pass: the latest run of %s failed, which supersedes "
                           "any earlier pass" % (what, x.get("result"), sc))
        elif (today - d).days > fresh:
            reasons.append("the newest run %s is %d days old (> %d)" % (what, (today - d).days, fresh))
        else:
            since = d   # the first pass of the unbroken run of usable passes that ends with the newest run
            for y, yd, yl in reversed(cands[:-1]):
                if y.get("result") != "pass" or problem(y, yd, yl):
                    break
                since = yd
            good.append((x, d, since))
    works = bool(good) and not blocked
    good.sort(key=lambda g: g[1])
    in_use_confirms = []
    if works and confirms:
        since = max(g[2] for g in good)   # works from the day the last scenario started its unbroken passes
        for x, d in confirms:
            if d < since:
                reasons.append("owner-confirm %s is older than the first passing run (%s) that makes the step "
                               "works: it does not count for in-use; the owner confirms again" % (d, since))
            elif (today - d).days > confirm_fresh:
                reasons.append("owner-confirm %s is %d days old (> confirm_freshness_days %d): it does not count "
                               "for in-use" % (d, (today - d).days, confirm_fresh))
            else:
                in_use_confirms.append((x, d))
    in_use = works and bool(in_use_confirms)
    built = bool(prs) or bool(confirms) or works
    stage = "in-use" if in_use else "works" if works else "built" if built else "not-started"
    if declared in STAGES and declared != stage:
        up = STAGES.index(stage) > STAGES.index(declared)
        reasons.insert(0, "declared %s, evidence supports %s (%s)" % (
            declared, stage, "auto-upgrade" if up else "auto-downgrade"))
        if declared == "in-use" and not in_use_confirms:
            reasons.append("in-use needs an owner-confirm by the step owner, dated on or after the passing run")
    if stage in ("not-started", "built") and s.get("hill") is None:
        e.append("hill {side: uphill|downhill} is required until the step works")
    open_hill = stage in ("not-started", "built")
    unreviewed = [x for x, d in prs if not _text(x.get("reviewed_by"))]
    # built rests on PRs nobody has checked against the step: no reviewed PR and no owner-confirm
    built_unreviewed = stage == "built" and bool(prs) and not confirms and len(unreviewed) == len(prs)
    row = {
        "id": sid, "journey": jid, "journey_title": _text(j.get("title")), "chapter": s.get("chapter"),
        "chapter_title": chapters.get(s.get("chapter"), ""), "title": _text(s.get("title")),
        "blueprint": bp if isinstance(bp, str) else None, "drawio": drawio_path(j), "owner": owner,
        "declared": declared, "stage": stage, "trl": TRL[stage],
        "stage_label": stage + (" (unreviewed)" if built_unreviewed else ""),
        "unreviewed_prs": [x["url"] for x in unreviewed],
        "hill": side if open_hill else None, "hill_draft": draft if open_hill and side else False,
        "note": _text(s.get("note")),
        "prs": [dict(x, date=str(d)) for x, d in prs],
        "last_run": dict(good[-1][0], date=str(good[-1][1])) if works else None,
        "confirm": _latest(in_use_confirms or confirms),
        "scenarios": sorted(k for k, v in scen.items() if sid in v["steps"]),
        "reasons": reasons,
    }
    return row, e


def _latest(entries):
    """The newest (entry, date) as a dict with an ISO date, or None."""
    if not entries:
        return None
    x, d = max(entries, key=lambda c: c[1])
    return dict(x, date=str(d))


# --- run verification against the platform API ----------------------------------------------------------------

GH_RUN = re.compile(r"^https://(?P<host>[^/]+)/(?P<repo>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)"
                    r"/actions/runs/(?P<id>\d{1,20})(?:/attempts/\d{1,4})?/?$")
GL_RUN = re.compile(r"^https://(?P<host>[^/]+)/(?P<path>[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*)"
                    r"/-/(?P<kind>pipelines|jobs)/(?P<id>\d{1,20})/?$")
GH_EVENTS = ("push", "schedule", "workflow_dispatch")
WORKFLOW_PATH = re.compile(r"^\.github/workflows/[A-Za-z0-9_.-]{1,200}\.ya?ml$")
API_OUT_MAX = 4 << 20


class RunVerifier:
    """Asks the platform API whether a run in the evidence happened: GitHub through `gh api` (GH_TOKEN), GitLab
    through curl (PROGRESS_READ_TOKEN, else PROGRESS_BOT_TOKEN, as PRIVATE-TOKEN; else CI_JOB_TOKEN). check()
    returns None when the run is confirmed, else the reason. Answers are cached per run and per commit.

    GitHub: an Actions run of this repository whose workflow file is workflow_path (.github/workflows/<file>; and
    whose name is workflow when given), conclusion success, a push/schedule/manual run on the default branch, its
    commit on that branch, started (run_started_at) within a day of the evidence date. GitLab: a JOB of this project
    named job, status success, on the default branch, not for a merge request, started (started_at) within a day.
    Both: the scenario's .feature file at the run's commit (git show <sha>:<path>, from the local clone; nothing is
    fetched) has the recorded scenario_sha256. A commit the clone does not have is unverifiable: the run does not
    count."""

    def __init__(self, platform, repo, workflow=None, default_branch=None, server_url=None, api_url=None,
                 workflow_path=None, job=None):
        self.platform, self.repo, self.workflow = platform, (repo or "").strip(), (workflow or "").strip()
        self.workflow_path = (workflow_path or "").strip()
        self.job = (job or "").strip()
        self.default = (default_branch or "").strip() or None
        self.host = urllib.parse.urlparse(server_url or ("https://github.com" if platform == "github" else "")
                                          ).netloc.lower()
        self.api_url = (api_url or "").rstrip("/")
        self.cache = {}

    def problem(self):
        """What is missing to verify at all, or None."""
        if self.platform not in ("github", "gitlab"):
            return "--platform must be github or gitlab"
        if not self.repo:
            return "--repo (GITHUB_REPOSITORY or CI_PROJECT_PATH) is needed"
        if self.platform == "github" and not WORKFLOW_PATH.match(self.workflow_path):
            return ("--acceptance-workflow-path (PROGRESS_ACCEPTANCE_WORKFLOW_PATH) is needed: the file of the "
                    "workflow that runs the scenarios, .github/workflows/<file>.yml")
        if self.platform == "gitlab" and not self.api_url:
            return "--api-url (CI_API_V4_URL) is needed"
        if self.platform == "gitlab" and not self.job:
            return "--acceptance-job (PROGRESS_ACCEPTANCE_JOB) is needed: the name of the job that runs the scenarios"
        return None

    def check(self, x, d, feature=None):
        """None when the run is confirmed, else the reason. feature: (absolute path of the scenario's .feature
        file, the scenario_sha256 the run recorded); the file at the run's commit must have that hash."""
        key = (x.get("url"), str(d), x.get("result"), feature)
        if key not in self.cache:
            try:
                why, sha, default = (self._github if self.platform == "github" else self._gitlab)(
                    x["url"], d, x.get("result"))
                if not why:
                    if not feature or not feature[0]:
                        why = "no scenario file to check the run against"
                    else:
                        why = (self._feature_at(sha, feature[0], feature[1]) or
                               self._on_first_parent(sha, default, os.path.dirname(feature[0])))
                self.cache[key] = why
            except ApiError as e:
                self.cache[key] = str(e)
        return self.cache[key]

    def _on_first_parent(self, sha, default, folder):
        """None when commit sha is on the first-parent history of the default branch in the local clone (a commit
        the branch itself pointed at, not one merged in from another branch), else the reason. The branch is
        refs/remotes/origin/<default>, else refs/heads/<default>; nothing is fetched."""
        if not re.match(r"^[0-9a-f]{40}$", sha or ""):
            return "the API gives no commit for the run"
        ref = None
        for cand in ("refs/remotes/origin/%s" % default, "refs/heads/%s" % default):
            if _git(folder, "rev-parse", "-q", "--verify", cand + "^{commit}") is not None:
                ref = cand
                break
        if ref is None:
            return ("the default branch %s is not in this clone (fetch it as origin/%s): the run's commit cannot be "
                    "checked" % (default, default))
        out = _git(folder, "rev-list", "--first-parent", ref)
        if out is None:
            return "git rev-list --first-parent %s failed: the run's commit cannot be checked" % ref
        if sha not in out.split():
            return ("its commit %s is not on the first-parent history of %s (a commit merged in from another branch "
                    "or a tag, not one the default branch pointed at)" % (sha[:12], default))
        return None

    def _feature_at(self, sha, path, want):
        """None when <path> at commit sha has sha256 want, else the reason (git, local clone only)."""
        if not path or not re.match(r"^[0-9a-f]{40}$", sha or ""):
            return "the API gives no commit for the run, so the scenario it ran cannot be checked"
        folder, name = os.path.split(path)
        try:
            ok = subprocess.run(["git", "-C", folder, "cat-file", "-e", sha + "^{commit}"], capture_output=True,
                                timeout=60)
            if ok.returncode != 0:
                return ("its commit %s is not in this clone (nothing is fetched; clone with full history): the "
                        "scenario it ran is unverifiable" % sha[:12])
            r = subprocess.run(["git", "-C", folder, "show", "%s:./%s" % (sha, name)], capture_output=True,
                               timeout=60)
        except (OSError, subprocess.SubprocessError) as e:
            return "git cannot run (%s): the scenario it ran is unverifiable" % e
        if r.returncode != 0 or len(r.stdout) > ac.FILE_MAX:
            return "%s does not exist at its commit %s: the scenario it ran is unverifiable" % (name, sha[:12])
        if hashlib.sha256(r.stdout).hexdigest() != want:
            return ("%s at its commit %s does not have the recorded scenario_sha256: the evidence does not describe "
                    "what ran" % (name, sha[:12]))
        return None

    # GitHub ----------------------------------------------------------------------------------------------------
    def _gh(self, path, want=dict):
        if path not in self.cache:
            host = ["--hostname", self.host] if self.host and self.host != "github.com" else []   # GHES
            try:
                r = subprocess.run(["gh", "api"] + host + [path], capture_output=True, text=True, timeout=120)
            except (OSError, subprocess.SubprocessError) as e:
                raise ApiError("gh api cannot run (%s)" % e)
            if r.returncode != 0:
                raise ApiError("gh api %s failed (exit %d: %s)" % (path, r.returncode, ac.short(r.stderr.strip(), 120)))
            self.cache[path] = _json(r.stdout, want)
        return self.cache[path]

    def _github(self, url, d, result="pass"):
        m = GH_RUN.match(url)
        if not m:
            return "the url is not a GitHub Actions run (https://<host>/<owner>/<repo>/actions/runs/<id>)", None, None
        if self.host and m.group("host").lower() != self.host:
            return "the run is on %s, not %s" % (m.group("host"), self.host), None, None
        if m.group("repo").lower() != self.repo.lower():
            return "the run belongs to %s, not this repository %s" % (m.group("repo"), self.repo), None, None
        run = self._gh("repos/%s/actions/runs/%s" % (self.repo, m.group("id")))
        full = ((run.get("repository") or {}).get("full_name") or "")
        head_repo = ((run.get("head_repository") or {}).get("full_name") or "")
        default = self.default or str(self._gh("repos/%s" % self.repo).get("default_branch") or "")
        if full.lower() != self.repo.lower() or head_repo.lower() != self.repo.lower():
            return "the API run belongs to %s (head %s), not %s" % (full or "?", head_repo or "?", self.repo), None, None
        path = str(run.get("path") or "").split("@", 1)[0]
        if path != self.workflow_path:
            return "its workflow file %r is not the acceptance workflow %r" % (path, self.workflow_path), None, None
        if self.workflow and run.get("name") != self.workflow:
            return "workflow %r is not the acceptance workflow %r" % (run.get("name"), self.workflow), None, None
        want = "success" if result == "pass" else "failure"
        if run.get("conclusion") != want:
            return "its conclusion is %r, not %s" % (run.get("conclusion"), want), None, None
        if run.get("event") not in GH_EVENTS:
            return "it ran for a %r event, not a push, schedule or manual run" % run.get("event"), None, None
        if not default or run.get("head_branch") != default:
            return "it ran on %r, not the default branch %r" % (run.get("head_branch"), default), None, None
        # head_branch is a bare name: a run on a TAG named like the default branch looks the same
        tags = self._gh("repos/%s/git/matching-refs/tags/%s" % (self.repo, urllib.parse.quote(default, safe="")),
                        want=list)
        if any(isinstance(t, dict) and t.get("ref") == "refs/tags/" + default for t in tags):
            return ("a tag named %r exists, so a run on %r may have run on that tag, not the branch" % (
                default, default)), None, None
        why = _date_matches(d, run, ("run_started_at",))
        if why:
            return why, None, None
        sha = str(run.get("head_sha") or "")
        if not re.match(r"^[0-9a-f]{40}$", sha):
            return "the run has no head commit", None, None
        return None, sha, default

    # GitLab ----------------------------------------------------------------------------------------------------
    def _gl(self, path):
        if path in self.cache:
            return self.cache[path]
        token = os.environ.get("PROGRESS_READ_TOKEN") or os.environ.get("PROGRESS_BOT_TOKEN")
        header = "PRIVATE-TOKEN: %s" % token if token else (
            "JOB-TOKEN: %s" % os.environ["CI_JOB_TOKEN"] if os.environ.get("CI_JOB_TOKEN") else None)

        def q(v):
            return '"%s"' % v.replace("\\", "\\\\").replace('"', '\\"')
        config = "url = %s\n" % q(self.api_url + path) + ("header = %s\n" % q(header) if header else "")
        try:   # the token goes through stdin (curl --config -), never through an argument
            r = subprocess.run(["curl", "-sS", "--fail", "--max-time", "60", "--max-filesize", str(API_OUT_MAX),
                                "--config", "-"], input=config, capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.SubprocessError) as e:
            raise ApiError("curl cannot run (%s)" % e)
        if r.returncode != 0:
            raise ApiError("GitLab API %s failed (curl exit %d: %s)" % (path, r.returncode,
                                                                       ac.short(r.stderr.strip(), 120)))
        self.cache[path] = _json(r.stdout)
        return self.cache[path]

    def _gitlab(self, url, d, result="pass"):
        m = GL_RUN.match(url)
        if not m:
            return "the url is not a GitLab job (https://<host>/<group>/<project>/-/jobs/<id>)", None, None
        if self.host and m.group("host").lower() != self.host:
            return "the run is on %s, not %s" % (m.group("host"), self.host), None, None
        if m.group("path").lower() != self.repo.lower():
            return "the run belongs to %s, not this project %s" % (m.group("path"), self.repo), None, None
        if m.group("kind") != "jobs":
            return ("it is a pipeline, not the acceptance job: a pipeline is green when any job set passes, so "
                    "evidence names the job (https://<host>/<group>/<project>/-/jobs/<id>)"), None, None
        proj = "/projects/%s" % urllib.parse.quote(self.repo, safe="")
        job = self._gl("%s/jobs/%s" % (proj, m.group("id")))
        default = self.default or str(self._gl(proj).get("default_branch") or "")
        pipe = job.get("pipeline") if isinstance(job.get("pipeline"), dict) else {}
        if job.get("name") != self.job:
            return "job %r is not the acceptance job %r" % (job.get("name"), self.job), None, None
        want = "success" if result == "pass" else "failed"
        if job.get("status") != want:
            return "its status is %r, not %s" % (job.get("status"), want), None, None
        if job.get("tag") is not False:
            return "it is a tag job (or the API does not say it is not): only branch jobs count", None, None
        if not default or job.get("ref") != default or (pipe.get("ref") not in (None, default)):
            return "it ran on %r, not the default branch %r" % (job.get("ref"), default), None, None
        if pipe.get("source") in ("merge_request_event", "external_pull_request_event"):
            return "it ran for a merge request", None, None
        why = _date_matches(d, job, ("started_at",))
        if why:
            return why, None, None
        sha = str((job.get("commit") or {}).get("id") or pipe.get("sha") or "")
        return None, sha, default


class ApiError(Exception):
    pass


def _json(text, want=dict):
    if len(text) > API_OUT_MAX:
        raise ApiError("the API answer is larger than %d bytes" % API_OUT_MAX)
    try:
        v = json.loads(text)
    except ValueError:
        raise ApiError("the API answer is not JSON")
    if not isinstance(v, want):
        raise ApiError("the API answer is not %s" % ("an object" if want is dict else "a list"))
    return v


def _date_matches(d, run, keys):
    """None when the evidence date is within one day of one of the run's timestamps, else the reason."""
    days = [_date(str(run.get(k) or "")[:10]) for k in keys]
    days = [x for x in days if x]
    if not days:
        return "the API gives no date for the run"
    if any(abs((d - x).days) <= 1 for x in days):
        return None
    return "the evidence date %s is not the run's date (%s)" % (d, days[0])


# --- pull request guard: run evidence is the ingest bot's alone -------------------------------------------------

def run_entries(doc):
    """[(step id, entry as a sorted tuple)] of ci-run and acceptance-scenario evidence, in file order."""
    out = []
    for j in (doc.get("journeys") or []) if isinstance(doc, dict) else []:
        for s in (j.get("steps") or []) if isinstance(j, dict) else []:
            if not isinstance(s, dict) or not isinstance(s.get("evidence"), list):
                continue
            for x in s["evidence"]:
                if isinstance(x, dict) and x.get("type") in RUNS:
                    out.append((str(s.get("id")), tuple(sorted((str(k), str(v)) for k, v in x.items()))))
    return out


def added_runs(old, new):
    """Run entries in new that are not in old (a multiset): added or edited."""
    left = run_entries(old)
    out = []
    for k in run_entries(new):
        if k in left:
            left.remove(k)
        else:
            out.append(k)
    return out


def removed_runs(old, new):
    """Run entries in old that are not in new (a multiset): removed or edited."""
    return added_runs(new, old)


def _days(doc, key, default):
    v = doc.get(key) if isinstance(doc, dict) else None
    return int(v) if isinstance(v, str) and v.isdigit() else default


def history_problems(old, new):
    """Errors for any PR, the bot's included: the run history is append-only, freshness may not be loosened, and a
    step's owner may not change to someone whose owner-confirm is already on the step."""
    errors = []
    for sid, entry in removed_runs(old, new):
        e = dict(entry)
        errors.append("%s: this PR removes or rewrites run evidence (%s %s %s %s); the run history of a step is "
                      "append-only (a newer run decides, so removing one could bring an older pass back)" % (
                          sid, e.get("type"), e.get("date"), e.get("result"), e.get("url")))
    for key, default in (("freshness_days", DEFAULT_FRESHNESS), ("confirm_freshness_days", DEFAULT_CONFIRM_FRESHNESS)):
        was, now = _days(old, key, default), _days(new, key, default)
        if now > was:
            errors.append("progress.yaml: this PR loosens %s from %d to %d days (or removes it); it may only be "
                          "lowered" % (key, was, now))
    import progress_confirm as pcf
    before, after = pcf.steps(old if isinstance(old, dict) else {}), pcf.steps(new if isinstance(new, dict) else {})
    for sid, s in sorted(after.items()):
        b = before.get(sid)
        owner, was = _text(s.get("owner")), _text(b.get("owner")) if b else ""
        if not b or owner == was:
            continue
        old_by = {_text(x.get("by")) for x in (b.get("evidence") if isinstance(b.get("evidence"), list) else [])
                  if isinstance(x, dict) and x.get("type") == "owner-confirm"}
        if owner in old_by:
            errors.append("%s: this PR changes the owner from %s to %s, who already has an owner-confirm on the step "
                          "from before; that confirm would count again. Remove it in the same PR, or keep the "
                          "owner" % (sid, was or "(none)", owner))
    return errors


def pr_guard(root, rel, base, new_doc, author, branch, head_repo, repo, bot_login, bot_branch):
    """(errors, notes) for a PR against base. Any PR: removing or rewriting run evidence (append-only), loosening
    freshness_days or confirm_freshness_days, or making an earlier owner-confirm count again by changing the owner
    is an error. Run evidence the PR adds is an error unless the PR is the ingest bot's: its author is the bot
    login, its branch the bot branch of this repository (not a fork), base..HEAD has no merge commit, and every
    commit that changes progress.yaml has the bot login as git author and committer name. Git names are plain
    text anyone can set: the protection is the platform's (only the bot may push the bot branch)."""
    import progress_confirm as pcf   # it imports this module; loaded only here
    if not base or base.startswith("-"):
        return ["--base must be a ref or commit"], []
    try:
        old = pcf.base_doc(root, rel, base)
    except pcf.Failed as e:
        return [str(e)], []
    new_doc = new_doc if isinstance(new_doc, dict) else {}
    errors = history_problems(old, new_doc)
    added = added_runs(old, new_doc)
    if not added:
        return errors, ["this change adds no run evidence"]
    bot_login = (bot_login or "").strip()
    why = None
    if not bot_login:
        why = "no bot login is set (PROGRESS_BOT_LOGIN: a GitHub App's <app-slug>[bot], or the GitLab bot user)"
    elif not author or author.lower() != bot_login.lower():
        why = "its author %s is not the bot %s" % (author or "?", bot_login)
    elif branch != bot_branch:
        why = "its branch %s is not the bot branch %s" % (branch or "?", bot_branch)
    elif head_repo and repo and head_repo.lower() != repo.lower():
        why = "it comes from the repository %s, not %s (a fork is never the bot)" % (head_repo, repo)
    else:
        why = foreign_commits(root, base, rel, bot_login)
    if not why:
        return errors, ["%d run evidence entries from the ingest bot (%s, branch %s, every commit by the bot)" % (
            len(added), author, branch)]
    for sid, entry in added:
        e = dict(entry)
        errors.append("%s: this PR adds or edits run evidence (%s %s %s); only the ingest bot writes runs, and %s" % (
            sid, e.get("type"), e.get("date"), e.get("url"), why))
    return errors, []


def foreign_commits(root, base, rel, bot_login):
    """None when base..HEAD holds no merge commit, at least one commit changes rel (relative to root), and every
    such commit has bot_login as git author and committer name; else the reason."""
    prefix = _git(root, "rev-parse", "--show-prefix")
    if prefix is None:
        return "its commits cannot be read (not a git checkout)"
    merges = _git(root, "rev-list", "--merges", "%s..HEAD" % base)
    if merges is None:
        return "its commits cannot be read (git rev-list %s..HEAD failed)" % base
    if merges.split():
        return ("it holds merge commits (%s): the bot makes one plain commit, and a merge can change the file "
                "without showing in a per-commit check" % ", ".join(h[:12] for h in merges.split()[:5]))
    log = _git(root, "log", "--format=%H%x09%an%x09%cn", "%s..HEAD" % base, "--", ":(top)" + prefix.strip() + rel)
    if log is None:
        return "its commits cannot be read (git log %s..HEAD failed)" % base
    rows = [l.split("\t") for l in log.splitlines() if l.strip()]
    if not rows:
        return "no commit in %s..HEAD changes %s" % (base, rel)
    bad = ["%s by %s (committer %s)" % (h[:12], an, cn) for h, an, cn in rows
           if an.lower() != bot_login.lower() or cn.lower() != bot_login.lower()]
    if bad:
        return "commits not by the bot %s change it: %s" % (bot_login, "; ".join(bad[:5]))
    return None


def _git(folder, *args):
    try:
        r = subprocess.run(["git", "-C", folder] + list(args), capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


# --- writing generated files -----------------------------------------------------------------------------------

class UnsafeWrite(Exception):
    """A destination this module will not write through."""


def write_text_safe(path, text):
    """Write text to path atomically without following a symlink: a temporary file from tempfile.mkstemp in the
    same folder, then os.replace. Refuses (UnsafeWrite) when path or its folder is a symlink, or path is not a
    regular file. The new file gets the old file's mode, else 0666 minus the umask."""
    folder = os.path.dirname(os.path.abspath(path))
    if os.path.islink(folder):
        raise UnsafeWrite("%s is a symlink; refusing to write %s through it" % (folder, os.path.basename(path)))
    os.makedirs(folder, exist_ok=True)
    mode = None
    if os.path.lexists(path):
        st = os.lstat(path)
        import stat
        if stat.S_ISLNK(st.st_mode):
            raise UnsafeWrite("%s is a symlink; refusing to write through it" % path)
        if not stat.S_ISREG(st.st_mode):
            raise UnsafeWrite("%s is not a regular file" % path)
        mode = st.st_mode & 0o777
    if mode is None:
        umask = os.umask(0)
        os.umask(umask)
        mode = 0o666 & ~umask
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if os.path.lexists(tmp):
            os.unlink(tmp)
        raise


# --- load -----------------------------------------------------------------------------------------------------

def load(base, today, adir=ac.ARCH_DIR, allow_local=False, verifier=None):
    """Result for the architecture folder base (absolute). allow_local: local runs (url local:<date>) count.
    verifier: a RunVerifier; runs it does not confirm do not count (None: runs are not verified)."""
    prel = "%s/%s" % (adir, ac.PROGRESS_DIR)
    path = os.path.join(base, ac.PROGRESS_DIR, "progress.yaml")
    if not os.path.lexists(path):
        return Result(None, {}, [], ["%s/progress.yaml not found" % prel], [], DEFAULT_FRESHNESS)
    try:
        docs = ac.parse_structured(path, ac.read_file(path, ac.FILE_MAX))
    except ac.FileRefused as e:
        return Result(None, {}, [], ["%s/progress.yaml %s; refused, not read" % (prel, e)], [], DEFAULT_FRESHNESS)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        return Result(None, {}, [], ["%s/progress.yaml cannot be read: %s" % (prel, e)], [], DEFAULT_FRESHNESS)
    doc = docs[0] if docs else None
    scen, errors, warnings = load_scenarios(os.path.join(base, ac.PROGRESS_DIR, "scenarios"), prel + "/scenarios")
    rows, e2, fresh, known = evaluate(doc, scen, Blueprints(base), today, allow_local=allow_local, verifier=verifier)
    for r in rows:
        if ac.PLACEHOLDER.fullmatch(r["owner"] or ""):
            warnings.append("%s: owner %s is a template placeholder; name the person who answers for the step" % (
                r["id"], r["owner"]))
    for r in rows:
        for url in r["unreviewed_prs"]:
            warnings.append("%s: PR %s is unreviewed (no reviewed_by): a human checks that it implements the step "
                            "as defined, then adds reviewed_by" % (r["id"], pr_label(url, None)))
    owners = doc.get("owners") if isinstance(doc, dict) else None
    if isinstance(owners, dict):
        for who, v in owners.items():
            for forge, login in (v.items() if isinstance(v, dict) else ()):
                if isinstance(login, str) and LOGIN.match(login) and placeholder_login(login, forge):
                    warnings.append("owners.%s.%s %s is a placeholder login: no owner-confirm can be verified until "
                                    "the real login is set (a public project sets it before release)" % (
                                        who, forge, login))
        for o in sorted({r["owner"] for r in rows if r["owner"]} - set(owners)):
            warnings.append("owner %s has no entry in owners:; CI cannot verify an owner-confirm by them" % o)
    for sc in sorted(scen):
        for sid in sorted(scen[sc]["steps"] - known):
            warnings.append("%s tags @%s, which is not a step in progress.yaml" % (scen[sc]["file"], sid))
    return Result(doc, scen, rows, errors + e2, warnings, fresh, verifier is not None)


def placeholder_login(login, forge="github"):
    """True for a login no real account holds: a template word, or _ or . in a GitHub login."""
    return bool(PLACEHOLDER_LOGIN.search(login)) or (forge == "github" and bool(re.search(r"[._]", login)))


def pr_number(url):
    """The PR or MR number in a forge URL (.../pull/41, .../merge_requests/41), or None."""
    m = PR_NUMBER.search(url or "")
    return int(m.group(1)) if m else None


def pr_label(url, date):
    """'#41 (2026-11-20)' for a PR evidence entry; 'PR (2026-11-20)' when the URL has no number."""
    n = pr_number(url)
    head = "#%d" % n if n is not None else "PR"
    return "%s (%s)" % (head, date) if date else (head if n is not None else url)


def counts(rows):
    c = {k: 0 for k in STAGES}
    for r in rows:
        c[r["stage"]] += 1
    return c


def report(res, today):
    rows = res.rows
    product = res.doc.get("product") if isinstance(res.doc, dict) else None
    print("progress %s as of %s: %d steps (freshness %d days)" % (product or "", today, len(rows), res.freshness))
    c = counts(rows)
    print("  " + "  ".join("%s %d (TRL %s)" % (k, c[k], TRL[k]) for k in STAGES))
    for jid in sorted({r["journey"] for r in rows}):
        rs = [r for r in rows if r["journey"] == jid]
        cc = counts(rs)
        up = sum(1 for r in rs if r["hill"] == "uphill")
        print("  %s %-38s %s  uphill=%d" % (jid, ac.short(rs[0]["journey_title"], 36),
                                            " ".join("%s=%d" % (k, cc[k]) for k in STAGES), up))
    for sc, v in sorted(res.scenarios.items()):
        ok = sum(1 for r in rows if r["id"] in v["steps"] and r["stage"] in ("works", "in-use"))
        print("  scenario %s: tags %d steps, %d proven (works or better)" % (sc, len(v["steps"]), ok))
    changed = [r for r in rows if r["declared"] != r["stage"]]
    print("stage changes: %d" % len(changed))
    for r in changed:
        print("  %s: %s" % (r["id"], "; ".join(r["reasons"])))
    for r in rows:
        if r["declared"] == r["stage"]:
            for m in r["reasons"]:
                print("  %s: note: %s" % (r["id"], m))
    for w in res.warnings:
        print("WARN  " + w)
    for x in res.errors:
        print("ERROR " + x)
    print("progress: %d errors, %d warnings, %d stage changes" % (len(res.errors), len(res.warnings), len(changed)))


# --- selftest: the rules against a built-in fixture -----------------------------------------------------------

SELFTEST_FEATURE = ("@AS-J1-001\nFeature: AS-J1-001 selftest\n"
                    "  @J1.S1 @J1.S2 @J1.S3 @J1.S4 @J1.S5 @J1.S6 @J1.S9 @J1.S11 @J1.S12 @J1.S13 @J1.S17 @J1.S18\n"
                    "  Scenario: tagged steps\n    Then nothing\n")


def _selftest_cases(sha):
    def pr(date="2026-11-01", merged="true"):
        return [("type", "pr"), ("url", "https://example.invalid/pr"), ("date", date), ("merged", merged)]

    def run(kind="acceptance-scenario", date="2026-11-29", result="pass", scenario="AS-J1-001", h=sha,
            url="https://example.invalid/run"):
        e = [("type", kind), ("url", url), ("date", date), ("result", result)]
        return e + ([("scenario", scenario)] if scenario else []) + ([("scenario_sha256", h)] if h else [])

    def ok(by="alice", date="2026-11-30"):
        return [("type", "owner-confirm"), ("by", by), ("date", date), ("url", "https://example.invalid/pr")]
    # (id, claimed, hill, evidence, expected stage, expected error)
    return [
        ("J1.S1", "works", None, [pr(), run(date="2026-11-25")], "works", False),
        ("J1.S2", "works", "downhill", [pr(), run("ci-run", date="2026-11-10")], "built", False),
        ("J1.S3", "works", "uphill", [pr(), run("ci-run", scenario=None)], "built", False),
        ("J1.S4", "in-use", None, [run()], "works", False),
        ("J1.S5", "in-use", None, [run(), ok()], "in-use", False),
        ("J1.S6", "works", "downhill", [pr(), run(result="fail")], "built", False),
        ("J1.S7", "built", "uphill", [], "not-started", False),
        ("J1.S8", "works", None, [pr(), run()], "built", True),
        ("J1.S9", "not-started", "uphill", [run(date="2026-11-30")], "works", False),
        ("J1.S10", "built", "uphill", [pr(), run(scenario="AS-J1-404")], "built", False),
        ("J1.S11", "works", "uphill", [pr(), run(h="0" * 64)], "built", False),
        ("J1.S12", "works", "uphill", [pr(), run(h=None)], "built", False),
        ("J1.S13", "in-use", None, [run(), ok(by="mallory")], "works", False),
        ("J1.S14", "built", "uphill", [pr(date="2026-12-05")], "not-started", True),
        ("J1.S15", "built", "uphill", [pr(merged="false")], "not-started", False),
        ("J1.S16", "built", "uphill", [ok()], "built", False),
        ("J1.S17", "works", "uphill", [pr(), run(url="local:2026-11-29")], "built", False),
        ("J1.S18", "in-use", None, [ok(date="2026-11-20"), run()], "works", False),   # confirm before the run
    ]


def selftest():
    sha = hashlib.sha256(SELFTEST_FEATURE.encode()).hexdigest()
    cases = _selftest_cases(sha)
    with tempfile.TemporaryDirectory() as tmp:
        base = os.path.join(tmp, *ac.ARCH_DIR.split("/"))
        os.makedirs(os.path.join(base, "flows"))
        os.makedirs(os.path.join(base, ac.PROGRESS_DIR, "scenarios"))
        with open(os.path.join(base, "flows", "blueprint-selftest.md"), "w", encoding="utf-8") as f:
            f.write("```mermaid\nsequenceDiagram\n" + "".join(
                "    A->>B: [%s] step [built]\n" % c[0] for c in cases) + "```\n")
        with open(os.path.join(base, ac.PROGRESS_DIR, "scenarios", "AS-J1-001.feature"), "wb") as f:
            f.write(SELFTEST_FEATURE.encode())
        y = ["schema: progress/v1", "product: selftest", "journeys:", "  - id: J1", "    title: selftest",
             "    steps:"]
        for sid, claimed, hill, ev, _, _ in cases:
            y += ["      - id: " + sid, "        title: step", "        blueprint: flows/blueprint-selftest.md",
                  "        owner: alice", "        stage: " + claimed]
            if hill:
                y.append("        hill: {side: %s}" % hill)
            y.append("        evidence:" + ("" if ev else " []"))
            for e in ev:
                y += [("          - " if i == 0 else "            ") + "%s: %s" % kv for i, kv in enumerate(e)]
        with open(os.path.join(base, ac.PROGRESS_DIR, "progress.yaml"), "w", encoding="utf-8") as f:
            f.write("\n".join(y) + "\n")
        res = load(base, datetime.date(2026, 11, 30))
    got = {r["id"]: r for r in res.rows}
    erred = {x.split(":")[0] for x in res.errors}
    bad = 0
    for sid, _, _, _, want, want_err in cases:
        r = got[sid]
        ok = r["stage"] == want and (sid in erred) == want_err
        bad += not ok
        print("%s %s: declared %s -> %s (want %s)%s %s" % (
            "PASS" if ok else "FAIL", sid, r["declared"], r["stage"], want,
            " error expected" if want_err else "", "; ".join(r["reasons"])))
    stray = erred - {c[0] for c in cases if c[5]}
    for x in sorted(stray):
        bad += 1
        print("FAIL unexpected error: %s" % x)
    print("selftest:", "OK" if not bad else "%d failed" % bad)
    return 1 if bad else 0


# --- command line ---------------------------------------------------------------------------------------------

def utc_today():
    """Today in UTC: the default --today, the same day as progress_ingest.py's default --date on every host."""
    return datetime.datetime.now(datetime.timezone.utc).date()


def resolve(a):
    """(root, adir, base) from --root / --dir, or None when --dir is unsafe."""
    root = os.path.abspath(a.root or ac.default_root())
    adir = a.dir.rstrip("/") if a.dir else ac.ARCH_DIR
    if not ac.safe_rel(adir):
        return None
    return root, adir, os.path.join(root, adir)


def misplaced(root):
    """How to move a root-level architecture/ folder (diagrams or progress) to docs/architecture/, or None.
    The same rule as the checker: the folder lives in docs/architecture/ in every repository."""
    moved = ac.misplaced(root)
    if moved:
        return moved
    if not os.path.lexists(os.path.join(root, ac.ROOT_DIR, ac.PROGRESS_DIR, "progress.yaml")):
        return None
    return ("%s/%s/ at the repository root is not allowed; the folder lives in %s/ in every repository. Move it: "
            "mkdir -p docs && git mv %s %s, then fix the paths that pointed into %s/ (CI files, links)"
            % (ac.ROOT_DIR, ac.PROGRESS_DIR, ac.ARCH_DIR, ac.ROOT_DIR, ac.ARCH_DIR, ac.ROOT_DIR))


def parser(desc):
    ap = argparse.ArgumentParser(description=desc)
    ap.add_argument("--root")
    ap.add_argument("--dir")
    ap.add_argument("--today", type=datetime.date.fromisoformat, help="YYYY-MM-DD (default: today, UTC)")
    ap.add_argument("--allow-local", action="store_true", help="let local runs (url local:YYYY-MM-DD, not CI) "
                    "count for works; for trying the module on a workstation, never in CI")
    env = os.environ
    plat = "github" if env.get("GITHUB_ACTIONS") else "gitlab" if env.get("GITLAB_CI") else None
    ap.add_argument("--verify-runs", action="store_true", help="check every counted run against the platform API "
                    "(CI); a run the API does not confirm does not count")
    ap.add_argument("--platform", choices=("github", "gitlab"), default=plat)
    ap.add_argument("--repo", default=env.get("GITHUB_REPOSITORY") or env.get("CI_PROJECT_PATH") or "",
                    help="OWNER/NAME (GitHub) or group/project (GitLab)")
    ap.add_argument("--acceptance-workflow", default=env.get("PROGRESS_ACCEPTANCE_WORKFLOW", ""),
                    help="GitHub, optional: the name of the workflow that runs the acceptance scenarios")
    ap.add_argument("--acceptance-workflow-path", default=env.get("PROGRESS_ACCEPTANCE_WORKFLOW_PATH", ""),
                    help="GitHub: that workflow's file, .github/workflows/<file>.yml (required with --verify-runs)")
    ap.add_argument("--acceptance-job", default=env.get("PROGRESS_ACCEPTANCE_JOB", ""),
                    help="GitLab: the name of the job that runs the acceptance scenarios (required with "
                    "--verify-runs)")
    ap.add_argument("--default-branch", default=env.get("DEFAULT_BRANCH") or env.get("CI_DEFAULT_BRANCH") or "")
    ap.add_argument("--server-url", default=env.get("GITHUB_SERVER_URL") or env.get("CI_SERVER_URL") or None)
    ap.add_argument("--api-url", default=env.get("CI_API_V4_URL", ""), help="GitLab API v4 URL")
    return ap


def verifier_from(a):
    """(RunVerifier or None, problem): None without --verify-runs."""
    if not a.verify_runs:
        return None, None
    v = RunVerifier(a.platform, a.repo, a.acceptance_workflow, a.default_branch, a.server_url, a.api_url,
                    a.acceptance_workflow_path, a.acceptance_job)
    return v, v.problem()


NOT_VERIFIED = ("NOTE  runs were not verified against the platform API (--verify-runs, used in CI): works here "
                "rests on what progress.yaml says")


def main(argv=None):
    ap = parser("Check docs/architecture/progress/progress.yaml (progress/v1) and compute each step's stage.")
    ap.add_argument("--strict", action="store_true", help="exit 2 when a computed stage differs from the claim")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--base", help="pull request mode: the target branch ref; run evidence the PR adds or edits "
                    "fails unless the PR is the ingest bot's")
    ap.add_argument("--pr-author", default="", help="the PR's author login (GitLab: the user who pushed)")
    ap.add_argument("--pr-branch", default="", help="the PR's source branch")
    ap.add_argument("--head-repo", default="", help="the repository the PR comes from (a fork is never the bot)")
    ap.add_argument("--bot-login", default=os.environ.get("PROGRESS_BOT_LOGIN") or "",
                    help="the ingest bot's login: GitHub <app-slug>[bot] (a GitHub App), GitLab the bot user")
    ap.add_argument("--bot-branch", default=os.environ.get("PROGRESS_BOT_BRANCH") or "progress-bot")
    a = ap.parse_args(argv)
    try:
        if a.selftest:
            return selftest()
        where = resolve(a)
        if where is None:
            print("--dir must be a plain relative path inside the project", file=sys.stderr)
            return 2
        today = a.today or utc_today()
        verifier, problem = verifier_from(a)
        if problem:
            print("--verify-runs: " + problem, file=sys.stderr)
            return 2
        res = load(where[2], today, where[1], a.allow_local, verifier)
        moved = misplaced(where[0])
        if moved:
            res = res._replace(errors=[moved] + res.errors)
        if a.base is not None:
            rel = "%s/%s/progress.yaml" % (where[1], ac.PROGRESS_DIR)
            g_err, g_notes = pr_guard(where[0], rel, a.base, res.doc, a.pr_author, a.pr_branch, a.head_repo,
                                      a.repo, a.bot_login, a.bot_branch)
            for n in g_notes:
                print("NOTE  run evidence: " + n)
            res = res._replace(errors=res.errors + g_err)
        if a.allow_local:
            print("NOTE  --allow-local: local runs count for works; this is not CI evidence")
        if verifier is None:
            print(NOT_VERIFIED)
        report(res, today)
        if res.errors:
            return 1
        if a.strict and any(r["declared"] != r["stage"] for r in res.rows):
            return 2
        return 0
    except Exception as e:   # a crash must not read as ok (0) or as schema errors (1)
        print("progress: unexpected error: %s: %s" % (type(e).__name__, ac.short(str(e), 200)), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
