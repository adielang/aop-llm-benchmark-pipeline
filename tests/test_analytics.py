import json
import subprocess
import sys
import unittest
from pathlib import Path

from aop import analytics as a, schemas as s
from aop.legacy import map_legacy

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "tests/fixtures/analytics.ndjson"
PRIMER, RUN, MLX, SHORT, DIAG = map(json.loads, ARCHIVE.read_text().splitlines())
LEGACY = json.loads((ROOT / "examples/benchmark-test-payload.json").read_text())
WORKFLOW = ROOT / "workflows/aop-benchmark-data-pipeline-v0.2.0.template.json"


def ingest(*rows):
    return a.ingest(map(json.dumps, rows))


class AnalyticsTests(unittest.TestCase):
    def test_classes(self):
        rows = a.ingest(ARCHIVE.read_bytes().splitlines())
        self.assertEqual([r["measurement_class"] for r in rows],
                         ["warm_up", "eligible", "excluded", "excluded", "diagnostic"])
        self.assertTrue(rows[1]["comparative_eligible"])
        self.assertIn("insufficient_output_tokens", json.loads(rows[3]["analytics_exclusions"]))
        for row in rows:
            self.assertIs(row["formal_cross_engine_eligible"], False)
            self.assertEqual(tuple(row), a.COLUMNS)

    def test_archive_evidence(self):
        for rows in [(RUN,), (RUN, PRIMER), (PRIMER | {"experiment_id": "other"}, RUN)]:
            row = next(r for r in ingest(*rows) if r["run_id"] == RUN["run_id"])
            self.assertTrue(row["benchmark_eligible"])
            self.assertEqual(row["measurement_class"], "excluded")
            self.assertIn("invalid_archive_primer", row["analytics_exclusions"])

    def test_nulls_and_provenance(self):
        row, = ingest(MLX)
        self.assertIsNone(row["generated_tokens"])
        self.assertIsNone(row["observed_context_capacity"])
        self.assertEqual(row["requested_context_capacity"], 4096)
        self.assertEqual(row["reported_context_capacity"], 4096)
        self.assertEqual(json.loads(row["resources_before"])["swap_used_bytes"], 0)
        self.assertEqual(row["before_swap_used_bytes"], 0)
        self.assertEqual(row["fingerprint_source"], s.MLX_SOURCE)
        self.assertIsNone(row["prompt_kv_cache_state"])

    def test_native_units_and_order(self):
        raw = {"usage.total_time": 0.25, "usage.prompt_tokens": 0}
        data = MLX | dict(native_telemetry=raw, prompt_tokens=0)
        data.update(s.metrics(data))
        row, = ingest(data)
        self.assertEqual(json.loads(row["normalized_usage"]), {"total_ms": 250})
        self.assertEqual(json.loads(row["native_telemetry"]), raw)
        self.assertEqual(row["omlx_total_ms"], 250)
        self.assertIsNone(row["total_duration_ns"])
        self.assertEqual(ingest(data), ingest(dict(reversed(list(data.items()))) |
                                               dict(native_telemetry=dict(reversed(list(raw.items()))))))

    def test_historical_contracts(self):
        for schema, version, source in [(s.EXTENDED_0_2_1, "0.2.1", RUN),
                                        (s.EXTENDED_0_3_0, "0.3.0", RUN),
                                        (s.EXTENDED_0_3_1, "0.3.1", MLX),
                                        (s.EXTENDED_0_4_0, "0.4.0", RUN)]:
            data = {k: source[k] for k in schema}
            data.update(schema_version=version, observed_context_capacity=None)
            if version == "0.3.1":
                data["fingerprint_source"] = "operator:sha256"
            if version == "0.4.0":
                data.update(s.observations(data))
            data.update(s.metrics(data))
            row, = ingest(data)
            self.assertEqual(row["measurement_class"], "excluded")
            self.assertEqual(row["schema_version"], version)

    def test_legacy(self):
        expected = map_legacy(LEGACY)
        for data in (LEGACY, expected):
            row, = ingest(data)
            self.assertEqual({k: row[k] for k in expected}, expected)
            self.assertEqual(row["measurement_class"], "diagnostic")
            self.assertIsNone(row["total_duration_ns"])

    def test_duplicate_ids(self):
        with self.assertRaisesRegex(ValueError, "line 2: duplicate run_id"):
            ingest(LEGACY, RUN | dict(run_id=LEGACY["run_id"]))

    def test_invalid_payloads(self):
        for value in ("{", "null", "[]", "", b"\xff", '{"a":0,"a":1}',
                      json.dumps(RUN | dict(schema_version="0.4.2")),
                      json.dumps(MLX | dict(benchmark_eligible=True)),
                      json.dumps(RUN | dict(client_latency_ms=float("nan"))),
                      json.dumps(LEGACY | dict(extra=True))):
            with self.subTest(value=str(value)[:10]), self.assertRaisesRegex(ValueError, "line 2"):
                a.ingest([json.dumps(RUN), value])

    def test_cli(self):
        result = subprocess.run([sys.executable, "-m", "aop.analytics", str(ARCHIVE)],
                                cwd=ROOT, capture_output=True, check=True)
        self.assertEqual(list(map(json.loads, result.stdout.splitlines())),
                         a.ingest(ARCHIVE.read_bytes().splitlines()))

    def test_append_export(self):
        flow = json.loads(WORKFLOW.read_text())
        node, = (n for n in flow["nodes"] if n["name"] == "Append row")
        self.assertEqual(node["type"], "n8n-nodes-base.googleSheets")
        self.assertEqual(node["typeVersion"], 4.7)
        params = node["parameters"]
        self.assertEqual(params["operation"], "append")
        self.assertEqual(params["columns"]["mappingMode"], "autoMapInputData")
        self.assertEqual(params["options"], {"cellFormat": "RAW", "handlingExtraData": "error"})
        self.assertNotIn("useAppend", params)

    def test_template_contract(self):
        flow = json.loads(WORKFLOW.read_text())
        self.assertFalse(flow["active"])
        self.assertFalse(flow.get("pinData"))
        nodes = {n["name"]: n for n in flow["nodes"]}
        code = nodes["Validate and normalize"]["parameters"]["jsCode"]
        header = (ROOT / "docs/analytics-v0.2.0.tsv").read_text().strip().split("\t")
        self.assertEqual(header, list(a.COLUMNS))
        self.assertIn(json.dumps(a.COLUMNS), code)
        self.assertIn(json.dumps(a.VERSIONS), code)
        self.assertEqual([[edge["node"] for edge in branch]
                          for branch in flow["connections"]["Duplicate?"]["main"]],
                         [["Skip duplicate"], ["Restore row"]])
        for node in nodes.values():
            self.assertNotIn("credentials", node)
            if node["type"].endswith("googleSheets"):
                self.assertEqual(node["parameters"]["documentId"]["value"], "YOUR_SANDBOX_SPREADSHEET_ID")
                self.assertEqual(node["onError"], "stopWorkflow")
                self.assertEqual(node["parameters"]["sheetName"]["value"], "analytics_v0_2_0")
        self.assertIn("matches.length !== 1", nodes["Verify all cells"]["parameters"]["jsCode"])
