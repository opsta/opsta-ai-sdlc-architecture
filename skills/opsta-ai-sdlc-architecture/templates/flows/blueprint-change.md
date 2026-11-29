# Blueprint: everyday change

- <Line 1: who starts the loop and why>
- <Line 2: what happens backstage and in support systems>
- <Line 3: how it ends, and where it fails most often>

Each step ends with its status: `[built]`, `[PR <link>]`, `[planned]`, `[unconfirmed]` (may be decided, not
confirmed) or `[undecided]` (no decision yet). A step that rests on a
decision links the ADR in `decisions/` in a `Note`.

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Developer
    box Frontstage
        participant App as Assistant or app the developer uses
    end
    box Backstage
        actor Reviewer as Reviewer
    end
    box Support
        participant Repo as Repository
        participant CI as Pipeline
    end

    Dev->>App: asks for a change [built]
    App->>Repo: opens a pull request [built]
    Repo->>CI: runs checks [built]
    CI-->>Reviewer: results on the pull request [built]
    Reviewer->>Repo: approves and merges [unconfirmed]
    Note over Reviewer,Repo: Decision: decisions/README.md (row 0001)
    CI->>CI: deploys the merged commit [planned]
    CI-->>Dev: tells the developer it is live [planned]
```
