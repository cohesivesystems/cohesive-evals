"""Freeze two views of one warehouse export and author five pairs on the #396 controller."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "publication-budget-396"
sys.path.insert(0, str(BASE))
from matched import BUDGET, CS, LIVE, MODEL, PERF, SECONDS, TASK, audit, blocks, files
from matched import read_json, record, run_trial, sha, tool_digest

ARMS = {"inventory": (".", CS), "overview": ("focus", CS)}
REVISION = "46d29bd2a4233aca2da25bdbe768c3f843666751"
OVERVIEW = dict(fixture="picking", relations=[
    "public.picking_" + name for name in ("assignment", "line", "lines", "orders", "stock", "stocks")
])


def schedule():
    """Return unique session ids while retaining the application arm for independent grading."""
    for entry in blocks([MODEL], ["publication-telemetry"], list(ARMS), 5, 399):
        yield dict(entry, condition=entry["arm"], arm=CS)


def inputs(folder, focused):
    """Validate parity, export projections and control grades before fingerprinting the treatment."""
    stage = folder / "stages" / CS
    store = stage / "evidence" / CS
    parity = read_json(folder / "parity.json")
    digest = sha(folder / "packages.json")
    if (read_json(folder / "reference.json")["kind"] != "passed" or parity["snapshot"] != digest
            or "AssertExportRetries" not in parity["examples"]["ElasticPublicationFixture"]["content"]
            or not parity["live"]["performance"]):
        raise ValueError("Unqualified application or discovery")
    tools = files(folder / "tools")
    for name in ("Cohesive.Sdk.Cli", "Cohesive.Adapters.Mcp.Development"):
        path = f"{name}/cohesive.database.json"
        if tools.pop(path) != parity["database"]:
            raise ValueError("CLI and MCP must expose the qualified export")
    data = read_json(folder / "tools/Cohesive.Sdk.Cli/cohesive.database.json")
    if data.pop("overview", None) != (OVERVIEW if focused else None):
        raise ValueError("Unexpected fixture overview")
    fixed = dict(tree=tool_digest(folder / "trees" / CS / "work"), snapshot=digest,
                 stage=tool_digest(stage), packet=sha(stage / "task.md"),
                 database=sha(store / "database.dump"), search=sha(store / "search.tar.gz"))
    return fixed, tools, data, parity["database"]


def pins(root, binary):
    """Require identical SDK, controller, task, starter, stores and exported data in each pair."""
    prior = read_json(BASE / "pins.json")
    left, tools, data, plain = inputs(root, False)
    right, other, rows, focused = inputs(root / "focus", True)
    if (left, tools, data) != (right, other, rows):
        raise ValueError("Treatment changed more than the overview")
    if plain != read_json(HERE.parent / "publication-trace-395/pins.json")["inspection"]["export"]:
        raise ValueError("Changed original export")
    for key in ("packet", "database", "search"):
        if left[key] != prior["inputs"]["cohesive-outbox"][key]:
            raise ValueError(f"Changed inherited {key}")
    manifest = read_json(root / "feed/dependency-manifest.json")
    packages = {item["file"]: item["sha256"] for item in manifest["packages"]}
    for file in (root / "trees" / CS / "work/packages").glob("Cohesive.*.nupkg"):
        if packages.get(file.name) != sha(file):
            raise ValueError("Unverified SDK")
    if manifest["sourceRevision"] != REVISION or read_json(root / "order.json") != list(schedule()):
        raise ValueError("Changed SDK or schedule")
    settings = dict(model=MODEL, seconds=SECONDS, tokens=BUDGET.limit, policy=BUDGET.name,
                    controller=subprocess.check_output(["codex", "--version"], text=True).strip(),
                    execServer=sha(binary), task=sha(TASK / "task.md"),
                    harness={key: sha(TASK / key) for key in prior["harness"]},
                    repeat=sha(HERE.parent / "publication-observation-1060/repeat.py"),
                    runtime=sha(LIVE / "runtime_tools.py"), performance=sha(PERF / "performance_tools.py"))
    if any(prior[key] != value for key, value in settings.items()):
        raise ValueError("Changed #396 protocol")
    return dict(settings, **left, sdk=REVISION, tools=prior["tools"], inventory=plain, overview=focused,
                discovery=tool_digest(root / "tools"), order=sha(root / "order.json"),
                runner=sha(Path(__file__)), controllerSource=sha(HERE.parents[3] / "cohesive_evals/harness/codex.py"))


def rows(root, order):
    """Audit completed grades and usage, leaving unfinished trials out of partial reports."""
    for slot, entry in enumerate(order):
        folder = root / ARMS[entry["condition"]][0]
        saved = folder / "frozen" / entry["id"]
        if not (saved / "metrics.json").exists():
            continue
        dispatch = read_json(saved / "dispatch.json")
        if (dispatch["tokens"], dispatch["tokenPolicy"], dispatch["model"]) != (BUDGET.limit, BUDGET.name, MODEL):
            raise ValueError("Wrong trial policy")
        yield dict(condition=entry["condition"], **audit(folder, slot, entry))


def batch(root, binary, order):
    """Run one pair at a time, retaining existing submissions and stopping on setup errors."""
    def launch(slot):
        """Isolate each controller in its own process with a private log."""
        entry = order[slot]
        folder = root / ARMS[entry["condition"]][0]
        if (folder / "frozen" / entry["id"] / "metrics.json").exists():
            return
        print(slot, entry["id"], flush=True)
        with (root / f"slot-{slot}.log").open("a") as log:
            subprocess.run([sys.executable, __file__, root, binary, "run", str(slot)],
                           check=True, stdout=log, stderr=log)

    with ThreadPoolExecutor(max_workers=2) as pool:
        for start in range(0, len(order), 2):
            list(pool.map(launch, (start, start + 1)))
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
            raise ValueError("Changed campaign")
        if sys.argv[3] == "batch":
            batch(root, binary, order)
        elif sys.argv[3] == "run":
            slot = int(sys.argv[4])
            entry = order[slot]
            run_trial(root / ARMS[entry["condition"]][0], binary, slot, entry, fixed, BUDGET,
                      runtime=True, performance=True)
        else:
            raise ValueError("Expected prepare, batch or run")
