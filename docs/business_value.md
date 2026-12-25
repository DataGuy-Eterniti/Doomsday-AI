# Business value: what the record shows, and what it does not

This compares a manual screening workflow with DOOMSDAY AI using only quantities that the stored
records show. The figures come from run `E027-20261225T124525Z` (manifest `data/manifests/E027-20261225T124525Z.json`). That run
reads the 21 committed case exports in `demo-site/cases/` and records their SHA-256 values.

## Measured from the case records (E027)

| Quantity | Value |
|---|---|
| Cases the agent opened | 21 (all **pending** a human decision) |
| Planner | 16 LLM with claims compiled from tool evidence, 1 LLM, 2 deterministic fallback after LLM failure, 2 deterministic template |
| Recorded agent work per case (first to last planner/tool timestamp) | median 81.8 s, range 2.1–178.2 s |
| Tool calls | 119 (106 succeeded) |
| Evidence items stored with hashes | 104 |
| Model calls recorded | 146 |
| Claims written / deterministically verified / removed | 123 / 118 / 5 |
| Cases that passed verification | 14 of 21 (6 have narrative flags; 1 had every claim removed) |
| Cases decided by the system | 0 (approval and dismissal belong to a named human) |

The 5 removed claims all come from one case. In that case every claim was unsupported. The verifier
removed them and the case still went to review. This is the behaviour we want, so it appears here as a result.

## Manual screening compared step by step (qualitative)

| Step | Manual workflow | DOOMSDAY AI (observed) |
|---|---|---|
| Find blocks or addresses worth reviewing | Analyst queries an explorer and screens against the SDN list by hand | Statistical signals and exact OFAC SDN address screening run on every monitored block |
| Gather evidence | Copy and paste from explorer pages | Bounded read-only tool calls; each observation is stored with its arguments and hash |
| Write the case note | Free text, checked by a reviewer | Claims linked to evidence IDs; a deterministic verifier removes unsupported claims before review |
| State uncertainty | Depends on the author | A required field; the "listing may postdate the transaction" caveat on sanctions hits |
| Decide | Analyst | Analyst. The system never approves or dismisses |
| Audit | Notes and tickets | Append-only audit log, manifests, and traces when configured |

## Not measured, and not claimed

- **Human analyst time.** No analyst was timed on these cases, so there is no manual baseline and no
  claim of time saved. The 81.8 s median is the agent's recorded work, mostly on stored evidence. It is
  not the time to a decision: every case still needs a human review of unknown length.
- **Money saved or losses prevented.** There is no customer, no loss data and no counterfactual.
- **Production detection accuracy.** There are no labelled fraud outcomes for Bitcoin blocks. The
  sanctions hits are exact address matches for analyst review, not findings of wrongdoing. The
  statistical signals are anomaly indicators.

To support a time-saving claim, a timed study is needed: the same cases worked manually and with the
tool by analysts who are not the authors. That study has not been done.
