# AOP v0.2.0 Sprint 04 engineering report

> Historical Sprint 04 record. For current controlled results, eligibility checks and evidence packaging, follow the [Sprint 04.1 report](sprint-04.1.md).

The controlled runner schedules seven requests per engine. Three measured attempts follow separate cold preparation checkpoints. One unmeasured request primes the warm series, followed by three measured attempts. The runner archives each attempt before starting the next. No live performance results are available.

## CLI

Run from the repository root with Python 3.12. These commands use no network.

```sh
python3.12 -B -m unittest discover
python3.12 -B -m aop scenario scenarios/serial-1024.json
python3.12 -B -m aop scenario scenarios/serial-1024.json --mlx-dir "$MLX_DIR"
```

Set MLX_DIR to the local model snapshot directory. The third command prints the computed fingerprint, size in bytes and source. Add `--expected-sha256 "$PIN"` to check an independently reviewed manifest digest. Use the 64 lowercase hexadecimal characters without a prefix. Computing a digest alone establishes local identity only.

The following commands **start live inference**. Run one engine at a time after preparation. Supply the installed oMLX version as three dot-separated integers. Enter the API key only at the hidden prompt. Keep credentials out of the scenario, paths, identifiers and command line.

```sh
python3.12 -B -m aop scenario scenarios/serial-1024.json --live ollama \
  --archive results/ollama-controlled.jsonl
python3.12 -B -m aop scenario scenarios/serial-1024.json --live omlx \
  --mlx-dir "$MLX_DIR" --expected-sha256 "$PIN" --engine-version "$OMLX_VERSION" \
  --archive results/omlx-controlled.jsonl
```

Each invocation generates an experiment ID. Each attempt gets a unique run ID. The command exits nonzero on a failed or invisible stream. A successful exit can still include excluded rows. Check comparative_reasons in the JSONL archive. Earlier rows survive cancellation. Start a fresh series after interruption.

## Acceptance and implementation decisions

| Requirement | Offline finding |
| --- | --- |
| Explicit scenario | The closed JSON plan pins the two supported model names, prompt recipe, target 1024, output limit 128, context 4096, concurrency 1 and three repetitions per condition. I chose temperature 0, top-p 1, top-k 1 and seed 42. |
| Compatibility | Controlled archives use result schema 0.4.0. Existing smoke and simulation commands emit 0.3.0. The 0.2.1 reader and 0.1.0 export remain available. |
| MLX identity | The live CLI requires a matching SHA-256 pin before model discovery. Tests cover weight changes, missing shards, size and excluded metadata. |
| Native telemetry | Fixtures verify usage counts, raw numeric extensions and null unverified metrics. |
| Serial protocol | Tests cover checkpoint order, primer linkage, failed priming, missing evidence and contradictory cache observations. |
| Resource capture | Tests cover swap conversion, model-specific residency, memory, context and failed probes. |
| Comparability | Tests reject mismatched counts, missing provenance, invalid iterations, unsupported controls and incomplete series. Cross-engine eligibility remains blocked for oMLX. |

The prompt is the exact UTF-8 string produced by repeating the prompt field 112 times and appending instruction without another separator. The runner records its SHA-256. This recipe is an uncalibrated starting point. The target never supplies a missing usage count. Warm-up and measured iteration numbers each start at one. Filter on warm_up before counting repetitions.

### Artifact definition

The local:mlx-manifest-sha256-v1 digest covers a compact JSON array sorted by filename. Each entry contains the root-relative filename, byte size and lowercase SHA-256 of the file contents. Serialization uses Python json.dumps with ASCII escaping and comma and colon separators without spaces. artifact_size_bytes sums those file lengths.

The manifest includes root-level safetensors weights, config.json, tokenizer.json and the optional files listed in [resources.py](../aop/resources.py). Multiple weight files require an index whose shard names match the files. Symlinks contribute target bytes under the snapshot filename. Download metadata, nested caches, timestamps, absolute paths and README files do not enter the digest. This checks file identity, not tensor validity or the server's active file mapping. Ollama reports a separate tag digest and size. The two formats have different identities.

### Cache and resource evidence

Before each cold trial, independently verify eviction and type `ready`. The runner never unloads a model or changes server settings. For warm trials, leave the model loaded after the primer. A failed or invisible primer leaves primer_run_id null and excludes subsequent measurements.

Here cache state refers only to **model residency**. A completed request with a matching Ollama digest present after the request is cold if absent before, warm if present before. Missing or ambiguous observations leave the state null. An already resident model at a cold checkpoint produces a mismatch. A positive cached prompt count conflicts with a cold observation. Residency cannot establish KV reuse, OS page cache state or uninterrupted residency between probes.

resources_before and resources_after are timestamped outside client timing. swap_used_bytes is host swap in use from macOS vm.swapusage (rounded display units scaled by powers of 1024) or Linux SwapTotal minus SwapFree in KiB converted to bytes. Unavailable probes yield null. Ollama /api/ps supplies the matching model's reported size and context_length. The post-request values populate loaded_model_memory_bytes and observed_context_capacity. Treat size as a server estimate pending version-specific verification. It does not measure process RSS, GPU allocation or peak inference memory. No host memory value fills a model field.

### Telemetry and eligibility

Ollama uses the [existing chat mappings](ollama.md). oMLX maps usage.prompt_tokens and usage.completion_tokens to prompt_tokens and generated_tokens. The parser preserves numeric fields under usage, metrics and timings by dotted path, including unknown counters with safe identifier names. It excludes arbitrary text, arrays and credential-like paths to limit disclosure. Native time, rate, cached-token and peak-memory fields stay raw. Their units or boundaries have not been verified. Exact TTFT and TPOT remain null. Client latency and first visible content retain the [existing timing rules](offline-runner.md).

Use comparative_eligible for individual measured rows and metric_available for the selected metric. The controlled checks require a matching prompt count, positive output within budget, completion reason, model and version provenance, requested sampling controls, matching observed context and residency, serial execution and valid trial metadata. Sampling values are requests. Effective sampling remains unobserved.

Pass measured rows for one condition to `aop.scenario.comparable(rows)`. It validates each row and requires both pinned engines, complete unique iterations, stable per-engine identity, matching prompt hashes, actual input and output counts and matching requested settings. The conservative output rule excludes unequal early stops. oMLX cannot currently pass. Its adapter sends max_tokens, temperature and top_p. It has no verified control for context capacity, top-k or seed and no residency probe. Keep its results diagnostic until these gaps are resolved.

## Verification record and next steps

On branch feature/aop-v0.2.0-runner at baseline 79c505a, Python 3.12.13 passed all 58 tests, including 50 existing tests. A temporary Python audit hook blocked socket.connect, socket.getaddrinfo and socket.sendto and recorded zero attempts. Offline CLI validation reported seven attempts per engine. No live inference, service configuration changes, dependency installs or release operations took place.

Before drawing comparisons, complete these live checks in an authorized session.

1. Verify the active model paths, independently pin the MLX manifest, record engine versions and confirm the intended model family and quantizations. Recheck the artifacts after the series.
2. Calibrate the shared prompt with each engine's actual tokenizer and chat template. Check both reported counts against 1024. Version the prompt and scenario if the recipe changes. Keep unequal workloads separate.
3. Confirm /api/ps size units, digest matching and context reporting against the installed Ollama version. Establish equivalent oMLX residency evidence and verify effective sampling settings. Validate native timing boundaries, memory units and cached-token semantics before adding mappings.
4. Isolate other workloads, check swap and perform each cold preparation independently. Inspect the primer, all six measured rows per engine, failure flags and actual counts. Compare only complete eligible series for the same condition.

## Changed files

- `aop/__main__.py`, `aop/scenario.py` and `scenarios/serial-1024.json` implement CLI dispatch, planning, serial execution and series checks.
- `aop/resources.py`, `aop/ollama.py` and `aop/omlx.py` implement local verification, snapshots, residency probes and raw telemetry handling.
- `aop/schemas.py` defines the controlled contract and evidence checks.
- `tests/fixtures/omlx.sse` and `tests/test_scenario.py` add offline coverage.
- `docs/sprint-04.md` contains the operating instructions and this report.
