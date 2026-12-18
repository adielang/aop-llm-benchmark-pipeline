# AOP LLM Benchmark Pipeline

Adi Rahadi · Art Destiny AI Engineering Lab

**v0.2.0** · [Run offline](#run-offline) · [Sandbox evidence](docs/sprint-06.md) · [Release notes](docs/release-v0.2.0.md) · [Release history](CHANGELOG.md)

AOP records local LLM benchmark attempts in a versioned JSONL archive. It keeps the evidence behind each measurement, including why a result was excluded. You can review the archive offline or send selected analytics rows to Google Sheets.

## Architecture

```mermaid
flowchart TD
    subgraph localRun["Implemented · Local benchmark and analytics"]
        runner["Serial benchmark runner<br/>Before and after resource snapshots"]
        runner --> ollama["Ollama · NDJSON"]
        runner --> omlx["oMLX · Server-sent events"]
        ollama --> stream["Streaming telemetry<br/>Client timing and native metrics"]
        omlx --> stream
        stream --> checks["Measurement integrity checks"]
        sim["Offline simulator"] -->|Synthetic attempt| checks
        checks --> archive[("Versioned local JSONL archive")]
        archive --> analytics["Validate the full archive and check warm-up links<br/>Map each attempt to 119 fields"]
    end

    analytics -->|Manual handoff| caller["External trusted caller<br/>Manual invocation by a single writer"]
    caller -->|One unchanged row per call| validateRow

    subgraph sandbox["Sandbox-verified · n8n and Google Sheets"]
        validateRow["n8n validates and normalizes the row"] --> lookup{"Look up run_id in Sheets"}
        lookup -->|Identical row| skip["Skip duplicate"]
        lookup -->|Conflict or multiple matches| reject["Reject without writing"]
        lookup -->|New ID| append["Append row"]
        append --> sheet[("Google Sheets<br/>analytics_v0_2_0")]
        sheet --> readback["Read back rows from Sheets"]
        readback --> matchID{"Exactly one row matches run_id?"}
        matchID -->|Yes| verify{"Do all 119 normalized fields match?"}
        matchID -->|No| failure["Stop and inspect the sheet before retrying"]
        verify -->|No| failure
        verify -->|Yes| success["Write verified"]
    end

    sheet -.-> dashboard["Planned · Looker Studio dashboard"]
    classDef planned fill:#f1f5f9,stroke:#64748b,color:#0f172a,stroke-dasharray:5 4
    classDef storage fill:#dbeafe,stroke:#2563eb,color:#172554
    class archive,sheet storage
    class dashboard planned
```

The JSONL archive is the source of truth. Sheets represents both missing fields and explicit nulls as blank cells. Keep the original archive in order so the importer can check each warm measurement against its earlier primer.

### What the release verified

| Scope | Evidence |
| --- | --- |
| Offline | All 88 automated tests passed. |
| Sandbox | On 18 December 2026, the operator confirmed 9/9 RC cases in n8n 3.6.5 with Google Sheets node 4.7. Five synthetic rows passed live read-back in separate calls. |
| Simulated failures | RC-008 used simulated read-back rows. It did not exercise live Sheets write failures. |

Synthetic fixtures exercise validation and ingestion. They provide no evidence of engine performance or production readiness.

## Run offline

The offline path needs no model, account or network connection. Use Python 3.12 and Node.js 22 on PATH. No package installation is needed. From the repository root, run the regression suite, validate the seven-attempt plan and print five synthetic analytics rows.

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

## How to interpret a measurement

1. The [controlled runner](docs/sprint-04.md) schedules three cold attempts, one warm-up and three warm measurements per engine, in sequence. It records prompt hashes, requested settings and resource snapshots.
2. [Ollama](docs/ollama.md) streams NDJSON and reports native durations in nanoseconds. [oMLX](docs/sprint-04.3.md) streams server-sent events. AOP preserves native usage and converts supported server times from seconds to milliseconds. Client latency includes stream completion. First visible content can span multiple tokens and cannot establish exact token timing.
3. [Identity checks](docs/sprint-04.1.md) compare the Ollama tag digest with a resident model after execution. A pinned oMLX manifest verifies local files only. Requested settings can differ from effective settings. Residency alone cannot establish prompt cache reuse.
4. The [importer](docs/sprint-05.md) validates the batch and emits [119 fields](docs/analytics-v0.2.0.tsv) per row. Filter by measurement class and per-metric eligibility. Availability alone is insufficient. Formal comparison requires matched series and comparable timing boundaries.

## Operations and limitations

### Ingest one row at a time

A trusted caller passes one mapped row per invocation to the [inactive n8n workflow](workflows/aop-benchmark-data-pipeline-v0.2.0.template.json). It validates the row, checks existing IDs, appends new rows and verifies every cell. Follow the [sandbox configuration](docs/sprint-05.md#sandbox-setup-and-revalidation) before use.

Use one writer. Lookup and append are separate operations and can race. For a conflict or failed verification, inspect the sheet against the archive before retrying. Check for repeated IDs, changed cell types and numeric rounding. For mapping errors, check the exact header order and Append row options. Keep v0.1.0 on its own sheet.

### Protect sandbox credentials

Bind credentials only in the sandbox and restrict access to the test document. Check all three Sheets nodes after import. Keep configured exports, service account files, API keys, prompts and private archives out of Git. Use the hidden oMLX key prompt for live work.

### Limits on engine comparisons

The importer sets `formal_cross_engine_eligible` to `false` for every row. Nonzero swap invalidated the previous controlled series. Swap remediation and runtime attestation remain pending. Formal engine comparison, Looker Studio integration and production hardening remain deferred. See the [limitations and sandbox evidence](docs/sprint-06.md).

## v0.1.0 sandbox

The original manual workflow uses a fixed test payload and 21 columns. All screenshots and results below refer to v0.1.0.

<details>
<summary>View v0.1.0 evidence, workflow and setup</summary>

On 17 December 2026, the sanitized template passed 4/4 runtime checks after import into a separate workflow. It ingested one record, verified all 21 fields on read-back, skipped a sequential duplicate and rejected invalid input. Visual inspection confirmed that all 14 nodes and their connections were intact.

The original sandbox passed 8/8 functional checks in a separate test series. See the [test report](docs/test-report.md) for evidence and coverage limits.

### v0.1.0 architecture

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

### Runtime verification

![Verified output for TEST-AOP-002 showing row 2 and 21 verified fields](assets/screenshots/write-integrity-verification.png)

*The workflow wrote the record to row 2 and matched all 21 fields on read-back.*

![Skip Duplicate output showing DUPLICATE_RUN_ID and ingestion_allowed set to false](assets/screenshots/duplicate-prevention.png)

*The next execution skipped the same run ID.*

### Reproduce the sandbox

Follow the [setup guide](docs/setup-guide.md) to import the [workflow template](workflows/aop-benchmark-data-pipeline-v0.1.0.template.json) and connect your own service account and spreadsheet. The [example payload](examples/benchmark-test-payload.json) mirrors the embedded input. Run one execution at a time because the lookup and append are separate operations.

See the [data flow and field mapping](docs/architecture.md), [test evidence](docs/test-report.md) and [known limitations](docs/known-limitations.md) before adapting the workflow.

</details>

## License

[MIT License](LICENSE) © 2026 Adi Rahadi
