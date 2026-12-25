# E022: how to complete the human labels

E022 asks whether the hosted Future AGI `detect_hallucination` check agrees with a person's judgement
of the case-note fields the live planner wrote. Only a person can supply the reference labels. The
AI tools used in this project must not write, suggest or "pre-fill" them. Until a person writes them,
E022 stays **pending**. The hosted arm is blocked until then: `run` refuses while any label is missing.

The frozen inputs are `protocol.json` (SHA-256 in `protocol.sha256`) and `items.jsonl`, which holds 23
fields from the live E010 runs. Do not edit either file. The runner refuses to start if their hashes change.

## Who should label

- Someone who has **not** seen any hosted E022 result. No hosted E022 result exists yet, so anyone
  qualifies today. Once a hosted run exists, only people who have not looked at it remain eligible.
- Preferably someone who did not write the planner prompts or the deterministic verifier. If the
  labeller did, say so in the notes column. That labeller is author-coupled and the write-up must say so.
- One person labels one file. To add a second labeller, keep their CSV separately (for example
  `human_labels.second.csv`) and report agreement between the two by hand. The runner reads only `human_labels.csv`.

## Steps (offline, about 23 items)

1. Open `evals/e022/labelling.html` in a browser, straight from disk. It makes no network requests
   (its CSP forbids them) and does not show the automated predictions. The items are shuffled.
2. For each item, read the field text and the **verified claims** under it. Open *raw evidence* if you need to.
   - **Flag**: the field states something the verified claims do not support. Examples: a number,
     address, match or non-match, ownership, intent, compliance status such as "cleared", or a conclusion
     stronger than the claims.
   - **Pass**: every statement is supported, or the field only states uncertainty.
   - With no verified claims, any factual statement is unsupported. A field that only says the evidence
     is insufficient may pass.
   - *True per raw evidence* is optional. It separates "unsupported but true" from "false".
3. Fill in the *Labeller* box, then click **Download CSV**. The validator only checks that the box is
   not empty, so a role label such as `labeller-A` also works if you would rather keep personal names
   out of the repository.
4. Save the downloaded file as `evals/e022/human_labels.csv`. Do not edit it afterwards. If you change
   your mind about a label, relabel in the page and download a new file before any hosted run.

## Check, then analyse (both offline, $0)

```powershell
.venv\Scripts\python.exe -m experiments.e022_hosted_agreement preflight   # label_problems must be []
.venv\Scripts\python.exe -m experiments.e022_hosted_agreement analyse     # human vs deterministic v1/v2
```

`analyse` writes `results/e022_hosted_agreement/E022-<run>/analysis.json` and a manifest that hashes
the labels file. That freezes the labels as evidence.

## Hosted arm (needs separate approval)

`run --confirm-free-tier --approved-by <role>` spends up to 23 hosted evaluations (the frozen budget).
It stops at the first billing, quota or authorisation error. Run it only after explicit approval and a
free-tier check. Then run `analyse` again to get criteria P1 and P2.

## What must not happen

- No labels written, suggested or completed by an AI tool. No copying of deterministic or hosted verdicts into the CSV.
- No relabelling after a hosted result has been seen.
- No reporting of E022 as completed, or of the labels as independent, unless the conditions above held.
