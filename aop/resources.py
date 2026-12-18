"""Local artifact identity and best-effort host observations."""
import hashlib
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from .schemas import MLX_SOURCE, count


def verify_mlx(directory, expected=None):
    root = Path(directory)
    weights = sorted(root.glob("*.safetensors"))
    if not weights or not (root / "tokenizer.json").is_file():
        raise ValueError("Missing model files")
    index = root / "model.safetensors.index.json"
    if len(weights) > 1 and not index.exists():
        raise ValueError("Missing shard index")
    if index.exists():
        shards = json.loads(index.read_bytes())["weight_map"]
        if set(shards.values()) != {p.name for p in weights}:
            raise ValueError("Incomplete model shards")
    files = weights + [root / "config.json", root / "tokenizer.json"]
    for name in ("tokenizer_config.json", "special_tokens_map.json", "added_tokens.json",
                 "generation_config.json", "vocab.json", "merges.txt", "tokenizer.model",
                 "chat_template.jinja", index.name):
        if (root / name).exists():
            files.append(root / name)
    manifest = []
    for path in sorted(files):
        stat = path.stat()
        size = stat.st_size
        if not path.is_file() or not size:
            raise ValueError("Invalid model file")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        end = path.stat()
        if (end.st_ino, end.st_size, end.st_mtime_ns) != (stat.st_ino, size, stat.st_mtime_ns):
            raise ValueError("Artifact changed during verification")
        manifest.append([path.name, size, digest])
    fingerprint = hashlib.sha256(json.dumps(manifest, separators=(",", ":")).encode()).hexdigest()
    if expected is not None and fingerprint != expected:
        raise ValueError("Artifact digest mismatch")
    return dict(model_fingerprint=fingerprint, artifact_size_bytes=sum(f[1] for f in manifest),
                fingerprint_source=MLX_SOURCE)


def swap_bytes():
    try:
        if sys.platform == "darwin":
            data = subprocess.check_output(["/usr/sbin/sysctl", "-n", "vm.swapusage"],
                                           timeout=2, stderr=subprocess.DEVNULL, text=True)
            match = re.search(r"used\s*=\s*([\d.]+)([KMGT])", data)
            if match:
                return round(float(match[1]) * 1024 ** (" KMGT".index(match[2])))
        elif sys.platform.startswith("linux"):
            fields = dict(re.findall(r"^(SwapTotal|SwapFree):\s+(\d+) kB",
                                     Path("/proc/meminfo").read_text(), re.M))
            used = (int(fields["SwapTotal"]) - int(fields["SwapFree"])) * 1024
            return used if count(used) else None
    except (OSError, ValueError, OverflowError, KeyError, subprocess.SubprocessError):
        pass
    return None


def snapshot(adapter, config):
    result = dict(timestamp_utc=datetime.now(UTC).isoformat(), swap_used_bytes=swap_bytes(),
                  resident=None, loaded_model_memory_bytes=None, context_capacity=None)
    if config.engine in ("ollama", "omlx"):
        try:
            result.update(adapter.residency(config))
        except Exception:
            pass  # A failed probe provides no evidence of absence.
    return result
