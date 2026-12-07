#!/usr/bin/env python3
# Copyright 2026 Opsta (Thailand) Co., Ltd. SPDX-License-Identifier: Apache-2.0
"""Verify owner-confirm evidence against the forge (progress module). Python 3.8+, stdlib only, no AI.

    python3 progress_confirm.py --base REF --repo OWNER/NAME --pr N --head-sha SHA [--server-url URL]
                                [--platform github|gitlab] [--root DIR] [--dir PATH]

An owner-confirm entry in progress.yaml says "the step owner approved the PR that adds this line". This tool
finds every owner-confirm entry the pull request adds (in the working tree's progress.yaml, not in the one at
--base) and checks, through the GitHub API (`gh api`, authenticated by GH_TOKEN), that the PR carries an APPROVED
review by the owner's login at the PR's head commit. Owner and login come from --base, never from the PR itself
(a PR cannot make its author the owner and confirm in one go):
  - the step exists at --base, and the entry's `by` is the step's owner there;
  - the base progress.yaml maps that owner to a GitHub login in `owners:` ({<owner>: {github: <login>}});
  - the entry's url is this PR (<server-url>/<repo>/pull/<N>);
  - the login's latest decisive review (APPROVED, CHANGES_REQUESTED or DISMISSED) is APPROVED, for --head-sha.
--platform gitlab lists the added entries and skips verification (GitLab is not verified yet;
there a CODEOWNERS approval rule on progress/ is the control).
Exit 0 verified or nothing to verify, 1 an entry fails a rule, 2 unexpected error.
"""
import argparse
import json
import os
import subprocess
import sys

sys.dont_write_bytecode = True   # importing a sibling script must not leave __pycache__ in a clone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import architecture_check as ac  # noqa: E402
import progress_check as pc  # noqa: E402

DECISIVE = ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")
REVIEWS_MAX = 5000


class Failed(Exception):
    pass


def load_doc(data, where):
    try:
        doc = ac.parse_structured("progress.yaml", data)
        doc = doc[0] if doc else None
    except (UnicodeDecodeError, ValueError) as e:
        raise Failed("%s cannot be read: %s" % (where, e))
    return doc if isinstance(doc, dict) else {}


def base_doc(root, rel, base):
    """progress.yaml at base ({} when the file is not there), size-capped before it is read."""
    spec = "%s:%s" % (base, rel)
    size = ac.git(root, "cat-file", "-s", spec)
    if size is None:
        if ac.git(root, "rev-parse", "--verify", "-q", base + "^{commit}") is None:
            raise Failed("--base %s is not a commit here (fetch it; a shallow clone is not enough)" % base)
        return {}
    if int(size) > ac.FILE_MAX:
        raise Failed("%s at %s is larger than %d bytes" % (rel, base, ac.FILE_MAX))
    return load_doc(ac.git_bytes(root, "show", spec) or b"", "%s at %s" % (rel, base))


def steps(doc):
    out = {}
    for j in doc.get("journeys") or []:
        for s in (j.get("steps") or []) if isinstance(j, dict) else []:
            if isinstance(s, dict) and isinstance(s.get("id"), str):
                out[s["id"]] = s
    return out


def confirms(doc):
    """[(step id, entry)] of owner-confirm evidence, in file order."""
    out = []
    for sid, s in steps(doc).items():
        ev = s.get("evidence")
        for x in ev if isinstance(ev, list) else []:
            if isinstance(x, dict) and x.get("type") == "owner-confirm":
                out.append((sid, x))
    return out


def added(old, new):
    """Entries in new and not in old (as a multiset of (step, by, date, url))."""
    def key(sid, x):
        return (sid, str(x.get("by")), str(x.get("date")), str(x.get("url")))
    left = [key(*c) for c in confirms(old)]
    out = []
    for sid, x in confirms(new):
        k = key(sid, x)
        if k in left:
            left.remove(k)
        else:
            out.append((sid, x))
    return out


def reviews(repo, pr):
    """[(login, state, commit_id)] in the order GitHub returns them (oldest first)."""
    r = subprocess.run(["gh", "api", "repos/%s/pulls/%s/reviews" % (repo, pr), "--paginate", "--jq",
                        ".[] | {login: .user.login, state: .state, commit_id: .commit_id}"],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise Failed("cannot read the PR's reviews (gh api exit %d): %s" % (r.returncode, ac.short(r.stderr, 200)))
    out = []
    for line in r.stdout.splitlines()[:REVIEWS_MAX]:
        line = line.strip()
        if not line:
            continue
        try:
            v = json.loads(line)
        except ValueError:
            raise Failed("unexpected reviews output from gh api")
        if isinstance(v, dict):
            out.append((str(v.get("login") or ""), str(v.get("state") or ""), str(v.get("commit_id") or "")))
    return out


def verify(new_entries, base, repo, pr, head, server):
    """[problem] for each added entry (empty: all verified)."""
    bsteps, problems, revs = steps(base), [], None
    pr_url = "%s/%s/pull/%s" % (server.rstrip("/"), repo, pr)
    for sid, x in new_entries:
        by = str(x.get("by") or "")
        what = "%s: owner-confirm by %s" % (sid, by or "?")
        step = bsteps.get(sid)
        if step is None:
            problems.append("%s: the step is not in progress.yaml on the target branch; merge the step first, "
                            "then confirm it in its own PR" % what)
            continue
        owner = str(step.get("owner") or "").strip()
        if by != owner:
            problems.append("%s: the step owner on the target branch is %s" % (what, owner or "(none)"))
            continue
        login = pc.owner_login(base, owner, "github")
        if not login:
            problems.append("%s: owners: on the target branch maps %s to no GitHub login "
                            "(owners: {%s: {github: <login>}})" % (what, owner, owner))
            continue
        if str(x.get("url") or "").rstrip("/") != pr_url:
            problems.append("%s: url must be this PR, %s" % (what, pr_url))
            continue
        if revs is None:
            revs = reviews(repo, pr)
        latest = None
        for who, state, commit in revs:
            if who.lower() == login.lower() and state in DECISIVE:
                latest = (state, commit)
        if latest is None:
            problems.append("%s: no approving review by %s on this PR" % (what, login))
        elif latest[0] != "APPROVED":
            problems.append("%s: the latest review by %s is %s, not APPROVED" % (what, login, latest[0]))
        elif latest[1] != head:
            problems.append("%s: %s approved commit %s, not the PR head %s; approve the latest commit" % (
                what, login, latest[1][:12], head[:12]))
        else:
            print("ok    %s: approved by %s at %s" % (what, login, head[:12]))
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description="Verify that each owner-confirm a PR adds is approved by the owner.")
    ap.add_argument("--base", required=True, help="the target branch ref, e.g. origin/main")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    ap.add_argument("--pr", default="")
    ap.add_argument("--head-sha", default="")
    ap.add_argument("--server-url", default=os.environ.get("GITHUB_SERVER_URL", "https://github.com"))
    ap.add_argument("--platform", choices=("github", "gitlab"), default="github")
    ap.add_argument("--root")
    ap.add_argument("--dir")
    a = ap.parse_args(argv)
    try:
        where = pc.resolve(a)
        if where is None:
            print("--dir must be a plain relative path inside the project", file=sys.stderr)
            return 2
        moved = ac.misplaced(where[0])
        if moved:
            print("progress confirm: %s" % moved, file=sys.stderr)
            return 2
        root, adir, base_path = where
        if not a.base or a.base.startswith("-"):
            print("--base must be a ref or commit", file=sys.stderr)
            return 2
        rel = "%s/%s/progress.yaml" % (adir, ac.PROGRESS_DIR)
        path = os.path.join(base_path, ac.PROGRESS_DIR, "progress.yaml")
        try:
            head_doc = load_doc(ac.read_file(path, ac.FILE_MAX), rel) if os.path.lexists(path) else {}
        except (ac.FileRefused, OSError) as e:
            raise Failed("%s %s" % (rel, e))
        old = base_doc(root, rel, a.base)
        new_entries = added(old, head_doc)
        if not new_entries:
            print("owner-confirm: this change adds no owner-confirm evidence; nothing to verify")
            return 0
        if a.platform == "gitlab":
            for sid, x in new_entries:
                print("added %s: owner-confirm by %s" % (sid, x.get("by")))
            print("owner-confirm: not verified on GitLab yet. The control there is a CODEOWNERS "
                  "approval rule on the progress/ folder: the step owner must approve this merge request.")
            return 0
        if not (a.repo and a.pr.isdigit() and len(a.head_sha) >= 7):
            print("--repo, --pr and --head-sha are needed to verify on GitHub", file=sys.stderr)
            return 2
        problems = verify(new_entries, old, a.repo, a.pr, a.head_sha, a.server_url)
        for p in problems:
            print("ERROR " + p)
        print("owner-confirm: %d added, %d not verified" % (len(new_entries), len(problems)))
        return 1 if problems else 0
    except Failed as e:
        print("ERROR %s" % e)
        return 1
    except Exception as e:   # a crash must not read as verified
        print("progress_confirm: unexpected error: %s: %s" % (type(e).__name__, ac.short(str(e), 200)),
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
