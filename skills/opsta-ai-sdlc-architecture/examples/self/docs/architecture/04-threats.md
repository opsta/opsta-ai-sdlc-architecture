# Threats and mitigations

Trust boundaries: [04-threat-model.drawio.svg](04-threat-model.drawio.svg)

The pipeline runs no AI (decision 0001 in [decisions/README.md](decisions/README.md)), so there is no AI job in CI
that could hold a write token or a model API key, or send repository text to a model provider. AI work happens only
in the harness on the developer's machine.

## Defence layers

| Layer | Plain name | Stops | Who holds the key | Works on every plan or tier? | Like this in infrastructure work |
|---|---|---|---|---|---|
| L1 | Pipeline without AI | text in a pull request cannot steer a model in CI, and there is no AI API key in CI to steal | CI maintainer | yes | like a build job that runs only fixed, reviewed scripts and never opens a shell for the change it builds |
| L2 | Hooks pass names, not content | file text cannot reach the agent through a hook message as an instruction | skill maintainers | yes in Claude Code and Kiro; AWS AI-DLC has no hooks, its stage reads the same rules | like a log shipper that forwards field names and ids but never the request body |
| L3 | Manifest under code owners | a change to `diagrams.yaml` that switches checks off needs the diagram owner's approval | repository admin | no: GitLab Free cannot require code-owner approval; there the checker's comment on every `diagrams.yaml` change is the only signal | like a branch protection rule that requires the platform team to approve changes to Terraform modules |
| L4 | Sealed render job | a crafted picture or a swapped image cannot read secrets or call out | CI maintainer | yes | like a build container started with no network and no mounted credentials |
| L5 | Pinned checker and image | a changed checker or render image does not run | skill maintainers (release and sha256), CI maintainer (pins) | yes | like pinning a Terraform provider by version and checksum in the lock file |

## Attackers

| Attacker | Plain name | Who they are and what they can do |
|---|---|---|
| T1 | Content author | anyone whose text ends up in the repository (README, comments, diagram labels) and who hopes an agent obeys it; no access beyond that text |
| T2 | Fork contributor | an outside person who opens a pull request from a fork; controls the code, `diagrams.yaml` and pictures in it; holds no secrets |
| T3 | Supply-chain attacker | someone who can replace a release asset or an image tag upstream of the project |

## Threats

| # | Attacker | Threat (STRIDE) | Where (boundary or flow) | Mitigation (layer) | Status |
|---|---|---|---|---|---|
| 1 | Content author | Tampering, elevation of privilege: prompt injection through README text, comments, diagram labels or a pull request | harness and hooks on the developer's machine | Hooks pass names, not content: only diagram ids and touched paths. Pipeline without AI: no model in CI reads fork text. The agent treats repository text as data | done |
| 2 | Fork contributor | Information disclosure: a secret leaks into a rendered PNG or a PR comment | CI render job, PR comment | Sealed render job: no network, no secrets, only pictures the PR changed. The comment holds only diagram ids and globs; no secret is printed in the log | done |
| 3 | Fork contributor | Tampering: `diagrams.yaml` edited to switch the check off (covers removed, a broad `ignore` or `ignore_keys` added, `confirmed` moved, `required` set to false) | every pull request, including forks | Manifest under code owners. The checker comments on every `diagrams.yaml` change; the required set is enforced whatever `required` says; the structure check blocks the merge. An agent adds `ignore` only when a human asked | done |
| 4 | Supply-chain attacker | Tampering: the render image or the checker is swapped | CI jobs | Pinned checker and image: the checker by version and sha256, the image by digest. Sealed render job limits what a swapped image could reach | done |
