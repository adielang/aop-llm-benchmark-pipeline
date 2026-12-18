# Sprint 06 · v0.2.0 release readiness

**GO for the single-writer sandbox release, subject to human approval.** The audit covered the working tree on `feature/aop-v0.2.0-runner` at base `1aa09a8`. The [release notes](release-v0.2.0.md) are a draft. No release has been published as part of this audit.

## Automated checks

`python3.12 -B -m unittest discover` passed all 88 tests in 0.839 s with Python 3.12.13 and Node.js 22.22.3. The workflow tests use stubbed n8n inputs. Separate offline checks validated seven attempts per engine, parsed both workflow JSON files, checked connection references and compiled all nine Code nodes across both versions. All five fixtures passed normalization, row restoration and verification against their own normalized data. Python, the TSV header and the RC workflow agree on 119 unique fields in the same order.

## Human-observed validation · 18 December 2026

The operator reported **9/9 passed** on n8n 3.6.5 with Google Sheets node 4.7. These cases are separate from the automated suite. The local audit ran no live inference or external integration.

### Revised workflow and live sandbox

| Case | Input | Observed result |
| --- | --- | --- |
| RC-001 | Valid `synthetic-measure` | Inserted and verified every normalized field by live read-back. |
| RC-002 | Identical retry | Skipped with `DUPLICATE_RUN_ID`. No additional record observed. |
| RC-003 | Same ID, changed `client_latency_ms` | Rejected with `CONFLICTING_RUN_ID`. |
| RC-004 | Multiple existing rows with the same ID | Rejected with `MULTIPLE_EXISTING_RUN_ID`. The operator removed the temporary duplicate. |
| RC-005 | Missing `run_id` | Rejected with `INVALID_ANALYTICS_ROW`. |
| RC-006 | Multiple input records | Rejected with `EXPECTED_ONE_ROW`. |
| RC-007 | Five separate calls on a fresh sandbox sheet | Each 119-field fixture returned `pipeline_status=verified`. |

All five RC-007 fixtures had `formal_cross_engine_eligible=false`. Their classes test ingestion rules and provide no performance evidence.

| Run ID | Class | Individual write verification |
| --- | --- | --- |
| synthetic-measure | eligible | Read-back confirmed |
| synthetic-primer | warm_up | Read-back confirmed |
| synthetic-omlx | excluded | Read-back confirmed |
| synthetic-short | excluded | Read-back confirmed |
| synthetic-diagnostic | diagnostic | Read-back confirmed |

### RC-008 · Simulated read-back

A separate n8n QA workflow ran the original RC validation and verification code with simulated rows. This exercise did not induce live Google Sheets write failures.

| Simulated result | Observed outcome |
| --- | --- |
| Identical row | `verified` |
| No matching `run_id` | `WRITE_COUNT_MISMATCH` |
| Two matching rows | `WRITE_COUNT_MISMATCH` |
| Altered `client_latency_ms` | `WRITE_MISMATCH: client_latency_ms` |

### RC-009 · Live Append fault injection

The operator used the original Append node on a separate Google Sheets tab and injected `qa_unexpected_field` after validation. Append row rejected the input with `Unexpected fields in node input.` Inspection showed 119 populated headers and no visible appended record.

## Append configuration

An Append row mapping error was resolved with **Map Automatically**, **Let n8n format**, **Error** for extra fields and **Use Append** off/default. The user supplied a sanitized export from the working n8n 3.6.5 sandbox. The template now matches the Google Sheets **Append row** node at `typeVersion` 4.7 with operation `append`.

| Setting | Export and template |
| --- | --- |
| Mapping Column Mode | `columns.mappingMode=autoMapInputData` |
| Cell Format | `options.cellFormat=RAW` |
| Handling extra fields in input | `options.handlingExtraData=error` |
| Use Append | Omitted (off/default) |

## Release inventory and compatibility

The [inventory](review-files.txt) covers tracked and non-ignored untracked files. Filename and content scans and visual review of the legacy screenshots found no apparent secrets, private paths or live spreadsheet IDs. Both templates are inactive, use placeholder document IDs and contain no credential bindings or pinned data.

The v0.1.0 workflow, payload and screenshots match `cf2c8f1`. Regression tests cover the legacy 21-column mapping. Keep its sheet separate from the 119-column sandbox.

`git diff --check` passed. The wider `git diff --check v0.1.0` flagged the final blank line in `tests/fixtures/omlx.sse`. It terminates the `[DONE]` event in the SSE parser and was retained.

## Operating limits

The lookup now skips one equivalent normalized row, rejects a changed cell with CONFLICTING_RUN_ID and rejects multiple matches with MULTIPLE_EXISTING_RUN_ID. Blank, missing and null sheet cells compare equally. Other expected cells require strict equality. A new ID still goes through append and full read-back. Use a single writer. Read-before-write is non-atomic and offers no concurrency guarantee.

## Deferred work

Nonzero swap invalidated the previous controlled series. Swap remediation and runtime attestation remain pending. The remote Mac mini reboot remains deferred because of preboot access constraints. Formal Ollama versus oMLX comparison needs a valid rerun, verified effective settings and active artifact identity, plus comparable cache conditions and metric boundaries. No engine ranking follows from this work. Concurrent writers, Looker Studio v0.2.0, end-to-end production ingestion and deployment hardening remain outside this candidate.

## Portfolio summary

Built a Python pipeline that records local Ollama and oMLX attempts in JSONL and validates archives before exporting 119 fields to Google Sheets. The n8n workflow distinguishes identical retries from conflicting records and checks every cell after a write. Validation covered 88 automated tests and nine human-observed sandbox cases, including simulated read-back faults.
