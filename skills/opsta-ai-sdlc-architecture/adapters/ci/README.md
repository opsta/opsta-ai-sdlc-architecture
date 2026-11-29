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

A stale check that cannot run (exit 2, for example a shallow clone) passes in `warn` and fails in `block`.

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
