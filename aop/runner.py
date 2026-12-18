import json
from datetime import UTC, datetime
from hashlib import sha256
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from time import monotonic_ns
from typing import Literal, Protocol

from .schemas import CONFIG, TELEMETRY, metrics, validate, validate_extended


@dataclass(frozen=True)
class Config:
    experiment_id: str
    run_id: str
    engine: str
    model: str
    engine_version: str | None = None
    model_fingerprint: str | None = None
    artifact_size_bytes: int | None = None
    scenario_id: str | None = None
    prompt_id: str | None = None
    requested_context_capacity: int | None = None
    requested_max_output_tokens: int | None = None
    requested_temperature: float | None = None
    requested_top_p: float | None = None
    requested_top_k: int | None = None
    requested_seed: int | None = None
    warm_up: bool | None = None
    requested_concurrency: int | None = None
    requested_cache_state: str | None = None
    trial_iteration: int | None = None
    purpose: str = "diagnostic"
    fingerprint_source: str | None = None
    model_format: str | None = None
    quantization: str | None = None
    engine_version_source: str | None = None


@dataclass(frozen=True)
class Delta:
    text: str = ""
    role: str | None = None


@dataclass(frozen=True)
class End:
    prompt_tokens: int | None = None
    generated_tokens: int | None = None
    prompt_eval_ns: int | None = None
    generation_ns: int | None = None
    loaded_model_memory_bytes: int | None = None
    peak_inference_memory_bytes: int | None = None
    total_duration_ns: int | None = None
    load_duration_ns: int | None = None
    prompt_eval_cached_count: int | None = None
    done_reason: str | None = None
    native_telemetry: dict | None = None


class Adapter(Protocol):
    @property
    def source(self) -> Literal["simulated", "live"]: ...

    def stream(self, config: Config, prompt: str) -> Iterable[Delta | End]: ...


@dataclass(frozen=True)
class Simulated:
    events: Iterable[Delta | End]
    source = "simulated"

    def stream(self, config: Config, prompt: str) -> Iterable[Delta | End]:
        return iter(self.events)


def measure(config: Config, adapter: Adapter, prompt: str,
            clock: Callable[[], int] = monotonic_ns) -> dict:
    row = asdict(config)
    validate(row, CONFIG)
    row.update(
        schema_version="0.3.0", source=adapter.source,
        client_clock="monotonic_ns" if clock is monotonic_ns else "injected_ns",
        prompt_sha256=sha256(prompt.encode("utf-8")).hexdigest(),
        timestamp_utc=datetime.now(UTC).isoformat(),
        observed_max_output_tokens=None, observed_temperature=None,
        observed_top_p=None, observed_top_k=None, observed_seed=None,
        observed_context_capacity=None, observed_cache_state=None,
    )
    first = last = terminal = error = None
    start = clock()
    previous = start
    invalid_clock = type(start) is not int
    try:
        for event in adapter.stream(config, prompt):
            if terminal is not None:
                raise ValueError("Event after end")
            if isinstance(event, End):
                terminal = asdict(event)
                validate(terminal, TELEMETRY)
            elif isinstance(event, Delta) and isinstance(event.text, str):
                if event.role is not None and not isinstance(event.role, str):
                    raise ValueError("Invalid role")
                if event.text:
                    last = clock()
                    if type(last) is not int or invalid_clock or last < previous:
                        invalid_clock = True
                    previous = last
                    if first is None:
                        first = last
            else:
                raise ValueError("Invalid event")
        if terminal is None:
            raise EOFError("Missing end")
    except Exception as exc:
        # Adapter messages can contain prompt text or private transport details.
        error = type(exc).__name__
        terminal = asdict(End())
    finish = clock()
    if invalid_clock or type(finish) is not int or finish < previous:
        raise ValueError("Expected nondecreasing integer nanoseconds")
    row.update(terminal)
    row.update(
        status="failed" if error else "completed",
        error=error,
        client_latency_ms=(finish - start) / 1e6,
        first_visible_content_ms=None if first is None else (first - start) / 1e6,
        client_generation_ms=None if error or first is None else (last - first) / 1e6,
    )
    if config.engine == "omlx" and adapter.source == "live":
        row.update(schema_version="0.3.1",
                   reported_context_capacity=getattr(adapter, "reported_context_capacity", None))
    row.update(metrics(row))
    validate_extended(row)
    # Optional adapter privacy check runs outside all measured intervals.
    check = getattr(adapter, "check_result", None)
    if check is not None:
        check(row)
    return row


def append_result(path: Path, row: dict) -> None:
    validate_extended(row)
    line = json.dumps(row, allow_nan=False, separators=(",", ":"))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as archive:
        archive.write(line + "\n")


def run(config: Config, adapter: Adapter, prompt: str, archive: Path,
        clock: Callable[[], int] = monotonic_ns) -> dict:
    row = measure(config, adapter, prompt, clock)
    append_result(archive, row)
    return row
