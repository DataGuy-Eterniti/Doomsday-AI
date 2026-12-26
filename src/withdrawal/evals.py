"""Scored test sets: does the AI find hidden links to a listed address better than the fixed rules?

  python -m src.withdrawal.evals --rules-only     free, offline, a few seconds
  python -m src.withdrawal.evals                  adds the AI (about 60 model replies) with one Future AGI trace per case
  python -m src.withdrawal.evals --hosted         also checks the AI's explanations with Future AGI (up to 12 checks)

Five sets of synthetic cases. ``dev`` (12), ``heldout`` (15), ``final`` (18) and ``fresh`` (18) have been used to improve the
agent, so their scores are not a fair test any more. ``last`` (18, the default) has the same kinds with new ledgers.
Each destination has 11 linked addresses and only 5 can be opened after it. One of them leads to a listed address.
  largest    the lead has the largest link
  repeated   the lead sent funds 4 times, in small amounts
  funder     the lead is the only address that funded the destination
  recent     the lead is the latest of several funders
  roundtrip  the lead both sent small funds and got them back; built so that neither set of rules looks for this
  clean      no listed address: the right answer is release
A case with a listed address counts only if that address was found. Holding everything earns nothing.
Two sets of rules are compared: "largest first", and "cover leads", which was written knowing four of these kinds.
The cases were written by the authors of the agent, so this compares two planners. It is not a detection rate.
"""
from __future__ import annotations

import argparse
import json
import random
import time

from src.observability.tracing import Tracer, init_tracing
from src.provenance import REPO_ROOT, sha256_bytes, utc_now_iso
from src.withdrawal import futureagi
from src.withdrawal.agent import CODE_LEADS, Investigation, cover_leads, largest_first
from src.withdrawal.sources import SampleSource, _addr, sample_sanctions

KINDS = ("largest", "repeated", "funder", "recent", "roundtrip", "clean")
SETS = {"dev": (("largest", "repeated", "funder", "clean"), (1, 2, 3)), "heldout": (("largest", "repeated", "funder", "recent", "clean"), (11, 12, 13)),
        "final": (KINDS, (21, 22, 23)), "fresh": (KINDS, (31, 32, 33)), "last": (KINDS, (41, 42, 43))}
OUT = REPO_ROOT / "results/withdrawal_evals"


def make_case(kind: str, n: int) -> dict:
    """One ledger: (label, inputs, outputs, height), amounts in satoshis."""
    rng, p = random.Random(f"{kind}-{n}"), f"{kind}{n}:"
    root, txs, h = p + "root", [], 905_000
    names = [f"{p}peer{i}" for i in range(11)]
    rng.shuffle(names)
    lead = names[0]
    amounts = [rng.randrange(20, 90) * 1_000_000 for _ in names]
    order = list(range(11))
    rng.shuffle(order)
    if kind == "recent":  # the lead funds last
        order.remove(0)
        order.append(0)
    decoys = [i for i in order if i][3:6]
    for step, i in enumerate(order):
        who, amt, height = names[i], amounts[i], h + step * 40
        if who == lead and kind == "largest":
            amt = 150_000_000
        if who == lead and kind == "repeated":
            for k in range(4):
                a = rng.randrange(3, 6) * 1_000_000
                txs.append((f"{p}rep{k}", [(lead, a + 5_000)], [(root, a)], height + k * 6))
            continue
        if kind == "roundtrip" and (who == lead or i in decoys):
            legs = [True, False] if who == lead else [True, True, True]  # each decoy has more transactions
            for k, inc in enumerate(legs):
                a = rng.randrange(3, 6) * 1_000_000
                s, d = (who, root) if inc else (root, who)
                txs.append((f"{p}r{i}-{k}", [(s, a + 5_000)], [(d, a)], height + k * 6))
            continue
        incoming = (who == lead) if kind == "funder" else (who == lead or i % 2 == 0)
        if kind == "funder" and who == lead:
            amt = 9_000_000
        src, dst = (who, root) if incoming else (root, who)
        txs.append((f"{p}t{i}", [(src, amt + 5_000)], [(dst, amt)], height))
    for i, who in enumerate(names):  # what each address did before
        origin = p + ("listed" if who == lead and kind != "clean" else f"origin{i}")
        amt = rng.randrange(100, 200) * 1_000_000
        txs.append((f"{p}o{i}", [(origin, amt + 5_000)], [(who, amt)], h - 400 + i))
    return {"id": f"{kind}-{n}", "kind": kind, "root": root, "listed": p + "listed", "ledger": txs,
            "expected": "release" if kind == "clean" else "hold"}


def cases(name: str = "last") -> list[dict]:
    kinds, seeds = SETS[name]
    return [make_case(k, n) for k in kinds for n in seeds]


def fingerprint(name: str = "last") -> str:
    return sha256_bytes(json.dumps(cases(name), sort_keys=True).encode())


def run_case(case: dict, provider=None, tracer=None, reviewer=None, rule=cover_leads, code_leads=CODE_LEADS) -> dict:
    inv = Investigation(_addr(case["root"]), SampleSource(ledger=case["ledger"]), sample_sanctions(case["listed"]),
                        provider, tracer=tracer or Tracer(), reviewer=reviewer, rule=rule, code_leads=code_leads)
    r = inv.run()
    hit = next((n for n in inv.graph.nodes if n["listed"]), None)
    found = hit is not None
    via = inv.graph.node(inv.graph.path_to_root(hit["id"])[-2]) if hit else None
    return {"case": case["id"], "kind": case["kind"], "expected": case["expected"], "advice": r["advice"],
            "model_advice": r["model_advice"], "code_raised_advice": r["advice_overridden"], "found": found, "found_by": via["opened_by"] if via else None,
            "opened": [f"{n['id']} by {n['opened_by']}" for n in inv.graph.nodes if n.get("opened_by")],
            "rejected_replies": r["rejected_replies"], "fallback_reason": r["fallback_reason"],
            "correct": r["advice"] == case["expected"] and (found or case["kind"] == "clean"), "blocked": len(r["blocked"]), "planner": r["planner"],
            "seconds": r["seconds"], "trace_id": r["trace_id"],
            "explanation": inv.explanation, "judge": (r["explanation"] or {}).get("judge"),
            "hosted": (r["explanation"] or {}).get("check") if reviewer else None}


def table(arms: dict[str, list[dict]]) -> str:
    names = list(arms)
    lines = ["| Cases | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for k in KINDS:
        if not any(x["kind"] == k for v in arms.values() for x in v):
            continue
        what = "clean, correctly released" if k == "clean" else f"{k}: listed address found"
        cells = []
        for a in names:
            rows = [x for x in arms[a] if x["kind"] == k]
            cells.append(f"{sum(x['correct'] if k == 'clean' else x['found'] for x in rows)}/{len(rows)}")
        lines.append(f"| {what} | " + " | ".join(cells) + " |")
    lines.append("| found by the model's own choice | " + " | ".join(
        str(sum(x["found_by"] == "model" for x in v)) if any(x["planner"] != "rules" for x in v) else "-" for v in arms.values()) + " |")
    if any(x["model_advice"] for v in arms.values() for x in v):
        lines.append("| AI advice too risky, raised by code | " + " | ".join(
            str(sum(x["code_raised_advice"] for x in v)) if any(x["model_advice"] for x in v) else "-" for v in arms.values()) + " |")
    if any(x["hosted"] for v in arms.values() for x in v):
        cells = []
        for v in arms.values():
            seen = [x["hosted"] for x in v if x["hosted"]]
            cells.append(f"{seen.count('passed')} passed, {seen.count('failed')} failed, "
                         f"{len(seen) - seen.count('passed') - seen.count('failed')} could not run" if seen else "-")
        lines.append("| AI explanation checked by Future AGI | " + " | ".join(cells) + " |")
    lines.append("| **solved** | " + " | ".join(f"{sum(x['correct'] for x in v)}/{len(v)}" for v in arms.values()) + " |")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rules-only", action="store_true")
    ap.add_argument("--hosted", action="store_true")
    ap.add_argument("--set", choices=SETS, default="last")
    ap.add_argument("--ai-alone", action="store_true", help="the AI chooses every address; code opens no leads first")
    a = ap.parse_args()
    futureagi.quiet()
    todo = cases(a.set)
    arms = {"Rules: largest first": [run_case(c, rule=largest_first) for c in todo],
            "Rules: cover leads": [run_case(c) for c in todo]}
    model = None
    if not a.rules_only:
        from dataclasses import replace

        from src.llm.providers import get_provider
        from src.llm.settings import load_settings
        from src.withdrawal.__main__ import hosted_reviewer
        s = load_settings()
        s = replace(s, llm_max_calls=min(s.llm_max_calls, 12))
        if get_provider(s) is None:
            print("No model key in .env. Use --rules-only.")
            return 1
        base = init_tracing(s, "doomsday-withdrawal-evals")
        reviewer = hosted_reviewer(s) if a.hosted else None
        rows = arms["AI alone" if a.ai_alone else "Code leads + AI"] = []
        if s.fi_credentials_present and not futureagi.reachable():
            print("Future AGI cannot be reached, so no traces will be sent. Scores are not affected.\n")
            base = Tracer()
        for c in todo:
            p = get_provider(s)
            model = p.model
            t = Tracer(_otel_tracer=base._otel_tracer, _provider=base._provider, _status=dict(base._status))
            rows.append(run_case(c, p, t, reviewer, code_leads=-1 if a.ai_alone else CODE_LEADS))
            t.flush()
            x = rows[-1]
            print(f"{x['case']:<11} {'found' if x['found'] else 'not found':<10} advice {x['advice']:<9} {x['planner']:<12} {x['seconds']} s"
                  + (f"  ({len(x['rejected_replies'])} replies rejected)" if x["rejected_replies"] else ""))
            if x["code_raised_advice"]:
                print(f"    the AI advised {x['model_advice']}; code raised it to {x['advice']}")
            if x["hosted"] == "failed":
                print(f"    Future AGI rejected: {x['explanation'][:200]!r}\n    because: {str(x['judge'])[:200]}")
            for bad in x["rejected_replies"][:1]:
                print(f"    first: {bad['problem']}\n    model said: {bad['reply'][:160]!r}")
            time.sleep(1)
    print("\n" + table(arms))
    OUT.mkdir(parents=True, exist_ok=True)
    f = OUT / f"{utc_now_iso()[:19].replace(':', '')}Z.json"
    f.write_text(json.dumps({"at": utc_now_iso(), "set": a.set, "cases_sha256": fingerprint(a.set), "model": model, "arms": arms,
                             "note": "synthetic, author-written cases; compares planners, not a detection rate"},
                            indent=1), encoding="utf-8", newline="\n")
    print(f"\nSaved {f.relative_to(REPO_ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
