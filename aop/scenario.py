"""Serial controlled trials. No transport is opened by scenario validation."""
import argparse
import getpass
import json
import warnings
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from . import ollama, omlx
from .resources import snapshot, verify_mlx
from .runner import Config, append_result, measure
from .schemas import CONFIG, CONTROLLED, metrics, observations, positive, string, validate, validate_extended

MODELS = {"ollama": ollama.MODEL, "omlx": omlx.MODEL}
SETTINGS = ("context_capacity", "max_output_tokens", "temperature", "top_p",
            "top_k", "seed", "concurrency")
SCENARIO = {
    "engines": lambda x: x == MODELS,
    "scenario_id": string, "prompt_id": string, "prompt": string, "instruction": string,
    "repeat": positive, "target_prompt_tokens": positive, "repetitions": positive,
    "cache_plan": lambda x: x in (["cold"], ["warm"], ["cold", "warm"]),
    **{k: lambda x, k=k: x is not None and CONFIG["requested_" + k](x) for k in SETTINGS},
}


def validate_scenario(plan):
    schema = SCENARIO
    if isinstance(plan, dict) and "min_output_tokens" in plan:
        schema = SCENARIO | {"min_output_tokens": positive}
    validate(plan, schema)
    if plan.get("min_output_tokens", 1) > plan["max_output_tokens"]:
        raise ValueError("Minimum output exceeds budget")
    if plan["concurrency"] != 1:
        raise ValueError("Only serial trials supported")
    if plan["target_prompt_tokens"] + plan["max_output_tokens"] > plan["context_capacity"]:
        raise ValueError("Target and budget exceed context")
    if len(plan["prompt"].encode()) * plan["repeat"] + len(plan["instruction"].encode()) > 1 << 20:
        raise ValueError("Prompt exceeds 1 MiB")


def trials(plan):
    validate_scenario(plan)
    for condition in plan["cache_plan"]:
        if condition == "warm":
            yield condition, True, 1
        for iteration in range(1, plan["repetitions"] + 1):
            yield condition, False, iteration


def execute(plan, engine, adapter, archive, *, version=None, directory=None, expected=None,
            prepare_cold=None, probe=snapshot):
    validate_scenario(plan)
    prompt = plan["prompt"] * plan["repeat"] + plan["instruction"]
    base = Config(str(uuid4()), str(uuid4()), engine, plan["engines"][engine],
                  scenario_id=plan["scenario_id"], prompt_id=plan["prompt_id"],
                  purpose="comparative", engine_version=version,
                  **{"requested_" + k: plan[k] for k in SETTINGS})
    artifact = verify_mlx(directory, expected) if engine == "omlx" else {}
    base = adapter.discover(base)
    primer = None
    for condition, warm_up, iteration in trials(plan):
        config = replace(base, run_id=str(uuid4()), requested_cache_state=condition,
                         warm_up=warm_up, trial_iteration=iteration)
        if condition == "cold":
            if prepare_cold is None:
                raise ValueError("Cold preparation required per trial")
            prepare_cold(iteration)
        before = probe(adapter, config)
        row = measure(config, adapter, prompt)
        after = probe(adapter, config)
        row.update(artifact)
        row.update(schema_version="0.4.3" if row["schema_version"] == "0.3.1" else CONTROLLED,
                   min_output_tokens=plan.get("min_output_tokens", min(64, plan["max_output_tokens"])),
                   local_manifest_pin_matched=True if artifact and expected is not None else None,
                   target_prompt_tokens=plan["target_prompt_tokens"],
                   repetitions=plan["repetitions"], primer_run_id=primer and primer["run_id"],
                   resources_before=before, resources_after=after)
        row.update(observations(row))
        if primer and not primer_matches(primer, row):
            row["primer_run_id"] = None
        row.update(metrics(row))
        if hasattr(adapter, "check_result"):
            adapter.check_result(row)
        append_result(archive, row)
        if warm_up and row["status"] == "completed" and row["first_visible_content_ms"] is not None:
            primer = row.copy()
        yield row


def primer_matches(primer, row):
    """Check a validated primer against the following measurement."""
    keys = ("engine", "experiment_id", "model", "model_fingerprint", "fingerprint_source",
            "engine_version", "scenario_id", "prompt_id", "prompt_sha256", "target_prompt_tokens",
            "requested_cache_state", *("requested_" + k for k in SETTINGS))
    if not (primer["warm_up"] is True and primer["primer_run_id"] is None
            and primer["run_id"] == row["primer_run_id"] != row["run_id"]
            and row["requested_cache_state"] == "warm" and row["warm_up"] is False
            and primer["trial_iteration"] == 1
            and primer["status"] == "completed" and primer["first_visible_content_ms"] is not None
            and primer["done_reason"] in ("stop", "length") and primer["generated_tokens"]
            and primer["source"] == "live" and primer["client_clock"] == "monotonic_ns"
            and all(primer[k] is not None and primer[k] == row[k] for k in keys)):
        return False
    elapsed = datetime.fromisoformat(row["timestamp_utc"]) - datetime.fromisoformat(primer["timestamp_utc"])
    return elapsed > timedelta(0) and elapsed.total_seconds() * 1000 + 0.001 >= primer["client_latency_ms"]


def eligible_measurements(rows, metric="client_latency_ms"):
    """Fail closed on incomplete evidence. Supply one condition in archive order."""
    records = {}
    measured = []
    for row in rows:
        validate_extended(row)
        if row["schema_version"] not in (CONTROLLED, "0.4.3") or row["run_id"] in records:
            return []
        if not row["warm_up"]:
            if not row["benchmark_eligible"] or not row["metric_eligible"].get(metric):
                return []
            if row["requested_cache_state"] == "warm":
                primer = records.get(row["primer_run_id"])
                if not primer or not primer_matches(primer, row):
                    return []
            measured.append(row)
        records[row["run_id"]] = row
    return measured


def comparable(rows, metric="client_latency_ms"):
    """Require complete matched measured series for one condition across both engines."""
    seen = set()
    identities = {}
    workload = None
    repetitions = 0
    for row in eligible_measurements(rows, metric):
        engine = row["engine"]
        identity = tuple(row[k] for k in ("experiment_id", "model", "model_fingerprint",
                                          "artifact_size_bytes", "engine_version", "primer_run_id"))
        key = (engine, row["trial_iteration"])
        settings = tuple(row[k] for k in ("scenario_id", "prompt_id", "prompt_sha256",
                         "prompt_tokens", "generated_tokens", "requested_cache_state",
                         "repetitions", "min_output_tokens", *("requested_" + k for k in SETTINGS)))
        if (key in seen or MODELS.get(engine) != row["model"]
                or identities.setdefault(engine, identity) != identity
                or workload is not None and workload != settings):
            return False
        repetitions = row["repetitions"]
        workload = settings
        seen.add(key)
    return identities.keys() == MODELS.keys() and len(seen) == len(MODELS) * repetitions


def cold_checkpoint(iteration):
    if input(f"Trial {iteration}. Confirm model eviction by typing ready: ") != "ready":
        raise ValueError("Preparation cancelled")


def main(args):
    parser = argparse.ArgumentParser(prog="python -m aop scenario")
    parser.add_argument("plan", type=Path)
    parser.add_argument("--live", choices=MODELS)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--mlx-dir", type=Path)
    parser.add_argument("--expected-sha256")
    parser.add_argument("--engine-version")
    opts = parser.parse_args(args)
    try:
        plan = json.loads(opts.plan.read_bytes(), object_pairs_hook=omlx.unique_object,
                          parse_constant=omlx.reject_constant)
        validate_scenario(plan)
        if not opts.live:
            if opts.mlx_dir:
                print(json.dumps(verify_mlx(opts.mlx_dir, opts.expected_sha256)))
            elif opts.expected_sha256:
                parser.error("--expected-sha256 requires --mlx-dir")
            attempts = len(plan["cache_plan"]) * plan["repetitions"] + ("warm" in plan["cache_plan"])
            print("Valid scenario.", attempts, "attempts per engine")
            return 0
        if not opts.archive or opts.archive.suffix != ".jsonl":
            parser.error("Provide --archive PATH.jsonl")
        if opts.live == "omlx":
            if not opts.mlx_dir or not opts.engine_version or not opts.expected_sha256:
                parser.error("Provide --mlx-dir, --expected-sha256 and --engine-version")
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                adapter = omlx.OMLX(getpass.getpass("oMLX API key: "))
        else:
            if opts.mlx_dir or opts.expected_sha256 or opts.engine_version:
                parser.error("MLX options require --live omlx")
            adapter = ollama.Ollama()
        failed = False
        for row in execute(plan, opts.live, adapter, opts.archive, directory=opts.mlx_dir,
                           version=opts.engine_version, expected=opts.expected_sha256,
                           prepare_cold=cold_checkpoint):
            print(row["run_id"], row["status"], *row["comparative_reasons"])
            failed |= row["status"] != "completed" or row["first_visible_content_ms"] is None
        return int(failed)
    except Exception as exc:
        parser.exit(1, f"Scenario failed ({type(exc).__name__})\n")
