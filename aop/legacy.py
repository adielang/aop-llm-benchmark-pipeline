from decimal import Decimal, ROUND_HALF_UP

from .schemas import LEGACY_0_1_0, count, positive, rate, validate


def hundredths(value):
    # Match JavaScript toFixed(2) at exact halfway points.
    return float(Decimal.from_float(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def map_legacy(data):
    for key in ("context_capacity", "total_duration_ns", "prompt_eval_count",
                "prompt_eval_duration_ns", "eval_count", "eval_duration_ns",
                "model_size_bytes"):
        if not positive(data.get(key)):
            raise ValueError(key)
    if data.get("is_test") is not True or not count(data.get("load_duration_ns")):
        raise ValueError("Invalid test payload")
    row = {key: data.get(key) for key in LEGACY_0_1_0}
    row.update(
        batch_id=data.get("benchmark_batch"),
        benchmark_type="test",
        context_window=data["context_capacity"],
        prompt_tokens=data["prompt_eval_count"],
        generated_tokens=data["eval_count"],
        total_duration_ms=data["total_duration_ns"] / 1e6,
        load_duration_ms=data["load_duration_ns"] / 1e6,
        prompt_eval_duration_ms=data["prompt_eval_duration_ns"] / 1e6,
        eval_duration_ms=data["eval_duration_ns"] / 1e6,
        prompt_tokens_per_sec=hundredths(rate(data["prompt_eval_count"], data["prompt_eval_duration_ns"])),
        generation_tokens_per_sec=hundredths(rate(data["eval_count"], data["eval_duration_ns"])),
        model_size_gb=hundredths(data["model_size_bytes"] / 1e9),
    )
    validate(row, LEGACY_0_1_0)
    return row
