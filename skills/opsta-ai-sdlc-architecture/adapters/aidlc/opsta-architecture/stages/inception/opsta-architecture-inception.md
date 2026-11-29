---
slug: opsta-architecture-inception
number: 2.92
name: "opsta-architecture: architecture diagrams"
plugin: opsta-architecture
phase: inception
execution: ALWAYS
condition: Always executes once at the end of Inception, after Units Generation and before Construction, wherever Units Generation runs.
lead_agent: aidlc-architect-agent
support_agents:
  - aidlc-devsecops-agent
mode: inline
produces:
  - opsta-architecture-inception-record
consumes:
  - artifact: requirements
    required: false
  - artifact: components
    required: false
  - artifact: decisions
    required: false
  - artifact: contract-summary
    required: false
  - artifact: unit-of-work
    required: false
  - artifact: unit-of-work-dependency
    required: false
requires_stage:
  - units-generation
scopes:
  - enterprise
  - feature
  - mvp
  - classic
  - workshop
ars:
  targets: [iae, ua]
  cost: 1
  role: core
inputs: Inception artifacts (requirements, domain design components and decisions, contracts, units of work and their dependencies), the project's architecture folder if it exists
outputs: the long-lived diagrams in the project's architecture folder, opsta-architecture-inception-record.md (under this stage's record dir, engine-resolved)
---

# opsta-architecture: architecture diagrams (end of Inception)

MANDATORY: Follow stage-protocol.md for approval gates, question format, and completion messages.

The Inception has designed the whole system and split it into Units. Before any Unit is built, draw that design
as the project's long-lived diagrams, so Construction changes them instead of starting without them. This stage
runs the `opsta-ai-sdlc-architecture` skill; it does not copy the skill's rules.

## Steps

### Step 1: Load the skill and the Inception

Open the `opsta-ai-sdlc-architecture` skill: the folder whose `SKILL.md` has
`name: opsta-ai-sdlc-architecture` (`.claude/skills/`, `.kiro/skills/`, `.agents/skills/`, or the harness's plugin
folder). Read its `SKILL.md`. If it is not installed, stop and tell the human: the `opsta-architecture` plugin
needs it.

Read the Inception artifacts of this record: requirements (quality attributes and constraints), the domain design
components and decisions, the contracts (if any), the units of work and their dependencies. Find the project's
architecture folder (`architecture/`, or the folder named by a line `opsta-ai-sdlc-architecture folder: <path>`
in `CLAUDE.md` or `AGENTS.md`) and read its `diagrams.yaml` if it exists.

### Step 2: Create or update the long-lived diagrams from the whole-system design

- **No architecture folder yet:** create it from the skill's `templates/`. Set `profile` from the units of work:
  `small` when the design has one deployable unit or close to it, else `full`. If you are not sure, ask the human
  which one; do not guess.
- **Folder exists:** update every long-lived diagram the Inception changed: new or removed deployable units, data
  stores, external systems, trust boundaries, and the main flows.
- Draw the required set of the profile, including the service blueprints and the README brief, actors and
  glossary (full profile: `actors.md` too). Take the problem, measure and non-goals from the intent and mark
  each line `[unconfirmed]` until a human confirms it; an artefact row nobody can answer stays `?` and goes to
  the human as a question. Add other key flows the requirements name.
  Put the domain design decisions that shape the architecture in `decisions/` (one file per decision or one
  table), each linking to the Inception artifact it came from.
- Set each diagram's `covers` to the code paths the Units will create or change (they may not exist yet; the
  checker only warns).
- Write in the language set in `diagrams.yaml` (`language:`; English when not set), whatever language the
  Inception artifacts or the chat use.
- Render every picture you changed and look at it before calling it done. Do not set `confirmed`: nothing was
  confirmed unchanged here.

### Step 3: Check and record

Run the skill's checker `check` (from the project root:
`python3 <skill folder>/scripts/architecture_check.py check`). Fix every error before you go on. Then write
`opsta-architecture-inception-record.md` in this stage's record dir:

```markdown
# opsta-architecture: architecture diagrams

## Diagrams
one line per diagram created or changed: id, file, the Inception artifact it rests on

## Check
the last line of `check` (errors, warnings) and the profile

## Open questions
anything the design leaves open that a picture had to show (also asked in Step 5)
```

### Step 4: Open the Approval Gate

Run `{{INVOKE}} engine orchestrate report --stage opsta-architecture-inception --result awaiting-approval`.

### Step 5: Present Completion & Request Approval

Completion emoji: :triangular_ruler:
Review path: the project's architecture folder and this stage's engine-resolved record dir. Show the rendered
pictures.
Standard 2-option approval (Approve / Request Changes).
STOP for the human response. Report Approve with
`--result approved --user-input '<exact choice>'`; report
Request Changes with `--result rejected --user-input '<feedback>'`, revise the
diagrams, then report `--result revised` before re-presenting.

## Learn

While running this stage, record observations in the engine-created
`<record>/<phase>/<stage>/memory.md`. Treat it as an output-only target:
never read, probe, create, or initialize it. Follow the active harness's
diary-write discipline when inserting entries under Interpretations,
Deviations, Tradeoffs, and Open questions, each with an ISO 8601 timestamp.
