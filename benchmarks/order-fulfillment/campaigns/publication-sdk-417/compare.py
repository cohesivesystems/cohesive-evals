"""Run five fresh SDK pairs while checking the #410 standard prompt and all shared assets."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "publication-entry-410"
sys.path.insert(0, str(BASE))
from entry import BUDGET, CS, MODEL, SECONDS, TASK, LIVE, PERF, audit, blocks, inputs, read_json
from entry import record, run_trial, sha, tool_digest
from checkpoint import files

ARMS = {name: (name, CS) for name in ("previous", "improved")}


def schedule():
    """Use a repeat identifier per concurrent pair and unique workspace identifiers."""
    for item in blocks([MODEL], ["publication-telemetry"], list(ARMS), 5, 417):
        yield dict(item, condition=item["arm"], arm=CS)


def normalized(folder, version):
    """Exclude the SDK packages and generated locks, normalizing only the application package version."""
    tree = folder / "trees" / CS / "work"
    result = {}
    for name, digest in files(tree).items():
        if name.startswith("packages/Cohesive.") or name.endswith("packages.lock.json"):
            continue
        if name.endswith(".csproj"):
            digest = hashlib.sha256((tree / name).read_bytes().replace(version.encode(), b"SDK")).hexdigest()
        result[name] = digest
    return result


def pins(root, binary):
    """Require matched source, protocol and stores, verified packages and live tool parity."""
    old = read_json(BASE / "pins.json")
    previous = root / "previous"
    improved = root / "improved"
    left, _, data, digest = inputs(previous, True)
    right, _, other, overview = inputs(improved, True)
    if data != other or digest != overview or digest != old["overview"]:
        raise ValueError("Changed starting export")
    manifest = read_json(root / "feed/dependency-manifest.json")
    revision = manifest["sourceRevision"]
    if revision != "2c9eb07783ef44075dd453e6524c45598d8d5365":
        raise ValueError("Wrong improved revision")
    if normalized(previous, old["sdk"][:8]) != normalized(improved, revision[:8]):
        raise ValueError("Application drift")
    packages = {item["file"]: item["sha256"] for item in manifest["packages"]}
    for package in (improved / "trees" / CS / "work/packages").glob("Cohesive.*.nupkg"):
        if packages.get(package.name) != sha(package):
            raise ValueError("Unverified SDK package")
    if not read_json(improved / "parity.json")["compact"]["delivery"]:
        raise ValueError("Missing assertion or compact lookup")
    protocol = dict(model=MODEL, seconds=SECONDS, tokens=BUDGET.limit, policy=BUDGET.name,
                    controller=subprocess.check_output(["codex", "--version"], text=True).strip(),
                    execServer=sha(binary), task=sha(TASK / "task.md"),
                    harness={key: sha(TASK / key) for key in old["harness"]},
                    repeat=sha(HERE.parent / "publication-observation-1060/repeat.py"),
                    runtime=sha(LIVE / "runtime_tools.py"), performance=sha(PERF / "performance_tools.py"),
                    controllerSource=sha(HERE.parents[3] / "cohesive_evals/harness/codex.py"))
    for key, value in dict(protocol, **left, overviewTools=tool_digest(previous / "tools")).items():
        if old[key] != value:
            raise ValueError(f"Changed #410 input {key}")
    for key in ("packet", "database", "search"):
        if left[key] != right[key]:
            raise ValueError(f"Unmatched {key}")
    if read_json(root / "order.json") != list(schedule()):
        raise ValueError("Schedule drift")
    return dict(protocol, previous=left, improved=right, overview=digest,
                revisions=[old["sdk"], revision], tools=old["tools"],
                distribution={name: tool_digest(root / name / "tools") for name in ARMS},
                prompt=sha(root / "standard-prompt.txt"), runner=sha(Path(__file__)), drivers={name: sha(TASK.parent / "driver" / name)
                                                    for name in ("transfer.py", "author_session.py")})


def rows(root, order):
    """Audit every frozen dispatch, including byte-identical prompts and correct tool exposure."""
    baseline = read_json(BASE / "pins.json")
    for slot, item in enumerate(order):
        folder = root / item["condition"]
        saved = folder / "frozen" / item["id"]
        if not (saved / "metrics.json").exists():
            continue
        dispatch = read_json(saved / "dispatch.json")
        if dispatch["packet"] != (root / "standard-prompt.txt").read_text():
            raise ValueError("Changed prompt")
        if (dispatch["tokens"], dispatch["tokenPolicy"], dispatch["model"]) != (BUDGET.limit, BUDGET.name, MODEL):
            raise ValueError("Changed policy")
        expected = list(baseline["tools"])
        if item["condition"] == "improved":
            expected.append("lookup_many")
        if sorted(read_json(saved / "session.json")["tools"]["cohesive"]) != sorted(expected):
            raise ValueError("Unexpected MCP exposure")
        yield dict(condition=item["condition"], **audit(folder, slot, item))


def launch(slot):
    """Start an isolated process, reusing completed submissions on resume."""
    item = order[slot]
    folder = root / item["condition"]
    if (folder / "frozen" / item["id"] / "metrics.json").exists():
        return
    print(slot, item["id"], flush=True)
    with (root / f"slot-{slot}.log").open("a") as log:
        subprocess.run([sys.executable, __file__, root, binary, "run", str(slot)],
                       check=True, stdout=log, stderr=log)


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
            with ThreadPoolExecutor(max_workers=2) as pool:
                for start in range(0, len(order), 2):
                    list(pool.map(launch, [start, start + 1]))
                    record(root / "partial.json", list(rows(root, order)))
        elif sys.argv[3] == "run":
            slot = int(sys.argv[4])
            item = order[slot]
            if item["condition"] == "improved":
                fixed["tools"] = sorted([*fixed["tools"], "lookup_many"])
            run_trial(root / item["condition"], binary, slot, item, fixed, BUDGET, runtime=True, performance=True)
        else:
            raise ValueError("Expected prepare, batch or run")
