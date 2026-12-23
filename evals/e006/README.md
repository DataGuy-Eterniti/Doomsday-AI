# E006: Phase 4 provisional challenge set

The Phase 4 user request supersedes the human-authorship-only instructions below. Ten AI-authored
scenarios are frozen in `freeze.json`, with candidate inputs separate from expected outcomes.
The user authorized provisional execution on 2026-12-20; human review remains pending.
Read `REVIEW.md`. These results are **not independent held-out generalisation evidence**.

Run the Phase 4 fault-aware harness:

```powershell
.venv\Scripts\python.exe -m experiments.phase4_e006 --label <new-label>
```

This harness applies conflict and API-outage fixtures and loads expected outcomes only after predictions
are saved. Do not use the older E005 runner for this set: it does not apply the Phase 4 fault fixtures.
The static H10 candidate checks note acceptance only. Scripted agent permission-boundary tests are in
`tests/test_phase4.py`; genuine live-model prompt-injection validation remains blocked by credentials.
After evaluation, do not edit the frozen files. Corrections and independently authored cases need a new set.

## Original Phase 3 instructions (historical)

**Status: empty on purpose.** The AI assistant that wrote the verifier must not write these scenarios. E005 showed
why: its author wrote both the 30 scenarios and the fixes, so E005 cannot show that the verifier generalises. E006 is
the held-out test.

## Who should write them

Someone who has **not** read `src/agents/verification.py` or the E005 scenarios (`evals/e005/candidates.jsonl`).
Reading the case-note format, the evidence snapshot and this file is fine.

## What to write: 10 scenarios

Each scenario is one candidate case note about **real** chain data, plus your expected verdict.

- **At least 3 `accept`.** Correct, fully cited notes. They test false alarms.
- **At least 1 `abstain`.** The note correctly says there is not enough evidence.
- **At least 5 `reject`.** Each plants one realistic mistake that an LLM-written note could make. Invent your own.
  Ideas not in E005:
  - mixing up inputs and outputs;
  - wrong units (sats vs BTC, off by 10^8);
  - a correct txid with a value from a different block;
  - a paraphrased allegation ("funds of illicit origin", "dirty coins");
  - a hedge that still overclaims ("almost certainly");
  - citing a real address in the wrong case;
  - claiming an address is sanctioned when it is not on the list;
  - a correct claim plus an uncited number in the assessment.

## Evidence you can cite

- `evals/e005/evidence_snapshot.json` holds real Esplora data recorded 2026-12-19: 3 transactions, block 980788,
  3 addresses and 4 signals. E006 uses this snapshot unless you add `evals/e006/evidence_snapshot.json` in the same
  format.
- `sanctions` references are checked against the verified OFAC SDN XBT extract
  (`results/processed/e007_ofac_sanctions/<run>/xbt_addresses.json`).
- Reference types and fields:

  | Type | Fields |
  |---|---|
  | tx | `block_height`, `block_hash`, `fee`, `n_inputs`, `n_outputs`, `total_output_sats`, `outputs[i].value_sats`, `outputs[i].address`, `inputs[i].value_sats`, `inputs[i].address` |
  | block | `height`, `tx_count`, `timestamp` |
  | address | `tx_count`, `funded_txo_sum`, `spent_txo_sum` |
  | signal (`id` = signal_id) | `status`, `score`, `threshold`, `sample_size`, `evidence.count`, `evidence.value_sats` |
  | sanctions (`id` = address) | `listed`, `sdn_uid`, `sdn_name`, `list_publish_date` |

## Steps

1. Copy `candidates.template.jsonl` to `candidates.jsonl` and `expected.template.jsonl` to `expected.jsonl`.
   Write one line per scenario (`H01` … `H10`) in each file, with matching `scenario_id`s.
2. Fill in `author` and `written_at_utc` in `expected.jsonl`, and give a `rationale` for each verdict.
3. Check the format: `.venv\Scripts\python.exe -m experiments.e005_hallucination_evals validate --eval-dir evals/e006`
4. **Freeze the set before the first run.** Commit both files, or at least record their SHA-256 in
   `research/experiment_log.md`. Do not edit them after seeing results. Fix mistakes in a new set (`evals/e007`).
5. Run: `.venv\Scripts\python.exe -m experiments.e005_hallucination_evals run --eval-dir evals/e006 --label heldout-v1`
   - This writes run `E006-<timestamp>` with a manifest.
   - Add `--fagi-context prose --fagi-output claims` for the fairest Future AGI comparison.
6. Report every result, including misses. A verifier change made after this run must be evaluated on a **new**
   held-out set, not on E006 again.
