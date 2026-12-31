# Submission pack: DOOMSDAY AI

Eterniti Squad · Future AGI Hacks · Track 1: Real business problems. Deadline: 7 January 2027, 7:29 PM Lagos time.

## Submission text (154 words)

DOOMSDAY AI follows stolen money and proves every step. A bank customer reports a payment they did not make, often in a short message in English or Pidgin. A fraud officer adds the company's transaction export and the customer's message. Four AI agents read the message, argue for and against holding each account, and write a summary. Code does the counting. It follows the money through every account and checks that what is still held, sent to other banks, taken as cash, spent and paid in fees adds up to the amount stolen, to the kobo. An agent's claim counts only if the file proves it. A shop that many people pay gets a call, not a block. Every case is traced in Future AGI, which also checks each summary. On 42 made-up cases that we wrote, agents and code solved all 42, and code alone solved 30. A named officer makes every decision.

## How it works

Four AI agents read and argue: the Reader, the Hunter, the Defender and the Writer. Code traces the money, counts every kobo,
and runs the Gate, which accepts a claim only if the file proves it. No agent can change an amount, name an account, or place
or lift a hold. If the AI stops answering, code still finishes the trace, the holds and the message drafts. Details:
[stolen_payment.md](stolen_payment.md).

## Scores

21 cases per set. **All made-up data, written by us.** Runs of 30 December 2026, model `nvidia/nemotron-3.5-lightning-30b-a3b`.

| | `first` set | `second` set (new cases) |
|---|---|---|
| Solved, code only | 15 of 21 | 15 of 21 |
| Solved, agents + code | **21 of 21** | **21 of 21** |
| Message gives only a time, or an amount in words: code only / agents + code | 0 of 6 / **6 of 6** | 0 of 6 / **6 of 6** |
| Traced the wrong payment | 0 | 0 |
| AI claims: proved by the file / blocked by the Gate | 43 / 24 | 44 / 12 |
| Summaries that passed Future AGI | 12 of 17 written | 15 of 18 written |

**Limits.** Two runs, on cases we wrote ourselves, so this is not a detection rate. The extra cases solved by the agents come
only from reading the message; the tracing and the holds are the same in both arms.

## Video script (2 min 30 s)

Use the app at `http://127.0.0.1:8080/` with the model and Future AGI keys set, and open the made-up case **Reached an honest
shop**. The agents may answer differently each time, so rehearse and say what is on screen, not what is written here.

| Time | Show | Say |
|---|---|---|
| 0:00 | The front page, then the case's message: "Abeg somebody don comot 85k from my account this night. No be me send am o. Help me check where e go." | "A customer writes in Pidgin: 85k left my account and I did not send it. The fraud officer has the company's transaction export. Where is the money now?" |
| 0:20 | The steps appearing: Reader, Hunter, Defender, Writer | "Four AI agents work the case. The Reader finds the payment the customer means. The Hunter argues for holding each account. The Defender argues that the owner may be innocent. They can open account histories, but they cannot change a number." |
| 0:45 | The money map | "Code follows the money from the customer through every account it reached." |
| 1:05 | "Adds up to the amount stolen" | "What is still held, what went to other banks, cash, spending and fees add up to exactly 85,000 naira. If they do not add up to the kobo, nothing is shown." |
| 1:20 | The honest shop, with "Call the owner" | "Some of the money reached a shop that many people pay. It is not blocked. The officer calls the owner, with a limit on the amount." |
| 1:35 | A blocked claim ("Other blocked claims") | "When an agent claims something the file does not prove, the Gate blocks it and shows it here. A blocked claim never changes a hold." If none was blocked in this run, say: "In our tests the Gate blocked 12 of 56 claims." |
| 1:50 | Future AGI: the trace of this case | "Every case is one trace in Future AGI: each agent, each account history, the Gate, and Future AGI's check of the summary." |
| 2:10 | The score table above | "On 42 made-up cases we wrote, agents and code solved all 42. Code alone solved 30: it cannot read a message that gives only a time, or an amount in words." |
| 2:20 | `/address` | "The same rule runs our second mode, a Bitcoin withdrawal check. DOOMSDAY AI follows stolen money and proves every step. A person makes the decision." |

## Second mode: the Bitcoin withdrawal check

The Bitcoin check helps an officer at a crypto exchange decide whether to release a withdrawal. An agent follows the money,
code blocks what it cannot prove, and code screens every address against the US sanctions (OFAC) list.

A Future AGI trace showed us a bug: the AI advised "release" in all 13 cases where code had found a listed address. Code
corrected every one, so no officer saw the wrong advice. Our prompt was hiding the last link of the chain. After the fix, on
18 new made-up cases, wrong release advice fell from 13 of 13 to 0 of 15, and explanations passing Future AGI rose from 2 of 18
to 15 of 18 (26 December 2026). Full history: [withdrawal_check.md](withdrawal_check.md).

## Before submitting

- [x] Registered (teams lock automatically on 31 December, 7:29 PM Lagos time)
- [x] First version submitted (can be edited until the deadline)
- [x] Traces visible in Future AGI: `doomsday-withdrawal-evals` (seen by Elijah, 26 December)
- [x] Traces visible in Future AGI: `doomsday-withdrawal-check`
- [x] "Before" screenshot: a trace with advice hold and model advice release
- [x] "After" screenshot: a trace that includes `future_agi.detect_hallucination`
- [x] Screenshot of `detect_hallucination` failing a false sentence written by the AI
- [x] A trace from a stolen-payment case seen in Future AGI, with a screenshot (31 December)
- [ ] One real compliance or crypto user has tried it, with a quote they agreed to
- [ ] Branch merged to `main`, repository public, README steps followed on a clean computer
- [ ] Public page updated and opened on a phone
- [ ] Video recorded, link opens while signed out
- [ ] No keys in the repository, the video or the screenshots
