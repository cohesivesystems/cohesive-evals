"""Freeze the telemetry comparison and run isolated, restartable authoring and grading slots."""
import argparse
import asyncio
import csv
from pathlib import Path
import subprocess
import sys
import time

from checkpoint import ARMS, HERE, read_json, record, sha
from telemetry import grade
from author_session import CALIBRATION, author, tool_digest
from cohesive_evals.harness.codex import MODEL, SECONDS
from cohesive_evals.harness.schedule import blocks
from freeze_session import freeze
from transfer import catalog, sizes

BASE = HERE.parents[1] / "campaigns/warehouse-capture-351"
TASK = HERE.name


def pins(root, binary):
    """Bind the same SDK and controller as #351 and verify every carried input before dispatch."""
    baseline = read_json(BASE / "pins.json")
    fixed = dict(model=MODEL, seconds=SECONDS, tokens=CALIBRATION.limit, policy=CALIBRATION.name,
                 controller=subprocess.check_output(["codex", "--version"], text=True).strip(),
                 execServer=sha(binary), discovery=tool_digest(root / "tools"), snapshot=sha(root / "packages.json"))
    if any(baseline[k] != value for k, value in fixed.items()):
        raise ValueError("Controller or SDK discovery drift relative to #351")
    return dict(**fixed, sdk=baseline["sdk"], tools=baseline["tools"],
                order=sha(root / "order.json"), stages=tool_digest(root / "stages"),
                trees={arm: tool_digest(root / "trees" / arm / "work") for arm in ARMS},
                task=sha(HERE / "task.md"), harness={f.name: sha(f) for f in sorted(HERE.glob("*.py"))
                                                   if not f.name.startswith("test_")})


def prepare(root, binary):
    """Require passing reference controls and stage the public request without private checks."""
    if (root / "pins.json").exists():
        raise FileExistsError("Already frozen")
    for arm in ARMS:
        for suffix in ("parent", "control"):
            if read_json(root / f"{arm}-{suffix}.json")["kind"] != "passed":
                raise ValueError(f"Unqualified {arm} {suffix}")
        text = (HERE / "task.md").read_text()
        if arm == ARMS[0]:
            text += "\nSupport dotnet src/Fulfillment.Application/bin/Debug/net10.0/Fulfillment.Application.dll --migrate.\n"
        (root / "stages" / arm / "task.md").write_text(text)
    record(root / "order.json", list(blocks([MODEL], [TASK], ARMS, 5, 361)))
    record(root / "pins.json", pins(root, binary))


def run(root, binary, slot):
    """Never reauthor a completed or partial slot. Regrade infrastructure failures from frozen work."""
    frozen = read_json(root / "pins.json")
    if pins(root, binary) != frozen:
        raise ValueError("Campaign drift")
    entry = read_json(root / "order.json")[slot]
    arm = entry["arm"]
    label = entry["id"]
    session = root / "runs" / label
    target = root / "frozen" / label
    if (target / "metrics.json").exists():
        return
    stage = root / "stages" / arm
    checkpoint = read_json(stage / "evidence" / arm / "checkpoint.json")
    source = root / "trees" / arm / "work"

    def discovery(work):
        """Expose the same package-only inventory as the previous warehouse sessions."""
        config, mounts = catalog(root, work)
        return dict(config, tools=frozen["tools"]), mounts

    if not session.exists():
        asyncio.run(author(arm, root / "trees", binary, session, None, None, stage=stage, search=True,
                           policy=CALIBRATION, node_image=checkpoint["image"],
                           catalog=discovery if arm == ARMS[0] else None))
    summary = read_json(session / "session.json")
    if summary["stop"] not in ("completed", "token-budget", "wall-budget") or not summary["usage"]:
        raise RuntimeError(f"Controller incomplete for {label}")
    grade_file = session / "grade.json"
    if not grade_file.exists():
        record(grade_file, grade(root, arm, session / "work"))
    result = read_json(grade_file)
    counts, prior = sizes(session / "work"), sizes(source)
    if not target.exists():
        freeze(source, session, target)
    metrics = dict(slot=slot, trial=entry["repeat"], arm=arm, kind=result["kind"],
                   assertion=result.get("assertion"), reads=result.get("reads"), stop=summary["stop"],
                   charged=summary["budget"]["charged"], gross=summary["usage"]["totalTokens"],
                   seconds=summary["elapsedSeconds"], production=counts["production"] - prior["production"],
                   tests=counts["tests"] - prior["tests"], patch=sha(target / "submission.patch"))
    record(target / "metrics.json", metrics)
    print(metrics, flush=True)


def report(root):
    """Write the per-session public measurements without exposing private transcripts."""
    rows = sorted((read_json(path) for path in root.glob("frozen/*/metrics.json")), key=lambda row: row["slot"])
    if not rows:
        return
    with (root / "results.csv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    """Use a fresh interpreter per trial to avoid retaining controller or service state."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("phase", choices=["prepare", "run", "batch", "report"])
    parser.add_argument("slots", nargs="*", type=int, choices=range(15))
    args = parser.parse_args()
    root = args.root.resolve()
    if args.phase == "prepare":
        prepare(root, args.binary)
    elif args.phase == "run":
        run(root, args.binary, args.slots[0])
    elif args.phase == "batch":
        for slot in args.slots or range(15):
            print(time.strftime("%H:%M:%S"), slot, flush=True)
            with (root / f"trial-{slot}.log").open("a") as log:
                subprocess.run([sys.executable, __file__, root, args.binary, "run", str(slot)],
                               stdout=log, stderr=log, check=True)
            report(root)
    else:
        report(root)


if __name__ == "__main__":
    main()
