"""Compare one compact SDK entry guide against the same published tools without the guide."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "publication-focus-399"
sys.path.insert(0, str(PRIOR))
from paired import BUDGET, CS, LIVE, MODEL, PERF, REVISION, SECONDS, TASK, audit, blocks
from paired import inputs, read_json, record, run_trial, sha, tool_digest

ARMS = {name: (name, CS) for name in ("standard", "guided")}
GUIDE = HERE / "guide.md"


def schedule():
    """Shuffle the two discovery conditions inside five matched blocks."""
    for item in blocks([MODEL], ["publication-telemetry"], list(ARMS), 5, 410):
        yield dict(item, condition=item["arm"], arm=CS)


def policy(condition):
    """Append the published guide to the existing instructions without changing accounting."""
    if condition == "standard":
        return BUDGET
    if condition != "guided":
        raise ValueError("Unknown guide condition")
    return replace(BUDGET, instruction=BUDGET.instruction + "\n\n" + GUIDE.read_text().strip())


def pins(root, binary):
    """Verify both restores against #399, including the original unmodified executable tools."""
    prior = read_json(PRIOR / "pins.json")
    protocol = dict(model=MODEL, seconds=SECONDS, tokens=BUDGET.limit, policy=BUDGET.name, sdk=REVISION,
                    controller=subprocess.check_output(["codex", "--version"], text=True).strip(),
                    execServer=sha(binary), task=sha(TASK / "task.md"),
                    harness={k: sha(TASK / k) for k in prior["harness"]},
                    repeat=sha(HERE.parent / "publication-observation-1060/repeat.py"),
                    runtime=sha(LIVE / "runtime_tools.py"), performance=sha(PERF / "performance_tools.py"),
                    controllerSource=sha(HERE.parents[3] / "cohesive_evals/harness/codex.py"))
    left = inputs(root / "standard", True)
    if left != inputs(root / "guided", True):
        raise ValueError("Different inputs between conditions")
    fixed, tools, _, overview = left
    # #399 recorded its directory digest with the plain snapshot. Restore just those two
    # hashes in memory to verify all binaries, then pin the actual overview separately.
    for name in ("Cohesive.Sdk.Cli", "Cohesive.Adapters.Mcp.Development"):
        tools[f"{name}/cohesive.database.json"] = prior["inventory"]
    normalized = hashlib.sha256(json.dumps(tools, sort_keys=True).encode()).hexdigest()
    protocol.update(fixed, overview=overview, discovery=normalized)
    for key, value in protocol.items():
        if prior[key] != value:
            raise ValueError(f"Changed #399 input {key}")
    if read_json(root / "order.json") != list(schedule()):
        raise ValueError("Changed order")
    return dict(protocol, tools=prior["tools"], overviewTools=tool_digest(root / "standard/tools"),
                guide=sha(GUIDE), guideRevision="64f4777fde8d2518f6475602a59b4065c91557fb",
                order=sha(root / "order.json"), runner=sha(Path(__file__)), parent=sha(PRIOR / "paired.py"))


def rows(root, order):
    """Reconcile frozen grades and ensure each prompt differs only by the assigned guide."""
    suffix = None
    for slot, item in enumerate(order):
        condition = item["condition"]
        folder = root / condition
        saved = folder / "frozen" / item["id"]
        if not (saved / "metrics.json").exists():
            continue
        dispatch = read_json(saved / "dispatch.json")
        if (dispatch["tokens"], dispatch["tokenPolicy"], dispatch["model"]) != (BUDGET.limit, BUDGET.name, MODEL):
            raise ValueError("Changed dispatch")
        task = (folder / "stages" / CS / "task.md").read_text()
        prefix = policy(condition).prompt(task)
        packet = dispatch["packet"]
        if not packet.startswith(prefix) or packet.count(GUIDE.read_text().strip()) != int(condition == "guided"):
            raise ValueError("Incorrect guide exposure")
        if suffix is None:
            suffix = packet[len(prefix):]
        if packet[len(prefix):] != suffix:
            raise ValueError("Different host instructions")
        yield dict(condition=condition, **audit(folder, slot, item))


def batch(root, binary, order):
    """Run one pair at a time, preserving incomplete sessions and stopping on setup failure."""
    def launch(slot):
        """Keep controller output private and never replace a frozen submission."""
        item = order[slot]
        if (root / item["condition"] / "frozen" / item["id"] / "metrics.json").exists():
            return
        print(slot, item["id"], flush=True)
        with (root / f"slot-{slot}.log").open("a") as log:
            subprocess.run([sys.executable, __file__, root, binary, "run", str(slot)],
                           stdout=log, stderr=log, check=True)

    with ThreadPoolExecutor(max_workers=2) as pool:
        for start in range(0, len(order), 2):
            list(pool.map(launch, [start, start + 1]))
            record(root / "partial.json", list(rows(root, order)))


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
            raise ValueError("Campaign drift")
        if sys.argv[3] == "batch":
            batch(root, binary, order)
        elif sys.argv[3] == "run":
            slot = int(sys.argv[4])
            item = order[slot]
            condition = item["condition"]
            run_trial(root / condition, binary, slot, item, fixed, policy(condition), runtime=True, performance=True)
        else:
            raise ValueError("Expected prepare, batch or run")
