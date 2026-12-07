#!/usr/bin/env python3
# Copyright 2026 Opsta (Thailand) Co., Ltd. SPDX-License-Identifier: Apache-2.0
"""Progress module report writer for the opsta-ai-sdlc-architecture skill. Python 3.8+, stdlib only.

    python3 progress_report.py [--root DIR] [--dir PATH] [--today YYYY-MM-DD] [--out DIR] [--history DIR]
                               [--overlay] [--render] [--allow-local]

Evaluates <dir>/progress/progress.yaml with progress_check.py and writes, into --out (default <dir>/progress/):
  progress.md    one table per journey (and chapter): computed stage with TRL, the claim, hill, owner, evidence
                 links, note. Generated: never edit it by hand.
  progress.json  the executive view: per journey the count of steps per stage, the proven steps (works or
                 in-use) with their evidence links and age in days, and the hill of every step not yet working.
                 It never holds PR or commit counts or a share of AI-written code: activity is not progress.
--history DIR also writes DIR/<today>.json, a dated copy of progress.json (e.g. <dir>/progress/history/).
--overlay also writes overlay-<loop>.drawio.svg per blueprint with a draw.io reading copy (drafts/blueprint-<loop>
                 .drawio.svg, or the journey's drawio: path): its step boxes, found by the [J1.S3] id in their label,
                 recoloured by the computed stage, with a legend. The reading copies are only read.
--render         also exports overlay-<loop>.png with the draw.io CLI (implies --overlay; skipped with a note when
                 the CLI is missing). Needs an explicit --out: PNGs are review copies, never written into progress/
                 by default (for example --out build/progress-report).
--allow-local    local runs (url local:YYYY-MM-DD) count for works; progress.json then says local_runs_counted.
--verify-runs    check each counted run against the platform API (options as progress_check.py); progress.json
                 says "runs_verified": true only then.
Files are written through a temporary file and os.replace, never through a symlink (refused, exit 2).
Exit 0 written, 1 schema errors (nothing written), 2 unexpected error, unsafe --dir or --render without --out.
"""
import json
import os
import sys

sys.dont_write_bytecode = True   # importing a sibling script must not leave __pycache__ in a clone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import progress_check as pc  # noqa: E402

REPORT_SCHEMA = "progress-report/v1"


def _age(today, day):
    import datetime
    return (today - datetime.date.fromisoformat(day)).days


def build_json(res, today, allow_local=False):
    """The executive view (a dict). Evidence is runs and owner confirmations only, never PRs."""
    journeys = []
    for jid in _journey_order(res.rows):
        rs = [r for r in res.rows if r["journey"] == jid]
        proven, open_ = [], []
        for r in rs:
            if r["stage"] in ("works", "in-use"):
                ev = []
                run = r["last_run"]
                if run:
                    ev.append({"type": run["type"], "scenario": run.get("scenario"), "url": run["url"],
                               "date": run["date"], "age_days": _age(today, run["date"])})
                if r["stage"] == "in-use" and r["confirm"]:
                    c = r["confirm"]
                    ev.append({"type": "owner-confirm", "by": c.get("by"), "url": c["url"], "date": c["date"],
                               "age_days": _age(today, c["date"])})
                proven.append({"id": r["id"], "title": r["title"], "stage": r["stage"], "trl": r["trl"],
                               "evidence": ev})
            else:
                item = {"id": r["id"], "title": r["title"], "stage": r["stage"], "hill": r["hill"],
                        "hill_draft": bool(r["hill_draft"])}
                if r["stage_label"] != r["stage"]:
                    item["stage_label"] = r["stage_label"]   # "built (unreviewed)": no human checked its PRs
                open_.append(item)
        journeys.append({"id": jid, "title": rs[0]["journey_title"], "steps": len(rs), "counts": pc.counts(rs),
                         "proven": proven, "not_proven": open_})
    product = res.doc.get("product") if isinstance(res.doc, dict) else None
    return {"schema": REPORT_SCHEMA, "product": product if isinstance(product, str) else "",
            "as_of": today.isoformat(), "freshness_days": res.freshness, "local_runs_counted": bool(allow_local),
            "runs_verified": bool(res.runs_verified),
            "stages": [{"id": s, "trl": pc.TRL[s]} for s in pc.STAGES], "journeys": journeys}


def _journey_order(rows):
    seen = []
    for r in rows:
        if r["journey"] not in seen:
            seen.append(r["journey"])
    return seen


def _cell(text):
    """Text for a Markdown table cell or heading: one line; backslash, HTML (& < >), link brackets and the cell
    separator (|) escaped, so a value from progress.yaml stays text."""
    t = " ".join(str(text or "").split())
    for a, b in (("\\", "\\\\"), ("&", "&amp;"), ("<", "&lt;"), (">", "&gt;"), ("[", "\\["), ("]", "\\]"),
                 ("|", "\\|")):
        t = t.replace(a, b)
    return t


def _label(text):
    """Link text: brackets become parentheses, then escaped as a cell."""
    return _cell(str(text or "").replace("[", "(").replace("]", ")"))


def _url(u):
    return u.replace("(", "%28").replace(")", "%29")


def _link(label, url):
    return "[%s](%s)" % (_label(label), _url(url))


def build_markdown(res, today, base, out):
    lines = ["# Progress%s" % (": " + _cell(res.doc.get("product")) if res.doc.get("product") else ""), "",
             "As of %s. Generated by `scripts/progress_report.py` from `progress.yaml`; do not edit by hand." % today,
             "The stage is computed from evidence (the claim is only reported): `works` needs a passing run of a "
             "human-owned acceptance scenario at most %d days old whose file is unchanged since the run; "
             "`in-use` also needs the step owner's confirmation." % res.freshness, "",
             "| Stage | TRL | Steps |", "|---|---|---|"]
    c = pc.counts(res.rows)
    lines += ["| %s | %s | %d |" % (s, pc.TRL[s], c[s]) for s in pc.STAGES]
    for jid in _journey_order(res.rows):
        rs = [r for r in res.rows if r["journey"] == jid]
        lines += ["", "## %s %s" % (jid, _cell(rs[0]["journey_title"]))]
        chapters = []
        for r in rs:
            if r["chapter"] not in chapters:
                chapters.append(r["chapter"])
        for ch in chapters:
            cr = [r for r in rs if r["chapter"] == ch]
            if ch is not None:
                lines += ["", "### %s %s" % (_cell(ch), _cell(cr[0]["chapter_title"]))]
            lines += ["", "| Step | Title | Stage (TRL) | Claimed | Hill | Owner | Evidence | Note |",
                      "|---|---|---|---|---|---|---|---|"]
            for r in cr:
                title = _cell(r["title"])
                if r["blueprint"]:
                    rel = os.path.relpath(os.path.join(base, r["blueprint"]), out).replace(os.sep, "/")
                    title = "[%s](%s)" % (_label(r["title"]), _url(rel))
                hill = "%s%s" % (r["hill"], " (draft)" if r["hill_draft"] else "") if r["hill"] else ""
                ev = []
                if r["last_run"]:
                    x = r["last_run"]
                    ev.append(_link("%s %s %s" % (x["type"], x.get("scenario"), x["date"]), x["url"]))
                if r["confirm"]:
                    x = r["confirm"]
                    ev.append(_link("owner-confirm %s %s" % (x.get("by"), x["date"]), x["url"]))
                ev += [_link(pc.pr_label(x["url"], x["date"]) + ("" if pc._text(x.get("reviewed_by")) else
                                                                  " unreviewed"), x["url"]) for x in r["prs"]]
                note = _cell(r["note"])
                if r["declared"] != r["stage"]:
                    note = (note + "; " if note else "") + "claim not supported: " + _cell(r["reasons"][0])
                lines.append("| %s | %s | %s (%s) | %s | %s | %s | %s | %s |" % (
                    r["id"], title, r["stage_label"], r["trl"], _cell(r["declared"]), hill, _cell(r["owner"]),
                    "<br>".join(ev), note))
    return "\n".join(lines) + "\n"


def write_overlays(res, base, out, today, render=False):
    """The blueprint overlays (progress_overlay.py): each draw.io reading copy of a blueprint recoloured by the
    computed stage, as <out>/overlay-<loop>.drawio.svg; render=True adds PNGs when the draw.io CLI exists.
    Returns (paths written, notes)."""
    import progress_overlay as po
    written, notes = po.write_all(res.rows, base, out, today.isoformat())
    if render and written:
        more, msgs = po.render(list(written))
        written += more
        notes += msgs
    return written, notes


def _write(path, text):
    pc.write_text_safe(path, text)   # never through a symlink (path or its folder)


def main(argv=None):
    import datetime
    ap = pc.parser("Write progress.md and progress.json from docs/architecture/progress/progress.yaml.")
    ap.add_argument("--out", help="output folder (default: <dir>/progress)")
    ap.add_argument("--history", help="also write <HISTORY>/<today>.json, a dated copy of progress.json")
    ap.add_argument("--overlay", action="store_true", help="also write overlay-<loop>.drawio.svg per blueprint "
                    "reading copy, its step boxes coloured by the computed stage")
    ap.add_argument("--render", action="store_true", help="also export PNGs of the overlays with the draw.io CLI "
                    "(implies --overlay; needs --out)")
    a = ap.parse_args(argv)
    if a.render and not a.out:
        print("--render needs --out DIR: PNGs are review copies and are not written into progress/", file=sys.stderr)
        return 2
    if a.render:   # SIGTERM/SIGHUP as SystemExit, so the draw.io work folder is removed in its finally block
        import signal
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, lambda n, f: sys.exit(128 + n))
    try:
        where = pc.resolve(a)
        if where is None:
            print("--dir must be a plain relative path inside the project", file=sys.stderr)
            return 2
        moved = pc.ac.misplaced(where[0])
        if moved:
            print("progress report: %s" % moved, file=sys.stderr)
            return 2
        _, adir, base = where
        today = a.today or pc.utc_today()
        verifier, problem = pc.verifier_from(a)
        if problem:
            print("--verify-runs: " + problem, file=sys.stderr)
            return 2
        res = pc.load(base, today, adir, a.allow_local, verifier)
        if res.errors:
            for x in res.errors:
                print("ERROR " + x)
            print("report: %d errors; nothing written (run progress_check.py)" % len(res.errors))
            return 1
        out = os.path.abspath(a.out or os.path.join(base, pc.ac.PROGRESS_DIR))
        data = build_json(res, today, a.allow_local)
        text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        written = [os.path.join(out, "progress.md"), os.path.join(out, "progress.json")]
        _write(written[0], build_markdown(res, today, base, out))
        _write(written[1], text)
        if a.history:
            written.append(os.path.join(os.path.abspath(a.history), today.isoformat() + ".json"))
            _write(written[-1], text)
        notes = []
        if a.overlay or a.render:
            more, notes = write_overlays(res, base, out, today, a.render)
            written += more
        for w in res.warnings + notes:
            print("WARN  " + w)
        if verifier is None:
            print(pc.NOT_VERIFIED + '; progress.json says "runs_verified": false')
        for p in written:
            print("wrote " + p)
        return 0
    except pc.UnsafeWrite as e:
        print("report: refused: %s" % e, file=sys.stderr)
        return 2
    except Exception as e:   # a crash must not read as written (0) or as schema errors (1)
        print("report: unexpected error: %s: %s" % (type(e).__name__, pc.ac.short(str(e), 200)), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
