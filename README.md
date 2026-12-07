# opsta-ai-sdlc-architecture

An agent skill that sets which architecture diagrams every project keeps, where they live, and how a diagram that
no longer matches the code is caught. The folder is `docs/architecture/` in every repository (never
`architecture/` at the root). `docs/architecture/diagrams.yaml` lists each long-lived diagram with the question
it answers, its readers and the code paths it covers; when a change touches those paths, the diagram is updated in
the same pull request or a human confirms it is still right.

See a finished example: [`skills/opsta-ai-sdlc-architecture/examples/self/docs/architecture/`](skills/opsta-ai-sdlc-architecture/examples/self/docs/architecture/README.md),
the skill's own architecture folder (small profile: system context, deployment, threat model, a service
blueprint and a decision table).

The skill is plain Markdown plus one Python 3 standard-library checker in
[`skills/opsta-ai-sdlc-architecture/`](skills/opsta-ai-sdlc-architecture/SKILL.md) (Agent Skills format).

## Install

### Claude Code

```text
/plugin marketplace add opsta/opsta-ai-sdlc-architecture
/plugin install opsta-ai-sdlc-architecture@opsta-ai-sdlc-architecture
```

The plugin adds the skill and two hooks. A PostToolUse hook (Edit, Write, MultiEdit): after an edit under a
diagram's `covers`, it reminds the agent once per diagram per session. A Stop hook: agents also edit through the
shell, so when the agent stops it compares the session's edits, uncommitted changes and untracked files with each
diagram's `covers`, and reminds the agent once per diagram per session about a diagram whose code changed while
none of its own files did. Both hooks need `python3` and stay silent without it.

### Other agents

Copy `skills/opsta-ai-sdlc-architecture/` to `.agents/skills/opsta-ai-sdlc-architecture/` in the project (or to
the agent's own skills folder).

### Kiro and AWS AI-DLC

- Kiro IDE and Kiro CLI:
  [`adapters/kiro/README.md`](skills/opsta-ai-sdlc-architecture/adapters/kiro/README.md) (skill, always-on
  steering, hooks; install pinned to a release tag).
- AWS AI-DLC: the `opsta-architecture` plugin in
  [`adapters/aidlc/`](skills/opsta-ai-sdlc-architecture/adapters/aidlc/README.md).

### CI

[`skills/opsta-ai-sdlc-architecture/adapters/ci/`](skills/opsta-ai-sdlc-architecture/adapters/ci/README.md):
GitHub Actions and GitLab CI jobs that download the checker from this repository's release, pinned by version and
sha256: a blocking structure check, a stale-diagram comment that warns or blocks per project
(`ARCH_STALE_MODE`), before/after renders of changed diagrams, and a scheduled report; for the optional progress
module, a progress check, an owner-confirm verifier, and bot PRs that add acceptance evidence and the nightly
report. The pipeline runs no AI.

## Checker

```bash
python3 skills/opsta-ai-sdlc-architecture/scripts/architecture_check.py check
python3 skills/opsta-ai-sdlc-architecture/scripts/architecture_check.py stale --base origin/main
python3 skills/opsta-ai-sdlc-architecture/scripts/architecture_check.py report
```

## Releases

Each release is a GitHub Release `v<version>` (the checker's `__version__`) with `architecture_check.py`,
`progress_check.py`, `progress_ingest.py`, `progress_report.py` and `progress_confirm.py` attached as release
assets and their sha256 in the release notes. The CI adapters download those assets, so a tag without them breaks
them; the pins in `adapters/ci/` always name the release they ship in.

## License

Apache License 2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE).
