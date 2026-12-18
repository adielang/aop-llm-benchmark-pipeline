"""Exercise the template's Code nodes offline with n8n item stubs."""
import json
import subprocess
import unittest

from tests.test_analytics import ARCHIVE, WORKFLOW, a


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        nodes = json.loads(WORKFLOW.read_text())["nodes"]
        cls.code = {n["name"]: n["parameters"]["jsCode"] for n in nodes
                    if n["type"].endswith(".code")}
        cls.row = a.ingest(ARCHIVE.read_bytes().splitlines())[1]

    def execute(self, rows, node="Check duplicate", incoming=None):
        script = """
        const {code, rows, node, incoming} = JSON.parse(require('fs').readFileSync(0));
        const functions = Object.fromEntries(Object.entries(code).map(
          ([name,body]) => [name, new Function('$input', '$', body)]));
        const items = data => ({all: () => data.map(json => ({json}))});
        try {
          const normalized = functions['Validate and normalize'](items(incoming));
          const lookup = name => {
            if (name !== 'Validate and normalize') throw Error(name);
            return {first: () => normalized[0]};
          };
          const run = name => functions[name](items(rows), lookup)[0].json;
          const result = run(node);
          console.log(JSON.stringify(result.duplicate ? run('Skip duplicate') : result));
        } catch (error) { console.log(JSON.stringify(error.message)); }
        """
        data = dict(code=self.code, rows=rows, node=node,
                    incoming=[self.row] if incoming is None else incoming)
        return json.loads(subprocess.run(["node", "-e", script], input=json.dumps(data),
                                         text=True, capture_output=True, check=True).stdout)

    def test_equivalent(self):
        stored = {k: v for k, v in self.row.items() if v is not None}
        self.assertEqual(self.execute([dict(stored, row_number=2)]),
                         dict(run_id=self.row["run_id"], pipeline_status="skipped",
                              reason="DUPLICATE_RUN_ID"))

    def test_conflict(self):
        for key, value in [("model", "other"), ("formal_cross_engine_eligible", 0)]:
            self.assertEqual(self.execute([self.row | {key: value}]),
                             "CONFLICTING_RUN_ID: " + key)

    def test_multiple(self):
        self.assertEqual(self.execute([self.row, dict(self.row, model="other")]),
                         "MULTIPLE_EXISTING_RUN_ID")

    def test_new_and_input_count(self):
        self.assertEqual(self.execute([{}]), {"duplicate": False})
        self.assertEqual(self.execute([dict(self.row, run_id="other")]), {"duplicate": False})
        self.assertEqual(self.execute([], incoming=[self.row]*2), "EXPECTED_ONE_ROW")

    def test_readback(self):
        for rows, expected in [([], "WRITE_COUNT_MISMATCH"),
                               ([self.row]*2, "WRITE_COUNT_MISMATCH"),
                               ([dict(self.row, model="other")], "WRITE_MISMATCH: model"),
                               ([self.row], dict(run_id=self.row["run_id"], pipeline_status="verified"))]:
            self.assertEqual(self.execute(rows, "Verify all cells"), expected)
