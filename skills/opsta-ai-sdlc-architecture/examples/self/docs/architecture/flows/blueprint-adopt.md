# Blueprint: a team adopts the skill (journey J1)

- Starts when a team lead installs the skill for a new repository and asks the AI agent to start its
  `architecture/` folder from `templates/`.
- Backstage, the checker scripts (no AI) say what is missing until the required set is complete; the team then
  sets up the progress module, and CI turns acceptance results into evidence and colours this blueprint by stage.
- Ends when a release carries the progress overlay. It stalls most often at the first drawings (the required
  set) and at the acceptance scenario, which a human must write and own.

Each step opens with its id (`[J1.S1]`, never renumbered; [progress/progress.yaml](../progress/progress.yaml)
tracks it). Status: `[built]` = in the skill's source (steps J1.S5 to J1.S7 arrive with v2.1.0);
`[planned]` = not built yet. Whether a step works is not written here: the progress module computes it from
CI evidence. The scenario that proves J1.S2 to J1.S7: [AS-ADOPT-001](../progress/scenarios/AS-ADOPT-001.feature).

```mermaid
sequenceDiagram
    autonumber
    actor Lead as Team lead
    box Frontstage
        participant AI as AI agent with the skill
    end
    box Backstage
        participant Check as Checker scripts (no AI)
        participant CI as CI jobs (no AI)
    end
    box Support
        participant Market as Plugin marketplace
        participant Repo as Team repository
        participant Rel as Release page
    end

    Lead->>Market: [J1.S1] installs the skill [built]
    Lead->>AI: [J1.S2] asks for an architecture folder; the agent copies templates/ into the repository [built]
    AI->>Repo: [J1.S3] fills the required set for the profile, renders and looks at every picture [built]
    Check-->>AI: [J1.S4] architecture_check.py check reports 0 errors [built]
    Lead->>Repo: [J1.S5] sets up progress/: owners, tracked steps, a scenario the team owns [built]
    CI->>Repo: [J1.S6] runs the acceptance scenario and turns its JUnit result into evidence [built]
    CI->>Repo: [J1.S7] writes the overlay: this blueprint coloured by the computed stage [built]
    Note over Lead,Repo: An AI never writes stage works or in-use, run evidence or an owner-confirm
    Lead->>Rel: [J1.S8] releases with the overlay attached [planned]
```
