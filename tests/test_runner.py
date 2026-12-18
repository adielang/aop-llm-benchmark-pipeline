import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from aop.legacy import map_legacy
from aop.runner import Config, Delta, End, Simulated, append_result, measure, run
from aop.schemas import LEGACY_0_1_0, TELEMETRY, validate_extended

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples/benchmark-test-payload.json"
WORKFLOW = ROOT / "workflows/aop-benchmark-data-pipeline-v0.1.0.template.json"
CONFIG = Config("experiment", "attempt", "sim", "model", "1", "digest", 100)


def clock(*ms):
    return iter(t * 1_000_000 for t in ms).__next__


def simulate(events, *ms):
    return measure(CONFIG, Simulated(events), "private", clock(*ms))


class LegacyTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(FIXTURE.read_text())

    def test_release_artifacts(self):
        self.assertEqual(hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
                         "8d22290700a187a6ef30f94a272f283bafd20b028acd207fd25c869c434727dd")
        self.assertEqual(hashlib.sha256(WORKFLOW.read_bytes()).hexdigest(),
                         "48c4b3311cd31610db2b38cb11dbeddb04cf7989d43cdf9b9ee6bca3c2d36393")
        nodes = json.loads(WORKFLOW.read_text())["nodes"]
        node = next(n for n in nodes if n["name"] == "Benchmark Test Data")
        self.assertEqual(json.loads(node["parameters"]["jsonOutput"]), self.data)

    def test_contract(self):
        guide = (ROOT / "docs/setup-guide.md").read_text()
        header = guide.split("```text\n")[1].splitlines()[0].split("\t")
        self.assertEqual(list(LEGACY_0_1_0), header)
        row = map_legacy(self.data)
        self.assertEqual(list(row.values()), [
            "TEST-AOP-002", "TEST-BATCH-001", "test", None,
            "qwen3:4b-instruct-2507-q4_K_M", 4096, 25, 254,
            10240, 740, 107.0939, 9263.311451, 233.44, 27.42, 3.2,
            None, None, None, "completed", None, None,
        ])

    def test_guardrails(self):
        for key, value in (("is_test", 1), ("eval_count", True), ("status", "failed"),
                           ("run_id", " "), ("load_duration_ns", -1), ("eval_duration_ns", 0)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                map_legacy(self.data | {key: value})


class MeasurementTests(unittest.TestCase):
    def test_multiple_tokens_and_delayed_end(self):
        events = [Delta(), Delta(role="assistant"), Delta("a b"), Delta(" c d e"),
                  Delta(), End(10, 5, 100_000_000, 250_000_000, 200, 300)]
        row = simulate(events, 100, 110, 190, 220)
        expected = dict(first_visible_content_ms=10, ttft_ms=None, tpot_ms=None, client_latency_ms=120,
                        client_generation_ms=80, client_generation_tokens_per_sec=None,
                        engine_prompt_tokens_per_sec=100, engine_generation_tokens_per_sec=20,
                        artifact_size_bytes=100, loaded_model_memory_bytes=200,
                        peak_inference_memory_bytes=300, source="simulated",
                        engine_version="1", model_fingerprint="digest", status="completed")
        for key, value in expected.items():
            self.assertEqual(row[key], value, key)

    def test_missing_usage(self):
        row = simulate([Delta("abc"), Delta("d"), End()], 0, 2, 4, 6)
        for key in (*TELEMETRY, "engine_prompt_tokens_per_sec", "engine_generation_tokens_per_sec",
                    "client_generation_tokens_per_sec", "tpot_ms"):
            self.assertIsNone(row[key], key)
        self.assertEqual(row["first_visible_content_ms"], 2)

    def test_no_content(self):
        row = simulate([Delta(), Delta(role="assistant"), End(generated_tokens=0)], 0, 7)
        self.assertEqual(row["status"], "completed")
        self.assertIsNone(row["first_visible_content_ms"])
        self.assertIsNone(row["client_generation_ms"])

    def test_undefined_rates(self):
        for n in (1, 4):
            row = simulate([Delta("text"), End(2, n, 0, 0)], 0, 1, 3)
            for key in ("tpot_ms", "client_generation_tokens_per_sec",
                        "engine_prompt_tokens_per_sec", "engine_generation_tokens_per_sec"):
                self.assertIsNone(row[key])

    def test_single_token_with_positive_interval(self):
        row = simulate([Delta("a"), Delta("b"), End(generated_tokens=1)], 0, 1, 3, 4)
        self.assertIsNone(row["tpot_ms"])
        self.assertIsNone(row["client_generation_tokens_per_sec"])

    def test_malformed_streams(self):
        for events in ([], [object()], [Delta(None)], [End(), End()], [End(), Delta("x")],
                       [End(generated_tokens=True)], [End(prompt_eval_ns=-1)], [Delta("x")]):
            with self.subTest(events=events):
                row = simulate(events, 0, 1, 2)
                self.assertEqual(row["status"], "failed")
                self.assertTrue(row["error"])
                self.assertIsNone(row["generated_tokens"])

    def test_startup_failure(self):
        class Unavailable:
            source = "simulated"

            def stream(self, config, prompt):
                raise TimeoutError("private")

        row = measure(CONFIG, Unavailable(), "private", clock(0, 25))
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["error"], "TimeoutError")
        self.assertEqual(row["client_latency_ms"], 25)
        self.assertIsNone(row["first_visible_content_ms"])

    def test_interruption(self):
        def broken():
            yield Delta("partial")
            raise RuntimeError("private")

        row = simulate(broken(), 0, 5, 10)
        self.assertEqual(row["error"], "RuntimeError")
        self.assertEqual(row["first_visible_content_ms"], 5)
        self.assertEqual(row["client_latency_ms"], 10)
        self.assertIsNone(row["client_generation_ms"])
        self.assertNotIn("private", json.dumps(row))

    def test_schema(self):
        row = simulate([End()], 0, 1)
        for change in ({"extra": 1}, {"schema_version": "0.1.0"}, {"source": "unknown"},
                       {"client_latency_ms": float("nan")}, {"tpot_ms": 2}, {"error": "x"},
                       {"ttft_ms": 10}, {"run_id": ""}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_extended(row | change)
        del row["source"]
        with self.assertRaises(ValueError):
            validate_extended(row)

    def test_archive(self):
        with TemporaryDirectory(dir=ROOT) as folder:
            path = Path(folder) / "nested/results.jsonl"
            rows = [run(CONFIG, Simulated(events), "private", path, clock(0, 1))
                    for events in ([End()], [])]
            with self.assertRaises(ValueError):
                append_result(path, {})
            self.assertEqual([json.loads(line) for line in path.read_text().splitlines()], rows)
            self.assertEqual([r["status"] for r in rows], ["completed", "failed"])
            self.assertTrue(path.read_bytes().endswith(b"\n"))


class RemediationTests(unittest.TestCase):
    def test_batched_delivery_unknown_alignment(self):
        row = simulate([Delta("one two three"), Delta(" four"), End(generated_tokens=7)],
                       0, 2, 10, 11)
        self.assertEqual(row["generated_tokens"], 7)
        self.assertEqual(row["client_generation_ms"], 8)
        self.assertEqual(row["token_alignment"], "unknown")
        self.assertEqual(row["client_rate_quality"], "unavailable")
        for key in ("ttft_ms", "tpot_ms", "client_generation_tokens_per_sec"):
            self.assertIsNone(row[key])
            self.assertFalse(row["metric_available"][key])

    def test_usage_without_content(self):
        row = simulate([End(generated_tokens=3, generation_ns=100_000_000)], 0, 1)
        self.assertEqual(row["status"], "completed")
        self.assertFalse(row["benchmark_eligible"])
        self.assertIn("usage_without_content", row["eligibility_reasons"])
        self.assertEqual(row["engine_generation_tokens_per_sec"], 30)
        self.assertFalse(row["metric_available"]["first_visible_content_ms"])

    def test_visible_with_zero_usage(self):
        row = simulate([Delta("x"), End(2, 0, 100_000_000, 1)], 0, 1, 2)
        self.assertIn("content_without_usage_count", row["eligibility_reasons"])
        self.assertFalse(row["benchmark_eligible"])
        self.assertIsNone(row["engine_generation_tokens_per_sec"])
        self.assertEqual(row["engine_prompt_tokens_per_sec"], 20)

    def test_partial_usage(self):
        row = simulate([Delta("x"), End(2, prompt_eval_ns=100_000_000)], 0, 1, 2)
        self.assertIn("missing_output_usage", row["eligibility_reasons"])
        self.assertEqual(row["token_count_source"],
                         {"prompt_tokens": "simulated_end", "generated_tokens": None})
        self.assertTrue(row["metric_available"]["engine_prompt_tokens_per_sec"])
        self.assertTrue(row["metric_available"]["first_visible_content_ms"])

    def test_incomplete(self):
        row = simulate([Delta("x")], 0, 1, 2)
        self.assertIn("incomplete_stream", row["eligibility_reasons"])
        self.assertEqual(row["timing_quality"], "partial")
        self.assertFalse(row["benchmark_eligible"])

    def test_quality_consistency(self):
        row = simulate([Delta("x"), End(generated_tokens=2)], 0, 1, 2)
        for key, value in (
            ("timing_quality", "exact"), ("timing_boundaries", {}),
            ("token_count_source", {}), ("token_alignment", "verified"),
            ("client_rate_quality", "approximate"), ("metric_available", {}),
            ("benchmark_eligible", True), ("eligibility_reasons", []),
            ("timestamp_utc", "2026-01-01"), ("prompt_sha256", "bad"),
            ("client_generation_ms", None), ("observed_context_capacity", 4096),
            ("client_generation_tokens_per_sec", 1),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_extended(row | {key: value})

    def test_eligibility_contract_offline(self):
        from aop.schemas import metrics
        row = simulate([Delta("x"), End(generated_tokens=2)], 0, 1, 2)
        self.assertIn("simulated", row["eligibility_reasons"])
        self.assertFalse(row["benchmark_eligible"])
        # Schema fixture only. No live adapter or network activity.
        row.update(source="live", client_clock="monotonic_ns", warm_up=False)
        row.update(metrics(row))
        validate_extended(row)
        self.assertTrue(row["benchmark_eligible"])
        self.assertFalse(row["metric_available"]["engine_generation_tokens_per_sec"])
        for change in (dict(warm_up=True), dict(generated_tokens=0),
                       dict(generated_tokens=None), dict(client_clock="injected_ns")):
            self.assertFalse(metrics(row | change)["benchmark_eligible"])

    def test_prompt_fingerprint_and_metadata(self):
        config = Config("e", "r", "sim", "m", scenario_id="s", prompt_id="p",
                        requested_context_capacity=4096, requested_max_output_tokens=128,
                        requested_temperature=0, requested_top_p=1, requested_seed=42,
                        requested_top_k=5, requested_concurrency=1, trial_iteration=1,
                        requested_cache_state="unknown", warm_up=False)
        for prompt in ("privaté", "privaté", "privaté\n"):
            row = measure(config, Simulated([Delta("redacted"), End()]), prompt, clock(0, 1, 2))
            self.assertEqual(row["prompt_sha256"], hashlib.sha256(prompt.encode()).hexdigest())
            self.assertEqual(row["requested_context_capacity"], 4096)
            self.assertIsNone(row["observed_context_capacity"])
            self.assertIsNone(row["observed_cache_state"])
            self.assertNotIn(prompt, json.dumps(row, ensure_ascii=False))
            self.assertNotIn("redacted", json.dumps(row))

    def test_invalid_configuration(self):
        for key, value in (
            ("scenario_id", " "), ("prompt_id", 1), ("requested_context_capacity", 0),
            ("requested_max_output_tokens", -1), ("requested_temperature", float("nan")),
            ("requested_top_p", 1.1), ("requested_top_k", -1), ("requested_seed", True),
            ("requested_concurrency", False), ("trial_iteration", 0),
            ("requested_cache_state", "hot"), ("warm_up", 1),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                measure(Config("e", "r", "s", "m", **{key: value}), Simulated([]), "x")

    def test_clock_regression_between_deliveries(self):
        with self.assertRaises(ValueError):
            simulate([Delta("a"), Delta("b"), Delta("c"), End()], 0, 3, 2, 4, 5)

    def test_legacy_is_separate(self):
        legacy = map_legacy(json.loads(FIXTURE.read_text()))
        self.assertEqual(len(legacy), 21)
        with self.assertRaises(ValueError):
            validate_extended(legacy)
