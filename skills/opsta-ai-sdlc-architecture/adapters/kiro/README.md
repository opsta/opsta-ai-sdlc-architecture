# Kiro adapter for opsta-ai-sdlc-architecture

Puts the skill, one always-on steering file and the hooks into a project's `.kiro/` folder, for Kiro CLI V3 and
Kiro IDE 1.x. There is no installer: you (the agent) run the steps below, or a human copies the files by hand.
Updating is the same steps again.

What ends up in the project:

| Path | What it does |
|---|---|
| `.kiro/skills/opsta-ai-sdlc-architecture/` | The skill itself, this adapter included. Kiro loads it by its description. |
| `.kiro/steering/opsta-ai-sdlc-architecture.md` | `inclusion: always`: read `diagrams.yaml` before editing code; a change under a diagram's `covers` updates the diagram in the same change; never set `confirmed` alone. |
| `.kiro/hooks/opsta-ai-sdlc-architecture-record.json` | Kiro CLI V3 and IDE: after each agent file edit, notes which diagrams' `covers` it touched. Silent. |
| `.kiro/hooks/opsta-ai-sdlc-architecture-stop.json` | Kiro CLI V3: at the end of a turn, when code under a diagram's `covers` changed and the diagram did not, blocks the stop once per diagram, so the agent updates the diagram or asks the human to confirm it. |
| `.kiro/hooks/opsta-ai-sdlc-architecture-stop-ide.json` | Kiro IDE: the same check, but it asks the human once per diagram per session (the IDE cannot make the agent continue). |
| `.kiro/skills/opsta-ai-sdlc-architecture/INSTALLED` | Which version of the skill is installed (written by step 4). |

Every hook file calls `python3 .kiro/skills/opsta-ai-sdlc-architecture/adapters/kiro/hooks/covers-kiro.py`, so the
hook script updates with the skill. Kiro runs hook commands in the project root. The hooks need `python3` on
`PATH` (on Windows, change `python3` to `python` or `py` in the three JSON files); without it they do nothing.

## Install or update (agent steps)

Source: `https://github.com/opsta/opsta-ai-sdlc-architecture`, folder `skills/opsta-ai-sdlc-architecture`. The
repository is public: no sign-in is needed.

Pick a version first. Pinning to a release tag is recommended: everyone on the project gets the same rules and
the same checker until someone moves the pin on purpose. Use the same tag as `ARCH_CHECKER_VERSION` in the
project's CI (see `adapters/ci/README.md`). Release tags are listed with
`git ls-remote --tags https://github.com/opsta/opsta-ai-sdlc-architecture.git` (or on the Releases page).
Leaving `ref` empty installs the newest commit of the default branch ("latest"), which can change under you.

Run from the project root, in a shell (bash, zsh, or Git Bash on Windows):

```bash
# 1. Fetch only the skill folder of the chosen release into a temporary directory.
ref=v2.1.2   # release tag to install; empty = latest commit of the default branch
tmp=$(mktemp -d)
git clone --depth 1 --filter=blob:none --sparse ${ref:+--branch "$ref"} \
  https://github.com/opsta/opsta-ai-sdlc-architecture.git "$tmp/src"
git -C "$tmp/src" sparse-checkout set skills/opsta-ai-sdlc-architecture
src="$tmp/src/skills/opsta-ai-sdlc-architecture"
test -f "$src/SKILL.md" || { echo "skill folder not found at ${ref:-the default branch}; stopping, nothing was changed"; false; }
# If the line above failed, stop here: the next step deletes the installed copy.

# 2. Replace the installed skill folder (removes files the new version dropped).
mkdir -p .kiro/skills .kiro/steering .kiro/hooks
rm -rf .kiro/skills/opsta-ai-sdlc-architecture
cp -R "$src" .kiro/skills/opsta-ai-sdlc-architecture

# 3. Copy the steering file and the hook files.
a=.kiro/skills/opsta-ai-sdlc-architecture/adapters/kiro
cp "$a/steering/opsta-ai-sdlc-architecture.md" .kiro/steering/
cp "$a/hooks/opsta-ai-sdlc-architecture-record.json" .kiro/hooks/     # Kiro CLI V3 and Kiro IDE
cp "$a/hooks/opsta-ai-sdlc-architecture-stop.json" .kiro/hooks/       # Kiro CLI V3
cp "$a/hooks/opsta-ai-sdlc-architecture-stop-ide.json" .kiro/hooks/   # Kiro IDE (skip if nobody uses the IDE here)

# 4. Record the installed version: the git tree id of the skill folder changes only when the skill changes.
{ echo "source: https://github.com/opsta/opsta-ai-sdlc-architecture skills/opsta-ai-sdlc-architecture"
  echo "ref: ${ref:-latest}"
  echo "tree: $(git -C "$tmp/src" rev-parse HEAD:skills/opsta-ai-sdlc-architecture)"
  echo "commit: $(git -C "$tmp/src" rev-parse --short HEAD) $(git -C "$tmp/src" log -1 --format=%cs)"
} > .kiro/skills/opsta-ai-sdlc-architecture/INSTALLED
cat .kiro/skills/opsta-ai-sdlc-architecture/INSTALLED

# 5. Clean up.
rm -rf "$tmp"
```

Then tell the user what was installed and the `tree:` line. If the project is in git, ask the user before
committing; with a yes, commit only those paths, `git add -- .kiro && git commit -m "..." -- .kiro`, so the
whole project gets the same rules and nothing else staged goes in with it. A project without `docs/architecture/`
yet: follow the skill ("Starting a new project") to create it.

To move to a newer release, set `ref` in step 1 to the new tag and run steps 1 to 5 again; read the release notes
first and move `ARCH_CHECKER_VERSION` and `ARCH_CHECKER_SHA256` in CI with it. After asking the user, commit only
those paths in one commit, `git add -- .kiro <ci-file> && git commit -m "..." -- .kiro <ci-file>`, so the whole
project moves together. To try an unreleased version, set `ref` to a branch name, or leave it empty.

## Check the installed version

```bash
cat .kiro/skills/opsta-ai-sdlc-architecture/INSTALLED
```

Is there a newer release? List the tags (command above) and compare with the `ref:` line. Has the pinned release
or the default branch changed since the install? Run step 1 above and compare:

```bash
git -C "$tmp/src" rev-parse HEAD:skills/opsta-ai-sdlc-architecture   # same as the "tree:" line = up to date
```

A different tree id means the skill changed: run steps 2 to 5. No `INSTALLED` file means a hand copy or an install
older than this README: run the full install.

## Manual copy

No access to the repository (for example a team without network access to it)? Download
`opsta-ai-sdlc-architecture.zip` from the repository's Releases page (or get it from whoever shares the skill with
you): it holds the skill folder at its root. Unzip it into `.kiro/skills/` (giving
`.kiro/skills/opsta-ai-sdlc-architecture/`), then do steps 2 and 3 of the list below. To update, replace the
folder with a newer zip.

Copy these by hand from the skill folder (`skills/opsta-ai-sdlc-architecture/` in the repository, or a local copy):

1. The whole `opsta-ai-sdlc-architecture/` folder to `.kiro/skills/opsta-ai-sdlc-architecture/` (the folder name
   must stay `opsta-ai-sdlc-architecture`: Kiro requires it to match the skill's `name`).
2. `adapters/kiro/steering/opsta-ai-sdlc-architecture.md` to `.kiro/steering/`.
3. `adapters/kiro/hooks/opsta-ai-sdlc-architecture-record.json`, `opsta-ai-sdlc-architecture-stop.json` and, for
   Kiro IDE, `opsta-ai-sdlc-architecture-stop-ide.json` to `.kiro/hooks/`. Do not copy `covers-kiro.py` there:
   the hooks call it inside the skill folder.
4. Optionally write `.kiro/skills/opsta-ai-sdlc-architecture/INSTALLED` with where and when you copied it from.

For all projects of one user, the same layout under `~/.kiro/` works for the skill and the steering. Keep the
hooks per project: their commands use a project-relative path.

## How the hooks work, and why this way

- **No reminder at the moment of the edit.** Kiro has a `PostToolUse` trigger on both surfaces, but nothing it
  prints reaches the agent: tested on Kiro CLI 3.7.0 with `--v3` (plain text and JSON `additionalContext` both
  ignored), and AI-DLC measured the same on Kiro IDE 1.2.37. So the record hook only writes, per session, which
  diagrams' `covers` the agent's edits touched (and which diagram files it edited) to a private per-user folder
  (`opsta-ai-sdlc-architecture-<uid>` under `$XDG_RUNTIME_DIR` or the temp folder, mode 700, never a symlink).
- **Kiro CLI V3: one block at the end of the turn.** The Stop hook adds the uncommitted changes in the git work tree
  (edits made with shell commands are not seen by the record hook) and lists every diagram whose `covers` changed
  while none of its own files did. It prints `{"decision":"block","reason":...}` once per diagram per session; the
  agent takes one more turn and updates the diagram or asks the human (tested on 3.7.0). Kiro documents the block
  only for SubagentStop; on V3 it works for Stop as well (also used by the opsta-ai-sdlc-quiz adapter).
- **Kiro IDE: ask the human.** The IDE cannot make the agent continue on Stop, so the IDE hook uses `confirm`:
  `confirmCommand` hides the question unless a diagram is owed and the human was not asked about it in this
  session; the question names the diagrams. "Yes" runs the script with `--note`, which prints the reminder; if the
  IDE does not pass that text to the agent, the human says "update the architecture diagrams". Not tested live on
  the IDE.
- **Kiro CLI V2 engine** (the default for `--no-interactive` without `--v3`): the hook files do not run. The skill
  and the steering still work, and CI's `stale` job still comments on the PR.
- **Both Stop files in one project.** The CLI also reads the IDE file and the IDE the CLI file. Install only the
  files for the surface the project uses; if both are used, install both (the IDE ignores the CLI block).
- **What reaches the model:** only diagram ids that pass a strict allow-list (lowercase letters, digits, dashes)
  and the architecture folder path. Nothing else from repository files is echoed. On any problem the hooks print
  nothing (or `{"skip":true}`) and exit 0.
