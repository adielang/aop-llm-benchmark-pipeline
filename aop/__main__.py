import argparse
import sys
from pathlib import Path
from uuid import uuid4

from .ollama import MODEL, Ollama
from .runner import Config, Delta, End, Simulated, run


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description="Append an offline simulation or run ollama-smoke ARCHIVE")
    smoke = args[:1] == ["ollama-smoke"]
    if smoke:
        parser.add_argument("command", choices=["ollama-smoke"])
    parser.add_argument("archive", type=Path)
    archive = parser.parse_args(args).archive
    if smoke:
        if archive.suffix != ".jsonl":
            parser.error("Smoke archive must end in .jsonl")
        config = Config("ollama-smoke", str(uuid4()), "ollama", MODEL,
                        scenario_id="serial-smoke", prompt_id="reply-ok-v1",
                        requested_context_capacity=4096, requested_max_output_tokens=128,
                        requested_concurrency=1, requested_cache_state="unknown")
        adapter = Ollama()
        try:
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
