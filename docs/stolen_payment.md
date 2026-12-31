# Stolen payment: where is the money now?

A customer reports a payment they did not make. The fraud officer adds the company's transaction export and what the customer
said. DOOMSDAY AI follows the money, shows where it is now, says which accounts to hold, and gives the proof for each step.

```
python -m src.withdrawal          then open http://127.0.0.1:8080/payment
python -m src.payments.evals      the scored test set (add --hosted for Future AGI checks, --rules-only for no network)
```

## AI reads, code counts

| Worker | Kind | Job |
|---|---|---|
| Reader | AI | Reads the customer's message, in English or Pidgin, and finds the payments it is about |
| Tracer | Code | Follows the money through every account and accounts for every kobo |
| Hunter | AI | Opens account histories and argues for a hold |
| Defender | AI | Opens account histories and argues that the owner may be innocent |
| Gate | Code | Accepts a claim only if the file proves it, then decides what to hold |
| Writer | AI | Sums up the case; code checks each number, Future AGI checks the wording |

No agent can change an amount, name an account, or place or lift a hold. If the AI stops answering, code still completes the
trace, the holds and the message drafts. A named officer makes the decision.

## The rule that cannot be broken

**Still held + other banks + cash + spent + fees + returned + unexplained = the amount stolen.** To the kobo, or nothing is shown.

When stolen money mixes with other money, nobody can say which naira is which. Three counting rules are run side by side:
first in first out, last in first out, and equal shares. The hold amount is what all three agree on. Any difference is shown.
Following money with fixed counting rules is not new. The new part is agents that cannot show a trail that does not add up.

## Blocking the wrong person

An account that is paid regularly by many people, such as a shop, gets "Call the owner" with a limit on the amount, not a
block. A narration such as "bag of rice" is shown as a question to ask, never as proof, because anyone can type a narration.

## Privacy

- The export is read in memory. It is not written to disk or uploaded.
- The AI and Future AGI see labels (A1, A2), amounts, times, and narrations with names from the file and long numbers removed.
  A name in the customer's own message that is not in the file is not removed.
- The database keeps results with the last four digits of each account.
- Message drafts hold full account numbers. They are kept in memory only, while the app is running.

## The file

CSV, up to 20,000 rows. Needed: `transaction_id`, `date_time`, `debit_account_number`, `credit_account_number`, `amount`, `status`,
`transaction_type`. Used when present: `narration`, `beneficiary_name`, `originator_name`, `session_id`, `fee`, `balance_before`
(of the paying account), `beneficiary_bank`. Unknown transaction types are reported as unknown, not guessed; the list is `KINDS` in
`src/payments/ledger.py`.

## Limits

- It sees one company's payments. Money that goes to another bank has to be followed by that bank. It drafts the request.
- It is not connected to NIBSS or to any live system, places no holds and sends nothing.
- All test data is made up by the authors. It has not been tested on a real export.

## The public page

`python -m src.withdrawal --record` runs the three made-up cases once with the live agents and Future AGI, and saves the results in
`results/payment_recorded.json`, whatever they say. Runs the AI did not finish are not saved. `python -m src.withdrawal.site` then puts
them on the public page. A case with no saved run is worked by code only, and the page says so.

## Scores

21 made-up cases per set, written by us. Amounts are counted by code in both arms, so the test is about reading the
message and treating accounts fairly. Model: `nvidia/nemotron-3.5-lightning-30b-a3b` on the free tier.

| | `first` set | `second` set (new cases) |
|---|---|---|
| Solved, code only | 15 of 21 | 15 of 21 |
| Solved, agents + code | **21 of 21** | **21 of 21** |
| Message gives only a time, or an amount in words: code only / agents + code | 0 of 6 / **6 of 6** | 0 of 6 / **6 of 6** |
| Traced the wrong payment | 0 | 0 |
| AI claims: proved by the file / blocked by the Gate | 43 / 24 | 44 / 12 |
| Summaries that passed Future AGI | 12 of 17 written | 15 of 18 written |
| Run | 30 December 2026 | 30 December 2026 |
| Result file | `results/payment_evals/2026-12-30T213843Z.json` | `results/payment_evals/2026-12-30T220816Z.json` |

Blocked claims never affect a hold. In the "unsure" cases the agents ask the officer instead of writing a summary.

**What the first run showed, and what changed.** Future AGI failed 5 of 17 summaries. Several gave the wrong amount to the wrong account.
The Writer had been told that A1 split the money between three receivers, but not how much each one got, so it guessed. The
Writer and Future AGI now get every payment that carried stolen money, and code also checks each time in the summary.

**What the second run showed.** The second run used new cases and the changed Writer. Agents + code solved 21 of 21 again.
Future AGI failed 3 of 18 summaries:
- one gave A2 the wrong amount at 20:15;
- one said "A2 needs the most care", which the file does not support;
- one said A2 and A3 had no earlier activity, when the file only says this for A2.

The cases are different from the first set, so the two runs cannot show how much the change helped.

**Limits.** Two runs, on cases we wrote ourselves. It is not a detection rate. The six extra cases come only from reading the
message; the tracing and the holds are the same in both arms.
