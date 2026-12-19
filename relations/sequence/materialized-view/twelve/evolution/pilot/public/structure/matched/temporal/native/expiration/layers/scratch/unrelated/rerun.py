"""Repeat the sealed from-scratch protocol with just the Relations binary and XML replaced."""
import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import replay_checks
import scratch_results
import scratch_study as study

HERE = Path(__file__).resolve().parent


def prepare(args):
    """Reconstruct every original packet and reject unexpected changes to either arm."""
    parent = study.HERE / "manifest.json"
    old = read_json(parent)
    for path, digest in old["sealed"].items():
        if sha(study.HERE / path) != digest:
            raise ValueError(path)
    feeds = {arm: study.lab.files(args.feed / arm / "feed") for arm in old["feeds"]}
    if feeds["Conventional"] != old["feeds"]["Conventional"]:
        raise ValueError("Conventional dependency drift")
    prior = old["feeds"]["Cohesive"]
    current = feeds["Cohesive"]
    changed = {key for key in prior.keys() | current.keys() if current.get(key) != prior.get(key)}
    if changed != {"lib/Cohesive.Relations.dll", "lib/Cohesive.Relations.xml"} or current.keys() != prior.keys():
        raise ValueError(changed)
    # Reuse the original packet builder and controller checks with the replacement feed hashes.
    original = study.PARENT / "manifest.json"

    def load(path):
        """Present the new feed only to the earlier study's dependency check."""
        value = read_json(path)
        if path == original:
            value["feeds"] = feeds
        return value

    with patch.object(study, "read_json", load):
        manifest = study.manifest(args, args.action == "prepare")
    if manifest["records"] != old["records"] or manifest["sealed"] != old["sealed"]:
        raise ValueError("Packet or protocol drift")
    files = ("rerun.py", "sdk.txt", "protocol.md", "controls.json", "../scratch_results.py", "../replay_checks.py")
    return dict(manifest, previous=sha(parent), sdk=(HERE / "sdk.txt").read_text().strip(),
                repeatFiles={path: sha(HERE / path) for path in files})


def run(args):
    """Qualify first, then freeze, validate, dispatch once or replay the immutable submissions."""
    slots = study.schedule()
    path = HERE / "manifest.json"
    if args.action == "qualify":
        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(study.qualify, args, s) for s in slots if s["repeat"] == 1]
            controls = [job.result() for job in jobs]
        if controls != read_json(study.HERE / "controls.json"):
            raise ValueError("Build inputs changed")
        dump(HERE / "controls.json", controls)
    elif args.action == "prepare":
        dump(path, prepare(args))
    elif prepare(args) != read_json(path):
        raise ValueError("Study drift")
    elif args.action == "live":
        asyncio.run(study.live(args))
    elif args.action == "replay":
        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(replay_checks.replay, args.root, args.feed, s) for s in slots]
            for job in jobs:
                job.result()
    elif args.action == "collect":
        with patch.object(scratch_results, "HERE", HERE):
            scratch_results.collect(args.root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("qualify", "prepare", "validate", "live", "replay", "collect"))
    for key in ("binary", "previous", "feed", "root", "prior"):
        parser.add_argument(key, type=Path)
    run(parser.parse_args())
