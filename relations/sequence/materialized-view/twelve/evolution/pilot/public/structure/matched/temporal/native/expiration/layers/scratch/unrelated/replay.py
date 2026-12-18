"""Replay the sealed submissions with manifest records carrying the full packet hashes."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

from cohesive_evals.evidence import read_json
from rerun import HERE, prepare, replay_checks
from argparse import Namespace


def replay(args):
    """Validate the frozen experiment, then pass its hashed records to the unchanged grader."""
    manifest = read_json(HERE / "manifest.json")
    if prepare(args) != manifest:
        raise ValueError("Study drift")
    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(replay_checks.replay, args.root, args.feed, record)
                for record in manifest["records"]]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    keys = ("binary", "previous", "feed", "root", "prior")
    replay(Namespace(action="replay", **dict(zip(keys, map(Path, sys.argv[1:]), strict=True))))
