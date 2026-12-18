"""Authenticated, serial oMLX chat streaming. Discovery is outside client timing."""
import json
import re
from contextlib import contextmanager
from dataclasses import asdict, replace
from http.client import HTTPConnection

from .runner import Config, Delta, End
from .schemas import CONFIG, NATIVE_PATHS, positive, raw_path, validate, validate_usage

ENDPOINT = "http://127.0.0.1:8000"
MODEL = "Qwen3-4B-Instruct-2507-4bit"
LIMIT = 1 << 20
OPTIONS = {"max_output_tokens": "max_tokens", "temperature": "temperature", "top_p": "top_p",
           "top_k": "top_k", "seed": "seed"}


class ModelMismatch(ValueError):
    pass


class HTTPStatusError(Exception):
    def __init__(self, status):
        self.status = status
        super().__init__(status)


def reject_constant(_):
    raise ValueError("Invalid JSON number")


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return result


def decode(data):
    if len(data) > LIMIT:
        raise ValueError("Oversized response")
    obj = json.loads(data.decode("utf-8"), parse_constant=reject_constant,
                     object_pairs_hook=unique_object)
    if not isinstance(obj, dict) or "error" in obj:
        raise ValueError("Invalid response")
    return obj


def events(response):
    # read1 preserves arrival boundaries and surfaces incomplete HTTP chunks.
    pending = bytearray()
    lines = []
    size = 0
    while block := response.read1(65536):
        parts = block.split(b"\n")
        pending.extend(parts[0])
        for part in parts[1:]:
            line = bytes(pending).removesuffix(b"\r")
            pending = bytearray(part)
            size += len(line) + 1
            if size > LIMIT:
                raise ValueError("Oversized SSE event")
            if not line:
                if lines:
                    yield b"\n".join(lines)
                lines = []
                size = 0
            elif line.startswith(b"data:"):
                lines.append(line[5:].removeprefix(b" "))
            elif not line.startswith((b":", b"id:", b"retry:")) and line != b"event: message":
                raise ValueError("Unexpected SSE field")
        if size + len(pending) > LIMIT:
            raise ValueError("Oversized SSE event")
    if pending or lines or response.length:
        raise EOFError("Incomplete SSE response")


def collect(raw, obj, prefix=""):
    for key, value in obj.items():
        if "." in key or value is None:
            continue
        path = prefix + key
        if path in NATIVE_PATHS or (raw_path(path) and type(value) in (float, int)):
            if path in raw and raw[path] != value:
                raise ValueError("Conflicting native values")
            raw[path] = value
        elif isinstance(value, dict) and raw_path(path):
            collect(raw, value, path + ".")
        elif path in ("usage", "metrics", "timings", "usage.timings",
                      "usage.prompt_tokens_details", "usage.completion_tokens_details"):
            if not isinstance(value, dict):
                raise ValueError("Invalid telemetry object")
            collect(raw, value, path + ".")


def parse(response):
    reason = None
    done = usage_seen = False
    raw = {}
    for data in events(response):
        if done:
            raise ValueError("Data after DONE")
        if data.strip() == b"[DONE]":
            done = True
            continue
        obj = decode(data)
        if obj.get("model") != MODEL:
            raise ModelMismatch
        choices = obj.get("choices")
        if not isinstance(choices, list) or len(choices) > 1:
            raise ValueError("Expected single choice")
        if choices:
            choice = choices[0]
            if (reason or not isinstance(choice, dict)
                    or type(choice.get("index", 0)) is not int or choice.get("index", 0) != 0):
                raise ValueError("Unexpected choice")
            delta = choice.get("delta")
            if not isinstance(delta, dict) or delta.get("role", "assistant") != "assistant":
                raise ValueError("Invalid delta")
            if delta.get("tool_calls") or delta.get("function_call"):
                raise ValueError("Unsupported non-text response")
            content = delta.get("content")
            if content is not None and not isinstance(content, str):
                raise ValueError("Invalid content")
            if content:
                content.encode("utf-8")  # Reject unpaired JSON surrogate escapes.
                yield Delta(content, delta.get("role"))
            reason = choice.get("finish_reason")
            if reason not in (None, "stop", "length"):
                raise ValueError("Unsupported finish reason")
        elif obj.get("usage") is None:
            raise ValueError("Missing usage in empty choice chunk")
        if obj.get("usage") is not None:
            if not reason or usage_seen:
                raise ValueError("Unexpected usage")
            usage_seen = True
        collect(raw, obj)
    if not done or not reason:
        raise EOFError("Missing finish reason or DONE")
    validate_usage(raw)
    yield End(prompt_tokens=raw.get("usage.prompt_tokens"),
              generated_tokens=raw.get("usage.completion_tokens"),
              done_reason=reason, native_telemetry=raw or None)


class OMLX:
    source = "live"
    reported_context_capacity = None

    def __init__(self, api_key, endpoint=ENDPOINT, timeout=120):
        if endpoint != ENDPOINT or timeout <= 0:
            raise ValueError("Expected fixed loopback endpoint and positive timeout")
        if not isinstance(api_key, str) or not re.fullmatch(r"[!-~]+", api_key):
            raise ValueError("Invalid API key")
        self._key = api_key
        self.timeout = timeout

    def check_result(self, row):
        # Also catch accidental reuse of the credential in operator metadata.
        def contains(value):
            if isinstance(value, dict):
                return any(contains(k) or contains(v) for k, v in value.items())
            if isinstance(value, list):
                return any(contains(v) for v in value)
            if isinstance(value, str):
                return self._key in value
            return type(value) in (int, float) and str(value) == self._key

        if contains(row):
            raise ValueError("Credential collision in result")

    @contextmanager
    def _request(self, path, payload=None):
        conn = HTTPConnection("127.0.0.1", 8000, timeout=self.timeout)
        try:
            conn.set_debuglevel(0)
            headers = {"Authorization": "Bearer " + self._key}
            if payload is None:
                conn.request("GET", path, headers=headers)
            else:
                headers.update({"Content-Type": "application/json", "Accept": "text/event-stream"})
                conn.request("POST", path, json.dumps(payload, allow_nan=False).encode(), headers)
            with conn.getresponse() as response:
                if response.status != 200:
                    raise HTTPStatusError(response.status)
                yield response
        finally:
            conn.close()

    def discover(self, config: Config) -> Config:
        self.reported_context_capacity = None
        validate(asdict(config), CONFIG)
        if config.engine != "omlx" or config.model != MODEL:
            raise ModelMismatch
        self.check_result(asdict(config))
        digest = config.model_fingerprint
        if digest is not None and not re.fullmatch(r"(?:sha256:)?[a-f0-9]{64}", digest):
            raise ValueError("Invalid artifact SHA-256")
        if config.engine_version and not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", config.engine_version):
            raise ValueError("Invalid operator version")
        with self._request("/v1/models") as response:
            obj = decode(response.read(LIMIT + 1))
            if response.length:
                raise EOFError("Incomplete discovery")
        models = obj.get("data")
        if not isinstance(models, list) or sum(m.get("id") == MODEL for m in models) != 1:
            raise ModelMismatch
        capacity = next(m for m in models if m.get("id") == MODEL).get("max_model_len")
        if positive(capacity):
            self.reported_context_capacity = capacity
        return replace(config, engine_version_source="operator" if config.engine_version else None,
                       fingerprint_source="operator:sha256" if digest else None,
                       quantization=None, model_format=None)

    def residency(self, config):
        if config.engine != "omlx" or config.model != MODEL:
            raise ModelMismatch
        with self._request("/v1/models/status") as response:
            models = decode(response.read(LIMIT + 1)).get("models")
            if response.length or not isinstance(models, list):
                raise ValueError("Invalid model status")
        matches = [m for m in models if m.get("id") == MODEL]
        if len(matches) != 1:
            raise ModelMismatch
        entry = matches[0]
        loaded = entry.get("loaded")
        if type(loaded) is not bool or entry.get("is_loading") is not False:
            loaded = None
        capacity = entry.get("max_context_window")
        return dict(resident=loaded, context_capacity=capacity if positive(capacity) else None)

    def stream(self, config: Config, prompt: str):
        if config.engine != "omlx" or config.model != MODEL:
            raise ModelMismatch
        if config.requested_concurrency not in (None, 1):
            raise ValueError("Only serial requests supported")
        options = {key: value for field, key in OPTIONS.items()
                   if (value := getattr(config, "requested_" + field)) is not None}
        payload = dict(model=MODEL, stream=True, stream_options={"include_usage": True},
                       messages=[{"role": "user", "content": prompt}], **options)
        with self._request("/v1/chat/completions", payload) as response:
            yield from parse(response)
