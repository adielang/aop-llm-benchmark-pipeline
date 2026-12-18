import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from aop import ollama, omlx
from aop.__main__ import main
from aop.resources import snapshot, swap_bytes, verify_mlx
from aop.runner import Config, Delta, End
from aop.scenario import comparable, execute, trials, validate_scenario
from aop.schemas import metrics, validate_extended
from tests.test_omlx import Response, MODELS

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "scenarios/serial-1024.json"
SPEC = json.loads(PLAN.read_bytes())
SSE = (ROOT / "tests/fixtures/omlx.sse").read_bytes()


class Stub:
    source = "live"

    def discover(self, config):
        return replace(config, engine_version="1.2.3", engine_version_source="ollama:/api/version",
                       model_fingerprint="a" * 64, fingerprint_source="ollama:/api/tags.digest",
                       artifact_size_bytes=100)

    def stream(self, config, prompt):
        yield Delta("test")
        yield End(prompt_tokens=1024, generated_tokens=64, done_reason="stop")


def probe(adapter, config):
    return dict(timestamp_utc="2026-01-01T00:00:00+00:00", resident=True,
                swap_used_bytes=0, loaded_model_memory_bytes=99, context_capacity=4096)


class ScenarioTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.archive = self.root / "results.jsonl"
        for name in ("config.json", "tokenizer.json", "model.safetensors"):
            (self.root / name).write_bytes(b"{}")

    @patch("socket.socket.connect", side_effect=AssertionError)
    def test_plan(self, connect):
        self.assertEqual(main(["scenario", str(PLAN)]), 0)
        connect.assert_not_called()
        self.assertEqual(list(trials(SPEC)), [
            ("cold", False, 1), ("cold", False, 2), ("cold", False, 3),
            ("warm", True, 1), ("warm", False, 1), ("warm", False, 2), ("warm", False, 3)])
        for change in (dict(seed=True), dict(top_p=0), dict(temperature=float("nan")),
                       dict(concurrency=2), dict(context_capacity=1024), dict(cache_plan=["warm"]*2),
                       dict(repetitions=0), dict(engines={}), dict(api_key="forbidden")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_scenario(SPEC | change)

    def test_manifest(self):
        identity = verify_mlx(self.root)
        self.assertEqual(identity["artifact_size_bytes"], 6)
        (self.root / ".cache").mkdir()
        (self.root / ".cache/download.metadata").write_text("changed")
        (self.root / "README.md").write_text("changed")
        self.assertEqual(verify_mlx(self.root), identity)
        (self.root / "model.safetensors").write_bytes(b"[]")
        with self.assertRaises(ValueError):
            verify_mlx(self.root, identity["model_fingerprint"])
        (self.root / "model.safetensors.index.json").write_text('{"weight_map":{"a":"missing"}}')
        with self.assertRaises(ValueError):
            verify_mlx(self.root)

    def test_serial(self):
        resets = []
        calls = []

        def observe(adapter, config):
            calls.append(config.run_id)
            if len(calls) == 1:
                return probe(adapter, config) | dict(resident=False, loaded_model_memory_bytes=None,
                                                      context_capacity=None)
            return probe(adapter, config)
        rows = list(execute(SPEC, "ollama", Stub(), self.archive, prepare_cold=resets.append,
                            probe=observe))
        self.assertEqual(resets, [1, 2, 3])
        self.assertEqual(calls, [r["run_id"] for r in rows for _ in range(2)])
        self.assertEqual([json.loads(line) for line in self.archive.read_text().splitlines()], rows)
        self.assertEqual(len({r["run_id"] for r in rows}), 7)
        self.assertTrue(rows[0]["comparative_eligible"])
        self.assertFalse(rows[1]["comparative_eligible"])
        self.assertIn("conflicting_cache_evidence",
                      metrics(rows[0] | dict(prompt_eval_cached_count=1025))["comparative_reasons"])
        self.assertFalse(rows[3]["comparative_eligible"])
        self.assertEqual(rows[4]["primer_run_id"], rows[3]["run_id"])
        self.assertTrue(rows[4]["comparative_eligible"])
        self.assertFalse(comparable(rows[4:]))
        for change in (dict(prompt_tokens=1000), dict(generated_tokens=129),
                       dict(trial_iteration=4), dict(primer_run_id=None),
                       dict(model_fingerprint=None), dict(requested_seed=None)):
            row = rows[4] | change
            self.assertFalse(metrics(row)["comparative_eligible"])
            with self.assertRaises(ValueError):
                validate_extended(row)
        with self.assertRaises(ValueError):
            validate_extended(rows[0] | dict(observed_cache_state="warm"))

    def test_missing_evidence(self):
        def unknown(adapter, config):
            return probe(adapter, config) | dict(resident=None, context_capacity=None,
                                                 loaded_model_memory_bytes=None)
        rows = list(execute(SPEC | dict(cache_plan=["warm"], repetitions=1), "ollama",
                            Stub(), self.archive, probe=unknown))
        self.assertIsNone(rows[1]["observed_cache_state"])
        self.assertIn("unverified_cache_condition", rows[1]["comparative_reasons"])

    def test_bad_pin_prevents_discovery(self):
        with patch.object(omlx.OMLX, "discover") as discover, self.assertRaises(ValueError):
            list(execute(SPEC, "omlx", omlx.OMLX("fixture-credential"), self.archive,
                         directory=self.root, expected="0" * 64))
        discover.assert_not_called()
        self.assertFalse(self.archive.exists())

    def test_failed_primer(self):
        adapter = Stub()
        with patch.object(adapter, "stream", side_effect=[TimeoutError(), adapter.stream(None, "")]):
            rows = list(execute(SPEC | dict(cache_plan=["warm"], repetitions=1), "ollama",
                                adapter, self.archive, probe=probe))
        self.assertEqual(rows[0]["status"], "failed")
        self.assertIn("missing_primer", rows[1]["comparative_reasons"])

    @patch("aop.omlx.HTTPConnection")
    def test_omlx(self, conn):
        conn.return_value.getresponse.side_effect = [Response(MODELS)] + [
            response for _ in range(2) for response in (Response(b"{}"), Response(SSE), Response(b"{}"))]
        rows = list(execute(SPEC | dict(cache_plan=["warm"], repetitions=1), "omlx",
                            omlx.OMLX("fixture-credential"), self.archive,
                            version="0.8.5", directory=self.root))
        row = rows[-1]
        self.assertEqual(row["native_telemetry"]["metrics.device.unknown_counter"], 42)
        self.assertEqual(row["prompt_tokens"], 17)
        self.assertEqual(row["generated_tokens"], 3)
        self.assertEqual(row["model_fingerprint"], verify_mlx(self.root)["model_fingerprint"])
        self.assertEqual(row["prompt_eval_cached_count"], 8)
        for k in ("observed_cache_state", "loaded_model_memory_bytes", "peak_inference_memory_bytes",
                  "generation_ns"):
            self.assertIsNone(row[k])
        self.assertIn("unsupported_settings", row["comparative_reasons"])
        self.assertIn("prompt_target_mismatch", row["comparative_reasons"])
        self.assertNotIn("fixture-credential", self.archive.read_text())

    @patch("aop.resources.sys.platform", "darwin")
    @patch("aop.resources.subprocess.check_output", return_value="used = 1.50M free = 3M")
    def test_resources(self, command):
        self.assertEqual(swap_bytes(), 1572864)
        adapter = ollama.Ollama()
        config = Config("x", "y", "ollama", ollama.MODEL, model_fingerprint="b"*64)
        model = dict(digest="sha256:" + "b"*64, size=42, context_length=4096)
        with patch.object(adapter, "_metadata", side_effect=[
                {"models": []}, {"models": [model]}, TimeoutError()]):
            self.assertIs(snapshot(adapter, config)["resident"], False)
            self.assertEqual(snapshot(adapter, config)["loaded_model_memory_bytes"], 42)
            self.assertIsNone(snapshot(adapter, config)["resident"])
