"""Start the withdrawal check.

  python -m src.withdrawal              real Bitcoin data and the OFAC list; uses the model and Future AGI keys in .env.
                                        The three built-in sample addresses use made-up data and say so.
  python -m src.withdrawal --sample     offline: only the sample addresses work; no network needed
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import replace

from src.llm.providers import LLMError, get_provider
from src.llm.settings import load_settings
from src.observability.tracing import Tracer, init_tracing
from src.payments.agents import MAX_CALLS
from src.provenance import REPO_ROOT
from src.withdrawal import futureagi
from src.withdrawal.sources import LiveSource, SampleSource, live_sanctions, sample_sanctions
from src.withdrawal.store import CheckStore


def hosted_reviewer(settings, task="Explain to a compliance officer what this address check found, using only the evidence."):
    """One Future AGI ``detect_hallucination`` call: is the model's explanation supported by the accepted findings?"""
    from fi.evals import evaluate

    secrets = [k for k in (settings.key("FI_API_KEY"), settings.key("FI_SECRET_KEY")) if k]

    def clean(msg) -> str:
        msg = " ".join(str(msg or "no reason given").split())
        for k in secrets:
            msg = msg.replace(k, "[key]")
        return msg[:300]

    def once(text: str, evidence: str) -> dict:
        if not futureagi.reachable():
            return {"status": "unavailable", "eval_id": None, "error": "Future AGI's server could not be reached."}
        try:
            r = evaluate("detect_hallucination", engine="turing", model="turing_flash", output=text, context=evidence,
                         input=task,
                         fi_api_key=settings.key("FI_API_KEY"), fi_secret_key=settings.key("FI_SECRET_KEY"))
            passed, eval_id = getattr(r, "passed", None), (getattr(r, "metadata", None) or {}).get("eval_id")
            reason = clean(getattr(r, "reason", None) or getattr(r, "error", None))
            if getattr(r, "status", None) == "failed" or passed is None or not eval_id:
                # The SDK reports refusals, timeouts and quota errors as a result without a verdict.
                return {"status": "unavailable", "eval_id": eval_id, "error": reason}
            return {"status": "passed" if passed else "failed", "eval_id": eval_id, "reason": reason}
        except Exception as exc:  # noqa: BLE001 - an unavailable check withholds the text
            return {"status": "unavailable", "eval_id": None, "error": clean(f"{type(exc).__name__}: {exc}")}

    def review(text: str, evidence: str) -> dict:
        v = once(text, evidence)
        if v["status"] == "unavailable" and any(w in v["error"].lower() for w in ("timed out", "timeout", "502", "503", "504")):
            v = once(text, evidence)
        return v
    return review


def check_futureagi() -> int:
    """Send one supported and one invented sentence to Future AGI, and print exactly what comes back."""
    settings = load_settings()
    if not settings.fi_credentials_present:
        print("FI_API_KEY and FI_SECRET_KEY are not both set in .env.")
        return 1
    if futureagi.diagnose():
        return 1
    review, ok = hosted_reviewer(settings), True
    evidence = "The destination has 3 confirmed transactions. The destination does not match any address on the sanctions list."
    for want, text in (("passed", "The destination has 3 confirmed transactions."),
                       ("failed", "The destination belongs to a ransomware group.")):
        v = review(text, evidence)
        ok &= v["status"] == want
        print(f"\n{text}\n  expected {want}, got {v['status']}\n  {v.get('reason') or v.get('error')}\n  eval id: {v['eval_id']}")
    print("\nFuture AGI checks are working." if ok else "\nNot working as expected. The lines above say why.")
    return 0 if ok else 1


def build(args):
    from src.withdrawal.web import create_app

    settings = load_settings()
    settings = replace(settings, llm_max_calls=min(settings.llm_max_calls, 12))  # per check
    try:
        provider = None if args.no_model else get_provider(settings)
    except LLMError as exc:
        print(f"Model not available: {exc}. Fixed rules will plan the check.")
        provider, args.no_model = None, True
    base = init_tracing(settings, "doomsday-withdrawal-check")
    hosted = settings.fi_credentials_present and not args.no_hosted_eval and provider is not None
    reviewer = hosted_reviewer(settings) if hosted else None
    real_list, sample_list = live_sanctions(), sample_sanctions()

    def make(is_sample: bool) -> dict:
        return {"source": SampleSource() if is_sample else LiveSource(),
                "sanctions": sample_list if is_sample else real_list,
                "provider": None if args.no_model else get_provider(settings), "reviewer": reviewer,
                "tracer": Tracer(_otel_tracer=base._otel_tracer, _provider=base._provider, _status=dict(base._status))}
    store = CheckStore(args.db or REPO_ROOT / "data/state" / ("withdrawal-sample.sqlite" if args.sample
                                                              else "withdrawal.sqlite"))

    more = replace(settings, llm_max_calls=min(settings.llm_max_calls, MAX_CALLS))  # shared by the four agents
    pay_review = hosted_reviewer(settings, "Summarise a stolen-payment case for a fraud officer, using only the facts.") if hosted else None

    def make_payment() -> dict:
        return {"provider": None if args.no_model else get_provider(more), "reviewer": pay_review,
                "tracer": Tracer(_otel_tracer=base._otel_tracer, _provider=base._provider, _status=dict(base._status))}
    pay_store = CheckStore(str(store.path).replace("withdrawal", "payment")) if str(store.path) != ":memory:" else CheckStore(":memory:")
    if args.record:
        if args.no_model or not hosted:
            print("Recording needs the model key and the Future AGI keys in .env.")
            return 1
        from src.withdrawal import site
        print("Running the three made-up cases with the live agents. This takes a minute or two.")
        return site.record(make_payment)
    return create_app(payments={"make": make_payment, "store": pay_store}, make=make, store=store, sample=args.sample, hosted_eval=hosted,
                      planner=provider.model if provider else "fixed rules", tracing=base.status()["future_agi"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.withdrawal", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sample", action="store_true", help="offline; only the built-in sample addresses work")
    ap.add_argument("--no-model", action="store_true", help="plan with fixed rules even if a model key is set")
    ap.add_argument("--no-hosted-eval", action="store_true", help="skip the Future AGI check (one call per check)")
    ap.add_argument("--check-futureagi", action="store_true", help="test the Future AGI connection (2 checks) and exit")
    ap.add_argument("--record", action="store_true", help="run the three made-up payment cases live, save them for the public page, and exit")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--db", default=None)
    args = ap.parse_args(argv)
    futureagi.quiet()
    if args.check_futureagi:
        return check_futureagi()
    import uvicorn

    app = build(args)
    if args.record:
        return 1 if app else 0
    base = f"http://{'127.0.0.1' if args.host == '0.0.0.0' else args.host}:{args.port}"
    print(f"DOOMSDAY AI stolen payment: {base}/   Bitcoin check: {base}/address"
          f"  ({'offline, sample data only' if args.sample else 'live data'})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
