# AOP LLM Benchmark Pipeline v0.1.0

![Release](https://img.shields.io/badge/release-v0.1.0-blue)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Runtime Tests](https://img.shields.io/badge/runtime_tests-4%2F4_passed-brightgreen)
![Status](https://img.shields.io/badge/status-sandbox_verified-blue)


Adi Rahadi · Art Destiny AI Engineering Lab

This n8n sandbox demonstrates how to store and verify one LLM benchmark result in Google Sheets. It starts with a fixed test record, calculates token rates, checks for an existing run ID and compares the saved row with the 21 fields it intended to write. It does not run a model.

**Sandbox Runtime Verified** · Not production-ready.

On 17 December 2026, the sanitized template passed 4/4 runtime checks after import into a separate workflow. It ingested one record, verified all 21 fields on read-back, skipped a sequential duplicate and rejected invalid input. Visual inspection confirmed that all 14 nodes and their connections were intact.

The original sandbox passed 8/8 functional checks in a separate test series. See the [test report](docs/test-report.md) for evidence and coverage limits.

## Architecture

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

## Runtime Verification

![Verified output for TEST-AOP-002 showing row 2 and 21 verified fields](assets/screenshots/write-integrity-verification.png)

*The workflow wrote the record to row 2 and matched all 21 fields on read-back.*

![Skip Duplicate output showing DUPLICATE_RUN_ID and ingestion_allowed set to false](assets/screenshots/duplicate-prevention.png)

*The next execution skipped the same run ID.*

## Reproduce the sandbox

Follow the [setup guide](docs/setup-guide.md) to import the [workflow template](workflows/aop-benchmark-data-pipeline-v0.1.0.template.json) and connect your own service account and spreadsheet. The [example payload](examples/benchmark-test-payload.json) mirrors the embedded input. Run one execution at a time because the lookup and append are separate operations.

See the [data flow and field mapping](docs/architecture.md), [test evidence](docs/test-report.md) and [known limitations](docs/known-limitations.md) before adapting the workflow.

## License

[MIT License](LICENSE) © 2026 Adi Rahadi
