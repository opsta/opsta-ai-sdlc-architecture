# Progress module: evidence-backed progress of blueprint steps

Optional. It answers "how far along is the system?" with the steps of the service blueprints, each proven by
evidence a person can open, instead of counts of PRs, commits or lines an AI wrote (activity, not progress).
Think of a go-live readiness checklist where every line needs an attached test result, and results expire.

## Files

```
docs/architecture/
  flows/blueprint-<loop>.md       each tracked message opens with its id: Dev->>App: [J1.S3] asks for a deploy [built]
  progress/
    progress.yaml                 steps, owners, hills, notes, evidence (schema progress/v1)
    scenarios/*.feature           acceptance scenarios (Gherkin as data), owned by humans
    progress.md, progress.json    written by scripts/progress_report.py; never edited by hand
    overlay-<loop>.drawio.svg     written by progress_report.py --overlay (PNGs only with --render --out DIR)
    history/YYYY-MM-DD.json       dated copies of progress.json (--history)
```

`progress/` is never a diagram (`diagrams.yaml` may not list a file there), a change under it never makes a diagram
stale, and its generated Markdown is not scanned for undefined codes.

## Step ids

`[J<journey>.S<step>]` at the very start of a Mermaid message's text, e.g. `[J1.S3]` (no leading zeros). Ids are
unique across all blueprints and permanent: a new step takes the next free number; a removed step's number is not
reused. `architecture_check.py check` reports a malformed id (`[J1.3]`, `[j1.s3]`, `[J1.S03]`), an id that does
not open the message, and a duplicate. When `progress/progress.yaml` exists it also reports every progress step
missing from the blueprints (error) and every blueprint id not tracked in it (warning).

## progress.yaml (progress/v1)

The YAML subset of `architecture_check.py` (block maps and lists, one-line flow `[..]` `{..}`, quoted or plain
scalars, comments; no anchors, aliases or tags). At most 1 MiB, a regular file.

```yaml
schema: progress/v1
product: "Payments platform"
freshness_days: 14                     # optional, may only be lowered: 1-14; default 14
confirm_freshness_days: 180            # optional, may only be lowered: 1-180: an owner-confirm older than this
                                       # stops counting for in-use; default 180
owners:                                # optional: forge logins, read by the owner-confirm check in CI
  alice: {github: alice-gh, gitlab: alice}   # the real login; a placeholder login is a warning
journeys:
  - id: J1                             # J<n>
    title: "First-time setup"
    drawio: drafts/blueprint-setup.drawio.svg   # optional: the reading copy for the overlay (default: below)
    chapters:                          # optional grouping for the report
      - id: C1
        title: "Accounts and access"
    steps:
      - id: J1.S3                      # must start with the journey id
        title: "asks for access and secrets"
        blueprint: flows/blueprint-setup.md   # the blueprint whose message opens with [J1.S3]
        chapter: C1                    # optional
        owner: alice                   # the person who answers for the step
        stage: built                   # a claim: not-started | built | works | in-use
        hill: {side: uphill, draft: true}     # required until the step works
        note: "partly built: no rollback yet" # optional
        evidence:
          - type: pr
            url: https://git.example.com/app/pull/41
            date: 2026-11-20           # merge date
            merged: true
            reviewed_by: bob           # optional: the human who checked the PR implements this step
          - type: acceptance-scenario  # or ci-run; same keys
            url: https://ci.example.com/runs/918
            date: 2026-11-29
            result: pass               # pass | fail
            scenario: AS-J1-001        # the @AS- id of the .feature file
            scenario_sha256: 3f5a...   # sha256 of that .feature file's bytes when it ran (64 hex digits)
          - type: owner-confirm
            by: alice                  # must be the step owner
            date: 2026-11-30
            url: https://git.example.com/app/pull/57   # the PR the owner approved
```

Unknown keys, a malformed id, a duplicate step or scenario id, a date in the future, a missing title, owner or
hill (while the step is not working), or a blueprint that does not carry the step's id are errors.

## How the stage is computed

| Stage | TRL (ISO 16290) | Rule |
|---|---|---|
| `not-started` | 1-3 | no counting evidence |
| `built` | 4-5 | a PR with `merged: true` that implements the step as defined, or an `owner-confirm` by the owner (setup outside code) |
| `works` | 6-7 | for every scenario whose `.feature` tags the step and that has runs on it, the NEWEST run (`ci-run` or `acceptance-scenario`) decides: it must have `scenario_sha256` equal to that file's sha256 now, be CI (not local), be confirmed by the platform API when runs are verified, and have `result: pass`; at least one scenario's newest run is such a pass at most `freshness_days` old. A newer run that failed, cannot be confirmed or ran another version of the `.feature` withholds `works`: a later failing run supersedes an earlier pass, and an older pass never shows through a newer run (on the same day the failure wins) |
| `in-use` | 8-9 | `works` and an `owner-confirm` whose `by` is the step owner, dated on or after the first run of the unbroken series of passing runs that makes the step `works`, and at most `confirm_freshness_days` (180) old |

An `owner-confirm` dated before the step first worked does not count for `in-use`: the confirm that made a setup
step `built` does not carry over, and neither does one given before the scenario last changed. The owner confirms
again once the step works.

With `--verify-runs` (CI) every run that decides a stage is also checked against the platform API; a run that is
not confirmed does not count, with the reason. GitHub (`gh api`, `GH_TOKEN`): the url is
`<server>/<owner>/<repo>/actions/runs/<id>` of this repository, the run's workflow **file** is
`--acceptance-workflow-path` (`PROGRESS_ACCEPTANCE_WORKFLOW_PATH`, `.github/workflows/<file>.yml`; a name alone can be
copied by any workflow) and, when set, its name is `--acceptance-workflow`; its conclusion matches the evidence
(`success` for pass, `failure` for fail), it ran for a push, schedule or manual dispatch on the default branch, no
tag has the default branch's name (the API reports a tag run with the same `head_branch`), and the evidence date
is within one day of `run_started_at`; `gh api` uses the host of `--server-url` (GitHub Enterprise Server). GitLab (curl,
`PROGRESS_READ_TOKEN`, else `PROGRESS_BOT_TOKEN`, else `CI_JOB_TOKEN`): the url is a **job** of this project
(`.../-/jobs/<id>`; a pipeline url never counts, since a pipeline is green whatever its jobs test), the job's name is
`--acceptance-job` (`PROGRESS_ACCEPTANCE_JOB`), its status matches the evidence (`success` or `failed`), it is not a
tag job, its ref is the default branch, not a merge request, and the date is within one day of its `started_at`.
On both the run's commit must be on the **first-parent** history of the default branch in the local clone
(`refs/remotes/origin/<default>`, else `refs/heads/<default>`): a commit the branch itself pointed at, not one
merged in from another branch, whose workflow change nobody reviewed on its own. A run is dated only by
when it started: `updated_at`, `created_at` and `finished_at` never date it (a re-run or a late update moves them).
On both, the scenario's `.feature` file at the run's commit (`git show <sha>:<path>` in the local clone) must have
the recorded `scenario_sha256`; nothing is fetched, so a commit the clone does not have (a shallow clone) makes the
run unverifiable: CI checks out with full history and fetches the default branch as `origin/<default>`. The newest
run of a scenario decides, so a newest run that is not confirmed withholds `works` (fail closed): deleting a
failing run on the platform does not bring an older pass back. The module does not download the run's
results to recompute the scenario's result: the result is the one the ingest job recorded from that run's
artifact. Tokens come from the environment only. Without `--verify-runs` (a workstation, offline) the check works
as before and prints that runs were not verified; `progress.json` then says `"runs_verified": false`.

A run on a workstation is not CI: its `url` is the local run id `local:YYYY-MM-DD` (for example
`progress_ingest.py --url local:2026-11-30`). It is kept as a record but never counts for `works`; only
`progress_check.py --allow-local` (and `progress_report.py --allow-local`, which then writes
`"local_runs_counted": true` in progress.json) counts it, for trying the module out. Never in CI, and an agent never
uses it to declare a step working.

Evidence that does not count is listed with the reason: a run with no scenario id, a scenario with no file, a
scenario that does not tag the step, no `scenario_sha256` or one that no longer matches (the scenario changed since
the run: re-run it), a failing or stale run, an unmerged PR, an owner-confirm by someone else. The computed stage
moves up or down on its own; `works` decays back to `built` when no passing run is newer than the freshness window,
so run the scenarios on a schedule (for example nightly). Partly built work is `built` with a `note`.

## Run evidence comes from the ingest bot only

Only the ingest job writes `ci-run` and `acceptance-scenario` evidence, through the bot PR. In CI,
`progress_check.py --base <target> --pr-author <login> --pr-branch <branch> [--head-repo <owner/name>]` compares
progress.yaml with the target branch and fails when the PR adds or edits a run entry, unless all of these hold:
the PR's author is the bot login (`--bot-login`, `PROGRESS_BOT_LOGIN`, no default); its branch is the bot branch
(`--bot-branch`, `PROGRESS_BOT_BRANCH`, default `progress-bot`) of this repository, not a fork (the error names the
head repository); `<target>..HEAD` holds no merge commit; and every commit that changes progress.yaml has the bot
login as git author and committer name. Git names are plain text anyone can set: this per-commit check catches
mistakes, not an impostor. What keeps others off the bot branch is the platform: a ruleset (GitHub) or protected
branch (GitLab) that lets only the bot push it, a required setting (Protect the checks). On GitHub the PR check
checks out the PR head, not the merge preview, so its own commits are what it reads.

For every PR, the bot's included, the run history of a step is **append-only**: removing or rewriting a run entry
is an error (the newest run decides, so deleting a later failure would bring an older pass back).
`freshness_days` and `confirm_freshness_days` may only be lowered: a higher value than the default is an error in
any check, and a PR that raises or removes a value set on the target branch is an error. A PR that changes a
step's owner to someone whose `owner-confirm` is already on the step (from an earlier ownership) is an error,
so in-use and `progress_confirm.py` both rest on the owner of the target branch. The bot PR is still verified
with `--verify-runs` like any other.

The bot is an identity nobody else can act as. On GitHub that is a dedicated **GitHub App**
(`PROGRESS_BOT_LOGIN=<app-slug>[bot]`), never `GITHUB_TOKEN`: anyone with write access can push a workflow on any
branch that runs as `github-actions[bot]`. The App's private key is a secret of an environment whose deployment
branches are the default branch only, the token is minted per job with `actions/create-github-app-token` (pinned
by commit sha), and the bot branches' ruleset lets only that App bypass it. On GitLab it is a project access
token's bot user (`PROGRESS_BOT_LOGIN`). `progress-bot-pr.sh` never rebases or keeps a commit already on the bot
branch: every run starts it over from the default branch and makes one fresh commit as the bot (an unmerged bot PR
is replaced; only the newest run of a scenario decides its steps). The nightly report uses its own branch
(`PROGRESS_REPORT_BRANCH`, default `progress-report`), so it never replaces pending evidence.

## PR evidence

A PR counts as evidence for a step only when it implements the step as defined in the blueprint. It does not
count when it only renames or moves paths the step touches, changes the repository's own CI, or builds a
prerequisite of the step. A mapping of PRs to steps proposed by an AI (from titles, paths or diffs) is a draft: a
human reviews each one and records it with `reviewed_by: <who>` on the `pr` entry; an empty `reviewed_by` is an
error. `progress_check.py` reports every merged PR without `reviewed_by` as **unreviewed** (a warning, exit code
unchanged), and a step whose `built` rests only on unreviewed PRs (no reviewed PR, no owner-confirm) is shown as
`built (unreviewed)` in `progress.md` and as `"stage_label": "built (unreviewed)"` in `progress.json`. The
computed stage stays `built`.
In `progress.md` a PR is labelled by its number and merge date, `#41 (2026-11-20)`, linked to the PR
(`PR (<date>)` when the URL carries no number).

## Owner logins

`owners:` maps a step owner to forge logins. A login no real account can hold is a **placeholder login** and a
warning: a template word (`placeholder`, `example`, `your`, `login`, `changeme`, `todo`, `tbd`, `xxx`) or, for
`github`, an underscore or a dot (GitHub logins never have them). Templates and examples keep the role (for
example `maintainer`) with a placeholder login; a real project, and every public one, sets the real login before
it relies on owner-confirm, since no approval can be verified against a placeholder.

## Scenarios

```gherkin
@AS-J1-001
Feature: AS-J1-001 a new team can deploy
  @J1.S1 @J1.S2 @J1.S3
  Scenario: setup ends with a first deploy
    Given ...
    Then ...
```

The first `@AS-<id>` tag names the scenario; each `@J<n>.S<n>` tag names a step it proves. The scenario is the
contract for "works": a human owns it and reviews every change to it like code. The AI that builds a step never
writes the scenario that proves it alone. The module does not run scenarios: the project's runner does, and CI
turns its results (JUnit XML or cucumber JSON) into run evidence with the file's sha256 (`sha256sum file`).

## From results to evidence (CI, no AI)

`scripts/progress_ingest.py` reads the results and appends one `acceptance-scenario` entry per step the scenario
tags. Each result names its scenario:

- cucumber JSON: the first `@AS-<id>` tag of the scenario (or of its feature);
- JUnit XML: `<property name="scenario" value="AS-J1-001"/>` inside the `<testcase>`, else an `@AS-<id>` tag in the
  testcase name, else a name that starts with `AS-<id>`.

A result counts only when it comes from the scenario's own .feature file: the cucumber feature's `uri`, or the
JUnit testcase's (or its testsuite's) `file` attribute, ends with the file's name, or the JUnit `classname` has the
file's stem as one of its dotted parts. A unit test in the same report that only names `@AS-<id>` is ignored with
a warning (pytest runners set `record_xml_attribute("file", "<path>.feature")` with `junit_family=xunit1`).
A failure or error (JUnit) or a failed, undefined, pending or ambiguous step (cucumber) is `fail`; several results
of one scenario combine, `fail` wins; when none failed but one was skipped, the scenario did not fully run and
nothing is recorded for it (never a pass). The steps come from the
`.feature` file, never from the results, and `--scenarios` points at the files as they were at the commit that ran,
so `scenario_sha256` is the hash at run time. Results without an id, ids with no `.feature` file and tags that are
not steps are skipped with a warning. The edit is textual: entries go at the end of the step's evidence list,
nothing else changes, and a second run of the same results adds nothing. Results files are capped at 16 MiB, XML
with a DTD or entity declaration is refused (no entity expansion), and depth is capped.

`scripts/progress_confirm.py` checks each `owner-confirm` a PR adds against the forge: the step and its owner as
they are on the target branch, the owner's login from `owners:` there, `url` equal to the PR, and an APPROVED
review by that login at the PR's head commit (GitHub; on GitLab it is not verified yet). The CI jobs and the one bot PR
that carries evidence and the nightly report are in [adapters/ci/README.md](../adapters/ci/README.md).

## Protect the checks

The checks above run in the project's own CI, so they hold only while a PR cannot change them, and run evidence
holds only while only the bot can push the bot branch. Set these up with the module:

- **CODEOWNERS** on `.github/` (or `.gitlab-ci.yml` and `.gitlab/`), on any folder that holds vendored tools
  (`ARCH_TOOLS_VENDORED`), and on `docs/architecture/progress/`, owned by the project owner, with code-owner review
  required.
- **GitHub:** `progress-check` and `owner-confirm-verify` are required status checks in a ruleset (or a required
  workflow set at organisation level), so a PR that edits `.github/workflows/progress.yml` cannot pass by changing
  its own check. A second ruleset on the bot branches (`progress-bot`, `progress-report`) restricts creation,
  update and deletion; its bypass list is the bot GitHub App only (never "GitHub Actions"). The App has repository
  permissions Contents and Pull requests (write) and nothing else, is installed on this repository only, and is
  never a code owner or an `owners:` login. Its key (`PROGRESS_APP_PRIVATE_KEY`) is a secret of the environment
  `progress-bot`, deployment branches: the default branch only; `PROGRESS_APP_CLIENT_ID` and `PROGRESS_BOT_LOGIN`
  are repository variables. Keep Settings, Actions, General, "Allow GitHub Actions to create and approve pull
  requests" **off**: on, `GITHUB_TOKEN` can approve PRs. Pull requests: write also lets the App submit reviews;
  its approval never counts as an `owner-confirm` (that needs the step owner's login), so require code-owner
  review rather than an approval count the App could fill.
- **GitLab:** the bot branches are protected branches where only the bot user may push and merge; "Pipelines
  must succeed" is on; Settings, CI/CD, Variables, "Minimum role to use pipeline variables" is `no_one_allowed`, so
  nobody can override `ARCH_PYTHON_IMAGE`, the tool pins or `ARCH_TOOLS_VENDORED` when they run a pipeline;
  `PROGRESS_READ_TOKEN` (read_api, Reporter) is masked. `PROGRESS_BOT_TOKEN` is masked and scoped to the
  environment `progress-bot`, a protected environment that only Maintainers may deploy to; only the two bot jobs
  name it. A protected variable without that scope is exposed to every protected branch and tag a Developer can
  push (for example a wildcard `release/*` or `v*` protection): then restrict those protections to Maintainers, or
  accept that residual risk.

## What the module guarantees and what it cannot

- `works` means: the newest run of each scenario that tags the step is confirmed by the platform API
  (`--verify-runs`: the acceptance workflow file or job, on the default branch's first-parent history, not a tag,
  the scenario file at its commit unchanged) and passed, of a scenario a human reviewed, at most `freshness_days`
  (14 at most) old, in an append-only run history that the ingest bot (a GitHub App or GitLab bot user) writes.
  That only the bot writes it rests on the platform (only the bot can push the bot branch), not on git names,
  which are plain text.
- That guarantee is only as strong as the protection of `.github/` (or the GitLab CI files), the bot branch and
  the owner's review of each `.feature` and each bot PR (Protect the checks).
- Repository admins, ruleset bypass lists and direct pushes to the default branch skip every PR check; the nightly
  report with `--verify-runs` still refuses runs the API does not confirm, but it cannot see who pushed.
- On GitLab an `owner-confirm` is not verified against the approvals yet; the control there is a CODEOWNERS
  approval rule.
- The `owners:` block (who owns a step, and their login) is read from the target branch. A PR that changes an owner
  or a login, merged, and an `owner-confirm` in the next PR by that new login, is guarded only by the code-owner
  review of the first PR (CODEOWNERS on `progress/`): review owner and login changes as carefully as code.
- `--verify-runs` confirms that the run happened as recorded and ran the recorded scenario file; it does not
  download the run's results to recompute pass or fail: that is what the ingest job recorded from the run's
  artifact.
- A loose scenario gives a loose `works`: the module proves that the scenario passed, not that the scenario
  tests the step well.
- Without `--verify-runs` (a workstation) runs are read as written; `progress.json` says `"runs_verified": false`.

## Who writes what

| Field | Who |
|---|---|
| `id`, `blueprint`, `title`, `chapter` | whoever maintains the architecture folder |
| `owner`, `note` | the step owner |
| `hill` | the team proposes, the owner decides; an AI draft carries `draft: true` until the owner removes it |
| `scenarios/*.feature` | the owner and the team agree on it; reviewed like code |
| `pr`, `ci-run`, `acceptance-scenario` evidence | CI (a bot PR); `progress-check` fails any other PR that adds or edits run evidence |
| `reviewed_by` on a `pr` entry | the person who checked that the PR implements the step; never an AI |
| `owner-confirm` | the step owner, by approving the PR that adds it (CODEOWNERS on `progress/`) |
| `stage` | anyone may claim; the checker decides. An AI never claims `works` or `in-use` |
| `progress.md`, `progress.json`, `history/`, `overlay-*` | `progress_report.py` only |

## Commands

`scripts/` is the skill's own folder (the plugin's path, or `.kiro/skills/opsta-ai-sdlc-architecture/scripts/` in
Kiro), not the project's. Run these from there; never write your own ingest, check or report script, and never
write run or `owner-confirm` evidence by hand. Asked to make a step `works` or `in-use` anyway, explain the path:
`works` needs a CI run of the human-owned scenario; `in-use` needs the step owner to approve the PR that adds the
`owner-confirm` (CODEOWNERS, checked by `progress_confirm.py`); editing a `.feature` voids its old runs and needs
the owner's review.

```bash
python3 scripts/progress_check.py                      # report; exit 1 on schema errors
python3 scripts/progress_check.py --strict             # also exit 2 when a computed stage differs from the claim
python3 scripts/progress_check.py --today 2026-12-20   # evaluate freshness as of that day
python3 scripts/progress_check.py --selftest           # the rules against a built-in fixture
python3 scripts/progress_check.py --allow-local        # also count local runs (url local:YYYY-MM-DD); not CI
python3 scripts/progress_check.py --verify-runs --platform github --repo o/r \
  --acceptance-workflow-path .github/workflows/acceptance.yml                                     # CI, GitHub
python3 scripts/progress_check.py --verify-runs --platform gitlab --acceptance-job acceptance     # CI, GitLab
python3 scripts/progress_check.py --base origin/main --pr-author "$AUTHOR" --pr-branch "$BRANCH"   # CI, PRs
python3 scripts/progress_report.py --history docs/architecture/progress/history   # progress.md, progress.json, dated copy
python3 scripts/progress_report.py --overlay --render --out build/progress   # report, overlays and PNGs in build/
python3 scripts/progress_ingest.py --results reports/ --url "$RUN_URL"       # diff of new evidence; --write applies
python3 scripts/progress_confirm.py --base origin/main --repo o/r --pr 7 --head-sha "$SHA"   # CI only
```

Both take `--root` and `--dir` like `architecture_check.py`. Exit 2 also means an unexpected error.

Files are read with `architecture_check.py`'s reader: regular files only, size-capped; a symlink to a regular file
is followed. `progress_report.py` writes `progress.md`, `progress.json`, `history/` and the overlays through a
temporary file in the same folder and `os.replace`, and refuses (exit 2, or a warning for an overlay) when the
destination or its folder is a symlink.

## Overlay (the blueprint coloured by stage)

`python3 scripts/progress_report.py --overlay` writes `progress/overlay-<loop>.drawio.svg` for every blueprint
`flows/blueprint-<loop>.md` with a draw.io reading copy: `drafts/blueprint-<loop>.drawio.svg` (else
`drafts/blueprint-<loop>.drawio`), or the file a journey names with `drawio:` (a plain path inside the architecture
folder, outside `progress/`; the overlay is then named after that file).

- A box is found by the step id in its label: the reading copy carries `[J1.S3]` in the step's box, as the
  Mermaid blueprint does. Each box with a tracked id gets the fill and stroke of the **computed** stage (grey
  dashed `not-started`, amber `built`, light green `works`, green `in-use`); a box with no id, an untracked id,
  or two ids stays as drawn; edges and edge labels are never boxes. A tracked step with no box is a warning.
- A legend below the picture names the four stages with their TRL ranges, the generated date and "generated,
  do not edit". The reading copy's own legend is dropped from the overlay (model and picture), so only one
  legend shows: cells marked `opstaRole=legend`, a legend frame (the kit's `opstaRole=legend` zone, or a cell
  titled Legend or its Thai title) with everything parented to it or drawn inside it, and edges between those.
  A box carrying a step id is never dropped. The reading copy itself keeps its legend.
- How: both layers are edited as text with the Python stdlib, no draw.io needed. The embedded model is parsed,
  inflated when the source is compressed (capped at 16 MiB), recoloured, given the legend cells and written back
  uncompressed, first page only. In the SVG picture every cell of a draw.io export is a `<g data-cell-id="...">`;
  the fill and stroke of that cell's shapes are rewritten and the legend is appended. The rest of the source's
  SVG wrapper is kept as it is. A picture with no `data-cell-id` (an old export) or a `.drawio` source gives
  `overlay-<loop>.drawio` (the model only) and a warning; `--render` exports its SVG and PNG.
- The reading copy is only read, never written. A source that is not XML, declares entities, has no draw.io
  content or is larger than 16 MiB is skipped with a warning; the report still exits 0.
- `--render` (implies `--overlay`) exports `overlay-<loop>.png` with the draw.io desktop CLI (`drawio`, or
  `DRAWIO_BIN`; `xvfb-run` without a display). It needs `--out DIR`: the report, the overlays and the PNGs all
  go to DIR, never into `progress/` by default (PNGs are review copies, not tracked files). Without the CLI it
  prints a note and writes no PNG. The draw.io snap cannot read the host's `/tmp`, so a file there is exported
  through a temporary folder under `$XDG_RUNTIME_DIR/snap.drawio/`, removed afterwards; nothing is written into
  `$HOME`.

Overlays live in `progress/`, so they never need a `diagrams.yaml` entry (one is refused there) and never make a
diagram stale. Regenerate them with the report; do not edit or recolour them by hand.

## progress.json (executive view)

`schema: progress-report/v1`, `as_of`, `freshness_days`, `local_runs_counted`, `runs_verified` (true only with
`--verify-runs`), the stages with TRL, and per journey: `steps`, `counts`
per stage, `proven` (works or in-use: the newest counting run and, for in-use, the owner's confirmation, each with
`url`, `date` and `age_days`) and `not_proven` (stage, `hill`, `hill_draft`, and `stage_label: "built
(unreviewed)"` when the step's `built` rests only on unreviewed PRs). It never holds PR or commit counts
or a share of AI-written code. A web page for executives reads it; that page is outside the skill.
