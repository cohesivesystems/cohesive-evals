"""Run three read-only conditions against the same sealed stage 22 inputs."""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import shutil
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import read_layers
import run_review as controller
from turn import files

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
POINTER = ('Before answering, consult the owner refresh rule in the “Optional expiration on a history lookup” '
           'section of SDK.md.\n\n')


def schedule(old):
    """Keep the historical starter order, running both controls and one pointed copy together."""
    rng = Random(2201)
    for block in range(8):
        pair = old["records"][2 * block:2 * block + 2]
        if len({(r["trial"], r["repeat"]) for r in pair}) != 1 or {r["arm"] for r in pair} != {"Conventional", "Cohesive"}:
            raise ValueError(block)
        rows = [dict(r, condition=r["arm"], parent=r["name"]) for r in pair]
        source, = [r for r in rows if r["arm"] == "Cohesive"]
        rows.append(dict(source, name=source["name"].replace("Cohesive", "Pointed"), condition="Pointed"))
        rng.shuffle(rows)
        for row in rows:
            yield dict(row, block=block + 1)


def manifest(args, prepare=False):
    """Bind the live schedule to archived inputs and reject any difference beyond the pointer."""
    parent = BASE / "reading.json"
    old = read_json(parent)
    settings = read_json(BASE / "manifest.json")
    if (sha(args.binary) != old["binary"] or controller.author_session.MODEL != old["model"]
            or old["answers"] != read_layers.oracle() or controller.SDK != settings["image"]
            or controller.CALIBRATION.limit != settings["tokens"] or controller.author_session.SECONDS != settings["seconds"]):
        raise ValueError("Controller or scoring drift")
    rows = []
    for slot in schedule(old):
        base = args.previous / slot["parent"]
        target = args.packets / slot["name"]
        if files(base) != slot["files"] or any(p.is_symlink() for p in base.rglob("*")):
            raise ValueError(base)
        expected = dict(slot["files"])
        text = (base / "prompt.md").read_text()
        if slot["condition"] == "Pointed":
            text = POINTER + text
            expected["prompt.md"] = sha256(text.encode()).hexdigest()
        if prepare:
            shutil.copytree(base, target)
            (target / "prompt.md").write_text(text)
        if files(target) != expected or any(p.is_symlink() for p in target.rglob("*")):
            raise ValueError(target)
        rows.append(dict(slot, files=expected))
    return dict(old, previous=sha(parent), records=rows, adapter=sha(Path(__file__)),
                protocol=sha(HERE / "protocol.md"), pointer=POINTER, grader=sha(Path(read_layers.__file__)),
                **{k: settings[k] for k in ("tokens", "seconds", "image")})


async def run(args, rows):
    """Dispatch each triplet once in separate read-only containers."""
    args.output.mkdir()
    for start in range(0, len(rows), 3):
        outcomes = await asyncio.gather(*(controller.review(r, args) for r in rows[start:start+3]),
                                        return_exceptions=True)
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                raise outcome


def exposure(folder):
    """Retain only aggregate evidence of guide retrieval, never tool transcripts."""
    outputs = []
    for line in (folder / "events.jsonl").read_text().splitlines():
        event = json.loads(line)
        item = event["params"].get("item", {})
        if event["method"] == "item/completed" and item.get("type") == "commandExecution":
            outputs.append(item.get("aggregatedOutput") or "")
    text = " ".join(" ".join(outputs).split())
    return "the SDK refreshes the union of their windows up to the next start" in text


def collect(args):
    """Reuse the original JSON grader, attaching the condition and observed rule exposure."""
    with patch.object(read_layers, "HERE", HERE):
        read_layers.collect(args.output.parent)
    results = read_json(HERE / "reviews.json")
    for row, slot in zip(results["runs"], read_json(HERE / "reading.json")["records"], strict=True):
        if row["name"] != slot["name"]:
            raise ValueError(row["name"])
        row.update(condition=slot["condition"], block=slot["block"], exposed=exposure(args.output / row["name"]))
    dump(HERE / "reviews.json", results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "live", "collect"))
    for key in ("binary", "previous", "packets", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    frozen = HERE / "reading.json"
    if args.action == "prepare":
        dump(frozen, manifest(args, True))
    elif manifest(args) != read_json(frozen):
        raise ValueError("Sealed inputs changed")
    elif args.action == "live":
        asyncio.run(run(args, read_json(frozen)["records"]))
    else:
        collect(args)
