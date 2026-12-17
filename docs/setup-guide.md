# Sandbox setup

The reference environment ran n8n 3.6.5 locally in Docker on a Mac mini M4 with 16 GB RAM and macOS 27.3. All three Google Sheets nodes used version 4.7. Compatibility with other versions has not been verified.

## Prepare Google Sheets

1. In your own Google Cloud project, enable the Google Sheets API and Google Drive API. The reference environment used both. Create a service account or reuse an existing sandbox account. Create a key only if you need a new n8n credential.
2. Create a separate sandbox spreadsheet. Name the worksheet `benchmark_runs` and share the spreadsheet with the service account email as **Editor**.
3. Paste the tab-separated header line below into A1. Confirm that the headers span A1 through U1 and leave the rows below empty. Keep numeric columns in automatic or numeric format.

```text
run_id	batch_id	benchmark_type	timestamp_utc	model	context_window	prompt_tokens	generated_tokens	total_duration_ms	load_duration_ms	prompt_eval_duration_ms	eval_duration_ms	prompt_tokens_per_sec	generation_tokens_per_sec	model_size_gb	gpu_allocation_pct	swap_before_mb	swap_after_mb	status	done_reason	schema_version
```

## Configure a local copy

1. In n8n, reuse the intended credential or create a Google service account credential using your service account email and private key. Keep the key file outside the repository. Never paste secrets into workflow nodes or the example payload.
2. Create a workflow and use **Import from File** to load the [sanitized template](../workflows/aop-benchmark-data-pipeline-v0.1.0.template.json). Keep the imported copy inactive for manual testing.
3. n8n may automatically select an existing local credential after import, even though the template contains no credential references. Before running, check the selected account in **Check Existing Run**, **Append Benchmark** and **Verify Write**. Correct any unintended selections.
4. In all three nodes, set the document by ID, replacing `YOUR_SANDBOX_SPREADSHEET_ID` with your spreadsheet ID in each node. Use the document ID between `/d/` and `/edit` in the spreadsheet address. Keep the worksheet set by name to `benchmark_runs`.
5. Confirm both lookups filter on `run_id` and have **Always Output Data** enabled. Check that the append operation maps input fields automatically to the 21 headers. Save the local copy. Keep configured exports out of version control.

## Check the import

To reproduce the [four runtime checks](test-report.md), run one execution at a time. The workflow reads **Benchmark Test Data** directly. Editing the [example file](../examples/benchmark-test-payload.json) alone has no effect.

1. Confirm the destination is your empty sandbox. Select **Execute workflow** once. Inspect **Assert Write Integrity** for `verified`, `write_verified: true` and `fields_verified: 21`. Confirm exactly one data row for `TEST-AOP-002`.
2. After completion, repeat unchanged. Expect `DUPLICATE_RUN_ID` and no additional row.
3. In the imported copy, set `run_id` to `TEST-AOP-003` and `context_capacity` to `-1`. Execute once and expect `BENCHMARK_VALIDATION_FAILED` before the lookup. Restore `TEST-AOP-002` and `4096`, save and reopen the workflow to confirm both values persisted.

If verification fails, inspect the sheet before retrying. Check header spelling and numeric cell types against the [mapping](architecture.md). A retry may skip a row that was written but never verified.
