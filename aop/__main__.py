import argparse
import getpass
import sys
import warnings
from pathlib import Path
from uuid import uuid4

from . import omlx
from .ollama import MODEL, Ollama
from .runner import Config, Delta, End, Simulated, run


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["scenario"]:
        from .scenario import main as scenario_main
        return scenario_main(args[1:])
    parser = argparse.ArgumentParser(description="Append an offline simulation or run ollama-smoke or omlx-smoke ARCHIVE")
    is_omlx = args[:1] == ["omlx-smoke"]
    smoke = is_omlx or args[:1] == ["ollama-smoke"]
    if is_omlx:
        parser.add_argument("--engine-version")
        parser.add_argument("--artifact-sha256")
        parser.add_argument("--artifact-size-bytes", type=int)
    if smoke:
        parser.add_argument("command", choices=["ollama-smoke", "omlx-smoke"])
    parser.add_argument("archive", type=Path)
    opts = parser.parse_args(args)
    archive = opts.archive
    if smoke:
        if archive.suffix != ".jsonl":
            parser.error("Smoke archive must end in .jsonl")
        config = Config(opts.command, str(uuid4()), "omlx" if is_omlx else "ollama",
                        omlx.MODEL if is_omlx else MODEL,
                        scenario_id="serial-smoke", prompt_id="reply-ok-v1",
                        requested_context_capacity=None if is_omlx else 4096,
                        requested_max_output_tokens=128,
                        engine_version=opts.engine_version if is_omlx else None,
                        model_fingerprint=opts.artifact_sha256 if is_omlx else None,
                        artifact_size_bytes=opts.artifact_size_bytes if is_omlx else None,
                        requested_concurrency=1, requested_cache_state="unknown")
        try:
            if is_omlx:
                with warnings.catch_warnings():
                    warnings.simplefilter("error", getpass.GetPassWarning)
                    adapter = omlx.OMLX(getpass.getpass("oMLX API key: "))
            else:
                adapter = Ollama()
            config = adapter.discover(config)
        except Exception as exc:
            parser.exit(1, f"Discovery failed ({type(exc).__name__})\n")
        result = run(config, adapter, "Reply with only the word OK.", archive)
    else:
        config = Config("offline-demo", str(uuid4()), "simulator", "synthetic")
        adapter = Simulated([Delta("one"), Delta(" two"), End(generated_tokens=2)])
        ticks = iter([0, 10_000_000, 30_000_000, 35_000_000])
        result = run(config, adapter, "demo", archive, ticks.__next__)
    print(result["run_id"], result["status"], *([result["error"]] if result["error"] else []))
    return int(result["status"] != "completed" or result["first_visible_content_ms"] is None)


if __name__ == "__main__":
    sys.exit(main())
