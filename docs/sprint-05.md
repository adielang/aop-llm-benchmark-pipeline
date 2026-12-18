# Sprint 05 · Analytics data pipeline integration

The offline importer targets branch `feature/aop-v0.2.0-runner` at baseline `1aa09a8`. Run it from the repository root with Python 3.11 or later.

```sh
python3 -m aop.analytics tests/fixtures/analytics.ndjson
```

Replace the fixture path with a UTF-8 JSONL archive. Each physical line must contain one object. The importer validates the entire file in memory before printing one JSON object per line in archive order. Empty files, blank lines, duplicate object keys, malformed records, unknown versions and repeated run IDs fail the batch. A line error identifies the first offending line without echoing its payload. Keep output separate from input.

The fixture uses synthetic attempts from the offline test stub. Its live source labels exercise the runner contract. None of its values represent model performance. The tests construct duplicate IDs, historical variants and malformed inputs separately.

## Analytics table v0.2.0

Use the [tab-separated header](analytics-v0.2.0.tsv) for row 1 of a new sheet named `analytics_v0_2_0`. The 119 columns follow `aop.analytics.COLUMNS`. The first six give the exact, case-sensitive `run_id` primary key, `analytics_version`, `record_format`, `measurement_class`, JSON array `analytics_exclusions` and boolean `formal_cross_engine_eligible`. The last flag is always false. Source `schema_version` stays independent of the table version.

| Source | Validation and mapping |
| --- | --- |
| Legacy test payload with absent, null or 0.1.0 version | `legacy_payload` uses the original `map_legacy` conversions from ns to ms, decimal GB and rounded rates. Keep the original file for full precision. |
| Legacy 21-column row with null or 0.1.0 version | `legacy_row` passes the closed `LEGACY_0_1_0` contract unchanged. |
| Extended 0.2.1, 0.3.0, 0.3.1, 0.4.0, 0.4.1 and 0.4.3 | `extended` uses `validate_extended`, including derived metric, provenance and resource checks where defined. Each field retains its name and unit. |

The table takes the union of extended and legacy fields. Missing fields and explicit nulls both become JSON null, then blank cells. Zero and false remain typed values. Objects and arrays use compact JSON strings with sorted object keys. The importer rejects strings over 50,000 UTF-16 code units and embedded NULs. Keep the JSONL archive as the authoritative source for precision and missing-field distinctions.

The final 18 columns expose snapshot fields under `before_` and `after_` and normalized server usage under `omlx_`. Swap and memory stay in bytes. Native durations in ns, legacy durations in ms and client times in ms remain separate. The [oMLX boundaries](sprint-04.3.md) govern normalized server milliseconds and tokens per second. Server TTFT never fills client TTFT. Raw telemetry, usage boundaries, token sources, engine version provenance and fingerprint sources remain available. Requested, reported and observed context have separate columns. Model residency provides no evidence of prompt KV reuse.

## Measurement selection

Classification follows this order.

1. Explicit warm-ups go to `warm_up`.
2. Legacy tests, simulations and diagnostic attempts go to `diagnostic`.
3. Earlier comparative contracts go to `excluded` with `historical_contract`. Current comparative attempts retain their comparative reasons. Warm measurements also require a matching earlier controlled primer under `primer_matches`. Missing or inconsistent evidence adds `invalid_archive_primer`.
4. Current comparative attempts with no exclusions go to `eligible`. Controlled oMLX 0.4.3 still lacks verified effective settings and active model identity.

A valid failed or excluded attempt remains available for review. Preserve the source flags, `eligibility_reasons`, `comparative_reasons`, `metric_available` and `metric_eligible` independently. For a metric, filter eligible measurements by its metric flag. Only `aop.scenario.comparable` on complete matched source series for one condition can establish formal comparability. The importer makes no series decision.

## Sandbox setup and revalidation

The [inactive n8n template](../workflows/aop-benchmark-data-pipeline-v0.2.0.template.json) accepts one mapped object per subworkflow call. The Python importer owns source validation and primer checks. Use a trusted caller that passes its output unchanged. The workflow checks the envelope, cell safety, reasons and classification before converting nulls to blanks. It rejects text starting with a formula marker after whitespace, including some otherwise valid IDs.

1. In an isolated sandbox, import the template, create the header and bind the three Sheets nodes to the same sandbox document and a sandbox service account. Confirm unformatted reads. The sandbox encountered an Append row mapping error. Set **Mapping Column Mode** to **Map Automatically**, **Cell Format** to **Let n8n format**, **Handling extra fields in input** to **Error** and **Use Append** to **Off/default**. Verify these settings manually after import. The template matches the [sanitized n8n 3.6.5 export](sprint-06.md), including `handlingExtraData=error` and no Use Append override. Keep the v0.1.0 sheet separate.
2. Serialize calls through a single writer. Submit the five fixture rows individually. Check the four classes, blanks, zero, false, JSON cells, numeric precision and exact IDs. Repeat an ID and confirm a skipped result with no append.
3. Test invalid versions, unsafe strings, multiple input items and denied access. Confirm that the workflow stops before writing on input or lookup errors.
4. Simulate missing, duplicate and altered readback rows. Verification requires one matching ID and equality for every expected cell. A node error or mismatch stops the workflow. Inspect the sheet before retrying because an append may already have succeeded.

Both lookups scan the whole sheet. Concurrent writers can race between lookup and append. Sprint 06 compares all 119 expected fields for one matching ID. Missing or null cells equal blanks. Other values must match in type and value. Equivalent rows return skipped with DUPLICATE_RUN_ID. Changed cells raise CONFLICTING_RUN_ID and multiple matches raise MULTIPLE_EXISTING_RUN_ID before append. Sheets can round numbers, and strict verification may flag a precision change. No automatic rollback or retry is configured.

## Offline checks

The baseline suite passed all 72 tests. After implementation, `python3 -m unittest discover` passed all 82 tests, including 10 new analytics tests. All five Code node bodies passed JavaScript syntax checks without invocation. `git diff --check` passed for tracked changes. These Sprint 05 offline checks did not exercise n8n, Sheets or live inference. See [Sprint 06](sprint-06.md) for subsequent sandbox observations.
