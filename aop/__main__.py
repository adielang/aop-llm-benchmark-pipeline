import argparse
from pathlib import Path
from uuid import uuid4

from .runner import Config, Delta, End, Simulated, run

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Append one offline simulation")
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    config = Config("offline-demo", str(uuid4()), "simulator", "synthetic")
    adapter = Simulated([Delta("one"), Delta(" two"), End(generated_tokens=2)])
    ticks = iter([0, 10_000_000, 30_000_000, 35_000_000])
    result = run(config, adapter, "demo", args.archive, ticks.__next__)
    print(result["run_id"], result["status"])
