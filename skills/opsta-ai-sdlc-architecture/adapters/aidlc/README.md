# AI-DLC adapter: the `opsta-architecture` plugin

An AWS AI-DLC (`awslabs/aidlc-workflows`) plugin that runs the `opsta-ai-sdlc-architecture` skill at the points
of the AI-DLC workflow where the design changes. The plugin only says **where**; every rule (which diagrams, the
folder, `diagrams.yaml`, `covers`, `confirmed`, the checker) stays in the core skill (`../../SKILL.md`). Install
both: the plugin without the skill stops and asks for it.

Built and tested against AI-DLC **2.11.5** (`aidlc plugin validate`: valid; `aidlc plugin test --install`:
`Plugin test: CLEAN`; composed together with the `opsta-quiz` plugin).

## Where it runs

| Point | Where | What | How it is wired |
|---|---|---|---|
| 1 | End of Inception: after Units Generation and Delivery Planning, before Construction | create the architecture folder, or update the long-lived diagrams, from the whole-system design; `check`; own approval gate | stage `opsta-architecture-inception` |
| 2 (per Unit) | Infrastructure Design, after Step 5 (artifacts written), before the completion handoff | update the diagrams this Unit touches (by `covers` and by subject: deployment, data stores, external calls, trust boundaries); `check` | contribution `contributions/construction/infrastructure-design.md` (`before-step:6`) |
| 2 fallback (per Unit) | Code Generation, after Step 4 (code written), before the code summary | diagrams whose `covers` the Unit's code touched and that point 2 did not update (Infrastructure Design is conditional and can be skipped); update or have a human confirm; `check` | contribution `contributions/construction/code-generation.md` (`before-step:5`) |

Why a stage at the end of Inception and contributions in Construction: in AI-DLC 2.11.5 a plugin stage always
compiles after every core stage of its phase (ordering a plugin stage before a core stage is upstream RFC #1100),
and a per-Unit plugin stage would run only after that Unit's Code Generation. The end of Inception is the one
point where "after every core stage" is the right place, so it is a real stage with its own approval gate and a
record (`opsta-architecture-inception-record`). The per-Unit points must sit inside core stages, so they are
spliced in under a heading that starts with `(opsta-architecture, per Unit)` so the human still sees them.

Stage number: the `number:` in the stage file (2.92) is only an ordering hint. AI-DLC numbers a new plugin stage
itself on its first compile, past its phase's highest number: 2.10 after Delivery Planning (2.9), or 2.11 when
another plugin's Inception stage (such as `opsta-quiz-inception`) was composed first (upstream
`docs/reference/18-plugin-mechanism.md`, "Number seeding for NEW slugs").

## Files

```text
adapters/aidlc/
  README.md                                          this file
  opsta-architecture/                                the plugin root (folder name = plugin name)
    .aidlc-plugin/plugin.json                        manifest: stages + contributions
    stages/inception/opsta-architecture-inception.md point 1
    contributions/construction/infrastructure-design.md  point 2
    contributions/construction/code-generation.md        point 2 fallback
```

## Install (steps an agent can follow)

Placeholders: `<skill>` is the `opsta-ai-sdlc-architecture` folder (this README is at
`<skill>/adapters/aidlc/README.md`); `<project>` is the AI-DLC project; `<out>` is any empty build folder outside
the project. AI-DLC must already be set up in the project (`aidlc config`), and `aidlc` must be on `PATH` (on a
copy install use `bun <harness-dir>/tools/aidlc.ts` wherever `aidlc` is written below). Use a release tag of the
skill (see `../kiro/README.md` for fetching one) so the plugin and the CI checker pin match.

1. **Install the core skill** into the project's skills folder, if the harness does not already have it from a
   plugin:

   ```bash
   cp -r <skill> <project>/.claude/skills/opsta-ai-sdlc-architecture     # Claude Code
   cp -r <skill> <project>/.kiro/skills/opsta-ai-sdlc-architecture       # Kiro IDE / Kiro CLI
   ```

   On Claude Code the `opsta-ai-sdlc-architecture` plugin also works, and adds the edit hook of
   `adapters/claude-code/`; on Kiro, also install the Kiro adapter (`../kiro/README.md`).
2. **Validate and build** the plugin for the harness (`claude`, `kiro` for Kiro IDE and Kiro CLI v3, `kiro-v2`,
   `codex`, ...):

   ```bash
   aidlc plugin validate <skill>/adapters/aidlc/opsta-architecture
   aidlc plugin build claude <out>/opsta-architecture --plugin-root <skill>/adapters/aidlc/opsta-architecture
   ```

   Both must exit 0. The warning `compose-hook-absent` is expected: build injects the current hook.
3. **Compose it into the project.** Pick one:
   - Any harness, no host store (tested on Claude Code):

     ```bash
     cd <project>
     AIDLC_PLUGIN_ROOT=<out>/opsta-architecture AIDLC_PROJECT_DIR=<project> AIDLC_HARNESS_DIR=.claude \
       aidlc engine plugin sync
     ```

     Use `AIDLC_HARNESS_DIR=.kiro` for Kiro. Expect `plugin sync complete`.
   - Claude Code host store (not tested here): `<out>/opsta-architecture` carries
     `.claude-plugin/marketplace.json` (catalogue `opsta-architecture-plugins`). In Claude Code run
     `/plugin marketplace add <out>/opsta-architecture`, then
     `/plugin install opsta-architecture@opsta-architecture-plugins`; its SessionStart hook composes on the next
     session.
   - Kiro folder drop: build with `kiro` instead, copy `<out>/opsta-architecture/.kiro` into `<project>/`, then
     run the sync above with `AIDLC_PLUGIN_ROOT=<project>/.kiro/aidlc-plugins/opsta-architecture` and
     `AIDLC_HARNESS_DIR=.kiro`.
4. **Check** that it composed:

   ```bash
   grep -c 'plugin:opsta-architecture' <project>/.claude/aidlc-common/stages/construction/infrastructure-design.md  # 2 or more
   grep -c 'plugin:opsta-architecture' <project>/.claude/aidlc-common/stages/construction/code-generation.md        # 2 or more
   grep -o '"opsta-architecture-inception"' <project>/.claude/tools/data/stage-graph.json | sort -u
   ```

   Before composing into a real project you can dry-run it on a temporary copy:
   `aidlc plugin test <skill>/adapters/aidlc/opsta-architecture --install <project> --harness claude` (must print
   `Plugin test: CLEAN`).
5. **Commit, after asking the user:** with a yes, commit only the changed paths,
   `git add -- .claude && git commit -m "..." -- .claude` (or `.kiro`), so teammates get the same workflow and
   nothing else staged goes in with it.

## Update

- **New version of the skill or the plugin:** copy the skill folder again (step 1), then build and sync again
  (steps 2-3). Compose is idempotent and replaces the old fragments.
- **After an AI-DLC upgrade or reinstall** (`aidlc config` again, a new runtime): the stock stage files come back
  without the fragments. Run the sync of step 3 again (or `/aidlc plugin sync`), then check (step 4).
  `/aidlc --doctor` shows a broken state as "Composed plugin surface".
- **Turn it off for one project:** `aidlc engine plugin select` with the plugin list minus `opsta-architecture`.

## How it composes with the core skill

- The stage and fragment text names the skill's sections and checker and only adds the AI-DLC inputs: the
  Inception artifacts (point 1), the Unit's infrastructure specification (point 2) and the Unit's code (fallback).
- `confirmed` is never set by the plugin's points on their own: point 1 and point 2 change pictures; only the
  fallback may set it, after a human looked at an unchanged picture and agreed.
- The skill's own triggers, the Claude Code and Kiro hooks and the CI jobs still hold inside AI-DLC; the plugin
  makes sure the diagrams are drawn at Inception and touched per Unit even when no hook runs.
