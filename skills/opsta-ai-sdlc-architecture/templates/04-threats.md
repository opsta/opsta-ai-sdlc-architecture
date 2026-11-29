# Threats and mitigations

Trust boundaries: [04-threat-model.drawio.svg](04-threat-model.drawio.svg)

## Defence layers

| Layer | Plain name | Stops | Who holds the key | Works on every plan or tier? | Like this in infrastructure work |
|---|---|---|---|---|---|
| L1 | <short plain name> | <what an attacker cannot do because of it> | <team> | <yes / no: which plan lacks it> | <one sentence, e.g. like an IAM trust policy that accepts only the named pipeline> |

## Attackers

| Attacker | Plain name | Who they are and what they can do |
|---|---|---|
| T1 | <short plain name> | <who, and which keys or access they have> |

## Threats

Use the codes above with their plain names. Every other code (decision numbers, check ids) has a glossary row.

| # | Attacker | Threat (STRIDE) | Where (boundary or flow) | Mitigation (layer) | Status |
|---|---|---|---|---|---|
| 1 | <T1 plain name> | <Spoofing: who could pretend to be whom> | <boundary between X and Y> | <L1 plain name: control> | <done / planned / accepted> |
