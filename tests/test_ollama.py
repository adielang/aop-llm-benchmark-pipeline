import io
import json
import unittest
from dataclasses import replace
from http.client import HTTPResponse
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from aop.__main__ import main
from aop.ollama import MODEL, ModelMismatch, Ollama
from aop.runner import Config, measure
from aop.schemas import metrics, validate_extended

STREAM = Path(__file__).with_name("fixtures").joinpath("ollama.ndjson").read_bytes()
CONFIG = Config("test", "id", "ollama", MODEL)
TAG = dict(name=MODEL, model=MODEL, size=123, digest="a" * 64,
           details=dict(format="gguf", quantization_level="Q4_K_M"))


def response(data, status=200, remaining=0):
    body = io.BytesIO(data if isinstance(data, bytes) else json.dumps(data).encode())
    body.status = status
    body.length = remaining
    return body


def end(**fields):
    return dict(model=MODEL, done=True) | fields


class TestOllama(unittest.TestCase):
    def setUp(self):
        self.http = self.enterContext(patch("aop.ollama.HTTPConnection"))
        self.conn = self.http.return_value
        self.adapter = Ollama()

    def discover(self, tag=TAG):
        self.conn.getresponse.side_effect = [
            response(dict(version="0.24.0")), response(dict(models=[tag]))]
        return self.adapter.discover(CONFIG)

    def attempt(self, body, config=CONFIG):
        self.conn.getresponse.side_effect = [body]
        return measure(config, self.adapter, "secret input")

    def test_visible_timing_and_native_counts(self):
        self.conn.getresponse.return_value = response(STREAM)
        row = measure(CONFIG, self.adapter, "secret input", iter([0, 1000000, 3000000, 9000000]).__next__)
        self.assertEqual(row["status"], "completed")
        for key, expected in dict(first_visible_content_ms=1, client_generation_ms=2,
                                  client_latency_ms=9, total_duration_ns=80000000,
                                  load_duration_ns=5000000, prompt_eval_ns=20000000,
                                  generation_ns=50000000, prompt_tokens=15, generated_tokens=4,
                                  prompt_eval_cached_count=7, done_reason="stop",
                                  engine_generation_tokens_per_sec=80).items():
            self.assertEqual(row[key], expected)
        for key in ("ttft_ms", "tpot_ms", "client_generation_tokens_per_sec",
                    "engine_prompt_tokens_per_sec", "observed_cache_state"):
            self.assertIsNone(row[key])
        self.assertNotIn("secret", json.dumps(row))

    def test_options(self):
        config = replace(CONFIG, requested_temperature=0, requested_top_k=5, requested_top_p=.9,
                         requested_seed=0, requested_context_capacity=4096, requested_max_output_tokens=128)
        row = self.attempt(response(STREAM), config)
        self.http.assert_called_once_with("127.0.0.1", 11434, timeout=120)
        method, path, raw, headers = self.conn.request.call_args.args
        self.assertEqual((method, path), ("POST", "/api/chat"))
        self.assertEqual(headers, {"Content-Type": "application/json"})
        self.assertEqual(json.loads(raw), dict(model=MODEL, stream=True,
                         messages=[dict(role="user", content="secret input")],
                         options=dict(temperature=0, top_k=5, top_p=.9, seed=0, num_ctx=4096, num_predict=128)))
        self.assertTrue(all(v is None for k, v in row.items() if k.startswith("observed_")))

    def test_missing_telemetry(self):
        row = self.attempt(response(end(message=dict(thinking="secret"))))
        self.assertEqual(row["status"], "completed")
        self.assertFalse(row["comparative_eligible"])
        for key in ("generated_tokens", "prompt_tokens", "first_visible_content_ms",
                    "prompt_eval_cached_count", "total_duration_ns"):
            self.assertIsNone(row[key])

    def test_invalid_streams(self):
        for body in (response(b""), response(STREAM.splitlines()[2]), response(STREAM + STREAM),
                     response(STREAM + b"{"), response(b"{"), response(STREAM, remaining=2),
                     response(end(model="wrong")), response(end(done=1)),
                     response(end(error="secret")), response(end(message={"content": 5})),
                     response(end(eval_count=True)), response(end(load_duration=-1)),
                     response(end(prompt_eval_cached_count="7")), response(end(done_reason="secret"))):
            row = self.attempt(body)
            self.assertEqual(row["status"], "failed")
            self.assertIsNone(row["generated_tokens"])
            self.assertIsNone(row["client_generation_ms"])
            self.assertNotIn("secret", json.dumps(row))

    def test_chunked_transfer(self):
        header = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
        chunks = b"".join(b"%x\r\n" % len(part) + part + b"\r\n"
                          for part in (STREAM[:30], STREAM[30:]))
        for trailer, status in [(b"0\r\n\r\n", "completed"), (b"", "failed")]:
            sock = Mock()
            sock.makefile.return_value = io.BufferedReader(io.BytesIO(header + chunks + trailer))
            body = HTTPResponse(sock)
            body.begin()
            row = self.attempt(body)
            self.assertEqual(row["status"], status, row["error"])
            if status == "failed":
                self.assertIsNone(row["total_duration_ns"])

    def test_transport(self):
        for body in (response(b"secret", 302), response(b"secret", 500), TimeoutError("secret")):
            self.conn.reset_mock()
            row = self.attempt(body)
            self.assertIn(row["error"], ("HTTPStatusError", "TimeoutError"))
            self.assertNotIn("secret", json.dumps(row))
            self.conn.request.assert_called_once()
            self.conn.close.assert_called_once()

    def test_endpoint(self):
        for url in ("http://example.org", "http://127.0.0.1:11434@evil", "http://127.0.0.1:8000"):
            with self.assertRaises(ValueError):
                Ollama(url)
        self.http.assert_not_called()

    def test_discovery(self):
        c = self.discover()
        self.assertEqual([call.args for call in self.conn.request.call_args_list],
                         [("GET", "/api/version"), ("GET", "/api/tags")])
        self.assertEqual((c.engine_version, c.model_fingerprint, c.artifact_size_bytes,
                          c.model_format, c.quantization), ("0.24.0", "a"*64, 123, "gguf", "Q4_K_M"))
        for change in (dict(name="other"), dict(model="other"), dict(digest="bad")):
            with self.assertRaises(ModelMismatch):
                self.discover(TAG | change)

    def test_comparison(self):
        config = replace(self.discover(), purpose="comparative", scenario_id="s", prompt_id="p",
                         trial_iteration=1, warm_up=False, requested_concurrency=1,
                         requested_temperature=0, requested_seed=42, requested_top_k=10,
                         requested_top_p=1, requested_context_capacity=4096,
                         requested_max_output_tokens=128, requested_cache_state="cold")
        row = self.attempt(response(STREAM), config)
        self.assertTrue(row["comparative_eligible"])
        for change in (dict(prompt_id=None), dict(model_fingerprint=None), dict(warm_up=True),
                       dict(purpose="diagnostic"), dict(trial_iteration=None), dict(requested_seed=None)):
            self.assertFalse(metrics(row | change)["comparative_eligible"])
            with self.assertRaises(ValueError):
                validate_extended(row | change)

    def test_cli(self):
        with TemporaryDirectory() as d:
            path = str(Path(d) / "test.jsonl")
            self.assertEqual(main([path]), 0)
            self.http.assert_not_called()
            self.conn.getresponse.side_effect = [response(dict(version="0.24.0")),
                                                 response(dict(models=[TAG])), response(STREAM)]
            self.assertEqual(main(["ollama-smoke", path]), 0)
            data = Path(path).read_text()
            self.assertNotIn("secret", data)
            self.assertNotIn("Reply with", data)
            offline, smoke = map(json.loads, data.splitlines())
            self.assertEqual(offline["source"], "simulated")
            self.assertFalse(smoke["comparative_eligible"])
            self.assertEqual(smoke["purpose"], "diagnostic")
            self.assertEqual(smoke["requested_concurrency"], 1)
            self.assertEqual(json.loads(self.conn.request.call_args.args[2])["options"],
                             dict(num_ctx=4096, num_predict=128))
