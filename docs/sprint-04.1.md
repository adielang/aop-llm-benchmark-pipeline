# AOP v0.2.0 Sprint 04.1 engineering report

Baseline `79c505a` includes neither the uncommitted Sprint 04 implementation nor this remediation. Review the working tree. The offline tests exercise the decision rules with fixtures. **Cross-engine performance comparisons remain blocked.** No live inference, benchmark, service change or dependency installation was part of this review.

## Controlled results

The runner writes schema 0.4.1. The 0.4.0 reader preserves the historical meaning of observed_cache_state and the original eligibility calculations. Historical rows cannot enter the new comparison gate. Earlier smoke, simulation and legacy formats are unchanged.

- **CR-402** applies a zero-swap profile to all controlled measurements. Both resources_before.swap_used_bytes and resources_after.swap_used_bytes must equal zero. Missing and nonzero samples produce separate reasons for each phase. A failed probe stores null. Two zero samples cannot rule out transient swap between probes.
- **CR-403** requires a preceding warm-up record. The runner links completed, visible primers with positive output and a stop or length finish. The archive check resolves the unique ID again, checks engine, experiment, model, fingerprint and source, version, scenario, prompt ID and hash, target and requested controls. The primer must precede the measurement in file order and finish by its start according to the UTC start and client duration, allowing one microsecond for clock precision. A missing or invalid link blocks the series. Primers never count as measurements.
- **CR-404** retains requested_cache_state as the model residency plan. observed_model_residency records cold or warm only for a completed request with a matching digest resident afterward and known residency beforehand. observed_cache_state and prompt_kv_cache_state stay null. Preserve Ollama's prompt_eval_cached_count separately. A count above the prompt total fails validation for comparison. A positive count alone says nothing about whether the model was resident before the request.
- **CR-405** keeps the local MLX manifest digest and size. local_manifest_pin_matched is true after a successful pin check and null without one. A mismatch stops discovery. Neither the local digest nor a matching model name proves which files oMLX served. active_model_verified remains false for oMLX. For Ollama this flag means the tag digest matched a resident model after the request. That observation cannot prove uninterrupted residency.
- **CR-406** sets min_output_tokens to 64 for the 128-token budget. Plans may specify any integer from one through the budget. Older plans default to the smaller of 64 and the budget. Short completions remain in JSONL with insufficient_output_tokens. The floor applies to performance measurements, including latency, and does not qualify or disqualify a primer.

benchmark_eligible and comparative_eligible report row-level checks for this profile. eligibility_reasons and comparative_reasons explain exclusions. metric_available indicates recorded values even for diagnostic rows. metric_eligible additionally requires the benchmark checks. A zero first-to-last content interval remains available but cannot qualify for duration comparisons. A valid latency observation can coexist with unavailable TTFT and TPOT.

Keep the original JSONL intact. Select one condition from both archives, retaining primers in order. Use `eligible_measurements(rows, metric)` to resolve links and reject any ineligible measurement. Use `comparable(rows, metric)` for the final decision, including complete repetitions, equal workloads and stable per-engine identity. Both default to client_latency_ms. A row flag alone cannot verify a reference. Invalid schema or inconsistent derived fields raise ValueError. An empty selection cannot pass.

## CR-401 · oMLX 0.8.5 diagnostic plan

The installed version is operator supplied. Offline evidence covers the adapter and fixtures only.

| Status | Scope |
| --- | --- |
| Supported by the adapter | Serial requests, model selection, streaming and usage requests. max_output_tokens maps to max_tokens. temperature and top_p pass through. |
| Unsupported by the adapter | Per-request context_capacity, top_k and seed. The adapter omits them and records unsupported_settings. Server support remains unknown. |
| Unverified on the installed server | Effective output cap and sampling values, context capacity, active artifact mapping, residency, KV reuse, native timing boundaries, throughput and memory units. Numeric extensions remain raw. |

For a separately authorized diagnostic session, keep the service configuration fixed.

1. Record the installed build and inspect its local request schema and handler code. Trace each field through defaults and overrides to the generation call. Record file and line references. Distinguish explicit rejection from ignored input.
2. Check the model listing against read-only loader evidence for the active snapshot and digest. Compare with an independently pinned local manifest before and after diagnostics. Leave identity unverified if the mapping is unavailable.
3. Use a fixed short prompt and serial diagnostic requests. Vary one setting at a time against a control. Check output limits against usage and finish reason. Require effective settings from server traces or equivalent evidence for sampling, seed and context. HTTP success or repeated text alone cannot establish support.
4. Check residency independently of cached-token counters. Compare repeated and changed prefixes with documented counter definitions. Verify timer boundaries and units against the installed implementation. Retain sanitized request fields, outcomes and evidence references only. Never archive authorization headers or keys.
5. Classify each control as verified, rejected or unresolved. Keep unresolved controls excluded pending a reviewed adapter change and regression fixtures.

## CR-407 · Evidence archive

From the repository root, use the reviewed file list to include untracked Sprint files, scenarios, the unchanged workflow template, fixtures, source, documentation and reference assets. Exclude local results, credentials, environment files, model weights and Git metadata. Review the inventory before sharing. Store the test log and checksums alongside the source in the archive.

```sh
set -eu
stage=$(mktemp -d)
mkdir "$stage/source"
COPYFILE_DISABLE=1 tar -cf "$stage/files.tar" -T docs/review-files.txt
tar -xf "$stage/files.tar" -C "$stage/source"
git rev-parse HEAD > "$stage/baseline.txt"
git status --short --untracked-files=all > "$stage/status.txt"
(cd "$stage/source" && python3.12 -B -m unittest discover -v &&
  python3.12 -B -m aop scenario scenarios/serial-1024.json) > "$stage/offline.log" 2>&1
(cd "$stage/source" && xargs shasum -a 256 < docs/review-files.txt) > "$stage/SHA256SUMS"
COPYFILE_DISABLE=1 tar -czf "$stage/review.tar.gz" -C "$stage" source baseline.txt status.txt offline.log SHA256SUMS
tar -tzf "$stage/review.tar.gz"
shasum -a 256 "$stage/review.tar.gz"
```

After extraction, run `shasum -a 256 -c ../SHA256SUMS` inside source. Compare the file list with docs/review-files.txt. The archive is a working-tree snapshot. Its baseline ID alone cannot reproduce the changes.

## Offline verification

Python 3.12 passed 66 of 66 tests. An audit hook recorded zero socket.connect, socket.getaddrinfo or socket.sendto attempts. The suite retains 58 Sprint 04 tests and adds eight integrity tests in tests/test_integrity.py. The successful stub now emits 64 tokens. The invalid cache-count fixture uses 1025 against a 1024-token prompt. Separate tests cover shorter output and positive cached counts with cold residency. The scenario still schedules seven attempts per engine. No performance measurements were collected.
