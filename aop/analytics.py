"""Validate a complete JSONL archive before emitting Sheets-ready JSON objects."""
import argparse
import json
from pathlib import Path

from . import schemas as s
from .legacy import map_legacy
from .scenario import primer_matches

VERSION = "0.2.0"
CURRENT = (s.CONTROLLED, "0.4.3")
VERSIONS = ("0.2.1", "0.3.0", "0.3.1", "0.4.0", *CURRENT)
FIELDS = dict.fromkeys((*s.EXTENDED_0_4_3, *s.LEGACY_0_1_0))
SNAPSHOTS = {f"{phase}_{key}": (f"resources_{phase}", key)
             for phase in ("before", "after") for key in s.SNAPSHOT}
USAGE = {f"omlx_{key}": ("normalized_usage", key)
         for key, _ in s.USAGE_FIELDS.values()}
PROJECTIONS = SNAPSHOTS | USAGE
COLUMNS = ("run_id", "analytics_version", "record_format", "measurement_class",
           "analytics_exclusions", "formal_cross_engine_eligible",
           *(key for key in FIELDS if key != "run_id"), *PROJECTIONS)
LEGACY_INPUT = (set(s.LEGACY_0_1_0) - {
    "batch_id", "benchmark_type", "context_window", "prompt_tokens", "generated_tokens",
    "total_duration_ms", "load_duration_ms", "prompt_eval_duration_ms", "eval_duration_ms",
    "prompt_tokens_per_sec", "generation_tokens_per_sec", "model_size_gb",
}) | {"benchmark_batch", "is_test", "context_capacity", "prompt_eval_count", "eval_count",
      "total_duration_ns", "load_duration_ns", "prompt_eval_duration_ns", "eval_duration_ns",
      "model_size_bytes"}


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def validate_record(data):
    if not isinstance(data, dict):
        raise ValueError("Expected object")
    version = data.get("schema_version")
    if version in VERSIONS:
        s.validate_extended(data)
        return data, "extended"
    if version not in (None, "0.1.0"):
        raise ValueError("Unsupported version")
    if "is_test" in data and data.keys() <= LEGACY_INPUT:
        return map_legacy(data), "legacy_payload"
    s.validate(data, s.LEGACY_0_1_0)
    return data, "legacy_row"


def classify(row, primers):
    if row.get("warm_up") is True:
        return "warm_up", ["warm_up"]
    if row.get("purpose") != "comparative" or row.get("source") != "live":
        return "diagnostic", ["diagnostic"]
    if row["schema_version"] not in CURRENT:
        return "excluded", ["historical_contract"]
    reasons = list(row["comparative_reasons"])
    if row["requested_cache_state"] == "warm":
        primer = primers.get(row["primer_run_id"])
        if not primer or not primer_matches(primer, row):
            reasons.append("invalid_archive_primer")
    return ("excluded" if reasons else "eligible"), reasons


def map_row(row, kind, primers):
    category, reasons = classify(row, primers)
    values = dict(row, analytics_version=VERSION, record_format=kind,
                  measurement_class=category, analytics_exclusions=reasons,
                  formal_cross_engine_eligible=False)
    for column, (parent, field) in PROJECTIONS.items():
        values[column] = row.get(parent, {}).get(field)
    result = {}
    for key in COLUMNS:
        value = values.get(key)
        if isinstance(value, (list, dict)):
            value = encode(value)
        if isinstance(value, str):
            if len(value.encode("utf-16-le")) > 100000 or "\x00" in value:
                raise ValueError("Invalid cell")
        result[key] = value
    return result


def ingest(lines):
    seen, primers, rows = set(), {}, []
    for line_no, line in enumerate(lines, 1):
        try:
            if isinstance(line, bytes):
                line = line.decode("utf-8")
            data = json.loads(line, object_pairs_hook=unique_object)
            row, kind = validate_record(data)
            run_id = row["run_id"]
            if run_id in seen:
                raise ValueError("Duplicate run_id")
            seen.add(run_id)
            rows.append(map_row(row, kind, primers))
            if row["schema_version"] in CURRENT and row["warm_up"]:
                primers[run_id] = row
        except (ValueError, ArithmeticError, RecursionError) as exc:
            reason = "duplicate run_id" if str(exc) == "Duplicate run_id" else "invalid record"
            raise ValueError(f"line {line_no}: {reason}") from None
    if not rows:
        raise ValueError("Empty archive")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        with args.archive.open("rb") as source:
            rows = ingest(source)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    for row in rows:
        print(json.dumps(row, allow_nan=False))


if __name__ == "__main__":
    main()
