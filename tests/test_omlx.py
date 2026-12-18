import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from aop.__main__ import main
from aop.omlx import MODEL, ModelMismatch, OMLX
from aop.runner import Config, measure
from aop.schemas import EXTENDED_0_3_0, metrics, validate_extended

KEY = "synthetic-test-secret"
CONFIG = Config("exp", "run", "omlx", MODEL, requested_max_output_tokens=128,
                engine_version="0.8.5", requested_concurrency=1)
MODELS = json.dumps({"data": [{"id": MODEL}]}).encode()


class Response(io.BytesIO):
    def __init__(self, body, status=200, length=None):
        super().__init__(body)
        self.status = status
        self.length = length

    def read1(self, size):
        return super().read1(min(7, size))


def chunk(delta=None, reason=None, model=MODEL, **extra):
    choices = [] if delta is None else [dict(delta=delta, finish_reason=reason, index=0)]
    obj = dict(model=model, choices=choices, **extra)
    return b"data: " + json.dumps(obj).encode() + b"\r\n\r\n"


TEXT = (b": heartbeat\r\n\r\n" + chunk({"role": "assistant", "content": None})
        + chunk({"content": ""}) + chunk({"content": "O"}) + chunk({"content": "K"}))
FINISH = chunk({}, "stop")
USAGE = chunk(usage=dict(prompt_tokens=8, completion_tokens=2, total_tokens=10))
DONE = b"data: [DONE]\n\n"
STREAM = TEXT + FINISH + USAGE + DONE


class AdapterTests(unittest.TestCase):
    def setUp(self):
        mock = patch("aop.omlx.HTTPConnection")
        self.connection = mock.start()
        self.addCleanup(mock.stop)
        self.conn = self.connection.return_value
        self.adapter = OMLX(KEY)

    def attempt(self, body=STREAM, config=CONFIG, **kwargs):
        self.conn.getresponse.return_value = Response(body, **kwargs)
        return measure(config, self.adapter, "test")

    def test_discovery_and_timing(self):
        self.conn.getresponse.side_effect = [Response(MODELS), Response(STREAM)]
        config = self.adapter.discover(CONFIG)
        ticks = iter([0, 1000000, 3000000, 9000000])
        row = measure(config, self.adapter, "test", ticks.__next__)
        self.assertEqual(row["status"], "completed")
        self.assertEqual(row["engine_version_source"], "operator")
        self.assertEqual(row["model"], MODEL)
        for key in ("model_fingerprint", "artifact_size_bytes", "quantization", "model_format",
                    "ttft_ms", "tpot_ms", "generation_ns", "observed_context_capacity"):
            self.assertIsNone(row[key])
        self.assertEqual([row[k] for k in ("first_visible_content_ms", "client_generation_ms",
                                         "client_latency_ms")], [1, 2, 9])
        self.assertEqual((row["prompt_tokens"], row["generated_tokens"], row["done_reason"]),
                         (8, 2, "stop"))
        self.assertEqual(row["token_count_source"]["generated_tokens"], "usage.completion_tokens")
        self.assertEqual(row["native_source"], "omlx:/v1/chat/completions")
        get, post = self.conn.request.call_args_list
        self.assertEqual(get.args, ("GET", "/v1/models"))
        self.assertEqual(post.args[:2], ("POST", "/v1/chat/completions"))
        for headers in (get.kwargs["headers"], post.args[3]):
            self.assertEqual(headers["Authorization"], "Bearer " + KEY)
        self.connection.assert_called_with("127.0.0.1", 8000, timeout=120)

    def test_settings(self):
        config = replace(CONFIG, requested_context_capacity=4096, requested_temperature=0,
                         requested_top_p=0.9, requested_top_k=10, requested_seed=42)
        row = self.attempt(config=config)
        payload = json.loads(self.conn.request.call_args.args[2])
        self.assertEqual(payload, dict(model=MODEL, messages=[dict(role="user", content="test")],
                                       stream=True, stream_options={"include_usage": True},
                                       temperature=0, top_p=0.9, top_k=10, seed=42, max_tokens=128))
        self.assertEqual(row["unsupported_settings"], ["context_capacity"])
        self.assertIsNone(row["observed_temperature"])
        self.assertIn("unsupported_settings", row["comparative_reasons"])

    def test_no_usage(self):
        row = self.attempt(TEXT + FINISH + DONE)
        self.assertEqual(row["status"], "completed")
        self.assertIsNone(row["generated_tokens"])
        self.assertIsNone(row["native_source"])
        self.assertIn("missing_output_usage", row["eligibility_reasons"])

    def test_raw_units_and_cache(self):
        terminal = chunk({}, "length", usage=dict(prompt_tokens=8, completion_tokens=2,
                         prompt_tokens_details={"cached_tokens": 4}, generation_time=9),
                         timings={"prompt_ms": 1.25})
        row = self.attempt(TEXT + terminal + DONE)
        self.assertEqual(row["done_reason"], "length")
        raw = row["native_telemetry"]
        self.assertEqual(raw["usage.prompt_tokens_details.cached_tokens"], 4)
        self.assertEqual(raw["usage.generation_time"], 9)
        self.assertEqual(raw["timings.prompt_ms"], 1.25)
        self.assertEqual(row["prompt_eval_cached_count"], 4)
        for k in ("prompt_eval_ns", "generation_ns", "observed_cache_state"):
            self.assertIsNone(row[k])
        for change in (dict(generation_ns=1), dict(prompt_tokens=1),
                       dict(native_telemetry=raw | {"private": KEY})):
            with self.assertRaises(ValueError):
                validate_extended(row | change)

    def test_incomplete_or_malformed(self):
        for body in (STREAM[:-1], TEXT + DONE, TEXT + FINISH, STREAM + DONE,
                     TEXT + FINISH + TEXT + DONE, TEXT + USAGE + DONE,
                     TEXT + FINISH + USAGE + USAGE + DONE, b"data: {\n\n" + STREAM,
                     chunk({"content": 1}) + FINISH + DONE,
                     TEXT + FINISH + chunk(usage={"completion_tokens": True}) + DONE,
                     TEXT + FINISH + chunk(usage={}, model="other") + DONE):
            with self.subTest(length=len(body)):
                row = self.attempt(body)
                self.assertEqual(row["status"], "failed")
                self.assertIsNone(row["generated_tokens"])
                self.assertIsNone(row["client_generation_ms"])
        self.assertEqual(self.attempt(length=1)["error"], "EOFError")

    def test_model_mismatch(self):
        for data in ([], [{"id": "other"}], [{"id": MODEL}] * 2):
            self.conn.getresponse.return_value = Response(json.dumps(dict(data=data)).encode())
            with self.assertRaises(ModelMismatch):
                self.adapter.discover(CONFIG)
        self.assertEqual(self.attempt(chunk({}, model="other") + STREAM)["error"], "ModelMismatch")

    def test_http_and_redirect(self):
        for status in (301, 302, 307, 308, 401, 403, 429, 500, 503):
            self.conn.request.reset_mock()
            row = self.attempt(KEY.encode(), status=status)
            self.assertEqual(row["error"], "HTTPStatusError")
            self.assertNotIn(KEY, json.dumps(row))
            self.conn.request.assert_called_once()

    def test_timeout(self):
        self.conn.getresponse.side_effect = TimeoutError(KEY)
        row = measure(CONFIG, self.adapter, "test")
        self.assertEqual(row["error"], "TimeoutError")
        self.assertNotIn(KEY, json.dumps(row))
        self.conn.close.assert_called_once()

    def test_loopback_and_key(self):
        for url in ("http://localhost:8000", "http://127.0.0.1:8001", "https://example.org"):
            with self.assertRaises(ValueError):
                OMLX(KEY, endpoint=url)
        for key in ("", "a\r\nb"):
            with self.assertRaises(ValueError):
                OMLX(key)
        self.connection.assert_not_called()

    def test_comparison(self):
        self.conn.getresponse.return_value = Response(MODELS)
        config = self.adapter.discover(replace(CONFIG, purpose="comparative", scenario_id="s",
            prompt_id="p", model_fingerprint="a"*64, artifact_size_bytes=123, warm_up=False,
            requested_cache_state="cold", trial_iteration=1, requested_temperature=0, requested_top_p=1))
        row = self.attempt(config=config)
        self.assertEqual(row["fingerprint_source"], "operator:sha256")
        self.assertFalse(row["comparative_eligible"])
        self.assertIn("unverified_active_model", row["comparative_reasons"])
        row = {k: row[k] for k in EXTENDED_0_3_0}
        row["schema_version"] = "0.3.0"
        row.update(metrics(row))
        validate_extended(row)
        self.assertTrue(row["comparative_eligible"], row["comparative_reasons"])
        for change in (dict(purpose="diagnostic"), dict(fingerprint_source="ollama:/api/tags.digest"),
                       dict(engine_version_source=None), dict(model_fingerprint=None)):
            self.assertFalse(metrics(row | change)["comparative_eligible"])

    @patch("aop.__main__.getpass.getpass", return_value=KEY)
    def test_smoke_and_redaction(self, prompt):
        body = chunk({"content": KEY}) + FINISH + chunk(usage={"extra": KEY, "completion_tokens": 1}) + DONE
        self.conn.getresponse.side_effect = [Response(MODELS), Response(body)]
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(output), redirect_stderr(output):
            path = Path(tmp) / "run.jsonl"
            self.assertEqual(main(["omlx-smoke", str(path), "--engine-version", "0.8.5"]), 0)
            data = path.read_text()
        prompt.assert_called_once()
        self.assertNotIn(KEY, data + output.getvalue() + repr(self.adapter))
        self.assertNotIn("Authorization", data)
        row = json.loads(data)
        self.assertFalse(row["comparative_eligible"])
        self.assertEqual(row["purpose"], "diagnostic")
        payload = json.loads(self.conn.request.call_args.args[2])
        self.assertEqual(payload["messages"][0]["content"], "Reply with only the word OK.")
        self.assertEqual(payload["max_tokens"], 128)

    def test_metadata_collision_cannot_be_archived(self):
        from aop.runner import run
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "result.jsonl"
            self.conn.getresponse.return_value = Response(STREAM)
            with self.assertRaisesRegex(ValueError, "Credential collision"):
                run(replace(CONFIG, scenario_id="prefix-" + KEY), self.adapter, "test", path)
            self.assertFalse(path.exists())

    def test_invalid_usage(self):
        for usage in (dict(prompt_tokens=5, completion_tokens=1, total_tokens=7),
                      dict(prompt_tokens=2, prompt_tokens_details={"cached_tokens": 3}),
                      dict(prompt_tokens=KEY)):
            row = self.attempt(TEXT + FINISH + chunk(usage=usage) + DONE)
            self.assertEqual(row["status"], "failed")
            self.assertNotIn(KEY, json.dumps(row))

    def test_previous_extended_contract(self):
        from aop.runner import Delta, End, Simulated
        from aop.schemas import EXTENDED_0_2_1
        row = measure(Config("e", "r", "simulator", "m"), Simulated([Delta("x"), End()]), "test")
        previous = {k: row[k] for k in EXTENDED_0_2_1}
        previous["schema_version"] = "0.2.1"
        previous.update(metrics(previous))
        validate_extended(previous)
        with self.assertRaises(ValueError):
            validate_extended(previous | {"native_telemetry": None})

    def test_no_echo_fallback(self):
        import getpass
        import warnings

        def unsafe_prompt(_):
            warnings.warn("Cannot disable echo", getpass.GetPassWarning)
            self.fail("Would read an echoed credential")

        with patch("aop.__main__.getpass.getpass", unsafe_prompt), redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                main(["omlx-smoke", "unused.jsonl"])
        self.connection.assert_not_called()

    def test_discovery_redirect(self):
        from aop.omlx import HTTPStatusError
        self.conn.getresponse.return_value = Response(KEY.encode(), 307)
        with self.assertRaises(HTTPStatusError):
            self.adapter.discover(CONFIG)
        self.conn.request.assert_called_once()
