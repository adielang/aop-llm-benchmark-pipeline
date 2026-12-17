# Architecture and data flow

The workflow has 14 nodes. Google Sheets holds the benchmark records. The workflow uses `run_id` for both lookups.

## Input and validation

1. The manual trigger starts **Benchmark Test Data**, which emits the [embedded example](../examples/benchmark-test-payload.json) as one item.
2. **Validate Benchmark Data** checks that `run_id`, `benchmark_batch` and `model` are nonblank strings. It requires positive JavaScript safe integers for context capacity, both token counts, model size and all durations except `load_duration_ns`, which also accepts zero. It requires `status` to equal `completed` and `is_test` to be the boolean `true`.
3. **Validation passed?** branches on `validation_passed`. On failure, **Handle Validation Error** returns `rejected`, `BENCHMARK_VALIDATION_FAILED`, the error count and messages. This path ends before any Sheets operation.

## Transformation

**Normalize Metrics** rechecks validation and test eligibility. It calculates latency and load time in seconds, token counts, token rates and decimal model size. It rounds seconds, rates and size to two decimal places. **Map to AOP Schema** requires a validated test item with `pipeline_status` set to `normalized`. It derives milliseconds directly from the original nanoseconds to avoid rounding through seconds.

| Sheet fields | Source or calculation |
| --- | --- |
| `run_id`, `model`, `status` | Copied unchanged |
| `batch_id`, `context_window` | `benchmark_batch`, `context_capacity`, respectively |
| `benchmark_type` | Constant `test` |
| `prompt_tokens`, `generated_tokens` | `prompt_eval_count`, `eval_count`, respectively |
| `total_duration_ms`, `load_duration_ms`, `prompt_eval_duration_ms`, `eval_duration_ms` | Corresponding `_ns` value divided by 1,000,000 |
| `prompt_tokens_per_sec` | `prompt_eval_count / (prompt_eval_duration_ns / 1e9)` |
| `generation_tokens_per_sec` | `eval_count / (eval_duration_ns / 1e9)` |
| `model_size_gb` | `model_size_bytes / 1e9` |
| `timestamp_utc`, `gpu_allocation_pct`, `swap_before_mb`, `swap_after_mb`, `done_reason`, `schema_version` | Same-name inputs, defaulting to null when absent |

The example omits all six optional fields. Validation and normalization timestamps stay out of the sheet.

## Lookup, append and verification

1. **Check Existing Run** filters `benchmark_runs` by the mapped ID. Both Sheets lookups enable **Always Output Data** so an empty result can reach the next node.
2. **Duplicate Found?** checks whether the returned item has a truthy `run_id`. **Skip Duplicate** returns `skipped` with `DUPLICATE_RUN_ID` for a match. It does not compare the existing row with the input.
3. On a miss, **Restore Payload** retrieves the first item from **Map to AOP Schema** because the lookup replaced the input. **Append Benchmark** automatically maps keys to sheet headers.
4. **Verify Write** looks up the ID from the append output. **Assert Write Integrity** requires exactly one returned item with a populated ID. It compares each key from the first restored item using strict equality after converting null and undefined to empty strings. A numeric string can therefore fail comparison with a number. Extra columns are ignored.
5. A mismatch raises an error listing the affected fields. A successful assertion returns the run ID, batch ID, row number, verification time, `pipeline_status: verified`, `write_verified: true` and the field count.
