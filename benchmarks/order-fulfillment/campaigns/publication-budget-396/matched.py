"""Freeze and replay the four warehouse configurations under a common 40K policy."""
from concurrent.futures import ThreadPoolExecutor
import csv
from dataclasses import replace
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
for sibling in ("publication-observation-1060", "publication-runtime-386", "publication-performance-393"):
    sys.path.insert(0, str(HERE.parent / sibling))
from repeat import BASE, CALIBRATION, CS, LIVE, PERF, TASK, audit, files, read_json, record, run_trial, sha, tool_digest
from campaign import MODEL, SECONDS
from cohesive_evals.harness.schedule import blocks

CONTROL = HERE.parent / "publication-trace-395"
ARMS = {"cohesive-395": ("control395", CS), "cohesive-outbox": (".", CS),
        "alchemy-native": ("typescript", "alchemy-native"), "alchemy": ("typescript", "alchemy")}
BUDGET = replace(CALIBRATION, limit=40_000)
REVISION = "d5eaab203a4a58f312a7f5c273f52be7b77b9c1e"


def schedule():
    """Generate five complete blocks with unique output labels and the original runtime arm names."""
    for item in blocks([MODEL], ["publication-telemetry"], list(ARMS), 5, 396):
        condition = item["arm"]
        yield dict(item, condition=condition, arm=ARMS[condition][1])


def pins(root, binary):
    """Bind the #361 TypeScript and #395 Cohesive inputs and reject protocol drift."""
    prior = read_json(CONTROL / "pins.json")
    legacy = read_json(BASE / "pins.json")
    ts = root / "typescript"
    if tool_digest(ts / "stages") != legacy["stages"]:
        raise ValueError("Changed TypeScript stages")
    settings = dict(model=MODEL, seconds=SECONDS, controller=subprocess.check_output(
        ["codex", "--version"], text=True).strip(), execServer=sha(binary), task=sha(TASK / "task.md"),
        policy=BUDGET.name, harness={name: sha(TASK / name) for name in prior["harness"]})
    for key, value in settings.items():
        if prior[key] != value or legacy[key] != value:
            raise ValueError(f"Changed protocol field {key}")
    for name, path in (("controllerSource", HERE.parents[3] / "cohesive_evals/harness/codex.py"),
                       ("runtimeTools", LIVE / "runtime_tools.py"), ("performanceTools", PERF / "performance_tools.py")):
        if sha(path) != prior[name]:
            raise ValueError(f"Changed prior tool source {name}")
    inputs = {}
    controls = read_json(BASE / "controls.json")
    for name, (folder, arm) in ARMS.items():
        directory = root / folder
        work = directory / "trees" / arm / "work"
        stage = directory / "stages" / arm
        store = stage / "evidence" / arm
        item = dict(tree=tool_digest(work), stage=tool_digest(stage), packet=sha(stage / "task.md"),
                    database=sha(store / "database.dump"), search=sha(store / "search.tar.gz"))
        if any(item[k] != controls[arm][k] for k in ("database", "search")):
            raise ValueError(f"Changed inherited stores for {name}")
        if arm == CS:
            item.update(discovery=tool_digest(directory / "tools"), snapshot=sha(directory / "packages.json"))
            if name == "cohesive-395" and any(prior[k] != v for k, v in item.items()):
                raise ValueError("Changed #395 control")
            if item["packet"] != prior["packet"]:
                raise ValueError("Changed author request")
            for tool in ("Cohesive.Sdk.Cli", "Cohesive.Adapters.Mcp.Development"):
                if sha(directory / "tools" / tool / "cohesive.database.json") != prior["inspection"]["export"]:
                    raise ValueError("Changed database inspection inputs")
        elif item["tree"] != legacy["trees"][arm] or read_json(ts / f"{arm}-control.json")["kind"] != "passed":
            raise ValueError(f"Unqualified TypeScript arm {arm}")
        inputs[name] = item
    baseline = files(root / "control395/trees" / CS / "work")
    current = root / "trees" / CS / "work"
    names = set(baseline) | set(files(current))
    for name in names:
        if name.startswith("packages/Cohesive.") or name.endswith("packages.lock.json"):
            continue
        original = (root / "control395/trees" / CS / "work" / name).read_bytes()
        if (current / name).read_bytes().replace(REVISION[:8].encode(), prior["sdk"][:8].encode()) != original:
            raise ValueError(f"Changed Cohesive starter {name}")
    manifest = read_json(root / "feed/dependency-manifest.json")
    if manifest["sourceRevision"] != REVISION:
        raise ValueError("Unexpected SDK version")
    packages = {item["file"]: item["sha256"] for item in manifest["packages"]}
    for package in (current / "packages").glob("Cohesive.*.nupkg"):
        if sha(package) != packages.get(package.name):
            raise ValueError("Unverified application package")
    parity = read_json(root / "parity.json")
    if (read_json(root / "reference.json")["kind"] != "passed" or "PublicationOutbox" not in parity["examples"]
            or parity["snapshot"] != inputs["cohesive-outbox"]["snapshot"] or not parity["live"]["performance"]):
        raise ValueError("Missing outbox qualification")
    if read_json(root / "order.json") != list(schedule()):
        raise ValueError("Schedule drift")
    return dict(settings, tokens=BUDGET.limit, sdk=REVISION, baseline=prior["sdk"], tools=prior["tools"],
                order=sha(root / "order.json"), inputs=inputs, runner=sha(Path(__file__)),
                repeat=sha(HERE.parent / "publication-observation-1060/repeat.py"),
                runtime=sha(LIVE / "runtime_tools.py"), performance=sha(PERF / "performance_tools.py"))


def rows(root, order):
    """Reconcile each completed slot against the original dispatch, live grade, usage and patch."""
    for slot, entry in enumerate(order):
        condition = entry["condition"]
        folder = root / ARMS[condition][0]
        saved = folder / "frozen" / entry["id"]
        if not (saved / "metrics.json").exists():
            continue
        dispatch = read_json(saved / "dispatch.json")
        if (dispatch["tokens"], dispatch["tokenPolicy"], dispatch["model"]) != (BUDGET.limit, BUDGET.name, MODEL):
            raise ValueError("Wrong trial budget")
        yield dict(condition=condition, **audit(folder, slot, entry))


def report(root, order):
    """Write only audited measurements. Incomplete campaigns remain explicitly partial."""
    results = list(rows(root, order))
    if results:
        with (root / "results.csv").open("w") as stream:
            writer = csv.DictWriter(stream, fieldnames=results[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(results)


def batch(root, binary, order):
    """Run two isolated processes at a time within a block and stop on infrastructure failures."""
    def launch(slot):
        """Preserve logs outside the published evidence and resume without replacing a draft."""
        entry = order[slot]
        saved = root / ARMS[entry["condition"]][0] / "frozen" / entry["id"]
        if not (saved / "metrics.json").exists():
            print(slot, entry["id"], flush=True)
            with (root / f"slot-{slot}.log").open("a") as log:
                subprocess.run([sys.executable, __file__, root, binary, "run", str(slot)],
                               check=True, stdout=log, stderr=log)

    with ThreadPoolExecutor(max_workers=2) as pool:
        for start in range(0, len(order), len(ARMS)):
            for _ in pool.map(launch, range(start, start + len(ARMS))):
                report(root, order)


if __name__ == "__main__":
    root, binary = map(Path, sys.argv[1:3])
    order = list(schedule())
    if sys.argv[3] == "prepare":
        if (root / "pins.json").exists():
            raise FileExistsError("Already frozen")
        record(root / "order.json", order)
        record(root / "pins.json", pins(root, binary))
    else:
        fixed = read_json(root / "pins.json")
        if pins(root, binary) != fixed:
            raise ValueError("Changed campaign")
        if sys.argv[3] == "batch":
            batch(root, binary, order)
        elif sys.argv[3] == "run":
            slot = int(sys.argv[4])
            entry = order[slot]
            folder = root / ARMS[entry["condition"]][0]
            run_trial(folder, binary, slot, entry, fixed, BUDGET, runtime=True, performance=True)
        else:
            raise ValueError("Expected prepare, batch or run")
