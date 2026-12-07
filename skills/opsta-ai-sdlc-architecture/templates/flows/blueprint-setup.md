# Blueprint: first-time setup

- <Line 1: who sets the system up for a new team or app, and what triggers it>
- <Line 2: what each backstage team creates, and where they learn the names and values>
- <Line 3: how setup ends (first change can run), and where it stalls most often>

Each step opens with its id (`[J1.S1]`, never renumbered; the progress module tracks it) and
ends with its status: `[built]`, `[PR <link>]`, `[planned]`, `[unconfirmed]` (may be decided, not
confirmed) or `[undecided]` (no decision yet). A step that rests on a
decision (repository layout, where infrastructure state lives) links the ADR in `decisions/` in a `Note`.

```mermaid
sequenceDiagram
    autonumber
    actor Owner as Project owner
    box Frontstage
        participant App as Setup guide or app
    end
    box Backstage
        actor Platform as Platform team
    end
    box Support
        participant Repo as Repository host
        participant Cloud as Cloud account
    end

    Owner->>App: [J1.S1] starts setup for a new app [built]
    App-->>Owner: [J1.S2] lists what the platform team must create [planned]
    Owner->>Platform: [J1.S3] asks for access and secrets [unconfirmed]
    Platform->>Cloud: [J1.S4] creates the identity and the state store [unconfirmed]
    Note over Platform,Cloud: Decision: decisions/README.md (where state lives)
    Platform->>Repo: [J1.S5] adds rulesets and repository secrets [unconfirmed]
    Repo-->>Owner: [J1.S6] first change can run [planned]
```
