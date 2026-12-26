# Withdrawal check

One question: should this withdrawal be released now? Code is in `src/withdrawal/`.

```mermaid
flowchart LR
  P[Pasted address] --> C[Checksum check] --> S[Sanctions screening]
  S --> L[Code opens the destination<br/>and three obvious leads] --> M{Model chooses<br/>next address}
  M -->|open| T[Read transactions<br/>screen every address] --> M
  M -->|finish: typed findings| G{Evidence gate<br/>plain code}
  G -->|does not match| B[Blocked, shown to officer]
  G -->|matches| N[Case note written by code]
  M -.->|explanation| F[Future AGI<br/>detect_hallucination] -->|supported| N
  N --> O[Officer decides<br/>append-only log]
```

## Why an agent and not a script

An address can have dozens of linked addresses, each with dozens more. A check opens only 6. Code opens the
destination and three obvious leads, so no model can skip them. The model chooses the last two, reports typed findings and
explains them in words. Everything that must be right every time is code. Whether the model adds anything to the fixed rules
is what the test set below measures.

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

`python -m src.withdrawal.evals` compares the AI with two sets of fixed rules on synthetic cases, one trace per case.

| Set | Rules: largest first | Rules: cover leads | AI |
|---|---|---|---|
| `dev`, 12 cases, 25 Dec 2026 | 6 | not measured then | **3** |
| `heldout`, 15 cases, 25 and 26 Dec 2026 | 7 | 15 (written after seeing these cases) | **6, then 7** |
| `final`, 18 cases, 26 Dec 2026 | 7 | 17 | **12** (AI chose every address) |
| `fresh`, 18 new cases | 8 | 16 | **16** (code leads + AI) |
| `last`, 18 cases, 26 Dec 2026 | 6 | 16 | **18** (code leads + AI) |

**On the newest cases, code leads + AI solved 18 of 18 and the best fixed rules 16. That is one run and a small difference.** What each run showed, and what changed:

1. *First run:* the AI held all 3 clean addresses without a supporting finding. Advice now follows verified findings only, and
   a missed link no longer counts as solved because the AI said "hold".
2. *Second and third runs:* no `repeated` or `funder` lead was found. Addresses had been listed by amount, so those leads were
   at or near the bottom of the list. The list now has a neutral order.
3. *Same runs:* in 8 of 15 cases the AI was replaced by rules for the rest of the check after three unusable replies, and the
   replies were not saved. It is now told exactly what was wrong, one step is taken by rule, and it is asked again. Every step
   and every rejected reply is saved with the scores.
4. "Cover leads" (latest funder, most transactions, largest link, in turn) now replaces "largest first" when rules must choose.

5. *Fourth run:* the AI alone solved 12 of 18 and still missed plain leads. Its first rejected reply was, in every such case, an
   address it had already opened. So code now opens the destination and three obvious leads first, and the AI chooses the last
   two lookups, reports the findings and explains them. Opened addresses are clearly marked. `--ai-alone` measures it as before.

6. *Fifth run:* no unusable replies (23 in the fourth run) and a median of 6.0 s per check (14.4 s before). Of the 13 links
   found, code's leads found 12 and the AI's own choice found 1. Both methods missed 2 of 3 `roundtrip` cases. We stopped
   tuning how addresses are chosen: more changes would fit the agent to our own test cases.

7. *Sixth run, the `fresh` set again, with Future AGI checking every explanation:* same score, but two new counts were bad.
   The AI advised "release" in all 13 cases where a listed address had been found, and code raised every one to "hold".
   Future AGI passed only 2 of 18 explanations. Both causes were ours. The AI was shown that a listed address had paid N2, but
   not that N2 had paid the destination. Future AGI was sent only the accepted findings, not the other links the AI had been
   shown. Both now get the whole chain and every link, and the AI may only restate facts.

8. *Seventh run, on the new `last` set:* 18 of 18 solved. No risky advice (13 before), and 15 of 18 explanations passed Future
   AGI (2 before). Its 3 failures were real errors by the AI: a reversed direction, two addresses merged into one, and a
   listed link that did not exist. Of 15 leads, code opened 12 and the AI chose 3. Four replies were unusable, all of them
   attempts to reopen an address.

`dev`, `heldout`, `final` and `fresh` shaped these changes, so only `last` was a fair test, and only for this first run. It is not a blind one: its kinds
are known, and the AI is told to look for addresses that both sent and received funds, which is the `roundtrip` kind. "Cover leads" was written knowing four of
its kinds. All cases were written by the authors of the agent. They compare planners and are not a detection rate.

## Monitoring

```
docker compose -f ops/docker-compose.yml up --build                       # live data
CHECK_ARGS=--sample docker compose -f ops/docker-compose.yml up --build   # sample data (PowerShell: $env:CHECK_ARGS="--sample")
```

Grafana is at http://127.0.0.1:3000 and Prometheus at http://127.0.0.1:9090. The dashboard answers four questions: how
long a check takes, how often the model's findings are blocked, how often code raised unsafe advice, and how often the
officer followed the advice. Alerts are in `ops/prometheus/alerts.yml`.
