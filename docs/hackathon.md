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

## What our evals showed, and what we fixed

18 synthetic cases per set; 15 contain a sanctioned address two steps away. A case with one counts only if it was found.

| | AI chose every address (`final` set) | Code opens obvious leads, then AI (`fresh` set) |
|---|---|---|
| Solved | 12 of 18 | **16 of 18** |
| Simple rules on the same set (largest link first) | 7 of 18 | 8 of 18 |
| Better rules on the same set (cover leads) | 17 of 18 | 16 of 18 |
| Unusable AI replies | 23 | **0** |
| Median time per check | 14.4 s | **6.0 s** |

The saved replies showed the AI trying to reopen addresses it had already opened. We marked those clearly and let code open
the obvious leads first. The two columns use different cases, so compare each with the rules beside it.

**The bug a Future AGI trace showed us.** One trace said `"advice": "hold", "model_advice": "release"`. We counted, and the AI had
advised "release" in all 13 cases where a listed address was found. Code corrected all 13, so no officer would have seen a
wrong one. The cause was our prompt: it never showed the AI the last link of the chain. Future AGI had also failed 16 of 18
explanations, partly because we sent it too little evidence. Both are fixed. New scores: **not run yet**.

**What we do not claim.** The AI does not find more than our better rules: both solved 16 of 18. On the `fresh` set the AI's
own choice found 1 of the 13 links that were found; code found the others. Both missed 2 of the 3 cases where money went
both ways. We wrote the cases ourselves, so this is not a detection rate. Full history: [withdrawal_check.md](withdrawal_check.md).

## Video script (about 2 min 30 s)

Rehearse each step on the day. The model may answer differently, so say what is on screen, not what is written here.

| Time | Show | Say |
|---|---|---|
| 0:00 | Front page | "A customer wants to withdraw Bitcoin. If it goes to a sanctioned address, the exchange has a serious problem. An officer has to decide, and an AI that invents evidence makes that worse." |
| 0:15 | Paste `123WBUDmSJv4GctdVEz6Qq6z8nXSKrJ4KX` | "This is a real address on the US sanctions list, checked live." |
| 0:30 | The result, and anything blocked | "Code checks every finding. What the AI cannot prove is blocked, and we show it." |
| 0:55 | Sample button: two steps from a listed address | "This one is made-up data. The destination looks clean, but the address that funded it leads to a listed one. You can follow the link on the map." |
| 1:20 | Record a decision with a name and reason | "The AI never moves money. A named person decides, and the record cannot be edited." |
| 1:35 | Future AGI: a trace whose output says `"advice": "hold", "model_advice": "release"` | "This trace showed us a bug. The AI said release although code had found a chain to a listed address. Code changed it to hold. We counted 13 of these, found that our prompt was hiding a link, and fixed it." |
| 1:55 | Eval table above | "Our evals showed the AI reopening addresses it had already seen. We fixed that: from 23 wasted replies to none. It now matches our best fixed rules, and we say so plainly." |
| 2:20 | Front page | "Follow the money, prove every claim, and leave the decision to a person." |

## Before submitting

- [ ] Team locked by 31 December, 7:29 PM Lagos time
- [x] Traces visible in Future AGI: `doomsday-withdrawal-evals` (seen by Elijah, 26 December)
- [ ] Traces visible in Future AGI: `doomsday-withdrawal-check`
- [ ] Screenshot of one full trace
- [ ] Screenshot of `detect_hallucination` passing a true sentence and failing an invented one
- [ ] One real compliance or crypto user has tried it, with a quote they agreed to
- [ ] Branch merged to `main`, repository public, README steps followed on a clean computer
- [ ] Public page updated and opened on a phone
- [ ] Video recorded, link opens while signed out
- [ ] No keys in the repository, the video or the screenshots
