import json
import unittest
from dataclasses import replace
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from aop.omlx import MODEL, OMLX
from aop.resources import snapshot, verify_mlx
from aop.runner import measure
from aop.scenario import comparable, execute, trials
from aop.schemas import EXTENDED_0_4_1, metrics, observations, validate_extended
from tests.test_omlx import CONFIG, DONE, FINISH, KEY, TEXT, Response, chunk
from tests.test_scenario import ROOT, SPEC


def response(**body):
    return Response(json.dumps(body).encode())


def stream(**usage):
    return Response(TEXT + FINISH + chunk(usage=dict(prompt_tokens=1022, completion_tokens=64,
                                                     **usage)) + DONE)


class EnhancementTests(unittest.TestCase):
    def setUp(self):
        mock = patch("aop.omlx.HTTPConnection")
        self.conn = mock.start().return_value
        self.addCleanup(mock.stop)
        self.adapter = OMLX(KEY)

    def test_server_boundaries(self):
        self.conn.getresponse.return_value = stream(
            time_to_first_token=0.11, time_to_first_visible_token=0.13,
            model_load_duration=1.23, total_time=0.41, prompt_eval_duration=0.11,
            generation_duration=0.30, prompt_tokens_per_second=200.3,
            generation_tokens_per_second=210, generation_time=99,
            prompt_tokens_details={"cached_tokens": 0})
        row = measure(replace(CONFIG, requested_seed=0, requested_top_k=0), self.adapter, "x")
        self.assertEqual(row["normalized_usage"], dict(
            model_ttft_ms=110, visible_ttft_ms=130, model_load_ms=1230, total_ms=410,
            prompt_eval_ms=110, generation_ms=300, prompt_tokens_per_sec=200.3,
            generation_tokens_per_sec=210))
        self.assertEqual(row["native_telemetry"]["usage.generation_time"], 99)
        self.assertEqual(row["native_telemetry"]["usage.total_time"], 0.41)
        self.assertEqual(row["prompt_eval_cached_count"], 0)
        payload = json.loads(self.conn.request.call_args.args[2])
        for key in ("seed", "top_k"):
            self.assertEqual(payload[key], 0)
            self.assertIsNone(row["observed_" + key])
        self.assertIsNone(row["ttft_ms"])
        for edit in (dict(normalized_usage={}), dict(usage_boundaries={}),
                     dict(prompt_eval_cached_count=1), dict(observed_seed=0)):
            with self.assertRaises(ValueError):
                validate_extended(row | edit)

    def test_unknown_version(self):
        self.conn.getresponse.return_value = stream(total_time=2)
        row = measure(replace(CONFIG, engine_version=None), self.adapter, "x")
        self.assertEqual(row["normalized_usage"], {})
        self.assertEqual(row["native_telemetry"]["usage.total_time"], 2)

    def test_bad_telemetry(self):
        for usage in (dict(time_to_first_visible_token=-1), dict(model_load_duration=1e308),
                      dict(prompt_tokens_details={"cached_tokens": 1023})):
            self.conn.getresponse.return_value = stream(**usage)
            self.assertEqual(measure(CONFIG, self.adapter, "x")["status"], "failed")

    @patch("aop.resources.swap_bytes", return_value=0)
    def test_uncertain_status(self, swap):
        item = dict(id=MODEL, loaded=True, is_loading=False)
        for entries in ([], [item, item], [item | dict(loaded=1)], [item | dict(is_loading=True)],
                        [item | dict(id="other")]):
            self.conn.getresponse.return_value = response(models=entries)
            self.assertIsNone(snapshot(self.adapter, CONFIG)["resident"])
        self.conn.getresponse.return_value = Response(b"", status=403)
        self.assertIsNone(snapshot(self.adapter, CONFIG)["resident"])

    @patch("aop.resources.swap_bytes", return_value=0)
    def test_diagnostic_only(self, swap):
        item = dict(id=MODEL, max_context_window=4096, is_loading=False, estimated_size=123)
        self.conn.getresponse.side_effect = [
            response(data=[dict(id=MODEL, max_model_len=4096)]),
            response(models=[item | dict(loaded=False)]),
            stream(prompt_tokens_details={"cached_tokens": 12}),
            response(models=[item | dict(loaded=True)])]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("config.json", "tokenizer.json", "model.safetensors"):
                (root / name).write_bytes(b"{}")
            pin = verify_mlx(root)["model_fingerprint"]
            plan = SPEC | dict(target_prompt_tokens=1022, cache_plan=["cold"], repetitions=1)
            row, = execute(plan, "omlx", self.adapter, root / "rows", version="0.8.5",
                           directory=root, expected=pin, prepare_cold=lambda _: None)
        self.assertEqual([c.args[:2] for c in self.conn.request.call_args_list], [
            ("GET", "/v1/models"), ("GET", "/v1/models/status"),
            ("POST", "/v1/chat/completions"), ("GET", "/v1/models/status")])
        self.assertEqual(row["reported_context_capacity"], 4096)
        self.assertEqual(row["resources_before"]["context_capacity"], 4096)
        self.assertEqual(row["observed_model_residency"], "cold")
        self.assertEqual(row["prompt_eval_cached_count"], 12)
        for field in ("prompt_kv_cache_state", "observed_context_capacity", "loaded_model_memory_bytes"):
            self.assertIsNone(row[field])
        self.assertTrue(row["local_manifest_pin_matched"])
        self.assertFalse(row["active_model_verified"] or any(row["metric_eligible"].values()))
        self.assertIn("unverified_context", row["comparative_reasons"])
        self.assertFalse(comparable([row]))
        old = {k: row[k] for k in EXTENDED_0_4_1}
        old.update(schema_version="0.4.1", prompt_eval_cached_count=None)
        for phase in ("resources_before", "resources_after"):
            old[phase] = old[phase] | dict(resident=None, context_capacity=None)
        old.update(observations(old))
        old.update(metrics(old))
        validate_extended(old)
        self.assertEqual(old["unsupported_settings"], ["context_capacity", "top_k", "seed"])

    def test_serial_plan(self):
        plan = json.loads((ROOT / "scenarios/serial-1022.json").read_bytes())
        self.assertEqual(plan, SPEC | dict(scenario_id="serial-1022-v1", target_prompt_tokens=1022))
        self.assertEqual(len(list(trials(plan))), 7)
