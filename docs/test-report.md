# Test report

## Historical sandbox results

Eight functional checks passed in the original sandbox using n8n 3.6.5 in Docker on a Mac mini M4 with 16 GB RAM. Google Sheets used service account authentication. The available evidence groups the outcomes below and does not identify all eight checks individually.

| Scenario | Observed result |
| --- | --- |
| `TEST-AOP-001` | Persisted and passed read-back verification across 21 fields |
| `TEST-AOP-002` | Persisted and passed read-back verification across 21 fields |
| Sequential repeat of `TEST-AOP-002` | Skipped as a duplicate |
| `context_capacity=-1` | Rejected by validation |

Production ingestion was not exercised.

## Sanitized template runtime tests · 17 December 2026

**Sandbox Runtime Verified** · 4/4 passed in the [reference environment](setup-guide.md).

The sanitized JSON imported successfully into a separate workflow. Visual inspection confirmed all 14 nodes and their connections. The public template is inactive. All three Google Sheets nodes use placeholder spreadsheet IDs and contain no credential references. For runtime testing, the operator granted the existing service account Editor access to a separate, restricted spreadsheet.

| Test | Result | Observation |
| --- | --- | --- |
| RT-001 · Ingestion | PASS | The workflow wrote `TEST-AOP-002` to row 2. |
| RT-002 · Write integrity | PASS | All 21 fields matched on read-back of the same record. |
| RT-003 · Sequential duplicate | PASS | The repeat returned `pipeline_status: skipped`, `reason_code: DUPLICATE_RUN_ID` and `ingestion_allowed: false`. |
| RT-004 · Invalid input | PASS | The workflow rejected `TEST-AOP-003` with `context_capacity: -1`. |

### Screenshot evidence

- RT-001 · [Successful ingestion in the workflow overview](../assets/screenshots/workflow-overview.png)
- RT-001 and RT-002 · [Row 2 and the 21-field verification result](../assets/screenshots/write-integrity-verification.png)
- RT-003 · [Sequential duplicate prevention](../assets/screenshots/duplicate-prevention.png)

### RT-001 and RT-002 · Shared verification result

```text
run_id: TEST-AOP-002
batch_id: TEST-BATCH-001
row_number: 2
pipeline_status: verified
write_verified: true
fields_verified: 21
verified_at: 2026-12-17T02:09:00.905Z
```

### RT-004 · Validation result

The workflow returned `pipeline_status: rejected`, `error_code: BENCHMARK_VALIDATION_FAILED`, `error_count: 1` and `ingestion_allowed: false`. The single error was `context_capacity must be a positive integer`.

### Final inspection

The visible spreadsheet rows contained one data record, `TEST-AOP-002`. The operator confirmed restoration of the baseline payload. Persistence after restoration was not independently verified.

## Proposed v0.2.0 backlog

- In a disposable copy, configure **Verify Write** to look up a deliberately absent ID. Use a fresh input ID so the append branch runs. Confirm the assertion executes and reports a missing record. Check for the appended row afterward.
- Protect against concurrent writes with the same run ID. Test overlapping executions with the same fresh ID in an isolated sheet. Record the resulting row count and both execution outcomes. The workflow does not guarantee uniqueness.
- Support multiple records per execution and verify each row against its own input.
- Add bounded retries for transient API errors and define how to recover after retries fail.
- Reconcile partial writes by checking existing rows before retrying an append.
- Automate ingestion from benchmark runs.
- Define required metadata and validate each record against the schema before writing.
