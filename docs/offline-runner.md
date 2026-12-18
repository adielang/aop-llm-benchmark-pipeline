# Offline runner

See [Ollama smoke validation](ollama.md) for the live adapter and schema changes.

Run these commands from the repository root with Python 3.12. The runner uses the standard library. The full suite also uses Node.js 22 for offline workflow tests.

```sh
python3.12 -B -m unittest discover -v
python3.12 -B -m aop results/simulation.jsonl
```

The second command appends one simulated attempt with a fresh run ID. Its scripted clock gives 10 ms to first visible content, 20 ms between text deliveries and 35 ms total latency. These simulated values cannot establish engine performance.

## Contracts and provenance

`aop/schemas.py` includes the two early schemas described here. See [analytics](sprint-05.md) for later versions. Both require every key and reject extra fields. Optional values use JSON null.

- `LEGACY_0_1_0` describes the 21 columns in the [setup guide](setup-guide.md). `map_legacy` accepts completed test payloads and preserves the fixture's null schema version. The regression tests compare the release file hashes, embedded payload, column order and mapped values. They do not execute n8n.
- `EXTENDED_0_2_1` records one attempt per line. The caller supplies experiment and run IDs, engine and model identity, and any known version, fingerprint and artifact size. Use a distinct run ID for each retry. The adapter declares the source. The offline command uses the simulator.

Call `run(config, adapter, prompt, archive, clock)` to measure and append, or `measure` to return a dictionary without writing. The clock defaults to `time.monotonic_ns`. For repeatable tests, supply a callable returning nondecreasing integer nanoseconds at start, each nonempty text delta and stream exit.

## Experiment metadata

Use Config to identify the scenario and prompt and record the requested context capacity, maximum output tokens, temperature, top-p, top-k, seed, concurrency and cache state. Supply a one-based trial iteration and a boolean warm-up flag when known. Cache state accepts cold, warm, unknown or null. Unspecified settings remain null. The runner records requests only. It cannot verify effective settings, so observed context capacity and cache state remain null.

The runner hashes the exact UTF-8 prompt bytes with SHA-256 before timing. Whitespace and Unicode normalization affect the digest. The UTC start timestamp comes from the system clock even during scripted runs. Keep identifiers free of prompt and output text.

## Measurement rules

The adapter yields zero or more Delta events followed by exactly one End. Empty and role-only deltas carry no timing signal. Whitespace counts as content. The runner records the clock source, timing boundaries and timing quality on each row.

- first_visible_content_ms measures elapsed time from request start to the first nonempty text delivery.
- client_generation_ms spans the first and last nonempty deliveries on completed streams. A single delivery gives a zero span.
- client_latency_ms includes setup and final metadata through stream exhaustion or failure.
- ttft_ms, tpot_ms and client_generation_tokens_per_sec remain null. A delivery can contain multiple tokens or part of one. Aggregate usage may include hidden output. The current adapter contract cannot establish token boundaries or alignment, so it produces no client rate estimate.
- Simulated engine rates divide positive End counts by the corresponding positive reported durations in seconds. They describe reported usage, including any hidden tokens. Each count records its source independently. Loaded model memory and peak inference memory are independent byte counts.

## Selecting benchmark data

For formal comparisons, require comparative_eligible and the relevant metric_available flag before including a value in performance analysis. Availability alone includes diagnostic observations. Check comparative_reasons for exclusions. The underlying benchmark_eligible check still applies. Only completed live requests with the default monotonic clock, positive latency, visible output, positive output usage and explicit warm_up=false qualify. Missing prompt usage or engine durations affect their own rates independently. Group comparable trials by their experiment settings.

A stream can complete with no text, missing output usage or contradictory counts. These rows retain available measurements for diagnosis. Malformed events, premature EOF and adapter exceptions produce failed rows with elapsed time, any first visible delivery and the exception class. The runner discards incomplete final telemetry and omits prompts, output and exception messages.

Invalid configuration and archive errors propagate to the caller. JSONL assumes one writer and a complete previous line. It provides no locking, duplicate detection or crash recovery. Use a fresh archive for Sprint 1.1 because earlier Sprint 1 rows lack the required provenance fields.

## Sprint 1.1 regression changes

In test_multiple_tokens_and_delayed_end, the 10 ms observation moved from TTFT to first visible content. Exact TTFT, the former 20 ms TPOT and the former 50 tokens/s client rate are null because two deliveries and five reported tokens cannot establish token timing. The 80 ms delivery span, 120 ms latency and both engine rates remain unchanged.

The missing-usage and interruption tests now check first visible delivery at 2 ms and 5 ms respectively. The no-content and startup-failure tests check that this observation is absent. Exact TTFT remains unavailable in all four cases.
