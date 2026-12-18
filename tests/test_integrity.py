import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from aop import omlx
from aop.resources import verify_mlx
from aop.scenario import eligible_measurements, execute, validate_scenario
from aop.schemas import EXTENDED_0_4_0, metrics, observations, validate_extended
from tests.test_scenario import ROOT, SPEC, SSE, MODELS, Response, Stub, probe


def derived(row, **changes):
    result = row | changes
    result.update(observations(result))
    result.update(metrics(result))
    validate_extended(result)
    return result


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.archive = self.root / "test.jsonl"
        self.plan = SPEC | dict(cache_plan=["warm"], repetitions=1)
        self.primer, self.row = execute(self.plan, "ollama", Stub(), self.archive, probe=probe)

    def test_swap_exclusions_archived(self):
        for phase in ("before", "after"):
            for value, reason in ((None, "missing"), (1, "nonzero")):
                samples = [probe(None, None) for _ in range(4)]
                samples[2 if phase == "before" else 3]["swap_used_bytes"] = value
                list(execute(self.plan, "ollama", Stub(), self.archive, probe=lambda *_: samples.pop(0)))
                row = json.loads(self.archive.read_text().splitlines()[-1])
                self.assertIn(f"{reason}_swap_{phase}", row["eligibility_reasons"])
                self.assertFalse(row["benchmark_eligible"] or row["comparative_eligible"])
                self.assertFalse(any(row["metric_eligible"].values()))

    def test_primer_archive(self):
        p, r = self.primer, self.row
        self.assertEqual(eligible_measurements([p, r]), [r])
        for records in ([r], [r, p], [p, p, r], [p, derived(r, primer_run_id="other")]):
            self.assertFalse(eligible_measurements(records))
        for change in (dict(experiment_id="other"), dict(model="other"), dict(prompt_id="other"),
                       dict(prompt_sha256="b"*64), dict(model_fingerprint="b"*64),
                       dict(timestamp_utc=r["timestamp_utc"]), dict(warm_up=False),
                       dict(done_reason=None), dict(engine="omlx", fingerprint_source=None,
                            engine_version_source=None, source="simulated",
                            resources_before=dict(p["resources_before"], resident=None,
                                                  loaded_model_memory_bytes=None, context_capacity=None),
                            resources_after=dict(p["resources_after"], resident=None,
                                                 loaded_model_memory_bytes=None, context_capacity=None))):
            with self.subTest(change=change):
                self.assertFalse(eligible_measurements([derived(p, **change), r]))

    def test_failed_referenced_primer(self):
        adapter = Stub()
        with patch.object(adapter, "stream", side_effect=[TimeoutError(), adapter.stream(None, "")]):
            p, r = execute(self.plan, "ollama", adapter, self.archive, probe=probe)
        self.assertFalse(eligible_measurements([p, derived(r, primer_run_id=p["run_id"])]))

    def test_residency_does_not_imply_reuse(self):
        self.assertEqual(self.row["observed_model_residency"], "warm")
        for field in ("observed_cache_state", "prompt_kv_cache_state", "prompt_eval_cached_count"):
            self.assertIsNone(self.row[field])
        with self.assertRaises(ValueError):
            validate_extended(self.row | dict(prompt_kv_cache_state="warm"))
        before = dict(self.row["resources_before"], resident=False, context_capacity=None,
                      loaded_model_memory_bytes=None)
        cold = derived(self.row, resources_before=before, requested_cache_state="cold",
                       primer_run_id=None, prompt_eval_cached_count=10)
        self.assertEqual(cold["observed_model_residency"], "cold")
        self.assertIsNone(cold["prompt_kv_cache_state"])
        self.assertNotIn("conflicting_cache_evidence", cold["comparative_reasons"])

    def test_output_and_metric_gates(self):
        for minimum in (0, True, 129):
            with self.assertRaises(ValueError):
                validate_scenario(self.plan | dict(min_output_tokens=minimum))
        short = derived(self.row, generated_tokens=63)
        self.assertIn("insufficient_output_tokens", short["eligibility_reasons"])
        self.assertTrue(short["metric_available"]["client_latency_ms"])
        self.assertFalse(short["metric_eligible"]["client_latency_ms"])
        self.assertTrue(self.row["benchmark_eligible"])
        self.assertTrue(self.row["metric_available"]["client_generation_ms"])
        self.assertFalse(self.row["metric_eligible"]["client_generation_ms"])
        self.assertFalse(eligible_measurements([self.primer, self.row], "ttft_ms"))
        _, row = execute(self.plan | dict(min_output_tokens=65), "ollama", Stub(),
                         self.archive, probe=probe)
        self.assertFalse(row["benchmark_eligible"])
        self.assertEqual(json.loads(self.archive.read_text().splitlines()[-1]), row)

    @patch("aop.omlx.HTTPConnection")
    def test_local_pin_and_request_options_are_insufficient(self, conn):
        for name in ("config.json", "tokenizer.json", "model.safetensors"):
            (self.root / name).write_bytes(b"{}")
        pin = verify_mlx(self.root)["model_fingerprint"]
        conn.return_value.getresponse.side_effect = [Response(MODELS)] + [
            response for _ in range(2) for response in (Response(b"{}"), Response(SSE), Response(b"{}"))]
        _, row = execute(self.plan, "omlx", omlx.OMLX("fixture-credential"), self.archive,
                         directory=self.root, expected=pin, version="0.8.5")
        self.assertTrue(row["local_manifest_pin_matched"])
        self.assertFalse(row["active_model_verified"])
        self.assertIn("unverified_active_model", row["comparative_reasons"])
        self.assertEqual(row["unsupported_settings"], ["context_capacity"])
        for key in ("temperature", "top_p", "max_output_tokens"):
            self.assertIsNone(row["observed_" + key])
        for change in (dict(active_model_verified=True), dict(unsupported_settings=[])):
            with self.assertRaises(ValueError):
                validate_extended(row | change)

    def test_historical_row_is_readable_only(self):
        old = derived({k: self.row[k] for k in EXTENDED_0_4_0}, schema_version="0.4.0")
        self.assertFalse(eligible_measurements([old]))

    def test_review_inventory(self):
        entries = set((ROOT / "docs/review-files.txt").read_text().splitlines())
        for folder in ("scenarios", "workflows", "aop", "tests"):
            required = {str(p.relative_to(ROOT)) for p in (ROOT / folder).rglob("*")
                        if p.is_file() and "__pycache__" not in p.parts and not p.name.startswith(".")}
            self.assertTrue(required)
            self.assertFalse(required - entries)
        self.assertTrue(all((ROOT / entry).is_file() for entry in entries))
