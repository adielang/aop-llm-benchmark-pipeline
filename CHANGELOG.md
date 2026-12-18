# Changelog

## v0.2.0 · Unreleased

- Added offline simulation, Ollama and oMLX adapters, serial scenarios, model identity checks and metric eligibility rules.
- Added JSONL validation, a 119-column analytics table and an inactive single-row n8n workflow with strict read-back.
- Matched Append row to the sanitized n8n 3.6.5 export. Automatic mapping and `RAW` remain in place, extra fields raise an error and Use Append stays at its default.
- Added offline workflow tests for equivalent retries, conflicting records and repeated IDs. All 88 automated tests passed.
- Completed [9/9 human-observed RC cases](docs/sprint-06.md) on 18 December 2026. Five synthetic rows passed live verification. RC-008 simulated read-back faults. RC-009 confirmed that the live Append node rejected an unexpected field.

## v0.1.0 · cf2c8f1

The [manual sandbox](docs/test-report.md) maps a fixed payload to 21 Google Sheets columns, skips existing IDs and verifies writes.
