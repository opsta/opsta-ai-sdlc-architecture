# Architecture of opsta-ai-sdlc-architecture

A worked example: the skill's own `docs/architecture/` folder, written with the skill itself (small profile, English).
The skill tells every project which architecture diagrams it keeps, where they live, and how a stale one is caught.
Its source is [SKILL.md](../../../../SKILL.md); copy this folder's shape, not its content.

## Brief

- **Problem:** AI writes code fast, so architecture pictures fall behind fast, and a wrong picture is worse than
  none. Readers of today's pictures still cannot tell who does what, and when.
- **Measure:** the share of pull requests where the checker flagged a diagram and the diagram was fixed in the
  same pull request; every project has the complete required set. Reviewed after the first three projects.
- **Non-goals:** no required drawing tool, no model-as-code (Structurizr), no AI in the pipeline; the stale check
  blocks a merge only in projects that set `ARCH_STALE_MODE=block`.

## Actors

| Actor | Job (one line) | Artefacts they own |
|---|---|---|
| Developer | asks the AI agent for changes, reviews the pictures in the pull request | the pull request, a `confirmed` date after checking a picture |
| AI agent | changes code and pictures in the same pull request, renders and looks at every changed picture | files in `docs/architecture/` |
| System owner | writes the brief, makes the decisions recorded in `decisions/` | the brief, `decisions/` |
| CI maintainer | adds the checker jobs and chooses whether a stale diagram warns or blocks | the CI file, `ARCH_STALE_MODE` |

## Goals

- Tell every project which pictures it must have, where they are kept, and how a picture that no longer matches
  the code is found.
- Long-lived pictures are updated by the AI agent in the developer's harness, in the same pull request as the
  code. When they are not, CI says so (warns or blocks, as the project chooses). CI runs no AI.
- Work with Claude Code, Kiro, AWS AI-DLC, and CI on both GitHub Actions and GitLab CI.

## Constraints

- The skill does not pick a drawing tool. Defaults: draw.io for static views, Mermaid for flows.
- draw.io pictures are stored as `.drawio.svg`, uncompressed, one page per file.
- The checker is one Python file, standard library only. The structure check blocks a merge; the stale check
  warns by default and blocks with `ARCH_STALE_MODE=block`.
- Files or YAML/JSON keys that never change a picture are excluded per diagram with `ignore` and `ignore_keys`.
- The skill has one source; the public repository is an export of it.

## Diagrams

A small project, so the system context also shows the parts inside the skill and there is no containers view.
The list the checker reads: [diagrams.yaml](diagrams.yaml).

| Diagram | Answers |
|---|---|
| [01-system-context.drawio.svg](01-system-context.drawio.svg) | Who uses the skill, what is inside it, and which outside systems does it talk to? |
| [03-deployment.drawio.svg](03-deployment.drawio.svg) | Where is the skill published from, and where does the checker run? |
| [04-threat-model.drawio.svg](04-threat-model.drawio.svg) and [04-threats.md](04-threats.md) | Where are the trust boundaries, which threats, and which mitigations? |
| [flows/blueprint-change.md](flows/blueprint-change.md) | When a pull request changes covered code, how are the pictures updated and reviewed until the merge? |

## Decisions

[decisions/README.md](decisions/README.md): one table, one row per decision.

## Glossary

| Term | Meaning |
|---|---|
| covers | the code paths a picture describes; a change there may make the picture wrong |
| confirmed | the day a human looked at an unchanged picture and agreed it is still right (an AI never sets it) |
| profile | `small` or `full`: which set of pictures the project must keep |
| blueprint | a service blueprint: a Mermaid sequence of one work loop in Frontstage, Backstage and Support rows |
| stale | a picture whose covered code changed after the picture was last changed or confirmed |
| ignore | globs of files that covers matches but that never change the picture |
| ignore_keys | keys inside YAML or JSON files that never change the picture, e.g. `services.*.memory` |
| ARCH_STALE_MODE | a CI setting of the project: `warn` comments and passes (default), `block` fails the job |
| L1 | defence layer: pipeline without AI |
| L2 | defence layer: hooks pass names, not content |
| L3 | defence layer: manifest under code owners |
| L4 | defence layer: sealed render job |
| L5 | defence layer: pinned checker and image |
| T1 | attacker: content author |
| T2 | attacker: fork contributor |
| T3 | attacker: supply-chain attacker |
