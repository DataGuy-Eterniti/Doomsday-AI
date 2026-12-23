"""Phase 5 regression cases. All HTTP is fake; no Future AGI credentials required."""
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from src.agents.batch_triage import replay, triage
from src.compliance.cases import CaseStore
from src.llm import LLMBudgetExceeded, LLMError, PaidInferenceBlocked, get_provider
from src.llm.settings import NVIDIA_MODEL, Settings
from src.provenance import sha256_file
from src.state import StateDB
from tests.agent_fakes import make_signal, BLOCK_HASH, HEIGHT

KEY = "nvapi-placeholder-test-not-a-credential"


class Response:
    def __init__(self, status=200, content='{"ok":true}', finish="stop"):
        self.status_code = status
        self.headers = {"retry-after": "0"}
        self.content = content
        self.finish = finish

    def json(self):
        return {"choices": [{"message": {"content": self.content}, "finish_reason": self.finish}]}


class Session:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.responses.pop(0)


def settings(**overrides):
    return Settings(**({"llm_provider": "nvidia", "_keys": {"NVIDIA_API_KEY": KEY},
                        "nvidia_free_endpoint_confirmed": True, "llm_max_calls": 2} | overrides))


class NvidiaTests(unittest.TestCase):
    def test_explicit_only(self):
        self.assertIsNone(get_provider(Settings(_keys={"NVIDIA_API_KEY": KEY})))

    def test_opt_in(self):
        for opts in ({"nvidia_free_endpoint_confirmed": False}, {"allow_paid_inference": True},
                     {"llm_model": "different-model"}):
            with self.assertRaises(PaidInferenceBlocked):
                get_provider(settings(**opts))

    def test_key_validation(self):
        for key in ("*", "nvapi-abc", KEY + " "):
            with self.assertRaises(LLMError):
                get_provider(settings(_keys={"NVIDIA_API_KEY": key}))

    def test_limits(self):
        for opts in ({"llm_max_calls": 0}, {"llm_max_calls": 40}, {"llm_max_tokens": 4097}):
            with self.assertRaises(LLMError):
                get_provider(settings(**opts))

    def test_request_shape_and_secret_redaction(self):
        sess = Session(Response())
        s = settings()
        p = get_provider(s, session=sess)
        answer = p.complete([{"role": "system", "content": "JSON only"},
                             {"role": "assistant", "content": "{}"},
                             {"role": "user", "content": "Return JSON"}], json_mode=True)
        url, call = sess.calls[0]
        self.assertEqual(url, "https://integrate.api.nvidia.com/v1/chat/completions")
        self.assertFalse(call["allow_redirects"])
        self.assertEqual(call["json"]["model"], NVIDIA_MODEL)
        self.assertEqual(call["json"]["messages"][2]["content"], [{"type": "text", "text": "Return JSON"}])
        self.assertEqual(call["json"]["messages"][0]["content"], "JSON only")
        self.assertEqual(call["json"]["messages"][1]["content"], "{}")
        self.assertNotIn("temperature", call["json"])
        self.assertNotIn("response_format", call["json"])
        self.assertEqual(call["json"]["reasoning_effort"], "low")
        self.assertEqual(answer.json(), {"ok": True})
        self.assertNotIn(KEY, repr(p) + repr(s) + json.dumps(s.public_summary()))

    def test_retry_counts_and_never_falls_back(self):
        sess = Session(Response(429), Response(429))
        p = get_provider(settings(), session=sess, sleep=lambda _: None)
        with self.assertRaises(LLMBudgetExceeded):
            p.complete([{"role": "user", "content": "test"}])
        self.assertEqual(len(sess.calls), 2)

    def test_incomplete_or_empty(self):
        for resp in (Response(content=None), Response(finish="length"), Response(302)):
            p = get_provider(settings(), session=Session(resp))
            with self.assertRaises(LLMError):
                p.complete([{"role": "user", "content": "test"}])


def seed(db):
    db.execute("INSERT INTO blocks VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (HEIGHT, BLOCK_HASH, "0"*64, 1, 1, 0, "a"*64, 0, 1, "test", "test"))
    db.commit()
    sig = make_signal(db)
    sig["evidence"] = {"outputs": []}
    db.save_signal(sig, "test")
    make_signal(db, name="benford_theoretical", status="INFO")
    return sig


class BatchTests(unittest.TestCase):
    def test_bounded_replay_preserves_source_and_avoids_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            source, output = [Path(directory) / n for n in ("old.sqlite", "new.sqlite")]
            with closing(StateDB(source)) as db:
                sig = seed(db)
            digest = sha256_file(source)
            with patch("src.agents.batch_triage.load_sanctions", return_value=None), \
                 patch("socket.socket.connect", side_effect=AssertionError("network prohibited")):
                r = replay(source, output, 1)
                self.assertEqual(r["cases_opened"], 1)
                self.assertEqual(r["cases"][0]["signal_id"], sig["signal_id"])
                self.assertEqual(r["cases"][0]["status"], "pending")
                with closing(StateDB(output)) as db:
                    self.assertEqual(triage(db, 1)["cases_opened"], 0)
                    case = CaseStore(db).get(r["cases"][0]["case_id"])
                    self.assertEqual(case["note"]["data_mode"], "historical_replay")
                with self.assertRaises(FileExistsError):
                    replay(source, output, 1)
            self.assertEqual(sha256_file(source), digest)

    def test_no_unverified_block(self):
        with closing(StateDB(":memory:")) as db:
            seed(db)
            db.execute("UPDATE blocks SET verified=0")
            db.commit()
            self.assertEqual(triage(db, 2)["cases_opened"], 0)

    def test_limits(self):
        with closing(StateDB(":memory:")) as db:
            for n in (0, 11):
                with self.assertRaises(ValueError):
                    triage(db, n)


if __name__ == "__main__":
    unittest.main()
