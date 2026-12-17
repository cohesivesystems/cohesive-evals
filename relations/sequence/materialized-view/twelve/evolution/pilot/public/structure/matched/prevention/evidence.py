"""Reconcile sealed drafts, verification cost, final grades and changes to the original application."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

from cohesive_evals.evidence import dump, read_json, sha
from collect_defects import phase
from quality.analyze import regions
from report import result
from study import plan, starter, validate


def scope(before, after):
    """Measure additions, deletions and contiguous changed regions against a fixed parent."""
    diff = subprocess.run(["git", "diff", "--no-index", "--numstat", before, after],
                          capture_output=True, text=True)
    if diff.returncode not in (0, 1):
        diff.check_returncode()
    added, removed = map(int, diff.stdout.split()[:2]) if diff.stdout else (0, 0)
    return dict(added=added, removed=removed, rawRegions=regions(before, after),
                regions=regions(before, after, "-w", "--ignore-blank-lines"))


def build_activity(folder):
    """Distinguish compiler feedback during local verification from hidden grader outcomes."""
    builds = []
    runs = []
    for event in map(json.loads, (folder/"events.jsonl").read_text().splitlines()):
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] != "commandExecution":
            continue
        if "dotnet build" in item["command"]:
            builds.append(item.get("exitCode"))
        if "dotnet run" in item["command"]:
            output = item.get("aggregatedOutput") or ""
            label = "success" if item.get("exitCode") == 0 else "other failure"
            if label != "success":
                for marker in ("Unknown source type", "Supply a path or bind a reader",
                               "exceeded the source row limit", "error CS"):
                    if marker in output:
                        label = marker
                        break
            runs.append(label)
    return dict(buildCommands=builds, runCommands=len(runs), runOutcomes=runs)


def checkpoint(args, record, key, starter, result):
    """Require receipt, scorer, application and image identities before archiving a grade."""
    name = record["name"]
    root = args.output/key
    source = root/name/"submission.cs"
    digest = sha(source)
    grade = read_json(root/"grades"/name/"grade.json")
    if (read_json(root/name/"receipt.json") != dict(name=name, source=digest)
            or grade["source"] != digest or grade["name"] != name or grade["calibration"]
            or "diagnosticProbe" in grade or any(grade[k] != record[k] for k in ("images","scorer"))):
        raise ValueError(name)
    target = args.archive/f"{name}-{key}.cs"
    shutil.copyfile(source, target)
    return dict(source=digest, scope=scope(starter(args.matched, record), source),
                **result(grade, record["stage"], name))


def export(args, plan=plan, starter=starter, result=result, validate=validate):
    """Verify both phases and retain only source files, counters and structured outcomes."""
    validate(args)
    args.archive.mkdir()
    manifest = args.output/"packets/manifest.json"
    rows = []
    # Use the existing Roslyn analyzer on final submissions, isolated from the pilot's obj files.
    pairs = args.output/"changes.tsv"
    pairs.write_text("".join(f"{starter(args.matched, s)}\t{args.output}/final/{s['name']}/submission.cs\n"
                             for s in plan()))
    output = subprocess.check_output(["dotnet","run","--no-build","--",str(pairs)],
                                     cwd=args.matched/"quality", text=True)
    profiles = list(map(json.loads, output.splitlines()))
    if len(profiles) != len(list(plan())):
        raise ValueError("Unexpected profile count")
    for slot, record in zip(plan(), read_json(manifest)["records"], strict=True):
        name = slot["name"]
        folder = args.output/"live"/name
        packet = args.output/"packets"/name/"work"
        for path in packet.iterdir():
            if path.name != "Search.cs" and sha(path) != sha(folder/"work"/path.name):
                raise ValueError(path)
        first, writing, _ = phase(folder/"draft")
        last, review, _ = phase(folder/"verify", first)
        writing.update(build_activity(folder/"draft"))
        review.update(build_activity(folder/"verify"))
        draft = checkpoint(args, record, "draft", starter, result)
        final = checkpoint(args, record, "final", starter, result)
        seal = read_json(folder/"seal.json")
        if (seal != dict(events=sha(folder/"draft/events.jsonl"), source=draft["source"])
                or first["stop"] != "completed" or final["source"] != sha(folder/"work/Search.cs")):
            raise ValueError(name)
        profile = profiles[len(rows)]
        change = {key:profile[key] for key in ("initial","counts","added","edited","dropped")}
        rows.append(dict(**slot, change=change, draft=draft, final=final, writing=writing, review=review,
                         seal=seal, stop=last["stop"], seconds=last["elapsedSeconds"],
                         charged=last["budget"]["charged"]))
    dump(args.archive/"results.json", dict(manifest=sha(manifest), runs=rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched", "locked", "binary", "output", "archive"):
        parser.add_argument(key, type=lambda p: Path(p).resolve())
    export(parser.parse_args())
