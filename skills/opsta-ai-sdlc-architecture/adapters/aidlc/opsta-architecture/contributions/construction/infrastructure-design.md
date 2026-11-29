---
target: infrastructure-design
plugin: opsta-architecture
fragments:
  - anchor: before-step:6
    order: 100
---

## fragment: before-step:6

### Step 5b (opsta-architecture, per Unit): Update the diagrams this Unit touches

This Unit's infrastructure specification is written; its code is not. Bring the project's long-lived diagrams in
line with it now, following the `opsta-ai-sdlc-architecture` skill (`SKILL.md`, "When you change code under a
covers path").

1. Read the project's `diagrams.yaml` (`architecture/`, or the folder a line
   `opsta-ai-sdlc-architecture folder: <path>` in `CLAUDE.md` or `AGENTS.md` names). List the diagrams this Unit
   touches: those whose `covers` match paths this Unit will create or change, and those whose subject the
   infrastructure specification changes (deployment, containers, data stores, external calls, trust boundaries;
   a new data store, boundary or external call also changes the threat model).
2. Update each listed diagram and, for a new path, add it to that diagram's `covers`. Render every picture you
   changed and look at it. Do not set `confirmed`.
3. Run the skill's checker `check` and fix every error. In the completion message of Step 7, list the diagrams
   you changed, or say "no diagram touched" with the reason.
