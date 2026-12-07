---
name: opsta-ai-sdlc-architecture
description: Use when starting a project, editing architecture docs, diagrams or code under a covers path, or on progress evidence: works, in-use, owner-confirm, acceptance scenarios, docs/architecture/progress/.
---

# Architecture diagrams that stay true to the code

AI writes code fast, so diagrams go stale fast, and a wrong diagram is worse than none. This skill fixes three
things for every project: which diagrams it must have, where they live, and how a stale one is caught.
It does not pick the drawing tool: use whatever diagram skill or tool is installed (for example a draw.io skill
such as opsta-diagrams, or the draw.io CLI). Default formats are below.

## Three kinds of diagram

| Kind | Examples | In `diagrams.yaml` | Checked for staleness |
|---|---|---|---|
| Long-lived, required | the required set below | yes, `required: true` | yes |
| Long-lived, project-specific | user journey, context map, ER, state machine, CI/CD flow | yes, `required: false` | yes |
| Short-lived | quiz or explanation pictures, feature design, spike, customer-facing version | no | no |

Short-lived diagrams live in `docs/architecture/drafts/` (or in the feature's own spec folder). When one turns out to
describe the whole system, **promote** it: move it into the long-lived folders and add it to `diagrams.yaml`.
A customer-facing picture is **derived** from the long-lived source (for example a polished drawing made from a
Mermaid flow). It is short-lived output; the source stays the one in `docs/architecture/`, and is never replaced by it.

## Every diagram names its question and its readers

Before drawing anything, write the one question it answers and who reads it. A diagram that cannot name both is
not drawn. Readers come from exactly five words: `dev`, `ops`, `security`, `owner`, `customer`.

## The required set

| File | Answers | Format |
|---|---|---|
| `01-system-context` | Who uses the system, and which outside systems does it talk to? | draw.io |
| `02-containers` | What is deployable, where is data kept, how do they talk? | draw.io |
| `03-deployment` | Where does production run? Shows the image registry, the secrets source, service-to-service calls, and what the pipeline deploys to (another environment only when its shape differs) | draw.io |
| `04-threat-model` + `04-threats.md` | Where are the trust boundaries, which threats, which mitigations? | draw.io + table |
| `flows/blueprint-<loop>.md` | Service blueprints: who does what, when, and where they get the information | Mermaid |
| `flows/<name>.md` | Other key flows (optional) | Mermaid |
| `decisions/` | What was decided and why: one file per decision (ADR) or one table file | Markdown |

Required too: the human-facing documents below (`README.md` sections, blueprints, and in the full profile
`actors.md`).

**Small project** (one deployable unit or close to it): `01-system-context` also shows the containers and there is
no `02-` file; still required are deployment, threat model + `04-threats.md`, one blueprint, and `decisions/`.
`diagrams.yaml` says which: `profile: small` or `profile: full`, with a `# profile: <why>` comment line under it.
Write it; the checker never guesses, and when you cannot tell, ask the human.

## Human-facing documents

The pictures say what runs; these say who does what and why it exists. Templates: [templates/](templates/).

| Document | Small profile | Full profile |
|---|---|---|
| `README.md` **Brief**: problem, measure, non-goals | yes | yes, plus a **Scope** per release table at its end (release, does, does not) |
| `README.md` **Actors**: actor, job in one line, artefacts they own | yes | yes |
| `README.md` **Glossary** (move to `glossary.md` past ~30 terms) | yes | yes |
| `README.md` **Quality scenarios** | optional | 3-5 rows, each measurable |
| `actors.md`: the artefact table | no | yes |
| `flows/blueprint-<loop>.md` service blueprints | 1: everyday change | 2-3: first-time setup, everyday change, rollback |

**Brief.** A human supplies the problem, the measure and the non-goals. You may draft them from the intent, then
ask a human to confirm; until they do, each line carries `[unconfirmed]`. Quality-scenario numbers come from a
human the same way.

**Service blueprint.** A journey map shows one actor's view. A blueprint adds the backstage and support rows, so
it answers who does what, when, and where they get the information. Write it as a Mermaid `sequenceDiagram`:

- the actor who starts the loop stands first; then three `box` groups named `Frontstage` (what that actor sees),
  `Backstage` (people and teams acting out of view) and `Support` (systems: repository host, pipeline, cloud);
- one participant per actor or system;
- each message may open with a step id in brackets, `Dev->>App: [J1.S3] asks for a deploy [built]`: `J<journey>.S<step>`,
  unique across all blueprints, never renumbered (the progress module below tracks steps by it); a draw.io
  reading copy of the blueprint (`drafts/blueprint-<loop>.drawio.svg`) carries the same `[J1.S3]` in each step
  box's label, so the progress overlay can find the box;
- every message ends with its status: `[built]`, `[PR <link>]`, `[planned]`, `[unconfirmed]` or `[undecided]`
  (`unconfirmed` = it may already be decided, but nobody has said it happens this way; ask. `undecided` = nobody
  has decided it yet; name the open question in a `Note`);
- a step that rests on a decision (monorepo or polyrepo, where Terraform state lives) links its ADR in
  `decisions/` in a `Note`; the decision itself is an ADR, never prose inside the blueprint.

List each blueprint in `diagrams.yaml` with `required: true` and `covers` on CI config, IaC and CODEOWNERS.

**Codes are explained where the reader meets them.** A reader who sees `L4`, `T3`, `W7`, `G7`, `D-123` or
`ADR-005` in a picture or a document must be able to tell what it means without asking. For every such code:

- the first time it appears in a file, write its plain name next to it, e.g. `L4 (cloud trusts only the pinned
  workflow)`, or link the glossary;
- it has its own glossary row whose first cell is the code (a range row such as `T1 to T5` alone is not enough
  for a reader; give each code its row). Decision numbers may instead be rows of a table in `decisions/`;
- in a picture, a code shows with its plain name at least once, and a key box (legend furniture) lists every
  code on the page with its plain name.

**The threat model starts with its vocabulary.** `04-threats.md` opens with two tables before the threat table:
the defence layers (code, plain name, what it stops, who holds the key, whether it works on every plan or tier
the project supports, and one sentence comparing it to familiar infrastructure work, e.g. "like an IAM trust policy
that accepts only the named pipeline"), then the attackers (code, plain name, who they are). Every later mention
uses the same plain names.

**`actors.md`** (full profile) holds the artefact table `Artefact | Created by | When | How they learn what to
put in it | Checked by`, one row for every box in `02-containers`, named as the box is labelled. A cell you
cannot answer from the repository stays `?` and becomes a question to a human; never fill it with a guess.

## Folder layout

```
docs/architecture/                the path is fixed in every repository; numbers 01-04 are fixed (read outside-in)
  README.md                       brief, actors, glossary, constraints, quality scenarios, a link to every diagram
  actors.md                       full profile: who creates every artefact, when, how they learn what to put in it
  diagrams.yaml                   the only list of long-lived diagrams; the checker reads this file alone
  01-system-context.drawio.svg
  02-containers.drawio.svg        (not in a small project)
  03-deployment.drawio.svg
  04-threat-model.drawio.svg
  04-threats.md
  flows/                          blueprint-<loop>.md and other Mermaid flows, no numbers in subfolders
  decisions/                      always here, never in docs/decisions/ or elsewhere
  progress/                       optional progress module: progress.yaml, scenarios/*.feature, history/
  domain/                         project-specific long-lived diagrams
  drafts/                         short-lived, never checked
  archive/                        retired diagrams
```

**Where it lives:** the folder is `docs/architecture/` in every repository, and decisions are in
`docs/architecture/decisions/`; an `architecture/` folder at the repository root is not allowed (the checker
reports it as an error), and no other location is set per project. To move an existing root folder:
`mkdir -p docs && git mv architecture docs/architecture`, then fix every path that pointed into `architecture/`:
`file:` entries in `diagrams.yaml` if they carry the folder, Markdown links into the folder (README, CLAUDE.md,
AGENTS.md, other docs), CI files that pass `--dir architecture`, and the relative links inside the moved files
that point outside it (one more `../`). Then run `check` and render the pictures once.
Starting a new project: copy `templates/` into the folder, fill every `<...>` and draw the pictures (drop
`progress/` unless you adopt the progress module below).
A complete example: [examples/self/docs/architecture/](examples/self/docs/architecture/README.md) (the skill's own folder).

## Formats

- Static views (context, containers, deployment, threat model): draw.io saved as **`.drawio.svg`, uncompressed,
  one page per file**. It shows as an image on GitHub, GitLab and Drive and stays editable. One file holds one
  view; a second view is a second file. Never keep a `.drawio` beside an exported `.svg`.
- Flows, data and state models: Mermaid in Markdown, with a three-line text summary above the code block.
- PlantUML, Structurizr DSL or D2 are allowed when the project chooses them; list those files the same way.
- XML diffs of `.drawio.svg` are not reviewable. Review the rendered picture (the CI job renders before/after PNGs).

## Language

The documentation language is a project setting: the `language:` key in `diagrams.yaml` (a language tag such
as `en`, `th`, `ja`). Without the key it is English. Write every document and every diagram label in that language;
never switch it because the user chats in another language. A project that wants another language sets the key. File names, ids,
`diagrams.yaml` keys and status labels (`[built]`, `[planned]`, ...) stay English in every language. The checker finds README
sections by their English keyword, so in an English project the headings are just `## Brief`, `## Actors`,
`## Glossary`; in any other language start the heading with that keyword: `## Brief (<word in the language>)`.

## diagrams.yaml

Copy [templates/diagrams.yaml](templates/diagrams.yaml). It is a mapping: `profile`, `language`, then the `diagrams` list.
Each entry has these keys (`ignore`, `ignore_keys` and `confirmed` are optional):

```yaml
profile: full                                    # small | full, required
language: en                                     # optional; English when omitted, set e.g. th to change
diagrams:
- id: containers                                 # lowercase, digits, dashes
  file: 02-containers.drawio.svg                 # or a list: [04-threat-model.drawio.svg, 04-threats.md]
  required: true
  question: "What runs where, and what does it talk to?"
  readers: [dev, ops, security]
  covers: ["charts/**", "deploy/**", "services/*/Dockerfile"]   # globs from the project root
  ignore: ["charts/**/README.md"]                # optional: covered files that never change this picture
  ignore_keys: ["resources.*", "replicaCount"]   # optional, YAML/JSON only: keys that never change it
  confirmed: 2026-11-29                          # optional: the day a human agreed the unchanged picture is right
```

A diagram is **stale** when the newest commit touching its `covers` is newer than the newest commit touching its
files and newer than the commit that set its current `confirmed` (a covers commit later the same day still counts).
A `covers` glob that matches nothing yet is a warning, not a failure.

A covers change counts only when the file is not matched by `ignore` and, for a `.json`, `.yaml` or `.yml` file
when the entry has `ignore_keys`, the document differs outside those keys. Key paths are dotted; `*` stands for
any one key or list index (`services.*.memory`). JSON is read fully. YAML is read with a small built-in parser
for the common subset (maps, lists, scalars, flow `[..]` `{..}`, `|` `>`, several `---` documents); a file with
anchors, aliases, tags or `<<` cannot be compared, so every change to it counts and `check` warns.

Use `ignore` and `ignore_keys` for changes that never alter the picture (memory limits, replica counts, a README
under a chart). Use `confirmed` for a one-off change a human checked. Add or widen either only when the human
asked for it, like `covers`.

## When you change code under a covers path

The diagram is part of the change. In the same PR, do one of these for every diagram whose `covers` you touched
(the Claude Code hook names them; without it, read `diagrams.yaml`). Updating is the default:

1. **Update it.** Draw what the system does now. Deployable config is part of that: a service, store or route in
   deploy files, compose, Helm, IaC or a CI deploy job is drawn, even before its source code exists. A call the
   code does not make (only planned) goes in `drafts/` or carries the label `planned`. Check every other diagram
   that shows the same thing, including the threat model when a data store, boundary or external call changes.
2. **Or confirm it.** If the picture is still right, say so to the human with the reason, show them the picture,
   and set `confirmed` to today only after they agree.

After your last edit, render every changed diagram and open each PNG (the draw.io CLI exports PNG; Mermaid
renders in the PR). A render made before a later edit does not count.

Before you finish, self-check: `python3 scripts/architecture_check.py stale --base <target branch> --worktree`
(uncommitted and untracked changes count). It must list nothing you have not reported.

Leave a diagram stale only when you cannot update it (no drawing tool, no access to the file); then name its id
as 'left stale' in your final message, with the reason.

`confirmed` records a **human** check. You never set it on your own judgement, however sure you are and however
green CI must be; with no human available, update the picture or leave the diagram stale and say so in the PR.
Also leave `required`, `covers`, `ignore`, `ignore_keys` and the required set as they are unless the human asked
for that change.

## Checking

Run [scripts/architecture_check.py](scripts/architecture_check.py) with Python 3 (stdlib only).
`scripts/` here and below is this skill's own folder (the plugin's path, or
`.kiro/skills/opsta-ai-sdlc-architecture/scripts/` in Kiro), not the project's; a project has no copy. Never write
your own check, ingest or report script in its place:

```bash
python3 scripts/architecture_check.py check                     # structure + Markdown links; exit 1 on errors (CI blocks)
python3 scripts/architecture_check.py stale --base origin/main  # PR mode; Markdown comment on stdout
python3 scripts/architecture_check.py stale --base origin/main --worktree  # self-check before you commit
python3 scripts/architecture_check.py stale --base origin/main --mode block  # CI: ARCH_STALE_MODE warn|block
python3 scripts/architecture_check.py report                    # every stale diagram, e.g. weekly
```

`stale` and `report` exit 0 nothing stale, 1 something stale, 2 no usable git history (shallow clone).
With `--mode warn` stale exits 0 even when something is stale; `--mode block` keeps 1.
The checker reads only regular files, capped per type: 1 MiB for text (Markdown, YAML, JSON) and 16 MiB for
pictures (`.drawio.svg`, `.drawio`, `.svg`, which embed images); a larger listed file is an error.
`check` errors are structure; its warnings name what only a human can fill (a `?` cell, an artefact without a
row, a template `<placeholder>`) and every code-like id (1-3 capitals, an optional dash, 1-4 digits, outside code
spans) in a diagram label or a Markdown file that has no definition row in the glossary, in `decisions/` or in a
table of the same file.

The architecture work is done when:

- `check` exits 0 and every warning it prints is in your final message;
- for every artefact in the containers view you can say who creates it, when, and how they learn what to put in
  it; every row you cannot answer is a question to a human in your final message;
- every brief line, quality number and `[unconfirmed]` step you drafted is listed for a human to confirm.

## Progress module (optional)

Use it when someone asks how far the system is: which blueprint steps are proven to work, not how many PRs merged.
Details, schema and examples: [references/progress.md](references/progress.md); start from
`templates/progress/` (delete that folder after copying `templates/` if you do not adopt it).

Every tracked step has its id in a blueprint and an entry in `progress/progress.yaml`. Its stage is **computed
from evidence** by [scripts/progress_check.py](scripts/progress_check.py); the `stage` in the file is only a claim:

| Stage | TRL | Evidence that proves it |
|---|---|---|
| `not-started` | 1-3 | none yet |
| `built` | 4-5 | a merged PR that implements the step as defined, or an owner-confirm for setup outside code |
| `works` | 6-7 | a passing `ci-run` or `acceptance-scenario` at most 14 days old, citing a scenario whose `.feature` tags the step, with `scenario_sha256` equal to that file now |
| `in-use` | 8-9 | `works`, plus an `owner-confirm` by the step owner (approving the PR, enforced by CODEOWNERS), dated on or after the passing run that made the step work |

PR evidence: a PR counts only when it implements the step as defined, not a
path rename, the repository's own CI or a prerequisite. A PR-to-step mapping you propose is a draft until a human
checks it and adds `reviewed_by: <who>` to the `pr` entry; until then `progress_check.py` warns "unreviewed" and the
report shows `built (unreviewed)` (the computed stage stays `built`). Never write `reviewed_by` yourself.

A run without a scenario id never counts; editing a `.feature` voids its old runs until it runs again; a `works`
step whose newest passing run turns 15 days old drops back to `built`. `hill` (uphill or downhill) is required
until a step works; you may draft it, always with `draft: true`, which only the owner removes. A step that is
partly built is `built` with a `note`, not a stage of its own.

Who writes what: humans write titles, owners, hills and the `.feature` files (review every `.feature` change like
code: a loose scenario makes `works` loose); CI writes run evidence; the step owner alone confirms.
**You never set `stage: works` or `in-use`, and never write run or owner-confirm evidence yourself**, however sure
you are; run `progress_check.py` and report what it computes. When asked to (an owner on holiday, a failing
scenario), explain the only path instead: `works` needs a CI run of the human-owned scenario; `in-use` needs the
step owner to approve the PR that adds the `owner-confirm` (CODEOWNERS, checked by `progress_confirm.py`); editing
a `.feature` voids its old runs and needs the owner's review. `progress/` never makes a diagram stale and is never a
`covers` target. `python3 scripts/progress_report.py --history docs/architecture/progress/history` writes
`progress.md`, `progress.json` (the executive view: stage counts, proven steps with links and age, hills; never PR
or commit counts) and a dated copy. `check` verifies that every step id in `progress.yaml` is in a blueprint.
Add `--overlay` for the picture: each blueprint's draw.io reading copy (`drafts/blueprint-<loop>.drawio.svg`, or
a journey's `drawio:` path) copied to `progress/overlay-<loop>.drawio.svg` with every step box recoloured by the
computed stage and a legend (the reading copy's own legend is dropped from the overlay, so only the stage legend
shows); `--render --out DIR` adds a PNG in DIR when the draw.io CLI exists. Overlays are generated output:
never edit, list in `diagrams.yaml`, or hand-colour one; a box the overlay cannot find is a warning to fix in the
reading copy's labels.

What it guarantees: `works` is the newest run of the scenario, confirmed by the platform API (`--verify-runs` in
CI: the acceptance workflow file or job, the default branch's first-parent history, the scenario file at its
commit), passing, of a human-reviewed scenario, at most 14 days old (`freshness_days` may only lower it). A later
failure, or a newer run the API cannot confirm, takes it away; the run history is append-only, so no PR can delete
it. Run evidence comes from the ingest bot, a GitHub App or GitLab bot user: CI fails any other PR that adds it,
but git names are plain text, so this rests on the platform letting only the bot push the bot branch.
That is only as strong as the protection of `.github/` (or the GitLab CI files), the bot branch and the owner's
review; admins and direct pushes can bypass it. GitLab owner-confirm is not verified yet, and a loose scenario
gives a loose `works`.

### Protect the checks

When a project adopts the module, tell the owner to set up (details in
[references/progress.md](references/progress.md#protect-the-checks)): CODEOWNERS on `.github/` (or `.gitlab-ci.yml`)
and any vendored tools folder, owned by the owner; `progress-check` and `owner-confirm-verify` as required checks
in a ruleset or required workflow, so a PR cannot edit its own check; the bot is a dedicated GitHub App (never
`GITHUB_TOKEN`) whose key sits in an environment limited to the default branch, and a ruleset (GitLab: protected
branch) lets only it push the bot branches; on GitLab "Minimum role to use pipeline variables" = `no_one_allowed`
and `PROGRESS_BOT_TOKEN` scoped to a protected environment.

## Harness adapters

- Claude Code: the plugin's hooks remind you once per diagram per session: after an edit under its `covers`, and
  at Stop for anything changed in the work tree (Bash edits included) whose diagram did not change.
- CI (GitHub Actions, GitLab CI): [adapters/ci/README.md](adapters/ci/README.md): blocking `check`, a stale
  comment that warns or blocks per project (`ARCH_STALE_MODE=warn|block`, default warn), and before/after PNGs of
  changed diagrams; the checker is the release file pinned by sha256. With the progress module also
  `progress-check`, `owner-confirm-verify` and one bot PR that adds acceptance evidence and the nightly report.
  The pipeline runs no AI: you update the diagrams here, in the developer's harness, before the PR.
- Kiro: [adapters/kiro/README.md](adapters/kiro/README.md): steering and hooks; the Stop hook names the diagrams owed.
- AWS AI-DLC: [adapters/aidlc/README.md](adapters/aidlc/README.md): diagrams at the end of Inception and per Unit.

## Red flags

| Thought | Reality |
|---|---|
| "I checked the code myself, so I can bump `confirmed`." | `confirmed` means a human looked. Update the picture or ask. |
| "CI will fix the stale diagram after I push." | The pipeline has no AI. Update the picture here, in this change. |
| "This memory bump never matters; I'll add it to `ignore_keys`." | Only when the human asked. Otherwise update or ask for `confirmed`. |
| "Put it in `architecture/` at the root, ADRs in `docs/adr/`." | Always `docs/architecture/`; decisions in `docs/architecture/decisions/`. |
| "Keep `x.drawio` and export `x.svg` next to it." | One `.drawio.svg`, uncompressed, one page. |
| "Context is enough for now; threat model later." | The required set is the minimum, even for a demo. |
| "The XML edit looks right." | Render it after the last edit and open the PNG. |
| "The new service will call X soon, draw it now." | Draw what the code does now; planned calls go in `drafts/` or are labelled `planned`. |
| "The service has no source code yet, so I won't draw it." | It is in deploy config, so it runs: draw it. Only calls the code does not make are planned. |
| "I'll report it as left stale instead." | Update is the default; 'left stale' only when you cannot update, with the reason. |
| "The owner is offline; I'll write the problem and measure myself." | Draft them marked `[unconfirmed]` and list them as questions. |
| "Nobody wrote down who creates it; I'll put the likely team." | The cell stays `?`, and it is a question to a human. |
| "Everyone on the project knows what L4 and D-123 mean." | The reader is not on the project. Plain name on first use, a glossary row per code, a key box in the picture. |
| "Nobody decided it, so I'll mark the step `[unconfirmed]`." | `[unconfirmed]` = may be decided, not confirmed. Not decided yet = `[undecided]`, with the open question in a `Note`. |
| "Monorepo or polyrepo fits in a blueprint note." | It is an ADR in `decisions/`; the blueprint step links it. |
| "Polish the main picture for the customer." | Make a derived copy in `drafts/`; the source stays. |
| "The tests pass locally, so I'll mark the step `works`." | Never set `works`/`in-use`. CI records the run; the checker computes the stage. |
| "The scenario is too strict; I'll loosen it so the step passes." | The `.feature` is the human's contract. Ask; an edit voids old runs anyway. |
| "I'll renumber the steps so the ids read in order." | Ids are permanent. New steps take the next free number. |
