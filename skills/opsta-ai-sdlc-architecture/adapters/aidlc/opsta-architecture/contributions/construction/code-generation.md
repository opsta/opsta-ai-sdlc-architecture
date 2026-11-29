---
target: code-generation
plugin: opsta-architecture
fragments:
  - anchor: before-step:5
    order: 100
---

## fragment: before-step:5

### Step 4b (opsta-architecture, per Unit): Diagrams for the code just written

Infrastructure Design may not have run for this Unit (it is conditional), and code can drift from the design.
Before the code summary, follow the `opsta-ai-sdlc-architecture` skill (`SKILL.md`, "When you change code under
a covers path") for the code this Unit wrote:

1. For every diagram in `diagrams.yaml` whose `covers` match a file this Unit created or changed, and that this
   Unit has not updated yet, update it so it matches the code; render it and look at the picture. If the picture
   is still right, show it to the human, say why, and set `confirmed` to today only after they agree. Never set
   `confirmed` on your own judgement.
2. Run the skill's checker `check` and fix every error. Name the diagrams you changed or had confirmed in the
   code summary of Step 5.
