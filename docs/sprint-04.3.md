# Sprint 04.3 · Final oMLX adapter enhancement

**Formal comparison remains blocked.** The adapter can record server timing, reported capacity, model residency and cached-token counts. None of the inspected responses binds the serving weights to a local digest or confirms the effective settings for a request.

The starting point was commit `79c505a` with the existing Sprint 04 and 04.1 working tree. I could not locate a separate Sprint 04.2 capability report. I checked the capabilities in the sprint request directly against the installed source before editing. These findings describe that installation. No running service was queried.

## Installed source evidence

Paths are relative to `/Applications/oMLX.app/Contents/Resources/omlx/`. The version in `_version.py:1` is `0.8.5`.

| Source | Verified behavior and adapter decision |
| --- | --- |
| `api/openai_models.py:342,396`, `server.py:1990–2033,5311–5359`, `engine/batched.py:1271–1285` | Send requested top_k and seed as top-level JSON fields, including zero. Forced sampling can override top_k. Seed is best effort. Leave observed settings null. |
| `server.py:3925–3931,4031–4047` | GET /v1/models reports max_model_len for the advertised ID. Store positive token counts in reported_context_capacity. |
| `server.py:4050–4099`, `engine_pool.py:5030–5037` | GET /v1/models/status returns models with id, loaded, is_loading and max_context_window. Record the window in each snapshot even for an unloaded model. Ignore paths and estimated sizes. |
| `server.py:5193–5199,7443–7460` | model_load_duration measures engine acquisition before streaming. The server emits it only above one second. Absence gives no duration or residency evidence. Engine selection can involve fallback. |
| `api/openai_models.py:487–509`, `server.py:2297–2347,6780–6807,6895–6904,7364–7397,7433–7476` | Streaming chat usage supplies seconds, token rates and nested counters. The server rounds timings and rates to two decimal places. |

## Result contracts

New live-source oMLX rows use 0.3.1 for individual attempts and 0.4.3 for controlled scenarios. Ollama output and the 0.2.1, 0.3.0, 0.4.0 and 0.4.1 validators retain their prior semantics. Historical eligibility flags describe their original contract. Use the controlled series checks for comparisons.

The adapter preserves the original numeric paths and values in `native_telemetry`. For operator-reported 0.8.5, `normalized_usage` converts seconds to milliseconds and copies server rates. `usage_boundaries` describes each present field. Missing values stay absent. Unknown versions retain raw timing only. The operator version does not authenticate the running binary.

| usage field | Normalized key | Boundary for the target chat model |
| --- | --- | --- |
| time_to_first_token | model_ttft_ms | Stream entry to producer token timestamp, with server observation as fallback |
| time_to_first_visible_token | visible_ttft_ms | Stream entry to first filtered visible delta, which may include reasoning or structured output |
| prompt_eval_duration | prompt_eval_ms | Model TTFT or full stream duration if first token time is unavailable |
| generation_duration | generation_ms | First model token to server generation end, falling back to stream entry for the start |
| total_time | total_ms | Stream entry to generation end, excluding earlier engine acquisition and subsequent usage delivery |
| model_load_duration | model_load_ms | Time awaiting engine acquisition, subject to the reporting threshold |
| prompt_tokens_per_second | prompt_tokens_per_sec | Uncached prompt tokens divided by server prompt evaluation seconds |
| generation_tokens_per_second | generation_tokens_per_sec | Completion tokens divided by server generation seconds |

Server rates use durations before rounding. Recomputing them from rounded milliseconds can give different values. Client latency and first visible content retain the runner's monotonic clock boundaries. Server TTFT does not populate generic TTFT or TPOT.

The status probes run outside client timing. A failed probe, ambiguous ID, missing load flag or loading transition leaves residency unknown. A completed unloaded-to-loaded transition supports cold model residency. Loaded at both samples supports warm residency. Neither establishes what happened between samples. The nested usage.prompt_tokens_details.cached_tokens counter populates prompt_eval_cached_count, preserving zero and leaving missing counts null. Counts above a known prompt total fail validation. prompt_kv_cache_state remains null.

The local manifest SHA-256 and optional pin match describe files read by verify_mlx. The adapter has no serving digest. active_model_verified remains false on controlled oMLX rows. The adapter omits context_capacity from the request and keeps observed_context_capacity null even when both reported windows match the plan. The controlled checks retain unverified_context, unverified_effective_settings and unverified_active_model. Diagnostic observations remain available with no eligible comparison metrics.

## Scenario and offline verification

`scenarios/serial-1022.json` defines serial-1022-v1. Only the ID and target differ from serial-1024-v1. The river-v1 prompt, repeat count and instruction are identical. Each engine has three cold measurements, one excluded warm primer and three warm measurements at concurrency 1. The plan requests a 4096-token context and 128 output tokens. The minimum of 64 is an eligibility threshold. Actual input usage must match 1022. Tokenization was not measured.

| Offline check | Result |
| --- | --- |
| `python3 -m unittest discover` before edits | 66 passed |
| `python3 -m unittest discover` after edits | 72 passed, including six new tests |
| `python3 -m aop scenario scenarios/serial-1022.json` | Valid, seven planned attempts per engine |
| `git diff --check` | Passed for tracked changes |

Tests used mocked HTTP responses and synthetic model files. They covered source-specific timing, zero-valued options, malformed telemetry, unavailable probes, historical validation, local pin matching and comparison rejection. No live inference, benchmark, credential access, service changes, dependency installation or legacy workflow changes occurred.
