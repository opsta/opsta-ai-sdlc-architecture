---
inclusion: always
---

# Architecture diagrams stay true to the code (opsta-ai-sdlc-architecture)

This project uses the `opsta-ai-sdlc-architecture` skill (`.kiro/skills/opsta-ai-sdlc-architecture/SKILL.md`).
Read the skill before you create or change anything in the architecture folder; this file is only the trigger.

- Before you edit code, read `docs/architecture/diagrams.yaml` (the architecture folder is always
  `docs/architecture/`, never `architecture/` at the root): it lists which code paths (`covers`) each
  long-lived diagram describes.
- When you change a file under a diagram's `covers`, the diagram is part of the same change: update it, render it
  and look at the picture; or, if it is still right, show it to the human and set `confirmed` to today only after
  they agree. You never set `confirmed` on your own judgement.
- Starting a project: create the required set from the skill's `templates/` before the first feature is done.
- Write every document and diagram label in the language set in `diagrams.yaml` (`language:`; English when not
  set), whatever language the chat is in.
- Run `python3 .kiro/skills/opsta-ai-sdlc-architecture/scripts/architecture_check.py check` before you say
  architecture work is done.
