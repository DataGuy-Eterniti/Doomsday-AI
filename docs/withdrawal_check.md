# Withdrawal check

One question: should this withdrawal be released now? Code is in `src/withdrawal/`.

```mermaid
flowchart LR
  P[Pasted address] --> C[Checksum check] --> S[Sanctions screening]
  S --> M{Model chooses<br/>next address}
  M -->|open| T[Read transactions<br/>screen every address] --> M
  M -->|finish: typed findings| G{Evidence gate<br/>plain code}
  G -->|does not match| B[Blocked, shown to officer]
  G -->|matches| N[Case note written by code]
  M -.->|explanation| F[Future AGI<br/>detect_hallucination] -->|supported| N
  N --> O[Officer decides<br/>append-only log]
```

## Why an agent and not a script

An address can have dozens of linked addresses, each with dozens more. A check can open only 6 of them. Choosing which
six is the model's job. Everything that must be right every time is code. Whether the model chooses better than the fixed
rules (largest link first) is what the test set below measures.

## Limits

- Bitcoin only. Exact matches against the OFAC list extract saved in this repository (its date is on every note).
- Up to 6 addresses opened, within 2 steps, and only the newest page of transactions for each.
- A link means two addresses share a transaction. It does not show ownership, payment or intent. Outputs include change.
- The list extract has no listing dates, so a transaction may be older than the listing.
- The officer's name is typed, not authenticated. The app listens on this computer only.
- The three sample addresses always use a synthetic ledger and list, labelled on screen. All other addresses always use
  real data. With `--sample`, real addresses are refused.

## Interface

The hero scene is built from `src/withdrawal/scene/` with three.js (MIT) and Natural Earth coastlines (public domain).
The build command is at the top of `scene.js`. It pauses off screen and holds still when the system asks for less motion.
The recorded pages (`demo-site/`) are the inner pages of the same site, at the same addresses in the app and on GitHub
Pages. `python -m src.withdrawal.site` joins them to the front page. Add `--db data/state/withdrawal.sqlite` to include
your real checks as replays. Officer names and decisions are never copied, and nothing is published.

## Future AGI

| Use | Where |
|---|---|
| One trace per check: each model reply, each address opened, the evidence gate, the hosted check | project `doomsday-withdrawal-check` |
| `detect_hallucination` decides whether the officer sees the model's own explanation | every AI check |
| Scored test set, one trace per case | project `doomsday-withdrawal-evals` |

`python -m src.withdrawal --check-futureagi` sends one supported and one invented sentence and prints the answers.

`python -m src.withdrawal.evals --hosted` compares the AI with the fixed rules on 12 synthetic cases. The rules alone find
the listed address in 3 of 9 cases and release all 3 clean ones. **The AI has not been scored yet.** The cases were
written by the authors of the agent, so they compare two planners. They are not a detection rate.

## Monitoring

```
docker compose -f ops/docker-compose.yml up --build                       # live data
CHECK_ARGS=--sample docker compose -f ops/docker-compose.yml up --build   # sample data (PowerShell: $env:CHECK_ARGS="--sample")
```

Grafana is at http://127.0.0.1:3000 and Prometheus at http://127.0.0.1:9090. The dashboard answers four questions: how
long a check takes, how often the model's findings are blocked, how often code raised unsafe advice, and how often the
officer followed the advice. Alerts are in `ops/prometheus/alerts.yml`.
