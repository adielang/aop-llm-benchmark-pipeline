"""Closed result contracts. Field order is significant for legacy export."""
from datetime import datetime, timedelta
from math import isfinite
from re import fullmatch


def string(x):
    return isinstance(x, str) and bool(x.strip())


def count(x):
    return type(x) is int and 0 <= x <= 2**53 - 1


def positive(x):
    return count(x) and x > 0


def number(x):
    return type(x) in (int, float) and 0 <= x <= 1e308 and isfinite(x)


def optional(check):
    return lambda x: x is None or check(x)


def validate(row, schema):
    if not isinstance(row, dict) or row.keys() != schema.keys():
        raise ValueError("Unexpected or missing fields")
    for name, check in schema.items():
        if not check(row[name]):
            raise ValueError(f"Invalid {name}")


LEGACY_0_1_0 = {
    "run_id": string,
    "batch_id": string,
    "benchmark_type": lambda x: x == "test",
    "timestamp_utc": optional(string),
    "model": string,
    "context_window": positive,
    "prompt_tokens": positive,
    "generated_tokens": positive,
    "total_duration_ms": number,
    "load_duration_ms": number,
    "prompt_eval_duration_ms": number,
    "eval_duration_ms": number,
    "prompt_tokens_per_sec": number,
    "generation_tokens_per_sec": number,
    "model_size_gb": number,
    "gpu_allocation_pct": optional(lambda x: number(x) and x <= 100),
    "swap_before_mb": optional(number),
    "swap_after_mb": optional(number),
    "status": lambda x: x == "completed",
    "done_reason": optional(string),
    "schema_version": optional(string),
}

def utc_timestamp(value):
    if not string(value):
        return False
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return False
    return parsed.utcoffset() == timedelta(0) and parsed.isoformat() == value


CONFIG_021 = {
    "experiment_id": string,
    "scenario_id": optional(string),
    "prompt_id": optional(string),
    "requested_context_capacity": optional(positive),
    "requested_max_output_tokens": optional(positive),
    "requested_temperature": optional(number),
    "requested_top_p": optional(lambda x: number(x) and 0 < x <= 1),
    "requested_top_k": optional(count),
    "requested_seed": optional(count),
    "warm_up": optional(lambda x: type(x) is bool),
    "requested_concurrency": optional(positive),
    "requested_cache_state": optional(lambda x: x in ("cold", "warm", "unknown")),
    "trial_iteration": optional(positive),
    "run_id": string,
    "engine": string,
    "model": string,
    "engine_version": optional(string),
    "model_fingerprint": optional(string),
    "artifact_size_bytes": optional(count),
    "purpose": lambda x: x in ("diagnostic", "comparative"),
    "fingerprint_source": optional(lambda x: x == "ollama:/api/tags.digest"),
    "model_format": optional(string),
    "quantization": optional(string),
}

TELEMETRY_021 = {
    "prompt_tokens": optional(count),
    "generated_tokens": optional(count),
    "prompt_eval_ns": optional(count),
    "generation_ns": optional(count),
    "loaded_model_memory_bytes": optional(count),
    "peak_inference_memory_bytes": optional(count),
    "total_duration_ns": optional(count),
    "load_duration_ns": optional(count),
    "prompt_eval_cached_count": optional(count),
    "done_reason": optional(lambda x: x in ("stop", "length", "load", "unload")),
}

EXTENDED_0_2_1 = {
    **CONFIG_021,
    **TELEMETRY_021,
    "schema_version": lambda x: x == "0.2.1",
    "source": lambda x: x in ("simulated", "live"),
    "status": lambda x: x in ("completed", "failed"),
    "error": optional(string),
    "client_clock": lambda x: x in ("monotonic_ns", "injected_ns"),
    "timestamp_utc": utc_timestamp,
    "prompt_sha256": lambda x: string(x) and fullmatch("[0-9a-f]{64}", x),
    **{f"observed_{name}": lambda x: x is None for name in (
        "context_capacity", "max_output_tokens", "temperature", "top_p", "top_k", "seed"
    )},
    "comparative_eligible": lambda x: type(x) is bool,
    "comparative_reasons": lambda x: isinstance(x, list),
    "native_source": optional(lambda x: x == "ollama:/api/chat.done"),
    "observed_cache_state": lambda x: x is None,
    "first_visible_content_ms": optional(number),
    "timing_boundaries": lambda x: isinstance(x, dict),
    "timing_quality": string,
    "token_count_source": lambda x: isinstance(x, dict),
    "token_alignment": string,
    "client_rate_quality": string,
    "benchmark_eligible": lambda x: type(x) is bool,
    "eligibility_reasons": lambda x: isinstance(x, list),
    "metric_available": lambda x: isinstance(x, dict) and all(type(v) is bool for v in x.values()),
    "ttft_ms": optional(number),
    "client_generation_ms": optional(number),
    "client_latency_ms": number,
    "tpot_ms": optional(number),
    "client_generation_tokens_per_sec": optional(number),
    "engine_prompt_tokens_per_sec": optional(number),
    "engine_generation_tokens_per_sec": optional(number),
}


CONFIG = {
    **CONFIG_021,
    "engine_version_source": optional(lambda x: x in ("ollama:/api/version", "operator")),
    "fingerprint_source": optional(lambda x: x in ("ollama:/api/tags.digest", "operator:sha256")),
}

# Retain field paths and original numeric values. A suffix alone cannot establish
# whether a duration covers prefill, decode, queueing or the entire request.
NATIVE_FIELDS = {
    "prompt_tokens", "completion_tokens", "total_tokens", "cached_tokens",
    "prompt_tokens_details.cached_tokens", "completion_tokens_details.reasoning_tokens",
    "cache_read_tokens", "cache_creation_tokens", "cache_hit_tokens",
    "prompt_tps", "generation_tps", "tokens_per_second", "peak_memory", "peak_memory_gb",
    "prompt_tokens_per_second", "completion_tokens_per_second", "generation_tokens_per_second",
    "prompt_ms", "predicted_ms", "prompt_per_second", "predicted_per_second",
} | {name + suffix for name in (
    "prompt_time", "generation_time", "completion_time", "total_time", "ttft",
    "time_to_first_token", "prompt_eval_duration", "generation_duration", "total_duration",
    "prefill_time", "decode_time",
) for suffix in ("", "_s", "_ms", "_ns")}

NATIVE_PATHS = {prefix + name for prefix in ("usage.", "timings.", "usage.timings.", "metrics.")
                for name in NATIVE_FIELDS}


def raw_path(path):
    return (isinstance(path, str)
            and fullmatch(r"(usage|metrics|timings)(?:\.[A-Za-z_][A-Za-z_0-9]{0,63})+", path)
            and not any(word in path.lower() for word in ("secret", "key", "authorization", "password", "credential")))


def native_values(values):
    if not isinstance(values, dict):
        return False
    prompt = values.get("usage.prompt_tokens")
    completion = values.get("usage.completion_tokens")
    total = values.get("usage.total_tokens")
    if all(count(v) for v in (prompt, completion, total)) and prompt + completion != total:
        return False
    cached = values.get("usage.prompt_tokens_details.cached_tokens")
    if count(prompt) and count(cached) and cached > prompt:
        return False
    return all(
        (count(v) if path.endswith("tokens") else number(v)) if path in NATIVE_PATHS
        else raw_path(path) and type(v) in (int, float) and -1e308 <= v <= 1e308
        for path, v in values.items())


TELEMETRY = {**TELEMETRY_021, "native_telemetry": optional(native_values)}
EXTENDED_0_3_0 = {
    **EXTENDED_0_2_1, **CONFIG, **TELEMETRY,
    "schema_version": lambda x: x == "0.3.0",
    "native_source": optional(lambda x: x in ("ollama:/api/chat.done", "omlx:/v1/chat/completions")),
    "unsupported_settings": lambda x: isinstance(x, list),
}


SNAPSHOT = {
    "timestamp_utc": utc_timestamp,
    "swap_used_bytes": optional(count),
    "resident": optional(lambda x: type(x) is bool),
    "loaded_model_memory_bytes": optional(positive),
    "context_capacity": optional(positive),
}
MLX_SOURCE = "local:mlx-manifest-sha256-v1"
EXTENDED_0_4_0 = {
    **EXTENDED_0_3_0,
    "schema_version": lambda x: x == "0.4.0",
    "fingerprint_source": optional(lambda x: x in ("ollama:/api/tags.digest", MLX_SOURCE)),
    "target_prompt_tokens": positive,
    "repetitions": positive,
    "primer_run_id": optional(string),
    "resources_before": lambda x: isinstance(x, dict),
    "resources_after": lambda x: isinstance(x, dict),
    "observed_cache_state": optional(lambda x: x in ("cold", "warm")),
    "observed_context_capacity": optional(positive),
}


CONTROLLED = "0.4.1"
EXTENDED_0_4_1 = {
    **EXTENDED_0_4_0,
    "schema_version": lambda x: x == CONTROLLED,
    "min_output_tokens": positive,
    "observed_model_residency": EXTENDED_0_4_0["observed_cache_state"],
    "observed_cache_state": lambda x: x is None,
    "prompt_kv_cache_state": lambda x: x is None,
    "local_manifest_pin_matched": optional(lambda x: x is True),
    "active_model_verified": lambda x: type(x) is bool,
    "metric_eligible": EXTENDED_0_4_0["metric_available"],
}


OMLX_FIELDS = {
    "engine": lambda x: x == "omlx",
    "source": lambda x: x == "live",
    "reported_context_capacity": optional(positive),
    "normalized_usage": lambda x: isinstance(x, dict) and all(number(v) for v in x.values()),
    "usage_boundaries": lambda x: isinstance(x, dict),
}
EXTENDED_0_3_1 = {**EXTENDED_0_3_0, **OMLX_FIELDS, "schema_version": lambda x: x == "0.3.1"}
EXTENDED_0_4_3 = {**EXTENDED_0_4_1, **OMLX_FIELDS, "schema_version": lambda x: x == "0.4.3"}

# Installed oMLX 0.8.5 server.py, streaming chat usage only.
USAGE_FIELDS = {
    "time_to_first_token": ("model_ttft_ms", "stream_start_to_first_model_token"),
    "time_to_first_visible_token": ("visible_ttft_ms", "stream_start_to_first_visible_delta"),
    "prompt_eval_duration": ("prompt_eval_ms", "stream_start_to_first_model_token_or_end"),
    "generation_duration": ("generation_ms", "first_model_token_or_stream_start_to_end"),
    "total_time": ("total_ms", "stream_start_to_generation_end"),
    "model_load_duration": ("model_load_ms", "engine_acquisition_over_one_second"),
    "prompt_tokens_per_second": ("prompt_tokens_per_sec", "uncached_prompt_tokens_per_prompt_eval_second"),
    "generation_tokens_per_second": ("generation_tokens_per_sec", "completion_tokens_per_generation_second"),
}


def validate_usage(raw):
    for field in USAGE_FIELDS:
        value = raw.get("usage." + field)
        if value is not None and (not number(value) or value > 1e305):
            raise ValueError("Invalid native usage")


def normalized_usage(row):
    raw = row["native_telemetry"] or {}
    validate_usage(raw)
    values, boundaries = {}, {}
    if row["engine_version"] == "0.8.5":
        for field, (key, boundary) in USAGE_FIELDS.items():
            value = raw.get("usage." + field)
            if value is not None:
                values[key] = round(value * 1000, 9) if key.endswith("_ms") else value
                boundaries[key] = boundary
    return dict(normalized_usage=values, usage_boundaries=boundaries,
                prompt_eval_cached_count=raw.get("usage.prompt_tokens_details.cached_tokens"))


def observations(row):
    before, after = row["resources_before"], row["resources_after"]
    state = None
    if row["status"] == "completed" and after["resident"] is True:
        if before["resident"] is False:
            state = "cold"
        elif before["resident"] is True:
            state = "warm"
    result = dict(observed_cache_state=state, observed_context_capacity=(None if row["schema_version"] == "0.4.3"
                                                else after["context_capacity"]),
                  loaded_model_memory_bytes=after["loaded_model_memory_bytes"])
    if row["schema_version"] in (CONTROLLED, "0.4.3"):
        result.update(observed_model_residency=state, observed_cache_state=None,
                      prompt_kv_cache_state=None)
    return result


def controlled_reasons(row):
    reasons = []
    if row["engine"] == "ollama" and row["prompt_eval_cached_count"] is not None and (
            row["prompt_eval_cached_count"] > (row["prompt_tokens"] or 0)
            or row["observed_cache_state"] == "cold" and row["prompt_eval_cached_count"] > 0):
        reasons.append("conflicting_cache_evidence")
    if row["prompt_tokens"] != row["target_prompt_tokens"]:
        reasons.append("prompt_target_mismatch")
    budget = row["requested_max_output_tokens"]
    if not budget or not row["generated_tokens"] or row["generated_tokens"] > budget:
        reasons.append("invalid_output_count")
    if row["done_reason"] not in ("stop", "length"):
        reasons.append("unverified_completion")
    capacity = row["requested_context_capacity"]
    if not capacity or row["observed_context_capacity"] != capacity or (
            row["target_prompt_tokens"] + (budget or 0) > capacity):
        reasons.append("unverified_context")
    residency = row.get("observed_model_residency", row["observed_cache_state"])
    if not residency or residency != row["requested_cache_state"]:
        reasons.append("unverified_cache_condition")
    if not row["trial_iteration"] or row["trial_iteration"] > row["repetitions"]:
        reasons.append("invalid_iteration")
    if row["requested_cache_state"] == "warm" and not row["warm_up"] and (
            not row["primer_run_id"] or row["primer_run_id"] == row["run_id"]):
        reasons.append("missing_primer")
    return reasons


def rate(tokens, duration_ns):
    if tokens is not None and duration_ns:
        return tokens / (duration_ns / 1e9)


def metrics(row):
    first = row["first_visible_content_ms"]
    n = row["generated_tokens"]
    failed = row["status"] == "failed"
    reasons = []
    if failed:
        reasons.append("incomplete_stream")
    elif first is None:
        reasons.append("no_visible_content")
    if n is None:
        reasons.append("missing_output_usage")
    elif first is None and n > 0:
        reasons.append("usage_without_content")
    elif first is not None and n == 0:
        reasons.append("content_without_usage_count")
    if row["source"] == "simulated":
        reasons.append("simulated")
    if row["client_clock"] == "injected_ns":
        reasons.append("injected_clock")
    if row["warm_up"] is not False:
        reasons.append("warm_up" if row["warm_up"] else "unknown_warm_up")
    if row["client_latency_ms"] == 0:
        reasons.append("zero_latency")

    ollama = row["engine"] == "ollama" and row["source"] == "live"
    revised = row["schema_version"] in (CONTROLLED, "0.4.3")
    controlled = revised or row["schema_version"] == "0.4.0"
    enhanced = row["schema_version"] in ("0.3.1", "0.4.3")
    current = enhanced or controlled or row["schema_version"] == "0.3.0"
    omlx = current and row["engine"] == "omlx" and row["source"] == "live"
    unmapped = ("context_capacity",) if enhanced else ("context_capacity", "top_k", "seed")
    unsupported = [k for k in unmapped
                   if omlx and row["requested_" + k] is not None]
    if revised:
        for phase in ("before", "after"):
            swap = row["resources_" + phase]["swap_used_bytes"]
            if swap is None:
                reasons.append("missing_swap_" + phase)
            elif swap != 0:
                reasons.append("nonzero_swap_" + phase)
        if (n or 0) < row["min_output_tokens"]:
            reasons.append("insufficient_output_tokens")
    comparative = reasons.copy()
    if controlled:
        comparative.extend(controlled_reasons(row))
    if unsupported:
        comparative.append("unsupported_settings")
    if omlx and row["prompt_tokens"] is None:
        comparative.append("missing_prompt_usage")
    if current and row["engine_version_source"] != ("operator" if omlx else "ollama:/api/version"):
        comparative.append("missing_version_provenance")
    if row["purpose"] != "comparative":
        comparative.append("diagnostic")
    for field in ("scenario_id", "prompt_id", "trial_iteration", "engine_version",
                  "model_fingerprint", "fingerprint_source", "requested_context_capacity",
                  "requested_max_output_tokens", "requested_temperature", "requested_top_p",
                  "requested_top_k", "requested_seed"):
        if omlx and not enhanced and field in ("requested_context_capacity", "requested_top_k", "requested_seed"):
            continue
        if row[field] is None:
            comparative.append("missing_" + field)
    if not row["artifact_size_bytes"]:
        comparative.append("missing_artifact_size")
    if row["requested_cache_state"] not in ("cold", "warm"):
        comparative.append("unspecified_cache_plan")
    if row["requested_concurrency"] != 1:
        comparative.append("unsupported_concurrency")
    identity = (ollama and (not current or row["fingerprint_source"] == "ollama:/api/tags.digest")
                or omlx and row["fingerprint_source"] == (MLX_SOURCE if controlled else "operator:sha256"))
    if not identity or not fullmatch(r"(?:sha256:)?[a-f0-9]{64}", row["model_fingerprint"] or ""):
        comparative.append("unverified_model")

    if enhanced:
        comparative.append("unverified_effective_settings")
        if not revised:
            comparative.append("unverified_active_model")
            reasons = comparative.copy()
    if revised:
        active = bool(ollama and identity and row["resources_after"]["resident"] is True
                      and fullmatch(r"(?:sha256:)?[a-f0-9]{64}", row["model_fingerprint"] or ""))
        if not active:
            comparative.append("unverified_active_model")
        if omlx and not row["local_manifest_pin_matched"]:
            comparative.append("unpinned_local_manifest")
        if row["requested_cache_state"] == "cold" and row["primer_run_id"] is not None:
            comparative.append("unexpected_primer")
        reasons = comparative.copy()

    # Text deltas expose neither tokenizer boundaries nor visible token counts.
    rates = {
        "ttft_ms": None,
        "tpot_ms": None,
        "client_generation_tokens_per_sec": None,
        "engine_prompt_tokens_per_sec": None if ollama else rate(row["prompt_tokens"] or None, row["prompt_eval_ns"]),
        "engine_generation_tokens_per_sec": rate(n or None, row["generation_ns"]),
    }
    available = {key: value is not None for key, value in rates.items()}
    available.update(client_latency_ms=True, first_visible_content_ms=first is not None,
                     client_generation_ms=row["client_generation_ms"] is not None)
    if revised:
        eligible = {k: present and not reasons for k, present in available.items()}
        if not row["client_generation_ms"]:
            eligible["client_generation_ms"] = False
    source = "simulated_end" if row["source"] == "simulated" else "adapter_end"
    native_source = None
    token_sources = (source, source)
    if ollama:
        native_source = None if failed else "ollama:/api/chat.done"
        token_sources = ("prompt_eval_count", "eval_count")
    elif omlx:
        if row["native_telemetry"] is not None:
            native_source = "omlx:/v1/chat/completions"
        token_sources = ("usage.prompt_tokens", "usage.completion_tokens")
    return {
        **rates,
        **(normalized_usage(row) if enhanced else {}),
        **({"active_model_verified": active,
            "metric_eligible": eligible}
           if revised else {}),
        **({"unsupported_settings": unsupported} if current else {}),
        "native_source": native_source,
        "comparative_eligible": not comparative,
        "comparative_reasons": comparative,
        "metric_available": available,
        "benchmark_eligible": not reasons,
        "eligibility_reasons": reasons,
        "token_count_source": {
            key: field if row[key] is not None else None
            for key, field in zip(("prompt_tokens", "generated_tokens"), token_sources)
        },
        "token_alignment": "unknown" if first is not None and n else "unavailable",
        "timing_quality": "partial" if failed else "content_delivery" if first is not None else "latency_only",
        "timing_boundaries": {
            "client_latency_ms": "request_start_to_stream_exit",
            "first_visible_content_ms": "request_start_to_first_nonempty_delta",
            "client_generation_ms": "first_to_last_nonempty_delta",
        },
        "client_rate_quality": "unavailable",
    }


def validate_extended(row):
    version = row.get("schema_version") if isinstance(row, dict) else None
    current = version in ("0.3.0", "0.3.1")
    revised = version in (CONTROLLED, "0.4.3")
    controlled = revised or version == "0.4.0"
    if controlled:
        validate(row, EXTENDED_0_4_3 if version == "0.4.3" else
                 EXTENDED_0_4_1 if revised else EXTENDED_0_4_0)
        if revised and row["local_manifest_pin_matched"] and (
                row["fingerprint_source"] != MLX_SOURCE or not row["model_fingerprint"]):
            raise ValueError("Missing local manifest")
        current = True
        for snapshot in (row["resources_before"], row["resources_after"]):
            validate(snapshot, SNAPSHOT)
            if version == "0.4.3":
                if snapshot["loaded_model_memory_bytes"] is not None:
                    raise ValueError("Unverified oMLX memory")
                continue
            if row["engine"] != "ollama" and snapshot["resident"] is not None:
                raise ValueError("Unsupported residency probe")
            if snapshot["resident"] is not True and any(snapshot[k] is not None for k in
                    ("loaded_model_memory_bytes", "context_capacity")):
                raise ValueError("Missing residency evidence")
        if any(row[k] != v for k, v in observations(row).items()):
            raise ValueError("Inconsistent resource evidence")
    else:
        validate(row, EXTENDED_0_3_1 if version == "0.3.1" else
                 EXTENDED_0_3_0 if current else EXTENDED_0_2_1)
    if current:
        for field, allowed in (
            ("engine_version_source", {"ollama": "ollama:/api/version", "omlx": "operator"}),
            ("fingerprint_source", {"ollama": "ollama:/api/tags.digest", "omlx": MLX_SOURCE if controlled else "operator:sha256"}),
        ):
            if row[field] is not None and row[field] != allowed.get(row["engine"]):
                raise ValueError("Inconsistent metadata provenance")
        raw = row["native_telemetry"]
        if row["engine"] == "omlx" and row["source"] == "live":
            if any(row[k] is not None for k in TELEMETRY_021
                   if k not in ("prompt_tokens", "generated_tokens", "done_reason")
                   and not (version in ("0.3.1", "0.4.3") and k == "prompt_eval_cached_count")):
                raise ValueError("Unverified oMLX telemetry")
            if (row["prompt_tokens"] != (raw or {}).get("usage.prompt_tokens")
                    or row["generated_tokens"] != (raw or {}).get("usage.completion_tokens")):
                raise ValueError("Inconsistent usage")
        elif raw is not None:
            raise ValueError("Unexpected oMLX telemetry")
    failed = row["status"] == "failed"
    if failed != (row["error"] is not None):
        raise ValueError("Inconsistent error status")
    first, interval = row["first_visible_content_ms"], row["client_generation_ms"]
    terminal_fields = TELEMETRY.keys() & row.keys()
    if controlled:
        terminal_fields.discard("loaded_model_memory_bytes")
    if failed and (interval is not None or any(row[k] is not None for k in terminal_fields)):
        raise ValueError("Incomplete attempt contains final telemetry")
    if not failed and first is not None and interval is None:
        raise ValueError("Missing content interval")
    if interval is not None and first is None:
        raise ValueError("Missing first content time")
    if first is not None and (first + (interval or 0) > row["client_latency_ms"] + 1e-8):
        raise ValueError("Invalid client timing")
    if any(row[k] != v for k, v in metrics(row).items()):
        raise ValueError("Inconsistent derived metrics")
