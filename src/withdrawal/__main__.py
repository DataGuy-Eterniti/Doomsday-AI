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
from src.provenance import REPO_ROOT
from src.withdrawal.sources import LiveSource, SampleSource, live_sanctions, sample_sanctions
from src.withdrawal.store import CheckStore


def hosted_reviewer(settings):
    """One Future AGI ``detect_hallucination`` call: is the model's explanation supported by the accepted findings?"""
    from fi.evals import evaluate

    def review(text: str, evidence: str) -> dict:
        try:
            r = evaluate("detect_hallucination", engine="turing", model="turing_flash", output=text, context=evidence,
                         input="Explain to a compliance officer what this address check found, using only the evidence.",
                         fi_api_key=settings.key("FI_API_KEY"), fi_secret_key=settings.key("FI_SECRET_KEY"))
            passed, eval_id = getattr(r, "passed", None), (getattr(r, "metadata", None) or {}).get("eval_id")
            if getattr(r, "status", None) == "failed" or passed is None or not eval_id:
                return {"status": "unavailable", "eval_id": eval_id}
            return {"status": "passed" if passed else "failed", "eval_id": eval_id}
        except Exception as exc:  # noqa: BLE001 - an unavailable check withholds the text
            return {"status": "unavailable", "eval_id": None, "error": type(exc).__name__}
    return review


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
    return create_app(make=make, store=store, sample=args.sample, hosted_eval=hosted,
                      planner=provider.model if provider else "fixed rules", tracing=base.status()["future_agi"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.withdrawal", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sample", action="store_true", help="offline; only the built-in sample addresses work")
    ap.add_argument("--no-model", action="store_true", help="plan with fixed rules even if a model key is set")
    ap.add_argument("--no-hosted-eval", action="store_true", help="skip the Future AGI check (one call per check)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--db", default=None)
    args = ap.parse_args(argv)
    import uvicorn

    app = build(args)
    print(f"DOOMSDAY AI withdrawal check: http://{'127.0.0.1' if args.host == '0.0.0.0' else args.host}:{args.port}"
          f"  ({'offline, sample data only' if args.sample else 'live data'})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
