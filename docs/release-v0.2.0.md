# AOP LLM Benchmark Pipeline v0.2.0

This release candidate adds an offline simulator, serial benchmark scenarios and streaming adapters for Ollama and oMLX. The importer validates a complete JSONL archive before emitting 119-column analytics rows. It preserves measurement exclusions and per-metric eligibility for review.

## Using the workflow

Start with the [offline commands](../README.md#run-offline). For Sheets, import the [inactive template](../workflows/aop-benchmark-data-pipeline-v0.2.0.template.json) and follow the [sandbox setup](sprint-05.md#sandbox-setup-and-revalidation). Keep the v0.1.0 workflow and its 21-column sheet separate.

Send one row at a time through a single writer. The workflow skips equivalent retries, rejects conflicts and multiple matches, and verifies every normalized field after append. Lookup and append are non-atomic. Concurrent writes have no safety guarantee. Inspect the sheet before retrying a failed verification.

## Validation

- All 88 automated tests passed offline.
- On 18 December 2026, the operator reported [9/9 RC cases passed](sprint-06.md) using n8n 3.6.5 and Google Sheets node 4.7. Five synthetic records passed individual live read-back. A separate live Append test rejected an unexpected field.
- RC-008 used simulated read-back rows in n8n. Live Sheets write failures were outside that test.

## Deferred work

Synthetic records test ingestion only. Nonzero swap invalidated the previous controlled series. Swap remediation and runtime attestation remain pending. Formal cross-engine comparison and production hardening remain outside this release.
