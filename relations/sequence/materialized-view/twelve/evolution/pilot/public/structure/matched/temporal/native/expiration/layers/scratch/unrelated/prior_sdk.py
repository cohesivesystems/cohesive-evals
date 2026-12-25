"""Diagnostic only. Replay the new Cohesive checks unchanged with the previous offline feed."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

from cohesive_evals.evidence import dump, read_json, sha
from replay_checks import classify
from scratch_lab import execute, lab, sandbox

HERE = Path(__file__).resolve().parent


def run(root, feed, slot):
    """Require byte-identical packet and saved sources before trying the prior assembly."""
    name = slot["name"]
    packet = root / "reading" / name
    source = root / "saved" / name
    files = lab.files(source)
    if lab.files(packet) != slot["files"] or files != lab.files(HERE / "checks" / name):
        raise ValueError(name)
    with sandbox(packet / "work", feed, slot["arm"]) as container:
        result = execute(container, source)
    outcome = classify(result.returncode, result.stdout, result.stderr)
    if outcome == "nonzero" and "No sample table for UnitName" in result.stdout + result.stderr:
        outcome = "unregistered UnitName"
    return dict(name=name, files=files, outcome=outcome)


def compare(root, feed):
    """Report version sensitivity outside the official clean-replay grades."""
    previous = HERE.parent / "manifest.json"
    prior = read_json(previous)
    current = read_json(HERE / "manifest.json")
    if sha(previous) != current["previous"] or prior["records"] != current["records"]:
        raise ValueError("Packet mismatch")
    if lab.files(feed / "Cohesive/feed") != prior["feeds"]["Cohesive"]:
        raise ValueError("Wrong previous feed")
    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(run, root, feed, slot) for slot in prior["records"] if slot["arm"] == "Cohesive"]
        dump(HERE / "prior_sdk.json", dict(sdk=prior["sdk"], runs=[job.result() for job in jobs]))


if __name__ == "__main__":
    compare(Path(sys.argv[1]), Path(sys.argv[2]))
