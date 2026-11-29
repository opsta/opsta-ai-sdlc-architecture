# Harness adapters

| Harness | Adapter | Status |
|---|---|---|
| Claude Code | [claude-code/](claude-code/): PostToolUse hook (Edit, Write, MultiEdit) for an early reminder, and a Stop hook that also sees Bash edits (changed and untracked files in git) and names every diagram still owed. Each reminds the agent once per diagram per session. The plugin build copies it to the plugin's `hooks/`. | ready |
| Kiro IDE and Kiro CLI | [kiro/](kiro/README.md): skill in `.kiro/skills/`, always-on steering, a silent edit-recording hook and a Stop hook (CLI V3: blocks once per owed diagram; IDE: asks the human). Install pinned to a release tag. | ready |
| AWS AI-DLC | [aidlc/](aidlc/README.md): the `opsta-architecture` plugin. Stage at the end of Inception creates or updates the long-lived diagrams; per Unit, Infrastructure Design (and Code Generation as fallback) updates the diagrams the Unit touches and runs `check`. | ready |
| CI | [ci/](ci/README.md): GitHub Actions workflow and GitLab CI jobs, no AI in the pipeline: structure check, stale comment (`ARCH_STALE_MODE` warn or block), before/after renders of changed diagrams; the checker comes from the GitHub release, pinned by version and sha256 | ready |

Every adapter only says where the skill runs; the rules stay in `SKILL.md` and the checker in
`scripts/architecture_check.py`.
