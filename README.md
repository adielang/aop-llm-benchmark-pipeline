# AOP LLM Benchmark Pipeline

Adi Rahadi · Art Destiny AI Engineering Lab

**v0.2.0** · [Dashboard prototype](#looker-studio-prototype) · [Run offline](#run-offline) · [Sandbox evidence](docs/sprint-06.md) · [Release notes](docs/release-v0.2.0.md) · [Release history](CHANGELOG.md)

AOP helps teams evaluating local LLM infrastructure decide which measurements they can use in an engine comparison. It records benchmark attempts from Ollama and oMLX, preserves the reasons for exclusions and checks each metric separately.

Python validates the JSONL archive and maps each attempt to 119 fields. An n8n workflow checks for duplicate IDs and verifies Google Sheets writes. A Looker Studio prototype shows which metrics meet the reporting rules.

## Looker Studio prototype

The six-page prototype uses a separate Google Sheets workbook with **five synthetic fixtures**. Full dashboard acceptance is pending. These results validate reporting logic and establish no performance advantage for either engine.

![Benchmark Overview showing five completed attempts, five distinct IDs, one eligible attempt and two exclusions](assets/screenshots/sprint-07.3/01-benchmark-overview.png)

All five runs finished. Two were excluded, one was a warm-up and one was diagnostic. Only one qualified for client latency and time to first visible content. None qualified for formal cross-engine comparison.

<details>
<summary>Metric Eligibility · Why five available measurements can yield zero qualifying results</summary>

![Metric Eligibility showing five available client generation intervals and zero qualifying intervals](assets/screenshots/sprint-07.3/04-metric-eligibility.png)

The dashboard counts a metric as available when a valid run ID has both a recorded value and a matching availability flag. Qualification also requires the attempt and the individual metric to pass their eligibility checks.

</details>

<details>
<summary>Data Integrity · Check for duplicate IDs, blank IDs and contract exceptions</summary>

![Data Integrity showing five rows, five distinct IDs, zero blank IDs, zero excess ID rows and zero contract exceptions](assets/screenshots/sprint-07.3/05-data-integrity.png)

This page checks the full worksheet independently of the exploration filters. Its counters cannot verify every source cell.

</details>

### Engineering review

| Check | Result |
| --- | --- |
| Offline regression | All 88 automated tests passed during engineering review. |
| Dashboard baseline | 16/16 counts matched the Python importer across eight metrics, with one available count and one qualifying count per metric. |
| Fault injection | The operator observed the expected KPI changes in 5/5 isolated cases covering duplicate and blank IDs, an invalid version, an invalid class and an invalid formal eligibility flag. |
| Screenshot integrity | The operator confirmed 6/6 SHA-256 matches after transfer. Three of the six pages are shown here. |

**Sprint 07.3 backlog.** The connector exposed 111 of 119 raw fields. The eight omitted oMLX fields were blank across all five fixtures. The cause remains unconfirmed. Open work includes schema verification, dashboard layout and audit corrections, and tests for missing values, filter behavior, access and refresh.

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
        archive --> analytics["Python analytics · Validate the archive and check warm-up links<br/>Map each attempt to 119 fields"]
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

    sheet -.->|Manual copy of five reconciled synthetic rows| fixtures[("Separate fixture workbook")]
    fixtures --> dashboard["Looker Studio prototype<br/>Coverage, eligibility and data integrity"]
    classDef storage fill:#dbeafe,stroke:#2563eb,color:#172554
    class archive,sheet,fixtures storage
```

The JSONL archive is the source of truth. Sheets represents both missing fields and explicit nulls as blank cells. Keep the original archive in order so the importer can check each warm measurement against its earlier primer.

### v0.2.0 sandbox verification

| Scope | Evidence |
| --- | --- |
| Sandbox | On 18 December 2026, the operator confirmed 9/9 RC cases in n8n 3.6.5 with Google Sheets node 4.7. Five synthetic rows passed live read-back in separate calls. |
| Simulated failures | RC-008 used simulated read-back rows. It did not exercise live Sheets write failures. |

## Run offline

The offline path needs no model, account or network connection. Use Python 3.12 and Node.js 22 on PATH. No package installation is needed. From the repository root, run the regression suite, validate the seven-attempt plan and print five synthetic analytics rows.

```sh
python3.12 -B -m unittest discover
python3.12 -B -m aop scenario scenarios/serial-1024.json
python3.12 -B -m aop.analytics tests/fixtures/analytics.ndjson
```

Expect a valid scenario with seven planned attempts per engine and five JSON rows from the separate fixture archive. These commands reproduce the offline checks. The hosted dashboard and private workbook are outside the offline setup.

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

The importer sets `formal_cross_engine_eligible` to `false` for every row. Nonzero swap invalidated the previous controlled series. Swap remediation and runtime attestation remain pending. Formal engine comparison, real-data dashboard integration and production hardening remain deferred. See the [limitations and sandbox evidence](docs/sprint-06.md).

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
