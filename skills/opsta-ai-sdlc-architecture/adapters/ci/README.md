# CI adapters

Both run the same checker, `scripts/architecture_check.py` of this skill, taken from the skill's GitHub release
the way third-party tools are: pinned by version and sha256, never vendored by default.

| Variable | Meaning |
|---|---|
| `ARCH_CHECKER_VERSION` | release tag, for example `v1.0.0`; the asset is `https://github.com/opsta/opsta-ai-sdlc-architecture/releases/download/<tag>/architecture_check.py` |
| `ARCH_CHECKER_SHA256` | sha256 of that asset, listed in the release notes; a different file stops the job |
| `ARCH_CHECKER_VENDORED` | empty (download), or the path of a copy committed to the project (fallback below) |
| `ARCH_STALE_MODE` | `warn` (default) or `block`: what the stale job does when a diagram is stale (below) |

Each job downloads the asset with Python's standard library, compares the sha256 and writes the checker to
`.architecture-check/architecture_check.py` (add `.architecture-check/` to `.gitignore`). To move to a new
release, change the version and the sha256 together, in one reviewed commit. Each release is a GitHub Release
whose tag is the checker's `__version__` with `architecture_check.py` attached as an asset (a tag alone has no
asset to download).

**Fallback for runners that cannot reach GitHub:** download `architecture_check.py` of the pinned release once
(from a machine that can), commit it, for example as `scripts/architecture_check.py`, and set
`ARCH_CHECKER_VENDORED: scripts/architecture_check.py`. The job reads that file instead of downloading and checks
the same sha256, so the copy cannot drift from the pin; to update, replace the file and change version and sha256
together.

The pipeline runs no AI. Diagrams are updated by the developer in their own harness (the agent there follows the
skill), and reviewed in the PR or MR; CI only checks, comments and renders.

| Job | What | Blocks merge |
|---|---|---|
| check | `diagrams.yaml` valid (`profile` declared), required set present, files exist, `.drawio.svg` uncompressed and one page, relative Markdown links resolve | yes |
| stale | the PR touched a diagram's `covers` (after its `ignore` and `ignore_keys`) but not the diagram: one PR/MR comment, updated in place | `ARCH_STALE_MODE`: `warn` (default) no, `block` yes |
| render | the PR changes a `.drawio.svg`: before/after PNGs with the draw.io CLI | no |
| report | scheduled: every stale diagram (drift from many small PRs) | no |

## Stale mode

`ARCH_STALE_MODE` is a per-project setting:

- `warn` (default): the stale job comments and passes. Use it while the team gets used to the rule.
- `block`: the stale job comments and fails, so the merge waits until each stale diagram is updated in the PR, or
  a human sets its `confirmed`. A file or key that never changes the picture belongs in the entry's `ignore` or
  `ignore_keys`, not in a repeated `confirmed`.

A stale check that cannot run (exit 2, for example a shallow clone or a bad base ref) fails the job in both modes,
and the PR comment or MR note is left as it was: it never says "No stale" then.

## GitHub Actions

1. Copy [github-architecture.yml](github-architecture.yml) to `.github/workflows/architecture.yml` and
   [architecture-render.sh](architecture-render.sh) to `.github/architecture-render.sh`.
2. Make the `check` job a required status check in branch protection. For `block`, set the repository variable
   `ARCH_STALE_MODE` to `block` (Settings, Secrets and variables, Actions, Variables) and make `stale` required too.
3. The render PNGs are a workflow artifact, linked in the `render` job summary.
4. PRs from forks get a read-only token: the stale list goes to the job summary instead of a comment. The job
   looks only for its own earlier comment (author `github-actions[bot]`), and a comment that cannot be posted never
   fails the job; `ARCH_STALE_MODE` alone decides.

## GitLab CI

1. Add the jobs from [gitlab-ci.yml](gitlab-ci.yml) to `.gitlab-ci.yml` (copy, or `include:` a copy kept in the
   project), and copy [architecture-render.sh](architecture-render.sh) to `.gitlab/architecture-render.sh`
   (or set `ARCH_RENDER_SCRIPT`).
2. Set "Pipelines must succeed" so `architecture-check` blocks the merge; with `ARCH_STALE_MODE: block` (a CI/CD
   variable) `architecture-stale` blocks it too.
3. For the MR note: a masked variable `ARCH_BOT_TOKEN` (project access token, scope `api`, role Reporter). Without
   it the note body is printed in the job log.
4. Schedule a weekly pipeline for `architecture-report`.

## Rendering

The render jobs use the draw.io desktop CLI in `rlespinasse/drawio-desktop-headless` pinned by digest, with no
network on GitHub (`docker run --network none`). Update the tag and digest together. Only diagrams the PR changes
are rendered; `drafts/` and `archive/` are skipped.

## Progress module jobs (optional)

For projects that adopt the progress module ([references/progress.md](../../references/progress.md)). They run no
AI either: they read test results and the forge API, and write only through one bot PR/MR. Each job downloads
`architecture_check.py` and the `progress_*.py` scripts from the same release, each pinned by its own sha256
(`ARCH_CHECKER_SHA256`, `ARCH_PROGRESS_CHECK_SHA256`, `ARCH_PROGRESS_INGEST_SHA256`, `ARCH_PROGRESS_REPORT_SHA256`,
`ARCH_PROGRESS_CONFIRM_SHA256`); offline runners commit the five scripts to one folder and set
`ARCH_TOOLS_VENDORED` to it.

| Job | When | What | Blocks merge |
|---|---|---|---|
| progress-check | PRs that change `docs/architecture/progress/**` | `progress_check.py --verify-runs --base`: schema errors fail; run evidence the PR adds or edits fails unless the PR is the bot's (`PROGRESS_BOT_LOGIN` on `PROGRESS_BOT_BRANCH`); a run the platform API does not confirm does not count; a computed stage that differs from the claim (`--strict`) is a warning | yes |
| owner-confirm-verify | PRs that add `owner-confirm` evidence, again on each review | `progress_confirm.py`: the PR needs an APPROVED review, at its head commit, by the step owner's login | yes |
| progress-ingest | after the project's acceptance run on the default branch | `progress_ingest.py --write`: JUnit XML / cucumber JSON results become `acceptance-scenario` evidence | no |
| progress-report | nightly | `progress_report.py --history --verify-runs`: `progress.md`, `progress.json` (`"runs_verified": true`), `history/YYYY-MM-DD.json` | no |

**Owner logins.** `owner-confirm-verify` takes the step owner and their login from the target branch, never from
the PR, through an `owners:` block in `progress.yaml`:

```yaml
owners:
  alice: {github: alice-gh, gitlab: alice}
```

An owner-confirm on a step the same PR adds, by someone who is not the owner on the target branch, with a `url`
that is not this PR, or without the owner's approval of the PR's latest commit fails the job. Keep CODEOWNERS on
`docs/architecture/progress/` so the owner is asked to review.

**Acceptance results.** The project's runner writes them; the skill never runs scenarios. Each result carries its
scenario id: cucumber JSON by the `@AS-<id>` tag (scenario or feature), JUnit XML by a
`<property name="scenario" value="AS-<id>"/>` in the testcase, an `@AS-<id>` tag in its name, or a name that
starts with `AS-<id>`. A result counts only when it comes from the scenario's own `.feature`: the cucumber
feature's `uri`, or the JUnit testcase's (or testsuite's) `file` attribute, ends with that file's name, or the JUnit
`classname` has its stem as a dotted part (pytest: `record_xml_attribute("file", "<path>.feature")` with
`junit_family=xunit1`). A unit test that only names `@AS-<id>` is ignored with a warning, and a scenario with a
skipped result records nothing. Results without an id are ignored with a warning. The steps come from the
`.feature` file's `@J<n>.S<n>` tags, and `scenario_sha256` is the hash of that file at the commit that ran.

**The bot PR/MR.** [progress-bot-pr.sh](progress-bot-pr.sh) starts its branch over from the default branch on
every run (it never rebases or keeps a commit already there), makes one commit of `docs/architecture/progress/` as the
bot (`PROGRESS_BOT_LOGIN` as git author and committer), force-pushes with a lease and opens one PR/MR that later
runs update. Evidence goes through `PROGRESS_BOT_BRANCH` (default `progress-bot`), the nightly report through
`PROGRESS_REPORT_BRANCH` (default `progress-report`). A human merges it; merge the evidence PR before the next
acceptance run, which replaces it. Only the two bot jobs get a write credential, and they never run for a PR.
Only the ingest job writes run evidence (`ci-run`, `acceptance-scenario`): `progress-check` fails any other PR that
adds it, any bot PR with a merge commit or a commit to progress.yaml under another git name, and every PR (the
bot's too) that removes or rewrites a run entry: the run history is append-only, because the newest run decides.
Git author and committer names are plain text anyone can set, so the per-commit check only catches mistakes: what
stops someone else writing as the bot is the platform, a ruleset (GitHub) or protected branch (GitLab) that lets
only the bot push the bot branch. That setting is required.

**Run verification.** `--verify-runs` asks the platform about each run that decides a stage. GitHub (`gh api`,
`GH_TOKEN` with `actions: read`): the run is in this repository, its workflow file is
`PROGRESS_ACCEPTANCE_WORKFLOW_PATH` (`.github/workflows/<file>.yml`), its conclusion matches the evidence, it ran
for a push, schedule or manual run on the default branch (and no tag has the branch's name, since the API names a
tag run the same way), and the evidence date is within a day of `run_started_at`; `gh api` is pointed at the
host of `GITHUB_SERVER_URL` (GitHub Enterprise Server). GitLab (curl, `PROGRESS_READ_TOKEN`): the evidence url is a
job (never a pipeline) of this project named `PROGRESS_ACCEPTANCE_JOB`, its status matches the evidence, it is not
a tag job, it ran on the default branch, not for a merge request, and started (`started_at`) within a day. On both
the run's commit must be on the first-parent history of `origin/<default branch>` in the clone (a commit the
branch pointed at, not one merged in from another branch) and the scenario's `.feature` at that commit must have
the recorded hash (read from the clone, so check out full history and fetch the default branch). The newest run
of a scenario decides: one that cannot be confirmed (deleted, another repository, API down, commit not in the
clone) withholds `works`, with the reason, and an older pass never shows through it.

### Protect the checks

The checks run in the project's CI, so they hold only while a PR cannot edit them and only the bot can push the
bot branch:

- CODEOWNERS on `.github/` (GitLab: `.gitlab-ci.yml` and `.gitlab/`), on the vendored tools folder
  (`ARCH_TOOLS_VENDORED`) and on `docs/architecture/progress/`, owned by the project owner, code-owner review required.
- GitHub: `progress-check` and `owner-confirm-verify` required in a ruleset (or an organisation required
  workflow), so a PR that edits `progress.yml` cannot pass by changing its own check; a ruleset on the bot
  branches whose only bypass is the bot GitHub App (never "GitHub Actions": any workflow a writer pushes runs as
  `github-actions[bot]`); the App's key in an environment limited to the default branch; "Allow GitHub Actions to
  create and approve pull requests" off.
- GitLab: the bot branches protected, push and merge allowed to the bot user only; "Pipelines must succeed";
  Settings, CI/CD, Variables, "Minimum role to use pipeline variables" = `no_one_allowed`, so nobody overrides
  `ARCH_PYTHON_IMAGE`, the pins or `ARCH_TOOLS_VENDORED` for a pipeline; `PROGRESS_BOT_TOKEN` masked and scoped to
  the protected environment `progress-bot` (a plain protected variable reaches every protected branch or tag a
  Developer can push).
- Owner and login changes in `owners:` are guarded only by the code-owner review of the PR that makes them.
- Admins, bypass lists and direct pushes to the default branch skip PR checks; the nightly `--verify-runs` report
  still refuses runs the API does not confirm.

### GitHub Actions

1. Copy [github-progress.yml](github-progress.yml) to `.github/workflows/progress.yml`,
   [github-progress-bot.yml](github-progress-bot.yml) to `.github/workflows/progress-bot.yml` and
   [progress-bot-pr.sh](progress-bot-pr.sh) to `.github/progress-bot-pr.sh`.
2. Make `progress-check` and `owner-confirm-verify` required status checks (in a ruleset, see Protect the checks). Both run on every PR (and pass at
   once when `progress/` is untouched), because a path filter would leave a required check pending forever.
3. In `progress-bot.yml` set `workflows:` and `PROGRESS_ACCEPTANCE_WORKFLOW` (in both files) to the name of the
   workflow that runs the acceptance scenarios and `PROGRESS_ACCEPTANCE_WORKFLOW_PATH` (in both files) to its file
   (`.github/workflows/<file>.yml`), and make
   that workflow upload its results as the artifact `PROGRESS_RESULTS_ARTIFACT` (default `acceptance-results`).
   Only runs on the default branch from a push, a schedule or a manual dispatch are ingested.
4. Create a GitHub App for the bot: repository permissions Contents and Pull requests, both write, nothing else;
   install it on this repository only. Repository variables `PROGRESS_APP_CLIENT_ID` (the App's client id) and
   `PROGRESS_BOT_LOGIN` (`<app-slug>[bot]`); an environment `progress-bot` with deployment branches limited to the
   default branch and the secret `PROGRESS_APP_PRIVATE_KEY`. The bot jobs mint the token with
   `actions/create-github-app-token` (pinned by sha); `GITHUB_TOKEN` stays read-only. A PR the App opens runs the
   checks like any other. Keep "Allow GitHub Actions to create and approve pull requests" off. Without an App,
   mint the token in an equivalent manual step; never give the bot jobs `GITHUB_TOKEN` write access.

### GitLab CI

1. Add the jobs from [gitlab-progress.yml](gitlab-progress.yml) and copy [progress-bot-pr.sh](progress-bot-pr.sh) to
   `.gitlab/progress-bot-pr.sh` (or set `PROGRESS_BOT_SCRIPT`).
2. The acceptance job (named `PROGRESS_ACCEPTANCE_JOB`, default `acceptance`) keeps its results as an artifact
   folder named by `PROGRESS_RESULTS` (default `acceptance-results`) and writes its own URL there:
   `echo "$CI_JOB_URL" > "$PROGRESS_RESULTS/job-url"`. Evidence names that job, never the pipeline.
   `progress-ingest` runs in stage `.post`, also when that job failed.
3. `PROGRESS_BOT_TOKEN`: project access token, role Developer, scopes `api` and `write_repository`, a masked
   variable scoped to the environment `progress-bot`; make `progress-bot` a protected environment that only
   Maintainers may deploy to. (A protected variable without that scope reaches every protected branch and tag a
   Developer can push: restrict those protections, or accept the residual risk.) Set `PROGRESS_BOT_LOGIN` to that
   token's bot username (without it every MR that carries run evidence fails `progress-check`). Schedule a nightly
   pipeline for `progress-report`.
4. A masked variable `PROGRESS_READ_TOKEN` (not protected, so MR pipelines can read it): project access token,
   role Reporter, scope `read_api`, for `--verify-runs`.
5. `progress-owner-confirm` only lists the owner-confirm entries an MR adds: verifying the approval through the API
   is not done on GitLab yet. Make the step owner's approval mandatory with a CODEOWNERS approval rule
   on `docs/architecture/progress/`.
