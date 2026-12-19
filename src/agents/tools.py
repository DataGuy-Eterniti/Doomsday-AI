"""Agent tools and per-case memory.

Tools: get_signals, fetch_block, fetch_tx, fetch_address_history, verify_claim.
Every successful tool call is stored as an evidence item (E1, E2, ...) in the case memory,
with its arguments, timestamp, source and the SHA-256 of the canonical observation.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable

from src.agents.evidence import EvidenceStore, summarize_address, summarize_block, summarize_tx
from src.agents.verification import ClaimVerifier
from src.observability.tracing import Tracer
from src.provenance import sha256_bytes, utc_now_iso
from src.state import StateDB

TOOL_SPECS = {
    "get_signals": {"description": "Anomaly signals already computed for a block.",
                    "args": {"block_hash": "64-char lower-case hex block hash"}},
    "fetch_block": {"description": "Block metadata (height, timestamp, tx_count).",
                    "args": {"block": "block hash or height"}},
    "fetch_tx": {"description": "Transaction summary: confirmation, fee, inputs, outputs with values (sats) and addresses.",
                 "args": {"txid": "64-char lower-case hex txid"}},
    "fetch_address_history": {"description": "Address totals and its most recent confirmed transactions (bounded).",
                              "args": {"address": "Bitcoin address, exact case"}},
    "verify_claim": {"description": "Re-fetch the cited evidence and check one claim before you rely on it.",
                     "args": {"claim": "{id, text, refs:[{type, id, field, value}]}"}},
}


class ToolError(RuntimeError):
    pass


@dataclass
class CaseMemory:
    case_id: str
    signal: dict
    plan: list[str] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    evidence: dict[str, dict] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def add_evidence(self, tool: str, args: dict, observation: Any, source: str) -> str:
        eid = f"E{len(self.evidence) + 1}"
        text = json.dumps(observation, sort_keys=True, default=str)
        self.evidence[eid] = {"tool": tool, "args": args, "fetched_at": utc_now_iso(), "source": source,
                              "sha256": sha256_bytes(text.encode()), "observation": observation}
        return eid

    def to_dict(self) -> dict:
        return {"case_id": self.case_id, "signal_id": self.signal.get("signal_id"), "plan": self.plan,
                "steps": self.steps, "evidence": self.evidence, "notes": self.notes}


@dataclass
class ToolRegistry:
    db: StateDB
    evidence: EvidenceStore
    memory: CaseMemory
    tracer: Tracer
    max_calls: int = 12
    calls: int = 0

    def __post_init__(self) -> None:
        self.verifier = ClaimVerifier(self.evidence, self.db)
        self._fns: dict[str, Callable[..., Any]] = {
            "get_signals": self._get_signals, "fetch_block": self._fetch_block, "fetch_tx": self._fetch_tx,
            "fetch_address_history": self._fetch_address, "verify_claim": self._verify_claim,
        }

    def call(self, tool: str, args: dict | None, thought: str = "") -> dict:
        """Execute one tool call. Errors are returned as observations, never raised to the planner."""
        args = args or {}
        step = {"step": len(self.memory.steps) + 1, "tool": tool, "args": args, "thought": thought[:500],
                "at": utc_now_iso()}
        with self.tracer.span(f"tool.{tool}", kind="TOOL", input=args, attrs={"tool.name": tool}) as span:
            if tool not in self._fns:
                step.update(ok=False, error=f"unknown tool {tool!r}; available: {sorted(self._fns)}")
            elif self.calls >= self.max_calls:
                step.update(ok=False, error=f"tool budget of {self.max_calls} calls exhausted; finish now")
            else:
                self.calls += 1
                try:
                    obs = self._fns[tool](**args)
                    eid = None
                    if tool != "verify_claim":
                        eid = self.memory.add_evidence(tool, args, obs, self.evidence.source_name
                                                       if tool != "get_signals" else "local:signals")
                    step.update(ok=True, evidence_id=eid, observation=obs)
                except TypeError as exc:
                    step.update(ok=False, error=f"bad arguments for {tool}: {exc}")
                except Exception as exc:  # noqa: BLE001 - surfaced to the agent as an observation
                    step.update(ok=False, error=f"{type(exc).__name__}: {exc}"[:300])
            span.set_output({k: step.get(k) for k in ("ok", "evidence_id", "error")})
        self.memory.steps.append({k: v for k, v in step.items() if k != "observation"})
        return step

    # ------------------------------------------------------------- tools
    def _get_signals(self, block_hash: str) -> list[dict]:
        sigs = self.db.signals_for_block(block_hash)
        if not sigs:
            raise ToolError(f"no signals stored for block {block_hash}")
        keep = ("signal_id", "name", "status", "score", "threshold", "sample_size", "height",
                "block_hash", "explanation")
        out = []
        for s in sigs:
            d = {k: s[k] for k in keep}
            ev = s.get("evidence", {})
            d["evidence"] = {k: ev[k] for k in ("value_sats", "count", "distinct_txids", "extreme_count",
                                                 "expected_count", "threshold_sats") if k in ev}
            d["evidence"]["outputs"] = ev.get("outputs", [])[:5]
            out.append(d)
        return out

    def _fetch_block(self, block: str | int) -> dict:
        return summarize_block(self.evidence.block(block))

    def _fetch_tx(self, txid: str) -> dict:
        return summarize_tx(self.evidence.tx(txid))

    def _fetch_address(self, address: str) -> dict:
        a = self.evidence.address(address)
        return summarize_address(address, a["stats"], a["txs"])

    def _verify_claim(self, claim: dict) -> dict:
        return self.verifier.verify_claim(claim).to_dict()
