# Ollama smoke validation

Run this command from the project root only after authorizing live inference.

```sh
python3.12 -B -m aop ollama-smoke results/ollama-smoke.jsonl
```

The command checks GET /api/version and GET /api/tags on http://127.0.0.1:11434 before timing. It requires an exact local match for qwen3:4b-instruct-2507-q4_K_M. Discovery failure stops before inference and writes no row. The tag digest identifies the artifact at discovery time. A tag could change before the chat request.

One streaming POST /api/chat sends a short synthetic prompt with num_ctx=4096 and num_predict=128. The CLI leaves sampling settings unspecified. The adapter forwards temperature, top_p, top_k and seed when supplied through Config. All observed options stay null. A successful HTTP request cannot confirm the effective settings.

Use a local, single-writer JSONL archive. Each attempt stores the prompt hash, metadata and measurements. Failures retain the exception class and any first visible timing. The command exits nonzero on failure or no visible text. There are no retries. The 120-second socket timeout applies to individual blocking operations. Each metadata response and each NDJSON record has a 1 MiB limit.

## Extended schema 0.2.1

Use a fresh archive for this revision. The closed validator requires the new keys even when their values are null. Existing 0.2.0 rows remain unchanged and require their original validator. The v0.1.0 legacy contract is unchanged.

Discovery populates engine_version, model_fingerprint (the digest), fingerprint_source, artifact_size_bytes and optional model_format and quantization. Artifact size says nothing about resident memory.

The native_source field identifies the final chat record. The runner maps its fields as follows.

| Native field | Archive field | Unit |
| --- | --- | --- |
| total_duration | total_duration_ns | ns |
| load_duration | load_duration_ns | ns |
| prompt_eval_duration | prompt_eval_ns | ns |
| eval_duration | generation_ns | ns |
| prompt_eval_count | prompt_tokens | reported tokens |
| eval_count | generated_tokens | reported tokens |
| prompt_eval_cached_count | prompt_eval_cached_count | reported tokens |
| done_reason | done_reason | completion reason |

The [0.24.0 API types](https://github.com/ollama/ollama/blob/v0.24.0/api/types.go) omit the cached count. The [upstream API types](https://github.com/ollama/ollama/blob/main/api/types.go) include an optional count. Preserve it when present, including zero. The runner cannot establish how much prompt work was uncached. It leaves engine_prompt_tokens_per_sec and observed_cache_state null. Generation rate uses positive eval_count and eval_duration and may include hidden output.

Only nonempty message.content advances visible timing. The adapter ignores message.thinking. Client latency includes chat setup and stream exhaustion. Exact TTFT, TPOT, client token rate and memory measurements remain null.

## Comparing trials

Require comparative_eligible and the relevant metric_available flag. The [original eligibility rules](offline-runner.md) still apply. The additional gate requires comparative purpose, scenario and prompt IDs, trial iteration, server version, Ollama digest and source, positive artifact size, serial concurrency, all six requested options and a cold or warm cache plan. Every row also requires experiment and run IDs, engine, model and a prompt hash. Inspect comparative_reasons for exclusions.

The smoke command always records diagnostic purpose. Eligibility applies to individual rows. Before comparing trials, match workload hashes, model identity and experiment settings. A requested cache plan does not establish actual cache state.
