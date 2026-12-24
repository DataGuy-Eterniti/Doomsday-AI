"""E018: reliability of the corrected agent under a frozen protocol (evals/e018/protocol.json).

E015 is the unchanged baseline. E018 adds previously unseen targets, separates the execution path from the
outcome (a deterministic fallback is never an LLM success), and fixes acceptance criteria before any
inference.

  freeze   select targets by the written rule and freeze the protocol (no inference, no network)
  replay   offline replay of every E015 trace through the corrected code (recorded evidence, scripted
           replies; no network, no inference). Replies the E015 logs did not record are stand-ins, counted.
  dry-run  check protocol hash, source databases, provider settings and budget; send nothing
  run      the live run. Refused unless --approved-by names the person who approved it.

  .venv\\Scripts\\python.exe -m experiments.e018_corrected_agent freeze|replay|dry-run|run
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import tempfile
import time
from collections import Counter
from pathlib import Path

import requests

from experiments.e015_live_reliability import investigator as live_investigator
from experiments.e015_live_reliability import measure
from src.agents.investigator import Investigator
from src.agents.outcomes import execution_path, failure_classes, outcome
from src.agents.recorded import RecordedClient, RecordedEvidenceStore
from src.agents.tools import ToolRegistry
from src.llm.providers import OpenAICompatibleProvider
from src.observability.tracing import Tracer
from src.pipeline import investigate_and_open, load_sanctions
from src.provenance import REPO_ROOT, build_manifest, make_run_id, sha256_file, utc_now_iso, verify_manifest, write_json
from src.state import StateDB

E018 = REPO_ROOT / "evals" / "e018"
STATE = REPO_ROOT / "data" / "state"
E015_RUN = "E015-20261223T225933Z"
E015_DIR = REPO_ROOT / "results/raw/e015_live_reliability" / E015_RUN
SOURCES = ("E008-20261219T144218Z.sqlite", "E009-20261219T144510Z.sqlite")
MAX_STEPS = 7          # live E018: leaves 2 of the 12 provider attempts per investigation for retries
E015_MAX_STEPS = 8     # replay uses the E015 setting so recorded replies are consumed at the steps they answered
CALLS_PER_INVESTIGATION = 12
GOOD_OUTCOMES = ("verified_finding", "correct_abstention", "no_anomaly")
BILLING_OR_AUTH_STATUSES = {401, 402, 403}  # runner safety stop added with the approval (not a protocol change)


# ------------------------------------------------------------------ freeze
def select_targets() -> list[dict]:
    e015 = json.loads((REPO_ROOT / "evals/e015/protocol.json").read_text())
    used = {t["signal_id"] for t in e015["targets"]}
    targets = [dict(t, origin="e015") for t in e015["targets"]]
    with sqlite3.connect(f"file:{STATE / SOURCES[1]}?mode=ro", uri=True) as c:
        rows = c.execute("SELECT signal_id, name, status, height FROM signals ORDER BY height, name").fetchall()
    fresh = [r for r in rows if r[0] not in used and r[1] not in ("benford_theoretical", "sanctions_screening")]

    def take(status, k, category):
        return [{"category": category, "source_db": SOURCES[1], "signal_id": r[0], "height": r[3], "name": r[1],
                 "status": r[2], "origin": "unseen"} for r in [r for r in fresh if r[2] == status][:k]]
    return targets + take("ALERT", 3, "unseen_alert") + take("INSUFFICIENT_EVIDENCE", 3, "control_insufficient_evidence") \
        + take("NORMAL", 2, "control_normal")


def freeze() -> None:
    if (E018 / "protocol.sha256").exists():
        raise SystemExit("E018 protocol is already frozen; it is never re-frozen. Create a new experiment instead.")
    targets = select_targets()
    llm_runs = len(targets) + 2  # two extra repeats of the single sanctions target, as in E015
    protocol = {
        "schema": "doomsdayai.e018-protocol/1",
        "title": "E018 corrected-agent reliability: frozen protocol",
        "frozen_at_utc": utc_now_iso(),
        "baseline": f"{E015_RUN} (unchanged); failure taxonomy E017",
        "question": "After the E017 corrections, how often does the live free-tier LLM agent complete on the LLM "
                    "path with a verified or correctly abstaining case, and do controls abstain?",
        "source_databases": {n: sha256_file(STATE / n) for n in SOURCES},
        "target_selection_rule": "All 10 E015 targets, then from E009 signals not used by E015 (excluding "
                                 "benford_theoretical and sanctions_screening), ordered by (height, name): the "
                                 "first 3 ALERT, first 3 INSUFFICIENT_EVIDENCE and first 2 NORMAL. Fixed before "
                                 "any E018 inference; outcomes unknown at selection.",
        "targets": targets,
        "arms": {"deterministic": {"repeats_per_target": 1},
                 "llm": {"provider": "nvidia build free tier (NVIDIA_FREE_ENDPOINT_CONFIRMED=true)",
                         "model": "nvidia/nemotron-3.5-lightning-30b-a3b", "mode": "compiled claims",
                         "max_steps": MAX_STEPS, "repeats_per_target": 1, "extra_repeats": {"sanctions_hit": 2},
                         "provider_timeouts": {"completion_s": 110, "attempt_s": 50, "max_retries": 2}}},
        "budget": {"llm_attempts_per_investigation": CALLS_PER_INVESTIGATION,
                   "llm_investigations": llm_runs,
                   "llm_attempts_total_cap": llm_runs * CALLS_PER_INVESTIGATION,
                   "llm_attempts_expected": "about 8 per alert investigation and 3 per control (E015 mean 8.25)",
                   "evidence_requests_per_investigation": 25,
                   "evidence_requests_total_cap": (len(targets) + llm_runs) * 25,
                   "paid_inference": "refused (ALLOW_PAID_INFERENCE=false)", "personal_expenditure": "0",
                   "stop_rule": "Stop starting investigations when the remaining LLM cap is below 12 attempts or "
                                "the evidence cap below 25; record the stop and the untested targets."},
        "definitions": {
            "path": "llm | llm_template_narrative | deterministic_fallback | deterministic (src.agents.outcomes)",
            "outcome": "verified_finding | needs_further_investigation | insufficient_evidence | "
                       "correct_abstention | no_anomaly | execution_failure",
            "llm_success": "path == llm and outcome in (verified_finding, correct_abstention, no_anomaly)",
            "failure_classes": "src.agents.outcomes.FAILURE_CLASSES, assigned from log entries only"},
        "acceptance_criteria": {
            "A1_unsupported_claims": "0 unsupported claims in final notes, both arms (hard requirement)",
            "A2_control_abstention": "every INSUFFICIENT_EVIDENCE control: correct_abstention, both arms; "
                                     "every NORMAL control: no_anomaly or correct_abstention",
            "A3_llm_success": f"llm_success on at least 2/3 of LLM investigations (E015 baseline 5/12)",
            "A4_fallbacks": "at most 2 deterministic fallbacks caused by provider failure",
            "A5_invented_identifiers": "0 invented identifiers reach the evidence source (guard rejections are "
                                       "counted and reported)",
            "A6_no_alert_regression": "deterministic arm: verified_finding on every alert target",
            "reporting": "All criteria are reported whether met or not; a failed criterion is a result."},
    }
    E018.mkdir(parents=True, exist_ok=True)
    path = E018 / "protocol.json"
    path.write_text(json.dumps(protocol, indent=1) + "\n", encoding="utf-8", newline="\n")
    (E018 / "protocol.sha256").write_text(f"{sha256_file(path)}  protocol.json\n", encoding="utf-8", newline="\n")
    print(f"frozen {len(targets)} targets, {llm_runs} LLM investigations; sha256 {sha256_file(path)}")


def load_protocol(check_sources: bool = True) -> dict:
    expected = (E018 / "protocol.sha256").read_text(encoding="utf-8").split()[0]
    actual = sha256_file(E018 / "protocol.json")
    if actual != expected:
        raise SystemExit(f"E018 protocol changed since it was frozen ({actual} != {expected}). Nothing was run.")
    protocol = json.loads((E018 / "protocol.json").read_text(encoding="utf-8"))
    for name, digest in (protocol["source_databases"].items() if check_sources else ()):
        if not (STATE / name).exists() or sha256_file(STATE / name) != digest:
            raise SystemExit(f"Source database {name} is missing or changed. Nothing was run.")
    return protocol | {"sha256": actual}


# ------------------------------------------------------------------ replay
class ReplaySession:
    """Serves recorded E015 replies as provider responses. A recorded provider failure becomes one hung
    attempt (ReadTimeout) followed by the next reply, which is how the corrected retry should behave."""

    def __init__(self, replies: list[dict], hang_at: set[int]):
        self.replies, self.hang_at, self.attempt, self.served = list(replies), set(hang_at), 0, 0
        self.stand_ins = 0

    def post(self, url, json=None, timeout=None, headers=None, **_):
        self.attempt += 1
        if self.served in self.hang_at:
            self.hang_at.discard(self.served)
            raise requests.ReadTimeout("replayed E015 provider timeout")
        if self.served < len(self.replies):
            r = self.replies[self.served]
        else:
            r = {"kind": "stand_in", "text": json_dumps(STAND_IN_FINISH)}
        self.served += 1
        if r["kind"] == "stand_in":
            self.stand_ins += 1
        return _Resp(r["text"])


class _Resp:
    status_code, headers = 200, {}

    def __init__(self, text):
        self.text = text

    def json(self):
        return {"model": "replay", "choices": [{"message": {"content": self.text}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0}}


def json_dumps(obj) -> str:
    return json.dumps(obj)


STAND_IN_FINISH = {"thought": "stand-in (reply not recorded in E015)", "action": {"tool": "finish"},
                   "case_note": {"headline": "Replay stand-in note.", "claims": [],
                                 "assessment": "Replay stand-in: the E015 log did not record this reply.",
                                 "uncertainty": "Stand-in text; no conclusion is drawn from it.",
                                 "recommended_action": "analyst_review", "insufficient_evidence": False}}


def recorded_replies(case: dict, log: dict) -> tuple[list[dict], set[int]]:
    """Turn the E015 planner log into replay replies; mark where the provider failed."""
    replies, hang_at = [], set()
    entries = log["planner_log"]
    keys = ("headline", "assessment", "uncertainty", "recommended_action", "insufficient_evidence")
    # First finish: the LLM's first note (draft_note). Later finishes: the recorded revised notes.
    notes = [{k: case["draft_note"].get(k) for k in keys}]
    notes += [{k: (rv.get("revised_note") or {}).get(k) for k in keys}
              for rv in case.get("revisions") or [] if rv.get("revised_note")]
    finishes = 0
    for e in entries:
        if e["kind"] == "llm_reply":
            if e.get("tool") == "__invalid__":
                text = e.get("raw_excerpt")
                replies.append({"kind": "recorded" if text else "stand_in",
                                "text": text or "not json (E015 recorded no excerpt)"})
            elif e.get("tool") == "finish":
                note = notes[min(finishes, len(notes) - 1)]
                finishes += 1
                replies.append({"kind": "recorded", "text": json_dumps(
                    {"thought": e.get("thought", ""), "action": {"tool": "finish"},
                     "case_note": dict(note, claims=[])})})
            else:
                replies.append({"kind": "recorded", "text": json_dumps(
                    {"thought": e.get("thought", ""), "action": {"tool": e.get("tool"), "args": e.get("args") or {}}})})
        elif e["kind"] in ("fallback", "revision_failed"):
            hang_at.add(len(replies))
    return replies, hang_at


def replay() -> None:
    manifest = json.loads((REPO_ROOT / "data/manifests" / f"{E015_RUN}.json").read_text())
    if verify_manifest(manifest):
        raise SystemExit("E015 manifest does not verify; replay refused.")
    summary = json.loads((E015_DIR / "summary.json").read_text())
    protocol = json.loads((REPO_ROOT / "evals/e015/protocol.json").read_text())
    status = {t["signal_id"]: t["status"] for t in protocol["targets"]}
    sanctions = load_sanctions()
    run_id, started = make_run_id("E018"), utc_now_iso()
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for r in summary["rows"]:
            src = STATE / f"{E015_RUN}-{r['arm']}-{protocol_source(protocol, r['signal_id'])}"
            if not src.exists():
                rows.append({"case_id": r["case_id"], "arm": r["arm"], "skipped": f"missing {src.name}"})
                continue
            copy = Path(tmp) / f"{r['case_id']}.sqlite"
            shutil.copyfile(src, copy)
            db = StateDB(copy)
            client = RecordedClient(db)
            store = RecordedEvidenceStore(db, client_factory=lambda c=client: c)
            session = None
            provider = None
            case = json.loads((E015_DIR / r["arm"] / f"{r['case_id']}.json").read_text())
            if r["arm"] == "llm":
                log = json.loads((E015_DIR / "llm" / f"{r['case_id']}.planner_log.json").read_text())
                replies, hang_at = recorded_replies(case, log)
                session = ReplaySession(replies, hang_at)
                provider = OpenAICompatibleProvider(name="groq", api_key="replay-no-network", session=session,
                                                    sleep=lambda s: None, max_calls=CALLS_PER_INVESTIGATION)
            inv = Investigator(lambda m, t: ToolRegistry(db, store, m, t, sanctions=sanctions), provider=provider,
                               compile_claims=provider is not None, max_steps=E015_MAX_STEPS)
            signal = db.signal(r["signal_id"])
            res = inv.investigate(signal, Tracer())
            db.close()
            plog = res.memory.get("planner_log") or []
            steps = res.memory.get("steps") or []
            bad = {x["claim_id"] for x in res.verification.get("results", []) if x.get("outcome") != "VERIFIED"}
            texts = [c["text"] for c in res.final_note.get("claims", [])]
            rows.append({
                "e015_case_id": r["case_id"], "arm": r["arm"], "category": r["category"],
                "signal_status": status[r["signal_id"]],
                "e015_path": execution_path(r["planner"]), "replay_path": execution_path(res.planner),
                "replay_outcome": outcome(status[r["signal_id"]], res.final_note, res.verification),
                "replay_failure_classes": sorted({c["class"] for c in failure_classes(
                    plog, steps, status[r["signal_id"]], res.final_note, timeout_s=10**9)}),
                "unsupported_claims_in_final_note": sum(1 for c in res.final_note.get("claims", []) if c.get("id") in bad),
                "duplicate_claims": len(texts) - len(set(texts)),
                "guard_rejections": sum(1 for s in steps if s.get("rejected_before_call")),
                "budget_refusals": sum(1 for s in steps if "budget" in str(s.get("error") or "")),
                "provider_retries": (session.attempt - session.served) if session else 0,
                "stand_in_replies": session.stand_ins if session else 0,
                "outcome_depends_on_stand_in": bool(session and session.stand_ins),
                "decision_policy_applied": any(e["kind"] == "decision_policy" for e in plog),
            })
    out = REPO_ROOT / "results/e018_corrected_agent" / run_id
    agg = replay_aggregate(rows)
    files = [write_json(out / "replay.json", {"run_id": run_id, "mode": "offline replay of E015 traces",
                                              "rows": rows, "aggregate": agg,
                                              "caveats": REPLAY_CAVEATS})]
    man = build_manifest(run_id=run_id, experiment="E018_offline_replay", started_at=started,
                         config={"source_run": E015_RUN, "max_steps": E015_MAX_STEPS, "network": "none",
                                 "inference": "none (scripted replies from E015 logs)"},
                         files=files, extra={"summary": agg})
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", man)
    for x in rows:
        if x.get("arm") == "llm":
            print(f"{x['e015_case_id'][5:]:42} {x['e015_path']:24} -> {x['replay_path']:24} {x['replay_outcome']:28}"
                  f" retries={x['provider_retries']} guard={x['guard_rejections']} stand-ins={x['stand_in_replies']}")
    print(json.dumps(agg, indent=1))
    print(f"manifest: data/manifests/{run_id}.json")


REPLAY_CAVEATS = [
    "Replay is non-adaptive: the recorded E015 actions are replayed even when the corrected code returns a "
    "different observation (e.g. a guard rejection), so it tests mechanics, not model behaviour.",
    "Replies E015 did not record (the reply after a provider timeout, repair answers, revision answers, invalid "
    "replies without an excerpt) are stand-ins and are counted per case. Stand-in narratives carry no conclusions.",
    "Evidence comes from the E015 state-database caches through the checksum-checked recorded store; no network.",
]


def protocol_source(protocol: dict, signal_id: str) -> str:
    return next(t["source_db"] for t in protocol["targets"] if t["signal_id"] == signal_id)


def replay_aggregate(rows: list[dict]) -> dict:
    out = {}
    for arm in ("deterministic", "llm"):
        sel = [r for r in rows if r.get("arm") == arm and "skipped" not in r]
        out[arm] = {"replayed": len(sel), "skipped": sum(1 for r in rows if r.get("arm") == arm and "skipped" in r),
                    "e015_paths": dict(Counter(r["e015_path"] for r in sel)),
                    "replay_paths": dict(Counter(r["replay_path"] for r in sel)),
                    "replay_outcomes": dict(Counter(r["replay_outcome"] for r in sel)),
                    "replay_outcomes_without_stand_ins": dict(Counter(r["replay_outcome"] for r in sel
                                                                      if not r["outcome_depends_on_stand_in"])),
                    "cases_with_stand_ins": sum(1 for r in sel if r["outcome_depends_on_stand_in"]),
                    "control_correct_abstention": f"{sum(1 for r in sel if r['signal_status'] == 'INSUFFICIENT_EVIDENCE' and r['replay_outcome'] == 'correct_abstention')}"
                                                  f"/{sum(1 for r in sel if r['signal_status'] == 'INSUFFICIENT_EVIDENCE')}",
                    "unsupported_claims_in_final_notes": sum(r["unsupported_claims_in_final_note"] for r in sel),
                    "duplicate_claims": sum(r["duplicate_claims"] for r in sel),
                    "guard_rejections": sum(r["guard_rejections"] for r in sel),
                    "budget_refusals": sum(r["budget_refusals"] for r in sel),
                    "provider_retries": sum(r["provider_retries"] for r in sel),
                    "stand_in_replies": sum(r["stand_in_replies"] for r in sel)}
    return out


# ------------------------------------------------------------------ live
def schedule(protocol: dict) -> list[tuple[str, dict, int]]:
    out = []
    extra = protocol["arms"]["llm"].get("extra_repeats", {})
    for t in protocol["targets"]:
        out += [("deterministic", t, 1), ("llm", t, 1)] + [("llm", t, r + 2) for r in range(extra.get(t["category"], 0))]
    return out


def preflight(protocol: dict):
    from src.llm import get_provider, load_settings
    from src.llm.settings import FREE_TIER_PROVIDERS
    settings = load_settings()
    name = settings.resolved_provider()
    if name != "nvidia" or name not in FREE_TIER_PROVIDERS or settings.allow_paid_inference:
        raise SystemExit(f"Refusing: provider {name!r}; E018 requires the NVIDIA free tier with ALLOW_PAID_INFERENCE=false.")
    if settings.llm_max_calls != CALLS_PER_INVESTIGATION:
        raise SystemExit(f"LLM_MAX_CALLS is {settings.llm_max_calls}; E018 fixes {CALLS_PER_INVESTIGATION}. Nothing sent.")
    t = protocol["arms"]["llm"]["provider_timeouts"]
    statuses: list[int] = []  # every HTTP status from the provider, for the stop rule and resource accounting

    def provider():
        session = requests.Session()
        session.hooks["response"].append(lambda r, *a, **k: statuses.append(r.status_code))
        p = get_provider(settings, session=session)
        p.timeout_s, p.attempt_timeout_s, p.max_retries = float(t["completion_s"]), float(t["attempt_s"]), t["max_retries"]
        return p
    provider()  # raises before anything is copied if the free tier is not confirmed
    provider.statuses = statuses
    return settings, provider


def run(approved_by: str) -> None:
    protocol = load_protocol()
    settings, provider = preflight(protocol)
    budget = protocol["budget"]
    run_id, started = make_run_id("E018"), utc_now_iso()
    out_dir = REPO_ROOT / "results/raw/e018_corrected_agent" / run_id
    sanctions = load_sanctions()
    dbs: dict = {}
    rows, files, llm_used, evidence_used = [], [], 0, 0
    stop_reason = ""
    for arm, target, repeat in schedule(protocol):
        # Approval condition: stop at once if the free entitlement ends or billing would be needed.
        denied = sorted({c for c in provider.statuses if c in BILLING_OR_AUTH_STATUSES})
        if denied and not stop_reason:
            stop_reason = f"provider returned HTTP {denied}: free entitlement or authorisation problem"
        base = {"arm": arm, "category": target["category"], "origin": target["origin"],
                "signal_id": target["signal_id"], "signal_status": target["status"], "height": target["height"],
                "repeat": repeat}
        if llm_used > budget["llm_attempts_total_cap"] - CALLS_PER_INVESTIGATION or \
                evidence_used > budget["evidence_requests_total_cap"] - budget["evidence_requests_per_investigation"]:
            rows.append(base | {"skipped": "budget stop rule"})
            continue
        if stop_reason:
            rows.append(base | {"skipped": stop_reason})
            continue
        key = (arm, target["source_db"])
        if key not in dbs:
            path = STATE / f"{run_id}-{arm}-{target['source_db']}"
            with sqlite3.connect(STATE / target["source_db"]) as s, sqlite3.connect(path) as d:
                s.backup(d)
            dbs[key] = StateDB(path)
        db, clients = dbs[key], []
        prov = provider() if arm == "llm" else None
        inv = live_investigator(db, prov, sanctions, clients, budget["evidence_requests_per_investigation"])
        inv.max_steps = MAX_STEPS
        signal = db.signal(target["signal_id"])
        t0 = time.monotonic()
        try:
            row, fs = investigate_and_open(db, inv, signal, Tracer(), out_dir / arm)
            case = json.loads(fs[0].read_text(encoding="utf-8"))
            plog = case["memory"].get("planner_log") or []
            steps = case["memory"].get("steps") or []
            files += fs
            rows.append(base | {"case_id": row["case_id"], "wall_s": round(time.monotonic() - t0, 2),
                                "evidence_requests": sum(c.requests_made for c in clients),
                                "llm_attempts": getattr(prov, "calls_made", 0) if prov else 0,
                                "path": execution_path(case["planner"]),
                                "outcome": outcome(target["status"], case["final_note"], case["verification"]),
                                "failure_classes": sorted({c["class"] for c in failure_classes(
                                    plog, steps, target["status"], case["final_note"], 110.0)}),
                                "guard_rejections": sum(1 for s in steps if s.get("rejected_before_call"))}
                        | measure(case, row, target))
        except Exception as exc:  # noqa: BLE001 - an infrastructure failure is a result
            rows.append(base | {"error": f"{type(exc).__name__}: {str(exc)[:200]}",
                                "wall_s": round(time.monotonic() - t0, 2),
                                "llm_attempts": getattr(prov, "calls_made", 0) if prov else 0})
        llm_used += rows[-1].get("llm_attempts", 0)
        evidence_used += sum(c.requests_made for c in clients)
        r = rows[-1]
        print(f"{arm:13s} {target['category']:30s} h={target['height']} rep={repeat} path={r.get('path')} "
              f"outcome={r.get('outcome')} wall={r.get('wall_s')}s llm={llm_used} ev={evidence_used} {r.get('error', '')}",
              flush=True)
    for db in dbs.values():
        db.close()
    summary = {"run_id": run_id, "approved_by": approved_by, "protocol_sha256": protocol["sha256"],
               "settings": settings.public_summary(), "llm_attempts_used": llm_used,
               "evidence_requests_used": evidence_used, "stop_reason": stop_reason or None,
               "provider_http_statuses": dict(Counter(provider.statuses)),
               "acceptance": acceptance(rows), "rows": rows}
    files.append(write_json(out_dir / "summary.json", summary))
    man = build_manifest(run_id=run_id, experiment="E018_corrected_agent", started_at=started,
                         config={"protocol": "evals/e018/protocol.json", "protocol_sha256": protocol["sha256"],
                                 "source_databases": protocol["source_databases"], "approved_by": approved_by},
                         files=files + [E018 / "protocol.json"],
                         extra={"summary": {k: v for k, v in summary.items() if k != "rows"}})
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", man)
    print(json.dumps(summary["acceptance"], indent=1))


def acceptance(rows: list[dict]) -> dict:
    done = [r for r in rows if "path" in r]
    llm = [r for r in done if r["arm"] == "llm"]
    ins = [r for r in done if r["signal_status"] == "INSUFFICIENT_EVIDENCE"]
    normal = [r for r in done if r["signal_status"] == "NORMAL"]
    det_alerts = [r for r in done if r["arm"] == "deterministic" and r["signal_status"] in ("ALERT", "SCREENING_HIT")]
    success = sum(1 for r in llm if r["path"] == "llm" and r["outcome"] in GOOD_OUTCOMES)
    fallbacks = sum(1 for r in llm if r["path"] == "deterministic_fallback")
    unsupported = sum(r["unsupported_claims_in_final_note"] for r in done)
    invented = sum(1 for r in done for s in [r] if "invented_identifier" in r["failure_classes"]
                   and not r.get("guard_rejections"))
    return {
        "A1_unsupported_claims": {"value": unsupported, "met": unsupported == 0},
        "A2_control_abstention": {"insufficient": f"{sum(r['outcome'] == 'correct_abstention' for r in ins)}/{len(ins)}",
                                  "normal": f"{sum(r['outcome'] in ('no_anomaly', 'correct_abstention') for r in normal)}/{len(normal)}",
                                  "met": all(r["outcome"] == "correct_abstention" for r in ins)
                                  and all(r["outcome"] in ("no_anomaly", "correct_abstention") for r in normal)},
        "A3_llm_success": {"value": f"{success}/{len(llm)}", "met": bool(llm) and success * 3 >= 2 * len(llm)},
        "A4_fallbacks": {"value": fallbacks, "met": fallbacks <= 2},
        "A5_invented_identifiers_reaching_source": {"value": invented, "met": invented == 0},
        "A6_no_alert_regression": {"value": f"{sum(r['outcome'] == 'verified_finding' for r in det_alerts)}/{len(det_alerts)}",
                                   "met": all(r["outcome"] == "verified_finding" for r in det_alerts)},
        "not_run": sum(1 for r in rows if "path" not in r),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["freeze", "replay", "dry-run", "run"])
    ap.add_argument("--approved-by", default="", help="name of the person who approved this live run")
    a = ap.parse_args()
    if a.command == "freeze":
        freeze()
    elif a.command == "replay":
        replay()
    elif a.command == "dry-run":
        protocol = load_protocol()
        n = len(schedule(protocol))
        print(f"protocol {protocol['sha256'][:12]}  investigations {n} "
              f"({sum(1 for s in schedule(protocol) if s[0] == 'llm')} LLM)  "
              f"LLM attempt cap {protocol['budget']['llm_attempts_total_cap']}  "
              f"evidence cap {protocol['budget']['evidence_requests_total_cap']}")
        preflight(protocol)
        print("dry run: protocol, source databases, provider settings and budget checked; nothing sent")
    else:
        if not a.approved_by.strip():
            raise SystemExit("Refusing: the live run needs --approved-by <name> after explicit approval.")
        run(a.approved_by.strip())


if __name__ == "__main__":
    main()
