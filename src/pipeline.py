"""Shared pipeline steps used by the CLI and experiments: investigator construction, sanctions list loading,
and signal -> agent case note -> verification -> pending case (with evidence files)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.agents.evidence import EvidenceStore
from src.agents.investigator import Investigator, render_text
from src.agents.tools import ToolRegistry
from src.compliance.cases import CaseStore
from src.connectors.bitcoin import EsploraClient, EsploraConfig
from src.connectors.ofac import SanctionsList, load_sanctions_list
from src.llm import get_provider, load_settings
from src.provenance import REPO_ROOT, verify_manifest, write_json
from src.state import StateDB

MANIFESTS = REPO_ROOT / "data" / "manifests"
CASE_STATUSES = ("ALERT", "SCREENING_HIT")  # signal statuses that open a case


def latest_sanctions_extract() -> Path | None:
    """Newest E007 extract whose manifest verifies (the raw XML is git-ignored, so only it may be absent)."""
    for m in sorted(MANIFESTS.glob("E007-*.json"), reverse=True):
        man = json.loads(m.read_text(encoding="utf-8"))
        problems = [p for p in verify_manifest(man) if "data/raw/" not in p]
        if not problems:
            return (REPO_ROOT / "results" / "processed" / "e007_ofac_sanctions" / man["run_id"]
                    / "xbt_addresses.json")
    return None


def load_sanctions() -> SanctionsList | None:
    p = latest_sanctions_extract()
    return load_sanctions_list(p) if p else None


def make_investigator(db: StateDB, evidence_budget: int, clients: list, sanctions: SanctionsList | None = None,
                      settings=None, *, provider=None):
    settings = settings or load_settings()
    provider = get_provider(settings) if provider is None else provider  # shared provider preserves run budget

    def client_factory():
        c = EsploraClient(EsploraConfig(max_requests=evidence_budget, min_interval_s=0.5))
        clients.append(c)
        return c
    store = EvidenceStore(db, client_factory=client_factory)
    inv = Investigator(lambda mem, tr: ToolRegistry(db, store, mem, tr, sanctions=sanctions), provider=provider,
                       compile_claims=True)
    return settings, inv


def investigate_and_open(db: StateDB, inv: Investigator, signal: dict, tracer, out_dir: Path,
                         demo: bool = False) -> tuple[dict[str, Any], list[Path]]:
    res = inv.investigate(signal, tracer)
    note = res.final_note
    if demo:
        note["demonstration"] = ("No ALERT was raised in this run. This case was opened on the highest scoring "
                                 "non-alert signal only to demonstrate the workflow.")
    case = CaseStore(db).create(res.case_id, signal["signal_id"], signal["block_hash"], note, res.verification,
                                res.memory, res.planner)
    text = render_text(note, res.verification)
    if demo:
        text = "DEMONSTRATION CASE (no ALERT in this run)\n" + text
    files = [write_json(out_dir / f"{res.case_id}.json", res.to_dict()),
             write_json(out_dir / f"{res.case_id}.planner_log.json",
                        {"case_id": res.case_id, "planner": res.planner, "llm_calls": res.llm_calls,
                         "plan": res.memory.get("plan"), "planner_log": res.memory.get("planner_log"),
                         "tool_calls": res.memory.get("steps")})]
    p = out_dir / f"{res.case_id}.txt"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text + "\n", encoding="utf-8", newline="\n")
    files.append(p)
    row = {"case_id": case["case_id"], "status": case["status"], "planner": res.planner, "signal_id": signal["signal_id"],
           "signal_status": signal["status"], "demonstration": demo, "llm_calls": res.llm_calls,
           "claims_total": res.verification["claims_total"], "claims_verified": res.verification["claims_verified"],
           "passed": res.verification["passed"], "tool_calls": len(res.memory.get("steps") or [])}
    return row, files
