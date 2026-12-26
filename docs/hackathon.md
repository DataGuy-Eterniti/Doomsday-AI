# Submission pack: withdrawal check

Eterniti Squad · Future AGI Hacks · Track 1: Real business problems. Deadline: 7 January 2027, 7:29 PM Lagos time.

## In one sentence

DOOMSDAY AI helps a compliance officer at a crypto exchange decide whether to release a Bitcoin withdrawal: an agent follows
the money, code blocks anything it cannot prove, and a person makes the decision.

## How we stop it making things up

The model never writes a fact that reaches the case note. It can only submit four kinds of finding, such as "N0 links to N3,
which links to N7". Ordinary code checks each one against the transactions it fetched, blocks what does not match, and shows
the officer what was blocked. Code screens every address itself, so a sanctions match does not depend on the model noticing
it. Advice follows verified findings only. The model's own explanation appears only if Future AGI's `detect_hallucination`
check says the evidence supports it. If that check cannot run, the explanation is withheld. A named person decides.

## What a Future AGI trace showed us, and what we fixed

One trace said `"advice": "hold", "model_advice": "release"`. We counted, and the AI had advised "release" in **all 13** cases where
a listed address had been found. Code corrected every one, so no officer would have seen the wrong advice. The cause was our
prompt: it never showed the AI the last link of the chain. Future AGI had also failed 16 of 18 explanations, and we found we
were sending it too little evidence. We fixed both, then tested on 18 new cases.

| 26 December 2026, 18 synthetic cases each | Before (`fresh` set) | After (`last` set, new cases) |
|---|---|---|
| AI advised "release" although a listed address was found | 13 of 13 | **0 of 15** |
| AI explanations that passed Future AGI | 2 of 18 | **15 of 18** |
| Solved by code leads + AI | 16 of 18 | **18 of 18** |
| Solved by our best fixed rules, no AI | 16 of 18 | 16 of 18 |
| Solved by simple rules (largest link first) | 8 of 18 | 6 of 18 |

**The 3 explanations it still failed were real mistakes, and none is shown to the officer:** one reversed who paid whom, one merged two
addresses into one, and one said a clean address was linked to a listed one.

**Limits.** This is one run on 18 cases that we wrote ourselves, so it is not a detection rate, and 18 against 16 is a small
difference. It came from cases where money went both ways, a pattern the AI is told to look for. In 12 of the 15 cases with a
listed address, the lead was opened by code, not chosen by the AI. Full history: [withdrawal_check.md](withdrawal_check.md).

## Video script (about 2 min 30 s)

Rehearse each step on the day. The model may answer differently, so say what is on screen, not what is written here.

| Time | Show | Say |
|---|---|---|
| 0:00 | Front page | "A customer wants to withdraw Bitcoin. If it goes to a sanctioned address, the exchange has a serious problem. An officer has to decide, and an AI that invents evidence makes that worse." |
| 0:15 | Paste `123WBUDmSJv4GctdVEz6Qq6z8nXSKrJ4KX` | "This is a real address on the US sanctions list, checked live." |
| 0:30 | The result, and anything blocked | "Code checks every finding. What the AI cannot prove is blocked, and we show it." |
| 0:55 | Sample button: two steps from a listed address | "This one is made-up data. The destination looks clean, but the address that funded it leads to a listed one. You can follow the link on the map." |
| 1:20 | Record a decision with a name and reason | "The AI never moves money. A named person decides, and the record cannot be edited." |
| 1:35 | Future AGI: the saved screenshot of a trace whose output says `"advice": "hold", "model_advice": "release"` | "This trace showed us a bug. The AI said release although code had found a chain to a listed address. Code changed it to hold. We counted 13 of these, found that our prompt was hiding a link, and fixed it." |
| 1:55 | Eval table above | "On 18 new cases, wrong release advice went from 13 to zero, and explanations passing Future AGI went from 2 to 15. The 3 it rejected were real mistakes, like reversing who paid whom. The officer never sees those." |
| 2:20 | Front page | "DOOMSDAY AI is a Bitcoin investigator that proves what it finds. A person makes the decision." |

## Before submitting

- [x] Registered (teams lock automatically on 31 December, 7:29 PM Lagos time)
- [x] First version submitted (can be edited until the deadline)
- [x] Traces visible in Future AGI: `doomsday-withdrawal-evals` (seen by Elijah, 26 December)
- [x] Traces visible in Future AGI: `doomsday-withdrawal-check`
- [x] "Before" screenshot: a trace with advice hold and model advice release
- [x] "After" screenshot: a trace that includes `future_agi.detect_hallucination`
- [x] Screenshot of `detect_hallucination` failing a false sentence written by the AI
- [ ] One real compliance or crypto user has tried it, with a quote they agreed to
- [ ] Branch merged to `main`, repository public, README steps followed on a clean computer
- [ ] Public page updated and opened on a phone
- [ ] Video recorded, link opens while signed out
- [ ] No keys in the repository, the video or the screenshots
