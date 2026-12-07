# Blueprint: everyday change (journey J2, a pull request that changes covered code)

- Starts when a developer asks the AI agent to change code in files a diagram covers (`covers`).
- Backstage, the skill's hooks remind the agent to update the picture in the same pull request; if it does not,
  CI comments and then warns or blocks, as the project set `ARCH_STALE_MODE`. CI runs no AI.
- Ends when the developer reviews the before and after pictures and merges. It fails most often when the agent
  edits files through the shell, which is why the hook at the end of the session reads `git diff` too.

Files or keys that never change a picture (a service's memory limit, for example) are listed in that picture's
`ignore` or `ignore_keys`, so they do not make it stale.

Tracked steps open with their id (`[J2.S1]`, never renumbered; see
[progress/progress.yaml](../progress/progress.yaml)). Status of each step: `[built]` = shipped in the released
skill; `[unconfirmed]` = shipped, but not yet seen working in a real project's CI.

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Developer
    box Frontstage
        participant AI as AI agent (harness)
    end
    box Backstage
        participant Hook as Skill hooks
        participant CI as CI checker jobs (no AI)
    end
    box Support
        participant Repo as Pull request in the repository
        participant R as draw.io CLI image
    end

    Dev->>AI: [J2.S1] asks for a change [built]
    AI->>Repo: [J2.S2] changes code under covers [built]
    Hook-->>AI: [J2.S3] reminds once per diagram per session, after the edit and at the end [built]
    alt the agent updates the picture in the same pull request
        AI->>Repo: edits the .drawio.svg or flow, renders it and looks at it [built]
        Repo->>CI: pull request opened or updated [built]
        CI->>CI: check passes, stale finds nothing (ignored files and keys do not count) [built]
        CI->>R: renders before and after PNGs of the changed pictures [unconfirmed]
    else the picture is not updated
        Repo->>CI: pull request opened or updated [built]
        CI-->>Repo: [J2.S4] comment that the architecture changed, with the diagram ids [unconfirmed]
        alt ARCH_STALE_MODE=warn (default)
            CI-->>Repo: job passes, merge allowed [unconfirmed]
        else ARCH_STALE_MODE=block
            CI-->>Repo: job fails until the picture is updated or a human confirms it [unconfirmed]
        end
        Dev->>AI: asks it to update the picture in the harness [built]
    end
    Dev->>Repo: [J2.S5] reviews the pictures, or confirms an unchanged one (confirmed) [built]
    Note over Dev,Repo: Decisions 0001, 0005 and 0006 in decisions/README.md
    Dev->>Repo: [J2.S6] merges [built]
```
