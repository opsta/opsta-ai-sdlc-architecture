# Architecture of <system name>

<One sentence: what the system does and for whom.>

<!-- A complete example: https://github.com/opsta/opsta-ai-sdlc-architecture/tree/main/skills/opsta-ai-sdlc-architecture/examples/self/docs/architecture (delete this line) -->

## Brief

A human supplies the problem, the measure and the non-goals. AI may draft them, then asks a human to confirm.

- **Problem:** <who has which problem today, and what it costs them>
- **Measure:** <the number that shows the problem is solved, with today's value and the target>
- **Non-goals:** <what this system will not do, so nobody plans for it>

### Scope per release (full profile)

| Release | Does | Does not |
|---|---|---|
| <1.0> | <what ships> | <what waits> |

## Actors

One row per person, team or system that acts. Names match the pictures. Full profile: the artefact table is in
[actors.md](actors.md).

| Actor | Job (one line) | Artefacts they own |
|---|---|---|
| <developer> | <hires the system to ...> | <service code, its deploy file> |

## Constraints

- <Technical, regulatory or organisational constraint that shapes the design>

## Quality scenarios (full profile)

3-5 rows. A human gives the numbers.

| Quality | Scenario | Target |
|---|---|---|
| <availability> | <When X happens, the system does Y> | <measure> |

## Diagrams

Every diagram answers one question for named readers. The list the checker reads: [diagrams.yaml](diagrams.yaml).

| Diagram | Answers |
|---|---|
| [01-system-context.drawio.svg](01-system-context.drawio.svg) | <Who uses the system, and which outside systems does it talk to?> |
| [02-containers.drawio.svg](02-containers.drawio.svg) | <What is deployable, where is data kept, how do they talk?> (small project: delete this row) |
| [03-deployment.drawio.svg](03-deployment.drawio.svg) | <Where does production run?> |
| [04-threat-model.drawio.svg](04-threat-model.drawio.svg) and [04-threats.md](04-threats.md) | <Where are the trust boundaries, which threats, which mitigations?> |
| [flows/blueprint-change.md](flows/blueprint-change.md) | Who does what, and where they get the information, in an everyday change |
| [flows/blueprint-setup.md](flows/blueprint-setup.md) | The same for first-time setup (small project: delete this row) |

## Decisions

[decisions/](decisions/README.md)

## Glossary

Past about 30 terms, move this table to `glossary.md` and link it here.
Every code a reader meets (layer, attacker, step or decision codes such as L1, T1, D-001) gets its own row
whose first cell is the code.

| Term | Meaning |
|---|---|
| <term> | <meaning> |
| L1 | <defence layer 1: its plain name, as in 04-threats.md> |
| T1 | <attacker 1: its plain name, as in 04-threats.md> |
