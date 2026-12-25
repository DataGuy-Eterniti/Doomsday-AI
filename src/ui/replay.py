"""Interactive investigation replay: recorded agent runs, step by step.

Everything shown comes from a stored case record: the planner log, the tool calls, the evidence each call returned,
the deterministic verifier's report and feedback, any revision, the hosted Future AGI evaluation and dual
verification (when one was run) and the audit log. Nothing is generated, re-run or inferred here. The page renders
every step as plain HTML; ``/static/replay.js`` only reveals the steps in order and never makes a request.
"""
from __future__ import annotations

import json
from datetime import datetime

# Curated recorded cases. "focus" says what to watch; every statement in it is checked against the record in tests.
CURATED = [
    {"case_id": "CASE-617123-sanctions_screening-ed3411", "title": "Live AI agent investigation",
     "focus": "A live model plans the investigation, screens addresses against the OFAC SDN list and drafts the "
              "note; every claim is re-checked against source evidence before an analyst sees it."},
    {"case_id": "CASE-980780-repeated_amounts-c66672", "title": "The verifier rejects an AI-written sentence",
     "focus": "The model wrote a compliance conclusion that one screening result cannot support. The verifier "
              "rejected it, the model revised the note, and only the revision reached the case."},
    {"case_id": "CASE-980780-repeated_amounts-f8d5f4", "title": "Fresh traced run with Future AGI evaluation",
     "focus": "A fresh live investigation traced in Future AGI. The deterministic verifier and the hosted "
              "evaluator both failed the note, so the system abstained and left the decision to an analyst."},
    {"case_id": "CASE-980780-repeated_amounts-e06783", "title": "Model narrative replaced by verified claims",
     "focus": "Recorded live run (E025). The model chose four tool calls and drafted the note, but its draft and two "
              "revisions cited values their claims did not support. The narrative shown was compiled from the five "
              "verified claims: a fallback, not a model success. Future AGI flagged the draft and passed the final "
              "note."},
    {"case_id": "CASE-617123-sanctions_screening-1aea6a", "title": "Nothing could be verified",
     "focus": "The model's own claims did not match the evidence. None verified, so the case states insufficient "
              "evidence instead of showing the model's conclusions as findings."},
]
# Databases holding the curated cases (the only ones a public read-only deployment would serve).
CURATED_DBS = ("E010-20261223T205312Z-E008.sqlite", "E010-20261223T212806Z-E008.sqlite",
               "E024-20261224T203309Z-E018-20261224T005043Z-llm-E009-20261219T144510Z.sqlite",
               "E025-20261225T134141Z-E018-20261224T005043Z-llm-E009-20261219T144510Z.sqlite")
CURATED_IDS = [c["case_id"] for c in CURATED]

KIND_TITLES = {
    "planner_selected": "Planner selected", "llm_claims_checked": "Model-written claims measured",
    "claims_compiled": "Claims compiled from tool evidence", "verification": "Deterministic verifier",
    "verifier_feedback": "Verifier feedback to the model", "revision_verified": "Revision re-checked",
    "revision_outcome": "Revision outcome", "revision_unusable": "Revision unusable",
    "revision_failed": "Revision failed", "outcome": "Investigation outcome", "fallback": "Fallback",
    "narrative_fallback": "Narrative compiled from verified claims", "evidence_binding": "Citation check",
}


def _ts(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")) if s else None
    except ValueError:
        return None


def _short(v, n: int = 160) -> str:
    s = v if isinstance(v, str) else json.dumps(v, default=str, ensure_ascii=False)
    return s if len(s) <= n else s[: n - 1] + "…"


WITHHELD = "[withheld from the model by the injection guard; raw text is in the case evidence for the analyst]"


def _sha(s: str) -> str:
    import hashlib
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def observation_summary(obs, withheld: set[str] | None = None) -> list[tuple[str, str]]:
    """A few scalar facts of a recorded tool observation, in recorded order; lists are counted, not expanded.
    Strings the injection guard withheld from the model (by SHA-256) are not reproduced in the replay."""
    if not isinstance(obs, dict):
        return [("result", _short(obs, 120))]
    out = []
    for k, v in obs.items():
        if isinstance(v, (list, tuple)):
            out.append((k, f"{len(v)} items"))
        elif isinstance(v, dict):
            out.append((k, f"{len(v)} fields"))
        elif isinstance(v, str) and withheld and _sha(v) in withheld:
            out.append((k, WITHHELD))
        else:
            out.append((k, _short(v, 90)))
        if len(out) == 8:
            break
    return out


def replay_events(case: dict) -> list[dict]:
    """Ordered replay steps from one stored case. Each step carries only recorded values."""
    memory = case.get("memory") or {}
    note = case.get("note") or {}
    log = memory.get("planner_log") or []
    steps = list(memory.get("steps") or [])
    evidence = memory.get("evidence") or {}
    events: list[dict] = []

    def add(kind, title, at=None, **data):
        events.append({"kind": kind, "title": title, "at": at, "ok": None, **data})

    step_iter = iter(steps)
    used_steps = set()
    withheld = {c["sha256"] for e in log if e.get("kind") == "injection_guard"
                for c in e.get("checks") or [] if c.get("quarantined") and c.get("sha256")}
    if log:
        for e in log:
            k = e.get("kind")
            if k == "llm_reply":
                tool = e.get("tool")
                lat = e.get("latency_ms")
                meta = f"model call {e.get('call')}" + (f" · {lat / 1000:.1f} s" if lat else "")
                if tool and tool != "finish":
                    add("think", "Agent decides the next step", e.get("at"), text=e.get("thought"), meta=meta)
                    st = next(step_iter, None)
                    if st is not None:
                        used_steps.add(st.get("step"))
                        ev = evidence.get(st.get("evidence_id") or "") or {}
                        add("tool", f"Tool call: {st.get('tool')}", st.get("at"), args=st.get("args"),
                            ok=st.get("ok"), error=st.get("error"), evidence_id=st.get("evidence_id"),
                            facts=observation_summary(ev.get("observation"), withheld) if ev else [])
                else:
                    claims = e.get("case_note_claims")
                    add("draft", "Agent drafts the case note", e.get("at"), text=e.get("thought"),
                        meta=meta + (f" · {claims} model-written claims" if claims is not None else ""))
            elif k == "planner_selected":
                add("info", "Planner selected", e.get("at"), text=f"{e.get('planner')} ({e.get('reason')})")
            elif k == "llm_claims_checked":
                add("check", KIND_TITLES[k], e.get("at"), ok=e.get("passed"),
                    text=f"{e.get('claims_verified')}/{e.get('claims_total')} verified. {e.get('note', '')}")
            elif k == "claims_compiled":
                add("info", KIND_TITLES[k], e.get("at"),
                    text=f"{e.get('claims')} claims from {e.get('evidence_items')} evidence items ({e.get('source')}).")
            elif k in ("verification", "revision_verified"):
                flags = ", ".join(str(f).replace("_", " ") for f in e.get("flags") or [])
                add("check", KIND_TITLES[k], e.get("at"), ok=e.get("passed"),
                    text=(f"{e.get('claims_verified')}/{e.get('claims_total', e.get('claims_verified'))} claims "
                          f"verified · {'passed' if e.get('passed') else 'failed'}") + (f" · flags: {flags}" if flags else ""))
            elif k == "verifier_feedback":
                add("feedback", KIND_TITLES[k], e.get("at"),
                    problems=[{"field": p.get("field"), "issue": str(p.get("issue", "")).replace("_", " "),
                               "rejected": p.get("rejected") or p.get("text") or "", "fix": p.get("fix")}
                              for p in e.get("problems") or []])
            elif k == "injection_guard":
                add("guard", "Injection guard screened untrusted tool text", e.get("at"),
                    ok=e.get("verdict") != "quarantined",
                    text=f"{e.get('tool')}: {e.get('free_text_fields')} free-text fields, "
                         f"{e.get('quarantined_fields')} withheld from the model ({e.get('mode')}). "
                         "Raw evidence is kept for the analyst.")
            elif k == "narrative_fallback":
                add("check", "Narrative compiled from verified claims", e.get("at"),
                    ok=bool(e.get("verifier_passed")) and not e.get("binding_flags"),
                    text="The model's narrative could not pass, so the note was rebuilt from verified claims and "
                         "fixed limitation statements. Replaced flags: "
                         + (", ".join(sorted({str(x).replace("_", " ") for x in e.get("replaced_flags") or []}))
                            or "none") + ".")
            elif k == "outcome":
                add("outcome", KIND_TITLES[k], e.get("at"),
                    text=f"{str(e.get('outcome', '')).replace('_', ' ')} · path {e.get('path')}"
                         + (f" · {', '.join(str(x).replace('_', ' ') for x in e.get('failure_classes') or [])}"
                            if e.get("failure_classes") else ""))
            else:
                add("info", KIND_TITLES.get(k, str(k).replace("_", " ").capitalize()), e.get("at"),
                    text=_short({x: y for x, y in e.items() if x not in ("at", "seq", "kind")}, 220))
    for st in steps:  # deterministic runs (no planner log) or steps not paired with a model reply
        if st.get("step") in used_steps:
            continue
        ev = evidence.get(st.get("evidence_id") or "") or {}
        add("tool", f"Tool call: {st.get('tool')}", st.get("at"), args=st.get("args"), ok=st.get("ok"),
            error=st.get("error"), evidence_id=st.get("evidence_id"), text=st.get("thought"),
            facts=observation_summary(ev.get("observation"), withheld) if ev else [])
    ver = case.get("verification") or {}
    add("check", "Final verification of the case note", case.get("created_at"), ok=ver.get("passed"),
        text=f"{ver.get('claims_verified')}/{ver.get('claims_total')} claims verified · "
             f"{len(ver.get('narrative_flags') or [])} narrative statements flagged")
    dv = note.get("dual_verification")
    if dv:
        add("hosted", "Future AGI hosted evaluation", None, ok=dv.get("hosted_passed"),
            text=f"{dv.get('hosted_eval')} ({dv.get('hosted_model')}): {'pass' if dv.get('hosted_passed') else 'fail'}",
            eval_id=dv.get("hosted_eval_id"), trace_id=dv.get("trace_id"))
        add("dual", "Dual verification", None, ok=dv.get("status") == "agreed_pass",
            text=f"{str(dv.get('status')).replace('_', ' ')} · action: {dv.get('action')}. {dv.get('label')}.",
            reasons=dv.get("reasons") or [])
    add("human", "Case opened for a named analyst", case.get("created_at"),
        text=f"Status: {case.get('status')}. The system cannot approve or dismiss; a person decides.")
    first = next((t for t in (_ts(ev["at"]) for ev in events) if t), None)
    for ev in events:
        t = _ts(ev.get("at"))
        ev["offset_s"] = round((t - first).total_seconds(), 1) if (t and first) else None
    return events


def review_reasons(case: dict, signal: dict) -> list[str]:
    """Why this case needs a person, each reason read from the record."""
    note, ver = case.get("note") or {}, case.get("verification") or {}
    out = []
    if signal.get("status") == "SCREENING_HIT":
        out.append("An exact address match with the OFAC SDN list needs qualified interpretation: the listing may "
                   "postdate the transaction, and a match is not a finding of wrongdoing.")
    elif signal.get("status") == "ALERT":
        out.append("A statistical alert is an anomaly indicator against a reference baseline, not evidence of "
                   "wrongdoing.")
    if not ver.get("passed"):
        flags = sorted({str(f.get("issue", "")).replace("_", " ") for f in ver.get("narrative_flags") or []})
        out.append("The note failed deterministic verification" + (f" ({', '.join(flags)})" if flags else "")
                   + ", so its narrative is shown for audit, not as findings.")
    if ver.get("claims_removed"):
        out.append(f"{ver['claims_removed']} claims failed source re-checks and were removed from the note.")
    dv = note.get("dual_verification") or {}
    if dv.get("status") in ("disputed", "agreed_fail"):
        out.append(f"Dual verification: {dv['status'].replace('_', ' ')}. Neither verifier is treated as ground "
                   "truth.")
    log = (case.get("memory") or {}).get("planner_log") or []
    withheld = sum(e.get("quarantined_fields") or 0 for e in log if e.get("kind") == "injection_guard")
    if withheld:
        out.append(f"The injection guard withheld {withheld} untrusted text fields from the model; the analyst should "
                   "read the raw evidence.")
    if any(e.get("kind") == "narrative_fallback" and e.get("verifier_passed") for e in log):
        out.append("The narrative was compiled from verified claims because the model's own narrative did not pass.")
    if case.get("status") == "pending":
        out.append("No decision is recorded. The system never blocks, freezes, files or accuses; approve or dismiss "
                   "requires a named analyst and a reason, written to an append-only audit log.")
    return out
