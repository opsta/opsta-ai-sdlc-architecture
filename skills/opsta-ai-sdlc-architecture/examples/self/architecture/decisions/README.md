# Decisions

The skill's own architecture decisions, one table, one row per decision.

| # | Date | Decision | Why | Status |
|---|---|---|---|---|
| 0001 | 2026-11-29 | The pipeline runs no AI. CI checks structure (blocking) and staleness (warn or block, per project); the AI updates pictures only in the developer's harness, before the pull request. | An AI job in CI needs a write token and a model API key and reads text from fork pull requests. Rejected: an AI job in CI that redraws stale pictures and pushes to the pull request. | accepted |
| 0002 | 2026-11-29 | Static views are draw.io saved as `.drawio.svg`, uncompressed, one page per file. Flows are Mermaid in Markdown. | The file shows as an image on GitHub, GitLab and Drive and stays editable; a `.drawio.svg` shows only its first page. XML diffs are still not reviewable, so CI renders before and after PNGs. Rejected: a `.drawio` beside an exported `.svg`, which drift apart. | accepted |
| 0003 | 2026-11-29 | The documentation language is a project setting: `language:` in `diagrams.yaml`, English when omitted. File names, ids, keys and status labels stay English. | Readers of one project share one language; the agent must not switch it because someone chats in another. Rejected: asking the user every time. | accepted |
| 0004 | 2026-11-29 | Service blueprints are required: a small project has one (everyday change), a full project two or three (first-time setup, everyday change, rollback). | Pictures say what runs, not who does what and when, or where they get the information. Rejected: a single-actor journey map. | accepted |
| 0005 | 2026-11-29 | `confirmed` records a human check and is set only after a human agrees the unchanged picture is right. | An agent sure of its own reading would otherwise silence every stale warning. Rejected: letting the agent confirm when CI is green. | accepted |
| 0006 | 2026-11-29 | Per diagram, `ignore` lists files and `ignore_keys` lists YAML or JSON keys that never change the picture; `confirmed` is for one-off changes. | A memory limit or replica count changes often and never changes the picture. Rejected: confirming the same kind of change again and again. | accepted |
