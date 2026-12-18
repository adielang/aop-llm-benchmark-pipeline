# AOP LLM Benchmark Pipeline

Adi Rahadi · Art Destiny AI Engineering Lab

**v0.2.0 release candidate · awaiting approval** · [Readiness report](docs/sprint-06.md) · [Release history](CHANGELOG.md)

AOP records local LLM attempts, keeps their measurement evidence in JSONL and prepares selected data for Google Sheets. The offline path works without a model, account or network connection. The synthetic fixtures exercise validation and ingestion. They provide no performance evidence.

All 88 offline tests passed. On 18 December 2026, the operator confirmed all nine RC cases in n8n 3.6.5 with Google Sheets node 4.7. Five individual writes passed live read-back. RC-008 used simulated read-back data. See the [draft release notes](docs/release-v0.2.0.md).

## Run offline

Use Python 3.12 and Node.js 22 on PATH. No package installation is needed. From the repository root, run the regression suite, validate the seven-attempt plan and print five synthetic analytics rows.

```sh
python3.12 -B -m unittest discover
python3.12 -B -m aop scenario scenarios/serial-1024.json
python3.12 -B -m aop.analytics tests/fixtures/analytics.ndjson
```

To exercise the [simulator](docs/offline-runner.md) separately, use a fresh temporary directory.

```sh
scratch=$(mktemp -d)
python3.12 -B -m aop "$scratch/simulation.jsonl"
python3.12 -B -m aop.analytics "$scratch/simulation.jsonl"
```

## How a measurement reaches Sheets

1. The [controlled runner](docs/sprint-04.md) schedules three cold attempts, one warm-up and three warm measurements per engine, in sequence. It records prompt hashes, requested settings and resource snapshots. Preserve the complete archive in order so warm measurements can be checked against their primer.
2. [Ollama](docs/ollama.md) streams NDJSON and reports native durations in nanoseconds. [oMLX](docs/sprint-04.3.md) streams server-sent events. AOP preserves native usage and converts supported server times from seconds to milliseconds. Client latency includes stream completion. First visible content can span multiple tokens and cannot establish exact token timing.
3. [Identity checks](docs/sprint-04.1.md) compare the Ollama tag digest with a resident model after execution. A pinned oMLX manifest verifies local files only. Requested settings can differ from effective settings. Residency alone cannot establish prompt cache reuse.
4. The [importer](docs/sprint-05.md) validates the batch and emits [119 fields](docs/analytics-v0.2.0.tsv) per row. Filter by measurement class and per-metric eligibility. Availability alone is insufficient. Formal comparison requires matched series and comparable timing boundaries.
5. A trusted caller passes one mapped row per invocation to the [inactive n8n workflow](workflows/aop-benchmark-data-pipeline-v0.2.0.template.json). It validates the row, checks existing IDs, appends new rows and verifies every cell. Follow the [sandbox configuration](docs/sprint-05.md#sandbox-setup-and-revalidation) before use.

## Operations and limitations

Use one writer. Lookup and append are separate operations and can race. For a conflict or failed verification, inspect the sheet against the archive before retrying. Check for repeated IDs, changed cell types and numeric rounding. For mapping errors, check the exact header order and Append row options. Keep v0.1.0 on its own sheet.

Bind credentials only in the sandbox and restrict access to the test document. Check all three Sheets nodes after import. Keep configured exports, service account files, API keys, prompts and private archives out of Git. Use the hidden oMLX key prompt for live work.

Nonzero swap invalidated the previous controlled series. Swap remediation and runtime attestation remain pending. Formal engine comparison, Looker Studio integration and production hardening remain deferred. See the [limitations and sandbox evidence](docs/sprint-06.md).

## v0.1.0 sandbox

The original manual workflow uses a fixed test payload and 21 columns. All screenshots and results below refer to v0.1.0.


On 17 December 2026, the sanitized template passed 4/4 runtime checks after import into a separate workflow. It ingested one record, verified all 21 fields on read-back, skipped a sequential duplicate and rejected invalid input. Visual inspection confirmed that all 14 nodes and their connections were intact.

The original sandbox passed 8/8 functional checks in a separate test series. See the [test report](docs/test-report.md) for evidence and coverage limits.

### Architecture

```mermaid
flowchart TD
    A[Manual trigger] --> B[Fixed test record]
    B --> C{Valid completed test?}
    C -->|No| D[Reject with validation errors]
    C -->|Yes| E[Normalize metrics and map 21 fields]
    E --> F{Run ID in Google Sheets?}
    F -->|Yes| G[Skip duplicate]
    F -->|No| H[Restore mapped record]
    H --> I[Append to benchmark_runs]
    I --> J[Read back by run ID]
    J --> K{One matching row and all fields equal?}
    K -->|Yes| L[Return verified result]
    K -->|No| M[Raise verification error]
```

![n8n workflow with the successful path highlighted from manual trigger to Assert Write Integrity](assets/screenshots/workflow-overview.png)

*The green path shows one successful ingestion.*

### Runtime Verification

![Verified output for TEST-AOP-002 showing row 2 and 21 verified fields](assets/screenshots/write-integrity-verification.png)

*The workflow wrote the record to row 2 and matched all 21 fields on read-back.*

![Skip Duplicate output showing DUPLICATE_RUN_ID and ingestion_allowed set to false](assets/screenshots/duplicate-prevention.png)

*The next execution skipped the same run ID.*

### Reproduce the sandbox

Follow the [setup guide](docs/setup-guide.md) to import the [workflow template](workflows/aop-benchmark-data-pipeline-v0.1.0.template.json) and connect your own service account and spreadsheet. The [example payload](examples/benchmark-test-payload.json) mirrors the embedded input. Run one execution at a time because the lookup and append are separate operations.

See the [data flow and field mapping](docs/architecture.md), [test evidence](docs/test-report.md) and [known limitations](docs/known-limitations.md) before adapting the workflow.

## License

[MIT License](LICENSE) © 2026 Adi Rahadi
