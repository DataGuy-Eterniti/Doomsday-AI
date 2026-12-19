"""Investigation agent: plan, call tools, keep case memory, draft an evidence-cited case note,
verify every claim, optionally revise once, and leave the case *pending* analyst approval.

Two planners share the same tools, memory, verifier and output schema:

* ``LLMPlanner`` - a free-tier model chooses the tool calls and writes the note (JSON protocol).
* ``DeterministicPlanner`` - no model: a fixed plan plus a template note built only from
  observations. Used when no LLM key is configured. Every note records which planner wrote it.

The agent never blocks, freezes, accuses or files anything. Its only output is a case note
for a human analyst.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from typing import Any

from src.agents.tools import TOOL_SPECS, CaseMemory, ToolRegistry
from src.observability.tracing import Tracer

NOTE_DISCLAIMER = ("Automated triage note for analyst review. Statistical signals are anomaly indicators; "
                   "this note is not an accusation and is not evidence of wrongdoing.")

SYSTEM_PROMPT = """You are DOOMSDAYAI's investigation agent, assisting a compliance analyst at a crypto exchange.
A statistical anomaly signal was raised on a confirmed Bitcoin block. Investigate it with the tools and write a case note.

RULES
- Use only facts returned by tools. Never guess identifiers, amounts or counts.
- Every claim must cite references: {"type": "tx"|"block"|"address"|"signal", "id": "<exact id>", "field": "<field path>", "value": <exact value from the observation>}.
  Valid fields: tx: block_height, block_hash, fee, n_inputs, n_outputs, total_output_sats, outputs[i].value_sats, outputs[i].address;
  block: height, tx_count, timestamp; address: tx_count, funded_txo_sum, spent_txo_sum; signal (id = signal_id): status, score, threshold, sample_size, evidence.count, evidence.value_sats.
- Every number or identifier in a claim's text must appear in that claim's refs. Copy identifiers exactly (case-sensitive).
- Do not allege crime (no laundering, ransomware, fraud, theft, etc.). Unusual patterns have legitimate explanations; say so.
- If the evidence cannot support a conclusion, set "insufficient_evidence": true and say so rather than guess.
- recommended_action must be one of: analyst_review, insufficient_evidence, no_action_suggested.
- You have a limited tool budget. Investigate the 1-3 most relevant items, then finish.

PROTOCOL - reply with ONE JSON object per turn:
{"thought": "...", "action": {"tool": "<tool name>", "args": {...}}}
or, to finish:
{"thought": "...", "action": {"tool": "finish"}, "case_note": {"headline": "...", "claims": [{"id": "C1", "text": "...", "refs": [...]}],
 "assessment": "...", "uncertainty": "...", "recommended_action": "analyst_review", "insufficient_evidence": false}}

TOOLS
""" + json.dumps(TOOL_SPECS, indent=1)


@dataclass
class InvestigationResult:
    case_id: str
    planner: str
    draft_note: dict
    final_note: dict
    verification: dict
    revisions: list[dict]
    memory: dict
    trace: list[dict]
    tracing_status: dict
    llm_calls: int = 0

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def _compact(obs: Any, limit: int = 2500) -> str:
    text = json.dumps(obs, sort_keys=True, default=str, separators=(",", ":"))
    return text if len(text) <= limit else text[:limit] + "...[truncated]"


# --------------------------------------------------------------- planners
class DeterministicPlanner:
    """No-LLM planner: fixed investigation plan and a template note built from observations only."""

    name = "deterministic-template (no LLM)"

    def plan(self, signal: dict) -> list[tuple[str, dict]]:
        steps: list[tuple[str, dict]] = [("get_signals", {"block_hash": signal["block_hash"]}),
                                         ("fetch_block", {"block": signal["block_hash"]})]
        seen = []
        for o in signal.get("evidence", {}).get("outputs", []):
            if o["txid"] not in seen:
                seen.append(o["txid"])
        for txid in seen[:2]:
            steps.append(("fetch_tx", {"txid": txid}))
        return steps

    def follow_up(self, memory: CaseMemory) -> list[tuple[str, dict]]:
        for e in memory.evidence.values():
            if e["tool"] == "fetch_tx":
                for o in e["observation"].get("outputs", []):
                    if o.get("address"):
                        return [("fetch_address_history", {"address": o["address"]})]
        return []

    def write_note(self, signal: dict, memory: CaseMemory) -> dict:
        claims: list[dict] = []
        sid = signal["signal_id"]

        def add(text, refs):
            claims.append({"id": f"C{len(claims) + 1}", "text": text, "refs": refs})

        refs = [{"type": "signal", "id": sid, "field": "status", "value": signal["status"]},
                {"type": "signal", "id": sid, "field": "height", "value": signal["height"]},
                {"type": "signal", "id": sid, "field": "sample_size", "value": signal["sample_size"]}]
        text = (f"Signal {signal['name']} on block height {signal['height']} has status {signal['status']} "
                f"over {signal['sample_size']} outputs")
        if signal.get("score") is not None:
            score = round(float(signal["score"]), 4)  # plain decimals: no exponent notation in prose
            refs.append({"type": "signal", "id": sid, "field": "score", "value": score})
            text += f", score {score}"
            if signal.get("threshold") is not None:
                thr = round(float(signal["threshold"]), 4)
                refs.append({"type": "signal", "id": sid, "field": "threshold", "value": thr})
                text += f" against threshold {thr}"
        add(text + ".", refs)
        ev = signal.get("evidence", {})
        if signal["name"] == "repeated_amounts" and ev.get("value_sats") is not None:
            add(f"The most repeated amount is {ev['value_sats']} sats, appearing in {ev['count']} outputs.",
                [{"type": "signal", "id": sid, "field": "evidence.value_sats", "value": ev["value_sats"]},
                 {"type": "signal", "id": sid, "field": "evidence.count", "value": ev["count"]}])
        if signal["name"] == "amount_outliers" and "extreme_count" in ev:
            add(f"{ev['extreme_count']} outputs exceed {ev['threshold_sats']} sats, against "
                f"{ev['expected_count']} expected from the reference window.",
                [{"type": "signal", "id": sid, "field": "evidence.extreme_count", "value": ev["extreme_count"]},
                 {"type": "signal", "id": sid, "field": "evidence.threshold_sats", "value": ev["threshold_sats"]},
                 {"type": "signal", "id": sid, "field": "evidence.expected_count", "value": ev["expected_count"]}])
        for e in memory.evidence.values():
            obs = e["observation"]
            if e["tool"] == "fetch_block":
                add(f"Block {obs['block_hash']} at height {obs['height']} contains {obs['tx_count']} transactions.",
                    [{"type": "block", "id": obs["block_hash"], "field": "height", "value": obs["height"]},
                     {"type": "block", "id": obs["block_hash"], "field": "tx_count", "value": obs["tx_count"]}])
            elif e["tool"] == "fetch_tx":
                t = obs
                refs = [{"type": "tx", "id": t["txid"], "field": "block_height", "value": t["block_height"]},
                        {"type": "tx", "id": t["txid"], "field": "n_inputs", "value": t["n_inputs"]},
                        {"type": "tx", "id": t["txid"], "field": "n_outputs", "value": t["n_outputs"]},
                        {"type": "tx", "id": t["txid"], "field": "total_output_sats", "value": t["total_output_sats"]}]
                text = (f"Transaction {t['txid']} is confirmed at height {t['block_height']} with "
                        f"{t['n_inputs']} inputs and {t['n_outputs']} outputs totalling {t['total_output_sats']} sats")
                if t.get("fee") is not None:
                    refs.append({"type": "tx", "id": t["txid"], "field": "fee", "value": t["fee"]})
                    text += f"; fee {t['fee']} sats"
                add(text + ".", refs)
            elif e["tool"] == "fetch_address_history":
                a = obs
                add(f"Address {a['address']} has {a['tx_count']} confirmed transactions and has received "
                    f"{a['funded_txo_sum']} sats in total.",
                    [{"type": "address", "id": a["address"], "field": "tx_count", "value": a["tx_count"]},
                     {"type": "address", "id": a["address"], "field": "funded_txo_sum", "value": a["funded_txo_sum"]}])
        return {
            "headline": (f"Anomaly signal {signal['name']} requires analyst review." if signal["status"] == "ALERT"
                         else f"Signal {signal['name']} is {signal['status']} (not an alert); opened for analyst review."),
            "claims": claims,
            "assessment": (f"{signal.get('explanation', '')} The cited transactions are listed for review. "
                           "Common legitimate explanations include exchange or pool batch payouts, "
                           "consolidations and protocol-level fixed amounts."),
            "uncertainty": ("This is a statistical indicator against a short rolling baseline of recent blocks. "
                            "No ownership attribution or off-chain information was used."),
            "recommended_action": "analyst_review",
            "insufficient_evidence": False,
        }


class LLMPlanner:
    def __init__(self, provider, max_steps: int = 8):
        self.provider = provider
        self.max_steps = max_steps
        self.name = f"llm:{provider.name}:{provider.model}"
        self.calls = 0

    def _ask(self, messages: list[dict], tracer: Tracer) -> dict:
        with tracer.span("llm.complete", kind="LLM", input=messages[-1]["content"],
                         attrs={"gen_ai.request.model": self.provider.model,
                                "llm.provider": self.provider.name}) as span:
            self.calls += 1
            resp = self.provider.complete(messages, json_mode=True)
            span.set_output(resp.text)
            span.set_attr("latency_ms", resp.latency_ms)
            if resp.prompt_tokens is not None:
                span.set_attr("gen_ai.usage.input_tokens", resp.prompt_tokens)
                span.set_attr("gen_ai.usage.output_tokens", resp.completion_tokens or 0)
        try:
            return resp.json()
        except (json.JSONDecodeError, ValueError):
            return {"thought": "invalid JSON", "action": {"tool": "__invalid__"}, "raw": resp.text[:500]}

    def run(self, signal: dict, tools: ToolRegistry, tracer: Tracer) -> tuple[dict, list[dict]]:
        messages = [{"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": "SIGNAL: " + _compact(signal, 3000)
                     + "\nStart with a short plan in 'thought', then call your first tool."}]
        for step in range(self.max_steps):
            reply = self._ask(messages, tracer)
            messages.append({"role": "assistant", "content": json.dumps(reply)[:4000]})
            action = (reply.get("action") or {}) if isinstance(reply, dict) else {}
            if step == 0 and reply.get("thought"):
                tools.memory.plan.append(str(reply["thought"])[:1000])
            if action.get("tool") == "finish":
                note = reply.get("case_note")
                if isinstance(note, dict):
                    return note, messages
                messages.append({"role": "user", "content": "ERROR: finish requires a case_note object."})
                continue
            if action.get("tool") == "__invalid__":
                messages.append({"role": "user", "content": "ERROR: reply was not valid JSON. Follow the PROTOCOL."})
                continue
            result = tools.call(str(action.get("tool")), action.get("args") or {}, str(reply.get("thought", "")))
            obs = result.get("observation") if result.get("ok") else {"error": result.get("error")}
            messages.append({"role": "user", "content": f"OBSERVATION {result.get('evidence_id') or ''} "
                                                         f"({action.get('tool')}): {_compact(obs)}"})
        messages.append({"role": "user", "content": "Step limit reached. Finish now with your case_note."})
        reply = self._ask(messages, tracer)
        note = reply.get("case_note") if isinstance(reply, dict) else None
        if not isinstance(note, dict):
            note = {"headline": "Insufficient evidence: agent did not produce a case note.", "claims": [],
                    "assessment": "", "uncertainty": "The agent ran out of steps.",
                    "recommended_action": "insufficient_evidence", "insufficient_evidence": True}
        return note, messages

    def revise(self, messages: list[dict], verification: dict, tracer: Tracer) -> dict | None:
        problems = [{"claim_id": r["claim_id"], "outcome": r["outcome"], "reasons": r["reasons"][:4]}
                    for r in verification["removed_claims"]] + verification["narrative_flags"]
        messages.append({"role": "user", "content":
                         "VERIFIER REPORT - these parts of your note failed re-fetch verification: "
                         + _compact(problems, 3000)
                         + "\nReturn a corrected case_note (same PROTOCOL, action finish). Fix or drop failing "
                           "claims using only values from your observations. If too little remains, set "
                           "insufficient_evidence true."})
        reply = self._ask(messages, tracer)
        note = reply.get("case_note") if isinstance(reply, dict) else None
        return note if isinstance(note, dict) else None


# ------------------------------------------------------------------ agent
@dataclass
class Investigator:
    tools_factory: Any  # Callable[[CaseMemory, Tracer], ToolRegistry]
    provider: Any = None
    max_steps: int = 8
    revise: bool = True
    revisions: list[dict] = field(default_factory=list)

    def investigate(self, signal: dict, tracer: Tracer, case_id: str | None = None) -> InvestigationResult:
        case_id = case_id or f"CASE-{signal['height']}-{signal['name']}-{uuid.uuid4().hex[:6]}"
        memory = CaseMemory(case_id=case_id, signal=signal)
        tools: ToolRegistry = self.tools_factory(memory, tracer)
        revisions: list[dict] = []
        with tracer.span("agent.investigate", kind="AGENT", input={"case_id": case_id, "signal_id": signal["signal_id"]},
                         attrs={"case.id": case_id}) as root:
            if self.provider is None:
                planner = DeterministicPlanner()
                memory.plan = [f"{t}({json.dumps(a)})" for t, a in planner.plan(signal)] + ["fetch_address_history(first output address)"]
                for tool, args in planner.plan(signal):
                    tools.call(tool, args, "deterministic plan step")
                for tool, args in planner.follow_up(memory):
                    tools.call(tool, args, "deterministic follow-up")
                with tracer.span("agent.write_note", kind="CHAIN"):
                    draft = planner.write_note(signal, memory)
                planner_name, llm_calls, messages = planner.name, 0, None
            else:
                planner = LLMPlanner(self.provider, self.max_steps)
                draft, messages = planner.run(signal, tools, tracer)
                planner_name = planner.name

            with tracer.span("verify.note", kind="GUARDRAIL", input={"claims": len(draft.get("claims") or [])}) as vs:
                out = tools.verifier.verify_note(draft)
                vs.set_output({k: out["report"][k] for k in ("claims_total", "claims_verified", "passed")})
            if (self.provider is not None and self.revise and not out["report"]["passed"]
                    and messages is not None):
                revised = planner.revise(messages, out["report"], tracer)
                revisions.append({"before": out["report"], "revised_note": revised})
                if revised is not None:
                    with tracer.span("verify.revision", kind="GUARDRAIL") as vs:
                        out2 = tools.verifier.verify_note(revised)
                        vs.set_output({k: out2["report"][k] for k in ("claims_total", "claims_verified", "passed")})
                    revisions[-1]["after"] = out2["report"]
                    out = out2
            if self.provider is not None:
                llm_calls = planner.calls
            final = dict(out["note"])
            final.update({"case_id": case_id, "signal_id": signal["signal_id"], "block_hash": signal["block_hash"],
                          "height": signal["height"], "planner": planner_name, "disclaimer": NOTE_DISCLAIMER,
                          "evidence_index": {eid: {k: e[k] for k in ("tool", "args", "fetched_at", "source", "sha256")}
                                             for eid, e in memory.evidence.items()}})
            root.set_output({"claims_verified": out["report"]["claims_verified"],
                             "passed": out["report"]["passed"]})
        return InvestigationResult(case_id, planner_name, draft, final, out["report"], revisions,
                                   memory.to_dict(), tracer.export(), tracer.status(), llm_calls)


def render_text(note: dict, verification: dict) -> str:
    """Human-readable case note. Only verified claims appear; removed claims are listed."""
    lines = [f"CASE {note['case_id']}  |  status: PENDING ANALYST REVIEW", "=" * 78,
             note.get("headline", ""), "",
             f"Block {note['height']}  {note['block_hash']}", f"Signal  {note['signal_id']}",
             f"Planner {note['planner']}", "", "VERIFIED FINDINGS (each re-fetched from source):"]
    for c in note.get("claims", []):
        cites = ", ".join(f"{r['type']}:{r['id'][:16]}...{r['field']}" if len(str(r['id'])) > 20
                          else f"{r['type']}:{r['id']}.{r['field']}" for r in c.get("refs", []))
        lines += [f"  [{c['id']}] {c['text']}", f"        cites: {cites}"]
    if not note.get("claims"):
        lines.append("  (none - insufficient evidence)")
    lines += ["", "ASSESSMENT:", f"  {note.get('assessment', '')}", "", "UNCERTAINTY:",
              f"  {note.get('uncertainty', '')}", "",
              f"RECOMMENDED ACTION: {note.get('recommended_action')}  (no automated blocking, freezing or filing)"]
    removed, flags = verification.get("removed_claims") or [], verification.get("narrative_flags") or []
    if removed or flags:
        lines += ["", "REMOVED / FLAGGED BY VERIFIER:"]
        for r in removed:
            lines.append(f"  [{r['claim_id']}] {r['outcome']}: {'; '.join(r['reasons'])[:200]}")
        for f in flags:
            lines.append(f"  ({f['field']}) {f['issue']}: {f['text'][:120]}")
    lines += ["", f"Verification: {verification.get('claims_verified')}/{verification.get('claims_total')} claims verified; "
              f"passed={verification.get('passed')}", "", note.get("disclaimer", "")]
    return "\n".join(lines)
