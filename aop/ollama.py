"""Single local Ollama endpoint. Discovery runs outside the measured stream."""
import json
from contextlib import contextmanager
from dataclasses import asdict, replace
from http.client import HTTPConnection
from re import fullmatch

from .runner import Config, Delta, End
from .schemas import CONFIG, positive, validate

ENDPOINT = "http://127.0.0.1:11434"
MODEL = "qwen3:4b-instruct-2507-q4_K_M"
LIMIT = 1 << 20
OPTIONS = {
    "context_capacity": "num_ctx", "max_output_tokens": "num_predict",
    "temperature": "temperature", "top_p": "top_p", "top_k": "top_k", "seed": "seed",
}


class HTTPStatusError(Exception):
    pass


class ModelMismatch(ValueError):
    pass


def reject_constant(_):
    raise ValueError("Invalid JSON constant")


def decode(data):
    if len(data) > LIMIT:
        raise ValueError("Oversized record")
    obj = json.loads(data.decode("utf-8"), parse_constant=reject_constant)
    if not isinstance(obj, dict) or "error" in obj:
        raise ValueError("Invalid Ollama response")
    if obj.get("remote_host") or obj.get("remote_model"):
        raise ModelMismatch
    return obj


def label(value):
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not fullmatch(r"[A-Za-z0-9_.+-]{1,64}", value):
        raise ValueError("Invalid model detail")
    return value


def records(response):
    # HTTPResponse.readline uses peek, which can hide a missing final HTTP chunk.
    pending = bytearray()
    while block := response.read1(65536):
        parts = block.split(b"\n")
        pending.extend(parts[0])
        for part in parts[1:]:
            if len(pending) > LIMIT:
                raise ValueError("Oversized record")
            if pending.strip():
                yield decode(pending)
            pending = bytearray(part)
        if len(pending) > LIMIT:
            raise ValueError("Oversized record")
    if response.length:
        raise EOFError("Incomplete response")
    if pending.strip():
        yield decode(pending)


class Ollama:
    source = "live"

    def __init__(self, endpoint=ENDPOINT, timeout=120):
        if endpoint != ENDPOINT or timeout <= 0:
            raise ValueError("Expected fixed local endpoint and positive timeout")
        self.timeout = timeout

    @contextmanager
    def _request(self, path, payload=None):
        conn = HTTPConnection("127.0.0.1", 11434, timeout=self.timeout)
        try:
            if payload is None:
                conn.request("GET", path)
            else:
                conn.request("POST", path, json.dumps(payload, allow_nan=False).encode(),
                             {"Content-Type": "application/json"})
            with conn.getresponse() as response:
                if response.status != 200:
                    raise HTTPStatusError
                yield response
        finally:
            conn.close()

    def _metadata(self, path):
        with self._request(path) as response:
            data = response.read(LIMIT + 1)
            if response.length:
                raise EOFError("Incomplete metadata")
            return decode(data)

    def discover(self, config: Config) -> Config:
        validate(asdict(config), CONFIG)
        if config.engine != "ollama" or config.model != MODEL:
            raise ModelMismatch
        version = self._metadata("/api/version")["version"]
        if not isinstance(version, str) or not fullmatch(r"\d+\.\d+\.\d+[-+.\w]*", version):
            raise ValueError("Invalid server version")
        models = self._metadata("/api/tags")["models"]
        matches = [m for m in models if m.get("name", m.get("model")) == MODEL]
        if len(matches) != 1 or matches[0].get("model", MODEL) != MODEL:
            raise ModelMismatch
        model = matches[0]
        digest = model["digest"]
        if not fullmatch(r"(?:sha256:)?[a-f0-9]{64}", digest):
            raise ModelMismatch
        if config.model_fingerprint is not None and config.model_fingerprint != digest:
            raise ModelMismatch
        details = model.get("details") or {}
        result = replace(config, engine_version=version, engine_version_source="ollama:/api/version",
                         model_fingerprint=digest,
                         fingerprint_source="ollama:/api/tags.digest",
                         artifact_size_bytes=model["size"], model_format=label(details.get("format")),
                         quantization=label(details.get("quantization_level")))
        validate(asdict(result), CONFIG)
        return result

    def stream(self, config: Config, prompt: str):
        if config.engine != "ollama" or config.model != MODEL:
            raise ModelMismatch
        if config.requested_concurrency not in (None, 1):
            raise ValueError("Only serial requests supported")
        options = {key: value for field, key in OPTIONS.items()
                   if (value := getattr(config, "requested_" + field)) is not None}
        payload = {"model": MODEL, "stream": True, "options": options,
                   "messages": [{"role": "user", "content": prompt}]}
        with self._request("/api/chat", payload) as response:
            ended = False
            for obj in records(response):
                if ended:
                    raise ValueError("Data after terminal event")
                if obj.get("model") != MODEL:
                    raise ModelMismatch
                if type(obj.get("done")) is not bool:
                    raise ValueError("Invalid done flag")
                ended = obj["done"]
                message = obj.get("message", {} if ended else None)
                if not isinstance(message, dict):
                    raise ValueError("Invalid message")
                content = message.get("content", "")
                if not isinstance(content, str) or message.get("role", "assistant") != "assistant":
                    raise ValueError("Invalid assistant delta")
                if content:
                    yield Delta(content, message.get("role"))
                if ended:
                    yield End(prompt_tokens=obj.get("prompt_eval_count"),
                              generated_tokens=obj.get("eval_count"),
                              prompt_eval_ns=obj.get("prompt_eval_duration"),
                              generation_ns=obj.get("eval_duration"),
                              total_duration_ns=obj.get("total_duration"),
                              load_duration_ns=obj.get("load_duration"),
                              prompt_eval_cached_count=obj.get("prompt_eval_cached_count"),
                              done_reason=obj.get("done_reason"))
            if not ended:
                raise EOFError("Incomplete stream")

    def residency(self, config):
        models = self._metadata("/api/ps")["models"]
        if not isinstance(models, list):
            return {}
        digest = config.model_fingerprint.removeprefix("sha256:")
        matches = []
        for model in models:
            identifier = model["digest"].removeprefix("sha256:")
            if not fullmatch("[0-9a-f]{64}", identifier):
                return {}
            if identifier == digest:
                matches.append(model)
            elif MODEL in (model.get("name"), model.get("model")):
                return {}
        if not matches:
            return {"resident": False}
        if len(matches) == 1:
            model = matches[0]
            size, context = model.get("size"), model.get("context_length")
            return dict(resident=True, loaded_model_memory_bytes=size if positive(size) else None,
                        context_capacity=context if positive(context) else None)
        return {}
