"""Drive the offline Rust interpreter with the established lifecycle oracle in its own process."""
import argparse
import json
from pathlib import Path
import runpy

from cohesive_evals.evidence import dump
from cohesive_evals.runtime import capture

CASE = Path(__file__).resolve().parents[3]


def command(token):
    """Translate a fixture verb and its argument without predicting acceptance."""
    verb, _, quantity = token.partition(":")
    if verb == "Ship":
        return "ship", {"quantity": int(quantity)}
    if verb in ("Hold", "Release"):
        return "changeHold", {"held": verb == "Hold"}
    if verb in ("Pack", "Unpack"):
        return verb.lower(), {}
    raise ValueError(f"Unknown lifecycle command {token!r}")


def run_sequences(build, output):
    """Preserve raw traces and return every disagreement, including rejected steps."""
    oracle = runpy.run_path(str(CASE / "lifecycle-sequences/grade.py"))
    paths = oracle["coverage"]()
    status, held, remaining = oracle["START"]
    batch = dict(initial=dict(id="order-A", partition="local", status=status,
                              held=held, remaining=remaining),
                 sequences=[[command(token) for token in path] for path in paths])
    result = capture(build / "sequences", build / "offline.cohesive", input=json.dumps(batch))
    traces = json.loads(result)
    dump(output / "traces.json", dict(sequences=paths, traces=traces))
    failures = oracle["trace_differences"](paths, traces)
    dump(output / "comparisons.json", dict(paths=len(paths), steps=sum(map(len, paths)),
                                            differences=failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run_sequences(args.build, args.output)
