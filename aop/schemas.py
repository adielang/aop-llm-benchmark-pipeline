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


CONFIG = {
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

TELEMETRY = {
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
    **CONFIG,
    **TELEMETRY,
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
    comparative = reasons.copy()
    if row["purpose"] != "comparative":
        comparative.append("diagnostic")
    for field in ("scenario_id", "prompt_id", "trial_iteration", "engine_version",
                  "model_fingerprint", "fingerprint_source", "requested_context_capacity",
                  "requested_max_output_tokens", "requested_temperature", "requested_top_p",
                  "requested_top_k", "requested_seed"):
        if row[field] is None:
            comparative.append("missing_" + field)
    if not row["artifact_size_bytes"]:
        comparative.append("missing_artifact_size")
    if row["requested_cache_state"] not in ("cold", "warm"):
        comparative.append("unspecified_cache_plan")
    if row["requested_concurrency"] != 1:
        comparative.append("unsupported_concurrency")
    if not ollama or not fullmatch(r"(?:sha256:)?[a-f0-9]{64}", row["model_fingerprint"] or ""):
        comparative.append("unverified_model")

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
    source = "simulated_end" if row["source"] == "simulated" else "adapter_end"
    return {
        **rates,
        "native_source": "ollama:/api/chat.done" if ollama and not failed else None,
        "comparative_eligible": not comparative,
        "comparative_reasons": comparative,
        "metric_available": available,
        "benchmark_eligible": not reasons,
        "eligibility_reasons": reasons,
        "token_count_source": {
            key: (native if ollama else source) if row[key] is not None else None
            for key, native in (("prompt_tokens", "prompt_eval_count"), ("generated_tokens", "eval_count"))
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
    validate(row, EXTENDED_0_2_1)
    failed = row["status"] == "failed"
    if failed != (row["error"] is not None):
        raise ValueError("Inconsistent error status")
    first, interval = row["first_visible_content_ms"], row["client_generation_ms"]
    if failed and (interval is not None or any(row[k] is not None for k in TELEMETRY)):
        raise ValueError("Incomplete attempt contains final telemetry")
    if not failed and first is not None and interval is None:
        raise ValueError("Missing content interval")
    if interval is not None and first is None:
        raise ValueError("Missing first content time")
    if first is not None and (first + (interval or 0) > row["client_latency_ms"] + 1e-8):
        raise ValueError("Invalid client timing")
    if any(row[k] != v for k, v in metrics(row).items()):
        raise ValueError("Inconsistent derived metrics")
